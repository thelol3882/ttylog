// Cross-tab refresh coordination for the BFF auth flow.
//
// No `server-only` here — `refresh.ts` owns the actual server-side round
// trip (and its own single-flight Map, keyed by refresh token); this file
// only decides WHEN a tab is allowed to ask for a refresh and keeps sibling
// tabs in sync once it does. Store-agnostic by design (callbacks in,
// callbacks out) so the core stays free of any state-library dependency —
// `integration.example.ts` shows the Redux/RTK wiring on top.

/** The two fields a consumer's store actually needs to track. */
export interface AccessTokenState {
    accessToken: string;
    /** Epoch ms. */
    accessTokenExpires: number;
}

/**
 * What the caller-supplied `doRefresh` must resolve to — reshapes the BFF
 * `/api/auth/refresh` response (see routes/refresh.ts) into the client's
 * `AccessTokenState` naming. Must never reject; a network failure is a
 * `transient` outcome, not a thrown error.
 */
export type RefreshOutcome =
    | {kind: 'ok'; token: AccessTokenState}
    | {kind: 'fatal'}
    | {kind: 'transient'};

export type RefreshTiming =
    | {action: 'immediate'; reason: 'expired' | 'within-skew'}
    | {action: 'schedule'; delayMs: number};

/**
 * Floor between one PROACTIVE immediate-refresh attempt and the next (see
 * `evaluate()`). Applies only to the timer-driven path — `requestRefresh()`,
 * called directly from a 401 handler, is never throttled by this. Exported
 * so tests can assert against the real value instead of duplicating it.
 */
export const MIN_PROACTIVE_REARM_MS = 250;

/**
 * Default cap on consecutive proactive refreshes that each immediately turn
 * out to need ANOTHER immediate refresh, before the coordinator gives up on
 * proactive scheduling for the current token lineage (see `evaluate()`).
 */
export const DEFAULT_MAX_CONSECUTIVE_PROACTIVE_IMMEDIATE = 3;

/**
 * Pure timer maths: when should the next proactive refresh fire, given a
 * known expiry and a skew (refresh-before-expiry window)?
 *
 * `expired` and `within-skew` both mean "fire now", but are kept as distinct
 * reasons on purpose: `within-skew` is routine housekeeping (the timer did
 * its job), while `expired` means we're firing LATE — the realistic case
 * after a laptop sleep/resume or a heavily-throttled background tab, where
 * the token already lapsed before anything re-checked it.
 */
export function computeRefreshTiming(
    expiresAt: number,
    skewMs: number,
    now: number = Date.now(),
): RefreshTiming {
    if (now >= expiresAt) return {action: 'immediate', reason: 'expired'};

    const refreshAt = expiresAt - skewMs;
    if (now >= refreshAt) return {action: 'immediate', reason: 'within-skew'};

    return {action: 'schedule', delayMs: refreshAt - now};
}

/**
 * Web Locks API feature test. Absent on older Safari and on non-secure
 * origins (the API requires a secure context) — callers MUST fall back to
 * per-tab-only coalescing rather than throw.
 */
export function hasWebLocksSupport(): boolean {
    return typeof navigator !== 'undefined' && typeof navigator.locks?.request === 'function';
}

/** `BroadcastChannel` feature test — same "degrade, never throw" contract. */
export function hasBroadcastChannelSupport(): boolean {
    return typeof BroadcastChannel !== 'undefined';
}

type BroadcastMessage =
    | {type: 'token'; token: AccessTokenState; sourceId: string}
    | {type: 'logout'; sourceId: string};

function generateSourceId(): string {
    // Only used to recognise (and ignore) a tab's own broadcast — doesn't
    // need to be cryptographically strong, just unique per instance.
    return typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
        ? crypto.randomUUID()
        : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export interface RefreshCoordinatorOptions {
    /**
     * Namespaces the Web Lock name + BroadcastChannel name so two apps
     * sharing an origin don't cross-talk. Derive it from something already
     * in `auth.config.ts` (e.g. `authConfig.cookieName`) rather than adding
     * new config surface.
     */
    namespace: string;
    /** Refresh proactively this many ms before the access token expires. */
    skewMs: number;
    /** Backoff hint after a `transient` outcome, before the timer retries on its own. */
    transientBackoffMs: number;
    /**
     * Performs the actual network refresh (the BFF `POST /api/auth/refresh`
     * call). Only ever invoked by the tab that wins the single-flight race —
     * everyone else reuses its result. Must not throw; resolve `transient`
     * instead.
     */
    doRefresh: () => Promise<RefreshOutcome>;
    /**
     * A fresh access token is available — either this tab performed the
     * refresh, or a sibling tab broadcast one. Wire to your store's
     * `updateSessionAuth` / `setSession`.
     */
    onToken: (token: AccessTokenState) => void;
    /**
     * The session is dead — a fatal refresh (this tab or a sibling) or an
     * explicit cross-tab logout. Wire to your store's `logout()` + whatever
     * redirect you use.
     */
    onLogout: () => void;
    /**
     * How many consecutive PROACTIVE refreshes may each come back still
     * needing another immediate refresh before the coordinator gives up on
     * proactive scheduling and falls back to purely reactive (401-driven)
     * refresh. Guards against a runaway loop when the client clock is skewed
     * ahead of the server's (every fresh token looks already-expired) or
     * `skewMs` exceeds the token lifetime (every fresh token looks
     * within-skew instantly) — see the README's "Runaway proactive refresh"
     * note. Defaults to 3. `requestRefresh()` itself is never gated by this.
     */
    maxConsecutiveProactiveImmediate?: number;
    /** Clock override for tests. Defaults to `Date.now`. */
    now?: () => number;
}

/**
 * Coordinates access-token refresh across every tab of one origin+project.
 *
 * - **Single-flight**: `navigator.locks` ensures only one tab hits the
 *   network at a time; every other caller — in this tab (promise coalescing)
 *   or in a sibling tab (the lock queue) — waits and then reuses the result
 *   instead of issuing its own request. Without Web Locks this degrades to
 *   plain per-tab promise coalescing — still correct, just not cross-tab.
 * - **Propagation**: a fresh token or a logout is broadcast to sibling tabs
 *   via `BroadcastChannel` so they update/clear without a network round trip
 *   of their own. Without `BroadcastChannel` this degrades to "each tab
 *   manages its own session" (today's behaviour) — never throws.
 * - **Proactive timer**: schedules a refresh at `expiry - skewMs`, recomputed
 *   on every new token. Background-tab timer throttling and laptop sleep are
 *   handled by re-evaluating against `Date.now()` on `visibilitychange` and
 *   `online`, not by trusting the timer fired on schedule.
 */
export class RefreshCoordinator {
    private readonly options: RefreshCoordinatorOptions;
    private readonly now: () => number;
    private readonly lockName: string;
    private readonly channel: BroadcastChannel | null;
    private readonly locksSupported: boolean;
    private readonly sourceId: string;

    private latestToken: AccessTokenState | null = null;
    private tokenVersion = 0;
    private pendingRefresh: Promise<RefreshOutcome> | null = null;
    private timer: ReturnType<typeof setTimeout> | null = null;
    private transientRetryAt: number | null = null;
    private destroyed = false;

    // Runaway-loop guard (see `evaluate()`): counts consecutive PROACTIVE
    // refreshes that each immediately turned out to need another one.
    // Never consulted by `requestRefresh()` — only by `evaluate()`'s own
    // self-triggered retries.
    private consecutiveProactiveImmediate = 0;
    private readonly maxConsecutiveProactiveImmediate: number;

    constructor(options: RefreshCoordinatorOptions) {
        this.options = options;
        this.now = options.now ?? Date.now;
        this.lockName = `shared-auth:${options.namespace}:refresh`;
        this.locksSupported = hasWebLocksSupport();
        this.sourceId = generateSourceId();
        this.maxConsecutiveProactiveImmediate =
            options.maxConsecutiveProactiveImmediate ?? DEFAULT_MAX_CONSECUTIVE_PROACTIVE_IMMEDIATE;

        this.channel = hasBroadcastChannelSupport()
            ? new BroadcastChannel(`shared-auth:${options.namespace}:sync`)
            : null;
        this.channel?.addEventListener('message', this.handleMessage);

        if (typeof document !== 'undefined') {
            document.addEventListener('visibilitychange', this.handleVisibilityChange);
        }
        if (typeof window !== 'undefined') {
            window.addEventListener('online', this.handleOnline);
        }
    }

    /**
     * Coalesced, cross-tab-single-flighted refresh. Call this from a 401
     * handler — it always attempts, ignoring any proactive-timer backoff,
     * since an actual failed request needs an answer now.
     */
    async requestRefresh(): Promise<RefreshOutcome> {
        if (this.destroyed) return {kind: 'transient'};

        const versionAtRequest = this.tokenVersion;
        const attempt = async (): Promise<RefreshOutcome> => {
            // A sibling tab may have already published a fresher token while
            // we were queued for the lock (or coalescing in this tab) —
            // reuse it instead of a redundant network round trip.
            if (this.tokenVersion !== versionAtRequest && this.latestToken) {
                return {kind: 'ok', token: this.latestToken};
            }
            return this.coalescedRefresh();
        };

        if (this.locksSupported) {
            return navigator.locks.request(this.lockName, attempt);
        }
        return attempt();
    }

    /**
     * Feed a token learned some other way (initial `/session` poll, login
     * response) so the proactive timer is armed and siblings are notified.
     */
    notifyToken(token: AccessTokenState): void {
        this.applyToken(token, {broadcast: true});
    }

    /** Call after a local logout completes so sibling tabs clear immediately. */
    notifyLogout(): void {
        this.applyLogout({broadcast: true});
    }

    /** Re-evaluate the timer against wall-clock time. Call on focus/visibility. */
    recheck(): void {
        this.evaluate();
    }

    /** Tears down timers + listeners. Call on app teardown if you ever do. */
    destroy(): void {
        this.destroyed = true;
        this.clearTimer();
        this.channel?.removeEventListener('message', this.handleMessage);
        this.channel?.close();
        if (typeof document !== 'undefined') {
            document.removeEventListener('visibilitychange', this.handleVisibilityChange);
        }
        if (typeof window !== 'undefined') {
            window.removeEventListener('online', this.handleOnline);
        }
    }

    private coalescedRefresh(): Promise<RefreshOutcome> {
        if (this.pendingRefresh) return this.pendingRefresh;
        this.pendingRefresh = this.performRefresh().finally(() => {
            this.pendingRefresh = null;
        });
        return this.pendingRefresh;
    }

    private async performRefresh(): Promise<RefreshOutcome> {
        const outcome = await this.options.doRefresh();

        // destroy() can race an in-flight refresh (e.g. page unload right
        // after a 401). Don't mutate state or fire callbacks/broadcasts on a
        // torn-down instance — the BroadcastChannel is already closed by then.
        if (this.destroyed) return outcome;

        if (outcome.kind === 'ok') {
            this.applyToken(outcome.token, {broadcast: true});
        } else if (outcome.kind === 'fatal') {
            this.applyLogout({broadcast: true});
        } else {
            // Transient: don't touch the token, but arm a backoff so
            // `evaluate()` doesn't hammer the network on every recheck.
            // `online` bypasses this on purpose — see `handleOnline`.
            this.transientRetryAt = this.now() + this.options.transientBackoffMs;
            this.clearTimer();
            this.timer = setTimeout(() => this.evaluate(), this.options.transientBackoffMs);
        }

        return outcome;
    }

    private applyToken(token: AccessTokenState, opts: {broadcast: boolean}): void {
        this.latestToken = token;
        this.tokenVersion += 1;
        this.transientRetryAt = null;
        this.options.onToken(token);
        if (opts.broadcast) this.publish({type: 'token', token, sourceId: this.sourceId});
        this.evaluate(); // new expiry -> reschedule the proactive timer
    }

    private applyLogout(opts: {broadcast: boolean}): void {
        this.latestToken = null;
        this.tokenVersion += 1;
        this.transientRetryAt = null;
        this.consecutiveProactiveImmediate = 0;
        this.clearTimer();
        this.options.onLogout();
        if (opts.broadcast) this.publish({type: 'logout', sourceId: this.sourceId});
    }

    private publish(message: BroadcastMessage): void {
        this.channel?.postMessage(message);
    }

    /**
     * Re-evaluate what to do about `latestToken` right now.
     *
     * `applyToken()` calls this at the end of every successful refresh —
     * proactive or reactive — to reschedule for the new expiry. That created
     * a real runaway loop: if the fresh token STILL computes as `immediate`
     * (client clock skewed ahead of the server, so every token looks
     * already-expired; or `skewMs` >= the token lifetime, so every token
     * looks within-skew instantly), the old code fired `requestRefresh()`
     * synchronously again, forever. In jsdom (no `navigator.locks`) this was
     * invisible — the re-entrant call landed on `coalescedRefresh()` while
     * `pendingRefresh` from the very refresh that got us here was still set,
     * so it collapsed into that same promise by accident. With real Web
     * Locks, a `navigator.locks.request()` made from inside the lock's own
     * callback QUEUES instead of coalescing; by the time it runs,
     * `pendingRefresh` has already cleared, so it starts a brand-new network
     * refresh — every refresh begets another, unbounded.
     *
     * Fix, deliberately scoped to the PROACTIVE path only (`requestRefresh()`
     * itself — a real 401 — is never gated by any of this):
     *   - a floor (`MIN_PROACTIVE_REARM_MS`) between one proactive immediate
     *     retry and the next, so it can never fire back-to-back; and
     *   - a cap (`maxConsecutiveProactiveImmediate`) on how many such
     *     immediate-again cycles are allowed before giving up on proactive
     *     scheduling entirely and falling back to purely reactive refresh.
     * A `schedule` outcome — genuine runway — resets the counter, so a fixed
     * clock or a corrected `skewMs` self-heals without a page reload.
     *
     * What this deliberately does NOT do: silently keep refreshing forever
     * (that's the flood this exists to stop), or treat "the token looks
     * expired" as a reason to log the user out (their access token may well
     * still be valid against the server's clock — only OUR proactive math is
     * off). See the README's "Runaway proactive refresh" note for why an
     * absolute-epoch vs. duration-based expiry check doesn't change this: a
     * `skewMs` that exceeds the actual token lifetime looks identical either
     * way, so the fix has to be "stop trying automatically", not "compare
     * differently".
     */
    private evaluate(opts?: {ignoreBackoff?: boolean}): void {
        if (this.destroyed || !this.latestToken) return;

        const nowMs = this.now();
        if (this.transientRetryAt !== null && !opts?.ignoreBackoff && nowMs < this.transientRetryAt) {
            return; // still backing off from a transient failure
        }

        const timing = computeRefreshTiming(this.latestToken.accessTokenExpires, this.options.skewMs, nowMs);
        this.clearTimer();

        if (timing.action === 'schedule') {
            // Genuine future runway proves proactive scheduling is currently
            // working — any earlier run of "immediately expired" cycles is over.
            this.consecutiveProactiveImmediate = 0;
            this.timer = setTimeout(() => this.evaluate(), timing.delayMs);
            return;
        }

        if (this.consecutiveProactiveImmediate >= this.maxConsecutiveProactiveImmediate) {
            // Give up on proactive auto-refresh for this token lineage. A real
            // 401 still triggers `requestRefresh()` directly (uncapped) — this
            // only stops US from re-triggering ourselves indefinitely.
            return;
        }

        this.consecutiveProactiveImmediate += 1;
        this.timer = setTimeout(() => {
            void this.requestRefresh();
        }, MIN_PROACTIVE_REARM_MS);
    }

    private clearTimer(): void {
        if (this.timer !== null) {
            clearTimeout(this.timer);
            this.timer = null;
        }
    }

    // Bound as arrow properties (not methods) so add/removeEventListener see
    // the same reference — a plain method would need a manual `.bind()` at
    // both call sites, easy to get wrong.

    private handleMessage = (event: MessageEvent<BroadcastMessage>): void => {
        const msg = event.data;
        // A tab never re-broadcasts something it just received — only the
        // LOCAL call sites of `applyToken`/`applyLogout` (this tab's own
        // refresh, or `notifyToken`/`notifyLogout`) pass `broadcast: true`.
        // This `sourceId` check is a second, defensive line: per spec a
        // BroadcastChannel already excludes its own sender, but nothing here
        // should depend on that alone to avoid a rebroadcast storm.
        if (!msg || msg.sourceId === this.sourceId) return;

        if (msg.type === 'token') this.applyToken(msg.token, {broadcast: false});
        else this.applyLogout({broadcast: false});
    };

    private handleVisibilityChange = (): void => {
        if (document.visibilityState === 'visible') this.recheck();
    };

    private handleOnline = (): void => {
        this.evaluate({ignoreBackoff: true});
    };
}

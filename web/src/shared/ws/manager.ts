/**
 * WebSocketManager — multiplexed WebSocket client for the fleet's gateway.
 *
 * Synthesized from two frontend dialects (see the package README's
 * "Provenance" section for the full map); the short version:
 *   - Ticket-issuer dependency injection, visibility-aware reconnect pausing,
 *     the `onReconnect` (fires-only-on-RE-open) hook, and the monotonic
 *     `sessionId` supersede guard around in-flight ticket fetches — all from
 *     igadin's `gateway.ts`.
 *   - Client-side ping keep-alive, `_system` control-frame handling, the
 *     ack-tracked `subscribedTopics`/`desiredTopics` resubscribe split, and
 *     the `4401` (auth rejected) reconnect short-circuit — all from JU's
 *     `manager.ts`.
 *   - The `ReconnectStrategy` / `SubscriptionManager` decomposition — from
 *     JU-admin's refactor of the same manager (independently unit-testable,
 *     zero behavior change).
 *
 * This file must NOT import React or any app-specific store/auth module —
 * see `context.tsx` for the React binding and dependency-injection seam.
 */

import {decodeFrame, encodeFrame} from './codec';
import {ReconnectStrategy} from './reconnectStrategy';
import {SubscriptionManager} from './subscriptionManager';
import type {
    ReconnectListener,
    StateListener,
    TicketIssuer,
    TopicListener,
    WsClientFrame,
    WsConnectionState,
    WsManagerOptions,
    WsServerFrame,
} from './types';

const SYSTEM_TOPIC = '_system';

/** Close code the backend sends from `connect()` for an unauthenticated socket. */
const CLOSE_CODE_UNAUTHENTICATED = 4401;

type RequiredOptions = Required<Omit<WsManagerOptions, 'getLocale'>> &
    Pick<WsManagerOptions, 'getLocale'>;

export class WebSocketManager {
    private readonly options: RequiredOptions;
    private readonly reconnectStrategy: ReconnectStrategy;
    private readonly subscriptions = new SubscriptionManager();
    private readonly stateListeners = new Set<StateListener>();
    private readonly reconnectListeners = new Set<ReconnectListener>();

    private ws: WebSocket | null = null;
    private state: WsConnectionState = 'idle';
    private ticketIssuer: TicketIssuer | null = null;
    private tenantId: string | null = null;

    private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    private pingTimer: ReturnType<typeof setInterval> | null = null;
    private hasEverConnected = false;
    private closedByClient = false;
    private visibilityListenerAttached = false;

    /**
     * Monotonic id bumped on every `connect()`/`disconnect()`. Lets an
     * in-flight ticket fetch or connect attempt detect that it has been
     * superseded (logout, re-login, tenant swap) and bail out instead of
     * opening a stale socket. Strictly subsumes a simple "intentional close"
     * boolean flag — it also guards issuer/tenant swaps mid-fetch, not just
     * explicit disconnects.
     */
    private sessionId = 0;

    constructor(options: WsManagerOptions) {
        this.options = {
            url: options.url,
            reconnectDelay: options.reconnectDelay ?? 1000,
            maxReconnectDelay: options.maxReconnectDelay ?? 30_000,
            maxReconnectAttempts: options.maxReconnectAttempts ?? Infinity,
            pingInterval: options.pingInterval ?? 25_000,
            getLocale: options.getLocale,
        };
        this.reconnectStrategy = new ReconnectStrategy({
            reconnectDelay: this.options.reconnectDelay,
            maxReconnectDelay: this.options.maxReconnectDelay,
            maxReconnectAttempts: this.options.maxReconnectAttempts,
        });
    }

    // -----------------------------------------------------------------------
    // Public API
    // -----------------------------------------------------------------------

    /**
     * Connect to the gateway. `ticketIssuer` is invoked fresh on every
     * (re)open to mint a single-use ticket (`POST /v1/auth/ws-ticket/`) —
     * never cache/reuse a returned ticket. `tenantId` is optional; omit it
     * entirely for single-tenant hosts (no `tenant_id` query param is sent).
     *
     * Calling `connect()` again with the same tenant while already
     * open/connecting just refreshes the issuer reference — a token refresh
     * must not force a reconnect. A tenant change while connected tears down
     * and reopens under the new identity.
     */
    connect(ticketIssuer: TicketIssuer, tenantId?: string | null): void {
        if (typeof window === 'undefined') return;
        const nextTenantId = tenantId ?? null;

        if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
            if (this.tenantId === nextTenantId) {
                this.ticketIssuer = ticketIssuer;
                return;
            }
            // Tenant change: soft teardown. Keep topicListeners/desiredTopics
            // (mounted components won't re-subscribe — their effects haven't
            // re-run) so resubscribeAll() replays them under the new identity;
            // only the server-side confirmation state is stale.
            this.closedByClient = true;
            this.clearTimers();
            this.subscriptions.clearServerState();
            this.teardownSocket();
        }

        this.ticketIssuer = ticketIssuer;
        this.tenantId = nextTenantId;
        this.closedByClient = false;
        this.sessionId += 1;
        this.reconnectStrategy.reset();
        this.clearReconnectTimer();
        this.attachVisibilityListener();
        void this.openConnection();
    }

    /** Gracefully disconnect and stop reconnecting. */
    disconnect(): void {
        this.closedByClient = true;
        this.sessionId += 1;
        this.clearTimers();
        this.subscriptions.clear();
        this.teardownSocket();
        this.ticketIssuer = null;
        this.tenantId = null;
        this.setState('closed');
    }

    /**
     * Subscribe to a topic. `listener` receives `(type, data)` for every
     * event on that topic, including the initial snapshot a handler's
     * `on_subscribe` may push. Returns an unsubscribe function — call it on
     * cleanup (e.g. a React effect teardown); the last listener leaving a
     * topic sends `unsubscribe` to the server.
     */
    subscribe(topic: string, listener: TopicListener): () => void {
        const shouldSend = this.subscriptions.addListener(topic, listener);
        if (shouldSend && this.state === 'open') {
            this.send({action: 'subscribe', topic});
        }
        return () => this.unsubscribeListener(topic, listener);
    }

    /** Send a typed inbound message on a topic the client is subscribed to. */
    sendMessage(topic: string, type: string, data?: Record<string, unknown>): void {
        this.send({action: 'message', topic, type, data});
    }

    /** Listen for connection state changes. Fires once immediately with the current state. */
    onStateChange(listener: StateListener): () => void {
        this.stateListeners.add(listener);
        listener(this.state);
        return () => {
            this.stateListeners.delete(listener);
        };
    }

    /**
     * Fires after a reconnect (NOT the first `open`). Use this as a hint to
     * refetch any cache that may have drifted while the socket was down —
     * even when a topic handler re-sends a snapshot on resubscribe, REST
     * stays the source of truth for anything the snapshot doesn't cover.
     */
    onReconnect(listener: ReconnectListener): () => void {
        this.reconnectListeners.add(listener);
        return () => {
            this.reconnectListeners.delete(listener);
        };
    }

    /** Current connection state. */
    getState(): WsConnectionState {
        return this.state;
    }

    // -----------------------------------------------------------------------
    // Connection lifecycle
    // -----------------------------------------------------------------------

    private async openConnection(): Promise<void> {
        if (typeof window === 'undefined') return;
        if (!this.ticketIssuer) return;
        if (this.closedByClient) return;
        // Backgrounded tabs don't open/reconnect at all — resumed by the
        // `visibilitychange` listener below when the tab comes back.
        if (document.visibilityState === 'hidden') return;
        // Single-flight guard: don't kick off a second concurrent attempt.
        if (this.state === 'connecting' || this.state === 'open') return;

        this.setState('connecting');
        const issueSessionId = this.sessionId;
        const issuer = this.ticketIssuer;

        let ticket: string;
        try {
            const issued = issuer();
            ticket = typeof issued === 'string' ? issued : await issued;
        } catch {
            // Issuance failed (401, network, ...). If we haven't been
            // superseded meanwhile, fall into the reconnect schedule — the
            // backoff prevents a tight retry loop against a dead issuer.
            if (issueSessionId !== this.sessionId || this.closedByClient) return;
            this.setState('closed');
            this.scheduleReconnect();
            return;
        }

        // While we were awaiting the ticket, a later connect()/disconnect()
        // may have superseded this attempt (logout, tenant swap, re-login).
        // Drop the now-stale ticket on the floor instead of opening a socket
        // under an identity nobody asked for anymore.
        if (issueSessionId !== this.sessionId || this.closedByClient) return;
        if (typeof window === 'undefined') return;

        this.openSocket(ticket);
    }

    private openSocket(ticket: string): void {
        const url = new URL(this.options.url);
        url.searchParams.set('ticket', ticket);
        if (this.tenantId) {
            url.searchParams.set('tenant_id', this.tenantId);
        }
        const locale = this.options.getLocale?.();
        if (locale) {
            url.searchParams.set('lang', locale);
        }

        const ws = new WebSocket(url.toString());
        ws.binaryType = 'arraybuffer';
        this.ws = ws;

        ws.addEventListener('open', () => {
            // A superseded socket (disconnect→reconnect before its events
            // drained) must not touch the live connection's state.
            if (this.ws !== ws) return;
            const isReconnect = this.hasEverConnected;
            this.hasEverConnected = true;
            this.reconnectStrategy.reset();
            this.setState('open');
            this.startPing();
            this.resubscribeAll();
            if (isReconnect) {
                for (const listener of this.reconnectListeners) {
                    try {
                        listener();
                    } catch (err) {
                        // A single listener throwing must not break others.
                        console.error('[ws-gateway] onReconnect listener error:', err);
                    }
                }
            }
        });

        ws.addEventListener('message', (event: MessageEvent) => {
            if (this.ws !== ws) return;
            void this.handleRawMessage(event.data);
        });

        ws.addEventListener('close', (event: CloseEvent) => {
            if (this.ws !== ws) return;
            this.stopPing();
            this.subscriptions.clearServerState();
            this.ws = null;

            if (this.closedByClient) {
                this.setState('closed');
                return;
            }
            // Auth permanently rejected by the server — retrying would just
            // spin forever against the same rejection. Give up; the caller
            // reconnects explicitly once it has a fresh auth state.
            if (event.code === CLOSE_CODE_UNAUTHENTICATED) {
                this.setState('closed');
                return;
            }
            this.scheduleReconnect();
        });

        ws.addEventListener('error', () => {
            // The 'close' event follows 'error' — reconnect logic lives there.
        });
    }

    private scheduleReconnect(): void {
        if (this.closedByClient) return;
        if (this.reconnectStrategy.isExhausted()) {
            this.setState('closed');
            return;
        }
        if (typeof document !== 'undefined' && document.visibilityState === 'hidden') {
            // Don't burn attempts (or battery/quota) in a backgrounded tab —
            // `visibilitychange` resumes us directly via openConnection().
            this.setState('closed');
            return;
        }

        this.clearReconnectTimer();
        this.setState('reconnecting');
        const delay = this.reconnectStrategy.nextDelay();
        this.reconnectTimer = setTimeout(() => {
            this.reconnectTimer = null;
            void this.openConnection();
        }, delay);
    }

    /** Re-subscribe to every topic that still has a live listener. */
    private resubscribeAll(): void {
        for (const topic of this.subscriptions.getResubscribeTopics()) {
            this.send({action: 'subscribe', topic});
        }
    }

    private attachVisibilityListener(): void {
        if (this.visibilityListenerAttached) return;
        if (typeof document === 'undefined') return;
        document.addEventListener('visibilitychange', () => {
            if (document.visibilityState !== 'visible') return;
            if (this.closedByClient || !this.ticketIssuer) return;
            if (this.state === 'open' || this.state === 'connecting') return;
            this.clearReconnectTimer();
            void this.openConnection();
        });
        this.visibilityListenerAttached = true;
    }

    // -----------------------------------------------------------------------
    // Message handling
    // -----------------------------------------------------------------------

    private async handleRawMessage(raw: ArrayBuffer | Blob): Promise<void> {
        let frame: WsServerFrame;
        try {
            frame = await decodeFrame(raw as ArrayBuffer | Blob);
        } catch {
            // Malformed frame — the backend never sends non-msgpack on this
            // channel; treat as noise rather than tearing down the socket.
            return;
        }
        this.handleFrame(frame);
    }

    private handleFrame(frame: WsServerFrame): void {
        const {topic, type, data} = frame;
        if (topic === SYSTEM_TOPIC) {
            this.handleSystemFrame(type, data);
            return;
        }
        this.subscriptions.dispatch(topic, type, data);
    }

    private handleSystemFrame(type: string, data?: Record<string, unknown>): void {
        switch (type) {
            case 'subscribed':
                if (typeof data?.topic === 'string') {
                    this.subscriptions.markSubscribed(data.topic);
                }
                break;
            case 'unsubscribed':
                // Idempotent ack — local bookkeeping is already updated by
                // unsubscribeListener() at the moment the client asked to
                // leave the topic; nothing further to do here.
                break;
            case 'error':
                console.warn('[ws-gateway] server error:', data);
                break;
            case 'closing':
                // Idle-timeout (or similar) warning. The real work happens in
                // the native WS 'close' event that follows.
                break;
            case 'pong':
                // Keep-alive acknowledged.
                break;
        }
    }

    // -----------------------------------------------------------------------
    // Subscription management
    // -----------------------------------------------------------------------

    private unsubscribeListener(topic: string, listener: TopicListener): void {
        const shouldSend = this.subscriptions.removeListener(topic, listener);
        if (shouldSend) {
            this.send({action: 'unsubscribe', topic});
        }
    }

    // -----------------------------------------------------------------------
    // Transport
    // -----------------------------------------------------------------------

    private send(frame: WsClientFrame): void {
        if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;
        try {
            this.ws.send(encodeFrame(frame));
        } catch {
            // Swallow encode/send errors — if the socket is actually dead,
            // the 'close' event (and reconnect path) will follow shortly.
        }
    }

    // -----------------------------------------------------------------------
    // Keep-alive
    // -----------------------------------------------------------------------

    private startPing(): void {
        this.stopPing();
        this.pingTimer = setInterval(() => {
            this.send({action: 'ping'});
        }, this.options.pingInterval);
    }

    private stopPing(): void {
        if (this.pingTimer !== null) {
            clearInterval(this.pingTimer);
            this.pingTimer = null;
        }
    }

    // -----------------------------------------------------------------------
    // State
    // -----------------------------------------------------------------------

    private setState(state: WsConnectionState): void {
        if (this.state === state) return;
        this.state = state;
        for (const listener of this.stateListeners) {
            try {
                listener(state);
            } catch (err) {
                console.error('[ws-gateway] state listener error:', err);
            }
        }
    }

    private clearReconnectTimer(): void {
        if (this.reconnectTimer !== null) {
            clearTimeout(this.reconnectTimer);
            this.reconnectTimer = null;
        }
    }

    private clearTimers(): void {
        this.stopPing();
        this.clearReconnectTimer();
    }

    private teardownSocket(): void {
        if (this.ws) {
            try {
                this.ws.close(1000, 'client disconnect');
            } catch {
                // ignore — socket may already be closing/closed
            }
            this.ws = null;
        }
    }
}

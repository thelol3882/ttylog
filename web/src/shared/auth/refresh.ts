import 'server-only';

import {authConfig} from './auth.config';

export const REFRESH_WINDOW_MS = authConfig.refreshWindowMs;
export const TRANSIENT_BACKOFF_MS = authConfig.transientBackoffMs;
const REFRESH_TIMEOUT_MS = 8_000;

export type RefreshOutcome =
    | {kind: 'ok'; access: string; refresh?: string; expiresInSec?: number}
    | {kind: 'fatal'; reason: string}
    | {kind: 'transient'; reason: string};

// Module-level single-flight map. Concurrent refreshes for the SAME refresh
// token (e.g. two middleware invocations arriving simultaneously) share one
// in-flight fetch instead of hammering the backend. Keyed by refresh token.
const inFlightRefreshes = new Map<string, Promise<RefreshOutcome>>();

/**
 * Refresh the access token against the Django IdP.
 *
 * Thread-safe via the module-level single-flight map: concurrent callers
 * passing the same refresh token coalesce into one network request. A
 * DB-authoritative backend also de-dupes via its rotation/idempotency cache,
 * so double-rotation is safe even if two server instances race through here.
 *
 * Semantics:
 *   ok        — new access token available; refresh token may have rotated
 *   fatal     — 4xx from /refresh: token blacklisted / expired; destroy session
 *   transient — 5xx / network / timeout: keep current session, retry later
 */
export async function performRefresh(
    refreshToken: string,
    timeoutMs: number = REFRESH_TIMEOUT_MS,
): Promise<RefreshOutcome> {
    const existing = inFlightRefreshes.get(refreshToken);
    if (existing) return existing;

    const promise = _doRefresh(refreshToken, timeoutMs).finally(() => {
        inFlightRefreshes.delete(refreshToken);
    });
    inFlightRefreshes.set(refreshToken, promise);
    return promise;
}

async function _doRefresh(refreshToken: string, timeoutMs: number): Promise<RefreshOutcome> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);

    try {
        const response = await fetch(
            `${authConfig.internalApiBaseUrl}${authConfig.paths.refresh}`,
            {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({refresh: refreshToken}),
                signal: controller.signal,
            },
        );

        if (response.status >= 500) {
            return {kind: 'transient', reason: `server_${response.status}`};
        }

        let data:
            | {access?: string; refresh?: string; expires_in?: number; code?: string; detail?: string}
            | null = null;
        try {
            data = await response.json();
        } catch {
            data = null;
        }

        if (!response.ok) {
            return {
                kind: 'fatal',
                reason: data?.code || data?.detail || `http_${response.status}`,
            };
        }

        if (!data?.access) {
            return {kind: 'transient', reason: 'malformed_response'};
        }

        return {
            kind: 'ok',
            access: data.access,
            refresh: data.refresh,
            expiresInSec: typeof data.expires_in === 'number' ? data.expires_in : undefined,
        };
    } catch (err) {
        const reason = err instanceof Error ? err.name : 'network';
        return {kind: 'transient', reason};
    } finally {
        clearTimeout(timer);
    }
}

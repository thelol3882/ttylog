import 'server-only';

import type {IronSession} from 'iron-session';

import {authConfig} from './auth.config';
import type {SessionData} from './session';

export type AuthedRequestOutcome =
    | {kind: 'unauthenticated'}
    | {kind: 'upstream_error'}
    | {kind: 'response'; status: number; data: Record<string, unknown>};

/**
 * Shared plumbing for the several MFA/passkey MANAGEMENT routes that all
 * do the same thing: require a live access token already sealed in this
 * browser's session, forward it as `Authorization: Bearer <token>` to
 * `internalApiBaseUrl`, and hand the backend's status + body straight
 * back. NOT used by login/refresh/logout/establish/social/mfa-verify —
 * those mint or seal a session themselves and have their own response
 * shape; this is only for routes that act on an ALREADY-authenticated
 * user (TOTP status/enroll/confirm/disable/recovery-codes, passkey
 * registration).
 *
 * The access token is never read from the request body or headers here —
 * only from the sealed session — so a caller can't smuggle in someone
 * else's token.
 */
export async function authedRequest(
    session: IronSession<SessionData>,
    path: string,
    init: {method?: 'GET' | 'POST'; body?: unknown} = {},
): Promise<AuthedRequestOutcome> {
    if (!session.accessToken) return {kind: 'unauthenticated'};

    let res: Response;
    try {
        res = await fetch(`${authConfig.internalApiBaseUrl}${path}`, {
            method: init.method ?? 'GET',
            headers: {
                'Content-Type': 'application/json',
                Authorization: `Bearer ${session.accessToken}`,
            },
            body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
        });
    } catch {
        return {kind: 'upstream_error'};
    }

    const data = await res.json().catch(() => ({}));
    return {kind: 'response', status: res.status, data};
}

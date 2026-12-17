import 'server-only';

import {getIronSession, type IronSession, type SessionOptions} from 'iron-session';
import {cookies} from 'next/headers';

import {authConfig, type SessionUser} from './auth.config';

export type {SessionUser};

export interface SessionData {
    accessToken: string;
    refreshToken: string;
    accessTokenExpires: number;
    user: SessionUser;
    /**
     * Step-1-of-login MFA credential, held server-side only. Set by
     * `sealPendingMfa` when `POST /login` (or a passkey login) comes back
     * as an MFA challenge instead of a token pair; consumed and cleared by
     * `routes/mfa/verify.ts`. Never present at the same time as a real
     * `accessToken` — see `sealPendingMfa`'s comment for why it never
     * reaches the browser.
     */
    pendingMfaToken?: string;
}

function getIronSessionPassword(): string {
    const pw = process.env.IRON_SESSION_PASSWORD;
    if (pw) return pw;
    if (process.env.NODE_ENV !== 'production') {
        return 'dev-fallback-password-must-be-32-chars!!';
    }
    throw new Error('IRON_SESSION_PASSWORD env var is required in production');
}

export function getSessionOptions(): SessionOptions {
    return {
        password: getIronSessionPassword(),
        cookieName: authConfig.cookieName,
        ttl: authConfig.sessionTtlSec,
        cookieOptions: {
            httpOnly: true,
            secure: (process.env.BASE_SCHEME ?? process.env.NEXT_PUBLIC_BASE_SCHEME) === 'https',
            sameSite: 'lax',
            path: '/',
            ...(process.env.COOKIE_DOMAIN ? {domain: process.env.COOKIE_DOMAIN} : {}),
        },
    };
}

export const sessionOptions: SessionOptions = {
    get password() {
        return getIronSessionPassword();
    },
    cookieName: authConfig.cookieName,
    ttl: authConfig.sessionTtlSec,
    cookieOptions: {
        httpOnly: true,
        secure: (process.env.BASE_SCHEME ?? process.env.NEXT_PUBLIC_BASE_SCHEME) === 'https',
        sameSite: 'lax',
        path: '/',
        ...(process.env.COOKIE_DOMAIN ? {domain: process.env.COOKIE_DOMAIN} : {}),
    },
};

/**
 * Use in Server Components and Route Handlers (NOT in middleware —
 * middleware receives req+res and calls getIronSession directly; see
 * proxy.example.ts).
 */
export async function getSession() {
    return getIronSession<SessionData>(await cookies(), getSessionOptions());
}

/**
 * Seal DRF tokens + user into the session. The refresh token NEVER leaves
 * the server — this is the only place it is written. Call `await session.save()`
 * yourself after this (route templates do).
 */
export function sealSession(
    session: IronSession<SessionData>,
    params: {access: string; refresh: string; expiresInSec?: number; user: SessionUser},
): void {
    session.accessToken = params.access;
    session.refreshToken = params.refresh;
    session.accessTokenExpires = Date.now() + (Number(params.expiresInSec) || 900) * 1_000;
    session.user = params.user;
    // A real session and a pending MFA challenge are mutually exclusive —
    // clear any leftover `pendingMfaToken` (already single-use-consumed
    // backend-side by the time this runs) so it doesn't sit in the sealed
    // cookie any longer than it has to.
    session.pendingMfaToken = undefined;
}

/**
 * Seal a pending-login `mfa_token` server-side instead of returning it to
 * the browser.
 *
 * `mfa_token` is a credential in its own right (short-lived, single-use,
 * bound to one user — see the backend's `MFATokenService`): its holder can
 * attempt the second login factor for that user. The same reasoning that
 * keeps the refresh token out of every response body applies here — the
 * browser never needs to hold this value, it only needs to know "show the
 * code-entry screen next", so it never leaves this route. Deliberately
 * does NOT set `accessToken`/`refreshToken`/`user`: the browser is not
 * logged in until `routes/mfa/verify.ts` redeems this token with a code.
 */
export function sealPendingMfa(session: IronSession<SessionData>, mfaToken: string): void {
    session.pendingMfaToken = mfaToken;
}

/** Clear the pending MFA credential once it's been redeemed (or abandoned). */
export function clearPendingMfa(session: IronSession<SessionData>): void {
    session.pendingMfaToken = undefined;
}

/**
 * Pure discrimination helpers for the "either a session or an MFA
 * challenge" response shape the backend returns from BOTH `POST /login`
 * and `POST /passkeys/authentication/verify` (see `MFAChallengeOutputSerializer`
 * / `TokenPairOutputSerializer` in the backend's `auth_service`). Shared —
 * not duplicated — between `routes/login.ts` and
 * `routes/passkeys/authentication/verify.ts` (via `loginResponse.ts`) so
 * both routes, and their tests, exercise the exact same logic.
 *
 * No `server-only` here — these are plain functions over plain data, safe
 * to import from a test file without any Next.js/React runtime.
 */

/** Step-1 login response shape when the account has TOTP enabled. */
export interface MfaChallengeBody {
    mfa_required: true;
    mfa_token: string;
}

/** The DRF `TokenPair` response shape — a completed login. */
export interface TokenPairBody {
    access: string;
    refresh: string;
    expires_in?: number;
    user: Record<string, unknown>;
}

export function isMfaChallenge(data: unknown): data is MfaChallengeBody {
    if (typeof data !== 'object' || data === null) return false;
    const rec = data as Record<string, unknown>;
    return rec.mfa_required === true && typeof rec.mfa_token === 'string' && rec.mfa_token.length > 0;
}

export function isTokenPair(data: unknown): data is TokenPairBody {
    if (typeof data !== 'object' || data === null) return false;
    const rec = data as Record<string, unknown>;
    return (
        typeof rec.access === 'string' &&
        rec.access.length > 0 &&
        typeof rec.refresh === 'string' &&
        rec.refresh.length > 0 &&
        typeof rec.user === 'object' &&
        rec.user !== null
    );
}

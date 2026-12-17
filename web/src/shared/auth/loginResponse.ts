import 'server-only';

import type {IronSession} from 'iron-session';

import {authConfig} from './auth.config';
import {isMfaChallenge, isTokenPair} from './mfaChallenge';
import {sealPendingMfa, sealSession, type SessionData} from './session';

/**
 * Shared "seal a session, or seal a pending MFA challenge" handling for
 * every BFF route whose backend call can come back as either a
 * `TokenPair` or an `MFAChallenge`: `routes/login.ts` and
 * `routes/passkeys/authentication/verify.ts`. Both routes call this
 * instead of duplicating the discrimination + sealing logic, so there's
 * exactly one place that can get "which branch seals what" wrong.
 *
 * Mutates `session` and calls `session.save()` itself — callers pass the
 * session they already fetched and return the `Response` this produces
 * directly. Never echoes `data.refresh` or `data.mfa_token` in the
 * `Response` it builds; only `sealSession`/`sealPendingMfa` ever see them.
 */
export async function resolveLoginLikeResponse(
    session: IronSession<SessionData>,
    data: unknown,
): Promise<Response> {
    if (isMfaChallenge(data)) {
        sealPendingMfa(session, data.mfa_token);
        await session.save();
        return Response.json({mfaRequired: true});
    }

    if (isTokenPair(data)) {
        sealSession(session, {
            access: data.access,
            refresh: data.refresh,
            expiresInSec: data.expires_in,
            user: authConfig.mapLoginUser(data.user),
        });
        await session.save();
        return Response.json({
            user: session.user,
            accessToken: data.access,
            accessTokenExpires: session.accessTokenExpires,
        });
    }

    // Neither recognised shape — a malformed 2xx from the backend. Don't
    // guess; surface it as a server error rather than silently no-op-ing.
    return Response.json({error: 'malformed_response'}, {status: 502});
}

// Copy to: src/app/api/auth/mfa/verify/route.ts
//
// Step 2 of a TOTP-gated login. Works identically whether step 1 was a
// password login (routes/login.ts) or a passkey login
// (routes/passkeys/authentication/verify.ts) — both seal the same
// `pendingMfaToken` session field on their MFA-challenge branch, and this
// is the one place that redeems it.
import 'server-only';

import {authConfig} from '@/shared/auth/auth.config';
import {assertSameOrigin} from '@/shared/auth/csrf';
import {resolveLoginLikeResponse} from '@/shared/auth/loginResponse';
import {getSession} from '@/shared/auth/session';

export const runtime = 'nodejs';

export async function POST(req: Request): Promise<Response> {
    const csrfError = assertSameOrigin(req);
    if (csrfError) return csrfError;

    const session = await getSession();
    const mfaToken = session.pendingMfaToken;
    if (!mfaToken) {
        // No pending challenge in THIS browser's session — it never
        // started one, the cookie expired, or this is a stray request.
        // Same generic error code the backend uses for every MFA failure
        // (wrong code, unknown token, locked out) so nothing here leaks
        // which case it is.
        return Response.json({error: 'invalid_mfa'}, {status: 401});
    }

    let body: {code: string};
    try {
        body = await req.json();
    } catch {
        return Response.json({error: 'Bad request'}, {status: 400});
    }

    let drfRes: Response;
    try {
        drfRes = await fetch(`${authConfig.internalApiBaseUrl}${authConfig.paths.loginMfaVerify}`, {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            // `code` may be a 6-digit TOTP code or a recovery code — the
            // backend accepts either under this one field.
            body: JSON.stringify({mfa_token: mfaToken, code: body.code}),
        });
    } catch {
        return Response.json({error: 'upstream_error'}, {status: 502});
    }

    const data = await drfRes.json().catch(() => ({}));
    if (!drfRes.ok) {
        // A wrong code does NOT burn `mfa_token` backend-side (see the
        // backend's `AuthService.login_verify_mfa` docstring) — leave
        // `pendingMfaToken` in the cookie so the user can retry, bounded
        // by the backend's own per-token/per-user lockout. Only a genuine
        // TokenPair response (below, via resolveLoginLikeResponse) clears
        // it — by overwriting the whole session with sealSession's fields.
        const headers: Record<string, string> = {'Content-Type': 'application/json'};
        const retryAfter = drfRes.headers.get('Retry-After');
        if (retryAfter) headers['Retry-After'] = retryAfter;
        return new Response(JSON.stringify(data), {status: drfRes.status, headers});
    }

    return resolveLoginLikeResponse(session, data);
}

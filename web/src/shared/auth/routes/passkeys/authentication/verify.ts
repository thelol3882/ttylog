// Copy to: src/app/api/auth/passkeys/authentication/verify/route.ts
//
// Unauthenticated. Body: {credential} — the EXACT JSON
// `navigator.credentials.get()`'s result serialises to; see webauthn.ts.
// Mirrors routes/login.ts's two possible outcomes: a completed session,
// or — if the passkey didn't assert user verification AND the account
// has TOTP enabled — an MFA challenge, sealed server-side exactly like a
// password login's (see loginResponse.ts). The SAME
// routes/mfa/verify.ts handles step 2 regardless of which login path
// (password or passkey) produced the challenge.
import 'server-only';

import {authConfig} from '@/shared/auth/auth.config';
import {assertSameOrigin} from '@/shared/auth/csrf';
import {resolveLoginLikeResponse} from '@/shared/auth/loginResponse';
import {getSession} from '@/shared/auth/session';

export const runtime = 'nodejs';

export async function POST(req: Request): Promise<Response> {
    const csrfError = assertSameOrigin(req);
    if (csrfError) return csrfError;

    let body: {credential: unknown};
    try {
        body = await req.json();
    } catch {
        return Response.json({error: 'Bad request'}, {status: 400});
    }

    let drfRes: Response;
    try {
        drfRes = await fetch(
            `${authConfig.internalApiBaseUrl}${authConfig.paths.passkeyAuthenticationVerify}`,
            {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({credential: body.credential}),
            },
        );
    } catch {
        return Response.json({error: 'upstream_error'}, {status: 502});
    }

    const data = await drfRes.json().catch(() => ({}));
    if (!drfRes.ok) {
        return Response.json(data, {status: drfRes.status});
    }

    const session = await getSession();
    return resolveLoginLikeResponse(session, data);
}

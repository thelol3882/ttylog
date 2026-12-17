// Copy to: src/app/api/auth/login/route.ts
import 'server-only';

import {authConfig} from '@/shared/auth/auth.config';
import {assertSameOrigin} from '@/shared/auth/csrf';
import {resolveLoginLikeResponse} from '@/shared/auth/loginResponse';
import {getSession} from '@/shared/auth/session';

export const runtime = 'nodejs';

export async function POST(req: Request): Promise<Response> {
    const csrfError = assertSameOrigin(req);
    if (csrfError) return csrfError;

    let body: {email: string; password: string};
    try {
        body = await req.json();
    } catch {
        return Response.json({error: 'Bad request'}, {status: 400});
    }

    let drfRes: Response;
    try {
        drfRes = await fetch(`${authConfig.internalApiBaseUrl}${authConfig.paths.login}`, {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({email: body.email, password: body.password}),
        });
    } catch {
        return Response.json({error: 'upstream_error'}, {status: 502});
    }

    const data = await drfRes.json().catch(() => ({}));
    if (!drfRes.ok) {
        // Pass through DRF status + body (validation errors, throttling).
        const headers: Record<string, string> = {'Content-Type': 'application/json'};
        const retryAfter = drfRes.headers.get('Retry-After');
        if (retryAfter) headers['Retry-After'] = retryAfter;
        return new Response(JSON.stringify(data), {status: drfRes.status, headers});
    }

    // Either seals the real session, or — if this account has TOTP enabled
    // and `data` is `{mfa_required: true, mfa_token}` — seals `mfa_token`
    // server-side and returns only `{mfaRequired: true}`. The refresh token
    // (and, on the MFA branch, the mfa_token) NEVER leave this route; see
    // `loginResponse.ts` / `session.ts`'s `sealPendingMfa` for why.
    const session = await getSession();
    return resolveLoginLikeResponse(session, data);
}

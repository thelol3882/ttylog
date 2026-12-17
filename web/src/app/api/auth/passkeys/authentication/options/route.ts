// Copy to: src/app/api/auth/passkeys/authentication/options/route.ts
//
// Unauthenticated (this IS how you log in) — generates a usernameless
// PublicKeyCredentialRequestOptionsJSON. Forward the response body as-is
// to `navigator.credentials.get({publicKey: ...})` — see webauthn.ts.
import 'server-only';

import {authConfig} from '@/shared/auth/auth.config';
import {assertSameOrigin} from '@/shared/auth/csrf';

export const runtime = 'nodejs';

export async function POST(req: Request): Promise<Response> {
    const csrfError = assertSameOrigin(req);
    if (csrfError) return csrfError;

    let drfRes: Response;
    try {
        drfRes = await fetch(
            `${authConfig.internalApiBaseUrl}${authConfig.paths.passkeyAuthenticationOptions}`,
            {method: 'POST', headers: {'Content-Type': 'application/json'}},
        );
    } catch {
        return Response.json({error: 'upstream_error'}, {status: 502});
    }

    const data = await drfRes.json().catch(() => ({}));
    return Response.json(data, {status: drfRes.status});
}

// Copy to: src/app/api/auth/passkeys/registration/options/route.ts
//
// Authenticated: generates a PublicKeyCredentialCreationOptionsJSON for
// adding a passkey to the SIGNED-IN user. Forward the response body
// as-is to `navigator.credentials.create({publicKey: ...})` in the
// browser — see webauthn.ts for the exact call and encoding.
//
// The options payload (challenge, rp, user.id, excludeCredentials, ...)
// is not secret the way a refresh token or mfa_token is: it's the public
// half of a WebAuthn ceremony the browser MUST see verbatim to create a
// credential, it's single-use, and the backend's verify step rejects a
// stale/reused challenge. Returning it to the browser is the "genuinely
// has to reach the browser" case this package's secret-material rule
// carves out.
import 'server-only';

import {authConfig} from '@/shared/auth/auth.config';
import {assertSameOrigin} from '@/shared/auth/csrf';
import {authedRequest} from '@/shared/auth/authedFetch';
import {getSession} from '@/shared/auth/session';

export const runtime = 'nodejs';

export async function POST(req: Request): Promise<Response> {
    const csrfError = assertSameOrigin(req);
    if (csrfError) return csrfError;

    const session = await getSession();
    const outcome = await authedRequest(session, authConfig.paths.passkeyRegistrationOptions, {
        method: 'POST',
    });

    if (outcome.kind === 'unauthenticated') {
        return Response.json({error: 'unauthenticated'}, {status: 401});
    }
    if (outcome.kind === 'upstream_error') {
        return Response.json({error: 'upstream_error'}, {status: 502});
    }
    return Response.json(outcome.data, {status: outcome.status});
}

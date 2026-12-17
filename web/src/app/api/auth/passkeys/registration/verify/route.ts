// Copy to: src/app/api/auth/passkeys/registration/verify/route.ts
//
// Authenticated. Body: {credential, name?} where `credential` is the
// EXACT JSON `navigator.credentials.create()`'s result serialises to
// (via its own `.toJSON()`, or `@simplewebauthn/browser`'s
// `startRegistration()`) — see webauthn.ts for the full walkthrough and
// the encoding mistakes that most commonly break this. This route does
// not inspect or reshape `credential`; it forwards it byte-for-byte.
import 'server-only';

import {authConfig} from '@/shared/auth/auth.config';
import {assertSameOrigin} from '@/shared/auth/csrf';
import {authedRequest} from '@/shared/auth/authedFetch';
import {getSession} from '@/shared/auth/session';

export const runtime = 'nodejs';

export async function POST(req: Request): Promise<Response> {
    const csrfError = assertSameOrigin(req);
    if (csrfError) return csrfError;

    let body: {credential: unknown; name?: string};
    try {
        body = await req.json();
    } catch {
        return Response.json({error: 'Bad request'}, {status: 400});
    }

    const session = await getSession();
    const outcome = await authedRequest(session, authConfig.paths.passkeyRegistrationVerify, {
        method: 'POST',
        body: {credential: body.credential, name: body.name ?? ''},
    });

    if (outcome.kind === 'unauthenticated') {
        return Response.json({error: 'unauthenticated'}, {status: 401});
    }
    if (outcome.kind === 'upstream_error') {
        return Response.json({error: 'upstream_error'}, {status: 502});
    }
    return Response.json(outcome.data, {status: outcome.status});
}

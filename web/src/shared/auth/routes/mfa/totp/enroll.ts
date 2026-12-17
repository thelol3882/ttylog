// Copy to: src/app/api/auth/mfa/totp/enroll/route.ts
//
// Generates a fresh TOTP secret + `otpauth://` provisioning URI. THE URI
// CONTAINS THE SHARED SECRET IN FULL
// (`otpauth://totp/Issuer:user@example.com?secret=BASE32SECRET...`). It
// reaches the browser here because the user must scan it (as a QR code)
// or read it (manual entry fallback) to set up their authenticator app —
// there is no way to complete enrolment without the user seeing it once.
//
// This layer must never log it, cache it, or persist it anywhere: no
// console.log of the request/response, no analytics event, no
// error-reporting breadcrumb that captures the response body. Treat this
// response exactly like you would a plaintext password — display it,
// then let it go out of scope. The UI that renders it should not persist
// it either (no localStorage, no Redux store slice that outlives the
// enrolment screen) — the secret only needs to exist in memory long
// enough for the user to scan/copy it before confirming with a code.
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
    const outcome = await authedRequest(session, authConfig.paths.mfaTotpEnroll, {method: 'POST'});

    if (outcome.kind === 'unauthenticated') {
        return Response.json({error: 'unauthenticated'}, {status: 401});
    }
    if (outcome.kind === 'upstream_error') {
        return Response.json({error: 'upstream_error'}, {status: 502});
    }
    return Response.json(outcome.data, {status: outcome.status});
}

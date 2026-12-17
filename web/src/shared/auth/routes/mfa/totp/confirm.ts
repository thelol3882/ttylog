// Copy to: src/app/api/auth/mfa/totp/confirm/route.ts
//
// Body: {code}. Proves possession of the secret from `enroll.ts` and
// mints the recovery codes. It does NOT enable TOTP — `activate.ts` does.
//
// On success the response carries TEN RECOVERY CODES — THIS IS THE ONLY
// TIME THEY ARE EVER RETRIEVABLE. The backend stores them hashed (same as
// a password); there is no "view my recovery codes again" endpoint, by
// design.
//
// WHOEVER WIRES THE UI FOR THIS ROUTE: do not render these codes in a
// toast, a snackbar, or anything that auto-dismisses or is easy to miss.
// Show them in a persistent view with a copy/download action, and put an
// explicit "I have saved these codes" confirmation in front of
// `activate.ts`. That ordering is the whole design: until activate lands,
// TOTP is not enforced, so a user who closes the tab here loses nothing
// and can start again. Enabling on this call instead would strand them
// with TOTP enforced and codes they never saw — one lost authenticator
// from a permanent lockout, and this package implies no support-desk
// recovery path for that.
import 'server-only';

import {authConfig} from '@/shared/auth/auth.config';
import {assertSameOrigin} from '@/shared/auth/csrf';
import {authedRequest} from '@/shared/auth/authedFetch';
import {getSession} from '@/shared/auth/session';

export const runtime = 'nodejs';

export async function POST(req: Request): Promise<Response> {
    const csrfError = assertSameOrigin(req);
    if (csrfError) return csrfError;

    let body: {code: string};
    try {
        body = await req.json();
    } catch {
        return Response.json({error: 'Bad request'}, {status: 400});
    }

    const session = await getSession();
    const outcome = await authedRequest(session, authConfig.paths.mfaTotpConfirm, {
        method: 'POST',
        body: {code: body.code},
    });

    if (outcome.kind === 'unauthenticated') {
        return Response.json({error: 'unauthenticated'}, {status: 401});
    }
    if (outcome.kind === 'upstream_error') {
        return Response.json({error: 'upstream_error'}, {status: 502});
    }
    return Response.json(outcome.data, {status: outcome.status});
}

// Copy to: src/app/api/auth/mfa/totp/activate/route.ts
//
// No body. This is the user's "I have saved my recovery codes"
// acknowledgement, and it is what actually enables TOTP — `confirm.ts`
// only proves the secret and returns the codes.
//
// The split exists so that abandoning the recovery-code screen is safe:
// until this call lands, TOTP is not enforced and the enrolment can simply
// be started again. Wire it to the button behind the "I have saved these"
// checkbox, and do not call it on mount or on unload.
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
    const outcome = await authedRequest(session, authConfig.paths.mfaTotpActivate, {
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

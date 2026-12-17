// Copy to: src/app/api/auth/mfa/totp/status/route.ts
//
// Read-only, so no `assertSameOrigin` (matches routes/session.ts — GETs
// aren't the CSRF-relevant surface; see csrf.ts's docstring).
import 'server-only';

import {authConfig} from '@/shared/auth/auth.config';
import {authedRequest} from '@/shared/auth/authedFetch';
import {getSession} from '@/shared/auth/session';

export const runtime = 'nodejs';

export async function GET(): Promise<Response> {
    const session = await getSession();
    const outcome = await authedRequest(session, authConfig.paths.mfaTotpStatus);

    if (outcome.kind === 'unauthenticated') {
        return Response.json({error: 'unauthenticated'}, {status: 401});
    }
    if (outcome.kind === 'upstream_error') {
        return Response.json({error: 'upstream_error'}, {status: 502});
    }
    return Response.json(outcome.data, {status: outcome.status});
}

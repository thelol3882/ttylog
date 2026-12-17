// Copy to: src/app/api/auth/mfa/totp/disable/route.ts
//
// Body: {password?, code?} — the backend requires at least one (either
// the account password or a valid TOTP/recovery code) as re-proof of
// identity before turning MFA off; it 400s if both are empty.
import 'server-only';

import {authConfig} from '@/shared/auth/auth.config';
import {assertSameOrigin} from '@/shared/auth/csrf';
import {authedRequest} from '@/shared/auth/authedFetch';
import {getSession} from '@/shared/auth/session';

export const runtime = 'nodejs';

export async function POST(req: Request): Promise<Response> {
    const csrfError = assertSameOrigin(req);
    if (csrfError) return csrfError;

    let body: {password?: string; code?: string};
    try {
        body = await req.json();
    } catch {
        return Response.json({error: 'Bad request'}, {status: 400});
    }

    const session = await getSession();
    const outcome = await authedRequest(session, authConfig.paths.mfaTotpDisable, {
        method: 'POST',
        body: {password: body.password ?? '', code: body.code ?? ''},
    });

    if (outcome.kind === 'unauthenticated') {
        return Response.json({error: 'unauthenticated'}, {status: 401});
    }
    if (outcome.kind === 'upstream_error') {
        return Response.json({error: 'upstream_error'}, {status: 502});
    }
    return Response.json(outcome.data, {status: outcome.status});
}

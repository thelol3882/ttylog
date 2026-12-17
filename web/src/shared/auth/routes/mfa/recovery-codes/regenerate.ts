// Copy to: src/app/api/auth/mfa/recovery-codes/regenerate/route.ts
//
// Body: {password?, code?} — one of them is required. Invalidates the
// current batch of recovery codes and mints a fresh ten. Same
// ONE-TIME-DISPLAY rule as routes/mfa/totp/confirm.ts's response — see that
// file's comment; it applies verbatim here.
//
// The re-proof is not optional politeness: regenerating voids every code
// the owner has saved, so a hijacked session could use it to strip the
// account's fallback factor and take one of its own — and the owner only
// finds out when a code they saved stops working. Collect the password (or
// a current code) in the UI before calling this.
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
    const outcome = await authedRequest(session, authConfig.paths.mfaRecoveryCodesRegenerate, {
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

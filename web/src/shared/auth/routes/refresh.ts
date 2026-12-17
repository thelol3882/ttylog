// Copy to: src/app/api/auth/refresh/route.ts
import 'server-only';

import {assertSameOrigin} from '@/shared/auth/csrf';
import {performRefresh} from '@/shared/auth/refresh';
import {getSession} from '@/shared/auth/session';

export const runtime = 'nodejs';

export async function POST(req: Request): Promise<Response> {
    const csrfError = assertSameOrigin(req);
    if (csrfError) return csrfError;

    const session = await getSession();
    if (!session.refreshToken) {
        return Response.json({error: 'fatal'}, {status: 401});
    }

    const outcome = await performRefresh(session.refreshToken);

    if (outcome.kind === 'ok') {
        session.accessToken = outcome.access;
        session.refreshToken = outcome.refresh ?? session.refreshToken;
        session.accessTokenExpires = Date.now() + (outcome.expiresInSec ?? 900) * 1_000;
        await session.save();
        return Response.json({
            accessToken: outcome.access,
            accessTokenExpires: session.accessTokenExpires,
        });
    }

    if (outcome.kind === 'fatal') {
        await session.destroy();
        return Response.json({error: 'fatal'}, {status: 401});
    }

    // Transient: backend down / timeout. DO NOT touch the cookie.
    return Response.json({error: 'transient'});
}

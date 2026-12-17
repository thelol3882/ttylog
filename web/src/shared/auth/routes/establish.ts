// Copy to: src/app/api/auth/establish/route.ts
import 'server-only';

import {authConfig} from '@/shared/auth/auth.config';
import {assertSameOrigin} from '@/shared/auth/csrf';
import {getSession, sealSession} from '@/shared/auth/session';

export const runtime = 'nodejs';

interface EstablishBody {
    access: string;
    refresh: string;
    expires_in: number;
    user: Record<string, unknown>;
}

/**
 * POST /api/auth/establish
 *
 * For flows where the client already holds DRF tokens (e.g. accept-invite
 * registration that returns tokens directly). Seals the provided tokens into
 * the iron-session cookie. Drop this route if your project has no such flow.
 */
export async function POST(req: Request): Promise<Response> {
    const csrfError = assertSameOrigin(req);
    if (csrfError) return csrfError;

    let body: EstablishBody;
    try {
        body = await req.json();
    } catch {
        return Response.json({error: 'Bad request'}, {status: 400});
    }

    if (!body.access || !body.refresh || !body.user?.id) {
        return Response.json({error: 'Missing required fields'}, {status: 400});
    }

    const session = await getSession();
    sealSession(session, {
        access: body.access,
        refresh: body.refresh,
        expiresInSec: body.expires_in,
        user: authConfig.mapLoginUser(body.user),
    });
    await session.save();

    return Response.json({user: session.user});
}

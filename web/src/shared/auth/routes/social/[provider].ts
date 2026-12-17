// Copy to: src/app/api/auth/social/[provider]/route.ts
//
// One handler for every social provider. The frontend POSTs the provider
// credential (Google ID token, Apple identity token, etc.) to
// `/api/auth/social/<provider>`; this route forwards it to
// `${internalApiBaseUrl}${paths.social}/<provider>/` for DRF verification.
//
// If you prefer one route per provider, copy this into
// src/app/api/auth/social/google/route.ts and hardcode `provider = 'google'`
// instead of reading it from params.
import 'server-only';

import {authConfig} from '@/shared/auth/auth.config';
import {assertSameOrigin} from '@/shared/auth/csrf';
import {getSession, sealSession} from '@/shared/auth/session';

export const runtime = 'nodejs';

// Allow-list the providers your backend actually verifies.
const ALLOWED_PROVIDERS = new Set(['google', 'apple']);

export async function POST(
    req: Request,
    {params}: {params: Promise<{provider: string}>},
): Promise<Response> {
    const csrfError = assertSameOrigin(req);
    if (csrfError) return csrfError;

    const {provider} = await params;
    if (!ALLOWED_PROVIDERS.has(provider)) {
        return Response.json({error: 'unknown_provider'}, {status: 404});
    }

    let body: {credential: string};
    try {
        body = await req.json();
    } catch {
        return Response.json({error: 'Bad request'}, {status: 400});
    }

    let drfRes: Response;
    try {
        drfRes = await fetch(
            `${authConfig.internalApiBaseUrl}${authConfig.paths.social}/${provider}/`,
            {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({credential: body.credential}),
            },
        );
    } catch {
        return Response.json({error: 'upstream_error'}, {status: 502});
    }

    const data = await drfRes.json().catch(() => ({}));
    if (!drfRes.ok) {
        return Response.json(data, {status: drfRes.status});
    }

    const session = await getSession();
    sealSession(session, {
        access: data.access,
        refresh: data.refresh,
        expiresInSec: data.expires_in,
        user: authConfig.mapLoginUser(data.user),
    });
    await session.save();

    return Response.json({
        user: session.user,
        accessToken: data.access,
        accessTokenExpires: session.accessTokenExpires,
    });
}

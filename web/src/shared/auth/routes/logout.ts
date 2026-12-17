// Copy to: src/app/api/auth/logout/route.ts
import 'server-only';

import {authConfig} from '@/shared/auth/auth.config';
import {assertSameOrigin} from '@/shared/auth/csrf';
import {getSession} from '@/shared/auth/session';

export const runtime = 'nodejs';

export async function POST(req: Request): Promise<Response> {
    const csrfError = assertSameOrigin(req);
    if (csrfError) return csrfError;

    const session = await getSession();
    const refreshToken = session.refreshToken;

    if (refreshToken) {
        // The DRF logout endpoint is typically IsAuthenticated (it verifies the
        // refresh belongs to the actor before blacklisting it), so send the
        // access token as Bearer — without it the call 401s and nothing is
        // revoked server-side. Best-effort: destroy the local session regardless.
        try {
            await fetch(`${authConfig.internalApiBaseUrl}${authConfig.paths.logout}`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    ...(session.accessToken
                        ? {Authorization: `Bearer ${session.accessToken}`}
                        : {}),
                },
                body: JSON.stringify({refresh: refreshToken}),
            });
        } catch {
            // Best-effort blacklist; destroy the local session regardless.
        }
    }

    await session.destroy();
    return Response.json({ok: true});
}

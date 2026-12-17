import 'server-only';

/**
 * CSRF guard for mutating BFF routes. Compares the `Origin` header host to
 * the request host. Returns a 403 Response on mismatch, null on success.
 *
 * Absent Origin (same-origin simple requests, server-side calls) is allowed.
 * The session cookie is SameSite=Lax, so this Origin check is the second
 * layer against cross-site POSTs to the BFF.
 */
export function assertSameOrigin(req: Request): Response | null {
    const origin = req.headers.get('origin');
    if (!origin) return null; // absent = same-origin simple request

    try {
        const host = req.headers.get('host') || new URL(req.url).host;
        const originHost = new URL(origin).host;
        if (originHost !== host) {
            return Response.json(
                {error: 'CSRF: cross-origin request rejected'},
                {status: 403},
            );
        }
    } catch {
        return Response.json({error: 'CSRF: invalid origin header'}, {status: 403});
    }

    return null;
}

import "server-only";

import { authConfig } from "@/shared/auth/auth.config";
import { assertSameOrigin } from "@/shared/auth/csrf";
import { getSession } from "@/shared/auth/session";

export const runtime = "nodejs";

export async function POST(req: Request): Promise<Response> {
  const csrfError = assertSameOrigin(req);
  if (csrfError) return csrfError;

  const session = await getSession();
  const refreshToken = session.refreshToken;

  if (refreshToken) {
    try {
      await fetch(`${authConfig.internalApiBaseUrl}${authConfig.paths.logout}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(session.accessToken ? { Authorization: `Bearer ${session.accessToken}` } : {}),
        },
        body: JSON.stringify({ refresh: refreshToken }),
      });
    } catch {
      // Best-effort revoke; destroy local cookie regardless.
    }
  }

  await session.destroy();
  return Response.json({ ok: true });
}

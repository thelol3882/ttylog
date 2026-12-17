import "server-only";

import { authConfig } from "@/shared/auth/auth.config";
import { authedRequest } from "@/shared/auth/authedFetch";
import { assertSameOrigin } from "@/shared/auth/csrf";
import { performRefresh, REFRESH_WINDOW_MS } from "@/shared/auth/refresh";
import { getSession } from "@/shared/auth/session";

export const runtime = "nodejs";

export async function POST(req: Request): Promise<Response> {
  const csrfError = assertSameOrigin(req);
  if (csrfError) return csrfError;

  const session = await getSession();
  if (!session.accessToken) {
    return Response.json({ code: "not_authenticated" }, { status: 401 });
  }

  if (session.refreshToken && session.accessTokenExpires - Date.now() < REFRESH_WINDOW_MS) {
    const outcome = await performRefresh(session.refreshToken);
    if (outcome.kind === "ok") {
      session.accessToken = outcome.access;
      session.refreshToken = outcome.refresh ?? session.refreshToken;
      session.accessTokenExpires = Date.now() + (outcome.expiresInSec ?? 900) * 1_000;
      await session.save();
    } else if (outcome.kind === "fatal") {
      await session.destroy();
      return Response.json({ code: "not_authenticated" }, { status: 401 });
    }
  }

  const res = await authedRequest(session, authConfig.paths.wsTicket, { method: "POST" });
  if (res.kind === "unauthenticated") {
    return Response.json({ code: "not_authenticated" }, { status: 401 });
  }
  if (res.kind === "upstream_error") {
    return Response.json({ code: "upstream_error" }, { status: 502 });
  }
  return Response.json(res.data, { status: res.status });
}

import "server-only";

import { performRefresh, REFRESH_WINDOW_MS } from "@/shared/auth/refresh";
import { getSession } from "@/shared/auth/session";

export const runtime = "nodejs";

export async function GET(): Promise<Response> {
  const session = await getSession();

  if (!session.accessToken) {
    return Response.json({ user: null });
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
      return Response.json({ user: null });
    }
  }

  return Response.json({
    user: session.user,
    accessToken: session.accessToken,
    accessTokenExpires: session.accessTokenExpires,
  });
}

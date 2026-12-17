import "server-only";

import { authConfig } from "@/shared/auth/auth.config";
import { assertSameOrigin } from "@/shared/auth/csrf";
import { resolveLoginLikeResponse } from "@/shared/auth/loginResponse";
import { getSession } from "@/shared/auth/session";

export const runtime = "nodejs";

function normalizeLoginEmail(input: {
  email?: string;
  nick?: string;
  identifier?: string;
}): string {
  const raw = (input.identifier ?? input.nick ?? input.email ?? "").trim().toLowerCase();
  if (!raw) return "";
  if (raw.includes("@") && !raw.startsWith("@")) {
    return raw;
  }
  const cleanNick = raw.replace(/^@/, "");
  return `${cleanNick}@${authConfig.emailDomain}`;
}

export async function POST(req: Request): Promise<Response> {
  const csrfError = assertSameOrigin(req);
  if (csrfError) return csrfError;

  let body: { email?: string; nick?: string; identifier?: string; password?: string };
  try {
    body = await req.json();
  } catch {
    return Response.json({ code: "invalid", message: "Bad request" }, { status: 400 });
  }

  const email = normalizeLoginEmail(body);
  const password = typeof body.password === "string" ? body.password : "";

  let backendRes: Response;
  try {
    backendRes = await fetch(`${authConfig.internalApiBaseUrl}${authConfig.paths.login}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });
  } catch {
    return Response.json({ code: "upstream_error", message: "Backend unavailable" }, { status: 502 });
  }

  const data = await backendRes.json().catch(() => ({}));
  if (!backendRes.ok) {
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    const retryAfter = backendRes.headers.get("Retry-After");
    if (retryAfter) headers["Retry-After"] = retryAfter;
    return new Response(JSON.stringify(data), { status: backendRes.status, headers });
  }

  const session = await getSession();
  return resolveLoginLikeResponse(session, data);
}

import "server-only";

import { authConfig } from "@/shared/auth/auth.config";
import { assertSameOrigin } from "@/shared/auth/csrf";
import { resolveLoginLikeResponse } from "@/shared/auth/loginResponse";
import { getSession } from "@/shared/auth/session";

export const runtime = "nodejs";

export async function POST(req: Request): Promise<Response> {
  const csrfError = assertSameOrigin(req);
  if (csrfError) return csrfError;

  let body: { nick?: string; password?: string; bio?: string };
  try {
    body = await req.json();
  } catch {
    return Response.json({ code: "invalid", message: "Bad request" }, { status: 400 });
  }

  let regRes: Response;
  try {
    regRes = await fetch(`${authConfig.internalApiBaseUrl}${authConfig.paths.register}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        nick: body.nick ?? "",
        password: body.password ?? "",
        bio: body.bio ?? "",
      }),
    });
  } catch {
    return Response.json({ code: "upstream_error", message: "Backend unavailable" }, { status: 502 });
  }

  const regData = (await regRes.json().catch(() => ({}))) as {
    email?: string;
    profile?: Record<string, unknown>;
  };
  if (!regRes.ok) {
    return new Response(JSON.stringify(regData), {
      status: regRes.status,
      headers: { "Content-Type": "application/json" },
    });
  }

  // Mint tokens via the single authoritative auth_service login path.
  let loginRes: Response;
  try {
    loginRes = await fetch(`${authConfig.internalApiBaseUrl}${authConfig.paths.login}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: regData.email,
        password: body.password ?? "",
      }),
    });
  } catch {
    return Response.json({ code: "upstream_error", message: "Backend unavailable" }, { status: 502 });
  }

  const loginData = await loginRes.json().catch(() => ({}));
  if (!loginRes.ok) {
    return new Response(JSON.stringify(loginData), {
      status: loginRes.status,
      headers: { "Content-Type": "application/json" },
    });
  }

  const session = await getSession();
  const sealed = await resolveLoginLikeResponse(session, loginData);
  const sealedJson = (await sealed.json()) as Record<string, unknown>;
  return Response.json({ ...sealedJson, profile: regData.profile }, { status: 201 });
}

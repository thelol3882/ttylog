import type { SessionUser } from "@/shared/auth/types";

export interface AuthActionResult {
  ok: boolean;
  user?: SessionUser;
  accessToken?: string;
  accessTokenExpires?: number;
  profile?: {
    nick: string;
    subdomain_url: string;
    bio: string;
  };
  errorCode?: string;
  errorMessage?: string;
}

export async function bffFetchSession(): Promise<{
  user: SessionUser | null;
  accessToken?: string;
  accessTokenExpires?: number;
}> {
  const res = await fetch("/api/auth/session", {
    method: "GET",
    credentials: "same-origin",
    cache: "no-store",
  });
  if (!res.ok) return { user: null };
  return (await res.json()) as {
    user: SessionUser | null;
    accessToken?: string;
    accessTokenExpires?: number;
  };
}

export async function bffLogin(identifier: string, password: string): Promise<AuthActionResult> {
  const res = await fetch("/api/auth/login", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ identifier, password }),
  });
  const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
  if (!res.ok) {
    return {
      ok: false,
      errorCode: typeof data.code === "string" ? data.code : "invalid_credentials",
      errorMessage: typeof data.message === "string" ? data.message : "Invalid handle or password.",
    };
  }
  return {
    ok: true,
    user: data.user as SessionUser,
    accessToken: String(data.accessToken),
    accessTokenExpires: Number(data.accessTokenExpires),
  };
}

export async function bffRegister(
  nick: string,
  password: string,
  bio = "",
): Promise<AuthActionResult> {
  const res = await fetch("/api/auth/register", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ nick, password, bio }),
  });
  const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
  if (!res.ok) {
    return {
      ok: false,
      errorCode: typeof data.code === "string" ? data.code : "error",
      errorMessage: typeof data.message === "string" ? data.message : "Registration failed.",
    };
  }
  return {
    ok: true,
    user: data.user as SessionUser,
    accessToken: String(data.accessToken),
    accessTokenExpires: Number(data.accessTokenExpires),
    profile: data.profile as AuthActionResult["profile"],
  };
}

export async function bffLogout(): Promise<void> {
  await fetch("/api/auth/logout", {
    method: "POST",
    credentials: "same-origin",
  }).catch(() => undefined);
}

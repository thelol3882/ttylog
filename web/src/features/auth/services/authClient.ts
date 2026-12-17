import type { SessionUser } from "@/shared/auth/types";

export interface AuthActionResult {
  ok: boolean;
  mfaRequired?: boolean;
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

export interface TotpStatusResult {
  ok: boolean;
  enabled?: boolean;
  recoveryCodesRemaining?: number;
  errorCode?: string;
  errorMessage?: string;
}

export interface TotpEnrollResult {
  ok: boolean;
  secret?: string;
  otpauthUri?: string;
  errorCode?: string;
  errorMessage?: string;
}

export interface RecoveryCodesResult {
  ok: boolean;
  codes?: string[];
  errorCode?: string;
  errorMessage?: string;
}

export interface PasskeyRegisterResult {
  ok: boolean;
  id?: string;
  name?: string;
  errorCode?: string;
  errorMessage?: string;
}

function parseErr(data: Record<string, unknown>, fallback: string) {
  return {
    errorCode: typeof data.code === "string" ? data.code : "error",
    errorMessage: typeof data.message === "string" ? data.message : fallback,
  };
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
    return { ok: false, ...parseErr(data, "Invalid handle or password.") };
  }
  if (data.mfaRequired === true) {
    return { ok: true, mfaRequired: true };
  }
  return {
    ok: true,
    user: data.user as SessionUser,
    accessToken: String(data.accessToken),
    accessTokenExpires: Number(data.accessTokenExpires),
  };
}

export async function bffVerifyMfa(code: string): Promise<AuthActionResult> {
  const res = await fetch("/api/auth/mfa/verify", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code }),
  });
  const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
  if (!res.ok) {
    return { ok: false, ...parseErr(data, "Invalid MFA code.") };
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
    return { ok: false, ...parseErr(data, "Registration failed.") };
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

export async function bffTotpStatus(): Promise<TotpStatusResult> {
  const res = await fetch("/api/auth/mfa/totp/status", {
    method: "GET",
    credentials: "same-origin",
    cache: "no-store",
  });
  const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
  if (!res.ok) return { ok: false, ...parseErr(data, "Failed to fetch MFA status.") };
  return {
    ok: true,
    enabled: Boolean(data.enabled),
    recoveryCodesRemaining:
      typeof data.recovery_codes_remaining === "number"
        ? data.recovery_codes_remaining
        : undefined,
  };
}

export async function bffTotpEnroll(): Promise<TotpEnrollResult> {
  const res = await fetch("/api/auth/mfa/totp/enroll", {
    method: "POST",
    credentials: "same-origin",
  });
  const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
  if (!res.ok) return { ok: false, ...parseErr(data, "Failed to start TOTP enrollment.") };
  return {
    ok: true,
    secret: String(data.secret ?? ""),
    otpauthUri: String(data.otpauth_uri ?? ""),
  };
}

export async function bffTotpConfirm(code: string): Promise<RecoveryCodesResult> {
  const res = await fetch("/api/auth/mfa/totp/confirm", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code }),
  });
  const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
  if (!res.ok) return { ok: false, ...parseErr(data, "Invalid verification code.") };
  return {
    ok: true,
    codes: Array.isArray(data.recovery_codes) ? (data.recovery_codes as string[]) : [],
  };
}

export async function bffTotpActivate(): Promise<{ ok: boolean; errorCode?: string; errorMessage?: string }> {
  const res = await fetch("/api/auth/mfa/totp/activate", {
    method: "POST",
    credentials: "same-origin",
  });
  const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
  if (!res.ok) return { ok: false, ...parseErr(data, "Failed to activate TOTP.") };
  return { ok: true };
}

export async function bffTotpDisable(proof: {
  password?: string;
  code?: string;
}): Promise<{ ok: boolean; errorCode?: string; errorMessage?: string }> {
  const res = await fetch("/api/auth/mfa/totp/disable", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(proof),
  });
  const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
  if (!res.ok) return { ok: false, ...parseErr(data, "Failed to disable TOTP.") };
  return { ok: true };
}

export async function bffRegenerateRecoveryCodes(proof: {
  password?: string;
  code?: string;
}): Promise<RecoveryCodesResult> {
  const res = await fetch("/api/auth/mfa/recovery-codes/regenerate", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(proof),
  });
  const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
  if (!res.ok) return { ok: false, ...parseErr(data, "Failed to regenerate recovery codes.") };
  return {
    ok: true,
    codes: Array.isArray(data.recovery_codes) ? (data.recovery_codes as string[]) : [],
  };
}

interface WebAuthnPublicKeyStatic {
  parseCreationOptionsFromJSON?: (options: unknown) => PublicKeyCredentialCreationOptions;
  parseRequestOptionsFromJSON?: (options: unknown) => PublicKeyCredentialRequestOptions;
}

export async function bffRegisterPasskey(name?: string): Promise<PasskeyRegisterResult> {
  if (typeof window === "undefined" || !window.PublicKeyCredential || !navigator.credentials) {
    return { ok: false, errorCode: "unsupported", errorMessage: "WebAuthn is not supported in this browser." };
  }
  const pkc = window.PublicKeyCredential as unknown as WebAuthnPublicKeyStatic;
  if (!pkc.parseCreationOptionsFromJSON) {
    return { ok: false, errorCode: "unsupported", errorMessage: "Browser lacks WebAuthn Level 3 JSON helpers." };
  }

  const optRes = await fetch("/api/auth/passkeys/registration/options", {
    method: "POST",
    credentials: "same-origin",
  });
  const optData = (await optRes.json().catch(() => ({}))) as Record<string, unknown>;
  if (!optRes.ok) return { ok: false, ...parseErr(optData, "Failed to fetch passkey options.") };

  let cred: Credential | null;
  try {
    cred = await navigator.credentials.create({
      publicKey: pkc.parseCreationOptionsFromJSON(optData),
    });
  } catch (err) {
    const msg = err instanceof Error ? err.message : "Passkey ceremony cancelled.";
    return { ok: false, errorCode: "webauthn_aborted", errorMessage: msg };
  }
  if (!cred) {
    return { ok: false, errorCode: "webauthn_aborted", errorMessage: "No credential returned." };
  }

  const credJson = (cred as PublicKeyCredential & { toJSON: () => unknown }).toJSON();
  const verRes = await fetch("/api/auth/passkeys/registration/verify", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ credential: credJson, name: name || "Browser Passkey" }),
  });
  const verData = (await verRes.json().catch(() => ({}))) as Record<string, unknown>;
  if (!verRes.ok) return { ok: false, ...parseErr(verData, "Passkey verification failed.") };
  return {
    ok: true,
    id: String(verData.id ?? ""),
    name: String(verData.name ?? name ?? "Passkey"),
  };
}

export async function bffLoginWithPasskey(): Promise<AuthActionResult> {
  if (typeof window === "undefined" || !window.PublicKeyCredential || !navigator.credentials) {
    return { ok: false, errorCode: "unsupported", errorMessage: "WebAuthn is not supported in this browser." };
  }
  const pkc = window.PublicKeyCredential as unknown as WebAuthnPublicKeyStatic;
  if (!pkc.parseRequestOptionsFromJSON) {
    return { ok: false, errorCode: "unsupported", errorMessage: "Browser lacks WebAuthn Level 3 JSON helpers." };
  }

  const optRes = await fetch("/api/auth/passkeys/authentication/options", {
    method: "POST",
    credentials: "same-origin",
  });
  const optData = (await optRes.json().catch(() => ({}))) as Record<string, unknown>;
  if (!optRes.ok) return { ok: false, ...parseErr(optData, "Failed to fetch passkey options.") };

  let cred: Credential | null;
  try {
    cred = await navigator.credentials.get({
      publicKey: pkc.parseRequestOptionsFromJSON(optData),
    });
  } catch (err) {
    const msg = err instanceof Error ? err.message : "Passkey authentication cancelled.";
    return { ok: false, errorCode: "webauthn_aborted", errorMessage: msg };
  }
  if (!cred) {
    return { ok: false, errorCode: "webauthn_aborted", errorMessage: "No credential returned." };
  }

  const credJson = (cred as PublicKeyCredential & { toJSON: () => unknown }).toJSON();
  const verRes = await fetch("/api/auth/passkeys/authentication/verify", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ credential: credJson }),
  });
  const verData = (await verRes.json().catch(() => ({}))) as Record<string, unknown>;
  if (!verRes.ok) return { ok: false, ...parseErr(verData, "Passkey login failed.") };
  if (verData.mfaRequired === true) {
    return { ok: true, mfaRequired: true };
  }
  return {
    ok: true,
    user: verData.user as SessionUser,
    accessToken: String(verData.accessToken),
    accessTokenExpires: Number(verData.accessTokenExpires),
  };
}

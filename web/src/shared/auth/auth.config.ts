export interface SessionUser {
  id: string;
  email: string;
  nick: string;
  roles: string[];
}

export interface AuthPaths {
  login: string;
  register: string;
  refresh: string;
  logout: string;
  social: string;
  me: string;
  wsTicket: string;
  loginMfaVerify: string;
  mfaTotpStatus: string;
  mfaTotpEnroll: string;
  mfaTotpConfirm: string;
  mfaTotpActivate: string;
  mfaTotpDisable: string;
  mfaRecoveryCodesRegenerate: string;
  passkeyRegistrationOptions: string;
  passkeyRegistrationVerify: string;
  passkeyAuthenticationOptions: string;
  passkeyAuthenticationVerify: string;
}

export interface AuthConfig {
  apiBaseUrl: string;
  internalApiBaseUrl: string;
  cookieName: string;
  sessionTtlSec: number;
  refreshWindowMs: number;
  transientBackoffMs: number;
  emailDomain: string;
  paths: AuthPaths;
  mapLoginUser: (raw: Record<string, unknown>) => SessionUser;
}

function nickFromRaw(raw: Record<string, unknown>): string {
  const fullName = typeof raw.full_name === "string" ? raw.full_name.trim() : "";
  if (fullName) return fullName.toLowerCase();
  const email = typeof raw.email === "string" ? raw.email : "";
  return email.split("@")[0]?.toLowerCase() || "user";
}

export const authConfig: AuthConfig = {
  apiBaseUrl: process.env.NEXT_PUBLIC_API_URL || "",
  internalApiBaseUrl:
    process.env.INTERNAL_API_URL || process.env.NEXT_PUBLIC_API_URL || "",
  cookieName: "ttylog_auth",
  sessionTtlSec: 604_800,
  refreshWindowMs: 5 * 60 * 1_000,
  transientBackoffMs: 30_000,
  emailDomain: process.env.TTYLOG_EMAIL_DOMAIN || "ttylog.local",
  paths: {
    login: "/v1/auth/login/",
    register: "/api/v1/profiles/register/",
    refresh: "/v1/auth/token/refresh/",
    logout: "/v1/auth/logout/",
    social: "/v1/auth/social",
    me: "/v1/auth/me/",
    wsTicket: "/v1/auth/ws-ticket/",
    loginMfaVerify: "/v1/auth/login/mfa/",
    mfaTotpStatus: "/v1/auth/mfa/totp/",
    mfaTotpEnroll: "/v1/auth/mfa/totp/enroll/",
    mfaTotpConfirm: "/v1/auth/mfa/totp/confirm/",
    mfaTotpActivate: "/v1/auth/mfa/totp/activate/",
    mfaTotpDisable: "/v1/auth/mfa/totp/disable/",
    mfaRecoveryCodesRegenerate: "/v1/auth/mfa/recovery-codes/regenerate/",
    passkeyRegistrationOptions: "/v1/auth/passkeys/registration/options/",
    passkeyRegistrationVerify: "/v1/auth/passkeys/registration/verify/",
    passkeyAuthenticationOptions: "/v1/auth/passkeys/authentication/options/",
    passkeyAuthenticationVerify: "/v1/auth/passkeys/authentication/verify/",
  },
  mapLoginUser(raw): SessionUser {
    return {
      id: String(raw.id),
      email: String(raw.email),
      nick: nickFromRaw(raw),
      roles: Array.isArray(raw.roles) ? (raw.roles as string[]) : [],
    };
  },
};

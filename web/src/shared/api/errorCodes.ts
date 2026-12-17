export const API_ERROR_CODES = {
  NICK_INVALID: "profiles.nick_invalid",
  NICK_RESERVED: "profiles.nick_reserved",
  NICK_TAKEN: "profiles.nick_taken",
  PROFILE_NOT_FOUND: "profiles.not_found",
  BIO_TOO_LONG: "profiles.bio_too_long",
  POST_NOT_FOUND: "posts.not_found",
  POST_EMPTY: "posts.empty",
  POST_TOO_LONG: "posts.too_long",
  POST_FORBIDDEN: "posts.forbidden",
  POST_VERSION_CONFLICT: "posts.version_conflict",
  ALREADY_LIKED: "posts.already_liked",
  NOT_LIKED: "posts.not_liked",
  CANNOT_FOLLOW_SELF: "follows.cannot_follow_self",
  ALREADY_FOLLOWING: "follows.already_following",
  NOT_FOLLOWING: "follows.not_following",
  INVALID_CREDENTIALS: "invalid_credentials",
  INVALID_MFA: "invalid_mfa",
  ACCOUNT_LOCKED: "account_locked",
  PASSWORD_TOO_WEAK: "password_too_weak",
  NOT_AUTHENTICATED: "not_authenticated",
  THROTTLED: "throttled",
} as const;

export interface ApiErrorEnvelope {
  code?: string;
  message?: string;
  details?: Record<string, unknown>;
}

export function extractApiError(error: unknown): { code: string; message: string } {
  if (typeof error === "object" && error !== null) {
    const maybeData = (error as { data?: unknown }).data;
    if (typeof maybeData === "object" && maybeData !== null) {
      const env = maybeData as ApiErrorEnvelope;
      const code = typeof env.code === "string" ? env.code : "error";
      const message = typeof env.message === "string" ? env.message : "Request failed.";
      return { code, message };
    }
    const maybeMessage = (error as { message?: unknown }).message;
    if (typeof maybeMessage === "string") {
      return { code: "error", message: maybeMessage };
    }
  }
  return { code: "error", message: "Unexpected error." };
}

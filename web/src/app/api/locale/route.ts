import "server-only";

import { cookies } from "next/headers";
import { hasLocale, LOCALE_COOKIE } from "@/i18n/config";
import { assertSameOrigin } from "@/shared/auth/csrf";

export const runtime = "nodejs";

export async function POST(req: Request): Promise<Response> {
  const csrfError = assertSameOrigin(req);
  if (csrfError) return csrfError;

  let body: { locale?: string };
  try {
    body = await req.json();
  } catch {
    return Response.json({ code: "invalid" }, { status: 400 });
  }

  if (!hasLocale(body.locale)) {
    return Response.json({ code: "invalid", message: "Supported locales: en, ru" }, { status: 400 });
  }

  const store = await cookies();
  store.set(LOCALE_COOKIE, body.locale, {
    path: "/",
    maxAge: 60 * 60 * 24 * 365,
    sameSite: "lax",
  });
  return Response.json({ locale: body.locale });
}

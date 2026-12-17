import { NextResponse, type NextRequest } from "next/server";
import { extractSubdomain, isCurlUserAgent } from "@/shared/lib/host";

export async function proxy(request: NextRequest) {
  const userAgent = request.headers.get("user-agent");
  if (!isCurlUserAgent(userAgent)) {
    return NextResponse.next();
  }

  const internalApi =
    process.env.INTERNAL_API_URL || process.env.NEXT_PUBLIC_API_URL || "";
  if (!internalApi) {
    return NextResponse.next();
  }

  const host = request.headers.get("x-forwarded-host") || request.headers.get("host");
  const baseDomain =
    process.env.BASE_DOMAIN || process.env.NEXT_PUBLIC_BASE_DOMAIN || "";
  const subdomain = extractSubdomain(host, baseDomain);

  const path = request.nextUrl.pathname;
  let targetUrl: string;
  if (subdomain) {
    targetUrl = `${internalApi.replace(/\/$/, "")}/api/v1/ansi/u/${encodeURIComponent(subdomain)}`;
  } else if (path.startsWith("/u/")) {
    const nick = path.slice(3).replace(/\/$/, "");
    targetUrl = `${internalApi.replace(/\/$/, "")}/api/v1/ansi/u/${encodeURIComponent(nick)}`;
  } else {
    const tag = request.nextUrl.searchParams.get("tag");
    const qs = tag ? `?tag=${encodeURIComponent(tag)}` : "";
    targetUrl = `${internalApi.replace(/\/$/, "")}/api/v1/ansi/feed${qs}`;
  }

  try {
    const upstream = await fetch(targetUrl, {
      headers: { "User-Agent": userAgent ?? "curl/ttylog" },
      cache: "no-store",
    });
    const text = await upstream.text();
    return new NextResponse(text, {
      status: upstream.status,
      headers: {
        "Content-Type": "text/plain; charset=utf-8",
        "Cache-Control": "no-store",
      },
    });
  } catch {
    return new NextResponse("\x1b[31mERR 502 :: ttylog backend unreachable\x1b[0m\n", {
      status: 502,
      headers: { "Content-Type": "text/plain; charset=utf-8" },
    });
  }
}

export const config = {
  matcher: ["/((?!api/|_next/|favicon\\.ico).*)"],
};

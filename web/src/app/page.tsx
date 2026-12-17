import { headers } from "next/headers";
import { extractSubdomain } from "@/shared/lib/host";
import { TerminalScreenWidget } from "@/widgets/terminal-screen";

export const dynamic = "force-dynamic";

export default async function HomePage() {
  const h = await headers();
  const host = h.get("x-forwarded-host") || h.get("host");
  const baseDomain = process.env.BASE_DOMAIN || process.env.NEXT_PUBLIC_BASE_DOMAIN || "";
  const subdomain = extractSubdomain(host, baseDomain);

  return <TerminalScreenWidget initialSubdomain={subdomain} />;
}

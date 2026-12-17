const LABEL_RE = /^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?$/;

export function stripPort(host: string): string {
  const trimmed = host.trim().toLowerCase();
  if (trimmed.startsWith("[")) {
    const end = trimmed.indexOf("]");
    return end === -1 ? trimmed : trimmed.slice(1, end);
  }
  return trimmed.split(":")[0] ?? trimmed;
}

export function extractSubdomain(host: string | null, baseDomain: string): string | null {
  if (!host || !baseDomain) return null;
  const hostname = stripPort(host);
  const base = stripPort(baseDomain);
  if (!hostname || !base || hostname === base) return null;
  const suffix = `.${base}`;
  if (!hostname.endsWith(suffix)) return null;
  const sub = hostname.slice(0, -suffix.length);
  if (!sub || sub.includes(".") || sub === "www") return null;
  if (!LABEL_RE.test(sub)) return null;
  return sub;
}

export function isCurlUserAgent(userAgent: string | null): boolean {
  if (!userAgent) return false;
  return userAgent.trim().toLowerCase().startsWith("curl/");
}

export const env = {
  apiUrl: process.env.NEXT_PUBLIC_API_URL ?? "",
  wsUrl: process.env.NEXT_PUBLIC_WS_URL ?? "",
  baseDomain: process.env.NEXT_PUBLIC_BASE_DOMAIN ?? "",
  baseScheme: process.env.NEXT_PUBLIC_BASE_SCHEME ?? "http",
  webPort: process.env.NEXT_PUBLIC_WEB_PORT ?? "",
} as const;

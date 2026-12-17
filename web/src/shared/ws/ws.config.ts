export interface WsConfig {
  resolveApiBaseUrl: () => string;
  buildWsUrl: (apiBaseUrl: string) => string;
  ticketEndpointPath: string;
  resolveTenantId?: () => string | null | undefined;
  resolveLocale?: () => string | null | undefined;
  reconnectDelay: number;
  maxReconnectDelay: number;
  maxReconnectAttempts: number;
  pingInterval: number;
}

export const wsConfig: WsConfig = {
  resolveApiBaseUrl() {
    if (process.env.NEXT_PUBLIC_WS_URL) {
      return process.env.NEXT_PUBLIC_WS_URL;
    }
    if (process.env.NEXT_PUBLIC_API_URL) {
      return process.env.NEXT_PUBLIC_API_URL;
    }
    if (typeof window !== "undefined") {
      return window.location.origin;
    }
    return "";
  },

  buildWsUrl(apiBaseUrl) {
    const wsOrigin = apiBaseUrl
      .replace(/^https:\/\//, "wss://")
      .replace(/^http:\/\//, "ws://");
    return `${wsOrigin.replace(/\/$/, "")}/ws/`;
  },

  ticketEndpointPath: "/api/auth/ws-ticket",
  reconnectDelay: 1000,
  maxReconnectDelay: 30_000,
  maxReconnectAttempts: Infinity,
  pingInterval: 25_000,
};

"use client";

import type { ReactNode } from "react";
import { Provider, useSelector } from "react-redux";
import { WsProvider } from "@/shared/ws";
import { store, type RootState } from "@/store";

async function issueWsTicket(): Promise<string> {
  const res = await fetch("/api/auth/ws-ticket", {
    method: "POST",
    credentials: "same-origin",
  });
  if (!res.ok) {
    throw new Error(`ws-ticket failed: HTTP ${res.status}`);
  }
  const data = (await res.json()) as { ticket?: string };
  if (!data.ticket) {
    throw new Error("ws-ticket: missing ticket");
  }
  return data.ticket;
}

function WsBridge({ children }: { children: ReactNode }) {
  const isAuthenticated = useSelector((state: RootState) =>
    Boolean(state.auth.user && state.auth.accessToken),
  );
  return (
    <WsProvider isAuthenticated={isAuthenticated} ticketIssuer={issueWsTicket}>
      {children}
    </WsProvider>
  );
}

export function Providers({ children }: { children: ReactNode }) {
  return (
    <Provider store={store}>
      <WsBridge>{children}</WsBridge>
    </Provider>
  );
}

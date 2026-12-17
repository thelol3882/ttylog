'use client';

/**
 * React context for the gateway's `WebSocketManager`.
 *
 * `<WsProvider>` takes `ticketIssuer` / `tenantId` / `isAuthenticated` as
 * PROPS — it never imports a Redux slice, a NextAuth session, or any other
 * app-specific auth module. That's the one required fix relative to the
 * JU_Platform dialect this package is synthesized from: its `context.tsx`
 * hard-imports `@/store/hooks` + `@/store/authSlice`, which makes it
 * un-vendorable into any app whose store shape differs (or has no Redux
 * store at all, e.g. a NextAuth-only app). See the README's "Wiring" section
 * for a worked example of both shapes.
 *
 * `manager` is a client-only module-level singleton (stable across
 * re-renders/remounts of `<WsProvider>`) — same pattern as `server-api`'s
 * config-driven singletons. For tests, skip `<WsProvider>` entirely and
 * render `<WsContext value={mockManager}>` directly around the component
 * under test.
 */

import {createContext, useEffect, useRef, type ReactNode} from 'react';

import {WebSocketManager} from './manager';
import type {TicketIssuer} from './types';
import {wsConfig} from './ws.config';

const WS_URL = wsConfig.buildWsUrl(wsConfig.resolveApiBaseUrl());

const manager: WebSocketManager | null =
    typeof window !== 'undefined'
        ? new WebSocketManager({
              url: WS_URL,
              reconnectDelay: wsConfig.reconnectDelay,
              maxReconnectDelay: wsConfig.maxReconnectDelay,
              maxReconnectAttempts: wsConfig.maxReconnectAttempts,
              pingInterval: wsConfig.pingInterval,
              getLocale: wsConfig.resolveLocale,
          })
        : null;

export const WsContext = createContext<WebSocketManager | null>(null);

export interface WsProviderProps {
    children: ReactNode;
    /**
     * True when the host app currently has a live, usable session. Flipping
     * this to `false` (logout, session expiry) disconnects the gateway;
     * flipping it to `true` (re)connects using `ticketIssuer`.
     */
    isAuthenticated: boolean;
    /**
     * Mints a fresh single-use ticket on every (re)connect
     * (`POST /v1/auth/ws-ticket/`). Pass `null` while there's genuinely
     * nothing to call yet (e.g. auth state still hydrating) — the provider
     * won't attempt to connect until both this and `isAuthenticated` are set.
     *
     * Prefer a REFERENTIALLY STABLE function (module-level, or a ref-backed
     * `useCallback` that reads current auth state from a ref rather than
     * closing over it) — see the README's "token mirror" pattern. A fresh
     * closure every render still works (the manager only reconnects on a
     * genuine tenant change, not an issuer-reference change) but a stable
     * one avoids the no-op `connect()` call on every render.
     */
    ticketIssuer: TicketIssuer | null;
    /**
     * Optional. Omit entirely for single-tenant hosts — matches the `ju`
     * customer-app dialect this package generalizes (no `tenant_id` query
     * param is sent). When omitted, falls back to
     * `wsConfig.resolveTenantId?.()` if that hook is configured.
     */
    tenantId?: string | null;
}

export function WsProvider({children, isAuthenticated, ticketIssuer, tenantId}: WsProviderProps) {
    const connectedRef = useRef(false);

    // Drives connect/disconnect. Re-running this effect on an issuer-identity
    // change is intentionally cheap: manager.connect() only tears the socket
    // down for a genuine tenant change, otherwise it just refreshes the
    // stored issuer reference (see manager.ts). Disconnect on unmount is
    // handled by the separate empty-deps effect below, not by this effect's
    // cleanup — a cleanup-on-every-dep-change here would disconnect and
    // immediately reconnect on every ticketIssuer identity change.
    useEffect(() => {
        if (!manager) return;
        const effectiveTenantId = tenantId ?? wsConfig.resolveTenantId?.() ?? undefined;

        if (isAuthenticated && ticketIssuer) {
            manager.connect(ticketIssuer, effectiveTenantId);
            connectedRef.current = true;
        } else if (connectedRef.current) {
            manager.disconnect();
            connectedRef.current = false;
        }
    }, [isAuthenticated, ticketIssuer, tenantId]);

    // Unmount-only teardown.
    useEffect(() => {
        return () => {
            if (manager && connectedRef.current) {
                manager.disconnect();
                connectedRef.current = false;
            }
        };
    }, []);

    return <WsContext.Provider value={manager}>{children}</WsContext.Provider>;
}

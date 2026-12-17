/**
 * Wire protocol types for the fleet's multiplexed WebSocket gateway.
 *
 * Protocol (normative — matches `ws-gateway/backend`'s consumer exactly):
 * binary MessagePack frames over `wss://<host>/ws/?ticket=<ticket>[&tenant_id=<id>][&lang=<code>]`.
 *
 * The ticket is a single-use, short-lived credential minted by
 * `POST /v1/auth/ws-ticket/` (Bearer auth) — never put the long-lived JWT in
 * the connect URL (it leaks into proxy logs and browser history). See the
 * README's "Wire protocol" section for the full frame catalogue.
 */

// ---------------------------------------------------------------------------
// Client → Server
// ---------------------------------------------------------------------------

export interface WsPing {
    action: 'ping';
}

export interface WsSubscribe {
    action: 'subscribe';
    topic: string;
}

export interface WsUnsubscribe {
    action: 'unsubscribe';
    topic: string;
}

export interface WsMessage {
    action: 'message';
    topic: string;
    type: string;
    data?: Record<string, unknown>;
}

export type WsClientFrame = WsPing | WsSubscribe | WsUnsubscribe | WsMessage;

// ---------------------------------------------------------------------------
// Server → Client
// ---------------------------------------------------------------------------

export interface WsServerFrame {
    /** `"_system"` for control-plane frames (see `WsSystemType`). */
    topic: string;
    type: string;
    data?: Record<string, unknown>;
}

/**
 * Control-plane event types sent on the reserved `"_system"` topic. Never
 * matched against a domain `TopicHandler.pattern` on the backend.
 */
export type WsSystemType = 'subscribed' | 'unsubscribed' | 'error' | 'pong' | 'closing';

/** Shape of `data` on a `_system/error` frame. */
export interface WsError {
    code: string;
    message: string;
}

/** Shape of `data` on a `_system/closing` frame (idle-timeout warning). */
export interface WsClosing {
    reason: string;
    idle_seconds?: number;
}

// ---------------------------------------------------------------------------
// Connection options
// ---------------------------------------------------------------------------

/**
 * Factory the manager calls on every (re)connect to mint a fresh single-use
 * ticket (see `POST /v1/auth/ws-ticket/`). MUST NOT cache/reuse a ticket
 * across calls — the backend deletes it on first read. Throwing/rejecting
 * feeds the normal reconnect backoff instead of crashing the manager. A
 * synchronous string return is supported for tests and pre-fetched tickets.
 */
export type TicketIssuer = () => string | Promise<string>;

/**
 * Resolve the current locale for the `?lang=` query param. Return
 * `null`/`undefined` to omit the param entirely. Injected — the manager
 * never imports an i18n library itself.
 */
export type LocaleResolver = () => string | null | undefined;

export interface WsManagerOptions {
    /** Base WebSocket URL, no query string (e.g. `wss://api.example.com/ws/`). */
    url: string;
    /** Initial reconnect delay in ms. Default 1000. */
    reconnectDelay?: number;
    /** Maximum reconnect delay in ms (backoff cap). Default 30000. */
    maxReconnectDelay?: number;
    /** Maximum reconnect attempts before giving up. Default `Infinity`. */
    maxReconnectAttempts?: number;
    /** Client keep-alive ping interval in ms. Default 25000. */
    pingInterval?: number;
    /** Optional locale resolver, consulted fresh on every (re)open. */
    getLocale?: LocaleResolver;
}

// ---------------------------------------------------------------------------
// Connection state
// ---------------------------------------------------------------------------

/**
 * `idle` — never connected. `connecting` — first attempt in flight.
 * `open` — live. `reconnecting` — backoff timer pending after a drop.
 * `closed` — explicit `disconnect()`, permanent auth rejection (4401), or
 * backoff attempts exhausted.
 */
export type WsConnectionState = 'idle' | 'connecting' | 'open' | 'reconnecting' | 'closed';

// ---------------------------------------------------------------------------
// Listener callback shapes
// ---------------------------------------------------------------------------

/** Callback for topic events: receives the frame's `type` and `data`. */
export type TopicListener = (type: string, data: Record<string, unknown> | undefined) => void;

/** Callback for connection state changes. */
export type StateListener = (state: WsConnectionState) => void;

/** Callback fired after a successful RE-open (never the first `open`). */
export type ReconnectListener = () => void;

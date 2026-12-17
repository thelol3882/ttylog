# `@/shared/ws` — multiplexed WebSocket gateway client

A single-socket, topic-multiplexed WebSocket client for the fleet's gateway:
one WebSocket connection per browser tab, MessagePack binary frames,
subscribe/unsubscribe per "topic" (e.g. `articles.42`, `bookings.queue.7`),
ticket-based auth (never a raw JWT in the connect URL), and a reconnect
manager that resubscribes exactly what's still needed after a drop.

It pairs with **`ws-gateway/backend`** (the Channels consumer this client
talks to) and **`auth/backend`**'s `POST /v1/auth/ws-ticket/`
endpoint (mints the single-use ticket). All three implement the same wire
protocol — see [Wire protocol](#wire-protocol) below.

## Install (copy into a project)

```bash
# Public (no auth):
pnpm dlx degit thelol3882/shared-kit/ws-gateway/web src/shared/ws

# Private repo (uses your SSH keys):
pnpm dlx degit git@github.com:thelol3882/shared-kit/ws-gateway/web src/shared/ws
```

After copying, edit `src/shared/ws/ws.config.ts` first — the WS URL
builder, optional tenant/locale resolvers, and backoff/keep-alive tuning.
There's no refresh step afterward; the rest of the directory is ordinary
project code from the moment it's copied in.

Requirements: `@msgpack/msgpack` (`^3.0`, install it yourself — this package
has no `package.json`, same as every other package here), React 18+. The
core manager (`manager.ts`, `codec.ts`, `reconnectStrategy.ts`,
`subscriptionManager.ts`, `types.ts`) has **zero** React import — only
`context.tsx` and `hooks.ts` do, so a non-React host (a Node worker, a
vanilla-JS admin tool) can use the manager directly.

```bash
pnpm add @msgpack/msgpack
```

## Wiring

### 1. Config

`ws.config.ts` needs a base API URL to derive the WS origin from. It reads
`NEXT_PUBLIC_API_URL` (falling back to `INTERNAL_API_URL`, then
`http://localhost:8000`) out of the box — override `resolveApiBaseUrl` if
your project names its env vars differently. Leave `resolveTenantId` and
`resolveLocale` commented out for a single-tenant, backend-default-locale
host; uncomment and wire them only if you need multi-tenancy or a
client-pinned locale (see the inline comments in the file).

### 2. Mount the provider

`<WsProvider>` never reaches into a global store — you hand it
`isAuthenticated`, `ticketIssuer`, and (optionally) `tenantId` as props. Put
it wherever your auth state is available, typically near the root:

```tsx
// app/providers.tsx (or wherever your provider stack lives)
'use client';

import {WsProvider} from '@/shared/ws';
import {useMyAuth} from '@/shared/auth'; // whatever your app actually uses

// A stable module-level "token mirror" avoids passing a fresh closure to
// ticketIssuer on every render (see WsProviderProps' JSDoc for why that
// still works, just less efficiently).
let currentToken: string | null = null;

async function issueWsTicket(): Promise<string> {
    if (!currentToken) throw new Error('ws-ticket: not authenticated');
    const res = await fetch('/v1/auth/ws-ticket/', {
        method: 'POST',
        headers: {Authorization: `Bearer ${currentToken}`},
    });
    if (!res.ok) throw new Error(`ws-ticket: HTTP ${res.status}`);
    const {ticket} = (await res.json()) as {ticket: string};
    return ticket;
}

export function Providers({children}: {children: React.ReactNode}) {
    const {accessToken} = useMyAuth();

    useEffect(() => {
        currentToken = accessToken ?? null;
    }, [accessToken]);

    return (
        <WsProvider isAuthenticated={Boolean(accessToken)} ticketIssuer={issueWsTicket}>
            {children}
        </WsProvider>
    );
}
```

For a Redux-backed host, `ticketIssuer` can instead be a `useCallback` that
reads the token via `store.getState()` inside the function body (not a
selector dependency) — same "read fresh at call time, don't force a
re-render" effect as the token mirror above, without the extra module-level
variable.

Multi-tenant hosts pass `tenantId={currentTenantId}` as a third prop (or
wire `wsConfig.resolveTenantId`); omit it entirely for single-tenant hosts.

### 3. Subscribe from a component

```tsx
'use client';

import {useState} from 'react';
import {useSubscription, useWsState} from '@/shared/ws';

interface ArticleLiveStats {
    views: number;
    comments: number;
}

function ArticleLiveBadge({articleId}: {articleId: string}) {
    const [stats, setStats] = useState<ArticleLiveStats | null>(null);
    const connectionState = useWsState(); // 'idle' | 'connecting' | 'open' | 'reconnecting' | 'closed'

    useSubscription(`articles.${articleId}`, (type, data) => {
        if (type === 'stats_update') {
            setStats(data as unknown as ArticleLiveStats);
        }
    });

    if (connectionState !== 'open' || !stats) return null;
    return <span>{stats.views} views · {stats.comments} comments</span>;
}
```

`useSubscription(topic, listener)` auto-unsubscribes on unmount or when
`topic` changes (pass `null` to skip subscribing, e.g. while an id param
hasn't resolved). `useWs()` returns the manager directly for
`sendMessage(topic, type, data)` calls (presence pings, typing edges, "get
current position" nudges — anything client → server on an already-subscribed
topic). `useOnReconnect(fn)` runs `fn` after a reconnect (never the first
`open`) — the usual reason is refetching a REST resource that may have
drifted while the socket was down, as a backstop to whatever snapshot the
topic handler resends on resubscribe.

## Wire protocol

Binary MessagePack frames only (`ws.binaryType = 'arraybuffer'`, set by
`manager.ts` before any frame can arrive). No JSON fallback exists on either
side — a non-binary frame from the client gets a `_system/error` reply on
the backend, not a decode attempt.

**Connect URL:**

```
wss://<host>/ws/?ticket=<ticket>[&tenant_id=<id>][&lang=<code>]
```

The ticket is single-use and short-lived (15s default), minted by
`POST /v1/auth/ws-ticket/` (Bearer JWT required) — **never** put the
long-lived access token in the connect URL itself (query strings leak into
proxy logs and browser history). `tenant_id`/`lang` are optional and only
sent when configured (see [Wiring](#1-config)).

**Client → Server frames:**

```jsonc
{"action": "ping"}
{"action": "subscribe", "topic": "articles.42"}
{"action": "unsubscribe", "topic": "articles.42"}
{"action": "message", "topic": "articles.42", "type": "get_position", "data": {}}
```

**Server → Client frames** — always `{topic, type, data}`, no envelope
variation. Control-plane traffic always uses `topic: "_system"`:

```jsonc
{"topic": "articles.42", "type": "stats_update", "data": {...}}     // domain event
{"topic": "_system", "type": "subscribed", "data": {"topic": "..."}}
{"topic": "_system", "type": "unsubscribed", "data": {"topic": "..."}}
{"topic": "_system", "type": "pong"}
{"topic": "_system", "type": "error", "data": {"code": "...", "message": "..."}}
{"topic": "_system", "type": "closing", "data": {"reason": "idle_timeout", "idle_seconds": N}}
```

**Error code vocabulary** (surfaced on `_system/error`, `console.warn`-logged
by the manager — see `handleSystemFrame` in `manager.ts` if you want to
surface these in UI instead):

| code | when |
|---|---|
| `unknown_topic` | no registered `TopicHandler.pattern` matches |
| `permission_denied` | the topic handler's `can_subscribe()` returned falsy |
| `not_subscribed` | a `message` action on a topic you haven't subscribed to |
| `rate_limited` | more than `WS_GATEWAY_RATE_LIMIT_PER_SEC` (30/s default) client→server messages in a 1s window — enforced **per backend worker process, not globally**, so a client bouncing across workers can exceed the nominal limit in aggregate |
| `error` | generic / malformed frame / unexpected server exception |

**Topic string format:** dot-delimited segments,
`"<namespace>.<sub>.{param}"`, e.g. `articles.{id}`, `notifications.{user_id}`.
A param segment **cannot itself contain a literal dot** — don't put a
slug-with-dots or a compound key into a single `{param}`, since that's how
the backend disambiguates e.g. `notifications.{user_id}` from
`notifications.{user_id}.{scope}` as two distinct, non-colliding handlers.

**Close codes:**

| code | meaning | client behavior |
|---|---|---|
| `4401` | unauthenticated (bad/expired/already-consumed ticket) | **does not retry** — see below |
| `4408` | idle timeout (`WS_IDLE_TIMEOUT`, 300s default) — preceded by a `_system/closing` frame | reconnects normally (the ping keep-alive below is what prevents this in practice) |
| anything else (e.g. `1000`, `1006`) | normal/abnormal close | reconnects with backoff |

## Reconnect semantics

- **Exponential backoff:** `delay = min(reconnectDelay * 2^attempt, maxReconnectDelay)`,
  defaults `reconnectDelay=1000ms`, `maxReconnectDelay=30000ms`,
  `maxReconnectAttempts=Infinity`. Tune via `ws.config.ts`.
- **`4401` short-circuits the retry loop entirely** — an auth rejection is
  permanent for that ticket/session, so the manager stops and waits for the
  host to call `connect()` again with a fresh auth state (typically: your
  `isAuthenticated`/`ticketIssuer` props change). Without this, a client
  would burn through backoff attempts retrying against a rejection that will
  never resolve itself.
- **Ping keep-alive:** `{"action": "ping"}` every `pingInterval` (default
  25000ms, comfortably under the backend's 300s idle timeout) → server
  replies `_system/pong`. Without this, a screen with an open socket but no
  further subscribe/message traffic would eventually hit the idle timeout
  and get force-closed (`4408`), triggering a reconnect + re-ticket cycle
  every ~5 minutes for no reason.
- **Ack-tracked resubscribe:** on reopen, the manager resubscribes every
  topic that **still has a live listener** — not "every topic ever
  subscribed." A topic whose last listener unsubscribed while the socket was
  down is correctly *not* resent. `_system/subscribed` frames mark a topic
  server-confirmed so a listener added while already connected doesn't
  resend a redundant `subscribe`.
- **Ticket refresh on every (re)open:** `ticketIssuer` is invoked fresh for
  every connection attempt, including reconnects — never cache or reuse a
  returned ticket (the backend deletes it on first read anyway, so reuse
  would just fail).
- **Visibility-aware pausing:** the manager doesn't open or reconnect while
  `document.visibilityState === 'hidden'`, and resumes immediately on
  `visibilitychange → 'visible'`. Saves battery/quota on backgrounded tabs
  without any protocol cost.
- **`onReconnect` fires only on RE-open**, never the first `open` — see
  `useOnReconnect()` above.
- **Supersede-safe:** a monotonic `sessionId` is bumped on every
  `connect()`/`disconnect()`. An in-flight ticket fetch that gets superseded
  by a later call (rapid logout→login, a tenant swap mid-fetch) is detected
  and its stale ticket is dropped instead of opening a socket under an
  identity nobody asked for anymore.

## Connection states

`'idle' | 'connecting' | 'open' | 'reconnecting' | 'closed'` — `idle` is the
initial state before any `connect()` call; `closed` covers an explicit
`disconnect()`, a permanent `4401` rejection, and backoff exhaustion alike.

## Provenance (which behavior came from where)

This package is synthesized from two frontend dialects that diverged after a
common ancestor — neither alone is the correct client, both had real gaps:

- **From the `igadin` dialect:** dependency-injected ticket issuer (no
  hard-imported Redux slice or auth store — the anti-pattern this package
  explicitly avoids), visibility-aware reconnect pausing, the `onReconnect`
  hook, and the monotonic `sessionId` supersede guard.
- **From the `JU_Platform` dialect:** the ping keep-alive loop, `_system`
  control-frame handling (`igadin`'s dialect silently dropped every
  `_system` frame — zero visibility into `permission_denied`/`unknown_topic`
  errors), ack-tracked resubscribe (`subscribedTopics`/`desiredTopics`
  split), and the `4401` close-code short-circuit (`igadin`'s dialect would
  otherwise retry-with-backoff forever against a permanent auth rejection).
- **The `ReconnectStrategy`/`SubscriptionManager` split** (`reconnectStrategy.ts`,
  `subscriptionManager.ts`) — pure, independently-testable collaborators the
  manager orchestrates, rather than one monolithic class.
- **One intentional addition beyond either source:** `_system/unsubscribed`
  handling. The wire protocol always sends this ack (unsubscribing an
  unknown topic is a no-op that still replies), but neither source dialect's
  `WsSystemType`/`handleSystemFrame` actually listed it — added here so the
  type union matches the real protocol instead of the JU dialect's
  historical omission.

## What's deliberately NOT here

- **A JSON frame fallback.** Neither backend dialect this synthesizes from
  has one; this package doesn't invent new protocol surface unilaterally.
- **A ticket-fetch implementation.** `ticketIssuer` is a function you write
  (see [Wiring](#2-mount-the-provider)) — this package only calls it. The
  actual `fetch('/v1/auth/ws-ticket/')` lives in your app because *how* you
  attach the Bearer token (a Redux selector, a NextAuth session, a
  cookie-backed BFF call) is exactly the kind of app-specific plumbing this
  package's DI seam exists to keep out.
- **Server-side topic aliasing awareness.** `ws-gateway/backend` supports
  binding a second Channels group to an already-subscribed topic
  (`add_extra_group`, used for e.g. a staff-only internal-notes channel
  layered on a customer-visible chat topic). That's resolved back to the
  canonical parent topic before dispatch — the client never sees a synthetic
  alias topic string, so nothing here needs to model it.
- **A distributed/global rate limiter.** The backend's `rate_limited` error
  is enforced per connection, per worker process — this package just
  surfaces the error code if it hits, it doesn't try to smooth traffic
  client-side.
- **Presence/typing-indicator UI.** `sendMessage()`/`useSubscription()` are
  the primitives; a feature built on `chat.quote.{id}`-style topics with
  presence heartbeats is app-specific product logic, not a shared concern.

## API

| Export | Purpose |
|---|---|
| `WsProvider` / `WsContext` | Provider + context; mount once, or inject a mock manager into `WsContext` directly in tests. |
| `useWs()` | Access the `WebSocketManager` instance. Throws outside `<WsProvider>`. |
| `useWsState()` | Reactive `WsConnectionState`. |
| `useSubscription(topic, listener)` | Subscribe with auto-cleanup. |
| `useOnReconnect(listener)` | Run `listener` after a reconnect (not the first open). |
| `WebSocketManager` | The core class, usable outside React (`connect`, `disconnect`, `subscribe`, `sendMessage`, `onStateChange`, `onReconnect`, `getState`). |
| `ReconnectStrategy` | Pure backoff/attempt-counting collaborator. |
| `SubscriptionManager` | Pure topic-listener bookkeeping collaborator. |
| `encodeFrame` / `decodeFrame` | MessagePack codec (Blob-safe decode). |
| `wsConfig` | The per-project config object (re-exported). |

## Picking up a later improvement

There's no update command — once copied, this package is yours. If
shared-kit's `ws-gateway/web` gains a fix worth having, re-run the install
command into a scratch directory and hand-port the diff.

# `ws_gateway` (FastAPI) - multiplexed WebSocket gateway

FastAPI sibling of [`../django`](../django/README.md) (Django Channels). One WebSocket per client at `/ws/`, binary
**MessagePack** frames (the wire format is byte-for-byte the Django one, so `ws-gateway/web` works unchanged), clients
subscribe to dot-delimited **topics**, pluggable `TopicHandler`s route subscribe/message/broadcast traffic, and services
push events out through one publisher API. Native Starlette WebSockets - no Channels, no Celery. No tables, no migrations.

## Install

```bash
pnpm dlx degit thelol3882/shared-kit/ws-gateway/backend/fastapi backend/ws_gateway
```

Lands as `backend/ws_gateway/`, imported as `ws_gateway`. Vendor `core/backend/fastapi` as `backend/core/` first (and
`auth/backend/fastapi` as `backend/auth_service/` for the default ticket flow). Dependencies: core's + `msgpack`;
`redis` for the Redis backend.

## Wiring checklist (FastAPI host)

- [ ] `install_core(app, ...)`, then `auth_service.install(app)` (mints tickets; the gateway reads `app.state.auth_facade`).
- [ ] `ws_gateway.install(app)` **before** the packages that register handlers (`ai`, `chat`, ...): they look up
      `app.state.ws_gateway_registry` inside their own `install`.
- [ ] Production, more than one worker/replica: `WS_GATEWAY_BROADCAST=redis` + `WS_GATEWAY_REDIS_URL` (or `CORE_REDIS_URL`).
      The in-memory backend only fans out inside one process.
- [ ] uvicorn: `--ws-max-size` >= `WS_GATEWAY_MAX_FRAME_BYTES` (the gateway enforces its own limit with close 1009);
      keep uvicorn's protocol-level ping enabled; terminate TLS at the proxy and forward `Upgrade` headers.
- [ ] **Set `WS_GATEWAY_ALLOWED_ORIGINS`** for every browser deployment (see Security), and `WS_GATEWAY_REDIS_PREFIX` per
      deployment/environment when several share one Redis (the default prefix logs a startup warning).
- [ ] The ticket endpoint is auth's `POST /ws-ticket/`; the client connects with `/ws/?ticket=...`.

```python
app = FastAPI(redirect_slashes=False)
install_core(app, actor_resolver=auth_service.actor_resolver)
auth_service.install(app)
ws_gateway.install(app)            # default prefix "" -> endpoint /ws/ (what ws-gateway/web builds)
ai_service.install(app)            # registers ai.quota / ai.run.{id} handlers on the registry (AI_REALTIME_ENABLED)
```

`install(app, settings=None, *, prefix="", backend=None, ticket_validator=None, actor_resolver=None, tenant_resolver=None,
lang_resolver=None, manage_lifespan=True)` is idempotent and returns the `GatewayRuntime`. `manage_lifespan` wraps the app
lifespan (as `install_core` does): on shutdown every socket is closed with 1001 and the backend stopped; pass `False` and
compose `ws_gateway.lifespan(app)` yourself if you prefer.

## Writing and registering a topic handler

Same `TopicHandler` as Django (`pattern`, `can_subscribe` sync-or-async, `get_group_name`, `on_subscribe`,
`handle_message`, `handle_event`). Handlers are duck-typed - anything with `match/can_subscribe/get_group_name` works
(that is how `ai_service.ws_handlers` plugs in without importing this package).

```python
from ws_gateway.public import TopicHandler, get_registry

class ArticleHandler(TopicHandler):
    pattern = "articles.{article_id}"
    def get_group_name(self, params): return f"article_{params['article_id']}"
    async def can_subscribe(self, consumer, topic, params):
        return await my_service.can_view(consumer.actor, params["article_id"])
    async def handle_event(self, consumer, topic, event):
        await consumer.send_to_client(event.get("topic") or topic, event["msg_type"], event["data"])

get_registry(app).register_handler(ArticleHandler())     # in your package's install(app)
```

`consumer` (a `GatewayConnection`, alias `GatewayConsumer`): `actor`, `tenant`, `lang`, `app` (so handlers reach
`app.state.session_factory` etc.), `websocket`, `scope`, `is_open`, `await send_to_client(topic, type, data)`,
`await add_extra_group(parent_topic=, group_name=, alias=None)` (secondary group, e.g. staff-only; cascades on
unsubscribe), `await call_service(fn, *a, **kw)` (async fn, or sync fn in a worker thread; an `AppError` becomes a
`_system/error` frame with `exc.code` and `None` is returned), `get_query_param(name)`.

Pattern rules are unchanged: `{param}` matches one dot-free segment; first registered match wins; `_system` is reserved
and never matched (enforced). Handler hooks of one connection never run concurrently.

## Publishing (the API chat / notifications / ai use)

```python
from ws_gateway.push import push_to_group              # process default, set by install()
await push_to_group(group_name="article_1", topic="articles.1", msg_type="article.updated", data={...})  # -> bool
```

Or inject `get_publisher(conn)` / read `app.state.ws_gateway_publisher` (`GatewayPublisher`). One operation, three
spellings so every consumer plugs in without an adapter:

| Call | Consumer |
|---|---|
| `await p.push_to_group(group_name=, topic=, msg_type=, data=) -> bool` | Django-compatible; notifications' default publisher imports `ws_gateway.push.push_to_group` |
| `await p.publish(group=, topic=, msg_type=, data=) -> None` | chat's `ChatPublisher` Protocol (`app.state.chat_publisher`) |
| `await p(group, topic, msg_type, data) -> None` | ai's `QuotaPublisher` (`app.state.ai_quota_publisher`) |

`install()` sets `app.state.chat_publisher` and `app.state.ai_quota_publisher` to the publisher **unless the host already
set them**. Publishing never raises (a realtime hiccup must not roll back a committed write); it returns `False`
when no gateway is installed, the group name is invalid, or the payload is not encodable. `data` may contain
`UUID`/`datetime`/`date`/`time` (isoformat) and `Decimal` (string). The envelope always carries `group` and `topic`, so a
connection subscribed to two topics never gets one's event on the other (regression-tested). Group names: ASCII letters,
digits, `-_.`, max 100 (as `channels_redis`). Delivery is best-effort, at most once, no replay: clients re-snapshot on
subscribe. Internal/staff traffic goes to a *separate* group bound with `add_extra_group`, never a flag the client honours.

Broadcast backends (`ws_gateway.broadcast`): `InMemoryBroadcast` (default) and `RedisBroadcast` (pub/sub, one reader per
process, reconnects and re-subscribes with backoff). Both MessagePack round-trip the message, so handlers see the same
types either way. Implement `BroadcastBackend` (`start/stop/subscribe/unsubscribe/publish`) for anything else and pass
`install(backend=...)`.

## Wire protocol

Unchanged from Django. Client -> server: `{"action": "ping" | "subscribe" | "unsubscribe" | "message", "topic", "type", "data"}`;
server -> client always `{topic, type, data}`, control frames on `_system`: `subscribed`, `unsubscribed`, `pong`,
`error {code, message}`, `closing {reason: "idle_timeout", idle_seconds}`. Non-binary or malformed frames get a
`_system/error`, the socket stays open.

| error `code` | when |
|---|---|
| `unknown_topic` | no handler pattern matches (also `_system`) |
| `permission_denied` | `can_subscribe` falsy |
| `not_subscribed` | `message` on an unsubscribed topic |
| `rate_limited` | over `WS_GATEWAY_RATE_LIMIT_PER_SEC` |
| `subscription_limit` | **new**: over `WS_GATEWAY_MAX_SUBSCRIPTIONS` |
| `error` | generic / malformed / handler crash (message `Internal error`, details only in logs) |
| any `AppError.code` | raised in a handler hook |

Close codes: `4401` unauthenticated and `4403` origin/tenant rejected (both sent **before** accept: the handshake fails with HTTP 403, so browsers only see close code 1006, never 4401/4403,
as with Channels), `4408` idle (after `_system/closing`), `1009` frame too big, `1013` slow
consumer (client should reconnect and re-subscribe), `1001` server shutdown.

## Auth (ticket flow)

`?ticket=` must appear exactly once and be non-empty (duplicates are rejected, anti-smuggling). Default validator:
`auth_service.public` -> `AuthFacade.consume_ws_ticket_actor(ticket)` (atomic single-use pop; inactive users yield no
actor). Any validator error fails closed (4401). Alternatives: `WS_GATEWAY_TICKET_VALIDATOR` / `install(ticket_validator=)`
`(ticket) -> Actor | user id | None` (sync or async; an id is loaded through `AuthFacade.actor_for_user_id`), or
`install(actor_resolver=)` `(websocket) -> Actor | None` replacing the ticket flow. There is no `?token=` path.
The actor id/email contextvars are set for the connection (audit stamping works in handlers).
Optional seams: `tenant_resolver(actor, tenant_id_param)` and `lang_resolver(websocket, lang_param)` (sync or async; default
tenant `None`, default lang = raw `?lang=`; wire `core.i18n.resolve_lang(websocket)` for Accept-Language). **A resolver
must validate `tenant_id` against real membership**; one that raises rejects the connection with 4403.

## Settings (`ws_gateway.settings.WsGatewaySettings`)

| Env var | Default | Purpose |
|---|---|---|
| `WS_HEARTBEAT_CHECK_INTERVAL` | `30` | seconds between idle checks (Django name) |
| `WS_IDLE_TIMEOUT` | `300` | idle seconds before `closing` + close 4408 (a running handler is never "idle") |
| `WS_GATEWAY_RATE_LIMIT_PER_SEC` | `30` | client->server messages per second per connection (in-process) |
| `WS_GATEWAY_TICKET_VALIDATOR` | unset | dotted path, see Auth |
| `WS_GATEWAY_TENANT_RESOLVER` / `WS_GATEWAY_LANG_RESOLVER` | unset | dotted paths, see Auth |
| `WS_GATEWAY_MAX_FRAME_BYTES` | `1048576` | larger inbound frame -> close 1009 (new) |
| `WS_GATEWAY_MAX_SUBSCRIPTIONS` | `100` | per connection (new) |
| `WS_GATEWAY_MAX_TOPIC_LENGTH` | `256` | (new) |
| `WS_GATEWAY_EVENT_QUEUE_SIZE` | `256` | per-connection broadcast backlog; overflow closes 1013 (new) |
| `WS_GATEWAY_HANDLER_TIMEOUT` | `0` (off) | cancel a handler hook running longer; the client gets `Handler timed out` (new) |
| `WS_GATEWAY_SEND_TIMEOUT` | `10` | a frame the client does not accept in time closes 1013 (new) |
| `WS_GATEWAY_ALLOWED_ORIGINS` | empty | comma list; empty = no Origin check (like Django) (new) |
| `WS_GATEWAY_ALLOW_MISSING_ORIGIN` | `true` | allow clients that send no Origin when a list is set (new) |
| `WS_GATEWAY_BROADCAST` | `memory` | `memory` or `redis` (new) |
| `WS_GATEWAY_REDIS_URL` / `WS_GATEWAY_REDIS_PREFIX` | `CORE_REDIS_URL` / `ws_gateway:` | Redis backend (new) |

Override: `install(app, WsGatewaySettings(...))` or `app.state.ws_gateway_settings`.

## Security notes (kept from Django, plus)

- Auth by single-use short-lived ticket only; a JWT in the URL would leak into proxy logs. Clients mint a fresh ticket on every connect.
- `can_subscribe` is awaited when it returns an awaitable (a bare coroutine is truthy - a permission bypass); regression-tested.
- Broadcast envelope always has `group`+`topic` (no cross-topic leakage); staff/internal traffic uses a separate group.
- Rate limiting is per connection, per process (not a global cap).
- Origin: browsers always send `Origin` on a WebSocket handshake and are not bound by the same-origin policy, so set
  `WS_GATEWAY_ALLOWED_ORIGINS` for cookie/session based deployments. Ticket auth already prevents cross-site hijacking
  (the attacker page cannot obtain a ticket).
- Handler exceptions never reach the client (generic `Internal error`; `AppError` messages are by contract user-safe).

## Jobs / CLI / migrations

None: the Django package had no models, tasks or management commands, so nothing ships (no Alembic version location, no
`cli.py`, no `jobs.py`).

## Tests

`uv sync && uv run pytest -q`. `WS_GATEWAY_TEST_REDIS_URL=redis://127.0.0.1:56379/0` enables the Redis fan-out tests (two
apps sharing only Redis); `CORE_TEST_DATABASE_URL=postgresql+asyncpg://...` the Postgres handler test. The suite drives the
ASGI app in-process with `ws_gateway.testing.WebsocketCommunicator` (ships for host/package tests, with `FakeAuthFacade`
and `make_gateway_app`), uses the real `ai` handlers and the real `auth` ticket flow, and has one real-uvicorn smoke test.
The `tests/conftest.py` aliases `core`, `auth_service` and this directory without touching `sys.path` (the directory is
literally named `fastapi`).

## Differences from the Django version

- Channels/ASGI router/`CHANNEL_LAYERS` -> Starlette `WebSocket` + a `BroadcastBackend` (memory/Redis). Group names follow the same rules.
- `push_to_group` is `async` (was sync via `async_to_sync`); sync code must `await` it from its loop. It is process-default based
  (`install()` sets it; `reset_default_publisher()` for tests) - pass a `GatewayPublisher` explicitly with several apps per process.
- Handler registration: `app.state.ws_gateway_registry.register_handler(h)` (was the class-level `GatewayConsumer.register_handler` at import time).
- `consumer.user` (Django user object) is gone; use `consumer.actor` (and `AuthFacade.get_user` if you need the row).
  `call_service` takes async functions (sync ones run in a thread) and catches `AppError` with `exc.code`.
- A handler exception no longer kills the connection: logged, generic `error` frame, socket stays open (Django: only `AppException` was caught).
- `_system` can never be matched by a handler; non-string/over-long topics and invalid group names are errors, not crashes.
- Unsubscribing one topic no longer drops a group another topic of the same connection still uses.
- New hardening: max frame size (1009), per-connection subscription limit, bounded broadcast backlog and send timeout (1013),
  optional Origin allow-list (4403), no idle close while a handler is running. Tenant/lang resolver exceptions reject the connection.
- Broadcasts are routed by the group they were delivered on (never by the body); alias groups from `add_extra_group` are
  internal keys the client cannot subscribe/unsubscribe/message. The Django send-to-all fallback for group-less events is gone.
- Default prefix is `""` (endpoint `/ws/`), as Django's `routing.py`.
- Not ported: Django admin (none existed), `apps.py`/`INSTALLED_APPS`, `runtests.py`/Django test settings (replaced by the pytest harness).

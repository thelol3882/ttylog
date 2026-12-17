# `notification_service` (FastAPI) - fan-out notifications + web push

FastAPI port of [`../django`](../django/README.md), built on [`core`](../../../core/backend/fastapi/README.md) and
[`messaging`](../../../messaging/backend/fastapi/README.md). Same product: a channel contract and registry, a
preference resolver, a delivery spine (retry classification + attempt ledger), dedup, grouping, rate limiting, quiet
hours, and a VAPID web-push channel with its own subscription registry. Conventions:
[`docs/fastapi-conventions.md`](../../../docs/fastapi-conventions.md). The browser half is unchanged:
[`notifications/web`](../../web/README.md) works against this backend as-is.

## Install

```bash
pnpm dlx degit thelol3882/shared-kit/notifications/backend/fastapi backend/notification_service
```

Vendored as `backend/notification_service/`, imported as `notification_service` (needs `core` as `backend/core/` and,
for the default e-mail transport, `messaging` as `backend/messaging/`; `backend/` on `sys.path`, never
`backend/notification_service/`). Dependencies beyond core: `py_vapid pywebpush requests alembic`
(`pywebpush` encrypts and POSTs; it runs in a worker thread, off the event loop). `pyproject.toml`, `uv.lock`,
`tests/` and this README are the dev harness.

## Wiring checklist (FastAPI host)

- [ ] `core` installed: `install_core(app, actor_resolver=auth_service.actor_resolver)` (the actor seam; the package never authenticates).
- [ ] `notification_service.install(app, settings=None, *, prefix="/api/v1/notifications", hooks=None, types=(), enqueuer=None, runtime=None, check_on_startup="raise")`
      after `install_core`. The runtime is built lazily (the DB may only exist once the lifespan started).
- [ ] Alembic: add `backend/notification_service/migrations` to `version_locations`, import `notification_service.models` in `env.py`, `alembic upgrade heads`.
- [ ] Env: `NOTIFICATIONS_CHANNELS=email,web_push` (the allowlist; empty = nothing enabled), `NOTIFICATIONS_USER_TABLE` (or an `email_address_resolver` hook) for e-mail, `VAPID_*` for web push (`python -m notification_service.cli generate-vapid-keys`).
- [ ] Register your notification types: `install(app, types=[NotificationTypeSpec(...)])` or `facade.register_type(...)`. Use NAMED module-level functions (never lambdas) for `group_key_fn` / `dedup_key_fn` / `copy`.
- [ ] Choose how queued/deferred/retried jobs run (see "Jobs"). The default is in-process and NOT durable.
- [ ] Rate limits `notification_action` / `notification_subscribe` are settings (the Django `DEFAULT_THROTTLE_RATES` gap cannot happen).
- [ ] Realtime: set `NotificationHooks.publisher` (or install `ws_gateway`, reached lazily). The socket belongs to `ws-gateway`, not here.
- [ ] Run `python -m notification_service.cli check` in CI (startup runs the same checks by default; Errors abort startup).
- [ ] Run uvicorn with `--no-proxy-headers` (core resolves the client IP for throttling itself).

Dispatching from your own code (after your write committed):

```python
from notification_service.public import NotificationsFacade, facade_for_app   # or Depends(get_notifications_facade)

await facade_for_app(app).dispatch(recipient_id=..., type="billing.invoice_overdue", title="Invoice overdue",
                                   body="...", target_type="invoice", target_id=invoice.id)
```

`dispatch` / `dispatch_many` / `dispatch_role` / `broadcast` (permissioned, always `respect_preferences=False`) /
`deliver_transactional` (user-less send, e.g. an OTP e-mail). Tests: `app.state.notifications_facade = Fake()`.

## Endpoints (mount-relative, Django's trailing slashes; default mount `/api/v1/notifications`)

| Method | Path | Notes |
|---|---|---|
| GET | `/` | inbox (own, `in_app=True`), paginated; filters `is_read`, `unread_only`, `type`; always newest first |
| GET | `/{uuid}/` | own notification, else 404 |
| POST | `/{uuid}/read/` | mark read (throttled `notification_action`) |
| POST | `/read-all/` | `{"message": "Marked N as read"}` (throttled) |
| GET / PATCH | `/preferences/` | effective matrix + quiet hours + catalog; PATCH needs `version` (409 `conflict` with `expected_version`/`current_version`); throttled |
| GET | `/preferences/metadata/` | role-scoped catalog |
| GET | `/push/key/` | `{public_key, channel_enabled}` |
| GET / POST | `/push/subscriptions/` | list = plain array; POST register/resync, ALWAYS 200 (throttled `notification_subscribe`) |
| POST | `/push/subscriptions/unregister/` | by endpoint, 204, idempotent |
| DELETE | `/push/subscriptions/{uuid}/` | 204; other users' ids are 404 (never 403) |

Errors: core's envelope (`not_authenticated` 401, `not_found`, `conflict` incl. `details.reason=stale_application_server_key`,
`validation_error` incl. `details={"endpoint": "unsupported_push_host"}`, `invalid`, `throttled` + `Retry-After`).

## Settings (`NotificationsSettings`, env = the Django setting name)

| Env | Default | Notes |
|---|---|---|
| `NOTIFICATIONS_CHANNELS` | empty | allowlist (comma list or JSON); `email` and `web_push` ship and must be opted in |
| `NOTIFICATIONS_DEFAULT_TIMEZONE` | `UTC` | quiet-hours fallback and a new preference row's zone |
| `NOTIFICATIONS_FANOUT_CHUNK` | 500 | ids per enqueued job |
| `NOTIFICATIONS_DELIVERY_MAX_ATTEMPTS` | 5 | transport-retry ceiling |
| `NOTIFICATIONS_DEFERRAL_MAX_HOPS` | 3 | quiet-hours re-deferral cap (independent counter) |
| `NOTIFICATIONS_IDEMPOTENCY_TTL_SECONDS` | 86400 | per-(channel, notification, address) guard |
| `NOTIFICATIONS_GROUPING_ENABLED` / `_RATE_LIMIT_ENABLED` | true | kill switches |
| `NOTIFICATIONS_PRESENCE_SUPPRESS_CHANNELS` | empty | inert until `hooks.presence_reader` is also set |
| `NOTIFICATIONS_LEDGER_RETENTION_DAYS` / `_DEADLETTER_RETENTION_DAYS` / `_PRUNE_BATCH_SIZE` | 30 / 90 / 10000 | |
| `NOTIFICATIONS_WEBPUSH_TTL_SECONDS` / `_TIMEOUT_SECONDS` / `_EXTRA_HOSTS` | 43200 / 10 / empty | extra hosts widen the SSRF allowlist |
| `NOTIFICATIONS_IN_APP_LABEL_I18N` | `{"en": "In-app"}` | JSON |
| `NOTIFICATIONS_QUEUE` (alias `NOTIFICATIONS_CELERY_QUEUE`) | `""` | passed to the enqueuer as `queue`, `None` when empty |
| `NOTIFICATIONS_WEB_PUSH_SCOPES` | `default` | element 0 must equal the web package's `DEFAULT_PUSH_SCOPE` |
| `NOTIFICATIONS_ACTION_RATE` / `_SUBSCRIBE_RATE` | `60/min` / `10/min` | the two DRF throttle scopes |
| `NOTIFICATIONS_USER_TABLE` / `_USER_PK_COLUMN` / `_USER_EMAIL_COLUMN` | empty / `id` / `email` | default e-mail source (Django read `EMAIL_FIELD` of the user model) |
| `VAPID_PRIVATE_KEY` (secret) / `VAPID_PUBLIC_KEY` / `VAPID_SUBJECT` | empty | `NOTIFICATIONS_`-prefixed spelling also accepted |

Callable seams (Django `NOTIFICATIONS_PUBLISHER`, `_TOPIC_BUILDER`, `_ROLE_RESOLVER`, `_KNOWN_TYPES`, `_VISIBLE_TYPES_FOR`, `_TYPE_LABEL`,
`_PRESENCE_READER`, `_IN_APP_SERIALIZER`, `_WEB_PUSH_TARGET_URL`, `_WEB_PUSH_SCOPE_CLAMP`, `_PERMISSION_CHECK`, `_EMAIL_RENDERER`,
`_EMAIL_TRANSPORT`, `_EMAIL_ADDRESS_RESOLVER`) are the fields of `runtime.NotificationHooks` (sync or async, except
`web_push_target_url`/`topic_builder`/`type_label`, which are called from pure code).

## Layers

`routers/` (HTTP only) -> `services/` (no FastAPI) -> `repositories/` (`protocols.py` + `sql.py`) -> `models.py`; one UoW per service method
(`uow.py`), `commit()` explicit, no UoW is ever nested. `runtime.Runtime` is the explicit dependency bundle (settings, session factory, cache,
type registry, channel registry, hooks, enqueuer, ledger); `public.py` is the facade. No global mutable state: the type registry and channel
registry are objects owned by the runtime. Repositories return ORM rows (acceptable per conventions); fakes are not shipped: the SQLite
harness is the fast path. Channels are async (`resolve_addresses`, `send`, `forget_address`); `build` stays sync and pure.

## Jobs, CLI, migrations

Celery tasks -> `jobs.py`: `deliver_batch`, `push_batch`, `prune_delivery_attempts` (plain async functions taking the `Runtime`; `run_job(runtime, name, kwargs)`).
`CELERY_BEAT_SCHEDULE`: run `prune-ledger` daily (CronJob `python -m notification_service.cli prune-ledger`, or `PeriodicTask("prune", partial(prune_delivery_attempts, rt), interval=86400)`).

`apply_async(eta=/countdown=/queue=)` -> the `Enqueuer` seam (`enqueue.py`). Default `InProcessEnqueuer`: asyncio tasks, **not durable** - queued and
quiet-hours-deferred work is lost on crash/restart (deferrals can be hours away). For at-least-once across restarts plug a queue (arq, Dramatiq, SQS) whose
worker calls `run_job(runtime, name, kwargs)`; kwargs are JSON-safe. Delivery is at-least-once and idempotent: a redelivered `deliver_batch` re-acquires the
per-address guards, so only what was not already DELIVERED is re-sent (the guard is released on build failure, send failure and RETRY, and by dead-letter replay).
`install` closes the enqueuer on shutdown before `install_core` disposes the engine.

CLI (`python -m notification_service.cli`): `generate-vapid-keys`, `replay-dead-letters [--channel --since --limit --dry-run --attempt-ids]`,
`prune-ledger`, `run-job NAME [--kwargs JSON]`, `check`. Set `CORE_REDIS_URL` so guards/counters are shared with the web processes.

Migrations: `migrations/versions/0001_initial.py`, branch `notifications`, tables/columns/indexes identical to Django's `kit_*`, guarded so it is safe on a
Django-migrated database (or `alembic stamp notifications_0001`).

## Security notes (kept from the Django version)

- `enabled_channels()` is THE allowlist, re-checked at delivery; operator broadcasts never bypass it. `in_app` is reserved.
- Web push: 404/410 prune, **403 never prunes** (Apple); SSRF-hardened endpoint allowlist (https, no userinfo, port 443 only, no IP literal, known push hosts + extras); registration reassigns a row on endpoint collision (no cross-account leak); `DELETE` of another user's id is 404; `endpoint`/`p256dh`/`auth` never leave the server, never in `repr`/`detail`/logs; `address_key` is `sha256(endpoint)[:32]`; stale `application_server_key` -> 409.
- VAPID private scalar never reaches a log record or exception message; one JWT per origin (no `aud` leakage), cached 6h.
- Idempotency guard acquired before build, released on build/send failure and RETRY; ADDRESS_GONE prunes by `address.key`.
- Dedup via a partial unique index + `ON CONFLICT DO NOTHING`; the dedup-suppression ledger rows are ONE batched write (PROPAGATION.md); grouping locks with `SELECT ... FOR UPDATE` and bumps atomically (PostgreSQL); the rate limiter and ledger fail open.
- `bypass_muted_decisions`: a MUTED channel keeps `defer_until=None` (documented asymmetry, preserved).

## Tests

```bash
uv sync && uv run pytest -q                                                    # SQLite (+ postgres-marked tests skipped)
CORE_TEST_DATABASE_URL=postgresql+asyncpg://user@host/throwaway uv run pytest -q   # every DB test runs on SQLite AND PostgreSQL
```

## Differences from the Django version

- Async everywhere; `pywebpush`/`requests` run in `asyncio.to_thread`. Channel contract: `resolve_addresses`/`send`/`forget_address` async, `is_configured(settings)`.
- Registries (types, channels) are per-app objects, not module globals; `register_channels()`/`restore_channels()` test gymnastics are gone. Channels are registered unconditionally by `build_runtime`.
- `recipient_id`/`user_id` are plain UUID columns (no FK to a user table this package does not own). Django's FKs on an adopted database keep working; on a fresh one add the FK in a host revision.
- E-mail addresses: `NotificationHooks.email_address_resolver`, else `NOTIFICATIONS_USER_TABLE` (a table read, not `get_user_model()`); with neither, e-mail recipients are SKIPPED/`no_address` and a WARNING is logged.
- Default e-mail transport is the FastAPI `messaging` facade (`facade_for_app`), `RuntimeError` -> FAILED when absent.
- Rate limiter works on core's `Cache` (get/set/add/delete, no INCR): atomic SETNX slots, O(limit) calls per consume.
- Ledger values are truncated to the column widths (Django on PostgreSQL would have lost the whole flushed batch on an over-long `detail`); the dedup-suppression rows are written in the dispatch transaction itself.
- Preference writes are `UPDATE ... WHERE version = :v` (race-safe); a lost first-create race is a 409 instead of a 500. Quiet-hours times cannot be cleared by `null` (as in Django: `None` = "not provided").
- Admin reads (`list_all_for_admin`, `get_for_admin`) stay service methods only (the Django package had no admin URLs; its admin site is skipped).
- Added: `NotificationsFacade`, typed events (`NotificationsDispatched`, `NotificationRead`, `AllNotificationsRead`), `check_on_startup`, `run-job`/`check` CLI commands.

## Not ported

Django admin (`admin.py`), `AppConfig.ready()`/`runtests*.py` harnesses (replaced by pytest), `CHECK (>= 0)` constraints Django adds for `PositiveIntegerField`
columns, and Django's auto-generated names of the plain (`db_index`) indexes. Nothing functional is dropped.

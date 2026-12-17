# `core` (FastAPI) - cross-cutting layer for the layered architecture

FastAPI sibling of [`../django`](../django/README.md). Same role: the dependency root every other
backend package imports. Layering (see `docs/fastapi-conventions.md`):

    router -> service -> repository      (services never import FastAPI;
                                          UoW per domain per service method; events after commit)

Vendored by degit - no pip package. **It lands in a host as `backend/core/` and is imported as `core`.**
Other FastAPI packages vendor as `<name>_service` and do `from core.errors import NotFoundError`.

Stack: Python >= 3.12, FastAPI >= 0.121, Pydantic v2 + pydantic-settings, SQLAlchemy 2 async
(asyncpg in prod, aiosqlite in tests), uuid-utils, cryptography, httpx, phonenumbers;
`redis` optional (cache/idempotency).

## Install

```bash
pnpm dlx degit thelol3882/shared-kit/core/backend/fastapi backend/core
# private repo:
pnpm dlx degit git@github.com:thelol3882/shared-kit/core/backend/fastapi backend/core
```

`backend/` must be on `sys.path` (so `import core` works). Then install the dependencies from
`pyproject.toml` (`fastapi pydantic-settings sqlalchemy[asyncio] uuid-utils cryptography httpx
phonenumbers`, plus `asyncpg` and optionally `redis`). The `pyproject.toml`, `uv.lock`, `tests/`
and this README are the dev harness; copy or delete them as you like.

## Wiring checklist

- [ ] `backend/core/` present, `backend/` importable.
- [ ] Env: `CORE_TRUSTED_PROXIES` (prod, your proxy/LB IPs/CIDRs), `CORE_ADMIN_ROLES` if not `admin`,
      `CORE_SUPPORTED_LANGUAGES`/`CORE_DEFAULT_LANGUAGE`, `CORE_ENCRYPTION_KEYS` for every purpose in
      use, `DATABASE_URL` (or `CORE_DATABASE_URL`), `CORE_REDIS_URL` if you have Redis.
- [ ] Run uvicorn with `--no-proxy-headers` so the ASGI peer is the real TCP peer; core resolves
      `X-Forwarded-For`/`CF-Connecting-IP` itself against `CORE_TRUSTED_PROXIES`.
- [ ] One call in your app factory:

```python
from fastapi import FastAPI
from core.app import install_core
from core.logs import setup_logging

setup_logging()                          # JSON logs (CORE_LOG_JSON=false -> colored console)
app = FastAPI(lifespan=my_lifespan, redirect_slashes=False)      # optional host lifespan keeps working
install_core(app, actor_resolver=auth_service.actor_resolver)   # settings from env
auth_service.install(app)                # each package: install(app, *, prefix="/api/<default>")
```

- [ ] **Alembic**: `target_metadata = core.db.Base.metadata` after importing every package's models;
      see "Migrations" in `docs/fastapi-conventions.md`.
- [ ] Create the app with `FastAPI(redirect_slashes=False)`: route paths keep Django's trailing slashes
      exactly and `/x` must not redirect to `/x/`. Package routers are mount-relative; each package's
      `install(app, *, prefix=...)` takes the mount prefix.
- [ ] Web clients keep working unchanged: the error envelope and offset pagination shape equal the
      Django side (see "Where it differs / wire contract").

## What you get

| Concern | Module | Key exports |
|---|---|---|
| One-call wiring | `app.py` | `install_core(app, settings=None, *, session_factory, event_bus, cache, actor_resolver, trace_middleware)` |
| Errors | `errors.py` (no FastAPI import) | `AppError(message, code, details, status, field=, headers=)`; `NotFoundError` 404, `ConflictError` 409, `ValidationError` 400, `BadRequestError` 400, `PermissionDeniedError` 403 (`required_role=`), `UnauthorizedError` 401, `TooManyRequestsError` 429 (`retry_after=`), `InternalServerError` 500, `ServiceUnavailableError` 503 |
| Error codes | `error_codes.py` | `CoreErrorCode`, `register_error_codes(owner, StrEnum)` (duplicate-safe), `registered_error_codes()` |
| Handlers | `exception_handlers.py` | `register(app)` (called by `install_core`), `envelope(...)` |
| Settings | `config.py` | `CoreSettings` (`CORE_*`), `get_core_settings()`, `set_core_settings()`, `reset_core_settings()`, `state_settings(cls, "attr")` for package settings |
| DB | `db.py` | `Base` (naming convention), `JSONType`, `create_engine`, `create_session_factory`, `get_session_factory`/`SessionFactoryDep`, `get_session`/`SessionDep`, `SessionFactory` |
| Models | `models.py` | `BaseModel` (abstract: UUIDv7 pk + timestamps + audit + version), mixins `UUIDv7PkMixin`, `TimestampMixin`, `AuditMixin`, `VersionMixin`, `SoftDeleteMixin`, `SingletonMixin` + `get_solo()`, `UTCDateTime`, `uuid7()` |
| Repositories | `repositories.py` | `SqlRepository[ModelT]` (`get_by_id`, `exists`, `add`, `optimistic_update`, `soft_delete`, `_select()`), `InMemoryRepository[T]`, `Repository` Protocol |
| Unit of Work | `uow.py` | `UnitOfWork` Protocol, `SqlUnitOfWork` (override `_init_repositories`), `InMemoryUnitOfWork`, `sql_uow_factory` |
| Events | `events.py` | `EventBus(strict=, background=)`, `EventCollector`, `EventPublisher` Protocol, `spawn_background` |
| Deps | `deps.py` | `CoreSettingsDep`, `EventBusDep`, `EventCollectorDep` (drained after the endpoint), `CacheDep`, `LangDep` |
| Actor / authz | `permissions.py` | `Actor(id, roles, email=None)` frozen; guards `require_authenticated/_role/_any_role/_all_roles/_admin/_self_or_admin`; deps `CurrentActor`, `OptionalActor`, `AdminActor`, `roles_required(...)`; the seam `resolve_actor`, `ActorResolver` |
| Context | `context.py` | contextvars: actor id/email, trace id, lang, request context (`get_current_actor_id`, `set_current_actor_id`, `get_trace_id`, ...) |
| i18n | `i18n.py` | `localize`, `resolve_lang`, `coerce_i18n`, `I18n` (Pydantic type), `i18n_column()` |
| Encryption | `crypto.py` | `EncryptedText(purpose=...)` column type, `encrypt_text/decrypt_text/get_cipher/get_primary_key/is_encrypted`, `CryptoConfigError` |
| Cache | `cache.py` | `Cache` Protocol (`get`, `set`, `add` = SETNX, `delete`, `incr` = atomic counter with TTL on create, `pop` = atomic GETDEL for single-use claims), `MemoryCache` (sweeps expired keys), `RedisCache` (incr/pop via Lua, any Redis version) |
| Idempotency | `idempotency.py` | `dedup_key`, `run_once`, `acquire`, `release` (fall-open) |
| Client IP | `net.py` | `resolve_client_ip(request)`, `resolve_client_ip_from(peer, headers, trusted_proxies=, debug=)` |
| Logging | `logs/` | `setup_logging()`, `JSONFormatter`, `ColoredConsoleFormatter`, `TraceContextFilter`, `TraceMiddleware` (pure ASGI) |
| Rate limiting | `throttle.py` | `Throttle(cache, "5/min", scope=)`, `rate_limit("5/min", scope=, by="user_or_ip"|"anon"|"ip")` dependency factory (`anon` = DRF AnonRateThrottle, authenticated actors skipped), `parse_rate` (429 `throttled` + `Retry-After`, fail-open) |
| Pagination | `pagination.py` | `apply_ordering`, `Page[T]`, `PageParams`, `PageParamsDep`, `paginate_select`, `parse_page_params`; cursor: `CursorParams`, `CursorPage[T]`, `encode_cursor/decode_cursor`, `InvalidCursorError` |
| Schemas | `schemas.py` | `BaseSchema`, `BaseOutput`, `BaseUpdate`, `to_public_media_url`, `PublicUrl` |
| Validators | `validators.py`, `password_validators.py` | `validate_e164(value, allow_blank=, field=)`, `E164`; `validate_password(pw, user_attrs=)` (length/common [Django's list in `data/`]/numeric/similarity/HIBP -> one `ValidationError(code="password_too_weak")`), `assert_password_not_pwned()` / `breach_count()` (HIBP k-anonymity, fail-open, async) |
| Result | `result.py` | `Ok`, `Err`, `Result`, `ok`, `err`, `from_optional`, `from_exception` |
| Jobs / CLI | `jobs.py`, `cli.py` | `PeriodicTask(lock=cache)`; `run_async`, `open_session_factory` |
| Test helpers | `testing.py` | `make_app` (`redirect_slashes=False`), `make_settings`, `actor_for`, `admin_actor`, `override_actor`, `async_client`, `sqlite_session_factory`, `postgres_session_factory` (`CORE_TEST_DATABASE_URL`, marker `postgres`), `capture_events` |

Not shipped: Django admin (`admin.py`). If you want an admin UI, `sqladmin` is a reasonable optional add-on in the host.

## Settings (`CORE_*`, `config.CoreSettings`)

| Env var | Default | Used by |
|---|---|---|
| `CORE_DEBUG` | `false` | dev-only behaviour: derived dev encryption keys, trust first `X-Forwarded-For`. **Never in prod.** |
| `CORE_SECRET_KEY` | none | only seeds the DEBUG dev encryption keys |
| `CORE_ADMIN_ROLES` | `admin` | `Actor.is_admin`, `require_admin` (comma list or JSON) |
| `CORE_SUPPORTED_LANGUAGES` / `CORE_DEFAULT_LANGUAGE` | `en` / `en` | `i18n` |
| `CORE_TRUSTED_PROXIES` | empty | `net`, `TraceMiddleware`. Empty = forwarded headers ignored (fail-safe) |
| `CORE_LOG_EXCLUDED_PATHS` | `/health,/health/,/ready,/ready/` | `TraceMiddleware` skips these (no trace id, no log) |
| `CORE_LOG_JSON` / `CORE_LOG_LEVEL` | `true` / `INFO` | `setup_logging` |
| `CORE_ENCRYPTION_KEYS` | `{}` | JSON `{"purpose": ["newest", "older"...]}`; first key encrypts, rest only decrypt |
| `CORE_BACKEND_PUBLIC_URL` | empty | `to_public_media_url` |
| `CORE_DATABASE_URL` or `DATABASE_URL` | none | `install_core` creates/disposes the engine in the lifespan |
| `CORE_REDIS_URL` | none | `install_core` uses `RedisCache` instead of `MemoryCache` |
| `CORE_PWNED_CHECK_ENABLED/_TIMEOUT/_THRESHOLD/_CACHE_TTL` | `true/2.0/1/3600` | HIBP check |

Settings access: `get_core_settings()` is env-backed and cached; `install_core(app, settings)` (or
`set_core_settings`) replaces it process-wide, `reset_core_settings()` undoes that (tests; the
harness resets automatically). It is also a normal dependency (`CoreSettingsDep`),
but do NOT rely on `dependency_overrides[get_core_settings]`: non-request code (`crypto`, `EncryptedText`,
guards) reads the function directly and would not see it. Use `install_core(app, settings)` /
`set_core_settings` and reset in an autouse fixture (the harness does). Packages declare their own class
(`env_prefix="AUTH_"`) and expose it with `state_settings(AuthSettings, "auth_settings")`: a host
overrides by setting `app.state.auth_settings = AuthSettings(...)`.

## Design decisions (and where this differs from the Django side)

- **Error envelope = Django's `{code, message, details}` + `trace_id`.** Web clients in this repo
  consume it. Request-validation failures are **400** (not FastAPI's 422), code `invalid`,
  message `Invalid input.`, `details` in DRF's nested shape (`{"name": ["This field is required."],
  "items": [{"qty": [...]}, {}], "tags": {"1": [...]}, "non_field_errors": [...]}`, DRF wording for the
  common pydantic errors, union-member segments dropped; malformed JSON -> `parse_error`). A
  stray `pydantic.ValidationError` reaching the edge is a bug -> 500; validate inside services with
  `core.schemas.parse_input(Model, data)`, which raises core `ValidationError` (400 `invalid`, same details). Any path-parameter validation failure
  (bad uuid/int, and also a `Literal`/`Enum` path value that does not match) -> 404 `not_found`, because
  Django URL converters never match; query/body problems stay 400. Unknown routes/405 are enveloped too;
  SQLAlchemy `IntegrityError` -> 409 `conflict`, `NoResultFound` -> 404; unhandled -> 500
  `internal_server_error` with a generic message, logged by the unhandled-error handler with the trace id and request context (taken from
  `scope["state"]`, since the contextvars are already cleared) and then re-raised to the server, so host
  handlers and Sentry/APM ASGI wrappers still see it (the server may log its own traceback too).
  Client disconnects are logged at INFO, not as errors. No `UnprocessableError`: the wire has no 422.
  Django serializer-level checks (`validate_<field>`, `validate()`) become Pydantic validators
  (`field_validator`/`model_validator`): they surface as code `invalid` + per-field `details`.
- **Edge auth errors reproduce DRF**: `CurrentActor`/`AdminActor`/`roles_required` give 401
  `not_authenticated` "Authentication credentials were not provided." and 403 `permission_denied`
  "You do not have permission to perform this action." with `details.required_role` (sorted list). The
  service-level `require_*` guards keep Django's *service* codes (`unauthorized`, `permission_denied`).
  The `X-Trace-ID` header (also `X-Request-ID`) echoes the trace id.
- **Pagination** keeps `StandardResultsSetPagination`'s wire shape: `count, num_pages, page,
  page_size, next, previous, results`, absolute-URL `next`/`previous`, page 1 linked without `?page`,
  `page_size` default 20/max 100, link query params sorted by name like DRF, out-of-range page -> 404
  `Invalid page.`. List ordering: `apply_ordering(stmt, ?ordering, allowed, default)` honours client
  `?ordering=` only for allow-listed names (unknown terms silently dropped, then the default applies) and
  always appends the pk as tie-breaker, like `BaseAPIView`. (control-plane's integer
  `next`/`previous` is not used.) Cursor pagination is available separately.
- **`Actor`** keeps the Django name and fields (`id`, `roles`), is frozen (`roles` is a `frozenset`),
  and gains an optional `email`. core never authenticates; see "Authentication seam".
- **Audit columns** keep Django's names `created_by`/`updated_by` (+ `version`, `deleted_at`) so a table
  can be adopted from Django; they are stamped in a SQLAlchemy `before_flush` hook from the actor
  contextvar, and by `optimistic_update`. System writes (no actor) never overwrite a stamp.
- **Optimistic lock is explicit**, as in Django: `version` is bumped only by
  `SqlRepository.optimistic_update(pk, version, data)` (`UPDATE ... WHERE version = :v`); a stale
  version raises `ConflictError(details={expected_version, current_version})`. Not SQLAlchemy's
  `version_id_col`, because the version to compare comes from the client.
- **Events are typed frozen dataclasses** (control-plane style), not Django's `"article.created"` strings
  with kwargs. Port `EventBus.emit("x.y", a=1)` to `@dataclass(frozen=True) class XY: a: int`.
  Delivery is after the endpoint succeeded, before the response is sent. A failing in-process
  handler is logged and isolated (Django behaviour; `EventBus(strict=True)` propagates). Celery's
  `async_task=True` becomes `subscribe(..., background=True)` routed through a pluggable
  `BackgroundDispatcher` (default: asyncio task - **not durable**, lost on crash; `install_core` waits for/cancels in-flight ones at shutdown via `drain_background()`) - plug a queue in the host.
- **`scope="function"`** is supported (FastAPI >= 0.121; pinned in `pyproject.toml`), so
  `EventCollectorDep` drains right after the endpoint returns. If the endpoint raises (including
  `AppError`), queued events are dropped.
- **Unit of Work** rows stay usable after the block: on a clean exit instances are detached before the
  rollback (which would otherwise expire them). Forgotten `commit()` is loud: a clean exit with uncommitted
  writes (flushed, pending, or an INSERT/UPDATE/DELETE executed on the session) rolls back, logs an error and
  raises `RuntimeError("UoW exited with uncommitted writes; call commit() or raise")`. It is async and explicit: `commit()` is manual, exit always rolls back (no auto-commit
  like Django's `atomic()`).
- **Idempotency** takes the cache explicitly (`run_once(cache, key, fn)`, `fn` async) instead of Django's
  global cache; same fall-open semantics.
- **Logging package is `core/logs/`**, not `logging/`, so the vendored directory can never shadow the
  stdlib. `TraceMiddleware` is pure ASGI, accepts `X-Trace-ID` or `X-Request-ID` (sanitised to
  `[\w.-]{1,64}`, else replaced), records timing + trusted-proxy client IP, logs one access line (ERROR for
  5xx incl. unhandled exceptions). The actor dependency fills `user_id` into the log context.
- **Encryption** semantics are identical (purpose-scoped `MultiFernet`, `v1:` prefix, legacy plaintext
  reads, dev key only with `CORE_DEBUG`, a missing purpose raises `CryptoConfigError` and never falls
  back). `EncryptedText(purpose=...)` replaces `EncryptedTextField`. Rotation procedure: see `crypto.py`.
- **i18n**: `Accept-Language` is parsed with q-values and `en-US` falls back to `en` (Django only looked
  at the first tag, exact match).
- **Naive datetimes**: `UTCDateTime` makes SQLite return tz-aware UTC so tests behave like PostgreSQL.

## Authentication seam

core owns `Actor`, the guards and the dependencies; the auth package owns authentication.
`resolve_actor(conn)` (in `permissions.py`; takes an `HTTPConnection`, so it works on WebSocket routes too) checks `conn.state.actor`, then
`app.state.actor_resolver` (`async (HTTPConnection) -> Actor | None`, pass to `install_core(actor_resolver=...)`),
else anonymous. `CurrentActor` raises 401 on anonymous; `OptionalActor` yields `None`.
Resolver contract: no credentials -> `None`; invalid/expired credentials -> raise `UnauthorizedError`
(401, even on `OptionalActor` endpoints, like simplejwt); mapping `is_staff`/`is_superuser` to
`CORE_ADMIN_ROLES` is the resolver's job. Every actor dependency also sets the actor contextvar (audit stamping) and the log `user_id`.
Tests: `override_actor(app, actor_for("admin"))` - no auth code needed.

## Tests

```bash
cd core/backend/fastapi
uv sync
uv run pytest -q          # 154 passed + 2 postgres tests (CORE_TEST_DATABASE_URL)
```

`tests/conftest.py` aliases this directory as `core` in `sys.modules` through `importlib` and
**never** puts it (or `core/backend/`) on `sys.path`; pytest runs with `--import-mode=importlib`.
Reason: the directory is literally named `fastapi/`, so on `sys.path` `import fastapi` would resolve to
it instead of the real FastAPI (`tests/test_harness.py` asserts this cannot happen). The same pattern
is required in every package harness - see `docs/fastapi-conventions.md`.

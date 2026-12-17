# `auth_service` (FastAPI) - the identity provider

FastAPI port of [`../django`](../django/README.md). Same wire contract (paths with trailing slashes,
JSON, status codes, error `code`s, pagination envelope, `Retry-After`), same table / column names,
so the **`auth/web` BFF works unchanged** and a project can switch backends on the same database.
Layering per `docs/fastapi-conventions.md`: `routers` (HTTP only) -> `services` (no FastAPI) ->
`repositories` (Protocol + SQL) -> `models`. Built on [`core`](../../../core/backend/fastapi/README.md).

Features: email/phone login, JWT access/refresh with rotation and DB-authoritative reuse detection,
token families + per-family access-token deny-list, absolute session cap, session management, OTP
(email + phone), password reset, admin password-setup magic link, self-service password change,
extensible social login (Google, Apple), TOTP MFA (+ recovery codes), passkeys (WebAuthn), HIBP
password policy, new-device alert, impossible-travel detection, WebSocket tickets, and the
`actor_resolver` that plugs into core's auth seam.

## Install

```bash
pnpm dlx degit thelol3882/shared-kit/auth/backend/fastapi backend/auth_service
# private repo:
pnpm dlx degit git@github.com:thelol3882/shared-kit/auth/backend/fastapi backend/auth_service
```

`core` must be vendored too (`backend/core/`) and `backend/` importable. Dependencies (see
`pyproject.toml`): core's (`fastapi pydantic-settings sqlalchemy[asyncio] uuid-utils cryptography httpx
phonenumbers`) plus `pyjwt pyotp webauthn user-agents alembic`, a driver (`asyncpg`), and optionally
`redis` (REQUIRED in production for single-flight refresh, lockouts, tickets across processes),
`google-auth` (Google login), `geoip2` (impossible travel), `argon2-cffi` / `bcrypt` (only to verify
legacy Django hashes in those formats). `pyproject.toml`, `uv.lock`, `tests/` and this README are the
dev harness.

## Wiring checklist (FastAPI host)

- [ ] `backend/core/` and `backend/auth_service/` present, `backend/` on `sys.path`.
- [ ] Env (see the settings table): `AUTH_JWT_SECRET`, `CORE_ENCRYPTION_KEYS`
      with a `"totp"` key (`{"totp": ["<fernet key>"]}`), `DATABASE_URL`, `CORE_REDIS_URL`,
      `CORE_TRUSTED_PROXIES`, `WEBAUTHN_RP_ID` / `WEBAUTHN_RP_NAME` / `WEBAUTHN_ORIGINS` (RP ID is
      permanent per credential), `GOOGLE_OAUTH_CLIENT_IDS` / `APPLE_OAUTH_CLIENT_IDS`, `MFA_TOTP_ISSUER`.
- [ ] One app factory:

```python
import auth_service
from auth_service import AuthHooks
from core.app import install_core

app = FastAPI(redirect_slashes=False)
install_core(app, actor_resolver=auth_service.actor_resolver)       # the auth seam
auth_service.install(app, hooks=AuthHooks(send_otp=..., send_password_reset=...,
                     send_temp_password=..., send_security_alert=...))   # mounts /v1/auth
```

- [ ] **Delivery hooks** (`AuthHooks`, async callables; Django's `AUTH_*_SENDER` settings): `send_otp(channel,
      recipient, code, lang)`, `send_password_reset(email, code, lang)`, `send_temp_password(email, pw,
      lang)`, `send_security_alert(payload)`. An unset hook logs a warning and no-ops. auth does **not**
      import `messaging`: write thin adapters, e.g.
      `async def send_otp(ch, to, code, lang): await get_provider(ch).send(recipient=to, body=f"Code: {code}")`.
      Delivery runs in a background event subscriber (default dispatcher = asyncio task, not durable;
      plug a queue into `EventBus(background=...)` if OTP delivery must survive a crash).
- [ ] **Alembic**: add `backend/auth_service/migrations` to `version_locations`, import
      `auth_service.models` in `env.py`, `alembic upgrade heads` (see "Migrations").
- [ ] Run uvicorn with `--no-proxy-headers`; core resolves the client IP against `CORE_TRUSTED_PROXIES`.
      Sessions, lockouts of the same IP, the refresh fingerprint and impossible travel all use it.
- [ ] Schedule `cleanup-refresh-tokens` (daily) - see "Jobs / CLI".
- [ ] Point the BFF at the app: `auth.config.ts` paths are `/v1/auth/...` (the default mount). Another
      mount: `install(app, prefix="/api/auth")` and change `paths` accordingly.

### The user model

Django made every host define a concrete `User(AbstractAuthUser)` (`AUTH_USER_MODEL`). SQLAlchemy has no
swappable user, so this package **ships the concrete model**: `auth_service.models.User`, table
`auth_users` (the table name from the Django README recipe), columns of `AbstractAuthUser` +
`AbstractBaseUser` + `PermissionsMixin` (`password last_login is_superuser email full_name phone roles
email_verified phone_verified is_active is_staff must_change_password` + core's `id created_at updated_at
created_by updated_by version`). Extending it: keep host-specific columns in a **1:1 table keyed by
`auth_users.id`** (recommended), or subclass `User` with joined-table inheritance. Other packages never
import the model; they use `auth_service.public` (below). If your existing Django table is not called
`auth_users`, rename it or create a view; the FK columns of the other auth tables reference `auth_users.id`.

### Authentication seam and the public facade

`auth_service.actor_resolver(conn)` is what core's `resolve_actor` calls. No credentials -> `None`
(anonymous); credentials present but invalid / expired / revoked / user inactive -> **401** (even on
`OptionalActor` endpoints, like simplejwt). `is_staff` / `is_superuser` map to `CORE_ADMIN_ROLES`, plus
`user.roles`. HTTP: `Authorization: Bearer <access>`; the token's `session_family_id` is checked against
the revoked-family deny-list. **WebSocket**: `?ticket=<single-use ticket>` (minted by `POST /ws-ticket/`;
unknown / used ticket -> anonymous, so the consumer closes 4401); `?token=` only when
`AUTH_WS_ALLOW_QUERY_TOKEN=true`.

**Reserved role `superuser` (rbac pairing).** rbac's superuser bypass is keyed on the role `"superuser"`.
The resolver adds it to the `Actor` **only when `user.is_superuser`** is true (and strips it if it was
smuggled into the `roles` column); `is_staff` / `is_superuser` still imply `CORE_ADMIN_ROLES`. It can never
be granted: `AUTH_ROLES` / `AUTH_MFA_REQUIRED_ROLES` containing it fail settings validation, and
`StaffService` / `UserService.update_user` reject it with `invalid_role`; `cli create-user --role superuser`
is refused (use `--superuser`). Tested.

`from auth_service.public import AuthFacade, UserInfo, get_auth_facade` is the only import other packages
make (ws-gateway, rbac, ...): `authenticate_access_token(raw) -> Actor`, `actor_for_user_id(id)`,
`issue_ws_ticket(actor)`, `consume_ws_ticket(ticket) -> UUID | None` (single use),
`consume_ws_ticket_actor(ticket)`, `get_user`, `get_user_by_email`, `find_user_id_by_email`,
`create_customer`, `revoke_all_sessions`. `install()` sets `app.state.auth_facade`; tests set it to a fake.

## Settings (`AuthSettings`, `auth_service.settings`)

Env names keep Django's where Django had one. `app.state.auth_settings = AuthSettings(...)` or
`install(app, settings)` overrides the env.

| Env var | Default | Django equivalent / meaning |
|---|---|---|
| `AUTH_JWT_SECRET` | required (`CORE_SECRET_KEY` is used only under `CORE_DEBUG`); none -> `AuthConfigError` | `SIMPLE_JWT["SIGNING_KEY"]` |
| `AUTH_JWT_ALGORITHM` / `_ISSUER` / `_AUDIENCE` | `HS256` (HS256/384/512 only) / none / none | `SIMPLE_JWT` |
| `AUTH_ACCESS_TOKEN_LIFETIME` / `AUTH_REFRESH_TOKEN_LIFETIME` | `900` / `604800` (seconds or ISO 8601) | `ACCESS/REFRESH_TOKEN_LIFETIME` |
| `AUTH_ABSOLUTE_SESSION_LIFETIME` | 30 days | same (also caps the refresh JWT `exp`) |
| `AUTH_LEGACY_REFRESH_ACCEPT` | `false` | new: Django-migration window, one rotation of a rowless refresh token |
| `AUTH_PASSWORD_HASH_ITERATIONS` | `1000000` | PBKDF2-SHA256 iterations for NEW hashes (lower only in tests) |
| `AUTH_ROLES` | `customer,manager,admin` | `constants.ROLES` |
| `AUTH_LOCKOUT` / `OTP_LOCKOUT` / `MFA_LOCKOUT` | JSON `{"MAX_FAILED_ATTEMPTS","LOCKOUT_DURATION_MINUTES","ATTEMPT_WINDOW_MINUTES"}`; 5/30/30, 5/15/15, 5/15/15 | same |
| `AUTH_THROTTLE_RATES` | JSON, partial ok; `login 10/min, token_refresh 30/min, logout 30/min, otp_request 5/min, otp_verify 10/min, password_reset_request 5/min, password_setup 20/min, social_login 10/min, ws_ticket 30/min, mfa_verify 10/min, mfa_manage 30/min, passkey_auth 10/min, passkey_manage 30/min` | `DEFAULT_THROTTLE_RATES` |
| `MFA_TOTP_ISSUER` | `App` | same |
| `AUTH_MFA_REQUIRED_ROLES` | empty | same (advisory flag only) |
| `WEBAUTHN_RP_ID` / `_RP_NAME` / `_ORIGINS` / `_CHALLENGE_TTL_SECONDS` | `localhost` / `App` / `http://localhost:3000` / `300` | same |
| `GOOGLE_OAUTH_CLIENT_IDS` / `APPLE_OAUTH_CLIENT_IDS` | empty (provider -> 400 `provider_not_configured`) | same; Apple needs BOTH the Bundle ID and the Services ID |
| `AUTH_NEW_DEVICE_ALERT` | JSON `{"MAX_PER_WINDOW": 3, "WINDOW_MINUTES": 60}` | same |
| `GEOIP_PATH` | empty (impossible travel is a no-op) | same: `.mmdb` file or directory with `GeoLite2-City.mmdb` |
| `WS_TICKET_TTL_SECONDS` | `15` | same |
| `AUTH_WS_ALLOW_QUERY_TOKEN` | `false` | new: accept an access JWT in `?token=` on WebSocket routes |

Core settings used: `CORE_ADMIN_ROLES`, `CORE_ENCRYPTION_KEYS` (**purpose `totp`, required outside
`CORE_DEBUG`**), `CORE_TRUSTED_PROXIES`, `CORE_REDIS_URL`, `CORE_PWNED_CHECK_*`, `CORE_PASSWORD_MIN_LENGTH`.

## Endpoints (mount `/v1/auth`)

| Method + path | Auth | Throttle scope | Result |
|---|---|---|---|
| `POST /login/` | - | login (IP) | token pair `{access, refresh, expires_in, refresh_expires_in, user, session, mfa_setup_required}` or `{mfa_required: true, mfa_token}` |
| `POST /login/phone/` | - | login | token pair |
| `POST /login/mfa/` | - | mfa_verify | token pair |
| `POST /logout/` | refresh token in body (RFC 7009) | logout | `{message}` always 200 |
| `POST /token/refresh/` | refresh token in body | token_refresh | `{access, refresh}` |
| `GET /sessions/`, `DELETE /sessions/{id}/` | Bearer | - | paginated `SessionOut`; 204 |
| `GET /social/providers/`, `POST /social/{provider}/` | - | social_login | `[{id, display_name}]`; token pair |
| `POST /otp/email/request/`, `/otp/email/verify/`, `/otp/phone/request/`, `/otp/phone/verify/` | - | otp_request / otp_verify | `{message}` |
| `POST /password-reset/`, `/password-reset/verify/` | - | password_reset_request / none | `{message}` |
| `POST /password/setup/generate/` | Bearer, admin | - | `{token, expires_at}` |
| `POST /password/setup/complete/` | - | password_setup | `{message}` |
| `GET`/`PATCH /me/`, `POST /me/password/` | Bearer | - | `UserOut`; `{message}` |
| `POST /ws-ticket/` | Bearer | ws_ticket (user) | `{ticket, ttl_seconds}` |
| `GET /mfa/totp/`, `POST /mfa/totp/{enroll,confirm,activate,disable}/`, `POST /mfa/recovery-codes/regenerate/` | Bearer | mfa_manage (user) | status / `{secret, otpauth_uri}` / `{recovery_codes}` / ... |
| `POST /passkeys/registration/{options,verify}/` | Bearer | passkey_manage | options JSON / `201` passkey |
| `POST /passkeys/authentication/{options,verify}/` | - | passkey_auth | options JSON / token pair or `{mfa_required, mfa_token}` |
| `GET /passkeys/`, `PATCH`/`DELETE /passkeys/{id}/` | Bearer | passkey_manage | paginated; rename (optimistic `version`); 204 |

`StaffService` / `UserService` admin lifecycle and `SessionService.revoke_any` / `list_all_for_user_id`
have **no HTTP view** (same as Django: host-specific admin policy); wrap them in your own routes.
Errors: `{code, message, details, trace_id}`; refresh keeps DRF's raw `{"detail": ...}` for
`Session expired` / `Token is invalid or expired` (cached-replay mismatch) / 503 in-progress.

## Security notes (kept from the Django package, all tested)

- **One minting path.** Every login (password, phone, social, passkey, MFA step 2) goes through
  `AuthService.issue_tokens`: it generates `session_family_id`, bakes it into the refresh token, creates
  the `Session`, writes the `RefreshTokenRecord` ledger row (SHA-256 of the token, never the raw token) in
  one transaction. A hand-rolled second path would produce tokens the family deny-list cannot revoke.
- **The DB ledger is the correctness boundary; the cache is an optimisation.** Rotation is one
  transaction with an atomic `active -> consumed` claim, so even with the cache down two racing rotations
  cannot both win. Reuse of a consumed/revoked JTI revokes the family (cache pointer -> DB hash -> DB JTI
  lookup, survives a cache flush). Concurrent same-JTI refreshes coalesce through a cache lock + 60 s
  cached response bound to user id and IP+UA fingerprint (a mismatch is a 401 and never revokes).
- **Absolute session cap** (`Session.absolute_expiry`, set once at login) - rotation slides `expires_at`
  but never past it.
- **Revoke on every password mutation** (reset, change, admin reset, setup completion) via
  `SessionService.revoke_all_in_uow` inside the same transaction as the password write: Session rows +
  ledger + cache deny-marker for each family. Self-service change spares the caller's family (taken from the
  access token's `session_family_id` claim).
- **Password policy on every user-chosen password** (length, common, numeric, similarity to email/name,
  HIBP k-anonymity - fail-open when HIBP is down) through `core.password_validators`.
- **Fail-open vs fail-closed**: lockouts, throttles, the family deny-list, the geo lookup and the
  new-device rate limit fall open on a cache outage; passkey challenges and Apple/Google verification
  fail CLOSED.
- **TOTP**: secret `EncryptedText(purpose="totp")`; confirm-before-enable *and* acknowledge-before-enforce
  (`enroll_start` -> `confirm` -> `activate`); +-1 step drift, no replay (`last_accepted_step`); recovery
  codes hashed + single-use via conditional UPDATE; disable / regenerate need password OR a valid code;
  `mfa_token` is hashed, single-use, 5 min, rate limited per token AND per user, one generic `invalid_mfa`.
  Key rotation is the mandatory three steps: deploy `[new, old]` -> `python -m auth_service.cli
  reencrypt-totp` -> `reencrypt-totp --check` reports 0 -> only then drop `old`.
- **Passkeys**: RP settings are config; zero sign-count is "unsupported", a non-advancing non-zero count is a
  clone; `user_verified` from the signed authenticator data decides the TOTP gate; the last sign-in method
  cannot be deleted.
- **Apple**: `email_verified` / `is_private_email` string-vs-bool coercion (`"false"` is NOT verified);
  an unverified (or untrusted-provider) email never auto-links to an existing account.
- **Anti-enumeration**: reset / OTP request answer identically for known and unknown destinations;
  wrong-email and wrong-password take the same time (dummy PBKDF2) and give the same error.
- Deployment: the one-time password-setup page must send `Referrer-Policy: no-referrer` and nginx must not
  duplicate Next.js's security headers (see PROPAGATION.md) - a host / `auth/web` concern.

## Jobs / CLI

Celery tasks became plain async functions (`auth_service.jobs`) and event subscribers (registered by
`install`, `background=True`):

| Django task | Now | Schedule |
|---|---|---|
| `log_login_attempt` | written inline in its own short transaction (failure swallowed) | - |
| `send_email_otp` / `send_phone_otp` | `OtpIssued` -> `hooks.send_otp` | - |
| `send_password_reset_email` | `PasswordResetCodeIssued` -> `hooks.send_password_reset` | - |
| `send_admin_temp_password_email` | `AdminTempPasswordIssued` -> `hooks.send_temp_password` | - |
| `send_new_device_alert` | `NewDeviceLogin` -> `jobs.send_new_device_alert` -> `hooks.send_security_alert` | - |
| `enrich_session_geolocation` | `SessionIssued` -> `jobs.enrich_session_geolocation` | - |
| `cleanup_expired_refresh_token_records` | `jobs.cleanup_expired_refresh_token_records(session_factory)` / CLI | daily |

```bash
python -m auth_service.cli cleanup-refresh-tokens             # or: run-job cleanup-refresh-tokens
python -m auth_service.cli create-user --email a@b.co --password '...' --superuser   # new: no manage.py
python -m auth_service.cli reencrypt-totp [--check]           # TOTP key rotation sweep (new)
```

In-process alternative: `PeriodicTask("auth-cleanup", partial(jobs.cleanup_expired_refresh_token_records, factory), interval=86400).start()`
from your lifespan (single process, or `lock=cache`).

## Migrations

`migrations/versions/0001_initial.py` (branch label `auth`, revision `auth_0001`) creates the 13 tables
with Django's names (`auth_users auth_sessions auth_refresh_token_records auth_password_reset_codes
auth_login_attempts auth_otp_codes auth_otp_verify_attempts auth_password_setup_tokens auth_social_accounts
auth_totp_devices auth_recovery_codes auth_mfa_login_tokens auth_passkeys`) **only if missing**, so a
database created by the Django backend is adopted as-is (`alembic upgrade heads` is a no-op for existing
tables). Host `alembic.ini`: `version_locations = migrations backend/auth_service/migrations`; `env.py`:
`import auth_service.models`, `target_metadata = core.db.Base.metadata`. A test applies it on SQLite and
PostgreSQL and asserts `compare_metadata` reports no drift.

## Tests

```bash
cd auth/backend/fastapi
uv sync
uv run pytest -q                                   # SQLite
createdb sk_auth && CORE_TEST_DATABASE_URL=postgresql+asyncpg://postgres@127.0.0.1:55432/sk_auth uv run pytest -q
```

Every service / HTTP test runs on SQLite and again on PostgreSQL (the `env` fixture is parametrised;
postgres variants are skipped when `CORE_TEST_DATABASE_URL` is unset). WebAuthn: the real parsing /
challenge plumbing runs; only py_webauthn's crypto `verify_*` calls are stubbed (as in the Django tests).
`tests/conftest.py` aliases `core` and this directory as `auth_service` via `importlib` and never puts
this `fastapi/` directory on `sys.path` (`tests/test_harness.py` guards it).

## Not ported / differences from the Django version

Not ported (by design):
- **Django admin**, `AbstractAuthUser`/`AUTH_USER_MODEL` swapping (see "The user model"), the
  `groups` / `user_permissions` M2M tables, `last_login` updates on login (column kept, not written, as before).
- **`CsrfExemptSessionAuthentication`** and DRF `SessionAuthentication` - there are no Django sessions or
  CSRF-bound cookies in FastAPI; the BFF talks Bearer / body tokens only.
- **SimpleJWT `token_blacklist` tables** (`token_blacklist_outstandingtoken/blacklistedtoken`): the
  `RefreshTokenRecord` ledger (`consumed` / `revoked`) is the blacklist. Tokens already issued by Django
  keep working (same HS256 key and claims) provided `AUTH_JWT_SECRET` equals Django's `SECRET_KEY`. A refresh token with **no ledger row** is
  rejected (see "Behaves differently"); a Django-migration window exists behind `AUTH_LEGACY_REFRESH_ACCEPT`.
- **Celery** (see the jobs table). `GEOIP_PATH` is read with the `geoip2` package directly (not
  `django.contrib.gis`). `EventBus` string events -> typed dataclasses (`auth_service.events`).

Behaves differently (all stricter or neutral for the wire):
- **A refresh token without a ledger row is rejected** (Django/simplejwt rotated it anyway, consuming and
  recording nothing: an unlimited, unrevocable chain, also reachable once the cleanup job had deleted rows).
  Optional migration window `AUTH_LEGACY_REFRESH_ACCEPT=true` (default off): a validly-signed rowless token
  rotates exactly once - a `consumed` row for the presented JTI is written in the same transaction.
  The refresh JWT's `exp` is capped at the session's `absolute_expiry`, the ledger row's `expires_at` equals
  the JWT `exp`, so `cleanup-refresh-tokens` only ever deletes rows of already-dead JWTs.
- The JWT key never falls back to `CORE_SECRET_KEY` outside `CORE_DEBUG` (set `AUTH_JWT_SECRET`);
  `AUTH_JWT_ALGORITHM` is limited to HS256/384/512; non-numeric `exp`/`nbf`/`iat` is a 401, future
  `nbf`/`iat` (beyond 60 s skew) is rejected.
- `cli create-user` applies the password policy and validates `--role` against `AUTH_ROLES`.
- Revoking a session (`DELETE /sessions/{id}/`, `revoke_any`) now also revokes its refresh-token chain; in
  Django the refresh token kept rotating and minted working access tokens once the 15 min deny-marker lapsed.
- A refresh for a disabled / deleted user is rejected (401 `authentication_failed`).
- The access token minted at refresh carries the NEW refresh `jti` in `refresh_jti` (simplejwt put the old,
  already-consumed one).
- Client IP comes from core (`CORE_TRUSTED_PROXIES`), not a blind first `X-Forwarded-For` entry.
- Malformed WebAuthn payloads are 400/401 envelopes instead of unhandled library errors.
- `DELETE`/`PATCH` etc. keep Django's codes; validation failures are 400 `invalid` with DRF-shaped
  `details` (Pydantic validators replace serializers; `trim_whitespace=False` on passwords is kept).
- Pydantic's datetime serialisation ends in `Z`/`+00:00` per the value's tz like DRF's UTC output.
- PBKDF2 runs in a worker thread (`asyncio.to_thread`) so it does not block the event loop. Hashes are
  Django-compatible in both directions; they are not upgraded on login when the iteration count changes.
- Lockout / new-device counters use core's atomic `Cache.incr`; WS tickets and passkey challenges are
  claimed with the atomic `Cache.pop` (GETDEL): of two concurrent consumers exactly one wins (tested).

## Notes for callers of the facade

`AuthFacade.create_customer` / `UserService.create_customer` hash and store whatever they are given: a host
exposing **self-signup** must itself run the password policy (`auth_service.services.password_policy.
enforce_password_policy`, i.e. `core.password_validators.validate_password`) and E.164 validation
(`core.validators.validate_e164`) BEFORE calling it - exactly the PROPAGATION requirement that every
user-chosen password passes the policy.

## What core could gain

A `SqlRepository.update_where` bulk helper that bumps `updated_at` / `version`; a harness guard for two
sessions sharing one SQLite connection (this suite settles background handlers after every response).

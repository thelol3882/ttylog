<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.svg">
  <img src="docs/images/banner-light.svg" width="100%" alt="ttylog: social terminal BBS">
</picture>

# <img src="docs/images/logo.png" width="32" height="32" align="absmiddle" alt="ttylog logo"> ttylog

ttylog is a social terminal and console microblog (BBS). Every action happens through commands in a browser shell, every user gets a wildcard subdomain at `http://<nick>.<domain>`, and requesting any profile or feed with `curl` returns ANSI-colored text straight to your system terminal.

This project was built to test my `luxen` deployment tool in a realistic multi-service setup — containerized with zero hardcoded hosts, health/readiness probes, WebSocket proxying, and Cloudflare wildcard subdomain routing (`*.domain.dev`). It runs the full 5-container stack locally with one `docker compose up --build` command (`postgres`, `redis`, `backend`, `worker`, `frontend`).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/architecture-dark.svg">
  <img src="docs/images/architecture-light.svg" width="100%" alt="ttylog architecture: Browser TTY, curl, Next.js BFF, FastAPI backend, arq outbox worker, PostgreSQL and Redis">
</picture>

## What it can do

![ttylog interactive terminal with whois card, feed, EPOLLIN interrupt drawer and tmux status bar](docs/images/terminal-preview.svg)

- **Identity & Security in TTY:** interactive `register` / `login` with masked password prompts and history redaction, **TOTP 2FA** (`mfa status|enable|disable|codes`) that renders a scannable Unicode half-block QR code and 10 one-time recovery codes right inside the console, **WebAuthn Passkeys** (`passkey add|list|rm|login` and `login --passkey`), and remote session management (`sessions list|revoke <id>`).
- **Posts, Search & Threads:** publish posts with `#tags` and `@mentions` (`post "..."`), browse global or filtered timelines (`feed [--following] [--tag T] [--author U] [-n N]`, cursor pagination via `more`), full-text substring search (`grep <query>`), reply trees (`reply <id> "..."`, `thread <id>` or click any `#id`), author-only editing with optimistic locking (`edit <id> "..."`) and deletion (`rm <id>`), likes (`like` / `unlike`), trending `#tags` (`tags [--all]`), and live online presence (`who` / `finger`).
- **Real-Time Streaming:** attach to `live` over a multiplexed MessagePack WebSocket (`feed.live`), exiting cleanly on `Ctrl+C`.
- **Shell Ergonomics:** command chaining (`&&`), client-side pipe filtering (`| grep <term>`), 4 switchable themes (`theme obsidian|gruvbox|tokyo|phosphor` persisted in `localStorage`), per-command manuals (`man <cmd>`), `↑/↓` history, `Tab` completion, clickable `#tags`, `@mentions`, and `#post_ids`, layout-independent hotkeys (`Ctrl+E`, `Ctrl+L`, `Ctrl+C`), full `en`/`ru` localization (`lang en|ru` verified by `lexen`), plus optional winter ASCII snowfall (`snow [on|off]`, `❄`) and an ANSI holiday tree (`tree`).
- **Subdomains & `curl`:** the root domain opens the global shell, `<nick>.<domain>` boots focused on `@nick`'s profile card and posts, and any `User-Agent: curl/*` request returns ANSI SGR colored output directly to stdout.
- **Desktop-first shell:** phones receive a dedicated desktop-only notice with the ready-to-run `curl` command.

## Inside

Instead of a notification bell, ttylog models notifications like Linux `epoll` over a single multiplexed WebSocket (`/ws/?ticket=...`, binary MessagePack frames, Redis pub/sub fan-out) backed by a **transactional outbox** and standalone **`arq` worker**.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/epoll-flow-dark.svg">
  <img src="docs/images/epoll-flow-light.svg" width="100%" alt="epoll notification pipeline from committed write and transactional outbox to EPOLLIN status bar">
</picture>

When someone replies to your post, likes it, mentions `@you`, or follows you, the domain write and the `ttylog_outbox` row commit inside the same database transaction (`OutboxUnitOfWork`). The standalone `worker` container (`arq`) claims pending rows with `FOR UPDATE SKIP LOCKED`, retries transient failures with exponential backoff (dead-lettering after 5 attempts), and dispatches idempotent notifications through `notification_service` (`dedup_key`) and `ws_gateway` over Redis. Incoming interrupts never break the line you are typing: the bottom status bar highlights `EPOLLIN [N]`, `Ctrl+E` (or `events --watch`) toggles the non-blocking interrupt drawer, and `ack` marks everything read and resets the counter.

Authentication splits responsibilities across two layers: `auth_service` owns JWT access/refresh pairs, refresh rotation, DB-backed reuse detection, lockouts, TOTP encryption at rest (`Fernet`), WebAuthn challenges, and single-use WebSocket tickets; the Next.js BFF seals both refresh tokens and short-lived pending MFA tokens inside an encrypted `httpOnly` `iron-session` cookie so sensitive credentials never reach browser JavaScript. Write operations strictly enforce ownership (only the author can `edit`/`rm` a post; `notifications.{user_id}` WS topics verify `actor.id == user_id`) and per-scope rate limits.

Backend boundaries (`router -> service -> repository`, light CQRS `queries.py`, framework-free outbox/worker, cross-module imports strictly via `public.py`) are enforced by 13 `import-linter` contracts. Frontend layers (`app -> widgets -> features -> shared`) are enforced by ESLint, with OpenAPI types generated directly from the FastAPI schema and all 340+ translation keys verified by `lexen`.

## Repository

- `backend/ttylog/`: domain modules (`profiles`, `posts`, `follows`, `realtime`, `ansi`, `health`), transactional outbox (`core/outbox.py`), and standalone `arq` worker (`worker/main.py`)
- `backend/core/`, `auth_service/`, `ws_gateway/`, `notification_service/`: vendored FastAPI packages from `shared-kit`
- `backend/migrations/`: Alembic migrations (auto-applied on container start across `auth`, `notifications`, and `ttylog` branches)
- `web/src/app/`: thin Next.js App Router entry point, generated favicons/icons, and `iron-session` BFF routes (`/api/auth/*`, `/api/auth/mfa/*`, `/api/auth/passkeys/*`, `/api/locale`)
- `web/src/widgets/terminal-screen/`: desktop shell and desktop-only mobile notice
- `web/src/features/`: isolated domain features (`auth`, `feed`, `profile`, `notifications`, `terminal`)
- `web/src/shared/`: vendored `auth` & `ws` clients, RTK Query `baseApi`, generated OpenAPI types, ANSI parser, date helpers
- `docker-compose.yml`: single-command local stack (`postgres`, `redis`, `backend`, `worker`, `frontend`)

## Requirements

Docker with Docker Compose. For running checks outside containers: Python 3.12+ with `uv`, and Node 22+ with `pnpm`.

## Run it

```sh
cp .env.example .env
docker compose up --build
```

Open the terminal at `http://localhost:3000`, type `register` or `help`, and explore:

```sh
# Open a user subdomain in your browser
http://<nick>.localhost:3000

# Or read ANSI-colored output straight in your terminal
curl http://localhost:3000
curl -H "Host: <nick>.localhost:3000" http://localhost:3000
curl http://localhost:8000/u/<nick>
```

Health and readiness probes for reverse proxies / `luxen`:

```sh
curl http://localhost:8000/health   # liveness
curl http://localhost:8000/ready    # checks PostgreSQL + Redis
```

## Checks

```sh
# Backend: unit + API + outbox + TOTP + MessagePack WS tests, ruff, and 13 import-linter contracts
cd backend && uv run pytest && uv run ruff check ttylog tests && uv run lint-imports

# Frontend: vitest, ESLint layer rules, TypeScript, lexen i18n sync, and OpenAPI codegen
cd web && pnpm test && pnpm lint && pnpm typecheck && pnpm i18n:check
cd web && pnpm api:types
```

## Limitations

- On bare `localhost`, browsers forbid `Domain=.localhost` cookies (RFC 6265), so `localhost:3000` and `<nick>.localhost:3000` hold separate sessions locally. In production (`BASE_DOMAIN=domain.dev`, `COOKIE_DOMAIN=.domain.dev`), one `httpOnly` cookie is shared across the root domain and all `*.domain.dev` subdomains.
- WebAuthn passkeys are scoped to `WEBAUTHN_RP_ID` / `WEBAUTHN_ORIGINS` (defaults to `localhost` / `http://localhost:3000` locally; set to your production domain and `https://...` origins on deploy).
- Only in-app + WebSocket (`epoll`) notifications are enabled by default (`NOTIFICATIONS_CHANNELS=""`); email and Web Push channels from `notification_service` remain opt-in via environment variables.

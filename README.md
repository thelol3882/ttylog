<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.svg">
  <img src="docs/images/banner-light.svg" width="100%" alt="ttylog: social terminal BBS">
</picture>

# ttylog

ttylog is a social terminal and console microblog (BBS). Every action happens through commands in a browser shell, every user gets a wildcard subdomain at `http://<nick>.<domain>`, and requesting any profile or feed with `curl` returns ANSI-colored text straight to your system terminal.

It runs the full stack locally with one `docker compose up --build` command and is structured to deploy behind a reverse proxy or Cloudflare wildcard routing (`*.domain.dev`) with zero hardcoded hosts.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/architecture-dark.svg">
  <img src="docs/images/architecture-light.svg" width="100%" alt="ttylog architecture: Browser TTY, curl, Next.js BFF, FastAPI backend, PostgreSQL and Redis">
</picture>

## What it can do

![ttylog interactive terminal with whois card, feed, EPOLLIN interrupt drawer and tmux status bar](docs/images/terminal-preview.svg)

- Register and log in interactively inside the console (`register` / `login` with masked TTY password prompts and automatic password redaction in command history), or pass arguments in one line.
- Broadcast posts with `#tags` and `@mentions`, browse the global or filtered timeline (`feed --tag rust --limit 20`), reply to posts (`reply 42 "..."`), follow/unfollow handles, inspect profiles (`whois <nick>`), and update your bio.
- Stream incoming posts in real time with `live` over a multiplexed MessagePack WebSocket (`feed.live`), exiting cleanly on `Ctrl+C`.
- Navigate by `Host` subdomain: the root domain opens the global shell, while `<nick>.<domain>` boots focused on `@nick`'s profile card and recent transmissions.
- Read from a system terminal without a browser: any request with `User-Agent: curl/*` returns ANSI SGR colored output directly to stdout.
- Switch interface language live (`lang en` / `lang ru`), use `↑/↓` history, `Tab` completion for commands/flags/nicks, clickable `#tags` and `@mentions`, and layout-independent hotkeys (`Ctrl+E`, `Ctrl+L`, `Ctrl+C` work on non-Latin keyboard layouts).
- Desktop-first shell: phones receive a dedicated desktop-only notice with the ready-to-run `curl` command.

## Inside

Instead of a notification bell, ttylog models notifications like Linux `epoll` over a single multiplexed WebSocket (`/ws/?ticket=...`, binary MessagePack frames, Redis pub/sub fan-out).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/epoll-flow-dark.svg">
  <img src="docs/images/epoll-flow-light.svg" width="100%" alt="epoll notification pipeline from committed write to EPOLLIN status bar">
</picture>

When someone replies to your post, mentions `@you`, or follows you, the write commits first and emits a frozen domain event (`PostCreated`, `UserFollowed`). A post-commit handler dispatches the notification through `notification_service`, which writes the inbox row and pushes `notification.created` through `ws_gateway` over Redis. Incoming interrupts never break the line you are typing: the bottom status bar highlights `EPOLLIN [N]`, `Ctrl+E` (or `events --watch`) toggles the non-blocking interrupt drawer, and `ack` marks everything read and resets the counter.

Authentication splits responsibilities across two layers: `auth_service` owns JWT access/refresh pairs, refresh rotation, DB-backed reuse detection, lockouts, and single-use WebSocket tickets; the Next.js BFF seals the refresh token inside an encrypted `httpOnly` `iron-session` cookie so refresh credentials never reach browser JavaScript.

Backend boundaries (`router -> service -> repository`, light CQRS `queries.py`, cross-module imports strictly via `public.py`) are enforced by 12 `import-linter` contracts. Frontend layers (`app -> widgets -> features -> shared`) are enforced by ESLint, with OpenAPI types generated directly from the FastAPI schema and translation keys verified by `lexen`.

## Repository

- `backend/ttylog/`: domain modules (`profiles`, `posts`, `follows`, `realtime`, `ansi`, `health`) following strict layered boundaries
- `backend/core/`, `auth_service/`, `ws_gateway/`, `notification_service/`: vendored FastAPI packages from `shared-kit`
- `backend/migrations/`: Alembic migrations (auto-applied on container start across `auth`, `notifications`, and `ttylog` branches)
- `web/src/app/`: thin Next.js App Router entry point and iron-session BFF routes (`/api/auth/*`, `/api/locale`)
- `web/src/widgets/terminal-screen/`: desktop shell and desktop-only mobile notice
- `web/src/features/`: isolated domain features (`auth`, `feed`, `profile`, `notifications`, `terminal`)
- `web/src/shared/`: vendored `auth` & `ws` clients, RTK Query `baseApi`, generated OpenAPI types, ANSI parser, date helpers
- `docker-compose.yml`: single-command local stack (`postgres`, `redis`, `backend`, `frontend`)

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
# Backend: unit + API + MessagePack WS tests, ruff, and 12 import-linter contracts
cd backend && uv run pytest && uv run ruff check ttylog tests && uv run lint-imports

# Frontend: vitest, ESLint layer rules, TypeScript, lexen i18n sync, and OpenAPI codegen
cd web && pnpm test && pnpm lint && pnpm typecheck && pnpm i18n:check
cd web && pnpm api:types
```

## Limitations

- On bare `localhost`, browsers forbid `Domain=.localhost` cookies (RFC 6265), so `localhost:3000` and `<nick>.localhost:3000` hold separate sessions locally. In production (`BASE_DOMAIN=domain.dev`, `COOKIE_DOMAIN=.domain.dev`), one `httpOnly` cookie is shared across the root domain and all `*.domain.dev` subdomains.
- Post-commit events drain in-process via `core`'s `EventBus` rather than a durable transactional outbox worker, which keeps the local stack at 4 containers for the MVP.
- Only in-app + WebSocket (`epoll`) notifications are enabled by default (`NOTIFICATIONS_CHANNELS=""`); email and Web Push channels from `notification_service` remain opt-in via environment variables.

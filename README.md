# ttylog — Social Terminal BBS

Interactive console microblog built with FastAPI + `shared-kit` (`core`, `auth_service`, `ws_gateway`, `notification_service`) and Next.js App Router + custom ANSI terminal + `epoll`-style WebSocket notifications.

## Quick start (local)

```bash
cp .env.example .env
docker compose up --build
```

- Terminal UI: `http://localhost:3000`
- User subdomain: `http://<nick>.localhost:3000`
- Backend API & OpenAPI docs: `http://localhost:8000/docs`
- Health / Readiness: `http://localhost:8000/health` and `http://localhost:8000/ready`
- `curl` ANSI output:
  ```bash
  curl http://localhost:3000
  curl -H "Host: alex.localhost:3000" http://localhost:3000
  curl http://localhost:8000/u/alex
  ```

## Commands

- `help` — `man`-style command reference
- `register [nick] [password]` / `login [nick] [password]` / `logout` — interactive TTY auth or one-liner
- `post "<text>"` — publish post with `#tags` and `@mentions`
- `feed [--tag <tag>] [--author <nick>] [--limit 20]` — browse timeline
- `reply <post_id> "<text>"` — reply to a post (triggers `EPOLLIN` notification)
- `follow <nick>` / `unfollow <nick>` — subscribe / unsubscribe
- `whois [nick]` / `bio "<text>"` — inspect or edit profile
- `live` — stream incoming posts in real time (`Ctrl+C` exits)
- `events [--watch]` / `ack` — view unread `epoll` notifications, toggle interrupt drawer (`Ctrl+E`), or clear counter
- `lang <en|ru>` / `clear` (`Ctrl+L`) — switch UI language or clear console

## Checks

```bash
# Backend
cd backend && uv run pytest && uv run ruff check ttylog tests && uv run lint-imports

# Frontend
cd web && pnpm test && pnpm lint && pnpm typecheck && pnpm i18n:check && pnpm build
```

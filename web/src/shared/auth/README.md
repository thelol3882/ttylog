# `@/shared/auth` — iron-session BFF auth for Next.js + Django/DRF

A drop-in Backend-for-Frontend auth layer for Next.js App Router apps talking
to a Django/DRF JWT backend (SimpleJWT-style `access` / `refresh`). The Django
IdP owns all tokens; the Next.js app is a BFF that seals them in an encrypted
cookie. Copied into a project with `degit`, then adapted and owned there —
`auth.config.ts` is the one file every project edits on day one, but nothing
here is off-limits once it's in your repo.

The refresh token is sealed inside an httpOnly, Secure, SameSite=Lax
[`iron-session`](https://github.com/vvo/iron-session) cookie and **never**
appears in any response body. The short-lived access token is the only thing
returned to the client (held in memory / your store for `Authorization: Bearer`
calls).

## Install (copy into a project)

```bash
# Public (no auth):
pnpm dlx degit thelol3882/shared-kit/auth/web src/shared/auth

# Private repo (uses your SSH keys):
pnpm dlx degit git@github.com:thelol3882/shared-kit/auth/web src/shared/auth
```

Requirements: Next.js App Router (15 or 16), React 18+, `iron-session` v8+.

```bash
pnpm add iron-session
```

Set the cookie-encryption secret (≥ 32 chars) in your environment:

```bash
# .env
IRON_SESSION_PASSWORD=use-a-long-random-string-at-least-32-chars
INTERNAL_API_URL=http://django:8000      # server→server origin (optional)
NEXT_PUBLIC_API_URL=https://api.example.com
```

In development a 32-char fallback password is used if the env var is missing;
in production its absence throws.

`package.json`/`tsconfig.json`/`vitest.config.ts`/`refreshCoordinator.test.ts`
in this directory exist only to typecheck and test the package *in
shared-kit itself* — they are not meant to be vendored or installed as part
of a consuming project (there is no build step or publish step here; `degit`
brings the `.ts`/`.tsx` sources across and you use your own project's
TypeScript/test setup against them).

## What to edit

Just **`auth.config.ts`**, then **copy** the route templates and middleware:

1. Edit `src/shared/auth/auth.config.ts` (see contract below).
2. Copy the BFF route handlers out of `routes/` into `src/app/api/auth/`:
   ```
   routes/login.ts                             → src/app/api/auth/login/route.ts
   routes/logout.ts                             → src/app/api/auth/logout/route.ts
   routes/refresh.ts                            → src/app/api/auth/refresh/route.ts
   routes/session.ts                            → src/app/api/auth/session/route.ts
   routes/establish.ts                          → src/app/api/auth/establish/route.ts   (optional)
   routes/social/[provider].ts                  → src/app/api/auth/social/[provider]/route.ts (optional)

   # Two-step login (TOTP) — optional, only if the backend has TOTP enabled
   routes/mfa/verify.ts                         → src/app/api/auth/mfa/verify/route.ts
   routes/mfa/totp/status.ts                    → src/app/api/auth/mfa/totp/status/route.ts
   routes/mfa/totp/enroll.ts                    → src/app/api/auth/mfa/totp/enroll/route.ts
   routes/mfa/totp/confirm.ts                   → src/app/api/auth/mfa/totp/confirm/route.ts
   routes/mfa/totp/disable.ts                   → src/app/api/auth/mfa/totp/disable/route.ts
   routes/mfa/recovery-codes/regenerate.ts      → src/app/api/auth/mfa/recovery-codes/regenerate/route.ts

   # Passkeys (WebAuthn) — optional, only if the backend has passkeys enabled
   routes/passkeys/registration/options.ts      → src/app/api/auth/passkeys/registration/options/route.ts
   routes/passkeys/registration/verify.ts       → src/app/api/auth/passkeys/registration/verify/route.ts
   routes/passkeys/authentication/options.ts    → src/app/api/auth/passkeys/authentication/options/route.ts
   routes/passkeys/authentication/verify.ts     → src/app/api/auth/passkeys/authentication/verify/route.ts
   ```
   They import from `@/shared/auth/*` (the degit target). Adjust the alias if
   your project doesn't map `@` → `src` or you vendored elsewhere. The MFA
   verify route is a prerequisite for the passkey verify route the moment the
   backend has ANY TOTP-enabled user — a passkey login can surface the same
   MFA challenge a password login can (see "Two-step login" below) — so copy
   it alongside passkeys even if you think of TOTP and passkeys as unrelated
   features.
3. Copy `proxy.example.ts` → `src/proxy.ts` (Next 16) or `src/middleware.ts`
   (Next 15, rename the export `proxy` → `middleware`). Edit its `matcher`.
4. (Optional) Wire your store + RTK Query using `integration.example.ts`.
   If you do, section 3 of that file — resetting the RTK Query cache when the
   signed-in identity changes — is **not** optional. Without it one user is
   shown another user's data; see "Cache reset on identity change" below.

That's the minimum to get running. There's no update mechanism pulling
changes back into your copy afterward — this directory is now ordinary
project code. See "What must not break when you adapt this" below for the
behaviors worth keeping even as you reshape everything else.

## The config contract (`auth.config.ts`)

```ts
interface AuthConfig {
    apiBaseUrl: string;          // browser-reachable API origin (NEXT_PUBLIC_*)
    internalApiBaseUrl: string;  // server→server origin used by all BFF routes
    cookieName: string;          // project-unique iron-session cookie name
    sessionTtlSec: number;       // cookie TTL = refresh-token lifetime
    refreshWindowMs: number;     // refresh proactively within this window of expiry
    transientBackoffMs: number;  // backoff hint after a transient refresh failure
    paths: {
        login: string;   // POST {email,password} -> {access,refresh,expires_in,user} OR {mfa_required:true,mfa_token}
        refresh: string; // POST {refresh}         -> {access,refresh?,expires_in?}
        logout: string;  // POST {refresh}          (best-effort blacklist)
        social: string;  // BASE path; provider appended: `${social}/${provider}/`
        me: string;      // authoritative identity endpoint for server layouts

        // Two-step login (TOTP) — see "Two-step login" below.
        loginMfaVerify: string;             // POST {mfa_token,code} -> TokenPair
        mfaTotpStatus: string;              // GET  (authed)         -> {enabled}
        mfaTotpEnroll: string;              // POST (authed)         -> {secret,otpauth_uri}
        mfaTotpConfirm: string;             // POST (authed) {code}  -> {recovery_codes}
        mfaTotpDisable: string;             // POST (authed) {password?,code?} -> {enabled:false}
        mfaRecoveryCodesRegenerate: string; // POST (authed)         -> {recovery_codes}

        // Passkeys (WebAuthn) — see "Passkey ceremonies" below.
        passkeyRegistrationOptions: string;    // POST (authed)   -> PublicKeyCredentialCreationOptionsJSON
        passkeyRegistrationVerify: string;     // POST (authed) {credential,name?} -> passkey
        passkeyAuthenticationOptions: string;  // POST (unauthed) -> PublicKeyCredentialRequestOptionsJSON
        passkeyAuthenticationVerify: string;   // POST (unauthed) {credential} -> TokenPair OR {mfa_required:true,mfa_token}
    };
    mapLoginUser: (raw: Record<string, unknown>) => SessionUser;
}
```

Plus the **`SessionUser`** type (also defined in `auth.config.ts`) — reshape it
to your backend. `mapLoginUser` receives the DRF user payload (`data.user`) and
returns your `SessionUser`. This is the one spot projects genuinely diverge:

| Project | `SessionUser` shape |
|---|---|
| igadin | `{ id, email, roles: string[], full_name?, must_change_password? }` |
| roles-by-flag | `{ id, email, isAdmin: boolean }` |
| split-name | `{ id, email, role: string, first_name, last_name }` |
| multi-tenant | `{ id, email, tenant_id: string, roles: string[] }` |

Paths also differ: **igadin uses `/v1/auth/...`; unversioned backends use
`/auth/...`**. Set them in `paths`.

## BFF routes

| Route | Method | Purpose |
|---|---|---|
| `/api/auth/login` | POST | Exchange email+password for tokens; seal the session. Or, if the account has TOTP enabled, seal a pending MFA challenge and return `{mfaRequired: true}`. |
| `/api/auth/logout` | POST | Best-effort blacklist the refresh token; destroy the cookie. |
| `/api/auth/refresh` | POST | Rotate the access token (server single-flight). `ok` / `fatal` (401) / `transient`. |
| `/api/auth/session` | GET | Current user + access token; proactively refreshes within the window. |
| `/api/auth/establish` | POST | Seal client-held tokens (e.g. accept-invite). Optional. |
| `/api/auth/social/[provider]` | POST | Forward a social credential to DRF; seal the session. Optional. |
| `/api/auth/mfa/verify` | POST | Step 2 of a TOTP-gated login: `{code}` + the server-held pending `mfa_token` → seal the real session. See "Two-step login" below. |
| `/api/auth/mfa/totp/status` | GET | Whether the signed-in user currently has TOTP enabled. |
| `/api/auth/mfa/totp/enroll` | POST | Start TOTP enrolment — a fresh secret + `otpauth://` URI. |
| `/api/auth/mfa/totp/confirm` | POST | `{code}` → enable TOTP; returns 10 recovery codes **exactly once**. |
| `/api/auth/mfa/totp/disable` | POST | `{password?, code?}` → disable TOTP. |
| `/api/auth/mfa/recovery-codes/regenerate` | POST | Invalidate the current recovery codes, mint a fresh 10 (also one-time). |
| `/api/auth/passkeys/registration/options` | POST | Authenticated — `PublicKeyCredentialCreationOptionsJSON` for adding a passkey. |
| `/api/auth/passkeys/registration/verify` | POST | Authenticated — `{credential, name?}` → the created passkey. |
| `/api/auth/passkeys/authentication/options` | POST | Unauthenticated — usernameless `PublicKeyCredentialRequestOptionsJSON`. |
| `/api/auth/passkeys/authentication/verify` | POST | Unauthenticated — `{credential}` → seal the session, or (mirrors `/login`) seal a pending MFA challenge and return `{mfaRequired: true}`. |

All mutating routes call `assertSameOrigin(req)` and set
`export const runtime = 'nodejs'`. The `/refresh` outcome contract:

- **ok** — new access token; refresh token may have rotated → cookie re-saved.
- **fatal** — 4xx from DRF (blacklisted/expired) → session destroyed, 401.
- **transient** — 5xx/network/timeout → cookie untouched, client keeps session.

## Two-step login (TOTP/MFA)

`POST /login` (and, symmetrically, `POST /passkeys/authentication/verify`)
can come back one of two ways:

```ts
{access, refresh, expires_in, user}      // logged in — same as always
{mfa_required: true, mfa_token}          // this account has TOTP enabled
```

**`mfa_token` is a credential, not a marker.** It's short-lived, single-use,
and bound to the one user it was issued for (see the backend's
`MFATokenService`) — its holder can attempt the second login factor for
that account. This package makes the same call it makes for the refresh
token: **the browser never sees it.** `resolveLoginLikeResponse`
(`loginResponse.ts`) seals it into the SAME iron-session cookie the real
session will later occupy (`session.ts`'s `sealPendingMfa`, into a field
`sealSession` never touches until it overwrites/clears it), and the
response the browser gets is only `{mfaRequired: true}`. The client's job
is to show a "enter your code" screen and `POST` `{code}` to
`/api/auth/mfa/verify` — never `mfa_token` itself, because the client never
has it.

Why not just return `mfa_token` to the client and have it echo it back?
Nothing forces that choice technically — the backend accepts `mfa_token`
from wherever it's sent — but doing that hands a bearer credential to
client JS that doesn't need to hold one, which is exactly the class of
mistake this package's whole design (BFF, sealed cookie, access-token-only
to the browser) exists to avoid. A wrong code does **not** burn the
`mfa_token` backend-side, so `routes/mfa/verify.ts` deliberately leaves the
pending session field in place on a 4xx from the backend — the user can
retry, bounded by the backend's own per-token/per-user lockout — and only
clears it (via `sealSession`) once a real `TokenPair` comes back.

`code` accepts either a 6-digit TOTP code or a recovery code under the same
field — there is no separate BFF route for recovery-code redemption.

### TOTP enrolment & management

Five more authenticated routes, all requiring the caller's access token
(read from the sealed session, forwarded as `Authorization: Bearer` via
`authedFetch.ts`'s `authedRequest` — never taken from the request body):
`mfa/totp/status` (GET), `mfa/totp/enroll` (POST, starts enrolment),
`mfa/totp/confirm` (POST, enables TOTP), `mfa/totp/disable` (POST),
`mfa/recovery-codes/regenerate` (POST).

Two responses among these need special handling by whoever wires the UI —
**this package does not build that UI**, it only proxies the response, so
read this before you do:

- **`mfa/totp/enroll`'s response contains the `otpauth://` URI, and that URI
  contains the shared TOTP secret in full.** It reaches the browser because
  the user must scan/read it to set up their authenticator app — there's no
  other way. This layer (`routes/mfa/totp/enroll.ts`) never logs, caches,
  or persists it, and neither should your UI: treat it like a plaintext
  password, not like ordinary API response data.
- **`mfa/totp/confirm`'s and `mfa/recovery-codes/regenerate`'s responses
  carry 10 recovery codes that are retrievable EXACTLY ONCE.** There is no
  "view my recovery codes again" endpoint — the backend stores them hashed,
  same as a password. A UI that shows these in a toast, a snackbar, or
  anything that auto-dismisses has silently created an account that is one
  lost authenticator away from permanent lockout. Show them in a persistent
  view with copy/download, gated behind an explicit "I have saved these"
  confirmation before the user can leave the screen.

## Passkey ceremonies

Four routes, mirroring the backend's registration/authentication split:
registration (`passkeys/registration/options` + `.../verify`) is
authenticated — it adds a passkey to the signed-in user; authentication
(`passkeys/authentication/options` + `.../verify`) is unauthenticated —
that's the whole point, it's how you log in without a password.
`passkeys/authentication/verify`'s response can be a session OR an MFA
challenge, exactly like `/login` (see "Two-step login" above) — the
backend requires a second factor if the passkey didn't assert user
verification AND the account also has TOTP enabled.

**The actual `navigator.credentials.create()` / `navigator.credentials.get()`
calls do NOT live in this package** — they need real browser APIs the BFF
routes (Node, server-side) can't call, and where they run is genuinely a
frontend decision (which screen, what UX around a failed/cancelled
ceremony). `webauthn.ts` documents, with a full example, exactly what to
call and with what JSON encoding — read it before wiring the browser side;
getting the WebAuthn JSON encoding wrong (raw `ArrayBuffer`s instead of the
base64url strings `.toJSON()` produces) is the single most common way these
integrations fail, and it fails silently (`JSON.stringify` turns an
unhandled `ArrayBuffer` into `"{}"`, not an error).

## Core API (importable via the barrel)

```ts
import {
    getSession, sealSession, sealPendingMfa, clearPendingMfa, sessionOptions, // session.ts
    getServerSession, getCurrentUser,          // dal.ts (React cache())
    performRefresh, REFRESH_WINDOW_MS,         // refresh.ts (server single-flight)
    assertSameOrigin,                          // csrf.ts
    resolveLoginLikeResponse,                  // loginResponse.ts (login vs MFA challenge)
    isMfaChallenge, isTokenPair,                // mfaChallenge.ts (pure, unit-tested)
    authedRequest,                              // authedFetch.ts (authenticated proxy helper)
    AuthProvider, useUser,                      // AuthProvider.tsx (client)
    RefreshCoordinator,                        // refreshCoordinator.ts (client, cross-tab)
    computeRefreshTiming, hasWebLocksSupport, hasBroadcastChannelSupport,
    authConfig,
} from '@/shared/auth';
import type {
    SessionUser, SessionData,
    AccessTokenState, RefreshCoordinatorOptions, RefreshTiming,
    MfaChallengeBody, TokenPairBody,             // mfaChallenge.ts
    AuthedRequestOutcome,                        // authedFetch.ts
    PublicKeyCredentialCreationJSON, PublicKeyCredentialRequestJSON, // webauthn.ts (type-only)
} from '@/shared/auth';
```

Seed the client in your root layout to avoid an auth flash:

```tsx
// app/layout.tsx
import {getCurrentUser} from '@/shared/auth/dal';
import {AuthProvider} from '@/shared/auth/AuthProvider';

export default async function RootLayout({children}) {
    const user = await getCurrentUser();
    return (
        <html><body>
            <AuthProvider initialUser={user}>{children}</AuthProvider>
        </body></html>
    );
}
```

## Cache reset on identity change

**Required whenever you use RTK Query with this package.** Omitting it is a
cross-user data leak, not a polish item.

Account-scoped endpoints (`/me`, MFA status, passkeys, connected accounts)
take no arguments — the server identifies the user from the bearer token.
RTK Query keys its cache by endpoint + argument, so *every user of the app
shares one cache key per endpoint*. Sign out, sign in as someone else
without a full page load, and the previous user's responses are still in the
store; they render until a refetch happens to land, and stay indefinitely if
one never does.

Found by hand, not by reasoning: an admin with a linked Google account
signed out, a customer signed in, and the customer's security screen listed
the admin's Google address until the page was reloaded.

`integration.example.ts` section 3 has the middleware to copy. Two things
about its shape are load-bearing:

- **It listens for the action instead of being called at logout.** A host app
  ends up dispatching `logout()` from a logout button, from `AuthSync`
  (twice — session gone, session invalid), and from `baseApi`'s
  refresh-failure branch. More appear over time. A missed call site fails
  *silently* — the app keeps working and shows the wrong person's data — so
  "remember to also reset the cache" is not a rule that survives contact with
  a growing codebase.
- **`setSession` is a trigger too, guarded on the user id changing.** Signing
  in as a different user without a clean logout (a session handoff, a stale
  tab adopting another account) never dispatches `logout`. The id comparison
  is what makes firing on every `setSession` safe: an ordinary token refresh
  re-dispatches the same user and must NOT clear the cache, or every refresh
  triggers an app-wide refetch storm.

Note that a `forceLogout()` that hard-navigates (as
`integration.example.ts`'s does) is unaffected — the page load rebuilds the
store. It is precisely the in-app transitions that leak, which is why this
cannot be fixed by "just reload on logout".

## Cross-tab refresh coordination (`refreshCoordinator.ts`)

Client-side, framework-agnostic (no React, no store) — the module-level
`refreshPromise` coalescing that used to live directly in
`integration.example.ts` is now cross-tab, propagating, and proactive.
`RefreshCoordinator` is a class you instantiate once per app, wired with
plain callbacks:

```ts
export interface AccessTokenState {
    accessToken: string;
    accessTokenExpires: number; // epoch ms
}

export type RefreshOutcome =
    | {kind: 'ok'; token: AccessTokenState}
    | {kind: 'fatal'}
    | {kind: 'transient'};

export type RefreshTiming =
    | {action: 'immediate'; reason: 'expired' | 'within-skew'}
    | {action: 'schedule'; delayMs: number};

export function computeRefreshTiming(expiresAt: number, skewMs: number, now?: number): RefreshTiming;
export function hasWebLocksSupport(): boolean;
export function hasBroadcastChannelSupport(): boolean;

export class RefreshCoordinator {
    constructor(options: {
        namespace: string;             // derive from authConfig.cookieName
        skewMs: number;                // e.g. authConfig.refreshWindowMs
        transientBackoffMs: number;    // e.g. authConfig.transientBackoffMs
        doRefresh: () => Promise<RefreshOutcome>;
        onToken: (token: AccessTokenState) => void;
        onLogout: () => void;
        maxConsecutiveProactiveImmediate?: number; // default 3; see "Runaway proactive refresh" below
        now?: () => number;            // clock override, tests only
    });
    requestRefresh(): Promise<RefreshOutcome>; // call from a 401 handler
    notifyToken(token: AccessTokenState): void; // e.g. after AuthSync's /session poll
    notifyLogout(): void;                       // call after a local logout completes
    recheck(): void;                            // re-evaluate now(); wired internally to focus/online already
    destroy(): void;
}
```

What it does, beyond the old per-tab `refreshPromise`:

1. **Cross-tab single-flight.** `requestRefresh()` wraps the actual work in
   `navigator.locks.request('shared-auth:<namespace>:refresh', ...)` so only
   one tab of this project, on this origin, ever calls `doRefresh` at a time.
   A tab that was queued behind the lock, and that in the meantime received a
   fresher token via the broadcast below, skips its own network call and
   reuses that token.
2. **Cross-tab propagation.** A successful refresh (`onToken`) or a fatal one
   / an explicit `notifyLogout()` is published on
   `BroadcastChannel('shared-auth:<namespace>:sync')`. Every sibling tab's
   `onToken`/`onLogout` fires immediately — this is the "logged out
   everywhere at once" behaviour. Each message carries a per-instance
   `sourceId`; a tab drops a message whose `sourceId` is its own and never
   re-publishes a message it received, so there's no rebroadcast loop.
3. **Proactive timer.** `notifyToken`/a fresh broadcast arms a `setTimeout`
   at `expiresAt - skewMs` (`computeRefreshTiming`). `recheck()` — wired
   internally to `document.visibilitychange` and `window.online`, you don't
   need to call it yourself — recomputes against `Date.now()` instead of
   trusting the timer fired on schedule, which is what actually matters: a
   throttled background tab's timer can fire late, and a resumed laptop can
   wake up with the timer having not fired at all. `computeRefreshTiming`
   reports `expired` vs `within-skew` as distinct reasons for exactly that
   case. A `transient` outcome arms a backoff before the timer will retry on
   its own; `online` bypasses that backoff.

### Runaway proactive refresh (client clock skew / misconfigured skew)

`applyToken()` reschedules the proactive timer at the end of every
successful refresh, proactive or reactive. If the FRESH token still computes
as `immediate` — either the client's clock is skewed ahead of the server's
(every token looks already-expired) or `skewMs` is configured larger than
the token's actual lifetime (every token looks within-skew instantly) — that
reschedule would otherwise refresh again immediately, forever. This is a
real bug we found and fixed, not a hypothetical: with `navigator.locks`
available, a lock request made from inside its own held callback queues
rather than coalesces, so each "immediate again" cycle starts a genuinely
new network call — unbounded. (It self-masked under the no-Web-Locks
fallback, where the re-entrant call happens to land on the still-in-flight
promise from the refresh that triggered it — which is exactly why this
needed a real, queueing Web Locks stub to catch; see `refreshCoordinator.test.ts`.)

The fix is deliberately scoped to the PROACTIVE path only — `requestRefresh()`
itself (a real 401) is never throttled or capped by any of this:

- A **250 ms floor** between one proactive immediate retry and the next, so
  it can never fire back-to-back.
- A **cap of 3 consecutive** such "immediately-due-again" cycles
  (`maxConsecutiveProactiveImmediate`, configurable), after which the
  coordinator gives up on proactive scheduling for the current token lineage
  and falls back to purely reactive, 401-driven refresh. A `schedule`
  outcome — genuine future runway — resets the counter, so a corrected clock
  or a redeployed `skewMs` self-heals without a page reload.

Deliberately NOT the fix: comparing expiry as a duration relative to when
the token was received instead of an absolute epoch (immune to clock skew
in principle) doesn't actually help here — a `skewMs` that exceeds the
token's real lifetime looks identical either way (immediately due, every
single time), so the fix has to be "stop retrying automatically", not
"compare differently". And silently retrying forever (even throttled) is
wrong, but so is logging the user out over a math problem — the access
token may well still be valid against the server's actual clock. Falling
back to reactive-only leaves the session alive and API calls still work;
it just stops pre-emptively guessing when to refresh.

### Capability-degradation matrix

Both cross-tab APIs are optional browser features — the coordinator detects
each independently and degrades a rung at a time, never throwing:

| `navigator.locks` | `BroadcastChannel` | Behaviour |
|---|---|---|
| ✅ | ✅ | Full cross-tab: one refresh per origin+project at a time; token/logout propagate to every tab instantly. |
| ❌ | ✅ | No cross-tab single-flight (each tab may still issue its own refresh — safe, the server's idempotency cache absorbs it), but token/logout still propagate: a sibling tab's *next* recheck (or its own 401) picks up the change quickly, and an explicit logout still clears every tab immediately. |
| ✅ | ❌ | Each tab still only refreshes once at a time internally (per-tab promise coalescing — same guarantee `refreshPromise` used to give), and would join a cross-tab lock if one existed, but with no channel to publish on there are no siblings to hand the result to — effectively per-tab again. |
| ❌ | ❌ | Falls all the way back to today's behaviour: per-tab promise coalescing only, no propagation. Every tab manages its own session independently, same as before this change. |

`hasWebLocksSupport()`/`hasBroadcastChannelSupport()` are exported
separately if you want to log/telemetry which rung a session is running on.

## Wiring `baseApi` + `AuthSync` (store glue)

`integration.example.ts` ships the client pieces that touch your state
library (kept out of the core so it stays dependency-light):

- **A module-level `refreshCoordinator`** (`RefreshCoordinator` instance) —
  the one place the store-agnostic coordinator above gets bridged to Redux:
  `doRefresh` calls the BFF `/api/auth/refresh`, `onToken` dispatches
  `updateSessionAuth`, `onLogout` dispatches `logout()` and redirects to
  `/login`. Needs a `store` singleton export (not just `api.dispatch`) since
  these callbacks can fire outside any RTK Query request — a proactive timer
  tick, a sibling tab's broadcast.
- **`baseQueryWithReauth`** → `src/shared/api/baseApi.ts`. On a 401 it calls
  `refreshCoordinator.requestRefresh()` and replays the request once the
  outcome is `ok`.
- **`AuthSync`** → a `'use client'` component near the root. Polls
  `GET /api/auth/session` on mount + window focus, dispatches
  `setSession`/`logout`, and calls `refreshCoordinator.notifyToken(...)` /
  `.notifyLogout()` so the timer + sibling tabs stay in sync with what the
  poll found.

Both reference an `authSlice` (`logout`, `setSession`, `updateSessionAuth`)
and a `store` singleton — rename/export to match your project.

## Security model

- **Refresh token never leaves the server.** Sealed in the iron-session cookie;
  no response body ever contains it. Only the short access token is returned.
- **`mfa_token` never leaves the server either.** Same treatment as the
  refresh token, for the same reason: it's a bearer credential (short-lived,
  single-use, bound to one user) that would let anyone holding it attempt a
  login's second factor. `sealPendingMfa` seals it into the same cookie;
  `/login` and `/passkeys/authentication/verify` return only
  `{mfaRequired: true}`. See "Two-step login" above.
- **Cookie:** httpOnly + Secure (prod) + SameSite=Lax + path `/`, encrypted by
  `IRON_SESSION_PASSWORD`.
- **TOTP secrets and recovery codes are the two exceptions that DO reach the
  browser** — and are called out loudly where they do (`mfa/totp/enroll.ts`,
  `mfa/totp/confirm.ts`) — because the user must see them once to complete
  enrolment. This layer never logs, caches, or persists either; see
  "TOTP enrolment & management" above for what the UI must not do either.
- **CSRF:** `assertSameOrigin` rejects cross-origin POSTs on every mutating
  route (defence-in-depth atop SameSite=Lax).
- **Single-flight refresh** on both sides: the server `performRefresh` Map keyed
  by refresh token, and the client `RefreshCoordinator` — per-tab promise
  coalescing always, cross-tab via `navigator.locks` where available.
  Concurrent callers (same tab, or every tab of this project on the origin)
  coalesce into one network round-trip; a DB-authoritative backend de-dupes
  rotation too.
- **Middleware is optimistic, NOT a security boundary** (CVE-2025-29927:
  middleware can be bypassed via a spoofed `x-middleware-subrequest` header). The
  authoritative role check MUST run inside protected server layouts via
  `GET ${paths.me}` on every render. `proxy.example.ts` only improves UX by
  redirecting obvious unauthenticated hits early.

## Add a social provider

1. Backend: expose `POST ${paths.social}/<provider>/` accepting `{credential}`
   and returning `{access, refresh, expires_in, user}`.
2. Add `<provider>` to `ALLOWED_PROVIDERS` in
   `src/app/api/auth/social/[provider]/route.ts`.
3. Frontend: POST the provider credential (e.g. a Google ID token) to
   `/api/auth/social/<provider>`; on success the session cookie is sealed and
   the response carries `{user, accessToken, accessTokenExpires}` — feed it to
   your store exactly like the login response.

## What must not break when you adapt this

There's no update mechanism bringing shared-kit's changes into your copy —
once vendored, this code is yours to reshape. A handful of behaviors are
worth keeping intact anyway, because of what silently breaks if they don't
survive the rewrite. See `auth/README.md` (the feature-level README one
directory up) for the full list and the reasoning behind each — the short
version: the refresh token must never leave `session.ts`'s sealed cookie,
every session-creation path funnels through the same sealing call, and the
`ok` / `fatal` / `transient` refresh outcome shapes must stay distinct
(collapsing `transient` into `fatal` logs users out over a backend blip).
The same "never leaves the server" rule now also covers `mfa_token`
(`sealPendingMfa`) — a route that echoes it back to the client instead of
resealing it reopens the exact class of leak the refresh-token rule exists
to prevent, just for the login second factor instead of the whole session.

If shared-kit's `auth/web` gains an improvement worth having later, re-run
the install command into a scratch directory and hand-port the diff — same
as picking up a fix in any other vendored-then-owned package here.

## Tests

46 tests, no host project or browser required:

```bash
cd auth/web
pnpm install
pnpm test
pnpm typecheck
```

Mirrors `news/web`'s vitest setup (jsdom environment, explicit
imports, `globals: false`) minus what that package needed and this one
doesn't — no `react()` plugin or `@/shared` alias, since `refreshCoordinator.ts`
is plain TS exercised directly against jsdom's `window`/`navigator` and
Node's real global `BroadcastChannel` (two `RefreshCoordinator` instances in
the same process genuinely message each other over it, which the
cross-tab-propagation tests lean on).

Most of the suite runs against jsdom's no-`navigator.locks` fallback, which
is NOT equivalent to the real thing: a re-entrant `navigator.locks.request()`
call made from inside its own held lock's callback queues on a real browser,
where jsdom (which has no Web Locks API at all) can't exercise that at all.
The "runaway proactive refresh" bug above only manifested on that queueing
path — three tests (`RefreshCoordinator — runaway-refresh regression`) run
against `installRealisticWebLocksStub()`, a reusable per-lock-name
promise-chain stub that genuinely queues re-entrant/concurrent requests
instead of just invoking a callback once, specifically so this class of bug
can't silently regress behind the easier no-locks fallback again. Any other
behaviour whose correctness depends on the single-flight path (e.g.
concurrent-caller coalescing) is worth the same treatment if you extend this
file — the no-locks version alone proves less than it looks like it does.

What these tests do **not**, and cannot, cover: real multi-tab behaviour —
two actual browser tabs racing the same `navigator.locks` lock, or a
`BroadcastChannel` message crossing an actual tab/process boundary rather
than two instances in one Node process. That needs a browser with several
tabs open; verify it manually (open the app in two tabs, expire a token,
watch both refresh once and both update).

### MFA / passkey additions (`mfaChallenge.test.ts`, `loginResponse.test.ts`, `authedFetch.test.ts`)

- **`mfaChallenge.test.ts`** — `isMfaChallenge`/`isTokenPair` are plain,
  dependency-free predicates; fully covered, including the shapes that must
  NOT match (empty/non-string tokens, null, non-objects, the other shape).
- **`loginResponse.test.ts`** — `resolveLoginLikeResponse`'s branching: MFA
  challenge → `pendingMfaToken` sealed + only `{mfaRequired: true}`
  returned (asserts the raw `mfa_token` never appears in the response
  JSON); TokenPair → session sealed, stale `pendingMfaToken` cleared, and
  the response body is asserted NOT to contain the refresh token string; a
  malformed 2xx body → 502 without touching the session.
- **`authedFetch.test.ts`** — `authedRequest`'s outcome classification
  (`unauthenticated` without a network call / `response` with status+body
  passthrough / `upstream_error` on a rejected fetch), the `Authorization:
  Bearer` header, JSON body serialisation, and tolerance of a non-JSON
  backend response.

Both `loginResponse.ts` and `authedFetch.ts` import `session.ts`, which is
marked `import 'server-only'` — a marker package that unconditionally
throws when resolved outside a bundler's `react-server` condition (how
Next.js itself enforces it; plain Node/vitest has no such condition — try
importing `session.ts` directly in a test file and watch the whole suite
fail to even load). Their test files `vi.mock('server-only', () => ({}))`
before importing anything, which neutralises the marker for the test
process only — production code is unaffected. This is why `session.ts`,
`dal.ts`, `csrf.ts`, and `refresh.ts` have never had direct unit tests in
this package; the same limitation would otherwise apply to
`loginResponse.ts`/`authedFetch.ts` too.

**What is NOT covered, and why:**
- The BFF route handlers themselves (`routes/**`) — per this package's own
  testing philosophy (see the top of this section's sibling notes above),
  these are Next.js route handlers, excluded from `tsconfig.json`'s
  `include` and never exercised end-to-end here; they're thin glue
  (parse body → call a tested helper → shape a `Response`) over
  `resolveLoginLikeResponse`/`authedRequest`, which are tested.
- `authedRequest`'s and `resolveLoginLikeResponse`'s OWN `fetch`/`.save()`
  calls are exercised through mocks, not a real backend or real
  iron-session cookie round-trip — there is no integration test proving
  the sealed cookie a real route produces actually decrypts correctly on
  the next request. That needs a running Next.js app (or at minimum a real
  `iron-session` round-trip through `getIronSession`), which is out of
  scope for this package's vitest setup the same way it always has been
  for `session.ts`.
- The WebAuthn browser calls (`navigator.credentials.create`/`.get`) are
  not in this package at all (see "Passkey ceremonies" above) and so have
  nothing here to test — that verification belongs to whichever consuming
  app implements the browser side, against a real authenticator or a
  WebAuthn virtual-authenticator test harness (e.g. Chrome DevTools
  Protocol's `WebAuthn` domain), neither of which this vitest setup runs.

## What's deliberately NOT in this package

- **Your store / RTK Query** — shipped as `integration.example.ts`, not a hard
  dependency. The core only needs `iron-session`, `next`, `react`, `server-only`.
- **Role helpers, throttle/i18n plumbing, login UI** — all project-specific;
  build them in your app and read `SessionUser` from this package.
- **The WebAuthn browser calls** (`navigator.credentials.create`/`.get`,
  encoding/decoding the credential JSON) — genuinely a frontend decision
  (which screen, what UX around a cancelled/failed ceremony), and these BFF
  routes are server-side Node handlers that couldn't call
  `navigator.credentials.*` even if it belonged here. `webauthn.ts`
  documents exactly what the consuming app must call and with what JSON
  shape — see "Passkey ceremonies" above.
- **Recovery-code / TOTP-secret display UI** — this package proxies the
  responses; it does not render a "save these codes" screen or a QR code.
  See "TOTP enrolment & management" above for what that screen must not do.

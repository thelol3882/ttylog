"""The web push subscription registry: registration-time validation + the actor-scoped service.

Two halves:

* **Pure, DB-free validation** (`normalize_endpoint`, `decode_keys`, `compute_address_key`, `clamp_scope`)
  applied at REGISTRATION time (a 400 the client can see and react to), never at send time.
* **`WebPushSubscriptionService`** - the actor-scoped methods behind the REST endpoints. (The system-scoped
  methods the channel needs - bulk resolve and prune - live on `WebPushChannel`, which talks to the
  repository through its own unit of work.)
"""

from __future__ import annotations

import base64
import hashlib
import ipaddress
import logging
from collections.abc import Collection
from typing import TYPE_CHECKING, Any, NoReturn
from urllib.parse import SplitResult, urlsplit
from uuid import UUID

from core.errors import ConflictError, NotFoundError, ValidationError
from notification_service.channels.web_push.channel import WEB_PUSH_CHANNEL
from notification_service.models import DEFAULT_PUSH_SCOPE, WebPushSubscription
from notification_service.runtime import maybe_await

if TYPE_CHECKING:
    from core.permissions import Actor
    from notification_service.runtime import Runtime

logger = logging.getLogger(__name__)

#: Hosts matched exactly (case-insensitive), no subdomain accepted.
_EXACT_HOSTS: frozenset[str] = frozenset({"fcm.googleapis.com", "updates.push.services.mozilla.com"})

#: Suffixes matched with `str.endswith` - MANDATORY for Apple and WNS.
_HOST_SUFFIXES: tuple[str, ...] = (".push.apple.com", ".notify.windows.com")


def _reject(host: str | None) -> NoReturn:
    """Log the rejected HOST only - never the endpoint - and raise."""
    logger.warning("notification.webpush_endpoint_rejected", extra={"host": host})
    raise ValidationError("Unsupported push endpoint.", details={"endpoint": "unsupported_push_host"})


def _safe_host(parts: SplitResult) -> str | None:
    try:
        return parts.hostname
    except ValueError:
        return None


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def normalize_endpoint(raw: str, extra_hosts: Collection[str] = ()) -> str:
    """Validate *raw* against the SSRF-hardened push-endpoint allowlist, returning it unchanged on success.

    Raises `ValidationError` unless ALL of: length <= 2048, scheme exactly `https`, no userinfo in the
    netloc, no explicit port (or exactly 443), the host is not an IPv4/IPv6 literal, and the (lowercased)
    host is one of the four known push-service families or listed in `extra_hosts`
    (`NOTIFICATIONS_WEBPUSH_EXTRA_HOSTS`)."""
    if len(raw) > 2048:
        _reject(None)
    parts = urlsplit(raw)
    if parts.scheme != "https":
        _reject(_safe_host(parts))
    if "@" in parts.netloc:
        _reject(_safe_host(parts))
    try:
        port = parts.port
    except ValueError:
        _reject(_safe_host(parts))
    else:
        if port is not None and port != 443:
            _reject(_safe_host(parts))

    host = _safe_host(parts)
    if not host:
        _reject(None)
    if _is_ip_literal(host):
        _reject(host)

    host_lower = host.lower()
    allowed = (
        host_lower in _EXACT_HOSTS
        or any(host_lower.endswith(suffix) for suffix in _HOST_SUFFIXES)
        or host_lower in {h.lower() for h in extra_hosts}
    )
    if not allowed:
        _reject(host_lower)
    return raw


def _decode(value: str) -> bytes:
    """Re-pads before decoding: the wire form is unpadded base64url."""
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def decode_keys(p256dh: str, auth: str) -> None:
    """Raise `ValidationError` unless *p256dh* decodes to exactly 65 bytes with a leading 0x04 (an
    uncompressed P-256 point) and *auth* decodes to exactly 16 bytes."""
    try:
        raw_p256dh = _decode(p256dh)
    except Exception as exc:
        raise ValidationError("Invalid p256dh key.", details={"field": "p256dh"}) from exc
    if len(raw_p256dh) != 65 or raw_p256dh[0] != 0x04:
        raise ValidationError("Invalid p256dh key.", details={"field": "p256dh"})
    try:
        raw_auth = _decode(auth)
    except Exception as exc:
        raise ValidationError("Invalid auth secret.", details={"field": "auth"}) from exc
    if len(raw_auth) != 16:
        raise ValidationError("Invalid auth secret.", details={"field": "auth"})


def compute_address_key(endpoint: str) -> str:
    """THE uniqueness key - see the model's class docstring."""
    return hashlib.sha256(endpoint.encode("utf-8")).hexdigest()[:32]


async def clamp_scope(requested: str, actor: Any, *, scopes: tuple[str, ...], clamp_fn: Any = None) -> str:
    """Clamp *requested* to one of the configured scopes via `hooks.web_push_scope_clamp`. Default (no clamp
    configured): always the FIRST configured scope regardless of what was requested - the kit has no notion
    of "which roles may claim which scope"; that is host policy. Client-declared-then-clamped matters when a
    host DOES wire the clamp: the client is often the only side that knows which legitimate scope it wants,
    and the clamp stops a forged request from escalating into one it should not have."""
    if clamp_fn is not None:
        return await maybe_await(clamp_fn(requested, actor))
    return scopes[0] if scopes else DEFAULT_PUSH_SCOPE


class WebPushSubscriptionService:
    """Actor-scoped reads/writes behind the `push/` endpoints."""

    def __init__(self, runtime: Runtime) -> None:
        self.rt = runtime

    async def register(
        self,
        *,
        actor: Actor,
        endpoint: str,
        p256dh: str,
        auth: str,
        application_server_key: str,
        scope: str,
        user_agent: str,
    ) -> WebPushSubscription:
        """Register-or-resync. Idempotent; safe to call on every page load.

        Raises `ConflictError` when *application_server_key* is non-empty and does not match the current
        `VAPID_PUBLIC_KEY` - the client must unsubscribe and re-subscribe against the current key
        (RFC 8292 §4.2: a signing-key change invalidates every existing subscription)."""
        rt = self.rt
        s = rt.settings
        normalized_endpoint = normalize_endpoint(endpoint, s.webpush_extra_hosts)
        decode_keys(p256dh, auth)
        address_key = compute_address_key(normalized_endpoint)
        clamped_scope = await clamp_scope(scope, actor, scopes=s.web_push_scopes, clamp_fn=rt.hooks.web_push_scope_clamp)

        if application_server_key and application_server_key != s.vapid_public_key:
            raise ConflictError(
                "This subscription was created against a different push signing key. Unsubscribe and "
                "re-subscribe to keep receiving push notifications.",
                details={"reason": "stale_application_server_key"},
            )
        effective_key = application_server_key or s.vapid_public_key

        async with rt.uow_factory() as uow:
            row, _created = await uow.subscriptions.upsert(
                user_id=actor.id,
                endpoint=normalized_endpoint,
                address_key=address_key,
                p256dh=p256dh,
                auth=auth,
                application_server_key=effective_key,
                scope=clamped_scope,
                user_agent=user_agent,
            )
            await uow.commit()
        return row

    async def list_for_actor(self, actor: Actor) -> list[WebPushSubscription]:
        async with self.rt.uow_factory() as uow:
            return await uow.subscriptions.list_for_user(actor.id)

    async def delete_for_actor(self, *, actor: Actor, subscription_id: UUID) -> None:
        """Raises `NotFoundError` - never `PermissionDeniedError` - whether the row is missing or belongs to
        someone else, so a 403 never confirms an id exists."""
        async with self.rt.uow_factory() as uow:
            deleted = await uow.subscriptions.delete_for_user(actor.id, subscription_id)
            await uow.commit()
        if not deleted:
            raise NotFoundError("Subscription not found.")

    async def unregister_for_actor(self, *, actor: Actor, endpoint: str) -> None:
        """Idempotent and never raises for a missing row - logout must not fail because the row was already
        pruned. Deletes ONLY if the row is the caller's own."""
        normalized_endpoint = normalize_endpoint(endpoint, self.rt.settings.webpush_extra_hosts)
        address_key = compute_address_key(normalized_endpoint)
        async with self.rt.uow_factory() as uow:
            row = await uow.subscriptions.get_by_address_key(address_key)
            if row is not None and row.user_id == actor.id:
                await uow.subscriptions.delete_by_address_key(address_key, user_id=actor.id)
                await uow.commit()

    def public_key_state(self) -> dict[str, Any]:
        """`{public_key, channel_enabled}`: empty key and False when "web_push" is not allowlisted or not
        fully configured, so the web client degrades to "unsupported" instead of a failing browser call."""
        enabled = WEB_PUSH_CHANNEL in self.rt.enabled_channels()
        return {"public_key": self.rt.settings.vapid_public_key if enabled else "", "channel_enabled": enabled}

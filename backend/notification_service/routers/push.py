"""Web push subscription registry endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Response

from core.permissions import CurrentActor
from notification_service.deps import SubscribeThrottle, WebPushServiceDep
from notification_service.schemas import (
    VapidKeyOut,
    WebPushSubscriptionOut,
    WebPushSubscriptionRegister,
    WebPushSubscriptionUnregister,
)

router = APIRouter(tags=["notification-push"])


@router.get("/push/key/", response_model=VapidKeyOut)
async def vapid_key(actor: CurrentActor, service: WebPushServiceDep):
    """The current VAPID public key (empty + `channel_enabled=false` when web push is not allowlisted)."""
    return VapidKeyOut(**service.public_key_state())


@router.get("/push/subscriptions/", response_model=list[WebPushSubscriptionOut])
async def list_subscriptions(actor: CurrentActor, service: WebPushServiceDep):
    """The caller's own devices (a plain array, unpaginated)."""
    return [WebPushSubscriptionOut.of(r) for r in await service.list_for_actor(actor)]


@router.post("/push/subscriptions/", response_model=WebPushSubscriptionOut)
async def register_subscription(
    data: WebPushSubscriptionRegister, actor: CurrentActor, _: SubscribeThrottle, service: WebPushServiceDep
):
    """Register-or-resync. ALWAYS 200, never 201 - "assert this subscription exists", PUT-like and
    idempotent, run on every page load."""
    row = await service.register(
        actor=actor,
        endpoint=data.endpoint,
        p256dh=data.keys.p256dh,
        auth=data.keys.auth,
        application_server_key=data.application_server_key,
        scope=data.scope,
        user_agent=data.user_agent,
    )
    return WebPushSubscriptionOut.of(row)


@router.post("/push/subscriptions/unregister/", status_code=204)
async def unregister_subscription(data: WebPushSubscriptionUnregister, actor: CurrentActor, service: WebPushServiceDep):
    """For logout, which has the endpoint and never the id. Always succeeds, even for a subscription that
    was already pruned."""
    await service.unregister_for_actor(actor=actor, endpoint=data.endpoint)
    return Response(status_code=204)


@router.delete("/push/subscriptions/{pk}/", status_code=204)
async def delete_subscription(pk: UUID, actor: CurrentActor, service: WebPushServiceDep):
    """The device-list 'revoke' button, which has the id."""
    await service.delete_for_actor(actor=actor, subscription_id=pk)
    return Response(status_code=204)

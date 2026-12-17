"""Inbox endpoints: list, detail, mark read, mark all read. HTTP only - every rule lives in the services."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Request

from core.pagination import Page, PageParamsDep
from core.permissions import CurrentActor
from notification_service.deps import ActionThrottle, NotificationServiceDep
from notification_service.repositories.protocols import NotificationFilter
from notification_service.schemas import MessageOut, NotificationOut

router = APIRouter(tags=["notifications"])

#: django-filter's NullBooleanSelect mapping (anything else = "no value", not an error).
_BOOLS = {"true": True, "True": True, "2": True, "false": False, "False": False, "3": False}


def parse_notification_filter(query: Request | object) -> NotificationFilter:
    """The list endpoint's FilterSet: `is_read`, `unread_only`, `type`, `ordering`.

    Mirrors `BaseAPIView.filter_queryset`: an INVALID filterset is silently ignored and the unfiltered list
    returned. The only way to be invalid is an `ordering` outside `{created_at, -created_at}` (the
    OrderingFilter's choices): then NO filter applies, valid ones included."""
    qp = query.query_params  # type: ignore[attr-defined]
    if qp.get("ordering") not in (None, "", "created_at", "-created_at"):
        return NotificationFilter()
    return NotificationFilter(
        is_read=_BOOLS.get(qp.get("is_read", "")),
        unread_only=_BOOLS.get(qp.get("unread_only", "")) is True,
        type=qp.get("type") or None,
    )


@router.get("/", response_model=Page[NotificationOut])
async def list_notifications(request: Request, params: PageParamsDep, actor: CurrentActor, service: NotificationServiceDep):
    rows, count, resolved = await service.list_for_actor(actor, parse_notification_filter(request), params)
    return Page[NotificationOut].build([NotificationOut.model_validate(r) for r in rows], count, resolved, request)


@router.post("/read-all/", response_model=MessageOut)
async def mark_all_read(actor: CurrentActor, _: ActionThrottle, service: NotificationServiceDep):
    updated = await service.mark_all_read(actor=actor)
    return MessageOut(message=f"Marked {updated} as read")


@router.post("/{pk}/read/", response_model=NotificationOut)
async def mark_read(pk: UUID, actor: CurrentActor, _: ActionThrottle, service: NotificationServiceDep):
    return NotificationOut.model_validate(await service.mark_read(actor=actor, notification_id=pk))


@router.get("/{pk}/", response_model=NotificationOut)
async def get_notification(pk: UUID, actor: CurrentActor, service: NotificationServiceDep):
    return NotificationOut.model_validate(await service.get_for_actor(actor=actor, notification_id=pk))

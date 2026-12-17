"""Preference endpoints: the actor's own settings matrix. Self-only."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from core.deps import LangDep
from core.permissions import CurrentActor
from notification_service.channels.base import IN_APP_CHANNEL
from notification_service.deps import ActionThrottle, PreferenceServiceDep, RuntimeDep
from notification_service.schemas import EffectivePreferencesOut, NotificationPreferenceUpdate, PreferenceMetadataOut

router = APIRouter(tags=["notification-preferences"])


async def _present(service: Any, rt: Any, actor: Any, lang: str, effective: dict[str, Any]) -> EffectivePreferencesOut:
    """Mirror `EffectivePreferencesSerializer.to_representation`: filter the matrix to what the actor may
    actually see/toggle, and attach the catalog so the settings page renders from one request."""
    enabled = rt.enabled_channels()
    configurable = {IN_APP_CHANNEL} | {n for n, ch in enabled.items() if ch.spec.user_configurable}
    master = {IN_APP_CHANNEL} | {n for n, ch in enabled.items() if ch.spec.user_configurable or ch.spec.user_master_switch}
    metadata = await service.build_metadata(actor=actor, lang=lang)
    return EffectivePreferencesOut(
        quiet_hours_enabled=effective["quiet_hours_enabled"],
        quiet_hours_start=effective["quiet_hours_start"],
        quiet_hours_end=effective["quiet_hours_end"],
        timezone=effective["timezone"],
        language=effective["language"],
        version=effective["version"],
        channels={
            type_value: {name: send for name, send in row.items() if name in configurable}
            for type_value, row in effective["channels"].items()
        },
        channel_master={n: v for n, v in effective["channel_master"].items() if n in master},
        locked_channels={
            type_value: [n for n in names if n in configurable] for type_value, names in effective["locked_channels"].items()
        },
        metadata=PreferenceMetadataOut.model_validate(metadata),
    )


@router.get("/preferences/", response_model=EffectivePreferencesOut)
async def get_preferences(
    actor: CurrentActor, _: ActionThrottle, service: PreferenceServiceDep, rt: RuntimeDep, lang: LangDep
):
    return await _present(service, rt, actor, lang, await service.get_effective(actor=actor))


@router.patch("/preferences/", response_model=EffectivePreferencesOut)
async def update_preferences(
    data: NotificationPreferenceUpdate,
    actor: CurrentActor,
    _: ActionThrottle,
    service: PreferenceServiceDep,
    rt: RuntimeDep,
    lang: LangDep,
):
    fields = data.model_dump(exclude_unset=True)
    effective = await service.update_for_actor(
        actor=actor,
        version=fields.pop("version"),
        timezone_name=fields.pop("timezone", None),
        **fields,
    )
    return await _present(service, rt, actor, lang, effective)


@router.get("/preferences/metadata/", response_model=PreferenceMetadataOut)
async def preference_metadata(actor: CurrentActor, service: PreferenceServiceDep, lang: LangDep):
    return PreferenceMetadataOut.model_validate(await service.build_metadata(actor=actor, lang=lang))

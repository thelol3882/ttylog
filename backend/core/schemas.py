"""Base Pydantic schemas (mirror the Django BaseOutput/BaseUpdate serializers)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from urllib.parse import urljoin
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict
from pydantic import ValidationError as PydanticValidationError

from core.config import CoreSettings, get_core_settings


class BaseSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class BaseOutput(BaseSchema):
    """id / created_at / updated_at / version on every response."""

    id: UUID
    created_at: datetime
    updated_at: datetime
    version: int


class BaseUpdate(BaseSchema):
    """PUT/PATCH inputs: `version` is required (optimistic lock)."""

    version: int


def to_public_media_url(url: str | None, settings: CoreSettings | None = None) -> str | None:
    """Anchor a relative media path to CORE_BACKEND_PUBLIC_URL. Absolute URLs pass through;
    unchanged when the setting is empty."""
    if not url or url.startswith(("http://", "https://")):
        return url
    base = (settings or get_core_settings()).backend_public_url
    if not base:
        return url
    return urljoin(base.rstrip("/") + "/", url.lstrip("/"))


PublicUrl = Annotated[str | None, AfterValidator(to_public_media_url)]


def parse_input[M: BaseModel](model: type[M], data: object) -> M:
    """Validate `data` with `model` INSIDE a service and fail like a bad request: a pydantic error
    becomes `core.errors.ValidationError` (400, code "invalid", DRF-shaped `details`). Use this for
    intentional service-side validation; a stray `pydantic.ValidationError` is treated as a bug (500)."""
    from core.errors import ValidationError
    from core.exception_handlers import field_errors

    try:
        return model.model_validate(data)
    except PydanticValidationError as exc:
        raise ValidationError("Invalid input.", code="invalid", details=field_errors(exc.errors(), strip_request_part=False)) from exc

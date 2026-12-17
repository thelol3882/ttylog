"""Generic input validators."""

from __future__ import annotations

from typing import Annotated

import phonenumbers
from pydantic import AfterValidator

from core.errors import ValidationError

_INVALID = "Enter a valid phone number in international format (e.g. +77011234567)."


def validate_e164(value: str, *, allow_blank: bool = False, field: str | None = None) -> str:
    """Parse + validate + normalise to E.164. No default region: a number without `+` is
    rejected. Raises core ValidationError."""
    raw = (value or "").strip()
    if not raw:
        if allow_blank:
            return ""
        raise ValidationError("Phone is required.", field=field)
    try:
        parsed = phonenumbers.parse(raw, None)
    except phonenumbers.NumberParseException as exc:
        raise ValidationError(_INVALID, field=field) from exc
    if not phonenumbers.is_valid_number(parsed):
        raise ValidationError(_INVALID, field=field)
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def _pydantic_e164(value: str) -> str:
    try:
        return validate_e164(value)
    except ValidationError as exc:  # pydantic only turns ValueError into a field error
        raise ValueError(exc.message) from None


E164 = Annotated[str, AfterValidator(_pydantic_e164)]

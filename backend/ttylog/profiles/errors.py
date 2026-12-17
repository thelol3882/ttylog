"""Domain errors for the profiles module."""

from __future__ import annotations

from core.errors import ConflictError, NotFoundError, ValidationError
from ttylog.core.error_codes import TtylogErrorCode


class InvalidNickError(ValidationError):
    default_code = TtylogErrorCode.NICK_INVALID
    default_message = "Invalid handle."


class ReservedNickError(ValidationError):
    default_code = TtylogErrorCode.NICK_RESERVED
    default_message = "Handle is reserved."


class NickTakenError(ConflictError):
    default_code = TtylogErrorCode.NICK_TAKEN
    default_message = "Handle is already taken."


class ProfileNotFoundError(NotFoundError):
    default_code = TtylogErrorCode.PROFILE_NOT_FOUND
    default_message = "Profile not found."


class BioTooLongError(ValidationError):
    default_code = TtylogErrorCode.BIO_TOO_LONG
    default_message = "Bio is too long."

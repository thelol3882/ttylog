"""Domain errors for follows."""

from __future__ import annotations

from core.errors import ConflictError, NotFoundError, ValidationError
from ttylog.core.error_codes import TtylogErrorCode


class CannotFollowSelfError(ValidationError):
    default_code = TtylogErrorCode.CANNOT_FOLLOW_SELF
    default_message = "You cannot follow yourself."


class AlreadyFollowingError(ConflictError):
    default_code = TtylogErrorCode.ALREADY_FOLLOWING
    default_message = "Already following this handle."


class NotFollowingError(ConflictError):
    default_code = TtylogErrorCode.NOT_FOLLOWING
    default_message = "Not following this handle."


class FollowTargetNotFoundError(NotFoundError):
    default_code = TtylogErrorCode.PROFILE_NOT_FOUND
    default_message = "Handle not found."

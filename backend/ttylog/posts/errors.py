"""Domain errors for the posts module."""

from __future__ import annotations

from core.errors import ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from ttylog.core.error_codes import TtylogErrorCode


class PostNotFoundError(NotFoundError):
    default_code = TtylogErrorCode.POST_NOT_FOUND
    default_message = "Post not found."


class PostEmptyError(ValidationError):
    default_code = TtylogErrorCode.POST_EMPTY
    default_message = "Post body cannot be empty."


class PostTooLongError(ValidationError):
    default_code = TtylogErrorCode.POST_TOO_LONG
    default_message = "Post body is too long."


class PostForbiddenError(PermissionDeniedError):
    default_code = TtylogErrorCode.POST_FORBIDDEN
    default_message = "You can only modify your own posts."


class PostVersionConflictError(ConflictError):
    default_code = TtylogErrorCode.POST_VERSION_CONFLICT
    default_message = "Post was modified concurrently; refresh and retry."


class AlreadyLikedError(ConflictError):
    default_code = TtylogErrorCode.ALREADY_LIKED
    default_message = "Post already liked."


class NotLikedError(ConflictError):
    default_code = TtylogErrorCode.NOT_LIKED
    default_message = "Post is not liked."

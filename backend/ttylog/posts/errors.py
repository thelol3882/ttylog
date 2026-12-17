"""Domain errors for the posts module."""

from __future__ import annotations

from core.errors import NotFoundError, ValidationError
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

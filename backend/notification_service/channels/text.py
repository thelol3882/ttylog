"""The one rendering primitive the spine owns: byte-budget truncation on a character boundary.

Silent mid-codepoint slicing makes a push payload undecodable at the browser instead of erroring at
the server, and every channel would get it subtly and differently wrong.
"""

from __future__ import annotations

ELLIPSIS = "…"


def fit_text(text: str, budget_bytes: int) -> tuple[str, bool]:
    """Truncate to a UTF-8 BYTE budget on a character boundary.

    Byte-counting, not `len()`: non-Latin copy runs ~2+ bytes/char. For web push: RFC 8291 §4 derives a
    3993-octet PLAINTEXT ceiling (aes128gcm overhead is a constant 103 bytes; 3993 + 103 = 4096, the
    RFC 8030 §7.2 floor). A channel may budget lower via `ChannelSpec.max_payload_bytes`.

    Returns `(fitted, was_truncated)`; callers MUST act on the flag (log at WARNING at minimum).
    """
    raw = text.encode("utf-8")
    if len(raw) <= budget_bytes:
        return text, False
    if budget_bytes <= 0:
        return "", True
    tail = ELLIPSIS.encode("utf-8")
    if budget_bytes < len(tail):
        # The ellipsis (3 bytes) does not fit: an empty, honestly-flagged result beats a 3-byte overshoot.
        return "", True
    clipped = raw[: budget_bytes - len(tail)]
    return clipped.decode("utf-8", errors="ignore").rstrip() + ELLIPSIS, True

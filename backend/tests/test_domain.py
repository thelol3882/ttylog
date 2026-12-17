"""Pure unit tests for domain rules, Host subdomain parsing, and ANSI rendering."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from ttylog.core.ansi import (
    AnsiPostItem,
    AnsiProfileCard,
    render_feed_ansi,
    render_not_found_ansi,
    render_profile_ansi,
)
from ttylog.core.host import build_profile_url, extract_subdomain, is_curl_user_agent
from ttylog.posts.domain import extract_mentions, extract_tags, validate_post_body
from ttylog.posts.errors import PostEmptyError, PostTooLongError
from ttylog.profiles.domain import validate_bio, validate_nick
from ttylog.profiles.errors import BioTooLongError, InvalidNickError, ReservedNickError


def test_validate_nick_accepts_dns_safe_handles():
    assert validate_nick("  @Alex-42 ", frozenset({"admin"})) == "alex-42"
    assert validate_nick("ab", frozenset()) == "ab"


@pytest.mark.parametrize("bad", ["a", "-alex", "alex-", "al--ex", "al_ex", "al.ex", "a" * 33])
def test_validate_nick_rejects_invalid_handles(bad: str):
    with pytest.raises(InvalidNickError):
        validate_nick(bad, frozenset())


def test_validate_nick_rejects_reserved_handles():
    with pytest.raises(ReservedNickError):
        validate_nick("www", frozenset({"www", "api"}))


def test_validate_bio_bounds():
    assert validate_bio("  kernel hacker  ") == "kernel hacker"
    with pytest.raises(BioTooLongError):
        validate_bio("x" * 281)


def test_post_body_tags_and_mentions():
    body = validate_post_body("  Shipping #FastAPI + #ttylog with @Alex and @bob_x #fastapi @alex ")
    assert extract_tags(body) == ("fastapi", "ttylog")
    assert extract_mentions(body) == ("alex",)


def test_post_body_validation():
    with pytest.raises(PostEmptyError):
        validate_post_body("    ")
    with pytest.raises(PostTooLongError):
        validate_post_body("a" * 501)


@pytest.mark.parametrize(
    ("host", "base", "expected"),
    [
        ("alex.localhost:3000", "localhost", "alex"),
        ("ALEX.domain.dev", "domain.dev", "alex"),
        ("localhost:3000", "localhost", None),
        ("www.domain.dev", "domain.dev", None),
        ("a.b.domain.dev", "domain.dev", None),
        ("127.0.0.1:3000", "localhost", None),
        (None, "localhost", None),
    ],
)
def test_extract_subdomain(host: str | None, base: str, expected: str | None):
    assert extract_subdomain(host, base) == expected


def test_curl_detection_and_profile_url():
    assert is_curl_user_agent("curl/8.7.1") is True
    assert is_curl_user_agent("Mozilla/5.0") is False
    assert is_curl_user_agent(None) is False
    assert (
        build_profile_url("alex", base_domain="localhost", scheme="http", web_port=3000)
        == "http://alex.localhost:3000"
    )
    assert (
        build_profile_url("alex", base_domain="domain.dev", scheme="https", web_port=443)
        == "https://alex.domain.dev"
    )


def test_ansi_rendering_contains_escape_codes():
    now = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
    card = AnsiProfileCard(
        nick="alex",
        bio="building #ttylog",
        created_at=now,
        posts_count=1,
        followers_count=2,
        following_count=3,
        subdomain_url="https://alex.ttylog.test",
    )
    posts = [AnsiPostItem(seq_id=7, author_nick="alex", body="hello @bob #rust", created_at=now)]
    out = render_profile_ansi(card, posts)
    assert "\x1b[" in out
    assert "@alex" in out
    assert "#7" in out
    assert "#rust" in out
    assert "@bob" in out
    assert "TTYLOG // BBS FEED" in render_feed_ansi(
        posts, tag="rust", base_url="https://ttylog.test"
    )
    assert "ERR 404" in render_not_found_ansi("ghost")

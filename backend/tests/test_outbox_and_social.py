"""Tests for transactional outbox, likes, edit/rm, grep, following feed, tags, who, and TOTP."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from sqlalchemy import select

from ttylog.core.clock import FixedClock
from ttylog.core.outbox import MAX_OUTBOX_ATTEMPTS, OutboxEventModel, drain_outbox_batch


async def _register_and_login(client, nick: str, password: str = "SuperStr0ng!Pass") -> dict:
    reg = await client.post(
        "/api/v1/profiles/register/",
        json={"nick": nick, "password": password},
    )
    assert reg.status_code == 201, reg.text
    login = await client.post(
        "/v1/auth/login/",
        json={"email": reg.json()["email"], "password": password},
    )
    assert login.status_code == 200, login.text
    return {
        "user_id": reg.json()["profile"]["user_id"],
        "nick": nick,
        "email": reg.json()["email"],
        "access": login.json()["access"],
        "headers": {"Authorization": f"Bearer {login.json()['access']}"},
    }


@pytest.mark.asyncio
async def test_edit_delete_like_grep_following_tags_and_who(app, client):
    alex = await _register_and_login(client, "alex")
    bob = await _register_and_login(client, "bob")
    cara = await _register_and_login(client, "cara")

    p1 = await client.post(
        "/api/v1/posts/",
        json={"body": "Shipping #fastapi outbox worker"},
        headers=alex["headers"],
    )
    assert p1.status_code == 201
    assert p1.json()["version"] == 1
    assert p1.json()["edited"] is False

    # Edit own post with optimistic version check.
    edited = await client.patch(
        "/api/v1/posts/1/",
        json={"body": "Shipping #fastapi #arq outbox worker", "version": 1},
        headers=alex["headers"],
    )
    assert edited.status_code == 200
    assert edited.json()["version"] == 2
    assert edited.json()["edited"] is True
    assert edited.json()["tags"] == ["fastapi", "arq"]

    # Stale version fails with 409.
    stale = await client.patch(
        "/api/v1/posts/1/",
        json={"body": "stale edit", "version": 1},
        headers=alex["headers"],
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "posts.version_conflict"

    # Bob cannot edit Alex's post.
    forbid = await client.patch(
        "/api/v1/posts/1/",
        json={"body": "hijack"},
        headers=bob["headers"],
    )
    assert forbid.status_code == 403
    assert forbid.json()["code"] == "posts.forbidden"

    # Bob likes post #1 -> Alex gets a bbs.like notification via outbox!
    liked = await client.post("/api/v1/posts/1/like/", headers=bob["headers"])
    assert liked.status_code == 201
    assert liked.json() == {"post_seq_id": 1, "liked": True, "likes_count": 1}

    notifs = await client.get("/api/v1/notifications/?unread_only=true", headers=alex["headers"])
    assert any(n["type"] == "bbs.like" for n in notifs.json()["results"])

    # Cara posts something; Bob follows Alex only -> --following shows Alex + Bob, not Cara.
    await client.post("/api/v1/posts/", json={"body": "hello #rust"}, headers=cara["headers"])
    await client.post("/api/v1/follows/alex/", headers=bob["headers"])

    following_feed = await client.get("/api/v1/posts/?following=true", headers=bob["headers"])
    assert following_feed.status_code == 200
    nicks = {item["author_nick"] for item in following_feed.json()["items"]}
    assert "alex" in nicks
    assert "cara" not in nicks

    # Full-text / ILIKE grep.
    searched = await client.get("/api/v1/posts/?q=outbox")
    assert searched.status_code == 200
    assert len(searched.json()["items"]) == 1
    assert searched.json()["items"][0]["seq_id"] == 1

    # Trending tags.
    tags = await client.get("/api/v1/posts/tags/?hours=24")
    assert tags.status_code == 200
    tag_names = {t["tag"] for t in tags.json()}
    assert {"fastapi", "arq", "rust"}.issubset(tag_names)

    # Presence `who`.
    who = await client.get("/api/v1/presence/who/", headers=alex["headers"])
    assert who.status_code == 200
    assert any(u["nick"] == "alex" for u in who.json()["online"])

    # Nested replies: reply to #1, then reply to that reply -> GET /1/replies/ returns full tree!
    r1 = await client.post(
        "/api/v1/posts/1/reply/", json={"body": "child reply"}, headers=bob["headers"]
    )
    assert r1.status_code == 201
    r1_id = r1.json()["seq_id"]
    r2 = await client.post(
        f"/api/v1/posts/{r1_id}/reply/", json={"body": "grandchild reply"}, headers=alex["headers"]
    )
    assert r2.status_code == 201
    r2_id = r2.json()["seq_id"]
    subtree = await client.get("/api/v1/posts/1/replies/")
    assert subtree.status_code == 200
    assert [item["seq_id"] for item in subtree.json()] == [r1_id, r2_id]

    # Unlike & delete post #1.
    unliked = await client.delete("/api/v1/posts/1/like/", headers=bob["headers"])
    assert unliked.status_code == 200
    assert unliked.json()["likes_count"] == 0

    deleted = await client.delete("/api/v1/posts/1/", headers=alex["headers"])
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True

    gone = await client.get("/api/v1/posts/1/")
    assert gone.status_code == 404

    # Outbox rows were persisted and marked processed.
    async with app.state.session_factory() as session:
        rows = (await session.execute(select(OutboxEventModel))).scalars().all()
        assert len(rows) >= 3
        assert all(r.processed_at is not None for r in rows)


@pytest.mark.asyncio
async def test_outbox_retry_and_dead_letter(app):
    clock = FixedClock(datetime(2026, 12, 18, 12, 0, tzinfo=UTC))
    async with app.state.session_factory() as session:
        row = OutboxEventModel(
            event_type="test.failing",
            payload={"id": "1"},
            created_at=clock.now(),
            next_attempt_at=clock.now(),
        )
        session.add(row)
        await session.commit()
        row_id = row.id

    async def always_fail(_et: str, _payload: dict) -> None:
        raise RuntimeError("transient redis down")

    for _ in range(MAX_OUTBOX_ATTEMPTS):
        await drain_outbox_batch(app.state.session_factory, always_fail, clock=clock)
        clock.set(clock.now() + timedelta(hours=3))

    async with app.state.session_factory() as session:
        saved = await session.get(OutboxEventModel, row_id)
        assert saved is not None
        assert saved.attempts == MAX_OUTBOX_ATTEMPTS
        assert saved.failed_at is not None
        assert saved.processed_at is None


@pytest.mark.asyncio
async def test_totp_mfa_two_step_login_flow(client):
    alex = await _register_and_login(client, "alex")

    # Enroll -> confirm -> activate TOTP.
    enroll = await client.post("/v1/auth/mfa/totp/enroll/", headers=alex["headers"])
    assert enroll.status_code == 200, enroll.text
    secret = enroll.json()["secret"]
    assert enroll.json()["otpauth_uri"].startswith("otpauth://totp/")

    code = pyotp.TOTP(secret).now()
    confirm = await client.post(
        "/v1/auth/mfa/totp/confirm/",
        json={"code": code},
        headers=alex["headers"],
    )
    assert confirm.status_code == 200, confirm.text
    recovery_codes = confirm.json()["recovery_codes"]
    assert len(recovery_codes) == 10

    activate = await client.post("/v1/auth/mfa/totp/activate/", headers=alex["headers"])
    assert activate.status_code == 200

    # Password login now returns an MFA challenge instead of tokens.
    step1 = await client.post(
        "/v1/auth/login/",
        json={"email": alex["email"], "password": "SuperStr0ng!Pass"},
    )
    assert step1.status_code == 200
    assert step1.json()["mfa_required"] is True
    mfa_token = step1.json()["mfa_token"]

    # Redeem MFA token using one of the recovery codes.
    step2 = await client.post(
        "/v1/auth/login/mfa/",
        json={"mfa_token": mfa_token, "code": recovery_codes[0]},
    )
    assert step2.status_code == 200, step2.text
    assert "access" in step2.json()

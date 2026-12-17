"""Integration tests for profiles, auth, posts, replies, follows, notifications, and curl ANSI."""

from __future__ import annotations

import pytest


async def _register_and_login(client, nick: str, password: str = "SuperStr0ng!Pass") -> dict:
    reg = await client.post(
        "/api/v1/profiles/register/",
        json={"nick": nick, "password": password, "bio": f"bio of {nick}"},
    )
    assert reg.status_code == 201, reg.text
    reg_body = reg.json()

    login = await client.post(
        "/v1/auth/login/",
        json={"email": reg_body["email"], "password": password},
    )
    assert login.status_code == 200, login.text
    tokens = login.json()
    return {
        "user_id": reg_body["profile"]["user_id"],
        "nick": reg_body["profile"]["nick"],
        "email": reg_body["email"],
        "access": tokens["access"],
        "refresh": tokens["refresh"],
        "headers": {"Authorization": f"Bearer {tokens['access']}"},
    }


@pytest.mark.asyncio
async def test_health_and_ready(client):
    r1 = await client.get("/health")
    assert r1.status_code == 200
    assert r1.json() == {"status": "ok"}

    r2 = await client.get("/ready")
    assert r2.status_code == 200
    assert r2.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_full_bbs_workflow_and_notifications(client):
    alex = await _register_and_login(client, "alex")
    bob = await _register_and_login(client, "bob")

    # Duplicate nick rejected with stable error code.
    dup = await client.post(
        "/api/v1/profiles/register/",
        json={"nick": "alex", "password": "AnotherStr0ng!Pass"},
    )
    assert dup.status_code == 409
    assert dup.json()["code"] == "profiles.nick_taken"

    # Update bio & check whois.
    bio_res = await client.patch(
        "/api/v1/profiles/me/bio/",
        json={"bio": "epoll enthusiast #linux"},
        headers=alex["headers"],
    )
    assert bio_res.status_code == 200
    assert bio_res.json()["bio"] == "epoll enthusiast #linux"

    # Create post with tag and mention.
    p1 = await client.post(
        "/api/v1/posts/",
        json={"body": "Hello @bob welcome to #ttylog #bbs"},
        headers=alex["headers"],
    )
    assert p1.status_code == 201, p1.text
    post1 = p1.json()
    assert post1["seq_id"] == 1
    assert post1["tags"] == ["ttylog", "bbs"]
    assert post1["mentions"] == ["bob"]

    # Bob should have received a mention notification.
    bob_notifs = await client.get("/api/v1/notifications/", headers=bob["headers"])
    assert bob_notifs.status_code == 200
    assert bob_notifs.json()["count"] == 1
    assert bob_notifs.json()["results"][0]["type"] == "bbs.mention"

    # Bob replies to #1 -> Alex gets a reply notification.
    p2 = await client.post(
        "/api/v1/posts/1/reply/",
        json={"body": "awesome stack @alex #fastapi"},
        headers=bob["headers"],
    )
    assert p2.status_code == 201
    assert p2.json()["reply_to_seq_id"] == 1
    assert p2.json()["reply_to_nick"] == "alex"

    # Bob follows Alex -> Alex gets a follow notification (total 2 unread: reply + follow).
    f1 = await client.post("/api/v1/follows/alex/", headers=bob["headers"])
    assert f1.status_code == 201
    assert f1.json()["followers_count"] == 1

    # Cannot follow self.
    self_f = await client.post("/api/v1/follows/bob/", headers=bob["headers"])
    assert self_f.status_code == 400
    assert self_f.json()["code"] == "follows.cannot_follow_self"

    # Whois Alex as Bob reflects counts + is_following.
    whois = await client.get("/api/v1/profiles/whois/alex/", headers=bob["headers"])
    assert whois.status_code == 200
    w = whois.json()
    assert w["posts_count"] == 1
    assert w["followers_count"] == 1
    assert w["is_following"] is True
    assert w["subdomain_url"] == "https://alex.ttylog.test"

    # Feed filter by tag.
    feed_tag = await client.get("/api/v1/posts/?tag=fastapi&limit=10")
    assert feed_tag.status_code == 200
    assert len(feed_tag.json()["items"]) == 1
    assert feed_tag.json()["items"][0]["author_nick"] == "bob"

    # Alex checks unread notifications and acknowledges all (ack).
    alex_notifs = await client.get(
        "/api/v1/notifications/?unread_only=true", headers=alex["headers"]
    )
    assert alex_notifs.status_code == 200
    types = {n["type"] for n in alex_notifs.json()["results"]}
    assert types == {"bbs.reply", "bbs.follow"}

    ack = await client.post("/api/v1/notifications/read-all/", headers=alex["headers"])
    assert ack.status_code == 200

    after_ack = await client.get("/api/v1/notifications/?unread_only=true", headers=alex["headers"])
    assert after_ack.json()["count"] == 0

    # Unfollow Alex.
    uf = await client.delete("/api/v1/follows/alex/", headers=bob["headers"])
    assert uf.status_code == 200
    assert uf.json()["followers_count"] == 0

    # Curl subdomain ANSI rendering on root Host.
    curl_sub = await client.get(
        "/",
        headers={"Host": "alex.ttylog.test", "User-Agent": "curl/8.8.0"},
    )
    assert curl_sub.status_code == 200
    assert "text/plain" in curl_sub.headers["content-type"]
    assert "\x1b[" in curl_sub.text
    assert "@alex" in curl_sub.text
    assert "epoll enthusiast" in curl_sub.text

    # Curl root feed ANSI rendering.
    curl_root = await client.get(
        "/",
        headers={"Host": "ttylog.test", "User-Agent": "curl/8.8.0"},
    )
    assert curl_root.status_code == 200
    assert "TTYLOG // BBS FEED" in curl_root.text

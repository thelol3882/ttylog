"""Realtime ws-gateway tests: ticket auth, epoll notification pushes, and feed.live streaming."""

from __future__ import annotations

import pytest

from ws_gateway.testing import WebsocketCommunicator


async def _register_and_login(client, nick: str, password: str = "SuperStr0ng!Pass") -> dict:
    reg = await client.post(
        "/api/v1/profiles/register/",
        json={"nick": nick, "password": password},
    )
    assert reg.status_code == 201
    login = await client.post(
        "/v1/auth/login/",
        json={"email": reg.json()["email"], "password": password},
    )
    assert login.status_code == 200
    access = login.json()["access"]
    return {
        "user_id": reg.json()["profile"]["user_id"],
        "nick": nick,
        "headers": {"Authorization": f"Bearer {access}"},
    }


@pytest.mark.asyncio
async def test_ws_epoll_notifications_and_live_feed(app, client):
    alex = await _register_and_login(client, "alex")
    bob = await _register_and_login(client, "bob")

    # Alex creates post #1.
    p1 = await client.post(
        "/api/v1/posts/",
        json={"body": "initial transmission #bbs"},
        headers=alex["headers"],
    )
    assert p1.status_code == 201

    # Alex mints a single-use ws-ticket and connects to ws-gateway.
    ticket_res = await client.post("/v1/auth/ws-ticket/", headers=alex["headers"])
    assert ticket_res.status_code == 200
    ticket = ticket_res.json()["ticket"]

    ws = WebsocketCommunicator(app, f"/ws/?ticket={ticket}")
    connected, close_code = await ws.connect()
    assert connected is True, f"WS connect failed with {close_code}"
    try:
        # Subscribing to another user's notification topic must fail closed.
        await ws.send_frame({"action": "subscribe", "topic": f"notifications.{bob['user_id']}"})
        denied = await ws.receive_frame()
        assert denied["topic"] == "_system"
        assert denied["type"] == "error"
        assert denied["data"]["code"] == "permission_denied"

        # Subscribe to own notification topic + feed.live.
        own_topic = f"notifications.{alex['user_id']}"
        await ws.send_frame({"action": "subscribe", "topic": own_topic})
        sub1 = await ws.receive_frame()
        assert sub1 == {"topic": "_system", "type": "subscribed", "data": {"topic": own_topic}}

        await ws.send_frame({"action": "subscribe", "topic": "feed.live"})
        sub2 = await ws.receive_frame()
        assert sub2 == {"topic": "_system", "type": "subscribed", "data": {"topic": "feed.live"}}

        # Bob replies to #1 -> Alex receives feed.live and epoll notification.created.
        reply_res = await client.post(
            "/api/v1/posts/1/reply/",
            json={"body": "nice stack!"},
            headers=bob["headers"],
        )
        assert reply_res.status_code == 201

        frames = [await ws.receive_frame(), await ws.receive_frame()]
        by_topic = {f["topic"]: f for f in frames}
        assert "feed.live" in by_topic
        assert by_topic["feed.live"]["type"] == "post.created"
        assert by_topic["feed.live"]["data"]["author_nick"] == "bob"

        assert own_topic in by_topic
        assert by_topic[own_topic]["type"] == "notification.created"
        assert by_topic[own_topic]["data"]["type"] == "bbs.reply"
        assert "@bob replied to #1" in by_topic[own_topic]["data"]["title"]

        # Bob follows Alex -> Alex receives bbs.follow push.
        follow_res = await client.post("/api/v1/follows/alex/", headers=bob["headers"])
        assert follow_res.status_code == 201
        follow_frame = await ws.receive_frame()
        assert follow_frame["topic"] == own_topic
        assert follow_frame["type"] == "notification.created"
        assert follow_frame["data"]["type"] == "bbs.follow"
    finally:
        await ws.disconnect()

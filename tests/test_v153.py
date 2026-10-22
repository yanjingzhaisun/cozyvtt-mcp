"""Offline revocation contracts from CozyVTT v1.5.3 (1dd6bcc)."""
import threading

import pytest

from test_cozyvtt import BASE, CID, FakeSIO, make_ctx, make_ws
from test_contracts import AutoSIO
from ws_listener import WSListener


EVENT = "campaign.access.revoked"


def revoke(sio, payload):
    # Socket.IO silently ignores an event with no registered handler. Keeping
    # that behavior here proves the missing handler rather than a fake KeyError.
    sio.handlers.get(EVENT, lambda _: None)(payload)


def authenticated_context():
    ws = make_ws()
    ws.sio.push("connected", {})
    ws.sio.push("authenticated", {"campaignId": CID, "userId": "u1", "role": "DM"})
    ctx = make_ctx(ws=ws)
    ctx.get_system()
    assert ctx.cached_role() == "DM"
    return ctx


@pytest.mark.parametrize("reason,campaign_id,message", [
    ("removed", CID, "You were removed from this campaign."),
    ("campaign-deleted", CID, "This campaign was deleted."),
    ("signed-out", CID, "You have been signed out."),
    ("signed-out", None, "The instance is being restored from a backup. Sign in again once it has finished."),
])
def test_access_revocation_blocks_writes_and_preserves_diagnostics(reason, campaign_id, message):
    # upstream utils.ts:266-288,314-316,335-337,472,496: a typed notification
    # replaces error; campaignId may be null for sign-out before campaign join.
    ctx = authenticated_context()
    ws = ctx.ws
    receipt = ws.emit("chat.message", {"content": "Already dispatched", "type": "DM"})
    sent = list(ws.sio.emitted)
    payload = {"campaignId": campaign_id, "reason": reason, "message": message}
    revoke(ws.sio, payload)
    assert not ws.authenticated
    assert ws.role is None and ctx.cached_role() is None
    assert ws._failed and ws._refresh_needed is (reason == "signed-out")
    assert ws.last_error == message
    result = ws.poll(since=receipt["since"])
    assert result["stale"] and not result["authenticated"]
    assert [(row["event"], row["payload"]) for row in result["events"]] == [
        (EVENT, payload), ("system.error", {"detail": payload, "generation": ws._generation}),
    ]
    with pytest.raises(RuntimeError, match="authentication is incomplete"):
        ws.emit("dice.roll", {"expression": "1d20"}, wait_auth=0)
    ws.sio.push("authenticated", {"campaignId": CID, "userId": "u1", "role": "DM"})
    assert not ws.authenticated  # A late reply cannot revive this revoked connection.
    assert ws.sio.emitted == sent  # No automatic replay of the previous write.
    assert receipt["status"] == "pending" and receipt["confirmed"] is False


@pytest.mark.parametrize("payload", [
    None, [], {},
    {"campaignId": "other", "reason": "removed", "message": "Removed"},
    {"campaignId": "other", "reason": "signed-out", "message": "Signed out"},
    {"campaignId": None, "reason": "removed", "message": "Removed"},
    {"reason": "signed-out", "message": "Signed out"},
    {"campaignId": CID, "reason": "unknown", "message": "Unknown"},
    {"campaignId": CID, "reason": [], "message": "Malformed"},
    {"campaignId": CID, "reason": "removed", "message": None},
])
def test_access_revocation_rejects_invalid_payloads_without_losing_observations(payload):
    ctx = authenticated_context()
    revoke(ctx.ws.sio, payload)
    assert ctx.ws.authenticated and ctx.ws.role == "DM" and ctx.cached_role() == "DM"
    assert not ctx.ws._refresh_needed and not ctx.ws._failed
    assert ctx.ws.poll()["events"][-1]["payload"] == payload


def test_access_revocation_from_old_generation_is_ignored():
    ctx = authenticated_context()
    old = ctx.ws.sio
    with ctx.ws._state:
        ctx.ws._generation += 1
        ctx.ws.sio = FakeSIO()
        ctx.ws.sio.connected = True
        ctx.ws._register_handlers(ctx.ws.sio, ctx.ws._generation)
    revoke(old, {"campaignId": CID, "reason": "signed-out", "message": "Old connection"})
    assert ctx.ws.authenticated and ctx.cached_role() == "DM"
    assert ctx.ws.poll()["events"] == []


def test_signed_out_reconnect_refreshes_cookie_and_never_replays_write():
    # upstream utils.ts:314-316 sends the typed reason before disconnecting.
    cookies = ["sid=old"]
    refreshed = threading.Event()
    created = []

    def refresh():
        cookies[0] = "sid=new"
        refreshed.set()

    def factory():
        sio = AutoSIO()
        created.append(sio)
        return sio

    ws = WSListener(BASE, CID, lambda: cookies[0], sio_factory=factory,
                    auth_refresh=refresh, reconnect_backoff=(0.01,))
    try:
        ws.start(wait_timeout=2)
        old = ws.sio
        receipt = ws.emit("dice.roll", {"expression": "1d20"})
        revoke(old, {"campaignId": CID, "reason": "signed-out", "message": "Sign in again."})
        old.disconnect()
        assert refreshed.wait(2)
        with ws._state:
            assert ws._state.wait_for(lambda: ws.sio is not old and ws.authenticated, timeout=2)
        assert ws.sio.connect_headers == {"Cookie": "sid=new"}
        assert sum(event == "dice.roll" for sio in created for event, _ in sio.emitted) == 1
        assert receipt["status"] == "pending"
    finally:
        ws.stop()
    assert not ws._thread.is_alive()

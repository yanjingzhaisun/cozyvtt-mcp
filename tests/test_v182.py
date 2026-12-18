"""Offline contracts for the CozyVTT v1.8.2 (eb73dd8) bridge adaptation.

Source anchors below are relative to backend/src at upstream revision
eb73dd8af1634365577eb0cff098fa28a2ea32f1 (tag v1.8.2). No real TCP or live
campaign access; real sockets remain blocked by tests/conftest.py.
"""
import asyncio
import json
import time
from unittest.mock import Mock

import pytest
import responses
from fastmcp import Client, FastMCP

import server
from auth import AuthError, AuthManager, CredentialsRejected
from test_contracts import http_ctx
from test_cozyvtt import BASE, CID, FakeSIO, StubClient, build_tools, make_ctx, make_ws
from tools import E_OLD, E_PENDING, E_RESOURCE, _SYSTEM_UNSET, register_all
from ws_listener import LISTEN_EVENTS, WSListener

CAMPAIGN = f"/api/campaigns/{CID}"
CHAR_ID = "1b268f83-784e-4ef6-97ea-ea46aebbe636"
STAMP = "2026-12-18T12:00:00.000Z"


def http_calls():
    return [(call.request.method, call.request.path_url.split("?")[0])
            for call in responses.calls]


def gm_ws():
    ws = make_ws()
    ws.sio.push("connected", {"userId": "u1"})
    ws.sio.push("authenticated", {"campaignId": CID, "userId": "u1", "role": "GM"})
    return ws


# ---------------------------------------------------------------------------
# 1. Built-in v1.7+ system IDs, legacy aliases, and v1.8.0+ installed packages
#    utils/rules/systemRules.ts:33,116-146; legacy/gameSystemAliases.ts:10-48
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("system,srd,init_roll,hitdice,temp_hp", [
    ("FIFTH_EDITION", True, True, "unknown", "unknown"),
    ("FANTASY_D20", False, True, False, "unknown"),
    ("HORROR_D100", False, True, False, False),
    ("DND_5E", True, True, "unknown", "unknown"),
    ("PATHFINDER_2E", False, True, False, "unknown"),
    ("CALL_OF_CTHULHU_7E", False, False, False, False),
    ("SHADOWRUN_6E", False, True, False, False),
    ("my-custom-rpg", False, True, False, "unknown"),
    (None, False, False, False, False),
])
@responses.activate
def test_campaign_get_feature_matrix_for_v182_systems(system, srd, init_roll, hitdice, temp_hp):
    # utils/rules/systemRules.ts:33; legacy/gameSystemAliases.ts:10-48.
    responses.get(BASE + "/health", json={"status": "healthy"})
    responses.get(BASE + CAMPAIGN, json={"campaign": {
        "id": CID, "name": "Table", "status": "ACTIVE",
        "gameSystem": system, "currentMapId": None, "ownerId": "u1", "userRole": "GM",
    }})
    out = build_tools(http_ctx())["campaign_get"]()
    assert out["ok"] is True
    data = out["data"]
    assert data["role"] == "GM"
    assert data["campaign"]["gameSystem"] == system
    assert data["features"] == {
        "srd_creature_library": srd,
        "homebrew_creature_library": True,
        "initiative_roll": init_roll,
        "documents": "unknown",
        "saved_rolls": "unknown",
        "dm_transfer": "unknown",
        "hitdice_spend": hitdice,
        "temp_hp": temp_hp,
        "whispers": "unknown",
        "game_systems": "unknown",
    }
    assert "temp_hp" in data["feature_evidence"]
    assert "hitdice_spend" in data["feature_evidence"]


@pytest.mark.parametrize("system,srd_allowed", [
    ("FIFTH_EDITION", True),
    ("DND_5E", True),
    ("FANTASY_D20", False),
    ("HORROR_D100", False),
    ("PATHFINDER_2E", False),
    ("CALL_OF_CTHULHU_7E", False),
    ("SHADOWRUN_6E", False),
    ("my-custom-rpg", False),
    (None, False),
])
def test_creature_search_system_gates_v182(system, srd_allowed):
    # routes/creatures.ts:26-29; SRD (Open5e) stays gated to 5e only.
    ctx = make_ctx(client=StubClient(system=system))
    tools = build_tools(ctx)

    srd_out = tools["creature_search"](source="srd")
    assert srd_out["ok"] is srd_allowed
    if srd_allowed:
        assert ctx.client.calls[-1][2]["params"]["source"] == "srd"
    else:
        assert all(path != f"{CAMPAIGN}/creatures" for _, path, _ in ctx.client.calls)

    default_out = tools["creature_search"]()
    assert default_out["ok"] is True
    default_params = ctx.client.calls[-1][2]["params"]
    if srd_allowed:
        assert "source" not in default_params
    else:
        assert default_params["source"] == "custom"

    custom_out = tools["creature_search"](source="custom")
    assert custom_out["ok"] is True
    assert ctx.client.calls[-1][2]["params"]["source"] == "custom"


@pytest.mark.parametrize("system,allowed", [
    ("FIFTH_EDITION", True),
    ("DND_5E", True),
    ("FANTASY_D20", False),
    ("HORROR_D100", False),
    ("PATHFINDER_2E", False),
    ("CALL_OF_CTHULHU_7E", False),
    ("SHADOWRUN_6E", False),
    ("my-custom-rpg", False),
    (None, False),
])
def test_hitdice_spend_system_gates_v182(system, allowed):
    # websocket/handlers/characters.ts:5-7; utils/rules/systemRules.ts:116-146.
    ctx = make_ctx(client=StubClient(system=system))
    out = build_tools(ctx)["character_hitdice_spend"](CHAR_ID, 0)
    assert out["ok"] is allowed
    if allowed:
        assert out["data"]["status"] == "pending"
        assert out["data"]["confirmed"] is False
        assert out["data"]["note"] == E_PENDING
        assert ctx.ws.emitted == [("character.hitdice.spend", {"characterId": CHAR_ID, "index": 0})]
    else:
        assert not ctx.ws.emitted


@pytest.mark.parametrize("system,allowed", [
    ("FIFTH_EDITION", True),
    ("FANTASY_D20", True),
    ("HORROR_D100", True),
    ("DND_5E", True),
    ("PATHFINDER_2E", True),
    ("SHADOWRUN_6E", True),
    ("my-custom-rpg", True),
    ("abc", True),
    ("CALL_OF_CTHULHU_7E", False),
    (None, False),
    ("ab", False),
    ("Invalid_Pkg", False),
])
def test_initiative_roll_system_gates_v182(system, allowed):
    # websocket/handlers/initiative.ts:400-500; utils/rules/systemRules.ts:116-146.
    ctx = make_ctx(client=StubClient(system=system))
    out = build_tools(ctx)["initiative_manage"]("roll", token_id="t1", map_id="m1")
    assert out["ok"] is allowed
    if allowed:
        assert out["data"]["status"] == "pending"
        assert out["data"]["confirmed"] is False
        assert ctx.ws.emitted == [("initiative.roll", {"tokenId": "t1", "mapId": "m1"})]
    else:
        assert not ctx.ws.emitted


# ---------------------------------------------------------------------------
# 2. GM role across token_move, authenticated, campaign.role.changed, and
#    campaign.gm.transferred (routes/campaigns.ts:1357-1363; legacy/gameSystemAliases.ts:50-56)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("map_id", ["m1", "m2"])
@responses.activate
def test_token_move_gm_role_on_current_and_noncurrent_maps(map_id):
    # routes/maps.ts: GM may move tokens on any map of the campaign.
    responses.get(BASE + CAMPAIGN, json={"campaign": {"userRole": "GM", "currentMapId": "m1"}})
    token_path = f"{CAMPAIGN}/maps/{map_id}/tokens/t1"
    responses.put(BASE + token_path, json={"message": "Token updated successfully", "token": {"id": "t1"}})
    ctx = http_ctx()
    out = build_tools(ctx)["token_move"](map_id, "t1", 4, 5)
    assert out["ok"] is True
    assert out["data"]["persisted"] is True
    assert out["data"]["broadcast_confirmed"] is False
    assert http_calls() == [("GET", CAMPAIGN), ("PUT", token_path)]
    assert json.loads(responses.calls[-1].request.body) == {"position": {"x": 4, "y": 5}}
    assert not ctx.ws.emitted


def test_ws_authenticated_gm_role_requests_initiative_state():
    ws = gm_ws()
    assert ws.authenticated is True
    assert ws.role == "GM"
    assert ws.user_id == "u1"
    assert ("initiative.request_state", {}) in ws.sio.emitted


@pytest.mark.parametrize("new_role", ["GM", "DM", "PLAYER", "SPECTATOR"])
def test_ws_campaign_role_changed_accepts_gm_and_invalidates(new_role):
    ctx = make_ctx(client=StubClient(system="FIFTH_EDITION"), ws=gm_ws())
    ctx.get_system()
    assert ctx.cached_role() == "DM"  # from StubClient campaign response
    ctx.ws.sio.push("campaign.role.changed", {"campaignId": CID, "userId": "u1", "role": new_role})
    assert ctx.ws.role == new_role
    assert ctx.cached_role() is None
    assert ctx._role is _SYSTEM_UNSET and ctx._system is _SYSTEM_UNSET


@pytest.mark.parametrize("payload,start_role,expected_role,should_invalidate", [
    ({"campaignId": CID, "previousGmId": "u2", "newGmId": "u1"}, "PLAYER", "GM", True),
    ({"campaignId": CID, "previousGmId": "u1", "newGmId": "u2"}, "GM", "PLAYER", True),
    ({"campaignId": CID, "previousGmId": "u2", "newGmId": "u3"}, "PLAYER", "PLAYER", True),
    ({"previousGmId": "u2", "newGmId": "u1"}, "PLAYER", "GM", True),
    ({"campaignId": "other-camp", "previousGmId": "u1", "newGmId": "u2"}, "GM", "GM", False),
])
def test_ws_campaign_gm_transferred_updates_role_and_cache(
    payload, start_role, expected_role, should_invalidate,
):
    # routes/campaigns.ts:1357-1362 (sole transfer event from CozyVTT v1.8.0+).
    ws = gm_ws()
    ws.role = start_role
    ctx = make_ctx(client=StubClient(system="FIFTH_EDITION"), ws=ws)
    ctx.get_system()
    assert ctx.cached_role() is not None

    ws.sio.push("campaign.gm.transferred", payload)

    assert ws.role == expected_role
    assert (ctx.cached_role() is None) is should_invalidate
    assert ws.poll()["events"][-1]["event"] == "campaign.gm.transferred"
    assert ws.poll()["events"][-1]["payload"] == payload


# ---------------------------------------------------------------------------
# 3. New WS broadcasts: campaign.settings.updated, gameSystem.changed, map.deleted
#    routes/campaigns.ts:468-580; routes/adminGameSystems.ts:450-480; routes/maps.ts:1315
# ---------------------------------------------------------------------------

def test_listen_events_includes_all_v182_broadcasts():
    assert len(LISTEN_EVENTS) == 24 and len(set(LISTEN_EVENTS)) == 24
    for event in ("campaign.gm.transferred", "campaign.settings.updated",
                  "gameSystem.changed", "map.deleted"):
        assert event in LISTEN_EVENTS


@pytest.mark.parametrize("event,payload", [
    ("campaign.settings.updated", {
        "campaignId": CID, "name": "Renamed", "description": None,
        "gameSystem": "HORROR_D100", "nested": ["a"],
    }),
    ("gameSystem.changed", {
        "campaignId": CID, "gameSystem": "my-custom-rpg", "change": "updated",
        "nested": ["b"],
    }),
    ("map.deleted", {"mapId": "m2", "nested": ["c"]}),
])
def test_ws_v182_broadcasts_buffered_with_deep_copy(event, payload):
    ws = gm_ws()
    ws.sio.push(event, payload)
    payload["nested"].append("mutated")
    polled = ws.poll()["events"][-1]
    assert polled["event"] == event
    assert polled["payload"]["nested"] != payload["nested"]
    assert ws.authenticated is True


@pytest.mark.parametrize("event,payload,should_invalidate", [
    ("campaign.settings.updated", {"campaignId": CID, "gameSystem": "FANTASY_D20"}, True),
    ("campaign.settings.updated", {"campaignId": "other-camp", "gameSystem": "FANTASY_D20"}, False),
    ("campaign.settings.updated", None, False),
    ("gameSystem.changed", {"campaignId": CID, "gameSystem": "my-custom-rpg", "change": "removed"}, True),
    ("gameSystem.changed", {"campaignId": "other-camp", "gameSystem": "my-custom-rpg", "change": "removed"}, False),
    ("gameSystem.changed", "unexpected", False),
    ("map.deleted", {"mapId": "m2"}, False),
])
def test_ws_settings_and_game_system_changed_cache_invalidation(event, payload, should_invalidate):
    ws = gm_ws()
    ctx = make_ctx(client=StubClient(system="FIFTH_EDITION"), ws=ws)
    ctx.get_system()
    assert ctx.cached_role() is not None and ctx._system == "FIFTH_EDITION"

    ws.sio.push(event, payload)

    if should_invalidate:
        assert ctx.cached_role() is None
        assert ctx._system is _SYSTEM_UNSET
        assert ctx._role is _SYSTEM_UNSET
    else:
        assert ctx.cached_role() is not None
        assert ctx._system == "FIFTH_EDITION"


# ---------------------------------------------------------------------------
# 4. campaign.access.revoked: left / not-member + authenticate refusal abort
#    websocket/utils.ts:254-295; websocket/events.ts:155-170
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("reason,message", [
    ("left", "You left this campaign."),
    ("not-member", "You are not a member of this campaign."),
])
def test_access_revoked_left_and_not_member_deauth_without_refresh(reason, message):
    # websocket/utils.ts:254-285: neither left nor not-member means signed-out.
    ws = gm_ws()
    ctx = make_ctx(client=StubClient(system="FIFTH_EDITION"), ws=ws)
    ctx.get_system()
    receipt = ws.emit("chat.message", {"content": "before", "type": "GM"})
    payload = {"campaignId": CID, "reason": reason, "message": message}

    ws.sio.push("campaign.access.revoked", payload)

    assert not ws.authenticated
    assert ws.role is None and ctx.cached_role() is None
    assert ws._failed is True and ws._refresh_needed is False
    assert ws.last_error == message
    events = ws.poll(since=receipt["since"])["events"]
    assert [(e["event"], e["payload"]) for e in events] == [
        ("campaign.access.revoked", payload),
        ("system.error", {"detail": payload, "generation": ws._generation}),
    ]
    with pytest.raises(RuntimeError, match="authentication is incomplete"):
        ws.emit("chat.message", {"content": "after", "type": "GM"}, wait_auth=0)


@pytest.mark.parametrize("reason", ["left", "not-member"])
def test_access_revoked_null_campaign_ignored_for_non_signout_reasons(reason):
    ws = gm_ws()
    ctx = make_ctx(ws=ws)
    ctx.get_system()
    ws.sio.push("campaign.access.revoked", {"campaignId": None, "reason": reason, "message": "Ignored"})
    assert ws.authenticated is True and ws.role == "GM" and ctx.cached_role() is not None
    assert not ws._failed and not ws._refresh_needed


@pytest.mark.parametrize("reason,message", [
    ("not-member", "You are not a member of this campaign."),
    ("campaign-deleted", "This campaign does not exist. It may have been deleted."),
    ("left", "You left this campaign."),
    ("removed", "You were removed from this campaign."),
])
def test_authenticate_join_refusal_via_access_revoked_aborts_start_immediately(reason, message):
    # websocket/events.ts:155-170 + websocket/utils.ts:274-295: refused authenticate
    # emits campaign.access.revoked instead of authenticated; start() must abort
    # cleanly instead of hanging until auth_timeout.
    class RefusingSIO(FakeSIO):
        def connect(self, url, headers=None, wait_timeout=None):
            super().connect(url, headers=headers, wait_timeout=wait_timeout)
            self.handlers["connected"]({"userId": "u1"})

        def emit(self, event, data):
            super().emit(event, data)
            if event == "authenticate":
                self.handlers["campaign.access.revoked"]({
                    "campaignId": data["campaignId"], "reason": reason, "message": message,
                })

    ws = WSListener(BASE, CID, lambda: "sid=ok", sio_factory=RefusingSIO,
                    auth_timeout=5.0, reconnect_backoff=(10.0,))
    started = time.monotonic()
    try:
        with pytest.raises(RuntimeError) as exc:
            ws.start(wait_timeout=5.0)
        elapsed = time.monotonic() - started
        assert elapsed < 1.5, f"start() hung instead of aborting on join refusal ({elapsed:.2f}s)"
        assert message in str(exc.value)
        assert not ws.authenticated
        assert ws._refresh_needed is False
        polled = ws.poll()
        names = [e["event"] for e in polled["events"]]
        assert "campaign.access.revoked" in names
        assert "system.error" in names
    finally:
        ws.stop()
    assert not ws._thread.is_alive()


# ---------------------------------------------------------------------------
# 5. auth.py: 403 Password Sign-In Off (terminal), 403 Pending Approval
#    (transient), and 503 with Retry-After (numeric + HTTP-date)
#    routes/auth.ts:165,362-389; services/auth.ts:193-198; middleware/restoreGate.ts:15
# ---------------------------------------------------------------------------

@responses.activate
def test_auth_403_password_sign_in_off_is_terminal_credentials_rejected():
    # routes/auth.ts:165,362-364
    clock = [100.0]
    body = {
        "error": "Password Sign-In Off",
        "message": "Signing in with a password is turned off on this server.",
    }
    responses.post(BASE + "/api/auth/login", status=403, json=body)
    auth = AuthManager(BASE, "gm@x.local", "pw", clock=lambda: clock[0])

    with pytest.raises(CredentialsRejected, match="Signing in with a password is turned off"):
        auth.login()

    for later in (100.0, 400.0, 99999.0):
        clock[0] = later
        with pytest.raises(CredentialsRejected):
            auth.login()
        with pytest.raises(CredentialsRejected):
            auth.relogin()
    assert len(responses.calls) == 1


@responses.activate
def test_server_get_ctx_blocks_permanently_on_403_password_sign_in_off(monkeypatch):
    monkeypatch.setattr(server, "_ctx", None)
    monkeypatch.setattr(server, "_ctx_error", None)
    monkeypatch.setattr(server, "_ctx_retry_at", 0.0)
    monkeypatch.setattr(server, "_ctx_login_rejected", False)
    clock = [100.0]
    monkeypatch.setattr(server.time, "monotonic", lambda: clock[0])

    failed = Mock()
    failed.auth = AuthManager(BASE, "gm@x.local", "pw", clock=lambda: clock[0])
    failed.close.side_effect = failed.auth.stop
    factory = Mock(return_value=failed)
    monkeypatch.setattr(server.Ctx, "from_env", factory)
    responses.post(BASE + "/api/auth/login", status=403, json={
        "error": "Password Sign-In Off",
        "message": "Signing in with a password is turned off on this server.",
    })

    with pytest.raises(RuntimeError, match="Signing in with a password is turned off"):
        server.get_ctx()
    for later in (300.0, 5000.0):
        clock[0] = later
        with pytest.raises(RuntimeError, match="initialization blocked"):
            server.get_ctx()
    assert factory.call_count == len(responses.calls) == 1


@responses.activate
def test_auth_403_pending_approval_stays_transient_with_cooldown():
    # routes/auth.ts:384-389: pending approval is transient, not terminal.
    clock = [100.0]
    responses.post(BASE + "/api/auth/login", status=403, json={
        "error": "Account Pending Approval",
        "message": "Your account is pending admin approval. Please contact an administrator.",
    })
    responses.post(BASE + "/api/auth/login", status=200, json={"user": {"id": "u1", "email": "gm@x.local"}})
    auth = AuthManager(BASE, "gm@x.local", "pw", clock=lambda: clock[0])

    with pytest.raises(AuthError) as exc:
        auth.login()
    assert not isinstance(exc.value, CredentialsRejected)
    assert "pending admin approval" in str(exc.value)

    with pytest.raises(AuthError, match="cooldown"):
        auth.login()
    assert len(responses.calls) == 1

    clock[0] += 181.0
    data = auth.login()
    assert data["user"]["id"] == "u1"
    assert len(responses.calls) == 2


@pytest.mark.parametrize("retry_after,expected_wait", [
    (None, 180.0),                           # No Retry-After header; keep >=180s minimum
    ("300", 300.0),                          # Longer than 180s min cooldown
    ("5", 180.0),                            # Shorter than 180s; keep >=180s minimum (services/auth.ts:195)
    ("Thu, 01 Jan 1970 00:31:40 GMT", 900.0),  # HTTP-date: 1900 - 1000 = 900s
])
@responses.activate
def test_auth_503_retry_after_extends_monotonic_cooldown(monkeypatch, retry_after, expected_wait):
    # services/auth.ts:193-198; middleware/restoreGate.ts:15
    clock = [100.0]
    monkeypatch.setattr("auth.time.time", lambda: 1000.0)
    msg = "The server is busy handling sign-ins. Try again in a moment."
    headers = {"Retry-After": retry_after} if retry_after is not None else {}
    responses.post(BASE + "/api/auth/login", status=503,
                   headers=headers,
                   json={"error": "Service Unavailable", "message": msg})
    responses.post(BASE + "/api/auth/login", status=200, json={"user": {"id": "u1"}})
    auth = AuthManager(BASE, "gm@x.local", "pw", clock=lambda: clock[0])

    with pytest.raises(AuthError) as exc:
        auth.login()
    assert not isinstance(exc.value, CredentialsRejected)
    assert "HTTP 503" in str(exc.value) and msg in str(exc.value)
    assert auth.login_cooldown_remaining() == pytest.approx(expected_wait, abs=1.0)

    clock[0] = 100.0 + expected_wait - 2.0
    with pytest.raises(AuthError, match="cooldown"):
        auth.login()
    assert len(responses.calls) == 1

    clock[0] = 100.0 + expected_wait + 1.0
    assert auth.login()["user"]["id"] == "u1"
    assert len(responses.calls) == 2


# ---------------------------------------------------------------------------
# 6. chat_send: GM default, DM/PLAYER, whisper recipientId, dedupe clientId
#    websocket/handlers/chat.ts:17-95; validators/chat.ts:21-62
# ---------------------------------------------------------------------------

def test_chat_send_default_gm_and_legacy_dm_and_player():
    ctx = make_ctx()
    tool = build_tools(ctx)["chat_send"]

    out_default = tool("The fog rolls in.")
    assert out_default["ok"] is True
    assert out_default["data"]["type"] == "GM"
    assert out_default["data"]["status"] == "pending"
    assert out_default["data"]["confirmed"] is False
    assert ctx.ws.emitted[-1] == ("chat.message", {"content": "The fog rolls in.", "type": "GM"})

    assert tool("Legacy narration", type="DM")["ok"] is True
    assert ctx.ws.emitted[-1] == ("chat.message", {"content": "Legacy narration", "type": "DM"})

    assert tool("In character", type="PLAYER")["ok"] is True
    assert ctx.ws.emitted[-1] == ("chat.message", {"content": "In character", "type": "PLAYER"})


@pytest.mark.parametrize("bad_type", ["WHISPER", "SPECTATOR", "gm", ""])
def test_chat_send_rejects_invalid_type_before_ws(bad_type):
    ctx = make_ctx()
    assert build_tools(ctx)["chat_send"]("hello", type=bad_type)["ok"] is False
    assert not ctx.ws.emitted


def test_chat_send_whisper_recipient_id_and_client_id_wire_fields():
    # websocket/handlers/chat.ts:89-95; validators/chat.ts:52-59
    ctx = make_ctx()
    tool = build_tools(ctx)["chat_send"]
    uid = "598a00ba-4c6b-4d80-a257-71b4c6749bd5"

    out_whisper = tool("Psst", recipient_id=f"  {uid}  ")
    assert out_whisper["ok"] is True
    assert out_whisper["data"]["recipientId"] == uid
    assert "clientId" not in out_whisper["data"]
    assert ctx.ws.emitted[-1] == ("chat.message", {"content": "Psst", "type": "GM", "recipientId": uid})

    cid = "msg_01-AZ_9"
    out_both = tool("Deduped whisper", recipient_id=uid, client_id=cid)
    assert out_both["ok"] is True
    assert out_both["data"]["recipientId"] == uid
    assert out_both["data"]["clientId"] == cid
    assert ctx.ws.emitted[-1] == ("chat.message", {
        "content": "Deduped whisper", "type": "GM", "recipientId": uid, "clientId": cid,
    })

    max_cid = "A" * 64
    assert tool("Max clientId", client_id=max_cid)["ok"] is True
    assert ctx.ws.emitted[-1][1]["clientId"] == max_cid


@pytest.mark.parametrize("kwargs", [
    {"recipient_id": ""},
    {"recipient_id": "   "},
    {"client_id": ""},
    {"client_id": " "},
    {"client_id": "has space"},
    {"client_id": "bad.dot"},
    {"client_id": "bad/slash"},
    {"client_id": "x" * 65},
])
def test_chat_send_rejects_bad_recipient_or_client_id_before_ws(kwargs):
    ctx = make_ctx()
    assert build_tools(ctx)["chat_send"]("hi", **kwargs)["ok"] is False
    assert not ctx.ws.emitted


# ---------------------------------------------------------------------------
# 7. character_temp_hp_set: bounds, validation, system gates, FastMCP schema
#    websocket/handlers/characters.ts:274-309; validators/characters.ts:44-60
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("temporary", [1, 15, 99999])
def test_character_temp_hp_set_valid_pending_receipt(temporary):
    ctx = make_ctx(client=StubClient(system="FIFTH_EDITION"))
    out = build_tools(ctx)["character_temp_hp_set"](CHAR_ID, temporary)
    assert out["ok"] is True
    data = out["data"]
    assert data["sent"] is True and data["confirmed"] is False and data["status"] == "pending"
    assert data["note"] == E_PENDING
    assert data["characterId"] == CHAR_ID and data["temporary"] == temporary
    assert ctx.ws.emitted == [("character.hp.temporary", {"characterId": CHAR_ID, "temporary": temporary})]


@pytest.mark.parametrize("character_id,temporary", [
    (CHAR_ID, 0),
    (CHAR_ID, -1),
    (CHAR_ID, 100000),
    (CHAR_ID, True),
    (CHAR_ID, False),
    (CHAR_ID, 1.5),
    (CHAR_ID, "5"),
    ("", 5),
    ("   ", 5),
])
def test_character_temp_hp_set_invalid_inputs_rejected_before_transport(character_id, temporary):
    ctx = make_ctx(client=StubClient(system="FIFTH_EDITION"))
    out = build_tools(ctx)["character_temp_hp_set"](character_id, temporary)
    assert out["ok"] is False
    assert not ctx.ws.emitted
    assert not ctx.client.calls


@pytest.mark.parametrize("system,allowed", [
    ("FIFTH_EDITION", True),
    ("FANTASY_D20", True),
    ("DND_5E", True),
    ("PATHFINDER_2E", True),
    ("my-custom-rpg", True),
    ("abc", True),
    ("a" * 40, True),
    ("HORROR_D100", False),
    ("CALL_OF_CTHULHU_7E", False),
    ("SHADOWRUN_6E", False),
    (None, False),
    ("ab", False),
    ("a" * 41, False),
    ("Bad_Case", False),
])
def test_character_temp_hp_set_system_gates(system, allowed):
    ctx = make_ctx(client=StubClient(system=system))
    out = build_tools(ctx)["character_temp_hp_set"](CHAR_ID, 10)
    assert out["ok"] is allowed
    if allowed:
        assert ctx.ws.emitted == [("character.hp.temporary", {"characterId": CHAR_ID, "temporary": 10})]
    else:
        assert not ctx.ws.emitted


def test_character_temp_hp_set_fastmcp_schema_bounds():
    async def run():
        mcp = FastMCP("v182-temp-hp")
        ctx = make_ctx(client=StubClient(system="FIFTH_EDITION"))
        register_all(mcp, lambda: ctx, "play")
        async with Client(mcp) as client:
            tools = {t.name: t for t in await client.list_tools()}
            prop = tools["character_temp_hp_set"].input_schema["properties"]["temporary"]
            assert prop["minimum"] == 1 and prop["maximum"] == 99999
            bad_zero = await client.call_tool("character_temp_hp_set", {"character_id": CHAR_ID, "temporary": 0}, raise_on_error=False)
            bad_high = await client.call_tool("character_temp_hp_set", {"character_id": CHAR_ID, "temporary": 100000}, raise_on_error=False)
            assert bad_zero.is_error and bad_high.is_error
            assert not ctx.ws.emitted
    asyncio.run(run())


# ---------------------------------------------------------------------------
# 8. saved_roll_create & saved_roll_update: character_name & purpose metadata
#    routes/campaignMacros.ts:68-152; validators/diceMacros.ts:129-151
# ---------------------------------------------------------------------------

@responses.activate
def test_saved_roll_create_metadata_trimming_and_blank_omission():
    responses.post(BASE + f"{CAMPAIGN}/macros", status=201, json={"macro": {"id": "m1"}})
    responses.post(BASE + f"{CAMPAIGN}/macros", status=201, json={"macro": {"id": "m2"}})
    tool = build_tools(http_ctx())["saved_roll_create"]

    max200 = "x" * 200
    assert tool(" Attack ", " 1d20+5 ", character_name="  Ada  ", purpose=f" {max200} ")["ok"] is True
    assert json.loads(responses.calls[0].request.body) == {
        "name": "Attack", "expression": "1d20+5", "characterName": "Ada", "purpose": max200,
    }

    assert tool("Plain", "1d6", character_name="   ", purpose="")["ok"] is True
    assert json.loads(responses.calls[1].request.body) == {"name": "Plain", "expression": "1d6"}


@responses.activate
def test_saved_roll_update_metadata_omit_clear_and_single_field():
    url = BASE + f"{CAMPAIGN}/macros/m1"
    for _ in range(4):
        responses.put(url, json={"macro": {"id": "m1"}})
    tool = build_tools(http_ctx())["saved_roll_update"]

    assert tool("m1", character_name="  New Hero  ")["ok"] is True
    assert json.loads(responses.calls[0].request.body) == {"characterName": "New Hero"}

    assert tool("m1", purpose="  Check  ")["ok"] is True
    assert json.loads(responses.calls[1].request.body) == {"purpose": "Check"}

    # Empty or whitespace string sends "" on wire to clear upstream; None omits.
    assert tool("m1", character_name="")["ok"] is True
    assert json.loads(responses.calls[2].request.body) == {"characterName": ""}

    assert tool("m1", purpose="   ")["ok"] is True
    assert json.loads(responses.calls[3].request.body) == {"purpose": ""}


@pytest.mark.parametrize("tool_name,kwargs", [
    ("saved_roll_create", {"name": "n", "expression": "1d20", "character_name": "x" * 201}),
    ("saved_roll_create", {"name": "n", "expression": "1d20", "purpose": "x" * 201}),
    ("saved_roll_update", {"macro_id": "m1"}),
    ("saved_roll_update", {"macro_id": "m1", "character_name": "x" * 201}),
    ("saved_roll_update", {"macro_id": "m1", "purpose": "x" * 201}),
])
def test_saved_roll_metadata_invalid_rejected_before_http(tool_name, kwargs):
    c = StubClient()
    assert build_tools(make_ctx(client=c))[tool_name](**kwargs)["ok"] is False
    assert not c.calls


# ---------------------------------------------------------------------------
# 9. token_add & token_place_creature: auto_place -> wire autoPlace
#    routes/maps.ts:1510-1513
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("auto_place", [False, True])
@responses.activate
def test_token_add_auto_place_wire_contract(auto_place):
    path = f"{CAMPAIGN}/maps/m1/tokens"
    responses.post(BASE + path, status=201, json={"token": {"id": "t1", "name": "Goblin 2", "position": {"x": 3, "y": 2}}})
    out = build_tools(http_ctx())["token_add"]("m1", "Goblin", "", 2, 2, auto_place=auto_place)
    assert out["ok"] is True
    body = json.loads(responses.calls[0].request.body)
    if auto_place:
        assert body["autoPlace"] is True
    else:
        assert "autoPlace" not in body


@pytest.mark.parametrize("auto_place", [False, True])
@responses.activate
def test_token_place_creature_auto_place_wire_contract(auto_place):
    responses.get(BASE + f"{CAMPAIGN}/creatures/cr1", json={"creature": {"name": "Orc", "imageUrl": "/img/orc.png"}})
    responses.post(BASE + f"{CAMPAIGN}/maps/m1/tokens", status=201, json={"token": {"id": "t1"}})
    out = build_tools(http_ctx())["token_place_creature"]("cr1", "m1", 1, 1, auto_place=auto_place)
    assert out["ok"] is True
    body = json.loads(responses.calls[-1].request.body)
    if auto_place:
        assert body["autoPlace"] is True
    else:
        assert "autoPlace" not in body


@pytest.mark.parametrize("bad_flag", [1, 0, "true", None])
def test_auto_place_rejects_non_bool_before_http(bad_flag):
    c = StubClient()
    tools = build_tools(make_ctx(client=c))
    assert tools["token_add"]("m1", "Goblin", "", 0, 0, auto_place=bad_flag)["ok"] is False
    assert tools["token_place_creature"]("cr1", "m1", 0, 0, auto_place=bad_flag)["ok"] is False
    assert not c.calls


# ---------------------------------------------------------------------------
# 10. session_manage(action="resume"): PUT /api/campaigns/{id}/resume
#     routes/campaigns.ts:2187-2240
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("action_arg", ["resume", "RESUME"])
@responses.activate
def test_session_manage_resume_single_put_without_campaign_lookup(action_arg):
    # routes/campaigns.ts:2192-2239: single PUT; no activeSession GET lookup.
    path = f"{CAMPAIGN}/resume"
    upstream = {
        "message": "Session resumed successfully",
        "session": {"id": "s1", "sessionNumber": 4, "startedAt": STAMP},
    }
    responses.put(BASE + path, json=upstream)
    ctx = http_ctx()
    out = build_tools(ctx)["session_manage"](action_arg)
    assert out == {"ok": True, "data": upstream}
    assert http_calls() == [("PUT", path)]
    assert not ctx.ws.emitted


@pytest.mark.parametrize("kwargs", [
    {"notes": "recap"},
    {"notes": ""},
    {"save_state": False},
])
def test_session_manage_resume_rejects_nondefault_end_options(kwargs):
    c = StubClient()
    assert build_tools(make_ctx(client=c))["session_manage"]("resume", **kwargs)["ok"] is False
    assert not c.calls


@pytest.mark.parametrize("message", [
    "There is no paused session to resume",
    "The session is not paused",
])
@responses.activate
def test_session_manage_resume_preserves_400_refusal(message):
    # routes/campaigns.ts:2203-2204
    path = f"{CAMPAIGN}/resume"
    upstream = {"error": "Bad Request", "message": message}
    responses.put(BASE + path, status=400, json=upstream)
    out = build_tools(http_ctx())["session_manage"]("resume")
    assert out == {"ok": False, "error": f"HTTP 400: {message}",
                   "data": {"status": 400, "upstream": upstream}}
    assert http_calls() == [("PUT", path)]


# ---------------------------------------------------------------------------
# 11. game_system_list & game_system_definition_get
#     routes/gameSystems.ts:68-121; client.py:107-108
# ---------------------------------------------------------------------------

@responses.activate
def test_game_system_list_success_and_old_server_404():
    # routes/gameSystems.ts:71-78
    upstream = {"systems": [
        {"id": "FIFTH_EDITION", "builtIn": True, "name": None, "version": None,
         "checksum": None, "licence": None, "description": None, "tint": None},
        {"id": "my-custom-rpg", "builtIn": False, "name": "My RPG", "version": "1.0.0",
         "checksum": "deadbeef", "licence": {"name": "MIT", "notice": None},
         "description": "Custom", "tint": "amber"},
    ]}
    responses.get(BASE + "/api/game-systems", json=upstream)
    ctx = http_ctx()
    assert build_tools(ctx)["game_system_list"]() == {"ok": True, "data": upstream}
    assert http_calls() == [("GET", "/api/game-systems")]
    assert not ctx.ws.emitted

    # Pre-1.8.0 catch-all 404 maps to E_OLD.
    catchall = {"error": "Not Found", "message": "The requested resource does not exist"}
    responses.get(BASE + "/api/game-systems", status=404, json=catchall)
    old_out = build_tools(ctx)["game_system_list"]()
    assert old_out == {"ok": False, "error": E_OLD, "data": {"status": 404, "upstream": catchall}}


@responses.activate
def test_game_system_definition_get_success_and_etag_304():
    # routes/gameSystems.ts:99-116
    path = "/api/game-systems/my-custom-rpg/definition"
    upstream = {"id": "my-custom-rpg", "checksum": "abc123", "definition": {"name": "My RPG", "version": "1.0.0"}}
    responses.get(BASE + path, json=upstream, headers={"ETag": '"abc123"'})
    ctx = http_ctx()
    out = build_tools(ctx)["game_system_definition_get"]("my-custom-rpg")
    assert out == {"ok": True, "data": upstream}
    assert "If-None-Match" not in responses.calls[0].request.headers
    assert not ctx.ws.emitted


@pytest.mark.parametrize("raw_tag,expected_header", [
    ("abc123", '"abc123"'),
    ("  abc123  ", '"abc123"'),
    ('"abc123"', '"abc123"'),
    ('W/"abc123"', 'W/"abc123"'),
    ("*", "*"),
])
@responses.activate
def test_game_system_definition_get_if_none_match_quoting_and_304(raw_tag, expected_header):
    # routes/gameSystems.ts:84-90,111-115; client.py:107-108
    path = "/api/game-systems/my-custom-rpg/definition"
    responses.get(BASE + path, status=304, body=b"", headers={"ETag": '"abc123"'})
    out = build_tools(http_ctx())["game_system_definition_get"]("my-custom-rpg", if_none_match=raw_tag)
    assert out == {"ok": True, "data": {"not_modified": True}}
    assert responses.calls[0].request.headers["If-None-Match"] == expected_header


@pytest.mark.parametrize("message,expected_error", [
    ("Game system not found", E_RESOURCE + "Game system not found"),
    ("The requested resource does not exist", E_OLD),
])
@responses.activate
def test_game_system_definition_get_404_distinction(message, expected_error):
    # routes/gameSystems.ts:37,108 vs server catch-all 404.
    path = "/api/game-systems/FIFTH_EDITION/definition"
    body = {"error": "Not Found", "message": message}
    responses.get(BASE + path, status=404, json=body)
    out = build_tools(http_ctx())["game_system_definition_get"]("FIFTH_EDITION")
    assert out == {"ok": False, "error": expected_error, "data": {"status": 404, "upstream": body}}
    assert http_calls() == [("GET", path)]


@pytest.mark.parametrize("kwargs", [
    {"system_id": "my-custom-rpg", "if_none_match": ""},
    {"system_id": "my-custom-rpg", "if_none_match": "   "},
    {"system_id": ""},
    {"system_id": "."},
    {"system_id": ".."},
])
def test_game_system_definition_get_rejects_blank_etag_or_relative_id(kwargs):
    c = StubClient()
    assert build_tools(make_ctx(client=c))["game_system_definition_get"](**kwargs)["ok"] is False
    assert not c.calls


@responses.activate
def test_game_system_definition_get_encodes_traversal_system_id():
    encoded = "/api/game-systems/a%2F..%2Fb/definition"
    victim = "/api/game-systems/b/definition"
    responses.get(BASE + encoded, status=404, json={"error": "Not Found", "message": "Game system not found"})
    responses.get(BASE + victim, json={"id": "b", "checksum": "x", "definition": {}})
    out = build_tools(http_ctx())["game_system_definition_get"]("a/../b")
    assert out["ok"] is False
    assert responses.calls[0].request.url == BASE + encoded


# ---------------------------------------------------------------------------
# 12. campaign_transfer_dm -> canonical PUT /api/campaigns/{id}/gm
#     routes/campaigns.ts:1357-1392
# ---------------------------------------------------------------------------

@responses.activate
def test_campaign_transfer_dm_uses_canonical_gm_endpoint_and_invalidates_cache():
    responses.get(BASE + CAMPAIGN, json={"campaign": {"gameSystem": "FIFTH_EDITION", "userRole": "GM"}})
    responses.put(BASE + f"{CAMPAIGN}/gm", json={"message": "GM role transferred successfully"})
    ctx = http_ctx()
    assert ctx.get_system() == "FIFTH_EDITION" and ctx.cached_role() == "GM"

    out = build_tools(ctx)["campaign_transfer_dm"]("u2")
    assert out == {"ok": True, "data": {"message": "GM role transferred successfully"}}
    assert http_calls() == [("GET", CAMPAIGN), ("PUT", f"{CAMPAIGN}/gm")]
    assert json.loads(responses.calls[1].request.body) == {"userId": "u2"}
    assert ctx.cached_role() is None and ctx._system is _SYSTEM_UNSET
    assert not ctx.ws.emitted


@pytest.mark.parametrize("status,message", [
    (403, "Only the campaign GM or owner can transfer the GM role"),
    (404, "Target user is not a member of this campaign"),
])
@responses.activate
def test_campaign_transfer_dm_preserves_403_404_without_dm_fallback(status, message):
    upstream = {"error": "Forbidden" if status == 403 else "Not Found", "message": message}
    responses.put(BASE + f"{CAMPAIGN}/gm", status=status, json=upstream)
    ctx = http_ctx()
    out = build_tools(ctx)["campaign_transfer_dm"]("u2")
    assert out["ok"] is False
    assert out["data"] == {"status": status, "upstream": upstream}
    assert message in out["error"]
    assert http_calls() == [("PUT", f"{CAMPAIGN}/gm")]


# ---------------------------------------------------------------------------
# 13. character_update: 409 GAME_SYSTEM_CHANGED & 503 unloaded package
#     routes/characters.ts:75,1053; services/gameSystemAccess.ts:61-65
# ---------------------------------------------------------------------------

@responses.activate
def test_character_update_preserves_409_game_system_changed_without_retry():
    # services/gameSystemAccess.ts:61-65; routes/characters.ts:1053
    conflict = {
        "error": "Conflict",
        "code": "GAME_SYSTEM_CHANGED",
        "message": "This game system was updated while your change was being saved. Nothing was saved. Try again.",
    }
    path = f"/api/characters/{CHAR_ID}"
    responses.get(BASE + path, json={"character": {"id": CHAR_ID, "data": {"hp": {"current": 5}}, "updatedAt": STAMP}})
    responses.put(BASE + path, status=409, json=conflict)
    out = build_tools(http_ctx())["character_update"](CHAR_ID, {"data": {"hp": {"current": 4}}})
    assert out == {"ok": False, "error": f"HTTP 409: {conflict['message']}",
                   "data": {"status": 409, "upstream": conflict}}
    assert http_calls() == [("GET", path), ("PUT", path)]


@pytest.mark.parametrize("fail_on", ["GET", "PUT"])
@responses.activate
def test_character_update_preserves_503_unloaded_package_without_retry(fail_on):
    # routes/characters.ts:75; game-systems/index.ts:64
    unavailable = {
        "error": "Service Unavailable",
        "message": "This game system is not available on this server right now.",
    }
    path = f"/api/characters/{CHAR_ID}"
    if fail_on == "GET":
        responses.get(BASE + path, status=503, json=unavailable)
    else:
        responses.get(BASE + path, json={"character": {"id": CHAR_ID, "data": {}, "updatedAt": STAMP}})
        responses.put(BASE + path, status=503, json=unavailable)
    out = build_tools(http_ctx())["character_update"](CHAR_ID, {"name": "Updated"})
    assert out == {"ok": False, "error": f"HTTP 503: {unavailable['message']}",
                   "data": {"status": 503, "upstream": unavailable}}
    assert http_calls() == ([("GET", path)] if fail_on == "GET" else [("GET", path), ("PUT", path)])


# ---------------------------------------------------------------------------
# 14. character_validate: flexible 200 & unloaded package 503
#     routes/characters.ts:593-656; game-systems/index.ts:64
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("upstream", [
    {"isValid": True},
    {"isValid": False, "errors": [{"path": "sections.0.title", "message": "Required", "code": "invalid_type"}]},
])
@responses.activate
def test_character_validate_flexible_200_stays_unreliable(upstream):
    # routes/characters.ts:639-655: flexible sheets are now validated (200),
    # while the bridge keeps validation_reliable=False for unversioned servers.
    path = f"/api/characters/{CHAR_ID}/validate"
    responses.get(BASE + path, json=upstream)
    out = build_tools(http_ctx())["character_validate"](CHAR_ID)
    assert out["ok"] is True
    for key, val in upstream.items():
        assert out["data"][key] == val
    assert out["data"]["validation_reliable"] is False
    assert "v1.5.0" in out["data"]["validation_note"]
    assert http_calls() == [("GET", path)]


@responses.activate
def test_character_validate_503_unloaded_package_preserved():
    # routes/characters.ts:631,75
    unavailable = {
        "error": "Service Unavailable",
        "message": "This game system is not available on this server right now.",
    }
    path = f"/api/characters/{CHAR_ID}/validate"
    responses.get(BASE + path, status=503, json=unavailable)
    out = build_tools(http_ctx())["character_validate"](CHAR_ID)
    assert out == {"ok": False, "error": f"HTTP 503: {unavailable['message']}",
                   "data": {"status": 503, "upstream": unavailable}}
    assert http_calls() == [("GET", path)]

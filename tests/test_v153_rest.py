"""Focused response contracts from CozyVTT v1.5.3; no live verification.

Source anchors below are relative to backend/src at upstream revision
1dd6bccd536afe1defc48dfc42378653e86d6343 (tag v1.5.3):
https://github.com/CheekyChinchilla/CozyVTT/tree/1dd6bccd536afe1defc48dfc42378653e86d6343/backend/src
"""
import copy
import json
from unittest.mock import patch

import pytest
import responses

from test_contracts import http_ctx
from test_cozyvtt import BASE, CID, build_tools
from tools import E_OLD, E_RESOURCE


CAMPAIGN = f"/api/campaigns/{CID}"
DOCUMENT = "6d452c88-ffba-44ad-af06-51806b51b4b3"
MAP = "59bd31d4-04cc-419d-8c13-91101e73e12a"
TOKEN = "598a00ba-4c6b-4d80-a257-71b4c6749bd5"
CHARACTER = "1b268f83-784e-4ef6-97ea-ea46aebbe636"
TOKEN_PATH = f"{CAMPAIGN}/maps/{MAP}/tokens/{TOKEN}"
CHARACTER_PATH = f"/api/characters/{CHARACTER}"
STAMP = "2026-10-18T04:05:00.123Z"


def calls():
    return [(call.request.method, call.request.path_url.split("?")[0])
            for call in responses.calls]


@pytest.mark.parametrize("retry_status", [200, 401])
@responses.activate
def test_expired_business_session_relogs_once_and_preserves_second_refusal(retry_status):
    # middleware/auth.ts:21-32; services/signedIn.ts:27-30. This is a
    # business-route 401, distinct from a rejected password at /auth/login.
    expired = {
        "error": "Unauthorized", "code": "SIGN_IN_EXPIRED",
        "message": "Your sign-in has reached its 30-day limit. Sign in again.",
    }
    path = f"{CAMPAIGN}/maps"
    responses.get(BASE + path, status=401, json=expired)
    responses.post(BASE + "/api/auth/login", json={
        "message": "Login successful", "user": {"id": "u1", "platformRole": "USER"},
        "mustChangePassword": False,
    })
    responses.get(BASE + path, status=retry_status,
                  json={"maps": []} if retry_status == 200 else expired)
    ctx = http_ctx()
    with patch.object(ctx.client.auth, "relogin", wraps=ctx.client.auth.relogin) as relogin:
        result = build_tools(ctx)["map_list"]()
    relogin.assert_called_once_with()
    assert calls() == [("GET", path), ("POST", "/api/auth/login"), ("GET", path)]
    if retry_status == 200:
        assert result == {"ok": True, "data": {"maps": []}}
    else:
        assert result == {"ok": False, "error": f"HTTP 401: {expired['message']}",
                          "data": {"status": 401, "upstream": expired}}


@responses.activate
def test_admin_mfa_enrolment_refusal_keeps_code_without_relogin():
    # middleware/adminMfa.ts:75-80: a 403 policy refusal is not session expiry.
    refusal = {
        "error": "MFA Required", "code": "MFA_ENROLMENT_REQUIRED",
        "message": "Administrator accounts must use two-factor authentication. Set it up to continue.",
    }
    path = f"{CAMPAIGN}/maps"
    responses.get(BASE + path, status=403, json=refusal)
    ctx = http_ctx()
    with patch.object(ctx.client.auth, "relogin", wraps=ctx.client.auth.relogin) as relogin:
        result = build_tools(ctx)["map_list"]()
    relogin.assert_not_called()
    assert result == {"ok": False, "error": f"HTTP 403: {refusal['message']}",
                      "data": {"status": 403, "upstream": refusal}}
    assert calls() == [("GET", path)]


@pytest.mark.parametrize("allowed", [False, True])
@responses.activate
def test_document_permission_metadata_is_passed_through(allowed):
    # routes/assets.ts:295-310 adds canChange; campaignDocuments.ts:84-91
    # adds canEdit. Their policy is services/permissions.ts:687-712.
    asset = {
        "id": DOCUMENT, "name": "Handout", "type": "DOCUMENT", "scope": "GLOBAL",
        "mimeType": "text/plain", "uploadedById": None, "uploadedBy": None,
        "canChange": allowed,
    }
    library = {"assets": [asset],
               "pagination": {"page": 1, "limit": 50, "total": 1, "totalPages": 1}}
    campaign = {"documents": [{"id": DOCUMENT, "name": "Handout",
                               "shared": True, "canEdit": allowed, "uploadedBy": None}]}
    responses.get(BASE + "/api/assets", json=library)
    responses.get(BASE + f"{CAMPAIGN}/documents", json=campaign)
    ctx = http_ctx()
    tools = build_tools(ctx)
    assert tools["document_list"](scope="GLOBAL") == {"ok": True, "data": library}
    assert tools["campaign_document_list"]() == {"ok": True, "data": campaign}
    assert calls() == [("GET", "/api/assets"), ("GET", f"{CAMPAIGN}/documents")]
    assert not ctx.ws.emitted


@responses.activate
def test_denied_document_edit_is_resource_404_and_never_an_upgrade_fallback():
    # routes/assets.ts:865-874 deliberately conceals forbidden edits as 404.
    # Contrast the old-instance catch-all; do not turn a denial into a retry.
    path = f"/api/assets/documents/{DOCUMENT}/content"
    denied = {"error": "Not Found", "message": "Document not found"}
    responses.put(BASE + path, status=404, json=denied)
    result = build_tools(http_ctx())["document_update"](DOCUMENT, "Revised handout")
    assert result == {"ok": False, "error": E_RESOURCE + denied["message"],
                      "data": {"status": 404, "upstream": denied}}
    assert E_OLD not in result["error"]
    assert calls() == [("PUT", path)]


@responses.activate
def test_token_move_preserves_server_clamp_and_sends_original_coordinates():
    # validators/tokens.ts:80-83; utils/mapTokens.ts:42-50 clamps the whole
    # footprint. routes/maps.ts:1618-1621 and 1721-1725 return token plus map.
    token = {"id": TOKEN, "name": "Large token", "position": {"x": 8, "y": 7},
             "size": {"width": 2, "height": 3}, "characterId": None,
             "controlledBy": None, "visible": True, "layer": "token"}
    upstream = {"message": "Token updated successfully", "token": token,
                "map": {"id": MAP, "width": 10, "height": 10, "tokens": [token]}}
    responses.get(BASE + CAMPAIGN, json={"campaign": {"userRole": "DM"}})
    responses.put(BASE + TOKEN_PATH, json=upstream)
    ctx = http_ctx()
    result = build_tools(ctx)["token_move"](MAP, TOKEN, 9, 9)
    assert result["ok"]
    assert {key: result["data"][key] for key in upstream} == upstream
    assert result["data"]["persisted"] is True
    assert result["data"]["broadcast_confirmed"] is False
    assert json.loads(responses.calls[-1].request.body) == {"position": {"x": 9, "y": 9}}
    assert calls() == [("GET", CAMPAIGN), ("PUT", TOKEN_PATH)]
    assert not ctx.ws.emitted


@responses.activate
def test_fractional_token_position_retains_actual_validation_error_shape():
    # validators/tokens.ts:80-83,146-151; routes/maps.ts:1604-1606. This route
    # returns message only, not the validationErrors array used by sheets.
    refusal = {"error": "Validation Error",
               "message": "Invalid token position (x): must be a whole number of squares"}
    responses.get(BASE + CAMPAIGN, json={"campaign": {"userRole": "DM"}})
    responses.put(BASE + TOKEN_PATH, status=400, json=refusal)
    result = build_tools(http_ctx())["token_move"](MAP, TOKEN, 2.5, 3)
    assert result == {"ok": False, "error": f"HTTP 400: {refusal['message']}",
                      "data": {"status": 400, "upstream": refusal}}
    assert json.loads(responses.calls[-1].request.body) == {"position": {"x": 2.5, "y": 3}}
    assert calls() == [("GET", CAMPAIGN), ("PUT", TOKEN_PATH)]


def investigator():
    # validators/game-systems/callOfCthulhu7e.schema.ts:333-360: minimal core
    # identity plus one public field; notes is omitted for a non-Keeper reader.
    return {"id": CHARACTER, "gameSystem": "CALL_OF_CTHULHU_7E", "updatedAt": STAMP,
            "data": {"investigatorName": "Casey", "occupation": "Reporter", "era": "1920s",
                     "characteristics": {name: {"regular": 50, "half": 25, "fifth": 10}
                                         for name in ("STR", "CON", "SIZ", "DEX", "APP", "INT", "POW", "EDU")},
                     "residence": "Arkham"}}


@responses.activate
def test_coc_patch_preserves_redaction_and_exact_occ_timestamp():
    # utils/keeperNotes.ts:55-63 omits notes for non-Keepers;
    # routes/characters.ts:653-658 preserves hidden notes on the server.
    # This proves the bridge does not invent/reinsert them, not server privacy.
    current = investigator()
    updated = copy.deepcopy(current)
    updated["data"]["occupation"] = "Detective"
    updated["updatedAt"] = "2026-10-18T04:06:00.123Z"
    responses.get(BASE + CHARACTER_PATH, json={"character": current})
    responses.put(BASE + CHARACTER_PATH, json={"character": updated})
    patch_data = {"data": {"occupation": "Detective"}}
    result = build_tools(http_ctx())["character_update"](CHARACTER, patch_data)
    sent = json.loads(responses.calls[-1].request.body)
    assert sent == {"updatedAt": STAMP, "data": updated["data"]}
    assert "notes" not in sent["data"]
    assert patch_data == {"data": {"occupation": "Detective"}}
    assert current["data"]["occupation"] == "Reporter"
    assert result == {"ok": True, "data": {"character": updated}}
    assert calls() == [("GET", CHARACTER_PATH), ("PUT", CHARACTER_PATH)]


@responses.activate
def test_character_validation_errors_survive_without_retry_or_truncation():
    # routes/characters.ts:621-630; validators/game-systems/sheetText.ts:14-17 supplies
    # this exact name-limit message and Zod issue code is passed through.
    refusal = {"error": "Validation Error", "message": "Character data does not match game system schema",
               "validationErrors": [{"path": "investigatorName",
                                     "message": "A character's name can be at most 200 characters",
                                     "code": "too_big"}]}
    responses.get(BASE + CHARACTER_PATH, json={"character": investigator()})
    responses.put(BASE + CHARACTER_PATH, status=400, json=refusal)
    oversized = "C" * 201
    result = build_tools(http_ctx())["character_update"](CHARACTER, {"data": {"investigatorName": oversized}})
    assert result == {"ok": False, "error": f"HTTP 400: {refusal['message']}",
                      "data": {"status": 400, "upstream": refusal}}
    sent = json.loads(responses.calls[-1].request.body)
    assert sent["data"]["investigatorName"] == oversized and sent["updatedAt"] == STAMP
    assert calls() == [("GET", CHARACTER_PATH), ("PUT", CHARACTER_PATH)]

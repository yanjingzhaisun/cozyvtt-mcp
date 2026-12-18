"""Resource IDs cannot redirect HTTP operations through path normalization."""
import pytest
import responses

from test_contracts import http_ctx
from test_cozyvtt import BASE, CID, build_tools


CASES = [
    "character_get", "character_validate", "character_update", "character_create",
    "map_switch", "token_add", "token_move_map", "token_move_token",
    "creature_lookup", "creature_destination", "session_manage",
    "game_system_definition_get",
]
C = f"/api/campaigns/{CID}"


def operation(case, identifier):
    """Install valid prerequisite responses; return the actual tool and path under test."""
    if case == "character_get":
        return case, {"character_id": identifier}, "GET", "/api/characters/{id}", []
    if case == "character_validate":
        return case, {"character_id": identifier}, "GET", "/api/characters/{id}/validate", []
    if case == "character_update":
        return case, {"character_id": identifier, "data": {"data": {"notes": "new"}}}, "GET", "/api/characters/{id}", []
    if case == "character_create":
        responses.post(BASE + "/api/characters", json={"character": {"id": identifier}}, status=201)
        responses.get(BASE + C + "/characters", json={"roster": []})
        return case, {"name": "New"}, "POST", "/api/characters/{id}/assign", ["POST", "GET"]
    if case == "map_switch":
        return case, {"map_id": identifier}, "PUT", C + "/maps/{id}/set-current", []
    if case == "token_add":
        return case, {"map_id": identifier, "name": "Token", "image_url": "", "x": 1, "y": 2}, "POST", C + "/maps/{id}/tokens", []
    if case.startswith("token_move_"):
        responses.get(BASE + C, json={"campaign": {"id": CID, "userRole": "DM"}})
        args = {"map_id": "map-1", "token_id": "token-1", "x": 1, "y": 2}
        if case == "token_move_map":
            args["map_id"] = identifier
            template = C + "/maps/{id}/tokens/token-1"
        else:
            args["token_id"] = identifier
            template = C + "/maps/map-1/tokens/{id}"
        return "token_move", args, "PUT", template, ["GET"]
    if case == "creature_lookup":
        return "token_place_creature", {"creature_id": identifier, "map_id": "map-1", "x": 1, "y": 2}, "GET", C + "/creatures/{id}", []
    if case == "creature_destination":
        responses.get(BASE + C + "/creatures/creature-1", json={"creature": {"name": "Creature", "imageUrl": "/image.png"}})
        return "token_place_creature", {"creature_id": "creature-1", "map_id": identifier, "x": 1, "y": 2}, "POST", C + "/maps/{id}/tokens", ["GET"]
    if case == "game_system_definition_get":
        return case, {"system_id": identifier}, "GET", "/api/game-systems/{id}/definition", []
    responses.get(BASE + C, json={"campaign": {"id": CID, "activeSession": {"id": identifier}}})
    return "session_manage", {"action": "end"}, "PUT", C + "/sessions/{id}/end", ["GET"]


@pytest.mark.parametrize("case", CASES)
@responses.activate
def test_path_traversal_id_cannot_target_another_resource(case):
    tool_name, args, method, template, prerequisites = operation(case, "unrelated/../victim")
    encoded_path = template.format(id="unrelated%2F..%2Fvictim")
    victim_path = template.format(id="victim")
    responses.add(method, BASE + encoded_path, status=404, json={"message": "Resource not found"})
    # These successful routes expose accidental normalization; a rejected mock
    # must not masquerade as a bridge refusal to write the wrong resource.
    responses.add(method, BASE + victim_path, json={
        "character": {"id": "victim", "data": {"notes": "old"}},
        "creature": {"name": "Victim", "imageUrl": "/image.png"},
        "isValid": True,
    })
    if case == "character_update":
        responses.put(BASE + victim_path, json={"character": {"id": "victim"}})
    if case == "creature_lookup":
        responses.post(BASE + C + "/maps/map-1/tokens", json={"token": {"id": "wrong-token"}})
    ctx = http_ctx()

    result = build_tools(ctx)[tool_name](**args)

    assert not result["ok"]
    assert [call.request.method for call in responses.calls] == prerequisites + [method]
    assert responses.calls[-1].request.url == BASE + encoded_path
    assert all(call.request.url != BASE + victim_path for call in responses.calls)
    assert ctx.ws.emitted == []
    if case == "character_create":
        assert result["data"]["created"] is True
        assert result["data"]["assigned"] is False
        assert result["data"]["character"]["id"] == "unrelated/../victim"


@pytest.mark.parametrize("identifier", [".", ".."])
@pytest.mark.parametrize("case", CASES)
@responses.activate
def test_relative_segment_id_is_rejected_before_dependent_request(case, identifier):
    tool_name, args, _, _, prerequisites = operation(case, identifier)
    ctx = http_ctx()

    result = build_tools(ctx)[tool_name](**args)

    assert not result["ok"]
    assert "relative path" in result["error"]
    assert [call.request.method for call in responses.calls] == prerequisites
    assert ctx.ws.emitted == []

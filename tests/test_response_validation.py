"""Reject malformed business responses without treating transport success as a write receipt."""
import pytest
import responses

from client import ApiError, CozyClient
from test_contracts import http_ctx
from test_cozyvtt import BASE, CID, build_tools, make_auth


@pytest.mark.parametrize("body,content_type", [
    ("<html>Frontend fallback</html>", "text/html"),
    ("", "application/json"),
    ("null", "application/json"),
    ("[]", "application/json"),
    ("{broken", "application/json"),
])
@pytest.mark.parametrize("tool_name", ["document_update", "map_switch"])
@responses.activate
def test_malformed_write_response_never_reports_success_or_broadcasts(tool_name, body, content_type):
    ctx = http_ctx()
    if tool_name == "document_update":
        path = "/api/assets/documents/doc-1/content"
        args = ("doc-1", "replacement notes")
    else:
        path = f"/api/campaigns/{CID}/maps/map-1/set-current"
        args = ("map-1",)
    responses.put(BASE + path, body=body, content_type=content_type, status=200)

    result = build_tools(ctx)[tool_name](*args)

    assert not result["ok"]
    assert result["data"]["status"] == 200
    assert result["data"]["upstream"]["code"] == "INVALID_RESPONSE"
    assert "unconfirmed" in result["error"]
    assert "replacement notes" not in result["error"]
    assert "Frontend fallback" not in result["error"]
    assert len(responses.calls) == 1
    assert ctx.ws.emitted == []


@responses.activate
def test_malformed_business_read_is_not_verified_json():
    responses.get(BASE + "/api/assets", body="[]", content_type="application/json")
    with pytest.raises(ApiError) as exc:
        CozyClient(BASE, make_auth()).get("/api/assets")
    assert exc.value.status == 200
    assert exc.value.details["code"] == "INVALID_RESPONSE"


@pytest.mark.parametrize("body,content_type", [
    ("<html>Frontend fallback</html>", "text/html"),
    ("", "text/plain"),
])
@responses.activate
def test_health_reachability_retains_non_json_exception(body, content_type):
    responses.get(BASE + "/health", body=body, content_type=content_type)
    result = CozyClient(BASE, make_auth()).get("/health")
    assert result == ({"_raw": body} if body else {})


@responses.activate
def test_explicit_no_content_status_retains_empty_response():
    responses.delete(BASE + "/api/assets/doc-1", status=204)
    assert CozyClient(BASE, make_auth()).delete("/api/assets/doc-1") == {}


@responses.activate
def test_valid_json_object_response_is_unchanged():
    payload = {"asset": {"id": "doc-1"}, "unknown": {"preserve": True}}
    responses.put(BASE + "/api/assets/documents/doc-1/content", json=payload)
    assert CozyClient(BASE, make_auth()).put(
        "/api/assets/documents/doc-1/content", {"content": "notes"}
    ) == payload

"""Concurrent initialization and real stdio lifecycle; all upstream interactions are offline."""
import asyncio
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

import pytest
import responses

import server
from auth import AuthManager


@pytest.fixture
def fresh_server(monkeypatch):
    monkeypatch.setattr(server, "_ctx", None)
    monkeypatch.setattr(server, "_ctx_error", None)
    monkeypatch.setattr(server, "_ctx_retry_at", 0.0)
    monkeypatch.setattr(server, "_ctx_login_rejected", False, raising=False)
    return server


def fake_context():
    ctx = Mock()
    ctx.campaign_id = "offline"
    ctx.client.get.return_value = {"campaign": {"id": "offline"}}
    ctx.auth.login_cooldown_remaining.return_value = 0.0
    return ctx


def test_concurrent_first_calls_initialize_once(fresh_server, monkeypatch):
    ctx = fake_context()
    entered = threading.Event()
    release = threading.Event()
    def login():
        entered.set()
        assert release.wait(2)
    ctx.auth.login.side_effect = login
    factory = Mock(return_value=ctx)
    monkeypatch.setattr(server.Ctx, "from_env", factory)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(server.get_ctx)
        assert entered.wait(2)
        second = pool.submit(server.get_ctx)
        release.set()
        assert first.result(2) is second.result(2) is ctx
    assert factory.call_count == 1
    ctx.auth.login.assert_called_once()
    ctx.auth.start_keepalive.assert_called_once()
    ctx.ensure_ws.assert_not_called()  # The first REST call does not depend on WS


def test_initialization_failure_cleans_up_and_recovers(fresh_server, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(server.time, "monotonic", lambda: clock[0])
    failed = fake_context()
    failed.auth.login.side_effect = RuntimeError("temporary outage")
    ready = fake_context()
    factory = Mock(side_effect=[failed, ready])
    monkeypatch.setattr(server.Ctx, "from_env", factory)
    with pytest.raises(RuntimeError, match="temporary outage"):
        server.get_ctx()
    failed.close.assert_called_once()
    with pytest.raises(RuntimeError, match="cooldown"):
        server.get_ctx()
    assert factory.call_count == 1
    clock[0] += server.INIT_RETRY_INTERVAL + 1
    assert server.get_ctx() is ready
    assert server._ctx_error is None


@responses.activate
@pytest.mark.parametrize("retry_after", ["900", "Thu, 01 Jan 1970 00:31:40 GMT"])
def test_initialization_preserves_login_retry_after(fresh_server, monkeypatch, retry_after):
    clock = [100.0]
    monkeypatch.setattr(server.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(server.time, "time", lambda: 1000.0)
    failed = fake_context()
    failed.auth = AuthManager("http://test.local", "dm@invalid", "dummy", clock=lambda: clock[0])
    failed.close.side_effect = failed.auth.stop
    ready = fake_context()
    factory = Mock(side_effect=[failed, ready])
    monkeypatch.setattr(server.Ctx, "from_env", factory)
    responses.post("http://test.local/api/auth/login", status=429,
                   headers={"Retry-After": retry_after})
    with pytest.raises(RuntimeError, match="rate limited"):
        server.get_ctx()
    failed.close.assert_called_once()
    # A new AuthManager must not bypass the failed manager's 900-second deadline.
    clock[0] += 181
    with pytest.raises(RuntimeError, match="cooldown"):
        server.get_ctx()
    assert factory.call_count == 1
    assert len(responses.calls) == 1
    clock[0] = 1001.0
    assert server.get_ctx() is ready


@responses.activate
def test_rejected_startup_credentials_never_construct_another_context(fresh_server, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(server.time, "monotonic", lambda: clock[0])
    failed = fake_context()
    failed.auth = AuthManager("http://test.local", "dm@invalid", "dummy", clock=lambda: clock[0])
    failed.close.side_effect = failed.auth.stop
    factory = Mock(return_value=failed)
    monkeypatch.setattr(server.Ctx, "from_env", factory)
    responses.post("http://test.local/api/auth/login", status=401,
                   json={"message": "Invalid email or password"})
    with pytest.raises(RuntimeError, match="Invalid email or password"):
        server.get_ctx()
    for later in [281.0, 3700.0, 90000.0]:
        clock[0] = later
        with pytest.raises(RuntimeError):
            server.get_ctx()
    assert factory.call_count == len(responses.calls) == 1
    failed.close.assert_called_once()


def test_lifespan_closes_context(fresh_server, monkeypatch):
    ctx = fake_context()
    monkeypatch.setattr(server, "_ctx", ctx)
    async def run():
        async with server.lifespan(server.mcp):
            pass
    asyncio.run(run())
    ctx.close.assert_called_once()
    assert server._ctx is None


def test_stdio_list_and_validation_without_live_campaign(tmp_path):
    from fastmcp import Client
    from fastmcp.client.transports import StdioTransport
    root = Path(__file__).resolve().parent.parent
    # Disable networking in the subprocess too; tool listing and argument validation must not connect upstream.
    bootstrap = (
        "import socket,runpy; "
        "socket.socket.connect=socket.create_connection=lambda *a,**k: (_ for _ in ()).throw(RuntimeError('network disabled')); "
        f"runpy.run_path({str(root / 'server.py')!r},run_name='__main__')"
    )
    async def run():
        transport = StdioTransport(
            command=sys.executable, args=["-c", bootstrap], cwd=str(root), keep_alive=False,
            env={"COZYVTT_EMAIL": "", "COZYVTT_PASSWORD": "", "COZYVTT_CAMPAIGN_ID": ""},
            log_file=tmp_path / "stdio.stderr",
        )
        async with Client(transport) as client:
            tools = await client.list_tools()
            assert len(tools) == 41
            invalid = await client.call_tool("token_move", {}, raise_on_error=False)
            assert invalid.is_error
            missing_env = await client.call_tool("chat_read", {})
            assert missing_env.data["ok"] is False
            assert "Missing" in missing_env.data["error"]
    asyncio.run(asyncio.wait_for(run(), timeout=15))

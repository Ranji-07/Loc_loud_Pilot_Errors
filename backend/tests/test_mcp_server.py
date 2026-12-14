import json

from fastapi.testclient import TestClient

from localpilot import mcp_server
from localpilot.mcp_server import Layer, handle

from .conftest import HEADERS
from .test_agents import agent_client  # noqa: F401
from .test_prompt_refinement import mock_model
from .test_workspace import project, workspace_client  # noqa: F401


def layer_for(c, root):
    layer = Layer("http://testserver", str(root))
    layer.http = TestClient(c.app, base_url="http://testserver/api/v1", headers=mcp_server.HEADERS)
    return layer


def call(layer, name, **args):
    reply = handle(layer, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
    return reply["result"]["content"][0]["text"], reply["result"]["isError"]


def test_protocol_handshake_and_tool_list(workspace_client):
    c, root = workspace_client
    layer = layer_for(c, root)
    init = handle(layer, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})
    assert init["result"]["protocolVersion"] == "2025-03-26" and "tools" in init["result"]["capabilities"]
    assert handle(layer, {"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    names = {t["name"] for t in handle(layer, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]}
    assert names == set(mcp_server.SCHEMAS)
    assert handle(layer, {"jsonrpc": "2.0", "id": 3, "method": "nope"})["error"]["code"] == -32601


def test_reports_decisions_and_briefs_are_shared_and_short(workspace_client):
    c, root = workspace_client
    project(c, root)
    layer = layer_for(c, root)
    assert call(layer, "team_status")[0] == "No role has reported yet."
    call(layer, "save_decision", title="DB", content="Keep SQLite")
    assert "Keep SQLite" in call(layer, "decisions")[0]
    long = "\n".join(f"line {i}" for i in range(40))
    assert "12 lines" in call(layer, "report", role="developer", summary=long)[0]
    call(layer, "report", role="developer", summary="second version")
    call(layer, "report", role="tester", summary="FAIL: login test")
    status = call(layer, "team_status")[0]
    assert status.count("[developer]") == 1 and "second version" in status and "line 5" not in status
    brief = call(layer, "brief", role="lead")[0]
    assert "Keep SQLite" in brief and "FAIL: login test" in brief and "[lead]" not in brief
    assert call(layer, "report", role="boss", summary="x")[1] is True
    assert call(layer, "report", role="tester", summary="  ")[1] is True


def test_refine_tool_uses_local_model_and_reports_failures(workspace_client, monkeypatch):
    c, root = workspace_client
    project(c, root)
    layer = layer_for(c, root)
    mock_model(monkeypatch)
    text, error = call(layer, "refine", text="fix login form")
    assert not error and text.startswith("1. grammar:") and "local" in text


def test_refine_tool_reports_offline_model(workspace_client, monkeypatch):
    c, root = workspace_client
    project(c, root)
    layer = layer_for(c, root)
    mock_model(monkeypatch, failure=True)
    text, error = call(layer, "refine", text="fix login form")
    assert error and "unavailable" in text


def test_unregistered_workspace_and_unreachable_backend_give_clear_errors(workspace_client, tmp_path):
    c, root = workspace_client
    other = layer_for(c, tmp_path)
    assert "No LocalPilot project" in call(other, "decisions")[0]
    down = Layer("http://127.0.0.1:1", str(root))
    text, error = call(down, "decisions")
    assert error and "not reachable" in text
    assert json.dumps(call(down, "nope"))

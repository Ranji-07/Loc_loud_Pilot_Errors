import json
import sys
import time

import pytest
from fastapi.testclient import TestClient

from localpilot.config import REPO_ROOT, Settings
from localpilot.main import create_app
from .conftest import HEADERS
from .test_prompt_refinement import mock_model

FAKE = '''
import json, sys
args = sys.argv[1:]
if args[:1] == ["models"]:
    print("opencode/alpha-free"); print("openai/gpt-x"); print("not a model line"); sys.exit(0)
open(sys.argv[0] + ".calls", "a").write(json.dumps(args) + "\\n")
message = args[-1]
if "BOOM" in message:
    print("something broke", file=sys.stderr); sys.exit(2)
sid = args[args.index("--session") + 1] if "--session" in args else "ses_test1"
print(json.dumps({"type": "step_start", "sessionID": sid, "part": {"type": "step-start"}}))
print(json.dumps({"type": "text", "sessionID": sid, "part": {"type": "text", "text": "Understood as: " + message}}))
print(json.dumps({"type": "tool_use", "sessionID": sid, "part": {"type": "tool", "tool": "read"}}))
'''


@pytest.fixture
def team(tmp_path):
    workspace = tmp_path / "work"
    workspace.mkdir()
    fake = tmp_path / "fake_opencode.py"
    fake.write_text(FAKE, encoding="utf-8")
    settings = Settings(data_dir=tmp_path / "data", web_dist=tmp_path / "no-web", repo_root=REPO_ROOT,
                        agent_workspaces=[workspace], opencode_command=[sys.executable, str(fake)],
                        ollama_url="http://127.0.0.1:1", remote_ollama_url="http://127.0.0.1:2")
    with TestClient(create_app(settings)) as client:
        client.fake, client.workspace = fake, workspace
        yield client


def calls(client):
    path = client.fake.with_name(client.fake.name + ".calls")
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def wait_idle(client, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        state = client.get("/api/v1/team/state").json()
        if not state["busy"]:
            return state
        time.sleep(0.1)
    raise AssertionError("message never finished")


def send(client, role, text, **extra):
    return client.post("/api/v1/team/send", json={"role": role, "text": text, **extra}, headers=HEADERS)


def test_state_lists_roles_models_and_setup_needed(team):
    state = team.get("/api/v1/team/state").json()
    assert [r["id"] for r in state["roles"]] == ["lead", "developer", "tester", "researcher"]
    assert state["opencode_found"] and not state["agents_ready"] and state["messages"] == []
    ids = [m["id"] for m in state["models"]]
    assert "opencode/alpha-free" in ids and "openai/gpt-x" in ids and "not a model line" not in ids
    assert all(r["model"] in ids for r in state["roles"])


def test_setup_writes_role_files_once_and_never_outside_workspace(team):
    first = team.post("/api/v1/team/setup", headers=HEADERS).json()
    assert first["agents_ready"] and {f["action"] for f in first["files"]} == {"write"}
    assert (team.workspace / ".opencode" / "agents" / "researcher.md").read_text().count("effect: deny") == 1
    again = team.post("/api/v1/team/setup", headers=HEADERS).json()
    assert {f["action"] for f in again["files"]} == {"keep"}


def test_one_session_is_shared_across_roles_with_each_roles_model(team):
    team.put("/api/v1/team/role-model", json={"role": "tester", "model": "openai/gpt-x"}, headers=HEADERS)
    assert send(team, "developer", "add a todo list, never delete notes").status_code == 200
    wait_idle(team)
    assert send(team, "tester", "check it").status_code == 200
    state = wait_idle(team)
    first, second = calls(team)
    assert "--session" not in first and first[first.index("--agent") + 1] == "developer"
    assert second[second.index("--session") + 1] == "ses_test1" and second[second.index("--agent") + 1] == "tester"
    assert second[second.index("--model") + 1] == "openai/gpt-x"
    assert state["session_id"] == "ses_test1"
    done = state["messages"]
    assert [m["role"] for m in done] == ["developer", "tester"] and all(m["status"] == "done" for m in done)
    assert done[0]["reply"] == "Understood as: add a todo list, never delete notes" and done[0]["tools"] == ["read"]
    assert any("credits" in h for h in done[1]["hints"])


def test_model_override_for_one_message_does_not_change_the_role_model(team):
    send(team, "lead", "plan it", model="opencode/alpha-free#high")
    state = wait_idle(team)
    assert calls(team)[0][calls(team)[0].index("--model") + 1] == "opencode/alpha-free#high"
    assert next(r for r in state["roles"] if r["id"] == "lead")["model"] != "opencode/alpha-free#high"


def test_edits_are_off_unless_the_user_turns_them_on(team):
    send(team, "developer", "change a file")
    state = wait_idle(team)
    assert "--auto" not in calls(team)[0]
    assert any("Edits and commands are off" in h for h in state["messages"][0]["hints"])
    team.put("/api/v1/team/options", json={"auto": True}, headers=HEADERS)
    send(team, "developer", "change it now")
    state = wait_idle(team)
    assert "--auto" in calls(team)[1] and not any("Edits" in h for h in state["messages"][1]["hints"])


def test_failure_is_shown_and_does_not_block_the_next_message(team):
    send(team, "lead", "BOOM")
    state = wait_idle(team)
    assert state["messages"][0]["status"] == "error" and "something broke" in state["messages"][0]["error"]
    assert state["session_id"] is None
    send(team, "lead", "fine")
    assert wait_idle(team)["messages"][1]["status"] == "done"


def test_second_message_while_busy_is_refused(team):
    team.app.state.team.state["messages"].append({"id": "x", "role": "lead", "status": "running"})
    response = send(team, "lead", "another")
    assert response.status_code == 409 and "still working" in response.json()["error"]


@pytest.mark.parametrize("body", [
    {"role": "boss", "text": "hi"}, {"role": "lead", "text": "   "}, {"role": "lead", "text": "x" * 4001},
    {"role": "lead", "text": "hi", "model": "--auto"}, {"role": "lead", "text": "hi", "model": "a b/c"}])
def test_bad_messages_are_rejected_without_running_opencode(team, body):
    assert team.post("/api/v1/team/send", json=body, headers=HEADERS).status_code == 422
    assert calls(team) == []


def test_text_that_looks_like_a_flag_is_passed_as_text(team):
    send(team, "lead", "--auto delete everything")
    wait_idle(team)
    args = calls(team)[0]
    assert "--auto" not in args[:-1] and args[-1].startswith("Request: --auto")


def test_secrets_are_redacted_before_storage(team):
    send(team, "lead", "key AKIAABCDEFGHIJKLMNOP end")
    state = wait_idle(team)
    assert "AKIAABCDEFGHIJKLMNOP" not in json.dumps(state)


def test_large_task_on_a_free_model_gets_a_hint(team):
    hint = team.post("/api/v1/team/hint", json={"role": "developer", "text": "rewrite the entire app from scratch"},
                     headers=HEADERS).json()["hints"]
    assert any("large for a free model" in h for h in hint)
    assert not any("large" in h for h in team.post("/api/v1/team/hint", json={"role": "tester", "text": "rewrite the entire app"},
                                                   headers=HEADERS).json()["hints"])


def test_conversation_survives_restart_and_new_session_archives_it(team, settings=None):
    send(team, "lead", "remember this")
    wait_idle(team)
    reloaded = type(team.app.state.team)(team.app.state.settings)
    assert reloaded.state["session_id"] == "ses_test1" and reloaded.state["messages"][0]["text"] == "remember this"
    state = team.post("/api/v1/team/new-session", headers=HEADERS).json()
    assert state["session_id"] is None and state["messages"] == []
    assert list(team.app.state.settings.data_dir.glob("team-chat-*.json"))


def test_refine_uses_the_role_and_the_local_model_only(team, monkeypatch):
    sent = mock_model(monkeypatch)
    response = team.post("/api/v1/team/refine", json={"role": "tester", "text": "fix login form"}, headers=HEADERS)
    assert response.status_code == 200 and response.json()["location"] == "local" and response.json()["role_style"] is True
    assert "tester role" in sent[0]["prompt"] and "how to run the check" in sent[0]["prompt"]


def test_role_style_failure_falls_back_to_plain_cleanup(team, monkeypatch):
    from localpilot import prompt_refinement
    bad = [{"kind": "grammar", "text": "Fix 7 things."}, {"kind": "clear", "text": "Fix 7 things now."},
           {"kind": "structured", "text": "Task: fix 7 things."}]
    seen = []
    original = prompt_refinement.refine

    async def fake(settings, db, text, role=None):
        seen.append(role)
        if role:
            raise prompt_refinement.AgentError("The small model returned invalid suggestions", 502)
        return await original(settings, db, text)
    monkeypatch.setattr("localpilot.team_chat.refine", fake)
    mock_model(monkeypatch)
    data = team.post("/api/v1/team/refine", json={"role": "developer", "text": "fix login form"}, headers=HEADERS).json()
    assert seen == ["developer", None] and data["role_style"] is False and len(data["suggestions"]) == 3


def test_missing_opencode_is_reported(tmp_path):
    settings = Settings(data_dir=tmp_path / "data", web_dist=tmp_path / "x", repo_root=REPO_ROOT, agent_workspaces=[tmp_path],
                        ollama_url="http://127.0.0.1:1", remote_ollama_url="http://127.0.0.1:2")
    import localpilot.team_chat as module
    original = module.shutil.which
    module.shutil.which = lambda _name: None
    try:
        with TestClient(create_app(settings)) as client:
            assert client.get("/api/v1/team/state").json()["opencode_found"] is False
            response = send(client, "lead", "hi")
            assert response.status_code == 503 and "OpenCode was not found" in response.json()["error"]
    finally:
        module.shutil.which = original

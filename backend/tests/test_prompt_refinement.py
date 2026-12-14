import json

import httpx
import pytest
from sqlalchemy import select

from localpilot import prompt_refinement
from localpilot.models import ModelCall
from .conftest import HEADERS


def mock_model(monkeypatch, suggestions=None, failure=False):
    original = httpx.AsyncClient
    calls = []
    def respond(request):
        calls.append(json.loads(request.content))
        if failure:
            raise httpx.ConnectError("unavailable", request=request)
        rows = suggestions if suggestions is not None else [
            {"kind": "grammar", "text": "Fix the login form."},
            {"kind": "clear", "text": "Repair the login form."},
            {"kind": "structured", "text": "Task: fix the login form."},
        ]
        return httpx.Response(200, json={"response": json.dumps({"suggestions": rows}),
                                        "prompt_eval_count": 80, "eval_count": 50})
    monkeypatch.setattr(prompt_refinement.httpx, "AsyncClient",
                        lambda **kw: original(transport=httpx.MockTransport(respond), **kw))
    return calls


def test_refinement_is_explicit_local_and_accounts_usage(client, monkeypatch):
    calls = mock_model(monkeypatch)
    response = client.post("/api/v1/prompts/refine", json={"text": "fix login form"}, headers=HEADERS)
    assert response.status_code == 200, response.text
    data = response.json()
    assert [s["kind"] for s in data["suggestions"]] == ["grammar", "clear", "structured"]
    assert data["location"] == "local" and data["usage"]["prompt_tokens"] == 80
    assert calls[0]["stream"] is False and "format" in calls[0] and "tools" not in calls[0]
    assert client.get("/api/v1/agents/runs").json() == []
    with client.app.state.db.session() as session:
        row = session.scalar(select(ModelCall).where(ModelCall.task == "prompt-refinement"))
        assert row.prompt_tokens == 80 and row.completion_tokens == 50 and row.cost_usd == 0


@pytest.mark.parametrize("text", ["", "   ", "x" * 2001])
def test_refinement_input_bounds(client, text):
    assert client.post("/api/v1/prompts/refine", json={"text": text}, headers=HEADERS).status_code == 422


def test_refinement_write_guard(client):
    assert client.post("/api/v1/prompts/refine", json={"text": "fix login"}).status_code == 403
    assert client.get("/api/v1/prompts/refine").status_code == 405


def test_refinement_offline_keeps_original_and_never_falls_back(client, monkeypatch):
    calls = mock_model(monkeypatch, failure=True)
    response = client.post("/api/v1/prompts/refine", json={"text": "fix login"}, headers=HEADERS)
    assert response.status_code == 503
    assert "original prompt is unchanged" in response.json()["error"]
    assert len(calls) == 1


@pytest.mark.parametrize("text,changed", [
    ("fix {{file}}", "Fix another file."),
    ("fix login within 5 seconds", "Fix login within 10 seconds."),
    ("fix login", "Fix login in 5 minutes."),
])
def test_changed_variables_or_numbers_rejected(client, monkeypatch, text, changed):
    rows = [{"kind": kind, "text": changed} for kind in ("grammar", "clear", "structured")]
    mock_model(monkeypatch, suggestions=rows)
    assert client.post("/api/v1/prompts/refine", json={"text": text}, headers=HEADERS).status_code == 502


def test_refinement_preserves_variables_and_numbers(client, monkeypatch):
    text = "Fix {{file}} within 5 seconds."
    mock_model(monkeypatch, suggestions=[{"kind": k, "text": prefix + text}
        for k, prefix in zip(("grammar", "clear", "structured"), ("", "Please ", "Task: "))])
    response = client.post("/api/v1/prompts/refine", json={"text": text}, headers=HEADERS)
    assert response.status_code == 200


def test_refinement_redacts_before_model_and_accounting(client, monkeypatch):
    calls = mock_model(monkeypatch)
    secret = "sk-" + "a" * 40
    response = client.post("/api/v1/prompts/refine", json={"text": f"Fix login. api_key={secret}"}, headers=HEADERS)
    assert response.status_code == 200
    assert secret not in calls[0]["prompt"]
    assert "redacted" in response.json()["notice"]


def test_remote_refinement_not_allowed(client, monkeypatch):
    calls = mock_model(monkeypatch)
    client.app.state.settings.ollama_url = "https://example.com"
    assert client.post("/api/v1/prompts/refine", json={"text": "fix login"}, headers=HEADERS).status_code == 503
    assert not calls


def test_identical_suggestions_not_presented_as_refinement(client, monkeypatch):
    mock_model(monkeypatch, suggestions=[{"kind": k, "text": "Fix login."} for k in ("grammar", "clear", "structured")])
    assert client.post("/api/v1/prompts/refine", json={"text": "fix login"}, headers=HEADERS).status_code == 502

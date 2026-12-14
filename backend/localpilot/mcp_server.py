"""LocalPilot MCP server: one shared knowledge layer for Droid, OpenCode, Codex and similar agents.

Speaks MCP over stdio (newline-delimited JSON-RPC) and forwards to the running LocalPilot backend.
It is not an agent: it holds decisions, short role reports and local prompt refinement only.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx

PROTOCOL = "2025-06-18"
HEADERS = {"x-localpilot-client": "1"}
ROLES = ("lead", "developer", "tester", "researcher")
REPORT_PREFIX = "report:"
MAX_REPORT_LINES, MAX_REPORT_CHARS = 12, 1500

GUIDE = {
    "lead": "Read team_status, decide the next step, give each role one short brief. Do not write code.",
    "developer": "Implement only the brief. Keep changes small. Finish with report(role='developer').",
    "tester": "Verify the developer's claims with real tests. Finish with report(role='tester'): pass/fail, evidence, mistakes found.",
    "researcher": "Find facts and options only. Finish with report(role='researcher'): findings, sources, recommendation.",
}

SCHEMAS = {
    "refine": ("Rewrite a rough idea into 3 clearer prompts using the local model. Returns text to choose from.",
               {"text": {"type": "string", "description": "Rough idea, up to 2000 characters"}}, ["text"]),
    "brief": ("Compact brief for one role: project instructions, decisions and other roles' latest reports.",
              {"role": {"type": "string", "enum": list(ROLES)}}, ["role"]),
    "report": ("Save this role's short result (max 12 lines) for the team lead and other roles.",
               {"role": {"type": "string", "enum": list(ROLES)}, "summary": {"type": "string"}}, ["role", "summary"]),
    "team_status": ("Latest short report from each role. Read this instead of other roles' chats.", {}, []),
    "decisions": ("Decisions already made for this project. Do not ask the user to repeat them.", {}, []),
    "save_decision": ("Record a decision the user made, so every agent can read it.",
                      {"title": {"type": "string"}, "content": {"type": "string"}}, ["title", "content"]),
    "budget": ("Model usage LocalPilot recorded. Does not include tokens used directly inside other agents.", {}, []),
}


class Failure(Exception):
    pass


class Layer:
    def __init__(self, base_url: str, workspace: str, transport=None):
        self.http = httpx.Client(base_url=base_url.rstrip("/") + "/api/v1", headers=HEADERS, timeout=120, transport=transport)
        self.workspace = Path(workspace).resolve()
        self._project: dict | None = None

    def call(self, method, path, **kw):
        try:
            response = self.http.request(method, path, **kw)
        except httpx.HTTPError:
            raise Failure("LocalPilot backend is not reachable. Start it, then retry.")
        if response.status_code >= 400:
            try:
                detail = response.json().get("error") or response.text
            except ValueError:
                detail = response.text
            raise Failure(str(detail)[:400])
        return response.json()

    def project(self) -> dict:
        if self._project:
            return self._project
        rows = self.call("GET", "/projects", params={"limit": 100})
        for row in rows:
            root = Path(row["root"]).resolve()
            if self.workspace == root or root in self.workspace.parents:
                self._project = row
                return row
        raise Failure(f"No LocalPilot project is registered for {self.workspace}. Register it first.")

    def items(self) -> list[dict]:
        return self.call("GET", f"/projects/{self.project()['id']}/context", params={"limit": 100})

    def refine(self, text: str) -> str:
        data = self.call("POST", "/prompts/refine", json={"text": text})
        lines = [f"{i}. {s['kind']}: {s['text']}" for i, s in enumerate(data["suggestions"], 1)]
        u = data["usage"]
        return "\n".join(lines) + f"\n({data['model']}, local, {u['duration_ms']} ms, no cloud credits. Check meaning before use.)"

    def decisions(self) -> str:
        rows = [i for i in self.items() if i["kind"] == "decision"]
        return "\n".join(f"- {i['title']}: {i['content'][:300]}" for i in rows) or "No decisions recorded."

    def save_decision(self, title: str, content: str) -> str:
        self.call("POST", f"/projects/{self.project()['id']}/context",
                  json={"kind": "decision", "title": title[:200], "content": content[:4000]})
        return "Decision saved."

    def report(self, role: str, summary: str) -> str:
        if role not in ROLES:
            raise Failure(f"Role must be one of {', '.join(ROLES)}")
        text = "\n".join(summary.strip().splitlines()[:MAX_REPORT_LINES])[:MAX_REPORT_CHARS]
        if not text:
            raise Failure("Report is empty")
        title = REPORT_PREFIX + role
        existing = next((i for i in self.items() if i["kind"] == "note" and i["title"] == title), None)
        body = {"kind": "note", "title": title, "content": text}
        pid = self.project()["id"]
        if existing:
            self.call("PUT", f"/projects/{pid}/context/{existing['id']}", json={**body, "revision": existing["revision"]})
        else:
            self.call("POST", f"/projects/{pid}/context", json=body)
        return f"Report saved for {role} ({len(text.splitlines())} lines)."

    def reports(self) -> dict[str, str]:
        return {i["title"][len(REPORT_PREFIX):]: i["content"] for i in self.items()
                if i["kind"] == "note" and i["title"].startswith(REPORT_PREFIX)}

    def team_status(self) -> str:
        reports = self.reports()
        return "\n\n".join(f"[{r}]\n{reports[r]}" for r in ROLES if r in reports) or "No role has reported yet."

    def brief(self, role: str) -> str:
        if role not in ROLES:
            raise Failure(f"Role must be one of {', '.join(ROLES)}")
        project = self.project()
        others = {r: t for r, t in self.reports().items() if r != role}
        parts = [f"ROLE: {role}. {GUIDE[role]}", f"PROJECT: {project['name']}"]
        if project.get("instructions"):
            parts.append("INSTRUCTIONS:\n" + project["instructions"][:1500])
        parts.append("DECISIONS:\n" + self.decisions())
        if others:
            parts.append("OTHER ROLES' LATEST REPORTS:\n" + "\n\n".join(f"[{r}] {t[:600]}" for r, t in others.items()))
        return "\n\n".join(parts)

    def budget(self) -> str:
        data = self.call("GET", "/usage/model-calls")
        rows = data.get("by_model", [])
        if not rows:
            return "No model calls recorded yet."
        lines = [f"- {r['model']} ({r['location']}): {r['calls']} calls, {r['prompt_tokens']} in, "
                 f"{r['completion_tokens']} out, {r['credits']} credits" for r in rows]
        return "\n".join(lines) + "\nOnly calls made through LocalPilot are counted, not usage inside other agents."


def run_tool(layer: Layer, name: str, args: dict) -> str:
    if name not in SCHEMAS:
        raise Failure(f"Unknown tool {name}")
    return {"refine": lambda: layer.refine(str(args.get("text", ""))),
            "brief": lambda: layer.brief(str(args.get("role", ""))),
            "report": lambda: layer.report(str(args.get("role", "")), str(args.get("summary", ""))),
            "team_status": layer.team_status, "decisions": layer.decisions,
            "save_decision": lambda: layer.save_decision(str(args.get("title", "")), str(args.get("content", ""))),
            "budget": layer.budget}[name]()


def handle(layer: Layer, message: dict) -> dict | None:
    method, ident = message.get("method"), message.get("id")
    if ident is None:
        return None
    def ok(result): return {"jsonrpc": "2.0", "id": ident, "result": result}
    if method == "initialize":
        version = (message.get("params") or {}).get("protocolVersion") or PROTOCOL
        return ok({"protocolVersion": version, "capabilities": {"tools": {}},
                   "serverInfo": {"name": "localpilot", "version": "0.1.0"}})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": [{"name": n, "description": d, "inputSchema": {"type": "object", "properties": p, "required": r}}
                             for n, (d, p, r) in SCHEMAS.items()]})
    if method == "tools/call":
        params = message.get("params") or {}
        try:
            text, error = run_tool(layer, params.get("name", ""), params.get("arguments") or {}), False
        except Failure as e:
            text, error = str(e), True
        return ok({"content": [{"type": "text", "text": text}], "isError": error})
    return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": f"Unknown method {method}"}}


def main():
    layer = Layer(os.environ.get("LOCALPILOT_URL", "http://127.0.0.1:8765"), os.environ.get("LOCALPILOT_WORKSPACE", os.getcwd()))
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            reply = handle(layer, json.loads(line))
        except Exception as e:  # keep the protocol stream alive
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32603, "message": str(e)[:200]}}
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()

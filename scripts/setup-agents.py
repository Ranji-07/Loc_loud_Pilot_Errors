"""Write the shared LocalPilot layer into a project for Droid and OpenCode, and print the Codex snippet.

Usage: python scripts/setup-agents.py [--target DIR] [--dry-run]
Only files inside the target are written. Existing config is merged or left alone, never overwritten.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from localpilot.mcp_server import GUIDE, ROLES  # noqa: E402

BEGIN, END = "<!-- localpilot:begin -->", "<!-- localpilot:end -->"
TEAM = [r for r in ROLES if r != "lead"]


def python_exe() -> str:
    venv = ROOT / "backend" / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    return str(venv if venv.exists() else sys.executable)


def server_env(target: Path, url: str) -> dict:
    return {"LOCALPILOT_URL": url, "LOCALPILOT_WORKSPACE": str(target), "PYTHONPATH": str(ROOT / "backend")}


def agents_block() -> str:
    return f"""{BEGIN}
## Team workflow (LocalPilot)
Use the `localpilot` MCP tools instead of long chats between roles.
- Start a task with `brief(role)`. Finish it with `report(role, summary)`: at most 12 lines.
- The lead reads `team_status`, decides, and sends each role one short brief.
- Check `decisions` before asking the user a question that may already be answered. Save new ones with `save_decision`.
- The user's acceptance, not an agent's report, closes a task. Testers verify with real tests.
{END}
"""


def role_body(role: str) -> str:
    return (f"You are the {role} on this project. {GUIDE[role]}\n\n"
            f"First call the localpilot `brief` tool with role '{role}'. Work only within that brief. "
            f"When done call `report` with role '{role}' and at most 12 lines: what you did, evidence, open problems. "
            "Do not paste long logs into the report.\n")


def plan(target: Path, url: str) -> dict[Path, str]:
    files: dict[Path, str] = {}
    py, env = python_exe(), server_env(target, url)
    mcp_path = target / ".factory" / "mcp.json"
    current = json.loads(mcp_path.read_text(encoding="utf-8")) if mcp_path.exists() else {}
    current.setdefault("mcpServers", {})["localpilot"] = {"type": "stdio", "command": py, "args": ["-m", "localpilot.mcp_server"], "env": env}
    files[mcp_path] = json.dumps(current, indent=2) + "\n"
    for role in TEAM:
        files[target / ".factory" / "droids" / f"lp-{role}.md"] = (
            f"---\nname: lp-{role}\ndescription: LocalPilot {role}. Reads its brief from LocalPilot and reports back in at most 12 lines\n"
            f"model: inherit\n---\n{role_body(role)}")
        files[target / ".opencode" / "agents" / f"lp-{role}.md"] = (
            f"---\ndescription: LocalPilot {role}. Reads its brief from LocalPilot and reports back briefly\nmode: subagent\n---\n{role_body(role)}")
    oc = target / "opencode.jsonc"
    if not oc.exists():
        files[oc] = json.dumps({"$schema": "https://opencode.ai/config.json", "mcp": {"servers": {"localpilot": {
            "type": "local", "command": [py, "-m", "localpilot.mcp_server"], "environment": env}}}}, indent=2) + "\n"
    md = target / "AGENTS.md"
    text = md.read_text(encoding="utf-8") if md.exists() else ""
    if BEGIN in text:
        text = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END) + r"\n?", lambda _: agents_block(), text, flags=re.S)
    else:
        text = (text.rstrip() + "\n\n" if text.strip() else "") + agents_block()
    files[md] = text
    return files


def codex_snippet(target: Path, url: str) -> str:
    env = server_env(target, url)
    lines = ["[mcp_servers.localpilot]", f"command = {json.dumps(python_exe())}", 'args = ["-m", "localpilot.mcp_server"]',
             "[mcp_servers.localpilot.env]"] + [f"{k} = {json.dumps(v)}" for k, v in env.items()]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", type=Path, default=ROOT)
    parser.add_argument("--url", default="http://127.0.0.1:8765")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    target = args.target.resolve()
    files = plan(target, args.url)
    for path, content in files.items():
        status = "unchanged" if path.exists() and path.read_text(encoding="utf-8") == content else ("update" if path.exists() else "create")
        print(f"{status:9} {path.relative_to(target)}")
        if not args.dry_run and status != "unchanged":
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
    print("\nCodex: add this to your Codex config.toml yourself (not written automatically):\n")
    print(codex_snippet(target, args.url))


if __name__ == "__main__":
    main()

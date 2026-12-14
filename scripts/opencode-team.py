#!/usr/bin/env python3
"""Create four role agents for OpenCode: lead, developer, tester, researcher.

All four are primary agents, so you switch between them inside ONE OpenCode session and
the conversation history stays shared. Edit DEFAULT_MODELS in backend/localpilot/team_roles.py
to change the model written into each file. OpenCode ignores that model when you switch roles
in its own screen, so use the LocalPilot Team chat page (or /models) to pick a model per message.

Usage: python scripts/opencode-team.py [--target DIR] [--force] [--dry-run]
Files written: .opencode/agents/<role>.md, a managed block in AGENTS.md, docs/TEAM.md.
Existing agent files are kept unless --force is given.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from localpilot.team_roles import write_files  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=Path, default=Path.cwd())
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    for action, path in write_files(a.target.resolve(), force=a.force, dry_run=a.dry_run):
        print(f"{action:5} {path}")


if __name__ == "__main__":
    main()

"""Role definitions for the OpenCode team, shared by the web chat and scripts/opencode-team.py."""
from pathlib import Path

# Free "opencode/*-free" models first. `opencode models` lists what is available.
DEFAULT_MODELS = {
    "lead": "opencode/deepseek-v4.1-flash-free",
    "developer": "opencode/deepseek-v4.1-flash-free",
    "tester": "opencode/nemotron-3.5-lightning-free",
    "researcher": "opencode/mimo-v2.6-flash-free",
}

COMMON = """\
How to answer:
1. In your FIRST message to each new user request, begin with one line: "Understood as: <the request in clear, correct English>". Write it once. Do not write it again after tool calls or in later steps of the same request.
2. Keep the user's meaning, names, file paths, numbers and every "never" or "do not" rule exactly. If you are unsure of the meaning, ask one short question instead of guessing.
3. Do the work. Do not narrate each step.
4. End with at most 10 lines: what was done, evidence (test output or file paths), open problems. Skip this for simple questions.
5. If the task is large for a small free model, say so in one line and suggest the user pick a bigger model with /models. Do not start it silently.
"""

ROLES = {
    "lead": ("Team lead. Splits work, decides, keeps the plan short",
             "You are the team lead. Turn the request into at most 5 small steps and say which role (developer, tester, researcher) takes each step. "
             "Do not write code yourself unless the task is one line. Record decisions in docs/TEAM.md under '## Decisions' (one line each)."),
    "developer": ("Developer. Implements one small change at a time",
                  "You are the developer. Change only what the request needs, keep the diff small, run the relevant tests, and show the result. "
                  "Never claim something works without running it."),
    "tester": ("Tester. Verifies with real tests and tries to break it",
               "You are the tester. Run the real tests, add a test for each bug you find, and report failures with exact output. "
               "Do not edit product code; report what the developer must fix."),
    "researcher": ("Researcher. Reads and compares, makes no changes",
                   "You are the researcher. Read code and documents, compare options, and answer with sources or file paths. Do not edit files."),
}

# One short style hint per role for the local prompt-cleanup step.
REFINE_HINTS = {
    "lead": "state the goal, the limits and what must be decided",
    "developer": "state the exact change, any file names given, and how to check it works",
    "tester": "state what to verify, the expected result and how to run the check",
    "researcher": "state the question and what to compare, without asking for changes",
}

READ_ONLY = """\
permissions:
  - action: edit
    resource: "*"
    effect: deny
"""

BEGIN, END = "<!-- team:begin -->", "<!-- team:end -->"
BLOCK = f"""{BEGIN}
## Team workflow
Roles are OpenCode agents: lead, developer, tester, researcher. Switch role inside the same session so history is shared.
Each role replies with a one-line restatement of the request, then works, then gives a report of at most 10 lines.
Decisions go in docs/TEAM.md. The user, not an agent report, accepts a task.
{END}
"""


def agent_text(role: str, model: str | None = None) -> str:
    desc, body = ROLES[role]
    guard = READ_ONLY if role == "researcher" else ""
    return (f"---\ndescription: {desc}\nmode: primary\nmodel: {model or DEFAULT_MODELS[role]}\n{guard}---\n\n"
            f"{body}\n\n{COMMON}")


def plan_files(root: Path, models: dict[str, str] | None = None, force: bool = False) -> list[tuple[Path, str, str]]:
    """Return (path, text, action) for every team file. action is 'write' or 'keep'."""
    models = models or {}
    writes: list[tuple[Path, str, str]] = []
    for role in ROLES:
        path = root / ".opencode" / "agents" / f"{role}.md"
        writes.append((path, agent_text(role, models.get(role)), "keep" if path.exists() and not force else "write"))
    agents_md = root / "AGENTS.md"
    old = agents_md.read_text(encoding="utf-8") if agents_md.exists() else ""
    if BEGIN in old and END in old:
        new = old[:old.index(BEGIN)] + BLOCK + old[old.index(END) + len(END):].lstrip("\n")
    else:
        new = (old.rstrip() + "\n\n" if old.strip() else "") + BLOCK
    writes.append((agents_md, new, "write" if new != old else "keep"))
    team = root / "docs" / "TEAM.md"
    if not team.exists():
        writes.append((team, "# Team notes\n\n## Decisions\n\n", "write"))
    return writes


def write_files(root: Path, models: dict[str, str] | None = None, force: bool = False, dry_run: bool = False) -> list[tuple[str, str]]:
    done = []
    for path, text, action in plan_files(root, models, force):
        done.append((action, str(path.relative_to(root))))
        if action == "write" and not dry_run:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
    return done

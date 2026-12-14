"""Team chat: one OpenCode session, four role views, a fixed model per role.

OpenCode stays the agent. This module only starts `opencode run --session ...` for the chosen role and
model, stores the conversation for the role tabs, and gives cost hints. It never runs a shell.
"""
import asyncio
import json
import re
import shutil
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .agents.droid import AgentError
from .prompt_refinement import refine
from .redact import redact
from .team_roles import DEFAULT_MODELS, ROLES, write_files

router = APIRouter(prefix="/api/v1/team")
Role = Literal["lead", "developer", "tester", "researcher"]
MODEL = re.compile(r"^[A-Za-z0-9][\w.\-]*/[\w.\-:]+(#[\w.\-]+)?$")
BIG = re.compile(r"\b(refactor|migrate|rewrite|entire|whole|all files|every file|architecture|from scratch)\b", re.I)
RUN_TIMEOUT = 900
MAX_MESSAGES = 200


def is_free(model: str) -> bool:
    return model.endswith("-free") or model.startswith("ollama/")


def hints_for(role: str, model: str, text: str, auto: bool) -> list[str]:
    out = []
    if is_free(model) and role in ("lead", "developer") and (len(text) > 1200 or BIG.search(text)):
        out.append("This looks large for a free model. Split it into small steps, or pick a stronger model for this message.")
    if not is_free(model):
        out.append("This model may use your plan or credits. LocalPilot cannot see the amount.")
    if role in ("developer", "tester") and not auto:
        out.append("Edits and commands are off, so this role can only read. Turn on 'Allow edits and commands' if this step must change files or run tests.")
    return out


def opencode_command(settings) -> list[str] | None:
    if settings.opencode_command:
        return list(settings.opencode_command)
    found = shutil.which("opencode")
    if not found:
        return None
    path = Path(found)
    if path.suffix.lower() in (".cmd", ".bat", ".ps1"):
        # The npm shim goes through cmd.exe, which would interpret characters in the message.
        real = path.parent / "node_modules" / "@opencode" / "cli" / "bin" / "opencode.exe"
        return [str(real)] if real.exists() else None
    return [found]


def parse_events(stdout: str) -> dict:
    session, texts, tools, errors = None, [], [], []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        session = session or event.get("sessionID")
        part = event.get("part") if isinstance(event.get("part"), dict) else {}
        if event.get("type") == "text" and part.get("text"):
            texts.append(str(part["text"]).strip())
        elif event.get("type") == "error":
            errors.append(json.dumps(event.get("error") or event)[:300])
        elif part.get("type") == "tool" and part.get("tool") and part["tool"] not in tools:
            tools.append(str(part["tool"]))
    return {"session": session, "reply": "\n\n".join(t for t in texts if t), "tools": tools, "errors": errors}


class SendBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Role
    text: str = Field(min_length=1, max_length=4000)
    original: str | None = Field(default=None, max_length=4000)
    model: str | None = None

    @field_validator("text")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("Type a message first")
        return value.strip()

    @field_validator("model")
    @classmethod
    def model_shape(cls, value):
        if value is not None and not MODEL.match(value):
            raise ValueError("Model must look like provider/model")
        return value


class RefineTeamBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Role
    text: str = Field(min_length=1, max_length=2000)


class RoleModelBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Role
    model: str

    @field_validator("model")
    @classmethod
    def model_shape(cls, value):
        if not MODEL.match(value):
            raise ValueError("Model must look like provider/model")
        return value


class OptionsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    auto: bool


class TeamChat:
    def __init__(self, settings):
        self.settings = settings
        self.path = settings.data_dir / "team-chat.json"
        self.guard = threading.Lock()
        self.models_cache: tuple[float, list[str]] = (0.0, [])
        self.state = self._load()
        for m in self.state["messages"]:
            if m["status"] == "running":
                m["status"], m["error"] = "error", "Interrupted when LocalPilot restarted."
        self._save()

    @property
    def workspace(self) -> Path:
        return Path(self.settings.agent_workspaces[0]).resolve()

    def _load(self) -> dict:
        base = {"session_id": None, "models": dict(DEFAULT_MODELS), "auto": False, "messages": []}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            base["session_id"] = data.get("session_id")
            base["models"].update({k: v for k, v in (data.get("models") or {}).items() if k in ROLES and MODEL.match(str(v))})
            base["auto"] = bool(data.get("auto"))
            base["messages"] = list(data.get("messages") or [])[-MAX_MESSAGES:]
        except (OSError, ValueError):
            pass
        return base

    def _save(self) -> None:
        with self.guard:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.state, indent=1), encoding="utf-8")
            tmp.replace(self.path)

    def busy(self) -> bool:
        return any(m["status"] == "running" for m in self.state["messages"])

    def available_models(self, refresh: bool = False) -> list[str]:
        at, cached = self.models_cache
        if cached and not refresh and time.time() - at < 300:
            return cached
        cmd = opencode_command(self.settings)
        models: list[str] = []
        if cmd:
            # The first call can start OpenCode's background service and print nothing, so try twice.
            for attempt in range(2):
                try:
                    out = subprocess.run(cmd + ["models"], capture_output=True, text=True, timeout=30, cwd=self.workspace)
                    models = [line.strip() for line in out.stdout.splitlines() if MODEL.match(line.strip())]
                except (OSError, subprocess.SubprocessError):
                    models = []
                if models:
                    break
                time.sleep(1)
        self.models_cache = (time.time(), models)
        return models

    def view(self) -> dict:
        agents_dir = self.workspace / ".opencode" / "agents"
        ready = all((agents_dir / f"{r}.md").exists() for r in ROLES)
        cmd = opencode_command(self.settings)
        models = sorted(self.available_models(), key=lambda m: (not is_free(m), m))
        for role_model in self.state["models"].values():
            if role_model not in models:
                models = [*models, role_model]
        return {"opencode_found": cmd is not None, "agents_ready": ready, "workspace": str(self.workspace),
                "session_id": self.state["session_id"], "auto": self.state["auto"], "busy": self.busy(),
                "roles": [{"id": r, "description": ROLES[r][0], "model": self.state["models"][r],
                           "free": is_free(self.state["models"][r])} for r in ROLES],
                "models": [{"id": m, "free": is_free(m)} for m in models], "messages": self.state["messages"][-MAX_MESSAGES:]}

    def start(self, body: SendBody) -> dict:
        if not opencode_command(self.settings):
            raise AgentError("OpenCode was not found. Install it from opencode.ai, or set LOCALPILOT_OPENCODE_COMMAND.", 503)
        if self.busy():
            raise AgentError("OpenCode is still working on the previous message.", 409)
        model = body.model or self.state["models"][body.role]
        message = {"id": uuid.uuid4().hex[:12], "role": body.role, "text": redact(body.text),
                   "original": redact(body.original) if body.original and body.original != body.text else None,
                   "model": model, "auto": self.state["auto"], "status": "running", "reply": "", "error": None,
                   "tools": [], "hints": hints_for(body.role, model, body.text, self.state["auto"]),
                   "started_at": datetime.now(timezone.utc).isoformat(), "duration_ms": None}
        self.state["messages"].append(message)
        self.state["messages"] = self.state["messages"][-MAX_MESSAGES:]
        self._save()
        return message

    def execute(self, message: dict, text: str) -> None:
        started = time.perf_counter()
        cmd = opencode_command(self.settings) or []
        prompt = text if not text.startswith("-") else "Request: " + text
        args = cmd + ["run", "--standalone", "--format", "json", "--agent", message["role"], "--model", message["model"],
                      "--title", "LocalPilot team"]
        if self.state["session_id"]:
            args += ["--session", self.state["session_id"]]
        if message["auto"]:
            args.append("--auto")
        args.append(prompt)
        try:
            done = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=RUN_TIMEOUT, cwd=self.workspace, stdin=subprocess.DEVNULL)
            parsed = parse_events(done.stdout)
            message["reply"] = redact(parsed["reply"])
            message["tools"] = parsed["tools"]
            if parsed["session"] and not self.state["session_id"]:
                self.state["session_id"] = parsed["session"]
            if done.returncode != 0 or (not parsed["reply"] and (parsed["errors"] or done.stderr.strip())):
                message["status"] = "error"
                message["error"] = redact((parsed["errors"] or [done.stderr.strip()[-600:] or f"OpenCode exited with code {done.returncode}"])[0])
            else:
                message["status"] = "done"
        except subprocess.TimeoutExpired:
            message["status"], message["error"] = "error", f"OpenCode took longer than {RUN_TIMEOUT // 60} minutes and was stopped."
        except OSError as exc:
            message["status"], message["error"] = "error", f"Could not start OpenCode: {exc}"
        message["duration_ms"] = round((time.perf_counter() - started) * 1000)
        self._save()


@router.get("/state")
def team_state(request: Request):
    return request.app.state.team.view()


@router.post("/models/refresh")
def refresh_models(request: Request):
    request.app.state.team.available_models(refresh=True)
    return request.app.state.team.view()


@router.put("/role-model")
def set_role_model(body: RoleModelBody, request: Request):
    team = request.app.state.team
    team.state["models"][body.role] = body.model
    team._save()
    return team.view()


@router.put("/options")
def set_options(body: OptionsBody, request: Request):
    team = request.app.state.team
    team.state["auto"] = body.auto
    team._save()
    return team.view()


@router.post("/hint")
def hint(body: SendBody, request: Request):
    team = request.app.state.team
    model = body.model or team.state["models"][body.role]
    return {"hints": hints_for(body.role, model, body.text, team.state["auto"])}


@router.post("/setup")
def setup(request: Request):
    team = request.app.state.team
    done = write_files(team.workspace, team.state["models"])
    return {"files": [{"action": a, "path": p} for a, p in done], **team.view()}


@router.post("/new-session")
def new_session(request: Request):
    team = request.app.state.team
    if team.busy():
        raise AgentError("OpenCode is still working on the previous message.", 409)
    if team.state["messages"]:
        team.path.with_name(f"team-chat-{datetime.now():%Y%m%d-%H%M%S}.json").write_text(
            json.dumps(team.state, indent=1), encoding="utf-8")
    team.state["session_id"], team.state["messages"] = None, []
    team._save()
    return team.view()


@router.post("/refine")
async def team_refine(body: RefineTeamBody, request: Request):
    lock = request.app.state.refinement_lock
    if lock.locked():
        raise AgentError("A local refinement is already running. Wait before trying again.", 409)
    async with lock:
        settings, db = request.app.state.settings, request.app.state.db
        try:
            return {**await refine(settings, db, body.text, role=body.role), "role_style": True}
        except AgentError as exc:
            if exc.status_code != 502:
                raise
        # The 1.5B model sometimes fails when asked for a role style. A plain cleanup is better than nothing.
        return {**await refine(settings, db, body.text), "role_style": False}


@router.post("/send")
async def send(body: SendBody, request: Request):
    team = request.app.state.team
    message = team.start(body)
    task = asyncio.create_task(asyncio.to_thread(team.execute, message, body.text))
    request.app.state.team_tasks.add(task)
    task.add_done_callback(request.app.state.team_tasks.discard)
    return message

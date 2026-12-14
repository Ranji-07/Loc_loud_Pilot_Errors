"""Isolated deliverable server. --test-droid labels all simulated coding runs."""
import argparse
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from localpilot.agents.droid import DroidManager
from localpilot.config import Settings
from localpilot.main import create_app

parser = argparse.ArgumentParser()
parser.add_argument("--workspace", required=True, type=Path)
parser.add_argument("--data", required=True, type=Path)
parser.add_argument("--port", default=8768, type=int)
parser.add_argument("--test-droid", action="store_true")
args = parser.parse_args()
workspace = args.workspace.resolve()
if workspace == ROOT or not workspace.is_relative_to(ROOT / ".screens"):
    raise SystemExit("Use a dedicated isolated workspace inside .screens")
if args.test_droid and (workspace / ".git").exists():
    raise SystemExit("Test doubles must not target a real Git workspace")
workspace.mkdir(parents=True, exist_ok=True)
settings = Settings(port=args.port, repo_root=ROOT, data_dir=args.data.resolve(), agent_workspaces=[workspace],
                    web_dist=ROOT / "apps/web/dist", remote_ollama_url="http://127.0.0.1:1")
app = create_app(settings)
if args.test_droid:
    from tests.test_agents import FakeSession, fake_models
    original = app.router.lifespan_context
    async def models():
        return [{**model, "name": "[TEST DOUBLE] " + model["name"]} for model in await fake_models()]
    @asynccontextmanager
    async def lifespan(a):
        async with original(a):
            a.state.droid = DroidManager(settings, a.state.db, session_factory=lambda **kw: FakeSession(**kw),
                                        models_loader=models)
            print("Real local refinement; TEST DOUBLE coding only", flush=True)
            yield
            await a.state.droid.shutdown()
    app.router.lifespan_context = lifespan
uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")

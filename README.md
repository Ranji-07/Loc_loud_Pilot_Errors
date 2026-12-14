# LocalPilot

A self-hosted workspace for existing coding agents. Web Team Chat keeps four role views over one
OpenCode conversation. Review each prompt before sending it, refine it locally with Ollama if useful,
and choose a model for each role.

See [project status and next steps](docs/STATUS.md) and the [static showcase master prompt](docs/SHOWCASE_MASTER_PROMPT.md).
The **Droid agent** page runs Factory Droid with per-action approval: see [docs/DROID_AGENT.md](docs/DROID_AGENT.md).

## Quick start (Windows, PowerShell 7)

```powershell
./scripts/start-localpilot.ps1          # starts http://127.0.0.1:8765 and opens the dashboard
```

Then follow **Setup guide** in the dashboard. Full walkthrough: [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md).

## Layout

| Path | What it is |
|---|---|
| `backend/` | FastAPI control plane (`python -m localpilot`), SQLite + Alembic, runbook engine, command policy, usage probes |
| `apps/web/` | React + Vite + Tailwind dashboard (built into `apps/web/dist`, served by the backend) |
| `apps/vscode-extension/` | VS Code extension `localpilot.localpilot` (status bar, health, guides, usage, Ask Droid, pending approvals) |
| `config/runbooks/` | Guided setup steps (YAML) shown in the dashboard |
| `deploy/aws/` | AWS trial kit: check, quota, network, launch, tunnel, stop, terminate |
| `deploy/ollama/` | `localpilot-coder` Modelfile (qwen2.5-coder 7B with a 24K context for Droid) |
| `deploy/litellm/` | Optional LiteLLM gateway (local and remote model routes) |
| `scripts/` | `start-localpilot.ps1`, `check-usage.ps1` |
| `docs/` | Project status, showcase brief, architecture, and setup guides |
| `.localpilot/` | Git-ignored runtime: Ollama models, SQLite data, QA output |

## Development

```powershell
cd backend; .\.venv\Scripts\python.exe -m pytest -q     # backend tests
cd apps/web; npm run dev                                 # dashboard with hot reload on :5173 (proxies /api to :8765)
```

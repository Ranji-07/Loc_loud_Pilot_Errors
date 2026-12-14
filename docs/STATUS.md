# LocalPilot status

| Area | Status |
| --- | --- |
| Web Team Chat | One OpenCode conversation, four role views, one composer, model defaults by role, and a one-message override |
| Prompt review | Optional local refinement, rewrite or original selection, reply style, exact prompt preview, and **Approve & send** |
| Handoffs | Lead → Developer → Tester draft shortcuts; each turn requires approval |
| Dashboard | Prompt Studio removed from active UI; legacy Droid runs hidden from navigation but still linkable |
| VS Code | Team reports and Refine Prompt available; legacy views hidden by default |
| MCP | Brief, report, and team status verified in a bounded Droid run; Codex integration remains unverified |
| Showcase | [Master prompt ready](SHOWCASE_MASTER_PROMPT.md); site not built |

## Evidence and limits

- A scratch OpenCode run used two free hosted models. Tester picked up the Developer turn in the same session. Hosted models are not offline.
- Browser tests covered rewrite selection, cancellation, exact approved payload, and draft-only Lead-to-Developer handoff. The approval test used a test backend.
- Local refinement can fail or change meaning. Review its output before sending. Cost hints are not billing guarantees.
- The local-only JWT trial is blocked at Lead: Qwen2.5 1.5B produced a generic summary; Qwen3 4B hit the OpenCode timeout. Developer and Tester did not run. The existing disposable JWT app passed all 9 tests independently.
- **Approve & send** approves the message, not every tool action. The edits-and-commands switch lets OpenCode auto-approve actions not otherwise denied.

## Next

1. Build the separate static showcase using the master prompt and fixtures only.
2. Before retrying the local JWT handoff, verify the effective OpenCode context size and test one short Lead turn. Continue to Developer and Tester only after Lead produces an actionable plan. Rerun the app tests independently.
3. Verify optional OpenCode and Codex MCP configurations as needed. Generate machine-specific setup locally with `scripts/setup-agents.py`; use `scripts/opencode-team.py` for standalone OpenCode roles.

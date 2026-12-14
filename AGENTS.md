<!-- localpilot:begin -->
## Team workflow (LocalPilot)
Use the `localpilot` MCP tools instead of long chats between roles.
- Start a task with `brief(role)`. Finish it with `report(role, summary)`: at most 12 lines.
- The lead reads `team_status`, decides, and sends each role one short brief.
- Check `decisions` before asking the user a question that may already be answered. Save new ones with `save_decision`.
- The user's acceptance, not an agent's report, closes a task. Testers verify with real tests.
<!-- localpilot:end -->

## Product direction and current handoff

LocalPilot is a thin workflow layer over existing agents, not a new agent engine. Web Team Chat uses one OpenCode conversation with Lead, Developer, Tester, and Researcher views. Ollama provides optional prompt refinement; MCP provides shared briefs, short reports, and decisions.

- Built: role tabs, per-role model defaults and one-message override, local refinement choices, reply styles, exact prompt review, and **Approve & send**. Handoff shortcuts prepare editable drafts without sending or replacing existing text.
- Verified: browser approval and Lead-to-Developer drafting, shared OpenCode context across two hosted models on a scratch task, VS Code Team/Refine in a test profile, and a bounded Droid MCP run.
- Pending: local-only JWT handoff. Qwen2.5 1.5B produced no usable plan; Qwen3 4B timed out at Lead. Developer and Tester did not run. The existing JWT app passed 9 independent tests.
- Next deliverable: build the static showcase from [the master prompt](docs/SHOWCASE_MASTER_PROMPT.md). Label it a simulation and keep it separate from the dashboard.

See [status](docs/STATUS.md) for evidence and next steps. Keep machine-specific generated configs, runtime data, and `testcase/` out of Git.

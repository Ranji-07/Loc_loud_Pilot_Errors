# Master prompt: LocalPilot static showcase

Copy this brief into a site-building agent. The deliverable is a static public demo, not a new agent or production dashboard.

---

Build a modern, interactive, responsive LocalPilot showcase under a separate `showcase/` entry point. Use static HTML, CSS, and JavaScript or the existing static build tooling. Do not change the backend or dashboard.

## Give visitors the hook

Lead with **“One conversation. Four roles. No repeated brief.”** Explain in one sentence that LocalPilot keeps planning, coding, testing, and research in one workstream, with the user approving each prompt. Put **Try the demo** above the fold and make it jump to the interactive experience. Link to the [source repository](https://github.com/Ranji-07/Loc_loud_Pilot_Errors) as a secondary action.

## Let visitors try the workflow

Build one chat composer and four role tabs: **Lead**, **Developer**, **Tester**, and **Researcher**. Each tab filters the same in-memory conversation, not a separate history. Use a fictional demo task: “Build login for one demo user, one protected page, no signup.” Let visitors load that sample or type their own draft.

1. **Refine:** Offer selectable sample rewrites (Grammar, Clear English, Structured task) and Keep original. Only show canned rewrites for the sample draft; do not pretend to rewrite arbitrary visitor text.
2. **Review:** Show the exact draft, role, simulated model, and reply style (Standard, Brief summary, Checklist). Back preserves the draft. Enter opens review but does not send.
3. **Approve & send:** Append the message and a clearly labeled canned reply only after approval. Treat all visitor input as text, not HTML. Include simulated per-role model defaults and a one-message override.
4. **Handoff:** Let visitors prepare an editable Developer draft from Lead's plan and a Tester draft from Developer's report. Neither action sends anything. Tester shows a short illustrative checklist. Researcher can show a preset comparison. Reset restores the sample without reloading.

Keep **“Interactive simulation · no AI calls”** visible. No backend, accounts, keys, analytics, external model calls, or persistence of visitor input. The demo must work offline once loaded.

## Visual direction and product truth

Use strong typography, a restrained accent, subtle surface contrast, minimal borders, and accessible icons. Keep primary actions labeled. On a small screen, keep the composer usable and the role controls easy to reach. Favor the live demo over decorative screenshots.

After the demo, explain what stays shared (decisions, scope, and test evidence) and what OpenCode and Ollama each do. Don't promise guaranteed free use or reliable local coding. A small cross-role workflow worked on hosted models; the local-only JWT handoff did not complete.

## Acceptance checks

- Check 360, 768, and 1440 px for overflow and usable controls.
- Test CTA → sample → refine → review → approve → Developer → Tester → reset. Verify no reply before approval, role switches retain history, and Back restores the draft.
- Verify keyboard controls, visible focus, readable contrast, screen-reader labels, and reduced motion.
- Check for console errors and confirm there are no external requests. Include preview and static deployment instructions; do not deploy unless asked.

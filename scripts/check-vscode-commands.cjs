// Real isolated VS Code UI checks. Uses only the labelled test backend; no inference.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { VscodeCdp } = require("./vscode-cdp.cjs");
const BASE = "http://127.0.0.1:8767/api/v1";
async function api(path, body) {
  const response = await fetch(BASE + path, body ? { method: "POST",
    headers: { "content-type": "application/json", "x-localpilot-client": "1" }, body: JSON.stringify(body) } : {});
  const value = await response.json();
  assert.ok(response.ok, JSON.stringify(value));
  return value;
}
async function main() {
  const catalog = await api("/agents/models");
  assert.ok(catalog.models.length && catalog.models.every(m => m.name.includes("[TEST DOUBLE]")));
  const c = new VscodeCdp();
  const passed = [];
  try {
    await c.connect(9223, false);
    await c.key("Escape", "Escape");
    if (!(await api("/projects")).length) {
      await c.command("LocalPilot: Register Workspace Project");
      await c.wait("document.body.innerText.includes('Project name (registration')", true);
      await c.key("a", "KeyA", 2);
      await c.send("Input.insertText", { text: "M1 Scratch" }, c.main);
      await c.key("Enter", "Enter");
      await c.wait("document.body.innerText.includes('Project instructions')", true);
    }
    const project = (await api("/projects"))[0];
    assert.equal(path.resolve(project.root).toLowerCase(), path.resolve(__dirname, "../.screens/m1-scratch").toLowerCase());
    assert.equal((await api("/agents/runs")).length, 0, "This phase requires a no-inference scratch dataset");
    const task = await api("/tasks", { project_id: project.id, agent_id: "droid", objective: `Palette task ${Date.now()}` });
    const note = await api(`/projects/${project.id}/context`, { kind: "note", title: `Palette memory ${Date.now()}`, content: "Native palette context evidence" });
    const profile = await api("/agent-profiles", { name: `M1-A Test Agent ${Date.now()}`, role: "Coding",
      instructions: "", model: null, enabled: true });
    async function stateIs(check) {
      const deadline = Date.now() + 10000;
      while (!(await check())) {
        assert.ok(Date.now() < deadline, "Backend state did not match the UI action");
        await new Promise(resolve => setTimeout(resolve, 80));
      }
    }
    await c.command("LocalPilot: Refresh Coding Views");
    await c.command("LocalPilot: Open Task");
    await c.choose(task.objective);
    await c.wait("!document.querySelector('.quick-input-widget input')?.offsetParent", true);
    await c.wait("document.activeElement?.tagName === 'IFRAME'", true);
    const chat = new VscodeCdp();
    try {
      await chat.connect();
      await chat.wait(`document.getElementById('objective')?.textContent === ${JSON.stringify(task.objective)}`);
    } finally { chat.close(); }
    passed.push("Open Task from command palette selects a backend task");
    await c.command("LocalPilot: Edit Agent Profile");
    await c.choose("Droid");
    // Background Electron windows defer Monaco painting until a frame is requested.
    await c.send("Page.captureScreenshot", { format: "png" }, c.main);
    await c.wait("document.body.textContent.includes('\"adapter\"')", true);
    passed.push("Edit Agent from palette opens the selected profile");
    await c.command("LocalPilot: Inspect Context");
    await c.choose(note.title);
    await c.send("Page.captureScreenshot", { format: "png" }, c.main);
    await c.wait("document.body.textContent.includes('Native palette context evidence')", true);
    passed.push("Inspect Context from palette opens the selected memory");
    await c.command("LocalPilot: Refresh Context Source");
    await c.choose(note.title);
    await stateIs(async () => (await api(`/projects/${project.id}/context`)).find(n => n.id === note.id).revision > note.revision);
    passed.push("Refresh Context selects and revision-safely updates the chosen memory");
    for (const kind of ["Project instructions", "Architecture summary"]) {
      const before = await c.mainEval("document.querySelector('.tabs-container .tab.active')?.getAttribute('aria-label')");
      await c.command("LocalPilot: Edit Project Instructions");
      await c.choose(kind);
      await c.send("Page.captureScreenshot", { format: "png" }, c.main);
      await c.wait(`!!document.querySelector('.tabs-container .tab.active') &&
        document.querySelector('.tabs-container .tab.active').getAttribute('aria-label') !== ${JSON.stringify(before)} &&
        document.body.innerText.includes('Markdown')`, true);
      passed.push(`Instructions command offers and opens ${kind}`);
    }
    await c.command("LocalPilot: Assign Task to Agent");
    await c.choose(task.objective, true);
    await c.choose(profile.name);
    await stateIs(async () => (await api(`/tasks/${task.id}`)).agent_id === profile.id);
    passed.push("Assign Task selects both task and a different agent without starting it");
    for (const enabled of [false, true]) {
      await c.command("LocalPilot: Enable or Disable Agent");
      await c.choose(profile.name);
      await stateIs(async () => (await api("/agent-profiles")).find(p => p.id === profile.id).enabled === enabled);
    }
    passed.push("Agent toggle disables and re-enables the selected profile");
    await c.command("LocalPilot: Cancel Task");
    await c.wait("document.querySelector('.quick-input-widget input')?.placeholder === 'Choose a task' && !!document.querySelector('.quick-input-widget input')?.offsetParent", true);
    await c.key("Escape", "Escape");
    await c.wait("!document.querySelector('.quick-input-widget input')?.offsetParent", true);
    assert.equal((await api(`/tasks/${task.id}`)).status, "draft");
    passed.push("Cancelling a record picker leaves the draft unchanged");
    await c.command("LocalPilot: Start or Retry Task");
    await c.choose(task.objective);
    await c.wait("document.body.innerText.includes('Every file change or command still needs approval.')", true);
    await c.key("Escape", "Escape");
    await c.wait("!document.querySelector('.monaco-dialog-box')?.offsetParent", true);
    assert.equal((await api(`/tasks/${task.id}`)).status, "draft");
    assert.equal((await api("/agents/runs")).length, 0);
    passed.push("Start Task shows explicit consent; cancelling starts no inference");
    await c.command("LocalPilot: Cancel Task");
    await c.choose(task.objective);
    await c.wait(`document.body.innerText.includes('cancelled')`, true);
    assert.equal((await api(`/tasks/${task.id}`)).status, "cancelled");
    assert.equal((await api("/agents/runs")).length, 0);
    passed.push("Cancel Task acts on selection without starting inference");
    await c.command("LocalPilot: Review Pending Approval");
    await c.wait("document.body.innerText.includes('No pending approvals')", true);
    passed.push("Connected empty approval state is explicit");
    const report = { passed: passed.length, checks: passed, task: task.objective, memory: note.title,
      profile: profile.name, inference_runs: (await api("/agents/runs")).length };
    fs.writeFileSync(path.resolve(__dirname, "../.screens/m1a-native-report.json"), JSON.stringify(report, null, 2));
    console.log(JSON.stringify(report, null, 2));
  } finally { c.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });

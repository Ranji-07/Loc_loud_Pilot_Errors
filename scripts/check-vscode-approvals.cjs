// M1-A real native empty/offline/recovery checks; never starts a model.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { VscodeCdp } = require("./vscode-cdp.cjs");
const mode = process.argv[2];
assert.ok(["connected", "offline", "recovered"].includes(mode), "Specify connected, offline or recovered");
const expected = mode === "offline" ? "Approvals unavailable, refresh to retry" : "No pending approvals";
const pane = "[...document.querySelectorAll('.pane-header')].find(n=>n.innerText.trim()==='Changes')?.closest('.pane')";
async function main() {
  if (mode !== "offline") {
    const response = await fetch("http://127.0.0.1:8767/api/v1/agents/models");
    const catalog = await response.json();
    assert.ok(response.ok && catalog.models.length && catalog.models.every(m => m.name.includes("[TEST DOUBLE]")));
  } else {
    await assert.rejects(fetch("http://127.0.0.1:8767/api/v1/agents/models"), "Offline check requires the isolated backend stopped");
  }
  const c = new VscodeCdp();
  try {
    await c.connect(9223, false);
    await c.key("Escape", "Escape");
    await c.mainEval("(()=>{const header=[...document.querySelectorAll('.pane-header')].find(n=>n.innerText.trim()==='Changes');if(header?.getAttribute('aria-expanded')==='false')header.click();})()");
    await c.command("LocalPilot: Refresh Approvals");
    await c.wait(`${pane}?.innerText.includes(${JSON.stringify(expected)})`, true);
    const observed = await c.mainEval(`${pane}.innerText`);
    assert.ok(!observed.includes(mode === "offline" ? "No pending approvals" : "Approvals unavailable"));
    const shot = await c.send("Page.captureScreenshot", { format: "png" }, c.main);
    fs.writeFileSync(path.resolve(__dirname, `../.screens/m1a-approvals-${mode}.png`), Buffer.from(shot.data, "base64"));
    const reportPath = path.resolve(__dirname, "../.screens/m1a-approvals-report.json");
    const report = fs.existsSync(reportPath) ? JSON.parse(fs.readFileSync(reportPath, "utf8")) : {};
    report[mode] = { passed: true, expected, observed };
    fs.writeFileSync(reportPath, JSON.stringify(report, null, 2));
    console.log(JSON.stringify({ mode, passed: true, observed }, null, 2));
  } finally { c.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });

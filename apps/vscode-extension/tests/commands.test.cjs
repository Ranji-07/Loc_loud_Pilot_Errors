const { test } = require("node:test");
const assert = require("node:assert/strict");
const Module = require("node:module");
const path = require("node:path");

// Exercise registered command entry points without a real model or VS Code process.
async function harness({ offline = false, pending = [], empty = false } = {}) {
  const commands = new Map(), trees = new Map(), errors = [], messages = [], picks = [], calls = [];
  const project = { id: "project", root: "E:/scratch", instructions: "instructions", architecture: "architecture" };
  const profile = { id: "droid", name: "Droid", role: "Coding", enabled: true, revision: 1 };
  const task = { id: "task", project_id: project.id, agent_id: profile.id, objective: "Draft task",
    status: "draft", revision: 1, context_ids: [], model: "model", include_instructions: false, include_architecture: false };
  const context = { id: "context", kind: "note", title: "Memory", content: "note", revision: 1 };
  const state = { offline, pick: undefined, cancel: false, input: undefined, selection: undefined };
  const clipboard = { text: undefined };
  const disposable = () => ({ dispose() {} });
  const uri = value => ({ fsPath: value, toString: () => value });
  class TreeItem { constructor(label) { this.label = label; } }
  const vscode = {
    TreeItem, ThemeIcon: class {}, StatusBarAlignment: { Left: 1 }, ProgressLocation: { Notification: 15 },
    env: { clipboard: { writeText: async text => { clipboard.text = text; } } },
    TreeItemCheckboxState: { Checked: 1, Unchecked: 0 },
    EventEmitter: class { event = () => disposable(); fire() {} dispose() {} },
    Uri: { file: uri, joinPath: (base, ...parts) => uri([base.fsPath, ...parts].join("/")) },
    commands: {
      registerCommand(id, fn) { commands.set(id, fn); return disposable(); },
      async executeCommand(id, ...args) { calls.push([id, ...args]); },
    },
    window: {
      createStatusBarItem: () => ({ ...disposable(), show() {} }),
      createOutputChannel: () => ({ ...disposable(), appendLine() {}, show() {} }),
      registerTreeDataProvider(id, provider) { trees.set(id, provider); return disposable(); },
      registerWebviewViewProvider: () => disposable(),
      createTreeView(id, { treeDataProvider }) {
        trees.set(id, treeDataProvider);
        return { ...disposable(), onDidChangeCheckboxState: () => disposable() };
      },
      showErrorMessage: async text => { errors.push(text); },
      showInformationMessage: async text => { messages.push(text); },
      showWarningMessage: async () => undefined,
      showQuickPick: async (items, options) => {
        picks.push({ items, options });
        if (state.cancel) return undefined;
        return state.pick ? state.pick(items, options) : items[0];
      },
      get activeTextEditor() {
        return state.selection === undefined ? undefined : { selection: { isEmpty: !state.selection }, document: { getText: () => state.selection } };
      },
      showInputBox: async options => { calls.push(["input", options.prompt]); return state.input; },
      withProgress: async (_, task) => task(),
      showTextDocument: async doc => { calls.push(["editor", doc]); },
    },
    workspace: {
      workspaceFolders: [{ uri: uri(project.root) }],
      getConfiguration: () => ({ get: (_, fallback) => fallback }),
      onDidChangeConfiguration: () => disposable(),
      registerTextDocumentContentProvider: () => disposable(),
      async openTextDocument(options) { calls.push(["document", options]); return { ...options, uri: uri(`untitled:${calls.length}`) }; },
    },
  };
  const client = {
    agents: { models: async () => ({ default: "model", models: [{ id: "model", name: "Model", location: "local" }] }) },
    workspace: {
      projects: async () => [project], profiles: async () => empty ? [] : [profile],
      project: async () => project, context: async () => empty ? [] : [context],
      tasks: async () => empty ? [] : [task],
      task: async id => { assert.equal(id, task.id); calls.push(["task", id]); return task; },
      cancel: async id => { assert.equal(id, task.id); calls.push(["cancel", id]); },
      saveTask: async (id, value) => { calls.push(["saveTask", id, value]); return task; },
      saveProfile: async value => { calls.push(["saveProfile", value]); return value; },
      saveContext: async (...args) => { calls.push(["saveContext", ...args]); return context; },
      preview: async id => { calls.push(["preview", id]); return { model: "model", location: "local", sources: [] }; },
    },
    async *streamRun() {},
    api: { refinePrompt: async text => {
      calls.push(["refine", text]);
      if (state.offline) throw new Error("Local refinement is unavailable");
      return { model: "qwen2.5:1.5b", usage: { duration_ms: 5 }, suggestions: [
        { kind: "grammar", text: `G ${text}` }, { kind: "clear", text: `C ${text}` }, { kind: "structured", text: `S ${text}` }] };
    } },
  };
  const api = async endpoint => {
    calls.push(["api", endpoint]);
    if (state.offline) throw new Error("Connection refused");
    if (endpoint.startsWith("/approvals?")) return pending;
    return pending.find(a => endpoint === `/approvals/${a.id}`);
  };
  const ctx = { subscriptions: [], workspaceState: { get: key => key === "project" ? project.id : undefined, update: async () => {} } };
  const originalLoad = Module._load, originalInterval = global.setInterval;
  Module._load = function(request, parent, ...rest) {
    if (request === "vscode") return vscode;
    if (request === "./client" && parent?.filename.includes("vscode-extension")) return { client };
    if (request === "./preview" && parent?.filename.includes("vscode-extension"))
      return { Preview: class { dispose() {} async details(a) { calls.push(["details", a.id]); } async diff(a) { calls.push(["diff", a.id]); } } };
    return originalLoad.call(this, request, parent, ...rest);
  };
  global.setInterval = () => 0;
  try {
    for (const name of ["cockpit", "droid"]) {
      const file = path.resolve(__dirname, `../out/apps/vscode-extension/src/${name}.js`);
      delete require.cache[file];
      const exports = require(file);
      if (name === "cockpit") exports.registerCockpit(ctx, async () => {});
      else exports.registerDroid(ctx, api, async () => {}, () => ({ get: (_, fallback) => fallback }));
    }
  } finally {
    Module._load = originalLoad;
    global.setInterval = originalInterval;
  }
  await new Promise(resolve => setImmediate(resolve));
  return { commands, trees, errors, messages, picks, calls, state, task, profile, context, clipboard,
    close() { ctx.subscriptions.forEach(d => d.dispose()); } };
}

test("palette commands select tasks, agents and context when no tree argument is supplied", async () => {
  const h = await harness();
  try {
    for (const id of ["openTask", "startTask", "cancelTask", "assignTask", "editAgent", "toggleAgent",
      "editInstructions", "inspectContext", "refreshContext"]) {
      await h.commands.get(`localpilot.${id}`)();
      assert.deepEqual(h.errors, [], id);
    }
    assert.ok(h.calls.some(([kind]) => kind === "cancel"));
    assert.ok(h.calls.some(([kind]) => kind === "saveTask"));
    assert.ok(h.calls.some(([kind]) => kind === "saveProfile"));
    assert.ok(h.calls.some(([kind, options]) => kind === "document" && options.content === "instructions"));
  } finally { h.close(); }
});

test("cancelling palette selection performs no writes or task start", async () => {
  const h = await harness();
  try {
    h.state.cancel = true;
    for (const id of ["startTask", "cancelTask", "assignTask", "toggleAgent", "refreshContext"])
      await h.commands.get(`localpilot.${id}`)();
    assert.deepEqual(h.errors, []);
    assert.ok(!h.calls.some(([kind]) => ["preview", "cancel", "saveTask", "saveProfile", "saveContext"].includes(kind)));
  } finally { h.close(); }
});

test("empty palette lists give clear feedback without errors or mutations", async () => {
  const h = await harness({ empty: true });
  try {
    for (const id of ["openTask", "editAgent", "inspectContext"])
      await h.commands.get(`localpilot.${id}`)();
    assert.deepEqual(h.errors, []);
    assert.ok(h.messages.length >= 3);
  } finally { h.close(); }
});

test("tree-item commands still use the supplied record without another picker", async () => {
  const h = await harness();
  try {
    const before = h.picks.length;
    await h.commands.get("localpilot.openTask")(h.task);
    await h.commands.get("localpilot.editAgent")(h.profile);
    await h.commands.get("localpilot.inspectContext")(h.context);
    assert.equal(h.picks.length, before);
    assert.deepEqual(h.errors, []);
  } finally { h.close(); }
});

test("approval polling distinguishes checking, empty and offline and recovers", async () => {
  const h = await harness({ offline: true });
  try {
    const tree = h.trees.get("localpilot.approvals");
    let items = tree.getChildren();
    assert.match(tree.getTreeItem(items[0]).label, /unavailable/i);
    assert.ok(h.calls.some(c => c[0] === "setContext" && c[1] === "localpilot.pendingApprovals" && c[2] === undefined));
    h.state.offline = false;
    await h.commands.get("localpilot.refreshApprovals")();
    items = tree.getChildren();
    assert.match(tree.getTreeItem(items[0]).label, /No pending approvals/);
    assert.ok(h.calls.some(c => c[0] === "setContext" && c[1] === "localpilot.pendingApprovals" && c[2] === 0));
  } finally { h.close(); }
});

test("approval palette selection does not silently act on the first request", async () => {
  const pending = ["one", "two"].map(id => ({ id, title: id, risk: "low", status: "pending", details: {} }));
  const h = await harness({ pending });
  try {
    h.state.pick = (items, options) => options.placeHolder === "Choose an approval" ? items[1] : undefined;
    await h.commands.get("localpilot.reviewApproval")();
    assert.ok(h.calls.some(c => c[0] === "details" && c[1] === "two"));
    assert.ok(!h.calls.some(c => c[0] === "details" && c[1] === "one"));
  } finally { h.close(); }
});

test("refine prompt offers three rewrites plus the original and copies only the chosen text", async () => {
  const h = await harness();
  try {
    h.state.input = "fix login";
    h.state.pick = items => items[1];
    const chosen = await h.commands.get("localpilot.refinePrompt")();
    const options = h.picks.at(-1).items;
    assert.deepEqual(options.map(i => i.label), ["Grammar correction", "Clear English", "Structured task", "Keep my original"]);
    assert.equal(chosen, "C fix login");
    assert.equal(h.clipboard.text, "C fix login");
    assert.deepEqual(h.errors, []);
  } finally { h.close(); }
});

test("refine prompt prefers the editor selection and never calls the model when cancelled or empty", async () => {
  const h = await harness();
  try {
    h.state.selection = "make it fast";
    h.state.cancel = true;
    assert.equal(await h.commands.get("localpilot.refinePrompt")(), undefined);
    assert.deepEqual(h.calls.filter(([k]) => k === "refine"), [["refine", "make it fast"]]);
    assert.equal(h.clipboard.text, undefined);
    h.calls.length = 0; h.state.selection = undefined; h.state.input = "   ";
    assert.equal(await h.commands.get("localpilot.refinePrompt")(), undefined);
    h.state.input = "x".repeat(2001);
    assert.equal(await h.commands.get("localpilot.refinePrompt")(), undefined);
    assert.ok(!h.calls.some(([k]) => k === "refine"));
  } finally { h.close(); }
});

test("refine prompt reports an offline model and leaves the clipboard alone", async () => {
  const h = await harness({ offline: true });
  try {
    h.state.input = "fix login";
    await h.commands.get("localpilot.refinePrompt")();
    assert.equal(h.errors.length, 1);
    assert.equal(h.clipboard.text, undefined);
  } finally { h.close(); }
});

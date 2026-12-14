"""Drive the generated MCP config over real stdio against a running backend. No agent, no cloud."""
import json
import subprocess
import sys
from pathlib import Path

target = Path(sys.argv[1]).resolve()
cfg = json.loads((target / ".factory/mcp.json").read_text(encoding="utf-8"))["mcpServers"]["localpilot"]
import os
proc = subprocess.Popen([cfg["command"], *cfg["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        text=True, env={**os.environ, **cfg["env"]}, cwd=str(target))
counter = [0]


def rpc(method, params=None, notify=False):
    counter[0] += 1
    msg = {"jsonrpc": "2.0", "method": method, **({"params": params} if params else {}), **({} if notify else {"id": counter[0]})}
    proc.stdin.write(json.dumps(msg) + "\n"); proc.stdin.flush()
    return None if notify else json.loads(proc.stdout.readline())


def tool(name, **args):
    out = rpc("tools/call", {"name": name, "arguments": args})["result"]
    return out["isError"], out["content"][0]["text"]


try:
    print("init:", rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "check", "version": "1"}})["result"]["serverInfo"])
    rpc("notifications/initialized", notify=True)
    print("tools:", [t["name"] for t in rpc("tools/list")["result"]["tools"]])
    for name, args in [("refine", {"text": "in Atlas export {{report}} as CSV with 3 columns. never upload customer data"}),
                       ("save_decision", {"title": "Storage", "content": "Keep SQLite, no new database"}),
                       ("report", {"role": "developer", "summary": "Added CSV export.\nUnit test passes."}),
                       ("report", {"role": "tester", "summary": "FAIL: header row missing"}),
                       ("team_status", {}), ("brief", {"role": "developer"}), ("budget", {})]:
        error, text = tool(name, **args)
        print(f"\n== {name} error={error}\n{text[:700]}")
finally:
    proc.stdin.close(); proc.terminate()
    print("\nstderr:", proc.stderr.read()[:300])

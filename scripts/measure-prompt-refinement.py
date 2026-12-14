"""Measure the delivered local API from a fresh client process, including long input."""
import json
from pathlib import Path
import time
import httpx

ideas = [
    "i want fix the login form dont change the colours",
    "make {{file}} load in 2 seconds. do not add dependencies",
    "in Atlas export {{report}} as CSV with 3 columns. keep offline support, never upload customer data and dont change the database schema",
    ("Improve the login screen without changing its colors. Keep the existing fields, labels and sign-in flow. "
     "Explain the proposed change before writing code. Preserve keyboard navigation and readable errors. "
     "Reuse existing components rather than introducing a framework. Keep current user data untouched. "
     "Check the result through the existing screen. " * 6)[:2000],
]
results = []
with httpx.Client(timeout=100) as client:
    for index, idea in enumerate(ideas):
        started = time.perf_counter()
        response = client.post("http://127.0.0.1:8768/api/v1/prompts/refine",
                               headers={"x-localpilot-client": "1"}, json={"text": idea})
        result = {"case": index, "input_chars": len(idea), "status": response.status_code,
                  "wall_seconds": round(time.perf_counter() - started, 2), "result": response.json()}
        results.append(result)
        print(json.dumps(result, ensure_ascii=False), flush=True)
Path(__file__).resolve().parents[1].joinpath(".screens/refinement-measurements.json").write_text(
    json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
raise SystemExit(0 if all(r["status"] == 200 for r in results) else 1)

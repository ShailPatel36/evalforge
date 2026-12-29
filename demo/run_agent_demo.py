"""Runs the multi-step agent, good and weak, against a running EvalForge and compares them.

Needs the stack from `docker compose up -d --build --wait` and the backend package installed.
With --ids, it uses the project that run_demo.py wrote there and adds its own IDs to the file.
Exits 0 only if the good agent passed every check and the weak one did worse.
"""

import argparse
import json
import sys
from pathlib import Path

import httpx
from run_demo import API, DEMO, must, project_key

CHECKS = ("task_success", "tool_path", "tool_schema", "step_budget", "error_recovery")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ids", type=Path, help="the JSON file that run_demo.py wrote")
    ids_file = parser.parse_args().ids
    ids = json.loads(ids_file.read_text(encoding="utf-8")) if ids_file else {}
    key = ids["key"] if ids else project_key()[1]

    version = must(key, "import", str(DEMO / "data" / "agent_v1.jsonl"), "--dataset", "agent")
    runs = {}
    for name in ("good", "weak"):
        print(f"\n== Running the {name} agent on 15 cases ==", flush=True)
        config = str(DEMO / "configs" / f"agent_{name}.json")
        runs[name] = must(key, "run", "--config", config, "--dataset-version", version, "--wait")
    if ids_file:
        ids["agent"] = {"dataset_version_id": version, "runs": runs}
        ids_file.write_text(json.dumps(ids, indent=2), encoding="utf-8")

    print("\n== weak compared with good ==", flush=True)
    print(must(key, "compare", runs["good"], runs["weak"]), flush=True)
    failed = {}
    for name, run_id in runs.items():
        reply = httpx.get(f"{API}/runs/{run_id}", headers={"Authorization": f"Bearer {key}"}, timeout=30)
        metrics = reply.raise_for_status().json()["summary"]["evaluators"]
        failed[name] = {c: metrics[c]["failed"] for c in CHECKS}
    print(f"\nFailed checks, good: {failed['good']}\nFailed checks, weak: {failed['weak']}")
    if any(failed["good"].values()) or not all(failed["weak"].values()):
        sys.exit("Unexpected: the good agent should fail no check, and the weak one should fail each at least once")


if __name__ == "__main__":
    main()

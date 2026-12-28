"""Runs the release story against a running EvalForge: a weak candidate is blocked, a repaired one passes.

Needs the stack from `docker compose up -d --build --wait` and the backend package installed.
Exits 0 only if the gate blocked the weak version and passed the repaired one.
"""

import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo"
REPORTS = ROOT / "reports"
API = os.environ.get("EVALFORGE_API_URL", "http://127.0.0.1:8020")
ADMIN_KEY = os.environ.get("EVALFORGE_ADMIN_KEY", "local-dev-admin-key")


def project_key() -> str:
    admin = httpx.Client(base_url=API, headers={"Authorization": f"Bearer {ADMIN_KEY}"}, timeout=30)
    name = f"Support demo {datetime.now(UTC):%Y-%m-%d %H:%M:%S}"
    project = admin.post("/projects", json={"name": name, "environment": "demo", "app_type": "rag"})
    project.raise_for_status()
    key = admin.post(f"/projects/{project.json()['id']}/api-keys", json={"scopes": ["read", "write"]})
    key.raise_for_status()
    return str(key.json()["key"])


def evalforge(key: str, *args: str) -> tuple[int, str]:
    env = os.environ | {"EVALFORGE_API_KEY": key, "EVALFORGE_API_URL": API, "PYTHONUTF8": "1"}
    done = subprocess.run(
        [sys.executable, "-m", "evalforge.cli", *args],
        env=env,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    return done.returncode, done.stdout.strip()


def must(key: str, *args: str) -> str:
    code, output = evalforge(key, *args)
    if code != 0:
        sys.exit(f"'evalforge {args[0]}' failed with exit code {code}")
    return output


def main() -> None:
    key = project_key()
    version = must(key, "import", str(DEMO / "data" / "support_v1.jsonl"), "--dataset", "support")
    runs = {}
    for name in ("good", "weak", "fixed"):
        print(f"\n== Running the {name} version on 100 cases ==", flush=True)
        config = str(DEMO / "configs" / f"{name}.json")
        runs[name] = must(key, "run", "--config", config, "--dataset-version", version, "--wait")

    exits = {}
    for name in ("weak", "fixed"):
        print(f"\n== {name} compared with good ==", flush=True)
        print(must(key, "compare", runs["good"], runs[name]), flush=True)
        exits[name], _ = evalforge(
            key,
            *("gate", "--candidate", runs[name], "--baseline", runs["good"]),
            *("--policy", str(DEMO / "policies" / "support.json")),
            *("--report", str(REPORTS / f"{name}.md")),
        )
        print(f"evalforge gate exit code: {exits[name]}", flush=True)
    print(f"\nReports are in {REPORTS}")
    if exits != {"weak": 1, "fixed": 0}:
        sys.exit("The gate did not behave as expected: weak should exit 1 and fixed 0")


if __name__ == "__main__":
    main()

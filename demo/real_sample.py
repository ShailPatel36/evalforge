"""A small sample with the real Gemini, on the free tier. It has its own stack and database:

docker compose -p evalforge-real -f docker-compose.yml -f docker-compose.real.yml up -d --build --wait

--plan prints the calls and makes none. --go PART starts one part. A part runs only once: asking again shows
the same runs, so nobody can repeat a run until its numbers look better.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from typing import Any

import httpx

os.environ.setdefault("EVALFORGE_API_URL", "http://127.0.0.1:8022")
from run_demo import API, DEMO, REPORTS, ROOT, must, project_key

IDS = REPORTS / "real-ids.json"
# Part: dataset, configurations, cases, app calls, judge calls
PARTS: dict[str, tuple[str, dict[str, str], int, int, int]] = {
    "try": ("real_sample_v1", {"good": "real_good"}, 1, 1, 2),
    "sample": ("real_sample_v1", {"good": "real_good", "weak": "real_weak"}, 10, 20, 40),
    "calibration": ("calibration_v1", {"good": "calibration_good", "weak": "calibration_weak"}, 24, 0, 96),
}
LIMITS = {"concurrency": 1, "timeout_s": 120, "max_retries": 0}
# Runs inside the worker, so these are the limits it really has. It never prints the key.
_ASK = """
import json, os
from datetime import datetime
from redis import Redis
from evalforge.llm.limiter import _RESET_ZONE
from evalforge.settings import get_settings
s = get_settings()
day = datetime.now(_RESET_ZONE).date().isoformat()
used = Redis.from_url(s.redis_url).get(f"evalforge:quota:{s.gemini_model}:day:{day}")
print(json.dumps({"provider": s.llm_provider, "judge": s.gemini_model, "rpm": s.llm_rpm, "rpd": s.llm_rpd,
    "used": int(used or 0), "app": os.environ["DEMO_GEMINI_MODEL"],
    "app_cap": int(os.environ["DEMO_GEMINI_MAX_CALLS"]), "key": bool(s.google_api_key.get_secret_value())}))
"""


def worker() -> dict[str, Any]:
    files = ("-f", "docker-compose.yml", "-f", "docker-compose.real.yml")
    command = [
        "docker",
        "compose",
        "-p",
        "evalforge-real",
        *files,
        "exec",
        "-T",
        "worker",
        "python",
        "-c",
        _ASK,
    ]
    done = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, text=True, check=True)
    limits: dict[str, Any] = json.loads(done.stdout.strip().splitlines()[-1])
    return limits


def check(part: str, has: dict[str, Any]) -> None:
    *_, app, judge = PARTS[part]
    if has["provider"] != "gemini":
        sys.exit("The worker does not use the gemini provider")
    if not has["key"]:
        sys.exit("The worker has no GOOGLE_API_KEY")
    if has["rpd"] - has["used"] < judge:
        sys.exit(
            f"{part} needs {judge} judge calls, and {has['rpd'] - has['used']} of {has['rpd']} are left today"
        )
    if has["app_cap"] < app:
        sys.exit(f"{part} needs {app} app calls, and the app may make {has['app_cap']}")


def run_part(part: str) -> None:
    dataset, configs, cases, _, _ = PARTS[part]
    ids: dict[str, Any] = json.loads(IDS.read_text(encoding="utf-8")) if IDS.exists() else {}
    if not ids:
        ids["project_id"], ids["key"] = project_key()
    if dataset not in ids:
        file = str(DEMO / "data" / f"{dataset}.jsonl")
        ids[dataset] = must(ids["key"], "import", file, "--dataset", dataset.removesuffix("_v1"))
    REPORTS.mkdir(exist_ok=True)
    IDS.write_text(json.dumps(ids, indent=2), encoding="utf-8")
    with httpx.Client(base_url=API, headers={"Authorization": f"Bearer {ids['key']}"}, timeout=60) as api:
        for name, config in configs.items():
            body = json.loads((DEMO / "configs" / f"{config}.json").read_text(encoding="utf-8"))
            saved = api.post("/configs", json=body).raise_for_status().json()["id"]
            order = {
                "dataset_version_id": ids[dataset],
                "config_id": saved,
                "limits": LIMITS | {"case_limit": cases},
            }
            made = api.post(
                "/runs", json=order, headers={"Idempotency-Key": f"{part}-{name}"}
            ).raise_for_status()
            run = made.json()["id"]
            print(f"{part}, {name}: run {run}", flush=True)
            while (state := api.get(f"/runs/{run}").raise_for_status().json())["status"] in (
                "queued",
                "running",
            ):
                time.sleep(3)
            ids.setdefault("runs", {}).setdefault(part, {})[name] = run
            IDS.write_text(json.dumps(ids, indent=2), encoding="utf-8")
            print(f"   {state['status']}: {state['progress']} {state['error'] or ''}", flush=True)
            report = api.get(f"/runs/{run}/export", params={"format": "markdown"}).raise_for_status().text
            (REPORTS / f"real-{part}-{name}.md").write_text(report, encoding="utf-8")
            if state["status"] != "completed":
                sys.exit(f"The {name} run did not complete, so nothing else was started")
    if part == "sample":
        print(must(ids["key"], "compare", ids["runs"][part]["good"], ids["runs"][part]["weak"]))


def main(args: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--plan", action="store_true", help="print the calls and make none")
    what.add_argument("--go", choices=PARTS, metavar="PART", help=", ".join(PARTS))
    given = parser.parse_args(args)
    if given.plan:
        for part, (dataset, configs, cases, app, judge) in PARTS.items():
            print(
                f"{part}: {cases} of {dataset}, {len(configs)} version(s): {app} app calls, {judge} judge calls"
            )
        return
    has = worker()
    print(f"Worker: {has}")
    check(given.go, has)
    run_part(given.go)


if __name__ == "__main__":
    main()

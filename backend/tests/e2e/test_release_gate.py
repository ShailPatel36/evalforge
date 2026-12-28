"""The whole product as separate processes: API, worker and command line, on 100 cases."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from sqlalchemy import text

from evalforge.db import get_engine

ROOT = Path(__file__).parents[3]
VERSIONS = ("good", "weak", "fixed")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Stack:
    def __init__(self, url, env, tmp):
        self.url, self.env, self.tmp = url, env, tmp

    def cli(self, *args):
        command = [sys.executable, "-m", "evalforge.cli", *args]
        return subprocess.run(
            command, env=self.env, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120
        )

    def output(self, *args):
        done = self.cli(*args)
        assert done.returncode == 0, done.stderr
        return done.stdout.strip()

    def gate(self, candidate, baseline):
        report = self.tmp / f"{candidate}.json"
        policy = str(ROOT / "demo" / "policies" / "support.json")
        done = self.cli(
            "gate",
            "--candidate",
            candidate,
            "--baseline",
            baseline,
            "--policy",
            policy,
            "--report",
            str(report),
        )
        return done, json.loads(report.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def stack(_migrated, tmp_path_factory):
    with get_engine().begin() as conn:
        conn.execute(text("truncate projects cascade"))
    port, tmp = free_port(), tmp_path_factory.mktemp("e2e")
    url = f"http://127.0.0.1:{port}"
    env = os.environ | {
        "EVALFORGE_PORT": str(port),
        "EVALFORGE_API_URL": url,
        "EVALFORGE_CALLABLE_ALLOWLIST": json.dumps(
            [f"demo.support_assistant.app:answer_{v}" for v in VERSIONS]
        ),
        "PYTHONPATH": str(ROOT),
        "PYTHONUTF8": "1",
    }
    logs = [open(tmp / f"{n}.log", "w", encoding="utf-8") for n in ("api", "worker")]  # noqa: SIM115
    processes = [
        subprocess.Popen([sys.executable, "-m", m], env=env, cwd=ROOT, stdout=log, stderr=log)
        for m, log in zip(("evalforge.api.app", "evalforge.runs.worker"), logs, strict=True)
    ]
    try:
        admin = httpx.Client(base_url=url, headers={"Authorization": "Bearer test-admin-key"})
        for _ in range(150):
            try:
                if admin.get("/health").status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.2)
        project = admin.post(
            "/projects", json={"name": "Demo", "environment": "ci", "app_type": "rag"}
        ).json()
        key = admin.post(f"/projects/{project['id']}/api-keys", json={"scopes": ["read", "write"]}).json()[
            "key"
        ]
        yield Stack(url, env | {"EVALFORGE_API_KEY": key}, tmp)
    finally:
        for p in processes:
            p.terminate()
        for p in processes:
            p.wait(10)
        for log in logs:
            log.close()


@pytest.fixture(scope="module")
def runs(stack):
    version = stack.output("import", str(ROOT / "demo/data/support_v1.jsonl"), "--dataset", "support")
    started = {
        v: stack.output("run", "--config", str(ROOT / f"demo/configs/{v}.json"), "--dataset-version", version)
        for v in VERSIONS
    }
    client = httpx.Client(
        base_url=stack.url, headers={"Authorization": f"Bearer {stack.env['EVALFORGE_API_KEY']}"}
    )
    deadline = time.monotonic() + 120
    for run_id in started.values():
        while client.get(f"/runs/{run_id}").json()["status"] in ("queued", "running"):
            assert time.monotonic() < deadline, "runs did not finish"
            time.sleep(0.5)
    return started


def test_weak_fails_then_fixed_passes(stack, runs):
    weak, report = stack.gate(runs["weak"], runs["good"])
    assert weak.returncode == 1, weak.stderr
    assert report["comparison"]["paired_cases"] == 100 and report["simulated"] is True
    assert report["comparison"]["regressions"]
    assert all(r["candidate_trace_id"] for r in report["comparison"]["regressions"])
    failed = {c["name"] for c in report["gate"]["checks"] if c["status"] != "pass"}
    assert {"min_pass_rate:judge_correctness", "min_pass_rate:judge_groundedness", "critical_cases"} <= failed
    verdicts = {m["name"]: m["verdict"] for m in report["comparison"]["metrics"]}
    assert verdicts["judge_correctness"] == "regressed"

    fixed, report = stack.gate(runs["fixed"], runs["good"])
    assert fixed.returncode == 0, fixed.stderr
    assert report["gate"]["passed"] is True and report["summary"]["succeeded"] == 100


def test_compare_prints_a_verdict(stack, runs):
    assert "regressed" in stack.output("compare", runs["good"], runs["weak"])


def test_unknown_run_exits_2(stack):
    policy = str(ROOT / "demo" / "policies" / "support.json")
    done = stack.cli("gate", "--candidate", "00000000-0000-0000-0000-000000000000", "--policy", policy)
    assert done.returncode == 2 and "not found" in done.stderr

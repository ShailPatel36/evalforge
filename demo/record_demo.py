"""Saves the demo project as files, for the public demo that runs without a server.

Needs a running stack that holds the demo (see "Browser tests" in the README). It only reads, with a key that it makes
and revokes. It saves the chosen runs and what they used, and stops if anything looks private.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from evalforge.tracing.redact import has_secret

ROOT = Path(__file__).resolve().parents[1]
FORMATS = ("markdown", "json", "csv")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_SHOP = "security@example.com"  # the made-up shop's own address, on a domain nobody can own
_FOLDER = re.compile(r"[A-Za-z]:\\+Users\\|/(?:home|Users)/\w", re.IGNORECASE)


@dataclass(frozen=True)
class Source:
    """The runs to save from one project of one running stack."""

    api: str
    admin_key: str
    project_id: str
    runs: Sequence[str]
    exports: bool = True


def client(url: str, key: str) -> httpx.Client:
    return httpx.Client(base_url=url, headers={"Authorization": f"Bearer {key}"}, timeout=60)


def _texts(value: Any, at: str) -> Iterator[tuple[str, str]]:
    if isinstance(value, dict):
        for k, v in value.items():
            yield f"{at} (a field name)", str(k)
            yield from _texts(v, f"{at} > {k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _texts(v, f"{at} > {i}")
    elif isinstance(value, str):
        yield at, value


def check_safe(value: Any, private: Sequence[str] = (), at: str = "") -> list[str]:
    """Where something private was found, and of what kind. The text itself is never repeated."""
    found = []
    for place, text in _texts(value, at):
        if has_secret(text) or any(p in text for p in private):
            found.append(f"{place}: a key, a password or a private name")
        if any(e != _SHOP for e in _EMAIL.findall(text)):
            found.append(f"{place}: an email address")
        if _FOLDER.search(text):
            found.append(f"{place}: a user's folder")
    return found


def get(http: httpx.Client, path: str, **query: str) -> Any:
    return http.get(path, params=query or None).raise_for_status().json()


def whole(http: httpx.Client, path: str, **query: str) -> Any:
    """A list with all its pages in one."""
    page = get(http, path, limit="200", **query)
    while page["next_cursor"]:
        more = get(http, path, limit="200", cursor=page["next_cursor"], **query)
        page["items"] += more["items"]
        page["next_cursor"] = more["next_cursor"]
        if "lineage" in page:
            page["lineage"] |= more["lineage"]
    return page


class Recorder:
    def __init__(self, http: httpx.Client, source: Source) -> None:
        self.http, self.source = http, source
        self.replies: dict[str, Any] = {}
        self.files: dict[str, Any] = {}

    def get(self, path: str, **query: str) -> Any:
        return get(self.http, path, **query)

    def whole(self, path: str, **query: str) -> Any:
        return whole(self.http, path, **query)

    def keep(self, path: str) -> Any:
        self.replies[path] = self.get(path)
        return self.replies[path]

    def keep_list(self, path: str, wanted: set[str] | None = None) -> list[Any]:
        page = self.whole(path)
        if wanted is not None:
            page["items"] = [i for i in page["items"] if i["id"] in wanted]
        self.replies[path] = page
        return list(page["items"])

    def many(self, path: str, ids: list[str]) -> dict[str, Any]:
        with ThreadPoolExecutor(4) as pool:
            return dict(zip(ids, pool.map(lambda i: self.get(path + i), ids), strict=True))

    def names(self) -> list[str]:
        """People named in reviews. Reviews are not saved, and their names must not appear elsewhere."""
        return [name for s in self.whole("/review-sets")["items"] for name in s["reviewers"]]

    def run(self, run_id: str) -> list[str]:
        self.keep(f"/runs/{run_id}")
        decisions = self.keep_list(f"/runs/{run_id}/gate-results")
        cases = self.keep_list(f"/runs/{run_id}/cases")
        self.files[f"cases/{run_id}.json"] = self.many("/run-cases/", [c["run_case_id"] for c in cases])
        traces = [c["trace_id"] for c in cases if c["trace_id"]]
        self.files[f"traces/{run_id}.json"] = self.many("/traces/", traces)
        if self.source.exports:
            self.export(run_id, decisions)
        return traces

    def export(self, run_id: str, decisions: list[Any]) -> None:
        shown = {"gate_result_id": decisions[0]["id"]} if decisions else {}  # the decision the page shows
        exports = {}
        for name in FORMATS:
            reply = self.http.get(f"/runs/{run_id}/export", params={"format": name, **shown})
            reply.raise_for_status()
            exports[name] = {
                "type": reply.headers.get("Content-Type", "text/plain"),
                "disposition": reply.headers["Content-Disposition"],
                "text": reply.text,
            }
        self.files[f"exports/{run_id}.json"] = exports

    def all(self) -> None:
        chosen = set(self.source.runs)
        self.keep("/evaluators")
        runs = self.keep_list("/runs", chosen)
        if len(runs) != len(chosen):
            sys.exit("A chosen run is not in the project")
        traces = {t for r in runs for t in self.run(r["id"])}
        self.keep_list("/traces", traces)
        versions = {r["dataset_version_id"] for r in runs}
        for version in sorted(versions):
            self.keep(f"/dataset-versions/{version}")
            self.keep_list(f"/dataset-versions/{version}/cases")
        page = self.whole("/datasets")
        page["items"] = [d for d in page["items"] if versions & {v["id"] for v in d["versions"]}]
        self.replies["/datasets"] = page
        used = {self.replies[f"/runs/{r['id']}"]["config_id"] for r in runs}
        configs = self.keep_list("/configs", used)
        for config in configs:
            self.keep(f"/configs/{config['id']}")
        for policy in self.keep_list("/gate-policies"):
            self.keep(f"/gate-policies/{policy['id']}")
        for a in runs:
            for b in runs:
                if a["id"] != b["id"] and a["dataset_version_id"] == b["dataset_version_id"]:
                    self.keep(f"/comparisons?baseline={a['id']}&candidate={b['id']}")
        for path in ("/review-sets", "/case-proposals"):
            self.replies[path] = {"items": [], "next_cursor": None}


def record(
    sources: Sequence[Source],
    out: Path,
    meta: dict[str, Any],
    checks: Sequence[tuple[str, dict[str, str]]] = (),
) -> None:
    """`checks` are filtered lists of the first project. The dashboard's tests hold their own filters against them."""
    replies: dict[str, Any] = {}
    files: dict[str, Any] = {}
    private: list[str] = []
    for source in sources:
        with client(source.api, source.admin_key) as admin:
            keys = f"/projects/{source.project_id}/api-keys"
            name = f"Demo recorder {uuid.uuid4()}"
            key = admin.post(keys, json={"scopes": ["read"], "name": name}).raise_for_status().json()["key"]
            try:
                with client(source.api, key) as http:
                    recorder = Recorder(http, source)
                    recorder.all()
                    private += [source.admin_key, key, *recorder.names()]
                    if source is sources[0]:
                        files["checks.json"] = []
                        for path, query in checks:
                            page = recorder.whole(path, **query)
                            ids = [i.get("run_case_id") or i.get("id") or i["case_id"] for i in page["items"]]
                            counts = {k: page[k] for k in ("matched", "total") if k in page}
                            files["checks.json"].append({"path": path, "query": query, "ids": ids, **counts})
            finally:
                key_id = next(k["id"] for k in whole(admin, keys)["items"] if k["name"] == name)
                admin.post(f"{keys}/{key_id}/revoke").raise_for_status()
            project = f"/projects/{source.project_id}"
            recorder.replies[project] = get(admin, project)
        replies[source.project_id] = recorder.replies
        files |= recorder.files
    files |= {"replies.json": replies, "meta.json": meta}

    found = [problem for name, value in files.items() for problem in check_safe(value, private, name)]
    if found:
        sys.exit("Nothing was saved. Remove these first:\n" + "\n".join(found[:20]))
    if out.exists():
        shutil.rmtree(out)
    for name, value in files.items():
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        path.write_text(text + "\n", encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ids", type=Path, default=ROOT / "reports" / "demo-ids.json")
    parser.add_argument("--api", default=os.environ.get("EVALFORGE_API_URL", "http://127.0.0.1:8021"))
    parser.add_argument("--real-ids", type=Path, help="reports/real-ids.json, to add the Gemini sample")
    parser.add_argument("--real-api", default="http://127.0.0.1:8022")
    parser.add_argument("--out", type=Path, default=ROOT / "frontend" / "demo-data")
    args = parser.parse_args()
    admin_key = os.environ.get("EVALFORGE_ADMIN_KEY", "local-dev-admin-key")

    demo = json.loads(args.ids.read_text(encoding="utf-8"))
    runs, agent = demo["runs"], demo["agent"]["runs"]
    sources = [Source(args.api, admin_key, demo["project_id"], [*runs.values(), *agent.values()])]
    tour: dict[str, Any] = {"project": demo["project_id"], **runs, "agent": agent, "real": None}
    if args.real_ids:
        real = json.loads(args.real_ids.read_text(encoding="utf-8"))
        sample = real["runs"]["sample"]
        # Its reports quote the first calibration round, which is no proof of anything. See docs/PROGRESS.md.
        sources.append(Source(args.real_api, admin_key, real["project_id"], list(sample.values()), False))
        tour["real"] = {"project": real["project_id"], **sample}
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    meta = {"recorded": datetime.now(UTC).date().isoformat(), "commit": commit.stdout.strip(), "tour": tour}

    cases = f"/runs/{runs['weak']}/cases"
    version = f"/dataset-versions/{demo['dataset_version_id']}/cases"
    record(sources, args.out, meta, [
        (cases, {}),
        (cases, {"tag": "critical"}),
        (cases, {"status": "succeeded"}),
        (cases, {"status": "app_failed"}),
        (cases, {"cause": "retrieval_miss"}),
        (cases, {"cause": "wrong_tool_use", "tag": "critical"}),
        (cases, {"evaluator": "judge_groundedness", "result": "fail"}),
        (cases, {"evaluator": "tool_arguments", "result": "not_applicable"}),
        (cases, {"evaluator": "tool_arguments", "result": "missing"}),
        (cases, {"evaluator": "judge_correctness", "result": "pass", "cause": "unsupported_claim"}),
        ("/runs", {"status": "completed"}),
        ("/runs", {"dataset_version_id": demo["agent"]["dataset_version_id"]}),
        ("/traces", {"status": "error"}),
        (version, {"tag": "critical"}),
        ("/configs", {"name": "support-assistant"}),
        ("/gate-policies", {"name": "nothing-like-this"}),
    ])  # fmt: skip
    sizes = [f.stat().st_size for f in args.out.rglob("*.json")]
    print(f"Saved {len(sizes)} files, {sum(sizes) / 1e6:.1f} MB. Largest {max(sizes) / 1e6:.1f} MB.")


if __name__ == "__main__":
    main()

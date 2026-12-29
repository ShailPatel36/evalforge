"""Times the read routes the dashboard uses. Needs a project that holds at least one finished run.

EVALFORGE_API_KEY=... python scripts/measure_api.py [http://127.0.0.1:8020]
"""

import os
import sys
import time
from urllib.parse import quote

import httpx
import numpy as np

CALLS = 60
LIMIT_MS = 500


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8020"
    headers = {"Authorization": f"Bearer {os.environ['EVALFORGE_API_KEY']}"}
    with httpx.Client(base_url=url, headers=headers, timeout=30) as api:

        def get(path: str) -> dict:
            return api.get(path).raise_for_status().json()

        runs = get("/runs?status=completed")["items"]
        run = max(runs, key=lambda r: r["progress"]["total"])
        same = [r["id"] for r in runs if r["dataset_version_id"] == run["dataset_version_id"]]
        case = get(f"/runs/{run['id']}/cases")["items"][0]
        first = next(iter(run["evaluators"]))
        paths = {
            "runs": "/runs",
            "run": f"/runs/{run['id']}",
            "run cases": f"/runs/{run['id']}/cases?limit=100",
            "run cases, filtered": f"/runs/{run['id']}/cases?evaluator={first}&result=fail",
            "run cases, by cause": f"/runs/{run['id']}/cases?cause=retrieval_miss",
            "gate results": f"/runs/{run['id']}/gate-results",
            "one case": f"/run-cases/{case['run_case_id']}",
            "comparison": f"/comparisons?baseline={same[-1]}&candidate={same[0]}",
            "traces": "/traces",
            "one trace": f"/traces/{case['trace_id']}",
            "datasets": "/datasets",
            "dataset cases": f"/dataset-versions/{run['dataset_version_id']}/cases?limit=100",
            "configs": "/configs",
            "policies": "/gate-policies",
        }
        if proposals := get("/case-proposals")["items"]:
            paths |= {
                "case proposals": "/case-proposals",
                "one proposal": f"/case-proposals/{proposals[0]['id']}",
                "case draft": f"/traces/{case['trace_id']}/case-draft",
            }
        if reviews := get("/review-sets")["items"]:
            review = max(reviews, key=lambda r: r["items"])
            who = quote(review["reviewers"][0])
            answers = f"/review-sets/{review['id']}/items?reviewer={who}"
            paths |= {
                "reviews": "/review-sets",
                "review answers": answers,
                "agreement": f"/review-sets/{review['id']}/agreement",
                "one answer to rate": f"/review-items/{get(answers)[0]['id']}?reviewer={who}",
            }
        print(
            f"{run['progress']['total']} cases, {len(runs)} finished runs, {CALLS} calls each, one at a time"
        )
        slowest = 0.0
        for name, path in paths.items():
            get(path)  # the first call warms the database cache and is not counted
            times = []
            for _ in range(CALLS):
                started = time.perf_counter()
                get(path)
                times.append((time.perf_counter() - started) * 1000)
            p50, p95 = np.percentile(times, [50, 95])
            slowest = max(slowest, p95)
            print(f"{name:22} p50 {p50:6.0f} ms   p95 {p95:6.0f} ms")
    print(f"slowest p95: {slowest:.0f} ms (limit {LIMIT_MS} ms)")
    return 0 if slowest < LIMIT_MS else 1


if __name__ == "__main__":
    sys.exit(main())

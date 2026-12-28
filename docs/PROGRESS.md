# Progress

Only tested work is listed as done.

## Phase 1: engine and gate (built 2026-12-27)

Done: projects and keys, dataset import and versions, app adapters, traces with redaction, rule and judge evaluators,
resumable runs, metrics, paired comparison, release gate, reports, HTTP API, command line, demo assistant with 100 cases.

### Demo result

`python demo/run_demo.py` on a new, empty Docker stack. **Simulated:** the answers and the judge come from the offline
mock. The search misses and wrong tool calls are real behaviour of the demo code.

| Measure | good | weak | fixed |
|---|---|---|---|
| Correct | 99 of 100 | 48 of 100 | 99 of 100 |
| Grounded | 100 of 100 | 65 of 100 | 100 of 100 |
| Right tool calls | 27 of 27 | 22 of 27 | 27 of 27 |
| Change in correctness (95% interval) | | -51 points (-60 to -41) | 0 |
| Gate exit code | | 1, blocked | 0, passed |

The one miss in good and fixed is case S023: the right article is found, but the wrong sentences are picked.

### API response times

60 requests each, one at a time, on a development laptop with a 100-case run. The PRD's target is p95 under 500 ms.

| Request | p50 | p95 |
|---|---|---|
| run summary | 31 ms | 94 ms |
| case list | 20 ms | 25 ms |
| case detail | 11 ms | 15 ms |
| trace | 9 ms | 15 ms |
| comparison | 150 ms | 219 ms |

### GitHub Actions

First run on 2026-12-28: all 371 tests passed, and the gate job blocked the weak version and passed the fixed one. GitHub
warns that `actions/checkout@v4` and `actions/setup-python@v5` use an old Node.js version, so they need an update.

### Not tested yet

- Real Gemini calls. The code is tested against a stand-in; the free-tier sample belongs to Phase 3.
- Large datasets, many simultaneous users, and response times under load.

### Known limits

- There is no API route to revoke a key or to list runs. Both belong with the dashboard.
- A cost or token ceiling can be passed by up to `concurrency` cases, because it is checked before each case.
- A Python adapter call that times out is abandoned, not stopped. Use a REST adapter for apps that may hang.
- Redaction finds common patterns only, and does not touch the dataset text you upload.

### Small problems found in review, not fixed yet

- CSV rows made only of commas, which Excel can leave at the end, are reported as errors and stop the import.
- The REST timeout applies to each read, so an app that sends its reply very slowly can take longer than the limit.
- Every Gemini "too many requests" reply is treated as the daily limit. Fix before the real Gemini sample.
- `evalforge import` exits 1 for a bad file, although 1 is described as a failed gate or run.
- Command-line usage mistakes print "unexpected problem". The exit code, 2, is right.
- Sending the same trace again can add new spans, although the API docs say a repeat changes nothing.
- Links and images inside an app's answer stay active in Markdown reports.
- The worker container does not restart by itself after a crash.
- Test slots above 15 have no Redis database.

## Next

- Phase 2: dashboard
- Phase 3: RAG diagnosis, agent checks, calibration with human ratings, real Gemini sample
- Phase 4: public view-only demo, screenshots, diagram, demo script

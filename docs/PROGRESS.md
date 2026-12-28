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

### GitHub Actions

First run on 2026-12-28: all 371 tests passed, and the gate job blocked the weak version and passed the fixed one.

### Known limits of the engine

- A cost or token ceiling can be passed by up to `concurrency` cases, because it is checked before each case.
- A Python adapter call that times out is abandoned, not stopped. Use a REST adapter for apps that may hang.
- Redaction finds common patterns only, and does not touch the dataset text you upload.

## Phase 2: dashboard (built 2026-12-28)

Done: sign-in with a session cookie, projects, run list and run page with live progress and cancel, case and trace
explorer, comparison, release gate with policies and decision history, export, dataset import and versions, manual
cases, configurations, starting runs, keys and archiving. What it can do is listed in the [README](../README.md).

### Browser tests

51 Playwright tests passed on a new, empty Docker stack:

- **The release story:** sign in, find why case S015 failed, see that weak is worse than good, see the gate block weak
  and pass fixed, and export the result.
- **From nothing:** create a project, import and publish cases, save a configuration and a policy, run it, and check
  the gate.
- **Sessions:** signing out ends the session on the server. A revoked key leads to sign-in and back to the same page.
- **Keyboard:** sign in, skip to the content, open and close a dialog without a mouse.
- **Accessibility:** every page and five dialogs, in light and dark, have no axe violations. No page scrolls sideways
  at 375 or 320 px. Automatic scans find only part of all accessibility problems.

Every browser test also fails if a page breaks or asks another host for anything.

### API response times

60 requests each, one at a time, on a development laptop with 100-case runs. The PRD's target is p95 under 500 ms.

| Request | p50 | p95 |
|---|---|---|
| run list | 14 ms | 17 ms |
| run summary | 37 ms | 121 ms |
| case list, 100 cases | 33 ms | 66 ms |
| one case | 10 ms | 12 ms |
| one trace | 9 ms | 12 ms |
| comparison | 57 ms | 136 ms |

Seven other read routes had a p95 of 26 ms or less.

### Not tested yet

- The new GitHub Actions steps for the browser tests. They have not run on GitHub yet.
- Real Gemini calls. The code is tested against a stand-in; the free-tier sample belongs to Phase 3.
- Large datasets, many simultaneous users, and response times under load.
- A screen reader used by a person, and browsers other than Chromium.

### Known limits of the dashboard

- Whole numbers above 9,007,199,254,740,991 in case metadata lose digits when imported in the dashboard. The command
  line keeps them.
- A file just under 10 MB can pass the check and still be refused at the import step.
- Previous and next on a case page load the case list 100 at a time, which is slow in runs with thousands of cases.
- The run pickers list the newest 200 runs.

## Next

- Phase 3: RAG diagnosis, agent checks, calibration with human ratings, real Gemini sample
- Phase 4: public view-only demo, screenshots, diagram, demo script

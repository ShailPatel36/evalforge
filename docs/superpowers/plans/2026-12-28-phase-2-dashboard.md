# Phase 2: Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Everything Phase 1 does from the command line can be done and understood in a browser: start a run, see why cases failed, compare two runs, and read the release decision.

**Architecture:** A React single-page app in `frontend/`, built to static files and served by the existing FastAPI process under `/app/`. It is a client of the public API and never reads the database. Where a screen needs data the API does not offer, the API gains a route. The browser signs in once with an API key and then holds an HttpOnly session cookie, so page scripts never see the key.

**Tech Stack:** React 19, TypeScript, Vite, React Router, TanStack Query, openapi-typescript (types generated from the API), plain CSS with variables, Vitest with Testing Library, Playwright with axe. Backend as in Phase 1.

**Spec:** `docs/superpowers/specs/2026-12-27-evalforge-design.md` (phase 2) and the PRD it names: FR-01 to 04, 07, 09, 15 to 18, and the export half of FR-20.

## Decisions for Shail to check

Made by Claude while planning. Each is cheap to change now and dearer later.

| Decision | Why | Other choice |
|---|---|---|
| Vite, not Next.js (CareFlow uses Next.js) | The API already serves everything; a second server adds nothing here | Next.js, for the same tools as CareFlow |
| Pages live under `/app/` | The API already uses `/runs/{id}`; moving it would break the command line | Move the API to `/api/` |
| Sign in by pasting a key; no user accounts | The design leaves team roles out | User names and passwords |
| Light and dark themes, dense tables, no chart library | It is a debugging tool; the only drawings needed are two small SVGs | Bigger charts |
| Desktop first, usable from 375 px wide | People debug at a desk, and may show it on a phone | Full phone design |
| npm packages from the public registry, and Playwright's Chromium browser if it is not on this computer yet | Needed to build and test the pages | None that tests in a real browser |
| Work stops once, after Task 5, for Shail's OK on the look | Restyling two screens is cheap and restyling eleven is not | Build all screens first |

## Global Constraints

- Everything in Phase 1's Global Constraints still holds: free tier only, no Gemini calls in tests or CI, synthetic data only, another project's row returns 404, commit on `main` after each task, never push without Shail's OK.
- Every screen that shows a score, cost, token count or latency from the mock shows the word "Simulated" next to it.
- Missing is shown as "Not available" with the reason. It is never shown as 0, 0% or an empty cell.
- Every rate shows its denominator: "48 of 100", not only "48%".
- "App failed", "Evaluation error", "Failed" and "Not applicable" are four different labels everywhere.
- Costs are labelled "estimated".
- The verdict words are the API's: improved, regressed, inconclusive, unavailable. Inconclusive is never green.
- Status is never shown by colour alone.
- Text from an app, a judge or a dataset is rendered as plain text. `dangerouslySetInnerHTML` is banned by lint.
- An archived project shows a "Read-only" notice and no write buttons.
- WCAG 2.2 AA: keyboard reachable, visible focus, 4.5:1 text contrast, no axe violations.
- No fonts, scripts or analytics from other hosts.
- Dashboard API p95 under 500 ms on the 100-case runs, measured before it is claimed.
- Dev server port 5180. Playwright uses its own Compose project, never the development database.

## Review Focus

1. A run finishes, fails or is cancelled while its page is open: the page updates by itself, then stops asking. Task 5.
2. A filter matches nothing: the page says so and still shows the run's full totals. Task 5.
3. The session ends, or its key is revoked, with a page open: the user returns to sign-in and then back to the same page. Task 4.
4. An answer holds HTML, a 100 KB line or right-to-left text: it shows as text and the layout holds. Task 6.
5. Two runs from different dataset versions are picked: the page explains why they cannot be compared and offers runs that can. Task 7.

## What the main screens show

```
Run: support-assistant v2                        Completed   Simulated
Dataset support v1 (holdout), 100 cases          [Compare] [Check gate] [Export v]

Answered 100 of 100    App failures 0    Skipped 0
p50 567 ms    p95 714 ms    Tokens 20,947 in / 2,528 out    Estimated cost $0.0126

Evaluator        Passed       Coverage      Evaluation errors   Not applicable
Correctness      48 of 100    100 of 100    0                   0
Groundedness     65 of 100    100 of 100    0                   0
Tool arguments   22 of 27     27 of 27      0                   73

Cases   Tag [all v]  App status [all v]  Evaluator [Correctness v] Result [failed v]
Showing 52 of 100
S009  critical   Failed   Expected words not in the answer: 30, days      567 ms  >
```

```
Compare   Baseline [support-assistant v1 v]   Candidate [support-assistant v2 v]
100 paired cases, 0 left out

Correctness    99%  ->  48%    -51 points   |---#---|            |        Regressed
                                          -60      -41           0        0 won, 51 lost, 49 same
```

## File Structure

```
backend/src/evalforge/
  sessions.py                      create, find and end browser sessions
  api/deps.py                      accepts a key or a session cookie
  api/static.py                    serves the built app under /app/
  api/routes/{sessions,configs,policies}.py   configs and policies move out of runs.py
  analysis/listing.py              one-query summaries for the run list
backend/migrations/versions/{0007_dashboard,0008_listing_indexes}.py
frontend/
  package.json  vite.config.ts  tsconfig.json  eslint.config.js  index.html
  src/main.tsx  src/router.tsx  src/styles.css
  src/api/{client.ts,schema.d.ts,queries.ts}
  src/lib/format.ts                every number, rate, date and "Not available"
  src/components/                  AppShell, StatusLabel, SimulatedLabel, Rate, DataTable,
                                   Pager, EmptyState, ErrorNotice, PlainText, Field, Dialog
  src/pages/{sign-in,projects,runs,run,run-case,compare,traces,trace,datasets,dataset,
             configs,policies,settings}/
  e2e/{global-setup.ts,release.spec.ts,a11y.spec.ts}
```

---

### Task 1: Browser sessions and key management

**Files:** Create `sessions.py`, `api/routes/sessions.py`, migration `0007_dashboard.py`. Modify `models.py`, `projects.py`, `api/deps.py`, `api/app.py`, `api/routes/projects.py`, `api/schemas.py`. Test `tests/integration/test_sessions.py`.

**Interfaces:**
- Produces: table `sessions(id, created_at, token_hash unique, api_key_id null FK, admin_digest null, expires_at)`; `api_keys` gains `name` and `last4`, both text with default `''`.
- `create_session(db, plain_key: str) -> tuple[str, Principal]`, `principal_for_session(db, token: str) -> Principal`, `end_session(db, token: str) -> None`.
- `POST /session {key}` returns 201 `{admin, scopes, project}` and sets the cookie; `GET /session` returns the same body; `DELETE /session` returns 204.
- `GET /projects/{id}/api-keys` returns items `{id, name, last4, scopes, created_at, revoked_at}`; `POST` accepts an optional `name`; `POST /projects/{id}/api-keys/{key_id}/revoke` is safe to repeat.

Rules: the cookie is `evalforge_session`, HttpOnly, SameSite=Strict, Path=/, 12 hours, and Secure on https. Only its hash is stored. An `Authorization` header wins over a cookie. SameSite does not separate two apps on different local ports, so a cookie request that is not GET must also send `X-EvalForge: dashboard`, or it gets 403.

- [ ] **Step 1: Write the failing tests**

```python
def test_cookie_works_like_the_key(browser, project_key):
    r = browser.post("/session", json={"key": project_key})
    cookie = r.headers["set-cookie"].lower()
    assert r.status_code == 201 and "httponly" in cookie and "samesite=strict" in cookie
    assert project_key not in r.text and browser.get("/datasets").status_code == 200

def test_write_with_a_cookie_needs_the_dashboard_header(signed_in):
    assert signed_in.post("/datasets", json={"name": "a"}).status_code == 403
    assert signed_in.post("/datasets", json={"name": "a"}, headers={"X-EvalForge": "dashboard"}).status_code == 201

@pytest.mark.parametrize("end", ["sign_out", "revoke_key", "expire", "change_admin_key"])
def test_session_ends(end): ...            # each one: the next GET /datasets is 401

def test_wrong_key_is_401_and_sets_no_cookie(browser): ...
def test_session_cannot_reach_another_project(signed_in, other_project): ...   # 404
def test_revoked_key_is_401_and_listed_as_revoked(admin): ...
def test_key_list_never_contains_a_key_or_its_hash(admin): ...
def test_project_key_cannot_list_or_revoke_keys(client): ...                   # 403
```

- [ ] **Step 2:** Run `pytest tests/integration/test_sessions.py`. Expected: fails, `/session` is 404.
- [ ] **Step 3:** Implement. Extend `get_principal` in `deps.py`; no route checks cookies itself.
- [ ] **Step 4:** Run the same command, then the whole suite. Expected: all pass.
- [ ] **Step 5:** Commit `feat: browser sessions and API key list and revoke`.

### Task 2: Read routes for datasets, configs, policies and traces

**Files:** Create `api/routes/configs.py`, `api/routes/policies.py`. Modify `api/paging.py`, `api/routes/{datasets,runs,traces}.py`, `api/schemas.py`. Test `tests/integration/test_read_routes.py`, `test_isolation.py`.

**Interfaces:**
- Produces: `paginate(..., descending: bool = False)`.
- `GET /dataset-versions/{id}`; `GET /dataset-versions/{id}/cases?tag=` with `items` as `CaseIn`, plus `matched` and `total`.
- `GET /configs?name=` and `GET /gate-policies?name=`, newest first; `GET /configs/{id}`; `GET /gate-policies/{id}`. Items are `VersionedOut` plus `created_at`.
- `GET /evaluators` returns `[{name, kind: "rule"|"judge", description, params_schema}]`.
- `GET /traces?status=&since=` newest first, items `TraceOut` without `input` and `output`.

- [ ] **Step 1: Write the failing tests**

```python
def test_newest_first_paging_visits_every_row_once(client):
    make_configs(client, 7)
    seen = walk(client, "/configs", limit=3)
    assert len(seen) == len(set(seen)) == 7 and seen == sorted(seen, key=created, reverse=True)

def test_version_cases_filter_keeps_the_total(client): ...  # tag=critical: matched 1, total 10
def test_evaluator_catalogue_matches_the_registry(client): ...  # 8 rules, 4 judges, each with a schema
def test_trace_list_has_no_input_or_output(client): ...
```

Add every new ID route to `REQUESTS` in `test_isolation.py`, and check that each list is empty for the other project.

- [ ] **Step 2:** Run both files. Expected: fail with 404 or 405.
- [ ] **Step 3:** Implement. Evaluator descriptions are the first line of each class docstring; add the missing ones.
- [ ] **Step 4:** Run the whole suite. Expected: all pass.
- [ ] **Step 5:** Commit `feat: list and read routes for the dashboard`.

### Task 3: Run list, result filters and gate history

**Files:** Create `analysis/listing.py`, `backend/scripts/measure_api.py`. Modify `api/routes/runs.py`, `api/schemas.py`, migration `0008_listing_indexes.py` (indexes on `runs(project_id, created_at)` and `traces(project_id, started_at)`). Test `tests/integration/test_run_list.py`.

**Interfaces:**
- `GET /runs?status=&dataset_version_id=` newest first, items: `{id, status, stop_reason, created_at, finished_at, dataset: {name, version}, config: {name, version}, progress, evaluators: {name: {passed, scored}}, gate: "pass"|"fail"|null, simulated}`. `gate` is the latest result with this run as candidate.
- `GET /runs/{id}?tag=` limits `summary` to a tag; `summary.dataset_cases` stays the full count.
- `GET /runs/{id}/cases` also accepts `evaluator=` with `result=pass|fail|error|not_applicable|missing`. One without the other is 422.
- `GET /runs/{id}/gate-results`, newest first; `GET /gate-results/{id}`.

- [ ] **Step 1: Write the failing tests**

```python
def test_list_numbers_match_the_run_page(client, finished_run):
    row = client.get("/runs").json()["items"][0]
    metric = client.get(f"/runs/{finished_run}").json()["summary"]["evaluators"]["judge_correctness"]
    assert row["evaluators"]["judge_correctness"] == {
        "passed": metric["passed"], "scored": metric["passed"] + metric["failed"]}

def test_list_uses_a_fixed_number_of_queries(client): ...    # same SQL count for 1 run and 20
def test_result_filter(client): ...            # result=fail: matched is summary.failed, total is all cases
def test_missing_filter_finds_cases_with_no_result(client): ...  # app failures and skipped cases
def test_unknown_tag_gives_an_empty_summary_not_zero_rates(client): ...  # pass_rate None, cases_total 0
def test_gate_history_keeps_every_decision(client): ...      # two gates: 2 items, list shows the newest
```

- [ ] **Step 2:** Run the file. Expected: fails.
- [ ] **Step 3:** Implement. `listing.py` groups `evaluation_results` by run for the IDs on the page, in one query.
- [ ] **Step 4:** Run the whole suite. `measure_api.py` prints p50 and p95 of 60 calls per read route against a URL and key; run it on the demo data. Expected: every p95 under 500 ms. If not, fix the query before moving on.
- [ ] **Step 5:** Commit `feat: run list, result filters and gate history`.

### Task 4: App skeleton, sign-in and projects

**Files:** Create the `frontend/` project, `api/static.py`, `sign-in` and `projects` pages. Modify `backend/Dockerfile` (Node build stage), `docker-compose.yml`, `.dockerignore`, `.github/workflows/ci.yml`. Test `frontend/src/**/*.test.tsx`, `tests/integration/test_static.py`.

**Interfaces:**
- Produces: `api.get/post/del` in `client.ts`, typed from `schema.d.ts`. It sends `X-EvalForge: dashboard` and `X-Project-Id`, and throws `ApiError {status, code, message, details, requestId}`.
- `format.ts`: `rate(passed, scored)`, `percent(x)`, `points(delta)`, `ms(x)`, `usd(x)`, `count(x)`, `when(iso)`. Each returns "Not available" for null.
- The components in File Structure. Routes: `/app/sign-in`, `/app/projects`, `/app/p/:projectId/...`.
- `npm run types` writes `schema.d.ts` from the API's OpenAPI document; CI fails if the file is out of date.

- [ ] **Step 1: Write the failing tests**

```python
def test_app_paths_serve_the_page_and_the_api_is_untouched(client):
    assert "text/html" in client.get("/app/p/x/runs/y").headers["content-type"]
    assert client.get("/app/assets/missing.js").status_code == 404
    assert "default-src 'self'" in client.get("/app/").headers["content-security-policy"]
    assert client.get("/runs/not-a-uuid").json()["error"]["code"] == "invalid_input"

def test_path_tricks_cannot_leave_the_static_folder(client): ...   # ../ and encoded forms: 404
def test_api_runs_without_a_built_app(client_without_dist): ...    # /app/ says how to build it
```

```ts
test('null is never shown as zero', () => {
  expect(rate(null, null)).toBe('Not available'); expect(ms(null)).toBe('Not available')
  expect(rate(0, 20)).toBe('0 of 20') })
test('401 sends the user to sign-in and back to the same page', async () => { /* /p/1/runs/2?tag=a survives */ })
test('a network failure offers Try again and keeps typed values', async () => { ... })
test('an archived project shows Read-only and no write buttons', async () => { ... })
test('a project key opens its own project and never sees the project list', async () => { ... })
```

- [ ] **Step 2:** Run `pytest tests/integration/test_static.py` and `npm test`. Expected: both fail.
- [ ] **Step 3:** Install and pin exact versions, with TypeScript 5.x: openapi-typescript 7.13 does not accept a newer one. Implement. Lint bans `dangerouslySetInnerHTML`. The CSP allows only `'self'`.
- [ ] **Step 4:** Run `npm run lint && npm run typecheck && npm test && npm run build` and the backend suite. Start the Compose stack, then sign in, create a project and archive it in a real browser. Expected: all pass, no console errors.
- [ ] **Step 5:** Commit `feat: dashboard skeleton with sign-in and projects`.

### Task 5: Run list and run page, then stop for the look

**Files:** Create `pages/runs`, `pages/run`. Test beside each page.

**Interfaces:**
- Consumes: `GET /runs`, `GET /runs/{id}?tag=`, `GET /runs/{id}/cases`, `POST /runs/{id}/cancel`.
- Produces: `useRun(id)`, which refreshes every 2 seconds while the status is `queued` or `running` and stops at a final status. Filters live in the address, so a filtered page can be shared.

- [ ] **Step 1: Write the failing tests**

```ts
test('refreshes until the run ends, then stops', async () => { /* running, running, completed: 3 calls, no 4th in 10 s */ })
test('a failed run shows its reason and keeps partial results', async () => { /* quota_exhausted, 4 answered, 6 skipped */ })
test('app failures and evaluation errors have separate counts', async () => { ... })
test('a filter with no match keeps the totals', async () => {
  expect(screen.getByText('No cases match these filters')).toBeVisible()
  expect(screen.getByText('Showing 0 of 100')).toBeVisible() })
test('a run queued for over a minute says the worker may not be running', async () => { ... })
test('cancel asks first and then shows Cancelling', async () => { ... })
test('no runs yet: explains how to start one', async () => { ... })
```

- [ ] **Step 2:** Run `npm test`. Expected: the new tests fail.
- [ ] **Step 3:** Implement both pages as sketched above, including tag slices.
- [ ] **Step 4:** Run all frontend checks. Open both pages on the demo runs at 1280 px and 375 px, light and dark. Expected: numbers equal `reports/weak.md`, and the page does not scroll sideways.
- [ ] **Step 5:** Commit `feat: run list and run page`.
- [ ] **Step 6: Stop.** Show Shail the four screenshots of the run page and wait for an OK on the look.

### Task 6: Case and trace explorer

**Files:** Create `pages/run-case`, `pages/traces`, `pages/trace`, `components/SpanTimeline.tsx`. Test beside each.

**Interfaces:**
- Consumes: `GET /run-cases/{id}`, `GET /traces`, `GET /traces/{id}`.
- Produces: `SpanTimeline({spans})`, an SVG timeline with a text table of the same data for screen readers.

- [ ] **Step 1: Write the failing tests**

```ts
test('shows input, expected and actual output, documents, tool calls and every score reason', async () => { ... })
test('hostile and huge text stays text', async () => {
  // output '<img src=x onerror=alert(1)>' and a 100 KB line: no <img>, "Show all" after 2,000 characters
})
test('null output says the app returned no answer', async () => { ... })
test('judge scores name the rubric version and say Simulated', async () => { ... })
test('nested, orphan and zero-length spans are all visible in order', async () => { ... })
test('previous and next stay inside the current filter', async () => { ... })
```

- [ ] **Step 2:** Run. Expected: fail.
- [ ] **Step 3:** Implement. Evidence that quotes a retrieved document links to that document. Text uses `dir="auto"`.
- [ ] **Step 4:** Run all frontend checks and open case S015 of the weak run. Expected: one page shows the reason, "The app found no documents" and the timeline.
- [ ] **Step 5:** Commit `feat: case and trace explorer`.

### Task 7: Comparison page

**Files:** Create `pages/compare`, `components/IntervalBar.tsx`. Test beside each.

**Interfaces:** Consumes `GET /comparisons` and `GET /runs?dataset_version_id=`. The address holds `?baseline=&candidate=`.

- [ ] **Step 1: Write the failing tests**

```ts
test('inconclusive is neutral and explains why', async () => { /* "The 95% interval includes zero" */ })
test('cases left out are counted and listed with the reason', async () => { ... })
test('regressions keep the API order, critical first, and each links to its case', async () => { ... })
test('different dataset versions: explains and offers comparable runs', async () => { ... })
test('no shared cases shows Not available, not 0 points', async () => { ... })
test('IntervalBar has a text equivalent', () => { /* "-51 points, 95% interval -60 to -41" */ })
```

- [ ] **Step 2:** Run. Expected: fail.
- [ ] **Step 3:** Implement. Once a baseline is chosen, the candidate list offers only runs of the same dataset version.
- [ ] **Step 4:** Run all frontend checks. Compare good with weak. Expected: the same numbers as `evalforge compare`.
- [ ] **Step 5:** Commit `feat: comparison page`.

### Task 8: Gate decisions, policies and export

**Files:** Create `pages/policies`, `pages/run/GatePanel.tsx`, `pages/run/ExportMenu.tsx`. Test beside each.

**Interfaces:** Consumes `POST /runs/{id}/gate`, `GET /runs/{id}/gate-results`, `/gate-policies`, `GET /runs/{id}/export`.

- [ ] **Step 1: Write the failing tests**

```ts
test('every check shows actual, limit and reason, failed ones first', async () => { ... })
test('unavailable is shown as blocking, not as a warning', async () => { ... })
test('a decision names its policy version, dataset version and both configs', async () => { ... })
test('percent fields: typing 85 sends 0.85, and 0.85 is questioned', async () => { ... })
test('saving an edited policy says it creates version 2 and leaves version 1 alone', async () => { ... })
test('a rule that needs a baseline asks for one before running', async () => { ... })
```

- [ ] **Step 2:** Run. Expected: fail.
- [ ] **Step 3:** Implement. Export offers JSON, CSV and Markdown and includes the gate decision on screen.
- [ ] **Step 4:** Run all frontend checks. Gate weak and fixed against good with the demo policy. Expected: blocked and passed. The exported Markdown shows the same numbers as the page.
- [ ] **Step 5:** Commit `feat: gate decisions, policies and export in the dashboard`.

### Task 9: Datasets

**Files:** Create `pages/datasets`, `pages/dataset`. Test beside each.

**Interfaces:** Consumes the dataset routes of Phase 1 and Task 2. Import is two calls: preview, then create a version from the valid cases.

- [ ] **Step 1: Write the failing tests**

```ts
test('preview lists bad rows by number and saves nothing', async () => { ... })
test('import is blocked while there are bad rows or duplicates', async () => { ... })
test('publish warns that the version can no longer change', async () => { ... })
test('a published version offers Clone, not Add case', async () => { ... })
test('a manual case shows field errors beside the fields and keeps what was typed', async () => { ... })
test('a file over 10 MB is refused before upload', async () => { ... })
```

- [ ] **Step 2:** Run. Expected: fail.
- [ ] **Step 3:** Implement. The split (train, calibration, holdout) is a required choice with a one-line explanation of each.
- [ ] **Step 4:** Run all frontend checks. Import `demo/data/support_v1.jsonl`, then a copy with row 3 broken. Expected: 100 valid; then row 3 is named and nothing is saved.
- [ ] **Step 5:** Commit `feat: dataset import, versions and cases in the dashboard`.

### Task 10: Configs and starting a run

**Files:** Create `pages/configs`, `pages/runs/NewRun.tsx`. Test beside each.

**Interfaces:** Consumes `/configs`, `/evaluators`, `POST /runs`.

- [ ] **Step 1: Write the failing tests**

```ts
test('evaluators come from the API and their settings are checked before sending', async () => { ... })
test('a config that contains a secret is refused with the API message and the form keeps its values', async () => { ... })
test('New version starts from the old one and shows what changed', async () => { ... })
test('double-clicking Start creates one run', async () => { /* same Idempotency-Key for both */ })
test('only published versions can be picked', async () => { ... })
test('the form says that model and prompt are a record and are not sent to the app', async () => { ... })
```

- [ ] **Step 2:** Run. Expected: fail.
- [ ] **Step 3:** Implement. Retrieval settings and tools are JSON fields checked as you leave them. Limits start at the API's defaults.
- [ ] **Step 4:** Run all frontend checks. Start a run of the fixed version in the browser and watch it finish. Expected: Completed, 99 of 100 correct.
- [ ] **Step 5:** Commit `feat: configs and new runs in the dashboard`.

### Task 11: Project settings

**Files:** Create `pages/settings`. Test beside it.

**Interfaces:** Consumes the key routes of Task 1 and `POST /projects/{id}/archive`. Admin only; a project key sees neither the page nor its link.

- [ ] **Step 1: Write the failing tests**

```ts
test('a new key is shown once with Copy and is gone after closing', async () => { ... })
test('revoke names the key and says what will stop working', async () => { ... })
test('archive requires typing the project name', async () => { ... })
```

- [ ] **Step 2:** Run. Expected: fail.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run all frontend checks. Expected: pass.
- [ ] **Step 5:** Commit `feat: API keys and archiving in the dashboard`.

### Task 12: The whole story in a browser, and proof

**Files:** Create `frontend/e2e/*`. Modify `demo/run_demo.py` (`--ids PATH` writes the project, key and run IDs), `.github/workflows/ci.yml`, `README.md`, `docs/PROGRESS.md`.

- [ ] **Step 1: Write the browser tests**

```ts
test('release story', async ({ page }) => {
  // sign in; open the weak run; filter to failed correctness; open S015; read the reason and trace;
  // compare with good: "Regressed"; check the gate: blocked; check the fixed run: passed
})
test('import, publish, configure and run from an empty project', async ({ page }) => { ... })
test('signing out ends the session', async ({ page }) => { ... })
for (const path of ALL_PAGES) for (const theme of ['light', 'dark'])
  test(`${path} ${theme} has no axe violations and no sideways scroll at 375 px`, ...)
```

- [ ] **Step 2:** Run them against the Compose stack. Fix what they find, each with a failing test first.
- [ ] **Step 3:** CI: the `tests` job also runs the frontend checks; the `gate` job runs Playwright after the demo and keeps its report if it fails.
- [ ] **Step 4:** Clean-state proof under a separate Compose project name: build, demo, Playwright. Run `measure_api.py`. Record the measured numbers, and what is not tested, in `docs/PROGRESS.md`.
- [ ] **Step 5:** Commit `feat: dashboard end-to-end tests and docs`.

After Task 12: one independent whole-branch review, one fix pass, then Shail decides about pushing.

## Requirement coverage

| Requirement | Task |
|---|---|
| FR-01 projects, archived is read-only | 4, 11 |
| FR-02 immutable configs, a change makes a new version | 2, 10 |
| FR-03, FR-04 import with preview, manual cases, versions | 2, 9 |
| FR-07 nested spans in order | 6 |
| FR-09 progress, cancel, partial results | 5, 10 |
| FR-15 results with denominators, slices, empty states | 3, 5 |
| FR-16 paired comparison | 7 |
| FR-17 case and trace explorer | 6 |
| FR-18 policies and decisions with their versions | 3, 8 |
| FR-20 export matches the screen | 8 |

## Not in this phase

Human review and calibration screens, RAG and agent diagnosis, turning a failure into a test case, and live trace sampling (Phase 3). The public view-only demo (Phase 4). User accounts, roles, live push updates and editing a draft case.

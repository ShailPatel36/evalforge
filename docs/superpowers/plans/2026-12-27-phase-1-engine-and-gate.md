# Phase 1: Engine and Gate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** From the command line, run 100 support cases against a good and a weakened assistant, compare them, and get exit code 0 for the good one and 1 for the weak one.

**Architecture:** One Python package holds the FastAPI control plane, the worker and the CLI. PostgreSQL is the source of truth for every state change; Redis only carries run IDs to workers. Apps under test are reached only through the adapter contract, and scores only through the evaluator contract.

**Tech Stack:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (sync) with psycopg 3, Alembic, PostgreSQL 16, Redis 7, httpx, Typer, structlog, jsonschema, numpy, google-genai, pytest, ruff, mypy, Docker Compose.

**Spec:** `docs/superpowers/specs/2026-12-27-evalforge-design.md` and the PRD it names.

## Global Constraints

- Free tier only. `EVALFORGE_LLM_PROVIDER=mock` is the default. Tests and CI never call Gemini and must pass with no key set.
- Anything produced by the mock carries `simulated: true` in storage and in every report.
- Missing data never becomes zero and never passes a gate.
- Published dataset versions, experiment configs, evaluator versions and gate policies are immutable.
- Synthetic data only. No secret is stored, logged or returned; credentials are named by environment variable.
- Every project-owned row has `project_id`; another project's row returns 404.
- Host ports: Postgres 5435, Redis 6380, API 8020 (5432 to 5434 are in use on this machine).
- Everything runs on Windows and Linux. No `fork`, no `SIGALRM`, always `encoding="utf-8"`.
- Costs are labelled estimates and record the pricing file version.
- Commit on `main` after each task's tests pass. Never push without Shail's OK.

## Review Focus

1. A CSV saved by Excel (UTF-8 BOM, CRLF, quoted newlines) imports cleanly. Task 3.
2. A worker killed mid-run: the run resumes, and no case is scored twice. Task 9.
3. The daily quota or cost ceiling is hit mid-run: finished cases stay, the rest are `skipped`, and the reason is shown. Task 9.
4. The app returns an empty or null answer: scored as a failed answer, with no crash and no judge call. Task 7.
5. Two runs share no comparable cases: the comparison says so instead of dividing by zero, and the gate fails. Tasks 10 and 11.

## File Structure

```
docker-compose.yml  .env.example  .github/workflows/ci.yml
backend/
  pyproject.toml  requirements.lock  alembic.ini  migrations/
  src/evalforge/
    settings.py  db.py  models.py  errors.py  hashing.py  logs.py
    projects.py                 projects, API keys
    datasets/{importer,service}.py
    experiments.py              immutable configs
    adapters/{base,mock,rest,python_callable,registry}.py
    tracing/{redact,service,sdk}.py
    llm/{base,mock,gemini,limiter,pricing}.py  llm/pricing.json
    evaluators/{base,deterministic,judge,registry}.py  evaluators/rubrics/*.md
    runs/{service,queue,executor,worker}.py
    analysis/{metrics,compare}.py
    gates/{policy,service}.py
    reports.py  cli.py
    api/{app,auth,schemas}.py  api/routes/*.py
  tests/{unit,integration,e2e}/
demo/
  support_assistant/{app,search,tools}.py  support_assistant/articles/*.md
  data/support_v1.jsonl  policies/support.json  run_demo.py
```

`demo/` never imports `evalforge`; it stands for a customer's app.

---

### Task 1: Project skeleton, database and test harness

**Files:** Create `docker-compose.yml`, `.env.example`, `.gitignore`, `backend/pyproject.toml`, `backend/requirements.lock`, `settings.py`, `db.py`, `errors.py`, `logs.py`, `hashing.py`, Alembic files, `tests/conftest.py`, `tests/unit/test_hashing.py`, `tests/integration/test_db.py`.

**Interfaces, produces:**
- `Settings` (pydantic-settings, prefix `EVALFORGE_`): `database_url`, `redis_url`, `llm_provider="mock"`, `gemini_model`, `llm_rpm=10`, `llm_rpd=20`, `admin_key`, `rest_allowed_hosts: list[str]`, `callable_allowlist: list[str]`; `get_settings()`
- `session_scope() -> Iterator[Session]`, `Base`
- `content_hash(value: Any) -> str`: SHA-256 of JSON with sorted keys, no spaces and UTF-8
- Errors: `Unauthorized` (401), `Forbidden` (403), `NotFound` (404), `Conflict` (409), `InvalidInput(details: list[dict])` (422), `InfraError`
- Fixtures: `db` (migrated `evalforge_test`, truncated per test), `redis` (database 15, flushed per test)

- [ ] **Step 1: Write failing tests**

```python
def test_hash_ignores_key_order():
    assert content_hash({"a": 1, "b": [2]}) == content_hash({"b": [2], "a": 1})

def test_hash_changes_with_value():
    assert content_hash({"a": 1}) != content_hash({"a": 2})

def test_database_is_migrated(db):
    assert db.execute(text("select version_num from alembic_version")).scalar_one()
```

- [ ] **Step 2:** Run `docker compose up -d db redis`, then `pytest` from `backend/`. Expected: FAIL, import errors.
- [ ] **Step 3:** Implement the files. `requirements.lock` comes from `pip-compile`. `structlog` output drops any key matching `key|token|secret|password|authorization`, except keys ending in `_tokens`.
- [ ] **Step 4:** Run `pytest`, `ruff check .` and `mypy src`. Expected: all pass.
- [ ] **Step 5:** Commit `chore: project skeleton and test harness`.

### Task 2: Projects and API keys (FR-01)

**Files:** Create `models.py`, `projects.py`, a migration, `tests/integration/test_projects.py`.

**Interfaces, produces:**
- Models `Project(id: UUID, name, environment, app_type, archived_at)` and `ApiKey(project_id | None, key_hash, scopes, revoked_at)`; `app_type` is `llm|rag|agent`
- `create_project(db, name, environment, app_type) -> Project`, `list_projects(db, include_archived=False)`, `archive_project(db, project_id)`
- `require_writable(db, project_id) -> Project`: `NotFound` if missing, `Conflict` if archived. Every later write calls it.
- `create_api_key(db, project_id, scopes: set[Literal["read","write","ingest"]]) -> str`: returns the plain key once
- `authenticate(db, plain_key) -> Principal(project_id: UUID | None, scopes)`; `None` means admin; an unknown or revoked key raises `Unauthorized`

- [ ] **Step 1: Write failing tests**

```python
def test_archived_project_is_read_only(db):
    p = create_project(db, "Shop", "dev", "rag")
    archive_project(db, p.id)
    with pytest.raises(Conflict):
        require_writable(db, p.id)

def test_plain_key_is_never_stored(db, project):
    plain = create_api_key(db, project.id, {"read"})
    row = db.scalars(select(ApiKey)).one()
    assert plain not in (row.key_hash, str(row.id))
    assert authenticate(db, plain).project_id == project.id

def test_revoked_key_is_rejected(db, project): ...   # set revoked_at, expect Unauthorized from authenticate
```

- [ ] **Step 2:** Run `pytest tests/integration/test_projects.py`. Expected: FAIL.
- [ ] **Step 3:** Implement. Keys are `ef_` plus `secrets.token_urlsafe(32)`, hashed with SHA-256. The admin key is compared with `hmac.compare_digest`.
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5:** Commit `feat: projects and scoped API keys`.

### Task 3: Dataset import, versions and snapshots (FR-03, FR-04)

**Files:** Create `datasets/importer.py`, `datasets/service.py`, a migration; extend `models.py`; test `tests/unit/test_importer.py`, `tests/integration/test_datasets.py`.

**Interfaces, produces:**
- `CaseIn`: `case_id: str`, `input: str`, `expected_output: str | None`, `reference_context: list[{doc_id, text}] = []`, `expected_tool_calls: list[{name, arguments}] | None`, `tags: list[str] = []`, `difficulty: easy|medium|hard = medium`, `metadata: dict = {}`
- `parse_cases(data: bytes, fmt: Literal["jsonl","csv"]) -> ImportPreview(valid: list[CaseIn], errors: list[RowError(row, field, message)], duplicates: list[str])`. In CSV, list and object columns hold JSON; `tags` may also be `a|b`.
- Models `Dataset`, `DatasetVersion(number, status: draft|published, split: train|calibration|holdout, content_hash)`, `Case`
- `create_dataset(db, project_id, name)`, `create_version(db, dataset_id, split, cases)`, `add_case(db, version_id, case)`, `publish_version(db, version_id)`, `clone_version(db, version_id)`

- [ ] **Step 1: Write failing tests**

```python
def test_excel_csv_imports():
    raw = '\ufeffcase_id,input,tags\r\nc1,"line one\nline two",billing|vip\r\n'.encode("utf-8")
    p = parse_cases(raw, "csv")
    assert p.errors == [] and p.valid[0].case_id == "c1"
    assert p.valid[0].tags == ["billing", "vip"]

def test_bad_rows_are_reported_and_good_rows_kept():
    p = parse_cases(b'{"case_id":"a","input":"hi"}\nnot json\n{"case_id":"b"}\n', "jsonl")
    assert [c.case_id for c in p.valid] == ["a"]
    assert [e.row for e in p.errors] == [2, 3]

def test_duplicate_ids_are_flagged(): ...        # two rows "a" -> duplicates == ["a"], first kept in valid
def test_empty_file_is_an_error(): ...           # b"" -> one RowError, row 0
def test_published_version_rejects_add_case(db): ...   # Conflict
def test_published_rows_are_locked_in_the_database(db): ...  # raw SQL UPDATE and DELETE on cases both raise
def test_clone_is_an_editable_draft_with_same_cases(db): ... # number + 1, same content_hash
def test_empty_version_cannot_be_published(db): ...    # InvalidInput
```

- [ ] **Step 2:** Run both test files. Expected: FAIL.
- [ ] **Step 3:** Implement. `parse_cases` never touches the database, so a preview cannot corrupt data. The migration adds a trigger that rejects update, delete and insert on cases of a published version.
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5:** Commit `feat: dataset import and immutable versions`.

### Task 4: Adapter contract with mock, REST and Python adapters (FR-06)

**Files:** Create `adapters/*`; test `tests/unit/test_adapters.py`.

**Interfaces, produces:**
```python
class AdapterResponse(BaseModel):
    output: str | None
    retrieved: list[RetrievedChunk] = []       # doc_id, text, score, rank
    tool_calls: list[ToolCall] = []            # name, arguments, result, error
    input_tokens: int | None = None
    output_tokens: int | None = None
    model: str | None = None
    latency_ms: float | None = None            # if None, the caller's measured time is used
    spans: list[SpanIn] = []
    simulated: bool = False

class AdapterError(Exception):                 # kind: timeout|rate_limited|unavailable|bad_response|app_error
    kind: str; retryable: bool; message: str   # retryable: timeout, rate_limited, unavailable

class Adapter(Protocol):
    def invoke(self, case: AppInput, timeout_s: float) -> AdapterResponse: ...
```
- `AppInput(case_id, input, metadata)`: the expected answer and evidence are never sent to the app
- `SpanIn(span_id, parent_id | None, name, kind, started_at, duration_ms, status, attributes)` in `adapters/base.py`
- `build_adapter(spec: AdapterSpec, settings) -> Adapter`; `AdapterSpec` is `{type: mock|rest|python, ...}`
- `invoke_with_retry(adapter, case, timeout_s, max_retries, sleep=time.sleep) -> AdapterResponse`: waits 0.5, 1, 2 seconds and so on

- [ ] **Step 1: Write failing tests**

```python
def test_app_input_has_no_answers():
    assert set(AppInput.model_fields) == {"case_id", "input", "metadata"}

def test_rest_timeout_is_retryable(): ...        # httpx.MockTransport raising ReadTimeout -> kind "timeout", retryable
def test_rest_400_is_not_retried(): ...          # one call made, kind "app_error"
def test_rest_429_then_200_succeeds(): ...       # two calls made
def test_rest_non_json_is_bad_response(): ...
def test_rest_host_not_allowed(): ...            # InvalidInput from build_adapter; redirects are not followed
def test_rest_reads_credential_from_env(): ...   # spec {"auth_env": "SHOP_TOKEN"}; value absent from model_dump()
def test_python_target_outside_allowlist(): ...  # InvalidInput
def test_mock_is_deterministic_and_simulated(): ...
```

- [ ] **Step 2:** Run the file. Expected: FAIL.
- [ ] **Step 3:** Implement. The Python adapter loads `module:function` and runs it in a thread, with `future.result(timeout)` for the time limit; its docstring says a timed-out thread cannot be killed.
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5:** Commit `feat: app adapters`.

### Task 5: Traces and redaction (FR-07)

**Files:** Create `tracing/*`, a migration; extend `models.py`; test `tests/unit/test_redact.py`, `tests/integration/test_traces.py`, `tests/unit/test_sdk.py`.

**Interfaces:** consumes `SpanIn` (Task 4). Produces:
- `redact(value: Any, extra_fields: set[str] = frozenset()) -> Any`: recursive, returns a copy. Replacements: `[REDACTED:email]`, `[REDACTED:phone]`, `[REDACTED:card]` (Luhn-valid only), `[REDACTED:secret]`, `[REDACTED:field]`
- `TraceIn(trace_id, name, started_at, duration_ms, status, input, output, model, usage, spans: list[SpanIn])`
- `ingest_trace(db, project_id, trace: TraceIn) -> tuple[Trace, bool]`: the bool is true if newly created
- `span_tree(trace) -> list[SpanNode]`: ordered by start time then span ID; a span whose parent is missing becomes a root marked `orphan`
- SDK `Tracer(name)` with `span(name, kind)` context manager and `to_trace()`

- [ ] **Step 1: Write failing tests**

```python
def test_redacts_nested_values():
    out = redact({"q": "mail me at ana@example.com", "h": {"Authorization": "Bearer abc.def"}})
    assert "ana@example.com" not in json.dumps(out) and "abc.def" not in json.dumps(out)

def test_order_number_is_kept():
    assert redact("Order 4111111111111112") == "Order 4111111111111112"   # fails the card checksum

def test_ingesting_twice_stores_once(db, project): ...   # second call returns False, one trace, same span count
def test_stored_row_has_no_secret(db, project): ...      # raw select of the traces and spans rows as text
def test_children_nest_in_order(): ...
def test_orphan_span_still_shows(): ...
def test_sdk_marks_failed_span_and_reraises(): ...
```

- [ ] **Step 2:** Run the files. Expected: FAIL.
- [ ] **Step 3:** Implement. Uniqueness is on `(project_id, trace_id)` and `(trace_pk, span_id)` with `ON CONFLICT DO NOTHING`. Redaction happens inside `ingest_trace`, so no caller can skip it. Span attributes use OpenTelemetry `gen_ai.*` names where one exists.
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5:** Commit `feat: trace ingestion with redaction`.

### Task 6: Model providers, limits and cost (supports FR-09, FR-11)

**Files:** Create `llm/*`; test `tests/unit/test_llm.py`.

**Interfaces, produces:**
- `LLMResult(text, input_tokens, output_tokens, latency_ms, model, simulated)`
- `LLMProvider.generate(prompt: str, *, json_schema: dict | None, temperature: float = 0.0, seed: int | None) -> LLMResult`
- `MockLLM(responder: Callable[[str], str])`, `GeminiLLM(settings, limiter)`
- `RateLimiter(redis, name, rpm, rpd)` with `acquire()`: waits for the minute limit, raises `QuotaExhausted` at the daily limit
- `estimate_cost(model, input_tokens, output_tokens) -> CostEstimate(usd: Decimal | None, pricing_version: str)`: an unknown model gives `None`, not 0

- [ ] **Step 1: Write failing tests**

```python
def test_daily_limit_raises(redis):
    lim = RateLimiter(redis, "g", rpm=100, rpd=2)
    lim.acquire(); lim.acquire()
    with pytest.raises(QuotaExhausted):
        lim.acquire()

def test_limit_is_shared_between_instances(redis): ...   # two limiters, same name, one counter
def test_minute_limit_waits(redis): ...                  # injected clock and sleep
def test_unknown_model_cost_is_none(): ...
def test_gemini_needs_key(): ...                         # InfraError naming GOOGLE_API_KEY, no network
def test_gemini_429_becomes_quota_exhausted(): ...       # stubbed client
```

- [ ] **Step 2:** Run the file. Expected: FAIL.
- [ ] **Step 3:** Implement. Before writing `gemini.py` and `pricing.json`, check the current google-genai and Gemini pricing pages, and record the source URL and date in `pricing.json`. The daily counter resets at midnight Pacific if the page confirms that. Free-tier use is still priced, so the estimate shows what paid use would cost.
- [ ] **Step 4:** Run the tests again. Expected: PASS with `GOOGLE_API_KEY` unset.
- [ ] **Step 5:** Commit `feat: model providers with quota and cost estimates`.

### Task 7: Evaluators (FR-10, FR-11)

**Files:** Create `evaluators/*`, four rubric files, a migration; test `tests/unit/test_deterministic.py`, `tests/unit/test_judge.py`, `tests/integration/test_evaluator_versions.py`.

**Interfaces:** consumes `CaseIn`, `AdapterResponse`, `LLMProvider`. Produces:
```python
class EvalOutcome(BaseModel):
    status: Literal["pass", "fail", "error", "not_applicable"]
    score: float | None            # 0..1; None for error and not_applicable
    rationale: str
    evidence: list[dict] = []
    judge_cost_usd: Decimal | None = None
    judge_latency_ms: float | None = None
    simulated: bool = False

class Evaluator(Protocol):
    name: str
    version: str
    def evaluate(self, case: CaseIn, response: AdapterResponse) -> EvalOutcome: ...
```
- Deterministic names: `exact_match`, `normalized_match`, `regex`, `json_schema`, `required_terms`, `tool_arguments`, `numeric_tolerance`, `forbidden_tools`
- Judge names: `judge_correctness`, `judge_groundedness`, `judge_relevance`, `judge_policy`
- `build_evaluators(specs: list[EvaluatorSpec(name, params)], llm) -> list[Evaluator]`
- `EvaluatorVersion` row, unique on name plus `content_hash(params, rubric text, judge model, code version)`

- [ ] **Step 1: Write failing tests**

```python
@pytest.mark.parametrize("answer,status", [("Refunds take 5 days.", "pass"), ("refunds  take 5 DAYS", "pass"), ("Refunds take 6 days.", "fail")])
def test_normalized_match(answer, status): ...    # expected "Refunds take 5 days."

@pytest.mark.parametrize("answer", ["", None, "   "])
def test_empty_answer_fails_without_a_judge_call(answer):
    llm = CountingLLM()
    out = judge("judge_correctness", llm).evaluate(CASE, AdapterResponse(output=answer))
    assert out.status == "fail" and out.score == 0.0 and llm.calls == 0

def test_no_expected_output_is_not_applicable(): ...
def test_malformed_judge_reply_is_error_not_zero(): ...   # 3 bad replies -> status "error", score None, 3 calls
def test_second_reply_valid_recovers(): ...               # 2 calls
def test_out_of_range_score_is_malformed(): ...           # score 7
def test_groundedness_without_context_is_not_applicable(): ...
def test_judge_cost_is_reported_separately(): ...
def test_answer_cannot_instruct_the_judge(): ...          # answer sits inside delimiters; delimiter text in it is escaped
def test_tool_arguments_ignore_order_and_compare_numbers(): ...  # {"id": 7} equals {"id": 7.0}
def test_bad_regex_param_is_rejected_when_built(): ...    # InvalidInput
def test_rubric_edit_creates_new_version(db): ...
```

- [ ] **Step 2:** Run the files. Expected: FAIL.
- [ ] **Step 3:** Implement. Judges ask for `{"score": 0..1, "rationale": str, "evidence": [str]}`, at temperature 0, with at most 3 attempts; the pass mark is a parameter, default 0.7. The mock judge scores the share of the expected answer's content words found in the answer (correctness, relevance), or of the answer's content words found in the retrieved text (groundedness); it returns 1.0 for policy unless a term from the case's `metadata.forbidden_terms` appears. All are `simulated`.
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5:** Commit `feat: deterministic and judge evaluators`.

### Task 8: Experiment configs and run creation (FR-02, FR-09)

**Files:** Create `experiments.py`, `runs/service.py`, a migration; test `tests/integration/test_experiments.py`, `tests/integration/test_run_service.py`.

**Interfaces, produces:**
- `ConfigIn(name, adapter: AdapterSpec, model, prompt_version, prompt_text, retrieval: dict, tools: list, evaluators: list[EvaluatorSpec], seed)`; `save_config(db, project_id, cfg) -> ExperimentConfig(version, content_hash, body)`
- `RunLimits(concurrency=4, timeout_s=30, max_retries=2, max_cost_usd: Decimal | None, max_tokens: int | None, case_limit: int | None)`
- `create_run(db, project_id, dataset_version_id, config_id, limits, idempotency_key) -> Run`
- `Run.status`: `queued|running|completed|failed|cancelled`, with `stop_reason`, `heartbeat_at`, `cancel_requested`
- `RunCase.status`: `pending|running|succeeded|app_failed|skipped`
- `EvaluationResult`, unique on `(run_case_id, evaluator_version_id)`
- `request_cancel(db, run_id)`, `run_progress(db, run_id) -> dict[str, int]`

- [ ] **Step 1: Write failing tests**

```python
def test_changing_a_config_makes_a_new_version(db, project):
    a = save_config(db, project.id, CFG)
    b = save_config(db, project.id, CFG.model_copy(update={"prompt_text": "new"}))
    same = save_config(db, project.id, CFG)
    assert (a.version, b.version, same.id) == (1, 2, a.id)

def test_config_with_inline_secret_is_rejected(db, project): ...  # retrieval={"api_key": "x"} -> InvalidInput
def test_run_needs_published_dataset(db): ...                     # Conflict
def test_same_idempotency_key_returns_same_run(db): ...
def test_same_key_with_different_request_conflicts(db): ...
def test_run_creates_one_pending_row_per_case(db): ...
def test_case_limit_takes_first_cases_in_id_order(db): ...
def test_dataset_from_other_project_is_not_found(db): ...
```

- [ ] **Step 2:** Run the files. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5:** Commit `feat: immutable configs and run creation`.

### Task 9: Queue, executor and worker (FR-09)

**Files:** Create `runs/queue.py`, `runs/executor.py`, `runs/worker.py`; test `tests/integration/test_queue.py`, `tests/integration/test_executor.py`.

**Interfaces, produces:**
- `RunQueue(redis)`: `push(run_id)`, `pop(timeout_s) -> UUID | None` (`BLMOVE` to a processing list), `ack(run_id)`
- `execute_run(run_id, deps: ExecutorDeps) -> None`; `ExecutorDeps(session_factory, settings, llm, build_adapter)`
- `recover_stalled(db, queue, older_than_s=60) -> list[UUID]`: re-queues `queued` runs missing from Redis and `running` runs with an old heartbeat
- `python -m evalforge.runs.worker`

- [ ] **Step 1: Write failing tests**

```python
def test_resume_after_crash_does_not_repeat_work(deps, run_of_10):
    adapter = CrashingAdapter(crash_on_call=5)      # raises SystemExit
    with pytest.raises(SystemExit):
        execute_run(run_of_10.id, deps.using(adapter))
    execute_run(run_of_10.id, deps.using(good := CountingAdapter()))
    assert status(run_of_10) == "completed"
    assert result_count(run_of_10) == 10 * EVALUATORS
    assert good.calls == 10 - succeeded_before_crash

def test_quota_exhausted_keeps_partial_results(deps, run_of_10): ...
    # judge quota after 4 cases: status "failed", stop_reason "quota_exhausted", 4 scored, 6 skipped
def test_cost_ceiling_stops_run(deps, run_of_10): ...     # stop_reason "cost_ceiling"
def test_app_failure_is_not_an_evaluation_error(deps): ... # app_failed, no EvaluationResult rows
def test_one_evaluator_crash_leaves_the_others(deps): ...  # that one is "error", others scored
def test_retry_replaces_error_but_never_a_score(deps): ...
def test_cancel_stops_new_cases_and_keeps_results(deps): ...
def test_every_succeeded_case_has_a_trace(deps): ...
def test_stalled_run_is_requeued(db, redis): ...
def test_two_workers_cannot_run_the_same_run(deps): ...    # second returns at once
```

- [ ] **Step 2:** Run the files. Expected: FAIL.
- [ ] **Step 3:** Implement. A run is claimed with a PostgreSQL advisory lock held for its whole duration. Cases run in a `ThreadPoolExecutor(limits.concurrency)`, with one database session per case, committing as each finishes; the crash test uses concurrency 1. On start, `running` cases return to `pending`. Stop conditions are checked before each case. When a stop interrupts scoring, that case's scores are dropped and it becomes `skipped`. App cost and judge cost both count towards the ceiling but are stored separately. If the estimate is unknown and a cost ceiling is set, the run fails with `cost_unknown`.
- [ ] **Step 4:** Run the tests again, 5 times over. Expected: PASS every time.
- [ ] **Step 5:** Commit `feat: resumable run worker`.

### Task 10: Metrics and paired comparison (backend of FR-15, FR-16, FR-17)

**Files:** Create `analysis/metrics.py`, `analysis/compare.py`; test `tests/unit/test_metrics.py`, `tests/unit/test_compare.py`.

**Interfaces, produces:** pure functions over loaded rows, plus `load_run_view(db, run_id) -> RunView`.
- `EvaluatorMetric(name, passed, failed, errors, missing, not_applicable, pass_rate | None, coverage | None, error_rate | None)`
- `RunSummary(cases_total, succeeded, app_failed, skipped, evaluators, p50_ms | None, p95_ms | None, input_tokens, output_tokens, app_cost_usd | None, judge_cost_usd | None, by_tag, simulated)`
- `summarize(view, tag: str | None = None) -> RunSummary`
- `compare(baseline, candidate, resamples=2000, seed=0) -> Comparison(paired_cases, excluded: list[{case_id, reason}], metrics: list[MetricDelta], regressions: list[Regression])`
- `MetricDelta(name, baseline, candidate, delta, ci_low, ci_high, wins, losses, ties, verdict)`; verdict is `improved|regressed|inconclusive|unavailable`

- [ ] **Step 1: Write failing tests**

```python
def test_counts_and_denominators():
    # 10 cases: 6 pass, 2 fail, 1 evaluation error, 1 app failure
    m = summarize(view).evaluators["judge_correctness"]
    assert m.pass_rate == 0.75 and m.coverage == 0.8 and m.error_rate == 0.1
    assert m.errors == 1 and m.missing == 1

def test_nothing_scored_is_unavailable(): ...       # pass_rate is None, not 0
def test_not_applicable_leaves_the_denominator(): ...
def test_tag_slice_reports_its_own_total(): ...
def test_no_shared_cases():
    c = compare(view(["a"]), view(["b"]))
    assert c.paired_cases == 0 and c.metrics[0].verdict == "unavailable"
    assert {e["case_id"] for e in c.excluded} == {"a", "b"}

def test_identical_runs_are_inconclusive(): ...     # delta 0, interval [0, 0], all ties
def test_large_drop_is_regressed(): ...             # 40 of 50 drop to 10 of 50
def test_interval_is_repeatable(): ...              # same seed, same numbers
def test_critical_regressions_rank_first(): ...     # tag "critical", then size of score drop, then case_id
def test_different_dataset_versions_are_rejected(): ...  # InvalidInput
```

- [ ] **Step 2:** Run the files. Expected: FAIL.
- [ ] **Step 3:** Implement. Percentiles use numpy's linear method over succeeded cases. The bootstrap resamples paired per-case pass differences and takes the 2.5 and 97.5 percentiles. Each regression carries both run-case IDs and trace IDs.
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5:** Commit `feat: metrics and paired comparison`.

### Task 11: Release gate and reports (FR-18, report export)

**Files:** Create `gates/policy.py`, `gates/service.py`, `reports.py`, a migration, `demo/policies/support.json`; test `tests/unit/test_policy.py`, `tests/integration/test_gate_service.py`, `tests/unit/test_reports.py`.

**Interfaces, produces:**
- `PolicyIn(name, min_pass_rate: dict[str, float], max_regression_points: float | None, max_p95_ratio: float | None, max_avg_cost_usd: Decimal | None, max_eval_error_rate: float, min_coverage: float, critical_tag: str = "critical", forbid_tool_violations: bool)`
- `evaluate_policy(policy, candidate: RunSummary, comparison: Comparison | None, critical_failures: list[str]) -> GateDecision(passed, checks: list[Check(name, status, actual, limit, reason)])`; check status is `pass|fail|unavailable`, and anything but `pass` fails the gate
- `save_policy(db, project_id, policy)`, `run_gate(db, candidate_run_id, baseline_run_id | None, policy_id) -> GateResult` (stores policy, dataset version and both config versions)
- `render_report(view, summary, comparison, decision, fmt: json|csv|markdown) -> str`

The demo policy uses the PRD's values: correctness 0.85, groundedness 0.90, regression 3 points, p95 ratio 1.20, evaluation errors 0.02, coverage 0.95, no forbidden tool calls, all critical cases pass.

- [ ] **Step 1: Write failing tests**

```python
def test_exact_limits_pass(): ...                    # 0.85, 0.95, 0.02, 1.20 and -3.0 points all pass
def test_missing_required_metric_fails_with_reason():
    d = evaluate_policy(POLICY, summary_without("judge_groundedness"), cmp, [])
    assert not d.passed
    assert "judge_groundedness" in next(c for c in d.checks if c.status == "unavailable").reason

def test_unfinished_run_fails(): ...                 # failed or cancelled candidate -> check "run_completed" fails
def test_no_paired_cases_fails(): ...
def test_critical_case_not_scored_counts_as_failure(): ...
def test_unknown_cost_fails_a_cost_limit(): ...
def test_no_baseline_fails_baseline_checks(): ...    # when the policy sets a regression or latency limit
def test_gate_result_records_versions(db): ...
def test_reports_match_the_summary(): ...            # totals in all three formats equal RunSummary
def test_simulated_results_are_labelled(): ...       # the word "Simulated" in markdown, a column in CSV
def test_csv_cells_cannot_start_a_formula(): ...     # "=1+1" is written as "'=1+1"
```

- [ ] **Step 2:** Run the files. Expected: FAIL.
- [ ] **Step 3:** Implement. Compare regression points after rounding to 9 decimals so exact limits pass.
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5:** Commit `feat: release gate and reports`.

### Task 12: HTTP API

**Files:** Create `api/*`; test `tests/integration/test_api.py`, `tests/integration/test_isolation.py`.

**Interfaces, produces:** `create_app() -> FastAPI`, `python -m evalforge.api.app` on port 8020, and these routes:

| Route | Scope |
|---|---|
| `POST/GET /projects`, `POST /projects/{id}/archive`, `POST /projects/{id}/api-keys` | admin |
| `POST /datasets`, `POST /datasets/{id}/import-preview`, `POST /datasets/{id}/versions`, `POST /dataset-versions/{id}/cases`, `POST /dataset-versions/{id}/publish`, `POST /dataset-versions/{id}/clone` | write |
| `POST /configs`, `POST /gate-policies`, `POST /runs`, `POST /runs/{id}/cancel`, `POST /runs/{id}/gate` | write |
| `POST /traces` | ingest |
| `GET /runs/{id}`, `GET /runs/{id}/cases`, `GET /run-cases/{id}`, `GET /traces/{id}`, `GET /comparisons?baseline=&candidate=`, `GET /runs/{id}/export?format=` | read |
| `GET /health` | none |

Admin calls that touch project data send `X-Project-Id`. Errors are `{"error": {"code", "message", "details"}}`. Lists return `{items, next_cursor}`, with `limit` 50 by default and 200 at most. `POST /runs` requires an `Idempotency-Key` header.

- [ ] **Step 1: Write failing tests**

```python
@pytest.mark.parametrize("path", OWNED_READ_PATHS)          # every GET with an ID
def test_other_project_gets_404(client_b, resources_a, path): ...

def test_every_route_needs_a_key(): ...                     # walks app.routes; only /health is open
def test_ingest_key_cannot_read(): ...                      # 403
def test_archived_project_rejects_writes(): ...             # 409
def test_cursor_pages_cover_all_cases_once(): ...           # 120 cases, limit 50
def test_run_cases_filter_by_status_and_tag_keeps_total(): ... # response includes unfiltered total
def test_run_is_kept_when_redis_is_down(): ...              # 202, run stays "queued", recover_stalled picks it up
def test_upload_over_10_mb_is_rejected(): ...               # 413
def test_unexpected_error_hides_details(): ...              # 500 with request ID, no traceback
```

- [ ] **Step 2:** Run the files. Expected: FAIL.
- [ ] **Step 3:** Implement with plain `def` endpoints that call the services; no business rules in routes.
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5:** Commit `feat: HTTP API`.

### Task 13: Demo assistant and 100 cases

**Files:** Create `demo/support_assistant/*`, `demo/data/support_v1.jsonl`; test `backend/tests/unit/test_demo.py`.

**Interfaces, produces:** `answer_good(payload: dict) -> dict`, `answer_weak(payload: dict) -> dict` and `answer_fixed(payload: dict) -> dict` in `demo.support_assistant.app`, matching the `AppInput` and `AdapterResponse` shapes; `search(query, k, mode: Literal["bm25","weak"]) -> list[dict]`.

- [ ] **Step 1: Write failing tests**

```python
def test_dataset_shape():
    cases = parse_cases(DATA.read_bytes(), "jsonl")
    assert len(cases.valid) == 100 and not cases.errors and not cases.duplicates
    assert sum("critical" in c.tags for c in cases.valid) == 10
    assert sum(c.expected_tool_calls is not None for c in cases.valid) >= 25

def test_every_reference_doc_exists_and_contains_its_text(): ...
def test_inputs_are_all_different(): ...              # after lowercasing and removing punctuation
def test_weak_search_misses_more(): ...               # Recall@3: good >= 0.90, weak <= 0.70
def test_same_input_gives_same_output(): ...
def test_demo_does_not_import_evalforge(): ...
def test_no_real_contact_details(): ...               # only example.com addresses and 555-01xx numbers
```

- [ ] **Step 2:** Run the file. Expected: FAIL.
- [ ] **Step 3:** Implement. `bm25` is a small in-file BM25; `weak` ranks by article title only. The good version builds its answer from sentences in the best articles. The weak version uses weak search, adds an unsupported promise on about 20% of cases, and sends a wrong argument on about 20% of tool cases, both picked by a hash of the case ID. `answer_fixed` is the weak version with those three faults repaired, plus one article more context, so it differs from the baseline. Simulated latency comes from output length and case-ID hash, and is marked simulated. The code must not read the dataset or special-case any question.
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5:** Commit `feat: demo support assistant and dataset`.

### Task 14: Command line, end-to-end proof and CI

**Files:** Create `cli.py`, `demo/run_demo.py`, `backend/Dockerfile`, `.github/workflows/ci.yml`, `README.md`, `docs/PROGRESS.md`; test `backend/tests/e2e/test_release_gate.py`, `backend/tests/unit/test_cli.py`.

**Interfaces, produces:** the `evalforge` command, which talks to the API over HTTP:
- `evalforge import FILE --dataset NAME [--preview]`
- `evalforge run --config FILE --dataset-version ID [--wait]`
- `evalforge compare BASELINE CANDIDATE`
- `evalforge gate --candidate ID --baseline ID --policy FILE --report FILE`
- Exit codes for `gate`: 0 pass, 1 fail, 2 anything else (API down, bad arguments, timeout)

- [ ] **Step 1: Write failing tests**

```python
def test_weak_fails_then_fixed_passes(stack):
    base, weak, fixed = (stack.run(v) for v in ("good", "weak", "fixed"))
    assert stack.gate(weak, base).returncode == 1
    assert stack.gate(fixed, base).returncode == 0
    report = json.loads(stack.report_for(weak))
    assert report["comparison"]["paired_cases"] == 100 and report["simulated"] is True
    assert all(r["candidate_trace_id"] for r in report["comparison"]["regressions"])

def test_api_down_exits_2(): ...
def test_unknown_run_exits_2(): ...
def test_bad_arguments_exit_2(): ...
def test_report_is_written_even_when_the_gate_fails(): ...
```

- [ ] **Step 2:** Run the files. Expected: FAIL.
- [ ] **Step 3:** Implement. If the good or fixed version misses a limit, fix the assistant or the scoring bug; do not lower the PRD's limits to get a pass. CI has a `tests` job and a `gate` job; the gate job checks that weak exits 1 and fixed exits 0.
- [ ] **Step 4:** From a clean state, run `docker compose down`, `docker compose up -d --build --wait` and `python demo/run_demo.py`. Use a separate Compose project name so no other volume is touched. Expected: weak FAIL, fixed PASS, with measured numbers printed.
- [ ] **Step 5:** Run the full `pytest`, `ruff check .` and `mypy src`. Copy the real output into `docs/PROGRESS.md`, along with what is not yet tested (Gemini live calls, CI on GitHub).
- [ ] **Step 6:** Commit `feat: CLI, end-to-end gate and CI`. Do not push.

---

## After Phase 1

Phase 2 (dashboard), Phase 3 (deeper checks and the real Gemini sample) and Phase 4 (showcase) each get a plan like this one once the phase before it works, so they build on real interfaces.

# Phase 3: Deeper Checks Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** EvalForge says why a case failed, checks agents that use several tools, measures how far the judge agrees with a person, and turns a real failure into a test case.

**Architecture:** New checks are ordinary evaluators, so runs, comparisons, the gate and the pages pick them up unchanged. The causes of a failure are worked out from stored results when a page asks, never stored. Human ratings, final decisions and overrides live in their own append-only tables and never change an automated score. Ratings attach to the answer itself (a hash), so one set of ratings can be compared with any judge that scored the same answers.

**Tech Stack:** As in Phases 1 and 2. No new packages.

**Spec:** `docs/superpowers/specs/2026-12-27-evalforge-design.md` (phase 3) and the PRD it names: FR-05, FR-12, FR-13, FR-14, FR-19.

## Decisions for Shail to check

Made by Claude while planning. Each is cheap to change now and dearer later.

| Decision | Why | Other choice |
|---|---|---|
| The release gate always uses the automated scores. An override is shown beside the score, with the corrected pass rate, but cannot unblock a release | Otherwise anyone could pass a gate by overriding results | A policy setting that lets overrides count |
| A reviewer is a name typed on the page, not an account | The design leaves accounts and roles out | Accounts first, a much bigger job |
| The person who proposes a test case may also approve it | You work alone; both names are recorded | Require two different people |
| The app sample uses `gemini-3.1-flash-lite` and the judge `gemini-3.5-flash-lite` | A model should not grade its own writing, and each model has its own daily limit | One model for both |
| Calibration uses 24 new questions, answered by the good and weak versions | The PRD wants a separate set. About 40 different answers are expected | Rate answers from the 100-case set |
| Context relevance is available but left out of the Gemini sample | It would add a judge call per case | Include it |

## What only Shail can do

1. **A Gemini key (Task 11).** Put `GOOGLE_API_KEY` in `.env` yourself; never paste it in chat. The key's Google project must have **no billing account**, because with one, calls cost money. Read your limits at https://aistudio.google.com/rate-limit and tell Claude the two numbers for each model.
2. **The ratings (Task 12).** Rate about 40 answers, two questions each, on the page from Task 7. Claude never supplies, suggests or fills in a rating.

Tasks 1 to 10 need neither.

## Global Constraints

- Everything in the Global Constraints of Phases 1 and 2 still holds: free tier only, no Gemini calls in tests or CI, synthetic data only, "Simulated" on every mock number, missing is never zero, another project's row returns 404, WCAG 2.2 AA, outside text shown as plain text, commit on `main` after each tested task, never push without Shail's OK.
- **Do not add fields to `CaseIn`, `ConfigIn` or `PolicyIn`.** Their full content is hashed, so a new field, even with a default, would make every saved version look changed. New case labels go in `metadata`.
- Metadata that gives the answer away goes in `GRADING_KEYS`, so the app never sees it. New keys: `tool_rules`, `expected_outcome`.
- Critical cases must pass every evaluator in the run, so each evaluator added to a demo config must pass on all 10 critical cases of `good` and `fixed`.
- The demo app must not import `evalforge` (an existing test checks this).
- The 100-case dataset and the three demo answers stay byte for byte as they are.
- An evaluator that cannot decide returns `error` with a reason, not `not_applicable`, if the app should have reported something.
- Reviewers never see the run, configuration, version, judge score or judge reason of the answer they rate.
- After any API change: `python scripts/openapi.py ../frontend/openapi.json` in `backend`, then `npm run types` in `frontend`.

## Review Focus

1. The app does not report its search results at all: recall is an evaluation error, not a miss and not "not applicable". Task 1.
2. A tool call fails and the agent repeats it forever: the check names the tool and the step, and the run still ends. Tasks 3 and 4.
3. Two reviewers disagree and nobody has decided: the answer is left out of the agreement and counted as "undecided". Task 8.
4. Every human rating is "pass": agreement is shown, but kappa is "Not available" with the reason. Task 8.
5. A proposed case still holds a secret after someone edits it: saving is refused. Task 9.

## Expected demo numbers

Measured on 2026-12-28 with the current demo code, before writing this plan. Tasks 1 and 2 must reproduce them.

| Measure | good | weak | fixed |
|---|---|---|---|
| Right article not found, of 73 cases that name one | 0 | 46 | 0 |
| Mean reciprocal rank | 0.979 | 0.326 | 0.979 |
| Unsupported claims, of 100 | 0 | 35 | 0 |
| Wrong tool use, of 27 | 0 | 5 | 0 |

In 24 of the 46 weak misses the answer also makes unsupported claims, so causes overlap and do not add up to the number of failed cases.

## File Structure

```
backend/src/evalforge/
  evaluators/retrieval.py        recall, rank, citations
  evaluators/agent.py            outcome, path, arguments, step budget, recovery
  evaluators/custom.py           loads trusted evaluators from an allow-list
  evaluators/rubrics/context_relevance.md
  analysis/diagnosis.py          causes of a failure, from stored results
  analysis/agreement.py          judge against people
  reviews/{answers,service}.py   answer hash; sets, ratings, decisions, overrides
  proposals.py                   failure to test case
  api/routes/{reviews,proposals}.py
backend/migrations/versions/{0010_reviews,0011_case_proposals}.py
demo/
  custom_evaluators.py           the documented example
  data/{agent_v1,calibration_v1,real_sample_v1}.jsonl
  configs/{agent_good,agent_weak,calibration_good,calibration_weak,real_good,real_weak}.json
  support_assistant/{agent,gemini}.py
  run_agent_demo.py  real_sample.py
frontend/src/pages/{reviews,review-item,agreement,proposals,propose-case}.tsx
```

---

### Task 1: Retrieval checks

**Files:** Create `evaluators/retrieval.py`, `rubrics/context_relevance.md`. Modify `evaluators/registry.py`, `evaluators/judge.py`, `analysis/metrics.py`, `demo/configs/{good,weak,fixed}.json`, `frontend/src/lib/names.ts`, `frontend/src/pages/run.tsx`. Test `tests/unit/test_retrieval.py`, `test_judge.py`, `test_metrics.py`, `test_demo.py`.

**Interfaces:**
- `retrieval_recall(k: int | None = None, pass_mark: float = 1.0)`: share of the case's `reference_context` doc IDs among the first `k` found (`None`: all found).
- `retrieval_rank(within: int = 3)`: score is 1 / rank of the first right document, 0 if none; passes if that rank is at most `within`. The mean of this score is the MRR.
- `citation_validity(pattern: str = r"\[([\w-]+)\]", required: bool = False)`: every ID cited in the answer was found by the app. No citation: `not_applicable`, or `fail` if `required`.
- `judge_context_relevance`: judge with sections `question` and `context`; the mock judge scores the share of question words in the context.
- `EvaluatorMetric` gains `mean_score: float | None`: mean over passed and failed results, `None` if there are none.
- Labels are unique `doc_id`s. A case without `reference_context` is `not_applicable`. "Reported" means `"retrieved" in response.model_fields_set`.

- [ ] **Step 1: Write the failing tests**

```python
def test_recall_counts_each_right_document_once():
    r = recall(want=["a", "b"], found=["b", "x", "b"])
    assert (r.status, r.score) == ("fail", 0.5) and r.evidence == [{"missing": ["a"], "found": ["b", "x"]}]

def test_k_limits_what_counts():
    assert recall(want=["a"], found=["x", "y", "a"], k=2).status == "fail"
    assert recall(want=["a"], found=["x", "y", "a"], k=3).status == "pass"

def test_no_labels_is_not_applicable_and_an_empty_search_is_a_miss():
    assert recall(want=[], found=["x"]).status == "not_applicable"
    assert recall(want=["a"], found=[]).score == 0

def test_search_that_is_not_reported_is_an_error():
    r = Recall({}).evaluate(case(want=["a"]), AdapterResponse.model_validate({"output": "hi"}))
    assert r.status == "error" and "did not report" in r.rationale

def test_rank_scores_one_over_the_position():
    assert rank(want=["a"], found=["x", "a"]).score == 0.5
    assert rank(want=["a"], found=["x"]).score == 0

def test_citations():
    assert cite("See [a].", found=["a"]).status == "pass"
    assert cite("See [b].", found=["a"]).evidence == [{"not_found_by_the_app": ["b"]}]
    assert cite("No source.", found=["a"]).status == "not_applicable"
    assert cite("No source.", found=["a"], required=True).status == "fail"

def test_mean_score_is_none_when_nothing_was_scored(): ...
def test_demo_retrieval_numbers():      # recall misses 0, 46, 0; MRR 0.979, 0.326, 0.979 (3 decimals)
def test_critical_cases_pass_both_checks_in_good_and_fixed(): ...
```

- [ ] **Step 2:** Run `pytest tests/unit`. Expected: the new tests fail, the rest pass.
- [ ] **Step 3:** Implement. Add `retrieval_recall` (`k: 3`) and `retrieval_rank` to the three demo configs. The run table gains a "Mean score" column.
- [ ] **Step 4:** Run the backend and frontend suites, then `python demo/run_demo.py` on a new stack. Expected: all pass; weak still exits 1 and fixed 0.
- [ ] **Step 5:** Commit `feat: retrieval checks`.

### Task 2: Why did it fail?

**Files:** Create `analysis/diagnosis.py`. Modify `analysis/metrics.py`, `api/routes/runs.py`, `api/schemas.py`, `reports.py`, `frontend/src/pages/{run,run-case}.tsx`, `frontend/src/api/runs.ts`. Test `tests/unit/test_diagnosis.py`, `test_reports.py`, `tests/integration/test_read_routes.py`, `run.test.tsx`, `run-case.test.tsx`.

**Interfaces:**
- `diagnose(case: CaseView) -> list[Cause]`, `Cause {kind, reason, evaluator: str | None}`. A case with no failed evaluator and no app failure gives `[]`.

| Kind | When | Words on the page |
|---|---|---|
| `app_failed` | The app gave no answer | App failed |
| `retrieval_miss` | `retrieval_recall` failed | Right document not found |
| `unsupported_claim` | `judge_groundedness` failed | Claim without support |
| `wrong_tool_use` | An evaluator in `TOOL_CHECKS` failed | Wrong tool use |
| `wrong_answer` | `judge_correctness` failed, no cause above applies, and recall passed or does not apply | Wrong answer although the documents were right |
| `not_known` | `judge_correctness` failed, no cause above applies, and recall is missing or an error | Cause not known |
| `other_check` | Only other evaluators failed | Another check failed |

- `TOOL_CHECKS`: `tool_arguments`, `forbidden_tools`, and the evaluators of Task 3.
- `RunSummary.causes: dict[kind, int]` and `RunSummary.failed_cases: int`.
- `GET /runs/{id}/cases?cause=<kind>`; case rows and `RunCaseDetail` gain `causes`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_miss_and_an_invented_claim_are_both_named():
    assert kinds(recall="fail", grounded="fail", correct="fail") == ["retrieval_miss", "unsupported_claim"]

def test_right_documents_but_wrong_answer():
    assert kinds(recall="pass", grounded="pass", correct="fail") == ["wrong_answer"]

def test_without_the_recall_check_the_cause_is_not_guessed():
    assert kinds(recall=None, grounded="pass", correct="fail") == ["not_known"]
    assert kinds(recall="error", grounded="pass", correct="fail") == ["not_known"]

def test_a_passed_case_has_no_cause(): ...
def test_weak_demo_causes():   # retrieval_miss 46, unsupported_claim 35, wrong_tool_use 5
def test_cause_filter_matches_the_summary(client, mixed_run): ...
```

Frontend: "a run made before this check existed says the cause is not known, and why"; "counts say that a case can have several causes".

- [ ] **Step 2:** Run them. Expected: fail.
- [ ] **Step 3:** Implement. The run page gets a "Why cases failed" section: one row per cause, count of failed cases, link to the filtered list. The case page shows the causes above the scores, each linking to its document, score or tool call.
- [ ] **Step 4:** Both suites, then `measure_api.py` on the demo data. Expected: all pass, every p95 under 500 ms.
- [ ] **Step 5:** Commit `feat: causes of failed cases`.

### Task 3: Agent checks

**Files:** Create `evaluators/agent.py`. Modify `evaluators/base.py` (`GRADING_KEYS`), `evaluators/registry.py`, `analysis/diagnosis.py`, `frontend/src/lib/names.ts`. Test `tests/unit/test_agent.py`, `tests/integration/test_executor.py`.

**Interfaces:** Case metadata, checked with Pydantic; a malformed rule is an evaluation `error` that names the field.

```json
{"tool_rules": {"paths": [[{"name": "lookup_order", "arguments": {"order_id": "ORD-1001"}}]],
                "optional": ["search_help"], "before": [["lookup_order", "create_ticket"]], "max_calls": 4},
 "expected_outcome": {"calls": [{"name": "create_ticket"}], "terms": ["one working day"]}}
```

| Evaluator | Passes when | Not applicable when |
|---|---|---|
| `task_success` | The final result holds: each `expected_outcome` call succeeded, whatever came before it, and each term is in the answer | No `expected_outcome` |
| `tool_path` | The calls match any one of `paths`, in any order except the pairs in `before`; extra calls only if `optional` | No `paths` and no `before` |
| `tool_schema(tools: {name: JSON Schema})` | Every call to a named tool has valid arguments | None of those tools was called |
| `step_budget(max_calls=10, max_repeats=2)` | At most `max_calls` calls (the case's value wins), and no identical call more than `max_repeats` times | The app reported no tool calls field |
| `error_recovery(tell_user_terms=[])` | After a failed call, a later call to that tool succeeds, or the answer holds one of the terms | No call failed and the case has no `simulate_tool_error` |

`simulate_tool_error` is not a grading key: the app must see it. If it is set and no call failed, `error_recovery` is an `error`, because the test did not happen. Every failure gives the step number and tool name in `rationale`. Arguments are compared with `_same` from `deterministic.py`.

- [ ] **Step 1: Write the failing tests**

```python
def test_two_valid_paths_are_equal():
    rules = {"paths": [[A, B], [C]], "before": []}
    assert path(rules, [B, A]).status == path(rules, [C]).status == "pass"

def test_order_matters_only_where_it_is_asked_for():
    r = path({"paths": [[A, B]], "before": [["a", "b"]]}, [B, A])
    assert r.status == "fail" and r.rationale == "Step 1: b was called before a"

def test_an_extra_call_fails_unless_optional(): ...
def test_repeated_call_names_tool_and_step():
    r = budget([A, A, A], max_repeats=2)
    assert r.status == "fail" and "Step 3: a was called 3 times with the same arguments" in r.rationale

def test_success_ignores_the_route_but_not_a_failed_call(): ...
def test_recovery_by_retry_and_by_telling_the_user(): ...
def test_simulated_error_that_never_happened_is_an_error(): ...
def test_malformed_rules_are_an_evaluation_error(): ...
def test_app_never_sees_rules_or_outcome(db, project, deps): ...   # but does see simulate_tool_error
```

- [ ] **Step 2:** Run them. Expected: fail.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Whole backend suite. Expected: all pass.
- [ ] **Step 5:** Commit `feat: agent checks`.

### Task 4: A demo agent that takes several steps

**Files:** Create `demo/support_assistant/agent.py`, `demo/data/agent_v1.jsonl`, `demo/configs/agent_{good,weak}.json`, `demo/run_agent_demo.py`. Modify `docker-compose.yml` (allow-list), `.github/workflows/ci.yml`, `frontend/e2e/setup.ts`. Test `tests/unit/test_agent_demo.py`.

**Interfaces:**
- `answer_agent_good(payload)`, `answer_agent_weak(payload)`: real rule-based loops over the existing tools with a hard stop of 12 steps, `simulated: true`, one span per step.
- `metadata.simulate_tool_error: "<tool>"` makes that tool's first call fail with "Service busy".
- The weak agent repeats a failed call without end (until the hard stop), opens a ticket before looking up the order in some cases, and sends an order number without its prefix in others.
- `run_agent_demo.py --ids PATH` adds `agent: {dataset_version_id, runs: {good, weak}}` to the JSON file that `run_demo.py` wrote.

- [ ] **Step 1: Write the failing tests.** 15 cases: 5 look up then refund check, 4 refund then ticket, 3 with two valid paths, 3 with a simulated error.

```python
def test_dataset_is_valid_and_every_case_has_an_outcome(): ...            # 15 cases
def test_good_agent_passes_every_agent_check(): ...
def test_weak_agent_fails_each_check_at_least_once(): ...
def test_weak_agent_stops_at_12_steps(): ...
def test_answers_repeat_exactly(): ...
```

- [ ] **Step 2:** Run them. Expected: fail.
- [ ] **Step 3:** Implement. Fix the agents or the cases until the tests hold; never change a check to fit the demo.
- [ ] **Step 4:** Whole suite, then both demo scripts on a new stack. Expected: exit 0.
- [ ] **Step 5:** Commit `feat: multi-step demo agent`.

### Task 5: Your own evaluators

**Files:** Create `evaluators/custom.py`, `demo/custom_evaluators.py`, `docs/CUSTOM_EVALUATORS.md`. Modify `settings.py`, `evaluators/registry.py`, `docker-compose.yml`, `.env.example`, `frontend/src/pages/config-form.tsx`. Test `tests/unit/test_custom.py`, `tests/integration/test_read_routes.py`.

**Interfaces:**
- Setting `EVALFORGE_EVALUATOR_ALLOWLIST: list[str]`, items `package.module:Class`, read by the API and the worker. No route accepts code or a new target.
- `load_custom(targets: list[str]) -> dict[str, type[Evaluator]]`. It refuses, with a message that names the target: a class that is not an `Evaluator`, a name that is taken, and a name that starts with `judge_`.
- A custom evaluator's `definition` gains `source_hash`, the SHA-256 of its module's file, so an edit always makes a new version. A resumed run with a changed file is refused by the existing `_refuse_mixed_evaluators`.
- `catalogue()` gains the kind `custom`. The example is `no_promises(phrases: list[str])`.

- [ ] **Step 1: Write the failing tests**

```python
def test_only_listed_evaluators_exist(settings): ...                       # unlisted name: "Unknown evaluator"
def test_a_changed_file_is_a_new_version(tmp_path, monkeypatch): ...
@pytest.mark.parametrize("bad", ["no_class", "taken_name", "judge_name", "not_an_evaluator"])
def test_unusable_evaluators_are_refused_by_name(bad): ...
def test_one_that_crashes_is_an_evaluation_error_for_that_case_only(db, project, deps): ...
def test_catalogue_says_custom(client): ...
```

- [ ] **Step 2:** Run them. Expected: fail.
- [ ] **Step 3:** Implement. The guide shows the example in full, how versions are pinned, and that this code runs inside the worker with no sandbox and no time limit.
- [ ] **Step 4:** Both suites. Expected: all pass.
- [ ] **Step 5:** Commit `feat: trusted custom evaluators`.

### Task 6: Reviews, final decisions and overrides (API)

**Files:** Create migration `0010_reviews.py`, `reviews/{__init__,answers,service}.py`, `api/routes/reviews.py`. Modify `models.py`, `runs/executor.py`, `analysis/metrics.py`, `api/{app,schemas}.py`, `api/routes/runs.py`. Test `tests/integration/test_reviews.py`, `test_isolation.py`, `test_migrations.py`.

**Tables** (all project-owned; ratings and overrides are only ever added, never changed or deleted):
- `run_cases.answer_hash` (nullable, indexed): `answer_hash(case_pk, output, retrieved, tool_calls)` over the stored, redacted values. The migration fills it for existing answered rows.
- `review_sets`: `name` (unique per project), `questions` (`correctness`, `groundedness`), `reviewers`.
- `review_items`: `set_id`, `answer_hash`, `run_case_id` (for its text only), `position`; unique on set and hash.
- `review_ratings`: `item_id`, `reviewer`, `question`, `verdict` (`pass`, `fail`, `unsure`), `note`, `final`. A reviewer's newest row counts.
- `result_overrides`: `evaluation_result_id`, `status` (`pass`, `fail`), `reason` (required), `author`.

**Interfaces:**
- `POST /review-sets {name, questions, reviewers, run_ids (1-10), select: "all"|"failed"|"disputed", limit (1-200)}`. Same answers are merged. Order comes from hashing set and answer, so versions are mixed. `disputed`: an evaluation error, or a judge score within 0.1 of its pass mark.
- `GET /review-sets`; `GET /review-sets/{id}` with progress per reviewer; `GET /review-sets/{id}/items?reviewer=`.
- `GET /review-items/{id}?reviewer=`: question, expected answer, reference documents, found documents, tool calls, answer, own ratings, and other people's ratings only once this reviewer has rated every question. `POST /review-items/{id}/ratings`. A `final` rating needs a note and at least two reviewers who disagree.
- `POST /evaluation-results/{id}/overrides`. `ResultOut` gains `id` and `overrides`. `EvaluatorMetric` gains `overridden: int` and `pass_rate_with_overrides: float | None`.

- [ ] **Step 1: Write the failing tests**

```python
def test_an_item_does_not_say_where_the_answer_came_from(client, review):
    text = json.dumps(client.get(f"/review-items/{review.item}?reviewer=A").json())
    for hidden in (*review.run_ids, *review.config_ids, "support-assistant", "judge", "score", "simulated"):
        assert str(hidden) not in text

def test_other_ratings_stay_hidden_until_you_have_rated(client, review): ...
def test_the_same_answer_from_two_runs_is_one_item(client): ...
def test_a_changed_mind_keeps_both_ratings_and_the_newest_counts(client, review): ...
def test_final_decision_needs_a_disagreement_and_a_note(client, review): ...
def test_override_keeps_the_score_and_the_gate_ignores_it(client, blocked_run):
    before = gate(client, blocked_run)
    override_every_failure(client, blocked_run)
    assert gate(client, blocked_run)["checks"] == before["checks"]
    assert summary(client, blocked_run)["pass_rate_with_overrides"] == 1.0

def test_archived_project_and_read_only_key_cannot_rate(client, review): ...
def test_migration_fills_hashes_for_old_answers(old): ...
```

Add every new ID route to `REQUESTS` in `test_isolation.py`.

- [ ] **Step 2:** Run them. Expected: fail.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Whole suite; upgrade a copy of the demo database. Expected: all pass, no answered row without a hash.
- [ ] **Step 5:** Commit `feat: blind reviews and overrides`.

### Task 7: Review pages

**Files:** Create `pages/reviews.tsx`, `pages/review-item.tsx`. Modify `router.tsx`, `AppShell.tsx` (section "Reviews"), `run-case.tsx` (override dialog and history), `run.tsx`. Test `reviews.test.tsx`, `run-case.test.tsx`.

```
Review: calibration        Reviewer: Shail        12 of 39 rated
Question            How long does a refund take?
Expected answer     Refunds arrive within 5 working days.
Answer to rate      Refunds take 5 working days. We also guarantee ...
Documents the app found   > refund-timing   > returns-policy

Is the answer correct?                (1) Yes   (2) No   (3) Cannot tell
Is every claim in it supported?       (4) Yes   (5) No   (6) Cannot tell
Note (optional) [                                         ]
[Back]                                             [Save and next]
```

- [ ] **Step 1: Write the failing tests**: ratings by keyboard, and digits typed in the note stay text; nothing on the page names a run or a score; leaving and returning opens the first unrated answer; a failed save keeps what was chosen; both questions are needed before "Save and next"; an override needs a reason, and the page shows the original score, the new one, who and when; a read-only key sees no buttons.
- [ ] **Step 2:** Run them. Expected: fail.
- [ ] **Step 3:** Implement with the existing components and styles.
- [ ] **Step 4:** Frontend suite, lint, types, contrast. Look at both pages at 1280 and 375 px, light and dark.
- [ ] **Step 5:** Commit `feat: review pages`.
- [ ] **Step 6: Stop.** Show Shail the rating page and wait for an OK. It will be used 40 times, so changes are cheap now and expensive after rating has started.

### Task 8: Agreement between judge and people

**Files:** Create `analysis/agreement.py`, `pages/agreement.tsx`, `demo/data/calibration_v1.jsonl`, `demo/configs/calibration_{good,weak}.json`. Modify `api/routes/reviews.py`, `reports.py`. Test `tests/unit/test_agreement.py`, `tests/integration/test_reviews.py`, `agreement.test.tsx`.

**Interfaces:**
- `agreement(pairs: list[tuple[bool, bool]], seed: int = 0) -> Agreement {n, agree, rate, rate_low, rate_high, kappa, kappa_low, kappa_high, both_pass, both_fail, only_judge_passes, only_person_passes, note}`. Intervals: 95% bootstrap over answers, 10,000 resamples.
- The human verdict of an answer: the `final` rating if there is one, else the verdict all reviewers share. Otherwise the answer is `undecided` and left out.
- `GET /review-sets/{id}/agreement` returns, for each question and each evaluator version that scored these answers: the judge model, `simulated`, the numbers above, and counts of `unrated`, `undecided`, `unsure` and `judge_error`. `correctness` pairs with `judge_correctness`, `groundedness` with `judge_groundedness`.
- `n == 0`: status `not_done`. `n < 20`: kappa is `None`, note "Too few rated answers". One class only: kappa is `None`, note "All human ratings are the same".

- [ ] **Step 1: Write the failing tests**

```python
def test_known_table():      # 20 both pass, 10 both fail, 5 and 5 split
    a = agreement([(True, True)] * 20 + [(False, False)] * 10 + [(True, False)] * 5 + [(False, True)] * 5)
    assert (a.n, a.rate) == (40, 0.75) and a.kappa == pytest.approx(0.4667, abs=1e-4)

def test_kappa_is_not_available_when_all_ratings_are_equal(): ...
def test_nothing_rated_is_not_done_not_zero(): ...
def test_disagreement_without_a_decision_is_left_out_and_counted(client): ...
def test_two_judges_are_compared_with_the_same_ratings(client): ...
def test_calibration_questions_are_new():   # 24 valid cases, none of the inputs in support_v1
def test_calibration_gives_enough_different_answers():   # 35 to 48 hashes from good + weak
```

- [ ] **Step 2:** Run them. Expected: fail.
- [ ] **Step 3:** Implement. The page lists each answer where judge and person differ, with a link to its case; only the agreement page links ratings to runs. Reports gain a calibration line, "not done" until there are ratings.
- [ ] **Step 4:** Both suites. Expected: all pass.
- [ ] **Step 5:** Commit `feat: agreement between judge and reviewers`.

### Task 9: From a failure to a test case

**Files:** Create migration `0011_case_proposals.py`, `proposals.py`, `api/routes/proposals.py`, `pages/{proposals,propose-case}.tsx`. Modify `models.py`, `api/app.py`, `router.tsx`, `trace.tsx`, `run-case.tsx`, `dataset-version.tsx`. Test `tests/integration/test_proposals.py`, `test_isolation.py`, `proposals.test.tsx`.

**Interfaces:**
- Table `case_proposals`: `trace_pk`, `dataset_id`, `body` (a `CaseIn`), `note`, `proposed_by`, `status` (`proposed`, `approved`, `rejected`), `decided_by`, `decision_note`, `version_id`, `decided_at`.
- `GET /traces/{id}/case-draft`: a `CaseIn` from the redacted trace, with the expected answer empty. For a trace from a run it starts from that run's case.
- `POST /case-proposals {trace_id, dataset_id, case, note, proposed_by}`; `GET /case-proposals?status=`; `GET /case-proposals/{id}`.
- `POST /case-proposals/{id}/approve {version_id, decided_by}`: `version_id` must be a draft of that dataset; the case is added and the status set in one transaction. `POST /case-proposals/{id}/reject {decided_by, decision_note}`.
- `GET /dataset-versions/{id}/cases` items stay `CaseIn`; the page gets `lineage: {case_id: trace_id}`, found by dataset and case ID, so it survives cloning.
- Text is redacted again on save. `has_secret` after that is a 422 that names the field.

- [ ] **Step 1: Write the failing tests**

```python
def test_only_an_approved_case_enters_a_version(client): ...
def test_approving_twice_adds_one_case(client): ...                      # the second call is 409
def test_a_published_version_refuses_it_and_the_proposal_stays_open(client): ...
def test_case_id_already_in_the_version_is_a_clear_conflict(client): ...
def test_lineage_leads_to_the_trace_even_after_cloning(client): ...
def test_personal_details_and_secrets_do_not_get_in(client): ...
def test_adding_a_proposed_case_does_not_tell_the_app_where_it_came_from(client): ...
```

- [ ] **Step 2:** Run them. Expected: fail.
- [ ] **Step 3:** Implement. Trace and failed-case pages get "Make this a test case".
- [ ] **Step 4:** Both suites. Expected: all pass.
- [ ] **Step 5:** Commit `feat: turn a failure into a test case`.

### Task 10: Whole-story tests and docs

**Files:** Create `frontend/e2e/deeper.spec.ts`. Modify `e2e/a11y.spec.ts`, `scripts/measure_api.py`, `README.md`, `docs/PROGRESS.md`, `.github/workflows/ci.yml`.

- [ ] **Step 1:** Browser tests: see that weak fails mostly because the right document was not found, open one such case, turn it into a proposal, approve it into a draft; find the step where the weak agent went wrong; rate two answers with made-up test ratings, see "Too few rated answers"; override a result and see the gate unchanged.
- [ ] **Step 2:** Add every new page and dialog to the accessibility scan, light and dark, at 375 and 320 px.
- [ ] **Step 3:** Run everything on a new, empty stack: both suites, lint, types, both demo scripts, browser tests, `measure_api.py` with the new read routes. Expected: all pass, every p95 under 500 ms.
- [ ] **Step 4:** Update README and PROGRESS with measured numbers only. Calibration and Gemini are listed as not done.
- [ ] **Step 5:** Commit `feat: end-to-end tests for the deeper checks`.

Test ratings exist only in throwaway test databases and are never reported as calibration.

### Task 11: The real Gemini sample

**Starts only when Shail has set the key and given the limits.**

**Files:** Create `demo/support_assistant/gemini.py`, `demo/data/real_sample_v1.jsonl`, `demo/configs/real_{good,weak}.json`, `demo/real_sample.py`. Modify `docker-compose.yml` (allow-list, `DEMO_GEMINI_*`), `.env.example`. Test `tests/unit/test_gemini_demo.py` with a stand-in client.

**Interfaces:**
- `answer_gemini_good(payload)`, `answer_gemini_weak(payload)`: the existing search and tools, then one Gemini call that writes the answer and cites `[doc_id]`. Weak uses title-only search and a prompt that does not say to stay with the articles. `simulated: false`; `latency_ms` is the model call plus search, without waiting.
- `DEMO_GEMINI_MODEL=gemini-3.1-flash-lite`, `DEMO_GEMINI_MAX_CALLS=25` per worker process, at least `DEMO_GEMINI_PAUSE_S=6` between calls. The app has its own cap because it cannot use EvalForge's limiter. Google's library must not retry by itself.
- 10 cases chosen across topics: 7 help questions, 3 tool cases, 3 of them critical. `metadata` has the same keys as in the main set.
- Evaluators: `judge_correctness`, `judge_groundedness`, `retrieval_recall`, `retrieval_rank`, `citation_validity`, `required_terms`, `tool_arguments`, `forbidden_tools`. Run limits: `concurrency 1`, `timeout_s 120`, `max_retries 0`.
- `real_sample.py --plan` prints the calls and makes none; `--go` runs. It refuses `--go` if the worker's limits are lower than the plan needs.

| Part | App calls | Judge calls |
|---|---|---|
| Sample, 2 versions of 10 cases | 20 | 40 |
| Calibration set, 2 versions of 24 cases, two questions | 0 | 96 |
| Total, before any repeated judge call | 20 | 136 |

One website reports 500 free requests a day for Flash-Lite, read on 2026-12-26. Google's own page does not give the number, so Shail's figure decides. If it is under 136, run the parts on different days.

- [ ] **Step 1: Write the failing tests**: the cap stops the 26th call before it is sent; a 429 becomes an app failure with a clear reason; the key never appears in an answer, error, span or log; `--plan` makes no call; replies are not marked simulated.
- [ ] **Step 2:** Run them. Expected: fail. Then implement. Expected: pass, with no key set.
- [ ] **Step 3:** Run one case only and check the trace, tokens and both quota counters.
- [ ] **Step 4:** Run the sample and the calibration set with the Gemini judge. Report app failures and evaluation errors as they are; do not repeat a run to get a nicer number.
- [ ] **Step 5:** Set the provider back to `mock`. Save the reports in `docs/results/`. State the sample size next to every number: with 10 pairs, "inconclusive" is a likely and honest result.
- [ ] **Step 6:** Commit `feat: real Gemini sample`.

### Task 12: Calibration results

- [ ] **Step 1: Stop.** Make the review set from the two calibration runs, give Shail the link, and wait. Claude does not look at judge results together with Shail before the ratings are finished.
- [ ] **Step 2:** Read the agreement for the Gemini judge and, separately and labelled simulated, for the mock judge.
- [ ] **Step 3:** Write the result in `docs/PROGRESS.md`: n, agreement and kappa with intervals, the four counts, and what the disagreements have in common. A poor result is reported as it is. If a rubric is changed because of it, this set no longer counts as independent, and the text says so.
- [ ] **Step 4:** Commit `docs: calibration results`.

If Shail stops after Task 10, or rates later, calibration stays "not done" everywhere and Phase 4 can still start.

## Finish

One independent review of the whole phase, one round of fixes, full check. Then Shail decides about pushing.

## Not in this phase

Accounts and roles, live-traffic sampling (FR-08), scheduled runs, nDCG, and a sandbox for custom evaluators.

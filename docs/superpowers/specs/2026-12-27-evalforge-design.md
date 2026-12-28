# EvalForge design

Status: approach approved by Shail on 2026-12-27, with "free tier only" for real model calls.
Source: `EvalForge_PRD_and_Feature_Requirements.pdf` v1.0 (2026-12-26), "the PRD" below. FR numbers are the PRD's.
It replaces the earlier December 16 proposal. Items marked *(my call)* were filled in by Claude.

## Intent

A standalone, open-source tool that tests other AI apps. It runs the same cases against a baseline and a
candidate, shows why cases failed, and blocks a bad release in CI. It is mainly a portfolio piece for AI
engineering interviews *(my reading, not confirmed)*, so every score must be explainable and every number real
or clearly labelled as simulated.

## Goals

- A 100-case support dataset runs against a good and a deliberately weakened assistant.
- The weakened one fails the release gate; the corrected one passes.
- Every failure links to its trace, its evidence and the evaluator's reason.
- All P0 features work before any P1 feature starts.

## Non-goals

Training models, a general chat interface, hosting production models, changing customers' systems.
Left out for now: scheduling, drift alerts, team roles, live-traffic sampling (FR-08, the scheduling half of FR-20, P2).

## What would make this a failure

- A simulated result presented as a real one, or an automated score presented as fact.
- A gate that passes because data was missing.
- A surprise bill.

## Approaches considered

| Way | Trade-off |
|---|---|
| **Own evaluators, one backend plus workers (picked)** | More code to write, but every score can be explained |
| Wrap DeepEval or Ragas | Faster metrics, but the scoring is someone else's and harder to defend |
| Command line only, no server | Smallest, but loses the trace explorer and comparison screens the PRD needs |

Shail approved the first as part of the full design.

## Decisions

**Spending.** Free tier only. The 100-case runs use the offline mock. A real Gemini sample covers 10 cases per
version *(my call)*: 20 app calls plus 40 judge calls. No paid calls. Quorum met a limit of 20 requests a day
on one Gemini model, so the model name, requests per minute and requests per day are settings. When the daily
limit is reached, the run stops, keeps its partial results, and marks the rest as skipped. Tests and CI never call Gemini.

**Demo app.** A customer-support assistant for a fictional shop. It searches about 20 help articles and can call
`lookup_order`, `check_refund_eligibility` and `create_ticket`. Search is real code even offline, so search misses
are real. Only the writing of the answer is simulated by the mock. The weak version searches badly, adds
unsupported claims and sometimes calls a tool wrongly. All data is synthetic.

**Mock judge.** A fixed word-overlap rule, labelled `simulated` in the database, the screens and the reports. It
proves the pipeline works; it says nothing about real answer quality.

**Counting rules** *(my call)*
- An evaluator's applicable cases are all cases minus those marked not applicable.
- Pass rate = pass / (pass + fail). Coverage = (pass + fail) / applicable.
- Evaluation error rate = evaluation errors / applicable.
- An app failure is counted separately from an evaluation error, and both lower coverage.
- A metric with nothing scored is "unavailable", never zero, and fails the gate if required.

**Comparison.** Only cases present in both runs count; the rest are listed. The difference gets a 95% paired
bootstrap interval. If the interval includes zero, the verdict is "inconclusive".

**Gate.** Exit code 0 is pass, 1 is fail, 2 is a system error. Default limits are the PRD's section 8 values.

**Calibration.** Shail rates about 40 answers on a page that hides which version wrote them. Claude does not
supply these ratings. Until they exist, calibration is reported as not done.

**Technology.** React and TypeScript, FastAPI, PostgreSQL, Redis, Python workers, Docker Compose. A small
Redis queue is written in-house *(my call)*: one job per run, with progress saved per case in PostgreSQL, so a
restarted worker carries on where it stopped. It also runs on Windows, where common Python queues struggle.

**Safety.** API keys are stored hashed and tied to a project. Secrets and personal details are removed before
traces are saved. REST adapters may only call allowed hosts and name an environment variable for credentials
instead of storing them. Python adapters load only from an allow-list.

**Location.** `C:\Users\s_pat\evalforge`, branch `main`. Commit after each tested phase; push only with Shail's OK.

## Phases

Each phase ends in working, tested software and gets its own detailed plan when it starts.

1. **Engine and gate**: datasets, configs, adapters, traces, evaluators, runs, comparison, gate, API, command
   line, demo app and 100 cases. Covers the backend of FR-01 to 04, 06, 07, 09 to 11, 15 to 18, plus report export.
2. **Dashboard**: the screens for those same features.
3. **Deeper checks**: RAG diagnosis (FR-12), agent checks (FR-13), custom evaluators and calibration (FR-14),
   human review (FR-19), turning failures into test cases (FR-05), and the real Gemini sample.
4. **Showcase**: view-only public demo with saved results, README, screenshots, architecture diagram, 5-minute demo script.

## Left to the builder

Screen styling, help article wording, and internal helper names.

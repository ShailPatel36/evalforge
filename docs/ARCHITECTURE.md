# How EvalForge is built

```mermaid
flowchart LR
  person([Person]) --> dash[Dashboard<br/>React]
  ci([CI or terminal]) --> cli[Command line]
  dash --> api[API<br/>FastAPI]
  cli --> api
  api <--> db[(PostgreSQL<br/>all results)]
  api -- run ID --> queue[(Redis<br/>queue and limits)]
  queue --> worker[Worker]
  worker <--> db
  worker -- question --> app[App under test<br/>REST or Python]
  app -- answer, documents, steps --> worker
  worker -- answer to score --> judge[Judge<br/>Gemini, or simulated]
  judge --> worker
```

The API and the worker are two processes from one Python package. The API also serves the built dashboard, so both share
one address and no cross-origin access is needed.

## The path of one case

1. **Start.** `POST /runs` stores the run and one waiting row for each case, then puts the run's ID in the queue. The
   reply comes back at once.
2. **Claim.** A worker takes the ID and holds a database lock for the whole run, so two workers never do the same run.
3. **Ask.** The worker sends the question to the app. The app does not get the expected answer or any other grading data.
   Timeouts and temporary errors are tried again, up to the run's limit.
4. **Score.** Each evaluator gives *pass*, *fail*, *not applicable* or *error*. Rules run in the worker; judge questions
   go to the model. An app that fails is recorded as failed, not as a wrong answer.
5. **Save.** Secrets and personal details are removed from the trace, then trace and scores are saved. If the worker
   dies, another one carries on with the cases that are left.
6. **Decide.** Numbers are worked out from the saved results when somebody asks. The gate compares the run with a
   baseline, case by case, and stores its decision with the reason for every check.

## Where things are

| Part | Folder |
|---|---|
| Calling the app under test | [backend/src/evalforge/adapters](../backend/src/evalforge/adapters) |
| Scoring one answer | [backend/src/evalforge/evaluators](../backend/src/evalforge/evaluators) |
| Running and recovering | [backend/src/evalforge/runs](../backend/src/evalforge/runs) |
| Rates, intervals, causes, agreement | [backend/src/evalforge/analysis](../backend/src/evalforge/analysis) |
| Release gate | [backend/src/evalforge/gates](../backend/src/evalforge/gates) |
| Blind reviews | [backend/src/evalforge/reviews](../backend/src/evalforge/reviews) |
| Dashboard | [frontend/src](../frontend/src) |
| Demo apps and their data | [demo](../demo) |

## Six decisions, and what each one costs

**1. The gate fails when a number is missing.** A judge that is down, or a critical case that never ran, blocks the
release.
*Cost:* an outage can block a good version, and somebody has to run it again.

**2. Two versions are compared case by case, with a 95% interval.** One version cannot look better because it got easier
questions, and a difference that could be chance is called inconclusive.
*Cost:* small test sets rarely prove anything. In the sample with 10 real Gemini answers, most checks stay inconclusive.

**3. App failures, evaluation errors and wrong answers are counted apart.** A broken judge then never looks like a bad
app.
*Cost:* more words for a reader to learn, and every number needs its "of how many".

**4. Own evaluators instead of a library.** Each one is short, tested and versioned, so a run records exactly how it was
scored, and a run that is continued with other rules is refused.
*Cost:* fewer ready-made measures than a library offers, and the work to maintain them.

**5. A small queue of our own on Redis, with PostgreSQL as the truth.** The queue holds only run IDs. If one gets lost,
the worker finds the run in the database and puts it back.
*Cost:* recovery is our own code to test, and one worker does one run at a time.

**6. The public demo replays saved replies.** It shows the real pages without a server to pay for or to attack.
*Cost:* visitors cannot try their own data, and the replies must be recorded again when the API changes. A test fails
when that is due.

## What it is not built for

One computer or a trusted network, one shared key per project, and datasets of hundreds of cases. It has no user accounts,
no TLS and no rate limit of its own. Load and very large datasets have not been tested. See the limits in
[PROGRESS.md](PROGRESS.md).

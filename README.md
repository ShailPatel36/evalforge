# EvalForge

EvalForge tests AI applications before you release them. It runs the same cases against your current version
and a new one, explains every failure, and blocks the release when quality drops.

**Status:** the engine, HTTP API and command line work. The dashboard is next. This is a portfolio project
and is not claimed to be production-ready.

## See it work

You need Docker and Python 3.12. No API key is needed: everything runs offline.

```bash
docker compose up -d --build --wait api worker
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r backend/requirements.lock && pip install --no-deps -e backend
python demo/run_demo.py
```

The demo runs a customer-support assistant for a made-up shop on 100 cases, in three versions:

| Version | What it is | Release gate |
|---|---|---|
| good | The baseline | |
| weak | Searches titles only, invents promises, looks up the wrong orders | FAIL, exit code 1 |
| fixed | The same candidate with those faults repaired | PASS, exit code 0 |

Reports are written to `reports/`. Measured numbers are in [docs/PROGRESS.md](docs/PROGRESS.md).

**What is real and what is simulated.** Search, tools, scoring, statistics and the gate are real code. Offline,
the assistant copies sentences instead of generating them, its timings and token counts are made up, and the
"judge" is a word-overlap rule. All of that is labelled *simulated* in the database and in every report. It shows
that the tool works, not how good any model is.

## Test your own app

1. Create a project and a key with the admin key (`EVALFORGE_ADMIN_KEY`): `POST /projects`, then
   `POST /projects/{id}/api-keys`. Interactive API docs are at http://127.0.0.1:8020/docs.
2. Give your app an endpoint that takes `{"case_id", "input", "metadata"}` and returns at least `{"output": "..."}`.
   It can also return `retrieved`, `tool_calls`, `input_tokens`, `output_tokens`, `model` and `spans`.
3. Copy `.env.example` to `.env`. Set `EVALFORGE_REST_ALLOWED_HOSTS=["host.docker.internal"]` to reach an app on your
   own computer, and `MY_APP_TOKEN` if your app needs a bearer token. Then run `docker compose up -d` again.
4. Write a config like [demo/configs/good.json](demo/configs/good.json) with
   `"adapter": {"type": "rest", "url": "...", "auth_env": "MY_APP_TOKEN"}`.
5. Use the command line, in CI or by hand:

```bash
export EVALFORGE_API_KEY=ef_...
VERSION=$(evalforge import cases.jsonl --dataset support)
RUN=$(evalforge run --config candidate.json --dataset-version $VERSION --wait)
evalforge gate --candidate $RUN --baseline $BASELINE --policy policy.json --report report.md
```

`gate` exits 0 for pass, 1 for fail and 2 for any other problem, so an outage never looks like a verdict.

## How it scores

- **Rules:** exact and normalized match, regex, JSON Schema, required terms, tool arguments, forbidden tools,
  numeric tolerance.
- **Model as judge:** correctness, groundedness, relevance and policy, from versioned rubrics. A reply that cannot
  be read is an evaluation error, never a zero.
- **Pass rate** = passed / (passed + failed). **Coverage** = scored / applicable. App failures and evaluation errors
  are counted separately, and both lower coverage.
- **Comparisons** pair the same cases and give a 95% bootstrap interval. If it includes zero, or there are fewer than
  10 pairs, the verdict is "inconclusive".
- **Groundedness needs evidence.** If the app returns no documents or tool results and the case has none, that is an
  evaluation error, so a broken search cannot hide.
- **The gate fails closed:** a required number that is missing fails the release. So do critical cases that were never
  run, and a baseline that covers too few of the candidate's cases.

## Using Gemini as the judge

Set `EVALFORGE_LLM_PROVIDER=gemini` and `GOOGLE_API_KEY` in `.env`, and set `EVALFORGE_LLM_RPM` and
`EVALFORGE_LLM_RPD` to the limits shown at https://aistudio.google.com/rate-limit. A run stops when the daily limit is
reached and keeps what it has. Google may use free-tier content to improve its products, so send synthetic data only.

## Safety choices and their limits

- Keys are stored hashed and work in one project. Another project's data looks like it does not exist.
- Secrets, emails, phone numbers and card numbers are removed before traces are saved. This is pattern matching: it
  catches common shapes, not everything. Dataset text is stored as you upload it.
- REST adapters call only allowed hosts and do not follow redirects. Python adapters load only listed functions, and
  run inside the worker, so list only code you trust.
- There is no TLS, user login or rate limit on the API. It listens on 127.0.0.1 by default; keep it there.

## Develop

```bash
docker compose --profile test up -d --wait test-db redis
cd backend && pip install -r requirements-dev.lock && pip install --no-deps -e .
pytest && ruff check . && mypy src
```

Design and plan: [docs/superpowers](docs/superpowers).

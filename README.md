# EvalForge

EvalForge tests AI apps before release and blocks the versions that got worse.

**[Open the demo](https://shailpatel36.github.io/evalforge/)**: a saved copy to click through, with nothing to install.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/comparison-dark.png">
  <img src="docs/images/comparison-light.png" width="1280" alt="Comparison of two versions of a support assistant on 100 questions, marked as simulated. Correct answers fell from 99 of 100 to 48 of 100, a change of -51 points with a 95% interval from -60 to -41. The verdict is Regressed.">
</picture>

It asks the old and the new version the same questions, finds what got worse and why, and gives CI a clear yes or no.
This is a portfolio project. It is tested, but it is not claimed to be ready for production.

## What it found

A made-up shop has a support assistant. The *weak* version searches only the titles of the help articles, invents
promises and looks up wrong orders. These three faults were built in on purpose, and
EvalForge is not told about them. The *fixed* version has them repaired. All three got the same 100 questions:

| Version | Correct | Every claim supported | Right article found | Release gate |
|---|---|---|---|---|
| good | 99 of 100 | 100 of 100 | 73 of 73 | the baseline |
| weak | 48 of 100 | 65 of 100 | 27 of 73 | **blocked** |
| fixed | 99 of 100 | 100 of 100 | 73 of 73 | passed |

**The answers and the judge behind these numbers are simulated**, so that anyone can run this without a key. The
assistant copies sentences instead of writing them, its timings and token counts are made up, and the judge is a
word-overlap rule. The search, the tools, the scoring, the statistics and the gate are real code. So the numbers show that
the tool finds faults in an app's behaviour, not how good any model is.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/failed-case-dark.png">
  <img src="docs/images/failed-case-light.png" width="1280" alt="One failed case, marked as simulated. The question is what express delivery costs. The app promised free express delivery for life. Two causes are named: the right document was not found, and a claim has no support.">
</picture>

A small sample with the real Gemini, 10 questions, is in [docs/results](docs/results/README.md). Gemini as a judge has
been compared with one person twice, and the results were [not good enough to rely on](docs/PROGRESS.md).

## Run it yourself

You need Docker and Python 3.12. No API key is needed: everything runs offline.

```bash
docker compose up -d --build --wait api worker
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r backend/requirements.lock && pip install --no-deps -e backend
python demo/run_demo.py
```

The gate should end with exit code 1 for the weak version and 0 for the fixed one. Reports are written to `reports/`.
`python demo/run_agent_demo.py` adds an agent that works in several steps, and names the step where each failure happened.

To see it in a browser, open http://127.0.0.1:8020/app/ and sign in with `local-dev-admin-key`, or with your own
`EVALFORGE_ADMIN_KEY` if you set one.

**More to read:** [how it is built](docs/ARCHITECTURE.md), [the API step by step](docs/API.md),
[a five-minute demo script](docs/DEMO.md), [your own checks](docs/CUSTOM_EVALUATORS.md) and
[what was measured](docs/PROGRESS.md).

## Test your own app

1. In the dashboard, create a project, then a key with Read and Write under its Settings. The API can do the same:
   http://127.0.0.1:8020/docs.
2. Give your app an endpoint that takes `{"case_id", "input", "metadata"}` and returns at least `{"output": "..."}`.
   It can also return `retrieved`, `tool_calls`, `input_tokens`, `output_tokens`, `model` and `spans`.
3. Copy `.env.example` to `.env`. Set `EVALFORGE_REST_ALLOWED_HOSTS=["host.docker.internal"]` to reach an app on your
   own computer, and `MY_APP_TOKEN` if your app needs a bearer token. Then run `docker compose up -d` again.
4. Write a config like [demo/configs/good.json](demo/configs/good.json) with
   `"adapter": {"type": "rest", "url": "...", "auth_env": "MY_APP_TOKEN"}`.
5. Use the command line, in CI or by hand. `BASELINE` is the run ID of the version you use today: run it once in the
   same way, and keep the ID that `evalforge run` prints.

```bash
export EVALFORGE_API_KEY=ef_...
VERSION=$(evalforge import cases.jsonl --dataset support)
RUN=$(evalforge run --config candidate.json --dataset-version $VERSION --wait)
evalforge gate --candidate $RUN --baseline $BASELINE --policy policy.json --report report.md
```

`gate` exits 0 for pass, 1 for fail and 2 for any other problem, so an outage never looks like a verdict.

## The dashboard

Everything the command line does can be done and understood in the browser:

- **Runs:** progress, pass rates with their denominators, app failures kept apart from evaluation errors, filters by
  tag and result, cancel, and export to Markdown, JSON or CSV.
- **Cases and traces:** question, expected and actual answer, documents found, tool calls, the reason for every score,
  and a timeline of each step.
- **Why it failed:** each failed case is traced to a cause, such as the right document not found, a claim without
  support, or wrong tool use, with the step where an agent went wrong.
- **Reviews:** people rate answers without knowing which version wrote them. The dashboard then shows how often each
  judge agrees with them, and says so when there are too few ratings to tell. The judges stay hidden until the
  review is finished and its ratings are closed. A person can also override a result with
  a reason; the original stays and the gate keeps using it.
- **From a failure to a test:** propose a failed case or a trace as a new test case. It enters a draft dataset only when
  somebody approves it, and the case links back to its trace.
- **Compare:** the change per evaluator with its 95% interval and verdict, and every case that got worse.
- **Release gate:** check a run against a policy and see which rule blocks it, and why.
- **Datasets, configurations and policies:** import with a check of every row, publish, and save new versions.
- **Settings** (admin key only): project keys and archiving.

<details>
<summary>Two more pictures: why cases failed, and the blocked release</summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/causes-dark.png">
  <img src="docs/images/causes-light.png" width="1280" alt="Why 61 of 100 cases failed, from the simulated demo: right document not found in 46, claim without support in 35, wrong tool use in 5, wrong result with no earlier cause in 1.">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/gate-dark.png">
  <img src="docs/images/gate-light.png" width="1280" alt="The release gate, marked as simulated, blocks the weak version. 5 of 14 checks fail, among them correctness at 48% with a limit of 85%, and 9 critical cases that did not pass.">
</picture>

</details>

A project key opens one project; the admin key opens all. The key is exchanged for a 12-hour session cookie that page
scripts cannot read.

## How it scores

- **Rules:** exact and normalized match, regex, JSON Schema, required terms, tool arguments, forbidden tools,
  numeric tolerance, citations.
- **Search:** were the right documents found, and how high was the first of them.
- **Agents:** task done, allowed path, valid arguments, step limits and repeated calls, recovery from failed calls.
- **Your own:** a Python class you add and trust. See [docs/CUSTOM_EVALUATORS.md](docs/CUSTOM_EVALUATORS.md).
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

## Limits and safety

- Keys are stored hashed and work in one project. Another project's data looks like it does not exist.
- Secrets, emails, phone numbers and card numbers are removed before traces are saved. This is pattern matching: it
  catches common shapes, not everything. Dataset text is stored as you upload it, except cases proposed from a trace,
  which are cleaned again and refused if they hold a password or a key.
- Reviewer names are typed, not proven: anyone with a write key can rate under any name.
- REST adapters call only allowed hosts and do not follow redirects. Python adapters load only listed functions, and
  run inside the worker, so list only code you trust.
- There is no TLS and no rate limit, and people sign in with a shared key, not their own account. The API
  listens on 127.0.0.1 by default; keep it there.

## Develop

```bash
docker compose --profile test up -d --wait test-db redis
cd backend && pip install -r requirements-dev.lock && pip install --no-deps -e .
pytest && ruff check . && mypy src
```

```bash
cd frontend && npm ci
npm run lint && npm run typecheck && npm test
npm run dev        # http://127.0.0.1:5180/app/, using the API on port 8020
```

After changing the API, run `python scripts/openapi.py ../frontend/openapi.json` in `backend`, then `npm run types` in
`frontend`.

**Browser tests** use a second stack on port 8021, so your own data stays untouched. From the repository root:

```bash
export COMPOSE_FILE=docker-compose.yml:docker-compose.e2e.yml COMPOSE_PATH_SEPARATOR=: COMPOSE_PROJECT_NAME=evalforge-e2e
export EVALFORGE_API_URL=http://127.0.0.1:8021 EVALFORGE_ADMIN_KEY=local-dev-admin-key
docker compose up -d --build --wait api worker
python demo/run_demo.py --ids reports/demo-ids.json
python demo/run_agent_demo.py --ids reports/demo-ids.json
(cd frontend && npx playwright install chromium && npm run e2e)
docker compose down -v
```

**The public demo** is the same dashboard on saved replies, as plain files without a server. It needs Node 22:

```bash
cd frontend && npm ci
npm run build:demo && npm run demo                  # http://127.0.0.1:8023/evalforge/
npm run e2e:demo                                    # its browser tests
npm run screenshots                                 # the pictures above
```

It is published by hand, with the *demo* workflow on GitHub.

After a change of the API, record it again: load both demos into a new stack as above, then run
`python demo/record_demo.py --api http://127.0.0.1:8021`. It only reads, with a key that it makes and revokes, and stops
if something looks private. The Gemini sample stays as it was saved. To record that again too, start the stack described
in `demo/real_sample.py` and add `--real-ids reports/real-ids.json`.

Design and plans: [docs/superpowers](docs/superpowers).

## Licence

[MIT](LICENSE). The dashboard's build comes with the licences of the packages and the font in it, in `licenses.md`.

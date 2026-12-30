# Progress

Only tested work is listed as done.

## Phase 1: engine and gate (built 2026-12-27)

Done: projects and keys, dataset import and versions, app adapters, traces with redaction, rule and judge evaluators,
resumable runs, metrics, paired comparison, release gate, reports, HTTP API, command line, demo assistant with 100 cases.

### Demo result

`python demo/run_demo.py` on a new, empty Docker stack. **Simulated:** the answers and the judge come from the offline
mock. The weak version's three faults were built in on purpose: a search in titles only, invented promises and wrong
order numbers. EvalForge is not told about them.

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

The same 51 tests passed on GitHub Actions on 2026-12-28, in the first run after the push, with 447 backend and 137
dashboard tests.

### API response times

60 requests each, one at a time, on a development laptop with 100-case runs. The PRD's target is p95 under 500 ms.

| Request | p50 | p95 |
|---|---|---|
| run list | 25 ms | 35 ms |
| run summary | 41 ms | 109 ms |
| case list, 100 cases | 31 ms | 48 ms |
| one case | 17 ms | 24 ms |
| one trace | 14 ms | 16 ms |
| comparison | 84 ms | 173 ms |

Seven other read routes had a p95 of 35 ms or less.

### Independent review

One review of the whole phase by a separate Claude agent that had not built it: nothing critical, four important
findings and eight minor ones. Fixed, each with a test that failed first:

- A run that ended while its page was open could keep older totals on screen.
- 1.0 and 1 counted as different settings, so saving a configuration in the browser could make a false new version
  and block a gate. Migration 0009 updates the stored hashes.
- The gate could show the same rounded number as actual and limit, and still say Failed.
- Tokens an app did not report, and judge costs that are not known, were shown as 0.
- Four of the minor ones: the development address, the empty Runs page, long tags on a phone, and the notice about
  runs that cannot be compared.

### Not tested yet

- Real Gemini calls. The code is tested against a stand-in; the free-tier sample belongs to Phase 3.
- Large datasets, many simultaneous users, and response times under load.
- A screen reader used by a person, and browsers other than Chromium.

### Known limits of the dashboard

- Whole numbers above 9,007,199,254,740,991 in case metadata lose digits when a file is imported in the dashboard. The
  command line keeps them. The dashboard's own forms refuse such numbers.
- While a run of more than 100 cases is going, "Show more" falls back to the first 100 at each refresh.
- Keys made before the dashboard existed have no name and no ending in the list.
- A policy with a cost limit under 0.000001 dollars cannot be edited into a new version in the dashboard.
- The case list of a dataset, filtered by tag, says how many cases are shown but not how many match.
- A file just under 10 MB can pass the check and still be refused at the import step.
- Previous and next on a case page load the case list 100 at a time, which is slow in runs with thousands of cases.
- The run pickers list the newest 200 runs.

## Phase 3: deeper checks (in progress, built 2026-12-28)

Done: causes of failures, search and citation checks, agent checks, your own evaluators, blind reviews, overrides,
agreement between judges and reviewers, and turning a failure into a test case.

**Real Gemini sample:** run on 2026-12-29 with 10 questions and two versions. See [the results](results/README.md).

**Calibration, first round (2026-12-29): not usable as proof for or against the judge.** One person rated 47 answers of
the demo app without seeing the verdicts of `gemini-3.5-flash-lite`. The answers were written by the demo app's own
rules, not by Gemini.

| Question | Compared | Agreed (95% interval) | Cohen's kappa (95% interval) | Both yes | Both no | Only judge yes | Only person yes | Cannot tell |
|---|---|---|---|---|---|---|---|---|
| Is it correct? | 41 of 47 | 29, 70.7% (56.1% to 85.4%) | 0.42 (0.18 to 0.67) | 10 | 19 | 11 | 1 | 6 |
| Is every claim supported? | 27 of 47 | 8, 29.6% (14.8% to 48.1%) | not available: every rating was "no" | 0 | 8 | 19 | 0 | 20 |

- Where they differ, it is nearly always the judge that says yes and the person who says no.
- No answer was rated as supported. Yet in 35 of the 47 answers every sentence stands word for word in the documents or
  tool results shown beside it. So the low agreement on this question cannot be blamed on the judge.
- In 11 answers rated as not correct, the expected answer is there word for word, mostly with an extra sentence. The
  judge's rubric allows extra correct detail; the rating page did not tell the reviewer so.
- The whole round took 13 minutes. A second, slower round is needed before anyone relies on these judges.
- The simulated judge was not compared with these ratings.
- The ratings themselves are not in the repository, so these numbers cannot be recalculated from it.

**Calibration, second round (2026-12-30): not usable either.** The same person rated the same 47 answers in a new order,
and was compared with the verdicts Gemini gave in the first round, so no new calls were made. By then the rating page
showed, beside each choice, the judge's rules in short.

| Question | Compared | Agreed (95% interval) | Cohen's kappa (95% interval) | Both yes | Both no | Only judge yes | Only person yes | Cannot tell |
|---|---|---|---|---|---|---|---|---|
| Is it correct? | 47 of 47 | 29, 61.7% (46.8% to 74.5%) | 0.23 (-0.05 to 0.49) | 12 | 17 | 11 | 7 | 0 |
| Is every claim supported? | 36 of 47 | 13, 36.1% (22.2% to 52.8%) | 0.02 (-0.14 to 0.15) | 3 | 10 | 22 | 1 | 11 |

- Both kappa intervals include 0, so this agreement cannot be told apart from chance.
- The ratings often do not follow the rules on the page. 23 answers hold the expected answer word for word, and 11 of
  them were rated as not correct. Of the 24 that do not, 7 were rated as correct, among them "Sorry, I could not find an
  answer to that in our help pages."
- In 35 answers every sentence stands in the sources shown. 3 of those were rated as supported, 24 as not, 8 as unclear.
- The two rounds differ from each other: of the 41 answers with a yes or no on correctness in both, 13 changed.
- The round took 6 minutes, about 8 seconds an answer.
- Gemini called exactly those 23 answers correct that hold the expected answer word for word. That is a check by text,
  not by a person, and on easy cases. It does not show that the judge can be trusted on answers in other words.
- **So the judge is still not calibrated.** Clearer rules alone did not fix the ratings. The next attempt should use new
  answers and at least two people who first practise on a few examples. Until then, do not let a Gemini judge decide a
  release alone.

The browser tests use made-up ratings in a throwaway database, and they say nothing about any judge.

### Demo results

From a new, empty Docker stack. **Simulated:** the answers and the judges. The weak
version's faults were built in on purpose, and EvalForge is not told about them.

| Why cases failed | good | weak | fixed |
|---|---|---|---|
| Failed cases | 1 of 100 | 61 of 100 | 1 of 100 |
| Right document not found | 0 | 46 | 0 |
| Claim without support | 0 | 35 | 0 |
| Wrong tool use | 0 | 5 | 0 |
| Wrong result, with no earlier cause | 1 | 1 | 1 |
| How high the first right document ranks (mean reciprocal rank, 73 cases) | 0.979 | 0.326 | 0.979 |

One case can have several causes.

| Agent demo, cases passed | good | weak |
|---|---|---|
| Task done | 15 of 15 | 13 of 15 |
| Allowed path | 15 of 15 | 11 of 15 |
| Valid arguments | 15 of 15 | 14 of 15 |
| Step limits | 15 of 15 | 13 of 15 |
| Recovery from failed calls | 3 of 3 | 1 of 3 |

### Tests

627 backend, 191 dashboard and 79 browser tests passed on a development laptop after the fixes of the review below. The
version before those fixes passed all its tests on GitHub Actions on 2026-12-29.
The new browser tests cover:

- **From a failure to a test:** see that the weak version fails mostly because the right document was not found, open
  such a case, propose it, approve it into a draft, and follow it back to its trace.
- **Agent:** find the step where the weak agent went wrong.
- **Review:** two people rate two answers with the keyboard. What the browser receives names no run or version, the
  judges stay hidden until the review is finished, and then the page says there are too few ratings for a kappa.
- **Override:** a critical case is overridden to failed, and the gate decision stays the same.
- **Accessibility:** 27 pages and seven dialogs, in light and dark, with no axe violations and no sideways scroll at 375
  or 320 px.

They also found a fault: a new case ID that looked like a card number was silently changed when it was saved. It is now
refused with a message.

### API response times

Measured as in Phase 2, on a laptop, with 100-case runs and a review of 100 answers rated by two people. 21 read routes;
the slowest p95 was 214 ms (limit 500 ms). In earlier runs it was up to 396 ms.

| Request | p50 | p95 |
|---|---|---|
| run summary | 77 ms | 214 ms |
| comparison | 82 ms | 157 ms |
| agreement of judges and reviewers | 32 ms | 42 ms |
| answers of a review | 16 ms | 24 ms |
| proposed cases | 9 ms | 12 ms |

### Independent review of the deeper checks

One review by a separate Claude agent that had not built them: nothing critical, four important findings and seven minor
ones. All are fixed. The faults in the code each got a test that failed first:

- A final decision still counted after the reviewers had come to agree, and could not be corrected. It now counts only
  while they disagree, and can be changed until the review is finished.
- A review of only failed or unclear answers could replace the full one in a report. A review now stores how its answers
  were picked, and reports use only finished reviews of all answers.
- A rating could be changed after seeing what the judge said. The judges now stay hidden until somebody finishes the
  review, which closes its ratings for good.
- Your own evaluator could stop the whole run by returning a value that cannot be stored. That is now an evaluation
  error for that case.
- Minor: a password or key in a proposed case is refused, not silently removed; recall at exactly its pass mark passes;
  the recovery check says when tool calls were not reported; your own evaluators get copies; reviewers and the judge
  use the same documents when the app found none; a report no longer says that people rated answers when nobody did;
  and the README calls your own evaluator a class.

### Known limits of the deeper checks

- Reviewer names are typed, not proven. Anyone with a write key can rate under any name.
- An answer is compared with a judge only if every reviewer has rated it. Finishing a review is final: to rate more,
  make a new one.
- The rating page hides scores, but a reviewer who opens the run itself can still see them.
- Reviews made before migration 0012 did not store how their answers were picked, so reports do not use them.
- Kappa is shown from 20 rated answers on. That is a minimum, not a promise that the number is exact.
- A cause is worked out from the checks that ran. Without a search check, the page says that a failed search cannot be
  ruled out.

## Phase 4: showing it (published 2026-12-29)

Done: a view-only demo made of plain files, its first page, pictures, the [architecture](ARCHITECTURE.md), the
[API step by step](API.md), a [five-minute demo script](DEMO.md) and a licence.

- **Where its data comes from:** `demo/record_demo.py` saved the replies of a new stack after both demo scripts, and of
  the small Gemini sample. The recording stops if it finds the pattern of a key, email address, phone or
  card number, a user's folder, or the name of a person who rated. Patterns are a safety net, not a guarantee.
- **It stays true:** tests compare every saved reply with the API's current format, 19 filtered lists with the real
  API's replies, and the numbers in the README and the demo script with the saved data.
- **Left out on purpose:** the ratings of the first calibration, and the reports of the Gemini runs, which quote it
  without its explanation.
- **Tests:** 692 backend, 227 dashboard, 79 browser and 32 demo tests passed on a development laptop. The demo tests also
  check that it asks no other host for anything, offers nothing to change, and has no axe violations.
- **Online:** https://shailpatel36.github.io/evalforge/. All 32 demo tests also passed against this address.
- **Not tested:** a real phone, and browsers other than Chromium.

### Independent review of the demo and the documents

One review by a separate Claude agent that had not built them: nothing critical, five important findings and 13 minor
ones. The important ones are fixed, those in the code each with a test that failed first:

- The demo script said that the bad search causes the invented promises. They are two separate faults.
- The documents called the weak version's faults real behaviour. They now say that the faults were built in on purpose.
- Two notes on the Gemini sample were wrong, and one was missing: the judge treated the same omission in two ways.
- Recording the demo again would have dropped the Gemini sample. It is now kept.
- The recording did not stop for the author of an override, a field named like a secret, or a phone or card number, and
  its message could repeat a private field name.

One minor one is open: no test notices when the API changes inside free-form parts, such as a configuration's settings or a report's text.

## Next

- Rest of [Phase 3](superpowers/plans/2026-12-28-phase-3-deeper-checks.md): a usable calibration, with new answers and at
  least two people

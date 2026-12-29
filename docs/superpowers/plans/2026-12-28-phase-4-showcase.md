# Phase 4: Showcase Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Someone with a link and five minutes understands what EvalForge does, clicks through a real blocked release, and can check every number.

**Architecture:** The public demo is the same dashboard, built as plain files with saved API replies in place of a server. A recorder reads the replies from a local stack once; a small module answers the pages from them. There is no server, database, key or login on the internet, so there is nothing to attack, pay for or keep awake.

**Tech Stack:** As in Phase 2. No new packages. GitHub Pages for hosting, published by GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-27-evalforge-design.md` (phase 4), and sections 9 and 11 of the PRD it names.

**Depends on:** Phase 3, Tasks 1 to 10. Gemini and calibration results are included if they exist; if not, the demo and README say "not done".

## Decisions for Shail to check

| Decision | Why | Other choice |
|---|---|---|
| Saved files, not a live server | Free, always fast, no secrets online | A free server that sleeps and needs a database |
| GitHub Pages, **which means making the repository public** | On GitHub's free plan, Pages works only for public repositories. The PRD calls this an open-source project, and interviewers will want the code | Keep the code private and upload the demo to Cloudflare Pages, which needs an account there |
| MIT licence | Common and short; without a licence nobody may reuse the code | Apache 2.0 |
| Reviewer names in the demo become "Reviewer 1" | Your ratings are shown, your name need not be | Show your name |
| The plans and design stay in the repository | They show how the work was done, including that Claude built it | Remove them before publishing |

## What only Shail can do

1. Decide the table above.
2. Say yes, in chat, before the repository becomes public and before the demo goes online. Each is its own question. **Making it public shows the whole history, and copies may remain even if it is made private again.**
3. Practise and record the 5-minute demo, if a video is wanted.

## Global Constraints

- Everything in the Global Constraints of Phases 1 to 3 still holds.
- Nothing becomes public before Task 7, and only with Shail's yes.
- Every page of the demo says that it is a saved copy and that nothing can be changed. "Simulated" labels stay.
- Every number in the README, screenshots and script comes from the recorded data or `docs/PROGRESS.md`. If they differ, the build fails or the text is corrected.
- No claim that EvalForge is ready for production.
- The demo asks no other host for anything: no analytics, fonts or trackers.
- The normal build must not contain the saved data or the demo code.

## Review Focus

1. Someone opens a deep link, or reloads a case page: the page opens, although no such file exists. Task 3.
2. A filter combination nobody recorded: the result is worked out from the full list and is right. Task 2.
3. A saved reply holds a key, a session or a real name: recording stops. Task 1.
4. The site lives under `/evalforge/`, not at the root: links, files and reloads work. Task 3.
5. The API changes later and the saved data no longer fits: CI fails, not the visitor's page. Task 2.

## File Structure

```
demo/record_demo.py                 reads a local stack, writes the saved replies
frontend/demo-data/*.json           saved replies, committed
frontend/src/api/recorded.ts        answers requests from the saved replies
frontend/src/pages/tour.tsx         first page of the public demo
frontend/scripts/screenshots.ts     takes the README pictures
docs/{ARCHITECTURE,API,DEMO}.md     docs/images/*
LICENSE
.github/workflows/demo.yml          builds and publishes, started by hand
```

---

### Task 1: Record the demo data

**Files:** Create `demo/record_demo.py`, `frontend/demo-data/`. Test `backend/tests/unit/test_record_demo.py`.

**Interfaces:**
- `python demo/record_demo.py --ids reports/demo-ids.json --out frontend/demo-data [--real PROJECT_ID]`. GET requests only, with a read-only key it creates and then revokes. `--real` adds a second project with the Gemini sample and the review set.
- Files: `replies.json` (`{"GET /runs": {...}}`, full lists without cursors), `cases/<run>.json` and `traces/<run>.json` (loaded when needed), `exports/<run>.{md,json,csv}`, `meta.json` (commit, date, model names, API version).
- `/session` is saved as a project session with the scope `read`, so the pages show no write buttons.
- `check_safe(value) -> list[str]` uses `has_secret` and looks for email addresses, the admin key, user folder paths and reviewer names. Any finding stops the recording and names the place.

- [ ] **Step 1: Write the failing tests**

```python
def test_recording_only_reads(fake_api): ...                       # besides making and revoking its own key
def test_lists_are_saved_whole(fake_api): ...                       # 3 pages become one list
@pytest.mark.parametrize("bad", ["ef_" + "a" * 32, "me@example.com", r"C:\Users\someone", "Bearer abc"])
def test_anything_private_stops_the_recording(bad): ...
def test_reviewers_become_numbers(fake_api): ...
def test_key_is_revoked_even_if_recording_fails(fake_api): ...
```

- [ ] **Step 2:** Run them. Expected: fail. **Step 3:** Implement.
- [ ] **Step 4:** Record from a new stack after both demo scripts. Expected: under 15 MB in total and no file over 2 MB. If larger, save each document text once.
- [ ] **Step 5:** Commit `feat: record the demo`.

### Task 2: Answer the pages from saved replies

**Files:** Create `frontend/src/api/recorded.ts`. Modify `frontend/src/api/client.ts`. Test `recorded.test.ts`.

**Interfaces:**
- `client.ts` gets one seam: `const send = import.meta.env.MODE === 'demo' ? recordedFetch : fetch`, loaded with a dynamic import so the normal build leaves it out.
- `recordedFetch(url, init): Promise<Response>` returns real `Response` objects, so `client.ts` and the pages stay as they are. Anything but GET: 403, "This is a saved demo. Nothing can be changed."
- It works out filters itself: run cases by `tag`, `status`, `evaluator` with `result`, and `cause`; runs by `status` and dataset version; traces by `status` and `since`; dataset cases by `tag`; policies and configurations by `name`. It sets `matched`, `total` and `next_cursor: null`.
- A comparison that was not recorded: 404, "This pair of runs is not in the saved demo".

- [ ] **Step 1: Write the failing tests**: for 12 filter combinations, the answer equals the reply of the real API saved by the recorder in `demo-data/checks.json`; a POST is refused with the sentence above; an unknown address is a 404 in the API's own error format; every saved reply still has the fields that `schema.d.ts` requires (checked against `openapi.json`).
- [ ] **Step 2:** Run them. Expected: fail. **Step 3:** Implement.
- [ ] **Step 4:** Frontend suite, then `npm run build` and search the output for `demo-data` and `recordedFetch`. Expected: all pass, nothing found.
- [ ] **Step 5:** Commit `feat: dashboard on saved replies`.

### Task 3: The demo build and its first page

**Files:** Create `pages/tour.tsx`. Modify `vite.config.ts`, `main.tsx` (`basename` from `import.meta.env.BASE_URL`), `router.tsx`, `AppShell.tsx`, `styles.css`, `package.json` (`build:demo`). Test `tour.test.tsx`, `frontend/e2e/demo.spec.ts`, `frontend/playwright.demo.config.ts`.

**Interfaces:**
- `EVALFORGE_DEMO_BASE=/evalforge/ npm run build:demo` writes `dist-demo/` with a copy of `index.html` as `404.html`, which GitHub Pages serves for addresses without a file. The security policy moves into a `<meta>` tag, because Pages cannot send that header.
- In the demo there is no sign-in, "Sign out", Settings or project list. A line on every page: "Saved demo from <date>. Nothing can be changed."

```
EvalForge tests AI apps before release and blocks the bad ones.

A shop's support assistant got a new version. It looks fine. Is it?
  1  See what got worse            99% correct before, 48% after
  2  See why                       the right article was not found in 46 of 73 cases
  3  See the release blocked       and the repaired version pass
The answers and the judge here are simulated. Search, scoring, statistics and the gate are real code.
Real Gemini sample: <result, or "not done yet">          Code on GitHub
```

- [ ] **Step 1: Write the failing tests**: the numbers on the first page are read from the saved data, not typed in; browser tests against `dist-demo` served by a plain file server under `/evalforge/`: the three steps, a reload on a case page, a deep link, filters, export, no request to another host, no write button on any page, axe in light and dark, no sideways scroll at 375 and 320 px.
- [ ] **Step 2:** Run them. Expected: fail. **Step 3:** Implement.
- [ ] **Step 4:** Demo browser tests and the normal browser tests. Expected: all pass.
- [ ] **Step 5:** Commit `feat: public demo build`.
- [ ] **Step 6: Stop.** Shail clicks through the demo on this computer and says what to change.

### Task 4: Pictures and documents

**Files:** Create `frontend/scripts/screenshots.ts`, `docs/images/`, `docs/{ARCHITECTURE,API,DEMO}.md`. Modify `README.md`, `docs/PROGRESS.md`.

- [ ] **Step 1:** `npm run screenshots` takes five pictures from the demo build at 1280 px: the comparison, why cases failed, one failed case, the blocked gate, the agreement page. Dark versions for the README's `<picture>` tags. Each has alt text that says what it shows.
- [ ] **Step 2:** `ARCHITECTURE.md`: a Mermaid diagram, which GitHub draws itself, of dashboard, API, database, queue, workers, app adapters and judge; the path of one case through a run; and six decisions with what each costs, such as own evaluators instead of a library, a small queue of our own, and a gate that fails when data is missing.
- [ ] **Step 3:** `API.md`: create a project and key, import, run, compare, gate and export, as `curl` commands. Run each one on a new stack before writing it down.
- [ ] **Step 4:** `README.md`, in this order: one sentence, the demo link, one picture, what it found, how to run it, how to test your own app, how it scores, limits and safety trade-offs. The link is added in Task 7.
- [ ] **Step 5:** `DEMO.md`, the 5-minute script, with what to click and say for each part, likely questions, and honest answers:

| Minute | Shows |
|---|---|
| 0:00 | The problem: a new version that looks fine |
| 0:40 | Comparison with interval and verdict |
| 1:40 | One failed case: wrong article, invented promise, trace |
| 2:50 | Gate blocks it in CI; repaired version passes |
| 3:50 | Can the judge be trusted? Agreement with a person |
| 4:30 | What is simulated, what is missing, what comes next |

- [ ] **Step 6:** A test compares the numbers in the README's results table with `demo-data`. Check that every link in the documents works.
- [ ] **Step 7:** Commit `docs: README, architecture, API examples and demo script`.

### Task 5: Fit to be public

**Files:** Create `LICENSE`. Modify what the checks find.

- [ ] **Step 1:** Search all commits, not only the newest files, for keys, tokens, passwords, email addresses, phone numbers and folder paths. Known already: commits use GitHub's no-reply address; the design document names a Windows user folder; the plans use the name Shail.
- [ ] **Step 2:** Give Shail the list, with the choice for each: leave it or remove it. Removing something from old commits rewrites the history on GitHub, so it needs its own yes.
- [ ] **Step 3:** Check the licences of all packages and the font against the chosen licence. Add the licence file and the notices they require.
- [ ] **Step 4:** Follow the README from an empty folder with a fresh clone, exactly as written. Expected: it works without extra steps.
- [ ] **Step 5:** Commit `chore: licence and public-release checks`.

### Task 6: Review

- [ ] One independent review of the whole phase, one round of fixes, full check, before anything goes public. The reviewer also reads the README as an interviewer would and lists every claim that the repository does not prove.

### Task 7: Go live

**Files:** Create `.github/workflows/demo.yml`. Modify `README.md`.

**Interfaces:** The workflow starts by hand only. It builds the demo, runs its browser tests, and publishes with GitHub's own Pages actions. Rights: `contents: read`, `pages: write`, `id-token: write`, for this workflow alone.

- [ ] **Step 1: Stop.** Ask Shail to approve the push.
- [ ] **Step 2:** After CI is green, **stop** and ask Shail to approve making the repository public, naming what will be visible.
- [ ] **Step 3:** After that yes, change the visibility and turn on Pages with GitHub Actions as its source. **Stop** and ask before publishing the demo.
- [ ] **Step 4:** Publish. Run the demo browser tests against the public address, and open it once on a phone-sized screen without being signed in anywhere.
- [ ] **Step 5:** Add the link to the README and the repository's description. Update `docs/PROGRESS.md`.

**To undo:** turn Pages off and make the repository private again. Copies made in the meantime cannot be called back.

## Not in this phase

A live server, accounts, visitor statistics, a video made by Claude, and any post or message about the project.

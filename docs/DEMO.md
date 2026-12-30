# Showing EvalForge in five minutes

For a screen share or a recording. All numbers come from the saved demo, and a test compares them with it.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/tour-dark.png">
  <img src="images/tour-light.png" width="1280" alt="First page of the saved demo, with the story in three steps: the answers got worse, the cause is in the search, the release is blocked.">
</picture>

**Before you start**

- Open the saved demo: https://shailpatel36.github.io/evalforge/. Without the internet, on your own computer with Node 22: `cd frontend && npm ci && npm run build:demo && npm run demo`, then
  http://127.0.0.1:8023/evalforge/.
- Make the window about 1280 pixels wide and close other tabs.
- Say early that the answers and the judge are simulated. It is on the first page; do not let anyone find out later.

| Time | Open | Do | Say |
|---|---|---|---|
| 0:00 | First page | Stay here | "A shop's support assistant got a new version. Nobody has time to read a hundred answers before each release. EvalForge asks both versions the same 100 questions. The answers and the judge here are simulated, so it runs without a key. The search, the scoring, the statistics and the gate are real." |
| 0:40 | **See what got worse** | Point at the row *Correctness* | "Correct answers fell from 99 of 100 to 48 of 100. That is -51 points, and the 95% interval goes from -60 to -41, so it is not chance. The same questions are compared one by one. If the interval included zero, it would say inconclusive." |
| 1:40 | **Start of the demo**, then **See the failed cases** | Open case **S007** | "The right article was not found in 46 of 73 questions that need one. Here somebody asks what express delivery costs. The app found the wrong article, and then promised free express delivery for life. These are two separate faults: the search missed the article, and this version also invents promises. EvalForge names both." |
| 2:30 | Same page | Open the trace | "Every step the app took, with what it searched for and what it found." |
| 2:50 | **Start of the demo**, then **See it blocked** | Point at the failed checks | "The release policy sets the limits. 5 of 14 checks fail, and 9 critical cases did not pass. In CI this is exit code 1, and the release stops." |
| 3:30 | **Start of the demo**, then **See the repaired version pass** | Point at the result | "The repaired version passes the same policy: 99 of 100 correct." |
| 3:50 | First page, *A small sample with the real Gemini* | Read the numbers | "I also ran it with the real Gemini on 10 questions. And I rated 47 answers myself, to check Gemini as a judge. In the first round we agreed on 29 of the 41 that could be compared. I made the rating page clearer and rated again: 29 of 47. My ratings were not steady enough to test it, so the project says the judge is unproven." |
| 4:30 | First page | Stop clicking | "What is missing: user accounts, tests under heavy load, and a second round of ratings. The next step is a clearer rating page, then that round." |

## Questions you may get

**Is it used in production?** No. It is a portfolio project, tested on one computer and in GitHub Actions.

**If the judge is simulated, what does the demo prove?** That the tool finds faults in what an app does, names the
cause and stops the release. I built three faults into the weak version on purpose: it searches titles only, adds an
invented promise to about one answer in five, and sometimes looks up the wrong order. EvalForge is not told about them.
It proves nothing about how good a model is.

**Why did the ratings and the judge disagree?** In the first round the rating page did not give the judge's rules. The
second round did, and agreement was no better: 29 of 47 on correctness, 13 of 36 on "is every claim supported?". 13 of
the 41 correctness ratings that can be compared changed between the rounds, so the ratings themselves are not steady
enough to test a judge. A proper check needs new answers and at least two people who practise first. The numbers are in
[PROGRESS.md](PROGRESS.md).

**Why not use an existing evaluation library?** For control: each check is short, versioned and stored with the run. A
library would have brought more measures sooner. See [ARCHITECTURE.md](ARCHITECTURE.md).

**What happens when the judge is down?** Those cases are evaluation errors, not wrong answers. The gate then blocks,
because it cannot tell that the version is good.

**How would it test my app?** Your app needs one address that takes a question and returns an answer. See
[Test your own app](../README.md#test-your-own-app).

**What was the hardest part?** Answer this one yourself, with something you decided or changed.

**Was AI used to build it?** Yes. Claude wrote the code from an agreed plan, with tests first and separate reviews. Be
ready to explain any part of it: start with [ARCHITECTURE.md](ARCHITECTURE.md).

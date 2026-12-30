# Real Gemini sample, 2026-12-29

Two versions of the demo app wrote answers to the same 10 made-up questions with `gemini-3.1-flash-lite`, and
`gemini-3.5-flash-lite` judged them, on the free tier. The good version searches whole articles and is told to use only
what it found. The weak version searches titles only and is told to be reassuring. Each version ran once.

**10 questions are few.** These numbers show how the parts work together. They do not measure Gemini. This
judge was compared with one person once, on other answers, and that was not good enough to rely on: see
[the calibration](../PROGRESS.md).

| Check | Good | Weak | Change (95% interval) | Verdict |
|---|---|---|---|---|
| Correct, by the judge | 9 of 10 | 7 of 10 | -20 points (-60 to +20) | inconclusive |
| Supported, by the judge | 10 of 10 | 5 of 10 | -50 points (-80 to -20) | regressed |
| Required words | 10 of 10 | 3 of 10 | -70 points (-100 to -40) | regressed |
| Right document found | 7 of 7 | 2 of 7 | -71 points (-100 to -42.5) | inconclusive |
| Named sources were found | 7 of 7 | 5 of 5 | 0 points | inconclusive |
| Right tool and arguments | 3 of 3 | 3 of 3 | 0 points | inconclusive |

No app call failed. What to know when reading this:

- "Right document found" stays inconclusive because it applies to only 7 questions.
- The source check gave an evaluation error on the 3 questions answered with a tool, in both versions: Gemini put the
  tool's name or the order number in square brackets, and those answers involve no search. It is counted as an error,
  not as a pass.
- The word check is strict. Four weak answers failed it while the judge called them correct, for example "do not store" for
  "never store".
- **The judge was not consistent.** Asked about codes for furniture, both versions left out that codes do not work for gift
  cards either. The judge marked the good answer as wrong and the weak one as correct. Judged alike,
  the difference in correct answers would be 30 points instead of 20.

Full reports: [good](gemini-sample-good.md), [weak](gemini-sample-weak.md). How to run it: `demo/real_sample.py`.

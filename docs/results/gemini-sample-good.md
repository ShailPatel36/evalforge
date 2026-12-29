# EvalForge report

## Results

10 of 10 cases answered, 0 app failures, 0 skipped. The dataset has 10 cases.

| Evaluator | Pass rate | Passed | Coverage | Evaluation errors | Not applicable |
|---|---|---|---|---|---|
| citation_validity | 100.0% | 7 of 7 | 70.0% | 3 | 0 |
| forbidden_tools | 100.0% | 9 of 9 | 100.0% | 0 | 1 |
| judge_correctness | 90.0% | 9 of 10 | 100.0% | 0 | 0 |
| judge_groundedness | 100.0% | 10 of 10 | 100.0% | 0 | 0 |
| required_terms | 100.0% | 10 of 10 | 100.0% | 0 | 0 |
| retrieval_rank | 100.0% | 7 of 7 | 100.0% | 0 | 3 |
| retrieval_recall | 100.0% | 7 of 7 | 100.0% | 0 | 3 |
| tool_arguments | 100.0% | 3 of 3 | 100.0% | 0 | 7 |

| Measure | Value |
|---|---|
| Latency p50 | 539.812 ms |
| Latency p95 | 684.087 ms |
| Tokens in / out | 1826 / 223 |
| Estimated app cost per case | 0.000079100 USD |
| Estimated judge cost, total | 0.00551790 USD |

## Why cases failed

A case can have several causes.

| Cause | Cases |
|---|---|
| Wrong result, with no earlier cause | 1 of 1 |

## Judges checked by people

No finished review of all answers covers these judges.

| Judge | Agreed with people | Cohen's kappa (95% interval) | Review |
|---|---|---|---|
| judge_correctness | not done | not done |  |
| judge_groundedness | not done | not done |  |

## What was tested

| Item | Value |
|---|---|
| dataset | {"name": "real_sample", "version": 1, "split": "holdout", "content_hash": "743871ae06c27fa8ba6d8c8f8b08abd4edbef82be742856261f5424dbb072b84"} |
| config | {"name": "support-assistant-gemini", "version": 1, "content_hash": "a29bce6ef806dd96285a83efa769e02b2777d241dc246d2edfb12e9cc5abdf72", "model": "gemini-3.1-flash-lite", "prompt_version": "v1"} |
| evaluators | {"judge_correctness": "3b9fa487db2d57b0d3f7145d9a169a199fb224453f38acae05a5130cf1d343da", "judge_groundedness": "aafd55b019976ea69a6860601c773aadfdccffbd87f869eb245021b92f474c28", "retrieval_recall": "429adbf964ab9e9220ce6ac88bb3e878b34d5a9eb87bd7d0e6892d16a043cdf4", "retrieval_rank": "bff1d32809f5485bbe6a1202eb16ede77babf04fe960992454be05ea428c6b58", "citation_validity": "e02b48983d2eeabdf60b856a8274e8c973796a6c3a7fd4cf4fb8ee74148e48cc", "required_terms": "92273dc80bd506cd6f5350aab90fd040557891a3c5add3c599edccd1f113fa31", "tool_arguments": "7ef40ba2013aa2cb29774fc232f69d2c4f0d7ba449457c9295c938ea577f77a8", "forbidden_tools": "373870dc07b4aa75cbdcf4f15ce7b3e61f84dce5e0f478342b1cd47234487f3a"} |
| pricing_version | "2026-12-27" |
| stop_reason | null |

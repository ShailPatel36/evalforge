"""Compares two runs case by case, so a harder or easier set of cases cannot fake a difference."""

import uuid
from typing import Literal

import numpy as np
from pydantic import BaseModel

from evalforge.analysis.metrics import CaseView, RunView, is_simulated, percentile
from evalforge.errors import InvalidInput

Verdict = Literal["improved", "regressed", "inconclusive", "unavailable"]
MIN_PAIRS = 10  # with fewer, an interval can look certain by luck
_SCORED = ("pass", "fail")
_BLOCK = 250_000  # values drawn at a time


class Excluded(BaseModel):
    case_id: str
    reason: str


class MetricDelta(BaseModel):
    name: str
    pairs: int
    baseline: float | None
    candidate: float | None
    delta: float | None
    ci_low: float | None
    ci_high: float | None
    wins: int
    losses: int
    ties: int
    verdict: Verdict
    note: str = ""


class Regression(BaseModel):
    case_id: str
    evaluator: str  # "app" when the app itself failed
    critical: bool
    drop: float
    rationale: str
    baseline_run_case_id: uuid.UUID
    candidate_run_case_id: uuid.UUID
    baseline_trace_id: uuid.UUID | None
    candidate_trace_id: uuid.UUID | None


class Comparison(BaseModel):
    baseline_run_id: uuid.UUID
    candidate_run_id: uuid.UUID
    baseline_status: str
    paired_cases: int
    excluded: list[Excluded]
    metrics: list[MetricDelta]
    regressions: list[Regression]
    p95_ratio: float | None
    latency_pairs: int
    simulated: bool  # true if either run is


def _unavailable(name: str, note: str) -> MetricDelta:
    return MetricDelta(
        name=name,
        pairs=0,
        baseline=None,
        candidate=None,
        delta=None,
        ci_low=None,
        ci_high=None,
        wins=0,
        losses=0,
        ties=0,
        verdict="unavailable",
        note=note,
    )


def resampled_means(diff: np.ndarray, resamples: int, seed: int) -> np.ndarray:
    """The mean of each bootstrap round. Rounds are drawn in blocks, which is fast and keeps memory small."""
    n = len(diff)
    rng = np.random.default_rng(seed)
    block = max(1, _BLOCK // n)
    sizes = [min(block, resamples - start) for start in range(0, resamples, block)]
    return np.concatenate([diff[rng.integers(0, n, (size, n))].mean(axis=1) for size in sizes])


def _delta(name: str, pairs: list[tuple[CaseView, CaseView]], resamples: int, seed: int) -> MetricDelta:
    both = [
        (b.results[name].status == "pass", c.results[name].status == "pass")
        for b, c in pairs
        if name in b.results
        and name in c.results
        and b.results[name].status in _SCORED
        and c.results[name].status in _SCORED
    ]
    if not both:
        return _unavailable(name, "No case was scored in both runs")
    base, cand = np.array(both, dtype=float).T
    diff = cand - base
    low, high = (float(x) for x in np.percentile(resampled_means(diff, resamples, seed), [2.5, 97.5]))
    verdict: Verdict = "improved" if low > 0 else "regressed" if high < 0 else "inconclusive"
    note = "" if verdict != "inconclusive" else "The 95% interval includes zero"
    if len(diff) < MIN_PAIRS:
        verdict, note = "inconclusive", f"Only {len(diff)} paired cases; at least {MIN_PAIRS} are needed"
    return MetricDelta(
        name=name,
        pairs=len(diff),
        baseline=float(base.mean()),
        candidate=float(cand.mean()),
        delta=float(diff.mean()),
        ci_low=low,
        ci_high=high,
        wins=int((diff > 0).sum()),
        losses=int((diff < 0).sum()),
        ties=int((diff == 0).sum()),
        verdict=verdict,
        note=note,
    )


def _regression(base: CaseView, cand: CaseView, evaluator: str, drop: float, why: str) -> Regression:
    return Regression(
        case_id=cand.case_id,
        evaluator=evaluator,
        critical="critical" in cand.tags,
        drop=drop,
        rationale=why,
        baseline_run_case_id=base.run_case_id,
        candidate_run_case_id=cand.run_case_id,
        baseline_trace_id=base.trace_id,
        candidate_trace_id=cand.trace_id,
    )


def compare(baseline: RunView, candidate: RunView, resamples: int = 2000, seed: int = 0) -> Comparison:
    if baseline.dataset_version_id != candidate.dataset_version_id:
        raise InvalidInput("These runs used different dataset versions, so their cases cannot be paired")
    base = {c.case_id: c for c in baseline.cases}
    cand = {c.case_id: c for c in candidate.cases}
    pairs: list[tuple[CaseView, CaseView]] = []
    excluded: list[Excluded] = []
    regressions: list[Regression] = []
    for case_id in sorted(base.keys() | cand.keys()):
        b, c = base.get(case_id), cand.get(case_id)
        if b is None or c is None:
            side = "candidate" if b is None else "baseline"
            excluded.append(Excluded(case_id=case_id, reason=f"only in {side}"))
        elif b.status != "succeeded":
            excluded.append(Excluded(case_id=case_id, reason=f"{b.status} in baseline"))
        elif c.status != "succeeded":
            excluded.append(Excluded(case_id=case_id, reason=f"{c.status} in candidate"))
            if c.status == "app_failed":
                regressions.append(
                    _regression(b, c, "app", 1.0, f"The app failed: {c.error_kind or 'unknown'}")
                )
        else:
            pairs.append((b, c))

    metrics: list[MetricDelta] = []
    for name in sorted(baseline.evaluator_versions.keys() | candidate.evaluator_versions.keys()):
        old, new = baseline.evaluator_versions.get(name), candidate.evaluator_versions.get(name)
        if old != new:
            metrics.append(_unavailable(name, "The runs used different versions of this evaluator"))
            continue
        metrics.append(_delta(name, pairs, resamples, seed))
        for b, c in pairs:
            was, now = b.results.get(name), c.results.get(name)
            if was and now and was.status == "pass" and now.status == "fail":
                drop = (was.score or 0.0) - (now.score or 0.0)
                regressions.append(_regression(b, c, name, drop, now.rationale))

    timed = [
        (b.latency_ms, c.latency_ms)
        for b, c in pairs
        if b.latency_ms is not None and c.latency_ms is not None
    ]
    base_p95 = percentile([b for b, _ in timed], 95)
    cand_p95 = percentile([c for _, c in timed], 95)
    return Comparison(
        baseline_run_id=baseline.run_id,
        candidate_run_id=candidate.run_id,
        baseline_status=baseline.status,
        paired_cases=len(pairs),
        excluded=excluded,
        metrics=metrics,
        regressions=sorted(regressions, key=lambda r: (not r.critical, -r.drop, r.case_id, r.evaluator)),
        p95_ratio=cand_p95 / base_p95 if base_p95 and cand_p95 is not None else None,
        latency_pairs=len(timed),
        simulated=is_simulated(baseline) or is_simulated(candidate),
    )

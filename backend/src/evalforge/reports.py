import csv
import html
import io
import json
import re
from collections.abc import Mapping
from typing import Any, Literal

from evalforge.analysis.compare import Comparison
from evalforge.analysis.diagnosis import LABELS
from evalforge.analysis.metrics import RunSummary, RunView
from evalforge.gates.policy import GateDecision
from evalforge.reviews.judges import JudgeCheck

ReportFormat = Literal["json", "csv", "markdown"]
Checks = Mapping[str, JudgeCheck | None]  # by judge. None: people have not checked it


def render_report(
    view: RunView,
    summary: RunSummary,
    comparison: Comparison | None,
    decision: GateDecision | None,
    fmt: ReportFormat,
    calibration: Checks | None = None,
) -> str:
    if fmt == "json":
        return _json(view, summary, comparison, decision, calibration or {})
    if fmt == "csv":
        return _csv(view)
    return _markdown(view, summary, comparison, decision, calibration or {})


def _simulated(summary: RunSummary, comparison: Comparison | None) -> bool:
    return summary.simulated or bool(comparison and comparison.simulated)


def _json(
    view: RunView,
    summary: RunSummary,
    comparison: Comparison | None,
    decision: GateDecision | None,
    calibration: Checks,
) -> str:
    body = {
        "run_id": str(view.run_id),
        "simulated": _simulated(summary, comparison),
        "provenance": view.provenance,
        "summary": summary.model_dump(mode="json"),
        "comparison": comparison.model_dump(mode="json") if comparison else None,
        "gate": decision.model_dump(mode="json") if decision else None,
        "calibration": {k: c.model_dump(mode="json") if c else None for k, c in calibration.items()},
        "cases": [c.model_dump(mode="json") for c in view.cases],
    }
    return json.dumps(body, indent=2, ensure_ascii=False)


def _cell(value: Any) -> Any:
    """A spreadsheet runs text that starts like a formula. A leading quote keeps it text."""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return "" if value is None else value


def _csv(view: RunView) -> str:
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(
        [
            "case_id",
            "tags",
            "app_status",
            "evaluator",
            "result",
            "score",
            "rationale",
            "latency_ms",
            "input_tokens",
            "output_tokens",
            "estimated_app_cost_usd",
            "simulated",
            "trace_id",
        ]
    )
    for c in view.cases:
        for name in sorted(view.evaluator_versions):
            r = c.results.get(name)
            row = [
                c.case_id,
                "|".join(c.tags),
                c.status,
                name,
                r.status if r else "missing",
                r.score if r else None,
                r.rationale if r else None,
                c.latency_ms,
                c.input_tokens,
                c.output_tokens,
                c.app_cost_usd,
                str(c.simulated or bool(r and r.simulated)).lower(),
                str(c.trace_id) if c.trace_id else None,
            ]
            writer.writerow([_cell(v) for v in row])
    return out.getvalue()


def _md(value: Any) -> str:
    # Escaped so that text from an app or a judge cannot add cells, HTML, links or images to a report.
    text = re.sub(r"[\\|\[\]]", r"\\\g<0>", html.escape(str(value), quote=False))
    return " ".join(text.split())


def _table(header: list[str], rows: list[list[Any]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return [*lines, *("| " + " | ".join(_md(v) for v in row) + " |" for row in rows), ""]


def _percent(value: float | None) -> str:
    return "unavailable" if value is None else f"{value:.1%}"


def _number(value: Any, unit: str) -> str:
    return "unavailable" if value is None else f"{value:.6g} {unit}"


def _judge_row(name: str, check: JudgeCheck | None) -> list[Any]:
    if check is None:
        return [name, "not done", "not done", ""]
    r = check.result
    kappa = "unavailable" if r.kappa is None else f"{r.kappa:.2f}"
    if r.kappa_low is not None and r.kappa_high is not None:
        kappa += f" ({r.kappa_low:.2f} to {r.kappa_high:.2f})"
    return [name, f"{r.agree} of {r.n} answers", f"{kappa}. {r.note}" if r.note else kappa, check.review]


def _markdown(
    view: RunView,
    summary: RunSummary,
    comparison: Comparison | None,
    decision: GateDecision | None,
    calibration: Checks,
) -> str:
    lines = ["# EvalForge report", ""]
    if _simulated(summary, comparison):
        lines += [
            "> **Simulated.** An offline mock produced some or all of these results. They show how the",
            "> tool works, not how good a real model is.",
            "",
        ]
    if decision:
        lines += [f"## Release gate: {'PASS' if decision.passed else 'FAIL'}", ""]
        lines += _table(
            ["Check", "Result", "Reason"], [[c.name, c.status, c.reason] for c in decision.checks]
        )
    lines += ["## Results", ""]
    lines += [
        f"{summary.succeeded} of {summary.cases_total} cases answered, {summary.app_failed} app failures, "
        f"{summary.skipped} skipped. The dataset has {summary.dataset_cases} cases.",
        "",
    ]
    lines += _table(
        ["Evaluator", "Pass rate", "Passed", "Coverage", "Evaluation errors", "Not applicable"],
        [
            [
                name,
                _percent(m.pass_rate),
                f"{m.passed} of {m.passed + m.failed}",
                _percent(m.coverage),
                m.errors,
                m.not_applicable,
            ]
            for name, m in summary.evaluators.items()
        ],
    )
    lines += _table(
        ["Measure", "Value"],
        [
            ["Latency p50", _number(summary.p50_ms, "ms")],
            ["Latency p95", _number(summary.p95_ms, "ms")],
            [
                "Tokens in / out",
                " / ".join(
                    "unavailable" if n is None else str(n)
                    for n in (summary.input_tokens, summary.output_tokens)
                ),
            ],
            ["Estimated app cost per case", _number(summary.avg_app_cost_usd, "USD")],
            ["Estimated judge cost, total", _number(summary.judge_cost_usd, "USD")],
        ],
    )
    if summary.causes:
        lines += ["## Why cases failed", "", "A case can have several causes.", ""]
        lines += _table(
            ["Cause", "Cases"],
            [[LABELS[k], f"{n} of {summary.failed_cases}"] for k, n in summary.causes.items()],
        )
    if comparison:
        lines += ["## Compared with the baseline", ""]
        lines += [f"{comparison.paired_cases} paired cases, {len(comparison.excluded)} excluded.", ""]
        lines += _table(
            [
                "Evaluator",
                "Baseline",
                "Candidate",
                "Change (95% interval)",
                "Wins / losses / ties",
                "Verdict",
            ],
            [
                [
                    m.name,
                    _percent(m.baseline),
                    _percent(m.candidate),
                    "unavailable"
                    if m.delta is None
                    else f"{m.delta:+.1%} ({m.ci_low:+.1%} to {m.ci_high:+.1%})",
                    f"{m.wins} / {m.losses} / {m.ties}",
                    f"{m.verdict}. {m.note}" if m.note else m.verdict,
                ]
                for m in comparison.metrics
            ],
        )
        if comparison.regressions:
            shown = comparison.regressions[:20]
            lines += [f"### Regressions ({len(shown)} of {len(comparison.regressions)} shown)", ""]
            lines += _table(
                ["Case", "Evaluator", "Critical", "Reason", "Trace"],
                [
                    [r.case_id, r.evaluator, "yes" if r.critical else "", r.rationale, r.candidate_trace_id]
                    for r in shown
                ],
            )
    if calibration:
        lines += ["## Judges checked by people", ""]
        if any(calibration.values()):
            how = "People rated answers on a page that did not show the judge's scores."
            lines += [f"{how} This is how often each judge agreed with them.", ""]
        else:
            lines += ["No finished review of all answers covers these judges.", ""]
        lines += _table(
            ["Judge", "Agreed with people", "Cohen's kappa (95% interval)", "Review"],
            [_judge_row(name, check) for name, check in calibration.items()],
        )
    lines += ["## What was tested", ""]
    lines += _table(
        ["Item", "Value"], [[k, json.dumps(v, ensure_ascii=False)] for k, v in view.provenance.items()]
    )
    return "\n".join(lines)

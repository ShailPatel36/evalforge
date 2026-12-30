"""What the documents say must match the saved demo, and their links must lead somewhere."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[3]
DATA = ROOT / "frontend" / "demo-data"
TOUR = json.loads((DATA / "meta.json").read_text(encoding="utf-8"))["tour"]
SAVED = json.loads((DATA / "replies.json").read_text(encoding="utf-8"))[TOUR["project"]]
DOCS = [ROOT / "README.md", *(ROOT / "docs").glob("*.md"), *(ROOT / "docs" / "results").glob("*.md")]


def text(path):
    return (ROOT / path).read_text(encoding="utf-8")


def of(run, check, part="passed"):
    m = SAVED[f"/runs/{TOUR[run]}"]["summary"]["evaluators"][check]
    return f"{m[part]} of {m['passed'] + m['failed']}"


@pytest.mark.parametrize("version", ["good", "weak", "fixed"])
def test_the_results_in_the_readme_are_the_saved_ones(version):
    row = next(line for line in text("README.md").splitlines() if line.startswith(f"| {version} |"))
    checks = ("judge_correctness", "judge_groundedness", "retrieval_recall")
    assert [c.strip() for c in row.split("|")[2:5]] == [of(version, c) for c in checks]


@pytest.mark.parametrize("path", ["README.md", "docs/DEMO.md"])
def test_the_numbers_of_the_comparison_are_the_saved_ones(path):
    pair = SAVED[f"/comparisons?baseline={TOUR['good']}&candidate={TOUR['weak']}"]
    change = next(m for m in pair["metrics"] if m["name"] == "judge_correctness")
    low, high = (round(change[k] * 100) for k in ("ci_low", "ci_high"))
    said = " ".join(text(path).split())
    assert f"{round(change['delta'] * 100)} points" in said
    assert re.search(rf"95% interval (goes )?from {low} to {high}", said)
    assert f"from {of('good', 'judge_correctness')} to {of('weak', 'judge_correctness')}" in said


def test_the_demo_script_says_what_the_pages_show():
    said = " ".join(text("docs/DEMO.md").split())
    gate = SAVED[f"/runs/{TOUR['weak']}/gate-results"]["items"][0]["checks"]
    failed = [c for c in gate if c["status"] == "fail"]
    critical = next(c for c in failed if "ritical" in c["name"])
    assert f"{len(failed)} of {len(gate)} checks fail, and {critical['actual']:g} critical cases" in said
    assert f"not found in {of('weak', 'retrieval_recall', 'failed')} questions" in said
    assert f"passes the same policy: {of('fixed', 'judge_correctness')} correct" in said
    case = next(c for c in SAVED[f"/runs/{TOUR['weak']}/cases"]["items"] if c["case_id"] == "S007")
    assert case["causes"] == ["retrieval_miss", "unsupported_claim"]


@pytest.mark.parametrize("path", DOCS, ids=lambda p: p.name)
def test_links_to_files_and_headings_work(path):
    body = path.read_text(encoding="utf-8")
    for link in re.findall(r"\]\(([^)\s]+)\)", body) + re.findall(r'(?:src|srcset)="([^"]+)"', body):
        if link.startswith(("http://", "https://")):
            continue
        file, _, anchor = link.partition("#")
        target = (path.parent / file).resolve() if file else path
        assert target.exists(), f"{link} leads nowhere"
        if anchor:
            titles = re.findall(r"^#+ (.+)$", target.read_text(encoding="utf-8"), re.M)
            assert anchor in {re.sub(r"[^\w\- ]", "", t.lower()).replace(" ", "-") for t in titles}


def test_the_gemini_results_are_the_saved_ones():
    real = TOUR["real"]
    path = f"/comparisons?baseline={real['good']}&candidate={real['weak']}"
    saved = json.loads((DATA / "replies.json").read_text(encoding="utf-8"))[real["project"]][path]
    rows = [line.split("|")[1:-1] for line in text("docs/results/README.md").splitlines() if line[:1] == "|"]
    table = {r[0].strip(): r[3].strip() for r in rows}
    names = {"Correct, by the judge": "judge_correctness", "Right document found": "retrieval_recall"}
    for title, name in names.items():
        m = next(m for m in saved["metrics"] if m["name"] == name)
        delta, low, high = (f"{m[k] * 100:.1f}".removesuffix(".0") for k in ("delta", "ci_low", "ci_high"))
        assert table[title] == f"{float(delta):.0f} points ({low} to {'+' if m['ci_high'] > 0 else ''}{high})"

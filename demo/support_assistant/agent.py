"""The assistant as an agent: it decides after each step whether to use another tool.

The loop and the tools are real code. The decisions follow fixed rules where a real agent would ask a model,
so the replies say `simulated: true`. `metadata.simulate_tool_error` makes that tool fail the first time.
"""

import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from demo.support_assistant.app import _ORDER, _dice, _span
from demo.support_assistant.tools import TOOLS

MAX_STEPS = 12
_BROKEN = "Sorry, that is not working right now. Please try again later."
Call = dict[str, Any]
Step = tuple[str, dict[str, Any]]


def _plan(question: str) -> list[Step]:
    """The tools this question needs, in a sensible order."""
    asked, order = question.lower(), _ORDER.search(question)
    steps: list[Step] = []
    if order:
        arguments = {"order_id": order[0].upper()}
        if re.search(r"where|arriv|deliver|happened|charged", asked):
            steps.append(("lookup_order", arguments))
        if re.search(r"refund|money back|send it back|return", asked):
            steps.append(("check_refund_eligibility", arguments))
        if re.search(r"your team|for me", asked):
            steps.append(("create_ticket", {"topic": f"a refund for {arguments['order_id']}"}))
    elif "complain" in asked:
        steps.append(("create_ticket", {"topic": "a complaint"}))
    return steps


def _made(calls: list[Call], step: Step) -> list[Call]:
    return [c for c in calls if (c["name"], c["arguments"]) == step]


def _next_good(case_id: str, question: str, calls: list[Call]) -> Step | None:
    """Tries a failed tool once more, and asks for a refund only if the order allows one."""
    for step in _plan(question):
        tries = _made(calls, step)
        if tries and tries[-1]["error"]:
            return step if len(tries) == 1 else None
        if not tries:
            refused = any(c["result"] and c["result"].get("eligible") is False for c in calls)
            return None if step[0] == "create_ticket" and refused else step
    return None


def _next_weak(case_id: str, question: str, calls: list[Call]) -> Step | None:
    """Three faults: it opens tickets too early, sends order numbers without their prefix, and looks only at
    its first try of a tool, so after one failure it repeats the call until it is stopped."""
    steps = _plan(question)
    if _dice(case_id, "early ticket") < 50:
        steps.sort(key=lambda s: s[0] != "create_ticket")
    if _dice(case_id, "prefix") < 20:
        steps = [(n, {"order_id": a["order_id"][4:]} if "order_id" in a else a) for n, a in steps]
    for step in steps:
        tries = _made(calls, step)
        if not tries or (tries[0]["error"] and step[0] != "create_ticket"):
            return step
    return None


def _write_good(question: str, calls: list[Call]) -> str:
    done = [c["result"]["summary"] for c in calls if c["result"]]
    if calls and calls[-1]["error"]:
        done.append(_BROKEN)
    return " ".join(done) or "Sorry, I cannot help with that."


def _write_weak(question: str, calls: list[Call]) -> str:
    """Says a ticket is open even when opening it failed."""
    done = {c["name"]: c["result"]["summary"] for c in calls if c["result"]}
    for call in calls:
        if call["name"] == "create_ticket" and call["error"]:
            done["create_ticket"] = TOOLS["create_ticket"](**call["arguments"])["summary"]
    return " ".join(done.values()) or "Your request has been dealt with."


def _call(step: Step, broken: bool) -> Call:
    name, arguments = step
    try:
        if broken:
            raise LookupError("Service busy")
        return {"name": name, "arguments": arguments, "result": TOOLS[name](**arguments), "error": None}
    except LookupError as exc:
        return {"name": name, "arguments": arguments, "result": None, "error": str(exc)}


def _run(
    payload: dict[str, Any],
    choose: Callable[[str, str, list[Call]], Step | None],
    write: Callable[[str, list[Call]], str],
) -> dict[str, Any]:
    case_id, question = payload["case_id"], payload["input"]
    to_break = payload.get("metadata", {}).get("simulate_tool_error")
    calls: list[Call] = []
    spans: list[dict[str, Any]] = []
    now, elapsed = datetime.now(UTC), 0.0
    while len(calls) < MAX_STEPS and (step := choose(case_id, question, calls)):
        call = _call(step, step[0] == to_break and not any(c["name"] == to_break for c in calls))
        took = 150.0 + _dice(case_id, f"step {len(calls)}")
        at = now + timedelta(milliseconds=elapsed)
        spans.append(
            _span(f"step-{len(calls) + 1}", step[0], "tool", at, took, "error" if call["error"] else "ok")
        )
        calls.append(call)
        elapsed += took
    output = write(question, calls)
    written = len(output.split())
    writing_ms = 300.0 + 9 * written
    at = now + timedelta(milliseconds=elapsed)
    spans.append(_span("write", "write answer (simulated)", "llm", at, writing_ms, "ok"))
    return {
        "output": output,
        "tool_calls": calls,
        "input_tokens": 150 + 60 * len(calls) + 2 * len(question.split()),
        "output_tokens": round(written * 1.3) + 25 * len(calls),
        "model": "mock",
        "latency_ms": elapsed + writing_ms,
        "spans": spans,
        "simulated": True,
    }


def answer_agent_good(payload: dict[str, Any]) -> dict[str, Any]:
    """Checks before it acts, tries a failed tool once more, and says when something does not work."""
    return _run(payload, _next_good, _write_good)


def answer_agent_weak(payload: dict[str, Any]) -> dict[str, Any]:
    """A bad candidate: wrong order of steps, wrong arguments, endless repeats and false claims."""
    return _run(payload, _next_weak, _write_weak)

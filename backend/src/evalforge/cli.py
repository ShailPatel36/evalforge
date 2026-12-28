"""The `evalforge` command. It talks to the API, so it runs anywhere the API can be reached.

Exit codes: 0 pass, 1 the gate or run failed, 2 anything else, such as an unreachable API, bad arguments or a file that cannot be imported.
Identifiers go to stdout, for scripts. Everything meant for people goes to stderr, apart from reports.
"""

import json
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Annotated, Any, NoReturn

import httpx
import typer

app = typer.Typer(add_completion=False, no_args_is_help=True, pretty_exceptions_enable=False)
ExistingFile = Annotated[Path, typer.Option(exists=True, dir_okay=False)]
_FORMATS = {".json": "json", ".csv": "csv", ".md": "markdown"}


class CliError(Exception):
    pass


def say(message: str) -> None:
    typer.echo(message, err=True)


def make_client() -> httpx.Client:
    key = os.environ.get("EVALFORGE_API_KEY")
    if not key:
        raise CliError("Set EVALFORGE_API_KEY to a project API key")
    headers = {"Authorization": f"Bearer {key}"}
    if project := os.environ.get("EVALFORGE_PROJECT_ID"):
        headers["X-Project-Id"] = project
    return httpx.Client(
        base_url=os.environ.get("EVALFORGE_API_URL", "http://127.0.0.1:8020"), headers=headers, timeout=60
    )


def _send(client: httpx.Client, method: str, path: str, **kwargs: Any) -> httpx.Response:
    reply = client.request(method, path, **kwargs)
    if reply.is_success:
        return reply
    try:
        error = reply.json()["error"]
        details = "".join(f"\n  {d.get('field')}: {d.get('message')}" for d in error["details"])
        raise CliError(f"{error['message']} (HTTP {reply.status_code}){details}")
    except (ValueError, KeyError, TypeError):
        raise CliError(f"The API replied with HTTP {reply.status_code}") from None


def _json_file(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise CliError(f"{path} is not valid JSON: {exc}") from exc


@app.command("import")
def import_cases(
    file: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    dataset: Annotated[str, typer.Option(help="Dataset name; created if it does not exist")],
    split: Annotated[str, typer.Option(help="train, calibration or holdout")] = "holdout",
    preview: Annotated[bool, typer.Option("--preview", help="Check the file and save no version")] = False,
) -> None:
    """Import cases from .jsonl or .csv as a new published version. Prints the version ID."""
    with make_client() as client:
        found = _send(client, "GET", "/datasets", params={"name": dataset}).json()["items"]
        dataset_id = (
            found[0]["id"]
            if found
            else _send(client, "POST", "/datasets", json={"name": dataset}).json()["id"]
        )
        upload = {"file": (file.name, file.read_bytes())}
        checked = _send(client, "POST", f"/datasets/{dataset_id}/import-preview", files=upload).json()
        for error in checked["errors"]:
            say(f"row {error['row']}: {error['field'] or 'whole row'}: {error['message']}")
        for case_id in checked["duplicates"]:
            say(f"duplicate case_id: {case_id}")
        say(f"{len(checked['valid'])} valid cases")
        if checked["errors"] or checked["duplicates"]:
            say("Nothing was imported. Fix the file and try again.")
            raise typer.Exit(2)
        if preview:
            return
        body = {"split": split, "cases": checked["valid"]}
        version = _send(client, "POST", f"/datasets/{dataset_id}/versions", json=body).json()
        _send(client, "POST", f"/dataset-versions/{version['id']}/publish")
        say(f"Published version {version['number']} with {version['case_count']} cases")
        typer.echo(version["id"])


@app.command()
def run(
    config: ExistingFile,
    dataset_version: Annotated[str, typer.Option()],
    wait: Annotated[bool, typer.Option("--wait", help="Wait until the run finishes")] = False,
    timeout: Annotated[float, typer.Option(help="Seconds to wait")] = 1800,
    concurrency: Annotated[int, typer.Option(help="Cases to run at once")] = 4,
    case_limit: Annotated[int | None, typer.Option(help="Run only the first N cases")] = None,
    max_cost_usd: Annotated[str | None, typer.Option(help="Stop at this estimated cost")] = None,
    key: Annotated[
        str | None, typer.Option(help="Idempotency key; repeating it returns the same run")
    ] = None,
) -> None:
    """Start a run. Prints the run ID."""
    limits: dict[str, Any] = {
        "concurrency": concurrency,
        "case_limit": case_limit,
        "max_cost_usd": max_cost_usd,
    }
    with make_client() as client:
        saved = _send(client, "POST", "/configs", json=_json_file(config)).json()
        body = {"dataset_version_id": dataset_version, "config_id": saved["id"], "limits": limits}
        headers = {"Idempotency-Key": key or str(uuid.uuid4())}
        started = _send(client, "POST", "/runs", json=body, headers=headers).json()
        typer.echo(started["id"])
        if wait:
            _wait(client, started["id"], timeout)


def _wait(client: httpx.Client, run_id: str, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while True:
        state = _send(client, "GET", f"/runs/{run_id}").json()
        if state["status"] not in ("queued", "running"):
            break
        if time.monotonic() >= deadline:
            raise CliError(f"Run {run_id} is still {state['status']} after {timeout:g} seconds")
        time.sleep(1)
    p = state["progress"]
    say(
        f"Run {state['status']}: {p['succeeded']} of {p['total']} answered, "
        f"{p['app_failed']} app failures, {p['skipped']} skipped"
    )
    if state["status"] != "completed":
        say(state["error"] or "")
        raise typer.Exit(1)


def _percent(value: float | None, sign: str = "") -> str:
    return "n/a" if value is None else f"{value:{sign}.1%}"


@app.command()
def compare(baseline: str, candidate: str) -> None:
    """Show how a candidate run differs from a baseline run."""
    with make_client() as client:
        params = {"baseline": baseline, "candidate": candidate}
        result = _send(client, "GET", "/comparisons", params=params).json()
    typer.echo(f"{result['paired_cases']} paired cases, {len(result['excluded'])} excluded")
    if result["simulated"]:
        typer.echo("These results are simulated: some or all come from the offline mock.")
    for m in result["metrics"]:
        typer.echo(
            f"{m['name']:<22} {_percent(m['baseline']):>7} -> {_percent(m['candidate']):>7}  "
            f"{_percent(m['delta'], '+'):>7} [{_percent(m['ci_low'], '+')}, {_percent(m['ci_high'], '+')}]  "
            f"{m['verdict']}"
        )
    for r in result["regressions"][:10]:
        mark = " (critical)" if r["critical"] else ""
        typer.echo(f"  {r['case_id']}{mark} {r['evaluator']}: {r['rationale']}")


@app.command()
def gate(
    candidate: Annotated[str, typer.Option(help="Run to judge")],
    policy: ExistingFile,
    baseline: Annotated[str | None, typer.Option(help="Run to compare with")] = None,
    report: Annotated[Path | None, typer.Option(help="Write a .json, .csv or .md report here")] = None,
) -> None:
    """Apply a release policy. Exits 0 if the candidate may ship and 1 if it may not."""
    if report and report.suffix not in _FORMATS:
        raise CliError("The report file must end in .json, .csv or .md")
    with make_client() as client:
        saved = _send(client, "POST", "/gate-policies", json=_json_file(policy)).json()
        body = {"policy_id": saved["id"], "baseline_run_id": baseline}
        result = _send(client, "POST", f"/runs/{candidate}/gate", json=body).json()
        passed: bool = result["passed"]
        if report:
            params = {"format": _FORMATS[report.suffix], "gate_result_id": result["id"]}
            text = _send(client, "GET", f"/runs/{candidate}/export", params=params).content
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_bytes(text)
    for c in result["checks"]:
        say(f"{c['status'].upper():<12}{c['name']}: {c['reason']}")
    if result.get("simulated"):
        say("These results are simulated: some or all come from the offline mock.")
    say(f"Release gate: {'PASS' if passed else 'FAIL'}")
    raise typer.Exit(0 if passed else 1)


def main(args: list[str] | None = None) -> NoReturn:
    try:
        code = app(args=args, standalone_mode=False)
    except typer.TyperException as exc:
        say(f"Error: {exc.format_message()} Try --help.")
        code = 2
    except typer.Exit as exc:
        code = exc.exit_code
    except typer.Abort:
        code = 2
    except CliError as exc:
        say(f"Error: {exc}")
        code = 2
    except httpx.HTTPError as exc:
        say(f"Error: the API could not be reached ({type(exc).__name__})")
        code = 2
    except Exception as exc:
        # Python's own exit code for a crash is 1, which would look like a failed gate.
        say(f"Error: unexpected problem: {type(exc).__name__}: {exc}")
        code = 2
    sys.exit(code or 0)


if __name__ == "__main__":
    main()

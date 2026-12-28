import uuid

from sqlalchemy.orm import Session

from evalforge.analysis.compare import compare
from evalforge.analysis.metrics import load_run_view, summarize
from evalforge.gates.policy import PolicyIn, critical_failures, evaluate_policy
from evalforge.models import GatePolicy, GateResult, Run
from evalforge.projects import get_owned, require_writable
from evalforge.versioned import save_versioned


def save_policy(db: Session, project_id: uuid.UUID, policy: PolicyIn) -> GatePolicy:
    require_writable(db, project_id)
    return save_versioned(db, GatePolicy, project_id, policy.name, policy.model_dump(mode="json"))


def run_gate(
    db: Session, candidate_run_id: uuid.UUID, baseline_run_id: uuid.UUID | None, policy_id: uuid.UUID
) -> GateResult:
    candidate = get_owned(db, Run, candidate_run_id)
    project_id = candidate.project_id
    require_writable(db, project_id)
    policy = get_owned(db, GatePolicy, policy_id, project_id)
    baseline = get_owned(db, Run, baseline_run_id, project_id) if baseline_run_id else None

    rules = PolicyIn.model_validate(policy.body)
    view = load_run_view(db, candidate.id)
    comparison = compare(load_run_view(db, baseline.id), view) if baseline else None
    summary = summarize(view)
    decision = evaluate_policy(rules, summary, comparison, critical_failures(view, rules))
    result = GateResult(
        project_id=project_id,
        policy_id=policy.id,
        dataset_version_id=candidate.dataset_version_id,
        candidate_run_id=candidate.id,
        baseline_run_id=baseline.id if baseline else None,
        candidate_config_id=candidate.config_id,
        baseline_config_id=baseline.config_id if baseline else None,
        passed=decision.passed,
        checks=[c.model_dump() for c in decision.checks],
        simulated=summary.simulated or bool(comparison and comparison.simulated),
    )
    db.add(result)
    db.flush()
    return result

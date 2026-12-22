"""Deterministic specialist agents and their persistent execution workflow."""

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from time import perf_counter
from math import isfinite
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import OperationalError, IntegrityError
from sqlalchemy.orm import Session

from app.models.lab_result import LabResult
from app.models.patient import Patient
from app.models.intelligence import (
    DataQualityReport, Explanation, ModelEvaluation, ModelVersion, PatientFeature,
    Prediction, PredictionEvidence, ValidationIssue, ValidationRun, QuarantinedRecord,
)
from app.models.agent_orchestration import (
    AgentDecision, AgentDefinition, AgentEvidence, AgentExecution, AgentStep,
    OrchestrationRun,
)
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.agents import AgentResult, AgentRunRequest
from app.services.explainability import ExplanationUnavailable, explain_prediction
from app.services.intelligence import derive_patient_features, FEATURE_VERSION
from app.core.config import get_settings
from app.services.patients import ensure_patient_access
from app.services.trustguard import run_validation
from app.services.audit import write_audit


@dataclass
class AgentContext:
    db: Session
    patient: Patient
    validation_run: ValidationRun | None = None
    validation_report: DataQualityReport | None = None
    issues: list[ValidationIssue] | None = None
    features: dict[str, Any] | None = None
    prediction: Prediction | None = None
    explanation: Explanation | None = None
    model: ModelVersion | None = None
    evaluation: ModelEvaluation | None = None
    executions: dict[str, Any] | None = None
    preparation_warnings: list[str] | None = None


@dataclass(frozen=True)
class AgentSpec:
    code: str
    name: str
    responsibility: str


AGENT_SPECS = (
    AgentSpec("data_quality", "Data Quality Agent", "Summarizes TrustGuard findings, missingness, and review actions."),
    AgentSpec("trend_shift", "Trend Shift Agent", "Describes longitudinal changes, patient baselines, and observation gaps."),
    AgentSpec("feature_selection", "Feature Selection Agent", "Assesses available features, reliability, and possible leakage by metadata."),
    AgentSpec("model_evaluation", "Model Evaluation Agent", "Reports persisted model metrics, calibration evidence, and configured gates."),
    AgentSpec("explanation", "Explanation Agent", "Summarizes persisted prediction and actual SHAP evidence when available."),
    AgentSpec("review_prioritization", "Review Prioritization Agent", "Prioritizes human review using transparent data and model status rules."),
)


class DeterministicAgent:
    spec: AgentSpec

    def execute(self, context: AgentContext) -> AgentResult:
        raise NotImplementedError


class DataQualityAgent(DeterministicAgent):
    spec = AGENT_SPECS[0]

    def execute(self, c: AgentContext) -> AgentResult:
        report = c.validation_report
        issues = c.issues or []
        refs = [f"validation_run:{c.validation_run.id}"] if c.validation_run else []
        refs += [f"validation_issue:{x.id}" for x in issues]
        if report:
            refs.append(f"data_quality_report:{report.id}")
        if not c.validation_run:
            return AgentResult(status="INSUFFICIENT_DATA", summary="No TrustGuard validation run is available.", findings=[], recommendations=["Run TrustGuard validation."], evidence_refs=refs)
        summary = report.summary if report else {}
        quality = c.validation_run.data_quality_score
        issue_summary: dict[str, int] = {}
        for issue in issues:
            issue_summary[issue.code] = issue_summary.get(issue.code, 0) + 1
        findings = [
            {"kind": "validation_status", "value": c.validation_run.validation_status},
            {"kind": "data_quality_score", "value": quality},
            {"kind": "issues", "value": len(issues), "by_code": issue_summary},
            {"kind": "missing_data", "value": c.validation_run.missing_data_summary},
            {"kind": "freshness", "value": c.validation_run.freshness_status},
        ]
        actions = []
        if c.validation_run.validation_status in {"FAILED", "PASSED_WITH_WARNINGS"}:
            actions.append("Review TrustGuard issues and quarantined records before relying on analyses.")
        if c.validation_run.validation_status == "INSUFFICIENT_DATA":
            actions.append("Add valid source observations before longitudinal or prediction review.")
        if not actions:
            actions.append("No data-quality action is indicated by this validation report.")
        execution_status = "INSUFFICIENT_DATA" if c.validation_run.validation_status == "INSUFFICIENT_DATA" else "COMPLETED"
        return AgentResult(status=execution_status, summary=f"TrustGuard status {c.validation_run.validation_status}; {len(issues)} issues; quality score {quality}.", findings=findings, recommendations=actions, evidence_refs=refs, limitations=["The quality score is a data-integrity summary, not clinical assessment.", f"Freshness: {summary.get('freshness_status', c.validation_run.freshness_status)}."])


class TrendShiftAgent(DeterministicAgent):
    spec = AGENT_SPECS[1]

    def execute(self, c: AgentContext) -> AgentResult:
        rows = list(c.db.scalars(select(LabResult).where(LabResult.patient_id == c.patient.id, ~select(QuarantinedRecord.id).where(QuarantinedRecord.lab_result_id == LabResult.id, QuarantinedRecord.status != "released_after_revalidation").exists()).order_by(LabResult.observed_at, LabResult.id)))
        groups: dict[str, list[LabResult]] = {}
        for row in rows:
            if row.test_name in {"eGFR", "serum_creatinine", "BUN", "UACR"}:
                groups.setdefault(row.test_name, []).append(row)
        findings, refs = [], []
        insuff = []
        for name, observations in groups.items():
            refs.extend(f"lab_result:{x.id}" for x in observations)
            latest_at = observations[-1].observed_at
            latest_at = latest_at.replace(tzinfo=timezone.utc) if latest_at.tzinfo is None else latest_at.astimezone(timezone.utc)
            age_days = max(0, (datetime.now(timezone.utc) - latest_at).total_seconds() / 86400)
            freshness_limit = get_settings().data_freshness_days
            freshness = {"days_since_latest": age_days, "freshness_days_configured": freshness_limit, "freshness_status": "NOT_CONFIGURED" if freshness_limit is None else "STALE" if age_days > freshness_limit else "FRESH"}
            if len(observations) < 2:
                insuff.append(name)
                findings.append({"analyte": name, "status": "INSUFFICIENT_HISTORY", "observation_count": len(observations), **freshness})
                continue
            units = {x.unit.casefold() for x in observations}
            if len(units) != 1:
                insuff.append(name)
                findings.append({"analyte": name, "status": "MIXED_UNITS", "observation_count": len(observations), "units": sorted(units), **freshness})
                continue
            ordered = observations
            first, previous, latest = ordered[0], ordered[-2], ordered[-1]
            days = [(b.observed_at - a.observed_at).total_seconds() / 86400 for a, b in zip(ordered, ordered[1:])]
            prior_change = float(ordered[-2].test_value - ordered[-3].test_value) if len(ordered) >= 3 else None
            recent_change = float(latest.test_value - previous.test_value)
            direction_shift = (prior_change < 0 < recent_change) or (prior_change > 0 > recent_change) if prior_change is not None else None
            findings.append({"analyte": name, "status": "DESCRIPTIVE_TREND", "unit": latest.unit,
                             "observation_count": len(ordered), "baseline_value": float(first.test_value),
                             "latest_value": float(latest.test_value),
                             **freshness, "change_from_baseline": float(latest.test_value - first.test_value),
                             "prior_change": prior_change, "recent_change": recent_change, "recent_direction": "increased" if recent_change > 0 else "decreased" if recent_change < 0 else "unchanged", "direction_shift": direction_shift,
                             "maximum_observation_gap_days": max(days) if days else None,
                             "evidence_refs": [str(x.id) for x in ordered]})
        status = "COMPLETED" if findings and not insuff else "INSUFFICIENT_DATA" if not groups or len(insuff) == len(groups) else "COMPLETED_WITH_LIMITATIONS"
        return AgentResult(status=status, summary=f"Descriptive trend review found {len(findings)} analyte series; no clinical cutoffs were applied.", findings=findings,
                           recommendations=["Review same-unit trends with the clinical record."], evidence_refs=refs,
                           limitations=[f"Insufficient history: {', '.join(insuff)}."] if insuff else ["Trend direction alone is not a diagnosis or risk category."])


class FeatureSelectionAgent(DeterministicAgent):
    spec = AGENT_SPECS[2]
    LEAKAGE_MARKERS = ("label", "outcome", "target", "future", "diagnosis", "ckd_stage", "death", "post_index")

    def execute(self, c: AgentContext) -> AgentResult:
        features = c.features or derive_patient_features(c.db, c.patient.id)
        available = []
        missing = []
        leakage = []
        refs = []
        for name, value in (features.get("features") or {}).items():
            if any(marker in name.casefold() for marker in self.LEAKAGE_MARKERS):
                leakage.append(name)
                missing.append({"feature": name, "status": "POSSIBLE_LEAKAGE"})
            elif value.get("status") == "available" and isinstance(value.get("value"), (int, float)) and isfinite(value["value"]):
                available.append(name)
            else:
                missing.append({"feature": name, "status": value.get("status")})
            refs.extend(f"lab_result:{source}" for source in value.get("source_lab_ids", []))
        refs.extend(features.get("generation_references", []))
        return AgentResult(status="COMPLETED" if available else "INSUFFICIENT_DATA",
                           summary=f"{len(available)} available features and {len(missing)} unavailable or unreliable features.",
                           findings=[{"feature_version": features.get("definition_version")}, {"available_features": available}, {"unavailable_features": missing}, {"possible_leakage_features": leakage}],
                           recommendations=["Use only features available at the prediction index and verify their provenance."],
                           evidence_refs=refs,
                           limitations=["Leakage review uses feature names and metadata heuristics; it does not prove absence of leakage."])


class ModelEvaluationAgent(DeterministicAgent):
    spec = AGENT_SPECS[3]

    def execute(self, c: AgentContext) -> AgentResult:
        if not c.model:
            return AgentResult(status="UNAVAILABLE", summary="No compatible reviewer-approved model version is available.", findings=[{"model_status": "MODEL_NOT_TRAINED"}], recommendations=["Configure a verified labeled dataset before model evaluation."], evidence_refs=[], limitations=["No performance metrics are available."])
        refs = [f"model_version:{c.model.id}"]
        if not c.evaluation:
            return AgentResult(status="UNAVAILABLE", summary=f"Model {c.model.id} has no persisted evaluation report.", findings=[{"model_status": c.model.status}], recommendations=["Run and persist evaluation on a held-out dataset."], evidence_refs=refs, limitations=["Metrics were not inferred or fabricated."])
        refs.append(f"model_evaluation:{c.evaluation.id}")
        metrics = c.evaluation.metrics
        gates = c.model.metadata_json.get("evaluation_gates", {})
        failures = []
        for metric, minimum in gates.items():
            actual = metrics.get(metric)
            if not isinstance(actual, (int, float)) or not isinstance(minimum, (int, float)) or not isfinite(actual) or not isfinite(minimum) or actual < minimum:
                failures.append({"metric": metric, "actual": actual, "minimum": minimum, "reason": "Missing, invalid, or below configured minimum"})
        calibration = metrics.get("brier_score")
        limitations = []
        if calibration is None:
            limitations.append("Calibration metric is unavailable in the stored report.")
        else:
            limitations.append("Brier score is reported; it does not establish clinical calibration.")
        return AgentResult(status="GATE_FAILED" if failures else "COMPLETED", summary="Actual stored model metrics were retrieved; no metrics were inferred.",
                           findings=[{"model_id": str(c.model.id), "model_version": c.model.version, "algorithm": c.model.algorithm, "evaluation_id": str(c.evaluation.id)}, {"metrics": metrics}, {"configured_gate_failures": failures}, {"evaluation_gates_configured": bool(gates)}],
                           recommendations=["Review model limitations and subgroup support before use."], evidence_refs=refs, limitations=limitations)


class ExplanationAgent(DeterministicAgent):
    spec = AGENT_SPECS[4]

    def execute(self, c: AgentContext) -> AgentResult:
        prediction = c.prediction
        if prediction is None:
            return AgentResult(status="UNAVAILABLE", summary="No prediction is available for explanation.", findings=[], recommendations=["A prediction can be explained only after a compatible model produces one."], evidence_refs=[], limitations=["No prediction or SHAP result was found."])
        refs = [f"prediction:{prediction.id}"]
        if prediction.model_version_id:
            refs.append(f"model_version:{prediction.model_version_id}")
        for item in c.db.scalars(select(PredictionEvidence).where(PredictionEvidence.prediction_id == prediction.id)):
            refs.append(f"prediction_evidence:{item.id}")
            refs.extend(f"lab_result:{source}" for source in item.source_lab_ids)
        explanation = c.db.scalar(select(Explanation).where(Explanation.prediction_id == prediction.id))
        if explanation is None or explanation.status != "AVAILABLE":
            try:
                explanation_payload = explain_prediction(c.db, prediction)
                if explanation is None:
                    explanation = Explanation(prediction_id=prediction.id)
                    c.db.add(explanation)
                explanation.status = explanation_payload["status"]
                explanation.method = explanation_payload["method"]
                explanation.values = explanation_payload
                c.db.commit()
            except ExplanationUnavailable:
                # The Phase 2 explanation service owns availability and SHAP compatibility checks.
                explanation = c.db.scalar(select(Explanation).where(Explanation.prediction_id == prediction.id))
        if explanation is None or explanation.status != "AVAILABLE" or explanation.method != "SHAP":
            if explanation:
                refs.append(f"explanation:{explanation.id}")
            return AgentResult(status="UNAVAILABLE", summary="SHAP explanation is unavailable for this prediction.", findings=[{"prediction_status": prediction.status}, {"explanation_status": explanation.status if explanation else "NOT_FOUND"}], recommendations=["Use the prediction status and source evidence; do not infer feature contributions."], evidence_refs=refs, limitations=["No SHAP contributions were retrieved."])
        refs.append(f"explanation:{explanation.id}")
        c.explanation = explanation
        contributions = explanation.values.get("class_contributions", {})
        return AgentResult(status="COMPLETED", summary="Retrieved stored SHAP contributions and their source references.", findings=[{"class_contributions": contributions}], recommendations=["Review contribution direction alongside the model version and source observations."], evidence_refs=refs, limitations=["SHAP contributions explain model output, not clinical causation."])


class ReviewPrioritizationAgent(DeterministicAgent):
    spec = AGENT_SPECS[5]

    def execute(self, c: AgentContext) -> AgentResult:
        reasons = []
        priority = "ROUTINE_REVIEW"
        if c.validation_run and c.validation_run.validation_status == "FAILED":
            priority = "PRIORITY_REVIEW"
            reasons.append("TrustGuard validation failed; resolve data-entry issues before relying on derived results.")
        elif c.validation_run and (c.validation_run.validation_status in {"PASSED_WITH_WARNINGS", "INSUFFICIENT_DATA"} or not c.validation_run.data_quality_score):
            priority = "REVIEW"
            reasons.append(f"TrustGuard status is {c.validation_run.validation_status} with data quality score {c.validation_run.data_quality_score}.")
        if not c.prediction or c.prediction.status != "PREDICTION_AVAILABLE":
            priority = "REVIEW" if priority == "ROUTINE_REVIEW" else priority
            reasons.append("Prediction is unavailable or insufficient; human review remains necessary.")
        available_features = (c.features or {}).get("features", {})
        if not available_features or not any(x.get("status") == "available" for x in available_features.values()):
            priority = "REVIEW" if priority == "ROUTINE_REVIEW" else priority
            reasons.append("No reliable engineered features were available to support an automated estimate.")
        if not c.explanation or c.explanation.status != "AVAILABLE":
            reasons.append("SHAP explanation is unavailable; no contribution-based explanation was used.")
        refs = [f"agent_execution:{execution.id}" for execution in (c.executions or {}).values()]
        for code, execution in (c.executions or {}).items():
            if execution.status not in {"COMPLETED"}:
                reasons.append(f"{code}: {execution.status}; {execution.output_data.get('summary', 'Inspect the failed execution')}.")
                priority = "REVIEW" if priority == "ROUTINE_REVIEW" else priority
        reasons.extend(c.preparation_warnings or [])
        refs += [f"validation_run:{c.validation_run.id}"] if c.validation_run else []
        refs += [f"prediction:{c.prediction.id}"] if c.prediction else []
        refs += [f"explanation:{c.explanation.id}"] if c.explanation else []
        return AgentResult(status="COMPLETED", summary=f"Suggested review priority: {priority}.",
                           findings=[{"priority": priority}, {"human_review_required": True}], recommendations=reasons or ["Continue routine human review."],
                           evidence_refs=refs, limitations=["This deterministic priority is not a diagnosis or treatment recommendation."])


AGENTS: dict[str, DeterministicAgent] = {x.spec.code: x for x in (DataQualityAgent(), TrendShiftAgent(), FeatureSelectionAgent(), ModelEvaluationAgent(), ExplanationAgent(), ReviewPrioritizationAgent())}


def ensure_agent_definitions(db: Session) -> dict[str, AgentDefinition]:
    definitions: dict[str, AgentDefinition] = {}
    for agent in AGENTS.values():
        spec = agent.spec
        row = db.scalar(select(AgentDefinition).where(AgentDefinition.code == spec.code))
        if row is None:
            row = AgentDefinition(code=spec.code, name=spec.name, responsibility=spec.responsibility,
                                  input_schema=AgentRunRequest.model_json_schema(), output_schema=AgentResult.model_json_schema())
            try:
                with db.begin_nested():
                    db.add(row)
                    db.flush()
            except IntegrityError:
                row = db.scalar(select(AgentDefinition).where(AgentDefinition.code == spec.code))
                if row is None:
                    raise
        row.input_schema = AgentRunRequest.model_json_schema()
        row.output_schema = AgentResult.model_json_schema()
        definitions[spec.code] = row
    return definitions


def load_context(db: Session, patient: Patient, actor: User | None, validation_run_id: UUID | None = None, prediction_id: UUID | None = None, features: dict | None = None, agent_code: str | None = None, prepare: bool = True) -> AgentContext:
    validation = None
    needs_quality = agent_code in (None, "data_quality", "review_prioritization")
    if validation_run_id:
        validation = db.get(ValidationRun, validation_run_id)
        if validation is None or validation.scope not in {str(patient.id), "all"} or (validation.scope == "all" and actor and actor.role != UserRole.ADMIN):
            raise ValueError("Validation run not found for this patient and caller")
    elif needs_quality and prepare:
        validation = run_validation(db, actor.id if actor else None, patient.id)
    report = db.scalar(select(DataQualityReport).where(DataQualityReport.run_id == validation.id)) if validation else None
    issues = list(db.scalars(select(ValidationIssue).join(LabResult, LabResult.id == ValidationIssue.lab_result_id).where(ValidationIssue.run_id == validation.id, LabResult.patient_id == patient.id))) if validation else []
    if features is None and prepare and agent_code in (None, "feature_selection", "review_prioritization"):
        features = derive_patient_features(db, patient.id, actor.id if actor else None)
    if prediction_id:
        prediction = db.get(Prediction, prediction_id)
        if prediction is None or prediction.patient_id != patient.id:
            raise ValueError("Prediction not found for this patient")
    else:
        prediction = db.scalar(select(Prediction).where(Prediction.patient_id == patient.id).order_by(Prediction.created_at.desc(), Prediction.id.desc()))
    explanation = db.scalar(select(Explanation).where(Explanation.prediction_id == prediction.id)) if prediction else None
    from app.services.model_deployment import approved_model
    model = approved_model(db)
    evaluation = db.scalar(select(ModelEvaluation).where(ModelEvaluation.model_version_id == model.id).order_by(ModelEvaluation.created_at.desc())) if model else None
    executions = {}
    if agent_code == "review_prioritization":
        for execution, code in db.execute(select(AgentExecution, AgentDefinition.code).join(AgentDefinition, AgentDefinition.id == AgentExecution.agent_id).where(AgentExecution.patient_id == patient.id, AgentDefinition.code != "review_prioritization").order_by(AgentExecution.started_at.desc(), AgentExecution.id.desc())):
            executions.setdefault(code, execution)
    return AgentContext(db, patient, validation, report, issues, features, prediction, explanation, model, evaluation, executions)


def _scoped_key(kind: str, actor: User, patient_id: UUID, key: str, code: str = "") -> str:
    return kind + ":" + sha256(f"{actor.id}|{actor.role}|{patient_id}|{code}|{key}".encode()).hexdigest()


def execute_agent(db: Session, code: str, request: AgentRunRequest, actor: User, orchestration_id: UUID | None = None, idempotency_key: str | None = None, context: AgentContext | None = None, attempt_count: int = 1, retry_of_execution: UUID | None = None) -> AgentExecution:
    if code not in AGENTS:
        raise HTTPException(404, "Agent not found")
    patient = ensure_patient_access(db, actor, request.patient_id)
    definitions = ensure_agent_definitions(db)
    db.commit()
    if idempotency_key:
        idempotency_key = _scoped_key("agent", actor, patient.id, idempotency_key, code)
        existing = db.scalar(select(AgentExecution).where(AgentExecution.idempotency_key == idempotency_key))
        if existing:
            if any(existing.input_data.get(name) != request.model_dump(mode="json").get(name) for name in ("validation_run_id", "prediction_id")):
                raise HTTPException(409, "Idempotency key already used with different evidence references")
            return existing
    if not definitions[code].is_active and orchestration_id is None:
        raise HTTPException(409, "Agent is inactive")
    started = datetime.now(timezone.utc)
    tick = perf_counter()
    row = AgentExecution(agent_id=definitions[code].id, patient_id=patient.id, orchestration_run_id=orchestration_id,
                         requested_by=actor.id, idempotency_key=idempotency_key, status="RUNNING",
                         input_data={**request.model_dump(mode="json"), **({"retry_of_execution": str(retry_of_execution)} if retry_of_execution else {})}, attempt_count=attempt_count, output_data={"status": "RUNNING", "human_review_required": True})
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(AgentExecution).where(AgentExecution.idempotency_key == idempotency_key)) if idempotency_key else None
        if existing:
            if any(existing.input_data.get(name) != request.model_dump(mode="json").get(name) for name in ("validation_run_id", "prediction_id")):
                raise HTTPException(409, "Idempotency key already used with different evidence references")
            return existing
        raise
    try:
        if not definitions[code].is_active:
            output = AgentResult(status="SKIPPED", summary="Agent is inactive; this specialist was skipped.", recommendations=["Have an administrator review whether this specialist should be enabled."], limitations=["No result was generated by the inactive specialist."])
        else:
            context = context or load_context(db, patient, actor, request.validation_run_id, request.prediction_id, agent_code=code)
            output = AGENTS[code].execute(context)
        # Round-trip through the schema to keep agent contracts explicit.
        result = AgentResult.model_validate(output.model_dump()).model_dump(mode="json")
        result["evidence_refs"] = sorted(set(result["evidence_refs"]))
        row.status = result["status"]
        row.output_data = result
        for evidence in result["evidence_refs"]:
            kind, _, ref = evidence.partition(":")
            db.add(AgentEvidence(agent_execution_id=row.id, evidence_type=kind, evidence_ref=ref, details={}))
    except Exception as exc:
        db.rollback()
        row = db.get(AgentExecution, row.id)
        row.status = "FAILED"
        row.output_data = {"status": "FAILED", "human_review_required": True}
        row.error_details = {"error_type": type(exc).__name__, "message": "Agent execution failed."}
        row.retryable = isinstance(exc, (OperationalError, TimeoutError))

    row.completed_at = datetime.now(timezone.utc)
    row.duration_ms = max(0, int((perf_counter() - tick) * 1000))
    write_audit(db, actor=actor, action="agent.execution", entity_type="agent_execution", entity_id=row.id,
                metadata={"agent_code": code, "status": row.status, "retryable": row.retryable, "duration_ms": row.duration_ms, "evidence_count": len(row.output_data.get("evidence_refs", []))})
    db.commit()
    db.refresh(row)
    return row


def _step(db: Session, run: OrchestrationRun, order: int, code: str, status: str, dependencies: list[str], reason: str | None = None, execution: AgentExecution | None = None, refs: list[str] | None = None, duration_ms: int | None = None) -> AgentStep:
    row = AgentStep(orchestration_run_id=run.id, step_order=order, step_code=code,
                    agent_execution_id=execution.id if execution else None, dependencies=dependencies,
                    status=status, reason=reason, evidence_refs=refs or [], duration_ms=duration_ms,
                    started_at=execution.started_at if execution else datetime.now(timezone.utc), completed_at=datetime.now(timezone.utc))
    db.add(row)
    db.flush()
    return row



def workflow_step_summaries(db: Session, run_id: UUID) -> list[dict]:
    return [{"order": step.step_order, "code": step.step_code, "status": step.status, "reason": step.reason, "execution_id": str(step.agent_execution_id) if step.agent_execution_id else None} for step in db.scalars(select(AgentStep).where(AgentStep.orchestration_run_id == run_id).order_by(AgentStep.step_order))]


def orchestrate(db: Session, patient_id: UUID, actor: User, idempotency_key: str | None = None) -> OrchestrationRun:
    patient = ensure_patient_access(db, actor, patient_id)
    key = _scoped_key("orchestration", actor, patient_id, idempotency_key or str(uuid4()))
    existing = db.scalar(select(OrchestrationRun).where(OrchestrationRun.idempotency_key == key))
    if existing:
        return existing
    ensure_agent_definitions(db)
    run = OrchestrationRun(patient_id=patient_id, requested_by=actor.id, idempotency_key=key, status="RUNNING", workflow_version="1.1", summary={"status": "RUNNING", "human_review_required": True})
    db.add(run)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(OrchestrationRun).where(OrchestrationRun.idempotency_key == key))
        if existing:
            return existing
        raise
    db.refresh(run)
    started_tick = perf_counter()
    step_order = 1
    failures = 0
    try:
        context = load_context(db, patient, actor, features={}, prepare=False)
        context.preparation_warnings = []
        try:
            context.validation_run = run_validation(db, actor.id, patient_id)
            context.validation_report = db.scalar(select(DataQualityReport).where(DataQualityReport.run_id == context.validation_run.id))
            context.issues = list(db.scalars(select(ValidationIssue).where(ValidationIssue.run_id == context.validation_run.id)))
            quality_status = "COMPLETED"
        except Exception as exc:
            db.rollback()
            quality_status = "FAILED"
            failures += 1
            context.preparation_warnings.append(f"TrustGuard preparation failed: {type(exc).__name__}")
        _step(db, run, step_order, "trustguard", quality_status, [], refs=[f"validation_run:{context.validation_run.id}"] if context.validation_run else [])
        db.commit()
        step_order += 1
        try:
            context.features = derive_patient_features(db, patient_id, actor.id)
            feature_status = "COMPLETED"
        except Exception as exc:
            db.rollback()
            feature_status = "FAILED"
            failures += 1
            context.features = {"features": {}, "definition_version": FEATURE_VERSION}
            context.preparation_warnings.append(f"Feature preparation failed: {type(exc).__name__}")
        _step(db, run, step_order, "feature_engineering", feature_status, ["trustguard"], refs=context.features.get("generation_references", []))
        db.commit()
        step_order += 1

        outputs: dict[str, AgentExecution] = {}
        context.executions = outputs
        order = ["data_quality", "trend_shift", "feature_selection", "model_evaluation"]
        prerequisites = {"data_quality": ["trustguard"], "trend_shift": ["feature_engineering"], "feature_selection": ["feature_engineering"], "model_evaluation": []}
        for code in order:
            internal_key = "orch:" + sha256(f"{key}:{code}".encode()).hexdigest()
            execution = execute_agent(db, code, AgentRunRequest(patient_id=patient_id), actor, run.id, internal_key, context)
            outputs[code] = execution
            if execution.status in {"FAILED", "SKIPPED"}:
                failures += 1
            _step(db, run, step_order, code, execution.status, prerequisites[code], execution=execution,
                  refs=execution.output_data.get("evidence_refs", []), duration_ms=execution.duration_ms)
            step_order += 1

        model_mapping = context.model.metadata_json.get("feature_mapping", {}) if context.model else {}
        feature_values = (context.features or {}).get("features", {})
        missing_model_features = [name for name in model_mapping if name not in feature_values or feature_values[name].get("status") != "available"]
        model_eval_execution = outputs["model_evaluation"]
        prediction_block_reason = None
        if actor is None or actor.role != UserRole.CLINICAL_REVIEWER:
            prediction_block_reason = "Only a clinical reviewer can request predictions."
        elif context.model is None:
            prediction_block_reason = "No trained model is available; prediction was not called."
        elif not context.evaluation or model_eval_execution.status != "COMPLETED":
            prediction_block_reason = "A persisted passing model evaluation is required; prediction was not called."
        elif quality_status != "COMPLETED" or feature_status != "COMPLETED" or outputs["feature_selection"].status != "COMPLETED":
            prediction_block_reason = "Successful data-quality preparation and feature selection are required; prediction was not called."
        elif not model_mapping or missing_model_features:
            prediction_block_reason = "Required model features are missing, mixed-unit, or unreliable; prediction was not called."
        if prediction_block_reason:
            _step(db, run, step_order, "prediction", "SKIPPED", ["model_evaluation", "feature_selection"], prediction_block_reason)
        else:
            from app.api.v1.endpoints.intelligence import prediction as create_patient_prediction
            from app.schemas.intelligence import PredictionRequest
            prediction_result = create_patient_prediction(PredictionRequest(patient_id=patient_id), db, actor)
            context.prediction = db.get(Prediction, UUID(prediction_result["id"]))
            context.explanation = db.scalar(select(Explanation).where(Explanation.prediction_id == context.prediction.id))
            prediction_status = prediction_result.get("status", "MODEL_NOT_TRAINED")
            _step(db, run, step_order, "prediction", "COMPLETED" if prediction_status == "PREDICTION_AVAILABLE" else "SKIPPED", ["model_evaluation", "feature_selection"], None if prediction_status == "PREDICTION_AVAILABLE" else prediction_status, refs=prediction_result.get("evidence_references", []))
        step_order += 1

        for code, dependencies in (("explanation", ["prediction"]), ("review_prioritization", ["data_quality", "trend_shift", "feature_selection", "model_evaluation", "explanation"])):
            internal_key = "orch:" + sha256(f"{key}:{code}".encode()).hexdigest()
            execution = execute_agent(db, code, AgentRunRequest(patient_id=patient_id), actor, run.id, internal_key, context)
            outputs[code] = execution
            if execution.status in {"FAILED", "SKIPPED"}:
                failures += 1
            _step(db, run, step_order, code, execution.status, dependencies, execution=execution,
                  refs=execution.output_data.get("evidence_refs", []), duration_ms=execution.duration_ms)
            step_order += 1
        decision_output = outputs["review_prioritization"].output_data
        decision_findings = decision_output.get("findings", [])
        priority = next((x["priority"] for x in decision_findings if "priority" in x), "REVIEW")
        rationale = decision_output.get("recommendations", [])
        limitations = decision_output.get("limitations", [])
        db.add(AgentDecision(orchestration_run_id=run.id, priority=priority, requires_human_review=True,
                             rationale=rationale, limitations=limitations))
        run.status = "PARTIAL" if failures else "COMPLETED"
        run.summary = {"patient_id": str(patient_id), "status": run.status, "priority": priority,
                       "human_review_required": True, "steps": workflow_step_summaries(db, run.id),
                       "preparation_warnings": context.preparation_warnings, "agent_execution_ids": {code: str(execution.id) for code, execution in outputs.items()},
                       "limitations": limitations}
    except Exception as exc:
        db.rollback()
        run = db.get(OrchestrationRun, run.id)
        if run is None:
            raise
        prior_steps = list(db.scalars(select(AgentStep).where(AgentStep.orchestration_run_id == run.id)))
        failure_order = max((step.step_order for step in prior_steps), default=0) + 1
        _step(db, run, failure_order, "orchestration_error", "FAILED", [], "An orchestration dependency failed; inspect the error type and persisted prior steps.")
        run.status = "FAILED"
        run.summary = {"status": "FAILED", "error_type": type(exc).__name__, "message": "Orchestration failed before completion; inspect persisted steps.", "human_review_required": True, "steps": workflow_step_summaries(db, run.id)}
    run.completed_at = datetime.now(timezone.utc)
    run.duration_ms = max(0, int((perf_counter() - started_tick) * 1000))
    write_audit(db, actor=actor, action="orchestration.run", entity_type="orchestration_run", entity_id=run.id,
                metadata={"status": run.status, "duration_ms": run.duration_ms, "human_review_required": True})
    db.commit()
    db.refresh(run)
    return run

"""Deterministic specialist agents and their persistent execution workflow."""

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from time import perf_counter
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.models.lab_result import LabResult
from app.models.patient import Patient
from app.models.intelligence import (
    DataQualityReport, Explanation, ModelEvaluation, ModelVersion, PatientFeature,
    Prediction, PredictionEvidence, ValidationIssue, ValidationRun,
)
from app.models.agent_orchestration import (
    AgentDecision, AgentDefinition, AgentEvidence, AgentExecution, AgentStep,
    OrchestrationRun,
)
from app.models.user import User
from app.schemas.agents import AgentResult, AgentRunRequest
from app.services.explainability import ExplanationUnavailable, explain_prediction
from app.services.intelligence import derive_patient_features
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
        rows = list(c.db.scalars(select(LabResult).where(LabResult.patient_id == c.patient.id).order_by(LabResult.observed_at, LabResult.id)))
        groups: dict[str, list[LabResult]] = {}
        for row in rows:
            if row.test_name in {"eGFR", "serum_creatinine", "BUN", "UACR"}:
                groups.setdefault(row.test_name, []).append(row)
        findings, refs = [], []
        insuff = []
        for name, observations in groups.items():
            refs.extend(f"lab_result:{x.id}" for x in observations)
            if len(observations) < 2:
                insuff.append(name)
                findings.append({"analyte": name, "status": "INSUFFICIENT_HISTORY", "observation_count": len(observations)})
                continue
            units = {x.unit.casefold() for x in observations}
            if len(units) != 1:
                findings.append({"analyte": name, "status": "MIXED_UNITS", "observation_count": len(observations), "units": sorted(units)})
                continue
            ordered = observations
            first, previous, latest = ordered[0], ordered[-2], ordered[-1]
            days = [(b.observed_at - a.observed_at).total_seconds() / 86400 for a, b in zip(ordered, ordered[1:])]
            prior_change = float(ordered[-2].test_value - ordered[-3].test_value) if len(ordered) >= 3 else None
            recent_change = float(latest.test_value - previous.test_value)
            direction_shift = (prior_change < 0 < recent_change) or (prior_change > 0 > recent_change) if prior_change is not None else None
            findings.append({"analyte": name, "status": "DESCRIPTIVE_TREND", "unit": latest.unit,
                             "observation_count": len(ordered), "baseline_value": float(first.test_value),
                             "latest_value": float(latest.test_value), "change_from_baseline": float(latest.test_value - first.test_value),
                             "prior_change": prior_change, "recent_change": recent_change, "direction_shift": direction_shift,
                             "maximum_observation_gap_days": max(days) if days else None,
                             "evidence_refs": [str(x.id) for x in ordered]})
        status = "COMPLETED" if findings and not insuff else "INSUFFICIENT_DATA" if not rows or (not groups) else "COMPLETED_WITH_LIMITATIONS"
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
        rows = list(c.db.scalars(select(PatientFeature).where(PatientFeature.patient_id == c.patient.id).order_by(PatientFeature.calculated_at.desc(), PatientFeature.id.desc())))
        seen = set()
        for row in rows:
            if row.feature_name in seen:
                continue
            seen.add(row.feature_name)
            if row.status == "available" and row.value is not None:
                available.append(row.feature_name)
            else:
                missing.append({"feature": row.feature_name, "status": row.status})
            if any(marker in row.feature_name.casefold() for marker in self.LEAKAGE_MARKERS):
                leakage.append(row.feature_name)
            refs.append(f"patient_feature:{row.id}")
        if not rows:
            for name, value in (features.get("features") or {}).items():
                if value.get("status") == "available":
                    available.append(name)
                else:
                    missing.append({"feature": name, "status": value.get("status")})
        return AgentResult(status="COMPLETED" if available else "INSUFFICIENT_DATA",
                           summary=f"{len(available)} available features and {len(missing)} unavailable or unreliable features.",
                           findings=[{"available_features": available}, {"unavailable_features": missing}, {"possible_leakage_features": leakage}],
                           recommendations=["Use only features available at the prediction index and verify their provenance."],
                           evidence_refs=refs,
                           limitations=["Leakage review uses feature names and metadata heuristics; it does not prove absence of leakage."])


class ModelEvaluationAgent(DeterministicAgent):
    spec = AGENT_SPECS[3]

    def execute(self, c: AgentContext) -> AgentResult:
        if not c.model:
            return AgentResult(status="UNAVAILABLE", summary="No trained model version is available.", findings=[{"model_status": "MODEL_NOT_TRAINED"}], recommendations=["Configure a verified labeled dataset before model evaluation."], evidence_refs=[], limitations=["No performance metrics are available."])
        refs = [f"model_version:{c.model.id}"]
        if not c.evaluation:
            return AgentResult(status="UNAVAILABLE", summary=f"Model {c.model.id} has no persisted evaluation report.", findings=[{"model_status": c.model.status}], recommendations=["Run and persist evaluation on a held-out dataset."], evidence_refs=refs, limitations=["Metrics were not inferred or fabricated."])
        refs.append(f"model_evaluation:{c.evaluation.id}")
        metrics = c.evaluation.metrics
        gates = c.model.metadata_json.get("evaluation_gates", {})
        failures = []
        for metric, minimum in gates.items():
            actual = metrics.get(metric)
            if actual is not None and actual < minimum:
                failures.append({"metric": metric, "actual": actual, "minimum": minimum})
        calibration = metrics.get("brier_score")
        limitations = []
        if calibration is None:
            limitations.append("Calibration metric is unavailable in the stored report.")
        else:
            limitations.append("Brier score is reported; it does not establish clinical calibration.")
        return AgentResult(status="GATE_FAILED" if failures else "COMPLETED", summary="Actual stored model metrics were retrieved; no metrics were inferred.",
                           findings=[{"metrics": metrics}, {"configured_gate_failures": failures}, {"evaluation_gates_configured": bool(gates)}],
                           recommendations=["Review model limitations and subgroup support before use."], evidence_refs=refs, limitations=limitations)


class ExplanationAgent(DeterministicAgent):
    spec = AGENT_SPECS[4]

    def execute(self, c: AgentContext) -> AgentResult:
        prediction = c.prediction
        if prediction is None:
            return AgentResult(status="UNAVAILABLE", summary="No prediction is available for explanation.", findings=[], recommendations=["A prediction can be explained only after a compatible model produces one."], evidence_refs=[], limitations=["No prediction or SHAP result was found."])
        refs = [f"prediction:{prediction.id}"]
        for item in c.db.scalars(select(PredictionEvidence).where(PredictionEvidence.prediction_id == prediction.id)):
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
        refs = [f"validation_run:{c.validation_run.id}"] if c.validation_run else []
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
            db.add(row)
            db.flush()
        definitions[spec.code] = row
    return definitions


def load_context(db: Session, patient: Patient, actor: User | None, validation_run_id: UUID | None = None, prediction_id: UUID | None = None, features: dict | None = None) -> AgentContext:
    if validation_run_id:
        validation = db.get(ValidationRun, validation_run_id)
        if validation is None or validation.scope not in {str(patient.id), "all"}:
            raise ValueError("Validation run not found for this patient")
    else:
        validation = db.scalar(select(ValidationRun).where(ValidationRun.scope == str(patient.id)).order_by(ValidationRun.started_at.desc()))
        if validation is None:
            validation = run_validation(db, actor.id if actor else None, patient.id)
    report = db.scalar(select(DataQualityReport).where(DataQualityReport.run_id == validation.id)) if validation else None
    issues = list(db.scalars(select(ValidationIssue).where(ValidationIssue.run_id == validation.id))) if validation else []
    if features is None:
        features = derive_patient_features(db, patient.id, actor.id if actor else None)
    if prediction_id:
        prediction = db.get(Prediction, prediction_id)
        if prediction is None or prediction.patient_id != patient.id:
            raise ValueError("Prediction not found for this patient")
    else:
        prediction = db.scalar(select(Prediction).where(Prediction.patient_id == patient.id).order_by(Prediction.created_at.desc()))
    explanation = db.scalar(select(Explanation).where(Explanation.prediction_id == prediction.id)) if prediction else None
    model = db.scalar(select(ModelVersion).where(ModelVersion.status == "trained").order_by(ModelVersion.created_at.desc()))
    evaluation = db.scalar(select(ModelEvaluation).where(ModelEvaluation.model_version_id == model.id).order_by(ModelEvaluation.created_at.desc())) if model else None
    return AgentContext(db, patient, validation, report, issues, features, prediction, explanation, model, evaluation)


def execute_agent(db: Session, code: str, request: AgentRunRequest, actor: User, orchestration_id: UUID | None = None, idempotency_key: str | None = None, context: AgentContext | None = None) -> AgentExecution:
    if code not in AGENTS:
        raise HTTPException(404, "Agent not found")
    patient = db.get(Patient, request.patient_id)
    if patient is None:
        raise HTTPException(404, "Patient not found")
    definitions = ensure_agent_definitions(db)
    db.commit()
    if idempotency_key:
        existing = db.scalar(select(AgentExecution).where(AgentExecution.idempotency_key == idempotency_key))
        if existing:
            return existing
    started = datetime.now(timezone.utc)
    tick = perf_counter()
    row = AgentExecution(agent_id=definitions[code].id, patient_id=patient.id, orchestration_run_id=orchestration_id,
                         requested_by=actor.id, idempotency_key=idempotency_key, status="RUNNING",
                         input_data=request.model_dump(mode="json"))
    db.add(row)
    db.flush()
    try:
        context = context or load_context(db, patient, actor, request.validation_run_id, request.prediction_id)
        output = AGENTS[code].execute(context)
        # Round-trip through the schema to keep agent contracts explicit.
        result = AgentResult.model_validate(output.model_dump()).model_dump(mode="json")
        row.status = result["status"]
        row.output_data = result
        for evidence in result["evidence_refs"]:
            kind, _, ref = evidence.partition(":")
            db.add(AgentEvidence(agent_execution_id=row.id, evidence_type=kind, evidence_ref=ref, details={}))
    except Exception as exc:
        db.rollback()
        row = AgentExecution(id=row.id, agent_id=definitions[code].id, patient_id=patient.id,
                             orchestration_run_id=orchestration_id, requested_by=actor.id,
                             idempotency_key=idempotency_key, status="FAILED",
                             input_data=request.model_dump(mode="json"), output_data={},
                             error_details={"error_type": type(exc).__name__, "message": "Agent execution failed."},
                             retryable=isinstance(exc, (OperationalError, TimeoutError)), attempt_count=1)
        db.add(row)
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


def _default_idempotency_key(db: Session, patient_id: UUID) -> str:
    latest = db.scalar(select(LabResult).where(LabResult.patient_id == patient_id).order_by(LabResult.observed_at.desc(), LabResult.id.desc()))
    model = db.scalar(select(ModelVersion).where(ModelVersion.status == "trained").order_by(ModelVersion.created_at.desc()))
    token = f"{patient_id}|{latest.id if latest else 'no-labs'}|{latest.observed_at if latest else ''}|{model.id if model else 'no-model'}|1.0"
    return "auto:" + sha256(token.encode()).hexdigest()


def orchestrate(db: Session, patient_id: UUID, actor: User, idempotency_key: str | None = None) -> OrchestrationRun:
    patient = db.get(Patient, patient_id)
    if patient is None:
        raise HTTPException(404, "Patient not found")
    key = idempotency_key or _default_idempotency_key(db, patient_id)
    existing = db.scalar(select(OrchestrationRun).where(OrchestrationRun.idempotency_key == key))
    if existing:
        return existing
    ensure_agent_definitions(db)
    run = OrchestrationRun(patient_id=patient_id, requested_by=actor.id, idempotency_key=key, status="RUNNING")
    db.add(run)
    db.commit()
    db.refresh(run)
    started_tick = perf_counter()
    step_order = 1
    failures = 0
    try:
        context = load_context(db, patient, actor)
        _step(db, run, step_order, "trustguard", "COMPLETED" if context.validation_run else "FAILED", [], refs=[f"validation_run:{context.validation_run.id}"] if context.validation_run else [])
        step_order += 1
        _step(db, run, step_order, "feature_engineering", "COMPLETED" if context.features else "FAILED", ["trustguard"], refs=[f"patient:{patient_id}"])
        step_order += 1

        outputs: dict[str, AgentExecution] = {}
        order = ["data_quality", "trend_shift", "feature_selection", "model_evaluation"]
        prerequisites = {"data_quality": ["trustguard"], "trend_shift": ["feature_engineering"], "feature_selection": ["feature_engineering"], "model_evaluation": []}
        for code in order:
            internal_key = "orch:" + sha256(f"{key}:{code}".encode()).hexdigest()
            execution = execute_agent(db, code, AgentRunRequest(patient_id=patient_id), actor, run.id, internal_key, context)
            outputs[code] = execution
            if execution.status == "FAILED":
                failures += 1
            _step(db, run, step_order, code, execution.status, prerequisites[code], execution=execution,
                  refs=execution.output_data.get("evidence_refs", []), duration_ms=execution.duration_ms)
            step_order += 1

        model_mapping = context.model.metadata_json.get("feature_mapping", {}) if context.model else {}
        feature_values = (context.features or {}).get("features", {})
        missing_model_features = [name for name in model_mapping if name not in feature_values or feature_values[name].get("status") != "available"]
        model_eval_execution = outputs["model_evaluation"]
        prediction_block_reason = None
        if context.model is None:
            prediction_block_reason = "No trained model is available; prediction was not called."
        elif not context.evaluation or model_eval_execution.status == "GATE_FAILED":
            prediction_block_reason = "A persisted passing model evaluation is required; prediction was not called."
        elif not model_mapping or missing_model_features:
            prediction_block_reason = "Required model features are missing, mixed-unit, or unreliable; prediction was not called."
        if prediction_block_reason:
            _step(db, run, step_order, "prediction", "SKIPPED", ["model_evaluation", "feature_selection"], prediction_block_reason)
        else:
            from app.api.v1.endpoints.intelligence import prediction as create_patient_prediction
            from app.schemas.intelligence import PredictionRequest
            prediction_result = create_patient_prediction(PredictionRequest(patient_id=patient_id), db, actor)
            context = load_context(db, patient, actor, features=context.features)
            prediction_status = prediction_result.get("status", "MODEL_NOT_TRAINED")
            _step(db, run, step_order, "prediction", "COMPLETED" if prediction_status == "PREDICTION_AVAILABLE" else "SKIPPED", ["model_evaluation", "feature_selection"], None if prediction_status == "PREDICTION_AVAILABLE" else prediction_status, refs=prediction_result.get("evidence_references", []))
        step_order += 1

        for code, dependencies in (("explanation", ["prediction"]), ("review_prioritization", ["data_quality", "trend_shift", "feature_selection", "model_evaluation", "explanation"])):
            internal_key = "orch:" + sha256(f"{key}:{code}".encode()).hexdigest()
            execution = execute_agent(db, code, AgentRunRequest(patient_id=patient_id), actor, run.id, internal_key, context)
            outputs[code] = execution
            if execution.status == "FAILED":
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
                       "human_review_required": True, "steps": [{"order": s.step_order, "code": s.step_code, "status": s.status, "reason": s.reason, "execution_id": str(s.agent_execution_id) if s.agent_execution_id else None} for s in db.scalars(select(AgentStep).where(AgentStep.orchestration_run_id == run.id).order_by(AgentStep.step_order))],
                       "agent_execution_ids": {code: str(execution.id) for code, execution in outputs.items()},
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
        run.summary = {"status": "FAILED", "error_type": type(exc).__name__, "message": "Orchestration failed before completion; inspect persisted steps."}
    run.completed_at = datetime.now(timezone.utc)
    run.duration_ms = max(0, int((perf_counter() - started_tick) * 1000))
    write_audit(db, actor=actor, action="orchestration.run", entity_type="orchestration_run", entity_id=run.id,
                metadata={"status": run.status, "duration_ms": run.duration_ms, "human_review_required": True})
    db.commit()
    db.refresh(run)
    return run

"""Honest data and model monitoring over persisted project records."""

from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from math import isfinite
import json
from statistics import mean
from uuid import UUID

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import require_roles
from app.core.config import get_settings
from app.core.database import get_db
from app.models.enums import UserRole
from app.models.lab_result import LabResult
from app.models.patient import Patient
from app.models.intelligence import (DatasetVersion, FeatureDefinition, ModelEvaluation, ModelVersion, PatientFeature, Prediction,
                               ValidationIssue, ValidationRun)
from app.models.governance import DriftEvent
from app.models.user import User
from app.schemas.governance import DriftCheckRequest
from app.services.audit import write_audit
from app.services.lab_validation import normalize_test_name

router = APIRouter(prefix="/monitoring", tags=["Monitoring"])
ANALYTICS_ROLES = (UserRole.ADMIN, UserRole.DATA_ANALYST)
DATA_ROLES = (UserRole.ADMIN, UserRole.DATA_ANALYST, UserRole.CLINICAL_REVIEWER)


def _utc(value):
    return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


def _latest_feature_rows(db: Session) -> list[PatientFeature]:
    rows = list(db.scalars(select(PatientFeature).order_by(PatientFeature.calculated_at.desc(), PatientFeature.id.desc())))
    seen: set[tuple[UUID, str]] = set()
    latest = []
    for row in rows:
        key = (row.patient_id, row.feature_name)
        if key not in seen:
            seen.add(key)
            latest.append(row)
    return latest


@router.get("/data")
def data_monitoring(db: Session = Depends(get_db), _: User = Depends(require_roles(*DATA_ROLES))):
    settings = get_settings()
    patient_ids = list(db.scalars(select(Patient.id)))
    patient_count = len(patient_ids)
    lab_rows = list(db.scalars(select(LabResult)))
    patients_with_labs = {row.patient_id for row in lab_rows}
    tests = sorted({row.test_name for row in lab_rows})
    by_patient: dict[UUID, set[str]] = {}
    latest_observed: dict[UUID, datetime] = {}
    for row in lab_rows:
        by_patient.setdefault(row.patient_id, set()).add(row.test_name)
        observed = row.observed_at.replace(tzinfo=timezone.utc) if row.observed_at.tzinfo is None else row.observed_at.astimezone(timezone.utc)
        if row.patient_id not in latest_observed or observed > latest_observed[row.patient_id]:
            latest_observed[row.patient_id] = observed
    required = []
    for name in settings.trustguard_required_lab_tests:
        try:
            required.append(normalize_test_name(name))
        except ValueError:
            required.append(name.strip())
    missing_counts = {name: sum(name not in by_patient.get(patient_id, set()) for patient_id in patient_ids)
                      for name in required}
    now = datetime.now(timezone.utc)
    ages = [(now - timestamp).total_seconds() / 86400 for timestamp in latest_observed.values()]
    unit_failure_count = db.scalar(select(func.count()).select_from(ValidationIssue).where(
        ValidationIssue.category == "data_entry", func.lower(ValidationIssue.message).like("%unit%"))) or 0
    runs = list(db.scalars(select(ValidationRun).order_by(ValidationRun.started_at.desc()).limit(100)))
    feature_rows = _latest_feature_rows(db)
    feature_groups: dict[str, list[float]] = {}
    feature_missing: Counter[str] = Counter()
    for row in feature_rows:
        if row.status.casefold() == "available" and row.value is not None and isfinite(float(row.value)):
            feature_groups.setdefault(row.feature_name, []).append(float(row.value))
        else:
            feature_missing[row.feature_name] += 1
    feature_names = set(feature_groups) | set(feature_missing) | set(db.scalars(select(FeatureDefinition.name)))
    feature_counts = Counter(row.feature_name for row in feature_rows)
    distributions = {}
    for name in sorted(feature_names):
        values = feature_groups.get(name, [])
        distributions[name] = {"n": len(values),
                               "missing_or_unavailable": feature_missing[name] + max(0, patient_count - feature_counts[name]),
                               "minimum": min(values) if values else None,
                               "mean": mean(values) if values else None,
                               "maximum": max(values) if values else None,
                               "reference_comparison": "NOT_RUN"}
    return {
        "status": "AVAILABLE" if patient_count or lab_rows else "NO_DATA",
        "patients": {"total": patient_count, "with_laboratory_data": len(patients_with_labs),
                     "without_laboratory_data": patient_count - len(patients_with_labs)},
        "laboratory_data": {"total_observations": len(lab_rows), "observed_test_names": tests,
                            "missing_required_analyte_rates": ({name: {"missing_patients": count,
                                                                       "denominator": patient_count,
                                                                       "rate": count / patient_count if patient_count else None}
                                                               for name, count in missing_counts.items()} if required else None),
                            "missing_required_analyte_status": "CONFIGURED" if required else "NOT_CONFIGURED",
                            "unit_validation_failures_recorded": unit_failure_count},
        "freshness": {"status": "NOT_CONFIGURED" if settings.data_freshness_days is None else "NO_OBSERVATIONS" if not ages else "MEASURED",
                      "configured_max_age_days": settings.data_freshness_days,
                      "patients_with_timestamped_labs": len(ages),
                      "mean_latest_observation_age_days": mean(ages) if ages else None,
                      "maximum_latest_observation_age_days": max(ages) if ages else None,
                      "stale_patients": (sum(age > settings.data_freshness_days for age in ages)
                                         if settings.data_freshness_days is not None else None)},
        "data_quality_trends": [{"run_id": str(row.id), "scope": "dataset" if row.scope.startswith("dataset:") else "all" if row.scope == "all" else "patient", "started_at": _utc(row.started_at),
                                 "validation_status": row.validation_status, "records_checked": row.records_checked,
                                 "issues_found": row.issues_found, "quality_score": row.data_quality_score,
                                 "freshness_status": row.freshness_status} for row in reversed(runs)],
        "latest_feature_distributions": distributions,
        "feature_distribution_comparison": "No reference comparison is inferred; use POST /monitoring/drift-check with a documented dataset reference.",
    }


@router.get("/models")
def model_monitoring(db: Session = Depends(get_db), _: User = Depends(require_roles(*ANALYTICS_ROLES))):
    models = list(db.scalars(select(ModelVersion).order_by(ModelVersion.created_at.desc()).limit(100)))
    evaluations = list(db.scalars(select(ModelEvaluation).order_by(ModelEvaluation.created_at.desc()).limit(100)))
    predictions = list(db.scalars(select(Prediction).order_by(Prediction.created_at.desc()).limit(1000)))
    status_counts = Counter(row.status for row in predictions)
    label_counts = Counter(str(row.result.get("predicted_label")) for row in predictions
                           if row.result.get("predicted_label") is not None)
    calibration_evaluations = []
    subgroup_evaluations = []
    for row in evaluations:
        calibration = {key: row.metrics[key] for key in ("brier_score", "calibration_error", "expected_calibration_error")
                       if key in row.metrics and isinstance(row.metrics[key], (int, float))}
        if calibration:
            calibration_evaluations.append({"evaluation_id": str(row.id), "model_version_id": str(row.model_version_id),
                                            "metrics": calibration, "created_at": _utc(row.created_at)})
        subgroup_evaluations.append({"evaluation_id": str(row.id), "model_version_id": str(row.model_version_id),
                                     "status": row.metrics.get("subgroup_evaluation", {}).get("status", "AVAILABLE"),
                                     "groups": row.metrics.get("subgroup_evaluation", {})})
    return {
        "status": "AVAILABLE" if models or predictions else "NO_MODEL_OR_PREDICTION_RECORDS",
        "model_versions": [{"id": str(row.id), "dataset_version_id": str(row.dataset_version_id) if row.dataset_version_id else None,
                            "algorithm": row.algorithm, "version": row.version, "status": row.status,
                            "created_at": _utc(row.created_at), "metadata": row.metadata_json} for row in models],
        "evaluation_history": [{"id": str(row.id), "model_version_id": str(row.model_version_id),
                                 "metrics": row.metrics, "split_config": row.split_config,
                                 "created_at": _utc(row.created_at)} for row in evaluations],
        "prediction_distribution": {"total_in_recent_window": len(predictions), "by_status": dict(status_counts),
                                    "by_predicted_label": dict(label_counts),
                                    "note": "Counts describe persisted prediction records and are not an evaluation of clinical performance."},
        "calibration_monitoring": {"status": "AVAILABLE" if calibration_evaluations else "UNAVAILABLE",
                                   "evaluations": calibration_evaluations,
                                   "reason": None if calibration_evaluations else "No persisted calibration metrics were found."},
        "subgroup_evaluation": {"status": "AVAILABLE" if any(
                                    item["status"] == "AVAILABLE" or isinstance(item["groups"], dict) and
                                    any(isinstance(value, dict) and value.get("status") == "available"
                                        for value in item["groups"].values())
                                    for item in subgroup_evaluations) else "NOT_CONFIGURED" if evaluations else "UNAVAILABLE",
                                "evaluations": subgroup_evaluations},
        "drift_events": [{"id": str(row.id), "feature_name": row.feature_name, "method": row.method,
                          "status": row.status, "reference_count": row.reference_count,
                          "current_count": row.current_count, "statistic": row.statistic,
                          "p_value": row.p_value, "created_at": _utc(row.created_at),
                          "details": row.details} for row in db.scalars(select(DriftEvent).order_by(DriftEvent.created_at.desc()).limit(100))],
        "degradation_claim": "No model degradation is asserted by these summaries.",
    }


@router.post("/drift-check", status_code=201)
def compare_feature_distribution(details: DriftCheckRequest, db: Session = Depends(get_db),
                                 actor: User = Depends(require_roles(*ANALYTICS_ROLES))):
    dataset = db.get(DatasetVersion, details.dataset_version_id)
    if dataset is None:
        raise HTTPException(404, "Dataset version not found")
    mapping = (dataset.config or {}).get("feature_mapping", {})
    source_column = mapping.get(details.feature_name)
    storage_path = (dataset.config or {}).get("storage_path")
    if not source_column or not storage_path:
        raise HTTPException(409, "The selected dataset has no stored reference column for this feature")
    data_root = Path(get_settings().data_directory).expanduser().resolve()
    expected_root = (data_root / "datasets").resolve()
    path = Path(storage_path).expanduser().resolve()
    if not path.is_relative_to(expected_root) or not path.is_file():
        raise HTTPException(409, "The stored dataset reference is unavailable")
    try:
        frame = pd.read_csv(path, usecols=[source_column])
        reference_values = pd.to_numeric(frame[source_column], errors="coerce").dropna().astype(float).tolist()
    except (OSError, ValueError, KeyError, pd.errors.ParserError) as exc:
        raise HTTPException(409, "The dataset reference column could not be read as numeric data") from exc
    reference_values = [value for value in reference_values if isfinite(value)]
    all_features = _latest_feature_rows(db)
    matching = [row for row in all_features if row.feature_name == details.feature_name]
    current_values = [float(row.value) for row in matching if row.status.casefold() == "available" and row.value is not None and isfinite(float(row.value))]
    if len(reference_values) < 5 or len(current_values) < 5:
        raise HTTPException(409, detail={"status": "INSUFFICIENT_DATA", "reference_count": len(reference_values),
                                         "current_count": len(current_values),
                                         "minimum_sample_count": 5,
                                         "message": "At least five numeric observations are required on both sides of the comparison."})
    try:
        from scipy.stats import ks_2samp
    except ImportError as exc:
        raise HTTPException(503, "Statistical comparison support is unavailable") from exc
    result = ks_2samp(reference_values, current_values, method="auto")
    latest_feature_time = max(row.calculated_at for row in matching)
    reference_digest = sha256(path.read_bytes()).hexdigest()
    current_digest = sha256(json.dumps(sorted(current_values), allow_nan=False).encode()).hexdigest()
    comparison_key = sha256((f"{dataset.id}|{source_column}|{reference_digest}|{current_digest}|{details.feature_name}|"
                             f"{details.model_version_id}|{latest_feature_time.isoformat()}|{details.alpha}").encode()).hexdigest()
    existing = db.scalar(select(DriftEvent).where(DriftEvent.comparison_key == comparison_key))
    if existing:
        return _drift_json(existing)
    model = db.get(ModelVersion, details.model_version_id) if details.model_version_id else None
    if details.model_version_id and model is None:
        raise HTTPException(404, "Model version not found")
    is_shift = float(result.pvalue) < details.alpha
    event = DriftEvent(
        comparison_key=comparison_key, model_version_id=model.id if model else None,
        dataset_version_id=dataset.id, feature_name=details.feature_name,
        method="two_sample Kolmogorov-Smirnov test", status="DISTRIBUTION_SHIFT_DETECTED" if is_shift else "NO_DISTRIBUTION_SHIFT_DETECTED",
        reference_count=len(reference_values), current_count=len(current_values),
        statistic=float(result.statistic), p_value=float(result.pvalue), alpha=details.alpha,
        compared_by=actor.id,
        details={"reference": "dataset_version", "dataset_version_id": str(dataset.id),
                 "current": "latest persisted patient features", "feature_name": details.feature_name,
                 "minimum_sample_count": 5, "reference_column": source_column,
                 "reference_sha256": reference_digest,
                 "current_latest_calculated_at": _utc(latest_feature_time).isoformat(),
                 "excluded_nonfinite_values": True,
                 "limitations": "Manual single-feature test; small samples have limited power. Repeated testing is not multiplicity-adjusted. No continuous production monitoring is configured.",
                 "interpretation": "Statistical distribution comparison only; it does not establish model degradation or clinical impact."},
    )
    db.add(event)
    try:
        db.flush()
    except IntegrityError:
        # Concurrent identical comparisons share the persisted result and one audit event.
        db.rollback()
        existing = db.scalar(select(DriftEvent).where(DriftEvent.comparison_key == comparison_key))
        if existing is not None:
            return _drift_json(existing)
        raise
    write_audit(db, actor=actor, action="monitoring.distribution_compared", entity_type="drift_event",
                entity_id=event.id, metadata={"feature_name": event.feature_name, "status": event.status,
                                              "reference_count": event.reference_count, "current_count": event.current_count,
                                              "method": event.method})
    db.commit()
    db.refresh(event)
    return _drift_json(event)


def _drift_json(row: DriftEvent) -> dict:
    return {"id": str(row.id), "feature_name": row.feature_name, "method": row.method,
            "status": row.status, "reference_count": row.reference_count, "current_count": row.current_count,
            "statistic": row.statistic, "p_value": row.p_value, "alpha": row.alpha,
            "created_at": _utc(row.created_at), "details": row.details,
            "model_degradation": "NOT_ASSESSED"}


@router.get("/drift-events")
def list_drift_events(offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200),
                      db: Session = Depends(get_db), _: User = Depends(require_roles(*ANALYTICS_ROLES))):
    rows = db.scalars(select(DriftEvent).order_by(DriftEvent.created_at.desc()).offset(offset).limit(limit))
    return [_drift_json(row) for row in rows]


@router.get("/audit-logs")
def audit_log_history(action: str | None = Query(None, max_length=100),
                      entity_type: str | None = Query(None, max_length=100),
                      actor_id: UUID | None = None, correlation_id: str | None = Query(None, max_length=100),
                      since: datetime | None = None, until: datetime | None = None,
                      offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500),
                      db: Session = Depends(get_db), actor: User = Depends(require_roles(UserRole.ADMIN))):
    from app.models.audit_log import AuditLog
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc()).offset(offset).limit(limit)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    if correlation_id:
        stmt = stmt.where(AuditLog.correlation_id == correlation_id)
    if since:
        stmt = stmt.where(AuditLog.created_at >= since)
    if until:
        stmt = stmt.where(AuditLog.created_at <= until)
    return [{"id": str(row.id), "actor_name": db.get(User, row.actor_id).full_name if row.actor_id and db.get(User, row.actor_id) else None, "actor_id": str(row.actor_id) if row.actor_id else None,
             "action": row.action, "entity_type": row.entity_type, "entity_id": row.entity_id,
             "correlation_id": row.correlation_id, "metadata": row.metadata_json,
             "created_at": _utc(row.created_at)} for row in db.scalars(stmt)]

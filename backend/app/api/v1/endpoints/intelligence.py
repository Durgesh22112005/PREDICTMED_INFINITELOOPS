"""TrustGuard, CKD feature, dataset, training, prediction, and explanation APIs."""

from datetime import datetime, timezone
from uuid import UUID

import json
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pandas as pd
import numpy as np
from hashlib import sha256
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import String, cast, or_, and_, func, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import require_roles
from app.core.config import get_settings
from app.core.database import get_db
from app.models.enums import UserRole
from app.models.lab_result import LabResult
from app.models.patient import Patient
from app.models.patient_assignment import PatientAssignment
from app.models.intelligence import (DataQualityReport, DatasetVersion, Explanation, ModelVersion, ModelDeployment, ModelEvaluation, Prediction, PredictionEvidence, QuarantinedRecord, ValidationIssue, ValidationRun)
from app.models.user import User
from app.schemas.intelligence import (DatasetCreate, DatasetImportRead, DatasetRead, ModelTrainRequest, ModelApproval, ObservationCorrection, PredictionRequest, QuarantineCorrectionRead, QuarantineRead, ValidationIssueRead, ValidationRunRead)
from app.services.intelligence import derive_patient_features, FEATURE_VERSION
from app.services.model_deployment import approved_model
from app.services.explainability import ExplanationUnavailable, explain_prediction, global_importance
from app.schemas.common import as_utc
from app.services.lab_validation import normalize_test_name, parse_observed_at, parse_positive_decimal, validate_unit
from app.services.dataset_validation import DatasetValidationError, validate_mapping, managed_dataset_path, managed_model_path
from app.services.ml_training import TrainingUnavailable, train_verified_dataset
from app.services.trustguard import revalidate, run_validation
from app.services.audit import write_audit
from app.services.patients import ensure_patient_access

router = APIRouter(tags=["TrustGuard and CKD intelligence"])
# Patient-level timelines, features, predictions, and explanations are limited to clinical roles.
REVIEW_ROLES = (UserRole.ADMIN, UserRole.CLINICAL_REVIEWER, UserRole.CARE_MANAGER)
DATA_ROLES = (UserRole.ADMIN, UserRole.CLINICAL_REVIEWER, UserRole.DATA_ANALYST)
ADMIN_DATA_ROLES = (UserRole.ADMIN, UserRole.DATA_ANALYST)


@router.post("/trustguard/validate", response_model=ValidationRunRead, status_code=201)
def validate_data(patient_id: UUID | None = None, db: Session = Depends(get_db), actor: User = Depends(require_roles(*DATA_ROLES))):
    if patient_id:
        ensure_patient_access(db, actor, patient_id)
    elif actor.role != UserRole.ADMIN:
        raise HTTPException(403, "Select an assigned patient for validation")
    return run_validation(db, actor.id, patient_id)


@router.get("/trustguard/runs", response_model=list[ValidationRunRead])
def validation_runs(db: Session = Depends(get_db), actor: User = Depends(require_roles(*DATA_ROLES))):
    query = select(ValidationRun).order_by(ValidationRun.started_at.desc()).limit(100)
    if actor.role != UserRole.ADMIN:
        assigned = select(func.replace(cast(PatientAssignment.patient_id, String), "-", "")).where(PatientAssignment.user_id == actor.id, PatientAssignment.is_active.is_(True))
        query = query.where(or_(func.replace(ValidationRun.scope, "-", "").in_(assigned), and_(ValidationRun.scope.like("dataset:%"), ValidationRun.created_by == actor.id)))
    return list(db.scalars(query))


@router.get("/trustguard/reports", response_model=list[dict])
def quality_reports(db: Session = Depends(get_db), actor: User = Depends(require_roles(*DATA_ROLES))):
    query = select(DataQualityReport).join(ValidationRun, ValidationRun.id == DataQualityReport.run_id).order_by(DataQualityReport.created_at.desc()).limit(100)
    if actor.role != UserRole.ADMIN:
        assigned = select(func.replace(cast(PatientAssignment.patient_id, String), "-", "")).where(PatientAssignment.user_id == actor.id, PatientAssignment.is_active.is_(True))
        query = query.where(or_(func.replace(ValidationRun.scope, "-", "").in_(assigned), and_(ValidationRun.scope.like("dataset:%"), ValidationRun.created_by == actor.id)))
    reports = list(db.scalars(query))
    return [{"id": str(x.id), "run_id": str(x.run_id), "summary": x.summary, "created_at": as_utc(x.created_at)} for x in reports]


@router.get("/trustguard/issues", response_model=list[ValidationIssueRead])
def validation_issues(status_filter: str | None = None, db: Session = Depends(get_db), actor: User = Depends(require_roles(*DATA_ROLES))):
    stmt = select(ValidationIssue).join(ValidationRun, ValidationRun.id == ValidationIssue.run_id).order_by(ValidationIssue.created_at.desc()).limit(500)
    if status_filter:
        stmt = stmt.where(ValidationIssue.status == status_filter)
    if actor.role != UserRole.ADMIN:
        assigned = select(func.replace(cast(PatientAssignment.patient_id, String), "-", "")).where(PatientAssignment.user_id == actor.id, PatientAssignment.is_active.is_(True))
        stmt = stmt.where(func.replace(ValidationRun.scope, "-", "").in_(assigned))
    return list(db.scalars(stmt))


@router.get("/trustguard/quarantine", response_model=list[QuarantineRead])
def quarantined_records(db: Session = Depends(get_db), actor: User = Depends(require_roles(*DATA_ROLES))):
    stmt = select(QuarantinedRecord).join(LabResult, LabResult.id == QuarantinedRecord.lab_result_id).order_by(QuarantinedRecord.created_at.desc()).limit(500)
    if actor.role != UserRole.ADMIN:
        assigned = select(PatientAssignment.patient_id).where(PatientAssignment.user_id == actor.id, PatientAssignment.is_active.is_(True))
        stmt = stmt.where(LabResult.patient_id.in_(assigned))
    return list(db.scalars(stmt))


@router.post("/trustguard/quarantine/{record_id}/revalidate", response_model=QuarantineRead)
def revalidate_record(record_id: UUID, db: Session = Depends(get_db), actor: User = Depends(require_roles(*DATA_ROLES))):
    item = db.get(QuarantinedRecord, record_id)
    if item is None:
        raise HTTPException(404, "Quarantined record not found")
    row = db.get(LabResult, item.lab_result_id)
    if row is None:
        raise HTTPException(404, "Original observation not found")
    ensure_patient_access(db, actor, row.patient_id)
    result = revalidate(db, item)
    write_audit(db, actor=actor, action="trustguard.record_revalidated", entity_type="quarantined_record", entity_id=result.id, metadata={"status": result.status})
    db.commit()
    return result


@router.post("/trustguard/quarantine/{record_id}/correct", response_model=QuarantineCorrectionRead)
def correct_quarantined_record(record_id: UUID, details: ObservationCorrection, db: Session = Depends(get_db), actor: User = Depends(require_roles(*DATA_ROLES))):
    item = db.get(QuarantinedRecord, record_id)
    if item is None:
        raise HTTPException(404, "Quarantined record not found")
    row = db.get(LabResult, item.lab_result_id)
    if row is None:
        raise HTTPException(404, "Original observation not found")
    ensure_patient_access(db, actor, row.patient_id)
    try:
        name = normalize_test_name(details.test_name)
        value = parse_positive_decimal(details.test_value)
        validate_unit(name, details.unit)
        observed_at = parse_observed_at(details.observed_at)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    provenance = dict(item.correction_provenance or {})
    history = list(provenance.get("corrections", []))
    history.append({"corrected_by": str(actor.id), "corrected_at": datetime.now(timezone.utc).isoformat(), "before": {"test_name": row.test_name, "test_value": str(row.test_value), "unit": row.unit, "observed_at": as_utc(row.observed_at).isoformat()}, "after": {"test_name": name, "test_value": str(value), "unit": details.unit, "observed_at": observed_at.isoformat()}})
    item.correction_provenance = {"corrections": history, "source_values_preserved": True}
    item.corrected_by = actor.id
    row.test_name, row.test_value, row.unit, row.observed_at = name, value, details.unit, observed_at
    write_audit(db, actor=actor, action="trustguard.record_corrected", entity_type="quarantined_record", entity_id=item.id,
                metadata={"lab_result_id": str(row.id), "correction_count": len(history)})
    db.flush()
    item = revalidate(db, item)
    return item


@router.get("/intelligence/patients/{patient_id}/timeline")
def patient_timeline(patient_id: UUID, db: Session = Depends(get_db), actor: User = Depends(require_roles(*REVIEW_ROLES))):
    ensure_patient_access(db, actor, patient_id)
    rows = db.scalars(select(LabResult).where(LabResult.patient_id == patient_id).order_by(LabResult.observed_at)).all()
    blocked = set(db.scalars(select(QuarantinedRecord.lab_result_id).where(QuarantinedRecord.status != "released_after_revalidation")))
    return [{"eligible_for_features": x.id not in blocked, "id": str(x.id), "test_name": x.test_name, "value": str(x.test_value), "unit": x.unit, "observed_at": as_utc(x.observed_at), "source": x.source, "data_source_id": str(x.data_source_id) if x.data_source_id else None, "ingestion_batch_id": str(x.ingestion_batch_id) if x.ingestion_batch_id else None} for x in rows]


@router.post("/intelligence/patients/{patient_id}/features")
def patient_features(patient_id: UUID, db: Session = Depends(get_db), actor: User = Depends(require_roles(*REVIEW_ROLES))):
    ensure_patient_access(db, actor, patient_id)
    try:
        return derive_patient_features(db, patient_id, actor.id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/ml/datasets", response_model=DatasetRead, status_code=201)
def create_dataset(details: DatasetCreate, db: Session = Depends(get_db), actor: User = Depends(require_roles(*ADMIN_DATA_ROLES))):
    exists = db.scalar(select(DatasetVersion.id).where(DatasetVersion.name == details.name, DatasetVersion.version == details.version))
    if exists:
        raise HTTPException(409, "Dataset name and version already exist")
    item = DatasetVersion(name=details.name, version=details.version, config=details.config,
                          label_definition=details.label_definition, horizon_days=details.horizon_days,
                          label_verification_status=details.label_verification_status,
                          status="not_configured",
                          created_by=actor.id)
    try:
        db.add(item)
        db.flush()
        write_audit(db, actor=actor, action="ml.dataset_created", entity_type="dataset_version", entity_id=item.id,
                    metadata={"status": item.status, "label_verification_status": item.label_verification_status})
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Dataset name and version already exist") from exc
    db.refresh(item)
    return item


@router.get("/ml/datasets", response_model=list[DatasetRead])
def list_datasets(db: Session = Depends(get_db), _: User = Depends(require_roles(*ADMIN_DATA_ROLES))):
    return list(db.scalars(select(DatasetVersion).order_by(DatasetVersion.created_at.desc()).limit(100)))


@router.post("/ml/datasets/import", response_model=DatasetImportRead, status_code=201)
def import_dataset_csv(
    file: UploadFile = File(...), name: str = Form(...), version: str = Form(...),
    feature_mapping: str = Form(...), target_label: str = Form(...), label_definition: str = Form(...),
    horizon_days: int = Form(..., ge=1, le=3650), label_verification_status: str = Form("unverified"),
    patient_group_column: str | None = Form(None), time_column: str | None = Form(None),
    subgroup_column: str | None = Form(None),
    db: Session = Depends(get_db), actor: User = Depends(require_roles(*ADMIN_DATA_ROLES)),
):
    name, version, label_definition = name.strip(), version.strip(), label_definition.strip()
    if not name or len(name) > 150 or not version or len(version) > 40 or not label_definition or len(label_definition) > 2000:
        raise HTTPException(422, "Dataset name, version and outcome definition must be meaningful and within supported lengths")
    if db.scalar(select(DatasetVersion.id).where(DatasetVersion.name == name, DatasetVersion.version == version)):
        raise HTTPException(409, "Dataset name and version already exist")
    if not (file.filename or "").casefold().endswith(".csv"):
        raise HTTPException(422, "Upload must be a .csv file")
    if label_verification_status.casefold() not in {"verified", "unverified"}:
        raise HTTPException(422, "label_verification_status must be verified or unverified")
    max_bytes = get_settings().max_csv_upload_bytes
    content = file.file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise HTTPException(413, f"Dataset CSV exceeds the {max_bytes}-byte upload limit")
    try:
        frame = pd.read_csv(BytesIO(content), dtype=str, keep_default_na=False, nrows=1_000_001)
    except (UnicodeDecodeError, pd.errors.EmptyDataError, pd.errors.ParserError, ValueError) as exc:
        raise HTTPException(422, "Dataset CSV must be valid UTF-8 with a header") from exc
    if len(frame) > 1_000_000:
        raise HTTPException(413, "Dataset CSV exceeds 1,000,000 rows")
    try:
        mapping = json.loads(feature_mapping)
    except json.JSONDecodeError as exc:
        raise HTTPException(422, "feature_mapping must be a JSON object mapping feature names to CSV columns") from exc
    if not isinstance(mapping, dict) or not mapping or not all(isinstance(k, str) and isinstance(v, str) for k, v in mapping.items()):
        raise HTTPException(422, "feature_mapping must be a non-empty JSON object")
    try:
        validate_mapping(mapping, target_label, patient_group_column, time_column)
    except DatasetValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    required = set(mapping.values()) | {target_label}
    if patient_group_column:
        required.add(patient_group_column)
    if time_column:
        required.add(time_column)
    if subgroup_column:
        required.add(subgroup_column)
    missing_columns = sorted(required - set(frame.columns))
    missing_labels = int((frame[target_label].astype(str).str.strip() == "").sum()) if target_label in frame.columns else None
    invalid_features: dict[str, int] = {}
    for feature, column in mapping.items():
        if column in frame:
            converted = pd.to_numeric(frame[column], errors="coerce")
            invalid_features[feature] = int((~np.isfinite(converted)).sum())
    time_valid = None
    if time_column and time_column in frame:
        time_valid = int(pd.to_datetime(frame[time_column], errors="coerce", utc=True).notna().sum())
    invalid_numeric_total = sum(invalid_features.values())
    valid_time_count = time_valid if time_valid is not None else None
    split_column_valid = False
    if patient_group_column and patient_group_column in frame.columns:
        split_column_valid = bool(frame[patient_group_column].astype(str).str.strip().ne("").all())
    elif time_column and time_column in frame.columns:
        split_column_valid = valid_time_count == len(frame)
    quality = {"rows": int(len(frame)), "columns": list(frame.columns), "missing_columns": missing_columns,
               "missing_labels": missing_labels, "invalid_numeric_feature_counts": invalid_features,
               "valid_timestamps": time_valid, "split_column_configured": bool(patient_group_column or time_column),
               "label_verification_status": label_verification_status,
               "ready_for_training": not missing_columns and missing_labels == 0 and invalid_numeric_total == 0 and bool(patient_group_column or time_column) and split_column_valid and (valid_time_count in (None, len(frame)))}
    data_root = Path(get_settings().data_directory).expanduser().resolve()
    dataset_dir = data_root / "datasets"
    dataset_dir.mkdir(parents=True, exist_ok=True)
    stored_file = dataset_dir / f"{uuid4()}.csv"
    with stored_file.open("wb") as destination:
        destination.write(content)
    config = {"storage_path": str(stored_file), "feature_mapping": mapping, "target_label": target_label,
              "patient_group_column": patient_group_column, "time_column": time_column, "subgroup_column": subgroup_column, "source_sha256": sha256(content).hexdigest()}
    ready = quality["ready_for_training"] and label_verification_status.casefold() == "verified"
    item = DatasetVersion(name=name, version=version, config=config, label_definition=label_definition,
                          horizon_days=horizon_days, label_verification_status=label_verification_status,
                          status="configured" if ready else "not_configured", created_by=actor.id)
    try:
        db.add(item)
        db.flush()
        run = ValidationRun(
            scope=f"dataset:{item.id}", status="completed",
            created_by=actor.id,
            validation_status="PASSED" if quality["ready_for_training"] else "FAILED",
            records_checked=int(len(frame)),
            issues_found=len(missing_columns) + (missing_labels or 0) + invalid_numeric_total,
            data_quality_score=None if len(frame) == 0 else round(100 * max(0, 1 - ((missing_labels or 0) + invalid_numeric_total) / len(frame)), 2),
            missing_data_summary={"missing_labels": missing_labels, "missing_columns": missing_columns, "invalid_numeric_feature_counts": invalid_features},
            duplicate_summary={}, unit_validation_summary={}, freshness_status="NOT_APPLICABLE",
        )
        db.add(run)
        db.flush()
        db.add(DataQualityReport(run_id=run.id, summary={"dataset_version_id": str(item.id), **quality}))
        write_audit(db, actor=actor, action="ml.dataset_imported", entity_type="dataset_version", entity_id=item.id,
                    metadata={"status": item.status, "records_imported": int(len(frame)),
                              "ready_for_training": bool(quality["ready_for_training"]),
                              "invalid_numeric_feature_count": invalid_numeric_total,
                              "missing_label_count": missing_labels})
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        stored_file.unlink(missing_ok=True)
        raise HTTPException(409, "Dataset name and version already exist") from exc
    except Exception:
        db.rollback()
        stored_file.unlink(missing_ok=True)
        raise
    db.refresh(item)
    return {"id": item.id, "name": item.name, "version": item.version, "config": item.config,
            "label_definition": item.label_definition, "horizon_days": item.horizon_days,
            "label_verification_status": item.label_verification_status, "status": item.status,
            "created_at": as_utc(item.created_at), "quality_report": quality}


@router.post("/ml/train")
def train_model(details: ModelTrainRequest, db: Session = Depends(get_db), actor: User = Depends(require_roles(*ADMIN_DATA_ROLES))):
    dataset = db.get(DatasetVersion, details.dataset_version_id) if details.dataset_version_id else None
    if dataset is None:
        reason = "No dataset version was selected; no verified labeled deterioration dataset is configured."
        response_status = "DATASET_NOT_CONFIGURED"
    elif not dataset.label_definition or not dataset.horizon_days or dataset.label_verification_status.casefold() != "verified":
        reason = "A documented outcome label, prediction horizon, and verified labels are required."
        response_status = "DATASET_NOT_CONFIGURED"
    else:
        try:
            if details.algorithm == "compare":
                comparison = [train_verified_dataset(db, dataset, algorithm) for algorithm in ("logistic_regression", "random_forest")]
                response = {"status": "TRAINED", "comparison": comparison}
                write_audit(db, actor=actor, action="ml.model_comparison", entity_type="dataset_version", entity_id=dataset.id, metadata={"algorithms": [x["algorithm"] for x in comparison]})
                db.commit()
                return response
            response = train_verified_dataset(db, dataset, details.algorithm)
            write_audit(db, actor=actor, action="ml.model_trained", entity_type="model_version", entity_id=response["model_version_id"], metadata={"dataset_version_id": str(dataset.id), "algorithm": details.algorithm})
            db.commit()
            return response
        except TrainingUnavailable as exc:
            reason = str(exc)
            response_status = exc.status_code
    db.add(ModelVersion(dataset_version_id=dataset.id if dataset else None, algorithm=details.algorithm,
                        version="untrained", status="MODEL_NOT_TRAINED", metadata_json={"reason": reason}))
    write_audit(db, actor=actor, action="ml.training_unavailable", entity_type="dataset_version", entity_id=dataset.id if dataset else "none", metadata={"status": response_status, "algorithm": details.algorithm})
    db.commit()
    return {"status": response_status, "model_status": "MODEL_NOT_TRAINED", "algorithm": details.algorithm, "metrics": None, "reason": reason}


@router.get("/ml/models")
def model_history(db: Session = Depends(get_db), _: User = Depends(require_roles(*ADMIN_DATA_ROLES))):
    items = db.scalars(select(ModelVersion).order_by(ModelVersion.created_at.desc()).limit(100)).all()
    return [{"id": str(x.id), "algorithm": x.algorithm, "version": x.version, "status": x.status, "metadata": x.metadata_json, "created_at": as_utc(x.created_at)} for x in items]


@router.get("/ml/evaluations")
def evaluation_history(db: Session = Depends(get_db), _: User = Depends(require_roles(*ADMIN_DATA_ROLES))):
    from app.models.intelligence import ModelEvaluation
    items = db.scalars(select(ModelEvaluation).order_by(ModelEvaluation.created_at.desc()).limit(100)).all()
    return [{"id": str(x.id), "model_version_id": str(x.model_version_id), "metrics": x.metrics, "split_config": x.split_config, "created_at": as_utc(x.created_at)} for x in items]


@router.get("/ml/models/{model_version_id}/explanation")
def global_model_explanation(model_version_id: UUID, db: Session = Depends(get_db), _: User = Depends(require_roles(*ADMIN_DATA_ROLES))):
    model = db.get(ModelVersion, model_version_id)
    if model is None:
        raise HTTPException(404, "Model version not found")
    try:
        return global_importance(db, model)
    except ExplanationUnavailable as exc:
        return {"status": "EXPLANATION_UNAVAILABLE", "model_version_id": str(model.id), "reason": str(exc)}



@router.get("/trustguard/patient-scopes")
def patient_scopes(db: Session = Depends(get_db), actor: User = Depends(require_roles(*DATA_ROLES))):
    query = select(Patient.id, Patient.patient_reference).order_by(Patient.patient_reference)
    if actor.role != UserRole.ADMIN:
        query = query.join(PatientAssignment, PatientAssignment.patient_id == Patient.id).where(PatientAssignment.user_id == actor.id, PatientAssignment.is_active.is_(True))
    return [{"id": str(row.id), "patient_reference": row.patient_reference} for row in db.execute(query)]


@router.get("/ml/model-approval")
def model_approval_queue(db: Session = Depends(get_db), actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.CLINICAL_REVIEWER, UserRole.DATA_ANALYST))):
    active = approved_model(db)
    items = []
    for model in db.scalars(select(ModelVersion).where(ModelVersion.status == "trained").order_by(ModelVersion.created_at.desc())):
        dataset = db.get(DatasetVersion, model.dataset_version_id)
        evaluation = db.scalar(select(ModelEvaluation).where(ModelEvaluation.model_version_id == model.id).order_by(ModelEvaluation.created_at.desc()))
        items.append({"id": str(model.id), "algorithm": model.algorithm, "active": bool(active and active.id == model.id), "outcome": dataset.label_definition if dataset else None, "horizon_days": dataset.horizon_days if dataset else None, "feature_version": model.metadata_json.get("feature_version"), "metrics": evaluation.metrics if evaluation else None})
    return items


@router.post("/ml/model-approval")
def approve_model(details: ModelApproval, db: Session = Depends(get_db), actor: User = Depends(require_roles(UserRole.CLINICAL_REVIEWER))):
    model = db.get(ModelVersion, details.model_version_id)
    dataset = db.get(DatasetVersion, model.dataset_version_id) if model else None
    evaluation = db.scalar(select(ModelEvaluation).where(ModelEvaluation.model_version_id == details.model_version_id))
    if not model or model.status != "trained" or not model.artifact_path or not Path(model.artifact_path).is_file() or model.metadata_json.get("feature_version") != FEATURE_VERSION or not model.metadata_json.get("feature_mapping"):
        raise HTTPException(422, "Model artifact and compatible feature mapping are required")
    if not dataset or dataset.status != "configured" or dataset.label_verification_status != "verified" or not dataset.label_definition or not dataset.horizon_days or not evaluation:
        raise HTTPException(422, "Verified dataset, documented outcome, horizon and evaluation are required")
    try:
        managed_model_path(model.artifact_path)
        managed_dataset_path(dataset.config)
    except (DatasetValidationError, OSError) as exc:
        raise HTTPException(422, "Model and dataset must be available managed assets") from exc
    if not details.note.strip():
        raise HTTPException(422, "A model review note is required")
    # The slot primary key prevents multiple active deployments.
    db.execute(select(ModelVersion).where(ModelVersion.id == model.id).with_for_update())
    deployment = db.get(ModelDeployment, "patient_prediction")
    if deployment is None:
        deployment = ModelDeployment(slot="patient_prediction", model_version_id=model.id, approved_by=actor.id, note=details.note.strip())
        db.add(deployment)
    else:
        deployment.model_version_id = model.id
        deployment.approved_by = actor.id
        deployment.note = details.note.strip()
        deployment.approved_at = datetime.now(timezone.utc)
    write_audit(db, actor=actor, action="ml.model_approved", entity_type="model_version", entity_id=model.id)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Model activation changed concurrently. Reload and retry.") from exc
    return {"status": "APPROVED", "model_version_id": str(model.id)}


@router.delete("/ml/model-approval", status_code=204)
def revoke_model(db: Session = Depends(get_db), actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.CLINICAL_REVIEWER))):
    deployment = db.get(ModelDeployment, "patient_prediction")
    if deployment:
        write_audit(db, actor=actor, action="ml.model_revoked", entity_type="model_version", entity_id=deployment.model_version_id)
        db.delete(deployment)
        db.commit()


@router.get("/intelligence/patients/{patient_id}/predictions")
def patient_predictions(patient_id: UUID, db: Session = Depends(get_db), actor: User = Depends(require_roles(*REVIEW_ROLES))):
    ensure_patient_access(db, actor, patient_id)
    return [{"id": str(row.id), "status": row.status, "prediction_timestamp": as_utc(row.created_at), **row.result} for row in db.scalars(select(Prediction).where(Prediction.patient_id == patient_id).order_by(Prediction.created_at.desc()).limit(20))]


@router.post("/ml/predictions", status_code=201)
def prediction(details: PredictionRequest, db: Session = Depends(get_db), actor: User = Depends(require_roles(*REVIEW_ROLES))):
    if actor.role != UserRole.CLINICAL_REVIEWER:
        raise HTTPException(403, "Only a clinical reviewer can request a new prediction")
    patient = ensure_patient_access(db, actor, details.patient_id)
    features = derive_patient_features(db, patient.id, actor.id)
    evidence_refs: list[str] = []
    for name, feature in features["features"].items():
        if feature["status"] == "available":
            evidence_refs.extend(feature["source_lab_ids"])
    evidence_values = [{"feature_name": name, "feature_value": info["value"], "source_lab_ids": info["source_lab_ids"]}
                       for name, info in features["features"].items() if info["status"] == "available"]
    model = approved_model(db)
    response_status = "MODEL_NOT_TRAINED"
    sufficiency = "AVAILABLE_FEATURES_MODEL_UNAVAILABLE" if evidence_values else "INSUFFICIENT_EVIDENCE"
    result = {"status": response_status, "probability": None, "risk_category": None}
    if model is not None:
        mapping = model.metadata_json.get("feature_mapping", {})
        values_by_name = features["features"]
        if not mapping or any(name not in values_by_name or values_by_name[name]["status"] != "available" for name in mapping):
            response_status = "INSUFFICIENT_EVIDENCE"
            sufficiency = "INSUFFICIENT_EVIDENCE"
            result = {"status": response_status, "probability": None, "risk_category": None, "reason": "Required model features are unavailable or have mixed units"}
        else:
            try:
                import joblib
                import pandas as pd
                frame = pd.DataFrame([{column: values_by_name[name]["value"] for name, column in mapping.items()}])
                pipeline = joblib.load(model.artifact_path)
                predicted = pipeline.predict(frame)[0]
                probabilities = pipeline.predict_proba(frame)[0]
                classes = [str(x) for x in pipeline.classes_]
                class_probabilities = {label: float(value) for label, value in zip(classes, probabilities)}
                uncertainty = 1 - max(class_probabilities.values())
                response_status = "PREDICTION_AVAILABLE"
                sufficiency = "SUFFICIENT_FOR_MODEL_FEATURES"
                result = {"status": response_status, "predicted_label": str(predicted), "class_probabilities": class_probabilities, "risk_category": None, "uncertainty": uncertainty, "prediction_horizon_days": db.get(DatasetVersion, model.dataset_version_id).horizon_days}
            except (ImportError, OSError, ValueError, AttributeError):
                response_status = "MODEL_NOT_TRAINED"
                sufficiency = "MODEL_ARTIFACT_UNAVAILABLE"
                result = {"status": response_status, "probability": None, "risk_category": None, "reason": "A compatible model runtime or artifact is unavailable"}
    item = Prediction(patient_id=details.patient_id, model_version_id=model.id if model and response_status == "PREDICTION_AVAILABLE" else None, status=response_status, result=result)
    db.add(item)
    db.flush()
    db.add_all([PredictionEvidence(prediction_id=item.id, **ev) for ev in evidence_values])
    db.add(Explanation(prediction_id=item.id, status="EXPLANATION_UNAVAILABLE", values={}))
    write_audit(db, actor=actor, action="ml.prediction_requested", entity_type="prediction", entity_id=item.id,
                metadata={"status": item.status, "model_version_id": str(item.model_version_id) if item.model_version_id else None, "evidence_count": len(evidence_refs)})
    db.commit()
    return {"id": str(item.id), "patient_reference": patient.patient_reference, "patient_id": str(item.patient_id), "status": item.status, "model_version": str(model.id) if model and response_status == "PREDICTION_AVAILABLE" else None, "feature_version": features["definition_version"], "prediction_timestamp": as_utc(item.created_at), "data_sufficiency_status": sufficiency, "evidence_references": sorted(set(evidence_refs)), **result, "explanation_status": "EXPLANATION_UNAVAILABLE", "limitations": ["Risk categories require a documented and validated policy", "Uncertainty is based on model class probabilities and may not be calibrated"] if response_status == "PREDICTION_AVAILABLE" else ["No reviewer-approved compatible model is active", "No clinical risk category policy is configured"]}


@router.get("/ml/predictions/{prediction_id}")
def get_prediction(prediction_id: UUID, db: Session = Depends(get_db), actor: User = Depends(require_roles(*REVIEW_ROLES))):
    item = db.get(Prediction, prediction_id)
    if item is None:
        raise HTTPException(404, "Prediction not found")
    ensure_patient_access(db, actor, item.patient_id)
    explanation = db.scalar(select(Explanation).where(Explanation.prediction_id == item.id))
    return {"id": str(item.id), "patient_id": str(item.patient_id), "status": item.status, "result": item.result, "explanation_status": explanation.status if explanation else "EXPLANATION_UNAVAILABLE", "created_at": as_utc(item.created_at)}


@router.get("/ml/predictions/{prediction_id}/explanation")
def get_explanation(prediction_id: UUID, db: Session = Depends(get_db), actor: User = Depends(require_roles(*REVIEW_ROLES))):
    explanation = db.scalar(select(Explanation).where(Explanation.prediction_id == prediction_id))
    if explanation is None:
        raise HTTPException(404, "Explanation not found")
    item = db.get(Prediction, prediction_id)
    if item is not None:
        ensure_patient_access(db, actor, item.patient_id)
    if explanation.status == "EXPLANATION_UNAVAILABLE" and item is not None:
        try:
            result = explain_prediction(db, item)
            explanation.status = result["status"]
            explanation.method = result["method"]
            explanation.values = result
            db.commit()
        except ExplanationUnavailable:
            pass
    return {"prediction_id": str(prediction_id), "status": explanation.status, "method": explanation.method, "values": explanation.values}

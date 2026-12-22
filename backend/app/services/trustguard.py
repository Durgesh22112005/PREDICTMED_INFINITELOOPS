"""Non-destructive integrity checks over source-preserved lab observations."""

from datetime import datetime, timezone
from uuid import UUID

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.lab_result import LabResult
from app.models.patient import Patient
from app.models.intelligence import DataQualityReport, QuarantinedRecord, ValidationIssue, ValidationRun
from app.models.user import User
from app.services.audit import write_audit
from app.services.lab_validation import normalize_test_name, parse_observed_at, parse_positive_decimal, validate_unit


def check_lab(db: Session, row: LabResult) -> list[dict]:
    issues: list[dict] = []
    try:
        name = normalize_test_name(row.test_name)
        validate_unit(name, row.unit)
        parse_positive_decimal(row.test_value)
        parse_observed_at(row.observed_at)
    except ValueError as exc:
        issues.append({"category": "data_entry", "code": "INVALID_OBSERVATION", "severity": "error", "message": str(exc)})

    duplicate = select(LabResult.id).where(
        LabResult.patient_id == row.patient_id,
        LabResult.test_name == row.test_name,
        LabResult.observed_at == row.observed_at,
        LabResult.test_value == row.test_value,
        LabResult.unit == row.unit,
        LabResult.id != row.id,
    ).limit(1)
    if db.scalar(duplicate):
        issues.append({"category": "data_entry", "code": "POSSIBLE_DUPLICATE", "severity": "warning", "message": "Matching observation exists for this patient, time, value, and unit"})
    return issues


def _outlier_rows(records: list[LabResult]) -> list[LabResult]:
    groups: dict[tuple[str, str], list[LabResult]] = {}
    for row in records:
        groups.setdefault((row.test_name, row.unit.casefold()), []).append(row)
    flagged: list[LabResult] = []
    for group in groups.values():
        if len(group) < 4:
            continue
        values = pd.Series([float(row.test_value) for row in group])
        q1, q3 = values.quantile([0.25, 0.75])
        spread = q3 - q1
        if spread <= 0:
            continue
        lower, upper = q1 - 1.5 * spread, q3 + 1.5 * spread
        flagged.extend(row for row in group if float(row.test_value) < lower or float(row.test_value) > upper)
    return flagged


def run_validation(db: Session, actor_id: UUID | None = None, patient_id: UUID | None = None) -> ValidationRun:
    run = ValidationRun(scope=str(patient_id) if patient_id else "all", status="running", created_by=actor_id)
    db.add(run)
    db.flush()
    statement = select(LabResult)
    if patient_id:
        statement = statement.where(LabResult.patient_id == patient_id)
    records = list(db.scalars(statement))
    issue_count = 0
    categories: dict[str, int] = {"data_entry": 0, "clinical_review": 0}
    for row in records:
        for item in check_lab(db, row):
            issue = ValidationIssue(run_id=run.id, lab_result_id=row.id, **item)
            db.add(issue)
            db.flush()
            issue_count += 1
            categories[item["category"]] += 1
            if item["category"] == "data_entry":
                quarantine = db.scalar(select(QuarantinedRecord).where(QuarantinedRecord.lab_result_id == row.id))
                if quarantine is not None:
                    quarantine.status = "quarantined"
                    quarantine.reason = item["message"]
                if quarantine is None:
                    db.add(QuarantinedRecord(lab_result_id=row.id, issue_id=issue.id, reason=item["message"]))
    for row in _outlier_rows(records):
        db.add(ValidationIssue(run_id=run.id, lab_result_id=row.id, category="clinical_review", code="STATISTICAL_OUTLIER", severity="warning", message="Statistical IQR outlier flag for review; this is not a clinical abnormality threshold", details={"method": "1.5*IQR within same test and unit", "unit": row.unit}))
        issue_count += 1
        categories["clinical_review"] += 1

    settings = get_settings()
    required = {normalize_test_name(x) for x in settings.trustguard_required_lab_tests}
    present_by_patient: dict[UUID, set[str]] = {}
    latest_by_patient: dict[UUID, LabResult] = {}
    for row in records:
        present_by_patient.setdefault(row.patient_id, set()).add(row.test_name)
        if row.patient_id not in latest_by_patient or row.observed_at > latest_by_patient[row.patient_id].observed_at:
            latest_by_patient[row.patient_id] = row
    patients_with_data = {x.patient_id for x in records}
    patients_in_scope = {patient_id} if patient_id else set(db.scalars(select(Patient.id)))
    missing_by_patient = {str(pid): sorted(required - present_by_patient.get(pid, set())) for pid in patients_in_scope if required - present_by_patient.get(pid, set())}
    stale_ids: set[UUID] = set()
    if settings.data_freshness_days is not None:
        now = datetime.now(timezone.utc)
        stale_ids = {row.id for row in latest_by_patient.values() if (now - (row.observed_at.replace(tzinfo=timezone.utc) if row.observed_at.tzinfo is None else row.observed_at.astimezone(timezone.utc))).days > settings.data_freshness_days}
        for lab_id in stale_ids:
            db.add(ValidationIssue(run_id=run.id, lab_result_id=lab_id, category="data_entry", code="STALE_DATA", severity="warning", message=f"Most recent patient laboratory observation is older than configured {settings.data_freshness_days}-day freshness window", details={"freshness_days": settings.data_freshness_days}))
        issue_count += len(stale_ids)
    run_issues = list(db.scalars(select(ValidationIssue).where(ValidationIssue.run_id == run.id)))
    invalid_ids = {x.lab_result_id for x in run_issues if x.category == "data_entry" and x.severity == "error"}
    run.records_checked = len(records)
    run.issues_found = issue_count
    run.data_quality_score = round(100 * (1 - len(invalid_ids) / len(records)), 2) if records else None
    run.validation_status = "INSUFFICIENT_DATA" if not records else "FAILED" if invalid_ids else "PASSED_WITH_WARNINGS" if issue_count or missing_by_patient else "PASSED"
    run.missing_data_summary = {"patients_without_any_laboratory_observations": len(patients_in_scope - patients_with_data), "required_analytes": sorted(required), "patients_missing_required_analytes": missing_by_patient}
    run.duplicate_summary = {"possible_duplicate_issues": sum(1 for x in run_issues if x.code == "POSSIBLE_DUPLICATE")}
    run.unit_validation_summary = {"checked": len(records), "invalid_unit_issues": sum(1 for x in run_issues if "unit" in x.message.casefold())}
    run.freshness_status = "NOT_CONFIGURED" if settings.data_freshness_days is None else "NO_OBSERVATIONS" if not latest_by_patient else "STALE" if stale_ids else "FRESH"
    run.status = "completed"
    run.completed_at = datetime.now(timezone.utc)
    db.add(DataQualityReport(run_id=run.id, summary={
        "records_checked": len(records), "issues_found": issue_count, "categories": categories,
        "data_quality_score_formula": "100 * (1 - unique rows with data-entry errors / rows checked); warnings and clinical review flags do not lower score",
        "data_quality_score": run.data_quality_score, "clinical_thresholds_applied": False,
        "freshness_status": run.freshness_status, "freshness_days_configured": settings.data_freshness_days,
        "required_analytes_configured": sorted(required),
    }))
    write_audit(db, actor=db.get(User, actor_id) if actor_id else None, action="trustguard.validation_run",
                entity_type="validation_run", entity_id=run.id,
                metadata={"scope": run.scope, "status": run.validation_status, "records_checked": len(records), "issues_found": issue_count})
    db.commit()
    db.refresh(run)
    return run


def revalidate(db: Session, item: QuarantinedRecord) -> QuarantinedRecord:
    row = db.get(LabResult, item.lab_result_id)
    open_issues = list(db.scalars(select(ValidationIssue).where(ValidationIssue.lab_result_id == row.id, ValidationIssue.status == "open"))) if row else []
    current = check_lab(db, row) if row else [{"message": "Original observation is missing"}]
    current_codes = {x.get("code") for x in current}
    for issue in open_issues:
        if issue.category == "data_entry" and issue.code not in current_codes:
            issue.status = "resolved_on_revalidation"
    if not current_codes:
        item.status = "released_after_revalidation"
    else:
        item.status = "quarantined"
        item.reason = current[0]["message"]
    item.revalidated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(item)
    return item

"""Human review, evidence-backed care gaps, and intervention tracking."""

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import require_roles
from app.core.database import get_db
from app.models.enums import UserRole
from app.models.lab_result import LabResult
from app.models.patient import Patient
from app.models.patient_assignment import PatientAssignment
from app.models.intelligence import (DataQualityReport, DatasetVersion, Explanation, ModelVersion, PatientFeature,
                               Prediction, QuarantinedRecord, ValidationIssue, ValidationRun)
from app.models.agent_orchestration import AgentDecision, AgentExecution, AgentStep, OrchestrationRun
from app.models.governance import CareGap, CareGapAction, Intervention, ReviewAction, ReviewCase
from app.models.user import User
from app.schemas.governance import (CareGapActionRead, CareGapCreate, CareGapRead, CareGapStatus,
                                    CareGapUpdate, InterventionCompletion, InterventionCreate,
                                    InterventionDecision, InterventionRead, ReviewActionRead,
                                    ReviewAssignment, ReviewCaseCreate, ReviewCaseRead,
                                    ReviewNoteCreate, ReviewStatus, ReviewStatusUpdate)
from app.services.audit import write_audit
from app.services.trustguard import run_validation
from app.services.patients import ensure_patient_access

router = APIRouter(tags=["Review and care coordination"])
REVIEW_READ_ROLES = (UserRole.ADMIN, UserRole.CLINICAL_REVIEWER, UserRole.CARE_MANAGER)
CLINICAL_ROLES = (UserRole.ADMIN, UserRole.CLINICAL_REVIEWER)
CARE_ROLES = (UserRole.ADMIN, UserRole.CLINICAL_REVIEWER, UserRole.CARE_MANAGER)

REVIEW_TRANSITIONS = {
    "PENDING": {"IN_REVIEW", "ESCALATED"},
    "IN_REVIEW": {"PENDING", "APPROVED", "REJECTED", "ESCALATED"},
    "ESCALATED": {"IN_REVIEW", "APPROVED", "REJECTED"},
    "APPROVED": {"ESCALATED"},
    "REJECTED": {"ESCALATED"},
}
CARE_TRANSITIONS = {
    "OPEN": {"ASSIGNED", "IN_PROGRESS", "CLOSED"},
    "ASSIGNED": {"OPEN", "IN_PROGRESS", "CLOSED"},
    "IN_PROGRESS": {"ASSIGNED", "COMPLETED", "CLOSED"},
    "COMPLETED": {"IN_PROGRESS", "CLOSED"},
    "CLOSED": set(),
}


def _case_or_404(db: Session, case_id: UUID) -> ReviewCase:
    case = db.get(ReviewCase, case_id)
    if case is None:
        raise HTTPException(404, "Review case not found")
    return case


def _gap_or_404(db: Session, gap_id: UUID) -> CareGap:
    gap = db.get(CareGap, gap_id)
    if gap is None:
        raise HTTPException(404, "Care gap not found")
    return gap


def _case_access(db: Session, case: ReviewCase, actor: User) -> None:
    ensure_patient_access(db, actor, case.patient_id)
    if actor.role in (UserRole.ADMIN, UserRole.CLINICAL_REVIEWER):
        return
    if actor.role == UserRole.CARE_MANAGER and actor.id in (case.created_by, case.assigned_reviewer_id):
        return
    raise HTTPException(403, "This review case is not assigned to your account")


def _case_action_access(case: ReviewCase, actor: User) -> None:
    if actor.role not in CLINICAL_ROLES:
        raise HTTPException(403, "Only clinical reviewers can change review decisions")
    if actor.role != UserRole.ADMIN and case.assigned_reviewer_id not in (None, actor.id):
        raise HTTPException(403, "This case is assigned to another reviewer")


def _care_access(db: Session, gap: CareGap, actor: User) -> None:
    ensure_patient_access(db, actor, gap.patient_id)
    if actor.role in (UserRole.ADMIN, UserRole.CLINICAL_REVIEWER):
        return
    if actor.role == UserRole.CARE_MANAGER and actor.id in (gap.created_by, gap.assigned_to):
        return
    raise HTTPException(403, "This care gap is not assigned to your account")


def _review_action(db: Session, case: ReviewCase, actor: User, action: str, *, note: str | None = None,
                   from_status: str | None = None, to_status: str | None = None,
                   metadata: dict | None = None) -> None:
    db.add(ReviewAction(review_case_id=case.id, actor_id=actor.id, action=action,
                        from_status=from_status, to_status=to_status, note=note,
                        metadata_json=metadata or {}))
    write_audit(db, actor=actor, action=f"review.{action.casefold()}", entity_type="review_case",
                entity_id=case.id, metadata={"from_status": from_status, "to_status": to_status, **(metadata or {})})


def _care_action(db: Session, gap: CareGap, actor: User, action: str, *, note: str | None = None,
                 metadata: dict | None = None) -> None:
    db.add(CareGapAction(care_gap_id=gap.id, actor_id=actor.id, action=action, note=note,
                         metadata_json=metadata or {}))
    write_audit(db, actor=actor, action=f"care_gap.{action.casefold()}", entity_type="care_gap",
                entity_id=gap.id, metadata=metadata or {})


def _evidence_belongs_to_patient(db: Session, patient_id: UUID, evidence_type: str, evidence_ref: str) -> bool:
    """Confirm a submitted evidence reference resolves to a record for this patient."""
    try:
        ref_id = UUID(evidence_ref)
    except (TypeError, ValueError):
        return False
    kind = evidence_type.casefold()
    if kind in {"lab_result", "laboratory_observation"}:
        row = db.get(LabResult, ref_id)
        return row is not None and row.patient_id == patient_id
    if kind in {"validation_issue", "trustguard_issue"}:
        issue = db.get(ValidationIssue, ref_id)
        lab = db.get(LabResult, issue.lab_result_id) if issue else None
        return lab is not None and lab.patient_id == patient_id
    if kind in {"validation_run", "trustguard_run"}:
        run = db.get(ValidationRun, ref_id)
        if run is None:
            return False
        return run.scope in ("all", str(patient_id)) or db.scalar(
            select(ValidationIssue.id).join(LabResult, LabResult.id == ValidationIssue.lab_result_id)
            .where(ValidationIssue.run_id == run.id, LabResult.patient_id == patient_id).limit(1)
        ) is not None
    if kind in {"patient_feature", "feature"}:
        row = db.get(PatientFeature, ref_id)
        return row is not None and row.patient_id == patient_id
    if kind in {"orchestration_run", "orchestration"}:
        row = db.get(OrchestrationRun, ref_id)
        return row is not None and row.patient_id == patient_id
    if kind in {"agent_execution", "agent"}:
        row = db.get(AgentExecution, ref_id)
        return row is not None and row.patient_id == patient_id
    if kind == "prediction":
        row = db.get(Prediction, ref_id)
        return row is not None and row.patient_id == patient_id
    if kind == "review_case":
        row = db.get(ReviewCase, ref_id)
        return row is not None and row.patient_id == patient_id
    return False


@router.post("/review-cases", response_model=ReviewCaseRead, status_code=status.HTTP_201_CREATED)
def create_review_case(details: ReviewCaseCreate, db: Session = Depends(get_db),
                       actor: User = Depends(require_roles(*REVIEW_READ_ROLES))):
    if db.get(Patient, details.patient_id) is None:
        raise HTTPException(404, "Patient not found")
    ensure_patient_access(db, actor, details.patient_id)
    if details.orchestration_run_id:
        run = db.get(OrchestrationRun, details.orchestration_run_id)
        if run is None or run.patient_id != details.patient_id:
            raise HTTPException(422, "Orchestration run must belong to this patient")
    if details.prediction_id:
        prediction = db.get(Prediction, details.prediction_id)
        if prediction is None or prediction.patient_id != details.patient_id:
            raise HTTPException(422, "Prediction must belong to this patient")
    case = ReviewCase(patient_id=details.patient_id, created_by=actor.id,
                      orchestration_run_id=details.orchestration_run_id,
                      prediction_id=details.prediction_id, title=details.title.strip(),
                      summary={"human_review_required": True, "decision_source": "human_reviewer"})
    db.add(case)
    db.flush()
    _review_action(db, case, actor, "CREATED", metadata={"human_review_required": True})
    db.commit()
    db.refresh(case)
    return case


@router.get("/review-cases", response_model=list[ReviewCaseRead])
def review_queue(status_filter: ReviewStatus | None = None, assigned_to: UUID | None = None,
                 patient_id: UUID | None = None, offset: int = Query(0, ge=0),
                 limit: int = Query(50, ge=1, le=200), db: Session = Depends(get_db),
                 actor: User = Depends(require_roles(*REVIEW_READ_ROLES))):
    stmt = select(ReviewCase).order_by(ReviewCase.created_at.desc()).offset(offset).limit(limit)
    if status_filter:
        stmt = stmt.where(ReviewCase.status == status_filter)
    if assigned_to:
        stmt = stmt.where(ReviewCase.assigned_reviewer_id == assigned_to)
    if patient_id:
        stmt = stmt.where(ReviewCase.patient_id == patient_id)
    if actor.role == UserRole.CARE_MANAGER:
        stmt = stmt.where((ReviewCase.created_by == actor.id) | (ReviewCase.assigned_reviewer_id == actor.id))
    if actor.role != UserRole.ADMIN:
        stmt = stmt.join(PatientAssignment, PatientAssignment.patient_id == ReviewCase.patient_id).where(
            PatientAssignment.user_id == actor.id, PatientAssignment.is_active.is_(True))
    return list(db.scalars(stmt))


@router.get("/review-cases/{case_id}", response_model=ReviewCaseRead)
def get_review_case(case_id: UUID, db: Session = Depends(get_db),
                    actor: User = Depends(require_roles(*REVIEW_READ_ROLES))):
    case = _case_or_404(db, case_id)
    ensure_patient_access(db, actor, case.patient_id)
    if actor.role == UserRole.CARE_MANAGER and case.created_by != actor.id and case.assigned_reviewer_id != actor.id:
        raise HTTPException(403, "This review case is not assigned to your account")
    _case_access(db, case, actor)
    return case


@router.post("/review-cases/{case_id}/assign", response_model=ReviewCaseRead)
def assign_reviewer(case_id: UUID, details: ReviewAssignment, db: Session = Depends(get_db),
                    actor: User = Depends(require_roles(*CLINICAL_ROLES))):
    case = _case_or_404(db, case_id)
    ensure_patient_access(db, actor, case.patient_id)
    reviewer = db.get(User, details.reviewer_id)
    if reviewer is None or not reviewer.is_active or reviewer.role not in CLINICAL_ROLES:
        raise HTTPException(422, "Assignee must be an active administrator or clinical reviewer")
    if reviewer.role != UserRole.ADMIN and db.scalar(select(PatientAssignment.id).where(
        PatientAssignment.patient_id == case.patient_id, PatientAssignment.user_id == reviewer.id,
        PatientAssignment.is_active.is_(True),
    )) is None:
        raise HTTPException(422, "Assign the patient to this reviewer before assigning the review case")
    previous = case.assigned_reviewer_id
    case.assigned_reviewer_id = reviewer.id
    case.updated_at = datetime.now(timezone.utc)
    _review_action(db, case, actor, "ASSIGNED", note=details.note,
                   metadata={"previous_reviewer_id": str(previous) if previous else None,
                             "reviewer_id": str(reviewer.id)})
    db.commit()
    db.refresh(case)
    return case


@router.patch("/review-cases/{case_id}/status", response_model=ReviewCaseRead)
def update_review_status(case_id: UUID, details: ReviewStatusUpdate, db: Session = Depends(get_db),
                         actor: User = Depends(require_roles(*CLINICAL_ROLES))):
    case = _case_or_404(db, case_id)
    ensure_patient_access(db, actor, case.patient_id)
    _case_action_access(case, actor)
    if details.status == case.status or details.status not in REVIEW_TRANSITIONS[case.status]:
        raise HTTPException(409, f"Review status cannot change from {case.status} to {details.status}")
    previous = case.status
    case.status = details.status
    case.updated_at = datetime.now(timezone.utc)
    case.completed_at = case.updated_at if details.status in {"APPROVED", "REJECTED"} else None
    _review_action(db, case, actor, "DECISION" if details.status in {"APPROVED", "REJECTED"} else "STATUS_CHANGED",
                   note=details.note, from_status=previous, to_status=case.status,
                   metadata={"decision_source": "human_reviewer", "autonomous_decision": False})
    db.commit()
    db.refresh(case)
    return case


@router.post("/review-cases/{case_id}/notes", response_model=ReviewActionRead, status_code=201)
def add_review_note(case_id: UUID, details: ReviewNoteCreate, db: Session = Depends(get_db),
                    actor: User = Depends(require_roles(*REVIEW_READ_ROLES))):
    case = _case_or_404(db, case_id)
    _case_access(db, case, actor)
    row = ReviewAction(review_case_id=case.id, actor_id=actor.id, action="NOTE", note=details.note)
    db.add(row)
    write_audit(db, actor=actor, action="review.note_added", entity_type="review_case", entity_id=case.id)
    db.commit()
    db.refresh(row)
    return row


@router.get("/review-cases/{case_id}/history", response_model=list[ReviewActionRead])
def review_history(case_id: UUID, db: Session = Depends(get_db),
                   actor: User = Depends(require_roles(*REVIEW_READ_ROLES))):
    case = _case_or_404(db, case_id)
    _case_access(db, case, actor)
    return list(db.scalars(select(ReviewAction).where(ReviewAction.review_case_id == case.id)
                           .order_by(ReviewAction.created_at, ReviewAction.id)))


@router.get("/review-cases/{case_id}/evidence")
def review_evidence(case_id: UUID, db: Session = Depends(get_db),
                    actor: User = Depends(require_roles(*REVIEW_READ_ROLES))):
    case = _case_or_404(db, case_id)
    _case_access(db, case, actor)
    timeline = list(db.scalars(select(LabResult).where(LabResult.patient_id == case.patient_id)
                               .order_by(LabResult.observed_at, LabResult.id)))
    validation = db.scalar(select(ValidationRun).where(
        (ValidationRun.scope == "all") | (ValidationRun.scope == str(case.patient_id))
    ).order_by(ValidationRun.started_at.desc()))
    report = db.scalar(select(DataQualityReport).where(DataQualityReport.run_id == validation.id)) if validation else None
    issues = list(db.scalars(select(ValidationIssue).join(LabResult, LabResult.id == ValidationIssue.lab_result_id)
                             .where(LabResult.patient_id == case.patient_id)
                             .order_by(ValidationIssue.created_at.desc()).limit(100)))
    prediction = db.get(Prediction, case.prediction_id) if case.prediction_id else None
    explanation = db.scalar(select(Explanation).where(Explanation.prediction_id == prediction.id)) if prediction else None
    run = db.get(OrchestrationRun, case.orchestration_run_id) if case.orchestration_run_id else None
    executions = list(db.scalars(select(AgentExecution).where(
        AgentExecution.orchestration_run_id == run.id if run else AgentExecution.patient_id == case.patient_id
    ).order_by(AgentExecution.started_at.desc()).limit(100)))
    steps = list(db.scalars(select(AgentStep).where(AgentStep.orchestration_run_id == run.id)
                            .order_by(AgentStep.step_order))) if run else []
    decision = db.scalar(select(AgentDecision).where(AgentDecision.orchestration_run_id == run.id)) if run else None
    quarantines = list(db.scalars(select(QuarantinedRecord).join(LabResult, LabResult.id == QuarantinedRecord.lab_result_id)
                                  .where(LabResult.patient_id == case.patient_id).order_by(QuarantinedRecord.created_at.desc()).limit(100)))
    features = list(db.scalars(select(PatientFeature).where(PatientFeature.patient_id == case.patient_id)
                               .order_by(PatientFeature.calculated_at.desc()).limit(200)))
    validation_summary = None
    if validation:
        missing_map = validation.missing_data_summary.get("patients_missing_required_analytes", {})
        validation_summary = {"id": str(validation.id), "scope": "patient" if validation.scope == str(case.patient_id) else validation.scope,
                             "started_at": validation.started_at, "completed_at": validation.completed_at,
                             "validation_status": validation.validation_status, "records_checked": validation.records_checked,
                             "issues_found": validation.issues_found, "data_quality_score": validation.data_quality_score,
                             "freshness_status": validation.freshness_status,
                             "patient_missing_required_analytes": missing_map.get(str(case.patient_id), [])}
    write_audit(db, actor=actor, action="review.evidence_retrieved", entity_type="review_case", entity_id=case.id,
                metadata={"lab_observation_count": len(timeline), "validation_run_id": str(validation.id) if validation else None,
                          "agent_execution_count": len(executions)})
    db.commit()
    return {
        "review_case_id": str(case.id),
        "timeline": [{"id": str(x.id), "test_name": x.test_name, "value": str(x.test_value), "unit": x.unit,
                      "observed_at": x.observed_at, "source": x.source, "data_source_id": str(x.data_source_id) if x.data_source_id else None,
                      "ingestion_batch_id": str(x.ingestion_batch_id) if x.ingestion_batch_id else None} for x in timeline],
        "trustguard": {"run": validation_summary, "report": report.summary if report else None,
                       "issues": [{"id": str(x.id), "code": x.code, "severity": x.severity, "status": x.status,
                                   "message": x.message, "lab_result_id": str(x.lab_result_id)} for x in issues],
                       "quarantine": [{"id": str(x.id), "lab_result_id": str(x.lab_result_id), "status": x.status,
                                       "reason": x.reason} for x in quarantines]},
        "features": [{"id": str(x.id), "feature_name": x.feature_name, "value": x.value, "status": x.status,
                      "calculated_at": x.calculated_at, "source_lab_ids": x.source_lab_ids} for x in features],
        "agent_executions": [{"id": str(x.id), "agent_id": str(x.agent_id), "orchestration_run_id": str(x.orchestration_run_id) if x.orchestration_run_id else None,
                              "status": x.status, "output": x.output_data, "started_at": x.started_at,
                              "completed_at": x.completed_at, "duration_ms": x.duration_ms} for x in executions],
        "prediction": ({"id": str(prediction.id), "status": prediction.status, "result": prediction.result,
                        "created_at": prediction.created_at,
                        "explanation": {"status": explanation.status, "method": explanation.method,
                                        "values": explanation.values} if explanation else None} if prediction else None),
        "orchestration": ({"id": str(run.id), "status": run.status, "summary": run.summary,
                           "started_at": run.started_at, "completed_at": run.completed_at,
                           "duration_ms": run.duration_ms,
                           "decision": {"priority": decision.priority, "requires_human_review": decision.requires_human_review,
                                        "rationale": decision.rationale, "limitations": decision.limitations} if decision else None,
                           "steps": [{"code": x.step_code, "status": x.status, "reason": x.reason,
                                      "evidence_refs": x.evidence_refs, "duration_ms": x.duration_ms} for x in steps],
                           "executions": [{"id": str(x.id), "status": x.status, "output": x.output_data,
                                           "started_at": x.started_at, "completed_at": x.completed_at} for x in executions]} if run else None),
    }


@router.post("/care-gaps", response_model=CareGapRead, status_code=201)
def create_care_gap(details: CareGapCreate, db: Session = Depends(get_db),
                    actor: User = Depends(require_roles(*CARE_ROLES))):
    if db.get(Patient, details.patient_id) is None:
        raise HTTPException(404, "Patient not found")
    ensure_patient_access(db, actor, details.patient_id)
    if not _evidence_belongs_to_patient(db, details.patient_id, details.evidence_type, details.evidence_ref):
        raise HTTPException(422, "Evidence reference must identify an existing record for this patient")
    if details.review_case_id:
        case = db.get(ReviewCase, details.review_case_id)
        if case is None or case.patient_id != details.patient_id:
            raise HTTPException(422, "Review case must belong to this patient")
    follow_up = details.follow_up_at
    if follow_up and follow_up.tzinfo is None:
        follow_up = follow_up.replace(tzinfo=timezone.utc)
    elif follow_up:
        follow_up = follow_up.astimezone(timezone.utc)
    gap = CareGap(patient_id=details.patient_id, review_case_id=details.review_case_id,
                  created_by=actor.id, category=details.category.strip(), description=details.description.strip(),
                  evidence_type=details.evidence_type.strip(), evidence_ref=details.evidence_ref.strip(),
                  recommended_actions=details.recommended_actions, follow_up_at=follow_up)
    db.add(gap)
    db.flush()
    _care_action(db, gap, actor, "CREATED", metadata={"evidence_type": gap.evidence_type, "evidence_ref": gap.evidence_ref})
    db.commit()
    db.refresh(gap)
    return gap


@router.post("/care-gaps/suggest", response_model=list[CareGapRead])
def suggest_care_gaps(patient_id: UUID | None = None, db: Session = Depends(get_db),
                      actor: User = Depends(require_roles(*CARE_ROLES))):
    if patient_id is None and actor.role != UserRole.ADMIN:
        raise HTTPException(403, "Specify a patient assigned to your account")
    if patient_id and db.get(Patient, patient_id) is None:
        raise HTTPException(404, "Patient not found")
    if patient_id:
        ensure_patient_access(db, actor, patient_id)
    validation = run_validation(db, actor.id, patient_id)
    suggestions: list[CareGap] = []
    patients = [db.get(Patient, patient_id)] if patient_id else list(db.scalars(select(Patient).order_by(Patient.created_at)))
    missing = validation.missing_data_summary.get("patients_missing_required_analytes", {})
    for patient in patients:
        if patient is None:
            continue
        no_labs = db.scalar(select(LabResult.id).where(LabResult.patient_id == patient.id).limit(1)) is None
        missing_tests = missing.get(str(patient.id), [])
        if not no_labs and not missing_tests:
            continue
        category = "MISSING_LAB_DATA"
        existing = db.scalar(select(CareGap.id).where(CareGap.patient_id == patient.id, CareGap.category == category,
                                                       CareGap.evidence_type == "validation_run",
                                                       CareGap.status.notin_(["COMPLETED", "CLOSED"])))
        if existing:
            continue
        actions = (["Request the configured missing laboratory observations through an authorized source."] if missing_tests
                   else ["Request relevant laboratory observations through an authorized source."])
        gap = CareGap(patient_id=patient.id, created_by=actor.id, category=category,
                      description=(f"Missing configured observations: {', '.join(missing_tests)}" if missing_tests
                                   else "No laboratory observations are currently recorded."),
                      evidence_type="validation_run", evidence_ref=str(validation.id),
                      recommended_actions=actions)
        db.add(gap)
        db.flush()
        _care_action(db, gap, actor, "SUGGESTED", metadata={"source": "trustguard", "reviewable": True})
        suggestions.append(gap)
    review_query = select(ReviewCase).where(ReviewCase.status.in_(["PENDING", "IN_REVIEW", "ESCALATED"]))
    if patient_id:
        review_query = review_query.where(ReviewCase.patient_id == patient_id)
    for case in db.scalars(review_query):
        existing = db.scalar(select(CareGap.id).where(CareGap.patient_id == case.patient_id,
                                                       CareGap.category == "INCOMPLETE_REVIEW",
                                                       CareGap.evidence_ref == str(case.id), CareGap.status != "CLOSED"))
        if existing:
            continue
        gap = CareGap(patient_id=case.patient_id, review_case_id=case.id, created_by=actor.id,
                      category="INCOMPLETE_REVIEW", description="A review case remains open and needs an authorized human reviewer.",
                      evidence_type="review_case", evidence_ref=str(case.id),
                      recommended_actions=["Assign an authorized reviewer and complete the documented review workflow."])
        db.add(gap)
        db.flush()
        _care_action(db, gap, actor, "SUGGESTED", metadata={"source": "review_queue", "reviewable": True})
        suggestions.append(gap)
    db.commit()
    for gap in suggestions:
        db.refresh(gap)
    return suggestions


@router.get("/care-gaps", response_model=list[CareGapRead])
def care_gap_queue(status_filter: CareGapStatus | None = None, assigned_to: UUID | None = None,
                   patient_id: UUID | None = None, offset: int = Query(0, ge=0),
                   limit: int = Query(50, ge=1, le=200), db: Session = Depends(get_db),
                   actor: User = Depends(require_roles(*CARE_ROLES))):
    stmt = select(CareGap).order_by(CareGap.created_at.desc()).offset(offset).limit(limit)
    if status_filter:
        stmt = stmt.where(CareGap.status == status_filter)
    if assigned_to:
        stmt = stmt.where(CareGap.assigned_to == assigned_to)
    if patient_id:
        stmt = stmt.where(CareGap.patient_id == patient_id)
    if actor.role == UserRole.CARE_MANAGER:
        stmt = stmt.where((CareGap.created_by == actor.id) | (CareGap.assigned_to == actor.id))
    if actor.role != UserRole.ADMIN:
        stmt = stmt.join(PatientAssignment, PatientAssignment.patient_id == CareGap.patient_id).where(
            PatientAssignment.user_id == actor.id, PatientAssignment.is_active.is_(True))
    return list(db.scalars(stmt))


@router.get("/care-gaps/{gap_id}", response_model=CareGapRead)
def get_care_gap(gap_id: UUID, db: Session = Depends(get_db), actor: User = Depends(require_roles(*CARE_ROLES))):
    gap = _gap_or_404(db, gap_id)
    _care_access(db, gap, actor)
    return gap


@router.patch("/care-gaps/{gap_id}", response_model=CareGapRead)
def update_care_gap(gap_id: UUID, details: CareGapUpdate, db: Session = Depends(get_db),
                    actor: User = Depends(require_roles(*CARE_ROLES))):
    gap = _gap_or_404(db, gap_id)
    _care_access(db, gap, actor)
    changes = details.model_dump(exclude_unset=True)
    target = changes.pop("status", None)
    assigned = changes.pop("assigned_to", None) if "assigned_to" in changes else ...
    note = changes.pop("note", None)
    if assigned is not ...:
        if actor.role not in CLINICAL_ROLES:
            raise HTTPException(403, "Only administrators and clinical reviewers can assign care gaps")
        if assigned is not None:
            assignee = db.get(User, assigned)
            if assignee is None or not assignee.is_active or assignee.role not in (UserRole.ADMIN, UserRole.CARE_MANAGER):
                raise HTTPException(422, "Assignee must be an active care manager or administrator")
            if assignee.role != UserRole.ADMIN and db.scalar(select(PatientAssignment.id).where(
                PatientAssignment.patient_id == gap.patient_id, PatientAssignment.user_id == assignee.id,
                PatientAssignment.is_active.is_(True),
            )) is None:
                raise HTTPException(422, "Assign the patient to this care manager before assigning the care gap")
        gap.assigned_to = assigned
        if assigned and gap.status == "OPEN":
            target = target or "ASSIGNED"
    if target:
        if target == gap.status or target not in CARE_TRANSITIONS[gap.status]:
            raise HTTPException(409, f"Care-gap status cannot change from {gap.status} to {target}")
        if target == "COMPLETED":
            pending = db.scalar(select(func.count()).select_from(Intervention).where(
                Intervention.care_gap_id == gap.id, Intervention.status.in_(["PROPOSED", "APPROVED"]))) or 0
            if pending:
                raise HTTPException(409, "Resolve proposed or approved interventions before completing this care gap")
        previous = gap.status
        gap.status = target
    else:
        previous = None
    for field, value in changes.items():
        if field == "follow_up_at" and value:
            value = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
        setattr(gap, field, value)
    gap.updated_at = datetime.now(timezone.utc)
    _care_action(db, gap, actor, "UPDATED", note=note,
                 metadata={"from_status": previous, "to_status": target or gap.status,
                           "assigned_to": str(gap.assigned_to) if gap.assigned_to else None})
    db.commit()
    db.refresh(gap)
    return gap


@router.post("/care-gaps/{gap_id}/approval", response_model=CareGapRead)
def decide_care_gap(gap_id: UUID, details: InterventionDecision, db: Session = Depends(get_db),
                    actor: User = Depends(require_roles(*CLINICAL_ROLES))):
    gap = _gap_or_404(db, gap_id)
    _care_access(db, gap, actor)
    previous = gap.approval_status
    if previous != "PENDING":
        raise HTTPException(409, "Care-gap suggestion has already been reviewed")
    gap.approval_status = details.decision
    if details.decision == "APPROVED":
        gap.approved_by = actor.id
        gap.approved_at = datetime.now(timezone.utc)
    _care_action(db, gap, actor, "SUGGESTION_REVIEWED", note=details.note,
                 metadata={"from_status": previous, "to_status": gap.approval_status})
    db.commit()
    db.refresh(gap)
    return gap


@router.get("/care-gaps/{gap_id}/history", response_model=list[CareGapActionRead])
def care_gap_history(gap_id: UUID, db: Session = Depends(get_db), actor: User = Depends(require_roles(*CARE_ROLES))):
    gap = _gap_or_404(db, gap_id)
    _care_access(db, gap, actor)
    return list(db.scalars(select(CareGapAction).where(CareGapAction.care_gap_id == gap.id)
                           .order_by(CareGapAction.created_at, CareGapAction.id)))


@router.post("/care-gaps/{gap_id}/interventions", response_model=InterventionRead, status_code=201)
def create_intervention(gap_id: UUID, details: InterventionCreate, db: Session = Depends(get_db),
                        actor: User = Depends(require_roles(*CARE_ROLES))):
    gap = _gap_or_404(db, gap_id)
    _care_access(db, gap, actor)
    if gap.status in {"COMPLETED", "CLOSED"}:
        raise HTTPException(409, "Cannot propose a follow-up intervention for a completed or closed care gap")
    row = Intervention(care_gap_id=gap.id, created_by=actor.id, kind="FOLLOW_UP",
                       description=details.description.strip(), status="PROPOSED")
    db.add(row)
    db.flush()
    _care_action(db, gap, actor, "INTERVENTION_PROPOSED", metadata={"intervention_id": str(row.id), "kind": row.kind})
    db.commit()
    db.refresh(row)
    return row


@router.get("/care-gaps/{gap_id}/interventions", response_model=list[InterventionRead])
def list_interventions(gap_id: UUID, db: Session = Depends(get_db), actor: User = Depends(require_roles(*CARE_ROLES))):
    gap = _gap_or_404(db, gap_id)
    _care_access(db, gap, actor)
    return list(db.scalars(select(Intervention).where(Intervention.care_gap_id == gap.id)
                           .order_by(Intervention.created_at, Intervention.id)))


@router.post("/care-gaps/{gap_id}/interventions/{intervention_id}/decision", response_model=InterventionRead)
def decide_intervention(gap_id: UUID, intervention_id: UUID, details: InterventionDecision,
                        db: Session = Depends(get_db), actor: User = Depends(require_roles(*CLINICAL_ROLES))):
    gap = _gap_or_404(db, gap_id)
    _care_access(db, gap, actor)
    row = db.get(Intervention, intervention_id)
    if row is None or row.care_gap_id != gap.id:
        raise HTTPException(404, "Intervention not found")
    if row.status != "PROPOSED":
        raise HTTPException(409, "Only proposed interventions can be reviewed")
    row.status = details.decision
    row.approved_by = actor.id if details.decision == "APPROVED" else None
    row.approved_at = datetime.now(timezone.utc) if details.decision == "APPROVED" else None
    row.approval_note = details.note
    _care_action(db, gap, actor, "INTERVENTION_REVIEWED", note=details.note,
                 metadata={"intervention_id": str(row.id), "decision": row.status,
                           "human_approval": details.decision == "APPROVED"})
    db.commit()
    db.refresh(row)
    return row


@router.post("/care-gaps/{gap_id}/interventions/{intervention_id}/complete", response_model=InterventionRead)
def complete_intervention(gap_id: UUID, intervention_id: UUID, details: InterventionCompletion,
                          db: Session = Depends(get_db), actor: User = Depends(require_roles(*CARE_ROLES))):
    gap = _gap_or_404(db, gap_id)
    _care_access(db, gap, actor)
    row = db.get(Intervention, intervention_id)
    if row is None or row.care_gap_id != gap.id:
        raise HTTPException(404, "Intervention not found")
    if row.status != "APPROVED":
        raise HTTPException(409, "A human-approved follow-up intervention is required before completion")
    row.status = "COMPLETED"
    row.completed_by = actor.id
    row.completed_at = datetime.now(timezone.utc)
    row.completion_note = details.note
    _care_action(db, gap, actor, "INTERVENTION_COMPLETED", note=details.note,
                 metadata={"intervention_id": str(row.id), "approved_by": str(row.approved_by) if row.approved_by else None})
    db.commit()
    db.refresh(row)
    return row

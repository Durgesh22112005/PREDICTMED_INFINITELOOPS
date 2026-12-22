"""Authenticated API for specialist agents and orchestration history."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import require_roles
from app.core.database import get_db
from app.models.enums import UserRole
from app.models.agent_orchestration import AgentDecision, AgentDefinition, AgentEvidence, AgentExecution, AgentStep, OrchestrationRun
from app.models.patient_assignment import PatientAssignment
from app.models.patient import Patient
from app.models.user import User
from app.schemas.agents import AgentDefinitionRead, AgentEvidenceRead, AgentExecutionRead, AgentRunRequest, OrchestrationRequest, OrchestrationRead
from app.services.agents import AGENTS, ensure_agent_definitions, execute_agent, orchestrate, workflow_step_summaries
from app.services.patients import ensure_patient_access

router = APIRouter(tags=["Agentic intelligence"])
PATIENT_ROLES = (UserRole.ADMIN, UserRole.CLINICAL_REVIEWER, UserRole.CARE_MANAGER)


def _agent_code(code: str) -> None:
    if code not in AGENTS:
        raise HTTPException(404, "Agent not found")


@router.get("/agents", response_model=list[AgentDefinitionRead])
def list_agents(db: Session = Depends(get_db), _: User = Depends(require_roles(*PATIENT_ROLES))):
    definitions = ensure_agent_definitions(db)
    db.commit()
    return list(definitions.values())


@router.get("/agents/{agent_code}", response_model=AgentDefinitionRead)
def get_agent(agent_code: str, db: Session = Depends(get_db), _: User = Depends(require_roles(*PATIENT_ROLES))):
    _agent_code(agent_code)
    definition = ensure_agent_definitions(db)[agent_code]
    db.commit()
    return definition


@router.post("/agents/{agent_code}/execute", response_model=AgentExecutionRead, status_code=201)
def run_agent(agent_code: str, request: AgentRunRequest, db: Session = Depends(get_db), actor: User = Depends(require_roles(*PATIENT_ROLES))):
    _agent_code(agent_code)
    ensure_patient_access(db, actor, request.patient_id)
    return execute_agent(db, agent_code, request, actor, idempotency_key=request.idempotency_key)


@router.get("/agents/{agent_code}/history", response_model=list[AgentExecutionRead])
def agent_history(agent_code: str, patient_id: UUID | None = None, limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0, le=100000), db: Session = Depends(get_db), actor: User = Depends(require_roles(*PATIENT_ROLES))):
    _agent_code(agent_code)
    definition = db.scalar(select(AgentDefinition).where(AgentDefinition.code == agent_code))
    if definition is None:
        return []
    query = select(AgentExecution).where(AgentExecution.agent_id == definition.id).order_by(AgentExecution.started_at.desc(), AgentExecution.id.desc()).offset(offset).limit(limit)
    if patient_id:
        ensure_patient_access(db, actor, patient_id)
        query = query.where(AgentExecution.patient_id == patient_id)
    elif actor.role != UserRole.ADMIN:
        assigned = select(PatientAssignment.patient_id).where(PatientAssignment.user_id == actor.id, PatientAssignment.is_active.is_(True))
        query = query.where(AgentExecution.patient_id.in_(assigned))
    return list(db.scalars(query))


@router.get("/agent-executions/{execution_id}", response_model=AgentExecutionRead)
def get_execution(execution_id: UUID, db: Session = Depends(get_db), actor: User = Depends(require_roles(*PATIENT_ROLES))):
    item = db.get(AgentExecution, execution_id)
    if item is None:
        raise HTTPException(404, "Agent execution not found")
    ensure_patient_access(db, actor, item.patient_id)
    return item


@router.get("/agent-executions/{execution_id}/evidence", response_model=list[AgentEvidenceRead])
def execution_evidence(execution_id: UUID, db: Session = Depends(get_db), actor: User = Depends(require_roles(*PATIENT_ROLES))):
    execution = db.get(AgentExecution, execution_id)
    if execution is None:
        raise HTTPException(404, "Agent execution not found")
    ensure_patient_access(db, actor, execution.patient_id)
    return list(db.scalars(select(AgentEvidence).where(AgentEvidence.agent_execution_id == execution_id).order_by(AgentEvidence.id)))


@router.post("/agent-executions/{execution_id}/retry", response_model=AgentExecutionRead, status_code=201)
def retry_execution(execution_id: UUID, db: Session = Depends(get_db), actor: User = Depends(require_roles(*PATIENT_ROLES))):
    previous = db.get(AgentExecution, execution_id)
    if previous is None:
        raise HTTPException(404, "Agent execution not found")
    ensure_patient_access(db, actor, previous.patient_id)
    if previous.status != "FAILED" or not previous.retryable:
        raise HTTPException(409, "This execution is not marked retryable")
    definition = db.get(AgentDefinition, previous.agent_id)
    if definition is None:
        raise HTTPException(409, "Agent definition is unavailable")
    key = f"retry:{previous.id}"
    request = AgentRunRequest(patient_id=previous.patient_id,
                              validation_run_id=previous.input_data.get("validation_run_id"),
                              prediction_id=previous.input_data.get("prediction_id"))
    result = execute_agent(db, definition.code, request, actor, idempotency_key=key, attempt_count=previous.attempt_count + 1, retry_of_execution=previous.id)
    db.commit()
    db.refresh(result)
    return result


@router.post("/orchestrations", response_model=OrchestrationRead, status_code=201)
def start_orchestration(request: OrchestrationRequest, db: Session = Depends(get_db), actor: User = Depends(require_roles(*PATIENT_ROLES))):
    ensure_patient_access(db, actor, request.patient_id)
    run = orchestrate(db, request.patient_id, actor, request.idempotency_key)
    steps = list(db.scalars(select(AgentStep).where(AgentStep.orchestration_run_id == run.id).order_by(AgentStep.step_order)))
    return {"id": str(run.id), "patient_id": str(run.patient_id), "status": run.status, "workflow_version": run.workflow_version,
            "started_at": run.started_at, "completed_at": run.completed_at, "duration_ms": run.duration_ms,
            "summary": run.summary, "steps": [_step_json(x) for x in steps]}


@router.get("/orchestrations", response_model=list[OrchestrationRead])
def orchestration_history(patient_id: UUID | None = None, limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0, le=100000), db: Session = Depends(get_db), actor: User = Depends(require_roles(*PATIENT_ROLES))):
    query = select(OrchestrationRun).order_by(OrchestrationRun.started_at.desc(), OrchestrationRun.id.desc()).offset(offset).limit(limit)
    if patient_id:
        ensure_patient_access(db, actor, patient_id)
        query = query.where(OrchestrationRun.patient_id == patient_id)
    elif actor.role != UserRole.ADMIN:
        assigned = select(PatientAssignment.patient_id).where(PatientAssignment.user_id == actor.id, PatientAssignment.is_active.is_(True))
        query = query.where(OrchestrationRun.patient_id.in_(assigned))
    return [{**_run_json(item, db), "patient_reference": item_patient.patient_reference if (item_patient := db.get(Patient, item.patient_id)) else None} for item in db.scalars(query)]


@router.get("/orchestrations/{run_id}", response_model=OrchestrationRead)
def get_orchestration(run_id: UUID, db: Session = Depends(get_db), actor: User = Depends(require_roles(*PATIENT_ROLES))):
    run = db.get(OrchestrationRun, run_id)
    if run is None:
        raise HTTPException(404, "Orchestration run not found")
    ensure_patient_access(db, actor, run.patient_id)
    steps = list(db.scalars(select(AgentStep).where(AgentStep.orchestration_run_id == run.id).order_by(AgentStep.step_order)))
    decision = db.scalar(select(AgentDecision).where(AgentDecision.orchestration_run_id == run.id))
    return {**_run_json(run, db), "steps": [_step_json(x) for x in steps], "decision": {"priority": decision.priority, "requires_human_review": decision.requires_human_review, "rationale": decision.rationale, "limitations": decision.limitations} if decision else None}


@router.get("/orchestrations/{run_id}/evidence", response_model=list[AgentEvidenceRead])
def orchestration_evidence(run_id: UUID, db: Session = Depends(get_db), actor: User = Depends(require_roles(*PATIENT_ROLES))):
    run = db.get(OrchestrationRun, run_id)
    if run is None:
        raise HTTPException(404, "Orchestration run not found")
    ensure_patient_access(db, actor, run.patient_id)
    execution_ids = select(AgentExecution.id).where(AgentExecution.orchestration_run_id == run_id)
    return list(db.scalars(select(AgentEvidence).where(AgentEvidence.agent_execution_id.in_(execution_ids))))


def _step_json(row: AgentStep) -> dict:
    return {"id": str(row.id), "order": row.step_order, "code": row.step_code, "status": row.status,
            "dependencies": row.dependencies, "reason": row.reason,
            "agent_execution_id": str(row.agent_execution_id) if row.agent_execution_id else None,
            "evidence_refs": row.evidence_refs, "duration_ms": row.duration_ms,
            "started_at": row.started_at, "completed_at": row.completed_at}


def _run_json(run: OrchestrationRun, db: Session) -> dict:
    return {"id": str(run.id), "patient_id": str(run.patient_id), "status": run.status,
            "workflow_version": run.workflow_version, "summary": {**run.summary, "steps": workflow_step_summaries(db, run.id)},
            "started_at": run.started_at, "completed_at": run.completed_at, "duration_ms": run.duration_ms}

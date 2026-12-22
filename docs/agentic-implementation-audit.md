# Agentic implementation audit

This audit precedes the Phase 3 changes and evaluates the supplied development plan against the existing repository.

## Existing implementation

The FastAPI router already mounts agent definitions, six deterministic specialist agents, individual execution, retry, history, evidence and orchestration endpoints. JWT and patient assignments protect these routes. The agents reuse TrustGuard, feature generation, the approved-model selector, stored evaluations and SHAP services. Migration `0007_agentic_orchestration` supplies definitions, executions, workflow steps, evidence and review recommendations. Migrations through `0011_validation_scope` already exist. No duplicate tables or replacement backend are needed.

Patient, laboratory ingestion, role-aware intelligence, ML and human-review interfaces already exist in React. An Agentic Intelligence section, agent cards, execution details and orchestration history are missing.

## Partial implementation and gaps

- History endpoints limit results but do not support offsets.
- Idempotency keys are globally looked up without checking caller, patient or agent scope, allowing collisions to return an unrelated execution.
- Retry links are present, but attempt counts and repeat retry requests need protection.
- Results do not consistently carry `human_review_required` through unavailable and failed paths.
- Shared context preparation loads unnecessary dependencies and can stop an entire orchestration before independent agents execute.
- Trend analysis includes quarantined records and does not report configured freshness.
- Feature selection inspects historical feature snapshots and does not exclude leakage-marked names from usable features.
- Model gates do not fail when a required metric is missing.
- Review prioritisation needs upstream execution references and warning propagation.
- Frontend execution, evidence, retry and ordered history interfaces are absent.

## Existing API surface

- `GET /api/v1/agents`, `GET /api/v1/agents/{agent_code}`
- `POST /api/v1/agents/{agent_code}/execute`, `GET /api/v1/agents/{agent_code}/history`
- `GET /api/v1/agent-executions/{execution_id}`, `GET /api/v1/agent-executions/{execution_id}/evidence`, `POST /api/v1/agent-executions/{execution_id}/retry`
- `POST /api/v1/orchestrations`, `GET /api/v1/orchestrations`
- `GET /api/v1/orchestrations/{run_id}`, `GET /api/v1/orchestrations/{run_id}/evidence`

## Implementation targets

Extend the existing agent service, request/response schemas, routes and isolated tests. Add a React API service and Agentic Intelligence pages using the current authentication, layout and visual theme. Reuse existing persisted JSON metadata and attempt fields. No schema migration is initially required. Preserve the existing patient, ML, review and care workflows.

Baseline frontend checks passed with 17 tests and a successful production build. Backend baseline results and final checks are recorded in the completion report.

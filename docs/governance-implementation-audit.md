# Governance implementation audit

Preimplementation inspection of the existing code. This is a baseline, not a completion claim.

| Area | Backend | Frontend | Existing tests | Gaps |
| --- | --- | --- | --- | --- |
| Human review | Creation, queue, assignment, transitions, evidence, notes POST and history | Patient-specific combined workspace | Governance and workflow permission tests | Notes GET; created/assigned Care Manager scope; queue overview; confirmations |
| Care gaps | Evidence validation, suggestion, assignment, approval, schedule, status, history | Basic cards and scheduling | Governance and workflow permission tests | Filters, counts, history display, evidence-driven manual creation |
| Interventions | Proposal, decision, completion, gap history | Basic proposal/approval/completion | Governance and workflow permission tests | Owner/date/history visibility and clear completion feedback |
| Audit | Persisted actions, correlation, admin-only list and action/entity filters | Recent dashboard rows | Governance audit tests | Dedicated screen, actor/date/correlation filters, pagination |
| Data monitoring | Aggregate missing data, validation, freshness, features | No dedicated screen | Empty states and RBAC tests | Dashboard; avoid patient scope identifiers in analyst summaries |
| Model monitoring | Versions, evaluations, distribution, calibration | Registry/evaluations only | Empty states and RBAC tests | Dedicated dashboard and availability states |
| Drift | Manual KS comparison, persisted history, minimum five per side | No screen | Prerequisites/history tests | Form/history, finite-value filtering, documented sample/reference limitations |

Migration `0008_governance_and_care_coordination.py` (revision `0008_phase4_governance`) already creates governance tables. Preserve it and all existing data. Subsequent changes must use additive migrations.

Clinical decisions currently belong to Clinical Reviewer. A clarification about the plan's Admin wording is pending; existing clinical permissions remain in effect until resolved.

User clarification: allow Admin and Clinical Reviewer to make Phase 4 clinical decisions. Update governance permissions and tests together; model-deployment and diagnosis permissions are separate existing workflows.

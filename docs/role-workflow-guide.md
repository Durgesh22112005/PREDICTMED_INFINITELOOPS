# Role workflow guide

Updated 15 December 2026. This guide describes the revised workflow and supersedes the permission descriptions in earlier implementation reports where they differ.

## Roles

| Role | Responsibility | Restrictions |
| --- | --- | --- |
| Admin | Manage accounts, patient assignments and operational access. Register demographic records, import source labs, inspect quality and ML records, assign reviewers and Care Managers. Record clinical review, care-gap and follow-up approval decisions. Revoke model activation when necessary. | Cannot record diagnoses or CKD stage, request new predictions or activate models. |
| Clinical Reviewer | Record clinical information for assigned patients, request predictions, review evidence, approve the model used for predictions, record review decisions, approve follow-up suggestions and actions. | Cannot manage team accounts or grant patient access. Cannot use another reviewer's assigned case to record decisions. Model training remains with Admin and Data Analyst. |
| Care Manager | Register and maintain age and sex, read assigned patient records and saved predictions, request human review, add context, schedule and complete approved follow-up for care gaps they created or were assigned. | Cannot change CKD stage, record diagnoses or laboratory results, import laboratory CSVs, request new predictions, approve models or make clinical decisions. Cannot change reviewed clinical recommendations. |
| Data Analyst | Use assigned reference-only TrustGuard scopes, correct and revalidate scoped observations, import datasets, train models, inspect evaluations and model activation status. | Cannot open patient record pages, request patient predictions, approve clinical decisions or activate a model. |

Clinical Reviewer remains the diagnosis/prediction/model-activation role. Admin and Clinical Reviewer can record Phase 4 review and follow-up decisions, as confirmed by the user. The organisation must verify professional qualifications before granting that role. The application does not verify licensing or professional credentials through an external registry.

Backend checks enforce roles and patient assignments even when requests bypass the interface. Admin does not require individual patient assignments. Other patient operations require active assignments. Existing diagnoses and stages remain preserved after the permission change.

## Patient workflow

1. Admin creates the team accounts and assigns each existing patient to the reviewer, Care Manager and analyst who need access. A non-admin who registers a patient receives access to that patient automatically.
2. Admin or reviewer imports laboratory source observations. TrustGuard flags data issues. An analyst uses the assigned reference selector without opening patient clinical pages.
3. Reviewers or analysts correct/revalidate quarantined observations. Unresolved quarantine is excluded from generated features and the chart. The timeline retains source records and marks their eligibility. Released observations become eligible again. A new validation issue restores quarantine.
4. A Data Analyst or Admin imports a documented dataset and trains a model. Training alone does not activate it.
5. A Clinical Reviewer opens **Model approval**, reviews the outcome, horizon, feature version and evaluation, then records a justification to approve and activate a model. The single deployment slot selects the model for future predictions. A newer training result does not replace that selection. Admin or reviewer can revoke activation.
6. A Clinical Reviewer requests a prediction in the assigned patient's workspace. Other patient roles load saved predictions. Missing approved models or unavailable evidence produce an unavailable result.
7. **Open review and follow-up** links a saved prediction to a review request. A review can also be created without a prediction. Admin or reviewer assigns an already authorised Clinical Reviewer. Admin or the assigned reviewer records a note and moves the review through the supported statuses to an approval, rejection or escalation.
8. An approved review can produce a follow-up suggestion. Assign it to an already authorised Care Manager. Admin or a Clinical Reviewer approves the suggestion before coordination begins. Each proposed follow-up action receives its own reviewer decision before completion.
9. The Care Manager schedules follow-up, records completion of approved actions and completes coordination. Pending or incomplete actions prevent completing the care gap. The linked review must remain approved for work to proceed.

The **Review and follow-up** page shows the selected patient's review cases, decision history, evidence, suggestions and follow-up actions. Review and care-gap queues support filters and pagination. The patient selector loads successive API pages. Care Managers can open review cases they created or were assigned while retaining active patient access. Dedicated data/model monitoring and Admin audit dashboards are available. Large deployments should add searchable patient selection.

## Model and feature compatibility

Feature definition version `1.1` excludes unresolved quarantined observations. A model must use this feature version to be activated. Models from feature version `1.0` require retraining before approval.

Activation checks for a trained model, an existing artifact, feature mapping, a configured verified dataset, a documented outcome and horizon, and a stored evaluation. Active model selection is also invalidated if the approving reviewer becomes inactive or loses the Clinical Reviewer role. Approval records an application workflow decision. It does not establish clinical validity. The bundled synthetic dataset is suitable for software QA only.

The additive migration `0010_approved_model` creates `model_deployments`. No model is automatically approved during migration. Historical predictions retain the model version used at the time they were created.

## Verification

Backend regression tests cover role restrictions, reference-only analyst scopes, quarantine exclusion and release, the model approval requirement, retention of the approved model after a newer model is created, and the patient-to-review-to-follow-up workflow. Frontend tests cover reviewer-only approval controls and approval request payloads alongside the existing tests.

Current verification includes manual sessions for all four roles in a disposable synthetic environment, the complete follow-up workflow, actual drift comparison and mobile monitoring layout. PostgreSQL integration checks passed against a dedicated test database. See [the governance delivery report](governance-implementation-report.md) for current results and limitations.

Final checks passed with 43 backend tests, 16 frontend tests, frontend lint and the production build. One optional PostgreSQL integration test was skipped. The development PostgreSQL migration was applied and the API was restarted with the revised workflow.

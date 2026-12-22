# PredictMed workflow and UI audit

Reviewed on 15 December 2026 on branch `feature/phase-2-intelligence`.

## Assessment

The application runs and its automated checks pass. The complete project workflow is not yet ready for acceptance. There are data-quality integration gaps, unfinished UI coverage for backend workflows, and no trained model in the running database. My earlier unconditional answer that Phase 2 was complete was too broad. Development of Phase 3 can continue, but these findings need to be tracked and resolved before calling the overall workflow complete.

This review combined source inspection, the existing automated suite, read-only PostgreSQL checks, and manual navigation in the existing administrator browser session. It is not a claim that every button, role session, browser, or screen size passed manual testing.

## Verification results

| Check | Result |
| --- | --- |
| Backend tests | 39 passed, 1 skipped |
| PostgreSQL integration test | Skipped because no isolated `PREDICTMED_PG_TEST_URL` was supplied |
| Frontend tests | 13 passed |
| Frontend lint | Passed |
| Production frontend build | Passed |
| Running database | PostgreSQL, confirmed through an actual database connection |
| Applied migration | `0009_patient_assignments` |
| Live patient assignments | 3 rows across the database |
| Inspected browser console | No captured errors at the time checked |

The backend emitted an AnyIO deprecation warning. The first sandbox backend test process stalled and was stopped. The successful test run used the normal Windows environment and isolated test databases.

## Findings and priorities

### High priority — quarantined observations still enter feature generation

`backend/app/services/intelligence.py`, in `derive_patient_features`, selects all patient laboratory rows without checking quarantine status. `backend/app/services/trustguard.py` records quarantine separately. The prediction endpoint calls this feature generator.

The live laboratory history contains duplicate observations, and TrustGuard shows 40 quarantined records from 41 checked observations. The selected patient's timeline also contains duplicate values. Quarantine currently does not provide an exclusion boundary for feature calculation. This can distort counts, intervals, variability, and model inputs.

Define eligibility for feature calculation and prediction, exclude unresolved quarantine records where appropriate, preserve source history for review, and add a regression check proving that quarantined inputs cannot silently contribute to a prediction.

### High priority — prediction selects the newest trained model globally

`backend/app/api/v1/endpoints/intelligence.py`, in the prediction handler, selects the latest model with status `trained`. It subsequently checks mapped feature availability, but there is no explicit approved active model selection for a defined outcome and horizon in this selection query. Training a demonstration model could therefore affect subsequent patient prediction requests.

Introduce explicit model selection or activation, with compatibility checks for purpose, outcome, horizon, feature version, and intended use before inference.

### High priority — live ML workflow is unconfigured

The datasets page returned zero datasets, model registry returned zero models, and evaluations returned zero evaluations. A manual prediction request returned `MODEL_NOT_TRAINED` and `EXPLANATION_UNAVAILABLE`, with no clinical risk category policy configured. This is correct handling of unavailable output, but it means the deployed demonstration cannot show a successful training-to-prediction workflow yet.

The automated synthetic model test exercises a software path. The provided synthetic CSV can support software QA. It cannot establish clinical validity or useful CKD prediction performance.

### High priority for overall completion — backend workflows have no frontend workspaces

The API router includes agents, review, and monitoring endpoints, and backend tests exercise orchestration, human review, care gaps, interventions, audit, and drift workflows. `frontend/src/app/App.jsx` has no dedicated routes for agent execution/history, orchestration, review queues and decisions, care-gap management, interventions, or full monitoring dashboards. The administrator dashboard displays recent audit activity only.

These functions are backend capabilities and cannot yet be completed through the current UI. Their absence does not by itself establish a Phase 2 scope violation, but it is an overall project workflow gap.

### Medium priority — narrow browser layout overflows

At the current browser width of approximately 758 pixels, the patient detail view has a horizontal scrollbar. The refresh control extends past the visible card, and the patient reference breaks across several short lines. This was observed visually, not inferred from CSS alone.

Allow the controls and patient summary to wrap or stack and keep chart/table overflow inside appropriate containers. Repeat visual checks at desktop, tablet, and phone widths after changes.

### Medium priority — dashboard guidance is stale

The live dashboard displays `PHASE 1 WORKSPACE`. The Data Analyst dashboard source says analytics workflows are planned for a later phase even though TrustGuard and ML pages are available. Update the role guidance to match the implemented navigation.

### Medium priority — quality score needs clearer explanation

TrustGuard displays `PASSED_WITH_WARNINGS`, 40 issues, 40 quarantined records, and a 100% quality score. The report explains that warning-only issues do not reduce the score. This is consistent with the configured formula, but the summary can be misunderstood. Explain warning and quarantine counts alongside the score in the visible dashboard.

### Medium priority — operational rules remain unconfigured

The live report shows freshness as `NOT_CONFIGURED`, no required analytes, and no clinical thresholds applied. Establish the intended project configuration before accepting workflows that depend on completeness or freshness. Clinical policies require an appropriate reviewed source.

### Low priority — technical information and navigation polish

Quality reports render raw JSON. Several pages show long internal UUIDs, and the batch detail breadcrumb says patient workspace. The screenshot of a batch detail page also highlighted both lab history and batch history in the sidebar. Prefer readable summaries, expandable technical details, accurate breadcrumbs, and an unambiguous active navigation item.

## UI and workflow coverage

| Area | What was checked | Result and limits |
| --- | --- | --- |
| Dashboard | Live administrator dashboard, recent patients, accounts, audit activity | Loaded populated data. Stale phase wording confirmed |
| Patient list | Live list, stage and search controls, record links | Five records displayed. Search and pagination boundary combinations were not exhaustively submitted |
| Patient registration | Route and implementation inspected | Manual save was not performed in this audit |
| Patient detail | Summary, diagnoses form, assignments, laboratory history, intelligence panel | Loaded selected synthetic patient. No assignments on that selected patient. Diagnosis form opened without saving |
| Timeline | Observations, test/unit controls, chart and table | Loaded real stored synthetic observations with duplicate rows |
| Features and prediction | Source review, tests, manual prediction request | Unavailable-model response displayed correctly. Eligibility gap described above |
| Laboratory history | Patient selection and observation table | Selected patient displayed nine observations |
| CSV ingestion | Required headers, upload control, size guidance and submit state | Form rendered. No new CSV was uploaded during this audit |
| Batch list and detail | Existing successful and failed-row imports | Existing batches showed 20 accepted rows and a mixed batch with 1 accepted / 3 failed. Detail displayed row errors |
| Team accounts | Role selectors, create control, deactivation controls | Four accounts displayed across all four roles. Current admin self-change controls disabled. No account changes submitted |
| Profile | Name/email form and account information | Loaded. No profile change submitted |
| TrustGuard dashboard/runs | Persisted summaries and scope selector | Existing run displayed 41 checked and 40 issues |
| Issues | Route and issue tables, including dashboard issues | Issue records visible. Every filter combination was not exercised |
| Quarantine | Existing records and correction/revalidation controls | Records rendered. Correction and revalidation were not submitted |
| Quality reports | Persisted report | Loaded with raw JSON and unconfigured settings |
| Datasets | Import and metadata forms, registered list | Forms rendered, registered list empty |
| Training | Algorithm and dataset selectors | Logistic Regression, Random Forest and comparison available. No live training submitted |
| Models and evaluations | Persisted lists | Both empty |
| Login and registration | Earlier live login page, route/source and automated authentication tests | No fresh registration/logout/login cycle during this audit |
| Unauthorized and missing pages | Route definitions and role guard tests | No manual role-specific navigation or visual checks during this audit |

## Role coverage

ADMIN, CLINICAL_REVIEWER, CARE_MANAGER and DATA_ANALYST are implemented roles. Backend tests cover authentication, role restrictions and patient assignment boundaries. Frontend tests cover route guards and service contracts. Those checks do not replace manual browser testing as each role.

Manual browser work in this audit used the existing ADMIN session. Reviewer, Care Manager and Data Analyst sessions were not manually signed into, so their complete UI workflows remain unverified. The Data Analyst route guard excludes patient pages while the ML workspace offers an `Open patient records` link, which should be reviewed against the intended role flow.

## Changes made during the audit

No application source was changed. Checks rebuilt frontend output and used isolated test databases. The live administrator prediction request created an unavailable prediction record for synthetic patient `SYN-QA-202612-A01`, ID `92771ecf-e9df-4dca-897a-0c7cac0ae1e0`, and generated the feature evidence used by that request. Existing records and accounts were preserved.

## Acceptance work still needed

1. Resolve quarantine eligibility and model selection before trusting the full intelligence chain.
2. Complete the relevant frontend workflows for the next planned phases.
3. Configure and demonstrate the ML path in a dedicated software QA environment, with clearly identified synthetic data.
4. Correct dashboard wording, responsive layout and quality-score communication.
5. Run the PostgreSQL integration suite against a dedicated test database.
6. Perform full browser sessions for all four roles, including valid and invalid submissions, assignments, file upload, correction, logout, expiry, unauthorized routes and persisted results.
7. Check every page visually at agreed desktop and mobile sizes, plus keyboard navigation, focus, error announcements and chart accessibility. These were not comprehensively assessed here.

Automated success supports the covered behavior. It does not establish that every project function is complete or clinically validated.

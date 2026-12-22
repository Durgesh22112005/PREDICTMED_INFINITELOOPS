# Review and follow-up verification

Completed 15 December 2026 using `SYN-QA-202612-A01` from the repository sample patient CSV and its four observations from the valid laboratory CSV.

## Outcome

The tested review and follow-up path passed in the browser and through HTTP API checks. The final browser-created review was `APPROVED`, its follow-up action was `COMPLETED`, and coordination was `COMPLETED`. Refreshing the page retained these results.

## Environment and limits

The existing shared-database browser sessions had expired. Automatic approval review rejected creating privileged temporary users in the shared development database because that would grant persistent access without specific authorisation. Testing therefore used the same application code with a separate SQLite database, API port 8011 and frontend port 5176. Only the repository synthetic fixtures were copied. No shared PostgreSQL accounts, assignments or patient records were changed.

This verifies the tested workflow and permission boundaries. It does not claim exhaustive coverage of every combination or a complete browser workflow on PostgreSQL. The optional dedicated PostgreSQL integration test remains skipped.

## Browser checks

| Step | Role | Observed result |
| --- | --- | --- |
| Sign in and select the assigned sample patient | Care Manager | Only the assigned patient appeared |
| Request and open a review | Care Manager | Case appeared as `PENDING`; clinical decision controls were absent |
| Assign the reviewer and start review | Clinical Reviewer | Assignment persisted and status became `IN_REVIEW` |
| Inspect evidence | Clinical Reviewer | Four stored synthetic observations were returned; no prediction was required |
| Record a review decision | Clinical Reviewer | Case became `APPROVED` with history |
| Propose follow-up | Care Manager | Suggestion appeared as pending approval |
| Assign Care Manager and approve suggestion | Clinical Reviewer | Assignment persisted and approval became `APPROVED` |
| Schedule and start coordination | Care Manager | Date persisted and status became `IN_PROGRESS` |
| Propose a follow-up action | Care Manager | Action became `PROPOSED` |
| Try completing coordination too early | Care Manager | Backend rejected the request with a pending-action message |
| Approve the action | Clinical Reviewer | Action became `APPROVED` |
| Complete action and coordination | Care Manager | Both became `COMPLETED` |
| Open the review as administrator | Admin | Assignment and note controls were present; clinical decision controls were absent |
| Navigate directly to the workflow route | Data Analyst | Access-restricted page displayed |
| Refresh completed work after the fix | Care Manager | Statuses persisted and the scheduled 10 AM time displayed correctly |

All browser approvals were explicitly labelled software QA. No real patient contact or clinical action took place.

## HTTP permission and workflow checks

All **59 HTTP checks passed**. The detailed expected and actual statuses are in `output/review-followup-api-checks.json`.

The checks covered normal logins, persisted state and history, reviewer assignment, and the following rejections.

- Anonymous requests were rejected with 401.
- Admin, Care Manager and Data Analyst could not record clinical review decisions.
- Data Analyst could not retrieve the review queue, care-gap queue or clinical evidence.
- An unassigned Care Manager could not retrieve the patient, review or follow-up.
- Another reviewer could not decide a case assigned to the main reviewer.
- Care Manager could not assign reviewers or care gaps, or modify clinical recommendations.
- A Care Manager could not be assigned as a clinical reviewer.
- A pending review could not jump directly to approval.
- Unapproved suggestions blocked work and action proposals.
- Reviewed recommendations could not be changed, and suggestions could not be approved twice.
- Admin, Care Manager and Data Analyst could not approve follow-up actions.
- Actions could not be completed before approval or completed twice.
- Pending and incomplete actions blocked completion of coordination.
- Completed coordination blocked new actions.
- An escalated review blocked a new linked suggestion.
- Blank clinical decision and completion notes were rejected.

## Defects found and corrected

1. Follow-up timestamps lost their timezone when returned from SQLite. A scheduled 10 AM time displayed as 4:30 AM. Read schemas now explicitly return UTC timestamps, consistent with PostgreSQL, and the browser retest displayed 10 AM correctly.
2. Saving an assignment could clear a draft review note. The note input is disabled during saving, and assignments and other unrelated actions now preserve draft notes. Notes clear after their own successful submission or when changing the selected patient/case. A frontend regression test covers draft preservation.
3. Clinical decision and completion endpoints accepted whitespace-only notes. The affected request schemas now reject blank notes, with HTTP and automated regression checks.

## Automated verification and cleanup

- Backend suite passed with **44 tests**, with one optional PostgreSQL test skipped.
- Frontend suite passed with **17 tests**.
- Frontend lint and production build passed.
- All isolated QA users were disabled and their sessions revoked. The QA servers and browser tabs were closed. Local test artifacts remain for review.
- The normal development API was restarted with the fixes. Existing account passwords were preserved.

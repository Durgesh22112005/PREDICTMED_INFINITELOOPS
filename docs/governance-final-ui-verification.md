# Final manual Phase 4 UI verification

**Result: passed the planned manual workflow checks after the completeness fixes.** This resolves the previously pending browser verification. No application source changes were needed during this pass.

Used a fresh isolated synthetic database, API port 8015 and frontend port 5180. Development PostgreSQL records and account permissions were not modified.

| Check | Observed result |
| --- | --- |
| All four roles | Admin, Clinical Reviewer, Care Manager and Data Analyst signed in successfully |
| Older care-gap selection | From global queue page two, opened `SYN-GOV-OLDEST-TARGET`; the exact selected record appeared despite being outside the patient's first page |
| Evidence viewer | Selected gap displayed its own lab ID, eGFR 48, unit, timestamp, synthetic source and quarantine status; review-linked gap displayed the matching approved review |
| Patient change | Moving to the other patient cleared the old selected gap; case details showed the correct patient and stable case reference |
| Care Manager restrictions | No clinical decision or intervention approval controls; no action completion control before approval; direct audit route denied |
| Reviewer assignment | Reviewer assignment saved; clearing it returned the empty/unassigned value; Admin appeared as an available eligible reviewer |
| Human review | Source evidence loaded; cancelling approval left IN_REVIEW; confirming approval recorded APPROVED |
| Care gap | Proposed from approved review, assigned to Care Manager, approved by Reviewer, scheduled and started by Care Manager |
| Pending action safeguard | Premature coordination completion returned `Resolve proposed or approved interventions before completing or closing this care gap` |
| Admin approval | Admin approved the proposed intervention |
| Review dependency safeguard | Admin escalated the linked review; action completion was blocked with `The linked review must remain approved before follow-up work`; Admin restored approval |
| Completion | Care Manager completed the approved intervention and coordination; both showed COMPLETED with approval/completion notes and due date |
| History | Expanded history displayed Reviewer, Admin and Care Manager actor IDs, timestamps, assignment, scheduling, approvals and completion notes |
| Audit | Admin action filter displayed both Reviewer and Admin review decisions, entity ID, correlation IDs and structured metadata |
| Model availability | No-model and unavailable-calibration states were displayed without invented metrics |
| Actual drift comparison | Six reference and six current values; KS statistic 0.3333333333333333, p-value 0.9307359307359307; persisted NO_DISTRIBUTION_SHIFT_DETECTED with reference digest and limitations |
| Data monitoring | Analyst saw six patients and nine observations as aggregate counts, actual freshness and feature summaries, and NOT_CONFIGURED required-analyte monitoring |
| Analyst restrictions | Patient and audit links absent; direct care-workflow navigation denied |
| Responsive layout | At 390×844, document width was 375 pixels, with no page-level horizontal overflow; viewport override reset afterward |
| Orchestration handoff | Reviewer ran orchestration, followed Request human review, created a linked review and opened its persisted step evidence |
| Missing ML | Unavailable evaluation/explanation and skipped prediction remained explicit; they did not prevent human review or a recorded rejection |
| Browser errors | No captured console error entries at the final check |

The orchestration completed as run `8441a7df-b978-4174-a683-60b39e755978` in the disposable QA database. Its review reached REJECTED through human actions. The separate follow-up review reached APPROVED, and its care gap and intervention reached COMPLETED.

Latest automated verification remains **87 backend tests and 40 frontend tests passed**, with lint and production build passing. No application code changed after those checks. Delayed/failed-request handling, null payload rejection, all evidence types, access boundaries and concurrent requests are covered by automated regression tests; this manual pass does not replace that coverage or claim exhaustive testing of every possible input.

The earlier usage-limit interruption no longer blocks verification. QA accounts/sessions and temporary servers are retired after this pass. Disclosed limits remain: synthetic data does not validate clinical effectiveness; drift is manually initiated; audit logs are conventional database records; orchestration is synchronous.

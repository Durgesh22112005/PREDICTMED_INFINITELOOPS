# Governance completeness fixes and verification

All six findings from the completeness review have code fixes and automated regression coverage.

| Finding | Correction | Verification |
| --- | --- | --- |
| Missing review dependency | Infer and persist the review relationship from review evidence; reject conflicting identifiers; check inferred links on legacy records and current approval before dependent work | Pending/approved/escalated, inferred/conflicting and legacy links |
| Invalid null update | Reject explicit null recommended actions before persistence while allowing omitted fields | Null/empty/blank input rejection and subsequent successful reads |
| Inconsistent case evidence access | Apply creator/assignee case access when creating review-linked gaps and retrieving source details | Care Manager access denied for another case; gap-owner and patient access still required |
| Stale records/evidence | Scope loaded data to patient/selection/pagination, discard superseded responses, clear old evidence and block decisions until matching evidence loads | Patient-switch request failure and replacement-evidence failure tests |
| Older care-gap navigation | Preserve selected gap ID and retrieve it directly if outside the current patient page | Queue navigation to a gap absent from page one |
| Missing evidence viewer | Add authorized GET `/api/v1/care-gaps/{id}/evidence` and an on-demand viewer with loading/error/retry states | All eight source types; analyst denial; review-case restrictions; scoped validation-run content |

Also fixed visible case reference, reviewer assignment removal, and Admin options in the care team. Added explicit rejection tests. PostgreSQL tests now exercise concurrent review decisions, gap approvals, intervention decisions/completion, and duplicate drift submissions. Duplicate drift requests return the same persisted event and create one audit record.

## Results

- Full backend suite: **87 passed**, no skips, including seven PostgreSQL checks in an isolated test database/schema.
- Frontend suite: **40 passed**.
- ESLint and Vite production build passed. The only subsequent frontend edit corrected an ambiguous test selector; the final frontend suite passed afterward.
- One existing Starlette/AnyIO deprecation warning remains.
- No schema migration is needed for these fixes. No development patient/account records were changed by the tests.

## Final manual verification

The previously pending browser verification is now complete. All four roles were checked in a fresh isolated synthetic environment, including older-gap navigation, source evidence, assignment removal, review approval/rejection, approval cancellation, scheduled follow-up, premature-completion safeguards, escalation-dependent blocking, Admin approval, Care Manager completion, actor history, audit filtering, actual drift comparison, aggregate monitoring, role-restricted routes, responsive layout and orchestration-to-review handoff with unavailable ML.

See [the final manual UI report](governance-final-ui-verification.md) for observed results and limits. No application source changed after the 87 backend / 40 frontend automated test pass. The earlier usage-limit interruption is resolved. Synthetic QA accounts and sessions are retired after verification.

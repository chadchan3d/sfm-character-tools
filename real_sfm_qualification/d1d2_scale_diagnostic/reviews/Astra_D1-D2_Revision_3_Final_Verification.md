# Astra — D1–D2 Revision 3 Final Verification

## Verdict — NOT APPROVED

Revision 3 resolves the principal Revision 2 failures. However, I independently reproduced four remaining false-positive cases within the existing requirements.

**Hold native execution of this ZIP.** The remaining corrections are localized to the safety tool and offline analyzer. The existing installation decision remains accepted.

## 1. Package integrity

| Verification | Result |
| --- | --- |
| Supplied ZIP SHA-256 | **MATCH** |
| Manifest payload hashes | **17/17 MATCH** |
| Missing or additional payloads | None |
| ZIP integrity | PASS |
| Observer hash against configuration | MATCH |

Verified SHA-256:

`44e73077fa1aabd249a7168996caacfe45ebe57da8d4c789cbc5de47a2dbc041`

## 2. Revision 2 correction status

| Requirement | Verdict |
| --- | --- |
| Deleted, unreadable and unexpected file handling | Partial |
| Failed process and inventory checks | PASS |
| Verified housekeeping backups | PASS |
| Exact scratch-session identity | PASS |
| Permanent checkpoint STOP | PASS |
| Exactly 24 observations and consistent identities | PASS |
| Complete, readable admission evidence | Partial |
| D1 complete chains and arithmetic | PASS |
| D2 physical evidence and repeat stability | Partial |
| Fresh observer namespace | PASS |
| Scene-read-only behavior | PASS by inspection |
| Focused negative tests | Substantial improvement, remaining gaps |

## 3. Minimum required corrections

### A. Close the housekeeping inventory exception

**File:** `tools/run_tool.py`, lines 97–123 and 166–185.

The metadata inventory stops reading ordinary files above 1 MiB. This also applies to certain explicitly monitored housekeeping files.

I simulated an unreadable `demoheader.tmp` growing to 1,048,577 bytes.

| Expected | Actual |
| --- | --- |
| Permanent STOP | **CONTINUE** |

The tool classified its metadata change as a proven incidental rewrite without establishing readability.

**Required correction:** Always fully hash the six explicitly listed housekeeping files, irrespective of size or containing inventory mode. An unsuccessful read must produce STOP.

Retain the existing lightweight treatment of large sessions and dumps.

### B. Reject incomplete admission evidence

**File:** `offline/analyze_d1d2.py`, lines 582–631 and 652–706.

The loader checks equality and status fields without consistently validating that the underlying evidence exists.

I independently reproduced both cases below using otherwise admissible synthetic observations.

| Missing evidence in both BASE takes | Actual D1 | Actual D2 |
| --- | --- | --- |
| Before/after digest SHA-256 field | CONSISTENT | PASS |
| Before/after dirty-state value, retaining `READ` status | CONSISTENT | PASS |

**Required correction:** Validate the presence and appropriate type of required safety values, all six named Undo fields, and valid SHA-256 digests in every take before comparing them.

Missing evidence must make both conclusions INCONCLUSIVE.

### C. Enforce unchanged model placement across static stages

**File:** `offline/analyze_d1d2.py`, lines 462–466 and 518–565.

The analyzer checks model-local placement and consistency within each repeat group. It does not establish that world placement remained unchanged across REF, MODEL and COMB.

I translated the synthetic scene parent and corresponding world transforms by five units throughout COMB, preserving all local transforms and repeat consistency.

The result remained **D1 CONSISTENT / D2 PASS**.

**Required correction:** Compare model world position and orientation against REF throughout the static observations, using the existing composition limits. An unexplained placement change must make D2 INCONCLUSIVE.

### D. Propagate static scale-chain identity failures into D2

**File:** `offline/analyze_d1d2.py`, lines 406–407 and 510–516.

I replaced the expression operator identity consistently within MODEL-T2 while preserving its numerical behavior.

| Diagnostic | Actual result |
| --- | --- |
| D1 | INCONCLUSIVE — correctly detected changed chain elements |
| D2 | **PASS** |

D2 currently evaluates individual chain reports without incorporating this cross-observation structural failure.

**Required correction:** Require stable scale-chain identities throughout the static observations used by D2.

Preserve the existing distinction that a clock-only D1 finding may coexist with valid D2 geometry. The keyed challenge remains outside D2 qualification.

## 4. Independently verified corrections

The following synthetic checks produced the required outcomes.

| Negative test | Observed result |
| --- | --- |
| Deleted proven housekeeping file | STOP |
| Unreadable ordinary-sized proven file | STOP |
| Unexpected new file | STOP |
| Missing protected root | STOP |
| Failed process or inventory query | STOP |
| Attempt to continue after STOP | Refused |
| Extra observation | Rejected |
| Different second-take PID or digest | Rejected |
| Unreadable selection | Rejected |
| Identical T1 and T2 mapped times | Rejected |
| Missing mapped scale input | INCONCLUSIVE |
| Unknown mode-2 output | INCONCLUSIVE |
| Unexplained reader | INCONCLUSIVE |
| Missing hand chain | D1 and D2 INCONCLUSIVE |
| Stale expression input | INVESTIGATE |
| Contradictory static world-transform repeat | D2 INCONCLUSIVE |
| Clock-only disagreement | D1 INVESTIGATE / D2 PASS |

### D1 arithmetic

The implementation correctly preserves the agreed comparison boundaries.

| Comparison | Verified behavior |
| --- | --- |
| Mapped input → expression input | Exact |
| Calculated `lerp` → expression result | Maximum one float32 ULP |
| Expression result → physical scale | Exact |
| Two arithmetic ULPs | INVESTIGATE |

The D2 limits remain **0.001 units and 0.01°**, inclusive.

## 5. Observer and execution safeguards

The observer retains its scene-read-only design by inspection. Revision 3 correctly introduces fresh execution dictionaries, exact document-path checks, ordered submissions, exclusive evidence creation and refusal after STOP or an incomplete previous take.

I also confirmed the verified housekeeping-copy procedure, starter hash binding, three-checkpoint sequence, post-exit requirements and prohibition on automatic restoration.

The S6 instructions correctly exclude T1 from the entire timing selection and both falloffs.

No further observer redesign is required for this verification.

## 6. Final authorization gate

Claude should make only corrections A–D, add focused regression tests reproducing those failures, and supply the updated manifest and ZIP hash.

A subsequent verification can be limited to those changes.

The accepted execution boundary remains one disposable session, one shot, one unrigged TF2 Engineer, Motion Editor, exactly 24 observations and three checkpoints. No CPM, production edits, original sessions, saving, restoration or D3–D4.

**Verification boundary respected:** I inspected the actual archive and performed offline, in-memory synthetic checks. I did not launch SFM, execute the observer, run the observer-dependent test harness, modify files or initiate any diagnostic phase.

**Native execution remains on hold.**

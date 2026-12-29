# Conversation transcript: Astra, D1–D2 Revision 5 Final Review

**This is a transcript, not an original document.** The author is Astra; the Owner delivered the text.

- Source: one message pasted by the Owner into the Claude Code session, 2026-12-27 05:59:31 UTC (00:59 local time), copied by a program from that session's log.
- Limitations: no separate original file is available to compare it with. The text is complete from its title to its closing line as pasted; whether anything was lost before pasting cannot be checked. Nothing was added, corrected or left out.
- The transcript is everything below the line `TRANSCRIPT BEGINS`. SHA-256 of that text (UTF-8, LF, with one final newline): `fca8a1cd0201a9503585a064739a9ad9a0801786028f2e32dd00105deec1a5ea`

TRANSCRIPT BEGINS
# Astra — D1–D2 Revision 5 Final Review

## Verdict — APPROVED FOR OWNER-AUTHORIZED REVISION 5 RUN

All three Revision 5 changes are acceptable for the original scaling investigation. I found no reproducible blocking defect or regression in the previously accepted safeguards.

**The shot-at-zero limitation is explicitly accepted**, subject to the reporting restrictions below.

## 1. Package integrity

| Verification | Result |
|---|---|
| Supplied ZIP SHA-256 | **MATCH** |
| Manifest payload hashes | **17/17 MATCH** |
| ZIP integrity | PASS |
| Extracted package matches archive | PASS |
| Observer identical to Revision 4 | PASS |
| Offline analyzer identical to Revision 4 | PASS |
| Skeletal mathematics and schemas unchanged | PASS |
| Numerical limits and timeouts unchanged | PASS |
| Installed Engineer model matches pinned hash | PASS |
| Proposed Revision 5 run directory unused | PASS |

Verified SHA-256:

`3af7a413b6608ebd03003bb764c1db7ad94aa8026c0088e7b888f9f1f941a7f5`

### Preserved Revision 4 evidence

I independently inspected the preserved run directory.

- Checkpoint 1 recorded `CONTINUE`.
- No observations were recorded.
- The scratch-session directory is empty.
- Post recorded `pass: false` because the starter was missing and only checkpoint 1 was completed.
- No protected-file differences were recorded.
- A registry change was reported under the existing report-only policy.

The evidence is consistent with an aborted setup. Revision 4 produced no D1 or D2 result and must remain preserved.

## 2. A — Stock map requirement

**PASS — accepted.**

I confirmed that the installation contains the stock map at:

`game\tf\maps\ctf_gorge.bsp`

The file has a valid Source BSP signature. I also confirmed the historical cache timestamps supporting Claude's EC1 account.

| EC1 evidence | Recorded time |
|---|---|
| Scratch starter created | 07:37:21 |
| `ctf_gorge.ain` written | 07:38:10 |
| Engineer observation recorded | 07:39:55 |

These timestamps support the inference that the map was loaded during EC1. They do not establish that every Revision 5 setup action will succeed.

### Effect on diagnostic validity

Loading `ctf_gorge` is appropriate. The map supplies the environment SFM requires to create the character. D1 still examines the selected Engineer's channels and scale chains, while D2 examines its measured skeletal transforms.

The existing identity, hierarchy, operator, override-parent and placement checks remain applicable.

### Incidental writes

| Resource | Adjudication |
|---|---|
| `usermod\maps\graphs\ctf_gorge.ain` | Acceptable map-generated cache |
| `usermod\maps\soundcache\_master.cache` | Acceptable map-generated cache |
| `usermod\modelsounds.cache` | Remains protected |
| Unexpected protected-file changes | STOP |

The first two caches already reside outside the monitored content scope. Revision 5 introduces no new protected-file exemption.

I independently simulated a modification to `modelsounds.cache`. Checkpoint 2 correctly produced a permanent STOP.

The map name must be recorded in the eventual report as **Owner-observed setup information**, since the observer itself does not capture it.

## 3. B — Initially absent scratch-session file

**PASS — accepted.**

The revised design separates the identity of the live SFM document from the existence of its serialized file.

That distinction is correct.

Checkpoint 2 establishes the disk state. The observer independently obtains the active document's filename through SFM's data model and requires the exact expected path before taking an observation.

The analyzer subsequently checks the document path and document-root identity across all 24 takes.

### Independent checkpoint tests

I exercised the actual Revision 5 safety-tool logic using in-memory simulated filesystem and process states.

| Scenario | Observed result |
|---|---|
| No starter at checkpoint 2, remains absent | PASS |
| Valid starter at checkpoint 2, remains unchanged | PASS |
| Absent starter with matching autosave | PASS |
| Present starter with matching autosave | PASS |
| Starter already present at checkpoint 1 | STOP |
| Incorrect starter name | STOP |
| Unrelated autosave | STOP |
| Unreadable starter | STOP |
| Starter containing a character | STOP |
| Absent starter subsequently appears | STOP |
| Present starter subsequently changes | STOP |
| Present starter subsequently disappears | STOP |
| Invalid transition first detected after exit | POST NOT PASSED |
| Retry after permanent STOP | Refused |

Both legitimate starter states completed the simulated checkpoint sequence successfully, with and without an autosave.

### Live-document identity

I also independently tested the analyzer's admission behavior.

| Evidence defect | D1 | D2 |
|---|---|---|
| Incorrect document path | INCONCLUSIVE | INCONCLUSIVE |
| Empty document path | INCONCLUSIVE | INCONCLUSIVE |
| Changed document-root identity | INCONCLUSIVE | INCONCLUSIVE |

**An absent file does not constitute proof of document identity.** The exact live-document check remains mandatory.

If SFM cannot provide the expected full document path for an unsaved session, the observer must refuse and the run must end. Saving the session to overcome that refusal is outside the authorization.

The checkpoint comparisons remain periodic. They cannot establish that a transient file appeared and disappeared entirely between checks. This residual limitation is proportionate to the previously accepted design.

## 4. C — Shot at time zero

**PASS — limitation explicitly accepted.**

This is the most important evidentiary distinction in Revision 5.

A shot beginning at zero can cause document time and shot time to coincide. That does not prevent D1 from testing scale evaluation across two distinct playhead positions.

It does restrict which timing conclusions D1 can support.

### Independent synthetic verification

I constructed 24 synthetic observations from the packaged sample data and exercised the unchanged offline analyzer with a zero-start shot.

| Scenario | D1 | D2 |
|---|---|---|
| Document and shot coincide, channel time differs | CONSISTENT | PASS |
| Document, shot and channel times all coincide | CONSISTENT | PASS |
| Scale-channel clock incorrectly follows the distinct document tick | INVESTIGATE | PASS |
| Zero mapped channel tick | INCONCLUSIVE | INCONCLUSIVE |
| Incorrect reverse-time mapping | INCONCLUSIVE | INCONCLUSIVE |

For the first successful scenario, the analyzer reported:

```json
{
  "document_and_shot_distinguished": false,
  "shot_and_channel_distinguished": true,
  "mapped_ticks": [75000, 85000]
}
```

For the fully coincident scenario, both distinction flags were false.

These are synthetic results demonstrating analyzer behavior. They are not native findings.

### What D1 can still establish

With a zero-start shot, D1 can establish whether:

- The observed scale chains have the expected structure.
- Scale-channel clocks agree with the mapped ticks at the sampled positions.
- Authored values reach expression inputs exactly.
- Expression arithmetic satisfies the one-float32-ULP allowance.
- Physical scale equals the expression result exactly.
- Static values remain stable across playhead movement.
- The keyed challenge produces distinguishable authored and physical values.
- Returning to the original tick reproduces the expected result.
- A distinct channel-time mapping, when present, is followed correctly in this fixture.

### What D1 cannot establish

When document and shot time coincide, D1 cannot distinguish:

- An implementation using document time from one using shot time.
- Correct handling of nonzero shot offsets.
- Correct behavior under arbitrary clip retiming or nested time transformations.

If channel time also coincides, D1 cannot distinguish which of the three clock domains an implementation actually uses.

Agreement remains useful evidence of observed evaluation consistency. It cannot establish clock-domain selection where the candidate clocks have identical values.

### Adjudication against the original investigation

**This limitation is acceptable.**

The original D1–D2 investigation concerns scale-channel behavior, evaluation consistency, physical scale and skeletal composition in the bounded unrigged case.

A nonzero shot offset would strengthen the timing evidence, but its absence does not invalidate those central measurements.

D2's static skeletal-composition investigation remains intact.

There is no justification for another fixture redesign or an additional diagnostic phase to force clock separation.

## 5. Mandatory final-report qualification

The unchanged analyzer already provides the relevant `time_domains` fields in `analysis.json`. Its console verdict alone does not display those distinctions.

Therefore, the eventual native report must explicitly include both clock-domain flags alongside the D1 verdict.

If document and shot time coincide, use a qualification such as:

> **D1 CONSISTENT — observed fixture only.** Document and shot time coincided throughout the observations. Their distinction remains untested. The result establishes evaluation consistency at the sampled mapped times and grants no clock-domain exemption.

If channel time also coincides, explicitly add that channel-clock selection remains untested.

This is a reporting requirement. No Revision 6 package is necessary to satisfy it.

## 6. Preservation of accepted safeguards

The comparison against Revision 4 confirms that the following remain intact:

- Scene-read-only observer and fresh execution namespace.
- Full hashing of all six housekeeping files.
- Verified backups and protected-file comparisons.
- Exact active-document identity.
- Permanent STOP enforcement.
- Strict admission of 24 observations.
- Required safety evidence and Undo fields.
- Complete scale-chain verification.
- Exact copied-value comparisons.
- One-float32-ULP allowance restricted to expression arithmetic.
- Static world-placement and chain-identity checks.
- D2 limits of **0.001 units and 0.01°**, inclusive.
- No automatic restoration.

The package contains 62 test methods, including 18 Python-3-only inventory-tool tests. I inspected the new regression tests and independently exercised the relevant offline logic. I did not rerun the complete observer-dependent test suites or the installation-check command.

## 7. Owner authorization prerequisites

The previous authorization was consumed by the Revision 4 attempt. Revision 5 requires separate authorization for one fresh run.

Before starting:

- Confirm current independent backups of irreplaceable sessions.
- Confirm no unsaved work, running editing tools or pending Steam maintenance.
- Preserve the entire Revision 4 evidence directory.
- Use the verified Revision 5 package.
- Require successful `check`, `pre` and `ready` in order.

**Approved run directory**

`E:\SFM_U0B_Scratch\d1d2-run-r5-01`

**Required live document identity**

`E:\SFM_U0B_Scratch\d1d2-run-r5-01\sessions\d1d2_scratch_r5.dmx`

The latter file may initially be absent on disk.

### Exact execution boundaries

| Boundary | Approved scope |
|---|---|
| Installation | Existing working SFM installation |
| Session | One new disposable blank session |
| Map | `ctf_gorge` only |
| Character | One stock TF2 Engineer, unrigged |
| Shot | One, left at its original start |
| Editor | Motion Editor during observations |
| Times | Two distinct, nonzero mapped sample times |
| Observations | Exactly 24, in the prescribed order |
| Checkpoints | Startup, completed setup, completed observations |
| Changes | Documented manual fixture steps S1–S6 |
| Exit | Without saving |
| Completion | Post-check and qualified offline analysis |

All existing STOP and REVIEW procedures apply.

No alternative map, forced shot offset, session save, CPM invocation, production-script modification, Undo, retake, automatic restoration or D3–D4 work is authorized.

---

## Final determination

Revision 5 adequately addresses the three setup problems encountered during Revision 4. The revised procedure preserves the integrity of the bounded scaling investigation and appropriately limits its timing conclusions.

No further preparation revision is required before Owner authorization.

I did not launch SFM, execute the observer, modify files or initiate D3–D4.

**Final status: APPROVED FOR OWNER-AUTHORIZED REVISION 5 RUN.**

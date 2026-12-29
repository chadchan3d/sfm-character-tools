# D1–D2 scale diagnostic: readiness checkpoint

Checkpoint of 2026-12-27, recorded in Git on 2026-12-28. **Status: Revision 5 approved and prepared; the run was postponed by the Owner
before Source Filmmaker was started. There are no observations and no D1 or D2 result.**

## 1. Purpose and authority

A read-only native diagnostic of how SFM evaluates bone and model scale on one stock, unrigged character. It gathers evidence for a later
decision on scale support in the Character Preset Manager and Pose Library. It permits no product change by itself.

- **D1** tests scale channels and their evaluation at two different mapped times.
- **D2** tests whether the unrigged skeleton's transforms compose as predicted (limits 0.001 units and 0.01°, inclusive).
- **D3 and D4** (rigged characters) are a separate, later decision. They are not authorized.

Authority: Astra's "SFM Character Tools design review", Section 3, Stage A, which takes precedence over Neon's investigation and proposal.
Reviewed product baseline: v1.1.0, `1aaf8efa761096769a3975021b2775e2450cc842`.

The review's binding results: approve the narrow performance item N1; revise the other work packages before assignment; SC3 (scale ratio rule)
deferred; P2 rejected as proposed. **No work package is authorized for implementation.** Scale gates may not be relaxed on this evidence alone.

## 2. Revisions

| Revision | Package SHA-256 | Outcome |
|---|---|---|
| 1 | `17bf5e93edb19c22374950d6f0fcd7a91bf55122483e0b5587904cb03b691b24` | superseded |
| 2 | `ea73f0c68dd9772b4073a8e559931036712f8c2ca999a2f72c0be0ff0fbc0a6a` | Astra: corrections required |
| 3 | `44e73077fa1aabd249a7168996caacfe45ebe57da8d4c789cbc5de47a2dbc041` | Astra: NOT APPROVED, four findings |
| 4 | `c56a566a1148bd02072a467050d6b16f5e75d8e8bf57b8d73b146f449e1d1a97` | Approved; its one run stopped during setup on 2026-12-27, before checkpoint 2. No observations. Preserved |
| **5** | **`3af7a413b6608ebd03003bb764c1db7ad94aa8026c0088e7b888f9f1f941a7f5`** | **Astra: APPROVED FOR OWNER-AUTHORIZED REVISION 5 RUN. The Owner authorized one run; not started** |

Revision 5 differs from 4 only in setup: the stock map `ctf_gorge` is loaded, a scratch-session file that is not yet on disk is accepted and
recorded, and the shot stays at its original start. Observer, analysis and limits are unchanged. Tests: 62/62 on Python 3; 44 passed and 18
skipped on SFM's Python 2.7.

## 3. Current state

| Item | State |
|---|---|
| Package | `E:\SFM_U0B_Scratch\phase0-d1d2-scale-diagnostic-prep-r5-20261227` and its ZIP (local, not in Git): 17 files, listed in `MANIFEST_SHA256.txt` |
| Run folder | `E:\SFM_U0B_Scratch\d1d2-run-r5-01`, run ID `f8cf123817414f0f924cf4944512e33a` |
| `check`, `pre`, `ready` | passed on 2026-12-27 at 01:00 |
| Checkpoints 1 to 3, observations, sessions | none |

**`ready` must be repeated before starting.** SFM was started afterwards for the Updater's native qualification. Its files were restored and
compared as identical, but `ready` itself was not run again. If it refuses, stop and report: `pre` cannot be repeated in this run folder, and a new
folder needs a new approval.

## 4. Boundaries of the authorized run

- One new disposable blank session, map `ctf_gorge`, one stock unrigged TF2 Engineer, one shot at its original start, Motion Editor.
- Two different nonzero mapped sample times; exactly 24 observations in the approved order; all three checkpoints.
- No saving, Undo, Character Preset Manager, production-script change, other map, repeated observation, or D3–D4. Exit without saving.
- All STOP and REVIEW rules apply. If SFM does not report the expected document path, the run ends.
- The report must state both `time_domains` flags. If document and shot time coincide, it must say that their distinction is untested.
- Stop after the post-check and offline analysis, for independent review.

## 5. Next action

Only when the Owner says they are ready, with about 90 minutes: confirm session backups, closed editing tools and no pending Steam maintenance;
verify the package; repeat `ready`; then start with checkpoint 1.

## 6. External records

Kept locally by the Owner, not in Git.

| Document | SHA-256 |
|---|---|
| Astra, SFM Character Tools design review | `bce7cb3ab24c24819c59e0cc09d1239f802cc93cd1c99f7e83dfc299123f0f3a` |
| Astra, D1–D2 Revision 2 safety review | `2c4f9d1f8ae6de85cc3ac544101bce794039eb5e4e315aaa5bbc7119e6af74a6` |
| Astra, D1–D2 Revision 3 final verification | `0b3bfd46410d794bc030010b0d771defef606aa2b885a2c88a276c271823226c` |
| Astra, Revision 4 and Revision 5 final reviews | delivered to the Owner as messages |

# Phase 0 D1/D2 native scale diagnostic: review package, revision 5

**Status: prepared, not run.** Running it needs Astra's review and separate Owner authorization. Revision 4 was run once
(`d1d2-run-r4-01`, 2026-12-27) and ended during setup, before checkpoint 2, with no observations. See below.
Baseline: v1.1.0, `1aaf8ef`. Controlling specifications: Astra's Revision 2 safety review, which accepts
the use of the existing SFM installation for one run, and Astra's Revision 3 final verification (findings A-D).

| Read in this order | Content |
|---|---|
| `1_FIXTURE_SETUP.md` | How the Owner builds the disposable scene |
| `2_EXECUTION_AND_ACCEPTANCE.md` | Steps, 3 checkpoints, 24 submissions, stop rules, acceptance criteria |
| `3_SAFETY_CHECKLIST.md` | Protections, known SFM writes, residual risks |

Also here: `observer/`, `offline/`, `tools/`, `schema/`, `tests/`, `sample/` (synthetic, **not SFM evidence**) and
`MANIFEST_SHA256.txt`.

## What changed from revision 4

Only what run r4-01 showed to be wrong in the setup, plus the names (`r5`).

| Run r4-01 showed | Correction | Evidence or test |
|---|---|---|
| SFM needs a map before a model can be added (Owner report). The setup named none | Setup S1 loads `ctf_gorge` | EC1, the accepted Engineer run, had it loaded although its procedure did not say so: SFM wrote `usermod\maps\graphs\ctf_gorge.ain` at 07:38:10 on 2026-11-10, between EC1's starter file (07:37:21) and its observation (07:39:55) |
| SFM had the scratch session open under the right name and folder, but wrote no starter file. Checkpoint 2 could only STOP | `run_tool.py`: checkpoint 2 also accepts "no starter file" and records it. A file that appears, changes or disappears after that is a STOP | `test_r5_an_absent_starter_is_accepted_and_bound`; it fails on the revision 4 tool |
| The only shot cannot be slid (Owner report) | The optional step is removed | Revision 4 already allowed for this. `test_r5_the_whole_procedure_with_the_shot_at_zero` runs that case from start to end |

**An absent starter file does not weaken the identity check.** The observer still refuses, writing nothing, unless SFM itself
reports the open document as `<run>\sessions\d1d2_scratch_r5.dmx`, and it records that name in every take.

**The observer, the analysis and the schemas are byte-identical to revision 4**, and so are all limits, verdicts, labels,
stop rules and timeouts. The documented commands now include `-B`, so that Python writes nothing into this folder.

## Where the stricter D1 rules come from

- **Expression readers:** the OT1 run listed them natively: output channel, input channel, `DmeAnimationSet.operators`.
- **New scale controls:** CPM's qualified creation check found one key at time 0 on the input, and a mode 1 output with
  one empty float layer. The S0 runs show the same shape with mode 3. Those are the two known output shapes.
- **Readers of controls, channels and transforms have not been listed natively.** The expected ones follow from recorded
  attributes. If SFM has another harmless reader, D1 and D2 will be INCONCLUSIVE and the report will name it.

## Unresolved, and only SFM can answer

- Why SFM wrote a starter file in EC1 but not in run r4-01 is unknown. Both cases are now handled.
- With the shot at 0, document time and shot time are the same. D1 cannot tell those two clocks apart, and the report
  says so. No other D1 rule and no D2 rule depends on it.
- The observer does not record the map. The report will state it as the Owner's observation.
- The selection getters, `HasOverrideParent` and `IsDirty` have not been observed natively in this repository. If any is
  unreadable, the first take is `NOT-OK` and the run ends there.
- `GetAbsPosition` may itself be a composition. D2 would then confirm SFM's scene-graph rule, not the rendered mesh.
- "Add Scale Control To Models" is a separate SFM command. It is not covered.
- Menu locations and timeline gestures are from general SFM knowledge, not from repository evidence.

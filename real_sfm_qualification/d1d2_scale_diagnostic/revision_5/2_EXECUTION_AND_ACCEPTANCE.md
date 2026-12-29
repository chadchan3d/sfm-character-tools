# Execution procedure and acceptance criteria

**Do not start without separate authorization.** This uses the existing SFM installation.
- `<kit>` is this folder. `<run>` is `E:\SFM_U0B_Scratch\d1d2-run-r5-01`.
- `TOOL <command>` means `python -I -B <kit>\tools\run_tool.py <kit>\tools\config.json <command>`, run in a normal
  Windows console, never inside SFM.

## Before SFM

1. Complete the "Before" part of `3_SAFETY_CHECKLIST.md`.
2. `TOOL check` must print `CHECK PASS`. It writes nothing.
3. `TOOL pre` must print `PRE PASS`. It creates `<run>`, the baselines and the backups (about 0.3 GB).
4. Immediately before starting SFM, `TOOL ready` must print `READY`. Otherwise do not start SFM.

A command that ends in an error, prints `FAILED`, or prints nothing is a failed check, not permission to continue.

## In SFM

1. Start SFM the usual way. Open nothing. If it offers to load an autosave, follow "Recovery prompt" in the checklist.
2. **Checkpoint 1:** `TOOL during` must print `CONTINUE (checkpoint 1 of 3)`. No scratch session may exist yet.
3. Do Setup S1: the session, the map, the Engineer, the Motion Editor, T1 and T2.
4. **Checkpoint 2:** `TOOL during` must print `CONTINUE (checkpoint 2 of 3)`. It accepts the exact starter file, or no
   starter file, and the session's own autosave. It records the starter's hash, or that there is none; that state must
   not change afterwards. The observer refuses to run before this has passed, or in any document but the scratch session.

**If a checkpoint prints `REVIEW`:** SFM rewrote one of the three "probable" files, or a recovery marker appeared. Pause.
Look at each item named. If you accept them, `TOOL during reviewed` completes that same checkpoint; it accepts only what
was shown. If not, exit without saving.

**If a checkpoint prints `STOP`:** the run is over. `STOP.json` is permanent, and no later result can clear it.

## Observations

For every label, wait until the viewport has settled, then submit this block in the Script Editor **twice**. Change only
the label (and once, the animation set name). Do nothing in between:

```
execfile(r"E:\SFM_U0B_Scratch\phase0-d1d2-scale-diagnostic-prep-r5-20261227\observer\D1D2_Observe.py", {
    "__name__": "__main__",
    "D12_OBSERVER": r"E:\SFM_U0B_Scratch\phase0-d1d2-scale-diagnostic-prep-r5-20261227\observer\D1D2_Observe.py",
    "D12_RUN": r"E:\SFM_U0B_Scratch\d1d2-run-r5-01",
    "D12_ANIMSET": "engineer1",
    "D12_LABEL": "BASE-T1"})
```

Each submission passes a new dictionary, so the observer leaves no names behind in the Script Editor. It refuses, writing
nothing, if it is run any other way, if the label is not the next one planned, after a `STOP`, or after a `NOT-OK` take.
A refusal because of a mistyped label changes nothing: correct the label and submit again.

| # | First do | Playhead | Label |
|---|---|---|---|
| 1 | Nothing: the Engineer as created | T1 | `BASE-T1` |
| 2 | Setup S2 (pose) | T1 | `REF-T1` |
| 3 | Setup S3 (add scale controls) | T1 | `FRESH-T1` |
| 4 | Setup S4 (model scale) | T1, not moved | `MODEL-T1` |
| 5 | Move the playhead | T2 | `MODEL-T2` |
| 6 | Move the playhead | T1 | `MODEL-T1R` |
| 7 | Setup S5 (bone scales) | T1, not moved | `COMB-T1` |
| 8 | Move the playhead | T2 | `COMB-T2` |
| 9 | Move the playhead | T1 | `COMB-T1R` |
| 10 | Setup S6 (timing challenge) | T2 | `KEYED-T2` |
| 11 | Move the playhead | T1 | `KEYED-T1` |
| 12 | Move the playhead | T2 | `KEYED-T2R` |

At 4 and 7, also note whether the character visibly changed size as expected. A screenshot into `<run>\evidence` is
welcome.

**Each summary line must show** `OK`, `editor=Motion Editor`, `selection=READ`, `bones=72` and `problems=0`. `t_shot` and
`t_chan` must not be 0. `T1` and `T1R` must show the same ticks. A different `@` clock is a **finding**, not a stop.

**Stop, exit without saving, and report if:**
- a checkpoint prints `STOP`, or fails to run;
- a line shows `NOT-OK`, another editor, or `selection` other than `READ`;
- the observer refuses for any reason other than a mistyped label;
- SFM offers to recover an autosave, applies a rig, hangs or crashes;
- a setup step does not work as described, or a step was done out of order.

Never save, open another session, use Undo, click the **CPM** button, or run any Scripts-menu tool. Never retake a label or
delete, rename or replace an evidence file. A run with a wrong step is kept as it is; a new run needs a new folder and a
new authorization.

**Finish:** after all 24 submissions, **checkpoint 3:** `TOOL during` must print `CONTINUE (checkpoint 3 of 3)`. Then exit SFM
and choose **No** when asked to save. If the run ended early, skip checkpoint 3 and just exit.

## After SFM

1. `TOOL post`, once SFM is closed. It must print `POST PASS`. On `REVIEW`, look at each item, then `TOOL post reviewed`.
   Then review the result with the checklist. It cannot pass after a `STOP` or without all three checkpoints.
2. `python -I -B <kit>\offline\analyze_d1d2.py <run> --out <run>\evidence\analysis.json`

## Acceptance criteria

The evidence is **admitted** only if all of this holds. Otherwise both results are INCONCLUSIVE:
- exactly takes 1 and 2 of the 12 planned labels: 24 files, no others; no `STOP`; `POST PASS`;
- one run, SFM process, document, shot, clip, animation set, model and 72-bone skeleton throughout, and the pinned model
  path and checksum (the checksum if SFM exposes it);
- in every take: selection, all six Undo fields, unsaved-changes flag, Motion Editor mode and key digests present and
  valid, not merely equal; the exact scratch document;
  nothing changed while reading; the playhead at the mapped time; a reversible, nonzero clip mapping;
- both takes of a label identical, key digests included; no key changed where only the playhead moved;
- T1 and T2 are different times, and every return reaches exactly the same tick.

### D1: scale-channel timing and evaluation

| Verdict | Requires |
|---|---|
| **CONSISTENT** | From FRESH onward, exactly three complete chains (model, upper arm, hand), the same elements throughout: control > mode 3 keyed float channel > `lerp` expression > output channel > that bone's own scale. Every reader of every element is a known owner. The output has one of the two shapes SFM is known to make: mode 1 or mode 3, with one empty layer. Every clock equals the mapped tick, ordinary transform channels included. Expression input equals the authored value **exactly**; result equals `lerp` within **1 float32 step**, the only allowance; physical scale equals the result **exactly**. Every return reproduces. In the challenge, authored and physical values both differ on the model and the upper arm, and T1 keeps its earlier values |
| **INVESTIGATE** | The structure is known, but a readable clock differs or a value is stale. The report names the channel and both ticks |
| **INCONCLUSIVE** | A missing chain, an unreadable input, an unknown mode or shape, an unexplained reader, feedback, or an edit or challenge that was not the planned one |

A clock difference never justifies an exemption. Pass mode is reported only for a mode 1 **output**, and the report
says separately whether that output went through the timing challenge. If there is none, that branch is untested.

### D2: skeletal composition

`P_child = P + rotate(Q, S * p)`, `Q_child = Q * q`, `S_child = S * s`, with the model's scale applied once at the start.

| Verdict | Requires |
|---|---|
| **PASS** | Maximum error at most **0.001 units and 0.01 degrees** in REF, MODEL and COMB: per edge from observed parents, from the model down, from every partial boundary, and when predicted from REF's local pose. Two independent calculations agree. Local inputs are exactly those of REF in all static observations. The model keeps REF's world position and orientation, within the same limits, under the same scene nodes. MODEL and COMB share exactly one model scale; only COMB scales bones, and only the two intended ones. The scale controls are verified by D1, and their chains consist of the same elements from FRESH to COMB-T1R. Repeats at T2 and after the return agree with the first. Every applicable wrong formula misses the limit on at least one edge |
| **FAIL** | An edge exceeds a limit |
| **INVESTIGATE-DRIFT** | Every edge passes, but accumulated error exceeds a limit |
| **INCONCLUSIVE** | A wrapper, override parent, rig, unknown operator, silent local change, or a failed or unverified scale control; a repeat that contradicts the first; a model that moved in the world; a scale chain whose elements changed; too small a pose change; or a wrong formula that cannot be told apart |

The wrong formulas are: no scale, model scale omitted, model scale doubled, bone scales omitted, parent's own scale
only, and a bone's own scale applied to its own offset.

A clock-only D1 finding does not by itself block D2. The timing challenge is reported but never counts for D2.

**What a good result permits:** designing the observed case only. It does not qualify a write, a rig, animated scale,
other editors, a reopened session or a clock exemption, and it does not identify the cause of the Workshop report.
D3 and D4 remain unauthorized.

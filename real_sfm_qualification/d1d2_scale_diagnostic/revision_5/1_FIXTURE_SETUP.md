# Disposable fixture setup (Owner, in SFM)

One new session, one official map, one TF2 Engineer, one shot, never saved. Never use File > Open or the recent-files
list. These steps change the scratch scene and its Undo history; that is expected.
Do them only as `2_EXECUTION_AND_ACCEPTANCE.md` calls for them.

## S1. Scene

1. **File > New.** Name **`d1d2_scratch_r5`**, folder **`<run>\sessions`**, preset **Blank** if it asks. SFM may write
   a small starter file into the chosen folder, and the dialog may open in your normal sessions folder. **Check the
   folder before confirming.** The run accepts only the file `<run>\sessions\d1d2_scratch_r5.dmx`. If you confirmed
   another name or folder, stop and report; do not delete anything.
2. **Load the map `ctf_gorge`** (an official TF2 map: right-click the empty viewport > **Load Map**). SFM needs a map
   before it can add a model. Load no other map, and wait until it has finished. The map plays no part in the
   measurements. Leave the shot where it is: run r4-01 showed that it cannot be slid.
3. In the Animation Set Editor: **+ > Create Animation Set for New Model >** `models/player/engineer.mdl` (TF2).
   Apply no rig. Note the exact name, for example `engineer1`.
4. Switch to the **Motion Editor** and stay there for the rest of the run. Select the **whole** time range (infinite
   time selection), so each edit applies at every time.
5. Choose two playhead times inside the shot and write them down: **T1**, about 2.5 s, and **T2**, about 3.5 s.
   Return to exactly the same frame each time.

## S2. Pose (after BASE-T1)

| Control | Change |
|---|---|
| `rootTransform` | Move at least 50 units and turn about 45 degrees. Stay within about 500 units of the origin |
| `bip_pelvis` | Move at least 5 units, for example a crouch |
| `bip_upperArm_L`, `bip_lowerArm_L` | Turn each at least 30 degrees |

After REF-T1, never move or turn anything again. The analysis requires every later local transform to be identical.

## S3. Scale controls (after REF-T1)

On `rootTransform`, `bip_upperArm_L` and `bip_hand_L`: right-click > **Add Scale Control To Transforms**. Do not touch
the new sliders yet. If the command is missing for any of them, stop. Add no other scale control.

## S4. Model scale (after FRESH-T1)

At T1, set `rootTransform_scale` so that the model is about **1.5** times its size. The exact value does not matter;
the summary line prints it as `rootTransform=`. It must not be 1.0, and it must not change again until S6.

## S5. Combined scale (after MODEL-T1R)

**Without moving the playhead:** set `bip_upperArm_L_scale` to about **1.25** and `bip_hand_L_scale` to about **0.8**.
Leave the model scale alone. Neither value may be 1.0.

## S6. Timing challenge (after COMB-T1R)

1. Move to T2. Set a **short** time selection around T2. **T1 must lie outside the entire selection: outside the solid
   part and outside both falloffs.** Zoom the time ruler until you can see that the left falloff begins after T1. If you
   cannot arrange that, stop.
2. Change `rootTransform_scale` to about **2.0** and `bip_upperArm_L_scale` to about **1.7**. Leave `bip_hand_L_scale`.

Both controls must now read differently at T1 and T2, and at T1 they must still read what they read in COMB-T1. This case is reported separately and says nothing about support
for animated scale.

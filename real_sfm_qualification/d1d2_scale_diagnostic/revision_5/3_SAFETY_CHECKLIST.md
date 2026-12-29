# Preservation and safety checklist (existing installation)

**What this can and cannot promise.** The tools detect changes; they do not prevent them. Nothing here stops SFM from
writing to its own folders. The protection is: the diagnostic writes nothing there, small folders are backed up, and
any unexpected change stops the run for good.

## Protected data

| Protected | Comparison | Backed up by `pre` |
|---|---|---|
| `usermod\scripts` (production tools, authority code) | SHA-256 of every file | Yes |
| `usermod\cfg` (Master, sidecar, settings) | SHA-256 of every file | Yes |
| `platform\scripts`, `platform\config` | SHA-256 of every file | Yes |
| `Documents\SFM Character Preset Manager` (presets) | SHA-256 of every file | Yes |
| `E:\SourceFilmMaker Sessions` (56 GB), `usermod\elements` | SHA-256 up to 1 MiB; above that size, time, and both 64 KiB ends of session files | **No** |
| Files directly in `game` and `usermod`, including sessions | As above, but the six listed files below always by full SHA-256, whatever their size | Only the six listed files |

Not compared: the content folders inside `usermod` (materials, models, sounds, workshop files), Steam's own files, and
sessions stored elsewhere. Add any such session folder to `protected` in `tools\config.json` before review.
`pre` also keeps verified copies of the six files below. The registry text it saves is a record, not a usable backup.

## Writes SFM itself is expected to make

| Item | Basis | Treatment |
|---|---|---|
| `usermod\cfg\config.cfg`, `usermod\demoheader.tmp`, `usermod\tf2_playerstats.dmx` | **Proven:** the only files put back across the 7 earlier runs with records | A readable **rewrite** continues. Deletion, unreadability or creation is a STOP |
| `platform\config\ingamedialogconfig.vdf`, `serverbrowser.vdf`, `steam_appid.txt` | **Probable:** last modified on 2026-12-21, the day SFM was last used; earlier runs did not watch these folders | A readable rewrite pauses for **REVIEW**. Deletion, unreadability or creation is a STOP |
| Starter session, `.autosave` copies | Earlier runs | Only `d1d2_scratch_r5.dmx` and its own autosave, in `<run>\sessions`. SFM may also write no starter, as in run r4-01. A starter that changes, disappears or first appears after checkpoint 2 is a STOP, as is anything else |
| Map caches: `usermod\maps\graphs\ctf_gorge.ain`, `usermod\maps\soundcache\_master.cache` | **Seen:** the first was written during EC1 on 2026-11-10, the second when SFM was last used with a map | Not compared: they lie in a content folder. SFM rebuilds both. They hold no session or setting |
| Registry key `HKCU\Software\Valve\Source Filmmaker` | Holds SFM's dialog state | Compared as text; a change is reported only. A failed query is a STOP |
| `*.sfm_autosave.loc` recovery marker | Name found in SFM's `ifm.dll`; location unknown, none found now | `pre` and `ready` refuse if one exists in nine likely folders, or if one of those folders cannot be read. One that appears later pauses for REVIEW, or is a STOP if it is in a protected folder. Any recovery prompt overrides a clean scan |
| New `.pyc` files, crash dumps, `session_presets.json`, anything else | Possible | **Unexpected: STOP** |

The installed CPM Quick Launch script runs at startup and adds its button. Neither of its two files contains a
file-writing call. The Preset Manager itself does write, so it must not be opened.

## Residual risks

| Risk | Precaution | What remains |
|---|---|---|
| The scratch session is created in, or saved over, a real session folder | Unique name, checked by `pre`; checkpoint 2; the observer refuses any other file | The starter file is written before checkpoint 2 can see it. The unique name prevents an overwrite |
| SFM loads a user autosave after an earlier crash | `pre` and `ready` look for the marker; "Recovery prompt" below | The marker's folder is unknown, so it could be missed |
| SFM crashes during the run | Nothing in the scene matters; the backups exist | A crash dump, and a recovery offer for the scratch session at the next start: decline it |
| SFM changes settings or window layout | `config.cfg` is backed up; do not rearrange windows | Small layout changes in the registry |
| Other installed scripts or Workshop content run at startup | Checkpoint 1 | An effect outside the compared folders would not be seen |
| An unproven read call crashes SFM | It happens in the first observation, before any work | As for a crash |
| Loading the map makes SFM rewrite `usermod\modelsounds.cache`, last written on 2026-11-07 | EC1 and the last use of SFM, both later and with a map, left it alone. Checkpoint 2 follows the map, before any observation | The run would STOP |
| A session file above 1 MiB changes but keeps its size, time and both ends | None by default; set the root's mode to `hash` for certainty, which is much slower | Very unlikely |
| SFM keeps a known file locked, or puts its own recovery marker in a protected folder | A locked file is retried for about 2 seconds | The run would STOP although nothing is wrong. That is the intended, cautious outcome |
| Something other than SFM changes a protected file | Close other tools; start SFM right after `ready` | The run stops and is reviewed |

## Before

- [ ] Owner authorization for **one** run
- [ ] The configured session folders cover every folder you work in
- [ ] **Your own backup of irreplaceable sessions is current.** The tool does not make one
- [ ] SFM, the updater and any session-editing tool closed; no unsaved work
- [ ] No Steam update or file verification of SFM pending
- [ ] `MANIFEST_SHA256.txt` matches the reviewed package
- [ ] `check`, `pre` and `ready` passed, in that order

## Recovery prompt

If SFM offers to load an autosave: **leave the prompt open** and note the file it names. Copy that `.autosave` file to
a safe folder outside SFM. If it cannot be copied, leave the prompt open and decide with the preparer. Otherwise decline,
exit SFM, and report. Never delete a recovery marker. Whether declining removes the file is not known.

## During

- [ ] Checkpoints 1, 2 and 3 printed `CONTINUE`, in order. There is no fourth
- [ ] Every `REVIEW` item was looked at before `during reviewed`
- [ ] No other session, preset, rig, Scripts-menu tool, save or Undo

On `STOP`, or if a checkpoint cannot run: no further observation. Exit without saving, run `post`, and change nothing else.
A later clean result does not clear it.

## After

- [ ] Exited without saving; no `sfm.exe` left; `post` run and `evidence\post.json` kept
- [ ] `POST PASS`, no `STOP.json`, three `checkpoint_N.json` files
- [ ] Every item in `post.json` under `differences` and `review` looked at by the Owner
- [ ] **Nothing is restored automatically.** The backups are in `<run>\pre_run`. Restoring any file, including the
      three proven ones, is an Owner decision
- [ ] The run folder is kept, whatever the result

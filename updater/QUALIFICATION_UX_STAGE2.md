# SFM Control Group Updater: installation UX Stage 2, offline qualification

Authority: the Owner's Stage 2 authorization (2026-12-27), under Astra's Installation Process Detection and Waiting
Amendment, revision 2 (`2658fe6a…`). Parent commit `9f36c3ecb3e65fa59b0bcf8ff6a1284221ef48d6` (Stage 1, accepted by Astra).

**Not built, not run with real SFM or Steam, not installed, not released.** The published releases, their signatures and
earlier results are unchanged. All corrections ship together in the next full software patch.

## Behavior

| Area | Change |
|---|---|
| Waiting | One authorized request may wait for Source Filmmaker and the SDK Launcher to close: 750 ms between checks, two consecutive CLEAR results, extra guidance after 10 s, expiry after five minutes. It hands over to the worker at most once. Cancel, Close, UNKNOWN, expiry, another page or changed evidence end it. While it waits nothing is locked, backed up, recorded or installed |
| Before the handoff | The window compares the physical data folders, the installed TXT, a chosen file, the prepared files and, for published data, the local release record with what was reviewed. The worker repeats these checks |
| Backup | `backend._activate` saves and verifies the previous TXT before any transaction exists, for every replacement. No flag, consent exception or caller can skip it. The backup is verified again and held open, protected from changes, until the replacement ends. `--backup-txt` is accepted and has no effect |
| Recovery | The process state is checked again under the installation lock, before reconciliation. Recovery starts only when the user chooses Recover |
| Messages | Editor, launcher, both and uncertain are distinct everywhere, including the final check after an update or a no-op. Refusals say whether a backup exists. An operation that ended without a result no longer claims that nothing was installed |

The defect corrected in `worker.py`: when its own process check was not CLEAR, the backup was skipped without a message and
the installation went on. If the next check was CLEAR, the TXT was replaced without the promised backup.

## Results

| Check (disposable installations) | Result |
|---|---|
| Updater groups A to K, M, N, O, Q, U, W, W3, X | PASS, 264/264: 263 existing cases and one new (X3a2, launcher after an update) |
| Group V, new: backup, evidence and process gates in the worker and backend | PASS, 38/38 |
| Groups Y and Y2, new: the real window with real workers | PASS, 44/44 |
| Detector, `test_process_gate.py` | PASS, 16/16 |
| Workshop Setup suite | PASS, 99/99 |
| Menu launcher, `test_menu_launcher.py` (SFM's Python 2.7) | PASS, 17/17 |
| Removal of 19 safeguards, one at a time | 19 detected |
| `test_production_trust.py` | FAIL, 16/20. See below |
| Groups W4 (queries GitHub) and P (needs a built application) | NOT RUN. Required in Stage 3 |

**Production trust.** The two historical failures remain. Two more identity checks now fail because the authorization requires
changing the files they pin: `backend.py` ("unchanged since base") and `recovery.py` (`c60565de…`). The test was not
changed. Every check of keys, signatures and trust passes, and `official.py` is byte-identical to Stage 1. Release
qualification must decide the new pins.

**Superseded expectations.** U10 to U12 (manual "Finish Update") are replaced by groups Y and Y2. J, Q32, W, X1, X3, U1, U6,
U9, U13 to U15, U22 and U24 keep their assertions with the approved wording or stricter conditions. U24 now allows the inert
`hooks` module in the window, because the shared detector imports it, and requires every seam to be unset.

**Failed attempts.** First run of group Y stopped on a wrong assumption in Y6c (the window never offers a TXT that is already
installed). Q32 failed once on the old wording. An early helper in `official.py` was moved to `backend.py` to keep that
file unchanged. The first removal run used the wrong shell. One removal survived until Y4c also covered late RUNNING and
UNKNOWN answers. The final results above are from after these corrections.

## Interpretations for the Owner and Astra

1. Any change to the local release record after preparation refuses published data, even a harmless one.
2. A transaction already started keeps its recovery path without a new backup. One started by an earlier Updater may have none.
3. "Try Again" and "Replace Groups" after a stop are new authorizations. They reuse the prepared data, checked again.
4. The SFM folder cannot be changed while an offer, a confirmation or a wait is open. Cancel first.
5. The reminder under the three actions is replaced by the amendment's guidance. The published-version offer now mentions the backup, a rebuild says that none was needed, and the minimum window height is 620.

## Known limits

- Real SFM, the SDK Launcher, Steam, a non-English Windows and the frozen application are untested here.
- Process checks cannot prevent a later launch (limitations L-A and L-F).
- If writing a backup fails partway, the incomplete file stays in the Backups folder. It is never reused or reported as a backup.
- An unexpected program error after the backup is reported without naming the backup.
- `run_l1.py` still cannot stage its software fixture from this repository. The accepted fixture was reused, as in Stage 1.

## Stage 2 focused corrections C1 to C4 (offline source and tests only)

Authority: the Owner's Stage 2 Focused Corrections authorization, after Astra's independent review of `ff234d28…`
(**ACCEPT WITH CONDITIONS**). The sections above describe that commit and are unchanged; where they differ, this section
is current. **Not built, not run with real SFM or Steam, not installed, not released.** The findings were taken from the
text of the authorization. Astra's separate review document was not available to the implementer.

| Item | Correction | Deciding tests |
|---|---|---|
| C1 authorization | A preparation reports the SHA-256 of its `prepared.json`. `install` requires it (`--prepared-sha`) and refuses any other record. The confirmed TXT must also be the one the preparation recorded, before consent or any exception to it is considered | Z1, Z2 (with controls), Z4 |
| C2 reporting | The backend result has a `replacement` state: `not_started`, `restored`, `complete` or `uncertain`. It and the verified backup's details survive any catchable exception. After any failure that may have left a transaction, the window reads the installation status before it offers an action. A worker that ends without a result is reported as uncertain. A backup is verified again when it is reported: available, missing, changed or not checkable | Z3, Z5, Z6 |
| C3 ownership | A worker belongs to the operation that started it until its result has been used once. Nothing can start over an unused result. Close shows the unread result of an update or a recovery and leaves the window open; the next Close closes it. An unread preparation is removed | Z7 |
| C4 responsiveness | The final file check runs on a background thread with size limits, a 30 second limit and a stop signal. Cancel, Close and expiry work meanwhile, and a late answer is ignored. The worker's own checks are unchanged | Z8 |

The transaction schema, move order, recovery rules and backup rules are unchanged. `prepared.json` is unchanged too; only
its digest is reported.

| Check (disposable installations) | Result |
|---|---|
| New groups Z, Z2, Z3, Z4 (C1 to C4) | PASS, 54/54 |
| Groups V, Y and Y2 | PASS, 82/82 |
| Updater groups A to K, M, N, O, Q, U, W, W3, X | PASS, 264/264 |
| Detector | PASS, 16/16 |
| Workshop Setup suite | PASS, 99/99 |
| Menu launcher | PASS, 17/17 |
| Removal of 33 safeguards, one at a time (19 earlier, 14 new) | 33 detected, all by an explicit failed assertion |
| `test_production_trust.py` | FAIL, 16/20: the same four checks as at `ff234d28…` |
| Groups W4 and P | NOT RUN. Required in Stage 3 |

**Production trust.** The test, its pins and the signed inventories are unchanged. Two failures are historical. The other
two pin `backend.py` and `recovery.py`, which the Stage 2 authorizations required changing (`recovery.py` is not changed
again here). The full-patch qualification must decide the new pins.

**Failed attempts.** The full regression gave 399 of 400: U24 pins the window's imports, and the window now uses the
standard `threading` module. U passed 22/22 after that was allowed. Before it, the first runs of Y, Y2, Z and Z2 failed
because the harness did not wait for the background check, and because some test edits to `prepared.json` changed nothing.
Three removals raised exceptions, and one survived, until the tests asserted them directly. Only test files and the
checksum list changed after the full regression; every changed group was run again (U, Z, Z3, Z4).

**For the Owner and Astra.** (1) `install` now requires `--prepared-sha`; a caller that omits it is refused. (2) Closing
the window just after an update finishes shows its result first. (3) After an update that ended without a result, the window
says that a backup may exist but was not confirmed. (4) An exception that no code can catch, such as a killed process, still
loses the backup details; the file itself stays. (5) If the final file check is still reading a prepared file when the
request is cancelled, Windows may keep that file, and the window then names what was left.

## Stage 2 closure corrections C2a and C4a (offline source and tests only)

Authority: the Owner's Stage 2 Final Closure Corrections authorization, under Astra's Stage 2 Final Correction Acceptance
Review of `6bf7183e…` (**ACCEPT WITH CONDITIONS**; C1 and C3 closed). Only `gui/app.py` changed in the program.

| Item | Correction | Deciding test |
|---|---|---|
| C2a backup attribution | When nothing was replaced, the backup is described as the TXT from before this update, and "The Updater did not replace your TXT" is said separately. The backup is never called the current TXT, because the user may have edited that file since | Z6g: V8a through the window. The newer edit stays, the backup and its location are reported, nothing says that the edit is in the backup |
| C4a validation limit | The 30 second limit is checked before any answer is used, finished or not | Z8e (read at 30.1 s) and Z8f (30.0 s, after a wait): stopped, no worker, backup or transaction. Z8g (29.9 s): the update continues, once |

| Check | Result |
|---|---|
| Groups Z2, Z3, Z4 (window: C1 to C4, C2a, C4a) | PASS, 38/38: 34 earlier cases and 4 new |
| Groups U, Y, Y2 (window) | PASS, 66/66 |
| Detector | PASS, 16/16 |
| Each correction undone in a copy | Both detected (Z5a, Z8e) |
| `test_production_trust.py` | FAIL, 16/20: output byte-identical to the one at `6bf7183e…` |

The other groups, the Workshop Setup suite and the menu launcher test were not repeated: Astra ruled another complete
campaign unnecessary, and none of the program files they test changed. Z5, Y7 and Y11c keep their assertions with the new
wording. The test-only worker can now be released from a hold. No attempt failed in this pass.

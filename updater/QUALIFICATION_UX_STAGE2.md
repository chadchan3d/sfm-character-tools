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

# Installation Process Detection and Waiting Amendment

**SFM Character Tools · Astra · Proposed revision 2 · Awaiting Owner approval**

**Applies to** Workshop Setup (`SCT_Setup.exe`, including Manage Installation) and SFM Control Group Updater (GUI and worker).  
**Reviewed baseline** `chadchan3d/sfm-character-tools` at `1a19306f263060950ed417ca48d04e500d84ec53`.

Revision 2 proposes only the Owner’s release-policy correction to approved Revision 1 and the corresponding final integration check in §7. Sections 1–5 and all existing qualification tests remain unchanged. Implementation, builds, native execution, distribution changes, signing, merge and publication each remain subject to separate Owner authorization.

## 1. Effect and limits

This amendment adds **one visible, cancellable wait for one explicitly requested installation** between consent and protected activation. Only a verified `CLEAR` permits progression. The application must still pass every authoritative check.

Read Updater Blueprint R2 C3–C12 and §F with the Final Architectural Ruling A3, Offline Updater v1 Contract Amendment §§2–6 and L Implementation Authorization Card §§1–2 and 6. This text qualifies only the process-query mechanism, foreground waiting, consent exceptions, backup requirement, associated messages and deciding tests. In particular, the wait below is the sole polling exception to Offline §2.1 step 2, §3.1 and L card §1. The refusal language in §5 replaces the unconditional step 6 message.

Keep the original Blueprint, rulings, amendments, Ledger and historical results intact. Retain the offline, single-account, local NTFS boundary, existing path and writer exclusions, one protected Updater backend and limitations L-A and L-F. Process checks cannot prevent a subsequent launch. Live overlap remains unsupported.

No service, launch interception, idle monitoring, background network polling, process termination, Steam job breakaway, environment changes or alternate launch path is permitted. R15, CPM, Normalizer, authority and sidecar formats, transaction schema, activation order and production trust remain unchanged.

## 2. Shared process decision

Use one locale-independent Windows detector in both products on the supported Windows 10 or later x64 systems. The reference method is a process-only Tool Help snapshot with Unicode enumeration. Do not parse localized command output. Return a status, diagnostic reason and any matched executable names and PIDs.

| State | Required evidence and action |
|---|---|
| **CLEAR** | A complete, valid enumeration contains the caller's PID and neither blocker. Only this state permits progression. |
| **RUNNING** | A valid enumeration contains `sfm.exe`, `qsdklauncher.exe` or both. Identify the editor and SDK Launcher separately. Each blocks even without a visible window. |
| **UNKNOWN** | Snapshot failure, empty or incomplete enumeration, missing caller PID, unusable identity, unexpected termination, timeout or other uncertainty. Refuse and disarm. Retain any observed blocker details without claiming complete visibility. |

Match exact basenames case-insensitively across the machine, including multiple instances. Do not infer identity from substrings, parentage, Steam status or window titles. Setup, Updater, its worker, Steam and similarly named programs do not block by themselves. A matching basename blocks even if its full path cannot be opened. Failure of optional window or path inspection cannot negate a known match or invalidate otherwise sufficient enumeration.

Validate normal enumeration completion, release all handles and keep test substitution inaccessible in production. Caller presence is a sanity check only.

## 3. Installation authority and consent

Show the destination and consequences before authorization. Preparation may run with SFM open within the existing private preparation boundary. Opening a tool, checking availability, previewing a file or observing closure grants no installation authority.

| Operation | Action that permits one installation |
|---|---|
| Setup install or update | **Install** or **Update / Reinstall** after review of the package, target and replacement notice. |
| Get Published Version | **Download and Install** for the selected release. Require **Replace Groups** as well if replacing modified or unrecognized TXT. A recognized official destination retains its separate-confirmation exception. |
| Update Using SFM's TXT | The explicit update action authorizes rebuilding from the captured active TXT. Never rewrite that TXT. Preserve the verified no-op path. |
| Choose Another TXT File | Require **Replace Groups** for different bytes. An explicitly selected, verified byte-identical import retains its existing exception. Preserve the external file unchanged. |

These are the only exceptions to additional replacement confirmation. Neither waives a required backup. Bind the request to the operation, physical installation, reviewed destination snapshot or hash, captured source, prepared identity, release identity where applicable and granted consent. Block target changes or invalidate the request before accepting them. Changed evidence requires fresh review and any required consent. Never silently substitute a new source or destination.

**Recovery and removal stay manual.** Recover, Finish Installation, Uninstall and Finish Uninstall require their own explicit action and existing confirmations. A blocked attempt ends. Closure never resumes it. Unresolved operations retain priority over new installation.

## 4. Waiting and handoff

1. After authorization and preparation, inspect again. A fresh `CLEAR` may proceed directly to revalidation. `RUNNING` opens the waiting screen. `UNKNOWN` ends the pending request and requires explicit retry.
2. While waiting, keep the operation and destination visible, explain automatic continuation and offer **Cancel** and window Close. Hold no installation lock. Start no backup, transaction or installed write. Keep the UI responsive. Ignore Steam's Running or Stop indicator in every process decision.
3. Require consecutive fresh `CLEAR` observations after a blocker. Either blocker resets the count. Any `UNKNOWN`, cancellation, close, navigation, invalidation or expiry disarms the request. Ignore stale callbacks and delayed results. Discard private preparation safely or report cleanup failure. Never persist armed consent across restart.
4. Revalidate the same request and check expiry before a single handoff. Serialize cancellation and dispatch so cancellation accepted first prevents dispatch. Show the active phase immediately on handoff. Existing worker supervision, busy-close and interruption rules then apply.
5. Recheck process state in the backend independently of UI observations. A late refusal ends the attempt. Preserve evidence and require deliberate retry or recovery. Never retry a dispatched operation automatically.

### Engineering defaults

| Setting | Initial value |
|---|---|
| Interval between process checks | 750 ms |
| Readiness after waiting | Two consecutive complete CLEAR observations |
| Additional guidance if a process persists | About 10 seconds |
| Maximum armed wait | Five minutes from entering the wait, without resetting on status changes |

Qualification may refine timings and sample count with recorded evidence. Retain a finite expiry, at least two separate successful checks after waiting, immediate disarming on uncertainty, cancellation and every backend gate. Expiry requires fresh explicit authorization. Elapsed time never proves closure.

## 5. Protection, backup and reporting

**Updater.** Keep all three actions in the bounded worker. Revalidate captured bytes, destination, signed software compatibility and applicable official signature, sequence and conflict rules, including changes to the local release record during waiting. Preserve pre-lock and post-lock process gates, including no-op verification. Recovery must check before locking and again under lock before reconciliation. Retain exclusive protection, identity checks, no-clobber journaled moves, rollback, conflict preservation and final correspondence verification.

**Every actual Updater TXT replacement requires a verified user-accessible backup** under `usermod/cfg/sfm_character_tools_backups/`. Enforce this in the worker/backend regardless of GUI flags or consent exceptions. Before replacement, establish CLEAR and eligibility, create or reuse a verified copy of the exact confirmed previous TXT, and bind its digest to the destination being replaced. Never overwrite a backup. Transaction storage remains a separate safeguard.

An indeterminate, skipped, failed or mismatched required backup ends the attempt. A later CLEAR cannot revive it. A verified no-op or rebuild that leaves the TXT in place needs no replacement backup. If an identical import actually moves the old TXT out and installs another copy, it still requires a backup. Preserve recovery of already-started transactions under C12.

**Setup.** Retain the single worker, installation and legacy locks, unresolved-Updater exclusion, checks before locking, under lock and before writes or removal, reviewed snapshot checks before and after the verified installer TXT backup, and final installed-file verification. Resume an interrupted install only from the exact recorded package and file map, including helper and generated manager. Preserve later edits, TXT and backups on removal. Setup completes interrupted work forward. It offers no general program rollback.

**User messages.** Give this guidance before installation and during a wait, adapting the tool name as appropriate.

> Save your work. Close Source Filmmaker and the SDK Launcher normally. Keep Setup open and leave both closed until Setup finishes. Steam may still show Running. Do not click Stop in Steam. It may close Setup too.

Name only detected blockers. A persistent process may still be closing. Do not diagnose a hang from elapsed time. On UNKNOWN, say that Windows could not confirm closure, explain what stopped and offer diagnostics and explicit retry. Distinguish a saved or reused backup from a completed replacement. Report its location, any incomplete operation and the safe next action. Claim success only after verification. On both verified completion and no-op, preserve the Updater restart warning for a non-CLEAR final check, distinguishing a detected process from uncertainty. Never infer that the editor opened from a launcher-only or UNKNOWN result.

## 6. Qualification and release boundaries

**One full SFM Character Tools software patch.** Develop and qualify Workshop Setup and Control Group Updater independently. Record the source commit, build environment, revision, exact file hashes, evidence and Owner disposition for each candidate. Component acceptance qualifies only that component. Neither correction may be published separately or as an intermediate release.

Package the corrected shared detector in both applications, the corrected Workshop Setup, the Updater GUI and worker, and the mandatory backup-safety correction together in the next full patch. The software ZIP and its matching Workshop package form one release. Both must pass the final integration check in §7 before either may be published.

- **Setup** must bind to the exact full-patch software ZIP containing the qualified Updater bundle. Identify the new helper separately, regenerate and verify both hash-bound launchers and the four-file Workshop staging tree. Retain previous exact recovery artifacts and instructions.
- **Updater** requires the complete frozen GUI, worker and dependencies as one L-5 bundle. Verify pinned sources, production trust, sanitation, runtime closure and the complete path, size and SHA-256 manifest. The historical 965-file bundle is the comparison baseline.
- **Distribution** remains governed by the Single-ZIP Distribution Amendment and Release Adjudication Addendum. Preserve the v1.1.0 signed 33-file inventory, signature and listed bytes, the historical 31-file inventory and `data-v1.0.0`. Neither application is covered by the core signature. Verify that signature independently and verify the entire distribution manifest. Preserve existing published assets and tags.

**Any revised distribution identity requires explicit Owner authorization** covering its name, version, relation to the signed core and permitted file changes. A new archive needs fresh checksums, full contents verification and a release receipt. Workshop adoption requires a new approved archive binding and qualification. The exact future software version and any signing decision remain reserved for separate Owner authorization. This amendment approves no inventory change, version, signing or publication.

## 7. Minimum deciding tests

This section is the proposed additional qualification card under Offline §6. Each row states the risk, the qualification or release decision it controls and the minimum evidence. Retain existing suites and phase gates. A failed or missing result leaves the affected decision open.

### Offline and disposable qualification

| Risk | Decision | Minimum passing evidence |
|---|---|---|
| False clearance or false blocker | Shared detector | Exercise each blocker, both, multiple instances, mixed case, windowless processes, self, Steam and near names. Inject failure, partial enumeration, missing self and unexpected end. Verify correct states and stable handle use over repeated scans. |
| Stale or duplicate dispatch | Each UI | At the defaults, RUNNING → CLEAR → CLEAR dispatches once. Reintroduce either blocker between samples. Test UNKNOWN, expiry, target change, Cancel and Close separately before handoff. Late callbacks cause no install, backup or lock acquisition. Closure alone never dispatches recovery or removal. |
| Stale consent | Each installation path | Change Setup destinations, active TXT, external source, preparation or official release record during waiting. Refuse unsafe changes. Exercise both consent exceptions and cancellation before replacement. |
| Backup bypass | Updater qualification | Exercise custom, recognized-official and imported replacements. Force a failed eligibility check followed by CLEAR, omitted backup flag, failed write and digest mismatch. No unbacked replacement occurs. Verify exact backup contents, safe reuse and no-op behavior. |
| Reappearance or interruption | Each backend | Inject RUNNING and UNKNOWN at each applicable gate, including no-op and recovery. Verify phase-correct refusal, no unauthorized active move, retained evidence and accurate messages. Interrupt and recover, repeat recovery, exercise Updater rollback and preserve newer edits. |
| Misleading outcome | Each UI | Check editor-only, launcher-only, combined and uncertain states. Refuse after backup or operation recording and verify the actual effects are shown. For Updater completion and no-op, check the restart warning on both RUNNING and UNKNOWN. |
| Broken packaging or recovery | Each candidate | Verify frozen identities and manifests. Exercise Setup fresh install, upgrade, reinstall, old-helper mismatch, exact-artifact recovery and payload-independent removal. Confirm user files and independent backups survive. |

Retain the Workshop 50-test baseline and Updater L-1 through L-5 regressions. Replace obsolete parser and manual-wait expectations with explicit equivalent or stronger assertions. Real-query fixtures must exercise the new detector. Keep all injection paths test-only.

### Native qualification under separate authorization

| Risk | Decision | Minimum passing evidence |
|---|---|---|
| Language-dependent refusal | Each frozen detector | On at least one non-English Windows installation, demonstrate CLEAR without blockers and correct detection of controlled matching processes. |
| Steam confusion or unsafe continuation | Each application | Launch from SFM's menu. Confirm editor blocking, launcher-only blocking, cancellation and exactly one continuation after normal closure. Verify the real backend refuses installation and recovery while blocked. Record Steam status independently. |
| Incomplete Setup evidence | Setup qualification | Exercise the staged candidate, verify the installed snapshot **before uninstall**, confirm TXT backup and helper identities, then manually uninstall through Manage Installation and verify preservation and restoration. |
| Broken installed data or consumer behavior | Updater qualification | Meet all five L-6 groups under the addendum. Exercise the three actions through the qualified G1 → Candidate C → G1 sequence, both no-ops, exact backups, unchanged external source and CPM/Normalizer acquisition after each installation. |

Use the exact shipping candidates for ordinary production behavior. Reuse prior injection evidence only for unchanged mechanisms under the addendum. Record new results separately, preserve the historical Workshop run 1 CHECK-UPDATE failure and restore the exact pre-test installation and records. No deliberate native overlap or Steam detachment experiment is required.

### Final integration qualification of the complete patch

**Risk and decision.** Separately qualified components can be combined with an old worker, the wrong ZIP or a mismatched launcher. Hold the entire patch until the exact distribution passes as a unit.

1. Verify the complete software ZIP and Workshop staging manifests against the approved identities. Confirm the staged ZIP is byte-identical to the software release candidate, both applications contain the qualified detector, and the GUI and worker match the qualified bundle.
2. Exercise the final ZIP installation and the matching Workshop upgrade. Verify the installed payloads against their respective manifests. From the Setup-installed copy, launch the Updater through SFM’s menu, complete an authorized wait and TXT replacement, and verify the accessible backup, installed data and consumer behavior. A failed required backup must prevent replacement.
3. Record one integration verdict bound to both distribution manifests and the component results. Existing §7 evidence may satisfy individual checks when it covers the same final artifacts and paths. Missing or failed evidence blocks publication of both. Requalify affected checks and repeat the integration check if the distribution changes.

---

**Owner decision requested** — Approve Revision 2’s combined release policy and final integration requirement. Record approval separately against the reviewed revision. No execution or release authority follows from adoption alone.

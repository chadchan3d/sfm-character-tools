# Installation UX correction: Updater milestone record

2026-12-28. **Status: Updater source, frozen Candidate 6 and native qualification ACCEPTED by Astra. Milestone closed.**
Nothing here is released, signed for release, merged to `master`, or installed in a live SourceFilmmaker folder.
This is a summary with identities. The evidence itself stays in the Owner's local archive (`E:\SFM_U0B_Scratch`), listed by SHA-256 below.

## 1. Accepted identity

| Item | Value |
|---|---|
| Accepted commit | `d52c46fbdb7cc890c61948239c851e67e87c0416` (Updater v0.1.1 Candidate 6), branch `installer-ux-stage3c-candidate6` |
| Base | `1a19306f263060950ed417ca48d04e500d84ec53` (`master` and `workshop-installer-v1.1.0`) |
| Frozen bundle identity | `e846f41650fa35f309ed6c3549387a743aa1609854939d6a6376f1eb09166a91`, 965 files (`bundle_manifest.json`) |
| Frozen bundle location | `E:\SFM_U0B_Scratch\stage3c-c6-20261228\build\candidate6` (local, not in Git) |
| Later commits on this milestone branch | documentation only; no product, test or build file differs from `d52c46f` |

## 2. Governing documents

- Blueprint: `updater_qualification/design/SFM_Character_Tools_Updater_Blueprint_R2.md` and the V1 amendments and rulings in the same folder. Unchanged.
- `updater_qualification/design/INSTALLATION_PROCESS_DETECTION_AND_WAITING_AMENDMENT_REV2.md` (Astra), approved in
  `updater_qualification/design/OWNER_DECISION_2026-12-27_INSTALLATION_UX.md`. That decision authorized Stage 1; the Owner authorized
  each later stage, candidate and native session separately.
- Component records: `workshop_installer/QUALIFICATION.md`, `updater/QUALIFICATION_UX_STAGE2.md`.

## 3. Development line

One linear line of 11 commits on `1a19306`. Every earlier candidate is kept as an ancestor.

| Commit | Content | Astra's review |
|---|---|---|
| `d849bd4` | Stage 1: shared process detector; waiting in Workshop Setup | Accept with conditions |
| `9f36c3e` | Stage 1 corrections C1 to C4 | **Stage 1 ACCEPTED** |
| `ff234d2` | Stage 2: Updater waiting, mandatory TXT backup, messages | Accept with conditions |
| `6bf7183` | Stage 2 corrections C1 to C4 | C1, C3 closed; C2a, C4a remained |
| `2f29582` | Closure corrections C2a, C4a | **Stage 2 ACCEPTED** |
| `83269f4` | Candidate 1, bundle `ecf633d5…` | ACCEPTED (Stage 3B) |
| `2ee73d6` | Candidate 2, bundle `22edcd13…`: display scaling, recovery wording | ACCEPTED |
| `7d15468` | Candidate 3, bundle `f82b36b7…`: recovery access | Accepted with conditions C1, C2 |
| `9d0bd72` | Candidate 4, bundle `5a78ae46…`: recovery validation | Accepted; one gap left |
| `f37f9c8` | Candidate 5, bundle `11fb940b…`: recovery bound to the active TXT | ACCEPTED; Phase 2 then required one safety correction |
| `d52c46f` | Candidate 6, bundle `e846f416…`: the process check needs medium integrity | **ACCEPTED**, low-integrity finding CLOSED, no further coding required |

## 4. Accepted behavior

- **Detection:** SFM (`sfm.exe`) and the SDK Launcher (`qsdklauncher.exe`) are found separately through the Windows process API, without
  reading translated command output. An uncertain answer, or a caller below medium integrity, is UNKNOWN and never permits a write.
- **Blocking:** the worker itself refuses install and recovery while either program runs, independently of the window.
- **Waiting and continuation:** after the user confirms, the Updater waits and continues once, by itself, when both programs are closed.
  Cancel ends the wait with nothing changed. A changed installation needs a new review.
- **Backup:** the present animation-group TXT is backed up before it is replaced; without a verified backup nothing is replaced. An identical verified backup is reused.
- **Rights:** the Updater works for ordinary Windows users, without administrator rights (Owner requirement).

## 5. Qualification

**Candidate 6, implementation and safety (Astra: ACCEPTED):** detector 21/21, regressions 186/186, frozen-window process checks 37/37,
worker refusals 40/40, Setup 93/93 (accepted subset of 99), successor trust 25/25.

**Final native qualification (Astra: NATIVE QUALIFICATION ACCEPTED),** existing PC, Windows 10 Pro 19045:

| Check | Result |
|---|---|
| Started from SFM's real menu | PASS |
| Direct install refusal with the real SDK Launcher, both, and SFM | PASS, 3 of 3 |
| Waiting, Cancel, one automatic continuation after SFM closed | PASS |
| Mouse wheel and scrollbar, used by hand | PASS |
| Resizing, used by hand | PASS, the Owner's firsthand verdict; no screenshots of it exist |
| Restoration of the live installation, Steam records, sessions | PASS, 0 differences |

Installs were made only into a disposable copy. The Updater folder of the live installation was exchanged for the test and restored exactly:
paths, contents, times and access rights.

## 6. Accepted limitations and waivers

- **Protection interruption: ACCEPTED LIMITATION.** For about 35 seconds (22:29:30 to 22:30:05) the test's guard was not running, while the
  Updater showed the live folder. Astra's wording, retained: "One worker invocation during an interruption was not identified. No
  evidence of an installation or recovery attempt was found, and the protected installation was independently verified as restored."
  Continuous guard coverage is not claimed: the guard was also down between the stopped attempt and its repeat.
- **Non-English Windows: WAIVED — accepted substitute evidence.** This is not a pass. Execution on such a system remains unverified. The
  waiver covers only the present detector and must be reconsidered if that mechanism materially changes.
- Three FAIL lines in the native logs are test-tool faults and are kept as recorded. One preparation call gave no result; cause undetermined.
- Historical results stay as recorded: production trust 16/20, display layout 23/25, and the Workshop v1.1.0 CHECK-UPDATE failure.
- At low integrity the message asks the user to close both programs, which cannot help there. Minor; no candidate only for this.

## 7. Deferred to the next SFM Tools patch

Full installation into a live folder (published G1 → Candidate C → G1 campaign), Workshop Setup's frozen qualification and upgrade, integrated
recovery, uninstall and rollback, distribution integration and trust reconciliation, signing, publication and release authorization.
Workshop Setup's source evidence is accepted. There will be one unified release, not separate component releases.

## 8. Local evidence

Below `E:\SFM_U0B_Scratch`. Not in Git; the reports and manifests identify everything else.

| File | SHA-256 |
|---|---|
| `stage3c-c6n-20261228\NATIVE_QUALIFICATION_REPORT.md` | `f2635755ae8b545ce4f5c36896459a4feda9c41111e029f52614ef50d24707af` |
| `stage3c-c6n-20261228\EVIDENCE_SHA256.txt` (1,115 entries) | `9ed961febc508d0f83d1df1d3840d104cb6da8307353228c5acaa7ab9739e6e7` |
| `stage3c-c6-20261228\CANDIDATE_6_REPORT.md` | `c8591c007ecde53d2818d60b7c6b86cc44b7a231848f1e5032748f8b1f11ec14` |
| `stage3c-c6-20261228\EVIDENCE_SHA256.txt` (95 entries) | `b400efdeb581ce6603f105c4a1a0e3416be1e49e373f03baa60a537a786e6fcb` |
| `stage3c-p2-20261228\STAGE_3C_PHASE_2_REPORT.md` | `dfb2b7a29e30c6da9128083901ca761c42e7a7400f1c9739c57ea958d37a4d06` |
| `stage3c-c5-20261228\CANDIDATE_5_REPORT.md` | `8db8cdd83a85b62df1172264e72fa2544bb78456e2763022f9152be08cc5601e` |
| `stage3c-c4-20261228\CANDIDATE_4_REPORT.md` | `3be48b68fcf7afb90535a29efc71541c44cfa0f2eed3afcc8e1b7a5a7155473e` |
| `stage3c-c3-20261228\CANDIDATE_3_REPORT.md` | `84640987cc26198b826a5b771d16167b18ae26aae026a4dd1949210ce96298ad` |
| `stage3c-c2-20261228\CANDIDATE_2_REPORT.md` | `d1e67563acf4fe0889836adaa3723c5485f97e91a6158a1975a9779dddcdab51` |
| `stage3c-20261228\STAGE_3C_PHASE_1_REPORT.md` | `b080ad43c002f538d5bd9aeaaadc212b8c0b0ce04d741a01de147089c4afb769` |
| `stage3c-20261228\WAIVER_NON_ENGLISH_WINDOWS.md` | `f660252e0829bbe2816b854e9eda03e58aa63c645cac638fe8b43d20c7266de6` |
| `stage3b-20261228\STAGE_3B_COMPLETION_REPORT.md` | `d0ec30210bec1a349594c91efcabd4842686718b58570e6e108fce9868ee2304` |

The original live Updater folder is also kept as a verified backup by the Owner's decision
(`X:\SFM-Live-Updater-Original-Backup-20261228`, `INVENTORY.json` `481ced24722d91e0b44df18fff7522e2e73b23d0ab2a06e468a9eaca88dcccac`).
Astra's reviews were delivered to the Owner; their verdicts are recorded here, their full texts are external records.

## 9. Next

By the Owner's decision, work returns to the D1–D2 scale diagnostic, when the Owner says so:
`real_sfm_qualification/d1d2_scale_diagnostic/CHECKPOINT_20261227.md`.

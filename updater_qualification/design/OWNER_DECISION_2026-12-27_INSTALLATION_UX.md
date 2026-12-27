# SFM Character Tools — Owner Decision, Installation UX Correction, 2026-12-27

**Status:** Revision 2 APPROVED by the Owner, ChadChan3D. **Stage 1 AUTHORIZED** (offline source implementation and
testing only). **Stages 2 and 3: NOT AUTHORIZED.**

**Repository baseline:** `1a19306f263060950ed417ca48d04e500d84ec53`.

## Approved document

| Document | SHA-256 |
|---|---|
| `updater_qualification/design/INSTALLATION_PROCESS_DETECTION_AND_WAITING_AMENDMENT_REV2.md` (Astra, revision 2) | `2658fe6acfa7cedc94a596f703322ad0abb8718473a899717e649b9c3a3d47a7` |

The committed copy is byte-identical to the reviewed file. Its header still reads "Proposed revision 2 · Awaiting Owner
approval", because the approved bytes are preserved; this record is the separate approval it asks for. The Owner
approved its technical safeguards, qualification requirements and unified release policy.

It is additive. The Blueprints, rulings, earlier amendments, Ledger, release records and historical results are
unchanged, and it supersedes them only where its own section 1 says so.

## Authorized: Stage 1

- The shared process detector used by Workshop Setup and Control Group Updater (section 2).
- Automatic waiting, consent protection and messages in Workshop Setup (sections 3 to 5, Setup parts).
- Focused offline tests (section 7, applicable offline rows) and the related README and user guidance.
- An isolated local development branch.

## Not authorized by this decision

- Stage 2: Updater GUI and worker integration, including the separate backup-race correction.
- Stage 3: builds, native tests, distribution.
- Launching SFM, native Steam experiments, changes to a live installation, release executables or the final
  distribution, signing keys or signed inventories, merge, push, publication or Workshop upload.
- Any change to SFM's launch mechanism or Steam process detachment.
- Changes to CPM, Pose Library, Normalizer, R15, animation-group formats or production trust keys.

There will be one full SFM Character Tools software release, not separate component releases. Stage 1 work on its own is
not a release candidate.

# D1–D2 scale diagnostic: designer handoff

2026-12-28. Start here. This guide adds no requirement and changes no approved text.

## Status

- **Revision 5 is approved by Astra, and the Owner authorized one run. The run was postponed before SFM was started. There are no observations and no D1 or D2 result.**
- `check`, `pre` and `ready` passed on 2026-12-27. `ready` must be repeated before starting.
- D3, D4 and every product change remain unauthorized.

## Reading order

| # | Document | Why |
|---|---|---|
| 1 | `CHECKPOINT_20261227.md` | State, boundaries and next action |
| 2 | `reviews/Astra_SFM_Character_Tools_Design_Review.md`, Section 3 | What D1 to D4 are for, and what a result permits |
| 3 | `reviews/TRANSCRIPT_Astra_D1-D2_Revision_5_Final_Review.md` | The approval in force, its limits and mandatory report wording |
| 4 | `reviews/TRANSCRIPT_Owner_Revision_5_Run_Authorization.md` | The one authorized run |
| 5 | `revision_5/README.md`, then `1_`, `2_` and `3_` | The approved procedure |
| 6 | `reviews/Astra_D1-D2_Revision_2_Safety_Review.md`, `reviews/Astra_D1-D2_Revision_3_Final_Verification.md` | Why the safeguards and admission rules exist |

## Governing authority

1. The Owner's authorization, within the limits of Astra's Revision 5 review.
2. The Revision 5 package. The Revision 2 and 3 reviews are the specifications it was corrected to.
3. The design review, Section 3. It takes precedence over Neon's earlier reports, which are background only and are not included.

**One later decision differs from the design review.** It asks for an isolated test environment. The Owner afterwards chose the existing SFM
installation, and Astra accepted that exception for one run in the Revision 2 review. The package follows the later decision.

## Package identity

- Approved ZIP: `phase0-d1d2-scale-diagnostic-prep-r5-20261227.zip`, SHA-256 `3af7a413b6608ebd03003bb764c1db7ad94aa8026c0088e7b888f9f1f941a7f5`.
- `revision_5/` holds its 18 files byte for byte: 17 listed in `revision_5/MANIFEST_SHA256.txt`, and that manifest
  (`bc5159d216c6b999e8f85c9a26335896b2f63bb751fa599196879162c8a32f80`).
- **`revision_5/` is a reference copy, for reading. Do not run from it and do not edit it.** The approved run uses the original package,
  `E:\SFM_U0B_Scratch\phase0-d1d2-scale-diagnostic-prep-r5-20261227`, on the Owner's computer. `tools/config.json` describes that computer only.
- The files in `sample/` are synthetic. They are not SFM evidence.

## Provenance and gaps

- The three `Astra_*.md` reviews are unchanged copies of the original files; their hashes are in the checkpoint.
- The two `TRANSCRIPT_*.md` files come from the conversation record. Each states its source and limits.
- **Astra's full Revision 4 final review is missing.** Only its verdict is known, as quoted in the Owner's Revision 4 run authorization:
  "APPROVED FOR OWNER-AUTHORIZED NATIVE RUN". It is not reconstructed here. Revision 5 has its own approval.
- The run folders `d1d2-run-r4-01` and `d1d2-run-r5-01` stay on the Owner's computer, because they hold settings, preset backups and file inventories.

## Next action

Only when the Owner says they are ready: follow section 5 of `CHECKPOINT_20261227.md`. If `ready` refuses, stop and report.
Afterwards, stop with the evidence for independent review.

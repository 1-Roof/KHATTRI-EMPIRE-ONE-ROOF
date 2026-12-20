# CH2 Owner-Order Unlist — Execution Record (2026-12-21)

**OWNER ORDER**: "ch2 ka bhi purana data sara unlist" (2026-12-21). Unlist = REVERSIBLE
(never delete) + views preservation = owner's hard condition ("bs views na gayab hon").

## Identity discovery (root-cause journey)
- CH2's REAL channel = **ToonBaaZi** = `UCG_wqLMLmfEoukuYVWfIGgg`, handle
  **@ToonBaaziofficial51296** (token CH2_YT_TOKENS_MAIN manages exactly this channel —
  proven via mine/managedByMe read-back).
- `@toonbaazi` handle = **DIFFERENT channel** `UC5FM9Yf4ABjizKfYhofeV4A` ("Toon Baazi",
  Detective-Mehul riddle series, 19 episodes). Identity UNVERIFIED as owner's; token
  cannot manage it. **NOT touched** — reported to owner for confirmation.

## Executed (run 50675662767, phrase UNLIST-CONFIRM-CH2-ALL-9, GH Actions via
workflow_dispatch on branch ref; executor `scripts/ch2_owner_unlist_executor.py`)

| video_id | title (short) | privacy | views before -> after |
|---|---|---|---|
| Mdg6O0xaF5g | Ep54 Exam Me Top Kaise Kare | public->unlisted | 797 -> 797 |
| Vqil7MrLrq8 | Topper Banna | public->unlisted | 257 -> 257 |
| fCORdhJhB7c | Every Diwali Ever | public->unlisted | 225 -> 225 |
| pW2IZprwGhA | Ep51 Recharge Maangna | public->unlisted | 136 -> 136 |
| 0Os4uZ4OL4U | Ep55 Udhaar Wapas | public->unlisted | 79 -> 79 |
| ZFimCNsG1ME | Ep76 Itch-promo-saanp | public->unlisted | 35 -> 35 |
| qeTfTScrEB0 | Ep34 Plate Ka Size | public->unlisted | 27 -> 27 |
| dMKF3-AarOM | 80 Rupaye Me Hero Cutting? | public->unlisted | 11 -> 11 |
| 61CacUIQcys | Mummy Ka Audit | public->unlisted | 1 -> 1 |

**9/9 ok:true receipts** on main (`state/youtube-unlist-receipts/<id>-ch2owner-50675662767.json`);
every receipt carries request_sha256 (ETag-stable update) + read-back verification.
Views loss = 0 across the set (owner condition PASSED). Platform re-fetch of the channel
page shows no remaining public videos. Unlist is reversible — owner can re-list any/all.

Notes: (a) playlist `PLHsEejHxYhig` ("Babloo Bawaal…") still references unlisted videos —
unlisted stays link/playlist-accessible by design (unlist ≠ delete); removing from the
playlist was NOT ordered. (b) The earlier 24-video test set was already unlisted
(previous receipts). (c) Lane diagnostics evolved through 5 fail-closed rounds
(creds format -> token scope/ownership -> channel identity), each refusal receipted on
main: CH2-LANE-50674476288 (phone-pasted creds), 50674761027/50674958442/50675204892/
50675359601 (channel/ownership mismatch — which uncovered the two-channel identity split).

# ImpactSplit — Portal submission, paste-ready (user clicks; NOT submitted)

Route: portal.genlayer.foundation (signed in) → Submit contribution →
Builder / Intelligent Contracts track. Check "my contributions" first — no
ImpactSplit submission should exist yet; do not submit twice. This is a
new IC with a materially different mechanism from FairDeposit (submitted,
pending review) and FreeTime (submitted): allocation, not escrow dispute.

READY TO SUBMIT (2026-12-16): repo created+pushed, Studionet deploy +
fixture round exercised live and FINALIZED. All links below are real.

## Category
Builders / Intelligent Contracts

## Title / Name
ImpactSplit — evidence-judged grant rounds with capped proportional payout

## Description / Notes (955 chars, form limit 1000)
ImpactSplit is an Intelligent Contract that runs a grant round on-chain. A funder publishes impact criteria, a deadline, a per-applicant cap (bps of pool) and funds the pool; applicants each submit one public evidence URL. After the deadline anyone triggers judging: validators independently fetch every evidence page and score demonstrated impact 0-100 against the published criteria, accepting the leader only if every score is within +/-15 points; embedded instructions in evidence are ignored, placeholder/missing evidence scores 0. The split is deterministic integer arithmetic, not model output: proportional to scores, capped per applicant, excess redistributed water-filling style among uncapped applicants; unallocatable remainder, dust, and all-zero/no-applicant pools return to the funder. Unlike my FairDeposit/FreeTime escrow adjudications, this is many-applicant allocation: no claimant, no requested share, no bond. 13/13 direct tests pass.

## Evidence entries (add both; exact types matter)
1. Type: GitHub Repository
   URL: https://github.com/RezaHdyt/genlayer-impactsplit
   (repo-root URL only, no /tree/ or /blob/ suffix)
2. Type: GenLayer Studio Contract
   URL: https://explorer-studio.genlayer.com/address/0x39459e94Bd21fb1d4B5B7fDF73188d0F17Fe032A
   (if the form rejects that host for this type, use the
   Studio contract page URL or type "GenLayer Explorer Contract" — the
   GitHub Repository entry alone satisfies the at-least-one-evidence rule)

## Extra fields if asked
- Network: Studionet (chain 61999), current v0.4 runner
  (py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0)
- Deploy tx: 0x00994b314644d31975b52f78b9e925850555bbf8676468b19dd6226dacd00c81
- Exercised round is-1: 0.3 test GEN pool, 40% cap, 3 fixture applicants
  (gnu.org philosophy page, IANA example-domains page, example.com
  placeholder control — stable public pages used as fixtures, disclosed
  in README), judged after deadline, payouts + funder return == pool and
  each payout <= cap verified on-chain (scores: IANA 85, example.com 0,
  gnu.org 0 evidence-load-failure; payout 0.12 GEN = 40% cap, 0.18 GEN
  returned). Judge tx: 0xa90ba94009b5510a9288492547bb2dfd8a1809d0297019e3ddd4c25561617055 FINALIZED
- How to try: create_round(title, criteria, duration_seconds, cap_bps)
  with pool as value → apply("is-1", project_title, evidence_url) per
  applicant → after deadline judge_round("is-1") → get_round("is-1") +
  get_applications("is-1", 0, 10). Cancel: cancel_round(id), funder only,
  zero applicants only.
- Tested: 13/13 direct-mode tests (web + LLM mocked: lifecycle, duplicate/
  late/early/double-judge rejections, cap+redistribution 90/10/10 ->
  40/30/30, cap-leftover and all-zero refunds, validator +/-15 band
  replay). genvm-lint hung in the build sandbox (no output, killed at
  60s; lint subcommand 30s) — documented in README, not claimed passed.

## Honest limitations
- Evidence must be public https URLs; 4,000-char excerpt per applicant.
- Scores judge fetched evidence, not verified real-world impact.
- One application per address is Sybil-weak; cap limits capture per
  address, not across addresses.
- Fixture round uses public pages as stand-in evidence, not real grants.

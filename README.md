# ImpactSplit — evidence-judged grant-round allocation

An Intelligent Contract for GenLayer that runs a grant round end to end
on-chain: a funder publishes impact criteria, a deadline, a per-applicant
cap, and a pool; applicants submit public evidence URLs; after the
deadline, validators independently fetch every evidence page and score
demonstrated impact (0–100) against the published criteria; the contract
then splits the pool deterministically in proportion to those scores.

## Why this needs GenLayer consensus

Scoring "demonstrated impact against published criteria" from evidence
pages is a subjective judgment no deterministic contract can make, and the
scores directly move money. ImpactSplit keeps the consensus surface
minimal and explicit:

- **Contract owns:** round state, deadline/cap rules, the equivalence
  rule, the deterministic split arithmetic, and payouts.
- **Validators own:** fetching each applicant's evidence and scoring it
  independently. A validator accepts the leader's scores only if its own
  score for *every* applicant is within **±15 points** (0–100 scale).
- **Model never touches arithmetic:** the split is integer water-filling
  in contract code, so identical scores always pay identical amounts.

## Mechanism

1. `create_round(title, criteria, duration_seconds, cap_bps)` — payable;
   the value is the pool. `cap_bps` caps any single applicant's share
   (4000 = 40%; 10000 disables the cap).
2. `apply(round_id, project_title, evidence_url)` — one application per
   address, before the deadline, max 20 applicants. The funder cannot
   apply to their own round.
3. `judge_round(round_id)` — permissionless, after the deadline, once.
   Validators fetch each evidence page (4,000-char excerpt), ignore any
   instructions embedded in the evidence, and score 0–100 (missing,
   unreadable, or placeholder evidence scores 0).
4. **Split:** proportional to scores; anyone above the cap is pinned at
   the cap and the excess is redistributed proportionally among the
   still-uncapped positive-score applicants, repeatedly. Whatever cannot
   be allocated under the cap — including rounding dust, and the whole
   pool when every score is zero or nobody applied — returns to the
   funder.
5. `cancel_round(round_id)` — funder only, and only before any
   application exists; once applicants are in, the pool cannot be pulled.

Views: `get_round(round_id)`, `get_applications(round_id, offset, limit)`
(paginated, complete records), `get_count()`.

Lifecycle: `OPEN → JUDGED`, or `OPEN → CANCELLED` (zero applicants only).
Late applications, duplicate applications, judging before the deadline,
and double-judging all revert with `[EXPECTED]` errors. LLM output is
parsed defensively (key aliases, string coercion, clamping) with
`[LLM_ERROR]` prefixes so validators disagree and rotate on malformed
output instead of locking it in.

## How this differs from my earlier contracts

- **FairDeposit** (rental-deposit escrow): two parties, one disputed
  deposit, a requested landlord share in bps, adjudicated split of that
  single escrow.
- **FreeTime** (demurrage waiver): two parties, a disputed charge plus a
  carrier bond, a requested waiver share, proportional settlement.
- **ImpactSplit**: many applicants, one pool, no claimant/respondent, no
  requested share, no bond — an *allocation* mechanism. The new parts are
  the multi-applicant scoring round, the ±15-point per-applicant
  equivalence band, and the capped water-filling redistribution with
  funder refund of the unallocatable remainder.

## Tests

13/13 direct-mode tests pass (web + LLM mocked), covering: create/apply/
paginated views, create validation, duplicate + funder application
rejection, late application, judging before deadline, proportional split
without cap, cap + redistribution (90/10/10 at 40% cap → 40/30/30), cap
leftover refund, all-zero-score refund, zero-applicant refund,
double-judge rejection, cancel rules, and validator tolerance-band
replay (within ±15 agrees, outside disagrees).

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest
GENVM_VERSION=v0.6.0-rc14 .venv/bin/pytest tests/direct/ -v
```

`genvm-lint check` (genvm-linter 0.12.0rc1) was attempted in the build
sandbox and hung with no output (killed at 60s; `genvm-lint lint` also
hung at 30s) — the same artifact-download hang seen on earlier builds.
It is **not** claimed as passed. The contract uses the current v0.4
runner pin (`py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0`)
and loads under direct-mode tests on that runner.

## Studionet exercise

`deploy/deploy_and_exercise.mjs` deploys to Studionet and runs one full
fixture round: 0.3 test GEN pool, 40% cap, three throwaway applicants
whose evidence URLs are stable public pages used **as fixtures only**
(gnu.org free-software philosophy page, IANA example-domains help page,
and example.com as the placeholder control) — no new pages are published.
It waits out the deadline, judges, waits for finalization, and verifies
on-chain that payouts + funder return equal the pool and every payout is
within the cap, recording everything in `deploy/deployment.json`.

**Live exercise (2026-12-16):** deployed on Studionet at
`0x39459e94Bd21fb1d4B5B7fDF73188d0F17Fe032A`
(https://explorer-studio.genlayer.com/address/0x39459e94Bd21fb1d4B5B7fDF73188d0F17Fe032A),
deploy tx `0x00994b314644d31975b52f78b9e925850555bbf8676468b19dd6226dacd00c81`.
Fixture round is-1 (0.3 test GEN pool, 40% cap) ran end to end:
create_round `0xd655b1770dd473223d8c99990bc93118e25fc330d2bbabcfc9cde6e9faa6787f`,
judge_round `0xa90ba94009b5510a9288492547bb2dfd8a1809d0297019e3ddd4c25561617055`
(FINALIZED). Validators scored IANA example-domains 85, example.com
placeholder 0, and gnu.org 0 (evidence failed to load for validators —
recorded honestly in the on-chain rationale). Payout 0.12 GEN (exactly
the 40% cap) + 0.18 GEN returned to funder = 0.3 GEN pool, verified
on-chain; full record in `deploy/deployment.json`.

## Limitations

- Evidence must be public https URLs validators can fetch; only a
  4,000-char excerpt per applicant is scored.
- Scores are judgments of the fetched evidence, not verified real-world
  impact; a polished page can outscore a quieter real project.
- One application per address is Sybil-weak by design (no identity
  layer); the cap limits single-applicant capture but not splitting
  across addresses.
- Payouts are external transfers emitted by the judging transaction and
  apply on finalization.

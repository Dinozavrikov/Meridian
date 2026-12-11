# Lab governance (DRAFT, not implemented)

Status: design draft, no code yet. Open questions are at the end. Replaces the earlier "per decision type" scheme.

## 1. What problem this solves

A lab with more than one member needs a way to change what it treats as shared (its principles) and to change the decision rules themselves. This document defines how, with deterministic rules that can be explained to any member in one sentence.

## 2. Two modes

- **Owner mode (default).** The owner decides everything. Nothing is guarded. A new lab starts here.
- **Voting mode.** The owner switches it on with one toggle. From then on principles change only by a vote.

The switch from owner mode to voting mode is made by the owner alone. The switch back is not: it needs a vote of the "Rules" class. Ownership of a lab is never transferred by a vote, only voluntarily by the owner.

Example. A lab has 4 members. Anya opens the principle "Measure humidity once an hour" and presses "Propose a change". She edits the text to "every half hour" and explains why. The others get "Your vote is needed" and choose For, Against or Abstain, with an optional reason. Rules in force at the moment of the proposal apply: all members decide, a majority of votes is needed, at least half must vote, 7 days. If accepted, the principle changes by itself. If rejected or without quorum, the proposal stays in the principle history, because a conflict is also a result.

## 3. Data

All catalogs live in one source, `governance_catalog.py`: decision types, classes, threshold, quorum and term options, electorate options, wording, standing constants. The frontend reads the catalog through an endpoint. Nothing is duplicated.

Tables (5, immutable rows unless noted):
- `lab_governance_rules`: lab_id, version, mode (owner or voting), policies (JSON per decision class), vote_price (integer), created_by_proposal_id (NULL for owner-made versions). The current rules are the maximum version. Created together with the lab; a data migration backfills existing labs in owner mode.
- `governance_proposals`: decision type, target (target_type, target_id), proposer_id (SET NULL on account deletion), rules_version_id, vote_price (frozen copy), eligible_voter_ids (snapshot, only members who can pay at creation and satisfy tenure), proposed_changes (whole new values, not a diff), base_hash, reason, status, voting_deadline, final counters, apply_attempts, last_error. Statuses: voting, applied, rejected, no_quorum, stale, cancelled, failed. A partial unique index on (target_type, target_id) where status = 'voting': one open proposal per target.
- `governance_votes`: proposal_id, user_id, choice, reason. A vote can be changed until the proposal closes. Points are charged once per proposal per voter, not on every change.
- `lab_governed_records`: polymorphic (entity_type, entity_id, state = active or retired). Only worldview for now, not hardwired. Added to POLYMORPHIC_CHILD_MODELS so cascade cleanup and the registry guard test cover it.
- `lab_standing_ledger`: lab_id, user_id, delta (integer), reason, ref, day. The balance is the sum of deltas. Rows are never changed or deleted by the owner.

Also: `lab_members.joined_at`, nullable. Existing members get NULL, meaning "unknown". Tenure checks treat NULL as satisfied. The value is never invented.

## 4. Default rules catalog

| Class | Decision types | Who decides | Threshold | Quorum | Term |
|---|---|---|---|---|---|
| Principles | accept, change, retire | all members | majority | half | 7 days |
| Rules | change rules, switch back to owner mode | all members | two thirds | two thirds | 14 days |
| Contribution (phase 2) | accept someone's contribution | owner and admins | majority | any | 7 days |

Hardcoded floor, not changeable by a vote: the "Rules" class is always decided by all members, threshold not below majority, quorum never "any". Otherwise two of three members could vote themselves sole power.

Voter tenure: 0, 1, 3 or 7 days, default 3.

## 5. Standing points ("participation points")

Purpose: protection against vote spam and bulk-created accounts. All numbers are integers in the catalog. Off by default: the vote price is 0, so nobody sees points until an owner turns the price on.

Accrual (kept even while the price is 0, so a later price does not start everyone from zero):
- Visit: +1 per lab per UTC day, via `POST /labs/{id}/visit` (never a GET), idempotent per day.
- Contribution: +3 per record created in the lab that still exists 24 hours later, at most +3 per day in total. The system does not judge quality: a rare large contribution and a frequent small one weigh the same.
- Balance cap: 40.

Spending:
- Vote price: integer from 0 to 10, set by the owner in a rules version. Default 0. When an owner enables a price, the UI suggests 2.
- Proposal price: vote price x 2 (catalog constant), charged at creation.
- A vote is charged once per proposal per voter, not on every change of choice.
- The owner pays nothing for proposals or votes.
- The price of an open proposal is frozen at creation. A price change applies only to new proposals. Ledger rows are never rewritten or deleted.
- Refunds: only when a proposal ends as `failed` (our fault); compensating ledger rows are appended. No refund for rejected, no_quorum, stale or cancelled.
- No penalties, no resets, no suspension of accrual in this version (decision of 11 Dec). Spam is handled by the daily caps and the 24-hour contribution rule. Reason: someone must decide what is junk, and if that is the owner, he could strip voting power from members who disagree. Revisit when there is real data.

Electorate and balance: the electorate snapshot holds members who satisfy tenure and, when the price is above 0, whose balance covers the vote price at creation. A balance can drop later (spent on another proposal); the vote is then refused with "not enough points". Early close treats every unvoted eligible member as a possible voter.

Honest limit: a patient attacker with many accounts can still farm points. The caps raise the cost; they do not remove the attack.

## 6. Engine

One pure function `evaluate(policy, eligible, votes)`, no database access, integer arithmetic only.
- Turnout: voted * denominator >= n * numerator. Abstentions count for turnout, not for the ratio.
- Majority: for*2 > for+against. Two thirds: for*3 >= (for+against)*2. Unanimous: against == 0. At least one For is always required.
- Early close in three cases: everyone voted; the outcome cannot change even if all remaining voters vote the other way; the threshold cannot be reached even if all remaining vote For.
- At the deadline: no turnout means no_quorum, otherwise the usual count.
- Early close counts every unvoted eligible member as a possible voter, whatever their current balance. This is conservative: someone who can no longer pay simply never votes, and the proposal closes at the deadline.

## 7. Resolution and monitoring

`resolve_if_decided` is the only closer, called by the vote endpoint and by a scheduler job every minute. It locks the proposal row first, then counts and applies in one transaction. There is no intermediate "passed" status.

Before applying, `base_hash` is checked: if the target changed, the proposal becomes `stale`. If applying raises, the transaction rolls back, `apply_attempts` grows, and after the limit the status becomes `failed` so the job stops retrying.

Monitoring: proposals in `voting` whose deadline passed more than 5 minutes ago, and any `failed` proposal. A scheduler heartbeat like the fork worker's.

## 8. Bypass guard

In `before_flush`: if an object is in `lab_governed_records` (state active) and the flush is not marked with the "decision applied" context, `GovernanceViolation` (409) is raised. The marker goes through `session.info`, as `undo_of` does today. This covers PUT, DELETE, undo, restore, permanent delete, lab_id change and any path found later. Required tests: one per bypass path that really performs it.

The guard applies only in voting mode. In owner mode nothing changes.

## 9. Forks and merge

- A lab fork copies a principle as an ordinary worldview record without governance. The copier is the sole owner, in owner mode.
- Merge (the copier sees the difference and accepts or rejects per record, no automatic overlay) goes through one service, `apply_or_propose`, which PUT also uses. `fork_merge.accept` never writes a governed record directly.
- If the copy is governed and the lab is in voting mode, accept creates a proposal. In a single-member lab it closes at once in the same transaction, so behavior is the same as today. In a multi-member lab the endpoint answers 202 and the record stays unchanged until the vote ends; the merge page shows "proposal created, voting".
- Proposed (not yet confirmed): a rejected, stale or no_quorum proposal returns the item to "pending" on the merge page, with the current difference.
- The bypass guard (section 8) stays as a safety net for forgotten paths.
- Notifications: the center computes items from state at read time, so "your vote is needed" and "24 hours left" need no per-day limit. The "at most one per day per branch" rule belongs to the fork-updates email and is not changed.

## 10. Snapshots

Confirmed (11 Dec):
- CAPTURED: `lab_governance_rules`, `governance_proposals`, `lab_governed_records`. EXCLUDED: `governance_votes`, `lab_standing_ledger`.
- Public view of proposals: decision type, target, status and counters only. Proposer, reason, electorate and error text are hidden.
- The anchor leaf prefix `meridian.checkpoint.v1:` stays. It versions the leaf encoding; the snapshot version is already inside `commit_hash`.
- Whether `SCHEMA_VERSION` must be raised is open: only if serialization of existing kinds changes. Adding new kinds is additive, to be proven by a test comparing hashes before and after.

Required first, independent of governance: `verify_checkpoint` must use the stored `schema_version` of the snapshot, not the global constant. With the constant, any future bump would break verification of every old snapshot and anchored evidence.

## 11. Account deletion

Decided (11 Dec): a principle accepted by a vote stays as a collective decision of the lab.
- The record moves to the lab owner (otherwise the user_id cascade deletes it) and the interface shows "former member" as author. Authorship is hidden by a flag, not rewritten.
- `proposer_id` becomes NULL. Votes stay as anonymous counts. The points ledger of the deleted user is removed.
- The deletion dialog must warn about this.
- The future "choice on account deletion" does not apply to principles accepted by a vote, because they are no longer personal text.
- The owner of a lab with other members still cannot be deleted.

## 12. UI

- Settings: one line "Who decides: owner / voting". When voting is on: "A vote costs N points" (only if N > 0) and "How we make decisions" as two or three plain sentences with an Edit button.
- "Principles" tab: active principles, "Your vote is needed" cards with three buttons, a progress bar (voted, needed for quorum, time left), archive of retired principles.
- "Accept as a lab principle" button on a worldview page.
- Principle history as a story: who proposed, why, how people voted, how it ended.
- Notifications: proposal created, 24 hours left (only for those who did not vote), decision made.
- All texts through useT, numbers through ruPluralForm.
- Opening an open_join lab for voting shows a warning that voters need the tenure and points.

## 13. Honest limits

- Vote farming by patient attackers: no technical solution, only raised cost.
- Deadlock: the exit is a fork, which already exists.
- Solo lab: with one member everything resolves instantly (all voted, outcome fixed). The frontend shows plain "Saved"; the server really creates and applies a proposal, so history exists without ceremony.
- In voting mode the owner still pays nothing for a vote; that is a deliberate privilege.

## 14. Decisions and open questions

Decided (11 Dec):
1. Contribution = a record that survives 24 hours, capped per day, plus a visit point.
2. Proposals cost points (vote price x 2).
3. Points are not refunded, except for `failed`.
4. No penalties, resets or accrual suspension in this version.
5. Numbers: balance cap 40, maximum vote price 10, default suggestion 2.
6. Account deletion: see section 11.
7. Merge into a governed record goes through a proposal.
8. Owner mode is the default; switching to voting is one toggle, switching back needs a vote of the Rules class. Ownership is never transferred by a vote.

Also decided (11 Dec):
9. `lab_governed_records` is CAPTURED in snapshots.
10. `SCHEMA_VERSION` is not raised unless a test proves old kinds serialize differently; `verify_checkpoint` uses the stored `schema_version` (patch v0.29.1).
11. After a rejected, stale or no_quorum proposal the merge item returns to "pending" with the current difference.
12. Public view of proposals in snapshots: decision type, target, status and counters only.

Open: none at the design level. Implementation questions go to the stage prompts.

## 15. Stages

- G1: catalog, schema, migration, joined_at.
- G2: engine with property tests (early close never contradicts the result of all possible full outcomes).
- G3: guard with a real test per bypass path.
- G4: API, notifications, scheduler, monitoring.
- G5: UI on the new lab shell (after the lab UX redo).
- G6: documents (ARCHITECTURE, ACCESS_POLICY, this file, features and roadmap pages) and release.

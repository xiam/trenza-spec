# Model: Outbox drainer — advisory lock, entry states, blocked heads, resequencing

> **Spec:** `specs/OutboxDrainer.tla` formalises the reference drainer: the OS
> advisory lock on the client store, the durable outbox entry states, the
> lock-holder-only compaction rule, a blocked head, quarantine, the audited
> purge of `rejected` rows — with its **durable, append-only `purge_audit` row**
> committed in the same transaction as the deletion — the same audited purge of
> the retained `dropped` / `released` history rows, and operator
> resequencing under a new epoch. Update the spec whenever this document's lock, entry-state,
> blocked-head, purge, audit or resequencing rules change, and vice versa
> (consolidated pair; see [`specs/README.md`](../../specs/README.md)).

This is the prose partner of
[`specs/OutboxDrainer.tla`](../../specs/OutboxDrainer.tla). It explains what the
model proves and how it maps to
[`REFERENCE.md` §8.3](../reference/REFERENCE.md) (**Binding 4** — the drainer)
and to [`PROTOCOL.md`](../protocol/PROTOCOL.md) §3.3 (resequencing after a
blocked head), §7.1 (compaction authority), §8.2 (commit-before-send), §9 (the
two-phase admission rule) and §10.4 (quarantine). It is the proof obligation of
Binding 4 (REFERENCE.md §8.3).

## What it models

**At most one lock holder per outbox store.** `Drainers = {1, 2}` are the two
contenders of the reference product: `trenza daemon`, which holds the lock for
its drain session, and the opportunistic drain of `trenza send`, which commits,
tries the lock **non-blocking**, drains if it gets it, and otherwise returns.
`holders` is a **set**, so "at most one holder" is a checked invariant rather
than a typing accident: `AcquireLock` only *adds* the acquirer, and the guard
`holders = {}` is what keeps the set at one member or none. `TryLockFails` is the other
outcome of the same try-lock. It leaves the store unchanged: the entry is already
durably committed and stays eligible for a later drain step. `ReleaseLock` ends a
drain session; `HolderDeath` is process death, where the OS drops the advisory
lock (the takeover path) and the in-flight publish, or its reply, is lost.

**The broker is abstracted to its durable outcome.** `res[i] ∈ {none, accepted,
rejected}` stands for the **exact-result tombstone** of the acceptance index (§10.3),
write-once per entry; `advances[i]` counts how often entry *i* moved the
broker's contiguity cursor. The model complements
[`OutboxReplay.tla`](outbox-replay.md), which checks the admission side (dedup
by `event_id`, the two-phase rule, the epoch transition, the registry). No formal
refinement connects the two. Here the
broker appears only as three facts: an at-most-once durable outcome per
`event_id`, a cursor that advances only on the epoch opener or a Phase B outcome, and a
Phase A failure that writes nothing. `HeadIsNextPosition` checks the position of a fresh
in-flight entry: it is the exact next position, so it passes the broker's sequence check.

**The lost reply.** `BrokerAccept` / `BrokerReject` record the broker's durable
decision and leave the reply in flight; `RecordOutcome` is the drainer learning
it. A `HolderDeath` between the two loses the reply, but not the outcome. After a
takeover and a re-publish, the **same** `RecordOutcome` reads the tombstone, not the
reply, and does not advance the cursor again.

**Durable entry states.** `queued → persisted_local`, then optionally
`replicated_upstream`, then `compacted` (§7.1: only by the lock holder, only after a
compaction-authorizing acknowledgement). `policy` is chosen once per run. Under `local`,
an entry can be compacted from `persisted_local` or `replicated_upstream`; under
`upstream`, only from `replicated_upstream`.
The other states:

| State | Cause | Exit |
|---|---|---|
| `rejected` | a **permanent Phase B** rejection: the broker recorded a rejected tombstone **and** advanced contiguity (§9). | terminal **for the drainer**, which marks the entry and continues with `N + 1`; cleared from the store by the audited operator purge below. |
| `purged` | `trenza outbox purge --rejected [--before <t>] --note <audit-note>`: the audited operator purge of `rejected` rows, and **only** those. The deletion and an append-only `purge_audit` row naming every removed `event_id` are **one transaction**. | terminal. |
| `blocked` | the head failed **Phase A** permanently (`principal_mismatch`, `host_mismatch`, a registry conflict, `authority_invalid`, an unreconcilable stale/gap). Nothing was recorded and contiguity did not advance. | operator resequencing, or quarantine by the after-expiry re-baseline; a blocked head **stops the stream**. |
| `quarantined` | a `queued` or `blocked` entry of the previous epoch after the after-expiry re-baseline (§3.3, §10.4). | operator `release` or `drop` only. |
| `dropped` / `released` | the operator's terminal dispositions (`trenza outbox drop` under an audit note; `trenza outbox release`, which re-publishes as a **new** event), **retained as history**: the row is the disposition's audit row, with the operator who made it (`disposed_by`), and still counts against the bound (§12.1). | terminal for the drainer; cleared from the store by the audited history purge below. |
| `history_purged` | `trenza outbox purge --history [--before <t>] --note <audit-note>`: the audited operator purge of history rows, and **only** those. The deletion and an append-only `purge_audit` row are **one transaction**; the real row also carries each removed row's disposition. | terminal. |

**`rejected` has a legal exit (§8.3).** A `rejected` row is terminal for the
drainer, but it still occupies the store and still counts against the outbox
bound (§12.1) — so without an exit a stream that keeps producing
permanently-rejected events fills up with entries nothing can remove. `Purge`
models `trenza outbox purge --rejected [--before <t>] --note <audit-note>`: one
invocation, one audit note, deleting any non-empty set of the **rejected** rows
(the set abstracts the `--before` cutoff; the model has no time). It is **safe because the
evidence is broker-side**: the broker holds the rejected tombstone for at least the
replay horizon ([PROTOCOL.md §10.3](../protocol/PROTOCOL.md)) and has already advanced
contiguity, so the client-side bytes are not part of a later replay answer.
`PurgeRemovesOnlyRejected` checks that no other state is purged, and
`PurgeChangesNothingElse` checks that the head, the epoch, the
registry cursor, `advances` and every other entry stay the same.

**History rows have a legal exit too.** A `dropped` or `released` row
counts against the bound like every other row of the outbox, so without an exit
each disposition would spend bound capacity for the life of the store.
`PurgeHistory` models `trenza outbox purge --history`: one invocation, one audit
row, deleting any non-empty set of the **history** rows. In an ordinary store a
history row is eligible once no live copy remains on its release chain: a
`dropped` row at once, a `released` row once its replacement is settled. The
replacement is outside this model's entry set. For rows that a bridge mapping reaches,
[`Ingress.tla`](ingress.md) checks settlement and that the mapping has
**actually expired**; the `bridge-recovery` fixtures state the rules on concrete rows.
`HistoryPurgeRemovesOnlyHistory` checks that no other state leaves by this purge: a
`quarantined` row still awaits its disposition.

**The audit has to outlive the rows, so it is in the same transaction (§8.3).**
Every other disposition leaves its subject in the store: a `dropped` entry
survives as `dropped` and carries its operator note in its own `audit_note`
column, and the operator who made it in `disposed_by`. The two purges are the
commands that **destroy their subject**, so a note
attached to the deleted row would be deleted with it — a purge that removed the
only record of itself would not be an audit at all. `Purge` therefore commits an
**append-only `purge_audit` row** — the operator's note, the cutoff, the time,
the operator identity and **every `event_id` removed** — in the **same
transaction** as the deletion. The model carries a part of that
row (`audN` counts the rows, `audRow[k]` is the k-th row's set of removed
entries; the note, cutoff, time and identity are abstracted away) and checks
three things: every purged entry is named by a row that is still there
(`PurgedRowsHaveDurableAudit`), one invocation appends exactly one row naming
exactly what it deleted (`PurgeCommitsItsAudit`), and no later write edits or
removes an earlier row (`AuditIsAppendOnly`). Atomicity is structural: the
deletion and the append are one step.

**Resequencing (§3.3).** After the cause is fixed, the operator prepares a new epoch
with a signed `stream.start` at `(last_epoch + 1, 1)` and either **re-signs** the
blocked entry (`Resequence`) or **drops** it under an audit note
(`ResequenceDrop`). The entries that are then `queued` take
`producer_seq = 2, 3, …` **in commit order**. `OpenEpoch` then opens the epoch at the
broker. Resequencing needs the signing key, so it is a **sender-mode operator command**,
never the key-less drainer (REFERENCE.md §8.3). The model has no keys:
`OnlyOperatorRenumbers` checks that any step which changes `sq` also advances the epoch.

### Abstractions (stated, not hidden)

- The `N` outbox entries are already committed at `Init` (commit-before-send,
  §8.2). Client-side **enqueue** takes a *different* lock — the per-store SQLite
  write lock, one transaction per enqueue — and is not modeled here; the two
  locks are distinguished in [`REFERENCE.md` §8.4](../reference/REFERENCE.md).
- `OpenEpoch` publishes the epoch's already-signed `stream.start` and takes its
  acceptance in one step; that admission is `OutboxReplay.tla`'s. The drainer
  holds **no key** — the opener was signed at commit (or by the operator's
  resequencing command), which is why a key-less drainer can open an epoch.
- Upstream durability (`Replicate`) is an observed broker fact, not a drainer
  step, so it takes no lock.
- A released entry's replacement event is outside the modeled entry set. It is
  a new `event_id`, linked by the held row's `released_as` and, on a native
  event, by `causation_id` = the quarantined one. An `external.*` replacement
  carries no `causation_id`; its link, its atomicity with the held row and the
  bridge mapping's lifecycle are modeled in [`Ingress.tla`](ingress.md).
- A Phase A failure records nothing at the broker. After a lost Phase A reply, the broker
  evaluates the re-publish again, and the outcome can differ.
- The history purge's eligibility is reduced to the row's own state here,
  because a release replacement and the bridge mapping are outside this model.
- The purge takes the store's **SQLite write lock**, like any other client-side
  write (§8.4) — not the drain lock — and is modeled without a lock guard,
  because a `rejected` row is never the in-flight candidate: `RecordOutcome`
  clears `inflight` in the same step that marks it. One `Purge` step is one
  invocation of the command, and it writes exactly one `purge_audit` row.
- The `purge_audit` row's **other columns** — the operator's note, the `--before`
  cutoff, the time and the operator identity — are abstracted away. What the
  claims need from the model is that the row **exists**, is **append-only**, and
  **names every removed entry**; a modeled note string would add state and prove
  nothing further. The audit table is bounded by `MaxOper`, since one invocation
  writes one row.
- The two epoch-advancing paths — resequencing and the after-expiry re-baseline
  — are mutually exclusive within one run at `MaxEpoch = 2`; each is exercised
  on its own branch.

## Transitions

| Action | Effect |
|--------|--------|
| `AcquireLock` | the non-blocking try-lock succeeds: the store's advisory lock is free and one drainer takes it. |
| `TryLockFails` | the other outcome: the contender has already committed, finds the lock held, and returns **without draining** — the store does not change. |
| `ReleaseLock` | the holder ends its drain session voluntarily. |
| `HolderDeath` | process death: the OS drops the advisory lock (takeover) and the in-flight publish or its reply is lost. Every durable fact survives. |
| `OpenEpoch` | publish the epoch's already-signed `stream.start` at `(curEpoch, 1)`; the broker accepts it and the registry cursor moves to this position (§3.3). |
| `Publish` | the **holder** publishes the **head** — the lowest-index still-queued entry of the current epoch. Requires the lock, an opened epoch, no publish in flight, and **no blocked head**. |
| `BrokerAccept` | the broker's durable acceptance: accepted tombstone + contiguity advance, in one transaction; the reply is still in flight (REFERENCE.md §9.2 step 6). |
| `BrokerReject` | a permanent Phase B rejection: rejected tombstone + contiguity advance, so the next position can proceed (§9). |
| `RecordOutcome` | the drainer records the outcome against the entry, reading the **tombstone**. Serves both the first reply and the exact replay that answers a re-publish after a lost reply. |
| `PhaseAFail` | a permanent Phase A failure of the head: the broker records and advances nothing; the entry becomes `blocked` and the stream stops (§9). |
| `TransientOutcome` | a transient outcome (upstream `outbox_full`, fence recovery pending, a lost connection): nothing recorded; the same head can be retried. |
| `Replicate` | upstream durability observed for an accepted entry — the `replicated_upstream` rung (§7). |
| `Compact` | drop the outbox entry: **only** by the lock holder and **only** after a compaction-authorizing acknowledgement under the run's policy (§7.1). |
| `Resequence` | `trenza outbox resequence`: prepare epoch + 1 and re-sign the blocked head and every `queued` successor as `producer_seq = 2, 3, …` in commit order (§3.3). `OpenEpoch` opens the epoch. |
| `ResequenceDrop` | the same command with the blocked head dropped under an audit note; the `queued` successors are re-signed from `producer_seq = 2`. |
| `Rebaseline` | the after-expiry re-baseline, as one abstract step: the client moves to a new epoch, the registry cursor has no baseline until `OpenEpoch`, and every `queued` or `blocked` entry of the previous epoch is **quarantined** (§3.3, §10.4). |
| `Release` / `Drop` | mark a quarantined row `released` / `dropped`: `trenza outbox release <id>` (re-publish as a new event; for a native event, `causation_id` = the quarantined `event_id`) / `trenza outbox drop <id> --note <audit-note>`. |
| `Purge` | `trenza outbox purge --rejected [--before <t>] --note <audit-note>`: delete any non-empty set of the **rejected** rows **and append the `purge_audit` row naming them, in the same step**. The `st[i] = "rejected"` guard stands for the command's refusal of a `queued_client`, `blocked` or `quarantined` row (§8.3). |
| `PurgeHistory` | `trenza outbox purge --history [--before <t>] --note <audit-note>`: delete any non-empty set of the **`dropped` / `released`** rows and append the `purge_audit` row naming them, in the same step. The `st[i] \in HistoryStates` guard is the command's refusal of every other row. |
| `Done` | a fallback stutter for a state with no enabled action. It never fires at the checked bounds. |

## Invariants proved

| Invariant | Meaning |
|-----------|---------|
| `AtMostOneHolder` | **At most one lock holder per store** (Binding 4). |
| `AdvanceAtMostOnce` | An entry consumes a sequence number at most once, also when it is re-published after a lost reply (§10). |
| `StateMatchesOutcome` | A success state (`persisted_local`, `replicated_upstream`, `compacted`) has the **accepted** tombstone; `rejected` and `purged` have the **rejected** tombstone (§7, §9). |
| `PurgedRowsHaveDurableAudit` | Every purged entry — `purged` or `history_purged` — is named by a `purge_audit` row (§8.3). |
| `BlockedWroteNothing` | A **Phase A** failure writes nothing: a blocked entry has no tombstone and consumed no sequence number — which is exactly why its successors cannot be admitted (§9). |
| `CompactedImpliesAuthorized` | **Compaction authority.** A compacted entry had a compaction-authorizing acknowledgement under the run's policy — `persisted_local` for `local`, `replicated_upstream` for `upstream` (§7.1). |
| `BlockedStopsStream` | A blocked head **stops the stream**: while an entry of the current epoch is blocked, every later entry of that epoch is still `queued` (Binding 4). |
| `OrderPreserved` | **No entry is reordered, including across resequencing.** Commit order (the entry index) and position order agree lexicographically at every state (§6.3, §3.3). |
| `HeadIsNextPosition` | While the epoch is open, an in-flight entry with no recorded outcome is at the exact next position, so it passes the broker's sequence check (§9, §10.2). |
| `CursorCountsAdvances` | The contiguity cursor counts exactly the entries that consumed a sequence number in the open epoch, plus the `stream.start` at seq 1 (§3.3). |
| `NoEntryLost` (action property) | Every state change of an entry is one of the legal changes in `LegalStep` (REFERENCE.md §8.3). |
| `PublishRequiresLock` (action property) | A publish starts only while one drainer holds the lock. |
| `CompactionRequiresLock` / `CompactionRequiresAuthorizingAck` (action properties) | Compaction happens only while the lock is held, and only for an entry whose authorizing acknowledgement was already in force (§7.1). |
| `PhaseAAdvancesNothing` (action property) | A Phase A failure advances nothing and records nothing (§9). |
| `OutcomeWriteOnce` (action property) | A recorded broker outcome never changes (§10.3). |
| `ClientEpochMonotone` (action property) | The client's stream epoch never decreases (§3.3). The registry cursor may drop to "no baseline" on expiry — that is the re-baseline, not a regression. |
| `EpochAdvanceKeepsEveryEntry` (action property) | An epoch advance — resequencing **or** the after-expiry re-baseline — keeps every `queued` or `blocked` entry of the old epoch: as `queued` in the new epoch, `dropped`, or `quarantined`. |
| `ResequenceRestoresContiguity` (action property) | Resequencing **restores contiguity**: the entries carried into the new epoch occupy exactly `producer_seq` 2..k+1, right behind the `stream.start` at 1 (§3.3). |
| `OnlyOperatorRenumbers` (action property) | Any step that changes a `producer_seq` also advances the epoch. In this model, only the two resequencing actions change it. |
| `PurgeRemovesOnlyRejected` (action property) | **The purge removes only `rejected` rows** (§8.3). |
| `HistoryPurgeRemovesOnlyHistory` (action property) | **The history purge removes only history rows**: it refuses a `quarantined` row, which still awaits the operator's disposition, and every live or `rejected` row. |
| `PurgeCommitsItsAudit` (action property) | **The audit is committed with the deletion**, for both purges. One invocation appends **exactly one** row, and that row names **exactly** the entries the step deleted (§8.3). |
| `AuditIsAppendOnly` (action property) | The audit table never shrinks and an existing row is never rewritten, so a later purge cannot edit away the evidence of an earlier one. |
| `PurgeChangesNothingElse` (action property) | **The purge moves nothing else.** The lock, the head, the stream epoch, the registry cursor, `advances` and every broker outcome stay as they are, and every entry it did not purge keeps its state, epoch and position. |

## Liveness, stated honestly

The model carries **no fairness constraints** and proves **safety only**. That is
deliberate: the reference product does not promise more than the following, and
a fairness annotation would quietly promise more.

The following is an argument, not a checked property. Assume that (a) the drainer
eventually holds the lock and completes the publish and the record of the outcome for
each head, (b) the broker is eventually
reachable and transient outcomes stop, (c) admission decisions are deterministic, and
(d) the current epoch stays open: the registry entry of the stream does not expire, and
no operator command changes the queue. Then the drain continues in commit order **until
every `queued` entry of the current epoch has reached `persisted_local` /
`replicated_upstream` or `rejected`, or until the head becomes `blocked`.**

The argument stops when an assumption stops:

- After a head blocks, its successors stay `queued` until an operator resequences the
  stream or the client re-baselines it.
- The expiry of the registry entry changes no entry in the store. The entries stay as
  they are until the client reconnects and registers the stream again with a signed
  `stream.start` (`Rebaseline`), before or after a head blocks. This step puts every
  `queued` or `blocked` entry of the old epoch in `quarantined`.
  The drainer never sends these entries. Each one waits for `release` or `drop` by an
  operator.

The non-success states are where the claim stops:

- A **`blocked`** stream makes progress only after operator resequencing or a
  re-baseline. The reference does **not** assume eventual Phase A admissibility: a
  `principal_mismatch`, a registry conflict, or a revoked authority stays
  permanent until a human fixes the cause.
- **`quarantined`** entries reach a terminal state only through operator action
  (`release` or `drop`).
- **`rejected`** is already terminal for the drainer; the stream can continue at
  `N + 1` because Phase B advanced contiguity. The model also has a
  **reachability** fact: a store whose rows are all
  `rejected` can be returned to empty by one audited `purge`
  (`RejectedRows = {}` with every entry `purged`). Nothing forces the operator to
  run the command.

Assumption (a) is itself not guaranteed by the model: `AcquireLock` is enabled
whenever the lock is free, but nothing forces a contender to take it, and
nothing bounds how long `trenza daemon` holds it. In deployment the lock is held
for a drain session and released, and `HolderDeath` shows that a dead holder's
lock is reclaimed by the OS — so takeover is always *possible*. The model proves
that takeover is **safe**, not that it is timely.

## Readings the model fixes

- **A crash mid-drain does not lose the entry.** `HolderDeath` between
  the broker's durable decision and the drainer's record leaves
  `res[i] = accepted` with `st[i] = queued`. When a takeover drainer re-publishes the
  entry, `RecordOutcome` reads the tombstone: the entry reaches `persisted_local`
  with `advances[i]` still 1.
- **`rejected` does not wedge the stream, `blocked` does.** A permanent Phase B
  rejection advances contiguity, so the drainer marks the entry and can publish
  `N + 1`. A permanent Phase A failure advances nothing, so `N + 1` could only be
  a gap: this is the reason for the `~Blocked` guard.
- **Resequencing is a sender-mode command.** It rewrites `producer_seq`, which
  changes the producer-signed core and therefore requires the signing key. The
  drainer never holds it. Resequencing is safe precisely because Phase A
  recorded nothing: no tombstone exists for the abandoned positions (§3.3).
- **Quarantine and blocking are different failures with different owners.**
  `blocked` is a *stream* fault fixed by resequencing; `quarantined` is an *age*
  fault fixed by `release` or `drop`. Neither is ever cleared by the drainer.
- **A terminal drainer state still needs a store-level exit.** `rejected` is one such
  state: the drainer is *done* with the row, but the row keeps the bytes
  and keeps counting against the bound. Phase B already wrote the tombstone
  and already advanced contiguity, so the replay evidence lives on the broker,
  not in the client store. The purge refuses `blocked`
  (nothing recorded, so the entry is the only copy) and `quarantined` (it waits for
  `release` or `drop`).
- **An audit that a purge can delete is not an audit.** The operator's own record — who
  removed what, when, and why — has no broker side: it exists only in the
  client store, and the rows it describes are exactly what the command destroys.
  Thus the audit row is committed in the same transaction.
- **Compaction is the holder's, always.** `Compact` has two independent guards:
  the lock (so the co-located broker and a
  lock-less contender never touch outbox files) and the authorizing
  acknowledgement (§7.1).

## Mutation table

Each row describes an edit of the model and a property that it breaks.
The rows have no committed probe. See
[`specs/README.md`](../../specs/README.md#probes-mutation-and-reachability-rows).

| Edit (mutation) | Property violated |
|--------------------------|-------------------|
| `CanAcquire`: drop `holders = {}` (the lock can be acquired while it is held) | `AtMostOneHolder` |
| `CanBrokerAccept`: drop the `res = "none"` dedup guard | `AdvanceAtMostOnce` |
| `CanRecordOutcome`: drop `res # "none"` (record a state with no broker outcome behind it) | `StateMatchesOutcome` |
| `Compact`: drop `Authorized(i)` (compact from `persisted_local` under the `upstream` policy) | `CompactedImpliesAuthorized` |
| `Compact`: drop `holders # {}` (compact without the lock) | `CompactionRequiresLock` |
| `CanPublish`: drop `~Blocked` (drain past a blocked head) | `HeadIsNextPosition` |
| `CanPublish`: drop `holders # {}` (drain without the lock) | `PublishRequiresLock` |
| `PhaseAFail`: advance the cursor (a Phase A failure consumes a sequence number) | `CursorCountsAdvances` |
| `Resequence`: renumber by **descending** commit order | `OrderPreserved` |
| `Resequence`: do not renumber at all (keep the abandoned `producer_seq`) | `ResequenceRestoresContiguity` |
| `Resequence`: carry only the blocked head into the new epoch | `OrderPreserved` |
| `CanRelease` and `Release`: also allow a `persisted_local` entry | `NoEntryLost` |
| `TransientOutcome`: let the drainer renumber the head | `OnlyOperatorRenumbers` |
| `CanPurge` and `Purge`: also allow `blocked` and `quarantined` entries | `StateMatchesOutcome` |
| `Purge`: delete the rows without appending the `purge_audit` row | `PurgedRowsHaveDurableAudit` |
| `Purge`: append an audit row that names every entry rather than the purged set | `PurgeCommitsItsAudit` |
| `CanPurgeHistory` and `PurgeHistory`: also allow `quarantined` entries | `NoEntryLost` |
| `PurgeHistory`: delete the history rows without appending the `purge_audit` row | `PurgedRowsHaveDurableAudit` |

## Reachability

Each row describes a scenario that the model can reach.
The rows have no committed probe. See
[`specs/README.md`](../../specs/README.md#probes-mutation-and-reachability-rows).

| Scenario |
|----------|
| either contender acquires the lock (neither is privileged) |
| takeover: a contender acquires the lock after the holder's death |
| the non-blocking try-lock fails and the contender returns without draining |
| lost reply: the broker accepted, the entry is still `queued`, the holder is dead |
| the re-publish after the lost reply is answered from the tombstone (`advances` stays 1) |
| compaction under the `local` policy, and under the `upstream` policy |
| `replicated_upstream` reached |
| a permanent Phase B rejection at `N` followed by acceptance at `N + 1` (no wedge) |
| a transient outcome records nothing and the head is retried |
| a blocked head |
| resequencing: the re-signed entry accepted by the broker in the new epoch at `(2, 2)` |
| resequencing with the blocked head dropped under an audit note |
| the after-expiry re-baseline quarantines the previous epoch |
| operator `release` and `drop` of a quarantined entry |
| an audited `purge --rejected` frees some rejected rows and leaves the rest |
| every entry purged: the store returns to empty (`rejected` is not a dead end) |
| an entry is `purged` and a `purge_audit` row still names it |
| two invocations, two rows: the second purge appends its own row and leaves the first intact |
| a quarantined entry is dropped and its history row purged under an audit row that names it |

## Why these bounds

`N = 3` outbox entries, `MaxEpoch = 2` epochs, `MaxCrash = 1`, `MaxProbe = 1` and
`MaxOper = 2` are enough to exercise a head, a successor and a tail-of-stream
entry; both lock contenders; a takeover after death; the lost-reply window and
its idempotent re-publish; a permanent Phase B rejection followed by
continuation; a blocked head with a successor behind it; both resequencing
variants (re-sign and drop) with a real renumbering of two entries; the
after-expiry re-baseline with both operator dispositions; the audited purge, both
as a `--before` subset and as the invocation that empties the store; the history
purge after a disposition; and both compaction policies — while keeping the
state graph fully enumerable: **67,068 distinct states** (266,146 generated),
depth 25. `make check-spec SPEC=OutboxDrainer`
makes the record `build/tlc-evidence/OutboxDrainer.json`. `Release`, `Drop`, `Purge` and
`PurgeHistory` share the `MaxOper` budget; the resequencing actions do not use it.

The results hold for these bounds.
`N = 3` is the smallest size at which resequencing can change the `producer_seq` of
**more than one** entry (the second entry blocks and the third follows it).
`MaxEpoch = 2` admits exactly one epoch advance, by one of the two
remediation paths. `MaxCrash = 1` admits one holder death, which is enough for the
lost-reply window. `MaxOper = 2` lets one behaviour contain two budgeted commands, for
example a disposition and its history purge, or two purges. It also bounds
the **audit table**, since one invocation writes one row: with two rows,
`AuditIsAppendOnly` covers a second purge that leaves the first row intact.
The store-returns-to-empty scenario needs only one `purge` invocation, which clears any
number of rejected rows. `Seqs = 1..(N + 1)` is exactly the
positions one epoch can hold (`stream.start` at 1, data at 2..N+1).

## Reproduce

```bash
make check-spec SPEC=OutboxDrainer
# or a raw TLC run without the project gate, from specs/, after `make install-tla`:
java -XX:+UseParallelGC -cp ../tools/tla/tla2tools.jar tlc2.TLC \
     -config OutboxDrainer.cfg -workers auto -cleanup OutboxDrainer.tla
```

Expected: `Model checking completed. No error has been found.`

<!-- prose-internal: wording only; no rule, action, invariant or bound changes -->

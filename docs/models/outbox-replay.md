# Model: Outbox replay, the publish wire, stream registry, epoch transition, two-phase admission, client-store loss

> **Spec:** `specs/OutboxReplay.tla` formalises the client outbox, the publish
> wire (copies in flight), broker acceptance, the durable acceptance index,
> replay across retention aging, malformed candidates and a
> non-atomic index crash, and recovery after client-store loss (an accounted
> loss of every entry with no finalized broker outcome, a copy that was already in flight or
> reserved surviving the loss, a registry read that writes nothing, and a signed
> opener at the next epoch, after which no copy of an older epoch is newly
> consumed). Update the spec whenever this
> document's commit/send/accept/replay/aging/recovery/store-loss rules change,
> and vice versa (consolidated pair; see
> [`specs/README.md`](../../specs/README.md)).

This is the prose partner of [`specs/OutboxReplay.tla`](../../specs/OutboxReplay.tla).
It explains what the model checks and how it maps to
[`PROTOCOL.md`](../protocol/PROTOCOL.md) §3 (the stream identity contract,
the stream registry, and recovery after client-store loss), §8 (commit-before-
send and its crash points), §9 (broker acceptance and the two-phase admission
rule), §10 (replay, dedup, the epoch transition, the acceptance index), and
§17.2.2 (authenticated recovery: what a transport credential alone can and
cannot do). The model checks bounded stream admission and dedup by `event_id`,
together with the client-store-loss case. A signature is one Boolean field.

## What it models

A wire copy whose `event_id` is not yet consumed gets its decision from **one**
guarded function, `Verdict`: well-formed, out-of-order, foreign-principal,
unsigned, wrong-stream, stale-epoch or gapped-epoch. Thus the safety invariants hold
because the guards reject the bad candidates, not because they are unreachable.

- **`event_id` and the producer key `(stream_id, stream_epoch, producer_seq)`
  are distinct, independent fields.** A candidate is a record
  `[eid, key, sid, epoch, seq, sig]`. Dedup is by `eid`; ordering is by the
  lexicographic pair `(epoch, seq)`; the two are checked independently. A
  **fresh** `eid` at the next position can be accepted even when it is not the
  client's own numbering; a **consumed** `eid` is answered from the index
  (`ReplayDrop`), and a repeated position under a new `eid` is stale. The model does
  not compare the submission identity and the producer key of a repeated `eid`; that
  rule is in PROTOCOL.md §10.3.
- **Commit-before-send and the wire (§8.2).** A committed entry of the normal producer
  reaches the broker only as a **published copy**: `Send` puts a copy of an outbox entry on
  `wire`, and the broker takes the copy from the wire to reserve, tombstone, or
  answer and drop it. At most one copy of an
  entry is in flight at a time. The wire is a separate place from the store,
  which is exactly what makes the store-loss case below honest: destroying the
  store does not recall a copy that is already in the transport.
- **Acceptance is reserve, append, finalize (§9, §17.2).** `Reserve` makes
  the decision for a bound exact-next wire copy **durable** — the reservation —
  and takes the copy off the wire, consuming nothing else; `StreamAccept` appends
  the reserved record to the broker's authoritative log (bound in the reference
  product by [`REFERENCE.md` §9.1](../reference/REFERENCE.md)); `IndexCommit`
  **finalizes** the reservation — the tombstone, the cursor and the consumed
  eid / producer key — in one transaction. The single writer serves one
  reservation at a time (`Cardinality(reserved) <= 1`; the Phase B rejections
  and the registry changes wait for it). A `BrokerCrash` in **either** window marks the index
  in-doubt (`~indexValid`); the reservation is durable and survives. The broker then
  reserves, appends, finalizes and tombstones nothing until `RebuildIndex` — the barrier — finalizes a reservation
  whose record **is** in the stream exactly as `IndexCommit` would have, *from
  the recorded decision*, and **discards** one whose record never landed, with
  nothing to undo. `Consumed` is therefore `idxPairs ∪ rejPairs`: a record is
  consumed when it is finalized or tombstoned, not when it is appended. The authoritative
  index outlives the stream (§10.3), so `AgeOut` removes a retained
  body while its tombstone persists.
- **The stream registry (§3).** Keys `1..2` stand for
  `(actor.id, host_id, store_label)`; key 1 is the modeled producer (`Self`),
  key 2 a contending principal (`Other`). Stream ids `1..2`. Per stream the
  registry holds `keyOf`, `sidState ∈ {free, live, retired, expired}` and the
  cursor `(regEpoch, regSeq)` = `(last_epoch, last_seq)`. `StartVerdict` is the
  single registration decision: a `sid` bound or reserved to **another** key —
  or **retired** — is `stream_id_conflict` (a stream id is never rebound); a
  key that already has a **different live** stream gets `stream_key_conflict`
  (first writer wins); otherwise the start must sit at exactly
  `(last_epoch + 1, 1)`. A free `sid` has `last_epoch = 0`, so the same rule
  binds it at epoch 1; an `expired` reservation of the **same** key reactivates
  at `(last_epoch + 1, 1)` and at nothing else.
- **The epoch transition (§10.2).** `(last_epoch + 1, 1)` — a signed
  `stream.start` — is the only legal epoch step; data continues at 2;
  `(last_epoch + 2, ·)` is a gap; `epoch < last_epoch` is stale; within an
  epoch `seq` is contiguous. On a live, owned stream, data at the next epoch
  before its `stream.start` is a gap.
- **The two-phase admission rule (§9).** A **Phase A** (binding) failure —
  `principal_mismatch`, a missing signature on a control event
  (`sig_missing`), data on a stream not live-registered to the principal
  (`stream_unbound`), a registry conflict, a gapped or stale sequence — writes
  nothing and never advances the cursor. A **permanent Phase B** (content)
  rejection of the exact-next bound candidate records a rejected tombstone in
  the index and consumes that position, except on a first registration. Thus the stream
  does not wedge on an entry the client cannot re-sign; a retry of that `event_id` is
  answered by the tombstone. A **transient** Phase B outcome records nothing.
- **Registration and the epoch step are effects of admission (§9).** For a **first
  registration** — a `sid` the registry has never seen — a
  permanent Phase B rejection of the `stream.start` binds nothing and advances nothing
  (`RejectFirstRegistration`). The corrected re-send of §9 is not modeled: the
  rejected opener stays in the outbox. For an **already-registered** stream — a live entry,
  or an `expired` reservation reactivated by its key — a permanently rejected
  opener at `(last_epoch + 1, 1)` is tombstoned like any other candidate: the
  epoch opens at the tombstone and data continues at `(last_epoch + 1, 2)`.
- **Client-store loss and authenticated recovery (§3.3, §8.2, §17.2.2).**
  The client's store — its outbox — is destroyed while the private key and the
  transport credential survive. `StoreLoss` destroys the outbox (`committedPairs`
  becomes empty) but **leaves the wire intact**: every entry with no finalized
  broker outcome is **lost** — recorded in `lost`, so the loss is explicit and **accounted**, never silent —
  and the client **never re-publishes it**, because `Send` draws only from the
  live outbox. The lost entries that had a copy on the wire or a reservation at that
  instant are recorded in `inFlightAtLoss`. They **may still be
  accepted**: a late survivor then exists as an ordinary accepted event. An entry
  with no copy and no reservation is gone. Every entry the
  broker had already consumed stays consumed. Recovery is an
  authenticated **registry read** over the credential, which returns
  `(last_epoch, last_seq)` and writes nothing (§3.3, §17.2.2). In the model,
  `RegistryRead` reads `regEpoch` and positions the client at `(last_epoch + 1, 1)`;
  the client then commits a signed `stream.start` there — the
  ordinary `CommitStart` / `Send` / `Reserve` path — and data resumes at
  `(last_epoch + 1, 2)`. When that opener is consumed, it is the **fence**: no
  event of an older epoch is newly consumed. With no live own entry at `cSid`,
  the client moves to the other `stream_id` at epoch 1 (`ClientMint`). A holder of
  the transport credential **alone** cannot advance the epoch: its unsigned opener at
  `(last_epoch + 1, 1)` is `sig_missing`, a Phase A failure that writes nothing
  (`CredentialOnlyReopen`). At a loss, the modeled id counter moves past the id of
  every entry newly recorded as lost, and the fault set excludes `lost`, so no
  destroyed entry is **re-published**.

### The two principals and the adversary

The well-formed client (key 1) spends `event_id`s in order and numbers its own
cursor `(cSid, cEpoch, cSeq)`: `CommitStart` opens its epoch at seq 1,
`CommitData` continues at 2, 3; `Send` publishes a copy of any entry the outbox
still holds; `ClientReopen` moves an **intact** store to the next epoch, for
resequencing or for the re-baseline after registry expiry (the model does not require
either cause); `ClientMint` moves the client
to the other `stream_id` at epoch 1. These actions only prepare candidates: the broker
decides on them. Store-loss resume is the
sequence `StoreLoss` → `RegistryRead` → `CommitStart` → `Send`.
`CommitAdversarial` puts a **fault** into the outbox: the client's next
record with one field changed — a repeated or
mismatched `eid`, the foreign principal, the other stream, another epoch or
another seq — or an unsigned control event at seq 1, and never a record the store already
lost. `CredentialOnlyReopen` is the credential-only holder
of §17.2.2: in the recovery window it presents exactly `(last_epoch + 1, 1)` without
a signature.

The contender (key 2) acts on the registry only: `ContenderStart` registers a
free stream through the same `StartVerdict`;
its stream carries no modeled traffic. `Retire` (a signed
`stream.end {retire: true}`) and `Expire` (silence past retention) change the
modeled producer's live stream to its final / reactivatable reservation.

## Transitions

| Action | Effect |
|--------|--------|
| `CommitStart` / `CommitData` | commit the well-formed `stream.start` at seq 1 / the next data event of the client's epoch (commit-before-send, §8.2); after `RegistryRead`, `CommitStart` is the **signed re-open** at `(last_epoch + 1, 1)` (§3.3). |
| `Send` | publish a copy of an entry the outbox still holds onto the wire (§8.2). At most one copy of an entry is in flight; a lost entry is never sent again. |
| `ClientReopen` / `ClientMint` | an intact store prepares epoch + 1 on its stream / the client moves to the other `stream_id` at epoch 1 — with an intact store, or after a store loss when the registry holds no live own entry at `cSid` (§3.3). |
| `CommitAdversarial` | commit a fault: the client's next record with one field changed, or an unsigned control event (never a lost record). |
| `StoreLoss` | the client store is destroyed: every entry with no finalized broker outcome moves to `lost` (accounted, never re-published), the outbox is gone, the client has no position, and its next `event_id` is past the lost ones. **The wire and the reservation survive**: the lost entries on the wire or reserved are recorded in `inFlightAtLoss` and may still be accepted (§3.3, §8.2, §17.2.2). |
| `RegistryRead` | the authenticated read over the transport credential for a live own entry — writes nothing at the broker; the client positions itself at `(last_epoch + 1, 1)` (§3.3, §17.2.2). |
| `CredentialOnlyReopen` | a holder of the credential alone presents an unsigned `stream.start` at `(last_epoch + 1, 1)` in the recovery window — `sig_missing`, Phase A, nothing written (§17.2.2). |
| `Reserve` | the durable decision for a bound exact-next **wire copy**, gated on `indexValid` and on no other reservation being open: the copy leaves the wire and the reservation is recorded; the cursor, the eid and the producer key are **not** consumed yet (§9 reserve/append/finalize). |
| `StreamAccept` | the append: the reserved record goes durably into the stream at its reserved position, gated on `indexValid`. |
| `IndexCommit` | the finalization: the reservation of a record that is in the stream becomes the tombstone, `Admit` moves the cursor onto it and, for a `stream.start`, binds / opens the stream, and the reservation is released — one transaction. |
| `RejectPermanent` | permanent Phase B rejection of a data event or of the opener of an already-registered stream: rejected tombstone in the index, the cursor moves onto its position, nothing in the stream, the copy leaves the wire (§9). |
| `RejectFirstRegistration` | permanent Phase B rejection of a first-registration opener: nothing recorded, the key stays free, the copy is answered (§9). |
| `RejectTransient` | transient Phase B outcome: nothing recorded; the copy is answered and the client may send it again (§9). |
| `ReplayDrop` | a re-published, already-consumed `eid` (accepted, aged, or rejected) — answered from the index. |
| `PrincipalMismatchDrop` | envelope `actor` ≠ transport principal — Phase A, writes nothing (§9). |
| `UnsignedControlDrop` | a `stream.start` without its required signature — Phase A, writes nothing (§9). |
| `UnboundStreamDrop` | data on a stream not live-registered to the principal (the contender's, an expired one, a never-registered one) — Phase A. |
| `KeyConflictDrop` / `IdConflictDrop` | `stream_key_conflict` / `stream_id_conflict` (other key, or retired) — Phase A, no registry change (§3). |
| `GapDrop` / `StaleSeqDrop` | beyond the next position (seq gap, epoch + 2, data before its start) / at or below the cursor (consumed seq, old epoch) — Phase A (§10.2, §3.3). |
| `AgeOut` | a tombstoned event ages out of the stream; the tombstone stays (§10.3). |
| `BrokerCrash` / `RebuildIndex` | mark the index in-doubt / the barrier: finalize a reservation whose record is in the stream from the recorded decision, discard one whose record never landed (nothing consumed, nothing undone), then resume (§9; REFERENCE.md §9.2 step 7). |
| `Retire` / `Expire` | the live reservation becomes `retired` (final) / `expired` (same-key reactivation at `(last_epoch + 1, 1)`) (§3). |
| `ContenderStart` | the contending principal registers a free stream (§3). |
| `Done` | explicit terminal stutter so a finished run is not a deadlock. |

## Invariants proved

| Invariant | Meaning (PROTOCOL.md) |
|-----------|--------------------|
| `CommitBeforeAccept` | Nothing is admitted — accepted or tombstoned — that was not committed first; ranges over the outbox **history**, since a store loss destroys the live outbox while the broker keeps what it consumed (§8.2). |
| `NoDuplicateEid` | Each `event_id` is durably consumed at most once — across the non-atomic index window, crash/rebuild, aging, replay, and rejected tombstones (§10.3). |
| `NoDuplicateSeq` | Each producer key `(stream_id, epoch, seq)` is durably consumed at most once — a repeated seq under a new `event_id` and a re-consume of a tombstoned position are both rejected (§10.2). |
| `ContiguousSeq` | Per stream and epoch the consumed positions form a contiguous prefix from the `stream.start` at seq 1, and epochs form a contiguous prefix from 1 — no silent gap, no epoch without its opening `stream.start` (§10.2). |
| `IdxWithinStreamOrAged` | The index only holds committed events (authoritative, not invented). |
| `NoUnsignedControl` | A control event is never admitted — accepted or tombstoned — without its required signature: the signature check is Phase A (§9). |
| `NoForeignPrincipal` | Nothing is admitted whose envelope principal differs from the transport principal (§9, `principal_mismatch`). |
| `ConsumedOnOwnStream` | Everything consumed sits on a stream registered to the admitting principal (§3). |
| `KeyBindsOneLive` | A key binds at most one live stream — first writer wins (§3). |
| `LateAcceptOnlyIfInFlight` | **Store loss.** An entry lost with the store is consumed afterwards **only** if it was on the wire or reserved at the moment of loss (`lost ∩ Consumed ⊆ inFlightAtLoss`, and `inFlightAtLoss ⊆ lost`) (§3.3, §8.2, §17.2.2). |
| `NoSilentLoss` | **Store loss.** Every entry ever committed is in the outbox, consumed by the broker, or recorded as lost with the store. A late survivor is in both `lost` and `Consumed` (§8.2, §17.2.2). |
| `EpochAdvanceRequiresKey` | **Authenticated recovery.** Every epoch the registry records for a stream the producer owns has a consumed `stream.start` with `sig = TRUE` (§3.3, §17.2.2). |
| `StreamImpliesReservedOrIndexed` | Every stream entry is still reserved (appended, awaiting finalization) or finalized (§9). |
| `ReservedNotIndexed` | Nothing is both reserved and in the accepted index. |
| `CursorIsRecorded` | The registry cursor of every stream the producer owns points at a durably consumed position: the cursor never runs ahead of the index (§9). |
| `NoAcceptWhileIndexInvalid` (action property) | While the index is in-doubt, no record is appended and no rejected tombstone is written (§9). |
| `OpenerFencesOldEpoch` (action property) | **The opener is the fence.** Nothing is newly consumed — accepted or tombstoned — at an epoch below the stream's registry epoch. Before the recovery opener is consumed, a late copy at the current epoch may land. The property precedes `EpochMonotone` in the `.cfg`, so TLC reports it first (§3.3, §10.2). |
| `EpochMonotone` (action property) | A stream's epoch never decreases — the cursor-side face of the same stale-epoch guard (§10.2). |
| `OneEpochStep` (action property) | `(last_epoch + 1, 1)` is the only legal epoch step; `+2` never opens (§10.2). |
| `PhaseANeverAdvances` (action property) | A no-write outcome — any Phase A failure, the replay dedup answer, a transient Phase B outcome, the credential-only reopen attempt — leaves the cursor, the registry, the stream and the index untouched (§9). |
| `AcceptAdvancesOne` (action property) | Finalization consumes exactly the next position and moves the cursor onto it (§10.2). |
| `FinalizeFromReservation` (action property) | **An accepted tombstone always comes from a reservation whose record is in the stream** (§9). |
| `DiscardConsumesNothing` (action property) | **A discarded reservation consumes nothing**: when a reservation is released without finalizing it, the cursor, the eids, the producer keys and the registry are exactly as before (§9). |
| `PermanentRejectAdvancesOne` (action property) | A rejected tombstone is at a next legal position, and the cursor moves onto it (§9). |
| `FirstRegistrationNeverTombstoned` (action property) | A rejected tombstone never registers a stream: an opener is tombstoned as rejected only when its stream was already registered in the pre-state (§9). |
| `AdmittedOnOwnLiveStream` (action property) | Whatever is admitted lands on a stream that is live and the producer's after the step; a data event required it live before (§3, §9). |
| `SidNeverRebound` (action property) | A stream id binds at most one key, ever — live, expired or retired (§3 reverse uniqueness). |
| `RetiredIsFinal` (action property) | Retirement is irreversible, even for the owning key (§3). |
| `LostNeverResent` (action property) | **Store loss.** No copy that enters the wire is a lost entry, so the only late survivors are entries that were on the wire or reserved at the loss (§3.3, §8.2). |
| `AccountedLoss` (action property) | **Store loss is an explicit, accounted loss.** An entry leaves the outbox only because the broker consumed it or because a store-loss event destroyed it; every newly lost entry is attributed to exactly such an event (the loss counter moves with it); a lost entry stays lost (§8.2, §17.2.2). |
| `AcceptedSurviveStoreLoss` (action property) | **Consumed records survive, and the transport is not the store.** Nothing the broker consumed is ever un-consumed, and a store-loss step leaves the broker's stream, index, consume counts and registry — **and the wire** — exactly as they were (§3.3, §8.2, §17.2.2). |

## Readings the model fixes (stated in PROTOCOL.md §3.3 / §9 / §17.2.2)

- **A permanently rejected opener registers nothing on a first registration
  and opens the epoch on an already-registered stream** (§9).
  An unparseable `store_label` is one such content failure: `store_label`
  is payload (§9), so it is a **permanent Phase B** rejection — binding nothing
  on a first registration and tombstoning-then-opening the epoch on an
  already-registered stream — never a Phase A parse failure. (The `.tla`
  abstracts the registry key as an integer and does not model the `store_label`
  grammar, so this alignment adds no modeled transition — it is covered by the
  existing Phase-B opener-rejection actions `RejectPermanent` /
  `RejectFirstRegistration`.)
- **A never-registered `stream_id` opens at epoch 1 exactly.** A fresh stream at
  epoch > 1 is a gap. The re-baseline of §3.3 is modeled as the same-key
  reactivation of an `expired` reservation at `(last_epoch + 1, 1)`.
- **A reactivation while the key holds another live stream is
  `stream_key_conflict`** — the forward-key rule applies to the expiry path
  too; otherwise a key could hold two live streams.
- **Same-`stream_id` idempotent re-registration is the dedup answer** for an
  exact replay; a *new* opener at the current epoch is stale.
- **Store loss is an accounted loss, not a silent one.** The destroyed entries
  are enumerated (`lost`) and attributed to the loss event; the client never
  re-publishes one, and none of them resurfaces as a resequenced numbering.
  Nothing the broker consumed is touched by the loss.
- **A publish already in flight or reserved survives the loss, and may be accepted.** The
  store and the transport are different places: `StoreLoss` empties the outbox
  but leaves the wire and the reservation alone. An entry recorded in
  `inFlightAtLoss` can still be accepted, and it is then in both `lost` and `Consumed`.
  An entry that was never sent is gone for good.
- **The registry read does not name a late arrival** (§3.3). In the model, the late
  acceptance can come before the read, and the read uses only the epoch of the stream.
- **The signed opener at `(last_epoch + 1, 1)` is the fence.** Once it is
  consumed, no event of an older epoch is newly consumed
  (`OpenerFencesOldEpoch`): a fresh, otherwise bound copy is `epoch_stale` / `stale`, and
  a copy whose `eid` was already consumed gets the replay answer. Before that there is no
  fence, and a late copy at the current epoch may land.
- **A registry read is not an epoch step.** The read
  writes nothing; the epoch advances only when a signed `stream.start` is consumed at
  `(last_epoch + 1, 1)`. A credential-only holder's unsigned opener is
  `sig_missing` and leaves the registry untouched.
- **Lost ids are not used again.** After a loss the client's next id is past the id of
  every entry newly recorded as lost. Without that, a later commit could create a lost
  record again and publish it, which `LostNeverResent` forbids.
- **`Retire` / `Expire` are registry state changes**; the sequenced
  `stream.end` body is not modeled, and the contender's `stream.start` acts on
  the registry only. Only the modeled producer's stream carries traffic.
- **`require_signatures` is not modeled**: the signature bit is tested only for the
  control event at seq 1, and it is always `TRUE` for data.

## Mutation table

Each row describes an edit of the model and a property that it breaks. With the full
configuration TLC can report another property first.
The rows have no committed probe. See
[`specs/README.md`](../../specs/README.md#probes-mutation-and-reachability-rows).

| Edit (mutation) | Property violated |
|--------------------------|-------------------|
| `Bound`: drop `p.eid \notin ConsumedEids` (a repeated `eid` at another position is consumed again) | `NoDuplicateEid` |
| `StreamAccept`: drop `indexValid` | `NoAcceptWhileIndexInvalid` |
| `StreamAccept`: append a bound wire copy without a reservation | `StreamImpliesReservedOrIndexed` |
| `RebuildIndex`: finalize the reservation whether or not its record landed (no discard branch) | `FinalizeFromReservation` |
| `RebuildIndex`: discard by consuming the position anyway | `DiscardConsumesNothing` |
| `Verdict` "next": accept a stale epoch at the right seq (`p.epoch = regEpoch` → `<=`) | `OpenerFencesOldEpoch` |
| `Reserve`: also take a copy that was in flight at the loss and is at an epoch below the cursor | `OpenerFencesOldEpoch` |
| `StartVerdict`: allow any forward jump (`e = regEpoch + 1` → `>=`) | `OneEpochStep` |
| `DropOn`: a Phase A failure advances `regSeq` | `PhaseANeverAdvances` |
| `RejectPermanent`: tombstone without `Admit` (cursor unchanged) | `PermanentRejectAdvancesOne` |
| `RejectPermanent`: drop `~FirstRegistration(p)` (tombstone a first registration) | `FirstRegistrationNeverTombstoned` |
| `IndexCommit`: finalize without `Admit` (cursor / binding unchanged) | `AcceptAdvancesOne` |
| `StartVerdict`: drop the `HasOtherLive` branch (`stream_key_conflict`) | `KeyBindsOneLive` |
| `StartVerdict`: drop the `keyOf[s] \notin {NoKey, k}` branch (`stream_id_conflict`) | `SidNeverRebound` |
| `StartVerdict`: drop the `retired` branch | `RetiredIsFinal` |
| `Verdict`: drop the `~p.sig` branch (`sig_missing`) | `NoUnsignedControl`, `EpochAdvanceRequiresKey` |
| `Verdict`: drop the `p.key # Self` branch (`principal_mismatch`) | `NoForeignPrincipal` |
| `Verdict`: drop the `stream_unbound` branch on data events | `AdmittedOnOwnLiveStream` |
| `RegistryRead`: the authenticated read also advances `regEpoch` | `EpochAdvanceRequiresKey` |
| `Reserve`: draw from `wire \cup lost` (accept a copy that was never sent) | `LateAcceptOnlyIfInFlight` |
| `StoreLoss`: forget which entries were in flight (`inFlightAtLoss` unchanged) | `LateAcceptOnlyIfInFlight` |
| `CanSend` and `Send`: draw from `committedPairs \cup lost` (re-publish a destroyed entry) | `LostNeverResent` |
| `StoreLoss`: keep `committedPairs` (a stale copy of the store re-publishes a lost entry) | `LostNeverResent` |
| `StoreLoss`: keep `nextEid` (a later commit creates a lost record again, and sends it) | `LostNeverResent` |
| `StoreLoss`: destroy the outbox without recording `lost` (a silent loss) | `NoSilentLoss` |
| `StoreLoss`: skip `losses' = losses + 1` (a loss attributed to no event) | `AccountedLoss` |
| `StoreLoss`: also reset the broker's consume counts | `AcceptedSurviveStoreLoss` |
| `StoreLoss`: also clear the wire (the transport treated as part of the store) | `AcceptedSurviveStoreLoss` |

## Reachability

Each row describes a scenario that the model can reach.
The rows have no committed probe. See
[`specs/README.md`](../../specs/README.md#probes-mutation-and-reachability-rows).

| Scenario |
|----------|
| same-key reactivation of an `expired` reservation at `(last_epoch + 1, 1)` accepted |
| a `stream.start` for an `expired` own reservation at another epoch → stale or gap |
| `stream.start` at `last_epoch + 2` on a live stream → epoch gap |
| `stream.start` at an epoch below `last_epoch` → stale |
| data at an old epoch → stale; data beyond the next seq → gap; data at the next epoch before its start → gap |
| a repeated seq carried by a new `event_id` → stale |
| `stream_key_conflict` (second live stream for one key) |
| `stream_id_conflict`: bound to the other key / `retired` under the owner's key |
| unsigned `stream.start` at the legal position dropped; `principal_mismatch` dropped |
| data on an `expired` own stream / on the contender's stream → `stream_unbound` |
| permanent rejection at N followed by acceptance at N + 1 (no wedge) |
| data continues at `(2, 2)` after an epoch transition |
| replay of an aged-out `event_id` / of a rejected tombstone answered from the index |
| crash after `Reserve` and before the append: the barrier discards the reservation |
| crash after the append and before `IndexCommit`: the barrier finalizes the reservation from the recorded decision, and admission resumes |
| `RejectFirstRegistration` of a first-registration opener; the same opener is then still in the outbox and can be sent again |
| a permanently rejected opener of an already-registered stream is tombstoned at `(e ≥ 2, 1)` and opens its epoch; data then accepted at `(e, 2)` |
| a fresh `stream_id` at epoch > 1 is a gap |
| an event with a mismatched `event_id` at the next position accepted |
| store loss with two queued entries (the opener and a data event) lost and accounted |
| a store loss after the broker accepted an entry: the accepted entry stays consumed |
| the registry read after a loss on a live entry (writes nothing) |
| the signed re-open at `(last_epoch + 1, 1)` accepted after a loss |
| data continues at `(last_epoch + 1, 2)` after a loss |
| the credential-only unsigned opener at `(last_epoch + 1, 1)` in the recovery window → `sig_missing`, nothing written |
| store loss with no live own entry at `cSid` → move to the other `stream_id` at epoch 1 → data accepted at `(1, 2)` on that stream |
| after recovery, a faulty opener at the old epoch → stale, dropped |
| an adversarial (unsigned) record lost with the store |
| the in-flight copy is accepted after the loss, before the registry read |
| the registry read comes after the late acceptance and positions the client from the epoch of the stream |
| a loss that destroys one entry already sent and one never sent in the same step |
| the never-sent lost entry is still unconsumed while an accepted entry survives the loss |
| after the re-open at `(last_epoch + 1, 1)` is consumed, the copy still in flight for the old epoch is dropped as stale, writing nothing |

## Why these bounds

`E = 3` event ids, `MaxEpoch = 3`, `S = 3` positions per epoch, `MaxWire = 1`,
and one each of `MaxAdv`, `MaxCrash`, `MaxProbe`, `MaxReopen`, `MaxMint`,
`MaxReg`, `MaxAge` and `MaxLoss` are enough for the scenarios above, while the state
graph stays fully enumerable: **3,589,510 distinct states** (17.9 M generated), depth 27.
The results hold for these bounds. `MaxEpoch = 3` lets a candidate name an epoch two
above the registry's, so the gap verdict is a real candidate, not a type error.

A store loss excludes an intact-store reopen or mint in the same run:
`StoreLoss` needs and spends the budget of `ClientReopen` and of `ClientMint`. The
post-loss mint that §3.3 mandates when no live entry exists is exempt. Without a store
loss, one run can contain one `ClientReopen` and one `ClientMint`.

**`MaxWire` bounds the publish window, not the wire.** `MaxWire = 1` means that at most
one copy that is not in `lost` is in flight at a time. A copy of a lost entry
(`wire ∩ lost`, at most one at these bounds) does not occupy the window. The fence
scenario needs this: the recovering client publishes its signed opener **while** the late copy is still in flight.

## Reproduce

```bash
make check-spec SPEC=OutboxReplay
# or a raw TLC run without the project gate, from specs/, after `make install-tla`:
java -XX:+UseParallelGC -cp ../tools/tla/tla2tools.jar tlc2.TLC \
     -config OutboxReplay.deep.cfg -workers auto -cleanup OutboxReplay.tla
```

Expected: `Model checking completed. No error has been found.`

<!-- prose-internal: one statement follows PROTOCOL.md §3.3; no action, invariant or bound changes -->

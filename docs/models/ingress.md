# Model: External-events ingress bridge (at-least-once source → at most one live admission per key)

> **Spec:** `specs/Ingress.tla` formalises the Trenza ingress bridge: the atomic
> mapping-plus-outbox commit that is `queued_client` at the bridge, the 2xx that
> is computed from the committed row and pending until the source observes it,
> the retry-identity dedup (exact retry vs `source_id_conflict`) with preserved
> response evidence, the mapping horizon (expiry only once no live row of the
> key remains, fresh re-admission), the quarantine of an external event and its
> operator recovery — an audited drop or a release into a linked replacement,
> with the mapping row untouched —
> the audited operator purge of the retained history rows, never before their
> mapping has actually expired,
> the all-or-nothing batch with intra-batch equivalence classes,
> `producer_seq` allocation that continues the epoch opener (data starts at 2),
> the four crash points of §15.3 including the lost-acknowledgement dedup path,
> and the classification of serialized same-key arrivals. Update the spec
> whenever this document's admission / response / dedup / evidence / horizon /
> quarantine / batch / sequence / crash rules change, and vice versa
> (consolidated pair; see [`specs/README.md`](../../specs/README.md)).

> **Spec:** `specs/IngressRejectedPurge.tla` runs the timed configuration of
> the same model for an audited purge of a rejected original or successor.

This is the prose partner of [`specs/Ingress.tla`](../../specs/Ingress.tla). It
explains what the model proves and how it maps to
[`PROTOCOL.md`](../protocol/PROTOCOL.md) §3.3 / §4.3 (`producer_seq = 1` is the
epoch's `stream.start`; data starts at 2), §7.2 (the ingress-only producer
profile), §9 (the two-phase admission rule), §10 (replay and dedup), §15.3 (the
CloudEvents lifting to an `external.*` event, the retry-identity projection, the
mapping horizon, the recovery of a quarantined external event and the four crash
points), to [`REFERENCE.md`](../reference/REFERENCE.md) §8.3 (the operator's
`release` / `drop` of a quarantined external event).

## What it models

An at-least-once external **source** delivers CloudEvents to a **bridge**. The
bridge is a durable `service` producer that owns an outbox (§8): it makes **at most
one source admission per mapping row** and answers the source idempotently.
The model is the abstract admission state machine, **not** the HTTP transport.

The unit of dedup is the source-scoped key `(source, id)`. Every arrival is a
non-empty batch of candidates `[key, digest]`. The abstract `digest` stands for the
`admitted_digest`, the hash of the **retry-identity projection**, which excludes every
bridge-allocated or receive-time field (`event_id`, `producer_seq`, ingest
timestamps). `digest = 0` is the invalid marker (a candidate that fails
whole-batch prevalidation). Because the digest is computable from the candidate
alone, classification is **independent of the outbox**. Every arrival advances
an arrival `clock`. The admission's stored timestamp (`qat`) is its **response
evidence**. The structural configurations use the arrival clock; the timed
configuration uses the wall clock.

- **Durability ladder (§7.2, §9).** On a new admission the bridge, in **one atomic
  write transaction** (`Admit`), writes **both** the mapping row `(source,id) →
  {event_id, admitted_digest, response evidence}` **and** the wrapped event's outbox
  row. That single commit is `queued_client` **at the bridge**. The 2xx is computed
  from the committed row and is **pending** until the source observes it (`Answer`);
  it is never issued before the commit. `persisted_local` is the broker's durable
  accept (`BrokerAccept`, at most once per `event_id`); the bridge **learns** it only
  when the acknowledgement is observed (`ObserveAck`), and may compact only then. The
  model assumes that the local domain is authoritative and that policy requires no
  upstream durability (§7.1). The source acknowledgement is downstream of
  `queued_client`, never a substitute for it (the `ingress` profile of
  [`Acknowledgement.tla`](acknowledgement.md), viewed here as an admission machine).
- **Exact retry vs conflict (§10, §15.3).** A later arrival with the same
  `(source,id)` while the row is in horizon: the **same** digest is an **exact retry**
  — idempotent, answered with the **same** `event_id` **and the original evidence**
  read from the durable mapping row (`ReplayTriple`); a **different** digest is a
  `source_id_conflict` — no mutation, and the first admitted event stays canonical. A
  retry that arrives **after** the original outbox row is compacted still classifies
  as an exact retry and reproduces the original response from the mapping row.
- **Mapping horizon (§15.3).** `Expire` removes a mapping row only once **no live row
  of its key** remains. The model does not compare the mapping horizon with the replay
  horizon; §15.3 has that requirement. The store walks from the mapping's `event_id`
  through retained `released_as` links. A rejected member holds the mapping until its
  purge. Then its audit entry supplies a new time floor. In the timed configuration,
  the admission, every disposition and that purge must all be at least one horizon
  old. An arrival after expiry is a **new admission** with a **fresh** `event_id` /
  `producer_seq`; the archived admission keeps its own identity and evidence.
- **Quarantine and operator recovery (REFERENCE.md §8.3).** A row whose
  acknowledgement the bridge never observed may be **quarantined**
  when it has no attempt in flight (`Quarantine`, which stands for the effect of the
  re-baseline of PROTOCOL.md §10.4): it stays **live**
  — it holds its mapping and keeps the key from expiring — but is never
  drained. It leaves only by an operator `Drop` or `Release`, each **one atomic
  step** that retires the held row and appends a durable **disposition record**
  naming it. A `Release` also commits, in that same step, a **replacement** row
  with a fresh `event_id` and the next `producer_seq`, carrying the held row's
  retry identity; the disposition record is the **only** link between the two,
  because the replacement carries no `causation_id`. **Neither touches the
  mapping row**: an exact retry before expiry is answered `replayed` with the
  original `event_id` and evidence and writes nothing, whether the held row is
  quarantined, dropped or released; after actual expiry the same key is a fresh
  admission.
- **History purge (REFERENCE.md §8.3).** The disposition
  record **is** the retained history row, and it counts toward the store's bound,
  so it has an exit: `Purge` (the operator's history purge) removes a set of
  history rows and adds, **in the same step**, each removed disposition to the
  append-only purge audit. A history row is
  **eligible** only when no mapping row's chain reaches it, that is, when the
  mapping it belongs to has **actually expired**. The guard is necessary
  because the expiry check walks the retained rows: a release record purged
  while its mapping lives cuts the chain at the link to a live replacement, and
  the mapping would expire under it.
- **Batches: all-or-nothing with equivalence classes.** A batch is a
  sequence of candidates. Whole-batch **prevalidation** runs before any commit:
  one invalid member rejects the **whole** batch, committing nothing. Members are
  grouped by key into **classes** in first-appearance order; within a class, if
  all members share the retry-identity the class **coalesces to one admission**,
  and if any differ the **whole** batch is rejected `source_id_conflict` before
  any commit. New classes receive `event_id` / `producer_seq` in **class order**
  (Trenza order = first-appearance order). There is never a committed partial
  prefix.
- **Serialized arrivals.** Each arrival is one atomic action, so the model starts from
  the serial order that §15.3 requires of concurrent arrivals. It has no overlapping
  transactions. While a key is mapped, a valid arrival for it is an exact retry (equal
  digest) or `source_id_conflict` (different). `producer_seq` is monotone in commit order and
  continues the bridge's epoch opener: the first external data event is sequence **2**
  (§3.3, §4.3).

### The four crash points (§15.3)

The probes reach the state of point 2 (`R04`), point 3 (`R05`) and point 4
(`R10`, `R12`, `R13`). The model has no fairness, so each recovery is a possible
continuation, not a guaranteed one.

1. **Before the transaction.** Nothing is durable. The model does not hold a request
   before its commit; a later `Admit` stands for the source's retry.
2. **After the transaction, before the 2xx reaches the source.** `Admit` has
   committed the mapping row and the outbox row; the response is computed from
   the committed row and sits in `pending`. `Crash` clears `pending` (the 2xx is
   lost) and preserves the rows. While the row is mapped, a retry is an exact retry:
   `ReplayOnly` re-pends the response read from the durable row — the same
   `event_id`, the original `qat` — and `Answer` can deliver it. `CanonicalStable`
   proves the row did not change; `EvidencePreserved` proves the delivered
   evidence is the original.
3. **After the 2xx, before publish.** `Answer` has run; the drainer has not yet
   run `Publish`. A `Crash` here loses nothing in flight; `Publish` can
   happen later, and a retry meanwhile is idempotent (the response the source already
   observed is not re-tracked).
4. **After publish, before the broker's acknowledgement is observed.** Two
   sub-cases, neither ending in a second acceptance (`AtMostOneAccept`):
   - the broker **had not accepted yet** — `Crash` loses the in-flight publish
     (`wire` cleared, `acc = 0`); `Publish` can re-publish, and `BrokerAccept` is then
     a **first** accept;
   - the broker **had durably accepted** and the acknowledgement was lost —
     `BrokerAccept` set `acc = 1` and put the acknowledgement in flight
     (`ackWire`), `Crash` cleared it while `acked = FALSE`; `Publish` can re-publish
     the still-unacknowledged row, the broker then takes the **dedup** path
     (`BrokerDedup`: no second accept, acknowledgement re-delivered), and
     `ObserveAck` can record `persisted_local` at the bridge.

### Abstractions (stated, not hidden)

The CloudEvents envelope and its §15.3 lifting to an `external.*` Trenza event are
abstracted to `digest`. `event_id` and `producer_seq` are allocated together per
admission, so the model carries a single admission ordinal (`PosOf`) and exposes it as
both `eid` and `seq` (dedup identity ranges over `eid`, commit order over `seq`). The
ordinal **is** the real `producer_seq` of the bridge's stream: `producer_seq = 1` is
the epoch's `stream.start` (§3.3, §4.3), which the bridge publishes when it opens its
stream and which is outside this model, so `Init` sets `nextPos = 2` and the first
external data event is sequence 2. The type space `Eids = 1..E` deliberately still
contains 1, so an off-by-one allocation is well-typed and is caught by
`FirstDataSeqIsTwo`, not by `TypeOK`. The response evidence is abstracted to `qat`,
the timestamp recorded at admission; the batch position of a member is not stored. The
drainer keeps **one outstanding attempt** per event — a publish in flight (`wire`) or
its acknowledgement in flight (`ackWire`) — and a crash is what loses that attempt and
every pending 2xx. The response channel is **idempotent**: a response the source
already observed is not re-tracked as pending, and one `Answer` step observes all
pending responses. The broker's acceptance path is modelled in more detail in
[`OutboxReplay.tla`](outbox-replay.md) and appears here only as a dedup-by-`eid`
accept whose every attempt **counts** (`acc` is incremented, never assigned, so a
missing dedup is visible as `acc = 2`).

Quarantine abstracts its **cause**. The re-baseline that opens a new epoch is
[`OutboxDrainer.tla`](outbox-drainer.md)'s `Rebaseline`, so this model carries no
epoch, and a replacement's ordinal comes from the same counter as an admission's: it
stands for "a fresh `event_id` and the next `producer_seq` of the bridge's current
epoch". The **content** of a replacement — every lifted field and `producer_time`
copied from the held event, no correlation field, the same retry-identity projection —
is abstracted to "the same digest"; the `bridge-recovery` conformance fixtures check
it on concrete envelopes ([`conformance.md`](../conformance.md) §8). The broad ingress
and two-history-purge configurations abstract elapsed time. The timed configuration
uses a separate bounded wall clock for `queued_at`, every retained `disposed_at` and
the rejected audit's `purged_at`. It allows time to pass independently of arrivals.
`Expire` represents actual removal by either a sweep or request-time expiry. The
fixtures distinguish the two call paths and recompute their `outbox_bytes`. The model
abstracts operator identity and notes. It does not count bytes or refuse an admission
at the byte bound (§12.2); the fixtures do.

## Transitions

| Action | Effect |
|--------|--------|
| `Admit` | one conflict-free, prevalidated batch with ≥ 1 new class: in ONE atomic step, write the mapping row **and** the outbox row for every new class (never a partial prefix), allocating `event_id` / `producer_seq` in first-appearance order — the next sequence of the bridge's stream, starting at 2 after the epoch opener — and stamping the admission timestamp as evidence; the 2xx of every new class and of every exact-retry class (from the **stored** evidence) becomes pending, unless the source already observed that response (§3.3, §7.2, §9). |
| `Answer` | the source observes the pending 2xx responses — only now are they `answered`; a crash before this step loses them (§15.3 crash point 2). |
| `ReplayOnly` | an all-retry batch (every class mapped in horizon, matching digest): no durable row is written; the response of each class, with its canonical `event_id` and stored evidence, becomes pending unless the source already observed it. This covers the retry after a lost 2xx and the retry **after** outbox compaction (§10). |
| `RejectInvalid` | whole-batch prevalidation failure (one invalid member): the whole batch is rejected, committing nothing; the clock advances. |
| `RejectConflict` | an intra-batch class disagreement, or a class whose key is mapped in horizon with a different digest: the whole batch is rejected before any commit; the first admitted event stays canonical (§10). |
| `Publish` | the drainer publishes an outbox row's event to the local broker — one outstanding attempt per event; a row whose acknowledgement was never observed is re-published, even if the broker already accepted it. |
| `BrokerAccept` | the local broker durably accepts a first-seen event (`acc` incremented from 0 to 1): the `persisted_local` rung; the acknowledgement goes in flight (§9). |
| `BrokerDedup` | the broker's dedup answer to a re-published event it already accepted: no second accept, the existing acceptance is acknowledged again (§10). |
| `ObserveAck` | the drainer observes the acknowledgement: the bridge now **knows** `persisted_local` (`acked`). |
| `Compact` | after the bridge observed the compaction-authorizing acknowledgement, drop the outbox row; the mapping row stays (§7.1, §10.3). |
| `RejectPublish` | In the timed configuration, the broker permanently refuses an in-flight publish of an event that it has not accepted. The rejected row remains resident, holding its mapping. |
| `PurgeRejected` | Remove the selected rejected rows and record each event ID and the current wall time in the rejected-purge audit, atomically. |
| `Tick` | Advance the timed configuration's wall clock by one unit. |
| `Expire` | Remove and archive the mapping when every chain member has settled and, in the timed configuration, at least one horizon has elapsed since every relevant durable fact (REFERENCE.md §8.3). A later same-key arrival is a fresh admission. |
| `Quarantine` | the effect of the after-expiry re-baseline: quarantine a row whose acknowledgement was never observed and that has no attempt in flight: still live and holding its mapping, never drained again (PROTOCOL.md §10.4, REFERENCE.md §8.3). |
| `Drop` | `trenza outbox drop <id> --note <audit-note>` on a quarantined external event: one step retires the held row and appends its disposition record; the mapping is untouched. |
| `Release` | `trenza outbox release <id>` on a quarantined external event: one step retires the held row, commits a replacement row (fresh `event_id`, next `producer_seq`, the held row's retry identity) and appends the disposition record that links them; the mapping is untouched. |
| `Purge` | `trenza outbox purge --history --note <audit-note>`: one step removes a non-empty set of retained history rows, each on no live mapping's chain, and adds their dispositions to the append-only purge audit; the mapping, every live row and the broker are untouched. |
| `Crash` | a bridge / broker crash: every pending 2xx, every in-flight publish **and** in-flight acknowledgement is lost; the durable mapping, history, outbox, observed responses, acceptances and observed acknowledgements survive. |
| `Done` | explicit terminal stutter so a finished run is not a deadlock. |

## Invariants proved

| Invariant | Meaning (PROTOCOL.md, REFERENCE.md) |
|-----------|--------------------|
| `OutboxImpliesMapping` | **Atomicity (1).** Every live row — drainable, quarantined or rejected, admitted or a release replacement — has a matching in-horizon mapping row: it carries the mapping's admission and digest, and an admitted row also its `producer_seq` — no orphan row (the commit is a single transaction, §7.2). |
| `MappingImpliesCommitted` | **Atomicity (2).** A mapping row exists only with a live row of its admission, after that admission was accepted (compaction requires it), or after the operator retired it under a disposition or rejected-purge record. `Admit` writes both rows in one step. |
| `KeyMapsAtMostOneOutbox` | At most one **live** row per key (intra-batch coalescing + prior-admission dedup, §10): a release retires the held row in the step that commits its replacement, so the two are never live together. |
| `EidIdentifiesOneKey` | **Identity.** An `event_id` names at most one admission — across the in-horizon mapping **and** the expired history (a key re-admitted after expiry gets a new `event_id`; the old one still names its own admission) — a replacement's `event_id` is never an admission's and names at most one release, and at most one live row carries an `event_id`. |
| `OnlyValidAdmitted` | No live row and no admission, in horizon or archived, has the invalid digest. |
| `FirstDataSeqIsTwo` | **Sequence 1 is the opener.** No live or archived admission, and no live row, carries `producer_seq` 1; whenever anything is admitted, the minimum allocated sequence is 2 (§3.3, §4.3). |
| `ExpireOnlyWhenSettled` | **Horizon.** An expired admission left no live row behind — not the original, not a quarantined copy, not a release replacement — and every `event_id` that carried it was either acknowledged (so its row was compacted) or retired by the operator under a disposition or rejected-purge record. The mapping outlives every live copy of the event, so no retry can admit a duplicate of a live one (§15.3). |
| `ExpiryRespectsDurableFacts` (timed configuration) | Every expired admission is at least one horizon past its admission, each disposition and each rejected purge of its original or any successor. This check uses permanent release history keyed by admission root, independently of the retained-chain expiry walk. |
| `RejectedPurgeCommitsItsAudit` (action property, timed configuration) | Each removed rejected row contributes exactly its event ID and current purge instant to the append-only rejected-purge audit in the same step. |
| `HistoryOutlivesMapping` | **History outlives the mapping.** A history row a purge removed was on no live mapping's chain, so every disposition on a live mapping's chain — each `released_as` link and each `disposed_at` the expiry check reads, a multi-release chain and a live replacement included — is still a retained row. |
| `ReleaseLinked` | **Replacement linkage.** Every live release replacement is named by the **retained** release record that committed it, which names the held `event_id` and the admission it carries — the only link, since the replacement has no `causation_id`; a live replacement keeps its mapping, so its link is never purged. |
| `DisposedNeverLive` | A disposition is terminal: a dropped or released `event_id` is never live again, whether its history row is retained or purged. |
| `NoSilentLoss` | Every `event_id` the bridge ever minted is live, acknowledged (its row may be compacted), or retired by the operator under a durable record: its retained history row, the history-purge audit, or the rejected-purge audit. |
| `ResponsesCanonical` | **Dedup.** Every pending or observed 2xx for a key mapped in horizon (other than the archived answers of that key's expired admission) returns the row's canonical `event_id`, digest **and stored evidence**; an exact retry re-answers with the same `event_id` and the original `queued_at` — also after a quarantine, a drop or a release, which never touch the mapping; no response pairs the canonical `event_id` with a different digest (§10, §15.3). |
| `EvidencePreserved` | **Evidence.** Every pending or observed response reproduces exactly the evidence recorded at the admission it names — `event_id`, key, digest and `queued_at` — whether that admission is still in horizon or archived (§15.3). With `EidIdentifiesOneKey` it also says that no response ever names a replacement. |
| `PendingImpliesCommitted` | **Ladder (crash point 2).** A 2xx is computed only from a committed admission: it is pending only after `queued_client`, never before (§7.2, §15.3). |
| `TwoxxAfterCommit` | **Ladder.** The source observes a 2xx only for a committed admission (§7.2). |
| `AtMostOneAccept` | **One acceptance.** Each `event_id` is durably accepted at most once, also when it is re-published (crash point 4); non-vacuous because every accept attempt increments `acc` (§9, §10). |
| `AckedImpliesAccepted` / `AckWireImpliesAccepted` | An observed acknowledgement, and one in flight, are for a durably accepted event: the bridge never learns `persisted_local` falsely (§7). |
| `AcceptedImpliesAdmitted` / `WireImpliesAdmitted` | Only minted events — admissions and release replacements — are accepted, and only minted events are in flight. |
| `SeqDense` | **Ordering.** The allocated `producer_seq` values — admissions in horizon and archived, and release replacements — are the dense range `2..(nextPos-1)` continuing the epoch opener at 1, without a gap; it survives compaction, disposition and expiry because it ranges over every event ever minted (§3.3, §10.2). |
| `CanonicalStable` (action property) | The canonical mapping row is **write-once**: it never changes in place; it either stays or leaves and is archived verbatim. So no retry, conflict, quarantine, drop or release re-points it. Only `Expire` removes a row. |
| `PosMonotone` / `ClockMonotone` / `NewRowsExtend` (action properties) | The admission ordinal and the arrival clock never decrease, and newly committed rows carry ordinals at or above the current counter with `event_id = producer_seq` — allocation is monotone in commit order and the two fields are co-monotone. |
| `AcceptMonotone` (action property) | Broker acceptance and observed acknowledgements never regress (crash-safe durability). |
| `PurgeCommitsItsAudit` (action property) | **The purge commits its audit in the same step.** Every history row that leaves the store is in the purge audit after that step. Only `Purge` removes one. |
| `AuditIsAppendOnly` (action property) | A purge-audit entry is never removed or rewritten. |

## Readings the model fixes

- **The mapping row and the outbox row are one commit; the 2xx is downstream of
  it.** `queued_client` at the bridge is the atomic write of both rows; the
  response is computed from the committed row (`PendingImpliesCommitted`) and
  observed later (`TwoxxAfterCommit`). A crash before the commit leaves nothing
  durable; after a crash that follows it — even before the source saw the 2xx — a
  retry is answered from the row while the mapping exists.
- **The retry-identity projection is computable from the candidate alone.** So
  outbox **compaction does not change classification**: a time-less retry that
  arrives after the original outbox entry is compacted still classifies as an
  exact retry and reproduces the original `event_id` **and `queued_at`** from
  the durable mapping row (`ResponsesCanonical` + `EvidencePreserved` +
  `CanonicalStable`, with the outbox row gone).
- **Evidence is stored, not recomputed.** An in-horizon exact retry answers with
  the row's `qat`, never the current clock. The clock advances on
  every arrival, so that a recomputed answer is a visible violation.
- **Expiry is a fresh admission, not a mutation.** After the mapping is removed, a valid same-key
  arrival — same digest or not — is a new admission with a fresh ordinal; the
  archived admission keeps its own `event_id` and evidence
  (`EidIdentifiesOneKey`, `SeqDense` over live ∪ expired). Expiry never
  precedes the settlement of every live copy: compaction, which never precedes
  the observed acknowledgement, or an operator disposition or purge
  (`ExpireOnlyWhenSettled`).
- **Quarantine does not end the mapping; the operator's disposition does not touch
  it.** A quarantined row is live, so its key cannot expire and a retry is answered
  `replayed` with the original evidence. After an audited drop the mapping still
  answers retries the same way and writes nothing; only an actual expiry makes the key
  a fresh admission, with a new `event_id` (the reference trace
  `ingress-recovery-drop-reference-trace`). After a release the replacement is live
  under the **same** key, so the key cannot expire until the replacement chain settles
  and, in the timed configuration, its latest durable fact is at least one horizon
  old. A retry meanwhile is replayed — never a second copy (`KeyMapsAtMostOneOutbox`,
  `ExpireOnlyWhenSettled`, `CanonicalStable`).
- **A history row waits for the actual expiry, and its purge leaves evidence.** While
  a mapping lives, every disposition on its chain is retained, even when the chain
  itself is settled (a drop, an acknowledged compaction or an audited rejected purge):
  the purge is refused until `Expire` has removed the mapping (`R25`,
  `HistoryOutlivesMapping`). After the expiry the rows can go, and the purge audit
  keeps each of them, so a dropped event is never silently lost (`R23`, `R24`,
  `NoSilentLoss`). Without the guard, a purged release record cuts the chain `Settled`
  walks, and the mapping expires under the live replacement (`M17`).
- **A release is one step, so a crash cannot split it.** The held row's retirement,
  the replacement row and the disposition record that links them commit together, and
  `Crash` preserves every durable row. A crash before the step leaves the held row
  quarantined; a crash after it preserves the whole commit. A release whose record is
  written separately is caught in its intermediate state (`ReleaseLinked`, mutation
  `M12`), and a drop without its record is a silent loss (`NoSilentLoss`, mutation
  `M13`).
- **The quarantined event may in fact have been accepted.** The re-baseline
  quarantines what the bridge never learned was accepted, which includes an
  event whose acknowledgement was lost in a crash. A release of it is a second
  Trenza event for the same occurrence under a new `event_id`; `AtMostOneAccept`
  still holds per `event_id`, and the operator — not the drainer — owns that
  decision (REFERENCE.md §8.3).
- **External data continues the bridge's stream at 2.** The bridge's signed
  `stream.start` occupies `producer_seq = 1` of its epoch (§3.3, §4.3); the
  model starts allocation at 2 and proves no data event ever takes the opener's
  sequence (`FirstDataSeqIsTwo`, `SeqDense`).
- **Crash point 4 is "before the acknowledgement is observed", not "before the
  accept".** The broker's durable accept survives the crash; only what is in
  flight is lost. If the publish was lost, the re-publish is the first accept;
  if the acknowledgement was lost, the re-publish is deduplicated. There is
  never a second acceptance.
- **Batches are all-or-nothing.** One invalid member rejects the whole batch
  (`CanAdmit`, `RejectInvalid`), and one intra-class digest disagreement rejects the
  whole batch before any commit (`RejectConflict`); a valid batch commits every
  new class in one step, in first-appearance order, never a partial prefix.
- **A conflict preserves the canonical admission.** A different-digest same-key
  arrival in horizon is `source_id_conflict`: `RejectConflict` changes no durable
  admission state.

## Non-vacuity (mutation table)

Each row makes one edit in a scratch copy of the spec and re-runs TLC (`-workers 1`,
so the trace is the shortest) with the committed constants, checking only the property
the row names; the trace length counts states from `Init`. The rows are the `M`
entries of [`tools/tla/probes/Ingress.json`](../../tools/tla/probes/Ingress.json); run
them with `make check-probes PROBES=tools/tla/probes/Ingress.json`, which writes one
record per row under `build/tlc-evidence/probes/Ingress/` and fails on a surviving
mutation.

| Row | Mutation | Property violated | Trace length |
|-----|--------------------------|-------------------|--------------|
| M01 | `Admit`: write the outbox row but skip the mapping write (non-atomic commit) | `OutboxImpliesMapping` | 2 |
| M02 | classification: drop the `ExistingConflict` digest guard (a conflicting retry is answered as an exact retry) | `ResponsesCanonical` | 3 |
| M03 | `Admit`: emit one outbox row per member of a class instead of coalescing to one | `KeyMapsAtMostOneOutbox` | 2 |
| M04 | `CanAdmit`: drop `~HasInvalid(b)` (an invalid member is admitted) | `OnlyValidAdmitted` | 2 |
| M05 | `ReplayTriple`: answer a retry with the clock value of its own arrival instead of the stored `qat` (evidence recomputed) | `ResponsesCanonical` | 3 |
| M06 | `Expire`: drop the no-live-row guard (a row expires while its event is still live) | `ExpireOnlyWhenSettled` | 3 |
| M07 | `Settled`: look only at the drainable outbox, not at quarantine (a quarantined row's mapping expires under it) | `ExpireOnlyWhenSettled` | 4 |
| M08 | `Settled`: stop the chain walk at the admitted row, not following `released_as` to a release replacement (the mapping expires while the replacement is live) | `ExpireOnlyWhenSettled` | 5 |
| M09 | `EidOf`: a re-admission after expiry reuses the expired `event_id` | `EidIdentifiesOneKey` | 6 |
| M10 | `BrokerAccept`: drop the `acc[e] = 0` dedup guard — every accept attempt increments `acc`, so a re-published, already-accepted event (its acknowledgement lost in a crash) is accepted a second time | `AtMostOneAccept` | 7 |
| M11 | `PosOf`: allocate `nextPos + Rank - 1` (an off-by-one that hands the first data event the opener's sequence 1) | `FirstDataSeqIsTwo` | 2 |
| M12 | `Release`: commit the replacement without its disposition record — equivalently, the state a crash between two separate writes would leave | `ReleaseLinked` | 4 |
| M13 | `Drop`: retire the held row without its disposition record | `NoSilentLoss` | 4 |
| M14 | `Release`: keep the held row live beside its replacement | `KeyMapsAtMostOneOutbox` | 4 |
| M15 | `Release`: re-point the mapping row at the replacement (the replayed `event_id` changes) | `CanonicalStable` | 4 |
| M16 | `Purge`: drop the eligibility guard (a history row is purged while its mapping lives) | `HistoryOutlivesMapping` | 5 |
| M17 | `Purge`: drop the eligibility guard; the purged release record cuts the chain the expiry check walks, so the mapping expires under a live replacement | `ExpireOnlyWhenSettled` | 6 |
| M18 | `Purge`: remove the history rows without appending the purge-audit record | `NoSilentLoss` | 6 |
| M19 | `Purge`: overwrite the purge audit with the latest invocation's rows instead of appending them (`IngressTwoPurges.cfg`) | `AuditIsAppendOnly` | 9 |
| M20 | Ignore the rejected-purge time floor | `ExpiryRespectsDurableFacts` | 8 |
| M21 | Check the rejected-purge time only for the mapping's original ID | `ExpiryRespectsDurableFacts` | 10 |
| M22 | Write zero as the rejected-purge time | `RejectedPurgeCommitsItsAudit` | 6 |

The `M09` trace has six states because the shortest expiry runs through a
quarantine and an audited drop instead of the publish / accept / acknowledge /
compact ladder.

## Reachability (the guards are exercised, not vacuous)

Each scenario below is confirmed reachable by adding its negation as a trap
invariant and letting TLC produce the shortest trace (`-workers 1`; length in
states, from `Init`). The rows are the `R` entries of
[`tools/tla/probes/Ingress.json`](../../tools/tla/probes/Ingress.json), which
also name the conformance fixtures each scenario stands for. A scenario that is
a precondition of a recovery step is trapped at that state: the step itself is
an action that the gated run must fire at least once (`specs/tlc-gate.json`). `R07`
and `R08` trap an outcome and do not tell which no-write action caused it.

| Row | Scenario | Trace |
|-----|----------|-------|
| R01 | the first external data event is allocated `producer_seq` 2 (the opener holds 1) | 2 |
| R02 | a second, separate admission takes `producer_seq` 3 | 3 |
| R03 | a two-member batch of distinct keys admitted in one transaction, with `producer_seq` 2 and 3 (`Rank` gives the first-appearance order) | 2 |
| R04 | **committed and not yet answered** (crash point 2 state): mapping + outbox present, the 2xx pending, nothing answered | 2 |
| R05 | the source observes the 2xx (`Answer`) | 3 |
| R06 | after a crash, a pending 2xx is older than the arrival clock (one such path is crash point 2 recovery) | 4 |
| R07 | a first arrival that is rejected (an invalid member, or an intra-batch conflict) commits nothing | 2 |
| R08 | after one admission and one no-write arrival there is still one admission | 3 |
| R09 | `persisted_local`: the event at sequence 2 is durably accepted by the broker | 4 |
| R10 | **accepted and not yet acknowledged** (crash point 4 state): `acc = 1`, acknowledgement in `ackWire`, `acked = FALSE` | 4 |
| R11 | the bridge observes the acknowledgement and learns `persisted_local` | 5 |
| R12 | **crash point 4 (i)** state: a publish in flight that the broker has not accepted — a crash here loses it | 3 |
| R13 | **crash point 4 (ii)**: an already-accepted event re-published after the crash lost its acknowledgement — the `BrokerDedup` precondition (no second accept) | 6 |
| R14 | an acknowledged event has no live row, and a pending 2xx for it is older than the arrival clock | 7 |
| R15 | **expiry after compaction**, then a same-key re-admission with a new `event_id` (the archived admission keeps the old one) | 8 |
| R16 | a **quarantined** row keeps its mapping: a same-key exact retry classifies as a replay | 3 |
| R17 | an event the broker had in fact accepted (acknowledgement lost) is quarantined | 6 |
| R18 | after an **audited drop** the mapping is live, and a same-key exact retry classifies as a replay | 4 |
| R19 | **the reference trace**: quarantine → audited drop → actual expiry → a same-key fresh admission with a new `event_id` | 6 |
| R20 | after a **release** the replacement is live, the mapping still names the original `event_id`, and a same-key exact retry classifies as a replay | 4 |
| R21 | the release replacement is durably accepted and acknowledged | 7 |
| R22 | release → replacement compacted → actual expiry → a same-key fresh admission with a new `event_id` | 10 |
| R23 | audited drop → actual expiry → **history purge**: the dropped row leaves the store and the purge audit carries its disposition | 6 |
| R24 | release → replacement compacted → actual expiry → **history purge** of the release record: the link survives in the purge audit | 10 |
| R25 | a history row is **retained while its mapping lives**, although its own chain is settled: the purge is not enabled for it until the actual expiry | 4 |
| R26 | **two separate history purges** (`IngressTwoPurges.cfg`): the audit holds the dispositions of both | 9 |
| R27 | A retry of the purged original still classifies as a replay at a strictly interior instant after purge; the admission horizon has already elapsed. | 7 |
| R28 | A purged successor keeps the mapping live, and a retry classifies as a replay, inside the renewed horizon, after all admission and disposition times have matured. | 9 |
| R29 | After two releases, the rejected terminal member is purged and the mapping expires. In the final state both predecessors are in the history-purge audit and the key has a fresh admission. | 14 |

## Why these bounds

The timed configuration, `IngressRejectedPurge.cfg`, bounds the mapping horizon at two
ticks and wall time at four ticks. This admits a strictly interior retry one tick
after purge, equality at the expiry boundary, and a purge that occurs after admission
and disposition are already old enough. Four allocatable ordinals fit one admission,
two replacements and one fresh admission. One key and one digest suffice for these
traces. TLC explores **34,508 distinct states** in this configuration. After `make
check-spec SPEC=IngressRejectedPurge`, verify the record with `make verify-evidence
RECORD=build/tlc-evidence/IngressRejectedPurge.json CLAIM_STATES=34508`.

`K = 2` source-scoped keys, `D = 2` valid digests (so a key can be claimed by a
second, conflicting digest), `E = 4` (sequence space `1..4`, of which 1 is the epoch
opener and `2..4` are allocatable), `MaxBatch = 2`, `MaxProbe = 1`, one each of
`MaxCrash` / `MaxCompact` / `MaxExpire`, `MaxOper = 2` and `MaxPurge = 1` are enough
to exercise a new admission, an exact retry, a `source_id_conflict`, an invalid-member
batch rejection, intra-batch coalescing, a two-class batch in first-appearance order,
the committed-but-unanswered state and its lost-2xx recovery, the publish / accept /
acknowledge ladder, both crash-point-4 sub-cases, compaction followed by a time-less
retry, expiry followed by a fresh same-key admission, and both quarantine recoveries —
a quarantine plus a drop, or a quarantine plus a release, is two operator steps — and
a history purge after either, while keeping the state graph fully enumerable:
**1,454,884 distinct states** (17.22 M generated), depth 21. `make check-spec
SPEC=Ingress` makes the record, and `make verify-evidence
RECORD=build/tlc-evidence/Ingress.deep.json CLAIM_STATES=1454884` checks the count.
`MaxPurge` is its own budget rather than a third `MaxOper` slot, because the purge
witnesses need a quarantine and a disposition **before** the purge. One purge is not
enough for `AuditIsAppendOnly`, which relates two purges: with one purge, an audit
that a later purge **overwrites** is indistinguishable from one that it appends to.
That claim gets a second, compact configuration, `IngressTwoPurges.cfg`
(`specs/IngressTwoPurges.tla` extends this module): `K = 1`, `D = 1`, `E = 3`,
`MaxBatch = 1`, no probe, crash or compaction, `MaxExpire = 1`, `MaxOper = 4` and
`MaxPurge = 2`. It walks one key through a chain with one release (`E1` released as
`R1`, `R1` quarantined again and dropped), the actual expiry, and two separate purges,
in **75 distinct states**, and carries `M19` and `R26`. With `E = 3`, only two
ordinals are allocatable (one admission and one replacement), so this configuration
cannot reach a second release. The default configuration also reaches only one release
for a key, because a quarantine and a release use its two `MaxOper` steps. The timed
configuration `IngressRejectedPurge.cfg` reaches a chain of two releases (`R29`), so
`Chain` is exercised past one link there. The concrete chains are stated by the
`ingress-recovery-history-purge-release-chain`, `-refused-mid-chain` and
`-two-invocations` fixtures. The three allocatable sequences `2..4` are exactly enough
for the longest path, release → expiry → re-admission (the admission, its replacement,
the re-admission), so the ordinal space is a real guard on `Admit` and `Release`; the
arrival clock is bounded by `(E - 1) + MaxProbe` because every `Admit` consumes at
least one allocatable ordinal and every other arrival consumes a probe (a `Release`
consumes an ordinal and no arrival). The extra type slot for sequence 1 is never
allocated. `MaxProbe = 1` suffices because every no-write witness (lost-2xx retry,
compacted retry, conflict, invalid) needs one probe and no property relates two of
them; the post-disposition replay witnesses `R16`, `R18` and `R20` are classification
states, so they need no probe at all. `MaxBatch = 2` covers coalescing and a second
new class in separate batches, not in the same batch.

## Reproduce

```bash
make check-spec SPEC=Ingress
make check-spec SPEC=IngressRejectedPurge
make check-spec SPEC=IngressTwoPurges
make check-probes PROBES=tools/tla/probes/Ingress.json   # the M / R rows above
```

Expected from each `check-spec` run: `Model checking completed. No error has been found.`

<!-- prose-internal: wording only; no rule, action, invariant or bound changes -->

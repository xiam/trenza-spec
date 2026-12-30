# Model: Federation replication and the durable export boundary

> **Spec:** `specs/FederationReplication.tla` formalises cursor-driven sourcing
> from a leaf domain to an aggregator, with origin-fact preservation, the
> `event_id`/`origin_seq` binding, path-based loop prevention with an appended
> traversal path, **pinned-pairing origin admission** (`origin_unpinned`, and a
> refusal that is not a gap), gap detection, the dense local **`recv_seq`** and
> the explicit **body locator** delivery reads, and the **durable export
> boundary**: the finalize transaction commits a `pending` `federated_records`
> row, one export emitter publishes the stored bytes and marks the row
> `exported`, a restart barrier drains the pending queue before publishing
> anything new, and a **last-by-subject direct get on the event-id-unique export
> subject** makes a re-drive idempotent. Update the spec whenever this document's
> replication rules, pinning rules, locator rules, export steps, crash points or
> fairness change, and vice versa (consolidated pair; see
> [`specs/README.md`](../../specs/README.md)).

This is the prose partner of
[`specs/FederationReplication.tla`](../../specs/FederationReplication.tla). It
explains what the model proves and how it maps to
[`PROTOCOL.md` §14](../protocol/PROTOCOL.md) and to
[`REFERENCE.md` §6.5 and §14.2](../reference/REFERENCE.md) (one authoritative
record with a stored body locator; durable replication — the reference
bindings).

## What it models

The aggregator `AGG` sources from its configured downstream domain `LEAF`,
processing **candidate arrivals** through one guarded accept action. Each
candidate carries real identity and its incoming traversal path
`[event_id, origin_domain, origin_seq, path]`.

- **The `event_id`/`origin_seq` binding is a fixed origin fact.** `event_id` is a
  distinct id space (`N+1..2N`) with a canonical binding `event_id = Eid(origin_seq)`
  (§14.3). A candidate that presents a known id at the wrong sequence — a
  **corrupted origin pair** — is rejected.
- **Loop prevention reads the traversal path.** The model stores `fed_path`
  (PROTOCOL.md §4.3, §14.4) as a **set** of domains, so it checks membership and not
  the order of the wire array. On accept, the aggregator adds its own domain (`AGG`)
  to the stored path. A candidate whose incoming `path` already contains `AGG` is
  not accepted. The model records both the incoming and the stored path.

`AcceptCandidate` accepts only when all four guards pass:

| Guard | Rejects | REFERENCE.md / PROTOCOL.md |
|-------|---------|----------|
| `origin_domain \in Pinned` | origins this domain has not pinned (`origin_unpinned`) | REFERENCE.md §14.2 step 1 |
| `"AGG" \notin path` (incoming) | events that already traversed AGG (loop) | PROTOCOL.md §14.4 |
| `event_id = Eid(origin_seq)` | corrupted id/seq pairs | PROTOCOL.md §14.3, §14.7 |
| `origin_seq = srcCursor + 1` | out-of-order / gap arrivals | PROTOCOL.md §14.5 |

The `Drop*` actions count that a bad candidate was available and rejected, and
**each of them leaves the source cursor unchanged**: a refusal is not a consumed
record.

## Pinned pairing, and why `fed_path` is not a trust chain

[`REFERENCE.md` §14.2](../reference/REFERENCE.md) step 1 makes v1 federation
**pinned pairing**: the operator provisions one authority key per origin domain
this domain federates with, and a record whose `origin_domain` has no pin is
refused `origin_unpinned` — **whoever forwarded it**. The model carries the rule
as `Pinned` (AGG pins `LEAF`, not `PEER`) and, more importantly, carries the case
that a check of the forwarding domain alone would miss:

**`RelayedUnpinnedCands` is the relay that confers no trust.** It is a
`PEER`-origin event whose incoming `fed_path` is `{PEER, LEAF}` — forwarded by
`LEAF`, the one domain `AGG` *does* pin, and otherwise perfectly well formed. It
is still refused, because `broker_sig` is the **origin's** and appending to
`fed_path` re-signs nothing. `OnlyPinnedOriginsAccepted` is the invariant, and the
mutation that reads the path as a trust chain — accept when **any** domain in the
incoming path is pinned — is its negative (mutation table). §14.2 states the
consequence the model reproduces: an aggregator may legitimately *relay* an event
to a domain that has not pinned its origin, and that domain refuses it.

**A refusal is not a gap.** The `Drop*` actions do not change the source cursor, so
after every refusal the next position that is due stays the one after the cursor.
`RefusalNeverAdvancesTheCursor` checks each cursor change: the new position is in the
log of accepted records. A reconnecting aggregator thus does not silently skip a
record.

## Local order and the body locator

[`REFERENCE.md` §6.5](../reference/REFERENCE.md) gives every record a dense local
`recv_seq` **and** an explicit body locator, and the model carries both as state.

- **`recvSeq` is this domain's acceptance order**, taken from one counter across
  **both** producers of the queue — sourced records and locally admitted ones —
  and dense (`RecvSeqInjective`, `RecvSeqIsDense`). It is what the export barrier
  drains in. `origin_seq` is the **origin's identity**; the model never uses it as
  a local position.
- **The body locator is stored, and exactly one column is set.** A sourced
  record's body is in the per-source stream at `src_seq`; a locally admitted one's
  is in `_trenza.log` at `log_seq`. Both columns are nullable on both row shapes
  (`TypeOK`), so `ExactlyOneBodyLocator` is a claim about the rows and not a type
  fact, and `LocatorMatchesProvenance` pins each kind to its own stream.
- **`ReadBody` is the delivery read**: a direct get by sequence on the stream the
  locator names. `rdId` / `rdGot` are history variables — the record the read
  asked for, and the `event_id` that the read returned — and
  `DeliveryReadsTheLocatedBody` checks that they are equal. The two wrong readings
  can fail for a sourced record: a read at `origin_seq` in `_trenza.log` can return a
  **locally admitted** event or nothing, and a read at `origin_seq` in the per-source
  stream can return the *previous* record or nothing.

## The export is a two-step commit, not a bare write

[`REFERENCE.md` §14.2](../reference/REFERENCE.md) step 4 makes the export
boundary **stateful**, and the model carries both steps rather than collapsing
them into the accept.

**Why here and not in a model of its own.** The properties that matter are
*relations between* acceptance and export — the cursor advances in the accept
transaction but the bytes leave in the emitter's, the exported path is the
appended one, the loop guard's input is what a peer sourced from the export
stream. A separate export module would have to restate acceptance to say any of
that, and the pair `AcceptCandidate` / `MarkExported` is exactly what the
two-step commit is about.

1. **`AcceptCandidate` — one transaction, and it publishes nothing.** It commits
   the `federated_records` row holding the accepted bytes and the appended
   `fed_path` with `export_state = "pending"`, **together with** the advanced
   source cursor.
2. **The export emitter — a separate durable step.** `ExportSubmit` takes the
   **oldest pending** row, `ExportPublishNew` appends its **stored bytes** to
   the record's own export subject and takes the sequence the stream assigns, and
   `MarkExported` records the sequence the substrate answered with as the row's
   **export locator** (distinct from the *body* locator above).

`LocalAccept` is the second producer of the same queue: an event this domain
admitted itself gets its own `pending` row with `AGG` as the **first** `fed_path`
entry (§14.2, "locally admitted events use the same row"), takes its `recvSeq`
from the same counter, and is exported by the **same** emitter. One mechanism,
one barrier, one place to look after a crash.

**Both crash points.** `ExportCrash` fires with a publication in flight, so it
lands either **before** the append — nothing is on the stream and the row is
still `pending` — or **after** it, where the bytes are on the stream and the row
is *still* `pending`. Both are reachable (see *Reachability*), and both
are recovered by the same rule.

**The restart barrier is the oldest-pending rule.** The emitter never takes a
newer row while an older one is pending, which is exactly "drains every pending
row before it publishes anything new". After a crash the oldest pending row *is*
the one the crash interrupted, so the barrier and the re-drive are one rule.

### The dedup fence is an operation the substrate has

JetStream selects by stream sequence, by subject, by next subject or by time —
**never by an arbitrary body field** — so a "direct get by `event_id`" is not
implementable, and a model with such a fence would check something that no broker
can execute. The model carries the mechanism of
[`REFERENCE.md` §14.2](../reference/REFERENCE.md):

- **The export subject is event-id-unique**: `_trenza.fed.<tok(this_domain)>.<event_id>`,
  modeled as `ExportSubject(e)`. Peers source the wildcard, so the finer subject
  costs them nothing.
- **The fence is a last-by-subject direct get on the record's own subject.**
  `subjLast` is the stream's last-by-subject index and is **the only record of the
  stream that the fence reads**: `ExportPublishNew` fires on a miss,
  `ExportPublishDedup` on a hit. `pubSeq` / `pubPath` / `pubCount` record what reached
  the wire. The emitter does not read them; the invariants and `ReturnedCands` do.
- **The mark is not an oracle either.** The sequence the substrate answered with
  — the PubAck's on a fresh append, the direct get's on a hit — is carried in
  `ackSeq`, and `MarkExported` stores *that*. `AnswerNamesThisRecord` checks that
  the answer belongs to the row being marked.
- **The subject-uniqueness assumption is explicit.**
  `ExportSubjectsAreUnique` says two distinct events never share an export
  subject; `LastBySubjectIsThisRecordsSequence` says the last message on an
  event's subject is that event's own publication, which is precisely what lets a
  hit mean "already published". The negative is a subject that drops the
  `event_id`: the fence then finds **another record's** message, and a record is
  marked `exported` that never left the domain.

**What leaves the domain is a wire fact.** `pubPath` records the path of the
envelope actually placed on the export stream — not the path in the local row.
Loop prevention only works if the *next* domain sees this one
([PROTOCOL.md §14.4](../protocol/PROTOCOL.md)), so
`PublishedCarriesThisDomain` is checked over the published bytes.
`ReturnedCands` closes the loop inside the model: a candidate built from an
envelope **this domain published** is available to `AGG` (the `A → B → C → B`
return hop), and the loop guard makes it inadmissible. If the emitter published the
path without the appended domain, `PathAppendsAgg` would still hold and
`PublishedCarriesThisDomain` would fail.

## The cursor and the pending row

§14.2 says that the source cursor never advances past a record that is not durably
queued for export. The cursor is committed **with** the `pending` row, before any
export. The cursor can therefore stand past a record that is not yet exported. The
model checks the rule as an invariant:

> `CursorCoversOnlyRecordedRecords` — the cursor never advances past a record
> that is not at least **durably recorded for export**. Everything up to the
> cursor is `pending` (queued, and the barrier will publish it) or `exported`.

That is what "a reconnecting aggregator never skips a record" rests on. A stronger
rule, that the cursor never passes an **unexported** record, would be false for this
design.

## Invariants proved

| Invariant | Meaning (PROTOCOL.md / REFERENCE.md) |
|-----------|--------------------|
| `OnlyPinnedOriginsAccepted` | **Pinned pairing.** Every accepted record names an `origin_domain` this domain has pinned; an unpinned origin is `origin_unpinned` **whoever forwarded it**, including a relay from a pinned partner. `fed_path` is loop prevention, never a trust chain (REFERENCE.md §14.2 step 1). |
| `OriginFactsPreserved` | Each accepted entry has a pinned `origin_domain`, an `origin_seq` that the leaf produced and an `event_id` of the leaf's id space (§14.3). |
| `BindingSound` | No corrupted id/seq pair is ever accepted (§14.3). |
| `ContiguousNoGap` | Accepted origin sequences are exactly the contiguous prefix up to and including the cursor (§14.5). |
| `EventIdInjective` / `NoDuplicateSeq` | Each `event_id` / `origin_seq` occurs at most once in the accepted log (§14.4). |
| `LoopFree` | No event whose **incoming** path contained `AGG` is accepted — including a candidate rebuilt from an envelope this domain itself published (§14.4). |
| `PathAppendsAgg` | The stored path is the incoming path plus `AGG` (`path = in_path ∪ {AGG}`, a set; §4.3, §14.4). |
| `RecvSeqInjective` / `RecvSeqIsDense` | **Local order** (§6.5). One dense `recv_seq` over **both** producers of the queue — sourced records and locally admitted ones — so "the oldest pending row" is a total order the barrier can drain in, and `origin_seq` is never used as a local position. |
| `ExactlyOneBodyLocator` | Every accepted record carries **exactly one** body locator — `log_seq` or `src_seq`, never both and never neither. Both columns are nullable on both row shapes, so this is a claim about the rows (§6.5). |
| `LocatorMatchesProvenance` | ... **and it matches the record's provenance**: a sourced body is in the per-source stream at the sequence *that* stream assigned, a locally admitted one in `_trenza.log` — which is why the locator is stored rather than derived from `origin_seq` (§6.5, §14.2 step 4). |
| `DeliveryReadsTheLocatedBody` | **A read through the stored locator returns this record's `event_id`.** Checked on the history variables that the read leaves behind (§6.5). |
| `CursorSound` | The source cursor never runs ahead of what the leaf produced (`srcCursor <= leafProduced`). |
| `RowExistsForEveryRecord` | The `federated_records` row **is** the export state: a row exists exactly for the records that were accepted (REFERENCE.md §14.2). |
| `CursorCoversOnlyRecordedRecords` | **The cursor never passes a record that is not durably queued for export** (§14.2; see above). |
| `ExportSubjectsAreUnique` | **The subject-uniqueness assumption, made explicit.** Two distinct events never share an export subject — which is what makes a last-by-subject direct get a statement about *this* record (§14.2). |
| `LastBySubjectIsThisRecordsSequence` | ... in operational form: the last message on an event's export subject is that event's own publication, absent while it has not been published. This is what lets a fence hit mean "already published". |
| `AnswerNamesThisRecord` | The sequence the substrate answered with — the PubAck's, or the direct get's — belongs to the row the emitter is about to mark, so `MarkExported` stores a locator of its own record and not an oracle's. |
| `ExportedImpliesPublished` | A row is `exported` only after its bytes are on the export stream, and its `export_seq` is the sequence **that stream** assigned — the export locator a later direct get uses (§14.2). |
| `NoRecordExportedTwice` | **At most once on the wire.** No record is appended to the export stream twice, whether a crash lands before or after the append; the direct get is what makes the re-drive idempotent. |
| `PublishedImpliesRecorded` | Nothing reaches the export stream that is not a committed row: the emitter publishes **from** the row, never around it. |
| `ExportSeqOnlyWhenExported` | `export_seq` is NULL until the emitter marks the row `exported` (REFERENCE.md §9.3, the `export_seq` column). |
| `ExportSeqInjective` | No two records claim the same export sequence. The model has one stream incarnation; the index `federated_records_locator` is unique for each incarnation (REFERENCE.md §9.3). |
| `PublishedCarriesThisDomain` | **Every copy that leaves this domain carries this domain** (PROTOCOL.md §14.4, REFERENCE.md §14.2 step 3) — checked over the **published** bytes, which is what lets the next domain's identical loop guard refuse the return hop. |
| `ExportOrderMatchesAcceptance` | **The barrier's order.** Two published records are on the export stream in the order in which they were accepted. The rule that an older pending row goes first is the guard of `ExportSubmit`. |
| `RefusalNeverAdvancesTheCursor` (action property) | When the source cursor changes, its new position is the `origin_seq` of a record in the accepted log. The `Drop*` actions leave the cursor unchanged (§14.2). |

## Liveness proved

| Property | Claim |
|---|---|
| `EveryPendingRecordIsExported` | Every `pending` row eventually becomes `exported`: the model's liveness form of the restart barrier of REFERENCE.md §14.2. `NoRecordExportedTwice` is the *at most once* half. |

**The fairness it needs, declared.** `FairSpec` adds weak fairness of the
emitter's four steps — `ExportSubmit`, `ExportPublishNew`, `ExportPublishDedup`,
`MarkExported` — and **nothing else**: no fairness asserts that a candidate ever
arrives or that a record is ever accepted. The claim has two conditions: the emitter
continues to run, and the number of crashes is bounded (`MaxCrash`). That the emitter
runs is an operational duty, as in
[`REFERENCE.md` §7.4](../reference/REFERENCE.md) for the broker outbox.

## Non-vacuity (mutation table)

Each row describes one edit of the module and a property that the edit violates. The
rows have no committed probe. To check a row, see
[`specs/README.md`](../../specs/README.md#probes-mutation-and-reachability-rows).

| Edit (mutation) | Property violated |
|-----------------|-------------------|
| `AcceptCandidate`: drop the `origin_domain \in Pinned` pinning guard | `OnlyPinnedOriginsAccepted` — an unpinned origin enters the log |
| **`AcceptCandidate`: read `fed_path` as a trust chain** — accept when *any* domain in the incoming path is pinned | `OnlyPinnedOriginsAccepted` — a `PEER`-origin record **relayed by the pinned `LEAF`** is accepted, which is exactly the transitive trust v1 does not have |
| `AcceptCandidate`: drop the `"AGG" \notin path` loop guard | `LoopFree` — a post-traversal loop candidate is accepted |
| `AcceptCandidate`: drop the `event_id = Eid(origin_seq)` binding guard | `BindingSound` — a corrupted origin pair is accepted |
| `AcceptCandidate`: drop the `origin_seq = srcCursor + 1` order guard | `ContiguousNoGap` — the cursor advances over a gap |
| **`DropUnpinnedOrigin`: advance the source cursor on the refusal** (treat a refused record as consumed) | `ContiguousNoGap`, `CursorCoversOnlyRecordedRecords` and `RefusalNeverAdvancesTheCursor` — the cursor passes a record that nothing recorded |
| **`AcceptCandidate`: advance the cursor and leave `expState` unchanged** (no `pending` row) | `RowExistsForEveryRecord` and `CursorCoversOnlyRecordedRecords` — the cursor stands past a record nothing is queued for |
| **`AcceptCandidate`: store no body locator** | `ExactlyOneBodyLocator` — neither column is set |
| **`BodyAt`: read a sourced body at `origin_seq` in `_trenza.log`** | `DeliveryReadsTheLocatedBody` — the read returns a **locally admitted** event or nothing |
| **`BodyAt`: read a sourced body at `origin_seq` in the per-source stream** (right stream, origin's numbering) | `DeliveryReadsTheLocatedBody` — the read returns another record or nothing |
| **`ExportSubmit`: take any pending row instead of the oldest** (no restart barrier) | `ExportOrderMatchesAcceptance` — a newer record overtakes an older pending one |
| **`ExportPublishNew`: drop the last-by-subject fence** (append also on a re-drive) | `NoRecordExportedTwice` — after a crash that follows the append, a second copy is appended |
| **`ExportSubject`: drop the `event_id`** — publish every record on one subject | `ExportSubjectsAreUnique`; also `ExportedImpliesPublished`, because the fence can hit **another record's** message and mark a record `exported` that never left the domain |
| `MarkExported`: drop the requirement that the stream answered | `ExportedImpliesPublished` — a row claims an export that never happened |
| **`ExportPublishNew`: publish the path without this domain** (record the append only locally) | `PublishedCarriesThisDomain` — the local row still shows `AGG`, the wire copy does not, and the next domain cannot see this one |
| `FairSpec`: drop the weak fairness of the four emitter steps | `EveryPendingRecordIsExported` — a behaviour can stutter forever with a `pending` row |

## Reachability (the guards are exercised, not vacuous)

The model permits the scenarios below. They have no committed probe. The `Drop*`
actions count a refusal and do not record which candidate caused it.

- A loop, unpinned-origin, corrupted-pair or gap candidate is available and the
  matching `Drop*` action fires.
- **A `PEER`-origin record relayed by the pinned `LEAF`** is available and inadmissible,
  and `DropUnpinnedOrigin` is enabled.
- **The cursor stands past a record that is still `pending`** (see *The cursor and the
  pending row*).
- A locally admitted record's body is read through its `_trenza.log` locator, and a
  sourced record's body through its per-source locator.
- **The crash window:** the bytes are on the export stream, the row is still `pending`,
  and no submission is in flight.
- **The fence hits:** a re-drive's last-by-subject get finds the record on its own export
  subject, and the row is still `pending`.
- **An envelope that this domain published comes back** (`A → B → C → B`): it is available
  and inadmissible, and `DropLoop` is enabled.
- After a crash **before** the append, the record is published and marked.
- After a crash **after** the append, the re-drive marks the record without a second copy.
- Both leaf events are exported and the source cursor is complete.
- Three records leave in acceptance order, a **locally admitted** one between two sourced
  ones.

## Statistics

At the committed constants the model enumerates **143,535 distinct states**
(1,468,152 generated), depth 26.

**What the size comes from.** The delivery read adds two history variables (`rdId`,
`rdGot`), which multiply the state count. The last-by-subject index (`subjLast`), the
substrate's answer (`ackSeq`) and the two locator columns are functions of state that
the model already carries, so they change what can be *asserted* without changing what
can be *reached*. The read is necessary for the §6.5 locator claim, which justifies its
cost.

## Why these bounds

`N = 2` origin events, `MaxDrop = 2` recorded rejections per refusal class, `MaxLocal = 1` locally
admitted event and `MaxCrash = 1` emitter crash exercise the accept, binding,
loop, pinning and gap paths on the supported constrained-DAG shape, plus both
crash points of the export, both kinds of body locator and the interleaving of
the two producers of the one queue — while keeping the state graph fully
enumerable. `N = 2` gives two sourced positions, so a read of the per-source stream at
`origin_seq` instead of at the stored `src_seq` can return a *different accepted
record*. `MaxLocal = 1` is enough for the one-emitter-two-producers claim, and one
locally admitted body in `_trenza.log` is all a wrong sourced read needs to find.
`MaxCrash = 1` reaches each of the two crash points, in different behaviours.
Arbitrary peer meshes and server-side replication filtering are out of v1 scope
(PROTOCOL.md §14.1, §14.7, §20.1).

## What the model abstracts, stated

- **No clocks and no cryptography.** `broker_sig` verification is not modeled.
  `Pinned` is the configured trust: the set of origins whose authority key this domain
  holds. What the model checks is the *admission rule* (only a pinned
  origin is accepted, and a relay does not create a pin), not the signature check
  that implements it.
- **The pinning set is fixed.** Provisioning and rotating an origin's authority
  key are out of scope; `Pinned` never changes during a behaviour.
- **One source, one origin domain.** The cursor is `LEAF`'s, so gap detection and
  contiguity are checked over one origin's sequence. §14.2's cursor is per source
  domain; the interaction of several sources is outside this model.
- **The per-source stream's numbering is a fixed offset from `origin_seq`.** In a
  real deployment the offset depends on when this domain started sourcing and on
  what the origin's own log held; the model fixes it (`SrcBase = 1`) because the
  claim is that the two numberings are **independent**, not what the offset is.
  The model shows that the stored locator resolves. It does not prove that a locator
  is *underivable*, which is a design statement of §6.5.
- **Delivery ordering is not modeled here.** `recv_seq` density and injectivity
  are, and the export barrier drains in `recv_seq` order. The per-recipient
  delivery order is a rule of REFERENCE.md §6.5;
  [`DeliveryResponder.tla`](delivery-responder.md) does not model it either.
- **`pubSeq` / `pubPath` / `pubCount` are the model's record of the wire**, not
  broker state. The emitter's fence reads `subjLast` and its mark reads `ackSeq`.
  `ReturnedCands` reads `pubSeq` and `pubPath` to build the envelopes that come back.
- **The entitlement rows the finalize transaction also writes** (§14.2 step 4) are
  out of scope (Binding 2). [`DeliveryResponder.tla`](delivery-responder.md) starts
  from rows that are already entitled, so it does not check that write either.
- **The export stream is append-only here.** Nothing is ever deleted from it, so
  this model's evidence says nothing about export **retention**: the sweep's
  trims, the trim and progress controls, the export checkpoint and the audited
  acceptance of an export gap (REFERENCE §13.1, §14.6) are
  [`ExportRetention.tla`](export-retention.md)'s subject, which assumes this
  model's per-record admission rules rather than restating them.

## Reproduce

```bash
make check-spec SPEC=FederationReplication
```

Expected: `Model checking completed. No error has been found.`

<!-- prose-internal: wording only; no rule, action, invariant or bound changes -->

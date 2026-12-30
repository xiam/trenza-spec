# Model: Delivery responder — the closed acknowledgement machine and the broker outbox

> **Spec:** `specs/DeliveryResponder.tla` formalises the per-(event, recipient)
> delivery-state machine: per-attempt delivery tokens, endpoint binding across
> two credentials of one principal, the **durable fetch record** — keyed by the
> `fetch_id` **alone**, consumed by **every** response-producing fetch — that
> makes the `fetch_id` replay exact, its retry horizon as a **compacting
> tombstone** (the batch cleared, the identity kept), the **totality** of the
> fetch and ack handlers, deadlines, `MaxDeliver` exhaustion, **class-gated**
> expiry, conditional termination, terminal conflicts, and the crash-safe
> emission boundary of the **one broker outbox** that acks share with the
> broker's non-ack control-plane events — including the row's **durable
> identity** (`event_id`, `producer_seq`, `core_digest`) and the acceptance-index
> tombstone that answers a re-drive as an exact replay — and the two rules that
> bound that outbox: the **receipt cut** (a delivery row whose event is an `ack`
> authors no receipt) and the **outbox bound** over
> un-emitted rows only (a decision whose rows do not fit is not taken, and
> emission releases capacity). Update the spec whenever
> this document's state machine, token rules, fetch-record rules, handler
> classification, retention-class distinction, event identity, or emission
> boundary change, and vice versa
> (consolidated pair; see [`specs/README.md`](../../specs/README.md)).

This is the prose partner of
[`specs/DeliveryResponder.tla`](../../specs/DeliveryResponder.tla). It explains
what the model proves and how it maps to
[`REFERENCE.md` §7.3, §7.4 and §9.3](../reference/REFERENCE.md) (**Binding 3** —
the interposed delivery responder and the broker outbox) and to
[`PROTOCOL.md`](../protocol/PROTOCOL.md) §6.2
(per-recipient delivery state), §7 (the acknowledgement ladder), §9 (admission),
§10.3 (the acceptance index) and §13.1 (retention classes). It is paired with
[`Acknowledgement.tla`](../../specs/Acknowledgement.tla), which models the ladder itself;
this module models the machine that *produces* the `delivered` and `processed`
rungs. It is the proof obligation of
Binding 3 (REFERENCE.md §7.3).

**Example: two stores, one attempt.** The stores S1 and S2 belong to the principal P on the host H and share one
credential. An event targets the registered stream of S1. S1 fetches it with the fetch identifier F1. Before the deadline,
S2 fetches with a new identifier F2. Both fetch records name the same delivery row, and both answers carry the same live
token. S2 can acknowledge the event as processed. The result is one processed row and one processed receipt. Two other
outcomes are possible instead. After a `nak`, the row is `entitled` again and keeps its attempt count, and each store can
fetch the next attempt while attempts remain. A `term` ends the row for both stores. The broker cannot give the row to S1
alone, because it identifies the credential and not the store.

For a stream target, Binding 2 supplies a single host-scoped row. In this
example, S1 and S2 both act as endpoint 1. The committed probe `R01`
(`tools/tla/probes/DeliveryResponder.json`) reaches a state where two distinct fetch
records at that endpoint name the same row, processed on its first attempt.
The model starts with entitlement rows already constructed.

## What it models

**Receivers never touch the log.** A receiver fetches and acknowledges through
the delivery responder, over the HTTP binding or over the additional NATS binding
([`REFERENCE.md` §7.3](../reference/REFERENCE.md)). The bearer credential (HTTP) or
the request subject (NATS) proves the endpoint. An endpoint
**is a credential** `(P, H, C)` — the host alone does not identify it
([`REFERENCE.md` §3.5](../reference/REFERENCE.md)) — so the two `Endpoints`
are two **credentials of one principal** competing for the same principal-wide
inbox rows. The model
abstracts endpoints as opaque identities. They can stand for two hosts, or for
one host whose credential was re-issued. The model has no revocation step.
`FetchWrongEndpointRefusal` refuses the `fetch_id` of the other endpoint, and
`AckStale` refuses its token while the row is not terminal. The
delivery table, not a JetStream consumer, is the state.

**The row is the proof of a pending delivery.** Each of the `R` rows is one
(event, recipient) pair and carries the state, the attempt counter, the active
delivery token, the endpoint that holds the attempt, and the client-minted
`fetch_id` of that attempt. **The token is the attempt ordinal**: `tok[r] =
att[r]` exactly while the row is `delivered`, and 0 otherwise. A token from a
superseded attempt is therefore literally a smaller number, so a `stale_delivery`
counterexample is readable straight off the trace.

**The closed state machine.** Every transition is one serialized transaction and
every reply follows its commit. The two marked `+ack` are the **only** ones that
insert a `broker_outbox` ack row, and only for a row whose event is not itself an `ack`
(`+ack*`: the receipt cut, below):

```
entitled  --Fetch-------->  delivered {token = attempt + 1, endpoint, fetch_id} +ack*
delivered --Ack processed->  processed    (terminal)                            +ack*
delivered --Ack term------>  terminated   (terminal)
delivered --Ack nak------->  entitled     (attempt PRESERVED; the next fetch
                                           mints the next attempt's token)
delivered --deadline------>  entitled     (redelivery, attempt < MaxDeliver)
entitled | delivered --sweep->  exhausted (terminal, attempt = MaxDeliver)
entitled | delivered --sweep->  expired   (terminal, only if the row's retention
                                           class permits expiry)
```

**Closed is not unconditionally terminating.** Every path *out* of a state is
enumerated, but [`REFERENCE.md` §7.3](../reference/REFERENCE.md) states the
machine's termination **with its assumptions**, and the model says the same
thing. `cls` is the row's retention class
([PROTOCOL.md §13.1](../protocol/PROTOCOL.md)) reduced to the one distinction the
claim needs — `expiring` (`default` / `ephemeral`: the sweep may expire it) or
`ack_critical` (`ack-critical`, or an unresolved `directive`). `SweepExpired` is
**unavailable** to an `ack_critical` row (`ExpiredRowsWereExpiryEligible`). The
model checks this class only. It does not track which event still owes a
compaction-authorizing ack. It checks three conditional
claims, under the **declared** per-row weak fairness of the deadline and the two
sweeps (`FairSpec`) and no fairness at all on the fetch:

| Property | Claim |
|---|---|
| `EveryAttemptEnds` | a `delivered` row always leaves `delivered`. The property does not say by which action. |
| `CeilingRowsTerminate` | a row that reaches `MaxDeliver` **attempts** reaches a terminal state. |
| `ExpiryEligibleRowsTerminate` | a row whose class permits expiry reaches a terminal state, fetched or not. |

The complementary case is deliberate and is **not** claimed: an `entitled`,
`ack_critical` row below the ceiling changes only when a
further fetch arrives. It is an entitlement waiting for a recipient that has not come
back. The reachability table has such a row in a state where no fresh selection is
possible.

**This responder authors only two rungs.** The `ack` payload's `state` is closed to the six
rungs of the protocol ladder, and this responder authors `ack` events for `delivered` and
`processed` only ([`REFERENCE.md` §7.4](../reference/REFERENCE.md)). The machine's
**non-ladder** terminals — `terminated`, `exhausted`, `expired` — are durable
delivery-state rows reported by the operator commands: recording one inserts **no**
outbox row, consumes no `event_id`, and is not federated in v1. `AckKinds` in the
model is therefore `{"delivered", "processed"}`, and `aKind` ranges over those two
plus the broker's non-ack `control` kind, so the model cannot represent an ack row
for a non-ladder terminal — an insert of one is a `TypeOK` violation (see the
mutation table).

**An `ack` event is never itself receipted.** A receipt is an ordinary event routed
`direct` to the producer of the event it acknowledged, so that producer's own fetch
selects it like any other row
([`REFERENCE.md` §7.4](../reference/REFERENCE.md)). `evAck[r]` says that row
`r`'s **event** has type `ack`; it is fixed at `Init` by parity like `cls` (odd rows
carry an ordinary event, even rows an `ack` event), so one behaviour carries a mixed
batch, an `ack`-event-only batch and an ordinary row. The parity also makes each
`ack`-event row `ack_critical`, so the model does not check the expiry of an
`ack`-event row. `evAck` changes only the receipts and the outbox room that they need.
`Receipted(B)`, the rows of a batch that **do** author a receipt, excludes the row: only
those rows take an ordinal, a `producer_seq` and an outbox row, and a `processed`
ack of an `ack`-event row (`AuthorsReceipt`) mints nothing. `AckEventsAreNeverReceipted`
states the cut (no ack row's owner is an `ack`-event row), and
`AckOutboxIsTransactional` is scoped to the rows that author a receipt. The cut is
what stops the chain *receipt → receipt of the receipt → …* without end. An
`ack`-event row needs **no**
outbox room, so a batch of such rows is answered even when the outbox is at its bound.

**What the outbox bound counts.** `OutCap` is the bound of the single `broker_outbox`
([`REFERENCE.md` §7.4, §12.1](../reference/REFERENCE.md)) and it counts the
**un-emitted** rows only (`Unemitted`): a row the emitter has marked `emitted` is
history and holds no backpressure, so **emission releases capacity** — the property
that makes a bound over a drained queue relieve backpressure at all. Every deciding
transaction that would mint a row — a fetch, a `processed` ack, an enrollment
commit (`ControlEvent`) — checks `Room(k)` for **all** the `k` rows it would insert
before it writes, so at the bound the action is simply **not enabled**: a refused
decision is not a step, and it leaves every variable alone. `OutboxBoundHolds`
states that the bound is never exceeded. The totality invariants classify the
refusal of a fetch or an ack. `ClsOutboxFull` holds for an unused `fetch_id` when the endpoint holds no row,
some row is eligible, and no batch fits (a batch of `ack`-event rows always fits).
`NoOutboxRoomForAck` is a
`processed` ack of a row that must author a receipt with no room. `A` is **not
the product bound**: it is the check's lifetime horizon for allocation ordinals, and
`OutCap < A` is what lets a behaviour mint more rows over its life than the outbox
ever holds at once.

**The fetch record is what makes the replay exact.** The delivery rows **cannot**
answer a retry, and that is the point of
[`REFERENCE.md` §7.3](../reference/REFERENCE.md)'s fetch record: rows move on — a
deadline passes, a NAK lands, an ack makes the row terminal — so a `fetch_id`
whose rows are no longer `delivered` would look like a *fresh* request and pick
up whatever is eligible then, which is the opposite of a replay. The fetch
transaction therefore also writes a **durable record** naming the exact row set it
returned (`frSet[f]`) and the endpoint it answers (`frEp[f]`).

**The record is keyed by the `fetch_id` alone, and every response-producing fetch
consumes its identifier.** §7.3 is explicit that the lookup must be able to say
*"this identifier has been used"* **whoever** presents it, so:

- **used-ness is the endpoint column**, `Used(f) == frEp[f] # NoEndpoint`, and
  **not** the emptiness of the recorded row set. The set is empty in three cases: an
  unused identifier, a recorded **empty** answer, and a retired record. `Used(f)` and
  `frExp[f]` tell them apart;
- `FetchHeldOnly` (held rows re-returned, same tokens, nothing new selected) and
  `FetchEmptyAnswer` (nothing eligible, nothing held) therefore **write the
  record**. They are answers, so they consume the `fetch_id`; they are just
  answers that move no row. `AnsweredFetchIdsAreUsed` and `RecordNamesTheAnswer`
  check exactly that, against the history variable `hAns`, which records what
  **every** answered `fetch_id` named whether or not the responder wrote
  anything;
- **the endpoint is verified after the lookup.** The record is found by
  `fetch_id`; `frEp` is then compared. A `fetch_id` presented by another endpoint
  is `FetchWrongEndpointRefusal`, a typed refusal — **never** a lookup miss that
  falls through to a fresh selection;
- `CanFetch` selects **only under an unused `fetch_id`**, globally, so a used one
  can never name a row its original batch did not contain, whatever became of
  those rows since (`FreshSelectionNeedsAnUnusedFetchId`);
- `FetchReplay` answers **from the record**, and only for the endpoint the record
  names. The history variables `rpEp` / `rpFid` / `rpAns` hold the endpoint, the
  identifier and the row set, and `ReplayAnswersFromTheRecord` checks them. The model
  does not carry the tokens, deadlines and order of the replayed answer; they are rules
  of the binding ([`HTTP-BINDING.md` §8.4](../protocol/HTTP-BINDING.md));
- the record answers only for `fetch_retry_horizon` (§18.3), abstracted to the
  action `RetireFetchRecord`. After it, `FetchExpiredRefusal` is the stable typed
  `fetch_expired` — a **refusal**, never a fresh selection.

**The horizon compacts the batch and keeps the row — a tombstone, not a
deletion.** This is §7.3's rule 1. `RetireFetchRecord` **clears `frSet[f]`** and
**keeps `frEp[f]`**. Because `Used(f)`
is the **endpoint column**, used-ness survives the compaction: *compaction never turns a
used identifier back into a fresh one*. The model carries no timestamps, so
`first_used_at` and the ULID instant of the §7.3 tombstone are outside it.

| Claim | What it says |
|---|---|
| `RetiredRecordIsATombstone` | the **shape**: a retired record is still used and names **no** batch (`Used(f) ∧ frSet[f] = {}`). |
| `TombstoneRefusesAndNeverSelects` | the **behaviour**: under a retired identifier **no** endpoint can obtain an answer — not a selection, not a held-only or empty answer, not the exact replay — and the endpoint the tombstone names gets `fetch_expired` while any other gets the wrong-endpoint refusal. |
| `FetchRecordIsWriteOnce` | the **identity never moves**, not even at the horizon: `frEp` is written once and never rewritten, `frExp` is one-way, and the batch is written once and thereafter only **cleared**, by the horizon and by nothing else. |

Two invariants are scoped to agree with the tombstone. `RecordNamesTheAnswer`
claims that the record names what
was answered **while it still answers** (`~frExp[f]`) — a tombstone names no
batch, and `RetiredRecordIsATombstone` covers what it does hold instead.
`ReplayAnswersFromTheRecord` is stated against **both** the durable record and the
`hAns` observer: while the record holds its batch the replayed set is that batch,
and after compaction it is still what the answering transaction recorded, which a
compaction cannot rewrite. The negative is a retirement that **deletes** the row, which
§7.3 rules out: `Used(f)` comes back to `FALSE` and the identifier selects fresh rows again.

**Both handlers are total, and that is checked.** For every `(endpoint,
fetch_id)` and every ack `(endpoint, row, token,
outcome)` of the model's bounded sets, **exactly one class** applies in every reachable state
(`FetchHandlerIsTotal`, `AckHandlerIsTotal`). The classes use the actions' guards without
the check bound `MaxProbe`. One class can contain several actions: `ClsAnswer` covers a
selection, a held-only answer and an empty answer. A guard that is too narrow leaves a case
with no class. For example, with
`stale_delivery` restricted to `delivered` rows, an ack against an `entitled` row
matches **nothing**, and the invariant
fails in the *initial state*. The two `outbox_full` classes (§12.1) have no step in the model.

**Refused and replayed, never mutating.** Five paths write nothing durable, and
that is the whole claim (checked as `IdempotentPathsWriteNothing`; the history
variables are outside it by construction):

| Path | Rule |
|---|---|
| `FetchReplay` | a retry from the **same** endpoint carrying the **same** `fetch_id` is answered from the fetch record with the same row set — no new attempt, no new selection, nothing written. This is the lost-fetch-reply path. |
| `FetchExpiredRefusal` | past `fetch_retry_horizon` the record is a **tombstone** and no longer answers, so a retry from the recorded endpoint is refused with the stable typed `fetch_expired`. Never a fresh fetch. |
| `FetchWrongEndpointRefusal` | a `fetch_id` presented by an endpoint that the record does not name, retired or not: the record is found by identifier and the recorded endpoint then refuses it. A refusal, never a miss that selects. |
| `AckStale` | `stale_delivery`: an ack against **any non-terminal row** that lacks a matching active token or endpoint — wrong token, wrong endpoint, or the `entitled` case, a late ack carrying the former token of an attempt a NAK or a deadline already cleared. A late NAK cannot race a newer attempt. |
| `AckReplayed` | `ack_replayed`: any ack against a **terminal** row changes nothing, whatever token it presents. The model does not carry the returned outcome. |

`FetchHeldOnly` and `FetchEmptyAnswer` are deliberately **not** in that table:
they answer, so they write their record.

**One broker outbox, one cursor, one emitter.** The ack rows are **not** the
broker's only events: the enrollment control plane — `identity.revision`,
`enrollment.pending`, `enrollment.decision` — is authored by the same principal
on the same stream, so
[`REFERENCE.md` §7.4 and §9.3](../reference/REFERENCE.md) give the two paths
**one** `broker_outbox`, **one** `broker_producer_cursor`, and **one** emitter
draining in `producer_seq` order. The model carries that boundary rather than
excluding it: `ControlEvent` is a non-ack deciding transaction that takes the
next ordinal and takes its position **from the same cursor**, at any point between the
ack rows, and `aKind[n] = "control"` marks the row (it owns no delivery row, so
`aOwner` stays `NoRow` — `AckRowsHaveADeliveryRow`). Three claims cover both
kinds together: positions form one dense sequence (`PositionsAreDense`),
admission accepts them in `producer_seq` order
(`EmissionInProducerSeqOrder`), and everything admission has accepted from this
principal occupies a contiguous prefix of its positions
(`AdmittedPositionsAreAContiguousPrefix`). Two independent cursors would
break the first; two independent emitters would break the other two.

**The broker outbox obeys sign-at-commit.** The broker is an enrolled `service`
principal with a stream of its own, so an `ack` event is an ordinary event of
that stream and §8.2 applies to it: the transaction that *decides* the
event also mints, positions, times and signs it, and stores its canonical bytes
([`REFERENCE.md` §7.4](../reference/REFERENCE.md)). The model has no envelope bytes and
no signature. Its deciding transaction allocates the
`event_id` (modeled as the allocation ordinal `nextEv`), takes the next `producer_seq` from
the **broker principal's single
producer cursor** (`bCur`), and stores a time (`aTime`), a signing-key marker (`aKey`) and
a digest tuple (`aDig`). The
row's **durable identity** is the triple `event_id`, `aPos`, `aDig`, and
nothing outside the deciding transaction re-derives any part of it
(`MintedIdentityIsComplete`, `EventIdentityIsDurable`).

**The emitter submits the stored values.** A single emitter drains the outbox
in `producer_seq` order, of any kind. `SubmitEvent` takes the oldest un-emitted
row and presents `aPos` / `aDig` / `aKey` **as stored** (`EmitterSubmitsStoredBytes`
compares the three values). Admission
answers it, and only then is the row marked emitted (`MarkEmitted`).
`EmitterCrash` loses the in-memory submission and the not-yet-written `emitted`
mark; the row, its identity triple and the broker's tombstone all survive
(`EmittedMarkIsDurable`).

**Admission is the acceptance-index tombstone, not a counter.** `tRes` / `tKey` /
`tDig` are the write-once tombstone of a broker `event_id`
([PROTOCOL.md](../protocol/PROTOCOL.md) §10.3,
[`REFERENCE.md` §9.2](../reference/REFERENCE.md) step 3). `tKey` is the signing-key marker
that was accepted, and `tDig` the digest. The **producer key** of the protocol is another
value: `(stream_id, stream_epoch, producer_seq)`. The model has one stream and one epoch,
and `tDig` contains the `producer_seq`, so the digest comparison covers the producer key.
A submission is answered by comparing the presented pair against the tombstone:

| Tombstone | Presented pair | Answer |
|---|---|---|
| none | — | `AdmitFresh`: records the tombstone with this key marker and digest |
| present | marker **and** digest equal | `AdmitReplay`: answers from the tombstone, writes nothing durable |
| present | marker **or** digest different | `AdmitReuse`: `event_id_reuse` — a Phase A refusal that records nothing and leaves the row pending |

The tombstone is per `event_id`, so the same three answers cover an ack row and a
control row alike.

That is what makes the no-duplicate claim a **checked composition** rather than an
assumption. Because the emitter presents the stored values, a re-drive after a
crash between admission-success and the `emitted` mark carries the same marker and
the same digest, so it lands on `AdmitReplay`
(`ReDrivePresentsStoredIdentity`); `NoEventIdReuse` says `AdmitReuse` never
happens; and `EventAdmittedAtMostOnce`
says at most one acceptance exists per `event_id`. A pending row can have no
acceptance yet: that the emitter eventually submits it is an operational condition
(the emitter runs, §7.4), and no property of this model states it. A re-drive after a crash
**before** admission is a fresh admission of the same stored values.

**Why a rebuild could not be a replay.** `CursorIsAheadOfStoredPositions` is the
reason: the broker principal's cursor is always strictly ahead of every position
it has already stamped, so an envelope rebuilt at send time from the cursor would carry a
different `producer_seq` — and, taken after a restart, a different
`producer_time` — hence a different digest, hence `event_id_reuse` instead of a
replay.

### Abstractions (stated, not hidden)

- The deadline is the action `Deadline` and the retry horizon the action
  `RetireFetchRecord`, not clocks: `AckWait` and `fetch_retry_horizon` never
  appear as numbers. Of the model's eight numeric constants, `MaxDeliver` and
  `OutCap` stand for **configured product bounds** (`max_deliver`,
  `outbox_max_bytes`, §18.3 — `OutCap` with every outbox row counted as one unit,
  below); `R`, `F`, `A`, `MaxCrash`, `MaxCtrl` and `MaxProbe` are finiteness bounds
  for the check, chosen in *Why these bounds*.
- **Every outbox row counts as one unit against `OutCap`.** The product bound is
  *bytes* (`outbox_max_bytes`) over the **projected signed-envelope size** of each
  un-emitted row, accounted for every row of the deciding transaction at once. The
  model carries the structure — what counts (un-emitted rows only), when it is
  checked (all new rows, before writing), what releases it (emission) — and not the
  byte arithmetic: the **exact boundary** (`size + projected = bound` accepted, one
  byte more refused), the typed `outbox_full` payload `{size, bound, oldest un-emitted
  producer_seq}` and a refused decision's effect on the fetch record (the `fetch_id`
  stays unused) are covered by the `delivery-outbox-*` conformance fixtures, which the
  fixture validator recomputes
  ([`docs/conformance.md`](../conformance.md) §2). The model's refusal is a missing
  step, so "a refused decision leaves delivery, fetch, cursor and outbox state
  unchanged" holds here by construction; the fixtures state it as an observable.
- **`A` is the check's lifetime horizon for allocation ordinals, not the product
  bound.** Running out of ordinals is classified with `outbox_full` (it is the same
  guard, `Room`), so the totality invariants need no third class; the product has no
  such horizon, which is exactly why `OutCap < A` is committed — a behaviour can mint
  more rows than the outbox holds at once only if emission frees room.
- **The receipt's payload is not modeled, so neither is its `recipient`.** The `ack`
  row's payload fields (the acknowledged event, the rung, the typed `recipient
  {principal, host_id?}` of [`event-schemas.md`](../event-schemas.md)) are facts of
  the stored bytes, not of the state machine; the model carries the row's owner,
  rung and attempt. The recipient's presence and `host_id` rules, and a producer's
  ability to tell receipts apart, are checked by the `broadcast-receipts` fixtures
  and the schema fixtures (`docs/conformance.md` §1b, §6), not by TLC.
- **A fetch is refused for room only when no batch fits.**
  The model lets a fetch choose any non-empty subset of the eligible rows, so a
  batch that would not fit is merely one the fetch does not choose. The per-batch
  statement — the mixed batch
  is refused, the same rows without the ordinary row are answered — is a
  conformance fixture (`delivery-ack-event-at-full-outbox`).
- **The retention class is one bit, fixed at `Init`.** `cls` distinguishes only
  *may the sweep expire this row*; the four protocol classes collapse onto it
  (`default` / `ephemeral` → `expiring`, `ack-critical` / an unresolved
  `directive` → `ack_critical`). Odd rows are
  `expiring` and even rows `ack_critical`, so a single behaviour
  carries both classes.
- **A `control` row stands for any non-ack event of the broker principal.** Its
  enrollment content is out of scope; what it contributes is the interleaving —
  a position taken from the shared cursor and a row the one emitter must present
  in turn. `MaxCtrl` bounds how many appear.
- **The held-only answer and the selection are two actions.** The wire rule selects the
  held rows first and then eligible rows, and can return both in one answer
  ([`HTTP-BINDING.md` §8.2](../protocol/HTTP-BINDING.md)). In the model, an endpoint that
  holds rows can take either action. `FetchHeldOnly` makes no attempt, no
  token and no outbox row, **but it still writes its fetch record**, and so does a
  fetch that answers nothing. §7.3 states the rule:
  *every* response-producing fetch consumes its `fetch_id`.
- **`hAns` is a history variable, not part of the responder.** Every fetch that
  consumes a new `fetch_id` records its answer in it, whether or not the
  responder wrote anything durable; the invariants then say the **durable** record
  covers every one of them. `hAns` keeps the original batch after the record is retired.
- **The model carries §7.3's rule 1 and abstracts its rules 2 and 3.** The horizon clears
  the batch and keeps the row, and a used identifier stays used for ever. The model has no
  clock, no timestamp and no deletion. So it does not check how long a tombstone is
  retained (rule 2), or the **on-sight refusal** of an identifier by its ULID timestamp
  (rule 3), which comes before the lookup
  ([`HTTP-BINDING.md` §8.2](../protocol/HTTP-BINDING.md)). The
  **ULID grammar** and the `max_clock_skew` bound are out of scope for the same
  reason.
- Reporting a **non-ladder terminal** is out of scope. The sweep and a `term` ack
  record a durable row and owe no event, so every receipt claim here is about the
  `delivered` / `processed` rows only. The claims about the shared outbox also cover the
  `control` rows.
- **The digest abstraction.** `aDig` stands for `SHA-256(JCS(core))` of the
  stored canonical envelope. It is modeled as the collision-free triple
  `<<event_id, producer_seq, producer_time>>` — the identifying core fields
  that a rebuild at send time would change — so **digest equality is core
  equality**. The rest of the core (the payload's row, state and attempt) is
  fixed by the outbox row and is already checked write-once by
  `EventOrdinalNeverReused`, so folding it in would only make the triple longer.
- **`producer_time` is abstracted to the restart stamp.** The only re-stamp the
  claim turns on is one taken *after a restart*, and a restart is exactly what
  raises `crashes`, so `aTime` is the value of `crashes` at commit. Two ack rows
  committed on either side of a crash therefore carry different stamps (see the
  reachability table).
- **The broker principal's `stream_epoch` never moves**, so `bCur` is a single
  dense `producer_seq` counter over acks and control events alike. What the
  control events add is the interleaving; a wider gap between a stored position
  and a rebuilt one is a side effect, not the reason they are modeled.
- **The signing-key marker is constant.** The broker outbox is one principal's outbox, so
  `aKey` never varies. The tombstone comparison carries it, but only the digest half can
  differ. The model does not carry an attestation rotation
  ([PROTOCOL.md §17.2.3](../protocol/PROTOCOL.md)).
- The rest of the broker's admission machinery is
  [`OutboxReplay.tla`](../../specs/OutboxReplay.tla)'s; here it appears as the exact-result
  tombstone of §10.3 (`tRes` / `tKey` / `tDig`) plus the at-most-once `aAdmits`
  counter per `event_id`.
- The ladder rungs themselves are [`Acknowledgement.tla`](../../specs/Acknowledgement.tla)'s.
- The responder's own restart needs no recovery ("nothing to re-apply — there are
  no consumer acks; the table is the state"), so the only modeled crash is the
  emitter's. In-flight `delivered` rows past their deadline simply redeliver.
- `ackTok` and `ackEp` are **history variables** recording what a successful
  *terminal* ack presented, so the freshness and endpoint-binding claims appear
  as concrete values in a counterexample instead of being merely asserted by the
  guard they come from. A NAK's token check has the same guard but is not
  recorded.
- A repeated `fetch_id` is routed to the replay (or, past the horizon, to the
  `fetch_expired` refusal; or, from another endpoint, to the wrong-endpoint
  refusal) by the `~Used(f)` guard on `Fetch`, which reads the **record** and not
  the delivery rows. A guard on the
  currently-`delivered` rows comes back to `TRUE` as soon as the attempt clears.

## Transitions

| Action | Effect |
|--------|--------|
| `Fetch` | select a non-empty batch of eligible rows **under an unused `fetch_id`** whose receipts fit (`Room`); mint a fresh per-attempt token per row, record `attempt + 1`, the fetching endpoint and the client-minted `fetch_id`, **write the fetch record naming the batch**, and mint one ack row with its position, time, key marker and digest per selected row **whose event is not itself an `ack`** — **all in one transaction**. |
| `FetchReplay` | same endpoint, same `fetch_id`: answer **from the fetch record** with the recorded row set. Writes nothing. |
| `FetchExpiredRefusal` | the record has passed `fetch_retry_horizon` and names this endpoint: the stable typed `fetch_expired`. Writes nothing, and never becomes a fresh selection. |
| `FetchWrongEndpointRefusal` | a used `fetch_id` presented by an endpoint the record does not name: found by identifier, refused by the recorded endpoint. Writes nothing, and never falls through to a selection. |
| `RetireFetchRecord` | the retry horizon passes for one record: it **clears the batch and keeps the row**, a compact tombstone of the `fetch_id` and its endpoint. The record stops answering; the `fetch_id` stays **used**. |
| `FetchHeldOnly` | different (unused) `fetch_id`, same endpoint holding active rows: return those rows again, select nothing new — and **write the fetch record naming them**, because it is an answer. |
| `FetchEmptyAnswer` | nothing eligible and nothing held: the answer is empty, and it is **recorded** (`frEp[f] = e`, `frSet[f] = {}`), so the identifier can never name a different batch later. |
| `AckTerminal` | an honored `processed` / `term` ack: the row becomes terminal and its token dies. `processed` is a ladder rung, so its `broker_outbox` row is minted with its position, time, key marker and digest in the **same transaction** — unless the row's event is itself an `ack`, which mints nothing and needs no room; `term` records `terminated` and inserts **nothing** — it needs no outbox room (§7.4). |
| `AckNak` | an honored `nak`: the row returns to `entitled`, the attempt is preserved, the token dies. A late ack for that attempt is `stale_delivery` while the row is not terminal. No ack event. |
| `AckStale` | `stale_delivery`: any non-terminal row lacking a matching active token or endpoint — wrong token, wrong endpoint, or an `entitled` row whose attempt a NAK or a deadline already cleared. Refused; the row is untouched. |
| `AckReplayed` | `ack_replayed`: an ack against a terminal row. Writes nothing. |
| `Deadline` | an abstract step with no clock, possible for a `delivered` row with attempts left: the row returns to `entitled` for redelivery. No ack event — only `delivered` and `processed` federate (§7.4). |
| `SweepExhausted` | the attempt ceiling is reached: the row becomes `exhausted` (terminal). The model has no deadline guard here. Not a ladder rung — **no ack row**, so the sweep needs no outbox room and owes no event. |
| `SweepExpired` | the row becomes `expired` (terminal). In the reference, the body aged out of the log (§13.1); the model has no log and no age. Not a ladder rung either — **no ack row**. Available **only** to a row whose retention class permits expiry. |
| `ControlEvent` | a non-ack event of the same broker principal — `identity.revision`, `enrollment.pending`, `enrollment.decision` — decided in its own transaction, taking the next ordinal, and its `producer_seq` **from the same cursor** as the acks, and spending the **same outbox bound** (`Room(1)`). |
| `SubmitEvent` | the single emitter takes the **oldest un-emitted** row, of any kind, and submits its **stored** position, digest and key marker. |
| `AdmitFresh` | no tombstone for this `event_id`: the broker durably admits the event and records the tombstone with the presented **key marker and digest**. |
| `AdmitReplay` | a tombstone whose key marker **and** digest match the submission: admission answers and writes nothing durable. In the reference, the reply has the stored result fields and `replayed: true` (§9.2 step 3). |
| `AdmitReuse` | a tombstone whose key marker **or** digest differs: `event_id_reuse`, a Phase A refusal that records nothing and leaves the outbox row pending. **Unreachable** here (`NoEventIdReuse`) — it exists so the refusal is modeled rather than assumed away. |
| `MarkEmitted` | the emitter sets the `emitted` flag — on the answer to the first admission, or on the answer to its exact replay after a crash. The model does not carry the returned `origin_seq`. |
| `EmitterCrash` | the emitter (or the broker reply) dies with a submission in flight; the in-memory submission and the unwritten `emitted` mark are lost, nothing durable is. A re-drive takes the same oldest un-emitted row with the same stored values. |
| `Done` | explicit terminal stutter so a finished run is not a deadlock. |

## Invariants proved

| Invariant | Meaning |
|-----------|---------|
| `OnePendingTokenPerRow` | **At most one pending delivery token per row.** A token is active exactly while the row is `delivered`, and it is the current attempt's — never a second live token, never one surviving a redelivery, a NAK or a terminal state (Binding 3). |
| `DeliveredHasAnEndpoint` | A pending delivery is bound to one endpoint and one client-minted `fetch_id`: the row *is* the proof of a pending delivery to that endpoint. |
| `AckUsedFreshToken` | **Per-attempt token freshness.** A terminal ack presented the row's own attempt token, never a superseded attempt's. |
| `AckedByFetchingEndpoint` | **Endpoint binding.** The endpoint that made a row `processed` or `terminated` is the endpoint that fetched the attempt (Binding 2, Binding 3). A `nak` has the same guard (`Honored`) but is outside this invariant. |
| `AttemptWithinMaxDeliver` | No row is ever delivered beyond the attempt ceiling. At the committed `F = 2` this holds for a second reason as well — single-use `fetch_id`s cap a behaviour at two fetches; see *Why these bounds*. |
| `ReplayAnswersFromTheRecord` | **The replay is the record, not the current rows.** The endpoint and the row set of the last replay are those that the fetch transaction recorded (§7.3). Stated against the durable record **while it still holds its batch**, and against the `hAns` observer after the horizon has compacted it. |
| `AnsweredFetchIdsAreUsed` | **Every response-producing fetch consumes its `fetch_id`** (§7.3) — a selection, a **held-only** answer and an **empty** answer alike. Checked against the history variable `hAns`, which records every answer whether or not the responder wrote anything, so the claim is that the *durable* record covers them all. |
| `RecordNamesTheAnswer` | …and the record names exactly what was answered, **for as long as it answers**. |
| `RetiredRecordIsATombstone` | **The horizon compacts the batch and keeps the row** (§7.3 rule 1). A retired record is still `Used` and names no batch. |
| `TombstoneRefusesAndNeverSelects` | **A tombstoned identifier is refused, and is never a fresh selection.** No endpoint can obtain an answer under it; the endpoint the tombstone names gets the stable typed `fetch_expired`, any other gets the wrong-endpoint refusal. |
| `FetchHandlerIsTotal` | **Exactly one class per presented `(endpoint, fetch_id)`**, in every reachable state: an answer that consumes the identifier (selection / held-only / empty), the exact replay, `fetch_expired`, the wrong-endpoint refusal, or §12.1's `outbox_full` (an unused identifier, no held row, some eligible row, and *no* batch that fits the outbox bound). A used `fetch_id` that *also* admitted a fresh selection would be in two classes at once. |
| `AckHandlerIsTotal` | **Exactly one class per ack** `(endpoint, row, token, outcome)`: advanced, `ack_replayed` against a terminal row, refused `stale_delivery`, or `outbox_full` (a `processed` ack of a row that must author a receipt, with no room). |
| `ExpiredRowsWereExpiryEligible` | Only a row whose class permits expiry is ever closed by the expiry sweep — which is why termination is conditional. The class stands for the rule that retention may not expire an event that still owes an authorizing ack ([PROTOCOL.md §13.1](../protocol/PROTOCOL.md)). |
| `AckOutboxIsTransactional` | **The ack outbox is transactional.** Every recorded **emitting** state — `delivered` or `processed`, the two receipt rungs this responder authors (§7.4) — of a row **that authors a receipt** (its event is not an `ack`) has its `broker_outbox` row, for that row, that state and that attempt, because the insert is in the same transaction. A non-ladder terminal cannot acquire an ack row at all (`TypeOK`). |
| `AckEventsAreNeverReceipted` | **The receipt cut** (§7.4). No ack row of the broker outbox names a delivery row whose event has type `ack`: a receipt is never itself receipted, in a mixed batch or alone, on the fetch or on the `processed` ack — so the chain *receipt → receipt of the receipt → …* has no first link. |
| `OutboxBoundHolds` | **The bound counts un-emitted rows and is never exceeded** (§7.4, §12.1). Every deciding transaction — a fetch, a `processed` ack, an enrollment commit — checks `Room` for all its new rows before writing, so the un-emitted rows never exceed `OutCap`; a row marked `emitted` stops counting, which is how the bound comes back down. |
| `AllocationIsAPrefix` | Allocation ordinals — the broker's `event_id`s — are a dense prefix, **across both kinds**: one outbox, one allocation sequence. |
| `AckRowsHaveADeliveryRow` | An ack row names its delivery row; a `control` row names none. This is what keeps `aOwner` from doubling as the allocation marker, because the outbox carries the broker's non-ack events too. |
| `MintedIdentityIsComplete` | **Sign at commit** (§7.4, §8.2). A `broker_outbox` row exists exactly when its position, key marker and digest are set, whichever transaction decided it. |
| `DigestCoversTheIdentity` | The stored digest is the digest tuple **of the stored identity**: the ordinal, the position and the time of the row. |
| `CursorIsAheadOfStoredPositions` | **Why a rebuild could not be a replay.** The broker principal's cursor is always strictly ahead of every position it has already stamped, so an envelope rebuilt from the cursor carries a `producer_seq` the row does not have. |
| `PositionsAreDense` | **One cursor, one dense sequence** (§7.4 step 1, §9.3). Every deciding transaction — a delivery transaction recording an ack, an enrollment commit recording a control event — takes its position from the same cursor, so the stored positions are `FirstPos, FirstPos + 1, …` in allocation order, with no hole and no collision between the two paths. |
| `EmitterIsIdleOrSubmitting` | An idle emitter carries no stale bytes and no stale answer. |
| `EmitterSubmitsStoredBytes` | **The emitter submits the stored values** (§7.4 step 2): the row's own position, its own digest, and its own key marker — never a value re-derived at send time. |
| `ReDrivePresentsStoredIdentity` | **The re-drive is an exact replay.** Whenever a submission meets a tombstone its `event_id` already has — the crash-between-admission-and-`emitted` window — it presents the **same** key marker and the **same** digest as the tombstone. |
| `NoEventIdReuse` | No submission is ever refused as `event_id_reuse`, the Phase A refusal that records nothing and leaves the row pending. |
| `TombstoneRecordsAcceptedIdentity` | The tombstone records the key marker and the digest that the `broker_outbox` row holds, so a later re-drive is compared against that row's own values. |
| `EventAdmittedAtMostOnce` | **At-most-once admission.** Each minted `event_id` is durably admitted at most once, whichever side of the emission a crash lands on (§10.3) — acks and control events alike. |
| `EmittedImpliesAdmitted` | A row is marked emitted only after its event was durably admitted. |
| `EmissionInOrder` | No row is admitted or emitted before the row that precedes it in insertion order is emitted. The guard of `SubmitEvent` gives the order of submission. |
| `EmissionInProducerSeqOrder` | **The same claim on the wire fact** (§7.4 step 2): nothing at a higher `producer_seq` is admitted while a lower one is still un-emitted. With one cursor and one emitter this coincides with insertion order; independent per-kind emitters would separate the two. |
| `AdmittedPositionsAreAContiguousPrefix` | The stored positions of the admitted rows are a contiguous prefix of the principal's positions. The gap fence itself is [`REFERENCE.md` §9.2](../reference/REFERENCE.md) step 4; `AdmitFresh` has no gap check. |
| `TerminalNeverChanges` (action property) | **A terminal row never changes.** Once `processed`, `terminated`, `exhausted` or `expired`, the row keeps its state, attempt, token, endpoint and the two history values of its ack. A replay of an old `fetch_id` can still name the row. |
| `IdempotentPathsWriteNothing` (action property) | **The refusing and replaying paths write nothing.** The five (the `fetch_id` replay, the `fetch_expired` refusal, the wrong-endpoint refusal, the `stale_delivery` refusal, the terminal `ack_replayed`) write nothing durable, the fetch records included. `FetchHeldOnly` and `FetchEmptyAnswer` are deliberately outside it: they consume their identifier, so they write. |
| `AttemptMonotone` (action property) | In each step the attempt counter stays or rises by one. Of the actions, only `Fetch` changes it. |
| `TokenFreshOnFetch` (action property) | A fetch mints a **fresh** token for every row it selects: the new token is the new attempt ordinal, strictly above the superseded attempt's. |
| `NoOverlappingAttempts` (action property) | **No overlapping attempts.** No step mints a new token for a row that is `delivered` — which is why concurrent fetches from *different* endpoints of the same principal never overlap. |
| `FreshSelectionNeedsAnUnusedFetchId` (action property) | **A used `fetch_id` is never a fresh selection** (§7.3). Every row a step newly puts into `delivered` was selected under a `fetch_id` with **no record** in the pre-state, so no retry — however late, and whatever became of the original batch — can attach a row that batch did not contain. |
| `FetchRecordIsWriteOnce` (action property) | **The identity is written once and never moves — not even at the horizon.** `frEp` never changes once set, `frExp` is one-way, and the batch is written once and thereafter only **cleared**, by the horizon and by nothing else. |
| `EventOrdinalNeverReused` (action property) | The allocation counter never decreases, and a minted `broker_outbox` row keeps its delivery row, kind and attempt. |
| `EventIdentityIsDurable` (action property) | **The identity triple is durable.** Once stamped, an ack row's position, time, key and digest never move again — not on a re-drive and not across a crash; and the broker principal's cursor never rewinds, so a later ack row cannot be handed a position an earlier one already holds. |
| `EmittedMarkIsDurable` (action property) | **A crash loses the mark only before it is written.** Once a row is marked emitted it stays marked; `EmitterCrash` can only cost the mark that was still in flight. |
| `TombstoneWriteOnce` (action property) | The acceptance-index tombstone is write-once (§10.3): once an `event_id` has a result, its key, digest and result never change. |
| `AdmissionReplayWritesNothing` (action property) | **The exact replay writes nothing.** Answering a re-drive from the tombstone records no new admission, mints no ordinal, moves no cursor and touches no `broker_outbox` row. |
| `AdmissionOnlyForAllocated` (action property) | Only a minted `broker_outbox` row is ever admitted. |
| `EveryAttemptEnds` / `CeilingRowsTerminate` / `ExpiryEligibleRowsTerminate` (termination) | **Conditional closure** (§7.3), checked under `FairSpec`'s declared per-row weak fairness of the deadline and the two sweeps: every attempt ends; a row that reaches the attempt ceiling terminates; a row whose class permits expiry terminates. No fairness asserts that a fetch ever arrives, so an `entitled`, `ack_critical` row below the ceiling is deliberately outside the claim. |

## Readings the model fixes

- **A crash on either side of the emission never yields two `ack` events.** The
  minted `event_id` plus admission's exact-result tombstone make the
  re-drive either a fresh admission (crash before) or an exact replay (crash
  after). `AckOutboxIsTransactional` says that no recorded state lacks its outbox
  row, and `EventAdmittedAtMostOnce` says that the row is never admitted twice.
  These are safety claims. A pending row stays owed after a crash; its eventual
  admission needs a running emitter, and the model does not check it.
- **The claim is about identity, not about a counter.** "At most one admission
  per `event_id`" would be true of a model that re-derived the envelope at
  send time — and that model would be wrong, because admission compares the
  producer key **and** the submission identity before it will call anything a replay
  (§9.2 step 3). What carries the claim is the composition: the recording
  transaction stores the position, the time and the digest; the emitter
  submits the stored values; the tombstone therefore matches; the re-drive is a replay.
  The model checks each link — `MintedIdentityIsComplete`,
  `EmitterSubmitsStoredBytes`, `ReDrivePresentsStoredIdentity`,
  `NoEventIdReuse`.
- **A re-positioned or re-timed re-drive is not a duplicate — it is a pending
  row.** This is a mutation scenario; the model does not reach it.
  Admission would answer `event_id_reuse`, a Phase A refusal that records
  nothing and advances nothing. While the mismatch persists, the ack row cannot be marked
  emitted and the `delivered` / `processed` fact does not federate. The danger of
  rebuilding is a **lost** ack, not a duplicated one.
- **Compaction must not resurrect an identifier.** The batch goes, the
  identity stays. A
  retirement that **deletes** the row makes `Used(f)` false again and lets a used
  identifier select fresh rows. One that keeps the row but **compacts the
  endpoint away** — leaving only the expiry flag — does the same, because the
  endpoint column *is* used-ness.
- **An answer that returns nothing is still an answer.** If a fetch that returned no rows
  wrote no record, its identifier would be free to name a *different* batch
  later. The model records an empty answer (`frEp[f] = e`, `frSet[f] = {}`) and a held-only
  answer, and checks every answer against the `hAns` observer.
- **A used `fetch_id` from the wrong endpoint must be a refusal, not a miss.**
  If `CanFetch` treats an identifier as unused when *another* endpoint used it, a miss falls
  through to a fresh selection. The global wrong-endpoint class also holds for that
  input, so `FetchHandlerIsTotal` fails.
- **"Refused" has to cover the `entitled` row, or the machine is not closed.** A
  NAK and a deadline both return a row to `entitled` with no active token, so a
  late ack carrying the former token is neither an advance nor a terminal replay.
  If `stale_delivery` only covers `delivered` rows, that ack matches **no**
  transition. `AckHandlerIsTotal` fails on it in the *initial state*, where every row is
  `entitled`.
- **The token is the attempt, so staleness is total order, not a nonce game.**
  Binding an attempt's token to the attempt ordinal makes `stale_delivery`
  decidable from the row alone and makes the endpoint check independent of it.
- **A NAK must kill the token.** A token that stays on an `entitled` row breaks
  `OnePendingTokenPerRow`. `Honored` also requires `delivered`, so a duplicate ack could
  still not advance that row.
- **The sweep must also close a NAK'd row at the attempt ceiling.** Binding 3's
  transition table writes exhaustion as `entitled | delivered`
  ([`REFERENCE.md` §7.3](../reference/REFERENCE.md)). An `ack_critical` row NAK'd at
  `attempt = MaxDeliver` is `entitled`, no longer fetchable and not expiry-eligible, so
  without the `entitled` case it would stay `entitled` forever.
  `SweepExhausted` therefore covers both, and `CeilingRowsTerminate` needs that, under
  the declared fairness.
- **Only the ladder rungs are owed a receipt, and the model cannot say otherwise.**
  `delivered` and `processed` each carry a transactional `broker_outbox` row
  when the event is not an `ack` (`AckOutboxIsTransactional`); `terminated`, `exhausted` and
  `expired` carry none. `aKind` ranges over the two rungs plus the broker's non-ack
  `control` kind, so an ack row for one of them is unrepresentable.
- **Two credentials of one principal compete without overlapping.** Both
  endpoints draw from the same principal-wide rows, but a `delivered` row is
  excluded from selection, so whichever endpoint fetches a row
  takes the attempt and only it may ack (`NoOverlappingAttempts` and the guard
  `Honored`).

## Non-vacuity (mutation table)

Each row describes an edit of a scratch copy of the module and a property that the edited
model violates. The rows have no committed probe. The configuration is
`DeliveryResponder.deep.cfg` with the committed constants, unless the row says otherwise.
"With it stripped" means that the earlier property is removed from the `.cfg`, because TLC
reports the first violation.

| Guard removed (mutation) | Property violated |
|--------------------------|-------------------|
| `Honored`: drop the token check `t = tok[r]` (accept any token) | `AckUsedFreshToken` — an ack that presents a superseded token, or a token that was never minted for the row, is honored |
| `Honored`: drop the endpoint binding `endp[r] = e` | `AckedByFetchingEndpoint` |
| `Eligible`: let a fetch select a row that is already `delivered` | `NoOverlappingAttempts` |
| `Eligible`: drop the `att < MaxDeliver` ceiling, **with `F = 3`**, see *Why these bounds* | `TypeOK` (`att ∈ 0..MaxDeliver`) — equivalently `AttemptWithinMaxDeliver` |
| `AckNak`: do not kill the token when the row returns to `entitled` | `OnePendingTokenPerRow` |
| `AckTerminal`: record `processed` **without** inserting the ack row | `AckOutboxIsTransactional` |
| `Fetch`: record `delivered` **without** inserting the batch's ack rows | `AckOutboxIsTransactional` |
| `Fetch`: insert the ack rows but leave the position, time, key marker and digest for the emitter (sign at **send**, not at commit) | `MintedIdentityIsComplete` |
| `Fetch`: mint a receipt for every selected row, an `ack`-event row included (ordinal, position, rows and cursor all counted over `B` instead of `Receipted(B)`) | `AckEventsAreNeverReceipted` |
| `AckTerminal`: mint a `processed` receipt for an `ack`-event row (drop `~evAck[r]` from `AuthorsReceipt`) | `AckEventsAreNeverReceipted` |
| `ControlEvent`: drop the `Room` guard (an enrollment commit ignores the outbox bound) | `OutboxBoundHolds` |
| `Room`: count every minted row, emitted ones included | none — instead, no behaviour mints more than `OutCap` rows, so the row *emission restores capacity* of the reachability table becomes unreachable |
| `SweepExpired`: **insert** an ack row of a new kind `expired` (§7.4) | `TypeOK` (`aKind ∈ {NoKind} ∪ Kinds`) |
| `AdmitFresh`: drop the no-tombstone guard on the minted `event_id` | `EventAdmittedAtMostOnce` |
| `MarkEmitted`: drop the answered/accepted-tombstone guard (mark emitted before admission) | `EmittedImpliesAdmitted` |
| `SubmitEvent`: drop the oldest-un-emitted-first cursor guard | `EmissionInOrder` |
| `AckReplayed`: let the replayed ack reopen the terminal row | `TerminalNeverChanges` |
| `CanFetch`: guard on the rows *currently* `delivered` to the endpoint under the `fetch_id` instead of on the record | `FetchHandlerIsTotal`, because a used `fetch_id` admits a fresh selection and also stays in its replay or refusal class; with it stripped `FreshSelectionNeedsAnUnusedFetchId`. One endpoint is enough: for example `Fetch` → `Deadline` → `Fetch`, or `Fetch` → `AckTerminal` → `Fetch`, under one `fetch_id` |
| `FetchReplay`: answer from the rows currently `delivered` under `(endpoint, fetch_id)` instead of from the record | `ReplayAnswersFromTheRecord` — once the attempt has cleared, the "replay" answers with a different set |
| `RetireFetchRecord`: DELETE the row at the horizon instead of compacting it to a tombstone (`Used(f)` comes back to `FALSE`) | `AnsweredFetchIdsAreUsed`; with it stripped `RecordNamesTheAnswer`, then `FetchRecordIsWriteOnce` and `ReplayAnswersFromTheRecord` |
| `RetireFetchRecord`: compact the endpoint away too — keep the row but leave only the expiry flag | `AnsweredFetchIdsAreUsed`; with it stripped `RetiredRecordIsATombstone`, then `TombstoneRefusesAndNeverSelects` — the retired identifier is answerable again |
| `FetchHeldOnly`: return the held rows and write no record | `AnsweredFetchIdsAreUsed` — the identifier that named the held batch is free again, and can name a different one |
| `FetchEmptyAnswer`: answer nothing and write no record | `AnsweredFetchIdsAreUsed` |
| `CanFetch`: replace `~Used(f)` by `frEp[f] # e`, as a lookup by `(endpoint, fetch_id)` would, and keep the other guards | `FetchHandlerIsTotal` — for the *other* endpoint the fresh selection and the global wrong-endpoint class hold at once; with it stripped `FreshSelectionNeedsAnUnusedFetchId` |
| `StaleAck`: restrict `stale_delivery` to `st[r] = "delivered"` | `AckHandlerIsTotal`, **violated by the initial state**: every row is `entitled`, so an ack against one is in no class |
| `SweepExpiredFor`: drop `ExpiryEligible(r)` (let the sweep expire any row) | `ExpiredRowsWereExpiryEligible` |
| `ControlEvent`: take the position from its own cursor (an independent producer cursor for the enrollment control plane) | `CursorIsAheadOfStoredPositions`; with it stripped `PositionsAreDense`, then `EmissionInProducerSeqOrder` |
| `SubmitEvent`: keep the oldest-first guard only *within* a kind (an independent emitter per kind) | `EmissionInOrder`; with it stripped `EmissionInProducerSeqOrder`, then `AdmittedPositionsAreAContiguousPrefix` — position *n + 1* is admitted while *n* is still un-emitted |
| `SubmitEvent`: re-position — submit the current cursor value, and a digest over it, instead of the stored ones | `EmitterSubmitsStoredBytes`; with it stripped `TombstoneRecordsAcceptedIdentity`, then `ReDrivePresentsStoredIdentity` and `NoEventIdReuse`, when the cursor moves between the admission and the re-drive |
| `SubmitEvent`: re-time — submit a digest over the current `producer_time` instead of the stored one | `EmitterSubmitsStoredBytes` after a crash; with it stripped `ReDrivePresentsStoredIdentity`, `TombstoneRecordsAcceptedIdentity` and `NoEventIdReuse` |
| `SweepExpired` removed from `Next`, with `CanExpire` removed from `Enabled_Any` **and its weak-fairness conjunct dropped too**, on `DeliveryResponderLiveness.cfg` | `ExpiryEligibleRowsTerminate`: an `expiring` row can stay `entitled` for ever. If the conjunct `WF_vars(SweepExpiredFor(r))` stays, it excludes the behaviours that show this failure |

## Reachability (the guards are exercised, not vacuous)

Each scenario below is a state or a step that the model can reach. The rows have no
committed probe. To reach one, add its negation as a trap
invariant (a state) or action property (a step) and run `DeliveryResponder.deep.cfg` with one worker. For a row marked
*(isolated)*, also disable the alternative that would satisfy the same trap:
the five write-free paths are the only steps that raise `probes`, so remove the other four
from `Next` and from `Enabled_Any`; for the two crash rows, restrict
`EmitterCrash` to one side of the admission, because a state predicate cannot say *when*
a crash happened.

| Scenario |
|----------|
| both credentials of one principal hold different rows at once (no overlap) |
| one fetch commits a two-row batch under one `fetch_id`, and the record names both |
| a second attempt: the first attempt's token is now superseded |
| redelivery pending: `entitled` with the attempt preserved (after a NAK or a deadline) |
| `processed` / `terminated` (terminal) |
| `MaxDeliver` exhaustion recorded by the sweep, from `delivered` and from `entitled` |
| `expired` recorded by the sweep, for a row whose class permits it |
| the `fetch_id` **exact replay** of a lost fetch reply (isolated) |
| the same replay after the batch has moved on — the recorded rows are no longer `delivered`, and the answer is still the recorded set (isolated) |
| the tombstone itself: a `fetch_id` whose record named a non-empty batch is compacted to `frSet = {}` and is **still used**, with its endpoint intact |
| a retry past `fetch_retry_horizon` from the recorded endpoint, refused `fetch_expired` (isolated) |
| a held-only answer is recorded: a used `fetch_id` whose record names rows that no fetch selected under it |
| an empty answer is recorded: a used `fetch_id` whose record names no rows at all (`frSet[f] = {}`, not yet retired) |
| a used `fetch_id` presented by the *other* endpoint is refused — found by identifier, refused by the recorded endpoint (isolated) |
| `stale_delivery` refusal (isolated) — reachable from `Init`, because an ack against an `entitled` row is one |
| `stale_delivery` in a state with an `entitled` row whose attempt a NAK or a deadline already cleared (isolated; the model does not record which row the ack named) |
| `ack_replayed` against a terminal row (isolated) |
| a `delivered` ack event admitted and marked emitted |
| a `processed` ack event admitted and marked emitted (its `delivered` row emits first — `EmissionInOrder`) |
| a control event between two acks: three consecutive positions from the one cursor, with the third admitted in that order |
| crash **after** admission, before mark-emitted → the re-drive is answered from the tombstone as an **exact replay** *(isolated)* |
| crash **before** admission → re-driven as a fresh admission (isolated) |
| the broker outbox fills to its `OutCap` un-emitted rows (a delivery row's `delivered` receipt plus a control event) |
| the check's allocation horizon is reached: all `A` ordinals minted |
| emission restores capacity: a behaviour mints more than `OutCap` rows, which needs at least one emission (`nextEv ≤ OutCap + 1` is violated) |
| a mixed batch: an ordinary row and an `ack`-event row selected under one `fetch_id` (the record names both, one receipt is minted) |
| an `ack`-event row processed with no receipt: no ordinal allocated |
| an `ack`-event row selected while the outbox is at its bound (isolated: the other row is not in the batch) |
| some `(endpoint, fetch_id)` is classified `ClsOutboxFull` |
| both rows are eligible, the mixed batch does not fit the outbox, and the `ack`-event row alone does |
| `NoOutboxRoomForAck` holds for a `processed` ack that `Honored` accepts |
| the whole `fetch_id` space is consumed — every identifier is used, so no fresh selection is possible |
| a submission presents a stored `producer_seq` that is behind the broker principal's cursor — so a rebuild from the cursor would carry a different position |
| two outbox rows carry different `producer_time` stamps — one committed before a restart, one after |
| a never-fetched `ack_critical` row is still `entitled` in a state where no fresh selection is possible — the deliberate non-termination §7.3 states |

## Why these bounds

`R = 2` delivery rows, `MaxDeliver = 2`, `F = 2` fetch_ids, `A = 3` allocation
ordinals, `OutCap = 2` un-emitted rows, `MaxCrash = 1`, `MaxCtrl = 1` and
`MaxProbe = 1` let one run contain
a two-row batch under one `fetch_id` and the record it writes; the held-only and
empty answers that consume an identifier without moving a row; the horizon
compacting a record to a tombstone that is still used; two endpoints
competing for the same principal-wide rows without overlapping, and one
presenting the other's `fetch_id`; a second attempt (so a genuinely superseded
token exists); every terminal state, emitting and non-emitting, with expiry gated
on the retention class; all five write-free paths, including the replay after the
batch has moved on and the `fetch_expired` refusal past the horizon; the
transactional ack insert on both emitting transitions (the fetch and the
`processed` ack); a control event interleaved between two acks on the one cursor;
and both emitter crash points, with a re-drive after each one answered by
admission; an `ack`-event row selected, delivered and acknowledged beside an
ordinary one (a mixed batch, and a batch of the `ack`-event row alone); and the
outbox at its bound, where a fetch, a `processed` ack or an enrollment commit that needs
room is disabled, and coming back below it when the emitter marks a row emitted. The
state graph is fully enumerated: **2,389,732 distinct states** (15,587,464 generated),
depth 22.

**The receipt cut and the outbox bound change the behaviours, not only the size.** The
receipt cut makes the even row mint nothing: an `ack`-event row can be fetched at any
outbox level. `OutCap = 2 < A = 3` is a bound that emission relieves, so rows are minted
in orders that a lifetime cap on allocation would forbid.

The run is a finite check: it says nothing about larger constants. What each bound allows:

- `R = 2`: two endpoints can hold *different* rows at once. By parity, one behaviour also
  carries an `expiring` ordinary row **and** an `ack_critical` `ack`-event row, so a
  mixed batch and an `ack`-event-only batch both exist.
- `MaxDeliver = 2`: a redelivery and an exhaustion both exist.
- `OutCap = 2`: one fetch's receipt and a control event fill the outbox, so a third
  row needs an emission first.
- `A = 3`: one ordinary row's full life fits (two `delivered` acks plus one `processed`),
  and an ack, a control event and a later ack can take three consecutive positions.
  `OutCap < A` makes the capacity that emission releases observable.
- `MaxCtrl = 1` and `MaxCrash = 1`: one control event and one crash per behaviour. The run
  does not cover a second crash or a second control event.
- `F = 2`: one `fetch_id` is used, retried, compacted to a tombstone and
  refused while the other stays available. But `fetch_id`s are **single-use**, so
  `F` also bounds how many fetches a behaviour can make: at `F = 2` a row cannot be
  fetched a third time, and the `att < MaxDeliver` clause in `Eligible`
  has nothing left to refuse. A violation of the ceiling needs `F = MaxDeliver + 1 = 3`.
  `MaxDeliver` exhaustion is still reachable at the committed bounds; a *fetch*
  that is refused at the ceiling is not covered.

## Reproduce

```bash
make check-spec SPEC=DeliveryResponder            # safety
make check-spec SPEC=DeliveryResponderLiveness    # termination
# or, directly, from specs/, after `make install-tla`:
java -XX:+UseParallelGC -cp ../tools/tla/tla2tools.jar tlc2.TLC \
     -config DeliveryResponder.deep.cfg -workers auto -cleanup DeliveryResponder.tla
```

Expected: `Model checking completed. No error has been found.`

## Two runs: safety, then termination

Liveness checking also builds the behaviour graph, so the termination properties run at smaller constants. The
obligations are therefore two registered configurations, both run by
`make check-specs`:

| Configuration | Specification | Constants | What it checks | States |
|---|---|---|---|---|
| `DeliveryResponder.deep.cfg` | `Spec` | `R=2, MaxDeliver=2, F=2, A=3, OutCap=2, MaxCrash=1, MaxCtrl=1, MaxProbe=1` | every invariant and action property | 2,389,732 distinct states (15,587,464 generated), depth 22 |
| `DeliveryResponderLiveness.cfg` | `FairSpec` | `R=2, MaxDeliver=2, F=2, A=2, OutCap=2, MaxCrash=0, MaxCtrl=0, MaxProbe=0` | `TypeOK`, `EveryAttemptEnds`, `CeilingRowsTerminate`, `ExpiryEligibleRowsTerminate` | 33,626 distinct states (129,210 generated), depth 15 |

`specs/DeliveryResponderLiveness.tla` models nothing: it extends this module so
the termination run has a configuration of its own, and shares this prose
partner (it is exempt from the pairing linters for that reason).

**The termination run checks its three properties only at its own bounds.** The smaller `A`
also changes `Room`, so the run explores other behaviours than the safety run. It has no crash, no
control event and no probe. Each
property's antecedent is reachable in it: a `delivered` row exists, a
row reaches `att = MaxDeliver` (this needs
`F = MaxDeliver`, because each attempt consumes a `fetch_id`), and an expiry-eligible row
exists.

<!-- prose-internal: wording only; no rule, action, invariant or bound changes -->

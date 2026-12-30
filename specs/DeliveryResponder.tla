-------------------------- MODULE DeliveryResponder --------------------------
(*
Trenza's interposed delivery responder: the closed per-(event, recipient)
delivery-state machine, per-attempt delivery tokens, endpoint binding, the
DURABLE FETCH RECORD that makes the `fetch_id` replay exact, deadlines,
`MaxDeliver` exhaustion, class-gated expiry, terminal conflicts, and the
crash-safe BROKER OUTBOX emission boundary that acks share with the broker's
non-ack control-plane events.
(REFERENCE.md §7.3, §7.4, §9.3 Binding 3; PROTOCOL.md §6.2 per-recipient delivery
state, §7 the acknowledgement ladder, §9 admission, §10.3 the acceptance index,
§13.1 retention classes.)
Paired with `Acknowledgement.tla`, which models the ladder itself; this module
models the machine that produces the `delivered` / `processed` rungs.

RECEIVERS NEVER TOUCH THE LOG. A receiver fetches and acknowledges through the
delivery responder, over the HTTP binding (the bearer credential proves the
endpoint) or the additional NATS binding (the subject proves it). An endpoint IS
a credential `(P, H, C)` — the host alone does not identify it — so `Endpoints`
= {1, 2} are two CREDENTIALS OF ONE PRINCIPAL competing for the same
principal-wide inbox rows: two hosts, or one host whose credential was
RE-ISSUED. Endpoints are opaque, and the model has no revocation step. The
delivery table, not a consumer, is the state.

For a direct stream target, Binding 2 supplies one row for its principal and
registered host. Two stores sharing that active credential both act as the SAME
element of Endpoints. FetchHeldOnly and Honored therefore apply across those
stores. Entitlement construction is upstream of this model.

THE ROW IS THE PROOF OF A PENDING DELIVERY. `Rows` = 1..R are delivery-state
rows, one per (event, recipient). A row carries the state, the attempt counter,
the ACTIVE delivery token, the endpoint that holds the attempt, and the
client-minted `fetch_id` of that attempt. The token IS the attempt ordinal:
`tok[r] = att[r]` exactly while the row is `delivered`, and 0 otherwise, so a
token from a superseded attempt is literally a smaller number — a `stale_delivery`
counterexample is readable straight off the trace.

TRANSITIONS (every one is a single serialized transaction; every reply follows
its commit):

  entitled --Fetch--> delivered {token = attempt + 1, endpoint, fetch_id}  +ack*
  delivered --Ack processed--> processed      (terminal)                   +ack*
  delivered --Ack term------->  terminated    (terminal)
  delivered --Ack nak-------->  entitled      (attempt PRESERVED; the next fetch
                                               mints the next attempt's token)
  delivered --deadline------->  entitled      (redelivery, attempt < MaxDeliver)
  entitled|delivered --sweep->  exhausted     (terminal, attempt = MaxDeliver)
  entitled|delivered --sweep->  expired       (terminal, ONLY for a row whose
                                               retention class permits expiry, see
                                               below; the model has no log or age)

Two more fetch answers move no row but ARE answers, so they consume their
`fetch_id` and write the fetch record: `FetchHeldOnly` (held rows re-returned,
same tokens) and `FetchEmptyAnswer` (nothing eligible, nothing held).

CLOSED IS NOT UNCONDITIONALLY TERMINATING (REFERENCE.md §7.3). Every path out of a
state is enumerated, but a row is only sure to reach a terminal state under stated
assumptions. `cls` is the row's RETENTION CLASS (PROTOCOL.md §13.1, REFERENCE.md
§13.1) reduced to the one distinction the termination claim needs: `"expiring"`
(`default` / `ephemeral` — the sweep may expire it) or `"ack_critical"`
(`ack-critical`, or an unresolved `directive` — retention MUST NOT expire an event
that still owes a compaction-authorizing ack). `SweepExpired` is therefore
UNAVAILABLE to an `ack_critical` row, and the checked termination properties are
conditional: every ATTEMPT ends (`EveryAttemptEnds`), a row at the ceiling
terminates (`CeilingRowsTerminate`), and an expiry-eligible row terminates
(`ExpiryEligibleRowsTerminate`) — each under the declared per-row weak fairness of
the deadline and the two sweeps (`FairSpec`). An `entitled`, `ack_critical` row
BELOW the ceiling has no enabled step of its own: it terminates only if a further
fetch arrives, which no fairness in this model asserts, and that is the deliberate
indefiniteness §7.3 states (reachability table: the row is still `entitled` when no
fresh selection is possible).

ONLY THE TWO `+ack` TRANSITIONS INSERT AN ACK ROW IN THE BROKER OUTBOX
(REFERENCE.md §7.4) — `+ack*`: and not for a row whose EVENT is itself an `ack` (the
receipt cut, below). The
`ack` payload's `state` is closed to the six rungs of the protocol ladder, and the
`ack` rows are for `delivered` and `processed` only. The machine's NON-LADDER terminals
— `terminated`, `exhausted`, `expired` — are durable delivery-state rows reported
by the operator commands; they are not `ack` events and are not federated in v1.

AN `ack` EVENT IS NEVER ITSELF RECEIPTED (REFERENCE.md §7.4). `evAck[r]` says that
row r's EVENT has type `ack` — a receipt the broker authored earlier, routed
`direct` to the producer of the event it acknowledged. When that producer fetches
it, the row is selected, delivered, acked, NAK'd and exhausted like any other
row (in this model such a row is also `ack_critical`, so its expiry is not
checked), but the responder authors no `delivered` / `processed` receipt
for it: `Receipted(B)` is the rows of a batch that DO, and only those take an
ordinal, a `producer_seq` and an outbox row (`AckEventsAreNeverReceipted`). Without
the cut every receipt would mint another without end. The bit is fixed at `Init`
by parity, like `cls` (odd rows carry an ordinary event, even rows an `ack` event),
so one behaviour carries a mixed batch, an ack-event-only batch and an ordinary
row.

WHAT THE OUTBOX BOUND COUNTS (REFERENCE.md §7.4, §12.1). `OutCap` is the bound of
the single `broker_outbox` and it counts the UN-EMITTED rows only (`Unemitted`): a
row the emitter has marked `emitted` is history and holds no backpressure, so
EMISSION RELEASES CAPACITY, and without it a bound over lifetime rows would only
ever grow. A deciding transaction accounts for ALL its new rows at once
(`Room(Cardinality(Receipted(B)))` for a fetch). If they do not fit, the decision
is not a step and leaves every variable alone; the invariants classify such a fetch
or ack as `outbox_full`. A
fetch, a `processed` ack and an enrollment commit (`ControlEvent`) all spend the
same bound (`OutboxBoundHolds`). `A` is not the product bound: it is the
check's LIFETIME horizon for allocation ordinals, and `OutCap < A` is what lets a
behaviour mint more rows over its life than the outbox ever holds at once.

THE FETCH RECORD IS WHAT MAKES THE REPLAY EXACT (REFERENCE.md §7.3). The delivery
rows alone CANNOT answer a retry: they move on — a deadline passes, an ack lands —
and a `fetch_id` whose rows are no longer `delivered` would look like a fresh
request and pick up whatever is eligible then, which is the opposite of a replay.
So the fetch transaction also writes a DURABLE FETCH RECORD naming the exact row
set it returned — `frSet[f]` — and the endpoint it answers, `frEp[f]`.

THE RECORD IS KEYED BY THE `fetch_id` ALONE, GLOBALLY, AND EVERY
RESPONSE-PRODUCING FETCH CONSUMES ITS IDENTIFIER. `Used(f)` is `frEp[f] #
NoEndpoint` — the ENDPOINT COLUMN, not the emptiness of the row set. An
answer that returns HELD ROWS ONLY (`FetchHeldOnly`) and one that returns NOTHING
(`FetchEmptyAnswer`) are RECORDED ANSWERS too. `frSet[f]` is empty for an unused
identifier, a recorded empty answer and a retired record. `CanFetch` selects only
under an UNUSED `fetch_id`, so a
used one can never name a row its original batch did not contain, whatever became
of those rows since, and whoever presents it. THE ENDPOINT IS VERIFIED AFTER THE
LOOKUP: `FetchReplay` answers a retry FROM THE RECORD (`rpAns' = frSet[f]`; the
returned tokens and deadlines are not modeled) only for the endpoint the record
names, and `FetchWrongEndpointRefusal` is the typed refusal any other endpoint
gets — never a lookup miss that falls through to a fresh selection, which is what
a `(endpoint, fetch_id)` key would produce. `FetchHandlerIsTotal` states the whole
classification: for every `(endpoint, fetch_id)` of the bounded sets, EXACTLY ONE
class applies.

THE HORIZON COMPACTS THE BATCH AND KEEPS THE ROW — A TOMBSTONE, NOT A DELETION
(REFERENCE.md §7.3 rule 1). The record answers only for the retry horizon
(`fetch_retry_horizon`, §18.3), abstracted here to the action `RetireFetchRecord`
exactly as `AckWait` is abstracted to `Deadline`. Retirement CLEARS `frSet[f]` and
KEEPS `frEp[f]`: what remains is the `fetch_id` and its endpoint (the timestamps
of the §7.3 tombstone are not modeled). Because `Used(f)`
reads the ENDPOINT COLUMN, used-ness SURVIVES the compaction, so a retry finds the
tombstone and gets the stable typed `fetch_expired` (`FetchExpiredRefusal`), NEVER
a fresh selection. `RetiredRecordIsATombstone` states the shape — the identity
kept, the batch gone — and `TombstoneRefusesAndNeverSelects` states the behaviour:
under a retired identifier NO endpoint can obtain an answer, the endpoint the
tombstone names gets `fetch_expired` and any other gets the wrong-endpoint
refusal. The mutation table has two negatives, and both make `Used(f)`
false again so that a used identifier selects fresh rows: a retirement that
DELETES the row, and one that keeps the row but COMPACTS THE ENDPOINT AWAY,
leaving only the expiry flag — the endpoint column IS used-ness, which is why
§7.3's tombstone keeps it.

REFUSED AND REPLAYED, NEVER MUTATING. `AckStale` refuses an ack against ANY
NON-TERMINAL row that lacks a matching active token or endpoint
(`stale_delivery`) — a wrong token, a wrong endpoint, and the `entitled` case: a
late ack carrying the former token of an attempt a NAK or a deadline already
cleared, which is neither an advance nor a replay. `AckReplayed` answers any ack
against a TERMINAL row (`ack_replayed`) and changes
nothing; the returned outcome is not modeled. `FetchReplay`, `FetchExpiredRefusal` and
`FetchWrongEndpointRefusal` are
the fetch side. All five write nothing durable — that is the whole claim, and it
is checked as an action property. `AckHandlerIsTotal` closes the ack side the way
`FetchHandlerIsTotal` closes the fetch side: every ack of the bounded sets is
advanced, replayed or refused, and exactly one of those classes applies in every
reachable state. (`rpEp` / `rpFid` / `rpAns` are HISTORY VARIABLES recording what the replay
answered, and `hAns` records what EVERY answered `fetch_id` named, so "the
replayed set is the recorded set" and "the record covers every answer" are checked
invariants rather than readings of the actions.)

ONE BROKER OUTBOX, ONE CURSOR, ONE EMITTER (REFERENCE.md §7.4, §9.3). The ack rows
are NOT the broker's only events: the enrollment control plane (`identity.revision`,
`enrollment.pending`, `enrollment.decision`) is authored by the same principal, on
the same stream, and `ControlEvent` models it — a non-ack deciding transaction that
takes ITS position from THE SAME cursor, at any point, interleaved with the acks.
`aKind[n] = "control"` marks such a row; it has no delivery row (`aOwner = NoRow`).
The model boundary includes it on purpose: with two cursors the positions would
collide or leave holes, and with two emitters admission would see a gap, so the
claims that matter are DENSITY (`PositionsAreDense`), ADMISSION ORDER
(`EmissionInProducerSeqOrder`) and the gap-free admitted prefix
(`AdmittedPositionsAreAContiguousPrefix`) — all three over BOTH kinds.

THE BROKER OUTBOX OBEYS SIGN-AT-COMMIT (REFERENCE.md §7.4, §8.2). The SAME
transaction that decides the event — recording `delivered` / `processed`, or
committing an enrollment — MINTS, POSITIONS, TIMES AND SIGNS the whole event and
stores its canonical bytes. The model has no bytes and no signature; it stores a
position, a time, a key marker and a digest tuple. It allocates the `event_id` (the
allocation ordinal
`nextEv`, monotone and never reused), takes the next `producer_seq` from the
BROKER PRINCIPAL'S SINGLE PRODUCER CURSOR `bCur`, stamps `producer_time` (`aTime`),
and writes the marker of the broker principal's key (`aKey`) and the
`core_digest` (`aDig`) into the row. The ROW'S DURABLE IDENTITY is therefore the
triple (`event_id` = the ordinal n, `aPos[n]`, `aDig[n]`), and nothing outside the
deciding transaction may re-derive any part
of it.

THE EMITTER SUBMITS THE STORED VALUES. A SINGLE emitter drains the outbox in
`producer_seq` order, whatever the kind (`SubmitEvent` takes the oldest un-emitted
row and presents `aPos` / `aDig` / `aKey` AS STORED — it never rebuilds, re-signs,
re-times or re-positions), admission answers it (`AdmitFresh` / `AdmitReplay` /
`AdmitReuse` below), and only then is the row marked emitted (`MarkEmitted`).
`EmitterCrash` loses the in-memory submission and the not-yet-written `emitted`
mark; the ROW, its identity triple and the broker's tombstone all survive.

ADMISSION IS THE ACCEPTANCE-INDEX TOMBSTONE, NOT A COUNTER (PROTOCOL.md §10.3,
REFERENCE.md §9.2 step 3). `tRes` / `tKey` / `tDig` are the tombstone for a broker
`event_id`: write-once, recording the SIGNING-KEY MARKER and the CORE DIGEST that
were accepted. (The protocol's producer key is `(stream_id, stream_epoch,
producer_seq)`; here `tDig` contains the `producer_seq`.) A submission is answered by
comparing the presented pair against
it:

  no tombstone                        -> AdmitFresh  (records the tombstone)
  tombstone, key AND digest equal     -> AdmitReplay (answers from the tombstone,
                                                      writes nothing durable)
  tombstone, key OR digest different  -> AdmitReuse  (`event_id_reuse`: a Phase A
                                                      failure that records nothing
                                                      and leaves the row pending)

The composition that makes the no-duplicate claim true is therefore CHECKED, not
assumed: because the emitter presents the stored bytes, a re-drive after a crash
between admission-success and the `emitted` mark carries the SAME key and the
SAME digest, so it lands on `AdmitReplay` — `NoEventIdReuse` says
`AdmitReuse` is unreachable, and `EventAdmittedAtMostOnce` says that at most one
acceptance exists per broker `event_id`.

WHY A REBUILD COULD NOT BE A REPLAY. `CursorIsAheadOfStoredPositions` is the
reason: the broker principal's cursor is always strictly ahead of every position
it has already stamped, so an envelope rebuilt at send time would carry a
different `producer_seq` — and, taken after a restart, a different
`producer_time` — hence a different digest, hence `event_id_reuse` instead of a
replay.

Abstractions (stated, not hidden): every outbox row counts as ONE UNIT against
`OutCap` — the product bound is bytes (`outbox_max_bytes`, over the projected
signed-envelope size), and the byte arithmetic, the exact-boundary case and the
refusal's `{size, bound, oldest un-emitted producer_seq}` payload are the
conformance fixtures' (`delivery-outbox-*`), not this model's; `A` is the check's
lifetime horizon for ordinals and is classified with `outbox_full`; the receipt's
RECIPIENT member is a payload fact this model does not carry (the `ack` row's
payload is not modeled) and is the fixtures' too; the reporting of a non-ladder
terminal is out
of scope — the sweep and a `term` ack record a durable row and owe NO event, so
this model's ACK emission claims are about the `delivered` / `processed` rows only;
a `control` row stands for ANY non-ack event of the broker principal, with its
enrollment content abstracted away — what it contributes is a position taken from
the shared cursor and a row the one emitter must present in turn; the deadline is
the action `Deadline` and the retry horizon the action `RetireFetchRecord`, not
clocks — `AckWait` and `fetch_retry_horizon` never appear as numbers, so the model
carries §7.3's rule 1 (at the horizon the batch is compacted and the
tombstone, with its used-ness, is kept) and ABSTRACTS its rule 2 (how long the
tombstone is retained) and its rule 3 (the on-sight refusal of an identifier by
its ULID timestamp);
a fetch that only re-returns held rows
(`FetchHeldOnly`) selects nothing new — no attempt, no token, no outbox row — but
STILL WRITES ITS RECORD, and so does one that answers nothing
(`FetchEmptyAnswer`); the retention class is reduced to the one bit the
termination claim needs and is FIXED at `Init` (odd rows `expiring`, even rows
`ack_critical`), so one behaviour carries both classes;
the ULID grammar, the `max_clock_skew` bound and the ULID-timestamp gate §7.3
puts on a presented `fetch_id` are out of scope — the model's `Fids` are
well-formed by construction and never age out of the tombstone table, so the
model says nothing about the deletion of a tombstone; the
CORE DIGEST is
the collision-free triple
<<event_id, producer_seq, producer_time>> — the identifying core fields a
rebuild would change — and `producer_time` is abstracted to the RESTART STAMP
`crashes`, since the only re-stamp that matters is one taken after a restart;
the broker principal's `stream_epoch` never moves, so `bCur` is one dense
`producer_seq` counter over acks and control events alike; `aKey` marks that one
principal's signing key, so it is constant and only the digest half of the
comparison can differ; the rest of the broker's
admission machinery is `OutboxReplay.tla`'s; the ladder rungs themselves are
`Acknowledgement.tla`'s; the responder's own restart needs no recovery ("nothing
to re-apply — the table is the state"), so the only modeled crash is the
emitter's; `ackTok` / `ackEp` are HISTORY VARIABLES recording what a successful
TERMINAL ack presented, so the freshness and endpoint-binding claims are visible
in a counterexample rather than merely asserted by the guard they come from.

Checked invariants: TypeOK, OnePendingTokenPerRow, DeliveredHasAnEndpoint,
AckUsedFreshToken, AckedByFetchingEndpoint, AttemptWithinMaxDeliver,
ReplayAnswersFromTheRecord, AnsweredFetchIdsAreUsed, RecordNamesTheAnswer,
RetiredRecordIsATombstone, FetchHandlerIsTotal, TombstoneRefusesAndNeverSelects,
AckHandlerIsTotal, ExpiredRowsWereExpiryEligible,
AckOutboxIsTransactional, AckEventsAreNeverReceipted, OutboxBoundHolds,
AllocationIsAPrefix, AckRowsHaveADeliveryRow,
MintedIdentityIsComplete, DigestCoversTheIdentity,
CursorIsAheadOfStoredPositions, PositionsAreDense,
EmitterIsIdleOrSubmitting, EmitterSubmitsStoredBytes,
ReDrivePresentsStoredIdentity, NoEventIdReuse,
TombstoneRecordsAcceptedIdentity, EventAdmittedAtMostOnce, EmittedImpliesAdmitted,
EmissionInOrder, EmissionInProducerSeqOrder,
AdmittedPositionsAreAContiguousPrefix.
Checked action properties: TerminalNeverChanges, IdempotentPathsWriteNothing,
AttemptMonotone, TokenFreshOnFetch, NoOverlappingAttempts,
FreshSelectionNeedsAnUnusedFetchId, FetchRecordIsWriteOnce,
EventOrdinalNeverReused, EventIdentityIsDurable, EmittedMarkIsDurable,
TombstoneWriteOnce, AdmissionReplayWritesNothing, AdmissionOnlyForAllocated.
Checked termination properties (under `FairSpec`'s declared per-row weak fairness
of `DeadlineFor`, `SweepExhaustedFor` and `SweepExpiredFor`): EveryAttemptEnds,
CeilingRowsTerminate, ExpiryEligibleRowsTerminate.

REFERENCES:
  - docs/models/delivery-responder.md
*)
EXTENDS Naturals, FiniteSets

CONSTANTS R,           \* delivery-state rows 1..R, one per (event, recipient)
          MaxDeliver,  \* the attempt ceiling (REFERENCE.md §7.3, §18.3)
          F,           \* client-minted fetch_id (ULID) space 1..F
          A,           \* broker_outbox allocation ordinals 1..A: the CHECK'S lifetime horizon
          OutCap,      \* the outbox BOUND (§12.1): un-emitted broker_outbox rows it can hold
          MaxCrash,    \* bound on emitter crashes
          MaxCtrl,     \* bound on NON-ACK broker events (the enrollment control plane)
          MaxProbe     \* bound on refused / replayed / idempotent outcomes

Rows == 1..R
Endpoints == {1, 2}        \* two opaque credentials (P, H, C) of ONE principal
NoEndpoint == 0
Attempts == 0..MaxDeliver
Fids == 1..F
NoFid == 0
\* The history variable's "this `fetch_id` has never been answered" marker. It is
\* deliberately NOT a row set: `{}` is a recorded EMPTY answer (§7.3), so the
\* marker is the one set no answer can be — `{0}`, and 0 is not a row.
NoAns == {0}
NoTok == 0
Ords == 1..A               \* the broker outbox's allocation ordinals (its event_ids)
NoOrd == 0
NoRow == 0

\* THE RETENTION CLASS (PROTOCOL.md §13.1, REFERENCE.md §13.1), reduced to the one
\* distinction the termination claim needs: `expiring` covers `default` and
\* `ephemeral` — a class the sweep MAY expire; `ack_critical` covers `ack-critical`
\* and an unresolved `directive` — retention MUST NOT expire an event that still
\* owes a compaction-authorizing ack, so the sweep may not close such a row.
Classes == {"expiring", "ack_critical"}

\* THE BROKER PRINCIPAL'S SINGLE PRODUCER CURSOR (§7.4, §9.3). Position 1 of that
\* principal's stream is its `stream.start`, so its events — acks AND the
\* enrollment control plane — occupy 2, 3, ... — which is why a stored
\* `producer_seq` and an allocation ordinal are visibly different numbers in a
\* trace.
FirstPos == 2
Positions == 0..(A + 2)
NoPos == 0

\* The marker of the broker principal's signing key. One principal, one key: the
\* tombstone's key half is carried and compared, but only the digest half can
\* differ (see the abstractions above).
BrokerKey == 1
NoKey == 0
Keys == {NoKey, BrokerKey}

\* `producer_time`, abstracted to the RESTART STAMP: the only re-stamp that
\* matters is one taken after a restart, and a restart is exactly what raises
\* `crashes`.
Times == 0..MaxCrash

\* THE DIGEST ABSTRACTION: `SHA-256(JCS(core))` of the stored canonical envelope,
\* modeled as the collision-free triple of the identifying core fields a rebuild
\* at send time would change. Digest equality IS core equality.
Digest(n, p, t) == <<n, p, t>>
Digests == (0..A) \X Positions \X Times
NoDig == <<0, 0, 0>>

TerminalStates == {"processed", "terminated", "exhausted", "expired"}
DStates == {"entitled", "delivered"} \cup TerminalStates
\* The states whose recording emits a broker-signed `ack` event (§7.4, Binding 3).
\* CLOSED to two rungs: the `ack` payload's `state` is closed to the protocol
\* ladder, so `terminated` / `exhausted` / `expired` insert no broker_outbox row.
AckKinds == {"delivered", "processed"}
\* The other kind of row in the SAME outbox: any non-ack event of the broker
\* principal — `identity.revision`, `enrollment.pending`, `enrollment.decision`
\* (§7.4 step 1, §9.2 enrollment binding).
CtrlKind == "control"
Kinds == AckKinds \cup {CtrlKind}
NoKind == "none"

VARIABLES
    st,        \* Rows -> DStates : the delivery-state row
    att,       \* Rows -> Attempts : the attempt counter (only a fetch raises it)
    tok,       \* Rows -> Attempts : the ACTIVE delivery token (NoTok = none)
    endp,      \* Rows -> NoEndpoint | Endpoints : the endpoint holding the attempt
    fid,       \* Rows -> NoFid | Fids : the client-minted fetch_id of the attempt
    ackTok,    \* Rows -> Attempts : history — token a terminal ack presented
    ackEp,     \* Rows -> NoEndpoint | Endpoints : history — its endpoint
    cls,       \* Rows -> Classes : the row's retention class (fixed at Init)
    evAck,     \* Rows -> BOOLEAN : the row's EVENT has type `ack` (fixed at Init)
    frSet,     \* Fids -> SUBSET Rows : the durable fetch record's row set
    frEp,      \* Fids -> NoEndpoint | Endpoints : the endpoint it answers
    frExp,     \* Fids -> BOOLEAN : the record passed the retry horizon
    rpEp,      \* NoEndpoint | Endpoints : history — endpoint of the last replay
    rpFid,     \* NoFid | Fids : history — the fetch_id it replayed
    rpAns,     \* SUBSET Rows : history — the row set that replay answered with
    hAns,      \* Fids -> NoAns | SUBSET Rows : history — what an ANSWERED fetch_id
               \*   named, recorded for EVERY response-producing fetch (a selection,
               \*   a held-only answer, an empty one), whatever the responder wrote
    aOwner,    \* Ords -> NoRow | Rows : ack row -> the delivery row (NoRow: control)
    aKind,     \* Ords -> NoKind | Kinds : the acknowledged state, or `control`
    aAtt,      \* Ords -> Attempts : the attempt the ack row was written for
    aPos,      \* Ords -> Positions : the producer_seq stamped at commit
    aTime,     \* Ords -> Times : the producer_time stamped at commit
    aKey,      \* Ords -> Keys : the marker of the signing key
    aDig,      \* Ords -> Digests : core_digest of the stored canonical bytes
    aEmitted,  \* Ords -> BOOLEAN : the emitter marked the row emitted
    nextEv,    \* the next broker outbox ordinal to mint (never reused)
    bCur,      \* the broker principal's single cursor: next free producer_seq
    tRes,      \* Ords -> "none" | "accepted" : the acceptance-index tombstone
    tKey,      \* Ords -> Keys : the signing-key marker the tombstone accepted
    tDig,      \* Ords -> Digests : the core digest the tombstone accepted
    aAdmits,   \* Ords -> 0..2 : durable admissions of this event_id
    inflight,  \* NoOrd | Ords : the outbox row the emitter has submitted
    subPos,    \* Positions : the producer_seq the submission presents
    subDig,    \* Digests : the core digest the submission presents
    subKey,    \* Keys : the key the submission presents
    answered,  \* the emitter holds an admission answer for the submission
    crashes,   \* emitter crashes so far
    probes,    \* refused / replayed / idempotent outcomes so far
    ctrls,     \* non-ack broker events committed so far
    reuses     \* `event_id_reuse` refusals so far (must stay 0)

\* Grouped for legibility only; `vars` is their concatenation.
deliveryVars == <<st, att, tok, endp, fid, ackTok, ackEp, cls, evAck>>
fetchVars    == <<frSet, frEp, frExp>>
replayVars   == <<rpEp, rpFid, rpAns>>
histVars     == <<replayVars, hAns>>
rowVars      == <<aOwner, aKind, aAtt, aPos, aTime, aKey, aDig, aEmitted>>
allocVars    == <<nextEv, bCur>>
indexVars    == <<tRes, tKey, tDig, aAdmits>>
emitterVars  == <<inflight, subPos, subDig, subKey, answered>>
counterVars  == <<crashes, probes, ctrls, reuses>>

vars == <<deliveryVars, fetchVars, histVars, rowVars, allocVars, indexVars,
          emitterVars, counterVars>>

\* Everything DURABLE except `probes`: what a refused, replayed or idempotent
\* outcome leaves untouched. Those five paths ARE the "writes nothing" claim.
\* `replayVars` are history, not durable state, so they are deliberately outside
\* it — the replay records what it answered, and writes nothing else.
NoWrite == UNCHANGED <<deliveryVars, fetchVars, rowVars, allocVars, indexVars,
                       emitterVars, crashes, ctrls, reuses>>

\* --- Derived state ------------------------------------------------------------

\* A fetch may select only rows that are `entitled` and still under the attempt
\* ceiling. `delivered` rows are excluded, which is why
\* concurrent fetches from DIFFERENT endpoints of the same principal never
\* overlap. Terminal rows are never selected.
Eligible == { r \in Rows : st[r] = "entitled" /\ att[r] < MaxDeliver }

\* The rows an endpoint currently holds an active attempt on.
HeldBy(e) == { r \in Rows : st[r] = "delivered" /\ endp[r] = e }

\* THE FETCH RECORD (REFERENCE.md §7.3, `fetch_records`). The record is keyed by
\* the `fetch_id` ALONE — GLOBALLY, not per endpoint or per recipient — so `Used(f)`
\* is the durable fact that this identifier has already named an ANSWER, whoever
\* presents it. Its witness is the ENDPOINT COLUMN, `frEp[f] # NoEndpoint`, and NOT
\* the emptiness of the recorded row set: a fetch that returns HELD ROWS ONLY and a
\* fetch that returns NOTHING are recorded answers too (`frSet[f] = {}` is an empty
\* answer, not a missing record), so their identifiers can never be reused to name a
\* different batch. Used-ness does not decay. The endpoint is VERIFIED AFTER THE
\* LOOKUP: `Answerable(e, f)` is the narrower fact that the record is that
\* endpoint's and is still within `fetch_retry_horizon`, and a `fetch_id` presented
\* by another endpoint is `FetchWrongEndpointRefusal` — a typed refusal, never a
\* lookup miss that falls through to a fresh selection.
Used(f) == frEp[f] # NoEndpoint
Answerable(e, f) == Used(f) /\ frEp[f] = e /\ ~frExp[f]

\* A row's retention class permits the sweep to expire it (§13.1).
ExpiryEligible(r) == cls[r] = "expiring"

RankIn(S, r) == Cardinality({ j \in S : j < r })

\* A broker outbox row was minted (its ordinal is allocated). `aKind`, not
\* `aOwner`, is the allocation marker: a `control` row has no delivery row.
Minted(n) == aKind[n] # NoKind

\* An ack row proving that state `k` of row `r` at attempt `a` was recorded
\* together with its minted event_id.
AckRowFor(r, k, a) == \E n \in Ords : aOwner[n] = r /\ aKind[n] = k /\ aAtt[n] = a

\* The single emitter's cursor: the oldest un-emitted minted row, OF ANY KIND.
OldestUnemitted(n) == /\ n < nextEv
                      /\ ~aEmitted[n]
                      /\ \A j \in 1..(n - 1) : aEmitted[j]

\* WHAT THE OUTBOX BOUND COUNTS (REFERENCE.md §7.4, §12.1). The un-emitted rows of
\* `broker_outbox`, and ONLY those: a row the emitter has marked `emitted` is
\* history and holds no backpressure, so EMISSION RELEASES CAPACITY. Every row
\* counts as ONE UNIT here — `OutCap` stands for `outbox_max_bytes` and the byte
\* size of a projected signed envelope is abstracted away (stated in the
\* abstractions list of the prose partner; the byte arithmetic is the fixtures').
Unemitted == Cardinality({ n \in Ords : Minted(n) /\ ~aEmitted[n] })

\* Room for `k` more rows, accounted for the WHOLE deciding transaction at once.
\* The second conjunct is NOT a product rule: `A` is the check's lifetime horizon
\* for allocation ordinals (the model has no unbounded ordinal), so running out of
\* ordinals is classified with `outbox_full` too, and the totality
\* invariants need no third class. `OutCap < A` is what lets emission restore
\* capacity within the horizon.
Room(k) == /\ Unemitted + k <= OutCap
           /\ nextEv + k - 1 <= A

\* THE RECEIPT CUT (REFERENCE.md §7.4). An `ack` event is routed to the producer of
\* the acknowledged event; when that producer fetches it, the responder authors NO
\* `delivered`/`processed` receipt for it —
\* otherwise every receipt would mint another without end. The rows of a batch that
\* DO author a receipt:
Receipted(B) == { r \in B : ~evAck[r] }

TypeOK ==
    /\ st \in [Rows -> DStates]
    /\ att \in [Rows -> Attempts]
    /\ tok \in [Rows -> Attempts]
    /\ endp \in [Rows -> {NoEndpoint} \cup Endpoints]
    /\ fid \in [Rows -> {NoFid} \cup Fids]
    /\ ackTok \in [Rows -> Attempts]
    /\ ackEp \in [Rows -> {NoEndpoint} \cup Endpoints]
    /\ cls \in [Rows -> Classes]
    /\ evAck \in [Rows -> BOOLEAN]
    /\ frSet \in [Fids -> SUBSET Rows]
    /\ frEp \in [Fids -> {NoEndpoint} \cup Endpoints]
    /\ frExp \in [Fids -> BOOLEAN]
    /\ rpEp \in {NoEndpoint} \cup Endpoints
    /\ rpFid \in {NoFid} \cup Fids
    /\ rpAns \in SUBSET Rows
    /\ hAns \in [Fids -> SUBSET (0..R)]
    /\ aOwner \in [Ords -> {NoRow} \cup Rows]
    /\ aKind \in [Ords -> {NoKind} \cup Kinds]
    /\ aAtt \in [Ords -> Attempts]
    /\ aPos \in [Ords -> Positions]
    /\ aTime \in [Ords -> Times]
    /\ aKey \in [Ords -> Keys]
    /\ aDig \in [Ords -> Digests]
    /\ aEmitted \in [Ords -> BOOLEAN]
    /\ nextEv \in 1..(A + 1)
    /\ bCur \in FirstPos..(A + 2)
    /\ tRes \in [Ords -> {"none", "accepted"}]
    /\ tKey \in [Ords -> Keys]
    /\ tDig \in [Ords -> Digests]
    /\ aAdmits \in [Ords -> 0..2]
    /\ inflight \in {NoOrd} \cup Ords
    /\ subPos \in Positions
    /\ subDig \in Digests
    /\ subKey \in Keys
    /\ answered \in BOOLEAN
    /\ crashes \in 0..MaxCrash
    /\ probes \in 0..MaxProbe
    /\ ctrls \in 0..MaxCtrl
    /\ reuses \in 0..1

\* Entitlement was materialized at acceptance (Binding 2), so every row starts
\* `entitled` with no attempt, no token, no endpoint and no fetch_id, and no
\* `fetch_id` has been used yet. The broker principal's cursor starts just past
\* its own `stream.start`. The retention class is FIXED here rather than chosen,
\* so one behaviour carries an expiry-eligible row AND an `ack_critical` one.
Init ==
    /\ st = [r \in Rows |-> "entitled"]
    /\ att = [r \in Rows |-> 0]
    /\ tok = [r \in Rows |-> NoTok]
    /\ endp = [r \in Rows |-> NoEndpoint]
    /\ fid = [r \in Rows |-> NoFid]
    /\ ackTok = [r \in Rows |-> NoTok]
    /\ ackEp = [r \in Rows |-> NoEndpoint]
    /\ cls = [r \in Rows |-> IF r % 2 = 1 THEN "expiring" ELSE "ack_critical"]
    /\ evAck = [r \in Rows |-> r % 2 = 0]
    /\ frSet = [f \in Fids |-> {}]
    /\ frEp = [f \in Fids |-> NoEndpoint]
    /\ frExp = [f \in Fids |-> FALSE]
    /\ rpEp = NoEndpoint
    /\ rpFid = NoFid
    /\ rpAns = {}
    /\ hAns = [f \in Fids |-> NoAns]
    /\ aOwner = [n \in Ords |-> NoRow]
    /\ aKind = [n \in Ords |-> NoKind]
    /\ aAtt = [n \in Ords |-> 0]
    /\ aPos = [n \in Ords |-> NoPos]
    /\ aTime = [n \in Ords |-> 0]
    /\ aKey = [n \in Ords |-> NoKey]
    /\ aDig = [n \in Ords |-> NoDig]
    /\ aEmitted = [n \in Ords |-> FALSE]
    /\ nextEv = 1
    /\ bCur = FirstPos
    /\ tRes = [n \in Ords |-> "none"]
    /\ tKey = [n \in Ords |-> NoKey]
    /\ tDig = [n \in Ords |-> NoDig]
    /\ aAdmits = [n \in Ords |-> 0]
    /\ inflight = NoOrd
    /\ subPos = NoPos
    /\ subDig = NoDig
    /\ subKey = NoKey
    /\ answered = FALSE
    /\ crashes = 0
    /\ probes = 0
    /\ ctrls = 0
    /\ reuses = 0

\* --- Fetch ---------------------------------------------------------------------

\* A fetch from endpoint e carrying the client-minted fetch_id f selects a
\* non-empty batch B of eligible rows; the responder mints a FRESH PER-ATTEMPT
\* token per row, records `attempt + 1`, the fetching endpoint and
\* f, WRITES THE FETCH RECORD `f -> (B, e)`, and MINTS, POSITIONS, TIMES AND SIGNS
\* one ack row per selected row whose event is not an `ack` — ALL IN ONE TRANSACTION —
\* and only then replies.
\* THE `fetch_id` MUST BE UNUSED (`~Used(f)`), globally, and used-ness is durable:
\* it does not come back when the rows move on, so a retry is always the replay,
\* the `fetch_expired` refusal or the wrong-endpoint refusal below and NEVER a
\* fresh selection.
\* Mutation: widen `Eligible` to include `delivered` rows -> a new token over a
\* live attempt (NoOverlappingAttempts). Mutation: guard on the rows CURRENTLY
\* delivered under f instead of on the record,
\* and a retry whose rows have moved on picks up whatever is eligible then
\* (FreshSelectionNeedsAnUnusedFetchId).
CanFetch(e, f, B) ==
    /\ B \subseteq Eligible
    /\ B # {}
    /\ ~Used(f)
    /\ Room(Cardinality(Receipted(B)))
Ord(B, r) == nextEv + RankIn(Receipted(B), r)
\* The ordinals this batch allocates, and the row each one belongs to: ONE PER
\* RECEIPTED ROW — an `ack`-event row is selected and delivered like any other but
\* mints nothing. `RankIn` is injective on Receipted(B), so `OwnerOf` is well
\* defined for every allocated ordinal.
Allocated(B) == { Ord(B, r) : r \in Receipted(B) }
OwnerOf(B, n) == CHOOSE r \in Receipted(B) : Ord(B, r) = n
\* The producer_seq the batch takes from the broker principal's single cursor, in
\* the same order as the allocation ordinals.
PosOf(n) == bCur + (n - nextEv)
FetchSelect(e, f, B) ==
        /\ CanFetch(e, f, B)
        /\ frSet' = [frSet EXCEPT ![f] = B]
        /\ frEp' = [frEp EXCEPT ![f] = e]
        /\ hAns' = [hAns EXCEPT ![f] = B]
        /\ st' = [r \in Rows |-> IF r \in B THEN "delivered" ELSE st[r]]
        /\ att' = [r \in Rows |-> IF r \in B THEN att[r] + 1 ELSE att[r]]
        /\ tok' = [r \in Rows |-> IF r \in B THEN att[r] + 1 ELSE tok[r]]
        /\ endp' = [r \in Rows |-> IF r \in B THEN e ELSE endp[r]]
        /\ fid' = [r \in Rows |-> IF r \in B THEN f ELSE fid[r]]
        /\ aOwner' = [n \in Ords |-> IF n \in Allocated(B) THEN OwnerOf(B, n)
                                     ELSE aOwner[n]]
        /\ aKind' = [n \in Ords |-> IF n \in Allocated(B) THEN "delivered"
                                    ELSE aKind[n]]
        /\ aAtt' = [n \in Ords |-> IF n \in Allocated(B) THEN att[OwnerOf(B, n)] + 1
                                   ELSE aAtt[n]]
        /\ aPos' = [n \in Ords |-> IF n \in Allocated(B) THEN PosOf(n) ELSE aPos[n]]
        /\ aTime' = [n \in Ords |-> IF n \in Allocated(B) THEN crashes ELSE aTime[n]]
        /\ aKey' = [n \in Ords |-> IF n \in Allocated(B) THEN BrokerKey ELSE aKey[n]]
        /\ aDig' = [n \in Ords |-> IF n \in Allocated(B)
                                   THEN Digest(n, PosOf(n), crashes) ELSE aDig[n]]
        /\ nextEv' = nextEv + Cardinality(Receipted(B))
        /\ bCur' = bCur + Cardinality(Receipted(B))
        /\ UNCHANGED <<ackTok, ackEp, cls, evAck, frExp, replayVars, aEmitted, indexVars,
                       emitterVars, counterVars>>
Fetch == \E e \in Endpoints, f \in Fids, B \in SUBSET Rows : FetchSelect(e, f, B)

\* LOST FETCH REPLY: a retry from the SAME endpoint carrying the SAME fetch_id is
\* answered FROM THE FETCH RECORD — the same row set — no new attempt, no new token,
\* no outbox row, nothing
\* written, WHATEVER became of those rows in the meantime. This is the
\* crash-between-commit-and-reply path: the record already holds the answer, and
\* the delivery rows are not consulted at all.
\* Mutation: answer from the rows CURRENTLY delivered under (e, f) instead of the
\* record -> once the attempt has cleared (a deadline, a NAK, a terminal ack) the
\* "replay" answers with a different set (ReplayAnswersFromTheRecord).
CanFetchReplay(e, f) == probes < MaxProbe /\ Answerable(e, f)
FetchReplay ==
    \E e \in Endpoints, f \in Fids :
        /\ CanFetchReplay(e, f)
        /\ rpEp' = e
        /\ rpFid' = f
        /\ rpAns' = frSet[f]
        /\ probes' = probes + 1
        /\ NoWrite
        /\ UNCHANGED hAns

\* PAST THE HORIZON: the record no longer answers, so a retry from the recorded
\* endpoint is refused with
\* the stable typed `fetch_expired` (§7.3). It is a REFUSAL, not a fresh fetch —
\* the `fetch_id` stays used, so nothing can attach a new selection to it.
CanFetchExpired(e, f) == probes < MaxProbe /\ Used(f) /\ frEp[f] = e
                         /\ frExp[f]
FetchExpiredRefusal ==
    \E e \in Endpoints, f \in Fids :
        /\ CanFetchExpired(e, f)
        /\ probes' = probes + 1
        /\ NoWrite
        /\ UNCHANGED histVars

\* THE HORIZON COMPACTS THE BATCH AND KEEPS THE ROW (REFERENCE.md §7.3 rule 1).
\* The retention sweep passes `fetch_retry_horizon` (§18.3) for one record: it
\* CLEARS `event_ids` and KEEPS the row — a compact TOMBSTONE of the `fetch_id`
\* and its endpoint. This is the abstraction of
\* the horizon — a clock never appears — and it is a durable write, not one of the
\* write-free probe paths.
\* THE ROW IS NOT DELETED, WHICH IS THE WHOLE POINT: `Used(f)` reads the ENDPOINT
\* COLUMN, so used-ness SURVIVES the compaction. A retry finds the tombstone and
\* is answered `fetch_expired` (`TombstoneRefusesAndNeverSelects`); the identifier
\* can never be mistaken for a new one, whoever presents it.
\* Mutation: DELETE the row at the horizon instead of compacting it -> `Used(f)`
\* comes back to FALSE and a used identifier selects fresh rows again
\* (AnsweredFetchIdsAreUsed).
CanRetire == \E f \in Fids : Used(f) /\ ~frExp[f]
RetireFetchRecord ==
    /\ \E f \in Fids :
          /\ Used(f) /\ ~frExp[f]
          /\ frSet' = [frSet EXCEPT ![f] = {}]
          /\ frExp' = [frExp EXCEPT ![f] = TRUE]
    /\ UNCHANGED <<deliveryVars, frEp, histVars, rowVars, allocVars,
                   indexVars, emitterVars, counterVars>>

\* A fetch with a DIFFERENT (unused) fetch_id from an endpoint that still holds
\* active `delivered` rows returns those rows again, idempotently, with the same
\* tokens. The wire rule can add eligible rows to the same answer; here a selection
\* is a separate action. This one selects nothing new — no attempt, no
\* token, no outbox row — but IT IS STILL AN ANSWER, so IT CONSUMES ITS `fetch_id`:
\* the transaction writes the fetch record naming the held rows it returned
\* (REFERENCE.md §7.3, "every response-producing fetch consumes its `fetch_id`,
\* including one that returns HELD ROWS ONLY"). This is NOT one of the write-free
\* probe paths.
\* Mutation: return the held rows and write NO record — the identifier stays unused
\* and can later name a different batch (AnsweredFetchIdsAreUsed).
CanFetchHeld(e, f) == ~Used(f) /\ HeldBy(e) # {}
FetchHeldOnly(e, f) ==
    /\ CanFetchHeld(e, f)
    /\ frSet' = [frSet EXCEPT ![f] = HeldBy(e)]
    /\ frEp' = [frEp EXCEPT ![f] = e]
    /\ hAns' = [hAns EXCEPT ![f] = HeldBy(e)]
    /\ UNCHANGED <<deliveryVars, frExp, replayVars, rowVars, allocVars, indexVars,
                   emitterVars, counterVars>>
FetchReturnsHeld == \E e \in Endpoints, f \in Fids : FetchHeldOnly(e, f)

\* AN EMPTY ANSWER IS A RECORDED ANSWER (REFERENCE.md §7.3). A fetch that finds
\* nothing eligible and holds nothing returns an EMPTY batch — and consumes its
\* `fetch_id` exactly as a selecting fetch does, because the record must be able to
\* say *"this identifier has been used"* whoever presents it. `frSet[f] = {}` is
\* therefore the recorded empty answer, and `Used(f)` reads the ENDPOINT COLUMN,
\* not the row set.
\* Mutation: answer nothing and write NO record — the identifier stays unused and
\* can later name a real batch (AnsweredFetchIdsAreUsed).
CanFetchEmpty(e, f) == ~Used(f) /\ HeldBy(e) = {} /\ Eligible = {}
FetchEmptyAnswer(e, f) ==
    /\ CanFetchEmpty(e, f)
    /\ frSet' = [frSet EXCEPT ![f] = {}]
    /\ frEp' = [frEp EXCEPT ![f] = e]
    /\ hAns' = [hAns EXCEPT ![f] = {}]
    /\ UNCHANGED <<deliveryVars, frExp, replayVars, rowVars, allocVars, indexVars,
                   emitterVars, counterVars>>
FetchReturnsNothing == \E e \in Endpoints, f \in Fids : FetchEmptyAnswer(e, f)

\* THE ENDPOINT IS VERIFIED AFTER THE LOOKUP (REFERENCE.md §7.3). The record is
\* found by `fetch_id` alone, so a `fetch_id` presented by an endpoint that did not
\* mint it is a TYPED REFUSAL — never a lookup miss that falls through to a fresh
\* selection, which is what a per-endpoint key would produce. Write-free.
CanFetchWrongEndpoint(e, f) == probes < MaxProbe /\ Used(f) /\ frEp[f] # e
FetchWrongEndpointRefusal ==
    \E e \in Endpoints, f \in Fids :
        /\ CanFetchWrongEndpoint(e, f)
        /\ probes' = probes + 1
        /\ NoWrite
        /\ UNCHANGED histVars

\* --- Acknowledgement -----------------------------------------------------------

\* An ack is honored only when the presented token equals the row's CURRENT
\* token AND it arrives from the endpoint that holds the attempt (the credential
\* proves the endpoint). `processed` and `term` are both terminal, but
\* only `processed` is a ladder rung: it mints its broker_outbox row in the same
\* transaction (unless the row's event is an `ack`), while `term` records `terminated` and
\* inserts NOTHING (§7.4). `nak` returns the row to `entitled` with the attempt
\* PRESERVED and emits no ack event either.
\* Mutation: drop `t = tok[r]` -> ANY token is honored, superseded or never minted
\* (AckUsedFreshToken). Mutation: drop `endp[r] = e` -> the other credential of
\* the same principal acks an attempt it never fetched (AckedByFetchingEndpoint).
Honored(e, r, t) == st[r] = "delivered" /\ endp[r] = e /\ t = tok[r]

\* THE ACK HANDLER IS TOTAL (REFERENCE.md §7.3). Every ack is ADVANCED, REPLAYED or
\* REFUSED, and the four classes below are the actions' guards without the check
\* bound `MaxProbe`, so a hole in one of them is a state with no outcome at all
\* (`AckHandlerIsTotal`).
\*   `StaleAck`     — `stale_delivery`: ANY NON-TERMINAL row that lacks a matching
\*                    active token or endpoint, `entitled` INCLUDED. A row a NAK or
\*                    a deadline returned to `entitled` holds no active token, so a
\*                    late ack carrying its former token is refused here — it is
\*                    NOT a replay (the row is not terminal) and not an advance.
\*   `ReplayedAck`  — `ack_replayed`: the row is terminal.
\*   `AckAdvances`  — an ack that is `Honored` and has the outbox room that it needs.
\*   `NoOutboxRoomForAck` — an honored `processed` ack without that room.
\* Mutation: restrict `StaleAck` to `st[r] = "delivered"` -> an ack against an
\* `entitled` row matches no transition at all (AckHandlerIsTotal, at `Init`).
StaleAck(e, r, t) == st[r] \notin TerminalStates /\ ~Honored(e, r, t)
ReplayedAck(r) == st[r] \in TerminalStates

\* Only the emitting rung needs outbox room — and only for a row whose event is
\* not itself an `ack` (the receipt cut); `terminated` needs none.
AuthorsReceipt(r, s) == s \in AckKinds /\ ~evAck[r]
CanAckTerminal(e, r, t, s) == Honored(e, r, t) /\ (AuthorsReceipt(r, s) => Room(1))
AckTerminal ==
    \E e \in Endpoints, r \in Rows, t \in Attempts, s \in {"processed", "terminated"} :
        /\ CanAckTerminal(e, r, t, s)
        /\ st' = [st EXCEPT ![r] = s]
        /\ tok' = [tok EXCEPT ![r] = NoTok]
        /\ ackTok' = [ackTok EXCEPT ![r] = t]
        /\ ackEp' = [ackEp EXCEPT ![r] = e]
        /\ IF AuthorsReceipt(r, s)
             THEN /\ aOwner' = [aOwner EXCEPT ![nextEv] = r]
                  /\ aKind' = [aKind EXCEPT ![nextEv] = s]
                  /\ aAtt' = [aAtt EXCEPT ![nextEv] = att[r]]
                  /\ aPos' = [aPos EXCEPT ![nextEv] = bCur]
                  /\ aTime' = [aTime EXCEPT ![nextEv] = crashes]
                  /\ aKey' = [aKey EXCEPT ![nextEv] = BrokerKey]
                  /\ aDig' = [aDig EXCEPT ![nextEv] = Digest(nextEv, bCur, crashes)]
                  /\ nextEv' = nextEv + 1
                  /\ bCur' = bCur + 1
             ELSE UNCHANGED <<aOwner, aKind, aAtt, aPos, aTime, aKey, aDig,
                              nextEv, bCur>>
        /\ UNCHANGED <<att, endp, fid, cls, evAck, fetchVars, histVars, aEmitted,
                       indexVars, emitterVars, counterVars>>

\* `nak`: the row returns to `entitled`. A later fetch can select it again if
\* attempts are left.
\* The attempt is preserved (only a fetch raises it) and the token dies, so a
\* late ack for this attempt is `stale_delivery` while the row is not terminal.
CanNak(e, r, t) == Honored(e, r, t)
AckNak ==
    \E e \in Endpoints, r \in Rows, t \in Attempts :
        /\ CanNak(e, r, t)
        /\ st' = [st EXCEPT ![r] = "entitled"]
        /\ tok' = [tok EXCEPT ![r] = NoTok]
        /\ UNCHANGED <<att, endp, fid, ackTok, ackEp, cls, evAck, fetchVars, histVars,
                       rowVars, allocVars, indexVars, emitterVars, counterVars>>

\* `stale_delivery`: an ack against ANY NON-TERMINAL row that lacks a matching
\* active token or endpoint — an ack whose token is not the row's current one, one
\* from an endpoint other than the one holding the attempt, and (the `entitled`
\* case) one carrying the former token of an attempt a NAK or a deadline has
\* already cleared. Refused; the row is untouched, so a late NAK cannot race a
\* newer attempt. Together with `AckReplayed` and the honored transitions this
\* makes the handler total (`AckHandlerIsTotal`).
CanAckStale == probes < MaxProbe
               /\ \E e \in Endpoints, r \in Rows, t \in Attempts :
                     StaleAck(e, r, t)
AckStale ==
    /\ CanAckStale
    /\ probes' = probes + 1
    /\ NoWrite
    /\ UNCHANGED histVars

\* TERMINAL CONFLICT: any ack against a terminal row is `ack_replayed`, with no
\* change. The returned outcome is not modeled.
CanAckReplayed == probes < MaxProbe /\ \E r \in Rows : ReplayedAck(r)
AckReplayed ==
    /\ CanAckReplayed
    /\ probes' = probes + 1
    /\ NoWrite
    /\ UNCHANGED histVars

\* --- Deadlines, exhaustion, expiry (the responder's sweep) ---------------------

\* What every step of this section leaves alone.
SweepUnchanged ==
    UNCHANGED <<att, endp, fid, ackTok, ackEp, cls, evAck, fetchVars, histVars, rowVars,
                allocVars, indexVars, emitterVars, counterVars>>

\* The deadline, with no clock: a `delivered` row with attempts left can take this
\* step. The row returns to `entitled`, and a later fetch can select it again. No ack
\* event — only `delivered` and `processed`
\* are federated (§7.4). Written per row so the termination properties can name
\* the fairness they need (`FairSpec`).
DeadlineFor(r) ==
    /\ st[r] = "delivered" /\ att[r] < MaxDeliver
    /\ st' = [st EXCEPT ![r] = "entitled"]
    /\ tok' = [tok EXCEPT ![r] = NoTok]
    /\ SweepUnchanged
CanDeadline == \E r \in Rows : st[r] = "delivered" /\ att[r] < MaxDeliver
Deadline == \E r \in Rows : DeadlineFor(r)

\* MaxDeliver exhaustion, recorded by the sweep: the attempt ceiling is reached
\* and no further attempt may be made. Covers both a `delivered` row at its last
\* attempt and a row left `entitled` by a NAK at the ceiling — otherwise such a row
\* that is `ack_critical` would stay entitled forever. `exhausted` is not
\* a ladder rung, so the sweep records the row and inserts NO outbox row
\* (§7.4) — it needs no outbox room and owes no event.
SweepExhaustedFor(r) ==
    /\ st[r] \in {"entitled", "delivered"} /\ att[r] = MaxDeliver
    /\ st' = [st EXCEPT ![r] = "exhausted"]
    /\ tok' = [tok EXCEPT ![r] = NoTok]
    /\ SweepUnchanged
CanExhaust == \E r \in Rows : st[r] \in {"entitled", "delivered"}
                              /\ att[r] = MaxDeliver
SweepExhausted == \E r \in Rows : SweepExhaustedFor(r)

\* The message aged out of the authoritative log before the row reached a
\* terminal state (§13.1; the model has no log and no age): the sweep records
\* `expired`. Not a ladder rung either,
\* so again no outbox row (§7.4). ONLY FOR A ROW WHOSE RETENTION CLASS PERMITS
\* EXPIRY: retention MUST NOT expire an event that still owes a
\* compaction-authorizing ack (PROTOCOL.md §13.1), so an `ack_critical` row has no
\* exit by this sweep (§7.3).
\* Mutation: drop `ExpiryEligible(r)` -> the sweep closes an `ack_critical` row
\* whose ack is still owed (ExpiredRowsWereExpiryEligible).
SweepExpiredFor(r) ==
    /\ st[r] \in {"entitled", "delivered"}
    /\ ExpiryEligible(r)
    /\ st' = [st EXCEPT ![r] = "expired"]
    /\ tok' = [tok EXCEPT ![r] = NoTok]
    /\ SweepUnchanged
CanExpire == \E r \in Rows : st[r] \in {"entitled", "delivered"} /\ ExpiryEligible(r)
SweepExpired == \E r \in Rows : SweepExpiredFor(r)

\* --- The broker's non-ack events ------------------------------------------------

\* A NON-ACK EVENT OF THE SAME BROKER PRINCIPAL (§7.4 step 1, §9.2 enrollment
\* binding): an `identity.revision`, an `enrollment.pending` or an
\* `enrollment.decision`, decided by the enrollment commit. Its content is
\* abstracted away; what it contributes is the INTERLEAVING — it mints its ordinal
\* and TAKES ITS POSITION FROM THE SAME CURSOR, in its own transaction, at any
\* point between the ack rows. It owns no
\* delivery row (`aOwner` stays `NoRow`), and the ONE emitter must present it in
\* `producer_seq` order like everything else.
\* Mutation: give this path its own cursor (`aPos = FirstPos + ctrls`) -> the two
\* sequences collide instead of being one dense one (PositionsAreDense).
CanControlEvent == ctrls < MaxCtrl /\ Room(1)
ControlEvent ==
    /\ CanControlEvent
    /\ aKind' = [aKind EXCEPT ![nextEv] = CtrlKind]
    /\ aPos' = [aPos EXCEPT ![nextEv] = bCur]
    /\ aTime' = [aTime EXCEPT ![nextEv] = crashes]
    /\ aKey' = [aKey EXCEPT ![nextEv] = BrokerKey]
    /\ aDig' = [aDig EXCEPT ![nextEv] = Digest(nextEv, bCur, crashes)]
    /\ nextEv' = nextEv + 1
    /\ bCur' = bCur + 1
    /\ ctrls' = ctrls + 1
    /\ UNCHANGED <<deliveryVars, fetchVars, histVars, aOwner, aAtt, aEmitted,
                   indexVars, emitterVars, crashes, probes, reuses>>

\* --- The broker outbox emitter --------------------------------------------------

\* The SINGLE emitter takes the OLDEST un-emitted row — of ANY kind — and submits
\* THE STORED BYTES: the row's own position, its own digest, signed by the key that
\* signed it. It never rebuilds, re-signs, re-times or re-positions (§7.4 step 2).
\* Mutation: drop the oldest-first guard -> out-of-order emission (EmissionInOrder).
\* Mutation: keep the guard only WITHIN a kind (an independent emitter per kind) ->
\* admission is presented positions out of order and sees a gap
\* (EmissionInProducerSeqOrder, AdmittedPositionsAreAContiguousPrefix).
\* Mutation: on restart, present `bCur` / a fresh digest instead of the stored
\* ones -> the re-drive is a different core (EmitterSubmitsStoredBytes, then
\* ReDrivePresentsStoredIdentity and NoEventIdReuse).
CanSubmit == inflight = NoOrd /\ \E n \in Ords : OldestUnemitted(n)
SubmitEvent ==
    /\ CanSubmit
    /\ \E n \in Ords :
          /\ OldestUnemitted(n)
          /\ inflight' = n
          /\ subPos' = aPos[n]
          /\ subDig' = aDig[n]
          /\ subKey' = aKey[n]
    /\ answered' = FALSE
    /\ UNCHANGED <<deliveryVars, fetchVars, histVars, rowVars, allocVars,
                   indexVars, counterVars>>

\* FRESH ADMISSION: the `event_id` has no tombstone, so the broker records
\* one — the exact-result tombstone of §10.3, carrying the KEY MARKER and the
\* CORE DIGEST it accepted — in the same durable step. Mutation: drop
\* `tRes[inflight] = "none"` -> a post-crash re-drive is admitted a second time
\* (EventAdmittedAtMostOnce).
CanAdmitFresh == inflight # NoOrd /\ ~answered /\ tRes[inflight] = "none"
AdmitFresh ==
    /\ CanAdmitFresh
    /\ tRes' = [tRes EXCEPT ![inflight] = "accepted"]
    /\ tKey' = [tKey EXCEPT ![inflight] = subKey]
    /\ tDig' = [tDig EXCEPT ![inflight] = subDig]
    /\ aAdmits' = [aAdmits EXCEPT ![inflight] = @ + 1]
    /\ answered' = TRUE
    /\ UNCHANGED <<deliveryVars, fetchVars, histVars, rowVars, allocVars,
                   inflight, subPos, subDig, subKey, counterVars>>

\* EXACT REPLAY (§9.2 step 3): the tombstone exists and the submission presents
\* the SAME key marker and the SAME core digest, so admission answers from the
\* tombstone and writes NOTHING durable. This is the answer a
\* re-drive gets after a crash between admission-success and the `emitted` mark.
CanAdmitReplay == inflight # NoOrd /\ ~answered /\ tRes[inflight] # "none"
                  /\ subKey = tKey[inflight] /\ subDig = tDig[inflight]
AdmitReplay ==
    /\ CanAdmitReplay
    /\ answered' = TRUE
    /\ UNCHANGED <<deliveryVars, fetchVars, histVars, rowVars, allocVars,
                   indexVars, inflight, subPos, subDig, subKey, counterVars>>

\* `event_id_reuse` (§9.2 step 3): the tombstone exists but the submission
\* presents a DIFFERENT key or digest, so this candidate is not that
\* `event_id`. It is a Phase A failure — nothing is recorded and nothing
\* advances — and the outbox row stays pending while the mismatch persists.
\* UNREACHABLE in this model (`NoEventIdReuse`), because the emitter submits
\* the stored bytes; the counter is bounded at one because one witness is all a
\* mutation needs.
CanAdmitReuse == inflight # NoOrd /\ ~answered /\ tRes[inflight] # "none"
                 /\ (subKey # tKey[inflight] \/ subDig # tDig[inflight])
                 /\ reuses = 0
AdmitReuse ==
    /\ CanAdmitReuse
    /\ reuses' = reuses + 1
    /\ inflight' = NoOrd
    /\ subPos' = NoPos
    /\ subDig' = NoDig
    /\ subKey' = NoKey
    /\ UNCHANGED <<deliveryVars, fetchVars, histVars, rowVars, allocVars,
                   indexVars, answered, crashes, probes, ctrls>>

\* The emitter sets the row's emitted flag (`origin_seq` is not modeled). Fires
\* on the answer to the first admission and, after a crash, on the answer to its
\* exact replay. Mutation: drop `answered` / the accepted tombstone -> the row is
\* marked before its event was admitted (EmittedImpliesAdmitted).
CanMarkEmitted == inflight # NoOrd /\ answered /\ tRes[inflight] = "accepted"
                  /\ ~aEmitted[inflight]
MarkEmitted ==
    /\ CanMarkEmitted
    /\ aEmitted' = [aEmitted EXCEPT ![inflight] = TRUE]
    /\ inflight' = NoOrd
    /\ subPos' = NoPos
    /\ subDig' = NoDig
    /\ subKey' = NoKey
    /\ answered' = FALSE
    /\ UNCHANGED <<deliveryVars, fetchVars, histVars, aOwner, aKind, aAtt,
                   aPos, aTime, aKey, aDig, allocVars, indexVars, counterVars>>

\* The emitter (or the broker reply) dies with a submission in flight. The
\* in-memory submission and the not-yet-written `emitted` mark are lost; nothing
\* DURABLE is: the broker_outbox row keeps its identity triple, the broker keeps its
\* tombstone, and the emitter re-drives the same oldest un-emitted row on restart
\* — presenting the same stored bytes again.
CanEmitterCrash == crashes < MaxCrash /\ inflight # NoOrd
EmitterCrash ==
    /\ CanEmitterCrash
    /\ inflight' = NoOrd
    /\ subPos' = NoPos
    /\ subDig' = NoDig
    /\ subKey' = NoKey
    /\ answered' = FALSE
    /\ crashes' = crashes + 1
    /\ UNCHANGED <<deliveryVars, fetchVars, histVars, rowVars, allocVars,
                   indexVars, probes, ctrls, reuses>>

\* --- Next -----------------------------------------------------------------------

Enabled_Any ==
    \/ (\E e \in Endpoints, f \in Fids, B \in SUBSET Rows : CanFetch(e, f, B))
    \/ (\E e \in Endpoints, f \in Fids : CanFetchReplay(e, f))
    \/ (\E e \in Endpoints, f \in Fids : CanFetchExpired(e, f))
    \/ (\E e \in Endpoints, f \in Fids : CanFetchWrongEndpoint(e, f))
    \/ CanRetire
    \/ (\E e \in Endpoints, f \in Fids : CanFetchHeld(e, f))
    \/ (\E e \in Endpoints, f \in Fids : CanFetchEmpty(e, f))
    \/ (\E e \in Endpoints, r \in Rows, t \in Attempts,
           s \in {"processed", "terminated"} : CanAckTerminal(e, r, t, s))
    \/ (\E e \in Endpoints, r \in Rows, t \in Attempts : CanNak(e, r, t))
    \/ CanAckStale
    \/ CanAckReplayed
    \/ CanDeadline
    \/ CanExhaust
    \/ CanExpire
    \/ CanControlEvent
    \/ CanSubmit
    \/ CanAdmitFresh
    \/ CanAdmitReplay
    \/ CanAdmitReuse
    \/ CanMarkEmitted
    \/ CanEmitterCrash

\* Explicit terminal stutter so a finished run is not reported as a deadlock.
Done == ~Enabled_Any /\ UNCHANGED vars

Next ==
    \/ Fetch
    \/ FetchReplay
    \/ FetchExpiredRefusal
    \/ FetchWrongEndpointRefusal
    \/ RetireFetchRecord
    \/ FetchReturnsHeld
    \/ FetchReturnsNothing
    \/ AckTerminal
    \/ AckNak
    \/ AckStale
    \/ AckReplayed
    \/ Deadline
    \/ SweepExhausted
    \/ SweepExpired
    \/ ControlEvent
    \/ SubmitEvent
    \/ AdmitFresh
    \/ AdmitReplay
    \/ AdmitReuse
    \/ MarkEmitted
    \/ EmitterCrash
    \/ Done

Spec == Init /\ [][Next]_vars

\* THE FAIRNESS THE TERMINATION PROPERTIES NEED, DECLARED (§7.3). Per row, and
\* only for the three steps a row takes WITHOUT a client: the deadline of a live
\* attempt and the two sweeps. NOTHING here asserts that a fetch ever arrives —
\* that is precisely the assumption §7.3 refuses to make, and it is why the
\* termination claim below is conditional.
Fairness ==
    \A r \in Rows : /\ WF_vars(DeadlineFor(r))
                    /\ WF_vars(SweepExhaustedFor(r))
                    /\ WF_vars(SweepExpiredFor(r))

FairSpec == Spec /\ Fairness

\* --- Invariants -----------------------------------------------------------------

\* AT MOST ONE PENDING DELIVERY TOKEN PER ROW. A token is active exactly while
\* the row is `delivered`, and it is the CURRENT attempt's — never a second live
\* token, never a token surviving a redelivery, a NAK or a terminal state.
\* Mutation: leave the token alive in `AckNak`.
OnePendingTokenPerRow ==
    \A r \in Rows :
        /\ (st[r] = "delivered") <=> (tok[r] # NoTok)
        /\ st[r] = "delivered" => tok[r] = att[r]

\* A pending delivery is bound to one endpoint and one client-minted fetch_id:
\* the row IS the proof of a pending delivery to that endpoint.
DeliveredHasAnEndpoint ==
    \A r \in Rows :
        st[r] = "delivered" => endp[r] \in Endpoints /\ fid[r] \in Fids

\* PER-ATTEMPT TOKEN FRESHNESS. A terminal ack presented the row's own attempt
\* token — never a superseded attempt's. `att` is frozen once terminal, so the
\* history variable and the attempt are directly comparable.
\* Mutation: drop `t = tok[r]` from `Honored` -> a stale ack is accepted.
AckUsedFreshToken ==
    \A r \in Rows :
        st[r] \in {"processed", "terminated"} => ackTok[r] = att[r]

\* ENDPOINT BINDING. The endpoint that made a row `processed` or `terminated` is the
\* one that fetched the attempt, even though both credentials compete for the same
\* rows. A `nak` has the same guard but is outside this invariant. Mutation: drop
\* `endp[r] = e` from `Honored`.
AckedByFetchingEndpoint ==
    \A r \in Rows :
        st[r] \in {"processed", "terminated"} => ackEp[r] = endp[r]

\* No row is ever delivered beyond the attempt ceiling.
AttemptWithinMaxDeliver == \A r \in Rows : att[r] <= MaxDeliver

\* THE REPLAY IS THE RECORD, NOT THE CURRENT ROWS (§7.3). Whatever a `fetch_id`
\* retry was answered with is exactly the set its fetch transaction recorded —
\* which is the whole point of the record, because the delivery rows move on.
\* Stated against BOTH the durable record and the observer, because the horizon
\* COMPACTS the batch: while the record still holds its batch the replayed set is
\* that batch, and after the tombstone has cleared it the replayed set is still
\* what the answering transaction recorded (`hAns`), which a compaction cannot
\* rewrite. Mutation: answer `FetchReplay` from the rows currently `delivered`
\* under (e, f).
ReplayAnswersFromTheRecord ==
    rpFid # NoFid =>
        /\ rpEp = frEp[rpFid]
        /\ rpAns = hAns[rpFid]
        /\ ~frExp[rpFid] => rpAns = frSet[rpFid]

\* EVERY RESPONSE-PRODUCING FETCH CONSUMES ITS `fetch_id` (§7.3). `hAns` is a
\* HISTORY VARIABLE, not part of the responder: every fetch that produced an answer
\* under `f` records that answer in it — a selection, a HELD-ONLY answer, an EMPTY
\* one — whether or not the responder wrote anything durable. The claim is that the
\* DURABLE record covers every one of them, so no answered identifier is ever
\* selectable again. Mutations: return held rows, or answer nothing, without
\* writing the record.
AnsweredFetchIdsAreUsed == \A f \in Fids : hAns[f] # NoAns => Used(f)

\* ... AND THE RECORD NAMES WHAT WAS ANSWERED, UNTIL THE HORIZON COMPACTS IT.
\* Read with the invariant above: `frSet[f] = {}` is the recorded EMPTY answer of
\* a fetch that returned nothing, which is exactly why used-ness is the endpoint
\* column and not the row set. A retired record is a TOMBSTONE and no longer names
\* a batch — it answers `fetch_expired` instead — so the claim is scoped to the
\* records that still answer, and `RetiredRecordIsATombstone` covers the rest.
RecordNamesTheAnswer ==
    \A f \in Fids : (hAns[f] # NoAns /\ ~frExp[f]) => frSet[f] = hAns[f]

\* THE RETIRED RECORD IS A TOMBSTONE, NOT A DELETION (§7.3 rule 1). At the
\* horizon the batch is cleared and the row is KEPT: the `fetch_id` and its endpoint
\* survive, so used-ness — which is the
\* endpoint column — survives with them. This is what makes compaction unable to
\* turn a used identifier back into a fresh one.
\* Mutation: DELETE the row at the horizon.
RetiredRecordIsATombstone ==
    \A f \in Fids : frExp[f] => (Used(f) /\ frSet[f] = {})

\* THE FETCH HANDLER IS TOTAL, AND A USED `fetch_id` NEVER FALLS THROUGH (§7.3).
\* For every `(endpoint, fetch_id)`, EXACTLY ONE class applies. The classes use the
\* actions' guards without the check bound `MaxProbe`:
\*   unused  -> an answer: a selection, the held rows, or the empty answer — each
\*              of which consumes the identifier (`ClsAnswer`); if the endpoint
\*              holds no row, some row is eligible and no batch fits the outbox,
\*              the class is `outbox_full` of §12.1 (`ClsOutboxFull`) instead;
\*   used, this endpoint, within the horizon -> the exact replay;
\*   used, this endpoint, past the horizon   -> `fetch_expired`;
\*   used, ANOTHER endpoint                  -> the wrong-endpoint refusal.
\* Because the lookup is by `fetch_id` alone, the last class is a refusal and not a
\* miss. Mutation: in `CanFetch`, look up by `(endpoint, fetch_id)` — the other
\* endpoint gets a fresh selection AND the wrong-endpoint class, so two classes hold
\* at once.
\* The five outcome classes, named once so both the totality invariant and the
\* tombstone invariant below are stated in the same vocabulary.
ClsAnswer(e, f) ==
    \/ \E B \in SUBSET Rows : CanFetch(e, f, B)
    \/ CanFetchHeld(e, f)
    \/ CanFetchEmpty(e, f)
ClsOutboxFull(e, f) ==
    /\ ~Used(f) /\ HeldBy(e) = {} /\ Eligible # {}
    /\ ~(\E B \in SUBSET Rows : CanFetch(e, f, B))
ClsReplay(e, f) == Answerable(e, f)
ClsExpired(e, f) == Used(f) /\ frEp[f] = e /\ frExp[f]
ClsWrongEndpoint(e, f) == Used(f) /\ frEp[f] # e
FetchHandlerIsTotal ==
    \A e \in Endpoints, f \in Fids :
        LET ans  == ClsAnswer(e, f)
            full == ClsOutboxFull(e, f)
            rep  == ClsReplay(e, f)
            exp  == ClsExpired(e, f)
            wrong == ClsWrongEndpoint(e, f)
        IN /\ ans \/ full \/ rep \/ exp \/ wrong
           /\ ~(ans /\ full) /\ ~(ans /\ rep) /\ ~(ans /\ exp) /\ ~(ans /\ wrong)
           /\ ~(full /\ rep) /\ ~(full /\ exp) /\ ~(full /\ wrong)
           /\ ~(rep /\ exp) /\ ~(rep /\ wrong) /\ ~(exp /\ wrong)

\* A TOMBSTONED `fetch_id` IS REFUSED, AND IS NEVER A FRESH SELECTION (§7.3
\* rule 1). This is the behaviour the compaction rule exists for, stated
\* directly rather than left to be read off the totality invariant: once a record
\* is retired, NO endpoint can obtain an answer under that identifier — not a
\* selection, not a held-only or empty answer, not the exact replay — and the
\* endpoint the tombstone names gets the stable typed `fetch_expired` while any
\* other endpoint gets the wrong-endpoint refusal.
\* Mutation: DELETE the row at the horizon -> the identifier is answerable again.
TombstoneRefusesAndNeverSelects ==
    \A e \in Endpoints, f \in Fids :
        frExp[f] =>
            /\ ~ClsAnswer(e, f)
            /\ ~ClsOutboxFull(e, f)
            /\ ~ClsReplay(e, f)
            /\ IF frEp[f] = e THEN ClsExpired(e, f) ELSE ClsWrongEndpoint(e, f)

\* THE ACK HANDLER IS TOTAL (§7.3). For every ack
\* `(endpoint, row, token, outcome)`, EXACTLY ONE of the handler's four classes
\* applies in every reachable state: the row advances, the terminal outcome is
\* replayed, the ack is refused `stale_delivery`, or (the one resource refusal, and
\* only for the emitting rung) the outbox has no room and §12.1's `outbox_full`
\* answers instead. The classes use the actions' guards, so a guard that does
\* not cover a case leaves that case with NO outcome and the invariant fails.
\* Mutation: restrict `StaleAck` to `st[r] = "delivered"` -> an ack against an
\* `entitled` row (a row a NAK or a deadline returned there) matches nothing.
AckOutcomes == {"processed", "nak", "term"}
AckAdvances(e, r, t, s) ==
    CASE s = "processed" -> CanAckTerminal(e, r, t, "processed")
      [] s = "term"      -> CanAckTerminal(e, r, t, "terminated")
      [] OTHER           -> CanNak(e, r, t)
NoOutboxRoomForAck(e, r, t, s) ==
    s = "processed" /\ Honored(e, r, t) /\ ~evAck[r] /\ ~Room(1)
AckHandlerIsTotal ==
    \A e \in Endpoints, r \in Rows, t \in Attempts, s \in AckOutcomes :
        LET adv  == AckAdvances(e, r, t, s)
            rep  == ReplayedAck(r)
            ref  == StaleAck(e, r, t)
            full == NoOutboxRoomForAck(e, r, t, s)
        IN /\ adv \/ rep \/ ref \/ full
           /\ ~(adv /\ rep) /\ ~(adv /\ ref) /\ ~(adv /\ full)
           /\ ~(rep /\ ref) /\ ~(rep /\ full) /\ ~(ref /\ full)

\* RETENTION MAY NOT EXPIRE AN EVENT THAT STILL OWES AN AUTHORIZING ACK
\* (PROTOCOL.md §13.1, REFERENCE.md §7.3, §13.1). The model checks the class that
\* stands for this rule, not the owed ack. Only a row whose class permits
\* expiry can be closed by the expiry sweep — which is why the machine's
\* termination is conditional. Mutation: drop `ExpiryEligible(r)` from
\* `SweepExpiredFor`.
ExpiredRowsWereExpiryEligible ==
    \A r \in Rows : st[r] = "expired" => ExpiryEligible(r)

\* THE ACK OUTBOX IS TRANSACTIONAL. Every recorded EMITTING state — `delivered`
\* or `processed`, the two receipt rungs this responder authors (§7.4) — has its
\* broker_outbox row, for that row, that state and that attempt, because the
\* insert is in the same transaction. There is no window in which such a state is
\* recorded and the ack event is not yet owed. Read the other way round it is also
\* the CLOSURE claim: `aKind` ranges over the two ladder rungs plus the broker's
\* non-ack `control` kind, so a NON-LADDER TERMINAL cannot acquire an ack row at
\* all (TypeOK).
\* The one exception is the RECEIPT CUT (REFERENCE.md §7.4): a row whose event has
\* type `ack` is recorded `delivered` / `processed` with NO receipt
\* (`AckEventsAreNeverReceipted` states the cut itself).
\* Mutation: record `delivered` or `processed` without inserting the ack row.
AckOutboxIsTransactional ==
    \A r \in Rows :
        (st[r] \in AckKinds /\ ~evAck[r]) => AckRowFor(r, st[r], att[r])

\* THE RECEIPT CUT (REFERENCE.md §7.4). The responder authors no `delivered` /
\* `processed` receipt for a delivery row whose event has type `ack`: no ack row of
\* the broker outbox names such a row, so a receipt is never itself receipted. The
\* row is still selected and acknowledged — `evAck` changes only the receipt (an
\* ordinal, a producer_seq, an outbox row) and the outbox room that it needs.
\* Mutation: let `FetchSelect` mint a receipt for every selected row.
AckEventsAreNeverReceipted ==
    \A n \in Ords : aOwner[n] # NoRow => ~evAck[aOwner[n]]

\* THE OUTBOX BOUND HOLDS, COUNTED OVER UN-EMITTED ROWS ONLY (§7.4, §12.1). Every
\* deciding transaction that mints a row — a fetch, a `processed` ack, an
\* enrollment commit — checks `Room` for ALL its new rows first, so the number of
\* un-emitted rows never exceeds `OutCap`. Emission is what lets it come down
\* again: a row marked `emitted` stops counting.
\* Mutation: drop the `Room` guard from `ControlEvent`.
OutboxBoundHolds == Unemitted <= OutCap

\* Allocation ordinals (the broker's `event_id`s) are a dense prefix, ACROSS BOTH
\* KINDS: one outbox, one allocation sequence.
AllocationIsAPrefix ==
    \A n \in Ords : (Minted(n)) <=> (n < nextEv)

\* An ack row names its delivery row; a `control` row names none. This is what
\* keeps `aOwner` from doubling as the allocation marker, because the outbox
\* carries the broker's non-ack events too.
AckRowsHaveADeliveryRow ==
    \A n \in Ords : (aOwner[n] # NoRow) <=> (aKind[n] \in AckKinds)

\* SIGN AT COMMIT (§7.4, §8.2). A broker_outbox row exists exactly when its whole
\* identity does: the transaction that DECIDED the event — a delivery transaction
\* or an enrollment commit — also set its position, key marker and digest.
\* Mutation: insert the row and leave
\* the position for the emitter.
MintedIdentityIsComplete ==
    \A n \in Ords :
        (Minted(n)) <=> (aPos[n] # NoPos /\ aKey[n] # NoKey
                                 /\ aDig[n] # NoDig)

\* The stored digest is the digest OF THE STORED IDENTITY — the values the row
\* holds, not of whatever the emitter might later assemble.
DigestCoversTheIdentity ==
    \A n \in Ords :
        Minted(n) => aDig[n] = Digest(n, aPos[n], aTime[n])

\* WHY A REBUILD COULD NOT BE A REPLAY. The broker principal's cursor is always
\* strictly ahead of every position it has already stamped, so an envelope
\* rebuilt from the cursor necessarily carries a producer_seq the row does not have
\* — and therefore a different core digest.
CursorIsAheadOfStoredPositions ==
    /\ bCur = FirstPos + (nextEv - 1)
    /\ \A n \in Ords : Minted(n) => aPos[n] < bCur

\* ONE CURSOR, ONE DENSE SEQUENCE (§7.4 step 1, §9.3). Every deciding transaction
\* — a delivery transaction recording an ack, an enrollment commit recording a
\* control event — takes its position from the SAME cursor, so the stored
\* positions are exactly `FirstPos, FirstPos + 1, …` in allocation order, with no
\* hole and no collision between the two paths. Mutation: give the control path
\* its own cursor.
PositionsAreDense ==
    \A n \in Ords : Minted(n) => aPos[n] = FirstPos + (n - 1)

\* The emitter holds a submission or nothing at all: an idle emitter carries no
\* stale bytes and no stale answer.
EmitterIsIdleOrSubmitting ==
    (inflight = NoOrd) => (~answered /\ subPos = NoPos /\ subDig = NoDig
                           /\ subKey = NoKey)

\* THE EMITTER SUBMITS THE STORED VALUES (§7.4 step 2). The submission
\* carries the row's own position, its own digest and its own key marker —
\* never a value re-derived at send time. Mutation: rebuild the envelope on
\* restart.
EmitterSubmitsStoredBytes ==
    inflight # NoOrd =>
        /\ subPos = aPos[inflight]
        /\ subDig = aDig[inflight]
        /\ subKey = aKey[inflight]

\* THE RE-DRIVE IS AN EXACT REPLAY. Whenever a submission meets a tombstone its
\* `event_id` already has — the crash-between-admission-and-`emitted` window —
\* it presents the SAME key marker and the SAME core digest, so §9.2 step 3
\* answers it from the tombstone instead of admitting it afresh or refusing it as
\* `event_id_reuse`. Mutation: rebuild the envelope on restart.
ReDrivePresentsStoredIdentity ==
    (inflight # NoOrd /\ tRes[inflight] # "none") =>
        /\ subKey = tKey[inflight]
        /\ subDig = tDig[inflight]

\* `event_id_reuse` is a Phase A refusal that records nothing and leaves the row
\* pending. It never happens, because the re-drive presents the stored values.
NoEventIdReuse == reuses = 0

\* The tombstone records the identity the outbox row actually holds, so the
\* comparison a later re-drive faces is against that row's own values.
TombstoneRecordsAcceptedIdentity ==
    \A n \in Ords :
        tRes[n] # "none" => tKey[n] = aKey[n] /\ tDig[n] = aDig[n]

\* AT-MOST-ONCE ADMISSION. Each minted `event_id` is durably admitted at most once,
\* whichever side of the emission a crash lands on — acks and control events
\* alike. Mutation: drop the no-tombstone guard from AdmitFresh.
EventAdmittedAtMostOnce == \A n \in Ords : aAdmits[n] <= 1

\* A row is marked emitted only after its event was durably admitted.
EmittedImpliesAdmitted == \A n \in Ords : aEmitted[n] => aAdmits[n] = 1

\* Nothing is admitted or emitted out of insertion order. The guard of
\* `SubmitEvent` gives the order of submission. Mutation: drop the oldest-first guard.
EmissionInOrder ==
    \A n \in Ords :
        n > 1 => /\ aEmitted[n] => aEmitted[n - 1]
                 /\ aAdmits[n] > 0 => aEmitted[n - 1]

\* THE SAME CLAIM ON THE WIRE FACT (§7.4 step 2). Admission accepts rows in
\* `producer_seq` order: nothing at a higher position is admitted
\* while a lower one is still un-emitted. With ONE cursor and ONE emitter this
\* coincides with insertion order — which is exactly the point, because
\* independent per-kind emitters would separate the two. Mutation: keep the
\* oldest-first guard only within a kind.
EmissionInProducerSeqOrder ==
    \A m, n \in Ords :
        (Minted(m) /\ Minted(n) /\ aPos[m] < aPos[n] /\ aAdmits[n] > 0)
          => aEmitted[m]

\* The stored positions of everything admission has accepted from this principal
\* are a CONTIGUOUS PREFIX of its positions, starting at the one just past
\* `stream.start`. The gap fence itself (REFERENCE.md §9.2 step 4) is not modeled:
\* `AdmitFresh` has no gap check. Mutation: an independent emitter per kind.
AdmittedPositionsAreAContiguousPrefix ==
    LET P == { aPos[n] : n \in { m \in Ords : aAdmits[m] > 0 } }
    IN P = {} \/ P = FirstPos..(FirstPos + Cardinality(P) - 1)

\* --- Action properties -----------------------------------------------------------

\* A TERMINAL ROW NEVER CHANGES. Once `processed`, `terminated`, `exhausted` or
\* `expired`, the row keeps its state, attempt, token, endpoint and the two history
\* values of its ack. A replay of an old `fetch_id` can still name the row.
TerminalNeverChanges ==
    [][ \A r \in Rows :
          st[r] \in TerminalStates =>
            /\ st'[r] = st[r]
            /\ att'[r] = att[r]
            /\ tok'[r] = tok[r]
            /\ endp'[r] = endp[r]
            /\ ackTok'[r] = ackTok[r]
            /\ ackEp'[r] = ackEp[r] ]_vars

\* THE REFUSING AND REPLAYING PATHS WRITE NOTHING. The five (the `fetch_id` exact
\* replay, the `fetch_expired` refusal past the horizon, the wrong-endpoint
\* refusal, the `stale_delivery` refusal, the terminal `ack_replayed`) are exactly
\* the steps that raise `probes`, and they write NOTHING DURABLE — the fetch
\* records included, which is what makes the replay a read of the record rather
\* than a second write of it. The two ANSWERING paths that move no row —
\* `FetchHeldOnly` and `FetchEmptyAnswer` — are deliberately NOT among them: they
\* consume their `fetch_id`, so they write. (`histVars` are history, so they are
\* outside the claim.) That every fetch and every ack IS advanced, replayed or
\* refused is `FetchHandlerIsTotal` / `AckHandlerIsTotal`.
IdempotentPathsWriteNothing ==
    [][ probes' > probes =>
          UNCHANGED <<deliveryVars, fetchVars, rowVars, allocVars, indexVars,
                      emitterVars>> ]_vars

\* In each step the attempt counter stays or rises by one. Of the actions, only a
\* fetch changes it.
AttemptMonotone ==
    [][ \A r \in Rows : att'[r] \in {att[r], att[r] + 1} ]_vars

\* A fetch mints a FRESH token for every row it selects: the new token is the
\* new attempt ordinal, strictly above the token of the superseded attempt.
TokenFreshOnFetch ==
    [][ \A r \in Rows :
          (st'[r] = "delivered" /\ st[r] # "delivered")
            => tok'[r] = att[r] + 1 /\ att'[r] = att[r] + 1 ]_vars

\* NO OVERLAPPING ATTEMPTS. No step mints a new token for a row that is
\* `delivered` — which is why concurrent fetches from DIFFERENT endpoints of the
\* same principal never overlap. Mutation: widen `Eligible` to `delivered` rows.
NoOverlappingAttempts ==
    [][ \A r \in Rows :
          (tok'[r] # tok[r] /\ tok'[r] # NoTok) => st[r] # "delivered" ]_vars

\* A USED `fetch_id` IS NEVER A FRESH SELECTION (§7.3). Every row a step newly
\* puts into `delivered` was selected under a `fetch_id` that had NO record in the
\* pre-state — so no retry, however late and whatever became of the original
\* batch, can ever attach a row that batch did not contain.
\* Mutation: guard `CanFetch` on the currently-`delivered` rows of (e, f) instead
\* of on the record.
NewlyDelivered == { r \in Rows : st'[r] = "delivered" /\ st[r] # "delivered" }
FreshSelectionNeedsAnUnusedFetchId ==
    [][ \A r \in NewlyDelivered : ~Used(fid'[r]) ]_vars

\* THE FETCH RECORD IS WRITE-ONCE, AND THE HORIZON ONLY COMPACTS IT. The
\* IDENTITY — the `fetch_id` and the endpoint the record answers — is written once
\* and never moves again, not even at the horizon: that is what makes the
\* tombstone a durable statement about the identifier. The BATCH is written once
\* and thereafter only cleared, by the horizon and by nothing else, so a record
\* that still answers answers with the same set forever (the replay is stable) and
\* `frExp` is monotone (a retired record never becomes answerable again).
\* Mutation: DELETE the row at the horizon -> `frEp` moves back to `NoEndpoint`.
FetchRecordIsWriteOnce ==
    [][ \A f \in Fids :
          /\ Used(f) => frEp'[f] = frEp[f]
          /\ frExp[f] => frExp'[f]
          /\ (Used(f) /\ ~frExp'[f]) => frSet'[f] = frSet[f]
          /\ (frExp'[f] /\ ~frExp[f]) => frSet'[f] = {} ]_vars

\* The allocation counter never decreases, and a minted outbox row keeps its
\* delivery row, kind and attempt.
EventOrdinalNeverReused ==
    [][ /\ nextEv' >= nextEv
        /\ \A n \in Ords : Minted(n) =>
             /\ aOwner'[n] = aOwner[n]
             /\ aKind'[n] = aKind[n]
             /\ aAtt'[n] = aAtt[n] ]_vars

\* THE IDENTITY TRIPLE IS DURABLE. Once stamped, an ack row's position, time,
\* key and digest never move again — not on a re-drive and not across a crash.
\* The broker principal's cursor never rewinds either, so a later ack row cannot
\* be handed a position an earlier one already holds.
EventIdentityIsDurable ==
    [][ /\ bCur' >= bCur
        /\ \A n \in Ords : Minted(n) =>
             /\ aPos'[n] = aPos[n]
             /\ aTime'[n] = aTime[n]
             /\ aKey'[n] = aKey[n]
             /\ aDig'[n] = aDig[n] ]_vars

\* A CRASH LOSES THE MARK ONLY BEFORE IT IS WRITTEN. Once a row is marked
\* emitted it stays marked; `EmitterCrash` can only cost the mark that was still
\* in flight.
EmittedMarkIsDurable ==
    [][ \A n \in Ords : aEmitted[n] => aEmitted'[n] ]_vars

\* The acceptance-index tombstone is write-once (§10.3): once an `event_id`
\* has a result, its key, digest and result never change.
TombstoneWriteOnce ==
    [][ \A n \in Ords :
          tRes[n] # "none" => /\ tRes'[n] = tRes[n]
                              /\ tKey'[n] = tKey[n]
                              /\ tDig'[n] = tDig[n] ]_vars

\* THE EXACT REPLAY WRITES NOTHING. Answering a re-drive from the tombstone records no
\* new admission, mints no ordinal,
\* moves no cursor and touches no broker_outbox row.
AdmissionReplayWritesNothing ==
    [][ (answered' /\ ~answered /\ inflight # NoOrd /\ tRes[inflight] # "none")
          => UNCHANGED <<rowVars, allocVars, indexVars>> ]_vars

\* Only a minted broker_outbox row is ever admitted.
AdmissionOnlyForAllocated ==
    [][ \A n \in Ords : aAdmits'[n] > aAdmits[n] => Minted(n) ]_vars

\* --- Termination, stated conditionally (§7.3) -------------------------------------

\* These three are checked under `FairSpec`, i.e. under weak fairness of the
\* deadline and the two sweeps, PER ROW — the steps the responder takes on its
\* own. No fairness asserts that a fetch ever arrives, so an `ack_critical`
\* row below the ceiling is deliberately outside the claim.

\* EVERY ATTEMPT ENDS. A `delivered` row always leaves `delivered`, by any action.
\* It says that the exit comes, not when.
EveryAttemptEnds ==
    \A r \in Rows : (st[r] = "delivered") ~> (st[r] # "delivered")

\* A ROW THAT REACHES THE CEILING TERMINATES. `max_deliver` counts ATTEMPTS, so
\* this is a claim about a row a client kept fetching — not about every row.
CeilingRowsTerminate ==
    \A r \in Rows : (att[r] = MaxDeliver) ~> (st[r] \in TerminalStates)

\* A ROW WHOSE CLASS PERMITS EXPIRY TERMINATES, fetched or not: the sweep is its
\* unconditional exit. The complementary case is the one §7.3 states and does not
\* promise away — an `entitled`, `ack_critical` row below the ceiling has NO step of
\* its own, so it terminates only if a further fetch arrives.
ExpiryEligibleRowsTerminate ==
    \A r \in Rows : ExpiryEligible(r) ~> (st[r] \in TerminalStates)

\* spec-internal: comments only; no action, invariant or bound changes.
===============================================================================

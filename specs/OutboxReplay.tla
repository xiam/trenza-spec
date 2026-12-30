----------------------------- MODULE OutboxReplay -----------------------------
(*
Trenza client outbox, the publish wire, broker acceptance, the stream registry,
the epoch transition, the two-phase admission rule, idempotent replay, and
recovery after client-store loss (PROTOCOL.md §3 stream contract, §8, §9, §10,
§17.2).

A wire copy whose `event_id` is not yet consumed gets its decision from ONE
guarded function, `Verdict`: well-formed, out-of-order, foreign-principal,
unsigned, wrong-stream, stale-epoch or gapped-epoch. Thus the safety invariants
hold because the guards reject the bad candidates, not because they are
unreachable. The model has these parts:

  - `event_id` and the producer key `(stream_id, stream_epoch, producer_seq)`
    are DISTINCT, independently producer-assigned fields. Dedup is by `eid`;
    ordering is by the lexicographic pair `(epoch, seq)`; the two are checked
    independently. A candidate is a record
    `[eid, key, sid, epoch, seq, sig]`; the well-formed client spends eids in
    order and numbers its own cursor; an adversarial commit changes one field
    of the client's next record, or commits an unsigned control event.
  - COMMIT-BEFORE-SEND and the WIRE (§8.2): a committed entry of the normal
    producer reaches the broker only as a published copy (`Send` puts it on
    `wire`); the broker takes copies from the wire to reserve, tombstone, or
    answer and drop them. At most one copy of an entry is in flight at a time.
  - Stream acceptance and the durable acceptance-index write are NON-ATOMIC.
    Acceptance is RESERVE, APPEND, FINALIZE (§9, §17.2): `Reserve` makes the
    decision durable (the candidate leaves the wire; nothing else is consumed),
    `StreamAccept` appends it to the JetStream stream, `IndexCommit` finalizes
    the reservation — the tombstone, the cursor and the consumed key — in one
    transaction. A `BrokerCrash` in either window leaves the index in doubt
    (`~indexValid`); the broker reserves, appends, finalizes and tombstones
    nothing until `RebuildIndex` finalizes or discards the reservation (§9).
  - The STREAM REGISTRY (§3): key `(actor.id, host_id, store_label)` ->
    `{stream_id, last_epoch, last_seq}`. Keys are 1..2 (1 = the modeled
    producer, 2 = a contending principal), stream ids are 1..2. The first
    accepted signed `stream.start` binds a key (first writer wins); a different
    `sid` for a key with a live stream is `stream_key_conflict`; a `sid` bound
    or reserved to another key — or `retired` — is `stream_id_conflict`. The
    reservation is permanent: `Retire` is final for everyone, `Expire` may be
    reactivated by the same key only, at exactly `(last_epoch + 1, 1)`.
  - The EPOCH TRANSITION (§10.2): the registry cursor is `(regEpoch, regSeq)`
    per stream. `(last_epoch + 1, 1)` — a signed `stream.start` — is the only
    legal epoch step; data continues at 2; `+2` is a gap, `< last_epoch` is
    stale; within an epoch `seq` is contiguous.
  - The TWO-PHASE ADMISSION RULE (§9): a Phase A (binding) failure —
    `principal_mismatch`, a missing signature on a control event, an unbound
    stream, a registry conflict, a gapped or stale sequence — writes nothing
    and never advances the cursor. A PERMANENT Phase B (content) rejection of
    the exact-next bound candidate records a rejected tombstone in the index
    and consumes that position, so the stream does not wedge. A
    TRANSIENT Phase B outcome records nothing. Registration and the epoch
    step are EFFECTS OF ADMISSION: a permanently rejected FIRST registration
    (a sid the registry has never seen) binds nothing and advances nothing,
    while a permanently rejected opener of an already-registered stream is
    tombstoned at (last_epoch + 1, 1) and data continues at 2.
  - CLIENT-STORE LOSS (§3.3 recovery, §8.2, §17.2.2 authenticated recovery). The client's store — its outbox — is destroyed while the
    private key and the transport credential survive. `StoreLoss` destroys the
    outbox: every entry with no finalized broker outcome is LOST — recorded in
    `lost`, so the loss is explicit and accounted, never silent — and the client never re-publishes it. The WIRE
    is not the store: a lost entry that was on the wire or reserved at the loss
    (`inFlightAtLoss`) MAY still be accepted, and then survives as an ordinary
    accepted event; an entry with no copy and no reservation is gone. Every
    consumed entry stays consumed. Recovery is an authenticated REGISTRY READ
    over the credential, which returns `(last_epoch, last_seq)` and writes
    nothing (§3.3). In the model, `RegistryRead` reads `regEpoch` and positions
    the client at `(last_epoch + 1, 1)`; the client then commits a signed
    `stream.start` there — the ordinary `CommitStart` / `Send` / `Reserve`
    path — and data resumes at `(last_epoch + 1, 2)`. When that opener is
    consumed, it is the FENCE: no event of an older epoch is newly consumed.
    With no live own entry at `cSid`, the client moves to the other `stream_id`
    at epoch 1 (`ClientMint`). A holder of the transport credential ALONE (no
    key) cannot advance the epoch: its unsigned opener at `(last_epoch + 1, 1)` is
    `sig_missing` — a Phase A failure that writes nothing
    (`CredentialOnlyReopen`). A destroyed entry is not RE-PUBLISHED: `Send`
    draws only from the live outbox and the adversarial fault set excludes
    `lost`.

Abstractions (stated, not hidden): the contender's `stream.start` acts on the
registry only (its stream carries no modeled traffic); `Retire` / `Expire` are
registry state changes (the sequenced `stream.end` body is not modeled);
`require_signatures` is not modeled: the signature bit is tested only for the
control event at `seq = 1` and is always TRUE for data; a fresh
(never-registered) `sid` opens at epoch 1 exactly;
`committedPairs` is the live outbox, `everCommitted` its history (what
`CommitBeforeAccept` ranges over across a store loss); after a store loss the
client's event_id counter moves past the id of every entry newly recorded as
lost; the wire
holds at most one copy per entry, at most `MaxWire` copies that are not in
`lost` at once (the publish window), and survives both a client-store loss and
a broker crash (a copy in the transport is delivered after the restart).

Checked invariants: TypeOK, CommitBeforeAccept, NoDuplicateEid,
StreamImpliesReservedOrIndexed, ReservedNotIndexed, NoDuplicateSeq,
ContiguousSeq, IdxWithinStreamOrAged, NoUnsignedControl, NoForeignPrincipal,
ConsumedOnOwnStream, KeyBindsOneLive, LateAcceptOnlyIfInFlight, NoSilentLoss,
EpochAdvanceRequiresKey, CursorIsRecorded.
Checked action properties: NoAcceptWhileIndexInvalid, OpenerFencesOldEpoch,
EpochMonotone, OneEpochStep, PhaseANeverAdvances, AcceptAdvancesOne,
FinalizeFromReservation, DiscardConsumesNothing, PermanentRejectAdvancesOne,
FirstRegistrationNeverTombstoned,
AdmittedOnOwnLiveStream, SidNeverRebound, RetiredIsFinal, LostNeverResent,
AccountedLoss, AcceptedSurviveStoreLoss.

REFERENCES:
  - docs/models/outbox-replay.md
*)
EXTENDS Naturals, FiniteSets

CONSTANTS E,          \* event_id space 1..E (the well-formed client spends them in order)
          MaxEpoch,   \* stream_epoch space 1..MaxEpoch of the candidate records
          S,          \* producer_seq space 1..S per epoch (1 = the stream.start)
          MaxAdv,     \* bound on adversarial (arbitrary) committed candidates
          MaxCrash,   \* bound on broker crashes
          MaxProbe,   \* bound on no-write outcomes (replay, Phase A drops, transient B)
          MaxReopen,  \* bound on client epoch bumps (resequencing / re-baseline); shared with StoreLoss
          MaxMint,    \* bound on client stream re-mints (new stream_id at epoch 1); shared with StoreLoss
          MaxReg,     \* bound on registry churn (Retire / Expire / contender stream.start)
          MaxAge,     \* bound on retention aging of tombstoned events
          MaxLoss,    \* bound on client-store losses
          MaxWire     \* bound on copies in flight at once that are not in `lost`

Keys == {1, 2}        \* registry keys (actor.id, host_id, store_label)
Self == 1             \* the modeled producer: every candidate arrives over its transport
Other == 2            \* a contending principal (registry-level only)
Sids == {1, 2}        \* stream_id space
NoKey == 0
Eids == 1..E
Epochs == 1..MaxEpoch
Seqs == 1..S

\* A publish candidate. `sig` is meaningful only for the control event at seq 1
\* (require_signatures off), so data records carry sig = TRUE by construction.
Cands == { c \in [eid: Eids, key: Keys, sid: Sids, epoch: Epochs, seq: Seqs, sig: BOOLEAN] :
           c.seq = 1 \/ c.sig }

\* The producer key: what `NoDuplicateSeq` / `ContiguousSeq` range over.
ProdKeys == [sid: Sids, epoch: Epochs, seq: Seqs]
ProdKey(p) == [sid |-> p.sid, epoch |-> p.epoch, seq |-> p.seq]

VARIABLES
    committedPairs,  \* candidates in the client's outbox (the live store)
    everCommitted,   \* every candidate ever committed (history; survives a store loss)
    wire,            \* published copies in flight, not yet consumed by the broker
    lost,            \* candidates destroyed with the store before a finalized outcome
    inFlightAtLoss,  \* the lost candidates that were on the wire or reserved at the loss
    storeLost,       \* the client has no store / no position until it recovers
    reserved,        \* RESERVED decisions: accepted candidates whose decision is durable
                     \*   but whose stream entry is not yet finalized (§9 reserve/append/finalize)
    streamPairs,     \* accepted candidates durably in the JetStream stream (retention-bounded)
    idxPairs,        \* accepted tombstones in the durable acceptance index
    rejPairs,        \* rejected tombstones (permanent Phase B) in the acceptance index
    indexValid,      \* index consistent (FALSE after crash until rebuilt)
    accEid,          \* per-eid durable consume count (<= 1)
    accKey,          \* per-producer-key durable consume count (<= 1)
    keyOf,           \* registry: sid -> owning key (NoKey = never registered)
    sidState,        \* registry: sid -> "free" | "live" | "retired" | "expired"
    regEpoch,        \* registry cursor: sid -> last_epoch (0 = never registered)
    regSeq,          \* registry cursor: sid -> last_seq
    cSid,            \* client's current stream_id
    cEpoch,          \* client's current stream_epoch
    cSeq,            \* client's last committed producer_seq in cEpoch (0 = none yet)
    nextEid,         \* next event_id the well-formed client will spend
    advCommits,      \* adversarial commits so far
    crashes,         \* broker crashes so far
    probes,          \* no-write outcomes so far
    reopens,         \* client epoch bumps so far
    mints,           \* client stream re-mints so far
    regOps,          \* registry churn so far
    ages,            \* retention age-outs so far
    losses           \* client-store losses so far

vars == <<committedPairs, everCommitted, wire, lost, inFlightAtLoss, storeLost, reserved, streamPairs,
          idxPairs, rejPairs, indexValid, accEid, accKey, keyOf, sidState, regEpoch, regSeq,
          cSid, cEpoch, cSeq, nextEid, advCommits, crashes, probes, reopens, mints, regOps,
          ages, losses>>

\* Everything except `probes`: what a no-write outcome that involves no wire copy
\* (the credential-only reopen attempt) leaves untouched.
NoWrite == UNCHANGED <<committedPairs, everCommitted, wire, lost, inFlightAtLoss, storeLost,
                       reserved, streamPairs, idxPairs, rejPairs, indexValid, accEid, accKey, keyOf,
                       sidState, regEpoch, regSeq, cSid, cEpoch, cSeq, nextEid, advCommits,
                       crashes, reopens, mints, regOps, ages, losses>>

\* Everything except `probes` and `wire`: a no-write outcome that answers a wire
\* copy (the copy leaves the wire; nothing else moves).
NoWriteAnswered == UNCHANGED <<committedPairs, everCommitted, lost, inFlightAtLoss, storeLost,
                               reserved, streamPairs, idxPairs, rejPairs, indexValid, accEid, accKey,
                               keyOf, sidState, regEpoch, regSeq, cSid, cEpoch, cSeq, nextEid,
                               advCommits, crashes, reopens, mints, regOps, ages, losses>>

\* CONSUMED means finalized: an accepted tombstone or a rejected one. A record
\* that is reserved — or reserved and appended, awaiting its finalization — has
\* consumed nothing yet (§9 reserve/append/finalize): its eid, its position and
\* the registry move only at `IndexCommit` / the barrier's finalization.
Consumed == idxPairs \cup rejPairs
ConsumedEids == { p.eid : p \in Consumed }
ConsumedKeys == { ProdKey(p) : p \in Consumed }
Pending == streamPairs \ idxPairs
MaxOf(N) == CHOOSE m \in N : \A x \in N : x <= m

\* --- The registry decision for a signed stream.start from key k on sid s at
\* --- epoch e (§3 forward/reverse uniqueness, §10.2 epoch transition).
HasOtherLive(k, s) == \E t \in Sids : t # s /\ keyOf[t] = k /\ sidState[t] = "live"

StartVerdict(k, s, e) ==
    IF keyOf[s] \notin {NoKey, k} THEN "stream_id_conflict"     \* bound/reserved to another key: never rebound
    ELSE IF sidState[s] = "retired" THEN "stream_id_conflict"    \* retired is final, even for the owner
    ELSE IF HasOtherLive(k, s) THEN "stream_key_conflict"        \* the key already has a live stream: first writer wins
    ELSE IF e = regEpoch[s] + 1 THEN "open"                      \* the only legal step (binds a free sid at epoch 1)
    ELSE IF e > regEpoch[s] + 1 THEN "epoch_gap"
    ELSE "epoch_stale"

\* --- Phase A binding + exact-next-sequence verdict for a candidate arriving
\* --- over Self's transport. "open" / "next" are the bound, next-sequence
\* --- candidates that proceed to Phase B; every other value writes nothing.
Verdict(p) ==
    IF p.key # Self THEN "principal_mismatch"
    ELSE IF p.seq = 1 THEN
        (IF ~p.sig THEN "sig_missing" ELSE StartVerdict(Self, p.sid, p.epoch))
    ELSE IF ~(keyOf[p.sid] = Self /\ sidState[p.sid] = "live") THEN "stream_unbound"
    ELSE IF p.epoch = regEpoch[p.sid] /\ p.seq = regSeq[p.sid] + 1 THEN "next"
    ELSE IF p.epoch > regEpoch[p.sid]
            \/ (p.epoch = regEpoch[p.sid] /\ p.seq > regSeq[p.sid] + 1) THEN "gap"
    ELSE "stale"

\* A bound, attributable, exact-next-sequence candidate (dedup by eid first).
Bound(p) == p.eid \notin ConsumedEids /\ Verdict(p) \in {"open", "next"}

TypeOK ==
    /\ committedPairs \subseteq Cands
    /\ everCommitted \subseteq Cands
    /\ wire \subseteq Cands
    /\ lost \subseteq Cands
    /\ inFlightAtLoss \subseteq Cands
    /\ storeLost \in BOOLEAN
    /\ reserved \subseteq Cands
    /\ Cardinality(reserved) <= 1          \* the single writer reserves one decision at a time
    /\ streamPairs \subseteq Cands
    /\ idxPairs \subseteq Cands
    /\ rejPairs \subseteq Cands
    /\ indexValid \in BOOLEAN
    /\ accEid \in [Eids -> 0..2]
    /\ accKey \in [ProdKeys -> 0..2]
    /\ keyOf \in [Sids -> {NoKey} \cup Keys]
    /\ sidState \in [Sids -> {"free", "live", "retired", "expired"}]
    /\ regEpoch \in [Sids -> 0..MaxEpoch]
    /\ regSeq \in [Sids -> 0..S]
    /\ \A s \in Sids : (sidState[s] = "free") <=> (keyOf[s] = NoKey)
    /\ cSid \in Sids
    /\ cEpoch \in Epochs
    /\ cSeq \in 0..S
    /\ nextEid \in 1..(E + 1)
    /\ advCommits \in 0..MaxAdv
    /\ crashes \in 0..MaxCrash
    /\ probes \in 0..MaxProbe
    /\ reopens \in 0..MaxReopen
    /\ mints \in 0..MaxMint
    /\ regOps \in 0..MaxReg
    /\ ages \in 0..MaxAge
    /\ losses \in 0..MaxLoss
    /\ Cardinality(wire \ lost) <= MaxWire

Init ==
    /\ committedPairs = {}
    /\ everCommitted = {}
    /\ wire = {}
    /\ reserved = {}
    /\ lost = {}
    /\ inFlightAtLoss = {}
    /\ storeLost = FALSE
    /\ streamPairs = {}
    /\ idxPairs = {}
    /\ rejPairs = {}
    /\ indexValid = TRUE
    /\ accEid = [e \in Eids |-> 0]
    /\ accKey = [k \in ProdKeys |-> 0]
    /\ keyOf = [s \in Sids |-> NoKey]
    /\ sidState = [s \in Sids |-> "free"]
    /\ regEpoch = [s \in Sids |-> 0]
    /\ regSeq = [s \in Sids |-> 0]
    /\ cSid = 1
    /\ cEpoch = 1
    /\ cSeq = 0
    /\ nextEid = 1
    /\ advCommits = 0
    /\ crashes = 0
    /\ probes = 0
    /\ reopens = 0
    /\ mints = 0
    /\ regOps = 0
    /\ ages = 0
    /\ losses = 0

\* --- Client (commit-before-send) ---------------------------------------------

WellFormed(seq) ==
    [eid |-> nextEid, key |-> Self, sid |-> cSid, epoch |-> cEpoch, seq |-> seq, sig |-> TRUE]

\* Commit the signed stream.start that opens the client's current epoch (seq 1).
\* After `RegistryRead` this is the signed re-open at (last_epoch + 1, 1)
\* (§3.3, §17.2.2).
CanCommitStart == ~storeLost /\ cSeq = 0 /\ nextEid <= E
CommitStart ==
    /\ CanCommitStart
    /\ committedPairs' = committedPairs \cup {WellFormed(1)}
    /\ everCommitted' = everCommitted \cup {WellFormed(1)}
    /\ cSeq' = 1
    /\ nextEid' = nextEid + 1
    /\ UNCHANGED <<wire, lost, inFlightAtLoss, storeLost, reserved, streamPairs, idxPairs, rejPairs,
                   indexValid, accEid, accKey, keyOf, sidState, regEpoch, regSeq, cSid, cEpoch,
                   advCommits, crashes, probes, reopens, mints, regOps, ages, losses>>

\* Commit the next well-formed data event of the current epoch (seq >= 2).
CanCommitData == ~storeLost /\ cSeq >= 1 /\ cSeq < S /\ nextEid <= E
CommitData ==
    /\ CanCommitData
    /\ committedPairs' = committedPairs \cup {WellFormed(cSeq + 1)}
    /\ everCommitted' = everCommitted \cup {WellFormed(cSeq + 1)}
    /\ cSeq' = cSeq + 1
    /\ nextEid' = nextEid + 1
    /\ UNCHANGED <<wire, lost, inFlightAtLoss, storeLost, reserved, streamPairs, idxPairs, rejPairs,
                   indexValid, accEid, accKey, keyOf, sidState, regEpoch, regSeq, cSid, cEpoch,
                   advCommits, crashes, probes, reopens, mints, regOps, ages, losses>>

\* Publish a copy of an outbox entry (commit-before-send, §8.2): only an entry
\* the client still holds can be sent, at most one copy of an entry is in flight
\* at a time, and at most `MaxWire` copies that are not in `lost` are in
\* flight at once — the modeled publish window. A copy of a lost entry
\* (`wire \cap lost`) does not occupy the window, so the
\* recovering client can publish its signed opener while the late copy is still
\* in flight. A consumed entry may be re-sent (the client missed the
\* acknowledgement); the index answers it (`ReplayDrop`). Mutation: send from
\* `committedPairs \cup lost` (re-publish a destroyed entry) -> LostNeverResent.
CanSend == ~storeLost /\ Cardinality(wire \ lost) < MaxWire
            /\ \E p \in committedPairs : p \notin wire
Send ==
    /\ CanSend
    /\ \E p \in committedPairs : p \notin wire /\ wire' = wire \cup {p}
    /\ UNCHANGED <<committedPairs, everCommitted, lost, inFlightAtLoss, storeLost, reserved, streamPairs,
                   idxPairs, rejPairs, indexValid, accEid, accKey, keyOf, sidState, regEpoch,
                   regSeq, cSid, cEpoch, cSeq, nextEid, advCommits, crashes, probes, reopens,
                   mints, regOps, ages, losses>>

\* The client prepares a new epoch on its INTACT stream, for resequencing or for
\* the re-baseline after registry expiry (neither cause is required here). The
\* broker decides on the signed stream.start that follows. (Store-loss
\* resume is `StoreLoss` -> `RegistryRead` -> `CommitStart` below; a store loss
\* excludes this action in the same run at MaxReopen = 1.)
CanReopen == ~storeLost /\ reopens < MaxReopen /\ cEpoch < MaxEpoch /\ cSeq >= 1
ClientReopen ==
    /\ CanReopen
    /\ cEpoch' = cEpoch + 1
    /\ cSeq' = 0
    /\ reopens' = reopens + 1
    /\ UNCHANGED <<committedPairs, everCommitted, wire, lost, inFlightAtLoss, storeLost,
                   reserved, streamPairs, idxPairs, rejPairs, indexValid, accEid, accKey, keyOf, sidState,
                   regEpoch, regSeq, cSid, nextEid, advCommits, crashes, probes, mints, regOps,
                   ages, losses>>

\* The client moves to the other stream_id at epoch 1, with an intact store,
\* or — after a store loss — when the registry
\* holds no live own entry at `cSid` (§3.3: "no entry or an expired entry ->
\* mint a new stream_id at epoch 1"; that mandated recovery step is exempt from
\* the mint budget). This ends the store-lost state.
LiveOwn == keyOf[cSid] = Self /\ sidState[cSid] = "live"
CanMint == (storeLost /\ ~LiveOwn) \/ (~storeLost /\ mints < MaxMint /\ cSeq >= 1)
ClientMint ==
    /\ CanMint
    /\ \E s \in Sids \ {cSid} : cSid' = s
    /\ cEpoch' = 1
    /\ cSeq' = 0
    /\ storeLost' = FALSE
    /\ mints' = IF storeLost THEN mints ELSE mints + 1
    /\ UNCHANGED <<committedPairs, everCommitted, wire, lost, inFlightAtLoss, reserved, streamPairs,
                   idxPairs, rejPairs, indexValid, accEid, accKey, keyOf, sidState, regEpoch,
                   regSeq, nextEid, advCommits, crashes, probes, reopens, regOps, ages, losses>>

\* Commit a faulty candidate: a buggy or adversarial producer. The fault is the
\* record the well-formed client would send next with one field changed — a
\* repeated or mismatched eid, a foreign principal, another stream, another
\* epoch or another seq — or an unsigned control event at seq 1. A destroyed
\* entry is not committed again, so `lost` is excluded.
Base == WellFormed(cSeq + 1)
Faults ==
    ({[Base EXCEPT !.eid = x] : x \in Eids}
     \cup {[Base EXCEPT !.key = Other]}
     \cup {[Base EXCEPT !.sid = s] : s \in Sids}
     \cup {[Base EXCEPT !.epoch = e] : e \in Epochs}
     \cup {[Base EXCEPT !.seq = n] : n \in Seqs}
     \cup {[Base EXCEPT !.seq = 1, !.sig = FALSE]})
    \ ({Base} \cup lost)
CanAdv == ~storeLost /\ advCommits < MaxAdv /\ nextEid <= E /\ cSeq < S
            /\ \E m \in Faults : m \notin committedPairs
CommitAdversarial ==
    /\ CanAdv
    /\ \E m \in Faults : m \notin committedPairs
                         /\ committedPairs' = committedPairs \cup {m}
                         /\ everCommitted' = everCommitted \cup {m}
    /\ advCommits' = advCommits + 1
    /\ UNCHANGED <<wire, lost, inFlightAtLoss, storeLost, reserved, streamPairs, idxPairs, rejPairs,
                   indexValid, accEid, accKey, keyOf, sidState, regEpoch, regSeq, cSid, cEpoch,
                   cSeq, nextEid, crashes, probes, reopens, mints, regOps, ages, losses>>

\* --- Client-store loss and authenticated recovery (§3.3, §8.2, §17.2.2) --------

\* Outbox entries with no finalized broker outcome.
Unaccepted == committedPairs \ Consumed

\* The client store is destroyed (the private key and the transport credential
\* survive). Every `Unaccepted` entry is LOST — recorded in `lost`, never
\* re-published; the outbox is gone; the WIRE AND THE RESERVATION ARE INTACT, so
\* an entry on the wire or reserved (`inFlightAtLoss`) may still be accepted;
\* every consumed entry stays consumed; the client has no position until it
\* recovers. The client's next id moves past the id of every entry newly recorded
\* as lost (an adversarial fault shares or borrows an id without spending it, so
\* the bump keeps a lost record from being created again). Mutations: keep
\* `committedPairs` (a stale copy re-publishes a lost entry) or keep `nextEid`
\* (a later commit re-creates a lost record and re-publishes it) ->
\* LostNeverResent; drop the `lost'` record -> NoSilentLoss; forget
\* `inFlightAtLoss` -> LateAcceptOnlyIfInFlight; skip `losses' + 1` ->
\* AccountedLoss; also reset `accEid`, or clear the wire (the transport is not
\* the store) -> AcceptedSurviveStoreLoss.
CanStoreLoss == losses < MaxLoss /\ reopens < MaxReopen /\ mints < MaxMint /\ ~storeLost
                /\ Unaccepted # {}
StoreLoss ==
    /\ CanStoreLoss
    /\ lost' = lost \cup Unaccepted
    /\ inFlightAtLoss' = inFlightAtLoss \cup (Unaccepted \cap (wire \cup reserved))
    /\ committedPairs' = {}
    /\ storeLost' = TRUE
    /\ losses' = losses + 1
    /\ reopens' = reopens + 1
    /\ mints' = mints + 1
    /\ nextEid' = MaxOf({nextEid} \cup { p.eid + 1 : p \in Unaccepted })
    /\ UNCHANGED <<everCommitted, wire, reserved, streamPairs, idxPairs, rejPairs, indexValid, accEid,
                   accKey, keyOf, sidState, regEpoch, regSeq, cSid, cEpoch, cSeq, advCommits,
                   crashes, probes, regOps, ages>>

\* The authenticated registry read over the transport credential WRITES NOTHING.
\* The model reads `regEpoch` of the client's live stream, and the client positions
\* itself to re-open the same stream_id at (last_epoch + 1, 1) with a signed
\* stream.start (then `CommitStart`). With no live own entry at `cSid`,
\* `ClientMint` applies instead. Mutation: let the read advance `regEpoch` (an epoch
\* transition on a credential alone) -> EpochAdvanceRequiresKey.
CanRegistryRead == storeLost /\ LiveOwn /\ regEpoch[cSid] + 1 \in Epochs
RegistryRead ==
    /\ CanRegistryRead
    /\ cEpoch' = regEpoch[cSid] + 1
    /\ cSeq' = 0
    /\ storeLost' = FALSE
    /\ UNCHANGED <<committedPairs, everCommitted, wire, lost, inFlightAtLoss, reserved, streamPairs,
                   idxPairs, rejPairs, indexValid, accEid, accKey, keyOf, sidState, regEpoch,
                   regSeq, cSid, nextEid, advCommits, crashes, probes, reopens, mints, regOps,
                   ages, losses>>

\* A holder of the transport credential ALONE (no private key) presents an
\* UNSIGNED stream.start at (last_epoch + 1, 1) in the recovery window. It is
\* `sig_missing`: a Phase A failure that writes nothing and advances nothing
\* (§17.2.2).
Forged == [eid |-> nextEid, key |-> Self, sid |-> cSid, epoch |-> regEpoch[cSid] + 1,
           seq |-> 1, sig |-> FALSE]
CanForge == storeLost /\ probes < MaxProbe /\ nextEid <= E /\ regEpoch[cSid] + 1 \in Epochs
CredentialOnlyReopen ==
    /\ CanForge
    /\ Verdict(Forged) = "sig_missing"
    /\ probes' = probes + 1
    /\ NoWrite

\* --- Broker admission (Phase B outcomes of a bound next-sequence wire copy) ---

\* The registry mutation shared by acceptance and permanent rejection: the
\* cursor moves to the candidate's position (exactly one step by construction of
\* `Bound`), a stream.start binds / opens the stream, and the eid and producer
\* key are consumed.
Admit(p) ==
    /\ regEpoch' = [regEpoch EXCEPT ![p.sid] = p.epoch]
    /\ regSeq' = [regSeq EXCEPT ![p.sid] = p.seq]
    /\ keyOf' = IF p.seq = 1 THEN [keyOf EXCEPT ![p.sid] = Self] ELSE keyOf
    /\ sidState' = IF p.seq = 1 THEN [sidState EXCEPT ![p.sid] = "live"] ELSE sidState
    /\ accEid' = [accEid EXCEPT ![p.eid] = @ + 1]
    /\ accKey' = [accKey EXCEPT ![ProdKey(p)] = @ + 1]

CanAdmit == indexValid /\ \E p \in wire : Bound(p)

\* RESERVE (§9 reserve/append/finalize): the single writer makes the decision
\* for a bound, exact-next wire copy DURABLE — the reservation row — gated on a
\* consistent index. The copy leaves the wire; nothing else is consumed yet: the
\* cursor, the eid and the producer key move only at finalization, so a
\* reservation whose record never reaches the log can be discarded with nothing
\* to undo. One reservation at a time: the responder serves one request from
\* reservation to finalization. Mutation: reserve from `wire \cup lost` (a copy
\* that was never sent) -> LateAcceptOnlyIfInFlight.
Reserve ==
    /\ indexValid
    /\ reserved = {}
    /\ \E p \in wire :
          /\ Bound(p)
          /\ reserved' = {p}
          /\ wire' = wire \ {p}
    /\ UNCHANGED <<committedPairs, everCommitted, lost, inFlightAtLoss, storeLost, streamPairs,
                   idxPairs, rejPairs, indexValid, accEid, accKey, keyOf, sidState, regEpoch,
                   regSeq, cSid, cEpoch, cSeq, nextEid, advCommits, crashes, probes, reopens,
                   mints, regOps, ages, losses>>

\* APPEND: the reserved candidate is durably appended to the stream at its
\* reserved position, gated on a consistent index. Mutation: append without a
\* reservation -> StreamImpliesReservedOrIndexed.
StreamAccept ==
    /\ indexValid
    /\ \E p \in reserved :
          /\ p \notin streamPairs
          /\ streamPairs' = streamPairs \cup {p}
    /\ UNCHANGED <<committedPairs, everCommitted, wire, lost, inFlightAtLoss, storeLost, reserved,
                   idxPairs, rejPairs, indexValid, accEid, accKey, keyOf, sidState, regEpoch,
                   regSeq, cSid, cEpoch, cSeq, nextEid, advCommits, crashes, probes, reopens,
                   mints, regOps, ages, losses>>

\* FINALIZE: the reservation of a record that is in the stream becomes the
\* tombstone, the cursor moves onto it and the eid / producer key are consumed —
\* one transaction (`Admit`) — and the reservation is released. Mutation:
\* finalize a reservation whose record is NOT in the stream (no discard branch)
\* -> FinalizeFromReservation.
IndexCommit ==
    /\ indexValid
    /\ \E p \in (reserved \cap streamPairs) :
          /\ Admit(p)
          /\ idxPairs' = idxPairs \cup {p}
          /\ reserved' = reserved \ {p}
    /\ UNCHANGED <<committedPairs, everCommitted, wire, lost, inFlightAtLoss, storeLost,
                   streamPairs, rejPairs, indexValid, cSid, cEpoch, cSeq, nextEid, advCommits,
                   crashes, probes, reopens, mints, regOps, ages, losses>>

\* A PERMANENT Phase B rejection (payload schema, allowed types per kind, closed
\* context, size, delegation grant) of the exact-next bound candidate: a
\* rejected tombstone is recorded in the index and the cursor moves onto its
\* position, so the stream does not wedge on an entry the client cannot
\* re-sign. Nothing enters the stream; the copy leaves the wire. For a
\* stream.start this includes the opener of an ALREADY-REGISTERED stream (a
\* live entry, or an expired reservation reactivated by its key): the epoch
\* opens at the tombstone and data continues at (last_epoch + 1, 2). It
\* EXCLUDES a first registration — see RejectFirstRegistration (§9:
\* registration is an effect of admission).
FirstRegistration(p) == p.seq = 1 /\ sidState[p.sid] = "free"
RejectPermanent ==
    /\ reserved = {}
    /\ indexValid
    /\ \E p \in wire :
          /\ Bound(p)
          /\ ~FirstRegistration(p)
          /\ Admit(p)
          /\ rejPairs' = rejPairs \cup {p}
          /\ wire' = wire \ {p}
    /\ UNCHANGED <<committedPairs, everCommitted, lost, inFlightAtLoss, storeLost, reserved, streamPairs,
                   idxPairs, indexValid, cSid, cEpoch, cSeq, nextEid, advCommits, crashes,
                   probes, reopens, mints, regOps, ages, losses>>

\* A PERMANENT Phase B rejection of a FIRST registration — the stream.start of
\* a sid the registry has never seen (no live entry, no reservation) — binds
\* nothing and advances nothing: no tombstone, and the key stays free. The
\* corrected re-send of §9 is not modeled; the opener stays in the outbox.
\* Mutation: drop `~FirstRegistration(p)` from RejectPermanent -> a rejected
\* tombstone binds a free sid, violating FirstRegistrationNeverTombstoned.
RejectFirstRegistration ==
    /\ reserved = {}
    /\ probes < MaxProbe
    /\ \E p \in wire : Bound(p) /\ FirstRegistration(p) /\ wire' = wire \ {p}
    /\ probes' = probes + 1
    /\ NoWriteAnswered

\* A TRANSIENT Phase B outcome (outbox_full upstream, fence recovery pending):
\* nothing is recorded; the copy is answered and the client can send it again.
RejectTransient ==
    /\ reserved = {}
    /\ probes < MaxProbe
    /\ \E p \in wire : Bound(p) /\ wire' = wire \ {p}
    /\ probes' = probes + 1
    /\ NoWriteAnswered

\* --- No-write outcomes: replay dedup and Phase A failures --------------------

\* Replay of an already-consumed event_id (accepted and still in the stream,
\* aged out and only in the index, or a rejected tombstone): the index answers
\* with the recorded outcome; nothing is re-admitted.
ReplayDrop ==
    /\ probes < MaxProbe
    /\ \E p \in wire : p.eid \in ConsumedEids /\ wire' = wire \ {p}
    /\ probes' = probes + 1
    /\ NoWriteAnswered

\* A Phase A (binding) failure with a verdict in R: writes nothing, advances
\* nothing; the copy is answered. For the mutations of `Verdict` and
\* `StartVerdict`, see the table in docs/models/outbox-replay.md.
DropOn(R) ==
    /\ probes < MaxProbe
    /\ \E p \in wire : p.eid \notin ConsumedEids /\ Verdict(p) \in R /\ wire' = wire \ {p}
    /\ probes' = probes + 1
    /\ NoWriteAnswered

PrincipalMismatchDrop == DropOn({"principal_mismatch"})   \* envelope actor # transport principal
UnsignedControlDrop == DropOn({"sig_missing"})            \* control event without its required signature
UnboundStreamDrop == DropOn({"stream_unbound"})           \* data on a stream not live-registered to the principal
KeyConflictDrop == DropOn({"stream_key_conflict"})        \* forward key already bound to another live sid
IdConflictDrop == DropOn({"stream_id_conflict"})          \* sid bound/reserved to another key, or retired
GapDrop == DropOn({"gap", "epoch_gap"})                   \* beyond the next position (seq gap or epoch +2)
StaleSeqDrop == DropOn({"stale", "epoch_stale"})          \* at or below the cursor: consumed seq, old epoch — the fenced late copy

\* --- Retention and crash recovery ------------------------------------------

\* Retention: an event whose tombstone is durable ages out of the stream. Its
\* index tombstone persists (the index outlives the stream, §10.3).
CanAgeOut == ages < MaxAge /\ (streamPairs \cap idxPairs) # {}
AgeOut ==
    /\ ages < MaxAge
    /\ \E p \in (streamPairs \cap idxPairs) : streamPairs' = streamPairs \ {p}
    /\ ages' = ages + 1
    /\ UNCHANGED <<committedPairs, everCommitted, wire, lost, inFlightAtLoss, storeLost, reserved,
                   idxPairs, rejPairs, indexValid, accEid, accKey, keyOf, sidState, regEpoch,
                   regSeq, cSid, cEpoch, cSeq, nextEid, advCommits, crashes, probes, reopens,
                   mints, regOps, losses>>

\* Broker crash: the acceptance index is marked in-doubt (pending writes may not
\* be durable). The registry cursor is durable and survives. Reserve, StreamAccept,
\* IndexCommit and RejectPermanent wait for `indexValid`; the barrier of the
\* protocol is wider (§9). Copies in the transport are
\* delivered after the restart.
BrokerCrash ==
    /\ crashes < MaxCrash
    /\ crashes' = crashes + 1
    /\ indexValid' = FALSE
    /\ UNCHANGED <<committedPairs, everCommitted, wire, lost, inFlightAtLoss, storeLost,
                   reserved, streamPairs, idxPairs, rejPairs, accEid, accKey, keyOf, sidState, regEpoch,
                   regSeq, cSid, cEpoch, cSeq, nextEid, advCommits, probes, reopens, mints,
                   regOps, ages, losses>>

\* Recovery — the rebuild barrier (§9; REFERENCE.md §9.2 step 7): a reservation whose record IS in
\* the stream is finalized exactly as `IndexCommit` would have, FROM THE RECORDED
\* DECISION (never re-judged); a reservation whose record never reached the log
\* is DISCARDED — nothing was consumed, so nothing is undone (the client's retry
\* is a fresh admission). Then admission resumes. Mutation: finalize the
\* unlanded reservation too -> FinalizeFromReservation; discard by consuming ->
\* DiscardConsumesNothing.
RebuildIndex ==
    /\ ~indexValid
    /\ IF reserved \cap streamPairs # {}
         THEN \E p \in (reserved \cap streamPairs) :
                 /\ Admit(p)
                 /\ idxPairs' = idxPairs \cup {p}
         ELSE UNCHANGED <<idxPairs, accEid, accKey, keyOf, sidState, regEpoch, regSeq>>
    /\ reserved' = {}
    /\ indexValid' = TRUE
    /\ UNCHANGED <<committedPairs, everCommitted, wire, lost, inFlightAtLoss, storeLost,
                   streamPairs, rejPairs, cSid, cEpoch, cSeq, nextEid, advCommits, crashes,
                   probes, reopens, mints, regOps, ages, losses>>

\* --- Registry lifecycle (§3) -------------------------------------------------

\* A signed stream.end {retire: true} from the owner (or an authority): the
\* reservation becomes final. Not even the owning key may reopen this sid.
CanRetire == regOps < MaxReg /\ \E s \in Sids : keyOf[s] = Self /\ sidState[s] = "live"
Retire ==
    /\ reserved = {}
    /\ regOps < MaxReg
    /\ \E s \in Sids : keyOf[s] = Self /\ sidState[s] = "live"
                      /\ sidState' = [sidState EXCEPT ![s] = "retired"]
    /\ regOps' = regOps + 1
    /\ UNCHANGED <<committedPairs, everCommitted, wire, lost, inFlightAtLoss, storeLost,
                   reserved, streamPairs, idxPairs, rejPairs, indexValid, accEid, accKey, keyOf, regEpoch,
                   regSeq, cSid, cEpoch, cSeq, nextEid, advCommits, crashes, probes, reopens,
                   mints, ages, losses>>

\* Silence past retention: the live entry becomes an `expired` reservation that
\* keeps its key and epoch floor. The same key may reactivate it at
\* (last_epoch + 1, 1) — through the ordinary admission of a stream.start.
CanExpire == CanRetire
Expire ==
    /\ reserved = {}
    /\ regOps < MaxReg
    /\ \E s \in Sids : keyOf[s] = Self /\ sidState[s] = "live"
                      /\ sidState' = [sidState EXCEPT ![s] = "expired"]
    /\ regOps' = regOps + 1
    /\ UNCHANGED <<committedPairs, everCommitted, wire, lost, inFlightAtLoss, storeLost,
                   reserved, streamPairs, idxPairs, rejPairs, indexValid, accEid, accKey, keyOf, regEpoch,
                   regSeq, cSid, cEpoch, cSeq, nextEid, advCommits, crashes, probes, reopens,
                   mints, ages, losses>>

\* The contending principal registers a stream at the sid's next legal epoch.
\* The same `StartVerdict` decides: a free sid binds at 1; anything bound or
\* reserved to Self (or retired) is a conflict and changes nothing.
CanContend == regOps < MaxReg
              /\ \E s \in Sids : regEpoch[s] + 1 \in Epochs
                                 /\ StartVerdict(Other, s, regEpoch[s] + 1) = "open"
ContenderStart ==
    /\ reserved = {}
    /\ regOps < MaxReg
    /\ \E s \in Sids :
          /\ regEpoch[s] + 1 \in Epochs
          /\ StartVerdict(Other, s, regEpoch[s] + 1) = "open"
          /\ keyOf' = [keyOf EXCEPT ![s] = Other]
          /\ sidState' = [sidState EXCEPT ![s] = "live"]
          /\ regEpoch' = [regEpoch EXCEPT ![s] = @ + 1]
          /\ regSeq' = [regSeq EXCEPT ![s] = 1]
    /\ regOps' = regOps + 1
    /\ UNCHANGED <<committedPairs, everCommitted, wire, lost, inFlightAtLoss, storeLost,
                   reserved, streamPairs, idxPairs, rejPairs, indexValid, accEid, accKey, cSid, cEpoch,
                   cSeq, nextEid, advCommits, crashes, probes, reopens, mints, ages, losses>>

\* --- Next ----------------------------------------------------------------------

\* A permissive test for the no-write outcomes that answer a copy: a bound copy
\* has none while a reservation is open.
CanProbe == probes < MaxProbe /\ wire # {}

Enabled_Any ==
    \/ CanCommitStart
    \/ CanCommitData
    \/ CanSend
    \/ CanReopen
    \/ CanMint
    \/ CanAdv
    \/ CanStoreLoss
    \/ CanRegistryRead
    \/ CanForge
    \/ CanAdmit
    \/ Pending # {}
    \/ CanProbe
    \/ (indexValid /\ reserved # {})        \* a reservation to append or finalize
    \/ CanAgeOut
    \/ crashes < MaxCrash
    \/ ~indexValid
    \/ CanRetire
    \/ CanExpire
    \/ CanContend

Done == ~Enabled_Any /\ UNCHANGED vars

Next ==
    \/ CommitStart
    \/ CommitData
    \/ Send
    \/ ClientReopen
    \/ ClientMint
    \/ CommitAdversarial
    \/ StoreLoss
    \/ RegistryRead
    \/ CredentialOnlyReopen
    \/ Reserve
    \/ StreamAccept
    \/ IndexCommit
    \/ RejectPermanent
    \/ RejectFirstRegistration
    \/ RejectTransient
    \/ ReplayDrop
    \/ PrincipalMismatchDrop
    \/ UnsignedControlDrop
    \/ UnboundStreamDrop
    \/ KeyConflictDrop
    \/ IdConflictDrop
    \/ GapDrop
    \/ StaleSeqDrop
    \/ AgeOut
    \/ BrokerCrash
    \/ RebuildIndex
    \/ Retire
    \/ Expire
    \/ ContenderStart
    \/ Done

Spec == Init /\ [][Next]_vars

\* --- Invariants -------------------------------------------------------------

\* Nothing is admitted (accepted or tombstoned) that was not committed first —
\* ranging over the outbox HISTORY, since a store loss destroys the live outbox
\* while the broker keeps what it consumed.
CommitBeforeAccept ==
    /\ streamPairs \subseteq everCommitted
    /\ idxPairs \subseteq everCommitted
    /\ rejPairs \subseteq everCommitted

\* Each event_id is durably consumed at most once — across the non-atomic index
\* window, crash/rebuild, aging, replay, and rejected tombstones.
\* Mutation: drop `p.eid \notin ConsumedEids` from `Bound` -> a replay re-accepts.
NoDuplicateEid == \A e \in Eids : accEid[e] <= 1

\* Every stream entry is either still reserved (appended, awaiting
\* finalization) or finalized (§9).
\* Mutation: append without a reservation.
StreamImpliesReservedOrIndexed == streamPairs \subseteq (reserved \cup idxPairs)

\* Nothing is both reserved and in the accepted index.
ReservedNotIndexed == reserved \cap idxPairs = {}

\* Each producer key (sid, epoch, seq) is durably consumed at most once (rejects
\* a repeated seq carried by a new event_id, and a re-consume of a tombstoned
\* position). Mutation: let RejectPermanent skip the cursor advance -> the next
\* eid at the same position is consumed again.
NoDuplicateSeq == \A k \in ProdKeys : accKey[k] <= 1

\* Per stream and epoch the consumed positions form a contiguous prefix from the
\* stream.start at seq 1, and epochs form a contiguous prefix from 1: no silent
\* gap, and no epoch without its opening stream.start.
ContiguousSeq ==
    \A p \in Consumed :
        /\ p.seq > 1 => [sid |-> p.sid, epoch |-> p.epoch, seq |-> p.seq - 1] \in ConsumedKeys
        /\ p.epoch > 1 => [sid |-> p.sid, epoch |-> p.epoch - 1, seq |-> 1] \in ConsumedKeys

\* The index only ever holds committed events (it is authoritative, not invented).
IdxWithinStreamOrAged == idxPairs \subseteq everCommitted /\ rejPairs \subseteq everCommitted

\* A control event (the stream.start at seq 1) is never admitted — accepted OR
\* tombstoned — without its required signature: the signature check is Phase A.
\* Mutation: drop the `~p.sig` branch of `Verdict` -> an unsigned start opens an epoch.
NoUnsignedControl == \A p \in Consumed : p.seq = 1 => p.sig

\* Nothing is admitted whose envelope principal differs from the transport
\* principal. Mutation: drop the `p.key # Self` branch of `Verdict`.
NoForeignPrincipal == \A p \in Consumed : p.key = Self

\* Everything consumed sits on a stream registered to the admitting principal.
\* Mutation: drop the `stream_unbound` branch of `Verdict` -> data lands on the
\* contender's stream (or on nothing).
ConsumedOnOwnStream == \A p \in Consumed : keyOf[p.sid] = Self

\* A key binds at most one live stream (forward key: first writer wins).
\* Mutation: drop the `HasOtherLive` branch of `StartVerdict` -> a second live sid.
KeyBindsOneLive ==
    \A s, t \in Sids :
        (s # t /\ sidState[s] = "live" /\ sidState[t] = "live") => keyOf[s] # keyOf[t]

\* STORE LOSS: a lost entry is consumed afterwards ONLY if it was on the wire or
\* reserved at the moment of loss. `inFlightAtLoss` is itself a subset
\* of `lost`. Mutations: let Reserve draw from `wire \cup lost` (accept a
\* copy that was never sent); let StoreLoss forget which entries were in flight.
LateAcceptOnlyIfInFlight ==
    /\ (lost \cap Consumed) \subseteq inFlightAtLoss
    /\ inFlightAtLoss \subseteq lost

\* STORE LOSS: no silent loss. Every entry ever committed is still in the outbox,
\* durably consumed by the broker (including a late survivor), or explicitly
\* recorded as lost with the store; an entry never just
\* disappears. Mutation: let StoreLoss destroy the outbox without recording
\* `lost`.
NoSilentLoss == everCommitted \subseteq committedPairs \cup lost \cup Consumed

\* AUTHENTICATED RECOVERY: every epoch the registry records for a stream the
\* producer owns has a consumed stream.start with sig = TRUE. Mutation: let RegistryRead
\* advance `regEpoch` -> an epoch with no signed opener.
EpochAdvanceRequiresKey ==
    \A s \in Sids : keyOf[s] = Self =>
        \A e \in 1..regEpoch[s] :
            \E p \in Consumed : p.sid = s /\ p.epoch = e /\ p.seq = 1 /\ p.sig

\* The registry cursor of every stream Self owns points at a durably consumed
\* position: the cursor never runs ahead of the index. Mutation: let a Phase A
\* drop advance `regSeq`.
CursorIsRecorded ==
    \A s \in Sids : keyOf[s] = Self =>
        [sid |-> s, epoch |-> regEpoch[s], seq |-> regSeq[s]] \in ConsumedKeys

\* --- Action properties -------------------------------------------------------

Pos(p) == [epoch |-> p.epoch, seq |-> p.seq]
NextPos(s) == { [epoch |-> regEpoch[s], seq |-> regSeq[s] + 1],
                [epoch |-> regEpoch[s] + 1, seq |-> 1] }

\* While the index is in-doubt, no record is appended and no rejected tombstone is
\* written. Mutation: drop the `indexValid` guard on StreamAccept.
NoAcceptWhileIndexInvalid ==
    [][ ((streamPairs' \ streamPairs) # {} \/ (rejPairs' \ rejPairs) # {}) => indexValid ]_vars

\* THE OPENER IS THE FENCE (§3.3): nothing is newly consumed — accepted or
\* tombstoned — at an epoch below the stream's registry epoch. Before the recovery
\* opener is consumed, a late copy at the current epoch may land. It
\* precedes `EpochMonotone` in the .cfg so TLC reports it first. Mutations:
\* accept a stale-epoch copy at the right seq (the `Verdict` "next" relaxation);
\* or let `Reserve` also take a copy that was in flight at the loss and is at an
\* epoch below the cursor.
OpenerFencesOldEpoch ==
    [][ \A p \in (idxPairs' \ idxPairs) \cup (rejPairs' \ rejPairs) :
          p.epoch >= regEpoch[p.sid] ]_vars

\* A stream's epoch never decreases — the cursor-side face of the same
\* stale-epoch guard. Mutation: relax `p.epoch = regEpoch[p.sid]` to `<=` in the
\* "next" branch of `Verdict` -> a stale-epoch data event at the right seq is
\* admitted and the cursor moves backwards.
EpochMonotone == [][ \A s \in Sids : regEpoch'[s] >= regEpoch[s] ]_vars

\* (last_epoch + 1, 1) is the only legal epoch step. Mutation: relax
\* `e = regEpoch[s] + 1` in `StartVerdict` to `e >= regEpoch[s] + 1` -> a +2 start opens.
OneEpochStep == [][ \A s \in Sids : regEpoch'[s] \in {regEpoch[s], regEpoch[s] + 1} ]_vars

\* A no-write outcome — a Phase A failure, the replay dedup answer, a transient
\* Phase B outcome, or the credential-only reopen attempt — leaves the cursor,
\* the registry, the stream and the index untouched. Mutation: let `DropOn`
\* advance `regSeq` (a Phase A failure that consumes a sequence number).
PhaseANeverAdvances ==
    [][ probes' > probes =>
          UNCHANGED <<regEpoch, regSeq, keyOf, sidState, reserved, streamPairs, idxPairs, rejPairs>> ]_vars

\* Acceptance consumes exactly the next position and moves the cursor onto it.
AcceptAdvancesOne ==
    [][ \A p \in (idxPairs' \ idxPairs) :
          /\ Pos(p) \in NextPos(p.sid)
          /\ regEpoch'[p.sid] = p.epoch
          /\ regSeq'[p.sid] = p.seq ]_vars

\* AN ACCEPTED TOMBSTONE ALWAYS COMES FROM A RESERVATION WHOSE RECORD IS IN THE
\* STREAM (§9 reserve/append/finalize). Mutation: let RebuildIndex finalize the
\* unlanded reservation too.
FinalizeFromReservation ==
    [][ \A p \in (idxPairs' \ idxPairs) : p \in (reserved \cap streamPairs) ]_vars

\* A DISCARDED RESERVATION CONSUMES NOTHING: when the barrier releases a
\* reservation without finalizing it, the cursor, the eids and the producer keys
\* are exactly as before (§9).
\* Mutation: let the discard branch consume the position anyway.
DiscardConsumesNothing ==
    [][ (reserved # {} /\ reserved' = {} /\ idxPairs' = idxPairs) =>
          UNCHANGED <<accEid, accKey, regEpoch, regSeq, keyOf, sidState>> ]_vars

\* A permanent Phase B rejection tombstones a next legal position and moves
\* the cursor onto it. Mutation: replace
\* `Admit(p)` in RejectPermanent by a tombstone-only write.
PermanentRejectAdvancesOne ==
    [][ \A p \in (rejPairs' \ rejPairs) :
          /\ Pos(p) \in NextPos(p.sid)
          /\ regEpoch'[p.sid] = p.epoch
          /\ regSeq'[p.sid] = p.seq ]_vars

\* A rejected tombstone never registers a stream: an opener is tombstoned as
\* rejected only when its stream was already registered in the pre-state (§9).
\* Mutation: drop `~FirstRegistration(p)` from RejectPermanent.
FirstRegistrationNeverTombstoned ==
    [][ \A p \in (rejPairs' \ rejPairs) : p.seq = 1 => sidState[p.sid] # "free" ]_vars

\* Whatever is admitted lands on a stream that is live and Self's after the
\* step, and a data event required the stream to be live before it.
AdmittedOnOwnLiveStream ==
    [][ \A p \in (idxPairs' \ idxPairs) \cup (rejPairs' \ rejPairs) :
          /\ keyOf'[p.sid] = Self
          /\ sidState'[p.sid] = "live"
          /\ (p.seq > 1 => sidState[p.sid] = "live") ]_vars

\* A stream id binds at most one key, ever — never rebound, live, expired, or
\* retired. Mutation: drop the `keyOf[s] \notin {NoKey, k}` branch of `StartVerdict`.
SidNeverRebound == [][ \A s \in Sids : keyOf[s] # NoKey => keyOf'[s] = keyOf[s] ]_vars

\* Retirement is final. Mutation: drop the `retired` branch of `StartVerdict`.
RetiredIsFinal == [][ \A s \in Sids : sidState[s] = "retired" => sidState'[s] = "retired" ]_vars

\* STORE LOSS: after a loss, no lost entry is ever re-published by the client —
\* only one already on the wire or reserved can still be accepted. Every copy that
\* enters the wire comes from the live outbox, never from `lost`. Mutation: let
\* Send draw from `committedPairs \cup lost`; also reached by a StoreLoss that
\* keeps `committedPairs` (the destroyed entries are re-published from a stale
\* copy of the store).
LostNeverResent == [][ \A p \in (wire' \ wire) : p \notin lost ]_vars

\* STORE LOSS is an explicit, accounted loss: an entry leaves the outbox only
\* because the broker consumed it or because a store-loss event destroyed it,
\* every newly lost entry is attributed to exactly such an event (the loss
\* counter moves with it), and a lost entry stays lost. Mutation: let StoreLoss
\* skip `losses' = losses + 1` (an unattributed loss).
AccountedLoss ==
    [][ /\ (committedPairs \ committedPairs') \subseteq Consumed \cup lost'
        /\ lost \subseteq lost'
        /\ ((lost' \ lost) # {} => losses' = losses + 1) ]_vars

\* CONSUMED RECORDS SURVIVE STORE LOSS: nothing the broker consumed is ever
\* un-consumed, and a store-loss
\* step leaves the broker's stream, index, consume counts and registry — and
\* the wire — exactly as they were. Mutation: let StoreLoss also reset `accEid`.
AcceptedSurviveStoreLoss ==
    [][ /\ Consumed \subseteq Consumed'
        /\ ((storeLost' /\ ~storeLost) =>
               UNCHANGED <<reserved, streamPairs, idxPairs, rejPairs, accEid, accKey, keyOf, sidState,
                           regEpoch, regSeq, wire>>) ]_vars

\* spec-internal: comments only; no action, invariant or bound changes.
===============================================================================

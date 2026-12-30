------------------------------- MODULE Ingress -------------------------------
(*
Trenza external-events ingress bridge (PROTOCOL.md §7.2 ingress-only
profile, §9 two-phase admission, §10 dedup, §15.3 CloudEvents lifting, the
mapping horizon and the four crash points).

An at-least-once external SOURCE delivers CloudEvents to a BRIDGE. The bridge is
a durable `service` producer that owns an outbox (§8): it makes AT MOST ONE source
admission per mapping row and answers the source idempotently. The model is the abstract admission state machine, NOT the HTTP transport.

The unit of dedup is the source-scoped key `(source, id)` (a CloudEvents
`source`+`id`). Every arrival is a non-empty batch of candidates `[key, digest]`.
The abstract `digest` stands for the `admitted_digest`, the hash of the
RETRY-IDENTITY PROJECTION, which excludes every bridge-allocated or receive-time
field (`event_id`, `producer_seq`, ingest timestamps). `digest = 0` is the invalid
marker (a candidate that fails whole-batch prevalidation). Two candidates sharing
a key:

  - same digest  -> EXACT RETRY (in horizon): idempotent, re-answered with the
    SAME event_id AND the ORIGINAL response evidence (`qat`, the admission's
    `queued_at`) read from the durable mapping row — never recomputed from the
    current clock. Because the digest is computable from the candidate alone,
    classification is INDEPENDENT of the outbox: a retry that arrives AFTER the
    original outbox row is compacted still classifies as an exact retry and
    reproduces the original response from the mapping row.
  - different digest -> `source_id_conflict`: no mutation; the first admitted
    event stays canonical.

The load-bearing facts (§15.3):

  - DURABILITY LADDER. On a new admission the bridge, in ONE atomic write
    transaction (`Admit`), writes BOTH the mapping row
    `(source,id) -> {event_id, admitted_digest, response evidence}` AND the
    wrapped event's outbox row. That single commit is `queued_client` at the
    bridge (§7.2). The 2xx is computed from the committed row and is PENDING
    until the source observes it (`Answer`); it is never issued before the
    commit. `persisted_local` is the broker's durable accept (`BrokerAccept`,
    at most once per event_id); the bridge LEARNS it only when the acknowledgement is
    observed (`ObserveAck`), and compacts only then.
  - MAPPING HORIZON. The comparison with the replay horizon is a rule of §15.3 and
    is not modeled. `Expire` removes a row only once NO LIVE outbox row of its key
    remains — the original was compacted (which itself requires the observed
    acknowledgement) or disposed of by the operator, and every replacement
    has also settled — archiving the admission in `expired`. An arrival after
    expiry is a NEW admission with a FRESH event_id / producer_seq; an
    in-horizon exact retry reproduces the original evidence. In the timed
    configuration, the mapping survives a full horizon after admission, any
    disposition, and any rejected purge along its release chain.
  - QUARANTINE RECOVERY (REFERENCE.md §8.3). A row the bridge never
    learned was accepted may be QUARANTINED (`Quarantine`, the after-expiry
    re-baseline of PROTOCOL.md §10.4): it stays live, is never drained, and
    leaves only by an operator `Drop` or `Release`. Each is ONE atomic step that
    retires the held row and appends a durable DISPOSITION record naming it; a
    `Release` also commits, in the same step, a REPLACEMENT row — a fresh
    event_id / producer_seq carrying the held row's retry identity, linked to it
    by the disposition record (never by `causation_id`, which the External
    family forbids). The mapping row is NOT touched: it still names the original
    event_id, so an exact retry before expiry is answered `replayed` with the
    original evidence and writes nothing; after actual expiry the same key is a
    fresh admission.
  - HISTORY PURGE (REFERENCE.md §8.3). The disposition record IS the
    retained history row, and it counts toward the store's bound, so it needs an
    exit: `trenza outbox purge --history --note <audit-note>` (`Purge`) removes a set of history rows
    and adds, in the SAME step, every removed row's disposition to the append-only
    purge audit. A history row is eligible only when no
    mapping row's chain reaches it: the mapping it belongs to has ACTUALLY
    expired. That is the load-bearing guard. The expiry check walks the chain
    from a mapping's event_id through the retained `released_as` links, so a
    history row purged while its mapping lives would cut the chain and let the
    mapping expire under a live replacement (and, in the store, lose the
    `disposed_at` the mapping horizon is measured from).
  - FOUR CRASH POINTS (§15.3). (1) before the transaction: nothing is durable,
    and a retry is processed from scratch. (2) after the
    transaction, before the 2xx reaches the source: the mapping + outbox are
    durable, the pending 2xx is lost (`Crash` clears `pending`), and while
    the row is mapped a retry is an exact retry answered from it with the
    same event_id and evidence (`ReplayOnly` then `Answer`). (3) after the 2xx,
    before publish: the drainer can publish later; a retry is still idempotent.
    (4) after publish, before the broker's acknowledgement is OBSERVED: either
    the broker had not accepted yet — the publish is lost, the re-publish is a
    fresh, first accept (`BrokerAccept`) — or it had durably accepted and the
    acknowledgement in flight is lost — the re-publish is DEDUPLICATED
    (`BrokerDedup`, no second accept) and the acknowledgement is re-delivered.
    At most one acceptance either way (`AtMostOneAccept`).
  - BATCHES: ALL-OR-NOTHING with intra-batch equivalence classes. A batch is a
    sequence of candidates. Whole-batch PREVALIDATION runs before any commit:
    one invalid member (`digest = 0`) rejects the whole batch, committing
    nothing. Members are grouped by key into CLASSES in first-appearance order;
    within a class, if all members share the retry-identity the class coalesces
    to ONE admission, and if any differ the WHOLE batch is rejected
    `source_id_conflict` before any commit. New classes receive `event_id` /
    `producer_seq` in class order (Trenza order = first-appearance order). There
    is never a committed partial prefix.
  - SERIALIZED ARRIVALS. Each arrival is one atomic action: the model starts from
    the serial order that §15.3 requires and has no overlapping transactions.
    While a key is mapped, a valid arrival for it is an exact retry (equal digest)
    or `source_id_conflict` (different). `producer_seq` is monotone in commit
    order.

Abstractions (stated, not hidden): the CloudEvents envelope and its lifting to
an `external.*` Trenza event (§15.3) are abstracted to the retry-identity
projection `digest`; `event_id` and `producer_seq` are allocated together per
admission, so the model carries a single admission ordinal `pos` and exposes it
as both `eid` and `seq` (dedup identity ranges over `eid`, commit order over
`seq`). The ordinal IS the real `producer_seq` of the bridge's stream:
`producer_seq = 1` is the epoch's `stream.start` (§3.3, §4.3), which the bridge
publishes when it opens its stream and which is OUTSIDE this model, so the first
external data event is sequence 2 (`Init` sets `nextPos = 2`; the type space
`Eids` still includes 1 so that a misallocation is well-typed and caught by
`FirstDataSeqIsTwo`, not by `TypeOK`); the response evidence is abstracted to `qat`, the timestamp recorded
at admission (the batch position of a member is not stored); the
drainer keeps one outstanding attempt per event (a publish or its in-flight
acknowledgement), and a crash is what loses that attempt and every pending 2xx;
the response channel is idempotent — a response the source already observed is
not re-tracked as pending, and all pending responses are observed in one step; the broker's acceptance path is modeled in more detail elsewhere
(`specs/OutboxReplay.tla`) and appears here only as a dedup-by-eid accept whose
every attempt COUNTS (`acc` is incremented, so a missing dedup is visible).
Quarantine abstracts its cause: the re-baseline that opens a new epoch is
`OutboxDrainer.tla`'s `Rebaseline`, so this model carries no epoch and a
replacement's ordinal is drawn from the same counter as an admission's — the
ordinal stands for "a fresh event_id and the next producer_seq of the bridge's
current epoch". The CloudEvents-level content of a replacement (every lifted
field and `producer_time` copied from the held event, no correlation field) is
abstracted to "the same retry-identity digest"; the conformance fixtures of the
`bridge-recovery` shape check it on concrete envelopes. The timed rejected-purge configuration records queued_at, disposed_at
and purged_at against a bounded wall clock. Expire checks the retained release
chain for live rows and durable time floors. A rejected purge leaves an audited
terminal ID and instant. History purges retain their existing eligibility rule.
The other configurations abstract elapsed time and exclude broker refusal.

Checked invariants: TypeOK, KeyMapsAtMostOneOutbox, EidIdentifiesOneKey,
OnlyValidAdmitted, FirstDataSeqIsTwo, ExpireOnlyWhenSettled, HistoryOutlivesMapping,
OutboxImpliesMapping, MappingImpliesCommitted, ReleaseLinked, DisposedNeverLive, NoSilentLoss,
ResponsesCanonical, EvidencePreserved, PendingImpliesCommitted,
TwoxxAfterCommit, AtMostOneAccept, AckedImpliesAccepted, AckWireImpliesAccepted,
AcceptedImpliesAdmitted, WireImpliesAdmitted, SeqDense.
Checked action properties: CanonicalStable, PosMonotone, NewRowsExtend,
AcceptMonotone, ClockMonotone, PurgeCommitsItsAudit, AuditIsAppendOnly.
The timed configuration also checks ExpiryRespectsDurableFacts and
RejectedPurgeCommitsItsAudit.

REFERENCES:
  - docs/models/ingress.md
*)
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS K,          \* number of source-scoped (source,id) keys: 1..K
          D,          \* number of valid retry-identity digests: 1..D (0 = invalid)
          E,          \* producer_seq space 1..E; 1 is the epoch's stream.start (outside the
                      \* model), so the data ordinals (event_id = producer_seq) are 2..E
          MaxBatch,   \* maximum arrival batch length
          MaxProbe,   \* bound on no-durable-write outcomes (retry, invalid, conflict)
          MaxCrash,   \* bound on bridge/broker crashes
          MaxCompact, \* bound on outbox compactions (post-acknowledged persisted_local)
          MaxExpire,  \* bound on mapping-horizon expiries (after settlement)
          MaxOper,    \* bound on quarantine / operator drop / operator release steps
          Horizon,    \* positive for the timed rejected-purge configuration; 0 abstracts elapsed time
          MaxPurge    \* bound on operator history purges

Keys == 1..K
Digests == 1..D
Invalid == 0
DigestVals == 0..D
\* The producer_seq TYPE space. Sequence 1 is the epoch opener and is never
\* allocated to external data; keeping it in the type space makes an off-by-one
\* allocation well-typed, so FirstDataSeqIsTwo — not TypeOK — is what catches it.
Eids == 1..E
DataSeqs == 2..E                     \* the ordinals the bridge may allocate to external data
\* Every arrival (admit, retry, reject) advances the clock; arrivals are bounded
\* by the data-ordinal space (each Admit consumes >= 1) plus the probe budget.
MaxClock == (E - 1) + MaxProbe
Clocks == 0..MaxClock
WallTimes == 0..(2 * Horizon)
EvidenceTimes == Clocks \cup WallTimes

\* Digest is typed over DigestVals (0..D), not Digests, so a dropped
\* prevalidation guard produces a WELL-TYPED but invalid admission that
\* OnlyValidAdmitted — not TypeOK — catches. NONE's eid = 0 keeps it out of Recs.
Recs == [eid: Eids, seq: Eids, digest: DigestVals, qat: EvidenceTimes]
\* The "no mapping row yet" sentinel. A record (not a string) so the mapping's
\* range stays homogeneous and TLC can fingerprint it; eid = 0 is outside Eids,
\* so NONE is disjoint from every real admission Rec.
NONE == [eid |-> 0, seq |-> 0, digest |-> 0, qat |-> 0]
Cands == [key: Keys, digest: DigestVals]
\* An outbox row. `root` is the event_id of the ADMISSION the row carries: the
\* row's own eid for an admitted row, the held admission's eid for a release
\* replacement (a replacement of a replacement keeps the same root).
OutRows == [key: Keys, eid: Eids, seq: Eids, digest: DigestVals, root: Eids]
\* A durable disposition record (REFERENCE.md §8.3): which held row the operator
\* dropped or released, the admission it carried, and — for a release — the
\* replacement's event_id (`NoRepl` for a drop). It is the ONLY link between a
\* held external event and its replacement.
NoRepl == 0
DispRecs == [kind: {"drop", "release"}, key: Keys, root: Eids, held: Eids, repl: {NoRepl} \cup Eids, at: WallTimes]
\* A 2xx response: the event_id and the evidence (`qat`) returned for an arrival
\* carrying `digest` on `key`.
Triples == [key: Keys, digest: DigestVals, eid: Eids, qat: EvidenceTimes]
\* An admission record — a mapping row keyed by its (source,id) — as archived in
\* the expired history.
AdmRecs == [key: Keys, eid: Eids, seq: Eids, digest: DigestVals, qat: EvidenceTimes]

\* An arrival batch: a non-empty sequence of candidates, length 1..MaxBatch.
Batches == UNION { [1..k -> Cands] : k \in 1..MaxBatch }

VARIABLES
    mapping,      \* Keys -> NONE | Recs : the durable dedup / mapping rows (in horizon)
    expired,      \* set of AdmRecs : mapping rows removed by horizon expiry (history)
    outbox,       \* set of OutRows : the durable, drainable outbox rows (queued_client)
    quar,         \* set of OutRows : quarantined rows — live, never drained (REFERENCE.md §8.3)
    disp,         \* set of DispRecs : the RETAINED history rows, one per drop / release
    audit,        \* set of DispRecs : append-only purge audit, every history row a purge removed
    pending,      \* set of Triples : 2xx responses computed, not yet observed by the source
    answered,     \* set of Triples : 2xx responses the source observed
    wire,         \* set of Eids : publishes in flight (awaiting the broker)
    ackWire,      \* set of Eids : acknowledgements in flight (awaiting the drainer)
    acc,          \* Eids -> 0..2 : per-eid durable broker accept COUNT (persisted_local)
    acked,        \* Eids -> BOOLEAN : the bridge observed the acknowledgement
    nextPos,      \* the next admission ordinal (event_id = producer_seq) to allocate; starts at 2
    clock,        \* the arrival clock (advances on every arrival)
    probes,       \* no-durable-write outcomes so far
    crashes,      \* bridge / broker crashes so far
    compactions,  \* outbox compactions so far
    expiries,     \* mapping-horizon expiries so far
    opers,        \* quarantine / drop / release steps so far
    wall,         \* bounded wall time, independent of arrivals
    rejected,     \* terminal broker refusals still resident in the outbox store
    rejectedAudit, \* durable rejected-purge facts (event ID and purge instant)
    purges        \* history purges so far

purgeVars == <<wall, rejected, rejectedAudit>>
vars == <<mapping, expired, outbox, quar, disp, audit, pending, answered, wire, ackWire, acc, acked,
          nextPos, clock, probes, crashes, compactions, expiries, opers, purges, purgeVars>>

Mapped == { k \in Keys : mapping[k] # NONE }
AdmRec(k) == [key |-> k, eid |-> mapping[k].eid, seq |-> mapping[k].seq,
              digest |-> mapping[k].digest, qat |-> mapping[k].qat]
Live == { AdmRec(k) : k \in Mapped }
AllAdm == Live \cup expired              \* every admission ever committed
Responses == pending \cup answered       \* every pending or observed 2xx
LiveRows == outbox \cup quar \cup rejected             \* every outbox row still in the store's live states
PurgedEids == {a.eid : a \in rejectedAudit}
AllDisp == disp \cup audit               \* every disposition ever made: retained, or purged under audit
Releases == { d \in AllDisp : d.kind = "release" }
ReplEids == { d.repl : d \in Releases }  \* every replacement event_id ever committed
AdmEids == { r.eid : r \in AllAdm }      \* every admission event_id ever committed
Allocated == AdmEids \cup ReplEids       \* every event_id the bridge ever minted
Disposed == { d.held : d \in AllDisp }   \* every held event_id the operator retired

\* The chain the store can walk from an event_id through the RETAINED release
\* records (`released_as`, REFERENCE.md §8.3), never through the purge audit.
\* A chain has at most E links, because every link mints a fresh ordinal.
RECURSIVE Reach(_, _)
Reach(S, n) == IF n = 0 THEN S
               ELSE Reach(S \cup { d.repl : d \in { x \in disp : x.kind = "release" /\ x.held \in S } },
                          n - 1)
Chain(e) == Reach({e}, E)

\* --- Batch classification (deterministic, computable from the candidate) -----

KeysOf(b) == { b[i].key : i \in DOMAIN b }
DigestsOf(b, k) == { b[i].digest : i \in { j \in DOMAIN b : b[j].key = k } }
Coheres(b, k) == Cardinality(DigestsOf(b, k)) = 1          \* all members of class k agree
TheDigest(b, k) == CHOOSE d \in DigestsOf(b, k) : TRUE     \* the class digest (when it coheres)

\* Whole-batch prevalidation: one invalid member fails the batch.
HasInvalid(b) == \E i \in DOMAIN b : b[i].digest = Invalid

\* A class whose members disagree (intra-batch conflict), or a class whose key is
\* mapped IN HORIZON with a DIFFERENT digest (conflict against a prior admission).
\* An expired row no longer conflicts: the arrival is a fresh admission.
IntraConflict(b) == \E k \in KeysOf(b) : ~Coheres(b, k)
ExistingConflict(b) ==
    \E k \in KeysOf(b) :
        /\ mapping[k] # NONE
        /\ Coheres(b, k)
        /\ TheDigest(b, k) # mapping[k].digest

\* The classes that need a fresh admission (unmapped: never seen, or expired) vs.
\* the classes that are exact retries of an in-horizon admission (mapped, same
\* digest — given the batch is conflict-free).
NewClasses(b) == { k \in KeysOf(b) : mapping[k] = NONE }
ReplayClasses(b) == { k \in KeysOf(b) : mapping[k] # NONE }

\* First-appearance index of key k in b, and its 0-based rank among the new
\* classes (Trenza order = first-appearance order). Distinct keys occupy distinct
\* positions, so FirstIdx is injective and Rank is a bijection to 0..|NewClasses|-1.
FirstIdx(b, k) ==
    CHOOSE i \in DOMAIN b :
        /\ b[i].key = k
        /\ \A j \in DOMAIN b : b[j].key = k => i <= j
Rank(b, k) == Cardinality({ j \in NewClasses(b) : FirstIdx(b, j) < FirstIdx(b, k) })

\* Allocated ordinal for new class k: the next producer_seq, in class order.
\* Mutation: `nextPos + Rank(b, k) - 1` (an off-by-one that hands the first data
\* event the opener's sequence 1) -> FirstDataSeqIsTwo is violated.
PosOf(b, k) == nextPos + Rank(b, k)
\* A re-admission after horizon expiry receives a FRESH ordinal: EidOf never
\* reuses the expired admission's event_id. Mutation: return the expired eid for
\* a key with an expired record -> EidIdentifiesOneKey is violated.
EidOf(b, k) == PosOf(b, k)
\* The structural configs use an arrival counter as evidence. The timed config
\* stamps the wall clock; an exact retry reproduces the stored timestamp.
QueuedAt == IF Horizon = 0 THEN clock + 1 ELSE wall
NewMap(b, k) == [eid |-> EidOf(b, k), seq |-> PosOf(b, k), digest |-> TheDigest(b, k), qat |-> QueuedAt]
NewRow(b, k) == [key |-> k, eid |-> EidOf(b, k), seq |-> PosOf(b, k), digest |-> TheDigest(b, k),
                 root |-> EidOf(b, k)]
NewTriple(b, k) == [key |-> k, digest |-> TheDigest(b, k), eid |-> EidOf(b, k), qat |-> QueuedAt]
\* Mutation: answer with `clock + 1` instead of `mapping[k].qat` -> a retry
\* recomputes its evidence, violating ResponsesCanonical / EvidencePreserved.
ReplayTriple(b, k) == [key |-> k, digest |-> TheDigest(b, k), eid |-> mapping[k].eid, qat |-> mapping[k].qat]

TypeOK ==
    /\ mapping \in [Keys -> {NONE} \cup Recs]
    /\ expired \subseteq AdmRecs
    /\ outbox \subseteq OutRows
    /\ quar \subseteq OutRows
    /\ disp \subseteq DispRecs
    /\ audit \subseteq DispRecs
    /\ pending \subseteq Triples
    /\ answered \subseteq Triples
    /\ wire \subseteq Eids
    /\ ackWire \subseteq Eids
    /\ acc \in [Eids -> 0..2]
    /\ acked \in [Eids -> BOOLEAN]
    /\ nextPos \in 2..(E + 1)
    /\ clock \in Clocks
    /\ probes \in 0..MaxProbe
    /\ crashes \in 0..MaxCrash
    /\ compactions \in 0..MaxCompact
    /\ expiries \in 0..MaxExpire
    /\ opers \in 0..MaxOper
    /\ wall \in WallTimes
    /\ rejected \subseteq OutRows
    /\ rejectedAudit \subseteq [eid: Eids, at: WallTimes]
    /\ purges \in 0..MaxPurge

Init ==
    /\ mapping = [k \in Keys |-> NONE]
    /\ expired = {}
    /\ outbox = {}
    /\ quar = {}
    /\ disp = {}
    /\ audit = {}
    /\ pending = {}
    /\ answered = {}
    /\ wire = {}
    /\ ackWire = {}
    /\ acc = [e \in Eids |-> 0]
    /\ acked = [e \in Eids |-> FALSE]
    /\ nextPos = 2                   \* sequence 1 is the bridge's stream.start (outside the model)
    /\ clock = 0
    /\ probes = 0
    /\ crashes = 0
    /\ compactions = 0
    /\ expiries = 0
    /\ opers = 0
    /\ wall = 0
    /\ rejected = {}
    /\ rejectedAudit = {}
    /\ purges = 0

\* --- The atomic admission transaction -----------------------------------------

\* One conflict-free, prevalidated batch with at least one new class. In ONE
\* atomic step the bridge writes, for EVERY new class (never a partial prefix),
\* the mapping row AND the outbox row, allocating event_id / producer_seq in
\* first-appearance order and stamping the admission time as evidence. The 2xx of
\* every new class, and the re-answer of every exact-retry class from the durable
\* mapping (stored evidence), become PENDING — computed from the committed rows,
\* not yet observed by the source (a response the source already observed is not
\* re-tracked). Enough ordinals must remain for all new classes.
CanAdmit(b) ==
    /\ ~HasInvalid(b)
    /\ ~IntraConflict(b)
    /\ ~ExistingConflict(b)
    /\ NewClasses(b) # {}
    /\ nextPos + Cardinality(NewClasses(b)) - 1 <= E
Admit ==
    \E b \in Batches :
        /\ CanAdmit(b)
        /\ mapping' = [k \in Keys |-> IF k \in NewClasses(b) THEN NewMap(b, k) ELSE mapping[k]]
        /\ outbox' = outbox \cup { NewRow(b, k) : k \in NewClasses(b) }
        /\ pending' = pending \cup (({ NewTriple(b, k) : k \in NewClasses(b) }
                                     \cup { ReplayTriple(b, k) : k \in ReplayClasses(b) }) \ answered)
        /\ nextPos' = nextPos + Cardinality(NewClasses(b))
        /\ clock' = clock + 1
        /\ UNCHANGED <<quar, disp, audit, opers, purges, expired, answered, wire, ackWire, acc, acked, probes, crashes,
                       compactions, expiries, purgeVars>>

\* The source observes the pending 2xx responses (they reach it). Only an
\* observed response is `answered`; a crash before this step loses the pending
\* responses. The response channel is idempotent: a
\* response the source already observed is not tracked as pending again (see
\* Admit / ReplayOnly), and every pending response is observed in one step,
\* which keeps the state graph small.
Answer ==
    /\ pending # {}
    /\ answered' = answered \cup pending
    /\ pending' = {}
    /\ UNCHANGED <<quar, disp, audit, opers, purges, mapping, expired, outbox, wire, ackWire, acc, acked, nextPos, clock,
                   probes, crashes, compactions, expiries, purgeVars>>

\* --- No-durable-write outcomes (every arrival advances the clock) -------------

\* An all-retry batch (every class mapped in horizon, matching digest): nothing
\* is written; each class is answered with its canonical event_id and its STORED
\* evidence. The response becomes pending unless the source already observed it. This is the
\* exact-retry path, the retry after a crash lost the
\* pending 2xx, and the same-key retry AFTER outbox compaction (the mapping row
\* still classifies it and still holds the evidence).
CanReplay(b) ==
    /\ ~HasInvalid(b) /\ ~IntraConflict(b) /\ ~ExistingConflict(b)
    /\ NewClasses(b) = {}
ReplayOnly ==
    /\ probes < MaxProbe
    /\ \E b \in Batches :
          /\ CanReplay(b)
          /\ pending' = pending \cup ({ ReplayTriple(b, k) : k \in ReplayClasses(b) } \ answered)
    /\ probes' = probes + 1
    /\ clock' = clock + 1
    /\ UNCHANGED <<quar, disp, audit, opers, purges, mapping, expired, outbox, answered, wire, ackWire, acc, acked, nextPos,
                   crashes, compactions, expiries, purgeVars>>

\* Whole-batch prevalidation failure: one invalid member rejects the batch,
\* committing nothing. Mutation: drop `~HasInvalid` from CanAdmit -> an invalid
\* member is admitted, violating OnlyValidAdmitted.
NoWrite == UNCHANGED <<quar, disp, audit, opers, purges, mapping, expired, outbox, pending, answered, wire, ackWire, acc, acked,
                       nextPos, crashes, compactions, expiries, purgeVars>>
RejectInvalid ==
    /\ probes < MaxProbe
    /\ \E b \in Batches : HasInvalid(b)
    /\ probes' = probes + 1
    /\ clock' = clock + 1
    /\ NoWrite

\* Conflict: an intra-batch class disagreement, or a class whose key is mapped in
\* horizon with a different digest. The whole batch is rejected before any
\* commit; the first admitted event stays canonical.
RejectConflict ==
    /\ probes < MaxProbe
    /\ \E b \in Batches : ~HasInvalid(b) /\ (IntraConflict(b) \/ ExistingConflict(b))
    /\ probes' = probes + 1
    /\ clock' = clock + 1
    /\ NoWrite

\* --- Drainer, broker acceptance, acknowledgement, compaction, expiry, crash ---

\* The drainer publishes an outbox row's event to the local broker. One
\* outstanding attempt per event: not while a publish or its acknowledgement is
\* in flight, and never once the acknowledgement was observed. A row whose event
\* the broker ALREADY accepted (acknowledgement lost) is re-published.
Publish ==
    /\ \E p \in outbox :
          /\ ~acked[p.eid]
          /\ p.eid \notin wire
          /\ p.eid \notin ackWire
          /\ wire' = wire \cup {p.eid}
    /\ UNCHANGED <<quar, disp, audit, opers, purges, mapping, expired, outbox, pending, answered, ackWire, acc, acked, nextPos,
                   clock, probes, crashes, compactions, expiries, purgeVars>>

\* The local broker durably accepts a FIRST-SEEN event — the persisted_local
\* rung — and puts the acknowledgement in flight. Every accept attempt COUNTS
\* (`@ + 1`), so the `acc[e] = 0` guard IS the dedup: it routes an already
\* accepted re-publish to BrokerDedup. Mutation: drop `acc[e] = 0` -> a
\* re-published, already-accepted event is accepted a second time (acc = 2),
\* violating AtMostOneAccept.
BrokerAccept ==
    /\ \E e \in wire :
          /\ acc[e] = 0
          /\ acc' = [acc EXCEPT ![e] = @ + 1]
          /\ wire' = wire \ {e}
          /\ ackWire' = ackWire \cup {e}
    /\ UNCHANGED <<quar, disp, audit, opers, purges, mapping, expired, outbox, pending, answered, acked, nextPos, clock, probes,
                   crashes, compactions, expiries, purgeVars>>

\* The broker's DEDUP answer to a re-published event it already accepted: no
\* second accept (acc unchanged); the existing acceptance is acknowledged again.
BrokerDedup ==
    /\ \E e \in wire :
          /\ acc[e] = 1
          /\ wire' = wire \ {e}
          /\ ackWire' = ackWire \cup {e}
    /\ UNCHANGED <<quar, disp, audit, opers, purges, mapping, expired, outbox, pending, answered, acc, acked, nextPos, clock,
                   probes, crashes, compactions, expiries, purgeVars>>

\* The drainer observes the acknowledgement: the bridge now KNOWS persisted_local.
ObserveAck ==
    /\ \E e \in ackWire :
          /\ acked' = [acked EXCEPT ![e] = TRUE]
          /\ ackWire' = ackWire \ {e}
    /\ UNCHANGED <<quar, disp, audit, opers, purges, mapping, expired, outbox, pending, answered, wire, acc, nextPos, clock,
                   probes, crashes, compactions, expiries, purgeVars>>

\* Compaction (§7.1): only after the bridge OBSERVED the compaction-authorizing
\* acknowledgement may it drop the outbox row. The durable MAPPING row persists
\* for the horizon (dedup outlives the outbox, §10.3), so a later in-horizon
\* retry still classifies from it and reproduces its evidence.
Compact ==
    /\ compactions < MaxCompact
    /\ \E p \in outbox : acked[p.eid] /\ outbox' = outbox \ {p}
    /\ compactions' = compactions + 1
    /\ UNCHANGED <<quar, disp, audit, opers, purges, mapping, expired, pending, answered, wire, ackWire, acc, acked, nextPos,
                   clock, probes, crashes, expiries, purgeVars>>

\* Mapping-horizon expiry (§15.3): a mapping row leaves the horizon only
\* once NO LIVE ROW of its key remains — neither in the outbox (the original or a
\* release replacement, until compacted after its observed acknowledgement) nor
\* in quarantine or rejected storage (until disposition or audited purge). The admission is
\* archived in `expired`. A later same-key arrival is a NEW admission with a
\* fresh ordinal. The live copies are found as the store finds them: by the walk
\* from the mapping's event_id through the retained `released_as` links
\* (`Chain`). Mutations: drop the no-live-row guard -> an in-flight admission
\* is expired; check only `outbox` -> a QUARANTINED row's mapping expires under
\* it, so a retry would admit a duplicate; stop the walk at the admitted row ->
\* the mapping expires under a live replacement. All violate
\* ExpireOnlyWhenSettled.
Settled(k) == \A p \in LiveRows : p.eid \notin Chain(mapping[k].eid)
HorizonPassed(k) ==
    \/ Horizon = 0
    \/ /\ mapping[k].qat + Horizon <= wall
       /\ LET chain == Chain(mapping[k].eid) IN
          /\ \A d \in disp : d.held \in chain => d.at + Horizon <= wall
          /\ \A a \in rejectedAudit : a.eid \in chain => a.at + Horizon <= wall
Expire ==
    /\ expiries < MaxExpire
    /\ \E k \in Mapped :
          /\ Settled(k)
          /\ HorizonPassed(k)
          /\ expired' = expired \cup {AdmRec(k)}
          /\ mapping' = [mapping EXCEPT ![k] = NONE]
    /\ expiries' = expiries + 1
    /\ UNCHANGED <<quar, disp, audit, opers, purges, outbox, pending, answered, wire, ackWire, acc, acked, nextPos, clock,
                   probes, crashes, compactions, purgeVars>>

\* Bridge / broker crash: every pending 2xx, every in-flight publish AND every
\* in-flight acknowledgement is lost (the broker may already have accepted
\* durably). The durable mapping, history, outbox, observed responses,
\* acceptances and observed acknowledgements survive.
Crash ==
    /\ crashes < MaxCrash
    /\ crashes' = crashes + 1
    /\ pending' = {}
    /\ wire' = {}
    /\ ackWire' = {}
    /\ UNCHANGED <<quar, disp, audit, opers, purges, mapping, expired, outbox, answered, acc, acked, nextPos, clock, probes,
                   compactions, expiries, purgeVars>>

\* --- Quarantine and the operator's recovery (REFERENCE.md §8.3) -----

\* The after-expiry re-baseline (PROTOCOL.md §10.4; `OutboxDrainer.tla`'s
\* `Rebaseline`) quarantines a row whose acknowledgement the bridge never
\* observed and for which no drainer attempt is outstanding: it stays LIVE —
\* visible, holding its mapping — but is never drained again. The broker may in
\* fact have accepted it (an acknowledgement lost in a crash); the drainer cannot
\* know, which is why only the operator decides.
CanQuarantine ==
    /\ opers < MaxOper
    /\ \E p \in outbox : ~acked[p.eid] /\ p.eid \notin wire /\ p.eid \notin ackWire
Quarantine ==
    /\ opers < MaxOper
    /\ \E p \in outbox :
          /\ ~acked[p.eid]
          /\ p.eid \notin wire
          /\ p.eid \notin ackWire
          /\ outbox' = outbox \ {p}
          /\ quar' = quar \cup {p}
    /\ opers' = opers + 1
    /\ UNCHANGED <<disp, audit, purges, mapping, expired, pending, answered, wire, ackWire, acc, acked,
                   nextPos, clock, probes, crashes, compactions, expiries, purgeVars>>

\* `trenza outbox drop <id> --note <audit-note>` on a quarantined external event: ONE transaction
\* retires the held row and appends its disposition record. The mapping row is
\* untouched. Mutation: retire the row without the record -> NoSilentLoss.
Drop ==
    /\ opers < MaxOper
    /\ \E p \in quar :
          /\ quar' = quar \ {p}
          /\ disp' = disp \cup {[kind |-> "drop", key |-> p.key, root |-> p.root, held |-> p.eid,
                                 repl |-> NoRepl, at |-> wall]}
    /\ opers' = opers + 1
    /\ UNCHANGED <<audit, purges, mapping, expired, outbox, pending, answered, wire, ackWire, acc, acked,
                   nextPos, clock, probes, crashes, compactions, expiries, purgeVars>>

\* `trenza outbox release <id>` on a quarantined external event: ONE transaction
\* retires the held row, commits a REPLACEMENT row — a fresh event_id and the next
\* producer_seq, carrying the held row's retry identity (same digest, same root)
\* — and appends the disposition record that links the two. The mapping row is
\* untouched: it still names the ORIGINAL event_id and evidence. Mutations:
\* commit the replacement without the record -> ReleaseLinked; keep the held row
\* live -> KeyMapsAtMostOneOutbox; re-point the mapping at the replacement ->
\* CanonicalStable.
ReplRow(p) == [key |-> p.key, eid |-> nextPos, seq |-> nextPos, digest |-> p.digest, root |-> p.root]
CanRelease == opers < MaxOper /\ nextPos <= E /\ quar # {}
Release ==
    /\ opers < MaxOper
    /\ nextPos <= E
    /\ \E p \in quar :
          /\ quar' = quar \ {p}
          /\ outbox' = outbox \cup {ReplRow(p)}
          /\ disp' = disp \cup {[kind |-> "release", key |-> p.key, root |-> p.root, held |-> p.eid,
                                 repl |-> nextPos, at |-> wall]}
    /\ nextPos' = nextPos + 1
    /\ opers' = opers + 1
    /\ UNCHANGED <<audit, purges, mapping, expired, pending, answered, wire, ackWire, acc, acked, clock,
                   probes, crashes, compactions, expiries, purgeVars>>

\* `trenza outbox purge --history --note <audit-note>` (REFERENCE.md §8.3): ONE step removes
\* a non-empty set of RETAINED history rows and adds every removed row's
\* disposition to the purge audit. A history row is eligible only
\* when no mapping row's chain reaches it, so the mapping it belongs to has
\* actually expired; elapsed time is never enough. Live rows, the mapping and the
\* broker are untouched. Mutations: drop the eligibility guard -> a history row
\* leaves while its mapping lives (HistoryOutlivesMapping), and the cut chain
\* lets the mapping expire under a live replacement (ExpireOnlyWhenSettled);
\* remove the rows without the audit record -> NoSilentLoss.
PurgeEligible(d) == \A k \in Mapped : d.held \notin Chain(mapping[k].eid)
CanPurge == purges < MaxPurge /\ \E d \in disp : PurgeEligible(d)
Purge ==
    /\ purges < MaxPurge
    /\ \E S \in SUBSET disp :
          /\ S # {}
          /\ \A d \in S : PurgeEligible(d)
          /\ disp' = disp \ S
          /\ audit' = audit \cup S
    /\ purges' = purges + 1
    /\ UNCHANGED <<quar, opers, mapping, expired, outbox, pending, answered, wire, ackWire, acc, acked,
                   nextPos, clock, probes, crashes, compactions, expiries, purgeVars>>

\* A permanent broker refusal retires the outstanding publish. The rejected row
\* still occupies the store and keeps its mapping until an operator purges it.
CanRejectPublish == Horizon > 0 /\ \E e \in wire : acc[e] = 0
RejectPublish ==
    /\ Horizon > 0
    /\ \E p \in outbox :
          /\ p.eid \in wire /\ acc[p.eid] = 0
          /\ wire' = wire \ {p.eid}
          /\ outbox' = outbox \ {p}
          /\ rejected' = rejected \cup {p}
    /\ UNCHANGED <<mapping, expired, quar, disp, audit, pending, answered, ackWire,
                   acc, acked, nextPos, clock, probes, crashes, compactions, expiries,
                   opers, purges, wall, rejectedAudit>>

\* The rejected purge deletes its selected rows and timestamps their IDs in
\* the same transaction. A compacted ACK has no such audit entry.
PurgeRejected ==
    /\ rejected # {}
    /\ \E S \in SUBSET rejected :
          /\ S # {}
          /\ rejected' = rejected \ S
          /\ rejectedAudit' = rejectedAudit \cup {[eid |-> p.eid, at |-> wall] : p \in S}
    /\ UNCHANGED <<mapping, expired, outbox, quar, disp, audit, pending, answered,
                   wire, ackWire, acc, acked, nextPos, clock, probes, crashes,
                   compactions, expiries, opers, purges, wall>>

Tick ==
    /\ wall < 2 * Horizon
    /\ wall' = wall + 1
    /\ UNCHANGED <<mapping, expired, outbox, quar, disp, audit, pending, answered,
                   wire, ackWire, acc, acked, nextPos, clock, probes, crashes,
                   compactions, expiries, opers, purges, rejected, rejectedAudit>>

\* --- Next ---------------------------------------------------------------------

CanReplayAny == \E b \in Batches : CanReplay(b)
CanRejectInvalidAny == \E b \in Batches : HasInvalid(b)
CanRejectConflictAny == \E b \in Batches : ~HasInvalid(b) /\ (IntraConflict(b) \/ ExistingConflict(b))
CanPublish == \E p \in outbox : ~acked[p.eid] /\ p.eid \notin wire /\ p.eid \notin ackWire
CanBrokerAccept == \E e \in wire : acc[e] = 0
CanBrokerDedup == \E e \in wire : acc[e] = 1
CanCompact == compactions < MaxCompact /\ \E p \in outbox : acked[p.eid]
CanExpire == expiries < MaxExpire /\ \E k \in Mapped : Settled(k) /\ HorizonPassed(k)
CanDrop == opers < MaxOper /\ quar # {}

Enabled_Any ==
    \/ (\E b \in Batches : CanAdmit(b))
    \/ pending # {}
    \/ (probes < MaxProbe /\ (CanReplayAny \/ CanRejectInvalidAny \/ CanRejectConflictAny))
    \/ CanPublish
    \/ CanBrokerAccept
    \/ CanBrokerDedup
    \/ ackWire # {}
    \/ CanCompact
    \/ CanExpire
    \/ CanRejectPublish
    \/ rejected # {}
    \/ wall < 2 * Horizon
    \/ CanQuarantine
    \/ CanDrop
    \/ CanRelease
    \/ CanPurge
    \/ crashes < MaxCrash

\* Explicit terminal stutter so a finished run is not reported as a deadlock.
Done == ~Enabled_Any /\ UNCHANGED vars

Next ==
    \/ Admit
    \/ Answer
    \/ ReplayOnly
    \/ RejectInvalid
    \/ RejectConflict
    \/ Publish
    \/ BrokerAccept
    \/ BrokerDedup
    \/ ObserveAck
    \/ Compact
    \/ Expire
    \/ RejectPublish
    \/ PurgeRejected
    \/ Tick
    \/ Quarantine
    \/ Drop
    \/ Release
    \/ Purge
    \/ Crash
    \/ Done

Spec == Init /\ [][Next]_vars

\* --- Invariants ---------------------------------------------------------------

\* ATOMICITY (direction 1): every live row — drainable, quarantined or rejected, admitted
\* or a release replacement — has a matching in-horizon mapping row: the row
\* carries the mapping's admission (`root`) and its digest, and an admitted row
\* also its producer_seq. No orphan row. Mutation: have Admit write the outbox
\* row but skip the mapping write.
OutboxImpliesMapping ==
    \A p \in LiveRows :
        /\ mapping[p.key] # NONE
        /\ mapping[p.key].eid = p.root
        /\ mapping[p.key].digest = p.digest
        /\ (p.eid = p.root => mapping[p.key].seq = p.seq)

\* ATOMICITY (direction 2): a mapping row exists only WITH a live row of its
\* admission, or after that admission was accepted (compaction requires it), or
\* after the operator retired it under a disposition or rejected-purge record.
\* `Admit` writes both rows in one step.
MappingImpliesCommitted ==
    \A k \in Keys :
        mapping[k] # NONE =>
            \/ \E p \in LiveRows : p.key = k
            \/ mapping[k].eid \in PurgedEids
            \/ acc[mapping[k].eid] > 0
            \/ \E d \in disp : d.root = mapping[k].eid

\* At most one LIVE row per key —
\* a release retires the held row in the step that commits its replacement.
\* Mutations: drop class coalescing (a row per batch member) -> two rows for one
\* key; keep the held row live on a release -> held and replacement both live.
KeyMapsAtMostOneOutbox == \A p, q \in LiveRows : p.key = q.key => p = q

\* Identity: an event_id names at most ONE admission — across the
\* in-horizon mapping AND the expired history (a key re-admitted after expiry
\* gets a NEW event_id; the old one still names its own admission) — a
\* replacement's event_id is never an admission's and names at most one release,
\* and at most one live row carries an event_id. Mutation: let EidOf reuse an
\* expired event_id.
EidIdentifiesOneKey ==
    /\ \A a, b \in AllAdm : a.eid = b.eid => a = b
    /\ AdmEids \cap ReplEids = {}
    /\ \A d1, d2 \in Releases : d1.repl = d2.repl => d1 = d2
    /\ \A p, q \in LiveRows : p.eid = q.eid => p = q

\* Prevalidation: nothing invalid is ever admitted (live or archived). Mutation:
\* drop `~HasInvalid` from CanAdmit -> a digest-0 candidate is committed.
OnlyValidAdmitted ==
    /\ \A p \in LiveRows : p.digest \in Digests
    /\ \A a \in AllAdm : a.digest \in Digests

\* HORIZON: an expired admission left no live row behind — not the
\* original, not a quarantined copy, not a release replacement — and every
\* event_id that ever carried it was either acknowledged (so its row was
\* compacted) or retired by the operator under a disposition or rejected-purge record. The
\* mapping horizon therefore outlives every live copy of the event. Mutations:
\* drop the no-live-row guard on Expire; check only `outbox` (a quarantined row's
\* mapping expires under it).
ExpireOnlyWhenSettled ==
    \A h \in expired :
        /\ \A p \in LiveRows : p.root # h.eid
        /\ \A e \in {h.eid} \cup { d.repl : d \in { x \in Releases : x.root = h.eid } } :
               acked[e] \/ e \in Disposed \/ e \in PurgedEids

\* Independent oracle uses the permanent release history and its admission root.
\* Even if the expiry walk skips a successor, its purge time still binds here.
ExpiryRespectsDurableFacts ==
    \A h \in expired :
        Horizon = 0 \/
        /\ h.qat + Horizon <= wall
        /\ \A d \in AllDisp : d.root = h.eid => d.at + Horizon <= wall
        /\ \A a \in rejectedAudit :
              (a.eid = h.eid \/ \E d \in Releases : d.root = h.eid /\ d.repl = a.eid)
              => a.at + Horizon <= wall

RejectedPurgeCommitsItsAudit ==
    [][ rejectedAudit' = rejectedAudit \cup
           {[eid |-> p.eid, at |-> wall] : p \in (rejected \ rejected')} ]_vars

\* REPLACEMENT LINKAGE: every live release replacement is named by
\* exactly the release record that committed it, which names the held event_id
\* and the admission it carries — the ONLY link, since the replacement carries no
\* `causation_id`. The record is a RETAINED history row, not only an audit entry:
\* a live replacement keeps its mapping alive, so its link cannot be purged.
\* Mutation: commit the replacement without the record.
ReleaseLinked ==
    \A p \in LiveRows :
        p.eid # p.root =>
            \E d \in disp : d.kind = "release" /\ d.repl = p.eid /\ d.root = p.root /\ d.key = p.key

\* A disposition is terminal: a dropped or released event_id is never live again,
\* whether its history row is retained or purged.
DisposedNeverLive == \A d \in AllDisp : \A p \in LiveRows : p.eid # d.held

\* HISTORY OUTLIVES THE MAPPING: a history row a purge removed was on
\* no live mapping's chain. So every disposition on a live mapping's chain, every
\* `released_as` link and every `disposed_at` the expiry check reads, is still a
\* retained row: a multi-release chain and a live replacement included.
\* Mutation: drop the purge's eligibility guard.
HistoryOutlivesMapping ==
    \A d \in audit : \A k \in Mapped : mapping[k].eid # d.root

\* NO SILENT LOSS: every event_id the bridge ever minted is live, acknowledged
\* (accepted downstream — its row may be compacted), or retired by the operator
\* under a durable record: its retained history row, the history-purge audit, or
\* the rejected-purge audit. Mutations: Drop without the record; Purge without the
\* audit.
NoSilentLoss ==
    \A e \in Allocated :
        \/ \E p \in LiveRows : p.eid = e
        \/ acked[e]
        \/ e \in Disposed
        \/ e \in PurgedEids

\* DEDUP: every pending or observed 2xx for a key mapped in
\* horizon (other than the archived answers of an expired admission of that key)
\* returns the row's canonical event_id, digest AND stored evidence. An exact
\* retry re-answers with the same event_id and the ORIGINAL evidence — also after
\* a quarantine, a drop or a release, which never touch the mapping row; no
\* response pairs the canonical event_id with a different digest. Mutations: drop the
\* ExistingConflict digest guard (a conflicting retry answered as an exact
\* retry); answer a retry with the current clock instead of the stored evidence.
ResponsesCanonical ==
    \A a \in Responses :
        (mapping[a.key] # NONE /\ ~(\E h \in expired : h.eid = a.eid)) =>
            /\ a.eid = mapping[a.key].eid
            /\ a.digest = mapping[a.key].digest
            /\ a.qat = mapping[a.key].qat

\* EVIDENCE: every pending or observed response reproduces exactly the evidence
\* recorded at the admission it names — event_id, key, digest and `queued_at` —
\* whether that admission is still in horizon or archived. Since admission and replacement event_ids
\* are disjoint (EidIdentifiesOneKey), no response ever names a replacement.
EvidencePreserved ==
    \A a \in Responses :
        \E r \in AllAdm : r.eid = a.eid /\ r.key = a.key /\ r.digest = a.digest /\ r.qat = a.qat

\* LADDER: a 2xx is computed only from a committed admission (it is pending
\* only after queued_client), and the source observes a 2xx only for a committed
\* admission — never before the commit. Both subsumed by EvidencePreserved,
\* named for §7.2 / §15.3 crash point 2.
PendingImpliesCommitted == \A t \in pending : \E r \in AllAdm : r.eid = t.eid
TwoxxAfterCommit == \A a \in answered : \E r \in AllAdm : r.eid = a.eid

\* ONE ACCEPTANCE: each event_id is durably accepted at most once, also when it is
\* re-published (crash point 4). Non-vacuous:
\* every accept attempt increments `acc`, so a missing dedup shows as acc = 2.
AtMostOneAccept == \A e \in Eids : acc[e] <= 1

\* An observed acknowledgement, and an acknowledgement in flight, are for a
\* durably accepted event: the bridge never learns persisted_local falsely.
AckedImpliesAccepted == \A e \in Eids : acked[e] => acc[e] = 1
AckWireImpliesAccepted == \A e \in ackWire : acc[e] = 1

\* Only minted events (admissions and release replacements) are accepted, and
\* only minted events are in flight.
AcceptedImpliesAdmitted == \A e \in Eids : acc[e] > 0 => e \in Allocated
WireImpliesAdmitted == \A e \in wire \cup ackWire : e \in Allocated

\* ORDERING: the allocated producer_seq values — admissions in horizon and
\* archived, and release replacements — are the dense range 2..(nextPos-1) that
\* continues the epoch opener at 1, without a gap. (eid = seq is the same ordinal.) Survives compaction, disposition and
\* expiry because it ranges over every event ever minted.
SeqDense == { r.seq : r \in AllAdm } \cup ReplEids = 2..(nextPos - 1)

\* SEQUENCE 1 IS THE OPENER (§3.3, §4.3): no live or archived admission, and no
\* live row, carries producer_seq 1; the first external data event — the
\* minimum allocated sequence, whenever anything is admitted — is 2. Mutation:
\* the off-by-one allocation in PosOf.
FirstDataSeqIsTwo ==
    /\ \A r \in AllAdm : r.seq \in DataSeqs
    /\ \A p \in LiveRows : p.seq \in DataSeqs
    /\ AllAdm # {} => \E r \in AllAdm : r.seq = 2

\* --- Action properties --------------------------------------------------------

\* The canonical mapping row is WRITE-ONCE: once a key is mapped, its row never
\* changes in place; it either stays or leaves and is archived verbatim. So no
\* retry, conflict, quarantine, drop or release re-points it. Only Expire removes
\* a row.
CanonicalStable ==
    [][ \A k \in Keys :
          mapping[k] # NONE =>
              \/ mapping'[k] = mapping[k]
              \/ (mapping'[k] = NONE /\ AdmRec(k) \in expired') ]_vars

\* The admission ordinal and the arrival clock never decrease.
PosMonotone == [][ nextPos' >= nextPos ]_vars
ClockMonotone == [][ clock' >= clock ]_vars

\* Newly committed rows carry ordinals at or above the current counter, with
\* event_id = producer_seq: allocation is monotone in commit order and the two
\* fields are co-monotone.
NewRowsExtend == [][ \A p \in (outbox' \ outbox) : p.eid >= nextPos /\ p.seq = p.eid ]_vars

\* Broker acceptance and observed acknowledgements never regress.
AcceptMonotone == [][ \A e \in Eids : acc'[e] >= acc[e] /\ (acked[e] => acked'[e]) ]_vars

\* THE PURGE COMMITS ITS AUDIT IN THE SAME STEP: every history row that
\* leaves the store is in the audit after that step. Only Purge removes one.
PurgeCommitsItsAudit ==
    [][ /\ disp \ disp' \subseteq audit'
        /\ (disp \ disp' # {}) => audit' = audit \cup (disp \ disp') ]_vars

\* THE AUDIT IS APPEND-ONLY: a purge-audit entry is never removed or rewritten.
AuditIsAppendOnly == [][ audit \subseteq audit' ]_vars

\* spec-internal: comments only; no action, invariant or bound changes.
===============================================================================

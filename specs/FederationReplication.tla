-------------------------- MODULE FederationReplication --------------------------
(*
Trenza federation replication and the DURABLE EXPORT BOUNDARY (PROTOCOL.md §14,
REFERENCE.md §6.5, §14.2).

The aggregator AGG sources from its configured downstream domain LEAF, processing
candidate arrivals through one guarded accept action. Each candidate carries real
identity and its incoming traversal path `[event_id, origin_domain, origin_seq,
path]`. For a LEAF origin event the `event_id` and `origin_seq` are a FIXED
BINDING (`event_id = Eid(origin_seq)`, a distinct id space `N+1..2N`): a candidate
that presents a known id at the wrong sequence — or a sequence under the wrong id
— is a corrupted origin pair and is rejected (§14.3, §14.7).

On accept, the aggregator **adds its own domain (AGG) to the stored path**
(PROTOCOL.md §4.3 `fed_path`, §14.4). The model stores a path as a SET of domains,
so the order of the wire array is not modeled. Loop prevention is a check on the incoming
traversal path: a candidate whose `path` already contains AGG (an event that
traversed AGG and returned) is dropped. Because accept records both the incoming
path and the stored path, `LoopFree` can check the incoming one.

Four accept guards:
  PINNING (origin_domain in Pinned), loop (AGG notin incoming path), binding
  (event_id = Eid(origin_seq)), and order (origin_seq = cursor+1).

V1 FEDERATION IS PINNED PAIRING, AND `fed_path` IS NOT A TRUST CHAIN
(REFERENCE.md §14.2 step 1). A domain accepts an event only from an
`origin_domain` IT HAS PINNED — `Pinned` — and refuses anything else with
`origin_unpinned`, WHOEVER FORWARDED IT. `RelayedUnpinnedCands` is the case that
makes the claim more than a spelling of the source guard: a PEER-origin event
relayed by LEAF, the one domain AGG does pin. Its incoming path contains a pinned
domain and it is still refused, because `broker_sig` is the ORIGIN's and appending
to `fed_path` re-signs nothing. `OnlyPinnedOriginsAccepted` is the invariant; the
mutation that reads the path as a trust chain (accept when ANY domain in the path
is pinned) is its negative. AND A REFUSAL IS NOT A GAP: no refusal advances the
source cursor as if the record had been consumed
(`RefusalNeverAdvancesTheCursor`), so `srcCursor + 1` stays the
next position that is due.

EVERY RECORD CARRIES A DENSE LOCAL `recv_seq` AND AN EXPLICIT BODY LOCATOR
(REFERENCE.md §6.5, §14.2 step 4). `recvSeq` is this domain's acceptance order,
assigned from one counter across BOTH producers of the queue, and it is what the
export barrier orders by; `origin_seq` is the ORIGIN's identity and is never used
as a local position. The BODY LOCATOR is stored, not derived: a locally admitted
event's body is in `_trenza.log` at `log_seq`, a sourced one's is in the
per-source stream at `src_seq`, and exactly one of the two columns is set
(`ExactlyOneBodyLocator`, `LocatorMatchesProvenance`). `ReadBody` is the delivery
read — a direct get by sequence on the stream the locator names — and
`DeliveryReadsTheLocatedBody` says it returns THIS record's event_id. Delivery that
treats `origin_seq` as a body locator and direct-gets `_trenza.log` at it can hand a
sourced record a LOCALLY ADMITTED event's body.

THE EXPORT IS A TWO-STEP COMMIT, NOT A BARE WRITE (REFERENCE.md §14.2 step 4).
Finalizing a record and publishing it to this domain's export stream
`_trenza.fed.<tok(domain)>.>` are SEPARATE durable steps, and the model carries both:

  1. `AcceptCandidate` — ONE transaction commits the `federated_records` row
     holding the accepted bytes with `export_state = "pending"`, together with the
     advanced source cursor. It publishes NOTHING.
  2. `ExportSubmit` / `ExportPublishNew` / `ExportPublishDedup` / `MarkExported` —
     ONE export emitter publishes the row's STORED bytes and only then marks the
     row `exported` with the sequence THE SUBSTRATE ANSWERED WITH (`ackSeq`).

`LocalAccept` is the other producer of the same queue: an event this domain
admitted itself gets its own `pending` row with AGG as the FIRST `fed_path` entry
(§14.2, "locally admitted events use the same row"), takes its `recvSeq` from the
same counter, and is exported by the SAME emitter — one mechanism, one barrier.

BOTH CRASH POINTS ARE MODELED. `ExportCrash` fires with a publication in flight,
so it lands either BEFORE the append (nothing published; the row is still
`pending`) or AFTER it (the bytes are on the stream; the row is still `pending`).
The RESTART BARRIER is the emitter's oldest-pending-first rule: it drains every
`pending` row, in `recvSeq` order, before publishing anything new.

THE DEDUP FENCE IS AN OPERATION THE SUBSTRATE HAS (REFERENCE.md §14.2). JetStream
selects by stream sequence, by subject, by next subject or by time, and NEVER by
an arbitrary body field, so a "direct get by `event_id`" would not be
implementable. The export subject is therefore EVENT-ID-UNIQUE —
`_trenza.fed.<tok(this_domain)>.<event_id>`, modeled as `ExportSubject(e)` — and the
fence is a LAST-BY-SUBJECT DIRECT GET on the record's own subject. `subjLast` is
the stream's last-by-subject index and is the ONLY record of the stream that the
fence reads: `ExportPublishNew` fires on a miss, `ExportPublishDedup` on a hit, and the
sequence the substrate answered with — the PubAck's, or the direct get's — is
carried in `ackSeq` and is what `MarkExported` stores, so the mark is not an
oracle either. The SUBJECT-UNIQUENESS ASSUMPTION IS EXPLICIT:
`ExportSubjectsAreUnique` says two distinct events never share an export subject
and `LastBySubjectIsThisRecordsSequence` says the last message on an event's
subject is that event's own publication. The negative is a subject that drops the
`event_id`: the fence then finds ANOTHER record's message and marks a record
`exported` that never left the domain.

WHAT THE EXPORTED BYTES CARRY IS A WIRE FACT. `pubPath` records the path of the
envelope actually placed on the export stream, not the path in the local row:
loop prevention only works if the NEXT domain sees this one
(PROTOCOL.md §14.4), so `PublishedCarriesThisDomain` is checked over the
published bytes. `ReturnedCands` closes that loop inside the model — a candidate
built from an envelope THIS domain published, available to AGG, which the loop
guard makes inadmissible (the A -> B -> C -> B return).

THE CURSOR AND THE ROW COMMIT TOGETHER. The cursor is committed WITH the
`pending` row, before the export, so it can stand past a record that is not yet
exported. The rule of §14.2, which the model checks, is that the cursor never
advances past a record that is not DURABLY QUEUED for export
(`CursorCoversOnlyRecordedRecords`). A reconnecting
aggregator therefore never skips a record: everything up to the cursor is either
`pending` (queued, and the barrier will publish it) or `exported`.

Checked invariants: TypeOK, OnlyPinnedOriginsAccepted, OriginFactsPreserved,
BindingSound, ContiguousNoGap, EventIdInjective, NoDuplicateSeq, LoopFree,
PathAppendsAgg, RecvSeqInjective, RecvSeqIsDense, ExactlyOneBodyLocator,
LocatorMatchesProvenance, DeliveryReadsTheLocatedBody, CursorSound,
RowExistsForEveryRecord, CursorCoversOnlyRecordedRecords, ExportSubjectsAreUnique,
LastBySubjectIsThisRecordsSequence, AnswerNamesThisRecord,
ExportedImpliesPublished, NoRecordExportedTwice, PublishedImpliesRecorded,
ExportSeqOnlyWhenExported, ExportSeqInjective, PublishedCarriesThisDomain,
ExportOrderMatchesAcceptance.
Checked action property: RefusalNeverAdvancesTheCursor.
Checked liveness (under `FairSpec`'s declared weak fairness of the four emitter
steps): EveryPendingRecordIsExported.

REFERENCES:
  - docs/models/federation-replication.md
*)
EXTENDS Naturals

CONSTANTS N,         \* origin events produced by the leaf
          MaxDrop,   \* bound on recorded rejections per class
          MaxLocal,  \* locally admitted events (the other producer of the queue)
          MaxCrash   \* bound on export-emitter crashes

VARIABLES
    leafProduced, aggLog, locLog, srcCursor, recvNext,
    loopDrops, unpinnedDrops, corruptDrops, gapDrops,
    expState,     \* AllIds -> "none" | "pending" | "exported" : federated_records
    expSeq,       \* AllIds -> the export locator, assigned at the `exported` mark
    pubSeq,       \* AllIds -> the sequence the EXPORT STREAM assigned (0 = absent)
    pubPath,      \* AllIds -> the fed_path of the bytes actually PUBLISHED
    pubCount,     \* AllIds -> appends to the export stream (must stay <= 1)
    nextExpSeq,   \* the next sequence the export stream will assign
    subjLast,     \* Subjects -> the LAST-BY-SUBJECT index of the export stream:
                  \*   the sequence of the newest message on each subject. THE ONLY
                  \*   thing the emitter's dedup fence may read (§14.2).
    inflight,     \* NoId | AllIds : the row the emitter is publishing
    answered,     \* the emitter holds the stream's answer for the submission
    ackSeq,       \* the sequence the substrate ANSWERED with — the PubAck's on a
                  \*   fresh append, the direct get's on a dedup hit
    crashes, locals,
    rdId,         \* NoId | AllIds : history — the record whose body was read
    rdGot         \* NoId | AllIds : history — the event the read actually returned

vars == <<leafProduced, aggLog, locLog, srcCursor, recvNext,
          loopDrops, unpinnedDrops, corruptDrops, gapDrops,
          expState, expSeq, pubSeq, pubPath, pubCount, nextExpSeq, subjLast,
          inflight, answered, ackSeq, crashes, locals, rdId, rdGot>>

Ids == 1..N
Eid(k) == N + k
AllIds == 1..(2 * N)
LocalIds == 1..MaxLocal          \* disjoint from Eid(1..N) because MaxLocal <= N
Domains == {"LEAF", "PEER", "AGG"}
ExportStates == {"none", "pending", "exported"}
NoId == 0
NoSeq == 0
ExpSeqs == 1..(N + MaxLocal)

\* THE ORIGINS THIS DOMAIN HAS PINNED (REFERENCE.md §14.2 step 1). v1 federation is
\* PINNED PAIRING: the operator provisions one authority key per origin domain the
\* domain federates with, and a record whose `origin_domain` has no pin is refused
\* `origin_unpinned` — whoever forwarded it. AGG pins LEAF and does NOT pin PEER,
\* so a PEER-origin record relayed by LEAF is refused even though LEAF is pinned.
Pinned == {"LEAF"}

\* THE EVENT-ID-UNIQUE EXPORT SUBJECT `_trenza.fed.<tok(this_domain)>.<event_id>`
\* (REFERENCE.md §14.2). The `event_id` is IN THE SUBJECT precisely because
\* JetStream selects by stream sequence, by subject, by next subject or by time and
\* never by an arbitrary body field, so the emitter's fence can be a LAST-BY-SUBJECT
\* DIRECT GET — an operation the substrate actually has.
\* Mutation: drop the `event_id` (publish everything on `_trenza.fed.<tok(domain)>`) ->
\* the subjects collide (ExportSubjectsAreUnique) and the fence answers one record
\* with another record's message (ExportedImpliesPublished).
ExportSubject(e) == <<"AGG", e>>
Subjects == { ExportSubject(e) : e \in AllIds }

\* THE BODY LOCATOR (REFERENCE.md §6.5, §14.2 step 4). A sourced body lives in the
\* PER-SOURCE stream `_trenza.src.<tok(origin_domain)>.>`, a locally admitted one in
\* `_trenza.log`, and the row stores WHICH and AT WHAT SEQUENCE. The per-source
\* stream's numbering is the AGGREGATOR's, not the origin's — it depends on when
\* this domain started sourcing and on what the origin's own log held before the
\* data events — so the model gives it a fixed non-zero offset from `origin_seq`.
\* The particular offset is not the claim; that the two numberings are INDEPENDENT
\* is, which is why `origin_seq` is not a storage locator.
SrcBase == 1
SrcSeqOf(k) == k + SrcBase
LogSeqOf(i) == i
SrcSeqs == (1 + SrcBase)..(N + SrcBase)
LogSeqs == 1..MaxLocal

AcceptedEventIds == { e.event_id : e \in aggLog }
AcceptedSeqs == { e.origin_seq : e \in aggLog }

\* THE `federated_records` ROWS, of both kinds: the finalized sourced records and
\* the locally admitted ones. One queue, one emitter, one barrier (§14.2).
FedRows == aggLog \cup locLog
PathOfId(e) == (CHOOSE x \in FedRows : x.event_id = e).path
Pending == { x \in FedRows : expState[x.event_id] = "pending" }

\* THE TWO BODY STREAMS, read by sequence. `_trenza.log` holds what this domain
\* admitted itself; the per-source stream holds what it sourced. Neither holds the
\* other's records — that is the whole reason the locator names a stream.
LogAt(q) == IF \E x \in locLog : x.log_seq = q
              THEN (CHOOSE x \in locLog : x.log_seq = q).event_id
              ELSE NoId
SrcAt(q) == IF \E e \in aggLog : e.src_seq = q
              THEN (CHOOSE e \in aggLog : e.src_seq = q).event_id
              ELSE NoId
\* THE DELIVERY READ (REFERENCE.md §6.5): a direct get by sequence on the stream
\* THE ROW'S LOCATOR NAMES. Mutation: treat `origin_seq` as a body locator and
\* direct-get `_trenza.log` at it -> a sourced record can be handed a LOCALLY
\* ADMITTED event's body, or nothing (DeliveryReadsTheLocatedBody).
BodyAt(x) == IF x.log_seq # NoSeq THEN LogAt(x.log_seq) ELSE SrcAt(x.src_seq)

\* Candidates offered to AGG. Canonical LEAF events on two paths, a realistic
\* loop candidate (a canonical event whose incoming path already traversed AGG),
\* an UNPINNED origin (directly, and relayed by a pinned partner), and a corrupted
\* pair (a known id at the wrong seq).
LeafDirect  == { [event_id |-> Eid(k), origin_domain |-> "LEAF", origin_seq |-> k, path |-> {"LEAF"}] : k \in 1..leafProduced }
LeafViaPeer == { [event_id |-> Eid(k), origin_domain |-> "LEAF", origin_seq |-> k, path |-> {"LEAF", "PEER"}] : k \in 1..leafProduced }
LoopCands   == { [event_id |-> Eid(k), origin_domain |-> "LEAF", origin_seq |-> k, path |-> {"LEAF", "AGG"}] : k \in 1..leafProduced }
ForgedCands == { [event_id |-> Eid(k), origin_domain |-> "PEER", origin_seq |-> k, path |-> {"PEER"}] : k \in 1..leafProduced }
\* THE RELAY THAT CONFERS NO TRUST (§14.2 step 1). A PEER-origin event forwarded by
\* LEAF — the one domain AGG has pinned. Its incoming path contains a pinned domain
\* and it is still `origin_unpinned`, because `broker_sig` is the ORIGIN's and
\* appending to `fed_path` re-signs nothing. This is what makes
\* `OnlyPinnedOriginsAccepted` more than a spelling of the source guard.
RelayedUnpinnedCands == { [event_id |-> Eid(k), origin_domain |-> "PEER", origin_seq |-> k, path |-> {"PEER", "LEAF"}] : k \in 1..leafProduced }
CorruptCands == { [event_id |-> Eid(k), origin_domain |-> "LEAF", origin_seq |-> j, path |-> {"LEAF"}]
                  : k \in 1..leafProduced, j \in 1..leafProduced } \ LeafDirect
\* THE RETURN HOP, BUILT FROM WHAT THIS DOMAIN PUBLISHED (§14.4). A peer that
\* sources `_trenza.fed.<tok(AGG)>.>` appends itself and may offer the record back;
\* what it presents is the envelope AGG published, path included. Every one of
\* these is inadmissible under the loop guard — which is the whole point of appending the
\* domain to the EXPORTED bytes rather than only to the local row.
ReturnedCands == { [event_id |-> Eid(k), origin_domain |-> "LEAF", origin_seq |-> k,
                    path |-> pubPath[Eid(k)] \cup {"PEER"}]
                   : k \in { j \in 1..N : pubSeq[Eid(j)] # NoSeq } }

Candidates == LeafDirect \cup LeafViaPeer \cup LoopCands \cup ForgedCands
                \cup RelayedUnpinnedCands \cup CorruptCands \cup ReturnedCands

\* Both locator columns are declared NULLABLE on both row shapes, so
\* `ExactlyOneBodyLocator` is a real claim about the rows and not a type fact.
EntryType == [event_id: (N+1)..(2*N), origin_domain: Domains, origin_seq: Ids,
              recvSeq: 1..(N + MaxLocal),
              src_seq: {NoSeq} \cup SrcSeqs, log_seq: {NoSeq} \cup LogSeqs,
              in_path: SUBSET Domains, path: SUBSET Domains]
LocalType == [event_id: LocalIds, recvSeq: 1..(N + MaxLocal),
              src_seq: {NoSeq} \cup SrcSeqs, log_seq: {NoSeq} \cup LogSeqs,
              path: SUBSET Domains]

TypeOK ==
    /\ leafProduced \in 0..N
    /\ srcCursor \in 0..N
    /\ aggLog \subseteq EntryType
    /\ locLog \subseteq LocalType
    /\ recvNext \in 1..(N + MaxLocal + 1)
    /\ loopDrops \in 0..MaxDrop
    /\ unpinnedDrops \in 0..MaxDrop
    /\ corruptDrops \in 0..MaxDrop
    /\ gapDrops \in 0..MaxDrop
    /\ expState \in [AllIds -> ExportStates]
    /\ expSeq \in [AllIds -> {NoSeq} \cup ExpSeqs]
    /\ pubSeq \in [AllIds -> {NoSeq} \cup ExpSeqs]
    /\ pubPath \in [AllIds -> SUBSET Domains]
    /\ pubCount \in [AllIds -> 0..2]
    /\ nextExpSeq \in 1..(N + MaxLocal + 1)
    /\ subjLast \in [Subjects -> {NoSeq} \cup ExpSeqs]
    /\ inflight \in {NoId} \cup AllIds
    /\ answered \in BOOLEAN
    /\ ackSeq \in {NoSeq} \cup ExpSeqs
    /\ crashes \in 0..MaxCrash
    /\ locals \in 0..MaxLocal
    /\ rdId \in {NoId} \cup AllIds
    /\ rdGot \in {NoId} \cup AllIds

Init ==
    /\ leafProduced = 0
    /\ aggLog = {}
    /\ locLog = {}
    /\ srcCursor = 0
    /\ recvNext = 1
    /\ loopDrops = 0
    /\ unpinnedDrops = 0
    /\ corruptDrops = 0
    /\ gapDrops = 0
    /\ expState = [e \in AllIds |-> "none"]
    /\ expSeq = [e \in AllIds |-> NoSeq]
    /\ pubSeq = [e \in AllIds |-> NoSeq]
    /\ pubPath = [e \in AllIds |-> {}]
    /\ pubCount = [e \in AllIds |-> 0]
    /\ nextExpSeq = 1
    /\ subjLast = [q \in Subjects |-> NoSeq]
    /\ inflight = NoId
    /\ answered = FALSE
    /\ ackSeq = NoSeq
    /\ crashes = 0
    /\ locals = 0
    /\ rdId = NoId
    /\ rdGot = NoId

exportVars == <<expState, expSeq, pubSeq, pubPath, pubCount, nextExpSeq, subjLast,
                inflight, answered, ackSeq, crashes>>
dropVars   == <<loopDrops, unpinnedDrops, corruptDrops, gapDrops>>
readVars   == <<rdId, rdGot>>
\* Everything the wire and the emitter own, named once so an action that touches
\* neither can say so in one line.
wireVars   == <<pubSeq, pubPath, pubCount, nextExpSeq, subjLast>>

LeafProduce ==
    /\ leafProduced < N
    /\ leafProduced' = leafProduced + 1
    /\ UNCHANGED <<aggLog, locLog, srcCursor, recvNext, dropVars, exportVars,
                   locals, readVars>>

\* Accept a candidate only when it is a LEAF origin, its incoming path does not
\* contain AGG (loop), its id/seq binding is canonical, and its seq is the next
\* contiguous one. Origin facts are preserved; the aggregator appends AGG to the
\* stored traversal path and assigns a local recvSeq.
\* ONE TRANSACTION, AND IT PUBLISHES NOTHING (§14.2 step 4): it commits the
\* `federated_records` row with `export_state = "pending"` — the accepted bytes,
\* the appended path — TOGETHER WITH the advanced source cursor. The export is the
\* emitter's separate durable step below.
\* Mutation: advance the cursor without committing the row (a bare
\* write, where the export races the transaction) -> the cursor passes a record
\* nothing is queued for (CursorCoversOnlyRecordedRecords).
\* Mutation: read `fed_path` as a TRUST CHAIN — accept when ANY domain in the
\* incoming path is pinned (`c.path \cap Pinned # {}`) instead of when the ORIGIN is
\* -> a PEER-origin record relayed by the pinned LEAF is accepted
\* (OnlyPinnedOriginsAccepted).
AcceptCandidate ==
    /\ \E c \in Candidates :
          /\ c.origin_domain \in Pinned          \* PINNING guard (origin_unpinned)
          /\ "AGG" \notin c.path                 \* loop guard (incoming path)
          /\ c.event_id = Eid(c.origin_seq)      \* binding guard (no corrupt pair)
          /\ c.origin_seq = srcCursor + 1        \* order/gap guard
          /\ aggLog' = aggLog \cup
                { [event_id |-> c.event_id, origin_domain |-> c.origin_domain,
                   origin_seq |-> c.origin_seq, recvSeq |-> recvNext,
                   src_seq |-> SrcSeqOf(c.origin_seq), log_seq |-> NoSeq,
                   in_path |-> c.path, path |-> c.path \cup {"AGG"}] }
          /\ expState' = [expState EXCEPT ![c.event_id] = "pending"]
          /\ srcCursor' = c.origin_seq
          /\ recvNext' = recvNext + 1
    /\ UNCHANGED <<leafProduced, locLog, dropVars, expSeq, wireVars,
                   inflight, answered, ackSeq, crashes, locals, readVars>>

\* A LOCALLY ADMITTED EVENT USES THE SAME ROW (§14.2). The acceptance transaction
\* of §9.2 step 6 writes its own `federated_records` row with
\* `export_state = "pending"` and THIS DOMAIN as the first `fed_path` entry, takes
\* its place in the same queue, and is exported by the same emitter.
CanLocalAccept == locals < MaxLocal
LocalAccept ==
    /\ CanLocalAccept
    /\ locLog' = locLog \cup
          { [event_id |-> locals + 1, recvSeq |-> recvNext,
             log_seq |-> LogSeqOf(locals + 1), src_seq |-> NoSeq,
             path |-> {"AGG"}] }
    /\ expState' = [expState EXCEPT ![locals + 1] = "pending"]
    /\ recvNext' = recvNext + 1
    /\ locals' = locals + 1
    /\ UNCHANGED <<leafProduced, aggLog, srcCursor, dropVars, expSeq, wireVars,
                   inflight, answered, ackSeq, crashes, readVars>>

\* EVERY REFUSAL LEAVES THE CURSOR WHERE IT WAS. None of the four drops touches
\* `srcCursor`: a refused record is not consumed, so `srcCursor + 1` stays the next
\* position that is due (`RefusalNeverAdvancesTheCursor`).
\* Mutation: advance the cursor on the `origin_unpinned` refusal, as if the record
\* had been consumed -> the cursor stands past a record nothing recorded
\* (ContiguousNoGap).
DropLoop ==
    /\ loopDrops < MaxDrop
    /\ \E c \in Candidates : "AGG" \in c.path
    /\ loopDrops' = loopDrops + 1
    /\ UNCHANGED <<leafProduced, aggLog, locLog, srcCursor, recvNext, unpinnedDrops,
                   corruptDrops, gapDrops, exportVars, locals, readVars>>

\* `origin_unpinned` (§14.2 step 1): the record names an `origin_domain` this
\* domain has NOT pinned. It is refused whoever forwarded it — including a relay
\* from LEAF, which this domain does pin.
DropUnpinnedOrigin ==
    /\ unpinnedDrops < MaxDrop
    /\ \E c \in Candidates : c.origin_domain \notin Pinned
    /\ unpinnedDrops' = unpinnedDrops + 1
    /\ UNCHANGED <<leafProduced, aggLog, locLog, srcCursor, recvNext, loopDrops,
                   corruptDrops, gapDrops, exportVars, locals, readVars>>

DropCorrupt ==
    /\ corruptDrops < MaxDrop
    /\ \E c \in Candidates : c.origin_domain \in Pinned /\ "AGG" \notin c.path /\ c.event_id # Eid(c.origin_seq)
    /\ corruptDrops' = corruptDrops + 1
    /\ UNCHANGED <<leafProduced, aggLog, locLog, srcCursor, recvNext, loopDrops,
                   unpinnedDrops, gapDrops, exportVars, locals, readVars>>

DropGap ==
    /\ gapDrops < MaxDrop
    /\ \E c \in Candidates :
          c.origin_domain \in Pinned /\ "AGG" \notin c.path
          /\ c.event_id = Eid(c.origin_seq) /\ c.origin_seq > srcCursor + 1
    /\ gapDrops' = gapDrops + 1
    /\ UNCHANGED <<leafProduced, aggLog, locLog, srcCursor, recvNext, loopDrops,
                   unpinnedDrops, corruptDrops, exportVars, locals, readVars>>

\* --- The delivery read (§6.5) ---------------------------------------------------

\* DELIVERY LOADS A BODY BY DIRECT GET ON THE STREAM THE LOCATOR NAMES. `rdId` and
\* `rdGot` are HISTORY VARIABLES: the record the read asked for, and the event the
\* read actually returned. In the unmutated model `rdGot = rdId` always, so they
\* cost no reachable states beyond the read's own choice; their value is that a
\* mutation which resolves the body the wrong way leaves the observer behind to
\* contradict it.
CanReadBody == FedRows # {}
ReadBody ==
    /\ \E x \in FedRows :
          /\ rdId' = x.event_id
          /\ rdGot' = BodyAt(x)
    /\ UNCHANGED <<leafProduced, aggLog, locLog, srcCursor, recvNext, dropVars,
                   exportVars, locals>>

\* --- The export emitter and its restart barrier (§14.2) -------------------------

\* THE BARRIER. The single emitter takes the OLDEST `pending` row — of either kind
\* — and never a newer one, which is exactly "drains every pending row before it
\* publishes anything new". After a restart the oldest pending row is the one the
\* crash interrupted, so the barrier and the re-drive are the same rule.
\* Mutation: take ANY pending row -> the export stream's order stops matching the
\* order records were accepted in (ExportOrderMatchesAcceptance).
OldestPending(x) == x \in Pending /\ \A y \in Pending : x.recvSeq <= y.recvSeq
CanExportSubmit == inflight = NoId /\ Pending # {}
ExportSubmit ==
    /\ CanExportSubmit
    /\ \E x \in Pending :
          /\ OldestPending(x)
          /\ inflight' = x.event_id
    /\ answered' = FALSE
    /\ ackSeq' = NoSeq
    /\ UNCHANGED <<leafProduced, aggLog, locLog, srcCursor, recvNext, dropVars,
                   expState, expSeq, wireVars, crashes, locals, readVars>>

\* THE APPEND. The emitter publishes the row's STORED bytes — its stored path
\* included — on `ExportSubject(inflight)`, and the stream assigns the sequence that
\* becomes the EXPORT locator (distinct from the row's BODY locator above).
\* Mutation: publish `in_path` (the envelope as received) instead of the stored
\* path -> the local row still shows the appended domain but the WIRE copy does
\* not, and a downstream domain cannot see this one (PublishedCarriesThisDomain).
\* The FENCE MISSED: nothing is on this record's export subject, so the emitter
\* appends. The stream assigns the sequence, the PubAck carries it back (`ackSeq`),
\* and the last-by-subject index now points at this message.
CanExportPublishNew ==
    inflight # NoId /\ ~answered /\ subjLast[ExportSubject(inflight)] = NoSeq
ExportPublishNew ==
    /\ CanExportPublishNew
    /\ pubSeq' = [pubSeq EXCEPT ![inflight] = nextExpSeq]
    /\ pubPath' = [pubPath EXCEPT ![inflight] = PathOfId(inflight)]
    /\ pubCount' = [pubCount EXCEPT ![inflight] = @ + 1]
    /\ subjLast' = [subjLast EXCEPT ![ExportSubject(inflight)] = nextExpSeq]
    /\ nextExpSeq' = nextExpSeq + 1
    /\ ackSeq' = nextExpSeq
    /\ answered' = TRUE
    /\ UNCHANGED <<leafProduced, aggLog, locLog, srcCursor, recvNext, dropVars,
                   expState, expSeq, inflight, crashes, locals, readVars>>

\* THE LAST-BY-SUBJECT DIRECT GET (§14.2). A re-drive after a crash between the
\* append and the `exported` mark issues a direct get on THIS RECORD'S OWN EXPORT
\* SUBJECT — an operation JetStream has, unlike a get by an arbitrary body field —
\* and a hit means the record was already published, so it appends NOTHING and
\* carries the RETURNED sequence back in `ackSeq` for the mark below.
\* Mutation: drop this path (always append) -> the record is exported twice
\* (NoRecordExportedTwice). Mutation: make the subject per-domain instead of
\* event-id-unique -> the fence hits ANOTHER record's message
\* (ExportSubjectsAreUnique, then ExportedImpliesPublished).
CanExportPublishDedup ==
    inflight # NoId /\ ~answered /\ subjLast[ExportSubject(inflight)] # NoSeq
ExportPublishDedup ==
    /\ CanExportPublishDedup
    /\ ackSeq' = subjLast[ExportSubject(inflight)]
    /\ answered' = TRUE
    /\ UNCHANGED <<leafProduced, aggLog, locLog, srcCursor, recvNext, dropVars,
                   expState, expSeq, wireVars, inflight, crashes, locals, readVars>>

\* The row is marked `exported` with THE SEQUENCE THE SUBSTRATE ANSWERED WITH —
\* the PubAck's on a fresh append, the direct get's on a dedup hit. The mark reads
\* `ackSeq` and never `pubSeq`: `pubSeq` is the model's record of the wire, not
\* something the emitter can consult. Mutation: mark without the stream's answer
\* -> a row claims an export that never happened (ExportedImpliesPublished).
CanMarkExported == inflight # NoId /\ answered
MarkExported ==
    /\ CanMarkExported
    /\ expState' = [expState EXCEPT ![inflight] = "exported"]
    /\ expSeq' = [expSeq EXCEPT ![inflight] = ackSeq]
    /\ inflight' = NoId
    /\ answered' = FALSE
    /\ ackSeq' = NoSeq
    /\ UNCHANGED <<leafProduced, aggLog, locLog, srcCursor, recvNext, dropVars,
                   wireVars, crashes, locals, readVars>>

\* BOTH CRASH POINTS. The emitter dies with a publication in flight: before the
\* append (nothing was published) or after it (`answered`, the bytes are on the
\* stream). Nothing durable is lost — the `pending` row survives, and it is still
\* the oldest, so the barrier re-drives exactly it.
CanExportCrash == crashes < MaxCrash /\ inflight # NoId
ExportCrash ==
    /\ CanExportCrash
    /\ inflight' = NoId
    /\ answered' = FALSE
    /\ ackSeq' = NoSeq
    /\ crashes' = crashes + 1
    /\ UNCHANGED <<leafProduced, aggLog, locLog, srcCursor, recvNext, dropVars,
                   expState, expSeq, wireVars, locals, readVars>>

Enabled_Any ==
    \/ leafProduced < N
    \/ (\E c \in Candidates : c.origin_domain \in Pinned /\ "AGG" \notin c.path
            /\ c.event_id = Eid(c.origin_seq) /\ c.origin_seq = srcCursor + 1)
    \/ CanLocalAccept
    \/ (loopDrops < MaxDrop /\ \E c \in Candidates : "AGG" \in c.path)
    \/ (unpinnedDrops < MaxDrop /\ \E c \in Candidates : c.origin_domain \notin Pinned)
    \/ (corruptDrops < MaxDrop /\ \E c \in Candidates : c.origin_domain \in Pinned /\ "AGG" \notin c.path /\ c.event_id # Eid(c.origin_seq))
    \/ (gapDrops < MaxDrop /\ \E c \in Candidates : c.origin_domain \in Pinned /\ "AGG" \notin c.path
            /\ c.event_id = Eid(c.origin_seq) /\ c.origin_seq > srcCursor + 1)
    \/ CanReadBody
    \/ CanExportSubmit
    \/ CanExportPublishNew
    \/ CanExportPublishDedup
    \/ CanMarkExported
    \/ CanExportCrash

Done == ~Enabled_Any /\ UNCHANGED vars

Next ==
    \/ LeafProduce \/ AcceptCandidate \/ LocalAccept
    \/ DropLoop \/ DropUnpinnedOrigin \/ DropCorrupt \/ DropGap
    \/ ReadBody
    \/ ExportSubmit \/ ExportPublishNew \/ ExportPublishDedup \/ MarkExported
    \/ ExportCrash
    \/ Done

Spec == Init /\ [][Next]_vars

\* THE FAIRNESS THE EXPORT CLAIM NEEDS, DECLARED (§14.2). Weak fairness of the
\* emitter's four steps — it runs, drains and marks — and NOTHING else: no
\* fairness asserts that a candidate arrives or that a record is ever accepted.
\* "Every accepted record is eventually exported" is therefore a claim about the
\* emitter running, with a bounded number of crashes (`MaxCrash`).
Fairness ==
    /\ WF_vars(ExportSubmit)
    /\ WF_vars(ExportPublishNew)
    /\ WF_vars(ExportPublishDedup)
    /\ WF_vars(MarkExported)

FairSpec == Spec /\ Fairness

\* --- Invariants -------------------------------------------------------------

\* V1 FEDERATION IS PINNED PAIRING (§14.2 step 1). Every accepted record names an
\* `origin_domain` this domain has PINNED — and that is a fact about the ORIGIN,
\* not about the peer that handed the record over: `RelayedUnpinnedCands` offers a
\* PEER-origin record forwarded by the pinned LEAF, and it is refused
\* `origin_unpinned`. `fed_path` is loop prevention, never a trust chain.
\* Mutation: accept when any domain in the incoming path is pinned.
OnlyPinnedOriginsAccepted == \A e \in aggLog : e.origin_domain \in Pinned

OriginFactsPreserved ==
    \A e \in aggLog :
        /\ e.origin_domain \in Pinned
        /\ e.origin_seq \in 1..leafProduced
        /\ e.event_id \in (N+1)..(2*N)

\* The origin id/seq binding is preserved: no corrupted pair is ever accepted.
BindingSound == \A e \in aggLog : e.event_id = Eid(e.origin_seq)

ContiguousNoGap == AcceptedSeqs = 1..srcCursor

EventIdInjective == \A e1 \in aggLog, e2 \in aggLog : (e1 # e2) => (e1.event_id # e2.event_id)

NoDuplicateSeq == \A e1 \in aggLog, e2 \in aggLog : (e1 # e2) => (e1.origin_seq # e2.origin_seq)

\* No event whose INCOMING traversal path already contained AGG is accepted
\* (loop prevention on the real traversal path). `ReturnedCands` makes this a
\* claim about the domain's OWN published envelopes coming back, not only about
\* fabricated ones.
LoopFree == \A e \in aggLog : "AGG" \notin e.in_path

\* The stored path is the incoming path plus this domain (sets, so no order).
PathAppendsAgg == \A e \in aggLog : ("AGG" \in e.path) /\ (e.path = e.in_path \cup {"AGG"})

\* LOCAL ORDER (§6.5). One `recvSeq` per row, across BOTH producers of the queue,
\* and dense — this domain's acceptance order, which is what makes "the oldest
\* pending row" a total order the barrier can drain in, and what delivery orders by.
\* `origin_seq` is the ORIGIN's identity and is never a local position.
RecvSeqInjective ==
    \A x \in FedRows, y \in FedRows : (x # y) => (x.recvSeq # y.recvSeq)
RecvSeqIsDense == { x.recvSeq : x \in FedRows } = 1..(recvNext - 1)

\* --- The body locator (§6.5) ----------------------------------------------------

\* EVERY ACCEPTED RECORD CARRIES EXACTLY ONE BODY LOCATOR. Both columns are
\* nullable on both row shapes (TypeOK), so this is a claim about the rows: a
\* record's body is in `_trenza.log` or in the per-source stream, never in both and
\* never in neither.
ExactlyOneBodyLocator ==
    \A x \in FedRows : (x.log_seq = NoSeq) # (x.src_seq = NoSeq)

\* ... AND THE LOCATOR MATCHES THE RECORD'S PROVENANCE. A sourced record's body is
\* in the per-source stream at the sequence THAT stream assigned — never in
\* `_trenza.log`, which a sourced body never enters (§14.2) — and a locally
\* admitted one's is in `_trenza.log` at its own log sequence.
LocatorMatchesProvenance ==
    /\ \A e \in aggLog : e.src_seq = SrcSeqOf(e.origin_seq) /\ e.log_seq = NoSeq
    /\ \A x \in locLog : x.log_seq = LogSeqOf(x.event_id) /\ x.src_seq = NoSeq

\* A READ THROUGH THE STORED LOCATOR RETURNS THIS RECORD'S EVENT_ID.
\* Mutation: resolve the body from `origin_seq` in `_trenza.log` -> a sourced
\* record can be handed a locally admitted event's body, or nothing at all.
DeliveryReadsTheLocatedBody == rdId # NoId => rdGot = rdId

CursorSound == srcCursor <= leafProduced

\* --- The export boundary (§14.2) ------------------------------------------------

\* A `federated_records` row exists exactly for the records that were accepted:
\* the export state IS the row.
RowExistsForEveryRecord ==
    \A e \in AllIds :
        (expState[e] # "none") <=> (\E x \in FedRows : x.event_id = e)

\* THE CURSOR NEVER PASSES A RECORD THAT IS NOT DURABLY QUEUED FOR EXPORT
\* (§14.2). The cursor is committed WITH the row, so everything up to it is
\* `pending` or `exported` — never absent. That is what "a reconnecting aggregator
\* never skips a record" rests on (see the header).
CursorCoversOnlyRecordedRecords ==
    \A k \in 1..srcCursor : expState[Eid(k)] \in {"pending", "exported"}

\* THE SUBJECT-UNIQUENESS ASSUMPTION, MADE EXPLICIT (§14.2). The whole fence rests
\* on it: two distinct events NEVER share an export subject, which is what makes a
\* last-by-subject direct get a statement about THIS record. Mutation: drop the
\* `event_id` from `ExportSubject`.
ExportSubjectsAreUnique ==
    \A e1 \in AllIds, e2 \in AllIds : (e1 # e2) => ExportSubject(e1) # ExportSubject(e2)

\* ... AND THE INDEX THE FENCE READS SAYS SO. The last message on an event's export
\* subject is that event's own publication — absent while it has not been
\* published. This is the operational form of the assumption above: it is exactly
\* what lets `ExportPublishDedup` conclude "already published" from a hit.
LastBySubjectIsThisRecordsSequence ==
    \A e \in AllIds : subjLast[ExportSubject(e)] = pubSeq[e]

\* THE ANSWER THE EMITTER CARRIES IS THIS RECORD'S OWN SEQUENCE — whether it came
\* from the PubAck or from the direct get — so `MarkExported` stores a locator that
\* belongs to the row it marks.
AnswerNamesThisRecord ==
    (inflight # NoId /\ answered) => ackSeq = pubSeq[inflight]

\* A row is `exported` only after the bytes are on the export stream, and its
\* export locator is the sequence THAT stream assigned.
ExportedImpliesPublished ==
    \A e \in AllIds :
        expState[e] = "exported" => pubSeq[e] # NoSeq /\ expSeq[e] = pubSeq[e]

\* AT MOST ONCE ON THE WIRE. No record is appended to the export stream twice,
\* whether a crash lands before or after the append — the direct get is what makes the
\* re-drive idempotent.
NoRecordExportedTwice == \A e \in AllIds : pubCount[e] <= 1

\* Nothing reaches the export stream that is not a committed row: the emitter
\* publishes FROM the row, never around it.
PublishedImpliesRecorded ==
    \A e \in AllIds : pubSeq[e] # NoSeq => expState[e] # "none"

\* `export_seq` is NULL until the emitter marks the row `exported` (§9.3, the column).
ExportSeqOnlyWhenExported ==
    \A e \in AllIds : expState[e] # "exported" => expSeq[e] = NoSeq

\* No two records claim the same export sequence (one stream incarnation here).
ExportSeqInjective ==
    \A e1 \in AllIds, e2 \in AllIds :
        (e1 # e2 /\ expSeq[e1] # NoSeq /\ expSeq[e2] # NoSeq)
          => expSeq[e1] # expSeq[e2]

\* EVERY COPY THAT LEAVES THIS DOMAIN CARRIES THIS DOMAIN (PROTOCOL.md §14.4,
\* REFERENCE.md §14.2 step 3). This is the WIRE fact, checked over the published
\* bytes and not over the local row: it is what lets the next domain's identical
\* loop guard refuse the return hop, so A -> B -> C -> B cannot close.
\* Mutation: publish the received path instead of the stored one.
PublishedCarriesThisDomain ==
    \A e \in AllIds : pubSeq[e] # NoSeq => "AGG" \in pubPath[e]

\* THE BARRIER'S ORDER. The export stream carries the records in the order they
\* were accepted, for each pair that is published. The oldest-pending rule is the
\* guard of `ExportSubmit`.
ExportOrderMatchesAcceptance ==
    \A x \in FedRows, y \in FedRows :
        (pubSeq[x.event_id] # NoSeq /\ pubSeq[y.event_id] # NoSeq
           /\ x.recvSeq < y.recvSeq)
          => pubSeq[x.event_id] < pubSeq[y.event_id]

\* --- Action property --------------------------------------------------------

\* A REFUSAL IS NOT A GAP (§14.2 step 1-2). When the source cursor changes, its new
\* position is the `origin_seq` of a record in the accepted log. The `Drop*` actions
\* leave the cursor unchanged.
\* Mutation: advance the cursor on the `origin_unpinned` refusal.
RefusalNeverAdvancesTheCursor ==
    [][ (srcCursor' # srcCursor) => \E e \in aggLog' : e.origin_seq = srcCursor' ]_vars

\* --- Liveness (§14.2) -------------------------------------------------------

\* EVERY ACCEPTED RECORD IS EVENTUALLY EXPORTED, EXACTLY ONCE. "Eventually" is
\* this property, under the declared fairness of the emitter; "at most once" is
\* `NoRecordExportedTwice` above. Together they are §14.2's claim that a
\* reconnecting aggregator neither skips a record nor exports one twice.
EveryPendingRecordIsExported ==
    \A e \in AllIds : (expState[e] = "pending") ~> (expState[e] = "exported")

\* spec-internal: comments only; no action, invariant or bound changes.
===============================================================================

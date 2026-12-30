---------------------------- MODULE OutboxDrainer ----------------------------
(*
The Trenza reference drainer: at most ONE lock holder per outbox store, by
an OS ADVISORY LOCK on the store; the durable outbox entry states; a blocked
head; quarantine; the audited purge of rejected rows; and operator resequencing
under a new epoch.
(REFERENCE.md §8.3 Binding 4; PROTOCOL.md §3.3 resequencing, §7.1 compaction
authority, §8.2 commit-before-send, §9 two-phase admission, §10.3 the acceptance
index, §10.4 quarantine.)

TWO CONTENDERS, ONE LOCK. `Drainers` = {1, 2}: `trenza daemon` and the
opportunistic drain of `trenza send`. `holders` is a SET, so "at most one
drainer holds the lock" is a checked invariant rather than a typing accident.
`AcquireLock` is the NON-BLOCKING try-lock: enabled only when the lock is free.
`TryLockFails` is its other outcome — the contender has already committed and
simply returns, writing nothing. `ReleaseLock` ends a drain session;
`HolderDeath` models process death, where the OS drops the advisory lock (the
takeover path) and the in-flight publish — or its reply — is lost.

THE BROKER IS ABSTRACTED TO ITS DURABLE OUTCOME. `res[i]` stands for the
exact-result tombstone of the acceptance index (§10.3): "none" until the broker
records one, then "accepted" or "rejected", write-once. `advances[i]` counts how
often entry i moved the broker's contiguity cursor. The model complements
`OutboxReplay.tla`, which checks the admission side (dedup by `event_id`, the
two-phase rule, the epoch transition, the registry); no formal refinement
connects the two. Here the broker appears only as: an at-most-once durable
outcome per `event_id`, a cursor that advances only on the epoch opener or a
Phase B outcome, and a Phase A failure that writes nothing. `HeadIsNextPosition`
checks that a fresh in-flight entry is at the exact next position.

THE LOST REPLY. `BrokerAccept` / `BrokerReject` record the broker's durable
outcome and leave the reply in flight; `RecordOutcome` is the drainer learning
it. A `HolderDeath` between the two loses the reply, but not the outcome. After a
takeover and a re-publish, the SAME `RecordOutcome` reads `res` and does not
advance the cursor again.

DURABLE ENTRY STATES. `queued` -> `persisted_local`, then optionally
`replicated_upstream`, then `compacted` (§7.1: only by the lock holder, only
after a compaction-authorizing ack — `policy` selects which states authorize).
The other states:

  - `rejected`    a permanent PHASE B rejection. The broker recorded a rejected
                  tombstone AND advanced contiguity, so the drainer marks the
                  entry and continues with N + 1 (§9). Terminal FOR THE DRAINER,
                  but not a dead end for the store: `Purge` is its legal exit.
  - `purged`      `trenza outbox purge --rejected [--before <t>] --note <note>`:
                  the AUDITED operator purge that deletes rejected rows — and
                  ONLY rejected rows. Without it a stream that keeps producing
                  permanently-rejected events fills the store with entries that
                  have no legal way out and still count against the outbox bound
                  (§12.1). It is safe because the EVIDENCE IS BROKER-SIDE: the
                  broker holds the rejected tombstone (§10.3) and has already
                  advanced contiguity, so the client-side bytes are not part of
                  a later replay answer. `PurgeChangesNothingElse` checks that
                  `advances` and the registry cursor stay the same.
  - `blocked`     the head failed PHASE A permanently (`principal_mismatch`,
                  `host_mismatch`, a registry conflict, `authority_invalid`, an
                  unreconcilable stale/gap). Nothing was recorded and contiguity
                  did not advance, so no successor can be admitted in that epoch: a
                  blocked head STOPS THE STREAM (the `~Blocked` guard on
                  `Publish`).
  - `quarantined` a `queued` or `blocked` entry of the previous epoch after the
                  after-expiry re-baseline (§10.4). Operator release or drop only.
  - `dropped` / `released`  the operator's terminal dispositions, RETAINED AS
                  HISTORY: the row is the audit row of the disposition and still
                  counts against the outbox bound (§12.1).
  - `history_purged`  `trenza outbox purge --history [--before <t>] --note <note>`:
                  the AUDITED operator purge of history rows, and
                  ONLY those. It is the exit a history row would otherwise not
                  have, so a store does not lose a slice of its bound for good
                  with every disposition. In an ordinary store a history row is
                  eligible once no live copy remains on its release chain; the
                  bridge store adds that its mapping row has actually expired,
                  which is `Ingress.tla`'s.

THE AUDIT IS DURABLE, AND IT IS PART OF THE SAME TRANSACTION (§8.3). A purge that
deleted the only record of itself would not be an audit at all, so the deletion
and an APPEND-ONLY `purge_audit` row are committed together: `audN` counts the
rows and `audRow[k]` is the k-th row's set of removed `event_id`s. `Purge` writes
exactly one row naming exactly the entries it deleted, and
`PurgedRowsHaveDurableAudit` is the claim that outlives them — every purged entry
is named by a row that is still there. `Drop` needs no such table: a dropped entry
SURVIVES as `dropped` and carries its note in its own `audit_note` column, so the
purges are the dispositions that destroy their own subject. `PurgeHistory` writes
the same kind of row for the history rows it removes; in the real row it also
carries each removed row's disposition (state, `released_as`, `disposed_at`,
`disposed_by`, `audit_note`), so the operator who disposed of an entry outlives
the entry.

RESEQUENCING (§3.3). After the cause is fixed, the operator prepares a new epoch
with a signed `stream.start` at `(last_epoch + 1, 1)` and either re-signs the
blocked entry (`Resequence`) or drops it with an audit note
(`ResequenceDrop`). The entries that are then `queued` take
`producer_seq = 2, 3, ...` IN COMMIT ORDER. `OpenEpoch` then opens the epoch at
the broker. Resequencing needs the signing key, so it is a sender-mode
operator command, never the key-less drainer (REFERENCE.md §8.3). The model has
no keys: only the two resequencing actions rewrite `sq`.

Abstractions (stated, not hidden): the N outbox entries are already committed at
`Init` — client-side enqueue takes a DIFFERENT lock (the per-store SQLite write
lock, one transaction per enqueue) and is not modeled; `OpenEpoch` publishes the
epoch's already-signed `stream.start` and takes its acceptance in one step (that
admission is `OutboxReplay.tla`'s); upstream durability (`Replicate`) is an
observed broker fact, not a drainer step; a released entry's replacement event
(a new `event_id`, linked by the held row's `released_as` and, on a native
event, by `causation_id` = the quarantined one — never on an `external.*` event,
whose replacement, link and mapping lifecycle are `Ingress.tla`'s) is
outside the modeled entry set, so here a history row's own state is the guard
(for rows that a bridge mapping reaches, `Ingress.tla` checks settlement and the
expiry of the mapping); a Phase A failure records nothing at the broker, and after
a lost Phase A reply the broker evaluates the re-publish again; the
purge takes the store's SQLite WRITE lock like any other client-side write
(§8.4), not the drain lock, and is modeled without a lock guard because a
`rejected` row is never the in-flight candidate — `RecordOutcome` clears
`inflight` in the same step that marks it; one `Purge` step is one invocation of
the command, which deletes any non-empty set of the rejected rows (the set
abstracts the `--before` cutoff), under one audit row; that row's other
columns — the operator's note, the cutoff, the time, the operator identity — are
abstracted away, because what the claim needs from the model is that the row
EXISTS, is append-only, and NAMES every removed entry.

LIVENESS IS NOT CLAIMED HERE. The model carries no fairness constraints and
proves safety only. What it does show about the purge is a REACHABILITY fact,
not a fairness one: a store whose rows are all `rejected` can be returned to
empty by one audited command (`RejectedRows = {}` with every entry `purged`), so
`rejected` has a legal exit — nothing forces the operator to take it. The honest
liveness statement of Binding 4, and the assumptions it needs, are in the prose
partner.

Checked invariants: TypeOK, AtMostOneHolder, AdvanceAtMostOnce,
StateMatchesOutcome, PurgedRowsHaveDurableAudit, BlockedWroteNothing,
CompactedImpliesAuthorized, BlockedStopsStream, OrderPreserved,
HeadIsNextPosition, CursorCountsAdvances.
Checked action properties: NoEntryLost, PublishRequiresLock,
CompactionRequiresLock, CompactionRequiresAuthorizingAck, PhaseAAdvancesNothing,
OutcomeWriteOnce, ClientEpochMonotone, EpochAdvanceKeepsEveryEntry,
ResequenceRestoresContiguity, OnlyOperatorRenumbers, PurgeRemovesOnlyRejected,
HistoryPurgeRemovesOnlyHistory, PurgeCommitsItsAudit, AuditIsAppendOnly,
PurgeChangesNothingElse.

REFERENCES:
  - docs/models/outbox-drainer.md
*)
EXTENDS Naturals, FiniteSets

CONSTANTS N,         \* outbox entries, indexed 1..N in COMMIT order
          MaxEpoch,  \* stream_epoch space 1..MaxEpoch (also bounds epoch advances)
          MaxCrash,  \* bound on lock-holder deaths
          MaxOper,   \* bound on operator release / drop / purge / history-purge commands
          MaxProbe   \* bound on no-write outcomes (try-lock failure, transient reject)

Drainers == {1, 2}    \* 1 = `trenza daemon`, 2 = the opportunistic drain of `trenza send`
Entries == 1..N
\* One append-only `purge_audit` row per purge invocation (§8.3), so the audit
\* table is bounded by the same operator-command budget as the purges themselves.
AuditRows == 1..MaxOper
Epochs == 1..MaxEpoch
Seqs == 1..(N + 1)    \* seq 1 is the epoch's stream.start; data occupies 2..N+1
NoEntry == 0

\* The store's live rungs (the entry is still in the outbox and still moving) and
\* the terminal dispositions. `compacted` is the successful exit (§7.1).
LiveStates == {"queued", "persisted_local", "replicated_upstream"}
TerminalStates == {"compacted", "rejected", "blocked", "quarantined",
                   "dropped", "released", "purged", "history_purged"}
\* The retained history rows: an operator disposition kept as its own audit row.
HistoryStates == {"dropped", "released"}
AllStates == LiveStates \cup TerminalStates

VARIABLES
    holders,    \* set of drainers holding the OS advisory lock on the store
    st,         \* Entries -> AllStates : the durable entry state
    ep,         \* Entries -> Epochs : the entry's stream_epoch
    sq,         \* Entries -> Seqs : the entry's producer_seq
    res,        \* Entries -> "none" | "accepted" | "rejected" : the broker's tombstone
    advances,   \* Entries -> 0..2 : how often the entry moved the contiguity cursor
    repl,       \* Entries -> BOOLEAN : upstream durability observed
    inflight,   \* NoEntry | Entries : the entry published, reply not yet recorded
    regEpoch,   \* broker registry cursor: last_epoch (0 = no baseline)
    regSeq,     \* broker registry cursor: last_seq
    curEpoch,   \* the client's current stream_epoch
    opened,     \* the current epoch's stream.start has been accepted
    policy,     \* "local" | "upstream" : which rung authorizes compaction (§7.1)
    audN,       \* purge_audit rows written so far (append-only)
    audRow,     \* AuditRows -> SUBSET Entries : the event_ids each row names
    crashes,    \* lock-holder deaths so far
    opers,      \* operator release / drop / purge / history-purge commands so far
    probes      \* no-write outcomes so far

vars == <<holders, st, ep, sq, res, advances, repl, inflight, regEpoch, regSeq,
          curEpoch, opened, policy, audN, audRow, crashes, opers, probes>>

\* Everything except `probes`: what a no-write outcome leaves untouched.
NoWrite == UNCHANGED <<holders, st, ep, sq, res, advances, repl, inflight,
                       regEpoch, regSeq, curEpoch, opened, policy, audN, audRow,
                       crashes, opers>>

\* --- Derived state ------------------------------------------------------------

\* The entries the drainer may still publish in the current epoch, and the head:
\* the LOWEST-INDEX one, i.e. the oldest committed. The drain is head-only.
Drainable == { i \in Entries : st[i] = "queued" /\ ep[i] = curEpoch }
IsHead(i) == i \in Drainable /\ \A j \in Drainable : i <= j

\* A blocked head in the current epoch stops the stream: contiguity did not
\* advance, so no successor could be admitted even if it were published.
Blocked == \E i \in Entries : st[i] = "blocked" /\ ep[i] = curEpoch

\* Compaction authority (§7.1): `persisted_local` authorizes when the local
\* domain is the authoritative log for this producer; otherwise policy requires
\* upstream durability. `res`/`repl` are monotone, so this survives compaction.
Authorized(i) == /\ res[i] = "accepted"
                 /\ (policy = "upstream" => repl[i])

\* The entries that consumed a sequence number in epoch e. Terminal-by-outcome
\* entries are never renumbered, so this set is stable across an epoch advance.
AdvancedIn(e) == { i \in Entries : advances[i] = 1 /\ ep[i] = e }

\* The rejected rows still occupying the store: the bytes an audited purge frees
\* and the entries that still count against the outbox bound (§12.1). This set
\* returning to {} is the legal exit `rejected` would otherwise not have.
RejectedRows == { i \in Entries : st[i] = "rejected" }

\* The history rows still occupying the store: they count against the
\* bound too, and the audited history purge is their exit.
HistoryRows == { i \in Entries : st[i] \in HistoryStates }

\* The entries an operator resequencing carries into the next epoch: everything
\* of the current epoch that is still queued, plus the blocked head itself.
ToResequence == { i \in Entries : ep[i] = curEpoch /\ st[i] \in {"queued", "blocked"} }
RankIn(S, i) == Cardinality({ j \in S : j < i })

TypeOK ==
    /\ holders \subseteq Drainers
    /\ st \in [Entries -> AllStates]
    /\ ep \in [Entries -> Epochs]
    /\ sq \in [Entries -> Seqs]
    /\ res \in [Entries -> {"none", "accepted", "rejected"}]
    /\ advances \in [Entries -> 0..2]
    /\ repl \in [Entries -> BOOLEAN]
    /\ inflight \in {NoEntry} \cup Entries
    /\ regEpoch \in 0..MaxEpoch
    /\ regSeq \in 0..(N + 1)
    /\ curEpoch \in Epochs
    /\ opened \in BOOLEAN
    /\ policy \in {"local", "upstream"}
    /\ audN \in 0..MaxOper
    /\ audRow \in [AuditRows -> SUBSET Entries]
    /\ crashes \in 0..MaxCrash
    /\ opers \in 0..MaxOper
    /\ probes \in 0..MaxProbe

\* The store starts with N committed entries of epoch 1 at producer_seq 2..N+1
\* (commit-before-send, §8.2), the lock free, and the epoch not yet opened.
\* `policy` is chosen once, so one check covers both policies, one per behaviour.
Init ==
    /\ holders = {}
    /\ st = [i \in Entries |-> "queued"]
    /\ ep = [i \in Entries |-> 1]
    /\ sq = [i \in Entries |-> i + 1]
    /\ res = [i \in Entries |-> "none"]
    /\ advances = [i \in Entries |-> 0]
    /\ repl = [i \in Entries |-> FALSE]
    /\ inflight = NoEntry
    /\ regEpoch = 0
    /\ regSeq = 0
    /\ curEpoch = 1
    /\ opened = FALSE
    /\ policy \in {"local", "upstream"}
    /\ audN = 0
    /\ audRow = [k \in AuditRows |-> {}]
    /\ crashes = 0
    /\ opers = 0
    /\ probes = 0

\* --- The advisory lock on the store -------------------------------------------

\* The NON-BLOCKING try-lock succeeds: the lock is free. The guard is what keeps
\* `holders` a singleton — acquisition itself only ADDS the acquirer, so the
\* mutation that drops `holders = {}` lets both contenders drain one store
\* (AtMostOneHolder).
CanAcquire == holders = {}
AcquireLock ==
    /\ CanAcquire
    /\ \E d \in Drainers : holders' = holders \cup {d}
    /\ UNCHANGED <<st, ep, sq, res, advances, repl, inflight, regEpoch, regSeq,
                   curEpoch, opened, policy, audN, audRow, crashes, opers, probes>>

\* The other outcome of the non-blocking try-lock: `trenza send` has already
\* committed its entry, finds the lock held, and returns WITHOUT draining. This
\* leaves the store unchanged: the entry is committed and stays eligible.
CanTryLockFail == probes < MaxProbe /\ holders # {}
TryLockFails ==
    /\ CanTryLockFail
    /\ probes' = probes + 1
    /\ NoWrite

\* The holder ends its drain session and releases the lock voluntarily.
CanReleaseLock == holders # {} /\ inflight = NoEntry
ReleaseLock ==
    /\ CanReleaseLock
    /\ holders' = {}
    /\ UNCHANGED <<st, ep, sq, res, advances, repl, inflight, regEpoch, regSeq,
                   curEpoch, opened, policy, audN, audRow, crashes, opers, probes>>

\* The holder process dies. The OS drops the advisory lock (so a contender can
\* take over) and the in-flight publish — or its reply — is lost. Every durable
\* fact survives: the entry states, the broker's tombstones, the cursor.
CanDie == crashes < MaxCrash /\ holders # {}
HolderDeath ==
    /\ CanDie
    /\ holders' = {}
    /\ inflight' = NoEntry
    /\ crashes' = crashes + 1
    /\ UNCHANGED <<st, ep, sq, res, advances, repl, regEpoch, regSeq, curEpoch,
                   opened, policy, audN, audRow, opers, probes>>

\* --- Draining -----------------------------------------------------------------

\* Publish the epoch's already-signed `stream.start` at (curEpoch, 1) and take
\* the broker's acceptance: the registry cursor re-baselines onto this epoch.
\* The drainer holds no key — the opener was signed at commit (or by the
\* operator's resequencing command), which is why a key-less drainer can open an
\* epoch at all.
CanOpenEpoch == holders # {} /\ ~opened /\ inflight = NoEntry
OpenEpoch ==
    /\ CanOpenEpoch
    /\ opened' = TRUE
    /\ regEpoch' = curEpoch
    /\ regSeq' = 1
    /\ UNCHANGED <<holders, st, ep, sq, res, advances, repl, inflight, curEpoch,
                   policy, audN, audRow, crashes, opers, probes>>

\* The holder publishes the HEAD entry. Requires the lock (only the holder
\* drains), an opened epoch, no other publish in flight, and no blocked head.
\* Mutation: drop `~Blocked` -> a successor of a blocked head is published
\* (BlockedStopsStream, HeadIsNextPosition). Mutation: drop `holders # {}` ->
\* an unlocked drainer publishes (PublishRequiresLock).
CanPublish == holders # {} /\ opened /\ inflight = NoEntry /\ ~Blocked
              /\ Drainable # {}
Publish ==
    /\ CanPublish
    /\ \E i \in Entries : IsHead(i) /\ inflight' = i
    /\ UNCHANGED <<holders, st, ep, sq, res, advances, repl, regEpoch, regSeq,
                   curEpoch, opened, policy, audN, audRow, crashes, opers, probes>>

\* The broker's durable ACCEPTANCE of the in-flight candidate: it writes the
\* accepted tombstone and advances contiguity onto this position, in one
\* transaction. The reply is a network effect AFTER the durable decision, so
\* this step leaves `inflight` set. Mutation: drop `res[...] = "none"`
\* -> a re-publish after a lost reply is accepted a second time
\* (AdvanceAtMostOnce).
CanBrokerAccept == inflight # NoEntry /\ res[inflight] = "none"
BrokerAccept ==
    /\ CanBrokerAccept
    /\ res' = [res EXCEPT ![inflight] = "accepted"]
    /\ advances' = [advances EXCEPT ![inflight] = @ + 1]
    /\ regEpoch' = ep[inflight]
    /\ regSeq' = sq[inflight]
    /\ UNCHANGED <<holders, st, ep, sq, repl, inflight, curEpoch, opened, policy,
                   audN, audRow, crashes, opers, probes>>

\* A PERMANENT Phase B rejection (payload schema, allowed types per kind, closed
\* context, size, delegation grant): the broker writes a rejected tombstone AND
\* advances contiguity, so the next position can proceed (§9). Same
\* durable-then-reply shape as acceptance.
CanBrokerReject == CanBrokerAccept
BrokerReject ==
    /\ CanBrokerReject
    /\ res' = [res EXCEPT ![inflight] = "rejected"]
    /\ advances' = [advances EXCEPT ![inflight] = @ + 1]
    /\ regEpoch' = ep[inflight]
    /\ regSeq' = sq[inflight]
    /\ UNCHANGED <<holders, st, ep, sq, repl, inflight, curEpoch, opened, policy,
                   audN, audRow, crashes, opers, probes>>

\* The drainer records the broker's outcome against the outbox entry. It reads
\* the TOMBSTONE, not the reply, so the same action serves the first reply and
\* the exact replay that answers a re-publish after a lost reply — and it never
\* touches `advances`. Mutation: drop `res[...] # "none"` -> an entry is marked
\* durable with no broker outcome behind it (StateMatchesOutcome).
CanRecordOutcome == inflight # NoEntry /\ res[inflight] # "none"
                    /\ st[inflight] = "queued"
RecordOutcome ==
    /\ CanRecordOutcome
    /\ st' = [st EXCEPT ![inflight] =
                IF res[inflight] = "accepted" THEN "persisted_local" ELSE "rejected"]
    /\ inflight' = NoEntry
    /\ UNCHANGED <<holders, ep, sq, res, advances, repl, regEpoch, regSeq,
                   curEpoch, opened, policy, audN, audRow, crashes, opers, probes>>

\* A PERMANENT Phase A failure of the head: the binding could not be
\* established, so the broker wrote NOTHING and advanced NOTHING (§9). The
\* drainer marks the entry `blocked`
\* and stops draining this stream. Mutation: let this advance `regSeq`
\* (PhaseAAdvancesNothing, CursorCountsAdvances).
CanPhaseAFail == inflight # NoEntry /\ res[inflight] = "none"
                 /\ st[inflight] = "queued"
PhaseAFail ==
    /\ CanPhaseAFail
    /\ st' = [st EXCEPT ![inflight] = "blocked"]
    /\ inflight' = NoEntry
    /\ UNCHANGED <<holders, ep, sq, res, advances, repl, regEpoch, regSeq,
                   curEpoch, opened, policy, audN, audRow, crashes, opers, probes>>

\* A TRANSIENT outcome (upstream `outbox_full`, fence recovery pending, a lost
\* connection): nothing is recorded anywhere; the drainer can retry the same head.
CanTransient == probes < MaxProbe /\ inflight # NoEntry /\ res[inflight] = "none"
TransientOutcome ==
    /\ CanTransient
    /\ inflight' = NoEntry
    /\ probes' = probes + 1
    /\ UNCHANGED <<holders, st, ep, sq, res, advances, repl, regEpoch, regSeq,
                   curEpoch, opened, policy, audN, audRow, crashes, opers>>

\* Upstream durability observed for an accepted entry: the `replicated_upstream`
\* rung (§7). A broker-side fact, not a drainer step, so it needs no lock.
CanReplicate == \E i \in Entries : st[i] = "persisted_local"
Replicate ==
    /\ \E i \in Entries :
          /\ st[i] = "persisted_local"
          /\ st' = [st EXCEPT ![i] = "replicated_upstream"]
          /\ repl' = [repl EXCEPT ![i] = TRUE]
    /\ UNCHANGED <<holders, ep, sq, res, advances, inflight, regEpoch, regSeq,
                   curEpoch, opened, policy, audN, audRow, crashes, opers, probes>>

\* Compaction (§7.1): ONLY by the lock holder, and ONLY after a
\* compaction-authorizing acknowledgement. The co-located broker never touches
\* outbox files, and a contender without the lock never compacts. Mutations:
\* drop `holders # {}` (CompactionRequiresLock); drop `Authorized(i)`
\* (CompactedImpliesAuthorized, CompactionRequiresAuthorizingAck).
CanCompact == holders # {}
              /\ \E i \in Entries : st[i] \in {"persisted_local", "replicated_upstream"}
                                    /\ Authorized(i)
Compact ==
    /\ holders # {}
    /\ \E i \in Entries :
          /\ st[i] \in {"persisted_local", "replicated_upstream"}
          /\ Authorized(i)
          /\ st' = [st EXCEPT ![i] = "compacted"]
    /\ UNCHANGED <<holders, ep, sq, res, advances, repl, inflight, regEpoch,
                   regSeq, curEpoch, opened, policy, audN, audRow, crashes, opers, probes>>

\* --- Operator remediation ------------------------------------------------------

\* `trenza outbox resequence` (sender mode — it holds the signing key). The
\* operator prepares a new epoch with a signed stream.start at (last_epoch + 1, 1)
\* and RE-SIGNS the blocked head and every `queued` successor as producer_seq =
\* 2, 3, ... in COMMIT ORDER. `OpenEpoch` opens the epoch at the broker.
CanResequence == curEpoch < MaxEpoch /\ inflight = NoEntry /\ Blocked
Resequence ==
    /\ CanResequence
    /\ curEpoch' = curEpoch + 1
    /\ opened' = FALSE
    /\ LET S == ToResequence IN
         /\ st' = [i \in Entries |-> IF i \in S THEN "queued" ELSE st[i]]
         /\ ep' = [i \in Entries |-> IF i \in S THEN curEpoch + 1 ELSE ep[i]]
         /\ sq' = [i \in Entries |-> IF i \in S THEN 2 + RankIn(S, i) ELSE sq[i]]
    /\ UNCHANGED <<holders, res, advances, repl, inflight, regEpoch, regSeq,
                   policy, audN, audRow, crashes, opers, probes>>

\* The same command with the blocked head DROPPED under an audit note: it
\* becomes terminal and the successors are re-signed from producer_seq = 2.
ResequenceDrop ==
    /\ CanResequence
    /\ curEpoch' = curEpoch + 1
    /\ opened' = FALSE
    /\ \E b \in Entries :
         /\ st[b] = "blocked" /\ ep[b] = curEpoch
         /\ LET S == ToResequence \ {b} IN
              /\ st' = [i \in Entries |-> IF i = b THEN "dropped"
                                          ELSE IF i \in S THEN "queued" ELSE st[i]]
              /\ ep' = [i \in Entries |-> IF i \in S THEN curEpoch + 1 ELSE ep[i]]
              /\ sq' = [i \in Entries |-> IF i \in S THEN 2 + RankIn(S, i) ELSE sq[i]]
    /\ UNCHANGED <<holders, res, advances, repl, inflight, regEpoch, regSeq,
                   policy, audN, audRow, crashes, opers, probes>>

\* The AFTER-EXPIRY RE-BASELINE (§3.3, §10.4), as one abstract step: the client
\* moves to a new epoch and every `queued` or `blocked` entry of the previous epoch
\* is QUARANTINED — visible locally, never auto-replayed, released only by explicit
\* operator policy. The registry cursor has no baseline until the new epoch's
\* stream.start is accepted.
CanRebaseline == curEpoch < MaxEpoch /\ inflight = NoEntry
                 /\ \E i \in Entries : ep[i] = curEpoch
                                       /\ st[i] \in {"queued", "blocked"}
Rebaseline ==
    /\ CanRebaseline
    /\ curEpoch' = curEpoch + 1
    /\ opened' = FALSE
    /\ regEpoch' = 0
    /\ regSeq' = 0
    /\ st' = [i \in Entries |-> IF ep[i] = curEpoch /\ st[i] \in {"queued", "blocked"}
                                THEN "quarantined" ELSE st[i]]
    /\ UNCHANGED <<holders, ep, sq, res, advances, repl, inflight, policy,
                   audN, audRow, crashes, opers, probes>>

\* `trenza outbox release <id>`: re-publish a quarantined entry as a NEW event
\* (`causation_id` = the quarantined `event_id` on a native event; none on an
\* `external.*` event — `Ingress.tla` models that case). The
\* replacement event is outside the modeled entry set; the quarantined entry
\* itself is terminal.
CanRelease == opers < MaxOper /\ \E i \in Entries : st[i] = "quarantined"
Release ==
    /\ CanRelease
    /\ \E i \in Entries : st[i] = "quarantined"
                          /\ st' = [st EXCEPT ![i] = "released"]
    /\ opers' = opers + 1
    /\ UNCHANGED <<holders, ep, sq, res, advances, repl, inflight, regEpoch,
                   regSeq, curEpoch, opened, policy, audN, audRow, crashes, probes>>

\* `trenza outbox drop <id> --note <audit-note>`: discard a quarantined entry.
\* The entry is terminal and never replayed.
CanDrop == CanRelease
Drop ==
    /\ CanDrop
    /\ \E i \in Entries : st[i] = "quarantined"
                          /\ st' = [st EXCEPT ![i] = "dropped"]
    /\ opers' = opers + 1
    /\ UNCHANGED <<holders, ep, sq, res, advances, repl, inflight, regEpoch,
                   regSeq, curEpoch, opened, policy, audN, audRow, crashes, probes>>

\* `trenza outbox purge --rejected [--before <t>] --note <audit-note>` (§8.3):
\* THE LEGAL EXIT FOR `rejected`. One invocation deletes any non-empty set of
\* the REJECTED rows (the set abstracts the `--before` cutoff) AND COMMITS ITS
\* APPEND-ONLY `purge_audit` ROW IN THE SAME TRANSACTION, naming every `event_id`
\* it removed, so the evidence outlives the rows it describes. The
\* `st[i] = "rejected"` guard IS the command's refusal of a
\* `queued`, `blocked` or `quarantined` row: those have their own remediations
\* (the drain, `resequence`, `release` / `drop`).
\* Nothing else moves: the broker keeps
\* the rejected tombstone and the contiguity it already advanced, so the head,
\* the epoch, the registry cursor and every other entry are untouched.
\* Mutation: widen the guard past `rejected` -> an entry leaves the store with no
\* broker-side evidence behind it (PurgeRemovesOnlyRejected, NoEntryLost).
\* Mutation: delete the rows WITHOUT appending the audit row (leave `audN` /
\* `audRow` unchanged) -> the purge destroys the only record of itself
\* (PurgedRowsHaveDurableAudit).
CanPurge == opers < MaxOper /\ audN < MaxOper
            /\ \E i \in Entries : st[i] = "rejected"
Purge ==
    /\ CanPurge
    /\ \E S \in SUBSET Entries :
         /\ S # {}
         /\ \A i \in S : st[i] = "rejected"
         /\ st' = [i \in Entries |-> IF i \in S THEN "purged" ELSE st[i]]
         /\ audRow' = [audRow EXCEPT ![audN + 1] = S]
    /\ audN' = audN + 1
    /\ opers' = opers + 1
    /\ UNCHANGED <<holders, ep, sq, res, advances, repl, inflight, regEpoch,
                   regSeq, curEpoch, opened, policy, crashes, probes>>

\* `trenza outbox purge --history [--before <t>] --note <audit-note>`
\* (§8.3): THE LEGAL EXIT FOR A HISTORY ROW. One invocation deletes any non-empty
\* set of `dropped` / `released` rows AND COMMITS ITS APPEND-ONLY `purge_audit`
\* ROW IN THE SAME TRANSACTION, naming every removed `event_id` (the real row
\* also carries each one's disposition and the operator who made it). The
\* `st[i] \in HistoryStates` guard IS the command's refusal of every other state:
\* a `quarantined` row still awaits its disposition, a `rejected` row has its own
\* purge, and a live row has the drain. Nothing else moves: a history row was
\* never drainable and the broker never learns of the purge. Mutations: widen
\* the guard to `quarantined` -> an entry leaves with no disposition behind it
\* (NoEntryLost, HistoryPurgeRemovesOnlyHistory); delete without the audit row
\* -> PurgedRowsHaveDurableAudit.
CanPurgeHistory == opers < MaxOper /\ audN < MaxOper /\ HistoryRows # {}
PurgeHistory ==
    /\ CanPurgeHistory
    /\ \E S \in SUBSET Entries :
         /\ S # {}
         /\ \A i \in S : st[i] \in HistoryStates
         /\ st' = [i \in Entries |-> IF i \in S THEN "history_purged" ELSE st[i]]
         /\ audRow' = [audRow EXCEPT ![audN + 1] = S]
    /\ audN' = audN + 1
    /\ opers' = opers + 1
    /\ UNCHANGED <<holders, ep, sq, res, advances, repl, inflight, regEpoch,
                   regSeq, curEpoch, opened, policy, crashes, probes>>

\* --- Next ---------------------------------------------------------------------

Enabled_Any ==
    \/ CanAcquire
    \/ CanTryLockFail
    \/ CanReleaseLock
    \/ CanDie
    \/ CanOpenEpoch
    \/ CanPublish
    \/ CanBrokerAccept
    \/ CanRecordOutcome
    \/ CanPhaseAFail
    \/ CanTransient
    \/ CanReplicate
    \/ CanCompact
    \/ CanResequence
    \/ CanRebaseline
    \/ CanRelease
    \/ CanPurge
    \/ CanPurgeHistory

\* A fallback stutter for a state with no enabled action.
Done == ~Enabled_Any /\ UNCHANGED vars

Next ==
    \/ AcquireLock
    \/ TryLockFails
    \/ ReleaseLock
    \/ HolderDeath
    \/ OpenEpoch
    \/ Publish
    \/ BrokerAccept
    \/ BrokerReject
    \/ RecordOutcome
    \/ PhaseAFail
    \/ TransientOutcome
    \/ Replicate
    \/ Compact
    \/ Resequence
    \/ ResequenceDrop
    \/ Rebaseline
    \/ Release
    \/ Drop
    \/ Purge
    \/ PurgeHistory
    \/ Done

Spec == Init /\ [][Next]_vars

\* --- Invariants ---------------------------------------------------------------

\* AT MOST ONE LOCK HOLDER PER STORE.
\* Mutation: drop `holders = {}` from AcquireLock.
AtMostOneHolder == Cardinality(holders) <= 1

\* An entry consumes a sequence number at most once, also when it is re-published
\* after a lost reply. Mutation: drop `res[inflight] = "none"` from BrokerAccept.
AdvanceAtMostOnce == \A i \in Entries : advances[i] <= 1

\* A success state requires the broker's accepted tombstone; `rejected` and
\* `purged` require the rejected tombstone.
\* Mutation: drop `res[inflight] # "none"` from RecordOutcome; widen the `Purge`
\* guard past `rejected`.
StateMatchesOutcome ==
    /\ \A i \in Entries :
          st[i] \in {"persisted_local", "replicated_upstream", "compacted"}
            => res[i] = "accepted"
    /\ \A i \in Entries : st[i] \in {"rejected", "purged"} => res[i] = "rejected"

\* Every purged entry is named by a `purge_audit` row (§8.3), for both purges, the
\* rejected one and the history one. Mutation: purge without
\* appending the row.
PurgedRowsHaveDurableAudit ==
    \A i \in Entries :
        st[i] \in {"purged", "history_purged"} => \E k \in 1..audN : i \in audRow[k]

\* A PHASE A FAILURE WRITES NOTHING. A blocked entry has no tombstone and
\* consumed no sequence number, which is exactly why its successors cannot be
\* admitted (§9).
BlockedWroteNothing ==
    \A i \in Entries : st[i] = "blocked" => res[i] = "none" /\ advances[i] = 0

\* COMPACTION AUTHORITY (§7.1). A compacted entry had a compaction-authorizing
\* acknowledgement under the run's policy. `res`/`repl` are monotone, so the
\* claim outlives the entry. Mutation: drop `Authorized(i)` from Compact.
CompactedImpliesAuthorized ==
    \A i \in Entries : st[i] = "compacted" => Authorized(i)

\* A BLOCKED HEAD STOPS THE STREAM. While an entry of the current epoch is
\* blocked, every later entry of that epoch is still `queued` — none of them
\* progressed past it. Mutation: drop `~Blocked` from Publish.
BlockedStopsStream ==
    \A i, j \in Entries :
        (st[i] = "blocked" /\ j > i /\ ep[j] = ep[i]) => st[j] = "queued"

\* ORDER IS PRESERVED, INCLUDING ACROSS RESEQUENCING. Commit order (the entry
\* index) and position order agree lexicographically at every state, so no entry
\* is ever reordered. Mutation: renumber by descending index in Resequence.
OrderPreserved ==
    \A i, j \in Entries :
        i < j => \/ ep[i] < ep[j]
                 \/ (ep[i] = ep[j] /\ sq[i] < sq[j])

\* While the epoch is open, an in-flight entry with no recorded outcome is at the
\* exact next position, so it passes the broker's sequence check. (A re-publish of
\* an already-tombstoned entry is outside this claim.)
\* Mutation: drop `~Blocked` from Publish, or renumber wrongly in Resequence.
HeadIsNextPosition ==
    (inflight # NoEntry /\ res[inflight] = "none" /\ opened)
      => (ep[inflight] = regEpoch /\ sq[inflight] = regSeq + 1)

\* The contiguity cursor counts exactly the entries that consumed a sequence
\* number in the open epoch, plus the stream.start at seq 1. Mutation: let
\* PhaseAFail advance `regSeq`.
CursorCountsAdvances ==
    opened => regSeq = 1 + Cardinality(AdvancedIn(regEpoch))

\* --- Action properties ---------------------------------------------------------

\* NO ENTRY LOST. Every state change of an entry is one of the legal changes in
\* `LegalStep` (REFERENCE.md §8.3).
\* Mutation: widen the `Purge` guard past `rejected` -> an entry
\* takes an exit the closed machine does not have.
LegalStep(i) ==
    \/ st'[i] = st[i]
    \/ (st[i] = "queued"
          /\ st'[i] \in {"persisted_local", "rejected", "blocked", "quarantined"})
    \/ (st[i] = "persisted_local" /\ st'[i] \in {"replicated_upstream", "compacted"})
    \/ (st[i] = "replicated_upstream" /\ st'[i] = "compacted")
    \/ (st[i] = "blocked" /\ st'[i] \in {"queued", "dropped", "quarantined"})
    \/ (st[i] = "quarantined" /\ st'[i] \in {"released", "dropped"})
    \/ (st[i] = "rejected" /\ st'[i] = "purged")
    \/ (st[i] \in HistoryStates /\ st'[i] = "history_purged")
NoEntryLost == [][ \A i \in Entries : LegalStep(i) ]_vars

\* A publish starts only while one drainer holds the lock. Mutation: drop
\* `holders # {}` from Publish.
PublishRequiresLock ==
    [][ (inflight' # NoEntry /\ inflight' # inflight) => Cardinality(holders) = 1 ]_vars

\* Compaction happens only while the lock is held, and only for an entry that
\* already had its authorizing acknowledgement in the PRE-state (§7.1).
Compacting == { i \in Entries : st'[i] = "compacted" /\ st[i] # "compacted" }
CompactionRequiresLock ==
    [][ Compacting # {} => Cardinality(holders) = 1 ]_vars
CompactionRequiresAuthorizingAck ==
    [][ \A i \in Compacting : Authorized(i) ]_vars

\* A Phase A failure advances nothing and records nothing.
PhaseAAdvancesNothing ==
    [][ (\E i \in Entries : st'[i] = "blocked" /\ st[i] # "blocked")
          => UNCHANGED <<res, advances, regEpoch, regSeq>> ]_vars

\* A recorded broker outcome never changes (§10.3).
OutcomeWriteOnce ==
    [][ \A i \in Entries : res[i] # "none" => res'[i] = res[i] ]_vars

\* The client's stream epoch never decreases (§3.3). (The registry cursor may
\* drop to "no baseline" on expiry — that is the re-baseline, not a regression.)
ClientEpochMonotone == [][ curEpoch' >= curEpoch ]_vars

\* An epoch advance — resequencing or the after-expiry re-baseline — keeps
\* EVERY `queued` or `blocked` entry of the old epoch: nothing is silently dropped.
EpochAdvanceKeepsEveryEntry ==
    [][ \A i \in Entries :
          (curEpoch' = curEpoch + 1 /\ ep[i] = curEpoch
             /\ st[i] \in {"queued", "blocked"})
            => \/ (st'[i] = "queued" /\ ep'[i] = curEpoch')
               \/ st'[i] \in {"dropped", "quarantined"} ]_vars

\* Resequencing RESTORES CONTIGUITY: the entries carried into the new epoch
\* occupy exactly producer_seq 2..k+1, right behind the stream.start at 1.
ResequenceRestoresContiguity ==
    [][ (curEpoch' = curEpoch + 1 /\ Blocked)
          => LET S == { i \in Entries : ep'[i] = curEpoch' /\ st'[i] = "queued" } IN
               { sq'[i] : i \in S } = 2..(1 + Cardinality(S)) ]_vars

\* THE PURGE REMOVES ONLY `rejected` ROWS. Mutation: widen the guard past
\* `rejected`.
Purging == { i \in Entries : st'[i] = "purged" /\ st[i] # "purged" }
PurgeRemovesOnlyRejected ==
    [][ \A i \in Purging : st[i] = "rejected" ]_vars

\* THE HISTORY PURGE REMOVES ONLY HISTORY ROWS. It refuses a
\* `quarantined` row, which still awaits the operator's disposition, and every
\* live or `rejected` row. Mutation: widen the guard to `quarantined`.
HistPurging == { i \in Entries : st'[i] = "history_purged" /\ st[i] # "history_purged" }
HistoryPurgeRemovesOnlyHistory ==
    [][ \A i \in HistPurging : st[i] \in HistoryStates ]_vars
AllPurging == Purging \cup HistPurging

\* THE PURGE COMMITS ITS AUDIT IN THE SAME STEP, for both purges. One invocation appends EXACTLY
\* ONE row, and that row names EXACTLY the entries the step deleted — neither a
\* purge without evidence nor evidence that overstates what was removed. Atomicity
\* is what the single step expresses; this is the claim about its content.
PurgeCommitsItsAudit ==
    [][ AllPurging # {} => /\ audN' = audN + 1
                           /\ audRow'[audN'] = AllPurging ]_vars

\* THE AUDIT IS APPEND-ONLY. A row that exists is never rewritten and the table
\* never shrinks, so evidence of an earlier purge cannot be edited away by a
\* later one.
AuditIsAppendOnly ==
    [][ /\ audN' >= audN
        /\ \A k \in 1..audN : audRow'[k] = audRow[k] ]_vars

\* THE PURGE MOVES NOTHING ELSE. It frees client-side bytes and appends its audit
\* row, and does no more: it never advances or rewinds the head (`Drainable` is
\* unchanged, and a rejected row was never in it), never touches the stream epoch
\* or the registry cursor, never changes contiguity (`advances` and every broker
\* outcome stay as they are — the replay evidence is broker-side), and leaves every
\* entry it did not purge in exactly the state, epoch and position it had.
PurgeChangesNothingElse ==
    [][ AllPurging # {} =>
          /\ UNCHANGED <<holders, ep, sq, res, advances, repl, inflight,
                         regEpoch, regSeq, curEpoch, opened, policy, crashes>>
          /\ Drainable' = Drainable
          /\ \A i \in Entries \ AllPurging : st'[i] = st[i] ]_vars

\* Any step that rewrites `sq` also advances the epoch. In this model, only the two
\* resequencing actions rewrite it.
OnlyOperatorRenumbers ==
    [][ (\E i \in Entries : sq'[i] # sq[i]) => curEpoch' = curEpoch + 1 ]_vars

\* spec-internal: comments only; no action, invariant or bound changes.
===============================================================================

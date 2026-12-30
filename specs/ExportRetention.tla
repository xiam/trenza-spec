--------------------------- MODULE ExportRetention ---------------------------
(*
Trenza's EXPORT RETENTION CONTROL PLANE: the exporting domain's
sweep trims its finalized-export stream, and the operator of a paired receiver
can accept a covered, contiguous hole as an audited loss without skipping a retained record
or rewinding a cursor (REFERENCE.md §13.1, §14.2, §14.6, §17.6; PROTOCOL.md
§14.2, §14.5).

ONE EXPORTER, ONE RECEIVER, TWO ORIGINS, TWO STREAM INCARNATIONS. The exporter
publishes the records of its export stream in order (`Export`) and marks each
row `exported` afterwards (`Mark`): the two steps are the §14.2 crash fence, so
a published-but-unmarked row exists. Each export position carries a FIXED
origin record `Map[inc][p]` = (origin domain, origin_seq, kind) — the two
origins interleave on one stream, and the `pin` record is a PERMANENT record,
which is never trimmed: an exported `identity.revision` (the pin chain) or
an exported `authority.attestation` (attesting form, revoking
form or superseded attestation). The two permanent kinds are the set
`PermanentKinds`; the only kind-dependent guard is `Eligible`, which treats them
alike, so the one permanent record at position 2 stands for either kind. A recreated stream is a NEW
INCARNATION that REUSES export positions for different origin records
(`Map[2]` differs from `Map[1]` at positions 1 and 2), which is what makes
evidence from the old incarnation dangerous: it names the same numbers.

THE EXPORTER (the sweep, the emitter, the progress verifier).
  - `Expire` / `Age`: the clock, abstracted. `Expire(p)` is p's retention class
    expiring at this domain; `Age(p)` is a further `peer_gap_horizon` passing.
  - `Sweep(f, t)`: one TRIM INTENT (`export_trims`, state `intended`) over a
    contiguous run of DELETE-ELIGIBLE positions — body-bearing, class expired,
    marked exported, and finalized by the peer (`ackFloor >= p`) or past the
    horizon (`p \in aged`). A position is in at most one intent.
  - `EmitControl`: the export emitter publishes the intent's signed `trim`
    control to the permanent control stream (`ctl`). A second emission of the
    same control is disabled.
  - `DeleteOne`: the sweep deletes ONE position of an intent whose control is
    published. Deletion is per message, so a crash leaves a partial run.
  - `ReadProgress`: the sweep reads one published `progress` statement
    from `prog` and keeps its floor only if it names the CURRENT pairing
    and incarnation, is not a future floor, and is above the stored floor.

THE RECEIVER (sourcing, the control reader, the finalizer, the operator).
  - `Land`: JetStream sourcing lands the next SURVIVING export position in
    order; a position deleted before it landed is never seen. A landed copy is
    the receiver's own and survives a later delete at the exporter.
  - `StoreControl`: the control reader, independent of the finalizer, stores a
    verified trim control of the CURRENT incarnation; an old one is ignored
    (`control_stale_incarnation`).
  - `Finalize`: the next landed message, when it is `export_checkpoint + 1`:
    applied if its `origin_seq` is the origin's `cursor + 1`, a duplicate that
    leaves the origin cursor unchanged if the origin already holds it; any other origin sequence stops the source
    (PROTOCOL §14.5) — no action. It publishes progress (the floor is the
    checkpoint).
  - `AcceptGap`: the operator's `--accept-gap`. The hole is
    `[checkpoint + 1, next - 1]`; it must be covered by stored current-
    incarnation trims, and per origin the hole's not-yet-held origin positions
    must continue the cursor contiguously. One step records every hole position
    as an accepted loss, advances the cursors and sets the checkpoint to the
    hole's end — or nothing changes.
  - `RePair` (same incarnation: a fresh pairing id, the exporter's floor reset,
    evidence kept) and `Recreate` (a new incarnation: a mandatory re-pair, the
    stream and both checkpoints restarted, the permanent control stream and the
    receiver's stored rows kept — the stored rows for audit only).

WHAT IS ABSTRACTED, and where the evidence for it is. The model proves
retention; the validator checks symbolic authentication examples. Signatures and the wire
form (`fed-control/v1`) are not modelled — neither a control's signer nor an
ordinary record's `broker_sig` against the attestations finalized from its
origin (`tools/export_retention.py` `Receiver.message`, fixtures
`export-retention-attestation-*`): a control in `ctl` IS the exporter's
signed statement and the receiver stores nothing else; forged, wrong-exporter,
wrong-stream, missing-incarnation and malformed-map controls are the fixtures
`export-retention-control-*`. Clocks are `Expire`/`Age`; the exact horizon boundary,
`export_gap_pending` and `control_lag_horizon` are fixture traces. The audit
row's idempotence on a retried acceptance is a fixture trace (the model's
acceptance consumes the hole, so a retry is disabled). A future floor and a
progress for another peer cannot be produced by the honest receiver modelled
here; they are fixture traces. The grants are a fixture trace. Crashes are
implicit: every action is one durable transaction and a crash between two is
an interleaving. There is no restart action.

REFERENCES:
  - docs/models/export-retention.md
*)
EXTENDS Naturals, FiniteSets, TLC

CONSTANTS MaxPairing   \* initial pairing + re-pairs (same incarnation or a recreation)

N == 3
Pos == 1..N
Origins == {"A", "B"}
Incs == {1, 2}
OSeqs == 1..2

Rec(o, s, k) == [o |-> o, s |-> s, k |-> k]

\* The permanent record kinds (REFERENCE.md §14.6 rule E): an
\* exported `identity.revision` (`pin`) and an exported `authority.attestation`
\* (`att`). Every other kind is a body record. `Map` instantiates one permanent
\* record; `Eligible` cannot tell the two kinds apart, so one stands for both.
PermanentKinds == {"pin", "att"}

\* The export maps of the two incarnations. Incarnation 1 interleaves A and B and
\* carries B's genesis (`pin`) between two body records; incarnation 2 reuses
\* positions 1 and 2 for different origin records.
Map == [i \in Incs |->
          IF i = 1 THEN <<Rec("A", 1, "body"), Rec("B", 1, "pin"), Rec("A", 2, "body")>>
                   ELSE <<Rec("B", 2, "body"), Rec("A", 1, "body"), Rec("A", 2, "body")>>]

Min(S) == CHOOSE x \in S : \A y \in S : x <= y
Max(S) == CHOOSE x \in S : \A y \in S : x >= y

VARIABLES
  inc,        \* the current export-stream incarnation (both sides' baseline)
  pairing,    \* the current pairing id (re-minted on every re-pair)
  last,       \* the export stream's last assigned sequence in this incarnation
  marked,     \* positions whose row is marked `exported`
  expired,    \* positions whose retention class has expired here
  aged,       \* positions a further `peer_gap_horizon` past class expiry
  intents,    \* trim intents <<from, to>> of this incarnation (export_trims)
  ctl,        \* the permanent control stream: published trims <<inc, from, to>>
  deleted,    \* positions deleted from this incarnation's export stream
  ackFloor,   \* the exporter's verified floor for the peer (federation_peers)
  prog,       \* progress statements ever published: <<inc, pairing, floor>>
  landedUpTo, \* the receiver's last landed upstream sequence (sourcing order)
  landed,     \* positions landed in the receiver's local source stream
  ckpt,       \* the receiver's export_checkpoint
  cur,        \* the receiver's per-origin cursor (last_origin_seq)
  acct,       \* per origin: origin_seqs finalized or accepted as lost
  stored,     \* federation_controls rows <<inc, from, to>>
  fin,        \* positions of this incarnation the receiver finalized
  acc,        \* accepted losses <<inc, pos, origin, origin_seq>> (audit rows)
  gapCtl,     \* ghost: the controls the last acceptance used
  gapHole     \* ghost: the last accepted hole <<from, to>>

vars == <<inc, pairing, last, marked, expired, aged, intents, ctl, deleted, ackFloor,
          prog, landedUpTo, landed, ckpt, cur, acct, stored, fin, acc, gapCtl, gapHole>>

exporterOnly == <<landedUpTo, landed, ckpt, cur, acct, stored, fin, acc, gapCtl, gapHole>>

\* --- exporter -------------------------------------------------------------------

InIntent(p) == \E it \in intents : it[1] <= p /\ p <= it[2]

Eligible(p) ==
  /\ p \in 1..last
  /\ p \notin deleted
  /\ ~InIntent(p)
  /\ Map[inc][p].k \notin PermanentKinds
  /\ p \in expired
  /\ p \in marked
  /\ (ackFloor >= p \/ p \in aged)

Export ==
  /\ last < N
  /\ last' = last + 1
  /\ UNCHANGED <<inc, pairing, marked, expired, aged, intents, ctl, deleted, ackFloor, prog>>
  /\ UNCHANGED exporterOnly

Mark(p) ==
  /\ p \in 1..last
  /\ p \notin marked
  /\ marked' = marked \cup {p}
  /\ UNCHANGED <<inc, pairing, last, expired, aged, intents, ctl, deleted, ackFloor, prog>>
  /\ UNCHANGED exporterOnly

Expire(p) ==
  /\ p \in 1..last
  /\ p \notin expired
  /\ expired' = expired \cup {p}
  /\ UNCHANGED <<inc, pairing, last, marked, aged, intents, ctl, deleted, ackFloor, prog>>
  /\ UNCHANGED exporterOnly

Age(p) ==
  /\ p \in expired
  /\ p \notin aged
  /\ aged' = aged \cup {p}
  /\ UNCHANGED <<inc, pairing, last, marked, expired, intents, ctl, deleted, ackFloor, prog>>
  /\ UNCHANGED exporterOnly

Sweep(f, t) ==
  /\ f <= t
  /\ \A p \in f..t : Eligible(p)
  /\ intents' = intents \cup {<<f, t>>}
  /\ UNCHANGED <<inc, pairing, last, marked, expired, aged, ctl, deleted, ackFloor, prog>>
  /\ UNCHANGED exporterOnly

EmitControl(it) ==
  /\ it \in intents
  /\ <<inc, it[1], it[2]>> \notin ctl
  /\ ctl' = ctl \cup {<<inc, it[1], it[2]>>}
  /\ UNCHANGED <<inc, pairing, last, marked, expired, aged, intents, deleted, ackFloor, prog>>
  /\ UNCHANGED exporterOnly

DeleteOne(it, p) ==
  /\ it \in intents
  /\ <<inc, it[1], it[2]>> \in ctl
  /\ p \in it[1]..it[2]
  /\ p \notin deleted
  /\ deleted' = deleted \cup {p}
  /\ UNCHANGED <<inc, pairing, last, marked, expired, aged, intents, ctl, ackFloor, prog>>
  /\ UNCHANGED exporterOnly

ReadProgress(m) ==
  /\ m \in prog
  /\ m[1] = inc /\ m[2] = pairing
  /\ m[3] <= last
  /\ m[3] > ackFloor
  /\ ackFloor' = m[3]
  /\ UNCHANGED <<inc, pairing, last, marked, expired, aged, intents, ctl, deleted, prog>>
  /\ UNCHANGED exporterOnly

\* --- receiver -------------------------------------------------------------------

ToLand == {q \in (landedUpTo + 1)..last : q \notin deleted}
Ahead == {q \in landed : q > ckpt}
Head == Min(Ahead)
Hole == (ckpt + 1)..(Head - 1)

Land ==
  /\ ToLand # {}
  /\ landed' = landed \cup {Min(ToLand)}
  /\ landedUpTo' = Min(ToLand)
  /\ UNCHANGED <<inc, pairing, last, marked, expired, aged, intents, ctl, deleted, ackFloor, prog>>
  /\ UNCHANGED <<ckpt, cur, acct, stored, fin, acc, gapCtl, gapHole>>

StoreControl(c) ==
  /\ c \in ctl
  /\ c \notin stored
  /\ c[1] = inc
  /\ stored' = stored \cup {c}
  /\ UNCHANGED <<inc, pairing, last, marked, expired, aged, intents, ctl, deleted, ackFloor, prog>>
  /\ UNCHANGED <<landedUpTo, landed, ckpt, cur, acct, fin, acc, gapCtl, gapHole>>

Finalize ==
  /\ Ahead # {}
  /\ Head = ckpt + 1
  /\ LET r == Map[inc][Head] IN
       /\ r.s <= cur[r.o] + 1
       /\ cur' = [cur EXCEPT ![r.o] = IF r.s = cur[r.o] + 1 THEN r.s ELSE @]
       /\ acct' = [acct EXCEPT ![r.o] = @ \cup {r.s}]
  /\ ckpt' = Head
  /\ fin' = fin \cup {Head}
  /\ prog' = prog \cup {<<inc, pairing, Head>>}
  /\ UNCHANGED <<inc, pairing, last, marked, expired, aged, intents, ctl, deleted, ackFloor>>
  /\ UNCHANGED <<landedUpTo, landed, stored, acc, gapCtl, gapHole>>

\* The stored trims that cover position p in the current incarnation.
CoverOf(p) == {c \in stored : c[1] = inc /\ c[2] <= p /\ p <= c[3]}
Covered(H) == \A p \in H : CoverOf(p) # {}
\* The origin record the evidence names for p: the covering control's own map.
EvidRec(p) == LET c == CHOOSE c \in CoverOf(p) : TRUE IN Map[c[1]][p]
NewIn(H, o) == {EvidRec(p).s : p \in {q \in H : EvidRec(q).o = o}} \ (1..cur[o])
Contiguous(H) ==
  \A o \in Origins : NewIn(H, o) = (cur[o] + 1)..(cur[o] + Cardinality(NewIn(H, o)))

AcceptGap ==
  /\ Ahead # {}
  /\ Head > ckpt + 1
  /\ Covered(Hole)
  /\ Contiguous(Hole)
  /\ cur' = [o \in Origins |-> cur[o] + Cardinality(NewIn(Hole, o))]
  /\ acct' = [o \in Origins |-> acct[o] \cup NewIn(Hole, o)]
  /\ acc' = acc \cup {<<inc, p, EvidRec(p).o, EvidRec(p).s>> : p \in Hole}
  /\ ckpt' = Head - 1
  /\ gapCtl' = UNION {CoverOf(p) : p \in Hole}
  /\ gapHole' = <<ckpt + 1, Head - 1>>
  /\ UNCHANGED <<inc, pairing, last, marked, expired, aged, intents, ctl, deleted, ackFloor, prog>>
  /\ UNCHANGED <<landedUpTo, landed, stored, fin>>

\* --- pairing ----------------------------------------------------------------------

RePair ==
  /\ pairing < MaxPairing
  /\ pairing' = pairing + 1
  /\ ackFloor' = 0
  /\ UNCHANGED <<inc, last, marked, expired, aged, intents, ctl, deleted, prog>>
  /\ UNCHANGED exporterOnly

Recreate ==
  /\ inc = 1
  /\ pairing < MaxPairing
  /\ inc' = 2
  /\ pairing' = pairing + 1
  /\ last' = 0
  /\ marked' = {} /\ expired' = {} /\ aged' = {}
  /\ intents' = {} /\ deleted' = {}
  /\ ackFloor' = 0
  /\ landedUpTo' = 0 /\ landed' = {} /\ ckpt' = 0 /\ fin' = {}
  /\ UNCHANGED <<ctl, prog, cur, acct, stored, acc, gapCtl, gapHole>>

Init ==
  /\ inc = 1
  /\ pairing = 1
  /\ last = 0
  /\ marked = {} /\ expired = {} /\ aged = {}
  /\ intents = {} /\ ctl = {} /\ deleted = {}
  /\ ackFloor = 0
  /\ prog = {}
  /\ landedUpTo = 0 /\ landed = {}
  /\ ckpt = 0
  /\ cur = [o \in Origins |-> 0]
  /\ acct = [o \in Origins |-> {}]
  /\ stored = {}
  /\ fin = {}
  /\ acc = {}
  /\ gapCtl = {}
  /\ gapHole = <<0, 0>>

Next ==
  \/ Export
  \/ \E p \in Pos : Mark(p) \/ Expire(p) \/ Age(p)
  \/ \E f, t \in Pos : Sweep(f, t)
  \* Quantified over constant sets (membership is each action's own guard), so
  \* TLC's coverage reports these actions by name for the evidence gate.
  \/ \E f, t \in Pos : EmitControl(<<f, t>>)
  \/ \E f, t, p \in Pos : DeleteOne(<<f, t>>, p)
  \/ \E i \in Incs, pr \in 1..MaxPairing, fl \in Pos : ReadProgress(<<i, pr, fl>>)
  \/ Land
  \/ \E i \in Incs, f, t \in Pos : StoreControl(<<i, f, t>>)
  \/ Finalize
  \/ AcceptGap
  \/ RePair
  \/ Recreate

Spec == Init /\ [][Next]_vars

\* --- invariants -------------------------------------------------------------------

TypeOK ==
  /\ inc \in Incs
  /\ pairing \in 1..MaxPairing
  /\ last \in 0..N
  /\ marked \subseteq Pos /\ expired \subseteq Pos /\ aged \subseteq expired
  /\ intents \subseteq (Pos \X Pos)
  /\ ctl \subseteq (Incs \X Pos \X Pos)
  /\ deleted \subseteq Pos
  /\ ackFloor \in 0..N
  /\ prog \subseteq (Incs \X (1..MaxPairing) \X Pos)
  /\ landedUpTo \in 0..N /\ landed \subseteq Pos
  /\ ckpt \in 0..N
  /\ cur \in [Origins -> 0..2]
  /\ acct \in [Origins -> SUBSET OSeqs]
  /\ stored \subseteq ctl
  /\ fin \subseteq Pos
  /\ acc \subseteq (Incs \X Pos \X Origins \X OSeqs)

\* PUBLISH BEFORE DELETE: every deleted position is named by a trim control of
\* this incarnation already on the permanent control stream.
DeletedImpliesPublished ==
  \A p \in deleted : \E c \in ctl : c[1] = inc /\ c[2] <= p /\ p <= c[3]

\* THE CRASH FENCE: a row not yet marked `exported` is never trimmed.
PendingNeverTrimmed == deleted \subseteq marked

\* PERMANENT RECORDS ARE RETAINED: a deleted position never holds a permanent
\* record. The map instantiates a `pin`.
PermanentRecordsRetained == \A p \in deleted : Map[inc][p].k \notin PermanentKinds

\* A trim never outruns the peer: a deleted record was finalized by the peer in
\* this incarnation, or its own horizon passed.
TrimmedOnlyFinalizedOrPastHorizon == \A p \in deleted : p \in fin \/ p \in aged

\* The exporter's verified floor never exceeds the receiver's export checkpoint.
FloorNeverAheadOfReceiver == ackFloor <= ckpt

\* NO RETAINED RECORD IS SKIPPED: every position up to the checkpoint was
\* finalized or accepted as a loss, and only a trimmed position is a loss.
NoRetainedSkipped ==
  \A p \in 1..ckpt : p \in fin \/ \E a \in acc : a[1] = inc /\ a[2] = p
AcceptedOnlyTrimmed == \A a \in acc : a[1] = inc => a[2] \in deleted

\* INCARNATION ISOLATION: an accepted loss names the origin record the export
\* map of ITS incarnation holds at that position.
AcceptedMatchesExportMap ==
  \A a \in acc : a[3] = Map[a[1]][a[2]].o /\ a[4] = Map[a[1]][a[2]].s

\* ORIGIN CONTIGUITY: per origin, what is finalized or accepted is exactly a
\* prefix ending at the cursor — no origin position is skipped.
AccountedIsPrefix == \A o \in Origins : acct[o] = 1..cur[o]

\* Trim controls of one incarnation never overlap (a position is in one intent).
ControlsDisjoint ==
  \A c1, c2 \in ctl :
    (c1 # c2 /\ c1[1] = c2[1]) => (c1[3] < c2[2] \/ c2[3] < c1[2])

\* --- action properties ------------------------------------------------------------

\* NO REWIND: an origin cursor never decreases, and the export checkpoint never
\* decreases within an incarnation.
NoRewind ==
  [][/\ \A o \in Origins : cur'[o] >= cur[o]
     /\ inc' = inc => ckpt' >= ckpt]_vars

\* The verified floor only rises under one pairing.
FloorMonotoneWithinPairing == [][pairing' = pairing => ackFloor' >= ackFloor]_vars

\* Within one incarnation, when the checkpoint rises by more than one, every
\* position from ckpt + 1 to ckpt' - 1 is an accepted loss. `AcceptGap` writes the
\* audit rows of the whole hole in one step.
CheckpointJumpsOnlyWithAudit ==
  [][(inc' = inc /\ ckpt' > ckpt + 1)
       => \A p \in (ckpt + 1)..(ckpt' - 1) : \E a \in acc' : a[1] = inc /\ a[2] = p]_vars

\* spec-internal: comments only; no action, invariant or bound changes.
=============================================================================

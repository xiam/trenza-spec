-------------------------- MODULE EnrollmentRemote ----------------------------
(*
Trenza's REMOTE COPY: the federation finalizer applying a home domain's
`identity.revision` records to a subject's pin copy, in the home log's order,
with the effect and the replication cursor in one transaction. It applies,
DEFERS on a transiently claimed key, STOPS the source on a durably owned key
(`key_collision`, cursor unadvanced) and takes the operator resolution that
advances past that one record (its audit details are not modelled).
(PROTOCOL.md §14.2, §14.5–§14.6, §17.2; REFERENCE.md §9.2 step 6, §9.3, §14.2;
conformance §1d.)

WHY A MODULE OF ITS OWN. The copy needs the subject's history to ground its
guards: whether the head record's key is one the copy's own history holds, one
another principal at the remote durably owns, or one a pending local rotation
has only claimed. The home is abstracted to the stream it emits
(`docs/models/enrollment.md`, "The seam").

THE ASSUMED INTERFACE FROM THE CORE (`Enrollment.tla`). The stream the copy
consumes is the home's finalized history of ONE subject, in order, one record
per epoch: a rotation to a key, a suspension, or a retirement. The first record
is a rotation. An HONEST home
emits only what the core admits: every rotation key is new to the stream
(`KeyHistoryInjective`, `NoPrincipalRepinsOwnKey`), epochs are dense
(`EpochStepsByOne`), a retirement is the last record (`RetiredIsAbsorbing`).
`MaxDivergent = 1` lets the source emit ONE record an honest home never makes —
a rotation back to a key its own earlier records introduced — which is the
divergence REFERENCE §14.2 names. Whatever else a home might emit is not
modelled.

A KEY AT THE REMOTE IS HELD BY THE COPY'S OWN HISTORY (`remHist`), BY ANOTHER
PRINCIPAL AT THE REMOTE DURABLY (`remOwned`, the remote's own histories, which a
home cannot see: "two homes having introduced one key independently"), OR
CLAIMED TRANSIENTLY BY A PENDING LOCAL ROTATION THERE (`remRes`,
`source = 'reserved'`). The remote's local principals and their reservations are
abstracted to that set and that one optional key; their admission is the core's subject.

REFERENCES:
  - docs/models/enrollment-remote.md
*)
EXTENDS Naturals, FiniteSets, TLC

CONSTANTS
  MaxEpoch,     \* the deepest epoch
  Keys,         \* the key namespace: model values, interchangeable
  NoKey,        \* the absent key
  MaxDivergent  \* 0 an honest source; 1 one record an honest home never makes

Epochs == 1..MaxEpoch
KeySym == Permutations(Keys)
Ops    == {"none", "rotate", "suspend", "retire"}

VARIABLES
  srcOp,     \* [Epochs -> Ops] the home's finalized history of the subject
  srcKey,    \* [Epochs -> Keys \cup {NoKey}]
  srcLen,    \* how many records the home has finalized
  divUsed,   \* divergent records the source has emitted
  remOp,     \* [Epochs -> Ops] what the copy applied at each epoch
  remHist,   \* [Epochs -> Keys \cup {NoKey}] the copy's `pin_history`
  remSt,     \* the copy's pin state
  cur,       \* the replication cursor: records consumed (`last_origin_seq`)
  skipped,   \* epochs recorded collided-not-applied (`federated_collisions`)
  stopped,   \* the source is stopped on `key_collision`
  stopKey,   \* the colliding key of the stop
  stopOwner, \* the diagnostic's owner: "other", "self" or "none"
  deferred,  \* the head record was deferred on a transient claim
  remOwned,  \* keys other principals at the remote durably own
  remRes     \* the key a pending local rotation at the remote has claimed

vars == <<srcOp, srcKey, srcLen, divUsed, remOp, remHist, remSt, cur, skipped,
          stopped, stopKey, stopOwner, deferred, remOwned, remRes>>

RangeOf(f) == { f[e] : e \in Epochs } \ {NoKey}
Held == remOwned \cup RangeOf(remHist)
SrcKeys == RangeOf(srcKey)

\* The head of the source: the record at the cursor's successor, if emitted.
HasHead == cur < srcLen
HeadOp  == srcOp[cur + 1]
HeadKey == srcKey[cur + 1]

\* --- the home emits (the core's output, abstracted) ---------------------------

HomeDone == srcLen > 0 /\ srcOp[srcLen] = "retire"

\* An HONEST record: a rotation to a key no earlier record used, a suspension, or
\* a retirement; nothing after a retirement.
EmitHonest ==
  /\ srcLen < MaxEpoch
  /\ ~HomeDone
  /\ \E o \in {"rotate", "suspend", "retire"} :
       \E k \in (IF o = "rotate" THEN Keys \ SrcKeys ELSE {NoKey}) :
         /\ (srcLen = 0 => o = "rotate")
         /\ srcOp' = [srcOp EXCEPT ![srcLen + 1] = o]
         /\ srcKey' = [srcKey EXCEPT ![srcLen + 1] = k]
  /\ srcLen' = srcLen + 1
  /\ UNCHANGED <<divUsed, remOp, remHist, remSt, cur, skipped, stopped, stopKey,
                 stopOwner, deferred, remOwned, remRes>>

\* A DIVERGENT record: a rotation back to a key an earlier record introduced,
\* which an honest home refuses `key_already_enrolled` and never emits.
EmitDivergent ==
  /\ divUsed < MaxDivergent
  /\ srcLen < MaxEpoch
  /\ srcLen > 0
  /\ ~HomeDone
  /\ \E k \in SrcKeys :
       /\ srcOp' = [srcOp EXCEPT ![srcLen + 1] = "rotate"]
       /\ srcKey' = [srcKey EXCEPT ![srcLen + 1] = k]
  /\ srcLen' = srcLen + 1
  /\ divUsed' = divUsed + 1
  /\ UNCHANGED <<remOp, remHist, remSt, cur, skipped, stopped, stopKey, stopOwner,
                 deferred, remOwned, remRes>>

\* --- the remote's local principals (the core's subject, abstracted) -----------

\* A pending local rotation at the remote claims a key at its reservation.
LocalClaim ==
  /\ remRes = NoKey
  /\ \E k \in Keys \ Held : remRes' = k
  /\ UNCHANGED <<srcOp, srcKey, srcLen, divUsed, remOp, remHist, remSt, cur,
                 skipped, stopped, stopKey, stopOwner, deferred, remOwned>>

\* The claim becomes a pin: the key is now durably owned.
LocalFinalize ==
  /\ remRes # NoKey
  /\ remOwned' = remOwned \cup {remRes}
  /\ remRes' = NoKey
  /\ deferred' = FALSE
  /\ UNCHANGED <<srcOp, srcKey, srcLen, divUsed, remOp, remHist, remSt, cur,
                 skipped, stopped, stopKey, stopOwner>>

\* The barrier discards a reservation whose record never landed, releasing the claim.
LocalDiscard ==
  /\ remRes # NoKey
  /\ remRes' = NoKey
  /\ deferred' = FALSE
  /\ UNCHANGED <<srcOp, srcKey, srcLen, divUsed, remOp, remHist, remSt, cur,
                 skipped, stopped, stopKey, stopOwner, remOwned>>

\* --- the federation finalizer (REFERENCE §14.2) -------------------------------

\* APPLY: the next record applies, its effect and the advanced cursor in one
\* transaction. A rotation applies only if its key is free in every history the
\* remote holds and not claimed; a suspension or retirement carries no key.
Apply ==
  /\ ~stopped
  /\ HasHead
  /\ \/ HeadOp # "rotate"
     \/ HeadKey # remRes /\ HeadKey \notin Held
  /\ remOp' = [remOp EXCEPT ![cur + 1] = HeadOp]
  /\ remHist' = [remHist EXCEPT ![cur + 1] = HeadKey]
  /\ remSt' = CASE HeadOp = "rotate" -> "pinned"
                [] HeadOp = "suspend" -> "suspended"
                [] OTHER -> "retired"
  /\ cur' = cur + 1
  /\ deferred' = FALSE
  /\ UNCHANGED <<srcOp, srcKey, srcLen, divUsed, skipped, stopped, stopKey,
                 stopOwner, remOwned, remRes>>

\* DEFER: the key is one a pending local rotation has only CLAIMED. The
\* `deferred` flag is set; the record stays at the head, and the copy, the cursor
\* and the stop do not change.
Defer ==
  /\ ~stopped
  /\ HasHead
  /\ HeadOp = "rotate"
  /\ HeadKey = remRes
  /\ deferred' = TRUE
  /\ UNCHANGED <<srcOp, srcKey, srcLen, divUsed, remOp, remHist, remSt, cur,
                 skipped, stopped, stopKey, stopOwner, remOwned, remRes>>

\* COLLIDE: the key is one another principal at the remote DURABLY owns, or one
\* the copy's own history already holds. The source is stopped with the cursor
\* unadvanced, and the diagnostic names the owner.
Collide ==
  /\ ~stopped
  /\ HasHead
  /\ HeadOp = "rotate"
  /\ HeadKey # remRes
  /\ HeadKey \in Held
  /\ stopped' = TRUE
  /\ stopKey' = HeadKey
  /\ stopOwner' = IF HeadKey \in remOwned THEN "other" ELSE "self"
  /\ deferred' = FALSE
  /\ UNCHANGED <<srcOp, srcKey, srcLen, divUsed, remOp, remHist, remSt, cur,
                 skipped, remOwned, remRes>>

\* The OPERATOR RESOLUTION: the record is recorded collided-not-applied,
\* the copy becomes `suspended` at that epoch with no key, and the cursor
\* advances PAST THAT ONE RECORD; the stop is cleared.
Resolve ==
  /\ stopped
  /\ remOp' = [remOp EXCEPT ![cur + 1] = "suspend"]
  /\ remHist' = [remHist EXCEPT ![cur + 1] = NoKey]
  /\ remSt' = "suspended"
  /\ cur' = cur + 1
  /\ skipped' = skipped \cup {cur + 1}
  /\ stopped' = FALSE
  /\ stopKey' = NoKey
  /\ stopOwner' = "none"
  /\ UNCHANGED <<srcOp, srcKey, srcLen, divUsed, deferred, remOwned, remRes>>

Init ==
  /\ srcOp = [e \in Epochs |-> "none"]
  /\ srcKey = [e \in Epochs |-> NoKey]
  /\ srcLen = 0
  /\ divUsed = 0
  /\ remOp = [e \in Epochs |-> "none"]
  /\ remHist = [e \in Epochs |-> NoKey]
  /\ remSt = "none"
  /\ cur = 0
  /\ skipped = {}
  /\ stopped = FALSE
  /\ stopKey = NoKey
  /\ stopOwner = "none"
  /\ deferred = FALSE
  /\ remOwned = {}
  /\ remRes = NoKey

Next ==
  \/ EmitHonest \/ EmitDivergent
  \/ LocalClaim \/ LocalFinalize \/ LocalDiscard
  \/ Apply \/ Defer \/ Collide \/ Resolve

Spec == Init /\ [][Next]_vars

\* Weak fairness for the termination properties (never used with SYMMETRY): a
\* head that stays enabled is applied or stops the source, the operator resolves a stop, and a
\* pending local reservation resolves (its barrier and finalization bound it, §9.2).
\* `Defer` has none.
Fairness ==
  /\ WF_vars(Apply)
  /\ WF_vars(Collide)
  /\ WF_vars(Resolve)
  /\ WF_vars(LocalFinalize \/ LocalDiscard)

FairSpec == Spec /\ Fairness

\* --- invariants ---------------------------------------------------------------

TypeOK ==
  /\ srcOp \in [Epochs -> Ops]
  /\ srcKey \in [Epochs -> Keys \cup {NoKey}]
  /\ srcLen \in 0..MaxEpoch
  /\ divUsed \in 0..MaxDivergent
  /\ remOp \in [Epochs -> Ops]
  /\ remHist \in [Epochs -> Keys \cup {NoKey}]
  /\ remSt \in {"none", "pinned", "suspended", "retired"}
  /\ cur \in 0..MaxEpoch
  /\ skipped \subseteq Epochs
  /\ stopped \in BOOLEAN
  /\ stopKey \in Keys \cup {NoKey}
  /\ stopOwner \in {"none", "other", "self"}
  /\ deferred \in BOOLEAN
  /\ remOwned \subseteq Keys
  /\ remRes \in Keys \cup {NoKey}

\* One key, one owner at the remote: the copy's history is injective, and
\* it shares no key with another principal's durable history or a live claim.
CopyKeysHaveOneOwner ==
  /\ remOwned \cap RangeOf(remHist) = {}
  /\ remRes \notin Held
  /\ \A e1, e2 \in Epochs :
       remHist[e1] # NoKey /\ remHist[e1] = remHist[e2] => e1 = e2

\* The copy is the home's history in the home's order: every applied epoch is the
\* home's record at that epoch, except the epochs an operator resolved, which
\* carry no key.
CopyIsHomePrefix ==
  \A e \in Epochs :
    e <= cur /\ e \notin skipped =>
      remOp[e] = srcOp[e] /\ remHist[e] = srcKey[e]

\* The copy holds nothing past its cursor, and a resolved epoch holds no key.
CursorBoundsCopy ==
  /\ \A e \in Epochs : e > cur => remOp[e] = "none" /\ remHist[e] = NoKey
  /\ \A e \in skipped : e <= cur /\ remHist[e] = NoKey

\* When the copy is retired, the source has no record after the cursor.
RetiredCopyIsLast ==
  remSt = "retired" => \A e \in Epochs : e > cur => srcOp[e] = "none"

\* The diagnostic names the owner. A stop on a key another principal owns says
\* so; a stop naming the subject itself is only ever a divergent source.
StopNamesOwner ==
  /\ stopped => stopKey # NoKey /\ stopKey = HeadKey
       /\ stopOwner = (IF stopKey \in remOwned THEN "other" ELSE "self")
  /\ ~stopped => stopOwner = "none"

\* An honest home never makes a record that collides with the copy's own history;
\* it can still meet a key another principal at the remote durably owns (two
\* homes introducing one key), so a collision does NOT mean the source diverged.
OwnHistoryCollisionNeedsDivergentSource ==
  stopOwner = "self" => divUsed > 0

\* The key a stop names is held by the copy or the remote when it stops.
StoppedKeyIsHeld == stopped => stopKey \in Held

\* --- action properties -----------------------------------------------------------

\* The effect and the cursor are one transaction: the copy changes in the step
\* that advances the cursor, and in no other.
EffectWithCursor ==
  [][(remHist' # remHist \/ remOp' # remOp \/ remSt' # remSt) <=> cur' # cur]_vars

\* The cursor moves by one record at a time.
CursorStepsByOne == [][cur' # cur => cur' = cur + 1]_vars

\* A step that sets `deferred` leaves the cursor and the copy's history unchanged
\* and ends without a stop.
DeferCommitsNothing ==
  [][deferred' /\ ~deferred
       => cur' = cur /\ remHist' = remHist /\ ~stopped']_vars

\* A transient claim never stops the source: the stop step never names a key a
\* pending local rotation has only claimed.
ClaimDefersNeverCollides ==
  [][(~stopped /\ stopped') => stopKey' # remRes]_vars

\* A stop leaves the cursor and the copy's history unchanged.
StopLeavesCursor ==
  [][(~stopped /\ stopped') => cur' = cur /\ remHist' = remHist]_vars

\* While the source is stopped, the cursor moves only in a step that clears the
\* stop, and by one record.
StoppedAppliesNothing ==
  [][stopped => (cur' # cur => ~stopped' /\ cur' = cur + 1)]_vars

\* The resolution advances past exactly the one stopping record and suspends the
\* copy at that epoch with no key.
ResolutionAdvancesPastOneRecord ==
  [][(stopped /\ ~stopped')
       => cur' = cur + 1 /\ remSt' = "suspended" /\ remHist'[cur + 1] = NoKey
          /\ skipped' = skipped \cup {cur + 1}]_vars

\* The retirement is absorbing at the copy.
RetiredCopyAbsorbing ==
  [][remSt = "retired" => remSt' = "retired" /\ cur' = cur]_vars

\* The copy's history changes only in a step that consumes the head record or
\* clears a stop.
CopyNeverAdmits ==
  [][remHist' # remHist => (HasHead /\ cur' = cur + 1) \/ (stopped /\ ~stopped')]_vars

\* --- liveness (run without SYMMETRY, `EnrollmentRemoteLiveness.cfg`) -------------

\* The deferral FLAG clears. This is narrower than "the deferred record is
\* consumed": a local principal can claim the head's key again after each
\* discard, so the head can stay at the cursor for ever under this fairness. The
\* probe `M10` of `tools/tla/probes/EnrollmentRemote.json` ends in a counterexample
\* to `DeferredHeadConsumed`. An assumption that such claims end would exclude this
\* behaviour; REFERENCE §9.2 does not state one and this model does not make one.
DeferredEventuallyResolves == deferred ~> ~deferred

\* A stop is eventually cleared.
StoppedSourceResumes == stopped ~> ~stopped

\* NOT CLAIMED (see `DeferredEventuallyResolves`): a deferred head is consumed.
\* Defined so the probe can show it fails under the stated fairness.
DeferredHeadConsumed == (deferred /\ cur = 0) ~> (cur > 0)

\* spec-internal: comments only; no action, invariant or bound changes.
=============================================================================

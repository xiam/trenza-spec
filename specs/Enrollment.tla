---------------------------- MODULE Enrollment --------------------------------
(*
Trenza's TRUST CONTROL PLANE, the CORE: the `identity.revision` pin
machine with its three pin states, the authority partition and the attestation
gate, the transport fence, the reserve / append / finalize seam that makes a
decision durable before its record can reach the log (with the key claim, the
crash window and the rebuild barrier), and the ONE key namespace.
(PROTOCOL.md §3.3, §3.4, §9, §14.3, §14.5–§14.6, §17.2, §17.2.3;
REFERENCE.md §3.5, §7.3, §9.2–§9.3, §14.2.)

FOUR MODELS, ONE SLICE EACH. This module is the core. `EnrollmentRemote.tla` is
the remote copy (the federation finalizer's apply / defer / collide / resolve over
the history of one subject), `EnrollmentLedger.tla` extends this module with the permanent-refusal
rows and the retention sweep at smaller constants, and `EnrollmentRecord.tla`
is the enrollment channel. The scope-and-abstraction matrix stays
whole in `docs/models/enrollment.md`; each row names the module that owns it.

THE RULES ARE STATED ONCE. `Verdict` is the precedence order of a
revision in PROTOCOL.md §17.2: the transport fence, Phase A (the authority
partition, the predecessor-key rule), Phase B (form, subject state, the numeric
rule, the operation). Exact replay and the stream and sequence binding are not in
it. `Reserve` needs `Verdict(c) = "accept"`; `Genesis` has its own guards.

A REFUSAL IS NOT A STATE HERE. Every non-`accept` cell leaves this module's
state graph unchanged: a Phase A drop writes nothing, and a Phase B permanent
refusal writes one rejected tombstone (a row) and no pin or key effect. The row
is the ledger's subject (`EnrollmentLedger.tla`); the absence of any pin or key
effect is what this module's reservation guards stand for.

THE ONE NAMESPACE. `key_ownership` is a VIEW over the four things that
insert into it: the pin histories (`histKey`), the enrollment claim (`enr`, step
1 of the channel), the broker's attested keys (`bKeys`) and a rotation's
reservation (`claim`). Each is a variable; the view `KeyTaken` is what every
inserting path reads, and `OneOwnerPerKey` is the check that the view is a
function.

THE ASSUMED INTERFACE TO THE CHANNEL (`EnrollmentRecord.tla`):
  * `EnrollClaim` stands for the channel's step 1 (§17.2.1): the key namespace
    insert of an enrollment, disabled for a taken key. The channel models the
    refusal `key_already_enrolled` in its own namespace (`FailKey`).
  * `Genesis` stands for the broker's genesis `identity.revision` of a subject
    whose enrollment committed. The channel checks the record-side ordering
    (commit, genesis through admission, finalization, the re-drive) and ASSUMES
    this module's single-writer admission.
  * Credential state is not modelled here. `FenceOK` reads the route and the PIN
    state only: it is the pin-state half of the transport fence. The channel's
    credential ledger owns the revocation of the credentials.

REFERENCES:
  - docs/models/enrollment.md
*)
EXTENDS Naturals, FiniteSets, TLC

CONSTANTS
  Actors,    \* ordinary principals 1..Actors
  MaxEpoch,  \* the deepest epoch
  Keys,      \* the key namespace: model values, interchangeable
  NoKey,     \* the absent key
  MaxOrds,   \* the length of the admission order
  MaxCrash   \* bound on broker crashes

\* --- derived sets -----------------------------------------------------------

Ordinary == 1..Actors
Root     == Actors + 1
Subjects == Ordinary \cup {Root}
Epochs   == 1..MaxEpoch
Ords     == 1..MaxOrds
Broker   == Actors + 2
Pubs     == {Root, Broker}
Routes   == {"self", "authority"}
Ops      == {"rotate", "revoke"}
PinStates    == {"pinned", "suspended", "retired"}
StreamStates == {"live", "expired", "retired"}
\* Keys are only ever compared for equality, so the namespace is symmetric.
KeySym   == Permutations(Keys)

NoOrd   == 0
NoSubj  == 0
NoEpoch == 0

\* The reservation (`pending_acceptance`, §9.3). `row = NoOrd` is "none".
PendRec ==
  [ row |-> NoOrd, subj |-> NoSubj, ep |-> NoEpoch, op |-> "rotate",
    retire |-> FALSE, key |-> NoKey, route |-> "self", pub |-> Root,
    ent |-> 1 ]

\* The enrollment's step-1 claim: one in flight, held until its genesis finalizes.
NoEnr == [subj |-> NoSubj, key |-> NoKey]

\* --- variables --------------------------------------------------------------

VARIABLES
  pinSt,      \* [Subjects -> PinStates]
  pinEp,      \* [Subjects -> Epochs \cup {NoEpoch}]
  histKey,    \* [Subjects -> [Epochs -> Keys \cup {NoKey}]] — `pin_history`
  streamSt,   \* [Subjects -> StreamStates] — the retirement effect's third part
  enr,        \* the enrollment key claim (NoEnr when none)
  bKeys,      \* the keys the broker's attestations have named
  attOK,      \* the effective attestation is present and unexpired
  nextRow,    \* the producer cursor: the next position, which a reservation FORECASTS
              \* and only a finalized tombstone (or a permanent refusal) consumes
  tRes,       \* [Ords -> {"none","gen","rev","rejected"}] the acceptance index
  log,        \* the rows whose record reached the log
  pend,       \* the reservation
  claim,      \* the rotation's key claim in `key_ownership` (`source = 'reserved'`)
  indexValid, \* the acceptance index is consistent (no crash in doubt)
  crashes,
  member,     \* the membership the entitlement is resolved from (1 or 2)
  entOut      \* the entitlement the last finalization wrote (0 = none yet)

vars == <<pinSt, pinEp, histKey, streamSt, enr, bKeys, attOK, nextRow, tRes,
          log, pend, claim, indexValid, crashes, member, entOut>>

\* --- the pin predicates -----------------------------------------------------

HasPin(s)       == pinEp[s] # NoEpoch
IsPinned(s)     == pinSt[s] = "pinned" /\ HasPin(s)
IsSuspended(s)  == pinSt[s] = "suspended" /\ HasPin(s)
IsRetired(s)    == pinSt[s] = "retired"

\* The predecessor key a self revision at epoch `e` must be signed by.
PredecessorKey(s, e) == IF e > 1 THEN histKey[s][e - 1] ELSE NoKey

RangeOf(s) == { histKey[s][e] : e \in Epochs } \ {NoKey}

\* --- the ONE key namespace, as a VIEW ---------------------------------

KeyPinned(k)   == \E s \in Subjects : k \in RangeOf(s)
KeyReserved(k) == k # NoKey /\ k = claim
KeyEnrolling(k) == k # NoKey /\ k = enr.key
KeyAttested(k) == k \in bKeys
KeyTaken(k) == KeyPinned(k) \/ KeyReserved(k) \/ KeyEnrolling(k) \/ KeyAttested(k)

\* --- the authority partition ------------------------------------------

AuthorityHolds(pub, s) ==
  s \in Ordinary /\ (pub = Root \/ (pub = Broker /\ attOK))

\* The pin-state half of the transport fence. A self-route request is
\* authenticated by the subject's own credential, which a suspended or retired
\* subject no longer has; the authority route is authenticated by the publisher's.
FenceOK(s, r) == r = "self" => ~(IsSuspended(s) \/ IsRetired(s))

\* --- the one precedence order (PROTOCOL §17.2) -------------------------

Verdict(c) ==
  IF ~FenceOK(c.subject, c.route) THEN "fence"
  ELSE IF c.subject = Root /\ c.op = "revoke" THEN "authority_invalid"
  ELSE IF c.route = "authority" /\ ~AuthorityHolds(c.pub, c.subject)
       THEN "authority_invalid"
  ELSE IF c.route = "self" /\ PredecessorKey(c.subject, c.epoch) = NoKey
       THEN "sig_invalid"
  ELSE IF ~HasPin(c.subject) THEN "sig_invalid"
  ELSE IF ~c.formOk
       THEN IF c.op = "revoke" THEN "revocation_form_invalid"
            ELSE "identity_revision_form_invalid"
  ELSE IF IsRetired(c.subject) THEN "actor_retired"
  ELSE IF c.epoch < pinEp[c.subject] THEN "identity_revision_stale_epoch"
  ELSE IF c.epoch = pinEp[c.subject] THEN "identity_conflict"
  ELSE IF c.epoch > pinEp[c.subject] + 1 THEN "identity_epoch_gap"
  ELSE IF c.op = "revoke" /\ c.retire /\ c.route = "self"
       THEN "retire_not_authorized"
  ELSE IF c.op = "rotate" /\ KeyTaken(c.key) THEN "key_already_enrolled"
  ELSE "accept"

PermanentCells ==
  {"revocation_form_invalid", "identity_revision_form_invalid", "actor_retired",
   "identity_revision_stale_epoch", "identity_conflict", "identity_epoch_gap",
   "retire_not_authorized", "key_already_enrolled"}

Cand(s, r, o, b, ep, k, pub, f) ==
  [ subject |-> s, route |-> r, op |-> o, retire |-> b, epoch |-> ep,
    key |-> k, pub |-> pub, formOk |-> f ]

\* The candidates the admitting actions enumerate: only the fields a cell reads.
\* The `retire` flag of a rotation, the key of a revocation and the publisher of the
\* self route have fixed values.
Cands(f) ==
  { Cand(s, "self", "rotate", FALSE, ep, k, Root, f) :
      s \in Subjects, ep \in Epochs, k \in Keys }
  \cup { Cand(s, "authority", "rotate", FALSE, ep, k, p, f) :
      s \in Subjects, ep \in Epochs, k \in Keys, p \in Pubs }
  \cup { Cand(s, "self", "revoke", b, ep, NoKey, Root, f) :
      s \in Subjects, ep \in Epochs, b \in BOOLEAN }
  \cup { Cand(s, "authority", "revoke", b, ep, NoKey, p, f) :
      s \in Subjects, ep \in Epochs, b \in BOOLEAN, p \in Pubs }

\* --- the effects of an accepted record, written verbatim from the reservation --

FinalizeEffects(p) ==
  /\ tRes' = [tRes EXCEPT ![p.row] = IF p.op = "genesis" THEN "gen" ELSE "rev"]
  /\ pinSt' = [pinSt EXCEPT ![p.subj] =
       IF p.op = "revoke" /\ p.retire THEN "retired"
       ELSE IF p.op = "revoke" THEN "suspended"
       ELSE "pinned"]
  /\ pinEp' = [pinEp EXCEPT ![p.subj] = p.ep]
  /\ histKey' = [histKey EXCEPT ![p.subj] =
       IF p.op # "revoke" THEN [histKey[p.subj] EXCEPT ![p.ep] = p.key]
       ELSE histKey[p.subj]]
  /\ streamSt' = [streamSt EXCEPT ![p.subj] =
       IF p.op = "revoke" /\ p.retire THEN "retired" ELSE streamSt[p.subj]]
  /\ enr' = IF p.op = "genesis" THEN NoEnr ELSE enr
  /\ claim' = NoKey
  /\ entOut' = p.ent
  /\ nextRow' = nextRow + 1

Landed == pend.row # NoOrd /\ pend.row \in log

\* --- RESERVE: the durable decision, with the key claim (§9.2 step 6) ----------

\* One serialized transaction judges the fence and Phase B under the store's
\* current state and commits the reservation, and for a rotation the claim. Every
\* epoch is enumerated, so a gapped, stale or conflicting epoch is a candidate the
\* verdict must refuse: removing that cell can let the record through.
Reserve ==
  \E c \in Cands(TRUE) :
    /\ indexValid
    /\ pend.row = NoOrd
    /\ nextRow <= MaxOrds
    /\ Verdict(c) = "accept"
    /\ pend' = [row |-> nextRow, subj |-> c.subject, ep |-> c.epoch, op |-> c.op,
                retire |-> c.retire, key |-> c.key, route |-> c.route,
                pub |-> c.pub, ent |-> member]
    /\ claim' = IF c.op = "rotate" THEN c.key ELSE NoKey
    /\ UNCHANGED <<pinSt, pinEp, histKey, streamSt, enr, bKeys, attOK, nextRow, tRes, log,
                   indexValid, crashes, member, entOut>>

\* STEP 1 OF THE CHANNEL: the enrollment claims its candidate key.
EnrollClaim ==
  \E s \in Subjects, k \in Keys :
    /\ ~HasPin(s)
    /\ enr = NoEnr
    /\ ~KeyTaken(k)
    /\ enr' = [subj |-> s, key |-> k]
    /\ UNCHANGED <<pinSt, pinEp, histKey, streamSt, bKeys, attOK, nextRow, tRes,
                   log, pend, claim, indexValid, crashes, member, entOut>>

\* A GENESIS: the broker publishes the genesis of the subject whose enrollment
\* committed. One route (§17.2): the broker principal under an effective
\* attestation, a subject with no pin, epoch 1, the key the enrollment claimed.
Genesis ==
  /\ indexValid
  /\ pend.row = NoOrd
  /\ nextRow <= MaxOrds
  /\ attOK
  /\ enr # NoEnr
  /\ ~HasPin(enr.subj)
  /\ pend' = [row |-> nextRow, subj |-> enr.subj, ep |-> 1, op |-> "genesis",
              retire |-> FALSE, key |-> enr.key, route |-> "authority",
              pub |-> Broker, ent |-> member]
  /\ UNCHANGED <<pinSt, pinEp, histKey, streamSt, enr, bKeys, attOK, nextRow, tRes, log,
                 claim, indexValid, crashes, member, entOut>>

\* APPEND: the JetStream write of the reserved record at its reserved position.
Append ==
  /\ indexValid
  /\ pend.row # NoOrd
  /\ pend.row \notin log
  /\ log' = log \cup {pend.row}
  /\ UNCHANGED <<pinSt, pinEp, histKey, streamSt, enr, bKeys, attOK, nextRow,
                 tRes, pend, claim, indexValid, crashes, member, entOut>>

\* FINALIZE: ONE transaction — the tombstone and the pin effect (or the
\* retirement effect), written from the recorded decision and never re-judged,
\* the entitlement rows at the recorded membership, and the reservation deleted
\* (its claim turned into the pin).
Finalize ==
  /\ indexValid
  /\ Landed
  /\ FinalizeEffects(pend)
  /\ pend' = PendRec
  /\ UNCHANGED <<bKeys, attOK, log, indexValid, crashes, member>>

\* --- the authority partition: the attestation (§17.2.3) ----------------------

\* An attestation names a `broker_key`, which inserts into the one namespace; a
\* taken key is refused (a stutter here). Bounded at two attestations.
Attest ==
  \E k \in Keys :
    /\ ~attOK
    /\ Cardinality(bKeys) < 2
    /\ ~KeyTaken(k)
    /\ bKeys' = bKeys \cup {k}
    /\ attOK' = TRUE
    /\ UNCHANGED <<pinSt, pinEp, histKey, streamSt, enr, nextRow, tRes, log, pend,
                   claim, indexValid, crashes, member, entOut>>

\* The attestation revocation form: the broker loses its authority. The broker
\* principal has no pin and so no suspension; its key stays in the namespace.
RevokeAttestation ==
  /\ attOK
  /\ attOK' = FALSE
  /\ UNCHANGED <<pinSt, pinEp, histKey, streamSt, enr, bKeys, nextRow, tRes, log,
                 pend, claim, indexValid, crashes, member, entOut>>

\* The membership the entitlement is resolved from changes once, so a
\* re-resolution under the restart membership would differ from the recorded one.
MemberChange ==
  /\ member = 1
  /\ member' = 2
  /\ UNCHANGED <<pinSt, pinEp, histKey, streamSt, enr, bKeys, attOK, nextRow, tRes,
                 log, pend, claim, indexValid, crashes, entOut>>

\* --- crash and the rebuild barrier ------------------------------------------

\* The broker crash: the acceptance index is in doubt. Every committed pin and
\* the cursor are durable; the reservation and the log are durable.
Crash ==
  /\ crashes < MaxCrash
  /\ indexValid
  /\ indexValid' = FALSE
  /\ crashes' = crashes + 1
  /\ UNCHANGED <<pinSt, pinEp, histKey, streamSt, enr, bKeys, attOK, nextRow, tRes,
                 log, pend, claim, member, entOut>>

\* THE REBUILD BARRIER (§9.2 step 7). A reservation whose record IS in the
\* log is finalized exactly as the acceptance transaction would have, FROM THE
\* RECORDED DECISION. A reservation whose record never reached the log is
\* DISCARDED and its key claim RELEASED. A discard consumes nothing: the forecast
\* position is simply the next reservation's.
Rebuild ==
  /\ ~indexValid
  /\ indexValid' = TRUE
  /\ IF Landed
       THEN /\ FinalizeEffects(pend)
            /\ pend' = PendRec
       ELSE /\ pend' = PendRec
            /\ claim' = NoKey
            /\ UNCHANGED <<pinSt, pinEp, histKey, streamSt, enr, tRes, entOut, nextRow>>
  /\ UNCHANGED <<bKeys, attOK, log, crashes, member>>

\* --- Init, Next --------------------------------------------------------------

Init ==
  /\ pinSt = [s \in Subjects |-> "pinned"]
  /\ pinEp = [s \in Subjects |-> NoEpoch]
  /\ histKey = [s \in Subjects |-> [e \in Epochs |-> NoKey]]
  /\ streamSt = [s \in Subjects |-> "live"]
  /\ enr = NoEnr
  /\ bKeys = {}
  /\ attOK = FALSE
  /\ nextRow = 1
  /\ tRes = [n \in Ords |-> "none"]
  /\ log = {}
  /\ pend = PendRec
  /\ claim = NoKey
  /\ indexValid = TRUE
  /\ crashes = 0
  /\ member = 1
  /\ entOut = 0

Next ==
  \/ Reserve \/ EnrollClaim \/ Genesis \/ Append \/ Finalize
  \/ Attest \/ RevokeAttestation \/ MemberChange
  \/ Crash \/ Rebuild

Spec == Init /\ [][Next]_vars

\* --- invariants -------------------------------------------------------------

TypeOK ==
  /\ pinSt \in [Subjects -> PinStates]
  /\ pinEp \in [Subjects -> Epochs \cup {NoEpoch}]
  /\ histKey \in [Subjects -> [Epochs -> Keys \cup {NoKey}]]
  /\ streamSt \in [Subjects -> StreamStates]
  /\ enr.subj \in Subjects \cup {NoSubj}
  /\ enr.key \in Keys \cup {NoKey}
  /\ bKeys \subseteq Keys
  /\ attOK \in BOOLEAN
  /\ nextRow \in 1..(MaxOrds + 1)
  /\ tRes \in [Ords -> {"none", "gen", "rev", "rejected"}]
  /\ log \subseteq Ords
  /\ pend.row \in Ords \cup {NoOrd}
  /\ pend.subj \in Subjects \cup {NoSubj}
  /\ pend.ep \in Epochs \cup {NoEpoch}
  /\ pend.op \in Ops \cup {"genesis"}
  /\ pend.retire \in BOOLEAN
  /\ pend.key \in Keys \cup {NoKey}
  /\ pend.route \in Routes
  /\ pend.pub \in Pubs
  /\ pend.ent \in {1, 2}
  /\ claim \in Keys \cup {NoKey}
  /\ indexValid \in BOOLEAN
  /\ crashes \in 0..MaxCrash
  /\ member \in {1, 2}
  /\ entOut \in {0, 1, 2}

\* Every key has at most one owner across the four inserting paths: the
\* subject whose history, enrollment or reservation holds it, or the broker. A
\* subject's enrollment claim and the genesis reservation it becomes are one owner.
Owners(k) ==
  { s \in Subjects : k \in RangeOf(s) }
  \cup (IF KeyReserved(k) THEN {pend.subj} ELSE {})
  \cup (IF KeyEnrolling(k) THEN {enr.subj} ELSE {})
  \cup (IF KeyAttested(k) THEN {Broker} ELSE {})

OneOwnerPerKey == \A k \in Keys : Cardinality(Owners(k)) <= 1

\* No key appears twice across every pin history the domain holds.
KeyHistoryInjective ==
  \A s1, s2 \in Subjects, e1, e2 \in Epochs :
    histKey[s1][e1] # NoKey /\ histKey[s1][e1] = histKey[s2][e2]
      => s1 = s2 /\ e1 = e2

\* A principal never pins its own historical key again (the all-path never-repin).
NoPrincipalRepinsOwnKey ==
  \A s \in Subjects, e1, e2 \in Epochs :
    histKey[s][e1] # NoKey /\ histKey[s][e1] = histKey[s][e2] => e1 = e2

\* The claim is exactly the key of the reserved rotation, and empty when no
\* rotation is reserved.
ClaimIsReservationKey ==
  claim = IF pend.row # NoOrd /\ pend.op = "rotate" THEN pend.key ELSE NoKey

\* The shape of the pin against its history: the frontier carries the key of a
\* pinned subject and no key at a suspension or a retirement, nothing sits above
\* the frontier, and any history starts at epoch 1.
PinShape ==
  \A s \in Subjects :
    /\ IsPinned(s) => histKey[s][pinEp[s]] # NoKey
    /\ (IsSuspended(s) \/ IsRetired(s)) => histKey[s][pinEp[s]] = NoKey
    /\ \A e \in Epochs : e > pinEp[s] => histKey[s][e] = NoKey
    /\ HasPin(s) => histKey[s][1] # NoKey
    /\ ~HasPin(s) => pinSt[s] = "pinned"

\* The root is inside the linearization and is never suspended or retired.
RootNeverSuspendedOrRetired == pinSt[Root] = "pinned"

\* The fence is evaluated at the reservation: no reservation exists for a
\* self-route request of a subject that is suspended or retired.
FenceHeldAtReservation ==
  pend.row # NoOrd /\ pend.route = "self" =>
    ~(IsSuspended(pend.subj) \/ IsRetired(pend.subj))

\* The reservation was judged against the pin's frontier: the record is the
\* successor of the epoch the pin holds, until the finalization. The signature and
\* the signer's key are not modelled.
ReservationJudgedAtFrontier ==
  pend.row # NoOrd => pend.ep = pinEp[pend.subj] + 1

\* Durability: every record in the log has a decision durable beside it — the
\* reservation that will finalize it or the tombstone that did.
LoggedHasDecision ==
  \A n \in log : tRes[n] \in {"gen", "rev"} \/ pend.row = n

\* The reservation is at the cursor's position, which has no tombstone; every
\* tombstone is below the cursor; every logged row is below it or is the reservation.
PendIsFresh ==
  /\ pend.row # NoOrd => pend.row = nextRow /\ tRes[pend.row] = "none"
  /\ \A n \in Ords : tRes[n] # "none" => n < nextRow
  /\ \A n \in log : n < nextRow \/ n = pend.row

\* The producer cursor is dense: it has consumed exactly the tombstones written, so
\* a discarded reservation burns no position (REFERENCE §9.2 step 7).
RowsAreDense ==
  /\ \A n \in Ords : n < nextRow <=> tRes[n] # "none"
  /\ nextRow \in 1..(MaxOrds + 1)

\* The retirement effect: a retired subject has no live stream — every stream it
\* registered is retired or had already expired — and only a retirement retires one.
RetirementRetiresStreams ==
  \A s \in Subjects :
    /\ IsRetired(s) => streamSt[s] # "live"
    /\ streamSt[s] = "retired" => IsRetired(s)

\* --- action properties --------------------------------------------------------

\* The cursor changes in the steps that write a tombstone, and in no other: a
\* reservation forecasts a position, a discard consumes nothing.
CursorAdvancesWithTombstone ==
  [][nextRow' # nextRow
       <=> \E n \in Ords : tRes[n] = "none" /\ tRes'[n] # "none"]_vars

\* Epochs are dense: an accepted revision advances the pin by exactly one.
EpochStepsByOne ==
  [][\A s \in Subjects : pinEp'[s] # pinEp[s] => pinEp'[s] = pinEp[s] + 1]_vars

\* Retirement is absorbing: a retired pin never changes again.
RetiredIsAbsorbing ==
  [][\A s \in Subjects : pinSt[s] = "retired" =>
       pinSt'[s] = "retired" /\ pinEp'[s] = pinEp[s]
       /\ histKey'[s] = histKey[s]]_vars

\* A suspended subject returns to `pinned` only by a reservation on the
\* authority route.
SuspendedExitsAreAuthoritySigned ==
  [][\A s \in Subjects :
       pinSt[s] = "suspended" /\ pinSt'[s] = "pinned" =>
         pend.row # NoOrd /\ pend.subj = s /\ pend.route = "authority"]_vars

\* A pinned history row is never rewritten or deleted.
HistoryIsAppendOnly ==
  [][\A s \in Subjects, e \in Epochs :
       histKey[s][e] # NoKey => histKey'[s][e] = histKey[s][e]]_vars

\* The tombstone and the pin effect are one transaction: the pin changes in the
\* step that turns a reservation into a tombstone, and in no other.
PinEffectAtomicWithTombstone ==
  [][(\E s \in Subjects : pinEp'[s] # pinEp[s] \/ pinSt'[s] # pinSt[s])
       <=> (\E n \in Ords : tRes[n] = "none" /\ tRes'[n] \in {"gen", "rev"})]_vars

\* The finalization turns only a record that reached the log.
PinsComeFromLoggedRecords ==
  [][(\E n \in Ords : tRes[n] = "none" /\ tRes'[n] \in {"gen", "rev"})
       => pend.row \in log /\ tRes'[pend.row] \in {"gen", "rev"}]_vars

\* The entitlement is the one the reservation recorded, never re-resolved under
\* the membership at finalization.
EntitlementFromReservation ==
  [][(\E n \in Ords : tRes[n] = "none" /\ tRes'[n] \in {"gen", "rev"})
       => entOut' = pend.ent]_vars

\* A genesis is reserved only under an effective attestation.
GenesisRequiresEffectiveAttestation ==
  [][(pend.row = NoOrd /\ pend'.row # NoOrd /\ pend'.op = "genesis") => attOK]_vars

\* A reservation on the authority route, except a genesis, has an ordinary subject
\* and a publisher with authority over it.
ReserveUsesAuthority ==
  [][(pend.row = NoOrd /\ pend'.row # NoOrd /\ pend'.op # "genesis"
      /\ pend'.route = "authority")
       => pend'.subj \in Ordinary
          /\ (pend'.pub = Root \/ (pend'.pub = Broker /\ attOK))]_vars

\* A retirement is reserved only on the authority route.
RetireByAuthorityOnly ==
  [][(pend.row = NoOrd /\ pend'.row # NoOrd /\ pend'.op = "revoke" /\ pend'.retire)
       => pend'.route = "authority"]_vars

\* spec-internal: comments only; no action, invariant or bound changes.
=============================================================================

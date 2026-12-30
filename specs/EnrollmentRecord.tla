------------------------- MODULE EnrollmentRecord -----------------------------
(*
Trenza's ENROLLMENT CHANNEL: the closed enrollment record machine, the issued
nonce tables and their session binding, the token ledger, the key claim made at
the commit step, the credential ledger with host enrollment and atomic
re-issuance, the two-step status poll, and the local-first commit protocol that
hands the genesis `identity.revision` to admission.
(PROTOCOL.md §3.4, §17.2.1, §17.2.2; REFERENCE.md §9.2 "Enrollment binding",
§9.3, §17.7.)

THE CORE IS AN INTERFACE, NOT A SUBMODEL. The pin machine (dense epochs, the
predecessor-key rule, pin history, admission durability) belongs to the core
model. This module reads and writes the core's state ONLY
through the named interface below, and the core model is expected to satisfy
every clause (docs/models/enrollment-record.md, "The assumed core interface").
The five clauses are written next to the operators that realise them:

  I1  PIN STORE.      `pin[s]` in {none, pinned, suspended, retired}; `retired`
                      is absorbing; the channel writes it exactly once, none ->
                      pinned, in the local commit transaction; every other move
                      is a core admission (`CoreSuspend`, `CoreRetire`,
                      `CoreRestore`).
  I2  CREDENTIAL      A core admission that takes a subject out of `pinned`
      REVOCATION.     (suspend, retire) revokes EVERY credential of the subject
                      in the same transaction; a restore revokes nothing and
                      revives nothing.
  I3  KEY NAMESPACE.  One namespace of keys, `kown`: free, owned by a subject
                      for good, owned by a foreign path for good (a broker key,
                      the root, an applied remote copy), or reserved by a pending
                      rotation (transient). The channel inserts at the commit
                      step, only into a free key. A restore inserts the key it
                      rotates to.
  I4  ADMISSION.      Rows are dense in one order; a row's ordinal IS its
                      `event_id`; the acceptance index is the tombstone `tomb`,
                      which answers a re-submission of an `event_id` as an exact
                      replay and never admits it twice.
  I5  FENCE.          The subject's pin state is evaluated INSIDE the channel's
                      own commit step (REFERENCE §17.7), never as a
                      pre-check alone.

THE RECORD MACHINE IS CLOSED. `challenged -> proof_received -> committing ->
committed -> activated`, or `proof_received -> pending -> approved ->
committing`, or `rejected`; `expired` from the four states before the commit AND from
`committed` (the record deadline reached before the credential was first
used); `failed` from `proof_received`, `approved` and `committing`. Every
recorded failure reason has one terminal. `EnrollResult` reaches the client only at
`committed` (the status poll). `OnlyClosedMachineEdges` checks every step against the
allowed edge set `Edges`.

THE COMMIT PROTOCOL IS LOCAL-FIRST. ONE transaction (`EnrollCommit`) writes the
record at `committing`, charges the token, inserts the candidate key into the
namespace, writes the pin (NOT usable) and issues the credential (NOT
activatable). The genesis then goes through admission (`GenesisAdmitFresh`, or
`GenesisAdmitReplay` for a re-drive); `LocalFinalize` marks the record
`committed` and only then is the pin usable. A crash clears the in-memory driver;
after a restart `Redrive` starts the driver of a `committing` record again. The record
of a subject retired meanwhile fails instead of finalizing.

THE RECORD DEADLINE ENDS THE EXCHANGE, NOT THE IDENTITY. At the
record deadline (`enrollment_expiry`, a clock of its own, separate from the
nonce window) a `committed`, never-activated record becomes `expired`
(`ExpireCommittedAt`): the stored result is no longer deliverable and the
record's own credential, if it was never activated, is revoked. The pin, the
key claim and the token use are untouched (the key namespace is permanent), and
no other credential of the subject changes. An unactivated ADDITIONAL-HOST
credential expires on its own (`ExpireHostCred`): that one credential is
revoked and nothing identity-wide happens. The activation-versus-expiry race is
the interleaving of `ActivateCred` and the two expiry actions in the one
serialized transaction; the instant comparison (`t < deadline` live, `t >=
deadline` expired) is a clock, abstracted here and covered by the fixtures.

A REFUSAL THAT WRITES NOTHING IS A STUTTER. `session_mismatch`, `proof_replayed`,
`status_replayed`, `actor_retired`, `principal_suspended` and `authority_invalid`
change no durable state (the unconsumed nonce stays unconsumed, a spent nonce
stays spent), so each is an action whose effect is `UNCHANGED vars`.
`authority_invalid` is checked before the proof signature and before every write: a message that reaches a broker with no effective
attestation at that instant consumes no nonce, moves no record and accounts no
token, whatever else is wrong with it (`AuthorityInvalid`).

REFERENCES:
  - docs/models/enrollment-record.md
*)
EXTENDS Naturals, FiniteSets, TLC

CONSTANTS
  Recs,        \* enrollment records; record e enrolls subject e
  Hosts,       \* the host space
  Keys,        \* the key namespace
  Conns,       \* the connections a nonce_b can be issued on
  MaxUses,     \* the single enrollment token's max_uses
  MaxCred,     \* bound on credential ids ever issued
  MaxOrds,     \* the admission order: genesis rows plus the other rows
  MaxOther,    \* other admitted rows interleaved with the genesis rows
  MaxCrash     \* bound on broker crashes

\* (`TLC` supplies `Permutations`.) The symmetry of the model values: records, hosts, keys and connections are
\* interchangeable. Used by the safety pass only; TLC does not support symmetry
\* with liveness properties, so the liveness pass runs without it.
Sym == Permutations(Recs) \cup Permutations(Hosts) \cup Permutations(Keys)
         \cup Permutations(Conns)

\* --- vocabulary -------------------------------------------------------------

None == "none"

RecStates ==
  {"idle", "challenged", "proof_received", "pending", "approved", "rejected",
   "committing", "committed", "activated", "expired", "failed"}

PinStates  == {"none", "pinned", "suspended", "retired"}
CredStates == {"none", "issued", "active", "revoked"}
CredKinds  == {"commit", "host", "reissue"}
Vias       == {"token", "approval", "open"}
Reasons    == {"none", "token_consumed", "key_already_enrolled",
               "approval_rejected", "challenge_expired", "actor_retired",
               "enrollment_expired"}
DrvStates  == {"none", "active", "admitted"}
Foreign    == "foreign"
Reserved   == "reserved"
Free       == "free"

Ords  == 1..MaxOrds
Creds == 1..MaxCred

\* The closed machine's edges (PROTOCOL §17.2.1 state diagram), plus the
\* request that opens a record.
Edges ==
  {<<"idle", "challenged">>,
   <<"challenged", "proof_received">>, <<"challenged", "expired">>,
   <<"proof_received", "committing">>, <<"proof_received", "pending">>,
   <<"proof_received", "expired">>, <<"proof_received", "failed">>,
   <<"pending", "approved">>, <<"pending", "rejected">>,
   <<"pending", "expired">>, <<"pending", "failed">>,
   <<"approved", "committing">>, <<"approved", "expired">>,
   <<"approved", "failed">>,
   <<"committing", "committed">>, <<"committing", "failed">>,
   <<"committed", "activated">>, <<"committed", "expired">>}

\* --- variables --------------------------------------------------------------

VARIABLES
  \* the record machine (one record per subject)
  recSt, recKey, recHost, recVia, recEid, recWhy, recCred,
  \* the issued-nonce tables and the status poll's observable effect
  enC,         \* connection the record's enroll nonce_b was issued on
  enSpent,     \* the record's enroll nonce_b was consumed
  stC,         \* connection of the record's outstanding status nonce_b
  stAns,       \* times the CURRENT status nonce_b was answered (0 on issue)
  stEver,      \* some status nonce_b of the record was consumed
  delSt,       \* the record state a result was last delivered in (ghost)
  cnOut,       \* outstanding credential nonce_b: {<<subject, host, conn>>}
  cnN,         \* credential nonce_b issued (count)
  retPin,      \* ghost: pin state of the subject at the last stored-result retry
  ans,         \* ghost: <<connection the last answered nonce_b was issued on,
               \*         connection it was answered on>>
  \* the pin store (I1) and the token ledger
  pin, usable, uses,
  \* the credential ledger
  credSt, credSubj, credHost, credKind, nextCred,
  \* the key namespace (I3)
  kown,
  \* admission (I4) and the commit driver
  tomb, nextOrd, otherRows, drv,
  \* the broker process
  up, crashes

recVars  == <<recSt, recKey, recHost, recVia, recEid, recWhy, recCred>>
nonVars  == <<enC, enSpent, stC, stAns, stEver, delSt, cnOut, cnN, retPin, ans>>
pinVars  == <<pin, usable, uses>>
credVars == <<credSt, credSubj, credHost, credKind, nextCred>>
admVars  == <<tomb, nextOrd, otherRows, drv>>
procVars == <<up, crashes>>

vars == <<recVars, nonVars, pinVars, credVars, kown, admVars, procVars>>

\* --- derived predicates -----------------------------------------------------

IsPinned(s)    == pin[s] = "pinned" /\ usable[s]
Bound(s, h)    == \E c \in Creds : c < nextCred /\ credSubj[c] = s /\ credHost[c] = h
LiveCred(c)    == credSt[c] \in {"issued", "active"}

\* The record committed at some point: it is `committed`, `activated`, or it
\* expired AFTER its commit (a record that expires before the commit holds no
\* credential, so `recCred` tells the two expiries apart).
EverCommitted(e) ==
  recSt[e] \in {"committed", "activated"} \/ (recSt[e] = "expired" /\ recCred[e] # 0)

\* Revoke every live credential of subject `s` (I2).
RevokeSubject(s) ==
  [c \in Creds |-> IF LiveCred(c) /\ credSubj[c] = s THEN "revoked" ELSE credSt[c]]

\* --- the record machine -----------------------------------------------------

\* A request opens a record: it names the candidate key, the proposed host and the
\* way the identity is authorised (a token, an approval, or no approval needed).
\* The broker issues the record's `nonce_b` on connection `c`.
Challenge ==
  \E e \in Recs, c \in Conns, k \in Keys, h \in Hosts, v \in Vias :
    /\ up
    /\ recSt[e] = "idle"
    /\ recSt' = [recSt EXCEPT ![e] = "challenged"]
    /\ recKey' = [recKey EXCEPT ![e] = k]
    /\ recHost' = [recHost EXCEPT ![e] = h]
    /\ recVia' = [recVia EXCEPT ![e] = v]
    /\ enC' = [enC EXCEPT ![e] = c]
    /\ UNCHANGED <<retPin, recEid, recWhy, recCred, enSpent, stC, stAns, stEver, delSt, cnOut,
                   cnN, ans, pinVars, credVars, kown, admVars, procVars>>

\* EnrollProof presented on connection `p`: accepted only on the connection its
\* nonce_b was issued on, and consumed exactly once.
Proof ==
  \E e \in Recs, p \in Conns :
    /\ up
    /\ recSt[e] = "challenged"
    /\ ~enSpent[e]
    /\ enC[e] = p
    /\ recSt' = [recSt EXCEPT ![e] = "proof_received"]
    /\ enSpent' = [enSpent EXCEPT ![e] = TRUE]
    /\ ans' = <<enC[e], p>>
    /\ UNCHANGED <<recKey, recHost, recVia, recEid, recWhy, recCred, enC, retPin, stC,
                   stAns, stEver, delSt, cnOut, cnN, pinVars, credVars, kown, admVars,
                   procVars>>

\* session_mismatch: a proof presented on a connection other than the one its
\* nonce_b was issued on. Nothing is written; the nonce stays unconsumed.
ProofSessionMismatch ==
  \E e \in Recs, p \in Conns :
    /\ up
    /\ recSt[e] = "challenged"
    /\ ~enSpent[e]
    /\ enC[e] # p
    /\ UNCHANGED vars

\* proof_replayed: a spent nonce under any message. Nothing is written.
ProofReplayed ==
  \E e \in Recs :
    /\ up
    /\ enSpent[e]
    /\ UNCHANGED vars

\* authority_invalid: the broker's own attestation is not effective at the instant
\* of the action (PROTOCOL.md §17.2.1, check order). It is checked before
\* the proof signature and before every write, so whatever else is
\* wrong with the message, the refusal consumes no nonce, moves no record and
\* accounts no token: it is enabled for any message about an existing record
\* (a proof, a retained proof's decision, a poll) and writes nothing.
AuthorityInvalid ==
  \E e \in Recs :
    /\ up
    /\ recSt[e] # "idle"
    /\ UNCHANGED vars

\* approval required and no token: the proof is retained pending.
PendAt(e) ==
    /\ up
    /\ recSt[e] = "proof_received"
    /\ recVia[e] = "approval"
    /\ recSt' = [recSt EXCEPT ![e] = "pending"]
    /\ UNCHANGED <<recKey, recHost, recVia, recEid, recWhy, recCred, nonVars,
                   pinVars, credVars, kown, admVars, procVars>>

Pend == \E e \in Recs : PendAt(e)

\* The authority's `enrollment.decision`.
DecideAt(e) ==
  \E d \in {"approve", "reject"} :
    /\ up
    /\ recSt[e] = "pending"
    /\ recSt' = [recSt EXCEPT ![e] = IF d = "approve" THEN "approved" ELSE "rejected"]
    /\ recWhy' = [recWhy EXCEPT ![e] = IF d = "approve" THEN "none" ELSE "approval_rejected"]
    /\ UNCHANGED <<recKey, recHost, recVia, recEid, recCred, nonVars, pinVars,
                   credVars, kown, admVars, procVars>>

Decide == \E e \in Recs : DecideAt(e)

\* The expiry sweep. A sweep is not a request: it carries no fence.
Sweep ==
  \E e \in Recs :
    /\ recSt[e] \in {"challenged", "proof_received", "pending", "approved"}
    /\ recSt' = [recSt EXCEPT ![e] = "expired"]
    /\ recWhy' = [recWhy EXCEPT ![e] = "challenge_expired"]
    /\ UNCHANGED <<recKey, recHost, recVia, recEid, recCred, nonVars, pinVars,
                   credVars, kown, admVars, procVars>>

\* The record deadline reached by a `committed`, never-activated record
\* (`enrollment_expiry`, PROTOCOL.md §17.2.1): ONE local transaction
\* ends the EXCHANGE and nothing else. The record becomes `expired`, so its
\* stored result is no longer deliverable, and the record's own credential --
\* if it was never activated -- is revoked. The pin, the key claim, the token
\* use and every other credential of the subject are untouched: the key
\* namespace is permanent and an expired enrollment does not retire, suspend or
\* free anyone. A sweep is not a request, so it carries no pin fence; a
\* `committing` record is not swept, and an `activated`
\* record never expires. The instant comparison (`t < deadline` live,
\* `t >= deadline` expired) is a clock, abstracted here.
ExpireCommittedAt(e) ==
    /\ up
    /\ recSt[e] = "committed"
    /\ recSt' = [recSt EXCEPT ![e] = "expired"]
    /\ recWhy' = [recWhy EXCEPT ![e] = "enrollment_expired"]
    /\ credSt' = [credSt EXCEPT ![recCred[e]] =
                     IF credSt[recCred[e]] = "issued" THEN "revoked" ELSE credSt[recCred[e]]]
    /\ UNCHANGED <<recKey, recHost, recVia, recEid, recCred, nonVars, pinVars,
                   credSubj, credHost, credKind, nextCred, kown, admVars, procVars>>

ExpireCommitted == \E e \in Recs : ExpireCommittedAt(e)

\* --- the local commit (§17.2.1 step 1) ---------------------------------------

Ready(e) == (recSt[e] = "proof_received" /\ recVia[e] # "approval")
              \/ recSt[e] = "approved"

\* ONE serialized transaction: the record at `committing`, the token charged, the
\* candidate key inserted into the namespace (I3), the pin written but NOT usable
\* (I1), the host binding and a credential issued but NOT activatable.
EnrollCommitAt(e) ==
    /\ up
    /\ Ready(e)
    /\ (recVia[e] = "token" => uses < MaxUses)
    /\ kown[recKey[e]] = Free
    /\ nextCred <= MaxCred
    /\ recSt' = [recSt EXCEPT ![e] = "committing"]
    /\ recCred' = [recCred EXCEPT ![e] = nextCred]
    /\ uses' = IF recVia[e] = "token" THEN uses + 1 ELSE uses
    /\ kown' = [kown EXCEPT ![recKey[e]] = e]
    /\ pin' = [pin EXCEPT ![e] = "pinned"]
    /\ credSt' = [credSt EXCEPT ![nextCred] = "issued"]
    /\ credSubj' = [credSubj EXCEPT ![nextCred] = e]
    /\ credHost' = [credHost EXCEPT ![nextCred] = recHost[e]]
    /\ credKind' = [credKind EXCEPT ![nextCred] = "commit"]
    /\ nextCred' = nextCred + 1
    /\ drv' = [drv EXCEPT ![e] = "active"]
    /\ UNCHANGED <<recKey, recHost, recVia, recEid, recWhy, nonVars, usable,
                   tomb, nextOrd, otherRows, procVars>>

EnrollCommit == \E e \in Recs : EnrollCommitAt(e)

\* A loser re-runs its checks in the same transaction and fails
\* deterministically. The record is the only thing that changes.
FailTokenAt(e) ==
    /\ up
    /\ recSt[e] = "proof_received"
    /\ recVia[e] = "token"
    /\ uses >= MaxUses
    /\ recSt' = [recSt EXCEPT ![e] = "failed"]
    /\ recWhy' = [recWhy EXCEPT ![e] = "token_consumed"]
    /\ UNCHANGED <<recKey, recHost, recVia, recEid, recCred, nonVars, pinVars,
                   credVars, kown, admVars, procVars>>

FailToken == \E e \in Recs : FailTokenAt(e)

FailKeyAt(e) ==
    /\ up
    /\ Ready(e)
    /\ (recVia[e] = "token" => uses < MaxUses)
    /\ kown[recKey[e]] # Free
    /\ recSt' = [recSt EXCEPT ![e] = "failed"]
    /\ recWhy' = [recWhy EXCEPT ![e] = "key_already_enrolled"]
    /\ UNCHANGED <<recKey, recHost, recVia, recEid, recCred, nonVars, pinVars,
                   credVars, kown, admVars, procVars>>

FailKey == \E e \in Recs : FailKeyAt(e)

\* --- the genesis through admission (I4), local finalization -----------------

\* Step 2, first time: the broker allocates the next row, stores the `event_id`
\* in the record and the tombstone is written with the acceptance.
GenesisAdmitFreshAt(e) ==
    /\ up
    /\ recSt[e] = "committing"
    /\ drv[e] = "active"
    /\ recEid[e] = 0
    /\ nextOrd <= MaxOrds
    /\ recEid' = [recEid EXCEPT ![e] = nextOrd]
    /\ tomb' = [tomb EXCEPT ![nextOrd] = e]
    /\ nextOrd' = nextOrd + 1
    /\ drv' = [drv EXCEPT ![e] = "admitted"]
    /\ UNCHANGED <<recSt, recKey, recHost, recVia, recWhy, recCred, nonVars,
                   pinVars, credVars, kown, otherRows, procVars>>

GenesisAdmitFresh == \E e \in Recs : GenesisAdmitFreshAt(e)

\* A re-drive of a genesis whose `event_id` the record already holds: admission
\* answers it from the tombstone as an exact replay.
GenesisAdmitReplayAt(e) ==
    /\ up
    /\ recSt[e] = "committing"
    /\ drv[e] = "active"
    /\ recEid[e] # 0
    /\ tomb[recEid[e]] = e
    /\ drv' = [drv EXCEPT ![e] = "admitted"]
    /\ UNCHANGED <<recVars, nonVars, pinVars, credVars, kown, tomb, nextOrd,
                   otherRows, procVars>>

GenesisAdmitReplay == \E e \in Recs : GenesisAdmitReplayAt(e)

\* The other rows of the one admission order (acks, the broker's own events).
OtherRow ==
  /\ up
  /\ nextOrd <= MaxOrds
  /\ otherRows < MaxOther
  /\ tomb' = [tomb EXCEPT ![nextOrd] = "other"]
  /\ nextOrd' = nextOrd + 1
  /\ otherRows' = otherRows + 1
  /\ UNCHANGED <<recVars, nonVars, pinVars, credVars, kown, drv, procVars>>

\* Step 3: the record becomes `committed` and ONLY NOW is the pin usable. The
\* commit step re-reads the pin state (I5): a retirement that committed first
\* fails the record instead (`RetiredFail`).
LocalFinalizeAt(e) ==
    /\ up
    /\ recSt[e] = "committing"
    /\ drv[e] = "admitted"
    /\ tomb[recEid[e]] = e
    /\ pin[e] # "retired"
    /\ recSt' = [recSt EXCEPT ![e] = "committed"]
    /\ usable' = [usable EXCEPT ![e] = TRUE]
    /\ drv' = [drv EXCEPT ![e] = "none"]
    /\ UNCHANGED <<recKey, recHost, recVia, recEid, recWhy, recCred, nonVars, pin,
                   uses, credVars, kown, tomb, nextOrd, otherRows, procVars>>

LocalFinalize == \E e \in Recs : LocalFinalizeAt(e)

\* The refused finalization: the record of a retired subject fails.
RetiredFailAt(e) ==
    /\ up
    /\ recSt[e] = "committing"
    /\ pin[e] = "retired"
    /\ recSt' = [recSt EXCEPT ![e] = "failed"]
    /\ recWhy' = [recWhy EXCEPT ![e] = "actor_retired"]
    /\ drv' = [drv EXCEPT ![e] = "none"]
    /\ UNCHANGED <<recKey, recHost, recVia, recEid, recCred, nonVars, pinVars,
                   credVars, kown, tomb, nextOrd, otherRows, procVars>>

RetiredFail == \E e \in Recs : RetiredFailAt(e)

\* The first authenticated use of a credential. The record's own credential
\* activates the record; a host or re-issued credential activates alone.
ActivateCred ==
  \E c \in Creds :
    /\ up
    /\ c < nextCred
    /\ credSt[c] = "issued"
    /\ IsPinned(credSubj[c])
    /\ credSt' = [credSt EXCEPT ![c] = "active"]
    /\ recSt' = IF recCred[credSubj[c]] = c
                  THEN [recSt EXCEPT ![credSubj[c]] = "activated"] ELSE recSt
    /\ UNCHANGED <<recKey, recHost, recVia, recEid, recWhy, recCred, nonVars,
                   pinVars, credSubj, credHost, credKind, nextCred, kown, admVars,
                   procVars>>

\* --- crash, restart, re-drive -------------------------------------------------

\* A crash clears the in-memory driver of every record; durable state is intact.
Crash ==
  /\ up
  /\ crashes < MaxCrash
  /\ up' = FALSE
  /\ crashes' = crashes + 1
  /\ drv' = [e \in Recs |-> "none"]
  /\ UNCHANGED <<recVars, nonVars, pinVars, credVars, kown, tomb, nextOrd,
                 otherRows>>

Restart ==
  /\ ~up
  /\ up' = TRUE
  /\ UNCHANGED <<recVars, nonVars, pinVars, credVars, kown, admVars, crashes>>

\* The restart reconciliation: a `committing` record without a driver is re-driven.
RedriveAt(e) ==
    /\ up
    /\ recSt[e] = "committing"
    /\ drv[e] = "none"
    /\ drv' = [drv EXCEPT ![e] = "active"]
    /\ UNCHANGED <<recVars, nonVars, pinVars, credVars, kown, tomb, nextOrd,
                   otherRows, procVars>>

Redrive == \E e \in Recs : RedriveAt(e)

\* --- the status poll: two steps, session-bound ---------------------------------

StatusChallengeAt(e) ==
  \E c \in Conns :
    /\ up
    /\ recSt[e] # "idle"
    /\ stC[e] = None
    /\ (recSt[e] = "committed" => IsPinned(e))
    /\ stC' = [stC EXCEPT ![e] = c]
    /\ stAns' = [stAns EXCEPT ![e] = 0]
    /\ UNCHANGED <<recVars, enC, retPin, enSpent, stEver, delSt, cnOut, cnN, ans, pinVars,
                   credVars, kown, admVars, procVars>>

StatusChallenge == \E e \in Recs : StatusChallengeAt(e)

\* A `status_request` that would deliver a result, about a subject that is no
\* longer pinned: refused at the request boundary, no challenge issued, nothing
\* written (REFERENCE §17.7).
StatusChallengeFenced ==
  \E e \in Recs :
    /\ up
    /\ recSt[e] = "committed"
    /\ stC[e] = None
    /\ pin[e] \in {"suspended", "retired"}
    /\ UNCHANGED vars

\* A poll that DELIVERS the stored result: only at `committed`, only on the
\* connection the nonce_b was issued on, only under the current pin (I5), and it
\* issues nothing. The nonce is consumed with the answer.
StatusDeliverAt(e) ==
  \E p \in Conns :
    /\ up
    /\ stC[e] = p
    /\ recSt[e] = "committed"
    /\ IsPinned(e)
    /\ stC' = [stC EXCEPT ![e] = None]
    /\ stAns' = [stAns EXCEPT ![e] = stAns[e] + 1]
    /\ stEver' = [stEver EXCEPT ![e] = TRUE]
    /\ delSt' = [delSt EXCEPT ![e] = recSt[e]]
    /\ ans' = <<stC[e], p>>
    /\ UNCHANGED <<recVars, enC, retPin, enSpent, cnOut, cnN, pinVars, credVars, kown,
                   admVars, procVars>>

StatusDeliver == \E e \in Recs : StatusDeliverAt(e)

\* A poll in any other state answers the state, without a result. The nonce is
\* consumed with the answer.
StatusAnswer ==
  \E e \in Recs, p \in Conns :
    /\ up
    /\ stC[e] = p
    /\ recSt[e] # "committed"
    /\ stC' = [stC EXCEPT ![e] = None]
    /\ stAns' = [stAns EXCEPT ![e] = stAns[e] + 1]
    /\ stEver' = [stEver EXCEPT ![e] = TRUE]
    /\ ans' = <<stC[e], p>>
    /\ UNCHANGED <<recVars, enC, retPin, enSpent, delSt, cnOut, cnN, pinVars, credVars,
                   kown, admVars, procVars>>

\* A poll that would deliver a result, about a subject that is no longer pinned:
\* `principal_suspended` / `actor_retired`, refused at the commit step. Nothing is
\* written and the nonce stays unconsumed.
StatusFenced ==
  \E e \in Recs :
    /\ up
    /\ stC[e] # None
    /\ recSt[e] = "committed"
    /\ pin[e] \in {"suspended", "retired"}
    /\ UNCHANGED vars

\* A status message presented on a connection other than the one that asked.
StatusSessionMismatch ==
  \E e \in Recs, p \in Conns :
    /\ up
    /\ stC[e] # None
    /\ stC[e] # p
    /\ UNCHANGED vars

\* A consumed status nonce presented again.
StatusReplayed ==
  \E e \in Recs :
    /\ up
    /\ stEver[e]
    /\ UNCHANGED vars

\* --- host enrollment and credential re-issuance (§17.2.2) --------------------

\* An ADDITIONAL host under the current pin: a credential operation, not a new
\* identity.
HostEnroll ==
  \E s \in Recs, h \in Hosts :
    /\ up
    /\ IsPinned(s)
    /\ ~Bound(s, h)
    /\ nextCred <= MaxCred
    /\ credSt' = [credSt EXCEPT ![nextCred] = "issued"]
    /\ credSubj' = [credSubj EXCEPT ![nextCred] = s]
    /\ credHost' = [credHost EXCEPT ![nextCred] = h]
    /\ credKind' = [credKind EXCEPT ![nextCred] = "host"]
    /\ nextCred' = nextCred + 1
    /\ UNCHANGED <<recVars, nonVars, pinVars, kown, admVars, procVars>>

\* The record deadline reached by an unactivated ADDITIONAL-HOST credential
\* (PROTOCOL.md §17.2.2): only that host's credential expires -- it is
\* revoked, its (actor_id, host_id) binding stays, and the principal, its pin,
\* its key history and every other host's credential are untouched. Recovery is
\* the re-issuance of §17.2.2 (`CredChallenge`, `CredReissue`).
ExpireHostCred ==
  \E c \in Creds :
    /\ up
    /\ c < nextCred
    /\ credKind[c] = "host"
    /\ credSt[c] = "issued"
    /\ credSt' = [credSt EXCEPT ![c] = "revoked"]
    /\ UNCHANGED <<recVars, nonVars, pinVars, credSubj, credHost, credKind, nextCred,
                   kown, admVars, procVars>>

\* A host proposal about a subject that is no longer pinned: refused at the
\* commit step, nothing written.
HostFenced ==
  \E s \in Recs, h \in Hosts :
    /\ up
    /\ pin[s] \in {"suspended", "retired"}
    /\ ~Bound(s, h)
    /\ UNCHANGED vars

\* A `credential_request` for a subject that is no longer pinned: refused at the
\* request boundary, no challenge issued, nothing written (REFERENCE §17.7).
CredChallengeFenced ==
  \E s \in Recs, h \in Hosts :
    /\ up
    /\ Bound(s, h)
    /\ pin[s] \in {"suspended", "retired"}
    /\ UNCHANGED vars

CredChallenge ==
  \E s \in Recs, h \in Hosts, c \in Conns :
    /\ up
    /\ Bound(s, h)
    /\ IsPinned(s)
    /\ Cardinality(cnOut) < 2
    /\ cnN < MaxCred + 2
    /\ <<s, h, c>> \notin cnOut
    /\ cnOut' = cnOut \cup {<<s, h, c>>}
    /\ cnN' = cnN + 1
    /\ UNCHANGED <<recVars, enC, retPin, enSpent, stC, stAns, stEver, delSt, ans, pinVars,
                   credVars, kown, admVars, procVars>>

\* RE-ISSUANCE: revoke the previous credential of the pair and issue the new one
\* in ONE transaction, under the current pin (I5); credentials of other pairs are
\* untouched. A later proof supersedes an earlier one.
CredReissue ==
  \E s \in Recs, h \in Hosts, c \in Conns, p \in Conns :
    /\ up
    /\ <<s, h, c>> \in cnOut
    /\ c = p
    /\ IsPinned(s)
    /\ nextCred <= MaxCred
    /\ cnOut' = cnOut \ {<<s, h, c>>}
    /\ ans' = <<c, p>>
    /\ credSt' = [d \in Creds |->
         IF d = nextCred THEN "issued"
         ELSE IF LiveCred(d) /\ credSubj[d] = s /\ credHost[d] = h THEN "revoked"
         ELSE credSt[d]]
    /\ credSubj' = [credSubj EXCEPT ![nextCred] = s]
    /\ credHost' = [credHost EXCEPT ![nextCred] = h]
    /\ credKind' = [credKind EXCEPT ![nextCred] = "reissue"]
    /\ nextCred' = nextCred + 1
    /\ UNCHANGED <<recVars, enC, retPin, enSpent, stC, stAns, stEver, delSt, cnN, pinVars,
                   kown, admVars, procVars>>

\* A proof for a subject that is no longer pinned: `principal_suspended` /
\* `actor_retired`, refused at the commit step. The nonce stays unconsumed.
CredFenced ==
  \E s \in Recs, h \in Hosts, c \in Conns :
    /\ up
    /\ <<s, h, c>> \in cnOut
    /\ pin[s] \in {"suspended", "retired"}
    /\ UNCHANGED vars

CredSessionMismatch ==
  \E s \in Recs, h \in Hosts, c \in Conns :
    /\ up
    /\ \E c0 \in Conns : c0 # c /\ <<s, h, c0>> \in cnOut
    /\ UNCHANGED vars

\* A byte-identical retry of an answered proof mints nothing. Only the pin state is
\* recorded (`retPin`); the stored result is not modelled. The model has no nonce
\* identity: `CredRetry` and `CredReplayed` need only an earlier re-issuance.
CredRetry ==
  /\ up
  /\ \E d \in Creds :
       /\ d < nextCred /\ credKind[d] = "reissue"
       /\ IsPinned(credSubj[d])
       /\ retPin' = pin[credSubj[d]]
  /\ UNCHANGED <<recVars, enC, enSpent, stC, stAns, stEver, delSt, cnOut, cnN, ans,
                 pinVars, credVars, kown, admVars, procVars>>

\* The same retry about a subject that is no longer pinned: `principal_suspended` /
\* `actor_retired`, refused at the commit step like every `credential_proof`
\* (REFERENCE §17.7). Nothing is written.
CredRetryFenced ==
  /\ up
  /\ \E d \in Creds :
       d < nextCred /\ credKind[d] = "reissue" /\ pin[credSubj[d]] \in {"suspended", "retired"}
  /\ UNCHANGED vars

CredReplayed ==
  /\ up
  /\ \E d \in Creds : d < nextCred /\ credKind[d] = "reissue"
  /\ UNCHANGED vars

\* --- the core, as the channel sees it (I1, I2, I3) -----------------------------

\* An authority revocation with `retire: false`: suspends and revokes every
\* credential of the subject in the same transaction.
CoreSuspend ==
  \E s \in Recs :
    /\ up
    /\ pin[s] = "pinned"
    /\ pin' = [pin EXCEPT ![s] = "suspended"]
    /\ credSt' = RevokeSubject(s)
    /\ UNCHANGED <<recVars, nonVars, usable, uses, credSubj, credHost, credKind,
                   nextCred, kown, admVars, procVars>>

\* `retire: true`: absorbing, revokes every credential.
CoreRetire ==
  \E s \in Recs :
    /\ up
    /\ pin[s] \in {"pinned", "suspended"}
    /\ pin' = [pin EXCEPT ![s] = "retired"]
    /\ credSt' = RevokeSubject(s)
    /\ UNCHANGED <<recVars, nonVars, usable, uses, credSubj, credHost, credKind,
                   nextCred, kown, admVars, procVars>>

\* An authority rotation of a suspended subject: the RESTORE. The pin returns on a
\* key the rotation inserts into the namespace; every earlier credential stays
\* revoked.
CoreRestore ==
  \E s \in Recs, k \in Keys :
    /\ up
    /\ pin[s] = "suspended"
    /\ kown[k] = Free
    /\ pin' = [pin EXCEPT ![s] = "pinned"]
    /\ kown' = [kown EXCEPT ![k] = s]
    /\ UNCHANGED <<recVars, nonVars, usable, uses, credVars, admVars, procVars>>

\* Other paths into the one namespace: a durable foreign owner, a transient claim
\* of a pending rotation, and its discard.
ForeignClaim ==
  \E k \in Keys :
    /\ up
    /\ kown[k] = Free
    /\ kown' = [kown EXCEPT ![k] = Foreign]
    /\ UNCHANGED <<recVars, nonVars, pinVars, credVars, admVars, procVars>>

ForeignReserve ==
  \E k \in Keys :
    /\ up
    /\ kown[k] = Free
    /\ kown' = [kown EXCEPT ![k] = Reserved]
    /\ UNCHANGED <<recVars, nonVars, pinVars, credVars, admVars, procVars>>

ForeignRelease ==
  \E k \in Keys :
    /\ up
    /\ kown[k] = Reserved
    /\ kown' = [kown EXCEPT ![k] = Free]
    /\ UNCHANGED <<recVars, nonVars, pinVars, credVars, admVars, procVars>>

\* --- Init, Next ---------------------------------------------------------------

Init ==
  /\ recSt = [e \in Recs |-> "idle"]
  /\ recKey = [e \in Recs |-> None]
  /\ recHost = [e \in Recs |-> None]
  /\ recVia = [e \in Recs |-> None]
  /\ recEid = [e \in Recs |-> 0]
  /\ recWhy = [e \in Recs |-> "none"]
  /\ recCred = [e \in Recs |-> 0]
  /\ enC = [e \in Recs |-> None]
  /\ enSpent = [e \in Recs |-> FALSE]
  /\ stC = [e \in Recs |-> None]
  /\ stAns = [e \in Recs |-> 0]
  /\ stEver = [e \in Recs |-> FALSE]
  /\ delSt = [e \in Recs |-> "none"]
  /\ cnOut = {}
  /\ cnN = 0
  /\ retPin = "none"
  /\ ans = <<None, None>>
  /\ pin = [e \in Recs |-> "none"]
  /\ usable = [e \in Recs |-> FALSE]
  /\ uses = 0
  /\ credSt = [c \in Creds |-> "none"]
  /\ credSubj = [c \in Creds |-> None]
  /\ credHost = [c \in Creds |-> None]
  /\ credKind = [c \in Creds |-> None]
  /\ nextCred = 1
  /\ kown = [k \in Keys |-> Free]
  /\ tomb = [o \in Ords |-> "none"]
  /\ nextOrd = 1
  /\ otherRows = 0
  /\ drv = [e \in Recs |-> "none"]
  /\ up = TRUE
  /\ crashes = 0

\* --- the action groups and the specifications built from them ------------------

\* The record machine and the commit protocol, with the crash windows.
RecordActs ==
  \/ Challenge \/ Proof \/ ProofSessionMismatch \/ ProofReplayed \/ AuthorityInvalid
  \/ Pend \/ Decide \/ Sweep
  \/ EnrollCommit \/ FailToken \/ FailKey
  \/ GenesisAdmitFresh \/ GenesisAdmitReplay \/ OtherRow
  \/ LocalFinalize \/ RetiredFail \/ ActivateCred
  \/ ExpireCommitted
  \/ Crash \/ Restart \/ Redrive

\* The core, as the channel sees it (I1, I2) and the other paths into the key
\* namespace (I3).
CoreActs == CoreSuspend \/ CoreRetire \/ CoreRestore
EnvActs  == ForeignClaim \/ ForeignReserve \/ ForeignRelease

\* The two-step status poll.
PollActs ==
  \/ StatusChallenge \/ StatusChallengeFenced \/ StatusDeliver \/ StatusAnswer \/ StatusFenced
  \/ StatusSessionMismatch \/ StatusReplayed

\* Host enrollment and credential re-issuance.
CredActs ==
  \/ HostEnroll \/ HostFenced \/ ExpireHostCred
  \/ CredChallenge \/ CredChallengeFenced \/ CredReissue \/ CredFenced \/ CredSessionMismatch
  \/ CredRetry \/ CredRetryFenced \/ CredReplayed

\* THE FULL COMPOSITION: every mechanism over the same state. It is DEFINED so the
\* composition is explicit, but it is not a checked configuration
\* (docs/models/enrollment-record.md, "Why the checked configurations split"). The
\* checked configurations each take the groups their claims need.
Next == RecordActs \/ CoreActs \/ EnvActs \/ PollActs \/ CredActs
Spec == Init /\ [][Next]_vars

\* Configuration 1 (`EnrollmentRecord.deep.cfg`): two records contending for one token
\* and one key namespace, every crash window, the pin fences on a `committing`
\* record. No poll and no credential operation beyond the commit's own credential.
NextRecord == RecordActs \/ CoreActs \/ EnvActs
SpecRecord == Init /\ [][NextRecord]_vars

\* Configuration 2 (`EnrollmentRecordChannel.deep.cfg`): one subject through the status
\* poll, host enrollment and re-issuance, across suspension, restore and
\* retirement. The crash windows and the foreign claims are not in this
\* configuration.
ChannelRecordActs ==
  \/ Challenge \/ Proof \/ ProofSessionMismatch \/ ProofReplayed \/ AuthorityInvalid
  \/ Pend \/ Decide \/ Sweep
  \/ EnrollCommit \/ FailToken \/ FailKey
  \/ GenesisAdmitFresh \/ GenesisAdmitReplay
  \/ LocalFinalize \/ RetiredFail \/ ActivateCred \/ ExpireCommitted \/ Redrive
NextChannel == ChannelRecordActs \/ CoreActs \/ PollActs \/ CredActs
SpecChannel == Init /\ [][NextChannel]_vars

\* Weak fairness PER RECORD (an existential fairness would be satisfied by serving
\* one record for ever) of the actions below, and of `Restart`. The other actions
\* have none, the pre-commit `Sweep` and `StatusAnswer` included.
Fairness ==
  /\ \A e \in Recs :
       /\ WF_vars(EnrollCommitAt(e))
       /\ WF_vars(FailTokenAt(e))
       /\ WF_vars(FailKeyAt(e))
       /\ WF_vars(GenesisAdmitFreshAt(e))
       /\ WF_vars(GenesisAdmitReplayAt(e))
       /\ WF_vars(LocalFinalizeAt(e))
       /\ WF_vars(RetiredFailAt(e))
       /\ WF_vars(RedriveAt(e))
       /\ WF_vars(ExpireCommittedAt(e))
       /\ WF_vars(PendAt(e))
       /\ WF_vars(DecideAt(e))
       /\ WF_vars(StatusChallengeAt(e))
       /\ WF_vars(StatusDeliverAt(e))
  /\ WF_vars(Restart)

\* Configuration 3 (`EnrollmentRecordLiveness.cfg`): the record machine with a
\* crash, the core and the poll, under `Fairness`.
NextLive == RecordActs \/ CoreActs \/ PollActs
FairSpec == Init /\ [][NextLive]_vars /\ Fairness

\* --- invariants ---------------------------------------------------------------

TypeOK ==
  /\ recSt \in [Recs -> RecStates]
  /\ recKey \in [Recs -> Keys \cup {None}]
  /\ recHost \in [Recs -> Hosts \cup {None}]
  /\ recVia \in [Recs -> Vias \cup {None}]
  /\ recEid \in [Recs -> 0..MaxOrds]
  /\ recWhy \in [Recs -> Reasons]
  /\ recCred \in [Recs -> 0..MaxCred]
  /\ enC \in [Recs -> Conns \cup {None}]
  /\ enSpent \in [Recs -> BOOLEAN]
  /\ stC \in [Recs -> Conns \cup {None}]
  /\ stAns \in [Recs -> 0..2]
  /\ stEver \in [Recs -> BOOLEAN]
  /\ cnN \in 0..(MaxCred + 2)
  /\ retPin \in PinStates
  /\ delSt \in [Recs -> {"none"} \cup RecStates]
  /\ cnOut \subseteq Recs \X Hosts \X Conns
  /\ ans \in (Conns \cup {None}) \X (Conns \cup {None})
  /\ pin \in [Recs -> PinStates]
  /\ usable \in [Recs -> BOOLEAN]
  /\ uses \in 0..MaxUses
  /\ credSt \in [Creds -> CredStates]
  /\ credSubj \in [Creds -> Recs \cup {None}]
  /\ credHost \in [Creds -> Hosts \cup {None}]
  /\ credKind \in [Creds -> CredKinds \cup {None}]
  /\ nextCred \in 1..(MaxCred + 1)
  /\ kown \in [Keys -> {Free, Foreign, Reserved} \cup Recs]
  /\ tomb \in [Ords -> Recs \cup {"none", "other"}]
  /\ nextOrd \in 1..(MaxOrds + 1)
  /\ otherRows \in 0..MaxOther
  /\ drv \in [Recs -> DrvStates]
  /\ up \in BOOLEAN
  /\ crashes \in 0..MaxCrash

\* --- the record machine and its terminals

\* A result is delivered only at `committed`.
ResultOnlyAtCommitted ==
  \A e \in Recs : delSt[e] \in {"none", "committed"}

\* Every recorded failure reason has one terminal.
ReasonTerminalMap ==
  \A e \in Recs :
    /\ recWhy[e] = "approval_rejected" => recSt[e] = "rejected"
    /\ recWhy[e] = "challenge_expired" => recSt[e] = "expired"
    /\ recWhy[e] = "enrollment_expired" => recSt[e] = "expired"
    /\ recSt[e] = "rejected" => recWhy[e] = "approval_rejected"
    \* the two expiries: before the commit (no credential, no pin) and after it
    \* (the record deadline, `recCred` set)
    /\ recSt[e] = "expired" => (IF recCred[e] = 0 THEN recWhy[e] = "challenge_expired"
                                                  ELSE recWhy[e] = "enrollment_expired")
    /\ recWhy[e] \in {"token_consumed", "key_already_enrolled", "actor_retired"}
         => recSt[e] = "failed"
    /\ recSt[e] = "failed" => recWhy[e] \in {"token_consumed", "key_already_enrolled",
                                             "actor_retired"}
    /\ recSt[e] \in {"idle", "challenged", "proof_received", "pending", "approved",
                     "committing", "committed", "activated"} => recWhy[e] = "none"

\* An expired record holds no live credential: the committed-then-expired record's
\* own credential is revoked (it was never activated), and a record that expired
\* before the commit holds no credential, no pin and no key at all.
ExpiredHoldsNoLiveCredential ==
  \A e \in Recs :
    recSt[e] = "expired" =>
      IF recCred[e] # 0
        THEN credSt[recCred[e]] = "revoked"
        ELSE pin[e] = "none" /\ \A k \in Keys : kown[k] # e

\* The failed re-drive of a retired subject is the only failure that leaves a pin
\* behind; the two commit-time losers leave no effect of any kind.
FailedLeavesNoEffect ==
  \A e \in Recs :
    recSt[e] = "failed" /\ recWhy[e] # "actor_retired" =>
      /\ pin[e] = "none" /\ recCred[e] = 0 /\ recEid[e] = 0 /\ drv[e] = "none"
      /\ \A k \in Keys : kown[k] # e

\* --- nonces and the session binding

\* An answer is accepted only on the connection its nonce_b was issued on: the
\* enroll proof, the status poll and the credential proof alike.
AnswersOnIssuingConnection == ans[1] = ans[2]

\* A status nonce_b is single-use: answering it consumes it, so a nonce still
\* outstanding has never been answered, and none is answered twice. A credential
\* nonce_b is the same: every one issued is outstanding or answered exactly once.
NonceSingleUse ==
  /\ \A e \in Recs :
       /\ stAns[e] <= 1
       /\ stC[e] # None => stAns[e] = 0
  /\ Cardinality({d \in Creds : d < nextCred /\ credKind[d] = "reissue"})
       + Cardinality(cnOut) = cnN

\* The enroll nonce is unspent before a proof is accepted and spent after it. An
\* `expired` record can have either.
SpentIffProofAccepted ==
  \A e \in Recs :
    /\ recSt[e] \in {"idle", "challenged"} => ~enSpent[e]
    /\ recSt[e] \in {"proof_received", "pending", "approved", "rejected",
                     "committing", "committed", "activated", "failed"}
         => enSpent[e]

\* --- the token ledger and the key namespace

\* Token accounting is atomic with the pin: a use is charged exactly when a
\* token enrollment's pin exists, never for a loser.
TokenUseAtomicWithPin ==
  /\ uses <= MaxUses
  /\ uses = Cardinality({e \in Recs : recVia[e] = "token" /\ pin[e] # "none"})

\* The pin holds its key, and no key has two principals.
PinHoldsItsKeyClaim ==
  \A e \in Recs : pin[e] # "none" => kown[recKey[e]] = e

OneKeyOnePrincipal ==
  \A e1, e2 \in Recs :
    e1 # e2 /\ pin[e1] # "none" /\ pin[e2] # "none" => recKey[e1] # recKey[e2]

\* --- the commit protocol

PinUsableOnlyWhenCommitted ==
  \A e \in Recs : usable[e] <=> EverCommitted(e)

CommittedHasItsGenesis ==
  \A e \in Recs :
    EverCommitted(e) => recEid[e] # 0 /\ tomb[recEid[e]] = e

OneGenesisPerEnrollment ==
  \A e \in Recs : Cardinality({o \in Ords : tomb[o] = e}) <= 1

\* Rows are dense in one order and a row's ordinal is its `event_id`.
RowsAreDense ==
  \A o \in Ords : (o < nextOrd) <=> (tomb[o] # "none")

GenesisBelongsToItsRecord ==
  \A e \in Recs : recEid[e] # 0 => tomb[recEid[e]] = e

\* --- the credential ledger

OneLiveCredentialPerPair ==
  \A s \in Recs, h \in Hosts :
    Cardinality({c \in Creds : c < nextCred /\ LiveCred(c)
                               /\ credSubj[c] = s /\ credHost[c] = h}) <= 1

\* Suspension and retirement revoke every credential; a restore revives none.
NoLiveCredentialUnlessPinned ==
  \A c \in Creds : c < nextCred /\ LiveCred(c) => pin[credSubj[c]] = "pinned"

RecordCredentialIsItsOwn ==
  \A e \in Recs :
    recCred[e] # 0 =>
      /\ credSubj[recCred[e]] = e /\ credHost[recCred[e]] = recHost[e]
      /\ credKind[recCred[e]] = "commit"

\* The commit makes the credential activatable; before it, no credential of the
\* record is active.
CredentialUnactivatableBeforeCommitted ==
  \A e \in Recs :
    /\ recCred[e] # 0 /\ credSt[recCred[e]] = "active"
         => recSt[e] \in {"committed", "activated"}
    /\ recSt[e] = "activated" => credSt[recCred[e]] \in {"active", "revoked"}

\* A subject's credentials exist only once its record is past `proof_received`.
CredentialsOnlyForPinnedSubjects ==
  \A c \in Creds : c < nextCred => pin[credSubj[c]] # "none"

\* A stored credential result is returned only under the current pin.
RetryOnlyUnderPin == retPin \in {"none", "pinned"}

\* --- action properties: what no step may do

\* Only edges of the closed machine.
OnlyClosedMachineEdges ==
  [][\A e \in Recs : recSt'[e] = recSt[e] \/ <<recSt[e], recSt'[e]>> \in Edges]_vars

\* A revoked credential never revives (a restore, a re-issue and a replay included).
RevokedNeverRevives ==
  [][\A c \in Creds : credSt[c] = "revoked" => credSt'[c] = "revoked"]_vars

\* A durable owner of a key is never replaced.
OwnerNeverReplaced ==
  [][\A k \in Keys : kown[k] \in Recs \cup {Foreign} => kown'[k] = kown[k]]_vars

\* A transient claim of a pending rotation is never taken by an enrollment: the
\* candidate key is `key_already_enrolled` while the claim stands.
ReservedClaimNeverStolen ==
  [][\A k \in Keys : kown[k] = Reserved => kown'[k] \notin Recs]_vars

\* A retired subject's record never finalises.
RetiredNeverFinalizes ==
  [][\A e \in Recs : pin[e] = "retired" /\ recSt[e] = "committing"
                       => recSt'[e] # "committed"]_vars

\* An operation about an existing subject is judged against its CURRENT pin state
\* in its own commit step: a credential issued by a host enrollment or a
\* re-issuance, and a delivered result, need `pinned` at that step; and a new
\* credential or result-bearing status challenge needs it at the request boundary.
FenceAtCommitStep ==
  [][/\ (nextCred' > nextCred /\ credKind'[nextCred] # "commit")
         => pin[credSubj'[nextCred]] = "pinned" /\ usable[credSubj'[nextCred]]
     /\ \A e \in Recs :
          (stC[e] # None /\ stC'[e] = None /\ recSt[e] = "committed") => IsPinned(e)
     \* the request boundary: a new challenge for a credential request, or for a
     \* status request that would deliver a result, needs the current pin
     /\ (cnN' > cnN) => \A tr \in (cnOut' \ cnOut) : pin[tr[1]] = "pinned" /\ usable[tr[1]]
     /\ \A e \in Recs :
          (recSt[e] = "committed" /\ stC[e] = None /\ stC'[e] # None) => IsPinned(e)]_vars

\* The record deadline ends the EXCHANGE and nothing else: a `committed -> expired`
\* step leaves the pin, its usability, the token use, the key claim and every
\* other credential of the subject exactly as they were, issues nothing, and
\* leaves the record's own credential not active.
ExpiryTouchesOnlyItsRecord ==
  [][\A e \in Recs :
       (recSt[e] = "committed" /\ recSt'[e] = "expired") =>
         /\ pin' = pin /\ usable' = usable /\ uses' = uses /\ kown' = kown
         /\ nextCred' = nextCred
         /\ \A c \in Creds : c # recCred[e] => credSt'[c] = credSt[c]
         /\ credSt'[recCred[e]] # "active"]_vars

\* An unactivated credential's expiry (no core admission moved the pin, nothing
\* was issued, yet a live credential was revoked) revokes exactly that one
\* credential and touches no identity: the principal, its pin, its key claim and
\* every other host's credential survive.
UnactivatedExpiryIsLocal ==
  [][(pin' = pin /\ nextCred' = nextCred
        /\ \E c \in Creds : LiveCred(c) /\ credSt'[c] = "revoked")
       => /\ Cardinality({c \in Creds : credSt'[c] # credSt[c]}) = 1
          /\ kown' = kown /\ uses' = uses /\ usable' = usable]_vars

\* A status poll never issues a credential.
PollNeverIssues ==
  [][(stAns' # stAns \/ delSt' # delSt \/ stC' # stC)
       => nextCred' = nextCred]_vars

\* A re-issuance supersedes only its own pair; a host enrollment touches no
\* existing credential.
HostEnrollmentTouchesNoCredential ==
  [][(nextCred' > nextCred /\ credKind'[nextCred] = "host")
       => \A c \in Creds : c < nextCred => credSt'[c] = credSt[c]]_vars

\* Re-issuance revokes only credentials of its own (subject, host) pair.
ReissueTouchesOnlyItsPair ==
  [][(nextCred' > nextCred /\ credKind'[nextCred] = "reissue")
       => \A c \in Creds : c < nextCred /\ credSt'[c] # credSt[c]
            => credSubj[c] = credSubj'[nextCred] /\ credHost[c] = credHost'[nextCred]]_vars

\* --- liveness (under the fence) ------------------------------------------------

\* A `committing` record reaches a terminal, or finalises: every crash window
\* is reconciled.
CommittingEventuallyFinalizesOrFails ==
  \A e \in Recs :
    (recSt[e] = "committing") ~> (recSt[e] \in {"committed", "failed", "activated"})

\* A lost result is recoverable AS LONG AS the subject stays pinned and the record
\* deadline has not passed (the fence takes precedence over recovery): the stored
\* result is delivered, the record activates or expires, or the pin leaves `pinned`.
LostResultRecoverableWhilePinned ==
  \A e \in Recs :
    (recSt[e] = "committed" /\ IsPinned(e))
      ~> (delSt[e] # "none" \/ recSt[e] \in {"activated", "expired"} \/ ~IsPinned(e))

\* A `committed` record does not linger for ever: it is activated by the first
\* authenticated use of its credential, or it reaches its record deadline and
\* expires (the sweep runs).
CommittedEventuallyActivatesOrExpires ==
  \A e \in Recs :
    (recSt[e] = "committed") ~> (recSt[e] \in {"activated", "expired"})

\* A pending record is decided or expires.
PendingEventuallyDecided ==
  \A e \in Recs :
    (recSt[e] = "pending") ~> (recSt[e] \in {"approved", "rejected", "expired", "failed",
                                             "committing", "committed", "activated"})

\* spec-internal: comments only; no action, invariant or bound changes.
=============================================================================

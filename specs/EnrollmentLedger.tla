--------------------------- MODULE EnrollmentLedger ---------------------------
(*
The core's REFUSAL LEDGER and the retention sweep, at smaller constants.
This module extends `Enrollment.tla` with the two things the core leaves out:

  * PERMANENT REFUSALS (Phase B). A permanent cell of `Verdict` writes ONE rejected
    tombstone and consumes ONE sequence on the producer's cursor, and nothing
    else: no pin effect, no key effect (PROTOCOL.md §17.2, REFERENCE.md §9.2
    steps 5–6). The core treats every refusal as a stutter; here the row is a state, so
    `LoserConsumesOneSequence`, the closed revocation form and the fence's
    write-freedom (a transport refusal writes NOTHING, so no tombstone) are
    checked against the core's own `Verdict`.
  * THE RETENTION SWEEP (registry expiry, REFERENCE §3.3). A sweep is not a request: it
    carries no fence, it also expires a live stream of a suspended subject, and it
    changes no pin. A retired subject has no live stream.

WHAT THE SPLIT RELIES ON. `Verdict` and the key-namespace view read the pin, the
histories, the claim, the enrollment claim, the broker keys and the attestation:
never the tombstone vector, the cursor, the stream state or `lastCell`. The
refusal and the sweep write only those, and `RefusalWritesOneRowOnly` and
`SweepsChangePinNothing` check that they leave every variable the verdict reads
untouched. A behaviour of this module maps to a behaviour of the core only as a
projection that drops the refusal and sweep steps, renumbers the rows and ignores the
expired stream state. No run checks this projection.

REFERENCES:
  - docs/models/enrollment-ledger.md
*)
EXTENDS Enrollment

VARIABLES
  lastCell,  \* the cell the last permanent refusal landed on ("none" before one)
  rejFenced  \* a permanent refusal was written for a request the fence stops

ledgerVars == <<lastCell, rejFenced>>

Cells == PermanentCells \cup {"none"}
FormCells == {"revocation_form_invalid", "identity_revision_form_invalid"}

\* A fenced request is a self-route request of a suspended or retired subject.
Fenced(c) == c.route = "self" /\ (IsSuspended(c.subject) \/ IsRetired(c.subject))

\* A PERMANENT refusal: one rejected tombstone, one sequence consumed, nothing else.
\* It is an admission like any other and runs on the single writer, so it never
\* interleaves with a pending reservation.
RevisionReject ==
  \E c \in Cands(TRUE) :
    /\ indexValid
    /\ pend.row = NoOrd
    /\ nextRow <= MaxOrds
    /\ Verdict(c) \in PermanentCells
    /\ tRes' = [tRes EXCEPT ![nextRow] = "rejected"]
    /\ nextRow' = nextRow + 1
    /\ lastCell' = Verdict(c)
    /\ rejFenced' = (rejFenced \/ Fenced(c))
    /\ UNCHANGED <<pinSt, pinEp, histKey, streamSt, enr, bKeys, attOK, log, pend,
                   claim, indexValid, crashes, member, entOut>>

\* The CLOSED FORM is violated: the two form refusals are Phase B and permanent.
RevisionBadForm ==
  \E c \in Cands(FALSE) :
    /\ indexValid
    /\ pend.row = NoOrd
    /\ nextRow <= MaxOrds
    /\ Verdict(c) \in FormCells
    /\ tRes' = [tRes EXCEPT ![nextRow] = "rejected"]
    /\ nextRow' = nextRow + 1
    /\ lastCell' = Verdict(c)
    /\ rejFenced' = (rejFenced \/ Fenced(c))
    /\ UNCHANGED <<pinSt, pinEp, histKey, streamSt, enr, bKeys, attOK, log, pend,
                   claim, indexValid, crashes, member, entOut>>

\* The retention sweep expires a live stream. No fence, no credential, no pin.
SweepExpire ==
  \E s \in Subjects :
    /\ streamSt[s] = "live"
    /\ streamSt' = [streamSt EXCEPT ![s] = "expired"]
    /\ UNCHANGED <<pinSt, pinEp, histKey, enr, bKeys, attOK, nextRow, tRes, log,
                   pend, claim, indexValid, crashes, member, entOut, lastCell,
                   rejFenced>>

\* The core's steps leave the ledger's variables alone. Each is wrapped under its
\* own name so TLC's coverage reports it individually (a conjunction with
\* `UNCHANGED` around the whole of `Next` would be reported as one action).
CoreReserve           == Reserve /\ UNCHANGED ledgerVars
CoreEnrollClaim       == EnrollClaim /\ UNCHANGED ledgerVars
CoreGenesis           == Genesis /\ UNCHANGED ledgerVars
CoreAppend            == Append /\ UNCHANGED ledgerVars
CoreFinalize          == Finalize /\ UNCHANGED ledgerVars
CoreAttest            == Attest /\ UNCHANGED ledgerVars
CoreRevokeAttestation == RevokeAttestation /\ UNCHANGED ledgerVars
CoreMemberChange      == MemberChange /\ UNCHANGED ledgerVars
CoreCrash             == Crash /\ UNCHANGED ledgerVars
CoreRebuild           == Rebuild /\ UNCHANGED ledgerVars

LedgerNext ==
  \/ CoreReserve \/ CoreEnrollClaim \/ CoreGenesis \/ CoreAppend \/ CoreFinalize
  \/ CoreAttest \/ CoreRevokeAttestation \/ CoreMemberChange
  \/ CoreCrash \/ CoreRebuild
  \/ RevisionReject \/ RevisionBadForm \/ SweepExpire

LedgerInit == Init /\ lastCell = "none" /\ rejFenced = FALSE

LedgerSpec == LedgerInit /\ [][LedgerNext]_<<vars, lastCell, rejFenced>>

LedgerTypeOK ==
  /\ TypeOK
  /\ lastCell \in Cells
  /\ rejFenced \in BOOLEAN

\* The fence is evaluated before everything else and its refusal writes nothing:
\* no permanent refusal was ever written for a request the fence stops.
FencedRequestsWriteNothing == ~rejFenced

\* One sequence per permanent refusal: every rejected tombstone sits on an
\* allocated row, and no row is both a tombstone and a record in the log.
LoserConsumesOneSequence ==
  \A n \in Ords : tRes[n] = "rejected" => n < nextRow /\ n \notin log

\* A refusal is effect-free: the step that writes a rejected tombstone changes no
\* pin, no history, no key claim and no stream.
RefusalWritesOneRowOnly ==
  [][(\E n \in Ords : tRes[n] # "rejected" /\ tRes'[n] = "rejected")
       => /\ nextRow' = nextRow + 1
          /\ \A n \in Ords : tRes'[n] # tRes[n] => n = nextRow
          /\ pinSt' = pinSt /\ pinEp' = pinEp /\ histKey' = histKey
          /\ claim' = claim /\ enr' = enr /\ bKeys' = bKeys /\ attOK' = attOK
          /\ pend' = pend /\ log' = log /\ streamSt' = streamSt
          /\ member' = member /\ entOut' = entOut]_<<vars, lastCell, rejFenced>>

\* A sweep is not a request: it changes no pin, no history, no claim and no
\* reservation.
SweepsChangePinNothing ==
  [][(\E s \in Subjects : streamSt[s] = "live" /\ streamSt'[s] = "expired")
       => /\ pinSt' = pinSt /\ pinEp' = pinEp /\ histKey' = histKey
          /\ claim' = claim /\ enr' = enr /\ bKeys' = bKeys /\ attOK' = attOK
          /\ pend' = pend /\ log' = log /\ tRes' = tRes /\ nextRow' = nextRow]_<<vars, lastCell, rejFenced>>

\* spec-internal: comments only; no action, invariant or bound changes.
=============================================================================

# The enrollment channel (`EnrollmentRecord.tla`)

> **Spec:** `specs/EnrollmentRecord.tla` formalises the enrollment channel of
> PROTOCOL.md §17.2.1–§17.2.2 and REFERENCE.md §9.2 (*Enrollment binding*), §9.3 and
> §17.7: the closed enrollment record machine, the issued-nonce tables and their
> session binding, the token ledger, the key claim made at the commit step, the
> credential ledger with host enrollment and atomic re-issuance, the two-step
> status poll, and the local-first commit protocol that hands the genesis
> `identity.revision` to admission. The pin machine and the key history belong to
> the **core model** (`Enrollment.tla`); this module meets it only through the
> interface below. The remote application of a revision belongs to
> `EnrollmentRemote.tla`.

`Spec:` `specs/EnrollmentRecord.tla` · Configurations: `EnrollmentRecord.deep.cfg`,
`EnrollmentRecordChannel.deep.cfg` (`specs/EnrollmentRecordChannel.tla`),
`EnrollmentRecordLiveness.cfg` (`specs/EnrollmentRecordLiveness.tla`) · Models:
PROTOCOL.md §3.4, §17.2.1, §17.2.2; REFERENCE.md §9.2, §9.3, §17.7.
The model includes the record deadline (`committed -> expired`), the expiry of an
unactivated additional-host credential, and the `authority_invalid` effect rule.
Every number below comes from a completed run. `make check-spec SPEC=<Configuration>`
makes the record of a configuration under `build/tlc-evidence/`, and
`make check-probes` makes the records of the probe rows under
`build/tlc-evidence/probes/EnrollmentRecord/`
([`specs/README.md`](../../specs/README.md#the-tlc-evidence-gate-specstlc-gatejson)).

## The assumed core interface

The core model owns the pin machine, the pin and key history and admission
durability. This module reads and writes the core's state
only through five clauses. Each is one named operator group in the spec; the core
model is expected to satisfy them, and a change on either side reopens both
contracts before any composition is claimed.

| Clause | What the channel assumes | Where it is realised here |
|---|---|---|
| **I1 Pin store** | A subject's pin state is one of `none`, `pinned`, `suspended`, `retired`; `retired` is absorbing. The channel writes the pin exactly once, `none -> pinned`, in its local commit transaction, and the pin is **not usable** until the record is first `committed`. Every other move is a core admission. | `pin`, `usable`, `EnrollCommit`, `LocalFinalize`; the abstract admissions `CoreSuspend`, `CoreRetire`, `CoreRestore` |
| **I2 Credential revocation** | A core admission that takes a subject out of `pinned` (suspend, retire) revokes **every** credential of the subject in the same transaction. A restore revokes nothing and revives nothing. The core does not model credential state. | `RevokeSubject`, `CoreSuspend`, `CoreRetire`, `CoreRestore` |
| **I3 Key namespace** | One namespace of keys: free, owned for good by a subject (a pin or a pin-history key), owned for good by a foreign path (a broker key, the root, an applied remote copy), or **reserved** by a pending rotation (transient). The channel inserts its candidate key at the commit step, only into a free key; a restore inserts the key it rotates to. | `kown`, `EnrollCommit`, `FailKey`, `CoreRestore`, `ForeignClaim`, `ForeignReserve`, `ForeignRelease` |
| **I4 Admission** | One dense admission order; a row's ordinal is its `event_id`; the acceptance index is a tombstone that answers a re-submission as an exact replay and never admits an `event_id` twice. The genesis is a broker-sequenced event that the channel hands over; other rows interleave. | `tomb`, `nextOrd`, `OtherRow`, `GenesisAdmitFresh`, `GenesisAdmitReplay` |
| **I5 Fence** | The subject's pin state is judged at the request boundary (a new `credential_request`, or a `status_request` that would deliver a result, needs `pinned`) **and** inside the channel's own commit step (an answer that would issue a credential or deliver a result needs `pinned` at that step), never as a pre-check alone (REFERENCE §17.7). A status answer without a result has no pin-state guard. The finalization of a `committing` record is refused only for a retired subject. | the guards of `StatusChallenge`, `StatusDeliver`, `CredChallenge`, `CredReissue`, `HostEnroll`, `LocalFinalize` |

**Refinement mapping.** `pin[s] = "pinned" /\ usable[s]` maps to the core's
`pinned` state with a committed genesis; `kown[k]` maps to `key_ownership` (owner
subject or foreign path for `source` in `enrollment | revision | attestation |
applied`, `Reserved` for `source = 'reserved'`); `tomb[o]` maps to the acceptance
index keyed by `event_id`; `CoreSuspend`, `CoreRetire` and `CoreRestore` stand for
an admitted `identity.revision` (a revocation with `retire: false`, with
`retire: true`, an authority rotation of a suspended subject). What the core owns
and this module only assumes is listed in the next section.

The credential ledger (host enrollment, `(actor_id, host_id)` rows, atomic
re-issuance, suspension revoking credentials) belongs to **this** module.

## Scope matrix: requirement to evidence

The channel's rows are modelled here. Rows that belong to the core are named with
their owner.

| Mechanism | Source | Treatment | Evidence |
|---|---|---|---|
| Closed record machine `challenged -> proof_received -> committing -> committed -> activated`, `pending -> approved ｜ rejected`, `expired` (from `challenged`, `proof_received`, `pending`, `approved` **and `committed`**), `failed`; one terminal for each recorded failure reason | §17.2.1 | **Modeled** (`Challenge`, `Proof`, `Pend`, `Decide`, `Sweep`, `ExpireCommittedAt`, `EnrollCommit`, `FailToken`, `FailKey`, `LocalFinalize`, `RetiredFail`, `ActivateCred`) | `OnlyClosedMachineEdges`, `ReasonTerminalMap`, `ResultOnlyAtCommitted`; M03, M16, M24, M31, M32; T01–T05 |
| **Record deadline** (`enrollment_expiry`): a `committed`, never-activated record becomes `expired`; its stored result is no longer deliverable and its own credential is revoked; the pin, key claim, token use and every other credential are untouched (the exchange ends, the identity does not); the activation-versus-expiry race is the interleaving of `ActivateCred` and the expiry in one serialized transaction | §17.2.1, REFERENCE §9.3, §17.7, §18.3 | **Modeled** (`ExpireCommittedAt`; the poll's answer for an expired record is `StatusAnswer`) | `ExpiredHoldsNoLiveCredential`, `ExpiryTouchesOnlyItsRecord`, `ResultOnlyAtCommitted`, `RevokedNeverRevives`; liveness `CommittedEventuallyActivatesOrExpires`; M28–M32, M33, M35, M36; T16, T17, TC18 |
| **Additional-host credential expiry**: an unactivated host credential expires on its own; the principal, its pin, its key history and every other host's credential survive; recovery is the §17.2.2 re-issuance | §17.2.2, §3.4 | **Modeled** (`ExpireHostCred`; recovery is `CredChallenge` / `CredReissue`) | `UnactivatedExpiryIsLocal`, `HostEnrollmentTouchesNoCredential`; M34; TC19 |
| Nonce single use; proof replay | §17.2.1, §17.2.2 | **Modeled** for the enroll, status and credential nonces, without the message content: a credential nonce is its (subject, host, connection) and a count (`ProofReplayed`, `StatusReplayed`, `CredReplayed`, `NonceSingleUse`, `SpentIffProofAccepted`) | M02, M03, MC05, MC10 |
| Session binding of `nonce_b` to the connection (`session_mismatch`); a refusal writes nothing | §17.2.1 | **Modeled** for the enroll proof, the status answer and the credential proof (`ProofSessionMismatch`, `StatusSessionMismatch`, `CredSessionMismatch`; `AnswersOnIssuingConnection`) | M01, M02, MC01, MC09; required-action counts |
| Token accounting atomic with the pin (`token_consumed`) | §17.2.1 step 1 | **Modeled** (`TokenUseAtomicWithPin`) | M04, M05, M06; T06 |
| The key claim at step 1 (`key_already_enrolled` against a pin, a historical key, an attested broker key, the root, or a pending rotation's claim) | §17.2.1 step 1 | **Modeled** at the channel's insert (I3); the namespace's other writers are abstract | `PinHoldsItsKeyClaim`, `OneKeyOnePrincipal`, `OwnerNeverReplaced`, `ReservedClaimNeverStolen`; M07a–c, M08; T07–T09 |
| Local commit -> genesis through admission -> finalization; crash windows; exact-replay tombstone; failed re-drive of a retired subject | §17.2.1 commit protocol, REFERENCE §17.7 | **Modeled** (`GenesisAdmitFresh`, `GenesisAdmitReplay`, `Crash`, `Restart`, `Redrive`, `RetiredFail`) | `OneGenesisPerEnrollment`, `CommittedHasItsGenesis`, `RowsAreDense`, `RetiredNeverFinalizes`, `PinUsableOnlyWhenCommitted`; M09, M12, M13, M15, M20, M25; T10–T13; liveness M10, M11, M23 |
| Two-step status poll; lost-result recovery; a poll that would deliver a result refused for a suspended or retired subject; a delivery issues no credential | §17.2.1, REFERENCE §17.7 | **Modeled** (`StatusChallenge`, `StatusChallengeFenced`, `StatusDeliver`, `StatusAnswer`, `StatusFenced`) | `PollNeverIssues`, `FenceAtCommitStep`, `LostResultRecoverableWhilePinned` (conditional, liveness); MC02–MC04, MC16a/b, MC18a/b, M21; TC01–TC06 |
| Host enrollment (second host under the pinned key; `(actor_id, host_id)` rows) | §17.2.2, §3.4 | **Modeled**, minimal: one step issues the credential (`HostEnroll`). The host record, its approval path and its result are not modelled | `HostEnrollmentTouchesNoCredential`; MC12, MC13, MC15a/b; TC13 |
| Credential re-issuance: revoke-previous and issue-new atomic, per pair; identical retry; a later proof supersedes; refused while suspended; fenced by retirement | §17.2.2, REFERENCE §17.7 | **Modeled** (`CredChallenge`, `CredChallengeFenced`, `CredReissue`, `CredFenced`, `CredRetry`, `CredRetryFenced`, `CredReplayed`). A retry writes only the ghost `retPin`; the stored result bytes are not modelled | `OneLiveCredentialPerPair`, `ReissueTouchesOnlyItsPair`, `RevokedNeverRevives`; MC06, MC07, MC08, MC14a/b, MC17a/b, MC19; TC07–TC12, TC15–TC17 |
| Suspension revokes every credential; restore revives none; retirement absorbing | §17.2 | **Modeled** as the credential effect of the core's admissions (I2); the pin transitions themselves are the core's | `NoLiveCredentialUnlessPinned`, `RevokedNeverRevives`; M17, M18, MC11; TC12, TC14 |
| Pin machine: dense epochs, predecessor-key rule, home-broker uniqueness and ordering, suspension and restore transitions, absorbing retirement and its closed form | §17.2 | **Owned by the core model**; read here through I1 | — |
| Pin history and key history of the local subjects (`KeyHistoryInjective`); a principal never re-pins its own key; the root and broker namespace writers | REFERENCE §9.3 | **Owned by the core model**; this module models only the channel's insert (I3) | — |
| Reserve, append, finalize; the restart barrier; admission durability | REFERENCE §9.2 | **Owned by the core model**; admission is I4 here | — |
| Remote application, `key_collision` and the key history of an applied copy | REFERENCE §14.2 | **Owned by `EnrollmentRemote`** | — |
| Off-host preflight (`EnrollHello`, TLS key = attested `broker_key`), relay refusal | §17.2.1 | **Not modelled** | §9 transcripts `enrollment-offhost-*`, `make check-signatures` |
| Clocks: `clock_skew`, attestation freshness, `challenge_expired` on a status or credential nonce; the record deadline's instant comparison (`t < deadline` live, `t ≥ deadline` expired) as a clock **separate from** the nonce window | §17.2.1, REFERENCE §18.3 | **Abstracted**: the sweeps (`Sweep`, `ExpireCommittedAt`, `ExpireHostCred`) are nondeterministic oracles; nonce expiry is not modelled | §9 transcripts `enrollment-*-expired*`, `enrollment-clock-skew-rejected`, and the three-instant record-deadline family `enrollment-status-poll-before-record-deadline-delivers-result`, `enrollment-status-poll-at-record-deadline-answers-expired`, `enrollment-status-poll-after-record-deadline-answers-expired`; a first proof processed at or after `D` is *received* (its `nonce_b` is consumed, `nonce_effect`) and the record walks `proof_received → expired`, while a sweep alone spends no nonce: `enrollment-first-proof-after-record-deadline-challenge-expired-rejected` |
| Mid-exchange broker rekey, effective-attestation selection, root-chain advancement | §17.2.3 | **Abstracted** (a request that fails them writes nothing and is a stutter) | §9 transcripts `enrollment-mid-exchange-rekey-*`, `enrollment-root-*` |
| `authority_invalid` and its effect rule: checked before the proof signature and before every write; **whatever else is wrong with the message, the refusal consumes no nonce, moves no record and accounts no token** | §17.2.1 check order, §17.2.3 | **Modeled as the stutter it is** (`AuthorityInvalid`); the *instant* comparison (`not_before ≤ t ≤ valid_until`) and the position against the proof signature are abstracted | `SpentIffProofAccepted`, `ReasonTerminalMap`; M37, M38, M39; the `enrollment-refusal-precedence-matrix` and its witnesses `enrollment-authority-expired-and-*` in §9 |
| `enrollment.decision` content, grants, delegation | §3.1, §17.2.1, §17.2.3 | **Abstracted**: one `Decide` action | event-schema fixtures |
| Proof signature validity against the current pin (`proof_invalid`, stale key) | §17.2.1 | **Not modelled** | `credential-reissue-key-not-pinned`, `enrollment-status-signed-by-other-key-rejected` |
| Wire shapes, closed key sets, `message_malformed`, signature profiles | §17.2.1, §17.2.2, §17.2.4, §19 | **Out of scope**, including the v1.1 `CredentialResult.key_epoch`: this model has no pin epoch | `tools/validate_fixtures.py`, `make check-signatures`; the `credential-reissue-v11-*` and `credential-reissue-v1-path-*` transcripts |

**How the model follows the governing text** (PROTOCOL §17.2.1, REFERENCE §17.7) **in
these cases.** (a) A `committing` record whose subject is *suspended* meanwhile still
finalizes; only retirement fails it. (b) A refused credential or status exchange leaves
its nonce unconsumed. (c) An identical credential retry needs the current pin; for a
suspended or retired subject it is refused (`CredRetryFenced`). The ghost `retPin`
records the pin state at a successful retry (`RetryOnlyUnderPin`). (d) The record
deadline expires a `committed` record **whatever the subject's pin state**, because a
sweep carries no fence. A `committing` record is never swept. (e) The pre-commit `Sweep` is the same deadline before the commit.
The model gives the two expiries different reasons, `challenge_expired` and
`enrollment_expired`. (f) `AuthorityInvalid` is enabled for every existing record while
the broker is up.

**What the model does not represent:** whether the proof signature is valid, which
nonce a refusal concerned, and the instant comparisons. The
`enrollment-refusal-precedence-matrix` fixture, its witness transcripts and the
three-instant record-deadline family cover them, and `tools/validate_fixtures.py`
recomputes them. M37, M38 and M39 each let the `authority_invalid` refusal write one
thing, and each breaks an invariant.

## Why the checked configurations split

Each configuration takes the mechanisms that its claims need:

| Configuration | Mechanisms | Distinct states |
|---|---|---|
| `EnrollmentRecord.deep.cfg` | record machine (with the record deadline), commit protocol, crashes, core admissions, foreign key claims; two records | 1,607,568 |
| `EnrollmentRecordChannel.deep.cfg` | one subject through the status poll, host enrollment, re-issuance, suspension, restore, retirement, the record deadline and the host credential's expiry | 2,238,895 |
| `EnrollmentRecordLiveness.cfg` | one record with a crash, the core and the poll under weak fairness | 146,778 |

The **full composition** (`Spec`, defined in the module) is not a checked
configuration, and no state count is claimed for it. The two-record behaviours (a token
loser, a key collision) and the poll and credential behaviours need different
constants.

**What the split omits.** The record configuration has no poll, no host enrollment and
no re-issuance, and one host. The channel configuration has no crash, no foreign key
claim, no other admission row and one record. So no run explores a crash during a
credential exchange, a foreign claim that takes the key of a restore before a poll or a
re-issuance, or the **cross-subject interleavings of the poll and the credential
operations** (a second subject whose credentials a re-issuance could touch). The host
dimension is covered (`ReissueTouchesOnlyItsPair`, MC07). The liveness configuration has
no foreign key claim, no host enrollment and no re-issuance; it is the only one with
both a crash and the poll, and it checks no safety property except `TypeOK`.

## Bounds

| Constant | `EnrollmentRecord` | `EnrollmentRecordChannel` | `EnrollmentRecordLiveness` | Why |
|---|---|---|---|---|
| `Recs` | 2 | 1 | 1 | two records make the token loser and the key collision reachable; one suffices for the poll, the credentials and the liveness claims |
| `Hosts` | 1 | 2 | 1 | a second host is the host-enrollment claim |
| `Keys` | 3 | 3 | 3 | a candidate key, a foreign or reserved key, and a key for a restore |
| `Conns` | 2 | 2 | 2 | session binding needs a second connection |
| `MaxUses` | 1 | 1 | 1 | one token use: the second token enrollment loses |
| `MaxCred` | 2 | 5 | 2 | credential ids ever issued: the commit credential, a second host, re-issuances, and the post-restore re-issuances |
| `MaxOrds`, `MaxOther` | 3, 1 | 1, 0 | 2, 1 | the genesis rows plus one interleaved row |
| `MaxCrash` | 1 | 0 | 1 | one crash and its re-drive |

The safety passes use TLC symmetry over records, hosts, keys and connections, so
the state counts are counts of symmetry classes. The liveness pass runs without
symmetry (TLC does not support it for temporal properties).

## Claims, by configuration

Invariants (checked by both safety configurations, `EnrollmentRecord` and `EnrollmentRecordChannel`; the liveness configuration checks `TypeOK` and its four liveness properties): `TypeOK`, `ResultOnlyAtCommitted`,
`ReasonTerminalMap`, `FailedLeavesNoEffect`, `AnswersOnIssuingConnection`,
`SpentIffProofAccepted`, `NonceSingleUse`, `RetryOnlyUnderPin`, `TokenUseAtomicWithPin`,
`PinHoldsItsKeyClaim`, `OneKeyOnePrincipal`, `PinUsableOnlyWhenCommitted`,
`CommittedHasItsGenesis`, `OneGenesisPerEnrollment`, `RowsAreDense`,
`GenesisBelongsToItsRecord`, `OneLiveCredentialPerPair`,
`NoLiveCredentialUnlessPinned`, `RecordCredentialIsItsOwn`,
`CredentialUnactivatableBeforeCommitted`, `CredentialsOnlyForPinnedSubjects`,
`ExpiredHoldsNoLiveCredential`.
Action properties: `OnlyClosedMachineEdges`, `RevokedNeverRevives`,
`OwnerNeverReplaced`, `ReservedClaimNeverStolen`, `RetiredNeverFinalizes`,
`FenceAtCommitStep`, `PollNeverIssues`, `HostEnrollmentTouchesNoCredential`,
`ReissueTouchesOnlyItsPair`, `ExpiryTouchesOnlyItsRecord`,
`UnactivatedExpiryIsLocal`. Liveness (`EnrollmentRecordLiveness`, `FairSpec`):
`CommittingEventuallyFinalizesOrFails`; `PendingEventuallyDecided` (the record is
decided or expires); `LostResultRecoverableWhilePinned` (the result is delivered, or
the record activates or expires, or the pin leaves `pinned`); and
`CommittedEventuallyActivatesOrExpires`, which fails without the record-deadline expiry
(M36). Weak fairness is **per record** on `EnrollCommit`, `FailToken`, `FailKey`,
`GenesisAdmitFresh`, `GenesisAdmitReplay`, `LocalFinalize`, `RetiredFail`, `Redrive`,
`ExpireCommitted`, `Pend`, `Decide`, `StatusChallenge` and `StatusDeliver`, and it holds
for `Restart`. The other actions have none, the pre-commit `Sweep` and `StatusAnswer`
included.

A refusal that writes nothing is a stutter, so its evidence is the **required
action** of the gate (`specs/tlc-gate.json`): each of `ProofSessionMismatch`,
`ProofReplayed`, `AuthorityInvalid`, `StatusChallengeFenced`, `StatusFenced`,
`StatusSessionMismatch`, `StatusReplayed`, `HostFenced`, `CredChallengeFenced`,
`CredRetryFenced`, `CredFenced`, `CredSessionMismatch` and `CredReplayed` fires in a
completed run. M02, M37, M38 and M39 make two of them write.

## Mutation table

Each row removes or changes a guard or an effect in a scratch copy of the module, keeps **only
the named property** in the configuration, and runs `-workers 1`. For a safety
row (an invariant or action property) the trace is a breadth-first witness, hence
the shortest counterexample (states counted from `Init`). The six **liveness**
rows (M10, M11, M21, M22, M23, M36) are lasso counterexamples from TLC's temporal check:
`-workers 1` does not make a lasso minimal, and its length can change from run to run, so
the table gives none (`—`). The record of a run has the length of that run. M10, M11, M22 and M36
remove an action and its fairness conjunct, M21 also removes the fairness of
`ExpireCommitted`, and M23 removes a fairness conjunct only. A row
that survived, or whose run emitted a frame warning, fails `make check-probes`. Definitions:
`tools/tla/probes/EnrollmentRecord.json`.

| # | Config | Mutation | Property violated | Trace |
|---|---|---|---|---|
| M01 | record | `Proof`: drop the session check, so a proof is accepted on any connection | `AnswersOnIssuingConnection` | 3 |
| M02 | record | `ProofSessionMismatch`: the refusal consumes the nonce (a refusal that writes) | `SpentIffProofAccepted` | 3 |
| M03 | record | `Proof`: drop the state and single-use guards, so a proof is processed in any state after `idle` | `OnlyClosedMachineEdges` | 4 |
| M04 | record | `EnrollCommit`: drop the `uses < max_uses` guard | `TokenUseAtomicWithPin` | 7 |
| M05 | record | `EnrollCommit`: do not charge the token with the pin | `TokenUseAtomicWithPin` | 4 |
| M06 | record | `FailKey`: the loser is charged a token use | `TokenUseAtomicWithPin` | 5 |
| M07a | record | `EnrollCommit`: drop the `key is free` guard — a second pin takes the claim of the first | `PinHoldsItsKeyClaim` | 7 |
| M07b | record | `EnrollCommit`: drop the `key is free` guard — a durable foreign owner is replaced | `OwnerNeverReplaced` | 5 |
| M07c | record | `EnrollCommit`: drop the `key is free` guard — two principals hold one key | `OneKeyOnePrincipal` | 7 |
| M08 | record | `EnrollCommit`: treat a pending rotation's reserved claim as free | `ReservedClaimNeverStolen` | 5 |
| M09 | record | `LocalFinalize`: drop the retired check, so a retired subject's record finalises | `RetiredNeverFinalizes` | 7 |
| M10 | liveness | `RetiredFail` removed (and its fairness): a `committing` record of a retired subject never terminates | `CommittingEventuallyFinalizesOrFails` | — |
| M11 | liveness | `Redrive` removed (and its fairness): a record the crash left `committing` is never re-driven | `CommittingEventuallyFinalizesOrFails` | — |
| M12 | record | `GenesisAdmitFresh`: re-allocate a row even when the record holds its `event_id` | `OneGenesisPerEnrollment` | 9 |
| M13 | record | `LocalFinalize`: finalise without the genesis having landed | `CommittedHasItsGenesis` | 5 |
| M14 | record | `ActivateCred`: activate on the pin alone, so the record leaves `committing` for `activated` | `OnlyClosedMachineEdges` | 5 |
| M14b | record | `ActivateCred`: activate on the pin alone and leave the record where it is, so a credential is active before the record is committed | `CredentialUnactivatableBeforeCommitted` | 5 |
| M15 | record | `EnrollCommit`: make the pin usable in the local commit | `PinUsableOnlyWhenCommitted` | 4 |
| M16 | record | `Sweep`: expire a `committing` record | `OnlyClosedMachineEdges` | 5 |
| M17 | record | `CoreRetire`: a retirement revokes no credential | `NoLiveCredentialUnlessPinned` | 5 |
| M18 | record | `CoreSuspend`: a suspension revokes no credential | `NoLiveCredentialUnlessPinned` | 5 |
| M19 | record | `FailKey`: the loser leaves a pin behind | `FailedLeavesNoEffect` | 5 |
| M20 | record | `OtherRow`: write the tombstone without advancing `nextOrd` | `RowsAreDense` | 2 |
| M21 | liveness | `StatusDeliver` removed (and its fairness), and the fairness of `ExpireCommitted` removed: a lost result is never delivered (with that fairness the record would expire, which the property allows) | `LostResultRecoverableWhilePinned` | — |
| M22 | liveness | `Decide` removed (and its fairness): a pending record is never decided | `PendingEventuallyDecided` | — |
| M23 | liveness | drop the weak fairness of `LocalFinalize`: a committing record may wait for ever | `CommittingEventuallyFinalizesOrFails` | — |
| M24 | record | `Decide`: a rejection records no reason, so the terminal carries no typed failure | `ReasonTerminalMap` | 5 |
| M25 | record | `GenesisAdmitFresh`: the genesis tombstone is tagged `other`, not with its record | `GenesisBelongsToItsRecord` | 5 |
| M26 | record | `EnrollCommit`: issue the credential without writing the pin | `CredentialsOnlyForPinnedSubjects` | 4 |
| M27 | record | `EnrollCommit`: record the credential as a host credential | `RecordCredentialIsItsOwn` | 4 |
| M28 | record | `ExpireCommittedAt`: the expiry also retires the pin (an identity-wide effect) | `ExpiryTouchesOnlyItsRecord` | 7 |
| M29 | record | `ExpireCommittedAt`: the expiry frees the record's key claim (the permanent key history is lost) | `ExpiryTouchesOnlyItsRecord` | 7 |
| M30 | record | `ExpireCommittedAt`: the expiry leaves the record's unactivated credential live | `ExpiredHoldsNoLiveCredential` | 7 |
| M31 | record | `ExpireCommittedAt`: expire a `committing` record | `OnlyClosedMachineEdges` | 5 |
| M32 | record | `ExpireCommittedAt`: expire an `activated` record | `OnlyClosedMachineEdges` | 8 |
| M33 | channel | `ExpireCommittedAt`: the expiry revokes every credential of the subject, not only the record's own | `ExpiryTouchesOnlyItsRecord` | 8 |
| M34 | channel | `ExpireHostCred`: an unactivated additional-host credential's expiry revokes every credential of the subject | `UnactivatedExpiryIsLocal` | 8 |
| M35 | channel | `StatusDeliver`: deliver the stored result of an expired record | `ResultOnlyAtCommitted` | 9 |
| M36 | liveness | `ExpireCommitted` removed (and its fairness): a committed record that is never used lingers for ever | `CommittedEventuallyActivatesOrExpires` | — |
| M37 | record | `AuthorityInvalid`: the refusal consumes the challenge's nonce (the refusal writes) | `SpentIffProofAccepted` | 3 |
| M38 | record | `AuthorityInvalid`: the refusal receives the proof (the record moves to `proof_received`) without spending its nonce | `SpentIffProofAccepted` | 3 |
| M39 | record | `AuthorityInvalid`: a refused decision fails the `pending` record instead of leaving it `pending` | `ReasonTerminalMap` | 5 |
| MC01 | channel | `StatusDeliver`: deliver on any connection, not the one the nonce was issued on | `AnswersOnIssuingConnection` | 8 |
| MC02 | channel | `StatusDeliver`: drop the pin check, so a suspended or retired subject is answered with the result | `FenceAtCommitStep` | 9 |
| MC03 | channel | `StatusDeliver`: deliver the result while the record is still `committing` | `ResultOnlyAtCommitted` | 6 |
| MC04 | channel | `StatusDeliver`: the poll issues a credential | `PollNeverIssues` | 8 |
| MC05 | channel | `StatusAnswer`: answering does not consume the nonce | `NonceSingleUse` | 4 |
| MC06 | channel | `CredReissue`: issue the new credential without revoking the previous one | `OneLiveCredentialPerPair` | 8 |
| MC07 | channel | `CredReissue`: revoke every credential of the subject, not only the pair's | `ReissueTouchesOnlyItsPair` | 9 |
| MC08 | channel | `CredReissue`: drop the pin check, so a suspended subject is re-issued a credential | `FenceAtCommitStep` | 9 |
| MC09 | channel | `CredReissue`: accept the proof on any connection | `AnswersOnIssuingConnection` | 8 |
| MC10 | channel | `CredReissue`: leave the credential nonce outstanding after the answer | `NonceSingleUse` | 8 |
| MC11 | channel | `CoreRestore`: a restore revives the subject's revoked credentials | `RevokedNeverRevives` | 6 |
| MC12 | channel | `HostEnroll`: judge `pin exists` instead of `pinned and usable` | `FenceAtCommitStep` | 5 |
| MC14a | channel | `CredReissue`: accept a suspended subject as well as a pinned one | `FenceAtCommitStep` | 9 |
| MC15a | channel | `HostEnroll`: accept a suspended subject as well as a pinned one | `FenceAtCommitStep` | 6 |
| MC16a | channel | `StatusDeliver`: accept a suspended subject as well as a pinned one | `FenceAtCommitStep` | 9 |
| MC14b | channel | `CredReissue`: accept a retired subject as well as a pinned one | `FenceAtCommitStep` | 9 |
| MC15b | channel | `HostEnroll`: accept a retired subject as well as a pinned one | `FenceAtCommitStep` | 6 |
| MC16b | channel | `StatusDeliver`: accept a retired subject as well as a pinned one | `FenceAtCommitStep` | 9 |
| MC13 | channel | `HostEnroll`: a second host revokes the first host's credential | `HostEnrollmentTouchesNoCredential` | 7 |
| MC17a | channel | `CredChallenge`: issue a challenge for a suspended subject as well as for a pinned one (request-side fence) | `FenceAtCommitStep` | 6 |
| MC18a | channel | `StatusChallenge`: issue a result-bearing challenge for a suspended subject as well as for a pinned one (request-side fence) | `FenceAtCommitStep` | 8 |
| MC17b | channel | `CredChallenge`: issue a challenge for a retired subject as well as for a pinned one (request-side fence) | `FenceAtCommitStep` | 6 |
| MC18b | channel | `StatusChallenge`: issue a result-bearing challenge for a retired subject as well as for a pinned one (request-side fence) | `FenceAtCommitStep` | 8 |
| MC19 | channel | `CredRetry`: accept the retry for a subject that is no longer pinned | `RetryOnlyUnderPin` | 10 |

## Reachability table

Each row adds the scenario's negation as a trap invariant and runs `-workers 1`;
the trace is the shortest witness (breadth-first). A row reaches the state that it names.
It does not show the answer or the refusal that follows: the action guards, the
required actions of the gate and the fixtures give that.

| # | Config | Scenario | Fixtures | Trace |
|---|---|---|---|---|
| T01 | record | a record reaches `committed` | — | 6 |
| T02 | record | a record reaches `activated` | — | 7 |
| T03 | record | an approved record commits (pending -> approved -> committing -> committed) | `enrollment-pending-approval-then-committed` | 8 |
| T04 | record | a pending record is rejected | `enrollment-pending-rejected` | 5 |
| T05 | record | a record expires | — | 3 |
| T16 | record | a committed, never-activated record expired and its own credential is revoked | `enrollment-committed-unactivated-expires-at-record-deadline` | 7 |
| T17 | record | the subject of a record that expired after its commit is pinned, with a usable pin and its key claim | `enrollment-expired-key-reenroll-rejected` | 7 |
| T06 | record | a second enrollment for the one token fails `token_consumed`, the first holds its pin | — | 7 |
| T07 | record | a candidate key another subject's pin holds is `key_already_enrolled` | — | 7 |
| T08 | record | a candidate key a durable foreign owner holds (a broker key, the root, an applied copy) is `key_already_enrolled` | `enrollment-candidate-key-is-broker-key-rejected` | 5 |
| T09 | record | a candidate key a pending rotation reserved is `key_already_enrolled` | `enrollment-candidate-key-reserved-by-pending-rotation-rejected` | 5 |
| T10 | record | crash after the local commit, before the genesis is written: a `committing` record without an `event_id` awaits its re-drive | — | 5 |
| T11 | record | crash after the genesis landed, before finalization: a `committing` record holds its `event_id` and awaits its re-drive | `enrollment-committing-redriven-after-crash` | 6 |
| T12 | record | a retirement lands while the record is `committing`, and the record fails `actor_retired` | `enrollment-committing-redrive-fenced-by-retirement` | 6 |
| T13 | record | the genesis row is positioned after another row of the one admission order | — | 6 |
| T14 | record | a suspended subject is restored on a second key; both keys stay the subject's | — | 6 |
| T15 | record | a retired subject has a `committed` record and a revoked credential | — | 7 |
| TC01 | channel | a poll delivers the stored result at `committed` | `enrollment-lost-result-recovered-via-status`, `enrollment-status-recovery-two-step-accepted` | 8 |
| TC02 | channel | a poll is outstanding for a committed, pinned record whose own credential is revoked while a re-issued one is live | `enrollment-status-poll-redelivers-superseded-credential` | 9 |
| TC03 | channel | a poll is outstanding for a committed record whose subject is suspended | `enrollment-status-poll-while-suspended-refused` | 8 |
| TC04 | channel | a poll is outstanding for a committed record whose subject is retired | `enrollment-status-poll-after-retirement-refused` | 8 |
| TC05 | channel | a poll is outstanding for a `committing` record | — | 5 |
| TC06 | channel | a poll is outstanding for an `activated` record | — | 8 |
| TC07 | channel | a re-issuance revokes the previous credential of its pair | `credential-reissue-revokes-previous` | 8 |
| TC08 | channel | two challenges for one pair are outstanding on two connections | `credential-reissue-concurrent-two-proofs` | 8 |
| TC09 | channel | one pair has two re-issued credentials, and exactly one credential of the pair is live | `credential-reissue-concurrent-two-proofs` | 10 |
| TC10 | channel | a challenge is outstanding for a suspended subject | `credential-reissue-refused-while-suspended` | 8 |
| TC11 | channel | a challenge is outstanding for a retired subject | `credential-reissue-fenced-by-retirement` | 8 |
| TC12 | channel | restore, then re-issue: a live re-issued credential under the restored pin | — | 10 |
| TC13 | channel | a second host enrolls under the pinned key; the first host's credential stays live | — | 7 |
| TC14 | channel | after a restore the record's own credential is revoked | — | 8 |
| TC15 | channel | a retry succeeds under the current pin | `credential-reissue-lost-result-retry` | 9 |
| TC16 | channel | a re-issued credential's subject is suspended | `credential-reissue-refused-while-suspended` | 9 |
| TC17 | channel | a re-issued credential's subject is retired | `credential-reissue-fenced-by-retirement` | 9 |
| TC18 | channel | a poll is outstanding for a record that expired after its commit | `enrollment-status-poll-at-record-deadline-answers-expired` | 8 |
| TC19 | channel | an unactivated additional-host credential expires while another host's credential stays live and the pin stays pinned (no re-issuance involved) | `host-enrollment-expired-unactivated-credential-revoked` | 8 |

## Reproduce

```bash
make check-specs                                  # all project configurations, these three included, gated
make check-spec SPEC=EnrollmentRecordChannel      # one configuration
make verify-evidence RECORD=build/tlc-evidence/EnrollmentRecord.deep.json CLAIM_STATES=1607568
make check-probes                                 # every probe file (opt-in)
make check-probes PROBES=tools/tla/probes/EnrollmentRecord.json ONLY=M01,TC01   # selected rows
```

<!-- prose-internal: wording only; no rule, action, invariant or bound changes -->

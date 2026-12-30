# Model: Trust control plane, core — pin machine, key namespace, fence, reserve / append / finalize

> **Spec:** `specs/Enrollment.tla` formalises the core of the trust control
> plane: the `identity.revision` pin machine with its three pin states, the
> authority partition and the attestation gate, the pin-state half of the
> transport fence, **reserve → append → finalize** with the key claim and the
> crash barrier, and the one key namespace. Update the spec whenever this
> document's rules, interface assumptions or evidence tables change, and vice
> versa (consolidated pair; see [`specs/README.md`](../../specs/README.md)).

This is the prose partner of [`specs/Enrollment.tla`](../../specs/Enrollment.tla),
the scope-and-abstraction matrix of
the trust model, and the home of
the **seam** that splits the trust model into modules. It models
[`PROTOCOL.md` §3.3, §3.4, §9, §14.3, §14.5–§14.6, §17.2,
§17.2.3](../protocol/PROTOCOL.md) and [`REFERENCE.md` §3.5, §7.3, §9.2–§9.3,
§14.2](../reference/REFERENCE.md).

## The seam: four modules, one slice each

The trust control plane is checked as four models. Each model takes one slice:

| Module | Slice | Constants | Prose |
|---|---|---|---|
| [`Enrollment.tla`](../../specs/Enrollment.tla) | **the core**: pin machine, authority partition, attestation gate, pin-state fence, reserve / append / finalize, crash barrier, key namespace | 2 ordinary principals + root, epoch depth **5**, **5** keys, 6 rows, 1 crash | this file |
| [`EnrollmentRemote.tla`](../../specs/EnrollmentRemote.tla) | **the remote copy**: apply, defer, collide, operator resolution over the history of one subject | epoch depth 5, 5 keys; honest and one-divergent configurations; a liveness run | [`enrollment-remote.md`](enrollment-remote.md) |
| [`EnrollmentLedger.tla`](../../specs/EnrollmentLedger.tla) | **the refusal ledger and the retention sweep**: extends the core | 1 ordinary principal + root, epoch depth 4, 3 keys, 6 rows | [`enrollment-ledger.md`](enrollment-ledger.md) |
| [`EnrollmentRecord.tla`](../../specs/EnrollmentRecord.tla) | **the enrollment channel**: record machine, nonces, session binding, token ledger, credential ledger, local-first commit | owned by that module | [`enrollment-record.md`](enrollment-record.md) |

**What the split relies on:**

1. *Refusals and sweeps are not inputs to the pin machine.* `Verdict` and the
   key-namespace view read only `pinSt`, `pinEp`, `histKey`, `claim`, `enr`,
   `bKeys` and `attOK`. The ledger checks, with the refusal and the sweep in the
   graph, that neither changes one of these variables (`RefusalWritesOneRowOnly`,
   `SweepsChangePinNothing`). See
   [`enrollment-ledger.md`](enrollment-ledger.md#what-the-split-relies-on).
2. *The remote copy is a consumer of the home's finalized history.* The core
   checks that the home history is injective, dense and absorbing at retirement
   (`KeyHistoryInjective`, `NoPrincipalRepinsOwnKey`, `EpochStepsByOne`,
   `RetiredIsAbsorbing`). The remote module takes a stream with these properties as
   its input, for one subject, with a rotation as the first record and with only
   rotations, suspensions and retirements.
3. *Credentials are not state of the pin machine.* See the assumed interface.

The split leaves interleavings unchecked: no run has all four slices, and the
channel's credential operations run with one subject
([`enrollment-record.md`](enrollment-record.md#why-the-checked-configurations-split)).

**Bounds.** Each row is one completed run.
`make check-spec SPEC=<Configuration>` makes its record,
`build/tlc-evidence/<Configuration>.json`, and `make verify-evidence
RECORD=build/tlc-evidence/<Configuration>.json CLAIM_STATES=<n>` checks the count
([`specs/README.md`](../../specs/README.md#the-tlc-evidence-gate-specstlc-gatejson)).

| Configuration | Constants | Distinct states | Depth |
|---|---|---|---|
| `Enrollment` | A=2, E=5, K=5, O=6, C=1 | 582,606 | 28 |
| `EnrollmentLedger` | A=1, E=4, K=3, O=6, C=0 | 320,908 | 24 |
| `EnrollmentRemote` | E=5, K=5, honest | 15,022 | 26 |
| `EnrollmentRemoteDivergent` | E=5, K=5, one divergent record | 52,994 | 26 |
| `EnrollmentRemoteLiveness` | E=3, K=3, no symmetry | 6,308 | 16 |

These choices keep the state graph small:

- **Field-wise `TypeOK`.** It checks each field of `pend` and does not build the
  set of all records.
- **Enumerating only the candidates a cell can read.** The `retire`
  flag of a rotation, the key of a revocation and the publisher of the self route have
  fixed values.
- **Key symmetry.** Keys are only compared for equality, so `Keys` are model
  values under `SYMMETRY Permutations(Keys)`. TLC's symmetry reduction is **unsound
  for temporal properties**, so the liveness configurations run without it.
- **Observers out.** The credential ledger is in the channel, and the refusal rows
  and the sweep are in the ledger.
- **No stutter actions.** An action that only repeats the state (a Phase A drop,
  an exact replay) adds no distinct state.

## The assumed interface to the enrollment channel (`EnrollmentRecord.tla`)

Stated here and in [`enrollment-record.md`](enrollment-record.md) ("The assumed core
interface", clauses I1–I5), which is the channel's side of the same contract.
The mapping between the two is:

| Channel clause | This module |
|---|---|
| **I1 Pin store** (the channel writes the pin once, `none -> pinned`, at its local commit; the pin is **not usable** until the record is first `committed`) | On the path without a revocation before the commit, the channel's local-commit pin write corresponds to `EnrollClaim`: the subject owns the key and has **no usable pin**, so `Verdict` accepts no revision of it. The channel's `committed` corresponds to the finalization of `Genesis`: the first moment `pinEp` and `histKey` carry the subject. `CoreSuspend`, `CoreRetire` and `CoreRestore` correspond to the finalization of a revision with `op = revoke, retire = FALSE`, with `op = revoke, retire = TRUE`, and of an authority `rotate` of a suspended subject. The channel also lets a revocation reach a subject whose record is `committing`; this module has no revision of a subject before its genesis finalizes. |
| **I2 Credential revocation** | Not modelled here, see item 3 below. |
| **I3 Key namespace** (free, owned by a subject, owned by a foreign path, or reserved by a pending rotation; a restore inserts the key it rotates to) | `Owners(k)` over the four inserters. A restore's key is claimed at its **reservation** (`claim`, `source = 'reserved'`), earlier than in the channel. The channel's `ForeignClaim` abstracts the durable owners outside the channel, such as a broker key (`Attest`) or the root's history. `ForeignReserve` and `ForeignRelease` abstract the claim of a pending rotation and its discard. |
| **I4 Admission** (one dense order, `event_id` = ordinal, tombstone, the genesis a broker-sequenced event, other rows interleave) | `nextRow` is the producer cursor and maps to the channel's `nextOrd`: a reservation **forecasts** position `nextRow` and only a finalized tombstone (or, in the ledger, a permanent refusal) advances it, so a discarded reservation consumes nothing and the order stays dense. `RowsAreDense` is this module's statement of the channel's `o < nextOrd <=> tomb[o] # "none"`. `tRes` maps to `tomb`; `Genesis` is the broker-sequenced event; other rows are `Reserve`d revisions. The exact-replay half of the tombstone is not a state here (a replay writes nothing). |
| **I5 Fence** (judged at the request boundary and inside the commit step) | `FenceOK` inside `Verdict`, read by `Reserve`. The pin effect comes later, in `Finalize`. The channel's request-level guards are its own. |

Beyond the five clauses:

1. **Key namespace, step 1.** `EnrollClaim` is disabled for a taken key: a pin, a
   historical key, an attested broker key, the root's, **or a pending rotation's
   claim**. The channel models the refusal `key_already_enrolled` itself: it reads
   `kown[recKey[e]] = Free` and has the action `FailKey`. Each model checks key
   exclusivity in its own namespace (here `OneOwnerPerKey`).
2. **The genesis.** `Genesis` is the broker's genesis `identity.revision` of a
   subject whose enrollment committed. It needs an effective attestation
   (`GenesisRequiresEffectiveAttestation`) and uses the same
   reserve / append / finalize as any record. The channel checks the record-side
   order (commit, genesis through admission, finalization, the re-drive) and
   **assumes** this module's single-writer admission: one reservation at a time,
   and no new reservation after a crash until the barrier runs. The recovery steps
   differ. Here a barrier discard of an unlanded genesis keeps the claim `enr`, so
   `Genesis` can run again. In the channel `Redrive` starts the driver again, and
   the genesis is then admitted fresh or answered as a replay.
3. **Credential status is not modelled here.** `FenceOK` reads the route and the pin
   state only: it is the **pin-state** half of the transport fence. The channel
   checks that a suspended or retired subject has no live credential
   (`NoLiveCredentialUnlessPinned`), that a revoked credential never revives
   (`RevokedNeverRevives`), and that a credential is issued and a result is delivered
   only under the current pin (`FenceAtCommitStep`). No action in the four models
   presents a revoked credential.
4. **Not modelled here, owned by the channel:** the enrollment record states,
   nonces and session binding, the token ledger, host enrollment, credential
   issuance and re-issuance, the status poll and the failed re-drive of a retired
   subject.

## What the core models

- **One pin machine per subject** (`pinSt`, `pinEp`, `histKey`): `pinned`,
  `suspended` (revocation with `retire: false`), `retired` (absorbing). The
  history keeps `pin_history` rows only for key-bearing epochs (REFERENCE §17.7):
  a revocation advances the epoch and writes no key.
- **The precedence order of a revision** (`Verdict`, PROTOCOL §17.2): fence, Phase A
  (authority partition, predecessor key), Phase B (form, subject state, numeric
  rule, operation). Exact replay and the stream and sequence binding are not in it.
  `Reserve` needs `Verdict(c) = "accept"`; `Genesis` has its own guards.
- **The authority partition**: the root's own rotations use the self route, and the root
  is never revoked; ordinary principals are revised by themselves (self route, signed
  by the predecessor key) or by an authority (the root, or the broker under an
  effective attestation); the broker is not a subject — its pin is its
  attestation, which has no suspension and whose key is a namespace insert.
- **Reserve, append, finalize**. `Reserve` judges the fence and Phase B
  under the current state and commits the reservation, with the rotation's key
  **claim**. `Append` writes the record to the log. `Finalize` is one
  transaction: tombstone, pin or retirement effect, the entitlement the
  reservation recorded, the claim turned into the pin. `Crash` puts the index in
  doubt and `Rebuild` is the barrier: a landed reservation is finalized **from
  the recorded reservation**, an unlanded one is discarded and its claim released. A
  discard consumes nothing: the producer cursor advances only with a tombstone, and the
  reservation's position is a forecast (REFERENCE §9.2 steps 6–7).
- **The one namespace**. `key_ownership` is a view over four inserters: the
  pin histories, the enrollment claim, the broker's attested keys and a
  rotation's reservation. `Owners(k)` is the set of principals holding a key and
  `OneOwnerPerKey` says it is never larger than one.

## Requirement-to-evidence table (the scope matrix)

**Modeled** = actions and properties in a module of this slice. **Owner** names
the module that holds the evidence; rows outside this slice name their owner.

| Mechanism | Source | Owner | Evidence |
|---|---|---|---|
| Enrollment record machine, nonces, session binding, token accounting, host enrollment, credential re-issuance, status poll, lost-result recovery, failed re-drive of a retired subject | §17.2.1, §17.2.2, REFERENCE §17.7 | **`EnrollmentRecord`** | not carried here |
| Key namespace at enrollment step 1 (`key_already_enrolled` against a pin, a historical key, an attested broker key, the root, a pending rotation's claim) | §17.2.1 step 1 | **this module** (`EnrollClaim`) | `OneOwnerPerKey`; probes `M01`, `M02`, `M03` |
| Genesis through admission; crash points around it | §17.2.1 commit, REFERENCE §9.2 | **this module** (the admission side); `EnrollmentRecord` (the record side) | `Genesis`, `Append`, `Finalize`, `Rebuild`; `GenesisRequiresEffectiveAttestation`; probe `M11` |
| `identity.revision` pin machine: dense epochs, predecessor-key Phase A rule, home fence, suspension and authority restore, absorbing retirement, the closed form | §17.2 | **this module** (pin, epochs, restore, retirement) and **`EnrollmentLedger`** (the Phase B refusals) | `EpochStepsByOne`, `RetiredIsAbsorbing`, `SuspendedExitsAreAuthoritySigned`, `PinShape`, `RootNeverSuspendedOrRetired`; probes `M04` to `M09`; a ledger trap for each permanent cell (`R01` to `R08`) |
| The transport fence | REFERENCE §3.5, §7.3 | pin-state half, at the reservation, **this module**; write-freedom of a refusal **`EnrollmentLedger`**; revocation of the credentials **`EnrollmentRecord`** | `FenceHeldAtReservation`; ledger `FencedRequestsWriteNothing`, probe `M20`; assumed interface item 3 |
| Reserve → append → finalize: the decision durable before the append, the entitlement effect, the pin effect with the tombstone, the claim, the crash barrier finalizing from the reservation or discarding | REFERENCE §9.2 steps 6–7, §9.3 | **this module** | `LoggedHasDecision`, `ClaimIsReservationKey`, `PendIsFresh`, `PinEffectAtomicWithTombstone`, `PinsComeFromLoggedRecords`, `EntitlementFromReservation`, `RetirementRetiresStreams`; probes `M12` to `M19` |
| The one key namespace across local principals, attested broker keys, the root and applied copies | REFERENCE §9.3, §14.2 | local paths **this module**; applied copy **`EnrollmentRemote`** | `OneOwnerPerKey`, `KeyHistoryInjective`, `NoPrincipalRepinsOwnKey`, `HistoryIsAppendOnly`; remote `CopyKeysHaveOneOwner` |
| A transient claim defers, a durable owner stops until the operator resolution (its audit details are not modelled); a copy never pins a key twice | REFERENCE §14.2 | **`EnrollmentRemote`** | see [`enrollment-remote.md`](enrollment-remote.md) |
| Effective attestation gating genesis; activation and revocation | §17.2.3 | **this module** (a boolean gate plus the key insert) | `GenesisRequiresEffectiveAttestation`, `ReserveUsesAuthority`; probes `M10`, `M11` |
| Federation of revisions: transport order vs origin semantic validity | §14 | transport order **`FederationReplication`**; validity **`EnrollmentRemote`** | see [`enrollment-remote.md`](enrollment-remote.md) |
| Off-host preflight, relay refusal | §17.2.1 | **not modelled** | conformance §9 transcripts |
| A domain that has not yet received a revision holds an event it cannot verify | §17.2 | **not modelled** | — |
| Attestation freshness, effective-attestation selection | §17.2.1, §17.2.3 | **abstracted**: `attOK` is a nondeterministic boolean | conformance §9 transcripts |
| `clock_skew`, `challenge_expired`, broker rekey and root-chain advancement during an exchange | §17.2.1, §17.2.3 | **not modelled** | conformance §9 transcripts |
| `enrollment.decision` content, `principal.grants`, delegation | §3.1, §17.2.1, §17.2.3 | **abstracted**: authorization policy is not state-machine safety | event-schema fixtures |
| Wire shapes, closed key sets, signature profiles, the store-realizable pin snapshot | §17.2.1, §17.2.4, §19; conformance §9 | **out of scope** | `tools/validate_fixtures.py`, `make check-signatures` |

Some claims of the trust model have a property with another name, hold by
construction, or are checked in part:

| Claim | Where it is checked |
|---|---|
| `EpochsDense`, `AtMostOneRevisionPerEpoch` | `EpochStepsByOne`, `PinShape`, `HistoryIsAppendOnly` |
| `PinFollowsHomeLogOrder` | no single property: the order results from `Reserve`, `Append` and `Finalize` with one reservation at a time; for the copy, `CopyIsHomePrefix` |
| `LoserConsumesOneSequence`, `RevocationFormClosed` | `EnrollmentLedger` |
| `OnlyHomeAdmits` | structural: the remote module has no admission action (`CopyNeverAdmits`); every subject here is a home subject |
| `SigningKeyPinnedAtAcceptance` | in part: `ReservationJudgedAtFrontier` checks that the reserved epoch is the successor of the pin's epoch until the finalization. The signature and the signer's key are not modelled |
| `SuspendedRefusesAtTransport`, `RevocationPrecedence` | pin-state half: `FenceHeldAtReservation`, `FencedRequestsWriteNothing`, and probe `M07`. The flag on events that were accepted before the revocation is not modelled |
| `RetirementRevokesCredentialsAndStreams`, `NoEffectOverRevokedCredential`, `OneLiveCredentialPerPair`, `SweepsIgnoreCredentials` | streams: `RetirementRetiresStreams`; credentials: **`EnrollmentRecord`** (`NoLiveCredentialUnlessPinned`, `OneLiveCredentialPerPair`). An operation with a revoked credential is not modelled, and the sweep in `EnrollmentLedger` has no credentials |
| `BrokerHasNoSuspendedState`, `RootOnlyPinned` | `RootNeverSuspendedOrRetired`; the broker is not a subject, so it has no pin state by construction |
| `HonestSourceConverges`, `ResolutionAdvancesPastOneRecord`, `ClaimDefersNeverCollides`, `CollisionStopsSource`, `RemoteConvergesToHomePinUnlessStopped` | `EnrollmentRemote`, in the form that the governing text supports. It checks that the copy agrees with the home's prefix, not that the copy converges (see [`enrollment-remote.md`](enrollment-remote.md)) |

**Phase A refusals are candidates, not states.** A drop writes nothing, so it
cannot appear in a state graph. The mutation table covers selected cells: `M07`,
`M08`, `M10` and, for the fence in the ledger configuration, `M20`.

## Properties of the core

| Kind | Property | Claim |
|---|---|---|
| Invariant | `TypeOK` | closed vocabulary |
| Invariant | `OneOwnerPerKey` | every key has at most one owner across the four inserters |
| Invariant | `KeyHistoryInjective`, `NoPrincipalRepinsOwnKey` | no key appears twice in any history held; a principal never re-pins its own key |
| Invariant | `ClaimIsReservationKey` | the claim is the key of the reserved rotation, and empty when no rotation is reserved |
| Invariant | `PinShape` | the frontier carries the key of a pinned subject and none at a suspension or retirement; nothing sits above it; any history starts at epoch 1 |
| Invariant | `RootNeverSuspendedOrRetired` | the root's state is always `pinned`, which is also the initial value before it has a pin |
| Invariant | `FenceHeldAtReservation` | no reservation exists for a self-route request of a suspended or retired subject |
| Invariant | `ReservationJudgedAtFrontier` | the reserved epoch is the successor of the pin's epoch |
| Invariant | `LoggedHasDecision` | every record in the log has its decision durable beside it (the reservation or the tombstone) |
| Invariant | `PendIsFresh` | a reservation is at the cursor's position, which has no tombstone; every tombstone is below the cursor; every record in the log is below the cursor or is the reservation |
| Invariant | `RowsAreDense` | the cursor has consumed exactly the tombstones written (`o < nextRow <=> tRes[o] # "none"`): a discard burns no position |
| Action | `CursorAdvancesWithTombstone` | the cursor changes in the steps that write a tombstone, and in no other |
| Invariant | `RetirementRetiresStreams` | a retired subject has no live stream; only a retirement retires one |
| Action | `EpochStepsByOne` | a step that changes a pin's epoch increases it by exactly one |
| Action | `RetiredIsAbsorbing` | a retired pin and its history never change |
| Action | `SuspendedExitsAreAuthoritySigned` | a suspended subject returns to `pinned` only by a reservation on the authority route |
| Action | `HistoryIsAppendOnly` | a pinned history row is never rewritten or deleted |
| Action | `PinEffectAtomicWithTombstone` | the pin changes in the step that turns a reservation into a tombstone, and in no other |
| Action | `PinsComeFromLoggedRecords` | the finalization turns only a record that reached the log |
| Action | `EntitlementFromReservation` | the entitlement written is the one the reservation recorded, not the membership at finalization |
| Action | `GenesisRequiresEffectiveAttestation` | a genesis is reserved only under an effective attestation |
| Action | `ReserveUsesAuthority` | a reservation on the authority route, except a genesis, has an ordinary subject and a publisher with authority over it |
| Action | `RetireByAuthorityOnly` | a retirement is reserved only on the authority route |

## Mutation table

Each row is a probe of `tools/tla/probe_runner.py`, defined in
`tools/tla/probes/Enrollment.json`: one or more edits remove or change guards or effects of
`Enrollment.tla` in a scratch copy, only the property it names is kept in the configuration, and the run
is `-workers 1`. A row passes only if TLC ends in a violation naming exactly that
property; a surviving mutation fails. The records are
`build/tlc-evidence/probes/<Module>/<id>.json` (`make check-probes` writes them).
These rows run at the core's full constants (A=2, E=5, K=5, O=6, C=1); `M20` runs in the
ledger configuration ([`enrollment-ledger.md`](enrollment-ledger.md#mutation-table)). Trace lengths
count states, including the initial state; `shortest` means a safety counterexample
found by a single worker, which is a BFS minimum.

| Probe | Mutation | Property it breaks | Trace length | Basis |
|---|---|---|---|---|
| Enrollment `M01` | `KeyTaken`: a rotation's key claim is left out of the namespace view | `OneOwnerPerKey` | 8 | shortest |
| Enrollment `M02` | `EnrollClaim`: step 1 of an enrollment does not see a pending rotation's claim | `OneOwnerPerKey` | 8 | shortest |
| Enrollment `M03` | `Attest`: an attestation names a broker key without consulting the namespace | `OneOwnerPerKey` | 3 | shortest |
| Enrollment `M04` | `Verdict`: Phase B refuses only keys other principals hold, not the subject's own | `NoPrincipalRepinsOwnKey` | 9 | shortest |
| Enrollment `M05` | `Verdict`: remove the epoch-gap cell | `EpochStepsByOne` | 9 | shortest |
| Enrollment `M06` | `Verdict`: remove the `actor_retired` cell | `RetiredIsAbsorbing` | 12 | shortest |
| Enrollment `M07` | `Verdict`, `PredecessorKey`: no fence, and the verifier is the key of the greatest key-bearing epoch below the candidate's epoch, so a suspended subject restores itself | `SuspendedExitsAreAuthoritySigned` | 12 | shortest |
| Enrollment `M08` | `Verdict`: remove the root's revocation refusal | `RootNeverSuspendedOrRetired` | 9 | shortest |
| Enrollment `M09` | `Verdict`: remove `retire_not_authorized` (a self-signed retirement) | `RetireByAuthorityOnly` | 7 | shortest |
| Enrollment `M10` | `AuthorityHolds`: every publisher holds authority over every ordinary subject | `ReserveUsesAuthority` | 8 | shortest |
| Enrollment `M11` | `Genesis`: admit a genesis without an effective attestation | `GenesisRequiresEffectiveAttestation` | 3 | shortest |
| Enrollment `M12` | `Rebuild`: the restart barrier discards a reservation whose record landed | `LoggedHasDecision` | 7 | shortest |
| Enrollment `M13` | `Rebuild`: the barrier's discard does not release the key claim | `ClaimIsReservationKey` | 9 | shortest |
| Enrollment `M14` | `Finalize`: finalize a reservation whose record is not in the log | `PinsComeFromLoggedRecords` | 5 | shortest |
| Enrollment `M15` | `FinalizeEffects`: the finalization re-resolves the entitlement under the current membership | `EntitlementFromReservation` | 7 | shortest |
| Enrollment `M16` | `FinalizeEffects`: the finalization writes the tombstone but not the pin epoch | `PinEffectAtomicWithTombstone` | 6 | shortest |
| Enrollment `M17` | `FinalizeEffects`: the retirement effect does not retire the subject's streams | `RetirementRetiresStreams` | 9 | shortest |
| Enrollment `M18` | `Rebuild`: the branch for a reservation that did not land, or for no reservation, advances the cursor | `CursorAdvancesWithTombstone` | 3 | shortest |
| Enrollment `M19` | `Reserve`: the reservation advances the producer cursor before any tombstone exists | `RowsAreDense` | 7 | shortest |

## Reachability table

Each row is a trap: the scenario's negation is added as an invariant at the **full**
constants (A=2, E=5, K=5, O=6, C=1), and the run must end in a counterexample, which
is the witness that the scenario is reachable.

| Probe | Scenario reached | Trace length | Fixture(s) it stands for |
|---|---|---|---|
| Enrollment `R01` | A subject reaches epoch 5 | 18 | `identity-revision-restore-reissue-then-self-rotation` |
| Enrollment `R02` | One subject has pinned at least three distinct keys | 12 | — |
| Enrollment `R03` | A subject was pinned again after a suspension (a key-less epoch between key-bearing ones) | 12 | `identity-revision-restore-then-reissue` |
| Enrollment `R04` | A subject pinned at epoch 5 after a suspension, with at least three distinct keys in its history | 18 | `identity-revision-restore-reissue-then-self-rotation` |
| Enrollment `R05` | A subject retired and its streams retired with it | 9 | `identity-revision-retire-absorbing`, `identity-revision-suspended-then-retired` |

The central actions `Reserve`, `EnrollClaim`, `Genesis`, `Append`, `Finalize`,
`Attest`, `RevokeAttestation`, `MemberChange`, `Crash` and `Rebuild` are declared
in `specs/tlc-gate.json` as required for `Enrollment`; the gate fails the run if
any never fires.

## What is not claimed

- No liveness property is stated for the core: it has no fairness assumption to
  state one under. The remote copy's termination obligations are in
  `EnrollmentRemoteLiveness`, and they are flag-clearing guarantees: a deferred
  head is **not** claimed to be consumed (see `enrollment-remote.md`).
- The core does not model the enrollment channel, credentials, signatures or
  clocks (assumed interface; matrix rows above).
- No bound or coverage is claimed for a single model that holds all four slices.

## Reproduce

```bash
make check-spec SPEC=Enrollment                 # the core, gated
make verify-evidence RECORD=build/tlc-evidence/Enrollment.json CLAIM_STATES=582606
make check-probes PROBES=tools/tla/probes/Enrollment.json ONLY=M01   # one probe
make check-probes                                                      # every probe file
```

<!-- prose-internal: wording only; no rule, action, invariant or bound changes -->

# Model: Remote copy — apply, defer, collide, resolve

> **Spec:** `specs/EnrollmentRemote.tla` formalises the federation finalizer's
> handling of a replicated `identity.revision`: the effect and the replication
> cursor in one transaction, a **deferral** on a transiently claimed key, a
> **stop** (`key_collision`, cursor unadvanced) on a durably owned key, and the
> operator resolution that advances past exactly one record, over the history of
> one subject. Update the spec whenever this document's rules or
> evidence tables change, and vice versa (consolidated pair; see
> [`specs/README.md`](../../specs/README.md)).

This is the prose partner of
[`specs/EnrollmentRemote.tla`](../../specs/EnrollmentRemote.tla) and of its two
configuration wrappers `EnrollmentRemoteDivergent` and
`EnrollmentRemoteLiveness`. It
is one of four modules of the trust-model split described in
[`enrollment.md`](enrollment.md) (the seam, the bounds and the requirement-to-
evidence table live there). It models
[`PROTOCOL.md` §14.2, §14.5–§14.6, §17.2](../protocol/PROTOCOL.md),
[`REFERENCE.md` §9.2 step 6, §9.3, §14.2](../reference/REFERENCE.md).

## What it models

The federation finalizer consumes the home domain's records for **one subject**
in the home log's order. Each record is a rotation to a key, a suspension, or a
retirement. For the head record:

| Head | Finalizer step | Effect |
|---|---|---|
| a rotation, key free everywhere the remote holds | `Apply` | the copy's `remHist` gains the key, `remSt = pinned`, the cursor advances — one transaction |
| a suspension / a retirement | `Apply` | `remSt` becomes `suspended` / `retired`, the cursor advances |
| a rotation whose key a **pending local rotation at the remote has only claimed** (`remRes`, `source = 'reserved'`) | `Defer` | the `deferred` flag is set; the record stays at the head, and the copy, the cursor and the stop do not change |
| a rotation whose key **another principal at the remote durably owns** (`remOwned`) or **the copy's own history holds** (`remHist`) | `Collide` | the source is stopped, cursor unadvanced; the diagnostic names the owner (`other` or `self`) |
| a stopped source | `Resolve` | the operator resolution: the record is *collided-not-applied*, the copy is `suspended` at that epoch with no key, the cursor advances **past that one record**, the stop clears. The operator identity and the required audit note are not modelled |

A key at the remote is held by the copy's own history, by another principal's
durable history, or claimed transiently by a pending local rotation. The
remote's local principals are abstracted to `remOwned` and `remRes`:
`LocalClaim` claims a key not held, `LocalFinalize` turns the claim into a
durable owner, `LocalDiscard` is the barrier discarding a reservation whose
record never landed.

## The assumed interface from the core (`Enrollment.tla`)

The stream is the home's finalized history of **one subject**: one record per epoch,
in order. The first record is a rotation, and every record is a rotation, a
suspension or a retirement. An **honest** home emits only what the core admits: every
rotation key is new to the stream (`KeyHistoryInjective`, `NoPrincipalRepinsOwnKey`),
epochs are dense (`EpochStepsByOne`), a retirement is the last record
(`RetiredIsAbsorbing`). `MaxDivergent = 1` lets the source emit **one** record an
honest home never makes: a rotation back to a key its own earlier records
introduced (REFERENCE §14.2: "a divergence of the source from the home order the
copy has applied"). Nothing else a home might emit is modelled.

## Properties, and the text each one states

Three claims have a short form that the governing text does not support. For each
one, the table gives the short form, the text, and the property that the model checks.

| Short form | Governing text | Property here |
|---|---|---|
| `HonestSourceConverges` ("with an honest source the copy never collides") | REFERENCE §14.2 and PROTOCOL §17.2: a rotation whose key a history **that domain** holds binds to **another** principal — "two home domains having introduced the same key independently" — is refused `key_collision`. An honest home cannot see the remote's keys, so it can hit this. Conformance `identity-revision-cross-home-duplicate-key-halts-source`. | **Not checked, because it is false against the text.** The model checks `OwnHistoryCollisionNeedsDivergentSource` (an own-history collision implies a divergent source; a cross-home collision does not) and `CopyIsHomePrefix` (every applied epoch is the home's record at that epoch). PROTOCOL §17.2 states pin agreement for a domain that applied every record up to the home's epoch, with the same exception. |
| `ResolutionAdvancesPastOneRecord` as a state invariant | REFERENCE §14.2: the resolution is one transaction that "sets the subject's `pin_store` copy to `state = 'suspended'` at the record's `key_epoch` with no current key, advances the cursor **past that one record**, and clears `stopped_reason`"; the origin must then "rotate the principal to a fresh key or retire it". | An **action** property: the step that clears a stop advances the cursor by exactly one, leaves the copy `suspended` with no key at that epoch and records the epoch as skipped. The condition holds for the resolution step only: the next honest record can pin the copy again. |
| `ClaimDefersNeverCollides` as the state invariant `remRes # NoKey => ~stopped` | REFERENCE §9.2 step 6, §9.3, §14.2: "A transient claim never sends an operator to `resolve` a collision that would have cleared itself"; a claim that **became a pin** is then the collision, a discarded one lets the record apply. | An **action** property: the step that stops the source never names the key a pending local rotation has only claimed. A claim that finalized is a durable owner, and stopping on it is correct. Probe `M01` stops on a claim and breaks the property; `R03` reaches a deferral. |

The guards read the **head record's key** (`HeadKey`, the record at `cur + 1`):
`Defer` fires only when
`HeadKey = remRes`, `Collide` only when `HeadKey \in Held` and it is not the
claim.

| Kind | Property | Claim |
|---|---|---|
| Invariant | `CopyKeysHaveOneOwner` | the copy's history is injective and shares no key with another principal's durable history or a live claim |
| Invariant | `CopyIsHomePrefix` | every applied epoch is the home's record at that epoch, except epochs an operator resolved |
| Invariant | `CursorBoundsCopy` | nothing is applied past the cursor; a resolved epoch holds no key |
| Invariant | `RetiredCopyIsLast` | when the copy is retired, the source has no record after the cursor |
| Invariant | `StopNamesOwner`, `StoppedKeyIsHeld` | a stop names the head's key and the owner the namespace binds it to (`other` or `self`) |
| Invariant | `OwnHistoryCollisionNeedsDivergentSource` | a stop naming the subject itself means the source diverged |
| Action | `EffectWithCursor` | the copy changes in the step that advances the cursor, and in no other |
| Action | `CursorStepsByOne` | a step that changes the cursor increases it by one |
| Action | `DeferCommitsNothing` | a step that sets `deferred` leaves the cursor and the copy's history unchanged and ends without a stop |
| Action | `ClaimDefersNeverCollides` | the stop step never names a transiently claimed key |
| Action | `StopLeavesCursor` | a stop leaves the cursor and the copy's history unchanged |
| Action | `StoppedAppliesNothing` | while the source is stopped, the cursor moves only in a step that clears the stop, and by one record |
| Action | `ResolutionAdvancesPastOneRecord` | the step that clears a stop advances the cursor by one, suspends the copy with no key at that epoch and records the epoch as skipped |
| Action | `RetiredCopyAbsorbing` | a retired copy stays retired and its cursor does not move |
| Action | `CopyNeverAdmits` | the copy's history changes only in a step that consumes the head record or clears a stop |
| Liveness | `DeferredEventuallyResolves` | the deferral **flag** clears. **Not** a claim that the deferred record is consumed |
| Liveness | `StoppedSourceResumes` | a stop is eventually cleared |

The liveness properties hold **under weak fairness** of `Apply`, `Collide`, `Resolve`
and `LocalFinalize \/ LocalDiscard` (the barrier and the finalization bound a
reservation, REFERENCE §9.2). `Defer` has no fairness. The probes `M08` and `M09`
remove one assumption each and break the corresponding property.

**What is not claimed: that a deferred head is consumed.** The barrier bounds each
reservation, not their number. The model permits a local principal to claim the
head's key again after every discard, so the head can stay at the cursor for ever
while the flag keeps clearing. The model does not assume that such claims end. The
last mutation row (`M10`, no edit) checks `DeferredHeadConsumed`
(`(deferred /\ cur = 0) ~> (cur > 0)`) under `FairSpec` and ends in a temporal
counterexample.

## Bounds

| Configuration | Constants | Distinct states | Depth |
|---|---|---|---|
| `EnrollmentRemote` (honest source) | E=5, K=5, `MaxDivergent = 0`, symmetry | 15,022 | 26 |
| `EnrollmentRemoteDivergent` | E=5, K=5, `MaxDivergent = 1`, symmetry | 52,994 | 26 |
| `EnrollmentRemoteLiveness` | E=3, K=3, `MaxDivergent = 1`, **no symmetry**, `FairSpec` | 6,308 | 16 |

Safety runs use `SYMMETRY Permutations(Keys)` (keys are only compared for
equality). TLC's symmetry reduction is unsound for temporal properties, so the
liveness run has none and smaller constants.

## Mutation table

Probes of `tools/tla/probes/EnrollmentRemote.json`, run by `tools/tla/probe_runner.py`
at the configuration named in each row (honest E=5, K=5; divergent E=5, K=5;
liveness E=3, K=3), `-workers 1`; each keeps only the property it names. The three
liveness rows end in a temporal-property violation, which TLC reports without
naming the property. Their trace is a lasso that a single worker does not make
minimal, and its length can change from run to run, so the table gives none.

| Probe | Mutation | Property it breaks | Trace length | Basis |
|---|---|---|---|---|
| EnrollmentRemote `M01` | `Collide`: the finalizer stops the source on a key a pending local rotation has only claimed | `ClaimDefersNeverCollides` | 4 | shortest |
| EnrollmentRemote `M02` | `Apply`: the copy applies a rotation to a key another principal at the remote durably owns | `CopyKeysHaveOneOwner` | 5 | shortest |
| EnrollmentRemote `M03` | `Apply`: the copy applies a rotation back to a key its own history holds (divergent source) | `CopyKeysHaveOneOwner` | 5 | shortest |
| EnrollmentRemote `M04` | `Apply`: the effect is written without advancing the cursor | `EffectWithCursor` | 3 | shortest |
| EnrollmentRemote `M05` | `Collide`: a stop advances the cursor past the colliding record | `StopLeavesCursor` | 5 | shortest |
| EnrollmentRemote `M06` | `Defer`: a deferral advances the cursor | `DeferCommitsNothing` | 4 | shortest |
| EnrollmentRemote `M07` | `Resolve`: the operator resolution advances past two records (divergent source) | `ResolutionAdvancesPastOneRecord` | 7 | shortest |
| EnrollmentRemote `M08` | `Fairness`: no assumption that a pending local reservation resolves (liveness) | `DeferredEventuallyResolves` | — | not a minimum |
| EnrollmentRemote `M09` | `Fairness`: no assumption that the operator resolves a stop (liveness) | `StoppedSourceResumes` | — | not a minimum |
| EnrollmentRemote `M10` | **Limit witness, no edit:** a deferred head is not consumed under the stated fairness (liveness) | `DeferredHeadConsumed` | — | not a minimum |

## Reachability table

Trap probes at E=5, K=5 (the own-history case at `MaxDivergent = 1`).

| Probe | Scenario reached | Trace length | Fixture(s) it stands for |
|---|---|---|---|
| EnrollmentRemote `R01` | The source is stopped on a key another principal at the remote durably owns (honest source) | 5 | `identity-revision-cross-home-duplicate-key-halts-source` |
| EnrollmentRemote `R02` | The source is stopped on a key the copy's own history holds (divergent source) | 5 | `identity-revision-remote-apply-rejects-own-historical-key` |
| EnrollmentRemote `R03` | A record is deferred on a transient claim | 4 | `identity-revision-remote-apply-defers-on-reserved-claim` |
| EnrollmentRemote `R04` | The copy is pinned after an operator resolution | 8 | `identity-revision-cross-home-duplicate-key-resolved` |
| EnrollmentRemote `R05` | The copy reaches epoch 5 with at least three distinct keys in its history | 11 | `identity-revision-remote-applies-home-order` |

## Reproduce

```bash
make check-spec SPEC=EnrollmentRemote
make check-spec SPEC=EnrollmentRemoteDivergent
make check-spec SPEC=EnrollmentRemoteLiveness
make check-probes PROBES=tools/tla/probes/EnrollmentRemote.json
make verify-evidence RECORD=build/tlc-evidence/EnrollmentRemote.json CLAIM_STATES=15022
```

<!-- prose-internal: wording only; no rule, action, invariant or bound changes -->

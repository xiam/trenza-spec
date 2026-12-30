# Model: Refusal ledger and retention sweep (extends the core)

> **Spec:** `specs/EnrollmentLedger.tla` formalises the permanent refusals of
> Phase B — one rejected tombstone, one sequence consumed, no pin or key effect —
> the fence's write-freedom, the closed revocation form, and the retention sweep
> that carries no fence, checked with the core's own `Verdict`. Update the spec
> whenever this document's rules or evidence tables change, and vice versa
> (consolidated pair; see [`specs/README.md`](../../specs/README.md)).

This is the prose partner of
[`specs/EnrollmentLedger.tla`](../../specs/EnrollmentLedger.tla), which **extends**
[`specs/Enrollment.tla`](../../specs/Enrollment.tla): the core's
properties are re-checked with the ledger's actions in the graph, at smaller
constants and without a crash or a rebuild (`MaxCrash = 0`). The seam, the bounds and
the requirement-to-evidence table are in [`enrollment.md`](enrollment.md). It models
[`PROTOCOL.md` §17.2](../protocol/PROTOCOL.md) and
[`REFERENCE.md` §3.3, §3.5, §9.2 steps 5–6](../reference/REFERENCE.md).

## What it adds

- **`RevisionReject`**: a candidate whose `Verdict` is a permanent cell writes one
  rejected tombstone on the next row and consumes one sequence. Its six cells
  are `actor_retired`, `identity_revision_stale_epoch`, `identity_conflict`,
  `identity_epoch_gap`, `retire_not_authorized` and `key_already_enrolled`.
- **`RevisionBadForm`**: the same with the closed form violated (`formOk = FALSE`).
  Its two cells are `revocation_form_invalid` for a revocation and
  `identity_revision_form_invalid` for a rotation. The protocol gives the first code
  also to a rotation with `retire`; this case is not modelled.
- **`SweepExpire`**: the retention sweep expires a live stream. A sweep is not a
  request and carries no fence, so it also expires a live stream of a suspended
  subject. A retired subject has no live stream.
- A refusal is an admission on the single writer, so it never interleaves with a pending reservation (`pend.row = NoOrd`).
- `lastCell` records the cell of the last refusal, so each cell has a
  reachability trap; `rejFenced` records that a refusal was written for a request
  the fence stops.

A **Phase A** refusal (the fence, an authority failure, a signature failure)
writes nothing, so it is not an action here either; the fence's write-freedom is
`FencedRequestsWriteNothing` and its mutation.

## What the split relies on

`Verdict` and the key-namespace view read only the pin, the histories, the claim,
the enrollment claim, the broker keys and the attestation. They never read the
tombstone vector, the cursor, the stream state, `lastCell` or `rejFenced`. The
refusal and the sweep write only those. `RefusalWritesOneRowOnly` and
`SweepsChangePinNothing` check, over the ledger's own graph, that a refusal step and
a sweep step leave every variable that the verdict reads unchanged.

A ledger behaviour maps to a core behaviour only as a projection: it drops the
refusal and sweep steps, renumbers the rows and ignores the expired stream state.
No run checks this projection.

## Properties

The ledger checks every invariant and action property of the core
(see [`enrollment.md`](enrollment.md)) plus:

| Kind | Property | Claim |
|---|---|---|
| Invariant | `LedgerTypeOK` | the core's `TypeOK`, `lastCell` and `rejFenced` |
| Invariant | `FencedRequestsWriteNothing` | no permanent refusal was written for a request the fence stops (the fence is the first cell; its refusal writes nothing) |
| Invariant | `LoserConsumesOneSequence` | every rejected tombstone sits below the producer cursor on a row that is not a record in the log |
| Action | `RefusalWritesOneRowOnly` | the step that writes a rejected tombstone advances the cursor by one, writes only that row, and changes no pin, history, claim, enrollment claim, broker key, attestation, reservation, log, stream, membership or entitlement |
| Action | `SweepsChangePinNothing` | a sweep changes no pin, history, claim, enrollment claim, broker key, attestation, reservation, log, row or cursor |

## Bounds

| Configuration | Constants | Distinct states | Depth |
|---|---|---|---|
| `EnrollmentLedger` | A=1 (plus the root), E=4, K=3, O=6, C=0, symmetry | 320,908 | 24 |

One ordinary principal and the root: the root is a possible second owner of a key.
Epoch depth 4 covers suspend, restore, then one more revocation. Three keys: the
attestation and the enrollment take two, so a rotation needs a third. Six rows leave
room for refusals between records.

## Mutation table

Probes of `tools/tla/probes/EnrollmentLedger.json` (and, for the fence, of
`Enrollment.json` run in the ledger configuration), at the ledger's constants
(A=1, E=4, K=3, O=6), `-workers 1`; each keeps only the property it names.

| Probe | Mutation | Property it breaks | Trace length | Basis |
|---|---|---|---|---|
| Enrollment `M20` | `Verdict` (core module, ledger configuration): the transport fence is removed, so a fenced request reaches Phase B and is refused with a row | `FencedRequestsWriteNothing` | 10 | shortest |
| EnrollmentLedger `M01` | `RevisionReject`: a permanent refusal does not advance the producer cursor | `RefusalWritesOneRowOnly` | 7 | shortest |
| EnrollmentLedger `M02` | `RevisionReject`: a permanent refusal also releases an in-flight enrollment's key claim | `RefusalWritesOneRowOnly` | 8 | shortest |
| EnrollmentLedger `M03` | `SweepExpire`: the retention sweep also suspends the subject's pin | `SweepsChangePinNothing` | 2 | shortest |

## Reachability table

One trap probe per permanent cell at the ledger's constants.

| Probe | Scenario reached | Trace length | Fixture(s) it stands for |
|---|---|---|---|
| EnrollmentLedger `R01` | A permanent refusal lands on `identity_revision_stale_epoch` | 10 | `identity-revision-stale-after-successor` |
| EnrollmentLedger `R02` | A permanent refusal lands on `identity_conflict` | 7 | `identity-revision-authority-after-self-conflict`, `identity-revision-self-after-authority-conflict`, `identity-revision-authority-after-authority-conflict`, `identity-revision-root-rotation-equal-epoch-conflict` |
| EnrollmentLedger `R03` | A permanent refusal lands on `identity_epoch_gap` | 7 | `identity-revision-authority-epoch-gap` |
| EnrollmentLedger `R04` | A permanent refusal lands on `key_already_enrolled` | 7 | `identity-revision-rotation-to-own-historical-key`, `identity-revision-rotation-to-another-principals-key`, `identity-revision-root-rotation-to-used-key` |
| EnrollmentLedger `R05` | A permanent refusal lands on `actor_retired` | 10 | `identity-revision-retired-authority-restore-refused` |
| EnrollmentLedger `R06` | A permanent refusal lands on `retire_not_authorized` | 7 | `identity-revision-retire-self-refused` |
| EnrollmentLedger `R07` | A permanent refusal lands on `revocation_form_invalid` | 7 | `event-schema-identity-revision-revocation-missing-retire` |
| EnrollmentLedger `R08` | A permanent refusal lands on `identity_revision_form_invalid` | 7 | `event-schema-identity-revision-unknown-member`, `event-schema-identity-revision-revoked-false` |

## Reproduce

```bash
make check-spec SPEC=EnrollmentLedger
make check-probes PROBES=tools/tla/probes/EnrollmentLedger.json
make verify-evidence RECORD=build/tlc-evidence/EnrollmentLedger.json CLAIM_STATES=320908
```

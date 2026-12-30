# Model: Export retention — trim, announce, accept the gap

> **Spec:** `specs/ExportRetention.tla` formalises the export retention control plane
> of REFERENCE.md §14.6: the exporting sweep's delete eligibility and publish before
> delete (rules E and T), the receiver's verified progress floor, hole coverage by
> trim evidence of the current stream incarnation, and the audited acceptance that
> skips no retained record and rewinds no cursor. Update the spec whenever this
> document's rules or evidence tables change, and vice versa (consolidated pair; see
> [`specs/README.md`](../../specs/README.md)).

This is the prose partner of
[`specs/ExportRetention.tla`](../../specs/ExportRetention.tla). It models
[`REFERENCE.md` §13.1, §14.2, §14.6](../reference/REFERENCE.md) and
[`PROTOCOL.md` §14.2, §14.5](../protocol/PROTOCOL.md). The rule letters are those of
REFERENCE.md §14.6. It assumes the replication model
[`federation-replication.md`](federation-replication.md) — origin facts, the
loop check and the §14.2 export fence of a single record — and does not restate
it: here a record's identity is its fixed origin coordinates, and the question is
what happens when the exporter deletes it.

## Why a module of its own

`FederationReplication` abstracts clocks and treats the export stream as append-only;
its evidence says nothing about deletion. Retention adds three actors that interleave
freely — the exporter's sweep and emitter, the receiver's sourcing and control reader,
and the operator — and two namespaces that must not mix: export positions, which are
an incarnation's own numbers, and origin coordinates `(origin_domain, origin_seq)`,
which are global. A model of its own keeps that state small enough to enumerate.

## What it models

One exporter, one receiver, two origins (`A`, `B`), three export positions per
incarnation and two incarnations. Each position holds a **fixed** origin record
`Map[inc][p]`. Incarnation 1 is `A1, B1(pin), A2` — interleaved origins with a
**permanent record** between two bodies.

**Two permanent kinds, one permanent record.** Rule E makes
two kinds permanent for the life of the incarnation: an exported
`identity.revision` (the pin chain, `pin`) and an exported `authority.attestation`
in every form (`att`). The model names both in `PermanentKinds`. The only guard
that reads a record's kind is `Eligible`, and it treats the two kinds alike. The map
has only a `pin`, `B1` at position 2, and no `att` record. Incarnation 2 is `B2, A1, A2`: a
recreated stream that reuses every position. Positions 1 and 2 have different origin
records than in incarnation 1; position 3 has `A2` in both. This fixed map models the reuse
of positions only: a real recreation exports every durable row again, the pin included.

| Step | Actor | Rule | Effect |
|---|---|---|---|
| `Export` | emitter | §14.2 | the next position is published; its row is still `pending` |
| `Mark(p)` | emitter | §14.2 | the row is marked `exported` (the crash fence: the two steps are apart) |
| `Expire(p)`, `Age(p)` | clock | E | `p`'s class expires; then a further `peer_gap_horizon` passes |
| `Sweep(f, t)` | sweep | E, T | one trim intent over a run of delete-eligible positions |
| `EmitControl` | emitter | T, C | the intent's signed trim reaches the permanent control stream; a second emission is disabled |
| `DeleteOne` | sweep | T | one position of a **published** intent is deleted |
| `ReadProgress` | sweep | P | a progress is kept only for the current pairing and incarnation, no future floor, above the stored floor |
| `Land` | sourcing | §14.2 | the next **surviving** position lands at the receiver, in order; the landed copy is the receiver's own |
| `StoreControl` | control reader | R | a trim of the current incarnation is stored; an old one is ignored |
| `Finalize` | finalizer | H, §14.5 | the next landed message at `checkpoint + 1`, if its origin position continues (or is already held by) the cursor; any other origin position disables the step; a progress is published in the same step |
| `AcceptGap` | operator | H, A | the hole before the next landed message, covered by current trims and contiguous per origin, is accepted in one step |
| `RePair` | both | I | a new pairing id; the exporter's floor resets; evidence kept |
| `Recreate` | both | I | a new incarnation and the mandatory re-pair; streams and checkpoints restart; the control stream and stored rows remain |

## Properties

| Kind | Property | Claim |
|---|---|---|
| Invariant | `DeletedImpliesPublished` | every deleted position is named by a trim of this incarnation already on the control stream (publish before delete) |
| Invariant | `PendingNeverTrimmed` | a row not yet marked `exported` is never deleted (the §14.2 crash fence) |
| Invariant | `PermanentRecordsRetained` | a deleted position never holds a permanent record (`PermanentKinds`); the map instantiates a `pin` |
| Invariant | `TrimmedOnlyFinalizedOrPastHorizon` | a deleted position was finalized by the peer in this incarnation, or its own horizon passed |
| Invariant | `FloorNeverAheadOfReceiver` | the exporter's verified floor never exceeds the receiver's checkpoint |
| Invariant | `NoRetainedSkipped` | every position up to the checkpoint was finalized or accepted as a loss |
| Invariant | `AcceptedOnlyTrimmed` | an accepted loss of the current incarnation is a deleted position |
| Invariant | `AcceptedMatchesExportMap` | an accepted loss names the origin record **its own** incarnation holds at that position (incarnation isolation) |
| Invariant | `AccountedIsPrefix` | per origin, the positions finalized or accepted are exactly `1..cursor` — no origin position is skipped |
| Invariant | `ControlsDisjoint` | two trims of one incarnation never name the same position |
| Action | `NoRewind` | an origin cursor never decreases; the export checkpoint never decreases within an incarnation |
| Action | `FloorMonotoneWithinPairing` | the verified floor only rises under one pairing |
| Action | `CheckpointJumpsOnlyWithAudit` | within one incarnation, when the checkpoint rises by more than one, every position from `ckpt + 1` to `ckpt' - 1` is an accepted loss. `AcceptGap` records the whole hole in one step |

## Abstractions, and the evidence that covers each

The model is finite. Named fixtures cover each abstraction: they are fixtures of
[`docs/conformance.md` §7b](../conformance.md), which `tools/export_retention.py`
recomputes.

**The model checks retention; the validator checks symbolic authentication examples.** The
model shows that a permanent record is never trimmed, so it is never inside a hole,
and that the receiver never skips a retained record. These are safety properties.
The model has no fairness, so it does not show that a record is eventually delivered.
Whether the receiver then authenticates a record's
`broker_sig` against the attestations finalized from its origin (REFERENCE.md §14.2
step 1) is a signature question, and the model has no
signatures. `Receiver.message` in `tools/export_retention.py` decides it for the
fixture traces named below, and only for those cases. A
validator self-test removes that step and sees the refusal traces fail.

| Abstracted | Why | Covering fixtures |
|---|---|---|
| Record authentication against the origin's finalized attestations | A finalized record **is** authentic here; the model has no `broker_sig`, no attestation set and no origin authority. Retention is the model's part: `PermanentRecordsRetained`, `AcceptedOnlyTrimmed` and `NoRetainedSkipped` together mean that a permanent record is never trimmed and never skipped. | `export-retention-attestation-history-pairing-after-class-window`, `-attestation-lagging-peer-body-holes`, `-attestation-historical-rotation-and-revocation`, `-attestation-survives-receiver-restart`, `-attestation-relayed-origin`, `-attestation-missing-refused`, `-attestation-wrong-origin-refused`, `-attestation-learned-revocation-refused` |
| Signatures, signer authentication and the `fed-control/v1` wire form | A control in `ctl` **is** the exporter's authenticated statement; the receiver stores nothing else, and no key rotates or is revoked. Forgery, a signer not authenticated through the paired domain authority (rule S: wrong domain, non-authority signer, expired, not yet active, superseded, revoked), another exporter or stream, a missing incarnation and a malformed map are refusals before storage; historical evidence after a rotation and a revocation withdrawing stored evidence are traces. | `export-retention-control-forged-signature`, `-control-wrong-signer`, `-control-wrong-exporter-or-stream`, `-control-without-incarnation`, `-control-malformed-map`, `-control-signer-authority`, `-control-signer-revoked`, `-control-superseded-key-refused`, `-trim-delivered-after-key-rotation`, `-history-peer-replays-old-trim`, `-revocation-withdraws-stored-evidence`, `-learned-supersession-withdraws-trim-after-hole`, `-learned-supersession-withdraws-trim-before-hole`, `-learned-supersession-withdraws-trim-across-restart`, `-equal-activation-attestations-refused`, `-identical-attestation-replay-is-not-a-tie`, `-equal-activation-learned-after-storage`, `-progress-equal-activation-refused`, `-progress-signer-authority`, `-progress-signer-revoked`, `-progress-forged-or-misdirected`, `-published-control-is-the-intent-map` |
| The exporter's durable rows across a recreation | `Recreate` starts the new incarnation from its own fixed map; the store's locators, the abandoned old intents and the re-export of every row are not state here. | `export-retention-recreation-scopes-locators` |
| Clocks | `Expire` / `Age` are the class expiry and the horizon; the exact boundary instants, `export_gap_pending` and `control_lag_horizon` are not states here. | `export-retention-horizon-boundary`, `-control-lag-horizon`, `-unexpired-class-blocks`, `-returning-peer-genesis-body-rotation` |
| The audit row's identity | The model's acceptance consumes the hole, so a retry is disabled rather than a no-op; one control reused for two holes is a fixture. | `export-retention-accept-gap-retry-is-noop`, `-distinct-hole-same-control`, `-accept-gap-names-wrong-controls`, `-accept-gap-requires-audit-note` |
| A second peer paired **with history** while a trim is in flight | The model has one peer. The fence that serializes a history pairing with the sweep (refused `trim_outstanding` until outstanding intents are deleted) is a fixture trace. | `export-retention-history-pairing-waits-for-trims`, `-history-pairing-after-restart-delete`, `-peer-added-at-tail-or-with-history` |
| Malformed control structure, and a trim that conflicts with an explained hole | A control in `ctl` is well formed, and `ControlsDisjoint` holds, so neither arises. The typed structural check and the re-check of an explained stop (and the acceptance's own re-evaluation) are fixture traces. | `export-retention-control-malformed-structure`, `-progress-malformed-structure`, `-late-conflicting-trim-unexplains-gap`, `-late-conflicting-trim-unexplains-gap-after-restart`, `-overlapping-controls-unexplained` |
| A dishonest or misdirected receiver, and the grants | The modelled receiver only publishes its own checkpoint, so a future floor or a progress for another peer or stream cannot arise; the incarnation check alone keeps the floor at or below the checkpoint, because the checkpoint never decreases within an incarnation. The pairing check enforces rule P and is not necessary for that invariant. Permissions are not state. | `export-retention-progress-future-floor`, `-progress-other-exporter-stream`, `-progress-delayed-lower-ignored`, `-progress-stale-incarnation`, `-grant-rows-exact` |

Crashes are implicit: every action is one durable transaction, so a crash between two
is an interleaving. The model has no restart action; the fixtures
`export-retention-crash-after-publish-before-delete` and
`-crash-before-publish-same-control-id` show the completion after a restart.
Overlapping trims are excluded by `ControlsDisjoint`; the receiver's handling of that
impossible evidence is the fixture
`export-retention-overlapping-controls-unexplained`.

## Bounds

| Configuration | Constants | Distinct states | Depth |
|---|---|---|---|
| `ExportRetention.deep` | N = 3 positions, 2 origins, 2 incarnations, `MaxPairing = 3` | 7,172,229 | 55 |

Three positions are the fewest that hold a pin record between two bodies (a
split run, `R04`) and a hole strictly inside a run (`R03`). Two incarnations
whose maps differ at positions 1 and 2 are what make old evidence dangerous.
`MaxPairing = 3` permits the initial pairing and two changes, enough for one re-pair
that keeps the incarnation and one recreation.

## Mutation table

Probes of `tools/tla/probes/ExportRetention.json`, run by
`tools/tla/probe_runner.py` at `ExportRetention.deep.cfg`, `-workers 1`, so each
trace is the shortest; each keeps only the property it names.

| Probe | Mutation | Property it breaks | Trace length | Basis |
|---|---|---|---|---|
| ExportRetention `M01` | `DeleteOne`: the sweep deletes a position of an intent whose trim control is not yet published | `DeletedImpliesPublished` | 7 | shortest |
| ExportRetention `M02` | `Eligible`: a row not yet marked `exported` (published, crash before the mark) is delete-eligible | `PendingNeverTrimmed` | 7 | shortest |
| ExportRetention `M03` | `Eligible`: the permanent-record exemption is dropped (the `pin` record can be trimmed) | `PermanentRecordsRetained` | 9 | shortest |
| ExportRetention `M04` | `Eligible`: neither the peer's verified floor nor the per-record horizon is required | `TrimmedOnlyFinalizedOrPastHorizon` | 7 | shortest |
| ExportRetention `M05` | `ReadProgress`: a progress is kept without checking its pairing and incarnation | `FloorNeverAheadOfReceiver` | 7 | shortest |
| ExportRetention `M06` | `CoverOf`: hole coverage reads stored trims of every incarnation, not only the current one | `AcceptedMatchesExportMap` | 19 | shortest |
| ExportRetention `M07` | `AcceptGap`: the per-origin contiguity check is dropped | `AccountedIsPrefix` | 13 | shortest |
| ExportRetention `M08` | `Finalize`: the finalizer takes the next landed message across a hole (a silent advance) | `NoRetainedSkipped` | 11 | shortest |
| ExportRetention `M09` | `Eligible`: a position already inside a live trim intent can join another | `ControlsDisjoint` | 14 | shortest |
| ExportRetention `M10` | `Finalize`: a duplicate (an origin position already held) sets the cursor to its origin_seq | `NoRewind` | 17 | shortest |

The table has no row for the progress future-floor check or for the pairing check
alone. The abstraction table names fixtures for a future floor and for a progress that a
recreation makes stale.

## Reachability table

| Probe | Scenario reached | Trace length | Fixture(s) it stands for |
|---|---|---|---|
| ExportRetention `R01` | An accepted hole covered by the union of two trim controls | 27 | `export-retention-union-of-two-controls` |
| ExportRetention `R02` | An accepted hole whose control also covers a position before the hole | 25 | `export-retention-suffix-coverage` |
| ExportRetention `R03` | An accepted hole strictly inside its control's range | 28 | `export-retention-interior-hole`, `export-retention-partial-deletion-interleaving-1`, `export-retention-partial-deletion-interleaving-2` |
| ExportRetention `R04` | Two trim controls, one on each side of the retained pin record | 14 | `export-retention-pin-chain-splits-trim-run` |
| ExportRetention `R05` | An old-incarnation trim is stored for the same position while the current one resolves the hole | 25 | `export-retention-old-incarnation-trim-ignored` |
| ExportRetention `R06` | An explained hole whose acceptance contiguity refuses (an origin cursor behind the map) | 12 | `export-retention-origin-cursor-behind-refused` |
| ExportRetention `R07` | A record trimmed past its horizon that the peer has not finalized | 8 | `export-retention-horizon-boundary` |
| ExportRetention `R08` | A stale progress (old pairing or incarnation) whose floor is ahead of the receiver is still in the set of published progress | 6 | `export-retention-progress-stale-incarnation` |
| ExportRetention `R09` | A published trim partly deleted | 13 | `export-retention-crash-after-publish-before-delete` |
| ExportRetention `R10` | An acknowledged, expired row still pending its exported mark (the crash fence holds it) | 6 | `export-retention-pending-row-never-trimmed` |

## Reproduce

```bash
make check-spec SPEC=ExportRetention
make check-probes PROBES=tools/tla/probes/ExportRetention.json
make verify-evidence RECORD=build/tlc-evidence/ExportRetention.deep.json CLAIM_STATES=7172229
```

<!-- prose-internal: wording only; no rule, action, invariant or bound changes -->

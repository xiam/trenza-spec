# `docs/models/` — prose partners of the TLA+ models

Each file here is the **prose half of a consolidated pair**: it explains what one
`specs/<Module>.tla` checks, how the model maps to the documents, and which
abstractions it makes. Most files also have a **mutation table** or a **reachability
table**. Editing one side of a pair requires
editing the other (or an explicit `spec-internal:` / `prose-internal:` marker);
the convention and the linters are in [`../../specs/README.md`](../../specs/README.md).

The *Backs* column names what each model supports: the protocol
([`PROTOCOL.md` §16](../protocol/PROTOCOL.md)), the reference bindings
([`REFERENCE.md` §16](../reference/REFERENCE.md)), or both. A model of a reference
binding assumes the protocol models and does not restate them.

| Prose partner | Model | Backs | What it checks |
|---|---|---|---|
| [`acknowledgement.md`](acknowledgement.md) | [`specs/Acknowledgement.tla`](../../specs/Acknowledgement.tla) | PROTOCOL §7, §7.2 | The six-rung ladder's monotonicity, compaction authority (never before an authorizing ack), and the durable vs ingress-only producer profiles. |
| [`outbox-replay.md`](outbox-replay.md) | [`specs/OutboxReplay.tla`](../../specs/OutboxReplay.tla) | PROTOCOL §3.3, §8, §9, §10, §17.2.2 | Commit-before-send, two-phase admission, idempotent replay and dedup, the stream registry and its epoch transitions, and client-store loss as an accounted loss with a key-authorized reopen. Reserve, append, finalize: the decision durable before the append, consumption at finalization, and the barrier that finalizes a landed reservation from the recorded decision or discards an unlanded one. |
| [`federation-replication.md`](federation-replication.md) | [`specs/FederationReplication.tla`](../../specs/FederationReplication.tla) | PROTOCOL §14; REFERENCE §6.5, §14.2 | Cursor-driven replication, origin-fact preservation, **pinned-pairing** origin admission (`fed_path` is loop prevention, never a trust chain) with a refusal that never advances the cursor, path-based loop prevention, contiguous gap detection, the dense local `recv_seq` and the **stored body locator** delivery reads, and the durable export boundary whose dedup fence is a **last-by-subject direct get** on the event-id-unique export subject. |
| [`ingress.md`](ingress.md) | [`specs/Ingress.tla`](../../specs/Ingress.tla) | PROTOCOL §5.1, §15.3; REFERENCE §8.3 | The external-event bridge: the atomic mapping + outbox commit, exact-retry vs `source_id_conflict` dedup, all-or-nothing batches with intra-batch equivalence classes, and four crash points. |
| [`delivery-responder.md`](delivery-responder.md) | [`specs/DeliveryResponder.tla`](../../specs/DeliveryResponder.tla) | REFERENCE §7.3, §7.4, §9.3 (Binding 3) | The closed per-(event, recipient) delivery machine: per-attempt tokens, endpoint binding across two credentials of one principal, the durable **fetch record** a `fetch_id` replays from and the **tombstone** it is compacted to at the retry horizon, deadlines, `MaxDeliver`, expiry gated by the retention class, terminal conflicts, and the broker principal's **single outbox** — one cursor shared with the enrollment control plane, dense positions, in-order emission, and admission answering a post-crash re-drive from the tombstone. Termination is stated conditionally, under declared fairness. |
| [`outbox-drainer.md`](outbox-drainer.md) | [`specs/OutboxDrainer.tla`](../../specs/OutboxDrainer.tla) | REFERENCE §8.3 (Binding 4) | At most one lock holder per store under an OS advisory lock, a takeover that is possible after a holder's death, the lost-reply window and its idempotent re-publish, the durable entry states, blocked heads, quarantine, operator resequencing, and the **audited purge** of `rejected` rows whose append-only audit outlives them. |
| [`export-retention.md`](export-retention.md) | [`specs/ExportRetention.tla`](../../specs/ExportRetention.tla) | REFERENCE §13.1, §14.2, §14.6; PROTOCOL §14.2, §14.5 | The export retention control plane: the sweep's delete eligibility (pending fence, permanent records, peer floor or per-record horizon), publish before delete, a progress floor bound to pairing and incarnation, and the receiver's audited hole acceptance — covered by current-incarnation trims only, contiguous per origin, never skipping a retained record or rewinding a cursor. |
| [`enrollment-record.md`](enrollment-record.md) | [`specs/EnrollmentRecord.tla`](../../specs/EnrollmentRecord.tla) | PROTOCOL §17.2.1–§17.2.2; REFERENCE §9.2, §9.3, §17.7 | The enrollment channel: the closed record machine, session-bound single-use nonces (enroll, status, credential), token accounting atomic with the pin, the key claim at the commit step, the local-first commit with its crash windows, the two-step status poll, host enrollment and atomic credential re-issuance, all under the pin-state fence, plus the record deadline (`committed -> expired`, an unactivated host credential's own expiry) and the side-effect-free `authority_invalid` refusal. The pin machine is the core model's; this one meets it through a stated interface. |
| [`enrollment.md`](enrollment.md) | [`specs/Enrollment.tla`](../../specs/Enrollment.tla) | PROTOCOL §3.3, §3.4, §9, §14.3, §17.2, §17.2.3; REFERENCE §3.5, §7.3, §9.2–§9.3 | The trust control plane's **core**: the `identity.revision` pin machine and its three pin states, the authority partition and attestation gate, the pin-state fence, reserve → append → finalize with the key claim and the crash barrier, and the one key namespace. Carries the seam that splits the trust model, the interface to the enrollment channel and the scope matrix as a requirement-to-evidence table. |
| [`enrollment-remote.md`](enrollment-remote.md) | [`specs/EnrollmentRemote.tla`](../../specs/EnrollmentRemote.tla) | PROTOCOL §14.2, §14.6, §17.2; REFERENCE §9.3, §14.2 | The remote copy over a per-principal history: apply in the home's order with effect and cursor in one transaction, defer on a transient claim, stop on a durable owner, the operator resolution past one record (without its audit record). Under stated fairness, the deferral flag clears and a stopped source resumes. |
| [`enrollment-ledger.md`](enrollment-ledger.md) | [`specs/EnrollmentLedger.tla`](../../specs/EnrollmentLedger.tla) | PROTOCOL §17.2; REFERENCE §3.3, §3.5, §9.2 | The core's permanent refusals (one rejected tombstone, one sequence, no pin or key effect), the fence's write-freedom and the retention sweep, extending the core at smaller constants. |

`specs/DeliveryResponderLiveness.tla` is not a separate model: it extends
`DeliveryResponder` so its termination obligations run under their own smaller
configuration, and shares that model's prose partner.

`specs/EnrollmentRecordChannel.tla` and `specs/EnrollmentRecordLiveness.tla` likewise extend `EnrollmentRecord` so each checked configuration has its own `.cfg`.

`specs/Smoke.tla` is the toolchain canary and has no prose partner on purpose
(it is exempt from the pairing linters).

## Running the checks

```bash
make check-specs                          # TLC over every specs/*.cfg + the back-ref lint
make check-spec SPEC=DeliveryResponder    # one model
```

Or directly, from `specs/`, after `make install-tla` extracts the pinned jar (`v1.7.4`).
The configuration name can differ from the module name:

```bash
java -XX:+UseParallelGC -cp ../tools/tla/tla2tools.jar tlc2.TLC \
     -config DeliveryResponder.deep.cfg -workers auto -cleanup DeliveryResponder.tla
```

Expected in every case: `Model checking completed. No error has been found.` Each prose file's
*Reproduce* section repeats the invocation for its own model. The section on bounds
states the constants and the run's statistics. The run records are not in the
repository; [`specs/README.md`](../../specs/README.md#the-tlc-evidence-gate-specstlc-gatejson)
says how to make them.

**Reproducing the tables.** A mutation row is the edit that it describes, in
a scratch copy of the module. A limit witness has no edit: it shows a property that the
model does not claim. A reachability row is the scenario's negation, added
as a trap invariant or action property. Run them with **`-workers 1`**: the trace of a
safety or reachability row is then the shortest counterexample. The trace of a parallel
run or of a liveness row is not always a minimum. Only a row in
a committed probe file has a trace length;
[`specs/README.md`](../../specs/README.md#probes-mutation-and-reachability-rows) names
the files. The other rows describe edits or scenarios. Where a shorter behaviour that is
*not* the scenario would also violate the trap, the row
is marked *(isolated)* and the file says what was scoped out.

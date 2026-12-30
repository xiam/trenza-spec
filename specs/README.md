# Formal specifications (`specs/`)

TLA+ models of Trenza's stateful mechanisms, with runnable TLC configurations.
Each model backs state machines in
[`docs/protocol/PROTOCOL.md`](../docs/protocol/PROTOCOL.md), bindings in
[`docs/reference/REFERENCE.md`](../docs/reference/REFERENCE.md), or both. The
Models column below names the documents and the sections.

## Modules

The **Models** column names the document that each module formalises:
`PROTOCOL.md` for protocol rules and `REFERENCE.md` for reference bindings. A
model of a reference binding assumes the protocol models and does not restate them.

| Module | Config | Prose partner | Models |
|--------|--------|---------------|-------------------|
| `Acknowledgement.tla` | `Acknowledgement.cfg` | [`docs/models/acknowledgement.md`](../docs/models/acknowledgement.md) | PROTOCOL.md: six-rung ack ladder + compaction authority; durable vs ingress-only producer profiles (§7, §7.2) |
| `OutboxReplay.tla` | `OutboxReplay.deep.cfg` | [`docs/models/outbox-replay.md`](../docs/models/outbox-replay.md) | PROTOCOL.md: outbox commit, acceptance, idempotent replay, dedup; stream registry, epoch transition, two-phase admission; client-store loss as an accounted loss with key-authorized reopen (§3.3, §8, §9, §10, §17.2.2); **reserve, append, finalize** with both crash windows — a landed reservation finalized from the recorded decision, an unlanded one discarded (§9) |
| `FederationReplication.tla` | `FederationReplication.cfg` | [`docs/models/federation-replication.md`](../docs/models/federation-replication.md) | PROTOCOL.md: cursor-driven replication, origin-fact preservation, pinned-pairing origin admission, loop prevention, gap detection (§14.2–§14.6); REFERENCE.md: the refusal of an unpinned origin (`origin_unpinned`), which is not a gap (§14.2), the dense local `recv_seq` and the stored body locator delivery reads (§6.5), and the durable export boundary with its last-by-subject fence on the event-id-unique export subject (§14.2) |
| `Ingress.tla` | `Ingress.deep.cfg`, `IngressTwoPurges.cfg`, `IngressRejectedPurge.cfg` | [`docs/models/ingress.md`](../docs/models/ingress.md) | PROTOCOL.md: external-event ingress bridge — atomic mapping+outbox commit, exact-retry vs `source_id_conflict` dedup, all-or-nothing batches with intra-batch equivalence classes, four crash points (§5.1, §15.3); REFERENCE.md §8.3: quarantine of an external event and its operator drop / release with the mapping lifecycle, the audited history purge that waits for the mapping's actual expiry, and the audit time floor after a purge of any rejected chain member |
| `DeliveryResponder.tla` | `DeliveryResponder.deep.cfg`, `DeliveryResponderLiveness.cfg` | [`docs/models/delivery-responder.md`](../docs/models/delivery-responder.md) | REFERENCE.md: the closed per-(event, recipient) delivery machine — per-attempt tokens, endpoint binding, the durable fetch record behind `fetch_id` replay and its compacting tombstone at the retry horizon, deadlines, `MaxDeliver`, expiry (conditional on the retention class), terminal conflicts, and the broker principal's single outbox: one cursor shared with an abstract control event, dense positions, in-order emission, admission answering a re-drive from the tombstone, the receipt cut (an `ack` event is never itself receipted) and the outbox bound over un-emitted rows (emission releases capacity) (§7.3, §7.4, §12.1, §9.3 — Binding 3) |
| `OutboxDrainer.tla` | `OutboxDrainer.cfg` | [`docs/models/outbox-drainer.md`](../docs/models/outbox-drainer.md) | REFERENCE.md: the store's advisory lock and takeover, the durable entry states, lock-holder-only compaction, blocked heads, quarantine, operator resequencing, the audited purge of `rejected` rows with its append-only audit, and the same audited purge of `dropped` / `released` history rows (§8.3 — Binding 4) |
| `ExportRetention.tla` | `ExportRetention.deep.cfg` | [`docs/models/export-retention.md`](../docs/models/export-retention.md) | REFERENCE.md: the export retention control plane (rules E and T) — delete eligibility (the pending fence, the permanent pin chain and attestation history, the peer floor or per-record horizon), publish before delete, the progress floor bound to pairing and incarnation, and the receiver's hole acceptance covered by current-incarnation trims only, contiguous per origin, skipping no retained record and rewinding no cursor (§13.1, §14.2, §14.6; PROTOCOL.md §14.2, §14.5) |
| `EnrollmentRecord.tla` | `EnrollmentRecord.deep.cfg`, `EnrollmentRecordChannel.deep.cfg`, `EnrollmentRecordLiveness.cfg` | [`docs/models/enrollment-record.md`](../docs/models/enrollment-record.md) | PROTOCOL.md §17.2.1–§17.2.2; REFERENCE.md §9.2, §9.3, §17.7: the enrollment channel — closed record machine, session-bound single-use nonces, token accounting atomic with the pin, the key claim at the commit step, local-first commit with crash windows, two-step status poll, host enrollment and atomic credential re-issuance under the pin-state fence, the record deadline (`committed -> expired`, an unactivated host credential's own expiry) and the side-effect-free `authority_invalid` refusal; the pin machine is the core model's and is met through a stated interface |
| `Enrollment.tla` | `Enrollment.cfg` | [`docs/models/enrollment.md`](../docs/models/enrollment.md) | PROTOCOL.md: the trust control plane's **core** — the `identity.revision` pin machine and its three pin states, the authority partition and attestation gate, the pin-state half of the transport fence, **reserve, append, finalize** with the rotation's key claim, the crash barrier and the entitlement the reservation recorded, and the **one key namespace** (§3.3, §3.4, §9, §14.3, §17.2, §17.2.3); REFERENCE.md §3.5, §7.3, §9.2–§9.3. Carries the seam that splits the trust model and the scope matrix |
| `EnrollmentRemote.tla` | `EnrollmentRemote.cfg`, `EnrollmentRemoteDivergent.cfg`, `EnrollmentRemoteLiveness.cfg` | [`docs/models/enrollment-remote.md`](../docs/models/enrollment-remote.md) | PROTOCOL.md §14.2, §14.6, §17.2; REFERENCE.md §9.3, §14.2: the **remote copy** — apply in the home's order with effect and cursor in one transaction, **defer** on a transiently claimed key, **stop** (`key_collision`) on a durably owned one, the operator resolution past exactly one record (without its audit record), over a per-principal history; one divergent source record; the deferral and stop flags clear under stated fairness, without `SYMMETRY` |
| `EnrollmentLedger.tla` | `EnrollmentLedger.cfg` | [`docs/models/enrollment-ledger.md`](../docs/models/enrollment-ledger.md) | PROTOCOL.md §17.2; REFERENCE.md §3.3, §3.5, §9.2 steps 5–6: extends the core with the **permanent refusals** (one rejected tombstone, one sequence, no effect), no rejected tombstone for a fenced self-route request and the retention sweep, at smaller constants |
| `Smoke.tla` | `Smoke.cfg` | — (toolchain canary, pairing-exempt) | Proves TLC runs at all |

A configuration whose name is not the module name (without `.deep`) runs a wrapper
module of its own name that extends the module, for example
`EnrollmentRecordChannel.tla`.

Each finite check completes without an invariant violation. The sizes that vary —
small event, epoch, row, entry and ack-ordinal spaces, and the single crash /
dedup / reopen / mint / operator bounds — are `CONSTANTS` in each `.cfg`. A few
small sets are **module-level definitions rather than constants**, deliberately,
because each names specific things instead of a size to vary: `Endpoints == {1, 2}`
in `DeliveryResponder` (two credentials of **one** principal — the whole point of
the endpoint-binding claim), `Drainers == {1, 2}` in `OutboxDrainer` (`trenza
daemon` and the opportunistic drain of `trenza send`), `Keys` / `Sids` in
`OutboxReplay`, and the named `Domains` of `FederationReplication`;
`Acknowledgement` takes no constants at all. Each run is a complete check at its
configured bounds, with a symmetry reduction where the `.cfg` has `SYMMETRY`; it says
nothing about larger constants. The prose partners
([`docs/models/README.md`](../docs/models/README.md) indexes them) have **mutation
tables** (an edit of the model and the property it breaks) and **reachability tables**
(a scenario that the model reaches). "Probes" below says which
rows have run records. The probes run with `-workers 1`: a safety or reachability trace
is then the **shortest** (breadth-first) counterexample. One worker does not make a
liveness lasso minimal, so no length is published for it.

## Running the checks

The configurations are in two sets. The baseline set has 13 configurations. The
deep set has the six `*.deep.cfg` configurations, which need more time and memory.
Both sets use the TLC release v1.7.4 (TLC prints its own version, 2.19). The public GitHub workflow does not run the models,
because they need more time than its job has; it checks the spec and prose pairing
(`make check-backrefs`). Run the models locally with the commands below.

Each config declares its distinct-state count (`expected-states`). `tlc-check`
fails a run that exceeds ten times the declaration. After a change of the TLC
version, compare the exact counts with the declared ones.

Run the baseline from the project root:

```bash
docker run --rm --network none --read-only --tmpfs /tmp:size=256m,mode=1777 \
  --cap-drop ALL --security-opt no-new-privileges --user "$(id -u):$(id -g)" \
  --memory 2g --memory-swap 2g --cpus 2 --pids-limit 512 \
  -v "$PWD/specs:/specs:ro" "$(cat tools/tla/image)" tlc-check /specs
```

For the deep set, create a writable `build/tlc-out/` directory, add
`-v "$PWD/build/tlc-out:/out"` to the Docker options and run
`tlc-check --deep --deadline 40m --out /out /specs`.

The project also requires action coverage, frame-warning checks, content
digests and single-worker probes. These checks use the shared image’s jar.
A local run needs Docker for the initial extraction, a JRE and Python with the
packages in [`tools/requirements.txt`](../tools/requirements.txt).

```bash
make check-specs                    # project evidence for all configs and back-references
make check-spec SPEC=OutboxReplay   # also resolves a deep-only module by name
make check-probes                   # the committed mutation and reachability probes
make check                          # evidence, drift, fixtures, signatures, requirements and public text
```

The drift check in `make check` needs a Git checkout with the base ref (`origin/main` by
default).

Deep evidence files include the configuration suffix, for example
`build/tlc-evidence/OutboxReplay.deep.json`.

## The TLC evidence gate (`specs/tlc-gate.json`)

A green TLC exit code is evidence only when the run **finished** and **exercised
the behaviour claimed**.
`make check-specs` therefore captures each run and fails on any of:

- **A frame warning.** `The variable x was changed while it is specified as
  UNCHANGED` means an alternative of an action is unsatisfiable and absent from the state graph,
  yet TLC exits 0. TLC is the authority; the gate reads its report. TLC 2.19 does
  *not* warn for every such clash (a single-variable `UNCHANGED x`, or a clash
  reached through a called operator, is silent), which is why the next rule exists.
- **A declared action that never fired.** `tlc-gate.json` lists, per
  configuration, the actions that carry that model's load; TLC `-coverage` counts
  must show each fired. Names are the ones TLC's coverage reports, which for a
  parametrised helper is the helper (`DeadlineFor`, `DropOn`), not the `Next`
  alias; a variant folded into a shared helper is not separately visible. A
  liveness abstraction omits the actions it excludes (`DeliveryResponderLiveness`
  has no crash/control/probe actions); `not_required` records why an action is
  not in the list (`AdmitReuse` is in the model, but unreachable by construction).
- **A run that is not a result.** Only `completed` (exit 0, TLC's completion line,
  empty queue) is a pass. `interrupted` (killed by a signal), `incomplete` and
  `error` never qualify, whatever a log prints mid-run.
- **An undeclared or stale configuration.** Every `.cfg` needs an entry; an entry
  without a `.cfg` fails.

A **probe** (reachability or mutation run meant to end in a counterexample) is a
different expected outcome: declare `{"outcome": "counterexample", "violated":
"<name>", "required_actions": [...]}`. It passes the gate only when TLC ends
in a violation of the declared property:

| Property | TLC exit code | Name in the record (`violated`) |
|---|---|---|
| Invariant | 12 | The invariant |
| Action property | 13 | The action property |
| Liveness property | 13 | `temporal`: TLC does not name the property, so the configuration must hold only the property under test |

With `-workers 1`, the trace of a safety or reachability probe is the shortest one, so
each run gives the same length. The trace of a liveness probe is not a minimum. Its
length can change from run to run, so the prose tables do not publish it.

Every run writes `build/tlc-evidence/<Config>.json` (schema
`trenza-tlc-run/v1`, gitignored): command, model digest (sha256 of the `.cfg`,
the `.tla` and every local module it can reach: any identifier naming a `specs/*.tla` module counts, comments included), actual constants, TLC version,
`exit_code`, `classification`, `states_generated`, `distinct_states`,
`states_left`, `depth`, `trace_length`/`violated` for a counterexample,
`frame_warnings`, per-action counts, `required_actions` fire counts and
`gate_failures`/`gate_passed`.

**The records are not in the repository.** A reader makes them again. They support the
state counts in `docs/models/`, and the trace lengths of the rows that a probe file
holds. There are two kinds:

- **A configuration:** `make check-spec SPEC=<Config>` writes a `trenza-tlc-run/v1`
  record. `make verify-evidence` below checks a published state count against it.
- **A probe:** `make check-probes PROBES=tools/tla/probes/<Module>.json` writes a
  `trenza-tlc-probe/v1` record for each row. `make verify-evidence` does not take this
  kind. See "Probes" below for how to compare a trace length.

**Every published state count is the count of a committed configuration, and has a run
record.** The documents give no count for a variant of a model. With more than one worker,
the depth that TLC reports can be higher than with `-workers 1`; the counts are the same.
The documents publish a trace length only for a row that a probe file holds. The record of a configuration must also survive

```bash
make verify-evidence RECORD=build/tlc-evidence/OutboxDrainer.json CLAIM_STATES=67068
```

which rejects a record with no exit code, a non-result class, a gate failure (stored, or
found when the record is evaluated again against the current `tlc-gate.json`), a
digest that no longer matches the current model, or a claim that differs from the
record. The gate does not detect arbitrary prose claims outside these artifacts.
`make test-py` tests the failure paths through the real `make check-specs` and
`make verify-evidence`.

## Probes: mutation and reachability rows

`make check-probes` (opt-in, not in `make check`) runs every probe file in
`tools/tla/probes/` (`PROBES=` selects one file, `ONLY=` selects rows, and each
selected file must have them, so use it together with `PROBES=`) through
`tools/tla/probe_runner.py`. Each mutation row applies its text edits to a
scratch copy of the module (a row can have none), keeps only the property it names in the configuration
and runs `-workers 1`; each reachability row adds the scenario's negation as a trap
invariant. A row passes only when TLC ends in a violation of that property (a
liveness row: in a temporal violation, with only that property in the
configuration); a surviving mutation or an unreachable scenario fails. Every row writes
`build/tlc-evidence/probes/<Module>/<id>.json` (schema `trenza-tlc-probe/v1`) with
the exit code, the violated property and the trace length.

To check the trace length of a row that a probe file holds, run the probe file, then read `trace_length` in the
record of the row. For example, this prints `4`, the length in the table of
[`enrollment-remote.md`](../docs/models/enrollment-remote.md):

```bash
make check-probes PROBES=tools/tla/probes/EnrollmentRemote.json ONLY=M01
python3 -c "import json; print(json.load(open('build/tlc-evidence/probes/EnrollmentRemote/M01.json'))['trace_length'])"
```

**Probe-file schema** (`trenza-tlc-probes/v1`, a JSON object):

- `module`: the module under probe.
- `mutations[]`: `id`, `config` (the `.cfg` to run), `desc`, `kind` (`invariant`,
  `property` (an action property) or `liveness`), `violated` (the one property that must fail), and
  `edits[]` of `{old, new}` exact-text replacements applied to a scratch copy of
  the module (each `old` must match exactly once).
- `reachability[]`: `id`, `config`, `scenario`, `predicate` (a TLA+ expression whose
  negation becomes the trap invariant) and `fixtures[]` (conformance fixtures the
  scenario corresponds to).

Probe files exist for `Enrollment`, `EnrollmentLedger`, `EnrollmentRecord`,
`EnrollmentRemote`, `ExportRetention` and `Ingress`, and for the two-stores example of
`DeliveryResponder` (`R01`). The other table rows of `DeliveryResponder`, and the table rows of
`Acknowledgement`, `OutboxDrainer`, `OutboxReplay` and `FederationReplication`, have no
probe file and no run record, so the documents give no trace length for them. To check a
row that describes a complete edit, make the edit in a scratch copy of
the module, keep only the named property, and run TLC with `-workers 1`. To check a
scenario, write its negation as a trap invariant or action property.

## Spec ↔ prose pairing (consolidated pairs)

Every module and its prose partner are a **consolidated pair**, except `Smoke` and the
configuration wrappers in the `SKIP` list of the linters. The
linters under `tools/tla/` enforce this convention:

1. Each `specs/<Module>.tla` header carries a `REFERENCES:` block listing the
   prose file(s) it formalises:

   ```tla
   REFERENCES:
     - docs/models/outbox-replay.md
   ```

2. Each referenced prose file carries the matching blockquote back-reference so a
   reader of the prose finds the model:

   ```markdown
   > **Spec:** `specs/OutboxReplay.tla` formalises ...
   ```

3. `tools/tla/check_backrefs.py --strict` enforces both directions (missing
   block, missing back-ref, dangling or orphan back-ref).

4. `tools/tla/drift_check.py` compares the committed changes with the base ref. It fails a
   change that edits one side of a pair without the other. Escapes for a genuinely
   partner-neutral edit: add a `\* spec-internal: <reason>` line to the spec diff, or a
   `<!-- prose-internal: <reason> -->` line to the prose diff. A semantic change
   must touch both sides (add a `-- why:` note where the partner change is a
   no-op); "update the partner later" is not a valid branch state.

## Conventions

- The `.tla` filename equals the `MODULE` name (TLC enforces this); the `.cfg`
  basename, without `.deep`, matches the `.tla`. No nested directories under `specs/`.
- Safety first: every model has a type invariant (`TypeOK`, or `LedgerTypeOK` in
  `EnrollmentLedger`; `Smoke` checks only `Inv`) plus safety invariants. Liveness and
  fairness are added only when a real question needs them.
- A `.cfg` with no matching `.tla` (orphan config) and a `.tla` with no `.cfg`
  (never model-checked) both fail `make check-specs`.

`specs/EnrollmentRemoteDivergent.tla` and `specs/EnrollmentRemoteLiveness.tla` are
configuration wrappers (they extend `EnrollmentRemote` and share
its prose): the former lets the source emit one divergent record, the latter runs
the termination properties without `SYMMETRY` (TLC's symmetry reduction is unsound
for temporal properties). Their mutation and reachability rows are in
`tools/tla/probes/EnrollmentRemote.json`.

`specs/DeliveryResponderLiveness.tla` is not a model of its own: it extends
`DeliveryResponder` so the termination obligations run under their own smaller
configuration. Both configurations run in
`make check-specs`; the prose partner of both is
[`docs/models/delivery-responder.md`](../docs/models/delivery-responder.md).

# Trenza

Trenza is a local-first protocol for exchanging durable events among devices,
agents, humans, and services. A sensor reading, an agent’s status update, and a
technician’s observation can all travel through the same system.

The vendor-neutral protocol supports recovery, audit, and search. Clients with a
local outbox can record events even when their broker is down.

> **Draft.** This is a v1 draft that seeks implementers. It can still change.
> Read the [known limitations](#known-limitations-of-this-draft) first.

## This repository is a specification package

This repository contains the v1 protocol, reference bindings, formal models and
conformance fixtures. The Go reference product ships the broker, CLI and MCP server. It is
developed in its own repository, which is not public. Its present release
implements an earlier revision of this specification; see
[its conformance status](docs/conformance.md#reference-product-conformance-v1).

## Start here

| You want… | Read |
|-----------|------|
| The normative protocol + product spec | [`docs/protocol/PROTOCOL.md`](docs/protocol/PROTOCOL.md) (+ [`docs/reference/REFERENCE.md`](docs/reference/REFERENCE.md)) |
| The per-type event schemas | [`docs/event-schemas.md`](docs/event-schemas.md) |
| The formal models (TLA+) | [`specs/README.md`](specs/README.md) |
| The conformance plan + fixtures | [`docs/conformance.md`](docs/conformance.md) |
| License / dependency policy | [`LICENSE`](LICENSE), [`docs/dependency-policy.md`](docs/dependency-policy.md) |
| Approved exceptions to the content policy | [`docs/repository-exceptions.md`](docs/repository-exceptions.md) |

## What Trenza provides (v1 design)

- A JSON event **envelope** with stable ids, an `actor {kind, id}` principal
  (agent, human, service, or device), per-stream producer sequencing
  (`stream_id`/`stream_epoch`/`producer_seq`), kind-specific `context`, routing
  scope, and — for agents — the effective model revision at emission
  ([PROTOCOL.md §3–§4](docs/protocol/PROTOCOL.md)).
- A six-rung **acknowledgement ladder** with explicit outbox-compaction authority
  ([§7](docs/protocol/PROTOCOL.md), modeled in [`specs/Acknowledgement.tla`](specs/Acknowledgement.tla)).
- **Local-first persistence**: an isolated client store with an outbox,
  commit-before-send, idempotent replay, a durable acceptance index
  ([§8, §10](docs/protocol/PROTOCOL.md), modeled in
  [`specs/OutboxReplay.tla`](specs/OutboxReplay.tla)). The reference product's
  store binding is in [REFERENCE.md §8](docs/reference/REFERENCE.md).
- **Federation** by durable, cursor-driven replication between domains,
  preserving origin facts, with loop prevention and gap detection
  ([§14](docs/protocol/PROTOCOL.md), modeled in
  [`specs/FederationReplication.tla`](specs/FederationReplication.tla)). The
  reference product's transport binding is in
  [REFERENCE.md §14](docs/reference/REFERENCE.md).
- **Zero-config discovery** and a security/trust model over a loopback endpoint
  and generated credentials ([§17](docs/protocol/PROTOCOL.md), [§18](docs/reference/REFERENCE.md)).

## Known limitations of this draft

- **No implementation of the mandatory HTTP binding is known.** The reference
  product carries events over its own NATS binding
  ([its conformance status](docs/conformance.md#reference-product-conformance-v1)).
- **No shared conformance harness exists yet.** The test procedure is written
  ([`docs/conformance.md`](docs/conformance.md)); no implementation has a result
  from an independent harness.
- **No fixtures test a client's use of the event path**, and no fixture is
  selected for the roles `ingress` and `leaf`.
- **Brokers of different implementations cannot federate.** The bindings define
  no broker-to-broker exchange ([PROTOCOL.md §22.5](docs/protocol/PROTOCOL.md)).
- **A chain of three domains can stop after an operator act.** When the operator of
  the middle domain skips a record, the next domain sees a gap and stops that
  source. The text defines no way for it to continue
  ([PROTOCOL.md §14.5](docs/protocol/PROTOCOL.md)).
- **The bindings define no transfer of attachment bytes** (§22.5).
- **The reference document has open points.** They do not affect the protocol text or
  the fixtures.
- **Still missing:** machine-readable schemas, registries with an assignment
  rule, closed grammars for some identifiers such as `domain` and `group`,
  privacy considerations, and an external review.

## Checking the specification

Requirements: Git, GNU Make, Python 3.11 or later, a JRE (Java 21 is tested) and
Docker. Docker supplies the pinned TLA+ tools once. Two Python packages are
necessary, for the signature check and the unit tests:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r tools/requirements.txt
```

Then run the checks. See also the
[model verification commands](specs/README.md#running-the-checks).

```bash
make check          # TLC over all models + spec/prose pairing + fixtures
make check-specs    # just the formal models (+ back-ref lint)
make check-fixtures # validate the conformance fixtures
make help           # all targets
```

Use a Git clone, not a downloaded archive: `make check` includes `check-drift`,
which compares your change with `origin/main`.

## Status and contributing

This is a draft that seeks implementers.

| You want to… | Read |
|---|---|
| Ask a question, report a defect or propose a change | [`CONTRIBUTING.md`](CONTRIBUTING.md) |
| Report a security problem privately | [`SECURITY.md`](SECURITY.md) |
| Know what can change, how to cite a revision, and what 1.0 needs | [`docs/process.md`](docs/process.md) |

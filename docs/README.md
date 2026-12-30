# `docs/` — the Trenza specification documents

Entrypoint for the documents of the specification package. Start with the
protocol; every other document hangs off it.

| You want… | Read |
|-----------|------|
| The **protocol** — what independent implementations must share to interoperate | [`protocol/PROTOCOL.md`](protocol/PROTOCOL.md) (directory notes: [`protocol/README.md`](protocol/README.md)) |
| The **reference implementation** — substrate bindings and defaults of the Go product | [`reference/REFERENCE.md`](reference/REFERENCE.md) (directory notes: [`reference/README.md`](reference/README.md)) |
| The per-type event payload schemas and the actor-model rules (PROTOCOL.md §5) | [`event-schemas.md`](event-schemas.md) |
| The **requirement index** — every requirement identifier (`TRZ-<AREA>-<NNN>`) of the protocol and the event schemas | [`protocol/requirements.md`](protocol/requirements.md) (scheme: PROTOCOL.md §1.3) |
| The prose partners of the TLA+ models, one per `specs/<Module>.tla` | [`models/README.md`](models/README.md) — the models themselves are indexed in [`../specs/README.md`](../specs/README.md) |
| The approved exceptions to the content policy | [`repository-exceptions.md`](repository-exceptions.md) |
| The conformance plan; its fixtures live in [`../conformance/fixtures/`](../conformance/fixtures/) | [`conformance.md`](conformance.md) |
| How the draft changes, how to cite a revision, and what 1.0 needs | [`process.md`](process.md) |
| The dependency-license allow/deny policy | [`dependency-policy.md`](dependency-policy.md) |
| A citation of the form "SPECS.md §N" in a fixture | [`SPECS.md`](SPECS.md) |

Repository-level orientation is in the root [`README.md`](../README.md).

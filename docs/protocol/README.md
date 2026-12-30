# `docs/protocol/` — the Trenza protocol

- [`PROTOCOL.md`](PROTOCOL.md) — **Trenza Protocol v1 (draft)**: the envelope, identities, event
  families, addressing, the acknowledgement ladder, local-first guarantees, replay/dedup, payloads,
  retention semantics, federation, interoperability mappings, the trust model, versioning, and the
  conformance scope. This is what an independent implementation must agree with to interoperate.
- [`HTTP-BINDING.md`](HTTP-BINDING.md) — **the HTTP binding**, the mandatory wire binding
  (PROTOCOL.md §22): how a client authenticates, submits events, reads the stream registry
  and retries over HTTP. Every client and every client-facing broker implements it.
- [`requirements.md`](requirements.md) — the generated index of every requirement identifier
  (PROTOCOL.md §1.3).
- Substrate bindings, runtime files, and numeric defaults of the Go reference product live in
  [`../reference/REFERENCE.md`](../reference/REFERENCE.md).
- Per-type payload schemas: [`../event-schemas.md`](../event-schemas.md). Formal models: [`../../specs/README.md`](../../specs/README.md).

`PROTOCOL.md` and `REFERENCE.md` share one section numbering.

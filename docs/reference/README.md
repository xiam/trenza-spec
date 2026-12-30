# `docs/reference/` — the Trenza reference implementation

- [`REFERENCE.md`](REFERENCE.md) — **Trenza Reference Implementation v1 (draft)**: the roles of the
  multi-role binary, the substrate bindings (Bindings 0–6), the NATS subject binding, the
  `client.sqlite` and broker-local schemas, the first-launch process lock, discovery mechanisms,
  runtime files, configuration defaults, and the checks of this repository. These are choices of the Go
  reference product, not requirements two implementations must share.
  Its **§16** indexes the three formal models the reference bindings carry —
  [`specs/DeliveryResponder.tla`](../../specs/DeliveryResponder.tla) (Binding 3),
  [`specs/OutboxDrainer.tla`](../../specs/OutboxDrainer.tla) (Binding 4) and
  [`specs/ExportRetention.tla`](../../specs/ExportRetention.tla) (export retention) — which assume the
  protocol models of [`PROTOCOL.md` §16](../protocol/PROTOCOL.md) rather than restating them;
  their prose partners are in [`../models/README.md`](../models/README.md).
- The protocol itself is [`../protocol/PROTOCOL.md`](../protocol/PROTOCOL.md).

The two documents share one section numbering.

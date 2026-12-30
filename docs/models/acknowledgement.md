# Model: Acknowledgement ladder

> **Spec:** `specs/Acknowledgement.tla` formalises the six-rung acknowledgement
> ladder and the outbox compaction-authority rule. Update the spec whenever this
> document's state machine or the compaction rule changes, and vice versa
> (consolidated pair; see [`specs/README.md`](../../specs/README.md)).

This is the prose partner of [`specs/Acknowledgement.tla`](../../specs/Acknowledgement.tla).
It explains what the model proves and how it maps to
[`PROTOCOL.md` §7](../protocol/PROTOCOL.md): the ladder, the
compaction-authority rule (§7.1), and the two **producer profiles** (§7.2).

## What it models

A single event's delivery lifecycle across the six acknowledgement states
(PROTOCOL.md §7). Two tracks advance independently once the local broker has
durably accepted the event:

- **Producer-durability track** — `queued_client → persisted_local →
  replicated_upstream`. The entry becomes `compacted` when the client drops it: from
  `replicated_upstream`, or directly from `persisted_local` under the `local` policy.
- **Recipient track** — `delivered → processed → completed`.

The model carries a `policy` variable, chosen non-deterministically at
initialisation, so a single run covers both compaction policies:

- `local` — local broker durability (`persisted_local`) authorises compaction. §7.1
  permits this policy only when the local domain is the authoritative log for the producer;
- `upstream` — only upstream durability (`replicated_upstream`) authorises it.

An acknowledgement can be **lost**: the broker durably accepts (`brokerAccepted`
becomes true) while the client does not learn it (the `LearnLocal` step is simply
not taken). A lost ack never advances the client and never authorises compaction.

### Producer profiles (§7.2)

The model also carries a `profile` variable, chosen at initialisation and fixed
for the event's lifetime, so the same run covers both producer profiles:

- **`durable`** — the origin actor owns an outbox in its client store (§8). Its
  ladder starts at `queued_client` when the client commits the event. The
  reference product's store binding is in
  [`REFERENCE.md` §8](../reference/REFERENCE.md).
- **`ingress`** — the origin actor (an external source behind a bridge) holds
  **no outbox and no ladder state**. The bridge that admits the event is the
  durable producer: the bridge's `Commit` **is** the `queued_client` rung, and
  the external source is acknowledged (`sourceAcked`) **only after** that
  commit. `persisted_local` keeps its single meaning — the local broker
  accepted — and the ladder's invariants hold from the bridge onward.

The `Commit` action is shared by both profiles on purpose: the protocol has one
`queued_client` rung, and the profile only decides *who* owns the outbox that
reaches it.

## Transitions

| Action | Effect |
|--------|--------|
| `Commit` | `none → queued_client` (durable outbox commit — the origin client under `durable`, the bridge under `ingress`). |
| `AckSource` | `ingress` only: the bridge acknowledges the external source; enabled only once `pstate ≠ "none"` (§7.2). |
| `BrokerAccept` | broker durably accepts; client may not learn (models ack loss). |
| `LearnLocal` | client records `persisted_local`. |
| `UpstreamAccept` | upstream domain durably accepts. |
| `LearnUpstream` | client records `replicated_upstream`. |
| `Deliver` / `Process` / `Complete` | recipient track, gated on broker acceptance. |
| `Compact` | drop the outbox entry — only when `CanCompact` holds. |
| `Done` | explicit terminal stutter so a finished ladder is not a deadlock. |

## Invariants proved

| Invariant | Meaning (PROTOCOL.md) |
|-----------|--------------------|
| `TypeOK` | State stays well-typed; `profile ∈ {durable, ingress}`. |
| `Monotone` (property) | Neither track ever regresses; the profile never changes; a source ack is never withdrawn. |
| `DeliveredImpliesAccepted` | A recipient state is reachable only after broker acceptance (§7). |
| `PersistedImpliesAccepted` | `persisted_local` and `replicated_upstream` imply broker acceptance, under both profiles (§7). `CompactedImpliesAuthorized` covers `compacted`. |
| `ReplicatedImpliesUpstream` | `replicated_upstream` implies upstream durably accepted (§7). |
| `CompactedImpliesAuthorized` | **The compaction-authority rule (§7.1):** a compacted entry was accepted by the local broker, and by the upstream domain when policy requires it. That the client also learned this is the guard `CanCompact` of `Compact`. |
| `SourceAckAfterCommit` | **The ingress-only rule (§7.2):** the external source is acknowledged only after the bridge committed the event (`queued_client` or beyond), and never under the `durable` profile, which has no external source. The model has no crash action. |

## Non-vacuity (mutation table)

Each row describes an edit that removes one guard. The rows have no committed probe.

| Guard removed | Invariant violated | Example |
|---------------|--------------------|---------|
| `pstate # "none"` in `CanAckSource` (the bridge acks the source before its commit) | `SourceAckAfterCommit` | `Init` → `AckSource` |
| `CanCompact` on `Compact` (compaction without an authorizing ack) | `CompactedImpliesAuthorized` | `Init` → `Compact` |

## Why these bounds

The ladder is per-event, so the model has one event. It does not check several events
that share an outbox. The `policy` and `profile` variables make
the run cover both compaction policies and both producer profiles without a
constant sweep (four initial states). TLC: 166 distinct states, depth 11.

## Reproduce

```bash
make check-spec SPEC=Acknowledgement
# or, directly, from specs/, after `make install-tla`:
java -XX:+UseParallelGC -cp ../tools/tla/tla2tools.jar tlc2.TLC \
     -config Acknowledgement.cfg -workers auto -cleanup Acknowledgement.tla
```

Expected: `Model checking completed. No error has been found.`

<!-- prose-internal: wording only; no rule, action, invariant or bound changes -->

# Trenza Protocol — v1 (draft)

> **Status:** Normative draft for review. This document is the authoritative v1
> **protocol** specification. The reference
> product's substrate bindings live in [`REFERENCE.md`](../reference/REFERENCE.md).
> The Go reference product is developed in its own repository; the conformance
> status of its present release is in [`conformance.md`](../conformance.md).

The key words <!-- not-a-requirement: the BCP 14 key-word convention --> **MUST**, **MUST NOT**, **REQUIRED**, **SHALL**, **SHALL NOT**,
**SHOULD**, **SHOULD NOT**, **RECOMMENDED**, **MAY**, and **OPTIONAL** in this
document are to be interpreted as described in [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119)
and [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174) when, and only when, they
appear in all capitals.

---

## 1. Introduction

### 1.1 Purpose

Trenza is a **local-first event fabric** that connects **agents** (AI harness
sessions), **humans**, **services**, and **devices** — the four actor kinds of
§3 — as first-class principals. It provides a vendor-neutral communication layer
that:

- works among actors on one host and across multiple hosts;
- supports targeted delivery and scoped broadcasts;
- treats a human-readable message as one event type within a wider event stream;
- persists communication for recovery, audit, scanning, and search;
- remains writable by a durable producer when its local broker is unavailable;
- supports optional centralized aggregation without a mandatory central service;
- lets other products integrate as ordinary protocol
  producers and consumers.

### 1.2 What Trenza is and is not

Trenza defines an **open protocol** (§2–§14). A **reference product** exists: a Go
multi-role binary, developed in its own repository, which is not public. NATS JetStream is the implementation substrate of the
reference product; it is **not** the public agent protocol (§2). [TRZ-GEN-001] A compatible
implementation MAY use a different substrate provided it honors the
agent-visible semantics in §4–§13 and the conformance suite in
[`conformance.md`](../conformance.md).

Trenza is **not** a hard dependency of any existing messaging or control
system, and no existing system becomes Trenza's mandatory control plane. §15
states the coexistence boundary.

**Goal: a source-agnostic external-event ingress.** The bridge (§15.3) accepts
any authenticated source that presents a valid CloudEvent in the bounded
profile of §15.3. Adapters for specific third parties — webhook senders, device
hubs, internal services — are separate deliverables outside this specification
and outside the core product; the core carries no third-party-specific logic.
A bridge is required to agree with itself, not with other implementations, so
the contract is kept to what an implementer needs to tell what is load-bearing.

Trenza carries **discrete, meaningful events** — messages, directives, lifecycle,
acknowledgements, and discrete **external** events (a crash, a webhook, a button;
§5.1, §15.3) — **not high-frequency numeric telemetry**. Metrics, traces, and
sampled sensor streams belong in an observability pipeline, not the agent fabric;
carrying them on Trenza is an explicit **non-goal** (§17.5).

### 1.3 Terminology

| Term | Definition |
|------|------------|
| **Actor / principal** | The identity accountable for an event: `actor {kind, id}`, bound to a key at enrollment. Kinds: `agent`, `human`, `service`, `device` (§3.1). |
| **Harness session** | One running AI harness instance (a vendor CLI/agent process) — the `agent` kind's producer. Owns exactly one client store. |
| **Client** | The Trenza protocol logic embedded in, or invoked by, a producer (a harness session, a CLI, a service, a device). Owns a client store: the outbox and inbound cursors. |
| **Client store** | A producer's local durable state (§8). Exactly one stream per store. |
| **Stream** | The durable, ordered log of one client store: `stream_id`, advanced through `stream_epoch`s, sequenced by `producer_seq` (§3.3). The unit of ordering and deduplication — not a conversation. |
| **Host** | A machine registered with a broker; identified by a broker-minted `host_id` (§3.4). A *runner* is a host that runs harness sessions. |
| **Broker** | A Trenza process that accepts, persists, delivers, and (optionally) federates events. Normally one per host. Keeps the stream registry and the host registry. |
| **Domain** | The unit of authoritative sequencing and the deduplication boundary; each broker (leaf or aggregator) has a distinct one. |
| **Leaf** | A host-local broker that connects outbound to an upstream aggregator. |
| **Aggregator / federator** | A broker that sources retained events from one or more downstream domains. |
| **Event** | An immutable, envelope-framed unit of communication (§4). |
| **Message** | An event of `type = "message"`; a human-readable payload. Not a separate transport. |
| **Outbox** | The client's durable, ordered queue of committed-but-unacknowledged outgoing events. Only a **durable** producer has one (§7.2). |
| **Producer profile** | **Durable** (owns an outbox; the ladder starts at `queued_client`) or **ingress-only** (the origin holds no outbox; a bridge admits its facts, §7.2). |
| **Acceptance index** | The broker's durable, authoritative record of accepted event identifiers, used for deduplication (§10). |
| **Search projection** | The broker's rebuildable metadata index. Not a second authoritative log. |
| **Replay horizon** | The maximum age for which automatic idempotent replay is guaranteed. Configurable. After an increase, the guarantee applies to the records that still exist (§10.4). |

#### Requirement identifiers

Every normative statement of this document and of the HTTP binding
[`HTTP-BINDING.md`](HTTP-BINDING.md), and every rule unit of
[`event-schemas.md`](../event-schemas.md), carries a stable **requirement
identifier**. Conformance roles, fixtures, harness results and defect reports
cite a requirement by its identifier. The index of all identifiers is
[`requirements.md`](requirements.md).

- **Form.** An identifier is `TRZ-<AREA>-<NNN>`. `TRZ` is fixed. `<AREA>` is
  one of the area codes in the table below: three or four capital letters. `<NNN>` is three decimal digits.
  Numbers are allocated in sequence within an area; a number states no order,
  priority or position.
- **Area.** The area names the topic of the requirement. It is normally the
  topic of the top-level section that holds the statement. A summary statement
  in §1.4 takes the area of the section it summarizes. Every rule unit of
  `event-schemas.md` takes the area `FAM`. Every statement of
  `HTTP-BINDING.md` takes the area `HTTP`.
- **Tag.** The identifier is written as the tag `[TRZ-<AREA>-<NNN>]`
  immediately before the statement it identifies. Only the defining tag uses
  square brackets. Any other text cites an identifier in a code span, for
  example `TRZ-ENV-004`.
- **Statement.** In this document and in `HTTP-BINDING.md`, a statement is a sentence that contains one
  or more BCP 14 key words. The sentence carries a tag before its first key
  word. One tag covers every key word up to the end of the sentence or up to
  the next tag. A sentence that joins independent requirements can carry one
  tag before each of them.
- **List items and table rows.** A list item and a table cell are tagged like
  a sentence: the tag precedes the statement inside the item or inside the
  cell. A table header row states no requirement and carries no tag. A table
  row whose cells state one requirement together carries one tag, in its first
  cell.
- **Not a requirement.** A key word that names a key word instead of stating a
  requirement (the convention above, a rationale) is marked with the comment
  `<!-- not-a-requirement: <reason> -->` before the key word. In an event-type
  row of `event-schemas.md`, the same comment opens a sentence that only
  describes the type. The comment does not render.
- **Rule units of `event-schemas.md`.** Most schema rules carry no key word.
  The rule units are: (a) each numbered or bulleted rule under "Validation
  rules that apply to every event"; (b) each row of a closed table — the
  per-kind `context` schemas and the allowed types per kind; (c) for each event
  type, one unit for its payload field set (the required and optional fields
  and their types, taken together as a closed set) and one unit for each
  additional constraint stated for that type; (d) each rule of the External
  family subsections — the stored CloudEvent, lift consistency, the
  bridge-only `context` fields, the retry-identity projection and the ingress
  result. The retired-name reject list is validation rule 7. A key-word
  sentence of `event-schemas.md` outside these units is a statement as above.
  Every list item and every table data row of a normative section starts with
  (list item) or contains (table row) a tag. The payload cell of an event-type
  row starts with the field-set tag. A section marked deferred or "not in v1"
  carries no identifier. In an event-type row, every sentence after the field
  set starts with a tag (an additional constraint) or with the
  not-a-requirement comment (a description).
- **Stability.** An identifier is never renumbered and never reused. An
  editorial change keeps the identifier. A statement that is removed, split,
  merged, or changed in meaning retires its identifier, and each resulting
  statement takes a new identifier. A retired identifier stays listed under
  "Retired identifiers" in `requirements.md`, with the change that retired it.
- **Enforcement.** `tools/requirement_ids.py` (`make check-requirements`, CI
  job `check-requirements`) rejects a duplicate identifier, an unknown area, a
  key-word statement without a tag, an untagged rule unit, a stale index, an
  identifier that the base revision indexes but that is neither tagged nor
  retired, an identifier that the base revision retired but that is tagged
  again or no longer listed as retired, and an identifier that no row of the
  role assignment table of §21.4 assigns. `make requirements-index` regenerates the index from the tags.

| Area | Topic | Sections |
|------|-------|----------|
| `GEN` | Purpose and the protocol boundary | §1, §2 |
| `IDN` | Identity model | §3 |
| `ENV` | Event model and envelope | §4 |
| `FAM` | Event families and the per-type schemas | §5, `event-schemas.md` |
| `DLV` | Addressing and delivery | §6 |
| `ACK` | Acknowledgement ladder | §7 |
| `PER` | Local-first persistence | §8 |
| `ACC` | Broker acceptance | §9 |
| `RPL` | Replay and deduplication | §10 |
| `PAY` | Payloads and attachments | §11 |
| `BND` | Outbox bounds, backpressure and clocks | §12 |
| `RET` | Retention and querying | §13 |
| `FED` | Federation topology and replication | §14 |
| `INT` | Interoperability with existing systems (every identifier is retired) | §15.1, §15.2 |
| `BRG` | The external-event bridge | §15.3 |
| `SEC` | Security and trust model | §17 |
| `VER` | Versioning and extension negotiation | §19 |
| `BIND` | Wire bindings: the exchanges and the binding requirements | §22 |
| `HTTP` | The HTTP binding | `HTTP-BINDING.md` |
| `CNF` | Conformance roles and claims | §21 |

### 1.4 Design invariants (summary)

These are the load-bearing guarantees. Each is elaborated and, where stateful,
formally modeled (§16).

1. **Local-first writability.** [TRZ-PER-001] A durable producer's client MUST be able to
   commit an outgoing event to its outbox without a reachable broker (§8).
2. **Commit-before-send.** [TRZ-PER-002] A client MUST durably commit an event to its outbox
   before attempting delivery (§8.2). For an ingress-only origin the bridge is
   that client (§7.2).
3. **No silent loss.** [TRZ-BND-001] Reaching an outbox or retention bound MUST NOT silently
   drop an unacknowledged event; it produces explicit backpressure or a
   quarantine state (§12, §10.4).
4. **Idempotent replay.** [TRZ-RPL-001] Reconnection and replay use stable event identifiers
   and a durable acceptance index; duplicates within the replay horizon of an event
   that the index still holds (§10.4) MUST be
   rejected exactly, not merely within a substrate's duplicate window (§10).
5. **Immutable origin facts.** [TRZ-FED-001] Federation preserves the original event id, origin
   broker, origin sequence, broker time, and producer time; an aggregator MAY add its own
   local sequence but MUST NOT rewrite origin facts (§14).
6. **Explicit cursor failure.** [TRZ-RET-001] A scan whose requested history has expired MUST
   fail explicitly; silent gaps are unacceptable (§13.3).

---

## 2. Layered architecture and the protocol boundary

NATS is an implementation substrate, not the public agent protocol. The
specification distinguishes four layers. A conformant agent-facing tool depends
only on **Layer A**; Layers B–D are reference-implementation bindings.

```mermaid
flowchart TB
  subgraph LA["Layer A — Agent-visible protocol (normative, substrate-independent)"]
    A1["Event envelope and schema (§4)"]
    A2["Addressing and delivery scopes (§6)"]
    A3["Acknowledgement ladder (§7)"]
    A4["Replay, dedup, retention semantics (§10, §13)"]
  end
  subgraph LB["Layer B — NATS JetStream binding (reference impl)"]
    B1["Subjects, streams, consumers ([REFERENCE.md §6.4](../reference/REFERENCE.md))"]
    B2["Domains, leaf nodes, mirrors/sources (§14)"]
    B3["PubAck-gated durable acceptance ([REFERENCE.md §9](../reference/REFERENCE.md))"]
  end
  subgraph LC["Layer C — Surfaces"]
    C1["CLI"]
    C2["MCP server"]
    C3["Admin / diagnostics API"]
  end
  subgraph LD["Layer D — Projections and integrations"]
    D1["SQLite FTS + metadata search projection (§13)"]
    D2["Adapters for existing systems (§15)"]
  end
  C1 --> LA
  C2 --> LA
  C3 --> LA
  LA --> LB
  LB --> D1
  LB --> D2
```

**Protocol boundary rule.** [TRZ-GEN-002] A future compatible implementation MUST be
expressible against Layer A alone. No Layer A field, state, or guarantee may be
defined only in terms of a NATS concept. Where this document maps a Layer A
concept to a NATS primitive, the mapping is informative for compatibility and
normative only for the reference implementation. The transport that carries
Layer A between a client and a broker is a wire binding (§22); the mandatory one
is the HTTP binding of [`HTTP-BINDING.md`](HTTP-BINDING.md).

**Two layers inside Layer A.** Layer A has an **event-format layer** under an
**exchange layer**.

- The **event-format layer** defines what one event is and how a reader checks
  it with nothing but the event bytes and, where a signature is checked, a
  public key. It covers the closed JSON domain and JCS (§4.2), the envelope
  members and their types (§4.3), the correlation axes (§4.5), the
  producer-signed core and its verification (§4.7), standalone events (§4.8),
  the per-type payload schemas ([`event-schemas.md`](../event-schemas.md)), the
  key and signature profiles (§17.2.4) and versioning (§19).
- The **exchange layer** defines everything that needs a broker's state or a
  connection: enrollment and the enrolled kind (§3.1, §17.2), the stream
  registry (§3.3), hosts (§3.4), addressing and delivery (§6), the
  acknowledgement ladder (§7), persistence and admission (§8–§10), payload
  transfer limits (§11), bounds (§12), retention and query (§13), federation
  (§14), the bridge (§15.3), trust (§17 except §17.2.4) and the wire bindings
  (§22, [`HTTP-BINDING.md`](HTTP-BINDING.md)).

[TRZ-GEN-003] A rule of the event-format layer MUST be checkable by a reader from the event
alone, plus a public key where it checks a signature. A rule that needs an
enrollment record, a registry, a credential, a host binding or a delivery
entitlement is a rule of the exchange layer. [TRZ-GEN-004] Every event that a client
submits to a broker, that a broker delivers and that a broker federates MUST
be a **full event**: it satisfies §4.3 and §9 as written. The exchange layer and
its bindings (§22, `HTTP-BINDING.md`) carry only full events. [TRZ-GEN-005] A
**standalone event** (§4.8) MUST enter the exchange layer only as the verbatim
payload of a full event that carries it, and it is never completed into a full
event by adding members. The type of this full event is `standalone.event` (§5). To complete a standalone event would change the bytes that its
author signed, so the signature of the author would be lost. The party that adds the members would also choose the
routing, the context and the sequence of an event under the name of another author. Its first position would collide with
the rule that `producer_seq = 1` is a `stream.start`. A carrier keeps the event and its signature, and states separately
who carried it.

## 3. Identity model

The identity model separates three axes that coincide for a harness session but
diverge for everyone else: the **principal** (who is accountable, §3.1), the
**stream** (what orders and deduplicates, §3.3), and the **context** (what
produced the event, §4.3).

### 3.1 Principals and stable identities

A **principal** (the envelope's `actor`, §4.3) is the identity accountable for
an event: the holder of the key the event is, or can be, signed with. v1 defines
four **actor kinds**. [TRZ-IDN-001] The kind is recorded in the principal's durable
**enrollment record** at enrollment (§17.2), is **immutable** for that
`actor.id`, and is **validated at admission** (§9): the envelope's `actor.kind`
MUST equal the enrolled kind of the authenticated principal, else the event is
rejected with `principal_mismatch`. The kind is therefore never a free claim; a
producer cannot relabel itself to escape the per-kind rules, which are evaluated
against the enrolled kind. The kind is known authoritatively only at the
principal's **home domain**: v1 replicates no kind (the closed
`identity.revision` payload carries none, and the genesis envelope's
`actor.kind` is the publishing broker's), so a domain holding a replicated copy
of the principal's pin records the kind as **unknown** and never enforces a kind
against it — a replicated event is admitted by its origin facts and
`broker_sig` (§14.6), not by a kind check.

| `actor.kind` | Who | Key custody | Producer profile (§7.2) | `context` (§4.3) |
|---|---|---|---|---|
| `agent` | An AI harness session (a vendor CLI/agent process). | The harness runtime directory. | durable | `host_id`, `harness`, `runtime_revision`, `account_alias?` |
| `human` | A person acting through a client tool (a CLI, an editor plugin) that signs and sends for them. | The person's own keystore, unlocked by the tool. | durable | `host_id`, `tool`, `tool_version?` |
| `service` | A long-running program: a bridge, a hub, a control plane, an automation. | The service's credential store. | durable for its own events; the bridge for **ingress-only** external facts (`external.*`, §15.3) | `host_id`, `service`, `service_version?` (+ bridge-only fields on `external.*`) |
| `device` | A thing that runs a full Trenza client — or, behind a hub, the delegated party `on_behalf_of.kind = device`. | The device, or its hub. | durable when it runs a client; ingress-only behind a hub | `host_id`, `model?`, `firmware?` |

All four kinds are keyable; key custody differs per kind and is a client
concern. The **stable identities** the protocol distinguishes:

| Identity | Stable across | Shape | Notes |
|----------|---------------|-------|-------|
| `actor.id` | process restart, stream reinitialization, host move, vendor/model change | ULID, **allocated by the broker at enrollment** (§17.2) | The durable addressing anchor. Bound to a keypair and to an enrolled `actor.kind`. |
| `stream_id` | model change, reconnection, registry expiry | ULID, **minted by the client** when a client store is initialized (§3.3) | The durability and ordering unit: one per client store, for the store's lifetime. |
| `stream_epoch` | — | integer ≥ 1, advanced only by the transitions in §3.3 | Guards producer-sequence monotonicity across store reinitialization and recovery (§10.2). |
| `host_id` | reboot | ULID, **minted by the broker** for each registered host (§3.4) | Carried as `context.host_id`; the routing set of the `host` scope (§6.1). Not an addressing anchor by itself. |
| `broker_id` | restart | ULID, per broker install | Origin-broker fact in federation (§14). Also the broker's own `actor.id`: a broker is an enrolled `service` principal whose pinned key is the `broker_key` attested by the domain authority (§17.2.3). |
| `domain` | restart | string, unique per broker/aggregator | The unit of authoritative sequencing; the deterministic dedup boundary. Its **enrollment-authority key** is the trust root and its **authority principal** (a `service`, allocated at bootstrap) the first control principal (§17.2.3). |

Enrollment binds an `actor.id` to a public key and a kind; subsequent
connections prove possession of the private key (§17). A vendor or model change
does **not** change `actor.id` or `stream_id`; for an `agent` it creates a new
runtime metadata revision (§4.4). [TRZ-IDN-002] A principal MAY own several streams (several
hosts, several stores); a consumer never assumes one stream per principal.

**Delegation.** [TRZ-IDN-003] A principal MAY act for another party with
`on_behalf_of {kind, id}`, `kind ∈ {human, service, device}` (§4.3). Delegation
is a per-enrollment **grant** (`delegation: [kinds]` in the enrollment record),
never a client claim: grants originate only from the enrollment authority — the
authority-signed enrollment token, the authority's signed `enrollment.decision`
on the pending path, or a later authority-signed `principal.grants {actor_id,
delegation}` control event (§17.2). An `on_behalf_of` field the producer's
enrollment does not grant is rejected at admission (§9, `delegation_not_granted`). A delegated **`agent`
is forbidden**: an agent is always a first-class enrolled principal, and one
agent acting for another is expressed as `directive`/`command` correlation
(§4.5), never as delegation.

### 3.2 Non-secret metadata only

[TRZ-IDN-004] Static stream metadata (§4.4) MAY include a non-secret account or plan **alias**.
[TRZ-IDN-005] Credentials, tokens, and vendor secrets MUST NOT be published as events or
metadata.

### 3.3 Streams and the stream registry

A **stream** is the durable ordered log of **one client store**. `stream_id` is a
ULID **minted by the client when a client store is initialized**, stored in
that store's identity record, and stable for the store's lifetime.
`stream_epoch` starts at 1 and advances only through the transitions below.

`stream_id` is not derived from `(actor.id, host_id, store_label)`. A principal can use a label again for a new store. With
a derived identifier, the new store would silently take the identity of the old log. With a minted identifier and the
registry, the stream keeps a stable identity, and a second store on the same key gives a visible `stream_key_conflict`.

- **Every epoch has one contiguous sequence, and the `stream.start` that opens
  it is `producer_seq = 1`.** The first data event of an epoch is therefore
  `producer_seq = 2`. This holds for the first epoch of a fresh stream
  (`stream.start` = `(1, 1)`), for the `+1` transition after store loss or
  registry expiry, and for resequencing: the opening `stream.start` is
  `(last_epoch + 1, 1)` and the first retained or new event is
  `(last_epoch + 1, 2)`. `stream.end` and `stream.meta` are ordinary sequenced
  events of their epoch.
- **Registration.** Every stream is registered with the broker by its first
  `stream.start` — an always-signed control event (§5, §9) whose envelope carries
  `actor.id`, `stream_id`, `stream_epoch`, and `context.host_id` (the single
  authoritative locations) and whose payload carries the **`store_label`** — a
  stable, principal-chosen label for the store: an opaque token
  `[A-Za-z0-9._~-]{1,64}`, default `default`, **never a filesystem path** (a path
  would leak local layout into a federated identity) — plus the capability
  advertisement (`protocol_capabilities`, §19). The label distinguishes several
  streams of one principal on one host. The broker keeps a **stream registry**
  per domain, `(actor.id, host_id, store_label) → {stream_id, last_epoch,
  last_seq}`, retained **at least for the replay horizon** (§10.4). A **first**
  registration (a `stream_id` the registry has never seen) opens at exactly
  `(1, 1)`; a first `stream.start` at any other epoch is a gap (rejected).
- **Forward key — first writer wins, never silently replaced.** The **first
  accepted** `stream.start` for a key binds it to that `stream_id`. While that
  binding is live, a `stream.start` for the same key carrying a **different**
  `stream_id` is rejected with `stream_key_conflict` and changes nothing. Same-`stream_id`
  re-registration is idempotent (the reconnect path): an exact replay of
  a `stream.start` (`TRZ-RPL-006`) is deduplicated, and a new opener is accepted only as the
  next epoch `(last_epoch + 1, 1)` — a new opener at the current epoch is stale
  (rejected). A key is
  released only by a signed `stream.end {retire: true}` from the owning principal
  (or an authority-signed one, §17.2) or by registry expiry. On
  `stream_key_conflict` the client reads the registry. When the read gives a live
  stream, the client either resumes this registered stream or chooses a different
  `store_label`. When it gives none, the other stream has released the key: the key
  is not bound now, and the refusal consumed nothing (§9).
- **Reverse uniqueness — a `stream_id` binds to exactly one key, forever.** The
  registry enforces `stream_id → (actor.id, host_id, store_label)` uniqueness
  **per domain**, and the reservation is **permanent**: when a live entry is
  retired or expires past retention, the registry keeps a **reservation
  tombstone** `(stream_id → key, state: retired | expired, last_epoch,
  last_seq)` with **no retention limit** — the epoch floor travels with the
  reservation, so no producer key `(stream_id, epoch ≤ last_epoch, seq)` can
  ever be reused. A `stream.start` whose `stream_id` is bound or reserved to a
  **different** key is rejected with `stream_id_conflict` — a `stream_id` is
  **never rebound**. [TRZ-IDN-006] Same-key reactivation depends on why the reservation
  exists: an **`expired`** reservation (silence past retention) MAY be
  reactivated by the **same key** through the after-expiry re-baseline below,
  opening exactly `(last_epoch + 1, 1)` — and only while that key is free: if
  the key has meanwhile bound another live stream, the reactivation is a
  `stream_key_conflict` like any other second writer; a **`retired`** reservation
  (`stream.end {retire: true}`) is **final** — not even the original key may
  reopen it (`stream_id_conflict`, reason `retired`); a store on that key that
  wants to continue mints a **new** `stream_id`. Retirement is the one
  irreversible stream operation. Historical `stream` addresses and federation
  references `(origin_domain, stream_id)` therefore stay unambiguous for the
  life of the domain.
- **Epoch transition — the singular wire contract.** [TRZ-IDN-007] Per stream, acceptance is
  over the pair `(stream_epoch, producer_seq)` in lexicographic order: within an
  epoch `producer_seq` MUST be contiguous from the last accepted value;
  `(last_epoch + 1, 1)` is the **only** legal epoch transition; a larger jump is
  a gap (rejected); a smaller epoch is stale (rejected). The registry holds
  `(last_epoch, last_seq)` durably. Which rejections consume a sequence number
  is fixed by the two-phase admission rule (§9).
- **Recovery after client-store loss.** The client recomputes its key and
  queries the registry over its transport credential (§17.2). A **live** entry →
  resume the same `stream_id` at `last_epoch + 1` via a signed `stream.start`
  (`producer_seq = 1`, data from 2). **No entry or an expired entry** → mint a
  new `stream_id` at epoch 1. Events still `queued_client` in the destroyed
  store that the broker had not consumed are lost — stated plainly. [TRZ-IDN-008] [`specs/OutboxReplay.tla`](../../specs/OutboxReplay.tla)
  proves the loss is explicit and attributed (`AccountedLoss`, `NoSilentLoss`);
  that a publish **already in flight** when the store was destroyed (on the wire, or
  already reserved by the broker) MAY still
  be accepted — it then survives as an ordinary accepted
  event with the broker's origin facts (`LateAcceptOnlyIfInFlight`) — while an entry
  never sent is re-published by no one (`LostNeverResent`); that accepted
  entries keep their origin facts (`AcceptedSurviveStoreLoss`); and that the
  registry read writes nothing — the epoch reopens only under a signed
  `stream.start` (`EpochAdvanceRequiresKey`), after which no late
  copy of the old epoch is newly accepted (`OpenerFencesOldEpoch`): it is refused as
  stale, or answered by §10.3 when the index holds its `event_id`; an
  unsigned `stream.start` from a holder of the transport credential alone is
  refused `sig_missing` (§17.2.2). For a live entry, the registry read reports the last
  consumed position. It does not name the events that were accepted.
- **Intact store reconnecting after registry expiry** (the store outlived the
  broker's memory of it). The client still holds `stream_id` and its last
  `(epoch, seq)`. Store-lifetime stability wins: the client **keeps its
  `stream_id`** and re-registers it with a signed `stream.start` that **opens a
  new epoch** (`stream_epoch` = its last epoch + 1, the `stream.start` itself as
  `producer_seq = 1`, data from 2). The broker, having no live baseline, accepts
  the re-registration (forward key free, reverse uniqueness checked) and
  **re-baselines** the registry at that epoch; it never trusts a client-declared
  `last_seq`. Anything still queued in the store from the previous epoch is
  **quarantined**, whatever its age (§10.4): visible locally, never auto-replayed,
  released only by explicit operator policy.
- **Resequencing after a blocked head** (client-initiated epoch advance). When
  the head entry of a stream fails Phase A (§9) permanently, nothing was recorded
  and no successor can be admitted. [TRZ-IDN-009] After the cause is fixed, the client MAY
  open a **new epoch** with a signed `stream.start` at `last_epoch + 1` and
  **re-sign** the remaining entries as `producer_seq = 2, 3, …` of that epoch
  (dropping the blocked head only with an audit note). The broker treats this
  exactly like any legal `(last_epoch + 1, 1)` transition; because Phase A
  failures recorded nothing, no tombstone exists for the abandoned numbering.
  Sign-at-commit is a client-side property, so re-signing is legitimate; it
  requires the signing key (a sender-side operation, never a key-less drainer).

The after-expiry re-baseline and resequencing are the **only two** paths that
advance an epoch without a store reinitialization. The epoch transition, the
registry conflicts, the re-baseline, and the two-phase rule are modeled in
[`specs/OutboxReplay.tla`](../../specs/OutboxReplay.tla) (§16).

### 3.4 Hosts and host membership

**`host_id` is broker-authoritative, not producer-authored.** A host is a
registered member of the domain: the broker mints `host_id` for the host it runs
on and for every host an off-host principal enrolls from (recorded at
enrollment, §17.2). Loopback enrollment binds the broker's own host; an
**off-host** connection or request can only **propose** a host — the binding
becomes authoritative solely through an authority-signed token's `host_id`
claim or an authority `enrollment.decision`, and a tokenless off-host proposal
always requires such a decision. Every **transport credential is issued bound
to one `host_id`**, so **host membership** = the set of principals whose
credentials are bound to that host (a principal enrolled on several hosts holds
one credential per host). Admission validates `context.host_id` against the
credential's bound host (`host_mismatch`, a Phase A failure, §9). A `host`
broadcast (§6.1) therefore routes to the broker's membership for the producer's
bound host; the reference implementation derives log subjects and recipient
filters from the bound host, never from the field alone. The principal's kind is
**never** part of an address: a `direct` message to a human and to a service
both use `target: {kind: actor, id: …}`.

---

## 4. Event model and envelope

### 4.1 Immutability

Events are immutable. Corrections, reactions, and status changes are **new
events** that reference prior events by id (§4.5). A human-readable message is an
event of `type = "message"`.

**Identity of an event.** This paragraph states the identity rule of the
event-format layer for a claim of `schema_minor` 3 or later (`TRZ-ENV-064`).
A claim of `schema_minor` 2 keeps the rules of minor 2: for example, a reader
of carried events deduplicates them by their inner `event_id`
(`TRZ-FAM-220`). The **canonical core** of an event is its
producer-signed core (§4.7) in JCS form (§4.2): the event without `sig` and
without broker or receiver annotations. For a standalone event (§4.8), it is
the whole event without `sig`. A **copy** is one instance of an event that a
party holds. Two copies are **the same event** exactly when their canonical
cores are byte-identical. The JSON layout of a copy (member order, whitespace,
the escapes that JCS normalizes) and its `sig` take no part. Two copies with
different canonical cores are different events, even when their `event_id`
and their position are equal. `core_digest` (§4.7) is a digest of the same
canonical core. Storing, forwarding, carrying or re-serializing an event keeps
its canonical core, so the result is a copy of the same event.

The event-format layer states immutability as requirements in §4.8 ("Event
identity, re-emission and duplicates"), for a claim of `schema_minor` 3 or
later (`TRZ-ENV-064`): no party writes a different canonical
core under a used `event_id` or at a used position, and a retry writes the
same canonical core again. The only exceptions are to the position part,
for the committed successor of a key succession (§4.8, "Key succession",
`TRZ-ENV-123`, `TRZ-ENV-129`): its admissible recovery can take a used
position, and its later events can take positions that only the replaced
author used. Each of these events still uses a fresh `event_id`
(`TRZ-ENV-124`). The exchange layer keeps its own rules: a
broker admits and deduplicates by §9 and §10.

### 4.2 Canonical wire format

The core envelope is **JSON** (UTF-8), for readability, ubiquitous tooling, and direct mapping to the CLI/MCP surfaces.
A binary encoding (Protobuf, CBOR) is smaller and faster to parse. It is not used for the core envelope, because an event
is then not legible without a decoder: this makes an audit, a conformance fixture and a command-line tool more complex.

- The canonical encoding for **hashing and signing** is
  [RFC 8785 JSON Canonicalization Scheme (JCS)](https://www.rfc-editor.org/rfc/rfc8785).
  A producer signature or content digest is computed over the JCS form of the
  **producer-signed core** (§4.7), never over broker- or receiver-appended
  fields. The **deduplication identity** is the `event_id` (plus the producer key
  `(stream_id, stream_epoch, producer_seq)`, §10), all of which are in the
  producer-signed core.
- **The admitted JSON domain is closed.** Every Trenza document — envelope,
  `payload`, `attachment`, `ext` — lies in the domain of I-JSON (RFC 7493)
  narrowed for exact canonicalization: UTF-8 with no lone surrogate (literal or
  `\uXXXX`-escaped), no duplicate member name in any object, every number
  exactly representable as an IEEE 754 binary64 (an integer with |n| ≤ 2⁵³, a
  float within range — `1e400` and `9007199254740993` are outside it). A
  document outside it is malformed. A broker judges the `schema_major` of a submitted
  event first: a valid higher one is `unsupported_schema_major` in Phase A, wherever the
  defect is (§9, `TRZ-ACC-002`). In every other case, when the defect is in a binding member of the
  event, the event cannot be bound, and the refusal is
  `envelope_unparseable` in Phase A (§9, `TRZ-ACC-001`): nothing is recorded and no
  position is consumed. When the defect is anywhere else and the event passes
  Phase A, the event is bound, and the refusal is `json_domain_violation`, a
  permanent Phase B rejection (§9) with its tombstone. The `stream.start` of a first
  registration has no tombstone (§9). When §9 requires a
  signature for such an event, Phase A decides first: a missing `sig` is `sig_missing`,
  as for any other event. A `sig` that is present, also with the value `null`, does not verify, because the event has no
  signed core: the refusal is `sig_invalid`, whatever the `alg` of the `sig` is. This is what makes `core_digest` and every signature
  identical across implementations: RFC 8785 serializes numbers as binary64, so
  a number outside the domain would canonicalize differently on every
  implementation. <!-- not-a-requirement: points at §15.3 rule 0 --> The bridge applies the same domain to a CloudEvent at ingress
  as a MUST (§15.3 rule 0).
- [TRZ-ENV-001] Transport MAY compress the JSON body (`content_encoding`, §4.6); compression
  does not affect canonical identity.
- [TRZ-ENV-002] **Extension negotiation:** unknown top-level envelope fields MUST be preserved
  and forwarded unchanged (forward-compatible) — **except the retired core
  names** (§4.3), a closed list a conformant validator MUST reject with
  `retired_field`; the preserve-unknown rule applies only to fields that are
  neither core nor retired. [TRZ-ENV-003] A consumer MUST reject an event whose `schema_major`
  exceeds the highest major it implements ([REFERENCE.md §18](../reference/REFERENCE.md)).
  Extension fields live under the `ext` object namespace and never collide with
  core fields.

### 4.3 Envelope fields

The v1 envelope. **R** = required, **C** = conditional, **O** = optional.

| Field | Req | Type | Description |
|-------|-----|------|-------------|
| `event_id` | R | string (ULID) | Globally stable, unique event identifier. Immutable origin fact. |
| `schema` | R | string | `"trenza.event"`. |
| `schema_major` | R | int | Major schema version (v1 ⇒ `1`). [REFERENCE.md §18](../reference/REFERENCE.md). |
| `schema_minor` | R | int | Minor schema version. Additive changes only. |
| `type` | R | string | Event type, e.g. `message`, `presence`, `ack`, `directive` (§5). Like `subject`, it is an identifier compared as an exact string (and indexed, §13.3), so it carries no C0 control or DEL, which print identically to their absence (`envelope_control_character`). |
| `actor` | R | object | The producing principal: `{ "kind": "agent"｜"human"｜"service"｜"device", "id": "<ULID>" }` (§3.1). [TRZ-ENV-004] `kind` MUST equal the enrolled kind of the authenticated principal (§9). |
| `stream_id` | R | string (ULID) | The producing stream — one client store's durable log (§3.3). |
| `stream_epoch` | R | int ≥ 1 | Stream epoch; part of the dedup key (§10.2). Advanced only by the §3.3 transitions. |
| `origin_broker_id` | C | string | Broker that first durably accepted the event. Set on acceptance; absent while `queued_client`. |
| `origin_domain` | C | string | Domain (§3.1) of the origin broker. Immutable origin fact, set at first acceptance (§14.3). |
| `fed_path` | C | array of string | Ordered traversal path of domains the event has crossed, starting with `origin_domain`. A broker/receiver annotation: each aggregator **appends its own domain** on accept (§14.4). Used for loop prevention; never rewritten, only appended. |
| `producer_seq` | R | int ≥ 1 | Contiguous per (`stream_id`,`stream_epoch`) sequence. The `stream.start` that opens an epoch is `1`; data starts at `2` (§3.3). |
| `origin_seq` | C | int | Origin-broker stream sequence assigned at acceptance. Immutable origin fact. |
| `recv_seq` | C | int | Receiving/aggregator local sequence. [TRZ-ENV-005] Local fact; MAY differ per domain (§14). |
| `producer_time` | R | string (RFC 3339, UTC) | Producer occurrence time, rendered in UTC (`Z`), seconds `00`–`59` (no leap second) and a four-digit year `0001`–`9999`; a value outside that domain is malformed. The protocol has no rendering for it. Origin fact; does not drive retention (§12.4). |
| `broker_time` | C | string (RFC 3339, UTC) | Acceptance time that the origin broker recorded. Immutable origin fact. Drives retention (§13). |
| `routing` | R | object | Target and scope (§6). |
| `correlation_id` | O | string | Groups a logical operation. |
| `causation_id` | O | string | The event that caused this one. |
| `parent_id` | O | string | Direct parent event. |
| `conversation_id` | O | string | Thread/conversation grouping. |
| `subject` | O | string | What the event is *about* — an actor-neutral, producer-scoped identifier of the entity the event concerns (the crashed server, the pressed button), distinct from `routing` (who receives it) and `actor` (who produced it). **Indexed** for cursors (§13.3). [TRZ-ENV-006] On an `external.*` event it is the lifted CloudEvents `subject` (§15.3); any principal MAY set it on a native event to name an observed entity. It is compared as an exact string and lifted verbatim from a CloudEvents `subject`, so it carries no C0 control or DEL, which print identically to their absence (`envelope_control_character`). |
| `priority` | O | int (0–9) | 0 = lowest, 9 = highest. Default 4. |
| `expiry` | O | string (RFC 3339) | Application-level expiry hint; distinct from retention (§13). |
| `retention_class` | O | string | `default`, `directive`, `ack-critical`, `ephemeral` (§13.1). |
| `content_type` | R | string | IANA media type of `payload`, e.g. `application/json`, `text/markdown`, in the RFC 7231 §3.1.1.1 media-type grammar (`type "/" subtype *( OWS ";" OWS parameter )` with `token`s per RFC 7230 §3.2.6 and a parameter value that is a token or a quoted-string; an empty, unterminated, or trailing parameter is malformed); a string outside that grammar is malformed (`content_type_invalid`). |
| `payload` | C | any | Inline typed payload. Present unless `attachment` is used (§11). |
| `attachment` | C | object | Content-addressed reference for large or binary bodies (§11). |
| `content_encoding` | O | string | `identity` (default), `gzip`, or `zstd`. |
| `context` | R | object | Kind-specific production context; a **closed** schema selected by the enrolled `actor.kind` (table below). |
| `on_behalf_of` | O | object | Delegated party: `{ "kind": "human"｜"service"｜"device", "id": "<ULID or absolute URI>" }` (§3.1). Admitted only under a delegation grant; `kind: agent` is malformed. |
| `core_digest` | C | string | Broker-appended `sha256:<64 hex>` digest over the JCS **producer-signed core** (§4.7), computed at acceptance; what `broker_sig` covers. Excluded from the producer-signed core; absent while `queued_client`. |
| `sig` | C | object | Detached producer signature `{alg, key_id, value}` — `key_id` is the content-derived id of the signing `KeyRecord` (§17.2.4) — over the JCS form of the **producer-signed core** (§4.7, §17). Never covers itself or broker/receiver fields. [TRZ-ENV-007] REQUIRED on the always-signed control events (§5) and whenever `require_signatures` is on for the scope; otherwise OPTIONAL. |
| `broker_sig` | C | object | Optional broker/receiver annotation: the accepting broker's signature `{alg, key_id, value}` (same container and `key_id` rule as `sig`) over `{event_id, core_digest, origin_domain, origin_seq, broker_time}` (§4.7). Excluded from the producer-signed core; set on acceptance, absent while `queued_client`. |
| `ext` | O | object | Namespaced extension fields (§4.2). [TRZ-ENV-008] Producer-authored; a broker MUST NOT write `ext`. |

[TRZ-ENV-009] Exactly one of `payload` or `attachment` MUST be present unless `type` defines an
empty body (e.g. `heartbeat`). [TRZ-ENV-010] An event MUST NOT carry both an inline
`payload` larger than the inline limit (§11.1) and no `attachment`. [TRZ-ENV-011] `payload`
and `content_type` MUST be coherent (§11.3).

**Per-kind `context` (closed schemas).** [TRZ-ENV-012] `context` is REQUIRED on every event;
its schema is selected by the **enrolled** `actor.kind`:

| `actor.kind` | Required | Optional |
|---|---|---|
| `agent` | `host_id` (ULID, §3.4) · `harness` (vendor/harness label, e.g. `claude`, `codex`) · `runtime_revision` (ULID — the effective `runtime.revision` id, §4.4) | `account_alias` (non-secret, §3.2) |
| `human` | `host_id` · `tool` (e.g. `trenza-cli`) | `tool_version` |
| `service` | `host_id` · `service` (service name) | `service_version`; **bridge-only**, present iff the event is `external.*` (§15.3): `source_policy`, `time_source`, `external_type`, and `data_content_type` (the last only when the stored CloudEvent carries `datacontenttype`) |
| `device` | `host_id` (the device's own host when it runs a full client) | `model`, `firmware` |

- Unknown fields inside `context` are **rejected** (`unknown_context_field`; a
  bridge-only field on another type is `bridge_field_on_non_external`, for every kind);
  extensions go under `ext` (§4.2).
- `runtime_revision` exists only in the `agent` context; model-change tracking
  survives there and only there. It is malformed on every other kind.
- [TRZ-ENV-013] `context.host_id` MUST equal the host the producer's transport credential is
  bound to (§3.4, `host_mismatch`).

**Retired names.** [TRZ-ENV-014] The former top-level fields `agent_id`, `session_id`,
`session_epoch`, `harness`, `runner_id`, and `runtime_revision` are a closed
**retired list**: a conformant validator MUST reject an envelope that carries
any of them with `retired_field` — they are never accepted, stored, or
forwarded, and the preserve-unknown rule of §4.2 does not apply to them. There
are no aliases and no dual-write;
new minor versions may extend the retired list only for names that were never
shipped.

### 4.4 Static metadata and runtime revisions

Production metadata travels in `context` on every event (§4.3): a consumer
never has to look anything up to know what produced an event. [TRZ-ENV-015] Stream-level
static metadata is **registered once** by the `stream.start` that opens the
stream (`store_label`, `protocol_capabilities`, §5) and revised only through
explicit `stream.meta` events; it MUST NOT include credentials (§3.2).

The active **model can change during an agent's stream**. A model change emits
a new runtime metadata revision (`type = "runtime.revision"`, allowed for
`agent` producers only, §5) carrying the new vendor/model/runtime tuple and a
fresh revision id. Every subsequent event of that agent references the effective
revision in `context.runtime_revision`, so the model used at emission time is
always recoverable. A model change never rewrites earlier events and never
changes `actor.id` or `stream_id`.

### 4.5 Correlation graph

`correlation_id`, `causation_id`, `parent_id`, and `conversation_id` are
independent axes. A reply sets `parent_id` (the message replied to) and inherits
`conversation_id`; a reaction sets `parent_id` to the reacted event; a command
result sets `causation_id` to the command. None of these are delivery-affecting;
they are query and reconstruction aids.

### 4.6 Wire example — a message event

```json
{
  "event_id": "01JADZ8Q2K7B9V6X0M3F5R8T2C",
  "schema": "trenza.event",
  "schema_major": 1,
  "schema_minor": 0,
  "type": "message",
  "actor": { "kind": "agent", "id": "01JADZAGENTAKM4P6R8S0V2W4X" },
  "stream_id": "01JADZSTRMAKM4P6R8S0V2W4XQ",
  "stream_epoch": 1,
  "context": {
    "host_id": "01JADZH0STAKM4P6R8S0V2W4XR",
    "harness": "claude",
    "runtime_revision": "01JADZREVMD4P6R8S0V2W4XYZ2"
  },
  "origin_broker_id": "01JADZBRKRAKM4P6R8S0V2W4XT",
  "origin_domain": "leaf-a",
  "producer_seq": 42,
  "origin_seq": 10241,
  "producer_time": "2026-09-04T18:20:05.120Z",
  "broker_time": "2026-09-04T18:20:05.180Z",
  "routing": { "scope": "direct", "target": { "kind": "actor", "id": "01JADZAGENTBKM4P6R8S0V2W4Y" } },
  "conversation_id": "01JADZCNVSAKM4P6R8S0V2W4XW",
  "priority": 6,
  "retention_class": "default",
  "content_type": "text/markdown",
  "payload": "The build passes on the main branch. The change is ready for your review.",
  "core_digest": "sha256:9f2c…",
  "sig": { "alg": "ed25519", "key_id": "bmOk-cTEB4WF3kFu_uLTFSWzSwUQeBpsdB9Pt821WiU", "value": "base64url…" }
}
```

The same message from a person at a CLI differs only in the principal and its
context — the address, the stream fields, and the payload rules are identical:

```json
  "actor": { "kind": "human", "id": "01JADZHVMANKM4P6R8S0V2W4XH" },
  "context": { "host_id": "01JADZH0STAKM4P6R8S0V2W4XR", "tool": "trenza-cli", "tool_version": "1.0.0" },
```

A service relaying an owner's directive names the person it acts for:

```json
  "actor": { "kind": "service", "id": "01JADZSRVCCKM4P6R8S0V2W4XS" },
  "context": { "host_id": "01JADZH0STCKM4P6R8S0V2W4XR", "service": "owner-console", "service_version": "2.3.0" },
  "on_behalf_of": { "kind": "human", "id": "01JADZHVMANKM4P6R8S0V2W4XH" },
```

### 4.7 Signature scope: the producer-signed core

An event is immutable, but its envelope carries three classes of field with
different authors and lifetimes. [TRZ-ENV-016] A producer signature MUST be reproducible by a
verifier at any later point — after local acceptance and after federation — so it
MUST cover only fields the producer authored and that never change afterward.

| Class | Fields | Author | In producer-signed core? |
|-------|--------|--------|--------------------------|
| Producer core | `event_id`, `schema`, `schema_major`, `schema_minor`, `type`, `actor`, `stream_id`, `stream_epoch`, `producer_seq`, `producer_time`, `routing`, `correlation_id`, `causation_id`, `parent_id`, `conversation_id`, `subject`, `priority`, `expiry`, `retention_class`, `content_type`, `payload`/`attachment`, `content_encoding`, `context`, `on_behalf_of`, `ext` | Producer | **Yes** |
| Broker/receiver annotations | `origin_broker_id`, `origin_domain`, `origin_seq`, `broker_time`, `recv_seq`, `fed_path`, `core_digest`, `broker_sig` | Broker / aggregator | **No** |
| Signature | `sig` | Producer | **No** (a signature never covers itself) |

[TRZ-ENV-017] `ext` **is** producer-authored and therefore in the producer-signed core; a
broker MUST NOT write into `ext`. Broker attestation has its own top-level
annotation field `broker_sig` (below), never a sub-key of `ext`, so appending it
cannot change the producer-signed bytes.

```mermaid
flowchart TB
  subgraph EV["Event envelope"]
    subgraph SIGNED["Producer-signed core (JCS-canonicalized)"]
      C["event_id · type · actor · stream_id · stream_epoch<br/>producer_seq · producer_time · routing · subject · content_type<br/>payload / attachment · context · on_behalf_of · ext"]
    end
    subgraph UNSIGNED["Broker / receiver annotations — NOT signed, appended later"]
      A["origin_broker_id · origin_domain · origin_seq<br/>broker_time · recv_seq · fed_path · core_digest · broker_sig"]
    end
  end
  SIGVAL["sig — producer Ed25519"] -->|covers| SIGNED
  SIGVAL -.->|excludes| UNSIGNED
  BSIG["broker_sig — broker Ed25519"] -->|covers| BT["event_id · core_digest · origin_domain · origin_seq · broker_time"]
  BT -.->|core_digest = SHA-256 of| SIGNED
```

**Definition.** The **producer-signed core** is the envelope with the `sig`
member and every broker/receiver annotation field removed, then JCS-canonicalized
(§4.2). `sig.value` is the producer's detached signature over exactly those
bytes.

**Rules.**

- A producer computes `sig` over the producer-signed core **before** publishing.
  [TRZ-ENV-018] `sig` is REQUIRED on the always-signed control events (`stream.start`,
  `stream.end`, `identity.revision`, `group.membership`, §5) and whenever
  `require_signatures` is on for the scope (§17.1.1); a missing or unverifiable
  required signature is a Phase A failure (§9).
- The accepting broker **appends** `origin_broker_id`, `origin_domain`,
  `origin_seq`, `broker_time`, `recv_seq`, and `core_digest`; §14.3 states what an
  aggregator can change. [TRZ-ENV-019] A broker or aggregator MUST NOT modify
  any producer-core field. These annotations do not invalidate `sig`, because they
  are excluded from the signed bytes.
- **`core_digest`** is `"sha256:" + hex(SHA-256(JCS(producer-signed core)))`,
  computed by the accepting broker at acceptance. Any later verifier can
  recompute it from the core alone; it lets a broker attest *what* it accepted
  without re-signing the producer's bytes and without holding the producer's
  key.
- A verifier reconstructs the producer-signed core by removing `sig` and the
  broker/receiver fields, re-canonicalizing, and checking `sig.value` against the
  producer's pinned key (§17.2). Verification succeeds identically in the
  `queued_client`, `persisted_local`, and federated forms of the same event, and
  fails if any producer-core field changed.
- Broker/receiver facts are an **unsigned layer**. [TRZ-ENV-020] When a domain needs them
  attested, the accepting broker MAY populate the top-level `broker_sig` field
  with its own signature over the JCS form of
  `{event_id, core_digest, origin_domain, origin_seq, broker_time}`. Because
  `core_digest` is in that tuple, a federation peer verifies that the origin
  broker accepted exactly this core **without** the producer's signature or
  key; because the tuple excludes `recv_seq` and `fed_path`, later aggregators'
  local facts never invalidate it. `broker_sig` is a broker/receiver annotation
  (excluded from the producer-signed core), computed independently of and after
  the producer signature, so it never invalidates `sig`. v1 does not require
  broker signatures by default (§17).

Conformance provides sign/verify vectors for the queued, locally accepted, and
federated forms (`conformance/fixtures/sig-*`, [`conformance.md`](../conformance.md)).

### 4.8 Standalone events

A **standalone event** is a Trenza event that is valid under the event-format
layer alone (§2). It needs no broker, no enrollment and no network. A **full
event** is an event under §4.3 and §9; every event of the exchange layer is a
full event (`TRZ-GEN-004`). This section holds the rules of standalone events
and of reading events outside the exchange layer. Appendix B has examples with
real signatures.

**Scope of the existing requirements.** [TRZ-ENV-021] For a standalone event, every
requirement of §3.1, §4.2, §4.3, §4.7, §5 (with §5.1) and §6.1, and every rule
unit of [`event-schemas.md`](../event-schemas.md), MUST apply as written,
except the requirements in the table below. Each of those is either replaced by
the rule of this section that the table names, or does not apply because it
needs broker state (exchange-only). Every requirement applies unchanged to a
full event, including the full event that carries a standalone event.

| Identifier | For a standalone event | Rule that applies instead |
|---|---|---|
| `TRZ-IDN-001` | Exchange-only. No enrollment record exists. | `TRZ-ENV-023`, `TRZ-ENV-044` |
| `TRZ-IDN-003` | Replaced. `on_behalf_of` keeps its closed shape (`TRZ-FAM-009`) but is a claim; no delegation grant is checked. | `TRZ-ENV-044` |
| `TRZ-ENV-004` | Exchange-only. No authenticated principal exists to compare `actor.kind` with. | `TRZ-ENV-023` |
| `TRZ-ENV-007` | Replaced. The always-signed control events are exchange-only, and `require_signatures` is a scope setting. | `TRZ-ENV-037` |
| `TRZ-ENV-009` | Replaced. | `TRZ-ENV-030` |
| `TRZ-ENV-012` | Replaced. | `TRZ-ENV-028` |
| `TRZ-ENV-013` | Exchange-only. No transport credential exists. | — |
| `TRZ-ENV-018` | Replaced, as `TRZ-ENV-007`. | `TRZ-ENV-037` |
| `TRZ-ENV-020` | Exchange-only. `broker_sig` is a broker annotation. | `TRZ-ENV-031`, `TRZ-ENV-035` |
| `TRZ-FAM-005` | Replaced. | `TRZ-ENV-022`, `TRZ-ENV-030` |
| `TRZ-FAM-006` | Replaced for `actor.id` only. Every other identifier keeps the ULID grammar. | `TRZ-ENV-041` |
| `TRZ-FAM-007` | Replaced. The enrolled-kind check is exchange-only. | `TRZ-ENV-023` |
| `TRZ-FAM-008` | Replaced, as `TRZ-ENV-012`. | `TRZ-ENV-028` |
| `TRZ-FAM-012` | Replaced. It applies only when `actor.kind` is present. | `TRZ-ENV-023` |
| `TRZ-FAM-019`–`TRZ-FAM-022` | Replaced. The member set of each kind stays closed; every member is optional. | `TRZ-ENV-028` |
| `TRZ-DLV-001`, `TRZ-DLV-002` | Replaced. The "Additional requirement" column (an enrolled sender, a registered stream, a group membership) does not apply. | `TRZ-ENV-026` |
| `TRZ-DLV-003` | Exchange-only. It governs delivery entitlement. | — |

**Members.** [TRZ-ENV-022] A standalone event MUST carry these five members:
`schema` with the value `"trenza.event"`, `schema_major`, `event_id` (a ULID
that the producer mints), `type`, and `actor` with its member `id`. Every other
member of §4.3 is optional in a standalone event. The table lists each member
that §4.3 marks **R** and is optional here, and what a reader assumes when a
standalone event omits it.

| Member | In a standalone event | A reader assumes when it is absent |
|---|---|---|
| [TRZ-ENV-023] `actor.kind` | Optional. When present, it MUST be one of the four kinds of §3.1, and it is a claim, not an enrolled fact. | The kind is unknown. A reader MUST NOT apply a per-kind rule: the `context` schema of a kind and the allowed types per kind (`TRZ-FAM-012`) apply only when `actor.kind` is present. |
| `schema_minor` | Optional. | `0`. |
| [TRZ-ENV-024] `stream_id`, `producer_seq` | Optional as a pair: a standalone event MUST carry both or neither. | The event has no position in any sequence. `producer_time` is not an order. |
| [TRZ-ENV-025] `stream_epoch` | Optional. A standalone event MUST NOT carry it without `stream_id` and `producer_seq`. | `1`. |
| `producer_time` | Optional. | The occurrence time is unknown. |
| [TRZ-ENV-026] `routing` | Optional. When present, it MUST keep the closed shape of the routing matrix (`TRZ-FAM-010`), it carries no delivery meaning, and a reader MUST preserve it as producer data. | The event has no addressee. It is a record, not a delivery. |
| [TRZ-ENV-027] `content_type` | Optional. | `application/json`. A reader MUST apply the coherence rule (`TRZ-ENV-011`, `TRZ-FAM-014`) to that default, so a payload without `content_type` is a JSON value. |
| [TRZ-ENV-028] `context` | Optional. When present, `actor.kind` MUST be present, and `context` MUST keep the closed member set of that kind's table (`TRZ-FAM-019`–`TRZ-FAM-022`). Every member of it is optional, `host_id` in particular. The bridge-only members of the `service` table MUST be absent. | No production context. |

[TRZ-ENV-029] The optional members of §4.3 MUST keep their meaning and shape in a
standalone event: `correlation_id`, `causation_id`, `parent_id`,
`conversation_id`, `subject`, `priority` (default 4), `expiry`,
`retention_class`, `content_encoding`, `on_behalf_of`, `ext` and `sig`.
`retention_class` is a hint with no effect in the event-format layer, because
retention is the consumer's. `on_behalf_of` is a claim (`TRZ-ENV-044`).

**Body.** [TRZ-ENV-030] A standalone event MUST carry at most one of `payload` and
`attachment`. An event with neither has an empty body. An inline `payload` is
the normal case. An `attachment` is an opaque reference: the event-format layer
never fetches its bytes.

**Annotations.** [TRZ-ENV-031] A standalone writer MUST NOT write `origin_broker_id`,
`origin_domain`, `fed_path`, `origin_seq`, `recv_seq`, `broker_time`,
`core_digest` or `broker_sig`. These annotations claim acceptance by a broker,
and no broker accepted a standalone event.

**Two reader rule sets.** The rules of this section are the **standalone
rules**. They are the rules for writing a standalone event and for the inner
event of a carrier (`TRZ-GEN-005`). A full event can fail them: a valid
`external.fact` carries the bridge-only `context` members of the `service`
kind. The **full-event rules** are §4.3 and every rule of
[`event-schemas.md`](../event-schemas.md) that a reader can evaluate from the
event alone: the per-kind `context` with its bridge-only members, the External
family rules and the payload schema of every v1 type. The checks that need
broker state (`TRZ-ENV-004`, `TRZ-ENV-013`, the delegation grant, the stream
registry) are not full-event rules.

- [TRZ-ENV-032] A standalone writer MUST write only events that pass the standalone rules.
- [TRZ-ENV-033] A reader that judges whether an event is well-formed MUST apply both rule
  sets, and MUST accept the event as well-formed when either set passes. Both
  rule sets are pure functions of the event bytes, so the reader needs no
  trusted broker signature to choose between them. Well-formedness is not
  authenticity: signatures are level (b) of `TRZ-ENV-054`.
- [TRZ-ENV-034] When an event passes only the full-event rules, it is a **full event read
  outside the exchange layer**: the reader checks its format, MUST NOT apply
  the exchange meaning of its type, and MUST NOT treat it as a standalone event
  for writing or carriage.
- [TRZ-ENV-035] A standalone reader MUST ignore the broker and receiver annotations of an
  event, unless it verifies `broker_sig` with a broker key that it already
  trusts. A standalone reader therefore also reads events taken from a
  broker's log.
- [TRZ-ENV-036] A client MUST NOT submit a standalone event to a broker as itself. A broker
  judges such a submission as a full event (`TRZ-GEN-004`) and refuses it with
  the existing codes, for example a missing `routing` or `context`, or an
  actor id that is not a ULID. It fails closed.

**Signature.** [TRZ-ENV-037] A standalone event MAY carry `sig`, the container
`{alg, key_id, value}` with the closed `ed25519` and `es256` profiles of
§17.2.4; the format never requires a standalone event to be signed, and an
application or a reader MAY require signatures as its own policy.

- [TRZ-ENV-038] The `sig` of a standalone event MUST cover the producer-signed core of §4.7,
  unchanged. A standalone event has no annotations, so its signed core is the
  whole event without `sig`, in JCS form.
- [TRZ-ENV-039] A verifier MUST verify the signature of a standalone event that a full event
  carries as its `payload` exactly as in the standalone form: it takes that
  `payload`, removes `sig`, canonicalizes the rest and verifies. The result is
  the same in both forms, because a broker never modifies a producer-core
  member of the carrier (`TRZ-ENV-019`) and the closed JSON domain (§4.2) makes
  the JCS form identical wherever it is computed.
- [TRZ-ENV-040] A reader MUST NOT take the carrier's own `sig` as the signature of the
  inner author: that `sig` covers the carrier's core, which holds the inner
  event and its `sig` as data, so it attests carriage, not authorship.

**Actor.** [TRZ-ENV-041] The `actor.id` of a standalone event MUST take one of two forms:

- a **ULID**: the broker-allocated id of an enrolled principal (§3.1). A
  writer that already has one uses it. A reader can verify a signature by it
  only when it holds that principal's pinned key from elsewhere.
- a **key-form id** `key:<alg>:<public_key>`. `<alg>` and `<public_key>` are
  exactly the `alg` and the base64url `public_key` of a `KeyRecord` that passes
  the closed profile of §17.2.4. The id embeds the public key, so it is
  self-certifying: a reader verifies a signature with no lookup, no enrollment
  and no network.

[TRZ-ENV-042] When an event with a key-form `actor.id` carries `sig`, `sig.alg` MUST equal
`<alg>` and `sig.key_id` MUST equal the content-derived `key_id` of that
`KeyRecord` (§17.2.4); a mismatch is malformed. [TRZ-ENV-043] A key-form id is an
identifier, not a URI: a reader MUST NOT dereference it. [TRZ-ENV-044] A reader MUST
treat as a claim `actor.kind` and `on_behalf_of` of every standalone event, and
the actor of every unsigned event, including an unsigned event with a key-form
id: no enrollment record or delegation grant backs them. [TRZ-ENV-045] A key-form id
names one key and cannot rotate: a writer that signs with a new key MUST use the
key-form id of that new key. Key rotation is an exchange-layer service of
enrolled principals (§17.2). For a claim of `schema_minor` 3 or later, a
key-form author can also continue one stream under a new key by a key
succession (`TRZ-ENV-127`, "Key succession" below). The key-form id itself
still names one key and does not rotate.

**Standalone streams.** `stream_id` is a ULID that the producer mints (§3.3). A
standalone stream needs no broker and no `stream.start`. [TRZ-ENV-046] Every event of
one standalone stream MUST carry the same `actor.id`: a standalone stream has
one author. For a claim of `schema_minor` 3 or later, `TRZ-ENV-128` limits
this rule: the stream has one author at each position, and the author changes
only through a member `key.succession`.

**Later enrollment.** Standalone events are immutable (§4.1). The author of
standalone events can enroll later through §17.2. Enrollment allocates a ULID
`actor.id` for the enrolled key. The pin record holds the same
`{alg, public_key}` as the key-form id, so a reader that holds the pin can
relate the two ids. The protocol defines no alias and no link event in this
version.

- [TRZ-ENV-047] A party MUST NOT rewrite the key-form `actor.id` of an earlier standalone
  event after its author enrolls. This is a case of the no-re-emission rule
  `TRZ-ENV-073` below: a rewritten `actor.id` gives a different canonical
  core under the same `event_id`. `TRZ-ENV-047` keeps its statement and its
  identifier.
- [TRZ-ENV-048] A writer MUST NOT open a client store whose `stream_id` it already used for
  standalone events, because the two sequences would collide at
  `producer_seq = 1`. A standalone `stream_id` is never registered with a
  broker.
- [TRZ-ENV-049] When standalone events are carried into the exchange layer, their inner
  `stream_id`, `stream_epoch` and `producer_seq` MUST keep their meaning inside
  the standalone stream. The carrier has its own position in the carrier's
  registered stream. [TRZ-ENV-050] A carrier SHOULD carry the events of one standalone
  stream in their inner order.

**Order.** [TRZ-ENV-051] Within one `(stream_id, stream_epoch)`, `producer_seq` gives a
total order: a writer MUST start at `1`, MUST increment by one, and MUST NOT
reuse a position. Across epochs, the order is lexicographic over
`(stream_epoch, producer_seq)`, as §6.3 states. [TRZ-ENV-052] A writer that loses its
position (for example, it loses the tail of what it wrote) MUST NOT guess: it
MUST open the next epoch at `producer_seq = 1` when it still knows its last
epoch, and a new stream otherwise. [TRZ-ENV-053] A reader MUST NOT order events by
anything else: not by `producer_time`, not by `event_id` and not by storage
order.

**Verification levels.** [TRZ-ENV-054] A reader MUST establish the results in this order:

1. (a) whether the event is **well-formed** (`TRZ-ENV-033`);
2. (b) when the event carries `sig`, whether the signature is **valid**,
   **invalid** or **unverifiable**; a signature is unverifiable when the
   reader holds no key for it, and an unverifiable signature is not an invalid
   one;
3. (c) whether, within the events that the reader holds, the stream has **no
   gap** and **no conflict**.

[TRZ-ENV-055] An event without `sig` is **unsigned**: a reader MUST report it as unsigned,
which is a result of its own, and MUST NOT treat it as a failure of the format.

**Gaps and conflicts.** [TRZ-ENV-056] A reader MUST report a missing position in a
`(stream_id, stream_epoch)` as a **gap**. [TRZ-ENV-057] A reader MUST report each of
these as a **conflict**: two different signed cores at one position, two
different signed cores under one `event_id`, and two different `actor.id`
values in one stream. [TRZ-ENV-058] A reader that holds only part of a stream MUST
check only the part it holds; retention is the consumer's. [TRZ-ENV-059] An application
MAY stop, skip, repair or report on a gap or a conflict: the format defines
what a gap and a conflict are, and does not prescribe what happens next.

**Event identity, re-emission and duplicates.** This block states the
identity of an event (§4.1) for the event-format layer. The rules of this block arrive in `schema_minor` 3. They change what a
reader reports and what a writer may write. They add no envelope member and
no type, and they do not change the exchange layer.

[TRZ-ENV-064] A claim of `schema_minor` 3 or later MUST meet the requirements
of this block (`TRZ-ENV-065`–`TRZ-ENV-077`) for every role that the claim
names. A claim of `schema_minor` 2 keeps the rules of `schema_minor` 2, and
this block does not apply to it. A standalone event does not declare the
minor: the claim of the party that writes or reads it selects the rules.

*Copies and signature state (reader).*

- [TRZ-ENV-065] A reader MUST treat two copies as one event exactly when
  their canonical cores (§4.1) are byte-identical, and as two events
  otherwise, even when their `event_id` and their position are equal.
- [TRZ-ENV-066] A reader of the event-format layer MUST identify the inner
  event of a carrier by its canonical core in the same way. Two carried inner
  events with one `event_id` and the same canonical core are one event with
  two copies. Two carried inner events with one `event_id` and different
  canonical cores are two events. This rule limits the reader part of
  `TRZ-FAM-220`: a reader that deduplicates carried inner events by the inner
  `event_id` drops only copies of the same canonical core. The broker part of
  `TRZ-FAM-220` does not change: a broker admits and deduplicates each carrier
  as its own exchange event, whatever inner event it carries.
- [TRZ-ENV-067] A reader MUST establish level (b) of `TRZ-ENV-054` for each
  copy: each copy is `valid`, `invalid` or `unverifiable` by its own `sig`, or
  `unsigned` when it has no `sig` (`TRZ-ENV-055`). Two copies of one
  canonical core can carry different `sig` values, or none. An `es256` signer
  that signs again produces a second valid value. A forger can attach an
  invalid value. A copy can lack `sig`.
- [TRZ-ENV-068] A reader MUST take as the **signature state of the event** the
  strongest state among the copies that it holds, in this order: `valid`,
  `unverifiable`, `unsigned`, `invalid`. An event is therefore `invalid` only
  when every copy that the reader holds is `invalid`. The result does not
  depend on the order of the copies.
- [TRZ-ENV-069] A reader MUST report the result of each copy together with the
  signature state of the event, so that an invalid copy stays visible.

*Duplicates (reader).* Two or more held copies of the same event are
**duplicates**.

- [TRZ-ENV-070] A reader MUST NOT report a duplicate as a gap
  (`TRZ-ENV-056`) or as a conflict (`TRZ-ENV-057`): duplicates are one event.
- [TRZ-ENV-071] A reader MAY keep one copy of an event and drop the others,
  but it MUST keep a copy whose own signature state equals the signature state
  of the event, so that dropping does not change the evidence. Example: of an
  unsigned copy and an invalidly signed copy of one event, the reader keeps
  the unsigned copy, whatever their order, and the event is `unsigned`.
- [TRZ-ENV-072] A reader that drops a copy with an `invalid` signature MUST
  report that copy as `invalid`.

*No re-emission (every party).* Written events are immutable. A correction, a
reaction or a new status is a new event that refers to the original by
`causation_id` or `parent_id` (§4.5), in the same stream or in another.

- [TRZ-ENV-073] A party MUST NOT write an event whose `event_id` (the
  **identifier part**), or whose position (`stream_id`, `stream_epoch`,
  `producer_seq`; the **position part**), is already used by an event with a
  different canonical core. The rule binds the author, a relay, a tool that
  converts a journal and a migration. The two parts are independent: a
  statement that limits one part does not limit the other. `TRZ-ENV-047` is a
  case of this rule.
- Copying is not re-emission. A party that stores, forwards, carries or
  re-serializes an event keeps its canonical core, so it holds a copy of the
  same event (§4.1).
- The recovery exception. An admissible recovery of a key succession can
  take a used position, and the later events of the committed successor can
  take positions that only the replaced author used. Each still needs a
  fresh `event_id` (`TRZ-ENV-123`, `TRZ-ENV-124`, `TRZ-ENV-129` in "Key
  succession" below). These are the only exceptions to the position part,
  and the identifier part has no exception.
- **A new representation is a new stream.** An application that changes the
  shape of what it wrote writes the new shape as new events in a **new
  stream**, with new `event_id` values. The old stream stays as it is.

**Migration pattern (non-normative).** Each event of the new stream sets
`causation_id` to the `event_id` of the event that it re-expresses. The
application records the migration under its own `ext` key (`TRZ-FAM-191`),
for example the `stream_id` of the old stream. A reader that holds both
streams sees two streams, with no duplicate and no conflict between them.

*Retry and repair (writer).*

- [TRZ-ENV-074] A writer that retries or repairs a write SHOULD write the
  stored bytes of the event again.
- [TRZ-ENV-075] When the writer cannot write the stored bytes again, it MUST
  write an event with the same canonical core, and it MAY sign it again. With
  `ed25519` the new signature is the same bytes. With `es256` it can differ,
  and the result is still a copy of the same event.
- [TRZ-ENV-076] A retry MUST NOT mint a new `event_id` for a write that may
  have happened, and it MUST NOT change a member of the canonical core.
- [TRZ-ENV-077] A writer MAY write the same canonical core again at its own
  position: that write is not a reuse of the position under `TRZ-ENV-051`,
  because it is the same event. Such a copy consumes no `producer_seq`: the
  start and increment clauses of `TRZ-ENV-051` govern new events only. This
  statement limits these writer clauses of `TRZ-ENV-051` and changes no other
  clause. The next new event still takes the next `producer_seq` after the
  highest position that the writer has used (`TRZ-ENV-051`). A different canonical
  core at a used position is still a reuse of the position (`TRZ-ENV-051`) and
  a re-emission (`TRZ-ENV-073`), except the events of the committed successor
  of a key succession that `TRZ-ENV-123` and `TRZ-ENV-129` allow.

`event_id` stays a ULID. A writer that derives its `event_id` values
deterministically still writes ULIDs. The specification does not require
deterministic identifiers: the stored bytes or the same canonical core make a
retry safe. This states, for the event-format layer, the idempotence that
deduplication gives the exchange layer (§10).

**Scope of the earlier requirements under `schema_minor` 3.** Each of these
requirements keeps its statement and its identifier. A rule of this block
limits it as the table states.

| Identifier | Limited by | What changes for a claim of `schema_minor` 3 |
|---|---|---|
| `TRZ-ENV-047` | `TRZ-ENV-073` | Nothing. It is a case of the no-re-emission rule. |
| `TRZ-ENV-051` | `TRZ-ENV-077` | The writer's start and increment clauses govern new events only: a copy of a canonical core written again at its own position consumes no `producer_seq`. The position-reuse clause does not cover that copy. Its reader clause does not change. |
| `TRZ-ENV-054` | `TRZ-ENV-067`, `TRZ-ENV-068` | Level (b) is a result of each copy. The signature state of the event is the strongest result of its copies. |
| `TRZ-ENV-057` | `TRZ-ENV-065`, `TRZ-ENV-070` | "Different signed cores" means different canonical cores. Copies of one canonical core are duplicates and never a conflict. |
| `TRZ-FAM-220` | `TRZ-ENV-066` | A reader deduplicates carried inner events by their canonical core. Two different inner cores under one `event_id` are two events. The broker part does not change. |

**Worked cases.** The stream has members at positions 1 to 11, written by one
author. The results below are the copy-level, duplicate and writer results of
this block.

| Case | Input | Result |
|---|---|---|
| Repair after a torn write (`killed-before-and-after-repair`) | The 7 complete signed events held before a restart, and the 11 events held after it. Positions 1–7 appear in both sets with identical canonical cores. The torn line is a framing matter, outside the format (`TRZ-ENV-061`). | Writer: the repair wrote the same 7 canonical cores again at their own positions (`TRZ-ENV-075`, `TRZ-ENV-077`), so it passes. The 7 cores keep their positions, count once and consume no `producer_seq`. The next new event takes `producer_seq` 8, after the highest used position 7. Reader: positions 1–7 hold duplicates (one event each, two copies); the reader holds 11 events; no gap and no conflict comes from the duplicates (`TRZ-ENV-070`). |
| The same repair, with a changed core | As above, but the repair writes position 5 with a changed payload. | Writer: re-emission (`TRZ-ENV-073`) and a reuse of position 5 (`TRZ-ENV-051`); the write fails. Reader: position 5 holds two events, not duplicates. |
| The same repair, re-signed with `es256` | As the first case, but the writer signs the 7 cores again with `es256`, so the `sig` values differ. | Writer: passes (`TRZ-ENV-075`). Reader: positions 1–7 hold duplicates, each copy `valid`, each event `valid`. |
| Rewrite of a journal (`rewritten-from-trail`) | Every one of the 11 events written again, with the same `event_id` values and positions and a new optional payload member. | Writer: 11 re-emissions, each under its used `event_id` and at its used position (`TRZ-ENV-073`). This is a writer error. Reader: no copy is a duplicate of another; each position and each `event_id` holds two different events. A conformant migration writes the new shape into a new stream (the migration pattern above). |
| An unsigned copy and an invalid copy | Two copies of one canonical core: one unsigned, one with an invalid `sig`, in either order. | Event state `unsigned` (`TRZ-ENV-068`). A reader that drops a copy keeps the unsigned copy (`TRZ-ENV-071`) and reports the invalid copy as `invalid` (`TRZ-ENV-072`). |
| Two carriers of the same inner event | Two carriers, each with its own carrier `event_id`, hold the same inner canonical core. | Format reader: one inner event with two copies (`TRZ-ENV-066`). Broker: two exchange events, admitted and deduplicated separately (`TRZ-FAM-220`). |
| Two carriers of different inner events under one inner `event_id` | Two carriers hold inner events with one inner `event_id` and different canonical cores. | Format reader at minor 3: two inner events (`TRZ-ENV-066`). Format reader at minor 2: one inner event, deduplicated by its inner `event_id` (`TRZ-FAM-220`; this block does not apply, `TRZ-ENV-064`). Broker, at either minor: two exchange events, admitted and deduplicated separately, as in the case above. |

**Stream authority and level (c) over members.** This block states who the
author of a standalone stream is, which events of the stream count, and level
(c) of `TRZ-ENV-054` over those events. The rules
of this block arrive in `schema_minor` 3, like the block above. They change
what a reader reports. They add no envelope member and no type, and they do not
change the exchange layer.

[TRZ-ENV-078] A claim of `schema_minor` 3 or later MUST meet the requirements
of this block (`TRZ-ENV-079`–`TRZ-ENV-102`) for every role that the claim
names. A claim of `schema_minor` 2 keeps the rules of `schema_minor` 2, and
this block does not apply to it. The key succession block below also covers
the successors `TRZ-ENV-104`–`TRZ-ENV-107` that this block states in place of
retired requirements (`TRZ-ENV-103`).

*Terms.*

- An event **claims** a stream when it is well-formed (level (a)) and carries
  the `stream_id` of that stream. An event that is not well-formed claims no
  stream.
- The **opening event** of a standalone stream is an event that claims the
  stream at `stream_epoch` 1 and `producer_seq` 1. A reader can hold more than
  one opening event.
- The **signature state** of an event is the state of `TRZ-ENV-068`: `valid`,
  `unverifiable`, `unsigned` or `invalid`. The rules of this block use the
  signature state of the event, not the result of one copy.
- The **first author** of a stream is the `actor.id` that the authority of the
  stream (below) names. The **author at a position** is the author of the
  succession state at that position ("Key succession" below): the first
  author, or under a checkpoint the anchored author, until a member
  `key.succession` changes it. At a position where an admissible recovery
  exists, it is the **effective author** of that position (`TRZ-ENV-111`).
  Without a `key.succession`, it is the first author at every position, or,
  under a checkpoint, the anchored author at every position from the
  checkpoint on.

*Authority (reader).*

[TRZ-ENV-079] A reader MUST establish the **authority** of each stream that it
holds by the first step of this table that applies. Except for `contested` and
`none`, the result also names the first author.

| Step | Condition | Authority | First author |
|---|---|---|---|
| 1 | The application gives a **configured anchor** for the stream (below). | `authenticated` when the reader can verify the signatures of the anchored author, `unauthenticated` otherwise | The anchored author; `null` under a checkpoint (`TRZ-ENV-084`) |
| 2 | The reader holds one or more opening events with a `valid` signature, all by one actor. | `authenticated` | That actor |
| 3 | The reader holds opening events with a `valid` signature by two or more actors. | `contested` | — |
| 4 | No opening event has a `valid` signature, and the reader holds one or more opening events that are `unsigned` or `unverifiable`, all by one actor. | `unauthenticated` | That actor |
| 5 | As step 4, by two or more actors. | `contested` | — |
| 6 | No opening event is usable: the reader holds none, or only opening events with an `invalid` signature. The reader forms candidates (`TRZ-ENV-097`). | `provisional`, `contested` or `none` | The provisional author, if any |

[TRZ-ENV-080] For one set of held events and one verification
configuration, the authority and every result of this block MUST be the same
in every storage order. The **verification configuration** is the configured
anchor or checkpoint, if any, and the keys that the reader holds. Two
configurations can give two results for the same events. Example: the "No
anchor" worked case below is `contested` without an anchor and
`authenticated` with an anchor for A.

A reader does not take the signer of the most events as the author. A forger can write many events, and a reader of a
part of the stream would get another author than a reader of the full stream. The `stream_id` is also not derived from the
key of the author: the exchange layer uses the same identifier, and a derived value could not stay the same across a key
succession.

An opening event with an `invalid` signature never anchors a stream. This is
the difference between an **unsigned stream** and a **forged opening** when
the application gives no configured anchor. In an unsigned stream, an unsigned
opening is a claim, and the stream is `unauthenticated` (step 4). For a forged
opening, the reader does not use the opening for the authority and judges the
stream by the rest of what it holds (step 6). A configured anchor always comes
first (step 1). An opening event that a step does not use takes
its disposition from the ordered table (`TRZ-ENV-105`), like every other
event. For example, under step 2, or under step 1 with an anchor at the
opening position, an opening by an actor that is not the effective author of
the opening position (`TRZ-ENV-111`) and that is not a `key.succession` is
`foreign` (row 8) with a `valid` signature, and `unattested` (row 9) when
it is unsigned, unless an earlier row applies. At an opening anchor
`(A, key_id(B))` where B's admissible recovery takes the opening position,
B is the effective author: B's ordinary opening is a member (row 5) when the
member test of the walk admits its signature state, and A's openings are
`superseded` (row 6). An opening of either author whose signature state is
`invalid` stays `invalid` (row 1). An opening `key.succession` that the
walk does not admit and that no earlier row matches is
`refused-succession` (row 7) with a `valid` signature. Under a
checkpoint at a later position, every opening event is `before-anchor`
(row 3), unless its signature state is `invalid` (row 1).
Two member opening events by the author with different canonical cores are
a local finding at the opening position: an equivocation or a conflict of
claims, by the member test of the walk (`TRZ-ENV-089`, `TRZ-ENV-090`). The
author is still known.

*Candidates of steps 3 and 5.*

- [TRZ-ENV-081] The candidates MUST be exactly the actors that hold an
  opening event with a `valid` signature in step 3, and exactly the actors
  that hold an opening event that is `unsigned` or `unverifiable` in step 5.
  An opening event with an `invalid` signature makes no candidate in any
  step. An unsigned or unverifiable opening event makes no
  candidate in step 3.
- [TRZ-ENV-082] A reader MUST walk each candidate of step 3 with the member
  test of an `authenticated` stream, and each candidate of step 5 with the
  member test of an `unauthenticated` stream, with that candidate as the
  author (`TRZ-ENV-104`). The result of a step-5 candidate is therefore the
  result that it would have as the only opener. A second opener never changes
  it, and a later event with a `valid` signature does not make its walk
  authenticated.

*Configured anchors and checkpoints.* A **configured anchor** is an
attestation that the application gives the reader from outside the events:
`{author, position, commitment}`. `author` is an `actor.id`. For a ULID
`actor.id`, the application also gives the reader the author's key. `position`
is a `(stream_epoch, producer_seq)`. When `position` is absent, it is the
opening position. `commitment` is a content-derived `key_id` (§17.2.4) or
none. When `commitment` is absent, it is none. The anchor states the
**incoming succession state** `(author, commitment)` of its position: the
author and the commitment in force before any succession at that position
takes effect ("Key succession" below). A recovery at that position therefore
needs the outgoing author and its commitment in the anchor, and makes its `to`
the effective author of the position. An anchor at the opening position names
the first author. An anchor at a later position is a **checkpoint**. An
application writes a checkpoint from a state that it computed when it held the
earlier events, for example before it discarded them.

- [TRZ-ENV-083] A reader that has a checkpoint MUST judge the stream from the
  position of the checkpoint on, inclusive. An event at an earlier position
  takes its disposition from the ordered table (`TRZ-ENV-105`): it is
  `before-anchor` (row 3), unless an earlier row applies. An earlier event
  whose signature state is `invalid` therefore stays `invalid` (row 1).
- [TRZ-ENV-084] A reader that starts at a checkpoint MUST report the first
  author as unknown (`null`), because a checkpoint carries no history. These
  are **reduced claims**. The reader cannot tell an author before the
  checkpoint from any other actor: it judges an event by another actor only
  against the succession state that starts at the checkpoint, and the event
  takes its disposition from the ordered table (`TRZ-ENV-105`). For example,
  at or after the checkpoint, such an event that is not a `key.succession`
  is `foreign` with a `valid` signature and `unattested` when it is unsigned,
  and a `key.succession` that the walk does not admit is
  `refused-succession` with a `valid` signature, unless an earlier row of
  `TRZ-ENV-105` applies: after a fork in the walk, both are `after-fork`
  (row 4). Before the checkpoint, every such event is `before-anchor` unless
  its signature state is `invalid`. Only an author
  that a member succession at or after the checkpoint replaced is an earlier
  author of the walk: its events after that succession, and its events at a
  position that a recovery takes, are `superseded` unless an earlier row
  applies. An application that
  needs the earlier history keeps it (see "Retained tails" below).

*Members (reader).* When the authority is `authenticated`, `unauthenticated`
or `provisional`, the reader decides which events are members.

- [TRZ-ENV-104] A reader MUST take as **members** of a stream exactly the
  events that claim the stream, are at or after the position of a checkpoint
  when one is given, are at no position after a fork (`TRZ-ENV-114`), and
  are **admissible** at their position (`TRZ-ENV-111`). A `provisional`
  stream uses the test of its candidate's walk (`TRZ-ENV-107`). A held
  position where no event is a member is a gap when members lie on both sides
  of it (`TRZ-ENV-088`).

The **member test** of a walk is the signature test that `TRZ-ENV-111`
applies: `valid` in an `authenticated` stream; `unsigned`, `valid` or
`unverifiable` in an `unauthenticated` stream. Without a `key.succession`, a
member is an event by the author at its position with a signature state that
the member test admits. `TRZ-ENV-104` replaces the retired `TRZ-ENV-085`,
which had no succession.

*Dispositions (reader).*

[TRZ-ENV-105] A reader MUST give every event that claims a stream exactly one
**disposition**: the first row of this table that matches.

| # | Disposition | When |
|---|---|---|
| 1 | `invalid` | Its signature state is `invalid`. |
| 2 | `contested` | The stream is `contested`. |
| 3 | `before-anchor` | Its position is before the position of a checkpoint. |
| 4 | `after-fork` | Its position is after the position of a fork (`TRZ-ENV-114`), where the author is unresolved. |
| 5 | `member` | It is a member (`TRZ-ENV-104`): it is admissible at its position. |
| 6 | `superseded` | Its actor is an author that the succession state no longer names at its position: an earlier author of the walk after a member succession, or the incoming author at a position that an admissible recovery takes (`TRZ-ENV-111`). |
| 7 | `refused-succession` | It is a `key.succession` event with a `valid` signature that is not admissible, for any reason of "Key succession" below. |
| 8 | `foreign` | Its signature state is `valid`, and its actor is not the author at its position. |
| 9 | `unattested` | Its signature state is `unsigned` or `unverifiable`. |

Every event matches a row. An event that matches none of rows 1–8 is unsigned
or unverifiable, because an event with a `valid` signature by the author at its
position is admissible unless rows 3, 4, 6 or 7 apply. A `key.succession`
event that takes no effect (`TRZ-ENV-108`) gets its row from this table like
every event: row 7 only when its signature state is `valid`, row 1 when it is
`invalid`, and row 9 when it is `unsigned` or `unverifiable`, unless an earlier
row applies. In a stream of authority `none`, every event is `invalid`
(row 1). `TRZ-ENV-105` replaces the retired `TRZ-ENV-086`: the table gains
rows 4, 6 and 7, and the rows of `member`, `foreign` and `unattested` move.

[TRZ-ENV-106] In a `contested` stream, a reader MUST judge rows 1 and 3–9 of
`TRZ-ENV-105` for each candidate, with that candidate as the first author,
and MUST report those dispositions under that candidate. An event whose
signature state is `invalid` is therefore `invalid` under every candidate
(row 1). `TRZ-ENV-106` replaces the retired `TRZ-ENV-087`, which named the
rows of the retired table.

*Level (c) over members (reader).* Ordering (`TRZ-ENV-051`, `TRZ-ENV-053`),
gaps (`TRZ-ENV-056`, `TRZ-ENV-058`) and the findings that replace conflicts
use members only.

- [TRZ-ENV-088] A reader MUST order only the members of a stream, and MUST
  report as a **gap** exactly each position between the lowest and the
  highest member position of one `(stream_id, stream_epoch)` that holds no
  member. An event that is not a member takes no place in the order and never
  creates a gap, at any position.
- [TRZ-ENV-089] A reader MUST report exactly one **local finding** for each
  pair of members of one walk with different canonical cores, for each
  criterion that the pair meets: one position, or one `event_id`. A **walk**
  is the judgement of a stream with one member test: the stream itself when
  it is `authenticated` or `unauthenticated`, the walk of the provisional
  author when it is `provisional` (`TRZ-ENV-107`), and each candidate's walk
  when it is `contested`.
- [TRZ-ENV-090] A reader MUST classify each local finding by the member test
  of its walk, and by nothing else: an **equivocation** when the walk uses the
  member test of an `authenticated` stream, and a **conflict of claims** when
  the walk uses the member test of an `unauthenticated` stream. In an
  equivocation both members carry a `valid` signature, so it is evidence that
  the holder of the author's key wrote two versions. The two members can be
  by two authors of one succession chain ("Key succession" below): the chain
  is one accountable author, so a predecessor and its admitted successor that
  use one position or one `event_id` equivocate. A conflict of claims shows
  that two versions exist, not who wrote them.

*Global `event_id` comparison and id collisions (reader).* A ULID `event_id`
is unique across streams. An **eligible core** is the canonical core of a
well-formed event whose signature state is not `invalid`.

- [TRZ-ENV-091] A reader MUST compare `event_id` values across every eligible
  core that it holds, whatever its stream and its disposition, and including
  events that claim no stream. A core whose signature state is `invalid`
  takes no part in the comparison. Copies of one canonical core are one event
  (`TRZ-ENV-070`), and the reader does not compare them.
- [TRZ-ENV-092] A reader MUST report an **id collision** for each `event_id`
  under two or more different eligible cores that are not all members of one
  stream. In a `contested` stream, "members of one stream" means members of
  one candidate's walk.

The local finding and the id collision are two findings, and a reader judges
them separately. The local finding is local: each walk checks its own member
cores, whatever other cores share the `event_id`. The id collision is a global finding over
every eligible core. One `event_id` can give both findings. Example: A1 and A2
are members of candidate A's walk, B1 is a member only of candidate B's walk,
and the three share one `event_id`. A's walk reports an equivocation of A1 and
A2, and the `event_id` is an id collision, because no walk holds all three
cores. Without B1, or with B1 held only under `invalid` signatures, A's walk
reports the same equivocation, and the `event_id` is not an id collision.

*`event_id` entries (reader).* A reader reports `event_id` findings outside
every stream, because an `event_id` comparison is global and an event can
belong to no stream.

- [TRZ-ENV-093] A reader MUST report one **`event_id` entry** for each
  `event_id` with two or more different eligible cores when the `event_id` is
  an id collision, or when those cores claim a `contested` stream, whatever
  their findings under each candidate.
- [TRZ-ENV-094] In a stream that is not `contested`, a reader MUST NOT report
  an `event_id` entry for a local finding (an equivocation or a conflict of
  claims) that is not also an id collision. The local finding stays in the
  result of the stream.
- [TRZ-ENV-095] A reader MUST report at most one `event_id` entry for each
  `event_id`, MUST list in the entry every distinct eligible core under that
  `event_id`, each with its `actor.id`, its signature state and all its
  copies, and MUST NOT list in it a core whose signature state is `invalid`.
- [TRZ-ENV-096] A reader MUST **attribute** an `event_id` entry to each actor
  that signed two or more of its listed cores with a `valid` signature, and
  to no other actor. Example: one author that reuses an `event_id` in two of
  its streams. The entry lists the cores of other actors and attributes them
  to no one. Example: an unrelated signer that copies the `event_id` of an
  author. With cores by A, by A and by B under one `event_id`, the entry lists
  three cores and is attributed to A only.

*Candidates of step 6 (reader).* A reader forms candidates only when step 6
is the first step of `TRZ-ENV-079` that applies: the application gives no
configured anchor, and the reader holds no usable opening event (for example,
it holds only a later part of the stream).

- [TRZ-ENV-097] In step 6, a reader MUST group the events that claim the
  stream, other than those with an `invalid` signature state, by `actor.id`.
  Each group names a **candidate**. The group selects only the author of the
  candidate, not the events that the candidate's walk judges.
- [TRZ-ENV-107] For each candidate C, a reader MUST walk every held event
  that claims the stream, from the lowest held position, with the incoming
  succession state `(C, none)` at that position and the step at one position
  of "Key succession" below (`TRZ-ENV-110`). The walk uses the member test of
  an `authenticated` stream when C has an event with a `valid` signature, and
  the member test of an `unauthenticated` stream otherwise. A candidate's walk
  can therefore admit the events of a successor through a succession that it
  holds. `TRZ-ENV-107` replaces the retired `TRZ-ENV-098`, which kept C as
  the author at every position.
- [TRZ-ENV-099] A reader MUST drop a candidate D that is **subsumed** by a
  candidate C: C's walk makes every event of D's group a member, and D's walk
  does not make every event of C's group a member. The events of D then belong
  to C's walk. A walk makes members of the events of another actor only
  through a member succession, so a candidate is subsumed only in a stream
  that holds a succession. Example: the worked case "Commitment and recovery
  with no opening" in "Key succession" below.
- [TRZ-ENV-100] A reader MUST then establish the authority from the
  candidates that remain, by the first item of this list that applies:
  1. Exactly one candidate has an event with a `valid` signature. The
     authority is `provisional`, that candidate is the **provisional author**,
     and its walk gives the results of the stream. The events of the other
     candidates take their dispositions from the ordered table
     (`TRZ-ENV-105`) against it.
  2. Two or more candidates have an event with a `valid` signature. The
     authority is `contested`.
  3. No candidate has an event with a `valid` signature, and exactly one
     candidate exists. The authority is `provisional`, and the results of that
     candidate are marked unauthenticated.
  4. No candidate has an event with a `valid` signature, and two or more
     candidates exist. The authority is `contested`.
  5. No candidate exists: every event that claims the stream has an `invalid`
     signature state. The authority is **`none`**. The stream has no member
     and no level (c) result, and every event is `invalid` (row 1 of
     `TRZ-ENV-105`).

*Contested streams (reader).* The candidates of a `contested` stream are those
of `TRZ-ENV-081` (steps 3 and 5) or of `TRZ-ENV-097`–`TRZ-ENV-100` (step 6).

- [TRZ-ENV-101] In a `contested` stream, a reader MUST judge each candidate
  separately, MUST report the dispositions and the level (c) results of each
  candidate under that candidate, and MUST NOT state a gap, an equivocation
  or a conflict of claims for the stream as a whole.
- [TRZ-ENV-102] A reader MUST list the candidates of a `contested` stream in
  the order of their `actor.id`, by code point, so that the report does not
  depend on the input order.

Which candidate is genuine is a question that the event bytes cannot answer.
An application answers it with a configured anchor (step 1).

*Retained tails.* A consumer can discard the beginning of a stream, because
retention is the consumer's (`TRZ-ENV-062`). For a definite answer on the part
that it keeps, the consumer keeps one of these:

- the opening position, with every event held at that position. Gaps then
  follow `TRZ-ENV-088`: they lie only between members of one
  `(stream_id, stream_epoch)`. A kept opening bounds a gap only when an
  opening event is a member. When it is, and the kept part holds members in
  the opening epoch, the positions between the opening position and those
  members are gaps, and an application that knows its retention boundary can
  disregard them. A kept opening that is not a member (for example, one held
  only with an `invalid` signature), a kept part without members (for
  example, only events by another actor) and a kept part in another epoch
  make no gap with the opening position. The consumer also keeps every
  position before the kept part that holds a `key.succession` event, **with
  every event held at that position** (the **succession chain**, a few
  positions per key change), whether or not the succession changed the
  author. Keeping only the succession event of such a position is not
  enough. Example: at a handoff position without an admissible recovery, an
  admissible ordinary event by the outgoing author (one that the member test
  admits) gives a different next state, and
  the full history forks there (`TRZ-ENV-114`), so the later events take
  `after-fork` (row 4 of `TRZ-ENV-105`) unless an earlier row applies.
  Dropping that position, or that event, would make the tail look resolved.
  An ordinary event that is not admissible, for example one whose signature
  state is `invalid`, gives no next state and makes no fork, and it is kept
  too. (At a position that an admissible recovery takes, the outgoing
  author's events give no next state and are `superseded` unless an earlier
  row applies, such as `invalid` (row 1); they are kept too.)
- a checkpoint for the first kept position, written from the succession state
  that the application computed before it discarded the rest.

A reader that holds a tail without either has the evidence that the tail
carries, and no more. It takes the first step of `TRZ-ENV-079` that applies:
step 1 when the application gives a configured anchor at the opening position,
and otherwise step 6, where it forms candidates. With the opening but without
the succession that changed the author, the events of the successor are
`foreign` (unless an earlier row of `TRZ-ENV-105` applies), because the same
bytes fit a history in which no succession happened. The reader cannot tell these two histories apart, and it reports the
one that its evidence supports. A tail whose history forks stays forked; a
checkpoint after the fork is how an application keeps a tail that follows one
branch.

*Where this applies.* These are the rules of a reader of the event-format
layer: a standalone reader, a reader of the inner events of carriers, and a
reader of full events outside the exchange layer. They do not change the
exchange layer. A broker establishes the author at admission from an
authenticated principal and the stream registry (§3.3, §9), so a full event in
the log of a broker has an authenticated author by construction. A broker
never interprets an inner event (`TRZ-GEN-005`), so these rules never decide
the answer of a broker.

**Scope of the earlier requirements under `schema_minor` 3 (stream
authority).** Each of these requirements keeps its statement and its
identifier, and still applies as written to a claim of `schema_minor` 2. A rule
of this block limits it for a claim of `schema_minor` 3, as the table states.
For `TRZ-ENV-051`, `TRZ-ENV-054` and `TRZ-ENV-057`, the block above states
other limits. The limits of this table apply in addition to them.

| Identifier | Limited by | What changes for a claim of `schema_minor` 3 |
|---|---|---|
| `TRZ-ENV-046` | `TRZ-ENV-079`, `TRZ-ENV-104`, `TRZ-ENV-105` | The one author of the stream is the author at each position, which the authority of the stream names. A reader does not report an event by another `actor.id` as a failure of the stream: the event gets a disposition, or the stream is `contested`. The key succession block below adds the writer limit (`TRZ-ENV-128`). |
| `TRZ-ENV-051` | `TRZ-ENV-088` | The reader order covers members only. The writer clauses keep the limit of `TRZ-ENV-077`. |
| `TRZ-ENV-053` | `TRZ-ENV-088` | The reader orders members only, and by position only. |
| `TRZ-ENV-054` | `TRZ-ENV-079`, `TRZ-ENV-088`–`TRZ-ENV-096`, `TRZ-ENV-104`–`TRZ-ENV-106` | Level (c) is judged over members, with the authority of the stream and its anchor. It reports dispositions, gaps, equivocations or conflicts of claims, and `event_id` entries. Levels (a) and (b) do not change. |
| `TRZ-ENV-056` | `TRZ-ENV-088` | A gap is a position without a member between the lowest and the highest member position. An event that is not a member never creates a gap. |
| `TRZ-ENV-057` | `TRZ-ENV-089`–`TRZ-ENV-096` | Its first two cases count members only. Two members with different canonical cores at one position or under one `event_id` are an equivocation, or a conflict of claims in an `unauthenticated` walk. Different eligible cores under one `event_id` that are not all members of one stream are an id collision. A core whose signature state is `invalid` takes no part. Its third case (two `actor.id` values in one stream) does not apply: an event by another actor gets a disposition, or the stream is `contested`. |
| `TRZ-ENV-058` | `TRZ-ENV-083`, `TRZ-ENV-088` | The reader judges the members of the part that it holds, from the checkpoint when one is given. |

**Worked cases.** Unless a case says otherwise, the stream has an opening
event by the author A with a `valid` signature and members at positions 1 to
11. X is an unrelated key-form signer. Every signature is `valid` unless the
case says otherwise. Every case has the same result in every input order
(`TRZ-ENV-080`).

| Case | Input added to the stream | Result |
|---|---|---|
| Forged line (`forged-line-in-stream`) | A copy of position 9 with a changed payload and A's original `sig`. | The new core is `invalid`. Stream: members 1–11, no gap, no equivocation. The `invalid` core takes no part in the `event_id` comparison, so its `event_id` gets no entry. |
| Unrelated signer at a held position | X writes position 9. | X's event is `foreign`. Stream: no gap, no equivocation. |
| Unrelated signer reuses an `event_id` | X writes an event in the stream with the `event_id` of A's position 9. | X's event is `foreign`. The `event_id` is an id collision: one entry with two cores, attributed to no actor. Stream: no equivocation. |
| Unrelated signer at a distant position | X writes position 10000. | X's event is `foreign`. Stream: no gap, no equivocation. |
| Same-author equivocation | A signs two different cores at position 9, with different `event_id` values. | Both are members. One local finding: an equivocation at position 9, and no conflict of claims. |
| Unsigned forged line | An unsigned copy of position 9 with a changed payload. | The event is `unattested`. Stream: no equivocation. The unsigned core is eligible, so when it keeps the `event_id` of position 9, that `event_id` is an id collision: one entry with two cores, attributed to no actor. |
| No anchor | The reader holds only A's positions 5 to 11 and X's event at position 7. | Step 6: two candidates with a `valid` signature, so `contested`. Every event has the disposition `contested`. Candidate A: members 5–11, no gap, no equivocation; X's event `foreign`. Candidate X: member 7; A's events `foreign`. The candidates are listed by `actor.id`. With a configured anchor for A: step 1, `authenticated`, members 5–11, X's event `foreign`. |
| Key changed at resume (`key-changed-at-resume`) | A's events 1 to 7, then events 8 to 11 signed by a second key B. No other event. | Step 2, `authenticated`, first author A. Members 1–7. B's four events are `foreign`. No gap, because an event that is not a member creates none. |
| Forged opening | The reader holds A's events 2 to 11 and an opening event whose signature is `invalid`. | The opening is `invalid`. Step 6: one candidate, A, with `valid` signatures, so `provisional` with the provisional author A. Members 2–11. No gap. |
| Unsigned stream | Every event, the opening included, is unsigned and by A. | Step 4, `unauthenticated`, first author A. Members 1–11. Every level (c) result is a claim. |
| Two cores at one position, unauthenticated walk | The unsigned stream above, and a second unsigned core by A at position 9, with a different `event_id`. | Both cores at 9 are members. One local finding: a conflict of claims at position 9, and no equivocation. |
| Two cores at one position, provisional walk with a `valid` signature | The forged-opening input above, and a second core by A at position 9, with a different `event_id`. | Step 6, `provisional`, author A, member test of an `authenticated` stream. Both cores at 9 are members. One local finding: an equivocation at position 9, and no conflict of claims. |
| Two cores at one position, provisional walk without a `valid` signature | A's unsigned events 2 to 11 and no opening event, and a second unsigned core by A at position 9, with a different `event_id`. | Step 6: one candidate, A, without a `valid` signature, so `provisional`, results marked unauthenticated. Both cores at 9 are members. One local finding: a conflict of claims at position 9, and no equivocation. |
| Unsigned and invalid copies of one opening | Two copies of A's opening with one canonical core: one unsigned, one with an invalid `sig`. No other opening. | The signature state of the event is `unsigned` (`TRZ-ENV-068`). Step 4, `unauthenticated`, first author A. The opening is a member. The invalid copy is reported `invalid` (`TRZ-ENV-069`, `TRZ-ENV-072`). |
| Retained tail, opening kept | A's opening, and events 900 to 1000 by B. No other event. | Step 2, `authenticated`, first author A. Member 1. B's events are `foreign`. No gap, because no member lies after the opening. |
| Retained tail with an invalid opening | An opening at (1, 1) held only with an `invalid` signature, and A's events (1, 900) to (1, 1000). No other event. | The opening is `invalid` (row 1). Step 6: one candidate, A, with `valid` signatures, so `provisional` with the provisional author A. Members 900–1000. No gap before 900, because the opening is not a member (`TRZ-ENV-088`). |
| Retained tail of the author, opening kept | A's opening, and A's events 900 to 1000 in epoch 1. No other event. | Step 2, `authenticated`, first author A. Members 1 and 900–1000. Gap 2–899, which an application that knows its retention boundary can disregard. |
| Other actors around a checkpoint | A checkpoint `{author: A, position: (1, 5)}`, A's events 5 to 11, an event by B at position 3 with a `valid` signature, an event by B at position 8 with a `valid` signature, and an unsigned event by B at position 9. | Step 1, `authenticated`. First author `null`. B's event at 3 is `before-anchor` (row 3). B's event at 8 is `foreign` (row 8). B's unsigned event at 9 is `unattested` (row 9). Members 5–11. No gap. |
| Retained tail without an opening, with an opening anchor | A configured anchor `{author: A}` at the opening position, A's events 900 to 1000, and an event by B at position 950. No opening event is held. Every signature is `valid`. | Step 1, `authenticated`, first author A. Members 900–1000 (A's events). B's event is `foreign` (row 8). No gap. |
| Retained tail without an opening, no anchor | The same events, with no configured anchor. | Step 6: two candidates with a `valid` signature, so `contested`. Every event is `contested`. Candidate A: members 900–1000, B's event `foreign`, no gap. Candidate B: member 950, A's events `foreign`, no gap. |
| Retained tail with a checkpoint | A checkpoint `{author: B, position: (1, 900)}`, and B's events 900 to 1000. | Step 1, `authenticated`. First author `null` (reduced claims). Members 900–1000. No gap. |
| Checkpoint inside a held stream | A checkpoint `{author: A, position: (1, 5)}`, A's events 1 to 11, and a second core at position 2, held only with an `invalid` signature. | Step 1, `authenticated`. First author `null`. A's events 1–4 are `before-anchor` (row 3). The core at 2 with the `invalid` signature is `invalid` (row 1). Members 5–11. No gap. |
| Two valid openings | Openings by A and by B, no anchor. | Step 3, `contested`, candidates A and B in that order. Both openings are `contested`. Candidate A: A's opening `member`, B's opening `foreign`. Candidate B: the reverse. |
| Mixed openings | Openings by A and by B with a `valid` signature, an unsigned opening by C, and an opening by D with an `invalid` signature. | Step 3, `contested`, candidates A and B only. D's opening is `invalid`. The other three openings are `contested`. Candidate A: A's opening `member`, B's opening `foreign`, C's opening `unattested`, D's opening `invalid`. Candidate B: B's opening `member`, A's opening `foreign`, C's opening `unattested`, D's opening `invalid`. |
| Unsigned openings by two actors | Unsigned openings by A and by B, A's unsigned events 2 to 4, and A's event 5 with a `valid` signature. | Step 5, `contested`, candidates A and B. Candidate A, with the member test of an `unauthenticated` stream: members 1–5 (A's events), no gap; B's opening `unattested`. Candidate B, with the same test: member 1 (B's opening), no gap; A's opening and A's events 2–4 `unattested`, A's event 5 `foreign`. |
| Equivocation by a contested candidate | Openings by A and by B with different `event_id` values. A signs two different events at positions 2 and 3 with one shared `event_id`. | Step 3, `contested`. Both events at 2 and 3 have the disposition `contested`. Candidate A: an equivocation of the two A cores. Candidate B: both events `foreign`. One `event_id` entry (the stream is `contested`): two cores, attributed to A. It is not an id collision, because candidate A's walk holds both cores. |
| The same, with a third core | As above, and a third core under the same `event_id`, by B, a member only of candidate B's walk. | Candidate A still reports its equivocation of the two A cores. The `event_id` is an id collision, because no walk holds all three cores. One entry: three cores, attributed to A. |
| The same, with an invalid-only core | As the contested equivocation above, and a third core under the same `event_id`, held only with `invalid` signatures. | The third core is `invalid` (row 1), and the entry does not list it. Candidate A reports its equivocation. One entry: the two A cores, attributed to A. |
| Equivocation under one `event_id`, one author | A's opening, and two A members at positions 2 and 3 that share an `event_id` with different cores. | Step 2, `authenticated`. An equivocation of the stream. No `event_id` entry (`TRZ-ENV-094`). |
| One `event_id`, three cores | Cores by A in stream S1 and by A in stream S2 (the reader holds one of them twice), and by B in stream S3, under one `event_id`. | One id collision. One entry: three cores, the duplicated core with both copies, attributed to A. No equivocation in any stream. |
| One author reuses an `event_id` across streams | A's members in streams S1 and S2, one `event_id`, different cores. | An id collision, attributed to A. No equivocation in either stream. |
| Positionless `event_id` collision | Two well-formed events with no `stream_id`, one `event_id` and different cores, by A and by X. | An id collision. One entry with both cores, attributed to no actor. No stream result. |
| Repair after a torn write (`killed-before-and-after-repair`) | The 7 complete events held before a restart, and the 11 events held after it. Positions 1–7 appear in both sets with identical canonical cores. | Positions 1–7 hold duplicates, one event each (`TRZ-ENV-070`). Members 1–11. No gap, no equivocation. |
| Rewrite of a journal (`rewritten-from-trail`) | Every one of the 11 events again, with the same `event_id` values and positions and a new optional payload member. | Step 2: both openings are by A, so `authenticated`, first author A. All 22 events are members. No gap. 22 equivocations: two member cores at each of the 11 positions and under each of the 11 `event_id` values. No `event_id` entry, because every core is a member of one stream. The writer error is `TRZ-ENV-073`. |

**Key succession.** This block states how a key-form author continues one
standalone stream under a new key, and how a reader decides the author at each
position. Appendix B.4 is an example with real signatures. The rules of
this block arrive in `schema_minor` 3, with the type `key.succession` of the
Key family (§5, [`event-schemas.md`](../event-schemas.md) "Key family"). They
extend the stream authority of the block above. They add no envelope member,
and they add one type to the catalog. A broker never evaluates them
(`TRZ-FAM-248`).

[TRZ-ENV-103] A claim of `schema_minor` 3 or later MUST meet the requirements
`TRZ-ENV-104`–`TRZ-ENV-129` for every role that the claim names: the
requirements of this block, and the successors `TRZ-ENV-104`–`TRZ-ENV-107`
that the block above states in place of retired requirements. A claim of
`schema_minor` 2 keeps the rules of `schema_minor` 2, and these requirements
do not apply to it.

*The `key.succession` event.* Its payload is a closed object
(`TRZ-FAM-240`): `from`, the key-form id of the author that is succeeded;
`to`, optional, the key-form id of the successor; and `next_key_id`, optional,
the content-derived `key_id` (§17.2.4) of the `KeyRecord` of the **next**
successor. At least one of `to` and `next_key_id` is present. `next_key_id`
commits to a key without revealing it. The payload schema is the only
well-formedness rule of the type (`TRZ-FAM-243`). Every other condition of
this block decides only whether a well-formed succession takes effect in a
stream. The `key_id` of a key-form id is the content-derived `key_id` of the
`KeyRecord` that the id embeds: a reader computes it from the event alone, and
needs no key that the events do not carry.

- [TRZ-ENV-108] A reader MUST give a `key.succession` event an effect in a
  stream only when the event is well-formed, its `actor.id` is a key-form id
  (`TRZ-ENV-041`), it carries `stream_id` and `producer_seq`, its signature
  state is `valid`, and its signer and members have one of the three forms of
  `TRZ-ENV-109`. A well-formed `key.succession` that fails one of these
  conditions stays well-formed and takes no effect: it changes no author and
  no commitment, and its disposition comes from the ordered table
  (`TRZ-ENV-105`). A full event has a ULID `actor.id`, so a `key.succession`
  full event never takes effect (`TRZ-ENV-034`).
- [TRZ-ENV-109] A reader MUST classify a `key.succession` event by its signer
  (`actor.id`) and its members as exactly one of the forms of this table, or
  as no form. An event with no form takes no effect.

| Form | Signer (`actor.id`) | Members | Effect |
|---|---|---|---|
| **Commitment** | `from` | `next_key_id`, not the `key_id` of `from`; no `to` | It puts a commitment in force for the current author. |
| **Handoff** | `from` | `to`, not equal to `from`; no `next_key_id` | The author becomes `to` after this position, with no commitment. |
| **Recovery** | `to`, not equal to `from` | `to`; optional `next_key_id`, not the `key_id` of `to` | The author becomes `to` from this position, without a signature by `from`. A `next_key_id` puts the new author's own commitment in force. |

Each key commits only for itself. A commitment names the recovery key of the
author that signs it. A handoff is signed by the outgoing key only, so it
carries no `next_key_id`: the outgoing key cannot choose the recovery key of
the incoming key. After a handoff, the new author writes its own commitment. A
recovery is signed by the incoming key, so it can carry the incoming key's own
next commitment. Examples of no form: a handoff with a `next_key_id`, a
commitment to the author's own key, and a recovery that commits to its own
`to`. An event with no form changes nothing, so a later valid commitment or
handoff stays possible.

*Succession state (reader).* A **succession state** is a pair
`(author, commitment)`: an `actor.id`, and the `key_id` of a commitment in
force, or none. The **incoming succession state** of a position is the state
before any succession at that position takes effect.

- [TRZ-ENV-110] A reader MUST walk the held positions of a stream in the
  order `(stream_epoch, producer_seq)`, MUST apply the step at one position
  (`TRZ-ENV-111`–`TRZ-ENV-114`, `TRZ-ENV-118`) at each held position, and
  MUST take as the incoming state of the next position the state that the
  step gives. The incoming state of the first position of a walk is, by the
  first item of this list that applies: under a configured anchor (step 1 of
  `TRZ-ENV-079`), the `(author, commitment)` of the anchor at its position,
  whether that position is the opening position (stated or omitted) or a
  later one, so that a checkpoint states an incoming state; in the walk of a
  step-6 candidate C, `(C, none)` at the lowest held position
  (`TRZ-ENV-107`); otherwise `(first author, none)` at the opening position,
  where the first author is the author of the stream or of the candidate's
  walk (steps 2–5). A position that the reader does not hold keeps the state
  unchanged.

*The step at one position (reader).* At position p with the incoming state S,
the walk uses the member test of its authority (`TRZ-ENV-104`).

- [TRZ-ENV-111] A reader MUST take as the **effective author** of p the `to`
  of the admissible recoveries at p when p holds one, and `S.author`
  otherwise. A recovery at p is **admissible** when it takes effect
  (`TRZ-ENV-108`) and meets the recovery rule (`TRZ-ENV-117`) against S,
  although its signer is not `S.author`. Every other event at p is
  admissible exactly when its actor is the effective author of p, its
  signature state is one that the member test admits, and, when it is a
  `key.succession`, it takes effect and meets the rule of its form
  (`TRZ-ENV-115`, `TRZ-ENV-116`) against S. So when an admissible recovery
  exists at p, the events by `S.author` at p are not admissible, and their
  disposition is `superseded` (row 6 of `TRZ-ENV-105`), unless an earlier row
  applies. A recovery exists for
  the case where `S.author` can no longer be trusted.
- [TRZ-ENV-112] A reader MUST give each admissible event a **next state**: a
  commitment gives `(S.author, next_key_id)`; a handoff gives `(to, none)`; a
  recovery gives `(to, next_key_id)`, or `(to, none)` without `next_key_id`.
  An event that is not a succession gives S, except at a position with
  admissible recoveries: there it gives the next state of those recoveries
  when they all give the same one, and gives no next state of its own when
  they give different next states.
- [TRZ-ENV-113] When every admissible event at p that gives a next state
  gives the same one, a reader MUST take it as the incoming state of the next
  position. The admissible events at p are members. Two of them with
  different canonical cores are a local finding (`TRZ-ENV-089`).
- [TRZ-ENV-114] When the admissible events at p give two or more different
  next states, a reader MUST report that the stream **forks** at p. The
  admissible events at p are members, and two of them with different
  canonical cores are a local finding. Each distinct next state is a
  **branch**, with the `event_id` values of the successions that give it. An
  event that is not a succession belongs to no branch: the reader lists it
  among the members of p, apart from the branches. The author after p is
  unresolved: no event at a later position is a member, level (c) stops at
  p, and an event at a later position takes its disposition from the
  ordered table, which gives `after-fork` (row 4 of `TRZ-ENV-105`) unless
  an earlier row applies. For example, an event at a later position whose
  signature state is `invalid` stays `invalid` (row 1).

*Rules of the three forms (reader).*

- [TRZ-ENV-115] A reader MUST take a commitment as admissible only when it is
  signed by `S.author` and `S.commitment` is none. While a commitment is in
  force, a second commitment is therefore not admissible: otherwise a thief
  of the current key could replace the commitment with the thief's own key
  and then hand off to it.
- [TRZ-ENV-116] A reader MUST take a handoff as admissible only when its
  `from` is `S.author`, it is signed by `S.author`, and, when `S.commitment`
  is in force, the `key_id` of its `to` equals `S.commitment`.
- [TRZ-ENV-117] A reader MUST take a recovery as admissible only when its
  `from` is `S.author`, `S.commitment` is in force, its signature by `to` is
  `valid`, and the `key_id` of its `to` equals `S.commitment`.

A succession that a form rule does not admit takes its disposition from the
ordered table (`TRZ-ENV-105`), like every event: `refused-succession`
(row 7) when its signature state is `valid`, unless an earlier row applies.
For example, the old author's handoff at a position that an admissible
recovery takes is `superseded` (row 6), a succession before a checkpoint is
`before-anchor` (row 3), and one whose signature state is `invalid` is
`invalid` (row 1).

*Positions without a member and the results (reader).*

- [TRZ-ENV-118] When no event at a held position is admissible, a reader MUST
  take the position as a position without a member and MUST keep the state
  unchanged. The position is a gap when members lie on both sides of it
  (`TRZ-ENV-088`).
- [TRZ-ENV-119] For one set of held events and one verification configuration
  (`TRZ-ENV-080`), the admissible events, the next states, the members, the
  successions and the forks MUST be the same in every storage order. They
  depend only on the events held at each position and on its incoming state.
- [TRZ-ENV-120] A reader MUST report, for each walk, each member succession
  with its position, its form, the author after it and the commitment that it
  leaves in force, and each fork with its position and its branches.

After a member succession, an event by an earlier author at a later position
is `superseded` (row 6 of `TRZ-ENV-105`), unless an earlier row applies. It
takes no part in level (c). In a
`contested` stream, each candidate's walk applies these rules with that
candidate as the first author (`TRZ-ENV-106`).

*Writer rules.*

- [TRZ-ENV-121] While a commitment is in force, the author MUST NOT write
  another commitment.
- [TRZ-ENV-122] One signing key MUST NOT sign two `key.succession` events at
  one position. The rule binds each key, not the position.
- [TRZ-ENV-123] The committed successor MAY write an admissible recovery at a
  position p that already holds an event by the outgoing author, a
  succession included. The recovery takes the position p.
- [TRZ-ENV-129] After an admissible recovery at p, the committed successor
  MUST continue its writes in the epoch of p at p+1, p+2 and so on, by the
  increment of `TRZ-ENV-051` from the position of the recovery, and MAY
  write at a position after p in that epoch that only events of the replaced
  author (the incoming author at p) hold. A successor that loses its position
  follows `TRZ-ENV-052` unchanged: it opens the next epoch at
  `producer_seq = 1` when it still knows its last epoch, and a new stream
  otherwise.
- [TRZ-ENV-124] The recovery and every later event of the successor MUST use
  a fresh `event_id`: the identifier part of `TRZ-ENV-073` has no exception.

`TRZ-ENV-123` and `TRZ-ENV-129` limit the position part of `TRZ-ENV-073` and
the position-reuse clause of `TRZ-ENV-051`, and they scope its increment
clause: the recovery at p is not a re-emission and not a reuse of the
position, and neither is a later event of the successor at a position that
only events of the replaced author hold. The recovery at p and the
successor's next event at p+1 both meet the increment clause as scoped: the
successor's sequence continues by one from the position of the recovery,
within the epoch of p. These statements do not limit `TRZ-ENV-052`. A
position after p that holds an event of any other author, or an earlier event
of the successor, stays under `TRZ-ENV-051` and `TRZ-ENV-073` unchanged. These
are the only exceptions to the position part. A recovery exists for the case
where the outgoing author can no longer be trusted, and the successor cannot
know which positions a thief used, at p or after it. The exceptions add no
reader rule: a reader judges the events at these positions by the step at one
position and the ordered table.
- [TRZ-ENV-125] After a handoff, the new author SHOULD write its own
  commitment as its first event.
- [TRZ-ENV-126] A writer SHOULD generate the next key and store it apart from
  the current key (another device, offline storage), so that one loss does
  not take both.
- [TRZ-ENV-127] A writer that signs with a new key and continues an existing
  standalone stream MUST do so only through a `key.succession` that is
  admissible at the position where the author changes: a handoff signed by
  the current key, or a recovery signed by the committed key. Without one, it
  opens a new stream. This statement limits `TRZ-ENV-045` for a claim of
  `schema_minor` 3 or later: the key-form id still names one key and the
  writer still uses the id of the key that signs.
- [TRZ-ENV-128] A writer MUST write each event at a position with the
  `actor.id` of the author at that position, or, at a position where it
  writes an admissible recovery, of the effective author. This statement
  limits `TRZ-ENV-046` for a claim of `schema_minor` 3 or later: the stream
  has one author at each position, and the author changes only through a
  member `key.succession`.

A writer that wants recovery puts a commitment in force early: as the opening
event of the stream, or right after it. The key of `to` is embedded in its
key-form id, so the commitment and the recovery need no other key material in
the stream.

*Scope.* A succession acts only on the stream in which it is written. An
author with several streams writes a commitment and a succession in each. A
succession is not an identity-wide statement: a reader of one stream cannot
know the positions of another, and an identity-wide rule would let a leaked
key act on streams that it never wrote. An enrolled principal with a ULID
`actor.id` rotates through the identity service of the exchange layer
(§17.2). A `key.succession` by such an actor is well-formed and takes no
effect (`TRZ-ENV-108`). `next_key_id` names one `KeyRecord`. A threshold or a
set of keys is not in this version.

*The revocation limit.* The format cannot revoke a key-form id.

- A thief of key A can write **new streams** as A, and nothing in the format
  marks them. A reader of such a stream has no other evidence.
- In an existing stream, a thief of A can write events at positions before
  the owner's succession. When the thief and the owner write one position,
  the reader sees an equivocation by A, which is evidence of a compromise.
  When they do not overlap, the thief's events are members until the
  succession.
- With a commitment in force, a thief of A cannot choose the successor of A:
  one commitment is in force at a time, and a handoff to another key is
  refused. The owner rotates away by a recovery with the committed key, and
  the later events of A are `superseded`.
- Without a commitment, a thief of A can hand off to the thief's own key. The
  reader cannot tell that handoff from the owner's handoff, unless the owner
  also hands off at that position (a fork).
- An author who needs revocation, or one identity across many streams,
  enrolls and uses §17.2. The pin record holds the same `{alg, public_key}`,
  so a reader that holds the pin relates the enrolled id to the key-form id
  ("Later enrollment" above).

**Scope of the earlier requirements under `schema_minor` 3 (key
succession).** Each of these requirements keeps its statement and its
identifier, and still applies as written to a claim of `schema_minor` 2. A rule
of this block limits it for a claim of `schema_minor` 3, as the table states.

| Identifier | Limited by | What changes for a claim of `schema_minor` 3 |
|---|---|---|
| `TRZ-ENV-045` | `TRZ-ENV-127` | A writer can continue one stream under a new key through an admissible handoff or recovery. The key-form id still names one key, and nothing rotates it. |
| `TRZ-ENV-046` | `TRZ-ENV-128` | The stream has one author at each position. The author changes only through a member `key.succession`. The reader limits of the stream-authority block above stay. |
| `TRZ-ENV-051` | `TRZ-ENV-123`, `TRZ-ENV-129` | An admissible recovery of the committed successor at a used position p is not a reuse of the position, and neither is a later event of the successor at a position that only events of the replaced author hold. The increment clause holds as scoped: the recovery takes p, and the successor continues at p+1. For every other event, the clauses keep the limits of `TRZ-ENV-077` and `TRZ-ENV-088`. |
| `TRZ-ENV-073` | `TRZ-ENV-123`, `TRZ-ENV-124`, `TRZ-ENV-129` | The position part does not bind an admissible recovery of the committed successor, nor a later event of the successor at a position that only events of the replaced author hold. The identifier part binds them: each uses a fresh `event_id`. |

**Worked cases (reader).** Unless a case says otherwise, the stream has an
opening event by the author A with a `valid` signature (step 2,
`authenticated`, first author A). B and C are other key-form signers, and X is
an unrelated key-form signer. Every signature is `valid` unless the case says
otherwise. "A committed to B" means that the incoming state at p is
`(A, key_id(B))`. Every case has the same result in every input order
(`TRZ-ENV-080`, `TRZ-ENV-119`).

| Case | Input | Result |
|---|---|---|
| Planned handoff | No commitment in force. A's handoff to B at p, then events by B. | One stream, author A, then B after p. The handoff is a member succession (form handoff, new author B, commitment none). Members on both sides of p. |
| Loss with a commitment (the example of Appendix B.4) | A's commitment to `key_id(B)` at 1 (the opening), A's event at 2, B's recovery at 3, B's event at 4. | Members 1–4, no gap, no local finding. The commitment is in force from position 2. B's recovery is admissible: `from` is A, the signature by B is `valid`, and the `key_id` of B equals the commitment. B is the author from position 3. Only the holder of the committed key can sign the recovery. |
| Loss without a commitment | Events by A, then events by B, with no succession. | The case "Key changed at resume" above: B's events are `foreign`. The author opens a new stream with B. Nothing relates the two streams. |
| Missing link | A's events 1–5 and B's events 7–9. A's handoff to B at 6 is not held. | Position 6 keeps the state `(A, none)`. B's events are `foreign`, because B is not the author at their positions. Members 1–5. When the handoff arrives, members 1–9. The reader cannot tell a missing link from a forgery. |
| Missing link, no anchor | Only B's events 7–9 (a tail of the stream), no anchor. | Step 6: one candidate, B, with `valid` signatures, so `provisional` with the provisional author B. Members 7–9. |
| Competing links: a recovery against the old author's handoff | A committed to B. At p, B's admissible recovery and A's handoff to C. | The recovery takes the position (`TRZ-ENV-111`): it is a member, and A's handoff is `superseded` (row 6 comes before row 7). No fork. B is the author from p. |
| Competing links: two handoffs, one honors the commitment | A committed to B. At p, A's handoff to B and A's handoff to C. | The handoff to B is admissible and a member. The handoff to C is `refused-succession` (`TRZ-ENV-116`). No fork. The next state is `(B, none)`. |
| Recovery and another event by the new key at one position | A committed to B. At p, B's admissible recovery and B's ordinary event. | Both are members: B is the effective author of p. Both give the same next state, so no fork. One local finding: an equivocation by B at p. |
| Two recoveries and an ordinary event by the new key | A committed to B. At p, two recoveries by B with the different `next_key_id` values k1 and k2, and B's ordinary event. | All three are members of p, and every pair is an equivocation at p. Fork at p with the branches `(B, k1)` and `(B, k2)`, each with its recovery. The ordinary event gives no next state and is listed among the members of p, in no branch. Events after p are `after-fork`. |
| Recovery and the old key at one position | A committed to B. At p, B's admissible recovery and an event by A. | The recovery takes the position. A's event is `superseded`. No fork. |
| Two commitments at one position | No commitment in force. At p, two commitments by A to different keys k1 and k2. | Fork at p with the branches `(A, k1)` and `(A, k2)`. Events after p are `after-fork`. The writer broke `TRZ-ENV-122`. |
| Same successor, different next commitments | A committed to B. At p, two recoveries by B with different `next_key_id` values. | Fork at p: the next states `(B, k1)` and `(B, k2)` differ. |
| A handoff that tries to set the successor's commitment | A's handoff to B that carries a `next_key_id`. | No form: `refused-succession`. The author stays A, and no commitment of B is set. A handoff without `next_key_id`, then B's own commitment, is the valid sequence. |
| Self-commitment | A's commitment whose `next_key_id` is the `key_id` of A, then a commitment by A to `key_id(B)` at a later position. | The first event has no form: `refused-succession`, and it changes nothing. The second puts the commitment to `key_id(B)` in force. |
| Second commitment while one is in force | A committed to B. A's commitment to `key_id(C)` at p. | `refused-succession` (`TRZ-ENV-115`). The commitment to B stays in force. |
| Same successor, same next state | No commitment in force. Two handoffs by A at p, both to B, with different cores (for example, a different `producer_time`). | Both are members. One local finding: an equivocation at p. No fork: both give `(B, none)`. B is the author from the next position. |
| Competing links, no commitment | No commitment in force. Two handoffs by A at p, to B and to C. | Fork at p with the branches `(B, none)` and `(C, none)`. Which branch to follow is the decision of the application (`TRZ-ENV-059`). |
| Successions at different positions | A's handoff to C at p, and a later succession that names A as `from` at q > p. | The earlier succession decides: after p, the author is C. The later one is `superseded` when A signs it, and `refused-succession` when another key signs it with a `valid` signature. C stays the author. |
| An unrelated signer tries to take the stream | A committed to B. At p, B's admissible recovery and X's recovery that names X as `to`. | X's `key_id` is not the committed one, so X's recovery is `refused-succession`. B's recovery stays the member. |
| Valid but unauthorized recovery between members | A's members 9 and 11, and X's recovery at 10 (no commitment to X), the only event held at 10. | X's event is `refused-succession`. No member at 10, and the state stays `(A, …)`. A gap at 10 (`TRZ-ENV-118`). |
| Positioned successions without effect | A's commitment at p, unsigned; then A's commitment at q, with an `invalid` signature; then A's commitment to `key_id(B)` at r and B's recovery at s. | The commitment at p is `unattested` (row 9) and the one at q is `invalid` (row 1). Neither takes effect, so the commitment at r is admissible and puts `key_id(B)` in force. B's recovery at s is a member. |
| A succession by a ULID actor | A positioned `key.succession` whose `actor.id` is a ULID. | No effect (`TRZ-ENV-108`), so it is not admissible. Its disposition comes from `TRZ-ENV-105`: `refused-succession` (row 7) with a `valid` signature, and `unattested` (row 9) when it is unsigned or its signature is `unverifiable`. |
| `event_id` reused across a succession | A's member at 5, A's handoff to B at 50 and B's member at 60, where the events at 5 and 60 share one `event_id`. | One local finding: an equivocation under that `event_id` (one succession chain). No `event_id` entry (`TRZ-ENV-094`). |
| Retained tail with its chain | A's opening, A's handoff to B at 50, and B's events 900–1000. | `authenticated`. Members 1, 50 and 900–1000. B is the author from 51. Gaps 2–49 and 51–899, which an application that knows its retention boundary can disregard. |
| Fork kept through retention | No commitment in force. A's handoff to B and A's ordinary event at 50, then B's events 900–1000. The consumer keeps positions 1 and 50 with both events, and 900–1000. | Before and after retention: a fork at 50 with the branches `(B, none)`, with A's handoff, and `(A, none)`, with no succession; A's ordinary event is a member of 50 in no branch. B's events are `after-fork`. Keeping only the handoff at 50 would wrongly resolve the tail to B, and the rule for retained tails forbids it. |
| Checkpoint at a recovery position | A checkpoint `{author: A, position: (1, 3), commitment: key_id(B)}`, B's recovery at 3 and B's event at 4 (the example of Appendix B.4). | Step 1, `authenticated`, first author `null`. B's recovery at 3 is admissible against the incoming state `(A, key_id(B))`, so B is the effective author of 3 and the author of 4. Members 3 and 4. |
| The same events, another checkpoint | A checkpoint `{author: B, position: (1, 3)}` and the same events 3 and 4. | Step 1, `authenticated`, first author `null`. The recovery names `from` A, who is not the incoming author B, so it is `refused-succession`, and no succession is admitted. B's event at 4 is a member, because B is the incoming author. A checkpoint states the incoming state, and the application is responsible for stating the right one. |
| Commitment and recovery with no opening | A's commitment to `key_id(B)` at 2, B's recovery at 3 and B's event at 4. No opening and no anchor. | Step 6, candidates A and B. A's walk makes 2, 3 and 4 members, with B the author from 3. B's walk makes A's commitment at 2 and B's recovery `refused-succession` (row 7: valid successions that B's walk does not admit). B is subsumed by A and dropped (`TRZ-ENV-099`): `provisional`, provisional author A, members 2–4. |
| Full history versus a checkpoint tail | A's handoff to B at 50, B's member at 60, and an event signed by A at 70. One reader holds the full stream. Another reader holds a checkpoint `{author: B, position: (1, 60)}` and the events 60–70. | Full reader: first author A; B's 60 is a member; A's 70 is `superseded`. Checkpoint reader: first author `null` (reduced claims); B's 60 is a member; A's 70 is `foreign`. |

**Worked cases (writer).** "A committed to B" means that the incoming state at
p is `(A, key_id(B))`.

| Case | What the writers write | Writer result | Reader result |
|---|---|---|---|
| A recovery at a used position | A committed to B. A's event E1 exists at p. B writes an admissible recovery E2 at p, with an `event_id` that differs from the `event_id` of E1. | Conformant (`TRZ-ENV-123`, `TRZ-ENV-124`). | E2 is a member. E1 is `superseded`. |
| The same recovery with a used `event_id` | As above, but E2 has the `event_id` of E1. | A re-emission under the identifier part of `TRZ-ENV-073`, a writer error (`TRZ-ENV-124`). | Decided by the step at one position, as for any held events. |
| An ordinary event at a used position | As above, but a different core that is not a recovery is written at p. | A re-emission (`TRZ-ENV-073`) and a reuse of the position (`TRZ-ENV-051`). | Decided by the step at one position. |
| A recovery at the position of the old author's handoff | A committed to B. A's key signs a handoff to B at p. Then B's key signs an admissible recovery at p, with a fresh `event_id`. | Conformant: each key signs one succession at p (`TRZ-ENV-122`), and the recovery is the exception of `TRZ-ENV-123`. | The recovery takes the position: it is a member, and A's handoff is `superseded`. |
| The successor continues after the recovery | A committed to B. A's key signs a handoff to B at p. A's key (the owner's or a thief's) signs an ordinary event E3 at p+1. B's key signs an admissible recovery at p, then an ordinary event E4 at p+1. Every event has its own `event_id`. | Conformant for B's writes: the recovery takes p (`TRZ-ENV-123`), E4 takes p+1 in the epoch of p by the increment from the recovery (`TRZ-ENV-129`), and p+1 holds only an event of the replaced author A. If B loses its position after the recovery, its next event instead opens the next epoch at `producer_seq = 1` (`TRZ-ENV-052`). | The recovery and E4 are members, and B is the author from p. A's handoff at p is `superseded` (row 6). E3 is by an earlier author after a member succession, so it is `superseded` (row 6), unless an earlier row applies. No fork. |
| The successor at a position of another author | As above, but p+1 also holds an event by X, an unrelated signer, before B writes E4 at p+1. | E4 is a re-emission under the position part (`TRZ-ENV-073`): `TRZ-ENV-129` covers only positions that only the replaced author holds. | Decided by the step at one position: E4 is a member, and X's event is `foreign`. |
| Two successions by one key at one position | A's key signs two commitments at p. | A writer error (`TRZ-ENV-122`). | A fork at p (see "Two commitments at one position" above). |
| A second commitment | A committed to B. A writes a commitment to `key_id(C)`. | A writer error (`TRZ-ENV-121`). | `refused-succession`. |

**Boundaries.** The event-format layer defines events. It does not define the
state that an application derives from them.

- [TRZ-ENV-060] Conformance to the event-format layer MUST NOT require a state store, a
  rebuild of state or a snapshot. These are the consumer's responsibility.
- [TRZ-ENV-061] A reader MUST NOT require a file, a framing between events, a rotation, a
  truncation, an index or a storage order to check an event: the
  specification defines one event as one JSON value and defines none of
  them.
- [TRZ-ENV-062] A consumer MAY retain, compact or discard standalone events by its own
  policy. The format defines no retention and no compaction.
- [TRZ-ENV-063] A product that writes or reads standalone events MUST NOT need a Trenza
  library, broker or service: JSON and JCS (§4.2) and, for signatures,
  Ed25519 or ES256 (§17.2.4) are enough. Trenza stays no dependency of any
  product (§1.2).

---

## 5. Event families

The v1 protocol defines the following families. [TRZ-FAM-001] Types marked **v1** are part of
protocol version 1; **ext** types are reserved extension points that MAY be added
in a minor version without breaking v1 consumers (§19). The normative **per-type
payload schema** — required/optional fields, enums, and correlation rules for
every v1 type — is [`event-schemas.md`](../event-schemas.md); the conformance
fixtures exercise it ([`conformance.md`](../conformance.md)).

| Family | Types | Tier | Notes |
|--------|-------|------|-------|
| Messaging | `message`, `reply`, `reaction` | v1 | `reply`/`reaction` set `parent_id`. |
| Presence & lifecycle | `presence`, `heartbeat`, `stream.start`, `stream.end`, `stream.meta` | v1 | `stream.start` registers the stream and its static metadata (§3.3, §4.4); `stream.end {retire: true}` retires it; `stream.meta` revises static metadata. |
| Status | `status`, `progress`, `summary` | v1 | |
| Directives | `directive`, `question`, `answer`, `command` | v1 | A service that relays them for a person names the person in `on_behalf_of` (§3.1, §15.2). |
| Acknowledgements | `ack` (subtypes = the six states, §7) | v1 | `ack` events carry the acknowledged `event_id` and state. |
| Recovery | `checkpoint`, `handoff` | v1 | Recovery-store/journal handoff pointers (§15.2). |
| Tool lifecycle | `tool.start`, `tool.result` | v1 | `tool.result` frequently uses `attachment` (§11). `agent` and `service` producers only. |
| Metadata | `runtime.revision`, `identity.revision`, `protocol.revision` | v1 | Model/identity/capability changes. `runtime.revision` is `agent`-only (§4.4). |
| Membership | `group.membership` | v1 | `{group, actor_id, op: join｜leave}`, issued by the group owner or an enrollment authority; fixes delivery entitlement (§6.2). |
| Authority | `enrollment.pending`, `enrollment.decision`, `authority.attestation`, `principal.grants` | v1 | The enrollment control plane (§17.2.1, §17.2.3): a pending enrollment surfaced to operators; the authority's approve/reject decision (with the host binding and delegation); a broker's delegated-key attestation or revocation; a delegation-grant change. Always signed; the signer's authority over the subject is a Phase A check (`authority_invalid`). |
| External | `external.fact`, `external.intent` | v1 | The bridge family: discrete external events admitted by a `service` (§5.1, §15.3). `service` producers only. |
| Standalone | `standalone.event` | v1 | The carrier: a full event whose payload is one standalone event, verbatim (§4.8). A `schema_minor` 2 addition (§19). Every kind can carry one. |
| Key | `key.succession` | v1 | Key succession of a key-form author in one standalone stream (§4.8, "Key succession"). A format type with no exchange meaning. A `schema_minor` 3 addition (§19). Allowed for every kind. |

**Allowed types per kind.** The enrolled `actor.kind` constrains the set of
types a producer may emit and the `context` schema (§4.3); `type` alone
constrains the payload — there is no kind × type schema matrix. Anchors:
`runtime.revision` → `agent` only; `tool.*` → `agent` and `service`;
`external.*` → `service` only (a bridge or hub; devices behind a hub appear as
`on_behalf_of.kind = device`, a full-client `device` emits native types);
`stream.*`, `identity.revision`, and every other v1 type → every kind. A type
outside the producer's set is rejected with `type_not_allowed_for_kind` (a
Phase B rejection, §9). The full table is in
[`event-schemas.md`](../event-schemas.md).

**Always-signed control events.** [TRZ-FAM-002] `stream.start`, `stream.end`,
`identity.revision`, `group.membership`, and the Authority family
(`enrollment.pending`, `enrollment.decision`, `authority.attestation`,
`principal.grants`) MUST carry a `sig` that verifies against the pinned key,
regardless of the `require_signatures` setting; verification is a Phase A
binding check (§9), and for an authority operation so is the signer's
authority over the payload's subject (§17.2.3).

**Protocol types and application types.** The family table lists the protocol
types. A type that contains `:` is an **application type**
(`<namespace>:<name>`). An application type belongs to no family, and only an
event that passes the standalone rules (§4.8) carries one. Each v1 protocol
type is either a **format type**, which is valid in a standalone event, or an
**exchange-only type**, whose meaning needs broker state. The application type
grammar and length bound, the reserved protocol namespace, the versioning rule,
the reader rule for an unknown application type, the classification of every
v1 type and the `ext` key convention are in
[`event-schemas.md`](../event-schemas.md), section "Type names and the
event-format layer" (`TRZ-FAM-179`–`TRZ-FAM-208`).

**The carrier.** The Standalone family has one type, `standalone.event`. A
carrier is a full event whose `payload` is one standalone event (§4.8), the
inner event. It is the full event of `TRZ-GEN-005`, and its type is
exchange-only. Its payload rules, the Phase B checks of the inner event with
their refusal codes, and its row in the allowed-types-per-kind table are in
[`event-schemas.md`](../event-schemas.md), section "Standalone family"
(`TRZ-FAM-209`–`TRZ-FAM-233`). The inner signature checks are Phase B content
checks of the payload: they use the public key that a key-form inner
`actor.id` embeds, they are not the pinned-key signature checks of Phase A
(§9), and their codes `inner_alg_unsupported` and `inner_sig_invalid` are
distinct from the Phase A codes `alg_unsupported` and `sig_invalid`.
The wire bindings carry a carrier unchanged, like every other full event: §22
and [`HTTP-BINDING.md`](HTTP-BINDING.md) add no exchange, no member and no
refusal code for it (`TRZ-FAM-221`).

**The Key family.** The Key family has one type, `key.succession`, a
`schema_minor` 3 addition. It is a format type: valid in a standalone event,
with no meaning in the exchange layer. Its effect, the succession of the
author of one standalone stream, belongs to the event-format layer (§4.8,
"Key succession"), and a broker never evaluates it. Its payload schema, its
rows in the classification table and in the allowed-types-per-kind table, the
catalog of a directly submitted full event and the catalog selector of a
carrier's Phase B row 5 are in [`event-schemas.md`](../event-schemas.md),
section "Key family" and section "Phase B checks of the inner event"
(`TRZ-FAM-240`–`TRZ-FAM-250`). A directly submitted full event of the type
is judged by the catalog of its own `schema_minor`, or of the highest lower minor
that the broker supports (`TRZ-FAM-250`), and a
carrier's row 5 by the catalog of the carrier's `schema_minor`
(`TRZ-FAM-247`). `HTTP-BINDING.md` does not change.

### 5.1 The `external` family (bridge ingress)

Trenza carries **discrete external events** — a server crashed, a pipeline
finished, a button was pressed, a webhook fired — not numeric telemetry
(high-frequency telemetry is an explicit non-goal, §1.2, §17.5). Such an event
has a producer (the monitor that reports it), a **subject** (the entity it is
about, §4.3), and a recipient (`routing.target`). A verbatim external envelope
cannot also satisfy the `status` / `directive` / `command` payload schemas, and
the rule "`type` alone constrains the payload" must hold, so bridged events use a
**dedicated family** with exactly two types whose payload schema *is* the
CloudEvents structured JSON envelope (§15.3):

| Type | Meaning | `retention_class` | Ladder expectation |
|---|---|---|---|
| `external.fact` | something happened (crash, pipeline finished, door opened) | `default` | `delivered` suffices |
| `external.intent` | someone wants something to happen (button press, "deploy now") | `directive` (retained until resolved) | a `delivered`-but-never-`processed` intent stays visible as a lost trigger |

- **Payload is the wrapped CloudEvent, verbatim** — `content_type:
  application/cloudevents+json`; `data` is never unwrapped in v1. [TRZ-FAM-003] The envelope's
  lifted fields (`subject`, `on_behalf_of`, `context.external_type`, …) are
  **derived projections** of that payload and MUST be consistent with it (§15.3);
  the payload is the authoritative copy.
- **`service` producers only.** A bridge or hub runs as a `service` principal;
  its `service` context carries the bridge-only lift fields (§4.3). A physical
  device behind a hub appears as `on_behalf_of {kind: device, …}`; a full-client
  `device`, an `agent`, and a `human` emit **native** types and never `external.*`
  (allowed-types-per-kind, above; `type_not_allowed_for_kind` otherwise).
- **Fact vs. intent is chosen per source by the bridge's policy** (default:
  `fact`). **No translation** into `status` / `directive` / `command` payloads
  happens at the bridge. A consumer that wants a native Trenza event **derives**
  one — a rule engine or agent emits e.g. a `directive` with `causation_id` set
  to the `external.*` event. Absence and derived events from an observer
  principal likewise use `subject` to name what they concern.

The complete CloudEvents 1.0.2 wrap + lift contract, the ingress durability
sequence, the retry-identity projection, the batching rules, and verbatim
`external.*` egress are in §15.3. The native → CloudEvents projection is
deferred to v1.x (§20.1).

---

## 6. Addressing and delivery

### 6.1 Scopes

`routing.scope` is one of the normative scopes, and the scope fixes whether a
`routing.target` is present and what it may name — the **routing matrix is
closed**; any other combination is malformed and rejected before admission:

| `routing.scope` | Meaning | `routing.target` | Legal `target.kind` | Additional requirement |
|---|---|---|---|---|
| [TRZ-DLV-001] `direct` | Deliver to the principal-wide inbox for an actor target, or to the owning principal on the registered host for a stream target. | REQUIRED | `actor`, `stream` | The sender is enrolled; a `stream` target names a stream registered to an enrolled principal (§3.3). |
| [TRZ-DLV-002] `group` | Deliver to a named group/channel membership. | REQUIRED | `group` | Group membership (§6.2). |
| `host` | Broadcast to every stream on the **producer's own host**. | FORBIDDEN | — | `context.host_id` is the producer's credential-bound host (§3.4); there is no cross-host `host` broadcast (use `domain` + `group`). |
| `domain` | Broker-domain / organizational broadcast. | FORBIDDEN | — | Domain authorization. |
| `federated` | Global broadcast across the federation. | FORBIDDEN | — | Explicit federation authorization (§14.6). |

`routing.target` is `{ "kind": "actor"|"stream"|"group", "id": "…" }`; the id
is a ULID for `actor` and `stream` and an opaque token for `group`. The
principal's kind is never part of an address: a `direct` message to a human and
to a service both use `target: {kind: actor, id: …}`. Broadcast scopes carry no
`target` at all.

For a `direct` stream target, the registered stream identifies its owning
principal and host (§3.3). Stores of that principal on that host share **one**
delivery entitlement. Any of them using the active endpoint credential may
fetch the event and acknowledge its current attempt under §7. The sender cannot
infer which store processed it from a receipt. [TRZ-DLV-003] Other hosts of the same principal
MUST NOT receive this host-scoped entitlement.

**Routing is producer-owned.** [TRZ-DLV-004] For an `external.*` event the bridge assigns
`routing` from its per-source policy; it MUST NOT take a scope or a target from
the external payload (§15.3), and a CloudEvents attribute that purports to carry
routing stays verbatim in the payload and is ignored for delivery.

### 6.2 Broadcast fan-out and per-recipient delivery state

[TRZ-DLV-005] When recipient membership is known, a broadcast MUST create **independently
trackable delivery state per intended recipient**. [TRZ-DLV-006] A single `delivered`/`processed`
ack for one recipient MUST NOT be interpreted as covering the others. Where
membership is not enumerable (open domain broadcast), delivery is tracked at the
scope level and the specification does not promise per-recipient `processed`.

**A receipt names its recipient.** [TRZ-DLV-007] A broker-authored `delivered` / `processed`
`ack` event ([`event-schemas.md`](../event-schemas.md)) MAY carry the typed member
`recipient {principal, host_id?}` naming the one recipient it concerns. [TRZ-DLV-008] A broker
that produces a receipt at `schema_minor ≥ 1` MUST include it where a producer could
not otherwise tell receipts apart — when the acknowledged event was a `group` or
`host` broadcast, or its delivery is host-keyed (`host_id` present exactly then) —
and MAY otherwise. That is a requirement on **production**; a legacy receipt
(`schema_minor 0`, from a v1.0 broker) carries no member, is valid, and is read as
unattributed (below). The member
is an additive `schema_minor` field (§19): a v1.0 consumer ignores it and
preserves it on forward. [TRZ-DLV-009] A producer MUST read an `ack` as concerning only the
recipient it names. [TRZ-DLV-010] An `ack` that names none is **unattributed**: where the
acknowledged event had exactly one recipient it concerns that recipient, and where
it had several it covers none of them, so a producer MUST NOT derive "delivered"
or "processed" for any recipient from it.

**Entitlement is fixed at acceptance.** Group membership changes through the
always-signed `group.membership` control event (`{group, actor_id, op: join |
leave}`, §5). A recipient's **delivery entitlement** for a `group` event is
determined from the membership in force at the event's `origin_seq`: the
recipient is entitled iff its membership held at that sequence — it joined at
`join_seq < origin_seq` and had not left (`origin_seq ≤ leave_seq`). Later
joins and leaves never change an entitlement already recorded; a `host`
broadcast's recipient set is likewise the host membership (§3.4) at acceptance.

### 6.3 Ordering guarantees

| Axis | Guarantee |
|------|-----------|
| Per stream epoch (`stream_id`,`stream_epoch`) | Total order by `producer_seq`. |
| Per stream | Lexicographic over `(stream_epoch, producer_seq)`; one active epoch at a time (§3.3). |
| Per principal | No order across a principal's streams; each stream is ordered independently. |
| Per conversation | Best-effort causal via `parent_id`; not a total order across producers. |
| Per origin broker domain | Total order by `origin_seq`. |
| Federation path | Per-origin order preserved; cross-origin interleaving at an aggregator is by `recv_seq` and is a local fact (§14.3). |

## 7. Acknowledgement ladder

Delivery state is a **six-rung ladder**. [TRZ-ACK-001] These states MUST NOT be collapsed into
one ambiguous ACK. Each rung is a distinct `ack` event (§5) or an equivalent
observable state.

| # | State | Meaning | Emitted by |
|---|-------|---------|------------|
| 1 | `queued_client` | Committed to the producer's outbox (for an ingress-only origin: the bridge's outbox, §7.2). | Client |
| 2 | `persisted_local` | Durably accepted by the local broker (§9). | Local broker |
| 3 | `replicated_upstream` | Durably accepted by the configured upstream domain. | Aggregator (observed via §14) |
| 4 | `delivered` | Made available to the recipient under the routing scope (§6.1). | Recipient broker/consumer |
| 5 | `processed` | Acknowledged after recipient processing. | Recipient client |
| 6 | `completed` | Optional application-level outcome. | Recipient application |

```mermaid
stateDiagram-v2
  [*] --> queued_client
  queued_client --> persisted_local: broker durable accept
  persisted_local --> replicated_upstream: upstream durable
  persisted_local --> delivered: local recipient
  replicated_upstream --> delivered: remote recipient
  delivered --> processed: recipient ack
  processed --> completed: app outcome (optional)
  completed --> [*]
  processed --> [*]
```

### 7.1 Compaction authority

[TRZ-ACK-002] A client MAY compact (remove) an outbox entry only after a **compaction-authorizing**
acknowledgement. [TRZ-ACK-003] The others are delivery or application receipts and MUST NOT
authorize compaction on their own:

| State | Authorizes outbox compaction? |
|-------|-------------------------------|
| `queued_client` | No (it is the entry itself). |
| `persisted_local` | **Yes**, if the local domain is the authoritative log for this producer and no upstream replication is required by policy. |
| `replicated_upstream` | [TRZ-ACK-004] **Yes**, and REQUIRED before compaction when policy requires upstream durability. |
| `delivered` / `processed` / `completed` | No. These are recipient-side receipts, not producer durability. |

The precise rule, and the crash points around it, are modeled in
[`specs/Acknowledgement.tla`](../../specs/Acknowledgement.tla) and paired with
[`docs/models/acknowledgement.md`](../models/acknowledgement.md).

### 7.2 Producer profiles: durable and ingress-only

There are two producer profiles, and the ladder means the same thing under both:

| Profile | Who | Outbox | Where the ladder starts |
|---|---|---|---|
| **Durable** | A harness session, a human's CLI, a service emitting its own events, a device running a full client. | Owns one (§8). | `queued_client` at the producer, on commit. |
| **Ingress-only** | The *origin* of an external fact admitted by a bridge (§15.3): a webhook sender, a device behind a hub, a crashed server's monitor. | **None.** The origin holds no outbox and no ladder state. | `queued_client` **at the bridge**: the bridge is a durable `service` producer and commits the admitted event to *its* outbox. |

[TRZ-ACK-005] For an ingress-only origin, invariants 1 and 2 of §1.4 hold **from the bridge
onward**: the bridge's commit is the event's `queued_client`, `persisted_local`
keeps its single meaning (accepted by the bridge's local broker), and the bridge
MUST NOT acknowledge the external source before that commit — the source's
acknowledgement is downstream of `queued_client`, never a substitute for it.
Nothing upstream of the bridge is promised by this protocol; what the bridge
promises the source is the §15.3 contract (its response schema and the
all-or-nothing batch rule). The ingress-only origin is modeled as the `ingress`
profile in [`specs/Acknowledgement.tla`](../../specs/Acknowledgement.tla); the
bridge's own admission is [`specs/Ingress.tla`](../../specs/Ingress.tla).

---

## 8. Local-first persistence

### 8.1 Ownership

Each durable producer (§7.2) owns one isolated **client store**, and exactly one
stream lives in it (§3.3). The protocol requires a durable, crash-safe local
store and fixes no storage engine or file format; the reference product's store
is `client.sqlite` ([REFERENCE.md §8](../reference/REFERENCE.md)). The store
holds at least: the stream identity (`actor.id`, `stream_id`, the current
`stream_epoch`, `store_label`, the signing `key_id`) and protocol state; a
durable outgoing **outbox**; inbound **cursors** and deduplication state;
**recovery checkpoints**; and, for an `agent`, runtime metadata revisions
including model changes.

### 8.2 Commit-before-send and crash points

[TRZ-PER-003] The client MUST commit an outgoing event to the outbox (durable `fsync`) **before**
attempting delivery. If the broker is unavailable, the event remains
`queued_client` and the producer continues. Reconnection replays from the outbox
using `event_id` + (`stream_id`,`stream_epoch`,`producer_seq`) and idempotent
acceptance (§10).

The exact crash points and invariants are:

| Crash point | Guarantee |
|-------------|-----------|
| After outbox commit, before send | Event is durable; replayed on reconnect. No loss. |
| After send, before the durable accept is received | [TRZ-PER-004] Event MAY be duplicated on the wire; broker dedup (§10) collapses it. Client stays `queued_client`. |
| After the durable accept, before client records `persisted_local` | On reconnect the client re-publishes; broker dedup returns the existing acceptance (idempotent) while the index holds the event (§10.4). No duplicate accepted. |
| After compaction-authorizing ack, before compaction | Entry re-observed as already accepted; compaction is idempotent. |
| Client store destroyed (key survives) | [TRZ-PER-005] Every `queued_client` entry that the broker had not consumed is **lost and accounted** — never re-sent, never resequenced; a copy already in flight MAY still be accepted and then survives as an ordinary accepted event; accepted entries keep their origin facts. Recovery is an authenticated registry read (writes nothing). For a live entry, a `stream.start` signed by the pinned key at `(last_epoch + 1, 1)` follows, with data from `(last_epoch + 1, 2)`; without one, a new `stream_id` starts at epoch 1. A credential-only holder cannot reopen (§3.3, §17.2.2; `StoreLoss` / `RegistryRead` in the model). |

These are modeled in [`specs/OutboxReplay.tla`](../../specs/OutboxReplay.tla),
paired with [`docs/models/outbox-replay.md`](../models/outbox-replay.md).

---

## 9. Broker acceptance

The host-local broker owns: an **authoritative log** for accepted events (a
domain, §3.1); delivery consumers, acknowledgements, retention, and replication
state; the **stream registry** (§3.3) and the **host registry** (§3.4); a
durable **acceptance/idempotency index** (§10.3); and a **search projection**
(§13.2) that is a rebuildable derivative, not a second authoritative log. The
reference binding of the log and its durable-accept primitive is
[REFERENCE.md §9](../reference/REFERENCE.md).

A broker acknowledges `persisted_local` **only after** the log durably accepts
the event. Acceptance is **conditional** and proceeds in **two phases**; which
phase a rejection belongs to decides whether it consumes a sequence number.

**Phase A — binding.** The candidate is bound to a principal, a stream, and a
position, and every required signature is verified, **before** anything is
written:

- the transport principal is authenticated and equals the subject actor and the
  envelope `actor.id` (`principal_mismatch`, §17.2), and the credential it
  authenticated with is not revoked and its subject is neither suspended nor
  retired (`credential_revoked`, `principal_suspended`, `principal_retired` —
  the **transport fence** of §17.2, evaluated atomically with the acceptance
  transaction so a request either observed the revocation or committed before
  it);
- the envelope parses, and it has the members that bind it (`TRZ-ACC-001`,
  `TRZ-ACC-002` below);
- the envelope `actor.kind` equals the principal's **enrolled** kind
  (`principal_mismatch`, §3.1);
- `context.host_id` equals the credential-bound host (`host_mismatch`, §3.4);
- the stream is registered to the principal, or is being registered by a signed
  `stream.start` — the registration conflicts `stream_key_conflict` and
  `stream_id_conflict` (§3.3) live here;
- the candidate is **exactly the next sequence** `(expected_epoch,
  expected_seq)` under the lexicographic rule of §3.3 — a stale or gapped
  sequence, or an illegal epoch step;
- **every required signature verifies** against the pinned key with a supported
  `alg` — the always-signed control events (§5), authority events, and, when
  `require_signatures` is on, every event (`sig_missing`, `sig_invalid`,
  `alg_unsupported`, `authority_invalid`, §17.2). The signature is missing
  (`sig_missing`) only when the event has no `sig` member. A `sig` member with any
  value is present, also `null`; a value that is not a signature container (§4.7) does
  not verify (`sig_invalid`). For an `identity.revision`
  with `authority: self` the key is the subject's **predecessor** pin — the
  key pinned at the revision's `key_epoch − 1` (§17.2) — which is the current
  pin for the next revision and stays verifiable for a late one; for an
  authority revision it is the publisher's own pin, and the publisher's
  authority over the subject — including the home-domain clause and the
  authority partition of §17.2 — is the `authority_invalid` check.

**Structure errors of the envelope.** The **binding members** are `schema_major`,
`event_id`, `type`, `actor.id`, `actor.kind`, `stream_id`, `stream_epoch`,
`producer_seq` and `context.host_id`. Each one has a **form**:

- `schema_major`, `stream_epoch` and `producer_seq` are integers that are `1` or more;
- `event_id`, `actor.id`, `stream_id` and `context.host_id` are strings that are
  ULIDs (§3.1, §4.3);
- `actor.kind` is one of the four kinds of §3.1;
- `type` is a string. Every other rule about the type is about content.

An error in the form of one of them prevents the binding. The
objects `actor` and `context` are part of the binding: when one of them is
repeated, its members are repeated. Every other error is about content.

- [TRZ-ACC-001] A broker MUST refuse a candidate in which a binding member is
  missing, is repeated, does not have its form (for example a wrong JSON type, or
  an `event_id` that is not a ULID) or has a value outside the closed JSON domain
  (§4.2) with `envelope_unparseable`, in Phase A, unless `TRZ-ACC-002` applies.
- [TRZ-ACC-002] A broker MUST refuse a candidate whose `schema_major` is valid and higher
  than it implements with `unsupported_schema_major`, in Phase A, before it judges
  any other member. A `schema_major` is valid when it occurs one time, has its form
  and is inside the closed JSON domain. The broker judges this member first:

  | `schema_major` | Refusal |
  |---|---|
  | Missing, repeated, not an integer that is `1` or more, or outside the domain (for example `9007199254740993`) | `envelope_unparseable` (`TRZ-ACC-001`) |
  | Valid, and higher than the broker implements | `unsupported_schema_major`, also when another binding member has an error |
  | Valid, and implemented | None for this member. The broker then judges the other binding members (`TRZ-ACC-001`). |

  A broker does not know the shape of an event with a higher `schema_major`. It thus cannot trust the members that would
  bind the event to a stream and a position, and it records nothing. This is different from an unsupported `schema_minor`
  of a carrier (`TRZ-FAM-249`): there, the broker knows the position, and the refusal consumes it.

- [TRZ-ACC-003] A broker MUST judge every other structure error of the envelope in
  Phase B, for example a missing `producer_time` or a `direct` routing with no
  target. When this specification states no code for the broken rule, the code
  is `envelope_invalid`. This rule does not include the `sig` of an event for which a
  signature is required: Phase A judges that `sig` (`sig_missing`, `sig_invalid`,
  `alg_unsupported`). When no signature is required, a `sig` that is not a signature
  container is a structure error of Phase B.
- [TRZ-ACC-004] A broker MUST do the checks of Phase B in this order, and answer with
  the code of the first one that fails:
  1. the closed JSON domain of the document (§4.2, `json_domain_violation`);
  2. the inline limit (§11.1, `inline_event_too_large`);
  3. the allowed types of the actor kind (§5, `type_not_allowed_for_kind`), because
     the other rules of a type have no use for a type that is not allowed;
  4. for a carrier, the checks of its table (`TRZ-FAM-222`) and the check of its
     minor (`TRZ-FAM-249`), in the order that these rules state;
  5. every other content check, except the checks of item 6;
  6. the checks that need the enrollment state of a principal: the delegation grant
     (§3.1, `delegation_not_granted`), and for an `identity.revision` the pin state of
     the subject, the dense-epoch rule and the key history (§17.2: `actor_retired`,
     `identity_conflict`, `identity_revision_stale_epoch`, `identity_epoch_gap`,
     `key_already_enrolled`). An event with an error of its own thus gets the same
     code from each broker, whatever that state is.

The `schema_minor` of a `key.succession` selects the table of the allowed types
(`TRZ-FAM-250`). When its `schema_minor` is missing or is not an integer that is `0`
or more, the broker uses the table of the highest minor that it supports. A broker
that supports no carrier does not allow the type `standalone.event`, whatever the
`schema_minor` of the event is. A broker that supports carriers allows the type, and
the first check of the carrier table judges the `schema_minor`. So for an event with
no usable `schema_minor`:

| Event | Broker of minor 0 or 1 | Broker of minor 2 | Broker of minor 3 |
|---|---|---|---|
| carrier | `type_not_allowed_for_kind` | `carrier_requires_minor` | `carrier_requires_minor` |
| `key.succession` | `type_not_allowed_for_kind` | `type_not_allowed_for_kind` | `envelope_invalid` |
| any other allowed type | `envelope_invalid` | `envelope_invalid` | `envelope_invalid` |

A candidate can break more than one rule of item 5, or more than one of item 6. This
specification gives the rules in one item no order. The broker answers with the code of one broken rule.
A rule about the value of a member applies only when the member is present: a member
that is absent breaks only the rule that requires it. A member that the event must not
have breaks only the rule that forbids it: the broker does not judge its value. A rule that compares a member with
another member, or that uses its value to judge another member, applies only when each
of these members is valid by its own rules. For example:

- A `content_type` outside the media-type grammar is `content_type_invalid`, and the
  broker does not judge the coherence of the payload with it (§11.3). The same applies
  to a media type that the event type does not allow (`external.*`, `key.succession`):
  only the rule of that type gives the code.
- A `target.kind` that the scope does not allow is `target_kind_invalid`, and the broker
  does not judge the form of `target.id` with it.

The closed form of
`on_behalf_of` (`TRZ-FAM-009`) is a check of item 5: the kind `agent`, for example, is
`delegated_agent_forbidden`, not `delegation_not_granted`.
When the refusal records a tombstone, the tombstone holds this code, so each exact
replay (`TRZ-RPL-006`) gets the same answer. The refused `stream.start` of a first registration records no
tombstone (below): the broker judges its repeat again.

**Any Phase A failure writes nothing and advances nothing.** Signature
authority is established before any registration or cursor mutation. This is
the **origin-ingress** rule — a producer publishing to its own broker over its
transport credential; broker-to-broker replication (§14) is a different scope,
admitted by origin facts and `broker_sig` (§14.6). An authority control event
(`identity.revision`, an authority `stream.end`, `enrollment.decision`,
`authority.attestation`, `principal.grants`, `enrollment.pending`) is
published by its authority — the domain authority principal or an attested
broker principal — **as itself**, on its own stream, with the subject in the
payload; the envelope verifies against that principal's own pin like any
event, and its authority over the subject is a further Phase A check
(`authority_invalid`, §17.2.3).

**Phase B — admission** of a bound, attributable, next-sequence candidate:
content checks only — the structure of the envelope beyond its binding members
(`TRZ-ACC-003`), payload schema for the `type` ([`event-schemas.md`](../event-schemas.md)),
the allowed-types-per-kind set (`type_not_allowed_for_kind`, §5), the closed
`context` schema (`unknown_context_field`, §4.3), size limits (§11.1), payload /
`content_type` coherence (§11.3), and the `on_behalf_of` delegation grant
(§3.1). For an `identity.revision` the closed form, the subject's pin state and
the dense-epoch rule of §17.2 are Phase B content checks as well
(`revocation_form_invalid`, `identity_revision_form_invalid`, `actor_retired`,
`identity_conflict`, `identity_revision_stale_epoch`, `identity_epoch_gap`,
`retire_not_authorized`, `key_already_enrolled` for a rotation to a key any pin
history holds),
and an accepted revision's **pin effect** — the new pin, the suspension, or the
retirement effect — is written in the acceptance transaction together with
the tombstone, never separately. No check of the candidate's own signatures
or algorithms lives in Phase B. The one signature check of Phase B is the
content check of the inner event that a `standalone.event` carrier holds as
its payload (§5, [`event-schemas.md`](../event-schemas.md), Standalone
family): it uses only the public key in the payload, and its refusals are
permanent Phase B rejections. A **permanent** Phase B
rejection, except that of the `stream.start` of a first registration (below), records a **rejected tombstone** `(event_id, producer_key, identity, reason)`
(the submission identity of §10.3) in
the acceptance index (§10.3) and advances the registry's `last_seq` to the
candidate's sequence, so the stream never wedges on an entry the client cannot
re-sign; the client marks that outbox entry terminally `rejected`. A
**transient** Phase B outcome (`outbox_full` upstream, fence recovery pending)
records nothing. Rejected tombstones are retained like accepted ones (≥ the
replay horizon). §10.3 states which checks come before the lookup of a stored
`event_id`, and which answer a later submission with that `event_id` then gets
(`TRZ-RPL-006`). **Only Phase B can consume a sequence number.** Where the log append
and the acceptance transaction are separate operations, the order is
**reserve, append, finalize**: the decision — the fence of Phase A judged in the
same serialized store as every pin and credential write (§17.2), the Phase B
outcome, the candidate's position, `event_id`, producer key and `core_digest` —
is made **durable before the append**, the record is appended at the reserved
position, and the acceptance transaction finalizes the reservation into the
tombstone, the cursor, the entitlement rows and the record's own pin or
retirement effect. On restart the broker runs its **rebuild barrier** before
answering any publish: a reservation whose record is in the log at its
position is finalized **from the recorded decision** — never re-judged against
the state at restart, which a credential re-issued in the window may have
changed — and a reservation whose record never reached the log is
**discarded** (nothing was consumed; the retry is a fresh admission). A log
record without a reservation cannot exist
([REFERENCE.md §9.2](../reference/REFERENCE.md)).

**`stream.start` is special** because registration and the epoch step are
*effects* of its admission and its `store_label` is payload — so a malformed
`store_label` (one violating the `[A-Za-z0-9._~-]{1,64}` grammar of §3.3) is a
payload-schema violation resolved in **Phase B**, not a Phase A binding check,
and follows the first-vs-registered rules below. For a **first**
registration (a `stream_id` the registry has never seen) a permanent Phase B
rejection binds nothing and advances nothing — there is no stream to tombstone
into; the key stays free and the client corrects the payload and re-sends
`(1, 1)` under a new `event_id`. For an already-registered stream (a live
entry, or an `expired` reservation reactivated by its own key) a permanently
rejected opener at `(last_epoch + 1, 1)` is tombstoned like any other permanent
rejection: the epoch opens at the tombstone, the registered `store_label` and
capabilities stay in force, and data continues at `(last_epoch + 1, 2)`.

A rejected publish returns a typed error naming the phase and reason; after a
Phase A rejection the client keeps the event `queued_client` and retries per
policy (or resequences, §3.3). The two-phase rule is modeled in
[`specs/OutboxReplay.tla`](../../specs/OutboxReplay.tla) (§16).

**Bridge ingress is upstream of this section.** A bridge admits an external
event at its own boundary — native authentication, source namespace,
CloudEvents validation, dedup (§15.3) — and commits the wrapped `external.*`
event to its outbox like any durable producer; the broker then applies Phase A
and Phase B to that event **unchanged**: the `external.*` payload schema, the
bridge-only `context` fields, the lift-consistency rule, and the `on_behalf_of`
grant are ordinary Phase B checks. A bridge-side rejection is answered to the
external source in the §15.3 response schema and never reaches the broker.

```mermaid
sequenceDiagram
  autonumber
  participant H as Producer client
  participant O as client store outbox
  participant B as Local broker
  participant U as Upstream domain
  participant R as Recipient
  H->>O: commit event (fsync)
  Note over O: queued_client — durable before send
  O->>B: publish (event_id, stream_id, stream_epoch, producer_seq)
  B->>B: Phase A — bind principal · kind · host · stream · next seq · required sig · the transport fence (writes nothing on failure)
  B->>B: Phase B — content checks (permanent rejection → tombstone, seq consumed · first registration → nothing recorded)
  B->>B: Reserve (durable decision + position) → StreamAccept (log) → Finalize (tombstone)
  Note over B: crash after the append → the barrier finalizes from the reservation; crash before it → the reservation is discarded
  B-->>O: durable accept → persisted_local
  B->>U: replicate (§14.2)
  U-->>B: durable → replicated_upstream
  B->>R: deliver → delivered
  R-->>B: processed
  Note over O: compact only after persisted_local (local policy) or replicated_upstream (upstream policy)
```

---

## 10. Replay and deduplication

### 10.1 A substrate's duplicate window is not the guarantee

Any substrate's built-in duplicate suppression is bounded by a short window (the
reference substrate's is two minutes by default, [REFERENCE.md §10.1](../reference/REFERENCE.md)).
An outbox drained hours or days after an outage would be accepted as new events
under such a mechanism alone. Substrate deduplication is therefore an
**optimization, not the protocol's idempotency guarantee**.

### 10.2 The v1 idempotency guarantee

v1 dedup combines four mechanisms:

1. **Globally stable `event_id`** — the durable identity of an event.
2. **The producer key `(stream_id, stream_epoch, producer_seq)`** — per-stream
   ordering enforced at the broker under the lexicographic rule of §3.3: within
   an epoch `producer_seq` is contiguous, and `(last_epoch + 1, 1)` is the only
   legal epoch step. A gap, a replay, a stale epoch, or an illegal epoch jump is
   detected deterministically — a Phase A failure that writes nothing (§9). The
   stream registry's `(last_epoch, last_seq)` is the expectation; the reference
   implementation enforces it with an epoch-qualified per-stream ingest subject
   and an expected-last-sequence publish header ([REFERENCE.md §10.2](../reference/REFERENCE.md)).
3. **Conditional broker acceptance** — the broker accepts only if the sequence
   expectation and the acceptance index agree (§9).
4. **A durable acceptance index** — authoritative record of accepted and
   rejected `event_id`s (§10.3).

The recovery paths that legitimately advance an epoch — store loss with a live
registry entry, an intact store after registry expiry (the re-baseline), and
resequencing after a blocked head — are defined once, in §3.3; the broker never
trusts a client-declared `last_seq`.

### 10.3 Acceptance-index authority and horizon

The acceptance index is keyed by `event_id` and records the producer key
`(stream_id, stream_epoch, producer_seq)`, the **submission identity**,
`origin_seq`, `broker_time`, and —
for a **rejected tombstone** (a permanent Phase B rejection, §9) — the rejection
reason instead of an `origin_seq`. [TRZ-RPL-002] It MUST keep each
tombstone, accepted or rejected, at least until the age of the tombstone (§10.4) reaches
**the largest automatic replay horizon** that is configured in its domain at that time. [TRZ-RPL-003] It MUST NOT be shortened to
the event-retention period if that would admit duplicates.

**Submission identity.** The submission identity of an event is its `core_digest`
(§4.7). A document outside the closed JSON domain (§4.2) has no `core_digest`: a
parser that keeps one of two repeated members would otherwise make it look like
another event. Its submission identity is the SHA-256 digest of its octets as
submitted, and it never equals a `core_digest`. The broker looks up the `event_id`
only after these checks of Phase A (§9), in this order: the transport credential and
its fence, the `schema_major`, the other binding members, and the identity
(`principal_mismatch`, `host_mismatch`). A candidate that fails one of them gets the
refusal of that check, also when the index holds its `event_id`. For example, a
candidate with a stored `event_id` and a valid higher `schema_major` is
`unsupported_schema_major`, not `event_id_reuse`. [TRZ-RPL-006] For a candidate that
passes these checks and whose `event_id` the index holds, a broker MUST answer with an
exact replay when the producer key and the submission identity are both equal to the
stored ones, and with `event_id_reuse` when one of them differs.

**Authority when the horizon exceeds retention.** The
replay horizon can exceed the event-retention period — the reference defaults
are a 30-day horizon and 20-day retention ([REFERENCE.md §18.3](../reference/REFERENCE.md)) — so an
`event_id` can be replayed after its event body has aged out of the
authoritative log. Therefore
the acceptance index is **authoritative in its own right** for the replay
horizon that it covers (§10.4): for each accepted event it retains an **id tombstone** —
`(event_id, producer_key, core_digest, origin_seq, broker_time)` — for **at least the replay
horizon**, independent of event-body retention. The index is not merely
"transactionally rebuildable from the log", because the log no longer holds the
aged-out bodies; the tombstones are the authority. As a recovery path, the tombstone
of an accepted event can be rebuilt from the log while the log **does** still hold the
event. A rebuild adds missing tombstones only. It does not replace a tombstone, accepted
or rejected, that the index holds. When the log holds more than one event with the same
`event_id`, the rebuild uses the last one in the log: the broker accepted it after the
index had deleted the tombstones of the others. A rebuild can thus restore a tombstone
that the index had deleted (§10.4). While
the index holds it again, `TRZ-RPL-006` applies to it. Rejected tombstones are retained on the same terms, and `TRZ-RPL-006`
applies to them as to accepted ones.

The diagram is an example under the reference defaults (20-day retention,
30-day replay horizon); the relation, not the numbers, is normative.

```mermaid
flowchart LR
  A["accepted event"] --> S["Authoritative log (body)<br/>retained for the retention period (example: 20 days)"]
  A --> T["Acceptance index (id tombstone)<br/>retained ≥ the replay horizon (example: 30 days)"]
  S -->|ages out at retention| X["body expired"]
  RP["replay at day 25"] --> T
  T -->|tombstone still present| D["deduplicated — not re-accepted"]
```

### 10.4 The replay horizon and quarantine

An event that is as old as the automatic replay horizon, or older, remains **locally visible** but
enters a **quarantined** state. It is **not** silently discarded and **not**
automatically replayed without an explicit operator policy or a newly identified
attempt. [TRZ-RPL-004] The horizon MUST be configurable upward (the reference default is in
[REFERENCE.md §12.1](../reference/REFERENCE.md)). [TRZ-RPL-005] The
acceptance index horizon MUST be ≥ the replay horizon, and the stream registry
(§3.3) is retained at least as long.

**What a store covers after an increase.** A configured horizon is a duration. An
increase applies to the records that still exist, and does not bring back a deleted
one. The **age** of a record is the time from its **retention start** to the current time
of the store's clock:

| Store | Retention start of a record |
|---|---|
| Acceptance index (§10.3) | The `broker_time` of the tombstone. For a rejected tombstone, this is the time of the rejection. |
| Bridge mapping (§15.3) | The latest of the row's `queued_at`, each operator disposition of its event or of a replacement, and each purge of one of them after a rejection ([REFERENCE.md §8.3](../reference/REFERENCE.md)). |

A record is inside a horizon while its age is less than the horizon. At exactly the
horizon it is outside: its age then no longer prevents its deletion, and the other
conditions of its store still apply. A store **covers** a horizon when no record that it
deleted is inside this horizon now.

For example, the horizon is 30 days, and of all deleted records the latest retention
start is day -40. The horizon becomes 60 days on day 0 and 90 days on day 10. On day 40,
the 90 days go back to day -50, so the store does not cover its horizon. It covers it
when its clock reaches day 50.

The current lookup in the acceptance index decides, and not the horizon. When the index
holds the `event_id`, `TRZ-RPL-006` applies. When it does not, the index cannot detect a
reuse of the `event_id`, also inside an increased horizon. The broker then judges the
submission as a new candidate (§9), and the other checks decide if it is accepted or
refused. The identical event of a deleted tombstone is not accepted again: the stream is
past its position, and Phase A refuses it, for example with `seq_stale`.

§15.3 states the rule for a bridge. A `fetch_id` has a cutoff in place of this limit
([HTTP-BINDING.md §8.2](HTTP-BINDING.md)).

Quarantine is also the consequence of the **after-expiry re-baseline** (§3.3):
when an intact store re-registers its `stream_id` after the registry forgot it,
the broker opens a new epoch and re-baselines, and whatever was still queued
from the previous epoch enters quarantine, whatever its age, rather than being
replayed under a sequence the broker can no longer check.

### 10.5 Crash-point invariants

The specification states, and the models check, these invariants across client
commit, broker acceptance, ack loss, reconnection, outbox compaction, and
federation replay: **no accepted duplicate within the horizon that the acceptance
index covers** (§10.4), **no silent
loss**, **no compaction before a compaction-authorizing ack**, and **monotonic
per-producer acceptance**. No model deletes a tombstone of the acceptance index, so the
models do not check the reuse of an `event_id` after such a deletion. See §16 and the
`specs/*.tla` models.

---

## 11. Payloads and attachments

### 11.1 Inline limit

The provisional v1 maximum **encoded inline event, including its envelope**, is
**512 KiB**. The cap keeps an inline event well below common transport message
limits and keeps oversized bodies out of every replica of the log; larger
content travels as an attachment (§11.2). The reference substrate's limit is in
[REFERENCE.md §18.3](../reference/REFERENCE.md).

### 11.2 Content-addressed attachments

[TRZ-PAY-001] Content larger than the inline limit MUST use an `attachment` reference, not
inline bytes. Attachment **bytes are never silently placed in the event stream**.

```json
"attachment": {
  "digest": { "alg": "sha-256", "value": "base64url…" },
  "byte_length": 5242880,
  "media_type": "application/x-ndjson",
  "locator": "trenza-cas://<domain>/<sha-256>",
  "capability": "optional signed access grant",
  "encryption": { "scheme": "none" }
}
```

The specification defines:

- [TRZ-PAY-002] **Integrity:** the consumer MUST verify `digest` over the fetched bytes.
- **Authorization:** `locator`/`capability` control access; an unauthorized
  fetch fails without leaking bytes.
- [TRZ-PAY-003] **Expiry:** an attachment MAY expire independently of the event; expiry is an
  attachment fact, not an event mutation.
- **Unavailable-attachment behavior:** if the referenced bytes are unavailable,
  the event is still valid and visible; consumers get an explicit
  `attachment_unavailable` condition, never a silent empty payload.
- **Under encryption:** when the payload is end-to-end encrypted, the visible
  attachment metadata is limited to `digest`, `byte_length`, `media_type`, and
  `locator`; the plaintext media semantics are not indexable (§13.4, §17.4).

### 11.3 Payload and content-type coherence

[TRZ-PAY-004] `payload` and `content_type` MUST agree on the payload's JSON representation;
an incoherent pair is malformed at admission (a permanent Phase B rejection,
§9, `payload_content_type_incoherent`):

| `content_type` | Inline `payload` MUST be |
|---|---|
| a JSON media type — `application/json`, any `*/json`, any `*+json` | a JSON value (object, array, string, number, boolean, or `null`) |
| `text/*` | a JSON string holding the text |
| any other media type | a JSON string holding the **canonical base64url** (RFC 4648 §5) encoding of the bytes: unpadded, `[A-Za-z0-9_-]+`, an encoded length never ≡ 1 (mod 4), and zero pad bits — the string re-encodes to itself |

The rule makes a non-JSON, non-text body (a PNG, a CBOR blob, a signed
archive) representable inline without guessing, and gives any later
CloudEvents projection of a native event (deferred to v1.x, §20.1) a single
representation to map a binary body to `data_base64`. `content_encoding` (§4.3) applies to the
transported JSON body as a whole and never changes which row applies.

---

## 12. Outbox bounds, backpressure, and clock handling

### 12.1 Bounds

A durable producer's outbox has two per-stream bounds: a **size limit** and the
**automatic replay horizon** (§10.4). [TRZ-BND-002] Both MUST be configurable. The reference
defaults are in [REFERENCE.md §12.1](../reference/REFERENCE.md).

### 12.2 No silent drop

[TRZ-BND-003] Reaching either bound MUST NOT silently drop an unacknowledged event. A full
outbox **preserves existing entries** and returns explicit
**backpressure / resource-exhaustion** to new enqueue attempts until policy frees
capacity (e.g. after upstream replication authorizes compaction, §7.1).

### 12.3 Backpressure surface

The enqueue API returns a typed `outbox_full` error carrying the current size,
the bound, and the oldest unacknowledged `producer_seq`. The producer decides
whether to wait, escalate, or shed load at the application level; the protocol
never discards on its behalf.

### 12.4 Clock handling

- `producer_time` is retained as an **origin fact** and does **not** decide broker
  acceptance or normal retention.
- **`broker_time` drives retention** (§13).
- Implausibly old or future `producer_time` values are **flagged for diagnostics**
  (a `clock_skew` diagnostic event), never rewritten. An event whose
  `producer_time` predates the retention period is still accepted with a fresh
  `broker_time`; it is not rejected for age alone.

The clock of a producer is not trusted. If `producer_time` drove retention, a wrong or malicious producer clock could
make a broker delete an event early or keep it too long. `producer_time` stays in the event as the statement of the
producer.

---

## 13. Retention and querying

### 13.1 Retention

A broker retains events for a configurable **event-retention period**, driven by
`broker_time` (the reference default is in [REFERENCE.md §13.1](../reference/REFERENCE.md)).
`retention_class` overrides:

| Class | Behavior |
|-------|----------|
| `default` | The configured event-retention period. |
| `directive` | Retained until resolved (answered/acknowledged) or an override elapses. |
| `ack-critical` | Retained while any delivery state is unresolved. |
| `ephemeral` | Shorter retention, applied by **every** domain that holds the event — including a domain that received it by replication. It is **not** a replication filter: v1 replication is unfiltered per source (§14.7), so an `ephemeral` event crosses a federation boundary like any other and then expires quickly on the far side. |

[TRZ-RET-002] Unacknowledged, unreplicated, or unresolved directive events MAY require
retention overrides; retention MUST NOT expire an event that still owes a
compaction-authorizing ack to a producer whose outbox depends on it.

### 13.2 Search projection

The broker maintains a rebuildable **search projection** over
**envelope metadata** (the reference binding is [REFERENCE.md §13.2](../reference/REFERENCE.md)): the non-encrypted envelope members of §13.4 together
with the further envelope members §13.3 lets a consumer filter by (`subject`,
`context.external_type`, the producer label, `context.model`, and the
correlation, causation, parent and conversation identifiers). Search is
**metadata-only in v1**: the projection indexes that set under **every**
profile, plaintext or encrypted, and **never indexes payload text**. Indexing
payload text, with the permission matrix it needs, is a v1.x extension
(§20.1). The projection is **rebuildable** and is not a second authoritative
event log.

An event is held in one of two field sets:

- the **retained-envelope set** — the full metadata above — while the event's
  **body** is retained;
- the **body-less set** — the identity and order facts the broker's durable
  records keep after the body is gone: the event id, the producer key,
  `core_digest`, `origin_seq`, `broker_time`, the origin domain and the local
  acceptance order, and the producing actor and host where the producer is
  local. [REFERENCE.md §13.2](../reference/REFERENCE.md) enumerates it. It
  carries no envelope-only member: a filter on `type`, `subject` or a
  correlation identifier does not match a body-less entry, and a result marks
  the entry as body-less. A sourced event's entry names its origin domain and
  sequence and **no actor**, because its producer is not registered in the
  receiving domain.

**Two sources, one retention rule.** The projection never remembers more than a
rebuild could restore. An event stays in the retained-envelope set while an
accepted body remains — **even past the tombstone horizon**, as with a
`directive` or ack-critical event whose body is kept because it still owes an
acknowledgement (§13.1). When the body expires while an accepted
acceptance-index tombstone remains (§10.3), the entry is **demoted** to the
body-less set. It is **removed** only when both are absent. A tombstone whose
`result` is not `accepted` is not an event and is never indexed.

The projection is rebuilt from the authoritative log for events whose body
remains, and from the acceptance-index tombstones with the permanent records
around them for events whose body is gone.

### 13.3 Cursors and gaps

[TRZ-RET-003] Consumers scan using **opaque cursors** and MAY filter by time range, origin or
broker sequence range, routing scope, event type, actor (kind and id), stream,
**subject** (§4.3, what the event is about), **external-event type**
(`context.external_type`, the original CloudEvents `type` of a bridged event,
§15.3), vendor, model, and other indexed metadata. [TRZ-RET-004] A cursor **MUST fail
explicitly** when the requested history has expired (a typed `history_expired`
error naming the missing range). Silent gaps are unacceptable.

### 13.4 Query under encryption

When end-to-end encryption is enabled, only non-encrypted envelope metadata is
indexable: ids, identities, sequences, times, routing scope/target, type,
priority, `content_type`, and attachment `digest`/`byte_length`/`media_type`.
Encrypted `payload` bodies are **not** full-text indexed. §17.4. The search
projection (§13.2) indexes this metadata set under every profile, so a
plaintext event is searchable by exactly what an encrypted one is.

---

## 14. Federation topology and replication

### 14.1 Topology

- Every host normally has **one local broker** serving its producers.
- [TRZ-FED-002] A broker MAY operate as a **leaf**, an **aggregator/federator**, or **both**,
  under the same protocol.
- Each local broker and aggregator has a **distinct domain** (§3.1).
- Host brokers make **outbound connections** to a pinned upstream identity,
  so they operate behind firewalls and reconnect automatically.
- The first supported topology is a **tree or constrained DAG**. [TRZ-FED-003] Loop prevention
  and deterministic deduplication are REQUIRED before any arbitrary peer mesh.

```mermaid
flowchart TB
  subgraph agg["Aggregator domain AGG"]
    AS["Log: replicates from LEAF-A, LEAF-B"]
  end
  subgraph la["Leaf domain LEAF-A (host A)"]
    LAS["Authoritative log A"]
  end
  subgraph lb["Leaf domain LEAF-B (host B)"]
    LBS["Authoritative log B"]
  end
  LAS -- "outbound connection + cursor-driven replication" --> AS
  LBS -- "outbound connection + cursor-driven replication" --> AS
```

### 14.2 Durable replication, not live propagation

Retained events move between domains through an **explicit cursor-driven
replication service** (the reference binding is [REFERENCE.md §14.2](../reference/REFERENCE.md)).
Live message propagation alone is **not** durable federation. Replication is cursor-driven so a reconnecting
aggregator resumes after its last durably sourced sequence and never skips a gap silently (§14.5).

What a domain offers its peers is itself a holding (§13.1): it expires under the
domain's retention policy, but only after each paired peer has finalized a
record or that record's own horizon has passed, and never silently — a trim is
announced to the peers before it happens. An `identity.revision` a domain
offers its peers is **never** expired from that offer: the pin chain stays
complete, so a later revision always verifies against its predecessors. The
reference binding is REFERENCE.md §13.1 and §14.6.

### 14.3 Origin-fact preservation

Federation preserves the **original `event_id`, `origin_broker_id`,
`origin_domain`, `origin_seq`, `broker_time`, and `producer_time`** (§4.3). [TRZ-FED-004] For an origin
event these are a **fixed binding**: the origin broker assigns `event_id`,
`origin_domain`, and `origin_seq` together at first acceptance, and an aggregator
MUST reject a candidate that presents a known `event_id` with different origin
facts, or a known `origin_seq` under a different `event_id`, as an
`origin_conflict` (§14.7). [TRZ-FED-005] An aggregator MAY assign its own `recv_seq`
and MUST append its domain to `fed_path` (§14.4) without rewriting
origin facts. For example, a changed `broker_time` makes the `broker_sig` of the origin
invalid (§4.7). Cross-origin interleaving at an aggregator is ordered by `recv_seq`
and is a **local fact**, not a global order.

### 14.4 Loop prevention and dedup

Each replicated event carries its `origin_domain` and the ordered `fed_path` of
domains it has traversed (§4.3). On accept, an aggregator **appends its own
domain to `fed_path`**. [TRZ-FED-006] An aggregator MUST NOT source an event whose `fed_path`
**already contains its own domain** — that is a loop (the domain-path check).
Because the check is on the traversal path, not merely the origin domain, an
event that leaves a domain and returns to it is dropped. Deterministic dedup uses
the acceptance index (§10) keyed by `event_id`, so the same origin event sourced
via two paths is accepted once.

### 14.5 Gap detection

Replication tracks per-source `(origin_domain, last_origin_seq)`. A gap
(non-contiguous `origin_seq`) is detected and surfaced; it is never silently
skipped. Recovery re-sources from `last_origin_seq + 1`.

When the records of a gap no longer exist at the source — they expired there
after the peer fell behind its horizon (§14.2) — re-sourcing cannot fill it. The
**one** permitted non-contiguous cursor advance is then an **audited
operator-accepted gap**: an explicit operator act, recorded durably, accepting
exactly the positions the source's signed evidence names as deleted, and only
when they continue each origin's cursor; no retained record is skipped and no
cursor moves backwards. Without that act the source stays stopped. A peer that
does not implement the evidence also stays stopped; it never advances on its
own (REFERENCE.md §14.6).

### 14.6 Authorization and failure

`federated` scope requires **explicit federation authorization**. Replication
is **not origin ingress**: an aggregator admits a replicated event by its
**origin facts and `broker_sig`** — verified against the origin broker's key,
whose attestation the peer checks against the **pinned authority key of the
event's `origin_domain`** (§17.2.3), also when a relay delivered the event — never by a
producer's transport principal; it recomputes `core_digest` over the received
core and rejects a mismatch (§4.7), so a tampered core is detected even when
the producer `sig` is absent. A replicated `identity.revision` is **applied**, never
admitted: a domain other than the subject's home never judges a revision
(§17.2), and the effect of an applied revision — the pin, the suspension, or
the retirement effect — is written in the **same transaction that advances
the replication cursor** past the record, so effect and cursor are never
visible separately and a crash re-applies from the cursor. The one revision a
domain does not apply is a rotation whose key a history it holds already binds,
to another principal or to the subject itself: `key_collision` stops the source like an
`origin_conflict`, until an operator resolution records the record as
collided-not-applied, suspends the subject's copy and advances the cursor
(§17.2). [TRZ-FED-007] Loss of a local
broker MUST NOT prevent clients from enqueueing (§8). [TRZ-FED-008] Loss of a complete host is
recoverable only up to the last event **replicated elsewhere**; unreplicated
events are lost with the host, which is why compaction policy MAY require
`replicated_upstream` (§7.1).

Modeled in [`specs/FederationReplication.tla`](../../specs/FederationReplication.tla),
paired with [`docs/models/federation-replication.md`](../models/federation-replication.md).

### 14.7 Replication filtering and conflict handling

Gap detection (§14.5) relies on `origin_seq` being **contiguous** per source. v1
keeps that guarantee by fixing what filtering means:

- **v1 replication is unfiltered per source.** An aggregator sources a downstream
  domain's **complete retained stream**; it does not drop events during
  replication. `origin_seq` therefore has no legitimate holes, and any
  non-contiguous `origin_seq` at a source is a real gap (§14.5), never a filtered
  skip.
- **Filtering is consumer-side.** Scope/type/actor/stream/model filters (§13.3) apply
  at **query and delivery** time over the replicated log; they never remove
  events from the replicated stream and never create `origin_seq` holes. A
  consumer that wants only `direct` events still receives a gap-free replicated
  log and filters its own view.
- **Server-side replication filtering** — sourcing only a *subset* of a domain's
  subjects, which would make the sourced `origin_seq` legitimately
  non-contiguous — is **out of v1** (§20.1). It requires a per-filter contiguous
  replication cursor so gap detection is defined over the filtered subsequence,
  not the global `origin_seq`.
- **Conflict handling.** Origin facts are immutable (§14.3) and dedup is
  `event_id`-keyed (§14.4), so the same origin event arriving via two paths
  converges to **one** entry with identical origin facts — there is no
  last-writer-wins merge. Two arrivals that share an `event_id` but carry
  **different** origin facts are rejected as an `origin_conflict` diagnostic (a
  forged or corrupted duplicate), never merged.

---

## 15. Interoperability with existing systems

Trenza is a vendor-neutral protocol and reference broker. It is **not** a hard
dependency of any existing system, and no existing system becomes Trenza's
mandatory control plane. A system that already carries agent communication can
integrate as described below.

### 15.1 Existing messaging systems

An existing messaging system can run beside Trenza behind an adapter, for
example while its users move to Trenza. The adapter maps each existing facility
to a Trenza event family and scope. A facility with no counterpart in Trenza's
durable model, for example at-most-once ephemeral messages, stays outside
Trenza. This specification defines no mapping for a particular product.

### 15.2 Existing event journals and control planes

A control plane or an event journal integrates as an ordinary authorized
producer and consumer: an enrolled `service` principal with a broker-allocated
`actor.id` (§3.1). It does not mint its own identity. When such a service relays
a directive from a person, the service is the `actor` and `on_behalf_of` names
the person, under the delegation rules of §3.1. The accountable principal is the
service. The person it acts for is recorded, never impersonated.

An event of the existing system that has no clean counterpart in §5 is a
semantic gap. The adapter documents the gap and does not force the event into an
envelope.

### 15.3 External events: the CloudEvents bridge (wrap and lift)

An **external event** enters Trenza through a **bridge**: an enrolled `service`
principal that runs a full client (a durable producer, §7.2), authenticates an
external source, admits its events, and commits each one as an `external.*`
event (§5.1) to its own outbox. On the outside the bridge speaks
[CloudEvents 1.0.2](https://github.com/cloudevents/spec/tree/v1.0.2); on the
inside only the Trenza envelope exists. The bridge is **source-agnostic** (§1.2):
it admits any authenticated source that presents a valid CloudEvent in the
bounded profile below, and it carries no logic for any specific third party.

**Determinism is self-consistency.** [TRZ-BRG-001] A bridge MUST agree with itself: given the
same policy and the same CloudEvent, one bridge produces the same stored
CloudEvent, the same policy-derived projections (`type`, `subject`,
`on_behalf_of`, `routing`, `retention_class`, `context.external_type`,
`context.data_content_type`), the same retry identity and `admitted_digest`,
and the same retry response. Two independent bridges are **not** required to
produce byte-identical results. [TRZ-BRG-002] Where this section says SHOULD, the rule
narrows an input toward a form that two bridges would also agree on; a
conformant bridge MAY skip it. What a bridge owns — `actor`, the stream fields,
the minted `event_id`, a bridge-sourced `producer_time` and `queued_at`,
`context.host_id` / `service` / `service_version` / `source_policy`, and `sig` —
is bridge-local.

The ingress state machine is [`specs/Ingress.tla`](../../specs/Ingress.tla) (§16).

**Bounded profile.** v1 adopts exactly three parts of CloudEvents and nothing
else:

| CloudEvents 1.0.2 | v1 status |
|---|---|
| [TRZ-BRG-003] **Core attribute model** — REQUIRED `specversion`, `id`, `source`, `type`; OPTIONAL `subject`, `time`, `datacontenttype`, `dataschema`; extension attributes | **Adopted.** Extension attributes are carried verbatim and never interpreted. |
| **JSON event format** — one event (`application/cloudevents+json`), a batch (`application/cloudevents-batch+json`), `data` / `data_base64` | **Adopted.** |
| **HTTP protocol binding** — the **structured** and **batched** content modes | **Adopted.** |
| HTTP **binary** content mode (`ce-*` headers + body) | **Deferred** to a v1.x extension (§20.1): rejected `415 unsupported_content_mode`. |
| Other event formats (Avro, Protobuf, XML); other protocol bindings (Kafka, AMQP, MQTT, NATS, WebSockets); the documented extensions (distributed tracing, partitioning, sequence, expiry, …); the Subscriptions and Discovery APIs; the schema registry; CESQL | **Out of scope.** [TRZ-BRG-004] A bridge MUST NOT require any of them of a source, and a consumer MUST NOT be required to implement any of them. |

Every bridged event is therefore **one self-describing JSON document** —
readable in a log, a fixture, or a request body — and it is value-identical to
what Trenza stores as the `external.*` payload.

**Deferred to v1.x** (§20.1). Three behaviours are not part of v1, each with a v1 rule:

- *Native → CloudEvents egress projection.* v1 egress is verbatim `external.*`
  only (see Egress below); native events are read from the native envelope.
- *`on_behalf_of` templates.* v1: `on_behalf_of.id` is the `source` as received.
- *Relative-`source` resolution.* v1: a relative `source` is
  `400 source_unresolvable`; the adapter mints an absolute `source`.

**Content modes.** [TRZ-BRG-005] A bridge MUST accept an HTTP request whose `Content-Type` is
`application/cloudevents+json` (one event: a JSON object) or
`application/cloudevents-batch+json` (a JSON array of events), each with at
most one parameter, `charset=utf-8` (name and value case-insensitive); any
other parameter or charset — or any control character anywhere in the header
value, which is matched **unstripped** — is refused with the same `415`. Any other
`Content-Type` — in particular a **binary-mode** request, recognisable by its
`ce-specversion` header — is rejected **`415 unsupported_content_mode`** before
any parsing, with nothing committed. A body that is not valid UTF-8 JSON of the
expected shape (an object for the single mode, an array of objects for the batch
mode) is `400 malformed_cloudevent`. Other bindings are not offered at all. The
checks run in this order: native authentication (`401`), content mode (`415`),
then parsing and everything below — an unauthenticated request learns nothing
about what the bridge accepts.

**The boundary: a complete, authenticated CloudEvent — always.**

- **Every event crossing the bridge is a complete CloudEvent** with
  `specversion`, `id`, `source`, and `type` present. There is no "source with
  no id" at this boundary: an **adapter** for a dumb source (a physical button,
  a GPIO line, a third-party webhook) is itself a CloudEvents producer. [TRZ-BRG-006] It is a
  separate deliverable outside this specification and outside the core product,
  and it MUST mint a complete, absolute CloudEvent — including a fresh `id` (a
  ULID is recommended) per occurrence — before handing it to the bridge.
- **Source identity is bound to native authentication.** Each configured
  **source policy** declares (a) the native authentication it verifies (an HMAC
  secret, a bearer token, a hub pairing) and (b) the **`source` namespace(s)**
  it is allowed to speak for. A request that fails native authentication is
  `401 unauthenticated`. A CloudEvent whose `source` falls outside the
  namespaces of the policy that authenticated the request is
  `403 source_unauthorized`.
- [TRZ-BRG-007] **`source` MUST be an absolute, hierarchical URI** (`scheme://authority/path`)
  in the URI profile below. A relative reference (a URI-reference that is not an
  absolute URI) is `400 source_unresolvable`; a string that is not a well-formed
  RFC 3986 URI-reference at all (a bad `%`-escape, a fragment) is
  `400 malformed_cloudevent`. A `source` with no authority (`urn:…`, `mailto:…`)
  is inside the profile but matches no namespace: `403 source_unauthorized`.
  A producer that is not hierarchical sits behind an adapter that mints an
  absolute hierarchical `source`. The `source` is stored **exactly as received**:
  it is the dedup key and `on_behalf_of.id`, and two spellings of one URI are two
  dedup keys, as they are for CloudEvents itself, whose `source` + `id` uniqueness
  is a string property.
- **Namespace matching is on parsed components, never string-prefix.** A policy
  declares each authorized namespace as a parsed tuple
  `{scheme, authority, path_prefix}`. [TRZ-BRG-008] A bridge MUST match a `source` by
  **exact scheme equality** and **exact authority equality** after lowercasing
  the scheme and the host, and by a **path-segment-prefix match at a `/`
  boundary** after removing dot segments (RFC 3986 §5.2.4) — `/hooks/gitlab`
  matches `/hooks/gitlab` and `/hooks/gitlab/x`, never `/hooks/gitlab-evil` and
  never `/hooks/gitlab/../gitlab-evil`. A `source` carrying **userinfo** is
  `403 source_unauthorized` outright. The query is ignored for matching but is
  part of the stored `source` and therefore of the dedup key. [TRZ-BRG-009] A bridge SHOULD
  also apply the rest of RFC 3986 §6.2 syntax-based normalization before
  matching — compare the port by decimal value (`:0443` is 443; the scheme's
  default port is the same as none) and normalize percent-encoding case and
  unreserved characters. Normalization decides membership only, never what is
  stored.
- **One URI profile.** Every URI this section handles — `source`, each
  namespace, and `on_behalf_of.id` — is validated against the **same closed
  RFC 3986 profile** as `on_behalf_of.id` ([`event-schemas.md`](../event-schemas.md)
  rule 2: a valid scheme, well-formed `%`-escapes, an authority parsed by
  component without an IP-literal, **no fragment**). A `source` that carries a
  fragment is `400 malformed_cloudevent` — neither stripped nor preserved.
  [TRZ-BRG-010] `dataschema` is the one deliberate difference, because CloudEvents 1.0.2 types
  it `URI` (absolute), not `URI-reference`: a bridge SHOULD require an absolute
  URI in the same profile **with an optional fragment**
  (`absolute-URI [ "#" fragment ]`, a JSON-Schema pointer being the common case).
- **Physical-layer spoofing** (a forged GPIO edge, a replayed radio frame) is
  outside this protocol: the bridge attests only that an authenticated source
  presented the event.

**Structured-mode validation.** Each event is validated as a JSON document per
the CloudEvents JSON event format before anything else happens; a violation is
`400 malformed_cloudevent` unless a more specific code is named.

0. **JSON domain.** [TRZ-BRG-011] The document MUST be valid UTF-8 JSON of the right shape
   and MUST lie in the closed JSON domain of §4.2: no lone surrogate (literal or
   `\uXXXX`-escaped), no duplicate member name in any object, every number
   exactly representable as an IEEE 754 binary64 (an integer with |n| ≤ 2⁵³, a
   finite float). A document outside it is refused `400 malformed_cloudevent`,
   with nothing committed. <!-- not-a-requirement: rationale for the rule-0 MUST --> This is a MUST at the bridge because the bridge is the
   only party that sees the raw document — a parser discards a duplicate member
   and rounds an integer beyond 2⁵³ before any later validator looks — and
   because its own rule 6 size bound and retry digest need a document that RFC
   8785 JCS serializes losslessly. The check is self-consistency, not
   cross-bridge agreement.
1. [TRZ-BRG-012] `specversion` MUST be exactly the string `"1.0"` (`400 unsupported_specversion`).
2. [TRZ-BRG-013] `id`, `source`, and `type` MUST be present, non-`null`, non-empty strings.
   [TRZ-BRG-014] A REQUIRED attribute encoded as `null` is malformed. **Control characters
   are never part of an attribute:** no context attribute — required,
   optional, or extension, name or string value — and no media-type or
   `Content-Type` parameter may contain a C0 control (U+0000–U+001F) or DEL
   (U+007F); one that does is malformed (`time` keeps `time_malformed`, a
   `Content-Type` keeps `415`). The check runs on the raw string, **before**
   any parsing or normalization, so that a URI-bound value is never
   authorized as one string and stored as another. `data` is exempt: it is
   an opaque JSON value carried verbatim.
3. [TRZ-BRG-015] `subject`, `datacontenttype`, and `dataschema`, when present and non-`null`,
   MUST be non-empty strings. [TRZ-BRG-016] `datacontenttype` SHOULD match the media-type
   grammar of RFC 7231 §3.1.1.1 (`type "/" subtype *( OWS ";" OWS parameter )`,
   as in §4.3 `content_type`), and `dataschema` SHOULD be an absolute URI with an
   optional fragment (the profile above). [TRZ-BRG-017] `time`, when present and non-`null`,
   MUST be an RFC 3339 `date-time` (`400 time_malformed`; `T` and `Z` are
   case-insensitive, RFC 3339 §5.6). The lift renders the instant in UTC
   (table below), and `producer_time` has no rendering for a leap second or a
   year outside `0001`–`9999` (§4.3): a broker refuses an event whose
   `producer_time` is outside that domain. [TRZ-BRG-018] A bridge SHOULD therefore refuse
   `time_malformed` a value it cannot render that way, and SHOULD use these
   narrowings: a leap second (`:60`), the
   unknown-offset form `-00:00` (RFC 3339 §4.3), and an instant whose UTC
   rendering leaves the year range `0001`–`9999` are all `time_malformed`; and
   instants are compared exactly, never truncated or rounded to a fixed
   precision.
4. **Extension attributes** — every other member except `data` and
   `data_base64` — are stored verbatim and never interpreted. [TRZ-BRG-019] A bridge SHOULD
   require a name matching `[a-z0-9]+` and a value that is a JSON string, a JSON
   boolean, or a JSON number that is an integer within the CloudEvents `Integer`
   range (−2 147 483 648 … 2 147 483 647), and refuse anything else
   `400 malformed_cloudevent`.
5. [TRZ-BRG-020] At most one of `data` and `data_base64` MAY be present. [TRZ-BRG-021] `data_base64`, when
   present, MUST be a string holding valid standard base64 (RFC 4648 §4, padded).
   [TRZ-BRG-022] `data` MAY be any JSON value; `data: null` is a value and is kept.
6. [TRZ-BRG-023] Per-policy bounds: a single event MUST NOT exceed the policy's maximum event
   size, and a batch MUST NOT exceed its maximum member count; over a bound →
   `413 too_large`, nothing committed. Size is measured as the byte length of
   the member's **JCS serialization** (§4.2) — a transport-independent number
   that a validator can recompute from a fixture — never the received octets.
   [TRZ-BRG-024] A policy's maximum event size MUST leave the wrapped `external.*` event
   under the inline limit (§11.1); an external event is **always inline** and
   is never spilled into an `attachment`.

**Normalization** is exactly one step, and the result is the **stored
CloudEvent** (member values are preserved; the serialization on the Trenza wire
is the JCS form of §4.2 like every payload): **null optionals are unset**
(JSON event format 1.0.2). [TRZ-BRG-025] Every OPTIONAL context attribute or extension
attribute whose value is `null` (`subject`, `time`, `datacontenttype`,
`dataschema`, any extension) is **removed**, so the `null` form and the omitted
form are identical afterwards — they lift as absent, and hash identically in the
retry-identity projection (a null-vs-omitted retry is an exact retry). The
`source` is not rewritten.

**Wrap.** The stored CloudEvent becomes, verbatim, the `payload` of one
`external.*` event whose envelope the bridge fills as follows:

| Envelope field | Value set by the bridge |
|---|---|
| `type` | `external.fact` or `external.intent` per the policy's **type map** (default `external.fact`; an intent is a CloudEvents `type` the policy names). No other type is ever produced from an external event. |
| `content_type` | `application/cloudevents+json` — always; coherent with §11.3 (a `+json` media type, a JSON object payload). |
| `payload` | the stored CloudEvent. `data` is never unwrapped, inspected, or re-encoded in v1. |
| `actor` | the bridge itself, `{kind: service, id: <the bridge's actor.id>}`; the bridge signs with its own key (§4.7). |
| `stream_id` · `stream_epoch` · `producer_seq` | the bridge's own stream; `producer_seq` allocated in **commit order** (below), so Trenza order equals admission order. |
| `producer_time` | lifted from `time` (table below), else the bridge's receive time. |
| `subject` | lifted from `subject`; absent stays absent. |
| `on_behalf_of` | per the policy's **principal mapping** (below). [TRZ-BRG-026] REQUIRED on every `external.*` event. |
| `routing` | **bridge-owned**, from the policy (§6.1). [TRZ-BRG-027] It MUST NOT be taken from the external payload; a CloudEvents attribute that purports to carry routing stays verbatim in the payload and is ignored for delivery. |
| `retention_class` | [TRZ-BRG-028] `directive` for `external.intent` (REQUIRED); `default` (or absent) for `external.fact`. |
| `context` | `{host_id, service, source_policy: <the policy's name>, time_source: "source" ｜ "bridge", external_type: <the CloudEvents type>, data_content_type?: <datacontenttype, iff present>}` and, optionally, `service_version` — the closed `service` schema of §4.3. |
| `correlation_id` · `causation_id` · `parent_id` · `conversation_id` | absent: nothing inside Trenza caused an external event. A consumer that **derives** a native event sets `causation_id` to the `external.*` event (§5.1). Absent on an operator's release of a quarantined external event too: the replacement links to the held event only through the bridge's disposition row (REFERENCE.md §8.3). |
| `attachment` · `ext` | [TRZ-BRG-029] never: an external event is inline (rule 6), and the bridge MUST NOT copy CloudEvents attributes into `ext`. |

**Lift table** (the ingress projection — every row is a pure function of the
stored CloudEvent and the policy):

| CloudEvents | Trenza | When absent / unmapped |
|---|---|---|
| [TRZ-BRG-030] `source` + `id` | the **dedup key** `(source, id)` → one `event_id`, minted once and bound with `admitted_digest` | both REQUIRED (rule 2) |
| `source` | `on_behalf_of {kind: <policy kind>, id: <the source as received>}` | — |
| `subject` | `subject` | absent → no `subject` |
| `time` | `producer_time` = the **same instant rendered in UTC** (`Z`), fractional digits preserved as given; the payload keeps the original offset form untouched; `context.time_source: source` | absent → the bridge's receive time, `context.time_source: bridge` |
| `type` | Trenza `type` per the policy's type map; the original value → `context.external_type` (indexed, §13.3); `retention_class` per the Trenza type | unmapped → `external.fact` |
| `datacontenttype` | `context.data_content_type` | absent → absent — nothing is assumed, in the payload or in `context` |
| `specversion` | [TRZ-BRG-031] MUST be `"1.0"` (rule 1) | — |
| `dataschema`, extension attributes, `data` / `data_base64` | **not lifted** — payload only | — |

**The payload is the authoritative copy; lifted fields are derived
projections.** [TRZ-BRG-032] They MUST be consistent with the payload, and a conformant
validator checks that consistency on every `external.*` event: `subject` equals
the payload's `subject` or both are absent; `context.external_type` equals the
payload's `type`; `context.data_content_type` equals the payload's
`datacontenttype` and is present iff it is; `context.time_source` is `source`
iff the payload carries `time`, and then `producer_time` is the UTC rendering
of that instant; `retention_class` is `directive` iff `type` is
`external.intent`; `content_type` is `application/cloudevents+json`;
`on_behalf_of` is present with `kind ≠ agent` and `id` equal to the payload's
`source`. An `external.*` event whose lifted fields disagree with its payload is
malformed (`lift_inconsistent`, a Phase B rejection at the broker, §9). A `context` field
that the event requires and does not have is `missing_bridge_context_field` instead
([`event-schemas.md`](../event-schemas.md), `TRZ-FAM-165`).

**Per-source principal mapping.** Each policy declares the `on_behalf_of.kind`
it delegates for — `service` (default: a webhook sender, a monitor), `device`
(a hub or gateway relaying physical devices), or `human` (a chat bridge
relaying a person) — and `on_behalf_of.id` is the `source` as received. A
per-party principal derived from other attributes (a device behind a hub) is
the adapter's job in v1: it mints a `source` that already names that party.
The bridge is always the accountable, signing principal (`actor.kind =
service`); the delegation is admitted under the grant in its enrollment (§3.1),
and `kind: agent` is never delegated (§4.3).

**Ingress durability, precisely.** The bridge is a durable producer, so the
ordinary ladder (§7) starts at its commit:

1. The bridge receives an external event and, in **one write transaction** of
   its client store, writes the `(source, id) → {event_id, admitted_digest, …}`
   **mapping row** *and* the wrapped event's **outbox row**. That commit is the
   event's `queued_client`.
2. **Only after that commit** does the bridge acknowledge the source (2xx). A
   full outbox (§12.3) is answered `503 outbox_full` with `Retry-After` and
   the source retries; the bridge has no other transient refusal in v1 (a
   rate limit, if a deployment wants one, sits in front of the bridge and is
   not part of this contract).
3. `persisted_local` keeps its single meaning — accepted by the bridge's local
   broker — and is reached when the bridge's drainer publishes and the broker
   accepts (§9, applied to the wrapped event unchanged).

The four crash points — (1) before the transaction, (2) after it but before
the 2xx reaches the source, (3) after the 2xx but before publish, (4) after
publish but before the broker's acknowledgement is **observed** — are modeled
in `specs/Ingress.tla`: a crash before the commit leaves nothing durable and
the source's retry is a fresh admission; a crash after it leaves an admitted
event whose retry is answered from the mapping row even though the original
2xx was never seen; at (4) the broker either had not yet accepted, so the
re-publish is a fresh accept, or had **durably accepted and the
acknowledgement was lost**, so the re-publish is deduplicated to that one
acceptance and only the acknowledgement is re-delivered.

**Concurrent ingress is linearized by one serialized write transaction** per
bridge store. Inside it, in order: expire the **eligible** mapping rows (below)
of the keys involved; look up and classify every candidate (exact retry / conflict /
new) against the mapping; check outbox capacity for all new candidates and
reserve it; mint `event_id`s and allocate `producer_seq` in candidate order;
insert the mapping and outbox rows; store the response evidence. Two concurrent
arrivals with the same `(source, id)` serialize on the transaction, and the later one is
classified inside its own transaction. When it finds the mapping row of the first one,
it is `replayed` (equal projection) or `source_id_conflict` (different projection). When
it finds no row, for example because the first one got `503 outbox_full`, it is a new
event. The result is never a raw uniqueness failure and never a partial batch.

**The mapping row stores the original response evidence**, not only the
identity: `{event_id, admitted_digest, queued_at, batch_id?, batch_index?}`.
An exact retry — including one arriving after the original outbox entry was
compacted (§7.1) — is answered from the row
(`status: replayed`, the same `event_id`, the original `queued_at`), so the
response never depends on the outbox. [TRZ-BRG-033] Rows are retained for the **mapping
horizon**, which MUST be at least the replay horizon (§10.4).

**Mapping expiry is a step, not a deadline.** A row is **eligible** for expiry
only when (1) no live outbox copy of its event remains — the entry was compacted
after its authorizing acknowledgement (§7.1) or retired by the operator, and so
was any replacement the operator released in its place — and (2) a full mapping
horizon has passed since its retention start (§10.4). An eligible row is removed only by an actual expiry
step: the transaction above, for the keys it touches, or a sweep. Until then the
row answers. A bridge entry that is **quarantined** (§10.4) keeps its row alive.
So does a release replacement until it is compacted. The operator's release or
drop of a quarantined external entry never writes the mapping row. That release
is an ordinary `external.*` event that carries no correlation field and keeps
the held event's `producer_time`. Its link to the held event is the bridge's
retained disposition row ([REFERENCE.md §8.3](../reference/REFERENCE.md)).

**Retry identity: a stable projection, not the whole core.** `admitted_digest`
is not a digest of the producer-signed core (which carries the bridge-allocated
`event_id`, stream fields, `producer_seq`, and a `producer_time` that changes on
every receive of a time-less CloudEvent). It is `sha256:<64 hex>` over the JCS
form (RFC 8785, the canonicalization of §4.2) of the **retry-identity
projection**, which contains only source-determined and policy-determined
content and is computable from the candidate alone:

```
retry_identity = {
  payload,          // the stored (normalized) CloudEvent, verbatim
  type,             // external.fact | external.intent — the policy outcome
  subject,          // lifted; an absent subject stays absent (omitted member)
  on_behalf_of,     // the policy outcome
  routing,          // the policy outcome
  retention_class,  // the policy outcome (omitted when absent)
  context: { external_type, data_content_type }   // present members only
}
```

Explicitly **excluded**: `event_id`, `stream_id`, `stream_epoch`,
`producer_seq`, `producer_time`, `context.time_source`, `context.host_id`,
`context.source_policy`, `context.service`, `sig`. A time-less CloudEvent
received twice gets two different receive times and is still the same event;
a renamed policy or a redeployed bridge does not turn a retry into a conflict.
Because rule 0 admits only documents that JCS serializes losslessly, the digest
is a function of the document: `1.0` and `1.00`, `-0.0` and `-0` are one value,
so a retry spelled either way is an exact retry.

**Dedup: exact retry vs. id reuse.** [TRZ-BRG-034] On a later arrival with the same
`(source, id)`, when the transaction finds the mapping row after its expiry step: an
equal `admitted_digest` is an **exact retry** — idempotent, answered `200` with `status: replayed`, the same
`event_id`, the original `queued_at`, no mutation; a different digest is
**`409 source_id_conflict`**, nothing committed — a source MUST NOT reuse an
`id` for a different event, and the horizon bounds the evidence, not the rule.
When the transaction finds no row, for example because the row **expired**, the bridge
judges the arrival as a new event, also inside an increased mapping horizon (§10.4). It
admits it with a new `event_id`, or refuses it as any other new event, for example with
`503 outbox_full`. A
downstream consumer that must dedup such an arrival uses `(source, id)` in
the payload. An elapsed horizon is not an expiry. While the row is still
present, an exact retry is answered `200 replayed` with the original
`event_id` and `queued_at` and writes nothing. This holds while the entry is
quarantined, after an audited drop, and after a release, and the answer never
names the replacement. Purging a rejected event on that release chain keeps
the original retry evidence available for at least a full mapping horizon
after the purge ([REFERENCE §8.3](../reference/REFERENCE.md)). A null-then-omitted retry and a retry after compaction
are both exact retries.

**Batches: all-or-nothing, with intra-batch equivalence classes.** One HTTP
response covers a whole `application/cloudevents-batch+json` request, so:

1. **Whole-batch prevalidation** before any commit: every member is validated
   (rules 1–6, source and namespace). Any invalid member → the **entire batch is
   rejected**, nothing committed; the error body names every offending member.
2. **Intra-batch equivalence classes, deterministically ordered.** Members are
   grouped by `(source, id)`; a class's **representative** is its first member
   in input order, and classes are ordered by their representative's index.
   Members of one class with equal retry identities **coalesce** into a single
   admission; a class holding unequal retry identities rejects the whole batch
   `409 source_id_conflict` before commit.
3. Every class is classified as a unit against the mapping (exact retry /
   conflict / new); backpressure is evaluated for the **whole** batch over its
   new classes — if the outbox cannot take them all → `503 outbox_full`,
   nothing committed.
4. Otherwise every new class's mapping + outbox rows are committed in **one
   transaction**, `producer_seq` allocated in class order; **2xx only after that
   single commit**. Every envelope committed by one transaction carries the
   bridge's one `actor`, `stream_id`, `stream_epoch`, and `context.host_id`, a
   fresh `event_id` (never one the mapping already holds), and `producer_seq`
   values **contiguous** in class order (`n, n+1, …`) — and contiguous
   **across commits** too: the bridge's stream is dense per epoch (§3.3,
   §6.3), so the first sequence of the next commit on the same stream and
   epoch is the previous commit's last `+ 1`. A conformant validator checks
   all of it (a fixture states the stream's prior last sequence when its
   first modeled commit is not the epoch's first). A crash before the commit
   leaves nothing durable and the source's retry is idempotent class by class.
5. An **empty batch** (`[]`) is valid and answered `200` with `count: 0`.

There is never a committed partial prefix. Worked example: the batch
`[A, B, A, C, B]` (both repeats byte-equal to their first member) forms the
classes `A{0,2}`, `B{1,4}`, `C{3}`; if none was seen before, the response is
`201` with member statuses `admitted, admitted, coalesced, admitted, coalesced`,
the three `event_id`s allocated in the order A, B, C. Had B been admitted
earlier, its members would read `replayed` and `coalesced` with the original
`event_id`. Had the second A differed in one byte, the whole batch would be
`409 source_id_conflict` naming member 2, nothing committed.

**Ingress response (the bridge's reply schema)** — media type
`application/vnd.trenza.ingress-result+json`:

- **Single event:** `201` for a newly admitted event, `200` for an exact retry;
  body `{"event_id": "<ULID>", "status": "admitted" ｜ "replayed", "queued_at": "<RFC 3339 UTC>"}`.
- **Batch:** `201` if any class was newly admitted, else `200`; body
  `{"count": N, "results": [{"index": i, "status": "admitted" ｜ "replayed" ｜ "coalesced", "event_id": "<ULID>"}, …]}`
  — exactly one entry per member, in input order; a `coalesced` member carries
  its class representative's `event_id`. Every body is a **closed** object:
  a result entry is exactly `{index, status, event_id}`, a `members` entry
  exactly `{index, error}`, and `count` / `index` are JSON integers (a JSON
  boolean is not an integer).
- **Error:** the status below with body `{"error": "<code>", "members": [{"index": i, "error": "<code>"}, …]?}`,
  `members` present exactly when a **batch** error is attributable to
  individual members (prevalidation, `source_id_conflict`) and then naming
  every offending member; absent on a single-event error and on a whole-request
  refusal (`401`, `415`, a malformed batch document, `413`, `503`). On any
  error nothing is committed. [TRZ-BRG-035] A bridge MUST return an applicable code from the
  table below. [TRZ-BRG-036] **Which applicable code wins is a SHOULD:** within one member,
  the first failing check in this section's order — rule 0, rule 1, rules 2–5
  (attribute-major: `id`, `source`, `type`, then `subject`, `time`,
  `datacontenttype`, `dataschema`, then extensions in UTF-16 name order; for
  each attribute presence → not-`null` → type and non-emptiness → control
  characters → grammar), rule 6, then `source` form, then namespace; across a
  batch, the top-level `error` is the code of the lowest-index offending
  member while `members` lists every offender with its own code. Conflict
  classification (`source_id_conflict`) runs only on a batch that passed
  prevalidation entirely, and backpressure (`503`) only on one that also
  classified cleanly.

| Code | HTTP | Meaning |
|---|---|---|
| `unauthenticated` | 401 | native authentication failed |
| `unsupported_content_mode` | 415 | `Content-Type` is neither structured nor batched (binary mode included) |
| `malformed_cloudevent` | 400 | not the expected JSON shape, or a violation of rules 0, 2–5 without a more specific code |
| `unsupported_specversion` | 400 | `specversion` is not `"1.0"` |
| `source_unresolvable` | 400 | a relative `source` (v1 resolves none) |
| `source_unauthorized` | 403 | the `source` is outside the policy's namespaces, or carries userinfo |
| `time_malformed` | 400 | `time` is not an RFC 3339 `date-time` |
| `source_id_conflict` | 409 | the same `(source, id)` with a different retry identity — in the mapping or inside the batch |
| `too_large` | 413 | an event or batch exceeds a policy bound or the inline limit |
| `outbox_full` | 503 | backpressure (§12.3); `Retry-After` — the only transient refusal |

**The ladder is truthful at the source.** The source's 2xx means
`queued_client` at the bridge, never more (§7.2). The bridge cannot promise the
source `delivered` or `processed`; an `external.fact` that is delivered and
never processed is complete, an `external.intent` in the same state stays
visible as a lost trigger under its `directive` retention (§5.1).

**Egress — verbatim `external.*` only.** An `external.*` event delivered to a
CloudEvents consumer is emitted as its stored payload, **verbatim** — omissions
preserved (an absent `time` stays absent; `producer_time` is envelope-only and
never materialized), no attribute added or re-derived from the lifted fields. v1
defines no other CloudEvents emission: a CloudEvents consumer receives only
`external.*` events, and a native Trenza event (any non-`external.*` type) is
read from the native envelope. A lossy native → CloudEvents projection is
deferred to v1.x (§20.1).

**Semantic gaps are documented, never forced.** Trenza routing, the ladder,
signatures, and stream identity have no CloudEvents counterpart and are not
invented as extension attributes; CloudEvents `dataschema` and extension
attributes have no envelope counterpart and stay in the payload. A consumer
that needs either side reads the native envelope.

---

## 16. Formal models

Four **protocol** mechanisms are modeled in TLA+ with runnable TLC
configurations; the trust control plane (§17) follows them as a split of four
modules, described after the table. The reference product's own bindings carry three further models of
their own ([REFERENCE.md §16](../reference/REFERENCE.md)); they assume these four
rather than restating them. Reproduction instructions for all of them are in
[`specs/README.md`](../../specs/README.md).

| Model | File | Checks |
|-------|------|--------|
| Acknowledgement ladder | [`specs/Acknowledgement.tla`](../../specs/Acknowledgement.tla) | Ladder monotonicity; compaction only after an authorizing ack that the client learned; the **ingress-only** profile — the external source is acknowledged only after the bridge's `queued_client` commit (§7.2). |
| Outbox replay | [`specs/OutboxReplay.tla`](../../specs/OutboxReplay.tla) | Commit-before-send; each `event_id` and each producer key consumed at most once; **reserve, append, finalize** — the decision durable before the log append, consumption at finalization, a crash in either window closed by the barrier that finalizes a landed reservation from the recorded decision and discards an unlanded one (`StreamImpliesReservedOrIndexed`, `FinalizeFromReservation`, `DiscardConsumesNothing`); contiguous acceptance per epoch; no accept while the index is inconsistent; the **epoch transition** (`+1` accepted, `+2` and stale rejected); the **stream registry** (first writer wins, `stream_key_conflict`; permanent reverse uniqueness, `stream_id_conflict`; retired never reactivated, expired reactivatable by the same key only; the after-expiry re-baseline); the **two-phase rule** (a Phase A failure never advances; a permanent Phase B rejection advances exactly one, except on a first registration); **client-store loss** — an explicit, attributed loss of every entry that the broker had not consumed (`AccountedLoss`, `NoSilentLoss`); only a lost entry that was on the wire or reserved at the loss can still be accepted (`LateAcceptOnlyIfInFlight`) and nothing lost is ever re-sent (`LostNeverResent`); accepted entries untouched (`AcceptedSurviveStoreLoss`); the epoch reopened only by a signed opener (`EpochAdvanceRequiresKey`), after the opener no old-epoch copy is newly consumed (`OpenerFencesOldEpoch`) (§3.3, §8.2, §9, §17.2.2). |
| Federation replication | [`specs/FederationReplication.tla`](../../specs/FederationReplication.tla) | Origin-fact preservation; **path-based** loop prevention; `event_id` dedup (distinct from `origin_seq`, non-redundant with the cursor); rejection of an unpinned origin and of a mismatched `event_id`/`origin_seq` pair; contiguous gap detection. |
| External-event ingress | [`specs/Ingress.tla`](../../specs/Ingress.tla) | The **atomic mapping + outbox commit** as `queued_client` at the bridge, the 2xx computed from the committed row and pending until the source observes it — a lost 2xx is re-answered from the row (`OutboxImpliesMapping`, `MappingImpliesCommitted`, `PendingImpliesCommitted`, `TwoxxAfterCommit`); retry-identity dedup — an exact retry re-answers the same `event_id` **and the stored response evidence**, a `source_id_conflict` mutates nothing, classification is independent of the outbox so a retry after compaction still replays (`KeyMapsAtMostOneOutbox`, `ResponsesCanonical`, `EvidencePreserved`, `CanonicalStable`); the **mapping horizon** — a row expires only once no live copy of its event remains and the applicable retention horizon has elapsed (REFERENCE §8.3) and a post-expiry arrival is a fresh admission with a new `event_id` (`ExpireOnlyWhenSettled`, `ExpiryRespectsDurableFacts`, `EidIdentifiesOneKey` over live ∪ expired); **quarantine recovery** — an operator drop or release is one atomic step that never writes the mapping, a replacement is linked only by its disposition record, and nothing minted is lost (`ReleaseLinked`, `DisposedNeverLive`, `NoSilentLoss`); **all-or-nothing batches** with first-appearance equivalence classes and `producer_seq` dense in commit order from 2 — seq 1 is the bridge's epoch `stream.start` (`SeqDense`, `FirstDataSeqIsTwo`); the four crash points, including a **lost acknowledgement** re-published and deduplicated to at most one acceptance (`AtMostOneAccept`, `AckedImpliesAccepted`, `AcceptedImpliesAdmitted`, `WireImpliesAdmitted`) (§7.2, §9, §10, §15.3). |

**The trust control plane is modeled as a split of four modules** (§17.2). Each
module owns one slice, which keeps its state graph small. The interface between them is
stated in
[`docs/models/enrollment.md`](../models/enrollment.md):

| Module | Slice |
|---|---|
| [`specs/Enrollment.tla`](../../specs/Enrollment.tla) | the `identity.revision` pin machine and its three pin states, the authority partition and the attestation gate, the pin-state half of the transport fence, reserve → append → finalize with the key claim and the crash barrier, the one key namespace |
| [`specs/EnrollmentRemote.tla`](../../specs/EnrollmentRemote.tla) | the remote copy: apply in the home log's order with the effect and the cursor in one transaction, defer on a transient claim, stop on a durable owner (`key_collision`), the operator resolution (without its audit record) |
| [`specs/EnrollmentLedger.tla`](../../specs/EnrollmentLedger.tla) | extends the core with the permanent Phase B refusals, the fence's write-freedom and the retention sweep |
| [`specs/EnrollmentRecord.tla`](../../specs/EnrollmentRecord.tla) | the enrollment channel: the record machine, nonces and session binding, token accounting, host enrollment, credential re-issuance, the local-first commit |

The modules compose through a **stated interface**, not a product state space
(`docs/models/enrollment.md`, "The assumed interface to the enrollment channel";
`docs/models/enrollment-record.md`, I1–I5). What remains abstracted is named in
each prose partner: wire shapes and signature profiles (discharged by the
fixtures and `make check-signatures`), clocks and attestation freshness, the
off-host preflight, and credential state: the core's fence reads only the route and the
pin state.

---

## 17. Security and trust model

### 17.1 Trust boundaries

Discovery **identifies candidates**; it does **not** establish trust. Trust uses:
local filesystem boundaries, generated keypairs, signed challenges, pinned
identities, and explicit enrollment.

| Boundary | Mechanism |
|----------|-----------|
| Same process | In-process; not a network boundary. |
| Same host (external) | Loopback TCP on `127.0.0.1` + a per-host credential file ([REFERENCE.md §18](../reference/REFERENCE.md)); the credential file mode is the boundary between the host and everything off the host. |
| Same host (between principals) | **One trust domain by default** — see §17.1.1. Cross-principal authentication is enforced only when `require_signatures` is enabled for the scope. |
| Same LAN | mDNS/DNS-SD candidate discovery + the challenge/proof exchange of §17.2.1 (steps 2–3) + pinning. |
| Cross-network | DNS SRV / well-known endpoint / explicit config / an authority-signed enrollment token (§17.2.1) + the pinned domain authority anchor. |
| Origin ingress | A producer publishing to its own broker: the transport credential's `(actor_id, host_id)` binding and the Phase A admission rule (§9); signatures per `require_signatures`, always for control events. |
| Federation | Outbound connection to a **pinned** upstream identity; replicated events are admitted by origin facts and `broker_sig` of the event's `origin_domain`, which the receiver has pinned, never by a producer's transport principal (§14.6, §17.2.3). |

#### 17.1.1 The same-user, same-host trust domain (v1 default)

By default `require_signatures` is **off** ([REFERENCE.md §18.3](../reference/REFERENCE.md)) and same-host access is
gated by a single per-host credential file at mode `0600`. Any process running
**as the same OS user** can read that credential and therefore connect to the
local broker. v1 is explicit about the consequence: **all same-user processes on
one host are one trust domain.** A sibling process holding principal P's
transport credential can submit as P — but only as P, with P's **enrolled**
kind, on P's bound host: the admission rule (§9) binds `actor.id`, `actor.kind`,
and `context.host_id` to the authenticated credential, so what the default does
**not** prevent is a same-user process *using* a local principal's credential;
it never lets a process invent a principal, a kind, or a host.

The impersonation boundary that v1 *does* enforce is **outside** that domain: a
different OS user, a different host, or a federation peer cannot post as a local
principal without the credential and the pinned key. To make the cross-principal
boundary *within* a host a real security boundary, an operator sets
`require_signatures = on` for the relevant scope; brokers then reject any event
whose `sig` does not verify against the sender's pinned key (§17.2), and the
impersonation claim in the threat table (§17.5) applies to same-user processes as
well. The always-signed control events (§5) are verified regardless of the
setting. This is a deliberate v1 default: zero-configuration local use trades
intra-host isolation for no setup, and operators opt into isolation.

**Per-principal transport identity is attribution and least privilege, not
isolation.** The ladder has three rungs; v1 specifies the first two and names
the third:

1. **A per-principal transport credential plus the admission rule** (§9): the
   credential is bound to one `(actor_id, host_id)`, so the substrate attributes
   every publish to a principal and the broker binds `actor.id`, `actor.kind`,
   and `context.host_id` to it — a process can act only *as* the principal whose
   credential it holds, never invent one. The substrate binding is
   [REFERENCE.md](../reference/REFERENCE.md) (subject-encoded credential
   attribution).
2. **`require_signatures`**: every event verifies against the sender's pinned
   key, so holding a credential without the private key is no longer enough to
   post as that principal.
3. **A credential-isolation boundary** — a distinct OS user per principal, a
   local signer behind a socket with peer-credential checks, or a secure
   element — so that a sibling process cannot obtain the credential or the key
   at all. Named here; specified by the deployment, not by v1.

An operator who reads rung 1 as isolation misapplies the threat model (§17.5).

### 17.2 Identity and enrollment (prose, v1)

- Each principal (`actor.id`) is bound to a keypair at enrollment — `ed25519`
  (mandatory-to-implement) or, where the domain allows it, `es256` (§17.2.4).
  The private key never leaves the principal's key custody (§3.1; for an agent,
  the local runtime directory, [REFERENCE.md §18](../reference/REFERENCE.md)).
- Enrollment establishes the `actor.id` ↔ public-key binding via an
  authority-signed enrollment token or an authority-approved pending
  enrollment, then **pins** it. The durable **enrollment record** holds at
  least: `actor_id` (broker-allocated ULID), `actor_kind` (immutable, §3.1),
  the pinned `KeyRecord` and `key_epoch`, the `delegation: [kinds]` grant
  (§3.1), and the bound `host_id` of each transport credential issued to the
  principal (§3.4). The enrollment transcript, the token profile, pending
  approval, and result recovery are §17.2.1; credential re-issuance and host
  enrollment are §17.2.2; authority keys and operations are §17.2.3.
- Every **transport credential** is bound to one `(actor_id, host_id)`; the
  broker registers hosts and mints `host_id` (§3.4). Admission rejects an
  envelope whose `context.host_id` is not the credential's bound host
  (`host_mismatch`).
- [TRZ-SEC-001] Events MAY be signed (`sig`, §4.3) over the JCS form; a broker MAY require
  signatures for a scope; the control events of §5 are always signed.
- **Key rotation** publishes an `identity.revision` event introducing the next
  key; consumers pin the new key after verifying the chain.
- **Revocation** publishes an `identity.revision` marking the key revoked; the
  subject is **suspended** until an authority restores it (the rules below).
  Revocation is durable and federates as an ordinary event.
- **Retirement** is a revocation with `retire: true`, authority-signed only; it
  is absorbing and federates like any revision.

Normative rules for `identity.revision` (the v1 trust control-plane). A
principal's **pin** is one of three states — `pinned(p)` (the key at epoch `p`
is current), `suspended(p)` (every key at epoch ≤ `p` is retired and no key is
current) or `retired` (absorbing) — and every rule below is stated against it.
Their formal models are listed in §16.

- **Issuer/authority.** [TRZ-SEC-002] An `identity.revision` for an `actor.id` (payload
  `actor_id`) MUST carry a `sig` (§4.7). With `authority: self` the subject
  publishes it on its own stream and `sig` is by the key that was pinned for
  the subject **at `key_epoch − 1`** — the **predecessor key**, read from the
  subject's pin history. For the next revision that is the current pin, so the
  ordinary rule holds; the predecessor rule matters only for a **late**
  revision (one that arrives after its epoch was already taken), which stays
  *bindable* in Phase A and is refused in Phase B by the epoch rule below
  instead of failing as an unverifiable signature — the two authorized routes
  then consume sequences identically. With `authority: enrollment` an
  **authority-holding principal publishes it as itself** — the domain authority
  principal on its own stream, or a broker principal with an effective
  attestation on its own stream (§17.2.3) — with the subject in the payload,
  `sig` by the **publisher's** own pin (the ordinary Phase A rule), and the
  publisher's authority over the subject checked as §17.2.3 (`authority_invalid`
  otherwise) — a check that includes the **home-domain clause** and the
  **authority partition** below. A **genesis** revision (`authority:
  enrollment`, `key_epoch: 1`) has exactly **one** route: the broker that
  committed the enrollment publishes it, on its own stream, sequenced by that
  stream's cursor, signed with its effective attested key (§17.2.1, §17.2.2); a
  genesis published by any other principal — the domain authority principal
  included — is `authority_invalid`. [TRZ-SEC-003] The payload `authority` field
  (`self`｜`enrollment`) is a *claim* only: it MUST match the key that produced
  `sig`, and a revision whose `sig` is absent, unverifiable, or inconsistent
  with the claimed `authority` is rejected. There is no implicit authority; a
  payload cannot self-assert it.
- **Exactly one operation, in a closed form.** A single `identity.revision`
  performs **exactly one** operation: a **rotation** — the form `{actor_id,
  key_epoch, authority, new_key}` — or a **revocation** — the form `{actor_id,
  key_epoch, authority, revoked: true, retire: boolean}`, never neither and
  never both. Both forms are **closed key sets** in v1: `retire` is
  **required** on every revocation and forbidden on a rotation, so no v1
  consumer can treat a retirement as a plain revocation by ignoring a member
  it does not know (§19 — the revocation form is not an additive minor
  extension). A revocation without `retire`, or a rotation carrying it, is
  malformed (`revocation_form_invalid`, a permanent Phase B rejection), and a
  payload whose key set is not **exactly** one of the forms — an unknown
  member, `revoked: false`, a stray flag — is `identity_revision_form_invalid`
  (Phase B, permanent). The one further form is the **root rotation** of
  §17.2.3, which alone carries `grace_until` and an inner `sig`, and which is
  valid only when the subject **is** the domain authority principal
  (`root_rotation_form_invalid` on any other subject).
- **The home domain, and linearization at the home broker.** The **home
  domain** of an `actor.id` is the `origin_domain` of its genesis revision — a
  fixed origin fact (§14.3) every domain holding the genesis can read. **Every
  revision of a subject is admitted by its home broker**, in the same
  serialized admission transaction that the stream registry, enrollment commit
  and bridge ingress already use (§9, §15.3, §17.2.1 step 1; one writer per
  domain): the subject's transport credentials are issued there (§3.4,
  §17.2.1), so an `authority: self` revision can bind nowhere else, and an
  `authority: enrollment` revision is valid only from an authority **of the
  subject's home domain** — the domain authority principal, or a broker
  principal holding an effective attestation *of that domain*
  (`authority_invalid` otherwise). A domain that is not the home never
  *admits* a revision for the subject; it only *applies* replicated ones, in
  the home log's order (§14.6). Uniqueness at an epoch is therefore a fact of
  the home log, not an observation of the network: **the first revision
  admitted at an epoch is *the* revision at that epoch** and is pinned in the
  admitting transaction; there is no settling window and nothing is ever
  pinned provisionally. This is first-writer-wins under one linearization —
  the rule of `stream_key_conflict` — and last-writer-wins is not used.
  A settling window at each domain would not be safe. Gap detection (§14.5) proves only that a domain holds a contiguous
  prefix of each source. It cannot prove that every authorized source has sent its revisions. A late revision could thus
  arrive after the window, when events signed with the provisional key are already durably accepted. One linearization at
  the home broker removes this case.
- **Dense epochs — the numeric rule.** Epochs are **dense**: with `p` the
  subject's pinned epoch at the admitting transaction, a revision at
  `key_epoch = p + 1` is accepted and takes effect in that transaction; `= p`
  is `identity_conflict`; `< p` is `identity_revision_stale_epoch`; `> p + 1`
  is `identity_epoch_gap`. All four are decided in **Phase B** (payload
  content) after the exact-replay step of §9 has answered a byte-identical
  retry, and every refusal is permanent — one sequence consumed on the
  publisher's own stream, one rejected tombstone, the pin unchanged. So a
  distinct epoch-`e` revision that arrives after `e` was taken is
  `identity_conflict` exactly while `p = e`, and **stale** once `e + 1` was
  accepted; every interleaving of the four signer orders — self after self,
  authority after self, self after authority, authority after authority, the
  winner a rotation — reaches the same result: the loser consumes exactly one
  sequence and leaves a tombstone. (A self revision at `> p + 1` cannot even
  bind: no predecessor pin exists at `key_epoch − 1`, so it is a Phase A
  `sig_invalid` that writes nothing; the gap code is reachable only on the
  authority route.) `identity_conflict` is raised **by the refusal** and
  carries no state of its own.
- **Suspension.** A revocation with `retire: false` at `key_epoch = p + 1`
  retires every key at epoch ≤ `p + 1`; the pin becomes `suspended(p + 1)`.
  Events signed by any retired key that are not already durably accepted are
  rejected; already-accepted events keep their origin facts but are flagged
  (**revocation precedence**). In the **same transaction** every transport
  credential of the subject is **revoked** (§17.2.2): nothing the subject
  signs can reach admission, so a self-signed successor is unreachable by
  construction. The suspended state has exactly **two exits**, both
  authority-signed: **restore** — an `identity.revision` with `authority:
  enrollment` and `new_key` at `p + 2`, after which the pin is `pinned(p + 2)`
  and the subject **re-issues its credentials per host** through §17.2.2,
  proving with the restored key (a restore never reactivates a credential
  issued under a retired key) — or **retirement**. A further authority
  revocation while suspended is legal and advances the suspended epoch.
  Suspension is reversible by design; it is not retirement.
- **Retirement.** A revocation with `retire: true` is valid only with
  `authority: enrollment` (`retire_not_authorized` on the self route, Phase B).
  It is **absorbing**: in the admitting transaction the pin becomes `retired`
  with its epoch frozen, every credential of the subject is revoked, and every
  stream registered to the subject is marked `retired` in the registry (the
  final reservation tombstone of §3.3 — no key reopens it) — together the
  **retirement effect**, one idempotent function of the accepted revision.
  Every later `identity.revision` for the subject on the authority route, at
  any epoch, is `actor_retired` (Phase B, permanent); on the self route none
  can reach admission. `stream.end {retire: true}` remains a **stream-level**
  act and does not retire a principal.
- **The transport fence.** A revocation's effect on the transport is part of
  the rule, not an optimization: after the transaction that suspends or
  retires a subject — or that revokes a credential (§17.2.2) — commits, **no
  request authenticated with a revoked credential is served** by any responder
  (admission, delivery, the enrollment channel), whether the connection was
  opened before or after the commit. A new connection fails at
  authentication; an existing one is refused at the responder's identity fence
  (`principal_retired`, else `principal_suspended`, else `credential_revoked` —
  the subject's state names the refusal when both hold; Phase A for admission,
  nothing written; a delivery request writes no record). The
  refusal is evaluated **atomically with the request's durable effect** — in
  the same serialized transaction that would commit the admission, the fetch
  record, or the enrollment step — so a request either observed the revocation
  or committed before it; there is no window in which a stale observation
  commits a new effect. [TRZ-SEC-004] How a substrate binds a request to the credential it
  authenticated with is a binding requirement ([REFERENCE.md §3.5, §17.6](../reference/REFERENCE.md)):
  a substrate that cannot identify the credential per request MUST terminate
  the credential's connections as part of the revocation's commit.
- **The enrollment channel under these states.** [TRZ-SEC-005] The predicate a request on
  the enrollment channel must satisfy is per message (§17.2.1): an exchange
  that *creates* a subject (`EnrollRequest`, a tokenless host proposal)
  carries no subject state; an exchange about an existing subject —
  `HostEnrollRequest`, `CredentialRequest` / `CredentialProof`,
  `EnrollStatusRequest` — requires the subject not `retired`, and a proof
  MUST be signed by the subject's **current** pin, so that after a restore
  the restored key re-issues while every earlier credential stays revoked; a
  `suspended` subject has no current pin, so its re-issuance is refused
  `principal_suspended` until an authority restores it. When the commit step of an
  exchange would refuse a suspended subject, a broker can already refuse the request
  that opens the exchange, with the same code. It then issues no challenge.
  Every such operation re-reads the pin state **at its commit step** and is
  refused `actor_retired` when retirement committed first, an issued
  challenge notwithstanding; a `committing` enrollment record of a retired
  subject fails at re-drive instead of finalizing.
- **A lost reply to a self-revocation.** The fence precedes the exact-replay
  step, and a self-revocation revokes the very credential its reply would
  return on, so the client cannot recover that reply by retrying. It does not
  need to: the durable outcome is **observable without a new effect** — the
  next request over any credential of the subject is refused
  `principal_suspended`, which is the receipt (only the subject's own
  revocation, or an authority's, produces that state). If instead the broker
  crashed before the revocation committed, the credential still works and the
  retry is a fresh admission or an exact replay — exactly one outcome either
  way.
- **The fence is linearized in one store, never in the log.** A revision's pin
  effect and a retirement's effect are written **in the acceptance
  transaction**, with the tombstone, and are never visible separately. Every
  write of pin or credential state — a revocation admitted by the broker, a
  credential revoked by a re-issuance on the enrollment channel (§17.2.2), a
  restore — and the fence a request is judged by are ordered by **one
  serialized store**, so a request either observed a revocation or committed
  before it. [TRZ-SEC-006] Where an implementation's log append and its acceptance
  transaction are separate (§9), it MUST NOT let a record reach the log under
  a fence decision that a later-committed revocation could invalidate: the
  decision and the record's place are made durable **before** the append, and
  the rebuild barrier of §9 finalizes an appended record from that durable
  decision — or discards a decision whose record never reached the log — before
  answering any publish ([REFERENCE.md §9.2](../reference/REFERENCE.md) binds
  the reservation).
- **A key belongs to one principal, for all time.** The **namespace** of the
  rule is every pin history a domain holds: the histories of its ordinary
  principals, of its **broker principals** (the attested `broker_key`s,
  §17.2.3), of its **root** (the root-rotation chain), and of every **applied
  remote copy** (§14.6) — a key that any of them holds, current or retired, of
  this principal or any other, is never pinned again. Every path that pins a
  key checks it: an enrollment presenting it loses `key_already_enrolled`
  (§17.2.1 step 1); a rotation whose `new_key` is such a key is
  `key_already_enrolled` in Phase B (permanent, one sequence consumed), the
  root rotation included; an `authority.attestation` whose `broker_key` is such
  a key is `key_already_enrolled` at admission. The same principal may not
  reuse its own historical key either; every epoch introduces a key the domain
  has never seen. A remote domain **applies** revisions rather than judging
  them, but it cannot hold one key for two principals either: a replicated
  rotation whose key a history *that domain* holds already binds to **another**
  principal — two home domains having introduced the same key independently —
  or to the **subject itself**, which its home would have refused, is not applied;
  the replication finalizer refuses the record
  `key_collision` and **stops that source** with the cursor unadvanced, exactly
  as it stops on an `origin_conflict` (§14.6, §14.7). Because replication is
  contiguous and unfiltered (§14.2), nothing from the origin can cross the
  blocking record on its own, so the recovery is an **operator resolution at
  the applying domain**: the operator acknowledges the collision, whereupon the
  finalizer records the record as *collided, not applied* — the subject's
  remote copy becomes `suspended` at the colliding epoch, with no key this
  domain will verify — and advances the cursor past it; the origin's
  obligation is then to rotate that principal to a fresh key or retire it, an
  authority revision at the next epoch that the domain applies normally. The
  invariant is therefore per domain over the histories it holds, and every
  collision is refused wherever it can be seen — the pinned-pairing bound of
  v1 (§14.1).
- **Application in other domains.** A replicated revision is **applied**, never
  admitted (§14.6), and its effect — the pin, or the retirement effect — is
  written in the **same transaction that advances the replication cursor**
  past the record (§14.2, §14.5), so effect and cursor are never visible
  separately and a remote crash re-applies from the cursor. Every epoch a
  remote domain applies is therefore the home's record at that epoch, in the
  home log's order, independent of network timing, and a remote that applies
  every record up to the home's epoch holds the home pin. The one exception is
  a `key_collision` (above): the operator-resolved epoch is *collided, not
  applied*, so that copy stays `suspended` with no key while the home remains
  pinned, until the origin issues a later revision that the domain applies.
  This states what application guarantees, not a delivery-time bound: a head
  that is repeatedly deferred (for example behind transient claims) is not
  applied until the deferral clears.
- **The authority partition.** The rules above govern **ordinary principals**
  — those enrolled through §17.2.1. A **broker principal**'s pin *is* its
  effective attestation (§17.2.3): its rotation is a new
  `authority.attestation`, its retirement the revocation form of that event,
  it has no suspension, and an `identity.revision` whose subject is a broker
  principal is `authority_invalid` from any publisher. The **domain authority
  principal** (the root) is inside the linearization — its home is its own
  domain — and rotates only through the root-rotation form of §17.2.3, under
  the predecessor rule (the current root signs) and the numeric rule (an
  equal, stale or gapped root epoch is refused like any other), with its pin
  effect written in the acceptance transaction like any pin; it cannot be
  suspended or retired: a revocation form whose subject is the root is
  `authority_invalid` (no principal holds authority over the root). The
  authority-over-subject check of §17.2.3 encodes the partition: the root has
  authority over every principal of its domain except itself; a broker with an
  effective attestation has authority over the **ordinary** principals of its
  domain only — never over another broker principal or the root — so a
  delegated broker cannot restore, retire or rotate anything above its trust
  level.
- **Precedence.** One total order, evaluated in this sequence: (0) the
  transport fence; (1) exact replay (§9); (2) Phase A — authority over the
  subject with the partition, the predecessor rule for `authority: self`, the
  ordinary stream and sequence binding; (3) Phase B, the closed form; (4) Phase
  B, the subject state — `retired` → `actor_retired`; (5) Phase B, the numeric
  rule; (6) Phase B, the operation at `p + 1` — including the key rule: a
  rotation to a key any pin history holds is `key_already_enrolled`. The
  reachable cells:

| Subject | Route | Operation at `p + 1` | Result | Next pin |
|---|---|---|---|---|
| `pinned(p)` | self | rotation | accept | `pinned(p+1)` |
| `pinned(p)` | self | revocation, `retire: false` | accept | `suspended(p+1)`; credentials revoked |
| `pinned(p)` | self | revocation, `retire: true` | `retire_not_authorized` | unchanged |
| `pinned(p)` | authority | rotation | accept | `pinned(p+1)` |
| `pinned(p)` | authority | revocation, `retire: false` | accept | `suspended(p+1)`; credentials revoked |
| `pinned(p)` | authority | revocation, `retire: true` | accept | `retired`; the retirement effect |
| `suspended(p)` | self | any | unreachable — the transport fence | — |
| `suspended(p)` | authority | rotation (**restore**) | accept | `pinned(p+1)`; credentials stay revoked, per-host re-issuance follows |
| `suspended(p)` | authority | revocation, `retire: false` | accept | `suspended(p+1)` |
| `suspended(p)` | authority | revocation, `retire: true` | accept | `retired`; the retirement effect |
| `retired` | self | any | unreachable — the transport fence | — |
| `retired` | authority | any, at any epoch | `actor_retired` | unchanged |
| any | broker over a broker principal or the root; anyone over the root's revocation | any | `authority_invalid` (Phase A) | unchanged |
| any | any | `key_epoch` `< p` / `= p` / `> p+1` | stale / `identity_conflict` / `identity_epoch_gap` | unchanged |

```mermaid
stateDiagram-v2
  state "pinned(p)" as P
  state "suspended(p)" as S
  state "retired" as R
  [*] --> P: genesis (key_epoch 1)
  P --> P: rotation at p+1 (self or authority)
  P --> S: revocation retire:false at p+1 — credentials revoked
  S --> P: authority rotation at p+1 (restore) — re-issue per host
  S --> S: authority revocation retire:false at p+1
  P --> R: authority revocation retire:true
  S --> R: authority revocation retire:true
  R --> R: any authority revision — actor_retired
  note right of P: first revision admitted at an epoch wins; equal = identity_conflict, lower = stale, gap = identity_epoch_gap
  note right of R: absorbing — pin frozen, credentials revoked, streams retired; federates
```
- **Propagation and staleness.** Revisions federate as ordinary events (§14)
  and are subject to the same gap detection; a domain applies them in the
  home log's order and never admits one. [TRZ-SEC-007] A domain that has not yet received a
  revision is **stale**: it MUST treat a signature it cannot place against a
  known epoch as unverified (reject when `require_signatures` is on), never as
  valid — this is also how an event signed by a key whose revision has not yet
  arrived in order is held rather than accepted. Federation gap detection
  (§14.5) bounds how long a domain can be stale before the gap is surfaced.

**Per-event stateless authentication.** There is no login handshake and no
session token on the event path: every event is authenticated by the transport
credential it arrives on (bound to one `(actor_id, host_id)`, §3.4) and, when
required, by its own `sig` over the producer-signed core (§4.7) verified
against the pinned key. The **stateful** exchanges — enrollment, host
enrollment, credential re-issuance — happen outside the event path, on the
enrollment channel (§17.2.1, §17.2.2).

### 17.2.1 Enrollment bootstrap

Enrollment cannot be a Trenza *event* (events presuppose an enrolled producer).
It is a request/response exchange over the transport on a dedicated
**enrollment channel** reachable with a **pre-enrollment credential** (in the
reference product: the per-runner credential on loopback, or an
enrollment-only credential for off-runner clients — [REFERENCE.md](../reference/REFERENCE.md)).
The HTTP binding carries the channel: its listeners, paths, status codes and
TLS certificate profile ([HTTP-BINDING.md §9](HTTP-BINDING.md)).
Every message is JSON in the closed domain of §4.2. **One signature rule for
the whole section:** every `sig` and `broker_sig` covers the JCS form of
**its own message with the signature member removed** — the field lists
spelled out below are that rule made explicit, never an exception to it;
`EnrollHello` is the one unsigned message, because the client has no key the
broker could know yet, and its answer is what is signed —
and every `sig.key_id` / `broker_sig.key_id` is the content-derived `key_id`
of the signing `KeyRecord` (§17.2.4). **Value domains are closed.** Every
identifier (`enrollment_id`, `credential_id`, `actor_id`, `host_id`,
`broker_id`, `token_id`) is a ULID (§4); every nonce (`nonce_h`, `nonce_c`,
`nonce_b`, `nonce_s`) is 16 random bytes as **canonical** unpadded base64url —
exactly 22 characters of the base64url alphabet, no padding, trailing bits
zero — so equal nonces are equal strings; every instant (`requested_at`,
`broker_time`, `expires_at`, `pinned_at`, `poll_after`, `not_before`,
`valid_until`, `issued_at`, `grace_until`) is the RFC 3339 profile of §4;
`policy.allowed_algs` is a non-empty array of **unique** identifiers from the
closed set of §17.2.4 (`ed25519`, `es256`), and `policy.token_required` /
`policy.approval_required` are JSON booleans; `actor_kind` and every member
of `allowed_kinds` (non-empty, unique) are actor kinds (§3.1); `decision` is
`approve`｜`reject`; a status `state` is a state of the closed machine below;
`key_epoch`, `max_uses`, and `v` are integers ≥ 1; `host` is exactly `{id}`
or `{new}`; a `transport_credential` is a non-empty opaque
unpadded-base64url string whose meaning is the substrate's
([REFERENCE.md](../reference/REFERENCE.md)). A message whose member values
leave these domains is **`message_malformed`**, refused by whichever side
receives it before any other check — a string `"false"`, a padded or
23-character nonce, an unknown or repeated algorithm are refusals, never
lenient reads. **Two clocks, and action-local broker instants.** Every
broker-signed message carries the broker's observation instant for the
action it reports — `broker_time` in a challenge (issuance), in
`EnrollPending` (the proof retained pending), and in an
`EnrollStatusResponse` (the answer); `pinned_at` in an `EnrollResult` and
`issued_at` in a `CredentialResult` (the commit) — and every broker-side
check is judged **at the instant of the action that performs it**, never at
one exchange-wide time: token expiry, challenge expiry, and the root the
broker accepts at the proof-processing instant; the decision signer's
authority and the broker's own authority (§17.2.3) at the commit instant; a
status answer at its own instant. Instants are non-decreasing along an
exchange. **Authority is verifiable from the wire.** The client judges
every broker action only against attestations the broker has *presented* to
it in this exchange's bootstrap-carrying messages (`EnrollHelloResult`,
`EnrollChallenge`, `CredentialChallenge`, `EnrollStatusChallenge`), each
verified against the anchor at receipt; among those, the one effective at
an action's instant is selected by the §17.2.3 rule, and the action is
`authority_invalid` unless that attestation contains the instant. A broker
never relies on an attestation the client has not seen: when the
attestation it presented expires before it can complete an action, it
refuses (`authority_invalid`) and the client starts over with a fresh
challenge that presents the renewal — a pending record survives and is
completed through a status exchange whose challenge presents the renewed
attestation, so a commit at `pinned_at` is authorized iff `pinned_at` lies
inside the window of a presented attestation effective then. What was valid
at issuance authorizes nothing later unless it is still effective, and
nothing off the wire authorizes anything. The client judges bootstrap
freshness (the attestation window, the status age, root acceptance) by its
**own** clock at receipt of each bootstrap-carrying message — `client_time`
for the first challenge — and refuses one whose `broker_time` is farther
from that clock than `max_clock_skew` (client policy, default 300 s) with
`clock_skew`; a conformance transcript states `client_time`, the
challenge's `broker_time`, each later broker message's own instant, and the
client's clock at receipt of each later bootstrap-carrying message.

**Trust anchors and algorithm constraints (no bootstrap circle).**

- **Broker and enrollment-authority keys are `ed25519`** in v1 — the
  mandatory-to-implement algorithm (§17.2.4) — so any conforming client can
  verify a challenge, a token, and a genesis revision before any negotiation.
  `es256` is optional **for principal (producer) keys only**, negotiated at
  enrollment through `policy.allowed_algs`.
- **One client trust anchor: the domain enrollment-authority public key**
  (`ed25519`), provisioned **out of band** — on the same host from the runtime
  state file ([REFERENCE.md §18.2](../reference/REFERENCE.md), mode `0600`,
  written by the broker, which also carries it); off-host from configuration or
  a provisioning bundle handed to the device or operator. Everything else
  chains to it: **tokens are authority-signed** and the client verifies
  `token.sig` against the anchor before using the token; `EnrollChallenge`
  carries an **authority-signed broker attestation** — the **portable
  artifact** `{broker_id, broker_key, domain, not_before, valid_until, sig}`,
  whose `sig` is the authority's signature over the JCS form of its other
  members. The logged `authority.attestation` event (§17.2.3) carries exactly
  this artifact as its `payload`, inner `sig` included, under the publishing
  principal's ordinary envelope `sig` (§4.7); so the object a challenge carries
  is extracted **verbatim** from the log and verifies unchanged against the
  anchor in both places. The client verifies it against the anchor before
  trusting `broker_sig`, together with a **fresh attestation status**
  `{broker_id, attestation_digest, root_epoch, revoked: false, issued_at, sig}`
  signed by the **current root** — the root at `root_epoch` — within
  `attestation_status_max_age` (default 24 h): a bootstrap client holding only
  the root anchor cannot read the log, so non-revocation is proven by
  freshness. [TRZ-SEC-008] **The status names the attestation it vouches for:**
  `attestation_digest = base64url(SHA-256(JCS(artifact minus sig)))`, the
  unpadded digest of the attesting artifact's signed members, and the
  presented `broker_attestation` MUST have exactly that digest — the status
  is the root's fresh word that *this* attestation is the broker's effective
  one (§17.2.3), so a superseded attestation whose own window is still open
  cannot be revived by a generic fresh status; a status naming another
  attestation proves nothing about this one and counts as absent
  (`attestation_stale`). [TRZ-SEC-009] The client's checks are **relational**, not only cryptographic:
  `attestation.broker_id`, `attestation_status.broker_id`, and the challenge's
  `broker_id` MUST be one value; a bootstrap-carrying message's `broker_sig`
  MUST verify against **its own** presented `broker_key`, and every other
  broker-signed message of the exchange (`EnrollPending`, `EnrollResult`,
  `EnrollStatusResponse`, `CredentialResult`) against the `broker_key` of the
  presented attestation **effective at that message's instant** (§17.2.3) —
  never against the union of keys seen anywhere in the exchange, so a key
  superseded by a later activation signs nothing the client accepts
  (`broker_unanchored`; a decision signed by a superseded delegated key is
  `authority_invalid`); `0 ≤ client_time − status.issued_at ≤ max_age`
  (a future-dated status is as stale as an old one); and the attestation's
  `[not_before, valid_until]` window MUST contain `client_time`. [TRZ-SEC-010] **Chain
  completeness:** the challenge's `root_chain` MUST end at the epoch the
  status names — its last `key_epoch` (or `1` when the chain is empty) equals
  `attestation_status.root_epoch` — and the status MUST verify against that
  root (`broker_unanchored` for either mismatch). **Client anchor state is two
  things:** the immutable, provisioned **genesis anchor** (the epoch-1 root)
  and the current `(root, root_epoch)` it has upgraded to. [TRZ-SEC-011] Every chain is
  verified **from the genesis anchor** — link 1 against it, each further link
  against the previous link's `new_key` — so a client that already holds an
  upgraded root re-verifies the same complete chain, never a suffix; it then
  accepts the chain only if it **passes through the pair it holds** — when
  `root_epoch > 1`, the link at `key_epoch = root_epoch` MUST exist and its
  `new_key` MUST be the held `root` — and its final epoch is **≥** that
  epoch; a chain that ends below the held epoch, skips it, or introduces a
  different (even validly signed) root at it is `broker_unanchored` —
  authority equivocation or an unrelated history never advances an anchor.
  Only then does the client advance `(root, root_epoch)` to the chain's end
  — and it holds that pair from then on, **within the exchange as well**:
  each later bootstrap-carrying message (a status challenge days later, a
  credential challenge) is resolved against the pair the previous one
  advanced to, so a later chain that ends below it is a rollback
  (`broker_unanchored`), while an identical or forward-only chain passes.
  `max_clock_skew` is symmetric:
  `|client_time − broker_time| ≤ max_clock_skew`. A stale broker can therefore hold a
  client on a superseded root only while that root still issues fresh
  statuses — until `grace_until` — plus one `attestation_status_max_age`; v1
  states this bound rather than promising more. A challenge
  whose status is absent, outside the age window, or `revoked: true` is
  refused (`attestation_stale` / `attestation_revoked`); an attestation
  presented outside its own window is `attestation_stale` as well. The
  relational mismatches have one code each: an attestation that names a
  **different** broker than the challenge does not anchor this broker at all
  (`broker_unanchored`); a status that names a different broker proves nothing
  about this one and counts as absent (`attestation_stale`).
  `attestation_status_max_age` is **client-side policy** (the broker's
  issuance cadence mirrors it) — it is not a challenge field. A token or
  attestation that does not verify against the anchor is worthless — the
  client refuses with `broker_unanchored`, which also covers a `broker_sig`
  that does not verify against the *attested* `broker_key`; a fingerprint
  carried *inside* a token is not an anchor and is never used as one. [TRZ-SEC-012] With no
  anchor the client MUST refuse; trust-on-first-use (`--trust-on-first-use`)
  pins the first seen **authority** key, logs the fact, and is never a
  default.
- **Server authentication before any secret crosses the channel.** Two
  traces exist. **Loopback:** the channel is the local socket gated by the
  pre-enrollment credential file (mode `0600`, [REFERENCE.md §18.2](../reference/REFERENCE.md));
  the file boundary *is* the server authentication and no TLS is used.
  [TRZ-SEC-013] **Off-host:** the channel is TLS to the broker, and the client MUST
  authenticate the TLS peer from its anchor **before** `EnrollRequest`
  through a secret-free **preflight**: it opens TLS (not yet trusting the
  peer), records the server certificate's public key `tls_key`, and sends
  `EnrollHello {nonce_h}`; the broker answers
  `EnrollHelloResult {nonce_h, broker_id, broker_time, broker_attestation, attestation_status, root_chain, broker_sig}`.
  The client runs the anchor checks above on that answer and additionally
  requires **`broker_attestation.broker_key = tls_key`** — the attested
  delegated key **is** the broker's TLS identity key (an `ed25519` certificate
  key, RFC 8410) — refusing otherwise with `broker_unanchored`. Only then is
  **that connection** authenticated to the attested broker, and the preflight
  binds exactly that connection: every request (`EnrollRequest`,
  `HostEnrollRequest`, `CredentialRequest`, `EnrollStatusRequest`) and every
  message of the exchange it opens travel on a connection whose own preflight
  completed; a later connection — a recovery days later, a reconnect — needs
  its own fresh preflight before any token, request, or credential crosses
  it, and the broker refuses an off-host request on a connection with no
  completed preflight (`session_mismatch`, before anything else about the
  request is examined). A relay that terminates TLS
  presents a key that is not the attested one and never sees a token or a
  credential. `EnrollChallenge` repeats the attestation so the transcript is
  self-contained. A client that refuses at the preflight has **no enrollment
  record** — the broker never created one — unlike a refusal at the
  challenge, which leaves the record at `challenged`. The certificate profile
  is part of the HTTP binding
  ([HTTP-BINDING.md §9.1](HTTP-BINDING.md)). The channel is therefore
  **confidential** — loopback by the file boundary, off-host by authenticated
  TLS — which `EnrollResult` and `CredentialResult` rely on: v1 has no
  application-layer encryption of the credential.

**Transcript.**

1. **`EnrollRequest`** client → broker:
   `{actor_kind, key: KeyRecord, nonce_c, requested_at, token?, host?: {id} | {new: name}}`.
   [TRZ-SEC-014] An off-host request without a token MUST state the host it claims (`{id}`
   of a registered host) or request a new one (`{new: name}`); with a token the
   token's `host_id` claim wins; on loopback the field is ignored.
2. **`EnrollChallenge`** broker → client:
   `{enrollment_id, nonce_c, nonce_b, broker_id, broker_time, broker_attestation, attestation_status, root_chain, host_id, policy: {allowed_algs, token_required, approval_required}, expires_at, broker_sig}`.
   `root_chain` is the (possibly empty) list of root-rotation artifacts since
   the domain's genesis, in strictly increasing `key_epoch` order with every
   link at `key_epoch ≥ 2` (the genesis root is epoch 1, so a rotation always
   advances past it; §17.2.3), so a client holding an older anchor can upgrade
   it before verifying anything else.
   `broker_attestation` is the authority-signed
   `{broker_id, broker_key, domain, not_before, valid_until, sig}` and
   `attestation_status` the fresh authority-signed non-revocation statement;
   the client verifies the attestation against its anchor, then `broker_sig`
   against the attested `broker_key`, and that `nonce_c` echoes its own — else
   it aborts. **`enrollment_id`** (ULID) identifies this enrollment for
   recovery. **`host_id`** is the **proposed** host binding (§3.4): the
   broker's own host for a loopback connection; the token's `host_id` claim for
   a token enrollment; for a tokenless off-host request, the client's claimed or
   requested host **as proposed, pending authority approval** — the challenge
   echoes the proposal, and the binding becomes authoritative only when an
   authority-signed token named it or an `enrollment.decision` approves it. A
   connection never binds a host by its own declaration.
3. **`EnrollProof`** client → broker: `sig` by the candidate key over
   `{enrollment_id, nonce_c, nonce_b, broker_id, host_id, actor_kind, key, token?, expires_at}`
   — the whole `KeyRecord`, never a `key_id`.
4. **Broker verification, atomic:** verify the proof; if a token is present,
   verify and account for it (below); with no token and `approval_required`,
   create a **pending** enrollment and stop here; on success **allocate
   `actor.id`** (a ULID — allocated, never recomputable), **pin**
   `{actor_id, key_epoch: 1, key: KeyRecord, actor_kind, delegation}` in the
   domain pin store — **`delegation` is copied from the authority-signed token
   (or from the authority's `enrollment.decision` on the pending path); it never
   comes from the client**, and later changes are an authority-signed
   `principal.grants {actor_id, delegation}` control event (§5) — write the
   **genesis `identity.revision`** (`authority: enrollment`, `key_epoch: 1`,
   published by the **broker principal** on its own stream and signed with
   its attested key, §17.2.3) into the authoritative log so the pin is
   durable and federates, **register the host binding** `(actor_id, host_id)`,
   and **issue the transport credential**
   `{credential_id, actor_id, host_id, …}` bound to that host. The result is
   stored against `enrollment_id` for recovery.
5. **`EnrollResult`** broker → client:
   `{enrollment_id, actor_id, key_epoch, host_id, credential_id, transport_credential, pinned_at, broker_sig}`
   — `key_epoch` is the pin's current epoch: `1` for a first enrollment, the
   current one when the same shape answers a `HostEnrollRequest` (§17.2.2).

**Anti-replay and session binding.** Both nonces, `broker_id`, and
`expires_at` are inside the signed proof; nonces are single-use; a replayed
`EnrollProof` is rejected with `proof_replayed`; token accounting is atomic
with the pin. **Every broker-issued `nonce_b` is bound to the connection on
which the broker issued it** — the loopback socket connection, or the
authenticated TLS session off-host — and the message that answers it
(`EnrollProof`, `CredentialProof`, `EnrollStatus`) is accepted **only on
that connection and only once**: presented on another connection it is
`session_mismatch` and yields nothing (the nonce stays unconsumed for its
own connection, so a captured message cannot win a first-redemption race);
presented again on its own connection after being answered it is
`proof_replayed` / `status_replayed`. A client whose connection drops
restarts the exchange with a new request. **A restart ends every connection,**
and with it the binding of every `nonce_b` issued on one: a message that answers
a nonce on a connection other than the one it was issued on — a replay sent
after a restart included, whether or not the nonce was already consumed — is
`session_mismatch`, because session binding precedes the replay check. So
`proof_replayed` is only ever answered on the connection that spent the nonce.
In the ordinary sequential exchange the first presentation completes — its
effects, its reply and its spent nonces all stand — and a second message under
its nonces is judged against that settled state. A first presentation whose
reply is lost, or that a crash interrupts after the local commit, keeps every
durable effect it already wrote (the `committing` / `committed` record, the pin,
the credential): nothing is rolled back, and the client recovers through
`EnrollStatus`, on a new connection after a restart. **Failures
are typed:** `message_malformed` (raised by whichever side receives the
offending message), `session_mismatch`, `status_replayed`, `authority_invalid`
(the broker's own attestation not effective at the instant of the action,
or a decision signed by a delegated key whose attestation is not),
`proof_invalid`, `proof_replayed`, `challenge_expired`,
`broker_unanchored`, `attestation_stale`, `attestation_revoked`, `clock_skew`
(the last four client-side), `token_invalid`, `token_consumed`, `token_expired`,
`token_audience_mismatch`, `token_binding_mismatch`, `token_missing`,
`token_host_mismatch`, `kind_not_allowed`, `alg_unsupported`,
`key_already_enrolled`, `host_approval_required`, `approval_rejected`,
`approval_expired`. [TRZ-SEC-015] **Check order is normative** so that a multiply-invalid
request yields one code everywhere: the closed value domains of the message
just received (`message_malformed`, before even its signature is examined)
→ the client's skew refusal (`clock_skew`)
→ its bootstrap checks against the chain-upgraded anchor
(`broker_unanchored`, `attestation_stale`, `attestation_revoked`) → **the
broker's own authority at the action's instant** (`authority_invalid`: every
broker-side action — issuing the challenge, retaining a proof pending,
committing, applying a decision, answering a poll — requires the broker's
effective attestation (§17.2.3) to be unexpired at that action's own
instant, `not_before ≤ t ≤ valid_until`; the client's window check at
`client_time` above is the other clock, not a substitute) → proof
signature (`proof_invalid` — the `EnrollProof` that answers a
`HostEnrollRequest` MUST carry the **pinned**
record's `actor_kind` and `key` and be signed by it; a `CredentialProof` is
bound through its `actor_id`: its `sig.key_id` MUST be the pin's current key
for that `actor_id`, and its closed shape carries no `actor_kind` or `key`) →
**session binding** (`session_mismatch`: the proof arrived on a connection
other than the one its `nonce_b` was issued on) →
challenge expiry (`challenge_expired`: the challenge's `expires_at` has passed
at the proof-processing instant, or the proof's `expires_at` is not the
challenge's) →
**identical retry** (a `CredentialProof` byte-identical to one already
answered, inside the challenge's `expires_at`, returns the stored
`CredentialResult` — never a new credential, §17.2.2; an `EnrollProof` has no
such path, its recovery is `EnrollStatus`) → proof replay (`proof_replayed`:
spent nonces under any other message) → the candidate key's algorithm
(`alg_unsupported`) → the
token, in the order request echo and issuer (`token_invalid`: the proof MUST
echo the **exact** token the request carried — a token the request never
carried cannot have selected the challenge's host — and `issuer` MUST be the
exact `KeyRecord` of a root the broker accepts at that instant under the
§17.2.3 clock rule, with `sig` verifying against it) → audience
(`token_audience_mismatch`) → expiry (`token_expired`) → binding
(`token_binding_mismatch`) → kind (`kind_not_allowed`) → host claim
(`token_host_mismatch`: a `host_id` claim MUST equal the challenge's
`host_id`) → uses (`token_consumed`) → the host proposal
(`host_approval_required`) → identity approval (`token_missing` / pending; a
decision is applied only if signed by the domain root or by a delegated
broker key whose attestation is effective at `broker_time` —
`authority_invalid` otherwise).
[TRZ-SEC-016] A token's `audience` MUST equal the challenge's `broker_id` or the attested
`broker_attestation.domain` — the only two names a bootstrap client can
verify.

**What a refusal writes — one rule, one table.** Which code a multiply-invalid
message yields is the check order above; what the refusal **writes** follows from
the code alone, never from what else is wrong with the message. The decisive
case is `authority_invalid`: in the check order above, it is judged
**before the proof signature, the session binding, the challenge expiry and the
replay check**, and a broker with no effective attestation at that instant
**writes nothing** — it consumes no `nonce_b` (a nonce already spent stays
spent), moves no record, accounts no token, issues no credential. It does not
even examine the signature, so it reveals nothing about it. A proof that is also
badly signed, presented on another connection, past its challenge window or a
replay is therefore `authority_invalid`, and the record ends where it stood. For
a direct enrollment, processing the proof **is** the commit, so a proof refused
for authority leaves the record at `challenged`, nonces unspent; the client
starts over with a fresh challenge that presents the renewal (above). A decision
refused for authority leaves a `pending` record `pending`.

| Code | Judged at | Record | `nonce_b` | Token, pin, credential |
|---|---|---|---|---|
| `message_malformed`, received by the broker | the message's value domains | unchanged | unchanged | none |
| `clock_skew`, `broker_unanchored`, `attestation_stale`, `attestation_revoked` | the client, before it sends a proof | unchanged (`challenged` for a first exchange) | unchanged | none |
| **`authority_invalid`** | the broker's own authority at the action's instant | **unchanged** | **unchanged** — unspent stays unspent, spent stays spent | **none** |
| `session_mismatch` | session binding | unchanged | unchanged — unconsumed for its own connection | none |
| `proof_replayed`, `status_replayed` | a spent nonce, on the connection that spent it | unchanged | stays spent | none — the first presentation's effects stand |
| `actor_retired`, `principal_suspended` | the commit step of an exchange about an existing subject, or the request that opens it (§17.2) | unchanged, except the failed re-drive of a `committing` record (`failed {actor_retired}`) | unchanged | none |
| `proof_invalid` or `challenge_expired` of a poll or a `CredentialProof` | the poll or credential proof | unchanged — a record that was already terminal (`expired`, `rejected`, `failed`, `activated`) stays exactly so | unchanged | none |
| a **first** `EnrollProof` processed at or after the record deadline `D` (`challenge_expired`, its nonce window notwithstanding) | the record deadline, checked before the proof is processed | `expired` — the deadline's own sweep, not `failed` | consumed — the proof was received | none: no pin, no token use, no credential |
| **any** refusal, whatever its code, of a message under a nonce an earlier presentation already spent — `challenge_expired` or `proof_invalid` of a repeated `EnrollProof` included | as the code says | **unchanged** — the first presentation settled the record | stays spent | none — the first presentation's durable effects (pin, token use, credential, result) stand |
| every other refusal of a **first** `EnrollProof` — `proof_invalid`, `challenge_expired`, `alg_unsupported`, `token_*`, `kind_not_allowed`, `key_already_enrolled`, `host_approval_required` | proof processing | `failed {reason}` | consumed — the proof was received | none: no pin, no token use, no credential |
| `approval_rejected` | the authority's decision | `rejected` | already spent | none |

The rule is indexed by message kind and by whether the nonce was already spent:
a later invalid message never undoes the first presentation. The conformance
corpus fixes the order and every effect of this table with the
refusal-precedence matrix (`enrollment-refusal-precedence-matrix`) and its
witness transcripts; the model carries `authority_invalid` as the stutter it is
(`specs/EnrollmentRecord.tla`, `AuthorityInvalid`).

**Token profile (closed).**
`EnrollToken = {v: 1, token_id, issuer: KeyRecord, audience: <broker_id | domain>, allowed_kinds, delegation?: [human | service | device], max_uses, expires_at, host_id?, binding?: {alg, public_key}, sig}`
— `sig` by the **domain enrollment-authority key** (`ed25519`) over the JCS
form of every other member; **both** the client (against its anchor, before
use) and the broker verify it. The broker verifies: `issuer` = the exact
`KeyRecord` of a root it accepts at that instant (the current root, or the
previous one inside a rotation's grace window — the §17.2.3 clock rule);
`audience` = itself or its domain; not expired; `binding`, when
present, equals the candidate's **exact `{alg, public_key}`** (a single-use
token pre-bound to one key — never a `key_id`); `actor_kind ∈ allowed_kinds`;
and `host_id`, when present, is the host the credential will bind to. **Use
accounting** is a durable per-`token_id` counter in the broker's token ledger,
incremented **atomically with the pin** and linearized across concurrent
enrollments; `uses == max_uses` → `token_consumed`. Bulk or manufacturer
enrollment is a token with `max_uses > 1`. Consumed and expired `token_id`s
are retained until `expires_at` plus the replay horizon (§10.4), so a replay
is rejected, never re-accounted.

**Pending approval and result recovery — `EnrollStatus` is the continuation
for both.** A status poll is a two-step, session-bound exchange, so that a
captured poll can neither be replayed nor redeemed first on another
connection: `EnrollStatusRequest {enrollment_id, nonce_s}` (unsigned — it
reveals nothing) → `EnrollStatusChallenge {enrollment_id, nonce_s, nonce_b, broker_id, broker_time, broker_attestation, attestation_status, root_chain, expires_at, broker_sig}`
— a **bootstrap-carrying** challenge like every other: the client runs on
it exactly the anchor checks of step 2 (skew, chain, attestation, the
status naming it, freshness, the window, off-host `broker_key = tls_key`),
so a recovery days later stands on its own wire and a renewed attestation
reaches the client here; the broker's own authority at the challenge's
instant is checked before any `nonce_b` is returned —
→ `EnrollStatus {enrollment_id, nonce_s, nonce_b, sig}` — signed by the
**candidate key** over the other members, so only the key holder can
produce it — → the **response**, broker-signed over
`{enrollment_id, nonce_s, state, result?, broker_time}` (so a stale or
replayed response cannot be substituted) in the state vocabulary below;
**`result` is the `EnrollResult` and is present only when
`state = committed`**. The status `nonce_b` is bound to the connection that
requested it (session binding above), single-use, consumed atomically with
the answer, and retained until `expires_at` plus the replay horizon (§10.4):
a poll on another connection is `session_mismatch`, a consumed one
`status_replayed`, one past `expires_at` `challenge_expired` — none returns
state or result — while a fresh request by the key holder is always
answered, so a lost result is recoverable and a captured poll never yields
the credential. `nonce_s` is the client's own echo: the challenge and the
response repeat it. A poll is judged in the order value domains
(`message_malformed`) → the client's skew refusal (`clock_skew`) → its
bootstrap checks on the status challenge (`broker_unanchored`,
`attestation_stale`, `attestation_revoked`) → the broker's authority at the
challenge's instant (`authority_invalid`) → candidate signature
(`proof_invalid`: a poll is a proof of key possession, signed by the
candidate key — the pinned key once committed, which is the same key) →
session binding (`session_mismatch`) → nonce consumed or expired
(`status_replayed` / `challenge_expired`) → state; the response is then
judged at its own `broker_time` against the presented attestations
(`authority_invalid` if none is effective and unexpired then). A poll for an
enrollment whose record reached a terminal state answers that state without a
result — `activated`, `expired` (the record deadline below), `rejected` or
`failed` — and a poll answered at or after the record deadline about a record
the deadline reaches (`challenged`, `proof_received`, `pending`, `approved`, or
`committed` and never activated) answers `expired` even when its own challenge
was issued before it: the state is judged at the answer's instant. A record the
deadline does not reach keeps its state: `committing` (the commit completes
first), `activated`, `rejected` and `failed`.

- **Pending approval:** with `approval_required` and no token, the broker
  verifies the proof, **retains** it, and replies
  `EnrollPending {enrollment_id, poll_after, expires_at, broker_time, broker_sig}`
  (`broker_time` is the proof-processing instant; `expires_at` is the **record
  deadline** `D` below — not a nonce window).
  Operators see a native `enrollment.pending` event; approval and rejection are
  `enrollment.decision` events (§5). The client keeps polling `EnrollStatus`
  through `approved` and `committing`; the `EnrollResult` is returned **only
  when the state is `committed`**, never at `approved`.
- **Lost reply (immediate or approved path):** step 4 commits the identity
  before the reply, so a lost `EnrollResult` never strands the client. The
  result is **re-deliverable through `EnrollStatus` to the candidate key** — as
  often as asked — until the credential is **activated** (its first successful
  authenticated connection) or the **record deadline** `D` passes. After
  activation `EnrollStatus` answers `activated {actor_id, host_id, credential_id}`
  without the credential (a lost credential is then a re-issuance, §17.2.2);
  from `D` on an unactivated enrollment answers `expired`, without a result, and
  its credential is revoked (the next bullet). A replayed
  `EnrollProof` is still rejected — nonces are consumed — so recovery never
  re-runs the proof.
- **The record deadline `D` — a clock of its own, separate from the nonce
  window.** Every enrollment record — the record of an `EnrollRequest` here, the
  record of a `HostEnrollRequest` in §17.2.2 — ends at its **record deadline**
  `D = broker_time of the record's first challenge + enrollment_expiry`
  (REFERENCE.md §18.3, default 7 days); `EnrollPending.expires_at` states it. It
  is **not** the `expires_at` of a challenge (`EnrollChallenge`,
  `EnrollStatusChallenge`, `CredentialChallenge`): that is the **nonce window**
  (`enrollment_challenge_expiry`, default 120 s), which bounds one `nonce_b` and
  nothing else. The clocks never stand in for each other. A nonce is live
  through its window — `t ≤ expires_at`; one instant later the message that
  answers it is `challenge_expired`, a refusal of that message — which leaves the
  record alone for a poll, a `CredentialProof` or a message under an
  already-spent nonce, and fails it only for a FIRST `EnrollProof` (the table
  under the check order). A record is live **before** `D` — `t < D`; **at `D` and
  after it** (`t ≥ D`, the inclusive side) the record is `expired`, a state,
  while a nonce still inside its window stays redeemable. A message that is past
  both is `challenge_expired`, because the nonce check precedes the state
  answer. Both are judged at the instant of the action that consumes them
  (action-local instants, above).
  At `D`, in the broker's one serialized local transaction (commit step 1 below),
  a record that is not yet terminal ends according to its state:
  - `challenged`, `proof_received`, `pending`, `approved` → `expired`, as before;
    no pin, token use or credential exists to undo. The deadline is checked
    **before** a message commits anything, not only when a status answer is
    built: a **first** `EnrollProof` processed at `t ≥ D` finds the record
    `expired` even though its `nonce_b` is still inside its window, and is
    refused `challenge_expired` (the challenge an expired record issued is dead
    with it); an `enrollment.decision` applied at `t ≥ D` finds nothing to
    approve. Either way the record ends `expired` (not `failed`) and **nothing
    else is written** — no pin, no token use, no credential. The late first proof
    was *received*, so it consumes its `nonce_b` (the table row below); a sweep
    that expires a record with no proof presented spends no nonce. The one exception
    is a record that was already `committing` when `D` arrived (its proof was
    processed before `D`): it finishes, as the next bullet says.
  - `committing` is **not** swept: the commit completes — a restart re-drives it
    to `committed` — and the next sweep expires it if it is still unactivated.
  - **`committed`, never activated → `expired`** (the edge `committed → expired`).
    The transaction writes exactly this: the record's state; the stored
    `EnrollResult` is cleared, so it is no longer deliverable; and the record's
    **own credential**, if it was never activated, is revoked (`issued →
    revoked`, with its invalidation at the transport, so a connection with it is
    refused `credential_revoked`). The own credential is **record context**, held
    with the record at its commit: it does not depend on any `EnrollResult` having
    been delivered, so a record whose result was lost and never re-delivered
    revokes it all the same. **Nothing else changes: the exchange ends, the
    identity does not.** The pin keeps its state, epoch and key; the key stays
    owned by its principal for good (§17.2 — retirement is the only absorbing
    end, and the key namespace is permanent); the genesis `identity.revision`
    stands and **no** `identity.revision` is written, so nothing federates; the
    token use charged at the commit is **not** refunded; every other credential
    of the principal — a second host's included — is untouched. Expiry **writes
    no pin**: whatever the pin is when the record expires — `pinned`, or already
    `suspended` / `retired` by the authority — it still is, with the same epoch
    and key history; expiry neither restores nor suspends nor retires anyone. Expiry does not
    revoke, suspend or retire the principal: a sweep is not a request and carries
    no pin fence, so it expires an unactivated record of a suspended or retired
    subject all the same (that subject's credentials were already revoked).
  - `activated`, `rejected`, `failed`, `expired` are terminal and unchanged: a
    poll at or after `D` still answers `rejected` or `failed`, and the deadline
    reaches only the states listed above.
  **The race at the deadline.** Activation and expiry are two writes of the one
  serialized transaction, so exactly one wins: a first authenticated connection
  at `t < D` whose transaction runs first leaves the record `activated`, and an
  `activated` record never expires; a connection at `t ≥ D` finds the record
  `expired` and its credential revoked and is refused. The answers around `D`
  follow: a poll answered at `t < D` delivers the stored result (`committed`);
  answered at `t = D` or later it answers `expired` with no result; for an
  activated record it answers `activated` at any instant.
  **Recovery after expiry.** The principal is still `pinned` and its key
  survives, so for the principal an expired enrollment is a lost transport
  credential: (1) a client that knows its `actor_id` and `host_id` — it received
  the `EnrollResult`, or a poll delivered it before `D` — re-issues the credential
  under the same identity (§17.2.2, second row: `CredentialRequest` on the
  enrollment channel, proof by the pinned key, a new `credential_id`, then
  activation as usual). (2) A client that never learned them starts over with a
  new `EnrollRequest`, which is a **new identity** and so needs **a new key**:
  the candidate key of the expired enrollment belongs to its pin for good, and
  presenting it again is `key_already_enrolled`; the new enrollment also needs a
  token of its own (or an approval), because the expired one's use stands. The
  dormant identity stays pinned until the authority retires it by an
  `identity.revision` (operator policy) — the protocol never retires it
  automatically.

The "signed challenge" that §17.1 names for the LAN scope **is** steps 2–3,
reused for broker-to-broker pinning.

**Commit protocol and crash reconciliation** — the broker's local store is the
authority; the log write is idempotent. Enrollment spans broker-local state
(pin store, token ledger, host registry, credential) and one authoritative-log
write (the genesis `identity.revision`). The order is fixed and every window
is reconciled:

1. **Local commit, first:** one serialized local write transaction (the same
   linearization as bridge ingress, §15.3) writes the enrollment record
   `{enrollment_id, state: committing, actor_id, key, actor_kind, host_id, credential_id, token accounting}`
   and the pin — durable before any external effect. Enrollments for the same
   token or the same candidate key serialize here; a loser re-runs its checks
   and fails deterministically (`token_consumed`, `key_already_enrolled`).
   Every enrollment-channel operation about an **existing** subject — host
   enrollment, credential re-issuance, a status poll that delivers a result —
   re-reads the subject's pin state in this same transaction, at its commit
   step, and is refused `actor_retired` when a retirement committed first, an
   issued challenge notwithstanding (§17.2, the transport fence).
2. **Genesis write through admission:** the genesis `identity.revision` is an
   ordinary sequenced event on the **broker principal's own stream**
   (§17.2.3) — the broker allocates its `(stream_epoch, producer_seq)` from
   that stream's registry cursor and admits it through the normal admission
   path (§9), which
   records an **exact-result tombstone** in the acceptance index (§10.3). The
   enrollment record stores the genesis `event_id`. A substrate's message-id
   dedup remains an optimization, never the fence.
3. **Local finalization:** mark the record `committed` with the genesis
   `origin_seq`.

**Reconciliation on restart:** every `committing` record is re-driven — the
genesis is re-submitted through admission, which the acceptance index resolves
as an **exact replay** if it already landed (the tombstone carries `origin_seq`)
or admits fresh at the authority stream's next sequence otherwise; then the
record is finalized — unless the subject was **retired** meanwhile, in which
case the re-drive fails the record (`actor_retired`) instead of finalizing it. **A pin is usable for admission only once `committed`**;
until then `EnrollStatus` answers `committing` and the credential is not
activatable. A crash before step 1 commits leaves nothing. This is the same
pattern the admission path and the bridge use: local transactional authority,
an idempotent log write, reconciliation on restart.

**Enrollment and approval state machine (closed).** One vocabulary, used
everywhere (`EnrollStatus.state`, the enrollment record, `enrollment.decision`):

```mermaid
stateDiagram-v2
  [*] --> challenged
  challenged --> proof_received: EnrollProof verifies
  proof_received --> committing: valid token, or approval not required
  proof_received --> pending: no token, approval_required (or a host proposal)
  pending --> approved: enrollment.decision approve
  pending --> rejected: enrollment.decision reject
  approved --> committing
  committing --> committed: local finalization (genesis landed)
  committed --> activated: first authenticated connection
  committed --> expired: record deadline reached, never activated
  challenged --> expired
  proof_received --> expired
  pending --> expired
  approved --> expired
  proof_received --> failed
  pending --> failed
  approved --> failed
  committing --> failed
  activated --> [*]
  rejected --> [*]
  expired --> [*]
  failed --> [*]
```

`challenged → proof_received → committing → committed → activated`, or
`proof_received → pending → approved → committing …` | `rejected`; `expired`
from every pre-commit state (`challenged`, `proof_received`, `pending`,
`approved`) **and from `committed`** — the record deadline reached before the
credential was first used (the bullet on `D` above); `failed {reason}` from
every post-proof state (`proof_received`, `pending`, `approved`, `committing`). **Every typed failure has one
terminal:** `approval_rejected` ends in `rejected`; every other broker-side
failure ends in `failed {reason}`; the client-side refusals
(`broker_unanchored`, `attestation_stale`, `attestation_revoked`) send no
proof and leave the broker's record at `challenged` until it expires.
`EnrollResult` is delivered **only at `committed`** — never at `approved`,
which precedes the commit — and `activated` (the first successful
authenticated use of the credential) is the final state. Rules:

- `policy.token_required = true` with no token → `token_missing` at proof time
  (**no** pending path); `approval_required = true` with no token → `pending`; a
  valid token → `committing` directly.
- **Host proposals always need authority.** `approval_required` governs
  *identity* approval only. A **tokenless off-host** request that proposes a
  host (`host: {id}` or `{new: name}`) — in `EnrollRequest` or
  `HostEnrollRequest` — **always** enters `pending` and requires an
  `enrollment.decision` that approves, overrides, or rejects the host binding,
  **even when `approval_required = false`**; a broker whose policy disallows
  pending host decisions rejects such a request outright
  (`host_approval_required`). Only a token's `host_id` claim or a loopback
  connection binds a host without a decision.
- **Decision authority:** a pending enrollment is approved or rejected only by
  the **domain authority principal** (§17.2.3) — the decision is signed by the
  domain root or by a currently attested delegated broker key; a
  capability-style grant that would let another principal decide is **not in
  v1** (an extension point, §19) — through a signed
  `enrollment.decision {enrollment_id, decision, host_id?, delegation?: [kinds], reason?}`
  control event (§5): the authority **selects or overrides the host binding**
  (`host_id` of an existing host, or a host it registers first); a decision
  without `host_id` approves the proposed one. `HostEnrollRequest` (§17.2.2)
  follows the same rule. The broker verifies the signer's authority before
  applying a decision (`authority_invalid` otherwise, a Phase A failure): a
  refused decision is rejected as an event and **writes nothing** — the
  enrollment stays `pending` for a valid decision, it does not fail.
- Every transition is durable in the enrollment record; the conformance
  fixtures cover each edge, including `token_missing`, `pending → rejected`,
  and a `committing` record re-driven after a crash.

### 17.2.2 Authenticated recovery and host-scoped credentials

What survives the loss of a client store: `actor.id`, the pin, the transport
credential, and the stream registry live at the broker; the **private key**
lives in the keystore; the **transport credential** lives in the runtime
directory. `stream.start`, `stream.end`, and `identity.revision` are
**always-signed control events** regardless of `require_signatures` (a
data-plane setting). Every credential-loss state has exactly one path:

| Private key | Transport credential | Path |
|---|---|---|
| survives | survives | Resume per §3.3: an authenticated registry read over the credential; an epoch advance authorized **only** by a `stream.start` signed by the pinned key. |
| survives | **lost** | [TRZ-SEC-017] **Credential re-issuance** on the enrollment channel (pre-enrollment credential): `CredentialRequest {actor_id, host_id, nonce_c}` → `CredentialChallenge {nonce_c, nonce_b, broker_id, broker_time, broker_attestation, attestation_status, root_chain, actor_id, host_id, expires_at, broker_sig}` (verified as in §17.2.1 step 2) → `CredentialProof {nonce_c, nonce_b, broker_id, actor_id, host_id, expires_at, sig}` signed by the **pinned** key — the proof is bound to the pin through `actor_id` (its `sig.key_id` MUST be that pin's current key; the shape carries no `actor_kind` or `key`) → the broker verifies it on the connection its `nonce_b` was issued on (`session_mismatch` otherwise), against the pin and the existing `(actor_id, host_id)` binding, **revokes the previous `credential_id` for that pair** (a stolen credential dies; credentials on other hosts are untouched), issues a new one → `CredentialResult {credential_id, host_id, transport_credential, issued_at, broker_sig}` (`issued_at` is the commit instant, at which the pin and the broker's own authority are judged). **Re-issuance is linearized per `(actor_id, host_id)`** in the broker's serialized local transaction (§17.2.1, commit step 1): revoke-previous and issue-new are one atomic write, so two concurrent valid proofs are applied in order and exactly one credential is live afterwards (issued, and active from its first use) — the later proof supersedes the earlier proof's credential. The result is stored against the proof's `(actor_id, host_id, nonce_c)` until the challenge's `expires_at`: a retry of the **identical** proof (same nonces, same signature) that still passes the earlier checks of §17.2.1 and the pin state of §17.2 returns the stored `CredentialResult` — a lost reply never mints a second live credential — while a proof with fresh nonces is a new re-issuance. Then resume as above. |
| **lost** | any | `actor.id` cannot be proven. Either **re-enrollment as a new identity** (a new `actor.id`; the old one **retired** by the enrollment authority's `identity.revision {revoked: true, retire: true}`, which revokes its credentials and retires its streams in one transaction, §17.2), or **authority-driven rotation** — an `identity.revision` with `authority: enrollment` introducing a new key at `key_epoch + 1` after out-of-band verification, keeping `actor.id`; when the lost key had first been revoked (the subject `suspended`), this rotation is the **restore** of §17.2 and the subject then re-issues its credentials per host through this table's second row, proving with the new key — no credential issued under a retired key ever revives. Operator policy chooses; the protocol supports both and nothing else. |

**The pin epoch after a re-issuance — the v1.1 exchange.** A principal learns
the epoch of its pin from exactly one v1.0 message, `EnrollResult.key_epoch`
(§17.2.1), and from the epochs of its own admitted self revisions. An
**authority** revision of its pin (a restore after a suspension, a rotation)
reaches the subject by no message, yet the next self revision must carry
`key_epoch = p + 1` (§17.2), and a wrong epoch is not recoverable by the
publisher. The v1.1 re-issuance closes that gap with the **epoch in the
`CredentialResult`**, on a **versioned path**:

- **Path-versioned, closed shapes.** The enrollment HTTP exchange has no
  `schema_minor` (§19) and every conforming reader of it is **closed** (an
  unknown member is `message_malformed`), so an extra member on the existing
  path would break a v1.0 client. The extended exchange therefore lives on a
  **new path**, `POST /enroll/v1.1/credential_request` and
  `POST /enroll/v1.1/credential_proof` (the names of the v1 re-issuance
  endpoints, [HTTP-BINDING.md §9.2](HTTP-BINDING.md)). `CredentialRequest`, `CredentialChallenge`
  and `CredentialProof` are the **same shapes** on both paths — the
  `CredentialChallenge` carries **no epoch**. On `/enroll/v1.1` the
  `CredentialResult` is a **distinct closed shape**: `{credential_id, host_id,
  issued_at, key_epoch, transport_credential, broker_sig}`, `key_epoch` an
  integer ≥ 1 and **required**, and `broker_sig` covering the **whole**
  extended message (§17.2.4, JCS minus the signature member) — the epoch is
  signed like every other member. A v1.1 broker serves **both** paths; on
  `/enroll/v1` it keeps the legacy shapes **byte for byte** and never sends
  the extended result. A broker that serves no v1.1 path answers it `404` or
  `405` (a v1.0 broker).
- **Client selection.** A v1.1 client sends its `CredentialRequest` to the v1.1
  path first. **Only** on `404` or `405` does it repeat the exchange on the v1
  path — and then it treats the pin epoch as **unknown** (it discards a cached
  one: nothing in the v1 result says what an authority revision since has done
  to it) and falls back to the epoch the operator provides, **never a guess**.
  For every other answer on the v1.1 path — a typed refusal, a `5xx`, a malformed
  reply — **no fallback exists**. A typed refusal ends the exchange, except a
  transient refusal: after it, and after a lost result, the client continues on the
  v1.1 path as the binding states ([HTTP-BINDING.md §9.7](HTTP-BINDING.md)). A v1.0 client uses the v1
  path only and never sees the extended shape.
- **What `key_epoch` is, and when.** It is the subject's **pin epoch at the
  re-issuance commit** — read in the same serialized transaction that
  revokes the previous `credential_id` and records the new one (§17.2.1, commit
  step 1) — and it is authoritative **only for the epoch as of that commit**.
  The challenge, issued earlier, carries no epoch precisely so that an
  authority revision committing between the challenge and the proof cannot
  contradict anything the client was told: the **verified, successful result
  is the only observation**, and an exchange refused at the commit writes and
  reports no epoch. An identical proof retry that §17.2.2 permits returns the
  **stored** `CredentialResult` verbatim — the same `key_epoch`, the same
  `broker_sig`; its epoch is the original commit snapshot, never a new read.
- **Client cache.** The client keeps `known_epoch` **monotone**: it adopts a
  result's epoch only when it is **greater** than the one it knows (or it knows
  none), so a stale result — a re-delivered stored result of an earlier commit,
  after the client learned a later epoch some other way — never rolls the cache
  back. A self revision uses `known_epoch + 1` and never a value the client
  cannot establish. If that revision is refused for an epoch reason —
  `identity_revision_stale_epoch`, or a Phase A `sig_invalid` attributable to
  the epoch — the client marks the epoch **unknown** and **stops**: it neither
  retries with a guessed epoch nor treats the refusal as retryable, and it
  resumes from the operator-provided epoch or a fresh re-issuance. That is the
  stated bound of the guarantee: an epoch is current **as of its commit**, a
  later authority revision invalidates it, and that refusal is exactly how the
  client learns so.

The v1.1 exchange changes no authority, no pin, no ledger and no admission rule
(`specs/EnrollmentRecord.tla` does not model the epoch: it is a read of the pin in the
transaction that issues the credential). The conformance fixtures are the
compatibility matrix — a v1.0 client against a v1.1 broker, a v1.1 client
against a v1.0 broker, and v1.1 against v1.1 — and the cases above
(`conformance.md` §9).

**Multiple hosts.** A principal holds **one credential per host** (§3.4).
Enrolling an existing principal on an additional host is
`HostEnrollRequest {actor_id, nonce_c, token?, host?: {id} | {new: name}}` —
the single shape, under the same host-proposal rule as §17.2.1: the request
carries the authority token **before** the challenge, so the broker validates
the token's `host_id` claim and echoes that host in the challenge it signs (a
tokenless request proposes a host and enters `pending` for an authority
decision that selects or overrides it) → a challenge as in §17.2.1 step 2,
echoing the proposed `host_id` → a proof signed by the **pinned** key, with
`actor_kind` and `key` equal to the pinned record's and echoing the **exact**
token the request carried → the broker registers the `(actor_id, host_id)`
binding and issues that host's credential. It is a credential operation, not a
new identity; the causal order is closed — every input that selects the host
exists before the challenge is signed. **An unactivated host credential expires
on its own.** The host exchange has an enrollment record of its own and so its
own **record deadline** `D = broker_time of its challenge + enrollment_expiry`,
with the clock, the boundary (`t < D` live, `t ≥ D` expired) and the race rule
of §17.2.1 — and with an effect scoped to that host alone. At `D` the committed,
never-activated host record becomes `expired`, **that host's credential** is
revoked and its stored result is no longer deliverable. Nothing identity-wide
happens, because a host record never created the identity: the principal, its
pin (state, epoch, key), its key history, the token accounting and **every
other host's credential, an active one included, are untouched**, and no
`identity.revision` is written. The `(actor_id, host_id)` binding stays — the
token or the authority's decision that selected the host is not undone — so the
recovery is the **credential re-issuance** of the table above (second row: the
key survives, the transport credential is lost), proved by the pinned key, and
not a second `HostEnrollRequest`; a record that expires before its commit
(`challenged`, `pending`, `approved`) leaves no credential and no binding at all.
Every credential carries a `credential_id`; revocation,
re-issuance, and activation reports name it. A holder of a transport
credential alone can read the registry but cannot advance an epoch, retire a
stream, rotate a key, or enroll a new host.

**Store loss is an accounted loss.** Events still `queued_client` in a
destroyed store that the broker had not consumed are **lost** — stated plainly; they are never re-sent and
never resequenced, because they no longer exist. Accepted events keep their
origin facts. [TRZ-SEC-018] One asynchronous window is stated, not assumed away: an entry
whose publish was **already in flight** when the store was destroyed MAY still
reach the broker and be accepted — it then survives as an ordinary accepted
event with the broker's origin facts. The
signed opener at `(last_epoch + 1, 1)` is the **fence**: once it is accepted,
no late copy for the old epoch is newly accepted. It is stale and refused (§3.3,
§10.2), or §10.3 states its answer when the index holds its `event_id`. The
case is modeled in [`specs/OutboxReplay.tla`](../../specs/OutboxReplay.tla):
a store loss is an explicit event to which every lost entry is attributed, only a
lost entry that was on the wire or already reserved by the broker can still be accepted,
the epoch reopens only under a signed opener, and after the opener no
event of the old epoch is newly consumed.

### 17.2.3 Authority keys, bootstrap, attestation, and operations

**Authority keys, and a broker is a principal.** The **domain
enrollment-authority key** is the root (§17.2.1). Each **enrolling broker is
an enrolled `service` principal** whose `actor.id` is its `broker_id`, whose
**pinned key is the attested `broker_key`**, and whose enrollment record is
the `authority.attestation` itself: the attestation is an authority-driven
enrollment of the broker principal (`key_epoch` 1 at the first attestation; a
new attestation for a new key is an authority-driven rotation to
`key_epoch + 1`; the revocation form revokes it). **Effective attestation
(deterministic selection).** [TRZ-SEC-019] At an instant `t` (the instant of the event or
of the broker action being judged — each action's own instant, §17.2.1) a
broker has **no** effective attestation if
a revocation form exists for it; otherwise its *candidates* are its attesting
forms with `not_before ≤ t`, and the **effective attestation is the candidate
with the greatest `not_before`** — the authority MUST NOT issue two
attestations for one broker with equal `not_before`, and a verifier that
finds two treats the broker as having none. **The broker principal's pin at
`t` is the effective attestation's `broker_key`, and the broker holds
authority at `t` iff `t ≤ valid_until` of that same attestation**: once a
newer attestation activates, every older one is superseded for good even
while its own window still holds, and a key whose attestation has not
activated yet is not the pin. The admission rule of §9 is
therefore **unchanged** for everything a broker signs: a genesis
`identity.revision`, an `enrollment.pending`, a broker-issued
`enrollment.decision` are published **by the broker principal, on its own
stream, over its own transport credential**, and Phase A verifies the
envelope against the broker's pin like any principal's — no effective
attestation → `authority_invalid`; a signature that does not verify against
the pin (a superseded or not-yet-active key included) → `sig_invalid`; an
effective attestation that has expired → `authority_invalid`. A genesis
revision thus verifies against the domain anchor through the attestation
chain, and the **genesis route is unique** (§17.2): only the broker that
committed the enrollment publishes it, on its own stream; a broker without an
effective attestation cannot enroll anyone. Non-genesis rotation and
revocation *by the authority* are published by the domain root on the
authority principal's stream, or by an attested broker principal on its own.

**Domain bootstrap.** Domain initialization creates the **domain authority
key** (`ed25519`) and the **domain authority principal** (`actor.kind =
service`, `actor.id` allocated at bootstrap) with its own stream — the first
control principal. Its genesis `identity.revision` is **self-signed by the
authority key**: the one self-certifying root in the system, stated as such.
Its public key is the anchor clients provision out of band.

**Delegated broker keys and their lifecycle.** A broker's authority-delegated
key is attested by an `authority.attestation` control event on the authority
principal's stream (§5) whose `payload` is the **portable attestation
artifact** `{broker_id, broker_key: KeyRecord, domain, not_before, valid_until, sig}`
— the inner `sig` by the domain authority key over the JCS form of the other
members — under the ordinary envelope `sig` of §4.7; the artifact is therefore
**durable in the log, federates, and is carried verbatim** by every challenge
(§17.2.1). **An exported attestation is permanent in the export stream**: a
domain's retention never trims an `authority.attestation` record — attesting,
revoking or superseded, its own or a relayed origin's — from the stream its
peers source, so a peer can always authenticate the origin's later records
against the attestations it finalized from that origin (REFERENCE.md §13.1,
§14.2).
Rotation is a new attestation for the new key before `valid_until`;
retirement is the artifact form `{broker_id, revoked: true, sig}`; an expired
or revoked attestation invalidates genesis signing and challenge signing by
that broker from that point (already-committed pins keep their origin facts).

**Root rotation has a wire form and a clock rule.** The rotation is an
`identity.revision` on the authority principal signed by the **current** root,
whose payload is the **portable root-rotation artifact**
`{actor_id, key_epoch, authority: "self", new_key: KeyRecord, grace_until, sig}`
— the one revision that carries `grace_until` (an RFC 3339 UTC instant) and an
inner `sig` by the current root over the JCS form of the other members, so the
payload can be extracted verbatim. Clients obtain the chain from the broker:
`EnrollChallenge` and `CredentialChallenge` carry `root_chain` — every
root-rotation artifact since the domain's genesis, in `key_epoch` order (empty
when the root never rotated). A client verifies the whole chain from its
**genesis anchor** — the first link against it, each further link against the
previous link's `new_key` — requires the chain to end at or above the epoch it
already holds, pins the newest, and only then verifies anything else
(§17.2.1). **Clock rule:** before `grace_until`, an artifact
(token, attestation, attestation status, genesis revision) signed by
**either** root verifies; at or after it — judged by the verifier's own clock
for a client and by `broker_time` for a broker — only the new root does. The
rotation artifact itself is always accepted from the old root regardless of the
deadline, so a client that returns after the deadline still upgrades its anchor
from the chain; what it can no longer accept is any *other* old-root artifact.
Two clients holding the same old anchor therefore derive the same accepted root
set before, at, and after `grace_until` from the same chain.

**Authority operations.** An enrollment authority **A** — the domain
authority principal, or an attested broker principal — acts on principal
**P** by publishing control events **as itself**: the event's `actor` is A,
published on A's own stream (so the admission rule of §9 holds unchanged), and
**the subject is in the payload**. For `identity.revision` the subject is
`payload.actor_id`. [TRZ-SEC-020] For authority-driven retirement, `stream.end` carries
`payload.stream_id`; the broker **resolves the owning principal from the
registry** (the forward key, §3.3) and checks authority over **that** owner;
an optional `payload.actor_id` MUST match the resolved owner. The **authority
check** is the control-plane rule of §17.2: the event's `sig` verifies against
A's own pin (Phase A, as for every event) **and** A holds authority **over that
subject** — with `authority = enrollment` — under the **authority partition**:
the domain authority principal holds authority over every principal of its
domain **except itself**; a broker principal whose pinned key carries a current
attestation of that domain holds authority over the **ordinary** principals of
that domain only — never over another broker principal, and never over the
root — and neither holds authority over a principal of **another** domain (the
subject's home domain, §17.2, is the domain of its genesis). Consequently an
`identity.revision` whose subject is a broker principal is `authority_invalid`
from any publisher (a broker changes only through `authority.attestation`), a
revocation form whose subject is the root is `authority_invalid` from any
publisher (the root is never suspended or retired), and a delegated broker can
neither restore, retire nor rotate anything above its trust level. [TRZ-SEC-021] For
`authority = self`, the envelope `actor.id` MUST equal the subject principal and
`sig` is by the predecessor key of §17.2.
A control event whose signer lacks authority over its subject is rejected with
`authority_invalid` — a Phase A failure that consumes no sequence. The root's
own rotation is the one exception to "the root has no authority over itself":
it is the root-rotation form below, signed by the current root, admitted at
the domain's broker under the predecessor and dense-epoch rules of §17.2
exactly like any revision — an equal, stale or gapped root epoch is refused,
first admitted wins — with its pin effect (the new `(root, root_epoch)` the
brokers serve in `root_chain`) written in the acceptance transaction.
`stream.end.stream_id` defaults to the producer's own stream when absent;
`retire: true` from a non-owner requires `authority: enrollment`. Delegation
grants change only through the authority-signed
`principal.grants {actor_id, delegation}` control event (§3.1).

**Federated verification.** Federation pairing pins the partner domain's
authority key. A peer verifies each attestation and genesis revision against the
pinned authority key of its `origin_domain`. The pin of a relay does not vouch for another
origin domain. There is no out-of-band per-broker pinning. **Federation core attestation** is the `core_digest` +
`broker_sig` rule of §4.7: the accepting origin broker records
`core_digest = sha256(JCS(producer-signed core))` and signs it, so a peer
detects a tampered core even when the producer `sig` is absent (§14.6).

### 17.2.4 Algorithms: key records, containers, negotiation

- **`KeyRecord`** = `{alg: "ed25519" | "es256", key_id, public_key}` — no
  epoch on the record: **`key_epoch` is a property of the pin / revision
  record** `{key: KeyRecord, key_epoch}`, assigned by the broker (1 at genesis)
  and carried by `identity.revision`, never by a bare key. **`key_id` is
  content-derived**: `base64url(SHA-256(JCS({alg, public_key})))` without
  padding — deterministic from the exact key, so two records with the same key
  always share a `key_id`; a record whose `key_id` does not match its
  `{alg, public_key}` is malformed (`key_id_mismatch`). Token and proof
  bindings use the **exact `{alg, public_key}`**, never `key_id`. One shape
  serves `EnrollRequest.key`, the pin store, the broker attestation, the token
  `issuer`, and `identity.revision.new_key`.
- **Signature container** stays `sig = {alg, key_id, value}`; `broker_sig`
  uses the same container; an unknown `alg` is rejected (`alg_unsupported`).
  **Closed validation profiles** — every check is a reject with a conformance
  vector:
  - **Encoding:** every binary field is base64url **without padding**; a
    padded, non-canonical, or wrong-length encoding is rejected
    (`encoding_not_canonical`).
  - **`ed25519`:** `public_key` exactly 32 bytes, a canonical encoding
    (`y < p`), not a small-order or identity point; `value` exactly 64 bytes;
    verification per RFC 8032 with `s < L`.
  - **`es256`:** `public_key` exactly 33 bytes with prefix `0x02` or `0x03`,
    `x < p`, decoding to a point **on P-256** (an off-curve point, `x ≥ p`, and
    the point at infinity are rejected); `value` = fixed-width `r || s`, exactly
    64 bytes (IEEE P1363), `1 ≤ r < n`, `1 ≤ s ≤ (n − 1) / 2` (**low-S
    mandatory**; `r = 0`, `s = 0`, `s > (n − 1) / 2`, DER, and non-64-byte
    values are rejected); the hash is SHA-256 over the JCS bytes.
- **Mandatory versus optional, and interoperability:** `ed25519` is
  mandatory-to-implement and **required for broker and authority keys**
  (§17.2.1); `es256` is optional for principal keys. A domain advertises
  `supported_algs` in `protocol.revision` and in `stream.meta.protocol_capabilities`
  (§19); enrollment rejects a principal key whose `alg` the domain does not
  support (`alg_unsupported`). [TRZ-SEC-022] A principal rotated to an algorithm a federated
  peer does not support is **unverifiable** there — the stale-domain rule of
  §17.2: reject when `require_signatures` is on, never treat as valid — with an
  `alg_unsupported` diagnostic; an `ed25519` identity verifies everywhere by
  construction, an `es256` identity only where supported; a domain MAY restrict
  federated principals to `ed25519`.

### 17.4 What is inspectable under encryption

When end-to-end payload encryption is enabled, brokers and projections see only
non-encrypted envelope metadata (§13.4). Encrypted payloads are stored and
federated as opaque bytes; only the producer and authorized recipients hold keys.
Attachment plaintext semantics are not indexed (§11.2).

### 17.5 Threats and non-goals

| Threat | Mitigation |
|--------|------------|
| Rogue process from **another user/host** posting as a local principal | Credential-file mode `0600` + pinned keys: the process cannot read the credential file. A cleartext loopback TCP port has a remaining risk: while the broker is stopped, this process can listen on the port and receive a credential ([HTTP-BINDING.md §4.1](HTTP-BINDING.md), which also gives the alternatives). |
| Rogue **same-user** process using another local principal's credential | **Not mitigated by default** — same-user processes are one trust domain (§17.1.1); it can post only as that principal, with its enrolled kind, on its bound host (§9). Mitigated when `require_signatures` is on: brokers reject events whose `sig` fails against the sender's pinned key. |
| A producer relabelling its kind, host, or stream to escape per-kind rules | Enrollment-bound kind, credential-bound host, registered stream — all Phase A binding checks (§9); `principal_mismatch` / `host_mismatch` / registration conflicts write nothing. |
| Unauthorized / stale / conflicting identity revision | `identity.revision` authority with the home-domain clause and the authority partition; every revision admitted only at the subject's home broker under one linearization (first at an epoch wins, no settling window); dense epochs (`identity_conflict` / stale / gap are permanent Phase B refusals); the predecessor-key rule keeps a late self revision bindable so both routes consume sequences identically (§17.2). |
| A revoked or retired principal's **live connection** outliving the revocation | The transport fence: no request over a revoked credential is served after the revocation commits, new or existing connection alike, evaluated atomically with the request's effect; suspension and retirement revoke every credential in the same transaction; a substrate that cannot identify the credential per request terminates its connections at commit (§17.2). |
| A restore reviving credentials issued under a compromised key | Restore never reactivates a credential: the restored key re-issues per host; everything issued under a retired key stays revoked (§17.2, §17.2.2). |
| A delegated broker restoring, retiring or rotating a principal above its trust level | The authority partition: a broker's authority covers ordinary principals of its own domain only; broker principals change only through `authority.attestation`; the root only through its self-signed rotation and is never suspended or retired (§17.2, §17.2.3). |
| A retirement one domain honours and another ignores | `retire` is a required member of the closed revocation form — not an ignorable minor addition — and every domain applies the retirement effect in the same transaction as its replication cursor (§17.2, §14.6, §19). |
| A bridge or hub (`service`) impersonating an external party, or a hub relabelling a device | The bridge signs as itself; `on_behalf_of` is admitted only under its enrollment's `delegation` grant, which originates from the authority alone (token, decision, `principal.grants`); the source namespace is bound to the authenticating policy (§15.3). |
| **Enrollment replay or first redemption** (a captured `EnrollProof`, `CredentialProof`, or `EnrollStatus`) | Every broker-issued `nonce_b` is bound to the connection it was issued on and single-use: a captured message presented on another connection is `session_mismatch` and yields nothing even when it arrives first; presented again it is `proof_replayed` / `status_replayed`; status polls are two-step and candidate-signed; responses are nonce-bound and broker-signed; recovery never re-runs the proof (§17.2.1). |
| **An unanchored or rogue broker** answering enrollment | The client verifies the authority-signed broker attestation and a fresh attestation status naming that very attestation against its out-of-band anchor before trusting `broker_sig`; no anchor → refuse; TOFU is opt-in and logged (§17.2.1). |
| **Credential theft** (the transport credential without the key) | The thief can post only as that principal on that host (rung 1); `require_signatures` defeats it (rung 2); re-issuance by the pinned key revokes the stolen `credential_id` for that `(actor_id, host_id)` pair (§17.2.2), and the transport fence cuts off the thief's connection at that commit, not at its next reconnect (§17.2). |
| **An impostor endpoint on the event path** (a discovery document, a redirect or a changed address leads the client to a host of an attacker) | The client sends the credential only after a binding of [HTTP-BINDING.md §4.1](HTTP-BINDING.md) holds: the key binding or the name binding off-host, and also the local binding on its own host. A valid certificate alone or a loopback address alone is not sufficient, and no network response authorizes an endpoint. |
| **Transport-principal mismatch** (a credential used for another principal's envelope) | Phase A binding: transport principal = subject `actor_id` = envelope `actor.id`, enrolled kind, credential-bound host — nothing written on failure (§9). |
| An authority operation forged by a non-authority | `authority_invalid` in Phase A: the signer must be the domain authority key or a currently attested delegated key, and the subject is resolved from the payload / registry (§17.2.3). |
| Replayed events | Acceptance index within the horizon that it covers (§10.4). |
| Federation loops / amplification | Domain-path loop prevention (§14.4). |
| Oversized-payload log inflation | 512 KiB inline cap + CAS attachments (§11). |
| Secret leakage | [TRZ-SEC-023] Credentials/secrets MUST NOT be published (§3.2). |
| Untrusted-network discovery | [TRZ-SEC-024] mDNS/broadcast discovery is OPTIONAL and MUST be disabled by default on untrusted networks ([REFERENCE.md §18](../reference/REFERENCE.md)); discovery never grants trust. |

**Non-goals in v1:** a global PKI/CA hierarchy, mandatory end-to-end encryption,
and an arbitrary peer mesh. These are extension points, not v1 guarantees.
**High-frequency numeric telemetry** (metrics, traces, sampled sensor streams) is
also a non-goal (§1.2): Trenza carries discrete, meaningful events — including
discrete external events via the bridge (§5.1, §15.3) — not continuous
measurement series, which belong in an observability pipeline.

---

## 19. Versioning and extension negotiation

- [TRZ-VER-001] **`schema_major`** gates compatibility: a consumer MUST reject an event with a
  higher `schema_major` than it implements. v1 ⇒ `schema_major = 1`.
- **`schema_minor`** carries additive, backward-compatible changes (new optional
  fields, new event types in the reserved families). [TRZ-VER-002] A v1.0 consumer MUST ignore
  unknown minor additions it does not understand while preserving them on forward
  (§4.2). A security-critical member is never introduced that way: the two
  forms of `identity.revision` are **closed key sets** in v1.0 (`retire` is a
  required member of the revocation form, §17.2), so a consumer cannot read a
  retirement as a plain revocation by ignoring a member — a change to those
  sets is a `schema_major` change.
- **The enrollment channel is versioned by path, not by `schema_minor`.** The
  enrollment HTTP exchange (§17.2.1–§17.2.2) carries no `schema_minor`, and
  every reader of it is a **closed** key set, so an additive member would
  break a v1.0 reader. A change to an enrollment message shape is
  therefore a **new path generation** (`/enroll/v1.1/...`) with its own closed
  shapes; the `/enroll/v1` path keeps its shapes byte for byte for as long as
  a v1.0 client exists, and a newer broker serves both. A newer client tries
  the newer path first and falls back only on `404`/`405` (§17.2.2). The first
  such change is `CredentialResult.key_epoch`.
- **`ext`** is the namespaced extension surface; core fields never move into it.
  The key convention for application data under `ext` is `TRZ-FAM-191`.
- **Application types** (§5, [`event-schemas.md`](../event-schemas.md)) are
  versioned by their name, not by `schema_major` or `schema_minor`: a change
  other than a new optional payload member takes a new type name
  (`TRZ-FAM-183`–`TRZ-FAM-186`).
- **Standalone events** (§4.8) carry the same `schema_major` gate
  (`TRZ-VER-001`). `schema_minor` is optional in a standalone event, and a
  reader assumes `0` when it is absent. The reader rules of the
  event-format layer, which decide whether a standalone event is valid, are in
  §4.8.
- **The carrier** `standalone.event` (§5) is the only addition for
  standalone events that the exchange layer sees. It is an additive `schema_minor` 2
  addition, and a carrier sets `schema_minor` to `2` or more (`TRZ-FAM-216`).
  [TRZ-VER-004] A client MUST start the first submission of a carrier only to a broker
  that advertises the `schema_minor` of the carrier in its supported minors. [TRZ-VER-006] A client MUST
  take the supported minors of a broker only from the `supported_minors` of its
  **current discovery document** ([HTTP-BINDING.md §3.1](HTTP-BINDING.md)). Every
  broker serves this document, because the HTTP binding is mandatory (§22). A client
  that submits over another binding reads it too, and needs no delivery exchange.
  - The current document is the answer to the request that the client sent last,
    of all requests that got a discovery document from the broker. It replaces each
    earlier document, also when it has no list. The order of arrival has no effect.
  - After a permanent Phase B refusal of a carrier, a document is current only when the
    client sent its request after it got the refusal (`TRZ-VER-009`). Until then, the
    client has no current document.
  - A document is from the broker when its `broker_id` is the `broker_id` of the
    broker that issued the client's transport credential, and the client got it over
    a connection for which a binding of HTTP-BINDING.md §4.1 holds.
  - The document states the supported minors when it has `supported_minors` in the
    form of `TRZ-HTTP-139` and `no-store` is the only directive in all `Cache-Control` field lines of the
    response (`TRZ-HTTP-151`).

  [TRZ-VER-005] A client MUST NOT start the first submission of a carrier to a broker
  when it has no current discovery document of the broker, or when that document does not state the
  supported minors. The minors in a `protocol.revision` event are information. They
  do not permit a carrier, because the event can be older than an upgrade or a
  rollback of the broker. The strings of `protocol_capabilities` have no form for a
  minor.

  These cases show the result for the first submission of a carrier of minor 3. A `protocol.revision` with
  other minors changes no result.

  | Current discovery document of the broker | Result |
  |---|---|
  | States `[0, 1, 2, 3]` | The client submits it. |
  | States `[0, 1, 2]` | The client does not submit it. |
  | None | The client does not submit it. |
  | Has no `supported_minors`: the broker supports no carrier, or it is an old broker | The client does not submit it. |
  | Has no `supported_minors`, after a rollback of the broker to minors 0 and 1. An earlier document stated `[0, 1, 2, 3]` | The client does not submit it: the earlier list has no effect. |
  | Has `[0, 1, 2, 3]` with no `Cache-Control`, or with `no-store, must-understand`: a cache can have stored it before a rollback | The client does not submit it: the document does not state the supported minors. |
  | The request sent first got `[0, 1, 2, 3]`, the request sent second got `[0, 1, 2]`, and the answer to the first one arrived last | The client does not submit it: the second answer is the current document. |

  A document has no maximum age: it stays the current one until the client gets
  another one, or until the broker refuses a carrier (`TRZ-VER-009`). The client cannot see an upgrade or a rollback of the broker, so two
  events make it get the document again. No cache answers that request
  (`TRZ-HTTP-151`, `TRZ-HTTP-153`).

  - **The client withholds a carrier.** A client withholds a carrier when
    `TRZ-VER-004` or `TRZ-VER-005` prevents its first submission, or when the client
    does not commit it, or commits one of a lower minor, for that reason.
    [TRZ-VER-008] A client that withholds a carrier MUST get the discovery document
    again: at once when it starts to withhold, and then with an increasing delay of at
    most one hour, until the document permits the carrier or no carrier is withheld.
    One request serves all withheld carriers of the broker. The
    endpoint can change with an upgrade of the broker, so the client finds it again for
    each request:
    - An endpoint from the trusted configuration of the client (HTTP-BINDING.md §4.1):
      the client reads the configuration again and uses the endpoint that it names at
      that time.
    - An endpoint that the client found in another way, for example with mDNS: the
      client uses the same endpoint or finds one again in that way. The configuration
      does not name this endpoint, so it needs the key binding of HTTP-BINDING.md §4.1.

    In both cases, the document counts only when it is from the broker
    (`TRZ-VER-006`). A request that gets no
    document changes nothing, and the client continues with the next delay. A
    committed carrier that is withheld also holds the later entries of its stream,
    because the sequence has no gap (§3.3). A client can prevent this: it does this
    check before it commits the carrier.
  - **The broker refuses a carrier.** [TRZ-VER-009] After a permanent Phase B refusal of a
    carrier, a client MUST get the discovery document again before the first
    submission of another carrier to that broker starts. The list can be from before a
    rollback. From the refusal until that document arrives, the client has no current
    document, so `TRZ-VER-005` prevents each first submission of a carrier. A client that
    has such a carrier withholds it, and `TRZ-VER-008` applies: the request at once, the
    delays after a request that gets no document, and the endpoint for each request. A
    client with no other carrier can send the request later, before it needs the document.

  **The start of the first submission.** [TRZ-VER-007] Before it sends a carrier to a
  broker for the first time, a client MUST commit a durable **submission record** that
  holds the `event_id` and the `core_digest` (§4.7) of the carrier and the `broker_id` of the
  broker. The record applies only to a carrier with the same `event_id` and the same
  `core_digest`. The first submission starts when this record is committed. So the check of `TRZ-VER-004` and
  `TRZ-VER-005` comes directly before the record, one time for each core and
  broker:

  | Submission record for this `event_id`, this `core_digest` and this broker | What the client does |
  |---|---|
  | None: the client never sent this core to this broker | It does the check. When the check passes, it commits the record and then sends. When the check fails, it withholds the carrier. |
  | Exists | It does not do the check again, whatever the current document states. When the other rules of the outbox permit a submission, it sends the identical one (`TRZ-BIND-024`). |

  - The record means that the broker **can** have received the carrier. After a crash,
    the client cannot know if it sent the carrier, or if the broker committed it. All
    these cases have the same recovery: the client sends the identical submission. This
    includes a crash after the record and before the first byte.
  - The record replaces the check of the minors, and no other rule. It does not make an
    entry eligible for a submission. An entry that is past the replay horizon stays
    quarantined (§10.4). An entry that waits after a Phase A refusal follows the retry
    and resequencing policy of the client (§9). The order of the stream does not
    change. This is also true for a record that `TRZ-VER-010` adds.
  - **A client that replaces the producer-signed core** of a carrier has a new `core_digest`.
    Resequencing (§3.3) does this, because `stream_epoch` and `producer_seq` are in the
    core. The broker never received
    the new core, so its submission is a first submission, with the same `event_id` or
    with a new one. The client removes the records of the old core in the transaction
    that replaces the carrier, and it does the check of the minors before it sends the
    new core. The old core is not in the outbox after this, so the client does not
    repeat it.
  - A different `sig` value alone does not change the core (§4.7), so the record stays. But
    a client does not sign a core again to recover a lost response: it repeats the
    identical submission (`TRZ-BIND-024`, `TRZ-HTTP-053`).
  - While the core stays the same, the record stays until the client has a final outcome: an acceptance or a
    permanent Phase B refusal. Any other refusal does not remove it, because an
    earlier submission can have been committed.
  - A record for one broker permits nothing for another broker. The client compares the
    `broker_id` of the record with the `broker_id` of the broker that issued its
    transport credential. Each submission needs an authenticated endpoint
    (`TRZ-BIND-030`).
  - **An outbox from before this rule** has no records, so a missing record does not
    show that a carrier was never sent. [TRZ-VER-010] Before a client uses such an
    outbox with this rule, it MUST commit a submission record for each carrier in the
    outbox that has no final outcome, for each broker to which it can have sent that
    carrier. The records change no state of an entry: the client repeats only the
    carriers that the other rules permit. This also applies to a carrier that it never
    sent: the client cannot know the difference, and the broker decides.

  Example of a rollback: a broker with minors 0 to 3 commits a carrier of minor 3,
  the response is lost, and the operator installs a version with minors 0 to 2. The
  current document now states `[0, 1, 2]`. The client repeats the carrier with the
  same `event_id` and the same producer-signed core.

  - The broker holds the `event_id` in its acceptance index, with this core. It answers with the
    stored outcome, because the replay check comes before the content checks of
    Phase B (§9, §10).
  - The broker did not commit the event. It decides now, as for any submission. The
    client handles the answer by the rules of §9, with no special rule for a carrier.
    When no other rule refuses the carrier, the answer is `carrier_minor_unsupported`
    (`TRZ-FAM-249`).

  Example of a crash: a client reads `[0, 1, 2, 3]`, commits the submission record of a
  carrier of minor 3 and stops before it sends. The operator then installs a version
  with minors 0 to 2. After its restart, the client reads `[0, 1, 2]`. The record
  exists, so the client sends the carrier. The broker has no stored outcome, so it
  decides now, as in the second case above. Without the record, the client withholds
  the carrier.

  Example of a failed refresh: a client reads `[0, 1, 2, 3]` and has two carriers of
  minor 3. The broker refuses the first one with a permanent Phase B refusal. The client
  withholds the second one and asks for the document at once, but the request has a
  timeout. The old document does not count now, although it lists minor 3. After the
  first delay, the client finds the endpoint again and repeats the request. The document
  states `[0, 1, 2, 3]`, so the client submits the second carrier, and the later entries
  of its stream follow. If the document states `[0, 1, 2]`, the client continues to
  withhold the carrier.

  Example of a resequenced carrier: a client reads `[0, 1, 2, 3]`, commits the record of a
  carrier of minor 3 at position (3, 18) and sends it. The broker refuses it permanently
  in Phase A, so it recorded nothing. The operator installs a broker version with minors 0
  to 2, corrects the cause and resequences the stream. The carrier is now at position
  (4, 2), with a new signature and a new `core_digest`.

  - The transaction of the resequencing removed the record. The current document states
    `[0, 1, 2]`, so the client withholds the carrier until a document lists minor 3. The
    operator can also drop it with an audit note, as part of the resequencing.
  - If the operator corrects the cause and does not resequence, the carrier keeps its core
    and its record. When the policy of the client permits a new attempt, the client
    repeats the identical carrier at (3, 18), with no check of the minors.

  Example of an older outbox: a client without submission records sends a carrier of
  minor 3, and the response is lost. The operator installs a client version with
  this rule, and a broker version with minors 0 to 2. The new client finds the
  carrier as `queued_client`, inside the replay horizon. It commits the record for the broker, and repeats the
  carrier. If the acceptance index holds the carrier, the broker answers with the stored
  outcome.

  Example of an upgrade: a client has only the role `producer`. Its document states
  `[0, 1, 2]`, and it withholds a carrier of minor 3. The operator installs a version
  with minors 0 to 3 at the same origin. The client gets the document again after at
  most one hour, reads `[0, 1, 2, 3]` and submits the carrier. It needs no event and
  no delivery exchange for this. The result is the same for these two clients:

  - The client found the HTTPS endpoint with mDNS, and its configuration names no
    origin. The key of the server certificate is the attested `broker_key` of the
    issuing broker, before and after the upgrade. The client gets each document over
    this key binding.
  - The client is on the host of the broker, and a runtime file of the broker names the
    endpoint. The new version writes another port in the file. The client reads the
    file again before the request and uses the new port (local binding).

  When a broker does not support minor 3, the client can build
  a carrier of minor 2 for the same inner event; the catalog of minor 2 then
  judges that event (`TRZ-FAM-247`). The client does not change
  the `schema_minor` of a carrier that is already in its outbox, because a
  committed envelope does not change. A v1.0 broker refuses a carrier with
  `type_not_allowed_for_kind` (`TRZ-FAM-012`), because the type is outside its
  allowed-types-per-kind table. A broker that supports carriers, but not the
  `schema_minor` of this one, refuses it with `carrier_minor_unsupported`
  (`TRZ-FAM-249`). A v1.0 consumer that receives a carrier from a
  newer broker treats it as an unknown type of a family that it does not know,
  and preserves it on forward (`TRZ-FAM-004`, `TRZ-VER-002`). A standalone
  event never needs to declare `schema_minor` 2: the reader rules of §4.8, not
  a member of the event, decide whether it is valid.
- **`schema_minor` 3** carries the integrity rules of the event-format layer:
  the identity of an event, copies, duplicates and no re-emission (§4.8, `TRZ-ENV-064`), stream
  authority and level (c) over members (§4.8, `TRZ-ENV-078`), and the writer
  verdicts with the version suffix of a writer (`TRZ-FAM-237`,
  [`conformance.md`](../conformance.md) "Writer verdicts"). It also carries
  key succession: the Key family with its one format type `key.succession` (§5, `TRZ-FAM-240`) and
  the succession rules of §4.8 (`TRZ-ENV-103`). These rules change what a
  reader reports and what a writer may write. They add no envelope
  member. The exchange layer gains only the type `key.succession` in the
  catalog of minor 3, allowed for every kind, with no exchange meaning: a
  directly submitted full event of the type is judged by the catalog of its
  own `schema_minor`, or of the highest lower minor that the broker supports
  (`TRZ-FAM-250`), and Phase B row 5 of a carrier uses the
  catalog of the carrier's `schema_minor` (`TRZ-FAM-247`). A reader of minor
  2 reads a `key.succession` as an unknown protocol type and preserves it
  (`TRZ-FAM-004`, `TRZ-VER-002`). A standalone event does not
  declare the minor: the claim of the reader or the writer selects the rules
  (`TRZ-CNF-011`). A claim of `schema_minor` 2 keeps the rules of minor 2. The
  conformance fixtures state the expected result of each claimed minor
  ([`conformance.md`](../conformance.md), procedure `read`).

  For the same events, a reader of `schema_minor` 2 reports a conflict in every case where a reader of `schema_minor` 3
  reports an equivocation, a fork or a contested stream. It can also report a conflict where minor 3 reports none: when an
  event with an `invalid` signature, a `foreign` event or an admissible succession meets a condition of `TRZ-ENV-057` (a
  different signed core at one position or under one `event_id`, or a second `actor.id` in the stream). A copy that differs
  only in its `sig` meets none of these conditions and is not a conflict in either minor. An application that stops on a
  conflict is thus at least as cautious with an older reader. This relation is about conflicts only. Minor 3 can report a
  gap where minor 2 reports none, because an event that is not a member does not fill its position.
- **Capability negotiation** happens through the `protocol_capabilities`
  advertised by `stream.start` (revised by `stream.meta`) and through
  `protocol.revision` events; a broker advertises supported majors/minors,
  optional features (signatures, encryption, mDNS), and **`supported_algs`**
  — the signature algorithms it verifies (`ed25519` always; `es256` where
  enabled, §17.2.4). For the carrier rule, only the discovery document counts
  (`TRZ-VER-006`). Enrollment rejects a principal key whose `alg` the domain
  does not support (`alg_unsupported`).

---

## 20. Resolution of the normative questions

This table answers the main questions of the design, or places them outside v1
with a safe interoperability rule.

| Question | Resolution | Section |
|----------|------------|---------|
| Wire envelope: JSON/Protobuf/CBOR? | JSON, JCS-canonical for identity; extensions via `ext` + `schema_minor`. | §4.2, §19 |
| Which identity is stable? | `actor {kind, id}` — keypair-bound, enrollment-bound kind, survives process/stream/host/model changes; `stream_id` is the durability unit. | §3.1, §3.3 |
| Trust / enrollment / rotation / revocation? | Prose model plus formal models (§16) in v1; Ed25519 keys, pinning, enrollment token, `identity.revision` rotation / revocation (suspension) / retirement under one home-broker linearization with dense epochs and a transport fence. Formal models: `Enrollment`, `EnrollmentRemote`, `EnrollmentLedger`, `EnrollmentRecord` (§16). | §17.2, §16 |
| Normative addressing scopes + substrate mapping? | `direct`/`group`/`host`/`domain`/`federated` (closed routing matrix); subject map in [REFERENCE.md §6.4](../reference/REFERENCE.md). | §6 |
| Ordering guarantees per axis? | Table in §6.3. | §6.3 |
| Ack / retry / dedup / expiry / quarantine / compaction? | Six-rung ladder; conditional acceptance; acceptance index; quarantine beyond horizon; compaction only after authorizing ack. | §7, §10, §12, §13 |
| Federation filters / cursors / gaps / loops / conflicts? | Cursor-driven replication; v1 replication is unfiltered (filtering is consumer-side) so `origin_seq` gap detection is well-defined; domain-path loop prevention; id-keyed dedup; `origin_conflict` rejection (no LWW merge). Server-side replication filtering is deferred (§20.1). | §14.4, §14.5, §14.7 |
| Which event families/fields in v1 vs extension? | §5 table (v1 vs ext); envelope §4.3. | §4, §5 |
| What is indexable under encryption? | Envelope metadata only; no plaintext FTS. In v1 the search projection is metadata-only under every profile (payload-text indexing is deferred, §20.1). | §13.2, §13.4, §17.4 |
| Discovery: default/optional/prohibited? | [REFERENCE.md §18.1](../reference/REFERENCE.md) table; mDNS opt-in and off on untrusted networks. | [REFERENCE.md §18](../reference/REFERENCE.md) |
| License? | Apache-2.0. | `docs/dependency-policy.md` |
| Dependency-license policy + `THIRD_PARTY_NOTICES`? | Allow/deny policy in `docs/dependency-policy.md`; notices in `THIRD_PARTY_NOTICES.md`. | `docs/dependency-policy.md` |
| Minimum reference-product scope + conformance suite? | Conformance roles, the minimal conformant implementation and conformance claims (§21); `conformance.md` executable plan + fixtures, marked per role, and the reference product's conformance status and target claim. | §21, conformance.md |

### 20.1 Explicitly deferred beyond v1

Two subjects are outside this specification. They are not deferred extensions:

- **Implementation.** The Go reference product (broker, CLI, MCP server,
  runtime) is developed in its own repository. The conformance status of
  its present release is in [`conformance.md`](../conformance.md).
- **The service pipeline and the operator guides.** The product repository
  holds them ([REFERENCE.md §21](../reference/REFERENCE.md)). This repository
  runs only the checks of the specification.

The extensions below are deferred. Each is safe to defer because it has a v1
interoperability rule:

- **Arbitrary peer mesh** and **server-side replication filtering** (v1 =
  tree/constrained DAG with unfiltered replication, §14.1, §14.7).
- **Mandatory end-to-end encryption and global PKI** (v1 = optional
  signatures/enc, metadata-only indexing, §17).
- **The CloudEvents HTTP binary content mode at the bridge** (v1 = the
  structured and batched JSON modes only; a binary-mode request is answered
  `415 unsupported_content_mode`, so a v1.x bridge that adds it stays
  backward-compatible, §15.3).
- **Payload-text indexing in the search projection**. v1: the
  projection indexes envelope metadata only, under every profile, and never
  payload text (§13.2). A future payload-text profile is a v1.x extension that
  defines its own permission matrix (which content types, which profiles); a
  v1 consumer cannot rely on finding an event by its payload, and a v1.x
  broker that adds the profile does not change what a metadata query returns.
- **Three bridge behaviours**. Each has a v1
  interoperability rule (§15.3):
  - *Native → CloudEvents egress projection* (with its `egress_incoherent`
    refusal). v1: a CloudEvents consumer receives only `external.*` events, as
    their stored payload verbatim; native events are read from the native
    envelope.
  - *`on_behalf_of` templates.* v1: `on_behalf_of.id` is the `source` as
    received.
  - *Relative-`source` resolution against a policy base URI.* v1: a relative
    `source` is `400 source_unresolvable`; the adapter mints an absolute
    `source`.
  The fixtures of these behaviours are kept in `conformance/deferred/`.

---

## 21. Conformance

A **conformance role** is a part that an implementation plays in Trenza. A role
is defined by a set of requirement identifiers (§1.3) and by the conformance
fixtures that [`conformance.md`](../conformance.md) selects for it. An
implementation states
which roles it implements in a **conformance claim** (§21.3). Every requirement
identifier belongs to at least one role or is marked role-independent
(§21.4).

The executable fixture plan is [`conformance.md`](../conformance.md). It also
states the reference product's conformance status. The checks of this
specification are described in
[REFERENCE.md §21](../reference/REFERENCE.md).

### 21.1 Roles

| Code | Role | Layer | Includes | Exchanges it supports (§22.1) |
|------|------|-------|----------|-------------------------------|
| `writer` | Standalone event writer | Event-format | — | None |
| `reader` | Standalone event reader | Event-format | — | None |
| `ingress` | Ingress-only producer | Bridge ingress (§15.3) | — | None. It sends CloudEvents to a bridge over the HTTP carriage of §15.3. |
| `producer` | Durable producer | Exchange | — | X1, X2, X3, X4, X7 (outbox replay), X9, X10 |
| `consumer` | Consumer | Exchange | — | X1, X5, X6, X7 (inbound resumption), X8, X9, X10 |
| `broker` | Broker | Exchange | — | Serves X1–X10 |
| `bridge` | Bridge | Exchange | `producer` | The exchanges of `producer`. It serves the bridge ingress of §15.3. |
| `leaf` | Federation leaf | Exchange (federation) | `broker` | X11, which is outside v1 of the bindings (§22.5) |
| `aggregator` | Federation aggregator | Exchange (federation) | `broker` | X11, which is outside v1 of the bindings (§22.5) |

- **Standalone event writer** (`writer`). It writes standalone events (§4.8).
  It needs no broker, no enrollment and no network.
- **Standalone event reader** (`reader`). It checks events from the event bytes
  alone: standalone events, and full events read outside the exchange layer
  (§4.8). It is the minimal conformant role (§21.2).
- **Ingress-only producer** (`ingress`). It is the origin of an external fact:
  it sends CloudEvents to a bridge and holds no outbox (§7.2). Its
  requirements are the source side of the bridge profile (§15.3).
- **Durable producer** (`producer`). It is a client that owns a client store
  and an outbox, and that submits full events to a broker (§7.2, §8).
- **Consumer** (`consumer`). It is a client that receives delivered events,
  acknowledges deliveries, resumes after a gap and queries the search
  projection (§6, §7, §13).
- **Broker** (`broker`). It accepts, persists and delivers events, and keeps
  the stream registry, the host registry and the acceptance index (§9, §10).
- **Bridge** (`bridge`). It is an enrolled `service` principal that admits
  external events from ingress-only producers and commits them as
  `external.*` events (§15.3). A bridge is a durable producer.
- **Federation leaf** (`leaf`) and **federation aggregator** (`aggregator`).
  Each is a broker that replicates retained events across domains (§14). The
  broker-to-broker exchange X11 is outside v1 of the wire bindings (§22.5): two
  brokers federate only through explicit pairing (§14.6). A federation of
  brokers from different implementations is therefore not interoperable in v1.

[TRZ-CNF-001] An implementation that claims a role MUST satisfy every requirement that §21.4
assigns to that role and to every role in its "Includes" column, transitively.
A requirement keeps the strength of its key words: a <!-- not-a-requirement: names key words --> SHOULD or MAY statement
that §21.4 assigns to a role is a recommendation or a permission for that
role. [TRZ-CNF-002] A claim of `bridge` MUST also claim `producer`, and a claim of
`leaf` or `aggregator` MUST also claim `broker`. [TRZ-CNF-003] An implementation that
claims `producer`, `consumer` or `broker` MUST support the exchanges of the
table for that role over the HTTP binding (`TRZ-BIND-001`). [TRZ-CNF-004] An
implementation that claims a role MUST pass every fixture that the table
"Fixtures per role" of [`conformance.md`](../conformance.md) selects for that
role or for a role that it includes. That table selects a fixture for a role
only when the role decides the fixture's expected outcome.
[TRZ-CNF-013] For a claim of `writer`, the fixtures that `TRZ-CNF-004`
requires the claim to pass are its effective selection, and the claim MUST
pass every fixture of it: the table's `writer` row selects a candidate
corpus, and the effective selection is the candidates plus the minimal input
of the procedure `write` of `conformance.md`, after that procedure's namespace
substitution and eligibility filter.
[TRZ-CNF-015] For a claim of `reader`, the fixtures that `TRZ-CNF-004`
requires the claim to pass are its effective reader selection, and the claim
MUST pass every fixture of it: the table's `reader` selection, without the
fixtures whose expected result needs an `es256` verification when the
claim's `algorithms` (`TRZ-CNF-014`) do not include `es256`, and without the
retention fixtures of the procedure `store` of `conformance.md` unless the
claim states `retains: true` (`TRZ-CNF-016`), and without every fixture that
does not apply to the claimed `schema_minor` (procedure `read` and procedure
`store` of `conformance.md`).
[TRZ-CNF-005] A claim MUST cover whole roles: an implementation
MUST NOT claim a part of a role.

[TRZ-CNF-006] A `broker` whose claim states `schema_minor` 2 or higher MUST meet the carrier
rules of the `standalone.event` type (`TRZ-FAM-209`–`TRZ-FAM-233`) as part of
the broker role. A broker whose claim states a lower `schema_minor` refuses a
carrier as §19 states (`TRZ-FAM-012`). The carrier rules are not a separate
role.

### 21.2 The minimal conformant implementation

The standalone event reader is the **minimal conformant implementation**.
Its requirements are rules of the event-format layer,
which a reader checks from the event alone, plus a public key where it checks
a signature (`TRZ-GEN-003`).

[TRZ-CNF-007] An implementation that claims only `reader` MAY omit each of these: every
exchange of §22.1, every wire binding, a network connection, a broker, a
client store, a transport credential, enrollment, a key of its own, the
writing of events, a state store, a rebuild of state, a snapshot, retention,
and a file format or a framing between events (`TRZ-ENV-060`, `TRZ-ENV-061`).
It still satisfies every requirement assigned to `reader`. In particular, it
establishes the verification levels of `TRZ-ENV-054` for the events that it
holds: well-formedness under both rule sets, the signature result where an
event carries `sig`, and gaps and conflicts within the events it holds.

The standalone event writer is the smallest role that creates events. A
writer needs no network and no broker, but it holds a key when it signs.

### 21.3 Conformance claims

[TRZ-CNF-008] A conformance claim MUST state these three facts:

1. **Roles.** The codes of every role that the implementation claims,
   including every role that a claimed role includes (`TRZ-CNF-002`).
2. **Protocol version.** The `schema_major` and the highest `schema_minor`
   that the implementation implements (§19).
3. **Binding.** For `producer`, `consumer`, `broker` and the roles that
   include them: every wire binding that the implementation serves or uses,
   with its generations — at least the HTTP binding with generation `v1` of
   the event path and generation `v1` of the enrollment channel
   (`HTTP-BINDING.md` §3.2, §9.2). For `writer`, `reader` and `ingress`: no
   wire binding.

[TRZ-CNF-009] A claim of `writer` or `reader` MUST state `schema_minor` 2 or higher,
because the standalone rules of §4.8 are part of `schema_minor` 2. [TRZ-CNF-010] A claim of `leaf` or `aggregator` MUST name the replication
carriage that it uses, because v1 of the bindings defines none (§22.5).

[TRZ-CNF-011] An implementation that claims `writer` or `reader` MUST meet the
rules of the `schema_minor` that its claim states (`TRZ-CNF-008`, item 2), and
the catalog of that minor decides the claim. A claim of `schema_minor` 2 meets
the rules of minor 2. A claim of `schema_minor` 3 or higher also meets the
rules that minor 3 adds.
[TRZ-CNF-012] A claim of `writer` MAY state a **writer context**: `namespaces`,
the namespaces of application types that the writer's owner controls
(`TRZ-FAM-181`), and `defines_types`, the type names that the writer's
application defines for its own meaning. The writer context and the writer
verdicts that use it are defined in [`conformance.md`](../conformance.md)
"Writer verdicts".
[TRZ-CNF-014] A claim of `reader` MAY state `algorithms`, the signature
algorithms of §17.2.4 that the reader verifies: a list of distinct values
from the closed set `ed25519`, `es256` that contains `ed25519`. Every list
contains `ed25519`, because every verifier supports it (§17.2.4). A claim
that omits `algorithms` states `["ed25519"]`.
[`conformance.md`](../conformance.md), procedure `read`, defines how a
harness uses the list.
[TRZ-CNF-016] A claim of `reader` MAY state `retains: true`: the reader stores
the events that it reads, and its command returns the stored events on
request. A claim that omits `retains`, or states
`retains: false`, states that the reader stores nothing, as `TRZ-CNF-007`
permits. [`conformance.md`](../conformance.md), procedure `store`, defines
how a harness tests a reader that stores.

A claim is a statement of the implementer. It does not change any protocol
message. This example claim describes a command-line client that sends and
receives events, and also reads standalone events:

```text
Trenza conformance claim
roles:    producer, consumer, reader
protocol: schema_major 1, schema_minor 2
binding:  HTTP binding (event path v1; enrollment channel v1, v1.1)
```

This example claim describes a library that writes standalone events for one
application and declares its writer context:

```text
Trenza conformance claim
roles:         writer
protocol:      schema_major 1, schema_minor 3
binding:       none
namespaces:    com.example.wf
defines_types: com.example.wf:trail.accept
```

### 21.4 Requirement assignment

The table below assigns every requirement identifier to its roles. A row
names single identifiers and ranges. A range `A`–`B` covers every identifier of
one area from `A` to `B`; a retired identifier in a range is ignored. The
Roles column lists role codes, or `role-independent`. The Basis column is
informative.

A **role-independent** requirement binds no single role. It constrains this
specification, the definition of a wire binding, a deployment, or every
conformance claim alike. An implementation still meets a role-independent
requirement where it applies to what the implementation does.

`tools/requirement_ids.py` (`make check-requirements`) enforces the table. Each
tagged identifier is in exactly one row. A range starts and ends at an
identifier that is tagged or retired, so a range never covers an identifier
that is allocated later. A new identifier therefore fails the check until a
row assigns it. The generated index
[`requirements.md`](requirements.md) shows the roles of each identifier and
the number of identifiers per role.

| Identifiers | Roles | Basis |
|-------------|-------|-------|
| `TRZ-GEN-001`–`TRZ-GEN-003` | `role-independent` | The scope of compatibility and the design rules of this specification (§1.2, §2). |
| `TRZ-GEN-004`, `TRZ-GEN-005` | `producer`, `broker` | Only full events cross the exchange layer; a standalone event enters it only as a carrier's payload. |
| `TRZ-IDN-001` | `broker` | The enrolled kind is a broker record. |
| `TRZ-IDN-002` | `writer`, `reader`, `producer`, `consumer` | Several streams per principal. |
| `TRZ-IDN-003`, `TRZ-IDN-004` | `producer` | Delegation and stream metadata of an enrolled producer. |
| `TRZ-IDN-005` | `writer`, `producer`, `broker` | Every party that publishes events. |
| `TRZ-IDN-006` | `broker` | The stream registry. |
| `TRZ-IDN-007`, `TRZ-IDN-008` | `producer`, `broker` | Stream positions and the loss of a client store. |
| `TRZ-IDN-009` | `producer` | A new epoch after a stop. |
| `TRZ-ENV-001` | `producer`, `consumer`, `broker` | Transport compression. |
| `TRZ-ENV-002`, `TRZ-ENV-003` | `reader`, `consumer`, `broker` | Unknown members and the major-version gate on reading. |
| `TRZ-ENV-004`, `TRZ-ENV-005` | `broker` | Admission against the enrolled kind; the local receive sequence. |
| `TRZ-ENV-006` | `writer`, `producer` | A producer sets `subject`. |
| `TRZ-ENV-007` | `producer`, `broker` | Required signatures in the exchange layer. |
| `TRZ-ENV-008` | `broker` | A broker never writes `ext`. |
| `TRZ-ENV-009` | `reader`, `producer`, `broker` | Full-event body rule; §4.8 replaces it for standalone events. |
| `TRZ-ENV-010`, `TRZ-ENV-011` | `writer`, `reader`, `producer`, `broker` | Envelope rules that apply to every event (`TRZ-ENV-021`). |
| `TRZ-ENV-012` | `reader`, `producer`, `broker` | Full-event `context`; §4.8 replaces it for standalone events. |
| `TRZ-ENV-013` | `broker` | The credential's host. |
| `TRZ-ENV-014` | `writer`, `reader`, `producer`, `broker` | Retired top-level names. |
| `TRZ-ENV-015` | `producer`, `broker` | Registered stream metadata. |
| `TRZ-ENV-016` | `writer`, `reader`, `producer`, `broker` | The producer-signed core. |
| `TRZ-ENV-017` | `broker` | A broker never writes `ext`. |
| `TRZ-ENV-018` | `producer`, `broker` | Always-signed control events. |
| `TRZ-ENV-019`, `TRZ-ENV-020` | `broker` | Broker annotations and `broker_sig`. |
| `TRZ-ENV-021`–`TRZ-ENV-030` | `writer`, `reader` | The scope, the members and the body of a standalone event. |
| `TRZ-ENV-031`, `TRZ-ENV-032` | `writer` | What a standalone writer writes. |
| `TRZ-ENV-033`–`TRZ-ENV-035` | `reader` | The two reader rule sets. |
| `TRZ-ENV-036` | `producer`, `broker` | A standalone event is never submitted as itself. |
| `TRZ-ENV-037`, `TRZ-ENV-038` | `writer`, `reader` | The signature of a standalone event. |
| `TRZ-ENV-039` | `reader`, `consumer`, `broker` | Verifying a carried signature. |
| `TRZ-ENV-040` | `reader`, `consumer` | The carrier's `sig` is not the author's. |
| `TRZ-ENV-041`, `TRZ-ENV-042` | `writer`, `reader` | The two `actor.id` forms. |
| `TRZ-ENV-043` | `reader`, `consumer`, `broker` | A key-form id is never dereferenced. |
| `TRZ-ENV-044` | `reader`, `consumer` | Claims that no enrollment backs. |
| `TRZ-ENV-045`, `TRZ-ENV-046` | `writer` | Key-form ids and standalone streams. |
| `TRZ-ENV-047` | `writer`, `reader`, `producer`, `consumer`, `broker` | No party rewrites an earlier event; a case of `TRZ-ENV-073`. |
| `TRZ-ENV-048` | `writer`, `producer` | A standalone `stream_id` never opens a client store. |
| `TRZ-ENV-049` | `producer`, `consumer`, `broker` | Inner positions under carriage. |
| `TRZ-ENV-050` | `producer` | The order of carriers. |
| `TRZ-ENV-051`, `TRZ-ENV-052` | `writer` | Writing a standalone stream in order. |
| `TRZ-ENV-053`–`TRZ-ENV-059` | `reader` | Order, verification levels, gaps and conflicts. |
| `TRZ-ENV-060` | `role-independent` | Constrains the conformance definition of the event-format layer (§21). |
| `TRZ-ENV-061` | `reader` | No file or framing is needed to check an event. |
| `TRZ-ENV-062` | `reader`, `consumer` | Retention is the consumer's. |
| `TRZ-ENV-063` | `writer`, `reader` | No Trenza dependency. |
| `TRZ-ENV-064` | `role-independent` | A claim of `schema_minor` 3 selects the event-identity rules (§4.8). |
| `TRZ-ENV-065`–`TRZ-ENV-072` | `reader` | Event identity, copies, the signature state of an event and duplicates. |
| `TRZ-ENV-073` | `writer`, `reader`, `producer`, `consumer`, `broker` | No party re-emits a used `event_id` or position with a different core. |
| `TRZ-ENV-074`–`TRZ-ENV-077` | `writer` | Retry and repair write the same canonical core. |
| `TRZ-ENV-078` | `role-independent` | A claim of `schema_minor` 3 selects the stream-authority rules (§4.8). |
| `TRZ-ENV-079`–`TRZ-ENV-102` | `reader` | Stream authority, members, dispositions, level (c) over members, `event_id` entries and candidates. |
| `TRZ-ENV-103` | `role-independent` | A claim of `schema_minor` 3 selects the key succession rules (§4.8). |
| `TRZ-ENV-104`–`TRZ-ENV-120` | `reader` | Members, dispositions and candidate walks with succession; the effect, the forms and the step at one position of a key succession; forks. |
| `TRZ-ENV-121`–`TRZ-ENV-129` | `writer` | Writing key successions: one commitment at a time, one succession per key and position, the recovery at a used position and the successor's later positions, and the limits of `TRZ-ENV-045` and `TRZ-ENV-046`. |
| `TRZ-FAM-001` | `role-independent` | How the specification adds types. |
| `TRZ-FAM-002` | `producer`, `broker` | Always-signed control events. |
| `TRZ-FAM-003` | `reader`, `broker`, `bridge` | Lifted fields of `external.*` events. |
| `TRZ-FAM-004` | `reader`, `consumer`, `broker` | Unknown protocol types. |
| `TRZ-FAM-005` | `reader`, `producer`, `broker` | Full-event envelope rule; §4.8 replaces it for standalone events. |
| `TRZ-FAM-006` | `writer`, `reader`, `producer`, `broker` | The ULID grammar. |
| `TRZ-FAM-007`, `TRZ-FAM-008` | `reader`, `producer`, `broker` | Full-event `actor` and `context`; §4.8 replaces them for standalone events. |
| `TRZ-FAM-009`–`TRZ-FAM-011` | `writer`, `reader`, `producer`, `broker` | `on_behalf_of`, the routing matrix and retired names. |
| `TRZ-FAM-012`, `TRZ-FAM-013` | `reader`, `producer`, `broker` | Allowed types per kind and always-signed control events of full events. |
| `TRZ-FAM-014`–`TRZ-FAM-018` | `writer`, `reader`, `producer`, `broker` | Validation rules that apply to every event. |
| `TRZ-FAM-019`–`TRZ-FAM-022` | `reader`, `producer`, `broker` | Full-event `context` schemas; §4.8 replaces them for standalone events. |
| `TRZ-FAM-023` | `writer`, `reader`, `producer`, `broker` | Allowed kinds of format types. |
| `TRZ-FAM-024` | `reader`, `producer`, `broker` | Allowed kinds of exchange-only types. |
| `TRZ-FAM-025`–`TRZ-FAM-029` | `writer`, `reader`, `producer`, `broker` | Allowed kinds of format types (`ack` is exchange-only and cannot occur in a standalone event). |
| `TRZ-FAM-030`, `TRZ-FAM-031` | `reader`, `producer`, `broker` | Allowed kinds of exchange-only types. |
| `TRZ-FAM-032` | `reader`, `broker`, `bridge` | Allowed kinds of `external.*`. |
| `TRZ-FAM-033`–`TRZ-FAM-037` | `writer`, `reader`, `producer`, `broker` | Messaging family (format types). |
| `TRZ-FAM-038`–`TRZ-FAM-052` | `reader`, `producer`, `broker` | Presence and lifecycle family (exchange-only types). |
| `TRZ-FAM-053`–`TRZ-FAM-064` | `writer`, `reader`, `producer`, `broker` | Status and Directives families (format types). |
| `TRZ-FAM-065`–`TRZ-FAM-069` | `reader`, `producer`, `consumer`, `broker` | The `ack` type. |
| `TRZ-FAM-070` | `broker` | A broker attributes its receipts. |
| `TRZ-FAM-071`, `TRZ-FAM-072` | `reader`, `producer`, `consumer`, `broker` | The `ack` type. |
| `TRZ-FAM-073`–`TRZ-FAM-082` | `writer`, `reader`, `producer`, `broker` | Recovery, Tool lifecycle and `runtime.revision` (format types). |
| `TRZ-FAM-083`–`TRZ-FAM-090` | `reader`, `producer`, `broker` | The forms of `identity.revision`. |
| `TRZ-FAM-091` | `broker` | Judging a revision against the pinned key. |
| `TRZ-FAM-092` | `reader`, `producer`, `broker` | The publisher of an enrollment-authority revision. |
| `TRZ-FAM-093`–`TRZ-FAM-098` | `broker` | Judging a revision against the pin history. |
| `TRZ-FAM-099`–`TRZ-FAM-102` | `reader`, `producer`, `broker` | `protocol.revision` and `group.membership` forms. |
| `TRZ-FAM-103` | `producer`, `broker` | The issuer of a membership change. |
| `TRZ-FAM-104` | `broker` | Delivery entitlement of a group. |
| `TRZ-FAM-105` | `broker` | Authority family: the signer's pin and authority. |
| `TRZ-FAM-106` | `reader`, `producer`, `broker` | The content-derived `key_id` of a signature container. |
| `TRZ-FAM-107` | `writer`, `reader`, `producer`, `broker` | The `KeyRecord` profile. |
| `TRZ-FAM-108`, `TRZ-FAM-109` | `reader`, `producer`, `broker` | `enrollment.pending` form. |
| `TRZ-FAM-110` | `broker` | The publisher of `enrollment.pending`. |
| `TRZ-FAM-111`, `TRZ-FAM-112` | `reader`, `producer`, `broker` | `enrollment.decision` form. |
| `TRZ-FAM-113` | `broker` | The issuer of `enrollment.decision`. |
| `TRZ-FAM-114`–`TRZ-FAM-118` | `reader`, `producer`, `broker` | `enrollment.decision` and `authority.attestation` forms. |
| `TRZ-FAM-119` | `broker` | Where an attestation lives. |
| `TRZ-FAM-120` | `reader`, `producer`, `broker` | `authority.attestation` form. |
| `TRZ-FAM-121`, `TRZ-FAM-122` | `broker` | Judging an attestation against pins. |
| `TRZ-FAM-123`–`TRZ-FAM-127` | `reader`, `producer`, `broker` | `principal.grants` form. |
| `TRZ-FAM-128`–`TRZ-FAM-139` | `reader`, `broker`, `bridge` | External family and the stored CloudEvent. |
| `TRZ-FAM-140` | `bridge` | Rules of the bridge profile that a bridge need not enforce. |
| `TRZ-FAM-141`–`TRZ-FAM-165` | `reader`, `broker`, `bridge` | The stored CloudEvent, lift consistency and the bridge-only `context` members. |
| `TRZ-FAM-166`–`TRZ-FAM-175` | `bridge` | The retry identity and the ingress result. |
| `TRZ-FAM-176` | `writer`, `reader`, `producer`, `broker` | `reaction` (a format type). |
| `TRZ-FAM-178` | `broker` | Retention of `external.fact`. |
| `TRZ-FAM-179`–`TRZ-FAM-182` | `writer`, `reader`, `producer`, `broker` | Protocol and application type names. |
| `TRZ-FAM-183`–`TRZ-FAM-186` | `writer`, `producer` | How an application versions its types. |
| `TRZ-FAM-187`, `TRZ-FAM-188` | `writer`, `reader`, `producer`, `broker` | Payload and kinds of an application type. |
| `TRZ-FAM-189` | `reader`, `consumer` | Reading an unknown application type. |
| `TRZ-FAM-190` | `reader`, `consumer`, `broker` | Reading an unknown protocol type. |
| `TRZ-FAM-191` | `writer`, `producer` | The `ext` key convention. |
| `TRZ-FAM-192` | `reader`, `consumer`, `broker` | An `ext` key is never a reason to refuse. |
| `TRZ-FAM-193`, `TRZ-FAM-194` | `writer`, `reader`, `producer`, `broker` | Format types and exchange-only types. |
| `TRZ-FAM-195` | `reader` | A standalone reader reads exchange-only types from a log. |
| `TRZ-FAM-196`–`TRZ-FAM-209` | `writer`, `reader`, `producer`, `broker` | The classification table. |
| `TRZ-FAM-210` | `reader`, `producer`, `broker` | Allowed kinds of the carrier. |
| `TRZ-FAM-211`–`TRZ-FAM-218` | `reader`, `producer`, `consumer`, `broker` | The carrier. |
| `TRZ-FAM-219` | `broker` | A broker never interprets an inner event. |
| `TRZ-FAM-220` | `reader`, `producer`, `consumer`, `broker` | Identity under carriage. |
| `TRZ-FAM-221` | `producer`, `consumer`, `broker` | Every binding carries a carrier unchanged. |
| `TRZ-FAM-222`–`TRZ-FAM-233` | `broker` | Phase B checks of the inner event. |
| `TRZ-FAM-234`, `TRZ-FAM-235` | `writer`, `producer` | A new type name for a changed type, and its version suffix. |
| `TRZ-FAM-236` | `writer`, `reader` | The version suffix and the base name. |
| `TRZ-FAM-237` | `writer` | The version suffix that a writer of minor 3 writes. |
| `TRZ-FAM-238`, `TRZ-FAM-239` | `reader`, `consumer` | A reader relates versions and never refuses a suffix. |
| `TRZ-FAM-240`–`TRZ-FAM-245` | `writer`, `reader`, `producer`, `broker` | The Key family: the payload schema, the classification and the allowed kinds of `key.succession` (a format type). |
| `TRZ-FAM-250` | `producer`, `broker` | The catalog of a directly submitted `key.succession`. |
| `TRZ-FAM-247`, `TRZ-FAM-248` | `broker` | The catalog selector of Phase B row 5, and no broker check of a succession's effect. |
| `TRZ-FAM-249` | `broker` | A carrier minor that the broker does not support. |
| `TRZ-DLV-001`, `TRZ-DLV-002` | `reader`, `producer`, `broker` | The routing matrix of a full event; §4.8 replaces it for standalone events. |
| `TRZ-DLV-003` | `broker` | Host-scoped entitlement. |
| `TRZ-DLV-004` | `bridge` | Routing of an `external.*` event. |
| `TRZ-DLV-005` | `broker` | Per-recipient delivery state. |
| `TRZ-DLV-006` | `producer`, `broker` | One receipt concerns one recipient. |
| `TRZ-DLV-007`, `TRZ-DLV-008` | `broker` | Receipt attribution. |
| `TRZ-DLV-009`, `TRZ-DLV-010` | `producer` | Reading a receipt. |
| `TRZ-ACK-001` | `producer`, `broker` | Distinct ladder states. |
| `TRZ-ACK-002`–`TRZ-ACK-004` | `producer` | Compaction of the outbox. |
| `TRZ-ACK-005` | `bridge` | The bridge commits before it acknowledges a source. |
| `TRZ-PER-001`–`TRZ-PER-003` | `producer` | Local-first writability and commit-before-send. |
| `TRZ-PER-004` | `producer`, `broker` | A duplicate on the wire. |
| `TRZ-PER-005` | `producer` | Loss of a client store. |
| `TRZ-ACC-001`–`TRZ-ACC-004` | `broker` | The phase and the code of a structure error; the order of the checks of Phase B. |
| `TRZ-RPL-001`–`TRZ-RPL-005` | `broker` | The acceptance index and the replay horizon. |
| `TRZ-RPL-006` | `broker` | The identity that an exact replay repeats. |
| `TRZ-PAY-001` | `producer`, `broker` | Content above the inline limit. |
| `TRZ-PAY-002` | `consumer` | The digest of fetched attachment bytes. |
| `TRZ-PAY-003` | `broker` | Attachment expiry. |
| `TRZ-PAY-004` | `producer`, `broker` | Payload coherence at admission. |
| `TRZ-BND-001` | `producer`, `broker` | No silent drop at an outbox or a retention bound. |
| `TRZ-BND-002`, `TRZ-BND-003` | `producer` | Outbox bounds. |
| `TRZ-RET-001`, `TRZ-RET-002` | `broker` | Explicit history expiry and retention overrides. |
| `TRZ-RET-003` | `consumer` | Scanning with cursors. |
| `TRZ-RET-004` | `broker` | `history_expired`. |
| `TRZ-FED-001`–`TRZ-FED-003` | `leaf`, `aggregator` | Federation topology and origin facts. |
| `TRZ-FED-004` | `broker` | The origin broker binds the origin facts. |
| `TRZ-FED-005`, `TRZ-FED-006` | `aggregator` | Sourcing and loop prevention. |
| `TRZ-FED-007`, `TRZ-FED-008` | `producer` | Enqueueing without a broker; replication before compaction. |
| `TRZ-BRG-001`, `TRZ-BRG-002` | `bridge` | Bridge self-consistency. |
| `TRZ-BRG-003` | `ingress`, `bridge` | The CloudEvents attribute model. |
| `TRZ-BRG-004` | `bridge` | What a bridge does not require of a source. |
| `TRZ-BRG-005` | `ingress`, `bridge` | Content modes. |
| `TRZ-BRG-006`, `TRZ-BRG-007` | `ingress` | A source sends a complete CloudEvent with an absolute `source`. |
| `TRZ-BRG-008`–`TRZ-BRG-010` | `bridge` | Matching a `source`. |
| `TRZ-BRG-011`–`TRZ-BRG-017` | `ingress`, `bridge` | Validity of a CloudEvent. |
| `TRZ-BRG-018`, `TRZ-BRG-019` | `bridge` | Bridge-profile narrowings. |
| `TRZ-BRG-020`–`TRZ-BRG-023` | `ingress`, `bridge` | `data`, `data_base64` and the per-policy bounds. |
| `TRZ-BRG-024`–`TRZ-BRG-029` | `bridge` | Policy bounds, null attributes and the wrap. |
| `TRZ-BRG-030`, `TRZ-BRG-031` | `ingress`, `bridge` | `source`, `id` and `specversion`. |
| `TRZ-BRG-032` | `reader`, `broker`, `bridge` | Lift consistency on every `external.*` event. |
| `TRZ-BRG-033`–`TRZ-BRG-036` | `bridge` | The mapping horizon, retries and the result code. |
| `TRZ-SEC-001`–`TRZ-SEC-003` | `producer`, `broker` | Signatures and `identity.revision`. |
| `TRZ-SEC-004`–`TRZ-SEC-007` | `broker` | Credential binding, the fence and stale domains. |
| `TRZ-SEC-008` | `producer`, `consumer`, `broker` | The attestation digest. |
| `TRZ-SEC-009` | `producer`, `consumer` | The enrolling client's relational checks. |
| `TRZ-SEC-010` | `producer`, `consumer`, `broker` | Chain completeness. |
| `TRZ-SEC-011`–`TRZ-SEC-014` | `producer`, `consumer` | The enrolling client's anchor, TLS and host claim. |
| `TRZ-SEC-015`, `TRZ-SEC-016` | `broker` | The check order and the token audience. |
| `TRZ-SEC-017` | `producer`, `consumer`, `broker` | Credential re-issuance. |
| `TRZ-SEC-018` | `producer`, `broker` | A publish in flight when a store is lost. |
| `TRZ-SEC-019`, `TRZ-SEC-020` | `broker` | Authority judged at an instant; authority-driven retirement. |
| `TRZ-SEC-021` | `producer`, `broker` | A self-authority revision. |
| `TRZ-SEC-022` | `broker` | An algorithm that a domain does not verify. |
| `TRZ-SEC-023` | `writer`, `producer`, `broker` | No published secret. |
| `TRZ-SEC-024` | `producer`, `consumer`, `broker` | The default of network discovery. |
| `TRZ-VER-001`, `TRZ-VER-002` | `reader`, `consumer`, `broker` | Major and minor versions on reading. |
| `TRZ-VER-004`–`TRZ-VER-010` | `producer` | The first submission of a carrier goes only to a broker that supports its minor; when the client gets the list again; the submission record. |
| `TRZ-BIND-001` | `producer`, `consumer`, `broker` | The mandatory HTTP binding. |
| `TRZ-BIND-002` | `broker` | Additional bindings. |
| `TRZ-BIND-003`, `TRZ-BIND-004` | `role-independent` | The definition of a binding (§22.2, BR1); HTTP-BINDING.md §10 states how the HTTP binding meets BR1–BR10. |
| `TRZ-BIND-005`–`TRZ-BIND-007` | `broker` | Durable responses and typed refusals. |
| `TRZ-BIND-008` | `producer`, `consumer` | A client dispatches on the code. |
| `TRZ-BIND-009` | `role-independent` | The definition of a binding (BR4). |
| `TRZ-BIND-010` | `broker` | Judging above the inline limit. |
| `TRZ-BIND-011` | `role-independent` | The definition of a binding (BR4). |
| `TRZ-BIND-012` | `broker` | The transport ceiling. |
| `TRZ-BIND-013` | `role-independent` | The definition of a binding (BR5). |
| `TRZ-BIND-014`, `TRZ-BIND-015` | `producer` | Submissions in flight. |
| `TRZ-BIND-016` | `role-independent` | The definition of a binding (BR5). |
| `TRZ-BIND-017` | `producer`, `consumer` | Credential carriage. |
| `TRZ-BIND-018`–`TRZ-BIND-020` | `broker` | Credential identification and no session state. |
| `TRZ-BIND-021`–`TRZ-BIND-023` | `role-independent` | The definition of a binding (BR7, BR8). |
| `TRZ-BIND-024` | `producer`, `consumer` | Recovering a lost response. |
| `TRZ-BIND-025`–`TRZ-BIND-028` | `role-independent` | The definition of a binding (BR8–BR10). |
| `TRZ-BIND-029` | `producer` | A transient refusal is not an outcome. |
| `TRZ-BIND-030` | `role-independent` | The definition of a binding (BR6). |
| `TRZ-HTTP-001`–`TRZ-HTTP-004` | `producer`, `consumer`, `broker` | HTTP versions and TLS. |
| `TRZ-HTTP-005` | `producer`, `consumer` | No credential in cleartext. |
| `TRZ-HTTP-006` | `broker` | The discovery document. |
| `TRZ-HTTP-007`, `TRZ-HTTP-008` | `producer`, `consumer` | Using the discovery document. |
| `TRZ-HTTP-009`–`TRZ-HTTP-013` | `broker` | Discovery members and generations. |
| `TRZ-HTTP-014` | `producer`, `consumer` | Generation fallback. |
| `TRZ-HTTP-015`, `TRZ-HTTP-016` | `broker` | Status codes for methods and resources. |
| `TRZ-HTTP-017` | `producer`, `consumer` | The `Authorization` header. |
| `TRZ-HTTP-018` | `producer`, `consumer`, `broker` | No credential in a URL or a cookie. |
| `TRZ-HTTP-019`–`TRZ-HTTP-024` | `broker` | Resolving the credential and the fence. |
| `TRZ-HTTP-025` | `producer`, `consumer`, `broker` | No cookies. |
| `TRZ-HTTP-026` | `producer`, `consumer` | Connection reuse. |
| `TRZ-HTTP-027` | `producer`, `consumer`, `broker` | JSON bodies. |
| `TRZ-HTTP-028` | `broker` | `Cache-Control`. |
| `TRZ-HTTP-029` | `producer`, `consumer`, `broker` | Unknown members of a binding message. |
| `TRZ-HTTP-030` | `producer`, `consumer` | A client dispatches on `error`. |
| `TRZ-HTTP-031`–`TRZ-HTTP-034` | `broker` | Status codes and the check order. |
| `TRZ-HTTP-035`, `TRZ-HTTP-036` | `producer` | Submitting an event. |
| `TRZ-HTTP-037` | `broker` | Accepted media types. |
| `TRZ-HTTP-038` | `producer` | Compressing a submission. |
| `TRZ-HTTP-039`–`TRZ-HTTP-047` | `broker` | Judging and answering a submission. |
| `TRZ-HTTP-048`–`TRZ-HTTP-055` | `producer` | Outcomes, submissions in flight and lost responses. |
| `TRZ-HTTP-056`–`TRZ-HTTP-058` | `broker` | The stream-registry read. |
| `TRZ-HTTP-059` | `producer`, `consumer`, `broker` | No credential in a log. |
| `TRZ-HTTP-060` | `broker` | Cross-origin requests. |
| `TRZ-HTTP-061` | `producer`, `consumer`, `broker` | The local enrollment channel. |
| `TRZ-HTTP-062` | `broker` | No loopback TCP for the enrollment channel. |
| `TRZ-HTTP-063` | `producer`, `consumer`, `broker` | Off-host TLS for the enrollment channel. |
| `TRZ-HTTP-064`–`TRZ-HTTP-067` | `broker` | TLS pass-through and the broker certificate. |
| `TRZ-HTTP-068`, `TRZ-HTTP-069` | `producer`, `consumer` | The client's view of the certificate. |
| `TRZ-HTTP-070` | `broker` | Nonces bound to a connection. |
| `TRZ-HTTP-071`, `TRZ-HTTP-072` | `producer`, `consumer` | One exchange on one connection. |
| `TRZ-HTTP-073` | `broker` | Idle enrollment connections. |
| `TRZ-HTTP-074` | `producer`, `consumer` | A fresh preflight per connection. |
| `TRZ-HTTP-075` | `producer`, `consumer`, `broker` | Enrollment paths. |
| `TRZ-HTTP-076`–`TRZ-HTTP-081` | `broker` | Enrollment generations. |
| `TRZ-HTTP-082` | `producer`, `consumer` | Enrollment request bodies. |
| `TRZ-HTTP-083` | `broker` | Enrollment response bodies. |
| `TRZ-HTTP-084` | `producer`, `consumer`, `broker` | Closed enrollment messages. |
| `TRZ-HTTP-085`–`TRZ-HTTP-087` | `broker` | Enrollment response headers and media types. |
| `TRZ-HTTP-088`, `TRZ-HTTP-089` | `producer`, `consumer` | The pre-enrollment credential and the secret-free preflight. |
| `TRZ-HTTP-090` | `broker` | An unresolvable pre-enrollment credential. |
| `TRZ-HTTP-091` | `producer`, `consumer` | No pre-enrollment credential in a URL or a cookie. |
| `TRZ-HTTP-092`–`TRZ-HTTP-095` | `broker` | Enrollment refusals, polls and the check order. |
| `TRZ-HTTP-096`–`TRZ-HTTP-103` | `producer`, `consumer` | Recovering a lost enrollment response. |
| `TRZ-HTTP-104`–`TRZ-HTTP-109` | `broker` | Delivery and query resources. |
| `TRZ-HTTP-111`, `TRZ-HTTP-112` | `broker` | Answering a fetch. |
| `TRZ-HTTP-113` | `consumer` | Fetches in flight. |
| `TRZ-HTTP-114`–`TRZ-HTTP-122` | `broker` | Fetch resolution, selection and acknowledgement. |
| `TRZ-HTTP-123` | `consumer` | Recovering a lost fetch response. |
| `TRZ-HTTP-124` | `broker` | Answering a repeated fetch. |
| `TRZ-HTTP-125`–`TRZ-HTTP-127` | `consumer` | A new fetch identifier, a repeated acknowledgement and query requests. |
| `TRZ-HTTP-128`–`TRZ-HTTP-133` | `broker` | Answering a query. |
| `TRZ-HTTP-134` | `consumer` | A gap from `history_expired`. |
| `TRZ-HTTP-135` | `broker` | A replayed fetch writes nothing. |
| `TRZ-HTTP-136` | `consumer` | Cursors are opaque. |
| `TRZ-HTTP-137` | `broker` | No silent skip. |
| `TRZ-HTTP-138`, `TRZ-HTTP-139`, `TRZ-HTTP-151` | `broker` | The supported minors in the discovery document. |
| `TRZ-HTTP-140`–`TRZ-HTTP-143` | `producer`, `consumer` | The endpoint that receives a credential. |
| `TRZ-HTTP-144` | `broker` | The octets that identify a document without a core digest. |
| `TRZ-HTTP-145` | `consumer` | Fetch identifiers. |
| `TRZ-HTTP-146` | `broker` | A transient refusal on the enrollment channel. |
| `TRZ-HTTP-147`–`TRZ-HTTP-150` | `producer`, `consumer` | The client after a transient refusal or a lost re-issuance result. |
| `TRZ-HTTP-152` | `broker` | The conditional members of the error body. |
| `TRZ-HTTP-153` | `producer`, `consumer` | No stored discovery document. |
| `TRZ-CNF-001` | `role-independent` | Every conformance claim (§21.1). |
| `TRZ-CNF-002` | `bridge`, `leaf`, `aggregator` | The roles that these roles include. |
| `TRZ-CNF-003` | `producer`, `consumer`, `broker` | The exchanges of a role over the HTTP binding. |
| `TRZ-CNF-004`, `TRZ-CNF-005` | `role-independent` | Every conformance claim (§21.1). |
| `TRZ-CNF-006` | `broker` | Carrier rules within the broker role. |
| `TRZ-CNF-007` | `reader` | What the minimal implementation omits. |
| `TRZ-CNF-008` | `role-independent` | Every conformance claim (§21.3). |
| `TRZ-CNF-009` | `writer`, `reader` | The version of a format-role claim. |
| `TRZ-CNF-010` | `leaf`, `aggregator` | The replication carriage of a federation claim. |
| `TRZ-CNF-011` | `writer`, `reader` | The rules and the catalog that the minor of a format-role claim selects. |
| `TRZ-CNF-012` | `writer` | The writer context of a writer claim. |
| `TRZ-CNF-013` | `writer` | The effective fixture selection of a writer claim. |
| `TRZ-CNF-014` | `reader` | The signature algorithms of a reader claim. |
| `TRZ-CNF-015` | `reader` | The effective fixture selection of a reader claim. |
| `TRZ-CNF-016` | `reader` | A reader claim that stores the events it reads. |

---

## 22. Wire bindings

A **wire binding** carries the client-to-broker exchanges of this protocol over
a transport. This section lists those exchanges, names the **mandatory
binding**, and states the requirements that every binding meets. A binding changes no
event semantics: §4–§19 apply unchanged over every binding.

### 22.1 Exchanges

| # | Exchange | Protocol | In v1 of the bindings |
|---|---|---|---|
| X1 | Authentication and credential carriage: every request carries the transport credential, and the broker resolves it to `(actor_id, host_id, credential_id)` and applies the transport fence. There is no session establishment on the event path. | §3.4, §17.2 | Yes |
| X2 | Event submission and its acknowledgement: one envelope in, one outcome out — a durable acceptance (`persisted_local`, with `origin_seq` and `broker_time`), an exact replay, or a typed refusal that names its phase. | §4.2, §7, §9, §10, §11.1 | Yes |
| X3 | Stream registration: the first `stream.start` of a stream, carried by X2. | §3.3 | Yes |
| X4 | Stream-registry read: the authenticated, write-free read that a client uses after the loss of its client store or after `stream_key_conflict`. | §3.3, §8.2 | Yes |
| X5 | Delivery: a receiver fetches the events it is entitled to, per scope, with per-recipient state. | §6.1–§6.3, §7 | Yes |
| X6 | Delivery acknowledgement: `processed`, `nak` or `term` for one delivery attempt. | §6.2, §7 | Yes |
| X7 | Replay and resumption: outbox replay is X2 repeated; inbound resumption uses cursors, gap detection and the `history_expired` signal. | §8.2, §10, §13.3 | Yes |
| X8 | Query: a metadata query over the search projection, with opaque cursors and paging. | §13.2–§13.4 | Yes |
| X9 | The enrollment channel, on the path generations `/enroll/v1` and `/enroll/v1.1`. | §17.2.1, §17.2.2, §19 | Yes |
| X10 | Authority artifacts: attestations, attestation status and the root chain, carried in the messages of X9. | §17.2.3 | Yes |
| X11 | Broker-to-broker replication. | §14 | No (§22.5) |
| X12 | Attachment byte transfer. | §11.2 | No (§22.5) |

The bridge ingress of §15.3 is a source-to-bridge exchange, not a
client-to-broker exchange. §15.3 defines its HTTP carriage, and this section
does not change it.

### 22.2 The mandatory binding

The mandatory binding is the **HTTP binding**,
[`HTTP-BINDING.md`](HTTP-BINDING.md). [TRZ-BIND-001] Every broker that serves a
client-facing role and every client MUST implement the HTTP binding, so that any
client and any broker share at least one transport. [TRZ-BIND-002] A broker MAY
serve additional bindings. [TRZ-BIND-003] Every binding — the HTTP binding and
every additional binding — MUST meet the requirements of §22.3 and MUST carry
the refusal codes of §22.4. The reference product's additional binding is
described in [REFERENCE.md §3.5, §9.2 and §17.6](../reference/REFERENCE.md).

**Why HTTP.** The enrollment channel and the bridge ingress already use HTTP. Each request carries its credential, so the
broker can apply the transport fence to each request. HTTP passes common proxies and is in the standard library of most
languages. The alternatives have these limits for this protocol:

- WebSocket authenticates at the upgrade and not for each message, and the browser API cannot set an `Authorization`
  header.
- gRPC needs HTTP/2 with trailers from end to end and has no native browser support.
- MQTT authenticates a connection and not each message.
- NATS does not show the publisher to a subscriber, and enrollment cannot run on it. It would also make the substrate of
  one product a part of the protocol.

**Why a long poll and not a stream.** A fetch has one recovery rule: an endpoint that lost a response repeats the
fetch with the same `fetch_id` and gets the recorded events again, in the same order. This holds while the identifier passes
the expiry check of HTTP-BINDING.md §8.2 (rule 1) and its fetch record still answers it (rule 2). In every other
case, a used `fetch_id` gets a typed refusal and never a different batch. A one-way stream (for example
Server-Sent Events) needs a second recovery rule for a lost stream position, still needs requests for the
acknowledgements, and some proxies buffer it. A long poll answers as soon as an event is available, so it does not add the
delay of a fixed poll interval.

### 22.3 Binding requirements

The requirements BR1–BR10 bind every binding. HTTP-BINDING.md §10 states how
the HTTP binding meets each of them.

- **BR1 Request/response correlation.** [TRZ-BIND-004] A binding MUST let the broker
  send exactly one response to every client request that it receives, and MUST
  let the client tell which request a response answers.
- **BR2 Acknowledgement return.** [TRZ-BIND-005] A broker MUST send the response to a
  submission only after the outcome that the response reports is durable (§9).
  [TRZ-BIND-006] A response MUST NOT report `persisted_local` before the log has
  durably accepted the event, and MUST NOT report a provisional outcome.
- **BR3 Error-code mapping.** [TRZ-BIND-007] Every refusal MUST carry its typed code —
  the code that this document or [`event-schemas.md`](../event-schemas.md)
  names, or the code of §22.4 — and the phase where §9 places the refusal.
  [TRZ-BIND-008] A client MUST dispatch on the typed code. A binding-level signal
  only classifies the code as malformed, unauthenticated, refused by the fence
  or by authorization, conflict, expired, too large, or transient.
- **BR4 Size limits.** [TRZ-BIND-009] A binding MUST carry a submission up to the
  inline limit of §11.1 intact. [TRZ-BIND-010] A broker MUST judge a submission
  above the inline limit that it reads in Phase B, like any other content
  check (§9). The Phase A rules thus apply to it first, and `TRZ-ACC-004` gives the
  position of this check in Phase B. [TRZ-BIND-011] A binding MAY set a transport ceiling above the
  inline limit. [TRZ-BIND-012] A broker MUST refuse a request above the transport
  ceiling without reading it beyond the ceiling, and MUST record nothing for it
  (`request_too_large`).
- **BR5 Ordering.** [TRZ-BIND-013] A binding MUST NOT reorder the requests of one
  stream. [TRZ-BIND-014] A client MUST NOT have more than one submission of one
  stream in flight. A submission is in flight until the client receives its
  outcome. [TRZ-BIND-015] A client MAY have submissions of different streams in
  flight at the same time. [TRZ-BIND-016] A binding MUST return delivered events
  in the order that §6.3 and its delivery exchange define.
- **BR6 Authentication carriage.** [TRZ-BIND-017] Every request on the event path MUST
  carry the transport credential. [TRZ-BIND-018] The broker MUST identify the
  credential — not only the principal — on every request, so that the transport
  fence of §17.2 is a per-request predicate. [TRZ-BIND-019] The broker MUST NOT
  derive `actor.id` or `host_id` from the envelope. [TRZ-BIND-030] A binding MUST
  define how a client establishes, before it sends the transport credential to an
  endpoint on its own host or off-host, that the endpoint belongs to the broker
  that issued the credential.
- **BR7 Connection-bound session state.** [TRZ-BIND-020] The event path MUST NOT hold
  session state: a broker MUST NOT require a request on the event path to
  follow a login, a session token or another request. [TRZ-BIND-021] On the
  enrollment channel, a binding MUST bind each `nonce_b` and the off-host
  preflight to one connection that the broker can identify (§17.2.1).
  [TRZ-BIND-022] Off-host, that connection MUST be TLS that ends at the broker, with
  the attested `broker_key` as the server key.
- **BR8 Reconnection and lost responses.** [TRZ-BIND-023] A binding MUST NOT add
  resumption state of its own: it carries the recovery rules of this protocol
  unchanged. [TRZ-BIND-024] On the event path, a client MUST recover a lost
  response by repeating the identical request, on the same connection or on a
  new one. Every effectful event-path request is idempotent by a protocol
  identity: a submission by its `event_id` and producer key (§10), a delivery
  fetch by its client-minted fetch identifier, and a delivery acknowledgement by
  its per-attempt delivery token (§6.2, §7).
  [TRZ-BIND-025] On the enrollment channel, a binding MUST preserve the single-use
  and session-binding rules of §17.2.1 and the recovery continuations of
  §17.2.1–§17.2.2, which are:
  - a client never re-sends a spent nonce to recover a result, except the
    identical `CredentialProof` retry that §17.2.2 defines;
  - a lost `EnrollResult` is recovered on a new connection — with a fresh
    preflight off-host — through an `EnrollStatus` exchange with a fresh status
    nonce for the original `enrollment_id`; the client does not start a new
    enrollment, which could find its token already consumed;
  - a lost `EnrollStatusResponse` is recovered by a new status exchange;
  - a lost `CredentialResult` is recovered by the identical `CredentialProof`
    retry, on the connection that its `nonce_b` was issued on and before the
    challenge's `expires_at`, or by a new re-issuance; after that connection is lost, the client runs a
    new re-issuance with fresh nonces, which supersedes the credential that the
    lost result carried.
- **BR9 Version negotiation.** [TRZ-BIND-026] A binding MUST be versioned
  independently of `schema_major` and `schema_minor` (§19). [TRZ-BIND-027] A
  binding MUST let a client detect which versions of it a broker serves, and
  MUST define the refusal that a broker gives for a version it does not serve.
- **BR10 Flow control.** [TRZ-BIND-028] A binding MUST let a broker refuse work that
  it cannot take, without losing anything, with a transient refusal that tells
  the client when to retry. [TRZ-BIND-029] A client MUST NOT treat a transient
  refusal as a final outcome: the entry stays `queued_client` (§12.2).

### 22.4 Refusal codes of the bindings

§9 states some refusals without a code. The delivery and query exchanges
(X5–X8) have refusals that §6, §7 and §13 state without a code. Every binding
carries them with the codes below, so that a client can dispatch on them (BR3). Every other refusal
keeps the code that §4, §9, §17.2 or [`event-schemas.md`](../event-schemas.md)
names.

| Code | Refusal | Phase |
|---|---|---|
| `unauthenticated` | The request carries no transport credential, or one that the broker cannot resolve. | A |
| `envelope_unparseable` | The submission is not an envelope that the broker can parse, or a binding member of it is missing, repeated, without its form (§9) or outside the closed JSON domain (`TRZ-ACC-001`). Not used when `unsupported_schema_major` applies. | A |
| `unsupported_schema_major` | The candidate's `schema_major` is valid and higher than the broker implements (`TRZ-ACC-002`, §19). The broker decides this before it judges any other member. | A |
| `envelope_invalid` | A bound candidate breaks a structure rule of the envelope for which this specification states no other code (§9, `TRZ-ACC-003`). | B |
| `delegation_not_granted` | The `on_behalf_of` of a bound candidate has its closed form, and the enrollment of the producer does not grant its kind (§3.1). | B |
| `stream_unregistered` | A candidate other than `stream.start` names a stream that is not registered to the principal. | A |
| `epoch_stale` | The candidate's `stream_epoch` is below the registered epoch, or a `stream.start` opens the registered epoch again (§3.3). | A |
| `epoch_gap` | The candidate's position is a step to a higher epoch other than `(last_epoch + 1, 1)` (§3.3). | A |
| `seq_stale` | Within the registered epoch, the candidate's `producer_seq` is at most the registered `last_seq`, and its `event_id` is not in the acceptance index. | A |
| `seq_gap` | Within the registered epoch, the candidate's `producer_seq` is above `last_seq + 1`. | A |
| `event_id_reuse` | The acceptance index holds the candidate's `event_id` with a different producer key or a different submission identity, and the candidate passed the checks that come before the lookup (§10.3). | A |
| `request_too_large` | The request is above the binding's transport ceiling (BR4). It is not read and is judged in no phase. | — |
| `temporarily_unavailable` | The broker cannot judge the candidate now — its fence recovery is pending, or its rebuild barrier has not finished (§9). On the enrollment channel: the broker cannot take the message now. The refusal is transient and records nothing. | B on a submission |
| `request_invalid` | A delivery, acknowledgement or query request lacks a required member, or carries a member of the wrong type or out of its range. | — |
| `fetch_expired` | A delivery fetch names a fetch identifier that is malformed, too old or too far ahead of the broker's clock ([HTTP-BINDING.md §8.2](HTTP-BINDING.md), rule 1), or a used one whose fetch record no longer answers it (rule 2). It is never treated as a new fetch. | — |
| `fetch_endpoint_mismatch` | A delivery fetch names a fetch identifier that another credential used. | — |
| `stale_delivery` | A delivery acknowledgement names no current attempt of the credential: the token is superseded, the attempt is not held by this credential, or the recipient has no such delivery row. For a terminal row, the acknowledgement is a replay and not stale ([HTTP-BINDING.md §8.3](HTTP-BINDING.md)). | — |

### 22.5 What v1 of the bindings does not carry

- **Broker-to-broker replication (X11).** Federation peers pair explicitly and
  pin each other's authority (§14.6, §17.2.3). A federation of brokers from
  different implementations is therefore not interoperable in v1. As a
  consequence, `replicated_upstream` (§7) is not observable over a v1 binding.
- **Attachment byte transfer (X12).** A `locator` stays an opaque URI (§11.2).
  A consumer that cannot fetch the bytes gets `attachment_unavailable`.

---

## Appendix A. Document map

| Deliverable | Path |
|-------------|------|
| Document index (entrypoint for `docs/`) | `docs/README.md` |
| The protocol (this document) | `docs/protocol/PROTOCOL.md` |
| The mandatory wire binding (HTTP, §22) | `docs/protocol/HTTP-BINDING.md` |
| Requirement identifier index (generated from the tags, §1.3) | `docs/protocol/requirements.md` |
| The reference implementation (substrate bindings) | `docs/reference/REFERENCE.md` |
| Pointer stub kept for inbound links | `docs/SPECS.md` |
| Per-type event schemas | `docs/event-schemas.md` |
| Formal models (protocol) | `specs/{Acknowledgement,OutboxReplay,FederationReplication,Ingress}.tla` + `.cfg` |
| Formal models (reference bindings) | `specs/{DeliveryResponder,OutboxDrainer}.tla` + `.cfg` |
| Model prose (paired) | `docs/models/*.md` |
| Model prose index (one row per pair) | `docs/models/README.md` |
| Conformance plan + fixtures | `docs/conformance.md`, `conformance/fixtures/*.json`; deferred (v1.x) set `conformance/deferred/*.json` |
| Requirement-identifier linter and index generator | `tools/requirement_ids.py` |
| Dependency policy | `docs/dependency-policy.md` |
| License / notices | `LICENSE`, `NOTICE`, `THIRD_PARTY_NOTICES.md` |

---

## Appendix B. Examples of standalone events

### B.1 A minimal signed event

The signatures in this appendix are real. They use the public test seeds of
[`tools/signature_vectors.py`](../../tools/signature_vectors.py).

The smallest valid event has the five required members. This one adds a body
and a signature:

```json
{
  "schema": "trenza.event",
  "schema_major": 1,
  "event_id": "01JB0Q6V7M3K8T2R5X9C4N1PZD",
  "type": "message",
  "actor": { "id": "key:ed25519:TLWr9q15-_WrvMr8wmnYXNJlHtS4hbWGnyQa7fCluik" },
  "content_type": "text/plain",
  "payload": "Nightly backup finished.",
  "sig": {
    "alg": "ed25519",
    "key_id": "bmOk-cTEB4WF3kFu_uLTFSWzSwUQeBpsdB9Pt821WiU",
    "value": "C57OpJbZwZSjv_OhzFgeUe552jGtoFNotdJEvTpuLzyKOjLuNkSetk1JAB-xWUjy54oK-1YZLrfvCp6bu3XbDQ"
  }
}
```

Its signed core is the event without `sig`, in JCS form:

```text
{"actor":{"id":"key:ed25519:TLWr9q15-_WrvMr8wmnYXNJlHtS4hbWGnyQa7fCluik"},"content_type":"text/plain","event_id":"01JB0Q6V7M3K8T2R5X9C4N1PZD","payload":"Nightly backup finished.","schema":"trenza.event","schema_major":1,"type":"message"}
```

A reader assumes `schema_minor = 0`, no position, no time, no addressee and no
context. It verifies `sig` with the key in `actor.id`: no lookup is needed.

### B.2 The same event in a carrier

The event of B.1 enters the exchange layer
carried by an enrolled `service` principal, unchanged inside `payload`:

```json
{
  "event_id": "01JB0S5D7F9G1H3J5K7M9N1P3Q",
  "schema": "trenza.event",
  "schema_major": 1,
  "schema_minor": 2,
  "type": "standalone.event",
  "actor": { "kind": "service", "id": "01JB0S0A2B4C6D8E0F2G4H6J8K" },
  "stream_id": "01JB0S0M3N5P7Q9R1S3T5V7W9X",
  "stream_epoch": 1,
  "producer_seq": 12,
  "producer_time": "2026-12-02T21:20:00.000Z",
  "routing": { "scope": "group", "target": { "kind": "group", "id": "ops" } },
  "content_type": "application/json",
  "payload": {
    "schema": "trenza.event",
    "schema_major": 1,
    "event_id": "01JB0Q6V7M3K8T2R5X9C4N1PZD",
    "type": "message",
    "actor": { "id": "key:ed25519:TLWr9q15-_WrvMr8wmnYXNJlHtS4hbWGnyQa7fCluik" },
    "content_type": "text/plain",
    "payload": "Nightly backup finished.",
    "sig": {
      "alg": "ed25519",
      "key_id": "bmOk-cTEB4WF3kFu_uLTFSWzSwUQeBpsdB9Pt821WiU",
      "value": "C57OpJbZwZSjv_OhzFgeUe552jGtoFNotdJEvTpuLzyKOjLuNkSetk1JAB-xWUjy54oK-1YZLrfvCp6bu3XbDQ"
    }
  },
  "context": { "host_id": "01JB0S0B1C3D5E7F9G1H3J5K7M", "service": "backup-relay" },
  "sig": {
    "alg": "ed25519",
    "key_id": "LJ0pIn5bzfOLglrVxw92R4sCFN5PjOW_IDU2_7PFhGI",
    "value": "KWX-_qZ6o6VuQ9Pa0_cxYbAQxNBEUbD-SA5GwkqOKk729WFr2DDABZXgdfbyt4ycTrR76Qpgpvje3ut8Lp0sDA"
  }
}
```

The inner `sig.value` is byte-identical to B.1 and verifies against the
same signed core. The outer `sig` verifies the carrier's core with the
carrier's pinned key. After acceptance, the broker appends `origin_seq`,
`broker_time` and the other annotations to the carrier; neither signature
changes.

### B.3 An event of a workflow application

A workflow application records that a step of a workflow run was accepted. The type is an
application type in the application's namespace. The event has a position in the application's
journal stream, and `correlation_id` groups the events of one run:

```json
{
  "schema": "trenza.event",
  "schema_major": 1,
  "event_id": "01JB0R2C8N5V7W1X3Y6Z9A4B5D",
  "type": "com.example.wf:step.accepted",
  "actor": { "id": "key:ed25519:TLWr9q15-_WrvMr8wmnYXNJlHtS4hbWGnyQa7fCluik" },
  "stream_id": "01JB0R0J4K6M8N0P2Q4R6S8T9V",
  "producer_seq": 7,
  "producer_time": "2026-12-02T21:14:03.250Z",
  "correlation_id": "01JB0R0F1G3H5J7K9M1N3P5Q7R",
  "payload": { "workflow": "release", "step": "build", "outcome": "succeeded", "attempt": 1 },
  "sig": {
    "alg": "ed25519",
    "key_id": "bmOk-cTEB4WF3kFu_uLTFSWzSwUQeBpsdB9Pt821WiU",
    "value": "gvNtFYTEkGJCLRgTGrytodFpdUslRHDqkcuUyiXBlYDKNmQjGDfmZZxfymvAXtAWfSl_fkg9l89mRIX3dr1jBA"
  }
}
```

`content_type` is absent, so it is `application/json`, and the payload is a
JSON object. The application derives the state of the run from such events. How it does
that is its own design, not this specification's.

**What a reader does that does not know the application type.**

A conformant standalone reader that has never heard of the application:

1. Checks the envelope: the five required members are present; `stream_id`
   and `producer_seq` come as a pair; `stream_epoch` is absent, so it is `1`;
   the event is in the closed JSON domain. The event is well-formed under the
   standalone rules.
2. Verifies `sig` with the key embedded in `actor.id`. It is valid.
3. Sees a `:` in `type`. The type is an application type it does not know. It
   does not refuse the event and does not interpret the payload.
4. Can still report: "actor `key:ed25519:TLWr…` wrote event 7 of stream
   `01JB0R0J…` at 21:14:03Z, type `com.example.wf:step.accepted`, run
   `01JB0R0F…`", and can check that position 7 has no gap or conflict against
   the events it holds.
5. Preserves the event, with its `sig`, if it stores or forwards it. The member
   order and the whitespace of the JSON can change; the canonical core (§4.1)
   does not. A later reader that knows the application gets the same event, and
   its signature still verifies.

### B.4 A stream that continues across the loss of its key

A, B and X are three signers. A and B use `ed25519`, X uses `es256`. The events set `schema_minor` to 3, the minor that
adds the type. A standalone event may also omit it.

**Position 1: A commits to B at the opening.**

```json
{
  "schema": "trenza.event", "schema_major": 1, "schema_minor": 3,
  "event_id": "01JB1A1C0M1T2Q3R4S5T6V7W8X",
  "type": "key.succession",
  "actor": { "id": "key:ed25519:TLWr9q15-_WrvMr8wmnYXNJlHtS4hbWGnyQa7fCluik" },
  "stream_id": "01JB1A0S7T9V1W3X5Y7Z9A1B3C", "producer_seq": 1,
  "producer_time": "2026-12-08T09:00:00.000Z",
  "payload": {
    "from": "key:ed25519:TLWr9q15-_WrvMr8wmnYXNJlHtS4hbWGnyQa7fCluik",
    "next_key_id": "LJ0pIn5bzfOLglrVxw92R4sCFN5PjOW_IDU2_7PFhGI"
  },
  "sig": {
    "alg": "ed25519",
    "key_id": "bmOk-cTEB4WF3kFu_uLTFSWzSwUQeBpsdB9Pt821WiU",
    "value": "gZrS6-3gGNY_URk8hOolRhmL705RR1EK_Ig9KzzzbBumgIPtLpN5ZzuYpB5EOqRXIS7V0ZBRsZVFXcjGDKcbCA"
  }
}
```

`next_key_id` is the `key_id` of B's `KeyRecord`. B's public key appears nowhere
in this event.

**Position 2: A writes an ordinary event.**

```json
{
  "schema": "trenza.event", "schema_major": 1, "schema_minor": 3,
  "event_id": "01JB1A2D1N2V3R4S5T6V7W8X9Y",
  "type": "message",
  "actor": { "id": "key:ed25519:TLWr9q15-_WrvMr8wmnYXNJlHtS4hbWGnyQa7fCluik" },
  "stream_id": "01JB1A0S7T9V1W3X5Y7Z9A1B3C", "producer_seq": 2,
  "producer_time": "2026-12-08T09:00:05.000Z",
  "content_type": "text/plain",
  "payload": "Build 41 started.",
  "sig": {
    "alg": "ed25519",
    "key_id": "bmOk-cTEB4WF3kFu_uLTFSWzSwUQeBpsdB9Pt821WiU",
    "value": "DDorKZ0pdowyIyQShBLJHdnCCWRbu_LpQiWUKGmal_g7GUeNFRKic9hB9LxyYMphdHfmRVInGq3pABWRotnECA"
  }
}
```

**Position 3: A's key is lost. B recovers the stream.**

```json
{
  "schema": "trenza.event", "schema_major": 1, "schema_minor": 3,
  "event_id": "01JB1A3E2P3W4S5T6V7W8X9Y0Z",
  "type": "key.succession",
  "actor": { "id": "key:ed25519:dCK5iHWYBo4yxESKlJrbKQ0PTjW54BsO5fGh5gD-JnQ" },
  "stream_id": "01JB1A0S7T9V1W3X5Y7Z9A1B3C", "producer_seq": 3,
  "producer_time": "2026-12-08T11:40:00.000Z",
  "payload": {
    "from": "key:ed25519:TLWr9q15-_WrvMr8wmnYXNJlHtS4hbWGnyQa7fCluik",
    "to": "key:ed25519:dCK5iHWYBo4yxESKlJrbKQ0PTjW54BsO5fGh5gD-JnQ"
  },
  "sig": {
    "alg": "ed25519",
    "key_id": "LJ0pIn5bzfOLglrVxw92R4sCFN5PjOW_IDU2_7PFhGI",
    "value": "zV4D87XfKH30ASm7yandKHUk5wL6GUjzT6o23Sw7RqrRU5g7Q5B3bH-0uo6DQh0Eh_z03-FIFgjWaAMfp5lXAQ"
  }
}
```

The signed core is the event without `sig`, in JCS form:

```text
{"actor":{"id":"key:ed25519:dCK5iHWYBo4yxESKlJrbKQ0PTjW54BsO5fGh5gD-JnQ"},"event_id":"01JB1A3E2P3W4S5T6V7W8X9Y0Z","payload":{"from":"key:ed25519:TLWr9q15-_WrvMr8wmnYXNJlHtS4hbWGnyQa7fCluik","to":"key:ed25519:dCK5iHWYBo4yxESKlJrbKQ0PTjW54BsO5fGh5gD-JnQ"},"producer_seq":3,"producer_time":"2026-12-08T11:40:00.000Z","schema":"trenza.event","schema_major":1,"schema_minor":3,"stream_id":"01JB1A0S7T9V1W3X5Y7Z9A1B3C","type":"key.succession"}
```

**Position 4: B continues the stream.**

```json
{
  "schema": "trenza.event", "schema_major": 1, "schema_minor": 3,
  "event_id": "01JB1A4F3Q4X5T6V7W8X9Y0Z1A",
  "type": "message",
  "actor": { "id": "key:ed25519:dCK5iHWYBo4yxESKlJrbKQ0PTjW54BsO5fGh5gD-JnQ" },
  "stream_id": "01JB1A0S7T9V1W3X5Y7Z9A1B3C", "producer_seq": 4,
  "producer_time": "2026-12-08T11:40:02.000Z",
  "content_type": "text/plain",
  "payload": "Build 41 finished.",
  "sig": {
    "alg": "ed25519",
    "key_id": "LJ0pIn5bzfOLglrVxw92R4sCFN5PjOW_IDU2_7PFhGI",
    "value": "m8i4oVKKblDG3MtMFIk02Ezf5i0zdoQF8lKpHt5Hv-Z9gLcbWJpyRA28sBCcT6e5pM5MgDE6pKifThDMPb8DCg"
  }
}
```

**What a reader does.**

1. Position 1 is the opening event, signed `valid` by A: the stream is anchored
   and `authenticated`, first author A. The commitment to
   `LJ0pIn5bzfOLglrVxw92R4sCFN5PjOW_IDU2_7PFhGI` is in force from position 2.
2. Position 2 is a member: A is the author, and the signature is valid.
3. Position 3 is a recovery: `from` is A, the incoming author at 3; the
   signature by B is valid; the `key_id` that the reader computes from B's
   embedded key equals the committed one. The recovery is admissible, so B is
   the effective author at 3 (`TRZ-ENV-111`) and the incoming author at 4. The
   event is a member. If the reader held more events at 3, it would check every
   recovery against the same incoming state (author A and A's commitment), and
   an event that is not a recovery could be a member only if its actor is B.
4. Position 4 is a member: B is the author, and the signature is valid.
5. Result: one stream, members 1–4, no gap, no equivocation; the author changed
   from A to B at position 3 by recovery.

A reader of `schema_minor` 2 reads the two `key.succession` events as an unknown protocol type and preserves them. It
reports a conflict, because the stream has two `actor.id` values.

**Two variants, also with real signatures.**

- **A planned handoff.** If A is still available, A signs position 3 instead.
  The event is the recovery of position 3 above with exactly two members
  changed: `event_id` is `01JB1A6H5S6Z7W8X9Y0Z1A2B3C`, and `actor.id` is A,
  `key:ed25519:TLWr9q15-_WrvMr8wmnYXNJlHtS4hbWGnyQa7fCluik`. Every other member
  of the core (`payload`, `producer_time`, `stream_id`, `producer_seq`,
  `schema_minor`) is unchanged. Its `sig` is `{"alg": "ed25519", "key_id":
  "bmOk-cTEB4WF3kFu_uLTFSWzSwUQeBpsdB9Pt821WiU", "value":
  "R2ReCjwppR3uw3nvb-4mscVVwPanAg6VZTpWN2Edlyj7iZ3teiMgH_xWHgcW-VUgLfq40PLgZ0Ly2618lSDODA"}`.
  The `key_id` of `to` equals the commitment, so it is an admissible handoff, and
  position 4 is again a member.
- **An unrelated signer tries to take the stream.** X writes position 3 as a
  recovery naming itself. The complete event:

  ```json
  {
    "schema": "trenza.event", "schema_major": 1, "schema_minor": 3,
    "event_id": "01JB1A5G4R5Y6V7W8X9Y0Z1A2B",
    "type": "key.succession",
    "actor": { "id": "key:es256:AsEuuPrscg4Oike_2DBUPqeWcog_Og53xf--r7LYXAh4" },
    "stream_id": "01JB1A0S7T9V1W3X5Y7Z9A1B3C", "producer_seq": 3,
    "producer_time": "2026-12-08T11:41:00.000Z",
    "payload": {
      "from": "key:ed25519:TLWr9q15-_WrvMr8wmnYXNJlHtS4hbWGnyQa7fCluik",
      "to": "key:es256:AsEuuPrscg4Oike_2DBUPqeWcog_Og53xf--r7LYXAh4"
    },
    "sig": {
      "alg": "es256",
      "key_id": "g_8Uh8M_zkQHx4a9q2LhAqIpedScjI5fefv7YkcG-7E",
      "value": "L1vaCsWGX0dGMWUwctlqnrA9HIzKeun63JeJOaQX4614yKC-8mloaD3GVCjh5zd9A_UFAQcY2G6pFphqG5a-Qg"
    }
  }
  ```

  Its signed core, the event without `sig` in JCS form:

  ```text
  {"actor":{"id":"key:es256:AsEuuPrscg4Oike_2DBUPqeWcog_Og53xf--r7LYXAh4"},"event_id":"01JB1A5G4R5Y6V7W8X9Y0Z1A2B","payload":{"from":"key:ed25519:TLWr9q15-_WrvMr8wmnYXNJlHtS4hbWGnyQa7fCluik","to":"key:es256:AsEuuPrscg4Oike_2DBUPqeWcog_Og53xf--r7LYXAh4"},"producer_seq":3,"producer_time":"2026-12-08T11:41:00.000Z","schema":"trenza.event","schema_major":1,"schema_minor":3,"stream_id":"01JB1A0S7T9V1W3X5Y7Z9A1B3C","type":"key.succession"}
  ```

  The signature is valid (deterministic RFC 6979 `es256`, as
  `tools/signature_vectors.py` produces it), but X's `key_id` is not the
  committed one: the recovery is not admissible, and the event is
  `refused-succession`. It takes no part in level (c), and B's recovery at the
  same position stays the member.

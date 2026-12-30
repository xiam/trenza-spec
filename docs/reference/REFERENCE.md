# Trenza Reference Implementation — v1 (draft)

> **Status:** Reference-implementation bindings. This document binds the protocol to the substrate of the
> reference product: Bindings 0–6, the CLI surfaces and the reference storage schemas. The test for each rule
> is: must two independent implementations agree on it to interoperate? If yes, the rule is in
> [`../protocol/PROTOCOL.md`](../protocol/PROTOCOL.md). If no, it is here. The two documents share one section
> numbering, so a number that is absent here is a section of the protocol.
>
> The key words **MUST**, **MUST NOT**, **REQUIRED**, **SHALL**, **SHALL NOT**, **SHOULD**, **SHOULD NOT**,
> **RECOMMENDED**, **MAY**, and **OPTIONAL** in this document are to be interpreted as described in
> [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119) and [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174) when, and only when,
> they appear in all capitals; here they bind the **reference product**, not independent implementations.
>
> **Cross-references.** The enrollment transcript, credential issuance, and
> `KeyRecord` details this document binds are protocol
> ([PROTOCOL.md §17.2](../protocol/PROTOCOL.md)) and bound in §3.4, §9.2, §9.3,
> §17.6, §17.7 and §18; the external-events bridge is protocol
> ([PROTOCOL.md §15.3](../protocol/PROTOCOL.md)).

---

## 2. Layered architecture and the protocol boundary

### 2.1 Roles of the reference binary

The reference product is a single multi-role binary exposing: CLI, MCP server,
broker (leaf and/or aggregator), discovery, diagnostics, and federation. It
embeds an unmodified `nats-server` and MAY instead attach to an externally
managed NATS endpoint as an advanced deployment option. Normal installation
MUST NOT require a separately installed NATS server, database, language runtime,
or container.

The roles the binary actually runs are the following — the complete set, with the
three responders and the replication service being what the sentence above groups
under "broker":

| Role | What it owns | Where it runs |
|---|---|---|
| **Admission responder** | The broker's **single writer per domain** for ingress: it serves `trenza.in.<P>.<H>.<C>.>` by request/reply, runs the admission order of §9.2, and is the only NATS user that may publish to `_trenza.log.>`. | In the broker process, one per domain. |
| **Delivery responder** | The delivery-state table, delivery tokens, deadlines, the sweep, and the ack outbox (§7.3, §7.4). Serves `trenza.out.<P>.<H>.<C>.>`. | In the broker process, one per domain. |
| **Enrollment responder** | The enrollment channel (§17.7, Binding 6): the broker-owned listener, the transcripts of [PROTOCOL.md §17.2.1–§17.2.2](../protocol/PROTOCOL.md), credential issuance, and their broker-local state — pin store, token ledger, host registry, enrollment records, issued nonces, attestations (§9.2 *Enrollment binding*, §9.3). **Not a NATS subject** (§3.5). | In the broker process, one per domain. |
| **Discovery** | The atomic state file and the two managed loopback endpoints (NATS and HTTP), plus the opt-in mDNS / DNS-SD and cross-network mechanisms (§18.1, §18.2). | In the broker process. |
| **Diagnostics** | The operator-facing read surfaces: outbox state, `blocked` / `quarantined` reasons and the audit notes (§2.3, §8.3), the delivery-state rows the ladder never federates — `terminated`, `exhausted`, `expired` (§7.4) — and the search projection (§13.2). | Broker-side and client-side state, surfaced through the CLI. |
| **Federation** | The cursor-driven replication service (§14.2): the outbound leaf connection to a pinned upstream identity (§14.1), the per-source cursors, and the per-source sourced streams. | In a broker acting as an aggregator, or as a leaf toward its upstream. |
| **Client** | The client store (§8), the outbox, inbound cursors and dedup, signing at commit (§8.2). | Embedded in a producer, or invoked by the CLI. |
| **CLI** | Sender mode (`trenza send …`) and receiver mode (`trenza inbox` / `trenza tail …`), plus the operator commands (§2.3, §8.3). | Any host. |
| **MCP server** | The agent-facing surface over the same client library. | Alongside a harness session. |
| **Bridge** | Ingress-only origins: an enrolled `service` principal that owns an outbox and admits external facts ([PROTOCOL.md §15.3](../protocol/PROTOCOL.md)). | Any host. |
| **`trenza daemon`** | The long-running drain session: it holds the outbox store's advisory lock and drains (§8.3). | Alongside a client store. |

### 2.2 Library first

Every role above is a thin shell over **one client library**. The protocol
invariants — commit-before-send, the outbox state machine, signing at commit,
inbound cursors and dedup, the acknowledgement ladder — are implemented **once**,
in that library, and the CLI, the MCP server, the bridge and `trenza daemon` are
callers. Every durable producer thus uses the same client implementation:

- A surface MUST NOT reimplement outbox commit, sequence allocation, signing, or
  dedup. If a surface needs different behavior, the library grows an option; it
  never grows a second implementation.
- The **trust split is a library boundary**, not a process boundary: the signing
  half (key custody, `sig` computation, resequencing) and the key-less half
  (draining, fetching, cursor advance) are separate packages, so a key-less role
  cannot reach the signing API by accident (§8.2, §8.3).
- The broker's two responders are library callers too: they share the envelope
  parser, the JCS canonicalizer, and the signature verifier with the client.

### 2.3 CLI surfaces: sender mode and receiver mode

The CLI is **a message signer and sender**, with a **receiver mode** in the same
binary. The two modes have different credentials and different capabilities.

**Sender mode** — `trenza send`:

| Command | Effect |
|---|---|
| `trenza send --to <target> --scope <scope> [--type <type>] …` | Compose the envelope, allocate `(stream_epoch, producer_seq)` from the store's identity record, **sign at commit** (§8.2), commit to the outbox in one transaction, then try the drain lock non-blocking (§8.3). |
| `trenza outbox status` | Report the entry states, the head, and any `blocked` / `quarantined` diagnostics. |
| `trenza outbox resequence` | Open a new epoch after a blocked head and re-sign the survivors (§8.3). **Requires the signing key.** |
| `trenza outbox release <id>` | Re-publish a quarantined entry as a **new** event with `causation_id` = the quarantined `event_id`. **Requires the signing key.** |
| `trenza outbox drop <id> --note <audit-note>` | Discard a quarantined or blocked entry. The audit note is REQUIRED. |
| `trenza outbox purge --rejected [--before <t>] --note <audit-note>` | Delete permanently-rejected entries, freeing the bound (§8.3). Refuses every other state. The audit note is REQUIRED. |

**Receiver mode** — `trenza inbox` and `trenza tail`:

- Both operate over `trenza.out.<P>.<H>.<C>.>` by request/reply against the delivery
  responder (§7.3). `trenza inbox` fetches and acknowledges a batch and exits;
  `trenza tail` keeps a fetch loop open.
- Receiver mode holds **no signing key**. It needs none: every acknowledgement
  it sends is authenticated by the delivery token and the subject-encoded
  endpoint (§3.5), and the broker-signed `ack` events are the broker's (§7.4). A
  **principal-signed** acknowledgement (`completed`, non-repudiation, §7) is a
  *sender-mode* operation and is refused in receiver mode.
- Receiver mode owns the **local inbound cursors and dedup**: the
  `inbound_cursor` and `inbound_dedup` tables of the client store (§8.1). The
  broker's delivery-state row is the authority for *redelivery*; the client's
  cursor is what stops a receiver from re-processing an event it already handled
  across restarts.
- Receiver mode MUST NOT be given a credential that can publish to
  `trenza.in.<P>.<H>.<C>.>` when the deployment separates the two roles; the
  permission template of §17.6 is per credential, not per binary.

#### What success means across interfaces (informative)

Each result describes the state reached at that interface. The product
observations name the signals exposed by the Go reference product.

| Operation | State reached | Product observation | Binding |
|---|---|---|---|
| Send and drain | A queued send has committed a signed outbox entry locally. The drainer retries that stored event. A fresh send allocates a new sequence and creates a separate event, even with the same payload. | `trenza send` exit `10` reports `queued_client` with an event ID and no confirmed broker acceptance. Exit `0` reports broker acceptance, which precedes recipient processing. | [§2.3](#23-cli-surfaces-sender-mode-and-receiver-mode), [§8.3](#83-the-outbox-drainer-binding-4) |
| Bridge admission | The bridge commits the source mapping and signed outbox entry atomically. A separate drain pass seeks broker acceptance. | A newly admitted single event returns HTTP `201` with `status: admitted`, reporting durable local admission at the bridge. | [§9.4](#94-bridge-adapters-reference-binding), [PROTOCOL §15.3](../protocol/PROTOCOL.md#153-external-events-the-cloudevents-bridge-wrap-and-lift) |
| Exact bridge retry | While the mapping row exists, the same `(source, id)` and admitted digest replay the original admission evidence without another enqueue. An arrival after the row expires is a fresh admission. | An exact single-event retry returns HTTP `200` with `status: replayed`, the original `event_id` and the original `queued_at`. | [§9.4](#94-bridge-adapters-reference-binding), [§8.3](#83-the-outbox-drainer-binding-4), [PROTOCOL §15.3](../protocol/PROTOCOL.md#153-external-events-the-cloudevents-bridge-wrap-and-lift) |
| CLI receive | The receiver acknowledges the delivery with its chosen outcome. With the default `processed` outcome, this records handling by the CLI receiver. A downstream consumer's work is outside that acknowledgement. | `trenza inbox` and `trenza tail` write each previously unhandled envelope as a JSON line to stdout before acknowledging it. A reader of the pipe can still be processing the line when the acknowledgement is recorded. | [§2.3](#23-cli-surfaces-sender-mode-and-receiver-mode), [§7.3](#73-the-delivery-responder--the-closed-acknowledgement-machine-binding-3) |
| MCP receive | Fetch records a delivery attempt at the broker. An attempt left unacknowledged can be redelivered after its deadline. An accepted acknowledgement applies the selected outcome. `processed` records handling, `term` terminates the delivery, and `nak` returns it to the queue for the next fetch. | `trenza_inbox_fetch` returns opaque delivery handles. The caller handles the delivery and passes its handle and outcome to `trenza_inbox_ack`. | [§7.3](#73-the-delivery-responder--the-closed-acknowledgement-machine-binding-3) |

### 2.4 Identity profiles and the signer abstraction

**Identity profiles.** A command resolves exactly one acting principal, in this
order:

1. `--as <principal>` on the command line.
2. The harness environment variable (`TRENZA_PRINCIPAL`), set by the harness that
   owns the session.
3. The **per-session runtime file** in the runtime directory (§18.2), written
   when a session enrolls or attaches.

The **host is never selected**: it is implicit in the credential the profile
resolves to, because every transport credential is issued bound to one `host_id`
(§3.4). If two or more sources resolve to **different** principals, the command
MUST fail with a typed `ambiguous_identity` error naming each source and its
value. It MUST NOT guess, and it MUST NOT silently prefer one source: an agent
that signs as the wrong principal produces an unrepudiable wrong attribution.

**Signer abstraction.** The client library takes a `Signer` interface — "give me
a detached Ed25519 signature over these bytes for this `key_id`" — and never a
raw private key.

| Signer | v1 status |
|---|---|
| **Software keys** in the runtime directory at mode `0600` | **Default**, and the only one built in v1. |
| **Agent socket** (an ssh-agent-style local socket with peer-credential checks) | **Admitted, not built.** The interface accommodates it; no implementation ships in v1. |
| **Secure element** / platform keystore | Admitted, not built. |
| **KMS** (a remote signing service) | Admitted, not built. |

Admitting a signer is a statement about the *interface*, not a promise of an
implementation. A deployment that needs one of the latter three implements the
interface; nothing else in the product changes, because signing happens in
exactly one place (§8.2).

---

## 3. Identity model

### 3.1 Domain binding (reference binding)

The protocol's **domain** ([PROTOCOL.md §3.1](../protocol/PROTOCOL.md) — the unit
of authoritative sequencing and the dedup boundary) is bound to a **JetStream
domain**: each broker (leaf or aggregator) runs a distinct JetStream domain
whose name is the protocol `domain` string. `broker_id` is the reference
binary's install identity; the stream registry and host registry of
[PROTOCOL.md §3.3–§3.4](../protocol/PROTOCOL.md) are broker-local durable state
(their storage binding is §3.3 and §3.4 below).

### 3.3 Stream-registry storage (reference binding)

The stream registry of [PROTOCOL.md §3.3](../protocol/PROTOCOL.md) is a
broker-local **SQLite** table in the broker store (§9.3), written only inside the
admission responder's serialized transaction (§9.2 step 6). It carries both
directions of the protocol's uniqueness rules:

| Direction | Key | Rule |
|---|---|---|
| **Forward** (`stream_registry`, the **live binding**) | `(actor_id, host_id, store_label)` → `{stream_id, last_epoch, last_seq}` | First writer wins. A later `stream.start` for the key with a **different** `stream_id` is `stream_key_conflict` and changes nothing. Retained **at least for the replay horizon**. |
| **Reverse** (`stream_reservations`, **permanent**) | `stream_id` → `{actor_id, host_id, store_label, state, last_epoch, last_seq}` | A `stream_id` binds to exactly one key, **forever**. A `stream.start` whose `stream_id` is bound or reserved to a different key is `stream_id_conflict`. |

**The two directions have different lifetimes, so they are two tables.**
[PROTOCOL.md §3.3](../protocol/PROTOCOL.md) **releases the forward key** on a
signed `stream.end {retire: true}` or on registry expiry, while the `stream_id`'s
reservation is **permanent**. After retirement, a store that wants to continue
mints a **new** `stream_id`. After expiry, the same store keeps its `stream_id` and
opens the next epoch. A single row per forward key cannot hold both, so:

- **A reservation row is never deleted.** Its `state` moves to `retired` or
  `expired`, the owning key and the epoch floor `(last_epoch, last_seq)` are
  kept, and the row is exempt from every retention sweep. The floor travels with
  the reservation, so no producer key `(stream_id, epoch ≤ last_epoch, seq)` can
  ever be reused. `retired` is **final for everyone, the owning key included**
  (`stream_id_conflict`, reason `retired`).
- **The forward row is the live binding and is released with the key.** On
  retirement or expiry it is deleted; the key is then free to bind a different
  `stream_id`. The protocol tells the store to do this after retirement, and not
  after expiry.
- **Reactivating an `expired` reservation** re-creates the forward row for the
  **same** key at exactly `(last_epoch + 1, 1)` — and only while that key holds
  no other live stream, else it is a `stream_key_conflict` like any other second
  writer.

Registry retention is a configured value (§18.3, `registry_retention`) and MUST
be ≥ the replay horizon; the reservation rows outlive it without limit.

The registry decision, both conflicts, the epoch transition, the re-baseline and
the two-phase rule are modeled in
[`specs/OutboxReplay.tla`](../../specs/OutboxReplay.tla), paired with
[`docs/models/outbox-replay.md`](../models/outbox-replay.md).

### 3.4 Host registry and credential binding (reference binding)

`host_id` is broker-minted ([PROTOCOL.md §3.4](../protocol/PROTOCOL.md)) and the
host registry is a broker-local SQLite table (§9.3). Every **transport
credential** is issued bound to one `(actor_id, host_id)` pair — one live
credential per pair, a re-issuance revoking the previous one
([PROTOCOL.md §17.2.2](../protocol/PROTOCOL.md)) — and the
credential's NATS permissions are restricted to the subject prefixes that encode
exactly that pair (§3.5). Host membership — the routing set of the `host` scope —
is therefore a query over the credential table, never over a client-asserted
field:

- `context.host_id` is validated against the credential's bound host at
  admission (`host_mismatch`, a Phase A failure).
- A `host` broadcast's recipient set is the set of principals holding a
  credential bound to that `host_id`, resolved **at acceptance** (§6.5).
- The reference derives log subjects and recipient keys from the bound host,
  never from the envelope field alone.

Loopback enrollment binds the broker's own host; an off-host binding becomes
authoritative only through an authority-signed token's `host_id` claim or an
authority `enrollment.decision` ([PROTOCOL.md §17.2.1](../protocol/PROTOCOL.md),
host proposals).

### 3.5 Subject-encoded credential attribution (Binding 0)

**A NATS subscriber sees the subject, the reply subject, the headers, and the
payload — never the publisher's user.** Subject permissions are therefore the
**only authenticated attribution a responder can observe**, and the reference
design follows from that single fact: *every credential-bound fact a responder
must enforce is encoded in the subject the credential is allowed to publish to.*

| Credential | Publish | Subscribe |
|---|---|---|
| Credential `C` of principal `P` bound to host `H` | `trenza.in.<P>.<H>.<C>.>` and `trenza.out.<P>.<H>.<C>.>` — **only** | `_INBOX.<P>.<H>.<C>.>` — **only** |
| The broker principal `B` on its own host `H_B` — an enrolled `service` principal ([PROTOCOL.md §17.2.3](../protocol/PROTOCOL.md)) — with its credential `C_B` | `trenza.in.<B>.<H_B>.<C_B>.>` and `trenza.out.<B>.<H_B>.<C_B>.>` — **only** | `_INBOX.<B>.<H_B>.<C_B>.>` — **only** |

`C` is the credential's `credential_id` (§9.3) — a ULID, so a single legal
subject token — and it is the **third segment of every principal-facing
subject**: the permission a credential holds names *that credential*, not only
its principal and host. This is what lets a responder tell a revoked credential
from its re-issued successor for the same `(P, H)` **per request**, which the
transport fence of [PROTOCOL.md §17.2](../protocol/PROTOCOL.md) requires and
which a NATS subscriber could not otherwise observe (it never sees the
publisher's user). A credential is therefore never *re-keyed in place*:
re-issuance mints a new `credential_id`, a new NATS user with permissions on the
new `<C>`, and revokes the old one (§17.2.2, §17.6).

The enrollment channel is **not** a NATS subject: a pre-enrollment client holds
no credential a subject could attribute, and the protocol binds every
broker-issued nonce and the off-host preflight to a *connection*, which a NATS
responder cannot see — enrollment runs on the broker-owned listener of §17.7.

Consequences the rest of this document relies on:

- A request arriving on `trenza.in.<P>.<H>.<C>.<stream_id>.<stream_epoch>`
  **proves** it was published by credential `C`, bound to `(P, H)`: NATS
  enforces the permission at the connection, so no client can publish to another
  principal's, another host's, or another credential's prefix. The responder
  **derives `(P, H, C)` from the subject, never from the envelope**, and checks
  the envelope against it (§9.2 step 2).
- **The transport fence is a predicate, evaluated with the effect.** Because
  `C` is observable per request, every responder evaluates
  [PROTOCOL.md §17.2](../protocol/PROTOCOL.md)'s fence —
  `pin_store.state = 'pinned'` for `P` and `credentials.state = 'active'` for
  `C` — **inside the serialized SQLite transaction that commits the request's
  effect** (§9.2 step 6, §7.3, §17.7), refusing `principal_retired`,
  `principal_suspended` or `credential_revoked` without writing anything. A
  connection that authenticated before a revocation committed is therefore
  refused at its next request, and a request either observed the revocation or
  committed before it — there is no window in which a stale observation commits
  a new effect. At the revocation's commit the broker also **revokes the NATS
  user** of every credential the transaction revoked (§17.6), which disconnects
  it: that disconnect is the termination the protocol requires of a substrate
  that *cannot* identify the credential per request; here it can, so the
  disconnect is defense in depth and never the fence.
- Delivery is keyed to the same endpoint: replies and fetched messages go to
  `_INBOX.<P>.<H>.<C>.…`, so host-scoped deliveries are isolated per credential
  and a delivery token is bound to the endpoint that fetched it (§7.3); a
  re-issued credential cannot receive replies addressed to its predecessor.
- **The reply subject is authenticated, not trusted.** A NATS *requester* chooses
  its own `Reply-To`, and `allow_responses` (§17.6) lets a responder publish to
  whatever subject it received — so an unchecked `Reply-To` would turn either
  responder into a deputy that injects into, or discloses to, another
  principal's inbox. Every responder therefore validates the reply subject
  **before any side effect and before any reply**, as the reply gate
  (§9.2 step 0), against the `(P, H, C)` the *request subject* proved: it MUST be
  exactly `_INBOX.<P>.<H>.<C>.<nonce>`, one segment of `nonce` in the closed grammar
  `[A-Za-z0-9_-]{16,64}` — no wildcard (`*`, `>`), no further segments, no other
  principal, host or credential, no bare `_INBOX.<P>.<H>.<C>`. A request whose `Reply-To` fails
  is dropped **silently** (`reply_subject_invalid` in the broker's diagnostics):
  answering it would be the very publish the check exists to prevent. This holds
  for the admission responder and the delivery responder alike.
- Nothing is inferred from consumer state, advisories, or client assertions.

The complete permission template is §17.6. It has one NATS user for each principal
credential, four broker-side users (the broker principal's own credential, the two
responders and the federation finalizer), one user for each paired peer, and a
provisioning identity that is used only at startup.

**The NATS mapping is an additional binding ([PROTOCOL.md §22](../protocol/PROTOCOL.md)).**
The mandatory wire binding is HTTP ([`HTTP-BINDING.md`](../protocol/HTTP-BINDING.md)).
Bindings 0–6 are the reference product's **additional** binding of the same
exchanges. No other implementation needs them. The reference product MUST serve
the HTTP binding as well, and both bindings MUST meet the binding requirements
BR1–BR10 of PROTOCOL.md §22.3. One transport credential authenticates a
principal on both: the broker resolves a bearer credential (HTTP) and a NATS
user (`<C>`) to the same `credentials` row (§9.3), so one revocation fences both
bindings in the same transaction.

| Exchange (PROTOCOL.md §22.1) | HTTP binding | NATS binding (this document) |
|---|---|---|
| X1 Authentication | `Authorization: Bearer <transport_credential>`, resolved per request ([HTTP-BINDING.md §4](../protocol/HTTP-BINDING.md)) | One NATS user per credential; `(P, H, C)` encoded in the subject (this section, §17.6) |
| X2 Submission, X3 registration | `POST /v1/events` (HTTP-BINDING.md §6) | Request/reply on `trenza.in.<P>.<H>.<C>.<stream_id>.<stream_epoch>` to the admission responder (§9.2) |
| X4 Registry read | `GET /v1/streams/{store_label}` (HTTP-BINDING.md §7) | **None.** A reference client reads the registry over the HTTP binding. |
| X7 Submission retry | The identical repeat (HTTP-BINDING.md §6.5) | The identical re-publish, answered by the exact replay of §9.2 step 3 (§8.3) |

How the NATS binding meets each binding requirement:

| Requirement | NATS binding |
|---|---|
| BR1 Correlation | NATS request/reply. The reply goes to the requester's authenticated `_INBOX.<P>.<H>.<C>.<nonce>` (above). |
| BR2 Acknowledgement return | The admission responder replies only after the acceptance transaction commits (§9.2 step 6). |
| BR3 Error-code mapping | The reply body is the HTTP binding's body: the accepted body of HTTP-BINDING.md §6.3, or the error body of HTTP-BINDING.md §5.2 with the typed code and the phase. NATS carries no status code. |
| BR4 Size limits | NATS `max_payload` (1 MiB, §18.3) is the transport ceiling. The server refuses a larger publish before any responder sees it, so nothing is recorded. The responder reads a request above the inline limit and does the Phase A checks. Only when these pass does Phase B judge the size (§9.2 step 5). |
| BR5 Ordering | The outbox drainer has at most one submission of a stream in flight (§8.3). NATS keeps the publish order of one connection. |
| BR6 Authentication carriage | The `<C>` segment identifies the credential per request; the responder derives `(P, H, C)` from the subject, never from the envelope. The client authenticates the NATS endpoint before it sends the credential (below). |
| BR7 Connection-bound state | The event path holds none. The enrollment channel runs on the broker-owned listener of §17.7, not on NATS. |
| BR8 Lost responses | A lost reply is recovered by the identical re-publish (§9.2, "The reply is a network effect after the durable decision"). |
| BR9 Version negotiation | This binding is version 1, named by the subject families `trenza.in` and `trenza.out`. A later version uses a new subject family. A request to a subject that no responder serves gets the NATS "no responders" status, which is the defined refusal. A client of this binding reads the supported minors of the broker in the discovery document of the HTTP binding (PROTOCOL.md `TRZ-VER-006`). It finds the HTTP endpoint in the state file, or in its trusted configuration off-host (§18.2). |
| BR10 Flow control | A transient refusal (`outbox_full`, `temporarily_unavailable`) is a reply with nothing recorded; the client retries the identical request. |

**The NATS endpoint that receives a credential** (`TRZ-BIND-030`). A NATS client
sends its credential in the `CONNECT` message. Before that message on each
connection, a first one or a reconnection, the reference client requires one of
the three bindings of [HTTP-BINDING.md §4.1](../protocol/HTTP-BINDING.md) between
the connection and the broker that issued the credential:

1. **Key binding.** The connection is TLS, and the public key of the server
   certificate is the attested `broker_key` of that broker. The embedded server can
   use the certificate of §18.2, which has this key.
2. **Name binding.** The connection is TLS, the trusted configuration names the
   NATS server URL (scheme, host and port) for the `broker_id` of that broker, and
   the certificate is valid for that host, from an issuer that the configuration
   accepts. This is the binding for an externally managed NATS endpoint (§2.1),
   which does not hold the `broker_key`. The entry in the configuration states that
   the endpoint belongs to the broker.
3. **Local binding.** The connection goes directly to the loopback address of the
   `nats_url` in the state file of §18.2, which names it for that broker.
   Only this binding permits cleartext.

When no binding holds, the client closes the connection before `CONNECT`, and the
outbox entry stays `queued_client`. Two properties of NATS need a rule:

- **`INFO` comes first.** The server sends `INFO` before the TLS handshake, unless
  both sides use the TLS-first option. The client thus uses nothing from it to
  authenticate the endpoint. An off-host client requires TLS in its own
  configuration and does not continue in cleartext when `INFO` offers no TLS.
- **Discovered servers.** The member `connect_urls` of `INFO` names other servers of
  a cluster, and a NATS client library can connect to them again after a failure. A
  URL from `connect_urls` adds no authorized endpoint, as a redirect adds none in
  HTTP (`TRZ-HTTP-141`). The client ignores these URLs, or it applies the same three
  bindings to each one. For the name binding, the configuration names each server.

---

## 6. Addressing and delivery

### 6.4 NATS subject mapping (reference binding, informative)

The reference implementation maps scopes to subjects under a `trenza.>` root.
This is Layer B and does not constrain a compatible implementation. The names
follow the actor model of [PROTOCOL.md §3](../protocol/PROTOCOL.md).

**Domains in subjects: one encoding, applied everywhere.** [PROTOCOL.md §3.1](../protocol/PROTOCOL.md)
makes a `domain` any unique string; NATS reserves `.`, `*`, `>`, whitespace and
NUL inside a subject token, and a domain containing a dot would silently change
token boundaries (`a.b` overlapping the prefix filters of domain `a`). The
reference therefore never interpolates a domain verbatim. It uses
**`tok(v)` = unpadded lowercase RFC 4648 base32 of `v`'s UTF-8 bytes** —
alphabet `[a-z2-7]`, so every result is a single legal token, injective (base32
is a bijection onto its image), stable across implementations, and free of every
reserved character. `tok` is applied to **every** protocol-supplied value that
reaches the transport: the domain in routing names, in the authoritative log's
subject template, in `_trenza.src` / `_trenza.fed`, in the event-id-unique
export subject, in JetStream **stream names** and the **JetStream domain**
setting (both of which forbid `.`, `*`, `>` and whitespace), in the account
import/export declarations of §17.6, in the Direct Get subjects and in every
permission grant — and the **group id** in `trenza.grp.<tok(group_id)>`, which
is an opaque protocol token with the same freedom.

**Where `tok` is not total, the reference bounds the input rather than
pretending.** Two protocol values are unconstrained strings, and base32 is
faithful to that: `tok("")` is empty, which would produce a subject with an
empty token, and a long enough domain encodes past the substrate's 255-byte
stream-name limit. So the reference **requires** every `domain` and `group` it
serves to be non-empty and at most **96 bytes** of UTF-8 — an encoded token of
at most 154 characters, comfortably inside every substrate limit — and
**validates that at startup**, refusing to serve a domain or admit a group
outside it (`domain_unrepresentable` / `group_unrepresentable`) rather than
minting an illegal subject at run time. That is a **reference deployment
constraint, not a protocol narrowing**: Layer A still says "unique string", and
another implementation on another substrate may accept more.

`tok` is otherwise **reference-only**: the value that travels in an envelope or
a `fed_path` is always the domain itself, never `tok` of it.

**Client-facing subjects** (what a principal's credential may use):

| Purpose | Subject pattern |
|-------|-----------------|
| producer ingest (request/reply to the admission responder) | `trenza.in.<actor_id>.<host_id>.<credential_id>.<stream_id>.<stream_epoch>` |
| delivery fetch / ack (request/reply to the delivery responder) | `trenza.out.<actor_id>.<host_id>.<credential_id>.fetch` · `trenza.out.<actor_id>.<host_id>.<credential_id>.ack` — the NATS binding of the HTTP binding's `POST /v1/fetch` and `POST /v1/acks` ([HTTP-BINDING.md §8](../protocol/HTTP-BINDING.md), §7.3) |
| query (X8) and the inbound cursor | **not a NATS subject** — the reference serves the query exchange on the HTTP binding only, `POST /v1/query` ([HTTP-BINDING.md §8.5](../protocol/HTTP-BINDING.md), §13.2) |
| replies and fetched bodies | `_INBOX.<actor_id>.<host_id>.<credential_id>.>` |
| enrollment | **not a NATS subject** — the broker-owned enrollment listener of §17.7 (a loopback socket, or TLS to the broker's attested key): [PROTOCOL.md §17.2.1](../protocol/PROTOCOL.md) binds `nonce_b` and the preflight to a connection, and a NATS responder cannot see one |

**Routing names** (informative; the scope determines the recipient set, which is
resolved at acceptance — §6.5 — not by a subscriber's subject filter):

| Scope | Routing name |
|-------|-----------------|
| `direct` | `trenza.dm.<target_actor_id>` (target kind `actor`) · `trenza.dms.<target_stream_id>` (target kind `stream`) |
| `group` | `trenza.grp.<tok(group_id)>` |
| `host` | `trenza.host.<host_id>` — the **producer's credential-bound host** (§3.4), never a field the producer chose; there is no cross-host `host` broadcast |
| `domain` | `trenza.dom.<tok(domain)>` |
| `federated` | `trenza.fed.<tok(domain)>` (mirrored/sourced across domains, [PROTOCOL.md §14](../protocol/PROTOCOL.md)) |

The epoch-qualified ingest subject is what makes the per-stream write fence
expressible (§10.2); the credential-derived host filter is what makes
`trenza.host.<host_id>` unforgeable (§3.4, §3.5).

**Clients never publish into a JetStream-captured subject.** `trenza.in.>` and
`trenza.out.>` are served by the two responders over request/reply; the
authoritative log lives under `_trenza.log.>`, which only the admission
responder's own NATS user may publish to (§6.5, §17.6).

### 6.5 One authoritative record, entitlement at acceptance, delivery by sequence (Binding 2)

**One record per event.** The authoritative log holds **exactly one** record per
event, on a **routing-keyed** subject:

```
_trenza.log.<tok(domain)>.<scope>[.<target_kind>.<target_id>].<P>.<H>.<stream_id>.<stream_epoch>
```

The routing key is in the subject so that **replication and diagnostics** can be
expressed as subject filters — scope, target, principal, host, stream — **not** so
that delivery can be: delivery reads the delivery-state table (below), never a
subject filter. The `retention_class` is **not** in the subject; retention is
applied per event from the stored envelope (§13.1).

**Entitlement is fixed at acceptance.** In the **reservation** of §9.2 step 6
the responder resolves the recipient set from the routing and the
**membership watermark** and records it with the decision
(`pending_acceptance.recipients` / `entitled_at_watermark`, §9.3); the
**finalizing** transaction writes one **entitlement row**
`{event_id, recv_seq, origin_seq, recipient, state: entitled, entitled_at_watermark}`
per recorded recipient into the delivery-state table — `recv_seq` is this
domain's dense acceptance order, assigned at finalization, and it is what
delivery orders by; `origin_seq` travels with the event as the origin's identity, not as
a local position (§14.2):

| Scope | Recipient set resolved at acceptance |
|---|---|
| `direct`, `target.kind = actor` | the target principal |
| `direct`, `target.kind = stream` | the owning principal on the registered host of the target stream |
| `group` | the members of the group as of the last applied `group.membership` event |
| `host` | the principals holding a credential bound to `H` (§3.4) |
| `domain` / `federated` | the domain's principals |

**The durable recipient key is the principal.** Entitlement rows are keyed
`(event_id, P)` for `direct` / `group` / `domain` / `federated` — **one
principal-wide inbox** — and every credential `(P, H)` of that principal
**competes** for the same rows: whichever endpoint fetches a row takes the
attempt, and the delivery token binds that attempt to the fetching endpoint, so
only that endpoint may ack it (§7.3). **Two cases are host-scoped by nature**, and
the table gives the complete set of keys, the principal-wide default first:

| Event | Key | Why |
|---|---|---|
| `direct` events whose `target.kind = actor`, and every `group` / `domain` / `federated` event | `(event_id, P)` | **the default** — the principal-wide inbox every credential of `P` competes for |
| `host`-scoped events | `(event_id, P, H)` | *exception:* inherently host-local |
| `direct` events whose `target.kind = stream` | `(event_id, P, H_stream)` | *exception:* a stream lives in **one** client store on **one** host — `H_stream` is the host the stream is registered on, per the registry key `(actor.id, host_id, store_label)`. Such an event is never delivered to the principal-wide inbox and never to another host's credential. |

Two stores sharing the active endpoint `(P, H_stream, C)` share this row.
If one store holds an attempt, a fresh fetch from the other at that endpoint
returns the held row with the same token under §7.3. Either store can submit
`processed`, `nak` or `term` with that token. A retry of the original fetch ID
follows the ordinary fetch-record rules, including expiry. The credential fence
also applies after reissue.

Federation and broker-signed `ack` events carry `P`, and `H` only for `host`
scope. A broker-signed `ack` receipt additionally names the row it answers in its
payload as the typed `recipient {principal, host_id?}` (§7.4): `principal` is `P`,
and `host_id` is `H` exactly when the row's key above includes it — the two
host-scoped cases — and is absent for the principal-wide default.

This **is** the normative per-recipient delivery state of
[PROTOCOL.md §6.2](../protocol/PROTOCOL.md), and it implements
`(join_seq, leave_seq]` **exactly**: a recipient is entitled iff its membership
held at the event's acceptance sequence; a later leave never removes entitlement
rows already written, and a later join never creates them. Membership changes are
control events (`group.membership {group, actor_id, op}`, host bindings,
revocations, retirements — [`event-schemas.md`](../event-schemas.md) defines the schemas) applied in `recv_seq` order,
so the **watermark is a sequence**, not a timestamp.

**Delivery reads the table, not a consumer.** The same selection serves both
bindings: the HTTP binding's `POST /v1/fetch`
([HTTP-BINDING.md §8.2](../protocol/HTTP-BINDING.md)), whose endpoint is the
credential `(P, H, C)` that the bearer credential resolves to, and the NATS
`fetch` subject of §6.4. The delivery responder serves a
`fetch` from endpoint `(P, H)` out of principal `P`'s entitlement rows (plus
`H`'s host-scoped rows) in **`recv_seq`** order, excluding rows currently
`delivered` to any endpoint, and loads each body by **direct get by sequence**
from the stream the row's locator names — `_trenza.log` for a locally admitted
event, the per-source stream for a sourced one, which is why the locator is
stored rather than derived (§14.2). **JetStream consumers are not used for per-recipient delivery in
v1**; the responder MAY keep one internal cursor consumer for its own sweeps.
The consequences are the point:

- an offline leaver receives every pre-leave entitled event when it returns;
- a late joiner never sees pre-join events;
- there are no per-recipient filters or consumer cursors that can drift.

**Sequences.** `recv_seq` is this domain's dense acceptance order and the only
order delivery uses; `origin_seq` is the *origin's* stream sequence, which
identifies the event across domains and orders one origin's own stream. For a
locally admitted event the two agree by construction; for a sourced one they do
not, and using `origin_seq` to order delivery would interleave two domains'
numbering. A recipient's cursor is the lowest non-terminal entitlement row;
per-producer order is preserved by ascending `producer_seq` within a stream and
by ascending `recv_seq` locally. `producer_seq` is validated from the
registry **before** the write, and the stream-level `Nats-Expected-Last-Sequence`
is the responder's write fence and sequence reservation (§9.2, §10.2) — no
per-subject fence is needed.

---

## 7. Acknowledgement ladder

### 7.3 The delivery responder — the closed acknowledgement machine (Binding 3)

**This machine is the reference product's delivery exchange.** The mandatory
HTTP binding specifies the delivery exchange as the client sees it
([HTTP-BINDING.md §8.1–§8.4](../protocol/HTTP-BINDING.md)): the `fetch_id` resolution, the selection, the tokens, the four
acknowledgement results and the lost-response rules. This section is how the
reference implements it. The NATS subjects are the reference product's
additional binding of the same two requests (§3.5):

| Request | HTTP binding (mandatory) | NATS binding (additional) |
|---|---|---|
| Fetch (X5) | `POST /v1/fetch` `{fetch_id, max_events?, wait_seconds?}` | request/reply on `trenza.out.<P>.<H>.<C>.fetch`, same body |
| Acknowledgement (X6) | `POST /v1/acks` `{event_id, delivery_token, outcome}` | request/reply on `trenza.out.<P>.<H>.<C>.ack`, same body |
| Reply body | the bodies of HTTP-BINDING.md §8.2, §8.3 and the error body of §5.2 | the same bodies; NATS carries no status code |

The HTTP front end runs steps 1–6 of the binding's check order
([HTTP-BINDING.md §5.4](../protocol/HTTP-BINDING.md), §8.1) and hands the parsed
request to this responder. The long poll is the responder's: it holds a fresh
fetch that selects nothing. When a row of the endpoint becomes selectable, it
selects and answers; when `wait_seconds` passes first, it answers the recorded
empty batch. The broker
values of the binding's terms are `ack_wait` (the acknowledgement wait),
`max_deliver` (the maximum number of attempts), `fetch_retry_horizon` (the retry
horizon), the replay horizon and `max_clock_skew` (§18.3).

**Receivers never touch JetStream.** A receiver fetches and acknowledges through
the delivery responder, over either binding. Its credential `C` proves
`(P, H, C)`: by the bearer credential on the HTTP binding (HTTP-BINDING.md §4),
by subject on the NATS binding (§3.5).

Every transition below is **one serialized SQLite transaction**, and every reply
follows its commit. The **request-driven** transitions — `fetch` and `ack`, the
two a client causes — **begin with the transport fence** of
[PROTOCOL.md §17.2](../protocol/PROTOCOL.md) for the `(P, H, C)` the subject
proved — `pin_store.state = 'pinned'` and `credentials.state = 'active'` for
`C` — and a request that fails it is refused `principal_retired`,
`principal_suspended` or `credential_revoked` **without writing a delivery row,
a token or a fetch record**; because the read is inside the transaction, a
retirement or suspension that committed first is observed and one that commits
after leaves the fetch standing, exactly as the protocol's precedence requires.
The **broker-driven** transitions — the deadline pass, the `exhausted` and
`expired` sweeps, and the fetch-record retention of the sweep in §13.1 — prove no
credential and carry **no fence**: they are the responder's own bookkeeping
over rows that already exist and run whether or not the endpoint that took an
attempt is still credentialed; the fence governs what a request may *do*, not
whether the responder keeps its own table consistent.

| From | Event | To |
|---|---|---|
| `entitled` | `fetch {fetch_id, batch, expires}` | `delivered {delivery_token, endpoint: (P, H, C), fetch_id, attempt, deadline}` |
| `delivered` | `ack {event_id, token, outcome: processed}` | `processed` (terminal) |
| `delivered` | `ack {… outcome: nak}` | `entitled` — redelivered on the next fetch, **attempt preserved** |
| `delivered` | `ack {… outcome: term}` | `terminated` (terminal) |
| `delivered` | deadline passes, `attempt < MaxDeliver` | `entitled` (redelivery) |
| `delivered` | deadline passes, `attempt = MaxDeliver` | `exhausted` (terminal), recorded by the sweep |
| `entitled` | `attempt = MaxDeliver` (after a `nak` of the last attempt) | `exhausted` (terminal), recorded by the sweep |
| `entitled` \| `delivered` | the body aged out of the log before a terminal state | `expired` (terminal), recorded by the sweep |

**Fetch.** The responder selects rows, mints a **fresh per-attempt delivery
token** per row, records them with `attempt + 1`, `deadline = now + AckWait`
(§18.3), the fetching endpoint, and the client-minted **`fetch_id`** (a ULID),
commits, then replies with the batch and its tokens. **The row is the proof of a
pending delivery to that endpoint.** The same transaction writes a
**fetch record** keyed by `fetch_id` **alone** — globally, not per endpoint or
per recipient: the lookup must be able to say *"this identifier has been used"*
whoever presents it, so the endpoint — the **credential** `(P, H, C)` the
subject proved (§3.5), never the host alone — is a recorded column **verified**
after the lookup (a `fetch_id` presented by another endpoint, a re-issued
credential of the same host included, is refused with the typed
`fetch_endpoint_mismatch`, never a miss that falls through to a fresh
selection). Every response-producing fetch
consumes its `fetch_id`, including one that returns **held rows only** and one
that returns **nothing**: an empty answer is a recorded answer, so its
identifier can never be reused to name a different batch. The record names the
exact set of
`event_id`s it returned — the delivery rows alone cannot answer a retry, because
they move on (a deadline passes, an ack lands) and a `fetch_id` whose rows are
no longer `delivered` would otherwise look like a *fresh* request and pick up
whatever is eligible then. The record is retained for `fetch_retry_horizon`
(§18.3).

**Lost fetch reply.** A retry from the **same** endpoint carrying the **same**
`fetch_id`, when rule 3 below does not refuse it, is answered **from the fetch record**: the same `event_id` set, with
whichever of their tokens are still active — no new attempt, no new selection,
nothing written, whatever became of those rows in the meantime. A `fetch_id`
whose record has passed the horizon is refused with the typed, stable
`fetch_expired`; it is **never** treated as a fresh fetch. **Compaction never turns a used identifier back into a fresh one**, and that
takes three rules and one stored instant:

1. **The row is not deleted at the retry horizon — its batch is.** At
   `fetch_retry_horizon` the responder clears `event_ids` and keeps the row: a
   compact tombstone of `fetch_id`, its endpoint, the broker's own
   `first_used_at`, and the identifier's own ULID instant. A retry then finds
   the tombstone and is answered `fetch_expired`; it can never be mistaken for
   a new identifier.
2. **A tombstone is deleted only when its identifier is earlier than the fetch
   cutoff.** The broker store holds one durable instant, `fetch_cutoff` (§9.3).
   The creation of the store sets it to 0, which is earlier than each identifier. It
   never decreases. In **one transaction**, the sweep advances it to
   `max(fetch_cutoff, now − replay_horizon)` and then deletes only the tombstones
   with `ulid_time < fetch_cutoff`. Nothing else deletes a fetch record, and
   only the sweep changes the cutoff of an open store. `fetch_retry_horizon` MUST NOT
   exceed `replay_horizon`.
3. **An expired identifier is refused by its own timestamp**, without a lookup: a
   `fetch_id` is a **ULID**, and one whose timestamp is earlier than
   `max(fetch_cutoff, now − replay_horizon)`, that is not a well-formed ULID, or
   that lies further ahead of the broker's clock than `max_clock_skew`, is
   `fetch_expired` on sight. The client's timestamp is used **only to refuse**,
   never to accept, so a forged prefix costs the forger its own fetch and buys
   nothing.

**Rules 2 and 3 leave no window.** Both compare the timestamp of the identifier
with the same stored `fetch_cutoff`. A used identifier has no
fetch record only when a sweep deleted its tombstone, so its `ulid_time` was earlier than the cutoff of that transaction. The
cutoff never decreases, so rule 3 refuses the identifier from that commit on. The
argument uses neither the current horizon nor the current clock:

- **A longer horizon.** `now − replay_horizon` moves back, and the cutoff does not.
  An unused identifier that is earlier than the cutoff is refused too, although it
  is inside the new horizon. The client mints a new one.
- **A store without a cutoff.** An earlier schema made this store, and its sweeps can
  have deleted used identifiers. The broker does not open it, and thus answers no
  request from it, until the upgrade of the store has written the first cutoff. This
  cutoff MUST be later than the timestamp of each `fetch_id` that the store deleted.
  When such a sweep deleted only identifiers earlier than `now − replay_horizon`, the
  highest value that this expression had at a sweep is sufficient. The
  upgrade gets it from the records of the operator, and fails when it is not known. It
  MUST NOT calculate it from the current clock or the current horizon. For example, a
  30-day horizon was in use, and an identifier that is 31 days old is deleted. With a
  60-day horizon at the upgrade, or with a clock that went back, `now − replay_horizon`
  is earlier than this identifier. The value of the last sweep with the 30-day horizon
  is later, so rule 3 refuses the identifier.
- **An identifier ahead of the broker's clock,** by at most `max_clock_skew`. The
  sweep compares the timestamp of the identifier, not `first_used_at`, so it keeps
  this tombstone longer.
- **A `503`.** It writes no record and does not move the cutoff. It does not use the
  identifier, and the repeat is judged by the same rules.
- **A restart.** The cutoff and the deletions are in one transaction, so a crash
  keeps both or neither.
- **A clock that goes back.** The cutoff keeps its value. When a sweep ran
  while the clock was ahead, the cutoff can be too late. The broker then also refuses
  unused identifiers that are earlier than the cutoff. While the cutoff is later than
  `now + max_clock_skew`, this is each identifier. It never treats a used one as fresh.

The transaction that selects rows also evaluates rule 3 and looks up the
identifier, and the store serializes it with the sweep. For a long poll, this is
the transaction that answers, not the arrival of the request: another request can
use the same identifier during the wait. A shorter `fetch_retry_horizon`
compacts batches sooner, and rule 2 still decides each deletion. A used `fetch_id`
therefore can never name a row the original batch did not contain. A fetch with a **different** `fetch_id` from an endpoint that still
holds active `delivered` rows returns those rows again (idempotent, same tokens)
**before** selecting new ones. Concurrent fetches from *different* endpoints of
the same principal never overlap, because `delivered` rows are excluded from
selection until their deadline.

**Ack.** An ack advances a row only when the row is `delivered` to the acking
endpoint, the presented token equals the row's **current** token, and the
deadline has not passed. An ack for a superseded attempt therefore advances
nothing, so late NAKs and stale acks cannot race a newer attempt. **The handler
is total:** every well-formed ack that passes the transport fence lands in
exactly one of four outcomes — it advances the row, it is `ack_replayed` (the
row is already terminal), it is `stale_delivery` (the endpoint's recipient keys
have no row for the event, or the row is **non-terminal** and fails one of these
conditions — `entitled` after a NAK or a deadline included; a duplicate NAK is therefore
stale while the row is non-terminal, and `ack_replayed` when the row is terminal), or it is refused for a resource reason
(`outbox_full`, §12.1). The endpoint is taken from the credential — the
bearer credential (HTTP) or the subject (§3.5) — not
from the request body.

**Terminal conflicts.** Any `ack` against a terminal row, whatever token it
presents, replays the stored terminal outcome as `ack_replayed`, with **no
change**. A fresh `fetch` never returns a terminal row. A replayed `fetch_id`
still names a row that became terminal since, without a token.

**Restart.** There is nothing to re-apply — there are no JetStream consumer acks;
the table is the state. In-flight `delivered` rows past their deadline simply
redeliver.

**What "closed" does and does not promise.** Every path *out* of a state is
enumerated, and every attempt is bounded: it ends at an ack, a NAK, its
deadline, or the expiry of the row. A row that is still non-terminal after a NAK or
the deadline of its last permitted attempt ends at `exhausted`. A non-terminal row
whose body ages out, during a held attempt too, ends at `expired`. What the closure does **not** promise is that a row reaches a
terminal state *unconditionally*: an `ack-critical` row nobody ever fetches stays
`entitled` at attempt 0, because `max_deliver` counts attempts and retention may
not expire an event that still owes a compaction-authorizing ack
([PROTOCOL.md §13.1](../protocol/PROTOCOL.md)). That is the intended behaviour —
an entitlement waiting for a recipient that has not come back is not a leak — and
it is why the machine's termination is stated with its assumptions, that the
deadline and the sweeps keep running: every **attempt** ends; a row whose
**`max_deliver` attempts** all ended reaches a terminal state; a row whose **class permits
expiry** reaches a terminal state, fetched or not. For an `ack-critical` row one
fetch is not enough: NAK'd or deadlined below the ceiling, it waits for the next
fetch exactly as a never-fetched row does, and stays visible as `entitled` in the
delivery state.

The machine, its tokens, the endpoint binding across two credentials of one
principal, the `fetch_id` replay, exhaustion, expiry and the terminal conflicts
are modeled in
[`specs/DeliveryResponder.tla`](../../specs/DeliveryResponder.tla), paired with
[`docs/models/delivery-responder.md`](../models/delivery-responder.md).

### 7.4 The ack outbox and the emitter

Broker-signed `ack` emission is **crash-safe through an ack outbox**.

**What may be emitted.** The `ack` payload's `state` is closed to the six ladder
rungs of [PROTOCOL.md §7](../protocol/PROTOCOL.md)
([`docs/event-schemas.md`](../event-schemas.md)), so the ack outbox emits events
for **`delivered`** and **`processed`** only. The non-ladder terminals of the
delivery machine — `terminated`, `exhausted`, `expired` (§7.3) — are **not** `ack`
events: an `ack` carrying one would be rejected in Phase B. They are durable
rows in `delivery_state` (§9.3), reported by the diagnostics of §2.1, and
**not federated in v1**; carrying them across domains needs a protocol enum
extension, which is a protocol decision and not this document's to make.

**An `ack` event is never itself receipted.** A receipt is an ordinary event,
routed `direct` to the producer of the event it acknowledges, so the producer's
own fetch will select it like any other row. That row runs the **whole** machine
of §7.3 — fetch, token, `processed` / `nak` / `term`, deadline, `exhausted`,
`expired` — and the responder authors **no** `delivered` or `processed` receipt
for it: a delivery row whose event has `type = ack` allocates no `event_id`, takes
no `producer_seq` from the broker principal's cursor and inserts no
`broker_outbox` row, in a mixed batch exactly as in a pure one. Without the cut
every receipt would mint another without end. The cut is on the **event's
type**, not on the recipient or the scope; it changes no other wire fact.
(Because the row authors nothing, it needs no outbox room either: an `ack`-event
row is selected and acknowledged even when the outbox is at its bound, and a
batch is refused for room only by the receipts its *other* rows would author.)

**A receipt names its recipient.** The `ack` payload carries the optional typed
member **`recipient {principal, host_id?}`**
([`docs/event-schemas.md`](../event-schemas.md); a `schema_minor` addition,
[PROTOCOL.md §19](../protocol/PROTOCOL.md)). The responder fills it from the row
the receipt answers, never from the request: `principal` is the row's recipient
`P` (`recipient_actor_id`) and `host_id` is `H` when — and only when — the row's
key includes the host (`host_id` of `broker_outbox` is non-empty, §6.5). A
receipt for a principal-wide row carries no `host_id`, because every credential of
`P` competes for that row and no host is the recipient. The reference broker
authors `recipient` on **every** receipt; the schema makes it a *production
requirement* (receipts at `schema_minor ≥ 1`) where a producer could not otherwise
tell receipts apart — a `group` broadcast, a `host` broadcast, and any host-keyed
row — and optional otherwise
([PROTOCOL.md §6.2](../protocol/PROTOCOL.md)). The member is not security-critical
and a v1.0 consumer ignores it; what it adds is that a producer can attribute a
receipt to one recipient instead of guessing, and a receipt **without** it is
unattributed — it concerns the event's one recipient if there is only one, and
covers none of several (§6.2).

**The ack outbox is the broker principal's outbox, and it obeys §8.2.** The
broker is an enrolled `service` principal with a stream of its own
([PROTOCOL.md §17.2.3](../protocol/PROTOCOL.md)), and an `ack` event is an
ordinary event of that stream — so the ack outbox is that principal's client
outbox and follows the same **sign at commit** rule (§8.2): everything that
identifies the event is fixed *in the transaction that decides it*, never at
send time.

1. The same transaction that records `delivered` or `processed`
   **mints, positions, signs and stores the complete event**: `event_id`
   (a ULID), the next `(stream_epoch, producer_seq)` from the **broker
   principal's single producer cursor** (§9.3 — inside that same serialized
   transaction, so the position is allocated exactly once and no other
   broker-side writer can take it), `producer_time`, the payload, and
   `sig` over the producer-signed core; the **canonical JCS bytes of the signed
   envelope** and its `core_digest` are written into the `broker_outbox` row
   (`kind = 'ack'`). An enrollment commit does exactly the same for its
   `identity.revision`, `enrollment.pending` or `enrollment.decision` (§9.2,
   enrollment binding), so the two paths share one dense sequence rather than
   racing for it.
2. A **single emitter** drains the broker outbox in **`producer_seq` order** —
   its cursor is the oldest un-emitted row, of any kind — submitting the
   **stored bytes verbatim** through the **normal admission path** (§9.2). It
   never rebuilds an envelope, never re-signs, never re-times, and never
   re-positions. Because positions are allocated inside the deciding
   transactions and drained in order, admission sees a dense sequence and the
   gap fence never fires on the broker's own stream.
3. When admission answers `accepted` — the first admission or its exact replay —
   the emitter marks the row `emitted` with the returned `origin_seq`.

**Operating the broker outbox.** The emitter is not optional infrastructure: it
drains on every broker start, after the §9.2 step 7 barrier and before the
responders answer anything new; the depth of un-emitted rows is a reported
diagnostic (`trenza broker status`); and the outbox is **bounded** like a
client's (§12.1) — at the bound, the delivery and enrollment transactions that
would mint a new row fail with `outbox_full` and their decisions are not taken,
which is backpressure rather than silent growth.

**What the bound counts.** The operand is the **projected signed-envelope bytes
of the un-emitted `broker_outbox` rows** — the length of the canonical JCS bytes
the deciding transaction is about to store in `envelope`, summed over every row
with `emitted = 0`, of any kind (an `ack` receipt, the genesis
`identity.revision`, `enrollment.pending`, `enrollment.decision`: they share one
outbox and one bound). A row the emitter has marked `emitted` is history and
holds no backpressure; **emission therefore releases capacity**, and counting
emitted rows would grow without any drain ever relieving the backpressure. A
deciding transaction accounts for **all** the rows it would insert at once, before
it writes anything: it projects the stored size of every new envelope (the bytes
are fixed at commit, §8.2, so the projection is exact, not an estimate) and
proceeds only if `size + projected ≤ outbox_max_bytes`. At the bound the
transaction **refuses with the typed `outbox_full`** — carrying the current size
(the un-emitted bytes), the bound and the oldest un-emitted `producer_seq`
([PROTOCOL.md §12.3](../protocol/PROTOCOL.md)) — **before writing anything**: no
delivery row, token, fetch record, ack row, cursor position or enrollment effect
changes, and a refused fetch leaves its `fetch_id` unused, so the same fetch
retried once the emitter has drained is answered normally. The exact boundary
(`size + projected = outbox_max_bytes`) is accepted. A transaction that would
insert no row — a `term` or `nak`, a deadline pass, the sweeps, and a delivery
of an `ack` event (above) — needs no room and is never refused for it.

**What "exactly once" claims, precisely.** The proved property is a **safety**
one: at most one admission per broker-outbox row, and every re-drive presents the
identity the row stored — so no event is *ambiguously duplicated*, and none is
lost to a crash, because the row survives it. It is **not** a liveness claim: a
stopped emitter leaves minted rows un-emitted, and nothing here promises
otherwise; what the product owes is the operation above.

**Why the bytes must be durable, not the fields.** Admission answers a retry as
an *exact replay* only when both the producer key **and** `SHA-256(JCS(core))`
match the tombstone (§9.2 step 3). If a crash lands between a successful
admission and the `emitted` mark, a restart that rebuilt the event from parts
would produce a different `producer_time` — and, with an advanced cursor, a
different `producer_seq`. Under the same `event_id`, a re-drive that passes the
fences of §9.2 and finds the tombstone would be refused `event_id_reuse`, because its
producer key or its digest differs; under a new `event_id` it would be a new
candidate, which admission accepts or refuses. Neither is a replay. Because the row
holds the exact bytes, the re-drive is byte-identical, and admission returns the
stored result when the fences pass and the tombstone is present. That is what
makes the claim true: an `ack` event is **never ambiguously duplicated and
never lost to a crash**, across both crash points — subject to the emitter
running — the operational condition stated above, not something the model
proves.

These emitted events are the **only** source of federated `delivered` /
`processed`. A **principal-signed** acknowledgement (`completed`, non-repudiation) remains a
sender-mode operation (§2.3) and is not produced here.

The emission boundary — both crash points and the at-most-once admission — is modeled
in [`specs/DeliveryResponder.tla`](../../specs/DeliveryResponder.tla).

---

## 8. Local-first persistence (`client.sqlite`)

### 8.1 Ownership

Suggested schema (informative; the normative requirement is the behavior, not
the DDL):

```sql
CREATE TABLE identity (
  actor_id TEXT NOT NULL, actor_kind TEXT NOT NULL,
  stream_id TEXT NOT NULL, stream_epoch INTEGER NOT NULL,   -- PROTOCOL.md §3.3
  host_id TEXT NOT NULL, store_label TEXT NOT NULL DEFAULT 'default',
  key_id TEXT NOT NULL
);
CREATE TABLE outbox (
  stream_epoch INTEGER NOT NULL,         -- every epoch restarts producer_seq at 1 (PROTOCOL.md §3.3)
  producer_seq INTEGER NOT NULL,         -- contiguous within its epoch
  event_id TEXT NOT NULL UNIQUE,         -- globally unique across epochs
  envelope BLOB NOT NULL,                -- JCS bytes, signed at commit (§8.2)
  state TEXT NOT NULL,                   -- queued_client | persisted_local | replicated_upstream
                                         --   | rejected | blocked | quarantined
                                         --   | dropped | released   (§8.3; the last two retained as history
                                         --     until an operator history purge)
  reason TEXT,                           -- typed reason for rejected / blocked / quarantined
  audit_note TEXT,                       -- REQUIRED to drop an entry (`trenza outbox drop`)
  released_as TEXT,                      -- a released entry's replacement event_id (§8.3)
  disposed_at TEXT,                      -- when the operator dropped or released the entry (§8.3)
  disposed_by TEXT,                      -- REQUIRED with disposed_at: the operator who did it
  committed_at TEXT NOT NULL,
  acked_at TEXT,
  PRIMARY KEY (stream_epoch, producer_seq) -- retained rows of an old epoch (quarantine, PROTOCOL.md §10.4) coexist with the new one
);
-- The submission record of a carrier (PROTOCOL.md §19, TRZ-VER-007): committed
-- after the check of the minors and before the first byte. A row replaces
-- the check of the minors for a repeat of the identical carrier to this broker: it applies
-- only when core_digest equals the core_digest of the outbox row. It is deleted with
-- the outbox row, and by `trenza outbox resequence` in the transaction that replaces
-- the core of the row (§8.3), because the new core was never sent. The migration that
-- adds this table also inserts, in the same transaction, a row for each carrier in state queued_client, blocked or quarantined,
-- with the broker that issued the credential of this store (TRZ-VER-010). It changes
-- no state: a blocked head still waits for the operator, and a quarantined entry is
-- not replayed (§8.3).
CREATE TABLE carrier_submission (
  event_id TEXT NOT NULL REFERENCES outbox(event_id) ON DELETE CASCADE,
  broker_id TEXT NOT NULL,               -- the broker that issued the credential in use
  core_digest TEXT NOT NULL,             -- of the producer-signed core that was sent
  started_at TEXT NOT NULL,
  PRIMARY KEY (event_id, broker_id)
);
-- Append-only audit of operator purges (§8.3), written in the SAME transaction
-- that deletes the rows (rejected rows, or history rows), so the evidence
-- outlives them. Outside the bound (§12.1).
CREATE TABLE purge_audit (
  purge_id TEXT PRIMARY KEY,             -- ULID of the invocation
  kind TEXT NOT NULL,                    -- rejected | history
  purged_at TEXT NOT NULL, operator TEXT NOT NULL, note TEXT NOT NULL,
  before_cutoff TEXT,                    -- the --before argument, when given
  event_ids TEXT NOT NULL,               -- JSON array of every event_id removed
  dispositions TEXT,                     -- history: JSON array, per removed row {event_id, state,
                                         --   released_as?, audit_note, disposed_at, disposed_by}
  rows_removed INTEGER NOT NULL, bytes_freed INTEGER NOT NULL
);
CREATE TABLE inbound_cursor (
  domain TEXT NOT NULL, subject TEXT NOT NULL, last_seq INTEGER NOT NULL,
  PRIMARY KEY (domain, subject)
);
CREATE TABLE inbound_dedup (event_id TEXT PRIMARY KEY, seen_at TEXT NOT NULL);
CREATE TABLE runtime_revision (
  revision_id TEXT PRIMARY KEY, vendor TEXT, model TEXT, runtime TEXT, created_at TEXT NOT NULL
);
CREATE TABLE checkpoint (name TEXT PRIMARY KEY, value BLOB NOT NULL, updated_at TEXT NOT NULL);
```

(`runtime_revision` rows exist only in an `agent`'s store, [PROTOCOL.md §4.4](../protocol/PROTOCOL.md).)

`inbound_cursor` and `inbound_dedup` are owned by **receiver mode** (§2.3): the
broker's delivery-state row governs redelivery, and these two tables stop a
receiver from re-processing across restarts.

### 8.2 Sign at commit, not at send (reference binding)

The client computes `sig` over the producer-signed core
([PROTOCOL.md §4.7](../protocol/PROTOCOL.md)) **in the enqueue transaction**, and
stores the signed JCS bytes in `outbox.envelope`. Nothing re-signs on the way
out.

Why this is the load-bearing choice:

- **The drainer never needs the private key.** A `trenza daemon` draining a store
  moves bytes that were already signed, so a long-running drain session holds no
  key material and a compromised drainer cannot forge an event (§8.3).
- **Replay is byte-identical.** A re-published entry has exactly the bytes the
  broker may already have tombstoned, so the exact-result replay of §9.2 step 3
  matches on `core_digest` and not merely on `event_id`.
- **Resequencing is the one exception, and it is sender-mode.** Renumbering an
  entry changes `producer_seq`, which is in the producer-signed core, so the
  entry MUST be re-signed — `trenza outbox resequence` therefore requires the
  signing key and is never available to the key-less drainer (§8.3). It is
  legitimate precisely because sign-at-commit is a client-side property and the
  abandoned numbering was never recorded (Phase A writes nothing).

### 8.3 The outbox drainer (Binding 4)

**At most one drainer per outbox store at a time**, enforced by an **OS advisory
lock on the store** held for the drain session:

- `trenza daemon` takes the lock and holds it for its session.
- `trenza send` commits, tries the lock **non-blocking**, drains if it gets it,
  and otherwise returns — the commit is durable, and a lock holder drains it
  under the liveness assumptions below.
- **Compaction only by the lock holder**, and only after a
  compaction-authorizing ack ([PROTOCOL.md §7.1](../protocol/PROTOCOL.md)).
- The co-located broker **never reads outbox files**. The outbox is the client's.

**Durable entry states.**

| State | Meaning | Exit |
|---|---|---|
| `queued_client` | committed, retryable | the drain |
| `persisted_local` → `replicated_upstream` | the ladder's producer-durability rungs | compaction, by the holder, after an authorizing ack |
| `rejected` | a **permanent Phase B** rejection: the broker recorded a rejected tombstone **and** advanced contiguity, so the drainer marks the entry and **continues with `N + 1`** | terminal for the drainer; cleared by an **audited operator purge** (below) |
| `quarantined` | a previous-epoch entry after the after-expiry re-baseline ([PROTOCOL.md §10.4](../protocol/PROTOCOL.md)) | **operator release or drop only** |
| `dropped` / `released` | the operator's terminal dispositions of a quarantined entry, with `audit_note`, `disposed_at` and `disposed_by`; a `released` row also names its replacement in `released_as` | **retained as history** (the audit row of the disposition, counted toward the bound, §12.1) until an **audited operator history purge** (below), once eligible |
| `blocked` | the **head** failed **Phase A** permanently — `principal_mismatch`, `host_mismatch`, a registry conflict, `authority_invalid`, or an unreconcilable stale/gap. Nothing was recorded and contiguity did not advance, so no successor can be admitted. The drainer marks the entry `blocked {reason}`, raises an operator diagnostic, and **stops draining that stream**. | operator resequencing, or `quarantined` by the after-expiry re-baseline |

**Operator remediation — resequencing under a new epoch**
([PROTOCOL.md §3.3](../protocol/PROTOCOL.md)). After the cause is fixed,
`trenza outbox resequence` opens a new epoch with a signed `stream.start` at
**`(last_epoch + 1, 1)`**, **re-signs** the blocked entry (or drops it, with an
audit note) and every successor **in commit order** as
`producer_seq = 2, 3, …` of the new epoch, then resumes. Contiguity is restored
and no entry is lost or reordered. The transaction that writes the re-signed rows also
deletes their `carrier_submission` rows (§8.1). A re-signed carrier is thus a first
submission, and the check of the minors applies to it (PROTOCOL.md §19). `trenza outbox release <id>` re-publishes a
quarantined entry as a **new** event (`causation_id` = the quarantined
`event_id`, except on an `external.*` entry — below) and sets the held row to
`released` with `released_as` = the new `event_id`, in one transaction;
`trenza outbox drop <id>` requires an audit note. Both record `disposed_at` and
`disposed_by`, the identity of the operator who ran the command, in the same
transaction; so does
the drop of a blocked head under a resequence.
Resequencing needs the signing key and is therefore a **sender-mode operator
command, never the key-less drainer** (§8.2).

**Releasing or dropping a quarantined `external.*` entry.** A bridge's
store (§9.4) holds a mapping row per admitted `(source, id)` beside the outbox
([PROTOCOL.md §15.3](../protocol/PROTOCOL.md)), and the External family forbids
every correlation field. So on an `external.*` entry:

- **The replacement is an ordinary external event.** Its envelope equals the
  held one in every member except `event_id`, `stream_epoch`, `producer_seq`
  and `sig`: a fresh `event_id`, the next `producer_seq` of the current epoch, a
  new signature, **no `causation_id`** (nor any other correlation field), and
  the held event's `producer_time`, `payload`, lifted fields and `context`
  verbatim. With `time_source = source` that `producer_time` is the payload's
  `time` in UTC; with `bridge` it is the original receive time. A release MUST
  NOT commit anything else: a `causation_id` is `external_correlation_forbidden`,
  and a fresh `producer_time` on a source-timed payload is `lift_inconsistent`.
- **The held row is the audit row.** It is retained as `released` (with
  `released_as`) or `dropped`, with `audit_note`, `disposed_at` and
  `disposed_by`. A release
  inserts the replacement and updates the held row in **one transaction**, so a
  crash leaves either the held row `quarantined` and no replacement, or both
  rows written. `released_as` is the **only** link to the replacement.
- **The mapping row is never written** by a release or a drop. It still names
  the original `event_id` and `queued_at`. Until it actually expires, an exact
  retry of the key is answered `200 replayed` with those values and writes
  nothing. That holds whether the held row is quarantined, dropped or released.
- **Expiry eligibility.** A mapping row may be expired (by the admission
  transaction for the keys it touches, or by a sweep) only when no live copy of
  its event remains **and** a full mapping horizon has passed since the latest
  durable fact about the key. "No live copy" means that every row on the chain
  from its `event_id` through `released_as` is compacted, purged after
  rejection, `dropped`, or `released` to a successor that passes the same test.
  At an absent event, look up that exact `event_id` in `purge_audit.event_ids`
  for `kind = rejected`. A match settles that event and contributes its
  `purged_at`. An acknowledged compaction contributes no timestamp. Both
  expiry paths use the same inclusive boundary: the current time MUST be at
  least one mapping horizon after the maximum of the original `queued_at`,
  every `disposed_at` on the chain and every matching `purged_at`. This maximum is
  the retention start of the row ([PROTOCOL.md §10.4](../protocol/PROTOCOL.md)).
  This rule applies to the original event and to a successor at any depth. A `quarantined`,
  `blocked`, `rejected`, `queued_client` or not-yet-compacted ladder row keeps
  the mapping alive. After expiry the key is an ordinary new admission with a
  new `event_id`. A `dropped` or `released` row is retained at least until its
  mapping row has expired, and leaves the store only through the history purge
  below.

The lifecycle, its atomicity and the retry answers before and after expiry are
modeled in [`specs/Ingress.tla`](../../specs/Ingress.tla) (`Quarantine`, `Drop`,
`Release`, `ExpireOnlyWhenSettled`, `ReleaseLinked`), and the `bridge-recovery`
fixtures of [`conformance.md`](../conformance.md) §8 state them on concrete rows.

**Clearing `rejected` entries.** A `rejected` row is terminal for the drainer but
still occupies the store and still counts against the bound (§12.1), so a stream
that keeps producing permanently-rejected events would otherwise fill up with no
legal way out. `trenza outbox purge --rejected [--before <time>] --note <audit-note>` deletes those
rows — and **only** those: it refuses a `queued_client`, `blocked` or
`quarantined` row, whose remediations are `resequence`, `release` and `drop`. It
is **audited durably**: the deletion and an append-only `purge_audit` row —
the operator's note, the cutoff, the time, the operator identity and **every
`event_id` removed** — are committed in **one transaction**, so the evidence
outlives the rows it describes (a purge that deleted the only record of itself
would not be an audit at all). It is safe by construction: the broker already holds the rejected
**tombstone** and has already advanced contiguity, so the evidence a later
replay is answered from lives on the broker side, not in the client store
(§9.2 step 3, [PROTOCOL.md §10.3](../protocol/PROTOCOL.md)). Purging frees the
bytes and the bound accounting falls; nothing about the broker's record changes.

**Purging history rows.** A `dropped` or
`released` row counts toward the bound (§12.1) for as long as it is retained, so
without an exit every disposition would spend bound capacity for the life of the
store. `trenza outbox purge --history [--before <time>] [<event_id> …] --note
<audit-note>` is that exit, and the **operator** is its only actor: no drainer,
sweep or expiry step removes a history row. It takes the store's write lock
(§8.4), not the drain lock, and needs no key. A history row `h` is **eligible**
when both hold:

1. **No live copy remains on its chain:** every row on the chain from `h`
   through `released_as` is absent (compacted or already purged), `dropped`, or
   `released` to a successor that passes the same test. A `queued_client`,
   ladder, `quarantined`, `blocked` or `rejected` row on it keeps `h`.
2. **In a bridge store, no mapping row's chain reaches `h`:** the mapping row
   `h` belongs to has been removed by an **actual expiry step**. The expiry check
   walks `h`'s `released_as` and reads its `disposed_at`, so a purge before the
   expiry could let the mapping expire under a live replacement, or before a full
   horizon has passed since the latest disposition. Elapsed time alone is never
   enough. A multi-release chain `E1 → R1 → R2` shares the one mapping naming
   `E1`, so none of its rows is eligible before that mapping expires.

An ordinary client store has no mapping table, so condition 1 is its rule: a
`dropped` row is eligible at once, a `released` row once its replacement chain is
settled. So is a bridge store's row for a native event. Every selected row must be
eligible; an invocation that **names** an ineligible row is refused whole, and
under `--before` alone the selection is the eligible rows disposed before the
cutoff. The command refuses every row that is not `dropped` or `released`.

The purge deletes the rows and appends a `purge_audit` record (`kind =
history`) in **one transaction**: the purging operator, the note, the cutoff, the
time, every removed `event_id`, each row's disposition — `state`, `released_as`,
`audit_note`, `disposed_at` and `disposed_by` — the row count and the bytes freed.
A crash leaves both or neither. The disposing operator and every link of a
release chain therefore outlive the rows. The bound accounting falls by the bytes
freed; the mapping, every live row and the broker are untouched.
[`specs/Ingress.tla`](../../specs/Ingress.tla) (`Purge`, `HistoryOutlivesMapping`) models
condition 2, and [`specs/OutboxDrainer.tla`](../../specs/OutboxDrainer.tla)
(`PurgeHistory`) the refusal of every other state, both with the atomic audit. The
`bridge-recovery` fixtures state the rule on concrete rows.

**Liveness, stated honestly.** The drain makes progress under these assumptions:

- The drainer eventually holds the lock, and completes the publish and the record of the
  outcome for each head.
- The broker is eventually reachable, and transient outcomes stop.
- Admission decisions are deterministic.
- The current epoch stays open: the registry entry of the stream does not expire, and no
  operator command changes the queue.

Then the drain continues in commit order **until every `queued_client` entry of the
current epoch has reached `persisted_local` / `replicated_upstream` or `rejected`, or
until the head becomes `blocked`.** The reference does **not** assume eventual Phase A
admissibility. Entries that the drain does not finish stay in the store:

- After a head blocks, its successors stay `queued_client` until an operator resequences
  the stream or the client re-baselines it.
- The expiry of the registry entry changes no entry in the store. The entries stay as they
  are until the client reconnects and registers the stream again with a signed
  `stream.start` ([PROTOCOL.md §3.3](../protocol/PROTOCOL.md)), before or after a head
  blocks. This re-baseline puts every `queued_client` or `blocked` entry of the old epoch in
  `quarantined`. A `quarantined` entry reaches a terminal state only through operator action
  (`release` or `drop`).

The lock, the takeover after a holder's death, the lost-reply window and its
idempotent re-publish, the entry states, the blocked head and both remediation
paths are modeled in
[`specs/OutboxDrainer.tla`](../../specs/OutboxDrainer.tla), paired with
[`docs/models/outbox-drainer.md`](../models/outbox-drainer.md).

### 8.4 Client-side enqueue concurrency

Enqueue takes a **different lock** from the drain, and the distinction is
load-bearing:

| Lock | Scope | Held by | Duration |
|---|---|---|---|
| **SQLite write lock** on `client.sqlite` | one enqueue | whichever caller is committing | one transaction |
| **OS advisory lock** on the store | one drain session | the drainer (§8.3) | the session |

Several in-process callers (a harness session, an MCP tool call, a `trenza send`)
MAY enqueue concurrently into one store: each enqueue is **one transaction** that
allocates the next `producer_seq` from `identity`, signs (§8.2), and inserts the
`outbox` row, so `producer_seq` is dense and gap-free in commit order. Holding
the SQLite write lock does **not** give a caller the right to drain, and holding
the drain lock does **not** block enqueues. A writer that cannot take the SQLite
write lock retries; a caller that cannot take the drain lock simply returns.

---

## 9. Broker acceptance

### 9.1 Durable-accept binding (reference binding)

The protocol's **authoritative log** and its durable accept
([PROTOCOL.md §9](../protocol/PROTOCOL.md)) are bound to the broker's embedded
JetStream domain: a file-backed JetStream stream is the authoritative log, and
`persisted_local` is returned **only after** a JetStream `PubAck` carrying the
stream sequence. The search projection is SQLite FTS5 + metadata
([PROTOCOL.md §13.2](../protocol/PROTOCOL.md), §13.2 below). The two-phase
admission rule is protocol (§9); the interposed admission responder that
implements it is §9.2.
The bridge-side ingress gate is protocol
([PROTOCOL.md §15.3](../protocol/PROTOCOL.md)) and nothing substrate-specific
remains in the protocol's §9.

### 9.2 The admission responder — the singular admission order (Binding 1)

**Clients never publish into a JetStream-captured subject.** They publish by
**request/reply** to `trenza.in.<P>.<H>.<C>.<stream_id>.<stream_epoch>`, served by
the broker's **admission responder** — a **single writer per domain**. The order
below is singular: it is not a set of checks that may be reordered.

This subject is the NATS binding of the submission exchange (X2, X3 of
[PROTOCOL.md §22.1](../protocol/PROTOCOL.md)). The same responder also serves
the HTTP binding's `POST /v1/events`
([HTTP-BINDING.md §6](../protocol/HTTP-BINDING.md)): the HTTP front end runs
steps 1–6 of the binding's check order (HTTP-BINDING.md §5.4: resource,
authentication, the fence pre-check, media type, size, parse), resolves the
bearer credential to `(P, H, C)`, and hands these results of its parse to step 1:
the octets of the body after it removes the content coding, the parsed envelope,
and each defect of the closed JSON domain. Step 1 then does the same checks and
computes the same identity for both bindings. It does not parse the body again.
Step 0 is NATS-only, because HTTP pairs a response with its request. Every reply body
is the HTTP binding's body (§3.5, BR3): the accepted body of HTTP-BINDING.md
§6.3, or its error body with the typed code and the phase.

0. **The reply gate and the fence pre-check — before the parse, because the parse can
   produce a reply.**
   The request subject must match this responder's own pattern, and `Reply-To`
   must be the authenticated endpoint's `_INBOX.<P>.<H>.<C>.<nonce>` in the closed
   grammar of §3.5, for the `(P, H, C)` the **request subject** proved. A failure
   here is **silent**: no reply, nothing recorded, a diagnostic only. It must
   precede the parse, or an attacker-chosen `Reply-To` would receive the parse
   rejection — the very cross-principal publish the gate exists to prevent. The
   delivery responder runs the identical gate as its own step 0 (§7.3).

   **The pre-check of the transport fence** comes next, also before the parse, because
   the request subject alone proves `(P, H, C)`. `C` MUST be an `active` credential of
   `(P, H)` and `P`'s pin MUST be `pinned` ([PROTOCOL.md §17.2](../protocol/PROTOCOL.md)):
   `principal_retired`, else `principal_suspended`, else `credential_revoked`, to the
   gate-approved reply subject; nothing recorded. For HTTP, the front end did this
   pre-check before it read the body (HTTP-BINDING.md §5.4, step 3). Both bindings thus
   answer with the fence code also when the envelope has an error. The pre-check is
   cheap and does not decide alone: the same predicate is **evaluated again inside the
   step-6 transaction**, which is where it binds. **This fence is never bypassed.**
1. **Parse the envelope and compute its submission identity**
   ([PROTOCOL.md §10.3](../protocol/PROTOCOL.md)). The parser keeps the octets of
   the envelope as submitted, after it removes a content coding, and it reports
   each defect of the closed JSON domain, repeated member names included. The
   reference judges `schema_major` first: a missing, repeated or out-of-domain one, or
   one without its form, gets `envelope_unparseable`, and a valid higher one gets
   `unsupported_schema_major` before any other member is judged (`TRZ-ACC-002`). The reference then checks the binding
   members (`TRZ-ACC-001`), and after that it computes the identity:
   - An envelope inside the domain is canonicalized (JCS). Its identity is its
     `core_digest`, in the form `sha256:<64 hex>`.
   - An envelope outside the domain, whose binding members are all valid
     (`TRZ-ACC-001`), has no canonical form. The reference does not canonicalize
     it. Its identity is the SHA-256 digest of the octets, in the form
     `octets-sha256:<64 hex>`, which never equals a `core_digest`. The envelope
     goes on to step 2. When it is fresh and passes Phase A (steps 2 to 4), step 5 refuses
     it with `json_domain_violation`. A refusal of an earlier step comes first, for example
     `sig_missing` or `sig_invalid` of step 4.
   - An envelope that the parser cannot read, with a valid higher `schema_major`, or
     with a defect in a binding member → a typed Phase A reject **to the gate-approved reply subject**;
     nothing recorded.
2. **Minimal authenticated binding (the identity fence) — before any replay.**
   The subject's `(P, H)` MUST equal the envelope's `actor.id` and
   `context.host_id`, the envelope's `actor.kind` MUST equal the enrolled kind of `P`
   ([PROTOCOL.md §9, §17.2](../protocol/PROTOCOL.md)), and the subject's
   `<stream_id>.<stream_epoch>` MUST equal
   the envelope's stream fields. Mismatch → `principal_mismatch` (also for the kind) /
   `host_mismatch`; nothing recorded. All these checks come before the lookup of step 3,
   so a candidate with a stored `event_id` and another kind is `principal_mismatch`, not
   `event_id_reuse` (PROTOCOL.md §10.3).
3. **Replay-or-fresh.** Look up `event_id` in the **acceptance index**, whose
   entries are **exact-result tombstones**
   `{event_id, producer key (stream_id, stream_epoch, producer_seq), digest:
   the submission identity of step 1, result: accepted | rejected, reason?,
   origin_seq?, broker_time}` ([PROTOCOL.md §10.3](../protocol/PROTOCOL.md); the three
   coordinate columns of `acceptance_index`, §9.3). The producer key is inside
   the producer-signed core (§4.7) and inside the submitted octets, so an equal
   digest already implies an equal key; the rule states both so that a tombstone read is a two-column
   comparison and never a digest recomputation.
   - Hit with an equal producer key **and** an equal digest → **exact replay**:
     build the reply again from the tombstone, and stop. The reply has the stored
     `result`, `reason`, `origin_seq` and `broker_time`, and `replayed: true`
     ([HTTP-BINDING.md §6.3](../protocol/HTTP-BINDING.md)). Only the first answer
     has `replayed: false`, so the replay differs from it in that member. An exact replay bypasses only
     the *mutable* checks below (the registry expectation, policy) — **never the
     transport fence or the identity fence of step 2**.
   - Hit with a different key or digest → the candidate is not this `event_id`;
     it is a **reused** one. The reference answers a typed
     **`event_id_reuse`** (also when one identity is a `core_digest` and the other
     one is a digest of octets) — the code that
     [PROTOCOL.md §22.4](../protocol/PROTOCOL.md) names for this refusal on
     every binding (the acceptance index is authoritative by `event_id`,
     [PROTOCOL.md §10.3](../protocol/PROTOCOL.md)). It is part of
     **Phase A**, the binding half: a candidate whose `event_id` is already
     durably bound to a different core is not bound to a position, so — like
     every Phase A failure — it **records nothing and advances nothing**. The
     registry cursor is untouched and no sequence number is consumed (only
     Phase B can consume one, [PROTOCOL.md §9](../protocol/PROTOCOL.md)); the
     client MUST mint a new `event_id` to publish the differing core.
   - Miss → fresh.
4. **Fresh — Phase A (the rest of the binding; writes nothing on failure):** the stream is registered to `P`, or is being
   registered by a signed `stream.start`; the candidate is **exactly**
   `(expected_epoch, expected_seq)`; and **every required signature verifies**
   — the always-signed control events unconditionally, every event when
   `require_signatures` is on — against the pinned key — for a broker principal,
   the `broker_key` of its effective attestation at the event's instant
   ([PROTOCOL.md §17.2.3](../protocol/PROTOCOL.md)) — with a supported
   `alg`. An envelope outside the closed JSON domain has no signed core. When a
   signature is required, a missing `sig` is `sig_missing`, and a `sig` that is present, also with the
   value `null`, does not verify, whatever its `alg` is (`sig_invalid`, PROTOCOL.md §4.2, §9). Failures: `stream_unregistered`, `stream_key_conflict` /
   `stream_id_conflict`, `authority_invalid`, `sig_missing` / `sig_invalid` /
   `alg_unsupported`, and the stale and gap positions `epoch_stale` /
   `epoch_gap` / `seq_stale` / `seq_gap` of
   [PROTOCOL.md §22.4](../protocol/PROTOCOL.md). Nothing recorded.
5. **Fresh — Phase B (content only):** the closed JSON domain first
   (`json_domain_violation`), then the inline limit (`inline_event_too_large`,
   `TRZ-ACC-004`), then allowed-types-per-kind (a broker that supports no carrier refuses
   `standalone.event` here), then for a carrier its own checks
   ([`event-schemas.md`](../event-schemas.md), "Phase B checks of the inner event"): row 1
   of the table (`carrier_requires_minor`), the supported minor
   (`carrier_minor_unsupported`, `TRZ-FAM-249`), and rows 2 to 7, with the code of the
   first one that fails. Only then come the other content checks, for an event of every type: the
   structure of the envelope (`envelope_invalid` when no other code is stated), the payload schema,
   and the closed `context` schema. After them come the checks that need enrollment state:
   the `on_behalf_of` delegation grant (`delegation_not_granted`,
   [PROTOCOL.md §3.1, §17.2.1](../protocol/PROTOCOL.md)) and, for an `identity.revision`, the
   pin state, the epoch and the key history of the subject. The last one is **entitlement
   materialization** (§6.5). A **permanent** failure
   → a rejected tombstone with the submission identity of step 1, except for a first
   `stream.start`, which writes nothing (the carve-out of step 6); a **transient** failure → a retryable reply, nothing
   recorded.
6. **Durable decision, then the append, then the reply.** The transport fence of step 0
   and every write of pin or credential state — a revocation this responder
   admits, a credential the **enrollment responder** revokes on a re-issuance
   (§17.7), a restore — are linearized by the **one serialized SQLite store**,
   never by the log ([PROTOCOL.md §17.2](../protocol/PROTOCOL.md)); the
   enrollment responder is a second writer of that store, so the decision must
   be durable **before** the record can reach the log, or a credential revoked
   between the append and the transaction would leave an authoritative record
   the fence refuses. The order is therefore **reserve, append, finalize**:
   - **Reservation** — one serialized SQLite transaction evaluates the fence
     (step 0) and the Phase B decision under the store's current pin and
     credential state, and commits a **`pending_acceptance` row** (§9.3) for
     the `event_id`: the forecast `origin_seq`, the `(P, H, C)` the fence was
     judged for, the producer key, `core_digest`, **the entitlement effect** —
     the recipient set resolved from the routing and the membership watermark
     *in this transaction* (§6.4), as the recipient keys and the watermark —
     and, for an `identity.revision`, the pin effect the finalization will
     apply verbatim. **A rotation also claims its key here**: the same
     transaction inserts the key into `key_ownership` (§9.3, `source =
     'reserved'`), and a duplicate is the `key_already_enrolled` of Phase B —
     so the key is exclusive from the reservation on. An enrollment or an
     attestation that meets the claim in the window before the append is
     refused against it exactly as against a pin (the enrollee picks another
     key or retries); the **federation finalizer**, which cannot pick another
     key for a record its home already made authoritative, **defers** instead
     of refusing — it leaves the record at the head of its source with the
     cursor unadvanced and retries once the claim has become a pin (then
     `key_collision`, permanent) or been discarded (then the record applies),
     §14.2. Without the claim the finalization could meet a taken key *after*
     an authoritative record existed, a state no serial order allows.
     The row is the durable decision and nothing else is visible yet: it is
     **not** a tombstone (step 3 reads `acceptance_index` only), the single
     writer holds at most one, and a client never observes one because the
     barrier (step 7) clears every pending row before a publish is answered — a
     retry therefore meets either the final tombstone or a fresh admission,
     never a pending decision.
     A credential the enrollment responder revokes *after* this commit does not
     touch a decision already made — the request observed the credential active
     and is ordered before the revocation, exactly the precedence the protocol
     states — and one it revoked *before* is what the fence just refused.
   - **Acceptance:** the JetStream write with the reserved **forecast
     `origin_seq`** (below), then **one serialized SQLite transaction**
     finalizing the pending row into the accepted tombstone (with `origin_seq`
     and `core_digest`), the registry cursor `(last_epoch, last_seq)`, the
     entitlement rows — one per recipient key **the reservation recorded**, at
     the recorded watermark, with the dense `recv_seq` assigned *here* (only a
     finalized record takes one, so the order stays dense across discarded
     reservations) — **and, for an accepted
     `identity.revision`, its pin effect** ([PROTOCOL.md §17.2](../protocol/PROTOCOL.md)):
     for a rotation the `pin_store` row (`key_epoch`, the key, `state =
     'pinned'`) and a `pin_history` row; for a revocation with `retire: false`
     `state = 'suspended'` and every `credentials` row of the subject
     `revoked`; for `retire: true` the **retirement effect** — `state =
     'retired'`, every credential `revoked`, every `stream_reservations` row of
     the subject `retired` and its `stream_registry` row released. A restore
     (an authority rotation of a suspended subject) writes the pin and leaves
     the credentials revoked. Effect, tombstone and cursor are one transaction
     — the finalizing transaction also **deletes the `pending_acceptance` row**
     and, for a rotation, turns the key's `key_ownership` claim into the pin
     (`source = 'revision'`; the claim was made at reservation, so the
     finalization never meets a taken key) — **then** the reply. After
     the commit the broker **revokes the NATS
     user** of every credential the transaction revoked (§17.6): a post-commit,
     idempotent action retried until it succeeds, which disconnects the
     credential's connections; it is never the fence (§3.5).
   - **Permanent rejection:** **one transaction** committing the rejected
     tombstone and the advanced registry cursor — then the reply. **The one
     carve-out:** a permanent Phase B rejection of a **first** `stream.start`
     — a `stream_id` the registry has never seen — **writes nothing at all**:
     no tombstone, no registry row, no reservation ([PROTOCOL.md §9](../protocol/PROTOCOL.md),
     "binds nothing and advances nothing … the key stays free"). The reply is
     the only effect. A tombstone here would be worse than useless: the
     acceptance index's producer-key uniqueness would reserve
     `(stream_id, 1, 1)`, and the corrected opener the protocol tells the client
     to re-send at `(1, 1)` under a **new** `event_id` could never be admitted.
     An already-registered stream's rejected opener at `(last_epoch + 1, 1)` is
     tombstoned like any other permanent rejection.

   The reply is a **network effect after the durable decision**; a lost reply is
   recovered by the client's retry, which is an exact replay of the committed
   result (step 3). **The tombstone and the cursor are never visible
   separately.**

**Non-circular `origin_seq` and `broker_sig`.** `broker_sig` must cover
`origin_seq`, but JetStream assigns the stream sequence only *after* storage. The
single-writer responder therefore keeps a **serialized global-sequence
forecast**:

- it learns the stream's last sequence `L` (stream info at open; updated from
  every PubAck);
- it forecasts `origin_seq = L + 1`, computes `core_digest` and `broker_sig` over
  the forecast, and publishes with **`Nats-Expected-Last-Sequence: L`** — the
  **stream-level** expectation, which reserves exactly the next global sequence
  and makes a per-subject fence unnecessary;
- if the stream advanced meanwhile the publish is refused (a fence failure); on
  success the PubAck sequence **MUST** equal the forecast — a mismatch is an
  invariant violation that **halts the responder**.

**Lost PubAck.** After the publish deadline the responder re-reads the stream's
last sequence and the last message by subject (direct get). If a stored record
carries this `event_id`, the write landed at that sequence — proceed with the
transaction. Otherwise the sequence was not consumed — retry the publish once
with the re-learned `L`; if that `L` differs from the reserved one, the retry
is a re-forecast and **re-enters step 6's reservation** — never a re-forecast
of the row in place: **one transaction discards the stale reservation and
commits the fresh one** at the new position (releasing and re-taking a
rotation's `key_ownership` claim with it), so the one-row-per-`event_id` and
one-claim-per-key invariants hold on the live path and step 7's barrier is
only the crash-path fallback for a stale row a crash left behind.
`Nats-Msg-Id` stays an optimization (§10.1).

7. **Crash and fence recovery.** The JetStream write and the SQLite transaction
   are not atomic. On restart the responder runs the **index rebuild barrier**
   over the **`pending_acceptance` rows** (§9.3) — every reservation not yet
   finalized: a pending row whose record **is** in the log at its reserved
   `origin_seq` is finalized exactly as the acceptance transaction would have —
   the tombstone, the cursor, the entitlement rows **and the record's own pin or
   retirement effect** in one transaction, from the decision the reservation
   recorded — the recipients and watermark, the pin effect — **not re-judged**:
   the decision was linearized with every revocation at reservation time, and
   a membership change the federation finalizer applied between the reservation
   and the restart never reaches these rows (the traces
   `crash-reservation-finalized-as-recorded` and
   `crash-reservation-discarded-record-never-landed`,
   [`docs/conformance.md` §3](../conformance.md)) — and a pending row whose record never reached the log
   is **discarded** (nothing was consumed; a rotation's `key_ownership` claim
   is deleted with it, so the key is free again; the client's retry is a fresh
   admission that re-claims it or meets whoever took it meanwhile). A log record with no reservation cannot exist, because nothing is
   appended before its reservation commits. All of this runs **before answering
   any publish**. A
   fence failure (`Nats-Expected-Last-Sequence` mismatch) means the forecast is
   stale, which with a single writer happens only across a restart or a lost
   PubAck: re-learn `L` and the last message by subject, re-run step 3 **after**
   the barrier, then replay or re-forecast and retry the write once. **A
   re-forecast re-enters step 6's reservation**: `forecast_origin_seq` is
   immutable for the life of a row and is the barrier's only locator, so a
   row is never re-forecast in place — the retry commits a **fresh**
   `pending_acceptance` row at the new forecast (re-claiming a rotation's key
   in `key_ownership`), and the stale row, whose record never landed at its
   position, is the barrier's to discard; the append therefore still follows
   its own reservation, and no record can reach the log with no reservation
   naming its position. **Never reply before the outcome is known.**

**Enrollment binding.** The enrollment transcripts of
[PROTOCOL.md §17.2.1–§17.2.2](../protocol/PROTOCOL.md) are served by the
**enrollment responder** on the broker-owned enrollment listener (§17.7, Binding
6), not on a NATS subject. Its state — the **pin store**, the **token ledger**,
the **host registry**, the **enrollment records** (the closed state machine and
the local-first commit protocol of
[PROTOCOL.md §17.2.1](../protocol/PROTOCOL.md)), the **issued-nonce table** (every
`nonce_b` with the connection it was issued on, consumed atomically with its
answer, retained until `expires_at` plus the replay horizon), and the broker's
own **attestations** — are broker-local SQLite tables (§9.3), written in the same
serialized transaction as the pin. The **genesis `identity.revision`** then goes
through this responder like any event: the broker's control-plane publisher is
an ordinary client holding the **broker principal's** credential `(B, H_B)`
(§3.5), publishes on `trenza.in.<B>.<H_B>.<C_B>.<stream_id>.<stream_epoch>`, and
allocates `(stream_epoch, producer_seq)` from the **broker principal's own
stream cursor** — never the authority principal's — so Phase A verifies it
against the broker's pin exactly as [PROTOCOL.md §17.2.3](../protocol/PROTOCOL.md)
requires; the enrollment record stores the genesis `event_id` at the write and its
`origin_seq` at local finalization (§9.3), and the restart reconciliation of
[PROTOCOL.md §17.2.1](../protocol/PROTOCOL.md) re-drives an unacknowledged genesis
write through the exact-result tombstone. `enrollment.pending` and broker-issued
`enrollment.decision` events take the same path.

### 9.3 Broker-local storage (reference binding)

Suggested schema (informative; the normative requirement is the behavior, not
the DDL). All of it lives in one broker-local SQLite database, and every write in
the admission path happens inside the single serialized transaction of §9.2
step 6.

```sql
-- The stream registry (§3.3). Forward key is the PRIMARY KEY; reverse
-- uniqueness is the UNIQUE index. Reservation rows are never deleted.
CREATE TABLE stream_registry (
  actor_id TEXT NOT NULL, host_id TEXT NOT NULL, store_label TEXT NOT NULL,
  stream_id TEXT NOT NULL,
  last_epoch INTEGER NOT NULL, last_seq INTEGER NOT NULL,
  capabilities BLOB,                     -- protocol_capabilities from stream.start (PROTOCOL.md §19)
  registered_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  PRIMARY KEY (actor_id, host_id, store_label),
  FOREIGN KEY (stream_id) REFERENCES stream_reservations (stream_id)
);
CREATE UNIQUE INDEX stream_registry_live_stream ON stream_registry (stream_id);

-- The reverse reservation (§3.3): permanent, one row per stream_id, never
-- deleted and exempt from every sweep. It outlives the forward row, which is
-- released with the key on retirement or expiry.
CREATE TABLE stream_reservations (
  stream_id TEXT PRIMARY KEY,
  actor_id TEXT NOT NULL, host_id TEXT NOT NULL, store_label TEXT NOT NULL,
  state TEXT NOT NULL,                   -- live | retired | expired  (retired is final)
  last_epoch INTEGER NOT NULL,           -- the epoch floor; travels with the reservation
  last_seq INTEGER NOT NULL,
  reserved_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

-- The host registry (§3.4). host_id is broker-minted.
CREATE TABLE host_registry (
  host_id TEXT PRIMARY KEY, label TEXT, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL
);

-- The acceptance index (PROTOCOL.md §10.3): exact-result tombstones, retained
-- for at least the replay horizon from broker_time and outliving the event
-- bodies. An increase of the horizon does not bring back a deleted row
-- (PROTOCOL.md §10.4). The search
-- projection (§13.2) reads an accepted row as the core of its body-less set. A
-- rejected row is never indexed.
CREATE TABLE acceptance_index (
  event_id TEXT PRIMARY KEY,
  stream_id TEXT NOT NULL, stream_epoch INTEGER NOT NULL, producer_seq INTEGER NOT NULL,
                                         -- ^ the PRODUCER KEY of step 3 / PROTOCOL.md
                                         --   §10.3, stored for accepted and rejected
                                         --   tombstones alike (the unique index below)
  digest TEXT NOT NULL,                  -- the submission identity (PROTOCOL.md §10.3):
                                         --   core_digest, sha256:<64 hex> over JCS(core);
                                         --   or octets-sha256:<64 hex> for an envelope
                                         --   outside the JSON domain (rejected rows only)
  result TEXT NOT NULL,                  -- accepted | rejected
  reason TEXT,                           -- set iff result = 'rejected'
  origin_seq INTEGER,                    -- set iff result = 'accepted'
  broker_time TEXT NOT NULL
);
CREATE UNIQUE INDEX acceptance_index_producer_key
  ON acceptance_index (stream_id, stream_epoch, producer_seq);

-- The reservation (§9.2 step 6, reserve/append/finalize; PROTOCOL.md §9, §17.2):
-- the DURABLE DECISION for one candidate, written before its record can reach
-- the log and deleted by the finalizing transaction that turns it into the
-- accepted tombstone above. It is NOT a tombstone: exact replay (step 3) reads
-- acceptance_index only, and a client can never observe a pending row because
-- the rebuild barrier (step 7) finalizes or discards every pending row before a
-- single publish is answered. The single writer holds at most one row at a
-- time. A permanent Phase B rejection writes its rejected tombstone directly
-- (no append, so no reservation); that of a first stream.start writes nothing.
CREATE TABLE pending_acceptance (
  event_id TEXT PRIMARY KEY,
  stream_id TEXT NOT NULL, stream_epoch INTEGER NOT NULL, producer_seq INTEGER NOT NULL,
                                          -- ^ the producer key (as in acceptance_index)
  forecast_origin_seq INTEGER NOT NULL,  -- the reserved position L + 1 (published under
                                          --   Nats-Expected-Last-Sequence: L); immutable for the
                                          --   life of the row — the barrier's only locator
  core_digest TEXT NOT NULL,
  actor_id TEXT NOT NULL, host_id TEXT NOT NULL, credential_id TEXT NOT NULL,
                                          --   the (P, H, C) the fence was judged for
  decision TEXT NOT NULL,                 -- accepted (the only value that is appended)
  recipients BLOB NOT NULL,               -- the ENTITLEMENT EFFECT (§6.4): the recipient
                                          --   keys {P[, H]} resolved at reservation, a
                                          --   JSON array the finalization writes verbatim
  entitled_at_watermark INTEGER NOT NULL, -- the membership watermark they were resolved at
  pin_effect BLOB,                        -- for an identity.revision: the effect the
                                          --   finalizing transaction applies verbatim
  reserved_at TEXT NOT NULL
);
-- Every effect the finalization writes is recorded here at reservation —
-- recipients and watermark, pin effect — so the restart barrier (§9.2 step 7)
-- finalizes a landed record from this row alone and never re-resolves anything
-- under the membership, pin or credential state the restart finds.

-- Entitlement + delivery state (§6.5, §7.3). One row per (event, recipient).
-- host_id is the EMPTY STRING for principal-wide inbox rows and the host for
-- host-scoped and stream-target rows: it is part of the primary key, and SQLite
-- does not enforce uniqueness across NULL key columns, so a NULL here would
-- admit duplicate entitlement rows on the majority delivery path.
CREATE TABLE delivery_state (
  event_id TEXT NOT NULL, recipient_actor_id TEXT NOT NULL,
  host_id TEXT NOT NULL DEFAULT '',       -- '' = the principal-wide inbox row
  origin_seq INTEGER NOT NULL,            -- the ORIGIN's number: identity, not order
  recv_seq INTEGER NOT NULL,              -- this domain's dense acceptance order:
                                          --   what fetch orders by, local or sourced
  entitled_at_watermark INTEGER NOT NULL, -- the membership watermark (a recv_seq)
  state TEXT NOT NULL,                    -- entitled | delivered | processed
                                          --   | terminated | exhausted | expired
  attempt INTEGER NOT NULL DEFAULT 0,
  delivery_token TEXT,                    -- the ACTIVE per-attempt token; NULL unless delivered
  endpoint_host_id TEXT,                  -- the endpoint holding the attempt: the host
  endpoint_credential_id TEXT,            --   AND the credential (P, H, C) — a re-issued
                                          --   credential on the same host is another endpoint
  fetch_id TEXT,                          -- the client-minted ULID of that attempt
  deadline TEXT,                          -- now + AckWait at fetch time
  PRIMARY KEY (event_id, recipient_actor_id, host_id)
);
CREATE INDEX delivery_state_cursor
  ON delivery_state (recipient_actor_id, state, recv_seq);

-- Fetch records (§7.3). What a fetch_id RETURNED, so a retry replays that exact
-- set instead of re-selecting: the delivery rows move on, the record does not.
-- Retained for fetch_retry_horizon (§18.3); past it a retry is `fetch_expired`.
CREATE TABLE fetch_records (
  fetch_id TEXT PRIMARY KEY,              -- the client-minted ULID; GLOBAL, so a
                                          --   used id is used for everyone
  recipient_actor_id TEXT NOT NULL,
  endpoint_host_id TEXT NOT NULL,         -- recorded, then VERIFIED after lookup —
  endpoint_credential_id TEXT NOT NULL,   --   host AND credential: (P, H, C), §3.5
  event_ids TEXT,                         -- JSON array: the exact batch returned;
                                          --   '[]' is a recorded (empty) answer;
                                          --   NULL once compacted to a tombstone
  first_used_at TEXT NOT NULL,            -- the BROKER's instant
  ulid_time INTEGER NOT NULL              -- the identifier's own instant, in epoch
                                          --   milliseconds: the sweep deletes the row
                                          --   only when it is < fetch_cutoff (§7.3)
);
CREATE INDEX fetch_records_retention ON fetch_records (ulid_time);

-- The fetch cutoff (§7.3): exactly one row, which the creation of the store writes with
-- the value 0. A fetch_id with an earlier timestamp is `fetch_expired`, whatever the
-- current replay horizon is. Changed only by the sweep, in the transaction that deletes
-- fetch records, and never decreased. No row: an earlier schema made the store, and the
-- broker does not open it before its upgrade (§7.3).
CREATE TABLE fetch_cutoff (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  cutoff INTEGER NOT NULL                 -- max(cutoff, now - replay_horizon), in
                                          --   epoch milliseconds
);

-- The BROKER PRINCIPAL'S outbox (§7.4): every event the broker authors — acks,
-- genesis identity.revision, enrollment.pending, enrollment.decision — on its
-- ONE stream, with one cursor and one emitter draining in producer_seq order.
-- The row is written by the transaction that DECIDES the event (the delivery
-- transaction, the enrollment commit), which is where the position is taken.
CREATE TABLE broker_outbox (
  event_id TEXT PRIMARY KEY,              -- ULID, minted in the deciding transaction
  kind TEXT NOT NULL,                     -- ack | identity.revision | enrollment.pending
                                          --   | enrollment.decision
  -- The event itself, fixed at commit (§7.4, §8.2): the emitter submits these
  -- bytes verbatim, so a re-drive after a crash is an EXACT replay (§9.2 step 3).
  stream_epoch INTEGER NOT NULL, producer_seq INTEGER NOT NULL,
  envelope BLOB NOT NULL,                 -- canonical JCS bytes of the signed envelope
  core_digest TEXT NOT NULL,              -- sha256:<64 hex> over JCS(producer-signed core)
  emitted INTEGER NOT NULL DEFAULT 0,
  origin_seq INTEGER,                     -- set when the event was admitted
  -- Why the row exists, for the kinds that answer a broker-local decision.
  subject_event_id TEXT,                  -- ack: the acknowledged event
  recipient_actor_id TEXT,                -- ack: the recipient
  host_id TEXT NOT NULL DEFAULT '',       -- ack: '' = the principal-wide inbox row
  ack_state TEXT,                         -- ack: delivered | processed (§7.4)
  attempt INTEGER,                        -- ack: the attempt it acknowledges
  enrollment_id TEXT                      -- the enrollment kinds
);
CREATE UNIQUE INDEX broker_outbox_producer_key ON broker_outbox (stream_epoch, producer_seq);
CREATE INDEX broker_outbox_cursor ON broker_outbox (emitted, producer_seq);

-- The broker principal's single producer cursor: every deciding transaction
-- takes its position from this one row, so acks and control-plane events share
-- one dense producer_seq and admission's gap fence never fires (§7.4, §9.2).
CREATE TABLE broker_producer_cursor (
  stream_id TEXT NOT NULL, stream_epoch INTEGER NOT NULL,
  next_producer_seq INTEGER NOT NULL,     -- 2 after the epoch's stream.start
  PRIMARY KEY (stream_id, stream_epoch)
);

-- Federated records (§14.2). One row per event finalized from a source: the
-- storage locator (the destination sequence the JetStream source assigned, since
-- origin_seq is the ORIGIN's number and locates nothing here) plus this domain's
-- own annotations, which are applied at egress rather than written into the
-- immutable sourced bytes.
CREATE TABLE federated_records (
  event_id TEXT PRIMARY KEY,
  origin_domain TEXT NOT NULL, origin_seq INTEGER NOT NULL,
  -- The LOCAL acceptance order: dense, assigned in the same transaction, and the
  -- only ordering delivery uses. origin_seq orders one origin's stream and says
  -- nothing about this domain's; received_at can tie.
  recv_seq INTEGER NOT NULL UNIQUE,
  -- Where the BODY actually is, which differs by provenance: a locally admitted
  -- event lives in _trenza.log at log_seq, a sourced one in the per-source
  -- stream at src_seq. Exactly one is non-NULL.
  log_seq INTEGER, src_stream TEXT, src_seq INTEGER,
  envelope BLOB NOT NULL,                 -- the accepted bytes, fed_path appended:
                                          --   what the emitter publishes, verbatim
  fed_path TEXT NOT NULL,                 -- JSON array: the origin's path + this domain
  export_state TEXT NOT NULL,             -- pending | exported  (the export fence)
  export_incarnation TEXT,                -- the export stream incarnation export_seq belongs
                                          --   to (§14.6 rule I); NULL while pending
  export_seq INTEGER,                     -- assigned by the export PubAck, so NULL
                                          --   until the emitter marks the row
                                          --   `exported`; a peer's view, not a
                                          --   local locator (§14.2)
  received_at TEXT NOT NULL
);
CREATE INDEX federated_records_pending
  ON federated_records (export_state, recv_seq);      -- the barrier's queue, in
                                                      -- acceptance order, no ties
CREATE UNIQUE INDEX federated_records_origin ON federated_records (origin_domain, origin_seq);
CREATE UNIQUE INDEX federated_records_locator       -- unique PER INCARNATION: a
  ON federated_records (export_incarnation, export_seq)  -- recreated stream reuses
  WHERE export_seq IS NOT NULL;                          -- sequence numbers (§14.6)

-- The per-source replication cursor (§14.2). Advanced only over a FINALIZED
-- record, in the same transaction that commits it.
CREATE TABLE federation_cursors (
  origin_domain TEXT PRIMARY KEY, src_stream TEXT NOT NULL,   -- named as in
                                          --   federated_records: trenza_src_<tok(d)>
  last_origin_seq INTEGER NOT NULL, updated_at TEXT NOT NULL,
  stopped_reason TEXT,                    -- gap | origin_conflict | key_collision: the
                                          --   source is halted, the cursor unadvanced
  stopped_event_id TEXT                   -- the record that halted it (key_collision)
);

-- The operator resolution of a key collision met by the federation finalizer
-- (§14.2; PROTOCOL.md §17.2) — cross-home (the key belongs to another
-- principal) or own-history (a divergent source rotating the subject back to
-- a key it already held): the record is acknowledged as collided-not-applied, the subject's
-- pin copy suspended at that epoch, the cursor advanced past this one record
-- — one transaction, and the durable trace of a decision the finalizer never
-- takes on its own.
CREATE TABLE federated_collisions (
  event_id TEXT PRIMARY KEY, origin_domain TEXT NOT NULL, origin_seq INTEGER NOT NULL,
  actor_id TEXT NOT NULL, key_id TEXT NOT NULL,
  owned_by TEXT NOT NULL,                 -- the principal key_ownership already binds the key to
                                          --   (the subject itself for an own-history collision)
  resolved_at TEXT NOT NULL, operator TEXT NOT NULL, note TEXT NOT NULL
);

-- The export retention control plane (§14.6). Receiver side: one row
-- per paired exporter this domain SOURCES. The export checkpoint is in the
-- exporter's export_seq namespace, distinct from the per-origin cursors of
-- federation_cursors; the incarnation is the baseline every control is checked
-- against, set at pairing and replaced only by a re-pair to a new incarnation.
CREATE TABLE federation_sources (
  exporter_domain TEXT PRIMARY KEY,
  exporter_broker_id TEXT NOT NULL,
  export_stream TEXT NOT NULL,            -- trenza_fed_<tok(exporter_domain)>
  export_stream_incarnation TEXT NOT NULL,-- ULID: the current incarnation
  pairing_id TEXT NOT NULL,               -- ULID, re-minted on every re-pair
  export_checkpoint INTEGER NOT NULL,     -- last export_seq finalized (or accepted as lost)
  stopped_reason TEXT,                    -- export_gap | export_gap_pending
                                          --   | export_hole_unexplained (NULL = running)
  hole_from INTEGER, hole_to INTEGER,     -- the observed hole while stopped
  hole_since TEXT,                        -- when export_gap_pending began (control_lag_horizon)
  gap_control_ids TEXT,                   -- JSON array: the trims covering the hole (export_gap)
  updated_at TEXT NOT NULL
);

-- Exporter side: one row per paired PEER that sources this domain's export.
-- ack_floor_export_seq is the last VERIFIED progress floor (§14.6 rule P),
-- monotone under one pairing, reset to the pairing baseline by a re-pair.
CREATE TABLE federation_peers (
  peer_domain TEXT PRIMARY KEY,
  pairing_id TEXT NOT NULL,               -- ULID of the current pairing
  active INTEGER NOT NULL DEFAULT 1,      -- 0 once the pairing is retired: never blocks a trim
  ack_floor_export_seq INTEGER NOT NULL,  -- baseline at pairing: the tail, or oldest retained - 1
  ack_floor_at TEXT NOT NULL              -- the floor's finalized_at
);

-- Receiver side: the verified TRIM controls (§14.6 rule R). Rows of an old
-- incarnation stay for audit and are excluded from coverage by the key.
CREATE TABLE federation_controls (
  exporter_domain TEXT NOT NULL, export_stream TEXT NOT NULL,
  export_stream_incarnation TEXT NOT NULL, control_id TEXT NOT NULL,
  export_from INTEGER NOT NULL, export_to INTEGER NOT NULL,
  positions TEXT NOT NULL,                -- JSON: [{export_seq, origin_domain, origin_seq}]
  control BLOB NOT NULL,                  -- the signed fed-control/v1 bytes as received
  verified_at TEXT NOT NULL,
  PRIMARY KEY (exporter_domain, export_stream, export_stream_incarnation, control_id)
);

-- Exporter side: the export stream's incarnations (§14.6 rule I). Exactly one
-- row has retired_at NULL: the current incarnation. The recreation transaction
-- retires it, inserts the new one, moves every federated_records locator to
-- export_locator_history, abandons the live trim intents of the old one and
-- re-queues every row as pending for re-export.
CREATE TABLE export_incarnations (
  export_stream_incarnation TEXT PRIMARY KEY,   -- ULID minted at stream creation
  created_at TEXT NOT NULL, retired_at TEXT
);
CREATE TABLE export_locator_history (
  export_stream_incarnation TEXT NOT NULL, export_seq INTEGER NOT NULL,
  event_id TEXT NOT NULL,                       -- the federated_records row it located
  PRIMARY KEY (export_stream_incarnation, export_seq)
);

-- Exporter side: the sweep's trim intents (§14.6 rule T). Written in the
-- transaction that selects the run; the emitter publishes and marks
-- `published`; only then does the sweep delete and mark `deleted`.
CREATE TABLE export_trims (
  control_id TEXT PRIMARY KEY,            -- ULID; the control's Nats-Msg-Id
  export_stream_incarnation TEXT NOT NULL,
  export_from INTEGER NOT NULL, export_to INTEGER NOT NULL,
  positions TEXT NOT NULL,                -- JSON: [{export_seq, origin_domain, origin_seq}]
  state TEXT NOT NULL,                    -- intended | published | deleted
                                          --   | abandoned (its incarnation was retired)
  created_at TEXT NOT NULL
);

-- Receiver side: the audited operator acceptance of an export gap (§14.6 rule
-- A) — the one non-contiguous cursor advance PROTOCOL.md §14.5 permits. The
-- ACTUAL accepted hole is part of the key: a retry is a no-op, a later distinct
-- hole under the same control is a second row.
CREATE TABLE federation_gap_acceptances (
  exporter_domain TEXT NOT NULL, export_stream_incarnation TEXT NOT NULL,
  control_ids TEXT NOT NULL,              -- JSON array, sorted
  export_from INTEGER NOT NULL, export_to INTEGER NOT NULL,
  losses TEXT NOT NULL,                   -- JSON: every accepted position with its origin coordinates
  operator TEXT NOT NULL, note TEXT NOT NULL, accepted_at TEXT NOT NULL,
  PRIMARY KEY (exporter_domain, export_stream_incarnation, control_ids, export_from, export_to)
);

-- Enrollment control plane (PROTOCOL.md §17.2.1–§17.2.4). The pin store: one row
-- per principal; key_epoch lives on the pin, never on the KeyRecord. `state` is
-- the pin state of PROTOCOL.md §17.2 (pinned | suspended | retired; retired is
-- final). `home_domain` is the origin_domain of the subject's genesis: a local
-- principal names this domain and is written by admission (§9.2 step 6); a
-- remote principal's pin is a copy applied by the federation finalizer (§14.2)
-- in the transaction that advances the source cursor, and is never judged here.
-- actor_kind: the ENROLLED kind, NOT NULL, for a local
-- principal (home_domain = this domain), written once by admission and
-- immutable; SQL NULL for a remote copy (home_domain <> this domain) at its
-- genesis and for ever after — the closed genesis payload carries no kind, and
-- the genesis envelope's actor.kind is the publishing BROKER's, so it is never
-- copied. `unknown` is only the label the CLI and diagnostics print for NULL. No
-- kind enforcement reads a remote copy (a replicated event is admitted by its
-- origin facts and broker_sig, §14.2).
CREATE TABLE pin_store (
  actor_id TEXT PRIMARY KEY,
  actor_kind TEXT,                        -- agent | human | service | device; NULL = remote copy
  home_domain TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'pinned',   -- pinned | suspended | retired
  key_epoch INTEGER NOT NULL, key_alg TEXT, key_id TEXT,   -- NULL while suspended or retired
  public_key TEXT, delegation TEXT NOT NULL,             -- JSON array (a set)
  pinned_at TEXT NOT NULL, state_changed_at TEXT NOT NULL
);
CREATE UNIQUE INDEX pin_store_key ON pin_store (key_id) WHERE key_id IS NOT NULL;

-- The pin history: one row per (actor_id, key_epoch), never deleted — the
-- source of truth for the predecessor-key rule (PROTOCOL.md §17.2): a self
-- revision at epoch e verifies against the row at e - 1, which exists only for
-- epochs 1..pinned, so a gapped self revision cannot bind (Phase A). Only the
-- genesis and a rotation write a row: a revocation or retirement advances
-- pin_store.key_epoch without one, so a suspended or retired subject's
-- verifier row (§17.7) is the row at the greatest epoch BELOW its current one.
CREATE TABLE pin_history (
  actor_id TEXT NOT NULL, key_epoch INTEGER NOT NULL,
  key_alg TEXT NOT NULL, key_id TEXT NOT NULL, public_key TEXT NOT NULL,
  event_id TEXT NOT NULL,                -- the genesis or revision that pinned it
  pinned_at TEXT NOT NULL,
  PRIMARY KEY (actor_id, key_epoch)
);
-- A principal's history never repeats a key — a local principal's or an
-- applied remote copy's (§14.2 writes the copy's rows here too); the CHECK
-- that a key belongs to one principal for all time is key_ownership below,
-- which also spans the histories this table does not hold: the attested
-- broker keys (broker_attestations) and the root's (the root chain).
CREATE UNIQUE INDEX pin_history_key ON pin_history (key_id);
-- While a subject is suspended or retired its CURRENT key columns on
-- pin_store are NULL; a proof or a status poll the subject signs is verified
-- against the pin_history row at its epoch (the key that WAS pinned), so a
-- well-signed message reaches the commit step and is refused there by the
-- subject-state rule (§17.7) — never mistaken for proof_invalid.

-- The ONE key namespace (PROTOCOL.md §17.2): every path
-- that pins a key — an enrollment (§17.2.1 step 1), a rotation's finalizing
-- transaction, the root's rotation, an authority.attestation naming a
-- broker_key, and the federation finalizer applying a remote revision (§14.2)
-- — inserts here in ITS OWN transaction, and the primary key is the check: a
-- second insert of a key_id is `key_already_enrolled` (local paths) or
-- `key_collision` (an applied remote copy). pin_history alone would not do:
-- broker keys live in broker_attestations and the root's in the root chain,
-- and the namespace spans ordinary, broker, root and applied-remote histories.
-- A rotation CLAIMS its key here in the reservation transaction of §9.2 step 6
-- (source = 'reserved'), before the append — so no enrollment, attestation or
-- applied remote copy can take the key in the window between the reservation
-- and the finalization: an enrollment or attestation is refused
-- key_already_enrolled against the claim exactly as against a pin, while the
-- federation finalizer DEFERS the record (§14.2) — a claim is transient, and
-- key_collision is reserved for a key another principal durably owns; the
-- finalizing transaction turns
-- the claim into the pin (source = 'revision'), and the restart barrier's
-- DISCARD of a reservation whose record never landed deletes its claim — the
-- one deletion, for a key that was never pinned; the client's retry re-claims
-- it as a fresh admission. Pinned rows are never deleted — a key is never
-- pinned twice, not even after its principal's retirement or its attestation's
-- expiry.
CREATE TABLE key_ownership (
  key_id TEXT PRIMARY KEY,
  actor_id TEXT NOT NULL,                -- the one principal the key belongs to, forever
  kind TEXT NOT NULL,                    -- ordinary | broker | root
  home_domain TEXT NOT NULL,             -- the history it came from (this domain, or an applied copy's origin)
  key_epoch INTEGER NOT NULL,
  source TEXT NOT NULL,                  -- reserved | enrollment | revision | attestation | applied
                                         --   (reserved: a pending rotation's claim, flipped to
                                         --   revision at finalization, deleted by a discard)
  event_id TEXT NOT NULL, bound_at TEXT NOT NULL
);

-- The token ledger: per-token_id use accounting, incremented in the pin's
-- transaction; consumed and expired rows are retained until expires_at plus
-- the replay horizon, so a replay is rejected and never re-accounted.
CREATE TABLE token_ledger (
  token_id TEXT PRIMARY KEY, uses INTEGER NOT NULL DEFAULT 0,
  max_uses INTEGER NOT NULL, expires_at TEXT NOT NULL
);

-- Enrollment records: the closed state machine of PROTOCOL.md §17.2.1 and the
-- local-first commit protocol; the retained proof for the pending path; the
-- result re-delivered through the status exchange until activation or until the
-- record deadline. One row per exchange: an EnrollRequest and each
-- HostEnrollRequest have a row (and a deadline) of their own.
CREATE TABLE enrollment_records (
  enrollment_id TEXT PRIMARY KEY,
  state TEXT NOT NULL,                   -- challenged | proof_received | pending | approved
                                         --   | rejected | committing | committed | activated
                                         --   | expired | failed
  actor_id TEXT, actor_kind TEXT NOT NULL,
  candidate_key TEXT NOT NULL,           -- the KeyRecord, verbatim JSON
  host_id TEXT, proposed_host TEXT,      -- proposed_host: JSON {id} | {new}
  token_id TEXT, retained_proof BLOB,    -- the EnrollProof, verbatim, pending only
  genesis_event_id TEXT,                 -- stored at the genesis write (commit step 2)
  genesis_origin_seq INTEGER,            -- local finalization records it WITH the origin_seq
                                         --   (commit step 3, PROTOCOL.md §17.2.1); a
                                         --   `committing` record with no origin_seq is what
                                         --   the restart reconciliation re-drives
  credential_id TEXT,
  result BLOB,                           -- the EnrollResult, verbatim, once committed;
                                         --   CLEARED when the record expires
  expires_at TEXT NOT NULL,              -- the RECORD deadline D = the first challenge's
                                         --   broker_time + enrollment_expiry (§18.3): not
                                         --   a nonce window (issued_nonces.expires_at is).
                                         --   `committed` + never activated + now >= D ->
                                         --   `expired` (PROTOCOL.md §17.2.1, §17.7 sweep)
  updated_at TEXT NOT NULL
);

-- Issued nonces: every nonce_b the broker issued and the connection it was issued
-- on, consumed atomically with the answer and retained until expires_at plus the
-- replay horizon (session binding, PROTOCOL.md §17.2.1). A nonce is SINGLE-USE:
-- `answered_at` is a consumption marker, not a cache — a message presented again
-- on its own connection is REFUSED `proof_replayed` / `status_replayed`, and one
-- presented on another connection is `session_mismatch`. Recovery of a lost
-- EnrollResult is the status exchange (enrollment_records.result), never a
-- re-answer here.
CREATE TABLE issued_nonces (
  nonce_b TEXT PRIMARY KEY, kind TEXT NOT NULL,   -- enroll | host | credential | status
  connection_id TEXT NOT NULL, enrollment_id TEXT,
  actor_id TEXT, host_id TEXT,            -- the (actor_id, host_id) a credential nonce is for
  nonce_c TEXT,                           -- the client nonce of the answering proof
  issued_at TEXT NOT NULL, expires_at TEXT NOT NULL,
  answered_at TEXT,                       -- CONSUMED at, not "answer cached at"
  credential_result BLOB                  -- kind = 'credential' ONLY. Credential
                                          --   RE-ISSUANCE is the one exchange whose
                                          --   result is stored for an identical retry,
                                          --   and the protocol keys it by the PROOF —
                                          --   (actor_id, host_id, nonce_c) until the
                                          --   challenge's expires_at (PROTOCOL.md
                                          --   §17.2.2) — so a lost reply never mints a
                                          --   second live credential. The blob is the
                                          --   EXACT signed bytes sent: the v1 result, or
                                          --   on /enroll/v1.1 the extended one carrying
                                          --   the commit's key_epoch (§17.7).
);
CREATE UNIQUE INDEX issued_nonces_credential_retry
  ON issued_nonces (actor_id, host_id, nonce_c) WHERE kind = 'credential';

-- Transport credentials: one live credential per (actor_id, host_id); a
-- re-issuance revokes the previous row for that pair in the same transaction,
-- and a suspension, a retirement or a restore revokes every row of the subject
-- in the admission transaction that applies it (PROTOCOL.md §17.2). credential_id
-- is the <C> segment of the credential's subjects (§3.5); a revoked row is
-- retained so the fence can name the refusal (credential_revoked). The record
-- deadline's expiry (§17.7) is such a revocation of one UNACTIVATED row; the
-- (actor_id, host_id) pair it belonged to stays bound, and the principal
-- re-issues for it (PROTOCOL.md §17.2.2).
CREATE TABLE credentials (
  credential_id TEXT PRIMARY KEY, actor_id TEXT NOT NULL, host_id TEXT NOT NULL,
  state TEXT NOT NULL,                   -- issued | active | revoked
  issued_at TEXT NOT NULL, activated_at TEXT, revoked_at TEXT
);
CREATE UNIQUE INDEX credentials_live
  ON credentials (actor_id, host_id) WHERE state <> 'revoked';

-- The broker's own attestations (its enrollment record as a principal) and the
-- freshest status naming each; the effective one is selected at each action's
-- instant as PROTOCOL.md §17.2.3 prescribes.
CREATE TABLE broker_attestations (
  attestation_digest TEXT PRIMARY KEY, artifact BLOB NOT NULL,   -- verbatim JSON
  not_before TEXT NOT NULL, valid_until TEXT NOT NULL,
  revoked INTEGER NOT NULL DEFAULT 0,
  status BLOB, status_issued_at TEXT      -- the latest attestation_status naming it
);
```

### 9.4 Bridge adapters (reference binding)

The bridge is an enrolled `service` principal that owns a client store and a
drainer like any other durable producer (§8), and it admits external facts on
behalf of ingress-only origins ([PROTOCOL.md §7.2](../protocol/PROTOCOL.md)). The
reference bindings that belong to this document are the process shape — the
bridge is a role of the same binary (§2.1), built on the same client library
(§2.2), with **per-source policy files** in the runtime directory (§18.2) — and
the fact that its outbox and drainer are the ordinary ones. The **atomic
mapping + outbox transaction, the retry-identity projection, intra-batch
equivalence classes and the per-source policy schema are specified by
[PROTOCOL.md §15.3](../protocol/PROTOCOL.md)** and modeled in
[`specs/Ingress.tla`](../../specs/Ingress.tla).

The reference product implements the **v1 pragmatic profile** of
[PROTOCOL.md §15.3](../protocol/PROTOCOL.md):
a source-agnostic CloudEvents ingress that agrees with itself, with the SHOULD
rules optional, and with native → CloudEvents egress, `on_behalf_of` templates
and relative-`source` resolution deferred to v1.x. Source-specific adapters are
outside the core binary.

---

## 10. Replay and deduplication

### 10.1 The JetStream duplicate window (reference binding)

JetStream `Nats-Msg-Id` deduplication is bounded by the stream's **duplicate
window** (default 2 minutes). The reference implementation sets `Nats-Msg-Id`
to `event_id` as a cheap first-line filter only; the protocol's idempotency
guarantee is the acceptance index ([PROTOCOL.md §10.1–§10.3](../protocol/PROTOCOL.md)).

### 10.2 Sequence-expectation binding (reference binding)

The per-stream sequence expectation of [PROTOCOL.md §10.2](../protocol/PROTOCOL.md)
(the registry's `(last_epoch, last_seq)`) is enforced **in the responder**, from
the registry, before the write (§9.2 step 4); an epoch transition
`(last_epoch + 1, 1)` opens a fresh epoch whose expected last sequence is 0.

The **substrate** write fence is the **stream-level**
**`Nats-Expected-Last-Sequence: L`** of the global-sequence forecast (§9.2): it
reserves exactly the next global sequence, so a per-subject
`Nats-Expected-Last-Subject-Sequence` fence on the epoch-qualified ingest subject
is not necessary. The epoch-qualified subject
(§6.4) remains the client-facing ingest address and the unit of the identity
fence (§9.2 step 2).

---

## 12. Outbox bounds, backpressure, and clock handling

### 12.1 Bounds — reference binding

The protocol requires that a durable producer's outbox have bounds, that both be
configurable, and that reaching one produce explicit backpressure rather than a
silent drop ([PROTOCOL.md §12.1–§12.3](../protocol/PROTOCOL.md)). The **values**
are the reference product's:

| Bound | Reference default | Key |
|---|---|---|
| Per-stream outbox size | 2 GiB | `outbox_max_bytes` (§18.3) |
| Automatic replay horizon | 30 days | `replay_horizon` (§18.3) |

Both are configurable, and `replay_horizon` is configurable **upward** only —
[PROTOCOL.md §10.4](../protocol/PROTOCOL.md) requires exactly that, because the
horizon is a **promise already made to committed events**: the broker keeps the
tombstone of an event inside it, so a producer's retry that matches this tombstone is
answered as an *exact replay* of the recorded outcome. Outside it an event is
quarantined instead of replayed. Lowering the horizon would retroactively
withdraw that answer from retries the producer is still entitled to make. Without the
tombstone, a retry gets the ordinary admission checks, which refuse it at its consumed
position. (The acceptance-index horizon MUST separately
remain ≥ the replay horizon — §18.3,
[PROTOCOL.md §10.3](../protocol/PROTOCOL.md) — which is an independent
constraint, not the reason for the one-way knob: lowering both together would
preserve it and still break the promise.) An increase does not make the promise for an
event whose tombstone is already deleted
([PROTOCOL.md §10.4](../protocol/PROTOCOL.md)). Bound accounting is over the
`outbox` table's `envelope` bytes (§8.1); the typed `outbox_full` error carries
the current size, the bound, and the oldest unacknowledged `producer_seq`.
Terminal rows (`rejected`, `blocked`, `quarantined`) and the retained history
rows (`dropped`, `released`) still occupy the store and still count toward the
bound — which is deliberate: an operator must clear them (§8.3), not have them
silently vanish. A release adds its replacement's bytes and subtracts nothing.
Each has an operator exit: `resequence`, `release` / `drop`, `purge --rejected`
and, for history rows once eligible, `purge --history`; `purge_audit` is
outside the operand. The boundary is exact, as for the broker (§7.4): a commit —
an enqueue, a bridge admission or a release — that would take the operand
**past** `outbox_max_bytes` is refused `outbox_full` and writes nothing, and one
that lands exactly on the bound is accepted.

**The broker's outbox is bounded by the same key, over a different operand.** A
client's `outbox` holds an event until the operator or policy clears it, so its
operand includes terminal rows. The broker principal's `broker_outbox` (§7.4) has
a drain — the single emitter — that relieves backpressure only if emitted rows
stop counting, so its operand is the **projected signed-envelope bytes of the
un-emitted rows** (`emitted = 0`), accounted for every row the deciding
transaction would insert, and refused with the typed `outbox_full` before
anything is written. The full rule — the exact boundary, the refused decision
leaving the store unchanged, and emission restoring capacity — is §7.4's.

---

## 13. Retention and querying

### 13.1 Retention — reference binding

The protocol fixes that retention is driven by `broker_time`, that
`retention_class` overrides it, and that retention MUST NOT expire an event that
still owes a compaction-authorizing ack
([PROTOCOL.md §13.1](../protocol/PROTOCOL.md)). The reference binds those rules
to the JetStream stream's limits:

**One authority, and it is not the substrate.** JetStream's `MaxAge` is a
*stream-level* automatic deletion limit: it cannot express a per-event class, it
cannot be told to keep an event that still owes a compaction-authorizing ack,
and a sweep cannot retain a message the server has already deleted. The
reference therefore **disables `MaxAge` (and every other automatic limit) on the
log and per-source streams** and makes a single durable, application-owned
**retention sweep** the authority for every class. The sweep runs on the
broker's own schedule, evaluates each record against the rules below from the
stored envelope and the broker's tables, and removes an expired record with an
explicit per-message delete; nothing else deletes an event.

| Retention input | Reference binding |
|---|---|
| default period (20 days) | the sweep deletes a record whose `broker_time` is older than `event_retention` (§18.3) |
| `retention_class: directive` / `ack-critical` | the sweep keeps the record while the directive is unresolved or any delivery state still owes a compaction-authorizing ack, whatever its age, and deletes it once that clears |
| `retention_class: ephemeral` | the sweep applies a **shorter period**, and nothing else — the class bounds the event's life in **every** domain that holds it, each applying it under its own retention policy, and is not a replication filter: §14.2 sources the complete retained stream, and a filtered skip would put a legitimate hole in `origin_seq` and make [PROTOCOL.md §14.5](../protocol/PROTOCOL.md)'s gap detection fire ([PROTOCOL.md §13.1, §14.7](../protocol/PROTOCOL.md)). |
| acceptance-index tombstones | outside the sweep entirely: they live in SQLite (§9.3) for at least the replay horizon and outlive the bodies ([PROTOCOL.md §10.4](../protocol/PROTOCOL.md) states what they cover after an increase) |
| `ephemeral_retention` / the sweep's period | §18.3; the sweep's own interval bounds how long an expired record can outlive its class, and is configurable |
| the **export stream** `trenza_fed_<tok(this_domain)>` | the same sweep, under the same classes, with three further conditions (§14.6): only a **body record** trims — an exported `identity.revision` (the pin chain) and every exported `authority.attestation` (attesting form, revoking form, superseded attestation, of this domain or of a relayed origin) are permanent for the life of the stream's incarnation; a row still `pending` export is never eligible (the §14.2 fence); and every active peer has **finalized** it (its verified progress floor ≥ the record's `export_seq`) or `now − class_expiry ≥ peer_gap_horizon` for that record (§18.3). A trim is announced by a signed control **before** any position is deleted |

A body that ages out while a delivery-state row is still non-terminal drives that
row to `expired` (§7.3).

**The export stream is a holding too.** [PROTOCOL.md §13.1](../protocol/PROTOCOL.md)
bounds an `ephemeral` event's life in every domain that holds it; the export
copy a domain keeps for its peers is such a holding, so the sweep trims it — but
never silently. The sweep alone deletes from `trenza_fed_<tok(this_domain)>` and
the export emitter alone publishes the trim control that precedes it; a peer
that has not finalized a record keeps it until that record's own
`peer_gap_horizon` has passed, and then meets a typed, operator-resolved stop
(§14.6), never a silent skip. The delete-eligible runs, the intent rows and the
recovery are rules E and T of §14.6.

### 13.2 Search projection — reference binding

The rebuildable search projection of
[PROTOCOL.md §13.2](../protocol/PROTOCOL.md) is bound to **SQLite FTS5 plus a
metadata table** in the broker store (§9.3). It is rebuilt from the authoritative
log for events whose body remains and from the acceptance-index tombstones, with
the permanent records around them (below), for events whose body is gone. It is
**not** a second authoritative event log, it is never consulted by the admission
or delivery path, and losing it is a re-index, not a data loss. The technology
and the contract are fixed here, not the DDL: the projection's own tables are an
implementation choice.

**Metadata-only, under every profile.** The projection indexes the envelope
metadata of [PROTOCOL.md §13.2](../protocol/PROTOCOL.md) and **no payload
byte**: no payload text is stored, indexed or returned, plaintext or encrypted,
and the result type has no member that could carry one. Under end-to-end
encryption the indexed set is therefore the same set
([PROTOCOL.md §13.4](../protocol/PROTOCOL.md)). Payload-text indexing is deferred
to v1.x ([PROTOCOL.md §20.1](../protocol/PROTOCOL.md)).

**Two field sets.** Each accepted event is held as exactly one of:

| Set | Holds | While |
|---|---|---|
| **retained-envelope set** | the envelope metadata of [PROTOCOL.md §13.2](../protocol/PROTOCOL.md): `event_id`, `stream_id`, `stream_epoch`, `producer_seq`, `actor` (`kind`, `id`), `origin_domain`, `origin_seq`, `recv_seq`, `broker_time`, `producer_time`, `core_digest`, `type`, `priority`, `content_type`, `subject`, `correlation_id` / `causation_id` / `parent_id` / `conversation_id`, `routing.scope` / `routing.target`, `context.host_id`, the producer label (`context.harness` / `service` / `tool`), `context.model`, `context.external_type`, an attachment's `digest` / `byte_length` / `media_type` | an **accepted body remains** in the log or the per-source stream (§13.1), whether or not its tombstone does |
| **body-less set** | `event_id`; the `acceptance_index` row's `stream_id`, `stream_epoch`, `producer_seq`, `digest` (as `core_digest`), `origin_seq` and `broker_time`; the finalizer's origin and order columns, `origin_domain` and `recv_seq` (§14.2); and, for a **local** event, the `actor_id` and `host_id` of the permanent stream reservation (§9.3) | the body is gone **and** an **accepted** tombstone remains |

The body-less set is **enumerated from rows of other tables** (§9.3).
`acceptance_index` has no column for the projection only, and the projection
reads, and never writes, the other tables. The members that only
the envelope held (type, subject, correlation identifiers, the producer label,
the model, routing, times other than `broker_time`) are not recoverable once the
body is gone, so a filter on one of them does not match a body-less entry; the
entry is found by its identity, stream, origin, time window and (for a local
event) actor, and the result marks it body-less.

**Local and federated body-less entries differ.** A **local** entry names its
actor and host, through the permanent `stream_reservations` row of its stream
(§3.3), which no sweep removes. A **federated** (sourced) entry names its
`origin_domain`, its `origin_seq` and the local `recv_seq` and **no actor**: the
remote producer is not registered in this domain, so there is no reservation to
name. `origin_domain` and `recv_seq` come from the event's `federated_records`
row, which both finalizers write (§9.2 step 6, §14.2) and the retention sweep —
which removes bodies, not rows — leaves in place.

**`recv_seq` is an overlay, never read from the stored bytes.** `recv_seq` in
either set is **this domain's** dense acceptance order. It is reconstructed from
the event's `federated_records` row (§14.2) — in the retained-envelope row as
well as the body-less row — and the stored envelope's own `recv_seq` is ignored.
A sourced body is immutable and may carry its upstream's `recv_seq`
annotation, a different fact from the receiving domain's (§9.3, §14.2;
[PROTOCOL.md §14.3](../protocol/PROTOCOL.md)); the two may legitimately differ,
and the projection never rewrites the stored bytes, so the value survives the
feed, a rebuild and the demotion to the body-less set unchanged.

**Two sources, one retention rule.** The projection never remembers more than a
rebuild could restore, and the rule is the same for the live projection and for a
rebuild:

| Body | Accepted tombstone | Projection |
|---|---|---|
| retained | present or absent | **retained-envelope set** — an event whose body outlives its tombstone (a `directive` or ack-critical event that still owes an acknowledgement, §13.1, kept past the replay horizon) keeps its full row |
| gone | present, `result = accepted` | **body-less set** — the live row is demoted at the next reconcile after the sweep removed the body |
| gone | absent | **removed** |
| any | `result = rejected` | **never indexed** — a rejected tombstone is not an event |

The live projection reflects a body's expiry within one reconcile interval of the
sweep that removed it; the reconcile runs after the sweep, because it asks the
streams about bodies. A rebuild applies the same table to the durable sources
directly: the log (or per-source stream) body at each record's locator gives the
retained-envelope row, the accepted tombstone with its finalizer row and
reservation gives the body-less row of an event whose body is gone, and an event
remembered by neither is absent. The conformance fixtures
(`docs/conformance.md` §10) pin each row of the table, rebuild equivalence, and
the local/federated difference.

**The query exchange reads this projection.** The HTTP binding's
`POST /v1/query` ([HTTP-BINDING.md §8.5](../protocol/HTTP-BINDING.md)) is the
client exchange over it; the reference serves it on the HTTP binding only. An
entry is the projection's row: `detail: envelope` for the retained-envelope set
and `detail: body-less` for the body-less set (the product's `tombstone` name
maps to `body-less`). The query reads the projection and the delivery-state
table (for the readable entries of HTTP-BINDING.md §8.5) and writes nothing.

**The history floor.** The scan of [PROTOCOL.md §13.3](../protocol/PROTOCOL.md)
is the same query with a `recv_seq` start position, and `history_expired` is
the binding's refusal below the **history floor**. The reference derives the
floor from the durable sources, so a rebuild gives the same floor: it is one
above the highest `recv_seq` of a `federated_records` row whose event has
neither a retained body nor an `accepted` tombstone, or `1` when there is no
such row. At or above the floor every accepted event has a projection row, as
the binding requires; below it a row can survive (a body that outlives its
tombstone), but a scan that starts there fails.

---

## 14. Federation topology and replication

### 14.1 Topology — reference binding

The protocol fixes that each broker and aggregator has a **distinct domain**,
that a broker may be a leaf, an aggregator, or both, that connections are
**outbound from the host broker to a pinned upstream identity**, and that v1 is a
tree or constrained DAG ([PROTOCOL.md §14.1](../protocol/PROTOCOL.md)). The
reference binds these to NATS:

- A host broker connects to its upstream as a **NATS leaf node**, outbound, so it
  works behind firewalls and reconnects automatically. The pinned upstream
  identity is a credential plus a pinned server identity, not a hostname.
- Leaf and aggregator are the **same binary and the same engine**; the difference
  is configuration (whether the broker sources other domains) and the federation
  account of §17.6.
- Each domain is a distinct **JetStream domain**, named `tok(domain)` for the
  same reason every other transport identifier is (§6.4 — `nats-server` rejects
  `.`, `*` and `>` in a domain name), which is what makes cross-domain
  `origin_seq` unambiguous.

### 14.2 Durable replication — reference binding

The protocol fixes that replication is **durable and cursor-driven**, that live
subject propagation alone is not federation, and that a reconnecting aggregator
resumes after its last durably sourced sequence and never skips a gap silently
([PROTOCOL.md §14.2](../protocol/PROTOCOL.md)). The reference binds the
cursor-driven replication service to **JetStream mirrors and sources** over the
peer's finalized-export subjects `_trenza.fed.<tok(peer_domain)>.>` (step 3 below), with the per-source cursor
`(origin_domain, last_origin_seq)` kept in the broker store. **Nothing is
excluded from the sourced set.** v1 replication is unfiltered per source: the
aggregator sources the complete retained stream, so `origin_seq` has no
legitimate holes and every non-contiguous sequence is a real gap
([PROTOCOL.md §14.2, §14.5](../protocol/PROTOCOL.md)) — a filtered skip would
make that gap detection fire on every skipped event. Retention classes act
where retention acts: each domain expires the events it holds under its own
policy (§13.1), after replication, never by dropping them from it.

**Sourced events do not enter the local ingress fence.** An aggregator's sourced
copies land in a **per-source stream** (`_trenza.src.<tok(origin_domain)>.>`), not in
the domain's own `_trenza.log.>`, so the admission responder remains the single
writer of the stream its global-sequence forecast (§9.2) fences.

**Replication moves bytes; the federation finalizer admits them.** A JetStream
source copies records — it cannot verify a signature, reject a loop, or write a
SQLite row, and it assigns its *own* destination sequence, so `origin_seq` alone
is not a storage locator. Landing bytes in a stream is therefore **not**
acceptance. A durable **federation finalizer** — one per source, a single writer
like the admission responder — consumes the per-source stream in order and, for
each record, performs the protocol's federation admission
([PROTOCOL.md §14.3–§14.6](../protocol/PROTOCOL.md)):

1. **Verify** `broker_sig` with the origin's attested broker key, and that key's
   attestation against the pinned authority of the
   **`origin_domain` the event names** — not of the peer that handed it over —
   with `core_digest` recomputed, and the origin facts (`origin_domain`,
   `origin_seq`, `broker_time`) they cover. **A domain accepts events only from
   origins it has pinned**: the operator provisions one authority key per origin
   domain this domain federates with, and a record whose `origin_domain` has no
   pin is refused (`origin_unpinned`), whoever forwarded it.

   **Why this bounds the topology, deliberately.** `broker_sig` is made by the
   origin's broker key under the origin's authority, and appending to `fed_path`
   does not re-sign anything — so a domain three hops away cannot derive trust in
   an origin from its immediate partner's pin, and no amount of path-appending
   creates that trust. v1 does not pretend otherwise: federation is **pinned
   pairing**, a tree or constrained DAG in which every domain pins every origin
   it accepts ([PROTOCOL.md §14.1](../protocol/PROTOCOL.md)), and `fed_path` is
   **loop prevention only, never a trust chain**. Transitive trust — accepting
   A's events because B vouches for them — needs hop attestations or a
   cross-signature construction, which is the arbitrary peer mesh that v1
   defers ([PROTOCOL.md §20.1](../protocol/PROTOCOL.md)). An
   aggregator may therefore *relay* an event to a domain that has not pinned its
   origin, and that domain will refuse it — correctly, and visibly, rather than
   trusting a signature it cannot chain.

   **Authenticated against the origin's finalized attestations, before any
   cursor advance**.
   An ordinary record carries no attestation of its own: `broker_sig` must be by
   the `broker_key` of a broker whose **effective** attestation at the record's
   `broker_time` — the deterministic selection of
   [PROTOCOL.md §17.2.3](../protocol/PROTOCOL.md), broker-wide revocation and
   `broker_time ≤ valid_until` included — is among the `authority.attestation`
   records this domain has **finalized from that origin** (each one verified
   against the origin's pinned authority keys when it was finalized, and
   durable across a restart). For a relayed record that is the origin's set,
   never the relay's. A record that does not authenticate is refused
   `origin_conflict` (diagnostic `broker_unattested`): the finalizer commits
   nothing and stops the source with neither the origin cursor nor the export
   checkpoint advanced. **For a peer paired with history, step 1
   has its input**, with the one exception that §14.6 states for an earlier sweep: every exported
   attestation is permanent in every export stream that carries it, the
   origin's own and a relay's (§13.1), so a peer paired with history, or one
   that accepted a gap, still finalizes every attestation before the records it
   authenticates. A control's carried attestation (§14.6, rule S) authenticates
   that control only and installs no trust for ordinary records.
2. **Reject** what the protocol rejects: a forged or conflicting origin, an
   `event_id` already recorded from this source (dedup), a `fed_path` that
   already contains this domain (loop), and a non-contiguous `origin_seq`
   against the source cursor (a **gap**, [PROTOCOL.md §14.5](../protocol/PROTOCOL.md) — the finalizer stops that source and
   raises a diagnostic rather than advancing past it).
3. **Append this domain to `fed_path`, and export it.** Loop prevention is a
   **wire** fact: the next domain must see this aggregator in the path
   ([PROTOCOL.md §14.4](../protocol/PROTOCOL.md)), so recording it only locally
   would let A → B → C → B loop. `broker_sig` **excludes** `fed_path`
   ([PROTOCOL.md §4.7](../protocol/PROTOCOL.md)), so appending is a legal
   rewrite that leaves the origin's signature and the producer core verifiable
   unchanged. The finalizer therefore writes the accepted envelope, with this
   domain appended, into the domain's **finalized-export stream**
   `_trenza.fed.<tok(this_domain)>.>`, which is the **only** stream a downstream
   domain may source. A peer never sources `_trenza.log.>` or another peer's
   `_trenza.src.>`: those carry paths that do not include this domain.
4. **Commit once, then export from a durable row.** The export is **not** a bare
   write racing the transaction: the finalize transaction commits the
   `federated_records` row with `export_state = 'pending'`, and a single
   **export emitter** — the same shape as the broker outbox's (§7.4) — publishes
   the envelope to `_trenza.fed.<tok(this_domain)>.>` from that row's **stored
   bytes** and marks it `exported` with the sequence the stream assigned. The
   transaction commits: the `federated_records` row with the
   **local acceptance sequence** `recv_seq` and the **body locator** — the
   per-source stream and the sequence it assigned, since a sourced body never
   enters `_trenza.log` and `origin_seq` is the *origin's* number — the
   acceptance-index tombstone, the **entitlement rows** for
   local recipients materialized exactly as at local acceptance (§6.5), **the
   applied effect of an `identity.revision`** — `ApplyRevision`: the record's
   subject is a principal of the *origin* domain, so the finalizer never judges
   the revision ([PROTOCOL.md §14.6, §17.2](../protocol/PROTOCOL.md): another
   domain applies, in the home log's order, and never admits) and writes its
   effect to the subject's `pin_store` copy (`home_domain = origin_domain`) —
   the new key with a `pin_history` row **and its `key_ownership` row** for a
   rotation, `state = 'suspended'` for a revocation, `state = 'retired'` for a
   retirement — and the advanced source cursor `(origin_domain,
   last_origin_seq)`. Only after this commit is the event visible to delivery
   or query, and **effect and cursor are never visible separately**: a remote
   crash re-applies from the cursor. **The one revision it does not apply**
   ([PROTOCOL.md §17.2, §14.6](../protocol/PROTOCOL.md)): a rotation whose key
   `key_ownership` already binds to **another** principal — two homes having
   introduced one key independently — **or that the copy's own history already
   holds**: a rotation back to a key in the subject's `pin_history` (its
   current key included) is one an honest home refuses `key_already_enrolled`
   at Phase B and never emits, so its arrival is a **divergence of the
   source** from the home order the copy has applied, and the unique
   `pin_history` / `key_ownership` inserts refuse it the same way; the
   diagnostic then names the subject itself as the owner. (A key a pending
   local rotation has only
   **claimed** at reservation, `source = 'reserved'`, is **not** a collision
   yet: the claim is transient, so the finalizer **defers** — it commits
   nothing, leaves the record at the head of the source with the cursor
   unadvanced and no `stopped_reason`, and re-tries it after the reservation
   finalizes or is discarded, which the single writer's barrier and
   finalization bound; a claim that became a pin is then the collision below,
   a discarded one lets the record apply. A transient claim never sends an
   operator to `resolve` a collision that would have cleared itself.) The
   finalizer then commits nothing for the
   record, sets `federation_cursors.stopped_reason = 'key_collision'` with the
   record's `event_id` in `stopped_event_id`, and **stops the source** with the
   cursor unadvanced, exactly as it stops on an `origin_conflict` or a gap; the
   typed diagnostic names the colliding key, the record's principal and the
   principal `key_ownership` binds the key to — another principal, or the
   subject itself for an own-history collision. Recovery is the **operator
   resolution** — a broker-side operator action naming the origin and the
   `event_id`, with a REQUIRED audit note like the purge of §8.3 — one
   transaction that records the record as *collided-not-applied* (a
   `federated_collisions` row carrying the operator identity and the note),
   sets the subject's `pin_store` copy to `state = 'suspended'` at the record's
   `key_epoch` with no current key, advances the cursor **past that one
   record**, and clears `stopped_reason`; the origin's obligation is then to
   rotate the principal to a fresh key or retire it, which the finalizer
   applies normally at the next epoch. The two cursor boundaries — unadvanced
   at the stop, advanced by one at the resolution — are the traces
   `identity-revision-cross-home-duplicate-key-halts-source` and
   `identity-revision-cross-home-duplicate-key-resolved`
   ([`docs/conformance.md` §1d](../conformance.md)).

**Crash recovery, at both boundaries.** A crash *before* the transaction
re-consumes the sourced record and re-runs the checks; nothing durable exists
yet, so the re-run simply finalizes it once. A crash *between* the transaction
and the export leaves a `pending` row, and the emitter's **restart barrier** —
run before it publishes anything new, like admission's index rebuild barrier
(§9.2 step 7) — drains every `pending` row in `export_seq`-free order and
publishes it, deduplicating against the export stream with an operation the
substrate actually has: the export subject is **event-id-unique** —
`_trenza.fed.<tok(this_domain)>.<event_id>` — so the emitter issues a **last-by-subject
direct get** on that exact subject, which JetStream supports, and a hit means
the record was already published (mark it `exported` with the returned
sequence) while a miss means it was not. A direct get *by `event_id`* would not
be implementable — JetStream selects by stream sequence, by subject, by next
subject, or by time, never by an arbitrary body field — which is why the
identifier is in the subject rather than only in the envelope. Peers source the
wildcard `_trenza.fed.<tok(domain)>.>`, so the finer subject costs them nothing. **Finalization never advances the source cursor past a record that is not durably
queued for export**: the cursor is committed *with* the `pending` row, in the same
transaction, so every record that finalization covers is one the barrier will
export. The cursor may legitimately sit ahead of a record that is queued but not
yet published. Two audited operator acts also advance it, without finalizing the
record: the resolution of a key collision (step 4) and the acceptance of a gap
(§14.6). A reconnecting aggregator therefore neither skips a record silently nor
exports one twice. `Nats-Msg-Id` remains an optimization here as
everywhere; the `pending` row is the fence.

**Locally admitted events use the same row.** The acceptance transaction of
§9.2 step 6 writes its own `federated_records` row with `export_state =
'pending'` and this domain as the first `fed_path` entry, and the same emitter
exports it. One mechanism, one barrier, one place to look after a crash.

**The search projection reads two of its columns.** The body-less set of §13.2
takes `origin_domain` and `recv_seq` from this row, for a local and a sourced
event alike; for a sourced event they are the only facts that name where it came
from, since its producer has no stream reservation here. The projection reads
nothing else of the row (never the `envelope` bytes) and never writes it.

One stream therefore carries everything this domain offers its peers, whether it
originated the event or finalized it from another source, and every copy that
leaves the domain carries the domain in its path.

**The export stream is trimmed, the pin chain and the attestation history are
not, and a trimmed position is a typed stop.** The exporting domain's retention
sweep trims its export stream (§13.1) after the trim is announced on a separate
control stream; an exported `identity.revision` is never trimmed, so a later
revision always verifies against its retained predecessors, and an exported
`authority.attestation` is never trimmed, so a later record authenticates
against the attestations finalized from its origin (step 1). Each receiving source keeps an
**export checkpoint** — the last `export_seq` it finalized, read from the
`Nats-Stream-Source` header of each sourced record — beside the per-origin
cursors. A record whose `export_seq` is greater than `export_checkpoint + 1` reveals a
hole; the source stops with `stopped_reason` `export_gap` (explained by
verified trim controls), `export_gap_pending` (evidence not yet seen) or
`export_hole_unexplained` (no evidence within `control_lag_horizon`, or
conflicting evidence) in `federation_sources` — states beside `gap`,
`origin_conflict` and `key_collision` — and resumes only through the audited
`federation resolve --accept-gap`. The controls, the coverage rule and the
acceptance are §14.6.

The cursor, origin-fact preservation, path-based loop prevention and gap
detection are modeled in
[`specs/FederationReplication.tla`](../../specs/FederationReplication.tla); the
export retention control plane in
[`specs/ExportRetention.tla`](../../specs/ExportRetention.tla).

### 14.6 Federation transport controls — reference binding

Two **transport controls** let a paired exporter trim its export stream without
a peer ever skipping a record silently: the exporter's signed **`trim`**
announces the exact positions it is about to delete, and the receiver's signed
**`progress`** reports how far it has **finalized**. This section names its
rules with letters (E, T, C, G, P, R, H, A, S, I, V). The controls are **not
Trenza events**: no envelope, no `event-schemas.md` family, never admitted to a
log, never re-exported (a relay's own trims name its own export positions).

**Namespace.** An export position `export_seq` is the sequence the export stream
assigned. It is meaningful only inside the authenticated namespace
`(exporter_broker_id, export_stream, export_stream_incarnation)`; the
incarnation is a ULID minted when the export stream is created. Recreating the
stream is a new incarnation and **requires a re-pair** (a new `pairing_id`);
resetting the sequence under a live pairing is forbidden. Origin coordinates
`(origin_domain, origin_seq)` are global and are what the cursors count.

**Wire form `fed-control/v1`** (rule C), signed over its JCS form (all members
but `sig`) by the signer's **delegated broker key** in the signature container of
[PROTOCOL.md §17.2.4](../protocol/PROTOCOL.md) — the exporter's broker for
`trim`, the receiver's for `progress` — and carrying that broker's
`authority.attestation` artifact verbatim:

```
{ "v": 1, "kind": "trim" | "progress",
  "exporter_domain": "...", "exporter_broker_id": "<ULID>",
  "export_stream": "trenza_fed_<tok(exporter_domain)>",
  "export_stream_incarnation": "<ULID>", "control_id": "<ULID>",
  "issued_at": "<RFC 3339>", "attestation": { <authority.attestation artifact> },
  "body": { ... }, "sig": { ... } }

trim.body     = { "export_from": n, "export_to": m,
                  "positions": [ { "export_seq": n, "origin_domain": "...", "origin_seq": s }, ... ] }
progress.body = { "receiver_domain": "...", "receiver_broker_id": "<ULID>", "pairing_id": "<ULID>",
                  "export_seq_floor": f, "src_seq": q, "finalized_at": "<RFC 3339>" }
```

A trim's map has exactly one entry per deleted position, contiguous in
`export_seq` over `[export_from, export_to]`, ascending per origin, and at most
`export_trim_batch` entries (§18.3). The form is closed and typed: `v` is the
integer 1 (never a boolean or a float), every id is a ULID, every position and
sequence an integer; a control that breaks it is `control_malformed` before its
signature or state is consulted.

The map is per position and not a range for each origin. An exporter can stop after it deleted only a part of a run. Two
export streams with a different order of origins can then have the same ranges but different missing records. Only the map
of positions tells the receiver which origin records are lost. The batch limit bounds its size.

**Signer authentication** (rule S). Pairing pins the paired domain's
**authority** key (its root chain, [PROTOCOL.md §17.2.3](../protocol/PROTOCOL.md)),
never a broker key. A control is authentic when, at its own instant
`issued_at`, the carried attestation verifies against the signer domain's
pinned authority keys and names that domain and the signing broker
(`exporter_broker_id` for a trim, `receiver_broker_id` for a progress); it is
the broker's **effective** attestation at that instant under the deterministic
selection of [PROTOCOL.md §17.2.3](../protocol/PROTOCOL.md), over every
attestation of that broker learned from the domain's replicated
`authority.attestation` records plus the carried one — the greatest `not_before ≤
issued_at` wins, two **different** attestations sharing it leave the broker with
none (a replay of the identical artifact is not a tie), and the winner must be
the carried one with `issued_at ≤ valid_until`; the verifier holds no revocation
form for the broker; and `sig` verifies against the attestation's `broker_key`.
Stored evidence is **re-authenticated every time coverage is evaluated** — after
each learned authority artifact, at restart and inside the acceptance — so a
learned revocation, supersession or tie withdraws it. A trim issued before a key
rotation therefore stays valid evidence for a returning or newly paired peer,
and an obsolete key cannot sign forward.

**Streams** (rule G). The exporter owns `trenza_fedctl_<tok(this_domain)>`
(subject `_trenza.fdl.<tok(this_domain)>.ctl`; permanent — no limits,
`deny_delete: true`; deduplicated on `Nats-Msg-Id = control_id`) and, per paired
peer `p`, `trenza_fedack_<tok(p)>` (subject
`_trenza.fdl.<tok(this_domain)>.ack.<tok(p)>`; last value only —
`max_msgs_per_subject: 1`, `discard: old`, no age limit; the one deliberate
exception to `discard: new`, because only the latest floor matters). The
receiver sources the exporter's control stream into
`trenza_srcctl_<tok(d)>` exactly as it sources the export stream (§14.2). The
pairing step provisions all of them and the grants of §17.6.

**The sweep and the emitter** (rules E and T). Delete eligibility is §13.1's
export row: a permanent record — the pin chain and every
exported `authority.attestation` — is never eligible, so it splits a run, and no
trim ever names its position. The sweep groups eligible positions into maximal contiguous runs of
at most `export_trim_batch` and writes one `export_trims` row per run
(`intended`) in the transaction that selects it; a position is in at most one
live intent. The **export emitter** publishes the run's `trim` (with the
positions' origin coordinates from `federated_records`) and marks the row
`published`; only then does the sweep delete each position and mark the row
`deleted`. A restart publishes every `intended` row again under its
`control_id` (a deduplicated no-op if it had landed) and completes every
`published` row's deletion. The sweep never publishes, and nothing deletes a
position no published trim names.

**Progress** (rule P). After each finalize transaction commits, the receiving
finalizer publishes `progress` with `export_seq_floor` = its export checkpoint —
at least once; a restart republishes the last floor. Landing (`src_seq`) may be
far ahead; only the floor counts. The exporter's sweep reads the last value of
each peer's ack subject and checks, in order: well-formed (`control_malformed`);
a signer that rule S authenticates as `receiver_broker_id` of the peer whose
subject it arrived on, with `receiver_domain` that peer, this exporter's domain, broker id and export
stream, and an incarnation present (`control_unauthorized`, audited); the
current `pairing_id` and incarnation (ignored, `progress_stale_incarnation`,
audited); `export_seq_floor` ≤ the stream's last sequence
(`progress_future_floor`, audited); above the stored floor (ignored,
`progress_stale_floor`, counted). A floor that passes is persisted to
`federation_peers.ack_floor_export_seq` in the transaction the sweep reads it
in. A new peer's floor starts at the baseline its pairing sets (the tail, or the
oldest retained position − 1 when paired with history); a retired pairing never
blocks. A history pairing runs only while no trim intent is outstanding — the
pairing step is refused `trim_outstanding` and retried until the sweep's
published runs are deleted — so its baseline never advertises a record already
being deleted; what was trimmed before reaches the peer as an explained
export gap.

**The control reader** (rule R). Independent of the finalizer — a halted
finalizer never blocks evidence — it verifies each sourced control: malformed,
or a map that breaks rule C → `control_malformed`; no incarnation, a signature
that rule S does not authenticate as the source's exporter broker, or another
exporter, broker or export stream → `control_unauthorized` (audited); an incarnation other than the
source's current one → ignored, `control_stale_incarnation` (counted, not a
fault). A verified trim is upserted into `federation_controls`; a repeat is a
no-op. After each upsert, and at restart, it re-checks **every** export-hole
stop — an explained one included.

**Hole detection** (rule H). At a record with `export_seq = n >
export_checkpoint + 1` the finalizer stops the source with the hole `H =
[export_checkpoint + 1, n − 1]`. Coverage reads only the current incarnation's
`federation_controls` rows, restricted to `H`: every position named exactly once
→ `export_gap` (naming the covering `control_ids` — a suffix of one run, or a
union of adjacent runs, are the same rule); a position unnamed →
`export_gap_pending`, which becomes `export_hole_unexplained` once
`control_lag_horizon` passes without coverage; a position named twice →
`export_hole_unexplained` at once (an honest exporter never produces it),
also when the second trim arrives after the stop was `export_gap`. A later
control that completes the coverage turns a pending or unexplained-by-lag stop
into `export_gap`; a conflict never clears.

**Acceptance** (rule A). `federation resolve --accept-gap <source>
<control_ids…>`, with an operator identity and a REQUIRED note
(`audit_note_required`), is accepted only for a source stopped `export_gap` and
only when the named controls are exactly the covering ones
(`gap_evidence_mismatch`); the acceptance re-evaluates the coverage from
`federation_controls` inside its own transaction and refuses
(`gap_not_explained`) if it is no longer an exact single coverage. For each origin `o` the map names in `H`, the
positions not yet held, `N_o = {s : s > last_origin_seq(o)}`, must continue the
cursor: `N_o = [last_origin_seq(o) + 1, …, last_origin_seq(o) + |N_o|]`. If any
origin fails, nothing changes and the source stays stopped naming it
(`gap_origin_not_contiguous`). Otherwise one transaction writes the
`federation_gap_acceptances` row keyed by the source, the incarnation, the
control ids and the **accepted hole** (with every loss), advances each origin
cursor to `max(N_o)` (an empty `N_o` is a no-op, never a rewind), sets
`export_checkpoint = H.end` and resumes the source at `n`. A retry that matches
the row is a no-op; a later distinct hole under the same control is a new row.
**A gap acceptance never skips a permanent record**: no trim names one, so no
accepted hole contains one, and the attestation that authenticates the records after a
hole is always delivered and finalized. The stated exception is an incarnation whose exporter ran an earlier sweep that did not keep `authority.attestation`
records and trimmed one. The hole is accepted like any other. The records that this attestation authenticated are then
refused `origin_conflict` / `broker_unattested` (§14.2 step 1) with no cursor advance. An incarnation that was created by
an exporter with the present rule never has this limitation. There is no obligation to export the records again. The
remedy of the operator is a recreation of the export stream (rule I): it exports every durable row, the attestations
included, into a new incarnation, and each peer pairs again.

**Recreation** (rule I, exporter). One transaction of the single writer that
runs the sweep and the emitter retires the current row of
`export_incarnations` and inserts the new incarnation, moves every
`federated_records` locator to `export_locator_history`, marks every `intended`
or `published` trim intent `abandoned` (it never publishes or deletes again;
its published control stays old-incarnation evidence), and re-queues every row
— exported, trimmed or `pending` — as `pending` with no locator. The emitter's
barrier re-exports every row from its stored bytes into the new stream in
`recv_seq` order and stamps `(export_incarnation, export_seq)`; the locator is
unique per incarnation. Pin-chain records are thereby present in every
incarnation, and a record trimmed in the old one is re-trimmed by the sweep under
new-incarnation evidence.

**Re-pair** (rule I). A re-pair to a new incarnation sets the receiver's
baseline (the incarnation, and `export_checkpoint` = its first retained position
− 1, from the signed pairing record); old-incarnation rows stay for audit and
never cover a hole, and old controls still sourced are ignored. A re-pair that
keeps the incarnation, and a restart, keep same-incarnation evidence valid. The
exporter resets the peer's floor to the new pairing's baseline.

**Compatibility** (rule V). A v1.0 peer that does not read controls stops at
the first hole — `export_hole_unexplained`, or the §14.5 origin gap if it keeps
no export checkpoint — and never advances on its own.

Modeled in [`specs/ExportRetention.tla`](../../specs/ExportRetention.tla), paired
with [`docs/models/export-retention.md`](../models/export-retention.md); the
traces are the `export-retention-trace` fixtures of
[`docs/conformance.md` §7b](../conformance.md).

---

## 16. Formal models of the reference bindings

Three of this document's bindings carry their own proof obligation. They are
reference-implementation models: they assume the protocol models of
[PROTOCOL.md §16](../protocol/PROTOCOL.md) rather than restating them.

| Model | File | Checks | Binding |
|---|---|---|---|
| Delivery responder | [`specs/DeliveryResponder.tla`](../../specs/DeliveryResponder.tla) | The closed per-(event, recipient) machine; per-attempt token freshness; endpoint binding across two credentials of one principal; the `fetch_id` replay with the recorded row set; deadlines, `MaxDeliver` exhaustion, expiry; terminal conflicts; and the ack-outbox emission boundary as an **identity** composition — the row's position, time and digest are stamped in the recording transaction, the emitter presents the stored values, and admission's tombstone answers a post-crash re-drive as an exact replay, so each `ack` event is admitted **at most once** and no re-drive is refused as `event_id_reuse` (that each row is eventually submitted is an operational assumption, not a checked claim); the **receipt cut** (a delivery row whose event is an `ack` authors no receipt); and the **outbox bound over un-emitted rows** (every deciding transaction accounts for all its new rows, one that does not fit is not taken, emission releases capacity). | §7.3, §7.4 |
| Outbox drainer | [`specs/OutboxDrainer.tla`](../../specs/OutboxDrainer.tla) | At most one lock holder; the non-blocking try-lock and takeover after a holder's death; the lost-reply window and its idempotent re-publish; lock-holder-only compaction after an authorizing ack; `rejected` / `quarantined` / `blocked`; a blocked head stopping the stream; resequencing (contiguity restored, nothing lost or reordered); the **audited purge** — it removes only `rejected` rows, moves neither head nor epoch nor contiguity, and returns a store of them to empty; and the **audited history purge** of `dropped` / `released` rows, with its append-only audit. | §8.3 |
| Export retention | [`specs/ExportRetention.tla`](../../specs/ExportRetention.tla) | The export retention control plane: publish before delete, the `pending` crash fence, the permanent pin chain, a trim only after the peer finalized or the record's own horizon passed, a progress floor that never runs ahead of the receiver (pairing and incarnation checked), hole acceptance that skips no retained record, keeps every origin's accounted positions a prefix of its cursor and never rewinds, and incarnation isolation of trim evidence across a stream recreation. | §13.1, §14.2, §14.6 |

All three are paired with prose partners in
[`docs/models/`](../models/README.md) and are run by the same
command as the protocol models, `make check-specs` (§21).
The delivery model runs as **two** configurations: the safety pass at the full
constants, and its termination obligations under declared fairness at smaller
ones, because liveness checking builds the behaviour graph and needs more
memory. Both are registered; neither is optional.

---

## 17. Security and trust model

### 17.3 Concurrency and first launch

Concurrent first launches MUST use a **process lock** (an OS advisory lock on a
lock file in the runtime directory) so multiple harnesses cannot start competing
runner brokers. The winner writes the atomic state file (§18); losers connect to
it.

### 17.6 Authorization: the NATS permission template (Binding 5)

Authorization is **subject-encoded, principal-isolated, and gives principals no
JetStream access at all**. This is the complete v1 template:

| NATS user | Publish | Subscribe | Notes |
|---|---|---|---|
| **Principal credential** `C` of `(P, H)` | `trenza.in.<P>.<H>.<C>.>`, `trenza.out.<P>.<H>.<C>.>` | `_INBOX.<P>.<H>.<C>.>` | **No `$JS.>` permissions of any kind** — principals never speak to JetStream. Issued by the enrollment responder (§17.7); **one NATS user per credential**, named by its `credential_id` `C` (§3.5); one live credential per `(P, H)`. |
| **Broker principal credential** `C_B` of `(B, H_B)` | `trenza.in.<B>.<H_B>.<C_B>.>`, `trenza.out.<B>.<H_B>.<C_B>.>` | `_INBOX.<B>.<H_B>.<C_B>.>` | The broker publishing **as itself** — genesis revisions, `enrollment.pending`, its decisions ([PROTOCOL.md §17.2.3](../protocol/PROTOCOL.md)); the same template as any principal. |
| **Admission responder** (broker) | `_trenza.log.>` · `$JS.API.STREAM.INFO.trenza_log` · `$JS.API.DIRECT.GET.trenza_log` · `$JS.API.DIRECT.GET.trenza_log.>` | `trenza.in.>` · `_INBOX.adm.>` | Replies to clients via NATS **`allow_responses`**. The only publisher to `_trenza.log.>`. `STREAM.INFO` feeds the sequence forecast; the two Direct Get forms serve the rebuild barrier and lost-PubAck recovery (by sequence, and by subject with a filter). Its **own** reply prefix, disjoint from any principal's. |
| **Delivery responder / retention sweep** (broker) | `$JS.API.DIRECT.GET.trenza_log` · `$JS.API.DIRECT.GET.trenza_log.>` · `$JS.API.STREAM.MSG.DELETE.trenza_log` · `$JS.API.STREAM.MSG.DELETE.trenza_fed_<tok(this_domain)>` · and, **per configured source domain `d`**, `$JS.API.DIRECT.GET.trenza_src_<tok(d)>` · `$JS.API.DIRECT.GET.trenza_src_<tok(d)>.>` · `$JS.API.STREAM.MSG.DELETE.trenza_src_<tok(d)>` · and, **per paired peer `p`**, `$JS.API.DIRECT.GET.trenza_fedack_<tok(p)>` · `$JS.API.DIRECT.GET.trenza_fedack_<tok(p)>.>` · then `$JS.API.CONSUMER.CREATE.trenza_log.>` · `$JS.API.CONSUMER.INFO.trenza_log.>` · `$JS.API.CONSUMER.DELETE.trenza_log.>` · `$JS.API.CONSUMER.MSG.NEXT.trenza_log.>` · `$JS.ACK.trenza_log.>` | `trenza.out.>` · `_INBOX.dlv.>` | Direct Get loads bodies from **whichever** stream the row's locator names (§6.5), which is why the source streams appear. `STREAM.MSG.DELETE` is how the sweep (§13.1) removes an expired record, since automatic limits are off — including from this domain's **export** stream, where the sweep is the **only** deleter and deletes only positions a published trim names (§14.6). The `trenza_fedack_<tok(p)>` Direct Gets read each peer's last progress (§14.6). The sweep publishes **no** control. The four `CONSUMER.*` families plus the ack subject are what a durable **pull** consumer needs. |
| **Federation finalizer / export emitter** (broker) | `_trenza.fed.<tok(this_domain)>.>` · `_trenza.fdl.<tok(this_domain)>.ctl` · `$JS.API.DIRECT.GET.trenza_fed_<tok(this_domain)>` · `$JS.API.DIRECT.GET.trenza_fed_<tok(this_domain)>.>` · and, **per configured source domain `d`**, `_trenza.fdl.<tok(d)>.ack.<tok(this_domain)>` · `$JS.API.CONSUMER.CREATE.trenza_src_<tok(d)>.>` · `$JS.API.CONSUMER.INFO.trenza_src_<tok(d)>.>` · `$JS.API.CONSUMER.DELETE.trenza_src_<tok(d)>.>` · `$JS.API.CONSUMER.MSG.NEXT.trenza_src_<tok(d)>.>` · `$JS.ACK.trenza_src_<tok(d)>.>` · and the same five `CONSUMER.*` / ack grants on `trenza_srcctl_<tok(d)>` for the control reader | `_INBOX.fed.>` | The only publisher to this domain's export stream (§14.2) **and to its control subject** (§14.6): the emitter publishes every `trim` before the sweep may delete. As a **receiver** it publishes signed `progress` to each source exporter's ack subject for this domain — across the federation account boundary, and nowhere else. It consumes each per-source stream (and each control landing stream) through a durable pull consumer and Direct Gets its own export stream for the last-by-subject fence. It serves no request subject, so it needs no `allow_responses`. |
| **Paired peer `p`** (in this domain's **federation account**) | `_trenza.fdl.<tok(this_domain)>.ack.<tok(p)>` · the source-read of `trenza_fed_<tok(this_domain)>` and `trenza_fedctl_<tok(this_domain)>` (consumer creation for JetStream sourcing on those two streams only) | its own sourcing reply prefix | Generated per paired peer at pairing (§14.6). A peer publishes **only** its own ack subject: never the control subject, another peer's ack subject, a data subject or a stream delete. This is the export API guard of the federation account boundary. |
| **Provisioning identity** (broker, startup only) | `$JS.API.STREAM.CREATE.*` · `$JS.API.STREAM.UPDATE.*` · `$JS.API.STREAM.INFO.*` | `_INBOX.prov.>` | Creates and validates the streams of §9.1 against the required profile. It is a **separate credential used only at startup**, never held by a responder, and a deployment that provisions its streams externally does not issue it at all. It has **no** publish permission on any data subject and no `STREAM.DELETE` or `PURGE`. |

- **Every JetStream operation is request/reply**, so a broker-side user that
  performs one needs a publish permission on the exact `$JS.API.…` subject and a
  subscribe permission on its own reply prefix.
- **`*` matches exactly one **whole** token and never a substring.** That is why
  the per-source grants are **generated from the configured source set** — one
  exact `trenza_src_<tok(d)>` grant per pinned origin domain, written out when
  the broker's peers are configured — rather than abbreviated to a
  `trenza_src_*` pattern, which would authorize nothing at all because the
  wildcard cannot match part of a token. It is also why the endpoint families are
  spelled out: a durable pull consumer's
  endpoints are `$JS.API.CONSUMER.CREATE.<stream>[.<consumer>[.<filter>]]`,
  `…INFO.<stream>.<consumer>`, `…DELETE.<stream>.<consumer>` and
  `…MSG.NEXT.<stream>.<consumer>`, and each delivered message is acknowledged on
  `$JS.ACK.<stream>.>`. A single `$JS.API.CONSUMER.*` grant matches **none** of
  them, and a role without `$JS.ACK.<stream>.>` can fetch a message and never
  acknowledge it — the finalizer would consume a sourced record and stall. The
  ack subject's **inner shape is the substrate's, and the reference does not
  depend on it**: the grant is the whole `$JS.ACK.<stream>.>` subtree, so it
  holds across the token layouts different server versions use, and the broker
  **validates at startup** that the ack subjects its consumers are handed fall
  inside the subtree it was granted. Naming those prefixes per user
  (`_INBOX.adm.>`, `_INBOX.dlv.>`, `_INBOX.fed.>`) keeps them disjoint from
  `_INBOX.<P>.<H>.<C>.>`, so no broker-side reply can land in a principal's inbox
  and no principal can observe a broker's API traffic.
- **Direct Get is opt-in per stream, so the profile enables it.** Every stream
  these bindings read — `trenza_log`, each `trenza_src_<tok(domain)>`, and
  `trenza_fed_<tok(this_domain)>` — is created with **`allow_direct: true`**;
  without it the server refuses every `$JS.API.DIRECT.GET`, which would break the
  admission rebuild barrier, delivery's body loads and the export dedup fence at
  once. The rest of the profile is equally deliberate: **`max_age: 0`** and no
  other automatic limit (retention is the application's sweep, §13.1),
  `retention: limits`, `discard: new` so a full stream refuses a write rather
  than dropping an accepted event, and `deny_delete: false` because the sweep is
  the only thing that removes a record. A deployment that provisions streams
  itself MUST create them this way, and the broker **validates the profile at
  startup** and refuses to serve a stream that does not match — a silently
  missing `allow_direct` would otherwise surface as a recovery failure long
  after the fact. **Two federation control streams differ on purpose** (§14.6):
  each `trenza_fedack_<tok(p)>` is a **last-value** stream (`allow_direct:
  true`, `max_msgs_per_subject: 1`, `discard: old`, no age limit), because only
  a peer's latest progress floor matters; and `trenza_fedctl_<tok(this_domain)>`
  is **permanent** (no limits, `deny_delete: true`), because a trim control is
  the evidence a returning peer needs for as long as the incarnation lives.
- The **externally managed NATS** deployment option (§2.1) is exactly this table:
  four broker-side users, the per-peer federation users of §14.6 and the
  principal credentials, with no wildcard `$JS.>` grant anywhere. The embedded server uses the same grants rather than
  an in-process bypass, so the security boundary is one set of rules and not two.
- One NATS **account per trust domain**; principals are users in it — **one
  user per credential**, so revoking a credential is revoking a user. When the
  admission transaction that suspends, retires or restores a subject — or the
  enrollment transaction that re-issues a credential — commits, the broker
  **revokes the NATS users** of every credential it revoked (the embedded
  server: the authorization reload with those users removed; an externally
  managed server: the account's user revocation, which the server enforces by
  disconnecting the user and refusing its reconnects). The revocation is a
  **post-commit** action, idempotent and retried until it succeeds, and it is
  **not the fence**: the fence is the per-request predicate of §3.5 that the
  `<C>` segment makes evaluable; the disconnect is what
  [PROTOCOL.md §17.2](../protocol/PROTOCOL.md) demands of a substrate that
  cannot identify the credential per request, kept here as defense in depth.
- **Federation leaf connections use a separate account** with import/export of
  the replicated subjects only (§14.1), so a federation peer can never reach a
  principal's inbox or the responders' request subjects. The account exports to
  a paired peer exactly the sourcing of the export and control streams and
  accepts from it exactly one publish subject, its own
  `_trenza.fdl.<tok(this_domain)>.ack.<tok(p)>` (the paired-peer row above).
- `allow_responses` is what lets a responder reply to a request without holding a
  publish permission on `_INBOX.>`, so no responder can inject into a
  principal's inbox outside a reply it was asked for.

- There is **no pre-enrollment NATS user**: enrollment happens on the enrollment
  listener (§17.7), and the first NATS credential a principal holds is the one
  enrollment issued.

Because permissions are per credential and not per binary, a deployment MAY issue
a receive-only credential (drop `trenza.in.<P>.<H>.<C>.>`) for a receiver-mode
process (§2.3).

**The HTTP binding uses the same credential.** This template authorizes the
reference product's additional NATS binding (§3.5,
[PROTOCOL.md §22](../protocol/PROTOCOL.md)). On the mandatory HTTP binding
([HTTP-BINDING.md §4](../protocol/HTTP-BINDING.md)) the same transport
credential travels as `Authorization: Bearer`, and the broker resolves it per
request to the same `credentials` row as the NATS user `<C>`. A revocation
therefore fences the credential on both bindings in one transaction. The NATS
user revocation above stays the NATS-only defense in depth; HTTP has no
connection to cut, because every request is fenced on its own.

### 17.7 The enrollment channel (Binding 6)

[PROTOCOL.md §17.2.1](../protocol/PROTOCOL.md) makes two demands a NATS subject
cannot meet: a pre-enrollment client holds no credential a subject could
attribute (§3.5), and every broker-issued `nonce_b` and the off-host preflight
are bound to a **connection** the broker must be able to see. The enrollment
channel is therefore a **broker-owned listener** served by the **enrollment
responder** in the broker process. Its carriage — the paths `/enroll/v1` and
`/enroll/v1.1`, the status codes, the connection rule, the pre-enrollment
credential header and the TLS certificate profile — is the HTTP binding's
([HTTP-BINDING.md §9](../protocol/HTTP-BINDING.md)). This section states the
reference product's listener:

| Trace | Listener | Pre-enrollment credential |
|---|---|---|
| **Loopback** | A Unix domain socket `enroll.sock` in the runtime directory (§18.2), mode `0600`; on Windows a named pipe with a current-user-only ACL. | The per-runner runtime credential (§18.2). |
| **Off-host** | `enroll_listen_addr` (§18.3). The broker keeps a certificate for its attested `broker_key` in its runtime directory (§18.2) and replaces it whenever an attestation rotates that key. | An **enrollment-only bearer secret** from the provisioning bundle. |

**Path generations.** The listener serves `/enroll/v1` and `/enroll/v1.1`
([HTTP-BINDING.md §9.2](../protocol/HTTP-BINDING.md)). A product that
does not implement v1.1 answers the v1.1 paths `404`. A v1.1 broker builds the
extended result in the **commit transaction** of the re-issuance (§9.2
"Enrollment binding", the same serialized transaction that revokes the previous
row of `credentials` and inserts the new one): `key_epoch` is the
`pin_store.key_epoch` it reads there, `broker_sig` signs the whole message, and
the bytes are what `issued_nonces.credential_result` stores — so an identical
proof retry re-sends **those bytes**, never a rebuilt message and never a fresh
read of the epoch. The stored row records the generation it was issued on, which
is how the responder answers the retry only on that generation's path.

**The connection is the protocol's connection.** The responder keeps a
per-connection context — the preflight's outcome (off-host) and every `nonce_b`
it issued on that connection — and records the connection identifier in the
issued-nonce table (§9.3). Every broker-side check runs at the instant of the
action it belongs to, and the broker's own effective attestation at that
instant is selected from `broker_attestations` (§9.3) as
[PROTOCOL.md §17.2.3](../protocol/PROTOCOL.md) prescribes — a broker whose
presented attestation has expired refuses (`authority_invalid`) rather than
completing under one the client never saw.

**Subject state on the enrollment channel
([PROTOCOL.md §17.2](../protocol/PROTOCOL.md)).** The predicate a message must
satisfy is per message, and it is evaluated **at the commit step**, inside the
same serialized transaction as the pin (§9.2 "Enrollment binding"), so an
operation authorized when its challenge was issued is still refused when a
retirement or suspension committed first:

| Message | Subject state required | Refusal |
|---|---|---|
| `hello`, `request` (a new subject), a tokenless host proposal | none — the subject does not exist yet | — |
| `host` (an additional host for an existing subject) | `pinned`; the proof signed by the **current** pin | `actor_retired`; `principal_suspended`; `proof_invalid` for a stale key |
| `credential_request` / `credential_proof` (either path generation) | `pinned`; the proof signed by the **current** pin — after a restore this is what re-issues per host while every earlier credential stays revoked | `actor_retired`; `principal_suspended` (no current pin) |
| `status_request` / `status` (a poll that would deliver a result) | `pinned`; the `status` signed by the **current** pin — the protocol lists the poll among the exchanges about an existing subject, and a suspended subject has no current pin (its credentials are all revoked, so there is nothing a poll could re-deliver) | `actor_retired`; `principal_suspended` |

**Which key verifies a message from a suspended or retired subject.** The
current key columns of `pin_store` are `NULL` in those states (§9.3), so the
responder verifies such a message against the **`pin_history` row at the
subject's last key-bearing epoch** — the key that *was* pinned. That epoch is
below the subject's current `key_epoch`: a revocation advances the epoch on
`pin_store` but writes no `pin_history` row (only the genesis and a rotation
do), and every further authority revision of a suspended subject — another
revocation, the retirement — advances it once more without one, so the
verifier row may sit any number of epochs back and is found by *the greatest
epoch on `pin_history` below the current one*, never by "current minus one".
A well-signed `credential_proof`
or `status` from a suspended subject therefore reaches the commit step and is
refused there, `principal_suspended`, never mistaken for `proof_invalid` — the
refusal names the subject's state, which is what tells the holder to wait for
an authority restore. The same transaction is where
enrollment step 1 **inserts the candidate key into `key_ownership`** (§9.3) —
the one namespace every key-pinning path shares: an ordinary principal's
history, an attested `broker_key`, the root's chain, an applied remote copy —
so a candidate key any of them already binds is `key_already_enrolled` before
anything is pinned, the subject's own historical keys included
([PROTOCOL.md §17.2](../protocol/PROTOCOL.md)); the same insert guards a
rotation's finalization (§9.2 step 6), the admission of an
`authority.attestation` naming a `broker_key`, and the root's rotation.

The restart reconciliation of a `committing` record re-reads the pin state the
same way: a record whose subject was retired meanwhile **fails** at re-drive
instead of finalizing — the one refusal that **changes the record**, to
`failed` with `actor_retired` as its reason, because a `committing` record
must reach a terminal state and can never finalize once the retirement is
absorbing (the retirement already revoked its credential; the pin stays
`retired`). Every other refusal above writes nothing at all — no pin,
credential, token or record change — and even the failed re-drive writes
nothing beyond that one record transition.

**The record deadline and its sweep.** The responder keeps two clocks that never
stand in for each other (§18.3): the **nonce clock**, `issued_nonces.expires_at`
(`enrollment_challenge_expiry`), judged `t ≤ expires_at` live and answered
`challenge_expired` — a refusal of one message — and the **record clock**,
`enrollment_records.expires_at` (`enrollment_expiry`), judged `t < D` live and
`t ≥ D` expired — a state. The sweep is not a request and carries no pin fence;
it runs at least every `retention_sweep_interval`, and every message that reads
a record compares `now` with its `D` first, so the answer never depends on when
the sweep last ran. That check precedes the commit effects too: a first
`EnrollProof` processed at `t ≥ D` (its nonce still live) is a proof the broker
RECEIVED: it consumes that proof's `nonce_b` (`issued_nonces.answered_at`, as any
received proof does — the record walks `proof_received → expired`), writes the
record's `expired` state and nothing else, and is refused `challenge_expired`;
a sweep alone, with no proof, spends no nonce, and a decision
applied at `t ≥ D` commits nothing — no pin, no token use, no credential — while
a record already `committing` when `D` arrives finishes. The record's own
`credentials` row is found through the record (`enrollment_records.credential_id`),
never through a delivered result, so the sweep revokes it even when the
`EnrollResult` was lost. For a `committed` record that was never activated, the
sweep is **one local transaction** that writes:

| Table | Write |
|---|---|
| `enrollment_records` | `state` ← `expired`; `result` ← `NULL`; `updated_at` |
| `credentials` | the record's **own** row, if its `state` is still `issued`: ← `revoked` (`revoked_at`), with the transport invalidation (NATS) of that credential only; a row already `revoked` by a re-issuance, a suspension or a retirement is left as it is |
| `pin_store`, `pin_history`, `key_ownership` | **nothing** — the principal stays `pinned`, its key stays owned for good |
| `token_ledger`, `host_registry` | **nothing** — the token use is not refunded |
| every other `credentials` row, the stream registry, the log | **nothing** — no `identity.revision` is written; another host's credential, active or not, is untouched |

The listener's answers follow from the record and the instant of the answer
(not of the challenge): `committing` while the commit runs, `committed` **with**
the stored result for a poll answered at `t < D` and a `pinned` subject,
`activated` (no result) for an activated record, and **`expired` (no result)** for
a poll answered at `t ≥ D` about a record the deadline reaches (a pre-commit
state, or `committed` and never activated) — a state answer, HTTP `200`, so the
pin-state fence of the table above (which guards a poll that would *deliver* a
result) does not apply to it: a suspended or retired subject's expired record
answers `expired` too, with its pin untouched. `committing`, `activated`,
`rejected` and `failed` keep their state at any instant, and a poll that would
deliver a stored result for such a subject stays refused. A connection that presents the revoked credential is refused
`credential_revoked`, whether it arrives a moment before the sweep ran or after
(its activation and the sweep are two writes of the same serialized
transaction, so exactly one wins and an `activated` record never expires). The
same sweep expires an unactivated **host** record (PROTOCOL.md §17.2.2) with the
same writes against that record's own credential only; a re-issuance for the
pair (`credential_request`, subject state `pinned`) is the recovery for both. A
record found `committing` at `D` is finalized by the commit or the restart
re-drive first and swept at the next pass.

**Attestation status issuance.** The broker obtains a fresh
`attestation_status` from the authority every `attestation_status_issue_interval`
(§18.3, half the clients' default `attestation_status_max_age`) and presents the
latest one — naming its effective attestation by digest — in every
bootstrap-carrying message.

---

## 18. Discovery, runtime files, and configuration defaults

### 18.1 Discovery scopes

| Scope | Mechanism | Default |
|-------|-----------|---------|
| Same runner | Atomic state file + two TCP endpoints bound to `127.0.0.1`: the authenticated NATS client endpoint and the HTTP endpoint. | On. |
| Same LAN | mDNS / DNS-SD. | Off (opt-in). |
| Cross-network | DNS SRV, well-known endpoint, explicit config, or enrollment token. | Off (opt-in). |
| Federation | Outbound leaf connection to a pinned upstream identity. | Off (opt-in). |

### 18.2 Runtime files

The runner broker selects its two **managed loopback ports**, one for NATS and one
for the HTTP front end, and records them in an **atomic state file**. Example:

```json
{
  "broker_id": "01JADZBRKRAKM4P6R8S0V2W4XT",
  "pid": 4711,
  "nats_url": "nats://127.0.0.1:41222",
  "http_origin": "http://127.0.0.1:41223"
}
```

The file names the `broker_id` with both endpoints, so a client on the same
host can use it as the trusted configuration of the local binding
([HTTP-BINDING.md §4.1](../protocol/HTTP-BINDING.md)) for each of them. The HTTP
endpoint is on by default, because the HTTP binding is mandatory
([PROTOCOL.md §22](../protocol/PROTOCOL.md)). It serves the discovery document at
`<http_origin>/.well-known/trenza` and the event path.

**The path of a producer on the same runner.** It has only the default runtime files
and no delivery role:

1. It reads the state file and its credential from the runtime directory, and it
   checks that the `broker_id` of the state file is the broker that issued the
   credential.
2. It connects to `nats_url` and submits its events there (§3.5, local binding).
3. Before the first submission of a carrier, it gets the discovery document from
   `http_origin`. The local binding holds for this connection, because the state file
   names the endpoint for the `broker_id`. The document is thus from the broker
   (PROTOCOL.md `TRZ-VER-006`), and the request needs no credential.
4. The registry read (X4, §3.5) uses the same `http_origin`, with the credential.

**The state file can change while the client runs.** A broker that starts again, for
example after an upgrade, can select other ports and then replaces the file. The
client thus keeps no endpoint from an earlier read. Before each new connection to
NATS or to the HTTP endpoint, and before each request for the discovery document, it
reads the file again and does the check of step 1:

| The file at that time | What the client does |
|---|---|
| Names the issuer of the credential | It uses the `nats_url` and the `http_origin` of this read. A connection to another address is not used for a new request; the client closes it. |
| Names the issuer, but has no `http_origin` (an older broker) | It uses `nats_url`. It gets no discovery document, so it does not start the **first** submission of a carrier (`TRZ-VER-005`), and it reads the file again at the next delay of `TRZ-VER-008`. A carrier with a submission record needs no document: when the outbox and replay rules permit it, the client repeats it over `nats_url` (PROTOCOL.md §19, `TRZ-VER-007`). |
| Is absent, or names another broker | It uses no endpoint of the file and no endpoint of an earlier read. It reads the file again at its next attempt. |

Example: a producer runs during the upgrade of its broker from a version with no
`http_origin`.

1. The producer has a carrier at `schema_minor` 2 that it never sent. The state file has no
   `http_origin`, so the producer withholds the carrier and tries again with an
   increasing delay.
2. The operator upgrades the broker. The new process selects its ports and replaces the
   state file, which now has an `http_origin`.
3. The NATS connection of the producer ends. For the new connection, the producer
   reads the file and connects to the current `nats_url`.
4. At the next delay, the producer reads the file, finds the `broker_id` of its issuer
   and gets the discovery document from the new `http_origin`. The document lists
   minor 2, so the producer submits the carrier and then the later entries of the stream.

The same steps apply when only the port in `http_origin` changes. The producer does
not start again in either case.

Example of the opposite direction: the broker commits a carrier, the reply is lost, and
the operator installs an older version whose state file has no `http_origin`. The
carrier has a submission record. The producer reads the file, connects to the current
`nats_url` and sends the identical carrier. The broker answers as PROTOCOL.md §19
states. After a final outcome, the later entries of the stream follow.

PROTOCOL.md §19 states what a withheld carrier does to the later entries of the same
stream. A client on another host has no state file. Its trusted configuration names
two endpoints for the `broker_id`: the NATS server URL and the HTTP origin.

The discovery state and generated NATS credential files live in the
platform's **per-user runtime directory**:

- Linux: `$XDG_RUNTIME_DIR/trenza/` (fallback `~/.local/state/trenza/`).
- macOS: `~/Library/Application Support/trenza/`.
- Windows: `%LOCALAPPDATA%\trenza\`.

Files use mode **`0600`** on Unix-like systems and a **current-user-only ACL** on
Windows. The state file is replaced **atomically** (write-temp + `rename`). Stale
state (dead PID, unreachable port) is detected and cleaned on next launch. All
paths and the ports are **overridable** by configuration.

The same directory holds the **per-session identity file** consulted by the
identity-profile resolution of §2.4, the software signer's key material (§2.4),
and the bridge's **per-source policy files** (§9.4).

It also holds the **trust anchor file** `anchor.json` — the immutable genesis
root and the current `(root, root_epoch)` the client has upgraded to
([PROTOCOL.md §17.2.1](../protocol/PROTOCOL.md), client anchor state) — written
by the broker on the same host (the loopback provisioning of the anchor) and, for
off-host clients, seeded from the provisioning bundle; a client advances the
current pair only along a verified chain and never rewrites the genesis root.
The broker's runtime directory additionally holds its TLS certificate and key
(§17.7) and the enrollment listener socket. A client's **pending enrollment
state** (`enrollment_id`, the candidate key, the attestation it verified at the
challenge) lives in `client.sqlite` (§8.1), so a lost `EnrollResult` is recovered
through a status exchange after a restart.

### 18.3 Configuration and defaults table

| Key | Default | Configurable | Notes |
|-----|---------|--------------|-------|
| `inline_event_max` | 512 KiB | Yes | < NATS `max_payload` (1 MiB). [PROTOCOL.md §11.1](../protocol/PROTOCOL.md). |
| `nats_max_payload` | 1 MiB | Yes (advanced) | Reference substrate default. |
| `outbox_max_bytes` | 2 GiB | Yes | **Per-stream** outbox size, the protocol's unit — not per session. A client's outbox counts every row's `envelope` bytes, terminal rows and retained history rows (`dropped`, `released`, until an operator history purge, §8.3) included; the broker's `broker_outbox` counts the projected signed-envelope bytes of its **un-emitted** rows only (§7.4). [PROTOCOL.md §12.1](../protocol/PROTOCOL.md); §12.1. |
| `replay_horizon` | 30 days | Yes (upward) | Automatic idempotent replay window: a duration. What the acceptance index covers after an increase: [PROTOCOL.md §10.4](../protocol/PROTOCOL.md). |
| `acceptance_index_horizon` | ≥ `replay_horizon` | Yes | MUST be ≥ replay horizon. An increase does not bring back a deleted tombstone. [PROTOCOL.md §10.3, §10.4](../protocol/PROTOCOL.md). |
| `registry_retention` | ≥ `replay_horizon` (default 30 days) | Yes | Stream-registry entry retention; MUST be ≥ the replay horizon. Reservation rows are exempt and never expire. [PROTOCOL.md §3.3, §10.4](../protocol/PROTOCOL.md); §3.3. |
| `event_retention` | 20 days | Yes | The default class's period, driven by `broker_time` and applied by the retention sweep — **not** by a stream limit, which cannot express a per-event class (§13.1). [PROTOCOL.md §13.1](../protocol/PROTOCOL.md). |
| `ephemeral_retention` | 1 h | Yes | The `ephemeral` class's period; applied by every domain that holds the event, replication included (§13.1, §14.2). |
| `retention_sweep_interval` | 5 min | Yes | How often the sweep runs; it bounds how long an expired record outlives its class. §13.1. |
| `peer_gap_horizon` | 7 days | Yes | **Per record**: an export a paired peer has not finalized stops blocking its trim once `now − class_expiry ≥ peer_gap_horizon` (eligible at exactly the horizon). It bounds how long one record outlives its class in the export stream; a peer that falls further behind meets an `export_gap` (§13.1, §14.6). |
| `control_lag_horizon` | 1 h | Yes | How long a receiver waits, stopped `export_gap_pending`, for a trim control covering a hole before faulting `export_hole_unexplained` (§14.6). |
| `export_trim_batch` | 1 000 positions | Yes | The largest run one trim control declares; it bounds the control's size (§14.6). |
| `ack_wait` | 30 s | Yes | The delivery deadline: `deadline = now + AckWait` at fetch time. Must exceed a recipient's realistic processing time, or rows redeliver under a live attempt. [PROTOCOL.md §6.2, §7](../protocol/PROTOCOL.md); §7.3. |
| `max_deliver` | 5 | Yes | The attempt **retry** ceiling: once the last permitted attempt of a row has ended without a terminal state, the sweep records `exhausted`. It bounds retries, not waiting — an `ack-critical` row nobody ever fetches stays `entitled` at attempt 0, which is deliberate (§7.3). [PROTOCOL.md §6.2](../protocol/PROTOCOL.md); §7.3. |
| `fetch_retry_horizon` | 10 min | Yes | How long a fetch record answers a retry of its `fetch_id` (§7.3); past it a retry is the stable `fetch_expired`, never a fresh selection. MUST exceed a client's own retry window. |
| `duplicate_window` (NATS) | 2 min | Yes (advanced) | Optimization only; not the guarantee. [PROTOCOL.md §10.1](../protocol/PROTOCOL.md). |
| `enrollment_challenge_expiry` | 120 s | Yes | **The nonce clock.** The `expires_at` window of every broker-issued challenge (`EnrollChallenge`, `CredentialChallenge`, `EnrollStatusChallenge`): it bounds one `nonce_b` and nothing else. A message answering a nonce is live through `t ≤ expires_at`; later it is `challenge_expired`, a refusal of that message that leaves the record alone. Issued nonces are retained until it passes plus `replay_horizon`. [PROTOCOL.md §17.2.1](../protocol/PROTOCOL.md); §17.7. |
| `enrollment_expiry` | 7 days | Yes | **The record clock.** Lifetime of an enrollment record — the record of an `EnrollRequest` and, separately, of a `HostEnrollRequest` — from its first challenge: the record deadline `D = challenge broker_time + enrollment_expiry` (the `expires_at` of `EnrollPending`, and `enrollment_records.expires_at`, §9.3). A record is live for `t < D` and `expired` for `t ≥ D` (the deadline instant itself is expired). At `D` an unactivated `committed` record becomes `expired`, its result is cleared and **its own credential** is revoked; the pin, the key history and every other credential are untouched (§17.7). It is never the nonce window: the two clocks do not stand in for each other. [PROTOCOL.md §17.2.1, §17.2.2](../protocol/PROTOCOL.md). |
| `max_clock_skew` | 300 s | Yes | Two bounds with one name and one default; each side sets its own. The client's symmetric bound between its clock and a challenge's `broker_time` ([PROTOCOL.md §17.2.1](../protocol/PROTOCOL.md)). The broker's bound on how far the timestamp of a `fetch_id` can be ahead of its clock (§7.3). |
| `attestation_status_max_age` | 24 h | Yes | Client policy: the oldest fresh `attestation_status` it accepts. [PROTOCOL.md §17.2.1](../protocol/PROTOCOL.md). |
| `attestation_status_issue_interval` | 12 h | Yes | How often the broker obtains a fresh status from the authority; MUST be below the clients' `attestation_status_max_age`. §17.7. |
| `enroll_listen_addr` | off (loopback socket only) | Yes | The off-host TLS enrollment listener; enabling it requires the attested certificate of §17.7. |
| `mapping_horizon` | the bridge policy | Yes | How long the bridge retains `(source, id)` → `event_id` mapping rows; MUST be ≥ the source's retry window. An increase does not bring back an expired row. [PROTOCOL.md §10.4, §15.3](../protocol/PROTOCOL.md). |
| `loopback_addr` | `127.0.0.1:<managed>` | Yes | The NATS client endpoint. §18.2. |
| `http_loopback_addr` | `127.0.0.1:<managed>` | Yes | The HTTP endpoint: discovery document and event path. §18.2. |
| `http_listen_addr` | off (loopback only) | Yes | The off-host HTTP endpoint, with TLS ([HTTP-BINDING.md §4](../protocol/HTTP-BINDING.md)). A broker with off-host clients enables it, or puts it behind a proxy of the operator, because these clients need the discovery document. |
| `runtime_dir` | per-OS (§18.2) | Yes | Mode `0600` / user-only ACL. |
| `mdns_discovery` | off | Yes | Opt-in; off on untrusted networks. [PROTOCOL.md §17.5](../protocol/PROTOCOL.md). |
| `require_signatures` | off (v1 default) | Yes | Per scope. [PROTOCOL.md §17.2](../protocol/PROTOCOL.md). |
| `default_priority` | 4 | Yes | [PROTOCOL.md §4.3](../protocol/PROTOCOL.md). |
| `wire_format` | JSON (JCS canonical) | No (v1) | [PROTOCOL.md §4.2](../protocol/PROTOCOL.md). |
| `license` | Apache-2.0 | — | [`dependency-policy.md`](../dependency-policy.md). |

---

## 21. Conformance and CI (v1 scope)

This repository is a **specification package**: it holds no broker, CLI, MCP
server or runtime code. Its checks validate the specification, not a service.
Each check is a `make` target of the repository root:

| Target | What it checks |
|---|---|
| `check-specs` | Runs **TLC** over every `specs/*.tla` model with its checked-in `.cfg` configuration ([PROTOCOL.md §16](../protocol/PROTOCOL.md) and §16 above), and the **spec↔prose pairing**: each `specs/*.tla` has a prose partner under `docs/models/` (see [`specs/README.md`](../../specs/README.md)) |
| `check-probes` | Runs the declared counterexample probes of the models |
| `check-drift` | Fails when a change edits only one side of a spec/prose pair, unless the change has a marker that says why the other side stays correct ([`specs/README.md`](../../specs/README.md)) |
| `check-fixtures` | The **fixture self-consistency** check: each fixture declares an expected outcome |
| `check-signatures` | Verifies the real signature vectors and the enrollment transcripts |
| `check-requirements` | Checks the requirement identifiers |
| `check-backrefs` | Only the spec↔prose pairing of `check-specs`, without TLC |
| `check-public-text` | Rejects private names in public text, and links from public text to internal files. The list of names is internal, so a public copy only proves that no internal file is present |
| `test-py` | Runs the unit tests of the tools |

The workflow [`checks.yml`](../../.github/workflows/checks.yml) runs
`check-fixtures`, `check-signatures`, `check-requirements`, `check-backrefs` and
`check-public-text`. It does not run the other targets. The formal models need more
time than that job has: run them with `make check-specs` and `make check-probes`.

The service pipeline and the operator guides belong to the product repository,
which is not public, because they need code that this repository does not hold.

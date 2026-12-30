# Trenza v1 event-type schemas

The normative per-type payload schema for every v1 event type (PROTOCOL.md §5).
This is the "field-level catalog and validation rules" the event-families table
refers to. The **envelope** fields (common to all types) are in
[`PROTOCOL.md` §4.3](protocol/PROTOCOL.md); this document specifies the **type-specific**
`payload` shape, required correlation fields, enums, and validation rules, plus
the rules the actor model (PROTOCOL.md §3) adds to
every event: the id grammar, the per-kind `context` schemas, the allowed types
per kind, and the retired-name reject list.

Conventions: **R** = required, **O** = optional. Unless stated, `content_type`
describes the `payload`. [TRZ-FAM-004] A type not listed here is **not** in v1 (it is an
extension reserved under the family, PROTOCOL.md §5, §19); an implementation MUST
reject an unknown `type` at `schema_major = 1` only if the family is closed —
otherwise it preserves and forwards it as a minor extension (§4.2).
This rule governs protocol types. An application type (a `type` with `:`) is
governed by "Type names and the event-format layer" below.

**Federation transport controls are not events.** The `trim` and `progress`
controls a paired exporter and receiver exchange (`fed-control/v1`,
[REFERENCE.md §14.6](reference/REFERENCE.md)) carry no
envelope, belong to no family below, are never admitted to a log, and are never
re-exported. Nothing in this catalog validates them, and no event type is added
for them.

## Validation rules that apply to every event

1. [TRZ-FAM-005] The envelope MUST satisfy §4.3 (required fields present, exactly one of
   `payload`/`attachment` unless the type defines an empty body).
2. [TRZ-FAM-006] **Id grammar — ULID only.** `event_id`, `actor.id`, `stream_id`,
   `context.host_id`, `context.runtime_revision`, `origin_broker_id`, and a
   `routing.target.id` of kind `actor` or `stream` MUST be **ULIDs** (Crockford
   base32, 26 chars, no I/L/O/U, first char `0`–`7`). `actor.id` is allocated
   by the broker at enrollment (§3.1). A UUIDv7 or another externally minted
   agent id is not valid; a control plane integrates as an
   enrolled service with a broker-allocated id (§15.2). `on_behalf_of.id` is a
   ULID (an enrolled principal) **or** an absolute URI per RFC 3986
   (`absolute-URI = scheme ":" hier-part [ "?" query ]`) — a valid scheme, a
   non-empty remainder, **no fragment**, and only RFC 3986 characters with
   well-formed `%`-escapes; so `https://…`, `urn:…`, and `mailto:…` qualify while
   a fragment (`…#…`) or a malformed percent-escape (`%ZZ`) does not (an external
   party, §15.3). A `group` id is an opaque token.
3. [TRZ-FAM-007] **`actor`.** `actor.kind ∈ {agent, human, service, device}`; anything else
   is malformed (`invalid_actor_kind`). `actor.kind` is a binding member, so a broker
   answers such a submission with `envelope_unparseable` (PROTOCOL.md
   `TRZ-ACC-001`), or with `unsupported_schema_major` when `TRZ-ACC-002` applies. At admission the kind MUST equal the
   principal's enrolled kind (§9, `principal_mismatch`).
4. [TRZ-FAM-008] **`context` (closed per kind).** REQUIRED on every event; its schema is
   selected by `actor.kind` (table below). An unknown key is rejected
   (`unknown_context_field`); `runtime_revision` on any kind but `agent` is
   rejected (`runtime_revision_on_non_agent`).
5. [TRZ-FAM-009] **`on_behalf_of`.** When present, a **closed** object `{kind, id}`: any
   other member is malformed (`unknown_on_behalf_of_field`); `kind ∈ {human,
   service, device}` — `agent` is malformed (`delegated_agent_forbidden`);
   `id` per rule 2. Admitted only under the producer's delegation grant (§3.1).
6. [TRZ-FAM-010] **Routing matrix (closed, §6.1).** `routing.scope ∈ {direct, group, host,
   domain, federated}` (`runner` is retired → `retired_scope`). `target` is
   REQUIRED for `direct` (kind `actor` | `stream`) and `group` (kind `group`),
   FORBIDDEN for `host`, `domain`, `federated` (`target_on_broadcast_scope`).
   Any other `target.kind` is malformed (`target_kind_invalid`), also a kind of the
   other scope, for example `group` with `direct`.
7. [TRZ-FAM-011] **Retired names.** A top-level `agent_id`, `session_id`, `session_epoch`,
   `harness`, `runner_id`, or `runtime_revision` is rejected (`retired_field`,
   §4.2/§4.3); the types `session.start`, `session.end`, `session.meta` are
   rejected (`retired_type`).
8. [TRZ-FAM-012] **Allowed types per kind** (table below): a type outside the producer's set
   is rejected (`type_not_allowed_for_kind`).
9. [TRZ-FAM-013] **Always-signed control events.** `stream.start`, `stream.end`,
   `identity.revision`, `group.membership`, and the Authority family
   (`enrollment.pending`, `enrollment.decision`, `authority.attestation`,
   `principal.grants`) MUST carry a `sig` (§4.7) that verifies; a missing
   signature is `control_event_unsigned` (a Phase A failure, §9; a broker answers
   a submission with the code `sig_missing`). For an
   authority operation the signer's authority over the payload's subject is a
   Phase A check as well (`authority_invalid`, §17.2.3).
10. [TRZ-FAM-014] **Payload / `content_type` coherence** (§11.3): a JSON media type ⇒ a JSON
    value; `text/*` ⇒ a string; any other media type ⇒ a **canonical**
    base64url string — unpadded, encoded length never ≡ 1 (mod 4), zero pad
    bits, so it re-encodes to itself (`payload_content_type_incoherent`).
11. [TRZ-FAM-015] `schema_major` higher than the consumer implements ⇒ reject (§19).
    **`content_type`** MUST be in the RFC 7231 §3.1.1.1 media-type grammar
    (§4.3) — the same grammar a bridge SHOULD apply to a CloudEvents
    `datacontenttype` (`content_type_invalid`).
12. [TRZ-FAM-016] The producer signature, when present, covers the producer-signed core
    (§4.7); `core_digest` (when present) is `sha256:<64 lowercase hex>`.
13. [TRZ-FAM-017] **Closed JSON domain** (§4.2): the whole document —
    envelope, `payload`, `attachment`, `ext` — is I-JSON narrowed to exact
    binary64 (no lone surrogate, no duplicate member name, integers with
    |n| ≤ 2⁵³, finite floats); otherwise `json_domain_violation`. A broker
    refuses a submission whose defect is in a binding member with
    `envelope_unparseable` instead (PROTOCOL.md §9, `TRZ-ACC-001`). A valid higher
    `schema_major` comes first: the refusal is then `unsupported_schema_major`,
    wherever the defect is (`TRZ-ACC-002`). `json_domain_violation` is a Phase B
    refusal. A broker thus gives it only to a fresh submission that passes Phase A, and
    every Phase A refusal comes first, for example `sig_missing` or `sig_invalid` for a
    signature that §9 requires (PROTOCOL.md §4.2).
14. [TRZ-FAM-018] **No control characters in identifier strings**: `type` and `subject`
    carry no C0 control or DEL (`envelope_control_character`), which print
    identically to their absence (§4.3).

### Per-kind `context` schemas (closed)

| `actor.kind` | Required | Optional |
|---|---|---|
| [TRZ-FAM-019] `agent` | `host_id` (ULID) · `harness` (non-empty string, e.g. `claude`, `codex`) · `runtime_revision` (ULID, the effective `runtime.revision` id) | `account_alias` (string, non-secret) |
| [TRZ-FAM-020] `human` | `host_id` · `tool` (non-empty string, e.g. `trenza-cli`) | `tool_version` (string) |
| [TRZ-FAM-021] `service` | `host_id` · `service` (non-empty string) | `service_version` (string); **bridge-only** strings, REQUIRED on `external.*` events and rejected on every other type (§15.3, External family below): `source_policy`, `time_source`, `external_type`; `data_content_type` (iff the payload carries `datacontenttype`) |
| [TRZ-FAM-022] `device` | `host_id` | `model` (string), `firmware` (string) |

### Allowed types per kind

| Type(s) | `agent` | `human` | `service` | `device` |
|---|---|---|---|---|
| [TRZ-FAM-023] `message`, `reply`, `reaction` | ✓ | ✓ | ✓ | ✓ |
| [TRZ-FAM-024] `presence`, `heartbeat`, `stream.start`, `stream.end`, `stream.meta` | ✓ | ✓ | ✓ | ✓ |
| [TRZ-FAM-025] `status`, `progress`, `summary` | ✓ | ✓ | ✓ | ✓ |
| [TRZ-FAM-026] `directive`, `question`, `answer`, `command` | ✓ | ✓ | ✓ | ✓ |
| [TRZ-FAM-027] `ack`, `checkpoint`, `handoff` | ✓ | ✓ | ✓ | ✓ |
| [TRZ-FAM-028] `tool.start`, `tool.result` | ✓ | — | ✓ | — |
| [TRZ-FAM-029] `runtime.revision` | ✓ | — | — | — |
| [TRZ-FAM-030] `identity.revision`, `protocol.revision`, `group.membership` | ✓ | ✓ | ✓ | ✓ |
| [TRZ-FAM-031] `enrollment.pending`, `enrollment.decision`, `authority.attestation`, `principal.grants` | ✓ | ✓ | ✓ | ✓ (every kind may carry them; the signer's **authority** is the Phase A gate, §17.2.3) |
| [TRZ-FAM-032] `external.fact`, `external.intent` | — | — | ✓ | — |
| [TRZ-FAM-210] `standalone.event` | ✓ | ✓ | ✓ | ✓ |
| [TRZ-FAM-245] `key.succession` (from minor 3) | ✓ | ✓ | ✓ | ✓ |

The enrolled kind constrains the allowed set and the `context` schema; `type`
alone constrains the payload (PROTOCOL.md §5). A device behind a hub does not
produce: the hub (a `service`) produces `on_behalf_of {kind: device}`.

## Type names and the event-format layer

The rules of this section belong to the event-format layer (PROTOCOL.md §2): a
reader checks them from the event alone. They say which type names an
application may define, and which protocol types a standalone event
(PROTOCOL.md §4.8) may carry.

### Protocol types and application types

1. [TRZ-FAM-179] **Reserved protocol namespace.** A `type` that does not contain the
   character `:` is a **protocol type**. Every type name without `:` is
   reserved for the protocol: only this catalog defines one, in v1 or in a
   later minor version (§19). An application MUST NOT define a type name
   without `:`.
2. [TRZ-FAM-180] **Application types.** A `type` that contains the character `:` is an
   **application type**. An application type belongs to no family of
   PROTOCOL.md §5. It is valid only in an event that passes the standalone
   rules (PROTOCOL.md §4.8, `TRZ-ENV-032`). The exchange layer stays closed:
   an event that a client submits to a broker, that a broker delivers or that
   a broker federates MUST NOT have an application type (PROTOCOL.md
   `TRZ-GEN-004`). In the exchange layer, rule 8 refuses such an event for
   every kind (`type_not_allowed_for_kind`).
3. [TRZ-FAM-181] **Grammar.** An application type MUST match the rule `application-type`
   of the grammar below (ABNF, RFC 5234). Only lowercase ASCII letters, digits,
   `-`, `_`, `.` and one `:` occur. The `namespace` is a reverse-DNS name of a
   domain or project that the application's owner controls, with two or more
   labels. A `type` that contains `:` and does not match the grammar is
   malformed (`application_type_invalid`).
4. [TRZ-FAM-182] **Length bound.** An application type MUST be at most 128 characters
   long, and each `label` of its `namespace` MUST be at most 63 characters
   long. A longer type is malformed (`application_type_invalid`).

```abnf
application-type = namespace ":" name
namespace        = label 1*( "." label )
label            = lower-alnum [ *( lower-alnum / "-" ) lower-alnum ]
name             = segment *( "." segment )
segment          = 1*( lower-alnum / "_" / "-" )
lower-alnum      = %x61-7A / %x30-39   ; a-z and 0-9 only
```

No protocol type contains `:`, so no application type can be equal to a
protocol type. The examples below show the grammar. The fixture checker
(`tools/validate_fixtures.py`) applies the grammar to each example, to every
v1 type and to every retired type name.

<!-- application-type examples: tools/validate_fixtures.py checks each line -->
```text
com.example.wf:step.accepted     valid    PROTOCOL.md Appendix B.3
com.example.wf:step.accepted.v2  valid    the second version of that type
com.example.wf:step.accepted.v1  valid    a reader accepts it; a writer of minor 3 fails version_suffix_invalid
com.example:door_opened          valid    "_" and "-" are allowed in a segment
wf:step.accepted                 invalid  the namespace has one label
com.example.wf:Step              invalid  an uppercase letter
com.example.wf:                  invalid  the name is empty
com.example.wf:step..accepted    invalid  an empty segment
com.example.wf:step:accepted     invalid  a second ":"
com.-example.wf:step             invalid  a label starts with "-"
com.example-.wf:step             invalid  a label ends with "-"
com_example.wf:step              invalid  "_" in a label
message                          invalid  a protocol type (no ":")
```

### Versioning, payload and unknown application types

1. [TRZ-FAM-183] **A type name keeps its meaning.** An application MUST NOT change the
   meaning of an application type that it has used.
   [TRZ-FAM-184] An application MAY add optional payload members to its type.
   [TRZ-FAM-234] Any other change MUST take a new type name.
   [TRZ-FAM-235] The new name SHOULD be the base name of the old name with a
   version suffix (`TRZ-FAM-236`) whose version is a decimal integer of 2 or
   more: `com.example.wf:step.accepted.v2` is version 2 of
   `com.example.wf:step.accepted`.
2. [TRZ-FAM-186] **No format version for a type.** `schema_major` and `schema_minor` are
   the versions of the Trenza format (§19). A writer MUST NOT use them to
   version an application type, and a reader MUST NOT read them as the version
   of an application type.
3. [TRZ-FAM-187] **Payload.** The application defines the payload of each of its types.
   The format checks only the envelope and the coherence of `payload` with
   `content_type` (rule 10, PROTOCOL.md `TRZ-ENV-027`).
4. [TRZ-FAM-188] **Every kind.** An application type is allowed for every actor kind.
   When a standalone event carries `actor.kind`, rule 8 applies only to its
   protocol type (PROTOCOL.md `TRZ-ENV-023`), and it MUST NOT refuse an
   application type.
5. [TRZ-FAM-189] **A reader that does not know an application type** MUST still
   establish levels (a) and (b) of PROTOCOL.md `TRZ-ENV-054`: whether the event
   is well-formed and, when it carries `sig`, the result of its signature. It
   MUST NOT refuse the event because
   it does not know the type, MUST NOT interpret the payload, and MUST preserve
   the event unchanged when it stores or forwards it, so that a reader that
   knows the type later gets the original event and its signature still
   verifies. The reader can still use every envelope member: the actor, the
   time, the position and the correlation.
6. [TRZ-FAM-190] **An unknown protocol type** keeps rule `TRZ-FAM-004`. That rule does
   not apply to an application type.
7. [TRZ-FAM-191] **The `ext` key.** Application data that describes an event, and is not
   its body, goes under `ext`, keyed by the application's namespace:
   `"ext": {"com.example.wf": {…}}`. An application that defines application
   types SHOULD key its `ext` data by its `namespace`.
   [TRZ-FAM-192] A reader MUST NOT refuse an event because an `ext` key is not a
   namespace. `ext` stays in the signed core (PROTOCOL.md `TRZ-ENV-017`).
8. [TRZ-FAM-236] **Version suffix.** In an application type whose `name` has two
   or more segments, a last `segment` of the form `v` followed by one or more
   decimal digits is a **version suffix** (`version-suffix` below). A name of
   one segment, such as `com.example:v2`, has no suffix: its last segment is
   an ordinary segment. The type without its suffix and the `.` before it is
   the **base name** of the type. A type without a suffix is its own base name,
   and its version is 1. A type with a suffix has the version that the digits
   state.
9. [TRZ-FAM-237] **The suffix for a writer.** A writer of `schema_minor` 3 or
   later MUST write a version suffix only in the form `writer-suffix` below: a
   decimal integer of 2 or more, with no leading zero. An application type with
   another version suffix fails the writer verdict `version_suffix_invalid`
   ([`conformance.md`](conformance.md) "Writer verdicts"). A writer of
   `schema_minor` 2 keeps the rules of minor 2, which have no suffix rule.
10. [TRZ-FAM-238] **The suffix for a reader.** A reader MAY relate the
    versions of one base name.
    [TRZ-FAM-239] A reader MUST NOT refuse an event because of its version
    suffix. The reader grammar of `TRZ-FAM-181` does not change: every name
    that it accepts stays well-formed, `com.example.wf:step.accepted.v1` and
    `com.example:sensor.v02` included.

```abnf
version-suffix   = "v" 1*digit                           ; the last segment of a name of two or more segments
writer-suffix    = "v" ( %x32-39 *digit / "1" 1*digit )  ; 2 or more, no leading zero
digit            = %x30-39
```

A name such as `com.example:sensor.v2` that an application used before minor 3,
with another meaning, keeps its meaning (`TRZ-FAM-183`). The relation between
the versions of one base name is information for the reader. It does not
change the meaning of a type.

The examples below show the suffix rules. The last column is the writer
verdict of the version-suffix check for a writer of minor 3 or later.

```text
type                     base name                version  writer verdict at minor 3
com.example:sensor       com.example:sensor       1        pass
com.example:sensor.v2    com.example:sensor       2        pass
com.example:sensor.v10   com.example:sensor       10       pass
com.example:sensor.v1    com.example:sensor       1        fail, version_suffix_invalid
com.example:sensor.v0    com.example:sensor       0        fail, version_suffix_invalid
com.example:sensor.v02   com.example:sensor       2        fail, version_suffix_invalid
com.example:v2           com.example:v2           1        pass (one segment: no suffix)
com.example:sensor.v2x   com.example:sensor.v2x   1        pass (v2x is not a suffix)
```

### Format types and exchange-only types

[TRZ-FAM-193] Every v1 protocol type is either a **format type** or an
**exchange-only type**, as the table below states. An exchange-only type has a
meaning that only broker state gives. [TRZ-FAM-194] An event with an
exchange-only type fails the standalone rules of PROTOCOL.md §4.8
(`exchange_only_type`). So a standalone writer never writes one
(`TRZ-ENV-032`), and the inner event of a carrier never has one
(`TRZ-GEN-005`). [TRZ-FAM-195] A standalone reader MUST NOT refuse a full event of an
exchange-only type that it reads from a broker's log: the event can pass the
full-event rules, and the reader does not apply the exchange meaning of the type
(`TRZ-ENV-034`). [TRZ-FAM-196] A format type is valid in a standalone event. Its payload
schema and its required correlation members in this catalog apply unchanged.

| Class | Types | Why |
|---|---|---|
| [TRZ-FAM-197] Exchange-only | `stream.start`, `stream.end`, `stream.meta` | The stream registry (PROTOCOL.md §3.3). |
| [TRZ-FAM-198] Exchange-only | `presence`, `heartbeat` | The liveness of a connected principal. |
| [TRZ-FAM-199] Exchange-only | `ack` | The acknowledgement ladder (PROTOCOL.md §7). |
| [TRZ-FAM-200] Exchange-only | `identity.revision`, `protocol.revision`, `group.membership` | The key pins of enrolled principals, the capabilities of a broker, and delivery entitlement (PROTOCOL.md §17.2, §19, §6.2). |
| [TRZ-FAM-201] Exchange-only | `enrollment.pending`, `enrollment.decision`, `authority.attestation`, `principal.grants` | The enrollment control plane (PROTOCOL.md §17.2.1, §17.2.3). |
| [TRZ-FAM-202] Exchange-only | `external.fact`, `external.intent` | The bridge (PROTOCOL.md §5.1, §15.3). An application that writes standalone events uses its own application types. |
| [TRZ-FAM-209] Exchange-only | `standalone.event` | Carriage into a broker's log (Standalone family below). The inner event of a carrier is never a carrier: carriers do not nest. |
| [TRZ-FAM-203] Format | `message`, `reply`, `reaction` | Messaging. |
| [TRZ-FAM-204] Format | `status`, `progress`, `summary` | Status. |
| [TRZ-FAM-205] Format | `directive`, `question`, `answer`, `command` | Directives. |
| [TRZ-FAM-206] Format | `checkpoint`, `handoff` | Recovery. |
| [TRZ-FAM-207] Format | `tool.start`, `tool.result` | Tool lifecycle. |
| [TRZ-FAM-208] Format | `runtime.revision` | Metadata of an agent's runtime. |
| [TRZ-FAM-244] Format | `key.succession` | Key succession of a key-form author in one standalone stream (Key family below; PROTOCOL.md §4.8). A broker never evaluates its effect. |

The table classifies each v1 type exactly once. The fixture checker
(`tools/validate_fixtures.py`) compares it with the allowed-types-per-kind
table above.

## Messaging family

| Type | Payload (R/O) | Required correlation | Notes |
|------|---------------|----------------------|-------|
| `message` | [TRZ-FAM-033] body (R): text/markdown/json per `content_type` | — | <!-- not-a-requirement: description --> A human-readable or structured message. |
| `reply` | [TRZ-FAM-034] body (R) | [TRZ-FAM-035] `parent_id` (R) = the message replied to; inherits `conversation_id` | |
| `reaction` | [TRZ-FAM-036] `{ reaction: string }` (R) | [TRZ-FAM-037] `parent_id` (R) = the reacted event | [TRZ-FAM-176] `reaction` is a short token (emoji or name). |

## Presence & lifecycle family

| Type | Payload | Required | Notes |
|------|---------|----------|-------|
| `presence` | [TRZ-FAM-038] `{ state: "online"｜"idle"｜"offline" }` (R) | — | <!-- not-a-requirement: restates the field set --> `state` enum (`presence_invalid_state`). |
| `heartbeat` | [TRZ-FAM-039] `{ phase?: string, load?: number }` (O) | — | [TRZ-FAM-040] May have an empty body. |
| `stream.start` | [TRZ-FAM-041] `{ store_label: string, protocol_capabilities: [string] }` (R) | [TRZ-FAM-042] envelope `sig` (R) | [TRZ-FAM-043] Registers the stream (§3.3): `store_label` matches `[A-Za-z0-9._~-]{1,64}` (never a path; default `default`; `store_label_invalid`); `protocol_capabilities` is the §19 advertisement. [TRZ-FAM-044] **Always `producer_seq = 1`** of its epoch. [TRZ-FAM-045] The payload MUST NOT repeat envelope or context facts — `host_id`, `stream_epoch`, `harness`, `runner_id`, `start_time` are rejected (`stream_start_duplicate_envelope_field`). [TRZ-FAM-046] No secrets (§3.2). |
| `stream.end` | [TRZ-FAM-047] `{ reason?: string, retire?: boolean, stream_id?: ULID }` (R: an object, possibly empty) | [TRZ-FAM-048] envelope `sig` (R) | [TRZ-FAM-049] `retire: true` releases the registry key and makes the `stream_id` reservation **final** (§3.3). [TRZ-FAM-050] `stream_id` is named only in an authority-issued retirement of another stream (§17.2). |
| `stream.meta` | [TRZ-FAM-051] the static-metadata subset being revised: `{ protocol_capabilities?: [string], account_alias?: string }` (R: at least one) | — | [TRZ-FAM-052] Update to registered metadata; MUST NOT include credentials. |

## Status family

| Type | Payload | Notes |
|------|---------|-------|
| `status` | [TRZ-FAM-053] `{ text: string }` (R) | |
| `progress` | [TRZ-FAM-054] `{ fraction?: number in [0,1], text?: string }` (R: at least one) | <!-- not-a-requirement: restates the field set --> `fraction` bounded 0..1. |
| `summary` | [TRZ-FAM-055] `{ text: string }` (R) | |

## Directives family

| Type | Payload | Required correlation | Notes |
|------|---------|----------------------|-------|
| `directive` | [TRZ-FAM-056] `{ text: string, command?: string }` (R) | [TRZ-FAM-057] `correlation_id` groups the exchange | [TRZ-FAM-058] `retention_class` SHOULD be `directive` (§13.1). <!-- not-a-requirement: describes the delegation rules of §3.1 --> A service that relays a directive from a person is the `actor`, and `on_behalf_of` names the person (§3.1, §15.2). |
| `question` | [TRZ-FAM-059] `{ text: string, options?: [string] }` (R) | [TRZ-FAM-060] `correlation_id` | <!-- not-a-requirement: description --> Expects an `answer`. |
| `answer` | [TRZ-FAM-061] `{ text?: string, selected?: string }` (R: one) | [TRZ-FAM-062] `causation_id` (R) = the `question` event_id | [TRZ-FAM-063] `selected` MUST be one of the question's `options` when present. |
| `command` | [TRZ-FAM-064] `{ name: string, args?: object }` (R) | — | |

## Acknowledgements family

| Type | Payload | Required | Notes |
|------|---------|----------|-------|
| `ack` | [TRZ-FAM-065] `{ acked_event_id: ULID, state: <ladder state>, detail?: string, recipient?: { principal: ULID, host_id?: ULID } }` (R) | [TRZ-FAM-066] `causation_id` SHOULD = `acked_event_id` | [TRZ-FAM-067] `state` ∈ `{queued_client, persisted_local, replicated_upstream, delivered, processed, completed}` (§7). [TRZ-FAM-068] **`recipient`** (`schema_minor` ≥ 1, §19) names the one recipient a `delivered` / `processed` receipt concerns: a **closed** object, `principal` REQUIRED (the recipient's `actor.id`, a ULID), `host_id` optional (a host ULID), present exactly when the acknowledged event's delivery key includes the host (a `host`-scoped event, a `direct` event to a `stream` target; [REFERENCE.md §6.5](reference/REFERENCE.md)) and absent for the principal-wide default. [TRZ-FAM-069] It is valid only on `delivered` and `processed`; [TRZ-FAM-070] a broker producing a receipt at `schema_minor ≥ 1` MUST include it for a `group` or `host` broadcast or a host-keyed delivery ([PROTOCOL.md §6.2](protocol/PROTOCOL.md)) and MAY otherwise; a legacy `schema_minor 0` receipt without it stays valid. [TRZ-FAM-071] An `ack` carrying it MUST set `schema_minor ≥ 1`. [TRZ-FAM-072] A v1.0 consumer ignores it; a receipt without it is unattributed (it concerns the event's one recipient if there is only one, and covers none of several). |

## Recovery family

| Type | Payload | Notes |
|------|---------|-------|
| `checkpoint` | [TRZ-FAM-073] `{ name: string, value_ref?: string }` (R) | <!-- not-a-requirement: description --> Recovery checkpoint pointer. |
| `handoff` | [TRZ-FAM-074] `{ summary: string, pointer?: string }` (R) | <!-- not-a-requirement: description --> Recovery-handoff (§15.2 recovery-handoff mapping). |

## Tool lifecycle family (`agent` and `service` producers)

| Type | Payload | Required correlation | Notes |
|------|---------|----------------------|-------|
| `tool.start` | [TRZ-FAM-075] `{ tool: string, args_ref?: string }` (R) | [TRZ-FAM-076] `correlation_id` groups with the result | |
| `tool.result` | [TRZ-FAM-077] body or `attachment` (R) | [TRZ-FAM-078] `causation_id` (R) = the `tool.start` | [TRZ-FAM-079] Large results MUST use `attachment` (§11). |

## Metadata family

| Type | Payload | Required | Notes |
|------|---------|----------|-------|
| `runtime.revision` | [TRZ-FAM-080] `{ revision_id: ULID, vendor: string, model: string, runtime?: string }` (R) | — | [TRZ-FAM-081] **`agent` producers only.** [TRZ-FAM-082] Sets the effective `context.runtime_revision` for later events (§4.4). |
| `identity.revision` | [TRZ-FAM-083] **Two closed forms**, exactly one per event (R): the **rotation** `{ actor_id: ULID, key_epoch: int, authority: "self"｜"enrollment", new_key: KeyRecord }` (`{alg, key_id, public_key}`, §17.2.4, with a content-derived `key_id`) or the **revocation** `{ actor_id: ULID, key_epoch: int, authority: "self"｜"enrollment", revoked: true, retire: boolean }` — [TRZ-FAM-084] `retire` is **required** on a revocation and forbidden on a rotation (`revocation_form_invalid`); [TRZ-FAM-085] `retire: true` is valid only with `authority: "enrollment"` (`retire_not_authorized`); [TRZ-FAM-086] a payload whose key set is not exactly one of the forms (an unknown member, `revoked: false`, a stray flag, an absent member other than `retire`) is `identity_revision_form_invalid`. + envelope `sig` (R). [TRZ-FAM-087] **Root rotation only** (the subject is the domain authority principal, `authority: "self"`, `new_key` present): the payload is the portable root-rotation artifact and additionally carries `grace_until: RFC 3339` and an inner `sig` by the **current** root over the JCS form of the other members, so it can be carried verbatim in a challenge's `root_chain` (§17.2.3); `grace_until` or an inner `sig` on any other revision — or on a subject that is not the domain authority principal — is malformed (`root_rotation_form_invalid`, before the other form codes). | — | [TRZ-FAM-088] **Exactly one operation** — a revision that carries neither or both of `new_key`/`revoked` is rejected (`identity_revision_form_invalid`). [TRZ-FAM-089] **MUST carry a `sig`** (§4.7). [TRZ-FAM-090] The `authority` field is only a *claim*; it is authoritative only when `sig` verifies against the key the claim implies — [TRZ-FAM-091] `authority: "self"` MUST be signed by the key pinned for the subject at **`key_epoch − 1`** (the predecessor: the current pin for the next revision, §17.2) on its own stream; [TRZ-FAM-092] `authority: "enrollment"` is published by an **authority-holding principal as itself** — the domain authority principal or a broker principal with an effective attestation **of the subject's home domain**, each on its **own** stream, signed by its **own** pin, subject in the payload (§17.2, §17.2.3). [TRZ-FAM-093] A **genesis** (`key_epoch: 1`, `authority: "enrollment"`) has one route only: the broker that committed the enrollment, on its own stream — a genesis published by any other principal is `authority_invalid`; [TRZ-FAM-094] a revision whose subject is a broker principal, or a revocation whose subject is the root, is `authority_invalid` from any publisher (the authority partition). [TRZ-FAM-095] A revision with no `sig`, or whose `sig` does not match the claimed authority, is rejected. [TRZ-FAM-096] **Dense `key_epoch`** against the pinned epoch `p`: `p + 1` accepted, `= p` `identity_conflict`, `< p` `identity_revision_stale_epoch`, `> p + 1` `identity_epoch_gap` (§17.2); [TRZ-FAM-097] a revision for a `retired` subject is `actor_retired`; [TRZ-FAM-098] a rotation whose `new_key` any pin history holds is `key_already_enrolled` (a key belongs to one principal for all time). |
| `protocol.revision` | [TRZ-FAM-099] `{ supported_majors: [int], supported_minors: [int], features?: [string], supported_algs?: ["ed25519"｜"es256"] }` (R) | — | <!-- not-a-requirement: description --> Capability negotiation (§19); [TRZ-FAM-100] `supported_algs` always includes `ed25519` when present (§17.2.4). |

## Membership family

| Type | Payload | Required | Notes |
|------|---------|----------|-------|
| `group.membership` | [TRZ-FAM-101] `{ group: string, actor_id: ULID, op: "join"｜"leave" }` (R) | [TRZ-FAM-102] envelope `sig` (R) | [TRZ-FAM-103] Issued by the group owner or an enrollment authority. [TRZ-FAM-104] Fixes delivery entitlement for `group` events at their `origin_seq` (§6.2): a recipient is entitled iff its membership held at that sequence. |

## Authority family (PROTOCOL.md §5, §17.2.1, §17.2.3)

The enrollment control plane. [TRZ-FAM-105] Every type is **always signed** (rule 9) by its
publishing principal's own pinned key (the ordinary Phase A rule), and the
publisher MUST hold authority over the payload's subject — it is the domain
authority principal, or a **broker principal** (`actor.id = broker_id`) whose
pin is the `broker_key` of its **effective** `authority.attestation` at
`broker_time` — the newest activated, non-revoked one, which supersedes every
older one for good — and that attestation is unexpired (§17.2.3); no other
principal has authority in v1 — else `authority_invalid` (Phase A); a
signature by a superseded or not-yet-active broker key is `sig_invalid`. A
conformance fixture states the attestation state it is judged under. [TRZ-FAM-106] Every signature container's `key_id` MUST equal the signing
`KeyRecord`'s content-derived `key_id` (`key_id_mismatch`), inner artifact
signatures included.
[TRZ-FAM-107] `KeyRecord` is `{ alg: "ed25519"｜"es256", key_id: string, public_key: string }`
with `key_id = base64url(SHA-256(JCS({alg, public_key})))` unpadded
(`key_id_mismatch` otherwise) and `public_key` in the closed profile of §17.2.4.

| Type | Payload | Required | Notes |
|------|---------|----------|-------|
| `enrollment.pending` | [TRZ-FAM-108] `{ enrollment_id: ULID, actor_kind: "agent"｜"human"｜"service"｜"device", key: KeyRecord, host?: { id: ULID }｜{ new: string }, requested_at: RFC 3339, expires_at: RFC 3339 }` (R) | [TRZ-FAM-109] envelope `sig` (R) | [TRZ-FAM-110] Published by the **enrolling broker principal on its own stream** (`actor.id = broker_id`, signed with its pinned, attested key — §17.2.3) when a proof is retained pending approval or a host proposal (§17.2.1); surfaces the candidate to operators. |
| `enrollment.decision` | [TRZ-FAM-111] `{ enrollment_id: ULID, decision: "approve"｜"reject", host_id?: ULID, delegation?: ["human"｜"service"｜"device"], reason?: string }` (R) | [TRZ-FAM-112] envelope `sig` (R) | [TRZ-FAM-113] Issued only by an enrollment-authority principal; [TRZ-FAM-114] `host_id` selects or overrides the proposed host binding (absent → the proposed one); [TRZ-FAM-115] `delegation` is the grant copied into the pin — a **set**: a repeated kind, or a kind outside the three, is malformed (`delegation_kind_invalid`). [TRZ-FAM-116] A `reject` carries no `host_id`. |
| `authority.attestation` | [TRZ-FAM-117] the **portable attestation artifact** — **exactly one of** `{ broker_id: ULID, broker_key: KeyRecord, domain: string, not_before: RFC 3339, valid_until: RFC 3339, sig }` (attest) or `{ broker_id: ULID, revoked: true, sig }` (revoke) (R), where the inner `sig` is the domain authority key's signature over the JCS form of the other payload members | [TRZ-FAM-118] envelope `sig` (R) | [TRZ-FAM-119] On the authority principal's stream; durable and federating; a challenge carries the **payload verbatim** and it verifies unchanged against the anchor (§17.2.1, §17.2.3). [TRZ-FAM-120] Both or neither form (a member of the form is absent, or `revoked` is not `true`) → `attestation_form_invalid`; [TRZ-FAM-121] an inner `sig` that does not verify against the pinned authority key → `authority_invalid`. [TRZ-FAM-122] An attesting form whose `broker_key` any pin history the domain holds already binds — ordinary, broker or root, applied remote copies included — is `key_already_enrolled` (§17.2: a key belongs to one principal for all time). |
| `principal.grants` | [TRZ-FAM-123] `{ actor_id: ULID, delegation: ["human"｜"service"｜"device"] }` (R) | [TRZ-FAM-124] envelope `sig` (R) | [TRZ-FAM-125] Replaces the principal's delegation grant (§3.1); [TRZ-FAM-126] a **set** (a repeated kind, or a kind outside the three, is `delegation_kind_invalid`); [TRZ-FAM-127] an empty array removes all grants. |

## External family (`service` producers only; PROTOCOL.md §5.1, §15.3)

`external.fact` and `external.intent` are the bridge family: discrete external
events (a webhook, a button pushed, a server that crashed) admitted by a bridge
or hub. [TRZ-FAM-128] Their payload **is** a CloudEvents 1.0.2 structured JSON envelope in
the bounded profile of §15.3, stored verbatim after normalization; the envelope
fields the bridge lifts from it are **derived projections** that MUST agree
with it.

| Type | Payload | Required envelope | Notes |
|------|---------|-------------------|-------|
| `external.fact` | [TRZ-FAM-129] the stored CloudEvent (R, schema below) | [TRZ-FAM-130] `content_type: application/cloudevents+json`; `on_behalf_of` (R, `kind ≠ agent`); `context.source_policy`, `context.time_source`, `context.external_type` (R); `context.data_content_type` (iff the payload has `datacontenttype`); `retention_class` absent or `default` | <!-- not-a-requirement: description --> Something happened. [TRZ-FAM-178] `delivered` suffices. |
| `external.intent` | [TRZ-FAM-131] the stored CloudEvent (R) | [TRZ-FAM-132] as above, plus `retention_class: directive` (R) | <!-- not-a-requirement: description --> Someone wants something to happen. [TRZ-FAM-133] Retained until resolved; a `delivered`-but-never-`processed` intent stays visible as a lost trigger. |

**Envelope rules specific to `external.*`** (each a permanent Phase B
rejection, §9):

- [TRZ-FAM-134] `subject`, when present, is the payload's `subject`; `producer_time` is the
  payload's `time` rendered in UTC; `on_behalf_of.id` is the payload's `source`
  (v1 has no `on_behalf_of` template) — see **lift consistency** below.
- [TRZ-FAM-135] `correlation_id`, `causation_id`, `parent_id`, and `conversation_id` are
  absent (`external_correlation_forbidden`): nothing inside Trenza caused an
  external event. The rule has **no exception**. The replacement that an
  operator releases from quarantine is an ordinary external event under every
  rule here: no correlation field, and the held event's `producer_time`,
  payload and lifted fields verbatim, so the lift rows below hold unchanged. Its
  link to the held event is the bridge's retained disposition row
  (`released_as`, REFERENCE.md §8.3), never an envelope field.
- [TRZ-FAM-136] `attachment` and `ext` are absent (`external_attachment_forbidden`,
  `external_ext_forbidden`): an external event is always inline and the bridge
  never copies CloudEvents attributes into `ext`.
- [TRZ-FAM-137] `routing` is the bridge policy's; it is never derived from the payload
  (§6.1).

### The stored CloudEvent (payload schema)

[TRZ-FAM-138] The payload MUST be a JSON object satisfying the structured-mode rules of
§15.3 **after** normalization — so a stored payload never carries a `null`
optional attribute or a relative `source`. [TRZ-FAM-139] It lies in the **closed JSON
domain** of §4.2 (I-JSON narrowed: no lone surrogate, no duplicate member
name, every number exactly a binary64 — integers with |n| ≤ 2⁵³). [TRZ-FAM-140] A rule below
marked *(SHOULD)* is a SHOULD of the bridge profile: a bridge need
not enforce it, and no conformance fixture depends on it; the reference
validator enforces it anyway:

| Member | Req | Rule | Reject reason |
|---|---|---|---|
| [TRZ-FAM-141] `specversion` | R | the string `"1.0"` | `unsupported_specversion` |
| [TRZ-FAM-142] `id` | R | non-empty string; no C0 control or DEL in any attribute name or string value except inside `data` (§15.3 rule 2) | `malformed_cloudevent` |
| [TRZ-FAM-143] `source` | R | an **absolute, hierarchical** URI in the closed profile of rule 2 (`scheme://authority/path[?query]`, no fragment), as received; a relative reference is `source_unresolvable` at ingress (§15.3) | `malformed_cloudevent` |
| [TRZ-FAM-144] `type` | R | non-empty string | `malformed_cloudevent` |
| [TRZ-FAM-145] `subject` | O | non-empty string; never `null` | `malformed_cloudevent` |
| [TRZ-FAM-146] `time` | O | RFC 3339 `date-time` string (case-insensitive `T`/`Z`, any number of fractional digits); never `null`. *(SHOULD)* no leap second, no `-00:00` unknown offset, UTC year within `0001`–`9999` after offset normalization | `time_malformed` |
| [TRZ-FAM-147] `datacontenttype` | O | non-empty string; never `null`. *(SHOULD)* an RFC 7231 §3.1.1.1 media type: `type "/" subtype *( OWS ";" OWS parameter )`, token / quoted-string parameter values, no empty or trailing parameter | `malformed_cloudevent` |
| [TRZ-FAM-148] `dataschema` | O | non-empty string; never `null`. *(SHOULD)* an absolute URI in the rule-2 profile **with an optional fragment** (CloudEvents types it `URI`); a relative reference is malformed | `malformed_cloudevent` |
| [TRZ-FAM-149] extension attributes | O | stored verbatim, never interpreted or lifted; never `null`. *(SHOULD)* name `[a-z0-9]+`; value a JSON string, a JSON boolean, or a JSON integer in the CloudEvents `Integer` range (−2³¹ … 2³¹−1), never a non-integral or out-of-range number, an object, or an array | `malformed_cloudevent` |
| [TRZ-FAM-150] `data` | O | any JSON value (`null` included); at most one of `data` / `data_base64` | `malformed_cloudevent` |
| [TRZ-FAM-151] `data_base64` | O | a string of valid standard base64 (RFC 4648 §4, padded) | `malformed_cloudevent` |

### Lift consistency (`lift_inconsistent`)

[TRZ-FAM-152] A validator MUST check, on every `external.*` event:

<!-- not-a-requirement: points at PROTOCOL.md §9 -->
(A row does not apply when one of its members is not valid by its own rule: that rule
gives the code, PROTOCOL.md §9.)

| Envelope | MUST equal |
|---|---|
| [TRZ-FAM-153] `subject` | the payload's `subject`, or both absent |
| [TRZ-FAM-154] `context.external_type` | the payload's `type` |
| [TRZ-FAM-155] `context.data_content_type` | the payload's `datacontenttype`; present iff it is present. When only the payload has the member, the refusal is `missing_bridge_context_field` (`TRZ-FAM-165`) |
| [TRZ-FAM-156] `context.time_source` | `source` iff the payload carries `time`, else `bridge` |
| [TRZ-FAM-157] `producer_time` | when `time_source = source`: the same instant as the payload's `time`, rendered in UTC (`Z`), fractional digits preserved |
| [TRZ-FAM-158] `retention_class` | `directive` iff `type = external.intent`; absent or `default` for `external.fact` |
| [TRZ-FAM-159] `content_type` | `application/cloudevents+json` |
| [TRZ-FAM-160] `on_behalf_of` | present, `kind ∈ {service, device, human}`; `id` = the payload's `source` |

### Bridge-only `context` fields

| Field | Type | Rule |
|---|---|---|
| [TRZ-FAM-161] `source_policy` | string | the policy's name, `[A-Za-z0-9._~-]{1,64}` |
| [TRZ-FAM-162] `time_source` | enum | `source` ｜ `bridge` |
| [TRZ-FAM-163] `external_type` | string | the CloudEvents `type`, verbatim |
| [TRZ-FAM-164] `data_content_type` | string | the CloudEvents `datacontenttype`, verbatim |

[TRZ-FAM-165] All four are REQUIRED on `external.*` (the last iff `datacontenttype` is
present; `missing_bridge_context_field`) and are rejected on every other type, for
every `actor.kind` (`bridge_field_on_non_external`, not `unknown_context_field`).

### The retry-identity projection (bridge-internal, fixture-visible)

[TRZ-FAM-166] `admitted_digest = "sha256:" + hex(SHA-256(JCS(retry_identity)))` where

```
retry_identity = {
  payload,          // the stored CloudEvent, verbatim
  type,             // external.fact | external.intent
  subject,          // omitted when absent
  on_behalf_of,
  routing,
  retention_class,  // omitted when absent
  context: { external_type, data_content_type }   // present members only
}
```

[TRZ-FAM-167] `producer_time`, `time_source`, `host_id`, `service`, `source_policy`,
`event_id`, the stream fields, and `sig` are excluded on purpose (§15.3).
[TRZ-FAM-168] JCS is RFC 8785 (ES6 number serialization, UTF-16 member order), the wire
canonical form of §4.2, over a document in the closed JSON domain (§15.3
rule 0, a MUST at the bridge), so equal values digest equally. [TRZ-FAM-169] When a
mapping row for the `(source, id)` of an arrival exists after the expiry step of the
transaction (§15.3), equal digests are an exact retry, and unequal digests are
`source_id_conflict`. For the members of one batch, the equivalence classes of §15.3
apply.

### The ingress result (`application/vnd.trenza.ingress-result+json`)

[TRZ-FAM-170] A response body takes one of three shapes:

```
single  2xx : { "event_id": "<ULID>", "status": "admitted" | "replayed", "queued_at": "<RFC 3339 UTC>" }
batch   2xx : { "count": N, "results": [ { "index": i, "status": "admitted" | "replayed" | "coalesced", "event_id": "<ULID>" }, … ] }
error   4xx/5xx : { "error": "<code>", "members": [ { "index": i, "error": "<code>" }, … ]? }
```

[TRZ-FAM-171] `results` has exactly one entry per member in input order; [TRZ-FAM-172] `members` is
present exactly when a batch error is attributable to individual members
(prevalidation, `source_id_conflict`) and then names every offending member —
absent on a single-event error and on a whole-request refusal. [TRZ-FAM-173] Every object
is **closed** (a result entry is exactly `{index, status, event_id}`, a
`members` entry exactly `{index, error}`) and `count` / `index` are JSON
integers — a JSON boolean is not one. [TRZ-FAM-174] The top-level `error` of a batch is
the **lowest-index** offender's code (a SHOULD, §15.3: a bridge MUST return an
applicable code from the table; within a member the first failing rule in
§15.3 order; across members, input order). [TRZ-FAM-175] The HTTP status and
the closed code set are the table in §15.3 (`unauthenticated` 401,
`unsupported_content_mode` 415, `malformed_cloudevent` / `unsupported_specversion` /
`source_unresolvable` / `time_malformed` 400, `source_unauthorized` 403,
`source_id_conflict` 409, `too_large` 413, `outbox_full` 503 — the only
transient refusal).

### Native → CloudEvents projection (deferred to v1.x)

v1 emits only `external.*` events to a CloudEvents consumer, as their stored
payload verbatim (§15.3). The lossy native → CloudEvents projection, the
*attachment reference object* it needs, and the `egress_incoherent` refusal are
deferred to v1.x (PROTOCOL.md §20.1).
The fixtures are in `conformance/deferred/`.

## Standalone family (PROTOCOL.md §4.8, §5, §19)

`standalone.event` is the **carrier**. A carrier is a full event whose payload
is one standalone event (PROTOCOL.md §4.8), the **inner event**. The carrier is
the only way a standalone event enters the exchange layer (PROTOCOL.md
`TRZ-GEN-005`). The type is exchange-only (rule `TRZ-FAM-209`).

| Type | Payload | Required envelope | Notes |
|------|---------|-------------------|-------|
| `standalone.event` | [TRZ-FAM-211] the inner event: one standalone event, verbatim, as a JSON object (R) | [TRZ-FAM-212] `content_type: application/json`; `schema_minor` ≥ 2 | <!-- not-a-requirement: description --> Carries one standalone event into the exchange layer, for an enrolled principal of every kind (`TRZ-FAM-210`); the carrier and the author can be one principal or two. |

**Carrier rules.**

1. [TRZ-FAM-213] **A full event.** A carrier MUST satisfy PROTOCOL.md §4.3 and §9 and
   every rule of this catalog that applies to a full event. Its `event_id`,
   `actor`, `stream_id`, sequence, `routing` and `context` are its own.
   Admission, delivery, the acknowledgement ladder, retention, query and
   federation treat a carrier like every other event.
2. [TRZ-FAM-214] **Payload.** A carrier MUST carry its inner event inline as `payload`,
   and the payload MUST be a JSON object. Its `content_type` MUST be exactly
   `application/json`. A carrier with an `attachment`, with no body, with
   another `content_type`, or with a payload that is not a JSON object is
   malformed (`carrier_payload_invalid`).
3. [TRZ-FAM-215] **One inner event.** A carrier MUST carry exactly one inner event. The
   inline limit of PROTOCOL.md §11.1 applies to the whole carrier
   (PROTOCOL.md `TRZ-ENV-010`). This version defines no batch carrier and no
   attachment carrier.
4. [TRZ-FAM-216] **Minor version.** A carrier MUST set `schema_minor` to `2` or more
   (`carrier_requires_minor`). The carrier is a `schema_minor` 2 addition
   (PROTOCOL.md §19, `TRZ-VER-004`).
5. [TRZ-FAM-217] **Verbatim and authoritative.** The payload is the inner event verbatim,
   and it is the authoritative copy of the inner event. In this version the
   carrier lifts no member of the inner event into its envelope: a broker MUST
   NOT require a member of the carrier to agree with the inner event, and a
   reader MUST NOT read a member of the carrier as a member of the inner event.
   A broker never modifies the payload (PROTOCOL.md `TRZ-ENV-019`), so the
   signature of the inner event verifies after carriage (`TRZ-ENV-039`).
6. [TRZ-FAM-218] **Carrier and author.** The carrier's `actor` is accountable for
   carrying the inner event, not for authoring it. The inner `actor` is the
   author. A reader MUST NOT take the carrier's `actor` as the author of the
   inner event. The carrier's `sig` attests carriage, not authorship
   (PROTOCOL.md `TRZ-ENV-040`).
7. [TRZ-FAM-219] **No interpretation.** A broker MUST NOT interpret an inner event. An
   inner event has no exchange-layer effect: its `type`, `actor`, `routing`,
   `stream_id` and sequence register nothing, deliver nothing, acknowledge
   nothing and change no pin. The broker sequences, delivers and retains the
   carrier by the carrier's own members.
8. [TRZ-FAM-220] **Identity under carriage.** The inner `event_id` is the identity of the
   standalone event. The carrier's `event_id` is the identity of one carriage.
   Two carriages of one standalone event are two exchange events: a broker MUST
   NOT refuse or deduplicate a carrier because another carrier holds the same
   inner event. A reader that wants each standalone event once deduplicates by
   the inner `event_id`. Two inner events with one `event_id` and different
   signed cores are a conflict (PROTOCOL.md `TRZ-ENV-057`).
9. [TRZ-FAM-221] **Wire bindings.** Every wire binding (PROTOCOL.md §22,
   [`HTTP-BINDING.md`](protocol/HTTP-BINDING.md)) MUST carry a carrier
   unchanged, like every other full event. Submission (X2) takes a carrier, and
   delivery (X5), resumption (X7) and query (X8) return it. A refusal of a
   carrier carries its code from this section like every other code of this
   catalog (PROTOCOL.md `TRZ-BIND-007`). The carrier adds no exchange, no
   binding member and no binding refusal code.

### Phase B checks of the inner event

[TRZ-FAM-222] A broker MUST check every carrier in Phase B (PROTOCOL.md §9) with the
checks of the table below, in the order of the table, and MUST refuse the
carrier with the code of the first check that fails. [TRZ-FAM-223] Each refusal of the
table MUST be a permanent Phase B rejection: it records a rejected tombstone
and consumes the carrier's sequence number (PROTOCOL.md §9). The checks need
nothing but the carrier: no registry, no pinned key and no enrollment record.

| Order | Check | Refusal code |
|---|---|---|
| [TRZ-FAM-224] 1 | The carrier sets `schema_minor` to `2` or more (rule 4). | `carrier_requires_minor` |
| [TRZ-FAM-225] 2 | The carrier meets the payload rule (rule 2). | `carrier_payload_invalid` |
| [TRZ-FAM-226] 3 | The inner event carries no broker or receiver annotation: no `origin_broker_id`, `origin_domain`, `fed_path`, `origin_seq`, `recv_seq`, `broker_time`, `core_digest` or `broker_sig` (PROTOCOL.md `TRZ-ENV-031`). | `inner_event_annotated` |
| [TRZ-FAM-227] 4 | The inner `type` is not an exchange-only type (`TRZ-FAM-193`). `standalone.event` is exchange-only, so a carrier never carries a carrier. | `inner_event_exchange_only` |
| [TRZ-FAM-228] 5 | The inner event passes the standalone rules (PROTOCOL.md §4.8, `TRZ-ENV-032`), including the agreement of `sig.alg` and `sig.key_id` with a key-form `actor.id` (`TRZ-ENV-042`). | `inner_event_malformed` |
| [TRZ-FAM-233] 6 | When the inner event carries `sig` and its `actor.id` is a key-form id (PROTOCOL.md `TRZ-ENV-041`), the broker verifies the `sig.alg` of that signature (`es256` is optional, PROTOCOL.md §17.2.4). | `inner_alg_unsupported` |
| [TRZ-FAM-229] 7 | When the inner event carries `sig` and its `actor.id` is a key-form id (PROTOCOL.md `TRZ-ENV-041`), that signature verifies with the public key of the id over the inner event's signed core (`TRZ-ENV-038`). | `inner_sig_invalid` |

- [TRZ-FAM-249] **An unsupported minor.** When row 1 passes and the broker does
  not support the `schema_minor` of the carrier, the broker MUST refuse the carrier
  with `carrier_minor_unsupported`, before it applies rows 2 to 7. This refusal is
  a permanent Phase B rejection, like the refusals of the table: the client cannot
  change a committed carrier, and its stream continues at the next position. A
  broker that supports no carrier refuses the type itself
  (`type_not_allowed_for_kind`, `TRZ-FAM-012`).

The checks of rows 6 and 7 are content checks of the payload. They use the
public key that the inner `actor.id` embeds. They are not the pinned-key
signature checks of Phase A (PROTOCOL.md §9): a signature or an `alg` of the
carrier itself stays a Phase A check (`sig_missing`, `sig_invalid`,
`alg_unsupported`). The codes `inner_alg_unsupported` and `inner_sig_invalid`
are distinct from those Phase A codes. So an unsupported `alg` of the carrier's
own `sig` is a Phase A refusal: the HTTP binding answers `403`, and nothing is
recorded and no sequence number is consumed. An unsupported `alg` of the inner
signature is a permanent Phase B refusal: the HTTP binding answers `422`
(HTTP-BINDING.md `TRZ-HTTP-031`), and the broker records a rejected tombstone
and consumes the carrier's sequence number.

- [TRZ-FAM-230] A broker that does not verify the `alg` of an inner key-form signature
  MUST refuse the carrier at row 6 (`inner_alg_unsupported`). It MUST NOT
  admit the carrier with an unchecked inner signature, and MUST NOT refuse it
  with the Phase A code `alg_unsupported`.
- [TRZ-FAM-231] When the inner `actor.id` is a ULID, the broker MUST NOT refuse the
  carrier because of the inner `sig`: a check would need a pinned key, which is
  broker state. A reader establishes the result of that signature
  (PROTOCOL.md `TRZ-ENV-054`, level (b)).
- [TRZ-FAM-232] A broker MUST NOT check the inner event beyond the table and rule
  `TRZ-FAM-230`. The standalone rules of row 5 already decide the inner `type`:
  it can be an application type (`TRZ-FAM-180`), and the allowed-types-per-kind
  table applies to it only when the inner event carries `actor.kind`
  (PROTOCOL.md `TRZ-ENV-023`).
- [TRZ-FAM-247] **The catalog of row 5.** Row 5 MUST apply the standalone
  rules of the catalog of the minor in the carrier's own `schema_minor` field
  (rule 4, `TRZ-FAM-216`), never the catalog of the inner event's
  `schema_minor` and never the catalog of the minors that the broker
  advertises (PROTOCOL.md §19). In a carrier at `schema_minor` 3 or later,
  those rules include the payload schema of `key.succession`
  (`TRZ-FAM-240`–`TRZ-FAM-243`). In a carrier at `schema_minor` 2, they do
  not: the inner `key.succession` is an unknown protocol type that the broker
  preserves (`TRZ-FAM-004`). This statement limits `TRZ-FAM-228`, which keeps
  its statement and its identifier. The order of the rows and their refusal
  codes do not change.

**The carriage table.** The answers below are those of a broker that supports
minors 2 and 3, for an inner `key.succession` event, when rows 1–4 pass. They
differ only where the payload schema is broken, as for any type that a minor
adds to the catalog. Worked pair: the same signed inner bytes, with a broken
payload, a valid signature and no inner `schema_minor`, are `accept` in a
carrier at `schema_minor` 2 and `inner_event_malformed` (row 5) in a carrier
at `schema_minor` 3.

```text
inner key.succession event                                  carrier at minor 2           carrier at minor 3
payload schema met; key-form actor; supported alg; valid    accept                       accept
payload schema met; unsigned, or a ULID actor              accept                       accept
payload schema met; sig.alg es256, not supported            inner_alg_unsupported (6)    inner_alg_unsupported (6)
payload schema met; supported alg; signature invalid        inner_sig_invalid (7)        inner_sig_invalid (7)
payload schema broken; supported alg; signature valid       accept                       inner_event_malformed (5)
payload schema broken; supported alg; signature invalid     inner_sig_invalid (7)        inner_event_malformed (5)
payload schema broken; unsupported alg                      inner_alg_unsupported (6)    inner_event_malformed (5)
```

Each line assumes that every check that it does not name passes. A position
(`stream_id` and `producer_seq`) is part of the signed core
(PROTOCOL.md `TRZ-ENV-038`), so an unpositioned event and a positioned event
carry different signatures. An inner event without a position gets the same
answer as a positioned event with the same payload, the same `sig.alg`
support and the same signature result over its own signed core: a position
takes no part in the Phase B checks other than as part of that core. So an
unpositioned inner event with a key-form signature still meets rows 6 and 7,
for example `inner_alg_unsupported` (row 6) at both carrier minors when it is
signed with `es256` and the broker does not support it.

## Key family (PROTOCOL.md §4.8, §5, §19)

`key.succession` lets a key-form author continue one standalone stream under
a new key (PROTOCOL.md §4.8, "Key succession"). It is a format type
(`TRZ-FAM-244`) and a `schema_minor` 3 addition (PROTOCOL.md §19).

| Type | Payload | Notes |
|------|---------|-------|
| `key.succession` | [TRZ-FAM-240] `{ from: key-form id, to?: key-form id, next_key_id?: key_id }` (R): a closed object with at least one of `to` and `next_key_id` | [TRZ-FAM-241] `from` and `to` follow the key-form grammar of PROTOCOL.md `TRZ-ENV-041`, and `next_key_id` follows the grammar of a content-derived `key_id` (PROTOCOL.md §17.2.4). [TRZ-FAM-242] `content_type` is `application/json`. [TRZ-FAM-243] The payload schema is the only well-formedness rule of the type: every other condition of PROTOCOL.md §4.8 ("Key succession") decides only whether a well-formed succession takes effect, and an event that fails such a condition stays well-formed. <!-- not-a-requirement: description --> `from` is the author that is succeeded, `to` is the successor, and `next_key_id` commits to the next successor without revealing its key. |

**Exchange rules.**

1. [TRZ-FAM-250] **Direct submission.** A broker MUST judge a directly
   submitted full event of type `key.succession` by the catalog of the highest
   `schema_minor` that the broker supports and that is not higher than the
   event's own `schema_minor` (PROTOCOL.md §5, §19). Such a minor always exists,
   because each broker supports minor 0 and has no gap in its minors
   (HTTP-BINDING.md `TRZ-HTTP-139`). For a minor that the broker
   supports, this is the event's own minor. In a catalog of minor 3 or
   later, the type is allowed for every kind (`TRZ-FAM-245`), the broker
   checks its payload schema, and the event has no exchange meaning: it has a
   ULID `actor.id`, so it never takes effect (PROTOCOL.md `TRZ-ENV-034`,
   `TRZ-ENV-108`). In a catalog of minor 2 or lower, the type is outside the
   allowed-types-per-kind table, and the broker refuses the event with
   `type_not_allowed_for_kind` (rule 8, `TRZ-FAM-012`). For example, a broker that
   supports minors 0 to 2 refuses the type in an event at `schema_minor` 3, and it
   does not look at the payload. A broker that supports minors 0 to 3 judges the
   type in an event at `schema_minor` 4 by the catalog of minor 3.
2. [TRZ-FAM-248] **No effect in the exchange layer.** A broker MUST NOT
   evaluate whether a `key.succession` takes effect, for a directly submitted
   event and for an inner event. Carriage follows `TRZ-FAM-247`.

## Extension points (not in v1)

The following are reserved but **not** normatively specified in v1; they are
minor-version extension points (§19) and any deferral carries a safe interop
rule (an unknown minor type is preserved and forwarded, never silently dropped):

- richer reaction semantics beyond a single token;
- structured `command` result typing beyond `tool.result`;
- encrypted-payload key-negotiation events (deferred with E2E encryption, §20.1).

Conformance fixtures exercise the required/optional shapes and the reject cases
for the type-specific rules above; see [`conformance.md`](conformance.md).

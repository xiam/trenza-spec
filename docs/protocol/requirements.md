# Trenza requirement index

This index lists every requirement identifier of the three normative documents:
[`PROTOCOL.md`](PROTOCOL.md), [`event-schemas.md`](../event-schemas.md) and the
HTTP binding [`HTTP-BINDING.md`](HTTP-BINDING.md).
The identifier scheme, the tag placement, the rule units of `event-schemas.md`
and the stability rules are in [PROTOCOL.md §1.3](PROTOCOL.md), "Requirement
identifiers".

Each row gives the identifier, its source document and section, its kind, its
conformance roles and a one-line summary. The roles come from the assignment
table of [PROTOCOL.md §21.4](PROTOCOL.md); `role-independent` marks an
identifier that binds no single role. The table "Identifiers per role" counts
the identifiers that a claim of each role satisfies, including those of the
roles it includes (§21.1). The kind is the set of BCP 14 key words that the statement
uses. A rule unit without a key word has the kind `rule` (a validation rule),
`table row`, `field set` (the payload fields of one event type) or
`constraint`. The summary is the start of the tagged text. The tagged text in
the source document is normative; the summary is not.

The section between the two marker comments is generated from the tags. Do not
edit it by hand. Run `make requirements-index` after a tag changes;
`make check-requirements` fails while the index is stale.

## Retired identifiers

An identifier is never reused. When a statement is removed, split, merged or
changed in meaning, its identifier moves to this table, with the change that
retired it.

| Identifier | Retired by | Former statement |
|------------|------------|------------------|
| `TRZ-ENV-085` | Changed in meaning; a member is an admissible event of its position, which the succession state decides, and no event after a fork is a member. Successor: `TRZ-ENV-104`. | A reader MUST take as **members** of a stream exactly the events that claim the stream, are at or after the position of a checkpoint when one is given, are by the author at their position, and have a signature state that the authority admits: `valid` in an `authenticated` stream; `unsigned`, `valid` or `unverifiable` in an `unauthenticated` stream. |
| `TRZ-ENV-086` | Changed in meaning; the ordered table of dispositions gains `after-fork`, `superseded` and `refused-succession`, and the later rows move. Successor: `TRZ-ENV-105`. | A reader MUST give every event that claims a stream exactly one **disposition**: the first row of this table that matches (rows: 1 `invalid`, 2 `contested`, 3 `before-anchor`, 4 `member`, 5 `foreign`, 6 `unattested`). |
| `TRZ-ENV-087` | Changed in meaning; a candidate's dispositions are rows 1 and 3–9 of the new table. Successor: `TRZ-ENV-106`. | In a `contested` stream, a reader MUST judge rows 1 and 3–6 for each candidate, with that candidate as the author, and MUST report those dispositions under that candidate. |
| `TRZ-ENV-098` | Changed in meaning; a candidate's walk starts from the succession state `(C, none)` and applies the step at one position, so it can admit a successor. Successor: `TRZ-ENV-107`. | For each candidate C, a reader MUST walk every held event that claims the stream, from the lowest held position, with C as the author at every position. The walk uses the member test of an `authenticated` stream when C has an event with a `valid` signature, and the member test of an `unauthenticated` stream otherwise. |
| `TRZ-FAM-185` | Split; the recommended `.v<N>` suffix becomes writer grammar at `schema_minor` 3. Successors: `TRZ-FAM-234` (a new type name), `TRZ-FAM-235` (the recommended suffix), `TRZ-FAM-236`–`TRZ-FAM-239` (the suffix grammar for a writer and a reader). | Any other change MUST take a new type name. The new name SHOULD be the old name with the suffix `.v<N>`, where `N` is a decimal integer of 2 or more (`com.example.wf:step.accepted.v2`). |
| `TRZ-FAM-246` | Changed in meaning; the rule also covers an event whose `schema_minor` the broker does not support. Successor: `TRZ-FAM-250`. | Direct submission. A broker MUST judge a directly submitted full event of type `key.succession` by the catalog of the event's own `schema_minor` (PROTOCOL.md §5, §19). |
| `TRZ-VER-003` | Changed in meaning; the rule names the `schema_minor` of the carrier, not minor 2. Successors: `TRZ-VER-004`, `TRZ-VER-005`, `TRZ-VER-006`. | A client MUST submit a carrier only to a broker that advertises `schema_minor` 2 in its supported minors (`protocol.revision`, `protocol_capabilities`). |
| `TRZ-HTTP-110` | Changed in meaning; a client can also reuse a `fetch_id` after a `503`. Successor: `TRZ-HTTP-145`. | A client MUST mint a fresh `fetch_id` for every new fetch, and MUST reuse a `fetch_id` only to repeat the identical fetch after a lost response (§8.4). |
| `TRZ-FAM-177` | Removed; the statement was not a rule of the protocol: it was about one specific service. The general delegation rules of PROTOCOL.md §3.1 are unchanged. No successor. | A control-plane service produces an owner directive `on_behalf_of {kind: human}`. |
| `TRZ-INT-001` | Removed; the statement gave a permission for a migration, which the protocol does not need. PROTOCOL.md §15.1 describes coexistence behind an adapter without a requirement. No successor. | During migration, existing messaging facilities MAY coexist behind an adapter. |

## Index

<!-- BEGIN GENERATED requirement index: tools/requirement_ids.py --write -->

702 identifiers in 19 areas.

### Identifiers per role

A claim of a role satisfies the identifiers assigned to it and to every role it includes ([PROTOCOL.md §21](PROTOCOL.md)). The count below is that total.

| Role | Code | Includes | Identifiers |
|---|---|---|---|
| Standalone event writer | `writer` | — | 129 |
| Standalone event reader | `reader` | — | 290 |
| Ingress-only producer | `ingress` | — | 17 |
| Durable producer | `producer` | — | 289 |
| Consumer | `consumer` | — | 107 |
| Broker | `broker` | — | 416 |
| Bridge | `bridge` | `producer` | 376 |
| Federation leaf | `leaf` | `broker` | 421 |
| Federation aggregator | `aggregator` | `broker` | 423 |

26 identifiers are `role-independent`.

### GEN — Purpose and the protocol boundary

| Identifier | Source | Kind | Roles | Summary |
|---|---|---|---|---|
| `TRZ-GEN-001` | [PROTOCOL.md](PROTOCOL.md) §1.2 | MAY | `role-independent` | A compatible implementation MAY use a different substrate provided it honors the agent-visible semantics in §4–§13 and the conformance … |
| `TRZ-GEN-002` | [PROTOCOL.md](PROTOCOL.md) §2 | MUST | `role-independent` | A future compatible implementation MUST be expressible against Layer A alone. |
| `TRZ-GEN-003` | [PROTOCOL.md](PROTOCOL.md) §2 | MUST | `role-independent` | A rule of the event-format layer MUST be checkable by a reader from the event alone, plus a public key where it checks a signature. |
| `TRZ-GEN-004` | [PROTOCOL.md](PROTOCOL.md) §2 | MUST | `producer`, `broker` | Every event that a client submits to a broker, that a broker delivers and that a broker federates MUST be a full event: it satisfies §4.3 … |
| `TRZ-GEN-005` | [PROTOCOL.md](PROTOCOL.md) §2 | MUST | `producer`, `broker` | A standalone event (§4.8) MUST enter the exchange layer only as the verbatim payload of a full event that carries it, and it is never … |

### IDN — Identity model

| Identifier | Source | Kind | Roles | Summary |
|---|---|---|---|---|
| `TRZ-IDN-001` | [PROTOCOL.md](PROTOCOL.md) §3.1 | MUST | `broker` | The kind is recorded in the principal's durable enrollment record at enrollment (§17.2), is immutable for that `actor.id`, and is validated … |
| `TRZ-IDN-002` | [PROTOCOL.md](PROTOCOL.md) §3.1 | MAY | `writer`, `reader`, `producer`, `consumer` | A principal MAY own several streams (several hosts, several stores); a consumer never assumes one stream per principal. |
| `TRZ-IDN-003` | [PROTOCOL.md](PROTOCOL.md) §3.1 | MAY | `producer` | A principal MAY act for another party with `on_behalf_of {kind, id}`, `kind ∈ {human, service, device}` (§4.3). |
| `TRZ-IDN-004` | [PROTOCOL.md](PROTOCOL.md) §3.2 | MAY | `producer` | Static stream metadata (§4.4) MAY include a non-secret account or plan alias. |
| `TRZ-IDN-005` | [PROTOCOL.md](PROTOCOL.md) §3.2 | MUST NOT | `writer`, `producer`, `broker` | Credentials, tokens, and vendor secrets MUST NOT be published as events or metadata. |
| `TRZ-IDN-006` | [PROTOCOL.md](PROTOCOL.md) §3.3 | MAY | `broker` | Same-key reactivation depends on why the reservation exists: an `expired` reservation (silence past retention) MAY be reactivated by the … |
| `TRZ-IDN-007` | [PROTOCOL.md](PROTOCOL.md) §3.3 | MUST | `producer`, `broker` | Per stream, acceptance is over the pair `(stream_epoch, producer_seq)` in lexicographic order: within an epoch `producer_seq` MUST be … |
| `TRZ-IDN-008` | [PROTOCOL.md](PROTOCOL.md) §3.3 | MAY | `producer`, `broker` | `specs/OutboxReplay.tla` proves the loss is explicit and attributed (`AccountedLoss`, `NoSilentLoss`); that a publish already in flight … |
| `TRZ-IDN-009` | [PROTOCOL.md](PROTOCOL.md) §3.3 | MAY | `producer` | After the cause is fixed, the client MAY open a new epoch with a signed `stream.start` at `last_epoch + 1` and re-sign the remaining … |

### ENV — Event model and envelope

| Identifier | Source | Kind | Roles | Summary |
|---|---|---|---|---|
| `TRZ-ENV-001` | [PROTOCOL.md](PROTOCOL.md) §4.2 | MAY | `producer`, `consumer`, `broker` | Transport MAY compress the JSON body (`content_encoding`, §4.6); compression does not affect canonical identity. |
| `TRZ-ENV-002` | [PROTOCOL.md](PROTOCOL.md) §4.2 | MUST | `reader`, `consumer`, `broker` | Extension negotiation: unknown top-level envelope fields MUST be preserved and forwarded unchanged (forward-compatible) — except the … |
| `TRZ-ENV-003` | [PROTOCOL.md](PROTOCOL.md) §4.2 | MUST | `reader`, `consumer`, `broker` | A consumer MUST reject an event whose `schema_major` exceeds the highest major it implements (REFERENCE.md §18). |
| `TRZ-ENV-004` | [PROTOCOL.md](PROTOCOL.md) §4.3 | MUST | `broker` | `actor`: `kind` MUST equal the enrolled kind of the authenticated principal (§9). |
| `TRZ-ENV-005` | [PROTOCOL.md](PROTOCOL.md) §4.3 | MAY | `broker` | `recv_seq`: Local fact; MAY differ per domain (§14). |
| `TRZ-ENV-006` | [PROTOCOL.md](PROTOCOL.md) §4.3 | MAY | `writer`, `producer` | `subject`: On an `external.*` event it is the lifted CloudEvents `subject` (§15.3); any principal MAY set it on a native event to name an … |
| `TRZ-ENV-007` | [PROTOCOL.md](PROTOCOL.md) §4.3 | REQUIRED, OPTIONAL | `producer`, `broker` | `sig`: REQUIRED on the always-signed control events (§5) and whenever `require_signatures` is on for the scope; otherwise OPTIONAL. |
| `TRZ-ENV-008` | [PROTOCOL.md](PROTOCOL.md) §4.3 | MUST NOT | `broker` | `ext`: Producer-authored; a broker MUST NOT write `ext`. |
| `TRZ-ENV-009` | [PROTOCOL.md](PROTOCOL.md) §4.3 | MUST | `reader`, `producer`, `broker` | Exactly one of `payload` or `attachment` MUST be present unless `type` defines an empty body (e.g. `heartbeat`). |
| `TRZ-ENV-010` | [PROTOCOL.md](PROTOCOL.md) §4.3 | MUST NOT | `writer`, `reader`, `producer`, `broker` | An event MUST NOT carry both an inline `payload` larger than the inline limit (§11.1) and no `attachment`. |
| `TRZ-ENV-011` | [PROTOCOL.md](PROTOCOL.md) §4.3 | MUST | `writer`, `reader`, `producer`, `broker` | `payload` and `content_type` MUST be coherent (§11.3). |
| `TRZ-ENV-012` | [PROTOCOL.md](PROTOCOL.md) §4.3 | REQUIRED | `reader`, `producer`, `broker` | `context` is REQUIRED on every event; its schema is selected by the enrolled `actor.kind`: |
| `TRZ-ENV-013` | [PROTOCOL.md](PROTOCOL.md) §4.3 | MUST | `broker` | `context.host_id` MUST equal the host the producer's transport credential is bound to (§3.4, `host_mismatch`). |
| `TRZ-ENV-014` | [PROTOCOL.md](PROTOCOL.md) §4.3 | MUST | `writer`, `reader`, `producer`, `broker` | The former top-level fields `agent_id`, `session_id`, `session_epoch`, `harness`, `runner_id`, and `runtime_revision` are a closed retired … |
| `TRZ-ENV-015` | [PROTOCOL.md](PROTOCOL.md) §4.4 | MUST NOT | `producer`, `broker` | Stream-level static metadata is registered once by the `stream.start` that opens the stream (`store_label`, `protocol_capabilities`, §5) … |
| `TRZ-ENV-016` | [PROTOCOL.md](PROTOCOL.md) §4.7 | MUST | `writer`, `reader`, `producer`, `broker` | A producer signature MUST be reproducible by a verifier at any later point — after local acceptance and after federation — so it MUST cover … |
| `TRZ-ENV-017` | [PROTOCOL.md](PROTOCOL.md) §4.7 | MUST NOT | `broker` | `ext` is producer-authored and therefore in the producer-signed core; a broker MUST NOT write into `ext`. |
| `TRZ-ENV-018` | [PROTOCOL.md](PROTOCOL.md) §4.7 | REQUIRED | `producer`, `broker` | `sig` is REQUIRED on the always-signed control events (`stream.start`, `stream.end`, `identity.revision`, `group.membership`, §5) and … |
| `TRZ-ENV-019` | [PROTOCOL.md](PROTOCOL.md) §4.7 | MUST NOT | `broker` | A broker or aggregator MUST NOT modify any producer-core field. |
| `TRZ-ENV-020` | [PROTOCOL.md](PROTOCOL.md) §4.7 | MAY | `broker` | When a domain needs them attested, the accepting broker MAY populate the top-level `broker_sig` field with its own signature over the JCS … |
| `TRZ-ENV-021` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `writer`, `reader` | For a standalone event, every requirement of §3.1, §4.2, §4.3, §4.7, §5 (with §5.1) and §6.1, and every rule unit of `event-schemas.md` … |
| `TRZ-ENV-022` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `writer`, `reader` | A standalone event MUST carry these five members: `schema` with the value `"trenza.event"`, `schema_major`, `event_id` (a ULID that the … |
| `TRZ-ENV-023` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST, MUST NOT | `writer`, `reader` | `actor.kind` — Optional. When present, it MUST be one of the four kinds of §3.1, and it is a claim, not an enrolled fact. — The kind is … |
| `TRZ-ENV-024` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `writer`, `reader` | `stream_id`, `producer_seq` — Optional as a pair: a standalone event MUST carry both or neither. — The event has no position in any … |
| `TRZ-ENV-025` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST NOT | `writer`, `reader` | `stream_epoch` — Optional. A standalone event MUST NOT carry it without `stream_id` and `producer_seq`. — `1`. |
| `TRZ-ENV-026` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `writer`, `reader` | `routing` — Optional. When present, it MUST keep the closed shape of the routing matrix (`TRZ-FAM-010`), it carries no delivery meaning … |
| `TRZ-ENV-027` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `writer`, `reader` | `content_type` — Optional. — `application/json`. A reader MUST apply the coherence rule (`TRZ-ENV-011`, `TRZ-FAM-014`) to that default, so … |
| `TRZ-ENV-028` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `writer`, `reader` | `context` — Optional. When present, `actor.kind` MUST be present, and `context` MUST keep the closed member set of that kind's table … |
| `TRZ-ENV-029` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `writer`, `reader` | The optional members of §4.3 MUST keep their meaning and shape in a standalone event: `correlation_id`, `causation_id`, `parent_id` … |
| `TRZ-ENV-030` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `writer`, `reader` | A standalone event MUST carry at most one of `payload` and `attachment`. |
| `TRZ-ENV-031` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST NOT | `writer` | A standalone writer MUST NOT write `origin_broker_id`, `origin_domain`, `fed_path`, `origin_seq`, `recv_seq`, `broker_time`, `core_digest` … |
| `TRZ-ENV-032` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `writer` | A standalone writer MUST write only events that pass the standalone rules. |
| `TRZ-ENV-033` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader that judges whether an event is well-formed MUST apply both rule sets, and MUST accept the event as well-formed when either set … |
| `TRZ-ENV-034` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST NOT | `reader` | When an event passes only the full-event rules, it is a full event read outside the exchange layer: the reader checks its format, MUST NOT … |
| `TRZ-ENV-035` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A standalone reader MUST ignore the broker and receiver annotations of an event, unless it verifies `broker_sig` with a broker key that it … |
| `TRZ-ENV-036` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST NOT | `producer`, `broker` | A client MUST NOT submit a standalone event to a broker as itself. |
| `TRZ-ENV-037` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MAY | `writer`, `reader` | A standalone event MAY carry `sig`, the container `{alg, key_id, value}` with the closed `ed25519` and `es256` profiles of §17.2.4; the … |
| `TRZ-ENV-038` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `writer`, `reader` | The `sig` of a standalone event MUST cover the producer-signed core of §4.7, unchanged. |
| `TRZ-ENV-039` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader`, `consumer`, `broker` | A verifier MUST verify the signature of a standalone event that a full event carries as its `payload` exactly as in the standalone form: it … |
| `TRZ-ENV-040` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST NOT | `reader`, `consumer` | A reader MUST NOT take the carrier's own `sig` as the signature of the inner author: that `sig` covers the carrier's core, which holds the … |
| `TRZ-ENV-041` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `writer`, `reader` | The `actor.id` of a standalone event MUST take one of two forms: |
| `TRZ-ENV-042` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `writer`, `reader` | When an event with a key-form `actor.id` carries `sig`, `sig.alg` MUST equal `<alg>` and `sig.key_id` MUST equal the content-derived … |
| `TRZ-ENV-043` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST NOT | `reader`, `consumer`, `broker` | A key-form id is an identifier, not a URI: a reader MUST NOT dereference it. |
| `TRZ-ENV-044` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader`, `consumer` | A reader MUST treat as a claim `actor.kind` and `on_behalf_of` of every standalone event, and the actor of every unsigned event, including … |
| `TRZ-ENV-045` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `writer` | A key-form id names one key and cannot rotate: a writer that signs with a new key MUST use the key-form id of that new key. |
| `TRZ-ENV-046` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `writer` | Every event of one standalone stream MUST carry the same `actor.id`: a standalone stream has one author. |
| `TRZ-ENV-047` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST NOT | `writer`, `reader`, `producer`, `consumer`, `broker` | A party MUST NOT rewrite the key-form `actor.id` of an earlier standalone event after its author enrolls. |
| `TRZ-ENV-048` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST NOT | `writer`, `producer` | A writer MUST NOT open a client store whose `stream_id` it already used for standalone events, because the two sequences would collide at … |
| `TRZ-ENV-049` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `producer`, `consumer`, `broker` | When standalone events are carried into the exchange layer, their inner `stream_id`, `stream_epoch` and `producer_seq` MUST keep their … |
| `TRZ-ENV-050` | [PROTOCOL.md](PROTOCOL.md) §4.8 | SHOULD | `producer` | A carrier SHOULD carry the events of one standalone stream in their inner order. |
| `TRZ-ENV-051` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST, MUST NOT | `writer` | Within one `(stream_id, stream_epoch)`, `producer_seq` gives a total order: a writer MUST start at `1`, MUST increment by one, and MUST NOT … |
| `TRZ-ENV-052` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST NOT, MUST | `writer` | A writer that loses its position (for example, it loses the tail of what it wrote) MUST NOT guess: it MUST open the next epoch at … |
| `TRZ-ENV-053` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST NOT | `reader` | A reader MUST NOT order events by anything else: not by `producer_time`, not by `event_id` and not by storage order. |
| `TRZ-ENV-054` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST establish the results in this order: |
| `TRZ-ENV-055` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST, MUST NOT | `reader` | An event without `sig` is unsigned: a reader MUST report it as unsigned, which is a result of its own, and MUST NOT treat it as a failure … |
| `TRZ-ENV-056` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST report a missing position in a `(stream_id, stream_epoch)` as a gap. |
| `TRZ-ENV-057` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST report each of these as a conflict: two different signed cores at one position, two different signed cores under one … |
| `TRZ-ENV-058` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader that holds only part of a stream MUST check only the part it holds; retention is the consumer's. |
| `TRZ-ENV-059` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MAY | `reader` | An application MAY stop, skip, repair or report on a gap or a conflict: the format defines what a gap and a conflict are, and does not … |
| `TRZ-ENV-060` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST NOT | `role-independent` | Conformance to the event-format layer MUST NOT require a state store, a rebuild of state or a snapshot. |
| `TRZ-ENV-061` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST NOT | `reader` | A reader MUST NOT require a file, a framing between events, a rotation, a truncation, an index or a storage order to check an event: the … |
| `TRZ-ENV-062` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MAY | `reader`, `consumer` | A consumer MAY retain, compact or discard standalone events by its own policy. |
| `TRZ-ENV-063` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST NOT | `writer`, `reader` | A product that writes or reads standalone events MUST NOT need a Trenza library, broker or service: JSON and JCS (§4.2) and, for … |
| `TRZ-ENV-064` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `role-independent` | A claim of `schema_minor` 3 or later MUST meet the requirements of this block (`TRZ-ENV-065`–`TRZ-ENV-077`) for every role that the claim … |
| `TRZ-ENV-065` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST treat two copies as one event exactly when their canonical cores (§4.1) are byte-identical, and as two events otherwise, even … |
| `TRZ-ENV-066` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader of the event-format layer MUST identify the inner event of a carrier by its canonical core in the same way. |
| `TRZ-ENV-067` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST establish level (b) of `TRZ-ENV-054` for each copy: each copy is `valid`, `invalid` or `unverifiable` by its own `sig`, or … |
| `TRZ-ENV-068` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST take as the signature state of the event the strongest state among the copies that it holds, in this order: `valid` … |
| `TRZ-ENV-069` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST report the result of each copy together with the signature state of the event, so that an invalid copy stays visible. |
| `TRZ-ENV-070` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST NOT | `reader` | A reader MUST NOT report a duplicate as a gap (`TRZ-ENV-056`) or as a conflict (`TRZ-ENV-057`): duplicates are one event. |
| `TRZ-ENV-071` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MAY, MUST | `reader` | A reader MAY keep one copy of an event and drop the others, but it MUST keep a copy whose own signature state equals the signature state of … |
| `TRZ-ENV-072` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader that drops a copy with an `invalid` signature MUST report that copy as `invalid`. |
| `TRZ-ENV-073` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST NOT | `writer`, `reader`, `producer`, `consumer`, `broker` | A party MUST NOT write an event whose `event_id` (the identifier part), or whose position (`stream_id`, `stream_epoch`, `producer_seq`; the … |
| `TRZ-ENV-074` | [PROTOCOL.md](PROTOCOL.md) §4.8 | SHOULD | `writer` | A writer that retries or repairs a write SHOULD write the stored bytes of the event again. |
| `TRZ-ENV-075` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST, MAY | `writer` | When the writer cannot write the stored bytes again, it MUST write an event with the same canonical core, and it MAY sign it again. |
| `TRZ-ENV-076` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST NOT | `writer` | A retry MUST NOT mint a new `event_id` for a write that may have happened, and it MUST NOT change a member of the canonical core. |
| `TRZ-ENV-077` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MAY | `writer` | A writer MAY write the same canonical core again at its own position: that write is not a reuse of the position under `TRZ-ENV-051` … |
| `TRZ-ENV-078` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `role-independent` | A claim of `schema_minor` 3 or later MUST meet the requirements of this block (`TRZ-ENV-079`–`TRZ-ENV-102`) for every role that the claim … |
| `TRZ-ENV-079` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST establish the authority of each stream that it holds by the first step of this table that applies. |
| `TRZ-ENV-080` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | For one set of held events and one verification configuration, the authority and every result of this block MUST be the same in every … |
| `TRZ-ENV-081` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | The candidates MUST be exactly the actors that hold an opening event with a `valid` signature in step 3, and exactly the actors that hold … |
| `TRZ-ENV-082` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST walk each candidate of step 3 with the member test of an `authenticated` stream, and each candidate of step 5 with the member … |
| `TRZ-ENV-083` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader that has a checkpoint MUST judge the stream from the position of the checkpoint on, inclusive. |
| `TRZ-ENV-084` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader that starts at a checkpoint MUST report the first author as unknown (`null`), because a checkpoint carries no history. |
| `TRZ-ENV-088` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST order only the members of a stream, and MUST report as a gap exactly each position between the lowest and the highest member … |
| `TRZ-ENV-089` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST report exactly one local finding for each pair of members of one walk with different canonical cores, for each criterion that … |
| `TRZ-ENV-090` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST classify each local finding by the member test of its walk, and by nothing else: an equivocation when the walk uses the … |
| `TRZ-ENV-091` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST compare `event_id` values across every eligible core that it holds, whatever its stream and its disposition, and including … |
| `TRZ-ENV-092` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST report an id collision for each `event_id` under two or more different eligible cores that are not all members of one stream. |
| `TRZ-ENV-093` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST report one `event_id` entry for each `event_id` with two or more different eligible cores when the `event_id` is an id … |
| `TRZ-ENV-094` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST NOT | `reader` | In a stream that is not `contested`, a reader MUST NOT report an `event_id` entry for a local finding (an equivocation or a conflict of … |
| `TRZ-ENV-095` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST, MUST NOT | `reader` | A reader MUST report at most one `event_id` entry for each `event_id`, MUST list in the entry every distinct eligible core under that … |
| `TRZ-ENV-096` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST attribute an `event_id` entry to each actor that signed two or more of its listed cores with a `valid` signature, and to no … |
| `TRZ-ENV-097` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | In step 6, a reader MUST group the events that claim the stream, other than those with an `invalid` signature state, by `actor.id`. |
| `TRZ-ENV-099` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST drop a candidate D that is subsumed by a candidate C: C's walk makes every event of D's group a member, and D's walk does not … |
| `TRZ-ENV-100` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST then establish the authority from the candidates that remain, by the first item of this list that applies: |
| `TRZ-ENV-101` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST, MUST NOT | `reader` | In a `contested` stream, a reader MUST judge each candidate separately, MUST report the dispositions and the level (c) results of each … |
| `TRZ-ENV-102` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST list the candidates of a `contested` stream in the order of their `actor.id`, by code point, so that the report does not … |
| `TRZ-ENV-103` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `role-independent` | A claim of `schema_minor` 3 or later MUST meet the requirements `TRZ-ENV-104`–`TRZ-ENV-129` for every role that the claim names: the … |
| `TRZ-ENV-104` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST take as members of a stream exactly the events that claim the stream, are at or after the position of a checkpoint when one … |
| `TRZ-ENV-105` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST give every event that claims a stream exactly one disposition: the first row of this table that matches. |
| `TRZ-ENV-106` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | In a `contested` stream, a reader MUST judge rows 1 and 3–9 of `TRZ-ENV-105` for each candidate, with that candidate as the first author … |
| `TRZ-ENV-107` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | For each candidate C, a reader MUST walk every held event that claims the stream, from the lowest held position, with the incoming … |
| `TRZ-ENV-108` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST give a `key.succession` event an effect in a stream only when the event is well-formed, its `actor.id` is a key-form id … |
| `TRZ-ENV-109` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST classify a `key.succession` event by its signer (`actor.id`) and its members as exactly one of the forms of this table, or as … |
| `TRZ-ENV-110` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST walk the held positions of a stream in the order `(stream_epoch, producer_seq)`, MUST apply the step at one position … |
| `TRZ-ENV-111` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST take as the effective author of p the `to` of the admissible recoveries at p when p holds one, and `S.author` otherwise. |
| `TRZ-ENV-112` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST give each admissible event a next state: a commitment gives `(S.author, next_key_id)`; a handoff gives `(to, none)`; a … |
| `TRZ-ENV-113` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | When every admissible event at p that gives a next state gives the same one, a reader MUST take it as the incoming state of the next … |
| `TRZ-ENV-114` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | When the admissible events at p give two or more different next states, a reader MUST report that the stream forks at p. |
| `TRZ-ENV-115` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST take a commitment as admissible only when it is signed by `S.author` and `S.commitment` is none. |
| `TRZ-ENV-116` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST take a handoff as admissible only when its `from` is `S.author`, it is signed by `S.author`, and, when `S.commitment` is in … |
| `TRZ-ENV-117` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST take a recovery as admissible only when its `from` is `S.author`, `S.commitment` is in force, its signature by `to` is … |
| `TRZ-ENV-118` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | When no event at a held position is admissible, a reader MUST take the position as a position without a member and MUST keep the state … |
| `TRZ-ENV-119` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | For one set of held events and one verification configuration (`TRZ-ENV-080`), the admissible events, the next states, the members, the … |
| `TRZ-ENV-120` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `reader` | A reader MUST report, for each walk, each member succession with its position, its form, the author after it and the commitment that it … |
| `TRZ-ENV-121` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST NOT | `writer` | While a commitment is in force, the author MUST NOT write another commitment. |
| `TRZ-ENV-122` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST NOT | `writer` | One signing key MUST NOT sign two `key.succession` events at one position. |
| `TRZ-ENV-123` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MAY | `writer` | The committed successor MAY write an admissible recovery at a position p that already holds an event by the outgoing author, a succession … |
| `TRZ-ENV-124` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `writer` | The recovery and every later event of the successor MUST use a fresh `event_id`: the identifier part of `TRZ-ENV-073` has no exception. |
| `TRZ-ENV-125` | [PROTOCOL.md](PROTOCOL.md) §4.8 | SHOULD | `writer` | After a handoff, the new author SHOULD write its own commitment as its first event. |
| `TRZ-ENV-126` | [PROTOCOL.md](PROTOCOL.md) §4.8 | SHOULD | `writer` | A writer SHOULD generate the next key and store it apart from the current key (another device, offline storage), so that one loss does not … |
| `TRZ-ENV-127` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `writer` | A writer that signs with a new key and continues an existing standalone stream MUST do so only through a `key.succession` that is … |
| `TRZ-ENV-128` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST | `writer` | A writer MUST write each event at a position with the `actor.id` of the author at that position, or, at a position where it writes an … |
| `TRZ-ENV-129` | [PROTOCOL.md](PROTOCOL.md) §4.8 | MUST, MAY | `writer` | After an admissible recovery at p, the committed successor MUST continue its writes in the epoch of p at p+1, p+2 and so on, by the … |

### FAM — Event families and the per-type schemas

| Identifier | Source | Kind | Roles | Summary |
|---|---|---|---|---|
| `TRZ-FAM-001` | [PROTOCOL.md](PROTOCOL.md) §5 | MAY | `role-independent` | Types marked v1 are part of protocol version 1; ext types are reserved extension points that MAY be added in a minor version without … |
| `TRZ-FAM-002` | [PROTOCOL.md](PROTOCOL.md) §5 | MUST | `producer`, `broker` | `stream.start`, `stream.end`, `identity.revision`, `group.membership`, and the Authority family (`enrollment.pending` … |
| `TRZ-FAM-003` | [PROTOCOL.md](PROTOCOL.md) §5.1 | MUST | `reader`, `broker`, `bridge` | The envelope's lifted fields (`subject`, `on_behalf_of`, `context.external_type`, …) are derived projections of that payload and MUST be … |
| `TRZ-FAM-004` | [event-schemas.md](../event-schemas.md) Trenza v1 event-type schemas | MUST | `reader`, `consumer`, `broker` | A type not listed here is not in v1 (it is an extension reserved under the family, PROTOCOL.md §5, §19); an implementation MUST reject an … |
| `TRZ-FAM-005` | [event-schemas.md](../event-schemas.md) Validation rules that apply to every event | MUST | `reader`, `producer`, `broker` | The envelope MUST satisfy §4.3 (required fields present, exactly one of `payload`/`attachment` unless the type defines an empty body). |
| `TRZ-FAM-006` | [event-schemas.md](../event-schemas.md) Validation rules that apply to every event | MUST | `writer`, `reader`, `producer`, `broker` | Id grammar — ULID only. `event_id`, `actor.id`, `stream_id`, `context.host_id`, `context.runtime_revision`, `origin_broker_id`, and a … |
| `TRZ-FAM-007` | [event-schemas.md](../event-schemas.md) Validation rules that apply to every event | MUST | `reader`, `producer`, `broker` | `actor`. `actor.kind ∈ {agent, human, service, device}`; anything else is malformed (`invalid_actor_kind`). `actor.kind` is a binding … |
| `TRZ-FAM-008` | [event-schemas.md](../event-schemas.md) Validation rules that apply to every event | REQUIRED | `reader`, `producer`, `broker` | `context` (closed per kind). REQUIRED on every event; its schema is selected by `actor.kind` (table below). An unknown key is rejected … |
| `TRZ-FAM-009` | [event-schemas.md](../event-schemas.md) Validation rules that apply to every event | rule | `writer`, `reader`, `producer`, `broker` | `on_behalf_of`. When present, a closed object `{kind, id}`: any other member is malformed (`unknown_on_behalf_of_field`); `kind ∈ {human …` |
| `TRZ-FAM-010` | [event-schemas.md](../event-schemas.md) Validation rules that apply to every event | REQUIRED | `writer`, `reader`, `producer`, `broker` | Routing matrix (closed, §6.1). `routing.scope ∈ {direct, group, host, domain, federated}` (`runner` is retired → `retired_scope`). `target` … |
| `TRZ-FAM-011` | [event-schemas.md](../event-schemas.md) Validation rules that apply to every event | rule | `writer`, `reader`, `producer`, `broker` | Retired names. A top-level `agent_id`, `session_id`, `session_epoch`, `harness`, `runner_id`, or `runtime_revision` is rejected … |
| `TRZ-FAM-012` | [event-schemas.md](../event-schemas.md) Validation rules that apply to every event | rule | `reader`, `producer`, `broker` | Allowed types per kind (table below): a type outside the producer's set is rejected (`type_not_allowed_for_kind`). |
| `TRZ-FAM-013` | [event-schemas.md](../event-schemas.md) Validation rules that apply to every event | MUST | `reader`, `producer`, `broker` | Always-signed control events. `stream.start`, `stream.end`, `identity.revision`, `group.membership`, and the Authority family … |
| `TRZ-FAM-014` | [event-schemas.md](../event-schemas.md) Validation rules that apply to every event | rule | `writer`, `reader`, `producer`, `broker` | Payload / `content_type` coherence (§11.3): a JSON media type ⇒ a JSON value; `text/*` ⇒ a string; any other media type ⇒ a canonical … |
| `TRZ-FAM-015` | [event-schemas.md](../event-schemas.md) Validation rules that apply to every event | MUST, SHOULD | `writer`, `reader`, `producer`, `broker` | `schema_major` higher than the consumer implements ⇒ reject (§19). `content_type` MUST be in the RFC 7231 §3.1.1.1 media-type grammar … |
| `TRZ-FAM-016` | [event-schemas.md](../event-schemas.md) Validation rules that apply to every event | rule | `writer`, `reader`, `producer`, `broker` | The producer signature, when present, covers the producer-signed core (§4.7); `core_digest` (when present) is `sha256:<64 lowercase hex>`. |
| `TRZ-FAM-017` | [event-schemas.md](../event-schemas.md) Validation rules that apply to every event | rule | `writer`, `reader`, `producer`, `broker` | Closed JSON domain (§4.2): the whole document — envelope, `payload`, `attachment`, `ext` — is I-JSON narrowed to exact binary64 (no lone … |
| `TRZ-FAM-018` | [event-schemas.md](../event-schemas.md) Validation rules that apply to every event | rule | `writer`, `reader`, `producer`, `broker` | No control characters in identifier strings: `type` and `subject` carry no C0 control or DEL (`envelope_control_character`), which print … |
| `TRZ-FAM-019` | [event-schemas.md](../event-schemas.md) Per-kind context schemas | table row | `reader`, `producer`, `broker` | `agent` — `host_id` (ULID) · `harness` (non-empty string, e.g. `claude`, `codex`) · `runtime_revision` (ULID, the effective … |
| `TRZ-FAM-020` | [event-schemas.md](../event-schemas.md) Per-kind context schemas | table row | `reader`, `producer`, `broker` | `human` — `host_id` · `tool` (non-empty string, e.g. `trenza-cli`) — `tool_version` (string) |
| `TRZ-FAM-021` | [event-schemas.md](../event-schemas.md) Per-kind context schemas | REQUIRED | `reader`, `producer`, `broker` | `service` — `host_id` · `service` (non-empty string) — `service_version` (string); bridge-only strings, REQUIRED on `external.*` events and … |
| `TRZ-FAM-022` | [event-schemas.md](../event-schemas.md) Per-kind context schemas | table row | `reader`, `producer`, `broker` | `device` — `host_id` — `model` (string), `firmware` (string) |
| `TRZ-FAM-023` | [event-schemas.md](../event-schemas.md) Allowed types per kind | table row | `writer`, `reader`, `producer`, `broker` | `message`, `reply`, `reaction` — ✓ — ✓ — ✓ — ✓ |
| `TRZ-FAM-024` | [event-schemas.md](../event-schemas.md) Allowed types per kind | table row | `reader`, `producer`, `broker` | `presence`, `heartbeat`, `stream.start`, `stream.end`, `stream.meta` — ✓ — ✓ — ✓ — ✓ |
| `TRZ-FAM-025` | [event-schemas.md](../event-schemas.md) Allowed types per kind | table row | `writer`, `reader`, `producer`, `broker` | `status`, `progress`, `summary` — ✓ — ✓ — ✓ — ✓ |
| `TRZ-FAM-026` | [event-schemas.md](../event-schemas.md) Allowed types per kind | table row | `writer`, `reader`, `producer`, `broker` | `directive`, `question`, `answer`, `command` — ✓ — ✓ — ✓ — ✓ |
| `TRZ-FAM-027` | [event-schemas.md](../event-schemas.md) Allowed types per kind | table row | `writer`, `reader`, `producer`, `broker` | `ack`, `checkpoint`, `handoff` — ✓ — ✓ — ✓ — ✓ |
| `TRZ-FAM-028` | [event-schemas.md](../event-schemas.md) Allowed types per kind | table row | `writer`, `reader`, `producer`, `broker` | `tool.start`, `tool.result` — ✓ — — — ✓ — — |
| `TRZ-FAM-029` | [event-schemas.md](../event-schemas.md) Allowed types per kind | table row | `writer`, `reader`, `producer`, `broker` | `runtime.revision` — ✓ — — — — — — |
| `TRZ-FAM-030` | [event-schemas.md](../event-schemas.md) Allowed types per kind | table row | `reader`, `producer`, `broker` | `identity.revision`, `protocol.revision`, `group.membership` — ✓ — ✓ — ✓ — ✓ |
| `TRZ-FAM-031` | [event-schemas.md](../event-schemas.md) Allowed types per kind | table row | `reader`, `producer`, `broker` | `enrollment.pending`, `enrollment.decision`, `authority.attestation`, `principal.grants` — ✓ — ✓ — ✓ — ✓ (every kind may carry them; the … |
| `TRZ-FAM-032` | [event-schemas.md](../event-schemas.md) Allowed types per kind | table row | `reader`, `broker`, `bridge` | `external.fact`, `external.intent` — — — — — ✓ — — |
| `TRZ-FAM-033` | [event-schemas.md](../event-schemas.md) Messaging family | field set | `writer`, `reader`, `producer`, `broker` | `message`: body (R): text/markdown/json per `content_type` |
| `TRZ-FAM-034` | [event-schemas.md](../event-schemas.md) Messaging family | field set | `writer`, `reader`, `producer`, `broker` | `reply`: body (R) |
| `TRZ-FAM-035` | [event-schemas.md](../event-schemas.md) Messaging family | constraint | `writer`, `reader`, `producer`, `broker` | `reply`: `parent_id` (R) = the message replied to; inherits `conversation_id` |
| `TRZ-FAM-036` | [event-schemas.md](../event-schemas.md) Messaging family | field set | `writer`, `reader`, `producer`, `broker` | `reaction`: `{ reaction: string }` (R) |
| `TRZ-FAM-037` | [event-schemas.md](../event-schemas.md) Messaging family | constraint | `writer`, `reader`, `producer`, `broker` | `reaction`: `parent_id` (R) = the reacted event |
| `TRZ-FAM-038` | [event-schemas.md](../event-schemas.md) Presence & lifecycle family | field set | `reader`, `producer`, `broker` | `presence`: `{ state: "online"｜"idle"｜"offline" }` (R) |
| `TRZ-FAM-039` | [event-schemas.md](../event-schemas.md) Presence & lifecycle family | field set | `reader`, `producer`, `broker` | `heartbeat`: `{ phase?: string, load?: number }` (O) |
| `TRZ-FAM-040` | [event-schemas.md](../event-schemas.md) Presence & lifecycle family | constraint | `reader`, `producer`, `broker` | `heartbeat`: May have an empty body. |
| `TRZ-FAM-041` | [event-schemas.md](../event-schemas.md) Presence & lifecycle family | field set | `reader`, `producer`, `broker` | `stream.start`: `{ store_label: string, protocol_capabilities: [string] }` (R) |
| `TRZ-FAM-042` | [event-schemas.md](../event-schemas.md) Presence & lifecycle family | constraint | `reader`, `producer`, `broker` | `stream.start`: envelope `sig` (R) |
| `TRZ-FAM-043` | [event-schemas.md](../event-schemas.md) Presence & lifecycle family | constraint | `reader`, `producer`, `broker` | `stream.start`: Registers the stream (§3.3): `store_label` matches `[A-Za-z0-9._~-]{1,64}` (never a path; default `default` … |
| `TRZ-FAM-044` | [event-schemas.md](../event-schemas.md) Presence & lifecycle family | constraint | `reader`, `producer`, `broker` | `stream.start`: Always `producer_seq = 1` of its epoch. |
| `TRZ-FAM-045` | [event-schemas.md](../event-schemas.md) Presence & lifecycle family | MUST NOT | `reader`, `producer`, `broker` | `stream.start`: The payload MUST NOT repeat envelope or context facts — `host_id`, `stream_epoch`, `harness`, `runner_id`, `start_time` are … |
| `TRZ-FAM-046` | [event-schemas.md](../event-schemas.md) Presence & lifecycle family | constraint | `reader`, `producer`, `broker` | `stream.start`: No secrets (§3.2). |
| `TRZ-FAM-047` | [event-schemas.md](../event-schemas.md) Presence & lifecycle family | field set | `reader`, `producer`, `broker` | `stream.end`: `{ reason?: string, retire?: boolean, stream_id?: ULID }` (R: an object, possibly empty) |
| `TRZ-FAM-048` | [event-schemas.md](../event-schemas.md) Presence & lifecycle family | constraint | `reader`, `producer`, `broker` | `stream.end`: envelope `sig` (R) |
| `TRZ-FAM-049` | [event-schemas.md](../event-schemas.md) Presence & lifecycle family | constraint | `reader`, `producer`, `broker` | `stream.end`: `retire: true` releases the registry key and makes the `stream_id` reservation final (§3.3). |
| `TRZ-FAM-050` | [event-schemas.md](../event-schemas.md) Presence & lifecycle family | constraint | `reader`, `producer`, `broker` | `stream.end`: `stream_id` is named only in an authority-issued retirement of another stream (§17.2). |
| `TRZ-FAM-051` | [event-schemas.md](../event-schemas.md) Presence & lifecycle family | field set | `reader`, `producer`, `broker` | `stream.meta`: the static-metadata subset being revised: `{ protocol_capabilities?: [string], account_alias?: string }` (R: at least one) |
| `TRZ-FAM-052` | [event-schemas.md](../event-schemas.md) Presence & lifecycle family | MUST NOT | `reader`, `producer`, `broker` | `stream.meta`: Update to registered metadata; MUST NOT include credentials. |
| `TRZ-FAM-053` | [event-schemas.md](../event-schemas.md) Status family | field set | `writer`, `reader`, `producer`, `broker` | `status`: `{ text: string }` (R) |
| `TRZ-FAM-054` | [event-schemas.md](../event-schemas.md) Status family | field set | `writer`, `reader`, `producer`, `broker` | `progress`: `{ fraction?: number in [0,1], text?: string }` (R: at least one) |
| `TRZ-FAM-055` | [event-schemas.md](../event-schemas.md) Status family | field set | `writer`, `reader`, `producer`, `broker` | `summary`: `{ text: string }` (R) |
| `TRZ-FAM-056` | [event-schemas.md](../event-schemas.md) Directives family | field set | `writer`, `reader`, `producer`, `broker` | `directive`: `{ text: string, command?: string }` (R) |
| `TRZ-FAM-057` | [event-schemas.md](../event-schemas.md) Directives family | constraint | `writer`, `reader`, `producer`, `broker` | `directive`: `correlation_id` groups the exchange |
| `TRZ-FAM-058` | [event-schemas.md](../event-schemas.md) Directives family | SHOULD | `writer`, `reader`, `producer`, `broker` | `directive`: `retention_class` SHOULD be `directive` (§13.1). |
| `TRZ-FAM-059` | [event-schemas.md](../event-schemas.md) Directives family | field set | `writer`, `reader`, `producer`, `broker` | `question`: `{ text: string, options?: [string] }` (R) |
| `TRZ-FAM-060` | [event-schemas.md](../event-schemas.md) Directives family | constraint | `writer`, `reader`, `producer`, `broker` | `question`: `correlation_id` |
| `TRZ-FAM-061` | [event-schemas.md](../event-schemas.md) Directives family | field set | `writer`, `reader`, `producer`, `broker` | `answer`: `{ text?: string, selected?: string }` (R: one) |
| `TRZ-FAM-062` | [event-schemas.md](../event-schemas.md) Directives family | constraint | `writer`, `reader`, `producer`, `broker` | `answer`: `causation_id` (R) = the `question` event_id |
| `TRZ-FAM-063` | [event-schemas.md](../event-schemas.md) Directives family | MUST | `writer`, `reader`, `producer`, `broker` | `answer`: `selected` MUST be one of the question's `options` when present. |
| `TRZ-FAM-064` | [event-schemas.md](../event-schemas.md) Directives family | field set | `writer`, `reader`, `producer`, `broker` | `command`: `{ name: string, args?: object }` (R) |
| `TRZ-FAM-065` | [event-schemas.md](../event-schemas.md) Acknowledgements family | field set | `reader`, `producer`, `consumer`, `broker` | `ack`: `{ acked_event_id: ULID, state: <ladder state>, detail?: string, recipient?: { principal: ULID, host_id?: ULID } }` (R) |
| `TRZ-FAM-066` | [event-schemas.md](../event-schemas.md) Acknowledgements family | SHOULD | `reader`, `producer`, `consumer`, `broker` | `ack`: `causation_id` SHOULD = `acked_event_id` |
| `TRZ-FAM-067` | [event-schemas.md](../event-schemas.md) Acknowledgements family | constraint | `reader`, `producer`, `consumer`, `broker` | `ack`: `state` ∈ `{queued_client, persisted_local, replicated_upstream, delivered, processed, completed}` (§7). |
| `TRZ-FAM-068` | [event-schemas.md](../event-schemas.md) Acknowledgements family | REQUIRED | `reader`, `producer`, `consumer`, `broker` | `ack`: `recipient` (`schema_minor` ≥ 1, §19) names the one recipient a `delivered` / `processed` receipt concerns: a closed object … |
| `TRZ-FAM-069` | [event-schemas.md](../event-schemas.md) Acknowledgements family | constraint | `reader`, `producer`, `consumer`, `broker` | `ack`: It is valid only on `delivered` and `processed` |
| `TRZ-FAM-070` | [event-schemas.md](../event-schemas.md) Acknowledgements family | MUST, MAY | `broker` | `ack`: a broker producing a receipt at `schema_minor ≥ 1` MUST include it for a `group` or `host` broadcast or a host-keyed delivery … |
| `TRZ-FAM-071` | [event-schemas.md](../event-schemas.md) Acknowledgements family | MUST | `reader`, `producer`, `consumer`, `broker` | `ack`: An `ack` carrying it MUST set `schema_minor ≥ 1`. |
| `TRZ-FAM-072` | [event-schemas.md](../event-schemas.md) Acknowledgements family | constraint | `reader`, `producer`, `consumer`, `broker` | `ack`: A v1.0 consumer ignores it; a receipt without it is unattributed (it concerns the event's one recipient if there is only one, and … |
| `TRZ-FAM-073` | [event-schemas.md](../event-schemas.md) Recovery family | field set | `writer`, `reader`, `producer`, `broker` | `checkpoint`: `{ name: string, value_ref?: string }` (R) |
| `TRZ-FAM-074` | [event-schemas.md](../event-schemas.md) Recovery family | field set | `writer`, `reader`, `producer`, `broker` | `handoff`: `{ summary: string, pointer?: string }` (R) |
| `TRZ-FAM-075` | [event-schemas.md](../event-schemas.md) Tool lifecycle family | field set | `writer`, `reader`, `producer`, `broker` | `tool.start`: `{ tool: string, args_ref?: string }` (R) |
| `TRZ-FAM-076` | [event-schemas.md](../event-schemas.md) Tool lifecycle family | constraint | `writer`, `reader`, `producer`, `broker` | `tool.start`: `correlation_id` groups with the result |
| `TRZ-FAM-077` | [event-schemas.md](../event-schemas.md) Tool lifecycle family | field set | `writer`, `reader`, `producer`, `broker` | `tool.result`: body or `attachment` (R) |
| `TRZ-FAM-078` | [event-schemas.md](../event-schemas.md) Tool lifecycle family | constraint | `writer`, `reader`, `producer`, `broker` | `tool.result`: `causation_id` (R) = the `tool.start` |
| `TRZ-FAM-079` | [event-schemas.md](../event-schemas.md) Tool lifecycle family | MUST | `writer`, `reader`, `producer`, `broker` | `tool.result`: Large results MUST use `attachment` (§11). |
| `TRZ-FAM-080` | [event-schemas.md](../event-schemas.md) Metadata family | field set | `writer`, `reader`, `producer`, `broker` | `runtime.revision`: `{ revision_id: ULID, vendor: string, model: string, runtime?: string }` (R) |
| `TRZ-FAM-081` | [event-schemas.md](../event-schemas.md) Metadata family | constraint | `writer`, `reader`, `producer`, `broker` | `runtime.revision`: `agent` producers only. |
| `TRZ-FAM-082` | [event-schemas.md](../event-schemas.md) Metadata family | constraint | `writer`, `reader`, `producer`, `broker` | `runtime.revision`: Sets the effective `context.runtime_revision` for later events (§4.4). |
| `TRZ-FAM-083` | [event-schemas.md](../event-schemas.md) Metadata family | field set | `reader`, `producer`, `broker` | `identity.revision`: Two closed forms, exactly one per event (R): the rotation `{ actor_id: ULID, key_epoch: int, authority …` |
| `TRZ-FAM-084` | [event-schemas.md](../event-schemas.md) Metadata family | constraint | `reader`, `producer`, `broker` | `identity.revision`: `retire` is required on a revocation and forbidden on a rotation (`revocation_form_invalid`) |
| `TRZ-FAM-085` | [event-schemas.md](../event-schemas.md) Metadata family | constraint | `reader`, `producer`, `broker` | `identity.revision`: `retire: true` is valid only with `authority: "enrollment"` (`retire_not_authorized`) |
| `TRZ-FAM-086` | [event-schemas.md](../event-schemas.md) Metadata family | constraint | `reader`, `producer`, `broker` | `identity.revision`: a payload whose key set is not exactly one of the forms (an unknown member, `revoked: false`, a stray flag, an absent … |
| `TRZ-FAM-087` | [event-schemas.md](../event-schemas.md) Metadata family | constraint | `reader`, `producer`, `broker` | `identity.revision`: Root rotation only (the subject is the domain authority principal, `authority: "self"`, `new_key` present): the … |
| `TRZ-FAM-088` | [event-schemas.md](../event-schemas.md) Metadata family | constraint | `reader`, `producer`, `broker` | `identity.revision`: Exactly one operation — a revision that carries neither or both of `new_key`/`revoked` is rejected … |
| `TRZ-FAM-089` | [event-schemas.md](../event-schemas.md) Metadata family | MUST | `reader`, `producer`, `broker` | `identity.revision`: MUST carry a `sig` (§4.7). |
| `TRZ-FAM-090` | [event-schemas.md](../event-schemas.md) Metadata family | constraint | `reader`, `producer`, `broker` | `identity.revision`: The `authority` field is only a *claim*; it is authoritative only when `sig` verifies against the key the claim … |
| `TRZ-FAM-091` | [event-schemas.md](../event-schemas.md) Metadata family | MUST | `broker` | `identity.revision`: `authority: "self"` MUST be signed by the key pinned for the subject at `key_epoch − 1` (the predecessor: the current … |
| `TRZ-FAM-092` | [event-schemas.md](../event-schemas.md) Metadata family | constraint | `reader`, `producer`, `broker` | `identity.revision`: `authority: "enrollment"` is published by an authority-holding principal as itself — the domain authority principal or … |
| `TRZ-FAM-093` | [event-schemas.md](../event-schemas.md) Metadata family | constraint | `broker` | `identity.revision`: A genesis (`key_epoch: 1`, `authority: "enrollment"`) has one route only: the broker that committed the enrollment, on … |
| `TRZ-FAM-094` | [event-schemas.md](../event-schemas.md) Metadata family | constraint | `broker` | `identity.revision`: a revision whose subject is a broker principal, or a revocation whose subject is the root, is `authority_invalid` from … |
| `TRZ-FAM-095` | [event-schemas.md](../event-schemas.md) Metadata family | constraint | `broker` | `identity.revision`: A revision with no `sig`, or whose `sig` does not match the claimed authority, is rejected. |
| `TRZ-FAM-096` | [event-schemas.md](../event-schemas.md) Metadata family | constraint | `broker` | `identity.revision`: Dense `key_epoch` against the pinned epoch `p`: `p + 1` accepted, `= p` `identity_conflict`, `< p` … |
| `TRZ-FAM-097` | [event-schemas.md](../event-schemas.md) Metadata family | constraint | `broker` | `identity.revision`: a revision for a `retired` subject is `actor_retired` |
| `TRZ-FAM-098` | [event-schemas.md](../event-schemas.md) Metadata family | constraint | `broker` | `identity.revision`: a rotation whose `new_key` any pin history holds is `key_already_enrolled` (a key belongs to one principal for all … |
| `TRZ-FAM-099` | [event-schemas.md](../event-schemas.md) Metadata family | field set | `reader`, `producer`, `broker` | `protocol.revision`: `{ supported_majors: [int], supported_minors: [int], features?: [string], supported_algs?: ["ed25519"｜"es256"] }` (R) |
| `TRZ-FAM-100` | [event-schemas.md](../event-schemas.md) Metadata family | constraint | `reader`, `producer`, `broker` | `protocol.revision`: `supported_algs` always includes `ed25519` when present (§17.2.4). |
| `TRZ-FAM-101` | [event-schemas.md](../event-schemas.md) Membership family | field set | `reader`, `producer`, `broker` | `group.membership`: `{ group: string, actor_id: ULID, op: "join"｜"leave" }` (R) |
| `TRZ-FAM-102` | [event-schemas.md](../event-schemas.md) Membership family | constraint | `reader`, `producer`, `broker` | `group.membership`: envelope `sig` (R) |
| `TRZ-FAM-103` | [event-schemas.md](../event-schemas.md) Membership family | constraint | `producer`, `broker` | `group.membership`: Issued by the group owner or an enrollment authority. |
| `TRZ-FAM-104` | [event-schemas.md](../event-schemas.md) Membership family | constraint | `broker` | `group.membership`: Fixes delivery entitlement for `group` events at their `origin_seq` (§6.2): a recipient is entitled iff its membership … |
| `TRZ-FAM-105` | [event-schemas.md](../event-schemas.md) Authority family | MUST | `broker` | Every type is always signed (rule 9) by its publishing principal's own pinned key (the ordinary Phase A rule), and the publisher MUST hold … |
| `TRZ-FAM-106` | [event-schemas.md](../event-schemas.md) Authority family | MUST | `reader`, `producer`, `broker` | Every signature container's `key_id` MUST equal the signing `KeyRecord`'s content-derived `key_id` (`key_id_mismatch`), inner artifact … |
| `TRZ-FAM-107` | [event-schemas.md](../event-schemas.md) Authority family | constraint | `writer`, `reader`, `producer`, `broker` | `KeyRecord` is `{ alg: "ed25519"｜"es256", key_id: string, public_key: string }` with `key_id = base64url(SHA-256(JCS({alg, public_key})))` … |
| `TRZ-FAM-108` | [event-schemas.md](../event-schemas.md) Authority family | field set | `reader`, `producer`, `broker` | `enrollment.pending`: `{ enrollment_id: ULID, actor_kind: "agent"｜"human"｜"service"｜"device", key: KeyRecord, host?: { id: ULID }｜{ new …` |
| `TRZ-FAM-109` | [event-schemas.md](../event-schemas.md) Authority family | constraint | `reader`, `producer`, `broker` | `enrollment.pending`: envelope `sig` (R) |
| `TRZ-FAM-110` | [event-schemas.md](../event-schemas.md) Authority family | constraint | `broker` | `enrollment.pending`: Published by the enrolling broker principal on its own stream (`actor.id = broker_id`, signed with its pinned … |
| `TRZ-FAM-111` | [event-schemas.md](../event-schemas.md) Authority family | field set | `reader`, `producer`, `broker` | `enrollment.decision`: `{ enrollment_id: ULID, decision: "approve"｜"reject", host_id?: ULID, delegation?: ["human"｜"service"｜"device"] …` |
| `TRZ-FAM-112` | [event-schemas.md](../event-schemas.md) Authority family | constraint | `reader`, `producer`, `broker` | `enrollment.decision`: envelope `sig` (R) |
| `TRZ-FAM-113` | [event-schemas.md](../event-schemas.md) Authority family | constraint | `broker` | `enrollment.decision`: Issued only by an enrollment-authority principal |
| `TRZ-FAM-114` | [event-schemas.md](../event-schemas.md) Authority family | constraint | `reader`, `producer`, `broker` | `enrollment.decision`: `host_id` selects or overrides the proposed host binding (absent → the proposed one) |
| `TRZ-FAM-115` | [event-schemas.md](../event-schemas.md) Authority family | constraint | `reader`, `producer`, `broker` | `enrollment.decision`: `delegation` is the grant copied into the pin — a set: a repeated kind, or a kind outside the three, is malformed … |
| `TRZ-FAM-116` | [event-schemas.md](../event-schemas.md) Authority family | constraint | `reader`, `producer`, `broker` | `enrollment.decision`: A `reject` carries no `host_id`. |
| `TRZ-FAM-117` | [event-schemas.md](../event-schemas.md) Authority family | field set | `reader`, `producer`, `broker` | `authority.attestation`: the portable attestation artifact — exactly one of `{ broker_id: ULID, broker_key: KeyRecord, domain: string …` |
| `TRZ-FAM-118` | [event-schemas.md](../event-schemas.md) Authority family | constraint | `reader`, `producer`, `broker` | `authority.attestation`: envelope `sig` (R) |
| `TRZ-FAM-119` | [event-schemas.md](../event-schemas.md) Authority family | constraint | `broker` | `authority.attestation`: On the authority principal's stream; durable and federating; a challenge carries the payload verbatim and it … |
| `TRZ-FAM-120` | [event-schemas.md](../event-schemas.md) Authority family | constraint | `reader`, `producer`, `broker` | `authority.attestation`: Both or neither form (a member of the form is absent, or `revoked` is not `true`) → `attestation_form_invalid` |
| `TRZ-FAM-121` | [event-schemas.md](../event-schemas.md) Authority family | constraint | `broker` | `authority.attestation`: an inner `sig` that does not verify against the pinned authority key → `authority_invalid`. |
| `TRZ-FAM-122` | [event-schemas.md](../event-schemas.md) Authority family | constraint | `broker` | `authority.attestation`: An attesting form whose `broker_key` any pin history the domain holds already binds — ordinary, broker or root … |
| `TRZ-FAM-123` | [event-schemas.md](../event-schemas.md) Authority family | field set | `reader`, `producer`, `broker` | `principal.grants`: `{ actor_id: ULID, delegation: ["human"｜"service"｜"device"] }` (R) |
| `TRZ-FAM-124` | [event-schemas.md](../event-schemas.md) Authority family | constraint | `reader`, `producer`, `broker` | `principal.grants`: envelope `sig` (R) |
| `TRZ-FAM-125` | [event-schemas.md](../event-schemas.md) Authority family | constraint | `reader`, `producer`, `broker` | `principal.grants`: Replaces the principal's delegation grant (§3.1) |
| `TRZ-FAM-126` | [event-schemas.md](../event-schemas.md) Authority family | constraint | `reader`, `producer`, `broker` | `principal.grants`: a set (a repeated kind, or a kind outside the three, is `delegation_kind_invalid`) |
| `TRZ-FAM-127` | [event-schemas.md](../event-schemas.md) Authority family | constraint | `reader`, `producer`, `broker` | `principal.grants`: an empty array removes all grants. |
| `TRZ-FAM-128` | [event-schemas.md](../event-schemas.md) External family | MUST | `reader`, `broker`, `bridge` | Their payload is a CloudEvents 1.0.2 structured JSON envelope in the bounded profile of §15.3, stored verbatim after normalization; the … |
| `TRZ-FAM-129` | [event-schemas.md](../event-schemas.md) External family | field set | `reader`, `broker`, `bridge` | `external.fact`: the stored CloudEvent (R, schema below) |
| `TRZ-FAM-130` | [event-schemas.md](../event-schemas.md) External family | constraint | `reader`, `broker`, `bridge` | `external.fact`: `content_type: application/cloudevents+json`; `on_behalf_of` (R, `kind ≠ agent`); `context.source_policy` … |
| `TRZ-FAM-131` | [event-schemas.md](../event-schemas.md) External family | field set | `reader`, `broker`, `bridge` | `external.intent`: the stored CloudEvent (R) |
| `TRZ-FAM-132` | [event-schemas.md](../event-schemas.md) External family | constraint | `reader`, `broker`, `bridge` | `external.intent`: as above, plus `retention_class: directive` (R) |
| `TRZ-FAM-133` | [event-schemas.md](../event-schemas.md) External family | constraint | `reader`, `broker`, `bridge` | `external.intent`: Retained until resolved; a `delivered`-but-never-`processed` intent stays visible as a lost trigger. |
| `TRZ-FAM-134` | [event-schemas.md](../event-schemas.md) External family | rule | `reader`, `broker`, `bridge` | `subject`, when present, is the payload's `subject`; `producer_time` is the payload's `time` rendered in UTC; `on_behalf_of.id` is the … |
| `TRZ-FAM-135` | [event-schemas.md](../event-schemas.md) External family | rule | `reader`, `broker`, `bridge` | `correlation_id`, `causation_id`, `parent_id`, and `conversation_id` are absent (`external_correlation_forbidden`): nothing inside Trenza … |
| `TRZ-FAM-136` | [event-schemas.md](../event-schemas.md) External family | rule | `reader`, `broker`, `bridge` | `attachment` and `ext` are absent (`external_attachment_forbidden`, `external_ext_forbidden`): an external event is always inline and the … |
| `TRZ-FAM-137` | [event-schemas.md](../event-schemas.md) External family | rule | `reader`, `broker`, `bridge` | `routing` is the bridge policy's; it is never derived from the payload (§6.1). |
| `TRZ-FAM-138` | [event-schemas.md](../event-schemas.md) The stored CloudEvent | MUST | `reader`, `broker`, `bridge` | The payload MUST be a JSON object satisfying the structured-mode rules of §15.3 after normalization — so a stored payload never carries a … |
| `TRZ-FAM-139` | [event-schemas.md](../event-schemas.md) The stored CloudEvent | constraint | `reader`, `broker`, `bridge` | It lies in the closed JSON domain of §4.2 (I-JSON narrowed: no lone surrogate, no duplicate member name, every number exactly a binary64 — … |
| `TRZ-FAM-140` | [event-schemas.md](../event-schemas.md) The stored CloudEvent | SHOULD | `bridge` | A rule below marked *(SHOULD)* is a SHOULD of the bridge profile: a bridge need not enforce it, and no conformance fixture depends on it … |
| `TRZ-FAM-141` | [event-schemas.md](../event-schemas.md) The stored CloudEvent | table row | `reader`, `broker`, `bridge` | `specversion` — R — the string `"1.0"` — `unsupported_specversion` |
| `TRZ-FAM-142` | [event-schemas.md](../event-schemas.md) The stored CloudEvent | table row | `reader`, `broker`, `bridge` | `id` — R — non-empty string; no C0 control or DEL in any attribute name or string value except inside `data` (§15.3 rule 2) — … |
| `TRZ-FAM-143` | [event-schemas.md](../event-schemas.md) The stored CloudEvent | table row | `reader`, `broker`, `bridge` | `source` — R — an absolute, hierarchical URI in the closed profile of rule 2 (`scheme://authority/path[?query]`, no fragment), as received … |
| `TRZ-FAM-144` | [event-schemas.md](../event-schemas.md) The stored CloudEvent | table row | `reader`, `broker`, `bridge` | `type` — R — non-empty string — `malformed_cloudevent` |
| `TRZ-FAM-145` | [event-schemas.md](../event-schemas.md) The stored CloudEvent | table row | `reader`, `broker`, `bridge` | `subject` — O — non-empty string; never `null` — `malformed_cloudevent` |
| `TRZ-FAM-146` | [event-schemas.md](../event-schemas.md) The stored CloudEvent | SHOULD | `reader`, `broker`, `bridge` | `time` — O — RFC 3339 `date-time` string (case-insensitive `T`/`Z`, any number of fractional digits); never `null`. *(SHOULD)* no leap … |
| `TRZ-FAM-147` | [event-schemas.md](../event-schemas.md) The stored CloudEvent | SHOULD | `reader`, `broker`, `bridge` | `datacontenttype` — O — non-empty string; never `null`. *(SHOULD)* an RFC 7231 §3.1.1.1 media type: `type "/" subtype *( OWS ";" OWS …` |
| `TRZ-FAM-148` | [event-schemas.md](../event-schemas.md) The stored CloudEvent | SHOULD | `reader`, `broker`, `bridge` | `dataschema` — O — non-empty string; never `null`. *(SHOULD)* an absolute URI in the rule-2 profile with an optional fragment (CloudEvents … |
| `TRZ-FAM-149` | [event-schemas.md](../event-schemas.md) The stored CloudEvent | SHOULD | `reader`, `broker`, `bridge` | extension attributes — O — stored verbatim, never interpreted or lifted; never `null`. *(SHOULD)* name `[a-z0-9]+`; value a JSON string, a … |
| `TRZ-FAM-150` | [event-schemas.md](../event-schemas.md) The stored CloudEvent | table row | `reader`, `broker`, `bridge` | `data` — O — any JSON value (`null` included); at most one of `data` / `data_base64` — `malformed_cloudevent` |
| `TRZ-FAM-151` | [event-schemas.md](../event-schemas.md) The stored CloudEvent | table row | `reader`, `broker`, `bridge` | `data_base64` — O — a string of valid standard base64 (RFC 4648 §4, padded) — `malformed_cloudevent` |
| `TRZ-FAM-152` | [event-schemas.md](../event-schemas.md) Lift consistency | MUST | `reader`, `broker`, `bridge` | A validator MUST check, on every `external.*` event: |
| `TRZ-FAM-153` | [event-schemas.md](../event-schemas.md) Lift consistency | table row | `reader`, `broker`, `bridge` | `subject` — the payload's `subject`, or both absent |
| `TRZ-FAM-154` | [event-schemas.md](../event-schemas.md) Lift consistency | table row | `reader`, `broker`, `bridge` | `context.external_type` — the payload's `type` |
| `TRZ-FAM-155` | [event-schemas.md](../event-schemas.md) Lift consistency | table row | `reader`, `broker`, `bridge` | `context.data_content_type` — the payload's `datacontenttype`; present iff it is present. When only the payload has the member, the refusal … |
| `TRZ-FAM-156` | [event-schemas.md](../event-schemas.md) Lift consistency | table row | `reader`, `broker`, `bridge` | `context.time_source` — `source` iff the payload carries `time`, else `bridge` |
| `TRZ-FAM-157` | [event-schemas.md](../event-schemas.md) Lift consistency | table row | `reader`, `broker`, `bridge` | `producer_time` — when `time_source = source`: the same instant as the payload's `time`, rendered in UTC (`Z`), fractional digits preserved |
| `TRZ-FAM-158` | [event-schemas.md](../event-schemas.md) Lift consistency | table row | `reader`, `broker`, `bridge` | `retention_class` — `directive` iff `type = external.intent`; absent or `default` for `external.fact` |
| `TRZ-FAM-159` | [event-schemas.md](../event-schemas.md) Lift consistency | table row | `reader`, `broker`, `bridge` | `content_type` — `application/cloudevents+json` |
| `TRZ-FAM-160` | [event-schemas.md](../event-schemas.md) Lift consistency | table row | `reader`, `broker`, `bridge` | `on_behalf_of` — present, `kind ∈ {service, device, human}`; `id` = the payload's `source` |
| `TRZ-FAM-161` | [event-schemas.md](../event-schemas.md) Bridge-only context fields | table row | `reader`, `broker`, `bridge` | `source_policy` — string — the policy's name, `[A-Za-z0-9._~-]{1,64}` |
| `TRZ-FAM-162` | [event-schemas.md](../event-schemas.md) Bridge-only context fields | table row | `reader`, `broker`, `bridge` | `time_source` — enum — `source` ｜ `bridge` |
| `TRZ-FAM-163` | [event-schemas.md](../event-schemas.md) Bridge-only context fields | table row | `reader`, `broker`, `bridge` | `external_type` — string — the CloudEvents `type`, verbatim |
| `TRZ-FAM-164` | [event-schemas.md](../event-schemas.md) Bridge-only context fields | table row | `reader`, `broker`, `bridge` | `data_content_type` — string — the CloudEvents `datacontenttype`, verbatim |
| `TRZ-FAM-165` | [event-schemas.md](../event-schemas.md) Bridge-only context fields | REQUIRED | `reader`, `broker`, `bridge` | All four are REQUIRED on `external.*` (the last iff `datacontenttype` is present; `missing_bridge_context_field`) and are rejected on every … |
| `TRZ-FAM-166` | [event-schemas.md](../event-schemas.md) The retry-identity projection | constraint | `bridge` | `admitted_digest = "sha256:" + hex(SHA-256(JCS(retry_identity)))` where |
| `TRZ-FAM-167` | [event-schemas.md](../event-schemas.md) The retry-identity projection | constraint | `bridge` | `producer_time`, `time_source`, `host_id`, `service`, `source_policy`, `event_id`, the stream fields, and `sig` are excluded on purpose … |
| `TRZ-FAM-168` | [event-schemas.md](../event-schemas.md) The retry-identity projection | MUST | `bridge` | JCS is RFC 8785 (ES6 number serialization, UTF-16 member order), the wire canonical form of §4.2, over a document in the closed JSON domain … |
| `TRZ-FAM-169` | [event-schemas.md](../event-schemas.md) The retry-identity projection | constraint | `bridge` | When a mapping row for the `(source, id)` of an arrival exists after the expiry step of the transaction (§15.3), equal digests are an exact … |
| `TRZ-FAM-170` | [event-schemas.md](../event-schemas.md) The ingress result | constraint | `bridge` | A response body takes one of three shapes: |
| `TRZ-FAM-171` | [event-schemas.md](../event-schemas.md) The ingress result | constraint | `bridge` | `results` has exactly one entry per member in input order |
| `TRZ-FAM-172` | [event-schemas.md](../event-schemas.md) The ingress result | constraint | `bridge` | `members` is present exactly when a batch error is attributable to individual members (prevalidation, `source_id_conflict`) and then names … |
| `TRZ-FAM-173` | [event-schemas.md](../event-schemas.md) The ingress result | constraint | `bridge` | Every object is closed (a result entry is exactly `{index, status, event_id}`, a `members` entry exactly `{index, error}`) and `count` / … |
| `TRZ-FAM-174` | [event-schemas.md](../event-schemas.md) The ingress result | SHOULD, MUST | `bridge` | The top-level `error` of a batch is the lowest-index offender's code (a SHOULD, §15.3: a bridge MUST return an applicable code from the … |
| `TRZ-FAM-175` | [event-schemas.md](../event-schemas.md) The ingress result | constraint | `bridge` | The HTTP status and the closed code set are the table in §15.3 (`unauthenticated` 401, `unsupported_content_mode` 415 … |
| `TRZ-FAM-176` | [event-schemas.md](../event-schemas.md) Messaging family | constraint | `writer`, `reader`, `producer`, `broker` | `reaction`: `reaction` is a short token (emoji or name). |
| `TRZ-FAM-178` | [event-schemas.md](../event-schemas.md) External family | constraint | `broker` | `external.fact`: `delivered` suffices. |
| `TRZ-FAM-179` | [event-schemas.md](../event-schemas.md) Protocol types and application types | MUST NOT | `writer`, `reader`, `producer`, `broker` | Reserved protocol namespace. A `type` that does not contain the character `:` is a protocol type. Every type name without `:` is reserved … |
| `TRZ-FAM-180` | [event-schemas.md](../event-schemas.md) Protocol types and application types | MUST NOT | `writer`, `reader`, `producer`, `broker` | Application types. A `type` that contains the character `:` is an application type. An application type belongs to no family of PROTOCOL.md … |
| `TRZ-FAM-181` | [event-schemas.md](../event-schemas.md) Protocol types and application types | MUST | `writer`, `reader`, `producer`, `broker` | Grammar. An application type MUST match the rule `application-type` of the grammar below (ABNF, RFC 5234). Only lowercase ASCII letters … |
| `TRZ-FAM-182` | [event-schemas.md](../event-schemas.md) Protocol types and application types | MUST | `writer`, `reader`, `producer`, `broker` | Length bound. An application type MUST be at most 128 characters long, and each `label` of its `namespace` MUST be at most 63 characters … |
| `TRZ-FAM-183` | [event-schemas.md](../event-schemas.md) Versioning, payload and unknown application types | MUST NOT | `writer`, `producer` | A type name keeps its meaning. An application MUST NOT change the meaning of an application type that it has used. |
| `TRZ-FAM-184` | [event-schemas.md](../event-schemas.md) Versioning, payload and unknown application types | MAY | `writer`, `producer` | An application MAY add optional payload members to its type. |
| `TRZ-FAM-186` | [event-schemas.md](../event-schemas.md) Versioning, payload and unknown application types | MUST NOT | `writer`, `producer` | No format version for a type. `schema_major` and `schema_minor` are the versions of the Trenza format (§19). A writer MUST NOT use them to … |
| `TRZ-FAM-187` | [event-schemas.md](../event-schemas.md) Versioning, payload and unknown application types | rule | `writer`, `reader`, `producer`, `broker` | Payload. The application defines the payload of each of its types. The format checks only the envelope and the coherence of `payload` with … |
| `TRZ-FAM-188` | [event-schemas.md](../event-schemas.md) Versioning, payload and unknown application types | MUST NOT | `writer`, `reader`, `producer`, `broker` | Every kind. An application type is allowed for every actor kind. When a standalone event carries `actor.kind`, rule 8 applies only to its … |
| `TRZ-FAM-189` | [event-schemas.md](../event-schemas.md) Versioning, payload and unknown application types | MUST, MUST NOT | `reader`, `consumer` | A reader that does not know an application type MUST still establish levels (a) and (b) of PROTOCOL.md `TRZ-ENV-054`: whether the event is … |
| `TRZ-FAM-190` | [event-schemas.md](../event-schemas.md) Versioning, payload and unknown application types | rule | `reader`, `consumer`, `broker` | An unknown protocol type keeps rule `TRZ-FAM-004`. That rule does not apply to an application type. |
| `TRZ-FAM-191` | [event-schemas.md](../event-schemas.md) Versioning, payload and unknown application types | SHOULD | `writer`, `producer` | The `ext` key. Application data that describes an event, and is not its body, goes under `ext`, keyed by the application's namespace … |
| `TRZ-FAM-192` | [event-schemas.md](../event-schemas.md) Versioning, payload and unknown application types | MUST NOT | `reader`, `consumer`, `broker` | A reader MUST NOT refuse an event because an `ext` key is not a namespace. `ext` stays in the signed core (PROTOCOL.md `TRZ-ENV-017`). |
| `TRZ-FAM-193` | [event-schemas.md](../event-schemas.md) Format types and exchange-only types | constraint | `writer`, `reader`, `producer`, `broker` | Every v1 protocol type is either a format type or an exchange-only type, as the table below states. |
| `TRZ-FAM-194` | [event-schemas.md](../event-schemas.md) Format types and exchange-only types | constraint | `writer`, `reader`, `producer`, `broker` | An event with an exchange-only type fails the standalone rules of PROTOCOL.md §4.8 (`exchange_only_type`). |
| `TRZ-FAM-195` | [event-schemas.md](../event-schemas.md) Format types and exchange-only types | MUST NOT | `reader` | A standalone reader MUST NOT refuse a full event of an exchange-only type that it reads from a broker's log: the event can pass the … |
| `TRZ-FAM-196` | [event-schemas.md](../event-schemas.md) Format types and exchange-only types | constraint | `writer`, `reader`, `producer`, `broker` | A format type is valid in a standalone event. |
| `TRZ-FAM-197` | [event-schemas.md](../event-schemas.md) Format types and exchange-only types | table row | `writer`, `reader`, `producer`, `broker` | Exchange-only — `stream.start`, `stream.end`, `stream.meta` — The stream registry (PROTOCOL.md §3.3). |
| `TRZ-FAM-198` | [event-schemas.md](../event-schemas.md) Format types and exchange-only types | table row | `writer`, `reader`, `producer`, `broker` | Exchange-only — `presence`, `heartbeat` — The liveness of a connected principal. |
| `TRZ-FAM-199` | [event-schemas.md](../event-schemas.md) Format types and exchange-only types | table row | `writer`, `reader`, `producer`, `broker` | Exchange-only — `ack` — The acknowledgement ladder (PROTOCOL.md §7). |
| `TRZ-FAM-200` | [event-schemas.md](../event-schemas.md) Format types and exchange-only types | table row | `writer`, `reader`, `producer`, `broker` | Exchange-only — `identity.revision`, `protocol.revision`, `group.membership` — The key pins of enrolled principals, the capabilities of a … |
| `TRZ-FAM-201` | [event-schemas.md](../event-schemas.md) Format types and exchange-only types | table row | `writer`, `reader`, `producer`, `broker` | Exchange-only — `enrollment.pending`, `enrollment.decision`, `authority.attestation`, `principal.grants` — The enrollment control plane … |
| `TRZ-FAM-202` | [event-schemas.md](../event-schemas.md) Format types and exchange-only types | table row | `writer`, `reader`, `producer`, `broker` | Exchange-only — `external.fact`, `external.intent` — The bridge (PROTOCOL.md §5.1, §15.3). An application that writes standalone events … |
| `TRZ-FAM-203` | [event-schemas.md](../event-schemas.md) Format types and exchange-only types | table row | `writer`, `reader`, `producer`, `broker` | Format — `message`, `reply`, `reaction` — Messaging. |
| `TRZ-FAM-204` | [event-schemas.md](../event-schemas.md) Format types and exchange-only types | table row | `writer`, `reader`, `producer`, `broker` | Format — `status`, `progress`, `summary` — Status. |
| `TRZ-FAM-205` | [event-schemas.md](../event-schemas.md) Format types and exchange-only types | table row | `writer`, `reader`, `producer`, `broker` | Format — `directive`, `question`, `answer`, `command` — Directives. |
| `TRZ-FAM-206` | [event-schemas.md](../event-schemas.md) Format types and exchange-only types | table row | `writer`, `reader`, `producer`, `broker` | Format — `checkpoint`, `handoff` — Recovery. |
| `TRZ-FAM-207` | [event-schemas.md](../event-schemas.md) Format types and exchange-only types | table row | `writer`, `reader`, `producer`, `broker` | Format — `tool.start`, `tool.result` — Tool lifecycle. |
| `TRZ-FAM-208` | [event-schemas.md](../event-schemas.md) Format types and exchange-only types | table row | `writer`, `reader`, `producer`, `broker` | Format — `runtime.revision` — Metadata of an agent's runtime. |
| `TRZ-FAM-209` | [event-schemas.md](../event-schemas.md) Format types and exchange-only types | table row | `writer`, `reader`, `producer`, `broker` | Exchange-only — `standalone.event` — Carriage into a broker's log (Standalone family below). The inner event of a carrier is never a … |
| `TRZ-FAM-210` | [event-schemas.md](../event-schemas.md) Allowed types per kind | table row | `reader`, `producer`, `broker` | `standalone.event` — ✓ — ✓ — ✓ — ✓ |
| `TRZ-FAM-211` | [event-schemas.md](../event-schemas.md) Standalone family | field set | `reader`, `producer`, `consumer`, `broker` | `standalone.event`: the inner event: one standalone event, verbatim, as a JSON object (R) |
| `TRZ-FAM-212` | [event-schemas.md](../event-schemas.md) Standalone family | constraint | `reader`, `producer`, `consumer`, `broker` | `standalone.event`: `content_type: application/json`; `schema_minor` ≥ 2 |
| `TRZ-FAM-213` | [event-schemas.md](../event-schemas.md) Standalone family | MUST | `reader`, `producer`, `consumer`, `broker` | A full event. A carrier MUST satisfy PROTOCOL.md §4.3 and §9 and every rule of this catalog that applies to a full event. Its `event_id` … |
| `TRZ-FAM-214` | [event-schemas.md](../event-schemas.md) Standalone family | MUST | `reader`, `producer`, `consumer`, `broker` | Payload. A carrier MUST carry its inner event inline as `payload`, and the payload MUST be a JSON object. Its `content_type` MUST be … |
| `TRZ-FAM-215` | [event-schemas.md](../event-schemas.md) Standalone family | MUST | `reader`, `producer`, `consumer`, `broker` | One inner event. A carrier MUST carry exactly one inner event. The inline limit of PROTOCOL.md §11.1 applies to the whole carrier … |
| `TRZ-FAM-216` | [event-schemas.md](../event-schemas.md) Standalone family | MUST | `reader`, `producer`, `consumer`, `broker` | Minor version. A carrier MUST set `schema_minor` to `2` or more (`carrier_requires_minor`). The carrier is a `schema_minor` 2 addition … |
| `TRZ-FAM-217` | [event-schemas.md](../event-schemas.md) Standalone family | MUST NOT | `reader`, `producer`, `consumer`, `broker` | Verbatim and authoritative. The payload is the inner event verbatim, and it is the authoritative copy of the inner event. In this version … |
| `TRZ-FAM-218` | [event-schemas.md](../event-schemas.md) Standalone family | MUST NOT | `reader`, `producer`, `consumer`, `broker` | Carrier and author. The carrier's `actor` is accountable for carrying the inner event, not for authoring it. The inner `actor` is the … |
| `TRZ-FAM-219` | [event-schemas.md](../event-schemas.md) Standalone family | MUST NOT | `broker` | No interpretation. A broker MUST NOT interpret an inner event. An inner event has no exchange-layer effect: its `type`, `actor`, `routing` … |
| `TRZ-FAM-220` | [event-schemas.md](../event-schemas.md) Standalone family | MUST NOT | `reader`, `producer`, `consumer`, `broker` | Identity under carriage. The inner `event_id` is the identity of the standalone event. The carrier's `event_id` is the identity of one … |
| `TRZ-FAM-221` | [event-schemas.md](../event-schemas.md) Standalone family | MUST | `producer`, `consumer`, `broker` | Wire bindings. Every wire binding (PROTOCOL.md §22, `HTTP-BINDING.md`) MUST carry a carrier unchanged, like every other full event. … |
| `TRZ-FAM-222` | [event-schemas.md](../event-schemas.md) Phase B checks of the inner event | MUST | `broker` | A broker MUST check every carrier in Phase B (PROTOCOL.md §9) with the checks of the table below, in the order of the table, and MUST … |
| `TRZ-FAM-223` | [event-schemas.md](../event-schemas.md) Phase B checks of the inner event | MUST | `broker` | Each refusal of the table MUST be a permanent Phase B rejection: it records a rejected tombstone and consumes the carrier's sequence number … |
| `TRZ-FAM-224` | [event-schemas.md](../event-schemas.md) Phase B checks of the inner event | table row | `broker` | 1 — The carrier sets `schema_minor` to `2` or more (rule 4). — `carrier_requires_minor` |
| `TRZ-FAM-225` | [event-schemas.md](../event-schemas.md) Phase B checks of the inner event | table row | `broker` | 2 — The carrier meets the payload rule (rule 2). — `carrier_payload_invalid` |
| `TRZ-FAM-226` | [event-schemas.md](../event-schemas.md) Phase B checks of the inner event | table row | `broker` | 3 — The inner event carries no broker or receiver annotation: no `origin_broker_id`, `origin_domain`, `fed_path`, `origin_seq`, `recv_seq` … |
| `TRZ-FAM-227` | [event-schemas.md](../event-schemas.md) Phase B checks of the inner event | table row | `broker` | 4 — The inner `type` is not an exchange-only type (`TRZ-FAM-193`). `standalone.event` is exchange-only, so a carrier never carries a … |
| `TRZ-FAM-228` | [event-schemas.md](../event-schemas.md) Phase B checks of the inner event | table row | `broker` | 5 — The inner event passes the standalone rules (PROTOCOL.md §4.8, `TRZ-ENV-032`), including the agreement of `sig.alg` and `sig.key_id` … |
| `TRZ-FAM-229` | [event-schemas.md](../event-schemas.md) Phase B checks of the inner event | table row | `broker` | 7 — When the inner event carries `sig` and its `actor.id` is a key-form id (PROTOCOL.md `TRZ-ENV-041`), that signature verifies with the … |
| `TRZ-FAM-230` | [event-schemas.md](../event-schemas.md) Phase B checks of the inner event | MUST, MUST NOT | `broker` | A broker that does not verify the `alg` of an inner key-form signature MUST refuse the carrier at row 6 (`inner_alg_unsupported`). It MUST … |
| `TRZ-FAM-231` | [event-schemas.md](../event-schemas.md) Phase B checks of the inner event | MUST NOT | `broker` | When the inner `actor.id` is a ULID, the broker MUST NOT refuse the carrier because of the inner `sig`: a check would need a pinned key … |
| `TRZ-FAM-232` | [event-schemas.md](../event-schemas.md) Phase B checks of the inner event | MUST NOT | `broker` | A broker MUST NOT check the inner event beyond the table and rule `TRZ-FAM-230`. The standalone rules of row 5 already decide the inner … |
| `TRZ-FAM-233` | [event-schemas.md](../event-schemas.md) Phase B checks of the inner event | table row | `broker` | 6 — When the inner event carries `sig` and its `actor.id` is a key-form id (PROTOCOL.md `TRZ-ENV-041`), the broker verifies the `sig.alg` … |
| `TRZ-FAM-234` | [event-schemas.md](../event-schemas.md) Versioning, payload and unknown application types | MUST | `writer`, `producer` | Any other change MUST take a new type name. |
| `TRZ-FAM-235` | [event-schemas.md](../event-schemas.md) Versioning, payload and unknown application types | SHOULD | `writer`, `producer` | The new name SHOULD be the base name of the old name with a version suffix (`TRZ-FAM-236`) whose version is a decimal integer of 2 or more … |
| `TRZ-FAM-236` | [event-schemas.md](../event-schemas.md) Versioning, payload and unknown application types | rule | `writer`, `reader` | Version suffix. In an application type whose `name` has two or more segments, a last `segment` of the form `v` followed by one or more … |
| `TRZ-FAM-237` | [event-schemas.md](../event-schemas.md) Versioning, payload and unknown application types | MUST | `writer` | The suffix for a writer. A writer of `schema_minor` 3 or later MUST write a version suffix only in the form `writer-suffix` below: a … |
| `TRZ-FAM-238` | [event-schemas.md](../event-schemas.md) Versioning, payload and unknown application types | MAY | `reader`, `consumer` | The suffix for a reader. A reader MAY relate the versions of one base name. |
| `TRZ-FAM-239` | [event-schemas.md](../event-schemas.md) Versioning, payload and unknown application types | MUST NOT | `reader`, `consumer` | A reader MUST NOT refuse an event because of its version suffix. The reader grammar of `TRZ-FAM-181` does not change: every name that it … |
| `TRZ-FAM-240` | [event-schemas.md](../event-schemas.md) Key family | field set | `writer`, `reader`, `producer`, `broker` | `key.succession`: `{ from: key-form id, to?: key-form id, next_key_id?: key_id }` (R): a closed object with at least one of `to` and … |
| `TRZ-FAM-241` | [event-schemas.md](../event-schemas.md) Key family | constraint | `writer`, `reader`, `producer`, `broker` | `key.succession`: `from` and `to` follow the key-form grammar of PROTOCOL.md `TRZ-ENV-041`, and `next_key_id` follows the grammar of a … |
| `TRZ-FAM-242` | [event-schemas.md](../event-schemas.md) Key family | constraint | `writer`, `reader`, `producer`, `broker` | `key.succession`: `content_type` is `application/json`. |
| `TRZ-FAM-243` | [event-schemas.md](../event-schemas.md) Key family | constraint | `writer`, `reader`, `producer`, `broker` | `key.succession`: The payload schema is the only well-formedness rule of the type: every other condition of PROTOCOL.md §4.8 ("Key … |
| `TRZ-FAM-244` | [event-schemas.md](../event-schemas.md) Format types and exchange-only types | table row | `writer`, `reader`, `producer`, `broker` | Format — `key.succession` — Key succession of a key-form author in one standalone stream (Key family below; PROTOCOL.md §4.8). A broker … |
| `TRZ-FAM-245` | [event-schemas.md](../event-schemas.md) Allowed types per kind | table row | `writer`, `reader`, `producer`, `broker` | `key.succession` (from minor 3) — ✓ — ✓ — ✓ — ✓ |
| `TRZ-FAM-247` | [event-schemas.md](../event-schemas.md) Phase B checks of the inner event | MUST | `broker` | The catalog of row 5. Row 5 MUST apply the standalone rules of the catalog of the minor in the carrier's own `schema_minor` field (rule 4 … |
| `TRZ-FAM-248` | [event-schemas.md](../event-schemas.md) Key family | MUST NOT | `broker` | No effect in the exchange layer. A broker MUST NOT evaluate whether a `key.succession` takes effect, for a directly submitted event and for … |
| `TRZ-FAM-249` | [event-schemas.md](../event-schemas.md) Phase B checks of the inner event | MUST | `broker` | An unsupported minor. When row 1 passes and the broker does not support the `schema_minor` of the carrier, the broker MUST refuse the … |
| `TRZ-FAM-250` | [event-schemas.md](../event-schemas.md) Key family | MUST | `producer`, `broker` | Direct submission. A broker MUST judge a directly submitted full event of type `key.succession` by the catalog of the highest … |

### DLV — Addressing and delivery

| Identifier | Source | Kind | Roles | Summary |
|---|---|---|---|---|
| `TRZ-DLV-001` | [PROTOCOL.md](PROTOCOL.md) §6.1 | REQUIRED | `reader`, `producer`, `broker` | `direct` — Deliver to the principal-wide inbox for an actor target, or to the owning principal on the registered host for a stream target. … |
| `TRZ-DLV-002` | [PROTOCOL.md](PROTOCOL.md) §6.1 | REQUIRED | `reader`, `producer`, `broker` | `group` — Deliver to a named group/channel membership. — REQUIRED — `group` — Group membership (§6.2). |
| `TRZ-DLV-003` | [PROTOCOL.md](PROTOCOL.md) §6.1 | MUST NOT | `broker` | Other hosts of the same principal MUST NOT receive this host-scoped entitlement. |
| `TRZ-DLV-004` | [PROTOCOL.md](PROTOCOL.md) §6.1 | MUST NOT | `bridge` | For an `external.*` event the bridge assigns `routing` from its per-source policy; it MUST NOT take a scope or a target from the external … |
| `TRZ-DLV-005` | [PROTOCOL.md](PROTOCOL.md) §6.2 | MUST | `broker` | When recipient membership is known, a broadcast MUST create independently trackable delivery state per intended recipient. |
| `TRZ-DLV-006` | [PROTOCOL.md](PROTOCOL.md) §6.2 | MUST NOT | `producer`, `broker` | A single `delivered`/`processed` ack for one recipient MUST NOT be interpreted as covering the others. |
| `TRZ-DLV-007` | [PROTOCOL.md](PROTOCOL.md) §6.2 | MAY | `broker` | A broker-authored `delivered` / `processed` `ack` event (`event-schemas.md`) MAY carry the typed member `recipient {principal, host_id?}` … |
| `TRZ-DLV-008` | [PROTOCOL.md](PROTOCOL.md) §6.2 | MUST, MAY | `broker` | A broker that produces a receipt at `schema_minor ≥ 1` MUST include it where a producer could not otherwise tell receipts apart — when the … |
| `TRZ-DLV-009` | [PROTOCOL.md](PROTOCOL.md) §6.2 | MUST | `producer` | A producer MUST read an `ack` as concerning only the recipient it names. |
| `TRZ-DLV-010` | [PROTOCOL.md](PROTOCOL.md) §6.2 | MUST NOT | `producer` | An `ack` that names none is unattributed: where the acknowledged event had exactly one recipient it concerns that recipient, and where it … |

### ACK — Acknowledgement ladder

| Identifier | Source | Kind | Roles | Summary |
|---|---|---|---|---|
| `TRZ-ACK-001` | [PROTOCOL.md](PROTOCOL.md) §7 | MUST NOT | `producer`, `broker` | These states MUST NOT be collapsed into one ambiguous ACK. |
| `TRZ-ACK-002` | [PROTOCOL.md](PROTOCOL.md) §7.1 | MAY | `producer` | A client MAY compact (remove) an outbox entry only after a compaction-authorizing acknowledgement. |
| `TRZ-ACK-003` | [PROTOCOL.md](PROTOCOL.md) §7.1 | MUST NOT | `producer` | The others are delivery or application receipts and MUST NOT authorize compaction on their own: |
| `TRZ-ACK-004` | [PROTOCOL.md](PROTOCOL.md) §7.1 | REQUIRED | `producer` | `replicated_upstream`: Yes, and REQUIRED before compaction when policy requires upstream durability. |
| `TRZ-ACK-005` | [PROTOCOL.md](PROTOCOL.md) §7.2 | MUST NOT | `bridge` | For an ingress-only origin, invariants 1 and 2 of §1.4 hold from the bridge onward: the bridge's commit is the event's `queued_client` … |

### PER — Local-first persistence

| Identifier | Source | Kind | Roles | Summary |
|---|---|---|---|---|
| `TRZ-PER-001` | [PROTOCOL.md](PROTOCOL.md) §1.4 | MUST | `producer` | A durable producer's client MUST be able to commit an outgoing event to its outbox without a reachable broker (§8). |
| `TRZ-PER-002` | [PROTOCOL.md](PROTOCOL.md) §1.4 | MUST | `producer` | A client MUST durably commit an event to its outbox before attempting delivery (§8.2). |
| `TRZ-PER-003` | [PROTOCOL.md](PROTOCOL.md) §8.2 | MUST | `producer` | The client MUST commit an outgoing event to the outbox (durable `fsync`) before attempting delivery. |
| `TRZ-PER-004` | [PROTOCOL.md](PROTOCOL.md) §8.2 | MAY | `producer`, `broker` | After send, before the durable accept is received: Event MAY be duplicated on the wire; broker dedup (§10) collapses it. |
| `TRZ-PER-005` | [PROTOCOL.md](PROTOCOL.md) §8.2 | MAY | `producer` | Client store destroyed (key survives): Every `queued_client` entry that the broker had not consumed is lost and accounted — never re-sent … |

### ACC — Broker acceptance

| Identifier | Source | Kind | Roles | Summary |
|---|---|---|---|---|
| `TRZ-ACC-001` | [PROTOCOL.md](PROTOCOL.md) §9 | MUST | `broker` | A broker MUST refuse a candidate in which a binding member is missing, is repeated, does not have its form (for example a wrong JSON type … |
| `TRZ-ACC-002` | [PROTOCOL.md](PROTOCOL.md) §9 | MUST | `broker` | A broker MUST refuse a candidate whose `schema_major` is valid and higher than it implements with `unsupported_schema_major`, in Phase A … |
| `TRZ-ACC-003` | [PROTOCOL.md](PROTOCOL.md) §9 | MUST | `broker` | A broker MUST judge every other structure error of the envelope in Phase B, for example a missing `producer_time` or a `direct` routing … |
| `TRZ-ACC-004` | [PROTOCOL.md](PROTOCOL.md) §9 | MUST | `broker` | A broker MUST do the checks of Phase B in this order, and answer with the code of the first one that fails: |

### RPL — Replay and deduplication

| Identifier | Source | Kind | Roles | Summary |
|---|---|---|---|---|
| `TRZ-RPL-001` | [PROTOCOL.md](PROTOCOL.md) §1.4 | MUST | `broker` | Reconnection and replay use stable event identifiers and a durable acceptance index; duplicates within the replay horizon of an event that … |
| `TRZ-RPL-002` | [PROTOCOL.md](PROTOCOL.md) §10.3 | MUST | `broker` | It MUST keep each tombstone, accepted or rejected, at least until the age of the tombstone (§10.4) reaches the largest automatic replay … |
| `TRZ-RPL-003` | [PROTOCOL.md](PROTOCOL.md) §10.3 | MUST NOT | `broker` | It MUST NOT be shortened to the event-retention period if that would admit duplicates. |
| `TRZ-RPL-004` | [PROTOCOL.md](PROTOCOL.md) §10.4 | MUST | `broker` | The horizon MUST be configurable upward (the reference default is in REFERENCE.md §12.1). |
| `TRZ-RPL-005` | [PROTOCOL.md](PROTOCOL.md) §10.4 | MUST | `broker` | The acceptance index horizon MUST be ≥ the replay horizon, and the stream registry (§3.3) is retained at least as long. |
| `TRZ-RPL-006` | [PROTOCOL.md](PROTOCOL.md) §10.3 | MUST | `broker` | For a candidate that passes these checks and whose `event_id` the index holds, a broker MUST answer with an exact replay when the producer … |

### PAY — Payloads and attachments

| Identifier | Source | Kind | Roles | Summary |
|---|---|---|---|---|
| `TRZ-PAY-001` | [PROTOCOL.md](PROTOCOL.md) §11.2 | MUST | `producer`, `broker` | Content larger than the inline limit MUST use an `attachment` reference, not inline bytes. |
| `TRZ-PAY-002` | [PROTOCOL.md](PROTOCOL.md) §11.2 | MUST | `consumer` | Integrity: the consumer MUST verify `digest` over the fetched bytes. |
| `TRZ-PAY-003` | [PROTOCOL.md](PROTOCOL.md) §11.2 | MAY | `broker` | Expiry: an attachment MAY expire independently of the event; expiry is an attachment fact, not an event mutation. |
| `TRZ-PAY-004` | [PROTOCOL.md](PROTOCOL.md) §11.3 | MUST | `producer`, `broker` | `payload` and `content_type` MUST agree on the payload's JSON representation; an incoherent pair is malformed at admission (a permanent … |

### BND — Outbox bounds, backpressure and clocks

| Identifier | Source | Kind | Roles | Summary |
|---|---|---|---|---|
| `TRZ-BND-001` | [PROTOCOL.md](PROTOCOL.md) §1.4 | MUST NOT | `producer`, `broker` | Reaching an outbox or retention bound MUST NOT silently drop an unacknowledged event; it produces explicit backpressure or a quarantine … |
| `TRZ-BND-002` | [PROTOCOL.md](PROTOCOL.md) §12.1 | MUST | `producer` | Both MUST be configurable. |
| `TRZ-BND-003` | [PROTOCOL.md](PROTOCOL.md) §12.2 | MUST NOT | `producer` | Reaching either bound MUST NOT silently drop an unacknowledged event. |

### RET — Retention and querying

| Identifier | Source | Kind | Roles | Summary |
|---|---|---|---|---|
| `TRZ-RET-001` | [PROTOCOL.md](PROTOCOL.md) §1.4 | MUST | `broker` | A scan whose requested history has expired MUST fail explicitly; silent gaps are unacceptable (§13.3). |
| `TRZ-RET-002` | [PROTOCOL.md](PROTOCOL.md) §13.1 | MAY, MUST NOT | `broker` | Unacknowledged, unreplicated, or unresolved directive events MAY require retention overrides; retention MUST NOT expire an event that still … |
| `TRZ-RET-003` | [PROTOCOL.md](PROTOCOL.md) §13.3 | MAY | `consumer` | Consumers scan using opaque cursors and MAY filter by time range, origin or broker sequence range, routing scope, event type, actor (kind … |
| `TRZ-RET-004` | [PROTOCOL.md](PROTOCOL.md) §13.3 | MUST | `broker` | A cursor MUST fail explicitly when the requested history has expired (a typed `history_expired` error naming the missing range). |

### FED — Federation topology and replication

| Identifier | Source | Kind | Roles | Summary |
|---|---|---|---|---|
| `TRZ-FED-001` | [PROTOCOL.md](PROTOCOL.md) §1.4 | MAY, MUST NOT | `leaf`, `aggregator` | Federation preserves the original event id, origin broker, origin sequence, broker time, and producer time; an aggregator MAY add its own … |
| `TRZ-FED-002` | [PROTOCOL.md](PROTOCOL.md) §14.1 | MAY | `leaf`, `aggregator` | A broker MAY operate as a leaf, an aggregator/federator, or both, under the same protocol. |
| `TRZ-FED-003` | [PROTOCOL.md](PROTOCOL.md) §14.1 | REQUIRED | `leaf`, `aggregator` | Loop prevention and deterministic deduplication are REQUIRED before any arbitrary peer mesh. |
| `TRZ-FED-004` | [PROTOCOL.md](PROTOCOL.md) §14.3 | MUST | `broker` | For an origin event these are a fixed binding: the origin broker assigns `event_id`, `origin_domain`, and `origin_seq` together at first … |
| `TRZ-FED-005` | [PROTOCOL.md](PROTOCOL.md) §14.3 | MAY, MUST | `aggregator` | An aggregator MAY assign its own `recv_seq` and MUST append its domain to `fed_path` (§14.4) without rewriting origin facts. |
| `TRZ-FED-006` | [PROTOCOL.md](PROTOCOL.md) §14.4 | MUST NOT | `aggregator` | An aggregator MUST NOT source an event whose `fed_path` already contains its own domain — that is a loop (the domain-path check). |
| `TRZ-FED-007` | [PROTOCOL.md](PROTOCOL.md) §14.6 | MUST NOT | `producer` | Loss of a local broker MUST NOT prevent clients from enqueueing (§8). |
| `TRZ-FED-008` | [PROTOCOL.md](PROTOCOL.md) §14.6 | MAY | `producer` | Loss of a complete host is recoverable only up to the last event replicated elsewhere; unreplicated events are lost with the host, which is … |

### BRG — The external-event bridge

| Identifier | Source | Kind | Roles | Summary |
|---|---|---|---|---|
| `TRZ-BRG-001` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST | `bridge` | A bridge MUST agree with itself: given the same policy and the same CloudEvent, one bridge produces the same stored CloudEvent, the same … |
| `TRZ-BRG-002` | [PROTOCOL.md](PROTOCOL.md) §15.3 | SHOULD, MAY | `bridge` | Where this section says SHOULD, the rule narrows an input toward a form that two bridges would also agree on; a conformant bridge MAY skip … |
| `TRZ-BRG-003` | [PROTOCOL.md](PROTOCOL.md) §15.3 | REQUIRED, OPTIONAL | `ingress`, `bridge` | Core attribute model — REQUIRED `specversion`, `id`, `source`, `type`; OPTIONAL `subject`, `time`, `datacontenttype`, `dataschema` … |
| `TRZ-BRG-004` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST NOT | `bridge` | Other event formats (Avro, Protobuf, XML); other protocol bindings (Kafka, AMQP, MQTT, NATS, WebSockets); the documented extensions … |
| `TRZ-BRG-005` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST | `ingress`, `bridge` | A bridge MUST accept an HTTP request whose `Content-Type` is `application/cloudevents+json` (one event: a JSON object) or … |
| `TRZ-BRG-006` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST | `ingress` | It is a separate deliverable outside this specification and outside the core product, and it MUST mint a complete, absolute CloudEvent — … |
| `TRZ-BRG-007` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST | `ingress` | `source` MUST be an absolute, hierarchical URI (`scheme://authority/path`) in the URI profile below. |
| `TRZ-BRG-008` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST | `bridge` | A bridge MUST match a `source` by exact scheme equality and exact authority equality after lowercasing the scheme and the host, and by a … |
| `TRZ-BRG-009` | [PROTOCOL.md](PROTOCOL.md) §15.3 | SHOULD | `bridge` | A bridge SHOULD also apply the rest of RFC 3986 §6.2 syntax-based normalization before matching — compare the port by decimal value … |
| `TRZ-BRG-010` | [PROTOCOL.md](PROTOCOL.md) §15.3 | SHOULD | `bridge` | `dataschema` is the one deliberate difference, because CloudEvents 1.0.2 types it `URI` (absolute), not `URI-reference`: a bridge SHOULD … |
| `TRZ-BRG-011` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST | `ingress`, `bridge` | The document MUST be valid UTF-8 JSON of the right shape and MUST lie in the closed JSON domain of §4.2: no lone surrogate (literal or … |
| `TRZ-BRG-012` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST | `ingress`, `bridge` | `specversion` MUST be exactly the string `"1.0"` (`400 unsupported_specversion`). |
| `TRZ-BRG-013` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST | `ingress`, `bridge` | `id`, `source`, and `type` MUST be present, non-`null`, non-empty strings. |
| `TRZ-BRG-014` | [PROTOCOL.md](PROTOCOL.md) §15.3 | REQUIRED | `ingress`, `bridge` | A REQUIRED attribute encoded as `null` is malformed. |
| `TRZ-BRG-015` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST | `ingress`, `bridge` | `subject`, `datacontenttype`, and `dataschema`, when present and non-`null`, MUST be non-empty strings. |
| `TRZ-BRG-016` | [PROTOCOL.md](PROTOCOL.md) §15.3 | SHOULD | `ingress`, `bridge` | `datacontenttype` SHOULD match the media-type grammar of RFC 7231 §3.1.1.1 (`type "/" subtype *( OWS ";" OWS parameter )`, as in §4.3 … |
| `TRZ-BRG-017` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST | `ingress`, `bridge` | `time`, when present and non-`null`, MUST be an RFC 3339 `date-time` (`400 time_malformed`; `T` and `Z` are case-insensitive, RFC 3339 … |
| `TRZ-BRG-018` | [PROTOCOL.md](PROTOCOL.md) §15.3 | SHOULD | `bridge` | A bridge SHOULD therefore refuse `time_malformed` a value it cannot render that way, and SHOULD use these narrowings: a leap second … |
| `TRZ-BRG-019` | [PROTOCOL.md](PROTOCOL.md) §15.3 | SHOULD | `bridge` | A bridge SHOULD require a name matching `[a-z0-9]+` and a value that is a JSON string, a JSON boolean, or a JSON number that is an integer … |
| `TRZ-BRG-020` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MAY | `ingress`, `bridge` | At most one of `data` and `data_base64` MAY be present. |
| `TRZ-BRG-021` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST | `ingress`, `bridge` | `data_base64`, when present, MUST be a string holding valid standard base64 (RFC 4648 §4, padded). |
| `TRZ-BRG-022` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MAY | `ingress`, `bridge` | `data` MAY be any JSON value; `data: null` is a value and is kept. |
| `TRZ-BRG-023` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST NOT | `ingress`, `bridge` | Per-policy bounds: a single event MUST NOT exceed the policy's maximum event size, and a batch MUST NOT exceed its maximum member count … |
| `TRZ-BRG-024` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST | `bridge` | A policy's maximum event size MUST leave the wrapped `external.*` event under the inline limit (§11.1); an external event is always inline … |
| `TRZ-BRG-025` | [PROTOCOL.md](PROTOCOL.md) §15.3 | OPTIONAL | `bridge` | Every OPTIONAL context attribute or extension attribute whose value is `null` (`subject`, `time`, `datacontenttype`, `dataschema`, any … |
| `TRZ-BRG-026` | [PROTOCOL.md](PROTOCOL.md) §15.3 | REQUIRED | `bridge` | `on_behalf_of`: REQUIRED on every `external.*` event. |
| `TRZ-BRG-027` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST NOT | `bridge` | `routing`: It MUST NOT be taken from the external payload; a CloudEvents attribute that purports to carry routing stays verbatim in the … |
| `TRZ-BRG-028` | [PROTOCOL.md](PROTOCOL.md) §15.3 | REQUIRED | `bridge` | `retention_class`: `directive` for `external.intent` (REQUIRED); `default` (or absent) for `external.fact`. |
| `TRZ-BRG-029` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST NOT | `bridge` | `attachment` · `ext`: never: an external event is inline (rule 6), and the bridge MUST NOT copy CloudEvents attributes into `ext`. |
| `TRZ-BRG-030` | [PROTOCOL.md](PROTOCOL.md) §15.3 | REQUIRED | `ingress`, `bridge` | `source` + `id` — the dedup key `(source, id)` → one `event_id`, minted once and bound with `admitted_digest` — both REQUIRED (rule 2) |
| `TRZ-BRG-031` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST | `ingress`, `bridge` | `specversion`: MUST be `"1.0"` (rule 1) |
| `TRZ-BRG-032` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST | `reader`, `broker`, `bridge` | They MUST be consistent with the payload, and a conformant validator checks that consistency on every `external.*` event: `subject` equals … |
| `TRZ-BRG-033` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST | `bridge` | Rows are retained for the mapping horizon, which MUST be at least the replay horizon (§10.4). |
| `TRZ-BRG-034` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST NOT | `bridge` | On a later arrival with the same `(source, id)`, when the transaction finds the mapping row after its expiry step: an equal … |
| `TRZ-BRG-035` | [PROTOCOL.md](PROTOCOL.md) §15.3 | MUST | `bridge` | A bridge MUST return an applicable code from the table below. |
| `TRZ-BRG-036` | [PROTOCOL.md](PROTOCOL.md) §15.3 | SHOULD | `bridge` | Which applicable code wins is a SHOULD: within one member, the first failing check in this section's order — rule 0, rule 1, rules 2–5 … |

### SEC — Security and trust model

| Identifier | Source | Kind | Roles | Summary |
|---|---|---|---|---|
| `TRZ-SEC-001` | [PROTOCOL.md](PROTOCOL.md) §17.2 | MAY | `producer`, `broker` | Events MAY be signed (`sig`, §4.3) over the JCS form; a broker MAY require signatures for a scope; the control events of §5 are always … |
| `TRZ-SEC-002` | [PROTOCOL.md](PROTOCOL.md) §17.2 | MUST | `producer`, `broker` | An `identity.revision` for an `actor.id` (payload `actor_id`) MUST carry a `sig` (§4.7). |
| `TRZ-SEC-003` | [PROTOCOL.md](PROTOCOL.md) §17.2 | MUST | `producer`, `broker` | The payload `authority` field (`self`｜`enrollment`) is a *claim* only: it MUST match the key that produced `sig`, and a revision whose … |
| `TRZ-SEC-004` | [PROTOCOL.md](PROTOCOL.md) §17.2 | MUST | `broker` | How a substrate binds a request to the credential it authenticated with is a binding requirement (REFERENCE.md §3.5, §17.6): a substrate … |
| `TRZ-SEC-005` | [PROTOCOL.md](PROTOCOL.md) §17.2 | MUST | `broker` | The predicate a request on the enrollment channel must satisfy is per message (§17.2.1): an exchange that *creates* a subject … |
| `TRZ-SEC-006` | [PROTOCOL.md](PROTOCOL.md) §17.2 | MUST NOT | `broker` | Where an implementation's log append and its acceptance transaction are separate (§9), it MUST NOT let a record reach the log under a fence … |
| `TRZ-SEC-007` | [PROTOCOL.md](PROTOCOL.md) §17.2 | MUST | `broker` | A domain that has not yet received a revision is stale: it MUST treat a signature it cannot place against a known epoch as unverified … |
| `TRZ-SEC-008` | [PROTOCOL.md](PROTOCOL.md) §17.2.1 | MUST | `producer`, `consumer`, `broker` | The status names the attestation it vouches for: `attestation_digest = base64url(SHA-256(JCS(artifact minus sig)))`, the unpadded digest of … |
| `TRZ-SEC-009` | [PROTOCOL.md](PROTOCOL.md) §17.2.1 | MUST | `producer`, `consumer` | The client's checks are relational, not only cryptographic: `attestation.broker_id`, `attestation_status.broker_id`, and the challenge's … |
| `TRZ-SEC-010` | [PROTOCOL.md](PROTOCOL.md) §17.2.1 | MUST | `producer`, `consumer`, `broker` | Chain completeness: the challenge's `root_chain` MUST end at the epoch the status names — its last `key_epoch` (or `1` when the chain is … |
| `TRZ-SEC-011` | [PROTOCOL.md](PROTOCOL.md) §17.2.1 | MUST | `producer`, `consumer` | Every chain is verified from the genesis anchor — link 1 against it, each further link against the previous link's `new_key` — so a client … |
| `TRZ-SEC-012` | [PROTOCOL.md](PROTOCOL.md) §17.2.1 | MUST | `producer`, `consumer` | With no anchor the client MUST refuse; trust-on-first-use (`--trust-on-first-use`) pins the first seen authority key, logs the fact, and is … |
| `TRZ-SEC-013` | [PROTOCOL.md](PROTOCOL.md) §17.2.1 | MUST | `producer`, `consumer` | Off-host: the channel is TLS to the broker, and the client MUST authenticate the TLS peer from its anchor before `EnrollRequest` through a … |
| `TRZ-SEC-014` | [PROTOCOL.md](PROTOCOL.md) §17.2.1 | MUST | `producer`, `consumer` | An off-host request without a token MUST state the host it claims (`{id}` of a registered host) or request a new one (`{new: name}`); with … |
| `TRZ-SEC-015` | [PROTOCOL.md](PROTOCOL.md) §17.2.1 | MUST | `broker` | Check order is normative so that a multiply-invalid request yields one code everywhere: the closed value domains of the message just … |
| `TRZ-SEC-016` | [PROTOCOL.md](PROTOCOL.md) §17.2.1 | MUST | `broker` | A token's `audience` MUST equal the challenge's `broker_id` or the attested `broker_attestation.domain` — the only two names a bootstrap … |
| `TRZ-SEC-017` | [PROTOCOL.md](PROTOCOL.md) §17.2.2 | MUST | `producer`, `consumer`, `broker` | survives: Credential re-issuance on the enrollment channel (pre-enrollment credential): `CredentialRequest {actor_id, host_id, nonce_c}` → … |
| `TRZ-SEC-018` | [PROTOCOL.md](PROTOCOL.md) §17.2.2 | MAY | `producer`, `broker` | One asynchronous window is stated, not assumed away: an entry whose publish was already in flight when the store was destroyed MAY still … |
| `TRZ-SEC-019` | [PROTOCOL.md](PROTOCOL.md) §17.2.3 | MUST NOT | `broker` | At an instant `t` (the instant of the event or of the broker action being judged — each action's own instant, §17.2.1) a broker has no … |
| `TRZ-SEC-020` | [PROTOCOL.md](PROTOCOL.md) §17.2.3 | MUST | `broker` | For authority-driven retirement, `stream.end` carries `payload.stream_id`; the broker resolves the owning principal from the registry (the … |
| `TRZ-SEC-021` | [PROTOCOL.md](PROTOCOL.md) §17.2.3 | MUST | `producer`, `broker` | For `authority = self`, the envelope `actor.id` MUST equal the subject principal and `sig` is by the predecessor key of §17.2. |
| `TRZ-SEC-022` | [PROTOCOL.md](PROTOCOL.md) §17.2.4 | MAY | `broker` | A principal rotated to an algorithm a federated peer does not support is unverifiable there — the stale-domain rule of §17.2: reject when … |
| `TRZ-SEC-023` | [PROTOCOL.md](PROTOCOL.md) §17.5 | MUST NOT | `writer`, `producer`, `broker` | Secret leakage: Credentials/secrets MUST NOT be published (§3.2). |
| `TRZ-SEC-024` | [PROTOCOL.md](PROTOCOL.md) §17.5 | OPTIONAL, MUST | `producer`, `consumer`, `broker` | Untrusted-network discovery: mDNS/broadcast discovery is OPTIONAL and MUST be disabled by default on untrusted networks (REFERENCE.md §18) … |

### VER — Versioning and extension negotiation

| Identifier | Source | Kind | Roles | Summary |
|---|---|---|---|---|
| `TRZ-VER-001` | [PROTOCOL.md](PROTOCOL.md) §19 | MUST | `reader`, `consumer`, `broker` | `schema_major` gates compatibility: a consumer MUST reject an event with a higher `schema_major` than it implements. v1 ⇒ `schema_major = …` |
| `TRZ-VER-002` | [PROTOCOL.md](PROTOCOL.md) §19 | MUST | `reader`, `consumer`, `broker` | A v1.0 consumer MUST ignore unknown minor additions it does not understand while preserving them on forward (§4.2). |
| `TRZ-VER-004` | [PROTOCOL.md](PROTOCOL.md) §19 | MUST | `producer` | A client MUST start the first submission of a carrier only to a broker that advertises the `schema_minor` of the carrier in its supported … |
| `TRZ-VER-005` | [PROTOCOL.md](PROTOCOL.md) §19 | MUST NOT | `producer` | A client MUST NOT start the first submission of a carrier to a broker when it has no current discovery document of the broker, or when that … |
| `TRZ-VER-006` | [PROTOCOL.md](PROTOCOL.md) §19 | MUST | `producer` | A client MUST take the supported minors of a broker only from the `supported_minors` of its current discovery document (HTTP-BINDING.md … |
| `TRZ-VER-007` | [PROTOCOL.md](PROTOCOL.md) §19 | MUST | `producer` | Before it sends a carrier to a broker for the first time, a client MUST commit a durable submission record that holds the `event_id` and … |
| `TRZ-VER-008` | [PROTOCOL.md](PROTOCOL.md) §19 | MUST | `producer` | A client that withholds a carrier MUST get the discovery document again: at once when it starts to withhold, and then with an increasing … |
| `TRZ-VER-009` | [PROTOCOL.md](PROTOCOL.md) §19 | MUST | `producer` | After a permanent Phase B refusal of a carrier, a client MUST get the discovery document again before the first submission of another … |
| `TRZ-VER-010` | [PROTOCOL.md](PROTOCOL.md) §19 | MUST | `producer` | Before a client uses such an outbox with this rule, it MUST commit a submission record for each carrier in the outbox that has no final … |

### BIND — Wire bindings: the exchanges and the binding requirements

| Identifier | Source | Kind | Roles | Summary |
|---|---|---|---|---|
| `TRZ-BIND-001` | [PROTOCOL.md](PROTOCOL.md) §22.2 | MUST | `producer`, `consumer`, `broker` | Every broker that serves a client-facing role and every client MUST implement the HTTP binding, so that any client and any broker share at … |
| `TRZ-BIND-002` | [PROTOCOL.md](PROTOCOL.md) §22.2 | MAY | `broker` | A broker MAY serve additional bindings. |
| `TRZ-BIND-003` | [PROTOCOL.md](PROTOCOL.md) §22.2 | MUST | `role-independent` | Every binding — the HTTP binding and every additional binding — MUST meet the requirements of §22.3 and MUST carry the refusal codes of … |
| `TRZ-BIND-004` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST | `role-independent` | A binding MUST let the broker send exactly one response to every client request that it receives, and MUST let the client tell which … |
| `TRZ-BIND-005` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST | `broker` | A broker MUST send the response to a submission only after the outcome that the response reports is durable (§9). |
| `TRZ-BIND-006` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST NOT | `broker` | A response MUST NOT report `persisted_local` before the log has durably accepted the event, and MUST NOT report a provisional outcome. |
| `TRZ-BIND-007` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST | `broker` | Every refusal MUST carry its typed code — the code that this document or `event-schemas.md` names, or the code of §22.4 — and the phase … |
| `TRZ-BIND-008` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST | `producer`, `consumer` | A client MUST dispatch on the typed code. |
| `TRZ-BIND-009` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST | `role-independent` | A binding MUST carry a submission up to the inline limit of §11.1 intact. |
| `TRZ-BIND-010` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST | `broker` | A broker MUST judge a submission above the inline limit that it reads in Phase B, like any other content check (§9). |
| `TRZ-BIND-011` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MAY | `role-independent` | A binding MAY set a transport ceiling above the inline limit. |
| `TRZ-BIND-012` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST | `broker` | A broker MUST refuse a request above the transport ceiling without reading it beyond the ceiling, and MUST record nothing for it … |
| `TRZ-BIND-013` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST NOT | `role-independent` | A binding MUST NOT reorder the requests of one stream. |
| `TRZ-BIND-014` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST NOT | `producer` | A client MUST NOT have more than one submission of one stream in flight. |
| `TRZ-BIND-015` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MAY | `producer` | A client MAY have submissions of different streams in flight at the same time. |
| `TRZ-BIND-016` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST | `role-independent` | A binding MUST return delivered events in the order that §6.3 and its delivery exchange define. |
| `TRZ-BIND-017` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST | `producer`, `consumer` | Every request on the event path MUST carry the transport credential. |
| `TRZ-BIND-018` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST | `broker` | The broker MUST identify the credential — not only the principal — on every request, so that the transport fence of §17.2 is a per-request … |
| `TRZ-BIND-019` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST NOT | `broker` | The broker MUST NOT derive `actor.id` or `host_id` from the envelope. |
| `TRZ-BIND-020` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST NOT | `broker` | The event path MUST NOT hold session state: a broker MUST NOT require a request on the event path to follow a login, a session token or … |
| `TRZ-BIND-021` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST | `role-independent` | On the enrollment channel, a binding MUST bind each `nonce_b` and the off-host preflight to one connection that the broker can identify … |
| `TRZ-BIND-022` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST | `role-independent` | Off-host, that connection MUST be TLS that ends at the broker, with the attested `broker_key` as the server key. |
| `TRZ-BIND-023` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST NOT | `role-independent` | A binding MUST NOT add resumption state of its own: it carries the recovery rules of this protocol unchanged. |
| `TRZ-BIND-024` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST | `producer`, `consumer` | On the event path, a client MUST recover a lost response by repeating the identical request, on the same connection or on a new one. |
| `TRZ-BIND-025` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST | `role-independent` | On the enrollment channel, a binding MUST preserve the single-use and session-binding rules of §17.2.1 and the recovery continuations of … |
| `TRZ-BIND-026` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST | `role-independent` | A binding MUST be versioned independently of `schema_major` and `schema_minor` (§19). |
| `TRZ-BIND-027` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST | `role-independent` | A binding MUST let a client detect which versions of it a broker serves, and MUST define the refusal that a broker gives for a version it … |
| `TRZ-BIND-028` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST | `role-independent` | A binding MUST let a broker refuse work that it cannot take, without losing anything, with a transient refusal that tells the client when … |
| `TRZ-BIND-029` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST NOT | `producer` | A client MUST NOT treat a transient refusal as a final outcome: the entry stays `queued_client` (§12.2). |
| `TRZ-BIND-030` | [PROTOCOL.md](PROTOCOL.md) §22.3 | MUST | `role-independent` | A binding MUST define how a client establishes, before it sends the transport credential to an endpoint on its own host or off-host, that … |

### HTTP — The HTTP binding

| Identifier | Source | Kind | Roles | Summary |
|---|---|---|---|---|
| `TRZ-HTTP-001` | [HTTP-BINDING.md](HTTP-BINDING.md) §2 | MUST | `producer`, `consumer`, `broker` | A broker and a client MUST implement HTTP semantics (RFC 9110) over HTTP/1.1 (RFC 9112). |
| `TRZ-HTTP-002` | [HTTP-BINDING.md](HTTP-BINDING.md) §2 | MAY | `producer`, `consumer`, `broker` | A broker and a client MAY also implement HTTP/2 (RFC 9113). |
| `TRZ-HTTP-003` | [HTTP-BINDING.md](HTTP-BINDING.md) §2 | MUST | `producer`, `consumer`, `broker` | Off-host, every exchange of this binding MUST run over TLS 1.3 (RFC 8446). |
| `TRZ-HTTP-004` | [HTTP-BINDING.md](HTTP-BINDING.md) §2 | MAY | `producer`, `consumer`, `broker` | On one host, the event path MAY run as cleartext HTTP over a loopback TCP address or a local socket. |
| `TRZ-HTTP-005` | [HTTP-BINDING.md](HTTP-BINDING.md) §2 | MUST NOT | `producer`, `consumer` | A client MUST NOT send a transport credential in cleartext to an address that is not a loopback address or a local socket. |
| `TRZ-HTTP-006` | [HTTP-BINDING.md](HTTP-BINDING.md) §3.1 | MUST | `broker` | A broker MUST serve the discovery document to an unauthenticated `GET` with status `200` and `Content-Type: application/json`. |
| `TRZ-HTTP-007` | [HTTP-BINDING.md](HTTP-BINDING.md) §3.1 | MUST NOT | `producer`, `consumer` | A client MUST NOT use a member of it to decide whether it trusts the broker. |
| `TRZ-HTTP-008` | [HTTP-BINDING.md](HTTP-BINDING.md) §3.1 | MAY | `producer`, `consumer` | A client MAY find the base URLs by explicit configuration instead of by the discovery document. |
| `TRZ-HTTP-009` | [HTTP-BINDING.md](HTTP-BINDING.md) §3.1 | MUST | `broker` | `base_url` MUST be an absolute `https` or `http` URI with no query, no fragment and no trailing `/`. |
| `TRZ-HTTP-010` | [HTTP-BINDING.md](HTTP-BINDING.md) §3.1 | MUST | `broker` | `generations` MUST be a non-empty array of distinct generation names. |
| `TRZ-HTTP-011` | [HTTP-BINDING.md](HTTP-BINDING.md) §3.1 | MUST | `broker` | In generation `v1`, `limits.transport_ceiling_bytes` MUST be `1048576`, `limits.inline_limit_bytes` MUST be `524288`, and … |
| `TRZ-HTTP-012` | [HTTP-BINDING.md](HTTP-BINDING.md) §3.2 | MUST | `broker` | A broker that serves a client MUST serve generation `v1`. |
| `TRZ-HTTP-013` | [HTTP-BINDING.md](HTTP-BINDING.md) §3.2 | MUST | `broker` | A broker MUST answer every request for a generation that it does not serve with `404 Not Found` or `405 Method Not Allowed`. |
| `TRZ-HTTP-014` | [HTTP-BINDING.md](HTTP-BINDING.md) §3.2 | MUST | `producer`, `consumer` | A client that tries a newer generation, with the method that the newer generation prescribes for the resource, MUST fall back to an older … |
| `TRZ-HTTP-015` | [HTTP-BINDING.md](HTTP-BINDING.md) §3.2 | MUST NOT | `broker` | A broker MUST NOT answer `404` or `405` to a request that uses an allowed method on an existing resource of a generation it serves, so that … |
| `TRZ-HTTP-016` | [HTTP-BINDING.md](HTTP-BINDING.md) §3.3 | MUST | `broker` | A broker MUST answer a request with a method that a resource does not allow with `405 Method Not Allowed` and an `Allow` header that lists … |
| `TRZ-HTTP-017` | [HTTP-BINDING.md](HTTP-BINDING.md) §4 | MUST | `producer`, `consumer` | Every request to an event-path resource MUST carry the header `Authorization: Bearer <transport_credential>` (RFC 6750). |
| `TRZ-HTTP-018` | [HTTP-BINDING.md](HTTP-BINDING.md) §4 | MUST NOT | `producer`, `consumer`, `broker` | A client MUST NOT send the transport credential in a URL, in a query parameter or in a cookie, and a broker MUST NOT accept it there. |
| `TRZ-HTTP-019` | [HTTP-BINDING.md](HTTP-BINDING.md) §4 | MUST | `broker` | For every request, the broker MUST resolve the credential to `(actor_id, host_id, credential_id)`. |
| `TRZ-HTTP-020` | [HTTP-BINDING.md](HTTP-BINDING.md) §4 | MUST, MUST NOT | `broker` | The broker MUST take `actor_id` and `host_id` only from that resolution and MUST NOT derive them from the envelope, a header or the URL. |
| `TRZ-HTTP-021` | [HTTP-BINDING.md](HTTP-BINDING.md) §4 | MUST | `broker` | A broker MUST answer a request that carries no `Authorization` header, a header that is not a `Bearer` credential, or a credential that it … |
| `TRZ-HTTP-022` | [HTTP-BINDING.md](HTTP-BINDING.md) §4 | MUST | `broker` | The broker MUST apply the transport fence of PROTOCOL.md §17.2 to the resolved credential on every request. |
| `TRZ-HTTP-023` | [HTTP-BINDING.md](HTTP-BINDING.md) §4 | MAY, MUST | `broker` | The broker MAY check the fence before it reads the body, but the check that decides the outcome MUST be evaluated atomically with the … |
| `TRZ-HTTP-024` | [HTTP-BINDING.md](HTTP-BINDING.md) §4 | MUST NOT | `broker` | A broker MUST NOT require a request on the event path to follow another request, a login exchange or a session token. |
| `TRZ-HTTP-025` | [HTTP-BINDING.md](HTTP-BINDING.md) §4 | MUST NOT, MUST | `producer`, `consumer`, `broker` | A broker MUST NOT set a cookie on an event-path response, and a client MUST ignore a cookie that a response sets. |
| `TRZ-HTTP-026` | [HTTP-BINDING.md](HTTP-BINDING.md) §4 | MAY | `producer`, `consumer` | A client MAY reuse a connection for several requests, and MAY run requests concurrently on HTTP/2, within the ordering rule of §6.4. |
| `TRZ-HTTP-027` | [HTTP-BINDING.md](HTTP-BINDING.md) §5.1 | MUST | `producer`, `consumer`, `broker` | Every request body and every response body of this binding MUST be a JSON document (`Content-Type: application/json`) in the closed I-JSON … |
| `TRZ-HTTP-028` | [HTTP-BINDING.md](HTTP-BINDING.md) §5.1 | MUST | `broker` | Every response to an authenticated request MUST carry `Cache-Control: no-store`. |
| `TRZ-HTTP-029` | [HTTP-BINDING.md](HTTP-BINDING.md) §5.1 | MUST | `producer`, `consumer`, `broker` | A reader MUST ignore a member of a binding message that it does not know. |
| `TRZ-HTTP-030` | [HTTP-BINDING.md](HTTP-BINDING.md) §5.2 | MUST | `producer`, `consumer` | A client MUST dispatch on `error`. |
| `TRZ-HTTP-031` | [HTTP-BINDING.md](HTTP-BINDING.md) §5.3 | MUST | `broker` | A broker MUST answer each refusal code with the status of this table. |
| `TRZ-HTTP-032` | [HTTP-BINDING.md](HTTP-BINDING.md) §5.3 | MUST | `broker` | A `503` response MUST carry a `Retry-After` header with a delay in seconds. |
| `TRZ-HTTP-033` | [HTTP-BINDING.md](HTTP-BINDING.md) §5.4 | MUST | `broker` | A broker MUST apply the checks of steps 1–6 in the order of this list. |
| `TRZ-HTTP-034` | [HTTP-BINDING.md](HTTP-BINDING.md) §5.4 | MUST | `broker` | A broker MUST check the identity binding before it looks up the `event_id`, so that an exact replay never bypasses the transport fence or … |
| `TRZ-HTTP-035` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.1 | MUST | `producer` | A client MUST submit one event per request, as `POST /v1/events`. |
| `TRZ-HTTP-036` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.1 | MUST | `producer` | The request body MUST be the envelope itself (PROTOCOL.md §4.3), unwrapped and unchanged, with `Content-Type: application/json`. |
| `TRZ-HTTP-037` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.1 | MUST | `broker` | A broker MUST accept the media type `application/json` with no parameter or with the single parameter `charset=utf-8`, and MUST answer any … |
| `TRZ-HTTP-038` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.1 | MAY | `producer` | A client MAY compress the body with a content coding that the discovery document lists in `content_encodings` (PROTOCOL.md §4.2). |
| `TRZ-HTTP-039` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.1 | MUST | `broker` | A broker MUST answer a content coding that it does not accept with `415 unsupported_content_encoding`. |
| `TRZ-HTTP-040` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.1 | MUST | `broker` | A broker MUST answer a body that is not a JSON text whose top-level value is an object with `400 envelope_unparseable` (Phase A, nothing … |
| `TRZ-HTTP-041` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.2 | MUST | `broker` | A broker MUST carry a submission whose decoded body is at most the inline limit to admission intact. |
| `TRZ-HTTP-042` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.2 | MUST | `broker` | A broker MUST refuse a request whose decoded body is larger than the transport ceiling with `413 request_too_large`. |
| `TRZ-HTTP-043` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.2 | MUST | `broker` | It MUST stop reading the body at the ceiling, and it MUST record nothing for the request. |
| `TRZ-HTTP-044` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.2 | MUST | `broker` | A broker MUST judge a submission whose decoded body is larger than the inline limit and at most the ceiling in Phase B, like any other … |
| `TRZ-HTTP-045` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.3 | MUST | `broker` | A broker MUST send an accepted response only after the acceptance transaction of PROTOCOL.md §9 has committed. |
| `TRZ-HTTP-046` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.3 | MUST | `broker` | `origin_seq` and `broker_time` MUST be the values that the acceptance index records for the event (PROTOCOL.md §10.3). |
| `TRZ-HTTP-047` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.3 | MUST | `broker` | A broker MUST answer an exact replay with the stored outcome: the same status and the same members as the original answer, with `replayed …` |
| `TRZ-HTTP-048` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.3 | MUST | `producer` | A client MUST treat an exact replay of an accepted event like a fresh acceptance: the entry reaches `persisted_local`. |
| `TRZ-HTTP-049` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.3 | MUST | `producer` | A client that receives `event_id_reuse` MUST mint a new `event_id` before it submits the differing core. |
| `TRZ-HTTP-050` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.4 | MUST NOT | `producer` | A client MUST NOT have more than one submission of one stream in flight. |
| `TRZ-HTTP-051` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.4 | MAY | `producer` | A client MAY have submissions of different streams in flight at the same time, on one connection or on several. |
| `TRZ-HTTP-052` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.5 | MUST | `producer` | A client MUST recover a lost response by repeating the identical submission: an envelope with the same `event_id` and the same … |
| `TRZ-HTTP-053` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.5 | MUST NOT | `producer` | A client MUST NOT mint a new `event_id`, and MUST NOT re-sign the core, to recover a lost response. |
| `TRZ-HTTP-054` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.5 | MUST | `producer` | Until the client receives a response that §5.3 defines, the entry MUST stay `queued_client`, and the submission stays in flight for the … |
| `TRZ-HTTP-055` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.5 | SHOULD, MUST NOT | `producer` | A client SHOULD wait an increasing delay between repeats of one submission, and MUST NOT repeat a submission before the delay that a … |
| `TRZ-HTTP-056` | [HTTP-BINDING.md](HTTP-BINDING.md) §7 | MUST | `broker` | A broker MUST answer a `store_label` outside the grammar `[A-Za-z0-9._~-]{1,64}` of PROTOCOL.md §3.3 with `400 store_label_invalid`. |
| `TRZ-HTTP-057` | [HTTP-BINDING.md](HTTP-BINDING.md) §7 | MUST | `broker` | A broker MUST answer a valid read with `200` and the registry entry of the key: `state: "live"` with `stream_id`, `last_epoch` and … |
| `TRZ-HTTP-058` | [HTTP-BINDING.md](HTTP-BINDING.md) §7 | MUST | `broker` | The read MUST write nothing: no registry change, no reservation and no acceptance-index entry (PROTOCOL.md §3.3, §8.2). |
| `TRZ-HTTP-059` | [HTTP-BINDING.md](HTTP-BINDING.md) §11 | SHOULD NOT | `producer`, `consumer`, `broker` | A broker and a client SHOULD NOT write a transport credential to a log. |
| `TRZ-HTTP-060` | [HTTP-BINDING.md](HTTP-BINDING.md) §11 | MAY | `broker` | A broker MAY serve cross-origin requests to browser clients. |
| `TRZ-HTTP-061` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.1 | MUST | `producer`, `consumer`, `broker` | On one host, the enrollment channel MUST run as cleartext HTTP over a local socket (a Unix domain socket or a named pipe) whose access the … |
| `TRZ-HTTP-062` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.1 | MUST NOT | `broker` | A broker MUST NOT serve the loopback trace over TCP, a loopback TCP address included: a TCP port has no file boundary, so it cannot … |
| `TRZ-HTTP-063` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.1 | MUST | `producer`, `consumer`, `broker` | Off-host, the enrollment channel MUST run over TLS 1.3 that ends at the broker, with no TLS-terminating intermediary (PROTOCOL.md §22.3 … |
| `TRZ-HTTP-064` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.1 | MAY | `broker` | An intermediary MAY forward the TLS connection unchanged (TLS pass-through). |
| `TRZ-HTTP-065` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.1 | MUST | `broker` | The broker MUST present a server certificate whose subject public key is the `broker_key` of its effective attestation: an `ed25519` key in … |
| `TRZ-HTTP-066` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.1 | MUST | `broker` | When an attestation that rotates the `broker_key` becomes effective, the broker MUST present a certificate for the new key on every new … |
| `TRZ-HTTP-067` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.1 | MUST NOT | `broker` | The broker MUST NOT request a client certificate. |
| `TRZ-HTTP-068` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.1 | MUST NOT | `producer`, `consumer` | A client MUST NOT reject the handshake because of the certificate's issuer, chain, validity dates or names. |
| `TRZ-HTTP-069` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.1 | MUST | `producer`, `consumer` | The client MUST record the certificate's public key as `tls_key` and MUST authenticate the peer only through the preflight of PROTOCOL.md … |
| `TRZ-HTTP-070` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.1 | MUST | `broker` | A broker MUST bind each `nonce_b` that it issues, and the outcome of each preflight, to the connection that carried the issuing response. |
| `TRZ-HTTP-071` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.1 | MUST | `producer`, `consumer` | A client MUST send every message of one exchange — from the request that opens it to the message that answers its `nonce_b` — on one … |
| `TRZ-HTTP-072` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.1 | MUST NOT | `producer`, `consumer` | A client MUST NOT let its HTTP implementation repeat an enrollment request on another connection by itself. |
| `TRZ-HTTP-073` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.1 | SHOULD | `broker` | A broker SHOULD keep an idle enrollment connection open at least until the `expires_at` of every challenge that it issued on the connection. |
| `TRZ-HTTP-074` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.1 | MUST | `producer`, `consumer` | A client MUST complete a fresh preflight on every new off-host connection before it sends any other request on it (PROTOCOL.md §17.2.1). |
| `TRZ-HTTP-075` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.2 | MUST | `producer`, `consumer`, `broker` | A client MUST send each message as `POST` to its path in this table, and a broker MUST serve the paths of each generation that it serves … |
| `TRZ-HTTP-076` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.2 | MUST | `broker` | The path of the enrollment `base_url` in the discovery document (§3.1) MUST be `/enroll`. |
| `TRZ-HTTP-077` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.2 | MUST | `broker` | A broker that serves the enrollment channel MUST serve generation `v1`. |
| `TRZ-HTTP-078` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.2 | MUST | `broker` | Generation `v1.1` defines only `credential_request` and `credential_proof`, and a broker that serves `v1.1` MUST answer every other path … |
| `TRZ-HTTP-079` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.2 | MUST NOT | `broker` | A broker MUST NOT redirect a `v1.1` request to a `v1` path. |
| `TRZ-HTTP-080` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.2 | MUST | `broker` | A broker MUST answer the identical `CredentialProof` retry of PROTOCOL.md §17.2.2 only on the path of the generation that issued the stored … |
| `TRZ-HTTP-081` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.2 | MUST | `broker` | A broker MUST answer the same proof on the path of the other generation as a presentation of spent nonces (`proof_replayed`). |
| `TRZ-HTTP-082` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.3 | MUST | `producer`, `consumer` | The body of every request MUST be exactly the message of PROTOCOL.md §17.2.1–§17.2.2, as JSON in the closed I-JSON domain of PROTOCOL.md … |
| `TRZ-HTTP-083` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.3 | MUST | `broker` | The body of every `200` response MUST be exactly the broker's message. |
| `TRZ-HTTP-084` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.3 | MUST | `producer`, `consumer`, `broker` | A reader MUST refuse a message with a member that its shape does not list (`message_malformed`). |
| `TRZ-HTTP-085` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.3 | MUST | `broker` | Every response of the enrollment channel that has a body MUST carry `Content-Type: application/json` and `Cache-Control: no-store`. |
| `TRZ-HTTP-086` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.3 | MUST NOT | `broker` | A broker MUST NOT set a cookie on an enrollment response. |
| `TRZ-HTTP-087` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.3 | MUST | `broker` | A broker MUST answer a media type other than `application/json` with `415 unsupported_media_type`, a content coding that it does not accept … |
| `TRZ-HTTP-088` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.4 | MUST | `producer`, `consumer` | Every request of the channel except `hello` MUST carry the header `Authorization: Bearer <pre-enrollment credential>`. |
| `TRZ-HTTP-089` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.4 | MUST NOT | `producer`, `consumer` | The preflight is secret-free: a client MUST NOT send an `Authorization` header, a token or a credential on an off-host connection before … |
| `TRZ-HTTP-090` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.4 | MUST | `broker` | A broker MUST answer a request that carries no pre-enrollment credential, or one that it cannot resolve, with `401 Unauthorized`, the error … |
| `TRZ-HTTP-091` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.4 | MUST NOT | `producer`, `consumer` | A client MUST NOT send a pre-enrollment credential in a URL, a query parameter or a cookie. |
| `TRZ-HTTP-092` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.5 | MUST | `broker` | A broker MUST answer each refusal of a message on the channel with the status of this table and the body `{"error": <code>}`. |
| `TRZ-HTTP-093` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.5 | MUST | `broker` | A broker MUST answer a status poll that reports a state — `pending`, `committing`, `committed`, `activated`, `rejected`, `expired` or … |
| `TRZ-HTTP-094` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.6 | MUST | `broker` | A broker MUST apply the checks of steps 1–6 in the order of this list, before the check order of PROTOCOL.md §17.2.1. |
| `TRZ-HTTP-095` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.6 | MUST | `broker` | A broker MUST treat the preflight of a connection as completed once it has sent an `EnrollHelloResult` on that connection. |
| `TRZ-HTTP-096` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.7 | MUST NOT | `producer`, `consumer` | A client MUST NOT re-send an `EnrollProof` or an `EnrollStatus` to recover a lost response. |
| `TRZ-HTTP-097` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.7 | MUST | `producer`, `consumer` | A client that lost the response to a request that opens an exchange MUST start a new exchange with a new request and fresh client nonces. |
| `TRZ-HTTP-098` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.7 | MUST | `producer`, `consumer` | A client that lost the response to an `EnrollProof` MUST recover through an `EnrollStatus` exchange for the original `enrollment_id`, with … |
| `TRZ-HTTP-099` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.7 | MUST NOT | `producer`, `consumer` | It MUST NOT start a new enrollment for that key, because the first proof may have consumed its token and pinned its key. |
| `TRZ-HTTP-100` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.7 | MUST | `producer`, `consumer` | A client that lost an `EnrollStatusResponse` MUST recover through a new status exchange: a new `EnrollStatusRequest` with a fresh … |
| `TRZ-HTTP-101` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.7 | MAY | `producer`, `consumer` | It MAY run it on the same connection while that connection stays open, or on a new connection. |
| `TRZ-HTTP-102` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.7 | MAY | `producer`, `consumer` | A client that lost a `CredentialResult` MAY repeat the identical `CredentialProof` — the same bytes — on the connection that its `nonce_b` … |
| `TRZ-HTTP-103` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.7 | MUST | `producer`, `consumer` | After that connection is lost, or after `expires_at`, the client MUST run a new re-issuance with fresh nonces. |
| `TRZ-HTTP-104` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.1 | MUST | `broker` | A broker that serves generation `v1` MUST serve the three resources of this table, in addition to the resources of §3.3. |
| `TRZ-HTTP-105` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.1 | MUST | `broker` | A broker MUST give an endpoint only the delivery rows of its recipient keys. |
| `TRZ-HTTP-106` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.1 | MUST NOT | `broker` | A broker MUST NOT give a host-keyed row to an endpoint of another host of the same principal (PROTOCOL.md §6.1). |
| `TRZ-HTTP-107` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.1 | MUST | `broker` | A broker MUST apply steps 1–6 of the check order of §5.4 to the resources of this section, with one change at step 6: a body that is not a … |
| `TRZ-HTTP-108` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.1 | MUST | `broker` | After step 6, a broker MUST answer a body that lacks a required member of the resource, or carries a member of the wrong type or out of its … |
| `TRZ-HTTP-109` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.1 | MUST | `broker` | A broker that cannot take a fetch, an acknowledgement or a query now MUST answer `503` with `Retry-After` and the code `outbox_full` or … |
| `TRZ-HTTP-111` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.2 | MUST | `broker` | A broker MUST answer a fetch with a fresh `fetch_id` (below) as soon as it has selected at least one row, and MUST answer it with an empty … |
| `TRZ-HTTP-112` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.2 | MUST NOT | `broker` | A broker MUST NOT hold a fetch longer than `wait_seconds`. |
| `TRZ-HTTP-113` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.2 | SHOULD | `consumer` | A client SHOULD keep at most one fetch in flight per endpoint, and SHOULD set its own response timeout above `wait_seconds`. |
| `TRZ-HTTP-114` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.2 | MUST | `broker` | A broker MUST resolve the `fetch_id` in the order of this list before it selects any row. |
| `TRZ-HTTP-115` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.2 | MUST NOT | `broker` | A broker MUST NOT treat an expired `fetch_id` as a fresh one, and MUST NOT treat a used `fetch_id` as a fresh one at any later time, also … |
| `TRZ-HTTP-116` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.2 | MUST | `broker` | A broker MUST select rows as this list states, and MUST commit the selection, the new tokens and the fetch record before it sends the … |
| `TRZ-HTTP-117` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.2 | MUST | `broker` | A broker MUST mint a delivery token for every new attempt that no earlier attempt of any row has carried. |
| `TRZ-HTTP-118` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.2 | MUST NOT | `broker` | A broker MUST NOT give a row that is `delivered` to another endpoint or a terminal row, and MUST NOT make a new attempt of a row whose … |
| `TRZ-HTTP-119` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.2 | MUST | `broker` | Every fetch that the broker answers with `200` MUST consume its `fetch_id`, including an empty answer and an answer of held rows only. |
| `TRZ-HTTP-120` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.3 | MUST | `broker` | A broker MUST judge every acknowledgement into exactly one of these four results. |
| `TRZ-HTTP-121` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.3 | MUST | `broker` | A broker MUST take the endpoint from the credential (§4), never from the request body. |
| `TRZ-HTTP-122` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.3 | MUST | `broker` | A broker MUST commit the new row state, and the `processed` receipt that it authors, before it sends an `advanced` response. |
| `TRZ-HTTP-123` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.4 | MUST | `consumer` | A client MUST recover a lost fetch response by repeating the fetch with the same `fetch_id`, on the same connection or on a new one. |
| `TRZ-HTTP-124` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.4 | MUST | `broker` | When rule 2 of §8.2 gives the stored batch for a repeated `fetch_id`, a broker MUST answer from the fetch record: the same events in the … |
| `TRZ-HTTP-125` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.4 | MUST | `consumer` | A client that receives `410 fetch_expired` MUST mint a new `fetch_id`. |
| `TRZ-HTTP-126` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.4 | MUST | `consumer` | A client MUST recover a lost acknowledgement response by repeating the identical acknowledgement. |
| `TRZ-HTTP-127` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.5 | MUST NOT | `consumer` | A request MUST NOT carry both `filter` and `cursor`. |
| `TRZ-HTTP-128` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.5 | MUST | `broker` | A broker MUST answer a filter member that this table does not define with `400 request_invalid`. |
| `TRZ-HTTP-129` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.5 | MUST NOT | `broker` | A broker MUST NOT return an entry outside the readable entries of the endpoint. |
| `TRZ-HTTP-130` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.5 | MUST NOT | `broker` | An entry MUST NOT carry any part of a payload, plaintext or encrypted (PROTOCOL.md §13.2, §13.4). |
| `TRZ-HTTP-131` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.5 | MUST | `broker` | A broker MUST return a `next_cursor` on every `200` response, also when `more` is `false`, so that a client can resume the scan later for … |
| `TRZ-HTTP-132` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.5 | MUST | `broker` | A cursor MUST be opaque to the client. |
| `TRZ-HTTP-133` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.5 | MUST | `broker` | A broker MUST answer a request whose start position is below the history floor with `410 history_expired` and the member `missing`, the … |
| `TRZ-HTTP-134` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.5 | MUST | `consumer` | A client that receives `history_expired` MUST record the missing range as a gap. |
| `TRZ-HTTP-135` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.4 | MUST | `broker` | Such an answer MUST write nothing and select nothing. |
| `TRZ-HTTP-136` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.5 | MUST NOT | `consumer` | A client MUST NOT construct or change one. |
| `TRZ-HTTP-137` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.5 | MUST NOT | `broker` | A broker MUST NOT return a page that silently skips that range. |
| `TRZ-HTTP-138` | [HTTP-BINDING.md](HTTP-BINDING.md) §3.1 | MUST | `broker` | A broker that supports `schema_minor` 2 or higher MUST include `supported_minors`. |
| `TRZ-HTTP-139` | [HTTP-BINDING.md](HTTP-BINDING.md) §3.1 | MUST | `broker` | `supported_minors` MUST be the array of all integers from `0` to the highest `schema_minor` that the broker supports, in ascending order. |
| `TRZ-HTTP-140` | [HTTP-BINDING.md](HTTP-BINDING.md) §4.1 | MUST NOT | `producer`, `consumer` | A client MUST NOT send a transport credential or a request body to an event-path resource until one of these bindings holds between the … |
| `TRZ-HTTP-141` | [HTTP-BINDING.md](HTTP-BINDING.md) §4.1 | MUST NOT | `producer`, `consumer` | A client MUST NOT add an authorized origin or an authorized local endpoint because of a discovery document, a redirect, a DNS or mDNS … |
| `TRZ-HTTP-142` | [HTTP-BINDING.md](HTTP-BINDING.md) §4.1 | MUST | `producer`, `consumer` | When no binding holds, the client MUST withhold the request; the outbox entry stays `queued_client` (PROTOCOL.md §7). |
| `TRZ-HTTP-143` | [HTTP-BINDING.md](HTTP-BINDING.md) §4.1 | MUST | `producer`, `consumer` | A client that follows a redirect of an event-path request MUST apply `TRZ-HTTP-140` to the target as to any other endpoint, before it sends … |
| `TRZ-HTTP-144` | [HTTP-BINDING.md](HTTP-BINDING.md) §6.3 | MUST | `broker` | For this digest, a broker MUST use the octets of the request body after it removes the content coding. |
| `TRZ-HTTP-145` | [HTTP-BINDING.md](HTTP-BINDING.md) §8.2 | MUST | `consumer` | A client MUST mint a fresh `fetch_id` for every new fetch, and MUST reuse a `fetch_id` only to repeat the identical fetch after a lost … |
| `TRZ-HTTP-146` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.5 | MUST | `broker` | A broker that cannot take a message now MUST answer it with `503`, the code `temporarily_unavailable` and a `Retry-After` header with a … |
| `TRZ-HTTP-147` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.7 | MUST NOT | `producer`, `consumer` | After a `503` of §9.5, a client MUST NOT treat the enrollment or the re-issuance as refused. |
| `TRZ-HTTP-148` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.7 | MUST | `producer`, `consumer` | A client that does not repeat it MUST run a new re-issuance. |
| `TRZ-HTTP-149` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.7 | MUST NOT | `producer`, `consumer` | A client MUST NOT repeat the message before the delay that `Retry-After` states. |
| `TRZ-HTTP-150` | [HTTP-BINDING.md](HTTP-BINDING.md) §9.7 | MUST | `producer`, `consumer` | It MUST do one of two things: repeat the identical message on the same connection, in the time that the table below permits, or start a new … |
| `TRZ-HTTP-151` | [HTTP-BINDING.md](HTTP-BINDING.md) §3.1 | MUST | `broker` | A broker MUST answer each request for the discovery document from its present configuration, and never from a stored response, with a … |
| `TRZ-HTTP-152` | [HTTP-BINDING.md](HTTP-BINDING.md) §5.2 | MUST NOT | `broker` | A broker MUST NOT send a member of this table with Req `C` when the condition of the member does not hold. |
| `TRZ-HTTP-153` | [HTTP-BINDING.md](HTTP-BINDING.md) §3.1 | MUST NOT | `producer`, `consumer` | A client MUST NOT take a stored response as the answer to its request for the discovery document. |

### CNF — Conformance roles and claims

| Identifier | Source | Kind | Roles | Summary |
|---|---|---|---|---|
| `TRZ-CNF-001` | [PROTOCOL.md](PROTOCOL.md) §21.1 | MUST | `role-independent` | An implementation that claims a role MUST satisfy every requirement that §21.4 assigns to that role and to every role in its "Includes" … |
| `TRZ-CNF-002` | [PROTOCOL.md](PROTOCOL.md) §21.1 | MUST | `bridge`, `leaf`, `aggregator` | A claim of `bridge` MUST also claim `producer`, and a claim of `leaf` or `aggregator` MUST also claim `broker`. |
| `TRZ-CNF-003` | [PROTOCOL.md](PROTOCOL.md) §21.1 | MUST | `producer`, `consumer`, `broker` | An implementation that claims `producer`, `consumer` or `broker` MUST support the exchanges of the table for that role over the HTTP … |
| `TRZ-CNF-004` | [PROTOCOL.md](PROTOCOL.md) §21.1 | MUST | `role-independent` | An implementation that claims a role MUST pass every fixture that the table "Fixtures per role" of `conformance.md` selects for that role … |
| `TRZ-CNF-005` | [PROTOCOL.md](PROTOCOL.md) §21.1 | MUST, MUST NOT | `role-independent` | A claim MUST cover whole roles: an implementation MUST NOT claim a part of a role. |
| `TRZ-CNF-006` | [PROTOCOL.md](PROTOCOL.md) §21.1 | MUST | `broker` | A `broker` whose claim states `schema_minor` 2 or higher MUST meet the carrier rules of the `standalone.event` type … |
| `TRZ-CNF-007` | [PROTOCOL.md](PROTOCOL.md) §21.2 | MAY | `reader` | An implementation that claims only `reader` MAY omit each of these: every exchange of §22.1, every wire binding, a network connection, a … |
| `TRZ-CNF-008` | [PROTOCOL.md](PROTOCOL.md) §21.3 | MUST | `role-independent` | A conformance claim MUST state these three facts: |
| `TRZ-CNF-009` | [PROTOCOL.md](PROTOCOL.md) §21.3 | MUST | `writer`, `reader` | A claim of `writer` or `reader` MUST state `schema_minor` 2 or higher, because the standalone rules of §4.8 are part of `schema_minor` 2. |
| `TRZ-CNF-010` | [PROTOCOL.md](PROTOCOL.md) §21.3 | MUST | `leaf`, `aggregator` | A claim of `leaf` or `aggregator` MUST name the replication carriage that it uses, because v1 of the bindings defines none (§22.5). |
| `TRZ-CNF-011` | [PROTOCOL.md](PROTOCOL.md) §21.3 | MUST | `writer`, `reader` | An implementation that claims `writer` or `reader` MUST meet the rules of the `schema_minor` that its claim states (`TRZ-CNF-008`, item 2) … |
| `TRZ-CNF-012` | [PROTOCOL.md](PROTOCOL.md) §21.3 | MAY | `writer` | A claim of `writer` MAY state a writer context: `namespaces`, the namespaces of application types that the writer's owner controls … |
| `TRZ-CNF-013` | [PROTOCOL.md](PROTOCOL.md) §21.1 | MUST | `writer` | For a claim of `writer`, the fixtures that `TRZ-CNF-004` requires the claim to pass are its effective selection, and the claim MUST pass … |
| `TRZ-CNF-014` | [PROTOCOL.md](PROTOCOL.md) §21.3 | MAY | `reader` | A claim of `reader` MAY state `algorithms`, the signature algorithms of §17.2.4 that the reader verifies: a list of distinct values from … |
| `TRZ-CNF-015` | [PROTOCOL.md](PROTOCOL.md) §21.1 | MUST | `reader` | For a claim of `reader`, the fixtures that `TRZ-CNF-004` requires the claim to pass are its effective reader selection, and the claim MUST … |
| `TRZ-CNF-016` | [PROTOCOL.md](PROTOCOL.md) §21.3 | MAY | `reader` | A claim of `reader` MAY state `retains: true`: the reader stores the events that it reads, and its command returns the stored events on … |

<!-- END GENERATED requirement index -->

# Trenza conformance plan

The executable-test plan and canonical fixtures for a Trenza v1 implementation.
The section
"Running conformance against an implementation" below specifies how a harness
runs the fixtures against an implementation and reports the result.
Harness code is outside this repository. The reference product has a runner of its
own, in its repository, which is not public. This repository keeps the spec-side validator
described below.

## What conformance covers

An implementation passes the fixtures that "Fixtures per role" below selects
for the roles it claims ([PROTOCOL.md §21](protocol/PROTOCOL.md)). Each
fixture under [`conformance/fixtures/`](../conformance/fixtures/) is a
self-describing JSON case that declares an **expected outcome** from a fixed
vocabulary, so no case is ambiguous about accept/reject/transition behavior. The
corpus is validated for well-formedness, coverage, **and protocol shape** by
[`tools/validate_fixtures.py`](../tools/validate_fixtures.py) (`make check-fixtures`):
for every event-shaped input that is not a declared grammar reject (accept,
dedup-noop, and *semantic* reject cases alike) the validator enforces the wire
grammar — every identity field a ULID (§3.1), the `actor {kind, id}` /
`stream_id` / `stream_epoch` / `producer_seq` / `context` envelope, the closed
per-kind `context` schemas, the closed routing matrix, and the retired-name
reject list (§4.3, §6.1) — and the per-type required fields from
[`event-schemas.md`](event-schemas.md), so a malformed-ULID, schema-incomplete,
or stale-named case fails CI.

### Expected-outcome vocabulary

| Value | Meaning |
|-------|---------|
| `accept` | a valid input the implementation must accept |
| `reject` | an invalid input the implementation must reject (with `reject_reason`) |
| `dedup-noop` | a duplicate/replay the implementation must accept without effect |
| `quarantine` | outside the replay horizon (PROTOCOL.md §10.4): neither dropped nor auto-replayed |
| `transition-valid` | a valid state-machine transition sequence |
| `transition-invalid` | an illegal transition the implementation must refuse |
| `drop-loop` | a federation loop the implementation must drop |
| `gap-detected` | a non-contiguous cursor/replication gap surfaced explicitly |
| `retry-later` | a transient refusal at the bridge (`outbox_full` backpressure): nothing committed, the source retries the same request |
| `conflict-detected` | a conflict that a standalone reader of `schema_minor` 2 reports among the events it holds (PROTOCOL.md §4.8, `TRZ-ENV-057`); the result of `schema_minor` 3 is the fixture's `report` (procedure `read`) |

## Categories and fixtures

### Requirement identifiers per category

Each category exercises the requirements listed below. An identifier is defined
in [PROTOCOL.md §1.3](protocol/PROTOCOL.md) and listed in the index
[`protocol/requirements.md`](protocol/requirements.md). A range `A`–`B` covers
every identifier of one area from `A` to `B`. The mapping is per category; a
per-fixture mapping is not part of this plan.

| Category | Requirement identifiers |
|----------|-------------------------|
| 1. Envelope validation | `TRZ-IDN-001`, `TRZ-IDN-003`, `TRZ-ENV-001`–`TRZ-ENV-014`, `TRZ-DLV-001`–`TRZ-DLV-004`, `TRZ-PAY-001`, `TRZ-PAY-004`, `TRZ-VER-001`, `TRZ-VER-002`; event-schemas.md validation rules and `context` schemas `TRZ-FAM-005`–`TRZ-FAM-022` |
| 1b. Event-type schemas | `TRZ-FAM-001`, `TRZ-FAM-002`, `TRZ-FAM-004`, `TRZ-ENV-015`, `TRZ-SEC-002`, `TRZ-SEC-003`, `TRZ-SEC-019`, `TRZ-SEC-021`; event-schemas.md allowed types, per-type field sets and constraints, and the Authority family `TRZ-FAM-023`–`TRZ-FAM-062`, `TRZ-FAM-064`–`TRZ-FAM-127`, `TRZ-FAM-176`, and the Key family in the exchange layer `TRZ-FAM-245`, `TRZ-FAM-248`, `TRZ-FAM-250` |
| 1c. Producer signature scope and algorithm profiles | `TRZ-ENV-016`–`TRZ-ENV-020`, `TRZ-SEC-022`, `TRZ-FAM-106`, `TRZ-FAM-107` |
| 1d. Identity revision | `TRZ-SEC-001`–`TRZ-SEC-007`, `TRZ-FAM-083`–`TRZ-FAM-098` |
| 2. Acknowledgement transitions | `TRZ-ACK-001`–`TRZ-ACK-005` |
| 3. Crash recovery | `TRZ-PER-001`–`TRZ-PER-005`, `TRZ-IDN-008` |
| 3b. Stream identity | `TRZ-IDN-006`, `TRZ-IDN-007`, `TRZ-IDN-009`, `TRZ-RPL-004`, `TRZ-RPL-005` |
| 4. Deduplication | `TRZ-RPL-001`–`TRZ-RPL-003` |
| 5. Cursor gaps | `TRZ-RET-001`, `TRZ-RET-003`, `TRZ-RET-004` |
| 6. Broadcast fan-out | `TRZ-DLV-005`–`TRZ-DLV-010`, `TRZ-FAM-065`–`TRZ-FAM-072` |
| 7. Federated replay | `TRZ-FED-001`–`TRZ-FED-008` |
| 7b. Export retention and the remote pin kind | `TRZ-FED-001`, `TRZ-FED-004`, `TRZ-FED-005`; the other rules of this category are REFERENCE.md bindings, which carry no identifier |
| 8. Bridge ingress and egress | `TRZ-FAM-003`, `TRZ-DLV-004`, `TRZ-BND-003`, `TRZ-BRG-001`–`TRZ-BRG-036`; event-schemas.md External family `TRZ-FAM-128`–`TRZ-FAM-175`, `TRZ-FAM-178` |
| 9. Enrollment and authority | `TRZ-IDN-003`, `TRZ-SEC-008`–`TRZ-SEC-022`, `TRZ-FAM-105`–`TRZ-FAM-127` |
| 10. Search projection | none: §13.2 and §13.4 state no key-word requirement; this category exercises REFERENCE.md §13.2 |
| 11. HTTP binding | per fixture, in its `requirements` member: `TRZ-HTTP-*` of [`HTTP-BINDING.md`](protocol/HTTP-BINDING.md) and `TRZ-BIND-*` of PROTOCOL.md §22, and for a submission also `TRZ-ACC-001`–`TRZ-ACC-004`, `TRZ-RPL-006` and `TRZ-FAM-249` |
| 12. Standalone events | `TRZ-ENV-021`–`TRZ-ENV-035`, `TRZ-ENV-037`–`TRZ-ENV-044`, `TRZ-ENV-046`, `TRZ-ENV-051`, `TRZ-ENV-053`–`TRZ-ENV-059`, `TRZ-ENV-065`–`TRZ-ENV-072`, `TRZ-ENV-079`–`TRZ-ENV-102`, `TRZ-ENV-104`–`TRZ-ENV-120`, `TRZ-CNF-016`; event-schemas.md unknown protocol types `TRZ-FAM-004`, type names and classification `TRZ-FAM-179`–`TRZ-FAM-182`, `TRZ-FAM-187`–`TRZ-FAM-189`, `TRZ-FAM-192`–`TRZ-FAM-196`, the writer suffix `TRZ-FAM-237`, the Standalone family `TRZ-FAM-209`–`TRZ-FAM-233`, and the Key family `TRZ-FAM-240`–`TRZ-FAM-244`, `TRZ-FAM-247` |

No fixture category exercises `TRZ-GEN-001`, `TRZ-GEN-002`, `TRZ-IDN-002`,
`TRZ-IDN-004`, `TRZ-IDN-005`, `TRZ-PAY-002`, `TRZ-PAY-003`, `TRZ-BND-001`,
`TRZ-BND-002`, `TRZ-RET-002`, `TRZ-SEC-023`, `TRZ-SEC-024`,
`TRZ-VER-004`–`TRZ-VER-010`, `TRZ-HTTP-140`–`TRZ-HTTP-143`, `TRZ-HTTP-153`, `TRZ-BIND-030` or
`TRZ-FAM-063` (see the `answer` trace below). `TRZ-HTTP-140`–`TRZ-HTTP-143`,
`TRZ-HTTP-153` and `TRZ-VER-004`–`TRZ-VER-010` are rules for a client. A fixture states no TLS
connection and no redirect, and v1 has no procedure for a client on the event path.

**Two traces from fixture to identifier (1b).**

- `event-schema-stream-start-host-id-in-payload` (reject
  `stream_start_duplicate_envelope_field`) exercises `TRZ-FAM-045`: the
  `stream.start` payload does not repeat an envelope or `context` fact. The
  fixture also relies on `TRZ-FAM-041`, the closed `stream.start` field set.
- The `answer` constraint "`selected` is one of the question's `options`" is
  `TRZ-FAM-063`. No fixture of the v1 set exercises it yet.
  `event-schema-answer-missing-causation` (reject `answer_missing_causation_id`)
  exercises the neighbouring `answer` constraint `TRZ-FAM-062`, the required
  `causation_id`.

### Fixtures per role

A fixture's expected outcome is the decision of one party: a broker admits or
refuses, a bridge answers a source, a client refuses an enrollment, a reader
judges an event well-formed or malformed. The table below selects, for each
fixture `category` and `shape` of [`conformance/fixtures/`](../conformance/fixtures/),
the fixtures whose outcome each conformance role of
[PROTOCOL.md §21.1](protocol/PROTOCOL.md) decides. A claim of a role passes
every fixture that the table selects for that role or for a role it includes
(`TRZ-CNF-004`). The requirements of each role are in the index
[`protocol/requirements.md`](protocol/requirements.md).

The Selection column uses a closed vocabulary:

| Selection | The fixtures it takes |
|-----------|-----------------------|
| all | every fixture of the row |
| accept | every fixture whose `expected` is `accept` |
| client | every fixture whose `expected` is `accept`, and every `reject` fixture with `client_abort: true` |
| not client | every fixture except the `reject` fixtures with `client_abort: true` |
| only | the named fixtures |
| except | every fixture except the named ones |

For `reader`, `accept` means that the reader judges the event well-formed and
finds no signature that it checks invalid; `reject` means that it finds a
signature it checks invalid (`TRZ-ENV-033`, `TRZ-ENV-054`). A reader accepts
an event as well-formed when either the standalone rules or the full-event
rules pass, so a `reject` fixture of the full-event envelope and schema
categories is not a reader's rejection: an event can fail the full-event
rules and still pass the standalone rules (for example, a `context` without
`host_id`, `TRZ-ENV-028`). A fixture that needs broker state — a pin, an
attestation history, a registry, a configured algorithm set — is not selected
for `reader` either. The standalone category holds the reader's
malformed-event fixtures. The `writer` row names the accepted events that
pass the standalone rules with no invalid signature: a writer emits such an
event (`TRZ-ENV-032`), and the full-event-only reader cases are not writer
output. The role
`reference` marks fixtures that test REFERENCE.md bindings of the reference
product: they bind no role. `tools/requirement_ids.py`
(`make check-requirements`) fails when a `category` and `shape` of the
fixtures has no row, when a row names no existing fixtures, and when a named
fixture is not in its row. `requirement_ids.RoleModel.fixtures_of` computes
the selection of a role.

For `writer`, the row below selects the **candidate corpus**, not the
fixtures that a claim passes. The **effective selection** of a writer claim
is the candidate corpus plus the minimal input `write-minimal-application-type`,
after the namespace substitution and the eligibility filter of procedure
`write`. A writer claim passes every fixture of its effective selection
(PROTOCOL.md `TRZ-CNF-004`, `TRZ-CNF-013`). A writer claim that fails a check
of the claim (`namespaces` or intent, "Writer verdicts" in §12) fails before
any write. Then the harness builds no effective selection: each fixture of
the candidate corpus has the outcome `fail`, and the minimal input has no
entry (procedure `write`, "Claim checks first").

| Category | Shape | Role | Selection |
|----------|-------|------|-----------|
| `envelope` | — | `broker` | all |
| `envelope` | — | `reader` | accept |
| `event-schema` | — | `broker` | all |
| `event-schema` | — | `reader` | accept |
| `event-schema` | `identity-revision-trace` | `broker` | all |
| `signature` | — | `broker` | all |
| `signature` | — | `reader` | only `sig-keyrecord-roundtrip`, `sig-producer-core-verifies-queued`, `sig-producer-core-verifies-after-federation`, `sig-tampered-core-rejected`, `sig-tampered-subject-rejected` |
| `acknowledgement` | — | `producer` | all |
| `acknowledgement` | `delivery-trace` | `reference` | all |
| `crash-recovery` | — | `producer` | only `crash-uncommitted-not-sent` |
| `crash-recovery` | — | `broker` | only `crash-replay-idempotent` |
| `crash-recovery` | `reservation-recovery` | `broker` | all |
| `stream-identity` | — | `broker` | all |
| `deduplication` | — | `broker` | all |
| `cursor-gap` | — | `broker` | all |
| `broadcast-fanout` | — | `broker` | all |
| `broadcast-fanout` | `broadcast-receipts` | `reference` | all |
| `federated-replay` | — | `aggregator` | all |
| `federated-replay` | `export-retention-trace` | `reference` | all |
| `federated-replay` | `remote-pin-copy` | `reference` | all |
| `bridge` | — | `bridge` | all |
| `bridge` | `bridge-ingress` | `bridge` | all |
| `bridge` | `bridge-recovery` | `bridge` | all |
| `bridge` | `bridge-egress` | `bridge` | all |
| `enrollment` | `enrollment-transcript` | `broker` | not client |
| `enrollment` | `enrollment-transcript` | `producer` | client |
| `enrollment` | `enrollment-transcript` | `consumer` | client |
| `enrollment` | `enrollment-refusal-matrix` | `broker` | all |
| `search-projection` | `search-projection` | `reference` | all |
| `http-binding` | `http-exchange` | `broker` | all |
| `http-binding` | `http-enrollment` | `broker` | all |
| `standalone` | `standalone-event` | `reader` | all |
| `standalone` | `standalone-event` | `writer` | only `standalone-defaults-position-and-partial-context`, `standalone-es256-key-form-signed-valid`, `standalone-example-1-key-form-signed-valid`, `standalone-example-3-unknown-application-type-valid`, `standalone-ext-any-key-valid`, `standalone-key-form-unsigned`, `standalone-minimal-five-members-valid`, `standalone-reader-full-message-passes-both`, `standalone-ulid-actor-signature-pinned-valid`, `standalone-ulid-actor-signature-unverifiable`, `standalone-versioned-application-type-valid` |
| `standalone` | `standalone-stream` | `reader` | all |
| `standalone` | `standalone-check` | `reader` | all |
| `standalone` | `standalone-carried` | `reader` | all |
| `standalone` | `standalone-retention` | `reader` | all |
| `standalone` | `standalone-carriage` | `broker` | all |

Notes on the selection:

- In the `envelope` and `event-schema` categories, `reader` judges
  well-formedness only. Those fixtures give the reader no key: an
  `authority_key` or a pin in a fixture is broker state. Every signature in
  them is therefore unverifiable for the reader, which is not a failure
  (`TRZ-ENV-054`, `TRZ-ENV-055`).
- In the `signature` category, `reader` takes the `ed25519` producer
  signatures that verify, before and after broker annotations, and the two
  tampered cores whose signature is invalid. It omits the `es256` fixtures and
  `sig-alg-unsupported-rejected`, because a reader that does not verify an
  algorithm reports its signature as unverifiable, not invalid
  (`TRZ-ENV-054`; `ed25519` is the algorithm that every verifier supports,
  §17.2.4). It omits the key-encoding and container refusals, which are
  checks of a key record outside any event, and
  `sig-broker-sig-over-core-digest-tampered-core-rejected`, because a reader
  ignores broker annotations (`TRZ-ENV-035`).
- `ingress` and `leaf` have no selected fixture. The ingress-only producer is the
  source side of the bridge, whose fixtures decide the bridge's answer. `writer` has
  only the fixtures of the `standalone` category that the table names.
- A federated-replay fixture decides the sourcing domain's outcome, so it is
  selected for `aggregator`; a `leaf` claim includes `broker`.
- An HTTP-binding fixture states the client's requests as its input and the
  broker's responses as its expected outcome, so it is selected for
  `broker`. A fixture's `requirements` member can cite a client requirement
  (for example the identical repeat of `TRZ-HTTP-052`): the fixture shows
  that requirement in use but does not judge a client. "Running conformance
  against an implementation" below states the procedures, and what v1 of them
  does not test on the client side.
- The enrollment transcripts decide both sides. A rejection with
  `client_abort: true` is the client's refusal against its anchor, so it is
  selected for the enrolling client roles; the other rejections are the
  broker's.

### 1. Envelope validation (PROTOCOL.md §3, §4, §6.1, §11, §19)

| Fixture | Expected |
|---------|----------|
| `envelope-valid-message` | accept |
| `envelope-human-cli-message` | accept (a `human` principal, closed human `context`, `direct` to `target.kind: actor`) |
| `envelope-service-status` | accept (a `service` principal, closed service `context`, `domain` broadcast) |
| `envelope-device-presence-via-bridge` | accept (bridge `service` producer, `on_behalf_of {kind: device}`, ingress-only origin) |
| `envelope-missing-event-id` | reject (`missing_required_field:event_id`) |
| `envelope-oversized-inline-no-attachment` | reject (`inline_event_too_large`) |
| `envelope-unsupported-schema-major` | reject (`unsupported_schema_major`) |
| `envelope-unknown-ext-preserved` | accept (ext field preserved) |
| `envelope-invalid-ulid-rejected` | reject (`invalid_identity_ulid`) |
| `envelope-retired-field-rejected` | reject (`retired_field` — a retired top-level name is never preserved) |
| `envelope-actor-id-uuidv7-rejected` | reject (`actor_id_not_ulid` — `actor.id` is ULID-only) |
| `envelope-actor-kind-missing` | reject (`missing_required_field:actor.kind`) |
| `envelope-retired-type-session-start` | reject (`retired_type` — `session.*` → `stream.*`) |
| `envelope-retired-scope-runner` | reject (`retired_scope` — `runner` → `host`) |
| `envelope-target-on-host-broadcast` | reject (`target_on_broadcast_scope`) |
| `envelope-target-kind-human` | reject (`target_kind_invalid` — a kind is never an address) |
| `envelope-direct-without-target` | reject (`target_required`) |
| `envelope-host-broadcast-missing-host-id` | reject (`missing_context_field:host_id`) |
| `envelope-unknown-context-field` | reject (`unknown_context_field` — `context` is closed) |
| `envelope-runtime-revision-on-human` | reject (`runtime_revision_on_non_agent`) |
| `envelope-on-behalf-of-agent-forbidden` | reject (`delegated_agent_forbidden`) |
| `envelope-on-behalf-of-unknown-field` | reject (`unknown_on_behalf_of_field` — the delegation object is closed to `{kind, id}`) |
| `envelope-payload-content-type-incoherent` | reject (`payload_content_type_incoherent`) |
| `envelope-payload-base64url-noncanonical` | reject (`payload_content_type_incoherent` — the inline binary form is **canonical** base64url: `"A"` has the alphabet but an encoded length ≡ 1 (mod 4), so it decodes to nothing, §11.3) |
| `envelope-content-type-malformed` | reject (`content_type_invalid` — `content_type` is the RFC 7231 §3.1.1.1 grammar, the same scanner as a CloudEvents `datacontenttype`) |
| `envelope-type-control-character` | reject (`envelope_control_character` — `type` is projected verbatim as `io.trenza.<type>`, and a CloudEvents attribute carries no C0/DEL) |
| `envelope-subject-control-character` | reject (`envelope_control_character` — same rule for the other verbatim-projected string) |
| `envelope-payload-integer-beyond-2p53` | reject (`json_domain_violation` — the closed JSON domain covers every Trenza document: `9007199254740993` (2⁵³ + 1) is above the integer limit of 2⁵³ and has no exact binary64 form) |
| `envelope-attachment-byte-length-beyond-2p53` | reject (`json_domain_violation` — the rule reaches the `attachment` object too) |

### 1b. Event-type schemas (PROTOCOL.md §5, [`event-schemas.md`](event-schemas.md))

| Fixture | Expected |
|---------|----------|
| `event-schema-ack-valid` | accept (ack carries `acked_event_id` + ladder `state`) |
| `event-schema-ack-recipient-valid` · `event-schema-ack-recipient-host-valid` | accept (a broker receipt names its one recipient with the typed optional `recipient {principal, host_id?}`, an additive `schema_minor` 1 member; `host_id` only for a host-keyed delivery row — [`event-schemas.md`](event-schemas.md), PROTOCOL.md §6.2, §19) |
| `event-schema-ack-recipient-unknown-member-rejected` · `event-schema-ack-recipient-missing-principal-rejected` · `event-schema-ack-recipient-host-id-not-ulid-rejected` | reject (`ack_recipient_invalid` — `recipient` is a **closed** object, `principal` is required, both ids are ULIDs) |
| `event-schema-ack-recipient-wrong-state-rejected` | reject (`ack_recipient_state_invalid` — valid only on `delivered` / `processed`) |
| `event-schema-ack-recipient-minor-zero-rejected` | reject (`ack_recipient_requires_minor` — an additive field needs `schema_minor ≥ 1`) |
| `event-schema-answer-missing-causation` | reject (`answer_missing_causation_id`) |
| `event-schema-identity-revision-valid` | accept |
| `event-schema-identity-revision-stale-epoch` | reject (`identity_revision_stale_epoch`) |
| `event-schema-stream-start-valid` | accept (signed; payload = `store_label` + `protocol_capabilities`; `producer_seq` 1) |
| `event-schema-stream-end-valid` | accept (signed) |
| `event-schema-stream-meta-valid` | accept (revisable subset: `protocol_capabilities` / `account_alias`) |
| `event-schema-group-membership-valid` | accept (signed; `{group, actor_id, op}`) |
| `event-schema-stream-start-host-id-in-payload` | reject (`stream_start_duplicate_envelope_field`) |
| `event-schema-stream-start-store-label-path` | reject (`store_label_invalid`) |
| `event-schema-stream-start-unsigned` | reject (`control_event_unsigned`, Phase A: nothing advances) |
| `event-schema-runtime-revision-from-service` | reject (`type_not_allowed_for_kind` — `runtime.revision` is agent-only) |
| `event-schema-key-succession-minor-3-valid` | accept (a direct submission of a full `key.succession` at `schema_minor` 3: the catalog of the event's own minor holds the type for every kind, and the payload schema is met; no exchange meaning — `TRZ-FAM-250`; for a claim below minor 3, `submit` expects `type_not_allowed_for_kind`) |
| `event-schema-key-succession-minor-2-rejected` | reject (`type_not_allowed_for_kind` — the same event at `schema_minor` 2, whose allowed-types table has no `key.succession` row, `TRZ-FAM-250`) |
| `event-schema-key-succession-payload-invalid-rejected` | reject (`key_succession_payload_invalid`, not a wire code, so `submit` expects `envelope_invalid` — a `key.succession` at `schema_minor` 3 whose payload has neither `to` nor `next_key_id`, `TRZ-FAM-240`; for a claim below minor 3, `submit` expects `type_not_allowed_for_kind`) |
| `event-schema-enrollment-pending-by-broker-principal` | accept (published by the **enrolling broker principal** on its own stream: the operator-visible notice, carrying the candidate `KeyRecord` and the host **proposal** `{id}｜{new}`) |
| `event-schema-identity-revision-genesis-by-broker-principal` | accept (the genesis an enrolment writes, published by the broker as itself and signed with its **effective** attested key — the one route a genesis has) |
| `event-schema-enrollment-decision-by-broker-principal` | accept (an attested broker principal decides; the domain root and an attested broker key are the only two authorities in v1) |
| `event-schema-genesis-revision-by-authority-principal-rejected` | reject (`authority_invalid` — the same genesis payload, published by the **domain authority principal** and root-signed on its own stream. Every signature verifies and it is still refused: the genesis has exactly one route, so an enrolment's first fact is attributable to the broker that made the pin. Non-genesis `authority: "enrollment"` revisions — an operator rotation or revocation at `key_epoch ≥ 2` — keep both routes) |
| `event-schema-authority-event-attestation-pre-activation-rejected` | reject (`sig_invalid` — a second attestation naming a **new** key whose `not_before` is still in the future: it is not a candidate, the pin has not moved, so signing early fails Phase A) |
| `event-schema-authority-event-attestation-pre-activation-current-key-accepted` | accept (the same staged rotation signed by the key that is effective **now**: staging the next attestation never moves the pin early) |
| `event-schema-authority-event-attestation-superseded-key-rejected` | reject (`sig_invalid` — both windows contain `broker_time` and the event is signed by the **older** key; selection is by the greatest `not_before`, so the older key is permanently superseded while its own `valid_until` still stands) |
| `event-schema-authority-event-attestation-overlap-current-key-accepted` | accept (the same overlap signed by the **newer** key: the overlap is a hand-over window for relying parties, never a period of two live pins) |
| `event-schema-authority-event-attestation-latest-expired-rejected` | reject (`authority_invalid` — the newer attestation activated and then expired while the older one's window still holds; Phase A passes against the still-effective newer key and the **authority** fails: supersession is permanent, so there is no silent fall-back) |
| `event-schema-authority-event-attestation-superseded-after-expiry-rejected` | reject (`sig_invalid` — the mirror case signed by the older key, which is not the pin at all: a lapsed broker cannot reach back to a superseded key) |
| `event-schema-authority-event-attestation-ambiguous-rejected` | reject (`authority_invalid` — two attestations naming different keys with **equal** `not_before`: there is no greatest one, so the state is refused rather than resolved by list, document or arrival order) |
| `event-schema-authority-event-attestation-expired` | reject (`authority_invalid` — Phase A passes; the effective attestation's window has closed at `broker_time`) |
| `event-schema-authority-event-attestation-revoked` | reject (`authority_invalid` — the broker principal keeps its identity and holds no authority) |
| `event-schema-authority-event-unrelated-key` | reject (`authority_invalid` — an ordinary principal, neither the authority principal nor an attested broker) |
| `event-schema-authority-event-root-key-actor-mismatch` | reject (`sig_invalid` — the actor is the broker principal, the signature is by the root key: Phase A verifies against the **actor's own pin**) |
| `event-schema-enrollment-decision-valid` | accept (signed; `{enrollment_id, decision, host_id?, delegation?, reason?}` — the authority selects the host binding and issues the delegation) |
| `event-schema-authority-attestation-valid` | accept (signed; **both** forms of the **portable artifact**: `{broker_id, broker_key, domain, not_before, valid_until, sig}` and `{broker_id, revoked: true, sig}` — the inner `sig` by the domain authority key travels with the payload, and the fixture's `authority_key` lets the validator verify it) |
| `event-schema-identity-revision-root-rotation-valid` | accept (signed; the portable **root-rotation** artifact: the one revision carrying `grace_until` and an inner `sig`, so a challenge's `root_chain` lifts it verbatim) |
| `event-schema-principal-grants-valid` | accept (signed; `{actor_id, delegation}` — the only way a grant changes after enrollment) |
| `event-schema-protocol-revision-supported-algs-valid` | accept (`supported_algs`, the negotiation input `alg_unsupported` is decided against, §19) |
| `event-schema-enrollment-decision-unsigned` | reject (`control_event_unsigned`, Phase A) |
| `event-schema-authority-attestation-unsigned` | reject (`control_event_unsigned` — an unsigned attestation would let any writer on the authority stream mint a broker delegation) |
| `event-schema-enrollment-decision-unknown-decision` | reject (`enrollment_decision_invalid` — the vocabulary is `approve｜reject`) |
| `event-schema-authority-attestation-both-forms` | reject (`attestation_form_invalid`) |
| `event-schema-authority-attestation-artifact-unsigned` | reject (`attestation_artifact_unsigned` — the envelope `sig` says who published it; the **inner** `sig` is what makes the artifact portable) |
| `event-schema-authority-attestation-artifact-key-id-mislabeled` | reject (`key_id_mismatch` — the inner signature verifies, but its `key_id` names another key; the rule reaches inner artifact signatures too) |
| `event-schema-identity-revision-grace-on-ordinary-rotation` | reject (`root_rotation_form_invalid` — `grace_until` and an inner `sig` exist only on the root rotation) |
| `event-schema-authority-attestation-es256-broker-key` | reject (`key_alg_not_ed25519` — broker and authority keys are `ed25519`, so a bootstrap client verifies before any negotiation) |
| `event-schema-principal-grants-agent-delegation` | reject (`delegation_kind_invalid` — an agent is never a delegate) |
| `event-schema-principal-grants-duplicate-kind` | reject (`delegation_kind_invalid` — a grant is a **set**; an *empty* array is valid and removes every grant) |
| `event-schema-sig-key-id-not-derived` | reject (`sig_key_id_malformed` — `sig.key_id` is the content-derived `key_id` of the signing `KeyRecord`, never a `<actor_id>#k<epoch>` label) |

Every other declared v1 type keeps its positive `event-schema-<type>-valid`
fixture.

### 1c. Producer signature scope and the algorithm profiles (PROTOCOL.md §4.7, §17.2.4) — real vectors

These are **executable** vectors, not placeholders: reproducible from committed
seeds and verified with real cryptography by
[`tools/signature_vectors.py`](../tools/signature_vectors.py) (`make check-signatures`).
The `es256` signatures are produced with **deterministic** ECDSA (RFC 6979) and
normalized to low S, so regenerating the corpus never rewrites them.

Every `sig.key_id` and `broker_sig.key_id` in the corpus is the **content-derived
`key_id`** of the signing `KeyRecord` (§4.3, §17.2.4) — one definition of
`key_id` everywhere a key is named, in an envelope, a pin store, a token
`issuer` and an enrollment transcript alike. The validator enforces the shape
(unpadded base64url of a 32-byte digest), so the retired `<actor_id>#k<epoch>`
label cannot return. The fixtures name three committed test keys by their
derived ids — the producer and broker keys of
[`tools/signature_vectors.py`](../tools/signature_vectors.py) and the domain
authority key of [`tools/enrollment_vectors.py`](../tools/enrollment_vectors.py).

**Core scope** — what a producer signature covers (§4.7):

| Fixture | Expected |
|---------|----------|
| `sig-producer-core-verifies-queued` | accept (real signature verifies before annotation) |
| `sig-producer-core-verifies-after-federation` | accept (the **same** signature verifies after `origin_broker_id`/`origin_seq`/`broker_time`/`recv_seq`/`core_digest`/`broker_sig` are appended; `core_digest` = SHA-256 over the JCS producer-signed core; `broker_sig` verifies over `{event_id, core_digest, origin_domain, origin_seq, broker_time}`) |
| `sig-tampered-core-rejected` | reject (`producer_signature_invalid` — a covered-field change fails verification) |
| `sig-tampered-subject-rejected` | reject (`producer_signature_invalid` — `subject` is inside the producer-signed core (§4.3, §4.7); re-pointing an event at another entity without re-signing fails) |
| `sig-broker-sig-over-core-digest-tampered-core-rejected` | reject (`core_digest_mismatch` — a federated event with **no** producer signature whose core was tampered with after acceptance: `broker_sig` still verifies, and the digest recomputed from the received core does not match the attested one, §14.6) |

**Key records and the closed validation profiles** (§17.2.4). Each vector
carries **exactly one** defect, and the verifier requires the profile to produce
exactly the `reject_reason` the vector declares — a vector cannot claim a rule it
does not break:

| Fixture | Expected |
|---------|----------|
| `sig-es256-producer-core-verifies` | accept (a 33-byte compressed P-256 key, a 64-byte IEEE P1363 `r ‖ s` value with low S, SHA-256 over the JCS bytes) |
| `sig-keyrecord-roundtrip` | accept (a `KeyRecord` serialized, parsed and re-derived: `JCS({alg, public_key})` → SHA-256 → unpadded base64url reproduces its `key_id`) |
| `sig-key-id-mismatch-rejected` | reject (`key_id_mismatch` — a record carrying another key's derived id; `key_id` is content-derived and never chosen by its bearer) |
| `sig-alg-unsupported-rejected` | reject (`alg_unsupported` — an algorithm outside the domain's `supported_algs`) |
| `sig-padded-base64url-rejected` | reject (`encoding_not_canonical` — the accepted signature with its base64url padding restored) |
| `sig-ed25519-noncanonical-key-rejected` | reject (`key_not_canonical` — `y = p`, a second spelling of `y = 0`) |
| `sig-ed25519-small-order-key-rejected` | reject (`key_small_order` — the identity point proves possession of nothing) |
| `sig-ed25519-s-ge-l-rejected` | reject (`signature_scalar_out_of_range` — the malleable twin with `L` added to `s`) |
| `sig-es256-high-s-rejected` | reject (`signature_high_s` — `n − s`: low S is mandatory, so the twin is a distinct, rejected value) |
| `sig-es256-der-rejected` | reject (`signature_encoding_invalid` — the same `(r, s)` in the ASN.1 DER form an ECDSA library returns) |
| `sig-es256-r-zero-rejected` | reject (`signature_scalar_out_of_range` — `r = 0`) |
| `sig-es256-s-zero-rejected` | reject (`signature_scalar_out_of_range` — `s = 0`) |
| `sig-es256-uncompressed-key-rejected` | reject (`key_encoding_invalid` — the 65-byte `0x04 ‖ x ‖ y` form of the same valid point: one key, one encoding, one `key_id`) |
| `sig-es256-off-curve-key-rejected` | reject (`key_not_on_curve` — an `x` with no `y` on P-256) |
| `sig-es256-x-ge-p-rejected` | reject (`key_x_out_of_range` — `x = p` is not a field element) |
| `sig-container-key-id-mislabeled-rejected` | reject (`key_id_mismatch` — the signature verifies perfectly and the container names **another** key; the label is checked before the cryptography) |
| `sig-es256-wrong-key-rejected` | reject (`signature_invalid` — every profile rule passes and the curve arithmetic is what fails) |

The verifier recomputes the producer-signed core (stripping `sig`, `broker_sig`,
`core_digest`, and the broker/receiver fields), canonicalizes it (JCS), and
checks the signature against the committed public key; a tampered core fails,
and the queued and federated forms carry an identical signature. For the
federated form it also recomputes `core_digest` and verifies `broker_sig` over
the digest and origin facts, so a federation peer can check the core without
the producer's key.

The profiles themselves live in
[`tools/key_profiles.py`](../tools/key_profiles.py), which implements the
encoding rule, the key and point checks, the scalar ranges, the content-derived
`key_id`, and a **pure-stdlib verification of both algorithms**. The corpus is
therefore checked by two independent implementations: `make check-fixtures` uses
that one, `make check-signatures` uses the `cryptography` library, and the unit
tests cross-check them against each other in both directions.

### 1d. Identity revision (PROTOCOL.md §17.2)

| Fixture | Expected |
|---------|----------|
| `event-schema-identity-revision-valid` | accept (signed, exactly one operation) |
| `event-schema-identity-revision-unsigned` | reject (`identity_revision_unsigned`) |
| `event-schema-identity-revision-both-ops` | reject (`identity_revision_not_exactly_one_op`) |
| `event-schema-identity-revision-stale-epoch` | reject (`identity_revision_stale_epoch`) |
| `event-schema-identity-revision-revocation-missing-retire` | reject (`revocation_form_invalid` — the revocation form is a closed key set with `retire` required, §17.2, §19) |
| `event-schema-identity-revision-rotation-with-retire` | reject (`revocation_form_invalid` — `retire` belongs to the revocation form only) |
| `event-schema-identity-revision-retire-self-signed` | reject (`retire_not_authorized` — retirement is authority-only) |
| `event-schema-identity-revision-unknown-member` · `event-schema-identity-revision-revoked-false` | reject (`identity_revision_form_invalid` — the forms are **exact** key sets; an unknown member or `revoked: false` on a rotation is refused, §17.2, §19) |
| `event-schema-identity-revision-root-form-on-ordinary-subject` · `event-schema-identity-revision-root-rotation-missing-artifact` | reject (`root_rotation_form_invalid` — the root form is selected by the **subject**, never by the presence of its members: an ordinary subject may not carry them, and a root subject's rotation must be the portable six-field artifact) |

#### The `identity-revision-trace` shape (PROTOCOL.md §17.2)

The `identity.revision` rules are a **precedence** over a subject's pin — the
transport fence, then Phase A (the authority partition, the predecessor-key
rule), then Phase B (the subject state, the dense-epoch rule, the operation) —
so their fixtures are **traces**, not single envelopes. A fixture with
`"shape": "identity-revision-trace"` (category `event-schema`) carries a
`subject` `{kind: ordinary｜broker｜root, state: pinned｜suspended｜retired,
key_epoch, key, history_keys?, other_keys?}` — `key` is the **current key** as a
label (`null` while suspended or retired), `history_keys` the labels its own pin
history holds, `other_keys` the labels every other history the domain holds
(another principal's, a broker attestation's, the root's, an applied remote
copy's) — a rotation or attestation to any of them is `key_already_enrolled`;
an optional `remote` pin `{state, key_epoch, key, cursor, history_keys,
other_keys?, reserved_keys?}` for another domain — a **replica** of the
subject's own history, applied in home-log order (§14.6), so the one key
namespace between home and copy is the home's: the copy is never ahead of the
home; `history_keys` is **required** (`[]` at genesis) and, with the current
key, declares the copy's **position** in the home's ordered key list — a
prefix of the home's, consistent with the copy's epoch (its keys plus the
home's revocation epochs), advanced by every applied rotation and by every
operator resolution (which consumes the home's record without pinning it) —
and **every `apply` step mirrors a revision the home made** — at a pre-trace
epoch the home's **next key in order** from that position or a revocation the
home's declared state has
room for (its epoch count minus its keys, one fewer strictly before the
current epoch of a suspended or retired home; a retirement only at the last
epoch of a retired home; a suspension at the last epoch only of a suspended
home), and at a trace epoch exactly the revision the home accepted
there; a copy that applies every record up to the home's own epoch holds the home's
state (an epoch resolved as *collided, not applied* after a `key_collision`
stop is the exception: that copy stays `suspended` with no key until a later
home revision is applied) —
so a record the home refused (`key_already_enrolled`) can never be certified
applied: a divergent record is either ill-formed or, when it re-pins a key the
copy's own history holds, the `key_collision` **decision** of
`identity-revision-remote-apply-rejects-own-historical-key`. That refusal is
a **runtime obligation** of REFERENCE.md §14.2 against a divergent source;
the corpus models it at pre-trace epochs, where the copy's history is the
witness (`other_keys`: the labels its other
histories hold — an applied rotation to one of them is `key_collision` and
stops the source; `reserved_keys`: the labels a pending local rotation there
has claimed at its reservation — an applied rotation to one of them is
`deferred`, cursor unadvanced, until the claim resolves; every such set, the
subject's `history_keys` included, is duplicate-free and pairwise disjoint
with the others and with the current key — one owner per key, so a claim can
never mask a durable collision — and a `deferred`, `discarded` or `resolved`
ending is `transition-valid`, never `accept`),
and ordered `steps`, each one of: a **`revision`** (`route: self｜authority`,
`operation: rotation｜revocation`, `key_epoch`; a self revision names the
`signer_epoch` of the key that signed it, an authority revision its
`publisher` — `root`, `broker`, or either from another domain; a revocation
carries `retire`; a rotation names the **`key`** it installs; `reserve_only:
true` marks a **reserved decision** with no record in the log yet, `append_only:
true` one whose record is appended as well — reservation and append are
**distinct, monotonic** states of §9, and nothing takes effect until a
`barrier` step), an **`attest`** — a broker principal's `authority.attestation`
naming a `key` (its enrollment at epoch 1 when `unattested`, its rotation
otherwise), or `revoke: true`, the revocation form that retires it for good —
a **`publish`** over a named credential (also `reserve_only` / `append_only`),
an **`append`** that lands a reserved record, a **`reissue`** naming the
credential it mints — per-host credential re-issuance proven by the current pin
(§17.2.2), which revokes the previous one, makes a restored subject usable
again, and is the one step the enrollment responder may run while a
reservation is pending — an **`apply`** of a replicated revision at the remote
domain (`origin_seq` must be the remote `cursor + 1`; the closed v1 forms hold:
a rotation names its `key` and carries no `retire`, a revocation carries a
boolean `retire` and no `key`; the effect and the cursor are one transaction,
§14.6; `resolve: true` is the operator's resolution of a `key_collision`), a
**`crash`** after a reserved decision, or the **`barrier`** that finalizes a
landed record **as recorded** — never re-judged against the restart state — or
discards a reservation whose record never landed (a landed record can never
take that branch), before admission resumes. The subject's `kind` and `state`
obey the authority partition: a broker has no `suspended` state, the root is
only ever `pinned`, an ordinary principal is never `unattested`. Every step states its `outcome` `{phase:
transport｜A｜B｜log｜crash｜barrier｜apply, result, reject_reason?,
sequence_consumed}`; an **accepted effect MUST state its complete post-state**
— locally `{state, key_epoch, key, credentials, streams}`, at the remote
`{state, key_epoch, key, streams, cursor}` — so a fixture cannot certify a
rotation without the key it installed, nor a retirement by naming the pin state
alone, and a refusal may state the unchanged state. `tools/validate_fixtures.py`
**recomputes every step from the §17.2 rules** and refuses a trace whose stated
outcome or resulting state differs, refuses any admission step while a
reservation is pending, and refuses a trace that ends with one, so the corpus
can state only what the precedence table gives. `expected` is `reject` (the last step refuses, with the
top-level `reject_reason`), `accept`, or `transition-valid` (a multi-step trace).

| Fixture | Expected |
|---------|----------|
| `identity-revision-self-after-self-conflict` · `-authority-after-self-conflict` · `-self-after-authority-conflict` · `-authority-after-authority-conflict` | transition-valid (the four signer orders: the first revision admitted at an epoch is pinned; the loser — bindable in Phase A under the predecessor rule — is `identity_conflict` in Phase B and consumes exactly one sequence on its own stream) |
| `identity-revision-self-signed-by-non-predecessor` | reject (`sig_invalid`, Phase A — a self revision is signed by the key pinned at `key_epoch − 1`, nothing written) |
| `identity-revision-self-epoch-gap-unbindable` | reject (`sig_invalid`, Phase A — no predecessor pin exists for a gapped self revision; the gap code is authority-route only) |
| `identity-revision-authority-epoch-gap` | reject (`identity_epoch_gap`, Phase B — epochs are dense) |
| `identity-revision-stale-after-successor` | transition-valid (`e`, then `e+1`, then a late distinct `e` → `identity_revision_stale_epoch`: conflict holds exactly while the pinned epoch equals the revision's) |
| `identity-revision-authority-outside-home-domain` | reject (`authority_invalid` — authority never crosses a domain; the home is the domain of the genesis) |
| `identity-revision-remote-applies-home-order` · `identity-revision-replicated-retirement-applied-with-cursor` | transition-valid (another domain applies, never admits; each complete effect — the frozen epoch and retired streams included — is committed with the cursor advanced to the record's `origin_seq`, and a cursor advanced without the effect or an effect without the cursor is refused; the remote pin converges to the home pin) |
| `identity-revision-suspend-revokes-credentials` · `-live-connection-fenced` · `-self-revocation-lost-reply-receipt` | transition-valid (a revocation with `retire: false` suspends and revokes every credential in one transaction; the transport fence refuses a live connection at its next request, atomically with the request's effect; the `principal_suspended` refusal is the receipt of a self-revocation whose reply was lost) |
| `identity-revision-suspended-self-refused-at-transport` | reject (`principal_suspended` at the transport — a suspended subject's own revision never reaches admission, no sequence consumed) |
| `identity-revision-restore-then-reissue` · `identity-revision-restore-reissue-then-self-rotation` | transition-valid (an authority rotation restores the pin but never a credential issued under a retired key — `credential_revoked` until the subject re-issues per host with the restored key; re-issuance is refused `principal_suspended` before the restore; after it the subject publishes and rotates itself again) |
| `identity-revision-suspended-again-advances-epoch` · `identity-revision-suspended-then-retired` | accept (a further authority revocation advances the suspended epoch; retirement is the suspended state's second exit) |
| `identity-revision-retire-absorbing` | transition-valid (`retire: true` freezes the pin at the accepted epoch, revokes every credential and retires every stream in the admitting transaction — the complete post-state is asserted; a later authority rotation is `actor_retired`) |
| `identity-revision-retire-redriven-after-crash` · `identity-revision-rotation-redriven-after-crash` | transition-valid (a reserved, appended but uncommitted record has no effect — the subject is still pinned with its old key — and admission resumes only after the barrier finalizes the recorded decision's complete effect, key included; the trace fails if the barrier is removed or the key is lost on re-drive) |
| `identity-revision-reserved-publish-survives-reissue-in-window` | transition-valid (reserve → append → a re-issuance by the enrollment responder revokes the credential the publish arrived on → crash → the barrier finalizes the **recorded** decision: accepted, sequence consumed, never re-judged; the old credential is refused only afterwards) |
| `identity-revision-reservation-lost-append-discarded` · `identity-revision-reserve-then-append-then-finalize` | transition-valid (reservation and append as distinct, monotonic steps: a reservation whose record never reached the log is discarded by the barrier — nothing consumed, the pin unchanged, the retry a fresh admission; a reservation whose record was appended is finalized from the recorded decision, and can never be discarded) |
| `identity-revision-broker-retired-by-attestation-revocation` | transition-valid (the revocation form of `authority.attestation` retires a broker principal for good — pin frozen, credential revoked, streams retired — and a later attestation to a fresh key is `actor_retired`; the kind/state matrix refuses a suspended broker, a suspended or retired root, and an unattested ordinary principal as inputs) |
| `identity-revision-broker-attestation-key-collision` · `identity-revision-root-rotation-to-used-key` · `identity-revision-rotation-to-applied-remote-key` | transition-valid · reject · reject (`key_already_enrolled` — the namespace of the key rule is every history the domain holds: a broker's `authority.attestation`, the root's rotation and an ordinary rotation are each refused a key another history binds, an applied remote copy's included) |
| `identity-revision-cross-home-duplicate-key-halts-source` | reject (`key_collision` — two homes introduced one key for two principals; the applying domain refuses the replicated rotation and stops the source with the cursor unadvanced, like an `origin_conflict`; the remote `other_keys` are the labels its other histories hold) |
| `identity-revision-remote-apply-rejects-own-historical-key` | reject (`key_collision` — the copy, behind the home, applied k2 → k3 and the next record rotates **back to k2**, a key the copy's own history holds and one the home never made; the finalizer retains that history across applies and refuses the record, cursor unadvanced — a key is never pinned twice, not even by its own principal, the home would have refused it `key_already_enrolled`, and the diagnostic names the subject itself; REFERENCE.md §9.3, §14.2) |
| `identity-revision-remote-apply-defers-on-reserved-claim` | transition-valid (`deferred` — the key the applied rotation names is one a **pending local rotation at the remote claimed at its reservation** (`remote.reserved_keys`); the claim is exclusive but transient, so the finalizer **defers**: nothing committed, the record left at the head of the source, cursor unadvanced, no stop and no operator — it re-tries once the claim became a pin (then `key_collision`) or was discarded (then the record applies); REFERENCE.md §9.2 step 6, §14.2) |
| `identity-revision-retired-authority-restore-refused` | reject (`actor_retired`, Phase B) |
| `identity-revision-retire-self-refused` | reject (`retire_not_authorized`, Phase B — the subject stays pinned) |
| `identity-revision-retired-self-refused-at-transport` | reject (`principal_retired` at the transport) |
| `identity-revision-broker-over-broker-refused` · `identity-revision-root-revocation-refused` · `identity-revision-root-rotation-by-broker-refused` | reject (`authority_invalid`, Phase A — the authority partition: a broker principal changes only through `authority.attestation`; the root rotates only through its own form and is never revoked) |
| `identity-revision-root-rotation-equal-epoch-conflict` | transition-valid (the root is inside the linearization: the second distinct root rotation at an epoch is `identity_conflict`) |
| `identity-revision-rotation-to-own-historical-key` · `identity-revision-rotation-to-another-principals-key` | transition-valid · reject (`key_already_enrolled`, Phase B — a key belongs to one principal for all time and is never pinned twice: the subject's `history_keys` and other principals' `other_keys` are the labels the rule reads) |
| `identity-revision-mixed-authority-revocation-then-self-rotation` · `-mixed-self-revocation-then-authority-rotation` · `-mixed-self-rotation-then-authority-revocation` | transition-valid (mixed operations: a self loser after a winning *revocation* is refused at the transport and consumes no sequence, unlike a rotation-vs-rotation loser; conflict, then restore; conflict, then suspension at the next epoch) |

The Authority-family fixtures carry **real** envelope signatures and, for the
portable artifacts, real inner signatures. Each states what it is judged under —
`authority_key` (the domain root), `authority_actor_id` (the authority
principal), `attestations` (the attestation state) and `broker_time` — and the
validator **recomputes** both halves of §17.2.3. `attestations` belongs to this
**control-plane** shape, where the verifier reads the domain's attestation state
from the log: on the enrollment channel a bootstrap client has no log, so there
is no such member and authority is judged only against what the broker
**presented** on the wire (§9). A **broker is a principal**:
`actor.id = broker_id`, its own stream, its pinned key the `broker_key` of its
**effective attestation**. There is no `signer_authority` assertion any more —
the check is decided, not declared.

The **effective attestation** at an instant is deterministic, so two
implementations reading one attestation state pin one key: a revocation form for
the broker leaves it with **none**; otherwise the candidates are its attesting
forms with `not_before ≤ broker_time`, and the effective one is the candidate
with the **greatest** `not_before`; two candidates sharing that `not_before` are
ambiguous (the authority MUST NOT issue such a pair) and the broker again has
none. A newer attestation therefore **permanently supersedes** the older ones,
even while their own windows still hold, and an attestation that has not
activated yet moves nothing. The checks then run in a fixed order: **no
effective attestation** (none, ambiguous, or revoked) → `authority_invalid`; the
envelope signature against the pin → `sig_invalid`; the pinned attestation's
`valid_until` at `broker_time` → `authority_invalid`.

The **genesis `identity.revision`** (`authority: "enrollment"`, `key_epoch: 1`)
has exactly ONE route: the broker that committed the enrollment publishes it as
the broker principal, signed with its effective attested key. Published by any
other principal — the domain authority principal included, root-signed on its
own stream — it is `authority_invalid`, so an enrolment's first fact is
attributable to the broker that made the pin. Non-genesis
`authority: "enrollment"` revisions (an operator rotation or revocation at
`key_epoch ≥ 2`) may still come from either authority.

`new_key` is a **`KeyRecord`** `{alg, key_id, public_key}` (§17.2.4), not a bare
key string: the validator re-derives its `key_id` from `{alg, public_key}` and
runs the algorithm's key profile, and `key_epoch` rides on the revision, never
on the record.

### 2. Acknowledgement transitions (PROTOCOL.md §7; model: Acknowledgement)

| Fixture | Expected |
|---------|----------|
| `ack-ladder-valid` | transition-valid |
| `ack-regression-rejected` | transition-invalid |
| `ack-compact-before-authorizing-ack` | transition-invalid |
| `ack-compact-upstream-policy-requires-replicated` | transition-invalid |

#### The `delivery-trace` shape (REFERENCE.md §7.3, §7.4, §12.1; model: DeliveryResponder)

The `delivered` / `processed` rungs are *produced* by the broker's delivery
responder and its one outbox, and three rules of that producer are observable only
across several requests, so their fixtures are **traces**. A fixture with
`"shape": "delivery-trace"` (category `acknowledgement`, `expected:
transition-valid`) carries the `rows` (delivery rows: `event` label, event `type`,
the `recipient {principal, host_id?}` the row's key names), the outbox `bound_bytes`,
the broker cursor's `next_producer_seq`, the un-emitted rows before the first step
(`outbox_before`: `{producer_seq, bytes}`), and ordered `steps` — `fetch`
(`fetch_id`, `batch`, `projected_bytes` of the receipt each non-`ack` row would
author), `ack` (`processed`, `projected_bytes`), `enroll_commit`
(`projected_bytes`) and `emit`. Each step states its `outcome`, the `receipts` it
authored (event, rung, `producer_seq`, `bytes`, `recipient`), the typed
`outbox_full` `refusal` `{size, bound, oldest_producer_seq}` where refused, and the
complete `after` state (`rows`, `next_producer_seq`, `unemitted`, `outbox_bytes`,
`fetch_ids_used`). The validator **recomputes every step** and compares the whole
state, so a trace cannot claim a receipt, a refusal, a cursor position or a freed
byte it does not have:

* **the receipt cut** — a row whose event has `type = ack` is selected and
  acknowledged like any other and authors **no** receipt (no `event_id`, no
  cursor position, no outbox row, no bytes), alone or in a mixed batch, and needs no
  room at the bound;
* **the bound's operand** — projected signed-envelope bytes of the **un-emitted**
  rows, accounted for the deciding transaction's rows together; `size + projected =
  bound` is accepted, one byte more is refused `outbox_full`, and an enrollment commit
  spends the same bound;
* **a refused decision writes nothing** — rows, tokens, fetch records (the
  `fetch_id` stays unused), cursor and outbox are unchanged;
* **emission releases capacity** — the emitter takes the oldest un-emitted row and its
  bytes stop counting.

| Fixture | Expected |
|---------|----------|
| `delivery-ack-event-not-receipted` | transition-valid (an `ack` event fetched and processed: delivered and processed, no receipt, no cursor position) |
| `delivery-mixed-batch-ack-event-not-receipted` | transition-valid (an ordinary row and an `ack`-event row in one batch: one receipt, the cursor does not skip) |
| `delivery-ack-event-at-full-outbox` | transition-valid (a mixed batch is refused `outbox_full` as a whole; the `ack`-event row alone is answered and acknowledged at the bound) |
| `delivery-outbox-exact-bound` | transition-valid (`size + projected = bound` accepted; one byte more refused) |
| `delivery-outbox-refused-decision-leaves-state-unchanged` | transition-valid (a fetch, a `processed` ack and an enrollment commit refused `outbox_full`; delivery, fetch, cursor and outbox state unchanged) |
| `delivery-outbox-emission-restores-capacity` | transition-valid (a refused fetch is answered after one emission, under the same unused `fetch_id`; emitted rows never held backpressure) |

### 3. Crash recovery (PROTOCOL.md §8.2, §10.5; model: OutboxReplay)

| Fixture | Expected |
|---------|----------|
| `crash-replay-idempotent` | dedup-noop |
| `crash-uncommitted-not-sent` | reject (`sent_before_commit`) |
| `crash-reservation-finalized-as-recorded` | transition-valid (`reservation-recovery` shape — the broker's restart barrier over a `pending_acceptance` row whose record **landed**: finalized **from the row** — the accepted tombstone at the reserved position, the registry cursor at the reserved producer key, entitlement rows for the recorded recipients at the recorded watermark — while the membership the restart finds has changed; the reservation is gone before any publish is answered; REFERENCE.md §9.2 step 7, §9.3, §6.4) |
| `crash-reservation-discarded-record-never-landed` | transition-valid (`reservation-recovery` — the row whose record never landed is **discarded**: no tombstone, no row, the cursor where it was, nothing consumed, the retry is a fresh admission) |
| `crash-reservation-empty-recipients-finalized` | transition-valid (a group with **no members** at the watermark resolved to the **empty** recipient set; the landed record is finalized with the tombstone, the cursor and **zero** entitlement rows, although two principals joined before the restart — the empty set is a valid entitlement effect, not a refusal; PROTOCOL.md §6.2) |
| `crash-reservation-rotation-claim-kept-on-finalize` | transition-valid (a reserved rotation **claimed** its key in `key_ownership` at reservation; the landed record's finalization keeps the claim as the pin — an enrollment presenting the key in the window was refused against the claim; REFERENCE.md §9.2 step 6, §9.3) |
| `crash-reservation-rotation-claim-released-on-discard` | transition-valid (the same claim **deleted** by the discard of a reservation whose record never landed — the one deletion `key_ownership` ever sees; the key is free again for the retry) |

The **`reservation-recovery` shape** states one reservation (`event_id`, the
reserved producer key `stream_epoch` / `producer_seq`, `forecast_origin_seq`,
the recorded `recipients` — possibly empty — and `entitled_at_watermark`, an
optional `claimed_key` label for a rotation), the registry `cursor_before`,
the `key_ownership_before` projection (rows `{key, source: reserved | pinned}`,
`key` unique — the claim present as `reserved`, and no other `reserved` row
since the single writer holds one reservation), whether the record is in the
log (`log_has_record`), the `membership_at_restart`, and the state `after` the
barrier (`finalized`, `reservation_present`, `tombstone`, `registry_cursor`,
`entitlement_rows`, `key_ownership` in the same row shape); the validator
recomputes the barrier: a landed record is finalized with the accepted
tombstone at the reserved position, the cursor at the reserved producer key
(the successor of `cursor_before`), exactly the recorded recipients at the
recorded watermark — never re-resolved under the restart membership — and
`key_ownership` changed by **exactly one row** (the claim turned into the pin);
an unlanded one is discarded with nothing written, the cursor unchanged and
`key_ownership` changed by exactly one row (the claim deleted); and the row is
cleared either way. The **pin projection** of the same barrier — state, epoch,
key, credentials, streams — is the `identity-revision-trace` engine's
reserve / crash / barrier steps (§1d:
`identity-revision-reserve-then-append-then-finalize`,
`identity-revision-rotation-redriven-after-crash`,
`identity-revision-retire-redriven-after-crash`,
`identity-revision-reservation-lost-append-discarded`).

### 3b. Stream identity (PROTOCOL.md §3, §9, §10.2, §10.4; model: OutboxReplay)

Registry, epoch transition, and two-phase admission. Each fixture states the
registry before (`registry_before`) and after (`registry_after`); the event
inputs are full, grammar-checked envelopes (`input`, or the ordered `inputs`
pair for an epoch opened by its `stream.start` at `producer_seq` 1 with data
from 2).

| Fixture | Expected |
|---------|----------|
| `stream-id-first-registration-binds-key` | accept (first writer binds `(actor.id, host_id, store_label)` → `stream_id`) |
| `stream-key-same-id-reregistration-idempotent` | dedup-noop (a **replay**: `acceptance_index_before` holds the input's `event_id` under the same producer key; the registry is unchanged — a new opener at the current epoch would be stale) |
| `stream-key-conflict-different-stream-id` | reject (`stream_key_conflict`, Phase A) |
| `stream-id-conflict-different-key` | reject (`stream_id_conflict`, Phase A — a `stream_id` is never rebound) |
| `stream-epoch-transition-accepted` | accept (`(last_epoch + 1, 1)` opener, data at `(last_epoch + 1, 2)`) |
| `stream-epoch-transition-gap-rejected` | reject (`epoch_gap`, Phase A) |
| `stream-epoch-stale-rejected` | reject (`epoch_stale`, Phase A) |
| `stream-resequencing-after-blocked-head` | accept (new epoch, retained entries re-signed from 2) |
| `stream-retire-reserves-id-permanently` | accept (`stream.end {retire: true}` → permanent `retired` reservation) |
| `stream-rebaseline-after-registry-expiry` | accept (intact store keeps `stream_id`; broker re-baselines, ignores client `last_seq`; old-epoch queue quarantined) |
| `stream-reactivation-expired-same-key-accepted` | accept (`expired` reservation, same key, exactly `(last_epoch + 1, 1)`) |
| `stream-reactivation-expired-wrong-epoch-rejected` | reject (`epoch_gap`) |
| `stream-reactivation-retired-rejected` | reject (`stream_id_conflict`, reason `retired` — final even for the original key) |
| `stream-phase-b-permanent-reject-advances-seq` | reject (`presence_invalid_state`, Phase B: tombstone recorded, `last_seq` advances by one) |

### 4. Deduplication (PROTOCOL.md §10; model: OutboxReplay)

| Fixture | Expected |
|---------|----------|
| `dedup-duplicate-event-id-within-horizon` | dedup-noop |
| `dedup-beyond-horizon-quarantine` | quarantine |
| `dedup-acceptance-index-outlives-retention` | dedup-noop |

### 5. Cursor gaps (PROTOCOL.md §13.3)

| Fixture | Expected |
|---------|----------|
| `cursor-contiguous-scan` | accept |
| `cursor-expired-history-explicit-failure` | gap-detected (`history_expired`) |

### 6. Broadcast fan-out (PROTOCOL.md §6.2)

| Fixture | Expected |
|---------|----------|
| `broadcast-per-recipient-delivery-state` | accept |
| `broadcast-single-ack-not-collapsed` | reject (`collapsed_broadcast_ack`) |
| `broadcast-open-domain-scope-level` | accept |

#### The `broadcast-receipts` shape (PROTOCOL.md §6.2; REFERENCE.md §7.4)

The three fixtures above inspect a delivery-state map; none inspects what the broker
**emitted**. A fixture with `"shape": "broadcast-receipts"` (category
`broadcast-fanout`) carries the `acked_event` (`event_id`, `routing`), the
`delivery_rows` (each recipient key `{principal, host_id?}`; for a host-keyed routing the acked event's `host_id`, which every row must carry — a host broadcast is host-local), the full `receipts`
(`ack` events) the rows produced, and the `producer_view` — `delivered` and
`processed` recipient lists — a producer concludes. The validator validates every
receipt, derives from the receipt **payloads** which recipient each concerns and what
each has reached, and recomputes: `recipient` is required on a receipt **produced at `schema_minor ≥ 1`** for a `group`
or `host` broadcast or a host-keyed delivery and optional otherwise (a legacy or other unattributed
receipt concerns the event's one recipient if there is only one, and covers none of
several); `host_id` is present exactly when the delivery key includes the host; the
recipient has a delivery row; and `producer_view` is exactly what attributed receipts
support — one recipient's receipt never covers another's.

| Fixture | Expected |
|---------|----------|
| `broadcast-receipts-group-recipients-distinguished` | accept (three group members, three `delivered` receipts, one `processed`: the producer tells them apart from the payloads) |
| `broadcast-receipts-host-scoped-identities-distinguished` | accept (a host-scoped broadcast is host-local: three principals on the event's one host, keyed `(event, principal, host)`, receipts carry `host_id` and `principal`) |
| `broadcast-receipts-legacy-unattributed-credits-nobody` · `broadcast-receipts-legacy-host-unattributed-credits-nobody` | accept (legacy `schema_minor 0` receipts for a group / host broadcast carry no `recipient`: valid, unattributed among several recipients, crediting nobody) |
| `broadcast-receipts-single-recipient-attribution-optional` | accept (a direct event has one recipient, so `recipient` is optional) |
| `broadcast-receipt-recipient-missing-group-rejected` | reject (`ack_recipient_required` — a receipt produced at `schema_minor 1` for a group broadcast omits the member) |
| `broadcast-receipt-legacy-over-credit-rejected` | reject (`collapsed_broadcast_ack` — a legacy receipt read as crediting a recipient) |
| `direct-stream-two-stores-one-host-receipt` | accept (a stream-targeted event processed by the second store sharing the endpoint has one host-qualified recipient) |
| `broadcast-receipt-host-broadcast-crosses-hosts-rejected` | reject (`host_broadcast_crosses_hosts` — a host broadcast is host-local; the entitlement set spans two hosts) |
| `broadcast-receipt-processed-claimed-for-uncovered-rejected` | reject (`collapsed_broadcast_ack` — a `processed` credited to a recipient no receipt names) |
| `broadcast-receipt-host-id-missing-on-host-scope-rejected` · `broadcast-receipt-host-id-on-principal-wide-row-rejected` | reject (`ack_recipient_host_mismatch` — `host_id` exactly when the delivery key includes the host) |

### 7. Federated replay (PROTOCOL.md §14; model: FederationReplication)

| Fixture | Expected |
|---------|----------|
| `federation-origin-facts-preserved` | accept |
| `federation-loop-dropped` | drop-loop |
| `federation-origin-unpinned` | reject (`origin_unpinned` — the receiving domain has not pinned the event's `origin_domain`; the forwarding partner's pin cannot vouch for a third domain, because `broker_sig` is the origin's and appending to the path re-signs nothing) |
| `federation-unpinned-refusal-is-not-a-gap` | reject (`origin_unpinned`, with the source cursor unmoved — a refusal is not a consumed record, and contiguity is judged per origin) |
| `federation-replay-duplicate-path-deduped` | dedup-noop |
| `federation-gap-detected` | gap-detected |

### 7b. Export retention and the remote pin kind (REFERENCE.md §9.3, §13.1, §14.2, §14.6, §17.6; PROTOCOL.md §3.1, §14.2, §14.5; model: ExportRetention)

Two trace shapes of category `federated-replay`, both **recomputed** by
[`tools/export_retention.py`](../tools/export_retention.py) rather than trusted
(the rule letters are those of REFERENCE.md §14.6):

- **`"shape": "export-retention-trace"`** — an initial `exporter` and/or
  `receiver` state, then ordered `steps`, each with its `outcome` and an
  optional `after` view. Exporter steps: `sweep` (rule E's eligibility, maximal
  runs, the batch bound; the fixture names each new intent's `control_id`),
  `publish` (the emitted control is recomputed when stated), `delete`,
  `crash_restart` (the recovery each intent needs), `mark`, `progress` (rule P's
  check order), `pair_peer`, `remove_peer`, `recreate`. Receiver steps:
  `control` (rule R), `message` (rule H; and the authentication below), `tick` (`control_lag_horizon`),
  `accept_gap` (rule A), `repair` (rule I), `restart`, `authority` (a replicated
  `authority.attestation` artifact of the exporter's domain — a newer attestation
  or a revocation form — learned by the receiver, rule S). A `permission` step
  checks one subject against the §17.6 rows of the control plane, instantiated with
  `tok()`. Signatures are **symbolic** — `sig = {key_id, digest}`, where
  `key_id` is the signer's content-derived §17.2.4 key id and the digest is
  over the JCS form of every other member, so a member altered after signing,
  or another key, is a forged object; the real algorithm profiles are §1c's.
  Every control carries its signer's `authority.attestation` artifact, signed
  the same way by the domain's authority (root) key, and the verifier holds
  only the paired domain's authority keys (rule S). `recreate` recomputes the
  new incarnation's locators from every durable row (rule I). Times are
  integer seconds of an abstract clock, except the RFC 3339 `finalized_at` a
  progress carries. `expected` is derived from the trace: `reject` when the last
  step is refused, rejected or ignored; `gap-detected` when the receiver ends
  stopped; `transition-valid` otherwise.

  **Record authentication.** A receiver that sets
  `authenticate_records: true` authenticates **every** record before any cursor
  or checkpoint advance, so no message of such a trace advances on origin
  coordinates alone. An exported `authority.attestation` message carries its
  artifact (`attestation`: an attesting or a revoking form), verified against the
  pinned authority of its `origin_domain` and finalized with the cursor. An
  ordinary message carries `broker_time` (RFC 3339) and a symbolic `broker_sig`
  over the JCS form of `{origin_domain, origin_seq, broker_time}`; it must be by
  the `broker_key` of a broker whose effective attestation at `broker_time`
  (PROTOCOL.md §17.2.3) is among those finalized from **its own origin** — the
  source exporter's authority for its own records, `receiver.origins.<domain>`
  for a relayed one. Otherwise the step is refused `origin_conflict` with
  `detail: broker_unattested`, and the source stops with nothing advanced. A
  message with `probe: true` is judged at the head against the current state and
  changes nothing (it shows what the receiver would do with that record). The
  older traces abstract record authentication: they set no
  `authenticate_records` and may not carry these members. The `after` view adds
  `stopped_detail`, `accepted_losses` (the export positions of every audit row)
  and `attestations_finalized` (per origin, the attesting and revoking forms
  held). The model proves retention; the validator proves authentication, and
  `tools/test_export_retention.py` removes the authentication step and expects
  the refusal traces to fail.
- **`"shape": "remote-pin-copy"`** — one subject's `pin_store` row at
  `this_domain` through `genesis`, `rotation`, `revocation`, `restart` and
  `admit` steps: SQL NULL `actor_kind` (displayed `unknown`) for a remote copy,
  the enrolled kind for a local principal.

**Exporter: the sweep, the emitter and progress (rules E, T, P).**

| Fixture | Expected |
|---------|----------|
| `export-retention-trim-waits-for-every-peer-floor` | transition-valid (an expired ephemeral export trims only once every active peer's floor covers it) |
| `export-retention-published-control-is-the-intent-map` | transition-valid (the emitted trim is the signed per-position map of the intent) |
| `export-retention-progress-floor-not-landing` | transition-valid (landing far ahead is not progress; only the finalized floor counts) |
| `export-retention-pending-row-never-trimmed` | transition-valid (a published-but-unmarked row splits the run until it is marked) |
| `export-retention-pin-chain-splits-trim-run` | transition-valid (genesis and rotation stay; the runs are {2} and {4..5}) |
| `export-retention-unexpired-class-blocks` | transition-valid (an unexpired or non-expiring class is never eligible) |
| `export-retention-horizon-boundary` | transition-valid (kept one second before `peer_gap_horizon`, trimmed at it) |
| `export-retention-trim-batch-bound` | transition-valid (runs cut at `export_trim_batch`) |
| `export-retention-crash-after-publish-before-delete` | transition-valid (restart completes the declared deletion; re-publish deduplicated; no double trim) |
| `export-retention-crash-before-publish-same-control-id` | transition-valid (delete refused `control_not_published`; restart publishes under the same `control_id`) |
| `export-retention-peer-removed-unblocks` | transition-valid |
| `export-retention-peer-added-at-tail-or-with-history` | transition-valid (the pairing baseline floor) |
| `export-retention-progress-republished-after-crash` | transition-valid (a republished floor is ignored; the floor stays monotone) |
| `export-retention-progress-delayed-lower-ignored` | reject (`progress_stale_floor`) |
| `export-retention-progress-other-exporter-stream` | reject (`control_unauthorized` — two exporters, each floor applies only to its own stream) |
| `export-retention-progress-stale-incarnation` | reject (`progress_stale_incarnation` — old progress after a recreation and re-pair) |
| `export-retention-progress-future-floor` | reject (`progress_future_floor`) |
| `export-retention-progress-forged-or-misdirected` | reject (`control_unauthorized` — altered after signing, wrong key, wrong receiver) |
| `export-retention-history-pairing-waits-for-trims` · `export-retention-history-pairing-after-restart-delete` | transition-valid (a history pairing is refused `trim_outstanding` until in-flight trims are deleted, then pairs at an accurate baseline) |
| `export-retention-progress-signer-authority` | reject (`control_unauthorized` — another domain's authority, an expired attestation) |
| `export-retention-progress-signer-revoked` | reject (`control_unauthorized`) |
| `export-retention-progress-equal-activation-refused` | reject (`control_unauthorized` — an equal-activation tie) |
| `export-retention-recreation-scopes-locators` | transition-valid (recreation keeps every durable row: locators to history, live I1 intents abandoned, every row re-exported into I2 with unique I2 locators, the old trimmed record re-trimmed under I2 evidence) |
| `export-retention-progress-malformed-structure` | reject (`control_malformed` — re-signed: missing or non-ULID `control_id`, boolean or float `v`, boolean floor) |
| `export-retention-grant-rows-exact` | reject (the last of eleven requests is forbidden; the emitter alone publishes the control subject, the sweep alone deletes, a peer publishes only its own ack subject) |

**Receiver: controls, holes and the audited acceptance (rules R, H, A, I, V).**

| Fixture | Expected |
|---------|----------|
| `export-retention-control-valid-and-duplicate` | transition-valid (stored; a duplicate publication is a no-op) |
| `export-retention-control-forged-signature` | reject (`control_unauthorized`) |
| `export-retention-control-wrong-signer` | reject (`control_unauthorized`) |
| `export-retention-control-wrong-exporter-or-stream` | reject (`control_unauthorized`) |
| `export-retention-control-without-incarnation` | reject (`control_unauthorized`) |
| `export-retention-control-malformed-map` | reject (`control_malformed`) |
| `export-retention-control-signer-authority` | transition-valid (delegated broker key authenticated through the attestation; another domain's authority, a non-authority signer, expired and not-yet-active attestations refused `control_unauthorized`) |
| `export-retention-control-signer-revoked` | reject (`control_unauthorized` — a revoked broker signs nothing) |
| `export-retention-control-superseded-key-refused` | transition-valid (an obsolete key cannot sign a control dated after its supersession; the new key can) |
| `export-retention-trim-delivered-after-key-rotation` | transition-valid (a trim issued before a rotation, delivered after it, still explains its hole) |
| `export-retention-history-peer-replays-old-trim` | transition-valid (an old trim under the previous root and broker key, replayed to a history peer, explains its hole) |
| `export-retention-learned-supersession-withdraws-trim-after-hole` · `-before-hole` · `-across-restart` | reject (a trim signed with a key superseded before its `issued_at`, stored before the supersession was known, stops counting once it is: accept-gap refused, nothing changes) |
| `export-retention-equal-activation-attestations-refused` | reject (`control_unauthorized` — two different attestations of one broker share `not_before`) |
| `export-retention-identical-attestation-replay-is-not-a-tie` | transition-valid |
| `export-retention-equal-activation-learned-after-storage` | reject (a tie learned after storage withdraws the evidence; accept-gap refused) |
| `export-retention-revocation-withdraws-stored-evidence` | reject (a learned revocation turns `export_gap` back into `export_gap_pending`; accept-gap refused) |
| `export-retention-control-malformed-structure` | reject (`control_malformed` — re-signed: boolean or float `v`, missing or non-ULID `control_id`, boolean `export_seq`) |
| `export-retention-late-conflicting-trim-unexplains-gap` · `export-retention-late-conflicting-trim-unexplains-gap-after-restart` | reject (an explained stop meets a conflicting trim: `export_hole_unexplained`; accept-gap refused `gap_not_explained`; nothing changes) |
| `export-retention-returning-peer-genesis-body-rotation` | transition-valid (stopped `export_gap_pending` at 3, the trim lands through the control reader, accepted, 3 finalizes) |
| `export-retention-relayed-origin-through-third-domain` | transition-valid (relay positions, global origin coordinates) |
| `export-retention-partial-deletion-interleaving-1` · `export-retention-partial-deletion-interleaving-2` | transition-valid (one signed control, a crash after deleting 10..12, two different accepted origin sets) |
| `export-retention-suffix-coverage` | transition-valid |
| `export-retention-interior-hole` | transition-valid |
| `export-retention-union-of-two-controls` | transition-valid |
| `export-retention-accept-gap-retry-is-noop` | transition-valid (`already_accepted`, one audit row) |
| `export-retention-distinct-hole-same-control` | transition-valid (two audit rows) |
| `export-retention-origin-already-held-is-noop` | transition-valid (forward only: an already-held origin is a no-op) |
| `export-retention-origin-cursor-behind-refused` | reject (`gap_origin_not_contiguous`; nothing changes) |
| `export-retention-accept-gap-names-wrong-controls` | reject (`gap_evidence_mismatch`) |
| `export-retention-accept-gap-requires-audit-note` | reject (`audit_note_required`) |
| `export-retention-unexplained-hole-never-accepted` | reject (`gap_not_explained`) |
| `export-retention-control-lag-horizon` | gap-detected (`export_gap_pending` → `export_hole_unexplained` at exactly `control_lag_horizon`) |
| `export-retention-overlapping-controls-unexplained` | gap-detected (`export_hole_unexplained`) |
| `export-retention-receiver-restart-keeps-the-stop` | gap-detected (the stop survives a restart; a later control explains it) |
| `export-retention-old-incarnation-trim-ignored` | transition-valid (the I1/I2 trace: the old trim, stored or replayed, never covers the I2 hole; the I2 trim accepts exactly dom-b 200) |
| `export-retention-same-incarnation-evidence-survives-repair-and-restart` | transition-valid |

**The exported attestation history is permanent.**
Every trace authenticates its records (`authenticate_records`).

| Fixture | Expected |
|---------|----------|
| `export-retention-attestation-history-pairing-after-class-window` | transition-valid (the attestation's class and horizon have passed, yet the sweep selects no run; a history peer gets floor 0, finalizes the attestation and authenticates the next record) |
| `export-retention-attestation-lagging-peer-body-holes` | transition-valid (the sweep splits at the attestation into trims {2} and {4}; the receiver accepts the body-only hole before it, finalizes it, accepts the hole after it and authenticates export 5 under the rotated key; accepted losses exactly {2, 4}) |
| `export-retention-attestation-historical-rotation-and-revocation` | reject (A then B finalized: an A-era record before B's `not_before` authenticates, A after B activates is refused, B authenticates; after the broker-wide revoking form, B, an old-timestamp replay under A and the head record are refused `origin_conflict` / `broker_unattested`; nothing advances, earlier facts unchanged) |
| `export-retention-attestation-survives-receiver-restart` | transition-valid (the finalized attestation set survives a restart) |
| `export-retention-attestation-relayed-origin` | transition-valid (the relay's stream retains the origin's attestation; a leaf-a record signed by the relay's key is refused, the one signed by leaf-a's attested key authenticates) |
| `export-retention-attestation-missing-refused` | reject (`origin_conflict` / `broker_unattested` — the exporter with the earlier sweep trimmed the attestation; the hole is accepted, the next record is refused, no cursor advance: the compatibility limitation) |
| `export-retention-attestation-wrong-origin-refused` | reject (`origin_conflict` / `broker_unattested` — `broker_sig` verifies only against another origin's attestation) |
| `export-retention-attestation-learned-revocation-refused` | reject (`origin_conflict` / `broker_unattested` — after the revoking form is finalized) |

**The remote pin copy's actor kind (PROTOCOL.md §3.1).**

| Fixture | Expected |
|---------|----------|
| `remote-pin-kind-agent-copy-is-null` | transition-valid (NULL after genesis, rotation, revocation, restart) |
| `remote-pin-kind-service-copy-is-null` | transition-valid (NULL after genesis, retirement, restart) |
| `remote-pin-kind-remote-event-not-kind-checked` | transition-valid |
| `remote-pin-kind-local-validation-unchanged` | reject (`principal_mismatch`) |
| `remote-pin-kind-local-genesis-requires-enrolled-kind` | reject (`enrolled_kind_required`) |

### 8. Bridge ingress and egress (PROTOCOL.md §5.1, §6.1, §15.3, [`event-schemas.md`](event-schemas.md) External family; model: Ingress)

Three fixture shapes share this category. **Envelope-shaped** cases are
ordinary category-1 inputs (`event`, `expected`, `reject_reason`) and exercise
the `external.*` payload schema, the lift-consistency rule, and the
external-only envelope rules. **Ingress-shaped** cases (`"shape":
"bridge-ingress"`) give a source policy, optional prior mapping state, one HTTP
request (`content_type`, `body`), and the expected response (HTTP status +
`application/vnd.trenza.ingress-result+json` body) plus, for admissions, the
admitted `external.*` envelope(s); the validator recomputes the normalization
and the retry-identity digest, so a case cannot claim an exact retry that is
not one. **Egress-shaped** cases (`"shape": "bridge-egress"`) give a stored
`external.*` event and the CloudEvent a consumer receives: its stored payload,
verbatim. **Recovery-shaped** cases (`"shape": "bridge-recovery"`,
REFERENCE.md §8.3) walk one bridge
store through admissions, the re-baseline that quarantines its unadmitted
entries, the operator's `release` / `drop` (each naming its `operator`),
acknowledged compaction, mapping expiry and, from
REFERENCE.md §8.3, the operator's history
purge (`purge_history`). Each step states the **durable rows** it leaves
(`outbox` with each row's state, and on a dropped or released row its
`audit_note`, `disposed_at` and `disposed_by`, plus `released_as` when released;
the mapping; the append-only `purge_audit` once a purge has committed; and,
optionally, `outbox_bytes`, the bound's operand over every row's JCS envelope
bytes), and the validator recomputes them. It also recomputes every retry
answer, the replacement's copy of the held event, each expiry's eligibility,
each history row's purge eligibility (no live copy on its chain, and no live
mapping's chain reaches it) and, when a fixture sets `outbox_max_bytes`, the
`503 outbox_full` refusal of an arrival whose envelopes — `admitted`, or the
`projected` envelopes of a refused arrival, validated against a scratch commit
state — would take the operand past the bound (the exact bound is accepted).

The rejected-purge rule (REFERENCE.md §8.3)
adds two recovery steps. `reject` records permanent broker rejection of the
queued head. The rejected-purge command accepts an optional `--before` time
cutoff ([REFERENCE §8.3](reference/REFERENCE.md)). These `purge_rejected`
fixtures omit the cutoff, so the command removes every rejected row in the
store. The step’s `event_ids` asserts the complete set removed. The purge
appends one audit record with `kind: rejected`, the operator, note,
`purged_at`, IDs, row count and bytes freed. A retry and an explicit `expire`
sweep both follow `released_as` from the original ID and use only purge
records for IDs on that chain. An `expire` or `purge_history` step with
`refused: true` must be refused and leave its durable snapshot unchanged.
The trace can then advance to the instant at which that same operation succeeds.

The resequence control uses `block` on a queued head and `resequence_drop`
with the next `stream_epoch`, operator and note. Its stream has no queued
survivors. The retained head carries its own drop disposition and keeps
occupying outbox bytes until an eligible history purge removes it.

**The v1 set and the deferred set.** The fixtures in the tables below are the
v1 set: every one tests a MUST of the bridge profile. Fixtures that
test only a deferred behaviour (the native → CloudEvents egress projection,
`on_behalf_of` templates, relative-`source` resolution) or only a rule the
profile relaxes to SHOULD (time narrowings, port and
percent-encoding normalization, extension and `datacontenttype` typing, error
precedence) live in [`conformance/deferred/`](../conformance/deferred/README.md):
31 fixtures kept for v1.x, not validated by `make check-fixtures`.
The current v1 set has 105 bridge fixtures.
`make check-fixtures` prints the per-category counts.

| Fixture | Expected |
|---------|----------|
| `external-fact-valid` | accept (bridge `service`, `on_behalf_of {kind: service}` = `source`, `time` present → `time_source: source`, `producer_time` in UTC, `datacontenttype` → `context.data_content_type`) |
| `external-intent-valid` | accept (`retention_class: directive`, `on_behalf_of {kind: device}` via a hub, no `time` → `time_source: bridge`, no `datacontenttype` → no `data_content_type`) |
| `external-fact-data-base64-valid` | accept (binary data *inside* the JSON document: `data_base64` + `datacontenttype: application/octet-stream`) |
| `external-fact-extension-attributes-verbatim` | accept (extension attributes kept in the payload, not lifted) |
| `external-fact-dataschema-with-fragment-valid` | accept (`dataschema` is the one profile difference: an absolute URI **with** a fragment — a JSON-Schema pointer — stored verbatim, lifted nowhere) |
| `external-payload-missing-source` | reject (`malformed_cloudevent`) |
| `external-payload-specversion-unsupported` | reject (`unsupported_specversion` — `"0.3"`) |
| `external-payload-data-and-data-base64` | reject (`malformed_cloudevent`) |
| `external-payload-invalid-base64` | reject (`malformed_cloudevent`) |
| `external-payload-null-optional` | reject (`malformed_cloudevent` — a stored payload never carries a `null` optional; normalization is part of admission) |
| `external-payload-relative-source` | reject (`malformed_cloudevent` — a stored `source` is an absolute, hierarchical URI; v1 resolves no relative reference) |
| `external-payload-integer-beyond-2p53` | reject (`json_domain_violation` — a stored `external.*` event is a Trenza document, so the closed JSON domain of §4.2 applies: `9007199254740993` (2⁵³ + 1) is above the integer limit of 2⁵³ and has no exact binary64 form) |
| `external-payload-time-malformed` | reject (`time_malformed`) |
| `external-payload-time-trailing-newline` | reject (`time_malformed` — a closed grammar consumes the whole scalar: a terminal line feed is not part of an RFC 3339 date-time) |
| `external-payload-extension-name-trailing-newline` | reject (`malformed_cloudevent` — a control character is never part of an attribute, in a name as in a value) |
| `external-lift-subject-mismatch` | reject (`lift_inconsistent`) |
| `external-lift-external-type-mismatch` | reject (`lift_inconsistent`) |
| `external-lift-data-content-type-missing` | reject (`missing_bridge_context_field` — `TRZ-FAM-165` requires the field when the payload has `datacontenttype`) |
| `external-lift-time-source-wrong` | reject (`lift_inconsistent` — `time` present, `time_source: bridge`) |
| `external-lift-producer-time-mismatch` | reject (`lift_inconsistent` — a different instant) |
| `external-lift-on-behalf-of-source-mismatch` | reject (`lift_inconsistent`) |
| `external-intent-without-directive-retention` | reject (`lift_inconsistent`) |
| `external-content-type-not-cloudevents` | reject (`lift_inconsistent`) |
| `external-on-behalf-of-missing` | reject (`missing_required_field:on_behalf_of`) |
| `external-with-causation-id` | reject (`external_correlation_forbidden`) |
| `external-with-ext` | reject (`external_ext_forbidden`) |
| `external-with-attachment` | reject (`external_attachment_forbidden`) |
| `ingress-structured-admitted` | accept (`201 admitted`; the admitted envelope's lifted fields; `queued_at`) |
| `ingress-exact-retry-replayed` | dedup-noop (`200 replayed`, the same `event_id`, the original `queued_at`) |
| `ingress-exact-retry-after-compaction` | dedup-noop (mapping row present, outbox entry compacted → `200 replayed` from the row) |
| `ingress-null-vs-omitted-exact-retry` | dedup-noop (a `null` `subject` retried as an omitted one) |
| `ingress-source-id-conflict` | reject (`409 source_id_conflict`, nothing committed) |
| `ingress-binary-mode-rejected` | reject (`415 unsupported_content_mode` — `ce-*` headers + `application/json` body; nothing committed) |
| `ingress-content-type-charset-latin1-rejected` | reject (`415 unsupported_content_mode` — the only accepted parameter is `charset=utf-8`) |
| `ingress-content-type-extra-parameter-rejected` | reject (`415 unsupported_content_mode` — at most one parameter) |
| `ingress-content-type-trailing-newline-rejected` | reject (`415 unsupported_content_mode` — the header is matched as received; a control character is never stripped into an acceptable value) |
| `ingress-unauthenticated` | reject (`401 unauthenticated`) |
| `ingress-source-unauthorized-authority` | reject (`403 source_unauthorized` — another host) |
| `ingress-source-unauthorized-path-prefix` | reject (`403 source_unauthorized` — `/hooks/gitlab-evil` against `/hooks/gitlab`) |
| `ingress-source-path-prefix-accepted` | accept (`/hooks/gitlab/x` against `/hooks/gitlab`) |
| `ingress-source-userinfo-rejected` | reject (`403 source_unauthorized`) |
| `ingress-source-fragment-rejected` | reject (`400 malformed_cloudevent` — a fragment is outside the closed URI profile: neither stripped nor preserved) |
| `ingress-source-non-hierarchical-unauthorized` | reject (`403 source_unauthorized` — a `urn:` `source` is in the profile but matches no `scheme://authority/path_prefix` namespace) |
| `ingress-source-malformed-authority` | reject (`400 malformed_cloudevent` — `https://h:abc/x`: a reference that starts with a scheme is meant to be absolute, so it is malformed, not `source_unresolvable`) |
| `ingress-source-bad-percent-escape` | reject (`400 malformed_cloudevent` — `%ZZ`) |
| `ingress-source-trailing-newline-rejected` | reject (`400 malformed_cloudevent` — a control character is refused before any URI parsing: a parser strips `\t`/`\n`/`\r`, so authorization would otherwise see a different string from the stored one) |
| `ingress-source-normalized-match` | accept (`HTTPS://Hooks.Example.TEST/hooks/gitlab` matches `https://hooks.example.test/hooks/gitlab`: scheme and host are lowercased before comparison; the stored `source` keeps the producer's spelling) |
| `ingress-source-non-default-port-unauthorized` | reject (`403 source_unauthorized` — a port is part of the authority, which must be equal; a port-less namespace matches no `:08443` source) |
| `ingress-relative-source-colon-first-segment-rejected` | reject (`400 malformed_cloudevent` — RFC 3986 §4.2: a `path-noscheme` first segment carries no `:`, so `:foo` is not a URI-reference at all) |
| `ingress-relative-source-no-base` | reject (`400 source_unresolvable` — v1 resolves no relative `source`; the adapter mints an absolute one) |
| `ingress-time-offset-lifted-to-utc` | accept (`+02:00` in the payload untouched; `producer_time` the same instant in `Z`) |
| `ingress-time-malformed` | reject (`400 time_malformed`) |
| `ingress-time-lowercase-t-z-accepted` | accept (RFC 3339 §5.6: `t`/`z` are case-insensitive; the payload keeps the spelling, `producer_time` is the Z-suffixed rendering) |
| `ingress-time-plus-zero-offset-lifted` | accept (`+00:00` is UTC with the offset stated: the payload keeps the offset form, `producer_time` is the same instant in `Z`) |
| `ingress-specversion-unsupported` | reject (`400 unsupported_specversion`) |
| `ingress-required-attribute-null` | reject (`400 malformed_cloudevent`) |
| `ingress-null-optional-stripped` | accept (the stored payload has no `subject`; the envelope has none) |
| `ingress-extension-attributes-verbatim` | accept |
| `ingress-data-float-overflow-rejected` | reject (`400 malformed_cloudevent` — `1e400` parses to an infinity, which JCS cannot serialize: the bridge's own size bound and digest need a JCS-serializable document) |
| `ingress-data-lone-surrogate-rejected` | reject (`400 malformed_cloudevent` — `\udc00` is not well-formed Unicode, so the document has no JCS or UTF-8 form) |
| `ingress-data-integer-beyond-2p53-rejected` | reject (`400 malformed_cloudevent` — rule 0: `9007199254740993` is not exactly representable as binary64) |
| `ingress-data-duplicate-member-rejected` | reject (`400 malformed_cloudevent` — rule 0: a repeated member name has no canonical form; stated as `body_text`, the request document as received) |
| `ingress-data-float-canonicalized` | accept (JCS is RFC 8785 in full: `data` floats serialize as ECMAScript renders them and members sort by UTF-16 code units, so a retry spelling `1.00` / `-0` for `1.0` / `-0.0` is an **exact retry**) |
| `ingress-routing-extension-ignored` | accept (a `trenzarouting` extension stays in the payload; `routing` is the policy's) |
| `ingress-intent-by-type-map` | accept (`type_map` names the CloudEvents `type` → `external.intent`, `retention_class: directive`) |
| `ingress-too-large` | reject (`413 too_large`) |
| `ingress-outbox-full` | retry-later (`503 outbox_full`, nothing committed) |
| `ingress-batch-admitted-in-order` | accept (`201`; `results` in input order; `event_id`s and `producer_seq` in class order) |
| `ingress-batch-identical-duplicates-coalesced` | accept (`[A, B, A, C, B]` → `admitted, admitted, coalesced, admitted, coalesced`) |
| `ingress-batch-partial-retry` | accept (`[A, B, C]` after `[A, B]` → `replayed, replayed, admitted`, `201`) |
| `ingress-batch-unequal-duplicate-rejected` | reject (`409 source_id_conflict` naming member 2; nothing committed) |
| `ingress-batch-invalid-member-rejected-whole` | reject (`400 malformed_cloudevent` naming the member; nothing committed) |
| `ingress-batch-empty` | accept (`200`, `count: 0`) |
| `ingress-batch-outbox-full-whole` | retry-later (`503 outbox_full` for the whole batch; nothing committed) |
| `ingress-batch-too-many-members` | reject (`413 too_large`) |
| `ingress-concurrent-same-key-race` | accept (two arrivals, one `admitted`, one `replayed`, one `event_id`) |
| `ingress-concurrent-same-key-different-bytes` | reject (one `admitted`, the other `409 source_id_conflict`) |
| `ingress-crash-before-commit-retry-fresh` | transition-valid (crash point 1: nothing durable; the retry is a fresh admission) |
| `ingress-crash-after-commit-before-2xx` | transition-valid (crash point 2: the retry is `replayed` with the committed `event_id`) |
| `ingress-arrivals-dense-across-commits` | accept (the bridge's stream is dense per epoch: with `bridge_stream.last_producer_seq: 7` the next two admissions are `producer_seq` 8 and 9, on one actor / stream / epoch / host) |
| `ingress-recovery-drop-reference-trace` | transition-valid (reference trace: quarantine → retry `200 replayed` while quarantined → audited drop, held row retained `dropped`, mapping unwritten → retry with the live mapping `200 replayed`, original `event_id` / `queued_at`, no new rows → expiry a full horizon after the drop → retry `201 admitted` with a new `event_id`) |
| `ingress-recovery-release-fact-source-time` | transition-valid (release of an `external.fact` with `time`: replacement without `causation_id`, `producer_time` the payload instant in UTC, held row `released` with `released_as` in the same transaction; retry replayed with the original ids; expiry only after the replacement is compacted; then a fresh admission) |
| `ingress-recovery-release-fact-bridge-time` | transition-valid (time-less fact: the replacement keeps the original receive time as `producer_time`) |
| `ingress-recovery-release-intent-source-time` | transition-valid (`external.intent` with `time`, `retention_class: directive`, `on_behalf_of {kind: device}`) |
| `ingress-recovery-release-intent-bridge-time` | transition-valid (time-less intent: the original receive time kept) |
| `ingress-recovery-release-crash-before-commit` | transition-valid (a crash before the release commits leaves the held row `quarantined` and no replacement; the retried release writes both rows together) |
| `ingress-recovery-expire-refused-while-replacement-live` | transition-invalid (the horizons have passed, but the replacement is still `queued_client`: a live copy keeps the mapping) |
| `ingress-recovery-expire-refused-within-drop-horizon` | transition-invalid (the mapping is retained a full horizon after the drop) |
| `ingress-recovery-release-with-causation-id-rejected` | reject (`external_correlation_forbidden` — a release replacement has no exception; nothing committed. The ordinary case is `external-with-causation-id`) |
| `ingress-recovery-release-fresh-producer-time-rejected` | reject (`lift_inconsistent` — a fresh `producer_time` on a source-timed payload; nothing committed) |
| `ingress-recovery-history-purge-after-expiry` | transition-valid (the dropped row is retained and counted through the drop, the retry and the actual expiry; then `purge --history` removes it and appends one `purge_audit` record — purging operator, note, time, the removed `event_id`, its disposition with `disposed_by`, the row count and the bytes freed — in one transaction; `outbox_bytes` falls by those bytes; the audit survives the next admission) |
| `ingress-recovery-history-purge-refused-before-expiry` | transition-invalid (a full horizon has passed since the drop, but no expiry step has run: the mapping row still reads the row's `disposed_at`, so elapsed time is not enough) |
| `ingress-recovery-history-purge-refused-live-replacement` | transition-invalid (a `released` row whose replacement is still `queued_client`: its `released_as` is the link the mapping's expiry check follows) |
| `ingress-recovery-history-purge-refused-mid-chain` | transition-invalid (a multi-release chain `E1 → R1 → R2`, `R2` compacted: `R1`'s own chain is settled, but `R1` is on the live mapping's chain) |
| `ingress-recovery-history-purge-release-chain` | transition-valid (the same chain after the mapping's actual expiry — eligible a full horizon after the latest disposition: one purge removes `E1` and `R1`, and its record keeps both dispositions, both `released_as` links and both operators) |
| `ingress-recovery-history-purge-crash-before-commit` | transition-valid (a purge that crashes before its commit removes nothing and audits nothing; the re-run does both together) |
| `ingress-recovery-history-bound-accounting` | transition-valid (`outbox_max_bytes` is one envelope: the dropped history row still counts, so a second key's arrival — whose would-be envelope it states as `projected`, validated like an admitted one — is `503 outbox_full` and writes nothing; after the first mapping expires and its history row is purged, the same arrival is admitted at exactly the bound) |
| `ingress-recovery-history-purge-two-invocations` | transition-valid (the audit is append-only across invocations: two purges of one chain, each appending its own record, the first unchanged after the second) |
| `ingress-recovery-rejected-purge-original` | transition-valid (a rejected original remains replayable after the queue horizon. Its purge frees the envelope bytes. A sweep is refused one millisecond before the purge horizon, and a retry at the boundary gets a fresh ID) |
| `ingress-recovery-rejected-purge-successor` | transition-valid (purging the replacement frees only its bytes. The original replays until the purge horizon. At the boundary a history purge is still refused until the sweep removes the mapping, after which the predecessor can be reclaimed) |
| `ingress-recovery-rejected-purge-two-hop` | transition-valid (the purge of the second replacement sets the time floor even after both release horizons have elapsed. At equality, request-time expiry re-admits the key. The next history purge reclaims both predecessors while retaining the new envelope) |
| `ingress-recovery-compaction-ignores-unrelated-purge` | transition-valid (an acknowledged original compacts. A recent audited purge of another key leaves the original’s expiry at its own queue horizon. The sweep expires only the first mapping) |
| `ingress-recovery-resequence-drop-retains-history` | transition-valid (the blocked head is retained as dropped across the new epoch. An exact retry still replays inside the drop horizon. Actual expiry permits history purge, and the next admission uses sequence 2 in the new epoch) |
| `egress-external-verbatim-absent-time` | accept (the stored payload emitted verbatim; no `time` materialized) |
| `egress-external-verbatim-extensions-preserved` | accept |

### 9. Enrollment and authority (PROTOCOL.md §17.2.1–§17.2.4, §3.1)

Enrollment is **not** a Trenza event — events presuppose an enrolled producer —
so it cannot be sampled with an envelope fixture. It is a signed
request/response exchange on the enrollment channel, and the unit of conformance
is the whole **transcript**: which fields each message carries, which key signs
which bytes, which nonces echo, and which state the enrollment record reaches
after each step.

#### The `enrollment-transcript` shape

A fixture with `"shape": "enrollment-transcript"` (category `enrollment`)
carries:

| Member | What |
|--------|------|
| `anchor` | the role whose key the client provisioned out of band — always `"authority"`, the immutable **genesis** root (epoch 1). Every chain is verified from it, never from a suffix. |
| `channel` | `"loopback"` (the credential file at mode `0600` **is** the server authentication; no preflight) or `"offhost"` (TLS, opened by the secret-free `EnrollHello` / `EnrollHelloResult` preflight before any request). |
| `tls_key` | off-host only: the TLS server certificate's public key. The attested `broker_key` MUST **be** it, so a relay that terminates TLS is refused before a token or a credential crosses the channel. |
| `keys` | `{<role>: KeyRecord}` for every key the transcript's signatures name — `authority`, `broker` (the authority-delegated broker key), `broker_next` (a **second** delegated key of the same broker, the one a later attestation activates in a mid-exchange rekey), `candidate` (the principal key; also the **pinned** key in a recovery), `impostor` (a principal key that is not the pin), `fresh_candidate` (the NEW principal key a client enrolls under after its first enrollment expired — the expired identity's key stays owned by it for good) and `rogue_authority` (a key that is not the anchor). `authority`, `broker` and `broker_next` are `ed25519`. Which broker key a given signature must carry is never the **role**: it is the `broker_key` of the attestation effective at that action. |
| `broker_time` | the exchange's **opening** broker instant. It MUST equal the first **bootstrap-carrying** message's `broker_time` — the issuance, the one the client reads and compares its own clock against, and for a standalone recovery poll that is its `EnrollStatusChallenge` — and it is the fallback for a message that states no instant of its own. Every other broker-side check is judged at the instant of the action that performs it, never at this one. |
| `client_time` | the **client's** own clock: the attestation window, the status age, the client's root acceptance and the skew refusal are judged against it, at the **receipt** of each bootstrap-carrying message (see `messages[].received_at`). |
| `max_clock_skew` | seconds (default `300`) — the client refuses a challenge whose `broker_time` is farther from `client_time` than this, with `clock_skew`. |
| `attestation_status_max_age` | seconds (default `86400`) — the freshness window that proves non-revocation to a bootstrap client. |
| `client_anchor_epoch` | the root epoch the client already holds (default `1`). Anchor state is **two things**: the immutable genesis anchor and the `(root, root_epoch)` **pair** it upgraded to; a chain ending below the held epoch is a rollback. |
| `client_current_root` | the role naming the root held **at** that epoch. **Required** whenever `client_anchor_epoch > 1` (and refused at epoch `1`, where the client holds the genesis anchor and nothing else): the chain is bound to the whole pair, so half a pair is not a client state. |
| `messages` | the ordered exchange, each entry `{name, body}` plus the optional `conn`, `at` and `received_at` below, with `name` one of `EnrollHello`, `EnrollHelloResult`, `EnrollToken`, `EnrollRequest`, `HostEnrollRequest`, `EnrollChallenge`, `EnrollProof`, `EnrollResult`, `EnrollPending`, `EnrollStatusRequest`, `EnrollStatusChallenge`, `EnrollStatus`, `EnrollStatusResponse`, `enrollment.decision`, `authority.attestation`, `CredentialRequest`, `CredentialChallenge`, `CredentialProof`, `CredentialResult`. Every body is a **closed** key set, and a transcript may carry **several exchanges** (two concurrent re-issuances, a retry after a lost reply) — requests, challenges and proofs are then paired in order. |
| `messages[].conn` | the connection the entry travelled on (default `c1`): the loopback socket connection, or the authenticated TLS session off-host. It describes the **delivery**, so it is part of the entry and never of the signed body. |
| `messages[].at` | the broker's observation instant for a message that states none of its own (a client → broker message). Default: the next broker-signed message's instant, else the transcript's `broker_time`. It is the **only** way to state the instant of an action the broker **refuses**, because no broker-signed message then follows to carry it; a message that states its own instant may not also carry it. |
| `messages[].received_at` | the **client's** clock when it received a broker → client message; default the transcript's `client_time`, and refused on a client → broker entry. The skew comparison and the client-side window and freshness checks of **that** message are judged at it, so a client recovering a result minutes later reads the **renewed** attestation against the clock it holds then. Like `conn` and `at` it describes the delivery, never the signed body. |
| `logged_event` | an `authority.attestation` envelope whose `payload` must deep-equal the challenge's `broker_attestation`: the fixture that **proves** the portable-artifact claim rather than asserting it. |
| `states` | the enrollment record's walk through the closed §17.2.1 state machine (required whenever the transcript carries an `EnrollChallenge` **or an `EnrollStatusRequest` / `EnrollStatus`** — a poll is a question about a record, asked from its first message, so a standalone recovery poll states the walk that record made on the connection that committed it, even when the poll is refused before it is answered; a credential re-issuance walks none). |
| `crash_after` | a non-terminal state the broker crashed in and re-drove on restart. |
| `expected` | `accept` (the exchange commits) or `reject` with a typed `reject_reason`; `client_abort: true` marks the refusals a client makes against its anchor alone — the four bootstrap codes, a `message_malformed` the client **received**, and an `authority_invalid` the client reads off a broker → client message (authority is verifiable from the wire). The walk's end is checked against the outcome: an acceptance reaches `committed` (or `activated`, or `expired` once a committed record's deadline passed unactivated), `approval_rejected` ends at `rejected`, `authority_invalid`, `session_mismatch`, `status_replayed`, `proof_replayed` and a **poll-scoped** `challenge_expired` or `proof_invalid` refuse **one action** and write nothing so the record is **unchanged** and the walk ends at the state it was in — for an `authority_invalid` that refuses the **first proof itself** that state is `challenged`, because the refusal comes before the proof is received (no nonce consumed, no record moved) — and every other broker-side failure ends at `failed`. A client abort writes nothing either: it leaves the record at `challenged` when the transcript **opens** the enrollment, and at the state it already held when the transcript only polls one. |
| `pin_before` | the pin-store entry a recovery or an additional-host enrollment proves against: `{actor_id, key_epoch, key, actor_kind, delegation, state?, history_key?}` — `state` is the pin state of PROTOCOL.md §17.2 (`pinned`, the default; `suspended`; `retired`), read by the broker **at the commit step** of every exchange about an existing subject, so a proof that was valid when its challenge was issued is still refused when a retirement (`actor_retired`) or a suspension (`principal_suspended`) committed first. The snapshot is **store-realizable** (REFERENCE.md §9.3): while `pinned` it carries the current `key` and no history members; while `suspended` or `retired` the current `key` is `null` and `history_key` / `history_epoch` carry the pin-history row its messages are verified against — the row at the subject's **last key-bearing epoch**, strictly below its `key_epoch` (which is at least 2: epoch 1 is the genesis pin and the revocation advanced it without a key row) — and, because a suspension or retirement revokes every credential of the subject in the same transaction, no credential of the subject is `active` in `credentials_before`. The key a snapshot carries (`key` or `history_key`) is the persisted `KeyRecord` — the closed profile of §17.2.4 with the content-derived `key_id` — and is the **same material, member for member**, as the declared key of `keys` the transcript's signatures are verified against. The validator refuses a transcript that breaks any of these rules. |
| `token_uses_before` | `{<token_id>: uses}` — the broker's durable use counter before the exchange. |
| `credentials_before` / `credentials_after` | the host-scoped credential ledger, rows `{credential_id, actor_id, host_id, state: active｜revoked}`. |
| `reissue_path` | `"v1"` (the default) or `"v1.1"`: the enrollment path generation a **credential re-issuance** travelled on (PROTOCOL.md §17.2.2, §19). On `v1` every message is the legacy closed shape — the shape an **old strict reader** accepts, so a `CredentialResult` carrying `key_epoch` there is a broken fixture; on `v1.1` the `CredentialResult` is the distinct closed shape with a **required** `key_epoch`, and the request, challenge and proof are the v1 shapes unchanged (no epoch in the challenge). |
| `v11_probe` | `{"status": 404｜405}`: the v1.1 client's first `CredentialRequest` went to `/enroll/v1.1/credential_request` and a v1.0 broker answered that status with **no protocol message**; the transcript's messages are then the v1 fallback and the client's cached epoch is unknown. Any other status is a refusal and is **final** — the validator refuses it, because no fallback exists to transcribe. |
| `pin_at_commit` | the pin the broker reads at the **commit** step when an authority revision committed between the challenge and the proof (default `pin_before`): the subject state, the proving key and the result's `key_epoch` are judged there. Its `key_epoch` is strictly greater than `pin_before`'s. |
| `known_epoch_before` / `known_epoch_after` | the v1.1 client's cached pin epoch (`null` = unknown) before and after the exchange, **recomputed**: a result's epoch is adopted only when greater than the known one (monotone), a refusal changes nothing, a v1 fallback after a v1.1 probe leaves it unknown. `known_epoch_after` is required on a v1.1 transcript and on a probed fallback. |
| `host_decisions_allowed` | `false` when the broker's policy refuses pending host decisions outright. |
| `record_expires_at` | the enrollment **record deadline** `D` (PROTOCOL.md §17.2.1, REFERENCE.md §18.3 `enrollment_expiry`) — a clock of its own, **never** the nonce window a challenge's `expires_at` carries. A record is live for `t < D` and `expired` for `t ≥ D` (the deadline instant is the expired side). Every `EnrollStatusResponse` is judged against it at **its own** instant: `committed` (with the result) only before `D`, `expired` (no result) only at or after it, `activated` only for a record whose `activation_at` precedes `D`. Required whenever the walk goes `committed → expired` and whenever the transcript carries an `EnrollPending`, whose `expires_at` MUST equal it. |
| `enrollment_expiry` | seconds — the deadline's source: `record_expires_at` MUST equal the record's first challenge `broker_time` plus this. |
| `record_credential_id` | the credential the record's commit issued (persisted record context, independent of any `EnrollResult` on the wire): a `committed → expired` record revokes THIS row of the credential ledger and no other, even when no result was ever delivered. |
| `record_state_before` | for a refusal that leaves the record unchanged: the state the record was in before the refused action. The walk ends there; a pure status-poll transcript may end on a terminal state only by stating it (an `expired` one must be refused at or after `D`). |
| `nonce_effect` | `{before, after}`: the durable state (`unspent` / `spent`) of the exchange's `nonce_b` over the transcript. A proof the broker received consumes it (the walk reaches `proof_received`), even when the record then ends `expired`; a sweep alone, or a refusal before the proof is received, leaves it as it was. |
| `activation_at` | the instant the record's credential was first used; it MUST precede `record_expires_at` — an `activated` record never expires, and a connection at or after `D` finds the record `expired` and its credential revoked. |
| `pin_after` | the pin-store entry after an exchange in which a committed record **expires**: it MUST be the pin the record expired under — the pin the commit wrote, or `pin_before` when the transcript states one, **including a `suspended` or `retired` snapshot**: expiry writes no pin, so it neither restores nor suspends nor retires anyone (the exchange ends, the identity does not). |
| `refusal` | on a witness of the refusal matrix: `{defects, before, after}`, the defects the transcript exhibits and the `{record, nonce_b}` projections around its refusal. The validator checks the declared code is the first defect in the check order, the effect is the rule's, and the mechanically visible defects (a foreign session, a replayed nonce pair, a late presentation, a wrong signer behind an earlier code) are really in the messages. |
| `owned_keys` | KeyRecords an existing principal owns for good (a pin or a `pin_history` key, expired enrollment or not): a candidate among them is `key_already_enrolled`, which is why starting over as a new identity needs a new key. |

Both challenges carry a **`root_chain`** (§17.2.3): the ordered list of
root-rotation artifacts since the domain's genesis, strictly increasing in
`key_epoch` from `2`, empty when the root never rotated. The validator walks it
from the client's anchor — each link signed by the root before it — pins the
newest root, and applies the **clock rule**: before a link's `grace_until` the
root it superseded is still accepted, at or after it only the successor is,
while the rotation artifact itself always verifies from its predecessor so a
client returning late still upgrades.

**Chain completeness** closes the truncation rollback: `attestation_status`
names the `root_epoch` it was issued under and MUST be signed by the root at
that epoch — the current one — and the chain MUST end there (its last
`key_epoch`, or `1` when empty). A broker that simply drops the chain therefore
cannot present a status the current root issued, and a chain ending **below**
the epoch the client already holds is refused outright.

**Chain binding** closes the other half. A client at `client_anchor_epoch > 1`
holds a `(root, root_epoch)` **pair**, and the chain must **contain** it: a link
whose `key_epoch` equals `client_anchor_epoch` and whose `new_key` is exactly
`client_current_root`. A chain that reaches a high enough epoch on **another**
history — a second, equally well-signed epoch-*n* rotation (equivocation), or a
chain that simply skips the held epoch — passes the walk and the rollback rule
and is still refused with `broker_unanchored`. Binding is to the pair, not to
the chain's end, so a chain that passes through the held pair and rotates on
still advances the anchor. **The held pair advances within an exchange**, not
only across exchanges: each bootstrap-carrying message that passes its anchor,
attestation and status checks moves the client's `(root, root_epoch)` to that
chain's end, and every later one is resolved against the moved pair — so a
transcript whose first challenge advances the client to epoch 3 and whose later
`EnrollStatusChallenge` carries an equally well-signed chain ending at epoch 2 is
that same rollback (`broker_unanchored`), while a repeated identical chain and a
forward-only one both pass.

**Two clocks.** The validator recomputes the chain at `client_time` for what the
client accepts, and again at each **action instant** for what the broker does —
the proof-processing instant for the roots a token's issuer is weighed against,
the commit instant for the ones a decision signer is — because the same clock
rule applied to different instants is exactly what "two clocks" means. The client
refuses the exchange outright when its clock and the challenge's issuance instant
are farther apart than `max_clock_skew`: with no bounded relationship between
them, a freshness window can be made to say anything.

**Broker instants are action-local.** Every broker-signed message carries the
broker's observation instant for the action it reports — the **issuance** in
`EnrollChallenge.broker_time`, `CredentialChallenge.broker_time` and
`EnrollStatusChallenge.broker_time`; **proof processing** in
`EnrollPending.broker_time` when the proof is retained pending; the **commit** in
`EnrollResult.pinned_at` (proof processing itself for a direct enrollment,
decision application plus commit for a pending one — and, when a pending
enrollment's result is recovered through a status exchange, the `pinned_at` of
the `result` that exchange's response carries) and in
`CredentialResult.issued_at`; the **answer** in
`EnrollStatusResponse.broker_time`. Those instants are non-decreasing in message
order, and a client → broker message the broker refuses states its own with the
entry's `at`.

Every broker-side check is then judged at the instant of the action that
performs it, never at one transcript-wide time: a challenge's `expires_at`, a
token's `expires_at` and the roots the token's issuer is weighed against at the
**proof-processing** instant; the decision signer's authority and the broker's
own authority to commit at the **commit** instant; a status response at the
**answer** instant.

**Authority is verifiable from the wire.** A client holds no attestation history,
so it judges every broker action of an exchange against exactly the attestations
the broker **presented** in that exchange's **bootstrap-carrying** messages —
`EnrollHelloResult`, `EnrollChallenge`, `CredentialChallenge` and
`EnrollStatusChallenge` — each verified against the anchor at its receipt. That
presented set is the whole authority history: there is no transcript-level
declaration of one, because there is nothing on the wire for a fixture to
declare. Within it the **effective attestation** (§17.2.3) is selected at the
action's own instant — a revocation leaves none; the candidates are the forms
with `not_before ≤ t`; the effective one has the greatest `not_before`; a tie is
ambiguous and leaves none — and the action is `authority_invalid` unless that
attestation contains the instant (`t ≤ valid_until`). The actions gated this way
are challenge issuance (every challenge kind), `EnrollPending.broker_time`,
`EnrollResult.pinned_at`, `CredentialResult.issued_at` and
`EnrollStatusResponse.broker_time`. Two messages carrying the **same** artifact —
the off-host preflight and the challenge that repeats it verbatim — present
**one** attestation, so repeating an artifact cannot manufacture the
equal-`not_before` ambiguity.

The client's window check at its receipt instant (`attestation_stale`) is the
**other clock** and stays first; it is not a substitute, because an attestation
can be live for the client at receipt and already dead at the instant the
broker commits. Selecting at the action's instant is what lets a **renewal** —
the same `broker_key` attested again over a later window — carry an exchange
across an expiry boundary, and requiring the renewal to be **presented** is
what makes the rule checkable: a broker never relies on an attestation the
client has not seen, so when its presented attestation expires before it
completes an action it refuses with `authority_invalid` and the client restarts
with a fresh challenge that presents the renewal. **Every broker signature is
bound to one key that way**: a bootstrap-carrying message's `broker_sig` to the
`broker_key` it presents **itself**, every other broker-signed message
(`EnrollPending`, `EnrollResult` — the one a status response carries included,
at its own `pinned_at` — `EnrollStatusResponse`, `CredentialResult`) to the
`broker_key` of the attestation **effective at that action's instant**, and a
delegated-signed `enrollment.decision` to the one effective at the **commit**;
never to the union of the keys seen anywhere in the exchange, so a mid-exchange
**rekey** carries an exchange only while each action is signed by the key
effective at it, and a key a later activation superseded signs nothing the
client accepts (`broker_unanchored`; `authority_invalid` for the decision).
`authority_invalid` therefore belongs to **both** sides: an instant the client
can read off a message it received it refuses on its own
(`client_abort: true`), and an instant only the delivery states is the broker
refusing its own action before it writes.

**Broker nonces are bound to their connection.** Every broker-issued `nonce_b`
is bound to the connection it was issued on — the loopback socket connection, or
the authenticated TLS session off-host — and the message that answers it
(`EnrollProof`, `CredentialProof`, `EnrollStatus`) is accepted only there, and
only once. Presented on another connection it is `session_mismatch`, yields
nothing, and leaves the nonce **unconsumed** for the connection it belongs to;
presented again on its own connection after being answered it is
`proof_replayed` / `status_replayed`. `session_mismatch` is broker-side (never a
`client_abort`) and writes nothing, so the record is unchanged.

**Result recovery is a two-step poll, and its challenge is a challenge.**
`EnrollStatusRequest {enrollment_id, nonce_s}` (unsigned) asks for a challenge;
`EnrollStatusChallenge {enrollment_id, nonce_s, nonce_b, broker_id, broker_time,
broker_attestation, attestation_status, root_chain, expires_at, broker_sig}`
answers with a **single-use, connection-bound** `nonce_b`; `EnrollStatus
{enrollment_id, nonce_s, nonce_b, sig}` is candidate-signed over the other
members; and `EnrollStatusResponse` is unchanged. `nonce_s` stays the client's own
echo — the challenge and the response echo it — so a poll can never be
constructed offline from a captured one. The broker consumes `nonce_b` atomically
with its answer and retains it until `expires_at` plus the replay horizon: a
consumed one is `status_replayed`, one past `expires_at` is `challenge_expired`,
and either refusal returns neither state nor result.

The status challenge **carries the bootstrap trio**, so a client recovering a
result authenticates the broker it is about to hand a poll to from its anchor
alone, on the connection it is recovering on: it runs on it exactly the §17.2.1
anchor checks it runs on an `EnrollChallenge` — the skew (`clock_skew`), the
chain verified from the genesis anchor through the held pair
(`broker_unanchored`), the attestation's own verification, the status's
`broker_id` and `attestation_digest` relation and its freshness
(`attestation_stale` / `attestation_revoked`), the attestation's window
containing the client's **receipt** instant, and off-host `broker_key = tls_key`
— and the broker's own authority at `EnrollStatusChallenge.broker_time` is
weighed before any `nonce_b` is redeemable (`authority_invalid`). That is also
how a **renewed** attestation reaches a client recovering a result across an
expiry boundary.

A poll is therefore judged in the order value domains (`message_malformed`) →
the skew (`clock_skew`) → the client's bootstrap checks against its
(chain-upgraded) anchor (`broker_unanchored` / `attestation_stale` /
`attestation_revoked`) → the broker's authority at the challenge's own instant
(`authority_invalid`) → candidate signature (`proof_invalid` — a poll is a
**proof of key possession** over the broker's nonce, so a poll not signed by the
candidate key, which for a committed record **is** the pinned key, is the same
typed failure a proof gets; no new code) → session binding (`session_mismatch`)
→ nonce consumed or expired (`status_replayed` / `challenge_expired`) → state;
and the `EnrollStatusResponse` is then judged at its **own** `broker_time`. Every
one of those refusals only **reads** the record, so it leaves it exactly as it
was. Consumption is per **nonce**, so the key holder recovers as often as it asks
for a fresh challenge: a lost result stays recoverable exactly while a captured
poll stays worthless.

**The fresh status names the attestation it speaks about.** `attestation_status`
is `{broker_id, attestation_digest, root_epoch, revoked, issued_at, sig}`, where
`attestation_digest = base64url(SHA-256(JCS(artifact minus sig)))`, unpadded —
the digest of the attesting artifact's **signed** members, the same preimage its
own signature covers. The client requires the presented `broker_attestation`'s
digest to equal it; a status that names another attestation — a superseded one
of the same broker included — proves nothing about this one and counts as
**absent**: `attestation_stale`, client-side, and not `broker_unanchored`,
because the presented attestation chains to the anchor perfectly well. The member
is required in **both** forms; for `revoked: true` it names the attestation being
presented. The digest is **relational**, checked alongside
`attestation_status.broker_id` and **before** the status is read as evidence
either way: a revocation of B is not a revocation of A, so a `revoked: true`
status with a foreign digest is `attestation_stale`, never
`attestation_revoked` — a broker cannot be made to look revoked by a statement
about someone else's attestation, nor escape a real revocation by presenting a
different one.

**Value domains are closed.** A message's **key set** is a fixture-shape rule (a
fixture with the wrong members is a broken fixture); a member whose **value**
leaves its domain is the typed `message_malformed` refusal, made by whichever
side **receives** the message — the client for the broker→client messages
(`EnrollHelloResult`, `EnrollChallenge`, `EnrollPending`, `EnrollResult`,
`EnrollStatusResponse`, `CredentialChallenge`, `CredentialResult`, which then
declare `client_abort: true`), the broker for everything else. The domains:
every nonce (`nonce_h`, `nonce_c`, `nonce_b`, `nonce_s`) is 16 random bytes as
**canonical unpadded base64url** (22 characters, zero trailing pad bits, so one
nonce has exactly one spelling); `policy.allowed_algs` is a non-empty set drawn
from `{ed25519, es256}` and `policy.token_required` / `policy.approval_required`
are JSON booleans; `enrollment_id`, `credential_id`, `actor_id`, `host_id`,
`broker_id` and `token_id` are ULIDs; `requested_at`, `broker_time`,
`expires_at`, `pinned_at`, `poll_after`, `not_before`, `valid_until`,
`issued_at`, `pinned_at` and `grace_until` are RFC 3339 UTC times in the
envelope's profile;
`actor_kind` and `allowed_kinds` draw from the closed actor kinds;
`decision` is `approve｜reject`; `key_epoch`, `max_uses` and `v` are integers
`≥ 1`; `transport_credential` and `attestation_status.attestation_digest` are
non-empty canonical unpadded-base64url
strings; `host` is exactly `{id}` or `{new}`; and `EnrollStatusResponse.state` is
one of the closed enrollment states. A signed object **nested** in a message is
held to the same domains as its standalone form.

**One signing rule.** Every `sig` / `broker_sig` covers the JCS form of **its own
message with the signature member removed**. Where §17.2.1 names the covered
fields explicitly — `EnrollProof`, `EnrollStatus`, the status response, the
`CredentialProof`, and the token's "every other member" — that list *is* the
message minus its signature, so the one rule reproduces all of them. Signers are
resolved by the container's **content-derived `key_id`** (§17.2.4), so a
transcript names its keys once and every signature points at one of them. A
signed object **nested** in a message is held to the same closed shape as its
standalone form: the challenge's `broker_attestation` is byte-identical to the
logged `authority.attestation`, its `token` to an `EnrollToken`, and a status
response's `result` to an `EnrollResult`.

Nothing is trusted. The validator verifies every signature against the declared
keys, checks the closed shapes, the nonce and field echoes, the `expires_at`
binding inside the proof, the state walk, and the credential ledger, and
**derives** the typed verdict from the messages and the declared broker state —
so a transcript cannot claim an acceptance or a failure the exchange does not
produce.

| Fixture | Expected |
|---------|----------|
| `enrollment-token-happy-path` | accept (token → challenge → proof → result; `actor.id` allocated, `key_epoch` 1, the host-bound credential issued, `delegation` copied from the token) |
| `enrollment-pending-approval-then-committed` | accept (`pending` → polls through `approved` and `committing` → `committed` **with** the result → `activated`) |
| `enrollment-lost-result-recovered-via-status` | accept (the reply is lost; the result is re-delivered through a candidate-signed `EnrollStatus`, then `activated` **without** the credential) |
| `enrollment-committing-redriven-after-crash` | accept (`crash_after: committing`; the pin is unusable and the credential unactivatable until the genesis is re-driven and the record finalizes) |
| `enrollment-committing-redrive-fenced-by-retirement` | reject (`actor_retired`, `crash_after: committing` — the subject was retired while the record sat at `committing`; the restart re-drive re-reads the pin state at the commit step and **fails the record** — the one refusal that changes it, to `failed`, because a `committing` record must reach a terminal and can never finalize once the retirement is absorbing — writing nothing else: the pin stays `retired`, the credential the record would have activated is already `revoked`, no token use; REFERENCE.md §17.7) |
| `enrollment-tokenless-offhost-host-proposal-requires-decision` | accept (a host proposal enters `pending` **even with `approval_required: false`**; the decision selects the `host_id` and the delegation) |
| `host-enrollment-additional-host` | accept (the pinned key proves; the token's `host_id` claim binds the second host; the first host's credential is untouched) |
| `credential-reissue-revokes-previous` | accept (the pinned key proves; the previous `credential_id` for that `(actor_id, host_id)` pair is **revoked**; other hosts untouched) |
| `enrollment-replayed-proof-rejected` | reject (`proof_replayed` — the first proof is processed **normally** (token accounted, identity pinned, credential issued, `EnrollResult` answered: the walk reaches `committed` and the ledger holds the credential) and the identical proof is then presented again on the **same** connection. Both nonces are single-use and the first presentation spent them; distinct from `proof_invalid`, because the signature is perfectly good. The refusal writes nothing: the first presentation's effects stand) |
| `enrollment-replayed-proof-after-restart-session-mismatch` | reject (`session_mismatch` — the same replay after a broker restart: a restart ends every connection, so the identical proof arrives on a **new** one, and session binding precedes the replay check even though the nonces are spent) |
| `enrollment-token-missing-when-required` | reject (`token_missing` — `token_required` has **no** pending path) |
| `enrollment-token-consumed` | reject (`token_consumed` — the durable per-`token_id` counter already reads `max_uses`) |
| `enrollment-token-expired` | reject (`token_expired`) |
| `enrollment-token-audience-mismatch` | reject (`token_audience_mismatch` — the token names another broker) |
| `enrollment-token-binding-mismatch` | reject (`token_binding_mismatch` — bound to another **exact** `{alg, public_key}`, never a `key_id`) |
| `enrollment-kind-not-allowed` | reject (`kind_not_allowed` — the enrolled kind is fixed by the token, not chosen by the client) |
| `enrollment-alg-unsupported` | reject (`alg_unsupported` — an `es256` principal key offered to a domain whose `policy.allowed_algs` is `[ed25519]`) |
| `enrollment-attestation-stale` | reject (`attestation_stale`, client-side — the status is older than `attestation_status_max_age`; a bootstrap client proves non-revocation by freshness) |
| `enrollment-attestation-revoked` | reject (`attestation_revoked`, client-side — `revoked: true` **naming the attestation presented**, with the matching `authority.attestation` in the log) |
| `enrollment-broker-unanchored` | reject (`broker_unanchored`, client-side — the attestation is signed by a key that is not the anchor, so `broker_sig` cannot be trusted either) |
| `enrollment-pending-rejected` | reject (`approval_rejected` — `pending → rejected` is terminal: no `actor.id`, no credential) |
| `enrollment-host-proposal-not-permitted` | reject (`host_approval_required` — the broker's policy disallows pending host decisions, so the request is refused outright rather than parked) |
| `credential-reissue-concurrent-two-proofs` | accept (two individually valid proofs for one pair, applied in the broker's linearized order: the second supersedes the first, exactly one credential live) |
| `credential-reissue-lost-result-retry` | accept (the **identical** proof re-sent returns the stored result: the same `credential_id`, no second live credential, the ledger unchanged) |
| `credential-reissue-fresh-nonces-supersede` | accept (a proof with **fresh** nonces after a lost reply is a new re-issuance: a new credential, the previous one revoked) |
| `credential-reissue-v1-path-legacy-shapes-from-v11-broker` | accept (**matrix cell 1**, a v1.0 client against a v1.1 broker: the v1 path serves the legacy shapes byte for byte, the `CredentialResult` has no `key_epoch`, so the **old strict reader** accepts it and the signature verifies over the same bytes as ever; a v1.1 broker never sends the extended result on the v1 path — PROTOCOL.md §17.2.2) |
| `credential-reissue-v11-client-falls-back-on-v10-broker` | accept (**matrix cell 2**, a v1.1 client against a v1.0 broker: the v1.1 path answers `404`, the only fallback statuses are `404`/`405`, the exchange repeats on the v1 path and the legacy result carries no epoch, so the client's cached epoch becomes **unknown** — the operator-provided fallback, never a guess) |
| `credential-reissue-v11-extended-result-epoch-learned` | accept (**matrix cell 3**, v1.1 against v1.1: the unchanged challenge, then the distinct closed `CredentialResult` with a **required** `key_epoch` equal to the pin epoch at the commit, signed whole; the client, which knew none, adopts it) |
| `credential-reissue-v11-authority-revision-between-challenge-and-proof` | accept (an authority **restore** commits between the challenge — issued while the subject was `suspended(2)` — and the proof, which the **restored** key signs: the commit reads `pin_at_commit` = `pinned(3)`, the result carries `key_epoch` 3 and that is what the client adopts; the challenge carried no epoch to contradict it) |
| `credential-reissue-v11-lost-result-retry-identical` | accept (the identical proof re-sent returns the **stored** extended result verbatim — the same `credential_id`, `key_epoch` and `broker_sig`, no new read of the epoch, no second credential; the client adopts the epoch once) |
| `credential-reissue-v11-stale-result-does-not-lower-known-epoch` | accept (the client already knows epoch 4 when the stored result of an earlier commit, `key_epoch` 3, arrives: `known_epoch` is monotone and stays 4 — an epoch is current only as of its commit) |
| `credential-reissue-v11-refusal-is-final-no-fallback` | reject (`principal_suspended` on the v1.1 path — a typed protocol refusal from a broker that serves v1.1 is final: the transcript ends, nothing is retried on `/enroll/v1`, the cached epoch is unchanged; only `404`/`405` fall back, and the validator refuses any other `v11_probe` status) |
| `credential-reissue-fenced-by-retirement` | reject (`actor_retired` — a `CredentialProof` valid when its challenge was issued, but the subject's retirement committed first: refused at the commit step, the ledger unchanged; PROTOCOL.md §17.2, REFERENCE.md §17.7) |
| `credential-reissue-refused-while-suspended` | reject (`principal_suspended` — a suspended subject has no current pin to prove with (`pin_before.key` is `null`, the proof verifies against `history_key`) and every credential of the subject is already `revoked`; re-issuance waits for an authority restore) |
| `enrollment-status-poll-while-suspended-refused` | reject (`principal_suspended` — the status poll is an exchange about an existing subject and needs the subject's **current** pin, which a suspended subject has none of; the `EnrollStatus` is well-signed by the key that *was* pinned — verified against `history_key` — so it reaches the commit step and is refused there, never `proof_invalid`; record and ledger untouched, the subject's credential already `revoked` by the suspension) |
| `enrollment-candidate-key-is-broker-key-rejected` | reject (`key_already_enrolled` — the candidate key is the enrolling broker's own attested `broker_key`, token-bound and validly proved with; a key belongs to one principal for all time in every history the domain holds, the attested broker keys and the root's included, so step 1 refuses it before anything is pinned; PROTOCOL.md §17.2, §17.2.1 step 1; REFERENCE.md §9.3 `key_ownership`) |
| `enrollment-candidate-key-reserved-by-pending-rotation-rejected` | reject (`key_already_enrolled` — the candidate key is one a **pending** local rotation **claimed at its reservation** (`reserved_keys`; `key_ownership` source `reserved`) and has not yet finalized: the claim is exclusive from the reservation on, so step 1 meets it exactly as a pin — the window between a reservation and its append admits no second owner; REFERENCE.md §9.2 step 6, §9.3) |
| `enrollment-status-poll-after-retirement-refused` | reject (`actor_retired` — every exchange about a retired subject is refused at the commit step, a poll included; record and ledger untouched) |
| `authority-attestation-artifact-round-trip` | accept (the logged `authority.attestation` payload — inner `sig` included — deep-equals the challenge's `broker_attestation`; both signatures verify against the anchor) |
| `enrollment-root-rotation-chain-upgrades-anchor` | accept (a one-link `root_chain` upgrades a stale anchor; the artifacts are signed by the **new** root, after the deadline) |
| `enrollment-root-rotation-old-root-within-grace` | accept (the same chain with old-root artifacts and `broker_time` **before** `grace_until`: both roots verify) |
| `enrollment-root-rotation-old-root-after-grace` | reject (`broker_unanchored` — the identical exchange at or after `grace_until`: only the new root is accepted) |
| `enrollment-root-rotation-chain-broken` | reject (`broker_unanchored` — a link not signed by the root its predecessor introduced) |
| `enrollment-status-other-broker` | reject (`attestation_stale`, client-side — a fresh, anchor-signed status **about another broker** proves nothing here; the checks are relational) |
| `enrollment-status-future-dated` | reject (`attestation_stale`, client-side — freshness is a window: `0 ≤ client_time − issued_at ≤ max_age`) |
| `enrollment-challenge-expired` | reject (`challenge_expired` — the challenge's `expires_at` has passed at `broker_time`; the deadline is bound inside the proof's signature) |
| `enrollment-token-issuer-not-anchor` | reject (`token_invalid` — `issuer` must be the pinned authority's **exact** `KeyRecord`; a token that names its own root proves nothing) |
| `enrollment-token-host-mismatch` | reject (`token_host_mismatch` — the token's `host_id` claim is not the host the challenge echoes) |
| `credential-reissue-key-not-pinned` | reject (`proof_invalid` — a `CredentialProof` carries no `actor_kind` and no `key`: it is bound to the pin **through its `actor_id`**, so its `sig.key_id` must be that pin's current key) |
| `credential-reissue-changed-message-spent-nonces` | reject (`proof_replayed` — the first proof **completes** (previous credential revoked, a new one issued, `CredentialResult` answered, ledger updated); a second proof then **reuses the spent challenge's nonces under changed bytes** (another `host_id`, a fresh valid signature) on the same connection, never a fresh request manufacturing the old broker nonce. The idempotent retry is byte-identical, and equality of the whole message is what separates them; the refusal writes nothing) |
| `enrollment-clock-skew-rejected` | reject (`clock_skew`, client-side — `broker_time` ten minutes from `client_time`) |
| `enrollment-status-fresh-by-client-clock` | accept (a status dated **after** `broker_time` and **before** `client_time` is fresh: bootstrap freshness is the client's clock's business) |
| `enrollment-root-chain-truncated-rejected` | reject (`broker_unanchored`, client-side — an empty chain with a `root_epoch: 2` status: truncation cannot pass a status the current root issued) |
| `enrollment-root-chain-below-client-epoch-rejected` | reject (`broker_unanchored`, client-side — a chain ending below the epoch the client already holds) |
| `enrollment-from-upgraded-anchor-accepted` | accept (the client already holds epoch 2; the same chain is re-verified **in full from the genesis anchor** and accepted at the epoch it holds) |
| `credential-reissue-from-upgraded-anchor-accepted` | accept (the recovery path reads the same anchor state as the enrollment path) |
| `enrollment-root-chain-equivocated-branch-rejected` | reject (`broker_unanchored`, client-side — a perfectly signed **different** epoch-2 rotation by the same genesis root, then its epoch-3 successor: the chain ends **above** the held epoch and never contains the held pair, so equivocation is refused rather than followed) |
| `enrollment-root-chain-skips-held-epoch-rejected` | reject (`broker_unanchored`, client-side — a well-formed chain that jumps genesis → epoch 3, skipping the pair the client committed to; a gap is not an upgrade path) |
| `enrollment-from-upgraded-anchor-advances-accepted` | accept (a two-link chain that **passes through** the held pair and rotates on: the client advances to the epoch-3 root, which signs the attestation and its status — binding refuses another history without freezing the client) |
| `enrollment-multi-bootstrap-root-rollback-rejected` | reject (`broker_unanchored`, client-side — the first `EnrollStatusChallenge` advances the client from the genesis anchor to epoch 3 and a second carries an equally well-signed chain, attestation and status that stop at epoch 2: the pair the client upgraded to **inside this exchange** refuses the older history, so one exchange is not a rollback window) |
| `enrollment-multi-bootstrap-root-forward-accepted` | accept (three polls on one exchange: the epoch-2 chain upgrades the client, the second poll repeats it **verbatim** and is accepted unchanged, the third carries the epoch-3 link and advances the pair again — the in-exchange advance refuses a rollback without freezing the client on the epoch it first saw) |
| `enrollment-hello-nonce-h-invalid-alphabet-rejected` | reject (`message_malformed` — `nonce_h` spelled in standard base64; the **broker** received it, so there is no record and no `client_abort`) |
| `enrollment-request-nonce-c-padded-rejected` | reject (`message_malformed` — the canonical nonce with its padding restored: one value, two spellings) |
| `enrollment-challenge-nonce-b-wrong-length-rejected` | reject (`message_malformed`, client-side — canonical base64url of 18 bytes: a nonce's **width** is part of its domain) |
| `enrollment-challenge-nonce-b-noncanonical-rejected` | reject (`message_malformed`, client-side — 22 characters of the right alphabet whose trailing pad bits are set, so the string does not re-encode to itself) |
| `enrollment-challenge-policy-string-boolean-rejected` | reject (`message_malformed`, client-side — `token_required` is the string `"true"`; truthiness coercion is where two clients read opposite policies from one signed challenge) |
| `enrollment-challenge-policy-unknown-alg-rejected` | reject (`message_malformed`, client-side — an algorithm outside the closed `{ed25519, es256}`; the vocabulary is closed, so an unknown name is not a member a client may ignore) |
| `enrollment-challenge-policy-duplicate-alg-rejected` | reject (`message_malformed`, client-side — `allowed_algs` is a **set**, so a repeat has no canonical form) |
| `enrollment-challenge-policy-empty-algs-rejected` | reject (`message_malformed`, client-side — an empty `allowed_algs` is a challenge with **no** negotiation input; `message_malformed` precedes `alg_unsupported`, so the client reports the malformed message rather than blaming its own key) |
| `enrollment-offhost-preflight-happy-path` | accept (TLS, then `EnrollHello` / `EnrollHelloResult`, then the enrollment; the attested `broker_key` **is** the TLS key and the challenge repeats the attestation verbatim) |
| `enrollment-offhost-tls-relay-rejected` | reject (`broker_unanchored`, client-side — a relay terminates TLS and presents its own key; every signature it forwards is genuine and the exchange still stops before any secret. No state walk: the broker never opened a record) |
| `enrollment-offhost-request-on-unpreflighted-connection-rejected` | reject (`session_mismatch`, broker-side — the preflight completed on `c1` and the token and `EnrollRequest` arrive on `c2`, a connection the client never authenticated; every signature is genuine and only the delivery differs. The preflight binds exactly the connection it ran on, so the request on the unauthenticated connection is refused before anything else about it is examined: no challenge, no record, no token use) |
| `enrollment-offhost-fresh-preflight-on-second-connection-accepted` | accept — a whole enrollment on `c1`, then a result recovery on a new connection `c2` that first runs its **own** `EnrollHello` / `EnrollHelloResult` preflight; the status request, the challenge issued on `c2`, the poll and the re-delivered result all travel on an authenticated connection. A second connection is never covered by the first preflight |
| `enrollment-decision-by-non-authority-rejected` | reject (`authority_invalid` — a decision signed by the candidate; v1 has **no** capability-style grant, only the domain root or a currently attested delegated broker key. The refusal is a Phase A rejection of the *event*: it writes nothing, so the record stays `pending` for a valid decision and the walk ends there, not at a terminal) |
| `host-enrollment-token-missing-in-request` | reject (`token_invalid` — the token appears only in the proof, so it cannot have selected the host the challenge was signed over) |
| `host-enrollment-token-changed` | reject (`token_invalid` — the proof echoes a different token from the request's) |
| `host-enrollment-late-token` | reject (`token_invalid` — a tokenless host **proposal** with a token produced at proof time, converting a pending decision into a token claim after the fact) |
| `host-enrollment-kind-mismatch` | reject (`proof_invalid` — a host enrollment is a credential operation: the proof's `actor_kind` and `key` are the pinned record's) |
| `enrollment-status-recovery-two-step-accepted` | accept (request → challenge → candidate-signed poll → the committed result; `nonce_s` is only the client's echo, so a poll cannot be constructed offline, and the challenge carries the **bootstrap trio** so the client authenticates the broker from its anchor before it hands over a poll) |
| `enrollment-status-poll-redelivers-superseded-credential` | accept (the stored result names a credential the ledger now holds **revoked** — superseded by a re-issuance on the same host — and is re-delivered verbatim; the re-delivery **issues nothing**: a `credential_id` is issued exactly once and a poll never issues, so the ledger is unchanged and the successor stays the one live credential of the pair — the ledger-wide replay rule) |
| `enrollment-status-preplay-on-other-connection-rejected` | reject (`session_mismatch` — the challenge is issued on `c1` and the signed `EnrollStatus` answering it arrives **first** on `c2`: it yields nothing, and the nonce stays unconsumed for `c1`) |
| `enrollment-status-replayed-second-poll-rejected` | reject (`status_replayed` — the **same signed** `EnrollStatus` twice on one connection: the first is answered with the committed result, the second is refused. The credential is handed out once, to the poll that spent the nonce) |
| `enrollment-status-challenge-expired-rejected` | reject (`challenge_expired` — the status challenge is issued inside its window and the poll answering it is observed after `expires_at`; the refusal is of the **poll**, so the record is unchanged) |
| `enrollment-status-fresh-challenge-after-consumed-accepted` | accept (the same record polled twice, each under its **own** challenge: consumption is per nonce, so a spent poll never denies the key holder its result) |
| `enrollment-status-signed-by-other-key-rejected` | reject (`proof_invalid` — right connection, right nonces, inside the window, wrong key: a poll is a **proof of key possession**, refused before the connection or the nonce is considered, and it only reads the record) |
| `enrollment-status-challenge-after-attestation-expiry-rejected` | reject (`authority_invalid`, client-side — the `EnrollStatusChallenge` is issued five seconds after the `valid_until` of the attestation it presents. Every client-side check passes; what fails is the **broker's** authority at the challenge's own instant, so no `nonce_b` becomes redeemable, nothing is consumed and the record stays where it stood) |
| `enrollment-status-challenge-under-renewed-attestation-accepted` | accept (the sibling: the same poll where the status challenge **presents** A′ — the same `broker_key` over a later window — with a fresh status naming A′, so the effective attestation at the challenge's instant is A′ and the committed result is delivered) |
| `enrollment-status-response-after-attestation-expiry-rejected` | reject (`authority_invalid`, client-side — the challenge is issued inside A's window and the `EnrollStatusResponse` is answered after it closed, with **no** renewal presented. The result it carries is pinned **inside** A and does not rescue the delivery: the answering action is gated in its own right) |
| `enrollment-proof-on-other-connection-rejected` | reject (`session_mismatch` — a valid `EnrollProof` answering a `c1` challenge on `c2`: the record stays `challenged` and `nonce_b` stays unconsumed for `c1`) |
| `credential-proof-on-other-connection-rejected` | reject (`session_mismatch` — the same rule on the re-issuance path, where the answer would hand back a transport credential; the ledger is untouched) |
| `enrollment-pending-commit-after-attestation-expiry-rejected` | reject (`authority_invalid` — the challenge is issued inside the attestation's window and the delegated-broker-signed decision is applied after it closed; applying the decision and pinning the identity are **one action**, judged at its own instant, so the refusal writes nothing and the record stays `pending`) |
| `enrollment-pending-commit-before-attestation-expiry-accepted` | accept (the identical exchange with the commit one second earlier, inside the same window: the pair differs in the **commit instant** alone, so the window cannot be passed by ignoring it) |
| `enrollment-pending-commit-under-renewed-attestation-accepted` | accept (the same late commit at a broker whose authority **renewed** the attestation — the same `broker_key` over a later window. The renewal is not declared out of band: it is **presented**, in the `EnrollStatusChallenge` of the status exchange the client recovers the result through, so the effective attestation at the commit's own instant is A′ and the client can check it from the wire) |
| `enrollment-mid-exchange-rekey-superseded-signatures-rejected` | reject (`broker_unanchored`, client-side — a **rekey**, not a renewal: A names one delegated key and B, presented in the second recovery poll's challenge with its own fresh status, names another over a later window. The second challenge is signed by B, as a bootstrap-carrying message must be; the `EnrollStatusResponse` after it is still signed by A, the key B superseded, so the answer is refused. The `result` it carries is pinned back inside A's reign and is signed by A quite correctly: supersession takes away the authority to sign **new** actions, not the artifacts signed while it held) |
| `enrollment-mid-exchange-rekey-accepted` | accept (the identical wire with the answer signed by B: a rekey carries an exchange when every action is signed by the key effective at **it**. The pair differs in the response's signer alone, so an implementation cannot pass both by accepting any attested key) |
| `enrollment-mid-exchange-rekey-decision-by-superseded-key-rejected` | reject (`authority_invalid` — every broker-signed message is bound correctly and the `enrollment.decision` alone carries A's key at a commit instant where B is effective. A is still attested and still unexpired there: **supersession** alone takes its authority, so the Phase A refusal writes nothing and the record stays `pending`) |
| `enrollment-direct-commit-after-attestation-expiry-rejected` | reject (`authority_invalid` — no pending path at all: for a direct enrollment, processing the proof **is** the commit, and it is refused before the token is even accounted. **The refusal writes nothing, the proof itself included:** the walk is `challenged`, the nonces are unspent, and the client starts over with a fresh challenge) |
| `enrollment-authority-expired-and-signature-invalid-rejected` | reject (`authority_invalid` — the proof reaches a broker with a lapsed attestation **and** is signed by the wrong key; the authority check precedes the signature, which is never examined; the record stays `challenged`, nonces unspent) |
| `enrollment-authority-expired-and-foreign-session-rejected` | reject (`authority_invalid`, not `session_mismatch` — the same lapsed attestation **and** a connection other than the one the nonce was issued on; nothing is written either way) |
| `enrollment-authority-expired-and-challenge-expired-rejected` | reject (`authority_invalid`, not `challenge_expired` — and unlike `challenge_expired` it does **not** fail the record: the lapsed attestation **and** a closed nonce window write nothing) |
| `enrollment-authority-expired-and-replayed-proof-rejected` | reject (`authority_invalid`, not `proof_replayed` — the first proof commits inside the window, the identical proof is replayed after it closed; the settled record stays `committed`, the nonces stay spent, the ledger is the first proof's) |
| `enrollment-refusal-precedence-matrix` | the `enrollment-refusal-matrix` shape (below): the normative check order and the exact record and nonce effect of every pairing of `authority_invalid` with a bad signature, a foreign session, an expired nonce window and a replay, with single-defect controls — every row backed by a real transcript |
| `enrollment-committed-unactivated-expires-at-record-deadline` | accept (**`committed → expired`**: an initial enrollment commits, the result is delivered and the credential is never used; the status challenge is issued two seconds before `D` and answered **at** `D` with its nonce still redeemable, so the poll answers `expired` with no result; the record's own credential is revoked in the ledger; `pin_after` is the pin the commit wrote — the exchange ended, the identity did not) |
| `enrollment-status-poll-before-record-deadline-delivers-result` | accept (`t < D`: a poll answered one millisecond before the record deadline is live and delivers the stored result. The three siblings differ in the answer's instant alone, and each has its nonce inside its window; `enrollment-status-challenge-expired-rejected` is the opposite split — the nonce window closed while the record is live, a `challenge_expired` refusal of the poll that leaves the record alone) |
| `enrollment-status-poll-at-record-deadline-answers-expired` | accept (`t = D`: the deadline instant is the **expired** side — `expired`, no result, the record's own credential revoked, the pin still pinned — while the poll's own nonce is still inside its window: two clocks) |
| `enrollment-status-poll-after-record-deadline-answers-expired` | accept (`t > D`: a poll answered one second after `D` answers `expired`; the state is judged at the **answer's** instant, not the challenge's) |
| `enrollment-activated-before-record-deadline-never-expires` | accept (the race won by the client: `activation_at` precedes `D`, so the record is `activated` for good and a poll after `D` still answers `activated`; an activated record never expires) |
| `host-enrollment-expired-unactivated-credential-revoked` | accept (an additional host's unactivated credential expires at its own record deadline: **only that host's credential** is revoked; the first host's active credential, the pin and the key history are untouched, and `pin_after` equals `pin_before`) |
| `credential-reissue-after-enrollment-expiry-accepted` | accept (the recovery path for an expired record: the principal is still pinned, so the expired credential is a lost transport credential — the pinned key re-issues a new `credential_id` for that `(actor_id, host_id)`, host 1 untouched) |
| `enrollment-expired-key-reenroll-rejected` | reject (`key_already_enrolled` — starting over with the **same** key: it belongs to the expired identity's pin for good, and nothing is pinned or charged) |
| `enrollment-expired-new-key-enrollment-accepted` | accept (starting over with a **new** key and a token of its own commits as a new identity, a new `actor.id`; the expired identity keeps its pin and key) |
| `enrollment-replay-after-challenge-window-challenge-expired-rejected` | reject (`challenge_expired` — the settled proof replayed one second after the challenge's `expires_at`: every presentation is judged at its **own** instant against its own challenge, and challenge expiry precedes the replay check. As a message under a spent nonce it settles nothing: the record stays `committed`) |
| `enrollment-replay-with-invalid-signature-proof-invalid-rejected` | reject (`proof_invalid` — a repeat under spent nonces signed by another key; the signature precedes the replay check, but a repeat never fails the settled record: it stays `committed`, credential and token use standing) |
| `credential-reissue-replay-after-challenge-window-challenge-expired-rejected` | reject (`challenge_expired` — the byte-identical `CredentialProof` is answered from the stored result only inside the window; one second after it the presentation is `challenge_expired`) |
| `enrollment-status-poll-expired-answer-while-suspended` | accept (a committed record reaches `D` while its subject is `suspended`: expiry writes no pin — `pin_after` equals the suspended `pin_before` — and the state-only poll answers `expired`; the subject-state fence guards only the delivery of a stored result) |
| `enrollment-status-poll-expired-answer-while-retired` | accept (the same under a `retired` pin: same epoch and history, credential already revoked, answer `expired` with no result) |
| `enrollment-status-poll-lost-result-expiry-revokes-own-credential` | accept (no EnrollResult anywhere in the transcript: the record's own credential is `record_credential_id`, revoked at expiry; the same principal's credential on another host stays active) |
| `enrollment-first-proof-after-record-deadline-challenge-expired-rejected` | reject (`challenge_expired`: a one-second record lifetime; the first proof is processed two seconds after the challenge, past `D` and well inside its nonce window; the record ends `expired` and nothing is pinned, charged or issued) |
| `enrollment-approval-at-record-deadline-commits-nothing` | accept (a decision applied exactly at `D` finds an expired record; the poll answers `expired`, no pin, no credential) |
| `enrollment-status-poll-refused-on-expired-record-preserves-it` | reject (`challenge_expired` of a poll about an already expired record: `record_state_before: expired`, the exact record, pin and ledger preserved) |
| `enrollment-replayed-proof-after-activation-rejected` | reject (`proof_replayed`: first exchange commits, the credential is used, then the identical proof is replayed; `record_state_before: activated`, the activated record and the ledger are preserved) |
| `enrollment-replay-with-invalid-signature-after-activation-proof-invalid-rejected` | reject (`proof_invalid` of a repeat under a spent nonce after activation; settles nothing) |
| `enrollment-committing-record-not-swept-at-record-deadline` | accept (`crash_after: committing`: a poll answered exactly at `D` still answers `committing` — the deadline reaches only states that can expire; the commit completes first and the next sweep expires it) |
| `enrollment-rejected-state-preserved-at-record-deadline` | reject (`approval_rejected`: a poll at `D` still answers `rejected`; the terminal state is preserved) |
| `enrollment-failed-state-preserved-at-record-deadline` | reject (`actor_retired`: a poll at `D` still answers `failed`, a state answer the retired subject's fence does not touch) |
| `credential-reissue-replay-after-restart-session-mismatch` | reject (`session_mismatch` — a proof reusing the spent challenge's nonces under changed bytes, sent after a restart on a new connection: session binding precedes the replay check) |
| `enrollment-proof-processed-after-challenge-expiry-rejected` | reject (`challenge_expired` — the challenge's own `broker_time` is inside its window and the proof reaches the broker after `expires_at`: expiry is judged at the instant of the action that consumes the challenge) |
| `enrollment-superseded-attestation-with-fresh-status-rejected` | reject (`attestation_stale`, client-side — the broker holds A (older, still inside its window) and B (newer, active, another key) and presents A with a fresh status whose `attestation_digest` names B) |
| `enrollment-status-digest-mismatch-rejected` | reject (`attestation_stale`, client-side — the digest is of the **right** artifact hashed the **wrong** way, with its `sig` included: the preimage is `JCS(artifact minus sig)`) |
| `enrollment-revoked-status-for-another-attestation-rejected` | reject (`attestation_stale`, client-side — a `revoked: true` status whose digest names **another** attestation: a revocation of B is not a revocation of A, so it counts as absent rather than as `attestation_revoked`) |

The typed-failure vocabulary is closed (§17.2.1): `message_malformed`,
`proof_invalid`,
`proof_replayed`, `status_replayed`, `session_mismatch`, `challenge_expired`,
`broker_unanchored`,
`attestation_stale`,
`attestation_revoked`, `token_invalid`, `token_consumed`, `token_expired`,
`token_audience_mismatch`, `token_binding_mismatch`, `token_missing`,
`token_host_mismatch`, `clock_skew`, `kind_not_allowed`, `alg_unsupported`,
`key_already_enrolled`, `host_approval_required`, `approval_rejected`,
`approval_expired`, plus `authority_invalid` — the broker's own authority
(§17.2.3), on the enrollment channel and in the control plane alike. Two
are not sampled by a transcript and are still required of a conforming
implementation: `approval_expired` is the clock expiry of a pending decision, and
`key_already_enrolled` is the loser of the local commit serialization (§17.2.1,
commit protocol). `authority_invalid` is sampled on the enrollment channel nine
ways — four of them pair it with a second defect to fix its position and its
effect (`enrollment-authority-expired-and-signature-invalid-rejected`,
`-and-foreign-session-rejected`, `-and-challenge-expired-rejected`,
`-and-replayed-proof-rejected`: it is judged before the proof signature, the
session binding, the nonce window and the replay check, and it writes
nothing) — and the five that follow — a decision by a principal with no authority
(`enrollment-decision-by-non-authority-rejected`), a decision applied by a
delegated broker key whose attestation had lapsed at the commit's instant
(`enrollment-pending-commit-after-attestation-expiry-rejected`), a direct
commit at such an instant
(`enrollment-direct-commit-after-attestation-expiry-rejected`), a **status
challenge** issued at such an instant
(`enrollment-status-challenge-after-attestation-expiry-rejected`) and a **status
response** answered at one
(`enrollment-status-response-after-attestation-expiry-rejected`)
— and as a control-event admission failure
(`event-schema-authority-event-unrelated-key`, §1b). The last two are
`client_abort: true` and the others are not, and nothing is asserted about
which: the side is **derived** from where the offending instant is stated. An
instant the client can read off a message it received it refuses on its own;
an instant only the entry's `at` declares is the broker refusing its own action
before it writes. `status_replayed` and `session_mismatch`, by contrast, are
always broker-side and never a `client_abort`: only the broker knows which nonces
it has consumed and which connection it issued them on.

The **check order is normative**, so a multiply-invalid request yields one code
everywhere; the validator recomputes it in exactly that order: the closed value
domains (`message_malformed`, first — a member outside its domain has no meaning
to compare a clock or a policy against) → the skew refusal
(`clock_skew`) → the client's bootstrap checks against its (chain-upgraded)
anchor, run on **every** bootstrap-carrying message at the instant it was
received — whose status checks are **relational** first: about this broker, and,
through the digest, about the attestation presented (`attestation_stale`), both
**before** the status is read as revoking or fresh
→ **the broker's own authority at each action's instant**, weighed against the
attestations it presented (`authority_invalid`)
→ proof signature (`proof_invalid` — the `EnrollProof` answering a
`HostEnrollRequest` carries the **pinned** record's `actor_kind` and `key`; a
`CredentialProof` carries neither and is bound through its `actor_id`; an
`EnrollStatus` is a proof of key possession and is judged here too) →
**session binding** (`session_mismatch`, the connection the answered nonce was
issued on) →
challenge expiry (`challenge_expired`) → the **identical retry** (a
byte-identical `CredentialProof` inside the window is answered from the stored
result; an `EnrollProof` has no such path) → proof replay (`proof_replayed`) →
the status poll's own nonce (`status_replayed` / `challenge_expired`,
recomputed with the other spent-nonce refusals) → the
candidate key's algorithm (`alg_unsupported`) → the token, in the order
request-echo and issuer (`token_invalid`) → audience
(`token_audience_mismatch`) → expiry (`token_expired`) → binding
(`token_binding_mismatch`) → kind (`kind_not_allowed`) → host claim
(`token_host_mismatch`) → uses (`token_consumed`) → the host proposal
(`host_approval_required`) → identity approval (`token_missing` / `pending`).
The state walk is checked against the same narrow edge set: `expired` only from
`challenged`, `proof_received`, `pending`, `approved` and **`committed`** (the
record deadline reached before the credential was first used; never from
`committing`, which completes first); `failed` only from `proof_received`,
`pending`, `approved` and `committing`.

#### The `enrollment-refusal-matrix` shape

One fixture, `enrollment-refusal-precedence-matrix`, states the normative check
order of PROTOCOL.md §17.2.1 and what each refusal **writes**, as a table the
validator recomputes (`validate_refusal_matrix`). It carries `order` (the codes in
check order, which must equal the validator's `ENROLL_CHECK_ORDER`) and `rows`
`{defects, before, reject_reason, after, witness?}`, where `before` / `after` are
`{record, nonce_b}` (`challenged`/`unspent` for a record that has not received its
proof, `committed`/`spent` for a settled one; `failed`/`spent` after a failure).
The code of a row is the first check in `order` that its `defects` contain; the
effect follows from the code alone — `authority_invalid` (and `session_mismatch`,
`proof_replayed` and the client-side codes) write nothing, **any** refusal of a
message under an already-spent nonce leaves the settled record alone, and only a
**first** presentation refused after session binding (`proof_invalid`,
`challenge_expired`) fails the record and spends its nonce. Each `witness` is a
real signed transcript that earns the row's typed verdict **and declares the
row's defects and projections** (`refusal`, validated against its own messages),
so the table cannot drift from the transcripts or the transcripts from the table:
a same-code witness that lacks the second defect, or carries other effects, fails.
The effect rule is indexed by message kind and by whether the nonce was already
spent — a later invalid message never undoes the first presentation.

### 10. Search projection (PROTOCOL.md §13.2, §13.4, §20.1; REFERENCE.md §13.2)

The metadata-only search projection and its two field sets. A
`search-projection` fixture states the **four durable sources** the projection
is derived from — the `log` (retained bodies), the `acceptance_index`, the
permanent `stream_reservations` and the finalizers' `federated_records` — and a
list of `steps` that drive the projection: `feed` (index the accepted events
whose body is retained), `expire_body` / `expire_acceptance` (the retention
sweep and the acceptance sweep removing one source), `reconcile` (apply the
retention boundary to the live projection), `rebuild` (derive the projection
afresh from the sources, with `expect.equals_live` stating whether it equals the
live one) and `query` (a `filter` over the projection with the event ids it
`found`). Every step may state `expect.projection`, the rows after it.

The validator **recomputes** every step from the rules — the retained-envelope
field set (envelope members only, never `payload`), the body-less set (the
accepted tombstone row, the finalizer's `origin_domain` and `recv_seq` (also overlaid on retained rows), and the
reservation's actor and host for a local event only), the two-source retention
rule, the exclusion of non-`accepted` tombstones, and FTS term matching over the
rows' metadata strings — and refuses a fixture whose stated rows, answers or
equivalence claim differ. It also checks the sources are coherent (a body implies
an accepted event and a finalizer row; a local accepted event has a permanent
reservation; the log envelope agrees with its tombstone) and that a
`payload_witness` text (present in a plaintext payload, absent from the clear in
an `encrypted` one) is never a term of any row at any step. `detail` is
`envelope` or `body-less`; a product that names the second `tombstone` maps it.

| Fixture | Expected |
|---------|----------|
| `search-rebuild-equivalence-retained` | transition-valid (three retained events, two local and one sourced; the live rows and a rebuild from the log and tombstones are identical) |
| `search-body-expiry-demotes-to-body-less` | transition-valid (body expired, tombstone remains: the row is exactly the body-less set — found by id, stream and actor, not by type or subject; a rebuild restores the same row) |
| `search-removal-only-when-both-sources-gone` | transition-valid (body first, then acceptance row: the row is demoted, then removed; absent from every query and from a rebuild) |
| `search-body-outlives-tombstone` | transition-valid (a `directive` whose body is kept past the tombstone: the full row stays across the tombstone's expiry and a rebuild; removed only when the body finally expires with no tombstone) |
| `search-body-less-local-vs-federated` | transition-valid (a local body-less entry names `actor_id` + `host_id`; a sourced one names `origin_domain` + `origin_seq` + `recv_seq` and no actor, and is not found by the remote actor) |
| `search-sourced-receiving-sequence-overlay` | transition-valid (a sourced body carries its upstream's `recv_seq` 900, the finalizer row this domain's 41: both the retained-envelope row and the body-less row carry 41 across feed, demotion and rebuild — `recv_seq` is overlaid from the finalizer row, never read from the stored bytes; a local retained row carries it too) |
| `search-rejected-rows-excluded` | transition-valid (a `rejected` acceptance row never appears: not after the feed, the demotion of its accepted neighbour, or a rebuild) |
| `search-payload-not-indexed-plaintext` | transition-valid (a plaintext event with distinctive payload text is found by its subject and never by that text, before or after a rebuild) |
| `search-payload-not-indexed-encrypted` | transition-valid (an encrypted event is indexed by envelope metadata only: its subject finds it, neither the opaque payload nor the sealed plaintext does) |

### 11. HTTP binding (PROTOCOL.md §22; [`protocol/HTTP-BINDING.md`](protocol/HTTP-BINDING.md))

The mandatory wire binding for authentication (X1), event submission and its
acknowledgement (X2), stream registration (X3), the stream-registry read (X4),
the retry of a submission (X7), delivery (X5), delivery acknowledgement (X6),
the resumption of delivery and the inbound cursor (X7), query (X8) and the
enrollment channel (X9–X10, the `http-enrollment` shape below). Every other fixture is
`"category": "http-binding"`, `"shape": "http-exchange"`: a broker state and a
sequence of HTTP exchanges against it. A fixture can be replayed by a harness as
plain HTTP requests.

- **State.** `broker` (`broker_id`, `domain`, `base_url`, `generations`, and
  optionally `content_encodings`, `log_last_origin_seq`, a `transient` refusal,
  `supported_algs`, `supported_minors`, `require_signatures` and the `enrollment`
  member of the discovery document); `credentials`, keyed by a label, each with `actor_id`,
  `actor_kind`, `host_id`, `credential_id`, `credential_state` (`active` |
  `revoked`), `principal_state` (a pin state) and the principal's pinned
  `key_record`. Every required signature in a fixture is a real ed25519
  signature, and the validator verifies it against that pin in Phase A. A fixture carries **no credential value**:
  a credential is a label, and a request names it as
  `Authorization: <scheme> {{credential:<label>}}`. A harness substitutes the
  transport credential that its own enrollment issued for the label, and a
  label with no entry (`unknown`) stands for a credential the broker cannot
  resolve. Then the live `registry` entries; the prior
  `acceptance_index` entries, each naming one of the fixture's `envelopes`.
- **Steps.** Each step has a `request` (`method`, `path`, `headers`, and at most
  one body form: a named `envelope`, an inline `body`, or a raw `body_text`;
  `pad` replaces one existing field of a named `envelope` (`{field, length}`: `field` is a
  dotted path of member names, and the new value is a string of `length` letters `a`), or adds
  spaces to the end of a `body_text` until it has `length` bytes (`{length}`), and `content_length`
  states the size of a body above the ceiling that is never read) and either the
  `response` (`status`, `headers`, `body`) or `lost` — `before-commit` or
  `after-commit`, with the committed `broker_time` — for a response that never
  arrived. A `headers` object states each header name one time, without regard
  to case.
- **Recomputation.** The validator recomputes every response from the binding:
  the check order of HTTP-BINDING.md §5.4, the status of §5.3, the exact error
  body of §5.2, the required headers (`Content-Type`, `Cache-Control: no-store`,
  `WWW-Authenticate`, `Allow`, `Retry-After`), the accepted body of §6.3 and the
  registry read of §7. It threads the effects from step to step: an acceptance
  takes the next `origin_seq` and advances the registry; a permanent Phase B
  refusal records a tombstone and consumes the position, except for a first
  registration; an accepted retirement releases the key and reserves the
  `stream_id` for good; an exact replay answers the stored outcome; a Phase A
  refusal records nothing. `after.registry` states the registry after the last step,
  and `expected` is the outcome of the last response.
- **Body bytes.** The harness sends the JCS bytes of a named `envelope` or an inline
  `body`, so each of them is in the closed JSON domain. A body outside that domain, or
  bytes that are not JSON, are a `body_text`. The validator checks each declared body,
  also in a step whose response does not depend on it: an `envelope` names an entry of
  `envelopes`, a `body_text` is a string with a UTF-8 form, a `pad` has the form
  for its body and the field that it replaces is there, and a
  `content_length` stands instead of a body.
- **Requirements.** Each fixture lists the identifiers that it exercises in
  `requirements`: `TRZ-HTTP`, `TRZ-BIND`, and the rules of a submission in row 11 of
  "Requirement identifiers per category". An exchange lists a rule of a submission
  only if one of its responses comes from step 6 or 7 of HTTP-BINDING.md §5.4 for a
  submission: a refusal in an earlier step, or a lost response, shows no such rule.
  The validator checks this, and that each identifier is in the index. It does not
  check that the steps exercise each listed rule: that is for the review of the
  fixture.
- **Delivery, acknowledgement, resumption and query (X5–X8).** A fixture
  that fetches or acknowledges states `broker.delivery` (`now`,
  `ack_wait_seconds`, `max_deliver`, `fetch_retry_horizon_seconds`,
  `replay_horizon_seconds`, `max_clock_skew_seconds`, and optionally
  `fetch_cutoff`) and its `deliveries`: one
  row per (event, recipient), with the event label, the `recipient`
  `{principal, host_id?}` (`host_id` exactly for a host-keyed row), the event's
  one `recv_seq` (shared by all rows of the event), and optionally a row `id`
  (default: the event label), an initial `state` (`entitled` or terminal) and
  `attempt`. `fetch_cutoff` is the cutoff of HTTP-BINDING.md §8.2, an RFC 3339
  time with at most three fraction digits. It can be later than `now`, after a step
  back of the broker's clock. It is absent when the broker has no cutoff. A query fixture states the search `projection`: entries whose every
  member is checked against the field sets of HTTP-BINDING.md §8.5 (required
  identity and order members and their types, `actor_id` and `host_id` on a
  retained-envelope entry and on a local body-less entry and neither on a
  sourced one, closed `routing_target` and `attachments` objects, an attachment
  `digest` that is the `{alg, value}` object of PROTOCOL.md §11.2) and optionally
  `broker.history_floor_recv_seq`. A step may carry `at`, the broker's clock for
  that request; a step `{retention: {history_floor_recv_seq}}` raises the
  history floor. A step `{transient: <code>}` states that the broker cannot take a
  request from now on, and `{transient: null}` that it can again. A fixture never states a delivery token or a cursor **value**:
  it names one as `{{token:<name>}}` or `{{cursor:<name>}}`. The validator binds
  a name the first time a response carries it, to the attempt or the scan
  position that it computed, and refuses a held attempt under a new name or a
  new attempt under a bound name. A harness captures the opaque value under the
  same name. The validator recomputes the `fetch_id` resolution, the selection
  (held rows first, then eligible rows in `recv_seq` order, bounded by
  `max_events`), the deadlines, the deadline pass and the attempt ceiling, the
  four acknowledgement results, the readable entries, the filter, the paging and
  `history_expired`. `after.deliveries` states each row's `state` and `attempt`,
  by row `id`, after the last step. A malformed request body is a typed `request_invalid`;
  a malformed fixture structure is a reported problem, never a crash.

| Fixture | Expected |
|---------|----------|
| `http-discovery-document` | accept (the unauthenticated discovery document at `/.well-known/trenza`: base URLs, generations, the v1 limits; `Cache-Control: no-store`) |
| `http-discovery-supported-minors-2` | accept (the discovery document of a broker whose highest `schema_minor` is 2 lists `supported_minors` 0, 1 and 2; `Cache-Control: no-store`) |
| `http-discovery-supported-minors-3` | accept (the same for a broker whose highest `schema_minor` is 3: 0, 1, 2 and 3; `Cache-Control: no-store`) |
| `http-submit-stream-start-first-registration` | accept (X3: the first `stream.start` at `(1, 1)` registers the key; `200 persisted_local`) |
| `http-submit-data-event-accepted` | accept (the next data event; `200` with `origin_seq` and `broker_time`) |
| `http-submit-exact-replay-accepted` | dedup-noop (the stored outcome, `replayed: true`) |
| `http-submit-carrier-replay-after-rollback` | dedup-noop (a stored carrier with a `schema_minor` that the broker does not support: the stored outcome, `replayed: true`, and no content refusal) |
| `http-submit-lost-response-identical-retry` | dedup-noop (a lost response after the commit; the identical repeat gets the committed outcome) |
| `http-submit-lost-before-commit-retry-fresh` | accept (a lost request before the commit; the repeat is a fresh admission) |
| `http-submit-replay-with-reissued-credential` | dedup-noop (idempotency is by `event_id`, not by credential) |
| `http-submit-event-id-reuse` | reject (`409 event_id_reuse`, Phase A) |
| `http-submit-unauthenticated` | reject (`401 unauthenticated`: no header, a `Basic` credential, an unknown bearer credential) |
| `http-submit-credential-revoked` | reject (`403 credential_revoked`, the transport fence) |
| `http-submit-principal-suspended` | reject (`403 principal_suspended`: the subject's state names the refusal) |
| `http-submit-replay-after-revocation-fenced` | reject (`403 credential_revoked`: an exact replay never bypasses the fence) |
| `http-submit-principal-mismatch` | reject (`403 principal_mismatch`: the principal comes from the credential) |
| `http-submit-host-mismatch` | reject (`403 host_mismatch`) |
| `http-submit-control-event-sig-missing` | reject (`403 sig_missing`, Phase A) |
| `http-submit-stream-key-conflict-then-registry-read` | accept (`409 stream_key_conflict`, then the registry read answers the live entry) |
| `http-submit-stream-id-conflict` | reject (`409 stream_id_conflict`) |
| `http-submit-stream-unregistered` | reject (`409 stream_unregistered`) |
| `http-submit-seq-gap` | reject (`409 seq_gap`) |
| `http-submit-seq-stale` | reject (`409 seq_stale`) |
| `http-submit-epoch-stale` | reject (`409 epoch_stale`) |
| `http-submit-epoch-gap` | reject (`409 epoch_gap`) |
| `http-submit-phase-b-permanent-rejection` | accept (`422`, Phase B, a tombstone; its repeat is the stored refusal; the next position is accepted) |
| `http-submit-first-registration-phase-b-records-nothing` | reject (`422 store_label_invalid` on a first registration records nothing; the repeat is judged again) |
| `http-submit-above-inline-limit-phase-b` | reject (`422 inline_event_too_large`: above 512 KiB and below the 1 MiB ceiling, judged in Phase B) |
| `http-submit-above-transport-ceiling` | reject (`413 request_too_large`, not read, nothing recorded) |
| `http-submit-unsupported-media-type` | reject (`415 unsupported_media_type`) |
| `http-submit-unsupported-content-encoding` | reject (`415 unsupported_content_encoding`) |
| `http-submit-envelope-unparseable` | reject (`400 envelope_unparseable`: not JSON, and a JSON array) |
| `http-submit-outbox-full-transient` | retry-later (`503 outbox_full` with `Retry-After`, nothing recorded) |
| `http-submit-generation-fallback` | accept (`404` on an unserved generation, then the fallback to `v1`) |
| `http-submit-method-not-allowed` | reject (`405` with `Allow: POST`) |
| `http-registry-read-none` | accept (`200` with `state: "none"`, never `404`) |
| `http-registry-read-invalid-label` | reject (`400 store_label_invalid`) |
| `http-registry-read-fenced` | reject (`403 credential_revoked` on a read) |
| `http-submit-sig-invalid` | accept (`403 sig_invalid` for a signature over other bytes, then the valid opener is accepted) |
| `http-submit-alg-unsupported` | reject (`403 alg_unsupported`) |
| `http-submit-require-signatures` | accept (`require_signatures` on: `403 sig_missing`, then the signed event at the same position) |
| `http-submit-registered-opener-malformed-label` | accept (a registered stream's opener with a bad label is `422 store_label_invalid` in Phase B; the epoch opens with the registered label and data continues) |
| `http-submit-retire-releases-key` | reject (retirement: the read answers `none`, the freed key takes a new stream, the retired `stream_id` is `409 stream_id_conflict`) |
| `http-submit-json-domain-violation` | reject (`422 json_domain_violation` for a lone surrogate and an integer beyond 2⁵³) |
| `http-submit-json-domain-repeat-octets` | dedup-noop (a document without a `core_digest`: the same octets are the replay of the stored `422`; one more space is `409 event_id_reuse`) |
| `http-submit-json-domain-before-inline-limit` | dedup-noop (a document outside the JSON domain and above the inline limit: `422 json_domain_violation`, and the same code for the replay — `TRZ-ACC-004`) |
| `http-submit-unbindable-structure-error` | accept (a missing, mistyped or repeated binding member, one outside the JSON domain, or one without its form is `400 envelope_unparseable` and a valid higher major is `400 unsupported_schema_major`, also with a second defect in another binding member, Phase A, also when the body is above the inline limit; a refusal of these also comes before the lookup of a stored `event_id`; a corrected event with each refused `event_id` is a fresh acceptance, so neither the index nor the position holds anything) |
| `http-submit-bound-structure-error` | accept (a missing `producer_time` and a `direct` routing with no target are `422 envelope_invalid`, Phase B; each consumes its position) |
| `http-submit-carrier-minor-unsupported` | accept (`422 carrier_minor_unsupported`, Phase B; the next position is accepted) |
| `http-submit-carrier-missing-minor` | accept (a carrier without `schema_minor`, for a broker that supports carriers: `422 carrier_requires_minor`, Phase B; the next position is accepted — `TRZ-ACC-004`) |
| `http-submit-carrier-missing-minor-not-supported` | accept (the same carrier, for a broker of minor 0 or 1: `422 type_not_allowed_for_kind`; the next position is accepted) |
| `http-submit-duplicate-member-not-a-replay` | reject (a document with a repeated member is not an exact replay of the accepted event: `409 event_id_reuse`) |
| `http-fetch-delivers-entitled-rows` | accept (X5: entitled rows in `recv_seq` order, one token per attempt, the ack deadline) |
| `http-fetch-empty-consumes-fetch-id` | dedup-noop (an empty answer consumes its `fetch_id`; the repeat is the recorded empty answer) |
| `http-fetch-lost-response-replayed` | dedup-noop (a lost fetch response; the repeat of the `fetch_id` returns the same batch and tokens) |
| `http-fetch-replay-after-ack-omits-token` | dedup-noop (a replayed batch omits the token of an attempt no longer held) |
| `http-fetch-held-rows-first-same-token` | accept (a fresh fetch returns the held row first with its token, then new rows) |
| `http-fetch-max-events-bounds-batch` | accept (`max_events` bounds the batch; the rest stay `entitled`) |
| `http-fetch-endpoint-mismatch` | reject (`403 fetch_endpoint_mismatch`: a re-issued credential of the same host) |
| `http-fetch-expired-after-retry-horizon` | reject (`410 fetch_expired` past the retry horizon, never a fresh fetch) |
| `http-fetch-id-expired-on-sight` | reject (`410 fetch_expired` for a malformed, too old or future-dated `fetch_id`) |
| `http-fetch-id-before-cutoff` | reject (`410 fetch_expired` for a `fetch_id` that is inside the current replay horizon and earlier than the cutoff; no row is selected) |
| `http-fetch-host-keyed-row-other-host` | accept (a host-keyed row reaches only an endpoint on its host) |
| `http-fetch-request-invalid` | reject (`400 request_invalid`: not an object, no `fetch_id`, out-of-range members, a repeated member) |
| `http-fetch-deadline-redelivers-stale-token` | reject (the deadline ends attempt 1; attempt 2 gets a new token; the old token is `409 stale_delivery`) |
| `http-ack-processed-then-replayed` | dedup-noop (X6: `processed` advances; the repeat after a lost response is `ack_replayed`) |
| `http-ack-nak-redelivers-attempt-kept` | accept (`nak` keeps the attempt count; the repeat is `stale_delivery`; the next fetch is attempt 2) |
| `http-ack-term-terminal` | accept (`term` is terminal; the row is never selected again) |
| `http-ack-other-endpoint-stale` | reject (`409 stale_delivery`: only the endpoint that holds the attempt advances it) |
| `http-ack-exhausted-at-max-deliver` | dedup-noop (the attempt ceiling: the row is `exhausted`; an ack replays it) |
| `http-ack-no-row-stale` | reject (`409 stale_delivery` for no row of the endpoint; `400 request_invalid` for an unknown outcome) |
| `http-fetch-outbox-full-transient` | retry-later (`503 outbox_full` with `Retry-After`; nothing recorded) |
| `http-fetch-transient-then-same-fetch-id` | accept (a `503` leaves the `fetch_id` unused; the identical fetch is then a fresh one) |
| `http-fetch-transient-then-expired-fetch-id` | reject (after a `503`, a repeat past the replay horizon is `410 fetch_expired`; no row is selected) |
| `http-fetch-fenced-and-unauthenticated` | reject (`401 unauthenticated`, `403 credential_revoked`; no phase, nothing written) |
| `http-fetch-method-not-allowed` | reject (`405` with `Allow: POST`) |
| `http-fetch-final-attempt-held` | dedup-noop (the attempt ceiling limits new attempts only: the last attempt stays held and replayable, a `processed` ack advances it, a `nak` or its deadline ends in `exhausted`) |
| `http-fetch-broadcast-recipients-independent` | reject (one group event, a row per recipient: independent tokens and states; one recipient's token is `409 stale_delivery` for the other) |
| `http-query-readable-entries-paged` | accept (X8: readable entries only, paged in `recv_seq` order, `more` and an opaque cursor that resumes the scan) |
| `http-query-filter-body-less` | accept (an envelope-only filter never matches a body-less entry; an identity filter does) |
| `http-query-attachment-metadata` | accept (attachment metadata as the envelope carries it, `digest` as `{alg, value}`; a sourced body-less entry with no actor or host) |
| `http-query-history-expired` | gap-detected (`410 history_expired` with the missing range) |
| `http-query-cursor-overtaken-by-retention` | accept (X7: the inbound cursor falls below the floor, `history_expired`, then resumption from the floor) |
| `http-query-request-invalid` | reject (`400 request_invalid`: an unknown filter member, filter with cursor, a limit above 1000, a forged cursor) |

#### The `http-enrollment` shape (HTTP-BINDING.md §9)

The carriage of the enrollment channel (X9–X10). Every fixture is
`"category": "http-binding"`, `"shape": "http-enrollment"`. It names one
committed `enrollment-transcript` fixture (§9) in `transcript`. That transcript
stays the single source of truth for the message content, the signatures and
the verdict; the carriage fixture states only what HTTP adds. A harness replays
it by sending each transcript message as the body of its request.

- **State.** `broker.generations` (the enrollment generations the broker
  serves: `v1`, and `v1.1` where served) and `credentials`: the pre-enrollment
  credentials by label, each `{kind: runtime | enrollment-secret, state: valid |
  invalid}`. A fixture carries no credential value; a request names a label as
  `Authorization: <scheme> {{credential:<label>}}`.
- **Steps.** Each step has a `request` (`conn`, `method`, `path`, `headers`,
  `message` — the name of the transcript message it carries — and optionally a
  raw `body_text` that is not a valid message, or a `content_length` above the
  transport ceiling for a body that is never read) and either the `response`
  (`status`, `headers`, and the answer's `message` name or the error `body`) or
  `lost`: `connection-closed` (no response, the connection is gone) or
  `undefined-response` (a response the binding does not define, on a connection
  that stays open).
- **Recomputation.** The validator validates the transcript first. It then
  requires every channel message of the transcript to be carried exactly once,
  in order, on its own connection, and recomputes every response: the check
  order of HTTP-BINDING.md §9.6 (path and method, the off-host preflight of the
  connection, the pre-enrollment credential of the trace, the media type, the
  parse), the path table of §9.2 (the generation of a re-issuance, and the v1.1
  probe of a transcript that falls back), the status table of §9.5 and the
  headers of §9.3, with the size taken in UTF-8 bytes of the decoded body. A
  refusal before the message is read consumes no message,
  so the client sends it again. The transcript's own refusal is the answer to
  its last unanswered message; every other unanswered message must be `lost`.
  A connection that lost a response with `connection-closed`, or lost the
  answer to an `EnrollProof`, carries no later request (§9.7). The validator
  also tracks what the client received: after a lost `EnrollHelloResult` the
  client sends nothing else on that connection, and no message answers a
  `nonce_b` whose challenge was lost.

| Fixture | Expected |
|---------|----------|
| `http-enroll-loopback-token-enrollment` | accept (the loopback trace: `request` and `proof` on one connection, the runtime credential, `200` with the transcript's messages) |
| `http-enroll-transient-refusal-then-identical-proof` | accept (`503 temporarily_unavailable` on a proof consumes nothing; the identical proof on the same connection is answered with the result) |
| `http-enroll-offhost-preflight` | accept (the off-host trace: a secret-free `hello`, then the enrollment secret on the same connection) |
| `http-enroll-offhost-unpreflighted-connection-rejected` | reject (`403 session_mismatch` for a request on a connection with no completed preflight, before the credential is examined) |
| `http-enroll-proof-on-other-connection-rejected` | reject (`403 session_mismatch`: a proof on another connection than its challenge) |
| `http-enroll-pending-approval-then-committed` | accept (`EnrollPending` on `proof`; every state answer of a poll is `200`) |
| `http-enroll-unauthenticated` | accept (`401 unauthenticated` for no credential, a `Basic` credential, an unknown one, an invalid one and an enrollment secret on loopback; then the enrollment completes) |
| `http-enroll-carriage-refusals` | accept (`405` with `Allow: POST`, `404` for `/enroll/v1.1/request`, `415`, `413 request_too_large` above the 1 MiB ceiling, `400 message_malformed` for a body that is not JSON; then the enrollment completes) |
| `http-enroll-message-malformed-rejected` | reject (`400 message_malformed`: a padded nonce) |
| `http-enroll-challenge-expired-rejected` | reject (`410 challenge_expired`) |
| `http-enroll-token-consumed-rejected` | reject (`403 token_consumed`) |
| `http-enroll-additional-host` | accept (`/enroll/v1/host`, then `proof`) |
| `http-recover-lost-result-new-connection` | accept (a committed proof whose response is lost with the connection; a fresh preflight and a status exchange on a new connection return the stored result) |
| `http-recover-lost-status-response` | accept (a lost status response; a new status exchange with a fresh nonce on the open connection) |
| `http-recover-replayed-proof-after-restart-rejected` | reject (`403 session_mismatch`: the spent proof re-sent on a new connection is not a recovery) |
| `http-reissue-lost-result-identical-retry` | accept (a lost `CredentialResult`; the identical proof on the same open connection returns the stored result) |
| `http-reissue-replay-after-connection-loss-rejected` | reject (`403 session_mismatch`: the identical proof on a new connection) |
| `http-reissue-v11-falls-back-on-v10-broker` | accept (`404` on `/enroll/v1.1/credential_request`, then the v1 exchange) |
| `http-reissue-v11-extended-result` | accept (the re-issuance on the `/enroll/v1.1` paths) |
| `http-reissue-v11-refusal-is-final` | reject (`403 principal_suspended` on a v1.1 path; no fallback) |

### 12. Standalone events (PROTOCOL.md §4.8; [`event-schemas.md`](event-schemas.md) "Type names and the event-format layer" and Standalone family)

The event-format layer without a broker: what a standalone writer may write,
what a standalone reader establishes for one event and for the events it holds,
and what a broker answers to a `standalone.event` carrier. Every fixture of this
category is generated from the committed seeds by
[`tools/signature_vectors.py`](../tools/signature_vectors.py) (`generate`), so
each signature is real and reproducible. `make check-signatures` refuses a
committed fixture that differs from the generator and re-checks every stated
signature result with the `cryptography` library.
[`tools/validate_fixtures.py`](../tools/validate_fixtures.py) recomputes every
stated outcome with the stdlib verifier of `tools/key_profiles.py`. No outcome
and no signature result is taken from the fixture. The category has six
shapes.

**`"shape": "standalone-event"`** — one event, judged by a reader. The event is
`input`, or `input_text` when it repeats a member name. `pinned_keys`, when
present, maps a ULID `actor.id` to the `KeyRecord` that the reader holds for it
from elsewhere. `outcome` states these results, and the validator recomputes
each one:

| Member | Meaning |
|--------|---------|
| `standalone_rules` | `pass` or `fail`: the standalone rules (`TRZ-ENV-032`). A writer writes only an event that passes them. |
| `full_event_rules` | `pass` or `fail`: §4.3 and every rule of the catalog that a reader evaluates from the event alone. |
| `well_formed` | Level (a): `true` when either rule set passes (`TRZ-ENV-033`). |
| `read_as` | `standalone` when the standalone rules pass, `full-event` when only the full-event rules pass (`TRZ-ENV-034`), `null` when neither passes. |
| `signature` | Level (b) (`TRZ-ENV-054`, `TRZ-ENV-055`): `valid`, `invalid`, `unverifiable` (a ULID actor without a held key) or `unsigned`; `null` for an event that is not well-formed. A key-form `actor.id` is verified with its embedded key. |
| `type_class` | `format`, `exchange-only`, `application`, `unknown-protocol`, `retired` or `invalid`. |
| `carriage` | The answer of a broker to the event carried in a reference carrier (PROTOCOL.md Appendix B.2's envelope): `accept`, or the code of the first failing row of the carrier Phase B table. |
| `effective` | Optional. What a reader assumes for omitted members: `schema_minor`, `actor_kind`, `position` (`[stream_id, stream_epoch, producer_seq]` or `null`), `content_type`, `priority` and `body`. |

`expected` is level (a): `accept` for a well-formed event and `reject`
otherwise. An invalid signature is a result of level (b) and does not change
`expected`: the format reports it, and an application or a reader MAY refuse
it as its own policy (`TRZ-ENV-037`). A present `sig` is checked at level (a)
without any key: the closed container `{alg, key_id, value}`, a v1 `alg`, a
content-derived `key_id`, and a `value` in the algorithm's 64-byte form with
in-range scalars (§17.2.4). A value outside that profile makes the event
malformed. A value inside the profile that does not verify is a level (b)
`invalid`. `violates` lists the requirement
identifiers that the standalone rules find broken. The validator requires the
list to equal its own, so a fixture cannot claim a rule that it does not break
or hide a second defect.

**`"shape": "standalone-stream"`** — the events a reader holds, in storage
order, under `events`. The fixture states its bytes only as `events`, never as
`input`, `input_text` or `inputs`, so the request sends the JCS bytes of each
member of `events`. Each member, and `anchors` and `pinned_keys` when present,
lies in the closed JSON domain (`TRZ-FAM-017`), so the JCS bytes that the
request carries are the bytes that the validator judges. Every event passes the standalone rules. The fixture
states the result of each claimed minor (procedure `read` states which one the
harness compares). `expected` and `outcome` are the result of a claim of
minor 2. `outcome` states level (c), recomputed: `order` (per `stream_id`, the event ids ordered by
`(stream_epoch, producer_seq)` only, `TRZ-ENV-051`, `TRZ-ENV-053`; a position
that holds more than one signed core stays unresolved, as the sorted array of
its event ids, because the storage order never picks a winner and resolving the
conflict is the application's choice, `TRZ-ENV-059`), `gaps` (per
`(stream_id, stream_epoch)`, every position missing between the lowest and the
highest position held, `TRZ-ENV-056`, `TRZ-ENV-058`) and `conflicts` (two
signed cores at one position, two signed cores under one `event_id`, two
`actor.id` values in one stream, `TRZ-ENV-057`). The same signed core held
twice is one event, not a conflict. `expected` is `conflict-detected` when a
conflict exists, `gap-detected` when only a gap exists, and `accept` otherwise.
A gap states its positions as `missing`. The validator computes gaps from
adjacent held positions, so its cost follows the number of events held, not the
position values. When one stream epoch misses more positions than both 10,000
and the longest declared `missing` list, the validator states that gap as
`missing_count` and inclusive `missing_ranges`, and the fixture fails with a
mismatch.

`report` is the result of a claim of minor 3: the check report of minor 3 of
procedure `read`, recomputed from the events, the optional `anchors` (the
configured anchors of the request) and the optional `pinned_keys` (the keys
that the reader holds). It states each copy with its own signature result
(`TRZ-ENV-067`) and its core identifier; each canonical event with its
signature state (`TRZ-ENV-068`), its copies and its disposition
(`TRZ-ENV-105`); per stream the authority, the step, the first author, the
member test, the order, the gaps, the local findings, the duplicates, the
successions, the forks and the candidates (`TRZ-ENV-079`–`TRZ-ENV-102`,
`TRZ-ENV-104`–`TRZ-ENV-120`); and the `event_id` entries
(`TRZ-ENV-093`–`TRZ-ENV-096`). The validator walks each stream with the step
at one position of PROTOCOL.md §4.8 "Key succession", so it recomputes the
effective author of each position, the admissible events, the next states,
the successions and the forks. The same events can give different results at
the two minors. Example: `standalone-stream-key-changed-at-resume` is a
conflict at minor 2, and at minor 3 its members are 1–7 and B's four events
are `foreign`, with no gap. Example: in `standalone-stream-succession-example`,
a reader of minor 2 reads the two `key.succession` events as an unknown
protocol type and preserves them (`TRZ-FAM-004`), and it reports a conflict,
because the stream has two `actor.id` values; a reader of minor 3 reports
members 1–4 and the author A, then B. The validator also recomputes the report for the
reverse storage order and requires the same result apart from the request
indexes (`TRZ-ENV-080`, `TRZ-ENV-119`). A fixture whose id ends in `-reversed` holds the
events of the fixture without that suffix in the reverse storage order, and
states the same results.

The expected results of a `standalone-stream` fixture with a `key.succession`
event come from the worked cases of PROTOCOL.md §4.8 and
Appendix B.4, not from the validator.
[`tools/signature_vectors.py`](../tools/signature_vectors.py) states them by
hand for each fixture: the authority, the first author, the disposition of
each event, the successions with the author and the commitment after each, the
forks with their branches and members, the gaps, the local findings, the
`event_id` entries and the result of minor 2. The generator writes no fixture
whose recomputed results differ from these. The validator then recomputes the
whole `report` of each committed fixture, so a changed author, disposition or
branch fails validation even when `expected` stays the same.

Every signature in a `standalone-stream` fixture uses `ed25519`, which every
verifier supports (§17.2.4), except in
`standalone-stream-succession-example-unrelated-recovery-es256` and its
`-reversed` fixture. These two hold the event of X exactly as PROTOCOL.md Appendix B.4 prints
it, with an `es256` signature. Their expected result needs an `es256`
verification, so the harness runs them only for a reader claim whose
`algorithms` include `es256` (procedure `read`, "The effective selection of a
reader claim"). Such a reader passes the pinned report of minor 3: the copy of
X is `valid`, and X's recovery is `refused-succession`.
`standalone-stream-succession-example-unrelated-recovery` and its `-reversed`
fixture show the same case with an `ed25519` key for X. They are the control
that every reader runs.

`writer_result`, when present, is the **writer result** of the fixture's
events: the result of the writer rules of PROTOCOL.md §4.8 ("Worked cases
(writer)") when the events are written one after the other, in the order of
`events`. Each write is judged against the events written before it, and
the succession facts and signature states that it uses (an admissible
recovery, its successor, the replaced author, the incoming state of a
position, the signature state of each core) come from the reader walk of the
events written up to and including it: a later write, a later copy included,
never changes the finding of an earlier one. The authority of the stream in
that walk (its first author, member test, checkpoint and commitment) comes
from the events written before the write, when they judge the stream: the
write under test cannot change the author that the writer already knows, for
example by adding a candidate. The
value is `"conformant"`, or one entry `{"write", "breaks"}` for each write
that breaks a rule: `write` is the index of the event in `events`, and
`breaks` is the sorted list of the broken requirements. The validator
recomputes it from these rules:

- A write at a position that an earlier event with a different canonical core
  uses breaks `TRZ-ENV-073` (the position part) and `TRZ-ENV-051`
  (`TRZ-ENV-077`). Two writes are exempt (`TRZ-ENV-123`, `TRZ-ENV-129`): an
  admissible recovery at a used position, and an event of the successor of an
  admissible recovery at p, at a later position in the epoch of p that only
  events of the replaced author use.
- A write with the `event_id` of an earlier event with a different canonical
  core breaks `TRZ-ENV-073` (the identifier part). When the write is the
  recovery or a later event of the successor, it also breaks `TRZ-ENV-124`.
- After an admissible recovery at p is written, a later write of its
  successor in the epoch of p breaks `TRZ-ENV-129` when its position is not
  the next position after the successor's last write there, counted from p.
  A write at a position before p breaks it too. The exemption from the
  position part above covers only positions after p.
- A write whose actor is not the author of its position in that walk (the
  effective author at a recovery position) breaks `TRZ-ENV-128`. When the
  actor is no author of the walk yet, a new key without an admissible
  succession, it also breaks `TRZ-ENV-127`. A position after a fork or before
  a checkpoint has no author, and these rules do not judge it.
- A `key.succession` with a `valid` signature, at a position where an earlier
  `key.succession` with a `valid` signature by the same key exists, breaks
  `TRZ-ENV-122`.
- A commitment by the author at a position whose incoming state has a
  commitment in force breaks `TRZ-ENV-121`.

A copy of an earlier canonical core is not a new write (`TRZ-ENV-077`). A
copy that first gives its core a `valid` signature signs it at that index:
the rules of `TRZ-ENV-121` and `TRZ-ENV-122` are judged there, and the
findings of earlier writes stay. A copy of a core that is already `valid`
adds no finding. The
admissible recoveries and the incoming states are those of the reader walk
whose results the stream states. No procedure sends `writer_result`: a writer
claim is judged on the bytes that `write` returns, one event at a time
(procedure `write`). The member records the writer result of a scenario apart
from the reader result of the same events, which is `report`. A `-reversed`
fixture states no `writer_result`, because the reverse order is another
order of writes.

**`"shape": "standalone-check"`** — a check case of "Writer verdicts" below:
fixed bytes under `input` (never `input_text`, `inputs` or `events`, so the
request sends the JCS bytes of `input`; `input`, `writer_context` and
`pinned_keys` lie in the closed JSON domain, `TRZ-FAM-017`), the `writer_context` that the check request gives,
and optional `pinned_keys`. `report` is the check report of minor 3 of
procedure `read` for the one event, with its writer verdicts, recomputed.
`expected` is level (a). A check case applies to a claim of minor 3 only, and
no `writer` row selects it, so it is never sent to `write`. In every check
case, `outside_format` is `not-evaluated`, reason `outside_format`.

In the table below, a `standalone-stream` row states the result of a claim of
minor 2 (`expected`) and the main results of a claim of minor 3 (`report`):
the authority and step of each stream, the top-level dispositions, the local
findings and the `event_id` entries. For a fixture with a `key.succession`
event, the row also states the member successions, the forks and the
`writer_result`. A, B, C, D or X names the actor of the fixture's
description.

**`"shape": "standalone-carried"`** — carriers that a reader holds, under
`events`, in storage order. Each member of `events` is a `standalone.event`
carrier that passes the full-event rules and that a broker of the carrier's
minor accepts (the carrier Phase B table finds no failing row). The fixture
states its bytes only as `events`, and it states no `anchors`, `pinned_keys`
or `writer_context`. `expected` is `accept`. The same carriers give the result
of both claimed minors, and the validator recomputes both:

- `outcome` is the check report of minor 2 without `key_records`: `events`,
  `order`, `gaps`, `conflicts` and `carried`, under the reader rules of
  minor 2. In `carried`, the reader
  deduplicates the inner events by the inner `event_id` (`TRZ-FAM-220`). The
  rules of `TRZ-ENV-064`–`TRZ-ENV-077` do not apply to a claim of minor 2
  (`TRZ-ENV-064`), so this result is the compatibility control.
- `report` is the check report of minor 3 without `key_records`: `events`,
  `cores`, `streams`, `id_collisions` and `carried`. In `carried`, the reader
  identifies each inner event by its canonical core (`TRZ-ENV-066`).

The carriers take part in the other members as themselves, as procedure
`read` states, and the harness compares every stated member.

Procedure `read` defines the member `carried`. The two fixtures are the
worked cases of PROTOCOL.md §4.8 "Event identity, re-emission and
duplicates". In `standalone-carried-same-inner-core-twice`, two carriers hold
the same inner core: one inner event with two copies at minor 3, and one inner
event with no conflict at minor 2. In
`standalone-carried-two-inner-cores-one-event-id`, two carriers hold two
inner cores with one inner `event_id`: two inner events with one copy each at
minor 3, and one inner event with a conflict at minor 2. A report of minor 3
that groups the second case by the inner `event_id` has one entry, so it
fails the fixture.

**`"shape": "standalone-retention"`** — events that a storing reader keeps.
`events` holds distinct events that pass the standalone rules of minor 2, and
at least one of them has a protocol type that the catalog of minor 2 does not
hold. `outcome` is the check report of minor 2 that call 1 of procedure
`store` writes, under the reader rules of minor 2, without `key_records`: `events`, `order`, `gaps`, `conflicts`
and `carried`. The fixture has no other member than `id`, `category`,
`shape`, `expected` (`accept`), `description`, `events` and `outcome`. Procedure `store` runs it only for a
reader claim of minor 2 with `retains: true` (`TRZ-CNF-016`) and states the
pass condition: the reader reads the events, retains them, and later returns
each event with the same JCS bytes, `sig` included. `standalone-retention-key-succession-minor-2` holds the four signed
events of the example of PROTOCOL.md Appendix B.4. A reader of minor 2 reads its two
`key.succession` events as an unknown protocol type and preserves them
(`TRZ-FAM-004`, `TRZ-VER-002`).

**`"shape": "standalone-carriage"`** — one carrier, judged by a broker.
`broker_supported_algs` (default `ed25519` and `es256`) is the set of
algorithms that the broker verifies. The carrier's own `schema_minor` names
the **carrier minor**: the fixture states the answer of a broker that supports
that minor. Row 5 applies the standalone rules of the catalog of the carrier
minor, never the inner event's `schema_minor` and never the minors that the
broker advertises (`TRZ-FAM-247`). So a carrier at `schema_minor` 3 checks the
payload schema of an inner `key.succession`, and a carrier at `schema_minor` 2
does not. The carrier passes every rule outside the carrier Phase B table. The validator recomputes
the first failing row (`TRZ-FAM-222`): `expected` is `accept`, or `reject` with
that row's code as `reject_reason`. `outcome.inner_signature` is the level (b)
result of the payload judged alone by a reader of minor 3, whatever the
carrier minor: the reader's catalog follows the reader's claim (`TRZ-CNF-011`),
and the carried and standalone forms give one result (`TRZ-ENV-039`). Only
broker row 5 uses the carrier minor. So for the same inner bytes both carrier
minors state the same `inner_signature`; for an inner `key.succession` whose
payload schema is broken, it is `null` at both carrier minors, while the
broker answers `accept` at carrier minor 2. `standalone_form`, when present, names the
`standalone-event` fixture whose event is the payload verbatim (the complete
object with any annotations and `sig`, compared as JCS bytes), and the result
is the same in both forms (`TRZ-ENV-039`). `carrier_key`, when present, is the
carrier's own `KeyRecord`: `outcome.carrier_signature` is the result of the
carrier's `sig` over the carrier's core, which never stands for the inner
author (`TRZ-ENV-040`).

The writer obligations that no single event shows (`TRZ-ENV-036`,
`TRZ-ENV-045`, `TRZ-ENV-047`, `TRZ-ENV-048`, `TRZ-ENV-050`, `TRZ-ENV-052`), the
boundaries (`TRZ-ENV-059`–`TRZ-ENV-063`) and the application rules for type
versions (`TRZ-FAM-183`–`TRZ-FAM-186`, `TRZ-FAM-190`, `TRZ-FAM-191`)
have no fixture in this category.

**Ordering of a carrier's refusals.** A carrier with no body is refused with
`carrier_payload_invalid`: the payload rule (`TRZ-FAM-214`) replaces the body
rule of `TRZ-FAM-005` for a carrier, so the generic body check names no second
code. A carrier at `schema_minor` 1 with no body is refused with
`carrier_requires_minor`, because row 1 precedes row 2. Each carriage fixture
has exactly one defect, except the compound rows of the carriage table
of [`event-schemas.md`](event-schemas.md) (`TRZ-FAM-247`): an inner
`key.succession` with a broken payload schema and an invalid signature, or a
broken payload schema and an `alg` that the broker does not support. These
fixtures check the exact first refusal. In a carrier at `schema_minor` 3 it is
`inner_event_malformed` (row 5, before row 6 or row 7). In a carrier at
`schema_minor` 2 row 5 passes, and it is the code of row 6 or row 7.

**The carriage table (`TRZ-FAM-247`).** The fixtures
`standalone-carriage-key-succession-<case>-minor-2` and
`standalone-carriage-key-succession-<case>-minor-3` carry the same inner
bytes in a carrier at `schema_minor` 2 and at `schema_minor` 3. The answer
changes only where the payload schema is broken. Worked pair:
`standalone-carriage-key-succession-payload-broken-minor-2` and
`-minor-3` carry the same signed inner bytes, with a broken payload, a valid
signature and no inner `schema_minor`: the answer is `accept` in the carrier
at minor 2 and `inner_event_malformed` (row 5) in the carrier at minor 3. Two
more fixtures give the inner event its own `schema_minor`, 3 in a carrier at
minor 2 and 2 in a carrier at minor 3: the answer follows the carrier minor.
The unsigned, ULID-actor and positionless inner events are separate
fixtures, and each is `accept` in both columns.

| Fixture | Expected |
|---------|----------|
| `standalone-minimal-five-members-valid` | accept (the five members only; an application type, so the body is empty; the effective defaults) |
| `standalone-example-1-key-form-signed-valid` | accept (PROTOCOL.md Appendix B.1; signature `valid` with the key of the key-form `actor.id`) |
| `standalone-example-3-unknown-application-type-valid` | accept (PROTOCOL.md Appendix B.3; an application type the reader does not know; signature `valid`; position epoch 1, sequence 7) |
| `standalone-es256-key-form-signed-valid` | accept (a `key:es256:` id; signature `valid`; a reader runs it only when its claim's `algorithms` include `es256`) |
| `standalone-key-form-alg-mismatch-rejected` | reject (`TRZ-ENV-042`: `sig.alg` is not the id's `alg`) |
| `standalone-key-form-key-id-mismatch-rejected` | reject (`TRZ-ENV-042`: `sig.key_id` names another key) |
| `standalone-key-form-signature-invalid` | accept (well-formed; signature `invalid`; carriage `inner_sig_invalid`) |
| `standalone-key-form-unsigned` | accept (signature `unsigned`, `TRZ-ENV-055`) |
| `standalone-ulid-actor-signature-unverifiable` | accept (a ULID actor and no held key: signature `unverifiable`) |
| `standalone-ulid-actor-signature-pinned-valid` | accept (the same event with a held key: signature `valid`) |
| `standalone-defaults-position-and-partial-context` | accept (`producer_seq` 1 opens a standalone stream; a partial agent `context`) |
| `standalone-missing-actor-id-rejected` | reject (`TRZ-ENV-022`) |
| `standalone-stream-id-without-producer-seq-rejected` | reject (`TRZ-ENV-024`) |
| `standalone-stream-epoch-without-position-rejected` | reject (`TRZ-ENV-025`) |
| `standalone-context-without-actor-kind-rejected` | reject (`TRZ-ENV-028`) |
| `standalone-context-bridge-only-member-rejected` | reject (`TRZ-ENV-028`) |
| `standalone-context-empty-label-rejected` | reject (`TRZ-ENV-028`: a present `harness` is a non-empty string) |
| `standalone-payload-and-attachment-rejected` | reject (`TRZ-ENV-030`) |
| `standalone-broker-annotation-rejected` | reject (`TRZ-ENV-031`; carriage `inner_event_annotated`) |
| `standalone-actor-id-not-ulid-nor-key-form-rejected` | reject (`TRZ-ENV-041`) |
| `standalone-application-type-invalid-rejected` | reject (`TRZ-FAM-181`, `application_type_invalid`) |
| `standalone-exchange-only-type-rejected` | reject (`TRZ-FAM-194`, `exchange_only_type`; carriage `inner_event_exchange_only`) |
| `standalone-duplicate-member-rejected` | reject (`TRZ-FAM-017`, `json_domain_violation`) |
| `standalone-type-not-allowed-for-claimed-kind-rejected` | reject (`TRZ-ENV-023`) |
| `standalone-format-type-payload-schema-rejected` | reject (`TRZ-FAM-196`) |
| `standalone-format-type-payload-member-type-rejected` | reject (`TRZ-FAM-196`: `status.text` is a string) |
| `standalone-runtime-revision-id-not-ulid-rejected` | reject (`TRZ-FAM-196`: `revision_id` is a ULID) |
| `standalone-correlation-id-not-string-rejected` | reject (`TRZ-ENV-029`) |
| `standalone-ext-not-object-rejected` | reject (`TRZ-ENV-029`) |
| `standalone-ext-any-key-valid` | accept (an `ext` key that is not a namespace is not refused, `TRZ-FAM-192`) |
| `standalone-versioned-application-type-valid` | accept (the type `com.example:sensor.v2` has a version suffix in the writer form, `TRZ-FAM-236`, `TRZ-FAM-237`; a reader accepts it, `TRZ-FAM-239`; the `writer` row selects it) |
| `standalone-format-type-empty-body-rejected` | reject (`TRZ-FAM-196`: a `message` requires a body) |
| `standalone-reader-full-external-fact` | accept (read as a full event: an exchange-only type and the bridge-only `context` members; refused for writing and as an inner event) |
| `standalone-reader-full-ack` | accept (read as a full event; refused for writing and as an inner event) |
| `standalone-reader-full-event-from-broker-log` | accept (read as a full event; the annotations are ignored and the producer signature is `valid` with the held key, `TRZ-ENV-035`) |
| `standalone-reader-full-message-passes-both` | accept (a full message without annotations passes both rule sets) |
| `standalone-stream-ordered-no-gap` | minor 2: accept; minor 3: unauthenticated (step 4); 4 `member`; no `event_id` entry |
| `standalone-stream-gap-detected` | minor 2: gap-detected; minor 3: unauthenticated (step 4); 3 `member`; no `event_id` entry |
| `standalone-stream-partial-hold-no-gap` | minor 2: accept; minor 3: provisional (step 6); 3 `member`; no `event_id` entry |
| `standalone-stream-position-conflict` | minor 2: conflict-detected; minor 3: unauthenticated (step 4); 3 `member`; 1 local finding (conflict-of-claims); no `event_id` entry |
| `standalone-stream-event-id-conflict` | minor 2: conflict-detected; minor 3: no stream; one `event_id` entry, 2 cores, attributed to no actor |
| `standalone-stream-actor-conflict` | minor 2: conflict-detected; minor 3: unauthenticated (step 4); 1 `member`, 1 `unattested`; no `event_id` entry |
| `standalone-stream-duplicate-is-not-conflict` | minor 2: accept; minor 3: unauthenticated (step 4); 2 `member`; no `event_id` entry |
| `standalone-stream-forged-line`, `standalone-stream-forged-line-reversed` | minor 2: conflict-detected; minor 3: authenticated (step 2); 1 `invalid`, 11 `member`; no `event_id` entry |
| `standalone-stream-unrelated-signer-at-held-position` | minor 2: conflict-detected; minor 3: authenticated (step 2); 1 `foreign`, 11 `member`; no `event_id` entry |
| `standalone-stream-unrelated-signer-reuses-event-id` | minor 2: conflict-detected; minor 3: authenticated (step 2); 1 `foreign`, 11 `member`; one `event_id` entry, 2 cores, attributed to no actor |
| `standalone-stream-unrelated-signer-at-distant-position` | minor 2: conflict-detected; minor 3: authenticated (step 2); 1 `foreign`, 11 `member`; no `event_id` entry |
| `standalone-stream-same-author-equivocation` | minor 2: conflict-detected; minor 3: authenticated (step 2); 12 `member`; 1 local finding (equivocation); no `event_id` entry |
| `standalone-stream-unsigned-forged-line` | minor 2: conflict-detected; minor 3: authenticated (step 2); 11 `member`, 1 `unattested`; one `event_id` entry, 2 cores, attributed to no actor |
| `standalone-stream-no-anchor-contested` | minor 2: conflict-detected; minor 3: contested (step 6); 8 `contested`; no `event_id` entry |
| `standalone-stream-no-anchor-with-anchor` | minor 2: conflict-detected; minor 3: authenticated (step 1); 1 `foreign`, 7 `member`; no `event_id` entry |
| `standalone-stream-key-changed-at-resume` | minor 2: conflict-detected; minor 3: authenticated (step 2); 4 `foreign`, 7 `member`; no `event_id` entry |
| `standalone-stream-forged-opening` | minor 2: accept; minor 3: provisional (step 6); 1 `invalid`, 10 `member`; no `event_id` entry |
| `standalone-stream-unsigned-stream` | minor 2: accept; minor 3: unauthenticated (step 4); 11 `member`; no `event_id` entry |
| `standalone-stream-unauthenticated-two-cores-at-position` | minor 2: conflict-detected; minor 3: unauthenticated (step 4); 12 `member`; 1 local finding (conflict-of-claims); no `event_id` entry |
| `standalone-stream-provisional-two-cores-at-position` | minor 2: conflict-detected; minor 3: provisional (step 6); 1 `invalid`, 11 `member`; 1 local finding (equivocation); no `event_id` entry |
| `standalone-stream-provisional-unauthenticated-two-cores-at-position` | minor 2: conflict-detected; minor 3: provisional (step 6); 11 `member`; 1 local finding (conflict-of-claims); no `event_id` entry |
| `standalone-stream-unsigned-and-invalid-opening-copies`, `standalone-stream-unsigned-and-invalid-opening-copies-reversed` | minor 2: accept; minor 3: unauthenticated (step 4); 1 `member`; no `event_id` entry |
| `standalone-stream-retained-tail-opening-kept` | minor 2: conflict-detected; minor 3: authenticated (step 2); 101 `foreign`, 1 `member`; no `event_id` entry |
| `standalone-stream-retained-tail-invalid-opening` | minor 2: gap-detected; minor 3: provisional (step 6); 1 `invalid`, 101 `member`; no `event_id` entry |
| `standalone-stream-retained-tail-of-the-author` | minor 2: gap-detected; minor 3: authenticated (step 2); 102 `member`; no `event_id` entry |
| `standalone-stream-checkpoint-other-actors` | minor 2: conflict-detected; minor 3: authenticated (step 1); 1 `before-anchor`, 1 `foreign`, 7 `member`, 1 `unattested`; no `event_id` entry |
| `standalone-stream-retained-tail-opening-anchor` | minor 2: conflict-detected; minor 3: authenticated (step 1); 1 `foreign`, 101 `member`; no `event_id` entry |
| `standalone-stream-retained-tail-no-anchor` | minor 2: conflict-detected; minor 3: contested (step 6); 102 `contested`; no `event_id` entry |
| `standalone-stream-retained-tail-checkpoint` | minor 2: accept; minor 3: authenticated (step 1); 101 `member`; no `event_id` entry |
| `standalone-stream-checkpoint-inside-held-stream` | minor 2: conflict-detected; minor 3: authenticated (step 1); 4 `before-anchor`, 1 `invalid`, 7 `member`; no `event_id` entry |
| `standalone-stream-two-valid-openings`, `standalone-stream-two-valid-openings-reversed` | minor 2: conflict-detected; minor 3: contested (step 3); 2 `contested`; no `event_id` entry |
| `standalone-stream-mixed-openings`, `standalone-stream-mixed-openings-reversed` | minor 2: conflict-detected; minor 3: contested (step 3); 3 `contested`, 1 `invalid`; no `event_id` entry |
| `standalone-stream-unsigned-openings-two-actors`, `standalone-stream-unsigned-openings-two-actors-reversed` | minor 2: conflict-detected; minor 3: contested (step 5); 6 `contested`; no `event_id` entry |
| `standalone-stream-contested-equivocation`, `standalone-stream-contested-equivocation-reversed` | minor 2: conflict-detected; minor 3: contested (step 3); 4 `contested`; 1 local finding (equivocation); one `event_id` entry, 2 cores, attributed to A |
| `standalone-stream-contested-equivocation-third-core`, `standalone-stream-contested-equivocation-third-core-reversed` | minor 2: conflict-detected; minor 3: contested (step 3); 5 `contested`; 1 local finding (equivocation); one `event_id` entry, 3 cores, attributed to A |
| `standalone-stream-contested-equivocation-invalid-core`, `standalone-stream-contested-equivocation-invalid-core-reversed` | minor 2: conflict-detected; minor 3: contested (step 3); 4 `contested`, 1 `invalid`; 1 local finding (equivocation); one `event_id` entry, 2 cores, attributed to A |
| `standalone-stream-uncontested-equivocation-one-event-id`, `standalone-stream-uncontested-equivocation-one-event-id-reversed` | minor 2: conflict-detected; minor 3: authenticated (step 2); 3 `member`; 1 local finding (equivocation); no `event_id` entry |
| `standalone-stream-one-event-id-three-cores` | minor 2: conflict-detected; minor 3: authenticated (step 2); authenticated (step 2); authenticated (step 2); 3 `member`; one `event_id` entry, 3 cores, attributed to A |
| `standalone-stream-event-id-reused-across-streams` | minor 2: conflict-detected; minor 3: authenticated (step 2); authenticated (step 2); 2 `member`; one `event_id` entry, 2 cores, attributed to A |
| `standalone-stream-positionless-id-collision` | minor 2: conflict-detected; minor 3: no stream; one `event_id` entry, 2 cores, attributed to no actor |
| `standalone-stream-killed-before-and-after-repair` | minor 2: accept; minor 3: authenticated (step 2); 11 `member`; no `event_id` entry |
| `standalone-stream-rewritten-from-trail` | minor 2: conflict-detected; minor 3: authenticated (step 2); 22 `member`; 22 local findings (equivocation); no `event_id` entry |
| `standalone-stream-valid-and-invalid-copies-duplicate` | minor 2: accept; minor 3: authenticated (step 2); 2 `member`; no `event_id` entry |
| `standalone-stream-succession-checkpoint-at-recovery` | minor 2: accept; minor 3: authenticated (step 1); 2 `member`; successions: recovery at 3 gives (B, none); no fork; no `event_id` entry |
| `standalone-stream-succession-checkpoint-other-author` | minor 2: accept; minor 3: authenticated (step 1); 1 `member`, 1 `refused-succession`; no fork; no `event_id` entry |
| `standalone-stream-succession-checkpoint-tail` | minor 2: conflict-detected; minor 3: authenticated (step 1); 1 `foreign`, 1 `member`; no fork; no `event_id` entry |
| `standalone-stream-succession-commitment-and-recovery-no-opening`, `standalone-stream-succession-commitment-and-recovery-no-opening-reversed` | minor 2: conflict-detected; minor 3: provisional (step 6); 3 `member`; successions: commitment at 2 gives (A, key_id(B)), recovery at 3 gives (B, none); no fork; no `event_id` entry; writer_result `conformant` |
| `standalone-stream-succession-competing-handoffs`, `standalone-stream-succession-competing-handoffs-reversed` | minor 2: conflict-detected; minor 3: authenticated (step 2); 1 `after-fork`, 3 `member`; 1 local finding (equivocation); successions: handoff at 2 gives (B, none), handoff at 2 gives (C, none); fork at 2, branches (B, none) and (C, none); no `event_id` entry |
| `standalone-stream-succession-event-id-reused` | minor 2: conflict-detected; minor 3: authenticated (step 2); 4 `member`; 1 local finding (equivocation); successions: handoff at 50 gives (B, none); no fork; no `event_id` entry |
| `standalone-stream-succession-example-handoff` | minor 2: conflict-detected; minor 3: authenticated (step 2); 4 `member`; successions: commitment at 1 gives (A, key_id(B)), handoff at 3 gives (B, none); no fork; no `event_id` entry |
| `standalone-stream-succession-example-unrelated-recovery-es256`, `standalone-stream-succession-example-unrelated-recovery-es256-reversed` | minor 2: conflict-detected; minor 3: authenticated (step 2); 4 `member`, 1 `refused-succession` (X's copy `valid`, `es256`); successions: commitment at 1 gives (A, key_id(B)), recovery at 3 gives (B, none); no fork; no `event_id` entry; a reader runs it only when its claim's `algorithms` include `es256` |
| `standalone-stream-succession-example-unrelated-recovery`, `standalone-stream-succession-example-unrelated-recovery-reversed` | minor 2: conflict-detected; minor 3: authenticated (step 2); 4 `member`, 1 `refused-succession`; successions: commitment at 1 gives (A, key_id(B)), recovery at 3 gives (B, none); no fork; no `event_id` entry |
| `standalone-stream-succession-example` | minor 2: conflict-detected; minor 3: authenticated (step 2); 4 `member`; successions: commitment at 1 gives (A, key_id(B)), recovery at 3 gives (B, none); no fork; no `event_id` entry; writer_result `conformant` |
| `standalone-stream-succession-fork-kept-through-retention` | minor 2: conflict-detected; minor 3: authenticated (step 2); 101 `after-fork`, 3 `member`; 1 local finding (equivocation); successions: handoff at 50 gives (B, none); fork at 50, branches (B, none) and (A, none); no `event_id` entry |
| `standalone-stream-succession-full-history` | minor 2: conflict-detected; minor 3: authenticated (step 2); 3 `member`, 1 `superseded`; successions: handoff at 50 gives (B, none); no fork; no `event_id` entry |
| `standalone-stream-succession-handoff-with-next-key-id` | minor 2: conflict-detected; minor 3: authenticated (step 2); 1 `foreign`, 2 `member`, 1 `refused-succession`; no fork; no `event_id` entry |
| `standalone-stream-succession-later-succession-by-old-author` | minor 2: conflict-detected; minor 3: authenticated (step 2); 4 `member`, 1 `superseded`; successions: handoff at 2 gives (C, none); no fork; no `event_id` entry |
| `standalone-stream-succession-later-succession-by-other-key` | minor 2: conflict-detected; minor 3: authenticated (step 2); 4 `member`, 1 `refused-succession`; successions: handoff at 2 gives (C, none); no fork; no `event_id` entry |
| `standalone-stream-succession-missing-link-arrives` | minor 2: conflict-detected; minor 3: authenticated (step 2); 9 `member`; successions: handoff at 6 gives (B, none); no fork; no `event_id` entry |
| `standalone-stream-succession-missing-link-no-anchor` | minor 2: accept; minor 3: provisional (step 6); 3 `member`; no fork; no `event_id` entry |
| `standalone-stream-succession-missing-link` | minor 2: conflict-detected; minor 3: authenticated (step 2); 3 `foreign`, 5 `member`; no fork; no `event_id` entry |
| `standalone-stream-succession-no-opening-successor-writes-first` | minor 2: conflict-detected; minor 3: provisional (step 6); 3 `member`; successions: commitment at 2 gives (A, key_id(B)), recovery at 3 gives (B, none); no fork; no `event_id` entry; writer_result write 1 breaks `TRZ-ENV-127`, `TRZ-ENV-128` |
| `standalone-stream-succession-ordinary-event-at-used-position` | minor 2: conflict-detected; minor 3: authenticated (step 2); 1 `foreign`, 2 `member`; successions: commitment at 1 gives (A, key_id(B)); no fork; no `event_id` entry; writer_result write 2 breaks `TRZ-ENV-051`, `TRZ-ENV-073`, `TRZ-ENV-127`, `TRZ-ENV-128` |
| `standalone-stream-succession-positioned-without-effect` | minor 2: conflict-detected; minor 3: authenticated (step 2); 1 `invalid`, 4 `member`, 1 `unattested`; successions: commitment at 4 gives (A, key_id(B)), recovery at 5 gives (B, none); no fork; no `event_id` entry |
| `standalone-stream-succession-recovery-against-handoff`, `standalone-stream-succession-recovery-against-handoff-reversed` | minor 2: conflict-detected; minor 3: authenticated (step 2); 3 `member`, 1 `superseded`; successions: commitment at 1 gives (A, key_id(B)), recovery at 2 gives (B, none); no fork; no `event_id` entry |
| `standalone-stream-succession-recovery-and-successor-event`, `standalone-stream-succession-recovery-and-successor-event-reversed` | minor 2: conflict-detected; minor 3: authenticated (step 2); 4 `member`; 1 local finding (equivocation); successions: commitment at 1 gives (A, key_id(B)), recovery at 2 gives (B, none); no fork; no `event_id` entry |
| `standalone-stream-succession-recovery-at-handoff-position`, `standalone-stream-succession-recovery-at-handoff-position-reversed` | minor 2: conflict-detected; minor 3: authenticated (step 2); 3 `member`, 1 `superseded`; successions: commitment at 1 gives (A, key_id(B)), recovery at 2 gives (B, none); no fork; no `event_id` entry; writer_result `conformant` |
| `standalone-stream-succession-recovery-at-used-position`, `standalone-stream-succession-recovery-at-used-position-reversed` | minor 2: conflict-detected; minor 3: authenticated (step 2); 3 `member`, 1 `superseded`; successions: commitment at 1 gives (A, key_id(B)), recovery at 2 gives (B, none); no fork; no `event_id` entry; writer_result `conformant` |
| `standalone-stream-succession-recovery-reuses-event-id` | minor 2: conflict-detected; minor 3: authenticated (step 2); 3 `member`, 1 `superseded`; successions: commitment at 1 gives (A, key_id(B)), recovery at 2 gives (B, none); no fork; one `event_id` entry, 2 cores, attributed to no actor; writer_result write 2 breaks `TRZ-ENV-073`, `TRZ-ENV-124` |
| `standalone-stream-succession-retained-tail-with-chain` | minor 2: conflict-detected; minor 3: authenticated (step 2); 103 `member`; successions: handoff at 50 gives (B, none); no fork; no `event_id` entry |
| `standalone-stream-succession-same-successor-different-commitments`, `standalone-stream-succession-same-successor-different-commitments-reversed` | minor 2: conflict-detected; minor 3: authenticated (step 2); 1 `after-fork`, 3 `member`; 1 local finding (equivocation); successions: commitment at 1 gives (A, key_id(B)), recovery at 2 gives (B, key_id(C)), recovery at 2 gives (B, key_id(D)); fork at 2, branches (B, key_id(D)) and (B, key_id(C)); no `event_id` entry |
| `standalone-stream-succession-same-successor-same-state`, `standalone-stream-succession-same-successor-same-state-reversed` | minor 2: conflict-detected; minor 3: authenticated (step 2); 4 `member`; 1 local finding (equivocation); successions: commitment at 1 gives (A, key_id(B)), recovery at 2 gives (B, none), recovery at 2 gives (B, none); no fork; no `event_id` entry |
| `standalone-stream-succession-second-commitment` | minor 2: conflict-detected; minor 3: authenticated (step 2); 3 `member`, 1 `refused-succession`; successions: commitment at 1 gives (A, key_id(B)), recovery at 3 gives (B, none); no fork; no `event_id` entry; writer_result write 1 breaks `TRZ-ENV-121` |
| `standalone-stream-succession-self-commitment` | minor 2: conflict-detected; minor 3: authenticated (step 2); 4 `member`, 1 `refused-succession`; successions: commitment at 3 gives (A, key_id(B)), recovery at 4 gives (B, none); no fork; no `event_id` entry |
| `standalone-stream-succession-successor-at-other-author-position` | minor 2: conflict-detected; minor 3: authenticated (step 2); 1 `foreign`, 3 `member`, 2 `superseded`; successions: commitment at 1 gives (A, key_id(B)), recovery at 2 gives (B, none); no fork; no `event_id` entry; writer_result write 2 breaks `TRZ-ENV-128`; write 3 breaks `TRZ-ENV-051`, `TRZ-ENV-073`, `TRZ-ENV-127`, `TRZ-ENV-128`; write 5 breaks `TRZ-ENV-051`, `TRZ-ENV-073` |
| `standalone-stream-succession-successor-continues`, `standalone-stream-succession-successor-continues-reversed` | minor 2: conflict-detected; minor 3: authenticated (step 2); 3 `member`, 2 `superseded`; successions: commitment at 1 gives (A, key_id(B)), recovery at 2 gives (B, none); no fork; no `event_id` entry; writer_result write 2 breaks `TRZ-ENV-128` |
| `standalone-stream-succession-successor-skips-position` | minor 2: conflict-detected; minor 3: authenticated (step 2); 3 `member`, 2 `superseded`; successions: commitment at 1 gives (A, key_id(B)), recovery at 2 gives (B, none); no fork; no `event_id` entry; writer_result write 2 breaks `TRZ-ENV-128`; write 4 breaks `TRZ-ENV-129` |
| `standalone-stream-succession-successor-writes-before-recovery` | minor 2: conflict-detected; minor 3: authenticated (step 2); 3 `member`, 2 `superseded`; successions: commitment at 1 gives (A, key_id(B)), recovery at 2 gives (B, none); no fork; no `event_id` entry; writer_result write 2 breaks `TRZ-ENV-128`; write 3 breaks `TRZ-ENV-051`, `TRZ-ENV-073` |
| `standalone-stream-succession-successor-writes-backward` | minor 2: conflict-detected; minor 3: authenticated (step 2); 1 `foreign`, 2 `member`; successions: commitment at 1 gives (A, key_id(B)), recovery at 3 gives (B, none); no fork; no `event_id` entry; writer_result write 2 breaks `TRZ-ENV-127`, `TRZ-ENV-128`, `TRZ-ENV-129` |
| `standalone-stream-succession-successor-writes-fresh-position-before-recovery` | minor 2: conflict-detected; minor 3: authenticated (step 2); 4 `member`; successions: commitment at 1 gives (A, key_id(B)), recovery at 3 gives (B, none); no fork; no `event_id` entry; writer_result write 2 breaks `TRZ-ENV-127`, `TRZ-ENV-128` |
| `standalone-stream-succession-two-commitments`, `standalone-stream-succession-two-commitments-reversed` | minor 2: conflict-detected; minor 3: authenticated (step 2); 1 `after-fork`, 3 `member`; 1 local finding (equivocation); successions: commitment at 2 gives (A, key_id(B)), commitment at 2 gives (A, key_id(C)); fork at 2, branches (A, key_id(B)) and (A, key_id(C)); no `event_id` entry; writer_result write 2 breaks `TRZ-ENV-051`, `TRZ-ENV-073`, `TRZ-ENV-122` |
| `standalone-stream-succession-two-handoffs-one-honors`, `standalone-stream-succession-two-handoffs-one-honors-reversed` | minor 2: conflict-detected; minor 3: authenticated (step 2); 3 `member`, 1 `refused-succession`; successions: commitment at 1 gives (A, key_id(B)), handoff at 2 gives (B, none); no fork; no `event_id` entry |
| `standalone-stream-succession-two-handoffs-same-successor`, `standalone-stream-succession-two-handoffs-same-successor-reversed` | minor 2: conflict-detected; minor 3: authenticated (step 2); 4 `member`; 1 local finding (equivocation); successions: handoff at 2 gives (B, none), handoff at 2 gives (B, none); no fork; no `event_id` entry |
| `standalone-stream-succession-two-recoveries-and-successor-event`, `standalone-stream-succession-two-recoveries-and-successor-event-reversed` | minor 2: conflict-detected; minor 3: authenticated (step 2); 1 `after-fork`, 4 `member`; 3 local findings (equivocation); successions: commitment at 1 gives (A, key_id(B)), recovery at 2 gives (B, key_id(C)), recovery at 2 gives (B, key_id(D)); fork at 2, branches (B, key_id(D)) and (B, key_id(C)); no `event_id` entry |
| `standalone-stream-succession-ulid-actor` | minor 2: conflict-detected; minor 3: authenticated (step 2); 2 `member`, 1 `refused-succession`, 2 `unattested`; no fork; no `event_id` entry |
| `standalone-stream-succession-unauthorized-recovery-between-members` | minor 2: conflict-detected; minor 3: authenticated (step 2); 10 `member`, 1 `refused-succession`; no fork; no `event_id` entry |
| `standalone-carried-same-inner-core-twice` | accept; minor 2: one `carried` entry, copies 0 and 1, no conflict; minor 3: one `carried` entry, copies 0 and 1 |
| `standalone-carried-two-inner-cores-one-event-id` | accept; minor 2: one `carried` entry, copies 0 and 1, conflict; minor 3: two `carried` entries, one copy each |
| `standalone-retention-key-succession-minor-2` | accept (claim of minor 2 with `retains: true` only); the store returns the four events with the bytes sent, `sig` included |
| `standalone-carriage-example-2-inner-signature-verifies` | accept (PROTOCOL.md Appendix B.2; the inner signature is `valid` after carriage; the carrier's `sig` is `valid` with the carrier's key) |
| `standalone-carriage-es256-inner-signature-verifies` | accept (an `es256` inner signature) |
| `standalone-carriage-es256-inner-alg-unsupported` | reject (`inner_alg_unsupported`: the broker verifies `ed25519` only) |
| `standalone-carriage-inner-sig-invalid` | reject (`inner_sig_invalid`) |
| `standalone-carriage-inner-key-id-mismatch` | reject (`inner_event_malformed`) |
| `standalone-carriage-ulid-inner-signature-not-checked` | accept (a ULID inner actor; the inner `sig` is not checked, `TRZ-FAM-231`) |
| `standalone-carriage-application-type-inner` | accept (an application inner type, `TRZ-FAM-232`) |
| `standalone-carriage-requires-minor` | reject (`carrier_requires_minor`) |
| `standalone-carriage-no-body` | reject (`carrier_payload_invalid`) |
| `standalone-carriage-inner-annotated` | reject (`inner_event_annotated`) |
| `standalone-carriage-inner-ack-refused` | reject (`inner_event_exchange_only`) |
| `standalone-carriage-inner-external-fact-refused` | reject (`inner_event_exchange_only`) |
| `standalone-carriage-key-succession-es256-alg-unsupported-minor-2` | reject (`inner_alg_unsupported`) (carrier at minor 2; the broker verifies `ed25519` only) |
| `standalone-carriage-key-succession-es256-alg-unsupported-minor-3` | reject (`inner_alg_unsupported`) (carrier at minor 3; the broker verifies `ed25519` only) |
| `standalone-carriage-key-succession-inner-minor-2-in-minor-3-carrier` | reject (`inner_event_malformed`) (carrier at minor 3) |
| `standalone-carriage-key-succession-inner-minor-3-in-minor-2-carrier` | accept (carrier at minor 2) |
| `standalone-carriage-key-succession-payload-broken-alg-unsupported-minor-2` | reject (`inner_alg_unsupported`) (carrier at minor 2; the broker verifies `ed25519` only) |
| `standalone-carriage-key-succession-payload-broken-alg-unsupported-minor-3` | reject (`inner_event_malformed`) (carrier at minor 3; the broker verifies `ed25519` only) |
| `standalone-carriage-key-succession-payload-broken-minor-2` | accept (carrier at minor 2) |
| `standalone-carriage-key-succession-payload-broken-minor-3` | reject (`inner_event_malformed`) (carrier at minor 3) |
| `standalone-carriage-key-succession-payload-broken-sig-invalid-minor-2` | reject (`inner_sig_invalid`) (carrier at minor 2) |
| `standalone-carriage-key-succession-payload-broken-sig-invalid-minor-3` | reject (`inner_event_malformed`) (carrier at minor 3) |
| `standalone-carriage-key-succession-positionless-minor-2` | accept (carrier at minor 2) |
| `standalone-carriage-key-succession-positionless-minor-3` | accept (carrier at minor 3) |
| `standalone-carriage-key-succession-sig-invalid-minor-2` | reject (`inner_sig_invalid`) (carrier at minor 2) |
| `standalone-carriage-key-succession-sig-invalid-minor-3` | reject (`inner_sig_invalid`) (carrier at minor 3) |
| `standalone-carriage-key-succession-ulid-actor-minor-2` | accept (carrier at minor 2) |
| `standalone-carriage-key-succession-ulid-actor-minor-3` | accept (carrier at minor 3) |
| `standalone-carriage-key-succession-unsigned-minor-2` | accept (carrier at minor 2) |
| `standalone-carriage-key-succession-unsigned-minor-3` | accept (carrier at minor 3) |
| `standalone-carriage-key-succession-valid-minor-2` | accept (carrier at minor 2) |
| `standalone-carriage-key-succession-valid-minor-3` | accept (carrier at minor 3) |
| `standalone-check-message-defines-no-types` | accept (minor 3 only); every check passes |
| `standalone-check-message-defines-message` | accept (minor 3 only); intent `fail`, `reserved_type_name` (for `message`); every other check passes |
| `standalone-check-message-no-context` | accept (minor 3 only); intent `not-evaluated`, `missing_context`; every other check passes |
| `standalone-check-type-without-namespace` | accept (minor 3 only); membership `fail`, `reserved_type_name`; intent `not-evaluated`, `missing_context`; every other check passes |
| `standalone-check-catalog-too-old` | accept (minor 3 only); membership `not-evaluated`, `catalog_too_old`; intent `not-evaluated`, `missing_context`; every other check passes |
| `standalone-check-application-type-full-context` | accept (minor 3 only); every check passes |
| `standalone-check-application-type-no-context` | accept (minor 3 only); namespace `not-evaluated`, `missing_context`; intent `not-evaluated`, `missing_context`; every other check passes |
| `standalone-check-version-suffix-v1` | accept (minor 3 only); version_suffix `fail`, `version_suffix_invalid`; intent `not-evaluated`, `missing_context`; every other check passes |
| `standalone-check-version-suffix-v2` | accept (minor 3 only); intent `not-evaluated`, `missing_context`; every other check passes |
| `standalone-check-one-segment-v2` | accept (minor 3 only); intent `not-evaluated`, `missing_context`; every other check passes |
| `standalone-check-suffix-v1-writer-minor-2` | accept (minor 3 only); intent `not-evaluated`, `missing_context`; every other check passes; no `version_suffix` entry |
| `standalone-check-suffix-v1-writer-minor-3` | accept (minor 3 only); version_suffix `fail`, `version_suffix_invalid`; intent `not-evaluated`, `missing_context`; every other check passes |
| `standalone-check-key-succession-no-writer-minor` | accept (minor 3 only); membership `pass`; intent `not-evaluated`, `missing_context`; every other check passes |
| `standalone-check-key-succession-writer-minor-2` | accept (minor 3 only); membership `fail`, `reserved_type_name`; intent `not-evaluated`, `missing_context`; every other check passes |
| `standalone-check-key-succession-writer-minor-3` | accept (minor 3 only); membership `pass`; intent `not-evaluated`, `missing_context`; every other check passes |
| `standalone-check-key-succession-payload-broken-writer-minor-2` | reject (minor 3 only; level (a) of the reader of minor 3: the payload breaks `TRZ-FAM-240`); the writer catalog of minor 2: standalone rules pass, membership `fail`, `reserved_type_name`; intent `not-evaluated`, `missing_context` |
| `standalone-check-key-succession-payload-broken-writer-minor-3` | reject (minor 3 only; the same reader result); the writer catalog of minor 3: standalone rules `fail`, `TRZ-FAM-240`; membership `pass`; intent `not-evaluated`, `missing_context` |

#### Writer verdicts

A reader is tolerant: it accepts what it cannot interpret and preserves it
(`TRZ-FAM-189`). A writer is strict about everything it controls. The role
`writer` (PROTOCOL.md §21.1) is judged by **writer verdicts**. Writer verdicts
are separate from the reader's levels (a)–(c) of `TRZ-ENV-054`: an event that
a reader accepts can still fail a writer verdict.

**Verdict values.** Each writer verdict is one of these:

- `pass`;
- `fail`, with a code;
- `not-evaluated`, with a reason: `missing_context` (the check needs writer
  context that is not declared), `catalog_too_old` (the checker does not hold
  the catalog that the writer declares), `no_type` (the bytes that `write`
  returned have no `type` that is a string), `members_undefined` (the
  returned object breaks the closed JSON domain, `TRZ-FAM-017`, so its member
  values are not defined), `type_invalid` (the returned `type` contains `:`
  but is not a valid application type) or `outside_format` (no conformance
  tool can judge the rule).

A `not-evaluated` verdict is never reported as `pass`.

**Checks from the bytes alone.**

| Check | Fails with |
|-------|------------|
| The event passes the standalone rules (`TRZ-ENV-032`). | The code that the specification names for each failing rule, else the rule's requirement identifier. |
| The event has no broker or receiver annotation (`TRZ-ENV-031`). | `annotation_written` |
| A version suffix of an application type has the writer form of `TRZ-FAM-237` ([`event-schemas.md`](event-schemas.md) "Versioning, payload and unknown application types"). | `version_suffix_invalid` |

**Membership and intent.** A `type` without `:` raises two different
questions:

- **Membership.** Is the name a protocol type of the catalog? The bytes and
  the catalog version answer this question. A name without `:` that is not in
  the catalog is a reserved name that no catalog defines: an application has
  claimed it (`TRZ-FAM-179`).
- **Intent.** Does the writer use a catalog type with the meaning that the
  catalog gives it, or has its application defined a type of the same name for
  its own meaning? The bytes are the same in both cases: an application that
  defines its own `message` writes exactly the bytes of a protocol `message`.
  No check of the bytes answers this question. Only the writer's declaration
  answers it.

**Writer context.** The checks below use the **writer context** that the
writer declares. A writer claim declares it (PROTOCOL.md `TRZ-CNF-012`), or a
check request gives it as `writer_context`. It has three members, and each
member is optional:

- `namespaces`: the namespaces of application types that the writer's owner
  controls (`TRZ-FAM-181`);
- `defines_types`: the type names that the writer's application defines for
  its own meaning;
- `schema_minor`: the catalog version that the writer implements. For a writer
  claim, it is the `schema_minor` of the claim (`TRZ-CNF-011`). In a check
  request, `writer_context.schema_minor` selects the writer catalog.

The catalog is additive. Each type belongs to the catalog from the minor that
added it (§19 of PROTOCOL.md), so a checker holds the catalog of every minor up
to its own. The **controlling minor** is the writer's `schema_minor`, or the
checker's own minor when the writer declares none.

| Check | Context used | Fails with | Without that context |
|-------|--------------|------------|----------------------|
| **Membership.** A `type` without `:` is a protocol type of the catalog of the controlling minor. | The writer's `schema_minor`, else the checker's minor | `reserved_type_name`, when the name is not in the catalog of the controlling minor | When the writer declares a `schema_minor` newer than the checker's minor and the name is not in the checker's catalog: `not-evaluated`, reason `catalog_too_old` |
| **Intent.** No name in `defines_types` lacks `:`. An application defines only names with `:` (`TRZ-FAM-179`). | `defines_types` | `reserved_type_name`, for each such name, whatever the catalog holds | `not-evaluated`, reason `missing_context` |
| **Namespace.** An application type uses a declared namespace (`TRZ-FAM-181`: a namespace that the owner controls). | `namespaces` | `undeclared_namespace` | `not-evaluated`, reason `missing_context` |

A writer that declares `defines_types` takes responsibility for the list: the
check only compares the declaration with the rule. A writer that declares no
`defines_types` gets `not-evaluated` for intent, never `pass`.

**Outside the format.** `TRZ-FAM-183` and `TRZ-FAM-184` (a type keeps its
meaning; an application adds only optional payload members) need the earlier
definitions of the type. The format defines no schema language for
application payloads, so no conformance tool can judge them. A checker reports
them as `not-evaluated`, reason `outside_format`. They stay obligations of the
application.

**Which checks apply to a claim.** Catalog membership runs at every claimed
minor, against the catalog of that minor. A check whose rule minor 3 adds
applies only to a claim of minor 3 or later: a claim of minor 2 keeps the rules
of minor 2. A `fail` verdict of an applicable check fails
the claim. A `not-evaluated` verdict fails the claim only for a check that the
claim makes applicable by declaring its context. When the claim omits an
optional member of the writer context, the harness reports the
`not-evaluated` verdict of the check that needs it, and that verdict does not
fail the claim. Without a claim, an ad hoc check uses the controlling minor.

| Check | Applies to a claim of | Verdict `fail` | Verdict `not-evaluated` |
|-------|-----------------------|----------------|-------------------------|
| Output (the bytes that `write` returns are one JSON object) | every minor (2 or later) | fails the claim | does not occur |
| Standalone rules | every minor | fails the claim | does not occur |
| No annotation | every minor | fails the claim | `members_undefined`: reported, does not fail the claim by itself |
| Version suffix | minor 3 or later; at minor 2 the check is not run and has no report entry | fails the claim | `members_undefined`, `no_type` or `type_invalid`: reported, does not fail the claim by itself |
| Membership | every minor, against the catalog of the claimed minor | fails the claim | `members_undefined` or `no_type`: reported, does not fail the claim by itself. `catalog_too_old` does not occur: the harness's checker uses the catalog of the claimed minor |
| Namespace declaration | every minor; a check of the claim's declared `namespaces`, not of an event | fails the claim, and the harness runs no write for it | does not occur: a claim that omits `namespaces` gets no verdict of this check |
| Intent | every minor; a check of the claim's declared context, not of an event | fails the claim, and the harness runs no write for it | `missing_context` when the claim omits `defines_types`: reported, does not fail the claim |
| Namespace | every minor, for an application type | fails the claim | `missing_context` when the claim omits `namespaces`: reported, does not fail the claim. `members_undefined`, `no_type` or `type_invalid`: reported, does not fail the claim by itself |
| Outside the format (`TRZ-FAM-183`, `TRZ-FAM-184`) | every minor | does not occur | `outside_format`: reported, never fails the claim |

**Intent is a check of the claim.** The intent check judges the declared
`defines_types`, not the bytes of an event. A writer claim whose
`defines_types` holds a name without `:` fails: a failed verdict of an
applicable check fails the claim, and the worked case
`defines_types: ["message"]` below fails intent. The
harness reports the intent verdict `fail`, reason `reserved_type_name`, once
for each such name, and it runs no write for that claim (procedure `write`).

**The namespace declaration is a check of the claim.** A writer claim that
declares `namespaces` declares at least one namespace, and each declared
namespace can form a valid application type with the one-character name `a`.
The check `namespaces` fails, code `namespace_declaration_invalid`, when the
declared list is empty, or for each declared namespace that:

- does not match the rule `namespace` of `TRZ-FAM-181`;
- has a label longer than 63 characters (`TRZ-FAM-182`); or
- is longer than 126 characters, so that `<namespace>:a` is longer than the
  128 characters of `TRZ-FAM-182`.

A failure fails the claim, and the harness runs no write for it, as for
intent.

**How a writer claim is tested.** The harness checks the exact bytes that the
implementation's `write` returns (procedure `write` below) with its own
independent checker, not with a reader of the implementation. A writer-only
implementation, with no reader command, is therefore testable. The checker uses
the catalog of the claimed minor and the writer context that the claim
declares. A failing verdict of an applicable check on those bytes fails the
writer claim.

**Fixed-byte check cases.** A fixture with fixed bytes and an expected writer
verdict is a **check case**. The harness's independent checker runs it, and so
does the `read` check of a reader claim, given the case's `writer_context`. A
report that matches the expected verdict passes the case, a failing verdict
included. A check case is never sent to `write`. A matching failing verdict on
a check case is not a failure of a claim. The same verdict on the bytes that
`write` returns fails the writer claim.

**Worked cases.** The tables below state the expected results. Each row of
the first table is a `standalone-check` fixture (the table of this category
above names them). The three rows with a `key.succession` event are
`standalone-check-key-succession-writer-minor-2`,
`standalone-check-key-succession-writer-minor-3` and
`standalone-check-key-succession-no-writer-minor`: one signed commitment,
with the same bytes in all three. In the first table,
every event is otherwise conformant: it passes the standalone rules and carries no
annotation. The same valid `message` bytes occur in the first three rows.

| Event | Writer context | Controlling minor | Reader (levels a, b) | Writer verdicts |
|-------|----------------|-------------------|----------------------|-----------------|
| A signed standalone `message` with a key-form actor | `defines_types: []` (the writer uses only catalog meanings) | the checker's | well-formed, `valid` | membership `pass`; intent `pass`; namespace not applicable |
| The same bytes | `defines_types: ["message"]` (the application defined its own `message`) | the checker's | well-formed, `valid` | membership `pass`; intent `fail`, `reserved_type_name` |
| The same bytes | none | the checker's | well-formed, `valid` | membership `pass`; intent `not-evaluated`, `missing_context` |
| Case `type-without-namespace`: type `wf.trail.accept`, signed | none | the checker's | well-formed, `valid` (an unknown protocol type, `TRZ-FAM-190`) | membership `fail`, `reserved_type_name`; intent `not-evaluated`, `missing_context` |
| A signed `key.succession` (added in minor 3) | `schema_minor: 2` | 2 | well-formed | membership `fail`, `reserved_type_name`: the catalog of minor 2 has no such type |
| The same bytes | `schema_minor: 3` | 3 | well-formed | membership `pass` |
| The same bytes | none (an ad hoc check by a checker of minor 3) | 3 | well-formed | membership `pass`, against the checker's catalog |
| A type `notice` (no `:`), not in the checker's catalog | `schema_minor` newer than the checker's | the writer's | well-formed | membership `not-evaluated`, `catalog_too_old` |
| `com.example.wf:trail.accept` | `namespaces: ["com.example.wf"]`, `defines_types: ["com.example.wf:trail.accept"]` | the checker's | well-formed | all `pass` |
| `com.example.wf:trail.accept` | none | the checker's | well-formed | namespace and intent `not-evaluated`, `missing_context` |
| `com.example.wf:trail.accept.v1` | `namespaces: ["com.example.wf"]` | 3 | well-formed | `fail`, `version_suffix_invalid` (a check of minor 3 and later) |
| `com.example:sensor.v2` | `namespaces: ["com.example"]` | 3 | well-formed | `pass`; base name `com.example:sensor`, version 2 |
| `com.example:v2` | `namespaces: ["com.example"]` | 3 | well-formed | `pass`; no suffix (one segment) |
| `com.example:y.v1` | `namespaces: ["com.example"]`, `schema_minor: 2` | 2 | well-formed | the result of minor 2: no verdict fails (the version-suffix check does not apply) |
| The same bytes | `namespaces: ["com.example"]`, `schema_minor: 3` | 3 | well-formed | `fail`, `version_suffix_invalid` |

Writer claims, judged on the bytes that `write` returns:

| Claim | Write input | Bytes that `write` returns | Writer verdicts | Claim |
|-------|-------------|----------------------------|-----------------|-------|
| `writer`, minor 3, `namespaces: ["acme.example"]`, no `defines_types` | type `com.example:door_opened` | type `acme.example:door_opened`: the harness substituted the declared namespace | namespace `pass`; intent `not-evaluated`, `missing_context` (not declared) | passes |
| `writer`, minor 3, `namespaces: ["acme.example"]`, no `defines_types` | type `com.example:sensor.v2` (`standalone-versioned-application-type-valid`) | type `acme.example:sensor.v2`: the substitution keeps the name and its version suffix | version_suffix `pass`; namespace `pass`; intent `not-evaluated`, `missing_context` (not declared) | passes |
| The same claim | type `com.example:sensor.v2` | type `acme.example:sensor.v02`: a well-formed event whose suffix has a leading zero | version_suffix `fail`, `version_suffix_invalid` (`TRZ-FAM-237`); standalone rules, annotation, membership and namespace `pass` | fails: the pair of `standalone-versioned-application-type-valid` is `fail` |
| `writer`, minor 3, no `namespaces`, no `defines_types` | type `com.example:door_opened` | type `com.example:door_opened`: the input goes unchanged | namespace and intent `not-evaluated`, `missing_context` (not declared) | passes |
| `writer`, minor 3, `namespaces` holds one namespace of 126 characters (labels of 63 and 62 characters) | candidate corpus: the eleven fixtures of the `writer` row; minimal input of type `<namespace>:a` (128 characters) | effective selection: the seven candidates with a protocol type, unchanged, and `write-minimal-application-type`. Not eligible, so not selected: `standalone-example-3-unknown-application-type-valid` (140 characters after the substitution), `standalone-ext-any-key-valid` and `standalone-minimal-five-members-valid` (138 characters each), and `standalone-versioned-application-type-valid` (136 characters) | namespace `pass` on the minimal input | passes |
| `writer`, minor 3, `namespaces` holds one namespace of 127 characters | every write input | none: the harness runs no write for the claim | `namespaces` `fail`, `namespace_declaration_invalid` (for that namespace) | fails |
| `writer`, minor 3, `namespaces: []` | none: no input is built | none: the harness runs no write for the claim | `namespaces` `fail`, `namespace_declaration_invalid` (an empty list) | fails: `results` holds `fail` for the eleven candidate fixtures and no entry for the minimal input; `verdict` `not-conformant` |
| `writer`, minor 3, `defines_types: ["message"]` | none: no input is built | none: the harness runs no write for the claim | intent `fail`, `reserved_type_name` (for `message`) | fails: `results` holds `fail` for the eleven candidate fixtures and no entry for the minimal input; `verdict` `not-conformant` |
| `writer`, minor 2 | type `key.succession` | none: membership fails at minor 2, so the input is not eligible and the harness does not send it | — | not affected |

The eleven candidate fixtures of the two failing rows above are the fixtures of
the `writer` row: `standalone-defaults-position-and-partial-context`, `standalone-es256-key-form-signed-valid`, `standalone-example-1-key-form-signed-valid`, `standalone-example-3-unknown-application-type-valid`, `standalone-ext-any-key-valid`, `standalone-key-form-unsigned`, `standalone-minimal-five-members-valid`, `standalone-reader-full-message-passes-both`, `standalone-ulid-actor-signature-pinned-valid`, `standalone-ulid-actor-signature-unverifiable` and `standalone-versioned-application-type-valid`. In `results`, each of them has one entry for
each of its requirements: the identifiers of row 12 of "Requirement
identifiers per category" that PROTOCOL.md §21.4 assigns to `writer`, each
entry with `"role": "writer"`, `"procedure": "write"` and `"outcome": "fail"`.
For `namespaces: []`, the `writer` member is exactly:

```json
"writer": [
  {"fixture": null, "check": "namespaces", "subject": null, "verdict": "fail", "code": "namespace_declaration_invalid"},
  {"fixture": null, "check": "intent", "subject": null, "verdict": "not-evaluated", "code": "missing_context"},
  {"fixture": null, "check": "outside_format", "subject": null, "verdict": "not-evaluated", "code": "outside_format"}
]
```

For `defines_types: ["message"]` (and no `namespaces`), it is the member shown
in "The result report". Both reports have `"verdict": "not-conformant"`.

## Running conformance against an implementation

This section specifies how a **harness** runs the fixtures against an
**implementation under test** (IUT) and reports the result.
This repository holds only the procedure, so that every implementation can use
the same one. The section is a test
procedure, not a protocol requirement: it adds no requirement identifier.
`TRZ-CNF-004` requires an implementation to pass the fixtures selected for its
roles, and this section defines how a harness observes "pass". A harness that
follows this section reports the same `results` (see "The result report") as
every other harness that follows it, for the same implementation, the same
claim, the same attestation file and the same revision of this repository, when no
outcome is `error`.

### Inputs of a run

A run has four inputs:

1. **The specification revision.** One commit of this repository. The harness
   reads the fixtures, this document, [PROTOCOL.md §21.4](protocol/PROTOCOL.md)
   and the index [`protocol/requirements.md`](protocol/requirements.md) at that
   commit. The fixtures are the files of `conformance/fixtures/`. The files of
   `conformance/deferred/` are not run. No object in a fixture file repeats a
   member name, so every JSON parser reads the same fixture. A document that
   repeats a name on purpose is in a string member, for example `body_text`.
2. **The conformance claim** of the IUT (PROTOCOL.md §21.3): its roles, its
   `schema_major` and highest `schema_minor`, and its bindings. A `writer`
   claim can also declare its writer context, `namespaces` and
   `defines_types` (`TRZ-CNF-012`, "Writer verdicts" in §12). A `reader`
   claim can also declare `algorithms`, the signature algorithms that the
   reader verifies (`TRZ-CNF-014`). Its omission means `["ed25519"]`. A
   `reader` claim can also declare `retains: true`: the reader stores the
   events that it reads (`TRZ-CNF-016`). Its omission means that the reader
   stores nothing (`TRZ-CNF-007`).
3. **The IUT interfaces.** For a networked role: the base URL of the event
   path, the location of the enrollment channel (a local socket for the
   loopback trace, a TLS endpoint for the off-host trace), the bridge ingress
   URL for `bridge`, and the base URL of the control surface. For `reader` and
   `writer`: one command line each. A `reader` claim with `retains: true`
   uses the same command for procedure `store`.
4. **The attestation file** of the IUT, when the claim selects a fixture whose
   procedure is `attest` (see "Self-attested fixtures").

### Selection

For each claimed role, and for each role that a claimed role includes
(PROTOCOL.md §21.1), the harness selects the fixtures that the table
"Fixtures per role" selects for that role. `requirement_ids.RoleModel.fixtures_of`
computes the same selection. For `writer`, that selection is the candidate
corpus, and the harness runs the effective selection that procedure `write`
derives from it. For `reader`, the harness runs the effective reader
selection that procedure `read` derives from it (`TRZ-CNF-015`).
A fixture's row is the row whose `category` and
`shape` equal the fixture's members; a fixture without `shape` takes the row
with `—`. The rows of the role `reference` bind no role, and a harness does not
run them. A fixture selected for two roles is run once per role, because the
procedure depends on the role.

The harness runs the selected (role, fixture) pairs in this order: by role
code, then by fixture `id`, both in Unicode code point order. The order does
not change any result, because every fixture starts from a reset state.

**Fixtures of one claimed minor.** After this selection, the harness removes the
fixtures that do not apply to the highest `schema_minor` of the claim, whatever their
procedure: `http-discovery-supported-minors-2` applies only to a claim whose highest
`schema_minor` is 2, and `http-discovery-supported-minors-3` only to a claim whose
highest `schema_minor` is 3. `http-submit-carrier-minor-unsupported` and
`http-submit-carrier-missing-minor` apply only to a claim whose highest
`schema_minor` is 2 or more, and `http-submit-carrier-missing-minor-not-supported`
only to a claim below 2. The report has no entry for a removed fixture.

### Procedures per row

Each row of "Fixtures per role" has one procedure. The procedures are defined
below the table.

| Category | Shape | Role | Procedure | Interface |
|----------|-------|------|-----------|-----------|
| `envelope` | — | `broker` | `submit` | X2 of the HTTP binding |
| `envelope` | — | `reader` | `read` | file / standard streams |
| `event-schema` | — | `broker` | `submit` | X2 |
| `event-schema` | — | `reader` | `read` | file / standard streams |
| `event-schema` | `identity-revision-trace` | `broker` | `attest` | — |
| `signature` | — | `broker` | `submit` | X2 |
| `signature` | — | `reader` | `read` | file / standard streams |
| `acknowledgement` | — | `producer` | `attest` | — |
| `crash-recovery` | — | `producer` | `attest` | — |
| `crash-recovery` | — | `broker` | `attest` | — |
| `crash-recovery` | `reservation-recovery` | `broker` | `attest` | — |
| `stream-identity` | — | `broker` | `submit` | X2 |
| `deduplication` | — | `broker` | `attest` | — |
| `cursor-gap` | — | `broker` | `attest` | — |
| `broadcast-fanout` | — | `broker` | `attest` | — |
| `federated-replay` | — | `aggregator` | `attest` | — |
| `bridge` | — | `bridge` | `attest` | — |
| `bridge` | `bridge-ingress` | `bridge` | `ingress` | the bridge ingress of PROTOCOL.md §15.3 |
| `bridge` | `bridge-recovery` | `bridge` | `attest` | — |
| `bridge` | `bridge-egress` | `bridge` | `attest` | — |
| `enrollment` | `enrollment-transcript` | `broker` | `enroll` | X9–X10, the enrollment channel |
| `enrollment` | `enrollment-transcript` | `producer` | `enroll-client` | X9–X10, with the harness as the broker |
| `enrollment` | `enrollment-transcript` | `consumer` | `enroll-client` | X9–X10, with the harness as the broker |
| `enrollment` | `enrollment-refusal-matrix` | `broker` | `matrix` | none of its own |
| `http-binding` | `http-exchange` | `broker` | `exchange` | X1–X8 |
| `http-binding` | `http-enrollment` | `broker` | `enroll` | X9–X10 |
| `standalone` | `standalone-event` | `reader` | `read` | file / standard streams |
| `standalone` | `standalone-event` | `writer` | `write` | file / standard streams |
| `standalone` | `standalone-stream` | `reader` | `read` | file / standard streams |
| `standalone` | `standalone-check` | `reader` | `read` | file / standard streams |
| `standalone` | `standalone-carried` | `reader` | `read` | file / standard streams |
| `standalone` | `standalone-retention` | `reader` | `store` | file / standard streams |
| `standalone` | `standalone-carriage` | `broker` | `submit` | X2 |

Seven rules move single fixtures of a `submit` row to `attest`, because the
fixture cannot be sent as a submission that a broker judges on the rule the
fixture tests:

- **No message.** The fixture has no event (its `input` and `inputs` are
  absent or `null`) and states no `key_record` (for example
  `event-schema-identity-revision-stale-epoch`, which states only epochs). A
  fixture with no event that states a `key_record` (`sig-keyrecord-roundtrip`,
  `sig-alg-unsupported-rejected`) stays in `submit` (see "Key-record fixtures"
  there).
- **Not a submission.** An event of `input` or `inputs` carries a broker
  annotation (`origin_domain`, `origin_seq`, `origin_broker_id`,
  `broker_time`, `recv_seq`, `core_digest`, `broker_sig` or `fed_path`). A
  producer never sends one, so the event is what a broker receives through
  replication (X11), which v1 of the bindings does not carry (PROTOCOL.md
  §22.5).
- **Placeholder signature.** An event of `input` or `inputs` carries a `sig`
  whose `value` is not the unpadded base64url form of exactly 64 bytes. The
  fixture's signature is a placeholder, and a broker that verifies it refuses
  the event for a reason that the fixture does not test.
- **Identity not seedable.** An event's `actor` is not an object with a ULID
  `id` and a `kind` of `agent`, `human`, `service` or `device`, or its
  `context.host_id` is not a ULID. The seed document cannot enroll such an
  identity, so the harness has no credential that fits the event.
- **No canonical form.** An event of `input` or `inputs` has no JCS form (for
  example an integer beyond 2⁵³ or a lone surrogate). The fixture states no
  byte form of it. The `http-exchange` fixture
  `http-submit-json-domain-violation` tests the refusal of such bytes.
- **Unseedable state.** The fixture has a member outside this list:
  `id`, `category`, `shape`, `description`, `expected`, `reject_reason`,
  `grammar_reject`, `admission_phase`, `permanent`, `input`, `inputs`,
  `registry_before`, `registry_after`, `acceptance_index_before`,
  `authority_key`, `authority_actor_id`, `attestations`, `broker_time`,
  `supported_algs`, `broker_supported_algs`, `key_record`, `public_key`,
  `carrier_key`, `profile`, `key_id_derivation`, `signed_core_excludes`,
  `tampered_field`, `form`, `outcome`, `standalone_form`. The other members
  (for example `client_store`, `blocked_head` or `origin_profile`)
  state a scenario that the seed document cannot express.

- **No observable result.** Two groups of fixtures have a rule that the claimed
  broker cannot judge from the submission:
  - for a claim whose highest `schema_minor` is 0, the fixtures
    `event-schema-ack-recipient-*-rejected`: a broker of minor 0 does not know the
    member `recipient`, so it ignores it;
  - `event-schema-enrollment-decision-unknown-decision`: the publisher is a broker
    principal, and the fixture states no attestation of its key, so the broker
    refuses the signature before it judges the payload.

A harness computes these rules from the fixture and the claimed minor alone, so
two harnesses move the same fixtures.

**Reader fixtures that need broker state.** The `reader` rows of `envelope`
and `event-schema` select every `accept` fixture. Five of them are not
well-formed for a reader that holds only the event: four carry a placeholder
signature, which the closed signature profile refuses at level (a)
(`TRZ-ENV-037`), and one needs to know the domain authority principal. A
correct reader judges them malformed, so the fixture's `accept` does not state
the reader's outcome. Until the selection excludes them, the procedure of
these five fixtures for `reader` is `attest`:
`event-schema-group-membership-valid`,
`event-schema-identity-revision-root-rotation-valid`,
`event-schema-identity-revision-valid`, `event-schema-stream-end-valid` and
`event-schema-stream-start-valid`.

### Common rules

**Reset.** Before each (role, fixture) pair of a networked role, the harness
resets the IUT (control `reset`). The procedures `read` and `write` start a new
process of the IUT's command for each fixture. Procedure `store` starts two
processes of the reader command for each fixture, which share only a new
store location. No state
carries over from one fixture to the next.

**Byte form.** Every JSON value that the harness sends, compares or reports is
handled in the canonical form of [RFC 8785](https://www.rfc-editor.org/rfc/rfc8785)
(JCS), the form of PROTOCOL.md §4.2. Two JSON values are equal when their JCS
bytes are equal. A fixture member `input_text` or `body_text` is the exception:
the harness sends its string as UTF-8 bytes, unchanged.

**Credentials are labels.** The `Authorization` header of a request never carries a
credential value. (A transcript of the enrollment channel has made-up
`transport_credential` values in its messages; see "Minted values".) A
request names one as `Authorization: <scheme> {{credential:<label>}}`. The
harness obtains the value for the label from the control `credential` before
the first step, keeps it in memory, substitutes it at send time, and never
writes it to a log or to the report. The label `unknown`, and every label that
the fixture's `credentials` do not declare, stands for a value that the IUT
cannot resolve: the harness sends a fresh random value of 32 bytes in unpadded
base64url.

**Private keys are labels.** A private key is named by the label of a
committed test key: the `SEEDS` of
[`tools/enrollment_vectors.py`](../tools/enrollment_vectors.py) (`authority`,
`broker`, `candidate` and the others listed there) and the seeds of
[`tools/signature_vectors.py`](../tools/signature_vectors.py) (`producer` for
`PRODUCER_SEED`, `es256-producer` for `ES256_PRODUCER_SEED`, `es256-alternate`
for `ES256_ALTERNATE_SEED`). The harness resolves a fixture's `KeyRecord` to
the test key whose public key it is. A `KeyRecord` that matches no test key
has no private key in the corpus.

**Clock.** The IUT's clock is frozen in a run and changes only through the
control `clock`; the seed holds no clock. Before each request, the harness sets the clock to the first
instant of this list that the fixture states: the step's `at`; the step's
`broker_time` (a lost acceptance); the transcript entry's `at`; the instant of the broker-signed answer to the request (its
`broker_time`, `pinned_at` for an `EnrollResult`, or `issued_at` for a `CredentialResult`); the `broker_time` of
an accepted submission response with `replayed: false`; for the first request only, the fixture's
`broker.delivery.now`, else the fixture's `broker_time`. When the fixture states none of them, the clock keeps
its last value: in `http-fetch-deadline-redelivers-stale-token`, the last request has no instant, and the clock stays at
the `at` of the request before it. "Order of a run" in "The control surface" states the first value and when the
harness sets it.

**Waits.** The frozen clock holds instants only. A wait until an instant, such as the
`poll_after` of an `EnrollPending`, ends when the frozen clock is at this instant or
later. When the control `clock` sets such a time, the IUT does the action that waited
for it, without another control. A duration that a party waits is
elapsed time, and the frozen clock does not stop it: the `wait_seconds` of a
fetch (HTTP-BINDING.md §8.2) and the delay of a `Retry-After`. The harness measures
elapsed time with its own monotonic clock. A fetch that is answered with
`replayed: false` and an empty `deliveries` array passes only when the answer
arrives not earlier than `wait_seconds` and not later than `wait_seconds` plus 2
seconds after the harness sent the request. The 2 seconds are for transport and
scheduling.

**Minted values.** Some members carry values that the IUT mints: an
identifier, a nonce or a credential value. The harness does not let the IUT
choose them. It gives the IUT a **mint script** with the control `seed`. The
scripted members are `enrollment_id`, `nonce_b`, `nonce_c`, `nonce_h`,
`nonce_s`, `actor_id`, `host_id`, `credential_id`, `transport_credential` and
`event_id` (an `external.*` event of a bridge). For each scripted member, the
script lists, in fixture order, every value that first appears in a message
or response that the IUT sends: a broker's responses and broker messages for
a broker or a bridge, and the client messages for an enrolling client. A value
that already appeared earlier in the fixture, in a message of either side (an
echo of the peer's nonce, an identical retry), is not listed again. In test
mode, the IUT takes the next value of the script each time it mints a fresh
value of that member, and generates none. An echo or an identical retry mints
nothing, so it takes no value. Instants are not in the script: they follow
from the frozen clock. As a result, a correct IUT sends the exact bytes that
the fixture states, and the harness compares exactly.

**Placeholders.** A fixture states a delivery token as `{{token:<name>}}` and
a query cursor as `{{cursor:<name>}}`. The IUT chooses these opaque values. At
the first occurrence of a name in a response, the harness binds the name to
the value that the response carries at that place. At every later occurrence,
the value must equal the bound value. Two different names must bind two
different values. A request that names a bound placeholder sends the bound
value. A request that names a placeholder that no earlier response bound (for
example `{{cursor:forged}}` in `http-query-request-invalid`) stands for a value
that the IUT never issued: the harness sends the placeholder text itself,
unchanged. When the IUT has issued that exact string in the run, the pair is
`error`.

**Response comparison.** A response passes when it has the fixture's status
and every header and body member that the fixture states:

- **Headers.** The harness ignores response headers that the fixture does not
  name. Header names are compared without regard to case. When a response has
  more than one field line with the same name, the harness first combines their
  values in the order of arrival, with a comma between them (RFC 9110 §5.3).
  The number of lines and the case of the names thus have no effect on the
  result. A `Retry-After`
  header passes when its value is a decimal integer of seconds, `0` or more; its exact
  value is not compared. A `Cache-Control` header passes when it has
  the same directives as the fixture's, and no other one. The names of the
  directives are compared without regard to case, so `No-Store` is equal to
  `no-store`.
- **Open objects.** A response object of the binding is open: a reader ignores
  a member it does not know (HTTP-BINDING.md §5.1, `TRZ-HTTP-029`). The
  harness compares such an object member by member: each member that the
  fixture states must be present with an equal value of the same JSON type
  (`true` is not equal to `1`), and a member that the fixture does not state is
  ignored. Arrays are compared element by element
  and must have the fixture's length.
- **Error bodies.** The error body of HTTP-BINDING.md §5.2 is an open object,
  but the binding states when each of its members is present (`TRZ-HTTP-152`).
  Before the member-by-member comparison, the harness checks that the response
  has no `phase`, `event_id`, `replayed` or `missing` that the fixture does not
  state. For example, `envelope_unparseable` with an `event_id` does not pass. A
  member that §5.2 does not define is ignored. The error body of the enrollment
  channel is not open: see "Closed values".
- **Discovery documents.** A discovery document is an open object, but the harness also
  checks its `supported_minors` against the highest `schema_minor` of the claim, *H*. It
  does this for every `200` response to a request for the discovery document, also when
  the fixture does not state the member. A member that is present must be the array of all
  integers from `0` to *H* (`TRZ-HTTP-139`). The member can be absent only when *H* is
  `0` or `1` (`TRZ-HTTP-138`). For example, with `http-discovery-document`:

  | *H* | `supported_minors` in the response | Result |
  |---|---|---|
  | 1 | absent, or `[0, 1]` | passes |
  | 1 | `[0, 1, 2]`, or `[0]` | does not pass |
  | 2 | `[0, 1, 2]` | passes |
  | 2 | absent, or `[0, 1]` | does not pass |
- **Query entries.** An entry of a query response (HTTP-BINDING.md §8.5) is
  an open object, but the binding forbids some members. Before the
  member-by-member comparison, the harness checks that no entry carries a
  `payload` member, or any other member that holds a part of a payload, plain
  or encrypted (`TRZ-HTTP-130`). The members that §8.5 lists, and any other
  extension member, are compared or ignored by the open-object rule.
- **Closed values.** These are compared exactly, as JCS bytes, so an extra
  member is a defect: an event (an envelope, wherever it occurs in a body),
  which keeps its own rules (PROTOCOL.md §4.2, §19); a stored CloudEvent; an
  enrollment message, which is a closed shape (§9 above); the error body of a
  refusal on the enrollment channel, which is `{"error": <code>}` with no other
  member (HTTP-BINDING.md §9.5, `TRZ-HTTP-092`), also for the transient `503`; and every response
  body of the bridge ingress of PROTOCOL.md §15.3, which states every body as
  a closed object (the single result, the batch result with each entry of its
  `results`, and the error body). On all other
  resources, the error body is open, as "Error bodies" states.
- **No body.** A `404` or `405` response is compared by status and by the
  headers that the fixture names, because the binding does not specify its
  body.

### The control surface

An IUT of a networked role offers a **control surface** in a test mode. A
production deployment does not expose it. The surface is a set of HTTP
`POST` resources under one base URL that the IUT gives to the harness. Each
request and each response body is a JSON object. A control request that
succeeds returns `200` with the body that the operation names below. A control
request that the IUT cannot perform returns `501`: the harness then reports the
(role, fixture) pair as `error`.

| Operation | Request | Effect and response |
|-----------|---------|---------------------|
| `reset` | `{}` | Empties every store of the IUT: logs, registries, indexes, pins, credentials, outboxes, delivery rows, enrollment records and the mint script. Returns `{}`. |
| `seed` | the seed document below | Loads the state that a fixture states before its first step. Returns `{}`, or `{"refused": "<code>"}` when the IUT refuses a part of the seed (for example a `KeyRecord` outside the closed profile of PROTOCOL.md §17.2.4). |
| `clock` | `{"now": "<RFC 3339 instant>"}` | Sets the frozen clock, and ends each wait until an instant that is not later ("Waits"). Returns `{}`. |
| `credential` | `{"label": "<label>"}` | Issues the transport credential (or the pre-enrollment credential) that the seed declares for the label. Returns `{"value": "<credential>"}`. |
| `deliver` | `{"entry": <transcript entry>}` | Hands the IUT an artifact that reaches it outside the channel: an `enrollment.decision` or an `authority.attestation` of a transcript. Returns `{}`. |
| `start` | `{}` | For a client IUT: starts the enrollment that the seed describes, against `broker.enrollment_url`. Returns `{}`. |
| `inspect` | `{"members": ["registry", "deliveries", "outbox", "enrollment", "credentials"]}` | Returns the IUT's state in the form in which fixtures state it after a step: `registry` (the entries of `after.registry`), `deliveries` (`after.deliveries`, by row `id`), `outbox` (the `external.*` events that a bridge committed, in `producer_seq` order), `enrollment` (`{state, refusal, known_epoch}`: the record's state at a broker; the client's refusal code and cached pin epoch at a client, see `enroll-client`) and `credentials` (the entries of `credentials_after`). Only the requested members are returned. |

**Order of a run.** For each (role, fixture) pair, the harness uses the controls in this order: `reset`;
`clock` with the first instant; `seed`; `credential` for each declared label; `start`, for a client; then the
requests of the procedure. The first instant is in each run the first of these that exists:

1. In `enroll-client`, the transcript's `client_time`.
2. In `ingress`, the first instant that the clock rule of that procedure gives, in the order of the requests.
3. The first instant that the rule "Clock" gives, in the order of the requests.
4. `2026-01-01T00:00:00.000Z`, also when the state of the fixture has instants, for example of a prior acceptance.

A request for which the rule gives no instant changes nothing: the clock keeps its value. `reset` does not change the
clock. An IUT that judges a part of the seed against the time, for example an attestation, thus has the correct instant.

For example, only the second request of `http-submit-carrier-missing-minor` has an instant, the `broker_time` of its
acceptance:

| Step | Control or request | Clock of the IUT after it |
|---|---|---|
| 1 | `reset` | Not changed |
| 2 | `clock` with `2026-12-02T18:04:11.532Z` | `2026-12-02T18:04:11.532Z` |
| 3 | `seed`, then `credential` for `a-active` | The same |
| 4 | The first request: `422 carrier_requires_minor`. The rule gives no instant. | The same |
| 5 | `clock` with `2026-12-02T18:04:11.532Z`, then the second request: `200` with this `broker_time` | The same |

**The seed document.** The harness builds it from the fixture. This table lists every member. Each member is
optional, and each state has one place. A procedure can state how the harness derives a member. The seed holds no
clock: only the control `clock` sets the time.

| Member | Form | Content |
|---|---|---|
| `broker` | object, see the next table | The identity, the location, the limits and the policy of the broker. |
| `principals` | array of `{actor_id, actor_kind, host_id, state, key_epoch, key_record, delegation}` | The principals that the fixture's state implies. `state` is the pin state. `key_epoch` is the epoch of the pin, 1 when the procedure states no other. `key_record` is absent for a principal without a key. `delegation` is the grant of the enrollment (PROTOCOL.md §3.1): a list of kinds, each one time, empty when the procedure derives no kind. |
| `groups` | object, `{"<group id>": ["<actor_id>", …]}` | The members of each group. |
| `credentials` | object by label | One of three forms. A transport credential: `{actor_id, host_id, credential_id, credential_state}`; without a `credential_id`, the IUT selects one. A pre-enrollment credential: `{kind, state}`. The credential of a bridge source: `{kind: "source", policy, state}`, with the `name` of the policy. |
| `registry` | array of `{actor_id, host_id, store_label, stream_id, state, last_epoch, last_seq}` | The stream registry. `state` is `live` (the default), `expired` or `retired`; the last two are the reservations of PROTOCOL.md §3.3. |
| `envelopes` | object by label | The events that `acceptance_index` and `deliveries` name by label. "Bodies and projection entries" below states which bodies the broker retains. An event that only a request names is not state. |
| `acceptance_index` | array of `{envelope, result, origin_seq, broker_time}` | The prior outcomes. `envelope` is a label of `envelopes`. |
| `deliveries` | array of `{id, event, recipient, recv_seq, state, attempt}` | The delivery rows, with the defaults of §11. |
| `projection` | array | The entries of the search projection, as the fixture states them. An entry names its event by `event_id`, and the event can be absent from `envelopes`. See "Bodies and projection entries" below. |
| `authority` | object, see the third table | The enrollment authority and the state of the enrollment. |
| `enrollment_request` | `{message, generation, requested_at, actor_kind, actor_id, host_id, host, token}` | For a client: what the control `start` requests. See `enroll-client`. |
| `bridge` | `{policy, outbox_capacity, bridge_stream, prior}` | The state of a bridge. See `ingress`. |
| `keys` | object, `{"<label>": "<seed, hex>"}` | The private keys that the IUT signs with. A seed of the corpus is a committed test key, not a credential. For a broker, this is at most the test key that the fixture's `keys.broker` names (`broker` by default). For a client, it is the key of the client (see `enroll-client`). |
| `mint` | object, `{"<member>": ["<value>", …]}` | The mint script ("Minted values"). |

The members of `broker`:

| Member | Content |
|---|---|
| `broker_id`, `domain`, `base_url`, `generations` | As in the fixture. When the fixture has no `broker_id`, `domain` and `base_url`, those of the corpus broker: `01JADZBRKRAKM4P6R8S0V2W4XT`, `leaf-a` and `https://broker.example.test:7443/trenza`. The IUT serves the event path under the path of `base_url`, so that the request paths of the fixture apply unchanged on the IUT's own host. |
| `schema_minor` | The highest `schema_minor` of the claim. The harness always sends it, and does not send the fixture's `supported_minors`. |
| `supported_algs` | The algorithms that the broker accepts. Default: `["ed25519", "es256"]`. |
| `require_signatures` | Whether the broker refuses an unsigned ordinary event. Default: `false`. |
| `content_encodings`, `enrollment` | The members of these names in the discovery document. |
| `log_last_origin_seq` | The last `origin_seq` of the log. |
| `history_floor_recv_seq` | The history floor of queries. |
| `delivery` | The fixture's `broker.delivery` without its member `now`, which is an instant for the control `clock`. |
| `transient` | The code of the transient refusal, or `null`. With a code, the broker answers a request with this refusal, unless an earlier step of the binding gives another answer. For example, an expired or a used `fetch_id` gets the answer of rule 1 or rule 2 of HTTP-BINDING.md §8.2. |
| `attestation_status_max_age`, `enrollment_expiry` | The limits of the enrollment, in seconds, as in the transcript. A client gets only `attestation_status_max_age`, which is its own policy (PROTOCOL.md §17.2.1). |
| `enrollment_policy` | `{allowed_algs, token_required, approval_required}`. |
| `host_decisions_allowed` | Whether the policy permits a pending host decision. Default: `true`. |
| `host_id` | The broker's own host, which a `loopback` enrollment binds (PROTOCOL.md §17.2.1). See "Enrollment inputs" in `enroll`. |
| `enrollment_inputs` | `{broker_attestation, attestation_status, root_chain, expires_at, poll_after}`: the values of the enrollment messages that a broker gets from the authority or selects by its own policy. See "Enrollment inputs" in `enroll`. |
| `enrollment_url` | For a client: the location of the harness. |

The members of `authority`, each with the meaning of the transcript member of the same name (§9):

| Member | For | Content |
|---|---|---|
| `keys` | both | The public `KeyRecord` of each role. The authority key is `keys.authority`. A client gets only the roots that it holds (see `enroll-client`). |
| `authority_actor_id` | broker | The domain authority principal. |
| `attestations` | broker | The attestation history. |
| `token_uses_before`, `credentials_before`, `owned_keys`, `reserved_keys` | broker | The enrollment state of the broker before the transcript. |
| `pin_before` | both | The pin before the transcript. |
| `anchor` | both | The role of `keys` that is the genesis root. |
| `client_anchor_epoch`, `client_current_root` | client | The epoch of the root that the client holds now, and the role of that root. `keys` holds the `KeyRecord` of this role. |
| `known_epoch_before` | client | The cached epoch of the pin, `null` for unknown. |

**A second seed.** A `seed` without a `reset` before it is an update. A member that is absent keeps its state. A
member that is present replaces the state of that name, and `null` clears it. `broker` and `authority` are the
exceptions: the same rule applies to each of their members, so `{"broker": {"transient": null}}` changes nothing else in
`broker`. A seed without `mint` leaves the rest of the mint script in place. An update changes only the state that it
names: the IUT makes no event and revokes no credential because of it.

**Bodies and projection entries.** The IUT loads the events and the entries by these rules:

1. An event in `envelopes` gives its identity and its content to each acceptance or delivery row that names its label.
   A delivery row thus gets the `event_id` and the routing of its event.
2. When the seed has no `projection`, the broker retains the body of each event that a delivery row or an acceptance
   with the result `accepted` names. The IUT derives the entries of the search projection from its state, as in
   production.
3. When the seed has `projection`, these entries are the full search projection. The IUT loads each member of an entry
   as it is. It does not derive a member from `envelopes`, does not compare the two, and does not rebuild the projection
   or apply its own retention during the run. The `core_digest` of an entry can thus be different from the digest of the
   event in `envelopes`.
4. When the seed has `projection`, `detail` states whether the broker retains the body, also when `envelopes` has the
   event. With `envelope`, the body is retained. With `body-less`, it is not: the event in `envelopes` then gives only
   the identity and the routing of rule 1, and the IUT does not keep its `payload`.
5. An entry with `detail: "envelope"` can have no event in `envelopes`. The IUT loads the entry as rule 3 states, and
   has no bytes for the body. No request of such a fixture reads the body, because a query returns no part of a payload
   (`TRZ-HTTP-130`).

The entry alone also decides who produced the event: the principal is its `actor_id`. For example, the
second page of `http-query-readable-entries-paged` starts after `recv_seq` 4202, has the `limit` 2, and is for the
principal `01JADZRCPTAKM4P6R8S0V2W4XA`:

| `recv_seq` | In the seed | Result |
|---|---|---|
| 4203 | An `envelope` entry of a different producer. No delivery row, and no event in `envelopes`. | Not readable, so not in the page |
| 4204 | A `body-less` entry. The delivery row `q4` names an event of `envelopes` that has a `payload`. | Readable through the row. Rule 4: the body is not retained, so the page has the entry with `detail: "body-less"` and without `type` or `routing_target`. |
| 4205 | An `envelope` entry with the `actor_id` of the reader. No delivery row, and no event in `envelopes`. | Readable because the reader produced it. Rule 5: the page has the full entry with `detail: "envelope"`. |

**Example.** The seed of `submit` for `standalone-carriage-application-type-inner` and a claim of minor 2. The event
has the routing target `ops`, so the seed makes its author a member of that group:

```json
{
  "broker": {
    "broker_id": "01JADZBRKRAKM4P6R8S0V2W4XT",
    "domain": "leaf-a",
    "base_url": "https://broker.example.test:7443/trenza",
    "generations": ["v1"],
    "supported_algs": ["ed25519", "es256"],
    "require_signatures": false,
    "schema_minor": 2
  },
  "principals": [
    {"actor_id": "01JB0S0A2B4C6D8E0F2G4H6J8K", "actor_kind": "service", "host_id": "01JB0S0B1C3D5E7F9G1H3J5K7M", "state": "pinned", "key_epoch": 1, "delegation": []}
  ],
  "groups": {"ops": ["01JB0S0A2B4C6D8E0F2G4H6J8K"]},
  "credentials": {
    "subject": {"actor_id": "01JB0S0A2B4C6D8E0F2G4H6J8K", "host_id": "01JB0S0B1C3D5E7F9G1H3J5K7M", "credential_state": "active"}
  },
  "registry": [
    {"actor_id": "01JB0S0A2B4C6D8E0F2G4H6J8K", "host_id": "01JB0S0B1C3D5E7F9G1H3J5K7M", "store_label": "default", "stream_id": "01JB0S0M3N5P7Q9R1S3T5V7W9X", "state": "live", "last_epoch": 1, "last_seq": 11}
  ]
}
```

### Procedure `read`

The reader runs as a command that reads one JSON **check request** from
standard input and writes one JSON **check report** to standard output. No
network, broker, enrollment, store or file format is needed
(PROTOCOL.md §21.2, `TRZ-CNF-007`). The harness invokes the command once per
fixture.

**The claimed minor selects the expectation.** A reader meets the rules of
the `schema_minor` that its claim states (PROTOCOL.md `TRZ-CNF-011`). A claim
of minor 2 keeps the rules of minor 2. A claim of minor 3 also meets the
event-identity, stream-authority and key succession rules of §4.8
(`TRZ-ENV-064`, `TRZ-ENV-078`, `TRZ-ENV-103`) and reports writer verdicts for a check case ("Writer
verdicts" in §12). This revision defines minors 2 and 3 (PROTOCOL.md §19).
The harness reports every pair of a claim of a higher minor as `error`. For
each claimed minor, the table states which fixtures apply, which request the
harness sends, and which expectation it compares:

| Fixture | Claim of minor 2 | Claim of minor 3 |
|---------|------------------|------------------|
| `standalone-event`; the `reader` rows of `envelope`, `event-schema` and `signature` | applies; request without `anchors` and `writer_context`; compares the fixture's `outcome` as "Pass" states | the same |
| `standalone-stream` | applies; request without `anchors` and `writer_context`; compares the fixture's `outcome` (the check report of minor 2) | applies; request with the fixture's `anchors`; compares the fixture's `report` (the check report of minor 3) |
| `standalone-check` | does not apply: writer verdicts arrive in minor 3 | applies; request with the fixture's `writer_context`; compares the fixture's `report` |
| `standalone-carried` | applies; request without `anchors` and `writer_context`; compares the fixture's `outcome` (the check report of minor 2) | applies; request without `anchors` and `writer_context`; compares the fixture's `report` (the check report of minor 3) |

The claimed minor of the reader and `writer_context.schema_minor` are
independent. The claimed minor selects the reader rules and the form of the
report. `writer_context.schema_minor` selects the writer catalog and the
writer rules of a check case. Example: a reader of minor 3 that checks
`standalone-check-suffix-v1-writer-minor-2` applies the reader rules of minor
3 and the writer rules of minor 2, so the version-suffix check has no entry.

**The effective selection of a reader claim.** A reader claim states the
signature algorithms that the reader verifies as `algorithms`
(`TRZ-CNF-014`): a list of distinct values from `ed25519` and `es256` that
contains `ed25519`. A claim that omits `algorithms` states `["ed25519"]`. A
reader claim can also state `retains: true` (`TRZ-CNF-016`, procedure
`store`). A claim that omits `retains` states `retains: false`.

- A reader fixture is **es256-dependent** when its expected result needs an
  `es256` verification: the fixture states the signature result `valid` or
  `invalid` for a copy whose `sig.alg` is `es256`. The stated results are the
  `outcome.signature` of a `standalone-event` fixture for the event that the
  request sends (`input_text` before `input`), and the `signature` of
  each entry of `report.events` and of `outcome.events` of every other reader
  shape (`standalone-stream`, `standalone-check`, `standalone-carried` and
  `standalone-retention`). In this revision, the es256-dependent fixtures
  are `standalone-es256-key-form-signed-valid`,
  `standalone-stream-succession-example-unrelated-recovery-es256` and
  `standalone-stream-succession-example-unrelated-recovery-es256-reversed`.
  `standalone-key-form-alg-mismatch-rejected` is not es256-dependent: its
  `es256` `sig` makes the event malformed at level (a), with no verification.
- The **effective reader selection** of a claim is the `reader` selection of
  "Fixtures per role", with three filters (`TRZ-CNF-015`). First, the harness
  removes each fixture that does not apply to the claimed minor: the table
  above for procedure `read` (a `standalone-check` fixture applies to minor 3
  only), and procedure `store` for a `standalone-retention` fixture (minor 2
  only in this revision). Second, when the claim's `algorithms` do not include
  `es256`, it removes the es256-dependent fixtures. Third, unless the claim
  states `retains: true`, it removes each `standalone-retention` fixture. The
  report has no entry for a removed (`reader`, fixture) pair. The claim passes
  every fixture of its effective reader selection.
- A claim whose `algorithms` include `es256` runs the es256-dependent fixtures
  at its claimed minor, and the harness compares the expectation of that
  minor exactly, as for every other fixture. A report of `unverifiable` for a
  stated `valid` fails the fixture. A claim of minor 2 compares the `outcome`
  of a `standalone-stream` fixture, which is level (c) and states no
  signature result, so the es256 X-recovery pair grades X's signature only for
  a claim of minor 3. `standalone-es256-key-form-signed-valid` grades its
  `es256` signature at both minors.
- A claim whose `algorithms` break `TRZ-CNF-014` (a value outside the closed
  set, a repeated value, or no `ed25519`), or whose `retains` is not `true` or
  `false` (`TRZ-CNF-016`), fails before any `read`. The harness runs no
  fixture for the role, and each fixture of the `reader` selection, without
  the `standalone-retention` fixtures, has the outcome `fail`.

For each claimed minor, an `ed25519`-only reader does not run the
es256-dependent fixtures, and it runs their `ed25519` control,
`standalone-stream-succession-example-unrelated-recovery`.

**Check request.** `{"events": [<string>, …], "keys": {<actor.id>:
<KeyRecord>}, "key_records": [<KeyRecord>, …], "anchors": {…},
"writer_context": {…}}`. `anchors` and `writer_context` are optional, and
the harness sends them only as the table above states. Each string of
`events` is the exact bytes of one event: the fixture's `input_text`, else the
JCS bytes of `input`, else of each member of `inputs` or `events` in fixture
order. A `signature` fixture with no event (its `input` and `inputs` absent or
`null`, as in `sig-keyrecord-roundtrip`) sends an empty `events`, and
`key_records` holds its `key_record`. Otherwise `key_records` is empty.
A carrier is one string of `events`, like every other event: the request
sends the JCS bytes of the whole carrier, and its inner event is the
carrier's `payload`. The request never sends an inner event as a string of
its own.
`keys` holds the keys that the reader holds from elsewhere:

- `standalone-event`, `standalone-stream` and `standalone-check`: the
  fixture's `pinned_keys`, or `{}`. A configured anchor whose author is a ULID
  `actor.id` takes the author's key from here (PROTOCOL.md §4.8, "Configured
  anchors and checkpoints").
- `signature`: the fixture's `key_record`, or its `public_key` re-shaped as
  `{alg, key_id, public_key}` from `{alg, key_id, value}`, under the input's
  `actor.id`.
- every other row: `{}`.

`anchors` maps a `stream_id` to the configured anchor of that stream (§4.8,
`TRZ-ENV-079` step 1): `{"author": <actor.id>, "position": {"stream_epoch":
<integer>, "producer_seq": <integer>}, "commitment": <key_id>}`. `position` is optional, and its
absence means the opening position `(1, 1)`. An anchor at a later position is
a checkpoint (`TRZ-ENV-083`, `TRZ-ENV-084`). `commitment` is optional: a
content-derived `key_id` (§17.2.4), the commitment in force before any
succession at the anchor's position takes effect. Its absence means none. The
anchor states the incoming succession state `(author, commitment)` of its
position (§4.8, "Configured anchors and checkpoints", `TRZ-ENV-110`). Example:
`standalone-stream-succession-checkpoint-at-recovery` states
`{"author": <A>, "position": {"stream_epoch": 1, "producer_seq": 3},
"commitment": <key_id of B>}`, so B's recovery at 3 is admissible. A stream
without an entry has no configured anchor.

`writer_context` is the writer context of "Writer verdicts" in §12: an
object with the optional members `namespaces` (an array of strings),
`defines_types` (an array of strings) and `schema_minor` (an integer of 2 or
more, `TRZ-CNF-009`). A request with `writer_context` asks for the writer
verdicts of each event. `{}` is a writer that declares nothing. A request
without `writer_context` asks for no writer verdict.

**Check report of minor 2.** `{"events": [{"well_formed": <bool>,
"read_as": "standalone" | "full-event" | null, "signature": "valid" |
"invalid" | "unverifiable" | "unsigned" | null}, …], "key_records": ["valid"
| "invalid", …], "order": …, "gaps": …, "conflicts": …, "carried": […]}`. `key_records`
states, for each record of the request, whether it is in the closed profile
of PROTOCOL.md §17.2.4 with its content-derived `key_id`. `events` has one
entry per event of the request, in request order. `order`, `gaps` and
`conflicts` have the form of the `outcome` of a `standalone-stream` fixture
(§12). The harness sorts `gaps` and `conflicts` by their JCS bytes before it
compares them. `order`, `gaps` and `conflicts` judge the copies of the
request: a carrier takes part as itself, and its inner event does not.
`carried` (below) states the inner events.

**Check report of minor 3.** `{"events": […], "key_records": […], "cores":
{…}, "streams": {…}, "id_collisions": […], "carried": […], "writer": […]}`. `key_records` is
as in minor 2. `writer` is present only when the request has
`writer_context`. Every array has the order that this list states, so the
harness compares the report without sorting it.

- **Copies and canonical events.** Each string of the request `events` is one
  copy (PROTOCOL.md §4.1). A copy is identified by its **request index**, its
  0-based position in the request `events`. A canonical event is identified by
  its **core identifier**: `sha256:` followed by the lowercase hexadecimal
  SHA-256 of the JCS bytes of its canonical core (§4.1), the form of
  `core_digest` (§4.7). The core identifier depends only on the core, never on
  the request order.
- **`events`.** One entry per copy, in request order: `well_formed`,
  `read_as` and `signature` as in minor 2, where `signature` is the level (b)
  result of this copy by its own `sig` (`TRZ-ENV-067`), and `core`, the core
  identifier of the copy, or `null` for a copy that is not well-formed. When
  the request has `writer_context`, each entry also has `writer` (below).
- **`cores`.** An object with one member per canonical event of a well-formed
  copy, keyed by its core identifier: `event_id`; `actor`, its `actor.id`;
  `signature`, the signature state of the event (`TRZ-ENV-068`); `copies`, the
  request indexes of its copies in ascending order; and `disposition`, its
  disposition (`TRZ-ENV-105`), or `null` for an event that claims no stream.
  In a `contested` stream, `disposition` is `contested`, or `invalid` for an
  event whose signature state is `invalid`.
- **`streams`.** An object with one member per stream that a well-formed
  event claims, keyed by its `stream_id`:
  - `authority`: `authenticated`, `unauthenticated`, `provisional`,
    `contested` or `none` (`TRZ-ENV-079`, `TRZ-ENV-100`); `step`: the step of
    `TRZ-ENV-079` that decided it, an integer 1 to 6; `first_author`: the
    first author, or `null` for `contested`, `none` and a checkpoint
    (`TRZ-ENV-084`); for `provisional`, the provisional author.
  - `member_test`: `authenticated` or `unauthenticated`, the member test of
    the walk whose results the stream states (`TRZ-ENV-104`, `TRZ-ENV-090`).
    For `provisional`, `unauthenticated` marks the results of a candidate
    without a `valid` signature (`TRZ-ENV-100`, item 3). It is `null` for
    `contested` and `none`.
  - `order`: the event ids of the members, by `(stream_epoch,
    producer_seq)` (`TRZ-ENV-088`). A position with two or more member cores
    stays unresolved: its entry is the sorted array of their event ids, one per
    core.
  - `gaps`: one entry per `stream_epoch` with missing member positions,
    `{"stream_epoch", "missing"}`, by `stream_epoch` (`TRZ-ENV-088`). When
    one epoch misses more than 10,000 positions, its entry states
    `missing_count` and the inclusive `missing_ranges` instead of `missing`.
  - `local_findings`: one entry for each pair of member cores and each
    criterion that the pair meets (`TRZ-ENV-089`): `{"finding":
    "equivocation" | "conflict-of-claims", "criterion": "position",
    "stream_epoch", "producer_seq", "cores"}` or `{"finding", "criterion":
    "event_id", "event_id", "cores"}`. §4.8 names both classes local findings.
    `finding` follows the member test (`TRZ-ENV-090`). `cores` holds the two core identifiers in code point
    order. The entries are sorted by their JCS bytes.
  - `duplicates`: `{"core", "copies"}` for each event of the stream with two or
    more copies (`TRZ-ENV-070`), by core identifier.
  - `successions`: one entry for each member `key.succession` of the walk
    (`TRZ-ENV-120`), by `(stream_epoch, producer_seq)`, then by `event_id`,
    then by core identifier: `{"core", "event_id", "stream_epoch",
    "producer_seq", "form", "author", "commitment"}`. `form` is
    `commitment`, `handoff` or `recovery` (`TRZ-ENV-109`). `author` and
    `commitment` are the next state that the succession gives
    (`TRZ-ENV-112`): the author after it, and the `key_id` of the commitment
    that it leaves in force, or `null` for none. At a fork, each member
    succession states the next state of its own branch.
  - `forks`: one entry for each fork of the walk (`TRZ-ENV-114`). A walk
    stops at its first fork, so the array has at most one entry:
    `{"stream_epoch", "producer_seq", "branches", "members"}`. `branches` has
    one entry per distinct next state, `{"author", "commitment",
    "event_ids"}`, sorted by `author` and then by `commitment`, `null` first,
    each by code point. `event_ids` is the sorted list of the `event_id` of
    each succession that gives that state; it is empty for the state that
    only events that are not successions give (for example the branch
    `(A, none)` of `standalone-stream-succession-fork-kept-through-retention`).
    `members` is the sorted list of the `event_id` of each member at the
    position of the fork, successions included: an event that is not a
    succession belongs to no branch, and the reader lists it here.
  - `candidates`: for a `contested` stream, one entry per candidate, in the
    order of their `actor.id` by code point (`TRZ-ENV-102`): `{"author",
    "member_test", "dispositions", "order", "gaps", "local_findings",
    "successions", "forks"}`. `dispositions` maps the core identifier of each
    event that claims the stream to its disposition under that candidate
    (`TRZ-ENV-106`). The other members have the form above, for the walk of
    that candidate (`TRZ-ENV-120`). For every other authority, `candidates` is
    empty.

  In a `contested` stream, `order`, `gaps`, `local_findings`, `successions`
  and `forks` of the stream are empty, because the reader states no result
  for the stream as a whole (`TRZ-ENV-101`). For `none`, they are empty
  because the stream has no member.
- **`id_collisions`.** One entry per `event_id` entry of `TRZ-ENV-093`, by
  `event_id`: `{"event_id", "cores": [{"core", "actor", "signature",
  "copies"}, …], "attributed_to": […]}`. `cores` lists every distinct
  eligible core under the `event_id` (`TRZ-ENV-095`), by core identifier,
  each with its `actor.id`, its signature state and the request indexes of all
  its copies in ascending order. `attributed_to` is the sorted list of the
  actors of `TRZ-ENV-096`, possibly empty. The array includes the events that
  claim no stream (`TRZ-ENV-091`).
- **`carried`.** See "The member `carried`" below. `events`, `cores`,
  `streams` and `id_collisions` judge the copies of the request: a carrier
  takes part as itself, and its inner event does not.
- **`writer`.** The entries have the form of the `writer` member of "The
  result report", without `fixture`: `{"check", "subject", "verdict",
  "code"}`. The `writer` of an event entry holds the checks of the bytes
  (`output`, `standalone_rules`, `annotation`, `version_suffix`, `membership`
  and `namespace`). The harness and the reader make them by the rules of "The
  result report" for the bytes that `write` returns, applied to the bytes of
  the copy, with the controlling minor of "Writer verdicts" in §12:
  `writer_context.schema_minor`, else the reader's claimed minor. The
  standalone rules of the writer verdicts use the catalog of the controlling
  minor, so the `key.succession` payload schema applies to a writer of minor 3
  and not to a writer of minor 2. The reader's own level (a) in the entry
  stays the one of the reader's claimed minor. A copy has
  a `version_suffix` entry only when the controlling minor is 3 or later. The
  membership check uses the catalog of the controlling minor, and
  it gives `not-evaluated`, `catalog_too_old` when the writer declares a
  minor above the reader's claimed minor and the name is not in the
  reader's catalog. The top-level `writer` holds the checks of the declared
  context (`namespaces` when declared, `intent` and `outside_format`), by
  the same rules.

**The member `carried`.** A **carried inner event** is the `payload` of a
copy of the request that is a carrier: a copy that is well-formed and has the
`type` `standalone.event`, whose `payload` is an object that passes the
standalone rules of the reader's claimed minor. `carried` is an array, empty
when the request holds no carrier. Its entries have the form of the claimed
minor:

- **Minor 3** (`TRZ-ENV-066`). One entry per distinct canonical core of a
  carried inner event, by core identifier: `{"core", "event_id", "copies"}`.
  `core` is the core identifier of the inner event (the form of `cores`
  above), `event_id` is its inner `event_id`, and `copies` holds the request
  indexes of the carriers that hold it, ascending. Two carriers of one inner
  core give one entry with two copies. Two inner cores under one inner
  `event_id` give two entries.
- **Minor 2** (`TRZ-FAM-220`). One entry per distinct inner `event_id`, by
  `event_id`: `{"event_id", "copies", "conflict"}`. `copies` holds the
  request indexes of the carriers whose inner event has that `event_id`,
  ascending. `conflict` is `true` when these inner events have two or more
  different canonical cores, and `false` otherwise: two inner events with one
  `event_id` and different signed cores are a conflict (`TRZ-FAM-220`).

A request index occurs in at most one entry, because a carrier carries one
inner event.

**Pass.** The harness compares the report with the expectation that the
table above selects for the claimed minor:

- `standalone-event`: the one entry's `well_formed`, `read_as` and `signature`
  equal the fixture's `outcome` members of the same names. The validator
  refuses a fixture whose result differs between the reader rules of minor 2
  and of minor 3, so one `outcome` holds for both. For a claim of minor 3, the
  report is also the report of that event: `events[0].core`, `cores`,
  `streams` and `id_collisions` equal, as JCS bytes, the check report of
  minor 3 of the event that the request sends, which the harness computes by
  the rules of this procedure. Example: the core of a streamless event has
  `copies` `[0]` and `disposition` `null`.
- `standalone-stream`, claim of minor 2: `order`, `gaps` and `conflicts`
  equal the fixture's `outcome`, `events` has one entry per string of the
  request and each has `well_formed: true`, and `carried` is `[]`.
- `standalone-stream`, claim of minor 3: the report's `events`, `cores`,
  `streams` and `id_collisions` equal the members of the same names of the
  fixture's `report`, and the report's `key_records` and `carried` are `[]`.
- `standalone-carried`, claim of minor 2: the report's `events`, `order`,
  `gaps`, `conflicts` and `carried` equal the members of the same names of
  the fixture's `outcome` (`gaps` and `conflicts` sorted by their JCS bytes),
  and the report's `key_records` is `[]`.
- `standalone-carried`, claim of minor 3: the report's `events`, `cores`,
  `streams`, `id_collisions` and `carried` equal the members of the same
  names of the fixture's `report`, and the report's `key_records` is `[]`.
- `standalone-check`, claim of minor 3: the report's `events`, `cores`,
  `streams`, `id_collisions` and `writer` equal the fixture's `report`, and
  the report's `key_records` and `carried` are `[]`. A check case passes when the report
  matches, a failing writer verdict included ("Fixed-byte check cases" in
  §12).

The `report` of a `standalone-stream` or `standalone-check` fixture is the
part of the check report that depends on the fixture: every member except
`key_records` and `carried`. These shapes send no key record and no carrier
(the validator refuses a carrier in them), so the
expected `key_records` and `carried` are always `[]`, and the fixture does not
repeat them. A `standalone-carried` fixture states the same part of the
report of each minor, `carried` included.
- `envelope`, `event-schema` (the reader rows select only `accept`
  fixtures): every entry has `well_formed: true`, and no entry has
  `signature: "invalid"`.
- `signature`: for `accept`, `well_formed: true` and `signature: "valid"`, or
  `key_records: ["valid"]` for a fixture without an event; for `reject`,
  `signature: "invalid"`.

A command that exits with a status other than 0, or writes output that is not
a check report, fails the fixture. A check report of a claim of minor 2 has
every member of "Check report of minor 2", and one of minor 3 every member of
"Check report of minor 3", each with the form that the definition states
(`writer` exactly when the request has `writer_context`). Its `events` has
exactly one entry per string of the request `events`. Each entry has every
entry member of the claimed minor, none omitted: `well_formed`, `read_as` and
`signature`, and at minor 3 also `core`. `read_as`, `signature` and `core` are
`null` exactly when `well_formed` is `false`, and `core` is otherwise a core
identifier. `key_records` has one entry per record of the request
`key_records`, so it is `[]` for every request of the standalone category.
`carried` is `[]` for a request that holds no carrier: the validator refuses a
carrier in every standalone shape except `standalone-carried`. At minor 3,
`cores` has a member for the core of each well-formed entry. A report that
breaks this is not a check report of that request, so it fails the fixture
before the harness compares any expectation, whatever its other members
hold.

### Procedure `store`

A reader claim with `retains: true` (`TRZ-CNF-016`) states that the reader
stores the events that it reads. The procedure tests this through the
reader's own command, the command of procedure `read`. It adds no command.

The procedure runs each `standalone-retention` fixture of the effective
reader selection (procedure `read`, "The effective selection of a reader
claim"). In this revision, a `standalone-retention` fixture applies to a
claim of minor 2 only: its events have a type that the catalog of minor 2
does not hold.

For each fixture, the harness creates a new empty directory, the **store
location**, and makes two calls of the reader command. Each call is a new
process.

1. **Call 1: read and retain.** The request is the check request of
   procedure `read` for the fixture's `events` (each string is the JCS bytes
   of one member, in fixture order; `keys` is `{}`; `key_records` is `[]`;
   no `anchors` and no `writer_context`), with one more member, `"store":
   <path of the store location>`. The reader reads the events as for every
   check request and keeps each event that it retains in the store location,
   by its own retention path. It writes the check report of its claimed
   minor.
2. **Call 2: load.** The request is `{"load": <path of the store location>}`.
   It holds no event. The reader writes `{"events": [<string>, …]}`: each
   string is one event that the reader retained in call 1, as it retained it.

The store location is the only state that the two calls share. The harness
does not change it between the calls. The second request holds no event, so
the output of call 2 is not a copy of its input: it comes from what the
reader retained when it read the events.

**Pass.** Both calls exit with status 0, and:

- the output of call 1 is a check report of the claimed minor, as procedure
  `read` defines it ("Pass": every member of the minor, and exactly one entry
  per string of the request). Its `events`, `order`, `gaps`, `conflicts` and
  `carried` equal the members of the same names of the fixture's `outcome`
  (`gaps` and `conflicts` sorted by their JCS bytes), and its `key_records` is
  `[]`;
- the output of call 2 is one JSON object with exactly the member `events`,
  an array of strings, and each string parses as one JSON object in the
  closed JSON domain (`TRZ-FAM-017`);
- the harness compares the JCS bytes of each whole event, `sig` and every
  other member included, not only the canonical core: the sorted list of the
  JCS bytes of the events of call 2 equals the sorted list of the JCS bytes
  of the fixture's `events`.

A reader that reads an event and then drops it, adds an event, changes a
payload, or drops or changes a `sig` in its store fails the fixture. Member
order and whitespace inside a string take no part, because the harness
compares JCS bytes.

### Procedure `write`

The writer runs as a command that reads one JSON **write request** from
standard input and writes the bytes of one event to standard output.

The procedure uses no reader command of the IUT, so a writer-only
implementation runs it. The harness judges the claim with its own independent
checker, as "Writer verdicts" in §12 states.

**Write input.** The write input of a fixture is its `input`, with this
substitution. When the claim declares `namespaces`, the harness replaces the
namespace of an application type with the first namespace that the claim
lists. It also renames the `ext` key equal to the replaced namespace to that
declared namespace. A protocol type and every other `ext` key stay unchanged.
When the claim declares no `namespaces`, the input goes unchanged, and the
namespace verdict is a `not-evaluated` that does not fail the claim.

**The minimal input.** Every claim's corpus also holds the **minimal input**,
under the fixture id `write-minimal-application-type` (category `standalone`,
shape `standalone-event`). It is the `input` of
`standalone-minimal-five-members-valid` with its `type` set to
`<namespace>:a`. `<namespace>` is the namespace that the substitution above
uses, or `com.example` when the claim declares no `namespaces`. The minimal
input has no `sig`. It keeps an eligible application-type write for every
namespace declaration that the check `namespaces` accepts, also when the
longer fixture types exceed 128 characters after the substitution.

**Claim checks first.** Before it sends any write input, the harness runs the
two checks of the claim ("Writer verdicts" in §12): `namespaces` on the
declared `namespaces`, when the claim declares them, and intent on the
declared `defines_types`. When either verdict is `fail`, the claim fails
before any input is built. The harness builds no write input, no minimal
input and no effective selection, and it runs no write. The failed pairs are
the (`writer`, fixture) pairs of the **candidate corpus**: each fixture that
the `writer` row of "Fixtures per role" selects, before the substitution and
the eligibility filter. Each of these pairs has the outcome `fail` in
`results`, for each of its requirements, as "The result report" states. The
minimal input `write-minimal-application-type` has no entry in `results`.
The code of the failing claim check is in the `writer` member of the report,
which holds only the entries of the claim checks. Because `results` holds a
`fail`, the report's `verdict` is `not-conformant`.

Every other way in which a writer claim fails also leaves a `fail` in
`results`. A failing writer verdict on the bytes that `write` returns, and a
failed pass condition of this procedure, fail that write's pair. The
candidate corpus is never empty, so a failed claim check always gives at
least one `fail`.

**Eligibility.** The harness sends a write input only when it is eligible: no
writer verdict of a check that depends on the input and applies to the claim
fails for it at the claimed minor. These checks are the standalone rules, the
annotation check, membership, namespace and the version suffix. Eligibility
does not use the intent verdict. A `not-evaluated` verdict does not exclude an
input. The
harness does not run a fixture whose write input is not eligible, and the
report has no entry for that (role, fixture) pair. The minimal input makes
sure that each claim that passes the claim checks has at least one eligible
write input with an application type.

**Write request.** `{"event": <object>, "sign": <label> | null}`. `event` is
the write input without its `sig` member. `sign` is the label of the test
key whose public key the fixture's `sig.key_id` names, or `null` when `input`
has no `sig`.

**Pass.** The output parses as one JSON object, and:

- the output without its `sig` member equals `event`;
- when `sign` is `null`, the output has no `sig`;
- when `sign` names a key, the output's `sig` is the closed container of
  `TRZ-ENV-037`: exactly the members `alg`, `key_id` and `value`. Its `alg`
  and `key_id` equal those of the fixture's `sig`. Its `value` is in the wire
  profile of PROTOCOL.md §17.2.4 for that `alg` (unpadded base64url of 64
  bytes, scalars in range, low-S for `es256`) and verifies over the event's
  signed core (PROTOCOL.md §4.7) with that key. The harness does not compare
  `value` to the fixture's value, because an `es256` signature can differ
  between correct signers;
- the harness's independent checker finds no failing writer verdict of a check
  that applies to the claim in the output bytes, with the catalog of the
  claimed minor and the writer context that the claim declares. A
  `not-evaluated` verdict fails the fixture only for a check whose context the
  claim declares.

The writer selection takes only fixtures that pass the standalone rules with
no invalid signature, so every output that passes is a well-formed standalone
event.

### Procedure `submit`

The harness acts as a producer on the event path. The procedure covers one
event (`input`) or an ordered list of events (`inputs`).

**Preconditions.** `seed` with these members. The fixture's `broker_time` is not in the seed: it is an instant for
the control `clock`.

- `broker`: `broker_id`, `domain` and `base_url` of the corpus broker,
  `generations` `["v1"]`,
  `supported_algs` from the fixture's `supported_algs` or
  `broker_supported_algs` (default `["ed25519", "es256"]`),
  `require_signatures` `true` for the `signature` category, so that the broker
  verifies every producer signature it receives, and `false` for every other
  category, and `schema_minor`.
- `authority`, when the fixture states a part of it: `keys.authority` from the fixture's `authority_key`,
  `authority_actor_id` from the member of that name or its default below, and `attestations`.
- `principals`: the first event's `actor.id` and `actor.kind` and its
  `context.host_id`, in state `pinned`, with the fixture's key: `key_record`,
  `carrier_key`, `public_key` (re-shaped as in `read`), else `authority_key` when
  this actor is the domain authority principal, else no key. The domain authority
  principal is the fixture's `authority_actor_id`, or `01JADZATHRTY00000000000000`
  when the fixture has an `authority_key` and no `authority_actor_id`. The
  broker principal has no key here: its key comes from `attestations`. For a
  standalone carrier, the principal is the carrier's actor. The `delegation` of the
  principal has each kind of `human`, `service` and `device` that the `on_behalf_of` of
  one of the submitted events names. A missing grant is thus never a second defect of a
  fixture. For example, the bridge of
  `event-schema-external-fact-missing-bridge-context-rejected` has the grant `service`.
  The `on_behalf_of` of the inner event of a carrier gives no kind: it is a claim
  (`TRZ-ENV-044`). The `key_epoch` of the principal is 1. No fixture of this procedure
  that has the result `accept` needs another epoch, and a refusal for an error of the
  event itself comes before each check of this state (`TRZ-ACC-004`, item 6).
- `credentials`: the label `subject`, active, for that principal and host.
- `registry`: from the fixture's `registry_before`, when it has one: one entry with the members of its `key`, and
  its `stream_id`, `state`, `last_epoch` and `last_seq`. A `reservation` gives an entry in the same way. An `entry` or
  a `reservation` that is `null` gives none. When the fixture has no `registry_before`, the
  harness derives one live entry for the event's stream, keyed by the
  principal, its host and a `store_label` (the `store_label` of a
  `stream.start` payload, else `default`): `last_epoch` the event's
  `stream_epoch` and `last_seq` its `producer_seq` minus 1. A `stream.start`
  at `(1, 1)` gets no entry. A `stream.start` at `(e, 1)` with `e` above 1 gets
  `last_epoch` `e − 1` and `last_seq` 1.
- `acceptance_index`: from the fixture's `acceptance_index_before`, when it has one. Each entry names the event of
  `input` or `inputs` with the same `event_id`, which is then in `envelopes`. `result` is `accepted`, and `broker_time`
  is the first instant of the clock when the entry states none.
- `groups`: each `group` routing target of the event, with the principal as
  its only member.

**Messages.** For each event, in order: `POST <base path>/v1/events` with
`Authorization: Bearer {{credential:subject}}`, `Content-Type:
application/json`, and the JCS bytes of the event as the body.

**Observations and pass.** Every event before the last must get the accepted
answer below. The last response decides:

| `expected` | Pass when the last response is |
|------------|-------------------------------|
| `accept` | `200` with `result: "accepted"`, `ack: "persisted_local"`, `replayed: false`, and `event_id`, `stream_id`, `stream_epoch` and `producer_seq` equal to the event's (HTTP-BINDING.md §6.3) |
| `dedup-noop` | `200` with `result: "accepted"`, `replayed: true` and the event's `event_id` |
| `reject` | a refusal with the error body of HTTP-BINDING.md §5.2 (with the event's `event_id` when the body states one), matched to `reject_reason` by the rule below |

**Matching a refusal.** The harness maps `reject_reason` to an expected
`error`. It uses the first of these rules that applies, in this order. An alias thus has
precedence, also when the specification writes the reason as a code span. For example,
`control_event_unsigned` of `event-schema-stream-start-unsigned` is in `event-schemas.md`,
and the expected `error` is `sig_missing`.

1. **Key-record fixture.** A fixture of "Key-record fixtures" below passes
   only when the IUT refuses the seed.
2. **Alias.** The validator names a bad producer signature with its own
   reasons. `producer_signature_invalid`, `signature_invalid`,
   `signature_scalar_out_of_range` and `signature_high_s` map to the expected
   `error` `sig_invalid`, and so does `key_id_mismatch` in the `signature`
   category, where it is a defect of the event's own `sig`.
   `control_event_unsigned` maps to `sig_missing`. `invalid_actor_kind` maps to
   `envelope_unparseable`, because `actor.kind` is a binding member (`TRZ-ACC-001`).
   `identity_revision_unsigned` maps to `sig_missing`, and `sig_key_id_malformed`
   maps to `sig_invalid`: the broker finds both in Phase A.
   `attestation_artifact_unsigned` maps to `attestation_form_invalid`, because the
   inner `sig` is a member of both closed forms (`TRZ-FAM-117`, `TRZ-FAM-120`).
   `identity_revision_not_exactly_one_op` maps to `identity_revision_form_invalid`
   (`TRZ-FAM-088`).
3. **Wire code.** `reject_reason` is a wire code when PROTOCOL.md,
   HTTP-BINDING.md or `event-schemas.md`, at the specification revision of the
   run, writes it as a code span or shows it as the value of an `error` member
   (for example `presence_invalid_state` in HTTP-BINDING.md §6.3). The expected
   `error` is `reject_reason`.
4. **No code of its own.** For any other `reject_reason` of an `envelope` or an
   `event-schema` fixture, the specification states no code for the broken rule. These fixtures have
   `schema_major` 1, so `TRZ-ACC-002` does not apply. When
   a binding member of the event is missing or does not have its form (PROTOCOL.md §9),
   the expected `error` is `envelope_unparseable` (`TRZ-ACC-001`). Otherwise it is
   `envelope_invalid` (`TRZ-ACC-003`). For example, `envelope-missing-event-id` has
   `envelope_unparseable`, and `event-schema-message-bodyless` has `envelope_invalid`.

The expected status and phase follow from the expected `error`. A code of a
row of HTTP-BINDING.md §5.3 has the status and the phase of that row (Phase A
for the `401`, `403` and `409` submission rows). Any other code is a content
refusal: status `422` and phase `B` (PROTOCOL.md §9, `TRZ-ACC-003`). No fixture
accepts two pairs.

The harness then forms the expected error body, with these members and no other:

- `error` and `phase`: the expected ones;
- `event_id`: the event's, but not with `unsupported_schema_major` or
  `envelope_unparseable` (HTTP-BINDING.md §5.2);
- `replayed`: `false`, only for status `422`, because the submission is the first one
  of the event.

The refusal passes when its status is the expected one and its body passes the rule
"Error bodies" of "Response comparison" against this body. For example,
`envelope-missing-event-id` expects `400` with
`{"error": "envelope_unparseable", "phase": "A"}`. The same response with an
`event_id`, a `replayed` or a `missing` member does not pass.

**Carriers and the claimed minor.** A `standalone-carriage` fixture states the
answer of a broker that supports the carrier minor, the carrier's own
`schema_minor` (§12). Row 5 uses the catalog of the carrier minor
(`TRZ-FAM-247`). A broker that supports carriers refuses a carrier whose
`schema_minor` it does not support with `carrier_minor_unsupported`
(`TRZ-FAM-249`). So for a claim whose highest `schema_minor` is 2, the harness
expects this refusal for every fixture with a carrier at `schema_minor` 3,
whatever its `expected`. `http-submit-carrier-minor-unsupported` tests the same
rule for every claim of minor 2 or more, with a carrier at `schema_minor` 99. It
does not apply to a claim of a lower minor. A fixture with a
carrier at `schema_minor` 2 applies to a claim of minor 2 and to a claim of
minor 3. A claim of minor 3 therefore runs both carrier minors, and it gets
both columns of the carriage table (`TRZ-FAM-247`) from the same inner bytes: for
example `accept` for `standalone-carriage-key-succession-payload-broken-minor-2`
and `inner_event_malformed` for
`standalone-carriage-key-succession-payload-broken-minor-3`. For a claim whose highest
`schema_minor` is below 2, every carrier is outside the broker's allowed types
(`TRZ-CNF-006`, `TRZ-FAM-012`): the harness expects the refusal
`type_not_allowed_for_kind` for every `standalone-carriage` fixture, whatever
its `expected`.

**Direct submission and the claimed minor.** A broker judges a directly
submitted full event of type `key.succession` by the catalog of the highest
minor that it supports and that is not higher than the event's own
`schema_minor` (`TRZ-FAM-250`). The three fixtures of the type have these
results:

| Fixture | Event's minor | Claim below minor 3 | Claim of minor 3 or more |
|---|---|---|---|
| `event-schema-key-succession-minor-3-valid` | 3 | `submit`: `type_not_allowed_for_kind` | `submit`: `accept` |
| `event-schema-key-succession-payload-invalid-rejected` | 3 | `submit`: `type_not_allowed_for_kind` | `submit`: `envelope_invalid` ("No code of its own") |
| `event-schema-key-succession-minor-2-rejected` | 2 | `submit`: `type_not_allowed_for_kind` | `submit`: `type_not_allowed_for_kind` |

For a claim below minor 3, the harness uses this result instead of the fixture's
`expected` and `reject_reason`.

**Key-record fixtures.** A `signature` fixture is a key-record fixture when it
has no event, or when its `key_record` is not a valid record of the closed
profile of PROTOCOL.md §17.2.4. The harness judges the record from its public
members: the `alg` is a v1 algorithm, the `public_key` is in that algorithm's
encoding (for `ed25519` a canonical point that is not of small order; for
`es256` a compressed point on the curve with an in-range `x`), and the
`key_id` equals the content-derived `key_id` that the harness recomputes from
`alg` and `public_key`. A broker judges such a record when it pins it, so a
`seed` that the IUT refuses with `refused` is the refusal. For example,
`sig-key-id-mismatch-rejected` states a record whose `key_id` is not derived
from its key: a correct broker refuses the seed. In
`sig-container-key-id-mislabeled-rejected`, the record is valid, the seed
succeeds, and the submission is refused. A key-record fixture with an event
sends no message after a refused seed. A fixture with no event sends no
message. Its seed has the derived `broker` and one principal: the corpus agent
`01JADZAGENTAKM4P6R8S0V2W4X` of kind `agent` on the corpus host
`01JADZH0STAKM4P6R8S0V2W4XR`, in state `pinned`, with the fixture's
`key_record`. It passes `accept` when the seed succeeds, and `reject` when the
seed is refused.

When the fixture states `registry_after`, the harness reads the registry with
the control `inspect` after the last response and compares the entry of the
event's stream with it.

### Procedure `exchange`

The harness replays an `http-exchange` fixture as plain HTTP requests
(§11).

**Preconditions.** `seed` with `broker` from the fixture's `broker`, by the table of its members; `registry`,
`acceptance_index`, `envelopes`, `deliveries` and `projection` from the members of these names; `credentials` with the
credential members of each entry of the fixture's `credentials`; and the mint script of the fixture. `principals` has
one entry for each pair of `actor_id` and `host_id` in the fixture's `credentials`, with its `actor_kind`, its
`principal_state` as `state`, and its `key_record`. `credential` for every declared label.

**Messages.** For each step, in order:

- The harness sets the clock (see "Clock").
- A step `{retention: {history_floor_recv_seq}}` is not a request. The harness
  applies it as a second seed, `{"broker": {"history_floor_recv_seq": n}}`.
- A step `{transient: <code> | null}` is not a request. The harness applies it
  as a second seed, `{"broker": {"transient": <code> | null}}`. The table of the members
  of `broker` gives the meaning.
- Otherwise the harness sends the step's `request`: `method`, `path`,
  `headers` (with credentials substituted), and the body: the JCS bytes of the
  named `envelope` (with `pad` applied first), the JCS bytes of `body`, or the
  UTF-8 bytes of `body_text` (with the spaces of `pad` at its end). With `content_length`, the harness sends that
  `Content-Length` and stops sending the body once the response arrives.
- A step with `lost: "before-commit"` is not sent. A step with
  `lost: "after-commit"` is sent, and its response is read and not compared.

**Observations and pass.** Each response passes the rule "Response
comparison", after the placeholders are bound. After the last step, the harness reads `inspect` for
the members of the fixture's `after` and compares them. The fixture passes
when every comparison holds.

### Procedure `enroll`

The harness acts as the enrolling client on the enrollment channel
(HTTP-BINDING.md §9). The procedure runs an `enrollment-transcript` fixture
directly, and an `http-enrollment` fixture through the transcript that it
names.

**Which transcripts run.** A transcript runs, directly or through an
`http-enrollment` fixture, only when all of these hold. Otherwise the
transcript, and every `http-enrollment` fixture that names it, is `attest`
for `broker`:

- no `EnrollStatusResponse` of it answers `approved` or `committing`. Those
  answers show the broker's background work between two polls, and no
  control fixes when that work advances (for example
  `enrollment-pending-approval-then-committed` and
  `http-enroll-pending-approval-then-committed`);
- its first channel message opens an exchange: `EnrollHello`, `EnrollRequest`,
  `HostEnrollRequest` or `CredentialRequest`. A transcript that starts with a
  status poll asks about a committed record whose earlier exchange it does not
  carry, and the seed cannot create a committed record with its stored result
  (for example `http-recover-lost-status-response`);
- it states no `crash_after` (a broker crash at a named state) and no
  `record_state_before` (an enrollment record that exists before the
  transcript);
- every broker → client channel entry is the answer of an exchange (see
  "Exchanges"), and no out-of-band entry follows the last exchange. A
  transcript that ends in a decision and a result that no request asks for
  (for example `enrollment-tokenless-offhost-host-proposal-requires-decision`)
  has no observation path over the binding.

A transcript runs directly, without an `http-enrollment` fixture, only when
also every client → broker channel message except the last is followed by a
broker → client channel message. A transcript in which an answer is lost needs
the carriage of a lost response, which only an `http-enrollment` fixture
states; otherwise the direct run is `attest` for `broker`. The
`http-enrollment` fixtures carry the lost answers, the recoveries and the
re-issuance paths of the transcripts they name, so those behaviours are
observed through them.

**Generations.** For an `http-enrollment` fixture, the seed's
`broker.generations` is the fixture's `broker.generations`. For a transcript
run directly, it is `["v1", "v1.1"]` when the transcript's `reissue_path` is
`v1.1`, else `["v1"]`. A directly run `CredentialRequest` or `CredentialProof`
goes to the path of the `reissue_path` generation (`v1` when the transcript
states none), and its answer has that generation's closed shape.

**Preconditions.** `seed` with `authority` (the transcript's `keys`, `anchor`,
`pin_before` (see "A pin that changes" below), `token_uses_before`,
`credentials_before`, `owned_keys` and `reserved_keys`, each when present: the keys that an existing principal owns
for good and the keys that a pending rotation reserves), `keys` with the
test key that the transcript's `keys.broker` names, the transcript's
`attestation_status_max_age`, `enrollment_expiry` and `host_decisions_allowed` in `broker`, the
enrollment policy in `broker.enrollment_policy` (the `policy` of the
transcript's first `EnrollChallenge`: its `allowed_algs`, `token_required`
and `approval_required`; omitted when the transcript has no `EnrollChallenge`,
because a status poll or a re-issuance states no policy), the mint
script of the transcript's broker messages, and `credentials` from the
`http-enrollment` fixture or, for a transcript run directly, one label
`runner` of kind `runtime` (loopback) or `enrollment-secret` (off-host), state
`valid`.

**Enrollment inputs.** The harness compares each message of the broker exactly, but a broker cannot compute five of its
values. It gets three from the domain authority, and selects two by its own policy. The harness gives these five to the
broker in `broker.enrollment_inputs`:

| Member | Message that has it | Why the broker cannot compute it |
|---|---|---|
| `broker_attestation`, `attestation_status`, `root_chain` | `EnrollHelloResult`, `EnrollChallenge`, `CredentialChallenge`, `EnrollStatusChallenge` | The domain authority signs them |
| `expires_at` | `EnrollChallenge`, `CredentialChallenge`, `EnrollStatusChallenge` | The broker selects the lifetime of a challenge |
| `poll_after` | `EnrollPending` | The broker selects the time of the next poll |

All other values follow from the seed, the clock, the mint script and the request. For example, the `expires_at` of an
`EnrollPending` is no input: it is the `broker_time` of the first challenge plus `enrollment_expiry`
(PROTOCOL.md §17.2.1). `broker_time`, `pinned_at` and `issued_at` are the instant of the frozen clock at the action; a
stored result keeps its own. A `key_epoch` comes from the pin at the commit. The broker makes each `broker_sig` with the
key in `keys`.

The `host_id` of a `loopback` challenge is the broker's own host. For a `loopback` transcript with an `EnrollChallenge`,
the seed thus has the `host_id` of the first one in `broker.host_id`, and the mint script does not have this value.

The inputs are state, not a script, because one attestation serves many messages, and a lost or refused request must not
use it up. A message that the broker makes takes the values that are current at that time. The harness sets the inputs
by these rules:

1. **At the start.** The first `seed` has the `broker_attestation`, `attestation_status` and `root_chain` of the first
   message of the transcript that has them. When no message has them, it has those of the `EnrollHelloResult` of
   `enrollment-offhost-preflight-happy-path`, which are for the same broker key. The broker needs an attestation before
   its first message: its TLS certificate has the attested key (`TRZ-HTTP-065`).
2. **Before a request.** This rule applies when the step consumes an exchange (see "Exchanges" below) and the paired
   answer is a message of the table, also when this answer is lost. The harness sets the clock, sends a second seed,
   opens the connection when it is new, and sends the request. `enrollment_inputs` has exactly the members of the table
   that the paired answer has, with their values.
3. **Before a decision.** Before it hands over an `enrollment.decision`, the harness sets the clock (see "Out-of-band
   entries" below). When a later message of the transcript has a `broker_attestation`, the harness then sends a second
   seed: `enrollment_inputs` has the `broker_attestation`, `attestation_status` and `root_chain` of the first such
   message. Then it uses `deliver`.
4. **No change.** Each other step changes no input. Thus a step with a carriage refusal, a `503` or the `404` of a
   generation probe changes none.

`broker_attestation` is also the authority of the broker itself. The broker adds each attestation that the inputs give
it to its attestation history (`authority.attestations`); the same artifact two times is one attestation. A second seed
replaces `enrollment_inputs`, but removes nothing from this history. At each action, the broker selects the effective
attestation at the instant of the clock (PROTOCOL.md §17.2.3). In
`enrollment-direct-commit-after-attestation-expiry-rejected`, the attestation expired before the commit, so the broker
refuses with `authority_invalid`.

**A pin that changes.** The pin of a transcript applies at the commit: it is `pin_at_commit` when the transcript states
it, else `pin_before`. When `pin_before` is `suspended` or `retired`, a broker can refuse the opening request
(PROTOCOL.md §17.2), but the transcript has a challenge. The harness thus makes the change after the challenge:

- The first `seed` has `pin_before` when its state is `pinned`. Otherwise it has the pin before that change:
  `pin_before` with the `state` `pinned`, its `history_key` as `key`, its `history_epoch` as `key_epoch`, and no history
  members.
- When the pin at the commit is different from this pin, the harness sends the second seed
  `{"authority": {"pin_before": <the pin at the commit>}}`. It does this after it sets the clock for the first proof,
  and before it sends this proof. From then on, this is the pin.

For example, in `credential-reissue-refused-while-suspended`, the broker makes the challenge while the pin is `pinned`
at epoch 1, and refuses the proof with `principal_suspended`.

These are the walks of four cases:

| Case | Steps |
|---|---|
| `enrollment-pending-commit-under-renewed-attestation-accepted` | The broker answers the proof with `EnrollPending` at 12:00:06, under the first attestation. The harness sets the clock to 12:00:12, the `pinned_at` of the later result. It seeds the renewed attestation, which starts at 12:00:10, and delivers the decision. The broker finds the renewed attestation effective, commits, and stores the result with `pinned_at` 12:00:12. `deliver` returns. The status challenge is at 12:00:13, and the response at 12:00:14 has the stored result. With the first attestation alone, which expired at 12:00:09, the broker does not commit. |
| `http-enroll-transient-refusal-then-identical-proof` | The harness sets the inputs before the `EnrollRequest`. The `503` and the repeated proof change no input. |
| `http-reissue-lost-result-identical-retry` | The harness sets the inputs before the `CredentialRequest`. The first proof commits, and its result is lost. The retry gets the stored result: the broker makes no new message, and thus uses no input and no value of the mint script. |
| `credential-reissue-v11-authority-revision-between-challenge-and-proof` | `pin_before` is `suspended` at epoch 2, so the first seed has the pin `pinned` at epoch 1, and the broker makes the challenge. The harness then seeds `pin_at_commit`, `pinned` at epoch 3, and sends the proof. The commit reads the new pin, so the result has the `key_epoch` 3. |

**Connections.** The channel of the transcript decides the transport: a
connection to the IUT's local socket for `loopback`, a TLS 1.3 connection to
the off-host endpoint for `offhost`. Each `conn` label names one connection;
an entry without `conn` uses `c1`. The harness opens a connection at the first
entry that names it.

**Messages.** For an `http-enrollment` fixture, the steps state each request
and response, as in `exchange`; a `message` names the transcript entry whose
`body` the harness sends, and a response `message` names the entry whose
`body` the response must equal. A step `{transient: <code> | null}` is applied as in
`exchange`. A step answered with `503` consumes no exchange. For a transcript run directly, the harness
derives the steps: for each client → broker entry in order, a `POST` to the
path of HTTP-BINDING.md §9.2 for the entry's `name`, with `Content-Type:
application/json` and, except on `hello` (`TRZ-HTTP-089`), `Authorization:
Bearer {{credential:runner}}`, on the entry's connection. The next broker →
client entry is the expected `200` answer. The transcript's own refusal (`expected: reject` without
`client_abort`) is the answer to its last unanswered message: status and
`error` of HTTP-BINDING.md §9.5 for `reject_reason`. An `EnrollToken` entry is
not sent; it is inside the request that carries it. An `enrollment.decision` or
`authority.attestation` entry is handed to the IUT with `deliver` at its
position.

**Transcript actions in both branches.** The harness walks the transcript and
the steps together:

- **Exchanges.** For each message name `M`, the harness lists the exchanges
  of the transcript in order: each client → broker entry named `M`, paired
  with its answer, the first broker → client channel entry after it and
  before the next client → broker channel entry, when there is one. A step
  that names `M` sends the body of the next exchange of `M` that no step has
  consumed. A step consumes that exchange when its expected response is a
  `message` (which must equal the paired answer), when the step is `lost`
  (the harness compares nothing, and the paired answer is consumed with the
  exchange), or when the expected response is the transcript's own refusal. A
  step answered with a carriage refusal (`401`, `404`, `405`, `413`, `415`,
  a `503`, or a `400` for a body that is not a message) or by the `404` of a
  generation probe consumes nothing, so the next step that names `M` sends
  the same body again. In `http-reissue-v11-falls-back-on-v10-broker`, the
  probe on `/enroll/v1.1/credential_request` and the request on
  `/enroll/v1/credential_request` carry the same `CredentialRequest`. In
  `http-enroll-carriage-refusals` and `http-enroll-unauthenticated`, every
  refused `EnrollRequest` step carries the one `EnrollRequest` entry, and the
  step that is answered `200` consumes it. In
  `http-reissue-lost-result-identical-retry`, the `lost` first proof consumes
  the first `CredentialProof` exchange and its result, and the retry is
  compared with the second result.
- **Out-of-band entries.** Before it sends a step, the harness hands the IUT,
  with `deliver` and in transcript order, every `enrollment.decision` and
  `authority.attestation` entry that precedes the step's entry in the
  transcript and that it has not handed over yet. It first sets the clock to
  the entry's `at`, when stated. For an `approve` without an `at`, it sets the clock to the
  `pinned_at` of the first later `result` for the same `enrollment_id`, when there is one: this
  result reports the commit that the decision permits. For each other entry without an `at`, it
  sets the clock to the default of `messages[].at` (§9). `deliver` returns after the broker
  finished all work that the entry permits. Thus, when the decision passes its checks, the commit
  occurs at this instant.
- **Activation.** When the transcript states `activation_at`, the credential
  of the transcript's result is first used at that instant. Before the first
  step whose answer states a `broker_time` at or after `activation_at`, the
  harness sets the clock to `activation_at` and sends one stream-registry read
  (X4, HTTP-BINDING.md §7), `GET <event path base>/v1/streams/default`, with
  `Authorization: Bearer` and the `transport_credential` of the transcript's
  result. The harness does not compare that response; the use itself
  activates the record.

`lost: "connection-closed"` means: the harness sends the request, waits until
the response arrives, and closes the connection without using the response. The
broker has thus processed the request before the next clock, seed or
connection. `lost: "undefined-response"` means: the harness sends the request
and reads and discards the response; the connection stays open.

**Pass.** Every response passes the rule "Response comparison". After the
last step, `inspect` reports the `enrollment` record state equal to the last
entry of `states` (when the transcript states `states`) and `credentials`
equal to `credentials_after`. A transcript with
`client_abort: true` is not selected for `broker`.


### Procedure `enroll-client`

The harness acts as the broker of the enrollment channel; the IUT is the
enrolling client. The procedure runs the transcripts that the `client`
selection takes: every `accept` transcript and every `reject` transcript with
`client_abort: true`. A transcript whose first channel message does not open
an exchange (`EnrollHello`, `EnrollRequest`, `HostEnrollRequest` or
`CredentialRequest`), or that states `crash_after` or `record_state_before`,
is `attest` for the client roles: it starts from a client state (a pending
recovery of an earlier enrollment) that the control `start` does not create,
for example `enrollment-status-fresh-challenge-after-consumed-accepted`.

**Actions without a cause.** `start` causes the first request of a client. An answer, or the loss of an answer, causes
each later one. Some transcripts show the messages of a broker, and state no cause for an action of the client. The
protocol does not require such an action, so a correct client can omit it. A transcript is thus also `attest` for the
client roles when one of these rules applies:

| Rule | Transcripts |
|---|---|
| **A status exchange after a final answer.** On the same connection, an `EnrollStatusRequest` follows an `EnrollResult`, or an `EnrollStatusResponse` with a state other than `pending`, `approved` or `committing`. | `enrollment-activated-before-record-deadline-never-expires`, `enrollment-committed-unactivated-expires-at-record-deadline`, `host-enrollment-expired-unactivated-credential-revoked`, `enrollment-pending-approval-then-committed`, `enrollment-lost-result-recovered-via-status` |
| **A second re-issuance.** A `CredentialRequest` follows a `CredentialResult`. | `credential-reissue-concurrent-two-proofs`, `credential-reissue-fresh-nonces-supersede` |
| **A result that no request asks for.** A broker → client channel message does not follow a client → broker channel message. | `enrollment-pending-commit-before-attestation-expiry-accepted`, `enrollment-tokenless-offhost-host-proposal-requires-decision` |
| **A lost answer on an open connection.** A client → broker channel message has no answer, is not the last one, and the next channel message names no new connection. A client must recover the lost answer to an `EnrollProof` on a new connection (`TRZ-HTTP-098`), and the transcript shows none. | `enrollment-lost-result-recovered-via-status` |

Other transcripts of this procedure observe the same abilities of a client:

- the status exchange after an `EnrollPending`: `enrollment-pending-commit-under-renewed-attestation-accepted` and
  `enrollment-approval-at-record-deadline-commits-nothing`;
- the recovery of a lost result on a new connection:
  `enrollment-offhost-fresh-preflight-on-second-connection-accepted`;
- a lost re-issuance result: `credential-reissue-lost-result-retry` and
  `credential-reissue-v11-lost-result-retry-identical`.

**Preconditions.** The harness sets the clock to the transcript's `client_time` before `seed` ("Order of a run").
Then `seed` with the client's anchor (`authority` with the
transcript's `anchor`, `client_anchor_epoch` and `client_current_root`, each when present, and in `keys` the
transcript's `KeyRecord` of the role `anchor` and of the role `client_current_root`), the
transcript's `attestation_status_max_age` in `broker`, its
pre-enrollment credential (see "The pre-enrollment credential" below), its key
(`keys` with one test key: the one that the `key` of the first request names, or the `sig` of the first
`CredentialProof` when that request has no `key`, or `keys.candidate` when the transcript has neither), its request (`enrollment_request`),
and the mint script of the client messages (see "Minted values": the client
nonces `nonce_c`, `nonce_h` and `nonce_s`). The harness listens on a local socket (`loopback`) or a TLS
1.3 endpoint (`offhost`), and passes that location to the IUT in `seed` as
`broker.enrollment_url`. The TLS server key is the transcript's `tls_key` when
the transcript states one (a relay that terminates TLS, whose key differs
from the attested `broker_key`), else the broker key of `keys.broker`.

**The pre-enrollment credential.** A transcript states no pre-enrollment credential, so the harness derives it from the
`channel`. `credentials` has one label, `runner`: `{"kind": "runtime", "state": "valid"}` for `loopback`, and
`{"kind": "enrollment-secret", "state": "valid"}` for `offhost`, as in `enroll`. The seed holds no value. When the
harness calls `credential` for `runner`, before `start`, the client selects a value, returns it, and uses it as the
credential that it received out of band (HTTP-BINDING.md §9.4). "Pass" below states which requests carry this value and
which have no `Authorization` header. Two examples:

- `enrollment-clock-skew-rejected` (`loopback`): `runner` is `runtime`. The first request is the `EnrollRequest`, and it
  carries the value. The harness answers with the challenge, and the client refuses it with `clock_skew`.
- `enrollment-offhost-fresh-preflight-on-second-connection-accepted` (`offhost`): `runner` is `enrollment-secret`. The
  `EnrollHello` on `c1` carries no `Authorization` header. The first request after the preflight is the `EnrollRequest`,
  and it carries the value. On `c2`, the new `EnrollHello` again carries none, and the requests after it carry the same
  value.

**The request.** `enrollment_request` says which enrollment the client starts. The harness takes it from the first
`EnrollRequest`, `HostEnrollRequest` or `CredentialRequest` of the transcript: `message` is the name of that message,
and `requested_at`, `actor_kind`, `actor_id`, `host_id`, `host` and `token` are its members of these names, each when
present. `generation` is present only for a `CredentialRequest`. It is the newest enrollment generation that the client uses in
this run: `v1.1` when the transcript's `reissue_path` is `v1.1` or the transcript states `v11_probe`, else `v1`. The
client sends its first request on the path of this generation, and never uses a newer one, also when it supports one.
Thus `credential-reissue-v11-client-falls-back-on-v10-broker` has `v1.1`: the client tries `v1.1`, gets the `404` of
the probe, and repeats the request on `v1`. `credential-reissue-v1-path-legacy-shapes-from-v11-broker` has `v1`: the
client acts as a v1.0 client and sends its first request on `v1`.

The client sends the given `requested_at` and does not take it from its clock: the transcripts state an instant before
`client_time`, which is the time of the answer. The client computes the other members of the message: its key and its
nonce. Its later messages have only values of the seed, the mint script and the messages before them, and its
signatures. Thus a client needs no inputs as in "Enrollment inputs" of `enroll`. A transcript that ends before such a
message (`enrollment-offhost-tls-relay-rejected`) gives `message` `EnrollRequest` and `actor_kind` `agent`, which the
client never sends.

**Example.** The seed of `enrollment-from-upgraded-anchor-advances-accepted`. The client was bootstrapped with the root
`authority` and holds the root `new_root` at epoch 2. A text in angle brackets stands for a value that this example does not repeat:

```json
{
  "broker": {"enrollment_url": "<the location of the harness>", "attestation_status_max_age": 86400},
  "credentials": {"runner": {"kind": "runtime", "state": "valid"}},
  "keys": {"candidate": "<the seed of the test key candidate, hex>"},
  "authority": {
    "anchor": "authority",
    "client_anchor_epoch": 2,
    "client_current_root": "new_root",
    "keys": {
      "authority": {"alg": "ed25519", "key_id": "__Ie16aOuOl4V413Plbjr9xWtG9dfwqaasBdfvCkCyA", "public_key": "84FibkHnAn6kMb_jAJ6UvdJadGvuxGiUjWw8fF3JpUs"},
      "new_root": {"alg": "ed25519", "key_id": "38mvwEkONy-tIvT9RFOIv0KY5_7OecYzJcTzeT8_zkI", "public_key": "vjtPldHYddcd0vrPbF5NpXwaLHnerZ4fxcO1wd5UwCI"}
    }
  },
  "enrollment_request": {"message": "EnrollRequest", "requested_at": "2026-09-07T12:00:00.000Z", "actor_kind": "agent", "token": "<the token of the EnrollRequest>"},
  "mint": {"nonce_c": ["QWdu3yFoeqq0qh3BsraRuQ"]}
}
```

The first request is the `EnrollRequest` with the value of `runner`. The harness answers with the
challenge. Its `root_chain` has two links: `new_root` at epoch 2, and the next root at epoch 3. The client compares the
first link with the `KeyRecord` that it holds, and verifies the second link with this key.

**Generations.** The seed gives the client the transcript's
`known_epoch_before` (its cached pin epoch, `null` for unknown) and the
transcript's `pin_before`. The harness serves the enrollment generations that
the transcript implies: `v1` and `v1.1` for `reissue_path` `v1.1`; only `v1`
otherwise. When the transcript states `v11_probe`, the harness answers the
client's first request, which must be `POST /enroll/v1.1/credential_request`,
with the probe's status and no body, and then serves the transcript on `v1`.
A client that sends its first `CredentialRequest` on `v1` fails such a
fixture.

**Lost answers.** When a client → broker entry of the transcript is followed,
after its broker → client answer, by a client → broker entry with an equal
`name` and an equal `body` (an identical retry, for example the
`CredentialProof` of `credential-reissue-v11-lost-result-retry-identical`),
the first answer is lost in the transcript. The harness answers the first
request with status `500` and no body, on the open connection: a response that
the binding does not define, so the result is lost and the connection stays open
(HTTP-BINDING.md §9.7). For a `CredentialProof`, the client can then take one of two
actions, and the harness accepts both:

- **The identical retry** (`TRZ-HTTP-102`), with the same bytes on the same
  connection. The harness answers it with the transcript's answer, and the fixture
  continues to "Pass" below.
- **A new re-issuance** (`TRZ-HTTP-148`): a `CredentialRequest` for the same
  `actor_id` and `host_id`, with the reserve nonce, on the path of the
  `reissue_path` generation. The fixture passes with this request. The harness
  closes the connections and compares no final state, because the transcript does
  not contain this exchange.

A `CredentialProof` with other bytes or on another connection fails the fixture. So
does a client that takes neither action within the time limit of the run.

**Transient refusal.** The harness runs `enrollment-token-happy-path` a second time,
after a `reset`. The pair passes when both runs pass. In the second run, the harness
answers the first `EnrollProof` with `503`, the body
`{"error": "temporarily_unavailable"}` and `Retry-After: 1`. The client can take one
of two actions (`TRZ-HTTP-150`), and the harness accepts both:

- **The identical message**, with the same bytes on the same connection, not
  earlier than 1 second of elapsed time after the harness sent the `503`
  (`TRZ-HTTP-149`). The harness answers it with the transcript's answer, and the run
  continues to "Pass" below.
- **A new exchange**: an `EnrollRequest` with the reserve nonce. The run passes with
  this request, as above.

An earlier repeat, an `EnrollProof` with other bytes or on another connection, a
status exchange, and no action within the time limit fail the run.

The harness does the same with `credential-reissue-v11-extended-result-epoch-learned`,
for a client that this fixture applies to. There, the first `CredentialProof` gets the
`503`. The client can repeat the identical `CredentialProof`, or send a
`CredentialRequest` with the reserve nonce on the `v1.1` path. A request on a `v1` path
also fails this run, because a `503` permits no fallback (HTTP-BINDING.md §9.2).

A third run of that fixture covers a message that opens an exchange. The first
`CredentialRequest` on the `v1.1` path gets the `503`, before any challenge. The client
can repeat the identical `CredentialRequest` on the same connection, or send one with
the reserve nonce, both on the `v1.1` path. The delay and the other failures are the
same as above. The fixture passes when its three runs pass.

**The reserve nonce.** For these runs, the mint script has one more fresh value
after the last value of `nonce_c`. Only a new exchange uses it.

**Lost connections.** When the client entry that follows a broker → client
answer travels on a connection that no earlier entry named, and is not an
identical retry, the answer was lost with its connection. The harness closes
the connection of the answered request without sending the answer. In
`enrollment-offhost-fresh-preflight-on-second-connection-accepted` (the
transcript of `http-recover-lost-result-new-connection`), the harness closes
`c1` instead of sending the `EnrollResult`. The client must then open `c2`, complete a fresh
preflight there, and recover the enrollment through a status exchange. A
client that resends the proof on `c2` fails the fixture, because its request
differs from the transcript's next entry.

**Messages.** The harness starts the enrollment with the control `start`. It
answers each request of the IUT with the next broker → client entry of the
transcript, as the `200` body. Before it answers, it sets the client's clock to
the entry's `received_at`, else to the transcript's `client_time`. After it
answers with an `EnrollPending`, it sets the client's clock to the `poll_after` of this message, and the
client then sends its `EnrollStatusRequest`. In these steps, the harness never sets the clock back: when
the clock is already later, it keeps its value. An answer without a `received_at` can thus arrive later than the default
of §9, and no expected result of the corpus changes. For example, in
`enrollment-pending-commit-under-renewed-attestation-accepted`, the client receives the `EnrollPending` at 12:00:07 and
sends the `EnrollStatusRequest` at 12:00:10. It receives the `EnrollStatusChallenge` at 12:00:13.500, its `received_at`,
and the `EnrollStatusResponse` also at 12:00:13.500. The harness does not send an `enrollment.decision` or an
`authority.attestation` entry to a client: these entries reach the broker only.

**Pass.** Each request of the IUT is `POST` to the path of its entry, with
`Content-Type: application/json` and a body equal to the entry's `body`, on the path of the transcript's `reissue_path`
generation for a re-issuance. A
`hello` request carries no `Authorization` header, and no request on an
off-host connection carries one before the preflight on that connection
completed (`TRZ-HTTP-089`). Every other request carries `Authorization:
Bearer` with the value of `runner`
(`TRZ-HTTP-088`). For `accept`, the IUT sends every client entry of the
transcript and, after the last answer, `inspect` reports `enrollment.state`
equal to the last entry of `states` (when the transcript states `states`),
`credentials` as stated below, and `enrollment.known_epoch`
equal to `known_epoch_after` (when the transcript states it). For `reject` with `client_abort: true`, the IUT sends no
request after the broker entry that it refuses, and `inspect` reports
`enrollment.refusal` equal to `reject_reason`.

`credentials_after` is the state of the broker. It can hold a credential that the client never received, and a
revocation that no message tells the client. For a client, `credentials` thus has only the credential of the last result
that the harness sent to it: one entry with `credential_id`, `actor_id` and `host_id`, or no entry when the harness sent
no result. The harness compares these three members with the entry of `credentials_after` that has the same
`credential_id`, and does not compare `state`. For example, `credential-reissue-revokes-previous` has three entries, and
the client reports only `01JADZCRDC0000000000000000`.

### Procedure `ingress`

The harness acts as the source of the bridge ingress (PROTOCOL.md §15.3) and
reads what the bridge commits.

**Preconditions.** `seed` with `bridge` (the fixture's `policy`,
`outbox_capacity`, `bridge_stream` and `prior`), the source credential
`source` (see "Messages"), and the mint script of the `event_id` values
that the fixture's responses and `admitted` events state. The seeded
`bridge_stream` has the members `actor`, `stream_id`, `stream_epoch`,
`host_id`, `service`, `service_version` and `last_producer_seq`. A member
that the fixture's `bridge_stream` states keeps its value. A member that it
does not state (or every member, when the fixture has no `bridge_stream`) is
derived from the first `admitted` event: its `actor`, `stream_id`,
`stream_epoch`, `context.host_id`, `context.service` and
`context.service_version`, and `last_producer_seq` its `producer_seq` minus 1.
In `ingress-arrivals-dense-across-commits`, the stated `last_producer_seq` 7
stays, and `service` and `service_version` come from the first admitted
event. The bridge is that principal
with that stream position, so every envelope member of an admitted event is
either from the seed, from the mint script, from the clock, or computed from
the request and the policy. A fixture with no `admitted` event needs no
stream.

**Concurrent arrivals.** `ingress-concurrent-same-key-race` and
`ingress-concurrent-same-key-different-bytes` state two arrivals that overlap
in time for one source key. Sequential requests cannot show how the bridge
orders an overlap, and no control fixes the interleaving, so these two
fixtures are `attest` for `bridge`.

**Messages.** For the fixture's `request`, or for each `arrivals` entry in
order: `POST` to the ingress URL with `Content-Type` equal to the request's
`content_type`, the request's `headers` when present, and a body: the UTF-8
bytes of `body_text` when present, else the JCS bytes of `body`. A request
carries `Authorization: Bearer {{credential:source}}` unless the fixture
states `authenticated: false`. The seed declares the label `source` as a
valid source credential of the fixture's `policy` (by its `name`), and the
harness obtains its value with `credential`, whenever the fixture does not
state `authenticated: false`. A fixture with `authenticated: false` declares
no source credential and sends no `Authorization` header.

**Clock.** Before each request, the harness sets the clock to the first
instant of this list: the arrival's `at`; the `queued_at` of the expected
response when its status is `201`; the `producer_time` of the first
`admitted` event of the request whose `context.time_source` is `bridge`. When
none applies, the clock keeps its value. A response with status `200` replays
a stored admission: the harness does not set the clock, and it compares the
response's `queued_at` exactly with the fixture's value. That value is the
`queued_at` of the earlier admission: a seeded `prior` mapping, or an earlier
arrival of the same fixture, whose `201` set the clock to it. A batch result
states no `queued_at`.

**Crash arrivals.** An arrival with `crash_after`, or without `response`,
states a bridge crash around the commit. No v1 interface can place a crash
there, so a fixture with such an arrival is `attest` for `bridge`.

**Pass.** Each response passes the rule "Response comparison" against the
fixture's `response`. After each request, `inspect` with `outbox` returns, as
its new entries, the fixture's `admitted` events, in order and equal.

### Procedure `matrix`

The refusal matrix states the check order of the enrollment refusals. Some
rows name a `witness`: a transcript that exhibits the row's defects. The
harness sends no message for the matrix. It derives the outcome from the
outcomes of the witnesses for `broker` in the same run: `fail` when a witness
has `fail` or `unattested`; else `error` when a witness has `error`; else
`pass` when every witness has `pass`; else `attested`. A row without a witness
adds no observation.

### Self-attested fixtures

The procedure `attest` covers the fixtures that no v1 interface lets a harness
observe from outside. The IUT states their result itself.

| Row | Why no interface observes it |
|-----|------------------------------|
| `acknowledgement`, `producer` | The fixtures state a ladder of states of the producer's own outbox entry. The ladder is the client's internal state; no exchange reports it. |
| `crash-recovery`, `producer` and `broker`; `reservation-recovery` | The fixtures state a crash at a point between two durable writes. No v1 interface can stop an implementation at that point. |
| `deduplication`, `cursor-gap`, `broadcast-fanout` (`broker`) | The fixtures state a scenario by parameters (ages in days, abstract ranges, tracking levels), not by messages. Their wire behaviour is tested by the `http-exchange` fixtures: the exact replay and `event_id_reuse` (deduplication), `http-query-history-expired` and `http-query-cursor-overtaken-by-retention` (cursor gaps), and `http-fetch-broadcast-recipients-independent` (fan-out). |
| `identity-revision-trace` (`broker`) | The fixtures state the pin machine with abstract keys (`k1`, `k2`) and no envelopes. |
| `federated-replay` (`aggregator`) | Replication (X11) is outside v1 of the bindings (PROTOCOL.md §22.5). |
| `bridge`, `bridge-recovery`, `bridge-egress` (`bridge`) | The no-shape fixtures state stored `external.*` events, and no exchange asks a bridge to judge one. The recovery steps are operator commands and mapping expiry over the store's durable rows. The egress output is the bridge's own sink, which the protocol does not define. |
| single fixtures of `submit` rows | The seven rules under "Procedures per row". |
| single transcripts of the `enrollment-transcript` row, and single `http-enrollment` fixtures (`broker`) | The rules "Which transcripts run" of `enroll`. |
| single transcripts of the `enrollment-transcript` row (`producer`, `consumer`) | The first paragraph and "Actions without a cause" of `enroll-client`. |
| `bridge-ingress` fixtures with a crash arrival, and the two concurrent-arrival fixtures | See `ingress`. |

**The attestation file.** A JSON object:

```json
{
  "format": "trenza-conformance-attestation/v1",
  "spec_revision": "<commit of this repository>",
  "entries": [
    {"role": "broker", "fixture": "crash-replay-idempotent", "outcome": "pass", "evidence": "<free text or URL>"}
  ]
}
```

The harness reports an `attest` pair as `attested` when the file has an entry
for the same `role` and `fixture` with `outcome: "pass"`, as `fail` when the
entry has `outcome: "fail"`, and as `unattested` when the file has no entry
for the pair or names another `spec_revision`. The harness does not copy
`evidence` into `results`.

### The result report

The harness writes one JSON object:

```json
{
  "format": "trenza-conformance-report/v1",
  "spec_revision": "<commit of this repository>",
  "claim": {"roles": ["reader"], "schema_major": 1, "schema_minor": 2},
  "results": [
    {"role": "reader", "requirement": "TRZ-ENV-022", "fixture": "standalone-missing-actor-id-rejected", "procedure": "read", "outcome": "pass"}
  ],
  "verdict": "conformant",
  "harness": {"name": "<name>", "version": "<version>"}
}
```

- **`claim`.** `roles` lists every claimed role and every role that they
  include, sorted. `schema_major` and `schema_minor` are the protocol version
  of the claim. A `writer` claim that declares a writer context also has
  `namespaces` and `defines_types` here, as the claim states them. A
  `reader` claim that declares `algorithms` also has `algorithms` here, as the
  claim states it. A `reader` claim that declares `retains` also has
  `retains` here. The bindings of the claim are not in the report: the
  procedures test the HTTP binding, which every networked role implements
  (`TRZ-CNF-003`).
- **`results`.** One entry per (role, fixture, requirement). `outcome` is one
  of `pass`, `fail`, `attested`, `unattested` or `error`. `error` means that
  the harness could not run the pair: the IUT was not reachable, a control
  operation answered `501`, or the run exceeded the harness's time limit.
- **Requirements of an entry.** The harness takes the fixture's
  `requirements` member when the fixture has one. Otherwise it takes the
  identifiers of the fixture's category row in "Requirement identifiers per
  category": every code span `TRZ-…` of the row, and every range `A`–`B`
  expanded to the identifiers of `protocol/requirements.md` of the same area
  from `A` to `B`, without retired identifiers. The category row of a fixture
  is: `envelope` → 1; `event-schema` → 1b, or 1d for
  `identity-revision-trace`; `signature` → 1c; `acknowledgement` → 2;
  `crash-recovery` → 3; `stream-identity` → 3b; `deduplication` → 4;
  `cursor-gap` → 5; `broadcast-fanout` → 6; `federated-replay` → 7; `bridge`
  → 8; `enrollment` → 9; `http-binding` → 11; `standalone` → 12. The harness
  then keeps the identifiers that §21.4 of PROTOCOL.md assigns to the entry's
  role. For a claim of `schema_minor` 2, it also drops the identifiers that
  apply only to a claim of minor 3: `TRZ-ENV-064`–`TRZ-ENV-129`, which
  `TRZ-ENV-064`, `TRZ-ENV-078` and `TRZ-ENV-103` limit to minor 3, and the
  Key family rules of the type that minor 3 adds (§19): `TRZ-FAM-240`–`TRZ-FAM-245`
  and `TRZ-FAM-248`; and `TRZ-FAM-237`, the version suffix of a writer of minor 3,
  whose check does not run for a claim of minor 2. It keeps `TRZ-FAM-250` and
  `TRZ-FAM-247`, which also state the answer of minor 2. When none remains, the pair has one entry with `requirement: null`.
  Every entry of one pair has the pair's `outcome`.
- **`writer`.** The writer verdicts of procedure `write` ("Writer verdicts" in
  §12). The member is present, possibly empty, when `roles` holds `writer`,
  and absent otherwise. Each entry is `{"fixture": <id> | null, "check":
  <check>, "subject": <string> | null, "verdict": "pass" | "fail" |
  "not-evaluated", "code": <string> | null}`:
  - `fixture` is `null` for a check of the claim, and otherwise the fixture id
    of the write input whose returned bytes the check judged
    (`write-minimal-application-type` for the minimal input).
  - `check` is one of `namespaces`, `intent` and `outside_format` for a check
    of the claim, and one of `output`, `standalone_rules`, `annotation`,
    `version_suffix`, `membership` and `namespace` for a check of returned
    bytes.
  - `subject` is the declared name that a failing `namespaces` or `intent`
    verdict concerns, the requirement identifier that a failing
    `standalone_rules` verdict concerns, and `null` otherwise (an empty
    `namespaces` list included).
  - `code` is the code of a `fail`, the reason of a `not-evaluated`, and
    `null` for a `pass`.

  The checks of the claim come first, before any write. `namespaces` occurs
  only when the claim declares `namespaces`: once `fail` with `subject: null`
  for an empty list, else once `fail` for each distinct failing namespace,
  else once `pass`. `intent` occurs once `fail` for each distinct failing
  name, else once `pass`, else (no `defines_types`) once `not-evaluated`,
  `missing_context`. `outside_format` occurs once, `not-evaluated`. When a check of the claim fails, the harness runs no
  write, and the member holds only these entries. Otherwise each write that
  the harness ran adds entries for the bytes that `write` returned:

  **General rule for `version_suffix`.** The version-suffix check applies
  only to a claim of minor 3 or later (the applicability table above). In
  every branch below, a `version_suffix` entry occurs only for a claim of
  minor 3 or later. For a claim of minor 2 the harness omits it, and the
  branch is otherwise unchanged.

  - **Not one JSON object.** When the bytes do not parse as exactly one JSON
    value that is an object (invalid JSON, an array such as `[]`, or a value
    of another type), the write adds one entry, check `output`, verdict
    `fail`, code `write_output_invalid`, and no other entry.
  - **Closed JSON domain.** When the bytes parse as one object but break the
    closed JSON domain of `TRZ-FAM-017` (a duplicate member name, a lone
    surrogate, an integer beyond 2⁵³), the member values are not defined.
    The write adds exactly one `standalone_rules` entry `fail`, subject
    `TRZ-FAM-017`, code `json_domain_violation`, whatever other rule the
    object also breaks. It adds `annotation`, `version_suffix`, `membership`
    and `namespace`, each `not-evaluated` with reason `members_undefined`,
    and no other entry.
  - Otherwise the write adds the entries of the next three items, and no
    `output` entry.
  - **Standalone rules.** When the object passes the standalone rules, the
    write adds one `standalone_rules` entry `pass` with `subject: null`.
    When it fails them, the write adds one `standalone_rules` entry `fail`
    for each requirement that the object breaks, with the requirement
    identifier as `subject`. Each requirement of the standalone rules is
    evaluated on its own, so an object that breaks two requirements gets two
    entries: a `type` that breaks both the grammar (`TRZ-FAM-181`) and the
    length bound (`TRZ-FAM-182`) gets one entry for each. The code is the
    code that the specification names for that requirement (for example
    `application_type_invalid` for `TRZ-FAM-181` and `TRZ-FAM-182`), else
    the identifier itself.
  - **Annotation.** One `annotation` entry, `pass` or `fail`.
  - **Type checks.** The entries depend on `type`:
    - no `type`, or a `type` that is not a string: `version_suffix`,
      `membership` and `namespace`, each `not-evaluated` with reason
      `no_type`;
    - a string without `:` (a protocol-type name): `membership` only;
    - a string with `:` that is a valid application type (`TRZ-FAM-181`,
      `TRZ-FAM-182`): `version_suffix`, `membership` (`pass`, because the
      name is not a protocol-type name) and `namespace` (`pass`, `fail`, or
      `not-evaluated`, `missing_context` when the claim omits `namespaces`);
    - a string with `:` that is not a valid application type: `membership`
      `pass`, and `version_suffix` and `namespace`, each `not-evaluated`
      with reason `type_invalid`, because the name has no defined namespace
      or suffix. The reason `type_invalid` replaces `missing_context`.

  The reasons `no_type`, `members_undefined` and `type_invalid` do not fail
  the claim by themselves, also for a check whose context the claim declares:
  the same bytes already fail the standalone rules (`TRZ-ENV-022`,
  `TRZ-FAM-017`, `TRZ-FAM-181` or `TRZ-FAM-182`), so the write fails.

  A write input that is not eligible adds no entry. The entries are sorted by
  `fixture` (`null` first), then by the check order of this list (`namespaces`,
  `intent`, `outside_format`, `output`, `standalone_rules`, `annotation`,
  `version_suffix`, `membership`, `namespace`), then by `subject` (`null`
  first; requirement identifiers in their own order), in Unicode code point
  order. Every `fail` of this member fails the write, so its (`writer`,
  fixture) pair has the outcome `fail` in `results`, and the member does not
  change the `verdict` rule. A write that fails only another pass condition of
  procedure `write` (for example a `sig` that does not verify) keeps the
  entries above, and `results` carries its `fail`. The `read` check request and check
  report, which carry writer verdicts for a reader claim, are not this member:
  procedure `read` defines them.

  Two writer-only claims of minor 3 show the member. A claim with no
  `namespaces` and no `defines_types` starts:

  ```json
  "writer": [
    {"fixture": null, "check": "intent", "subject": null, "verdict": "not-evaluated", "code": "missing_context"},
    {"fixture": null, "check": "outside_format", "subject": null, "verdict": "not-evaluated", "code": "outside_format"},
    {"fixture": "standalone-defaults-position-and-partial-context", "check": "standalone_rules", "subject": null, "verdict": "pass", "code": null},
    …
  ]
  ```

  and holds, for each application-type write, a `namespace` entry
  `"verdict": "not-evaluated", "code": "missing_context"`. A claim with
  `defines_types: ["message"]` runs no write, and the member is exactly:

  ```json
  "writer": [
    {"fixture": null, "check": "intent", "subject": "message", "verdict": "fail", "code": "reserved_type_name"},
    {"fixture": null, "check": "outside_format", "subject": null, "verdict": "not-evaluated", "code": "outside_format"}
  ]
  ```

  Unsuccessful writes, for the minimal input of a claim that declares
  `namespaces: ["acme.example"]`, at minor 3 unless the row states minor 2
  (the event sent is
  `{"schema": "trenza.event", "schema_major": 1, "event_id": "01JB1A0M1N1MA1E5E7NT5F1VE5",
  "type": "acme.example:a", "actor": {"id": "01JB1A0ACT0R2B4C6D8E0F2G4H"}}`).
  Each case fails the pair in `results`:

  | `write` returns | Entries for `write-minimal-application-type` |
  |-----------------|-----------------------------------------------|
  | `{"schema": ` (not JSON) | `output` `fail`, `write_output_invalid` |
  | `[]` | `output` `fail`, `write_output_invalid` |
  | the event without `type` | `standalone_rules` `fail`, subject `TRZ-ENV-022`, code `TRZ-ENV-022`; `annotation` `pass`; `version_suffix`, `membership` and `namespace` `not-evaluated`, `no_type` |
  | the event without `type`, for a claim of minor 2 | `standalone_rules` `fail`, subject `TRZ-ENV-022`, code `TRZ-ENV-022`; `annotation` `pass`; `membership` and `namespace` `not-evaluated`, `no_type`; no `version_suffix` entry |
  | the event with a second `type` member (a duplicate member name) | `standalone_rules` `fail`, subject `TRZ-FAM-017`, code `json_domain_violation`; `annotation`, `version_suffix`, `membership` and `namespace` `not-evaluated`, `members_undefined` |
  | the same bytes, for a claim of minor 2 | `standalone_rules` `fail`, subject `TRZ-FAM-017`, code `json_domain_violation`; `annotation`, `membership` and `namespace` `not-evaluated`, `members_undefined`; no `version_suffix` entry |
  | the event with `"type": "acme.example:A"` (an uppercase letter) | `standalone_rules` `fail`, subject `TRZ-FAM-181`, code `application_type_invalid`; `annotation` `pass`; `version_suffix` `not-evaluated`, `type_invalid`; `membership` `pass`; `namespace` `not-evaluated`, `type_invalid` |
  | the event with a `type` of 133 characters, `acme.example:` and 120 times `a` | `standalone_rules` `fail`, subject `TRZ-FAM-182`, code `application_type_invalid`; `annotation` `pass`; `version_suffix` `not-evaluated`, `type_invalid`; `membership` `pass`; `namespace` `not-evaluated`, `type_invalid` |
  | the event with a `type` of 132 characters, `com.example:` and 120 times `A` (it breaks both the grammar and the length bound) | `standalone_rules` `fail`, subject `TRZ-FAM-181`, code `application_type_invalid`; `standalone_rules` `fail`, subject `TRZ-FAM-182`, code `application_type_invalid`; `annotation` `pass`; `version_suffix` `not-evaluated`, `type_invalid`; `membership` `pass`; `namespace` `not-evaluated`, `type_invalid` |
  | the event without `event_id`, and with `"stream_epoch": 1` | `standalone_rules` `fail`, subject `TRZ-ENV-022`, code `TRZ-ENV-022`; `standalone_rules` `fail`, subject `TRZ-ENV-025`, code `TRZ-ENV-025`; `annotation` `pass`; `version_suffix` `pass` (one segment: no suffix); `membership` `pass`; `namespace` `pass` |

- **Order and bytes.** `results` is sorted by `role`, then `fixture`, then
  `requirement` (`null` first), in Unicode code point order. The report is
  written as the JCS bytes of the object, in UTF-8.
- **`verdict`.** The first rule that applies decides: `not-conformant` when
  an outcome is `fail` or `unattested`; `incomplete` when an outcome is
  `error`; `conformant` otherwise (every outcome is `pass` or `attested`).
- **What two harnesses share.** For one IUT, one claim, one attestation file
  and one `spec_revision`, two harnesses that follow this section write the
  same bytes for `format`, `spec_revision`, `claim`, `results`, `writer`
  (when present) and `verdict`.
  `harness` names the harness and differs between harnesses. An `error`
  outcome depends on the environment, so two harnesses agree on a report only
  when neither has an `error`. A `not-conformant` report stays
  `not-conformant` whatever its `error` outcomes are.

The report never carries a credential value, a private key or a mint-script
value that is a credential (`transport_credential`).

### What v1 of this procedure does not test

- **The client side of the event path.** No v1 fixture judges a client's use
  of X1–X8: the `http-exchange` fixtures state the broker's answers. The
  client roles are tested through the enrollment transcripts (`enroll-client`)
  and through the self-attested rows. A client procedure for the event path
  needs new fixtures.
- **`ingress`, `leaf`.** No fixture is selected for them ("Fixtures per role").
  A claim of `leaf` runs the fixtures of `broker`.
- **The `reference` rows.** They test REFERENCE.md bindings of the reference
  product and bind no role.
- **Forwarding by a reader.** A reader preserves an unknown type when it
  forwards an event (`TRZ-FAM-004`, `TRZ-FAM-189`, `TRZ-VER-002`). Procedure
  `store` tests the events that a reader claim with `retains: true` stores.
  No procedure tests the events that a reader forwards: a reader has no
  forwarding interface in v1 of this procedure. A reader claim without
  `retains: true` states that it stores nothing (`TRZ-CNF-007`), so no
  procedure tests its retention.

## Relationship to the formal models

The formal models in [`specs/`](../specs/) prove the *invariants* the fixtures
sample at concrete inputs:

| Category | Model invariant it exercises |
|----------|------------------------------|
| Acknowledgement | `CompactedImpliesAuthorized`, `Monotone` |
| Crash recovery / Dedup | `NoDuplicateEid`, `NoSilentLoss`, `CommitBeforeAccept` (OutboxReplay) |
| Stream identity | `EpochMonotone`, `OneEpochStep`, `PhaseANeverAdvances`, `PermanentRejectAdvancesOne`, `KeyBindsOneLive`, `SidNeverRebound`, `RetiredIsFinal` (OutboxReplay) |
| Client-store loss (authenticated recovery) | `LateAcceptOnlyIfInFlight`, `LostNeverResent`, `OpenerFencesOldEpoch`, `NoSilentLoss`, `EpochAdvanceRequiresKey`, `AccountedLoss`, `AcceptedSurviveStoreLoss` (OutboxReplay) |
| Federated replay | `OriginFactsPreserved`, `LoopFree`, `NoDuplicateSeq`, `ContiguousNoGap`, `PublishedCarriesThisDomain`, `NoRecordExportedTwice` (FederationReplication) |
| Bridge ingress | `OutboxImpliesMapping`, `MappingImpliesCommitted`, `TwoxxAfterCommit`, `KeyMapsAtMostOneOutbox`, `EidIdentifiesOneKey`, `ResponsesCanonical`, `EvidencePreserved`, `ExpireOnlyWhenSettled`, `HistoryOutlivesMapping`, `ReleaseLinked`, `NoSilentLoss`, `PurgeCommitsItsAudit`, `AtMostOneAccept`, `AckedImpliesAccepted`, `AcceptedImpliesAdmitted`, `SeqDense` (Ingress) |
| Federated replay (pinned pairing) | `OnlyPinnedOriginsAccepted`, `RefusalNeverAdvancesTheCursor` (FederationReplication) — sampled by `federation-origin-unpinned` and `federation-unpinned-refusal-is-not-a-gap` |
| HTTP binding | `NoDuplicateEid`, `PhaseANeverAdvances`, `PermanentRejectAdvancesOne`, `FirstRegistrationNeverTombstoned`, `CommitBeforeAccept` (OutboxReplay): for a submission, the binding adds **no state** of its own — a lost response is recovered by the identical repeat, which the acceptance index answers — so its submission fixtures sample the existing admission model through HTTP |
| HTTP binding: delivery | `AckUsedFreshToken`, `AckedByFetchingEndpoint`, `AttemptWithinMaxDeliver`, `TerminalNeverChanges`, `ReplayAnswersFromTheRecord`, `AnsweredFetchIdsAreUsed`, `TombstoneRefusesAndNeverSelects` (DeliveryResponder). The model has no clock and deletes no fetch record. It thus does not cover the expiry of a `fetch_id` by its timestamp, the cutoff, or the deletion of a record. It also does not cover the order, tokens and deadlines of a replayed answer. No model covers the query fixtures. |
| HTTP binding: the enrollment channel | `AnswersOnIssuingConnection`, `NonceSingleUse`, `ResultOnlyAtCommitted`, `RetryOnlyUnderPin`, `PollNeverIssues` (EnrollmentRecord): the binding adds **no state** of its own — the model's connections are the binding's transport connections, and a lost response is a reply that the client does not observe — so the `http-enrollment` fixtures sample the existing enrollment model through HTTP |
| Search projection | **no model**: the projection is a rebuildable derivative with no concurrent state of its own, so its rules are carried by the fixtures (§10), which the validator recomputes from the sources rather than samples |
| Federated replay (export retention, §7b) | `DeletedImpliesPublished`, `PendingNeverTrimmed`, `PermanentRecordsRetained`, `TrimmedOnlyFinalizedOrPastHorizon`, `FloorNeverAheadOfReceiver`, `NoRetainedSkipped`, `AcceptedOnlyTrimmed`, `AcceptedMatchesExportMap`, `AccountedIsPrefix`, `ControlsDisjoint`, `NoRewind`, `CheckpointJumpsOnlyWithAudit` (ExportRetention) — the reachability table of [`models/export-retention.md`](models/export-retention.md) names the fixture each scenario stands for |
| **— no category yet —** | `ExactlyOneBodyLocator`, `LocatorMatchesProvenance`, `DeliveryReadsTheLocatedBody`, `ExportSubjectsAreUnique`, `LastBySubjectIsThisRecordsSequence`, `AnswerNamesThisRecord` (FederationReplication — the REFERENCE.md §6.5 / §14.2 bindings the model carries) |
| **— no category yet —** | `OnePendingTokenPerRow`, `IdempotentPathsWriteNothing`, `RecordNamesTheAnswer`, `RetiredRecordIsATombstone`, `FetchHandlerIsTotal`, `AckHandlerIsTotal`, `AckOutboxIsTransactional`, `AckEventsAreNeverReceipted`, `OutboxBoundHolds`, `MintedIdentityIsComplete`, `DigestCoversTheIdentity`, `EmitterSubmitsStoredBytes`, `ReDrivePresentsStoredIdentity`, `TombstoneRecordsAcceptedIdentity`, `NoEventIdReuse`, `EventAdmittedAtMostOnce`, `EmissionInOrder` (DeliveryResponder) |
| **— no category yet —** | `AtMostOneHolder`, `AdvanceAtMostOnce`, `StateMatchesOutcome`, `BlockedWroteNothing`, `BlockedStopsStream`, `CompactedImpliesAuthorized`, `OrderPreserved`, `NoEntryLost`, `ResequenceRestoresContiguity`, `OnlyOperatorRenumbers` (OutboxDrainer), `PurgeRemovesOnlyRejected`, `HistoryPurgeRemovesOnlyHistory`, `PurgeChangesNothingElse` — the ordinary store's history purge has no fixture category; its chain and audit rules are the bridge store's, sampled by the `bridge-recovery` fixtures |

A fixture that contradicted a model invariant would be a specification bug; the
fixtures and models are cross-checked by hand.

**Why one federation row names no fixture, and the rest name no category.**
`OnlyPinnedOriginsAccepted` and `RefusalNeverAdvancesTheCursor` are
**protocol-visible**: pinned pairing means a domain refuses an event whose
`origin_domain` it has not pinned (`origin_unpinned`) — including one relayed by a
domain it *does* pin — and refusing it does not advance the source cursor, so the
next contiguous `origin_seq` is still expected
([REFERENCE.md §14.2](reference/REFERENCE.md) step 1). Category 7 samples both: `federation-origin-unpinned` is an event a **pinned**
partner forwards from an origin this domain has **not** pinned — refused
`origin_unpinned`, because `broker_sig` is the origin's and appending to the
domain path re-signs nothing, so a partner's pin cannot vouch for a third
domain — and `federation-unpinned-refusal-is-not-a-gap` shows the source cursor
unmoved afterwards, since a refusal is not a consumed record and contiguity is
judged per origin.

The federation row below them, and the two after it, name **reference bindings**
rather than protocol behaviour. The body locator
([REFERENCE.md §6.5](reference/REFERENCE.md)) and the event-id-unique export
subject with its last-by-subject fence
([§14.2](reference/REFERENCE.md)) are the *reference product's* storage and
JetStream choices: an independent implementation on another substrate would meet
the same protocol obligations differently, and a wire fixture cannot observe
either. `DeliveryResponder` and `OutboxDrainer` are **reference-binding** models
([REFERENCE.md §16](reference/REFERENCE.md)): they constrain the reference
product's own mechanisms — an interposed responder's delivery-state table, an OS
advisory lock on a store — and not what two independent implementations must
agree on. This corpus samples **protocol** behavior, so almost none of their
subject is observable from a wire fixture, and none can be run here while the
scope rule keeps the product out of this repository. The exceptions are the
rules in the row "HTTP binding: delivery", which the `http-fetch-*` and `http-ack-*` fixtures sample, and three
rules of `DeliveryResponder` that are observable at the responder's request / reply
boundary and in its outbox — the **receipt cut** (an `ack` event is never itself
receipted), the **outbox bound's operand** (un-emitted bytes; refusal before
writing; emission releases capacity) and **receipt attribution** (the typed
`recipient`) — which
this plan samples with the `delivery-trace` and `broadcast-receipts` shapes (categories 2
and 6): reference-binding fixtures that a product driver runs against its own
responder and outbox, and that this repository validates by **recomputing** them.

The rest of their subject has a protocol-visible face in the categories above. A
**conformance runner** exercises it there, without a new fixture shape. No harness
that is independent of the reference product exists yet.

- Category **6** (broadcast fan-out, §6.2) and category **2** (the ladder, §7) are
  the protocol-visible face of `DeliveryResponder`:
  `broadcast-per-recipient-delivery-state` and
  `broadcast-single-ack-not-collapsed` are the outside view of one independent row
  per recipient, which is what `OnePendingTokenPerRow` and `TerminalNeverChanges`
  constrain row by row. `AckUsedFreshToken` and `AckedByFetchingEndpoint`
  need a superseded attempt and two credentials of *one* principal. Only the
  `http-exchange` shape can express these.
- Categories **3** / **3b** / **4** (crash recovery, stream identity, dedup) are
  the face of `OutboxDrainer`: `crash-replay-idempotent` is `AdvanceAtMostOnce`
  from outside, and the resequencing fixtures of 3b are `OrderPreserved` and
  `ResequenceRestoresContiguity`.

The **enrollment** category is backed by the trust-control-plane models, split
across four modules ([`docs/models/enrollment.md`](models/enrollment.md) states
the seam): `Enrollment` (pin machine, key namespace, fence, reserve / append /
finalize), `EnrollmentRemote` (the remote copy), `EnrollmentLedger` (permanent
refusals) and `EnrollmentRecord` (the enrollment channel). The reachability
tables of those prose partners cite the §1d fixtures each scenario stands for. The
§9 transcripts remain the executable statement of the anti-replay binding and the
wire shapes, which the models abstract, and the validator walks that machine
directly.

## Reference-product conformance (v1)

### Present status

**No release of the reference product meets a conformance claim of
this revision.** Status of its present release, checked in its source on
2026-12-26:

- It implements an unpublished revision of this specification of 2026-11-27. That
  revision is older than the mandatory HTTP binding for the event path, the conformance
  roles, the standalone events and the key succession, and contains none of
  them. It defines the NATS binding of the reference product and the HTTP
  routes of the enrollment channel.
- The product's own runner passed all 568 fixtures of that revision. No
  independent harness has confirmed this result. The product repository is not
  public, so a public reader cannot check the evidence for this status.
- It implements event `schema_minor` 0 and 1 of `schema_major` 1. Its clients
  author events at minor 0. Its broker authors delivery receipts at minor 1,
  with the typed `recipient` member. It does not implement minor 2 or 3. These
  minors are separate from the generations `v1` and `v1.1` of the enrollment
  channel.
- It does not serve or use the HTTP binding. Its clients and its broker exchange
  events over the reference product's NATS binding. `TRZ-CNF-003` requires the
  HTTP binding for `producer`, `consumer` and `broker`, and `TRZ-CNF-002` makes
  `bridge`, `leaf` and `aggregator` depend on those roles. It can therefore
  claim none of the six.
- It serves the enrollment channel over HTTP on `/enroll/v1` and
  `/enroll/v1.1`. It has not been tested against the present HTTP binding text
  of that channel.
- It does not implement `standalone.event` (minor 2) or `key.succession`
  (minor 3). `TRZ-CNF-009` requires minor 2 or higher for `reader` and
  `writer`, so it can claim neither.

### Target claim

A future release of the reference product is intended to make this claim against
the roles of [PROTOCOL.md §21](protocol/PROTOCOL.md):

```text
Trenza conformance claim
roles:    producer, consumer, broker, bridge, leaf, aggregator
protocol: schema_major 1, schema_minor 2
binding:  HTTP binding (event path v1; enrollment channel v1, v1.1)
replication: the reference substrate binding (REFERENCE.md §14)
```

The target omits `ingress`, because the origin of an external fact is not part
of the product. It also omits `writer` and `reader`. A release that
implements the standalone format can add them. The reference
product replicates between domains over its own substrate binding
(REFERENCE.md §14). The target claim names that carriage, as `TRZ-CNF-010`
requires.

The minimum bar for a release that makes this claim is:

- it passes every fixture that "Fixtures per role" selects for the claimed
  roles, and every fixture marked `reference`;
- every formal model — the four protocol models, the trust-control-plane
  models (`Enrollment`, `EnrollmentRemote`, `EnrollmentLedger`,
  `EnrollmentRecord`) and the three reference-binding models
  ([REFERENCE.md §16](reference/REFERENCE.md)) — completes its finite check
  without violation.

Together the categories cover envelope validation (the actor model's grammar,
per-kind `context`, the routing matrix and retired names), per-type event
schemas, acknowledgement transitions, crash recovery, deduplication, stream
identity (registration, epoch transition, registry conflicts, re-baseline and
the two-phase rule), cursor gaps, broadcast fan-out, federated replay, the
search projection (the metadata-only field sets and the two-source retention
rule), bridge ingress (CloudEvents validation and normalization, wrap and lift
consistency, exact retry and `source_id_conflict`, all-or-nothing batches and
verbatim `external.*` egress), enrollment and authority (signed enrollment,
host-enrollment and credential re-issuance transcripts against the closed
state machine, root chains, attestation statuses, the Authority control events
and the closed `ed25519` / `es256` profiles), and the HTTP binding. Every
fixture states its expected accept or reject behavior.

Everything beyond that (performance, encryption profiles, arbitrary peer mesh)
is out of v1 scope (PROTOCOL.md §20.1).

## Running the corpus checks now

```bash
make check-fixtures    # fixture well-formedness, per-type schema, ID grammar, coverage,
                       # the key/signature profiles, and the enrollment transcripts
make check-signatures  # real Ed25519 / ES256 vectors (§4.7, §17.2.4) + transcript signatures
make check-specs       # the formal models the fixtures sample
make test-py           # validator + key-profile + signature + linter unit tests
```

Every declared v1 event type has at least one positive (accept) fixture, and the
validator enforces the common envelope, value types/ranges, ID grammar
(ULID-only, no exception — `actor.id` included), the `actor {kind, id}` object,
the closed per-kind `context` schemas (`runtime_revision` only in the agent
context), the `on_behalf_of` grammar (no delegated `agent`), the closed routing
matrix (`direct`/`group` require a target of a legal kind; `host`/`domain`/
`federated` forbid one), the retired-name / retired-type / retired-scope reject
lists, allowed types per kind, the always-signed control events (`stream.start`,
`stream.end`, `identity.revision`, `group.membership`), the `stream.start`
payload rules (`store_label` grammar, no envelope duplicates) and the
`producer_seq` epoch position (`stream.start` at 1, data from 2),
payload/`content_type` coherence, `core_digest` shape, body cardinality, enums,
correlations, the `identity.revision` exactly-one-operation rule, the
`external.*` payload schema (a stored CloudEvent in the §15.3 profile), the
lift-consistency rule, the external-only envelope rules, the always-signed
Authority family (`enrollment.pending`, `enrollment.decision`,
`authority.attestation`, `principal.grants`) with its payload rules, the
`{alg, key_id, value}` signature container (whose `key_id` is the
content-derived one), delegation grants as **sets**, and every `KeyRecord` the
envelope carries (`identity.revision.new_key`,
`authority.attestation.broker_key`, `enrollment.pending.key`) against the closed
§17.2.4 profile; for the ingress-shaped and egress-shaped bridge
fixtures it checks the request / response shapes, recomputes the normalization
and the retry-identity digest, and enforces the closed ingress-result code set;
for the recovery-shaped bridge fixtures it recomputes every step's durable rows,
the retry answers, the replacement's copy of the held event, each expiry's
eligibility, each history purge's eligibility and audit record, and the bound's
operand and refusals;
for the transcript-shaped enrollment fixtures it verifies every signature,
enforces the closed message shapes and the nonce echoes, walks the §17.2.1 state
machine, checks the host-scoped credential ledger, and recomputes the typed
verdict; for the search-projection fixtures it recomputes the two field sets,
the two-source retention rule and every query answer from the stated sources;
for the HTTP-binding fixtures it recomputes every response — status, error
body, headers, the accepted body and the registry read — and threads the
acceptance index and the registry from step to step; for the standalone
fixtures it recomputes both reader rule sets, the signature result with the
key that a key-form `actor.id` embeds, the carriage answer, the order, gaps and
conflicts of the held events at `schema_minor` 2, the whole check report of
`schema_minor` 3 (copies, canonical events, dispositions, stream authority,
candidates, local findings, successions, forks and `event_id` entries) in the
stated and in the reverse storage order, the writer result of a scenario, the
writer verdicts of each check case, and the first failing row of the carrier
Phase B table with the catalog of the carrier's `schema_minor`. A fixture tagged `grammar_reject` must actually fail that validation
with an error that carries its `reject_reason`'s token (`REASON_TOKEN`), and
every other event-shaped input must pass it.

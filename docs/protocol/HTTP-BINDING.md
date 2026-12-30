# Trenza HTTP binding — generation v1 (draft)

> **Status:** Normative draft for review. This document is the **mandatory wire
> binding** of the Trenza protocol ([PROTOCOL.md §22](PROTOCOL.md)). It states how a
> client and a broker carry the protocol's client-to-broker exchanges over HTTP.
> It covers authentication, event submission and its
> acknowledgement, stream registration, the stream-registry read, the retry of a
> submission, the discovery document, the `v1` path generation,
> the delivery, acknowledgement, resumption and query exchanges (§8), and the
> carriage of the enrollment channel (§9).

The key words <!-- not-a-requirement: the BCP 14 key-word convention --> **MUST**, **MUST NOT**, **REQUIRED**, **SHALL**, **SHALL NOT**,
**SHOULD**, **SHOULD NOT**, **RECOMMENDED**, **MAY**, and **OPTIONAL** in this
document are to be interpreted as described in [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119)
and [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174) when, and only when, they
appear in all capitals.

Every statement with a key word carries a requirement identifier in the area
`HTTP` ([PROTOCOL.md §1.3](PROTOCOL.md)). The index of all identifiers is
[`requirements.md`](requirements.md).

---

## 1. Scope and relationship to the protocol

PROTOCOL.md defines what the events mean, how a broker judges them (§9) and
which requirements every binding meets (§22). This document defines one
binding: the bytes on the wire, the paths, the status codes and the retry rules
for HTTP. A reader who implements this document and PROTOCOL.md can implement a
client that authenticates, registers a stream, submits events and interprets
every response, without the reference product's documents.

This revision specifies these exchanges of the inventory in PROTOCOL.md §22.1:

| Exchange | Section |
|---|---|
| X1 Authentication and credential carriage | §4 |
| X2 Event submission and its acknowledgement | §6 |
| X3 Stream registration | §6.6 |
| X4 Stream-registry read | §7 |
| X7 Replay and resumption — the retry of a submission | §6.5 |
| X5 Delivery | §8.2 |
| X6 Delivery acknowledgement | §8.3 |
| X7 Replay and resumption — delivery resumption and the inbound cursor | §8.4, §8.5 |
| X8 Query | §8.5 |
| X9–X10 The enrollment channel and the authority artifacts | §9 |

The binding has its own **generation** (§3.2). A change to this document that
changes the meaning of a message is a new generation, not a new protocol
version. The envelope keeps its own versioning (`schema_major`,
`schema_minor`, PROTOCOL.md §19).

## 2. Transport

- [TRZ-HTTP-001] A broker and a client MUST implement HTTP semantics ([RFC 9110](https://www.rfc-editor.org/rfc/rfc9110)) over HTTP/1.1 ([RFC 9112](https://www.rfc-editor.org/rfc/rfc9112)).
- [TRZ-HTTP-002] A broker and a client MAY also implement HTTP/2 ([RFC 9113](https://www.rfc-editor.org/rfc/rfc9113)).
  HTTP/3 is not part of generation `v1`.
- [TRZ-HTTP-003] Off-host, every exchange of this binding MUST run over TLS 1.3 ([RFC 8446](https://www.rfc-editor.org/rfc/rfc8446)).
- [TRZ-HTTP-004] On one host, the event path MAY run as cleartext HTTP over a loopback TCP
  address or a local socket. The credential-file boundary of PROTOCOL.md §17.1
  then protects the stored transport credential. §4.1 states which local
  endpoint can receive it.
- [TRZ-HTTP-005] A client MUST NOT send a transport credential in cleartext to an address
  that is not a loopback address or a local socket.

## 3. Endpoints, discovery and generations

### 3.1 The discovery document

A broker publishes one **discovery document** at the well-known URI
`/.well-known/trenza` ([RFC 8615](https://www.rfc-editor.org/rfc/rfc8615)).

- [TRZ-HTTP-006] A broker MUST serve the discovery document to an unauthenticated `GET` with
  status `200` and `Content-Type: application/json`.
- The discovery document confers no trust. [TRZ-HTTP-007] A client MUST NOT use a member of it
  to decide whether it trusts the broker. Trust comes only from the authority
  anchor (PROTOCOL.md §17.2.1). §4.1 states which endpoint can receive a
  credential.
- [TRZ-HTTP-008] A client MAY find the base URLs by explicit configuration instead of by the
  discovery document.

The document is a JSON object with these members:

| Member | Req | Type | Meaning |
|---|---|---|---|
| `broker_id` | R | string (ULID) | The broker's `broker_id` (PROTOCOL.md §3.1). |
| `domain` | R | string | The broker's domain (PROTOCOL.md §3.1), as it appears in `origin_domain`. |
| `event_path` | R | object | `{base_url, generations}` of the event path (§3.2). |
| `enrollment` | O | object | `{base_url, generations}` of the enrollment channel, when the broker serves it at an HTTP URL. Its paths are the subject of §9. |
| `limits` | R | object | `{transport_ceiling_bytes, inline_limit_bytes, max_fetch_wait_seconds}`: the transport ceiling (§6.2), the inline limit of PROTOCOL.md §11.1 and the maximum wait of a delivery fetch (PROTOCOL.md §22.3, BR10). |
| `content_encodings` | R | array of string | The content codings the broker accepts on a request body (§6.1). It contains `identity`. |
| `supported_minors` | O | array of integer | Every `schema_minor` of `schema_major` 1 that the broker supports (PROTOCOL.md §19). |

- [TRZ-HTTP-009] `base_url` MUST be an absolute `https` or `http` URI with no query, no
  fragment and no trailing `/`.
- [TRZ-HTTP-010] `generations` MUST be a non-empty array of distinct generation names.
- [TRZ-HTTP-011] In generation `v1`, `limits.transport_ceiling_bytes` MUST be `1048576`,
  `limits.inline_limit_bytes` MUST be `524288`, and
  `limits.max_fetch_wait_seconds` MUST be at most `30`.
- [TRZ-HTTP-138] A broker that supports `schema_minor` 2 or higher MUST include
  `supported_minors`. [TRZ-HTTP-139] `supported_minors` MUST be the array of all
  integers from `0` to the highest `schema_minor` that the broker supports, in
  ascending order. The array has no gap, because a minor only adds to the minors
  below it (PROTOCOL.md §19): a broker that supports a minor supports each lower
  one. For example, `[3]` and `[0, 2]` are not valid. A client uses
  the list for the carrier rule of PROTOCOL.md §19 (`TRZ-VER-004`), and
  `TRZ-VER-006` states which document is the current one and when it states a list.
  `TRZ-VER-008` and `TRZ-VER-009` state when the client gets the document again.
  A document without the member does not state which minors the broker supports.
- **No stored discovery document.** A client uses the list only from a document
  that it got over a connection for which a binding of §4.1 holds. So only two
  caches can give it an old document: one that the operator puts in front of the
  broker, and the cache of the client.
  - [TRZ-HTTP-151] A broker MUST answer each request for the discovery document
    from its present configuration, and never from a stored response, with a
    `Cache-Control` header whose only directive is `no-store`. This applies with and
    without `supported_minors`. A reverse proxy or a cache that the operator puts in
    front of the broker is part of the broker for this rule. An operator who
    upgrades a broker that did not send this header therefore also removes the
    document from such a cache. A second directive can cancel `no-store`: with
    `must-understand`, some caches ignore it
    ([RFC 9111 §5.2.2.3](https://www.rfc-editor.org/rfc/rfc9111#section-5.2.2.3)).
  - [TRZ-HTTP-153] A client MUST NOT take a stored response as the answer to its
    request for the discovery document. It sends the request with
    `Cache-Control: no-cache`
    ([RFC 9111 §5.2.1.4](https://www.rfc-editor.org/rfc/rfc9111#section-5.2.1.4)).

Example:

```json
{
  "broker_id": "01JADZBRKRAKM4P6R8S0V2W4XT",
  "domain": "leaf-a",
  "event_path": { "base_url": "https://broker.example.test:7443/trenza", "generations": ["v1"] },
  "enrollment": { "base_url": "https://broker.example.test:7444/enroll", "generations": ["v1", "v1.1"] },
  "limits": { "transport_ceiling_bytes": 1048576, "inline_limit_bytes": 524288, "max_fetch_wait_seconds": 30 },
  "content_encodings": ["identity"],
  "supported_minors": [0, 1, 2]
}
```

### 3.2 Base URL and path generation

The URL of an event-path resource is the event path's `base_url`, then `/`,
then the generation name, then the resource path of §3.3. With the example
above, the submission URL is `https://broker.example.test:7443/trenza/v1/events`.

- The first event-path generation is `v1`. [TRZ-HTTP-012] A broker that serves a client MUST
  serve generation `v1`.
- [TRZ-HTTP-013] A broker MUST answer every request for a generation that it does not serve
  with `404 Not Found` or `405 Method Not Allowed`.
- [TRZ-HTTP-014] A client that tries a newer generation, with the method that the newer
  generation prescribes for the resource, MUST fall back to an older one only
  when the broker answers `404` or `405`. Any other status is an answer of the
  generation that the client tried.
- [TRZ-HTTP-015] A broker MUST NOT answer `404` or `405` to a request that uses an allowed
  method on an existing resource of a generation it serves, so that the
  fallback of the previous rule stays unambiguous. The one other use of `405`
  is a method that the resource does not allow (the next rule); a client that
  uses the prescribed method never meets it.

The enrollment channel keeps its own path generations `/enroll/v1` and
`/enroll/v1.1` (PROTOCOL.md §19).

### 3.3 Resources of generation `v1`

| Method | Resource path | Exchange | Authentication |
|---|---|---|---|
| `POST` | `/v1/events` | X2 event submission, X3 stream registration (§6) | the transport credential (§4) |
| `GET` | `/v1/streams/{store_label}` | X4 stream-registry read (§7) | the transport credential (§4) |
| `GET` | `/.well-known/trenza` (on the origin, not under `base_url`) | discovery (§3.1) | none |

- [TRZ-HTTP-016] A broker MUST answer a request with a method that a resource does not allow
  with `405 Method Not Allowed` and an `Allow` header that lists the allowed
  methods.

## 4. Authentication and credential carriage (X1)

Every request on the event path carries the **transport credential**: the
non-empty, unpadded base64url string that a `CredentialResult` or an
`EnrollResult` issued (PROTOCOL.md §17.2.1, §17.2.2). Its characters are a
subset of the `token68` syntax of RFC 9110, so it is carried unchanged.

- [TRZ-HTTP-017] Every request to an event-path resource MUST carry the header
  `Authorization: Bearer <transport_credential>` ([RFC 6750](https://www.rfc-editor.org/rfc/rfc6750)).
- The scheme name `Bearer` is case-insensitive (RFC 9110 §11.1); the
  credential after it is compared exactly.
- [TRZ-HTTP-018] A client MUST NOT send the transport credential in a URL, in a query
  parameter or in a cookie, and a broker MUST NOT accept it there.
- [TRZ-HTTP-019] For every request, the broker MUST resolve the credential to
  `(actor_id, host_id, credential_id)`.
- [TRZ-HTTP-020] The broker MUST take `actor_id` and `host_id` only from that resolution and
  MUST NOT derive them from the envelope, a header or the URL.
- [TRZ-HTTP-021] A broker MUST answer a request that carries no `Authorization` header, a
  header that is not a `Bearer` credential, or a credential that it cannot
  resolve, with `401 Unauthorized`, the error code `unauthenticated` and the
  header `WWW-Authenticate: Bearer realm="trenza"`.
- [TRZ-HTTP-022] The broker MUST apply the **transport fence** of PROTOCOL.md §17.2 to the
  resolved credential on every request. A request with a revoked credential,
  or from a suspended or retired principal, is answered `403 Forbidden` with
  `principal_retired`, else `principal_suspended`, else `credential_revoked`.
- [TRZ-HTTP-023] The broker MAY check the fence before it reads the body, but the check that
  decides the outcome MUST be evaluated atomically with the request's durable
  effect (PROTOCOL.md §9, §17.2).

**No session.** The event path holds no session state (PROTOCOL.md §17.2,
"Per-event stateless authentication"; §22.3, BR7).

- [TRZ-HTTP-024] A broker MUST NOT require a request on the event path to follow another
  request, a login exchange or a session token.
- [TRZ-HTTP-025] A broker MUST NOT set a cookie on an event-path response, and a client MUST
  ignore a cookie that a response sets.
- [TRZ-HTTP-026] A client MAY reuse a connection for several requests, and MAY run requests
  concurrently on HTTP/2, within the ordering rule of §6.4.

**Connection loss.** A connection that fails holds nothing the protocol needs.
A request whose response did not arrive has an unknown outcome. §6.5 defines
the recovery for a submission. A stream-registry read writes nothing; a client
repeats it.

### 4.1 The endpoint that receives a credential

A certificate that is valid for a host name does not show that the host may
receive the credential of a given broker. A local address does not show this
either: another process can listen on it. Before a client uses an endpoint, on
its own host or off-host, it therefore establishes that the endpoint belongs to
the broker.

- The **issuing broker** of a transport credential is the broker whose
  `broker_id` was authenticated in the enrollment exchange that issued the
  credential (PROTOCOL.md §17.2.1, §17.2.2). A client that did not run this
  exchange, for example a browser, gets the `broker_id` with the credential.
- An **authorized origin** of a broker is an origin (scheme, host and port;
  RFC 9110 §4.3.1) that the client's **trusted configuration** names for the
  `broker_id` of that broker. The trusted configuration is the source of the
  client's authority anchor, or a source that the operator of the client trusts
  equally. An event-path `base_url` that this configuration gives for the broker
  makes its origin an authorized origin.
- An **authorized local endpoint** of a broker is a loopback TCP address with its
  port, or a local socket, on the client's own host, that the trusted
  configuration names for the `broker_id` of that broker. A runtime file that the
  broker writes inside the credential-file boundary of PROTOCOL.md §17.1.1 is
  such a configuration, for example the file that also holds the credential.

[TRZ-HTTP-140] A client MUST NOT send a transport credential or a request body to
an event-path resource until one of these bindings holds between the connection
and the issuing broker:

1. **Key binding.** The public key of the server certificate is the `broker_key`
   of an attestation of the issuing broker that the client accepts at that time
   by the anchor checks of PROTOCOL.md §17.2.1. The issuer, chain, validity dates
   and names of the certificate are not relevant.
2. **Name binding.** The origin of the request is an authorized origin of the
   issuing broker, and the client verified the certificate for the host of that
   origin (RFC 9110 §4.3.4) against the certificate issuers that its
   configuration accepts.
3. **Local binding.** The client connects directly to an authorized local endpoint
   of the issuing broker. This binding needs no TLS. It is the only binding that
   permits cleartext (`TRZ-HTTP-004`).

[TRZ-HTTP-141] A client MUST NOT add an authorized origin or an authorized local
endpoint because of a discovery document, a redirect, a DNS or mDNS answer, or
any other response from the network. This includes a response that came from the
client's own host. [TRZ-HTTP-142] When no binding holds, the client MUST withhold
the request; the outbox entry stays `queued_client` (PROTOCOL.md §7).

This binding defines no redirect. [TRZ-HTTP-143] A client that follows a redirect
of an event-path request MUST apply `TRZ-HTTP-140` to the target as to any other
endpoint, before it sends the credential or the body there. A target on a loopback
address is no exception.

These rules give the following results. In each row, the client holds a
credential of broker A.

| The endpoint | The server certificate | Result |
|---|---|---|
| From configuration, named for A | Valid for the host, from an accepted issuer | The client sends the request (name binding). |
| From configuration, named for A | Not valid for the host, and its key is not the attested `broker_key` of A | The client withholds the request. |
| From configuration, but named for another broker, or for no broker | Valid for the host | The client withholds the request, unless the key binding holds. |
| From a discovery document, on an origin that is not authorized for A | Valid for the host | The client withholds the request, unless the key binding holds. |
| From a discovery document, on an origin that is not authorized for A | Its key is the attested `broker_key` of A | The client sends the request (key binding). |
| The target of a redirect, on an origin that is not authorized for A | Valid for the host | The client withholds the request, unless the key binding holds. |
| A loopback address and port, or a local socket, from configuration, named for A | None (cleartext) | The client sends the request (local binding). |
| A loopback address and port, or a local socket, from configuration, but named for another broker, or for no broker | None (cleartext) | The client withholds the request. |
| A loopback address or a local socket from a discovery document or a redirect, not authorized for A | None (cleartext) | The client withholds the request. |

- **A TLS-terminating proxy** does not hold the `broker_key`. Its clients use the
  name binding.
- **A browser client** cannot read the server key. It uses the name binding, with
  the issuers that the browser accepts.
- **Rotation of the `broker_key`** has no effect on the name binding. With the key
  binding, a client that does not yet accept an attestation of the new key
  withholds the request. A preflight on the enrollment channel (§9.1) supplies
  the current attestation.
- **A loopback TCP port** has no file boundary. When the broker is stopped, a
  process of another user can listen on its port and receive the credential. The
  local binding accepts this risk. An operator who does not accept it uses a local
  socket in a directory that only the user of the broker can write, or TLS on the
  loopback address with the key binding.

The enrollment channel has its own rule: there, only the preflight authenticates
the peer (`TRZ-HTTP-068`, `TRZ-HTTP-069`).

## 5. Messages, encoding and errors

### 5.1 Common rules

- [TRZ-HTTP-027] Every request body and every response body of this binding MUST be a JSON
  document (`Content-Type: application/json`) in the closed I-JSON domain of
  PROTOCOL.md §4.2.
- [TRZ-HTTP-028] Every response to an authenticated request MUST carry
  `Cache-Control: no-store`.
- [TRZ-HTTP-029] A reader MUST ignore a member of a binding message that it does not know.
  Binding messages are **open** shapes: a new optional member stays in its
  generation, and a change of meaning is a new generation. The envelope inside
  a submission keeps its own rules (PROTOCOL.md §4.2, §19).

### 5.2 The error body

Every refusal that this binding defines carries an error body. Its members:

| Member | Req | Type | Meaning |
|---|---|---|---|
| `error` | R | string | The typed refusal code (PROTOCOL.md §22.4 and the code that §9, §4 or [`event-schemas.md`](../event-schemas.md) names). |
| `phase` | C | `"A"` or `"B"` | The admission phase of PROTOCOL.md §9. Present on every refusal of a submission except the ones that §5.3 marks "none". |
| `event_id` | C | string | The submitted `event_id`, when the body parsed as an envelope with a string `event_id`. Absent with `envelope_unparseable` and `unsupported_schema_major`, and with a refusal of steps 1 to 5 of §5.4, which come before the parse. |
| `replayed` | C | boolean | Present on a permanent Phase B refusal (`422`): `true` when the response is an exact replay of a stored refusal (§6.3). |
| `missing` | C | object | Present on `history_expired` (§8.5): the range `{from_recv_seq, to_recv_seq}` that the history no longer holds. |

- [TRZ-HTTP-152] A broker MUST NOT send a member of this table with Req `C` when the
  condition of the member does not hold. A member that this table does not have is
  permitted (§5.1).
- [TRZ-HTTP-030] A client MUST dispatch on `error`. The status code only classifies the
  refusal (§5.3).

### 5.3 Status codes

| Status | Class (PROTOCOL.md §22.3, BR3) | Codes | `phase` |
|---|---|---|---|
| `200 OK` | success | — | — |
| `400 Bad Request` | malformed | `envelope_unparseable`, `unsupported_schema_major`; `store_label_invalid` (§7); every other Phase A code not listed in this table | `A`, or none on §7 |
| `401 Unauthorized` | unauthenticated | `unauthenticated` | `A` on a submission, none on §7 |
| `403 Forbidden` | refused by the fence or by authorization | `principal_retired`, `principal_suspended`, `credential_revoked`, `principal_mismatch`, `host_mismatch`, `sig_missing`, `sig_invalid`, `alg_unsupported`, `authority_invalid` | `A` on a submission, none on §7 |
| `404 Not Found` | generation or resource not served | — (the body is not specified) | none |
| `405 Method Not Allowed` | method not allowed | — (the body is not specified) | none |
| `409 Conflict` | conflict | `stream_unregistered`, `stream_key_conflict`, `stream_id_conflict`, `epoch_stale`, `epoch_gap`, `seq_stale`, `seq_gap`, `event_id_reuse` | `A` |
| `413 Content Too Large` | too large | `request_too_large` | none |
| `415 Unsupported Media Type` | malformed | `unsupported_media_type`, `unsupported_content_encoding` | none |
| `410 Gone` | expired (enrollment channel only, §9.5) | `challenge_expired`, `token_expired` | none |
| `422 Unprocessable Content` | permanent content rejection | every permanent Phase B code | `B` |
| `503 Service Unavailable` | transient | `outbox_full`, `temporarily_unavailable` | `B` |
| `400 Bad Request` | malformed, on the resources of §8 | `request_invalid` | none |
| `403 Forbidden` | refused by authorization, on the resources of §8 | `fetch_endpoint_mismatch` (§8.2) | none |
| `409 Conflict` | conflict, on the resources of §8 | `stale_delivery` (§8.3) | none |
| `410 Gone` | expired, on the resources of §8 | `fetch_expired` (§8.2), `history_expired` (§8.5) | none |
| `503 Service Unavailable` | transient, on the resources of §8 | `outbox_full`, `temporarily_unavailable` (§8.1) | none |

- [TRZ-HTTP-031] A broker MUST answer each refusal code with the status of this table. A
  Phase A code that the table does not list is answered `400`; a permanent
  Phase B code is always answered `422`; a transient refusal is always
  answered `503`.
- [TRZ-HTTP-032] A `503` response MUST carry a `Retry-After` header with a delay in seconds.
  The delay is a decimal integer that is `0` or more, and not an HTTP date
  ([RFC 9110 §10.2.3](https://www.rfc-editor.org/rfc/rfc9110#section-10.2.3)). This
  form applies to each `503` of this binding, the enrollment channel included.

A client that receives a code it does not know acts on the status:

| Status | Client action on an unknown code |
|---|---|
| `400`, `401`, `403`, `409` | The submission was not recorded. The entry stays `queued_client`. The client retries per policy, resequences (PROTOCOL.md §3.3) or escalates. |
| `422` | The submission was rejected permanently. The client marks the outbox entry `rejected` (PROTOCOL.md §9). |
| `503` | Nothing was recorded. The client repeats the identical request after `Retry-After` (§6.5). |

### 5.4 Check order

A request can have several defects. A broker answers the first defect in this
order, so that every implementation gives the same answer:

1. **Resource.** An unknown generation or resource → `404`. A method the
   resource does not allow → `405`.
2. **Authentication** (§4) → `401 unauthenticated`.
3. **Transport fence** (§4) → `403` with the fence code.
4. **Media type and coding** (§6.1) → `415`.
5. **Size** (§6.2) → `413 request_too_large`.
6. **Parse** (§6.1) → `400 envelope_unparseable`.
7. **Admission** of PROTOCOL.md §9, only for an event submission (§6): the `schema_major` and the binding members
   (`400 unsupported_schema_major`, `400 envelope_unparseable`), then the identity binding (`principal_mismatch`,
   `host_mismatch`), then the exact replay or the reuse of an `event_id`
   (§6.3), then the rest of Phase A, then Phase B.

- [TRZ-HTTP-033] A broker MUST apply the checks of steps 1–6 in the order of this list.
- [TRZ-HTTP-034] A broker MUST check the identity binding before it looks up the `event_id`,
  so that an exact replay never bypasses the transport fence or the identity
  binding (PROTOCOL.md §9).

Within Phase B, `TRZ-ACC-004` states the order of the JSON domain, the inline limit,
the allowed types, the checks of a carrier, the other checks of the event itself, and
the checks that need the enrollment state of a principal. PROTOCOL.md §9 fixes no order
within the rest of Phase A, and none within one of the last two groups. A conformance
fixture of this binding therefore has at most one defect in each of these three places.

## 6. Event submission (X2)

### 6.1 Request

```http
POST /trenza/v1/events HTTP/1.1
Host: broker.example.test:7443
Authorization: Bearer <transport_credential>
Content-Type: application/json

{"event_id":"01JADZ8Q2K7B9V6X0M3F5R8V20","schema":"trenza.event","schema_major":1, … }
```

- [TRZ-HTTP-035] A client MUST submit one event per request, as `POST /v1/events`.
- [TRZ-HTTP-036] The request body MUST be the envelope itself (PROTOCOL.md §4.3), unwrapped
  and unchanged, with `Content-Type: application/json`.
- [TRZ-HTTP-037] A broker MUST accept the media type `application/json` with no parameter or
  with the single parameter `charset=utf-8`, and MUST answer any other media
  type with `415 unsupported_media_type`.
- [TRZ-HTTP-038] A client MAY compress the body with a content coding that the discovery
  document lists in `content_encodings` (PROTOCOL.md §4.2). [TRZ-HTTP-039] A broker MUST
  answer a content coding that it does not accept with
  `415 unsupported_content_encoding`.
- [TRZ-HTTP-040] A broker MUST answer a body that is not a JSON text whose top-level value is
  an object with `400 envelope_unparseable` (Phase A, nothing recorded).

Compression does not change the event's identity. The signature and the
`core_digest` cover the JCS form of the producer-signed core (PROTOCOL.md
§4.7), not the transported bytes.

### 6.2 Size limits

The **transport ceiling** of generation `v1` is **1 MiB** (1,048,576 bytes) of
decoded request body. The inline limit of PROTOCOL.md §11.1 is 512 KiB
(524,288 bytes) of encoded event.

- [TRZ-HTTP-041] A broker MUST carry a submission whose decoded body is at most the inline
  limit to admission intact.
- [TRZ-HTTP-042] A broker MUST refuse a request whose decoded body is larger than the
  transport ceiling with `413 request_too_large`. [TRZ-HTTP-043] It MUST stop reading the
  body at the ceiling, and it MUST record nothing for the request.
- [TRZ-HTTP-044] A broker MUST judge a submission whose decoded body is larger than the
  inline limit and at most the ceiling in Phase B, like any other content
  check (PROTOCOL.md §9, §11.1). Phase A comes first and does not
  look at the inline limit. A submission that breaks a Phase A rule thus gets the
  Phase A refusal, for example `400 envelope_unparseable` for a missing `stream_id` in an event of `schema_major` 1,
  and a submission that reaches the lookup of a stored `event_id` gets the answer of §6.3. Only a fresh submission that passes Phase A
  gets `422 inline_event_too_large`, unless the document is outside the closed JSON
  domain, which the broker checks first in Phase B (`TRZ-ACC-004`).

A broker can refuse on `Content-Length` before it reads any byte. With a
content coding, the limits apply to the decoded body.

### 6.3 Responses

**Accepted.** The broker durably accepted the event (PROTOCOL.md §9). The
response is `200` with this body:

```json
{
  "result": "accepted",
  "ack": "persisted_local",
  "event_id": "01JADZ8Q2K7B9V6X0M3F5R8V20",
  "stream_id": "01JADZSTRMAKM4P6R8S0V2W4XQ",
  "stream_epoch": 3,
  "producer_seq": 18,
  "origin_seq": 4211,
  "broker_time": "2026-12-02T18:04:11.532Z",
  "replayed": false
}
```

- [TRZ-HTTP-045] A broker MUST send an accepted response only after the acceptance
  transaction of PROTOCOL.md §9 has committed. The response reports
  `persisted_local`, rung 2 of the ladder (PROTOCOL.md §7), and never a
  provisional outcome.
- [TRZ-HTTP-046] `origin_seq` and `broker_time` MUST be the values that the acceptance index
  records for the event (PROTOCOL.md §10.3).

**Exact replay.** The acceptance index already holds the `event_id` with an
equal producer key and an equal submission identity (PROTOCOL.md §10.3).

- [TRZ-HTTP-047] A broker MUST answer an exact replay with the stored outcome: the same status
  and the same members as the original answer, with `replayed: true`. An exact
  replay of an accepted event is `200` with the stored `origin_seq` and
  `broker_time`. An exact replay of a rejected tombstone is the stored `422`
  refusal.
- [TRZ-HTTP-048] A client MUST treat an exact replay of an accepted event like a fresh
  acceptance: the entry reaches `persisted_local`.

A document outside the closed JSON domain has no `core_digest` (PROTOCOL.md
§4.2). It is therefore never an exact replay of a stored core. Its submission
identity is the digest of its octets (PROTOCOL.md §10.3). [TRZ-HTTP-144] For this
digest, a broker MUST use the octets of the request body after it removes the
content coding. A repeat of the same octets is the exact replay of the stored
refusal. A document with other octets, for example with one more space, is a reuse
of the `event_id`.

**Reuse of an `event_id`.** The acceptance index holds the `event_id` with a
different producer key or a different submission identity. The broker answers
`409 event_id_reuse` (Phase A, PROTOCOL.md §22.4). Nothing is recorded.

Both answers come from the lookup in step 7 of §5.4. A request that an earlier check
refuses does not reach it, whatever the index holds (PROTOCOL.md §10.3).

- [TRZ-HTTP-049] A client that receives `event_id_reuse` MUST mint a new `event_id` before it
  submits the differing core.

**Structure errors.** PROTOCOL.md §9 decides the phase. The broker judges `schema_major`
first: a valid higher one is `400 unsupported_schema_major`, also when another binding
member has an error (`TRZ-ACC-002`). Every other error in a binding member, its form
included, is `400 envelope_unparseable` (`TRZ-ACC-001`). This includes a `schema_major`
that is not valid, for example one outside the closed JSON domain. Both refusals are
Phase A, and the position stays free. A required signature that is missing or not
valid is also a Phase A refusal (`403`, PROTOCOL.md §9).
Every other structure error of a bound candidate at the next position is `422` in
Phase B, and the position is consumed. The first registration of a stream is the
exception: when the broker refuses its `stream.start` with `422`, it records nothing
and the position `(1, 1)` stays free (PROTOCOL.md §9).

**Phase A refusal.** The candidate could not be bound to a principal, a stream
and a position (PROTOCOL.md §9). Nothing is recorded and no sequence number is
consumed. The status is `400`, `401`, `403` or `409` (§5.3). The client keeps
the entry `queued_client` and retries per policy or resequences (PROTOCOL.md
§3.3, §9).

**Permanent Phase B refusal.** The candidate is bound and next in sequence, and
a content check failed (PROTOCOL.md §9). The broker records a rejected tombstone
and consumes the sequence number. The response is `422`:

```json
{ "error": "presence_invalid_state", "phase": "B", "event_id": "01JADZ8Q2K7B9V6X0M3F5R8V14", "replayed": false }
```

The first `stream.start` of a stream is the exception of PROTOCOL.md §9: its
permanent Phase B refusal records nothing. A repeat of that request is
therefore judged again and answered with `replayed: false`.

**Transient refusal.** The broker cannot take the candidate now and records
nothing: `outbox_full` (PROTOCOL.md §9, §12.3) or `temporarily_unavailable`
(PROTOCOL.md §22.4). The response is `503` with `Retry-After`.

### 6.4 Ordering

- [TRZ-HTTP-050] A client MUST NOT have more than one submission of one stream in flight. A
  submission is in flight from the moment the client sends it until the client
  receives a response that §5.3 defines.
- [TRZ-HTTP-051] A client MAY have submissions of different streams in flight at the same
  time, on one connection or on several.

HTTP does not reorder one request and its response, and the one-in-flight rule
means that the broker never sees two candidates of one stream at once.

### 6.5 Lost responses and retry (X7, submission)

A response is **lost** when the client receives no response, or receives a
response that this binding does not define: for example a `502` from an
intermediary, or a `5xx` without an error body. The outcome is then unknown:
the broker may have committed the event or not.

- [TRZ-HTTP-052] A client MUST recover a lost response by repeating the **identical
  submission**: an envelope with the same `event_id` and the same
  producer-signed core (PROTOCOL.md §4.7), on the same connection or on a new
  one.
- [TRZ-HTTP-053] A client MUST NOT mint a new `event_id`, and MUST NOT re-sign the core, to
  recover a lost response.
- [TRZ-HTTP-054] Until the client receives a response that §5.3 defines, the entry MUST stay
  `queued_client`, and the submission stays in flight for the rule of §6.4.
- [TRZ-HTTP-055] A client SHOULD wait an increasing delay between repeats of one submission,
  and MUST NOT repeat a submission before the delay that a `Retry-After` header
  states.

The broker judges the repeat as any other submission, in the order of §5.4. When the
repeat reaches the acceptance index and the index holds the `event_id`, §6.3 gives the
answer: the stored outcome, or `409 event_id_reuse` when the index holds a different
submission. When the index does not hold the `event_id`, the answer is a fresh decision
(PROTOCOL.md §10.4). The rebuild barrier finishes every reservation before the broker
answers a submission (PROTOCOL.md §9). An exact replay never bypasses the transport fence (§5.4): a
repeat with a credential that was revoked meanwhile is refused with the fence
code, not answered with the stored outcome.

The supported minors of the broker do not prevent the repeat of a carrier, also after
a rollback of the broker. They apply only before the submission record of the carrier
(PROTOCOL.md §19, `TRZ-VER-007`).

A repeat may carry a different transport credential for the same
`(actor_id, host_id)`, for example after a credential re-issuance (PROTOCOL.md
§17.2.2). The exact replay compares the `event_id`, the producer key and
the submission identity (PROTOCOL.md `TRZ-RPL-006`), not the credential.

### 6.6 Stream registration (X3)

A stream is registered by its first `stream.start` (PROTOCOL.md §3.3). The
binding has no separate registration exchange: the client submits the
`stream.start` with §6.1, and the response is one of §6.3.

- On `409 stream_key_conflict`, the client reads the registry (§7). When the read
  gives `live`, the client has two options: it resumes the registered stream, or it
  chooses a different `store_label` (PROTOCOL.md §3.3). When the read gives `none`,
  the other stream has released the key: the key is not bound now, and the refusal
  consumed nothing (PROTOCOL.md §9).
- `409 stream_id_conflict` has two causes: the `stream_id` is bound or reserved to a
  different key, or the stream is retired (PROTOCOL.md §3.3). In both cases, the
  client mints a new `stream_id`.

## 7. Stream-registry read (X4)

The stream-registry read is the authenticated, write-free read that a client
uses after the loss of its client store or after `stream_key_conflict`
(PROTOCOL.md §3.3, §8.2).

```http
GET /trenza/v1/streams/default HTTP/1.1
Host: broker.example.test:7443
Authorization: Bearer <transport_credential>
```

The path segment is the `store_label`. The registry key is
`(actor_id, host_id, store_label)`, with `actor_id` and `host_id` from the
credential (§4). A client therefore reads only the keys of its own principal on
its own host.

- [TRZ-HTTP-056] A broker MUST answer a `store_label` outside the grammar
  `[A-Za-z0-9._~-]{1,64}` of PROTOCOL.md §3.3 with `400 store_label_invalid`.
- [TRZ-HTTP-057] A broker MUST answer a valid read with `200` and the registry entry of the
  key: `state: "live"` with `stream_id`, `last_epoch` and `last_seq` when the
  key binds a live stream, and `state: "none"` otherwise.
- [TRZ-HTTP-058] The read MUST write nothing: no registry change, no reservation and no
  acceptance-index entry (PROTOCOL.md §3.3, §8.2).

```json
{ "store_label": "default", "state": "live", "stream_id": "01JADZSTRMAKM4P6R8S0V2W4XQ", "last_epoch": 3, "last_seq": 17 }
```

```json
{ "store_label": "default", "state": "none" }
```

A key whose stream was retired, or whose entry expired, reads as `none`. A
missing entry is `200` with `state: "none"`, never `404`, because `404` is the
generation fallback of §3.2.

The client acts on the read as PROTOCOL.md §3.3 states. On `live`, the action
depends on the cause of the read:

- After the loss of its store, the client resumes the registered `stream_id` with a
  signed `stream.start` at `(last_epoch + 1, 1)`.
- After `stream_key_conflict`, the client has the two options of §6.6.

`none` means that no live stream is bound to the key. It does not say why: an expired
entry, a retired stream and a key that was never bound give the same answer.

After `stream_key_conflict`, `none` gives the client only the two facts of §6.6: the key
is not bound now, and the refusal consumed nothing. The table below and its examples do
not apply to this read, also when the store of the client is intact.

For every other read, the action depends on what the client knows:

| What the client knows | Action after `none`, when the read does not follow `stream_key_conflict` | Rule in PROTOCOL.md §3.3 |
|---|---|---|
| Its store is lost. | It mints a new `stream_id` at epoch 1. | Recovery after client-store loss |
| Its store is intact, and it knows that the broker accepted the retirement of the stream. | It mints a new `stream_id` at epoch 1. | Reverse uniqueness |
| Its store is intact, the broker accepted an earlier opening event of the stream, and the client knows of no accepted retirement. | It keeps its `stream_id`, opens the next epoch and puts the queue of the earlier epoch in quarantine. If the broker answers `stream_id_conflict`, the stream is retired, and the client mints a new `stream_id` at epoch 1. | Intact store reconnecting after registry expiry |

No client is in two rows. For example, an intact store that opened epoch 2 sends a signed
`stream.start` at `(3, 1)` with the same `stream_id`. A store that got the acceptance of its
`stream.end {retire: true}` at `(3, 18)` opens a new `stream_id` at `(1, 1)`, and does not try
`(4, 1)`.

In contrast, stream A expires, stream B binds the key, and the store of A sends its
`stream.start` at `(3, 1)`. The broker answers `stream_key_conflict`. B then retires, and
the store reads `none`. This read follows the conflict, so the table gives no action for it.

This section is not a complete recovery procedure. It does not say what a client does
after a `none` that follows `stream_key_conflict`, after a lost answer to an opening
event, or when two stores use one `stream_id`.

## 8. Delivery, delivery acknowledgement, inbound resumption and query (X5–X8)

This section carries the consuming exchanges. A receiver **fetches** the events
that it is entitled to (X5), **acknowledges** each delivery attempt (X6),
**resumes** after a lost response or a disconnect (X7), and **queries** the
search projection with an inbound cursor (X7, X8). The delivery exchange is the
pull model: a client-minted `fetch_id`, a per-attempt
delivery token, an acknowledgement with the outcome `processed`, `nak` or `term`,
and the lost-response rule by `fetch_id`. The delivery semantics are those of
PROTOCOL.md §6 and §7; this section adds no new delivery state.

### 8.1 Resources, the endpoint and common rules

| Method | Resource path | Exchange | Authentication |
|---|---|---|---|
| `POST` | `/v1/fetch` | X5 delivery fetch (§8.2) | the transport credential (§4) |
| `POST` | `/v1/acks` | X6 delivery acknowledgement (§8.3) | the transport credential (§4) |
| `POST` | `/v1/query` | X8 query and the X7 inbound cursor (§8.5) | the transport credential (§4) |

- [TRZ-HTTP-104] A broker that serves generation `v1` MUST serve the three
  resources of this table, in addition to the resources of §3.3.

The **endpoint** of a request is the credential `(actor_id, host_id,
credential_id)` that §4 resolves for it. The **recipient keys** of an endpoint
are the principal `actor_id` alone, for the principal-wide delivery rows, and
the pair `(actor_id, host_id)`, for the host-keyed delivery rows (PROTOCOL.md
§6.1, §6.2). A delivery row is host-keyed when its event is a `host` broadcast or
a `direct` event to a `stream` target. Every other row is principal-wide.

- [TRZ-HTTP-105] A broker MUST give an endpoint only the delivery rows of its
  recipient keys. [TRZ-HTTP-106] A broker MUST NOT give a host-keyed row to an
  endpoint of another host of the same principal (PROTOCOL.md §6.1).
- [TRZ-HTTP-107] A broker MUST apply steps 1–6 of the check order of §5.4 to the
  resources of this section, with one change at step 6: a body that is not a JSON text
  whose top-level value is an object, or that is outside the closed I-JSON domain
  (§5.1), is answered `400 request_invalid`. Step 7 is only for an event submission.
  After step 6, `TRZ-HTTP-108` and then the checks of the resource itself apply.
- [TRZ-HTTP-108] After step 6, a broker MUST answer a body that lacks a required
  member of the resource, or carries a member of the wrong type or out of its
  range, with `400 request_invalid`. Nothing is recorded.
- A refusal of this section carries no `phase` member: the admission phases of
  PROTOCOL.md §9 belong to a submission.
- [TRZ-HTTP-109] A broker that cannot take a fetch, an acknowledgement or a query
  now MUST answer `503` with `Retry-After` and the code `outbox_full` or
  `temporarily_unavailable` (PROTOCOL.md §12.3, §22.3 BR10), and MUST record
  nothing for the request. `outbox_full` applies when the broker-authored
  receipts (§8.3) do not fit its own outbox.

Times in the messages of this section are RFC 3339 `date-time` strings in UTC
with the `Z` suffix and millisecond precision.

### 8.2 Delivery fetch (X5)

```http
POST /trenza/v1/fetch HTTP/1.1
Host: broker.example.test:7443
Authorization: Bearer <transport_credential>
Content-Type: application/json

{"fetch_id":"01JAE0F0000000000000000001","max_events":10,"wait_seconds":25}
```

The request body:

| Member | Req | Type | Meaning |
|---|---|---|---|
| `fetch_id` | R | string | A ULID that the client mints for this fetch. Its timestamp is the client's clock. |
| `max_events` | O | integer | The most deliveries the response may carry: `1` to `100`. The default is `100`. |
| `wait_seconds` | O | integer | The **wait bound**: `0` to the discovery document's `max_fetch_wait_seconds`. The default is `0`. |

- [TRZ-HTTP-145] A client MUST mint a fresh `fetch_id` for every new fetch, and
  MUST reuse a `fetch_id` only to repeat the identical fetch after a lost
  response (§8.4) or after a `503` (§8.1). A `503` records nothing, so it
  does not use the `fetch_id`, and the identifier keeps its ordinary lifetime. The
  broker judges the repeat as any other fetch, by the list of "Judging a fetch" below:
  the identifier can be expired at that time (rule 1). A client can also mint a new `fetch_id` after a `503`.

**Long poll.** A fetch is a long poll: the broker holds the request until a row
is selectable or the wait bound passes. The wait bound is elapsed time from the
receipt of the request. It is not a comparison of clock instants.

- [TRZ-HTTP-111] A broker MUST answer a fetch with a fresh `fetch_id` (below) as soon
  as it has selected at least one row, and MUST answer it with an empty `deliveries` array when `wait_seconds`
  passes with no selectable row. [TRZ-HTTP-112] A broker MUST NOT hold a fetch
  longer than `wait_seconds`.
- [TRZ-HTTP-113] A client SHOULD keep at most one fetch in flight per endpoint,
  and SHOULD set its own response timeout above `wait_seconds`.

The generation `v1` wait bound of at most 30 seconds stays below the idle
timeouts of common intermediaries.

**Judging a fetch.** The broker resolves the `fetch_id` first, in this order:

1. **Expired identifier.** A `fetch_id` that is not a well-formed ULID, whose
   timestamp is older than the broker's replay horizon (PROTOCOL.md §10.4) or
   earlier than the broker's cutoff (below), or whose timestamp is ahead of the
   broker's clock by more than the broker's maximum clock skew, is answered
   `410 fetch_expired`.
2. **Used identifier.** A `fetch_id` that the broker has recorded is answered
   from its fetch record (§8.4). When another endpoint used it, the answer is
   `403 fetch_endpoint_mismatch`, whatever the age of the record. When this endpoint used
   it, the answer is the stored batch while the retry horizon has not passed, and
   `410 fetch_expired` when it has. The answer to this endpoint is also
   `410 fetch_expired` when the broker deleted the batch after the retry horizon had
   passed, and the horizon then increased or the clock went back.
3. **Fresh identifier.** Any other `fetch_id` selects rows.

- [TRZ-HTTP-114] A broker MUST resolve the `fetch_id` in the order of this list
  before it selects any row. [TRZ-HTTP-115] A broker MUST NOT treat an
  expired `fetch_id` as a fresh one, and MUST NOT treat a used `fetch_id` as a fresh
  one at any later time, also after an increase of its replay horizon, a restart or
  a step back of its clock.

The broker decides on the identifier in the atomic step that commits the answer, also
when the answer is empty. For a long poll, a decision at the arrival of the request is
not sufficient: during the wait, the identifier can expire, or another request can use
it.

**The cutoff.** The cutoff is an instant that the broker remembers. It never
decreases, also in the three cases of `TRZ-HTTP-115`. The broker can advance it to
its clock minus its replay horizon, and to no later instant. It can forget a used
`fetch_id` only when the timestamp of the identifier is earlier than the cutoff, and it
advances the cutoff and forgets the identifier in one atomic step. A used identifier is
thus always recorded or refused by rule 1. A broker that has forgotten no used `fetch_id`
needs no cutoff.

For example, the replay horizon is 30 days, and the broker has forgotten a used
`fetch_id` that is 31 days old. Its cutoff is then later than the timestamp of this
identifier. The operator increases the replay horizon to 60 days. Rule 1 still
answers a repeat of the identifier with `410 fetch_expired`. The same applies to an unused `fetch_id`
that is earlier than the cutoff: the client mints a new one (`TRZ-HTTP-125`).

**Selection.** A fresh fetch selects, in one transaction that ends before the
response:

1. the **held rows** of the endpoint: the rows that are `delivered` to this
   endpoint and whose acknowledgement deadline has not passed, in ascending
   `recv_seq`, with their current tokens and attempts unchanged; then
2. the **eligible rows** of the endpoint's recipient keys: the rows that are
   `entitled` and whose attempt count is below the broker's maximum number of
   attempts, in ascending `recv_seq`.

The selection stops at `max_events` rows. Each eligible row that it takes
becomes `delivered` to this endpoint, with its attempt count increased by one, a
fresh delivery token, and an acknowledgement deadline of the broker's
acknowledgement wait after the commit.

- [TRZ-HTTP-116] A broker MUST select rows as this list states, and MUST commit
  the selection, the new tokens and the fetch record before it sends the
  response (PROTOCOL.md §22.3, BR2).
- [TRZ-HTTP-117] A broker MUST mint a delivery token for every new attempt that
  no earlier attempt of any row has carried. A token is an opaque, non-empty
  string of at most 256 characters.
- [TRZ-HTTP-118] A broker MUST NOT give a row that is `delivered` to another
  endpoint or a terminal row, and MUST NOT make a new attempt of a row whose
  attempt count has reached the maximum. The attempt ceiling limits new
  attempts only: a held attempt stays held until its deadline or its
  acknowledgement, also when it is the last attempt, and a fresh fetch and a
  repeated `fetch_id` return it with its token.
- [TRZ-HTTP-119] Every fetch that the broker answers with `200` MUST consume its
  `fetch_id`, including an empty answer and an answer of held rows only.

An attempt ends at its deadline or at a `nak`. The row then returns to
`entitled`, with its attempt count kept. When its attempt count has reached the
maximum, no new attempt is allowed, and the broker records the row `exhausted`
before it judges a later request.
A row whose body ages out before a terminal state is `expired`. These transitions are
the broker's own and need no request (REFERENCE.md §7.3 describes the reference
product's machine).

**Response.** `200`, with this body:

```json
{
  "fetch_id": "01JAE0F0000000000000000001",
  "replayed": false,
  "deliveries": [
    {
      "event": { "event_id": "01JADZ8Q2K7B9V6X0M3F5R8V20", "schema": "trenza.event", "…": "…" },
      "recv_seq": 4211,
      "attempt": 1,
      "delivery_token": "dt_6f1c…",
      "ack_deadline": "2026-12-02T18:05:11.532Z"
    }
  ]
}
```

| Member | Req | Type | Meaning |
|---|---|---|---|
| `fetch_id` | R | string | The request's `fetch_id`. |
| `replayed` | R | boolean | `true` when the answer comes from the fetch record (§8.4). |
| `deliveries` | R | array | The selected rows, held rows first, then eligible rows, each group in ascending `recv_seq`. |
| `deliveries[].event` | R | object | The stored event: the envelope with the broker annotations of PROTOCOL.md §4. |
| `deliveries[].recv_seq` | R | integer | The row's local acceptance order (PROTOCOL.md §6.3). |
| `deliveries[].attempt` | R | integer | The attempt number that the token belongs to, from `1`. |
| `deliveries[].delivery_token` | C | string | The token of the attempt. Absent on a replayed answer when the attempt is no longer held by this endpoint. |
| `deliveries[].ack_deadline` | C | string | The acknowledgement deadline of the attempt. Present exactly when `delivery_token` is present. |

**Order.** The first attempts of the rows of one stream reach an endpoint in
ascending `recv_seq`, so they keep the order of PROTOCOL.md §6.3. A row that
returns to `entitled` after a `nak` or a deadline can be delivered after rows
with a higher `recv_seq`. A receiver that needs per-stream order across
redeliveries orders by `(stream_id, stream_epoch, producer_seq)`.

**Receipts.** When a fetch makes a row `delivered`, the broker records the
`delivered` rung of PROTOCOL.md §7 for its recipient. When the event is not
itself an `ack` event, the broker authors a `delivered` receipt for the
producer: an `ack` event that names the recipient (PROTOCOL.md §6.2). The
producer receives that receipt through its own fetch.

### 8.3 Delivery acknowledgement (X6)

```http
POST /trenza/v1/acks HTTP/1.1
Host: broker.example.test:7443
Authorization: Bearer <transport_credential>
Content-Type: application/json

{"event_id":"01JADZ8Q2K7B9V6X0M3F5R8V20","delivery_token":"dt_6f1c…","outcome":"processed"}
```

The request body:

| Member | Req | Type | Meaning |
|---|---|---|---|
| `event_id` | R | string (ULID) | The delivered event. |
| `delivery_token` | R | string | The token of the attempt (§8.2). |
| `outcome` | R | string | `processed`, `nak` or `term`. |

The outcomes:

| `outcome` | Meaning | The row becomes |
|---|---|---|
| `processed` | The recipient processed the event (PROTOCOL.md §7, rung 5). | `processed` (terminal) |
| `nak` | The recipient did not process the event and wants it again. | `entitled`, with the attempt count kept (the broker then records `exhausted` when the count has reached the maximum, §8.2) |
| `term` | The recipient will never process the event. | `terminated` (terminal) |

The broker finds the row of the `event_id` for the endpoint's recipient keys and
judges the acknowledgement. Every acknowledgement has exactly one of these
results:

1. **Advanced.** The row is `delivered` to this endpoint, its current token
   equals `delivery_token`, and its deadline has not passed. The broker applies
   the outcome and answers `200` with `result: "advanced"`.
2. **Replayed.** The row is terminal (`processed`, `terminated`, `exhausted` or
   `expired`). The broker changes nothing and answers `200` with
   `result: "ack_replayed"` and the stored terminal state.
3. **Stale.** There is no row of the `event_id` for the endpoint's recipient
   keys, or the row is not terminal and does not match the first case. The
   broker changes nothing and answers `409 stale_delivery`.
4. **Transient.** The broker cannot take the acknowledgement now (§8.1). It
   changes nothing and answers `503`.

- [TRZ-HTTP-120] A broker MUST judge every acknowledgement into exactly one of
  these four results.
- [TRZ-HTTP-121] A broker MUST take the endpoint from the credential (§4), never
  from the request body. Only the endpoint that holds an attempt can advance it.
- [TRZ-HTTP-122] A broker MUST commit the new row state, and the `processed`
  receipt that it authors, before it sends an `advanced` response.

The response body:

```json
{ "result": "advanced", "event_id": "01JADZ8Q2K7B9V6X0M3F5R8V20", "state": "processed", "replayed": false }
```

| Member | Req | Type | Meaning |
|---|---|---|---|
| `result` | R | string | `advanced` or `ack_replayed`. |
| `event_id` | R | string | The request's `event_id`. |
| `state` | R | string | The row's state after the request: `processed`, `entitled` or `terminated` when advanced; the stored terminal state when replayed. |
| `replayed` | R | boolean | `true` exactly when `result` is `ack_replayed`. |

**Receipts.** A `processed` acknowledgement records rung 5 of PROTOCOL.md §7.
When the event is not itself an `ack` event, the broker authors a `processed`
receipt for the producer (PROTOCOL.md §6.2). `nak` and `term` author no receipt.
The terminal states `terminated`, `exhausted` and `expired` are not ladder rungs
and are not sent to the producer.

### 8.4 Lost responses, disconnects and resumption of delivery (X7)

The delivery exchange adds no session state (PROTOCOL.md §22.3, BR7, BR8). The
broker keeps the delivery state per recipient, so a receiver needs no client
cursor to resume delivery.

- [TRZ-HTTP-123] A client MUST recover a lost fetch response by repeating the
  fetch with the same `fetch_id`, on the same connection or on a new one.
- [TRZ-HTTP-124] When rule 2 of §8.2 gives the stored batch for a repeated `fetch_id`,
  a broker MUST answer from the fetch record: the same events in the same
  order, `replayed: true`, and the token and deadline of each attempt that this
  endpoint still holds. [TRZ-HTTP-135] Such an answer MUST write nothing and select nothing. It ignores the
  `max_events` and `wait_seconds` of the repeat.
- [TRZ-HTTP-125] A client that receives `410 fetch_expired` MUST mint a new
  `fetch_id`. The rows that the lost response carried and that the endpoint
  still holds come back first in the next fresh fetch, with the same tokens.
- [TRZ-HTTP-126] A client MUST recover a lost acknowledgement response by
  repeating the identical acknowledgement.

The repeat of an acknowledgement is safe. When the first request had committed,
a repeated `processed` or `term` is answered `ack_replayed`. A repeated `nak` is
answered `409 stale_delivery` while the row is not terminal, because the attempt of
its token has ended. It is answered `ack_replayed` when the row is terminal, for example
`exhausted` after the last attempt. A client treats both answers to the repeat of a
`nak` as done.

**Disconnect.** A connection that fails holds nothing. The rows that an endpoint
holds stay held until their deadlines. The next fresh fetch of the endpoint,
from any connection, returns them first with the same tokens. A row whose
deadline passed is selected again as a new attempt.

**Replay within the horizon.** The rules of §8.2 state how long a fetch record answers
its `fetch_id`. The
broker does not forget a used `fetch_id` before its timestamp is earlier than the
cutoff (§8.2), and from then on rule 1 refuses it. A used `fetch_id` therefore never selects rows
again, also after an increase of the replay horizon.

### 8.5 Query and the inbound cursor (X7, X8)

The query exchange reads the search projection of PROTOCOL.md §13.2. It is
write-free. Its cursor is the **inbound cursor** that a client keeps in its
client store (PROTOCOL.md §8.1): a client resumes a scan from it, and a gap in
the history behind it is an explicit `history_expired` refusal (PROTOCOL.md
§13.3).

```http
POST /trenza/v1/query HTTP/1.1
Host: broker.example.test:7443
Authorization: Bearer <transport_credential>
Content-Type: application/json

{"filter":{"stream_id":"01JADZSTRMAKM4P6R8S0V2W4XQ","recv_seq_from":4200},"limit":50}
```

The request body:

| Member | Req | Type | Meaning |
|---|---|---|---|
| `filter` | O | object | The filter (below). Absent: every readable entry. |
| `cursor` | O | string | A `next_cursor` of an earlier response. |
| `limit` | O | integer | The most entries the response may carry: `1` to `1000`. The default is `100`. |

- [TRZ-HTTP-127] A request MUST NOT carry both `filter` and `cursor`. A cursor
  carries the filter of the request that started the scan. A broker answers a
  request that carries both with `400 request_invalid`.

**The filter.** The filter is an object with these members. Each member is
optional, and an entry matches when it matches every member present.

| Member | Type | An entry matches when |
|---|---|---|
| `recv_seq_from`, `recv_seq_to` | integer ≥ 1 | its `recv_seq` is at least `recv_seq_from` and at most `recv_seq_to`. |
| `broker_time_from`, `broker_time_to` | string (RFC 3339) | its `broker_time` is at least `broker_time_from` and before `broker_time_to`. |
| `origin_domain`, `routing_scope`, `type`, `actor_kind`, `actor_id`, `host_id`, `stream_id`, `subject`, `external_type`, `producer_label`, `model`, `correlation_id`, `causation_id`, `parent_id`, `conversation_id` | string | it has the member of the same name, with an equal value. |

- The filter is a closed object. [TRZ-HTTP-128] A broker MUST answer a filter
  member that this table does not define with `400 request_invalid`. The rule
  of §5.1 for unknown members does not apply inside `filter`, because an
  ignored filter member would widen the result.

An entry of the body-less set has no envelope-only member (PROTOCOL.md §13.2).
A filter on `type`, `subject`, a correlation identifier or another such member
therefore does not match it.

**Readable entries.** An endpoint reads the entries of the events that its
principal produced and of the events for which the broker holds a delivery row
of the endpoint's recipient keys (§8.1).

- [TRZ-HTTP-129] A broker MUST NOT return an entry outside the readable entries
  of the endpoint.

**The entry.** Each entry is the projection's row of one event, with these
members. The members marked "envelope" are present only in the retained-envelope
set and only when the event carries the fact.

| Member | Set | Meaning |
|---|---|---|
| `detail` | both | `envelope` for the retained-envelope set, `body-less` for the body-less set (PROTOCOL.md §13.2). |
| `event_id`, `stream_id`, `stream_epoch`, `producer_seq`, `core_digest`, `origin_seq`, `broker_time` | both | The identity and order facts of the event. |
| `origin_domain`, `recv_seq` | both | The origin domain and this domain's acceptance order. |
| `actor_id`, `host_id` | both | The producing actor and host. A retained-envelope entry carries both. A body-less entry carries both for a local event and neither for a sourced event (PROTOCOL.md §13.2). |
| `actor_kind`, `producer_time`, `type`, `priority`, `content_type`, `subject`, `routing_scope`, `routing_target`, `producer_label`, `model`, `external_type`, `correlation_id`, `causation_id`, `parent_id`, `conversation_id`, `attachments` | envelope | The envelope metadata of PROTOCOL.md §13.2 and §13.4. `routing_target` is the object `{kind, id}`. `attachments` lists one `{digest, byte_length, media_type}` per attachment, with `digest` the attachment's digest object `{alg, value}` copied unchanged from the envelope (PROTOCOL.md §11.2). |

- [TRZ-HTTP-130] An entry MUST NOT carry any part of a payload, plaintext or
  encrypted (PROTOCOL.md §13.2, §13.4).

**Response.** `200`, with this body:

```json
{
  "entries": [ { "detail": "envelope", "event_id": "01JADZ8Q2K7B9V6X0M3F5R8V20", "recv_seq": 4211, "…": "…" } ],
  "next_cursor": "qc_91b0…",
  "more": false
}
```

| Member | Req | Type | Meaning |
|---|---|---|---|
| `entries` | R | array | The matching readable entries in ascending `recv_seq`, at most `limit`. |
| `next_cursor` | R | string | An opaque cursor for the position after the last entry, or after the request's start position when `entries` is empty. |
| `more` | R | boolean | `true` when matching entries beyond `limit` exist now. |

- [TRZ-HTTP-131] A broker MUST return a `next_cursor` on every `200` response,
  also when `more` is `false`, so that a client can resume the scan later for
  newer entries.
- [TRZ-HTTP-132] A cursor MUST be opaque to the client. [TRZ-HTTP-136] A client MUST NOT
  construct or change one. A broker answers a cursor that it did not issue with
  `400 request_invalid`.

**Gaps.** The broker's **history floor** is the lowest `recv_seq` at or above
which the projection holds an entry for every accepted event. Below the floor,
retention has removed entries (PROTOCOL.md §13.1, §13.2). The **start
position** of a request is the position of its `cursor`, or the
`recv_seq_from` of its filter. A request without a start position starts at the
floor.

- [TRZ-HTTP-133] A broker MUST answer a request whose start position is below the
  history floor with `410 history_expired` and the member `missing`, the range
  `{from_recv_seq, to_recv_seq}` from the start position to the floor minus
  one. [TRZ-HTTP-137] A broker MUST NOT return a page that silently skips that range.
- [TRZ-HTTP-134] A client that receives `history_expired` MUST record the missing
  range as a gap. It then resumes with a new request whose `recv_seq_from` is
  the floor.

A client detects a gap only through `history_expired`. The `recv_seq` values
of its entries are not contiguous, because the filter and the readable entries
select a subset of the domain's acceptance order.

## 9. The enrollment channel (X9–X10)

The enrollment channel carries the exchanges of PROTOCOL.md §17.2.1–§17.2.2:
the enrollment bootstrap, the off-host preflight, the enrollment of an
additional host, the status poll and credential re-issuance. The messages, their
signatures, the check order and the record machine are those of PROTOCOL.md.
This section defines only their carriage: the listeners, the connection, the
paths, the authentication of a request, the status codes and the recovery of a
lost response. It changes no message and no state.

### 9.1 Listeners and the connection

The channel has two traces (PROTOCOL.md §17.2.1, "Server authentication").

- **Loopback.** [TRZ-HTTP-061] On one host, the enrollment channel MUST run as
  cleartext HTTP over a local socket (a Unix domain socket or a named pipe)
  whose access the operating system restricts to the user that the
  pre-enrollment credential file belongs to (PROTOCOL.md §17.1).
  [TRZ-HTTP-062] A broker MUST NOT serve the loopback trace over TCP, a loopback
  TCP address included: a TCP port has no file boundary, so it cannot
  authenticate the server. The location of the socket is configuration; the
  reference product's location is in REFERENCE.md §17.7.
- **Off-host.** [TRZ-HTTP-063] Off-host, the enrollment channel MUST run over
  TLS 1.3 that ends at the broker, with no TLS-terminating intermediary
  (PROTOCOL.md §22.3, BR7). [TRZ-HTTP-064] An intermediary MAY forward the TLS
  connection unchanged (TLS pass-through).

**The TLS certificate profile (off-host).** The server's TLS identity is the
broker's attested delegated key (PROTOCOL.md §17.2.1, §17.2.3).

- [TRZ-HTTP-065] The broker MUST present a server certificate whose subject
  public key is the `broker_key` of its effective attestation: an `ed25519` key
  in the form of [RFC 8410](https://www.rfc-editor.org/rfc/rfc8410).
- [TRZ-HTTP-066] When an attestation that rotates the `broker_key` becomes
  effective, the broker MUST present a certificate for the new key on every new
  connection.
- [TRZ-HTTP-067] The broker MUST NOT request a client certificate.
- [TRZ-HTTP-068] A client MUST NOT reject the handshake because of the
  certificate's issuer, chain, validity dates or names. [TRZ-HTTP-069] The client
  MUST record the certificate's public key as `tls_key` and MUST authenticate
  the peer only through the preflight of PROTOCOL.md §17.2.1
  (`broker_attestation.broker_key = tls_key`).

**The connection.** The **connection** of PROTOCOL.md §17.2.1 is the transport
connection: the TLS connection off-host, and the socket connection on
loopback. On HTTP/2, every stream of one connection belongs to that connection.

- [TRZ-HTTP-070] A broker MUST bind each `nonce_b` that it issues, and the
  outcome of each preflight, to the connection that carried the issuing
  response.
- [TRZ-HTTP-071] A client MUST send every message of one exchange — from the
  request that opens it to the message that answers its `nonce_b` — on one
  connection. [TRZ-HTTP-072] A client MUST NOT let its HTTP implementation
  repeat an enrollment request on another connection by itself. A message that
  answers a `nonce_b` on another connection is refused `session_mismatch`.
- [TRZ-HTTP-073] A broker SHOULD keep an idle enrollment connection open at
  least until the `expires_at` of every challenge that it issued on the
  connection. A broker that closes a connection ends the binding of every
  `nonce_b` issued on it; the client starts the exchange again (§9.7).
- Off-host, the preflight binds only the connection that it ran on.
  [TRZ-HTTP-074] A client MUST complete a fresh preflight on every new off-host
  connection before it sends any other request on it (PROTOCOL.md §17.2.1).

### 9.2 Paths and generations

The channel keeps the path generations `/enroll/v1` and `/enroll/v1.1` of
PROTOCOL.md §19 byte for byte. Each message has one path, and the
path is the same on both traces.

| Path | Request body | Body of the `200` response |
|---|---|---|
| `/enroll/v1/hello` | `EnrollHello` | `EnrollHelloResult` |
| `/enroll/v1/request` | `EnrollRequest` | `EnrollChallenge` |
| `/enroll/v1/host` | `HostEnrollRequest` | `EnrollChallenge` |
| `/enroll/v1/proof` | `EnrollProof` | `EnrollResult`, or `EnrollPending` on the pending path |
| `/enroll/v1/status_request` | `EnrollStatusRequest` | `EnrollStatusChallenge` |
| `/enroll/v1/status` | `EnrollStatus` | `EnrollStatusResponse` |
| `/enroll/v1/credential_request` | `CredentialRequest` | `CredentialChallenge` |
| `/enroll/v1/credential_proof` | `CredentialProof` | `CredentialResult`, the v1 closed shape without `key_epoch` |
| `/enroll/v1.1/credential_request` | `CredentialRequest` | `CredentialChallenge` |
| `/enroll/v1.1/credential_proof` | `CredentialProof` | `CredentialResult`, the v1.1 closed shape with `key_epoch` |

- [TRZ-HTTP-075] A client MUST send each message as `POST` to its path in this
  table, and a broker MUST serve the paths of each generation that it serves
  exactly as the table states.
- [TRZ-HTTP-076] The path of the enrollment `base_url` in the discovery document
  (§3.1) MUST be `/enroll`. A path in the table is therefore the `base_url`
  path, then `/`, then the generation, then `/`, then the message name.
- [TRZ-HTTP-077] A broker that serves the enrollment channel MUST serve
  generation `v1`. [TRZ-HTTP-078] Generation `v1.1` defines only
  `credential_request` and `credential_proof`, and a broker that serves `v1.1`
  MUST answer every other path under `/enroll/v1.1` with `404`.
- The generation rules of §3.2 apply to the enrollment generations: a broker
  answers a generation that it does not serve with `404` or `405`, and a client
  falls back only on those two codes (PROTOCOL.md §17.2.2). No other answer on a
  `v1.1` path permits a fallback to `v1`. A typed refusal ends the exchange, except
  the transient `503` of §9.5. After this `503`, and after a lost result, the client
  stays on `v1.1` and continues as §9.7 states.
  [TRZ-HTTP-079] A broker MUST NOT redirect a `v1.1` request to a `v1` path.
- A `CredentialResult` belongs to the generation that issued it.
  [TRZ-HTTP-080] A broker MUST answer the identical `CredentialProof` retry of
  PROTOCOL.md §17.2.2 only on the path of the generation that issued the stored
  result, with that stored result. [TRZ-HTTP-081] A broker MUST answer the same
  proof on the path of the other generation as a presentation of spent nonces
  (`proof_replayed`).
- On `/enroll/v1/proof`, the client tells `EnrollResult` and `EnrollPending`
  apart by their closed member sets.

### 9.3 Messages and headers

- [TRZ-HTTP-082] The body of every request MUST be exactly the message of
  PROTOCOL.md §17.2.1–§17.2.2, as JSON in the closed I-JSON domain of
  PROTOCOL.md §4.2, with `Content-Type: application/json`. [TRZ-HTTP-083] The
  body of every `200` response MUST be exactly the broker's message.
- Enrollment messages are **closed** shapes (PROTOCOL.md §19), and the
  open-shape rule of §5.1 does not apply to them. [TRZ-HTTP-084] A reader MUST
  refuse a message with a member that its shape does not list
  (`message_malformed`).
- [TRZ-HTTP-085] Every response of the enrollment channel that has a body MUST
  carry `Content-Type: application/json` and `Cache-Control: no-store`. A
  result carries a transport credential, so no cache keeps a copy of it.
- [TRZ-HTTP-086] A broker MUST NOT set a cookie on an enrollment response.
- The media-type rule of §6.1 and the transport ceiling of §6.2 apply to every
  request of the channel. [TRZ-HTTP-087] A broker MUST answer a media type other
  than `application/json` with `415 unsupported_media_type`, a content coding
  that it does not accept with `415 unsupported_content_encoding`, and a
  decoded body above the transport ceiling with `413 request_too_large`.

### 9.4 The pre-enrollment credential

A client that has no transport credential reaches the channel with a
**pre-enrollment credential** (PROTOCOL.md §17.2.1). On loopback it is the
credential that the pre-enrollment credential file holds. Off-host it is an
enrollment-only secret that the client received out of band, for example in a
provisioning bundle. It is never a transport credential, and the transport
fence of §4 does not apply to it: PROTOCOL.md §17.2 states when the broker judges the
subject state of an existing principal.

- [TRZ-HTTP-088] Every request of the channel except `hello` MUST carry the
  header `Authorization: Bearer <pre-enrollment credential>`. The scheme name is
  case-insensitive (§4).
- [TRZ-HTTP-089] The preflight is secret-free: a client MUST NOT send an
  `Authorization` header, a token or a credential on an off-host connection
  before its preflight completed, and a `hello` request carries none.
- [TRZ-HTTP-090] A broker MUST answer a request that carries no pre-enrollment
  credential, or one that it cannot resolve, with `401 Unauthorized`, the error
  code `unauthenticated` and the header
  `WWW-Authenticate: Bearer realm="trenza-enroll"`.
- [TRZ-HTTP-091] A client MUST NOT send a pre-enrollment credential in a URL, a
  query parameter or a cookie.

### 9.5 Status codes and the error body

A refusal of the channel carries the error body of §5.2 with the member `error`
only: an enrollment refusal has no `phase`, no `event_id` and no `replayed`.
The client dispatches on `error` (§5.2).

| Status | Class (PROTOCOL.md §22.3, BR3) | Codes |
|---|---|---|
| `200 OK` | success, and every state answer | — |
| `400 Bad Request` | malformed | `message_malformed` |
| `401 Unauthorized` | unauthenticated | `unauthenticated` |
| `403 Forbidden` | refused by the session binding, the broker's authority, the proof, the token, the policy or the subject state | `session_mismatch`, `authority_invalid`, `proof_invalid`, `token_invalid`, `token_audience_mismatch`, `token_binding_mismatch`, `token_host_mismatch`, `token_consumed`, `token_missing`, `kind_not_allowed`, `alg_unsupported`, `host_approval_required`, `actor_retired`, `principal_suspended` |
| `404 Not Found`, `405 Method Not Allowed` | generation or path not served; method not allowed | — (the body is not specified) |
| `409 Conflict` | replay or conflict | `proof_replayed`, `status_replayed`, `key_already_enrolled` |
| `410 Gone` | expired | `challenge_expired`, `token_expired` |
| `413 Content Too Large` | too large | `request_too_large` |
| `415 Unsupported Media Type` | malformed | `unsupported_media_type`, `unsupported_content_encoding` |
| `503 Service Unavailable` | transient | `temporarily_unavailable` |

- [TRZ-HTTP-092] A broker MUST answer each refusal of a message on the channel
  with the status of this table and the body `{"error": <code>}`.
- [TRZ-HTTP-093] A broker MUST answer a status poll that reports a state —
  `pending`, `committing`, `committed`, `activated`, `rejected`, `expired` or
  `failed` — with `200` and the `EnrollStatusResponse`. A state answer is not a
  refusal: a `rejected`, `expired` or `failed` record reaches the client as its
  signed state, never as an HTTP error.
- The refusals that a client makes on its own (`broker_unanchored`,
  `attestation_stale`, `attestation_revoked`, `clock_skew`, and
  `message_malformed` of a broker message) have no HTTP form: the client sends
  nothing further in that exchange.
- [TRZ-HTTP-146] A broker that cannot take a message now MUST answer it with
  `503`, the code `temporarily_unavailable` and a `Retry-After` header with a delay
  in seconds, and MUST record nothing and consume nothing for the message: not
  its `nonce_b`, not a token and not the state of the exchange.
- A client that receives a code it does not know acts on the status. With `503`,
  it acts as after `temporarily_unavailable` (§9.7). With every other status, it
  treats the message as refused and starts a new exchange or stops. It does not
  re-send the refused message.

### 9.6 Check order

A request of the channel can have several defects. A broker answers the first
one in this order:

1. **Path.** An unknown generation or path → `404`. A method other than
   `POST` → `405` with `Allow: POST`.
2. **Preflight (off-host).** A request other than `hello` on a connection whose
   preflight has not completed → `403 session_mismatch`. The broker examines
   nothing else about the request, the credential included (PROTOCOL.md
   §17.2.1).
3. **Authentication** (§9.4) → `401 unauthenticated`.
4. **Media type and coding** → `415`.
5. **Size** → `413 request_too_large`.
6. **Parse.** A body that is not a JSON object in the closed I-JSON domain →
   `400 message_malformed`.
7. **Availability.** A broker that cannot take the message now →
   `503 temporarily_unavailable`.
8. **The message**: the normative check order of PROTOCOL.md §17.2.1, from the
   closed value domains of the message to the last check of its exchange.

- [TRZ-HTTP-094] A broker MUST apply the checks of steps 1–6 in the order of
  this list, before the check order of PROTOCOL.md §17.2.1.
- [TRZ-HTTP-095] A broker MUST treat the preflight of a connection as completed
  once it has sent an `EnrollHelloResult` on that connection.

### 9.7 Lost responses and recovery (X9, BR8)

A response is **lost** when the client receives no response, or receives a
response that this binding does not define, for example a `5xx` without an
error body. The outcome is then unknown. Over HTTP/1.1, a connection whose
response did not arrive cannot carry another request; the client closes it.
The binding adds no recovery state: the client recovers with the continuations
of PROTOCOL.md §17.2.1–§17.2.2 (PROTOCOL.md §22.3, BR8).

Three situations are different:

| Situation | What the client observes | What the client knows | What the client does |
|---|---|---|---|
| Transient refusal | `503` with the error body of §9.5 | The broker recorded nothing. | It repeats the identical message after the delay, or starts a new exchange (`TRZ-HTTP-150`). |
| Lost result, open connection | A response that this binding does not define, for example a `500` without an error body | Nothing: the outcome is unknown. | The recovery of the table below. For a `CredentialProof`, it chooses between two actions (`TRZ-HTTP-102`, `TRZ-HTTP-148`). |
| Lost connection | The connection ends without a response | Nothing: the outcome is unknown. | The recovery of the table below, on a new connection. |

- [TRZ-HTTP-147] After a `503` of §9.5, a client MUST NOT treat the enrollment or
  the re-issuance as refused. [TRZ-HTTP-150] It MUST do one of two things: repeat the identical
  message on the same connection, in the time that the table below permits, or start a
  new exchange with a new request and fresh client nonces. Both stay on the generation that the client selected (§9.2). When that connection is lost or that time has passed, only the new
  exchange remains. This applies to every message, also to an `EnrollProof`: its
  `nonce_b` and its token are not consumed.

  | Message that got the `503` | Time for the identical repeat |
  |---|---|
  | It opens an exchange: `hello`, `request`, `host`, `status_request`, `credential_request` | While the connection is open. The broker recorded nothing and issued no challenge, so there is no `expires_at`, and the client nonce of the message is not used. |
  | It answers a challenge: `proof`, `status`, `credential_proof` | While the connection is open, before the `expires_at` of that challenge. |

- [TRZ-HTTP-149] A client MUST NOT repeat the message before the delay that
  `Retry-After` states.

- [TRZ-HTTP-096] A client MUST NOT re-send an `EnrollProof` or an `EnrollStatus`
  to recover a lost response. The one message that a client re-sends for this
  purpose is the identical `CredentialProof` below. A re-sent `EnrollProof` or `EnrollStatus`
  is refused: `proof_replayed` or `status_replayed` on its own connection,
  `session_mismatch` on another one.

| Lost response to | Recovery |
|---|---|
| `hello`, `request`, `host`, `status_request`, `credential_request` | A new exchange with a new request and fresh client nonces. |
| `proof` (`EnrollResult` or `EnrollPending`) | A status exchange for the original `enrollment_id`, on a new connection. |
| `status` (`EnrollStatusResponse`) | A new status exchange. |
| `credential_proof` (`CredentialResult`) | The identical retry while the connection is open, or a new re-issuance. After the connection is lost, only a new re-issuance. |

- [TRZ-HTTP-097] A client that lost the response to a request that opens an
  exchange MUST start a new exchange with a new request and fresh client
  nonces.
- [TRZ-HTTP-098] A client that lost the response to an `EnrollProof` MUST
  recover through an `EnrollStatus` exchange for the original `enrollment_id`, with a
  fresh `nonce_s`, on a new connection — with a fresh preflight off-host.
  [TRZ-HTTP-099] It MUST NOT start a new enrollment for that key, because the
  first proof may have consumed its token and pinned its key. The status exchange returns the
  stored `EnrollResult` while the record is `committed` (PROTOCOL.md §17.2.1).
- [TRZ-HTTP-100] A client that lost an `EnrollStatusResponse` MUST recover
  through a new status exchange: a new `EnrollStatusRequest` with a fresh `nonce_s`, its
  own `EnrollStatusChallenge` and a new `EnrollStatus`. [TRZ-HTTP-101] It MAY
  run it on the same connection while that connection stays open, or on a new
  connection.
- [TRZ-HTTP-102] A client that lost a `CredentialResult` MAY repeat the identical
  `CredentialProof` — the same bytes — on the connection that its `nonce_b` was
  issued on, before the challenge's `expires_at`. The broker answers it with
  the stored result, unless the pin state or a check that comes first refuses it
  (PROTOCOL.md §17.2, §17.2.1, §17.2.2). [TRZ-HTTP-148] A client that does not
  repeat it MUST run a new re-issuance. [TRZ-HTTP-103] After that connection is
  lost, or after `expires_at`, the client MUST run a new re-issuance with fresh
  nonces. The new result supersedes the credential that the lost result
  carried.

### 9.8 Authority artifacts (X10)

The authority artifacts of PROTOCOL.md §17.2.3 — the broker attestation, the
attestation status that names it and the root chain — travel inside the
bootstrap-carrying messages: `EnrollHelloResult`, `EnrollChallenge`,
`EnrollStatusChallenge` and `CredentialChallenge`. Generation `v1` defines no
separate resource for them. A client obtains a renewed attestation or a fresh
status from the next bootstrap-carrying message that it receives, and verifies
it from its anchor as PROTOCOL.md §17.2.1 states. The discovery document
carries no authority artifact and confers no trust (§3.1).

## 10. How this binding meets the binding requirements

| Requirement (PROTOCOL.md §22.3) | How generation `v1` meets it |
|---|---|
| BR1 Request/response correlation | HTTP pairs each response with its request. The binding adds no correlation identifier. |
| BR2 Acknowledgement return | The response to a submission carries its outcome, after the commit (§6.3). |
| BR3 Error-code mapping | The error body (§5.2) carries the typed code and the phase; the status of §5.3 only classifies it. |
| BR4 Size limits | The 1 MiB transport ceiling and the Phase B judgement above the inline limit (§6.2). |
| BR5 Ordering | One submission per stream in flight (§6.4). |
| BR6 Authentication carriage | `Authorization: Bearer` on every request, resolved per request to the credential (§4). Off-host, the client authenticates the endpoint by the key binding or the name binding (§4.1). |
| BR7 Connection-bound session state | The event path is stateless (§4). The enrollment channel is §9. |
| BR8 Reconnection and lost responses | The identical repeat of a submission (§6.5); a registry read writes nothing. The enrollment continuations are §9. |
| BR9 Version negotiation | The path generation and the `404`/`405` fallback (§3.2); the discovery document lists the generations (§3.1). |
| BR10 Flow control | `503` with `Retry-After` (§5.3). |
| BR2 Acknowledgement return — delivery | A fetch response follows the commit of its selection and fetch record; an `advanced` acknowledgement response follows the commit of the row state and its receipt (§8.2, §8.3). |
| BR3 Error-code mapping — delivery and query | The codes of §8 in the error body, classified by the rows of §5.3 for the resources of §8. |
| BR5 Ordering — delivery | First attempts in ascending `recv_seq`, held rows first; per-stream order across redeliveries by `(stream_id, stream_epoch, producer_seq)` (§8.2). Query entries in ascending `recv_seq` (§8.5). |
| BR8 Reconnection and lost responses — delivery | The identical repeat of a fetch by its `fetch_id` and of an acknowledgement by its delivery token (§8.4); held rows return on the next fresh fetch; a query is write-free and resumes from its cursor (§8.5). |
| BR10 Flow control — delivery | `503` with `Retry-After` on a fetch, an acknowledgement or a query (§8.1); the long-poll fetch bounds the rows per response by `max_events` and the wait by `wait_seconds` (§8.2). |

## 11. Security considerations

- A TLS-terminating intermediary on the event path sees the bearer credential
  and the event bodies. It is therefore inside the operator's trust boundary.
  `require_signatures` (PROTOCOL.md §17.1.1) still prevents a holder of the
  credential alone from posting as the principal.
- [TRZ-HTTP-059] A broker and a client SHOULD NOT write a transport credential to a log.
- [TRZ-HTTP-060] A broker MAY serve cross-origin requests to browser clients. A browser cannot
  run the off-host enrollment preflight, so a browser
  uses a credential that a native enrollment issued.
- The discovery document is unauthenticated. A client that follows it to a
  different host gains no trust from it (§3.1), and sends no credential there
  unless a binding of §4.1 holds.
- With the name binding, a party that can get a certificate for an authorized
  origin from an accepted issuer can receive the credential. An operator who does
  not accept this risk uses the key binding, or accepts only its own issuer.
- A cleartext loopback port gives a credential to the process that listens on it.
  §4.1 states the risk and the alternatives.
- `supported_minors` is information about compatibility. A false list can make a
  client withhold a carrier, or send one that the broker refuses. It does not
  change which events a broker accepts.

## 12. Conformance

The fixtures of this binding are the category *HTTP binding* of
[`docs/conformance.md`](../conformance.md). Each fixture is a sequence of HTTP
exchanges against a stated broker state, with the expected status, headers and
body of each response. `tools/validate_fixtures.py` recomputes every response.

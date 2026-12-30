#!/usr/bin/env python3
"""Validate the Trenza conformance fixtures.

Every fixture under ``conformance/fixtures/*.json`` is a self-describing
conformance case. This validator does NOT execute the protocol (this repository
is a specification package and holds no implementation). It enforces that the
fixture corpus is well-formed and self-consistent, so an implementation and its
conformance runner have an unambiguous, complete set of cases to check against:

- each fixture parses as JSON and carries the required metadata;
- each declares an ``expected`` outcome from a fixed vocabulary (so no fixture
  is ambiguous about accept/reject/transition behaviour);
- each names a ``category`` from the required set;
- fixture ids are unique;
- every required conformance category has at least one fixture (coverage);
- every event-shaped input obeys the v1 wire grammar (PROTOCOL.md §4.3:
  ``actor {kind, id}``, ``stream_id`` / ``stream_epoch`` / ``producer_seq``,
  the closed per-kind ``context`` schemas (including the ``external.*``
  bridge-context boundary), the closed routing matrix, the retired-name reject
  list, the closed ``stream.start`` payload, and RFC 3986 ``on_behalf_of.id``
  URIs) and the per-type schema (event-schemas.md); a ``grammar_reject`` fixture
  must actually fail that grammar;
- every ``external.*`` event carries a stored CloudEvent payload in the §15.3
  bounded profile whose lifted envelope fields agree with it;
- the three bridge fixture shapes (below) are *recomputed*, not trusted: the
  validator normalizes each arriving CloudEvent, refuses a relative ``source``
  and namespace-matches an absolute one, derives the retry-identity digest, classifies the request
  against the declared prior mapping state, and projects each egress event —
  so a fixture cannot claim an exact retry, an admission or a projection it
  does not actually have.

The validated set is ``conformance/fixtures/``. ``conformance/deferred/`` holds
the v1.x set: fixtures for deferred or SHOULD-only behaviour,
NOT globbed here. The recomputation code below also
implements some SHOULD rules of the bridge profile (time narrowings, port and percent-encoding normalization, extension typing, error
precedence); a fixture in the validated set MUST test a MUST rule and must not
depend on them.

Fixture shapes
--------------

A fixture with no ``shape`` is **event-shaped**: an ``input`` (or an ordered
``inputs`` list) plus whatever state a category needs. An optional
``input_text`` carries the event document as authored (a JSON string) and takes
precedence over ``input``: it is the only way to state a repeated member name,
which many parsers collapse (§4.2, the closed JSON domain). ``shape`` selects one of
the three bridge shapes of conformance.md §8 (all ``"category": "bridge"``):

``"shape": "bridge-ingress"`` — one HTTP request at a bridge (PROTOCOL.md §15.3):

===============  ============================================================
``policy``       the source policy: ``name`` (``[A-Za-z0-9._~-]{1,64}``),
                 ``kind`` (``service``|``device``|``human`` — the delegated
                 ``on_behalf_of.kind``), ``namespaces`` (a list of
                 ``{scheme, authority, path_prefix}`` tuples), ``routing``
                 (the bridge-owned routing object), and optionally ``type_map``
                 (``{<CloudEvents type>: external.fact|external.intent}``,
                 default ``external.fact``), ``max_event_bytes`` and
                 ``max_batch_members``. ``base_uri`` and
                 ``on_behalf_of_template`` are deferred to v1.x
                 and are refused here.
``bridge_stream``  optional prior durable state of the bridge's OWN stream,
                 ``{actor, stream_id, stream_epoch, host_id,
                 last_producer_seq}``: the identity every commit must carry and
                 the sequence the first modeled commit continues from (the
                 stream is dense per epoch). Absent → the first commit is
                 unconstrained beyond the wire grammar.
``prior``        already-admitted mapping rows, each
                 ``{source, id, admitted_digest, event_id, queued_at}``
                 (plus an optional ``outbox_compacted`` marker: the response is
                 reproduced from the mapping row, never from the outbox).
``authenticated``  optional bool, default ``true``; ``false`` → ``401``.
``outbox_capacity``  optional int: free outbox slots; fewer than the number of
                 new classes → ``503 outbox_full``, nothing committed.
``request``      ``{content_type, headers?, body | body_text}`` — ``body`` is
                 the parsed JSON value (an object for the structured mode, an
                 array for the batched mode); ``headers`` carries the ``ce-*``
                 headers of a binary-mode request. ``body_text`` is the request
                 document as RECEIVED, carried as a JSON string, and takes
                 precedence over ``body``: it is the only way to state what
                 rule 0 forbids (a repeated member name is collapsed by any
                 parser, and a lone surrogate or ``1e400`` does not survive a
                 round trip through a fixture value).
``response``     the expected ``{status, body}`` (the ingress-result schema).
``admitted``     the full ``external.*`` envelope(s) the commit produces, in
                 class order — bridge-allocated fields (``event_id``, the
                 stream fields, ``producer_seq``, and a bridge
                 ``producer_time``) are fixture-provided; the validator never
                 mints them, it only checks them.
``arrivals``     for the concurrency / crash cases, an ordered list of
                 ``{request, response?, admitted?, queued_at?, crash_after?}``
                 replacing the single ``request``/``response``; each arrival is
                 validated in order against the mapping state threaded forward
                 from the previous ones. ``crash_after`` is ``before_commit``
                 (nothing durable, no response) or ``after_commit_before_2xx``
                 (the mapping rows commit, the source never sees the 2xx).
===============  ============================================================

``"shape": "bridge-recovery"`` — one bridge store walked through the recovery of
a quarantined external event (REFERENCE.md §8.3, PROTOCOL.md §15.3):
``policy``, ``bridge_stream`` (required), ``mapping_horizon_seconds`` and an
ordered ``steps`` list. Each step is ``{op, at, durable, ...}`` with ``op`` one
of ``arrive`` (``request``, ``response``, ``admitted?`` — the transaction first
expires the ELIGIBLE mapping rows of its keys), ``rebaseline`` (``stream_epoch``,
``quarantined``: every unadmitted entry of the old epoch), ``release``
(``event_id``, ``operator``, ``note``, ``replacement``, ``crash_after?``),
``drop`` (``event_id``, ``operator``, ``note``, ``crash_after?``),
``block`` or ``reject`` (``event_id``, the current queued head),
``resequence_drop`` (``event_id``, ``stream_epoch``, ``operator``, ``note``;
the blocked-head-only control opens the next epoch),
``ack_compact`` (``event_id``), ``expire`` (``source``, ``id``),
``purge_rejected`` (``event_ids``, ``operator``, ``note``, ``crash_after?``;
the nonempty affected set for an unfiltered purge of all rejected rows, with its audit committed atomically), or
``purge_history`` (``event_ids``, ``operator``, ``note``, ``crash_after?``:
every named history row must be eligible, and the step removes them
and appends one ``purge_audit`` record in one transaction). An ``expire`` or
``purge_history`` step carrying ``refused: true`` checks an existing mapping or existing history
rows for ineligibility; the walk continues with its durable state intact. ``durable`` is
``{outbox, mapping}`` (a disposed row with its ``audit_note``, ``disposed_at``
and ``disposed_by``, plus ``released_as`` when released), the rows the step
leaves, recomputed and compared, with ``purge_audit`` (required once a purge has
committed) and ``outbox_bytes`` (optional: the bound's operand, every row's JCS
envelope bytes, history rows included). An optional fixture-level
``outbox_max_bytes`` puts the bound in force: an arrival is answered ``503
outbox_full``, writing nothing, when its rows would take the operand past the
bound (the exact bound is accepted); a refused arrival states the envelopes it
would have committed as ``projected``, validated like ``admitted`` ones, so the
bytes are never a declared number.
Without ``refused: true``, a refused operator / expiry / purge step ends the walk ``transition-invalid``;
a release whose replacement fails the wire grammar ends it ``reject`` with that
``reject_reason``.

``"shape": "bridge-egress"`` — one stored Trenza event projected to CloudEvents:
``event`` (the full envelope), ``expected`` ``accept`` with the ``cloudevent``
the structured-mode projection MUST produce, or ``reject`` with
``reject_reason: egress_incoherent``.

``"shape": "delivery-trace"`` — the broker's delivery responder and its one outbox
walked through an ordered list of requests (category ``acknowledgement``;
REFERENCE.md §7.3, §7.4, §12.1). The validator recomputes every step: the receipt
cut (an `ack`-event row authors no receipt), the outbox bound over the projected
bytes of the UN-EMITTED rows (the exact boundary is accepted; a refused decision
leaves the whole state unchanged and its ``fetch_id`` unused) and emission
releasing capacity, and compares the complete ``after`` state of each step.

``"shape": "broadcast-receipts"`` — the `ack` events a broadcast's delivery rows
produced, read as a producer reads them (category ``broadcast-fanout``;
PROTOCOL.md §6.2): the recipient member's presence and ``host_id`` rules, and the
``producer_view`` a producer may derive from the attributed receipts alone.

``"shape": "http-exchange"`` — HTTP exchanges with a broker over the mandatory
wire binding (category ``http-binding``; PROTOCOL.md §22, HTTP-BINDING.md): a
broker state (credentials, live registry entries, prior acceptance-index
entries) and ordered steps, each a request with its response or a ``lost``
response. The validator recomputes every response — the check order, the
status, the error body, the required headers, the accepted body and the
registry read — and threads the acceptance index and the registry between
steps (conformance.md §11).

``"shape": "enrollment-transcript"`` — one signed enrollment, host-enrollment or
credential-re-issuance exchange (PROTOCOL.md §17.2.1, §17.2.2; category
``enrollment``). Enrollment is not an event — events presuppose an enrolled
producer — so the unit of conformance is the whole transcript:

======================  ======================================================
``anchor``              the role whose key the client provisioned out of band.
                        There is exactly one: ``"authority"``, the domain
                        enrollment-authority key.
``keys``                ``{<role>: KeyRecord}`` for every key the transcript's
                        signatures name, roles drawn from ``authority``,
                        ``broker`` (the authority-delegated broker key),
                        ``candidate`` (the principal key, also the *pinned* key
                        in a recovery), ``impostor`` (a principal key that is
                        not the pin) and ``rogue_authority`` (a key that is not
                        the anchor). ``authority`` and ``broker`` are
                        ``ed25519``. Signers are resolved by the
                        content-derived ``key_id``.
``broker_time``         the exchange's OPENING broker instant: it MUST equal the
                        first BOOTSTRAP-carrying message's ``broker_time`` (the
                        issuance — a standalone recovery poll's
                        ``EnrollStatusChallenge`` included), and it is the
                        fallback instant for a message that states none. Every
                        other broker-side check is judged at the instant of the
                        action that performs it, never at this one.
``attestation_status_max_age``  seconds, default ``86400`` — the freshness
                        window that proves non-revocation to a bootstrap
                        client.
``messages``            the ordered exchange, each entry ``{name, body}`` plus
                        the optional ``conn``, ``at`` and ``received_at`` below,
                        with ``name`` one of ``EnrollToken``, ``EnrollRequest``,
                        ``HostEnrollRequest``, ``EnrollChallenge``,
                        ``EnrollProof``, ``EnrollResult``, ``EnrollPending``,
                        ``EnrollStatusRequest``, ``EnrollStatusChallenge``,
                        ``EnrollStatus``, ``EnrollStatusResponse``,
                        ``enrollment.decision``, ``authority.attestation``,
                        ``CredentialRequest``, ``CredentialChallenge``,
                        ``CredentialProof``, ``CredentialResult``. Every body
                        is a CLOSED key set, and every ``sig`` / ``broker_sig``
                        covers the JCS form of its message **minus the
                        signature member**.
``messages[].conn``     the connection the entry travelled on (default ``c1``):
                        the loopback socket connection, or the authenticated TLS
                        session off-host. Every broker-issued ``nonce_b`` is
                        bound to the ``conn`` of the message that issued it, and
                        the message that answers it is accepted only there —
                        elsewhere it is ``session_mismatch`` and yields nothing.
``messages[].at``       the broker's observation instant for a message that
                        states none of its own (a client → broker message).
                        Default: the next broker-signed message's instant, else
                        the transcript's ``broker_time``. It is the ONLY way to
                        state the instant of an action the broker refuses, since
                        no broker-signed message then follows to carry it.
``messages[].received_at``  the CLIENT's clock when it received a broker →
                        client message (default: the transcript's
                        ``client_time``). The skew comparison and the client-side
                        window and freshness checks of THAT message are judged at
                        it, so a client recovering a result minutes later reads
                        the renewed attestation against the clock it holds then.
``states``             the enrollment record's state walk through the closed
                        §17.2.1 machine (required whenever the transcript
                        carries an ``EnrollChallenge`` or an
                        ``EnrollStatusRequest`` / ``EnrollStatus``, which polls a
                        record; a credential re-issuance walks none).
``crash_after``         a non-terminal state the broker crashed in and re-drove
                        on restart.
``expected``            ``accept`` (the exchange commits) or ``reject`` with a
                        typed ``reject_reason`` from ``ENROLL_REJECT_REASONS``;
                        ``client_abort: true`` marks the refusals a client
                        makes against its anchor alone.
``pin_before``          the pin-store entry a recovery or host enrollment
                        proves against, ``{actor_id, key_epoch, key,
                        actor_kind, delegation}``.
``token_uses_before``   ``{<token_id>: uses}`` — the broker's durable use
                        counter before the exchange.
``credentials_before`` / ``credentials_after``  the host-scoped credential
                        ledger, rows ``{credential_id, actor_id, host_id,
                        state: active|revoked}``.
``host_decisions_allowed``  ``false`` when the broker's policy refuses pending
                        host decisions outright.
``record_expires_at``   the enrollment RECORD's deadline ``D`` (PROTOCOL.md
                        §17.2.1, ``enrollment_expiry``): a clock of its own,
                        separate from the nonce window of a challenge's
                        ``expires_at``. A record is live for ``t < D`` and
                        ``expired`` for ``t >= D``; every ``EnrollStatusResponse``
                        is judged against it at its own instant.
``enrollment_expiry``   seconds — the deadline's source: ``record_expires_at``
                        MUST equal the record's first challenge ``broker_time``
                        plus this (REFERENCE.md §18.3). ``EnrollPending.expires_at``
                        MUST equal ``record_expires_at``.
``activation_at``       the instant the record's credential was first used; it
                        must precede ``record_expires_at`` — an activated record
                        never expires, and a connection at or after ``D`` is
                        refused.
``pin_after`` / ``owned_keys``  the pin-store entry after an exchange that
                        EXPIRES a committed record (it must be unchanged: the
                        exchange ends, the identity does not), and the keys an
                        existing principal owns for good (a re-enrollment with
                        one is ``key_already_enrolled``).
``reissue_path``        ``"v1"`` (default) or ``"v1.1"``: the enrollment path
                        generation the credential re-issuance travelled on
                        (PROTOCOL.md §17.2.2). On ``v1`` every message
                        is the legacy closed shape, which is what an OLD strict
                        reader accepts; on ``v1.1`` the ``CredentialResult`` is
                        the distinct closed shape with a REQUIRED ``key_epoch``,
                        equal to the pin epoch at the commit.
``v11_probe``           ``{"status": 404 | 405}``: a v1.1 client's first
                        ``CredentialRequest`` went to the v1.1 path and a v1.0
                        broker answered that status with no protocol message;
                        the transcript's messages are then the v1 fallback and
                        the client's epoch is unknown. Any other status is a
                        refusal and is final: no fallback exists to transcribe.
``pin_at_commit``       the pin the broker reads at the COMMIT step when an
                        authority revision committed between the challenge and
                        the proof (default ``pin_before``); the step judges the
                        subject state, the proving key and ``key_epoch`` there.
``known_epoch_before`` / ``known_epoch_after``  the v1.1 client's cached pin
                        epoch (``null`` = unknown) before and after the exchange,
                        recomputed: a result's epoch is adopted only when it is
                        greater than the known one, a refusal changes nothing, a
                        v1 fallback leaves the epoch unknown.
======================  ======================================================

``"shape": "enrollment-refusal-matrix"`` — the normative CHECK ORDER of
PROTOCOL.md §17.2.1 and what each refusal WRITES, as a table: ``order`` (the
codes in check order) and ``rows`` of ``{defects, before, reject_reason, after,
witness?}``. The validator recomputes the code (the first of ``order`` that the
row's ``defects`` contain) and the effect (``authority_invalid`` and every
refusal of an already-spent nonce write nothing; a first presentation refused
after session binding fails the record and spends the nonce), and requires each
``witness`` to be a real transcript with the same typed verdict.

The validator recomputes the outcome: it verifies every signature against the
declared keys (with the stdlib implementation in ``tools/key_profiles.py``),
checks the closed shapes, the nonce and field echoes, the state walk and the
credential ledger, and derives the typed verdict — so a transcript cannot claim
an acceptance or a failure the exchange does not produce.

Usage:
    tools/validate_fixtures.py [--repo-root DIR]
    tools/validate_fixtures.py --print-digests   # recompute every ingress
                                                 # retry-identity digest

Exit status is non-zero on any problem; a coverage ledger is printed last.
"""

from __future__ import annotations

import argparse
import base64
import copy
import datetime
import functools
import hashlib
import json
import re
import sys
import urllib.parse
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import key_profiles as KP  # noqa: E402  (stdlib-only, see its module docstring)
import export_retention as ER  # noqa: E402  (stdlib-only: the export-retention trace shapes)

REPO_ROOT = Path(__file__).resolve().parents[1]

# Required top-level metadata on every fixture.
REQUIRED_KEYS = {"id", "category", "description", "expected"}

# ULID (PROTOCOL.md §3.1): 26 chars, Crockford base32 (no I, L, O, U), first 0-7.
ULID_RE = re.compile(r"^[0-7][0-9A-HJKMNP-TV-Z]{25}$")
# UUIDv7 is not an accepted identity shape anywhere (`actor.id` is
# broker-allocated at enrollment and ULID-only). The pattern exists only so that
# the rejection of a UUIDv7 `actor.id` names it precisely.
UUID7_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-7[0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$"
)


# C0 controls and DEL. `urllib.parse.urlsplit` STRIPS \t, \n and \r before
# parsing, so a `source` carrying one would be authorized as a different string
# from the one stored: every scalar that reaches a URI parse, a namespace match
# or a stored payload is screened for them first (§15.3, one URI profile).
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def has_control(v) -> bool:
    """True when a string carries a C0 control or DEL — including the terminal
    line feed that a `$`-anchored pattern would otherwise let through."""
    return isinstance(v, str) and _CONTROL_RE.search(v) is not None


def is_ulid(v) -> bool:
    return isinstance(v, str) and bool(ULID_RE.fullmatch(v))


def is_uuid7(v) -> bool:
    return isinstance(v, str) and bool(UUID7_RE.fullmatch(v))


def is_int(v) -> bool:
    # bool is a subclass of int in Python; a JSON boolean is not a valid integer.
    return isinstance(v, int) and not isinstance(v, bool)


def nonempty_str(v) -> bool:
    return isinstance(v, str) and bool(v.strip())


def _in(value, allowed) -> bool:
    """Set/dict membership that never raises on an unhashable JSON value (a list
    or object): such a value is simply not a member. JSON discriminator fields
    (`actor.kind`, `routing.scope`, `type`, payload enums, …) reach these tests
    straight from parsed input, so the guard turns a malformed-type input into a
    normal validation error instead of a `TypeError: unhashable type`."""
    try:
        return value in allowed
    except TypeError:
        return False


def _authority_ok(authority: str) -> bool:
    """`authority = [ userinfo "@" ] host [ ":" port ]` under the closed profile:
    at most one userinfo `@`; a reg-name host (the IP-literal `[ … ]` form is out
    of profile); a decimal port. Rejects `user@@host`, `host:abc`, `host:1:2`."""
    userinfo, at, hostport = authority.rpartition("@")
    if at:
        if "@" in userinfo or not _URI_USERINFO_RE.fullmatch(userinfo):
            return False
    host, colon, port = hostport.rpartition(":")
    if colon:
        if ":" in host or (port and not port.isdigit()):
            return False
    else:
        host = hostport
    return _URI_REGNAME_RE.fullmatch(host) is not None


def is_hier_abs_uri(v) -> bool:
    """The closed profile PLUS an authority: `scheme://authority/path[?query]`.
    §15.3 admits **hierarchical sources only** — a namespace is
    `scheme://authority/path_prefix`, so an absolute URI with no authority
    (`urn:…`, `mailto:…`) is in the profile but can never match one. Every
    `source` a bridge stores, every `base_uri`, and every namespace is
    hierarchical."""
    if not is_abs_uri(v):
        return False
    _scheme, _sep, rest = v.partition(":")
    return rest.startswith("//") and not rest.startswith("///") and len(rest) > 2


def is_abs_uri_with_fragment(v) -> bool:
    """`absolute-URI [ "#" fragment ]` — the ONE deliberate difference from the
    closed profile, for `dataschema`: CloudEvents 1.0.2 types it `URI`
    (absolute, fragment allowed — a JSON-Schema pointer is the common case),
    never `URI-reference`, so a relative reference is malformed. `fragment` is
    RFC 3986 `*( pchar / "/" / "?" )` with well-formed `%`-escapes."""
    if not isinstance(v, str) or has_control(v):
        return False
    base, sep, fragment = v.partition("#")
    if sep and not _URI_FRAGMENT_RE.fullmatch(fragment):
        return False
    return is_abs_uri(base)


def has_uri_scheme(v) -> bool:
    """True when a URI-reference starts with a scheme, i.e. it is MEANT to be
    absolute. It separates "a relative reference to resolve against the policy's
    base URI" (`source_unresolvable` when there is none) from "an absolute URI
    that is malformed" (`malformed_cloudevent`); RFC 3986 forbids a colon in the
    first segment of a relative-path reference precisely so this is decidable."""
    return isinstance(v, str) and bool(_URI_HAS_SCHEME_RE.match(v))


def is_abs_uri(v) -> bool:
    """True iff v is in the closed RFC 3986 absolute-URI profile: a valid scheme,
    a non-empty remainder, no fragment, well-formed percent-escapes, and a
    structurally valid authority (at most one userinfo `@`; a reg-name host — the
    IP-literal `[ … ]` form is out of profile; a decimal port). `https://…`,
    `urn:…`, `mailto:…` qualify; `http:#frag`, `x:%ZZ`, `http://[`, `http://[:::]`,
    `https://u@@h/p`, and `https://h:abc/p` do not (§4.3, event-schemas.md)."""
    if not isinstance(v, str) or "#" in v or has_control(v):
        return False
    scheme, sep, rest = v.partition(":")
    if sep != ":" or not rest or not _URI_SCHEME_RE.fullmatch(scheme):
        return False
    hier, qsep, query = rest.partition("?")
    if qsep and not _URI_QUERY_RE.fullmatch(query):
        return False
    if hier.startswith("//"):
        authority, slash, path = hier[2:].partition("/")
        if not _authority_ok(authority):
            return False
        return _URI_PATH_RE.fullmatch(slash + path) is not None
    # No authority: path only (path-rootless / path-absolute); no '//' authority
    # is parsed, so a bare ':' or '@' here is ordinary path content.
    return _URI_PATH_RE.fullmatch(hier) is not None


# ULID-only identity fields at the top level (PROTOCOL.md §3.1). `actor.id` is
# checked with the actor object below. `UUID_OK_FIELDS` is EMPTY:
# no envelope field accepts a UUIDv7. The tuple makes that rule explicit and
# testable.
ULID_ONLY_FIELDS = ("event_id", "stream_id", "origin_broker_id")
UUID_OK_FIELDS: tuple[str, ...] = ()

# Retired core names: a CLOSED list a conformant validator MUST
# reject with `retired_field`. They are never accepted, stored, or forwarded —
# §4.2's preserve-unknown rule applies only to names that are neither core nor
# retired. The value names where the fact lives.
RETIRED_FIELDS = {
    "agent_id": "actor.id (with actor.kind)",
    "session_id": "stream_id",
    "session_epoch": "stream_epoch",
    "harness": "context.harness (agent context)",
    "runner_id": "context.host_id",
    "runtime_revision": "context.runtime_revision (agent context only)",
}
# Retired wire types and routing scopes (renamed; old names are rejected).
RETIRED_TYPES = {"session.start": "stream.start", "session.end": "stream.end",
                 "session.meta": "stream.meta"}
RETIRED_SCOPES = {"runner": "host"}

# Principal kinds (§3). `on_behalf_of.kind` excludes `agent`: an agent is always
# a first-class enrolled principal, never a delegate (one agent acting for
# another is `directive` / `command` correlation, not delegation).
ACTOR_KINDS = {"agent", "human", "service", "device"}
DELEGATE_KINDS = {"human", "service", "device"}
# `on_behalf_of` is a closed object: exactly these members (§4.3).
ON_BEHALF_OF_KEYS = {"kind", "id"}

# Closed per-kind `context` schemas (§4.3): required and optional keys; anything
# else is rejected (extensions go under `ext`). `runtime_revision` exists ONLY in
# the agent context. The service bridge-only fields (`source_policy`,
# `time_source`, `external_type`, `data_content_type`) are NOT static optionals:
# they are present iff the event is `external.*` (see EXTERNAL_TYPES and the
# bridge-context rule in validate_context; PROTOCOL.md §4.3, §5).
CONTEXT_SCHEMA = {
    "agent": {"required": ("host_id", "harness", "runtime_revision"),
              "optional": ("account_alias",)},
    "human": {"required": ("host_id", "tool"), "optional": ("tool_version",)},
    "service": {"required": ("host_id", "service"),
                "optional": ("service_version",)},
    "device": {"required": ("host_id",), "optional": ("model", "firmware")},
}
# Context fields that are ULIDs; every other context field is a string.
CONTEXT_ULID_FIELDS = ("host_id", "runtime_revision")

# The external bridge family (§5): `service`-only v1 types whose payload schema
# is the External family of event-schemas.md. The bridge-only `context` fields are present
# iff the event is external.*: `source_policy`, `time_source`, `external_type`
# are REQUIRED there; `data_content_type` is optional (present only when the
# wrapped CloudEvent carries `datacontenttype`). On any non-external event
# these fields are rejected.
EXTERNAL_TYPES = {"external.fact", "external.intent"}
BRIDGE_CONTEXT_REQUIRED = ("source_policy", "time_source", "external_type")
BRIDGE_CONTEXT_OPTIONAL = ("data_content_type",)
TIME_SOURCES = {"source", "bridge"}
RETENTION_CLASSES = {"default", "directive", "ack-critical", "ephemeral"}
BRIDGE_CONTEXT_FIELDS = set(BRIDGE_CONTEXT_REQUIRED) | set(BRIDGE_CONTEXT_OPTIONAL)

# Routing matrix (§6.1, closed). Targeted scopes REQUIRE a target of one of the
# listed kinds; broadcast scopes FORBID a target (the old `target.kind: scope`
# form is gone). `host` is the producer's own host (`context.host_id`).
TARGETED_SCOPES = {"direct": {"actor", "stream"}, "group": {"group"}}
BROADCAST_SCOPES = {"host", "domain", "federated"}
VALID_SCOPES = set(TARGETED_SCOPES) | BROADCAST_SCOPES
TARGET_KINDS = {"actor", "stream", "group"}

# A CLOSED RFC 3986 absolute-URI profile (`absolute-URI = scheme ":" hier-part
# [ "?" query ]`, so NO fragment) for the alternative `on_behalf_of.id` shape of
# an external principal, parsed by component in is_abs_uri / _authority_ok.
# The profile EXCLUDES the IP-literal authority form (a reg-name host only), so a
# delegation principal is never a raw IPv6-literal URL. A bare ULID never matches
# (no `:`). Char classes below are RFC 3986: unreserved + sub-delims + pct-encoded
# plus the gen-delims each component permits.
_UNRES = r"A-Za-z0-9\-._~"          # unreserved
_SUB = r"!$&'()*+,;="               # sub-delims
_PCT = r"%[0-9A-Fa-f]{2}"           # pct-encoded (a lone `%` matches nothing)
_URI_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*$")
_URI_USERINFO_RE = re.compile(rf"^(?:{_PCT}|[{_UNRES}{_SUB}:])*$")
_URI_REGNAME_RE = re.compile(rf"^(?:{_PCT}|[{_UNRES}{_SUB}])*$")        # host: no ':' / brackets
_URI_PATH_RE = re.compile(rf"^(?:{_PCT}|[{_UNRES}{_SUB}:@/])*$")        # pchar + '/'
_URI_QUERY_RE = re.compile(rf"^(?:{_PCT}|[{_UNRES}{_SUB}:@/?])*$")      # pchar + '/' + '?'
# `fragment = *( pchar / "/" / "?" )` — the same set as query. Only `dataschema`
# may carry one (§15.3, "One URI profile"); nothing else in the profile does.
_URI_FRAGMENT_RE = _URI_QUERY_RE
# A URI-reference that begins with a scheme is meant to be ABSOLUTE, so a
# failure of the profile is malformed rather than a relative
# reference (RFC 3986 §4.2 keeps the two decidable: no colon in a relative
# reference's first segment).
_URI_HAS_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")
# Broker-appended digest of the JCS producer-signed core (§4.3, §4.7).
CORE_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
# The broker/receiver annotations the producer-signed core excludes (§4.7). `sig`
# itself is excluded too, but by the signing rule rather than by this set, so a
# verifier can strip it the same way it strips an enrollment message's.
PRODUCER_CORE_EXCLUDE = {"broker_sig", "origin_broker_id", "origin_domain", "origin_seq",
                         "broker_time", "recv_seq", "fed_path", "core_digest"}
# `stream.start.store_label`: a bounded opaque token, never a filesystem path.
STORE_LABEL_RE = re.compile(r"^[A-Za-z0-9._~-]{1,64}$")
# Facts a `stream.start` payload must NOT repeat: the envelope is their single
# authoritative location (context.host_id / context.harness, stream_epoch,
# producer_time); `runner_id` is the retired name of context.host_id.
STREAM_START_ENVELOPE_DUPLICATES = ("host_id", "stream_epoch", "harness", "runner_id", "start_time")
# `stream.start` payload is a CLOSED set: exactly store_label + protocol_capabilities
# (§3.3). Any other key is rejected — the broker never trusts an extra
# client-declared field such as `last_seq` (§10.2).
STREAM_START_PAYLOAD_KEYS = {"store_label", "protocol_capabilities"}
# `stream.meta` revises the static-metadata subset: a closed key set.
STREAM_META_KEYS = {"protocol_capabilities", "account_alias"}
# Inline payload for a non-JSON, non-text media type: CANONICAL base64url
# (RFC 4648 §5) — the alphabet, plus the length and pad-bit rules enforced by
# is_canonical_b64url below (§11.3).
B64URL_RE = re.compile(r"^[A-Za-z0-9_-]+$")

# RFC 3339 UTC timestamp (the envelope uses Z-suffixed times).
RFC3339_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$"
)
# RFC 3339 `date-time` in FULL generality — the form a CloudEvents `time` may
# take (any offset, not only `Z`). The envelope's own times stay Z-suffixed
# (RFC3339_RE); a bridged payload keeps the offset form the source sent (§15.3).
RFC3339_ANY_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[Tt](\d{2}):(\d{2}):(\d{2})(\.\d+)?"
    r"(?:([Zz])|([+-])(\d{2}):(\d{2}))$"
)

# --- The CloudEvents 1.0.2 bounded profile (PROTOCOL.md §15.3) ------
# v1 adopts the core attribute model, the JSON event format, and the structured
# and batched HTTP content modes — nothing else. `specversion` is pinned; the
# four REQUIRED attributes are non-empty strings; the four OPTIONAL ones are
# non-empty strings when present and NEVER null in a stored payload (the null
# form is removed by normalization); every other member except
# `data`/`data_base64` is an extension attribute, carried verbatim and never
# lifted or interpreted.
CE_SPECVERSION = "1.0"
CE_REQUIRED_ATTRS = ("specversion", "id", "source", "type")
CE_OPTIONAL_ATTRS = ("subject", "time", "datacontenttype", "dataschema")
CE_DATA_MEMBERS = ("data", "data_base64")
CE_KNOWN_MEMBERS = set(CE_REQUIRED_ATTRS) | set(CE_OPTIONAL_ATTRS) | set(CE_DATA_MEMBERS)
# Extension attribute names: the CloudEvents naming rule (lowercase alphanumeric).
CE_EXT_NAME_RE = re.compile(r"^[a-z0-9]+$")
# RFC 7230 §3.2.6 `token` — the alphabet of a media type's type, subtype and
# parameter names, and of an unquoted parameter value (RFC 7231 §3.1.1.1,
# scanned by is_media_type below).
HTTP_TOKEN_RE = re.compile(r"[A-Za-z0-9!#$%&\'*+.^_`|~-]+")
# The CloudEvents `Integer` range: the JSON event format maps a JSON number to
# that type and to nothing else, so an extension number outside it — or a
# non-integral one — has no CloudEvents type at all (§15.3 rule 4).
CE_INTEGER_MIN, CE_INTEGER_MAX = -2147483648, 2147483647
# Standard base64 (RFC 4648 §4, padded) — the `data_base64` encoding.
B64_STD_RE = re.compile(r"^[A-Za-z0-9+/]*={0,2}$")
# The bridge's own envelope constants (§15.3 wrap table).
EXTERNAL_CONTENT_TYPE = "application/cloudevents+json"
EXTERNAL_INTENT_TYPE = "external.intent"
EXTERNAL_FACT_TYPE = "external.fact"
# Correlation axes an external event never carries: nothing inside Trenza caused it.
EXTERNAL_FORBIDDEN_CORRELATION = ("correlation_id", "causation_id", "parent_id", "conversation_id")
# The policy name grammar (event-schemas.md, bridge-only context fields).
SOURCE_POLICY_RE = re.compile(r"^[A-Za-z0-9._~-]{1,64}$")

# --- The bridge fixture shapes (conformance.md §8) -----------------------------
BRIDGE_SHAPES = {"bridge-ingress", "bridge-egress", "bridge-recovery"}
# --- The enrollment fixture shape (conformance.md §9, PROTOCOL.md §17.2.1) -----
ENROLLMENT_SHAPE = "enrollment-transcript"
REFUSAL_MATRIX_SHAPE = "enrollment-refusal-matrix"
# ``"shape": "identity-revision-trace"`` — one subject walked through the
# `identity.revision` rules of PROTOCOL.md §17.2: the validator
# recomputes every step from the precedence table and refuses a trace whose
# stated outcome differs, so the corpus is an executable statement of the table.
IDENTITY_REVISION_SHAPE = "identity-revision-trace"
RESERVATION_RECOVERY_SHAPE = "reservation-recovery"
# The two delivery-receipt shapes (conformance.md §2, §6) are defined with their
# validators below: ``delivery-trace`` and ``broadcast-receipts``.
DELIVERY_TRACE_SHAPE = "delivery-trace"
RECEIPTS_SHAPE = "broadcast-receipts"
# ``"shape": "search-projection"`` — the metadata-only search projection of
# PROTOCOL.md §13.2 / REFERENCE.md §13.2 driven through its durable sources.
SEARCH_PROJECTION_SHAPE = "search-projection"
FIXTURE_SHAPES = BRIDGE_SHAPES | {ENROLLMENT_SHAPE, REFUSAL_MATRIX_SHAPE, IDENTITY_REVISION_SHAPE,
                                  RESERVATION_RECOVERY_SHAPE, DELIVERY_TRACE_SHAPE, RECEIPTS_SHAPE,
                                  SEARCH_PROJECTION_SHAPE}
# The export retention control plane and the remote pin copy's actor kind
# (conformance.md §7b): recomputed by tools/export_retention.py.
FIXTURE_SHAPES = FIXTURE_SHAPES | {ER.EXPORT_TRACE_SHAPE, ER.REMOTE_PIN_SHAPE}
# ``"shape": "http-exchange"`` — HTTP exchanges with a broker over the mandatory
# binding (PROTOCOL.md §22, HTTP-BINDING.md), recomputed step by step.
FIXTURE_SHAPES = FIXTURE_SHAPES | {"http-exchange"}
# ``"shape": "http-enrollment"`` — the HTTP carriage of one committed enrollment
# transcript over the enrollment channel (HTTP-BINDING.md §9).
FIXTURE_SHAPES = FIXTURE_SHAPES | {"http-enrollment"}

# The top-level members of a transcript fixture.
ENROLL_FIXTURE_REQUIRED = {"id", "category", "shape", "description", "expected", "anchor",
                           "broker_time", "client_time", "channel", "keys", "messages"}
# The two traces of §17.2.1: the local socket gated by the credential file, and
# TLS to the broker preceded by a secret-free preflight.
ENROLL_CHANNELS = {"loopback", "offhost"}
ENROLL_FIXTURE_KEYS = ENROLL_FIXTURE_REQUIRED | {
    "reject_reason", "attestation_status_max_age", "states", "client_abort", "crash_after",
    "pin_before", "token_uses_before", "credentials_before", "credentials_after",
    "host_decisions_allowed", "logged_event", "client_time", "max_clock_skew",
    "client_anchor_epoch", "client_current_root", "tls_key", "reserved_keys",
    "record_expires_at", "enrollment_expiry", "activation_at", "pin_after", "owned_keys",
    "refusal", "record_credential_id", "record_state_before", "nonce_effect",
    "reissue_path", "v11_probe", "pin_at_commit", "known_epoch_before", "known_epoch_after"}
# The enrollment path generations a credential re-issuance can travel on
# (PROTOCOL.md §17.2.2): `/enroll/v1/...` keeps the legacy closed
# shapes byte for byte; `/enroll/v1.1/...` is the extended exchange.
ENROLL_REISSUE_PATHS = ("v1", "v1.1")
# The only HTTP statuses a v1.1 client treats as "this broker has no v1.1 path"
# and falls back on; every other answer on the v1.1 path is final.
ENROLL_FALLBACK_STATUSES = (404, 405)

# One transcript ENTRY. `conn` is the connection the message travelled on
# (default `c1`), `at` the broker's observation instant for a message that
# carries none of its own, and `received_at` the CLIENT's clock when it received
# a broker → client message (default: the transcript's `client_time`) — the three
# wrapper members of §17.2.1's session binding, action-local instants and
# client-side receipt checks. None is signed: they describe the delivery, not the
# message.
ENROLL_ENTRY_REQUIRED = {"name", "body"}
ENROLL_ENTRY_KEYS = ENROLL_ENTRY_REQUIRED | {"conn", "at", "received_at"}
ENROLL_DEFAULT_CONN = "c1"

# The roles a transcript's `keys` may name. `impostor` is a principal key that is
# NOT the pin, and `rogue_authority` a key that is not the client's anchor: the
# two ways a signature can be real and still worthless. `new_root` / `next_root`
# are the successors a `root_chain` introduces (§17.2.3), and `branch_root` the
# successor of an EQUIVOCATED branch — a validly root-signed history that is not
# the one the client's held pair sits on. `broker_next` is the broker's SECOND
# delegated key: the one a later attestation activates, so a transcript can model
# a mid-exchange REKEY and every broker signature can be bound to the key of the
# attestation effective at its own action (§17.2.1, §17.2.3).
ENROLL_KEY_ROLES = {"authority", "broker", "broker_next", "candidate", "impostor",
                    "rogue_authority", "new_root", "next_root", "branch_root",
                    "fresh_candidate"}
# Broker and enrollment-authority keys are `ed25519` in v1 — the
# mandatory-to-implement algorithm — so there is no bootstrap circle (§17.2.1).
ENROLL_ED25519_ROLES = {"authority", "broker", "broker_next", "rogue_authority", "new_root",
                        "next_root", "branch_root"}
# The delegated keys a BROKER may sign with. WHICH one a given signature must
# carry is never a role check: it is the `broker_key` of the attestation
# effective at that action's instant, recomputed in the verdict (§17.2.3).
ENROLL_BROKER_ROLES = {"broker", "broker_next"}
# Every role that can be A root: the client's anchor and the successors a
# `root_chain` introduces. An authority-signed artifact may be signed by any of
# them — WHICH ones are accepted at `broker_time` is the clock rule's answer,
# recomputed in `resolve_root_chain`, not a static role check (§17.2.3).
ENROLL_ROOT_ROLES = {"authority", "new_root", "next_root", "branch_root"}
# The portable root-rotation artifact a `root_chain` link carries (§17.2.3): the
# `identity.revision` payload, extractable verbatim, with an inner `sig` by the
# CURRENT root over the JCS form of its other members.
ROOT_ROTATION_KEYS = {"actor_id", "key_epoch", "authority", "new_key", "grace_until", "sig"}

# The CLOSED enrollment / approval state machine (§17.2.1). One vocabulary,
# used by `EnrollStatus.state`, the enrollment record and `enrollment.decision`.
ENROLL_STATES = {"challenged", "proof_received", "pending", "approved", "committing",
                 "committed", "activated", "rejected", "expired", "failed"}
ENROLL_TERMINAL = {"activated", "rejected", "expired", "failed"}
ENROLL_EDGES = {
    "challenged": {"proof_received"},
    "proof_received": {"committing", "pending"},
    "pending": {"approved", "rejected"},
    "approved": {"committing"},
    "committing": {"committed"},
    "committed": {"activated"},
}
# `expired` from every PRE-COMMIT state, and from `committed` — the record
# deadline reached before the credential was first used (PROTOCOL.md §17.2.1)
# — and `failed {reason}` from every POST-PROOF one: narrower than
# "any non-terminal state": nothing expires while the local commit is running
# (`committing`), and nothing fails before a proof was received.
ENROLL_EXPIRED_FROM = {"challenged", "proof_received", "pending", "approved", "committed"}
ENROLL_FAILED_FROM = {"proof_received", "pending", "approved", "committing"}

# The typed enrollment failures (§17.2.1, "Failures are typed"), closed.
# `authority_invalid` is the broker's own authority failure: its effective
# attestation is not effective at the instant of the action, or an
# `enrollment.decision` was applied by a delegated key whose attestation is not.
# `status_replayed` is the refusal of an `EnrollStatus` answering a `nonce_b` the
# broker already consumed, and `session_mismatch` the refusal of a message that
# answers a `nonce_b` issued on ANOTHER connection. `message_malformed` is the
# value-domain refusal, made by whichever side RECEIVES the offending message.
ENROLL_REJECT_REASONS = {
    "message_malformed", "proof_invalid", "proof_replayed", "challenge_expired",
    "broker_unanchored", "token_invalid", "token_consumed", "token_expired",
    "token_audience_mismatch", "token_binding_mismatch", "token_missing",
    "token_host_mismatch", "kind_not_allowed", "alg_unsupported", "key_already_enrolled",
    "attestation_stale", "attestation_revoked", "clock_skew", "host_approval_required",
    "approval_rejected", "approval_expired", "authority_invalid", "status_replayed",
    "session_mismatch",
    # The subject-state refusals of PROTOCOL.md §17.2, judged at the COMMIT step
    # of every exchange about an existing subject (REFERENCE.md §17.7): a retired
    # subject, and a suspended one that has no current pin to prove with.
    "actor_retired", "principal_suspended",
}
PIN_STATES = {"pinned", "suspended", "retired"}
# The broker-side refusals that leave the enrollment RECORD exactly as they found
# it, rather than failing it. `authority_invalid` refuses the broker-side action
# BEFORE it writes (§17.2.1, decision authority), `status_replayed` refuses a
# read-only poll on a record that has already reached the state it reports, and
# `session_mismatch` refuses a message on a connection that holds no nonce for it
# — nothing about the record is even read. The walk of such a transcript
# therefore ends at the state the record was in — never at a terminal, and never
# at `failed`. A poll-scoped `challenge_expired` is record-unchanged for the same
# reason, but the code is NOT: the same code fails the record when it is an
# enrollment proof that arrives late, so that one is decided per transcript.
ENROLL_RECORD_UNCHANGED = {"authority_invalid", "status_replayed", "session_mismatch",
                           "proof_replayed", "actor_retired", "principal_suspended"}
# ... except the restart re-drive of a `committing` record whose subject was
# retired meanwhile, which FAILS the record (REFERENCE.md §17.7) — decided per
# transcript on `crash_after: committing` in the walk-end rule.
# The subset a CLIENT decides on its own, holding only the domain anchor: it
# refuses the challenge and never sends a proof. `message_malformed` is NOT in
# this set because it is not decided by a role at all: the side that receives
# the offending message refuses it, so a malformed broker→client message is a
# client abort and a malformed client→broker message is a broker refusal.
ENROLL_CLIENT_REASONS = {"broker_unanchored", "attestation_stale", "attestation_revoked",
                         "clock_skew"}
# Which side RECEIVES each message. The broker→client half is exactly the set of
# messages a client can refuse on its own with `message_malformed` (§17.2.1);
# every other message is received by the broker.
ENROLL_BROKER_TO_CLIENT = {"EnrollHelloResult", "EnrollChallenge", "EnrollPending",
                           "EnrollResult", "EnrollStatusChallenge", "EnrollStatusResponse",
                           "CredentialChallenge", "CredentialResult"}
# The BOOTSTRAP-CARRYING messages: every broker → client message that presents
# the broker's attestation, the fresh status about it and the root chain
# (§17.2.1). The client runs the SAME anchor checks on each one, at the instant
# it received THAT message, and the attestations they present — verified against
# the anchor at receipt — are the ONLY authority history the client has: a broker
# action is weighed against what the broker put on the wire, never against a
# history the client was told about out of band (§17.2.3, authority from the
# wire).
ENROLL_BOOTSTRAP = ("EnrollHelloResult", "EnrollChallenge", "CredentialChallenge",
                    "EnrollStatusChallenge")
# Session binding (§17.2.1). Every broker-issued `nonce_b` is bound to the
# CONNECTION the issuing message travelled on — the loopback socket connection,
# or the authenticated TLS session off-host — and the message that answers it is
# accepted only on that connection, and only once. Presented elsewhere it is
# `session_mismatch` and yields nothing (the nonce stays unconsumed for its own
# connection); presented again on its own connection after being answered it is
# `proof_replayed` / `status_replayed`.
ENROLL_NONCE_B_ISSUERS = {"EnrollChallenge", "CredentialChallenge", "EnrollStatusChallenge"}
ENROLL_NONCE_B_ANSWERS = {"EnrollProof", "CredentialProof", "EnrollStatus"}
# The member each broker-signed message states its OWN action instant in
# (§17.2.1, action-local instants): the issuance for a challenge, proof
# processing for the pending answer, the commit for a result, and the answer for
# a status response. Every broker-side check is judged at the instant of the
# action that performs it, never at one transcript-wide time.
ENROLL_ACTION_INSTANT = {
    "EnrollHelloResult": "broker_time",
    "EnrollChallenge": "broker_time",
    "CredentialChallenge": "broker_time",
    "EnrollStatusChallenge": "broker_time",
    "EnrollPending": "broker_time",
    "EnrollResult": "pinned_at",
    "CredentialResult": "issued_at",
    "EnrollStatusResponse": "broker_time",
}

ENROLL_SIG_FIELDS = ("sig", "broker_sig")
# The CLOSED shape of every enrollment message (§17.2.1 transcript and token
# profile, §17.2.2 recovery). `authority.attestation` has two forms — the
# attestation and the revocation — resolved in `enroll_message_problems`.
ENROLL_MESSAGES = {
    # The secret-free preflight: the client authenticates the TLS peer from its
    # anchor BEFORE any secret crosses the channel (§17.2.1).
    "EnrollHello": {"required": ("nonce_h",), "optional": ()},
    "EnrollHelloResult": {"required": ("nonce_h", "broker_id", "broker_time",
                                       "broker_attestation", "attestation_status",
                                       "root_chain", "broker_sig"), "optional": ()},
    "EnrollToken": {"required": ("v", "token_id", "issuer", "audience", "allowed_kinds",
                                 "max_uses", "expires_at", "sig"),
                    "optional": ("delegation", "host_id", "binding")},
    "EnrollRequest": {"required": ("actor_kind", "key", "nonce_c", "requested_at"),
                      "optional": ("token", "host")},
    # The token travels in the REQUEST, before the challenge: the broker
    # validates its host_id claim and echoes that host in the challenge it
    # signs, so every input that selects the host exists before the signature
    # (§17.2.2, multiple hosts).
    "HostEnrollRequest": {"required": ("actor_id", "nonce_c"), "optional": ("token", "host")},
    "EnrollChallenge": {"required": ("enrollment_id", "nonce_c", "nonce_b", "broker_id",
                                     "broker_time", "broker_attestation", "attestation_status",
                                     "root_chain", "host_id", "policy", "expires_at",
                                     "broker_sig"), "optional": ()},
    "EnrollProof": {"required": ("enrollment_id", "nonce_c", "nonce_b", "broker_id", "host_id",
                                 "actor_kind", "key", "expires_at", "sig"),
                    "optional": ("token",)},
    "EnrollResult": {"required": ("enrollment_id", "actor_id", "key_epoch", "host_id",
                                  "credential_id", "transport_credential", "pinned_at",
                                  "broker_sig"), "optional": ()},
    # `broker_time` is the broker's PROOF-PROCESSING instant: the moment it
    # verified the proof and retained it pending a decision (§17.2.1).
    "EnrollPending": {"required": ("enrollment_id", "broker_time", "poll_after", "expires_at",
                                   "broker_sig"), "optional": ()},
    # Result recovery is TWO steps (§17.2.1): an unsigned request asks for a
    # challenge, the broker answers a single-use, connection-bound `nonce_b`, and
    # the poll answers THAT. `nonce_s` is only the client's echo, so a poll can
    # never be constructed offline from a captured one.
    "EnrollStatusRequest": {"required": ("enrollment_id", "nonce_s"), "optional": ()},
    # A status challenge is a CHALLENGE, gated like every other one: it carries
    # the bootstrap trio, so the client runs the same anchor checks on it before
    # it answers, and the broker's own authority at its `broker_time` is weighed
    # before any `nonce_b` becomes redeemable. That is also how a RENEWED
    # attestation reaches a client recovering a result across an expiry boundary.
    "EnrollStatusChallenge": {"required": ("enrollment_id", "nonce_s", "nonce_b", "broker_id",
                                           "broker_time", "broker_attestation",
                                           "attestation_status", "root_chain", "expires_at",
                                           "broker_sig"), "optional": ()},
    "EnrollStatus": {"required": ("enrollment_id", "nonce_s", "nonce_b", "sig"), "optional": ()},
    "EnrollStatusResponse": {"required": ("enrollment_id", "nonce_s", "state", "broker_time",
                                          "broker_sig"), "optional": ("result",)},
    "enrollment.decision": {"required": ("enrollment_id", "decision", "sig"),
                            "optional": ("host_id", "delegation", "reason")},
    "authority.attestation": {"required": ("broker_id", "sig"),
                              "optional": ("broker_key", "domain", "not_before", "valid_until",
                                           "revoked")},
    "CredentialRequest": {"required": ("actor_id", "host_id", "nonce_c"), "optional": ()},
    "CredentialChallenge": {"required": ("nonce_c", "nonce_b", "broker_id", "broker_time",
                                         "broker_attestation", "attestation_status",
                                         "root_chain", "actor_id", "host_id", "expires_at",
                                         "broker_sig"), "optional": ()},
    "CredentialProof": {"required": ("nonce_c", "nonce_b", "broker_id", "actor_id", "host_id",
                                     "expires_at", "sig"), "optional": ()},
    # `issued_at` is the re-issuance COMMIT instant: the broker's own observation
    # of the atomic revoke-previous / issue-new write (§17.2.2).
    "CredentialResult": {"required": ("credential_id", "host_id", "issued_at",
                                      "transport_credential", "broker_sig"), "optional": ()},
}
# The v1.1 generation of the credential re-issuance (PROTOCOL.md §17.2.2).
# Only the result differs: the v1 shape plus a REQUIRED `key_epoch`,
# the subject's pin epoch at the re-issuance commit. The request, challenge and
# proof are the v1 shapes unchanged (no epoch in the challenge). The v1 path
# keeps `ENROLL_MESSAGES` byte for byte: a deployed v1.0 reader is closed.
ENROLL_MESSAGES_V11 = {
    "CredentialResult": {"required": ("credential_id", "host_id", "issued_at", "key_epoch",
                                      "transport_credential", "broker_sig"), "optional": ()},
}
# Who signs each top-level message, and each signed object nested inside one.
ENROLL_SIGNERS = {
    ("EnrollToken", "sig"): "authority",
    ("enrollment.decision", "sig"): "authority",
    ("authority.attestation", "sig"): "authority",
    ("EnrollHelloResult", "broker_sig"): "broker",
    ("EnrollChallenge", "broker_sig"): "broker",
    ("EnrollResult", "broker_sig"): "broker",
    ("EnrollPending", "broker_sig"): "broker",
    ("EnrollStatusChallenge", "broker_sig"): "broker",
    ("EnrollStatusResponse", "broker_sig"): "broker",
    ("CredentialChallenge", "broker_sig"): "broker",
    ("CredentialResult", "broker_sig"): "broker",
    ("EnrollProof", "sig"): "candidate",
    ("EnrollStatus", "sig"): "candidate",
    ("CredentialProof", "sig"): "candidate",
}
# The expected signer of each signed object nested in a message. A `root_chain`
# link is signed by the root BEFORE it, which the chain walk resolves — there is
# no static role for it.
ENROLL_NESTED_SIGNERS = {"broker_attestation": "authority", "attestation_status": "authority",
                         "token": "authority", "result": "broker", "root_chain": None}
# A nested signed object is the SAME closed shape as the message that carries it
# standalone — the challenge's `broker_attestation` is byte-identical to the
# logged `authority.attestation` (§17.2.1), its `token` to an `EnrollToken`, and
# a status response's `result` to an `EnrollResult`.
ENROLL_NESTED_SHAPES = {"broker_attestation": "authority.attestation",
                        "token": "EnrollToken", "result": "EnrollResult"}
# The fresh non-revocation statement has no standalone message form.
# The status names the root epoch it was issued under: that is what closes the
# chain-truncation rollback (§17.2.1, chain completeness). It also names the
# ATTESTATION it is a statement about — `attestation_digest`, in both forms, so
# a status issued for another attestation proves nothing about the one presented
# and counts as absent (§17.2.1, the status names its attestation).
ATTESTATION_STATUS_KEYS = {"broker_id", "attestation_digest", "root_epoch", "revoked",
                           "issued_at", "sig"}

# --- The CLOSED value domains of an enrollment message (§17.2.1) --------------
# The closed KEY SET of a message is a fixture-shape rule (a fixture with the
# wrong members is a broken fixture). A member whose VALUE leaves its domain is
# a wire fact two implementations would disagree about, so it is the typed
# `message_malformed` refusal, made by whichever side receives the message and
# checked FIRST — before the skew comparison, because a value outside its domain
# has no meaning to compare.
# Every nonce is 16 random bytes as canonical unpadded base64url: 22 characters
# of the base64url alphabet whose four trailing pad bits are zero (so the string
# re-encodes to itself and one nonce has exactly one spelling).
ENROLL_NONCE_MEMBERS = ("nonce_h", "nonce_c", "nonce_b", "nonce_s")
ENROLL_NONCE_BYTES = 16
ENROLL_NONCE_CHARS = 22          # -(-16 * 8 // 6), the unpadded base64url length
ENROLL_ULID_MEMBERS = ("enrollment_id", "credential_id", "actor_id", "host_id", "broker_id",
                       "token_id")
ENROLL_TIME_MEMBERS = ("requested_at", "broker_time", "expires_at", "pinned_at", "poll_after",
                       "not_before", "valid_until", "issued_at", "grace_until")
# Counters and versions: an integer >= 1 (never a float, never a boolean —
# `is_int` excludes `bool`).
ENROLL_COUNT_MEMBERS = ("key_epoch", "max_uses", "v")
# The closed algorithm set a domain may negotiate over (§17.2.4): ed25519 is
# mandatory-to-implement, es256 the one optional principal algorithm.
ENROLL_POLICY_ALGS = {"ed25519", "es256"}
ENROLL_POLICY_FLAGS = ("token_required", "approval_required")
# The closed decision vocabulary, the same one `enrollment.decision` carries on
# the wire (event-schemas.md, Authority family).
ENROLL_DECISIONS = {"approve", "reject"}
# The two adopted HTTP content modes; anything else (binary mode included) is
# `415 unsupported_content_mode`, refused before the body is parsed (§15.3).
INGRESS_STRUCTURED_CT = "application/cloudevents+json"
INGRESS_BATCH_CT = "application/cloudevents-batch+json"
# The CLOSED ingress code -> HTTP status table (§15.3, event-schemas.md). A
# response may not invent a code, and a code may not be answered with another
# status.
INGRESS_CODE_STATUS = {
    "unauthenticated": 401,
    "unsupported_content_mode": 415,
    "malformed_cloudevent": 400,
    "unsupported_specversion": 400,
    "source_unresolvable": 400,
    "time_malformed": 400,
    "source_unauthorized": 403,
    "source_id_conflict": 409,
    "too_large": 413,
    "outbox_full": 503,
}
# Per-member result statuses of a batch 2xx (single 2xx omits `coalesced`).
INGRESS_MEMBER_STATUSES = {"admitted", "replayed", "coalesced"}
# The default port of each scheme the profile knows: a port equal to it is
# removed during §6.2 normalization, so `https://h.test:443/x` and
# `https://h.test/x` are one authority (§15.3, namespace matching).
DEFAULT_PORTS = {"http": 80, "https": 443}
# The egress projection of a native `attachment` (§15.3, §11.2): the attachment
# object minus `capability`, under its own media type and schema URI.
ATTACHMENT_REF_MEDIA_TYPE = "application/vnd.trenza.attachment-ref+json"
ATTACHMENT_REF_SCHEMA = "urn:trenza:schema:v1:attachment-ref"

# Envelope fields required on EVERY event (PROTOCOL.md §4.3).
COMMON_REQUIRED = (
    "event_id", "schema", "schema_major", "schema_minor", "type", "actor",
    "stream_id", "stream_epoch", "producer_seq", "context", "producer_time",
    "routing", "content_type",
)
# Types that may omit both payload and attachment (empty body permitted).
EMPTY_BODY_OK = {"heartbeat"}

ACK_STATES = {
    "queued_client", "persisted_local", "replicated_upstream",
    "delivered", "processed", "completed",
}

# The complete v1 per-type schema (event-schemas.md). For each type:
#   envelope_keys : required envelope fields beyond COMMON_REQUIRED
#   payload_keys  : required payload keys (payload MUST be an object)
#   payload_one_of: at least one of these payload keys must be present
#   enums         : {payload_key: allowed set}
#   require_sig   : the event MUST carry a `sig` (§4.7) — the always-signed
#                   control events `stream.start`, `stream.end`,
#                   `identity.revision`, `group.membership`
TYPE_REQUIRED = {
    # messaging
    "message": {},
    "reply": {"envelope_keys": ["parent_id"]},
    "reaction": {"envelope_keys": ["parent_id"], "payload_keys": ["reaction"]},
    # presence & lifecycle
    "presence": {"payload_keys": ["state"], "enums": {"state": {"online", "idle", "offline"}}},
    "heartbeat": {},
    "stream.start": {"payload_keys": ["store_label", "protocol_capabilities"], "require_sig": True},
    "stream.end": {"require_sig": True},
    "stream.meta": {},
    # status
    "status": {"payload_keys": ["text"]},
    "progress": {"payload_one_of": ["fraction", "text"]},
    "summary": {"payload_keys": ["text"]},
    # directives
    "directive": {"payload_one_of": ["text", "command"]},
    "question": {"payload_keys": ["text"]},
    "answer": {"envelope_keys": ["causation_id"], "payload_one_of": ["text", "selected"]},
    "command": {"payload_keys": ["name"]},
    # acknowledgements
    "ack": {"payload_keys": ["acked_event_id", "state"], "enums": {"state": ACK_STATES}},
    # recovery
    "checkpoint": {"payload_keys": ["name"]},
    "handoff": {"payload_keys": ["summary"]},
    # tool lifecycle
    "tool.start": {"payload_keys": ["tool"]},
    "tool.result": {"envelope_keys": ["causation_id"]},
    # metadata
    "runtime.revision": {"payload_keys": ["revision_id", "vendor", "model"]},
    "identity.revision": {
        "payload_keys": ["actor_id", "key_epoch", "authority"],
        "enums": {"authority": {"self", "enrollment"}},
        "require_sig": True,
    },
    "protocol.revision": {"payload_keys": ["supported_majors", "supported_minors"]},
    # groups
    "group.membership": {
        "payload_keys": ["group", "actor_id", "op"],
        "enums": {"op": {"join", "leave"}},
        "require_sig": True,
    },
    # authority family (§5, §17.2.1, §17.2.3): the enrollment control plane. All
    # four are ALWAYS signed, and the signer's authority over the payload's
    # subject is a further Phase A check (`authority_invalid`) that no fixture
    # validator can decide — it needs the domain's pinned authority key.
    "enrollment.pending": {
        "payload_keys": ["enrollment_id", "actor_kind", "key", "requested_at", "expires_at"],
        "enums": {"actor_kind": ACTOR_KINDS},
        "require_sig": True,
    },
    "enrollment.decision": {
        "payload_keys": ["enrollment_id", "decision"],
        "enums": {"decision": {"approve", "reject"}},
        "require_sig": True,
    },
    "authority.attestation": {"payload_keys": ["broker_id"], "require_sig": True},
    "principal.grants": {"payload_keys": ["actor_id", "delegation"], "require_sig": True},
    # external bridge family (service-only, see TYPE_KINDS): the payload is a
    # stored CloudEvent with its own checks, so no
    # payload keys are checked here (the body-cardinality rule still applies).
    "external.fact": {},
    "external.intent": {},
    # The Standalone family (event-schemas.md "Standalone family"):
    # the carrier. Every row of its Phase B table
    # is carrier_refusal(); the inner event is judged by the standalone rules
    # (standalone_rule_problems) and its key-form signature.
    "standalone.event": {},
    # The Key family (event-schemas.md "Key family"):
    # a format type of schema_minor 3 (CATALOG_ADDED). Its payload
    # schema is key_succession_problems (TRZ-FAM-240..243); the catalog of the
    # event's minor selects it for a direct submission (TRZ-FAM-250, in
    # validate_event) and the carrier's minor for row 5 (TRZ-FAM-247, in
    # carrier_refusal); the succession rules of PROTOCOL.md §4.8 are _walk.
    "key.succession": {},
}
V1_TYPES = set(TYPE_REQUIRED)

# Allowed types per principal kind (event-schemas.md): a type absent here is
# allowed for every kind. `runtime.revision` is agent-only (model-change
# tracking lives in the agent context and only there); `tool.*` is emitted by
# agents and services; the `external.*` bridge family is service-only.
TYPE_KINDS = {
    "runtime.revision": {"agent"},
    "tool.start": {"agent", "service"},
    "tool.result": {"agent", "service"},
    "external.fact": {"service"},
    "external.intent": {"service"},
    # Every kind may carry the authority family (TRZ-FAM-031): the table does not
    # decide who may sign. The signer's authority is a Phase A check, and v1 has
    # no capability-style grant (§17.2.3). Listed explicitly
    # rather than left to the "absent = every kind" default, because "every kind
    # may emit it" is a *decision* here, not an omission (§5, §17.2.3).
    "enrollment.pending": set(ACTOR_KINDS),
    "enrollment.decision": set(ACTOR_KINDS),
    "authority.attestation": set(ACTOR_KINDS),
    "principal.grants": set(ACTOR_KINDS),
    # Every kind may carry a standalone event (TRZ-FAM-210): a decision, so it
    # is listed explicitly like the authority family.
    "standalone.event": set(ACTOR_KINDS),
    # Every kind may write a key succession (TRZ-FAM-245), from minor 3.
    "key.succession": set(ACTOR_KINDS),
}
# The authority family itself (§5 "Authority"): the enrollment control plane.
AUTHORITY_TYPES = {"enrollment.pending", "enrollment.decision", "authority.attestation",
                   "principal.grants"}

# --- Type names and the event-format layer (event-schemas.md) ------------------------------------------------------
# An application type is `<namespace>:<name>` in the closed grammar of
# event-schemas.md ("Type names and the event-format layer", TRZ-FAM-181/182).
# Every type without `:` is a protocol type. Every v1 protocol type is either a
# format type or an exchange-only type, exactly once (TRZ-FAM-193). The
# classification is checked against the catalog itself: the document's
# classification table, its allowed-types-per-kind table and V1_TYPES must all
# name the same types, so neither the document nor this oracle can drift alone.
APP_TYPE_MAX = 128
APP_LABEL_MAX = 63
_APP_LABEL = r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?"
APPLICATION_TYPE_RE = re.compile(
    rf"(?:{_APP_LABEL})(?:\.(?:{_APP_LABEL}))+:[a-z0-9_-]+(?:\.[a-z0-9_-]+)*")
EXCHANGE_ONLY_TYPES = {
    "stream.start", "stream.end", "stream.meta", "presence", "heartbeat", "ack",
    "identity.revision", "protocol.revision", "group.membership",
    "enrollment.pending", "enrollment.decision", "authority.attestation",
    "principal.grants", "external.fact", "external.intent", "standalone.event",
}
FORMAT_TYPES = {
    "message", "reply", "reaction", "status", "progress", "summary", "directive",
    "question", "answer", "command", "checkpoint", "handoff", "tool.start",
    "tool.result", "runtime.revision", "key.succession",
}
TYPE_CLASSES = {"Exchange-only": EXCHANGE_ONLY_TYPES, "Format": FORMAT_TYPES}
CLASSIFICATION_HEADER = ("Class", "Types")
KIND_TABLE_HEADER = ("Type(s)", "`agent`")
APP_TYPE_EXAMPLES_MARKER = "<!-- application-type examples:"
# PROTOCOL.md Appendix B.3: the type the grammar must accept.
APP_TYPE_EXAMPLE_3 = "com.example.wf:step.accepted"
_TABLE_TAG_RE = re.compile(r"\[TRZ-[A-Z]{3,4}-\d{3}\]")
_CODE_SPAN_RE = re.compile(r"`([^`]*)`")


def is_application_type(value) -> bool:
    """TRZ-FAM-181/182: the application type grammar and its length bound.

    Never raises: a non-string is not an application type."""
    if not isinstance(value, str) or len(value) > APP_TYPE_MAX:
        return False
    if APPLICATION_TYPE_RE.fullmatch(value) is None:
        return False
    namespace = value.split(":", 1)[0]
    return all(len(label) <= APP_LABEL_MAX for label in namespace.split("."))


def _table_rows(text: str, header: tuple) -> list[list[str]] | None:
    """The data rows (as cell lists) of the first table whose header starts with
    ``header``; None when there is no such table. A pipe inside a code span is
    not expected in these tables."""
    lines = text.split("\n")
    for index, line in enumerate(lines):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.strip().startswith("|") and tuple(cells[: len(header)]) == header:
            rows = []
            for row in lines[index + 2:]:
                if not row.strip().startswith("|"):
                    break
                rows.append([c.strip() for c in row.strip().strip("|").split("|")])
            return rows
    return None


def type_classification_problems(schemas_text: str) -> list[str]:
    """TRZ-FAM-193 and its table: every v1 type is classified exactly once."""
    problems: list[str] = []
    rows = _table_rows(schemas_text, CLASSIFICATION_HEADER)
    if rows is None:
        return ["event-schemas.md has no classification table (header 'Class | Types')"]
    seen: dict[str, str] = {}
    for row in rows:
        if len(row) < 2:
            problems.append(f"classification row {row!r} has no Types cell")
            continue
        cls = _TABLE_TAG_RE.sub("", row[0]).strip()
        if cls not in TYPE_CLASSES:
            problems.append(f"classification row has class {cls!r}, not one of {sorted(TYPE_CLASSES)}")
            continue
        types = _CODE_SPAN_RE.findall(row[1])
        if not types:
            problems.append(f"classification row {cls!r} names no type")
        for etype in types:
            if etype in seen:
                problems.append(f"type {etype!r} is classified more than once "
                                f"({seen[etype]} and {cls})")
                continue
            seen[etype] = cls
            if etype not in V1_TYPES:
                problems.append(f"classified type {etype!r} is not a v1 type")
            elif etype not in TYPE_CLASSES[cls]:
                problems.append(f"type {etype!r} is classified {cls!r} in event-schemas.md "
                                "but not in the checker")
    for etype in sorted(V1_TYPES - set(seen)):
        problems.append(f"v1 type {etype!r} is not classified")
    if EXCHANGE_ONLY_TYPES & FORMAT_TYPES or EXCHANGE_ONLY_TYPES | FORMAT_TYPES != V1_TYPES:
        problems.append("the checker's format and exchange-only sets do not partition V1_TYPES")
    kind_rows = _table_rows(schemas_text, KIND_TABLE_HEADER)
    if kind_rows is None:
        problems.append("event-schemas.md has no allowed-types-per-kind table")
    else:
        listed = {t for row in kind_rows if row for t in _CODE_SPAN_RE.findall(row[0])}
        for etype in sorted(listed ^ V1_TYPES):
            problems.append(f"type {etype!r} is in only one of the allowed-types-per-kind "
                            "table and V1_TYPES")
    return problems


def appendix_b(protocol_text: str) -> str:
    """The printed examples of PROTOCOL.md, or an empty text when the appendix is missing."""
    return protocol_text.partition("\n## Appendix B.")[2].partition("\n## ")[0]


def application_type_problems(schemas_text: str, examples_text: str = "") -> list[str]:
    """TRZ-FAM-179/181/182: the grammar rejects every protocol type name and
    agrees with each example line of event-schemas.md; it accepts the
    application types of the examples in PROTOCOL.md Appendix B."""
    problems: list[str] = []
    for etype in sorted(V1_TYPES | set(RETIRED_TYPES)):
        if is_application_type(etype):
            problems.append(f"the application type grammar accepts the protocol type {etype!r}")
    if not is_application_type(APP_TYPE_EXAMPLE_3):
        problems.append(f"the application type grammar rejects {APP_TYPE_EXAMPLE_3!r}")
    for etype in re.findall(r'"type":\s*"([^"]*:[^"]*)"', examples_text):
        if not is_application_type(etype):
            problems.append(f"the application type grammar rejects Appendix B's {etype!r}")
    lines = schemas_text.split("\n")
    marker = next((i for i, line in enumerate(lines)
                   if line.strip().startswith(APP_TYPE_EXAMPLES_MARKER)), None)
    if marker is None or marker + 1 >= len(lines) or not lines[marker + 1].startswith("```"):
        return problems + ["event-schemas.md has no application-type example block"]
    examples = 0
    verdicts = set()
    for line in lines[marker + 2:]:
        if line.startswith("```"):
            break
        parts = line.split()
        if len(parts) < 2 or parts[1] not in ("valid", "invalid"):
            problems.append(f"application-type example line {line!r} is not '<type> valid|invalid …'")
            continue
        examples += 1
        verdicts.add(parts[1])
        if APP_TYPE_EXAMPLE_3 == parts[0] and parts[1] != "valid":
            problems.append(f"PROTOCOL.md Appendix B.3 type {parts[0]!r} is listed as invalid")
        if is_application_type(parts[0]) != (parts[1] == "valid"):
            problems.append(f"application-type example {parts[0]!r} is listed {parts[1]} "
                            "but the grammar says otherwise")
    else:
        problems.append("the application-type example block is not closed")
    if verdicts != {"valid", "invalid"}:
        problems.append("the application-type examples need at least one valid and one invalid line")
    return problems


# --- The Standalone family: the `standalone.event` carrier (event-schemas.md
# "Standalone family") ----------------------
CARRIER_TYPE = "standalone.event"
CARRIER_MIN_MINOR = 2
CARRIER_CONTENT_TYPE = "application/json"
# The Phase B checks of a carrier, in the order of event-schemas.md's table
# (TRZ-FAM-224..228, 233, 229): the first failing check names the refusal.
# `carrier_minor_unsupported` is the check of TRZ-FAM-249, between rows 1 and 2.
CARRIER_REFUSALS = ("carrier_requires_minor", "carrier_payload_invalid",
                    "inner_event_annotated", "inner_event_exchange_only",
                    "inner_event_malformed", "inner_alg_unsupported", "inner_sig_invalid")
CARRIER_TABLE_HEADER = ("Order", "Check", "Refusal code")
KIND_COLUMNS = ("agent", "human", "service", "device")
FAMILY_TABLE_HEADER = ("Family", "Types")


class _CodedProblem(str):
    """A validator message with the code of the rule that it reports."""

    code: str


def _coded(code: str | None, message: str) -> _CodedProblem:
    problem = _CodedProblem(message)
    problem.code = code
    return problem


def carrier_refusal(event: dict, broker_algs=KP.ALGS):
    """The first failing check of the carrier Phase B table (TRZ-FAM-224..228,
    233, 229), as ``(code, message)``, or None. A broker refuses with the code
    of the FIRST failing row (TRZ-FAM-222), so the checker reports exactly that
    one code and never a later row's. ``broker_algs`` is the set of signature
    algorithms the broker verifies; `ed25519` is mandatory and `es256` optional
    (PROTOCOL.md §17.2.4), and a broker without `es256` refuses an `es256` inner
    key-form signature at row 6 (TRZ-FAM-230). Never raises on malformed input."""
    if not isinstance(event, dict):
        return ("carrier_payload_invalid", "a carrier is a JSON object (carrier_payload_invalid)")
    minor = event.get("schema_minor")
    if not (is_int(minor) and minor >= CARRIER_MIN_MINOR):
        return ("carrier_requires_minor",
                f"a standalone.event carrier requires schema_minor >= {CARRIER_MIN_MINOR}, "
                f"got {minor!r} (carrier_requires_minor, §19)")
    payload = event.get("payload")
    ctype = event.get("content_type")
    # The payload rule replaces the body rule of TRZ-FAM-005 for a carrier: no
    # body, an attachment, another content_type or a non-object payload are all
    # this one refusal (TRZ-FAM-214).
    if "attachment" in event or not isinstance(payload, dict) or ctype != CARRIER_CONTENT_TYPE:
        return ("carrier_payload_invalid",
                "a standalone.event carrier carries its inner event inline as a JSON object "
                f"payload with content_type {CARRIER_CONTENT_TYPE!r} and no attachment "
                "(carrier_payload_invalid)")
    annotated = sorted(k for k in payload if k in PRODUCER_CORE_EXCLUDE)
    if annotated:
        return ("inner_event_annotated",
                f"the inner event of a carrier carries broker or receiver annotations "
                f"{annotated} (inner_event_annotated)")
    inner_type = payload.get("type")
    if isinstance(inner_type, str) and inner_type in EXCHANGE_ONLY_TYPES:
        return ("inner_event_exchange_only",
                f"the inner event of a carrier has the exchange-only type {inner_type!r}; "
                "carriers do not nest (inner_event_exchange_only)")
    # Row 5 applies the standalone rules of the catalog of the carrier's own
    # schema_minor, never the inner event's minor (TRZ-FAM-247).
    malformed = standalone_rule_problems(payload, minor)
    if malformed:
        return ("inner_event_malformed",
                "the inner event of a carrier fails the standalone rules: "
                + "; ".join(f"{m} ({rid})" for rid, m in malformed) + " (inner_event_malformed)")
    actor = payload.get("actor")
    record = key_form_record(actor.get("id")) if isinstance(actor, dict) else None
    if record is None or "sig" not in payload:
        # A ULID inner actor: the broker holds no key for it (TRZ-FAM-231).
        return None
    if not _in(payload["sig"].get("alg"), broker_algs):
        return ("inner_alg_unsupported",
                f"the broker does not verify the inner alg {payload['sig'].get('alg')!r} "
                "(inner_alg_unsupported)")
    message = _signed_core_bytes(payload)
    problems = KP.signature_problems(record, payload["sig"], message) if message is not None \
        else [("signature_invalid", "the inner event has no canonical form")]
    if problems:
        return ("inner_sig_invalid",
                "the inner signature does not verify with the key of the key-form actor.id: "
                + "; ".join(m for _, m in problems) + " (inner_sig_invalid)")
    return None


def carrier_problems(event: dict) -> list[str]:
    """At most one message: the first failing carrier Phase B row."""
    failure = carrier_refusal(event)
    return [_coded(*failure)] if failure else []


def carrier_reason_problems(event, reason) -> list[str]:
    """A grammar_reject fixture that declares a carrier code must declare the
    code of the first failing row (TRZ-FAM-222), not merely one that some
    validator message mentions."""
    if reason not in CARRIER_REFUSALS or not isinstance(event, dict) \
            or event.get("type") != CARRIER_TYPE:
        return []
    failure = carrier_refusal(event)
    first = failure[0] if failure else None
    if first != reason:
        return [f"reject_reason {reason!r} is not the first failing carrier check "
                f"(a broker returns {first!r}, TRZ-FAM-222)"]
    return []


def _cell_types(cell: str) -> list[str]:
    return _CODE_SPAN_RE.findall(_TABLE_TAG_RE.sub("", cell))


def kind_table_problems(schemas_text: str) -> list[str]:
    """TRZ-FAM-023..032 and TRZ-FAM-210: each ✓ / — cell of the
    allowed-types-per-kind table agrees with TYPE_KINDS (absent = every kind)."""
    rows = _table_rows(schemas_text, KIND_TABLE_HEADER)
    if rows is None:
        return ["event-schemas.md has no allowed-types-per-kind table"]
    problems: list[str] = []
    for row in rows:
        types = _cell_types(row[0]) if row else []
        if len(row) < 1 + len(KIND_COLUMNS):
            problems.append(f"allowed-types-per-kind row {row!r} has no cell for every kind")
            continue
        for etype in types:
            expected = TYPE_KINDS.get(etype, ACTOR_KINDS)
            for kind, cell in zip(KIND_COLUMNS, row[1:]):
                mark = cell.strip()
                if not (mark.startswith("✓") or mark.startswith("—")):
                    problems.append(f"allowed-types-per-kind cell {etype!r}/{kind} is {mark!r}, "
                                    "not ✓ or —")
                elif mark.startswith("✓") != (kind in expected):
                    problems.append(f"allowed-types-per-kind table says {etype!r} is "
                                    f"{'allowed' if mark.startswith('✓') else 'not allowed'} "
                                    f"for {kind!r}; the checker says otherwise")
    return problems


HTTP_STATUS_TABLE_HEADER = ("Status", "Class (PROTOCOL.md §22.3, BR3)", "Codes", "`phase`")


def carrier_http_problems(http_text: str) -> list[str]:
    """Every carrier refusal is a permanent Phase B rejection (TRZ-FAM-223), so
    HTTP-BINDING.md §5.3 must not list one of its codes in another row: a code
    there would take that row's status instead of 422 (TRZ-HTTP-031)."""
    rows = _table_rows(http_text, HTTP_STATUS_TABLE_HEADER)
    if rows is None:
        return ["HTTP-BINDING.md has no §5.3 status table"]
    problems = []
    for row in rows:
        listed = set(_CODE_SPAN_RE.findall(row[2])) if len(row) > 2 else set()
        for code in sorted(listed & set(CARRIER_REFUSALS)):
            problems.append(f"HTTP-BINDING.md §5.3 lists the carrier Phase B code {code!r} "
                            f"under {row[0]!r}; it must be answered 422")
    return problems


def carrier_document_problems(schemas_text: str, protocol_text: str) -> list[str]:
    """The carrier's rows agree across the documents and the checker
    (TRZ-FAM-209, TRZ-FAM-210, TRZ-FAM-222..229 and 233, PROTOCOL.md §5): it is classified
    exchange-only, every kind may carry it, the Phase B table names exactly
    CARRIER_REFUSALS in order, and the PROTOCOL.md §5 family table lists the
    same types as the catalog."""
    problems: list[str] = []
    if CARRIER_TYPE not in EXCHANGE_ONLY_TYPES or TYPE_KINDS.get(CARRIER_TYPE) != ACTOR_KINDS:
        problems.append("the checker does not classify standalone.event as exchange-only "
                        "for every kind")
    rows = _table_rows(schemas_text, CARRIER_TABLE_HEADER)
    if rows is None:
        problems.append("event-schemas.md has no carrier Phase B table "
                        "(header 'Order | Check | Refusal code')")
    else:
        codes = []
        for index, row in enumerate(rows, start=1):
            if len(row) < 3:
                problems.append(f"carrier Phase B row {row!r} has no refusal-code cell")
                continue
            order = _TABLE_TAG_RE.sub("", row[0]).strip()
            if order != str(index):
                problems.append(f"carrier Phase B row {index} is numbered {order!r}")
            codes.append(tuple(_CODE_SPAN_RE.findall(row[2])))
        if codes != [(c,) for c in CARRIER_REFUSALS]:
            problems.append(f"the carrier Phase B table names {codes}, not the checker's "
                            f"refusal codes {list(CARRIER_REFUSALS)} in order")
    family_rows = _table_rows(protocol_text, FAMILY_TABLE_HEADER)
    if family_rows is None:
        problems.append("PROTOCOL.md has no §5 family table (header 'Family | Types')")
    else:
        listed: dict[str, str] = {}
        for row in family_rows:
            if len(row) < 2:
                problems.append(f"PROTOCOL.md family row {row!r} has no Types cell")
                continue
            for etype in _CODE_SPAN_RE.findall(row[1]):
                if etype in listed:
                    problems.append(f"PROTOCOL.md §5 lists {etype!r} in two families")
                listed[etype] = row[0]
        for etype in sorted(set(listed) ^ V1_TYPES):
            problems.append(f"type {etype!r} is in only one of the PROTOCOL.md §5 family table "
                            "and V1_TYPES")
        if listed.get(CARRIER_TYPE) not in (None, "Standalone"):
            problems.append(f"PROTOCOL.md §5 lists standalone.event in family "
                            f"{listed[CARRIER_TYPE]!r}, not 'Standalone'")
    return problems


def event_type_problems(repo_root: Path) -> list[str]:
    """The document checks of the type names and the standalone rules, read from the repository."""
    try:
        schemas = (repo_root / "docs" / "event-schemas.md").read_text(encoding="utf-8")
        protocol = (repo_root / "docs" / "protocol" / "PROTOCOL.md").read_text(encoding="utf-8")
        http = (repo_root / "docs" / "protocol" / "HTTP-BINDING.md").read_text(encoding="utf-8")
    except OSError as exc:
        return [f"cannot read a normative document: {exc}"]
    examples = appendix_b(protocol)
    if APP_TYPE_EXAMPLE_3 not in examples:
        return [f"PROTOCOL.md Appendix B does not print an event of type {APP_TYPE_EXAMPLE_3!r}"]
    return (type_classification_problems(schemas) + application_type_problems(schemas, examples)
            + kind_table_problems(schemas) + carrier_document_problems(schemas, protocol)
            + carrier_http_problems(http))

# For a grammar_reject fixture, the declared reject_reason must correspond to an
# actual validator error containing this token — so the fixture proves its reason.
REASON_TOKEN = {
    "missing_required_field:event_id": "event_id",
    "missing_required_field:actor.kind": "actor.kind",
    "missing_context_field:host_id": "host_id",
    "unsupported_schema_major": "schema_major",
    "invalid_identity_ulid": "ULID",
    "invalid_actor_kind": "actor.kind",
    "actor_id_not_ulid": "actor.id",
    "retired_field": "retired field",
    "retired_type": "retired type",
    "retired_scope": "retired scope",
    "unknown_context_field": "unknown context field",
    "missing_bridge_context_field": "bridge field",
    "bridge_field_on_non_external": "bridge-only field",
    "runtime_revision_on_non_agent": "only in the agent context",
    "delegated_agent_forbidden": "delegated agent",
    "on_behalf_of_id_invalid": "on_behalf_of.id",
    "unknown_on_behalf_of_field": "unknown on_behalf_of field",
    "target_required": "requires a target",
    "target_on_broadcast_scope": "broadcast scope",
    "target_kind_invalid": "target.kind",
    "control_event_unsigned": "always-signed control event",
    "type_not_allowed_for_kind": "not allowed for actor.kind",
    "stream_start_seq_not_one": "opens its epoch at producer_seq = 1",
    "data_event_at_seq_one": "data starts at producer_seq = 2",
    "stream_start_duplicate_envelope_field": "duplicates the envelope",
    "stream_start_payload_not_closed": "closed stream.start",
    "stream_end_payload_not_object": "stream.end payload must be a JSON object",
    "store_label_invalid": "store_label",
    "stream_meta_key_not_revisable": "not revisable metadata",
    "payload_content_type_incoherent": "incoherent",
    "content_type_invalid": "media-type grammar",
    "json_domain_violation": "JSON domain",
    "envelope_control_character": "control character",
    "core_digest_malformed": "core_digest",
    "answer_missing_causation_id": "causation_id",
    "identity_revision_unsigned": "sig",
    "identity_revision_not_exactly_one_op": "exactly one",
    "presence_invalid_state": "state",
    "message_missing_body": "payload or attachment",
    # The external bridge family (§15.3, event-schemas.md External family).
    "malformed_cloudevent": "malformed CloudEvent",
    "unsupported_specversion": "specversion",
    "time_malformed": "date-time",
    "lift_inconsistent": "lift inconsistent",
    "external_correlation_forbidden": "no correlation field",
    "external_ext_forbidden": "carries `ext`",
    "external_attachment_forbidden": "carries `attachment`",
    "missing_required_field:on_behalf_of": "requires on_behalf_of",
    # The authority family and the key profiles (§17.2.1, §17.2.3, §17.2.4).
    "key_id_mismatch": "key_id",
    "key_alg_not_ed25519": "must be ed25519",
    "sig_key_id_malformed": "content-derived key_id",
    "root_rotation_form_invalid": "root rotation",
    "attestation_artifact_unsigned": "inner `sig`",
    "attestation_form_invalid": "revocation form",
    "delegation_kind_invalid": "delegation must be an array",
    "enrollment_decision_invalid": "decision",
    # The typed ack recipient (event-schemas.md, PROTOCOL.md §6.2, §19).
    "ack_recipient_invalid": "ack.recipient",
    "ack_recipient_state_invalid": "valid only on delivered or processed",
    "ack_recipient_requires_minor": "requires schema_minor >= 1",
    # The standalone.event carrier (event-schemas.md, Standalone family).
    "carrier_requires_minor": "(carrier_requires_minor",
    "carrier_payload_invalid": "(carrier_payload_invalid)",
    "inner_event_annotated": "(inner_event_annotated)",
    "inner_event_exchange_only": "(inner_event_exchange_only)",
    # The carrier Phase B rows of the inner event's standalone rules and its
    # key-form signature.
    "inner_event_malformed": "(inner_event_malformed)",
    "inner_alg_unsupported": "(inner_alg_unsupported)",
    "inner_sig_invalid": "(inner_sig_invalid)",
    # The payload schema of a directly submitted key.succession at minor 3
    # (TRZ-FAM-250). The specification names no wire code for it, so a broker
    # answers `envelope_invalid` (TRZ-ACC-003).
    "key_succession_payload_invalid": "key.succession payload",
}


def producer_core_of(event: dict) -> dict:
    """The producer-signed core (§4.7) with `sig` still attached, so the one
    signing rule — cover the object minus its signature member — applies to an
    envelope exactly as it does to an enrollment message."""
    return {name: value for name, value in event.items() if name not in PRODUCER_CORE_EXCLUDE}


def event_shaped(obj) -> bool:
    return isinstance(obj, dict) and ("event_id" in obj or "schema" in obj)


def media_class(content_type: str) -> str:
    """Classify a media type for the payload-coherence rule (§4.3, §11): JSON
    media (`application/json`, `*/json`, `*+json`) -> 'json'; `text/*` ->
    'text'; anything else -> 'binary' (inline as base64url)."""
    base = content_type.split(";", 1)[0].strip().lower()
    if base == "application/json" or base.endswith("/json") or base.endswith("+json"):
        return "json"
    if base.startswith("text/"):
        return "text"
    return "binary"


def actor_kind(event: dict):
    """The declared `actor.kind` when it is a known kind, else None."""
    actor = event.get("actor")
    kind = actor.get("kind") if isinstance(actor, dict) else None
    return kind if _in(kind, ACTOR_KINDS) else None


def validate_actor(event: dict, errs: list[str]) -> None:
    """`actor {kind, id}` (§3, §4.3): a known kind and a ULID-only id."""
    if "actor" not in event:
        return
    actor = event["actor"]
    if not isinstance(actor, dict):
        errs.append(f"actor={actor!r} must be an object {{kind, id}}")
        return
    if "kind" not in actor:
        errs.append("actor.kind is required (agent|human|service|device)")
    elif not _in(actor["kind"], ACTOR_KINDS):
        errs.append(f"actor.kind={actor['kind']!r} not in agent|human|service|device")
    aid = actor.get("id")
    if "id" not in actor:
        errs.append("actor.id is required (a ULID)")
    elif is_uuid7(aid):
        errs.append(f"actor.id={aid!r} is a UUIDv7; actor.id is ULID-only "
                    "(the UUIDv7 allowance is retired: ids are broker-allocated at enrollment)")
    elif not is_ulid(aid):
        errs.append(f"actor.id={aid!r} must be a ULID")


def validate_context(event: dict, errs: list[str]) -> None:
    """The closed per-kind `context` object (§4.3): required keys present, no
    unknown keys, `runtime_revision` only for agents, ULID/string shapes."""
    if "context" not in event:
        return
    ctx = event["context"]
    if not isinstance(ctx, dict):
        errs.append(f"context={ctx!r} must be an object")
        return
    kind = actor_kind(event)
    is_external = _in(event.get("type"), EXTERNAL_TYPES)
    known: set[str] = set()
    if kind is not None:
        schema = CONTEXT_SCHEMA[kind]
        known = set(schema["required"]) | set(schema["optional"])
        for k in schema["required"]:
            if k not in ctx:
                errs.append(f"context for actor.kind={kind!r} requires field {k!r}")
        if kind != "agent" and "runtime_revision" in ctx:
            errs.append(_coded("runtime_revision_on_non_agent",
                        f"context.runtime_revision is not allowed for actor.kind={kind!r}: "
                        "runtime_revision exists only in the agent context"))
            known.add("runtime_revision")  # reported once, above, not as unknown too
        # Bridge-only context fields are present iff the event is external.*
        # (§4.3, TRZ-FAM-165): required there, forbidden on every other type,
        # for every actor kind. A malformed `type` cannot judge them (§9), and
        # external.* of a non-service actor is refused for its type.
        etype = event.get("type")
        if is_external or not isinstance(etype, str) or has_control(etype):
            known |= BRIDGE_CONTEXT_FIELDS
            for k in BRIDGE_CONTEXT_REQUIRED if is_external and kind == "service" else ():
                if k not in ctx:
                    errs.append(_coded("missing_bridge_context_field",
                                f"context for an external.* event requires bridge field {k!r} "
                                "(source_policy, time_source, external_type; §4.3)"))
        else:
            for k in sorted(BRIDGE_CONTEXT_FIELDS & set(ctx)):
                errs.append(_coded(
                    "bridge_field_on_non_external",
                    f"context.{k} is a bridge-only field present only on external.* events, "
                    f"not on {etype!r} (§4.3)"))
        for k in sorted(set(ctx) - known - BRIDGE_CONTEXT_FIELDS):
            errs.append(_coded("unknown_context_field",
                        f"unknown context field {k!r} for actor.kind={kind!r} "
                        "(context is a closed schema; extensions go under ext)"))
        # A member that must not be there is refused for that, once (§9).
        known.discard("runtime_revision" if kind != "agent" else None)
        ctx = {k: v for k, v in ctx.items() if k in known}
    # Shapes hold regardless of kind (a malformed actor must not hide them).
    for k in CONTEXT_ULID_FIELDS:
        if k in ctx and not is_ulid(ctx[k]):
            errs.append(f"context.{k}={ctx[k]!r} must be a ULID")
    for k, v in ctx.items():
        if k not in CONTEXT_ULID_FIELDS and not isinstance(v, str):
            errs.append(f"context.{k}={v!r} must be a string")
        elif k in known and kind is not None and k in CONTEXT_SCHEMA[kind]["required"] \
                and k not in CONTEXT_ULID_FIELDS and not nonempty_str(v):
            errs.append(f"context.{k} must be a non-empty string")


def validate_on_behalf_of(event: dict, errs: list[str]) -> None:
    """`on_behalf_of {kind, id}` (§4.3): a CLOSED object — a delegate kind
    (never `agent`) and a ULID or absolute URI id, nothing else (extensions go
    under `ext`, never inside the delegation axis)."""
    if "on_behalf_of" not in event:
        return
    obo = event["on_behalf_of"]
    if not isinstance(obo, dict):
        errs.append(f"on_behalf_of={obo!r} must be an object {{kind, id}}")
        return
    for extra in sorted(set(obo) - ON_BEHALF_OF_KEYS):
        errs.append(_coded("unknown_on_behalf_of_field",
                    f"unknown on_behalf_of field {extra!r}: on_behalf_of is closed to {{kind, id}}"))
    kind = obo.get("kind")
    if kind == "agent":
        errs.append(_coded("delegated_agent_forbidden",
                    "on_behalf_of.kind='agent' is forbidden: a delegated agent does not exist — "
                    "an agent is a first-class principal (use directive/command correlation)"))
    elif not _in(kind, DELEGATE_KINDS):
        errs.append(f"on_behalf_of.kind={kind!r} not in human|service|device")
    oid = obo.get("id")
    if not (is_ulid(oid) or is_abs_uri(oid)):
        errs.append(f"on_behalf_of.id={oid!r} must be a ULID or an absolute URI (RFC 3986)")


def validate_routing(event: dict, errs: list[str]) -> None:
    """The closed routing matrix (§6.1)."""
    routing = event.get("routing")
    if not isinstance(routing, dict):
        errs.append(f"routing must be an object with a valid scope, got {routing!r}")
        return
    scope = routing.get("scope")
    if _in(scope, RETIRED_SCOPES):
        errs.append(_coded("retired_scope",
                    f"routing.scope {scope!r} is a retired scope (renamed {RETIRED_SCOPES[scope]!r})"))
        return
    if not _in(scope, VALID_SCOPES):
        errs.append(f"routing.scope={scope!r} not in {sorted(VALID_SCOPES)}")
        return
    tgt = routing.get("target")
    if scope in BROADCAST_SCOPES:
        if "target" in routing:
            errs.append(_coded("target_on_broadcast_scope",
                        f"routing.scope {scope!r} is a broadcast scope and carries no target "
                        "(a target is FORBIDDEN on host|domain|federated)"))
        return
    legal = TARGETED_SCOPES[scope]
    if tgt is None:
        errs.append(f"routing.scope {scope!r} requires a target of kind {'|'.join(sorted(legal))} with an id")
        return
    if not isinstance(tgt, dict):
        errs.append(f"routing.target={tgt!r} must be an object {{kind, id}}")
        return
    kind = tgt.get("kind")
    if "kind" not in tgt:
        errs.append("routing.target requires a kind")
    elif not _in(kind, TARGET_KINDS):
        errs.append(_coded("target_kind_invalid",
                    f"routing.target.kind={kind!r} is invalid: target.kind is one of actor|stream|group"))
    elif not _in(kind, legal):
        errs.append(_coded("target_kind_invalid",
                    f"routing.target.kind={kind!r} is not legal for scope {scope!r} "
                    f"(allowed: {'|'.join(sorted(legal))})"))
    # The kind selects the form of the id, so an illegal kind does not judge it (§9).
    if not _in(kind, legal):
        return
    tid = tgt.get("id")
    if _in(kind, {"actor", "stream"}) and not is_ulid(tid):
        errs.append(f"routing.target.id ({kind}) {tid!r} must be a ULID")
    elif kind == "group" and not nonempty_str(tid):
        errs.append(f"routing.target.id (group) {tid!r} must be a non-empty token")


# --- CloudEvents: parsing, validation, normalization (PROTOCOL.md §15.3) ------

def parse_rfc3339(v):
    """Parse an RFC 3339 `date-time` into `(epoch_seconds, fraction, digits)`,
    or None when it is not one.

    `T` and `Z` are case-insensitive (RFC 3339 §5.6); `-00:00` is the UNKNOWN
    local offset of §4.3 and is refused, while `+00:00` and `Z` are UTC. The
    fraction is kept as the WRITTEN digit string with trailing zeros
    stripped, never truncated or rounded to a fixed width, so `.1234567891Z` and
    `.1234567892Z` are different instants (two events, two dedup identities);
    `digits` keeps the count the source wrote, because the lift rule requires
    the same instant AND the same precision. Two values name the same instant
    iff their `(epoch_seconds, fraction)` pairs are equal. A leap second
    (`:60`) is a deliberate narrowing — `producer_time` has no leap-second
    rendering in this protocol — and parses as malformed (§15.3 rule 3)."""
    m = RFC3339_ANY_RE.fullmatch(v) if isinstance(v, str) else None
    if not m:
        return None
    if int(m.group(6)) > 59:  # a leap second is outside the profile
        return None
    frac = (m.group(7) or "")[1:]
    try:
        base = datetime.datetime(
            int(m.group(1)), int(m.group(2)), int(m.group(3)),
            int(m.group(4)), int(m.group(5)), int(m.group(6)),
            tzinfo=datetime.timezone.utc,
        )
    except ValueError:
        return None
    if m.group(8) is None:  # a numeric offset: subtract it to reach UTC
        oh, om = int(m.group(10)), int(m.group(11))
        if oh > 23 or om > 59:
            return None
        offset = oh * 3600 + om * 60
        if m.group(9) == "-" and offset == 0:
            # RFC 3339 §4.3: `-00:00` says the offset to local time is UNKNOWN,
            # not that the instant is UTC. `producer_time` is a UTC rendering,
            # so a time that refuses to name its offset is `time_malformed`;
            # `+00:00` and `Z`/`z` are UTC and lift normally.
            return None
        try:
            # The UTC rendering must keep a four-digit year 0001-9999:
            # `9999-12-31T23:59:59-23:59` and `0001-01-01T00:00:00+23:59` leave
            # it, and `producer_time` has no rendering for either. `datetime`
            # carries exactly those bounds, so its overflow IS the rule.
            base -= datetime.timedelta(seconds=offset if m.group(9) == "+" else -offset)
        except (OverflowError, ValueError):
            return None
    epoch = int(base.timestamp())
    return (epoch, frac.rstrip("0"), len(frac))


def is_utc_time(v) -> bool:
    """The form of `producer_time`: an RFC 3339 time in UTC with `Z` (§4.3)."""
    return isinstance(v, str) and bool(RFC3339_RE.fullmatch(v)) and parse_rfc3339(v) is not None


def is_media_type(v) -> bool:
    """RFC 7231 §3.1.1.1 — `type "/" subtype *( OWS ";" OWS parameter )` with
    `token`s per RFC 7230 §3.2.6 and `parameter = token "=" ( token /
    quoted-string )`. Scanned rather than regex-matched because a `;` inside a
    quoted parameter value is not a separator. An empty type or subtype, a
    trailing or empty parameter (`application/json;`), a parameter without a
    value (`; nope`), and an unterminated quoted-string are all malformed
    (§15.3 rule 3)."""
    if not isinstance(v, str) or has_control(v):
        return False
    m = HTTP_TOKEN_RE.match(v)
    if not m or m.end() >= len(v) or v[m.end()] != "/":
        return False
    m = HTTP_TOKEN_RE.match(v, m.end() + 1)
    if not m:
        return False
    i = m.end()
    while i < len(v):
        while i < len(v) and v[i] in " \t":       # OWS
            i += 1
        if i >= len(v) or v[i] != ";":
            return False
        i += 1
        while i < len(v) and v[i] in " \t":       # OWS
            i += 1
        m = HTTP_TOKEN_RE.match(v, i)             # parameter name
        if not m or m.end() >= len(v) or v[m.end()] != "=":
            return False
        i = m.end() + 1
        if i < len(v) and v[i] == '"':            # quoted-string value
            i += 1
            while True:
                if i >= len(v):
                    return False                  # unterminated
                c = v[i]
                if c == "\\":                     # quoted-pair
                    if i + 1 >= len(v):
                        return False
                    i += 2
                    continue
                if c == '"':
                    i += 1
                    break
                if not (c == " " or 0x21 <= ord(c) <= 0x7E or ord(c) >= 0x80):
                    return False                  # qdtext / obs-text, never C0 / DEL
                i += 1
        else:                                     # token value
            m = HTTP_TOKEN_RE.match(v, i)
            if not m:
                return False
            i = m.end()
    return True


def is_canonical_b64url(v) -> bool:
    """CANONICAL base64url (RFC 4648 §5), the §11.3 inline form for a non-JSON,
    non-text payload: the unpadded alphabet, an encoded length never ≡ 1
    (mod 4), and **zero pad bits** — the string must re-encode to itself. The
    alphabet alone is not enough: `"A"` decodes to nothing and `"QR"` and `"QQ"`
    would decode to the same byte, so two spellings would name one body (and a
    decoder would raise instead of validating)."""
    if not (isinstance(v, str) and v and B64URL_RE.fullmatch(v)) or len(v) % 4 == 1:
        return False
    try:
        raw = base64.urlsafe_b64decode(v + "=" * (-len(v) % 4))
    except Exception:
        return False
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii") == v


def is_std_base64(v) -> bool:
    """Valid STANDARD base64 (RFC 4648 §4, padded) — the `data_base64` encoding
    (rule 5). Decoded with `validate=True` and re-encoded, so a wrong alphabet,
    a wrong length, or missing/loose padding all fail (base64url is not base64)."""
    if not isinstance(v, str) or not B64_STD_RE.fullmatch(v):
        return False
    try:
        raw = base64.b64decode(v, validate=True)
    except Exception:
        return False
    return base64.b64encode(raw).decode("ascii") == v


def ce_extension_names(ce: dict) -> list[str]:
    """Every member that is not a core attribute and not a data member: the
    CloudEvents extension attributes, in **UTF-16 name order** — the same order
    JCS puts them in, so rule 4 reports them in the order they are hashed."""
    return sorted(set(ce) - CE_KNOWN_MEMBERS,
                  key=lambda name: str(name).encode("utf-16-be", "surrogatepass"))


def ce_attribute_problem(ce: dict, name: str, required: bool, stored: bool):
    """One CloudEvents context attribute, checked completely before the next one
    is looked at (§15.3, attribute-major precedence): presence → not-`null` →
    type and non-emptiness → control characters → grammar. Returns a
    `(code, message)` pair or None."""
    code = "time_malformed" if name == "time" else "malformed_cloudevent"
    if name not in ce:
        if required:
            return ("malformed_cloudevent",
                    f"malformed CloudEvent payload: required attribute {name!r} is missing")
        return None
    value = ce[name]
    if value is None:
        if required:
            return ("malformed_cloudevent",
                    f"malformed CloudEvent payload: required attribute {name!r} is null "
                    "(a REQUIRED attribute encoded as null is malformed)")
        if stored:
            return (code,
                    f"malformed CloudEvent payload: optional attribute {name!r} is null "
                    "(normalization unsets a null optional; a stored payload never carries one)")
        return None  # an arriving null optional is legal: it normalizes to absent
    if name == "time":
        # `time` reports every failure as `time_malformed`: it is one grammar,
        # and a control character is a violation of it like any other.
        if has_control(value):
            return (code, f"CloudEvent payload time={value!r} carries a control character, so it is not "
                          "an RFC 3339 date-time")
        if parse_rfc3339(value) is None:
            return (code, f"CloudEvent payload time={value!r} is not an RFC 3339 date-time")
        return None
    if not nonempty_str(value):
        return (code, f"malformed CloudEvent payload: attribute {name}={value!r} must be a "
                      "non-empty string")
    if has_control(value):
        return (code, f"malformed CloudEvent payload: {name!r}={value!r} carries a control character "
                      "(U+0000-U+001F or U+007F), which no attribute name or value may")
    if name == "source":
        # ONE URI profile (§15.3): a `source` never carries a fragment, arriving
        # or stored. A STORED source is additionally an absolute, hierarchical
        # URI. An ARRIVING one can be a relative reference, which
        # `resolve_source` refuses with `source_unresolvable`.
        if "#" in value:
            return (code, f"malformed CloudEvent payload: source={value!r} carries a fragment, which is "
                          "outside the closed URI profile (§15.3, one URI profile)")
        if stored and not is_hier_abs_uri(value):
            return (code, f"malformed CloudEvent payload: stored source={value!r} must be an absolute, "
                          "hierarchical URI (scheme://authority/path[?query]) in the closed profile — "
                          "v1 refuses a relative source at ingress (source_unresolvable)")
    elif name == "datacontenttype" and not is_media_type(value):
        return (code, f"malformed CloudEvent payload: datacontenttype={value!r} must match the RFC 7231 "
                      "§3.1.1.1 media-type grammar: type/subtype with token or quoted-string "
                      "parameters, no empty or trailing parameter")
    elif name == "dataschema" and not is_abs_uri_with_fragment(value):
        return (code, f"malformed CloudEvent payload: dataschema={value!r} must be an ABSOLUTE URI in "
                      "the closed profile with an optional fragment (CloudEvents types it URI, not "
                      "URI-reference), so a relative reference is malformed")
    return None


def ce_extension_problem(ce: dict, name: str, stored: bool):
    """One extension attribute: its NAME, then its value — a JSON string, a JSON
    boolean, or a JSON integer in the CloudEvents `Integer` range. Stored
    verbatim, never lifted or interpreted (§15.3 rule 4)."""
    if has_control(name):
        return ("malformed_cloudevent",
                f"malformed CloudEvent payload: extension attribute name {name!r} carries a control "
                "character (U+0000-U+001F or U+007F), which no attribute name may")
    if not CE_EXT_NAME_RE.fullmatch(name):
        return ("malformed_cloudevent",
                f"malformed CloudEvent payload: extension attribute name {name!r} must match [a-z0-9]+")
    value = ce[name]
    if value is None:
        if stored:
            return ("malformed_cloudevent",
                    f"malformed CloudEvent payload: extension attribute {name!r} is null "
                    "(normalization unsets it; a stored payload never carries one)")
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        if has_control(value):
            return ("malformed_cloudevent",
                    f"malformed CloudEvent payload: {name!r}={value!r} carries a control character "
                    "(U+0000-U+001F or U+007F), which no attribute name or value may")
        return None
    if isinstance(value, int):
        if not (CE_INTEGER_MIN <= value <= CE_INTEGER_MAX):
            return ("malformed_cloudevent",
                    f"malformed CloudEvent payload: extension attribute {name}={value!r} is outside the "
                    f"CloudEvents Integer range {CE_INTEGER_MIN}..{CE_INTEGER_MAX}")
        return None
    what = ("a non-integral number" if isinstance(value, float)
            else "an object or array" if isinstance(value, (dict, list)) else "not a JSON scalar")
    return ("malformed_cloudevent",
            f"malformed CloudEvent payload: extension attribute {name}={value!r} is {what}; a value is a "
            "JSON string, a JSON boolean, or a JSON integer (§15.3 rule 4)")


def check_cloudevent(ce, stored: bool) -> list[tuple[str, str]]:
    """The structured-mode CloudEvents rules of §15.3, **in precedence order**,
    as `(reject_code, message)` pairs — so the ingress path can take the FIRST
    code (its HTTP answer) and the envelope path can report every message.

    Rule 0 (the closed JSON domain) comes before rule 1 (`specversion`); rules
    2-4 are attribute-major — `id`, `source`, `type`, then `subject`, `time`,
    `datacontenttype`, `dataschema`, then the extensions in UTF-16 name order,
    each attribute checked completely before the next — and rule 5 closes with
    `data` / `data_base64`.

    `stored=True` is the post-normalization form an `external.*` payload holds:
    no `null` optional survives it (normalization removes them) and `source` is
    an ABSOLUTE URI. `stored=False` is the arriving form: a `null` optional is
    legal there, and this check passes a relative `source`, which
    `resolve_source` then refuses with `source_unresolvable`."""
    if not isinstance(ce, dict):
        return [("malformed_cloudevent",
                 f"malformed CloudEvent payload: {ce!r} must be a JSON object "
                 "(the stored CloudEvent, §15.3)")]
    out: list[tuple[str, str]] = []
    # Rule 0: the closed JSON domain, checked before anything reads a value.
    out.extend(("malformed_cloudevent", f"malformed CloudEvent payload: {problem}")
               for problem in json_domain_problems(ce))
    # Rule 1: the pinned spec version. A missing `specversion` is answered with
    # the same specific code — v1 speaks CloudEvents 1.0 and nothing else.
    if ce.get("specversion") != CE_SPECVERSION:
        out.append(("unsupported_specversion",
                    f"CloudEvent payload specversion={ce.get('specversion')!r} must be "
                    f"{CE_SPECVERSION!r} (v1 adopts CloudEvents 1.0.2 only)"))
    # Rules 2 and 3: the REQUIRED then the OPTIONAL attributes, attribute-major.
    for name in ("id", "source", "type"):
        problem = ce_attribute_problem(ce, name, required=True, stored=stored)
        if problem:
            out.append(problem)
    for name in ("subject", "time", "datacontenttype", "dataschema"):
        problem = ce_attribute_problem(ce, name, required=False, stored=stored)
        if problem:
            out.append(problem)
    # Rule 4: extension attributes, in UTF-16 name order (the JCS member order).
    for name in ce_extension_names(ce):
        problem = ce_extension_problem(ce, name, stored=stored)
        if problem:
            out.append(problem)
    # Rule 5: at most one body member; `data_base64` is standard padded base64.
    if "data" in ce and "data_base64" in ce:
        out.append(("malformed_cloudevent",
                    "malformed CloudEvent payload: at most one of data / data_base64 may be present"))
    if "data_base64" in ce and not is_std_base64(ce["data_base64"]):
        out.append(("malformed_cloudevent",
                    f"malformed CloudEvent payload: data_base64={ce.get('data_base64')!r} is not "
                    "valid standard base64 (RFC 4648 §4, padded)"))
    return out


def normalize_cloudevent(ce: dict, resolved_source: str) -> dict:
    """Normalization, the one step of §15.3 — the result is the **stored
    CloudEvent** and nothing else about the document changes: every OPTIONAL
    context attribute or extension attribute whose value is `null` is unset, so
    the null form and the omitted form become identical (a null-vs-omitted retry
    is an EXACT retry, not a conflict).

    `resolved_source` is the result of `resolve_source`. In v1 it is the `source`
    as received, so the dedup key, `on_behalf_of.id`, the retry identity and the
    stored payload all carry the same URI."""
    optional = set(CE_OPTIONAL_ATTRS) | set(ce_extension_names(ce))
    out = {k: v for k, v in ce.items() if not (k in optional and v is None)}
    out["source"] = resolved_source
    return out


# --- RFC 3986 normalization for namespace matching (§15.3) --------------------

# RFC 3986 appendix B — the scheme-agnostic URI-reference parse. `urllib.parse`
# resolves references only for schemes it knows, so §5.2 is implemented here
# instead: a `trenza://` base must resolve exactly like an `https://` one.
_URI_REFERENCE_RE = re.compile(
    r"^(?:(?P<scheme>[^:/?#]+):)?(?://(?P<authority>[^/?#]*))?"
    r"(?P<path>[^?#]*)(?:\?(?P<query>[^#]*))?(?:#(?P<fragment>.*))?$"
)


def parse_uri_reference(ref):
    """Parse a URI-reference into `{scheme, authority, path, query, fragment}`
    (absent components are None), or None when it is not a well-formed RFC 3986
    reference at all — a bad `%`-escape, an authority with two userinfo `@`, a
    non-decimal port, an IP-literal. §15.3 separates the two refusals: a
    malformed reference is `400 malformed_cloudevent`, while a well-formed
    relative reference is `400 source_unresolvable`."""
    if not isinstance(ref, str) or has_control(ref):
        return None
    m = _URI_REFERENCE_RE.fullmatch(ref)
    if not m:
        return None
    parts = m.groupdict()
    if parts["scheme"] is not None and not _URI_SCHEME_RE.fullmatch(parts["scheme"]):
        return None
    if parts["scheme"] is None and parts["authority"] is None and parts["path"] \
            and not parts["path"].startswith("/") and ":" in parts["path"].split("/", 1)[0]:
        # RFC 3986 §4.2: a `relative-ref` without an authority is
        # `path-absolute`, `path-noscheme` or `path-empty`, and a
        # `path-noscheme` first segment is `segment-nz-nc` — it may NOT contain
        # ':', because the string would then read as a scheme instead. So
        # `:foo` and `a:b/c` are not relative references at all, while `./a:b`
        # and `a/b:c` are (the colon is not in the first segment).
        return None
    if parts["authority"] is not None and not _authority_ok(parts["authority"]):
        return None
    if not _URI_PATH_RE.fullmatch(parts["path"] or ""):
        return None
    for component, pattern in (("query", _URI_QUERY_RE), ("fragment", _URI_FRAGMENT_RE)):
        if parts[component] is not None and not pattern.fullmatch(parts[component]):
            return None
    return parts


# `merge_paths` and `resolve_reference` implement relative-`source` resolution,
# deferred to v1.x: the v1 ingress path does not call them, and the
# deferred fixtures keep them exercised through the unit tests.
def merge_paths(base: dict, ref_path: str) -> str:
    """RFC 3986 §5.2.3 — merge a relative-path reference onto the base path."""
    if base.get("authority") is not None and not base.get("path"):
        return "/" + ref_path
    base_path = base.get("path") or ""
    return base_path[:base_path.rfind("/") + 1] + ref_path if "/" in base_path else ref_path


def resolve_reference(base_uri: str, ref: str):
    """RFC 3986 §5.2.2 reference resolution + §5.3 recomposition, in the generic
    (scheme-independent) form. Returns the target URI, or None when either input
    is not a well-formed reference. Strict mode: a reference carrying a scheme
    is already the target."""
    base, reference = parse_uri_reference(base_uri), parse_uri_reference(ref)
    if base is None or reference is None or base.get("scheme") is None:
        return None
    if reference["scheme"] is not None:
        target = {"scheme": reference["scheme"], "authority": reference["authority"],
                  "path": remove_dot_segments(reference["path"] or ""), "query": reference["query"]}
    elif reference["authority"] is not None:
        target = {"scheme": base["scheme"], "authority": reference["authority"],
                  "path": remove_dot_segments(reference["path"] or ""), "query": reference["query"]}
    elif not reference["path"]:
        target = {"scheme": base["scheme"], "authority": base["authority"], "path": base["path"] or "",
                  "query": reference["query"] if reference["query"] is not None else base["query"]}
    else:
        path = (remove_dot_segments(reference["path"]) if reference["path"].startswith("/")
                else remove_dot_segments(merge_paths(base, reference["path"])))
        target = {"scheme": base["scheme"], "authority": base["authority"], "path": path,
                  "query": reference["query"]}
    out = target["scheme"] + ":"
    if target["authority"] is not None:
        out += "//" + target["authority"]
    out += target["path"]
    if target["query"] is not None:
        out += "?" + target["query"]
    return out


def remove_dot_segments(path: str) -> str:
    """RFC 3986 §5.2.4 — the `.` / `..` removal every normalized path gets, so
    `/hooks/gitlab/../gitlab-evil` can never sneak past a path-prefix match."""
    out: list[str] = []
    while path:
        if path.startswith("../"):
            path = path[3:]
        elif path.startswith("./"):
            path = path[2:]
        elif path.startswith("/./"):
            path = "/" + path[3:]
        elif path == "/.":
            path = "/"
        elif path.startswith("/../"):
            path = "/" + path[4:]
            if out:
                out.pop()
        elif path == "/..":
            path = "/"
            if out:
                out.pop()
        elif path in (".", ".."):
            path = ""
        else:
            seg_end = path.find("/", 1) if path.startswith("/") else path.find("/")
            if seg_end == -1:
                out.append(path)
                path = ""
            else:
                out.append(path[:seg_end])
                path = path[seg_end:]
    return "".join(out)


def pct_normalize(s: str) -> str:
    """RFC 3986 §6.2.2.2 — percent-encoding normalization: hex digits uppercased
    and an escaped *unreserved* character decoded, so `%7e` and `~` are one
    thing and `%2F` is still an escaped separator."""
    out: list[str] = []
    i = 0
    while i < len(s):
        if s[i] == "%" and re.fullmatch(r"[0-9A-Fa-f]{2}", s[i + 1:i + 3]):
            hx = s[i + 1:i + 3].upper()
            ch = chr(int(hx, 16))
            out.append(ch if re.fullmatch(r"[A-Za-z0-9\-._~]", ch) else "%" + hx)
            i += 3
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


def normalized_uri_parts(uri: str):
    """`(scheme, authority, path)` under RFC 3986 §6.2 syntax-based normalization
    — lowercase scheme and host, the default port for the scheme removed,
    percent-encoding normalized, dot segments removed, an empty path read as
    `/`. Returns None when the URI carries **userinfo**, which §15.3 rejects
    outright (a `source` is a namespace, never a credential). Query and fragment
    are ignored here: they are irrelevant to matching but preserved in the dedup
    key, which uses the source verbatim."""
    if not isinstance(uri, str) or has_control(uri):
        # urlsplit strips \t / \n / \r, so a control character must never reach
        # it: authorization would then see a different string from the stored
        # one (§15.3).
        return None
    try:
        parts = urllib.parse.urlsplit(uri)
        netloc = parts.netloc
    except ValueError:  # urllib rejects some bracket / port forms outright
        return None
    if "@" in netloc:
        return None
    host, _, port = netloc.rpartition(":") if ":" in netloc else (netloc, "", "")
    scheme = parts.scheme.lower()
    host = pct_normalize(host).lower()
    if port:
        # The port is compared by DECIMAL VALUE (§15.3): an empty port or the
        # scheme's default is removed (`:0443` is 443), and any other is
        # rendered canonically (`:08443` is 8443), so a leading zero can never
        # smuggle a source past a namespace or split one namespace in two.
        if not port.isdigit():
            return None
        value = int(port)
        port = "" if value == DEFAULT_PORTS.get(scheme) else str(value)
    authority = f"{host}:{port}" if port else host
    path = remove_dot_segments(pct_normalize(parts.path)) or "/"
    return scheme, authority, path


def namespace_match(namespaces, uri: str) -> bool:
    """§15.3 canonical namespace matching, never a string prefix: exact scheme,
    exact authority (host + effective port), and a path-segment-prefix match at
    a `/` boundary — `/hooks/gitlab` matches `/hooks/gitlab` and
    `/hooks/gitlab/x`, never `/hooks/gitlab-evil`."""
    got = normalized_uri_parts(uri)
    if got is None or not isinstance(namespaces, list):
        return False
    scheme, authority, path = got
    for ns in namespaces:
        if not isinstance(ns, dict):
            continue
        want = normalized_uri_parts(
            f"{ns.get('scheme', '')}://{ns.get('authority', '')}{ns.get('path_prefix', '') or '/'}")
        if want is None:
            continue
        if (scheme, authority) != (want[0], want[1]):
            continue
        prefix = want[2].rstrip("/")
        if not prefix or path == prefix or path.startswith(prefix + "/"):
            return True
    return False


# --- JCS canonicalization and the retry-identity digest (§15.3) ---------------

# RFC 8785 §3.2.2.2: only the quote, the backslash and the C0 controls are
# escaped; five of the controls have a short form and the rest use lowercase
# `\u00xx`. Everything else — DEL, non-ASCII, non-BMP — stays literal UTF-8.
_JCS_SHORT_ESCAPES = {0x08: "\\b", 0x09: "\\t", 0x0A: "\\n", 0x0C: "\\f", 0x0D: "\\r",
                      0x22: '\\"', 0x5C: "\\\\"}


def es6_number(value) -> str:
    """A JSON number as ECMAScript `Number.prototype.toString` renders it — the
    serialization RFC 8785 §3.2.2.3 requires.

    An integer prints as itself. A float goes through Python's `repr`, which is
    already the SHORTEST round-tripping decimal, and is then re-rendered under
    the ES6 rules: `-0` and `0` are both `0`, an integral value carries no
    fraction (`1.0` → `1`), decimal notation is used while
    1e-7 ≤ |x| < 1e21, and outside that range the exponent form has no leading
    zeros and an explicit sign (`1e+21`, `1e-7`). NaN and ±Infinity are not
    JSON at all and never reach here (the fixture loader refuses them)."""
    if isinstance(value, bool) or isinstance(value, int):
        return str(value)
    if value != value or value in (float("inf"), float("-inf")):
        raise ValueError(f"{value!r} is not a JSON number")
    if value == 0:
        return "0"  # RFC 8785: -0 canonicalizes to 0
    sign = "-" if value < 0 else ""
    text = repr(abs(value))
    mantissa, _sep, exponent = text.partition("e")
    exp = int(exponent) if exponent else 0
    int_part, _dot, frac_part = mantissa.partition(".")
    raw = int_part + frac_part
    digits = raw.lstrip("0")
    # `n` is the decimal exponent of the ES6 algorithm: value = 0.digits × 10^n.
    n = len(int_part) + exp - (len(raw) - len(digits))
    digits = digits.rstrip("0") or "0"
    k = len(digits)
    if k <= n <= 21:
        return sign + digits + "0" * (n - k)
    if 0 < n <= 21:
        return sign + digits[:n] + "." + digits[n:]
    if -6 < n <= 0:
        return sign + "0." + "0" * -n + digits
    mantissa = digits if k == 1 else digits[0] + "." + digits[1:]
    return f"{sign}{mantissa}e{'+' if n - 1 >= 0 else '-'}{abs(n - 1)}"


def jcs_string(value: str) -> str:
    """RFC 8785 §3.2.2.2 string serialization."""
    out = ['"']
    for ch in value:
        code = ord(ch)
        if code in _JCS_SHORT_ESCAPES:
            out.append(_JCS_SHORT_ESCAPES[code])
        elif code < 0x20:
            out.append(f"\\u{code:04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def jcs_text(value) -> str:
    """RFC 8785 canonical JSON text: literals as `true`/`false`/`null`, numbers
    per `es6_number`, strings per `jcs_string`, arrays in order, and object
    members sorted by the **UTF-16 code units** of their names (so a non-BMP
    key sorts by its surrogate pair, not by code point) with no whitespace."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return es6_number(value)
    if isinstance(value, str):
        return jcs_string(value)
    if isinstance(value, list):
        return "[" + ",".join(jcs_text(item) for item in value) + "]"
    if isinstance(value, dict):
        members = sorted(value.items(), key=lambda kv: str(kv[0]).encode("utf-16-be"))
        return "{" + ",".join(f"{jcs_string(str(k))}:{jcs_text(v)}" for k, v in members) + "}"
    raise TypeError(f"{value!r} is not a JSON value")


def jcs(obj) -> bytes:
    """RFC 8785 (JCS) **in full** — ES6 number serialization and UTF-16 member
    ordering included, because a CloudEvent's `data` is arbitrary JSON and may
    hold floats or non-BMP keys (§15.3, retry identity). Implemented here rather
    than reused from `tools/signature_vectors.py` so the fixture validator stays
    stdlib-only (that module needs `cryptography`); for the envelope subset both
    produce the same bytes."""
    return jcs_text(obj).encode("utf-8")


def retry_identity(payload: dict, ev_type: str, subject, on_behalf_of, routing,
                   retention_class, external_type, data_content_type) -> dict:
    """The retry-identity projection (§15.3, event-schemas.md): only
    source-determined and policy-determined content, so the digest is computable
    from the candidate ALONE. Everything bridge-allocated or receive-time
    dependent — `event_id`, the stream fields, `producer_seq`, `producer_time`,
    `context.time_source`, `context.host_id`, `context.service`,
    `context.source_policy`, `sig` — is excluded on purpose: a time-less
    CloudEvent received twice is the same event, and a retry that arrives after
    the outbox row was compacted still matches the durable mapping row."""
    ident = {
        "payload": payload,
        "type": ev_type,
        "on_behalf_of": on_behalf_of,
        "routing": routing,
        "context": {"external_type": external_type},
    }
    if subject is not None:
        ident["subject"] = subject
    if retention_class is not None:
        ident["retention_class"] = retention_class
    if data_content_type is not None:
        ident["context"]["data_content_type"] = data_content_type
    return ident


def admitted_digest(ident: dict) -> str:
    """`admitted_digest = "sha256:" + hex(SHA-256(JCS(retry_identity)))`."""
    return "sha256:" + hashlib.sha256(jcs(ident)).hexdigest()


def validate_external_event(event: dict, errs: list[str]) -> None:
    """The `external.*` bridge family (§15.3, event-schemas.md External family).

    Three rule groups, each a permanent Phase B rejection (§9):

    1. **the payload is a stored CloudEvent** in the bounded profile — checked
       by `check_cloudevent(stored=True)`;
    2. **the lifted envelope fields are derived projections that MUST agree with
       it** (`lift_inconsistent`) — the payload is the authoritative copy, so a
       disagreement is never resolved in the envelope's favour;
    3. **the external-only envelope rules**: no correlation axis, no `ext`, no
       `attachment` — nothing inside Trenza caused an external event, the bridge
       never copies CloudEvents attributes into `ext`, and an external event is
       always inline.

    `on_behalf_of.id` equals the payload's `source` (v1: `on_behalf_of`
    templates are deferred to v1.x)."""
    payload = event.get("payload")
    if "payload" in event:  # the body rule of the type reports an absent payload
        for code, msg in check_cloudevent(payload, stored=True):
            errs.append(_coded(code, msg))
    ce = payload if isinstance(payload, dict) else {}
    ctx = event.get("context") if isinstance(event.get("context"), dict) else {}
    etype = event.get("type")

    # (3) The external-only envelope rules.
    for f in EXTERNAL_FORBIDDEN_CORRELATION:
        if f in event:
            errs.append(_coded("external_correlation_forbidden",
                        f"an external.* event carries no correlation field, got {f!r}: nothing "
                        "inside Trenza caused an external event (a consumer that derives a native "
                        "event sets causation_id on the derived event, §5.1)"))
    if "ext" in event:
        errs.append(_coded("external_ext_forbidden",
                    "an external.* event carries `ext`: the bridge MUST NOT copy CloudEvents "
                    "attributes into ext — dataschema and the extension attributes stay in the payload"))
    if "attachment" in event:
        errs.append(_coded("external_attachment_forbidden",
                    "an external.* event carries `attachment`: an external event is always inline "
                    "(the policy's maximum event size keeps the wrapped event under the inline limit, §11.1)"))

    # (2) Lift consistency, row by row (event-schemas.md "Lift consistency").
    # A row compares two members, so it applies only when both are present and
    # each has its own valid form (PROTOCOL.md §9). Otherwise another rule
    # reports the absence or the form, with its own code.
    if is_media_type(event.get("content_type")) and event["content_type"] != EXTERNAL_CONTENT_TYPE:
        errs.append(_coded("lift_inconsistent",
                    f"lift inconsistent: content_type={event.get('content_type')!r} must be "
                    f"{EXTERNAL_CONTENT_TYPE!r} on an external.* event"))
    retention = event.get("retention_class", "default")
    if etype == EXTERNAL_INTENT_TYPE and _in(retention, RETENTION_CLASSES - {"directive"}):
        errs.append(_coded("lift_inconsistent",
                    f"lift inconsistent: retention_class={event.get('retention_class')!r} must be "
                    "'directive' on an external.intent (a lost trigger stays visible, §5.1)"))
    if etype == EXTERNAL_FACT_TYPE and _in(retention, RETENTION_CLASSES - {"default"}):
        errs.append(_coded("lift_inconsistent",
                    f"lift inconsistent: retention_class={event.get('retention_class')!r} on an "
                    "external.fact must be absent or 'default'"))
    if "on_behalf_of" not in event:
        errs.append("an external.* event requires on_behalf_of: the external principal the bridge "
                    "delegates for (missing_required_field:on_behalf_of, §15.3)")
    if isinstance(payload, dict):
        _check_lifted_members(event, ce, ctx, errs)
    # The bridge-only context fields' own grammar (event-schemas.md); presence is
    # enforced by the bridge-context boundary in validate_context.
    policy_name = ctx.get("source_policy")
    if isinstance(ctx.get("time_source"), str) and ctx["time_source"] not in TIME_SOURCES:
        errs.append(f"context.time_source={ctx['time_source']!r} must be 'source' or 'bridge'")
    if "source_policy" in ctx and not (isinstance(policy_name, str) and SOURCE_POLICY_RE.fullmatch(policy_name)):
        errs.append(f"context.source_policy={policy_name!r} must match [A-Za-z0-9._~-]{{1,64}}")


def _check_lifted_members(event: dict, ce: dict, ctx: dict, errs: list[str]) -> None:
    """The rows of "Lift consistency" that compare the envelope with the payload `ce`.
    A row with a member that lacks its own valid form is skipped (PROTOCOL.md §9)."""
    bad = {name for name in ("source", "type", "subject", "time", "datacontenttype")
           if name in ce and ce_attribute_problem(ce, name, required=False, stored=True)}
    subject_ok = "subject" not in event or (nonempty_str(event["subject"]) and not has_control(event["subject"]))
    if subject_ok and "subject" not in bad and event.get("subject") != ce.get("subject"):
        errs.append(_coded("lift_inconsistent",
                    f"lift inconsistent: subject={event.get('subject')!r} must equal the payload's "
                    f"subject={ce.get('subject')!r} (or both are absent)"))
    if isinstance(ctx.get("external_type"), str) and "type" in ce and "type" not in bad \
            and ctx["external_type"] != ce["type"]:
        errs.append(_coded("lift_inconsistent",
                    f"lift inconsistent: context.external_type={ctx.get('external_type')!r} must equal "
                    f"the payload's type={ce.get('type')!r}"))
    if "datacontenttype" in bad:
        pass  # neither the presence nor the value of the context member can be judged
    elif "datacontenttype" in ce and "data_content_type" not in ctx:
        errs.append(_coded("missing_bridge_context_field",
                    "context is missing bridge field 'data_content_type': the payload carries "
                    "datacontenttype (TRZ-FAM-165)"))
    elif isinstance(ctx.get("data_content_type"), str) \
            and ctx["data_content_type"] != ce.get("datacontenttype"):
        errs.append(_coded("lift_inconsistent",
                    f"lift inconsistent: context.data_content_type={ctx.get('data_content_type')!r} must "
                    f"equal the payload's datacontenttype={ce.get('datacontenttype')!r} and is present "
                    "iff it is"))
    want_time_source = "source" if "time" in ce else "bridge"
    if "time" not in bad and _in(ctx.get("time_source"), TIME_SOURCES) and ctx["time_source"] != want_time_source:
        errs.append(_coded("lift_inconsistent",
                    f"lift inconsistent: context.time_source={ctx.get('time_source')!r} must be "
                    f"{want_time_source!r} (the payload {'carries' if 'time' in ce else 'has no'} `time`)"))
    # The envelope's own rule already requires an RFC 3339 UTC time with `Z`.
    source_time = parse_rfc3339(ce["time"]) if "time" in ce and "time" not in bad else None
    rendered = event.get("producer_time")
    lifted = parse_rfc3339(rendered) if is_utc_time(rendered) else None
    if source_time is not None and lifted is not None:
        if lifted[:2] != source_time[:2]:
            errs.append(_coded("lift_inconsistent",
                        f"lift inconsistent: producer_time={rendered!r} must be the "
                        f"payload's time={ce.get('time')!r} as the same instant in UTC"))
        elif lifted[2] != source_time[2]:
            errs.append(_coded("lift_inconsistent",
                        f"lift inconsistent: producer_time={rendered!r} must keep the "
                        f"{source_time[2]} fractional digit(s) of the payload's time={ce.get('time')!r}"))
    obo = event.get("on_behalf_of")
    if isinstance(obo, dict) and (is_ulid(obo.get("id")) or is_abs_uri(obo.get("id"))) \
            and "source" in ce and "source" not in bad and obo["id"] != ce["source"]:
        errs.append(_coded("lift_inconsistent",
                    f"lift inconsistent: on_behalf_of.id={obo.get('id')!r} must equal the payload's "
                    f"source={ce.get('source')!r} (v1 has no on_behalf_of template)"))


def check_key_record(record, where: str, errs: list[str]) -> None:
    """A `KeyRecord` wherever one travels in the envelope (§17.2.4): the closed
    `{alg, key_id, public_key}` shape, a supported `alg`, the algorithm's key
    profile, and the CONTENT-DERIVED `key_id` — so a key can never carry an id
    its bearer chose."""
    for code, message in KP.key_problems(record):
        errs.append(f"{where}: {message} ({code})")


def artifact_signature_problems(payload: dict, where: str, authority_key) -> list[str]:
    """A **portable artifact**'s inner signature: the domain authority key's
    signature over the JCS form of the payload's other members. It travels with
    the payload, so the object a log holds and the object a challenge carries are
    the same bytes and verify identically (§17.2.1, §17.2.3). Verified here only
    when the fixture supplies the `authority_key`; the shape is always checked."""
    if "sig" not in payload:
        # `sig` is a member of both closed forms of the event (TRZ-FAM-117, TRZ-FAM-120).
        code = "attestation_form_invalid" if where.startswith("authority.attestation") else None
        return [_coded(code, f"{where} carries no inner `sig`: the artifact is portable, so the "
                             "authority's signature over its other members travels with it (§17.2.3)")]
    problems = sig_container_problems(payload["sig"], f"{where}.sig")
    if problems or authority_key is None:
        return problems
    covered = {name: value for name, value in payload.items() if name != "sig"}
    for code, message in KP.signature_problems(authority_key, payload["sig"], jcs(covered)):
        problems.append(f"{where}: the inner signature does not verify against the domain "
                        f"authority key ({code}: {message})")
    return problems


def root_rotation_problems(payload: dict, authority_key) -> list[str]:
    """The content of the root-rotation form of `identity.revision` (§17.2.3): the
    ONE revision that carries `grace_until` and an inner `sig`, so the payload can
    be lifted verbatim into a challenge's `root_chain`. The form itself is the
    business of `identity_revision_form_problems`."""
    if not {"grace_until", "sig", "new_key"} <= payload.keys():
        return []
    problems = []
    if not (isinstance(payload["grace_until"], str)
            and RFC3339_RE.fullmatch(payload["grace_until"])):
        problems.append("identity.revision root rotation grace_until must be an RFC 3339 UTC "
                        "time: it is the deadline after which the old anchor is invalid")
    problems.extend(artifact_signature_problems(payload, "identity.revision root-rotation "
                                                "payload", authority_key))
    return problems


def sig_container_problems(container, where: str) -> list[str]:
    """The `{alg, key_id, value}` signature container (§4.3, §4.7). `key_id` is
    the **content-derived** `key_id` of the signing `KeyRecord` (§17.2.4) — a
    SHA-256 digest as unpadded base64url — so an envelope names its key the same
    way a pin store, a token issuer and an enrollment transcript do. The `value`
    is checked against the algorithm's profile where the key is known
    (`tools/signature_vectors.py`); here it is only required to be present."""
    if not (isinstance(container, dict) and isinstance(container.get("alg"), str)
            and container.get("alg") and isinstance(container.get("value"), str)
            and container.get("value")):
        return [f"{where} must be an object with non-empty alg and value"]
    key_id = container.get("key_id")
    raw = KP.b64u_decode(key_id) if isinstance(key_id, str) else None
    if raw is None or len(raw) != 32:
        return [f"{where}.key_id={key_id!r} must be the content-derived key_id of the signing "
                "KeyRecord — base64url(SHA-256(JCS({alg, public_key}))) without padding, 32 "
                "bytes (§4.3, §17.2.4); a per-principal label such as '<actor_id>#k<epoch>' names "
                "no key"]
    return []


def delegation_problems(grants, where: str) -> list[str]:
    """A delegation grant is a **SET** drawn from `{human, service, device}`: an
    agent is never a delegate (§4.3), a repeated kind is malformed, and an EMPTY
    array is meaningful — on `principal.grants` it removes every grant. The set
    originates from the authority alone: a token, an `enrollment.decision`, or a
    `principal.grants` (§17.2.1, §17.2.3)."""
    if not (isinstance(grants, list) and all(_in(k, DELEGATE_KINDS) for k in grants)):
        return [f"{where} must be an array drawn from {sorted(DELEGATE_KINDS)} (an agent is "
                "never a delegate, §4.3); it originates from the authority alone — a token, "
                "an enrollment.decision, or principal.grants"]
    if len(set(grants)) != len(grants):
        return [f"{where} must be an array without a repeated kind: the grant is a SET, so "
                "a repeat has no meaning and no canonical form"]
    return []


def host_proposal_problems(host, where: str) -> list[str]:
    """A host proposal is `{id: <ULID>}` (a registered host) or `{new: <name>}`
    (one the authority would create) — exactly one of them (§17.2.1). A
    connection never binds a host by its own declaration, so the proposal is
    only ever an input to a token claim or an authority decision."""
    if not isinstance(host, dict) or host.keys() not in ({"id"}, {"new"}):
        return [f"{where} must be exactly {{id: <ULID>}} or {{new: <name>}}"]
    if "id" in host and not is_ulid(host["id"]):
        return [f"{where}.id must be a ULID"]
    if "new" in host and not nonempty_str(host["new"]):
        return [f"{where}.new must be a non-empty host name"]
    return []


def validate_authority_event(etype: str, payload: dict, errs: list[str],
                             authority_key=None) -> None:
    """The authority family's PAYLOAD rules (§5, §17.2.1, §17.2.3). Who may
    publish the event — Phase A against the actor's own pin, then the authority
    over the subject — is decided separately in `authority_event_problems`."""
    if "enrollment_id" in payload and not is_ulid(payload["enrollment_id"]):
        errs.append(f"{etype} payload enrollment_id must be a ULID")
    if "host_id" in payload and not is_ulid(payload["host_id"]):
        errs.append(f"{etype} payload host_id must be a ULID")
    if "actor_id" in payload and not is_ulid(payload["actor_id"]):
        errs.append(f"{etype} payload actor_id must be a ULID")
    if "delegation" in payload:
        problems = delegation_problems(payload["delegation"], f"{etype} payload delegation")
        code = "delegation_kind_invalid" if isinstance(payload["delegation"], list) else None
        errs.extend(_coded(code, p) for p in problems)
    if etype == "enrollment.decision" and payload.get("decision") == "reject" \
            and "host_id" in payload:
        errs.append("an enrollment.decision that rejects carries no host_id: there is no "
                    "binding to select or override (event-schemas.md, Authority family)")
    if etype == "enrollment.pending":
        for member in ("requested_at", "expires_at"):
            if member in payload and not (isinstance(payload[member], str)
                                          and RFC3339_RE.fullmatch(payload[member])):
                errs.append(f"enrollment.pending {member} must be an RFC 3339 UTC time")
        if "key" in payload:
            check_key_record(payload["key"], "enrollment.pending key", errs)
        if "host" in payload:
            errs.extend(host_proposal_problems(payload["host"], "enrollment.pending host"))
    if etype == "authority.attestation":
        # The payload IS the portable attestation artifact (§17.2.1, §17.2.3):
        # the inner `sig` by the domain authority key over the JCS form of the
        # other members travels WITH it, so a challenge carries the payload
        # verbatim and it verifies unchanged in both places.
        errs.extend(artifact_signature_problems(payload, "authority.attestation payload",
                                                authority_key))
        # Exactly one operation, like identity.revision: an attestation of a
        # delegated broker key, or its revocation.
        attesting = {"broker_key", "domain", "not_before", "valid_until"}
        if "broker_id" not in payload:
            errs.append(_coded("attestation_form_invalid",
                        "authority.attestation requires 'broker_id' in both forms"))
        if payload.get("revoked") is True:
            for member in sorted(attesting & payload.keys()):
                errs.append(_coded("attestation_form_invalid",
                            f"authority.attestation revocation form carries {member!r}: the "
                            "revocation is exactly {broker_id, revoked: true}"))
        elif "revoked" in payload:
            errs.append(_coded("attestation_form_invalid",
                        "authority.attestation revoked, when present, is true (the revocation "
                        "form); an attestation states its validity window instead"))
        else:
            for member in sorted(attesting - payload.keys()):
                errs.append(_coded("attestation_form_invalid",
                            f"authority.attestation requires {member!r} (or the "
                            "{broker_id, revoked: true} revocation form)"))
            if "broker_key" in payload:
                check_key_record(payload["broker_key"], "authority.attestation broker_key", errs)
                if isinstance(payload["broker_key"], dict) \
                        and not _in(payload["broker_key"].get("alg"), KP.AUTHORITY_ALGS):
                    errs.append("authority.attestation broker_key must be ed25519: a "
                                "bootstrap client verifies a challenge before any algorithm "
                                "negotiation (§17.2.1)")
            window = []
            for member in ("not_before", "valid_until"):
                value = payload.get(member)
                parsed = parse_rfc3339(value) if isinstance(value, str) else None
                if member in payload and (parsed is None or not RFC3339_RE.fullmatch(value)):
                    errs.append(f"authority.attestation {member} must be an RFC 3339 UTC time")
                window.append(parsed)
            if all(window) and window[0][0] >= window[1][0]:
                errs.append("authority.attestation not_before must precede valid_until")
        if "broker_id" in payload and not is_ulid(payload["broker_id"]):
            errs.append("authority.attestation payload broker_id must be a ULID")


IR_ROTATION_FORM = {"actor_id", "key_epoch", "authority", "new_key"}
IR_REVOCATION_FORM = {"actor_id", "key_epoch", "authority", "revoked", "retire"}
IR_ROOT_ROTATION_FORM = IR_ROTATION_FORM | {"grace_until", "sig"}


def identity_revision_form_problems(payload: dict, authority_actor_id) -> list[str]:
    """The three CLOSED key sets of `identity.revision` (TRZ-FAM-083..088, §17.2,
    §19), compared EXACTLY. It returns at most one problem, because the
    rules overlap: the root-only members first (`root_rotation_form_invalid`),
    then `retire` (`revocation_form_invalid`, `retire_not_authorized`), then the
    key set (`identity_revision_form_invalid`). The root-rotation form is admitted
    only when the subject IS the domain authority principal the fixture declares
    (`authority_actor_id`). A comparison with a malformed `actor_id` or
    `authority` is skipped: the rule of that member reports it (§9)."""
    keys, subject, authority = set(payload), payload.get("actor_id"), payload.get("authority")
    revoked, rotated = payload.get("revoked") is True, "new_key" in payload
    root_members = keys & {"grace_until", "sig"}
    is_root = authority_actor_id is not None and subject == authority_actor_id
    if root_members and root_members != {"grace_until", "sig"}:
        return [_coded("root_rotation_form_invalid",
                f"identity.revision carries {sorted(root_members)}: the root rotation form "
                "carries BOTH `grace_until` and an inner `sig`, and any other revision carries "
                "neither (`root_rotation_form_invalid`, §17.2.3)")]
    if root_members and (not rotated or "authority" not in payload or authority == "enrollment"):
        return [_coded("root_rotation_form_invalid",
                "identity.revision root rotation is signed by the CURRENT root over the "
                "authority principal itself: `authority: self` with a `new_key` "
                "(`root_rotation_form_invalid`, §17.2.3)")]
    if root_members and not is_root and ("actor_id" not in payload or is_ulid(subject)):
        return [_coded("root_rotation_form_invalid",
                "identity.revision root rotation form on a subject that is not the "
                "domain authority principal (`root_rotation_form_invalid`, §17.2.3)")]
    if is_root and rotated and not revoked and not root_members:
        return [_coded("root_rotation_form_invalid",
                "identity.revision root rotation must be the portable artifact carrying "
                "BOTH `grace_until` and an inner `sig` (`root_rotation_form_invalid`, §17.2.3)")]
    if revoked == rotated:
        return [_coded("identity_revision_form_invalid",
                "identity.revision must carry exactly one of new_key or revoked:true "
                "(`identity_revision_form_invalid`)")]
    # A revocation carries `retire: boolean` — required, so no consumer can read a
    # retirement as a plain revocation by ignoring a member — and a rotation never
    # carries it. `retire: true` is an authority-only operation.
    if revoked and not isinstance(payload.get("retire"), bool):
        return [_coded("revocation_form_invalid",
                "identity.revision revocation form must carry retire: boolean "
                "(revocation_form_invalid)")]
    if rotated and "retire" in payload:
        return [_coded("revocation_form_invalid",
                "identity.revision rotation form must not carry retire "
                "(revocation_form_invalid)")]
    if revoked and payload["retire"] and authority == "self":
        return [_coded("retire_not_authorized",
                "identity.revision retire: true is valid only with "
                "authority: enrollment (retire_not_authorized)")]
    expected = IR_REVOCATION_FORM if revoked else IR_ROOT_ROTATION_FORM if root_members else IR_ROTATION_FORM
    if keys != expected:
        extra, missing = sorted(keys - expected), sorted(expected - keys)
        return [_coded("identity_revision_form_invalid",
                f"identity.revision {'revocation' if revoked else 'root rotation' if root_members else 'rotation'} "
                f"form is a closed key set {sorted(expected)}: extra {extra}, missing {missing} "
                "(`identity_revision_form_invalid`, §17.2, §19)")]
    return []


def validate_event(event: dict,
                   authority_key=None, authority_actor_id=None) -> list[str]:
    """Validate an event-shaped fixture input against the wire grammar (§4.3),
    the identity grammar (§3.1), the routing matrix (§6.1), and the per-type
    schema (event-schemas.md). Returns a list of error strings.

    `authority_key`, when a fixture supplies one, is the domain authority
    `KeyRecord` the INNER signature of a portable artifact — an
    `authority.attestation` payload or a root-rotation `identity.revision`
    payload — is verified against (§17.2.1, §17.2.3)."""
    errs: list[str] = []

    # The closed JSON domain (§4.2, §15.3 rule 0) covers the WHOLE document —
    # envelope, payload, attachment, ext — not only an `external.*` payload: it
    # is what makes `core_digest`, every signature, and the CloudEvents
    # projection of a native event identical across implementations.
    for problem in json_domain_problems(event):
        errs.append(_coded("json_domain_violation",
                    f"JSON domain: {problem}"))

    # Retired core names are rejected outright (never preserved as unknown).
    for k in sorted(RETIRED_FIELDS):
        if k in event:
            errs.append(_coded("retired_field",
                        f"retired field {k!r} at the top level (now {RETIRED_FIELDS[k]}) is rejected"))

    # Common envelope required fields.
    for k in COMMON_REQUIRED:
        if k not in event:
            errs.append(f"missing required envelope field {k!r}")

    # Value types and ranges (§4.3).
    if event.get("schema") != "trenza.event":
        errs.append(f"schema={event.get('schema')!r} must be 'trenza.event'")
    if "schema_major" in event and not (is_int(event["schema_major"]) and event["schema_major"] >= 1):
        errs.append("schema_major must be an integer >= 1")
    if "schema_minor" in event and not (is_int(event["schema_minor"]) and event["schema_minor"] >= 0):
        errs.append("schema_minor must be an integer >= 0")
    if "stream_epoch" in event and not (is_int(event["stream_epoch"]) and event["stream_epoch"] >= 1):
        errs.append("stream_epoch must be an integer >= 1")
    if "producer_seq" in event and not (is_int(event["producer_seq"]) and event["producer_seq"] >= 1):
        errs.append("producer_seq must be an integer >= 1")
    if "content_type" in event and not isinstance(event["content_type"], str):
        errs.append("content_type must be a string")
    elif "content_type" in event and not is_media_type(event["content_type"]):
        # §4.3 / event-schemas rule 11: the SAME scanner that admits a
        # CloudEvents `datacontenttype`, so a stored native event can always be
        # projected to CloudEvents (§15.3 egress).
        errs.append(_coded("content_type_invalid",
                    f"content_type={event['content_type']!r} is not in the RFC 7231 §3.1.1.1 media-type "
                    "grammar (type/subtype with token or quoted-string parameters)"))
    if "producer_time" in event and not is_utc_time(event["producer_time"]):
        # Z-suffixed AND a real date-time: the same grammar the projection's
        # `time` is held to (no leap second, UTC year 0001-9999), so an accepted
        # event never projects to a CloudEvent the profile would reject.
        errs.append(f"producer_time={event.get('producer_time')!r} is not an RFC 3339 UTC time")
    # Optional envelope fields with a constrained shape (§4.3).
    if "subject" in event and not nonempty_str(event["subject"]):
        errs.append(f"subject={event.get('subject')!r} must be a non-empty string "
                    "(what the event is about, §4.3)")
    elif has_control(event.get("subject")):
        # `subject` and `type` are projected VERBATIM to CloudEvents (§15.3), and
        # a CloudEvents context attribute carries no control character — so an
        # accepted native event always projects to a valid CloudEvent.
        errs.append(_coded("envelope_control_character",
                    f"subject={event.get('subject')!r} carries a control character (U+0000-U+001F or "
                    "U+007F); it is projected verbatim to CloudEvents, which forbids one"))
    if "priority" in event and not (is_int(event["priority"]) and 0 <= event["priority"] <= 9):
        errs.append("priority must be an integer 0..9")
    if "content_encoding" in event and not _in(event["content_encoding"], {"identity", "gzip", "zstd"}):
        errs.append(f"content_encoding={event.get('content_encoding')!r} not in identity|gzip|zstd")
    if "retention_class" in event and not _in(event["retention_class"], RETENTION_CLASSES):
        errs.append(f"retention_class={event.get('retention_class')!r} is not a valid class")
    for tf in ("expiry", "broker_time"):
        if tf in event and not (isinstance(event[tf], str) and RFC3339_RE.fullmatch(event[tf])
                                and parse_rfc3339(event[tf]) is not None):
            errs.append(f"{tf}={event.get(tf)!r} is not an RFC 3339 UTC time")
    # The broker-appended core digest, when present, names its algorithm (§4.3).
    if "core_digest" in event and not (isinstance(event["core_digest"], str)
                                       and CORE_DIGEST_RE.fullmatch(event["core_digest"])):
        errs.append(f"core_digest={event.get('core_digest')!r} must be 'sha256:<64 lowercase hex>'")
    # A higher schema_major than this v1 consumer implements is rejected (§19).
    if is_int(event.get("schema_major")) and event["schema_major"] > 1:
        errs.append("unsupported schema_major > 1 (a v1 consumer rejects it)")
    # Attachment shape, when present (§11.2).
    att = event.get("attachment")
    external = _in(event.get("type"), EXTERNAL_TYPES)
    if "attachment" in event and not external:  # present means an object; an explicit null is malformed
        dig = att.get("digest") if isinstance(att, dict) else None
        if not (isinstance(att, dict) and isinstance(dig, dict) and dig.get("alg") and dig.get("value")
                and is_int(att.get("byte_length")) and isinstance(att.get("media_type"), str)):
            errs.append("attachment must have digest{alg,value}, integer byte_length, and media_type")

    # An external.* event must not carry these members, so only that rule applies (§9).
    errs.extend(envelope_member_shape_problems(
        {k: v for k, v in event.items() if k != "ext" and k not in EXTERNAL_FORBIDDEN_CORRELATION}
        if external else event))
    # Identity grammar (§3.1): every identity field is ULID-only.
    for f in ULID_ONLY_FIELDS:
        v = event.get(f)
        if v is not None and not is_ulid(v):
            errs.append(f"identity field {f}={v!r} must be a ULID")
    for f in UUID_OK_FIELDS:  # empty — see the constant
        v = event.get(f)
        if v is not None and not (is_ulid(v) or is_uuid7(v)):
            errs.append(f"identity field {f}={v!r} is not a valid ULID/UUIDv7")

    # The three axes: principal, context, delegation; then routing.
    validate_actor(event, errs)
    validate_context(event, errs)
    validate_on_behalf_of(event, errs)
    validate_routing(event, errs)

    # Payload / content_type coherence (§4.3, §11): JSON media carries a JSON
    # value, text/* a string, any other media a base64url string.
    # An invalid media type has no class, so only its own rule applies (§9).
    # A type with one permitted media type refuses another one by its own rule.
    fixed = {EXTERNAL_FACT_TYPE: EXTERNAL_CONTENT_TYPE, EXTERNAL_INTENT_TYPE: EXTERNAL_CONTENT_TYPE,
             SUCCESSION_TYPE: CARRIER_CONTENT_TYPE}
    required_media = fixed.get(event["type"]) if isinstance(event.get("type"), str) else None
    if "payload" in event and is_media_type(event.get("content_type")) \
            and required_media in (None, event["content_type"]):
        cls, payload = media_class(event["content_type"]), event["payload"]
        if cls == "text" and not isinstance(payload, str):
            errs.append(_coded("payload_content_type_incoherent",
                        f"payload/content_type incoherent: {event['content_type']!r} requires a string payload"))
        elif cls == "binary" and not is_canonical_b64url(payload):
            errs.append(_coded("payload_content_type_incoherent",
                        f"payload/content_type incoherent: {event['content_type']!r} requires an inline "
                        "CANONICAL base64url string payload (unpadded, length never ≡ 1 mod 4, zero pad "
                        "bits — it re-encodes to itself, §11.3)"))

    etype = event.get("type")
    # `type` is a string (a non-string type is malformed, not a minor extension).
    if "type" in event and not isinstance(etype, str):
        errs.append(f"type={etype!r} must be a string")
        return errs
    if has_control(etype):
        errs.append(_coded("envelope_control_character",
                    f"type={etype!r} carries a control character (U+0000-U+001F or U+007F); it is "
                    "projected verbatim to CloudEvents as io.trenza.<type>, which forbids one"))
    seq = event.get("producer_seq")
    # Every epoch is opened by its `stream.start` at producer_seq = 1; data
    # starts at 2 (§10.2). This holds for every other type, known or not.
    if is_int(seq) and seq >= 1 and isinstance(etype, str) and not has_control(etype) \
            and etype not in RETIRED_TYPES:
        if etype == "stream.start" and seq != 1:
            errs.append(f"stream.start opens its epoch at producer_seq = 1, got {seq}")
        elif etype != "stream.start" and seq == 1:
            errs.append(f"type {etype!r} at producer_seq = 1: seq 1 is the epoch's stream.start, "
                        "data starts at producer_seq = 2")

    if _in(etype, RETIRED_TYPES):
        errs.append(_coded("retired_type",
                    f"type {etype!r} is a retired type (renamed {RETIRED_TYPES[etype]!r})"))
        return errs
    if isinstance(etype, str) and ":" in etype:
        # An application type is valid only in a standalone event (TRZ-FAM-180):
        # the exchange layer refuses it for every kind.
        errs.append(_coded("type_not_allowed_for_kind",
                    f"type {etype!r} is an application type, which no full event carries "
                    "(type_not_allowed_for_kind, TRZ-FAM-180)"))
        return errs
    if not _in(etype, V1_TYPES):
        # An unknown type at schema_major 1 is a minor extension: preserved and
        # forwarded, not rejected (§4.2, §19). Only the common envelope is
        # validated; no type-specific checks apply. The type-independent
        # envelope rules still hold: never both bodies (TRZ-ENV-009,
        # TRZ-FAM-005) and a well-shaped signature container.
        if "payload" in event and "attachment" in event:
            errs.append(f"type {etype!r} must not carry both payload and attachment")
        for field in ("sig", "broker_sig"):
            if field in event:  # an explicit null is no signature container either
                errs.extend(sig_container_problems(event[field], field))
        return errs

    # Allowed types per kind (§5): evaluated against the (enrolled) actor.kind.
    kind = actor_kind(event)
    allowed_kinds = TYPE_KINDS.get(etype)
    if allowed_kinds and kind is not None and kind not in allowed_kinds:
        errs.append(_coded("type_not_allowed_for_kind",
                    f"type {etype!r} is not allowed for actor.kind={kind!r} "
                    f"(allowed kinds: {'|'.join(sorted(allowed_kinds))})"))
    # Direct submission of a key.succession is judged by the catalog of the
    # event's own schema_minor (TRZ-FAM-250): below minor 3 the type is outside
    # the allowed-types-per-kind table (type_not_allowed_for_kind,
    # TRZ-FAM-012); from minor 3 the broker checks its payload schema.
    if etype == SUCCESSION_TYPE:
        minor = event.get("schema_minor", 0)
        if is_int(minor) and minor < CATALOG_ADDED[etype]:
            errs.append(_coded("type_not_allowed_for_kind",
                        f"type {etype!r} is not allowed for actor.kind={kind!r} at "
                        f"schema_minor {minor}: the allowed-types-per-kind table of that "
                        f"minor has no row for it (type_not_allowed_for_kind, TRZ-FAM-250)"))
        else:
            bad_type = "content_type" in event and not is_media_type(event["content_type"])
            errs.extend(f"{message} ({rid})" for rid, message in key_succession_problems(event)
                        if not (bad_type and rid == "TRZ-FAM-242"))  # reported above, once (§9)

    # Body cardinality: exactly one of payload/attachment (never both), unless the
    # type permits an empty body.
    has_payload, has_attachment = ("payload" in event), ("attachment" in event)
    # A carrier's payload rule replaces this body rule (TRZ-FAM-214): its one
    # refusal is carrier_payload_invalid, reported by carrier_refusal below.
    if has_payload and has_attachment and etype != CARRIER_TYPE and not external:
        errs.append(f"type {etype!r} must not carry both payload and attachment")
    if etype not in EMPTY_BODY_OK and etype != CARRIER_TYPE and not (has_payload or has_attachment):
        errs.append(f"type {etype!r} requires a payload or attachment")

    # Signature shape when a `sig` is present or required. The always-signed
    # control events reject a missing `sig` in Phase A (nothing advances, §9).
    spec_sig = TYPE_REQUIRED[etype].get("require_sig")
    for field in ("sig", "broker_sig"):
        if field in event:
            errs.extend(sig_container_problems(event[field], field))
    if spec_sig and "sig" not in event:
        errs.append(f"type {etype!r} is an always-signed control event and requires a producer "
                    "signature `sig` (§4.7, §17.2)")

    spec = TYPE_REQUIRED[etype]
    for k in spec.get("envelope_keys", []):
        if k not in event:
            errs.append(f"type {etype!r} requires envelope field {k!r}")
    payload = event.get("payload")
    # The closed forms of these two types have a code of their own for an absent member.
    has_forms = etype in {"identity.revision", "authority.attestation"} and isinstance(payload, dict)
    for k in spec.get("payload_keys", []):
        if not has_forms and not (isinstance(payload, dict) and k in payload):
            errs.append(f"type {etype!r} requires payload field {k!r}")
    one_of = spec.get("payload_one_of")
    if one_of and not (isinstance(payload, dict) and any(k in payload for k in one_of)):
        errs.append(f"type {etype!r} requires one of payload {one_of}")
    for k, allowed in spec.get("enums", {}).items():
        if isinstance(payload, dict) and k in payload and not _in(payload[k], allowed):
            problem = f"type {etype!r} payload {k}={payload[k]!r} not in {sorted(allowed)}"
            errs.append(_coded("presence_invalid_state", problem)
                        if (etype, k) == ("presence", "state") else problem)
    errs.extend(format_payload_shape_problems(etype, payload))

    # stream.start: the payload carries ONLY the store label and the protocol
    # capabilities — host, harness, epoch and start time live in the envelope
    # (context, stream_epoch, producer_time) and must not be duplicated (§3, §5).
    if etype == "stream.start" and isinstance(payload, dict):
        for k in sorted(set(payload) - STREAM_START_PAYLOAD_KEYS):
            if k in STREAM_START_ENVELOPE_DUPLICATES:
                errs.append(_coded("stream_start_duplicate_envelope_field",
                            f"stream.start payload field {k!r} duplicates the envelope "
                            "(context / stream_epoch / producer_time are the single authoritative locations)"))
            else:
                errs.append(f"stream.start payload field {k!r} is not part of the closed stream.start "
                            "payload {store_label, protocol_capabilities}; the broker never trusts an "
                            "extra client-declared field such as last_seq (§3.3, §10.2)")
        label = payload.get("store_label")
        if "store_label" in payload and not (isinstance(label, str) and STORE_LABEL_RE.fullmatch(label)):
            why = ("looks like a filesystem path" if isinstance(label, str) and ("/" in label or "\\" in label)
                   else "is not an opaque token")
            errs.append(_coded("store_label_invalid",
                        f"stream.start store_label={label!r} {why}; store_label must match "
                        "[A-Za-z0-9._~-]{1,64} (never a path)"))
    if etype in {"stream.start", "stream.meta"} and isinstance(payload, dict):
        caps = payload.get("protocol_capabilities")
        if "protocol_capabilities" in payload and not (isinstance(caps, list)
                                                       and all(isinstance(c, str) for c in caps)):
            errs.append(f"{etype} protocol_capabilities must be an array of strings")
    # stream.meta: the static-metadata subset being revised — a closed key set,
    # at least one key.
    if etype == "stream.meta":
        if not isinstance(payload, dict):
            errs.append("stream.meta payload must be an object")
        else:
            for k in sorted(set(payload) - STREAM_META_KEYS):
                errs.append(f"stream.meta payload key {k!r} is not revisable metadata "
                            f"(allowed: {'|'.join(sorted(STREAM_META_KEYS))})")
            if not (set(payload) & STREAM_META_KEYS):
                errs.append(f"stream.meta payload must revise at least one of "
                            f"{'|'.join(sorted(STREAM_META_KEYS))}")
            if "account_alias" in payload and not isinstance(payload["account_alias"], str):
                errs.append("stream.meta account_alias must be a string")
    # stream.end: the payload MUST be a JSON object (possibly empty) — never an
    # attachment or a non-object body (event-schemas.md). `retire` is a boolean;
    # an authority-driven retirement names the stream by ULID.
    if etype == "stream.end":
        if not isinstance(payload, dict):
            errs.append("stream.end payload must be a JSON object (possibly empty); "
                        "a non-object body or an attachment-only stream.end is rejected")
        else:
            if "retire" in payload and not isinstance(payload["retire"], bool):
                errs.append("stream.end retire must be a boolean")
            if "stream_id" in payload and not is_ulid(payload["stream_id"]):
                errs.append("stream.end payload stream_id must be a ULID")
            if "reason" in payload and not isinstance(payload["reason"], str):
                errs.append("stream.end reason must be a string")
    # group.membership: an opaque group token and a ULID member.
    if etype == "group.membership" and isinstance(payload, dict):
        if "group" in payload and not nonempty_str(payload["group"]):
            errs.append("group.membership group must be a non-empty token")
        if "actor_id" in payload and not is_ulid(payload["actor_id"]):
            errs.append("group.membership actor_id must be a ULID")

    # external.fact / external.intent: the stored CloudEvent payload, the lift
    # consistency of every derived envelope field, and the external-only
    # envelope rules (§15.3).
    if _in(etype, EXTERNAL_TYPES):
        validate_external_event(event, errs)
    # standalone.event: the carrier (event-schemas.md, Standalone family).
    if etype == CARRIER_TYPE:
        errs.extend(carrier_problems(event))

    # identity.revision: exactly one of the closed forms (§17.2, §19).
    if etype == "identity.revision" and isinstance(payload, dict):
        errs.extend(identity_revision_form_problems(payload, authority_actor_id))
        # The revision's subject is a principal: a ULID (actor.id grammar).
        if "actor_id" in payload and not is_ulid(payload["actor_id"]):
            errs.append("identity.revision payload actor_id must be a ULID")
        # A rotation introduces a KeyRecord — one shape everywhere a key travels
        # (§17.2.4) — and `key_epoch` rides on the revision, never on the record.
        if "new_key" in payload:
            check_key_record(payload["new_key"], "identity.revision new_key", errs)
        if "key_epoch" in payload and not (is_int(payload["key_epoch"])
                                           and payload["key_epoch"] >= 1):
            errs.append("identity.revision key_epoch must be an integer >= 1")
        errs.extend(root_rotation_problems(payload, authority_key))
    # The authority family (§5, §17.2.1, §17.2.3): the enrollment control plane.
    if _in(etype, AUTHORITY_TYPES) and isinstance(payload, dict):
        validate_authority_event(etype, payload, errs, authority_key)
    # protocol.revision MAY advertise the domain's supported signature algorithms
    # (§17.2.4, §19): the negotiation input enrollment refuses a key against.
    if etype == "protocol.revision" and isinstance(payload, dict) and "supported_algs" in payload:
        algs = payload["supported_algs"]
        if not (isinstance(algs, list) and algs and all(_in(a, KP.ALGS) for a in algs)):
            errs.append(f"protocol.revision supported_algs must be a non-empty array drawn "
                        f"from {sorted(KP.ALGS)}")
        elif KP.ED25519 not in algs:
            errs.append("protocol.revision supported_algs must include 'ed25519': it is "
                        "mandatory-to-implement and required for broker and authority keys "
                        "(§17.2.1, §17.2.4)")
    # ack correlation: the acknowledged id must be a valid ULID.
    if etype == "ack" and isinstance(payload, dict) and "acked_event_id" in payload:
        if not is_ulid(payload["acked_event_id"]):
            errs.append("ack.acked_event_id must be a ULID")
    # The typed recipient (event-schemas.md; PROTOCOL.md §6.2, §19).
    if etype == "ack" and isinstance(payload, dict) and "recipient" in payload:
        errs.extend(ack_recipient_problems(payload["recipient"], payload.get("state"),
                                           event.get("schema_minor")))
    # progress fraction, when present, is a number in [0,1].
    if etype == "progress" and isinstance(payload, dict) and "fraction" in payload:
        fr = payload["fraction"]
        if isinstance(fr, bool) or not isinstance(fr, (int, float)) or not (0 <= fr <= 1):
            errs.append("progress.fraction must be a number in [0,1]")
    return errs

# The allowed outcome vocabulary. A fixture MUST declare exactly one.
EXPECTED_VOCAB = {
    "accept",             # a valid input the implementation must accept
    "reject",             # an invalid input the implementation must reject
    "dedup-noop",         # a duplicate/replay that must be accepted without effect
    "quarantine",         # beyond the replay horizon: neither dropped nor replayed
    "transition-valid",   # a valid state-machine transition sequence
    "transition-invalid", # an illegal transition the implementation must refuse
    "drop-loop",          # a federation loop the implementation must drop
    "gap-detected",       # a non-contiguous cursor/replication gap surfaced explicitly
    "retry-later",        # a transient bridge refusal (outbox_full backpressure, the
                          # only one in v1): the source retries; nothing was committed
    "conflict-detected",  # a conflict a standalone reader reports (TRZ-ENV-057): two
                          # signed cores at one position or under one event_id, or two
                          # authors in one stream
}

# The required conformance categories (PROTOCOL.md §21, conformance.md).
# Every one MUST be covered by at least one fixture.
REQUIRED_CATEGORIES = {
    "envelope",
    "event-schema",
    "signature",
    "acknowledgement",
    "crash-recovery",
    "deduplication",
    "cursor-gap",
    "broadcast-fanout",
    "federated-replay",
    "stream-identity",
    "bridge",
    "enrollment",
    "search-projection",
    "http-binding",
    "standalone",
}


def _reject_json_constant(token: str):
    """`NaN` / `Infinity` / `-Infinity` are Python extensions, not JSON, and have
    no RFC 8785 serialization; `json.loads` accepts them unless refused here."""
    raise ValueError(f"{token} is not a JSON value")


class _MarkedDict(dict):
    """A parsed JSON object that remembers whether it had a REPEATED member
    name. `json.loads` silently keeps the last one, so the fact has to be
    captured while parsing — rule 0 rejects it (RFC 7493 §2.3)."""
    __slots__ = ("duplicate_name", "duplicate_names")


def _object_pairs(pairs):
    marked = _MarkedDict()
    marked.duplicate_name = None
    marked.duplicate_names = frozenset()
    for key, value in pairs:
        if key in marked:
            marked.duplicate_names |= {key}
        if key in marked and marked.duplicate_name is None:
            marked.duplicate_name = key
        marked[key] = value
    return marked


def loads_json_document(text: str):
    """Parse a JSON document keeping what rule 0 needs: repeated member names
    are marked (see `_MarkedDict`) and the non-JSON constants are refused.
    Numbers are parsed exactly and screened afterwards by
    `json_domain_problems`, because `1e400` parses to `inf` in silence."""
    return json.loads(text, object_pairs_hook=_object_pairs, parse_constant=_reject_json_constant)


def json_domain_problems(value, path: str = "$") -> list[str]:
    r"""Rule 0, the CLOSED JSON domain (§15.3): I-JSON (RFC 7493) narrowed for
    exact canonicalization —

    - no repeated member name in any object;
    - no lone surrogate (U+D800-U+DFFF) in any string, key or value, literal or
      `\uXXXX`-escaped (Python's parser accepts an escaped one, so the check
      runs on the parsed string);
    - every number exactly representable as an IEEE 754 binary64: an integer
      with |n| ≤ 2^53, or a finite float.

    It is what makes rule 6's size and the retry digest
    implementation-independent — RFC 8785 serializes numbers as binary64, so a
    number outside the domain would hash differently everywhere. `data` is
    included: it is opaque, but it is hashed."""
    problems: list[str] = []
    if isinstance(value, str):
        for index, ch in enumerate(value):
            if 0xD800 <= ord(ch) <= 0xDFFF:
                problems.append(f"{path} carries a lone surrogate U+{ord(ch):04X} at index {index}: the "
                                "document is not well-formed Unicode (RFC 7493)")
                break
    elif isinstance(value, bool):
        pass
    elif isinstance(value, int):
        if abs(value) > 2 ** 53:
            problems.append(f"{path}={value} is outside the exactly representable binary64 integer range "
                            "(|n| <= 2^53), so it has no stable canonical form")
    elif isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            problems.append(f"{path}={value!r} is not a finite JSON number (1e400 and friends parse to "
                            "an infinity, which JSON cannot express)")
    elif isinstance(value, dict):
        duplicate = getattr(value, "duplicate_name", None)
        if duplicate is not None:
            problems.append(f"{path} repeats the member name {duplicate!r}: a repeated name has no "
                            "canonical form and a parser silently keeps only one of the values")
        for key in value:
            problems.extend(json_domain_problems(key, f"{path}.<name {key!r}>"))
            problems.extend(json_domain_problems(value[key], f"{path}.{key}"))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            problems.extend(json_domain_problems(item, f"{path}[{index}]"))
    return problems


def load_fixture(path: Path):
    """Parse one fixture, keeping the rule-0 evidence (a repeated member name
    inside a fixture-supplied body is marked, not collapsed silently) and
    refusing the non-JSON numeric constants."""
    return loads_json_document(path.read_text(encoding="utf-8"))


def repeated_name_problems(value, path: str = "$") -> list[str]:
    """A fixture file states each member name of an object one time. Parsers keep
    different values of a repeated name, so two harnesses would read two fixtures.
    A document that repeats a name on purpose is stated as text (`body_text`,
    `input_text`), and a JSON string is not searched."""
    problems = []
    if isinstance(value, dict):
        problems = [f"{path} repeats the member name {name!r}"
                    for name in sorted(getattr(value, "duplicate_names", ()))]
        for key, item in value.items():
            problems.extend(repeated_name_problems(item, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            problems.extend(repeated_name_problems(item, f"{path}[{index}]"))
    return problems


def fixture_files(repo_root: Path) -> list[Path]:
    root = repo_root / "conformance" / "fixtures"
    if not root.is_dir():
        return []
    return sorted(root.rglob("*.json"))


def event_inputs(data: dict) -> list:
    """Every event-shaped input a fixture carries: a single `input` and/or the
    ordered `inputs` sequence a multi-event (pair) scenario declares."""
    found = []
    if event_shaped(data.get("input")):
        found.append(data["input"])
    if isinstance(data.get("inputs"), list):
        found.extend(ev for ev in data["inputs"] if event_shaped(ev))
    return found


# --- The bridge-ingress shape: one HTTP request at a bridge (§15.3) -----------

def content_mode(content_type):
    """`single` (`application/cloudevents+json`), `batch`
    (`application/cloudevents-batch+json`), or None — anything else, a
    binary-mode request included, is `415 unsupported_content_mode` refused
    before the body is parsed.

    Each mode takes **at most one** parameter, `charset=utf-8` (name and value
    case-insensitive, optionally quoted): every bridged event is one UTF-8 JSON
    document, so another charset, a second parameter, or a parameter without a
    value is refused with the same `415` (§15.3, content modes)."""
    if not isinstance(content_type, str) or has_control(content_type):
        # The header is matched as RECEIVED: a control character — a terminal
        # line feed included — is never stripped away into an acceptable value,
        # it is `415` (§15.3, content modes).
        return None
    parts = content_type.split(";")
    mode = {INGRESS_STRUCTURED_CT: "single",
            INGRESS_BATCH_CT: "batch"}.get(parts[0].strip().lower())
    if mode is None or len(parts) > 2:
        return None
    if len(parts) == 2:
        name, eq, value = parts[1].partition("=")
        if not eq:
            return None
        value = value.strip()
        if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
            value = value[1:-1]
        if name.strip().lower() != "charset" or value.lower() != "utf-8":
            return None
    return mode


def resolve_source(src):
    """Normalization of `source`, as `(source, reject_code)` — exactly one is set.

    v1 bridges take an absolute, hierarchical-or-not URI in the closed profile
    and keep it as received. A relative reference is `source_unresolvable`
    (relative-`source` resolution is deferred to v1.x); a reference
    that is not a well-formed URI-reference at all, or an absolute one outside
    the closed profile (a fragment, a malformed authority, a bad `%`-escape), is
    `malformed_cloudevent`.

    The string as received is what the stored payload, the dedup key and
    `on_behalf_of.id` carry; §6.2 normalization exists only to decide
    namespace membership."""
    if not nonempty_str(src):
        return None, "malformed_cloudevent"
    reference = parse_uri_reference(src)
    if reference is None or reference["fragment"] is not None:
        return None, "malformed_cloudevent"
    if reference["scheme"] is not None:
        return (src, None) if is_abs_uri(src) else (None, "malformed_cloudevent")
    return None, "source_unresolvable"


def ingress_candidate(policy: dict, ce: dict):
    """Prevalidate one arriving CloudEvent and derive its admission candidate:
    the §15.3 rules 1-6, then the refusal of a relative `source`, then namespace
    matching, then the
    normalized payload, the policy outcomes (Trenza `type`, `retention_class`,
    `on_behalf_of`, `routing`, the bridge-only context values) and the
    retry-identity digest. Returns `(reject_code, candidate)` — exactly one of
    the two is set."""
    problems = check_cloudevent(ce, stored=False)
    if problems:
        return problems[0][0], None
    # Rule 6, per-policy bounds. The measured size is the member document's JCS
    # serialization: a deterministic, reproducible stand-in for the received
    # bytes (a fixture stores parsed JSON, not the octets on the wire).
    if is_int(policy.get("max_event_bytes")) and len(jcs(ce)) > policy["max_event_bytes"]:
        return "too_large", None
    resolved, code = resolve_source(ce.get("source"))
    if code:
        return code, None
    if not namespace_match(policy.get("namespaces"), resolved):
        # Also the userinfo case: a `source` carrying credentials is rejected
        # outright, never matched against a namespace (§15.3).
        return "source_unauthorized", None
    normalized = normalize_cloudevent(ce, resolved)
    ce_type = normalized.get("type")
    type_map = policy.get("type_map") if isinstance(policy.get("type_map"), dict) else {}
    ev_type = type_map.get(ce_type, EXTERNAL_FACT_TYPE)
    retention = "directive" if ev_type == EXTERNAL_INTENT_TYPE else None
    obo_id = resolved  # v1: on_behalf_of.id is the source as received (templates deferred)
    candidate = {
        "key": (resolved, normalized.get("id")),
        "payload": normalized,
        "type": ev_type,
        "subject": normalized.get("subject"),
        "on_behalf_of": {"kind": policy.get("kind"), "id": obo_id},
        "routing": policy.get("routing"),
        "retention_class": retention,
        "external_type": ce_type,
        "data_content_type": normalized.get("datacontenttype"),
    }
    candidate["identity"] = retry_identity(
        candidate["payload"], candidate["type"], candidate["subject"],
        candidate["on_behalf_of"], candidate["routing"], candidate["retention_class"],
        candidate["external_type"], candidate["data_content_type"])
    candidate["digest"] = admitted_digest(candidate["identity"])
    return None, candidate


def ingress_outcome(policy: dict, prior: dict, authenticated, capacity, request: dict):
    """Deterministically classify one ingress request against the mapping state
    (§15.3): authentication, content mode, whole-batch prevalidation,
    intra-batch equivalence classes, the mapping lookup, and backpressure — in
    that order, because each stage answers before the next can commit anything.

    Returns `{"kind": "error", code, members, batch}` (nothing committed;
    `members` is the per-member `(index, code)` list a batch error names) or
    `{"kind": "ok", batch, members, classes}` where each class carries its
    representative, its member indices, its digest and its status. `problems`
    holds fixture bugs (never protocol outcomes)."""
    problems: list[str] = []
    if authenticated is False:
        return {"kind": "error", "code": "unauthenticated", "members": None, "batch": None}, problems
    mode = content_mode(request.get("content_type"))
    if mode is None:
        return {"kind": "error", "code": "unsupported_content_mode", "members": None, "batch": None}, problems
    batch = mode == "batch"
    # `body_text` is the request document as RECEIVED. It takes precedence over
    # `body` because a parsed fixture value cannot express what rule 0 forbids
    # (a repeated member name is collapsed by any parser, a lone surrogate and
    # `1e400` do not survive a round trip).
    if "body_text" in request:
        if not isinstance(request["body_text"], str):
            problems.append(f"request.body_text={request['body_text']!r} must be the request document "
                            "as a JSON string")
            return {"kind": "unknown"}, problems
        try:
            body = loads_json_document(request["body_text"])
        except (json.JSONDecodeError, ValueError):
            # Not a JSON document at all: the whole request is malformed, and no
            # individual member can be named.
            return {"kind": "error", "code": "malformed_cloudevent", "members": None,
                    "batch": batch}, problems
    else:
        body = request.get("body")
    if batch:
        if not (isinstance(body, list) and all(isinstance(m, dict) for m in body)):
            return {"kind": "error", "code": "malformed_cloudevent", "members": None, "batch": True}, problems
        members = body
    else:
        if not isinstance(body, dict):
            return {"kind": "error", "code": "malformed_cloudevent", "members": None, "batch": False}, problems
        members = [body]
    if batch and is_int(policy.get("max_batch_members")) and len(members) > policy["max_batch_members"]:
        return {"kind": "error", "code": "too_large", "members": None, "batch": True}, problems

    # Whole-batch prevalidation: one invalid member rejects the WHOLE batch with
    # that member's code, nothing committed; the body names every offender.
    offenders: list[tuple[int, str]] = []
    candidates: list[dict] = []
    for i, member in enumerate(members):
        code, cand = ingress_candidate(policy, member)
        if code:
            offenders.append((i, code))
        candidates.append(cand)
    if offenders:
        return {"kind": "error", "code": offenders[0][1], "members": offenders, "batch": batch}, problems

    # Intra-batch equivalence classes, in first-appearance order.
    classes: list[dict] = []
    index_of: dict = {}
    disagreeing: list[tuple[int, str]] = []
    for i, cand in enumerate(candidates):
        key = cand["key"]
        if key not in index_of:
            index_of[key] = len(classes)
            classes.append({"key": key, "rep": i, "members": [i], "digest": cand["digest"], "cand": cand})
        else:
            cls = classes[index_of[key]]
            cls["members"].append(i)
            if cand["digest"] != cls["digest"]:
                disagreeing.append((i, "source_id_conflict"))
    if disagreeing:
        return {"kind": "error", "code": "source_id_conflict", "members": disagreeing, "batch": batch}, problems

    # Classification against the durable mapping, class by class.
    conflicting: list[tuple[int, str]] = []
    for cls in classes:
        row = prior.get(cls["key"])
        if row is None:
            cls["status"] = "admitted"
        elif row.get("admitted_digest") == cls["digest"]:
            cls["status"] = "replayed"
            cls["event_id"] = row.get("event_id")
            cls["queued_at"] = row.get("queued_at")
        else:
            conflicting.extend((i, "source_id_conflict") for i in cls["members"])
    if conflicting:
        return {"kind": "error", "code": "source_id_conflict", "members": conflicting, "batch": batch}, problems

    # Backpressure is evaluated for the WHOLE request over its new classes.
    new_classes = [c for c in classes if c["status"] == "admitted"]
    if is_int(capacity) and capacity < len(new_classes):
        return {"kind": "error", "code": "outbox_full", "members": None, "batch": batch}, problems

    member_results = []
    for cls in classes:
        for i in cls["members"]:
            member_results.append({"index": i, "status": cls["status"] if i == cls["rep"] else "coalesced",
                                   "class": cls})
    member_results.sort(key=lambda r: r["index"])
    return {"kind": "ok", "batch": batch, "members": member_results, "classes": classes}, problems


def check_bridge_policy(policy, errs: list[str]) -> None:
    """The source policy a bridge-ingress fixture declares (§15.3): a named,
    kind-bound set of `source` namespaces with bridge-owned routing."""
    if not isinstance(policy, dict):
        errs.append(f"policy={policy!r} must be an object (the source policy, §15.3)")
        return
    name = policy.get("name")
    if not (isinstance(name, str) and SOURCE_POLICY_RE.fullmatch(name)):
        errs.append(f"policy.name={name!r} must match [A-Za-z0-9._~-]{{1,64}}")
    if not _in(policy.get("kind"), DELEGATE_KINDS):
        errs.append(f"policy.kind={policy.get('kind')!r} not in {'|'.join(sorted(DELEGATE_KINDS))} "
                    "(the delegated on_behalf_of.kind; a bridge never delegates for an agent)")
    namespaces = policy.get("namespaces")
    if not (isinstance(namespaces, list) and namespaces):
        errs.append("policy.namespaces must be a non-empty list of {scheme, authority, path_prefix}")
    else:
        # Each namespace is parsed BY COMPONENT before it is ever matched
        # against, so a malformed policy is a fixture error rather than a
        # source that silently matches nothing (§15.3, one URI profile).
        for i, ns in enumerate(namespaces):
            if not isinstance(ns, dict):
                errs.append(f"policy.namespaces[{i}]={ns!r} must be {{scheme, authority, path_prefix}}")
                continue
            scheme, authority, prefix = ns.get("scheme"), ns.get("authority"), ns.get("path_prefix", "")
            if any(has_control(part) for part in (scheme, authority, prefix)):
                errs.append(f"policy.namespaces[{i}] carries a control character: a namespace is matched "
                            "against a URI a parser may rewrite, so it is screened first")
                continue
            if not (nonempty_str(scheme) and _URI_SCHEME_RE.fullmatch(scheme)):
                errs.append(f"policy.namespaces[{i}].scheme={scheme!r} must be an RFC 3986 scheme")
            if not (nonempty_str(authority) and _authority_ok(authority) and "@" not in authority
                    and "[" not in authority and "]" not in authority):
                errs.append(f"policy.namespaces[{i}].authority={authority!r} must be host[:port] — no "
                            "userinfo, no IP-literal brackets, a decimal port")
            if not (isinstance(prefix, str) and (prefix == "" or prefix.startswith("/"))
                    and "?" not in str(prefix) and "#" not in str(prefix)
                    and _URI_PATH_RE.fullmatch(str(prefix))):
                errs.append(f"policy.namespaces[{i}].path_prefix={prefix!r} must be an absolute path "
                            "with no query or fragment")
    validate_routing({"routing": policy.get("routing")}, errs)
    for deferred in ("base_uri", "on_behalf_of_template"):
        if deferred in policy:
            errs.append(f"policy.{deferred} is deferred to v1.x: a v1 policy resolves no relative "
                        "source and derives no on_behalf_of template")
    type_map = policy.get("type_map")
    if "type_map" in policy:
        if not isinstance(type_map, dict):
            errs.append("policy.type_map must be an object {<CloudEvents type>: external.fact|external.intent}")
        else:
            for k, v in type_map.items():
                if not _in(v, EXTERNAL_TYPES):
                    errs.append(f"policy.type_map[{k!r}]={v!r} must be external.fact or external.intent")
    for bound in ("max_event_bytes", "max_batch_members"):
        if bound in policy and not (is_int(policy[bound]) and policy[bound] >= 1):
            errs.append(f"policy.{bound}={policy[bound]!r} must be an integer >= 1")


def prior_mapping(rows, errs: list[str]) -> dict:
    """The already-admitted mapping rows a fixture starts from:
    `(source, id) -> {event_id, admitted_digest, queued_at}` (§15.3 — the row
    stores the ORIGINAL response evidence, so an exact retry is answered from
    it even after the outbox entry was compacted)."""
    mapping: dict = {}
    if rows is None:
        return mapping
    if not isinstance(rows, list):
        errs.append(f"prior={rows!r} must be a list of mapping rows")
        return mapping
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            errs.append(f"prior[{i}]={row!r} must be an object")
            continue
        if not is_abs_uri(row.get("source")):
            errs.append(f"prior[{i}].source={row.get('source')!r} must be an absolute URI")
        if not nonempty_str(row.get("id")):
            errs.append(f"prior[{i}].id must be the CloudEvents id")
        if not (isinstance(row.get("admitted_digest"), str)
                and CORE_DIGEST_RE.fullmatch(row.get("admitted_digest", ""))):
            errs.append(f"prior[{i}].admitted_digest={row.get('admitted_digest')!r} must be "
                        "'sha256:<64 lowercase hex>'")
        if not is_ulid(row.get("event_id")):
            errs.append(f"prior[{i}].event_id={row.get('event_id')!r} must be a ULID")
        if not (isinstance(row.get("queued_at"), str) and RFC3339_RE.fullmatch(row.get("queued_at", ""))):
            errs.append(f"prior[{i}].queued_at={row.get('queued_at')!r} must be an RFC 3339 UTC time")
        # A list / object where an id belongs is reported above; it must never
        # reach a dict key or a set.
        key = (scalar_key(row.get("source")), scalar_key(row.get("id")))
        if key in mapping:
            errs.append(f"prior[{i}] repeats the mapping key {key!r}: a (source, id) is admitted at "
                        "most once, so the mapping holds one row per key (§15.3)")
        if row.get("event_id") is not None and any(other.get("event_id") == row.get("event_id")
                                                   for other in mapping.values()):
            errs.append(f"prior[{i}].event_id={row.get('event_id')!r} is already used by another "
                        "mapping row: an event_id names at most one key (EidIdentifiesOneKey)")
        mapping[key] = row
    return mapping


def commit_state(mapping: dict, bridge_stream=None) -> dict:
    """The facts every commit of one fixture is checked against (§15.3 batch
    rule 4): the bridge's single identity (`actor`, `stream_id`,
    `stream_epoch`, `context.host_id`), the `event_id`s already spent — the
    durable mapping's included, so a "fresh" id is never one the mapping holds
    — and the last `producer_seq` allocated, because the bridge's stream is
    **dense per epoch**: the next commit starts at that `+ 1`.

    An optional `bridge_stream` fixture field states the stream's DURABLE prior
    state (`{actor, stream_id, stream_epoch, host_id, last_producer_seq}`) so a
    fixture whose first modeled commit is not the epoch's first still pins both
    the identity and the sequence it must continue from. Without it the first
    commit is unconstrained (the wire grammar still requires `producer_seq ≥ 2`:
    sequence 1 is the epoch's `stream.start`)."""
    state = {"identity": None,
             "event_ids": {scalar_key(row.get("event_id")) for row in mapping.values()
                           if row.get("event_id") is not None},
             "last_seq": None}
    if isinstance(bridge_stream, dict):
        state["identity"] = identity_tuple(bridge_stream.get("actor"), bridge_stream.get("stream_id"),
                                           bridge_stream.get("stream_epoch"),
                                           bridge_stream.get("host_id"))
        # A malformed `last_producer_seq` is reported by check_bridge_stream; it
        # must not reach the arithmetic of the density rule.
        if is_int(bridge_stream.get("last_producer_seq")):
            state["last_seq"] = bridge_stream["last_producer_seq"]
    return state


def scalar_key(value):
    """Any JSON value as a HASHABLE, comparable key. A fixture may put a list or
    an object where an id belongs, and neither a set nor a dict key may ever see
    one: a container is folded to its JCS text, everything else to itself."""
    if isinstance(value, (dict, list)):
        return jcs(value).decode("utf-8")
    return value


def identity_tuple(actor, stream_id, stream_epoch, host_id):
    """The four facts one bridge's transactions cannot vary, in a comparable,
    hashable form — total over arbitrary JSON."""
    return tuple(scalar_key(v) for v in (actor, stream_id, stream_epoch, host_id))


def bridge_identity(env: dict):
    """`identity_tuple` read off a committed envelope."""
    ctx = env.get("context") if isinstance(env.get("context"), dict) else {}
    return identity_tuple(env.get("actor"), env.get("stream_id"), env.get("stream_epoch"),
                          ctx.get("host_id"))


def check_bridge_stream(bridge_stream, errs: list[str]) -> None:
    """The optional prior durable state of the bridge's own stream."""
    if bridge_stream is None:
        return
    if not isinstance(bridge_stream, dict):
        errs.append(f"bridge_stream={bridge_stream!r} must be an object {{actor, stream_id, "
                    "stream_epoch, host_id, last_producer_seq}")
        return
    for extra in sorted(set(bridge_stream) - {"actor", "stream_id", "stream_epoch", "host_id",
                                              "last_producer_seq"}):
        errs.append(f"bridge_stream carries an unknown field {extra!r}")
    actor = bridge_stream.get("actor")
    if not (isinstance(actor, dict) and actor.get("kind") == "service" and is_ulid(actor.get("id"))):
        errs.append(f"bridge_stream.actor={actor!r} must be the bridge's {{kind: service, id: <ULID>}}")
    for field in ("stream_id", "host_id"):
        if not is_ulid(bridge_stream.get(field)):
            errs.append(f"bridge_stream.{field}={bridge_stream.get(field)!r} must be a ULID")
    if not (is_int(bridge_stream.get("stream_epoch")) and bridge_stream["stream_epoch"] >= 1):
        errs.append(f"bridge_stream.stream_epoch={bridge_stream.get('stream_epoch')!r} must be >= 1")
    if not (is_int(bridge_stream.get("last_producer_seq")) and bridge_stream["last_producer_seq"] >= 1):
        errs.append(f"bridge_stream.last_producer_seq={bridge_stream.get('last_producer_seq')!r} must be "
                    "an integer >= 1 (the last sequence the stream durably holds)")


def check_admitted_envelopes(policy: dict, classes: list, admitted, prefix: str, errs: list[str],
                             state: dict | None = None) -> None:
    """Every committed `external.*` envelope, against the candidate the
    validator recomputed: the full wire grammar and lift consistency, the stored
    payload verbatim, the policy's own fields, and the commit invariants of
    §15.3 batch rule 4 — one bridge identity, fresh `event_id`s, and
    `producer_seq` values CONTIGUOUS in class order (`n, n+1, …`), continuing
    after any earlier arrival's last."""
    new_classes = [c for c in classes if c["status"] == "admitted"]
    if not isinstance(admitted, list):
        errs.append(f"{prefix}: `admitted` must be the list of committed external.* envelopes")
        return
    if len(admitted) != len(new_classes):
        errs.append(f"{prefix}: {len(new_classes)} class(es) are newly admitted but the fixture "
                    f"declares {len(admitted)} admitted envelope(s), one per class in class order")
        return
    state = state if state is not None else commit_state({})
    seqs: list = []
    for cls, env in zip(new_classes, admitted):
        if not event_shaped(env):
            errs.append(f"{prefix}: an admitted entry is not an event envelope")
            continue
        for err in validate_event(env):
            errs.append(f"{prefix}: admitted {env.get('event_id')!r}: {err}")
        cand = cls["cand"]
        if env.get("payload") != cand["payload"]:
            errs.append(f"{prefix}: admitted {env.get('event_id')!r}: payload must be the normalized "
                        f"CloudEvent verbatim, got {json.dumps(env.get('payload'), sort_keys=True)} "
                        f"want {json.dumps(cand['payload'], sort_keys=True)}")
        if env.get("type") != cand["type"]:
            errs.append(f"{prefix}: admitted {env.get('event_id')!r}: type={env.get('type')!r} must be "
                        f"{cand['type']!r} (the policy's type map)")
        if env.get("on_behalf_of") != cand["on_behalf_of"]:
            errs.append(f"{prefix}: admitted {env.get('event_id')!r}: on_behalf_of="
                        f"{env.get('on_behalf_of')!r} must be {cand['on_behalf_of']!r} (the policy's "
                        "principal mapping)")
        if env.get("routing") != cand["routing"]:
            errs.append(f"{prefix}: admitted {env.get('event_id')!r}: routing={env.get('routing')!r} is "
                        f"bridge-owned and must be the policy's {cand['routing']!r}")
        ctx = env.get("context") if isinstance(env.get("context"), dict) else {}
        if ctx.get("source_policy") != policy.get("name"):
            errs.append(f"{prefix}: admitted {env.get('event_id')!r}: context.source_policy="
                        f"{ctx.get('source_policy')!r} must be the policy's name {policy.get('name')!r}")
        # One transaction, one bridge: the same actor, stream, epoch and host.
        identity = bridge_identity(env)
        if state["identity"] is None:
            state["identity"] = identity
        elif identity != state["identity"]:
            errs.append(f"{prefix}: admitted {env.get('event_id')!r}: (actor, stream_id, stream_epoch, "
                        f"context.host_id)={identity!r} differs from this bridge's {state['identity']!r} "
                        "— one transaction commits to one stream of one bridge")
        # A fresh event_id: never one this request already used, and never one
        # the durable mapping (or an earlier arrival) already holds.
        eid = scalar_key(env.get("event_id"))
        if _in(eid, state["event_ids"]):
            errs.append(f"{prefix}: admitted event_id={env.get('event_id')!r} is already spent — a new "
                        "admission mints a fresh event_id the mapping does not hold (EidIdentifiesOneKey)")
        else:
            state["event_ids"].add(eid)
        seqs.append(env.get("producer_seq"))
    if all(is_int(q) for q in seqs) and seqs:
        if seqs != list(range(seqs[0], seqs[0] + len(seqs))):
            errs.append(f"{prefix}: producer_seq {seqs!r} must be CONTIGUOUS in class order "
                        f"({seqs[0]}, {seqs[0] + 1}, …): one transaction allocates a dense run")
        if state["last_seq"] is not None and seqs[0] != state["last_seq"] + 1:
            errs.append(f"{prefix}: producer_seq starts at {seqs[0]} but the previous commit on this "
                        f"stream and epoch ended at {state['last_seq']}: the stream is DENSE per epoch, "
                        f"so the next commit starts at {state['last_seq'] + 1}")
        state["last_seq"] = max(seqs)


def check_ingress_response(outcome: dict, response, admitted, prefix: str, errs: list[str]) -> None:
    """The declared HTTP answer against the recomputed outcome: the closed
    code -> status table, the ingress-result body schema, one `results` entry
    per member in input order, and the `event_id` each member must carry."""
    if outcome["kind"] == "unknown":
        return  # the fixture problem is reported on its own; there is no verdict
    if not isinstance(response, dict) or not isinstance(response.get("body"), dict):
        errs.append(f"{prefix}: response must be an object {{status, body}} with a JSON object body")
        return
    status, body = response.get("status"), response["body"]
    if outcome["kind"] == "error":
        code = outcome["code"]
        want = INGRESS_CODE_STATUS[code]
        if status != want:
            errs.append(f"{prefix}: {code} is answered {want}, the fixture declares {status!r}")
        if body.get("error") != code:
            errs.append(f"{prefix}: the computed outcome is {code!r}, the fixture declares "
                        f"error={body.get('error')!r}")
        for extra in sorted(set(body) - {"error", "members"}):
            errs.append(f"{prefix}: an error body carries only {{error, members}}, got {extra!r}")
        # `members` is present on BATCH errors and names every offending member;
        # a single-event error answers with the code alone (§15.3).
        if outcome["members"] and outcome["batch"]:
            declared = body.get("members")
            if not isinstance(declared, list):
                errs.append(f"{prefix}: a batch error names every offending member in `members`")
            else:
                # Every entry is validated BEFORE anything is compared: a
                # malformed one is reported and skipped, so the comparison key
                # is always `(int, str)` and mixed JSON types can never raise.
                pairs: list[tuple[int, str]] = []
                for entry in declared:
                    if not isinstance(entry, dict):
                        errs.append(f"{prefix}: a `members` entry is exactly {{index, error}}, "
                                    f"got {entry!r}")
                        continue
                    for extra in sorted(set(entry) - {"index", "error"}):
                        errs.append(f"{prefix}: a `members` entry is exactly {{index, error}}, "
                                    f"got {extra!r}")
                    index, member_code = entry.get("index"), entry.get("error")
                    if not is_int(index):
                        errs.append(f"{prefix}: members index={index!r} must be a JSON integer "
                                    "(a JSON boolean is not one)")
                        continue
                    if not isinstance(member_code, str):
                        errs.append(f"{prefix}: members[{index}].error={member_code!r} must be the "
                                    "member's code, a string")
                        continue
                    pairs.append((index, member_code))
                if sorted(pairs) != sorted(outcome["members"]):
                    errs.append(f"{prefix}: members={sorted(pairs)!r} must name the offending member(s) "
                                f"{sorted(outcome['members'])!r}")
        elif "members" in body:
            errs.append(f"{prefix}: this error names no individual member, so `members` is absent")
        if admitted:
            errs.append(f"{prefix}: nothing is committed on an error, but the fixture declares "
                        "admitted envelope(s)")
        return

    classes, members = outcome["classes"], outcome["members"]
    new_classes = [c for c in classes if c["status"] == "admitted"]
    admitted = admitted if isinstance(admitted, list) else []
    for cls, env in zip(new_classes, admitted):
        cls["event_id"] = env.get("event_id") if isinstance(env, dict) else None
    want_status = 201 if new_classes else 200
    if status != want_status:
        why = ("a newly admitted class answers 201" if new_classes
               else "an all-retry or empty request answers 200")
        errs.append(f"{prefix}: {why}, the fixture declares {status!r}")
    if outcome["batch"]:
        for extra in sorted(set(body) - {"count", "results"}):
            errs.append(f"{prefix}: a batch 2xx body carries only {{count, results}}, got {extra!r}")
        results = body.get("results")
        if not is_int(body.get("count")) or body["count"] != len(members):
            errs.append(f"{prefix}: count={body.get('count')!r} must be the JSON INTEGER member count "
                        f"{len(members)} (a JSON boolean is not an integer)")
        if not isinstance(results, list) or len(results) != len(members):
            errs.append(f"{prefix}: `results` has exactly one entry per member, in input order "
                        f"({len(members)} expected)")
            return
        for want, got in zip(members, results):
            if not isinstance(got, dict):
                errs.append(f"{prefix}: results[{want['index']}] must be an object")
                continue
            for extra in sorted(set(got) - {"index", "status", "event_id"}):
                errs.append(f"{prefix}: a result entry is exactly {{index, status, event_id}}, "
                            f"got {extra!r}")
            if not is_int(got.get("index")) or got["index"] != want["index"]:
                errs.append(f"{prefix}: results are in input order and `index` is a JSON integer: "
                            f"expected {want['index']}, got {got.get('index')!r}")
            if not _in(got.get("status"), INGRESS_MEMBER_STATUSES):
                errs.append(f"{prefix}: results[{want['index']}].status={got.get('status')!r} not in "
                            f"{'|'.join(sorted(INGRESS_MEMBER_STATUSES))}")
            elif got.get("status") != want["status"]:
                errs.append(f"{prefix}: member {want['index']} is {want['status']!r}, the fixture "
                            f"declares {got.get('status')!r}")
            eid = want["class"].get("event_id")
            if got.get("event_id") != eid:
                errs.append(f"{prefix}: member {want['index']} carries its class's event_id {eid!r}, "
                            f"the fixture declares {got.get('event_id')!r}")
    elif members:  # the structured mode always carries exactly one member
        for extra in sorted(set(body) - {"event_id", "status", "queued_at"}):
            errs.append(f"{prefix}: a single 2xx body carries only {{event_id, status, queued_at}}, "
                        f"got {extra!r}")
        only = members[0]
        cls = only["class"]
        if body.get("status") != only["status"]:
            errs.append(f"{prefix}: the event is {only['status']!r}, the fixture declares "
                        f"{body.get('status')!r}")
        if body.get("event_id") != cls.get("event_id"):
            errs.append(f"{prefix}: event_id={body.get('event_id')!r} must be the class's "
                        f"{cls.get('event_id')!r}")
        queued_at = body.get("queued_at")
        if not (isinstance(queued_at, str) and RFC3339_RE.fullmatch(queued_at)):
            errs.append(f"{prefix}: queued_at={queued_at!r} must be an RFC 3339 UTC time")
        elif cls["status"] == "replayed" and queued_at != cls.get("queued_at"):
            errs.append(f"{prefix}: an exact retry reproduces the ORIGINAL queued_at "
                        f"{cls.get('queued_at')!r}, the fixture declares {queued_at!r}")


def expected_matches_outcome(expected, outcome: dict) -> bool:
    """The fixture's declared outcome vocabulary against the recomputed verdict:
    a transient refusal is `retry-later`, any other error is `reject`, an
    all-replayed request is `dedup-noop`, everything else is `accept`."""
    if outcome["kind"] == "unknown":
        return True  # nothing to compare against: the fixture problem is reported already
    if outcome["kind"] == "error":
        # `outbox_full` is the ONE transient refusal: nothing was committed and
        # the source retries the same request (§15.3).
        return expected == ("retry-later" if outcome["code"] == "outbox_full" else "reject")
    classes = outcome["classes"]
    if classes and all(c["status"] == "replayed" for c in classes):
        return expected == "dedup-noop"
    return expected == "accept"


def expected_matches_sequence(expected, outcomes: list) -> bool:
    """The sequence-level vocabulary of an `arrivals` fixture: a hard refusal
    anywhere in the walk makes the whole scenario a `reject`, a transient one
    `retry-later`, and a walk that only admits and replays is `accept` — or
    `transition-valid` when the point of the fixture is the crash / linearization
    walk itself rather than one answer."""
    codes = [o["code"] for o in outcomes if o.get("kind") == "error"]
    if any(c != "outbox_full" for c in codes):
        return expected == "reject"
    if codes:
        return expected == "retry-later"
    return expected in ("accept", "transition-valid")


def validate_bridge_ingress(data: dict) -> list[str]:
    """A `"shape": "bridge-ingress"` fixture (conformance.md §8): recompute the
    admission of every arrival and check the declared response, the committed
    envelopes and the declared outcome against it. Nothing is trusted — the
    normalization, the namespace match, the retry-identity digest and the
    classification are all derived here, so a fixture cannot claim an exact
    retry, a conflict or an admission it does not have."""
    errs: list[str] = []
    policy = data.get("policy")
    check_bridge_policy(policy, errs)
    if not isinstance(policy, dict):
        return errs
    mapping = prior_mapping(data.get("prior"), errs)
    check_bridge_stream(data.get("bridge_stream"), errs)
    authenticated = data.get("authenticated", True)
    capacity = data.get("outbox_capacity")
    if capacity is not None and not (is_int(capacity) and capacity >= 0):
        errs.append(f"outbox_capacity={capacity!r} must be a non-negative integer (free outbox slots)")
        capacity = None
    if "arrivals" in data:
        arrivals = data.get("arrivals")
        if not (isinstance(arrivals, list) and arrivals):
            errs.append("`arrivals` must be a non-empty ordered list of {request, response?, admitted?}")
            return errs
        if "request" in data or "response" in data:
            errs.append("an `arrivals` fixture carries no top-level request/response")
        outcomes = []
        state = commit_state(mapping, data.get("bridge_stream"))  # one stream, across the walk
        for n, arrival in enumerate(arrivals):
            if not isinstance(arrival, dict):
                errs.append(f"arrivals[{n}] must be an object")
                continue
            mapping, outcome = check_ingress_arrival(policy, mapping, authenticated, capacity, arrival,
                                                     f"arrivals[{n}]", errs, state)
            outcomes.append(outcome)
        if not expected_matches_sequence(data.get("expected"), outcomes):
            errs.append(f"expected={data.get('expected')!r} does not match the recomputed walk "
                        f"({', '.join(o.get('code') or o.get('kind') or '?' for o in outcomes)})")
        return errs
    request = data.get("request")
    if not isinstance(request, dict):
        errs.append("`request` must be an object {content_type, headers?, body}")
        return errs
    outcome, problems = ingress_outcome(policy, mapping, authenticated, capacity, request)
    errs.extend(problems)
    check_ingress_response(outcome, data.get("response"), data.get("admitted"), "response", errs)
    if outcome["kind"] == "ok":
        check_admitted_envelopes(policy, outcome["classes"], data.get("admitted", []), "response", errs,
                                 commit_state(mapping, data.get("bridge_stream")))
    if not expected_matches_outcome(data.get("expected"), outcome):
        verdict = outcome.get("code") or ("a 2xx with " + ", ".join(c["status"] for c in outcome["classes"])
                                          if outcome.get("classes") else "an empty batch")
        errs.append(f"expected={data.get('expected')!r} does not match the recomputed outcome ({verdict})")
    return errs


def check_ingress_arrival(policy: dict, mapping: dict, authenticated, capacity, arrival: dict,
                          prefix: str, errs: list[str], state: dict | None = None):
    """One arrival of a concurrency / crash sequence, threading the durable
    mapping state forward: an admitted arrival adds its rows, a crash
    `before_commit` adds nothing (crash point 1: the retry is a fresh
    admission), and a crash `after_commit_before_2xx` adds them without ever
    answering the source (crash point 2: the retry is `replayed`, §15.3).
    Returns `(mapping, outcome)` — the state the next arrival starts from and
    this arrival's recomputed verdict."""
    request = arrival.get("request")
    crash = arrival.get("crash_after")
    if not isinstance(request, dict):
        errs.append(f"{prefix}: `request` must be an object {{content_type, headers?, body}}")
        return mapping, {"kind": "unknown"}
    if crash is not None and not _in(crash, {"before_commit", "after_commit_before_2xx"}):
        errs.append(f"{prefix}: crash_after={crash!r} not in before_commit|after_commit_before_2xx")
        return mapping, {"kind": "unknown"}
    outcome, problems = ingress_outcome(policy, mapping, arrival.get("authenticated", authenticated),
                                        arrival.get("outbox_capacity", capacity), request)
    errs.extend(f"{prefix}: {p}" for p in problems)
    admitted = arrival.get("admitted")
    if crash == "before_commit":
        # Nothing durable, nothing answered: the arrival is only prevalidated.
        if admitted or "response" in arrival:
            errs.append(f"{prefix}: a crash before the commit leaves nothing durable and answers "
                        "nothing — it declares neither `admitted` nor `response`")
        return mapping, outcome
    if crash is None:
        check_ingress_response(outcome, arrival.get("response"), admitted, prefix, errs)
    elif "response" in arrival:
        errs.append(f"{prefix}: a crash after the commit but before the 2xx answers nothing — "
                    "it declares no `response`")
    if outcome["kind"] != "ok":
        return mapping, outcome
    check_admitted_envelopes(policy, outcome["classes"], admitted or [], prefix, errs, state)
    # Commit: every newly admitted class becomes a durable mapping row carrying
    # the response evidence a later retry is answered from.
    queued_at = arrival.get("queued_at")
    if queued_at is None and isinstance(arrival.get("response"), dict):
        body = arrival["response"].get("body")
        queued_at = body.get("queued_at") if isinstance(body, dict) else None
    new_classes = [c for c in outcome["classes"] if c["status"] == "admitted"]
    if new_classes and not (isinstance(queued_at, str) and RFC3339_RE.fullmatch(queued_at)):
        errs.append(f"{prefix}: an arrival that commits declares the `queued_at` its mapping rows "
                    "record (an RFC 3339 UTC time), so a later exact retry can reproduce it")
    for cls, env in zip(new_classes, admitted if isinstance(admitted, list) else []):
        mapping = dict(mapping)
        mapping[cls["key"]] = {"event_id": env.get("event_id") if isinstance(env, dict) else None,
                               "admitted_digest": cls["digest"], "queued_at": queued_at}
    return mapping, outcome


# --- The bridge-recovery shape: quarantine, release / drop, mapping expiry ----
#
# REFERENCE.md §8.3, PROTOCOL.md §15.3. One bridge store walked through
# admissions, the after-expiry re-baseline that quarantines its unadmitted rows,
# the operator's `release` / `drop`, acknowledged compaction, and mapping
# expiry. Every step states the DURABLE rows it leaves (`durable`), and the
# validator recomputes them: a fixture cannot claim a retry answer, a
# replacement, a link or an expiry the contract does not produce.

RECOVERY_OPS = {"arrive", "rebaseline", "release", "drop", "ack_compact", "expire", "purge_history",
                "reject", "purge_rejected", "block", "resequence_drop"}
# The members a release changes; every other member is the held event's.
RELEASE_CHANGED_MEMBERS = {"event_id", "stream_epoch", "producer_seq", "sig"}
RECOVERY_FIXTURE_KEYS = {"id", "category", "shape", "description", "expected", "reject_reason",
                         "policy", "bridge_stream", "mapping_horizon_seconds", "outbox_max_bytes", "steps"}
# The states a history purge may remove: the retained dispositions.
HISTORY_STATES = ("dropped", "released")


def _recovery_instant(value):
    """A Z-suffixed RFC 3339 instant as an exact number of seconds, or None."""
    if not (isinstance(value, str) and RFC3339_RE.fullmatch(value)):
        return None
    parsed = parse_rfc3339(value)
    if parsed is None:
        return None
    seconds, frac, _ = parsed
    return seconds + (Fraction(int(frac), 10 ** len(frac)) if frac else 0)


def recovery_chain(state: dict, event_id):
    """Return (live, latest disposition or rejected-purge instant) for one chain.

    At an absent row, only its own rejected-purge audit extends the horizon.
    Acknowledged compaction contributes no time floor (REFERENCE.md §8.3).
    """
    latest, seen, eid = None, set(), scalar_key(event_id)
    while True:
        if eid in seen:
            return True, latest  # a cycle cannot be settled
        seen.add(eid)
        row = state["rows"].get(eid)
        if row is None:
            for audit in state["audit"]:
                if audit["kind"] == "rejected" and eid in audit["event_ids"]:
                    purged = _recovery_instant(audit["purged_at"])
                    latest = purged if latest is None else max(latest, purged)
            return False, latest
        if row["state"] not in ("dropped", "released"):
            return True, latest
        if latest is None or row["disposed_at"] > latest:
            latest = row["disposed_at"]
        if row["state"] == "dropped":
            return False, latest
        eid = scalar_key(row["released_as"])


def chain_eids(rows: dict, event_id) -> set:
    """Every event_id on the chain from `event_id` through the RETAINED
    `released_as` links (REFERENCE.md §8.3). A link to an absent row ends it."""
    seen, eid = set(), scalar_key(event_id)
    while eid not in seen:
        seen.add(eid)
        row = rows.get(eid)
        if row is None or row["state"] != "released":
            break
        eid = scalar_key(row["released_as"])
    return seen


def history_purge_eligible(state: dict, eid) -> tuple[bool, str]:
    """REFERENCE.md §8.3: a history row may be purged only when (1) no live copy remains
    on the chain from it and (2) no mapping row's chain reaches it, i.e. the
    mapping it belongs to has ACTUALLY expired. Elapsed time is never enough:
    the expiry check walks these rows and reads their `disposed_at`."""
    row = state["rows"].get(eid)
    if row is None or row["state"] not in HISTORY_STATES:
        return False, "a history purge removes only a retained `dropped` / `released` row"
    live, _ = recovery_chain(state, eid)
    if live:
        return False, "a live copy remains on the row's release chain"
    for key, mrow in state["mapping"].items():
        if eid in chain_eids(state["rows"], mrow["event_id"]):
            return False, ("the row is on the chain of a live mapping row: the mapping it belongs to "
                           "has not actually expired")
    return True, ""


def envelope_bytes(row: dict) -> int:
    """The bound's operand for one row: its stored envelope's JCS bytes (§12.1)."""
    env = row.get("envelope")
    return len(jcs(env)) if isinstance(env, dict) else 0


def mapping_eligible(state: dict, key, at) -> tuple[bool, str]:
    """REFERENCE.md §8.3: a mapping row is eligible for expiry only when
    no live copy of its event remains AND a full mapping horizon has passed since
    its `queued_at` and since the latest disposition on its chain."""
    row = state["mapping"].get(key)
    if row is None:
        return False, "there is no mapping row for the key"
    live, latest = recovery_chain(state, row["event_id"])
    if live:
        return False, "a live copy of its event remains (quarantined, queued or not yet compacted)"
    horizon = state["horizon"]
    queued = _recovery_instant(row["queued_at"])
    if queued is None or at < queued + horizon:
        return False, "the mapping horizon since queued_at has not passed"
    if latest is not None and at < latest + horizon:
        return False, "the mapping horizon since the latest disposition or rejected purge has not passed"
    return True, ""


def recovery_snapshot(state: dict) -> dict:
    """The durable rows as a fixture states them, in a comparable form."""
    outbox = []
    for eid, row in state["rows"].items():
        entry = {"event_id": eid, "state": row["state"], "stream_epoch": row["epoch"],
                 "producer_seq": row["seq"]}
        if row["state"] == "released":
            entry["released_as"] = row["released_as"]
        if row["state"] in HISTORY_STATES:
            entry["audit_note"] = row["audit_note"]
            entry["disposed_at"] = row["disposed_at_text"]
            entry["disposed_by"] = row["disposed_by"]
        outbox.append(entry)
    mapping = [{"source": key[0], "id": key[1], "event_id": row["event_id"],
                "queued_at": row["queued_at"]} for key, row in state["mapping"].items()]
    return {"outbox": sorted(jcs(e).decode() for e in outbox),
            "mapping": sorted(jcs(m).decode() for m in mapping),
            "purge_audit": [jcs(a).decode() for a in state["audit"]],
            "outbox_bytes": sum(envelope_bytes(r) for r in state["rows"].values())}


def check_recovery_durable(declared, state: dict, prefix: str, errs: list[str]) -> None:
    if not (isinstance(declared, dict) and {"outbox", "mapping"} <= set(declared)
            and set(declared) <= {"outbox", "mapping", "purge_audit", "outbox_bytes"}
            and all(isinstance(declared[k], list) for k in ("outbox", "mapping"))):
        errs.append(f"{prefix}: `durable` must be {{outbox: [...], mapping: [...]}} plus, optionally, "
                    "purge_audit and outbox_bytes — the rows the step leaves")
        return
    want = recovery_snapshot(state)
    for part in ("outbox", "mapping"):
        got = sorted(jcs(e).decode() if isinstance(e, (dict, list)) else repr(e) for e in declared[part])
        if got != want[part]:
            errs.append(f"{prefix}: durable.{part} must be {want[part]}, the fixture declares {got}")
    # The purge audit is append-only and in commit order; once a purge has
    # committed, every later step states it, so evidence cannot silently vanish.
    if "purge_audit" in declared or want["purge_audit"]:
        got = declared.get("purge_audit")
        got = [jcs(e).decode() if isinstance(e, (dict, list)) else repr(e) for e in got] \
            if isinstance(got, list) else got
        if got != want["purge_audit"]:
            errs.append(f"{prefix}: durable.purge_audit must be {want['purge_audit']}, the fixture "
                        f"declares {got}")
    if "outbox_bytes" in declared and (not is_int(declared["outbox_bytes"])
                                       or declared["outbox_bytes"] != want["outbox_bytes"]):
        errs.append(f"{prefix}: durable.outbox_bytes must be {want['outbox_bytes']} (every row's JCS "
                    f"envelope bytes, history rows included), the fixture declares "
                    f"{declared['outbox_bytes']!r}")


def _recovery_arrive(policy, state, step, prefix, errs):
    request = step.get("request")
    if not isinstance(request, dict):
        errs.append(f"{prefix}: `request` must be an object {{content_type, body}}")
        return None
    # The admission transaction first expires the ELIGIBLE mapping rows of the
    # keys it touches (PROTOCOL.md §15.3) — an elapsed horizon alone is not one.
    body = request.get("body")
    members = body if isinstance(body, list) else [body]
    before = dict(state["mapping"])
    for member in members:
        if isinstance(member, dict):
            code, cand = ingress_candidate(policy, member)
            if cand is not None and mapping_eligible(state, cand["key"], state["at"])[0]:
                del state["mapping"][cand["key"]]
    # The bound (REFERENCE.md §12.1): with `outbox_max_bytes` in force
    # an arrival is refused `503 outbox_full` — the whole transaction, its
    # expiries included, rolled back — when its new rows would take the operand
    # past the bound. The bytes are always those of envelopes the validator
    # checks, never a declared number: the committed `admitted` envelopes, or,
    # on a refused arrival, the `projected` envelopes it would have committed,
    # checked against a scratch copy of the commit state.
    bound, capacity = state["bound"], None
    if bound is not None:
        probe, _ = ingress_outcome(policy, state["mapping"], True, None, request)
        if probe["kind"] == "ok" and any(c["status"] == "admitted" for c in probe["classes"]):
            if "projected" in step and "admitted" in step:
                errs.append(f"{prefix}: an arrival declares `admitted` (it commits) or `projected` "
                            "(it is refused outbox_full), never both")
                return None
            envs = step.get("projected") if "projected" in step else step.get("admitted")
            if not (isinstance(envs, list) and envs and all(isinstance(e, dict) for e in envs)):
                errs.append(f"{prefix}: with outbox_max_bytes in force an admitting arrival states its "
                            "envelopes: `admitted`, or `projected` when it is refused outbox_full")
                return None
            if "projected" in step:
                check_admitted_envelopes(policy, probe["classes"], envs, f"{prefix}: projected", errs,
                                         copy.deepcopy(state["commit"]))
            size = sum(envelope_bytes(r) for r in state["rows"].values())
            if size + sum(len(jcs(e)) for e in envs) > bound:
                capacity = 0
    outcome, problems = ingress_outcome(policy, state["mapping"], True, capacity, request)
    errs.extend(f"{prefix}: {p}" for p in problems)
    if outcome["kind"] == "error" and outcome["code"] == "outbox_full":
        state["mapping"] = before
        check_ingress_response(outcome, step.get("response"), step.get("admitted") or [], prefix, errs)
        return "ok"
    if outcome["kind"] != "ok":
        errs.append(f"{prefix}: a bridge-recovery arrival is answered 2xx or 503 outbox_full; this one "
                    f"computes {outcome.get('code') or outcome['kind']!r}")
        return None
    admitted = step.get("admitted") or []
    if "projected" in step:
        errs.append(f"{prefix}: `projected` states the envelopes of an arrival refused outbox_full; "
                    "this one commits, so it states `admitted`")
    check_ingress_response(outcome, step.get("response"), admitted, prefix, errs)
    check_admitted_envelopes(policy, outcome["classes"], admitted, prefix, errs, state["commit"])
    new_classes = [c for c in outcome["classes"] if c["status"] == "admitted"]
    for cls, env in zip(new_classes, admitted if isinstance(admitted, list) else []):
        if not isinstance(env, dict):
            continue
        state["mapping"][cls["key"]] = {"event_id": env.get("event_id"), "admitted_digest": cls["digest"],
                                        "queued_at": step.get("at")}
        state["rows"][scalar_key(env.get("event_id"))] = {"key": cls["key"], "state": "queued_client", "envelope": env,
                                              "epoch": env.get("stream_epoch"),
                                              "seq": env.get("producer_seq")}
    if new_classes and not outcome["batch"]:
        resp = step.get("response") if isinstance(step.get("response"), dict) else {}
        qat = resp.get("body", {}).get("queued_at") if isinstance(resp.get("body"), dict) else None
        if qat != step.get("at"):
            errs.append(f"{prefix}: an admission's queued_at is its commit instant `at` "
                        f"{step.get('at')!r}, the response declares {qat!r}")
    return "ok"


def _recovery_release(state, step, prefix, errs):
    """`trenza outbox release` on a quarantined external entry:
    the replacement is an ordinary external event equal to the held one except
    `event_id` / `stream_epoch` / `producer_seq` / `sig`; one transaction sets
    the held row `released` with `released_as` and commits the replacement; the
    mapping row is not written."""
    held = state["rows"].get(scalar_key(step.get("event_id")))
    if held is None or held["state"] != "quarantined":
        return "illegal", "release applies only to a quarantined entry"
    if not nonempty_str(step.get("note")):
        errs.append(f"{prefix}: a release records the operator's audit note (`note`)")
    if not nonempty_str(step.get("operator")):
        errs.append(f"{prefix}: a release records the operator's identity (`operator`)")
    repl = step.get("replacement")
    if not event_shaped(repl):
        errs.append(f"{prefix}: `replacement` must be the replacement envelope")
        return "error", None
    problems = validate_event(repl)
    if problems:
        return "reject", problems
    # JSON-aware equality: Python's `==` conflates `true` with `1` and `false`
    # with `0`, so each member is compared by presence AND its JCS bytes.
    for member in sorted((set(repl) | set(held["envelope"])) - RELEASE_CHANGED_MEMBERS):
        if (member in repl) != (member in held["envelope"]) or \
                jcs(repl.get(member)) != jcs(held["envelope"].get(member)):
            errs.append(f"{prefix}: replacement member {member!r} differs from the held event's — a "
                        "release copies every member except event_id, stream_epoch, producer_seq and "
                        "sig")
    commit = state["commit"]
    if bridge_identity(repl) != commit["identity"]:
        errs.append(f"{prefix}: the replacement is committed to the bridge's CURRENT stream and epoch "
                    f"{commit['identity']!r}, not {bridge_identity(repl)!r}")
    eid = scalar_key(repl.get("event_id"))
    if _in(eid, commit["event_ids"]):
        errs.append(f"{prefix}: replacement event_id {repl.get('event_id')!r} is already spent — a "
                    "release mints a fresh one")
    if commit["last_seq"] is not None and repl.get("producer_seq") != commit["last_seq"] + 1:
        errs.append(f"{prefix}: the replacement takes the next producer_seq "
                    f"{commit['last_seq'] + 1} of the current epoch, not {repl.get('producer_seq')!r}")
    if state["bound"] is not None and \
            sum(envelope_bytes(r) for r in state["rows"].values()) + len(jcs(repl)) > state["bound"]:
        return "illegal", "the replacement would take the outbox past outbox_max_bytes (outbox_full)"
    if step.get("crash_after") == "before_commit":
        return "ok", None  # the transaction never committed: nothing changed
    commit["event_ids"].add(eid)
    if is_int(repl.get("producer_seq")):
        commit["last_seq"] = repl["producer_seq"]
    held.update(state="released", released_as=repl.get("event_id"), disposed_at=state["at"],
                audit_note=step.get("note"), disposed_at_text=step.get("at"),
                disposed_by=step.get("operator"))
    state["rows"][scalar_key(repl.get("event_id"))] = {"key": held["key"], "state": "queued_client", "envelope": repl,
                                           "epoch": repl.get("stream_epoch"),
                                           "seq": repl.get("producer_seq")}
    return "ok", None


def _recovery_purge(state, step, prefix, errs):
    """Check every targeted row before atomically removing rows and appending their audit."""
    history = step["op"] == "purge_history"
    kind = "history" if history else "rejected"
    ids = step.get("event_ids")
    if not (isinstance(ids, list) and ids and all(nonempty_str(e) for e in ids)
            and len(set(ids)) == len(ids)):
        errs.append(f"{prefix}: `event_ids` is a non-empty list of distinct {kind}-row event_ids")
        return "error", None
    if not nonempty_str(step.get("note")):
        errs.append(f"{prefix}: a {kind} purge requires the operator's audit note (`note`)")
    if not nonempty_str(step.get("operator")):
        errs.append(f"{prefix}: a {kind} purge records the operator's identity (`operator`)")
    if history:
        for eid in ids:
            ok, why = history_purge_eligible(state, eid)
            if not ok:
                return "illegal", f"{eid}: {why}"
    else:
        if set(step) - {"op", "at", "operator", "note", "event_ids", "crash_after", "durable"}:
            errs.append(f"{prefix}: this recovery trace supports only an unfiltered rejected purge")
            return "error", None
        rejected = {eid for eid, row in state["rows"].items() if row["state"] == "rejected"}
        if set(ids) != rejected:
            errs.append(f"{prefix}: `event_ids` must name every rejected row and only those rows")
            return "error", None
    if step.get("crash_after") == "before_commit":
        return "ok", None
    audit = {"kind": kind, "purged_at": step["at"], "operator": step.get("operator"),
             "note": step.get("note"), "event_ids": sorted(ids), "rows_removed": len(ids),
             "bytes_freed": sum(envelope_bytes(state["rows"][eid]) for eid in ids)}
    if history:
        audit["dispositions"] = []
    for eid in audit["event_ids"]:
        row = state["rows"].pop(eid)
        if history:
            entry = {"event_id": eid, "state": row["state"], "audit_note": row["audit_note"],
                     "disposed_at": row["disposed_at_text"], "disposed_by": row["disposed_by"]}
            if row["state"] == "released":
                entry["released_as"] = row["released_as"]
            audit["dispositions"].append(entry)
    state["audit"].append(audit)
    return "ok", None


def _recovery_drainer_outcome(state, step):
    """Only the queued head can see a broker outcome, including an ack that permits compaction."""
    eid = scalar_key(step.get("event_id"))
    epoch = state["commit"]["identity"][2]
    pending = [(key, row) for key, row in state["rows"].items()
               if row["epoch"] == epoch and row["state"] in ("queued_client", "blocked")]
    if not pending or eid not in state["rows"] or state["rows"][eid]["state"] != "queued_client":
        return "illegal", "a broker outcome applies only to the queued head of the current epoch"
    # Malformed fixture envelopes already have validation errors. Reject missing
    # or noninteger sequence numbers here before comparing them.
    if any(not is_int(row["seq"]) for _, row in pending):
        return "illegal", "a queued head needs an integer producer_seq"
    if min(pending, key=lambda item: item[1]["seq"])[0] != eid:
        return "illegal", "an earlier head still awaits a broker outcome"
    if step["op"] == "ack_compact":
        del state["rows"][eid]
    else:
        state["rows"][eid]["state"] = "rejected" if step["op"] == "reject" else "blocked"
    return "ok", None


def _recovery_step(policy, state, step, prefix, errs):
    """Apply one step; returns `(verdict, detail)` with verdict `ok`, `illegal`
    (an operator / expiry step the contract refuses), `reject` (a release
    refused for its replacement's validator errors) or `error`."""
    op = step.get("op")
    if op == "arrive":
        return (_recovery_arrive(policy, state, step, prefix, errs) or "error"), None
    if op == "rebaseline":
        if any(r["state"] == "blocked" for r in state["rows"].values()):
            return "illegal", "a blocked head requires operator resequencing before draining resumes"
        old = state["commit"]["identity"]
        new_epoch = step.get("stream_epoch")
        if not (is_int(new_epoch) and is_int(old[2]) and new_epoch == old[2] + 1):
            errs.append(f"{prefix}: a re-baseline opens epoch {old[2]!r} + 1, not {new_epoch!r}")
            return "error", None
        held = sorted(e for e, r in state["rows"].items()
                      if r["state"] == "queued_client" and r["epoch"] == old[2])
        for eid in held:
            state["rows"][eid]["state"] = "quarantined"
        declared_q = step.get("quarantined")
        if not isinstance(declared_q, list) or sorted(map(repr, declared_q)) != sorted(map(repr, held)):
            errs.append(f"{prefix}: the re-baseline quarantines every unadmitted entry of epoch "
                        f"{old[2]}: {held}, the fixture declares {step.get('quarantined')!r}")
        state["commit"]["identity"] = (old[0], old[1], new_epoch, old[3])
        state["commit"]["last_seq"] = 1  # the new epoch's stream.start
        return "ok", None
    if op in ("ack_compact", "reject", "block"):
        return _recovery_drainer_outcome(state, step)
    if op in ("drop", "resequence_drop"):
        row = state["rows"].get(scalar_key(step.get("event_id")))
        required = "blocked" if op == "resequence_drop" else "quarantined"
        if row is None or row["state"] != required:
            return "illegal", f"{op} applies only to a {required} entry"
        if op == "resequence_drop":
            old = state["commit"]["identity"]
            new_epoch = step.get("stream_epoch")
            if row["epoch"] != old[2] or not is_int(new_epoch) or new_epoch != old[2] + 1:
                errs.append(f"{prefix}: resequencing a blocked head opens the next stream_epoch")
                return "error", None
            if any(r["epoch"] == old[2] and r["state"] == "queued_client" for r in state["rows"].values()):
                errs.append(f"{prefix}: this blocked-head-only control requires an empty successor set")
                return "error", None
            state["commit"]["identity"] = (old[0], old[1], new_epoch, old[3])
            state["commit"]["last_seq"] = 1
        if not nonempty_str(step.get("note")):
            errs.append(f"{prefix}: a drop requires the operator's audit note (`note`)")
        if not nonempty_str(step.get("operator")):
            errs.append(f"{prefix}: a drop records the operator's identity (`operator`)")
        if step.get("crash_after") != "before_commit":
            row.update(state="dropped", disposed_at=state["at"],
                       audit_note=step.get("note"), disposed_at_text=step.get("at"),
                       disposed_by=step.get("operator"))
        return "ok", None
    if op in ("purge_history", "purge_rejected"):
        return _recovery_purge(state, step, prefix, errs)
    if op == "release":
        return _recovery_release(state, step, prefix, errs)
    if op == "expire":
        key = (scalar_key(step.get("source")), scalar_key(step.get("id")))
        ok, why = mapping_eligible(state, key, state["at"])
        if not ok:
            return "illegal", why
        del state["mapping"][key]
        return "ok", None
    errs.append(f"{prefix}: op={op!r} not in {sorted(RECOVERY_OPS)}")
    return "error", None


def validate_bridge_recovery(data: dict) -> list[str]:
    """A `"shape": "bridge-recovery"` fixture (conformance.md §8)."""
    errs: list[str] = []
    for extra in sorted(set(data) - RECOVERY_FIXTURE_KEYS):
        errs.append(f"unknown member {extra!r}")
    policy = data.get("policy")
    check_bridge_policy(policy, errs)
    stream = data.get("bridge_stream")
    if stream is None:
        errs.append("`bridge_stream` is required: the walk spans the bridge's epochs")
    check_bridge_stream(stream, errs)
    horizon = data.get("mapping_horizon_seconds")
    if not (is_int(horizon) and horizon > 0):
        errs.append(f"mapping_horizon_seconds={horizon!r} must be a positive integer")
    steps = data.get("steps")
    if not (isinstance(steps, list) and steps):
        errs.append("`steps` must be a non-empty ordered list")
    if errs or not isinstance(policy, dict) or not isinstance(stream, dict):
        return errs
    bound = data.get("outbox_max_bytes")
    if bound is not None and not (is_int(bound) and bound > 0):
        errs.append(f"outbox_max_bytes={bound!r} must be a positive integer")
        return errs
    state = {"mapping": {}, "rows": {}, "horizon": horizon, "at": None, "bound": bound, "audit": [],
             "commit": commit_state({}, stream)}
    terminal = None
    for n, step in enumerate(steps):
        prefix = f"steps[{n}]"
        if not isinstance(step, dict):
            errs.append(f"{prefix} must be an object")
            continue
        if terminal is not None:
            errs.append(f"{prefix}: the walk ended at steps[{terminal[2]}] ({terminal[0]}); nothing follows")
            break
        at = _recovery_instant(step.get("at"))
        if at is None:
            errs.append(f"{prefix}: `at` must be a Z-suffixed RFC 3339 instant")
            continue
        if state["at"] is not None and at < state["at"]:
            errs.append(f"{prefix}: `at` goes backwards")
        state["at"] = at
        if step.get("crash_after") is not None and (
            step["crash_after"] != "before_commit"
            or step.get("op") not in ("release", "drop", "purge_history", "purge_rejected")
        ):
            errs.append(f"{prefix}: crash_after is only `before_commit`, on a release, a drop or a purge")
        verdict, detail = _recovery_step(policy, state, step, prefix, errs)
        check_recovery_durable(step.get("durable"), state, prefix, errs)
        if "refused" in step:
            if step["refused"] is not True or step.get("op") not in ("expire", "purge_history"):
                errs.append(f"{prefix}: `refused` must be true on an expire or purge_history step")
            elif verdict != "illegal":
                errs.append(f"{prefix}: declared refusal, but the operation was not refused")
            elif step["op"] == "expire" and (
                scalar_key(step.get("source")), scalar_key(step.get("id"))
            ) not in state["mapping"]:
                errs.append(f"{prefix}: a refused expiry must check an existing mapping")
            elif step["op"] == "purge_history" and any(
                state["rows"].get(eid, {}).get("state") not in HISTORY_STATES for eid in step["event_ids"]
            ):
                errs.append(f"{prefix}: a refused history purge must check existing history rows")
            else:
                continue
        if verdict in ("illegal", "reject"):
            terminal = (verdict, detail, n)
    expected = data.get("expected")
    if terminal is None:
        if expected != "transition-valid":
            errs.append(f"expected={expected!r}, but every step is legal: the walk is transition-valid")
    elif terminal[0] == "illegal":
        if expected != "transition-invalid":
            errs.append(f"expected={expected!r}, but steps[{terminal[2]}] is refused ({terminal[1]}): "
                        "transition-invalid")
    else:
        token = REASON_TOKEN.get(data.get("reject_reason"))
        if expected != "reject":
            errs.append(f"expected={expected!r}, but the release at steps[{terminal[2]}] is refused: "
                        f"{terminal[1]}")
        elif not token or not any(token in e for e in terminal[1]):
            errs.append(f"reject_reason={data.get('reject_reason')!r} matches none of the replacement's "
                        f"validator errors {terminal[1]}")
    return errs


# --- The bridge-egress shape: one stored event projected to CloudEvents -------

def project_cloudevent(event: dict):
    """The structured-mode CloudEvents projection of a stored Trenza event
    (§15.3 egress). Returns `(cloudevent, None)` or `(None, reason)`.

    An `external.*` event is emitted as its stored payload **verbatim** —
    omissions preserved, nothing added or re-derived from the lifted fields. A
    native event is the lossy projection of the §15.3 table: `id`, `source:
    trenza://actor/<actor.id>`, `type: io.trenza.<type>`, `time`, `subject`,
    the `datacontenttype` of an inline payload, and one of the `data` /
    `data_base64` / bodyless / attachment-reference branches. An incoherent
    `payload` / `content_type` pair is refused with `egress_incoherent` rather
    than guessed.

    `content_encoding` (§4.3) is transport-level and never reaches CloudEvents:
    it applies to the transported JSON body as a whole and never changes which
    §11.3 row applies, so the stored `payload` is ALREADY the logical JSON
    value. The projection carries it as such and emits no encoding attribute; a
    `content_encoding` outside identity|gzip|zstd is `egress_incoherent`."""
    if _in(event.get("type"), EXTERNAL_TYPES):
        payload = event.get("payload")
        if not isinstance(payload, dict):
            return None, "egress_incoherent"
        return payload, None
    actor = event.get("actor") if isinstance(event.get("actor"), dict) else {}
    ce = {
        "specversion": CE_SPECVERSION,
        "id": event.get("event_id"),
        "source": f"trenza://actor/{actor.get('id')}",
        "type": f"io.trenza.{event.get('type')}",
        "time": event.get("producer_time"),
    }
    if "subject" in event:
        ce["subject"] = event["subject"]
    attachment = event.get("attachment")
    if isinstance(attachment, dict):
        # The attachment REFERENCE object: the §11.2 attachment minus its
        # `capability` (a bearer grant is never projected by default). The
        # native content_type describes the referenced bytes and stays inside
        # the object as `media_type`.
        ce["datacontenttype"] = ATTACHMENT_REF_MEDIA_TYPE
        ce["dataschema"] = ATTACHMENT_REF_SCHEMA
        ce["data"] = {k: v for k, v in attachment.items() if k != "capability"}
        return ce, None
    if "payload" not in event:
        return ce, None  # a bodyless event: neither data nor data_base64, no datacontenttype
    content_type = event.get("content_type")
    if not nonempty_str(content_type):
        return None, "egress_incoherent"
    payload = event["payload"]
    if not _in(event.get("content_encoding", "identity"), {"identity", "gzip", "zstd"}):
        return None, "egress_incoherent"
    cls = media_class(content_type)
    ce["datacontenttype"] = content_type
    if cls == "json":
        ce["data"] = payload
    elif cls == "text":
        if not isinstance(payload, str):
            return None, "egress_incoherent"
        ce["data"] = payload
    else:
        # The §11.3 binary row: a canonical base64url string and nothing else.
        # The decode is guarded as well, so no stored value can make egress
        # raise instead of refusing.
        if not is_canonical_b64url(payload):
            return None, "egress_incoherent"
        try:
            raw = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
        except Exception:
            return None, "egress_incoherent"
        ce["data_base64"] = base64.b64encode(raw).decode("ascii")
    return ce, None


def validate_bridge_egress(data: dict) -> list[str]:
    """A `"shape": "bridge-egress"` fixture (conformance.md §8): the projection
    is recomputed from the stored event and compared with the declared
    CloudEvent, so the fixture proves the mapping instead of asserting it."""
    errs: list[str] = []
    event = data.get("event")
    if not event_shaped(event):
        errs.append("a bridge-egress fixture carries the stored Trenza `event` envelope")
        return errs
    grammar = validate_event(event)
    projected, reason = project_cloudevent(event)
    expected = data.get("expected")
    if expected == "reject":
        if data.get("reject_reason") != "egress_incoherent":
            errs.append(f"a refused projection declares reject_reason 'egress_incoherent', got "
                        f"{data.get('reject_reason')!r}")
        # The stored event is deliberately malformed on exactly ONE rule — the
        # payload / content_type coherence egress refuses. Every other grammar
        # error would make the fixture prove something else.
        for err in grammar:
            if "incoherent" not in err:
                errs.append(f"event: {err}")
        if reason != "egress_incoherent":
            errs.append("the projection accepts this event; an egress_incoherent fixture must carry "
                        "an incoherent payload / content_type pair (§11.3, §15.3)")
        if "cloudevent" in data:
            errs.append("a refused projection declares no `cloudevent`")
    elif expected == "accept":
        errs.extend(f"event: {err}" for err in grammar)
        if reason is not None:
            errs.append(f"the projection refuses this event ({reason})")
        elif data.get("cloudevent") != projected:
            errs.append("projection mismatch: the §15.3 projection of this event is "
                        f"{json.dumps(projected, sort_keys=True)}, the fixture declares "
                        f"{json.dumps(data.get('cloudevent'), sort_keys=True)}")
    else:
        errs.append(f"a bridge-egress fixture is `accept` (with a `cloudevent`) or `reject` "
                    f"(egress_incoherent), got expected={expected!r}")
    # Whatever it projects to, the emitted document must itself be a valid
    # STORED CloudEvent: egress and ingress are checked by the same validator,
    # so a projection can never emit a document the profile would reject at the
    # other end (§15.3 egress).
    if projected is not None:
        for _code, msg in check_cloudevent(projected, stored=True):
            errs.append(f"projected CloudEvent: {msg}")
    return errs


# --- The enrollment-transcript shape: one signed exchange (§17.2.1) -----------

def enroll_message_problems(name: str, body, path: str = "v1") -> list[str]:
    """The CLOSED key set of one enrollment message (§17.2.1, §17.2.2). Every
    message is exact: a missing member breaks a signature's coverage and an extra
    one is a field two implementations would disagree about. `path` is the
    re-issuance path generation: `v1` (the default, the shape an OLD strict
    reader enforces) or `v1.1` (the extended `CredentialResult`)."""
    spec = (ENROLL_MESSAGES_V11 if path == "v1.1" else {}).get(name) or ENROLL_MESSAGES[name]
    if not isinstance(body, dict):
        return [f"{name}: the message body must be a JSON object"]
    errs: list[str] = []
    required, optional = set(spec["required"]), set(spec["optional"])
    if name == "authority.attestation":
        # Two forms, exactly one of them: the attesting form and the revocation.
        required = {"broker_id", "sig"} | (
            {"revoked"} if "revoked" in body
            else {"broker_key", "domain", "not_before", "valid_until"})
        optional = set()
        if "revoked" in body and (body.keys() & {"broker_key", "domain", "not_before",
                                                 "valid_until"}):
            errs.append("authority.attestation: the revocation form {broker_id, revoked} "
                        "carries no attestation members")
    for member in sorted(required - body.keys()):
        errs.append(f"{name}: missing member {member!r}")
    for member in sorted(body.keys() - required - optional):
        errs.append(f"{name}: member {member!r} is not part of the closed {name} shape")
    return errs


def is_enroll_nonce(value) -> bool:
    """A protocol nonce: 16 random bytes as CANONICAL unpadded base64url — 22
    characters of the base64url alphabet with zero trailing pad bits, so one
    nonce has exactly one spelling and a padded or re-spelled copy is a
    different string (§17.2.1)."""
    return (isinstance(value, str) and len(value) == ENROLL_NONCE_CHARS
            and is_canonical_b64url(value))


def is_enroll_time(value) -> bool:
    """The RFC 3339 UTC profile the envelope already applies to a time: the
    Z-suffixed rendering, parsed (so a leap second, an impossible date and the
    unknown `-00:00` offset are all outside the domain)."""
    return (isinstance(value, str) and RFC3339_RE.fullmatch(value) is not None
            and parse_rfc3339(value) is not None)


def closed_set_problems(value, allowed, where: str, what: str) -> list[str]:
    """A member that is a non-empty SET drawn from a closed vocabulary: an array
    of unique members, each one in `allowed`. An empty array selects nothing and
    a repeat has no canonical form — the same argument the closed JSON domain
    makes about a repeated member name."""
    if not (isinstance(value, list) and value):
        return [f"{where} must be a non-empty array of {what}s from {sorted(allowed)}"]
    if not all(_in(member, allowed) for member in value):
        return [f"{where} must draw every member from the closed {what} set {sorted(allowed)}"]
    if len(set(value)) != len(value):
        return [f"{where} must not repeat a {what}: it is a SET, so a repeat has no meaning "
                "and no canonical form"]
    return []


def enroll_policy_problems(policy, where: str) -> list[str]:
    """The challenge's `policy` object: the negotiation input the client answers
    with a key, and the two switches that decide whether the enrollment needs a
    token or an authority decision. `allowed_algs` is a non-empty set drawn from
    the closed algorithm vocabulary, and each switch is a JSON boolean — a
    string `"true"` or a `1` is a value two implementations would read
    differently (§17.2.1)."""
    if not isinstance(policy, dict):
        return [f"{where} must be a JSON object"]
    problems: list[str] = []
    if "allowed_algs" in policy:
        problems.extend(closed_set_problems(policy["allowed_algs"], ENROLL_POLICY_ALGS,
                                            f"{where}.allowed_algs", "algorithm"))
    for flag in ENROLL_POLICY_FLAGS:
        if flag in policy and not isinstance(policy[flag], bool):
            problems.append(f"{where}.{flag}={policy[flag]!r} must be a JSON boolean: a string "
                            "or a 0/1 is not one")
    return problems


def enroll_value_problems(name: str, body) -> list[str]:
    """The CLOSED VALUE domains of one enrollment message (§17.2.1). The key set
    is the separate shape rule of `enroll_message_problems`; here every member
    that HAS a domain is checked against it, and the first problem this finds is
    what makes the exchange `message_malformed`."""
    if not isinstance(body, dict):
        return [f"{name}: the message body must be a JSON object"]
    problems: list[str] = []
    for member in ENROLL_NONCE_MEMBERS:
        if member in body and not is_enroll_nonce(body[member]):
            problems.append(f"{name}.{member}={body[member]!r} is not a nonce: "
                            f"{ENROLL_NONCE_BYTES} random bytes as canonical unpadded base64url "
                            f"({ENROLL_NONCE_CHARS} characters, zero trailing pad bits)")
    for member in ENROLL_ULID_MEMBERS:
        if member in body and not is_ulid(body[member]):
            problems.append(f"{name}.{member}={body[member]!r} must be a ULID (26 Crockford "
                            "base32 characters, §3.1)")
    for member in ENROLL_TIME_MEMBERS:
        if member in body and not is_enroll_time(body[member]):
            problems.append(f"{name}.{member}={body[member]!r} must be an RFC 3339 UTC "
                            "date-time")
    for member in ENROLL_COUNT_MEMBERS:
        if member in body and not (is_int(body[member]) and body[member] >= 1):
            problems.append(f"{name}.{member}={body[member]!r} must be an integer >= 1")
    if "actor_kind" in body and not _in(body["actor_kind"], ACTOR_KINDS):
        problems.append(f"{name}.actor_kind={body['actor_kind']!r} is outside the closed actor "
                        f"kinds {sorted(ACTOR_KINDS)}")
    if "allowed_kinds" in body:
        problems.extend(closed_set_problems(body["allowed_kinds"], ACTOR_KINDS,
                                            f"{name}.allowed_kinds", "actor kind"))
    if "decision" in body and not _in(body["decision"], ENROLL_DECISIONS):
        problems.append(f"{name}.decision={body['decision']!r} is outside the closed "
                        f"{sorted(ENROLL_DECISIONS)}")
    if "state" in body and not _in(body["state"], ENROLL_STATES):
        problems.append(f"{name}.state={body['state']!r} is outside the closed enrollment "
                        f"states {sorted(ENROLL_STATES)}")
    if "transport_credential" in body and not is_canonical_b64url(body["transport_credential"]):
        problems.append(f"{name}.transport_credential must be a non-empty canonical unpadded "
                        "base64url string: the protocol never inspects the material, but it "
                        "does have to be one value on the wire")
    if "host" in body:
        problems.extend(host_proposal_problems(body["host"], f"{name}.host"))
    if "policy" in body:
        problems.extend(enroll_policy_problems(body["policy"], f"{name}.policy"))
    return problems


def enroll_first_malformed(data: dict):
    """The FIRST message in transcript order carrying a member outside its closed
    value domain, as `(index, name, problem)` — or None.

    A message is checked together with the signed objects nested inside it that
    have a standalone message form (a `token`, a `broker_attestation`, a carried
    `result`): a nested artifact is held to the same domains as the message that
    carries it standalone. The `root_chain` links and the `attestation_status`
    are NOT re-checked here — their value rules are chain-resolution inputs and
    stay fixture-shape rules in `enroll_nested_problems`."""
    for name, body, _conn, index in enroll_entries(data):
        problems = enroll_value_problems(name, body)
        for path, signed in enroll_signed_objects(body):
            mapped = ENROLL_NESTED_SHAPES.get(_nested_member(path)) if path else None
            if mapped:
                problems.extend(f"{name}.{path}: {problem}"
                                for problem in enroll_value_problems(mapped, signed))
        if problems:
            return index, name, problems[0]
    return None


def _nested_member(path: str) -> str:
    """The member name a nested path ends in, without a list index."""
    return re.sub(r"\[\d+\]$", "", path.rsplit(".", 1)[-1])


def enroll_nested_problems(path: str, body: dict) -> list[str]:
    """The closed shape of a signed object nested inside a message. A nested
    object is checked as strictly as a standalone one: the whole point of the
    attestation being "byte-identical to its logged form" is that one shape
    serves both places (§17.2.1)."""
    member = _nested_member(path)
    if member == "root_chain":
        problems = []
        if body.keys() != ROOT_ROTATION_KEYS:
            problems.append(f"a root-rotation artifact is exactly {sorted(ROOT_ROTATION_KEYS)}, "
                            f"got {sorted(body)}")
            return problems
        if body["authority"] != "self":
            problems.append("a root rotation is signed by the CURRENT root over the authority "
                            "principal itself, so `authority` is 'self' (§17.2.3)")
        if not (is_int(body["key_epoch"]) and body["key_epoch"] >= 2):
            problems.append("a root-rotation artifact advances the authority principal's "
                            "key_epoch, so it is an integer >= 2")
        if not (isinstance(body["grace_until"], str)
                and RFC3339_RE.fullmatch(body["grace_until"])):
            problems.append("root-rotation grace_until must be an RFC 3339 UTC time")
        problems.extend(f"root-rotation new_key: {m} ({c})"
                        for c, m in KP.key_problems(body["new_key"]))
        if isinstance(body["new_key"], dict) \
                and not _in(body["new_key"].get("alg"), KP.AUTHORITY_ALGS):
            problems.append("a root key is ed25519: a client must verify the chain before any "
                            "algorithm negotiation (§17.2.1)")
        if not is_ulid(body["actor_id"]):
            problems.append("root-rotation actor_id (the domain authority principal) is a ULID")
        return problems
    if member == "attestation_status":
        problems = []
        if body.keys() != ATTESTATION_STATUS_KEYS:
            problems.append(f"an attestation status is exactly "
                            f"{sorted(ATTESTATION_STATUS_KEYS)}, got {sorted(body)}")
            return problems
        if not isinstance(body["revoked"], bool):
            problems.append("attestation_status.revoked is a boolean: `false` is the "
                            "non-revocation statement, `true` the revocation")
        if not (is_int(body["root_epoch"]) and body["root_epoch"] >= 1):
            problems.append("attestation_status.root_epoch names the root that issued it: an "
                            "integer >= 1 (the genesis root is epoch 1)")
        if not is_canonical_b64url(body["attestation_digest"]):
            problems.append("attestation_status.attestation_digest is "
                            "base64url(SHA-256(JCS(artifact minus sig))), unpadded: the digest "
                            "of the attesting artifact's SIGNED members, which is what makes "
                            "the status a statement about ONE attestation (§17.2.1)")
        return problems
    mapped = ENROLL_NESTED_SHAPES.get(member)
    return enroll_message_problems(mapped, body) if mapped else []


def enroll_signed_objects(body, path: str = ""):
    """Every signed object inside a message, outermost first. A challenge nests
    an authority-signed attestation and status; a request or proof nests the
    authority-signed token; a status response nests the broker-signed result."""
    if isinstance(body, dict):
        if any(field in body for field in ENROLL_SIG_FIELDS):
            yield path, body
        for member in sorted(body):
            yield from enroll_signed_objects(body[member], f"{path}.{member}" if path else member)
    elif isinstance(body, list):
        # A `root_chain` is a list of signed artifacts; each link is verified in
        # its own right and indexed so the walk can name it.
        for index, item in enumerate(body):
            yield from enroll_signed_objects(item, f"{path}[{index}]")


def check_enroll_signature(fid_name: str, name: str, path: str, body: dict, field: str,
                           by_key_id: dict, reason, errs: list[str],
                           candidate_ids: frozenset = frozenset()) -> None:
    """One signature: resolve the signer by the content-derived `key_id`, run the
    closed profile, and verify over the JCS form of the message MINUS the
    signature member (§17.2.4 and the signing rule of §17.2.1). The role that
    signed must be the role the protocol names, unless the fixture's
    `reject_reason` is exactly the failure that mismatch produces."""
    where = f"{name}{'.' + path if path else ''}.{field}"
    container = body[field]
    covered = {member: value for member, value in body.items() if member != field}
    expected_role = (ENROLL_NESTED_SIGNERS.get(_nested_member(path))
                     if path else ENROLL_SIGNERS.get((name, field)))
    if not (isinstance(container, dict) and isinstance(container.get("key_id"), str)):
        errs.append(f"{where}: a signature container is {{alg, key_id, value}}")
        return
    resolved = by_key_id.get(container["key_id"])
    if resolved is None:
        errs.append(f"{where}: key_id {container['key_id']!r} names no key in `keys`; a "
                    "transcript declares every key its signatures point at")
        return
    role, record = resolved
    acceptable = {expected_role}
    if expected_role == "candidate" and container["key_id"] in candidate_ids:
        # "The candidate key" is the key the EnrollRequest names, whatever the
        # transcript labels it: an enrollee presenting the broker's own attested
        # key signs its proof with it, and step 1 answers key_already_enrolled
        # (§17.2, §17.2.1) — a well-formed proof, not a wrong signer.
        acceptable.add(role)
    if expected_role == "broker":
        # EITHER delegated broker key is a broker signature; which one this
        # message must carry is the effective attestation's `broker_key` at its
        # own instant, recomputed in the verdict (§17.2.1, §17.2.3).
        acceptable |= ENROLL_BROKER_ROLES
    if expected_role == "authority":
        # Any root the chain can introduce; WHICH one is accepted at a given
        # instant is the clock rule's answer, recomputed in the verdict.
        acceptable |= ENROLL_ROOT_ROLES
        if name == "enrollment.decision":
            # A decision is signed by the domain root or by a currently attested
            # DELEGATED broker key — and by nothing else in v1 (§17.2.1).
            acceptable |= ENROLL_BROKER_ROLES
    if expected_role is not None and role not in acceptable:
        if not _enroll_mismatch_explained(expected_role, reason):
            errs.append(f"{where}: signed by the {role!r} key; §17.2.1 has the "
                        f"{expected_role!r} key sign it, and the fixture declares no "
                        "reject_reason that this mismatch produces")
    problems = KP.signature_problems(record, container, jcs(covered))
    if problems:
        codes = [code for code, _ in problems]
        # A deliberately wrong signer is the point of a proof_invalid /
        # broker_unanchored fixture; anything else is a broken transcript.
        if not (codes == ["signature_invalid"] and _enroll_mismatch_explained(expected_role, reason)):
            errs.append(f"{where}: {problems[0][1]} ({codes})")


def _enroll_mismatch_explained(expected_role, reason) -> bool:
    """A signature by the wrong key is exactly what four typed failures describe:
    an attestation that does not chain to the client's anchor
    (`broker_unanchored`), a token whose issuer is not the pinned authority
    (`token_invalid`), a decision by a principal with no authority over the
    subject (`authority_invalid`), and a proof not made by the candidate or
    pinned key (`proof_invalid`) — or a proof that never gets that far: the
    broker's own authority is checked BEFORE the proof signature, so a badly
    signed proof refused for lack of authority (`authority_invalid`) is
    refused without its signature ever being examined (§17.2.1)."""
    return ((expected_role == "authority"
             and reason in {"broker_unanchored", "token_invalid", "authority_invalid"})
            or (expected_role == "candidate" and reason in {"proof_invalid", "authority_invalid"}))


def enroll_state_walk_problems(states, data: dict, named: dict) -> list[str]:
    """The §17.2.1 state machine: a legal walk from `challenged`, consistent with
    the messages the transcript actually carries."""
    errs: list[str] = []
    if not (isinstance(states, list) and states):
        return ["`states` is the enrollment record's state sequence, a non-empty list"]
    for state in states:
        if not _in(state, ENROLL_STATES):
            errs.append(f"state {state!r} is not one of {sorted(ENROLL_STATES)}")
    if errs:
        return errs
    if states[0] != "challenged":
        errs.append(f"an enrollment record starts at 'challenged', not {states[0]!r}")
    for before, after in zip(states, states[1:]):
        legal = (ENROLL_EDGES.get(before, set())
                 | ({"expired"} if before in ENROLL_EXPIRED_FROM else set())
                 | ({"failed"} if before in ENROLL_FAILED_FROM else set()))
        if after not in legal:
            errs.append(f"{before!r} -> {after!r} is not an edge of the enrollment state "
                        f"machine (from {before!r}: {sorted(legal)})")
    for state in states[:-1]:
        if state in ENROLL_TERMINAL:
            errs.append(f"{state!r} is terminal but the walk continues past it")
    # Message / state agreement, both ways: a message implies its state and a
    # state that only a message can produce implies the message. A proof refused
    # for `session_mismatch` is the one exception — it answers a nonce the
    # connection it arrived on never held, so the broker refuses it before the
    # record is touched and the walk stays where it was (§17.2.1).
    refused_for_authority = _proof_refused_for_authority(data, named, states)
    for message_name, state in (("EnrollProof", "proof_received"),
                                ("EnrollPending", "pending")):
        if named.get(message_name) and state not in states \
                and data.get("reject_reason") != "session_mismatch" \
                and not (message_name == "EnrollProof" and refused_for_authority):
            errs.append(f"the transcript carries an {message_name} but never reaches "
                        f"{state!r}")
    # A proof refused for lack of the broker's own authority is refused before it
    # is received: `authority_invalid` is the first broker-side check, so it
    # consumes no nonce and moves no record, and the record stays `challenged`
    # (PROTOCOL.md §17.2.1, what a refusal writes).
    if refused_for_authority and states != ["challenged"]:
        errs.append("a proof refused with authority_invalid is refused before it is received: "
                    "the refusal writes nothing (no nonce consumed, no record moved), so the "
                    f"walk is ['challenged'], not {states}")
    if "committed" not in states and (named.get("EnrollResult")
                                      or _enroll_carried_result(named)):
        errs.append("an EnrollResult is delivered only at 'committed' (never at 'approved'), "
                    "but the walk never reaches it")
    if "approved" in states and not named.get("enrollment.decision"):
        errs.append("'approved' is reached only through a signed enrollment.decision by an "
                    "enrollment authority")
    # Every polled status must be a state the record actually walks, in order.
    seen = -1
    for response in named.get("EnrollStatusResponse", []):
        state = response.get("state")
        if not _in(state, ENROLL_STATES):
            errs.append(f"EnrollStatusResponse.state={state!r} is outside the closed vocabulary")
            continue
        if state not in states:
            errs.append(f"EnrollStatusResponse reports {state!r}, which is not in the "
                        "declared walk")
            continue
        position = states.index(state)
        if position < seen:
            errs.append(f"EnrollStatusResponse reports {state!r} after a later state: the "
                        "polled states follow the record's own order")
        seen = position
        if ("result" in response) != (state == "committed"):
            errs.append("an EnrollStatus response carries `result` exactly when its state is "
                        "'committed' (§17.2.1: never at 'approved', and no credential after "
                        "activation)")
    crash = data.get("crash_after")
    if crash is not None:
        if not _in(crash, ENROLL_STATES) or crash in ENROLL_TERMINAL:
            errs.append(f"crash_after={crash!r} must be a non-terminal enrollment state")
        elif crash not in states:
            errs.append(f"crash_after={crash!r} is not a state this transcript walks")
        elif not any(r.get("state") == crash for r in named.get("EnrollStatusResponse", [])):
            errs.append(f"a crash at {crash!r} is observable: EnrollStatus keeps answering "
                        f"{crash!r} until the record is re-driven and finalized")
    return errs


def _proof_refused_for_authority(data: dict, named: dict, states) -> bool:
    """True when the transcript's `authority_invalid` refuses the FIRST proof
    itself: a direct enrollment (no `EnrollPending`, no commit) whose proof reaches
    a broker with no effective attestation. Processing that proof is the commit,
    so the refusal is the first broker-side check and writes nothing."""
    return (data.get("reject_reason") == "authority_invalid"
            and bool(named.get("EnrollProof")) and not named.get("EnrollPending")
            and not named.get("EnrollResult") and not named.get("EnrollStatusResponse")
            and not (isinstance(states, list) and "committing" in states))


def _enroll_carried_result(named: dict) -> bool:
    return any("result" in r for r in named.get("EnrollStatusResponse", []))


def _instant(value):
    parsed = parse_rfc3339(value) if isinstance(value, str) else None
    return None if parsed is None else parsed[0]


def _exact(value):
    """An RFC 3339 instant as exact epoch seconds (a Fraction), fraction digits
    included: the record deadline is judged to the millisecond, `t < D` against
    `t >= D`, and `_instant` floors to whole seconds."""
    parsed = parse_rfc3339(value) if isinstance(value, str) else None
    if parsed is None:
        return None
    seconds, fraction = parsed[0], parsed[1]
    return Fraction(seconds) + (Fraction(int(fraction), 10 ** len(fraction)) if fraction else 0)


def _verify_signed(obj, record, field: str = "sig") -> bool:
    """One signed object against one `KeyRecord`, under the single signing rule:
    the signature covers the JCS form of the object MINUS the signature member."""
    if not (isinstance(obj, dict) and isinstance(record, dict) and isinstance(obj.get(field), dict)):
        return False
    covered = {name: value for name, value in obj.items() if name != field}
    return not KP.signature_problems(record, obj[field], jcs(covered))


def resolve_root_chain(challenge: dict, anchor, anchor_epoch: int, held_root, at,
                       errs: list[str]):
    """Walk the challenge's `root_chain` (§17.2.3) from the client's anchor.

    Each link is a portable root-rotation artifact signed by the root BEFORE it.
    The verifier's anchor state is the immutable genesis anchor plus the
    `(root, root_epoch)` PAIR it has upgraded to. The chain is verified in full
    from the genesis anchor — never from a suffix — and then bound to that pair:

    - a chain that ends BELOW the held epoch is the rollback a truncated chain
      would otherwise buy;
    - a chain that does not CONTAIN the held pair — no link at
      `key_epoch == anchor_epoch` introducing exactly `held_root` — is a
      different history. It may be signed perfectly and still be equivocation
      (two epoch-`n` rotations by the same root) or an unrelated domain's
      chain, and neither advances an anchor that already committed to one.

    Then the **clock rule** at instant `at`: before a link's `grace_until` the
    root it superseded is still accepted, at or after it only the successor is,
    while the rotation artifacts themselves always verify from their predecessor.

    Returns `(accepted_records, current_root, current_epoch, problem)`."""
    chain = challenge.get("root_chain")
    if not isinstance(chain, list):
        errs.append("`root_chain` is the (possibly empty) ordered list of root-rotation "
                    "artifacts since the domain's genesis (§17.2.1 step 2)")
        return [], None, None, None
    roots, epochs = [anchor], [1]
    for index, link in enumerate(chain):
        if not isinstance(link, dict) or link.keys() != ROOT_ROTATION_KEYS:
            return [], None, None, "broker_unanchored"
        # Signed by the root it succeeds — that is what makes the chain a chain.
        if not _verify_signed(link, roots[-1]):
            return [], None, None, "broker_unanchored"
        successor = link.get("new_key")
        if KP.key_problems(successor):
            return [], None, None, "broker_unanchored"
        if not (is_int(link.get("key_epoch")) and link["key_epoch"] > epochs[-1]):
            errs.append("a root_chain is ordered by strictly increasing key_epoch, every link "
                        "at key_epoch >= 2 (the genesis root is epoch 1)")
            return [], None, None, "broker_unanchored"
        roots.append(successor)
        epochs.append(link["key_epoch"])
    # A chain that ends BELOW the epoch the client already holds is a rollback.
    if epochs[-1] < anchor_epoch:
        return [], None, None, "broker_unanchored"
    # ...and one that does not PASS THROUGH the pair it holds is another history.
    if anchor_epoch > 1 and not any(link.get("key_epoch") == anchor_epoch
                                    and link.get("new_key") == held_root for link in chain):
        return [], None, None, "broker_unanchored"
    accepted = [roots[-1]]
    for index, link in enumerate(chain):
        grace = _instant(link.get("grace_until"))
        if grace is not None and at is not None and at < grace:
            accepted.append(roots[index])
    return accepted, roots[-1], epochs[-1], None


def attestation_digest(artifact) -> str | None:
    """`base64url(SHA-256(JCS(artifact minus sig)))`, unpadded — the digest of an
    attesting artifact's SIGNED members, which is exactly the preimage its own
    signature covers. A fresh `attestation_status` names the attestation it
    speaks about through this digest (§17.2.1)."""
    if not isinstance(artifact, dict):
        return None
    core = {name: value for name, value in artifact.items() if name != "sig"}
    try:
        raw = jcs(core)
    except TypeError:
        return None
    return base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).rstrip(b"=").decode("ascii")


def enroll_entries(data: dict) -> list:
    """The transcript's message entries, as `(name, body, conn, index)` — every
    well-formed one, in order. Entry members that are not `name`/`body` describe
    the DELIVERY (`conn`, `at`), not the signed message."""
    out = []
    messages = data.get("messages")
    for index, entry in enumerate(messages if isinstance(messages, list) else []):
        if not (isinstance(entry, dict) and _in(entry.get("name"), ENROLL_MESSAGES)
                and isinstance(entry.get("body"), dict)):
            continue
        conn = entry.get("conn")
        out.append((entry["name"], entry["body"],
                    conn if isinstance(conn, str) and conn else ENROLL_DEFAULT_CONN, index))
    return out


def enroll_action_instants(data: dict, exact: bool = False) -> list:
    """The broker's observation instant of every message ENTRY, in order
    (§17.2.1, action-local instants).

    A broker-signed message STATES its own — the issuance in a challenge's
    `broker_time`, proof processing in `EnrollPending.broker_time`, the commit in
    `EnrollResult.pinned_at` / `CredentialResult.issued_at`, the answer in
    `EnrollStatusResponse.broker_time`. Anything else takes the entry's `at`
    when it declares one, then the next broker-signed message's instant, and
    finally the transcript's `broker_time` — so a message the broker REFUSES,
    which no broker-signed message follows, is exactly the case `at` exists for.

    `exact` keeps the RFC 3339 fraction (a Fraction of epoch seconds) instead of
    flooring to whole seconds: a nonce is live through `t <= expires_at`, so one
    millisecond past it is already `challenge_expired`.
    """
    convert = _exact if exact else _instant
    messages = data.get("messages")
    entries = messages if isinstance(messages, list) else []
    stated: list = []
    for entry in entries:
        body = entry.get("body") if isinstance(entry, dict) else None
        member = ENROLL_ACTION_INSTANT.get(entry.get("name")) if isinstance(entry, dict) else None
        stated.append(convert(body.get(member)) if member and isinstance(body, dict) else None)
    fallback = convert(data.get("broker_time"))
    resolved: list = []
    for index, entry in enumerate(entries):
        if stated[index] is not None:
            resolved.append(stated[index])
            continue
        declared = convert(entry.get("at")) if isinstance(entry, dict) else None
        if declared is not None:
            resolved.append(declared)
            continue
        following = next((s for s in stated[index + 1:] if s is not None), None)
        resolved.append(following if following is not None else fallback)
    return resolved


def enroll_receipt_instants(data: dict) -> list:
    """The CLIENT's clock when it received each entry, in order (§17.2.1, two
    clocks). A broker → client entry may state its own with `received_at`;
    everything else takes the transcript's `client_time`. The skew comparison and
    the client-side window and freshness checks of a bootstrap-carrying message
    are judged at ITS receipt, not at one transcript-wide client instant — a
    client that recovers a result minutes later reads the renewed attestation
    against the clock it holds THEN."""
    default = _instant(data.get("client_time"))
    messages = data.get("messages")
    out = []
    for entry in messages if isinstance(messages, list) else []:
        declared = _instant(entry.get("received_at")) if isinstance(entry, dict) else None
        out.append(default if declared is None else declared)
    return out


def enroll_presented_attestations(data: dict) -> list:
    """The attestations the broker PRESENTED on the wire, in transcript order and
    without repeats — the ONLY authority history a client has (§17.2.3).

    A client judges every broker action of an exchange against the attestations
    the broker put in that exchange's bootstrap-carrying messages
    (`EnrollHelloResult`, `EnrollChallenge`, `CredentialChallenge`,
    `EnrollStatusChallenge`), each verified against the anchor at receipt. Two
    messages that carry the SAME artifact — the off-host preflight and the
    challenge that repeats it verbatim — present ONE attestation, so repeating an
    artifact can never manufacture the equal-`not_before` ambiguity of
    `effective_attestation` step 4."""
    seen: set = set()
    out: list = []
    for name, body, _conn, _index in enroll_entries(data):
        if name not in ENROLL_BOOTSTRAP:
            continue
        artifact = body.get("broker_attestation")
        digest = attestation_digest(artifact) if isinstance(artifact, dict) else None
        if digest is not None and digest not in seen:
            seen.add(digest)
            out.append(artifact)
    return out


def enroll_broker_actions(data: dict, derived_commit=None) -> list:
    """Every broker ACTION the transcript states, as `(name, instant, on_wire)`
    in transcript order (§17.2.1, action-local instants).

    The actions are challenge issuance (`broker_time`, every challenge kind),
    `EnrollPending.broker_time`, the commit (`EnrollResult.pinned_at` —
    including a result carried inside an `EnrollStatusResponse`, which is how a
    pending enrollment recovered through a status exchange states it — and
    `CredentialResult.issued_at`) and `EnrollStatusResponse.broker_time`. A
    commit the broker REFUSES delivers no result, so no broker-signed message
    carries its instant: the caller passes it as `derived_commit`. A transcript
    that models no commit at all — a standalone recovery poll only READS a record
    committed on an earlier connection — passes none.

    `on_wire` marks an action whose instant the client can read off a message it
    RECEIVED. Those are the ones a client refuses on its own — authority is
    verifiable from the wire — while an instant that only the delivery states is
    the broker refusing its own action before it writes."""
    out: list = []
    messages = data.get("messages")
    entries = messages if isinstance(messages, list) else []
    for name, body, _conn, index in enroll_entries(data):
        member = ENROLL_ACTION_INSTANT.get(name)
        if member is not None:
            out.append((name, _instant(body.get(member)), name in ENROLL_BROKER_TO_CLIENT))
        if name == "EnrollStatusResponse" and isinstance(body.get("result"), dict):
            out.append(("EnrollResult", _instant(body["result"].get("pinned_at")), True))
        # A message that ANSWERS a broker nonce and states the instant the broker
        # processes it (`at`) is a broker action in its own right: a replay or a
        # late proof reaches a broker whose authority is judged at THAT instant,
        # first of all its checks (PROTOCOL.md §17.2.1, check order).
        if name in ENROLL_NONCE_B_ANSWERS and isinstance(entries[index], dict) \
                and "at" in entries[index]:
            out.append(("processing", _instant(entries[index]["at"]), False))
    if derived_commit is not None:
        out.append(("commit", derived_commit, False))
    return out


def enroll_broker_signed(data: dict) -> list:
    """Every BROKER-SIGNED object the transcript carries, as
    `(name, obj, instant, bootstrap)` in transcript order (§17.2.1, the relational
    checks).

    Each one is signed for the action it reports and is therefore bound to a
    single key: a bootstrap-carrying message to the `broker_key` of the
    attestation IT presents, and every other one — `EnrollPending`,
    `EnrollResult` (the one a status response carries included, at its OWN
    `pinned_at`), `EnrollStatusResponse`, `CredentialResult` — to the
    `broker_key` of the presented attestation EFFECTIVE at its instant. A
    superseded key therefore signs nothing the client accepts, and the union of
    the keys seen anywhere in the exchange authenticates nothing."""
    out: list = []
    for name, body, _conn, _index in enroll_entries(data):
        member = ENROLL_ACTION_INSTANT.get(name)
        if member is not None and isinstance(body.get("broker_sig"), dict):
            out.append((name, body, _instant(body.get(member)), name in ENROLL_BOOTSTRAP))
        carried = body.get("result") if name == "EnrollStatusResponse" else None
        if isinstance(carried, dict) and isinstance(carried.get("broker_sig"), dict):
            out.append(("EnrollResult", carried, _instant(carried.get("pinned_at")), False))
    return out


def enroll_instant_of(data: dict, names) -> tuple:
    """The instant of the FIRST entry named in `names`, and whether one exists."""
    instants = enroll_action_instants(data)
    messages = data.get("messages")
    for index, entry in enumerate(messages if isinstance(messages, list) else []):
        if isinstance(entry, dict) and _in(entry.get("name"), names):
            return instants[index], True
    return None, False


def enroll_commit_scope(data: dict) -> tuple:
    """`(proof_at, commit_at, derived_commit)` for one transcript (§17.2.1,
    action-local instants).

    A direct enrollment processes the proof and commits in ONE action, so both
    resolve to the proof entry's instant; a pending one processes the proof at
    `EnrollPending.broker_time` and commits later, where its result is pinned —
    in its own `EnrollResult`, or in the one a status response carries when the
    result is recovered through a status exchange — or, for a commit the broker
    refuses, where the decision entry says `at`.

    `derived_commit` is the commit instant the authority gate must weigh ON TOP
    of the message-stated actions: it is set only when the transcript models a
    commit that NO broker-signed message carries. A standalone recovery poll
    models none — it only reads a record that committed on an earlier
    connection — so it gets `None` and no phantom commit is gated."""
    broker_time = _instant(data.get("broker_time"))
    proof_at, has_proof = enroll_instant_of(data, {"EnrollProof", "CredentialProof"})
    commit_at, has_commit_message = enroll_commit_instant(data)
    has_commit = has_commit_message
    if not has_commit:
        commit_at, has_commit = enroll_instant_of(data, {"enrollment.decision"})
    if not has_commit:
        commit_at = proof_at if has_proof else broker_time
    if not has_proof:
        proof_at = broker_time
    derived = commit_at if (has_commit or has_proof) and not has_commit_message else None
    return proof_at, commit_at, derived


def enroll_commit_instant(data: dict) -> tuple:
    """The instant of the COMMIT, and whether a broker-signed message states it.

    The commit is stated by the result the broker delivers — an `EnrollResult` /
    `CredentialResult` entry, or the `result` a status response carries when a
    pending enrollment's result is recovered through a status exchange. A commit
    the broker refuses delivers none, and the caller falls back to the instant of
    the action that would have performed it."""
    for name, body, _conn, _index in enroll_entries(data):
        if name in ("EnrollResult", "CredentialResult"):
            return _instant(body.get(ENROLL_ACTION_INSTANT[name])), True
        if name == "EnrollStatusResponse" and isinstance(body.get("result"), dict):
            return _instant(body["result"].get("pinned_at")), True
    return None, False


def enroll_session_mismatch(data: dict):
    """The first message that answers a broker nonce on a connection OTHER than
    the one it was issued on, as `(index, name)` — or None (§17.2.1, session
    binding). A `nonce_b` is bound to the `conn` of the message that issued it;
    an answer elsewhere is refused and yields nothing, and the nonce stays
    unconsumed for the connection it belongs to."""
    bound: dict = {}
    for name, body, conn, index in enroll_entries(data):
        nonce_b = body.get("nonce_b")
        if not isinstance(nonce_b, str):
            continue
        if name in ENROLL_NONCE_B_ISSUERS:
            bound.setdefault(nonce_b, conn)
        elif name in ENROLL_NONCE_B_ANSWERS:
            issued_on = bound.get(nonce_b)
            if issued_on is not None and issued_on != conn:
                return index, name
    return None


ENROLL_REQUESTS = {"EnrollRequest", "HostEnrollRequest", "CredentialRequest",
                   "EnrollStatusRequest"}


def enroll_unpreflighted_request(data: dict):
    """Off-host, the first REQUEST that travels on a connection whose own
    preflight has not completed, as `(index, name)` — or None (§17.2.1, server
    authentication). The preflight binds exactly the connection it ran on: an
    `EnrollHelloResult` authenticates the connection its `EnrollHello` was sent
    on, and every request — a first enrollment, a host enrollment, a
    re-issuance, a status recovery — crosses only such a connection. A later
    connection needs its own fresh preflight before any token, request or
    credential crosses it, and the broker refuses a request on an
    unauthenticated connection with `session_mismatch` before it examines
    anything else about the request; nothing is written."""
    if data.get("channel") != "offhost":
        return None
    hello_on: set = set()
    authenticated: set = set()
    for name, _body, conn, index in enroll_entries(data):
        if name == "EnrollHello":
            hello_on.add(conn)
        elif name == "EnrollHelloResult":
            if conn in hello_on:
                authenticated.add(conn)
        elif name in ENROLL_REQUESTS and conn not in authenticated:
            return index, name
    return None


def broker_authority_problem(attestations, broker_id, at):
    """The broker's own authority at ONE instant (§17.2.1 check order, §17.2.3):
    the effective attestation selected at `at` — from the attestations the broker
    PRESENTED in this exchange, and from nothing else — must exist and be
    unexpired there, `not_before <= at <= valid_until`, or the broker-side action
    that instant belongs to is refused with `authority_invalid`. Selecting at the
    instant of the action is what lets a RENEWAL (the same `broker_key` over a
    later window) carry an exchange across an expiry boundary, and requiring the
    renewal to be ON THE WIRE is what makes the rule checkable by the client: a
    broker never relies on an attestation the client has not seen."""
    if not attestations or at is None:
        return None
    current, _why = effective_attestation(attestations, broker_id, at)
    if current is None:
        return "authority_invalid"
    not_before = _instant(current.get("not_before"))
    valid_until = _instant(current.get("valid_until"))
    if not_before is None or valid_until is None or not not_before <= at <= valid_until:
        return "authority_invalid"
    return None


PIN_BEFORE_KEYS = {"actor_id", "key_epoch", "key", "actor_kind", "delegation", "state",
                   "history_key", "history_epoch"}
PIN_BEFORE_REQUIRED = {"actor_id", "key_epoch", "key", "actor_kind", "delegation"}


def pin_before_problems(data: dict) -> list[str]:
    """`pin_before` is a STORE-REALIZABLE snapshot of the pin store
    (REFERENCE.md §9.3): while `pinned` the current `key` is present and no
    `history_key` is needed; while `suspended` or `retired` the current key is
    NULL and `history_key` carries the pin_history row the responder verifies
    against; and because a suspension or retirement revokes every credential of
    the subject in the same transaction (PROTOCOL.md §17.2), no credential of
    the subject may be `active` in `credentials_before`."""
    pin = data.get("pin_before")
    if pin is None:
        return []
    if not isinstance(pin, dict) or set(pin) - PIN_BEFORE_KEYS or PIN_BEFORE_REQUIRED - set(pin):
        # `actor_id` is REQUIRED: the credential rule below matches ledger rows on
        # it, so a snapshot without one would switch the rule off by omission
        return [f"pin_before carries {sorted(PIN_BEFORE_REQUIRED)} (+ optional "
                f"{sorted(PIN_BEFORE_KEYS - PIN_BEFORE_REQUIRED)})"]
    if not isinstance(pin.get("actor_id"), str) or not pin["actor_id"]:
        return ["pin_before.actor_id is the subject's actor.id — the credential rule matches ledger rows on it"]
    errs = []
    state = pin.get("state", "pinned")
    if state not in PIN_STATES:
        return [f"pin_before.state={state!r} is not one of {sorted(PIN_STATES)}"]
    if state == "pinned":
        if not isinstance(pin.get("key"), dict):
            errs.append("pin_before: a pinned subject carries its current key")
        else:
            errs.extend(_pin_key_material_problems(data, pin["key"], "pin_before.key"))
        if "history_key" in pin or "history_epoch" in pin:
            errs.append("pin_before: history_key / history_epoch are carried only while suspended or retired")
    else:
        # The verifier row is the pin_history row at the subject's LAST KEY-BEARING
        # epoch (REFERENCE.md §9.3, §17.7): a revocation advances key_epoch without
        # writing one, so the state epoch is at least 2 (epoch 1 is the genesis)
        # and the history epoch lies strictly below it.
        ke, he = pin.get("key_epoch"), pin.get("history_epoch")
        if not (isinstance(ke, int) and not isinstance(ke, bool) and ke >= 2):
            errs.append(f"pin_before: a {state} subject is at key_epoch >= 2 — epoch 1 is the "
                        "genesis pin, and the revocation that suspended or retired it advanced the epoch")
        if not (isinstance(he, int) and not isinstance(he, bool) and he >= 1):
            errs.append(f"pin_before: a {state} subject carries history_epoch — the epoch of the "
                        "pin_history row (genesis or a rotation) its messages are verified against")
        elif isinstance(ke, int) and not isinstance(ke, bool) and he >= ke:
            errs.append(f"pin_before: history_epoch {he} must lie below key_epoch {ke} — a revocation "
                        "advances the epoch without a key-bearing row")
        if pin.get("key") is not None:
            errs.append(f"pin_before: the current key is NULL while {state} (REFERENCE.md §9.3); "
                        "the verification key travels as history_key")
        if not isinstance(pin.get("history_key"), dict):
            errs.append(f"pin_before: a {state} subject carries history_key — the pin_history row "
                        "at its epoch that its messages are verified against")
        else:
            errs.extend(_pin_key_material_problems(data, pin["history_key"], "pin_before.history_key"))
        for row in data.get("credentials_before") or []:
            if isinstance(row, dict) and row.get("actor_id") == pin.get("actor_id") \
                    and row.get("state") == "active":
                errs.append(f"credentials_before: {row.get('credential_id')!r} is active while the "
                            f"subject is {state} — a suspension or retirement revokes every "
                            "credential of the subject in the same transaction (§17.2)")
    return errs


def _pin_key_material_problems(data: dict, record, where: str) -> list[str]:
    """The key a pin snapshot carries is the persisted KeyRecord — the closed
    `{alg, key_id, public_key}` profile of §17.2.4 with the content-derived
    `key_id` — and it is the SAME material the transcript's signatures are
    verified against: the declared key of `keys` with that `key_id` must be
    this record, member for member. A snapshot that names a key_id with other
    (or no) material would let a state record and the verifier disagree."""
    errs = [f"{where}: {message} ({code})" for code, message in KP.key_problems(record)]
    if errs:
        return errs
    declared = [rec for rec in (data.get("keys") or {}).values()
                if isinstance(rec, dict) and rec.get("key_id") == record.get("key_id")]
    if not declared:
        return [f"{where}: key_id {record.get('key_id')!r} names no key in `keys`; the state "
                "record and the verifier hold the same material"]
    if any(rec != record for rec in declared):
        return [f"{where}: differs from the declared key {record.get('key_id')!r} in `keys`; "
                "the state record and the verifier hold the same material, member for member"]
    return []


def _pin_state_refusal(pin: dict, errs: list[str], scope: dict | None):
    """Step 11 of the normative order — the subject's pin state at the COMMIT step,
    PER MESSAGE (PROTOCOL.md §17.2; REFERENCE.md §17.7): a retired subject is
    `actor_retired` for every exchange about it; a suspended one is
    `principal_suspended` for every exchange about an existing subject — host
    enrollment, credential re-issuance AND the status poll, which the protocol
    lists with them: each needs the CURRENT pin to prove with, and a suspended
    subject has none. Every refusal writes nothing."""
    if not pin:
        return None
    state = pin.get("state", "pinned")
    if state not in PIN_STATES:
        errs.append(f"pin_before.state={state!r} is not one of {sorted(PIN_STATES)}")
        return None
    if state == "pinned":
        return None
    if scope is not None:
        scope["record_unchanged"] = True
    return "actor_retired" if state == "retired" else "principal_suspended"


def derive_enrollment_verdict(data: dict, named: dict, errs: list[str], scope: dict | None = None):
    """Recompute the typed outcome of the exchange from the messages and the
    declared broker state, in the **normative** order of §17.2.1 (so a
    multiply-invalid request yields one code everywhere). Returns the
    `reject_reason` the broker — or, for the bootstrap checks, the client — must
    produce, or None when the transcript commits. `scope`, when given, is filled
    with `record_unchanged` for a refusal that does not touch the enrollment
    record even though its CODE is not always record-unchanged (a poll refused
    with `challenge_expired`), and with `client_decided` for an
    `authority_invalid` the CLIENT reaches on its own, against an instant the
    broker stated in a message the client received.

    **Two clocks.** The client judges the skew, the attestation window, the
    status age and root acceptance by its clock at the RECEIPT of each
    bootstrap-carrying message; the broker judges the challenge and token
    expiries, its own root acceptance and — the same attestation window, at the
    other instants — its own AUTHORITY to act, by its own clock.

    **Action-local instants.** The broker's clock is not ONE instant: every
    broker-side check is judged at the instant of the action that performs it —
    the issuance for the skew comparison, the PROOF-PROCESSING instant for the
    challenge and token expiries and for the roots the token's issuer is
    weighed against, the COMMIT instant for the decision signer's authority and
    for the broker's own authority to commit, and the ANSWER instant for a
    status response (§17.2.1).

    **Authority is verifiable from the wire.** The authority history a broker
    action is weighed against is exactly the set of attestations the broker
    PRESENTED in this exchange's bootstrap-carrying messages, each verified
    against the anchor at receipt — there is no transcript-level history, because
    a client holds none (§17.2.3). Every broker signature is bound to ONE key
    that way: a bootstrap-carrying message to the `broker_key` it presents
    itself, every other broker-signed message to the `broker_key` of the
    attestation effective at ITS instant, and an `enrollment.decision` by a
    delegated key to the one effective at the COMMIT. The union of the keys seen
    anywhere in the exchange authenticates nothing.

    **The held root pair advances within the exchange.** Each bootstrap-carrying
    message that passes its anchor checks moves the client's `(root, root_epoch)`
    to that chain's end, and the NEXT one is resolved against the moved pair — so
    a later chain that ends below it is the same rollback a later exchange's would
    be, while an identical or forward-only chain passes (§17.2.1)."""
    # The broker-side action instants this transcript models (`enroll_commit_scope`).
    proof_at, commit_at, derived_commit = enroll_commit_scope(data)
    max_age = data.get("attestation_status_max_age", 86400)
    max_skew = data.get("max_clock_skew", 300)
    keys = data.get("keys") or {}
    anchor = keys.get(data.get("anchor"))
    anchor_epoch = data.get("client_anchor_epoch", 1)
    # The client's anchor state is a PAIR: the immutable genesis anchor and the
    # (root, root_epoch) it upgraded to. The BROKER-side resolutions below are
    # bound to the pair the client OPENED the exchange holding — the client's and
    # the broker's clocks disagree about WHICH roots are current, never about
    # which history the client is on — while the client's own pair advances
    # message by message (`held_epoch` / `held_root` in the loop).
    opening_root = keys.get(data.get("client_current_root")) if anchor_epoch > 1 else None
    held_epoch, held_root = anchor_epoch, opening_root

    # 0. Value domains are closed, and they come FIRST in the normative order: a
    # member outside its domain is refused by whichever side receives the
    # message, before any clock is compared (§17.2.1).
    if enroll_first_malformed(data) is not None:
        return "message_malformed"

    # 0b. Off-host, the preflight binds the connection it ran on: a request on a
    # connection with no completed preflight of its own is refused before
    # anything else about it is examined — no token, request or credential
    # crosses an unauthenticated connection, and a later connection needs a
    # fresh preflight (§17.2.1, server authentication). Nothing is written.
    if enroll_unpreflighted_request(data) is not None:
        if scope is not None:
            scope["record_unchanged"] = True
        return "session_mismatch"

    challenge = (named.get("EnrollChallenge") or named.get("CredentialChallenge") or [None])[0]
    # Every BOOTSTRAP-CARRYING message, in transcript order. Off-host the client
    # authenticates the TLS peer from its anchor BEFORE any secret crosses the
    # channel, so the anchor checks run on the preflight answer and the challenge
    # repeats the attestation so the transcript stays self-contained; a status
    # challenge carries the trio in its own right, which is how a RENEWED
    # attestation reaches a client recovering a result later (§17.2.1).
    receipts = enroll_receipt_instants(data)
    bootstraps = [(name, body, index) for name, body, _conn, index in enroll_entries(data)
                  if name in ENROLL_BOOTSTRAP]
    # The PRIMARY bootstrap opens the exchange: it names the domain and the chain
    # the broker-side root resolutions are read from.
    primary = bootstraps[0][1] if bootstraps else None
    domain, accepted_broker, accepted_commit = None, [], []
    # 1-3. The client's own checks, run on EACH bootstrap-carrying message at the
    # instant IT was received — the same §17.2.1 anchor checks, whichever message
    # carries them — and against the `(root, root_epoch)` pair the PREVIOUS one
    # left it holding.
    for name, body, index in bootstraps:
        received = receipts[index]
        # 0. The two clocks must be close enough to compare anything at all.
        stated = _instant(body.get("broker_time"))
        if stated is None or received is None:
            errs.append("a challenge carries the broker's own `broker_time`, and the "
                        "transcript (or the entry's `received_at`) the client's clock at "
                        "receipt; both are RFC 3339 UTC")
        elif abs(received - stated) > max_skew:
            return "clock_skew"

        # 1. Upgrade the anchor from the chain, at THIS message's receipt —
        # against the pair the client holds NOW, which the previous
        # bootstrap-carrying message of this same exchange may already have
        # advanced (§17.2.1, client anchor state).
        accepted, current_root, current_epoch, problem = resolve_root_chain(
            body, anchor, held_epoch, held_root, received, errs)
        if problem is not None:
            return problem

        # 2. What the client decides holding only its (upgraded) anchor.
        att, status = body.get("broker_attestation"), body.get("attestation_status")
        if body is primary:
            domain = att.get("domain") if isinstance(att, dict) else None
        if not isinstance(att, dict) or _sig_key_id(att) not in _ids(accepted):
            return "broker_unanchored"
        # Off-host, the attested delegated key IS the broker's TLS identity key:
        # a relay that terminates TLS presents another key and is refused before
        # a token or a credential ever crosses the channel.
        if data.get("channel") == "offhost" \
                and (att.get("broker_key") or {}).get("public_key") != data.get("tls_key"):
            return "broker_unanchored"
        if att.get("broker_id") != body.get("broker_id"):
            return "broker_unanchored"        # an attestation for another broker
        if att.get("revoked") is True:
            # The revocation form attests no key at all, so it is read before the
            # message's own signature can be bound to one.
            return "attestation_revoked"
        # This message's OWN `broker_sig` is what the attestation it presents
        # authenticates: a bootstrap-carrying message carries its key with it, so
        # it is verified against THAT `broker_key` and against no other — never
        # against a key some earlier message of the exchange presented, which is
        # exactly how a superseded key would keep signing (§17.2.1, relational
        # checks; §17.2.3).
        if _sig_key_id(body, "broker_sig") != (att.get("broker_key") or {}).get("key_id"):
            return "broker_unanchored"
        not_before, valid_until = _instant(att.get("not_before")), _instant(att.get("valid_until"))
        if received is None or not_before is None or valid_until is None:
            errs.append("the attestation window and the client's receipt instant must be "
                        "RFC 3339 UTC times")
        elif not not_before <= received <= valid_until:
            return "attestation_stale"
        if not isinstance(status, dict):
            return "attestation_stale"
        # 3. Chain completeness: the status names the epoch the chain must end
        # at, and is signed by the root AT that epoch — the current one. A
        # truncated chain therefore cannot pass a status the current root issued.
        if status.get("root_epoch") != current_epoch:
            return "broker_unanchored"
        if _sig_key_id(status) != (current_root or {}).get("key_id"):
            return "broker_unanchored"
        # 3a. The client's status checks are RELATIONAL before they are read as
        # evidence: the status must be about this broker, and about the
        # attestation actually presented. A status naming another artifact — a
        # superseded attestation of the same broker included — proves nothing
        # about this one and counts as ABSENT, whether it says `revoked: true` or
        # `false`: a revocation of B is not a revocation of A. Both are
        # `attestation_stale`, not `broker_unanchored`, because the presented
        # attestation chains to the anchor perfectly well; what is missing is a
        # current statement about IT.
        if status.get("broker_id") != body.get("broker_id"):
            return "attestation_stale"
        if status.get("attestation_digest") != attestation_digest(att):
            return "attestation_stale"
        if status.get("revoked") is True:
            return "attestation_revoked"
        issued = _instant(status.get("issued_at"))
        if issued is None or received is None or not 0 <= received - issued <= max_age:
            # A FUTURE-dated status is as stale as an old one.
            return "attestation_stale"
        # Only NOW — the chain verified, the attestation anchored and vouched for
        # — does the client advance its pair to this chain's end, and it holds
        # that pair for the rest of the exchange as it would across exchanges: the
        # next bootstrap-carrying message is resolved against it, so a later chain
        # that ends below it is a rollback (§17.2.1, client anchor state).
        held_epoch, held_root = current_epoch, current_root

    presented = enroll_presented_attestations(data)
    if primary is not None:
        # The broker's own root acceptance: the same clock rule at the instants
        # of the actions that CONSUME an answer — the token's issuer is weighed
        # at proof processing, the decision signer's roots at the commit. Both
        # read the PRIMARY chain against the pair the client opened the exchange
        # holding: what the broker's clock changes is which roots are current,
        # never which history the client is on.
        accepted_broker, _r, _e, problem = resolve_root_chain(
            primary, anchor, anchor_epoch, opening_root, proof_at, errs)
        if problem is not None:
            return problem
        accepted_commit, _r, _e, problem = resolve_root_chain(
            primary, anchor, anchor_epoch, opening_root, commit_at, errs)
        if problem is not None:
            return problem
        # Every OTHER broker-signed message — the bootstrap-carrying ones were
        # bound to their own presented key above — verifies against the
        # `broker_key` of the attestation EFFECTIVE at its own instant, selected
        # among the presented set (§17.2.3). Not the union of the keys seen in
        # the exchange: a key a later activation superseded still appears in that
        # union, and accepting it would let a broker keep signing with a key its
        # own authority has replaced. A RENEWAL under the same `broker_key` is
        # unaffected — it names the same key — while a REKEY carries the exchange
        # only if each action is signed by the key effective at it. Where no
        # attestation is effective at all there is no key to bind to, and the
        # authority gate below refuses that action in its own right.
        for _name, signed, at, bootstrap in enroll_broker_signed(data):
            if bootstrap:
                continue
            current, _why = effective_attestation(presented, primary.get("broker_id"), at)
            if current is None:
                continue
            if _sig_key_id(signed, "broker_sig") != (current.get("broker_key") or {}).get("key_id"):
                return "broker_unanchored"

        # 4. The BROKER's own authority, at the instant of EACH action it
        # performs (§17.2.1 check order): issuing a challenge — the status
        # challenge included — retaining a proof pending, committing or applying
        # a decision, answering a poll. Each requires the broker's EFFECTIVE
        # attestation, selected AT that instant from the attestations the broker
        # PRESENTED in this exchange, to be unexpired there. The client's window
        # check above is the OTHER clock, not a substitute: an attestation can
        # still be live for a client at its receipt instant and already be dead
        # at the instant the broker commits. (A transcript with no bootstrap
        # message presents no attestation, so its broker-side actions state no
        # authority to judge.)
        for _action, at, on_wire in enroll_broker_actions(data, derived_commit):
            problem = broker_authority_problem(presented, primary.get("broker_id"), at)
            if problem is not None:
                # The client judges an instant it can READ off a message it
                # received, and aborts on its own; an instant only the delivery
                # states is the broker refusing its own action before it writes.
                if scope is not None and on_wire:
                    scope["client_decided"] = True
                return problem

    # 4. Proof signature. The `EnrollProof` answering a `HostEnrollRequest`
    # carries the PINNED record's actor_kind and key; a `CredentialProof` has
    # neither and is bound through its `actor_id` — its `sig.key_id` must be
    # that pin's current key. An `EnrollStatus` is judged here too: a poll is a
    # PROOF OF KEY POSSESSION over the broker's nonce, so a poll not signed by
    # the candidate key — which, for a committed record, IS the pinned key — is
    # the same typed `proof_invalid`, and no new code is needed. It is refused
    # before the connection is even considered, and it only ever READS the
    # record, so the record is left exactly as it was.
    request = (named.get("EnrollRequest") or [None])[0]
    # a re-issuance judges the pin the COMMIT step reads, which an authority
    # revision between the challenge and the proof may have moved (`pin_at_commit`)
    pin = data.get("pin_at_commit") or data.get("pin_before") or {}
    # While pinned the current key verifies a message; while suspended or retired
    # the CURRENT key columns are NULL (REFERENCE.md §9.3) and the responder
    # verifies against the pin_history row at the subject's epoch — carried as
    # `history_key` — so a well-signed proof reaches the commit step and is
    # refused there by the subject-state rule, never as proof_invalid.
    pinned = pin.get("key") if pin.get("state", "pinned") == "pinned" else pin.get("history_key")
    first_enrollment = bool(request)
    for poll in named.get("EnrollStatus", []):
        expected_key = request.get("key") if request else pinned
        if isinstance(expected_key, dict) and _sig_key_id(poll) != expected_key.get("key_id"):
            if scope is not None:
                scope["record_unchanged"] = True
            return "proof_invalid"
    spent_pairs: set = set()
    for proof in named.get("EnrollProof", []):
        expected_key = request.get("key") if request else pinned
        pair = (proof.get("nonce_c"), proof.get("nonce_b"))
        # a message under an ALREADY-SPENT nonce settles nothing: the first
        # presentation's effects stand whatever code the repeat earns (§17.2.1)
        if pair in spent_pairs and scope is not None:
            scope["record_unchanged"] = True
        spent_pairs.add(pair)
        if isinstance(expected_key, dict) and _sig_key_id(proof) != expected_key.get("key_id"):
            return "proof_invalid"
        if not first_enrollment and (proof.get("actor_kind") != pin.get("actor_kind")
                                     or proof.get("key") != pinned):
            return "proof_invalid"
    for proof in named.get("CredentialProof", []):
        if not isinstance(pinned, dict) or _sig_key_id(proof) != pinned.get("key_id"):
            return "proof_invalid"
        if proof.get("actor_id") != pin.get("actor_id"):
            return "proof_invalid"

    # 4b. Session binding: a broker nonce is answered only on the connection it
    # was issued on. It sits right after the proof signature — the signature is
    # what makes the message a candidate answer at all — and covers every
    # nonce-answering message, so a status poll is judged in the same order:
    # value domains -> candidate signature -> session binding -> the nonce.
    if enroll_session_mismatch(data) is not None:
        if scope is not None:
            scope["record_unchanged"] = True
        return "session_mismatch"

    # 5. Challenge expiry, at the instant the PROOF is processed — the action
    # that consumes the challenge — not at the instant it was issued.
    # Every presentation is judged at ITS OWN processing instant, against the
    # challenge its nonce_b was issued by: a late REPLAY of a settled proof is
    # challenge_expired before it is ever a replay (§17.2.1, check order), and,
    # as a message under a spent nonce, it settles nothing.
    if challenge is not None:
        issuers = {c.get("nonce_b"): c for kind in ("EnrollChallenge", "CredentialChallenge")
                   for c in named.get(kind, [])}
        instants_by_entry = enroll_action_instants(data, exact=True)
        deadline = _exact(data.get("record_expires_at"))
        seen_pairs: set = set()
        for name, body, _conn, index in enroll_entries(data):
            if name not in ("EnrollProof", "CredentialProof"):
                continue
            issuer = issuers.get(body.get("nonce_b"), challenge)
            expires = _exact(issuer.get("expires_at"))
            at = instants_by_entry[index]
            pair = (body.get("nonce_c"), body.get("nonce_b"))
            repeat = pair in seen_pairs
            seen_pairs.add(pair)
            # The RECORD deadline is judged before the proof is processed
            # (REFERENCE.md §17.7: every message that reads a record checks D
            # first): a FIRST EnrollProof observed at t >= D finds the record
            # expired, whatever its nonce window still says. Nothing is
            # written but the record's own expiry (no pin, no token use, no
            # credential), and the refusal is `challenge_expired`: the
            # challenge an expired record issued is dead with it.
            if name == "EnrollProof" and not repeat and deadline is not None \
                    and at is not None and at >= deadline:
                if scope is not None:
                    scope["record_expired"] = True
                return "challenge_expired"
            if expires is None or (at is not None and at > expires) \
                    or body.get("expires_at") != issuer.get("expires_at"):
                if repeat and scope is not None:
                    scope["record_unchanged"] = True
                return "challenge_expired"

    # 6. The identical retry, then the replay. A `CredentialProof` re-sent
    # byte-identically inside the challenge's window is answered from the stored
    # result (§17.2.2); spent nonces under any OTHER message are a replay. An
    # `EnrollProof` has no retry path at all — its recovery is `EnrollStatus`.
    for kind in ("EnrollProof", "CredentialProof"):
        seen: dict[tuple, dict] = {}
        for proof in named.get(kind, []):
            fingerprint = (proof.get("nonce_c"), proof.get("nonce_b"))
            if fingerprint in seen and (kind == "EnrollProof" or seen[fingerprint] != proof):
                return "proof_replayed"
            seen[fingerprint] = proof

    # 6b. The status poll's own nonce (§17.2.1, result recovery). The broker's
    # `nonce_b` is SINGLE-USE and consumed atomically with the answer, and it is
    # retained until its `expires_at` plus the replay horizon precisely so a
    # second presentation is refused rather than re-answered. A poll's order is
    # value domains -> candidate signature -> session binding -> nonce consumed
    # or expired -> state, so this sits with the other spent-nonce refusals,
    # after every signature check. Either refusal is of the POLL alone: the
    # enrollment record is only read, so it is left exactly as it was.
    status_challenges = {c["nonce_b"]: c for c in named.get("EnrollStatusChallenge", [])
                         if isinstance(c.get("nonce_b"), str)}
    consumed: set = set()
    instants = enroll_action_instants(data, exact=True)
    for name, body, _conn, index in enroll_entries(data):
        if name != "EnrollStatus":
            continue
        nonce_b = body.get("nonce_b")
        if nonce_b in consumed:
            if scope is not None:
                scope["record_unchanged"] = True
            return "status_replayed"
        issuer = status_challenges.get(nonce_b)
        expires = _exact(issuer.get("expires_at")) if issuer is not None else None
        if expires is not None and instants[index] is not None and instants[index] > expires:
            if scope is not None:
                scope["record_unchanged"] = True
            return "challenge_expired"
        consumed.add(nonce_b)

    # A credential re-issuance opens no enrollment: no policy, no token
    # accounting and no host proposal to evaluate. A poll whose record is past
    # the point of delivering a result (`expired`, `activated`, `rejected`,
    # `failed`) answers its STATE only, so the subject-state fence — which guards
    # the delivery of a stored result — does not apply to it (REFERENCE.md §17.7).
    if challenge is None or (request is None and not named.get("HostEnrollRequest")):
        if _state_only_poll(data, named):
            return None
        return _pin_state_refusal(pin, errs, scope)

    policy = challenge.get("policy") or {}
    key = (request or {}).get("key") or pinned or {}
    # Step 1's key rule (§17.2, §17.2.1): a key belongs to one principal for all
    # time, in every history the domain holds — the attested broker keys and the
    # root's included. A candidate key that any presented attestation names, or
    # that is a root of the chain the broker holds at commit, is refused
    # key_already_enrolled before it can be pinned.
    if request is not None and isinstance(key, dict):
        owned = {(a.get("broker_key") or {}).get("key_id") for a in presented if isinstance(a, dict)}
        owned |= {(k or {}).get("key_id") for k in accepted_commit if isinstance(k, dict)}
        # a key a pending local rotation CLAIMED at reservation counts as pinned
        # (REFERENCE.md §9.2 step 6 — exclusive from the reservation on)
        owned |= {(k or {}).get("key_id") for k in data.get("reserved_keys") or [] if isinstance(k, dict)}
        # a key an EXISTING principal owns for good (a pin or a pin_history key,
        # retired or not, expired enrollment or not): the key namespace is
        # permanent (§17.2), so a new identity never re-uses it
        owned |= {(k or {}).get("key_id") for k in data.get("owned_keys") or [] if isinstance(k, dict)}
        owned.discard(None)
        if key.get("key_id") in owned:
            return "key_already_enrolled"
    proof = (named.get("EnrollProof") or [{}])[0]
    carrier = request or named.get("HostEnrollRequest", [{}])[0]
    tok = proof.get("token")
    actor_kind = proof.get("actor_kind")

    # 7. Algorithm negotiation.
    if not _in(key.get("alg"), policy.get("allowed_algs") or []):
        return "alg_unsupported"

    # 8. The closed token profile, in the normative order.
    if tok is not None:
        # The proof echoes the EXACT token the request carried: a token that
        # appears only at proof time never selected the challenge's host, so the
        # causal order the challenge signature depends on would be broken.
        if tok != carrier.get("token"):
            return "token_invalid"
        # `issuer` is the EXACT KeyRecord of a root the BROKER accepts at the
        # instant it processes the proof the token travels in — within a
        # rotation's grace window that is either root.
        issuer = tok.get("issuer")
        if issuer not in accepted_broker or _sig_key_id(tok) != (issuer or {}).get("key_id"):
            return "token_invalid"
        if not _in(tok.get("audience"), {challenge.get("broker_id"), domain}):
            return "token_audience_mismatch"
        expires = _instant(tok.get("expires_at"))
        if expires is None or (proof_at is not None and proof_at > expires):
            return "token_expired"
        binding = tok.get("binding")
        if isinstance(binding, dict) and binding != {"alg": key.get("alg"),
                                                     "public_key": key.get("public_key")}:
            return "token_binding_mismatch"
        if not _in(actor_kind, tok.get("allowed_kinds") or []):
            return "kind_not_allowed"
        if "host_id" in tok and tok["host_id"] != challenge.get("host_id"):
            return "token_host_mismatch"
        uses = (data.get("token_uses_before") or {}).get(tok.get("token_id"), 0)
        if is_int(uses) and is_int(tok.get("max_uses")) and uses >= tok["max_uses"]:
            return "token_consumed"

    # 9. A host proposal ALWAYS needs an authority decision; identity approval is
    # the separate `approval_required` switch (§17.2.1, host proposals). On loopback
    # the broker ignores the field and binds its own host.
    proposal = carrier.get("host") if data.get("channel") == "offhost" else None
    token_claims_host = isinstance(tok, dict) and "host_id" in tok
    needs_decision = proposal is not None and not token_claims_host
    if needs_decision and data.get("host_decisions_allowed") is False:
        return "host_approval_required"

    # 10. Identity approval. A decision is signed by the domain root or by the
    # CURRENTLY ATTESTED delegated broker key, and by nothing else: v1 has no
    # capability-style grant that would let another principal decide (§17.2.1).
    # "Currently attested" is judged at the COMMIT's own instant — applying the
    # decision and pinning the identity are one action — so the roots admitted
    # here are the ones accepted there, and the ONE delegated key admitted is the
    # `broker_key` of the attestation EFFECTIVE at that instant among the ones
    # the broker presented (step 4 has already weighed that attestation there). A
    # key a later attestation superseded holds no authority, however well it
    # signs and however recently it was attested.
    if tok is None and policy.get("token_required") is True:
        return "token_missing"
    if needs_decision or (tok is None and policy.get("approval_required") is True):
        decision = (named.get("enrollment.decision") or [None])[0]
        if decision is None:
            errs.append("a pending enrollment is resolved only by a signed "
                        "enrollment.decision; this transcript carries none")
            return None
        committing, _why = effective_attestation(presented, (primary or {}).get("broker_id"),
                                                 commit_at)
        delegated = {(committing.get("broker_key") or {}).get("key_id")} \
            if committing is not None else set()
        if _sig_key_id(decision) not in _ids(accepted_commit) | delegated:
            return "authority_invalid"
        if decision.get("decision") == "reject":
            return "approval_rejected"
    # 11. The subject's pin state, at the COMMIT step (PROTOCOL.md §17.2; REFERENCE.md
    # §17.7). Every exchange about an EXISTING subject — a host enrollment, a
    # credential re-issuance, a poll that would deliver a result — re-reads the pin
    # state in the transaction that would commit it, so a proof that was valid
    # when its challenge was issued is still refused when a retirement or a
    # suspension committed first. It is the last check because it is the commit's:
    # everything a message could be wrong about is judged before the broker reads
    # the state it would write against. A refusal here writes nothing.
    return _pin_state_refusal(pin, errs, scope)


# Messages that can move an enrollment record: a transcript made only of status
# polls (and the challenges they present) writes nothing to it.
ENROLL_RECORD_WRITERS = frozenset({
    "EnrollRequest", "HostEnrollRequest", "EnrollChallenge", "EnrollProof",
    "EnrollPending", "EnrollResult", "enrollment.decision", "CredentialRequest",
    "CredentialChallenge", "CredentialProof", "CredentialResult"})


def _preserved_terminal_problems(data: dict, named: dict, reason) -> list[str]:
    """An unchanged-record refusal that ends on a terminal state: legitimate only
    as the PRESERVATION of a record that was already terminal before the refused
    action (PROTOCOL.md §17.2.1, what a refusal writes: a poll's or a repeated
    proof's record is left exactly as it was, an already-terminal record
    included). The REFUSED ACTION is the transcript's last client message (a
    poll or a proof); the exchange before it is history the transcript
    establishes, so earlier writers are fine and later ones are not:

    * nothing that writes the record follows the refused action;
    * a refused proof is a REPEAT (a spent nonce pair): a FIRST proof refused
      fails the record, so it cannot preserve a terminal one;
    * `expired` was already true: the refused action is observed at or after `D`;
    * `activated` was already true: `activation_at`, when stated, precedes the
      refused action, and a transcript that carries the exchange states it."""
    entries = enroll_entries(data)
    instants = enroll_action_instants(data, exact=True)
    terminal = data["states"][-1]
    actions = [(name, body, index) for name, body, _c, index in entries
               if name in ("EnrollStatus", "EnrollProof", "CredentialProof")]
    if not actions:
        return [f"{reason!r} leaves the record at the terminal {terminal!r}: the transcript "
                "carries no refused poll or proof"]
    name, body, last = actions[-1]
    errs: list[str] = []
    after = sorted({n for n, _b, _c, i in entries if i > last and n in ENROLL_RECORD_WRITERS})
    if after:
        errs.append(f"{reason!r} refuses one action and writes nothing: {after} follow the "
                    f"refused {name} and would move the record off {terminal!r}")
    if name in ("EnrollProof", "CredentialProof"):
        pair = (body.get("nonce_c"), body.get("nonce_b"))
        earlier = [(b.get("nonce_c"), b.get("nonce_b")) for n, b, _c, i in entries
                   if n == name and i < last]
        if pair not in earlier:
            errs.append(f"{reason!r} refuses a FIRST {name}, which fails the record: only a "
                        f"repeat under a spent nonce can leave the terminal {terminal!r} as it was")
    at = instants[last]
    if terminal == "expired":
        deadline = _exact(data.get("record_expires_at"))
        if deadline is None:
            errs.append(f"{reason!r} leaves an expired record as it was: the transcript states "
                        "`record_expires_at`, the deadline that expired it")
        elif at is None or not at >= deadline:
            errs.append(f"{reason!r} refuses an action observed before the record deadline: the "
                        "record was not yet expired, so the walk ending at 'expired' is a "
                        "transition the refusal attempted — a refusal writes nothing")
    elif terminal == "activated":
        activation = _exact(data.get("activation_at"))
        carries_exchange = any(n in ("EnrollProof", "EnrollResult") for n, _b, _c, i in entries
                               if i < last)
        if activation is None and carries_exchange:
            errs.append(f"{reason!r} leaves an activated record as it was: the transcript carries "
                        "the exchange, so it states `activation_at`")
        elif activation is not None and (at is None or not activation < at):
            errs.append(f"{reason!r} refuses an action observed before the record's "
                        "`activation_at`: the record was not yet activated")
    return errs


def _state_only_poll(data: dict, named: dict) -> bool:
    """A standalone poll about a record that no longer holds a deliverable result."""
    states = data.get("states")
    # The fence is PER DELIVERY (REFERENCE.md §17.7, `StatusDeliverAt`): a walk
    # that ends terminal does not waive it for an earlier poll of the same
    # transcript that delivered a stored result, so one answer carrying a result
    # makes the whole transcript fenced.
    return (bool(named.get("EnrollStatus")) and not _enroll_carried_result(named)
            and not named.get("CredentialProof")
            and not named.get("EnrollProof") and isinstance(states, list) and states
            and states[-1] in ("expired", "activated", "rejected", "failed"))


def _ids(records) -> set:
    return {record["key_id"] for record in records
            if isinstance(record, dict) and "key_id" in record}


def _sig_key_id(body, field: str = "sig"):
    container = body.get(field) if isinstance(body, dict) else None
    return container.get("key_id") if isinstance(container, dict) else None


def record_deadline_problems(data: dict, named: dict, states) -> list[str]:
    """The RECORD deadline `D` of PROTOCOL.md §17.2.1 — `enrollment_expiry` after
    the record's first challenge, a clock of its own and never the nonce window of
    a challenge's `expires_at` — and everything the transcript says about it:

    * `D` is derived from its source: `record_expires_at` equals the first
      challenge's `broker_time` plus `enrollment_expiry`, and `EnrollPending.
      expires_at` states the same instant;
    * a record is live for `t < D` and `expired` for `t >= D` (the deadline
      instant is expired): every `EnrollStatusResponse`, judged at its own
      instant, answers `committed` (with the result) only before `D`, `expired`
      only at or after it, and `activated` only for a record whose credential was
      first used BEFORE `D` (`activation_at`);
    * the exchange ends and the identity does not: a record that expires after
      its commit leaves the pin as the commit wrote it (`pin_after`).
    """
    errs: list[str] = []
    deadline_raw = data.get("record_expires_at")
    expiry = data.get("enrollment_expiry")
    activation_raw = data.get("activation_at")
    walked_expired = isinstance(states, list) and "expired" in states
    if deadline_raw is None:
        for member in ("enrollment_expiry", "activation_at"):
            if member in data:
                errs.append(f"`{member}` is read against the record deadline: the transcript "
                            "states `record_expires_at` too")
        if walked_expired and isinstance(states, list) and "committed" in states:
            errs.append("a committed record that expires (committed -> expired) states its "
                        "deadline: `record_expires_at` (PROTOCOL.md §17.2.1)")
        if named.get("EnrollPending"):
            errs.append("an EnrollPending states the record deadline in its `expires_at`: the "
                        "transcript states `record_expires_at` (and `enrollment_expiry`, its "
                        "source) so the two can be checked against each other")
        return errs
    deadline = _exact(deadline_raw)
    if deadline is None:
        return [f"record_expires_at={deadline_raw!r} is an RFC 3339 UTC instant"]
    if expiry is not None:
        if not (is_int(expiry) and expiry >= 1):
            errs.append(f"enrollment_expiry={expiry!r} is the record lifetime in seconds: an integer >= 1")
        else:
            first = (named.get("EnrollChallenge") or [None])[0]
            opened = _exact(first.get("broker_time")) if isinstance(first, dict) else None
            if opened is not None and deadline != opened + expiry:
                errs.append("record_expires_at is the record's first challenge `broker_time` plus "
                            f"`enrollment_expiry` ({expiry} s): the deadline has ONE source, and it "
                            "is not the challenge's own `expires_at` (the nonce window)")
    for pending in named.get("EnrollPending", []):
        if _exact(pending.get("expires_at")) != deadline:
            errs.append("EnrollPending.expires_at states the record deadline: it MUST equal "
                        "`record_expires_at` (it is not a nonce window)")
    # Nothing COMMITS at or after D (PROTOCOL.md §17.2.1, the record deadline): the
    # record is `expired` from D on, so a decision applied, or an identity pinned,
    # at t >= D would write a pin, charge a token and issue a credential for a
    # record that no longer exists. The one exception is a `committing` record,
    # which started BEFORE D and finishes (a restart re-drives it): its proof was
    # processed before D, and `crash_after: committing` states that it crossed D.
    instants = enroll_action_instants(data, exact=True)
    for name, _body, _conn, index in enroll_entries(data):
        at = instants[index]
        if at is None or not at >= deadline:
            continue
        if name == "enrollment.decision" and isinstance(states, list) and "approved" in states:
            errs.append("an enrollment.decision is applied at or after the record deadline "
                        "and the record walks 'approved': a record is 'expired' from `D` on, "
                        "so the decision finds nothing to approve and commits nothing")
        elif name == "EnrollResult" and data.get("crash_after") != "committing":
            errs.append("an EnrollResult is committed at or after the record deadline: the "
                        "identity is pinned only by a commit that BEGAN before `D` (a "
                        "`committing` record finishes after a restart; any other record is "
                        "`expired` from `D` on and pins, charges and issues nothing)")
    own_id = data.get("record_credential_id")
    if own_id is not None:
        delivered = [b.get("credential_id") for n, b, _c, _i in enroll_entries(data)
                     if n == "EnrollResult"]
        delivered += [b["result"].get("credential_id") for n, b, _c, _i in enroll_entries(data)
                      if n == "EnrollStatusResponse" and isinstance(b.get("result"), dict)]
        if not isinstance(own_id, str) or any(d != own_id for d in delivered):
            errs.append("record_credential_id is the credential the record's commit issued: a "
                        "string, equal to the credential of every result the transcript delivers")
        if not (isinstance(states, list) and "committed" in states):
            errs.append("record_credential_id is the credential a COMMIT issued: the walk "
                        "reaches 'committed'")
    activation = _exact(activation_raw) if activation_raw is not None else None
    if activation_raw is not None:
        if activation is None:
            errs.append(f"activation_at={activation_raw!r} is an RFC 3339 UTC instant")
        elif not activation < deadline:
            errs.append("activation_at must precede the record deadline: a connection at or after "
                        "`D` finds the record expired and its credential revoked and is refused")
        if not (isinstance(states, list) and "activated" in states):
            errs.append("activation_at names the instant the record reached `activated`; the "
                        "walk never does")
        elif activation is not None:
            # chronology: the credential exists (the commit) before its first use,
            # and no `activated` answer precedes that use
            issued_at = [_exact(b.get("pinned_at")) for n, b, _c, _i in enroll_entries(data)
                         if n == "EnrollResult"]
            issued_at += [_exact(b["result"].get("pinned_at")) for n, b, _c, _i in enroll_entries(data)
                          if n == "EnrollStatusResponse" and isinstance(b.get("result"), dict)]
            issued_at = [i for i in issued_at if i is not None]
            if issued_at and activation < min(issued_at):
                errs.append("activation_at precedes the credential's issuance: a credential is "
                            "first used after the commit that issued it")
            for n, b, _c, _i in enroll_entries(data):
                if n == "EnrollStatusResponse" and b.get("state") == "activated":
                    answered = _exact(b.get("broker_time"))
                    if answered is not None and answered < activation:
                        errs.append("an EnrollStatusResponse answers 'activated' before "
                                    "`activation_at`")
    for name, body, _conn, _index in enroll_entries(data):
        if name != "EnrollStatusResponse":
            continue
        at = _exact(body.get("broker_time"))
        state = body.get("state")
        if at is None:
            continue
        if state == "expired" and not at >= deadline:
            errs.append(f"an EnrollStatusResponse answers 'expired' at {body.get('broker_time')}, "
                        "before the record deadline: a record is live for t < D")
        elif state == "committed" and not at < deadline:
            errs.append("an EnrollStatusResponse delivers the result at or after the record "
                        "deadline: from `D` on the answer is 'expired' with no result "
                        "(t >= D is the expired side)")
        elif state == "activated":
            if activation is None:
                errs.append("an EnrollStatusResponse answers 'activated' under a record deadline: "
                            "the transcript states `activation_at`, which must precede it")
        elif state in ENROLL_EXPIRED_FROM and not at < deadline:
            # Only the states the deadline reaches expire; `committing` completes
            # first, and `activated`, `rejected`, `failed` and `expired` are terminal
            # and keep their state (PROTOCOL.md §17.2.1, the record deadline).
            errs.append(f"an EnrollStatusResponse answers {state!r} at or after the record "
                        "deadline: a record in that state is 'expired' from `D` on")
        if state == "expired" and activation is not None:
            errs.append("a record activated before `D` never expires: it answers 'activated'")
    if walked_expired and isinstance(states, list) and "committed" in states:
        # The exchange ends, the identity does not: the pin is as the commit wrote it.
        after = data.get("pin_after")
        if not isinstance(after, dict):
            errs.append("a committed record that expires leaves the pin as the commit wrote it: "
                        "the transcript states `pin_after`")
        else:
            # Expiry writes no pin at all: whatever the pin was when the record
            # expired — pinned, or already suspended / retired by the authority —
            # it still is, with the same epoch and history. Expiry never moves a
            # pin (PROTOCOL.md §17.2.1, the exchange ends, the identity does not).
            before = data.get("pin_before")
            if isinstance(before, dict):
                if after != before:
                    errs.append("pin_after differs from pin_before: expiry writes no pin — it "
                                "neither restores nor suspends nor retires the principal")
            else:
                if after.get("state", "pinned") != "pinned":
                    errs.append("a record that committed and expired inside this transcript "
                                "leaves the pin it wrote: pinned")
                request = (named.get("EnrollRequest") or [None])[0]
                result = next((b for n, b, _c, _i in enroll_entries(data) if n == "EnrollResult"), None)
                if result is None:
                    result = next((b["result"] for n, b, _c, _i in enroll_entries(data)
                                   if n == "EnrollStatusResponse" and isinstance(b.get("result"), dict)),
                                  None)
                tok = request.get("token") if isinstance(request, dict) else None
                if isinstance(tok, dict) and isinstance(after.get("delegation"), list):
                    # A pin the transcript itself creates carries exactly the grants
                    # the token issued (a token without `delegation` issues none),
                    # compared as sets (PROTOCOL.md 17.2.1 step 4).
                    granted = tok.get("delegation", [])
                    # only well-formed (string) grants are compared; malformed
                    # elements are the shape checks' diagnostics, never a crash
                    if all(isinstance(g, str) for g in after["delegation"]) \
                            and isinstance(granted, list) \
                            and all(isinstance(g, str) for g in granted) \
                            and set(after["delegation"]) != set(granted):
                        errs.append("pin_after delegation differs from the grants the token "
                                    "issued: a pin the transcript creates carries exactly them")
                if isinstance(request, dict) and isinstance(result, dict):
                    if after.get("key") != request.get("key") \
                            or after.get("actor_kind") != request.get("actor_kind") \
                            or after.get("actor_id") != result.get("actor_id") \
                            or after.get("key_epoch") != result.get("key_epoch"):
                        errs.append("pin_after is not the pin the commit wrote (the candidate key, "
                                    "its kind, the allocated actor_id and the result's key_epoch)")
    return errs


def check_credential_ledger(data: dict, named: dict, issued: list, errs: list[str]) -> None:
    """Host-scoped credentials (§17.2.2), **recomputed** rather than asserted.

    Re-issuance is linearized per `(actor_id, host_id)` — revoke-previous and
    issue-new are one atomic write — so the ledger is replayed: each issuance in
    transcript order revokes whatever was live for its pair and adds itself, and
    an issuance that re-states a credential the ledger already holds — live, or
    revoked since by a suspension or retirement (§17.2) — is the documented
    **idempotent retry** / re-delivery of a stored result and changes nothing: a
    credential_id is issued exactly once, and a status poll never issues. The
    simulated ledger must equal `credentials_after` exactly, which is what makes
    "exactly one active credential per pair", "the previous one is revoked" and
    "other hosts are untouched" hold by construction."""
    before, after = data.get("credentials_before"), data.get("credentials_after")
    if before is None or after is None:
        return
    for label, rows in (("credentials_before", before), ("credentials_after", after)):
        if not isinstance(rows, list) or not all(
                isinstance(r, dict) and r.keys() == {"credential_id", "actor_id", "host_id", "state"}
                and _in(r["state"], {"active", "revoked"}) for r in rows):
            errs.append(f"{label}: each row is {{credential_id, actor_id, host_id, "
                        "state: active|revoked}}")
            return
    live: dict[tuple, int] = {}
    for row in after:
        if row["state"] == "active":
            key = (row["actor_id"], row["host_id"])
            live[key] = live.get(key, 0) + 1
    for key, count in live.items():
        if count > 1:
            errs.append(f"{key} holds {count} live credentials; a principal holds ONE "
                        "credential per host (§17.2.2)")
    # A retry answers with the STORED result: two results naming one credential
    # must be the identical message, or the reply was not re-delivered but re-made.
    by_id: dict[str, dict] = {}
    for _name, body in issued:
        cid = body.get("credential_id")
        if cid in by_id and by_id[cid] != body:
            errs.append(f"two different results name the credential {cid!r}: a lost reply is "
                        "re-delivered verbatim from the stored result (§17.2.2)")
        by_id[cid] = body
    if data.get("expected") == "reject" and not issued:
        # A refusal that hands back no result issues and revokes nothing. A
        # reject transcript that DOES carry one is a refusal of a single
        # action on a record that already committed (`status_replayed`): the
        # ledger it produced stands, so it is replayed below like any other.
        if after != before:
            errs.append("a refused exchange that delivers no result issues and revokes "
                        "nothing: credentials_after must equal credentials_before")
        walk = data.get("states")
        if (data.get("record_state_before") == "expired" and isinstance(walk, list)
                and walk[-1:] == ["expired"] and "committed" in walk):
            # A refusal writes nothing, so it cannot perform the expiry's
            # revocation: the starting snapshot of an already-expired record
            # that COMMITTED must already hold its own credential revoked (and
            # bound to the record's subject and host). A pre-commit expiry
            # (§17.2.1) never issued a credential and owes none. An
            # inconsistent snapshot is rejected.
            own = data.get("record_credential_id")
            if own is None:
                errs.append("a refused poll of an expired record states `record_credential_id`: "
                            "the persisted record's own credential, which expiry revoked")
            else:
                errs.extend(_own_credential_problems(data, named, issued, before, own))
                row_own = next((r for r in before if r["credential_id"] == own), None)
                if row_own is not None and row_own["state"] == "active":
                    errs.append(f"the record is already expired, so its own credential {own!r} "
                                "is already revoked: a refused poll writes nothing and cannot "
                                "revoke it (ExpiredHoldsNoLiveCredential)")
        return
    ledger = [dict(row) for row in before]
    states = data.get("states")
    expires_committed = (isinstance(states, list) and "committed" in states
                         and "expired" in states
                         and states.index("expired") == states.index("committed") + 1)
    for _name, body in issued:
        cid = body.get("credential_id")
        actor_id = body.get("actor_id") or _enroll_actor(named)
        host_id = body.get("host_id")
        if actor_id is None:
            errs.append(f"the result issuing {cid!r} names no principal: a CredentialResult is "
                        "attributed through its exchange's (actor_id, host_id) pair")
            return
        if any(row["credential_id"] == cid for row in ledger):
            continue                       # a stored result re-delivered: nothing changes
        pair = [row for row in ledger if (row["actor_id"], row["host_id"]) == (actor_id, host_id)
                and row["state"] == "active"]
        for row in pair:
            row["state"] = "revoked"
        ledger.append({"credential_id": cid, "actor_id": actor_id, "host_id": host_id,
                       "state": "active"})
    # The record deadline (PROTOCOL.md §17.2.1, §17.2.2): a committed record that
    # expires unactivated revokes ITS OWN credential and nothing else — the
    # result the exchange delivered names it, and every other row is untouched.
    # The record's own credential is PERSISTED record context
    # (`record_credential_id`, the credential its commit issued), not something
    # recovered from the wire: a lost result, or a transcript that only polls,
    # delivers no EnrollResult and the credential is still the record's.
    if expires_committed:
        own = data.get("record_credential_id")
        if own is None:
            own = next((body.get("credential_id") for name, body in issued
                        if name == "EnrollResult"), None)
        if own is None:
            errs.append("a committed record that expires revokes ITS OWN credential: the "
                        "transcript states `record_credential_id` (the record's persisted "
                        "context, independent of any delivered EnrollResult)")
        else:
            errs.extend(_own_credential_problems(data, named, issued, ledger, own))
        for row in ledger:
            if row["credential_id"] == own and row["state"] == "active":
                row["state"] = "revoked"
    def key(row):
        return (str(row["credential_id"]), str(row["actor_id"]), str(row["host_id"]))

    if sorted(after, key=key) != sorted(ledger, key=key):
        errs.append("credentials_after is not the ledger this exchange produces; replaying "
                    f"{[b.get('credential_id') for _n, b in issued]} over credentials_before "
                    f"gives {json.dumps(sorted(ledger, key=key), sort_keys=True)}")


def _own_credential_problems(data: dict, named: dict, issued: list, ledger: list,
                             own: str) -> list[str]:
    """The persisted record's OWN credential (`record_credential_id`) is a row of
    `ledger` bound to the record's subject and host (PROTOCOL.md §17.2.1)."""
    errs: list[str] = []
    row_own = next((row for row in ledger if row["credential_id"] == own), None)
    delivered = next((b for name, b in issued if name == "EnrollResult"), None)
    pin_subject = (data.get("pin_before") or {}).get("actor_id") \
        if isinstance(data.get("pin_before"), dict) else None
    subject = pin_subject or (delivered or {}).get("actor_id") or _enroll_actor(named)
    host = (delivered or {}).get("host_id") \
        or next((c.get("host_id") for c in named.get("EnrollChallenge", [])), None)
    if row_own is None:
        errs.append(f"record_credential_id={own!r} names no row of the credential ledger "
                    "the exchange starts from or issues")
    elif subject is not None and row_own["actor_id"] != subject:
        errs.append(f"record_credential_id={own!r} belongs to {row_own['actor_id']!r}, not "
                    f"to the record's subject {subject!r}: expiry revokes the record's "
                    "OWN credential, never another principal's")
    elif host is not None and row_own["host_id"] != host:
        errs.append(f"record_credential_id={own!r} is bound to host {row_own['host_id']!r}, "
                    f"but the record is for host {host!r}")
    return errs


def _enroll_actor(named: dict):
    for message in named.get("CredentialChallenge", []) + named.get("CredentialRequest", []):
        if "actor_id" in message:
            return message["actor_id"]
    return None


RECIPIENT_KEYS = {"actor_id", "host_id"}
RESERVATION_KEYS = {"event_id", "stream_epoch", "producer_seq", "forecast_origin_seq", "recipients",
                    "entitled_at_watermark", "claimed_key"}
RESERVATION_REQUIRED = RESERVATION_KEYS - {"claimed_key"}
RESERVATION_AFTER_KEYS = {"finalized", "reservation_present", "entitlement_rows", "tombstone",
                          "registry_cursor", "key_ownership"}
CURSOR_KEYS = {"stream_epoch", "producer_seq"}
OWNERSHIP_ROW_KEYS = {"key", "source"}
OWNERSHIP_SOURCES = {"reserved", "pinned"}   # pinned abstracts enrollment | revision | attestation | applied


def _ownership_problems(rows, where: str) -> tuple[list[str], dict]:
    """`key_ownership` rows `{key: label, source: reserved | pinned}` as a
    projection of the table (REFERENCE.md §9.3): `key` is the primary key, so
    a label appears at most once."""
    if not isinstance(rows, list):
        return [f"{where} is a list of {{key, source}} rows"], {}
    errs, table = [], {}
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != OWNERSHIP_ROW_KEYS or not _ir_key_label(row["key"]) \
                or row["source"] not in OWNERSHIP_SOURCES:
            errs.append(f"{where}[{i}] is {{key: label, source: reserved | pinned}}")
            continue
        if row["key"] in table:
            errs.append(f"{where} binds {row['key']!r} twice — key_id is the primary key of key_ownership")
            continue
        table[row["key"]] = row["source"]
    return errs, table


def _recipient_key_problems(rows, where: str) -> tuple[list[str], list[tuple]]:
    """Recipient keys `{actor_id[, host_id]}` (REFERENCE.md §6.4): closed, and
    unique within one list. The list MAY be empty — a group with no members or
    a host binding nobody holds resolves to no recipient, and the finalization
    then writes no row (the event is still accepted and tombstoned)."""
    if not isinstance(rows, list):
        return [f"{where} is a list of recipient keys"], []
    errs, keys = [], []
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or "actor_id" not in row or set(row) - RECIPIENT_KEYS \
                or not isinstance(row["actor_id"], str) or not row["actor_id"] \
                or ("host_id" in row and not (isinstance(row["host_id"], str) and row["host_id"])):
            errs.append(f"{where}[{i}] is a closed recipient key {{actor_id, host_id?}}")
            continue
        keys.append((row["actor_id"], row.get("host_id", "")))
    if len(set(keys)) != len(keys):
        errs.append(f"{where} names a recipient key twice")
    return errs, keys


def _cursor_problems(cur, where: str) -> list[str]:
    if not isinstance(cur, dict) or set(cur) != CURSOR_KEYS \
            or not all(isinstance(cur[k], int) and not isinstance(cur[k], bool) and cur[k] >= 0 for k in CURSOR_KEYS):
        return [f"{where} is {{stream_epoch, producer_seq}} (non-negative integers)"]
    return []


def validate_reservation_recovery(data: dict) -> list[str]:
    """The restart barrier over ONE `pending_acceptance` row (REFERENCE.md §9.2
    step 7, §9.3; PROTOCOL.md §9, §17.2), as the complete projection the
    barrier may write: a reservation whose record landed is finalized FROM THE
    ROW — the accepted tombstone at the reserved position, the registry cursor
    advanced to the reserved producer key, the entitlement rows for the
    recipients and watermark it recorded (never the membership the restart
    finds), and `key_ownership` changed by exactly one row (the claim turned
    into the pin) — and one whose record never landed is discarded with nothing
    written, the cursor where it was and `key_ownership` changed by exactly one
    row (the claim deleted); either way the row is gone before a publish is
    answered. The PIN projection of the same barrier (state, epoch, key,
    credentials, streams) is the `identity-revision-trace` engine's — its
    reserve / crash / barrier steps (docs/conformance.md §1d)."""
    errs = []
    if data.get("category") != "crash-recovery":
        errs.append("a reservation-recovery fixture is a `crash-recovery` fixture")
    if data.get("expected") != "transition-valid":
        errs.append("expected is `transition-valid`: the barrier's outcome is recomputed below")
    res, after = data.get("reservation"), data.get("after")
    if not isinstance(res, dict) or not RESERVATION_REQUIRED <= set(res) or set(res) - RESERVATION_KEYS:
        return errs + [f"reservation is {{{', '.join(sorted(RESERVATION_REQUIRED))}[, claimed_key]}}"]
    if not isinstance(after, dict) or set(after) != RESERVATION_AFTER_KEYS:
        return errs + [f"after is {{{', '.join(sorted(RESERVATION_AFTER_KEYS))}}}"]
    if not isinstance(res.get("event_id"), str) or not ULID_RE.fullmatch(res["event_id"]):
        errs.append("reservation.event_id is a ULID")
    for member in ("stream_epoch", "producer_seq", "forecast_origin_seq", "entitled_at_watermark"):
        if not (isinstance(res.get(member), int) and not isinstance(res[member], bool) and res[member] >= 1):
            errs.append(f"reservation.{member} is a positive integer")
    if "claimed_key" in res and not _ir_key_label(res["claimed_key"]):
        errs.append("reservation.claimed_key is a key label — the key a rotation claimed at reservation")
    e, recorded = _recipient_key_problems(res.get("recipients"), "reservation.recipients")
    errs.extend(e)
    e, _restart = _recipient_key_problems(data.get("membership_at_restart"), "membership_at_restart")
    errs.extend(e)
    before = data.get("cursor_before")
    errs.extend(_cursor_problems(before, "cursor_before"))
    errs.extend(_cursor_problems(after.get("registry_cursor"), "after.registry_cursor"))
    e, owned_before = _ownership_problems(data.get("key_ownership_before"), "key_ownership_before")
    errs.extend(e)
    e, owned = _ownership_problems(after.get("key_ownership"), "after.key_ownership")
    errs.extend(e)
    if errs:
        return errs
    claimed = res.get("claimed_key")
    # the claim is a row from the reservation on; the single writer holds one
    # reservation at a time, so no other row is `reserved`
    if claimed is not None and owned_before.get(claimed) != "reserved":
        errs.append(f"key_ownership_before holds the claim {claimed!r} with source reserved — a rotation "
                    "claims its key in the reservation transaction (§9.2 step 6)")
    stray = [k for k, src in owned_before.items() if src == "reserved" and k != claimed]
    if stray:
        errs.append(f"key_ownership_before has reserved rows {stray} that are not this reservation's claim: "
                    "the single writer holds at most one reservation")
    # the reserved producer key is the registry cursor's successor (§9.2 step 5):
    # the next seq in the open epoch, or seq 1 of the next epoch (an opener)
    reserved_key = (res["stream_epoch"], res["producer_seq"])
    if reserved_key not in {(before["stream_epoch"], before["producer_seq"] + 1),
                            (before["stream_epoch"] + 1, 1)}:
        errs.append(f"the reserved producer key {reserved_key} is not the successor of cursor_before "
                    f"({before['stream_epoch']}, {before['producer_seq']})")
    landed = data.get("log_has_record")
    if not isinstance(landed, bool):
        return errs + ["log_has_record is a boolean: whether the reserved record is in the log at "
                       "forecast_origin_seq when the barrier runs"]
    if not isinstance(after.get("finalized"), bool) or not isinstance(after.get("reservation_present"), bool):
        return errs + ["after.finalized and after.reservation_present are booleans"]
    if after["finalized"] != landed:
        errs.append("a landed record is finalized and an unlanded reservation is discarded "
                    f"(log_has_record={landed}, after.finalized={after['finalized']})")
    if after["reservation_present"]:
        errs.append("the barrier clears every pending_acceptance row — finalized or discarded — "
                    "before any publish is answered (after.reservation_present must be false)")
    rows, tomb, cursor = after.get("entitlement_rows"), after.get("tombstone"), after["registry_cursor"]
    if not isinstance(rows, list):
        return errs + ["after.entitlement_rows is a list of {actor_id, host_id?, entitled_at_watermark}"]
    if not landed:
        if rows:
            errs.append("a discarded reservation writes nothing: after.entitlement_rows must be empty")
        if tomb is not None:
            errs.append("a discarded reservation leaves no tombstone (after.tombstone must be null): "
                        "nothing was consumed and the retry is a fresh admission")
        if (cursor["stream_epoch"], cursor["producer_seq"]) != (before["stream_epoch"], before["producer_seq"]):
            errs.append("a discarded reservation leaves the registry cursor where it was")
        expected_owned = {k: src for k, src in owned_before.items() if k != claimed}
        if owned != expected_owned:
            errs.append("a discard changes key_ownership by exactly one row — the claim, deleted (the key "
                        f"was never pinned): after.key_ownership must be {sorted(expected_owned.items())}, "
                        f"got {sorted(owned.items())}")
        return errs
    expected_tomb = {"result": "accepted", "origin_seq": res["forecast_origin_seq"]}
    if tomb != expected_tomb:
        errs.append(f"a landed record is finalized into the accepted tombstone at its reserved position: "
                    f"after.tombstone must be {expected_tomb}")
    if (cursor["stream_epoch"], cursor["producer_seq"]) != reserved_key:
        errs.append(f"finalization advances the registry cursor to the reserved producer key {reserved_key}")
    expected_owned = {k: ("pinned" if k == claimed else src) for k, src in owned_before.items()}
    if owned != expected_owned:
        errs.append("finalization changes key_ownership by exactly one row — the claim, turned into the "
                    f"pin: after.key_ownership must be {sorted(expected_owned.items())}, got {sorted(owned.items())}")
    written = []
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) - (RECIPIENT_KEYS | {"entitled_at_watermark"}) \
                or "entitled_at_watermark" not in row:
            errs.append(f"after.entitlement_rows[{i}] is {{actor_id, host_id?, entitled_at_watermark}}")
            continue
        if row["entitled_at_watermark"] != res.get("entitled_at_watermark"):
            errs.append(f"after.entitlement_rows[{i}] is entitled at the RECORDED watermark "
                        f"{res.get('entitled_at_watermark')}, not {row['entitled_at_watermark']}")
        written.append((row.get("actor_id"), row.get("host_id", "")))
    if sorted(written) != sorted(recorded):
        errs.append("the finalized entitlement rows are exactly the reservation's recorded "
                    "recipients — never re-resolved under the membership the restart finds: "
                    f"recorded {sorted(recorded)}, written {sorted(written)}")
    return errs


def pin_after_problems(data: dict) -> list[str]:
    """`pin_after`: the pin-store entry after the exchange — the same
    store-realizable snapshot as `pin_before`, read against `credentials_after`."""
    if "pin_after" not in data:
        return []
    as_before = {**data, "pin_before": data["pin_after"],
                 "credentials_before": data.get("credentials_after")}
    return [m.replace("pin_before", "pin_after").replace("credentials_before", "credentials_after")
            for m in pin_before_problems(as_before)]


def pin_at_commit_problems(data: dict) -> list[str]:
    """`pin_at_commit`: the pin the broker reads at the commit step of a
    re-issuance after an authority revision committed between the challenge and
    the proof — the same store-realizable snapshot as `pin_before`."""
    if "pin_at_commit" not in data:
        return []
    as_before = {**data, "pin_before": data["pin_at_commit"], "credentials_before": []}
    return [m.replace("pin_before", "pin_at_commit")
            for m in pin_before_problems(as_before)]


def reissue_epoch_problems(data: dict, named: dict) -> list[str]:
    """The v1.1 credential re-issuance (PROTOCOL.md §17.2.2),
    **recomputed**. A re-issuance travels on one path generation. On `v1` every
    message is the legacy closed shape (an extra `key_epoch` is a shape error of
    the closed `CredentialResult`, which is exactly what an old strict reader
    does). On `v1.1` the `CredentialResult` carries a REQUIRED `key_epoch` that
    MUST equal the pin epoch the broker read at the COMMIT (`pin_at_commit`, else
    `pin_before`) — never the epoch at the challenge, which carries none. A v1.1
    client keeps `known_epoch` MONOTONE: a result's epoch is adopted only when
    greater than the known one, a refusal changes nothing, and a v1 fallback
    after `404`/`405` leaves the epoch unknown (never guessed); a refusal on the
    v1.1 path is final, so no fallback is transcribed after one."""
    errs: list[str] = []
    path = data.get("reissue_path", "v1")
    probe = data.get("v11_probe")
    reissue = bool(named.get("CredentialRequest"))
    if "reissue_path" in data and not _in(path, ENROLL_REISSUE_PATHS):
        errs.append(f"reissue_path={path!r} is one of {list(ENROLL_REISSUE_PATHS)}")
        path = "v1"
    owners = [m for m in ("reissue_path", "v11_probe", "pin_at_commit", "known_epoch_before",
                          "known_epoch_after") if m in data]
    if owners and not reissue:
        errs.append(f"{owners} belong to a credential re-issuance (a CredentialRequest); this "
                    "transcript carries none")
        return errs
    errs.extend(pin_at_commit_problems(data))
    if probe is not None:
        if not (isinstance(probe, dict) and probe.keys() == {"status"}):
            errs.append("v11_probe is {status}: the HTTP status the v1.1 path answered the "
                        "first CredentialRequest with")
        elif probe["status"] not in ENROLL_FALLBACK_STATUSES or not is_int(probe["status"]):
            errs.append(f"v11_probe.status={probe['status']!r}: only {list(ENROLL_FALLBACK_STATUSES)} "
                        "(a v1.0 broker with no v1.1 path) lets a v1.1 client fall back to v1 — "
                        "every other answer on the v1.1 path is a refusal and is FINAL, so no "
                        "fallback is transcribed after it (§17.2.2)")
        if path == "v1.1":
            errs.append("v11_probe precedes a fallback to the v1 path: a transcript on the v1.1 "
                        "path is the v1.1 exchange itself")
    before_pin, commit_pin = data.get("pin_before"), data.get("pin_at_commit")
    if commit_pin is not None:
        if not isinstance(before_pin, dict) or not isinstance(commit_pin, dict):
            errs.append("pin_at_commit is a revision of pin_before: the transcript states both")
        else:
            if commit_pin.get("actor_id") != before_pin.get("actor_id"):
                errs.append("pin_at_commit is the SAME subject's pin")
            if before_pin.get("state") == "retired":
                errs.append("pin_at_commit revises a RETIRED pin: retirement is absorbing, its "
                            "epoch is frozen and every later authority revision is refused "
                            "(actor_retired), so no snapshot can follow it (§17.2)")
            ke_b, ke_c = before_pin.get("key_epoch"), commit_pin.get("key_epoch")
            if is_int(ke_b) and is_int(ke_c) and ke_c <= ke_b:
                errs.append("pin_at_commit.key_epoch must be greater than pin_before.key_epoch: "
                            "it states a revision that committed between the challenge and the "
                            "proof, and epochs are dense and only move forward (§17.2)")
    commit = commit_pin if commit_pin is not None else before_pin
    results = named.get("CredentialResult", [])
    if path == "v1.1" and isinstance(commit, dict):
        for result in results:
            epoch = result.get("key_epoch")
            if is_int(epoch) and epoch != commit.get("key_epoch"):
                errs.append(f"CredentialResult.key_epoch={epoch} is not the pin epoch at the "
                            f"re-issuance commit ({commit.get('key_epoch')}): it is the epoch "
                            "the broker read in the same transaction that recorded the "
                            "re-issuance, not an earlier or later observation (§17.2.2)")
    tracked = path == "v1.1" or probe is not None
    if not tracked:
        for member in ("known_epoch_before", "known_epoch_after"):
            if member in data:
                errs.append(f"{member} is the v1.1 client's cached epoch: it belongs to a "
                            "transcript on the v1.1 path or a v1 fallback after a v1.1 probe")
        return errs
    known = data.get("known_epoch_before")
    if known is not None and not (is_int(known) and known >= 1):
        errs.append("known_epoch_before is an integer >= 1, or null when the epoch is unknown")
        known = None
    if "known_epoch_after" not in data:
        errs.append("a v1.1 client's transcript states `known_epoch_after`: the cached epoch "
                    "(null = unknown) is the observable outcome of the exchange")
        return errs
    stated = data["known_epoch_after"]
    if stated is not None and not (is_int(stated) and stated >= 1):
        errs.append("known_epoch_after is an integer >= 1, or null when the epoch is unknown")
        return errs
    if probe is not None:
        expected = None          # a v1 result carries no epoch: unknown, never guessed
    else:
        expected = known
        for result in results:
            epoch = result.get("key_epoch")
            if is_int(epoch) and (expected is None or epoch > expected):
                expected = epoch     # monotone: a stale result never lowers it
    if stated != expected:
        errs.append(f"the v1.1 client's known epoch after the exchange is {expected!r} (adopted "
                    "only when greater than the known one; unknown after a v1 fallback), but "
                    f"the fixture states {stated!r}")
    return errs


def owned_keys_problems(data: dict) -> list[str]:
    """`owned_keys`: keys an existing principal owns for good (PROTOCOL.md §17.2,
    REFERENCE.md §9.3 `key_ownership`) — each a closed KeyRecord."""
    keys = data.get("owned_keys")
    if keys is None:
        return []
    if not isinstance(keys, list):
        return ["owned_keys is a list of KeyRecords"]
    errs = []
    for i, rec in enumerate(keys):
        errs.extend(f"owned_keys[{i}]: {message} ({code})" for code, message in KP.key_problems(rec))
    return errs


def reserved_keys_problems(data: dict) -> list[str]:
    """`reserved_keys`: the keys a PENDING local rotation has claimed at
    reservation (`key_ownership` rows with source `reserved`, REFERENCE.md §9.2
    step 6, §9.3) at the instant of this exchange — each a closed KeyRecord.
    Step 1 refuses a candidate among them exactly as a pinned key."""
    keys = data.get("reserved_keys")
    if keys is None:
        return []
    if not isinstance(keys, list):
        return ["reserved_keys is a list of KeyRecords"]
    errs = []
    for i, rec in enumerate(keys):
        errs.extend(f"reserved_keys[{i}]: {message} ({code})" for code, message in KP.key_problems(rec))
    return errs


def validate_enrollment_transcript(data: dict) -> list[str]:
    # the pin snapshot and the reserved claims must be states the store can hold
    # before anything is judged against them
    return (pin_before_problems(data) + pin_after_problems(data) + reserved_keys_problems(data)
            + owned_keys_problems(data) + _validate_enrollment_transcript(data))


def _validate_enrollment_transcript(data: dict) -> list[str]:
    """A `"shape": "enrollment-transcript"` fixture (conformance.md §9): the
    closed message shapes, every signature verified against the transcript's own
    committed keys, the nonce and field echoes, the §17.2.1 state walk, the
    host-scoped credential ledger, and the typed verdict — **recomputed**, so a
    fixture cannot claim an outcome the exchange does not produce."""
    errs: list[str] = []
    extra = data.keys() - ENROLL_FIXTURE_KEYS
    missing = ENROLL_FIXTURE_REQUIRED - data.keys()
    if extra or missing:
        errs.append(f"transcript keys: missing {sorted(missing)}, unexpected {sorted(extra)}")
    if not _in(data.get("expected"), {"accept", "reject"}):
        errs.append("an enrollment transcript is `accept` (the exchange commits) or `reject` "
                    "(with a typed reject_reason)")
    reason = data.get("reject_reason")
    if (reason is not None) != (data.get("expected") == "reject"):
        errs.append("a reject transcript declares exactly one reject_reason, an accept none")
    if reason is not None and not _in(reason, ENROLL_REJECT_REASONS):
        errs.append(f"reject_reason={reason!r} is not one of the typed enrollment failures "
                    f"{sorted(ENROLL_REJECT_REASONS)}")
    max_age = data.get("attestation_status_max_age", 86400)
    if not (is_int(max_age) and max_age >= 0):
        errs.append(f"attestation_status_max_age={max_age!r} is the freshness window in "
                    "seconds: a non-negative integer (default 86400)")
        data = {**data, "attestation_status_max_age": 86400}
    # TWO clocks (§17.2.1): the broker's, which the challenge carries and which
    # governs the challenge and token expiries, and the client's, which governs
    # the bootstrap freshness checks and the skew refusal.
    for member, role in (("broker_time", "the instant the broker evaluates the exchange "
                                         "(challenge and token expiry, its own root "
                                         "acceptance)"),
                         ("client_time", "the client's own clock (the attestation window, "
                                         "the status age, its root acceptance and the skew "
                                         "refusal)")):
        if not (isinstance(data.get(member), str)
                and parse_rfc3339(data[member]) is not None):
            errs.append(f"`{member}` is an RFC 3339 UTC instant: {role}")
    skew = data.get("max_clock_skew", 300)
    if not (is_int(skew) and skew >= 0):
        errs.append(f"max_clock_skew={skew!r} is client policy in seconds: a non-negative "
                    "integer (default 300)")
        data = {**data, "max_clock_skew": 300}
    epoch = data.get("client_anchor_epoch", 1)
    if not (is_int(epoch) and epoch >= 1):
        errs.append(f"client_anchor_epoch={epoch!r} is the root epoch the client already "
                    "holds: an integer >= 1 (the genesis root is epoch 1)")
        data = {**data, "client_anchor_epoch": 1}
        epoch = 1
    # The anchor state is a PAIR, so an upgraded client states BOTH halves: the
    # epoch it holds and the root it holds AT that epoch. Without the second
    # half a chain that merely reaches the right epoch — on another branch —
    # would pass, which is exactly the equivocation the binding closes (§17.2.1).
    root_role = data.get("client_current_root")
    if epoch > 1 and root_role is None:
        errs.append("a client at client_anchor_epoch > 1 states `client_current_root`, the "
                    "role naming the root it holds AT that epoch: the anchor is a PAIR, and a "
                    "chain is bound to the whole pair (§17.2.1)")
    elif epoch == 1 and root_role is not None:
        errs.append("`client_current_root` belongs to an UPGRADED anchor: at "
                    "client_anchor_epoch 1 the client holds the immutable genesis anchor and "
                    "nothing else")
    # There is NO transcript-level attestation history: a client holds none, so
    # the broker's authority is judged only against the attestations it PRESENTED
    # in this exchange's bootstrap-carrying messages, each verified against the
    # anchor at receipt (§17.2.3, authority from the wire). A renewal reaches the
    # client by being presented — in a fresh challenge, or in the
    # `EnrollStatusChallenge` of the exchange that recovers the result.

    keys = data.get("keys")
    if not isinstance(keys, dict) or not keys:
        return errs + ["`keys` maps a role to the KeyRecord the transcript's signatures name"]
    by_key_id: dict[str, tuple] = {}
    for role, record in sorted(keys.items()):
        if not _in(role, ENROLL_KEY_ROLES):
            errs.append(f"key role {role!r} is not one of {sorted(ENROLL_KEY_ROLES)}")
        for code, message in KP.key_problems(record):
            errs.append(f"keys.{role}: {message} ({code})")
        if role in ENROLL_ED25519_ROLES and isinstance(record, dict) \
                and not _in(record.get("alg"), KP.AUTHORITY_ALGS):
            errs.append(f"keys.{role}: broker and authority keys are ed25519 in v1, so a "
                        "bootstrap client can verify before any negotiation (§17.2.1)")
        if isinstance(record, dict) and isinstance(record.get("key_id"), str):
            if record["key_id"] in by_key_id:
                errs.append(f"keys.{role}: two roles share a key_id; a transcript's signers "
                            "are resolved by key_id, so they must be distinct keys")
            by_key_id[record["key_id"]] = (role, record)
    if data.get("anchor") != "authority" or "authority" not in keys:
        errs.append("the ONE client trust anchor is the domain enrollment-authority key: "
                    "`anchor` names the 'authority' role (§17.2.1)")
    if root_role is not None and root_role not in keys:
        errs.append(f"client_current_root={root_role!r} names no role in `keys`: the root the "
                    "client holds is one of the transcript's declared keys, because the chain "
                    "is bound to it")

    messages = data.get("messages")
    if not isinstance(messages, list) or not messages:
        return errs + ["`messages` is the ordered, non-empty transcript"]
    named: dict[str, list] = {}
    issued: list = []          # every credential a result issues, in transcript order
    candidate_ids: frozenset = frozenset()   # the keys the EnrollRequests name (§17.2.1)
    for index, entry in enumerate(messages):
        if not (isinstance(entry, dict) and ENROLL_ENTRY_REQUIRED <= entry.keys()
                and entry.keys() <= ENROLL_ENTRY_KEYS):
            errs.append(f"messages[{index}] is {{name, body}} plus at most "
                        f"{sorted(ENROLL_ENTRY_KEYS - ENROLL_ENTRY_REQUIRED)}")
            continue
        if "conn" in entry and not (isinstance(entry["conn"], str) and entry["conn"]):
            errs.append(f"messages[{index}].conn names the connection the message travelled "
                        f"on: a non-empty string (default {ENROLL_DEFAULT_CONN!r})")
        if "at" in entry:
            if not is_enroll_time(entry["at"]):
                errs.append(f"messages[{index}].at is the broker's observation instant for "
                            "this message: an RFC 3339 UTC date-time")
            elif entry["name"] in ENROLL_ACTION_INSTANT:
                errs.append(f"messages[{index}] is broker-signed and STATES its own instant in "
                            f"`{ENROLL_ACTION_INSTANT[entry['name']]}`; `at` is for a message "
                            "that carries none")
        if "received_at" in entry:
            if not is_enroll_time(entry["received_at"]):
                errs.append(f"messages[{index}].received_at is the CLIENT's clock when it "
                            "received this message: an RFC 3339 UTC date-time (default: the "
                            "transcript's `client_time`)")
            elif not _in(entry["name"], ENROLL_BROKER_TO_CLIENT):
                errs.append(f"messages[{index}] is a client -> broker message: only a message "
                            "the CLIENT receives has a receipt instant, and the skew and the "
                            "client-side window and freshness checks of THAT message are "
                            f"judged at it ({sorted(ENROLL_BROKER_TO_CLIENT)})")
        name = entry["name"]
        if not _in(name, ENROLL_MESSAGES):
            errs.append(f"messages[{index}]: {name!r} is not an enrollment message "
                        f"({sorted(ENROLL_MESSAGES)})")
            continue
        body = entry["body"]
        errs.extend(f"messages[{index}] {problem}"
                    for problem in enroll_message_problems(
                        name, body, data.get("reissue_path") if data.get("reissue_path")
                        in ENROLL_REISSUE_PATHS else "v1"))
        if isinstance(body, dict):
            named.setdefault(name, []).append(body)
            if name == "EnrollRequest" and isinstance(body.get("key"), dict) \
                    and isinstance(body["key"].get("key_id"), str):
                candidate_ids = candidate_ids | {body["key"]["key_id"]}
            if name in ("EnrollResult", "CredentialResult"):
                issued.append((name, body))
            elif name == "EnrollStatusResponse" and isinstance(body.get("result"), dict):
                issued.append(("EnrollResult", body["result"]))
            for path, signed in enroll_signed_objects(body):
                if path:
                    errs.extend(f"messages[{index}] {name}.{path}: {problem}"
                                for problem in enroll_nested_problems(path, signed))
                for field in ENROLL_SIG_FIELDS:
                    if field in signed:
                        check_enroll_signature(data.get("id", "?"), name, path, signed, field,
                                               by_key_id, reason, errs, candidate_ids)
    errs.extend(enroll_echo_problems(named))
    errs.extend(reissue_epoch_problems(data, named))
    errs.extend(enroll_channel_problems(data, messages, named))
    # Action-local instants (§17.2.1). The transcript's `broker_time` is the
    # exchange's OPENING instant — the first challenge's issuance, which is what
    # the client reads and compares its own clock against — and every later
    # broker-side action states its own. Those instants advance with the
    # transcript: an action the broker performs after another cannot be observed
    # before it.
    first_bootstrap = next((body for name, body, _conn, _index in enroll_entries(data)
                            if name in ENROLL_BOOTSTRAP), None)
    if first_bootstrap is not None \
            and first_bootstrap.get("broker_time") != data.get("broker_time"):
        errs.append(f"the transcript's broker_time is {data.get('broker_time')!r} but the "
                    f"exchange opens at {first_bootstrap.get('broker_time')!r}: `broker_time` "
                    "is the ISSUANCE instant, the one the client reads off the first "
                    "bootstrap-carrying message — a status challenge included — and compares "
                    "its own clock against (§17.2.1)")
    instants = enroll_action_instants(data)
    for index, (before, after) in enumerate(zip(instants, instants[1:])):
        if before is not None and after is not None and before > after:
            errs.append(f"messages[{index + 1}] is observed before messages[{index}]: a "
                        "transcript's broker instants are non-decreasing in message order — "
                        "every broker-side action is judged at its OWN instant, and they "
                        "advance with the exchange (§17.2.1, action-local instants)")
    # A host PROPOSAL's form is a closed value domain, so a malformed one is the
    # `message_malformed` verdict (recomputed below), not a fixture-shape error.
    # `delegation` is a SET wherever the authority issues one (§17.2.1, §17.2.3).
    for kind in ("EnrollToken", "enrollment.decision"):
        for body in named.get(kind, []):
            if "delegation" in body:
                errs.extend(delegation_problems(body["delegation"], f"{kind}.delegation"))

    # A transcript walks the enrollment state machine when it opens an enrollment
    # (the challenge) or POLLS one: a recovery poll is a question about a record
    # — asked from its first message, the `EnrollStatusRequest` — so a standalone
    # poll states the walk that record made, even though the exchange that made
    # it happened on an earlier connection, and even when the poll is refused
    # before it is answered.
    walks = bool(named.get("EnrollChallenge") or named.get("EnrollStatusRequest")
                 or named.get("EnrollStatus"))
    states = data.get("states")
    scope: dict = {}
    derived = derive_enrollment_verdict(data, named, errs, scope)
    record_unchanged = reason in ENROLL_RECORD_UNCHANGED or bool(scope.get("record_unchanged"))
    # The one refusal that CHANGES the record (REFERENCE.md §17.7): the restart
    # re-drive of a `committing` record whose subject was retired meanwhile
    # fails the record — it can never finalize once the retirement is absorbing
    # and must reach a terminal — while writing nothing else. Every other
    # actor_retired / principal_suspended refusal leaves the record where it was.
    # The exemption is keyed on what it means: THIS transcript re-drives the
    # genesis — its enrollment exchange (the proof, or at least the request and
    # its challenge) is present — not merely on a crash marker; a poll-only
    # transcript about a crashed record is a read and leaves the record where
    # it was, whatever `crash_after` says.
    redrives_genesis = bool(named.get("EnrollProof")) or bool(named.get("EnrollRequest") and named.get("EnrollChallenge"))
    if reason == "actor_retired" and data.get("crash_after") == "committing" and redrives_genesis:
        record_unchanged = False
    if walks:
        errs.extend(enroll_state_walk_problems(states, data, named))
        if isinstance(states, list) and states and set(states) <= ENROLL_STATES:
            # Where the record ENDS must agree with the transcript's outcome: an
            # exchange that commits reaches `committed` (and `activated` once the
            # credential is first used); a refusal is terminal, and a client that
            # aborts at the challenge leaves the broker's record at `challenged`.
            if data.get("client_abort") is True:
                # A client abort writes NOTHING to the broker's record. A
                # transcript that OPENS the enrollment leaves it at 'challenged';
                # one that only POLLS a record committed on an earlier connection
                # leaves it exactly where it stood, so it never reaches a
                # terminal either (§17.2.1).
                if named.get("EnrollChallenge") or named.get("CredentialChallenge"):
                    if states != ["challenged"]:
                        errs.append("a client abort at the challenge leaves the broker's record "
                                    f"at 'challenged': the walk is {states}")
                elif states[-1] in ENROLL_TERMINAL:
                    errs.append("a client abort writes nothing: a recovery poll the client "
                                "refuses leaves the record at the state it was in, not at the "
                                f"terminal {states[-1]!r}")
            elif data.get("expected") == "accept":
                if states[-1] == "expired" and (
                        "committed" in states
                        or ("record_expires_at" in data and not named.get("EnrollResult")
                            and not _enroll_carried_result(named))):
                    pass        # the record deadline passed (§17.2.1), after its commit
                                # or before it (nothing then to undo)
                elif states[-1] == "committing" and data.get("crash_after") == "committing" \
                        and "record_expires_at" in data:
                    pass        # mid re-drive at the deadline: committing is not swept
                elif states[-1] not in {"committed", "activated"}:
                    errs.append(f"an accepted enrollment ends at 'committed' (or 'activated' "
                                f"once used, or 'expired' once its record deadline passed), "
                                f"not {states[-1]!r}")
            elif record_unchanged:
                # `authority_invalid` refuses the broker-side action before it
                # writes (a decision is a Phase A rejection of the EVENT),
                # `session_mismatch` refuses a message on a connection that holds
                # no nonce for it, and `status_replayed` — or a `challenge_expired`
                # on a POLL — refuses a read-only question about a record that
                # already reached its state. Either way the enrollment record is
                # unchanged, so the walk ends at the state it was already in —
                # never a terminal (§17.2.1).
                state_before = data.get("record_state_before")
                if state_before is not None and not _in(state_before, ENROLL_STATES):
                    errs.append(f"record_state_before={state_before!r} is not an enrollment state")
                elif state_before is not None and states[-1] != state_before:
                    errs.append(f"{reason!r} refuses one action and writes nothing: the record "
                                f"was {state_before!r} before it, so the walk ends there, not "
                                f"at {states[-1]!r}")
                elif states[-1] in ENROLL_TERMINAL and state_before is None:
                    errs.append(f"{reason!r} refuses one action and writes nothing: the record "
                                f"is unchanged, so the walk ends at the state it was in, not "
                                f"at the terminal {states[-1]!r} — unless the record was "
                                "ALREADY terminal, which the transcript states in "
                                "`record_state_before`")
                if states[-1] in ENROLL_TERMINAL and state_before == states[-1]:
                    errs.extend(_preserved_terminal_problems(data, named, reason))
            else:
                terminal = "rejected" if reason == "approval_rejected" else "failed"
                if scope.get("record_expired"):
                    # the record deadline reached the record before the proof did:
                    # the record is `expired` (the deadline's own sweep), not
                    # `failed`, because the refusal is of a message to a record
                    # that was already gone
                    terminal = "expired"
                if states[-1] != terminal:
                    errs.append(f"a {reason!r} enrollment ends at {terminal!r}, "
                                f"not {states[-1]!r}")
    elif "states" in data:
        errs.append("this transcript opens no enrollment, so it walks no enrollment state "
                    "machine: a credential re-issuance is a credential operation (§17.2.2), "
                    "and a client that aborts at the PREFLIGHT never reaches a broker record "
                    "at all (§17.2.1)")
    elif data.get("client_abort") is True and not named.get("EnrollHelloResult"):
        errs.append("a client abort with no state walk aborts at the preflight; this "
                    "transcript carries no EnrollHelloResult")
    if derived != reason:
        errs.append(f"the recomputed outcome is {derived or 'accept'}, but the fixture "
                    f"declares {reason or 'accept'}")
    # Which SIDE refuses. Four codes are the client's own checks against its
    # anchor; `message_malformed` belongs to whichever side RECEIVES the
    # offending message, so a malformed broker→client message is a client abort
    # and a malformed client→broker message is an ordinary broker refusal. And
    # `authority_invalid` belongs to both sides, because authority is verifiable
    # FROM THE WIRE: a client that reads an action's instant off a message it
    # received judges it against the attestations the broker presented and aborts
    # on its own, while an instant only the delivery states is the broker
    # refusing its own action before it writes (§17.2.3).
    malformed = enroll_first_malformed(data)
    client_decided = (reason in ENROLL_CLIENT_REASONS
                      or bool(scope.get("client_decided"))
                      or (reason == "message_malformed" and malformed is not None
                          and _in(malformed[1], ENROLL_BROKER_TO_CLIENT)))
    if data.get("client_abort") is True:
        if not client_decided:
            errs.append(f"client_abort is for the checks a client makes holding only its "
                        f"anchor {sorted(ENROLL_CLIENT_REASONS)} — a message_malformed or an "
                        f"authority_invalid the client RECEIVED "
                        f"{sorted(ENROLL_BROKER_TO_CLIENT)} — not {reason!r}"
                        + (f" on a {malformed[1]} the broker receives"
                           if reason == "message_malformed" and malformed else ""))
        if named.get("EnrollProof") or named.get("CredentialProof"):
            errs.append("a client that aborts at the challenge never sends a proof")
    elif client_decided:
        errs.append(f"{reason!r} is decided by the client"
                    + (f" against the {malformed[1]} it received"
                       if reason == "message_malformed" and malformed
                       else " against a broker instant it read off a message it received"
                       if scope.get("client_decided") else " against its anchor")
                    + "; the fixture must declare client_abort: true")
    errs.extend(record_deadline_problems(data, named, states))
    errs.extend(nonce_effect_problems(data, named, states))
    errs.extend(refusal_declaration_problems(data, named))
    check_credential_ledger(data, named, issued, errs)
    check_attestation_round_trip(data, named, keys, errs)
    return errs


# --- The refusal-precedence matrix (PROTOCOL.md §17.2.1, what a refusal writes) --

# The normative CHECK ORDER of the codes a message to the broker can earn, first
# check first (PROTOCOL.md §17.2.1). `authority_invalid` — the broker's own
# authority at the action's instant — sits before the proof signature, the
# session binding, the challenge expiry and the replay check.
ENROLL_CHECK_ORDER = ("message_malformed", "clock_skew", "broker_unanchored",
                      "attestation_stale", "attestation_revoked", "authority_invalid",
                      "proof_invalid", "session_mismatch", "challenge_expired",
                      "proof_replayed")
# The refusals that write nothing, whatever else is wrong with the message.
ENROLL_WRITES_NOTHING = frozenset({"message_malformed", "clock_skew", "broker_unanchored",
                                   "attestation_stale", "attestation_revoked",
                                   "authority_invalid", "session_mismatch", "proof_replayed"})
MATRIX_KEYS = {"id", "category", "shape", "expected", "description", "order", "rows"}
MATRIX_ROW_KEYS = {"defects", "before", "reject_reason", "after", "witness"}
MATRIX_ROW_REQUIRED = MATRIX_ROW_KEYS - {"witness"}
# A record and the state of its enrollment `nonce_b`: a record that has not yet
# received its proof holds an UNSPENT nonce, a committed one a SPENT nonce.
MATRIX_RECORD_NONCE = {"challenged": "unspent", "committed": "spent", "failed": "spent"}


def refusal_effect(code: str, before: dict) -> dict:
    """What the refusal `code` writes against `before` = {record, nonce_b}
    (PROTOCOL.md §17.2.1). `authority_invalid` and the other refusals that write
    nothing leave both unchanged; so does ANY refusal of a message under an
    already-spent nonce, because the first presentation settled the record; only a
    FIRST presentation refused after session binding fails the record and spends
    its nonce."""
    if code in ENROLL_WRITES_NOTHING or before.get("nonce_b") == "spent":
        return dict(before)
    return {"record": "failed", "nonce_b": "spent"}


def validate_refusal_matrix(data: dict) -> list[str]:
    errs: list[str] = []
    extra, missing = data.keys() - MATRIX_KEYS, MATRIX_KEYS - data.keys()
    if extra or missing:
        errs.append(f"matrix keys: missing {sorted(missing)}, unexpected {sorted(extra)}")
    if data.get("category") != "enrollment":
        errs.append("the refusal matrix is an `enrollment` fixture")
    if data.get("order") != list(ENROLL_CHECK_ORDER):
        errs.append("`order` is the normative check order of PROTOCOL.md §17.2.1, first check "
                    f"first: {list(ENROLL_CHECK_ORDER)}")
    rows = data.get("rows")
    if not isinstance(rows, list) or not rows:
        return errs + ["`rows` is a non-empty list"]
    seen: set = set()
    for n, row in enumerate(rows):
        where = f"rows[{n}]"
        if not isinstance(row, dict) or MATRIX_ROW_REQUIRED - row.keys() or row.keys() - MATRIX_ROW_KEYS:
            errs.append(f"{where} is {sorted(MATRIX_ROW_REQUIRED)} (+ optional witness)")
            continue
        defects, before, after = row["defects"], row["before"], row["after"]
        if not (isinstance(defects, list) and defects and len(set(defects)) == len(defects)
                and all(_in(d, ENROLL_CHECK_ORDER) for d in defects)):
            errs.append(f"{where}.defects: a non-empty set of codes from the check order")
            continue
        key = tuple(sorted(defects))
        if key in seen:
            errs.append(f"{where}: the defect set {list(key)} appears twice")
        seen.add(key)
        if not (isinstance(before, dict) and before.keys() == {"record", "nonce_b"}
                and MATRIX_RECORD_NONCE.get(before.get("record")) == before.get("nonce_b")
                and before.get("record") != "failed"):
            errs.append(f"{where}.before: {{record: challenged, nonce_b: unspent}} or "
                        "{record: committed, nonce_b: spent} — a record that has not received "
                        "its proof holds an unspent nonce, a committed one a spent nonce")
            continue
        if "proof_replayed" in defects and before["nonce_b"] != "spent":
            errs.append(f"{where}: a replay presents a nonce that is already spent")
        code = next(c for c in ENROLL_CHECK_ORDER if c in defects)
        if row["reject_reason"] != code:
            errs.append(f"{where}: the first check the message fails is {code!r} (check order "
                        f"{list(ENROLL_CHECK_ORDER)}), but the row declares {row['reject_reason']!r}")
        expected_after = refusal_effect(code, before)
        if after != expected_after:
            errs.append(f"{where}: {code!r} against {before} writes {expected_after}, but the row "
                        f"declares {after}")
    return errs


def nonce_effect_problems(data: dict, named: dict, states) -> list[str]:
    """`nonce_effect` = {before, after}: the durable state of the exchange's
    `nonce_b` over the transcript (PROTOCOL.md §17.2.1, what a refusal writes).
    A proof the broker RECEIVED consumes the nonce, whatever then happens to the
    record, so a first proof refused at the record deadline spends it too (the
    record walks `proof_received -> expired`); a sweep alone, with no proof, and a
    refusal before the proof is received (`authority_invalid`, which writes
    nothing) leave it unspent."""
    declared = data.get("nonce_effect")
    if declared is None:
        return []
    if not (isinstance(declared, dict) and declared.keys() == {"before", "after"}
            and all(_in(v, {"unspent", "spent"}) for v in declared.values())):
        return ["`nonce_effect` is {before, after}: each 'unspent' or 'spent'"]
    errs: list[str] = []
    opens = bool(named.get("EnrollChallenge"))
    if opens and declared["before"] != "unspent":
        errs.append("nonce_effect.before: a challenge the transcript issues starts unspent")
    received = isinstance(states, list) and "proof_received" in states
    expected = "spent" if received else declared["before"]
    if declared["after"] != expected:
        errs.append(f"nonce_effect.after is {declared['after']!r}, but the record "
                    f"{'received' if received else 'never received'} the proof: its nonce_b is "
                    f"{expected!r} (a received proof consumes it; a sweep alone or a refusal "
                    "before the proof is received leaves it as it was)")
    return errs


def refusal_declaration_problems(data: dict, named: dict) -> list[str]:
    """`refusal` = {defects, before, after}: what a matrix witness demonstrates
    (conformance.md §9). The declared code is the first defect in the check order,
    the effect is the rule's, and every defect that can be read off the messages
    mechanically (a foreign session, a replay, a late presentation) is really
    there, so a witness cannot be named for a defect it does not exhibit."""
    declared = data.get("refusal")
    if declared is None:
        return []
    if not (isinstance(declared, dict) and declared.keys() == {"defects", "before", "after"}
            and isinstance(declared["defects"], list) and declared["defects"]
            and all(_in(d, ENROLL_CHECK_ORDER) for d in declared["defects"])
            and isinstance(declared["before"], dict) and isinstance(declared["after"], dict)):
        return ["`refusal` is {defects: [codes], before: {record, nonce_b}, after: {record, nonce_b}}"]
    errs: list[str] = []
    defects, before = declared["defects"], declared["before"]
    code = next(c for c in ENROLL_CHECK_ORDER if c in defects)
    if data.get("reject_reason") != code:
        errs.append(f"refusal: the first defect in the check order is {code!r}, but the transcript "
                    f"is refused with {data.get('reject_reason')!r}")
    if declared["after"] != refusal_effect(code, before):
        errs.append(f"refusal: {code!r} against {before} writes {refusal_effect(code, before)}, "
                    f"not {declared['after']}")
    if "session_mismatch" in defects and enroll_session_mismatch(data) is None:
        errs.append("refusal names session_mismatch, but no message answers a nonce on another "
                    "connection")
    seen: set = set()
    repeated = late = False
    issuers = {c.get("nonce_b"): c for kind in ("EnrollChallenge", "CredentialChallenge")
               for c in named.get(kind, [])}
    instants = enroll_action_instants(data)
    for name, body, _conn, index in enroll_entries(data):
        if name not in ("EnrollProof", "CredentialProof"):
            continue
        pair = (body.get("nonce_c"), body.get("nonce_b"))
        repeated = repeated or pair in seen
        seen.add(pair)
        issuer = issuers.get(body.get("nonce_b"))
        expires = _instant(issuer.get("expires_at")) if issuer else None
        late = late or (expires is not None and instants[index] is not None
                        and instants[index] > expires)
    if "proof_replayed" in defects and not repeated:
        errs.append("refusal names proof_replayed, but no nonce pair is presented twice")
    if "challenge_expired" in defects and not late:
        errs.append("refusal names challenge_expired, but no presentation is processed after its "
                    "challenge's nonce window")
    if "proof_invalid" in defects and code != "proof_invalid" and not any(
            _sig_key_id(p) != (data.get("keys", {}).get("candidate") or {}).get("key_id")
            for p in named.get("EnrollProof", [])):
        errs.append("refusal names proof_invalid, but every proof is signed by the candidate key")
    return errs


def refusal_matrix_witness_problems(matrix: dict, by_id: dict) -> list[str]:
    """Every `witness` is a real transcript that earns the row's typed verdict AND
    demonstrates the row: it declares the same defects and the same record / nonce
    projections (`refusal`), which the transcript validator checks against its
    messages."""
    errs: list[str] = []
    for n, row in enumerate(matrix.get("rows") or []):
        witness = row.get("witness") if isinstance(row, dict) else None
        if witness is None:
            continue
        other = by_id.get(witness)
        if other is None:
            errs.append(f"rows[{n}].witness {witness!r} names no fixture")
        elif other.get("shape") != ENROLLMENT_SHAPE or other.get("reject_reason") != row.get("reject_reason"):
            errs.append(f"rows[{n}].witness {witness!r} is not an enrollment transcript refused "
                        f"with {row.get('reject_reason')!r}")
        else:
            shown = other.get("refusal")
            if not (isinstance(shown, dict)
                    and sorted(shown.get("defects") or []) == sorted(row.get("defects") or [])
                    and shown.get("before") == row.get("before")
                    and shown.get("after") == row.get("after")):
                errs.append(f"rows[{n}].witness {witness!r} does not declare this row's defects "
                            "and record / nonce effects in its `refusal` member")
    return errs


def _paired(items: list, index: int):
    """The message an indexed one pairs with: index-wise when the transcript
    carries several exchanges, and the single one when it carries one (a lost
    reply re-sends the same proof against the same challenge)."""
    if not items:
        return None
    return items[index] if index < len(items) else items[-1]


ENROLL_PREFLIGHT_COPIED = ("broker_attestation", "attestation_status", "root_chain")


def enroll_channel_problems(data: dict, messages: list, named: dict) -> list[str]:
    """The two channel traces of §17.2.1. **Loopback**: the credential file is
    the server authentication and there is no preflight. **Off-host**: the
    transcript MUST open with `EnrollHello` / `EnrollHelloResult` before any
    request, because the client authenticates the TLS peer from its anchor
    before a secret crosses the channel; `tls_key` is the server certificate's
    public key, and the challenge repeats the preflight's attestation verbatim
    so the transcript stays self-contained. The preflight binds the CONNECTION
    it ran on; a request on a connection with no completed preflight of its own
    is the derived `session_mismatch` verdict (`enroll_unpreflighted_request`),
    not a shape error, so the transcript that shows it is a valid negative."""
    errs: list[str] = []
    channel = data.get("channel")
    if not _in(channel, ENROLL_CHANNELS):
        return [f"`channel` is {sorted(ENROLL_CHANNELS)}, got {channel!r}"]
    names = [entry["name"] for entry in messages
             if isinstance(entry, dict) and isinstance(entry.get("name"), str)]
    hello_names = [name for name in names if name.startswith("EnrollHello")]
    if channel == "loopback":
        if hello_names:
            errs.append("a loopback transcript carries no preflight: the credential file at "
                        "mode 0600 IS the server authentication, and no TLS is used")
        if "tls_key" in data:
            errs.append("`tls_key` belongs to the off-host TLS trace only")
        return errs
    if not is_canonical_b64u_key(data.get("tls_key")):
        errs.append("an off-host transcript states `tls_key`: the TLS server certificate's "
                    "public key, as unpadded base64url — the attested delegated key IS the "
                    "broker's TLS identity key")
    if names == ["EnrollHello"] and data.get("reject_reason") == "message_malformed":
        # The broker refuses the preflight REQUEST itself, so there is no answer
        # to pair it with: the transcript is that one message (§17.2.1).
        return errs
    requests = ENROLL_REQUESTS
    if names[:2] != ["EnrollHello", "EnrollHelloResult"]:
        errs.append("an off-host transcript opens with the secret-free preflight "
                    "EnrollHello / EnrollHelloResult, before any request: the client "
                    f"authenticates the TLS peer from its anchor first, got {names[:2]}")
    elif any(name in requests for name in names[:2]):
        errs.append("no request precedes the preflight")
    for index, name in enumerate(names):
        if name in requests and "EnrollHelloResult" not in names[:index]:
            errs.append(f"messages[{index}] {name} is sent before the preflight answer: no "
                        "secret crosses the channel until the peer is authenticated")
            break
    hello = (named.get("EnrollHello") or [None])[0]
    result = (named.get("EnrollHelloResult") or [None])[0]
    if hello is not None and result is not None and hello.get("nonce_h") != result.get("nonce_h"):
        errs.append("EnrollHelloResult.nonce_h does not echo the hello's")
    for challenge in named.get("EnrollChallenge", []) + named.get("CredentialChallenge", []):
        for member in ENROLL_PREFLIGHT_COPIED:
            if result is not None and challenge.get(member) != result.get(member):
                errs.append(f"the challenge's {member} is not the preflight's: the challenge "
                            "repeats the attestation verbatim so the transcript is "
                            "self-contained (§17.2.1)")
    return errs


def is_canonical_b64u_key(value) -> bool:
    return KP.b64u_decode(value) is not None


def enroll_echo_problems(named: dict) -> list[str]:
    """Anti-replay binding (§17.2.1): the challenge echoes the request's
    `nonce_c`, the proof carries BOTH nonces plus `broker_id` and `host_id`, and
    a status response answers the poll's own `nonce_s` and `enrollment_id`. A
    transcript may carry SEVERAL exchanges (two concurrent re-issuances, or a
    retry after a lost reply), so requests, challenges and proofs are paired in
    order."""
    errs: list[str] = []
    for request_name, challenge_name, proof_name, members in (
            ("EnrollRequest", "EnrollChallenge", "EnrollProof",
             ("enrollment_id", "nonce_c", "nonce_b", "broker_id", "host_id")),
            ("CredentialRequest", "CredentialChallenge", "CredentialProof",
             ("nonce_c", "nonce_b", "broker_id", "actor_id", "host_id"))):
        requests = named.get(request_name) or named.get("HostEnrollRequest", [])
        challenges = named.get(challenge_name, [])
        for index, challenge in enumerate(challenges):
            request = _paired(requests, index)
            if request is not None and challenge.get("nonce_c") != request.get("nonce_c"):
                errs.append(f"{challenge_name}.nonce_c does not echo the request's: the client "
                            "aborts an exchange that is not its own")
            if challenge.get("nonce_c") == challenge.get("nonce_b"):
                errs.append(f"{challenge_name}: nonce_c and nonce_b must differ")
        presented: set = set()
        for index, proof in enumerate(named.get(proof_name, [])):
            challenge = _paired(challenges, index)
            if challenge is None:
                continue
            # A message under nonces an earlier presentation already spent is
            # judged as a replay (or an identical retry) BEFORE its content is
            # weighed (§17.2.1, check order), so its members are not held to the
            # challenge: a replay under CHANGED bytes is exactly this case.
            spent = (proof.get("nonce_c"), proof.get("nonce_b"))
            if spent in presented:
                continue
            presented.add(spent)
            for member in members:
                if proof.get(member) != challenge.get(member):
                    errs.append(f"{proof_name}.{member} does not match its challenge: the "
                                "signed proof binds the exchange, the broker and the host "
                                "(a mismatched `expires_at` is the typed `challenge_expired`)")
    # The two-step recovery poll (§17.2.1): the challenge echoes the request's
    # `nonce_s` and adds the broker's own `nonce_b`, the poll answers BOTH, and
    # the response echoes the poll's `nonce_s`. A REPEATED presentation is not a
    # broken transcript: the broker consumed `nonce_b` with its first answer, so
    # the second is the typed `status_replayed` refusal, derived in
    # `derive_enrollment_verdict` and declared by the fixture.
    challenges = named.get("EnrollStatusChallenge", [])
    for index, challenge in enumerate(challenges):
        request_body = _paired(named.get("EnrollStatusRequest", []), index)
        if request_body is not None and challenge.get("nonce_s") != request_body.get("nonce_s"):
            errs.append("EnrollStatusChallenge.nonce_s does not echo the status request's: "
                        "nonce_s is the CLIENT's echo through the whole two-step poll")
        if challenge.get("nonce_s") == challenge.get("nonce_b"):
            errs.append("EnrollStatusChallenge: nonce_s and nonce_b must differ")
    for index, poll in enumerate(named.get("EnrollStatus", [])):
        challenge = _paired(challenges, index)
        if challenge is None:
            continue
        for member in ("enrollment_id", "nonce_s", "nonce_b"):
            if poll.get(member) != challenge.get(member):
                errs.append(f"EnrollStatus.{member} does not match its status challenge: the "
                            "signed poll answers ONE broker-issued nonce, for one enrollment")
    for request_body, response in zip(named.get("EnrollStatus", []),
                                      named.get("EnrollStatusResponse", [])):
        if request_body.get("nonce_s") != response.get("nonce_s"):
            errs.append("an EnrollStatus response is signed over the poll's own nonce_s")
        if request_body.get("enrollment_id") != response.get("enrollment_id"):
            errs.append("an EnrollStatus response answers about the polled enrollment_id")
    return errs


def effective_attestation(attestations, broker_id, at):
    """The **effective attestation** of one broker principal at instant `at`,
    selected from a set of attestations (§17.2.3) — deterministic, so two
    implementations reading the same attestation state pick the same pin. On the
    enrollment channel that set is exactly what the broker PRESENTED on the wire
    (`enroll_presented_attestations`); in the control plane it is the attestation
    state the fixture declares:

    1. a revocation form for the broker leaves it with NO effective attestation
       (the principal keeps its identity and holds no authority);
    2. otherwise the candidates are its attesting forms with
       `not_before <= at` — an attestation that has not activated yet is not a
       candidate, however valid its signature;
    3. the effective one is the candidate with the GREATEST `not_before`, so a
       newer attestation permanently supersedes the older ones even while their
       own windows still hold;
    4. two candidates sharing that greatest `not_before` are ambiguous: the
       authority MUST NOT issue two attestations for one broker with equal
       `not_before`, so the broker has no effective attestation rather than a
       pin chosen by list order.

    Returns `(attestation, None)` or `(None, why)`."""
    mine = [a for a in attestations if isinstance(a, dict) and a.get("broker_id") == broker_id]
    if not mine:
        return None, ("it is neither the domain authority principal nor a broker with any "
                      "attestation")
    if any(a.get("revoked") is True for a in mine):
        return None, "this broker's attestation is revoked"
    if at is None:
        return None, "`broker_time` is not an RFC 3339 UTC instant, so nothing can be selected"
    candidates = [(start, a) for a in mine for start in [_instant(a.get("not_before"))]
                  if start is not None and start <= at]
    if not candidates:
        return None, "no attestation for this broker has activated at broker_time"
    latest = max(start for start, _a in candidates)
    current = [a for start, a in candidates if start == latest]
    if len(current) > 1:
        return None, ("two attestations for this broker share the greatest not_before: the "
                      "authority MUST NOT issue two attestations for one broker with equal "
                      "not_before, so there is no effective attestation to pin")
    return current[0], None


def authority_event_problems(data: dict, event: dict) -> list[str]:
    """Who may publish an Authority-family (or authority-driven) control event
    (§17.2.3, §9). A **broker is a principal**: its `actor.id` is its
    `broker_id` and its pinned key is the `broker_key` of its EFFECTIVE
    attestation, so Phase A is the ordinary rule — the envelope `sig` verifies
    against the ACTOR's own pin (`sig_invalid` otherwise) — and the *authority*
    over the subject is a separate check: the actor is the domain authority
    principal, or its effective attestation still holds at `broker_time`
    (`authority_invalid` otherwise).

    The check order is fixed: no effective attestation (none, ambiguous, or
    revoked) → `authority_invalid`; the envelope signature against the pin →
    `sig_invalid`; the pinned attestation's expiry → `authority_invalid`.

    A **genesis `identity.revision`** (`authority: "enrollment"`,
    `key_epoch: 1`) has exactly ONE route: the broker that committed the
    enrollment publishes it as the broker principal, signed with its effective
    attested key. Published by any other principal — the domain authority
    principal included, root-signed on its own stream — it is
    `authority_invalid`. Non-genesis `authority: "enrollment"` revisions (an
    operator rotation or revocation, `key_epoch >= 2`) keep both routes.

    The fixture states what it is judged under: `authority_key` (the domain
    root), `authority_actor_id` (the authority principal), `attestations` (the
    attestation state) and `broker_time`."""
    errs: list[str] = []
    root = data.get("authority_key")
    actor_id = (event.get("actor") or {}).get("id")
    broker_time = _instant(data.get("broker_time"))
    attestations = data.get("attestations") or []
    if not isinstance(attestations, list):
        return ["`attestations` is the list of attestation artifacts this fixture is judged "
                "under (§17.2.3)"]
    for artifact in attestations:
        errs.extend(f"attestations: {problem}" for problem in
                    artifact_signature_problems(artifact, "attestation artifact", root)
                    if isinstance(artifact, dict))
    payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
    genesis = (event.get("type") == "identity.revision"
               and payload.get("authority") == "enrollment"
               and payload.get("key_epoch") == 1)
    if actor_id == data.get("authority_actor_id"):
        pin, authority = root, not genesis
        why = ("a genesis identity.revision has ONE route: the broker that committed the "
               "enrollment publishes it as the broker principal, signed with its effective "
               "attested key — the domain authority principal has no genesis route")
    else:
        current, why = effective_attestation(attestations, actor_id, broker_time)
        pin = current.get("broker_key") if current is not None else None
        valid_until = _instant(current.get("valid_until")) if current is not None else None
        authority = (broker_time is not None and valid_until is not None
                     and broker_time <= valid_until)
        if current is not None:
            why = ("the effective attestation's valid_until has passed at broker_time; a newer "
                   "attestation permanently supersedes the older ones, so an older window that "
                   "still holds does not restore the authority")
    if pin is None:
        errs.append(f"authority_invalid: the publisher {actor_id!r} has no effective "
                    f"attestation at broker_time — {why}. No other principal has authority in "
                    "v1 (§17.2.3)")
        return errs
    if not _verify_signed(producer_core_of(event), pin):
        errs.append("sig_invalid: the envelope signature does not verify against the actor's "
                    "own pin over the JCS producer-signed core; a broker publishes as ITSELF "
                    "with the key its EFFECTIVE attestation names, so neither the root key nor "
                    "a superseded broker key is that principal's signature (§9, §17.2.3)")
        return errs
    if not authority:
        errs.append(f"authority_invalid: {why} (§17.2.3)")
    return errs


def check_attestation_round_trip(data: dict, named: dict, keys: dict, errs: list[str]) -> None:
    """`logged_event` proves the **portable artifact** claim of §17.2.1/§17.2.3:
    the `authority.attestation` event's `payload` — inner `sig` included — is the
    object a challenge carries, byte for byte. The event's envelope signature and
    the artifact's inner signature are both verified against the anchor, and the
    payload must deep-equal the challenge's `broker_attestation`."""
    event = data.get("logged_event")
    if event is None:
        return
    if not (event_shaped(event) and event.get("type") == "authority.attestation"):
        errs.append("`logged_event` is a full authority.attestation envelope (§17.2.3)")
        return
    anchor = keys.get(data.get("anchor"))
    errs.extend(f"logged_event: {problem}"
                for problem in validate_event(event, authority_key=anchor,
                                              authority_actor_id=data.get("authority_actor_id")))
    if not _verify_signed(producer_core_of(event), anchor):
        errs.append("logged_event: the envelope sig does not verify against the authority "
                    "principal's key over the JCS producer-signed core (§4.7)")
    payload = event.get("payload")
    for challenge in named.get("EnrollChallenge", []) + named.get("CredentialChallenge", []):
        if challenge.get("broker_attestation") != payload:
            errs.append("the challenge's broker_attestation is not the logged event's payload: "
                        "the artifact is carried VERBATIM, so the two objects are equal and "
                        "verify identically against the anchor (§17.2.1, §17.2.3)")


# ---------------------------------------------------------------------------
# identity.revision traces (PROTOCOL.md §17.2; conformance.md §1d)
# ---------------------------------------------------------------------------

IR_FIXTURE_REQUIRED = {"id", "category", "shape", "description", "expected", "subject", "steps"}
IR_FIXTURE_KEYS = IR_FIXTURE_REQUIRED | {"reject_reason", "remote"}
IR_STATES = {"pinned", "suspended", "retired", "unattested"}   # unattested: a BROKER before its first attestation
IR_SUBJECT_KINDS = {"ordinary", "broker", "root"}
# The subject carries its CURRENT KEY as a label (null while suspended or
# retired). Optional: the labels of keys its own pin history already holds, and
# of keys held by any OTHER history this domain holds — a local principal's, a
# broker attestation's, the root's, or an APPLIED remote copy's (§17.2: a key
# belongs to one principal for all time, in every history a domain holds).
IR_SUBJECT_KEYS = {"kind", "state", "key_epoch", "key", "credential"}   # credential: the label of the active credential, null when none
IR_SUBJECT_OPTIONAL_KEYS = {"history_keys", "other_keys"}
IR_REMOTE_KEYS = {"state", "key_epoch", "key", "cursor", "history_keys"}
IR_REMOTE_OPTIONAL_KEYS = {"other_keys", "reserved_keys"}
# history_keys (REQUIRED, [] at genesis): the copy's OWN pin_history before the
# trace, in epoch order — a prefix of the home's, since a copy replicates the
# subject's history (§14.6); with its current key it fixes the copy's POSITION
# in the home's ordered key list, which every applied rotation and every
# operator resolution advances. The copy retains every key it applies, and a
# rotation back to any of them is a key_collision (a divergent source; §9.3,
# §14.2). other_keys: keys OTHER histories at the remote domain hold (a
# collision); reserved_keys: keys a pending LOCAL rotation there has claimed
# at reservation (a deferral).
IR_STEP_KINDS = {"revision", "attest", "publish", "append", "apply", "crash", "barrier", "reissue"}
IR_ROUTES = {"self", "authority"}
IR_PUBLISHERS = {"root", "broker", "root-other-domain", "broker-other-domain"}
IR_OPS = {"rotation", "revocation"}
IR_PHASES = {"transport", "A", "B", "log", "crash", "barrier", "apply"}
IR_RESULTS = {"accept", "reject", "reserved", "appended", "pending", "applied", "re-applied", "discarded",
              "resolved", "deferred"}
IR_REVISION_KEYS = {"kind", "route", "publisher", "operation", "retire", "key_epoch",
                    "signer_epoch", "key", "reserve_only", "append_only", "outcome", "after"}
IR_ATTEST_KEYS = {"kind", "key", "revoke", "outcome", "after"}   # revoke: the revocation form — the broker's retirement
IR_PUBLISH_KEYS = {"kind", "credential", "reserve_only", "append_only", "outcome"}   # credential: a label; default the active one
IR_APPLY_KEYS = {"kind", "operation", "retire", "key_epoch", "key", "origin_seq", "resolve", "outcome", "after"}
IR_APPEND_KEYS = {"kind", "outcome"}
IR_CRASH_KEYS = {"kind", "outcome"}
IR_BARRIER_KEYS = {"kind", "outcome", "after"}
IR_REISSUE_KEYS = {"kind", "credential", "outcome"}   # credential: the label the re-issuance mints
IR_OUTCOME_KEYS = {"phase", "result", "reject_reason", "sequence_consumed"}
# The abstract post-state an accepted effect MUST assert in full: the pin state,
# epoch AND KEY, the credential ledger and the stream registry (§17.2 — the
# effect is one transaction), plus the replication cursor at a remote (§14.6).
IR_LOCAL_AFTER_KEYS = {"state", "key_epoch", "key", "credentials", "streams"}
IR_REMOTE_AFTER_KEYS = {"state", "key_epoch", "key", "streams", "cursor"}
IR_REASONS = {
    "principal_retired", "principal_suspended", "credential_revoked",   # the transport fence
    "authority_invalid", "sig_invalid",                                 # Phase A
    "actor_retired", "identity_conflict", "identity_revision_stale_epoch",
    "identity_epoch_gap", "retire_not_authorized", "key_already_enrolled",  # Phase B
    "apply_out_of_order",                                               # a remote applying out of order
    "key_collision",     # a remote applying a key another history it holds already binds (§17.2)
}


def _ir_local_view(subject: dict) -> dict:
    return {"state": subject["state"], "key_epoch": subject["key_epoch"], "key": subject["key"],
            "credentials": subject.get("credential") or "revoked",   # the ACTIVE credential's label
            "streams": "retired" if subject.get("streams_retired", False) else "live"}


def _ir_remote_view(remote: dict) -> dict:
    return {"state": remote["state"], "key_epoch": remote["key_epoch"], "key": remote["key"],
            "streams": "retired" if remote.get("streams_retired", False) else "live",
            "cursor": remote["cursor"]}


def _ir_transport(subject: dict, credential) -> str | None:
    """Gate 0 — the transport fence on the credential a request arrives on: the
    subject's state names the refusal when both it and a revoked credential
    hold; otherwise a credential that is not the subject's ACTIVE one — revoked
    by a suspension, a retirement, a restore or a re-issuance — is
    `credential_revoked` (§17.2)."""
    if subject["state"] == "retired":
        return "principal_retired"
    if subject["state"] == "suspended":
        return "principal_suspended"
    if credential is None or subject.get("credential") is None or credential != subject["credential"]:
        return "credential_revoked"
    return None


def _ir_known_keys(subject: dict) -> set:
    return set(subject.get("keys_seen", ())) | set(subject.get("other_keys", ()))


def ir_effect(subject: dict, step: dict) -> dict:
    """The complete effect an ACCEPTED revision has on the subject (§17.2): the
    pin — state, epoch and KEY — and for a revocation every credential; for a
    retirement every stream too, with the accepted epoch frozen on the pin."""
    e = step["key_epoch"]; op = step["operation"]; nxt = dict(subject)
    if op == "rotation":
        nxt.update(state="pinned", key_epoch=e, key=step["key"])   # a restore when suspended
        # a restore never revives a credential: the active one stays what it was
        # (none after a suspension) until the subject re-issues per host
        nxt["credential"] = subject.get("credential") if subject["state"] == "pinned" else None
        nxt["keys_seen"] = tuple(subject.get("keys_seen", ())) + (step["key"],)
    elif step.get("retire") is True:
        nxt.update(state="retired", key_epoch=e, key=None, credential=None, streams_retired=True)
    else:
        nxt.update(state="suspended", key_epoch=e, key=None, credential=None)
    return nxt


def ir_decide_revision(subject: dict, step: dict) -> tuple[dict, dict]:
    """The precedence of §17.2 for one `identity.revision` against the subject's
    pin: (0) the transport fence on the self route; (2) Phase A — the authority
    partition and the predecessor-key rule; (4) Phase B — `retired`; (5) Phase B
    — the dense-epoch rule; (6) Phase B — the operation at p + 1, including the
    key rule. Returns the outcome and the subject after the step."""
    p = subject["key_epoch"]; e = step["key_epoch"]; route = step["route"]
    op = step["operation"]; retire = step.get("retire", False)
    kind = subject.get("kind", "ordinary")

    def reject(phase, reason):
        return ({"phase": phase, "result": "reject", "reject_reason": reason,
                 "sequence_consumed": phase == "B"}, subject)

    if route == "self":
        r = _ir_transport(subject, subject.get("credential"))
        if r is not None:
            return reject("transport", r)
    if kind == "broker":
        return reject("A", "authority_invalid")
    if kind == "root" and (op == "revocation" or route != "self"):
        return reject("A", "authority_invalid")
    if route == "authority" and step.get("publisher") in {"root-other-domain", "broker-other-domain"}:
        return reject("A", "authority_invalid")
    if route == "self":
        if step.get("signer_epoch") != e - 1 or e - 1 > p or e - 1 < 1:
            return reject("A", "sig_invalid")
    if subject["state"] == "retired":
        return reject("B", "actor_retired")
    if e < p:
        return reject("B", "identity_revision_stale_epoch")
    if e == p:
        return reject("B", "identity_conflict")
    if e > p + 1:
        return reject("B", "identity_epoch_gap")
    if op == "revocation" and retire is True and route != "authority":
        return reject("B", "retire_not_authorized")
    if op == "rotation" and step["key"] in _ir_known_keys(subject):
        return reject("B", "key_already_enrolled")
    return ({"phase": "B", "result": "accept", "sequence_consumed": True}, ir_effect(subject, step))


def ir_decide_attest(subject: dict, step: dict) -> tuple[dict, dict]:
    """A broker principal's pin changes only through `authority.attestation`
    (§17.2.3): a new attestation is its rotation to `key_epoch + 1`, and the
    attested `broker_key` is subject to the same key rule — a key any history
    the domain holds already binds is `key_already_enrolled` (§17.2)."""
    # a retired broker is retired for good: the revocation form of
    # authority.attestation is terminal (§17.2, §17.2.3)
    if subject["state"] == "retired":
        return ({"phase": "B", "result": "reject", "reject_reason": "actor_retired",
                 "sequence_consumed": True}, subject)
    if step.get("revoke") is True:
        if subject["state"] == "unattested":
            return ({"phase": "B", "result": "reject", "reject_reason": "actor_retired",
                     "sequence_consumed": True}, subject)
        nxt = dict(subject); nxt.update(state="retired", key=None, credential=None, streams_retired=True)
        return ({"phase": "B", "result": "accept", "sequence_consumed": True}, nxt)
    if step["key"] in _ir_known_keys(subject):
        return ({"phase": "B", "result": "reject", "reject_reason": "key_already_enrolled",
                 "sequence_consumed": True}, subject)
    # the FIRST attestation is the broker principal's enrollment (epoch 1); a
    # later one its rotation to key_epoch + 1 — the key rule applies to both
    nxt = dict(subject); nxt.update(state="pinned", key_epoch=subject["key_epoch"] + 1, key=step["key"])
    nxt["keys_seen"] = tuple(subject.get("keys_seen", ())) + (step["key"],)
    return ({"phase": "B", "result": "accept", "sequence_consumed": True}, nxt)


def ir_decide_reissue(subject: dict, step: dict) -> tuple[dict, dict]:
    """Per-host credential re-issuance on the enrollment channel (§17.2.2): the
    proof is signed by the subject's CURRENT pin, so it succeeds only for a
    pinned subject; a suspended subject has no current pin and a retired one is
    refused at the commit step (§17.2). It is the enrollment responder's write,
    so it MAY run while an admission's appended record awaits its barrier."""
    if subject["state"] == "retired":
        return ({"phase": "B", "result": "reject", "reject_reason": "actor_retired",
                 "sequence_consumed": False}, subject)
    if subject["state"] == "suspended":
        return ({"phase": "transport", "result": "reject", "reject_reason": "principal_suspended",
                 "sequence_consumed": False}, subject)
    nxt = dict(subject); nxt["credential"] = step["credential"]   # the previous one is revoked
    return ({"phase": "B", "result": "accept", "sequence_consumed": False}, nxt)


def ir_decide_publish(subject: dict, step: dict) -> dict:
    """An ordinary publish over a named credential — the transport fence alone."""
    r = _ir_transport(subject, step.get("credential", subject.get("credential")))
    if r is not None:
        return {"phase": "transport", "result": "reject", "reject_reason": r,
                "sequence_consumed": False}
    return {"phase": "B", "result": "accept", "sequence_consumed": True}


def ir_decide_apply(remote: dict, step: dict) -> tuple[dict, dict]:
    """A replicated revision at another domain is APPLIED in home-log order: the
    record at origin_seq = cursor + 1, its complete effect — key included —
    written in the same transaction that advances the cursor (§14.6)."""
    e = step["key_epoch"]; seq = step["origin_seq"]; nxt = dict(remote)
    if remote["state"] == "retired" or e != remote["key_epoch"] + 1 or seq != remote["cursor"] + 1:
        return ({"phase": "apply", "result": "reject", "reject_reason": "apply_out_of_order",
                 "sequence_consumed": False}, remote)
    # A cross-home duplicate: the applying domain never judges the revision, but
    # it cannot hold one key for two principals — the finalizer refuses the
    # record with `key_collision` and stops the source, like an origin conflict
    # (§17.2, §14.6). The cursor does not advance.
    # A key a PENDING local rotation at the remote has only CLAIMED at its
    # reservation is exclusive but TRANSIENT (REFERENCE.md §9.2 step 6, §14.2):
    # the finalizer cannot pick another key for an authoritative record, so it
    # DEFERS — nothing committed, the cursor unadvanced, no stop — and re-tries
    # after the claim became a pin (then the collision below) or was discarded
    # (then the record applies). key_collision is for a durable owner only.
    if step["operation"] == "rotation" and step["key"] in set(remote.get("reserved_keys", ())) \
            and step.get("resolve") is not True:
        return ({"phase": "apply", "result": "deferred", "sequence_consumed": False}, remote)
    # A durable collision: the key another history at the remote holds — or the
    # copy's OWN history, current key included. A rotation back to a key the
    # subject ever held cannot come from an honest home (Phase B refuses it
    # key_already_enrolled), so its arrival is a divergence of the source, and
    # the unique pin_history / key_ownership inserts refuse it the same way
    # (§9.3, §14.2): the runtime obligation the reference states, modelled here
    # as a decision so the corpus covers it.
    if step["operation"] == "rotation" and step["key"] in (set(remote.get("other_keys", ()))
                                                             | set(remote.get("keys_seen", ()))):
        if step.get("resolve") is True:
            # the operator's resolution (§17.2): the record is acknowledged but not
            # applied — the remote copy is SUSPENDED at the colliding epoch (no key
            # it will verify) and the cursor advances past the record; the origin
            # must rotate the principal to a fresh key or retire it, which then
            # applies normally at key_epoch + 1
            nxt.update(state="suspended", key_epoch=e, key=None); nxt["cursor"] = seq
            return ({"phase": "apply", "result": "resolved", "sequence_consumed": False}, nxt)
        return ({"phase": "apply", "result": "reject", "reject_reason": "key_collision",
                 "sequence_consumed": False}, remote)
    if step.get("resolve") is True:
        return ({"phase": "apply", "result": "reject", "reject_reason": "apply_out_of_order",
                 "sequence_consumed": False}, remote)
    if step["operation"] == "rotation":
        nxt.update(state="pinned", key_epoch=e, key=step["key"])
        nxt["keys_seen"] = tuple(remote.get("keys_seen", ())) + (step["key"],)   # retained for all time
    elif step.get("retire") is True:
        nxt.update(state="retired", key_epoch=e, key=None, streams_retired=True)
    else:
        nxt.update(state="suspended", key_epoch=e, key=None)
    nxt["cursor"] = seq
    return ({"phase": "apply", "result": "applied", "sequence_consumed": False}, nxt)


def _ir_outcome_problems(stated, computed, where: str) -> list[str]:
    errs = []
    if not isinstance(stated, dict):
        return [f"{where}: outcome must be an object"]
    unknown = set(stated) - IR_OUTCOME_KEYS
    if unknown:
        errs.append(f"{where}: unknown outcome members {sorted(unknown)}")
    for k in ("phase", "result", "reject_reason", "sequence_consumed"):
        if stated.get(k) != computed.get(k):
            errs.append(f"{where}: stated {k}={stated.get(k)!r}, the §17.2 rules give "
                        f"{computed.get(k)!r}")
    if stated.get("phase") not in IR_PHASES or stated.get("result") not in IR_RESULTS:
        errs.append(f"{where}: phase/result outside the closed vocabularies")
    reason = stated.get("reject_reason")
    if reason is not None and not _in(reason, IR_REASONS):
        errs.append(f"{where}: reject_reason {reason!r} is not a §17.2 refusal")
    return errs


def _ir_after_problems(stated, view: dict, where: str, required: set | None) -> list[str]:
    """`after` is compared member by member against the computed view; when
    `required` is given (an accepted effect) every member of it MUST be stated,
    so a fixture cannot certify a rotation without naming the key it installed,
    nor a retirement by naming the pin state alone."""
    allowed = set(view)
    if stated is None:
        if required:
            return [f"{where}: an accepted effect states its complete post-state "
                    f"{sorted(required)} (§17.2 — the effect is one transaction)"]
        return []
    if not isinstance(stated, dict) or set(stated) - allowed:
        return [f"{where}: after must be a subset of {sorted(allowed)}"]
    errs = []
    if required and required - set(stated):
        errs.append(f"{where}: an accepted effect states its complete post-state "
                    f"{sorted(required)}; missing {sorted(required - set(stated))}")
    for k, v in stated.items():
        if v != view.get(k):
            errs.append(f"{where}: stated after.{k}={v!r}, the rules give {view.get(k)!r}")
    return errs


def _ir_key_sets_problems(who: str, sets: dict) -> list[str]:
    """Key-label sets as a projection of `key_ownership` (REFERENCE.md §9.3): a
    key has ONE owner, so every set is duplicate-free and the sets are pairwise
    disjoint. `sets` maps member name -> list of labels."""
    errs = []
    names = list(sets)
    for name in names:
        labels = list(sets[name])
        if len(set(labels)) != len(labels):
            errs.append(f"{who}.{name} names a key twice — key_ownership holds one row per key")
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            both = sorted(set(sets[a]) & set(sets[b]))
            if both:
                errs.append(f"{who}.{a} and {who}.{b} both hold {both} — a key belongs to one principal "
                            "for all time, so no label appears in two sets (a claim can never mask a "
                            "durable owner)")
    return errs


def _ir_key_label(value) -> bool:
    return isinstance(value, str) and bool(value)


def validate_identity_revision_trace(data: dict) -> list[str]:
    """A `"shape": "identity-revision-trace"` fixture (conformance.md §1d): one
    subject — kind, pin state, epoch and current key — walked through revision,
    attest, publish, reissue, apply, crash and barrier steps. The validator
    recomputes every step from the precedence rules of §17.2 and refuses a trace
    whose stated outcome or resulting state differs. Reservation and append are
    DISTINCT, MONOTONIC states of §9: a step marked `reserve_only` is the
    durable decision with no record in the log yet, an `append` step lands the
    record, and a step marked `append_only` is both at once; nothing takes
    effect until a `barrier` step finalizes a landed record — from the decision
    recorded at reservation, never re-judged — or discards a reservation whose
    record never landed (a landed record can never take the discard branch);
    the enrollment responder's `reissue` may run in that window, and no
    admission step may."""
    errs: list[str] = []
    missing = IR_FIXTURE_REQUIRED - data.keys()
    if missing:
        return [f"missing members {sorted(missing)}"]
    unknown = set(data) - IR_FIXTURE_KEYS
    if unknown:
        errs.append(f"unknown members {sorted(unknown)}")
    if data.get("category") != "event-schema":
        errs.append("an identity-revision trace is an `event-schema` fixture")
    subj = data.get("subject")
    if not isinstance(subj, dict) or IR_SUBJECT_KEYS - set(subj) \
            or set(subj) - IR_SUBJECT_KEYS - IR_SUBJECT_OPTIONAL_KEYS:
        return errs + [f"subject must be {{{', '.join(sorted(IR_SUBJECT_KEYS))}}} "
                       f"(+ optional {sorted(IR_SUBJECT_OPTIONAL_KEYS)})"]
    if subj["kind"] not in IR_SUBJECT_KINDS or subj["state"] not in IR_STATES \
            or not (is_int(subj["key_epoch"]) and subj["key_epoch"] >= 0):
        return errs + ["subject: kind, state or key_epoch outside the closed domain"]
    # the authority partition's kind/state matrix (§17.2): a broker principal has
    # no suspension; the root is never suspended or retired; an ordinary
    # principal is never unattested
    if subj["kind"] == "broker" and subj["state"] == "suspended":
        return errs + ["a broker principal has no suspended state (§17.2: its pin changes only through authority.attestation)"]
    if subj["kind"] == "root" and subj["state"] != "pinned":
        return errs + ["the root is never suspended, retired or unattested (§17.2, §17.2.3)"]
    if subj["kind"] == "ordinary" and subj["state"] == "unattested":
        return errs + ["an ordinary principal is never unattested (it is enrolled through §17.2.1)"]
    if subj["state"] == "unattested" and (subj["key_epoch"] != 0 or subj["key"] is not None
                                          or subj["credential"] is not None):
        return errs + ["an unattested subject is a broker at key_epoch 0 with no key and no credential"]
    if subj["state"] != "unattested" and subj["key_epoch"] < 1:
        return errs + ["subject.key_epoch is at least 1 once pinned"]
    if subj["state"] == "pinned" and not _ir_key_label(subj["key"]):
        return errs + ["subject.key names the current key of a pinned subject (a label)"]
    if subj["state"] != "pinned" and subj["key"] is not None:
        return errs + ["subject.key is null while suspended, retired or unattested (§9.3: no current key)"]
    if subj["credential"] is not None and (subj["state"] != "pinned" or not _ir_key_label(subj["credential"])):
        return errs + ["subject.credential is the active credential's label, only while pinned"]
    for member in IR_SUBJECT_OPTIONAL_KEYS:
        if member in subj and not (isinstance(subj[member], list)
                                   and all(_ir_key_label(k) for k in subj[member])):
            return errs + [f"subject.{member} is an array of key labels"]
    # one key_ownership row per key (REFERENCE.md §9.3): the subject's own history,
    # its current key and the keys other histories hold are pairwise disjoint and
    # each duplicate-free — a label in two of them would name a key with two owners
    e = _ir_key_sets_problems("subject", {"history_keys": subj.get("history_keys", []),
                                          "other_keys": subj.get("other_keys", []),
                                          "key": [subj["key"]] if subj["key"] else []})
    if e:
        return errs + e
    subject = {k: v for k, v in subj.items() if k not in IR_SUBJECT_OPTIONAL_KEYS}
    subject["streams_retired"] = subj["state"] == "retired"
    subject["keys_seen"] = tuple(subj.get("history_keys", ())) + ((subj["key"],) if subj["key"] else ())
    subject["other_keys"] = tuple(subj.get("other_keys", ()))
    remote = data.get("remote")
    if remote is not None and (not isinstance(remote, dict)
                               or IR_REMOTE_KEYS - set(remote)
                               or set(remote) - IR_REMOTE_KEYS - IR_REMOTE_OPTIONAL_KEYS
                               or not all(isinstance(k, str) and k for k in remote.get("other_keys", []))
                               or not all(isinstance(k, str) and k for k in remote.get("reserved_keys", []))
                               or not isinstance(remote.get("history_keys"), list)
                               or not all(isinstance(k, str) and k for k in remote.get("history_keys", []))
                               or remote["state"] not in IR_STATES
                               or not (is_int(remote["key_epoch"]) and remote["key_epoch"] >= 1)
                               or not (is_int(remote["cursor"]) and remote["cursor"] >= 0)
                               or (remote["state"] == "pinned") != _ir_key_label(remote["key"])):
        return errs + ["remote must be {state, key_epoch, key, cursor, history_keys} (+ optional "
                       "other_keys, reserved_keys) in the closed domain (key a label while pinned, null "
                       "otherwise; history_keys the copy's ordered keys before its current one, [] at genesis)"]
    # The home's key history at the start of the trace, and the records it makes
    # during it (by epoch): what a copy at another domain may APPLY (§14.6).
    home_keys_before = tuple(subj.get("history_keys", ())) + ((subj["key"],) if subj["key"] else ())
    start_epoch = subj["key_epoch"]
    home_records: dict[int, dict] = {}
    if remote is not None:
        # the same store rule at the remote: the labels its other histories hold, the
        # labels a pending local rotation there has claimed, and its copy's current
        # key are pairwise disjoint and duplicate-free — a key in both other_keys
        # and reserved_keys would let a transient claim mask a durable collision
        e = _ir_key_sets_problems("remote", {"history_keys": remote.get("history_keys", []),
                                             "other_keys": remote.get("other_keys", []),
                                             "reserved_keys": remote.get("reserved_keys", []),
                                             "key": [remote["key"]] if remote["key"] else []})
        if e:
            return errs + e
        # The copy is a REPLICA of the subject's home history, applied in home-log
        # order (§14.6): it can be behind, never divergent — its epoch is at most
        # the home's, its declared keys (history_keys, when given, then its current
        # key) are a prefix of the home's, and a current key it holds is one the
        # home holds. This is the one namespace between the two: the home's.
        copy_keys = tuple(remote["history_keys"]) + ((remote["key"],) if remote["key"] else ())
        if remote["key_epoch"] > start_epoch:
            return errs + [f"remote.key_epoch {remote['key_epoch']} is ahead of the home's {start_epoch}: a "
                           "copy applies the home's records in order and is never ahead of them"]
        if copy_keys != home_keys_before[:len(copy_keys)]:
            return errs + [f"the copy's keys {list(copy_keys)} are not a prefix of the home's "
                           f"{list(home_keys_before)}: a copy replicates the subject's own history "
                           "(§14.6) — it can be behind, never divergent — and declares its position "
                           "with history_keys (the ordered keys before its current one, [] at genesis)"]
        # the copy's epoch counts the home records it consumed: its keys plus the
        # revocation epochs it applied — at most the home's total, and one of them
        # is its own current epoch when it is suspended or retired
        room_total = start_epoch - len(home_keys_before)
        own_revocation = 1 if remote["state"] in {"suspended", "retired"} else 0
        if not (remote["key_epoch"] - room_total <= len(copy_keys) <= remote["key_epoch"] - own_revocation):
            return errs + [f"remote.key_epoch {remote['key_epoch']} does not fit {len(copy_keys)} declared "
                           f"key(s) and the home's {room_total} revocation epoch(s): a copy at epoch e has "
                           "consumed e home records — its keys, plus revocation epochs the home has"]
    remote = dict(remote) if remote is not None else None
    if remote is not None:
        remote["streams_retired"] = remote["state"] == "retired"
        # the copy's own durable key history — what pin_history / key_ownership hold
        # for this principal at the remote — extended by every rotation it applies;
        # a key in it is never pinned again (a key_collision DECISION, §9.3, §14.2)
        remote["keys_seen"] = tuple(remote["history_keys"]) + ((remote["key"],) if remote["key"] else ())
        # the copy's POSITION in the home's ordered key list: how many of the
        # home's key-bearing records it has consumed — by pinning them, or by an
        # operator resolution that acknowledged one without pinning it
        remote["position"] = len(remote["keys_seen"])
        remote["pre_trace_revocations"] = 1 if remote["state"] in {"suspended", "retired"} else 0
    home_start = {"state": subj["state"], "key": subj["key"]}
    steps = data.get("steps")
    if not isinstance(steps, list) or not steps:
        return errs + ["steps must be a non-empty array"]
    last: dict | None = None
    pending: dict | None = None      # the reserved decision awaiting its barrier (§9)
    def note_home_record(subject_now: dict) -> None:
        e = subject_now["key_epoch"]
        if e > start_epoch and e not in home_records:
            home_records[e] = ({"operation": "rotation", "key": subject_now["key"], "retire": None}
                               if subject_now["key"] else
                               {"operation": "revocation", "key": None,
                                "retire": subject_now["state"] == "retired"})

    for i, step in enumerate(steps):
        where = f"steps[{i}]"
        note_home_record(subject)
        if not isinstance(step, dict) or step.get("kind") not in IR_STEP_KINDS:
            errs.append(f"{where}: kind must be one of {sorted(IR_STEP_KINDS)}")
            continue
        kind = step["kind"]
        if pending is not None and kind not in {"append", "crash", "barrier", "reissue"}:
            errs.append(f"{where}: admission resumes only after the barrier finalizes or "
                        "discards the reserved record (§9 step 7, §17.2)")
            continue
        # after a crash the index is in doubt and the broker WRITES NOTHING until
        # the barrier has run (§9 step 7; OutboxReplay `indexValid`): no append,
        # no re-issuance, no second crash — the barrier is the only next step
        if pending is not None and pending.get("crashed") and kind != "barrier":
            errs.append(f"{where}: after a crash the barrier is the only legal next step — the "
                        "broker writes nothing while the index is in doubt (§9 step 7)")
            continue
        if kind == "revision":
            if set(step) - IR_REVISION_KEYS or {"route", "operation", "key_epoch", "outcome"} - set(step):
                errs.append(f"{where}: a revision step carries route, operation, key_epoch, "
                            f"outcome (+ publisher, retire, signer_epoch, key, append_only, after)"); continue
            if step["route"] not in IR_ROUTES or step["operation"] not in IR_OPS \
                    or not (is_int(step["key_epoch"]) and step["key_epoch"] >= 1):
                errs.append(f"{where}: route/operation/key_epoch outside the closed domain"); continue
            if step["route"] == "self" and ("publisher" in step or not is_int(step.get("signer_epoch"))):
                errs.append(f"{where}: a self revision names signer_epoch and no publisher"); continue
            if step["route"] == "authority" and (step.get("publisher") not in IR_PUBLISHERS
                                                 or "signer_epoch" in step):
                errs.append(f"{where}: an authority revision names its publisher "
                            f"{sorted(IR_PUBLISHERS)} and no signer_epoch"); continue
            if step["operation"] == "revocation" and (not isinstance(step.get("retire"), bool) or "key" in step):
                errs.append(f"{where}: a revocation carries retire: boolean and no key"); continue
            if step["operation"] == "rotation" and ("retire" in step or not _ir_key_label(step.get("key"))):
                errs.append(f"{where}: a rotation names the key it installs (a label) and no retire"); continue
            computed, nxt = ir_decide_revision(subject, step)
            for flag in ("reserve_only", "append_only"):
                if flag in step and not isinstance(step[flag], bool):
                    errs.append(f"{where}: {flag} is a boolean"); break
            else:
                flag = None
            if flag is not None:
                continue
            if step.get("reserve_only") is True and step.get("append_only") is True:
                errs.append(f"{where}: reserve_only and append_only are exclusive"); continue
            if step.get("reserve_only") is True or step.get("append_only") is True:
                if computed["result"] != "accept":
                    errs.append(f"{where}: only an accepted decision is reserved; "
                                f"this one is refused {computed.get('reject_reason')!r}"); continue
                appended = step.get("append_only") is True
                computed = {"phase": "log", "result": "appended" if appended else "reserved",
                            "sequence_consumed": False}
                errs.extend(_ir_outcome_problems(step["outcome"], computed, where))
                if "after" in step:
                    errs.append(f"{where}: a reserved record has no post-state until the barrier")
                pending = {"effect": nxt, "appended": appended, "credential_before": subject.get("credential")}; last = computed
                continue
            errs.extend(_ir_outcome_problems(step["outcome"], computed, where))
            required = IR_LOCAL_AFTER_KEYS if computed["result"] == "accept" else None
            errs.extend(_ir_after_problems(step.get("after"), _ir_local_view(nxt), where, required))
            subject = nxt; last = computed
        elif kind == "attest":
            revoking = step.get("revoke") is True
            if set(step) - IR_ATTEST_KEYS or "outcome" not in step \
                    or ("revoke" in step and step["revoke"] is not True) \
                    or (revoking and "key" in step) or (not revoking and not _ir_key_label(step.get("key"))):
                errs.append(f"{where}: an attest step is {{kind, key, outcome, after}} — or "
                            "{kind, revoke: true, outcome, after} for the revocation form"); continue
            if subject["kind"] != "broker":
                errs.append(f"{where}: authority.attestation changes a BROKER principal's pin only"); continue
            computed, nxt = ir_decide_attest(subject, step)
            errs.extend(_ir_outcome_problems(step["outcome"], computed, where))
            required = IR_LOCAL_AFTER_KEYS if computed["result"] == "accept" else None
            errs.extend(_ir_after_problems(step.get("after"), _ir_local_view(nxt), where, required))
            subject = nxt; last = computed
        elif kind == "append":
            if set(step) - IR_APPEND_KEYS or "outcome" not in step:
                errs.append(f"{where}: an append step is {{kind, outcome}}"); continue
            if pending is None or pending["appended"]:
                errs.append(f"{where}: an append lands a reserved record that is not in the log yet"); continue
            pending["appended"] = True    # monotonic: a landed record never un-lands
            computed = {"phase": "log", "result": "appended", "sequence_consumed": False}
            errs.extend(_ir_outcome_problems(step["outcome"], computed, where)); last = computed
        elif kind == "crash":
            if set(step) - IR_CRASH_KEYS or "outcome" not in step:
                errs.append(f"{where}: a crash step is {{kind, outcome}}"); continue
            if pending is None:
                errs.append(f"{where}: a crash between the reservation and the acceptance "
                            "transaction follows a reserved (reserve_only / append_only) step"); continue
            pending["crashed"] = True     # the index is in doubt until the barrier
            computed = {"phase": "crash", "result": "pending", "sequence_consumed": False}
            errs.extend(_ir_outcome_problems(step["outcome"], computed, where)); last = computed
        elif kind == "barrier":
            if set(step) - IR_BARRIER_KEYS or "outcome" not in step:
                errs.append(f"{where}: a barrier step is {{kind, outcome, after}}"); continue
            if pending is None:
                errs.append(f"{where}: the barrier finalizes a reserved record; none is pending"); continue
            if pending["appended"]:
                # finalized FROM THE RECORDED DECISION — never re-judged against
                # the state at restart (§9, §17.2: the fence was linearized at
                # reservation time, and a re-issuance in the window changes nothing)
                computed = {"phase": "barrier", "result": "re-applied", "sequence_consumed": True}
                effect = pending["effect"]
                if effect is not None:
                    # the enrollment responder's writes in the window survive: the
                    # active credential is the one the window left, unless the
                    # effect itself revoked every credential
                    effect = dict(effect)
                    if effect["state"] == "pinned" and pending.get("credential_before") == effect.get("credential"):
                        effect["credential"] = subject.get("credential")
                    effect["credentials_seen"] = subject.get("credentials_seen", ())
                    errs.extend(_ir_outcome_problems(step["outcome"], computed, where))
                    errs.extend(_ir_after_problems(step.get("after"), _ir_local_view(effect), where,
                                                   IR_LOCAL_AFTER_KEYS))
                    subject = effect
                else:
                    errs.extend(_ir_outcome_problems(step["outcome"], computed, where))
                    errs.extend(_ir_after_problems(step.get("after"), _ir_local_view(subject), where, None))
            else:
                computed = {"phase": "barrier", "result": "discarded", "sequence_consumed": False}
                errs.extend(_ir_outcome_problems(step["outcome"], computed, where))
                errs.extend(_ir_after_problems(step.get("after"), _ir_local_view(subject), where, None))
            pending = None; last = computed
        elif kind == "publish":
            if set(step) - IR_PUBLISH_KEYS or "outcome" not in step \
                    or ("credential" in step and not _ir_key_label(step["credential"])) \
                    or ("append_only" in step and not isinstance(step["append_only"], bool)):
                errs.append(f"{where}: a publish step carries credential? (a label), reserve_only? / append_only? (boolean) and outcome"); continue
            computed = ir_decide_publish(subject, step)
            if ("reserve_only" in step and not isinstance(step["reserve_only"], bool)) \
                    or (step.get("reserve_only") is True and step.get("append_only") is True):
                errs.append(f"{where}: reserve_only is a boolean, exclusive with append_only"); continue
            if step.get("reserve_only") is True or step.get("append_only") is True:
                if computed["result"] != "accept":
                    errs.append(f"{where}: only an accepted decision is reserved"); continue
                appended = step.get("append_only") is True
                computed = {"phase": "log", "result": "appended" if appended else "reserved",
                            "sequence_consumed": False}
                errs.extend(_ir_outcome_problems(step["outcome"], computed, where))
                pending = {"effect": None, "appended": appended}; last = computed
                continue
            errs.extend(_ir_outcome_problems(step["outcome"], computed, where)); last = computed
        elif kind == "reissue":
            if set(step) - IR_REISSUE_KEYS or "outcome" not in step or not _ir_key_label(step.get("credential")):
                errs.append(f"{where}: a reissue step is {{kind, credential (the label it mints), outcome}}"); continue
            if step["credential"] in {subject.get("credential")} | set(subject.get("credentials_seen", ())):
                errs.append(f"{where}: a re-issuance mints a NEW credential label"); continue
            computed, nxt = ir_decide_reissue(subject, step)
            if computed["result"] == "accept":
                nxt["credentials_seen"] = tuple(subject.get("credentials_seen", ())) + (step["credential"],)
            errs.extend(_ir_outcome_problems(step["outcome"], computed, where))
            subject = nxt; last = computed
        else:  # apply, at the remote domain
            if remote is None:
                errs.append(f"{where}: an apply step needs a `remote` pin on the fixture"); continue
            if set(step) - IR_APPLY_KEYS or {"operation", "key_epoch", "origin_seq", "outcome"} - set(step) \
                    or step["operation"] not in IR_OPS \
                    or not (is_int(step["origin_seq"]) and step["origin_seq"] >= 1) \
                    or not (is_int(step["key_epoch"]) and step["key_epoch"] >= 1):
                errs.append(f"{where}: an apply step carries operation, key_epoch (>= 1), origin_seq (>= 1), "
                            "outcome (+ retire, key, after)"); continue
            # the v1 closed forms hold for a replicated revision too (§17.2): a
            # rotation names its key and carries no retire; a revocation carries a
            # boolean retire and no key
            if step["operation"] == "rotation" and (not _ir_key_label(step.get("key")) or "retire" in step):
                errs.append(f"{where}: an applied rotation names the key it installs and carries no retire"); continue
            if step["operation"] == "revocation" and ("key" in step or not isinstance(step.get("retire"), bool)):
                errs.append(f"{where}: an applied revocation carries retire: boolean and no key"); continue
            if "resolve" in step and step["resolve"] is not True:
                errs.append(f"{where}: resolve, when present, is true (the operator's resolution)"); continue
            # An applied record MIRRORS a home revision (§14.6): at an epoch the home
            # reached before the trace its key is one the home pinned; at an epoch
            # the trace itself reached it is exactly the revision the home accepted
            # there (operation, key, retire). A record the home never made is not a
            # replica but a divergence, which no trace may present as applied — so
            # a key the home refused key_already_enrolled can never reach a copy.
            e_ap = step["key_epoch"]
            if e_ap <= start_epoch:
                # A pre-trace epoch: the home's history there is declared as an ORDERED
                # key list plus its state, so the rule is positional — the copy's next
                # rotation is the home's next key in order (a key the copy already
                # pinned is left to ir_decide_apply, which refuses it key_collision),
                # and a revocation needs a revocation epoch the home's declared state
                # has room for: none when every home epoch bears a key, a retirement
                # only if the home IS retired and this is its last epoch, a suspension
                # at the home's last epoch only if the home IS suspended.
                seen = tuple(remote.get("keys_seen", ()))
                pos = remote.get("position", len(seen))
                if step["operation"] == "rotation":
                    if step["key"] not in seen:
                        nxt_key = home_keys_before[pos] if pos < len(home_keys_before) else None
                        if step["key"] != nxt_key:
                            errs.append(f"{where}: an applied record mirrors a home revision — at a "
                                        f"pre-trace epoch the copy's next rotation is the home's next key "
                                        f"in order ({nxt_key!r}), not {step['key']!r} (home keys "
                                        f"{list(home_keys_before)}, copy at position {pos}, holding "
                                        f"{list(seen)})"); continue
                else:
                    # the home's non-key epochs: its epoch count minus its keys; when the
                    # home is suspended or retired its CURRENT epoch is one of them, so
                    # strictly before it there is room for one fewer
                    room = start_epoch - len(home_keys_before)
                    room_early = room - (1 if home_start["state"] in {"suspended", "retired"} else 0)
                    if e_ap < start_epoch and remote.get("pre_trace_revocations", 0) >= room_early:
                        errs.append(f"{where}: an applied record mirrors a home revision — the home's "
                                    f"declared history has {room_early} revocation epoch(s) strictly before "
                                    "its current epoch and the copy has applied them all (or there are none)"); continue
                    if step.get("retire") is True and not (home_start["state"] == "retired" and e_ap == start_epoch):
                        errs.append(f"{where}: an applied retirement mirrors the home's own — the home is "
                                    f"{home_start['state']!r}, and a retirement is its last epoch"); continue
                    if step.get("retire") is False and e_ap == start_epoch and home_start["state"] != "suspended":
                        errs.append(f"{where}: an applied suspension at the home's current epoch "
                                    f"{start_epoch} mirrors a home that is suspended, not {home_start['state']!r}"); continue
            else:
                made = home_records.get(e_ap)
                if made is None:
                    errs.append(f"{where}: an applied record mirrors a home revision — the home accepted "
                                f"no revision at epoch {e_ap} in this trace"); continue
                claimed = {"operation": step["operation"], "key": step.get("key"), "retire": step.get("retire")}
                if claimed != made:
                    errs.append(f"{where}: an applied record mirrors the home's revision at epoch {e_ap} "
                                f"{made}, not {claimed}"); continue
            computed, nxt = ir_decide_apply(remote, step)
            if computed["result"] in {"applied", "resolved"} and step["operation"] == "rotation":
                # an applied rotation pins the home's next key; a resolution consumes
                # that record without pinning it — either advances the position
                nxt["position"] = remote.get("position", 0) + 1
            if computed["result"] == "applied":
                if step["operation"] == "revocation" and e_ap <= start_epoch:
                    nxt["pre_trace_revocations"] = remote.get("pre_trace_revocations", 0) + 1
                if e_ap == start_epoch and (nxt["state"], nxt["key"]) != (home_start["state"], home_start["key"]):
                    errs.append(f"{where}: at the home's own epoch {start_epoch} the copy converges to the "
                                f"home's state ({home_start['state']}, {home_start['key']!r}), not "
                                f"({nxt['state']}, {nxt['key']!r})"); continue
            errs.extend(_ir_outcome_problems(step["outcome"], computed, where))
            required = IR_REMOTE_AFTER_KEYS if computed["result"] in {"applied", "resolved"} else None
            errs.extend(_ir_after_problems(step.get("after"), _ir_remote_view(nxt), where, required))
            remote = nxt; last = computed
    note_home_record(subject)
    if pending is not None:
        errs.append("the trace ends with a reserved record and no barrier: the decision was never "
                    "finalized or discarded and admission never resumed")
    expected = data.get("expected")
    if last is not None:
        if expected == "reject":
            if last.get("result") != "reject":
                errs.append("expected: reject, but the last step is not a refusal")
            elif data.get("reject_reason") != last.get("reject_reason"):
                errs.append(f"reject_reason must equal the last step's {last.get('reject_reason')!r}")
        elif expected == "accept":
            # `accept` is a COMMITTED outcome: a decision accepted, a replicated record
            # applied or re-applied. A discard commits nothing, a resolution is the
            # operator's acknowledgement of a record NOT applied, and a deferral leaves
            # the record at the head of its source with the cursor unadvanced — each is
            # a valid transition (transition-valid), never an acceptance.
            if last.get("result") not in {"accept", "applied", "re-applied"} or "reject_reason" in data:
                errs.append("expected: accept, but the last step does not commit an acceptance — a "
                            "refusal, a discard, a resolution or a deferral is not `accept` (a trace "
                            "ending there is transition-valid), and no reject_reason may be declared")
        elif expected == "transition-valid":
            if len(steps) < 2 or "reject_reason" in data:
                errs.append("expected: transition-valid is a multi-step trace with no top-level reject_reason")
        else:
            errs.append("an identity-revision trace expects accept, reject or transition-valid")
    return errs


# --- Delivery receipts: the recipient member, the receipt cut and the outbox bound ----
# (REFERENCE.md §6.5, §7.3, §7.4, §12.1; PROTOCOL.md §6.2; event-schemas.md `ack`)
#
# ``"shape": "delivery-trace"`` (category ``acknowledgement``) walks the broker's
# delivery responder and its ONE outbox through an ordered list of requests. The
# validator RECOMPUTES every step from the three rules the fixtures exist to
# pin — nothing in a step's stated outcome is trusted:
#
# * the RECEIPT CUT: a fetch or `processed` ack of a row whose event has
#   ``type = ack`` runs the whole machine and authors no receipt (no `event_id`,
#   no `producer_seq`, no outbox row, no bytes) — in a mixed batch too;
# * the OUTBOX BOUND: its operand is the projected signed-envelope bytes of the
#   UN-EMITTED rows, accounted for every row of the deciding transaction at once;
#   ``size + projected <= bound`` is accepted (the exact boundary included), else
#   the transaction is refused ``outbox_full`` {size, bound, oldest un-emitted
#   producer_seq} and NOTHING changes — not the rows, not the fetch record (the
#   `fetch_id` stays unused), not the cursor, not the outbox;
# * EMISSION RELEASES CAPACITY: an ``emit`` step marks the oldest un-emitted row
#   emitted and its bytes stop counting.
#
# Every step carries the complete `after` state, compared key by key.
DELIVERY_ROW_KEYS = {"event", "type", "recipient"}
DELIVERY_STEP_OPS = {"fetch", "ack", "enroll_commit", "emit"}
DELIVERY_AFTER_KEYS = {"rows", "next_producer_seq", "unemitted", "outbox_bytes", "fetch_ids_used"}
RECEIPT_STATES = ("delivered", "processed")


def _pos_int(value, minimum: int = 0) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= minimum


def ack_recipient_problems(recipient, state, schema_minor) -> list[str]:
    """The `ack.recipient` member (event-schemas.md; PROTOCOL.md §6.2, §19): a
    CLOSED object ``{principal: ULID, host_id?: ULID}``, valid only on the two
    recipient rungs, and an additive ``schema_minor >= 1`` field."""
    errs = []
    if not isinstance(recipient, dict):
        errs.append("ack.recipient must be an object {principal, host_id?}")
        return errs
    extra = sorted(set(recipient) - {"principal", "host_id"})
    if extra:
        errs.append(f"ack.recipient is a closed object {{principal, host_id?}}; unknown member(s) {extra}")
    if "principal" not in recipient:
        errs.append("ack.recipient.principal is required (the recipient's actor id)")
    elif not is_ulid(recipient["principal"]):
        errs.append("ack.recipient.principal must be a ULID")
    if "host_id" in recipient and not is_ulid(recipient["host_id"]):
        errs.append("ack.recipient.host_id must be a ULID")
    if state not in RECEIPT_STATES:
        errs.append(f"ack.recipient is valid only on delivered or processed receipts, not state {state!r}")
    if not (is_int(schema_minor) and schema_minor >= 1):
        errs.append("an ack carrying recipient requires schema_minor >= 1 (an additive minor field, §19)")
    return errs


def delivery_keyed_by_host(routing) -> bool:
    """Whether the delivery row of an event with this routing is keyed
    ``(event_id, P, H)`` — a `host`-scoped event, or a `direct` event to a
    `stream` target — rather than the principal-wide ``(event_id, P)``
    (REFERENCE.md §6.5)."""
    if not isinstance(routing, dict):
        return False
    target = routing.get("target")
    return routing.get("scope") == "host" or (
        routing.get("scope") == "direct" and isinstance(target, dict) and target.get("kind") == "stream")


def receipt_recipient_required(routing) -> bool:
    """A receipt MUST name its recipient where a producer could not otherwise
    tell receipts apart: a `group` or `host` broadcast, or a host-keyed delivery
    (PROTOCOL.md §6.2, event-schemas.md)."""
    return isinstance(routing, dict) and (routing.get("scope") in ("group", "host")
                                          or delivery_keyed_by_host(routing))


def _recipient_key(recipient):
    if not isinstance(recipient, dict) or not isinstance(recipient.get("principal"), str):
        return None
    return (recipient["principal"], recipient.get("host_id", ""))


def validate_broadcast_receipts(data: dict) -> list[str]:
    """``"shape": "broadcast-receipts"`` (category ``broadcast-fanout``): the
    `ack` events a broadcast's delivery rows actually produced, read the way a
    producer reads them. The validator derives, from the emitted receipt
    PAYLOADS alone, which recipient each receipt concerns and what each
    recipient has reached — and refuses a fixture whose stated ``producer_view``
    claims more (one recipient's receipt covering another, PROTOCOL.md §6.2),
    whose receipts omit a recipient that is required, or that name a host the
    row's key does not include."""
    errs: list[str] = []
    if data.get("category") != "broadcast-fanout":
        errs.append("a broadcast-receipts fixture is a `broadcast-fanout` fixture")
    if data.get("expected") not in ("accept", "reject"):
        errs.append("expected is `accept` or `reject`")
    acked, rows, receipts = data.get("acked_event"), data.get("delivery_rows"), data.get("receipts")
    view = data.get("producer_view")
    if not isinstance(acked, dict) or not is_ulid(acked.get("event_id")) \
            or not isinstance(acked.get("routing"), dict):
        return errs + ["acked_event is {event_id (ULID), routing}"]
    if not isinstance(rows, list) or not rows or not isinstance(receipts, list) or not receipts:
        return errs + ["delivery_rows and receipts are non-empty lists"]
    if not isinstance(view, dict) or set(view) != {"delivered", "processed"} \
            or not all(isinstance(view[k], list) for k in view):
        return errs + ["producer_view is {delivered: [recipient], processed: [recipient]}"]
    routing = acked["routing"]
    host_keyed = delivery_keyed_by_host(routing)
    required = receipt_recipient_required(routing)
    row_keys = []
    for i, row in enumerate(rows):
        key = _recipient_key(row)
        if key is None or set(row) - {"principal", "host_id"} or not is_ulid(row["principal"]) \
                or ("host_id" in row and not is_ulid(row["host_id"])):
            return errs + [f"delivery_rows[{i}] is {{principal (ULID), host_id? (ULID)}}"]
        if host_keyed != ("host_id" in row):
            return errs + [f"delivery_rows[{i}]: host_id is present exactly when the delivery key includes "
                           f"the host ({'host-keyed' if host_keyed else 'principal-wide'} routing)"]
        row_keys.append(key)
    if len(set(row_keys)) != len(row_keys):
        return errs + ["delivery_rows are distinct (one row per recipient key)"]
    problems: list[tuple[str, str]] = []   # (code, message), in precedence order
    # A host-scoped delivery is host-LOCAL (PROTOCOL.md §6.1, REFERENCE.md §6.5): every
    # row of one event is keyed to the host the event is bound to, so no conforming
    # responder produces an entitlement set that crosses hosts.
    acked_host = acked.get("host_id")
    if host_keyed:
        if not is_ulid(acked_host):
            return errs + ["acked_event.host_id (ULID) is required for a host-keyed routing: the host the "
                           "event is bound to"]
        if any(row.get("host_id") != acked_host for row in rows):
            problems.append(("host_broadcast_crosses_hosts",
                             "a host-keyed event's delivery rows all belong to the one host it is bound to"))
    elif acked_host is not None:
        return errs + ["acked_event.host_id is for host-keyed routings only"]
    delivered, processed = set(), set()
    for i, receipt in enumerate(receipts):
        if not event_shaped(receipt) or receipt.get("type") != "ack":
            return errs + [f"receipts[{i}] is an `ack` event"]
        for err in validate_event(receipt):
            problems.append(("event_invalid", f"receipts[{i}]: {err}"))
        payload = receipt.get("payload") if isinstance(receipt.get("payload"), dict) else {}
        if payload.get("acked_event_id") != acked["event_id"]:
            problems.append(("ack_wrong_event", f"receipts[{i}] acknowledges {payload.get('acked_event_id')!r}, "
                                                f"not the broadcast {acked['event_id']!r}"))
        state = payload.get("state")
        if state not in RECEIPT_STATES:
            problems.append(("ack_state_not_a_receipt", f"receipts[{i}].state {state!r} is not delivered/processed"))
            continue
        if "recipient" not in payload:
            # The REQUIREMENT binds a receipt produced at schema_minor >= 1; a legacy
            # (minor 0) receipt is the v1.0 shape and is merely unattributed.
            if required and is_int(receipt.get("schema_minor")) and receipt["schema_minor"] >= 1:
                problems.append(("ack_recipient_required",
                                 f"receipts[{i}] names no recipient, but a "
                                 f"{routing.get('scope')!r} broadcast's receipts must (PROTOCOL.md §6.2)"))
                continue
            if len(row_keys) != 1:
                continue  # unattributed among several recipients: it covers none of them
            recipient, key = None, row_keys[0]  # exactly one recipient: the receipt concerns it
        else:
            recipient = payload["recipient"]
            key = _recipient_key(recipient)
            if key is None:
                continue  # reported by validate_event above
        if recipient is not None and host_keyed != ("host_id" in recipient):
            problems.append(("ack_recipient_host_mismatch",
                             f"receipts[{i}].recipient.host_id must be present exactly when the delivery key "
                             "includes the host"))
        if key not in row_keys:
            problems.append(("ack_recipient_unknown", f"receipts[{i}] names a recipient with no delivery row"))
            continue
        delivered.add(key)
        if state == "processed":
            processed.add(key)
    claimed = {}
    for rung in ("delivered", "processed"):
        keys = set()
        for item in view[rung]:
            key = _recipient_key(item)
            if key is None or set(item) - {"principal", "host_id"}:
                return errs + [f"producer_view.{rung} lists {{principal, host_id?}} recipients"]
            keys.add(key)
        claimed[rung] = keys
    # A receipt for the `processed` rung also reached `delivered`; the producer
    # may conclude only what an ATTRIBUTED receipt supports, per recipient.
    supported = {"delivered": delivered | processed, "processed": processed}
    for rung in ("delivered", "processed"):
        unsupported = claimed[rung] - supported[rung]
        if unsupported:
            problems.append(("collapsed_broadcast_ack",
                             f"producer_view.{rung} credits {len(unsupported)} recipient(s) no attributed "
                             f"receipt supports: one recipient's receipt must not be read as covering others"))
    if data.get("expected") == "accept":
        if problems:
            errs.extend(f"{code}: {msg}" for code, msg in problems)
        else:
            for rung in ("delivered", "processed"):
                if claimed[rung] != supported[rung]:
                    errs.append(f"producer_view.{rung} must be exactly what the attributed receipts support "
                                f"({len(supported[rung])} recipient(s)), not {len(claimed[rung])}")
    elif data.get("expected") == "reject":
        if not problems:
            errs.append("a reject fixture's receipts and producer_view are consistent: nothing to reject")
        elif problems[0][0] != data.get("reject_reason"):
            errs.append(f"reject_reason {data.get('reject_reason')!r} is not the first recomputed problem "
                        f"{problems[0][0]!r} ({problems[0][1]})")
    return errs


def _delivery_state(data: dict):
    """The interpreter's initial state, or an error list."""
    errs = []
    rows = {}
    raw = data.get("rows")
    if not isinstance(raw, list) or not raw:
        return None, ["rows is a non-empty list of {event, type, recipient}"]
    for i, row in enumerate(raw):
        if not isinstance(row, dict) or set(row) != DELIVERY_ROW_KEYS or not nonempty_str(row.get("event")) \
                or not nonempty_str(row.get("type")):
            errs.append(f"rows[{i}] is {{event, type, recipient}}")
            continue
        rec = row["recipient"]
        if not isinstance(rec, dict) or set(rec) - {"principal", "host_id"} or not is_ulid(rec.get("principal")) \
                or ("host_id" in rec and not is_ulid(rec["host_id"])):
            errs.append(f"rows[{i}].recipient is {{principal (ULID), host_id? (ULID)}}")
            continue
        if row["event"] in rows:
            errs.append(f"rows[{i}]: duplicate event label {row['event']!r}")
            continue
        rows[row["event"]] = {"type": row["type"], "recipient": rec, "state": "entitled", "attempt": 0}
    bound = data.get("bound_bytes")
    if not _pos_int(bound, 1):
        errs.append("bound_bytes is a positive integer (outbox_max_bytes)")
    nxt = data.get("next_producer_seq")
    if not _pos_int(nxt, 2):
        errs.append("next_producer_seq is an integer >= 2 (position 1 is the broker's stream.start)")
    outbox = []
    for i, item in enumerate(data.get("outbox_before", [])):
        if not isinstance(item, dict) or set(item) != {"producer_seq", "bytes"} \
                or not _pos_int(item["producer_seq"], 2) or not _pos_int(item["bytes"], 1):
            errs.append(f"outbox_before[{i}] is {{producer_seq, bytes}}")
        else:
            outbox.append((item["producer_seq"], item["bytes"]))
    if errs:
        return None, errs
    if sorted(p for p, _ in outbox) != [p for p, _ in outbox] or (outbox and outbox[-1][0] >= nxt):
        return None, ["outbox_before is in producer_seq order, all below next_producer_seq"]
    return {"rows": rows, "bound": bound, "next": nxt, "unemitted": outbox, "fetch_ids": []}, []


def _outbox_bytes(state: dict) -> int:
    return sum(b for _, b in state["unemitted"])


def _refusal(state: dict, projected: int):
    """``None`` when ``size + projected <= bound`` (the exact boundary is
    accepted); else the typed ``outbox_full`` payload (REFERENCE.md §7.4)."""
    size = _outbox_bytes(state)
    if size + projected <= state["bound"]:
        return None
    oldest = state["unemitted"][0][0] if state["unemitted"] else None
    return {"size": size, "bound": state["bound"], "oldest_producer_seq": oldest}


def _delivery_after(state: dict) -> dict:
    return {"rows": {label: row["state"] for label, row in state["rows"].items()},
            "next_producer_seq": state["next"],
            "unemitted": [p for p, _ in state["unemitted"]],
            "outbox_bytes": _outbox_bytes(state),
            "fetch_ids_used": sorted(state["fetch_ids"])}


def _receipt_for(state: dict, label: str, rung: str, projected: dict, pos: int) -> dict:
    return {"event": label, "state": rung, "producer_seq": pos, "bytes": projected[label],
            "recipient": state["rows"][label]["recipient"]}


def delivery_step(state: dict, step: dict, where: str) -> list[str]:
    """Apply one step to ``state`` (mutating it only on an accepted decision) and
    return the problems with the step's stated outcome. A refused decision leaves
    ``state`` untouched by construction."""
    op = step.get("op")
    errs: list[str] = []
    outcome = step.get("outcome")
    if op == "fetch":
        batch, fid = step.get("batch"), step.get("fetch_id")
        projected = step.get("projected_bytes")
        if not isinstance(batch, list) or not batch or not all(isinstance(b, str) for b in batch) \
                or len(set(batch)) != len(batch) or not nonempty_str(fid) \
                or not isinstance(projected, dict):
            return [f"{where}: a fetch step is {{fetch_id, batch: [event], projected_bytes: {{event: bytes}}}}"]
        if fid in state["fetch_ids"]:
            return [f"{where}: fetch_id {fid!r} is already used: a used identifier never selects "
                    "again (REFERENCE.md §7.3)"]
        unknown = [b for b in batch if b not in state["rows"]]
        if unknown:
            return [f"{where}: batch names rows with no delivery row: {unknown}"]
        ineligible = [b for b in batch if state["rows"][b]["state"] != "entitled"]
        if ineligible:
            return [f"{where}: batch names rows that are not entitled: {ineligible}"]
        receipted = [b for b in batch if state["rows"][b]["type"] != "ack"]
        if sorted(projected) != sorted(receipted) or not all(_pos_int(v, 1) for v in projected.values()):
            return [f"{where}: projected_bytes names exactly the rows that author a receipt "
                    f"{receipted} (an `ack`-event row authors none), each a positive size"]
        refusal = _refusal(state, sum(projected.values()))
        if refusal is not None:
            if outcome != "outbox_full":
                errs.append(f"{where}: {_outbox_bytes(state)} + {sum(projected.values())} exceeds the bound "
                            f"{state['bound']}: the decision is refused outbox_full, not {outcome!r}")
            elif step.get("refusal") != refusal:
                errs.append(f"{where}: the outbox_full payload is {refusal}, not {step.get('refusal')}")
            if step.get("receipts", []) != []:
                errs.append(f"{where}: a refused fetch authors no receipt")
            return errs
        if outcome != "answered":
            errs.append(f"{where}: the receipts fit the bound: the fetch is answered, not {outcome!r}")
        want, pos = [], state["next"]
        for label in receipted:
            want.append(_receipt_for(state, label, "delivered", projected, pos))
            pos += 1
        if step.get("receipts") != want:
            errs.append(f"{where}: the receipts are exactly one `delivered` per non-ack row, positioned from the "
                        f"one cursor in batch order: {want}; stated {step.get('receipts')}")
        for label in batch:
            state["rows"][label]["state"] = "delivered"
            state["rows"][label]["attempt"] += 1
        for r in want:
            state["unemitted"].append((r["producer_seq"], r["bytes"]))
        state["next"] = pos
        state["fetch_ids"].append(fid)
        return errs
    if op == "ack":
        label, projected = step.get("event"), step.get("projected_bytes")
        if label not in state["rows"] or step.get("ack") != "processed":
            return [f"{where}: an ack step is {{event: <row>, ack: processed}}"]
        row = state["rows"][label]
        if row["state"] != "delivered":
            return [f"{where}: {label!r} is {row['state']}, not delivered: the ack is not honored"]
        if row["type"] == "ack":
            if projected is not None:
                errs.append(f"{where}: an `ack`-event row authors no receipt, so it has no projected_bytes")
            if outcome != "advanced":
                errs.append(f"{where}: an `ack`-event row is acknowledged like any other, even at the bound")
            if step.get("receipts", []) != []:
                errs.append(f"{where}: an `ack` event is never itself receipted")
            row["state"] = "processed"
            return errs
        if not _pos_int(projected, 1):
            return [f"{where}: projected_bytes is the receipt's positive projected size"]
        refusal = _refusal(state, projected)
        if refusal is not None:
            if outcome != "outbox_full":
                errs.append(f"{where}: the receipt exceeds the bound: refused outbox_full, not {outcome!r}")
            elif step.get("refusal") != refusal:
                errs.append(f"{where}: the outbox_full payload is {refusal}, not {step.get('refusal')}")
            if step.get("receipts", []) != []:
                errs.append(f"{where}: a refused ack authors no receipt")
            return errs
        if outcome != "advanced":
            errs.append(f"{where}: the receipt fits the bound: the ack advances, not {outcome!r}")
        want = [_receipt_for(state, label, "processed", {label: projected}, state["next"])]
        if step.get("receipts") != want:
            errs.append(f"{where}: the receipt is {want}; stated {step.get('receipts')}")
        row["state"] = "processed"
        state["unemitted"].append((want[0]["producer_seq"], projected))
        state["next"] += 1
        return errs
    if op == "enroll_commit":
        projected = step.get("projected_bytes")
        if not _pos_int(projected, 1):
            return [f"{where}: an enroll_commit step is {{projected_bytes}}"]
        refusal = _refusal(state, projected)
        if refusal is not None:
            if outcome != "outbox_full" or step.get("refusal") != refusal:
                errs.append(f"{where}: the enrollment decision shares the bound and is refused "
                            f"outbox_full {refusal}")
            return errs
        if outcome != "committed":
            errs.append(f"{where}: the control event fits the bound: committed, not {outcome!r}")
        state["unemitted"].append((state["next"], projected))
        state["next"] += 1
        return errs
    if op == "emit":
        if not state["unemitted"]:
            return [f"{where}: nothing is un-emitted"]
        pos, _ = state["unemitted"][0]
        if outcome != "emitted" or step.get("producer_seq") != pos:
            errs.append(f"{where}: the emitter takes the OLDEST un-emitted row: emitted producer_seq {pos}")
        state["unemitted"].pop(0)
        return errs
    return [f"{where}: op is one of {sorted(DELIVERY_STEP_OPS)}"]


def validate_delivery_trace(data: dict) -> list[str]:
    errs: list[str] = []
    if data.get("category") != "acknowledgement":
        errs.append("a delivery-trace fixture is an `acknowledgement` fixture")
    if data.get("expected") != "transition-valid":
        errs.append("expected is `transition-valid`: every step's outcome is recomputed below")
    state, bad = _delivery_state(data)
    if bad:
        return errs + bad
    steps = data.get("steps")
    if not isinstance(steps, list) or not steps:
        return errs + ["steps is a non-empty list"]
    for i, step in enumerate(steps):
        where = f"steps[{i}]"
        if not isinstance(step, dict):
            return errs + [f"{where} is an object"]
        problems = delivery_step(state, step, where)
        if problems:
            return errs + problems  # the state is no longer meaningful past a wrong step
        after = step.get("after")
        if not isinstance(after, dict) or set(after) != DELIVERY_AFTER_KEYS:
            errs.append(f"{where}.after is {{{', '.join(sorted(DELIVERY_AFTER_KEYS))}}}")
            continue
        got = _delivery_after(state)
        for key in sorted(DELIVERY_AFTER_KEYS):
            want = got[key]
            have = sorted(after[key]) if key == "fetch_ids_used" and isinstance(after[key], list) else after[key]
            if have != want:
                errs.append(f"{where}.after.{key} is {want}, not {after[key]}")
    return errs


# --- The HTTP binding (PROTOCOL.md §22, HTTP-BINDING.md) ----------------
# An `http-exchange` fixture is one broker state and a sequence of HTTP
# exchanges against it. The validator RECOMPUTES every response — the check
# order of HTTP-BINDING.md §5.4, the status of §5.3, the error body of §5.2,
# the required headers, the accepted body of §6.3 and the registry read of §7 —
# and threads the durable effects (the acceptance index, the registry, the
# log's last `origin_seq`) from step to step, so a fixture cannot claim an
# exact replay, a refusal or a registry answer that the binding does not give.
HTTP_SHAPE = "http-exchange"
HTTP_CEILING = 1048576           # HTTP-BINDING.md §6.2, generation v1
HTTP_INLINE_LIMIT = 524288       # PROTOCOL.md §11.1
HTTP_MAX_FETCH_WAIT = 30         # HTTP-BINDING.md §8.2
HTTP_DISCOVERY_PATH = "/.well-known/trenza"
HTTP_FIXTURE_REQUIRED = {"id", "category", "shape", "description", "expected", "requirements",
                         "broker", "steps"}
HTTP_FIXTURE_KEYS = HTTP_FIXTURE_REQUIRED | {"credentials", "registry", "acceptance_index",
                                            "envelopes", "after", "deliveries", "projection"}
HTTP_BROKER_KEYS = {"broker_id", "domain", "base_url", "generations", "content_encodings",
                    "log_last_origin_seq", "transient", "enrollment", "supported_algs", "supported_minors",
                    "require_signatures", "delivery", "history_floor_recv_seq"}
HTTP_CREDENTIAL_KEYS = {"actor_id", "actor_kind", "host_id", "credential_id", "credential_state",
                        "principal_state"}
HTTP_CREDENTIAL_OPTIONAL = {"key_record"}   # the principal's pinned KeyRecord (§17.2.4)
HTTP_REGISTRY_KEYS = {"actor_id", "host_id", "store_label", "stream_id", "last_epoch", "last_seq"}
HTTP_INDEX_KEYS = {"envelope", "result", "origin_seq", "broker_time", "reason"}
HTTP_STEP_KEYS = {"request", "response", "lost", "broker_time", "at"}   # broker_time: of a lost acceptance
# A step with only `retention` is a broker-side history-floor move (§8.5), not a request.
HTTP_RETENTION_KEYS = {"history_floor_recv_seq"}
HTTP_REQUEST_KEYS = {"method", "path", "headers", "envelope", "body", "body_text", "content_length",
                     "pad"}
HTTP_RESPONSE_KEYS = {"status", "headers", "body"}
HTTP_LOST = {"before-commit", "after-commit"}
HTTP_TRANSIENT = {"outbox_full", "temporarily_unavailable"}
HTTP_SPEC_MINORS = (0, 1, 2, 3)     # the schema_minor values that this specification defines
HTTP_REQ_ID_RE = re.compile(r"^TRZ-(HTTP|BIND)-\d{3}$")
# The broker's rules of a submission that an exchange can show (conformance.md, row 11).
HTTP_SUBMISSION_REQ_IDS = {"TRZ-ACC-001", "TRZ-ACC-002", "TRZ-ACC-003", "TRZ-ACC-004",
                           "TRZ-FAM-249", "TRZ-RPL-006"}
# Fixtures carry NO credential value (conformance.md §11): a credential
# is a label, and the Authorization header names it by reference. A harness
# substitutes the transport credential its own enrollment issued for the label.
HTTP_CREDENTIAL_LABEL_RE = re.compile(r"^[a-z0-9-]{1,32}$")
HTTP_AUTH_RE = re.compile(r"^([A-Za-z]+) \{\{credential:([a-z0-9-]{1,32})\}\}$")
# HTTP-BINDING.md §5.3: the status of every Phase A code it lists; any other
# Phase A code is 400, a permanent Phase B code 422, a transient one 503.
HTTP_PHASE_A_STATUS = {
    "unauthenticated": 401,
    "principal_retired": 403, "principal_suspended": 403, "credential_revoked": 403,
    "principal_mismatch": 403, "host_mismatch": 403, "sig_missing": 403, "sig_invalid": 403,
    "alg_unsupported": 403, "authority_invalid": 403,
    "stream_unregistered": 409, "stream_key_conflict": 409, "stream_id_conflict": 409,
    "epoch_stale": 409, "epoch_gap": 409, "seq_stale": 409, "seq_gap": 409, "event_id_reuse": 409,
}
HTTP_STATUS_OUTCOME = {200: None, 400: "reject", 401: "reject", 403: "reject", 404: "reject",
                       405: "reject", 409: "reject", 410: "reject", 413: "reject", 415: "reject",
                       422: "reject", 503: "retry-later"}


class _HttpOutcome:
    """One recomputed response, plus the durable effect it commits."""

    def __init__(self, status, body=None, headers=None, effect=None):
        self.status = status
        self.body = body
        self.headers = headers or {}
        self.effect = effect       # callable(state) or None


def _http_bytes(obj) -> bytes:
    """The JCS bytes of a document; for a document OUTSIDE the closed JSON
    domain (a lone surrogate, an inexact number), which has no JCS form, an
    escaped serialization. No request is sent in that form: a fixture states such
    a body as `body_text`."""
    try:
        return jcs(obj)
    except (UnicodeError, ValueError, TypeError, OverflowError):
        return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def _http_signed_bytes(env: dict) -> bytes:
    return _http_bytes({k: v for k, v in producer_core_of(env).items() if k != "sig"})


def _http_core_digest(env: dict, raw: bytes | None = None) -> str:
    """The submission identity of PROTOCOL.md §10.3 (TRZ-RPL-006): the
    `core_digest` of the producer-signed core. A document outside the closed
    JSON domain (§4.2) HAS no core digest — a parser collapses a repeated
    member, so hashing the survivor would alias a valid core — so its identity
    is the digest of its octets as submitted (`raw`), tagged so that it can
    never equal a core digest."""
    if json_domain_problems(env):
        return "octets:" + hashlib.sha256(raw if raw is not None else _http_bytes(env)).hexdigest()
    return "sha256:" + hashlib.sha256(_http_signed_bytes(env)).hexdigest()


def _http_signature_refusal(state: dict, cred: dict, env: dict):
    """Phase A: every REQUIRED signature verifies against the principal's pinned
    key with a supported `alg` (PROTOCOL.md §9) — the always-signed control
    events, and every event when `require_signatures` is on."""
    required = bool(TYPE_REQUIRED.get(env.get("type"), {}).get("require_sig")) \
        or state["require_signatures"]
    if not required:
        return None
    if "sig" not in env:  # an explicit null is present, and it does not verify (§9)
        return "sig_missing"
    sig = env["sig"]
    if json_domain_problems(env):
        return "sig_invalid"  # no canonical form, so no signed core (PROTOCOL.md §4.2)
    record = cred.get("key_record")
    found = KP.signature_problems(record, sig, _http_signed_bytes(env),
                                  supported_algs=tuple(state["supported_algs"]))
    if not found:
        return None
    return "alg_unsupported" if found[0][0] == "alg_unsupported" else "sig_invalid"


def _http_producer_key(env: dict):
    return (env.get("stream_id"), env.get("stream_epoch"), env.get("producer_seq"))


def _http_replace_path(obj: dict, dotted: str, value) -> bool:
    """Replace the member at a dotted path; False when the document does not have it."""
    parts = dotted.split(".")
    for part in parts[:-1]:
        if not isinstance(obj.get(part), dict):
            return False
        obj = obj[part]
    if parts[-1] not in obj:
        return False
    obj[parts[-1]] = value
    return True


def _http_request_body(request: dict, envelopes: dict):
    """(document, text, problem): the body that a request sends, with `pad` applied. A
    structured body is `document`, a `body_text` is `text`, and a request with no body
    has neither. `problem` says why the declared body has no bytes to send."""
    env = text = None
    if "envelope" in request:
        label = request["envelope"]
        if not isinstance(label, str) or label not in envelopes:
            return None, None, f"unknown envelope {label!r}"
        env = copy.deepcopy(envelopes[label])
    elif "body" in request:
        env = copy.deepcopy(request["body"])
    elif "body_text" in request:
        text = request["body_text"]
        if not isinstance(text, str):
            return None, None, "`body_text` is a string"
        if _has_lone_surrogate(text):
            return None, None, ("`body_text` has no UTF-8 form (a lone surrogate); write the "
                                "JSON escape in the text")
    if "content_length" in request:
        size = request["content_length"]
        if "pad" in request or any(k in request for k in ("envelope", "body", "body_text")) \
                or not _pos_int(size, 1) or size <= HTTP_CEILING:
            return None, None, ("`content_length` stands instead of a body, and only for a size "
                                "above the ceiling")
    if "pad" in request:
        pad = request["pad"]
        if text is not None and isinstance(pad, dict) and set(pad) == {"length"} \
                and _pos_int(pad["length"], 1):
            missing = pad["length"] - len(text.encode("utf-8"))
            if missing < 1:
                return None, None, "`pad.length` is larger than the size of `body_text`"
            text += " " * missing
        elif not (isinstance(pad, dict) and set(pad) == {"field", "length"}
                  and isinstance(pad["field"], str)
                  and "envelope" in request and isinstance(env, dict)
                  and _pos_int(pad["length"], 1)
                  and _http_replace_path(env, pad["field"], "a" * pad["length"])):
            return None, None, ("`pad` is {field, length} over an existing field of a named "
                                "`envelope`, or {length} with `body_text`")
    if ("envelope" in request or "body" in request) and (found := json_domain_problems(env)):
        return None, None, ("the body is outside the closed JSON domain, so it has no JCS bytes "
                            f"to send; state its bytes with `body_text` ({found[0]})")
    return env, text, None


def _has_lone_surrogate(text: str) -> bool:
    return any("\ud800" <= ch <= "\udfff" for ch in text)


def _http_wire_byte_problems(envelopes: dict, steps: list) -> list[str]:
    """The harness sends the JCS bytes of a named envelope or an inline `body`, and
    the UTF-8 bytes of a `body_text`, so each must have such bytes. This is a check
    of the fixture: it does not depend on how far a broker reads the request."""
    problems = [f"envelope {label!r} is outside the closed JSON domain, so it has no JCS bytes "
                f"to send; state its bytes with `body_text` ({found[0]})"
                for label, env in envelopes.items() if (found := json_domain_problems(env))]
    for number, step in enumerate(steps, start=1):
        request = step.get("request") if isinstance(step, dict) else None
        if isinstance(request, dict):
            problem = _http_request_body(request, envelopes)[2]
            if problem is not None:
                problems.append(f"step {number}: {problem}")
    return problems


def _http_requirement_problems(reqs, known, submission: bool = False) -> list[str]:
    """`requirements` lists indexed identifiers of the HTTP binding and, in an exchange
    with a response from the parse or the admission of a submission, of a rule that it
    shows (HTTP_SUBMISSION_REQ_IDS)."""
    if not (isinstance(reqs, list) and reqs):
        return ["requirements is a non-empty list of requirement identifiers"]
    problems = []
    for ident in reqs:
        if isinstance(ident, str) and ident in HTTP_SUBMISSION_REQ_IDS:
            if not submission:
                problems.append(f"requirement {ident} is a rule of a submission, and no response "
                                "of this fixture comes from the parse or the admission of one")
        elif not (isinstance(ident, str) and HTTP_REQ_ID_RE.match(ident)):
            problems.append(f"requirement {ident!r} is not a TRZ-HTTP / TRZ-BIND identifier or, "
                            f"for a submission, one of {', '.join(sorted(HTTP_SUBMISSION_REQ_IDS))}")
    return problems or [f"requirement {ident} is not in docs/protocol/requirements.md"
                        for ident in reqs if known and ident not in known]


def _http_requirement_ids(repo_root: Path = REPO_ROOT) -> set:
    index = repo_root / "docs" / "protocol" / "requirements.md"
    if not index.exists():
        return set()
    return set(re.findall(r"\| `(TRZ-[A-Z]{3,4}-\d{3})` \|", index.read_text(encoding="utf-8")))


def _http_refusal(status, code, phase=None, event_id=None, replayed=None, authenticated=True,
                  extra_headers=None):
    body = {"error": code}
    if phase is not None:
        body["phase"] = phase
    if event_id is not None:
        body["event_id"] = event_id
    if replayed is not None:
        body["replayed"] = replayed
    headers = {"content-type": "application/json"}
    if authenticated:
        headers["cache-control"] = "no-store"
    headers.update(extra_headers or {})
    return _HttpOutcome(status, body, headers)


def _http_phase_a(code, event_id=None, authenticated=True, phase="A"):
    status = HTTP_PHASE_A_STATUS.get(code, 400)
    extra = {"www-authenticate": 'Bearer realm="trenza"'} if code == "unauthenticated" else None
    return _http_refusal(status, code, phase, event_id, authenticated=authenticated,
                         extra_headers=extra)


def _http_accepted_body(env: dict, origin_seq, broker_time, replayed: bool) -> dict:
    return {"result": "accepted", "ack": "persisted_local", "event_id": env["event_id"],
            "stream_id": env["stream_id"], "stream_epoch": env["stream_epoch"],
            "producer_seq": env["producer_seq"], "origin_seq": origin_seq,
            "broker_time": broker_time, "replayed": replayed}


def _http_authenticate(state: dict, headers: dict):
    """(credential record, refusal) for the Authorization header (§4)."""
    auth = headers.get("authorization")
    match = HTTP_AUTH_RE.match(auth) if isinstance(auth, str) else None
    if match is None or match.group(1).lower() != "bearer":   # RFC 9110 §11.1: case-insensitive
        return None, _http_phase_a("unauthenticated", authenticated=False)
    cred = state["credentials"].get(match.group(2))
    if cred is None:
        return None, _http_phase_a("unauthenticated", authenticated=False)
    return cred, None


def _http_fence(cred: dict):
    """The transport fence of PROTOCOL.md §17.2: the subject's state names the
    refusal when both hold."""
    if cred["principal_state"] == "retired":
        return "principal_retired"
    if cred["principal_state"] == "suspended":
        return "principal_suspended"
    if cred["credential_state"] == "revoked":
        return "credential_revoked"
    return None


def _http_registry_entry(state: dict, *, key=None, stream_id=None):
    for entry in state["registry"]:
        if key is not None and (entry["actor_id"], entry["host_id"], entry["store_label"]) == key:
            return entry
        if stream_id is not None and entry["stream_id"] == stream_id:
            return entry
    return None


def _http_position(state: dict, env: dict, cred: dict):
    """The rest of Phase A for the registry and the sequence (PROTOCOL.md §3.3,
    §9, §22.4) over live registry entries: (refusal code | None, registry
    effect as (kind, entry-or-new-entry))."""
    sid, epoch, seq = _http_producer_key(env)
    if sid in state["retired"]:
        # A retired reservation is final (§3.3): never rebound, never reopened.
        return ("stream_id_conflict" if env.get("type") == "stream.start"
                else "stream_unregistered"), None
    if env.get("type") == "stream.start":
        payload = env.get("payload")
        label = payload.get("store_label") if isinstance(payload, dict) else None
        by_stream = _http_registry_entry(state, stream_id=sid)
        if by_stream is not None:
            # An opener of a REGISTERED stream is bound by the registry's own
            # identity; a malformed `store_label` is then a Phase B content
            # check (§9), and only a well-formed different label is a rebind.
            owner = (by_stream["actor_id"], by_stream["host_id"])
            label_ok = isinstance(label, str) and bool(STORE_LABEL_RE.match(label))
            if owner != (cred["actor_id"], cred["host_id"]) \
                    or (label_ok and label != by_stream["store_label"]):
                return "stream_id_conflict", None
        key = (cred["actor_id"], cred["host_id"], label)
        by_key = _http_registry_entry(state, key=key) if isinstance(label, str) else None
        if by_key is not None and by_key["stream_id"] != sid:
            return "stream_key_conflict", None
        if by_stream is None:
            if (epoch, seq) != (1, 1):
                return "epoch_gap", None
            return None, ("register", {"actor_id": cred["actor_id"], "host_id": cred["host_id"],
                                       "store_label": label, "stream_id": sid,
                                       "last_epoch": 1, "last_seq": 1})
        if epoch <= by_stream["last_epoch"]:
            return "epoch_stale", None
        if (epoch, seq) != (by_stream["last_epoch"] + 1, 1):
            return "epoch_gap", None
        return None, ("advance", by_stream)
    entry = _http_registry_entry(state, stream_id=sid)
    if entry is None or (entry["actor_id"], entry["host_id"]) != (cred["actor_id"], cred["host_id"]):
        return "stream_unregistered", None
    if epoch < entry["last_epoch"]:
        return "epoch_stale", None
    if epoch > entry["last_epoch"]:
        return "epoch_gap", None
    if seq <= entry["last_seq"]:
        return "seq_stale", None
    if seq > entry["last_seq"] + 1:
        return "seq_gap", None
    return None, ("advance", entry)


def _http_repeats(obj, names) -> bool:
    return bool(getattr(obj, "duplicate_names", frozenset()) & set(names))


def _http_domain_int(value) -> bool:
    return is_int(value) and abs(value) <= 2 ** 53


def _http_domain_str(value) -> bool:
    return isinstance(value, str) and not any("\ud800" <= ch <= "\udfff" for ch in value)


def _http_bindable(env) -> bool:
    """The binding members of PROTOCOL.md §9 (TRZ-ACC-001): each one present
    once, with its form and a value in the closed JSON domain (§4.2)."""
    ctx = env.get("context")
    actor = env.get("actor")
    if _http_repeats(env, ("schema_major", "event_id", "type", "actor", "stream_id", "stream_epoch",
                           "producer_seq", "context")) \
            or _http_repeats(actor, ("id", "kind")) or _http_repeats(ctx, ("host_id",)):
        return False
    if not isinstance(actor, dict) or not isinstance(ctx, dict):
        return False
    return (all(_http_domain_int(env.get(m)) and env[m] >= 1
                for m in ("schema_major", "stream_epoch", "producer_seq"))
            and all(is_ulid(v) for v in (env.get("event_id"), actor.get("id"), env.get("stream_id"),
                                         ctx.get("host_id")))
            and _in(actor.get("kind"), ACTOR_KINDS) and _http_domain_str(env.get("type")))


@functools.lru_cache(maxsize=None)
def _http_documented_codes(repo_root: Path = REPO_ROOT) -> frozenset:
    """Every wire code of docs/conformance.md ("Matching a refusal"): a code
    span, or the value of an `error` member, in the documents that name codes."""
    text = "".join((repo_root / "docs" / p).read_text(encoding="utf-8")
                   for p in ("protocol/PROTOCOL.md", "protocol/HTTP-BINDING.md", "event-schemas.md"))
    return frozenset(re.findall(r"`([a-z0-9_]+)`", text)) \
        | frozenset(re.findall(r'"error": *"([a-z0-9_]+)"', text))


def _http_problem_code(problem: str) -> str:
    """The code that the specification states for one problem, else
    `envelope_invalid` (TRZ-ACC-003). The rule that found the problem sets the
    code (`_coded`). The text of a message never does, because a message can
    quote a value of the fixture."""
    known = _http_documented_codes() & (REASON_TOKEN.keys() | {
        "identity_revision_form_invalid", "revocation_form_invalid", "retire_not_authorized"})
    code = getattr(problem, "code", None)
    return code if code in known else "envelope_invalid"


def _http_content_refusal(problems: list[str], catalog_ok: bool = True) -> str:
    """The Phase B code of the content problems of one envelope. A fixture breaks
    one rule: problems with different codes give a value that matches no response."""
    codes = sorted({_http_problem_code(p) for p in problems})
    if "type_not_allowed_for_kind" in codes:
        # Before the other content checks (TRZ-ACC-004). `catalog_ok` is false when
        # the broker allows the type and only the event's own invalid minor does not.
        if catalog_ok:
            return "type_not_allowed_for_kind"
        codes.remove("type_not_allowed_for_kind")
    return codes[0] if len(codes) == 1 else f"<several codes: {', '.join(codes)}>"


def _http_submit(state: dict, cred: dict, env: dict, body_bytes: int, declared: dict | None,
                 raw: bytes | None = None):
    """Step 7 of HTTP-BINDING.md §5.4: admission (PROTOCOL.md §9) of a parsed
    envelope. `declared` is the fixture's stated response, consulted only for
    the one thing the validator cannot compute — a fresh `broker_time`."""
    if not _http_bindable(env):
        major = env.get("schema_major")
        if _http_domain_int(major) and major > 1 and not _http_repeats(env, ("schema_major",)):
            return _http_phase_a("unsupported_schema_major")
        return _http_phase_a("envelope_unparseable")
    if env["schema_major"] > 1:
        return _http_phase_a("unsupported_schema_major")
    eid = env["event_id"]
    if env["actor"]["id"] != cred["actor_id"] or env["actor"]["kind"] != cred["actor_kind"]:
        return _http_phase_a("principal_mismatch", eid)
    if env["context"]["host_id"] != cred["host_id"]:
        return _http_phase_a("host_mismatch", eid)
    stored = state["index"].get(eid)
    if stored is not None:
        if stored["key"] != _http_producer_key(env) or stored["digest"] != _http_core_digest(env, raw):
            return _http_phase_a("event_id_reuse", eid)
        if stored["result"] == "accepted":
            return _HttpOutcome(200, _http_accepted_body(env, stored["origin_seq"],
                                                         stored["broker_time"], True),
                                {"content-type": "application/json", "cache-control": "no-store"})
        return _http_refusal(422, stored["reason"], "B", eid, True)
    code, registry_effect = _http_position(state, env, cred)
    if code is None:
        code = _http_signature_refusal(state, cred, env)
    if code is not None:
        return _http_phase_a(code, eid)
    first_registration = registry_effect[0] == "register"
    # Phase B — content only.
    reason = None
    minors = state["supported_minors"] or HTTP_SPEC_MINORS
    own = env.get("schema_minor")
    # The order of TRZ-ACC-004.
    if any(e.startswith("JSON domain") for e in validate_event(env)):
        reason = "json_domain_violation"
    elif body_bytes > HTTP_INLINE_LIMIT:
        reason = "inline_event_too_large"
    elif env["type"] == CARRIER_TYPE and max(minors) < CARRIER_MIN_MINOR:
        reason = "type_not_allowed_for_kind"  # a broker that supports no carrier (TRZ-FAM-249)
    elif env["type"] == CARRIER_TYPE and is_int(own) and own >= CARRIER_MIN_MINOR \
            and own not in minors:
        reason = "carrier_minor_unsupported"
    elif env["type"] == CARRIER_TYPE and carrier_refusal(env, tuple(state["supported_algs"])):
        reason = carrier_refusal(env, tuple(state["supported_algs"]))[0]
    elif env["type"] == SUCCESSION_TYPE and not _pos_int(own) \
            and max(minors) < CATALOG_ADDED[SUCCESSION_TYPE]:
        reason = "type_not_allowed_for_kind"  # the table of the highest supported minor
    else:
        judged = env
        if env["type"] == SUCCESSION_TYPE and _pos_int(own):
            # The catalog of the highest supported minor that is not higher than
            # the event's (TRZ-FAM-250). It exists: the list starts at 0
            # (TRZ-HTTP-139). The submitted event does not change, and an invalid
            # minor stays visible to the envelope check.
            judged = {**env, "schema_minor": max(m for m in minors if m <= own)}
        errs = [e for e in validate_event(judged) if getattr(e, "code", None) not in CARRIER_REFUSALS]
        if errs:
            reason = _http_content_refusal(errs, env["type"] != SUCCESSION_TYPE or _pos_int(own))
    key, digest = _http_producer_key(env), _http_core_digest(env, raw)
    if reason is not None:
        def reject_effect(st, first=first_registration, eff=registry_effect):
            if first:
                return       # PROTOCOL.md §9: a first registration's rejection binds nothing
            st["index"][eid] = {"key": key, "digest": digest, "result": "rejected", "reason": reason}
            _http_apply_registry(st, eff, env)
        out = _http_refusal(422, reason, "B", eid, False)
        out.effect = reject_effect
        return out
    if state["transient"] is not None:
        return _http_refusal(503, state["transient"], "B", eid,
                             extra_headers={"retry-after": "*"})
    origin_seq = state["log_last"] + 1
    broker_time = ((declared or {}).get("body") or {}).get("broker_time")

    def accept_effect(st, eff=registry_effect, bt=broker_time):
        st["log_last"] = origin_seq
        st["index"][eid] = {"key": key, "digest": digest, "result": "accepted",
                            "origin_seq": origin_seq, "broker_time": bt}
        _http_apply_registry(st, eff, env, accepted=True)
    out = _HttpOutcome(200, _http_accepted_body(env, origin_seq, broker_time, False),
                       {"content-type": "application/json", "cache-control": "no-store"},
                       accept_effect)
    return out


def _http_apply_registry(state: dict, effect, env: dict, accepted: bool = False) -> None:
    kind, entry = effect
    if kind == "register":
        state["registry"].append(dict(entry))
    elif env.get("type") == "stream.end" and accepted \
            and isinstance(env.get("payload"), dict) and env["payload"].get("retire") is True:
        # Retirement (§3.3): the forward key is released and the stream_id keeps
        # a permanent `retired` reservation that nothing reopens.
        state["registry"].remove(entry)
        state["retired"][entry["stream_id"]] = (entry["actor_id"], entry["host_id"],
                                                entry["store_label"])
    elif env.get("type") == "stream.start":
        entry["last_epoch"], entry["last_seq"] = env["stream_epoch"], 1
    else:
        entry["last_seq"] = env["producer_seq"]


def _http_resource(state: dict, path: str):
    """(kind, generation, argument) for a request path, or None when the broker
    serves no such resource (§3.2, §3.3)."""
    if path == HTTP_DISCOVERY_PATH:
        return ("discovery", None, None)
    base = urllib.parse.urlsplit(state["base_url"]).path
    if base and not path.startswith(base + "/"):
        return None
    parts = path[len(base):].split("/")
    if len(parts) < 3 or parts[0] != "":
        return None
    generation, rest = parts[1], parts[2:]
    if generation not in state["generations"]:
        return ("unserved", generation, None)
    if rest == ["events"]:
        return ("events", generation, None)
    if rest in (["fetch"], ["acks"], ["query"]):      # HTTP-BINDING.md §8.1
        return (rest[0], generation, None)
    if len(rest) == 2 and rest[0] == "streams":
        return ("streams", generation, urllib.parse.unquote(rest[1]))
    return None


def _http_discovery_body(state: dict) -> dict:
    body = {"broker_id": state["broker_id"], "domain": state["domain"],
            "event_path": {"base_url": state["base_url"], "generations": list(state["generations"])},
            "limits": {"transport_ceiling_bytes": HTTP_CEILING,
                       "inline_limit_bytes": HTTP_INLINE_LIMIT,
                       "max_fetch_wait_seconds": HTTP_MAX_FETCH_WAIT},
            "content_encodings": list(state["content_encodings"])}
    if state.get("enrollment") is not None:
        body["enrollment"] = state["enrollment"]
    if state.get("supported_minors") is not None:
        body["supported_minors"] = list(state["supported_minors"])
    return body


def _http_media_type_ok(value) -> bool:
    if not isinstance(value, str):
        return False
    parts = [p.strip().lower() for p in value.split(";")]
    if parts[0] != "application/json":
        return False
    return parts[1:] in ([], ["charset=utf-8"], ['charset="utf-8"'])


def _http_compute(state: dict, request: dict, envelopes: dict, declared, where: str, errs: list):
    state["judged"] = False     # this request is a submission that reaches step 6
    method = request.get("method")
    headers = {str(k).lower(): v for k, v in (request.get("headers") or {}).items()}
    resource = _http_resource(state, request.get("path", ""))
    # 1. Resource and method.
    if resource is None or resource[0] == "unserved":
        return _HttpOutcome(404)
    kind = resource[0]
    allowed = {"discovery": "GET", "events": "POST", "streams": "GET", "fetch": "POST",
               "acks": "POST", "query": "POST"}[kind]
    if method != allowed:
        return _HttpOutcome(405, headers={"allow": allowed})
    if kind == "discovery":
        return _HttpOutcome(200, _http_discovery_body(state), {
            "content-type": "application/json", "cache-control": "no-store"})
    # 2. Authentication; 3. the transport fence.
    cred, refusal = _http_authenticate(state, headers)
    if refusal is not None:
        if kind != "events":
            refusal.body.pop("phase", None)
        return refusal
    fence = _http_fence(cred)
    if fence is not None:
        out = _http_phase_a(fence)
        if kind != "events":
            out.body.pop("phase", None)
        return out
    if kind == "streams":
        label = resource[2]
        if not isinstance(label, str) or not STORE_LABEL_RE.match(label):
            return _http_refusal(400, "store_label_invalid")
        entry = _http_registry_entry(state, key=(cred["actor_id"], cred["host_id"], label))
        body = {"store_label": label, "state": "none"}
        if entry is not None:
            body = {"store_label": label, "state": "live", "stream_id": entry["stream_id"],
                    "last_epoch": entry["last_epoch"], "last_seq": entry["last_seq"]}
        return _HttpOutcome(200, body, {"content-type": "application/json",
                                        "cache-control": "no-store"})
    # 4. Media type and content coding.
    if not _http_media_type_ok(headers.get("content-type")):
        return _http_refusal(415, "unsupported_media_type")
    coding = headers.get("content-encoding", "identity")
    if coding not in state["content_encodings"]:
        return _http_refusal(415, "unsupported_content_encoding")
    # The body as sent (decoded).
    env, text, problem = _http_request_body(request, envelopes)
    if problem is not None:
        errs.append(f"{where}: {problem}")
        return None
    if "content_length" in request:
        size = request["content_length"]
    elif env is not None:
        size = len(_http_bytes(env))
    else:
        size = len((text or "").encode("utf-8"))
    # 5. The transport ceiling.
    if size > HTTP_CEILING:
        return _http_refusal(413, "request_too_large")
    # 6. Parse.
    state["judged"] = kind == "events"
    if text is not None:
        try:
            env = loads_json_document(text)
        except (json.JSONDecodeError, ValueError):
            env = None
    if kind != "events":
        return _http_consume(state, cred, kind, env, request, envelopes, where, errs)
    if not isinstance(env, dict):
        return _http_phase_a("envelope_unparseable")
    # 7. Admission.
    return _http_submit(state, cred, env, size, declared,
                        text.encode("utf-8", "surrogatepass") if text is not None else None)


def _http_consume(state, cred, kind, body, request, envelopes, where, errs):
    """Steps 6 and after for the resources of HTTP-BINDING.md §8."""
    if "envelope" in request:
        errs.append(f"{where}: a {kind} request carries a `body` or `body_text`, not an envelope")
        return None
    if kind in ("fetch", "acks") and state["config"] is None:
        errs.append(f"{where}: a fixture that fetches or acknowledges states broker.delivery")
        return None
    if not isinstance(body, dict) or json_domain_problems(body):
        return _http_refusal(400, "request_invalid")
    if kind == "fetch":
        return _http_fetch(state, cred, body, envelopes)
    if kind == "acks":
        return _http_ack(state, cred, body)
    return _http_query(state, cred, body)


def _http_state(data: dict, errs: list):
    broker = data.get("broker")
    if not isinstance(broker, dict) or not set(broker) <= HTTP_BROKER_KEYS \
            or not {"broker_id", "domain", "base_url", "generations"} <= set(broker):
        errs.append(f"broker must be an object over {sorted(HTTP_BROKER_KEYS)} with broker_id, "
                    "domain, base_url, generations")
        return None
    if not is_ulid(broker["broker_id"]) or not nonempty_str(broker["domain"]):
        errs.append("broker.broker_id is a ULID and broker.domain a non-empty string")
    base = broker["base_url"]
    split = urllib.parse.urlsplit(base) if isinstance(base, str) else None
    if split is None or split.scheme not in ("http", "https") or not split.netloc \
            or split.query or split.fragment or base.endswith("/"):
        errs.append("broker.base_url is an absolute http(s) URI with no query, fragment or "
                    "trailing `/` (HTTP-BINDING.md §3.1)")
    gens = broker["generations"]
    if not (isinstance(gens, list) and gens and len(set(gens)) == len(gens) and "v1" in gens):
        errs.append("broker.generations is a non-empty list of distinct names that contains `v1`")
    encodings = broker.get("content_encodings", ["identity"])
    if not (isinstance(encodings, list) and "identity" in encodings):
        errs.append("broker.content_encodings contains `identity`")
    transient = broker.get("transient")
    if transient is not None and transient not in HTTP_TRANSIENT:
        errs.append(f"broker.transient is one of {sorted(HTTP_TRANSIENT)}")
    minors = broker.get("supported_minors")
    if "supported_minors" in broker and not (
            isinstance(minors, list) and minors and all(_pos_int(m) for m in minors)
            and minors == list(range(len(minors)))):
        errs.append("broker.supported_minors is the list of all integers from 0 to the highest "
                    "supported minor (HTTP-BINDING.md §3.1, TRZ-HTTP-139)")
        minors = None
    state = {"broker_id": broker["broker_id"], "domain": broker["domain"], "base_url": base,
             "supported_minors": minors,
             "generations": gens, "content_encodings": encodings,
             "log_last": broker.get("log_last_origin_seq", 0), "transient": transient,
             "enrollment": broker.get("enrollment"), "credentials": {}, "registry": [],
             "index": {}, "retired": {},
             "supported_algs": broker.get("supported_algs", [KP.ED25519]),
             "require_signatures": broker.get("require_signatures", False)}
    if not (isinstance(state["supported_algs"], list) and KP.ED25519 in state["supported_algs"]
            and set(state["supported_algs"]) <= set(KP.ALGS)):
        errs.append("broker.supported_algs lists algorithms of §17.2.4 and contains ed25519")
    if not isinstance(state["require_signatures"], bool):
        errs.append("broker.require_signatures is a boolean")
    if not _pos_int(state["log_last"]):
        errs.append("broker.log_last_origin_seq is an integer >= 0")
    for token, cred in (data.get("credentials") or {}).items():
        if not (isinstance(cred, dict) and HTTP_CREDENTIAL_KEYS <= set(cred)
                and set(cred) <= HTTP_CREDENTIAL_KEYS | HTTP_CREDENTIAL_OPTIONAL):
            errs.append(f"credential {token!r} has {sorted(HTTP_CREDENTIAL_KEYS)} and optionally "
                        f"{sorted(HTTP_CREDENTIAL_OPTIONAL)}")
            continue
        if "key_record" in cred and KP.key_problems(cred["key_record"]):
            errs.append(f"credential {token!r}: key_record is not a valid KeyRecord (§17.2.4)")
        if not HTTP_CREDENTIAL_LABEL_RE.match(str(token)):
            errs.append(f"credential {token!r} is a label [a-z0-9-]{{1,32}}, never a credential value")
        if not all(is_ulid(cred[k]) for k in ("actor_id", "host_id", "credential_id")) \
                or cred["actor_kind"] not in ACTOR_KINDS \
                or cred["credential_state"] not in ("active", "revoked") \
                or cred["principal_state"] not in PIN_STATES:
            errs.append(f"credential {token!r}: ULID ids, an actor kind, active|revoked, a pin state")
        state["credentials"][token] = cred
    for entry in data.get("registry") or []:
        if not (isinstance(entry, dict) and set(entry) == HTTP_REGISTRY_KEYS
                and STORE_LABEL_RE.match(str(entry["store_label"]))
                and _pos_int(entry["last_epoch"], 1) and _pos_int(entry["last_seq"], 1)):
            errs.append(f"registry entry {entry!r} has exactly {sorted(HTTP_REGISTRY_KEYS)} (live)")
            continue
        state["registry"].append(dict(entry))
    envelopes = data.get("envelopes") or {}
    for prior in data.get("acceptance_index") or []:
        env = envelopes.get(prior.get("envelope")) if isinstance(prior, dict) else None
        if env is None or not set(prior) <= HTTP_INDEX_KEYS:
            errs.append(f"acceptance_index entry {prior!r} names a declared envelope")
            continue
        row = {"key": _http_producer_key(env), "digest": _http_core_digest(env),
               "result": prior.get("result")}
        if prior.get("result") == "accepted":
            if not (_pos_int(prior.get("origin_seq"), 1) and parse_rfc3339(prior.get("broker_time"))):
                errs.append("an accepted acceptance_index entry has origin_seq and broker_time")
            row.update(origin_seq=prior.get("origin_seq"), broker_time=prior.get("broker_time"))
        elif prior.get("result") == "rejected" and nonempty_str(prior.get("reason")):
            row["reason"] = prior["reason"]
        else:
            errs.append("an acceptance_index entry is accepted, or rejected with a reason")
        state["index"][env["event_id"]] = row
    _http_dlv_state(data, state, envelopes, errs)
    return state


def _json_equal(left, right) -> bool:
    """Equality of two JSON values. In Python, `True == 1`; in JSON, a boolean
    never equals a number."""
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(_json_equal(v, right[k]) for k, v in left.items())
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(map(_json_equal, left, right))
    return isinstance(left, bool) == isinstance(right, bool) and left == right


def _http_repeated_headers(headers, where: str) -> list[str]:
    """Header names have no case, so a fixture states each name one time. Two
    spellings of one name would hide a value from every check of that header."""
    names = [str(k).lower() for k in headers] if isinstance(headers, dict) else []
    return [f"{where}: header {n} is stated more than one time (names have no case)"
            for n in sorted({n for n in names if names.count(n) > 1})]


def _http_headers_problems(stated, computed: dict, where: str) -> list[str]:
    if not isinstance(stated, dict):
        return [f"{where}: response.headers is an object"]
    lowered = {str(k).lower(): v for k, v in stated.items()}
    problems = _http_repeated_headers(stated, f"{where}: response")
    if set(lowered) != set(computed):
        problems.append(f"{where}: response headers {sorted(lowered)} != the binding's "
                        f"{sorted(computed)}")
    for name, value in computed.items():
        got = lowered.get(name)
        if value == "*":
            # delay-seconds = 1*DIGIT, so 0 is valid (RFC 9110 §10.2.3).
            if not (isinstance(got, str) and re.fullmatch(r"[0-9]+", got)):
                problems.append(f"{where}: {name} is a delay in seconds, 0 or more")
        elif name == "cache-control" and isinstance(got, str):
            # Directive names have no case (RFC 9111 §5.2). The binding uses no argument.
            if {d.strip(" \t").lower() for d in got.split(",")} - {""} != {value}:
                problems.append(f"{where}: header {name} is {got!r}, the binding gives {value!r}")
        elif got != value:
            problems.append(f"{where}: header {name} is {got!r}, the binding gives {value!r}")
    return problems


def _http_expected_of(outcome) -> str:
    if outcome.status == 410 and isinstance(outcome.body, dict) \
            and outcome.body.get("error") == "history_expired":
        return "gap-detected"
    if outcome.status == 200 and isinstance(outcome.body, dict) and outcome.body.get("replayed"):
        return "dedup-noop"
    return HTTP_STATUS_OUTCOME.get(outcome.status) or "accept"


def validate_http_exchange(data: dict, requirement_ids: set | None = None) -> list[str]:
    """Validate one `http-exchange` fixture. A fixture whose own structure is
    malformed (a member of the wrong type where the fixture format fixes one)
    is reported as a problem, never as an uncaught exception."""
    try:
        return _validate_http_exchange(data, requirement_ids)
    except (TypeError, AttributeError, KeyError, IndexError, ValueError, OverflowError,
            OSError) as exc:
        return [f"malformed fixture structure: {type(exc).__name__}: {exc}"]


def _validate_http_exchange(data: dict, requirement_ids: set | None = None) -> list[str]:
    errs = repeated_name_problems(data)
    if errs:
        return errs
    missing = HTTP_FIXTURE_REQUIRED - set(data)
    extra = set(data) - HTTP_FIXTURE_KEYS
    if missing or extra:
        return [f"missing {sorted(missing)}, unknown {sorted(extra)}"]
    if data.get("category") != "http-binding":
        errs.append("an http-exchange fixture is in the `http-binding` category")
    reqs = data["requirements"]
    known = requirement_ids if requirement_ids is not None else _http_requirement_ids()
    state = _http_state(data, errs)
    if state is None or errs:
        return errs
    envelopes = data.get("envelopes") or {}
    steps = data["steps"]
    if not (isinstance(steps, list) and steps):
        return errs + ["steps is a non-empty list"]
    errs.extend(_http_wire_byte_problems(envelopes, steps))
    if errs:
        return errs
    last = None
    judged = False      # a compared response comes from the parse or the admission of a submission
    for number, step in enumerate(steps, start=1):
        where = f"step {number}"
        if isinstance(step, dict) and set(step) == {"retention"}:
            floor = step["retention"]
            if not (isinstance(floor, dict) and set(floor) == HTTP_RETENTION_KEYS
                    and _pos_int(floor["history_floor_recv_seq"], state["floor"])):
                errs.append(f"{where}: retention is {{history_floor_recv_seq}}, never below the floor")
                return errs
            state["floor"] = floor["history_floor_recv_seq"]   # retention only removes history
            continue
        if isinstance(step, dict) and set(step) == {"transient"}:
            if step["transient"] is not None and not _in(step["transient"], HTTP_TRANSIENT):
                errs.append(f"{where}: transient is null or one of {sorted(HTTP_TRANSIENT)}")
                return errs
            state["transient"] = step["transient"]
            continue
        if isinstance(step, dict) and "at" in step:
            at = _http_ms(step["at"])
            if state["now"] is None or at is None or at < state["now"]:
                errs.append(f"{where}: `at` is an RFC 3339 time, not before broker.delivery.now or an "
                            "earlier step")
                return errs
            state["now"] = at
        _http_sweep(state)
        if not (isinstance(step, dict) and set(step) <= HTTP_STEP_KEYS and "request" in step
                and (("response" in step) != ("lost" in step))):
            errs.append(f"{where}: a step is {{request, response}} or {{request, lost, broker_time?}}")
            return errs
        request = step["request"]
        if not (isinstance(request, dict) and set(request) <= HTTP_REQUEST_KEYS
                and {"method", "path"} <= set(request)
                and sum(k in request for k in ("envelope", "body", "body_text")) <= 1):
            errs.append(f"{where}: request is {{method, path, headers?}} with at most one body form")
            return errs
        errs.extend(_http_repeated_headers(request.get("headers"), f"{where}: request"))
        auth = {str(k).lower(): v for k, v in (request.get("headers") or {}).items()}.get("authorization")
        if auth is not None and not (isinstance(auth, str) and HTTP_AUTH_RE.match(auth)):
            errs.append(f"{where}: Authorization is `<scheme> {{{{credential:<label>}}}}`: a fixture "
                        "names a credential, it never carries one")
            return errs
        declared = step.get("response")
        if "lost" in step and "broker_time" in step:
            declared = {"body": {"broker_time": step["broker_time"]}}
        outcome = _http_compute(state, request, envelopes, declared, where, errs)
        if outcome is None:
            return errs
        judged = judged or ("response" in step and state["judged"])
        if "lost" in step:
            if step["lost"] not in HTTP_LOST:
                errs.append(f"{where}: lost is one of {sorted(HTTP_LOST)}")
            elif step["lost"] == "after-commit":
                if outcome.effect is None:
                    errs.append(f"{where}: lost after-commit, but the request commits nothing")
                elif outcome.status == 200 and outcome.body.get("result") == "accepted" \
                        and outcome.body.get("broker_time") is None:
                    errs.append(f"{where}: a lost acceptance states the `broker_time` it committed")
                else:
                    outcome.effect(state)
            continue
        if not (isinstance(declared, dict) and set(declared) <= HTTP_RESPONSE_KEYS
                and "status" in declared):
            errs.append(f"{where}: response is {{status, headers?, body?}}")
            return errs
        if declared["status"] != outcome.status:
            errs.append(f"{where}: status {declared['status']}, the binding answers {outcome.status}"
                        + (f" {outcome.body.get('error')}" if isinstance(outcome.body, dict)
                           and "error" in outcome.body else ""))
            return errs
        errs.extend(_http_headers_problems(declared.get("headers", {}), outcome.headers, where))
        if outcome.body is not None:
            outcome.body = _http_bind(outcome.body, declared.get("body"), state, where, errs)
        if outcome.body is None:
            if "body" in declared:
                errs.append(f"{where}: a {outcome.status} response of this binding states no body")
        elif not _json_equal(declared.get("body"), outcome.body):
            errs.append(f"{where}: body {declared.get('body')!r} != the binding's {outcome.body!r}")
        if isinstance(outcome.body, dict) and outcome.body.get("result") == "accepted" \
                and not parse_rfc3339(outcome.body.get("broker_time")):
            errs.append(f"{where}: an accepted response carries an RFC 3339 broker_time")
        if outcome.effect is not None and not errs:
            outcome.effect(state)
        last = outcome
    if last is None:
        errs.append("the last step states a response")
    elif _http_expected_of(last) != data["expected"]:
        errs.append(f"expected {data['expected']!r}, the last response is "
                    f"{_http_expected_of(last)!r}")
    after = data.get("after")
    if after is not None:
        rows = {label: {"state": r["state"], "attempt": r["attempt"]}
                for label, r in state["rows"].items()}
        if not (isinstance(after, dict) and set(after) <= {"registry", "deliveries"}):
            errs.append("after is {registry?, deliveries?}")
        elif "deliveries" in after and not _json_equal(after["deliveries"], rows):
            errs.append(f"after.deliveries {after['deliveries']!r} != the recomputed {rows!r}")
        elif "registry" in after and sorted(map(json.dumps, after.get("registry", []))) != \
                sorted(map(json.dumps, state["registry"])):
            errs.append(f"after.registry {after.get('registry')!r} != the recomputed "
                        f"{state['registry']!r}")
    return errs + _http_requirement_problems(reqs, known, judged)


# --- The HTTP binding: the enrollment channel (HTTP-BINDING.md §9) ------
# An `http-enrollment` fixture is the HTTP CARRIAGE of one committed enrollment
# transcript. The transcript stays the single source of truth for the message
# content (its signatures, echoes, state walk and verdict are recomputed by
# `validate_enrollment_transcript`); this fixture names it by id and states only
# what HTTP adds: the connection of each request, its path and headers, and the
# response's status, headers and message name or error body. The validator
# RECOMPUTES every response — the check order of §9.6, the path table of §9.2,
# the pre-enrollment credential of §9.4, the status table of §9.5 and the
# connection rules of §9.1 and §9.7 — and requires every channel message of the
# transcript to be carried exactly once, in order, on its own connection.
HTTP_ENROLL_SHAPE = "http-enrollment"
HTTP_ENROLL_REQUIRED = {"id", "category", "shape", "description", "expected", "requirements",
                        "transcript", "broker", "steps"}
HTTP_ENROLL_KEYS = HTTP_ENROLL_REQUIRED | {"credentials"}
HTTP_ENROLL_GENERATIONS = ("v1", "v1.1")
# §9.2: the path of every client → broker message, and the answers it may get.
HTTP_ENROLL_PATHS = {"EnrollHello": "hello", "EnrollRequest": "request",
                     "HostEnrollRequest": "host", "EnrollProof": "proof",
                     "EnrollStatusRequest": "status_request", "EnrollStatus": "status",
                     "CredentialRequest": "credential_request",
                     "CredentialProof": "credential_proof"}
HTTP_ENROLL_ANSWERS = {"EnrollHello": ("EnrollHelloResult",),
                       "EnrollRequest": ("EnrollChallenge",),
                       "HostEnrollRequest": ("EnrollChallenge",),
                       "EnrollProof": ("EnrollResult", "EnrollPending"),
                       "EnrollStatusRequest": ("EnrollStatusChallenge",),
                       "EnrollStatus": ("EnrollStatusResponse",),
                       "CredentialRequest": ("CredentialChallenge",),
                       "CredentialProof": ("CredentialResult",)}
HTTP_ENROLL_CREDENTIAL_MESSAGES = {"CredentialRequest", "CredentialProof"}
HTTP_ENROLL_V11_NAMES = {"credential_request", "credential_proof"}
# Transcript entries that never travel on the channel: the token is provisioned
# out of band and travels inside a request; a decision and an attestation are
# authority events (PROTOCOL.md §17.2.1, §17.2.3).
HTTP_ENROLL_OFF_CHANNEL = {"EnrollToken", "enrollment.decision", "authority.attestation"}
# §9.5: the status of every refusal code of the channel.
HTTP_ENROLL_STATUS = {
    "message_malformed": 400, "unauthenticated": 401,
    "session_mismatch": 403, "authority_invalid": 403, "proof_invalid": 403,
    "token_invalid": 403, "token_audience_mismatch": 403, "token_binding_mismatch": 403,
    "token_host_mismatch": 403, "token_consumed": 403, "token_missing": 403,
    "kind_not_allowed": 403, "alg_unsupported": 403, "host_approval_required": 403,
    "actor_retired": 403, "principal_suspended": 403,
    "proof_replayed": 409, "status_replayed": 409, "key_already_enrolled": 409,
    "challenge_expired": 410, "token_expired": 410,
    "request_too_large": 413, "unsupported_media_type": 415,
    "unsupported_content_encoding": 415,
}
# §9.4: the pre-enrollment credential of each trace.
HTTP_ENROLL_CREDENTIAL_KIND = {"loopback": "runtime", "offhost": "enrollment-secret"}
HTTP_ENROLL_CREDENTIAL_KEYS = {"kind", "state"}
HTTP_ENROLL_LOST = {"connection-closed", "undefined-response"}
HTTP_ENROLL_STEP_KEYS = {"request", "response", "lost"}
HTTP_ENROLL_REQUEST_KEYS = {"conn", "method", "path", "headers", "message", "body_text",
                            "content_length"}
HTTP_ENROLL_RESPONSE_KEYS = {"status", "headers", "message", "body"}
HTTP_ENROLL_CONN_RE = re.compile(r"^c[0-9]{1,3}$")
HTTP_ENROLL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,127}$")
HTTP_ENROLL_REALM = 'Bearer realm="trenza-enroll"'


def _http_enroll_load_transcript(tid, repo_root: Path, cache: dict | None):
    """(transcript, problems) for the transcript a carriage fixture names."""
    if not (isinstance(tid, str) and HTTP_ENROLL_ID_RE.match(tid)):
        return None, [f"transcript {tid!r} is the id of an enrollment-transcript fixture"]
    if cache is not None and tid in cache:
        return cache[tid]
    path = repo_root / "conformance" / "fixtures" / f"{tid}.json"
    result = None, [f"transcript {tid!r}: no fixture conformance/fixtures/{tid}.json"]
    if path.is_file():
        try:
            data = load_fixture(path)
        except (json.JSONDecodeError, ValueError) as exc:
            data, result = None, (None, [f"transcript {tid!r} is not valid JSON: {exc}"])
        if isinstance(data, dict):
            if data.get("id") != tid or data.get("shape") != ENROLLMENT_SHAPE:
                result = None, [f"transcript {tid!r} is not an {ENROLLMENT_SHAPE!r} with that id"]
            else:
                found = repeated_name_problems(data) or validate_enrollment_transcript(data)
                result = (data, []) if not found else \
                    (None, [f"transcript {tid!r} does not validate: {found[0]}"])
    if cache is not None:
        cache[tid] = result
    return result


def _http_enroll_exchanges(transcript: dict):
    """The transcript's channel messages as (request, answer, conn) exchanges,
    plus the problems that make the transcript impossible to carry."""
    problems: list[str] = []
    entries = [m for m in transcript.get("messages") or []
               if isinstance(m, dict) and not _in(m.get("name"), HTTP_ENROLL_OFF_CHANNEL)]
    exchanges = []
    i = 0
    while i < len(entries):
        entry = entries[i]
        name, conn = entry.get("name"), entry.get("conn", ENROLL_DEFAULT_CONN)
        if not _in(name, HTTP_ENROLL_PATHS):
            problems.append(f"transcript message {i + 1} ({name!r}) is a broker message with no "
                            "request before it")
            i += 1
            continue
        answer = None
        if i + 1 < len(entries) and _in(entries[i + 1].get("name"), ENROLL_BROKER_TO_CLIENT):
            answer = entries[i + 1]
            if answer.get("name") not in HTTP_ENROLL_ANSWERS[name]:
                problems.append(f"transcript: {answer.get('name')} does not answer {name}")
            if answer.get("conn", ENROLL_DEFAULT_CONN) != conn:
                problems.append(f"transcript: the answer to {name} travels on another connection")
            i += 1
        exchanges.append({"name": name, "conn": conn, "answer": answer,
                          "body": entry.get("body")})
        i += 1
    return exchanges, problems


def _http_enroll_response(status, code=None, *, allow=None):
    if code is None:
        return _HttpOutcome(status, None, {"allow": allow} if allow else {})
    headers = {"content-type": "application/json", "cache-control": "no-store"}
    if code == "unauthenticated":
        headers["www-authenticate"] = HTTP_ENROLL_REALM
    return _HttpOutcome(status, {"error": code}, headers)


def _http_enroll_parse_path(path):
    """(generation, name) of an enrollment path, or None for a path outside
    `/enroll/<generation>/<name>`."""
    if not isinstance(path, str):
        return None
    parts = path.split("/")
    if len(parts) != 4 or parts[0] != "" or parts[1] != "enroll" or not parts[2] or not parts[3]:
        return None
    return parts[2], parts[3]


def validate_http_enrollment(data: dict, requirement_ids: set | None = None,
                             repo_root: Path = REPO_ROOT, cache: dict | None = None) -> list[str]:
    errs = repeated_name_problems(data)
    if errs:
        return errs
    missing = HTTP_ENROLL_REQUIRED - set(data)
    extra = set(data) - HTTP_ENROLL_KEYS
    if missing or extra:
        return [f"missing {sorted(missing)}, unknown {sorted(extra)}"]
    if data.get("category") != "http-binding":
        errs.append("an http-enrollment fixture is in the `http-binding` category")
    reqs = data["requirements"]
    known = requirement_ids if requirement_ids is not None else _http_requirement_ids(repo_root)
    errs.extend(_http_requirement_problems(reqs, known))
    broker = data["broker"]
    gens = broker.get("generations") if isinstance(broker, dict) else None
    if not (isinstance(broker, dict) and set(broker) == {"generations"} and isinstance(gens, list)
            and gens and all(isinstance(g, str) for g in gens) and len(set(gens)) == len(gens)
            and "v1" in gens and set(gens) <= set(HTTP_ENROLL_GENERATIONS)):
        return errs + ["broker is {generations}: distinct enrollment generations from "
                       f"{list(HTTP_ENROLL_GENERATIONS)}, `v1` included (HTTP-BINDING.md §9.2)"]
    credentials = data.get("credentials") or {}
    if not isinstance(credentials, dict):
        return errs + ["credentials is an object keyed by credential label"]
    for label, cred in credentials.items():
        if not HTTP_CREDENTIAL_LABEL_RE.match(str(label)):
            errs.append(f"credential {label!r} is a label [a-z0-9-]{{1,32}}, never a credential value")
        if not (isinstance(cred, dict) and set(cred) == HTTP_ENROLL_CREDENTIAL_KEYS
                and _in(cred.get("kind"), set(HTTP_ENROLL_CREDENTIAL_KIND.values()))
                and _in(cred.get("state"), {"valid", "invalid"})):
            errs.append(f"credential {label!r} is {{kind: runtime|enrollment-secret, "
                        "state: valid|invalid}")
    transcript, found = _http_enroll_load_transcript(data["transcript"], repo_root, cache)
    errs.extend(found)
    if transcript is None or errs:
        return errs
    channel = transcript["channel"]
    exchanges, found = _http_enroll_exchanges(transcript)
    if found:
        return errs + found
    reason = transcript.get("reject_reason")
    # The one exchange the broker refuses: the transcript's last, unanswered
    # request of a broker-side refusal. Every other unanswered request is lost.
    refused = None
    if exchanges and exchanges[-1]["answer"] is None and transcript.get("expected") == "reject" \
            and not _in(reason, ENROLL_CLIENT_REASONS):
        refused = len(exchanges) - 1
    probe = transcript.get("v11_probe")
    reissue = transcript.get("reissue_path", "v1")
    if probe is not None and "v1.1" in gens:
        errs.append("the transcript's v1.1 probe was answered by a broker that serves no v1.1: "
                    "broker.generations has no `v1.1`")
    if reissue == "v1.1" and "v1.1" not in gens:
        errs.append("a v1.1 re-issuance travels on a broker that serves `v1.1`")
    steps = data["steps"]
    if not (isinstance(steps, list) and steps):
        return errs + ["steps is a non-empty list"]
    if errs:
        return errs
    pending = 0                 # the next transcript exchange to carry
    preflight: set = set()      # connections whose preflight the broker completed
    closed: set = set()         # connections the client may no longer use
    probed = False
    # What the CLIENT has seen (§9.7): a response that was lost never reached
    # it, so it cannot continue the exchange that the response would have
    # opened — the broker may have issued a nonce_b or finished a preflight, but
    # the client holds neither.
    client_preflight: set = set()   # connections whose EnrollHelloResult the client received
    unseen_nonces: set = set()      # nonce_b values of challenges whose response was lost
    transient = False               # the broker cannot take a message now (§9.5)
    for number, step in enumerate(steps, start=1):
        where = f"step {number}"
        if isinstance(step, dict) and set(step) == {"transient"}:
            if step["transient"] not in (None, "temporarily_unavailable"):
                return errs + [f"{where}: transient is null or `temporarily_unavailable` "
                               "(HTTP-BINDING.md §9.5)"]
            transient = step["transient"] is not None
            continue
        if not (isinstance(step, dict) and set(step) <= HTTP_ENROLL_STEP_KEYS and "request" in step
                and (("response" in step) != ("lost" in step))):
            return errs + [f"{where}: a step is {{request, response}} or {{request, lost}}"]
        request = step["request"]
        if not (isinstance(request, dict) and set(request) <= HTTP_ENROLL_REQUEST_KEYS
                and {"conn", "method", "path", "message"} <= set(request)):
            return errs + [f"{where}: request is {{conn, method, path, message, headers?, "
                           "body_text?}}"]
        if "lost" in step and not _in(step["lost"], HTTP_ENROLL_LOST):
            return errs + [f"{where}: lost is one of {sorted(HTTP_ENROLL_LOST)}"]
        if "body_text" in request and not isinstance(request["body_text"], str):
            return errs + [f"{where}: body_text is a string"]
        if _has_lone_surrogate(request.get("body_text", "")):
            return errs + [f"{where}: body_text has no UTF-8 form (a lone surrogate)"]
        if "content_length" in request and not (
                "body_text" not in request and _pos_int(request["content_length"], 1)):
            return errs + [f"{where}: content_length is a positive integer, stated instead of "
                           "body_text for a body that is never read"]
        conn, message = request["conn"], request["message"]
        if not (isinstance(conn, str) and HTTP_ENROLL_CONN_RE.match(conn)):
            return errs + [f"{where}: conn is a connection label c<N>"]
        if conn in closed:
            return errs + [f"{where}: connection {conn} was closed after a lost response; the "
                           "client recovers on a new connection (HTTP-BINDING.md §9.7)"]
        headers = request.get("headers") or {}
        if not isinstance(headers, dict):
            return errs + [f"{where}: request.headers is an object"]
        errs.extend(_http_repeated_headers(headers, f"{where}: request"))
        headers = {str(k).lower(): v for k, v in headers.items()}
        auth = headers.get("authorization")
        if auth is not None and not (isinstance(auth, str) and HTTP_AUTH_RE.match(auth)):
            return errs + [f"{where}: Authorization is `<scheme> {{{{credential:<label>}}}}`: a "
                           "fixture names a credential, it never carries one"]
        if pending >= len(exchanges):
            return errs + [f"{where}: every channel message of the transcript is already carried"]
        exchange = exchanges[pending]
        if message != exchange["name"]:
            return errs + [f"{where}: the next message of the transcript is {exchange['name']}, "
                           f"not {message!r}"]
        if conn != exchange["conn"]:
            return errs + [f"{where}: {message} travels on connection {exchange['conn']} in the "
                           f"transcript, not on {conn}"]
        name = HTTP_ENROLL_PATHS[message]
        want_gen = reissue if message in HTTP_ENROLL_CREDENTIAL_MESSAGES else "v1"
        parsed = _http_enroll_parse_path(request["path"])
        outcome = None
        allowed_status = None
        consumes = False
        probe_step = False
        # 1. Path and method (§9.2, §3.2).
        if parsed is None or parsed[0] not in gens:
            allowed_status = {404, 405}
            if parsed == ("v1.1", "credential_request") and probe is not None \
                    and message == "CredentialRequest" and not probed:
                allowed_status, probe_step = {probe.get("status")}, True
            outcome = _HttpOutcome(min(allowed_status))
        elif parsed[1] not in HTTP_ENROLL_PATHS.values() \
                or (parsed[0] == "v1.1" and parsed[1] not in HTTP_ENROLL_V11_NAMES):
            outcome = _HttpOutcome(404)
        elif request["method"] != "POST":
            outcome = _http_enroll_response(405, allow="POST")
        elif parsed != (want_gen, name):
            return errs + [f"{where}: {message} travels on /enroll/{want_gen}/{name}, not on "
                           f"{request['path']!r} (HTTP-BINDING.md §9.2)"]
        if probe is not None and message == "CredentialRequest" and not probed \
                and outcome is None:
            return errs + [f"{where}: the transcript's client probed /enroll/v1.1/"
                           "credential_request first; carry that probe before the v1 request"]
        if probe_step:
            probed = True
        sent = exchange["body"]
        if name != "hello" and channel == "offhost" and conn in preflight \
                and conn not in client_preflight:
            return errs + [f"{where}: the preflight response on {conn} was lost, so the client "
                           "never authenticated the peer and sends nothing else on it "
                           "(HTTP-BINDING.md §9.4, §9.7)"]
        if isinstance(sent, dict) and _in(sent.get("nonce_b"), unseen_nonces):
            return errs + [f"{where}: {message} answers a challenge whose response was lost; the "
                           "client never received that nonce_b and starts a new exchange "
                           "(HTTP-BINDING.md §9.7)"]
        if outcome is None:
            # 2. The off-host preflight binds the connection (§9.1, §9.6 step 2).
            if channel == "offhost" and name != "hello" and conn not in preflight:
                outcome, consumes = _http_enroll_response(403, "session_mismatch"), True
            # 3. The pre-enrollment credential (§9.4).
            elif name == "hello":
                if auth is not None:
                    return errs + [f"{where}: the preflight is secret-free: `hello` carries no "
                                   "Authorization header (HTTP-BINDING.md §9.4)"]
            else:
                match = HTTP_AUTH_RE.match(auth) if isinstance(auth, str) else None
                cred = credentials.get(match.group(2)) if match else None
                if match is None or match.group(1).lower() != "bearer" or cred is None \
                        or cred.get("state") != "valid" \
                        or cred.get("kind") != HTTP_ENROLL_CREDENTIAL_KIND.get(channel):
                    outcome = _http_enroll_response(401, "unauthenticated")
        if outcome is None:
            # 4. Media type; 5. size; 6. parse (§9.3, §9.6).
            if "content_length" in request:
                size = request["content_length"]
            elif "body_text" in request:
                size = len(request["body_text"].encode("utf-8", "surrogatepass"))
            else:
                size = len(json.dumps(sent, ensure_ascii=False).encode("utf-8", "surrogatepass"))
            if not _http_media_type_ok(headers.get("content-type")):
                outcome = _http_enroll_response(415, "unsupported_media_type")
            elif headers.get("content-encoding", "identity") != "identity":
                outcome = _http_enroll_response(415, "unsupported_content_encoding")
            elif size > HTTP_CEILING:
                outcome = _http_enroll_response(413, "request_too_large")
            elif "content_length" in request:
                return errs + [f"{where}: content_length is only for a body above the transport "
                               "ceiling, which is never read"]
            elif "body_text" in request:
                text = request["body_text"]
                try:
                    body = loads_json_document(text)
                except (json.JSONDecodeError, ValueError):
                    body = None
                if isinstance(body, dict) and not json_domain_problems(body):
                    return errs + [f"{where}: body_text is for a body that is not a JSON object "
                                   "in the closed domain; a valid message is the transcript's"]
                outcome = _http_enroll_response(400, "message_malformed")
        lost = step.get("lost")
        if outcome is None and transient:
            # §9.6 step 7: refused before the message is judged; nothing is recorded or consumed.
            outcome = _http_enroll_response(503, "temporarily_unavailable")
            outcome.headers["retry-after"] = "*"
        if outcome is None:
            # 7. The message itself: the transcript's own outcome (§9.5).
            consumes = True
            if exchange["answer"] is not None:
                outcome = _HttpOutcome(200, exchange["answer"]["name"],
                                       {"content-type": "application/json",
                                        "cache-control": "no-store"})
            elif pending == refused:
                status = HTTP_ENROLL_STATUS.get(reason)
                if status is None:
                    return errs + [f"{where}: {reason!r} has no status in HTTP-BINDING.md §9.5"]
                outcome = _http_enroll_response(status, reason)
            elif lost is None:
                return errs + [f"{where}: the transcript has no answer to {message}, so its "
                               "response is lost"]
        elif consumes:
            # The preflight refusal of step 2 is the transcript's own refusal.
            if pending != refused or reason != "session_mismatch":
                return errs + [f"{where}: the binding refuses {message} with session_mismatch "
                               f"(no completed preflight on {conn}), the transcript with "
                               f"{reason if pending == refused else 'nothing'!r}"]
        if consumes:
            pending += 1
            if name == "hello" and exchange["answer"] is not None:
                preflight.add(conn)     # §9.6: the broker sent the EnrollHelloResult
                if lost is None:
                    client_preflight.add(conn)
            answer = exchange["answer"]
            if lost is not None and answer is not None and isinstance(answer.get("body"), dict) \
                    and answer["name"] in ENROLL_NONCE_B_ISSUERS:
                unseen_nonces.add(answer["body"].get("nonce_b"))
        if lost is not None:
            if not consumes or pending - 1 == refused:
                return errs + [f"{where}: only the response to a carried message can be lost, "
                               "never a refusal"]
            # §9.7: a lost answer to a proof is recovered on a NEW connection.
            if lost == "connection-closed" or name == "proof":
                closed.add(conn)
            continue
        declared = step["response"]
        if not (isinstance(declared, dict) and set(declared) <= HTTP_ENROLL_RESPONSE_KEYS
                and "status" in declared):
            return errs + [f"{where}: response is {{status, headers?, message? | body?}}"]
        if allowed_status is not None:
            if not _in(declared["status"], allowed_status):
                return errs + [f"{where}: status {declared['status']}, the binding answers "
                               f"{sorted(allowed_status)}"]
        elif declared["status"] != outcome.status:
            return errs + [f"{where}: status {declared['status']}, the binding answers "
                           f"{outcome.status}" + (f" {outcome.body.get('error')}"
                                                  if isinstance(outcome.body, dict) else "")]
        computed_headers = outcome.headers
        if allowed_status is not None and declared["status"] == 405:
            computed_headers = {}
        errs.extend(_http_headers_problems(declared.get("headers", {}), computed_headers, where))
        if outcome.status == 200:
            if declared.get("message") != outcome.body or "body" in declared:
                errs.append(f"{where}: a 200 answer names the transcript's message "
                            f"{outcome.body!r} and states no body")
        elif outcome.body is None:
            if "body" in declared or "message" in declared:
                errs.append(f"{where}: a {outcome.status} response of this binding states no body")
        elif not _json_equal(declared.get("body"), outcome.body) or "message" in declared:
            errs.append(f"{where}: body {declared.get('body')!r} != the binding's {outcome.body!r}")
    if errs:
        return errs
    if pending != len(exchanges):
        errs.append(f"the steps carry {pending} of the transcript's {len(exchanges)} channel "
                    "exchanges; every one is carried")
    if probe is not None and not probed:
        errs.append("the transcript's v1.1 probe is not carried")
    if "response" not in steps[-1]:
        errs.append("the last step states a response")
    if data["expected"] != transcript.get("expected"):
        errs.append(f"expected {data['expected']!r}, the carried transcript is "
                    f"{transcript.get('expected')!r}")
    return errs
# --- The HTTP binding: delivery, acknowledgement, resumption, query -----
# HTTP-BINDING.md §8. The oracle threads the delivery rows, the fetch records
# and the token / cursor bindings from step to step, and recomputes every
# response. A fixture never states a token or a cursor VALUE: it names one as
# `{{token:<name>}}` / `{{cursor:<name>}}`. A name is bound the first time a
# response carries it, to the (row, attempt) or (position, filter) that the
# oracle computed, and a later request resolves the name back. A harness
# captures the opaque value under the same name.
HTTP_DLV_CONFIG_KEYS = {"now", "ack_wait_seconds", "max_deliver", "fetch_retry_horizon_seconds",
                        "replay_horizon_seconds", "max_clock_skew_seconds"}
HTTP_DLV_CONFIG_OPTIONAL = {"fetch_cutoff"}          # the cutoff of HTTP-BINDING.md §8.2
HTTP_DLV_ROW_KEYS = {"event", "recipient", "recv_seq"}
HTTP_DLV_ROW_OPTIONAL = {"id", "state", "attempt"}   # id: the row label, default the event label
HTTP_ROW_ID_RE = re.compile(r"^[a-z0-9-]{1,32}$")
HTTP_DLV_TERMINAL = {"processed", "terminated", "exhausted", "expired"}
HTTP_ACK_OUTCOMES = {"processed": "processed", "nak": "entitled", "term": "terminated"}
HTTP_MAX_EVENTS = 100
HTTP_MAX_QUERY_LIMIT = 1000
HTTP_TOKEN_NAME_RE = re.compile(r"^\{\{token:([a-z0-9-]{1,32})\}\}$")
HTTP_CURSOR_NAME_RE = re.compile(r"^\{\{cursor:([a-z0-9-]{1,32})\}\}$")
HTTP_FILTER_RANGES = {"recv_seq_from", "recv_seq_to", "broker_time_from", "broker_time_to"}
HTTP_FILTER_EXACT = {"origin_domain", "routing_scope", "type", "actor_kind", "actor_id", "host_id",
                     "stream_id", "subject", "external_type", "producer_label", "model",
                     "correlation_id", "causation_id", "parent_id", "conversation_id"}
HTTP_ENTRY_BOTH = {"detail", "event_id", "stream_id", "stream_epoch", "producer_seq", "core_digest",
                   "origin_seq", "broker_time", "origin_domain", "recv_seq", "actor_id", "host_id"}
HTTP_ENTRY_ENVELOPE = {"actor_kind", "producer_time", "type", "priority", "content_type", "subject",
                       "routing_scope", "routing_target", "producer_label", "model", "external_type",
                       "correlation_id", "causation_id", "parent_id", "conversation_id", "attachments"}
_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def ulid_time_ms(value: str) -> int:
    """The 48-bit millisecond timestamp of a well-formed ULID."""
    ms = 0
    for ch in value[:10]:
        ms = ms * 32 + _CROCKFORD.index(ch)
    return ms


def _http_ms(value):
    """Milliseconds since the epoch of an RFC 3339 time, or None."""
    parsed = parse_rfc3339(value)
    if parsed is None:
        return None
    seconds, fraction = parsed[0], parsed[1]
    return seconds * 1000 + int((fraction + "000")[:3])


def _http_time(ms: int) -> str:
    stamp = datetime.datetime.fromtimestamp(ms // 1000, tz=datetime.timezone.utc)
    return stamp.strftime("%Y-%m-%dT%H:%M:%S") + f".{ms % 1000:03d}Z"


class _Tok:
    """A delivery token in a computed body: the (row, attempt) it belongs to."""

    def __init__(self, label, attempt):
        self.key = (label, attempt)


class _Cur:
    """A query cursor in a computed body: (start position, filter)."""

    def __init__(self, position, filt):
        self.key = (position, json.dumps(filt, sort_keys=True))


def _http_dlv_state(data: dict, state: dict, envelopes: dict, errs: list) -> None:
    """Add the delivery and query state of an `http-exchange` fixture."""
    broker = data["broker"]
    rows, projection = data.get("deliveries"), data.get("projection")
    config = broker.get("delivery")
    state.update(rows={}, records={}, tok_names={}, tok_keys={}, cur_names={}, now=None,
                 config=None, floor=broker.get("history_floor_recv_seq", 1), projection=[])
    if not _pos_int(state["floor"], 1):
        errs.append("broker.history_floor_recv_seq is an integer >= 1")
    if config is not None:
        if not (isinstance(config, dict) and HTTP_DLV_CONFIG_KEYS <= set(config)
                and set(config) <= HTTP_DLV_CONFIG_KEYS | HTTP_DLV_CONFIG_OPTIONAL
                and _http_ms(config.get("now")) is not None
                and all(_pos_int(config[k], 1) for k in HTTP_DLV_CONFIG_KEYS - {"now"})
                and config["fetch_retry_horizon_seconds"] <= config["replay_horizon_seconds"]):
            errs.append(f"broker.delivery is {{{', '.join(sorted(HTTP_DLV_CONFIG_KEYS))}}}: an RFC 3339 "
                        "`now` and positive integers, with fetch_retry_horizon_seconds <= "
                        "replay_horizon_seconds (REFERENCE.md §7.3)")
        elif "fetch_cutoff" in config and (parse_rfc3339(config["fetch_cutoff"]) is None
                                           or parse_rfc3339(config["fetch_cutoff"])[2] > 3):
            # Not compared with `now`: the clock can have gone back after the last advance.
            errs.append("broker.delivery.fetch_cutoff is an RFC 3339 time with at most three fraction "
                        "digits (HTTP-BINDING.md §8.2)")
        else:
            state["config"], state["now"] = config, _http_ms(config["now"])
    if rows is not None:
        if not isinstance(rows, list):
            errs.append("deliveries is a list of delivery rows")
            rows = []
        if rows and state["config"] is None:
            errs.append("a fixture with deliveries states broker.delivery")
        seen_seq, seen_keys = {}, set()
        for i, row in enumerate(rows):
            env = envelopes.get(row["event"]) if isinstance(row, dict) \
                and isinstance(row.get("event"), str) and isinstance(envelopes, dict) else None
            if not (isinstance(row, dict) and HTTP_DLV_ROW_KEYS <= set(row)
                    and set(row) <= HTTP_DLV_ROW_KEYS | HTTP_DLV_ROW_OPTIONAL
                    and isinstance(env, dict) and is_ulid(env.get("event_id"))):
                errs.append(f"deliveries[{i}] is {{event (a declared envelope), recipient, recv_seq, "
                            "state?, attempt?}")
                continue
            rec = row["recipient"]
            if not (isinstance(rec, dict) and is_ulid(rec.get("principal")) and set(rec) <= {"principal", "host_id"}
                    and ("host_id" not in rec or is_ulid(rec["host_id"]))):
                errs.append(f"deliveries[{i}].recipient is {{principal (ULID), host_id? (ULID)}}")
                continue
            if delivery_keyed_by_host(env.get("routing")) != ("host_id" in rec):
                errs.append(f"deliveries[{i}].recipient.host_id is present exactly when the row is "
                            "host-keyed (PROTOCOL.md §6.1, §6.2)")
            st, att = row.get("state", "entitled"), row.get("attempt", 0)
            if st not in HTTP_DLV_TERMINAL | {"entitled"} or not _pos_int(att):
                errs.append(f"deliveries[{i}]: state is entitled or terminal, attempt an integer >= 0")
                continue
            # One accepted event has ONE recv_seq, shared by all its recipients' rows
            # (PROTOCOL.md §6.2: per-recipient state of one event); two events never share one.
            rid = row.get("id", row["event"])
            key = (row["event"], rec["principal"], rec.get("host_id"))
            if not _pos_int(row["recv_seq"], 1) or seen_seq.get(row["recv_seq"], row["event"]) != row["event"] \
                    or any(r["event"] == row["event"] and r["recv_seq"] != row["recv_seq"]
                           for r in state["rows"].values()):
                errs.append(f"deliveries[{i}].recv_seq is an integer >= 1, one per event and shared by "
                            "that event's rows")
                continue
            if not (isinstance(rid, str) and HTTP_ROW_ID_RE.match(rid)) or rid in state["rows"] \
                    or key in seen_keys:
                errs.append(f"deliveries[{i}]: one row per (event, recipient), each with a distinct id "
                            "(default: the event label)")
                continue
            seen_seq[row["recv_seq"]] = row["event"]
            seen_keys.add(key)
            state["rows"][rid] = {"event": row["event"], "event_id": env["event_id"], "recipient": rec,
                                  "recv_seq": row["recv_seq"], "state": st, "attempt": att,
                                  "endpoint": None, "deadline": None}
    if projection is not None:
        if not isinstance(projection, list):
            errs.append("projection is a list of entries")
            projection = []
        seen = set()
        for i, entry in enumerate(projection):
            problem = _http_entry_problem(entry, state["domain"])
            if problem:
                errs.append(f"projection[{i}]: {problem} (HTTP-BINDING.md §8.5)")
                continue
            if entry["recv_seq"] in seen:
                errs.append(f"projection[{i}].recv_seq is distinct")
                continue
            seen.add(entry["recv_seq"])
            state["projection"].append(entry)


HTTP_ENTRY_REQUIRED = {"detail", "event_id", "stream_id", "stream_epoch", "producer_seq", "core_digest",
                       "origin_seq", "broker_time", "origin_domain", "recv_seq"}
HTTP_ENTRY_ENVELOPE_REQUIRED = {"actor_kind", "actor_id", "host_id", "producer_time", "type", "routing_scope"}
HTTP_ENTRY_STRINGS = {"type", "content_type", "subject", "producer_label", "model", "external_type",
                      "correlation_id", "causation_id", "parent_id", "conversation_id"}
HTTP_DIGEST_ALG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
HTTP_B64URL_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _http_attachment_digest_ok(dig) -> bool:
    """The attachment digest of PROTOCOL.md §11.2, carried unchanged: the closed
    object {alg, value} with an unpadded base64url value; a `sha-256` value is
    the 43 characters of 32 bytes."""
    if not (isinstance(dig, dict) and set(dig) == {"alg", "value"} and isinstance(dig["alg"], str)
            and HTTP_DIGEST_ALG_RE.match(dig["alg"]) and isinstance(dig["value"], str)
            and HTTP_B64URL_RE.match(dig["value"])):
        return False
    return dig["alg"] != "sha-256" or len(dig["value"]) == 43


def _http_entry_problem(entry, domain):
    """The first shape problem of a projection entry, or None. The entry is the
    response oracle of a query, so every member is checked before it is used."""
    if not isinstance(entry, dict):
        return "an entry is an object"
    detail = entry.get("detail")
    if detail not in ("envelope", "body-less"):
        return "detail is `envelope` or `body-less`"
    missing = HTTP_ENTRY_REQUIRED - set(entry)
    if detail == "envelope":
        missing |= HTTP_ENTRY_ENVELOPE_REQUIRED - set(entry)
    if missing:
        return f"missing {sorted(missing)}"
    allowed = HTTP_ENTRY_BOTH | (HTTP_ENTRY_ENVELOPE if detail == "envelope" else set())
    if set(entry) - allowed:
        return f"carries {sorted(set(entry) - allowed)}, which its field set does not hold (no payload, ever)"
    if not all(is_ulid(entry.get(k)) for k in ("event_id", "stream_id")) \
            or not all(_pos_int(entry.get(k), 1) for k in ("stream_epoch", "producer_seq", "origin_seq",
                                                           "recv_seq")) \
            or not (isinstance(entry["core_digest"], str) and CORE_DIGEST_RE.match(entry["core_digest"])) \
            or _http_ms(entry["broker_time"]) is None or not nonempty_str(entry["origin_domain"]):
        return "identity and order members have their types (ULIDs, integers >= 1, a sha256 digest, " \
               "an RFC 3339 broker_time, a domain)"
    for k in ("actor_id", "host_id"):
        if k in entry and not is_ulid(entry[k]):
            return f"{k} is a ULID"
    if detail == "body-less":
        local = entry["origin_domain"] == domain
        named = {k for k in ("actor_id", "host_id") if k in entry}
        if named != ({"actor_id", "host_id"} if local else set()):
            return "a body-less entry names both actor_id and host_id for a local event and neither " \
                   "for a sourced one (PROTOCOL.md §13.2)"
        return None
    if entry["actor_kind"] not in ACTOR_KINDS or _http_ms(entry["producer_time"]) is None \
            or entry["routing_scope"] not in ("direct", "group", "host", "domain", "federated"):
        return "actor_kind, producer_time and routing_scope have their types"
    if any(k in entry and not isinstance(entry[k], str) for k in HTTP_ENTRY_STRINGS):
        return "the string metadata members are strings"
    if "priority" in entry and not _pos_int(entry["priority"]):
        return "priority is an integer >= 0"
    target = entry.get("routing_target")
    if "routing_target" in entry and not (isinstance(target, dict) and set(target) == {"kind", "id"}
                                          and target["kind"] in ("actor", "stream", "group")
                                          and nonempty_str(target["id"])):
        return "routing_target is the closed object {kind, id}"
    atts = entry.get("attachments")
    if "attachments" in entry and not (isinstance(atts, list) and all(
            isinstance(a, dict) and set(a) == {"digest", "byte_length", "media_type"}
            and _http_attachment_digest_ok(a["digest"])
            and _pos_int(a["byte_length"]) and nonempty_str(a["media_type"]) for a in atts)):
        return "attachments lists closed {digest: {alg, value}, byte_length, media_type} objects " \
               "(PROTOCOL.md §11.2)"
    return None


def _http_keys_match(recipient: dict, cred: dict) -> bool:
    """Whether a delivery row is one of the endpoint's recipient keys (§8.1)."""
    if recipient["principal"] != cred["actor_id"]:
        return False
    return "host_id" not in recipient or recipient["host_id"] == cred["host_id"]


def _http_endpoint(cred: dict) -> tuple:
    return (cred["actor_id"], cred["host_id"], cred["credential_id"])


def _http_sweep(state: dict) -> None:
    """The broker's own transitions at `now` (§8.2): a passed deadline ends an
    attempt; at the attempt ceiling the row is exhausted."""
    if state["config"] is None:
        return
    ceiling = state["config"]["max_deliver"]
    for row in state["rows"].values():
        if row["state"] == "delivered" and state["now"] >= row["deadline"]:
            row.update(state="entitled", endpoint=None, deadline=None)
        if row["state"] == "entitled" and row["attempt"] >= ceiling:
            row["state"] = "exhausted"


def _http_ok(body, effect=None):
    return _HttpOutcome(200, body, {"content-type": "application/json", "cache-control": "no-store"},
                        effect)


def _http_delivery_item(state, envelopes, label, attempt, held: bool) -> dict:
    row = state["rows"][label]
    item = {"event": copy.deepcopy(envelopes[row["event"]]), "recv_seq": row["recv_seq"],
            "attempt": attempt}
    if held:
        item["delivery_token"] = _Tok(label, attempt)
        item["ack_deadline"] = _http_time(row["deadline"])
    return item


def _http_fetch(state, cred, body, envelopes):
    cfg = state["config"]
    fid = body.get("fetch_id")
    max_events = body.get("max_events", HTTP_MAX_EVENTS)
    wait = body.get("wait_seconds", 0)
    if not isinstance(fid, str) or not (_pos_int(max_events, 1) and max_events <= HTTP_MAX_EVENTS) \
            or not (_pos_int(wait) and wait <= HTTP_MAX_FETCH_WAIT):
        return _http_refusal(400, "request_invalid")
    now, endpoint = state["now"], _http_endpoint(cred)
    # 1. The expired identifier: refused on sight, never looked up.
    oldest = now - cfg["replay_horizon_seconds"] * 1000
    if "fetch_cutoff" in cfg:
        oldest = max(oldest, _http_ms(cfg["fetch_cutoff"]))
    if not is_ulid(fid) or ulid_time_ms(fid) < oldest \
            or ulid_time_ms(fid) > now + cfg["max_clock_skew_seconds"] * 1000:
        return _http_refusal(410, "fetch_expired")
    # 2. The used identifier: answered from its record.
    record = state["records"].get(fid)
    if record is not None:
        if record["endpoint"] != endpoint:
            return _http_refusal(403, "fetch_endpoint_mismatch")
        if now >= record["first_used"] + cfg["fetch_retry_horizon_seconds"] * 1000:
            return _http_refusal(410, "fetch_expired")
        items = []
        for label, attempt in record["items"]:
            row = state["rows"][label]
            held = (row["state"] == "delivered" and row["endpoint"] == endpoint
                    and row["attempt"] == attempt)
            items.append(_http_delivery_item(state, envelopes, label, attempt, held))
        return _http_ok({"fetch_id": fid, "replayed": True, "deliveries": items})
    # 3. The fresh identifier: held rows first, then eligible rows.
    if state["transient"] is not None:
        return _http_refusal(503, state["transient"], extra_headers={"retry-after": "*"})
    rows = state["rows"]
    held = sorted((lbl for lbl, r in rows.items()
                   if r["state"] == "delivered" and r["endpoint"] == endpoint),
                  key=lambda lbl: rows[lbl]["recv_seq"])
    eligible = sorted((lbl for lbl, r in rows.items()
                       if r["state"] == "entitled" and r["attempt"] < cfg["max_deliver"]
                       and _http_keys_match(r["recipient"], cred)),
                      key=lambda lbl: rows[lbl]["recv_seq"])
    taken = (held + eligible)[:max_events]
    new_rows = copy.deepcopy(rows)
    for label in taken:
        if label in eligible:
            new_rows[label].update(state="delivered", attempt=new_rows[label]["attempt"] + 1,
                                   endpoint=endpoint, deadline=now + cfg["ack_wait_seconds"] * 1000)
    view = dict(state, rows=new_rows)
    items = [_http_delivery_item(view, envelopes, lbl, new_rows[lbl]["attempt"], True) for lbl in taken]
    rec = {"endpoint": endpoint, "first_used": now,
           "items": [(lbl, new_rows[lbl]["attempt"]) for lbl in taken]}

    def effect(st):
        st["rows"] = new_rows
        st["records"][fid] = rec
    return _http_ok({"fetch_id": fid, "replayed": False, "deliveries": items}, effect)


def _http_ack(state, cred, body):
    eid, token, outcome = body.get("event_id"), body.get("delivery_token"), body.get("outcome")
    if not is_ulid(eid) or not (isinstance(token, str) and 0 < len(token) <= 256) \
            or not _in(outcome, HTTP_ACK_OUTCOMES):
        return _http_refusal(400, "request_invalid")
    match = HTTP_TOKEN_NAME_RE.match(token)
    resolved = state["tok_keys"].get(match.group(1)) if match else None
    label = next((lbl for lbl, r in state["rows"].items()
                  if r["event_id"] == eid and _http_keys_match(r["recipient"], cred)), None)
    if label is None:
        return _http_refusal(409, "stale_delivery")
    row = state["rows"][label]
    if row["state"] in HTTP_DLV_TERMINAL:
        return _http_ok({"result": "ack_replayed", "event_id": eid, "state": row["state"],
                         "replayed": True})
    if not (row["state"] == "delivered" and row["endpoint"] == _http_endpoint(cred)
            and resolved == (label, row["attempt"])):
        return _http_refusal(409, "stale_delivery")
    if state["transient"] is not None:
        return _http_refusal(503, state["transient"], extra_headers={"retry-after": "*"})
    new_state = HTTP_ACK_OUTCOMES[outcome]

    def effect(st, lbl=label, ns=new_state):
        st["rows"][lbl].update(state=ns, endpoint=None, deadline=None)
    return _http_ok({"result": "advanced", "event_id": eid, "state": new_state, "replayed": False},
                    effect)


def _http_filter_problem(filt) -> bool:
    if not isinstance(filt, dict) or set(filt) - HTTP_FILTER_RANGES - HTTP_FILTER_EXACT:
        return True
    for key, value in filt.items():
        if key.startswith("recv_seq_"):
            if not _pos_int(value, 1):
                return True
        elif key.startswith("broker_time_"):
            if _http_ms(value) is None:
                return True
        elif not isinstance(value, str):
            return True
    return False


def _http_entry_matches(entry: dict, filt: dict) -> bool:
    for key, value in filt.items():
        if key == "recv_seq_from" and entry["recv_seq"] < value:
            return False
        if key == "recv_seq_to" and entry["recv_seq"] > value:
            return False
        if key == "broker_time_from" and _http_ms(entry["broker_time"]) < _http_ms(value):
            return False
        if key == "broker_time_to" and _http_ms(entry["broker_time"]) >= _http_ms(value):
            return False
        if key in HTTP_FILTER_EXACT and entry.get(key) != value:
            return False
    return True


def _http_readable(state: dict, cred: dict, entry: dict) -> bool:
    if entry.get("actor_id") == cred["actor_id"]:
        return True
    return any(r["event_id"] == entry["event_id"] and _http_keys_match(r["recipient"], cred)
               for r in state["rows"].values())


def _http_query(state, cred, body):
    filt, cursor, limit = body.get("filter"), body.get("cursor"), body.get("limit", 100)
    if ("filter" in body and "cursor" in body) or not (_pos_int(limit, 1) and limit <= HTTP_MAX_QUERY_LIMIT) \
            or ("filter" in body and _http_filter_problem(filt)) \
            or ("cursor" in body and not isinstance(cursor, str)):
        return _http_refusal(400, "request_invalid")
    start = None
    if "cursor" in body:
        match = HTTP_CURSOR_NAME_RE.match(cursor)
        bound = state["cur_names"].get(match.group(1)) if match else None
        if bound is None:
            return _http_refusal(400, "request_invalid")   # a cursor the broker did not issue
        start, filt = bound[0], json.loads(bound[1])
    else:
        filt = filt or {}
        start = filt.get("recv_seq_from")
    floor = state["floor"]
    if start is not None and start < floor:
        out = _http_refusal(410, "history_expired")
        out.body["missing"] = {"from_recv_seq": start, "to_recv_seq": floor - 1}
        return out
    if state["transient"] is not None:
        return _http_refusal(503, state["transient"], extra_headers={"retry-after": "*"})
    begin = floor if start is None else start
    found = sorted((e for e in state["projection"]
                    if e["recv_seq"] >= begin and _http_readable(state, cred, e)
                    and _http_entry_matches(e, filt)), key=lambda e: e["recv_seq"])
    page = [copy.deepcopy(e) for e in found[:limit]]
    position = page[-1]["recv_seq"] + 1 if page else begin
    return _http_ok({"entries": page, "next_cursor": _Cur(position, filt), "more": len(found) > limit})


def _http_bind(computed, declared, state: dict, where: str, errs: list):
    """Replace each `_Tok` / `_Cur` of a computed body by the placeholder that
    the declared body states at the same place, after checking that the name
    is fresh or already bound to the same thing."""
    if isinstance(computed, (_Tok, _Cur)):
        tok = isinstance(computed, _Tok)
        regex, names, keys = (HTTP_TOKEN_NAME_RE, state["tok_names"], state["tok_keys"]) if tok else \
            (HTTP_CURSOR_NAME_RE, None, state["cur_names"])
        match = regex.match(declared) if isinstance(declared, str) else None
        kind = "token" if tok else "cursor"
        if match is None:
            errs.append(f"{where}: a {kind} is stated as `{{{{{kind}:<name>}}}}`, never as a value")
            return declared
        name = match.group(1)
        if tok and computed.key in names and names[computed.key] != name:
            errs.append(f"{where}: this attempt's token is {{{{token:{names[computed.key]}}}}}: a held "
                        "attempt keeps its token (HTTP-BINDING.md §8.2)")
        elif name in keys and keys[name] != computed.key:
            errs.append(f"{where}: {{{{{kind}:{name}}}}} is already bound to another "
                        f"{'attempt' if tok else 'position'}: a new attempt gets a fresh token")
        else:
            keys[name] = computed.key
            if tok:
                names[computed.key] = name
        return declared
    if isinstance(computed, dict):
        other = declared if isinstance(declared, dict) else {}
        return {k: _http_bind(v, other.get(k), state, where, errs) for k, v in computed.items()}
    if isinstance(computed, list):
        other = declared if isinstance(declared, list) else []
        return [_http_bind(v, other[i] if i < len(other) else None, state, where, errs)
                for i, v in enumerate(computed)]
    return computed


# --- Standalone events: the reader, the writer and carriage (PROTOCOL.md §4.8;
# event-schemas.md "Type names and the event-format layer" and "Standalone
# family") ------------------------------------------------------
# The `standalone` category (conformance.md §12) has six shapes. Each one is a
# statement of outcomes that the checker RECOMPUTES from the rules below; no
# outcome or signature result is taken from the fixture:
#
#   standalone-event     one event judged by a reader: both rule sets, the
#                        verification levels (a) and (b), the effective defaults,
#                        the type class, and the carriage outcome of the event
#                        wrapped in a reference carrier
#   standalone-stream    the events a reader holds: order, gaps and conflicts
#                        (level (c)) for a claim of minor 2, and the check
#                        report of minor 3 (copies, canonical events,
#                        dispositions, stream authority, `event_id` entries)
#   standalone-check     fixed bytes with a writer context: the check report of
#                        minor 3 with the writer verdicts of a check case
#   standalone-carriage  one carrier judged by a broker: the first failing row of
#                        the carrier Phase B table, the inner signature result in
#                        the carried and in the standalone form, and the
#                        carrier's own signature
#   standalone-carried   the carriers a reader holds: the `carried` entries of
#                        the inner cores, for a claim of minor 2 and of minor 3
#   standalone-retention the events a storing reader keeps and returns with the
#                        same JCS bytes, `sig` included
STANDALONE_EVENT_SHAPE = "standalone-event"
STANDALONE_STREAM_SHAPE = "standalone-stream"
STANDALONE_CARRIAGE_SHAPE = "standalone-carriage"
STANDALONE_CHECK_SHAPE = "standalone-check"
STANDALONE_CARRIED_SHAPE = "standalone-carried"
STANDALONE_RETENTION_SHAPE = "standalone-retention"
STANDALONE_SHAPES = {STANDALONE_EVENT_SHAPE, STANDALONE_STREAM_SHAPE, STANDALONE_CARRIAGE_SHAPE,
                     STANDALONE_CHECK_SHAPE, STANDALONE_CARRIED_SHAPE, STANDALONE_RETENTION_SHAPE}
FIXTURE_SHAPES = FIXTURE_SHAPES | STANDALONE_SHAPES
STANDALONE_CATEGORY = "standalone"
KEY_FORM_PREFIX = "key:"
# The verification results of level (b) (TRZ-ENV-054, TRZ-ENV-055).
SIGNATURE_RESULTS = {"valid", "invalid", "unverifiable", "unsigned"}
# The classes of a `type` (event-schemas.md TRZ-FAM-179..182, TRZ-FAM-193).
TYPE_CLASS_VALUES = {"format", "exchange-only", "application", "unknown-protocol", "retired",
                     "invalid"}
# The members whose shape §4.3 fixes and TRZ-ENV-029 keeps for a standalone event.
STANDALONE_RETENTION_CLASSES = {"default", "directive", "ack-critical", "ephemeral"}
STANDALONE_ENCODINGS = {"identity", "gzip", "zstd"}
# The reference carrier that a standalone-event fixture's carriage outcome is
# computed with: PROTOCOL.md Appendix B.2's envelope, from an enrolled service. Its own
# members are valid, so the outcome is the first failing row of the carrier
# Phase B table (TRZ-FAM-222).
REFERENCE_CARRIER = {
    "event_id": "01JB0S5D7F9G1H3J5K7M9N1P3Q", "schema": "trenza.event",
    "schema_major": 1, "schema_minor": 2, "type": CARRIER_TYPE,
    "actor": {"kind": "service", "id": "01JB0S0A2B4C6D8E0F2G4H6J8K"},
    "stream_id": "01JB0S0M3N5P7Q9R1S3T5V7W9X", "stream_epoch": 1, "producer_seq": 12,
    "producer_time": "2026-12-02T21:20:00.000Z",
    "routing": {"scope": "group", "target": {"kind": "group", "id": "ops"}},
    "content_type": CARRIER_CONTENT_TYPE,
    "context": {"host_id": "01JB0S0B1C3D5E7F9G1H3J5K7M", "service": "backup-relay"},
}


def key_form_record(actor_id):
    """The `KeyRecord` that a key-form `actor.id` names (TRZ-ENV-041), or None
    when the value is not a key-form id: `key:<alg>:<public_key>` where the
    `KeyRecord {alg, public_key}` passes the closed profile of §17.2.4. Never
    raises."""
    if not isinstance(actor_id, str) or not actor_id.startswith(KEY_FORM_PREFIX):
        return None
    parts = actor_id[len(KEY_FORM_PREFIX):].split(":")
    if len(parts) != 2 or not _in(parts[0], KP.ALGS) or not KP.is_canonical_b64u(parts[1]):
        return None
    record = {"alg": parts[0], "public_key": parts[1],
              "key_id": KP.key_id_of(parts[0], parts[1])}
    return record if not KP.key_problems(record) else None


def type_class(etype, minor=None) -> str:
    """The class of a `type`: a format or exchange-only v1 type (TRZ-FAM-193), an
    application type (TRZ-FAM-180), an unknown protocol type (TRZ-FAM-004), a
    retired type (TRZ-FAM-011), or an invalid name (a non-string, a control
    character, or a `:` outside the application type grammar). `minor` selects
    the catalog (default: the checker's minor): a type that a later minor adds
    (CATALOG_ADDED) is an unknown protocol type in the catalog of an earlier
    minor, so `key.succession` is one at minor 2 (TRZ-FAM-247, §19)."""
    if not isinstance(etype, str) or has_control(etype):
        return "invalid"
    if ":" in etype:
        return "application" if is_application_type(etype) else "invalid"
    if etype in RETIRED_TYPES:
        return "retired"
    if etype in EXCHANGE_ONLY_TYPES:
        return "exchange-only"
    if etype in FORMAT_TYPES:
        if etype in CATALOG_ADDED and _catalog_minor(minor) < CATALOG_ADDED[etype]:
            return "unknown-protocol"
        return "format"
    return "unknown-protocol"


def _catalog_minor(minor) -> int:
    """The minor whose catalog applies: an integer `minor`, else the checker's."""
    return minor if is_int(minor) else CHECKER_MINOR


# The Key family (event-schemas.md "Key family"):
# the payload schema of `key.succession`, the only well-formedness rule
# of the type (TRZ-FAM-240..243). Every other condition of PROTOCOL.md §4.8
# "Key succession" decides only whether a well-formed succession takes effect.
SUCCESSION_TYPE = "key.succession"
SUCCESSION_MEMBERS = {"from", "to", "next_key_id"}


def is_content_key_id(value) -> bool:
    """The grammar of a content-derived `key_id` (§17.2.4): unpadded canonical
    base64url of a 32-byte SHA-256 digest."""
    raw = KP.b64u_decode(value) if isinstance(value, str) else None
    return raw is not None and len(raw) == 32


def key_succession_problems(event: dict) -> list[tuple[str, str]]:
    """The payload schema of `key.succession` as ``(requirement, message)``:
    a closed object `{from, to?, next_key_id?}` with at least one of `to` and
    `next_key_id` (TRZ-FAM-240); `from` and `to` key-form ids and `next_key_id`
    a content-derived `key_id` (TRZ-FAM-241); `content_type` application/json
    (TRZ-FAM-242). Never raises."""
    found: list[tuple[str, str]] = []
    ctype = event.get("content_type", CARRIER_CONTENT_TYPE)
    if ctype != CARRIER_CONTENT_TYPE:
        found.append(("TRZ-FAM-242", f"a key.succession has content_type "
                                     f"{CARRIER_CONTENT_TYPE!r}, got {ctype!r}"))
    payload = event.get("payload")
    if not isinstance(payload, dict):
        found.append(("TRZ-FAM-240", "a key.succession payload is a JSON object "
                                     "{from, to?, next_key_id?}"))
        return found
    extra = sorted(k for k in payload if k not in SUCCESSION_MEMBERS)
    if extra:
        found.append(("TRZ-FAM-240", f"a key.succession payload is closed; unknown members "
                                     f"{extra}"))
    if "from" not in payload:
        found.append(("TRZ-FAM-240", "a key.succession payload requires payload member 'from'"))
    if "to" not in payload and "next_key_id" not in payload:
        found.append(("TRZ-FAM-240", "a key.succession payload has at least one of 'to' and "
                                     "'next_key_id'"))
    for member in ("from", "to"):
        if member in payload and key_form_record(payload[member]) is None:
            found.append(("TRZ-FAM-241", f"key.succession payload {member}={payload[member]!r} "
                                         "is not a key-form id (TRZ-ENV-041)"))
    if "next_key_id" in payload and not is_content_key_id(payload["next_key_id"]):
        found.append(("TRZ-FAM-241", f"key.succession payload next_key_id="
                                     f"{payload['next_key_id']!r} is not a content-derived "
                                     "key_id (§17.2.4)"))
    return found


def _rfc3339(value) -> bool:
    return isinstance(value, str) and bool(RFC3339_RE.fullmatch(value)) \
        and parse_rfc3339(value) is not None


# The member shapes of the format-type payload rows (event-schemas.md,
# TRZ-FAM-034..082): "string", "token" (a non-empty string), "strings" (an array
# of strings), "object" and "ulid". `progress.fraction` is checked on its own.
FORMAT_PAYLOAD_SHAPES = {
    "reaction": {"reaction": "token"},
    "status": {"text": "string"},
    "summary": {"text": "string"},
    "progress": {"text": "string"},
    "directive": {"text": "string", "command": "string"},
    "question": {"text": "string", "options": "strings"},
    "answer": {"text": "string", "selected": "string"},
    "command": {"name": "string", "args": "object"},
    "checkpoint": {"name": "string", "value_ref": "string"},
    "handoff": {"summary": "string", "pointer": "string"},
    "tool.start": {"tool": "string", "args_ref": "string"},
    "runtime.revision": {"revision_id": "ulid", "vendor": "string", "model": "string",
                         "runtime": "string"},
}
_SHAPE_TESTS = {
    "string": lambda v: isinstance(v, str),
    "token": nonempty_str,
    "strings": lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v),
    "object": lambda v: isinstance(v, dict),
    "ulid": is_ulid,
}
# Envelope members that §4.3 types and that no other check shapes.
CORRELATION_MEMBERS = ("correlation_id", "causation_id", "parent_id", "conversation_id")


def format_payload_shape_problems(etype, payload) -> list[str]:
    """The value shapes of the members of a format-type payload, required or
    optional (event-schemas.md payload rows; TRZ-FAM-196 keeps them for a
    standalone event). Never raises."""
    shapes = FORMAT_PAYLOAD_SHAPES.get(etype) if isinstance(etype, str) else None
    if not shapes or not isinstance(payload, dict):
        return []
    return [f"type {etype!r} payload {key}={payload[key]!r} must be a {shape}"
            for key, shape in shapes.items()
            if key in payload and not _SHAPE_TESTS[shape](payload[key])]


def envelope_member_shape_problems(event: dict) -> list[str]:
    """§4.3: the correlation members are strings and `ext` is an object (any
    member names, TRZ-FAM-192)."""
    problems = [f"{k}={event[k]!r} must be a string" for k in CORRELATION_MEMBERS
                if k in event and not isinstance(event[k], str)]
    if "ext" in event and not isinstance(event["ext"], dict):
        problems.append(f"ext={event['ext']!r} must be an object")
    return problems


def _format_type_problems(event: dict, etype: str) -> list[str]:
    """The payload schema and required correlation members of a format type
    (TRZ-FAM-196): the catalog rows apply unchanged, including the body that
    every format type requires (no format type defines an empty body)."""
    problems: list[str] = []
    spec = TYPE_REQUIRED[etype]
    if "payload" not in event and "attachment" not in event:
        problems.append(f"type {etype!r} requires a body")
    for key in spec.get("envelope_keys", []):
        if key not in event:
            problems.append(f"type {etype!r} requires envelope member {key!r}")
    payload = event.get("payload")
    for key in spec.get("payload_keys", []):
        if not (isinstance(payload, dict) and key in payload):
            problems.append(f"type {etype!r} requires payload member {key!r}")
    one_of = spec.get("payload_one_of")
    if one_of and not (isinstance(payload, dict) and any(k in payload for k in one_of)):
        problems.append(f"type {etype!r} requires one of payload members {one_of}")
    for key, allowed in spec.get("enums", {}).items():
        if isinstance(payload, dict) and key in payload and not _in(payload[key], allowed):
            problems.append(f"type {etype!r} payload {key}={payload[key]!r} is not in {sorted(allowed)}")
    problems.extend(format_payload_shape_problems(etype, payload))
    if etype == "progress" and isinstance(payload, dict) and "fraction" in payload:
        fraction = payload["fraction"]
        if isinstance(fraction, bool) or not isinstance(fraction, (int, float)) \
                or not 0 <= fraction <= 1:
            problems.append("progress.fraction must be a number in [0,1]")
    return problems


def _standalone_context_problems(event: dict) -> list[str]:
    """TRZ-ENV-028: `context` needs `actor.kind`, keeps the closed member set of
    that kind (every member optional), and never carries a bridge-only member."""
    ctx = event["context"]
    if not isinstance(ctx, dict):
        return [f"context={ctx!r} must be an object"]
    kind = actor_kind(event)
    if kind is None:
        return ["context requires actor.kind: the member set of context is the kind's table"]
    schema = CONTEXT_SCHEMA[kind]
    allowed = set(schema["required"]) | set(schema["optional"])
    problems = [f"context.{k} is a bridge-only member, absent from a standalone event"
                for k in sorted(set(ctx) & BRIDGE_CONTEXT_FIELDS)]
    problems += [f"context.{k} is not a member of the {kind} context table"
                 for k in sorted(set(ctx) - allowed - BRIDGE_CONTEXT_FIELDS)]
    for k, value in ctx.items():
        if k in CONTEXT_ULID_FIELDS:
            if not is_ulid(value):
                problems.append(f"context.{k}={value!r} must be a ULID")
        elif not isinstance(value, str):
            problems.append(f"context.{k}={value!r} must be a string")
        elif k in schema["required"] and not nonempty_str(value):
            # Optional here, but a present label keeps its catalog value rule.
            problems.append(f"context.{k} must be a non-empty string")
    return problems


def standalone_rule_problems(event, minor=None) -> list[tuple[str, str]]:
    """The standalone rules (PROTOCOL.md §4.8, `TRZ-ENV-032`): every problem as
    ``(requirement identifier, message)``. An empty list means the event passes
    them, so a standalone writer may write it and a carrier may carry it. The
    exchange-layer rules that §4.8 replaces or marks exchange-only
    (`TRZ-ENV-021`) are not applied. `minor` selects the catalog (default: the
    checker's minor 3): at minor 2 `key.succession` is an unknown protocol type
    and its payload schema does not apply (TRZ-FAM-247). Never raises on
    malformed input."""
    if not isinstance(event, dict):
        return [("TRZ-ENV-022", f"an event is a JSON object, got {type(event).__name__}")]
    found: list[tuple[str, str]] = []

    def add(rid: str, messages) -> None:
        found.extend((rid, m) for m in messages)

    add("TRZ-FAM-017", json_domain_problems(event))
    add("TRZ-FAM-011", [f"retired member {k!r}" for k in sorted(RETIRED_FIELDS) if k in event])
    # The five members (TRZ-ENV-022).
    if event.get("schema") != "trenza.event":
        add("TRZ-ENV-022", [f"schema={event.get('schema')!r} must be 'trenza.event'"])
    major = event.get("schema_major")
    if not (is_int(major) and major >= 1):
        add("TRZ-ENV-022", [f"schema_major={major!r} must be an integer >= 1"])
    elif major > 1:
        add("TRZ-FAM-015", [f"schema_major={major} is higher than this v1 reader implements"])
    if not is_ulid(event.get("event_id")):
        add("TRZ-ENV-022", [f"event_id={event.get('event_id')!r} must be a ULID"])
    if "type" not in event:
        add("TRZ-ENV-022", ["type is required"])
    actor = event.get("actor")
    if not isinstance(actor, dict) or "id" not in actor:
        add("TRZ-ENV-022", ["actor with its member id is required"])
    else:
        aid = actor["id"]
        record = key_form_record(aid)
        if not is_ulid(aid) and record is None:
            add("TRZ-ENV-041", [f"actor.id={aid!r} is neither a ULID nor a key-form id "
                                "key:<alg>:<public_key> with a valid KeyRecord"])
        if "kind" in actor and not _in(actor["kind"], ACTOR_KINDS):
            add("TRZ-ENV-023", [f"actor.kind={actor['kind']!r} is not one of the four kinds"])
        sig = event.get("sig")
        if record is not None and isinstance(sig, dict):
            if sig.get("alg") != record["alg"]:
                add("TRZ-ENV-042", [f"sig.alg={sig.get('alg')!r} does not equal the alg "
                                    f"{record['alg']!r} of the key-form actor.id"])
            if sig.get("key_id") != record["key_id"]:
                add("TRZ-ENV-042", [f"sig.key_id={sig.get('key_id')!r} is not the key_id "
                                    f"{record['key_id']!r} of the key-form actor.id"])
    # The position: a pair, and an epoch only with the pair (TRZ-ENV-024/025).
    has_stream, has_seq = "stream_id" in event, "producer_seq" in event
    if has_stream != has_seq:
        add("TRZ-ENV-024", ["stream_id and producer_seq come as a pair: both or neither"])
    if has_stream and not is_ulid(event["stream_id"]):
        add("TRZ-FAM-006", [f"stream_id={event['stream_id']!r} must be a ULID"])
    if has_seq and not (is_int(event["producer_seq"]) and event["producer_seq"] >= 1):
        add("TRZ-ENV-024", [f"producer_seq={event['producer_seq']!r} must be an integer >= 1"])
    if "stream_epoch" in event:
        if not (has_stream and has_seq):
            add("TRZ-ENV-025", ["stream_epoch is allowed only with stream_id and producer_seq"])
        if not (is_int(event["stream_epoch"]) and event["stream_epoch"] >= 1):
            add("TRZ-ENV-025", [f"stream_epoch={event['stream_epoch']!r} must be an integer >= 1"])
    # Members that §4.3 shapes and that stay optional (TRZ-ENV-021, TRZ-ENV-029).
    if "schema_minor" in event and not (is_int(event["schema_minor"]) and event["schema_minor"] >= 0):
        add("TRZ-ENV-021", [f"schema_minor={event['schema_minor']!r} must be an integer >= 0"])
    if "producer_time" in event and not _rfc3339(event["producer_time"]):
        add("TRZ-ENV-021", [f"producer_time={event['producer_time']!r} is not an RFC 3339 UTC time"])
    if "expiry" in event and not _rfc3339(event["expiry"]):
        add("TRZ-ENV-029", [f"expiry={event['expiry']!r} is not an RFC 3339 UTC time"])
    if "subject" in event and not nonempty_str(event["subject"]):
        add("TRZ-ENV-029", [f"subject={event['subject']!r} must be a non-empty string"])
    if "priority" in event and not (is_int(event["priority"]) and 0 <= event["priority"] <= 9):
        add("TRZ-ENV-029", [f"priority={event['priority']!r} must be an integer 0..9"])
    if "content_encoding" in event and not _in(event["content_encoding"], STANDALONE_ENCODINGS):
        add("TRZ-ENV-029", [f"content_encoding={event['content_encoding']!r} is not a valid encoding"])
    if "retention_class" in event and not _in(event["retention_class"], STANDALONE_RETENTION_CLASSES):
        add("TRZ-ENV-029", [f"retention_class={event['retention_class']!r} is not a valid class"])
    add("TRZ-ENV-029", envelope_member_shape_problems(event))
    obo: list[str] = []
    validate_on_behalf_of(event, obo)
    add("TRZ-ENV-029", obo)
    if "routing" in event:
        routing: list[str] = []
        validate_routing(event, routing)
        add("TRZ-ENV-026", routing)
    if "context" in event:
        add("TRZ-ENV-028", _standalone_context_problems(event))
    # The body (TRZ-ENV-030) and its coherence with content_type (TRZ-ENV-027).
    if "payload" in event and "attachment" in event:
        add("TRZ-ENV-030", ["a standalone event carries at most one of payload and attachment"])
    attachment = event.get("attachment")
    if "attachment" in event:
        digest = attachment.get("digest") if isinstance(attachment, dict) else None
        if not (isinstance(digest, dict) and digest.get("alg") and digest.get("value")
                and is_int(attachment.get("byte_length"))
                and isinstance(attachment.get("media_type"), str)):
            add("TRZ-ENV-030", ["attachment must have digest{alg,value}, an integer byte_length "
                                "and a media_type"])
    ctype = event.get("content_type", CARRIER_CONTENT_TYPE)
    if "content_type" in event and not (nonempty_str(ctype) and is_media_type(ctype)):
        add("TRZ-FAM-015", [f"content_type={ctype!r} is not in the media-type grammar"])
    elif "payload" in event:
        cls, payload = media_class(ctype), event["payload"]
        if cls == "text" and not isinstance(payload, str):
            add("TRZ-ENV-027", [f"content_type {ctype!r} requires a string payload"])
        elif cls == "binary" and not is_canonical_b64url(payload):
            add("TRZ-ENV-027", [f"content_type {ctype!r} requires a canonical base64url payload"])
    # Annotations (TRZ-ENV-031) and the signature container (TRZ-ENV-037).
    annotated = sorted(k for k in event if k in PRODUCER_CORE_EXCLUDE)
    if annotated:
        add("TRZ-ENV-031", [f"a standalone event carries no broker or receiver annotation, "
                            f"found {annotated}"])
    if "sig" in event:
        add("TRZ-ENV-037", closed_signature_problems(event["sig"], "sig"))
    # The type (TRZ-FAM-018, TRZ-FAM-179..196, TRZ-ENV-023).
    etype = event.get("type")
    if "subject" in event and has_control(event["subject"]):
        add("TRZ-FAM-018", ["subject carries a control character"])
    cls = type_class(etype, minor) if "type" in event else None
    if cls == "invalid":
        if not isinstance(etype, str):
            add("TRZ-ENV-022", [f"type={etype!r} must be a string"])
        else:
            # Each requirement is evaluated on its own (conformance.md, "The
            # result report"): a control character, the grammar and the length
            # bound of an application type are reported together.
            if has_control(etype):
                add("TRZ-FAM-018", ["type carries a control character"])
        if isinstance(etype, str) and ":" in etype:
            if APPLICATION_TYPE_RE.fullmatch(etype) is None:
                add("TRZ-FAM-181", [f"type {etype!r} contains ':' and does not match the "
                                    "application type grammar (application_type_invalid)"])
            labels = etype.split(":", 1)[0].split(".")
            if len(etype) > APP_TYPE_MAX or any(len(label) > APP_LABEL_MAX for label in labels):
                add("TRZ-FAM-182", [f"application type {etype!r} exceeds the length bound "
                                    "(application_type_invalid)"])
    elif cls == "retired":
        add("TRZ-FAM-011", [f"type {etype!r} is a retired type"])
    elif cls == "exchange-only":
        add("TRZ-FAM-194", [f"type {etype!r} is exchange-only (exchange_only_type)"])
    elif cls == "format":
        add("TRZ-FAM-196", _format_type_problems(event, etype))
        if etype == SUCCESSION_TYPE:
            found.extend(key_succession_problems(event))
        kind = actor_kind(event)
        allowed = TYPE_KINDS.get(etype, ACTOR_KINDS)
        if kind is not None and kind not in allowed:
            add("TRZ-ENV-023", [f"type {etype!r} is not allowed for the claimed actor.kind={kind!r}"])
    return found


def closed_signature_problems(container, where: str) -> list[str]:
    """The closed signature container and its wire-value profile (§4.3, §17.2.4,
    `TRZ-ENV-037`), judged without any key: exactly `{alg, key_id, value}`, a v1
    `alg`, a content-derived `key_id`, and a `value` in the algorithm's fixed
    64-byte form with in-range scalars (low-S for `es256`). A well-formed value
    that does not verify is a level (b) result, never a level (a) one."""
    problems = sig_container_problems(container, where)
    if problems:
        return problems
    if container.keys() != KP.SIG_CONTAINER_KEYS:
        return [f"{where} is the closed container {sorted(KP.SIG_CONTAINER_KEYS)}, got "
                f"{sorted(container)}"]
    if not _in(container["alg"], KP.ALGS):
        return [f"{where}.alg={container['alg']!r} is not one of {sorted(KP.ALGS)}"]
    return [f"{where}.value: {message} ({code})"
            for code, message in KP.signature_value_problems(container["alg"],
                                                             container["value"])]


def full_event_rule_problems(event) -> list[str]:
    """The full-event rules (PROTOCOL.md §4.8): §4.3 and every rule of the
    catalog that a reader can evaluate from the event alone. No check of
    `validate_event` needs broker state, so it is that function, plus the
    closed signature profile of a present `sig` (`TRZ-ENV-037`), which needs no
    key either. Never raises."""
    if not isinstance(event, dict):
        return [f"an event is a JSON object, got {type(event).__name__}"]
    problems = validate_event(event)
    if "sig" in event and not sig_container_problems(event["sig"], "sig"):
        problems += closed_signature_problems(event["sig"], "sig")
    return problems


def _jcs_or_none(value):
    """JCS bytes of a JSON value, or None when it has no canonical form."""
    try:
        return jcs(value)
    except (TypeError, ValueError, UnicodeError, OverflowError, RecursionError):
        return None


def _signed_core_bytes(event):
    """JCS of the producer-signed core (§4.7): the event without `sig` and
    without annotations. None when the value is not an object or has no
    canonical form. Never raises."""
    if not isinstance(event, dict):
        return None
    return _jcs_or_none({k: v for k, v in event.items()
                         if k != "sig" and k not in PRODUCER_CORE_EXCLUDE})


def _event_bytes(event):
    """JCS of the complete event, annotations and `sig` included: the verbatim
    form a `standalone_form` reference names. None for a non-object."""
    return _jcs_or_none(event) if isinstance(event, dict) else None


def signature_result(event, pinned_keys=None) -> str:
    """Level (b) of TRZ-ENV-054 for an event: `unsigned` without `sig`; for a
    key-form actor.id, the embedded key decides `valid` or `invalid`; for a ULID
    actor.id, a key the reader holds for it decides, and with no key the result
    is `unverifiable` (TRZ-FAM-231). Never raises."""
    if not isinstance(event, dict) or "sig" not in event:
        return "unsigned"
    actor = event.get("actor")
    aid = actor.get("id") if isinstance(actor, dict) else None
    record = key_form_record(aid)
    if record is None:
        held = pinned_keys.get(aid) if isinstance(pinned_keys, dict) and isinstance(aid, str) else None
        if held is None:
            return "unverifiable"
        record = held
    message = _signed_core_bytes(event)
    if message is None:
        return "invalid"
    return "invalid" if KP.signature_problems(record, event.get("sig"), message) else "valid"


def effective_members(event: dict) -> dict:
    """What a reader assumes for an omitted member (PROTOCOL.md §4.8 table)."""
    actor = event.get("actor") if isinstance(event.get("actor"), dict) else {}
    position = None
    if "stream_id" in event and "producer_seq" in event:
        position = [event["stream_id"], event.get("stream_epoch", 1), event["producer_seq"]]
    body = "payload" if "payload" in event else "attachment" if "attachment" in event else "empty"
    return {
        "schema_minor": event.get("schema_minor", 0),
        "actor_kind": actor.get("kind"),
        "position": position,
        "content_type": event.get("content_type", CARRIER_CONTENT_TYPE),
        "priority": event.get("priority", 4),
        "body": body,
    }


def reader_outcome(event, pinned_keys=None, broker_algs=KP.ALGS, minor=None) -> dict:
    """Every result a standalone-event fixture declares, recomputed. `minor`
    selects the catalog of the standalone rules (default: the checker's)."""
    standalone = standalone_rule_problems(event, minor)
    full = full_event_rule_problems(event)
    well_formed = not standalone or not full
    read_as = "standalone" if not standalone else "full-event" if not full else None
    carrier = dict(REFERENCE_CARRIER, payload=event)
    refusal = carrier_refusal(carrier, broker_algs)
    return {
        "standalone_rules": "pass" if not standalone else "fail",
        "full_event_rules": "pass" if not full else "fail",
        "well_formed": well_formed,
        "read_as": read_as,
        "signature": signature_result(event, pinned_keys) if well_formed else None,
        "type_class": type_class(event.get("type"), minor) if isinstance(event, dict)
        else "invalid",
        "carriage": refusal[0] if refusal else "accept",
    }


def _pinned_keys(data: dict, errs: list[str]):
    """The keys a reader holds for ULID actors: `{actor_id: KeyRecord}`, each one
    in the closed profile. None when the fixture states none."""
    pinned = data.get("pinned_keys")
    if pinned is None:
        return None
    if not isinstance(pinned, dict):
        errs.append("pinned_keys must be an object {actor ULID: KeyRecord}")
        return None
    for aid, record in pinned.items():
        if not is_ulid(aid):
            errs.append(f"pinned_keys names {aid!r}, which is not a ULID actor.id")
        for code, message in KP.key_problems(record):
            errs.append(f"pinned_keys[{aid!r}] is not a usable KeyRecord: {message} ({code})")
    return pinned


def _fixture_event(data: dict, errs: list[str]):
    """`input_text` (the authored document, so a repeated member name survives)
    takes precedence over `input`."""
    if "input_text" in data:
        if not isinstance(data["input_text"], str):
            errs.append("input_text must be the event document as a JSON string")
            return None
        try:
            return loads_json_document(data["input_text"])
        except (json.JSONDecodeError, ValueError) as exc:
            errs.append(f"input_text is not a JSON document: {exc}")
            return None
    if "input" not in data:
        errs.append("a standalone-event fixture needs `input` or `input_text`")
        return None
    return data["input"]


def _same_json(left, right) -> bool:
    """Equality of two JSON values that keeps `true` apart from `1`: their
    canonical texts are compared. Never raises."""
    try:
        return jcs_text(left) == jcs_text(right)
    except (TypeError, ValueError, OverflowError):
        return False


DIAGNOSTIC_REPR_BOUND = 400


def _short(value) -> str:
    """A bounded repr for a mismatch diagnostic: a large declared or recomputed
    value never makes the report itself large."""
    text = repr(value)
    if len(text) <= DIAGNOSTIC_REPR_BOUND:
        return text
    return f"{text[:DIAGNOSTIC_REPR_BOUND]}... ({len(text)} characters)"


def _compare_outcome(declared, recomputed: dict, errs: list[str], optional=()) -> None:
    if not isinstance(declared, dict):
        errs.append("outcome must be an object")
        return
    for key, value in recomputed.items():
        if key not in declared:
            if key not in optional:
                errs.append(f"outcome.{key} is missing (recomputed {value!r})")
        elif not _same_json(declared[key], value):
            errs.append(f"outcome.{key}={_short(declared[key])}, recomputed {_short(value)}")
    for key in sorted(set(declared) - set(recomputed)):
        errs.append(f"outcome.{key} is not a recomputed result")


def validate_standalone_event(data: dict) -> list[str]:
    """A `"shape": "standalone-event"` fixture (conformance.md §12)."""
    errs: list[str] = []
    event = _fixture_event(data, errs)
    pinned = _pinned_keys(data, errs)
    if errs:
        return errs
    if isinstance(event, dict) and event.get("type") == CARRIER_TYPE:
        # Procedure `read` requires `carried` to be [] for this shape; a
        # carrier read by a reader is a `standalone-carried` fixture.
        return ["a standalone-event fixture holds no standalone.event carrier"]
    levels = ("well_formed", "read_as", "signature")
    by_minor = [{k: reader_outcome(event, pinned, minor=m)[k] for k in levels} for m in (2, 3)]
    if by_minor[0] != by_minor[1]:
        # Procedure `read` compares the same `outcome` at minors 2 and 3.
        return [f"the reader result differs between minor 2 {by_minor[0]} and minor 3 "
                f"{by_minor[1]}: a standalone-event fixture states one result for both"]
    if "input_text" not in data:
        # Without `input_text` the request sends the JCS bytes of `input`.
        errs += [f"no check request can carry the fixture: {p} (state it as input_text)"
                 for p in request_bytes_problems(event, "input")]
    if "pinned_keys" in data:
        errs += [f"no check request can carry the fixture: {p}"
                 for p in request_bytes_problems(data["pinned_keys"], "pinned_keys")]
    if errs:
        return errs
    recomputed = reader_outcome(event, pinned)
    declared = data.get("outcome")
    expected_effective = isinstance(declared, dict) and "effective" in declared
    if expected_effective and recomputed["well_formed"] and isinstance(event, dict):
        recomputed["effective"] = effective_members(event)
    elif expected_effective:
        errs.append("outcome.effective is stated for an event that is not well-formed")
    _compare_outcome(declared, recomputed, errs)
    want = "accept" if recomputed["well_formed"] else "reject"
    if data.get("expected") != want:
        errs.append(f"expected={data.get('expected')!r}, recomputed {want!r} "
                    "(level (a): the event is well-formed when either rule set passes)")
    violated = sorted({rid for rid, _ in standalone_rule_problems(event)})
    declared_violations = data.get("violates")
    if violated and declared_violations != violated:
        errs.append(f"violates={declared_violations!r}, recomputed {violated} "
                    f"({'; '.join(m for _, m in standalone_rule_problems(event))})")
    elif not violated and declared_violations is not None:
        errs.append(f"violates={declared_violations!r} but the event passes the standalone rules")
    return errs


# The most missing positions the checker lists one by one for one stream epoch
# when a fixture does not declare more. Above it the recomputed gap is stated as
# a count and inclusive ranges, which no declared `missing` list can equal.
GAP_LIST_BOUND = 10_000


def standalone_stream_outcome(events: list, missing_limit=GAP_LIST_BOUND) -> dict:
    """Level (c) of TRZ-ENV-054 over the events a reader holds (TRZ-ENV-051..058):

    - order: per stream, the event ids sorted by `(stream_epoch, producer_seq)`;
      nothing else orders events (TRZ-ENV-053), and an event without a position
      is in no order. A position with more than one signed core or event id is
      unresolved: its entry is the sorted array of those event ids, so storage
      order never picks a winner (TRZ-ENV-059);
    - gaps: per `(stream_id, stream_epoch)`, every position missing between the
      lowest and the highest position held; positions outside the held part are
      not checked (TRZ-ENV-058). A stream epoch that misses more than
      `missing_limit` positions (an int, or a dict per `(stream_id,
      stream_epoch)` with GAP_LIST_BOUND for any other epoch) states
      `missing_count` and `missing_ranges` instead of a list;
    - conflicts: two different signed cores at one position, two different
      signed cores under one event_id, two different actor.id values in one
      stream (TRZ-ENV-057). Identical cores are one event held twice."""
    by_position: dict = {}
    by_event_id: dict = {}
    actors: dict = {}
    order: dict = {}
    for event in events if isinstance(events, list) else []:
        if not isinstance(event, dict):
            continue
        core = _signed_core_bytes(event)
        eid = event.get("event_id")
        if isinstance(eid, str):
            by_event_id.setdefault(eid, set()).add(core)
        stream, epoch, seq = event.get("stream_id"), event.get("stream_epoch", 1), \
            event.get("producer_seq")
        if not (isinstance(stream, str) and is_int(epoch) and is_int(seq)):
            continue    # no position: in no order, no gap and no position conflict
        by_position.setdefault((stream, epoch, seq), set()).add(core)
        actor = event.get("actor")
        actors.setdefault(stream, set()).add(repr(actor.get("id") if isinstance(actor, dict)
                                                  else None))
        if isinstance(eid, str):
            order.setdefault(stream, {}).setdefault((epoch, seq), set()).add(eid)
    gaps = []
    epochs: dict = {}
    for stream, epoch, seq in by_position:
        epochs.setdefault((stream, epoch), set()).add(seq)
    for (stream, epoch), seqs in sorted(epochs.items()):
        # The holes between adjacent held positions: work and memory follow
        # the number of events held, never the values of their positions.
        held = sorted(seqs)
        holes = [(low + 1, high - 1) for low, high in zip(held, held[1:]) if high - low > 1]
        if not holes:
            continue
        count = sum(high - low + 1 for low, high in holes)
        limit = missing_limit.get((stream, epoch), GAP_LIST_BOUND) \
            if isinstance(missing_limit, dict) else missing_limit
        if count > limit:
            gaps.append({"stream_id": stream, "stream_epoch": epoch, "missing_count": count,
                         "missing_ranges": [[low, high] for low, high in holes]})
        else:
            gaps.append({"stream_id": stream, "stream_epoch": epoch,
                         "missing": [s for low, high in holes for s in range(low, high + 1)]})
    conflicts = []
    for (stream, epoch, seq), cores in sorted(by_position.items()):
        if len(cores) > 1:
            conflicts.append({"kind": "position", "stream_id": stream, "stream_epoch": epoch,
                              "producer_seq": seq})
    for eid, cores in sorted(by_event_id.items()):
        if len(cores) > 1:
            conflicts.append({"kind": "event_id", "event_id": eid})
    for stream, ids in sorted(actors.items()):
        if len(ids) > 1:
            conflicts.append({"kind": "actor", "stream_id": stream})
    # A position holding one signed core is one event id. A conflicted position
    # stays unresolved: the sorted array of its event ids, whatever the storage
    # order (TRZ-ENV-053; resolving it is the application's choice, TRZ-ENV-059).
    ordered = {stream: [_order_entry(stream, epoch, seq, eids, by_position)
                        for (epoch, seq), eids in sorted(positions.items())]
               for stream, positions in sorted(order.items())}
    return {"order": ordered, "gaps": gaps, "conflicts": conflicts}


def _order_entry(stream, epoch, seq, eids: set, by_position: dict):
    """One entry of `outcome.order`: the event id of a resolved position, or the
    sorted array of every event id held at a conflicted position."""
    if len(by_position[(stream, epoch, seq)]) == 1 and len(eids) == 1:
        return next(iter(eids))
    return sorted(eids)


def validate_standalone_stream(data: dict) -> list[str]:
    """A `"shape": "standalone-stream"` fixture (conformance.md §12): every
    event passes the standalone rules, and order, gaps and conflicts are
    recomputed."""
    errs: list[str] = []
    competing = sorted(k for k in ("input_text", "input", "inputs") if k in data)
    if competing:
        # The request sends exactly the JCS bytes of each member of `events`.
        return [f"a standalone-stream fixture states its bytes as `events` only, found {competing}"]
    events = data.get("events")
    if not (isinstance(events, list) and events and all(isinstance(e, dict) for e in events)):
        return ["events must be a non-empty array of event objects"]
    sent = [p for i, e in enumerate(events) for p in request_bytes_problems(e, f"events[{i}]")]
    for key in ("anchors", "pinned_keys"):
        if key in data:
            sent += request_bytes_problems(data[key], key)
    if sent:
        # The request sends the JCS bytes of these members (procedure `read`).
        return [f"no check request can carry the fixture: {p}" for p in sent]
    for index, event in enumerate(events):
        for rid, message in standalone_rule_problems(event):
            errs.append(f"events[{index}] fails the standalone rules: {message} ({rid})")
    if errs:
        return errs
    recomputed = standalone_stream_outcome(events, _declared_missing(data))
    _compare_outcome(data.get("outcome"), recomputed, errs)
    want = ("conflict-detected" if recomputed["conflicts"]
            else "gap-detected" if recomputed["gaps"] else "accept")
    if data.get("expected") != want:
        errs.append(f"expected={data.get('expected')!r}, recomputed {want!r}")
    # The result of a claim of minor 3 (conformance.md, procedure `read`).
    keys = _pinned_keys(data, errs)
    anchors = data.get("anchors")
    errs.extend(anchors_problems(anchors, events))
    if errs:
        return errs
    report = check_report(events, keys, anchors)
    _compare_report(data.get("report"), report, errs)
    errs.extend(storage_order_problems(events, keys, anchors, report))
    if "writer_result" in data:
        # The writer result of the scenario: the events written in the order
        # of `events` (conformance.md §12). No procedure sends it.
        result = scenario_writer_result(events, keys, anchors)
        if not _same_json(data["writer_result"], result):
            errs.append(f"writer_result={_short(data['writer_result'])}, recomputed "
                        f"{_short(result)}")
    return errs


def anchors_problems(anchors, events: list) -> list[str]:
    """The configured anchors of a request (conformance.md, procedure `read`):
    `{stream_id: {author, position, commitment}}`, `position` optional and
    `{stream_epoch, producer_seq}`, `commitment` optional and a content-derived
    `key_id` (PROTOCOL.md §4.8, "Configured anchors and checkpoints"). Each
    anchor names a stream that an event claims."""
    if anchors is None:
        return []
    if not isinstance(anchors, dict):
        return ["anchors must be an object {stream_id: anchor}"]
    held = {e.get("stream_id") for e in events if isinstance(e, dict)}
    problems = []
    for stream, anchor in anchors.items():
        where = f"anchors[{stream!r}]"
        if stream not in held:
            problems.append(f"{where} names no stream of the events")
        if not (isinstance(anchor, dict) and set(anchor) <= {"author", "position", "commitment"}
                and "author" in anchor):
            problems.append(f"{where} must be {{author, position, commitment}} with a required "
                            "author")
            continue
        if "commitment" in anchor and not is_content_key_id(anchor["commitment"]):
            problems.append(f"{where}.commitment={anchor['commitment']!r} is not a "
                            "content-derived key_id (§17.2.4); an absent commitment is none")
        author = anchor["author"]
        if not (is_ulid(author) or key_form_record(author) is not None):
            problems.append(f"{where}.author={author!r} is not a ULID or a key-form actor.id")
        position = anchor.get("position")
        if "position" in anchor and not (
                isinstance(position, dict) and set(position) == {"stream_epoch", "producer_seq"}
                and all(is_int(v) and v >= 1 for v in position.values())):
            problems.append(f"{where}.position must be {{stream_epoch, producer_seq}}, "
                            "each an integer >= 1")
    return problems


def _compare_report(declared, recomputed: dict, errs: list[str]) -> None:
    """The fixture's `report` equals the recomputed check report of minor 3,
    member by member (JCS equality)."""
    if not isinstance(declared, dict):
        errs.append("report must be an object (the check report of minor 3)")
        return
    for key, value in recomputed.items():
        if key not in declared:
            errs.append(f"report.{key} is missing")
        elif not _same_json(declared[key], value):
            errs.append(f"report.{key}={_short(declared[key])}, recomputed {_short(value)}")
    for key in sorted(set(declared) - set(recomputed)):
        errs.append(f"report.{key} is not a member of the check report")


def _order_free(report: dict):
    """A check report without the request indexes, which are the only part
    that depends on the storage order."""
    free = copy.deepcopy(report)
    free.pop("events", None)
    for core in free["cores"].values():
        core.pop("copies")
    for stream in free["streams"].values():
        for dup in stream["duplicates"]:
            dup.pop("copies")
    for entry in free["id_collisions"]:
        for core in entry["cores"]:
            core.pop("copies")
    return free


def storage_order_problems(events: list, keys, anchors, report: dict) -> list[str]:
    """TRZ-ENV-080: the checker gives the same result for the reversed storage
    order. A difference is a defect of the checker, not of the fixture."""
    if _same_json(_order_free(check_report(list(reversed(events)), keys, anchors)),
                  _order_free(report)):
        return []
    return ["the recomputed result depends on the storage order (TRZ-ENV-080)"]


def request_bytes_problems(value, where: str) -> list[str]:
    """A fixture member that procedure `read` sends as JSON in the check
    request (an event, `anchors`, `writer_context`, `pinned_keys`) must lie in
    the closed JSON domain (TRZ-FAM-017): a repeated member name, a lone
    surrogate or an out-of-range number would make the request carry other
    bytes than the ones the validator judges. A fixture states such bytes
    only through `input_text`."""
    problems = json_domain_problems(value, where)
    if not problems and _jcs_or_none(value) is None:
        problems = [f"{where} has no JCS form"]
    return problems


def validate_standalone_check(data: dict) -> list[str]:
    """A `"shape": "standalone-check"` fixture (conformance.md §12): fixed
    bytes with a writer context, whose check report of minor 3, writer
    verdicts included, is recomputed."""
    errs: list[str] = []
    competing = sorted(k for k in ("input_text", "inputs", "events") if k in data)
    if competing:
        # The request sends exactly the JCS bytes of `input` (procedure `read`).
        return [f"a standalone-check fixture states its bytes as `input` only, found {competing}"]
    event = data.get("input")
    if not isinstance(event, dict):
        return ["input must be an event object"]
    sent = request_bytes_problems(event, "input")
    for key in ("writer_context", "pinned_keys"):
        if key in data:
            sent += request_bytes_problems(data[key], key)
    if sent:
        # The request sends the JCS bytes of these members (procedure `read`).
        return [f"no check request can carry the fixture: {p}" for p in sent]
    ctx = data.get("writer_context")
    errs.extend(writer_context_problems(ctx))
    keys = _pinned_keys(data, errs)
    if errs:
        return errs
    if event.get("type") == CARRIER_TYPE:
        # The check report states `carried` as [] for this shape (procedure
        # `read`, "Pass"); a carrier is a `standalone-carried` fixture.
        return ["a standalone-check fixture holds no standalone.event carrier"]
    report = check_report([event], keys, None, ctx)
    _compare_report(data.get("report"), report, errs)
    want = "accept" if report["events"][0]["well_formed"] else "reject"
    if data.get("expected") != want:
        errs.append(f"expected={data.get('expected')!r}, recomputed {want!r} (level (a))")
    return errs


# --- The algorithms of a reader claim (PROTOCOL.md TRZ-CNF-014,
# TRZ-CNF-015; conformance.md "Selection", "The algorithm selection of a
# reader claim") -------------------------------------------------------------
# A reader claim states the signature algorithms that it verifies; omission is
# ["ed25519"]. A fixture whose expected result needs an es256 verification
# runs only for a claim whose algorithms include es256.
READER_ALGORITHMS = (KP.ED25519, "es256")
DEFAULT_READER_ALGORITHMS = [KP.ED25519]


def reader_algorithms_problems(claim) -> list[str]:
    """The shape of a reader claim's `algorithms` (TRZ-CNF-014). Never raises."""
    if not isinstance(claim, dict):
        return ["a claim is an object"]
    if "algorithms" not in claim:
        return []
    algs = claim["algorithms"]
    if not (isinstance(algs, list) and all(isinstance(a, str) for a in algs)):
        return ["algorithms must be an array of strings"]
    problems = [f"algorithms holds {a!r}, outside the closed set {list(READER_ALGORITHMS)}"
                for a in algs if a not in READER_ALGORITHMS]
    if len(set(algs)) != len(algs):
        problems.append("algorithms repeats a value")
    if KP.ED25519 not in algs:
        problems.append("algorithms must contain 'ed25519' (TRZ-CNF-014)")
    return problems


def reader_algorithms(claim: dict) -> list:
    return claim.get("algorithms", DEFAULT_READER_ALGORITHMS)


def _stated_signatures(data: dict) -> list:
    """`(event, stated signature result)` for each signature result that the
    fixture's expectation states for a copy, in every reader shape: the
    `outcome.signature` of a `standalone-event` fixture, and the `signature`
    of each entry of `report.events` and `outcome.events` of the other
    shapes."""
    shape = data.get("shape")
    if shape == STANDALONE_EVENT_SHAPE:
        outcome = data.get("outcome")
        # The event that the request sends: `input_text` before `input`.
        event = _fixture_event(data, [])
        if isinstance(outcome, dict) and isinstance(event, dict):
            return [(event, outcome.get("signature"))]
        return []
    held = [data.get("input")] if shape == STANDALONE_CHECK_SHAPE else data.get("events")
    if not isinstance(held, list):
        return []
    stated = []
    # Every member that states per-copy results: `report.events` (minor 3) of
    # stream, check and carried fixtures, and `outcome.events` (minor 2) of
    # carried and retention fixtures.
    for member in ("report", "outcome"):
        part = data.get(member)
        entries = part.get("events") if isinstance(part, dict) else None
        if isinstance(entries, list):
            stated += [(event, entry.get("signature")) for event, entry in zip(held, entries)
                       if isinstance(event, dict) and isinstance(entry, dict)]
    return stated


def es256_dependent(data: dict) -> bool:
    """Whether a reader fixture's expected result needs an es256
    verification: it states the signature result `valid` or `invalid` for a
    copy whose `sig.alg` is `es256` (conformance.md, "Selection")."""
    return any(isinstance(event.get("sig"), dict) and event["sig"].get("alg") == "es256"
               and stated in ("valid", "invalid")
               for event, stated in _stated_signatures(data))


def reader_selection(fixtures: dict, selected: list, claim: dict) -> list:
    """The algorithm selection of a reader claim (TRZ-CNF-015): the `reader`
    selection without the es256-dependent fixtures, unless the claim's
    algorithms include es256, without the `standalone-retention` fixtures
    unless the claim has `retains: true` and minor 2 (procedure `store`), and
    without the fixtures that do not apply to the claimed minor. An invalid
    `algorithms` or `retains` runs no fixture."""
    if reader_algorithms_problems(claim) or reader_retains_problems(claim):
        return []
    with_es256 = "es256" in reader_algorithms(claim)
    minor = claim.get("schema_minor")
    stores = claim.get("retains") is True
    return [fid for fid in selected
            if (with_es256 or not es256_dependent(fixtures[fid]))
            and (stores or fixtures[fid].get("shape") != STANDALONE_RETENTION_SHAPE)
            and applies_to_minor(fixtures[fid], minor)]


def applies_to_minor(data: dict, minor) -> bool:
    """The table "The claimed minor selects the expectation" of procedure
    `read` and procedure `store`: a `standalone-check` fixture applies to a
    claim of minor 3 only, a `standalone-retention` fixture to minor 2 only,
    and every other reader fixture to minors 2 and 3."""
    if data.get("shape") == STANDALONE_CHECK_SHAPE:
        return is_int(minor) and minor >= 3
    if data.get("shape") == STANDALONE_RETENTION_SHAPE:
        return minor == RETENTION_MINOR
    return True


def _sorted_jcs(values) -> list:
    return sorted(values, key=jcs) if isinstance(values, list) else values


READ_AS_VALUES = {"standalone", "full-event", None}
CORE_ID_RE = re.compile(r"sha256:[0-9a-f]{64}")
REPORT_MEMBERS = {2: {"events": list, "key_records": list, "order": dict, "gaps": list,
                      "conflicts": list, "carried": list},
                  3: {"events": list, "key_records": list, "cores": dict, "streams": dict,
                      "id_collisions": list, "carried": list}}


def check_report_shape_ok(report, minor: int, sent: int, writer: bool = False) -> bool:
    """Whether a value is a check report of `minor` for a request of `sent`
    strings (procedure `read`): every member of that minor with its type,
    `writer` exactly when the request had `writer_context`, and one entry per
    string with the entry members of that minor."""
    if not isinstance(report, dict):
        return False
    members = REPORT_MEMBERS[3 if minor >= 3 else 2]
    if not all(isinstance(report.get(k), t) for k, t in members.items()):
        return False
    if ("writer" in report) != (writer and minor >= 3):
        return False
    entries = report["events"]
    if len(entries) != sent:
        return False
    required = {"well_formed", "read_as", "signature"} | ({"core"} if minor >= 3 else set())
    for entry in entries:
        # Every member of the entry is present; null only where the report
        # allows it: an entry that is not well-formed has `read_as`,
        # `signature` (and at minor 3 `core`) null, a well-formed one has none
        # null, and its `core` is a core identifier.
        if not (isinstance(entry, dict) and required <= set(entry)
                and isinstance(entry["well_formed"], bool)):
            return False
        formed = entry["well_formed"]
        if not (_in(entry["read_as"], READ_AS_VALUES) and (entry["read_as"] is None) != formed
                and _in(entry["signature"], SIGNATURE_RESULTS | {None})
                and (entry["signature"] is None) != formed):
            return False
        if minor >= 3:
            core = entry["core"]
            if formed != (isinstance(core, str) and CORE_ID_RE.fullmatch(core) is not None) \
                    or (not formed and core is not None):
                return False
            if ("writer" in entry) != writer:
                return False
    return True


def singleton_report_ok(data: dict, report: dict) -> bool:
    """The minor-3 report of a `standalone-event` request is the report of
    that event: its `cores`, `streams` and `id_collisions` equal, as JCS, the
    check report of minor 3 of the event that the request sends (the core
    identifier, `event_id`, actor, signature state, copies and disposition of
    its core, and the authority and results of its stream), and
    `events[0].core` names that core."""
    event = _fixture_event(data, [])
    expected = check_report([event], data.get("pinned_keys"))
    return _same_json(report["events"][0]["core"], expected["events"][0]["core"]) and all(
        _same_json(report[k], expected[k]) for k in ("cores", "streams", "id_collisions"))


def read_passes(data: dict, minor: int, report) -> bool:
    """Procedure `read`, "Pass", for the standalone shapes: whether a check
    report of the claimed `minor` passes the fixture's expectation."""
    if not isinstance(report, dict) or not isinstance(report.get("events"), list):
        return False
    shape = data.get("shape")
    entries = report["events"]
    sent = data.get("events") if shape in (STANDALONE_STREAM_SHAPE, STANDALONE_CARRIED_SHAPE) \
        else [None]
    if not applies_to_minor(data, minor) or not check_report_shape_ok(
            report, minor, len(sent), writer=shape == STANDALONE_CHECK_SHAPE):
        return False    # a check report of the claimed minor (procedure `read`, "Pass")
    # A check report of this request: these shapes send no key record, a
    # shape other than `standalone-carried` sends no carrier, and at minor 3
    # each well-formed copy's core is a member of `cores`.
    if report["key_records"] != []:
        return False
    if shape != STANDALONE_CARRIED_SHAPE and report["carried"] != []:
        return False
    if minor >= 3 and any(e["well_formed"] and e["core"] not in report["cores"]
                          for e in entries):
        return False
    carried = report.get("carried")
    if shape == STANDALONE_EVENT_SHAPE:
        outcome = data["outcome"]
        if not all(entries[0].get(k) == outcome[k] for k in ("well_formed", "read_as", "signature")):
            return False
        return minor < 3 or singleton_report_ok(data, report)
    if shape == STANDALONE_CARRIED_SHAPE:
        return report_matches(report, data["outcome" if minor < 3 else "report"], minor)
    if shape == STANDALONE_STREAM_SHAPE and minor < 3:
        outcome = data["outcome"]
        return (_same_json(report.get("order"), outcome["order"])
                and _same_json(_sorted_jcs(report.get("gaps")), _sorted_jcs(outcome["gaps"]))
                and _same_json(_sorted_jcs(report.get("conflicts")),
                               _sorted_jcs(outcome["conflicts"]))
                and all(isinstance(e, dict) and e.get("well_formed") is True for e in entries)
                and carried == [])
    if shape in (STANDALONE_STREAM_SHAPE, STANDALONE_CHECK_SHAPE) and minor >= 3:
        members = ("events", "cores", "streams", "id_collisions") + (
            ("writer",) if shape == STANDALONE_CHECK_SHAPE else ())
        return all(_same_json(report.get(k), data["report"][k]) for k in members) \
            and report.get("key_records") == [] and carried == []
    return False


# --- Carried inner events (PROTOCOL.md §4.8 TRZ-ENV-066; event-schemas.md
# TRZ-FAM-220; conformance.md, procedure `read`, member `carried`) ----------
# A reader of minor 3 identifies the inner event of a carrier by its canonical
# core: one inner core in two carriers is one inner event with two copies, and
# two inner cores under one inner `event_id` are two inner events. A reader of
# minor 2 keeps TRZ-FAM-220: it deduplicates carried inner events by the inner
# `event_id`, and two different inner cores under one `event_id` are a
# conflict (TRZ-ENV-064 keeps the minor-3 rule out of minor 2).

def carried_inner_events(events: list, minor: int) -> list[tuple[int, dict]]:
    """`(request index, inner event)` for each copy of the request that is a
    well-formed carrier whose payload passes the standalone rules of the
    reader's catalog. Never raises."""
    found = []
    for index, event in enumerate(events if isinstance(events, list) else []):
        if not (isinstance(event, dict) and event.get("type") == CARRIER_TYPE):
            continue
        if standalone_rule_problems(event) and full_event_rule_problems(event):
            continue    # not well-formed: the reader reads no carrier
        inner = event.get("payload")
        if isinstance(inner, dict) and not standalone_rule_problems(inner, minor) \
                and _signed_core_bytes(inner) is not None:
            found.append((index, inner))
    return found


def carried_report(events: list, minor: int) -> list:
    """The `carried` member of the check report of `minor` (conformance.md,
    procedure `read`). Minor 3: one entry per inner canonical core, by core
    identifier, `{"core", "event_id", "copies"}` (TRZ-ENV-066). Minor 2: one
    entry per inner `event_id`, by `event_id`, `{"event_id", "copies",
    "conflict"}`, where `conflict` states two or more different inner cores
    under the `event_id` (TRZ-FAM-220). `copies` holds the request indexes of
    the carriers, ascending."""
    groups: dict = {}
    for index, inner in carried_inner_events(events, minor):
        cid = core_id(_signed_core_bytes(inner))
        eid = inner.get("event_id")
        key = cid if minor >= 3 else eid
        held = groups.setdefault(key, {"event_id": eid, "cores": set(), "copies": []})
        held["cores"].add(cid)
        held["copies"].append(index)
    if minor >= 3:
        return [{"core": cid, "event_id": g["event_id"], "copies": g["copies"]}
                for cid, g in sorted(groups.items())]
    return [{"event_id": eid, "copies": g["copies"], "conflict": len(g["cores"]) > 1}
            for eid, g in sorted(groups.items())]


MINOR_2_MEMBERS = ("events", "order", "gaps", "conflicts", "carried")
MINOR_3_MEMBERS = ("events", "cores", "streams", "id_collisions", "carried")


def expected_report(events: list, minor: int) -> dict:
    """The part of the check report of `minor` that a `standalone-carried` or
    `standalone-retention` fixture states for its events (every member
    except `key_records`, which is `[]` for these shapes): at minor 2 the
    entries, level (c) and `carried`; at minor 3 the entries, `cores`,
    `streams`, `id_collisions` and `carried`."""
    if minor >= 3:
        full = check_report(events)
        return {**{k: full[k] for k in MINOR_3_MEMBERS if k != "carried"},
                "carried": carried_report(events, 3)}
    # The entries of minor 2 follow the reader rules of minor 2: the catalog
    # of minor 2 has no key.succession payload schema (TRZ-CNF-011).
    return {"events": [minor_2_entry(e) for e in events],
            **standalone_stream_outcome(events), "carried": carried_report(events, 2)}


def minor_2_entry(event, keys=None) -> dict:
    """One entry of `events` of the check report of minor 2: levels (a) and
    (b) under the reader rules of minor 2."""
    outcome = reader_outcome(event, keys, minor=2)
    return {k: outcome[k] for k in ("well_formed", "read_as", "signature")}


def report_matches(report: dict, expected: dict, minor: int) -> bool:
    """A check report equals the stated part member by member (JCS); `gaps`
    and `conflicts` of minor 2 compare sorted; `key_records` is `[]`."""
    if report.get("key_records") != []:
        return False
    for key, value in expected.items():
        got = report.get(key)
        if minor < 3 and key in ("gaps", "conflicts"):
            got, value = _sorted_jcs(got), _sorted_jcs(value)
        if not _same_json(got, value):
            return False
    return True


def _carried_order_free(entries: list) -> list:
    return [{k: v for k, v in e.items() if k != "copies"} for e in entries]


def validate_standalone_carried(data: dict) -> list[str]:
    """A `"shape": "standalone-carried"` fixture (conformance.md §12): carriers
    that a broker of their carrier minor admits, judged by a reader. `outcome`
    is the `carried` member of a claim of minor 2 and `report` the one of a
    claim of minor 3, each recomputed from the same carriers."""
    competing = sorted(k for k in ("input_text", "input", "inputs", "anchors", "pinned_keys",
                                   "writer_context") if k in data)
    if competing:
        # The request sends exactly the JCS bytes of each member of `events`,
        # with no anchors, no held keys and no writer context.
        return [f"a standalone-carried fixture states only `events`, found {competing}"]
    events = data.get("events")
    if not (isinstance(events, list) and len(events) >= 2
            and all(isinstance(e, dict) for e in events)):
        return ["events must be an array of two or more carrier objects"]
    sent = [p for i, e in enumerate(events) for p in request_bytes_problems(e, f"events[{i}]")]
    if sent:
        return [f"no check request can carry the fixture: {p}" for p in sent]
    errs: list[str] = []
    for index, event in enumerate(events):
        where = f"events[{index}]"
        if event.get("type") != CARRIER_TYPE:
            errs.append(f"{where} is not a {CARRIER_TYPE} carrier")
            continue
        for problem in full_event_rule_problems(event):
            errs.append(f"{where} fails the full-event rules: {problem}")
        refusal = carrier_refusal(event)
        if refusal is not None:
            errs.append(f"{where}: a broker refuses the carrier ({refusal[0]})")
    if errs:
        return errs
    if data.get("expected") != "accept":
        errs.append(f"expected={data.get('expected')!r}, recomputed 'accept' (every carrier "
                    "is well-formed)")
    for member, minor in (("outcome", 2), ("report", 3)):
        declared = data.get(member)
        whole = expected_report(events, minor)
        recomputed = whole["carried"]
        if not (isinstance(declared, dict) and set(declared) == set(whole)):
            errs.append(f"{member} must state {sorted(whole)} (the claim of minor {minor})")
        else:
            for key in whole:
                if not _same_json(declared[key], whole[key]):
                    errs.append(f"{member}.{key}={_short(declared[key])}, recomputed "
                                f"{_short(whole[key])}")
        if _carried_order_free(carried_report(list(reversed(events)), minor)) \
                != _carried_order_free(recomputed):
            errs.append(f"the recomputed carried member of minor {minor} depends on the "
                        "storage order")
    return errs


# --- Retention by a storing reader (PROTOCOL.md TRZ-CNF-016; event-schemas.md
# TRZ-FAM-004, TRZ-FAM-189; conformance.md, procedure `store`)
# ----------------------------------------------------------------------------
# A reader claim with `retains: true` names a store command. Call 1 hands the
# events of a `standalone-retention` fixture to the store; call 2 asks for the
# stored events with no event in the request. The harness compares the JCS
# bytes of the stored events, `sig` included, with the events it sent.
RETENTION_FIXTURE_KEYS = {"id", "category", "shape", "expected", "description", "events",
                          "outcome"}
RETENTION_MINOR = 2


def reader_retains_problems(claim) -> list[str]:
    """The shape of a reader claim's `retains` (TRZ-CNF-016)."""
    if isinstance(claim, dict) and "retains" in claim and not isinstance(claim["retains"], bool):
        return ["retains must be true or false (TRZ-CNF-016)"]
    return []


def store_passes(data: dict, call_1_report, call_2_output) -> bool:
    """Procedure `store`, "Pass": call 1 (read and retain) wrote a check report
    with one well-formed entry per string of the request, and call 2 (load)
    returned exactly the events of the fixture, `sig` included."""
    if not check_report_shape_ok(call_1_report, RETENTION_MINOR, len(data["events"])):
        return False
    if not report_matches(call_1_report, data["outcome"], RETENTION_MINOR):
        return False
    return retention_passes(data, call_2_output)


def validate_standalone_retention(data: dict) -> list[str]:
    """A `"shape": "standalone-retention"` fixture: distinct events that pass
    the standalone rules of minor 2, at least one of a protocol type that the
    catalog of minor 2 does not hold (TRZ-FAM-004), for the two-call test of
    procedure `store`."""
    extra = sorted(set(data) - RETENTION_FIXTURE_KEYS)
    if extra:
        return [f"a standalone-retention fixture states only {sorted(RETENTION_FIXTURE_KEYS)}, "
                f"found {extra}"]
    events = data.get("events")
    if not (isinstance(events, list) and events and all(isinstance(e, dict) for e in events)):
        return ["events must be a non-empty array of event objects"]
    sent = [p for i, e in enumerate(events) for p in request_bytes_problems(e, f"events[{i}]")]
    if sent:
        return [f"no store request can carry the fixture: {p}" for p in sent]
    errs = [f"events[{i}] fails the standalone rules of minor {RETENTION_MINOR}: {m} ({rid})"
            for i, e in enumerate(events) for rid, m in standalone_rule_problems(e, RETENTION_MINOR)]
    if len({jcs(e) for e in events}) != len(events):
        errs.append("events repeats an event: the store test compares distinct events")
    if not any(type_class(e.get("type"), RETENTION_MINOR) == "unknown-protocol" for e in events):
        errs.append("no event has a protocol type unknown at minor 2 (TRZ-FAM-004)")
    if data.get("expected") != "accept":
        errs.append(f"expected={data.get('expected')!r} must be 'accept'")
    if errs:
        return errs
    # The report of call 1: the check report of minor 2 for the events.
    whole = expected_report(events, RETENTION_MINOR)
    declared = data.get("outcome")
    if not (isinstance(declared, dict) and set(declared) == set(whole)):
        errs.append(f"outcome must state {sorted(whole)} (the report of call 1, minor 2)")
    else:
        errs += [f"outcome.{k}={_short(declared[k])}, recomputed {_short(whole[k])}"
                 for k in whole if not _same_json(declared[k], whole[k])]
    return errs


def retention_passes(data: dict, stored) -> bool:
    """The comparison of procedure `store`, "Pass": the output of call 2 (its text) is one JSON
    object `{"events": [<string>, ...]}`, each string one event in the closed
    JSON domain, and the JCS bytes of the stored events, `sig` included, are
    exactly the JCS bytes of the events of the fixture, in any order. Never
    raises."""
    try:
        output = loads_json_document(stored) if isinstance(stored, str) else None
    except (ValueError, TypeError, RecursionError):
        return False
    if not (isinstance(output, dict) and set(output) == {"events"} and not json_domain_problems(output)
            and isinstance(output["events"], list)
            and all(isinstance(t, str) for t in output["events"])):
        return False
    kept = []
    for text in output["events"]:
        try:
            event = loads_json_document(text)
        except (ValueError, TypeError, RecursionError):
            return False
        if not isinstance(event, dict) or json_domain_problems(event) or _jcs_or_none(event) is None:
            return False
        kept.append(jcs(event))
    return sorted(kept) == sorted(jcs(e) for e in data["events"])


def _declared_missing(data: dict) -> dict:
    """Per `(stream_id, stream_epoch)`, how many positions the checker may list:
    GAP_LIST_BOUND, or the length of the `missing` list the fixture declares for
    that one epoch when longer. Listing that many costs no more than the fixture
    itself, and a declaration never widens another epoch."""
    outcome = data.get("outcome")
    gaps = outcome.get("gaps") if isinstance(outcome, dict) else None
    limits: dict = {}
    for gap in gaps if isinstance(gaps, list) else []:
        if not (isinstance(gap, dict) and isinstance(gap.get("missing"), list)):
            continue
        key = (gap.get("stream_id"), gap.get("stream_epoch"))
        try:
            limits[key] = max(limits.get(key, GAP_LIST_BOUND), len(gap["missing"]))
        except TypeError:   # an unhashable stream_id or epoch names no held epoch
            continue
    return limits


# --- The check report of minor 3 (conformance.md, procedure `read`) ----------
# A claim of schema_minor 3 or later meets the event-identity rules and the
# stream-authority rules of PROTOCOL.md §4.8 (TRZ-ENV-064, TRZ-ENV-078) and the
# writer verdicts of conformance.md §12. The functions below recompute the whole
# check report of that minor from the events a reader holds, the configured
# anchors and the keys it holds, and the writer context of a check case. A
# claim of schema_minor 2 keeps `standalone_stream_outcome` above.

# The minor whose rules this checker implements, and the minors a claim can
# state at this revision (PROTOCOL.md §19, TRZ-CNF-009).
CHECKER_MINOR = 3
# The strength of a signature state (TRZ-ENV-068): the event takes the strongest
# state among its copies.
SIGNATURE_STRENGTH = {"valid": 3, "unverifiable": 2, "unsigned": 1, "invalid": 0}
# The member tests of TRZ-ENV-104 and TRZ-ENV-111, by the signature states each
# one admits.
MEMBER_TESTS = {"authenticated": {"valid"},
                "unauthenticated": {"valid", "unverifiable", "unsigned"}}
# The class of a local finding by the member test of its walk (TRZ-ENV-090).
FINDING_OF_TEST = {"authenticated": "equivocation", "unauthenticated": "conflict-of-claims"}
OPENING_POSITION = (1, 1)


def core_id(core_bytes: bytes) -> str:
    """The identifier of a canonical core in a check report: `sha256:` and the
    lowercase hex SHA-256 of its JCS bytes, the form of `core_digest` (§4.3,
    §4.7). It depends on the core only, never on the request order."""
    return "sha256:" + hashlib.sha256(core_bytes).hexdigest()


def _position_of(event: dict):
    """`(stream_id, (stream_epoch, producer_seq))` of a well-formed event, or
    `(None, None)` for an event without a position."""
    stream, seq = event.get("stream_id"), event.get("producer_seq")
    if isinstance(stream, str) and is_int(seq):
        return stream, (event.get("stream_epoch", 1), seq)
    return None, None


def _read_copies(events: list, keys) -> tuple[list[dict], dict]:
    """Level (a) and level (b) per copy (TRZ-ENV-067), and the canonical events
    that the copies make (TRZ-ENV-065, TRZ-ENV-068). Never raises."""
    copies: list[dict] = []
    cores: dict = {}
    for index, event in enumerate(events):
        standalone = standalone_rule_problems(event)
        full = full_event_rule_problems(event)
        well_formed = not standalone or not full
        entry = {"well_formed": well_formed,
                 "read_as": "standalone" if not standalone else "full-event" if not full
                 else None,
                 "signature": signature_result(event, keys) if well_formed else None,
                 "core": None}
        core_bytes = _signed_core_bytes(event) if well_formed else None
        if core_bytes is not None:
            cid = core_id(core_bytes)
            entry["core"] = cid
            stream, position = _position_of(event)
            held = cores.setdefault(cid, {"event_id": event.get("event_id"),
                                          "actor": event["actor"]["id"], "stream": stream,
                                          "position": position, "copies": [],
                                          "states": [], "type": event.get("type"),
                                          "payload": event.get("payload")})
            held["copies"].append(index)
            held["states"].append(entry["signature"])
        copies.append(entry)
    for held in cores.values():
        held["signature"] = max(held.pop("states"), key=SIGNATURE_STRENGTH.__getitem__)
    return copies, cores


def _key_id_of(actor_id):
    """The content-derived `key_id` of the KeyRecord that a key-form id embeds,
    or None for any other value (PROTOCOL.md §4.8: a reader computes it from the
    event alone)."""
    record = key_form_record(actor_id)
    return record["key_id"] if record is not None else None


def succession_form(core: dict):
    """The form of a positioned `key.succession` that takes effect
    (TRZ-ENV-108, TRZ-ENV-109): `commitment`, `handoff` or `recovery`, or None
    for an event that takes no effect or has no form. Never raises."""
    if core.get("type") != SUCCESSION_TYPE or core.get("signature") != "valid" \
            or core.get("position") is None or key_form_record(core.get("actor")) is None:
        return None
    payload = core.get("payload")
    if not isinstance(payload, dict):
        return None
    signer, source = core["actor"], payload.get("from")
    has_to, has_next = "to" in payload, "next_key_id" in payload
    target, committed = payload.get("to"), payload.get("next_key_id")
    if signer == source and has_next and not has_to and committed != _key_id_of(source):
        return "commitment"
    if signer == source and has_to and target != source and not has_next:
        return "handoff"
    if has_to and signer == target and target != source \
            and (not has_next or committed != _key_id_of(target)):
        return "recovery"
    return None


def _next_state(core: dict, form: str, incoming: tuple) -> tuple:
    """The next state that an admissible succession gives (TRZ-ENV-112)."""
    payload = core["payload"]
    if form == "commitment":
        return incoming[0], payload["next_key_id"]
    if form == "handoff":
        return payload["to"], None
    return payload["to"], payload.get("next_key_id")


def _branch_key(state: tuple):
    """Branches and states sort by author, then commitment, none first."""
    return state[0], (0, "") if state[1] is None else (1, state[1])


def _walk(cores: dict, claimants: list, author, test: str, checkpoint,
          commitment=None) -> dict:
    """One walk of a stream (TRZ-ENV-104-TRZ-ENV-120): the incoming succession
    state starts as `(author, commitment)` at the first judged position
    (TRZ-ENV-110); at each held position the step at one position decides the
    effective author, the admissible events, their next states and a fork
    (TRZ-ENV-111-TRZ-ENV-114, TRZ-ENV-118); every claimant gets the first
    matching row of the ordered table (TRZ-ENV-105, without row 2), and level
    (c) runs over the members (TRZ-ENV-088-TRZ-ENV-090). `basis` records, per
    judged core, the incoming state of its position and whether it is an
    admissible recovery, and `recoveries` lists each admissible recovery as
    `(position, successor, replaced author)`, for the scenario writer result."""
    dispositions, members = {}, []
    successions, forks, recoveries = [], [], []
    basis: dict = {}
    by_position: dict = {}
    for cid in claimants:
        by_position.setdefault(cores[cid]["position"], []).append(cid)
    state = (author, commitment)
    authors = {author}          # the authors of the walk so far (TRZ-ENV-105 row 6)
    forked = False
    for position in sorted(by_position):
        here = sorted(by_position[position])
        if (checkpoint is not None and position < checkpoint) or forked:
            for cid in here:
                dispositions[cid] = "invalid" if cores[cid]["signature"] == "invalid" \
                    else "after-fork" if forked else "before-anchor"
            continue
        incoming_author, incoming_commitment = state
        forms = {cid: succession_form(cores[cid]) for cid in here}
        # A recovery is admissible against S although its signer is not
        # S.author (TRZ-ENV-111, TRZ-ENV-117).
        recovering = [cid for cid in here if forms[cid] == "recovery"
                      and cores[cid]["payload"].get("from") == incoming_author
                      and incoming_commitment is not None
                      and _key_id_of(cores[cid]["payload"]["to"]) == incoming_commitment]
        effective = cores[recovering[0]]["payload"]["to"] if recovering else incoming_author
        admissible = set(recovering)
        for cid in here:
            core = cores[cid]
            if cid in admissible or core["actor"] != effective \
                    or core["signature"] not in MEMBER_TESTS[test]:
                continue
            if core["type"] == SUCCESSION_TYPE:
                form, payload = forms[cid], core["payload"]
                if form == "commitment":    # TRZ-ENV-115
                    ok = core["actor"] == incoming_author and incoming_commitment is None
                elif form == "handoff":     # TRZ-ENV-116
                    ok = payload.get("from") == incoming_author \
                        and core["actor"] == incoming_author \
                        and (incoming_commitment is None
                             or _key_id_of(payload.get("to")) == incoming_commitment)
                else:                       # no form, or a recovery not admissible
                    ok = False
                if not ok:
                    continue
            admissible.add(cid)
        # Next states (TRZ-ENV-112): an event that is not a succession keeps
        # the effective state of p, or gives none when the admissible
        # recoveries disagree.
        recovered = {_next_state(cores[cid], "recovery", state) for cid in recovering}
        nexts = {}
        for cid in admissible:
            if forms[cid] is not None:
                nexts[cid] = _next_state(cores[cid], forms[cid], state)
            elif recovering:
                nexts[cid] = next(iter(recovered)) if len(recovered) == 1 else None
            else:
                nexts[cid] = state
        distinct = sorted({s for s in nexts.values() if s is not None}, key=_branch_key)
        epoch, seq = position
        for cid in sorted(admissible):
            if forms[cid] is not None:
                after = nexts[cid]
                successions.append({"core": cid, "event_id": cores[cid]["event_id"],
                                    "stream_epoch": epoch, "producer_seq": seq,
                                    "form": forms[cid], "author": after[0],
                                    "commitment": after[1]})
        for cid in here:
            basis[cid] = {"incoming": state, "recovery": cid in recovering,
                          "effective": effective, "authors": set(authors)}
        for cid in recovering:
            recoveries.append((position, cores[cid]["payload"]["to"], incoming_author))
        members.extend(admissible)
        for cid in here:
            core = cores[cid]
            if core["signature"] == "invalid":
                disposition = "invalid"
            elif cid in admissible:
                disposition = "member"
            elif core["actor"] in authors and core["actor"] != effective:
                disposition = "superseded"
            elif core["type"] == SUCCESSION_TYPE and core["signature"] == "valid":
                disposition = "refused-succession"
            elif core["signature"] == "valid":
                disposition = "foreign"
            else:
                disposition = "unattested"
            dispositions[cid] = disposition
        if len(distinct) > 1:       # TRZ-ENV-114
            forked = True
            forks.append({
                "stream_epoch": epoch, "producer_seq": seq,
                "branches": [{"author": s[0], "commitment": s[1],
                              "event_ids": sorted(cores[c]["event_id"] for c in admissible
                                                  if forms[c] is not None and nexts[c] == s)}
                             for s in distinct],
                "members": sorted(cores[c]["event_id"] for c in admissible)})
        elif distinct:              # TRZ-ENV-113; no admissible event keeps S (TRZ-ENV-118)
            state = distinct[0]
            authors.add(state[0])
    successions.sort(key=lambda e: (e["stream_epoch"], e["producer_seq"], e["event_id"],
                                    e["core"]))
    by_member: dict = {}
    for cid in members:
        by_member.setdefault(cores[cid]["position"], []).append(cid)
    order = []
    for position in sorted(by_member):
        eids = sorted(cores[cid]["event_id"] for cid in by_member[position])
        order.append(eids[0] if len(eids) == 1 else eids)
    epochs: dict = {}
    for epoch, seq in by_member:
        epochs.setdefault(epoch, []).append(seq)
    gaps = []
    for epoch, seqs in sorted(epochs.items()):
        held = sorted(seqs)
        holes = [(low + 1, high - 1) for low, high in zip(held, held[1:]) if high - low > 1]
        if not holes:
            continue
        count = sum(high - low + 1 for low, high in holes)
        if count > GAP_LIST_BOUND:
            gaps.append({"stream_epoch": epoch, "missing_count": count,
                         "missing_ranges": [[low, high] for low, high in holes]})
        else:
            gaps.append({"stream_epoch": epoch,
                         "missing": [s for low, high in holes for s in range(low, high + 1)]})
    findings = []
    ordered = sorted(members)
    for i, left in enumerate(ordered):
        for right in ordered[i + 1:]:
            pair = [left, right]
            if cores[left]["position"] == cores[right]["position"]:
                epoch, seq = cores[left]["position"]
                findings.append({"finding": FINDING_OF_TEST[test], "criterion": "position",
                                 "stream_epoch": epoch, "producer_seq": seq, "cores": pair})
            if cores[left]["event_id"] == cores[right]["event_id"]:
                findings.append({"finding": FINDING_OF_TEST[test], "criterion": "event_id",
                                 "event_id": cores[left]["event_id"], "cores": pair})
    findings.sort(key=jcs)
    return {"author": author, "member_test": test, "dispositions": dispositions,
            "members": set(members), "order": order, "gaps": gaps, "local_findings": findings,
            "successions": successions, "forks": forks, "basis": basis,
            "recoveries": recoveries, "checkpoint": checkpoint, "commitment": commitment}


def _anchor_of(anchors, stream: str):
    """The configured anchor of a stream: `(author, (stream_epoch,
    producer_seq), commitment)`, or None. An absent `commitment` is none."""
    anchor = anchors.get(stream) if isinstance(anchors, dict) else None
    if not (isinstance(anchor, dict) and isinstance(anchor.get("author"), str)):
        return None
    position = anchor.get("position", {"stream_epoch": 1, "producer_seq": 1})
    epoch = position.get("stream_epoch") if isinstance(position, dict) else None
    seq = position.get("producer_seq") if isinstance(position, dict) else None
    commitment = anchor.get("commitment")
    if not (is_int(epoch) and is_int(seq)) or (commitment is not None
                                               and not is_content_key_id(commitment)):
        return None     # a malformed anchor anchors nothing; anchors_problems reports it
    return anchor["author"], (epoch, seq), commitment


CANDIDATE_MEMBERS = ("author", "member_test", "dispositions", "order", "gaps", "local_findings",
                     "successions", "forks")


def _judge_stream(cores: dict, claimants: list, anchor, keys) -> tuple[dict, list, dict]:
    """The authority of one stream and its results (TRZ-ENV-079-TRZ-ENV-120).
    Returns the stream entry of the report, the member sets of its walks, and
    the walk whose results the stream states (None for `contested` and
    `none`)."""
    def entry(authority, step, first_author, walk=None, candidates=()):
        result = {"authority": authority, "step": step, "first_author": first_author,
                  "member_test": walk["member_test"] if walk else None,
                  "order": walk["order"] if walk else [],
                  "gaps": walk["gaps"] if walk else [],
                  "local_findings": walk["local_findings"] if walk else [],
                  "duplicates": [{"core": cid, "copies": cores[cid]["copies"]}
                                 for cid in sorted(claimants) if len(cores[cid]["copies"]) > 1],
                  "successions": walk["successions"] if walk else [],
                  "forks": walk["forks"] if walk else [],
                  "candidates": [{k: c[k] for k in CANDIDATE_MEMBERS} for c in candidates]}
        return result

    def contested(step, walks):
        for cid in claimants:
            cores[cid]["disposition"] = "invalid" if cores[cid]["signature"] == "invalid" \
                else "contested"
        return entry("contested", step, None, candidates=walks), \
            [w["members"] for w in walks], None

    def single(authority, step, first_author, walk):
        for cid in claimants:
            cores[cid]["disposition"] = walk["dispositions"][cid]
        return entry(authority, step, first_author, walk), [walk["members"]], walk

    if anchor is not None:      # step 1
        author, position, commitment = anchor
        verifiable = key_form_record(author) is not None or (
            isinstance(keys, dict) and isinstance(author, str) and author in keys)
        test = "authenticated" if verifiable else "unauthenticated"
        checkpoint = position if position != OPENING_POSITION else None
        walk = _walk(cores, claimants, author, test, checkpoint, commitment)
        return single("authenticated" if verifiable else "unauthenticated", 1,
                      None if checkpoint else author, walk)
    openings = [cid for cid in claimants if cores[cid]["position"] == OPENING_POSITION
                and cores[cid]["signature"] != "invalid"]
    valid = sorted({cores[c]["actor"] for c in openings if cores[c]["signature"] == "valid"})
    other = sorted({cores[c]["actor"] for c in openings})
    if len(valid) == 1:         # step 2
        return single("authenticated", 2, valid[0],
                      _walk(cores, claimants, valid[0], "authenticated", None))
    if len(valid) > 1:          # step 3
        return contested(3, [_walk(cores, claimants, a, "authenticated", None) for a in valid])
    if len(other) == 1:         # step 4
        return single("unauthenticated", 4, other[0],
                      _walk(cores, claimants, other[0], "unauthenticated", None))
    if len(other) > 1:          # step 5
        return contested(5, [_walk(cores, claimants, a, "unauthenticated", None)
                             for a in other])
    # Step 6: candidates from every claimant that is not invalid (TRZ-ENV-097),
    # each walked from the lowest held position with (C, none) (TRZ-ENV-107).
    groups: dict = {}
    for cid in claimants:
        if cores[cid]["signature"] != "invalid":
            groups.setdefault(cores[cid]["actor"], []).append(cid)
    if not groups:
        for cid in claimants:
            cores[cid]["disposition"] = "invalid"
        return entry("none", 6, None), [], None
    signed = {a for a, cids in groups.items()
              if any(cores[c]["signature"] == "valid" for c in cids)}
    walks = {a: _walk(cores, claimants, a, "authenticated" if a in signed else "unauthenticated",
                      None) for a in sorted(groups)}
    # A candidate D subsumed by a candidate C is dropped (TRZ-ENV-099).
    kept = [d for d in sorted(groups)
            if not any(c != d and set(groups[d]) <= walks[c]["members"]
                       and not set(groups[c]) <= walks[d]["members"] for c in groups)]
    signed &= set(kept)
    if len(signed) == 1 or (not signed and len(kept) == 1):
        walk = walks[next(iter(signed)) if signed else kept[0]]
        return single("provisional", 6, walk["author"], walk)
    return contested(6, [walks[a] for a in kept])


def check_report(events: list, keys=None, anchors=None, writer_context=None) -> dict:
    """The check report of minor 3 (conformance.md, procedure `read`) for the
    events of a request, in request order: per copy its levels (a) and (b) and
    its canonical core; per canonical event its signature state, copies and
    disposition; per stream its authority and results, successions and forks
    included; and the `event_id` entries (TRZ-ENV-091-TRZ-ENV-096). The result
    does not depend on the order of the events (TRZ-ENV-080, TRZ-ENV-119),
    apart from the request indexes. Never raises on a malformed event: an
    event that is not well-formed has no core."""
    return _check_report(events, keys, anchors, writer_context)[0]


def _check_report(events: list, keys=None, anchors=None, writer_context=None):
    """The check report and, per stream, the walk whose results it states."""
    events = events if isinstance(events, list) else []
    copies, cores = _read_copies(events, keys)
    streams: dict = {}
    walks: dict = {}
    stated: dict = {}
    for stream in sorted({c["stream"] for c in cores.values() if c["stream"] is not None}):
        claimants = sorted(cid for cid, c in cores.items() if c["stream"] == stream)
        streams[stream], walks[stream], stated[stream] = _judge_stream(
            cores, claimants, _anchor_of(anchors, stream), keys)
    every_walk = [members for per_stream in walks.values() for members in per_stream]
    by_event_id: dict = {}
    for cid, core in cores.items():
        if core["signature"] != "invalid":
            by_event_id.setdefault(core["event_id"], []).append(cid)
    collisions = []
    for eid, cids in sorted(by_event_id.items()):
        if len(cids) < 2:
            continue
        collision = not any(set(cids) <= members for members in every_walk)
        held = {cores[c]["stream"] for c in cids}
        contested_stream = len(held) == 1 and None not in held \
            and streams[next(iter(held))]["authority"] == "contested"
        if not (collision or contested_stream):
            continue
        valid_by_actor: dict = {}
        for cid in cids:
            if cores[cid]["signature"] == "valid":
                valid_by_actor[cores[cid]["actor"]] = valid_by_actor.get(cores[cid]["actor"], 0) + 1
        collisions.append({
            "event_id": eid,
            "cores": [{"core": cid, "actor": cores[cid]["actor"],
                       "signature": cores[cid]["signature"], "copies": cores[cid]["copies"]}
                      for cid in sorted(cids)],
            "attributed_to": sorted(a for a, n in valid_by_actor.items() if n >= 2)})
    report_cores = {cid: {"event_id": c["event_id"], "actor": c["actor"],
                          "signature": c["signature"], "copies": c["copies"],
                          "disposition": c.get("disposition")}
                    for cid, c in cores.items()}
    report = {"events": copies, "cores": report_cores, "streams": streams,
              "id_collisions": collisions}
    if isinstance(writer_context, dict):
        for entry, event in zip(copies, events):
            entry["writer"] = writer_event_verdicts(event, writer_context)
        report["writer"] = writer_context_verdicts(writer_context)
    return report, stated, cores


# --- The writer result of a scenario (PROTOCOL.md §4.8 "Worked cases
# (writer)"; conformance.md §12, `writer_result`) ------------------------------
# A `standalone-stream` fixture can state the writer result of its events, as
# written one after the other in the order of `events`. Each write is judged
# against the events written before it, with the reader walk of the events
# written up to and including it for the succession facts (an admissible
# recovery, its successor and the replaced author, the incoming state of a
# position): a fact that a later write creates never excuses an earlier one.
WRITER_RESULT_CONFORMANT = "conformant"


def _writer_walk(events: list, index: int, keys, anchors):
    """The signature states of the history written up to and including the
    write at `index`, and the walk of its stream for the writer rules. The
    authority of the stream (its first author, member test, checkpoint and
    commitment) comes from the history written before the write, when that
    history judges the stream, so the write under test cannot change the
    author that the writer already knows, for example by adding a candidate.
    Returns `(cores, walk or None)`."""
    _, stated, now = _check_report(events[:index + 1], keys, anchors)
    cid = _check_report(events[index:index + 1], keys, anchors)[0]["events"][0]["core"]
    stream = now[cid]["stream"] if cid in now else None
    if stream is None:
        return now, None
    before = _check_report(events[:index], keys, anchors)[1].get(stream) if index else None
    if before is None:
        return now, stated.get(stream)
    claimants = sorted(c for c, core in now.items() if core["stream"] == stream)
    return now, _walk(now, claimants, before["author"], before["member_test"],
                      before["checkpoint"], before["commitment"])


def _signed_succession_breaks(now: dict, cid: str, others: list, walk) -> set:
    """The rules that a `valid` signature on a succession core makes apply,
    judged with the signature states `now` of the history written so far:
    TRZ-ENV-122 (the same key signed another succession at its position) and
    TRZ-ENV-121 (a commitment while one is in force)."""
    core = now[cid]
    breaks = set()
    if core["type"] != SUCCESSION_TYPE or core["signature"] != "valid":
        return breaks
    if core["position"] is not None and any(
            now[c]["type"] == SUCCESSION_TYPE and now[c]["signature"] == "valid"
            and now[c]["actor"] == core["actor"] and now[c]["stream"] == core["stream"]
            and now[c]["position"] == core["position"] for c in others):
        breaks.add("TRZ-ENV-122")
    incoming = walk["basis"].get(cid, {}).get("incoming", (None, None)) if walk else (None, None)
    if succession_form(core) == "commitment" and core["actor"] == incoming[0] \
            and incoming[1] is not None:
        breaks.add("TRZ-ENV-121")
    return breaks


def scenario_writer_result(events: list, keys=None, anchors=None):
    """`conformant`, or one entry `{"write": <index>, "breaks": [...]}` per write
    of `events` that breaks a writer rule: TRZ-ENV-073 and TRZ-ENV-051 (a
    different canonical core at a used position, except an admissible recovery
    (TRZ-ENV-123: "the recovery at p is not a re-emission and not a reuse of
    the position") and the successor positions of TRZ-ENV-129); TRZ-ENV-073
    alone for a used `event_id`, with TRZ-ENV-124 for the recovery and a later
    event of the successor; TRZ-ENV-128 for an event whose actor is not the
    author of its position, with TRZ-ENV-127 when that actor is no author of
    the walk yet; TRZ-ENV-129 for a successor's write in the epoch
    of an already written recovery that is not the next position after its
    last write there, forward or back;
    TRZ-ENV-121 (a commitment while one is in force) and TRZ-ENV-122 (one key
    signs two successions at one position). A copy of an earlier core is not
    a write of a new event (TRZ-ENV-077); a copy that first gives its core a
    `valid` signature is judged under TRZ-ENV-121 and TRZ-ENV-122 at its
    index. Never raises."""
    events = events if isinstance(events, list) else []
    report = _check_report(events, keys, anchors)[0]
    written: list = []
    state_of: dict = {}     # the signature state of each written core so far
    entries = []
    for index, copy in enumerate(report["events"]):
        cid = copy["core"]
        if cid is None:
            continue
        if cid in written:
            # A copy is no new write (TRZ-ENV-077), but a copy that first gives
            # its core a `valid` signature signs it then: the signature rules
            # are judged at this index, and earlier findings stay.
            if copy["signature"] != "valid" or state_of[cid] == "valid":
                continue
            now, walk = _writer_walk(events, index, keys, anchors)
            state_of[cid] = now[cid]["signature"]
            breaks = _signed_succession_breaks(now, cid, [c for c in written if c != cid],
                                               walk)
            if breaks:
                entries.append({"write": index, "breaks": sorted(breaks)})
            continue
        # The history written so far, this write included: its succession
        # facts and the signature state of each core at the time of this
        # write, so a copy written later never changes an earlier finding.
        now, walk = _writer_walk(events, index, keys, anchors)
        basis = walk["basis"] if walk is not None else {}
        recoveries = walk["recoveries"] if walk is not None else []
        core = now[cid]
        earlier = [now[c] for c in written]
        breaks = _signed_succession_breaks(now, cid, list(written), walk)
        written.append(cid)
        state_of[cid] = core["signature"]
        position = core["position"]
        own = basis.get(cid, {"incoming": (None, None), "recovery": False})
        successions = [(done, replaced) for done, to, replaced in recoveries
                       if to == core["actor"] and done < position]
        if any(e["event_id"] == core["event_id"] for e in earlier):
            breaks |= {"TRZ-ENV-073", "TRZ-ENV-124"} if own["recovery"] or successions \
                else {"TRZ-ENV-073"}
        used = [e for e in earlier if position is not None
                and e["stream"] == core["stream"] and e["position"] == position]
        same_epoch = [(done, replaced) for done, replaced in successions
                      if done[0] == position[0]]
        if used:
            by = {e["actor"] for e in used}
            if not (own["recovery"] or any(by == {replaced} for _, replaced in same_epoch)):
                breaks |= {"TRZ-ENV-051", "TRZ-ENV-073"}
        # TRZ-ENV-129: after an admissible recovery already written in this
        # epoch, the successor continues at p+1, p+2 and so on, whether the
        # write goes forward or back. The recovery itself is no continuation.
        continued = [done for done, to, _ in recoveries
                     if to == core["actor"] and position is not None
                     and done[0] == position[0]] if not own["recovery"] else []
        # TRZ-ENV-128: each event at its position carries the author of that
        # position (the effective author at a recovery position);
        # TRZ-ENV-127: a key that is no author of the walk yet continues the
        # stream only through an admissible succession. Judged on the walk of
        # the history written so far; a position after a fork or before a
        # checkpoint has no author to judge against.
        if "effective" in own and core["actor"] != own["effective"]:
            breaks.add("TRZ-ENV-128")
            if core["actor"] not in own["authors"]:
                breaks.add("TRZ-ENV-127")
        if continued:
            start = max(continued)
            last = max([start[1]] + [e["position"][1] for e in earlier
                                     if e["stream"] == core["stream"]
                                     and e["actor"] == core["actor"]
                                     and e["position"] is not None
                                     and e["position"][0] == start[0]
                                     and e["position"] >= start])
            if position[1] != last + 1:
                breaks.add("TRZ-ENV-129")
        if breaks:
            entries.append({"write": index, "breaks": sorted(breaks)})
    return entries or WRITER_RESULT_CONFORMANT


# --- Writer verdicts (conformance.md §12 "Writer verdicts", "The result report")
# The independent checker of a writer: the verdicts of one event's bytes, and
# the checks of a declared writer context. A check case (`standalone-check`)
# states the expected verdicts of fixed bytes; procedure `write` applies the
# same functions to the bytes that `write` returns.
WRITER_CHECK_ORDER = ("namespaces", "intent", "outside_format", "output", "standalone_rules",
                      "annotation", "version_suffix", "membership", "namespace")
WRITER_CONTEXT_KEYS = {"namespaces", "defines_types", "schema_minor"}
# The code that the specification names for a standalone rule; another broken
# rule is reported with its requirement identifier.
STANDALONE_RULE_CODES = {"TRZ-FAM-017": "json_domain_violation",
                         "TRZ-FAM-181": "application_type_invalid",
                         "TRZ-FAM-182": "application_type_invalid",
                         "TRZ-FAM-194": "exchange_only_type"}
# The minor that added each type to the catalog (§19): every other type of §5
# is in the catalog of every minor that a claim can state (2 or later).
CATALOG_ADDED = {"standalone.event": 2, "key.succession": 3}
WRITER_SUFFIX_RE = re.compile(r"v(?:[2-9][0-9]*|1[0-9]+)")
VERSION_SUFFIX_RE = re.compile(r"v[0-9]+")
NAMESPACE_RE = re.compile(rf"(?:{_APP_LABEL})(?:\.(?:{_APP_LABEL}))+")


def catalog_has(name: str, minor: int) -> bool:
    """Whether a protocol-type name is in the catalog of `minor`: the format and
    exchange-only types of §5, each from the minor that added it."""
    return _in(name, FORMAT_TYPES | EXCHANGE_ONLY_TYPES) and minor >= CATALOG_ADDED.get(name, 0)


def version_suffix_ok(etype: str) -> bool:
    """TRZ-FAM-236, TRZ-FAM-237: a name of two or more segments whose last
    segment is a version suffix has the writer form (2 or more, no leading
    zero). A name without a suffix passes."""
    segments = etype.split(":", 1)[1].split(".")
    if len(segments) < 2 or not VERSION_SUFFIX_RE.fullmatch(segments[-1]):
        return True
    return WRITER_SUFFIX_RE.fullmatch(segments[-1]) is not None


def _verdict(check: str, verdict: str, code=None, subject=None) -> dict:
    return {"check": check, "subject": subject, "verdict": verdict, "code": code}


def _sort_verdicts(entries: list) -> list:
    def subject_key(subject):
        return (0, "") if subject is None else (1, subject)
    return sorted(entries, key=lambda e: (WRITER_CHECK_ORDER.index(e["check"]),
                                          subject_key(e["subject"])))


def writer_context_problems(ctx) -> list[str]:
    """The shape of a `writer_context` (conformance.md, procedure `read`)."""
    if not isinstance(ctx, dict):
        return ["writer_context must be an object"]
    problems = [f"writer_context.{k} is not a member of the writer context"
                for k in sorted(set(ctx) - WRITER_CONTEXT_KEYS)]
    for key in ("namespaces", "defines_types"):
        if key in ctx and not (isinstance(ctx[key], list)
                               and all(isinstance(v, str) for v in ctx[key])):
            problems.append(f"writer_context.{key} must be an array of strings")
    if "schema_minor" in ctx and not (is_int(ctx["schema_minor"]) and ctx["schema_minor"] >= 2):
        problems.append("writer_context.schema_minor must be an integer of 2 or more "
                        "(TRZ-CNF-009)")
    return problems


def namespace_declaration_ok(namespace: str) -> bool:
    """A declared namespace forms a valid application type `<namespace>:a`."""
    return (NAMESPACE_RE.fullmatch(namespace) is not None
            and all(len(label) <= APP_LABEL_MAX for label in namespace.split("."))
            and len(namespace) <= APP_TYPE_MAX - 2)


def writer_context_verdicts(ctx: dict) -> list:
    """The checks of a declared writer context: `namespaces` (when declared),
    intent and `outside_format`, in report order."""
    entries = []
    if "namespaces" in ctx:
        declared = ctx["namespaces"]
        bad = sorted({ns for ns in declared if not namespace_declaration_ok(ns)})
        if not declared:
            entries.append(_verdict("namespaces", "fail", "namespace_declaration_invalid"))
        elif bad:
            entries += [_verdict("namespaces", "fail", "namespace_declaration_invalid", ns)
                        for ns in bad]
        else:
            entries.append(_verdict("namespaces", "pass"))
    if "defines_types" in ctx:
        bad = sorted({name for name in ctx["defines_types"] if ":" not in name})
        entries += [_verdict("intent", "fail", "reserved_type_name", name) for name in bad] \
            or [_verdict("intent", "pass")]
    else:
        entries.append(_verdict("intent", "not-evaluated", "missing_context"))
    entries.append(_verdict("outside_format", "not-evaluated", "outside_format"))
    return entries


def writer_event_verdicts(event, ctx: dict, checker_minor: int = CHECKER_MINOR) -> list:
    """The writer verdicts of one event's bytes (already parsed), under the
    writer context `ctx`, in report order. The controlling minor is the
    writer's `schema_minor`, else the checker's minor; the version-suffix check
    applies only when that minor is 3 or later."""
    minor = ctx.get("schema_minor", checker_minor)
    suffix = minor >= 3
    if not isinstance(event, dict):
        return [_verdict("output", "fail", "write_output_invalid")]
    # The standalone rules of the writer's catalog: at minor 2 the payload
    # schema of key.succession does not apply (TRZ-FAM-247, §19).
    problems = standalone_rule_problems(event, minor)
    if any(rid == "TRZ-FAM-017" for rid, _ in problems):
        undefined = ["annotation"] + (["version_suffix"] if suffix else []) \
            + ["membership", "namespace"]
        return _sort_verdicts([_verdict("standalone_rules", "fail", "json_domain_violation",
                                        "TRZ-FAM-017")]
                              + [_verdict(c, "not-evaluated", "members_undefined")
                                 for c in undefined])
    broken = sorted({rid for rid, _ in problems})
    entries = [_verdict("standalone_rules", "fail", STANDALONE_RULE_CODES.get(rid, rid), rid)
               for rid in broken] or [_verdict("standalone_rules", "pass")]
    annotated = any(k in PRODUCER_CORE_EXCLUDE for k in event)
    entries.append(_verdict("annotation", "fail", "annotation_written") if annotated
                   else _verdict("annotation", "pass"))
    etype = event.get("type")
    if not isinstance(etype, str):
        checks = (["version_suffix"] if suffix else []) + ["membership", "namespace"]
        entries += [_verdict(c, "not-evaluated", "no_type") for c in checks]
    elif ":" not in etype:
        if catalog_has(etype, minor):
            entries.append(_verdict("membership", "pass"))
        elif minor > checker_minor and not catalog_has(etype, checker_minor):
            entries.append(_verdict("membership", "not-evaluated", "catalog_too_old"))
        else:
            entries.append(_verdict("membership", "fail", "reserved_type_name"))
    elif is_application_type(etype):
        if suffix:
            entries.append(_verdict("version_suffix", "pass") if version_suffix_ok(etype)
                           else _verdict("version_suffix", "fail", "version_suffix_invalid"))
        entries.append(_verdict("membership", "pass"))
        if "namespaces" not in ctx:
            entries.append(_verdict("namespace", "not-evaluated", "missing_context"))
        elif etype.split(":", 1)[0] in ctx["namespaces"]:
            entries.append(_verdict("namespace", "pass"))
        else:
            entries.append(_verdict("namespace", "fail", "undeclared_namespace"))
    else:
        entries.append(_verdict("membership", "pass"))
        entries += [_verdict(c, "not-evaluated", "type_invalid")
                    for c in (["version_suffix"] if suffix else []) + ["namespace"]]
    return _sort_verdicts(entries)


# The checks of returned bytes that decide whether a write input is eligible
# (procedure `write`, "Eligibility"); intent is a check of the claim.
WRITE_ELIGIBILITY_CHECKS = {"standalone_rules", "annotation", "membership", "namespace",
                            "version_suffix"}
MINIMAL_WRITE_FIXTURE = "standalone-minimal-five-members-valid"
MINIMAL_WRITE_ID = "write-minimal-application-type"


def write_input(event: dict, claim: dict) -> dict:
    """The write input of a fixture (procedure `write`): its `input` without
    `sig`, with the namespace of an application type, and the `ext` key equal
    to it, replaced by the first namespace that the claim declares."""
    result = {k: v for k, v in event.items() if k != "sig"}
    declared = claim.get("namespaces")
    etype = result.get("type")
    if declared and is_application_type(etype):
        old, name = etype.split(":", 1)
        result["type"] = f"{declared[0]}:{name}"
        ext = result.get("ext")
        if isinstance(ext, dict) and old in ext:
            result["ext"] = {(declared[0] if k == old else k): v for k, v in ext.items()}
    return result


def minimal_write_input(minimal_fixture_input: dict, claim: dict) -> dict:
    """The minimal input: the five members with the type `<namespace>:a`."""
    declared = claim.get("namespaces")
    namespace = declared[0] if declared else "com.example"
    return {**{k: v for k, v in minimal_fixture_input.items() if k != "sig"},
            "type": f"{namespace}:a"}


def write_eligible(event: dict, claim: dict) -> bool:
    """No verdict of a check that depends on the input fails at the claimed
    minor; a `not-evaluated` verdict does not exclude an input."""
    return not any(e["verdict"] == "fail" and e["check"] in WRITE_ELIGIBILITY_CHECKS
                   for e in writer_event_verdicts(event, claim, claim["schema_minor"]))


def write_selection(fixtures: dict, candidates: list, claim: dict) -> dict:
    """The effective selection of a writer claim that passes its claim checks:
    `{fixture id: write input}` for each eligible candidate, plus the minimal
    input. The claim checks come first: when one fails, the selection is
    empty and no write runs."""
    if any(e["verdict"] == "fail" for e in writer_context_verdicts(claim)):
        return {}
    selection = {}
    for fid in candidates:
        built = write_input(fixtures[fid]["input"], claim)
        if write_eligible(built, claim):
            selection[fid] = built
    selection[MINIMAL_WRITE_ID] = minimal_write_input(fixtures[MINIMAL_WRITE_FIXTURE]["input"],
                                                      claim)
    return selection


def write_output_fails(output, claim: dict) -> bool:
    """Whether the bytes that `write` returned (parsed) fail the writer claim:
    a `fail` verdict of a check that applies to the claim. A `not-evaluated`
    verdict does not fail it: a claim that declares a context gets no
    `missing_context`, and the other reasons come with a failing standalone
    rule."""
    return any(e["verdict"] == "fail"
               for e in writer_event_verdicts(output, claim, claim["schema_minor"]))


def write_request(fixture_input: dict, claim: dict, label=None) -> dict:
    """The write request of procedure `write` for a fixture's input: the write
    input without `sig`, and the label of the test key that signs it, or null
    when the input has no `sig`. The harness resolves `label` from the
    fixture's `sig.key_id` ("Private keys are labels")."""
    signed = isinstance(fixture_input.get("sig"), dict)
    return {"event": write_input(fixture_input, claim), "sign": label if signed else None}


def write_passes(request: dict, output_text, claim: dict, fixture_sig=None,
                 key_record=None) -> bool:
    """Procedure `write`, "Pass", for the bytes that the writer command wrote
    (its text): one JSON object; the object without `sig` equals the request
    `event`; no `sig` when `sign` is null, else the closed container with the
    fixture's `alg` and `key_id` that verifies with `key_record`; and no
    failing writer verdict of a check that applies to the claim. Never
    raises."""
    try:
        output = loads_json_document(output_text) if isinstance(output_text, str) else None
    except (ValueError, TypeError, RecursionError):
        return False
    if not isinstance(output, dict) or write_output_fails(output, claim):
        return False
    if json_domain_problems(output):
        return False
    body = {k: v for k, v in output.items() if k != "sig"}
    if _jcs_or_none(body) != _jcs_or_none(request["event"]):
        return False
    sig = output.get("sig")
    if request["sign"] is None:
        return "sig" not in output
    if not (isinstance(sig, dict) and set(sig) == {"alg", "key_id", "value"}
            and isinstance(fixture_sig, dict) and sig["alg"] == fixture_sig.get("alg")
            and sig["key_id"] == fixture_sig.get("key_id") and key_record is not None):
        return False
    message = _signed_core_bytes(output)
    return message is not None and not KP.signature_problems(key_record, sig, message)


def validate_standalone_carriage(data: dict) -> list[str]:
    """A `"shape": "standalone-carriage"` fixture (conformance.md §12): the
    carrier is a valid full event apart from the carrier Phase B table; the
    broker's answer is the first failing row of that table (TRZ-FAM-222) under
    the broker's `alg` support; the inner signature gives the same result in the
    carried and in the standalone form (TRZ-ENV-039); and the carrier's own
    `sig`, when a `carrier_key` is stated, verifies over the carrier's core and
    is never the inner author's (TRZ-ENV-040)."""
    errs: list[str] = []
    carrier = data.get("input")
    if not (isinstance(carrier, dict) and carrier.get("type") == CARRIER_TYPE):
        return ["input must be a standalone.event carrier"]
    algs = data.get("broker_supported_algs", list(KP.ALGS))
    if not (isinstance(algs, list) and algs and all(_in(a, KP.ALGS) for a in algs)
            and KP.ED25519 in algs):
        return [f"broker_supported_algs must be a subset of {sorted(KP.ALGS)} with 'ed25519' "
                "(mandatory to implement, §17.2.4)"]
    table = set(f"({code}" for code in CARRIER_REFUSALS)
    generic = [e for e in validate_event(carrier) if not any(t in e for t in table)]
    for problem in generic:
        errs.append(f"the carrier fails a rule outside the carrier Phase B table: {problem}")
    refusal = carrier_refusal(carrier, tuple(algs))
    code = refusal[0] if refusal else None
    if data.get("expected") == "accept":
        if code is not None:
            errs.append(f"expected accept, recomputed {code!r}: {refusal[1]}")
    elif data.get("expected") == "reject":
        if data.get("reject_reason") != code:
            errs.append(f"reject_reason={data.get('reject_reason')!r}, recomputed "
                        f"{code or 'accept'!r} (the first failing row, TRZ-FAM-222)")
    else:
        errs.append(f"expected={data.get('expected')!r} must be accept or reject")
    inner = carrier.get("payload")
    recomputed = {"inner_signature": carriage_inner_signature(carrier)}
    if "carrier_key" in data:
        problems = KP.key_problems(data["carrier_key"])
        if problems:
            errs.append(f"carrier_key is not a usable KeyRecord: {problems}")
            return errs
        message = _signed_core_bytes(carrier)
        sig = carrier.get("sig")
        ok = message is not None and not KP.signature_problems(data["carrier_key"], sig, message)
        recomputed["carrier_signature"] = "valid" if ok else "invalid" if sig is not None else "unsigned"
        if isinstance(inner, dict) and isinstance(sig, dict) and isinstance(inner.get("sig"), dict) \
                and inner["sig"].get("value") == sig.get("value"):
            errs.append("the carrier's sig repeats the inner sig: it covers the carrier's core")
    _compare_outcome(data.get("outcome"), recomputed, errs)
    # The standalone form: the payload is verbatim a committed standalone
    # event, the complete object with any annotations and `sig` (JCS bytes),
    # and its signature gives the same result there (TRZ-ENV-039).
    ref = data.get("standalone_form")
    if ref is not None:
        ref_input = _STANDALONE_FORMS.get(ref) if isinstance(ref, str) else None
        ref_bytes = _event_bytes(ref_input)
        if ref_bytes is None:
            errs.append(f"standalone_form={ref!r} names no standalone-event fixture")
        elif _event_bytes(inner) != ref_bytes:
            errs.append(f"the payload is not the standalone event of {ref!r} verbatim")
        elif reader_outcome(ref_input)["signature"] != recomputed["inner_signature"]:
            errs.append("the inner signature gives a different result in the standalone form")
    return errs


def carriage_inner_signature(carrier: dict):
    """The level (b) result a reader establishes for the inner event of a
    carrier: the reader's result for the payload judged alone (TRZ-ENV-039), so
    no result for a payload that is not a well-formed event. The reader holds no
    pinned key here: a ULID inner actor is unverifiable."""
    inner = carrier.get("payload") if isinstance(carrier, dict) else None
    if not isinstance(inner, dict):
        return None
    # A reader of the checker's minor 3, whatever the carrier's minor: the
    # reader catalog is the reader claim's (TRZ-CNF-011), and the carried and
    # standalone forms give one result (TRZ-ENV-039). Only broker row 5 takes
    # the carrier's minor (TRZ-FAM-247).
    return reader_outcome(inner)["signature"]


# `standalone_form` references, filled from the corpus before carriage
# fixtures are judged (validate()).
_STANDALONE_FORMS: dict = {}


def standalone_fixture_problems(data: dict) -> list[str]:
    shape = data.get("shape")
    if data.get("category") != STANDALONE_CATEGORY:
        return [f"a {shape!r} fixture has category {STANDALONE_CATEGORY!r}"]
    if shape == STANDALONE_EVENT_SHAPE:
        return validate_standalone_event(data)
    if shape == STANDALONE_STREAM_SHAPE:
        return validate_standalone_stream(data)
    if shape == STANDALONE_CHECK_SHAPE:
        return validate_standalone_check(data)
    if shape == STANDALONE_CARRIED_SHAPE:
        return validate_standalone_carried(data)
    if shape == STANDALONE_RETENTION_SHAPE:
        return validate_standalone_retention(data)
    return validate_standalone_carriage(data)


def validate(repo_root: Path, stdout, stderr) -> int:
    files = fixture_files(repo_root)
    if not files:
        print(
            f"No fixtures found under {repo_root/'conformance'/'fixtures'}",
            file=stderr,
        )
        return 1

    errors: list[str] = []
    ids: dict[str, str] = {}
    matrices: list = []
    by_id: dict[str, dict] = {}
    per_category: dict[str, int] = {c: 0 for c in REQUIRED_CATEGORIES}
    requirement_ids = _http_requirement_ids(repo_root)
    transcript_cache: dict = {}
    # A carriage fixture may name the standalone-event fixture of its inner
    # event; it is judged after the whole corpus is read.
    _STANDALONE_FORMS.clear()
    carriages: list = []

    for path in files:
        rel = path.relative_to(repo_root).as_posix()
        try:
            data = load_fixture(path)
        except (json.JSONDecodeError, ValueError) as exc:
            errors.append(f"INVALID JSON: {rel}: {exc}")
            continue
        if not isinstance(data, dict):
            errors.append(f"NOT AN OBJECT: {rel}")
            continue
        repeated = repeated_name_problems(data)
        if repeated:
            errors.extend(f"REPEATED NAME: {rel}: {problem}" for problem in repeated)
            continue

        missing = REQUIRED_KEYS - data.keys()
        if missing:
            errors.append(f"MISSING KEYS: {rel}: {sorted(missing)}")

        fid = data.get("id")
        if isinstance(fid, str):
            by_id[fid] = data
            if fid in ids:
                errors.append(
                    f"DUPLICATE ID: {rel}: id {fid!r} also in {ids[fid]}"
                )
            else:
                ids[fid] = rel

        expected = data.get("expected")
        if expected not in EXPECTED_VOCAB:
            errors.append(
                f"BAD EXPECTED: {rel}: {expected!r} not in {sorted(EXPECTED_VOCAB)}"
            )

        category = data.get("category")
        if category not in REQUIRED_CATEGORIES:
            errors.append(
                f"BAD CATEGORY: {rel}: {category!r} not in "
                f"{sorted(REQUIRED_CATEGORIES)}"
            )
        else:
            per_category[category] += 1

        desc = data.get("description")
        if not isinstance(desc, str) or not desc.strip():
            errors.append(f"EMPTY DESCRIPTION: {rel}")

        # The three bridge shapes (conformance.md §8) are whole-request,
        # whole-projection and recovery-trace cases, not event-shaped inputs: they carry their own
        # recomputation instead of a single `input` envelope.
        shape = data.get("shape")
        if shape is not None and not _in(shape, FIXTURE_SHAPES):
            errors.append(f"BAD SHAPE: {rel}: {shape!r} not in {sorted(FIXTURE_SHAPES)}")
            continue
        if shape == "bridge-ingress":
            errors.extend(f"BRIDGE INGRESS: {rel}: {e}" for e in validate_bridge_ingress(data))
            continue
        if shape == "bridge-egress":
            errors.extend(f"BRIDGE EGRESS: {rel}: {e}" for e in validate_bridge_egress(data))
            continue
        if shape == "bridge-recovery":
            errors.extend(f"BRIDGE RECOVERY: {rel}: {e}" for e in validate_bridge_recovery(data))
            continue
        if shape == ENROLLMENT_SHAPE:
            errors.extend(f"ENROLLMENT: {rel}: {e}"
                          for e in validate_enrollment_transcript(data))
            continue
        if shape == REFUSAL_MATRIX_SHAPE:
            errors.extend(f"REFUSAL MATRIX: {rel}: {e}" for e in validate_refusal_matrix(data))
            matrices.append((rel, data))
            continue
        if shape == IDENTITY_REVISION_SHAPE:
            errors.extend(f"IDENTITY REVISION: {rel}: {e}"
                          for e in validate_identity_revision_trace(data))
            continue
        if shape == RESERVATION_RECOVERY_SHAPE:
            errors.extend(f"RESERVATION RECOVERY: {rel}: {e}"
                          for e in validate_reservation_recovery(data))
            continue
        if shape == DELIVERY_TRACE_SHAPE:
            errors.extend(f"DELIVERY TRACE: {rel}: {e}" for e in validate_delivery_trace(data))
            continue
        if shape == RECEIPTS_SHAPE:
            errors.extend(f"BROADCAST RECEIPTS: {rel}: {e}" for e in validate_broadcast_receipts(data))
            continue
        if shape == ER.EXPORT_TRACE_SHAPE:
            errors.extend(f"EXPORT RETENTION: {rel}: {e}"
                          for e in ER.validate_export_retention_trace(data, jcs))
            continue
        if shape == ER.REMOTE_PIN_SHAPE:
            errors.extend(f"REMOTE PIN COPY: {rel}: {e}" for e in ER.validate_remote_pin_copy(data))
            continue
        if shape == SEARCH_PROJECTION_SHAPE:
            errors.extend(f"SEARCH PROJECTION: {rel}: {e}"
                          for e in validate_search_projection(data))
            continue
        if shape == HTTP_SHAPE:
            errors.extend(f"HTTP BINDING: {rel}: {e}"
                          for e in validate_http_exchange(data, requirement_ids))
            continue
        if shape == HTTP_ENROLL_SHAPE:
            errors.extend(f"HTTP ENROLLMENT: {rel}: {e}"
                          for e in validate_http_enrollment(data, requirement_ids, repo_root,
                                                            transcript_cache))
            continue
        if shape in STANDALONE_SHAPES:
            if shape == STANDALONE_CARRIAGE_SHAPE:
                carriages.append((rel, data))
                continue
            errors.extend(f"STANDALONE: {rel}: {e}" for e in standalone_fixture_problems(data))
            if shape == STANDALONE_EVENT_SHAPE and isinstance(fid, str):
                form = _fixture_event(data, [])
                if isinstance(form, dict):
                    _STANDALONE_FORMS[fid] = form
            continue
        if category == STANDALONE_CATEGORY:
            errors.append(f"BAD SHAPE: {rel}: a `standalone` fixture is one of "
                          f"{sorted(STANDALONE_SHAPES)}")
            continue
        if category == "http-binding":
            errors.append(f"BAD SHAPE: {rel}: an `http-binding` fixture is an {HTTP_SHAPE!r} "
                          f"or an {HTTP_ENROLL_SHAPE!r}")
            continue
        if category == "search-projection":
            errors.append(f"BAD SHAPE: {rel}: a `search-projection` fixture is a "
                          f"{SEARCH_PROJECTION_SHAPE!r} (the projection is driven through its sources)")
            continue
        if category == "enrollment":
            errors.append(f"BAD SHAPE: {rel}: an `enrollment` fixture is a "
                          f"{ENROLLMENT_SHAPE!r} (enrollment is an exchange, not an event)")
            continue
        # A `signature` fixture names its refusal from the CLOSED profile
        # vocabulary of §17.2.4, and — when it carries a KeyRecord —
        # tools/signature_vectors.py proves that the profile really produces it.
        if category == "signature" and expected == "reject" \
                and not _in(data.get("reject_reason"), KP.SIG_REJECT_REASONS):
            errors.append(f"SIGNATURE REASON: {rel}: reject_reason "
                          f"{data.get('reject_reason')!r} is not one of "
                          f"{sorted(KP.SIG_REJECT_REASONS)}")
        if "key_record" in data and expected == "accept":
            errors.extend(f"KEY RECORD: {rel}: {m} ({c})"
                          for c, m in KP.key_problems(data["key_record"]))
        # Who may publish an authority-driven control event is DECIDED, not
        # asserted: a fixture states the attestation state it is judged under
        # (`attestations`, `authority_key`, `authority_actor_id`, `broker_time`)
        # and the validator recomputes Phase A and the authority (§17.2.3).
        if "attestations" in data:
            for candidate_event in event_inputs(data):
                found = authority_event_problems(data, candidate_event)
                declared = data.get("reject_reason") if expected == "reject" else None
                if declared is None and found:
                    errors.append(f"AUTHORITY: {rel}: {found[0]}")
                elif declared is not None and not any(problem.startswith(declared)
                                                      for problem in found):
                    errors.append(f"AUTHORITY: {rel}: expected {declared!r}, recomputed "
                                  f"{found or ['accept']}")

        # `input_text` is the envelope document as authored: it takes
        # precedence over `input` because a repeated member name cannot survive
        # a fixture value (the parser collapses it) — see the module
        # docstring.
        if "input_text" in data:
            if not isinstance(data["input_text"], str):
                errors.append(f"BAD INPUT_TEXT: {rel}: input_text must be the event document as a "
                              "JSON string")
                continue
            try:
                data = {**data, "input": loads_json_document(data["input_text"])}
            except (json.JSONDecodeError, ValueError) as exc:
                errors.append(f"INVALID INPUT_TEXT: {rel}: {exc}")
                continue

        # A fixture MAY supply the domain authority `KeyRecord` so the INNER
        # signature of a portable artifact (an `authority.attestation` payload,
        # a root-rotation `identity.revision` payload) is verified, not assumed.
        authority_key = data.get("authority_key")
        candidate = data.get("input")
        if data.get("grammar_reject") is True:
            # A reject fixture tagged grammar_reject must actually FAIL
            # validate_event — otherwise "repairing" the input while leaving
            # expected=reject would silently pass. This ties reject fixtures to
            # their claimed grammar defect.
            if not event_shaped(candidate):
                errors.append(f"GRAMMAR REJECT: {rel}: grammar_reject needs an event-shaped input")
            else:
                errs = validate_event(candidate, authority_key,
                                      authority_actor_id=data.get("authority_actor_id"))
                if not errs:
                    errors.append(
                        f"GRAMMAR REJECT NOT ENFORCED: {rel}: input passes validate_event "
                        "but the fixture claims a grammar reject"
                    )
                # The declared reject_reason must map to an actual validator error.
                token = REASON_TOKEN.get(data.get("reject_reason"))
                if token and not any(token in e for e in errs):
                    errors.append(
                        f"REJECT REASON MISMATCH: {rel}: no validator error matches "
                        f"reject_reason {data.get('reject_reason')!r} (expected token {token!r})"
                    )
                for err in carrier_reason_problems(candidate, data.get("reject_reason")):
                    errors.append(f"REJECT REASON MISMATCH: {rel}: {err}")
        else:
            # Every other event-shaped input must PASS the wire grammar and the
            # per-type schema: an accept case cannot declare a malformed ULID or
            # omit a type-required field, and a *semantic* outcome (dedup-noop,
            # a registry/epoch reject, ...) presupposes a well-formed event —
            # otherwise a grammar defect could hide behind a semantic reason.
            for ev in event_inputs(data):
                for err in validate_event(ev, authority_key,
                                            authority_actor_id=data.get("authority_actor_id")):
                    errors.append(f"EVENT SHAPE: {rel}: {err}")
            # A stream-identity `dedup-noop` is a REPLAY: the protocol answers
            # dedup-noop only to an `event_id` the acceptance index already
            # holds (§10.2) — a newly signed opener at the current epoch is
            # `stale`, not a no-op. The fixture must therefore state the prior
            # acceptance of exactly its input's event_id AND producer key, so
            # an implementation can derive the declared outcome.
            if category == "stream-identity" and expected == "dedup-noop":
                for err in check_replay_precondition(data):
                    errors.append(f"REPLAY PRECONDITION: {rel}: {err}")

    for rel, data in carriages:
        errors.extend(f"STANDALONE: {rel}: {e}" for e in standalone_fixture_problems(data))
    for category, count in per_category.items():
        if count == 0:
            errors.append(f"UNCOVERED CATEGORY: {category} has no fixture")
    errors.extend(f"EVENT TYPES: {e}" for e in event_type_problems(repo_root))
    for rel, matrix in matrices:
        errors.extend(f"REFUSAL MATRIX: {rel}: {e}"
                      for e in refusal_matrix_witness_problems(matrix, by_id))

    for err in errors:
        print(err, file=stderr)

    # Coverage ledger — printed last so the log ends by stating what is covered.
    print("", file=stdout)
    print(f"Conformance fixture coverage ({len(files)} fixtures):", file=stdout)
    for category in sorted(REQUIRED_CATEGORIES):
        print(f"  {category:18} {per_category[category]}", file=stdout)

    if errors:
        print(f"\n{len(errors)} fixture problem(s).", file=stderr)
        return 1
    print("\nAll conformance fixtures valid.", file=stdout)
    return 0


# --- The search projection (PROTOCOL.md §13.2, REFERENCE.md §13.2) ------
# The projection is a rebuildable derivative of FOUR durable sources — the log
# (retained bodies), the acceptance index (tombstones), the permanent stream
# reservations and the federation finalizer's rows — and holds exactly one of
# two field sets per event. The validator runs the projection's rules over the
# sources a fixture states and refuses any expected row, query answer or
# rebuild-equivalence claim the rules do not produce.
SP_SOURCE_KEYS = {"log", "acceptance_index", "stream_reservations", "federated_records"}
SP_ENVELOPE_TOP = ("stream_id", "stream_epoch", "producer_seq", "actor", "origin_domain", "origin_seq",
                   "recv_seq", "broker_time", "producer_time", "core_digest", "type", "priority",
                   "content_type", "subject", "correlation_id", "causation_id", "parent_id",
                   "conversation_id")
SP_ENVELOPE_CONTEXT = ("host_id", "harness", "service", "tool", "model", "external_type")
SP_ENVELOPE_ROUTING = ("scope", "target")
SP_ENVELOPE_ATTACHMENT = ("digest", "byte_length", "media_type")
SP_BODYLESS_SOURCED = ("event_id", "detail", "stream_id", "stream_epoch", "producer_seq", "core_digest",
                       "origin_seq", "broker_time", "origin_domain", "recv_seq")
SP_BODYLESS_LOCAL = SP_BODYLESS_SOURCED + ("actor_id", "host_id")
SP_ACCEPTANCE_KEYS = {"event_id", "stream_id", "stream_epoch", "producer_seq", "core_digest", "result",
                      "reason", "origin_seq", "broker_time"}
SP_ACTIONS = {"feed", "expire_body", "expire_acceptance", "reconcile", "rebuild", "query"}
SP_FILTERS = {"q", "type", "subject", "correlation_id", "stream_id", "actor", "origin_domain"}
SP_PRODUCER_KEY = ("stream_id", "stream_epoch", "producer_seq")


def sp_envelope_row(env: dict, fin: dict) -> dict:
    """The retained-envelope field set: the envelope members of PROTOCOL.md
    §13.3/§13.4 and nothing else — never `payload`, `attachment.locator`,
    `ext`, a signature or any other member. `recv_seq` is the one overlay: it
    is the RECEIVING domain's acceptance order, read from the event's finalizer
    row, never from the stored bytes — a sourced body is immutable and carries
    its upstream's own `recv_seq` annotation (REFERENCE.md §9.3, §14.2)."""
    row = {"event_id": env["event_id"], "detail": "envelope"}
    for k in SP_ENVELOPE_TOP:
        if k in env:
            row[k] = env[k]
    row["recv_seq"] = fin["recv_seq"]
    for member, allowed in (("routing", SP_ENVELOPE_ROUTING), ("context", SP_ENVELOPE_CONTEXT),
                            ("attachment", SP_ENVELOPE_ATTACHMENT)):
        part = env.get(member)
        if isinstance(part, dict):
            kept = {k: part[k] for k in allowed if k in part}
            if kept:
                row[member] = kept
    return row


def sp_bodyless_row(acc: dict, reservations: dict, finalized: dict, domain):
    """The body-less field set of an ACCEPTED acceptance row: the row's own
    members, the finalizer's origin and order columns (`origin_domain`,
    `recv_seq`), and — for a LOCAL event only — the actor and host of the
    permanent stream reservation. A sourced event's producer is not registered
    here, so its entry names no actor."""
    row = {"event_id": acc["event_id"], "detail": "body-less"}
    for k in ("stream_id", "stream_epoch", "producer_seq", "core_digest", "origin_seq", "broker_time"):
        row[k] = acc[k]
    fin = finalized[acc["event_id"]]
    row["origin_domain"], row["recv_seq"] = fin["origin_domain"], fin["recv_seq"]
    if fin["origin_domain"] == domain:
        res = reservations[acc["stream_id"]]
        row["actor_id"], row["host_id"] = res["actor_id"], res["host_id"]
    return row


def sp_rebuild(src: dict, domain) -> dict:
    """The two-source rebuild: an envelope row for every event whose body is
    retained (the log), a body-less row for every other event with an ACCEPTED
    acceptance row; a rejected row is not an event, and an event remembered by
    neither source is absent."""
    reservations = {r["stream_id"]: r for r in src["stream_reservations"]}
    finalized = {f["event_id"]: f for f in src["federated_records"]}
    rows = {}
    for env in src["log"]:
        rows[env["event_id"]] = sp_envelope_row(env, finalized[env["event_id"]])
    for acc in src["acceptance_index"]:
        if acc["event_id"] not in rows and acc["result"] == "accepted":
            rows[acc["event_id"]] = sp_bodyless_row(acc, reservations, finalized, domain)
    return rows


def sp_reconcile(rows: dict, src: dict, domain) -> dict:
    """Apply the retention boundary to the live projection: an envelope row
    whose body is gone is demoted to the body-less set while an accepted
    tombstone remains and removed when none does; a body-less row is removed
    once its tombstone is gone; an envelope row whose body remains is kept
    whatever became of the tombstone."""
    bodies = {e["event_id"] for e in src["log"]}
    accepted = {a["event_id"] for a in src["acceptance_index"] if a["result"] == "accepted"}
    rebuilt = sp_rebuild(src, domain)
    out = {}
    for eid, row in rows.items():
        if row["detail"] == "envelope" and eid in bodies:
            out[eid] = row
        elif eid in accepted:
            out[eid] = rebuilt[eid]
    return out


def sp_terms(row: dict) -> set:
    """The FTS terms of a row: the case-folded tokens of its metadata string
    values. A row holds no payload member, so no payload token can occur."""
    terms = set()

    def walk(v):
        if isinstance(v, str):
            terms.update(t for t in re.split(r"[^0-9a-z]+", v.lower()) if t)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)

    walk({k: v for k, v in row.items() if k != "detail"})
    return terms


def sp_matches(row: dict, flt: dict) -> bool:
    for k, v in flt.items():
        if k == "q":
            terms = sp_terms(row)
            if not all(any(t.startswith(w) for t in terms) for w in re.split(r"[^0-9a-z]+", v.lower()) if w):
                return False
        elif k == "actor":
            actor = row.get("actor")
            if v not in (actor.get("id") if isinstance(actor, dict) else None, row.get("actor_id")):
                return False
        elif row.get(k) != v:
            return False
    return True


def sp_source_problems(src, domain) -> list[str]:
    errs = []
    if not isinstance(src, dict) or set(src) != SP_SOURCE_KEYS \
            or not all(isinstance(src[k], list) for k in SP_SOURCE_KEYS):
        return [f"sources is {{{', '.join(sorted(SP_SOURCE_KEYS))}}}, each a list"]
    for env in src["log"]:
        if not isinstance(env, dict) or not isinstance(env.get("event_id"), str):
            return ["sources.log holds event envelopes"]
    ids = [e["event_id"] for e in src["log"]]
    if len(set(ids)) != len(ids):
        errs.append("sources.log holds one body per event_id")
    acc_by_id = {}
    for a in src["acceptance_index"]:
        if not isinstance(a, dict) or not {"event_id", "stream_id", "stream_epoch", "producer_seq", "core_digest",
                                           "result", "broker_time"} <= set(a) or set(a) - SP_ACCEPTANCE_KEYS:
            return errs + ["acceptance_index rows are {event_id, stream_id, stream_epoch, producer_seq, "
                           "core_digest, result, broker_time[, reason][, origin_seq]}"]
        if a["event_id"] in acc_by_id:
            errs.append(f"acceptance_index holds one row per event_id ({a['event_id']})")
        acc_by_id[a["event_id"]] = a
        if a["result"] == "accepted" and ("origin_seq" not in a or "reason" in a):
            errs.append(f"an accepted row sets origin_seq and no reason ({a['event_id']}; REFERENCE.md §9.3)")
        elif a["result"] == "rejected" and ("reason" not in a or "origin_seq" in a):
            errs.append(f"a rejected row sets reason and no origin_seq ({a['event_id']}; REFERENCE.md §9.3)")
        elif a["result"] not in ("accepted", "rejected"):
            errs.append(f"acceptance_index.result is accepted | rejected ({a['event_id']})")
    for env in src["log"]:
        eid = env["event_id"]
        for problem in validate_event(env):
            errs.append(f"log envelope {eid}: {problem}")
        acc = acc_by_id.get(eid)
        if acc is not None:
            if acc["result"] != "accepted":
                errs.append(f"{eid} has a body in the log and a rejected acceptance row: the log holds "
                            "accepted events only")
            else:
                for k in SP_PRODUCER_KEY + ("core_digest", "broker_time", "origin_seq"):
                    if env.get(k) != acc.get(k):
                        errs.append(f"{eid}: the log envelope and the acceptance row disagree on {k}")
    res_ids = [r.get("stream_id") for r in src["stream_reservations"]
               if isinstance(r, dict) and set(r) == {"stream_id", "actor_id", "host_id"}]
    if len(res_ids) != len(src["stream_reservations"]) or len(set(res_ids)) != len(res_ids):
        errs.append("stream_reservations are one {stream_id, actor_id, host_id} row per stream")
    fins = [f.get("event_id") for f in src["federated_records"]
            if isinstance(f, dict) and set(f) == {"event_id", "origin_domain", "recv_seq"}
            and isinstance(f.get("recv_seq"), int) and isinstance(f.get("origin_domain"), str)]
    if len(fins) != len(src["federated_records"]) or len(set(fins)) != len(fins):
        errs.append("federated_records are one {event_id, origin_domain, recv_seq} row per accepted event")
    if errs:
        return errs
    reservations = {r["stream_id"] for r in src["stream_reservations"]}
    fin_by_id = {f["event_id"]: f for f in src["federated_records"]}
    for env in src["log"]:
        if env["event_id"] not in fin_by_id:
            errs.append(f"{env['event_id']} has a body and no finalizer row: both finalizers commit one "
                        "federated_records row per accepted event (REFERENCE.md §14.2)")
    if len({f["recv_seq"] for f in src["federated_records"]}) != len(fin_by_id):
        errs.append("recv_seq is the dense LOCAL acceptance order: unique per finalizer row")
    for env in src["log"]:
        f = fin_by_id.get(env["event_id"])
        if f is not None and env.get("origin_domain") != f["origin_domain"]:
            errs.append(f"{env['event_id']}: the envelope's origin_domain is the finalizer row's")
    for eid, a in acc_by_id.items():
        if a["result"] != "accepted":
            continue
        f = fin_by_id.get(eid)
        if f is None:
            errs.append(f"{eid} is accepted and has no finalizer row: the body-less entry could not name "
                        "its origin domain and order")
        elif f["origin_domain"] == domain and a["stream_id"] not in reservations:
            errs.append(f"{eid} is a local accepted event whose stream {a['stream_id']} has no permanent "
                        "reservation: the body-less set could not name its actor and host (§3.3)")
    return errs


def sp_row_problems(rows: dict, domain=None) -> list[str]:
    """Closed field sets: an envelope row holds envelope members only, a
    body-less row the body-less members of its origin and nothing else."""
    errs = []
    for eid, row in rows.items():
        detail = row.get("detail")
        if detail == "envelope":
            allowed = {"event_id", "detail", *SP_ENVELOPE_TOP, "routing", "context", "attachment"}
            extra = set(row) - allowed
        elif detail == "body-less":
            extra = set(row) - set(SP_BODYLESS_LOCAL if "actor_id" in row else SP_BODYLESS_SOURCED)
        else:
            extra = {"detail"}
        if extra:
            errs.append(f"row {eid} holds members outside its field set: {sorted(extra)}")
        elif detail == "body-less" and domain is not None and ("actor_id" in row) != (row.get("origin_domain") == domain):
            errs.append(f"row {eid}: a body-less entry names an actor and host exactly when it is local")
    return errs


def validate_search_projection(data: dict) -> list[str]:
    errs = []
    if data.get("category") != "search-projection":
        errs.append("a search-projection fixture is a `search-projection` fixture")
    if data.get("expected") != "transition-valid":
        errs.append("expected is `transition-valid`: every step is recomputed below")
    domain = data.get("domain")
    if not nonempty_str(domain):
        errs.append("domain names this broker's domain")
    src = data.get("sources")
    problems = sp_source_problems(src, domain)
    if problems:
        return errs + problems
    witness = data.get("payload_witness", {})
    if not isinstance(witness, dict) or not all(nonempty_str(k) and nonempty_str(v) for k, v in witness.items()):
        return errs + ["payload_witness maps an event_id to a distinctive payload text"]
    encrypted = data.get("encrypted", [])
    if not isinstance(encrypted, list) or not all(isinstance(x, str) for x in encrypted):
        return errs + ["encrypted lists the event_ids whose payload is end-to-end encrypted"]
    by_id = {e["event_id"]: e for e in src["log"]}
    for eid, text in witness.items():
        env = by_id.get(eid)
        if env is None:
            errs.append(f"payload_witness names {eid}, which is not in sources.log")
        elif eid in encrypted:
            if text.lower() in json.dumps(env.get("payload")).lower():
                errs.append(f"{eid} is encrypted: its payload must not carry the witness text in the clear")
        elif text.lower() not in json.dumps(env.get("payload")).lower():
            errs.append(f"{eid} is plaintext: its payload must carry the witness text, or the fixture "
                        "does not test non-indexing")
    witness_tokens = {t for text in witness.values() for t in re.split(r"[^0-9a-z]+", text.lower()) if t}
    steps = data.get("steps")
    if not isinstance(steps, list) or not steps:
        return errs + ["steps is a non-empty list of {do, [event_id | filter], expect}"]
    src = json.loads(json.dumps(src))        # the steps mutate a copy
    live: dict = {}
    for n, step in enumerate(steps):
        where = f"steps[{n}]"
        if not isinstance(step, dict) or step.get("do") not in SP_ACTIONS:
            errs.append(f"{where}.do is one of {sorted(SP_ACTIONS)}")
            continue
        do, expect = step["do"], step.get("expect", {})
        if not isinstance(expect, dict):
            errs.append(f"{where}.expect is an object")
            continue
        if do in ("expire_body", "expire_acceptance"):
            eid = step.get("event_id")
            table = "log" if do == "expire_body" else "acceptance_index"
            if not any(r["event_id"] == eid for r in src[table]):
                errs.append(f"{where}: {eid} has no {table} entry to expire")
            src[table] = [r for r in src[table] if r["event_id"] != eid]
        elif do == "feed":
            rebuilt = sp_rebuild(src, domain)
            for env in src["log"]:
                live.setdefault(env["event_id"], rebuilt[env["event_id"]])
        elif do == "reconcile":
            live = sp_reconcile(live, src, domain)
        elif do == "rebuild":
            rebuilt = sp_rebuild(src, domain)
            same = rebuilt == live
            if expect.get("equals_live") is not same:
                errs.append(f"{where}: the rebuilt projection {'equals' if same else 'differs from'} the "
                            f"live one, expect.equals_live says {expect.get('equals_live')!r}")
            live = rebuilt
        elif do == "query":
            flt = step.get("filter")
            if not isinstance(flt, dict) or not flt or set(flt) - SP_FILTERS \
                    or not all(nonempty_str(v) for v in flt.values()):
                errs.append(f"{where}.filter is a non-empty {{{', '.join(sorted(SP_FILTERS))}}} object")
                continue
            found = sorted(eid for eid, row in live.items() if sp_matches(row, flt))
            if expect.get("found") != found:
                errs.append(f"{where}: the filter {flt} finds {found}, expect.found says {expect.get('found')!r}")
        if do != "query" and "found" in expect:
            errs.append(f"{where}: only a query step states expect.found")
        if "projection" in expect:
            stated = expect["projection"]
            if not isinstance(stated, list) or not all(isinstance(r, dict) and "event_id" in r for r in stated):
                errs.append(f"{where}.expect.projection is a list of rows")
            elif sorted(stated, key=lambda r: r["event_id"]) != sorted(live.values(), key=lambda r: r["event_id"]):
                errs.append(f"{where}: expect.projection differs from the projection after the step: "
                            f"{sorted(live)} computed")
        errs.extend(f"{where}: {p}" for p in sp_row_problems(live, domain))
        leaked = witness_tokens & set().union(*(sp_terms(r) for r in live.values())) if live else set()
        if leaked:
            errs.append(f"{where}: payload text {sorted(leaked)} is indexed — a payload is never indexed")
    return errs


def check_replay_precondition(data: dict) -> list[str]:
    """For a stream-identity dedup-noop fixture: `acceptance_index_before` must
    list an entry whose `event_id` and producer key `(stream_id, stream_epoch,
    producer_seq)` equal the input's — that entry is what makes the input a
    replay rather than a stale new opener (PROTOCOL.md §3.3, §10.2)."""
    errs: list[str] = []
    inputs = event_inputs(data)
    if len(inputs) != 1:
        return ["a dedup-noop replay fixture carries exactly one event input"]
    ev = inputs[0]
    index = data.get("acceptance_index_before")
    if not isinstance(index, list) or not index:
        return ["missing acceptance_index_before: a dedup-noop must name the prior "
                "acceptance of the replayed event_id (a new opener at the current "
                "epoch would be stale, not a no-op)"]
    key = ("event_id", "stream_id", "stream_epoch", "producer_seq")
    want = tuple(ev.get(k) for k in key)
    have = [tuple(e.get(k) for k in key) for e in index if isinstance(e, dict)]
    if want not in have:
        errs.append(
            f"acceptance_index_before holds no entry matching the input "
            f"(event_id, stream_id, stream_epoch, producer_seq)={want!r}"
        )
    return errs


def print_digests(repo_root: Path, stdout) -> int:
    """Recompute and print the retry-identity digest of every member of every
    bridge-ingress fixture: `<fixture> <request> member <i> (source, id) ->
    sha256:…`. This is how the `admitted_digest` values in the fixtures (the
    `prior` mapping rows) are produced, so they are reproducible rather than
    hand-written — a fixture claiming an exact retry with a wrong digest fails
    `make check-fixtures`."""
    for path in fixture_files(repo_root):
        try:
            data = load_fixture(path)
        except (json.JSONDecodeError, ValueError):
            continue
        if not isinstance(data, dict) or data.get("shape") != "bridge-ingress":
            continue
        policy = data.get("policy")
        if not isinstance(policy, dict):
            continue
        requests = [("request", data["request"])] if isinstance(data.get("request"), dict) else [
            (f"arrivals[{n}]", a["request"]) for n, a in enumerate(data.get("arrivals") or [])
            if isinstance(a, dict) and isinstance(a.get("request"), dict)]
        for label, request in requests:
            body = request.get("body")
            members = body if isinstance(body, list) else [body]
            for i, member in enumerate(members):
                if not isinstance(member, dict):
                    continue
                code, cand = ingress_candidate(policy, member)
                detail = cand["digest"] if cand else f"<{code}>"
                key = cand["key"] if cand else (member.get("source"), member.get("id"))
                print(f"{data.get('id')}  {label} member {i}  {key}  {detail}", file=stdout)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", default=str(REPO_ROOT))
    parser.add_argument("--print-digests", action="store_true",
                        help="print every bridge-ingress member's retry-identity digest and exit")
    args = parser.parse_args(argv)
    root = Path(args.repo_root).resolve()
    if args.print_digests:
        return print_digests(root, sys.stdout)
    return validate(root, sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())

"""Unit tests for the conformance-fixture validator (tools/validate_fixtures.py).

These lock in that the validator rejects malformed inputs —
wrong JSON types, out-of-range integers, both body forms, bad ID grammar, missing
signatures, and bad enums — and the actor-model grammar: the closed
per-kind `context`, the routing matrix, the retired-name list, the always-signed
control events, allowed types per kind, and payload/content_type coherence — so
an accept fixture cannot smuggle an invalid event past CI, and the whole corpus
stays valid.
"""

from __future__ import annotations

import collections
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import key_profiles as KP  # noqa: E402
import validate_fixtures as V  # noqa: E402
import enrollment_vectors as EV  # noqa: E402

A = "01JADZAGENTAKM4P6R8S0V2W4X"
B = "01JADZAGENTBKM4P6R8S0V2W4Y"
HU = "01JADZHMANAKM4P6R8S0V2W4X1"
SV = "01JADZSRVCAKM4P6R8S0V2W4X2"
DV = "01JADZDVCEAKM4P6R8S0V2W4X4"
S = "01JADZSTRMAKM4P6R8S0V2W4XQ"
H = "01JADZH0STAKM4P6R8S0V2W4XR"
REV = "01JADZREVMD4P6R8S0V2W4XYZ2"
UUID7 = "017f22e2-79b0-7cc3-98c4-dc0c0c07398f"
# A real KeyRecord (§17.2.4). `key_id` is content-derived, so a rotation key can
# never be a placeholder string: the validator recomputes it from {alg, public_key}.
PUBKEY = "TLWr9q15-_WrvMr8wmnYXNJlHtS4hbWGnyQa7fCluik"   # tools/signature_vectors.py PRODUCER_SEED
KEY_RECORD = KP.key_record(KP.ED25519, KP.b64u_decode(PUBKEY))
KEY_ID = KEY_RECORD["key_id"]
# `sig.key_id` is the content-derived key_id of the signing KeyRecord (§4.3,
# §17.2.4) — never a per-principal label.
SIG = {"alg": "ed25519", "key_id": KEY_ID, "value": "v"}

AGENT_CTX = {"host_id": H, "harness": "claude", "runtime_revision": REV}
HUMAN_CTX = {"host_id": H, "tool": "trenza-cli"}
SERVICE_CTX = {"host_id": H, "service": "control-plane"}
DEVICE_CTX = {"host_id": H}


def base(**over):
    e = {
        "event_id": "01JADZ8Q2K7B9V6X0M3F5R8T2C", "schema": "trenza.event",
        "schema_major": 1, "schema_minor": 0, "type": "message",
        "actor": {"kind": "agent", "id": A}, "stream_id": S, "stream_epoch": 1,
        "producer_seq": 2, "producer_time": "2026-09-04T18:20:05.120Z",
        "context": dict(AGENT_CTX), "routing": {"scope": "host"},
        "content_type": "text/plain", "payload": "hi",
    }
    e.update(over)
    return e


def as_kind(kind, ctx, **over):
    ids = {"agent": A, "human": HU, "service": SV, "device": DV}
    return base(actor={"kind": kind, "id": ids[kind]}, context=dict(ctx), **over)


def stream_start(**over):
    e = base(type="stream.start", producer_seq=1, content_type="application/json",
             payload={"store_label": "default", "protocol_capabilities": ["v1"]}, sig=SIG)
    e.update(over)
    return e


def errs_with(token, event):
    return [x for x in V.validate_event(event) if token in x]


# --- The checks of the envelope ------

def test_valid_event_passes():
    assert V.validate_event(base()) == []


def test_missing_common_field_caught():
    for k in ("actor", "stream_id", "stream_epoch", "context"):
        e = base()
        del e[k]
        assert any(k in x for x in V.validate_event(e)), k


def test_wrong_types_caught():
    assert V.validate_event(base(schema_major="1"))
    assert V.validate_event(base(stream_epoch="1"))
    assert V.validate_event(base(stream_epoch=0))
    assert V.validate_event(base(producer_seq=-1))
    assert V.validate_event(base(producer_seq=0))
    assert V.validate_event(base(content_type=5))
    assert V.validate_event(base(schema="other.event"))


def test_bool_is_not_int():
    # A JSON boolean is not a valid integer for schema_major.
    assert V.validate_event(base(schema_major=True))


def test_bad_time_and_routing_caught():
    assert V.validate_event(base(producer_time="not-a-time"))
    assert V.validate_event(base(routing={"scope": "nope"}))
    assert V.validate_event(base(routing="oops"))


def test_both_body_caught():
    assert any("both" in x for x in V.validate_event(base(attachment={"digest": {}})))


def test_id_grammar_is_ulid_only():
    # Every identity field is ULID-only: no field accepts a UUIDv7.
    assert V.UUID_OK_FIELDS == ()
    assert V.validate_event(base(stream_id=UUID7))
    assert V.validate_event(base(event_id="01J9Z0A0AGENTCLAUDE0000001"))  # has L/U
    assert errs_with("actor.id", base(actor={"kind": "agent", "id": "not-a-ulid"}))
    uuid_errs = errs_with("actor.id", base(actor={"kind": "agent", "id": UUID7}))
    assert uuid_errs and any("UUIDv7" in x for x in uuid_errs)


def test_bad_enum_caught():
    e = base(type="presence", payload={"state": "sleeping"}, content_type="application/json")
    assert any("state" in x for x in V.validate_event(e))


def test_unsigned_identity_revision_caught():
    e = base(type="identity.revision", content_type="application/json",
             payload={"actor_id": A, "key_epoch": 2, "new_key": KEY_RECORD, "authority": "self"})
    assert any("sig" in x for x in V.validate_event(e))


def test_identity_revision_exactly_one_op_and_actor_id():
    neither = base(type="identity.revision", content_type="application/json", sig=SIG,
                   payload={"actor_id": A, "key_epoch": 2, "authority": "self"})
    both = base(type="identity.revision", content_type="application/json", sig=SIG,
                payload={"actor_id": A, "key_epoch": 2, "new_key": KEY_RECORD, "revoked": True, "authority": "self"})
    assert any("exactly one" in x for x in V.validate_event(neither))
    assert any("exactly one" in x for x in V.validate_event(both))
    ok = base(type="identity.revision", content_type="application/json", sig=SIG,
              payload={"actor_id": A, "key_epoch": 2, "new_key": KEY_RECORD, "authority": "self"})
    assert V.validate_event(ok) == []
    # The subject is `actor_id` (a ULID); the retired `agent_id` payload key no longer satisfies it.
    old = base(type="identity.revision", content_type="application/json", sig=SIG,
               payload={"agent_id": A, "key_epoch": 2, "new_key": KEY_RECORD, "authority": "self"})
    assert any("actor_id" in x for x in V.validate_event(old))
    bad = base(type="identity.revision", content_type="application/json", sig=SIG,
               payload={"actor_id": UUID7, "key_epoch": 2, "new_key": KEY_RECORD, "authority": "self"})
    assert any("actor_id must be a ULID" in x for x in V.validate_event(bad))


def test_answer_requires_causation():
    e = base(type="answer", content_type="application/json", payload={"text": "yes"})
    assert any("causation_id" in x for x in V.validate_event(e))


def test_higher_major_rejected():
    assert any("schema_major" in x for x in V.validate_event(base(schema_major=2)))


def test_unknown_minor_type_preserved():
    # An unknown type at schema_major 1 is a minor extension: preserved (§19).
    assert V.validate_event(base(type="reaction.super", schema_minor=1)) == []


def test_optional_field_ranges():
    assert V.validate_event(base(priority=99))
    assert V.validate_event(base(content_encoding="lzma"))
    assert V.validate_event(base(retention_class="forever"))


def test_attachment_shape():
    e = base(attachment={"digest": "x"})
    del e["payload"]
    assert any("attachment" in x for x in V.validate_event(e))


def test_progress_and_ack_payload_ranges():
    assert V.validate_event(base(type="progress", content_type="application/json",
                                 payload={"fraction": 5}))
    assert V.validate_event(base(type="ack", content_type="application/json",
                                 payload={"acked_event_id": "not-ulid", "state": "processed"}))


# --- Retired names are rejected, never preserved --------------------------

def test_retired_top_level_fields_rejected():
    for name in ("agent_id", "session_id", "session_epoch", "harness", "runner_id", "runtime_revision"):
        assert errs_with("retired field", base(**{name: "x"})), name
    assert set(V.RETIRED_FIELDS) == {"agent_id", "session_id", "session_epoch", "harness",
                                     "runner_id", "runtime_revision"}
    # Preserve-unknown still applies to a non-core, non-retired name.
    assert V.validate_event(base(ext={"x": {"y": 1}})) == []
    assert V.validate_event(base(vendor_hint="z")) == []


def test_retired_types_and_scope_rejected():
    for old in ("session.start", "session.end", "session.meta"):
        assert errs_with("retired type", base(type=old, producer_seq=2)), old
    assert V.validate_event(base(type="stream.meta", content_type="application/json",
                                 payload={"account_alias": "team-a"})) == []
    assert errs_with("retired scope", base(routing={"scope": "runner"}))
    assert V.validate_event(base(routing={"scope": "host"})) == []


# --- actor {kind, id} -----------------------------------------------------

def test_actor_shape():
    assert errs_with("actor.kind", base(actor={"id": A}))
    assert errs_with("actor.kind", base(actor={"kind": "robot", "id": A}))
    assert errs_with("actor.id", base(actor={"kind": "agent"}))
    assert errs_with("actor", base(actor="agent:" + A))
    for kind, ctx in (("human", HUMAN_CTX), ("service", SERVICE_CTX), ("device", DEVICE_CTX)):
        assert V.validate_event(as_kind(kind, ctx)) == [], kind


# --- Closed per-kind context ----------------------------------------------

def test_context_required_fields_per_kind():
    assert errs_with("host_id", base(context={"harness": "claude", "runtime_revision": REV}))
    assert errs_with("harness", base(context={"host_id": H, "runtime_revision": REV}))
    assert errs_with("runtime_revision", base(context={"host_id": H, "harness": "claude"}))
    assert errs_with("tool", as_kind("human", {"host_id": H}))
    assert errs_with("service", as_kind("service", {"host_id": H}))
    assert errs_with("context", base(context="claude"))


def test_context_is_closed():
    assert errs_with("unknown context field", base(context={**AGENT_CTX, "shell": "bash"}))
    assert errs_with("unknown context field", as_kind("device", {"host_id": H, "harness": "x"}))
    # Every declared optional is accepted. The service bridge-only fields are NOT
    # static optionals: on a non-external service event they are rejected — they
    # are present iff the event is external.* (see test_external_family_boundary).
    assert V.validate_event(base(context={**AGENT_CTX, "account_alias": "team-a"})) == []
    assert V.validate_event(as_kind("human", {**HUMAN_CTX, "tool_version": "0.1"})) == []
    assert V.validate_event(as_kind("service", {**SERVICE_CTX, "service_version": "1"})) == []
    for bf in ("source_policy", "time_source", "external_type", "data_content_type"):
        assert errs_with("bridge-only field", as_kind("service", {**SERVICE_CTX, bf: "x"})), bf
    assert V.validate_event(as_kind("device", {**DEVICE_CTX, "model": "m", "firmware": "f"})) == []


def test_runtime_revision_only_in_agent_context():
    for kind, ctx in (("human", HUMAN_CTX), ("service", SERVICE_CTX), ("device", DEVICE_CTX)):
        errs = errs_with("only in the agent context", as_kind(kind, {**ctx, "runtime_revision": REV}))
        assert errs, kind
        # Reported once as the specific rule, not again as an unknown field.
        assert not errs_with("unknown context field", as_kind(kind, {**ctx, "runtime_revision": REV}))


def test_context_value_shapes():
    assert errs_with("context.host_id", base(context={**AGENT_CTX, "host_id": UUID7}))
    assert errs_with("context.runtime_revision", base(context={**AGENT_CTX, "runtime_revision": "rev-1"}))
    assert errs_with("context.harness", base(context={**AGENT_CTX, "harness": ""}))
    assert errs_with("context.tool", as_kind("human", {"host_id": H, "tool": 7}))


# --- on_behalf_of ---------------------------------------------------------

def test_on_behalf_of_grammar():
    # id: a ULID for an enrolled principal, or an absolute RFC 3986 URI (any scheme,
    # not only `scheme://`) for an external one.
    ok = as_kind("service", SERVICE_CTX, on_behalf_of={"kind": "device", "id": DV})
    assert V.validate_event(ok) == []
    for good in ("https://hub.example.test/users/jose", "urn:isbn:0", "mailto:jose@example.test",
                 "https://h.test/p?q=1&r=2", "https://h.test/%20path",
                 "https://user:pass@host.test:8080/p", "https://host.test:65535/p"):
        uri = as_kind("service", SERVICE_CTX, on_behalf_of={"kind": "human", "id": good})
        assert V.validate_event(uri) == [], good
    # The closed RFC 3986 absolute-URI profile is enforced by component:
    # a fragment, a malformed percent-escape, any
    # IP-literal `[ … ]` authority, more than one userinfo `@`, a non-decimal
    # port, and a multi-colon authority are all rejected.
    for bad in ("jose", "no scheme here", UUID7, "https:", ":nope", 42,
                "http:#fragment", "https://h.test/p#frag", "x:%ZZ", "s:%2", "urn:a b",
                "http://[", "http://[:::]", "https://exa[mple.test/x", "urn:[", "https://[::1]/x",
                "https://example.test:abc/path", "https://user@@example.test/path",
                "https://example.test:1:2/path"):
        assert errs_with("on_behalf_of.id", as_kind("service", SERVICE_CTX,
                                                      on_behalf_of={"kind": "human", "id": bad})), bad
    assert errs_with("delegated agent", as_kind("service", SERVICE_CTX,
                                                  on_behalf_of={"kind": "agent", "id": A}))
    # Closed object: any member beyond {kind, id} is malformed.
    assert errs_with("unknown on_behalf_of field", as_kind(
        "service", SERVICE_CTX, on_behalf_of={"kind": "device", "id": DV, "role": "sensor"}))
    assert errs_with("on_behalf_of.kind", as_kind("service", SERVICE_CTX,
                                                    on_behalf_of={"kind": "robot", "id": DV}))
    assert errs_with("on_behalf_of", as_kind("service", SERVICE_CTX, on_behalf_of=DV))


# --- Discriminator fields are total over JSON (no TypeError) --------------

def test_no_typeerror_on_malformed_discriminator_types():
    # Every field that reaches a set/dict membership test must tolerate an
    # unhashable (list/object) or otherwise wrong-typed JSON value and produce a
    # normal validation error, never `TypeError: unhashable type`.
    # Feed array/object/null/numeric/bool at each discriminator.
    junk = [["x"], {"k": "v"}, None, 7, True]
    for bad in junk:
        # actor.kind (and the actor_kind() helper used by context + type-per-kind)
        assert isinstance(V.validate_event(base(actor={"kind": bad, "id": A})), list)
        # on_behalf_of.kind
        assert isinstance(V.validate_event(base(on_behalf_of={"kind": bad, "id": A})), list)
        # routing.scope and routing.target.kind
        assert isinstance(V.validate_event(base(routing={"scope": bad})), list)
        assert isinstance(V.validate_event(base(routing={"scope": "direct", "target": {"kind": bad, "id": A}})), list)
        # type (the whole per-type dispatch)
        assert isinstance(V.validate_event(base(type=bad)), list)
        # optional envelope enums
        assert isinstance(V.validate_event(base(content_encoding=bad)), list)
        assert isinstance(V.validate_event(base(retention_class=bad)), list)
        # a payload enum value (presence.state)
        assert isinstance(V.validate_event(base(type="presence", content_type="application/json",
                                                payload={"state": bad})), list)
        # on_behalf_of.id itself (is_abs_uri must not raise on a non-string)
        assert isinstance(V.validate_event(base(on_behalf_of={"kind": "human", "id": bad})), list)
    # And each still flags the malformed field rather than passing silently.
    assert errs_with("actor.kind", base(actor={"kind": ["agent"], "id": A}))
    assert errs_with("on_behalf_of.kind", base(on_behalf_of={"kind": ["human"], "id": A}))
    assert errs_with("routing.scope", base(routing={"scope": ["host"]}))
    assert errs_with("type", base(type=["message"]))


# --- The closed routing matrix -------------------------------------------

def test_targeted_scopes_require_a_legal_target():
    assert errs_with("requires a target", base(routing={"scope": "direct"}))
    assert errs_with("requires a target", base(routing={"scope": "group"}))
    assert V.validate_event(base(routing={"scope": "direct", "target": {"kind": "actor", "id": B}})) == []
    assert V.validate_event(base(routing={"scope": "direct", "target": {"kind": "stream", "id": S}})) == []
    assert V.validate_event(base(routing={"scope": "group", "target": {"kind": "group", "id": "pod-7"}})) == []
    # Per-scope legality: a group target on direct, an actor target on group.
    assert errs_with("target.kind", base(routing={"scope": "direct", "target": {"kind": "group", "id": "g"}}))
    assert errs_with("target.kind", base(routing={"scope": "group", "target": {"kind": "actor", "id": B}}))
    # The principal's kind is never an address; the old agent|session|scope kinds are gone.
    for kind in ("human", "agent", "session", "scope"):
        assert errs_with("target.kind", base(routing={"scope": "direct", "target": {"kind": kind, "id": B}})), kind
    assert errs_with("routing.target.id (actor)", base(routing={"scope": "direct",
                                                                 "target": {"kind": "actor", "id": UUID7}}))
    assert errs_with("routing.target.id (group)", base(routing={"scope": "group",
                                                                 "target": {"kind": "group", "id": ""}}))


def test_broadcast_scopes_forbid_a_target():
    for scope in ("host", "domain", "federated"):
        assert V.validate_event(base(routing={"scope": scope})) == [], scope
        assert errs_with("broadcast scope", base(routing={"scope": scope,
                                                          "target": {"kind": "actor", "id": B}})), scope


# --- stream.* and group.membership ----------------------------------------

def test_control_events_are_always_signed():
    unsigned = {
        "stream.start": stream_start(sig=None),
        "stream.end": base(type="stream.end", content_type="application/json", payload={"reason": "done"}),
        "identity.revision": base(type="identity.revision", content_type="application/json",
                                  payload={"actor_id": A, "key_epoch": 2, "new_key": KEY_RECORD, "authority": "self"}),
        "group.membership": base(type="group.membership", content_type="application/json",
                                 payload={"group": "g", "actor_id": B, "op": "join"}),
    }
    for t, e in unsigned.items():
        e.pop("sig", None)
        assert errs_with("always-signed control event", e), t
        e["sig"] = SIG
        assert V.validate_event(e) == [], t
    # An ordinary data event does not require a signature.
    assert V.validate_event(base()) == []
    assert V.validate_event(base(type="stream.meta", content_type="application/json",
                                 payload={"protocol_capabilities": ["v1"]})) == []


def test_stream_start_payload_rules():
    assert V.validate_event(stream_start()) == []
    for dup in ("host_id", "stream_epoch", "harness", "runner_id", "start_time"):
        e = stream_start(payload={"store_label": "default", "protocol_capabilities": ["v1"], dup: "x"})
        assert errs_with("duplicates the envelope", e), dup
    # The payload is CLOSED: any key beyond
    # {store_label, protocol_capabilities} is rejected — the broker never trusts a
    # client-declared last_seq. Named envelope-duplicates keep their own reason.
    for extra in ("last_seq", "start_seq", "whatever"):
        e = stream_start(payload={"store_label": "default", "protocol_capabilities": ["v1"], extra: 1})
        assert errs_with("closed stream.start", e), extra
    assert errs_with("store_label", stream_start(payload={"protocol_capabilities": ["v1"]}))
    assert errs_with("protocol_capabilities", stream_start(payload={"store_label": "default"}))
    assert errs_with("protocol_capabilities", stream_start(payload={"store_label": "default",
                                                                    "protocol_capabilities": "v1"}))


def test_store_label_grammar():
    for ok in ("default", "work-a", "a.b_c~d", "x" * 64):
        e = stream_start(payload={"store_label": ok, "protocol_capabilities": ["v1"]})
        assert V.validate_event(e) == [], ok
    for bad in ("/home/user/.trenza/store", "C:\\store", "x" * 65, "", "with space", "ünïcode", 7):
        e = stream_start(payload={"store_label": bad, "protocol_capabilities": ["v1"]})
        assert errs_with("store_label", e), bad
    path_errs = errs_with("store_label", stream_start(payload={"store_label": "/tmp/s", "protocol_capabilities": ["v1"]}))
    assert any("filesystem path" in x for x in path_errs)


def test_epoch_position_of_stream_start():
    # The stream.start that opens an epoch is producer_seq = 1; data starts at 2.
    assert errs_with("opens its epoch at producer_seq = 1", stream_start(producer_seq=2))
    assert V.validate_event(stream_start(stream_epoch=4)) == []
    assert errs_with("data starts at producer_seq = 2", base(producer_seq=1))
    assert errs_with("data starts at producer_seq = 2", base(type="stream.end", producer_seq=1,
                                                             content_type="application/json",
                                                             payload={}, sig=SIG))


def test_stream_end_and_meta_payloads():
    end = base(type="stream.end", content_type="application/json", sig=SIG,
               payload={"reason": "done", "retire": True, "stream_id": S})
    assert V.validate_event(end) == []
    assert V.validate_event(base(type="stream.end", content_type="application/json", sig=SIG,
                                 payload={})) == []  # an empty object is a valid stream.end body
    assert errs_with("retire", base(type="stream.end", content_type="application/json", sig=SIG,
                                    payload={"retire": "yes"}))
    # stream.end MUST carry an OBJECT payload: a non-object
    # payload and an attachment-only body both reject.
    assert errs_with("stream.end payload must be a JSON object",
                     base(type="stream.end", content_type="text/plain", payload="bye", sig=SIG))
    attach_only = base(type="stream.end", content_type="application/json", sig=SIG,
                       attachment={"digest": {"alg": "sha256", "value": "x"}, "byte_length": 1,
                                   "media_type": "application/json"})
    attach_only.pop("payload", None)
    assert errs_with("stream.end payload must be a JSON object", attach_only)
    assert errs_with("stream_id", base(type="stream.end", content_type="application/json", sig=SIG,
                                       payload={"stream_id": UUID7}))
    meta = base(type="stream.meta", content_type="application/json",
                payload={"protocol_capabilities": ["v1", "sig"], "account_alias": "team-a"})
    assert V.validate_event(meta) == []
    assert errs_with("not revisable metadata", base(type="stream.meta", content_type="application/json",
                                                    payload={"harness": "claude"}))
    assert errs_with("at least one", base(type="stream.meta", content_type="application/json",
                                          payload={}))
    assert errs_with("stream.meta payload", base(type="stream.meta", content_type="application/json",
                                                 payload="x"))


def test_group_membership_payload():
    ok = base(type="group.membership", content_type="application/json", sig=SIG,
              payload={"group": "pod-7", "actor_id": B, "op": "leave"})
    assert V.validate_event(ok) == []
    assert errs_with("op", base(type="group.membership", content_type="application/json", sig=SIG,
                                payload={"group": "pod-7", "actor_id": B, "op": "kick"}))
    assert errs_with("actor_id", base(type="group.membership", content_type="application/json", sig=SIG,
                                      payload={"group": "pod-7", "actor_id": UUID7, "op": "join"}))
    assert errs_with("group", base(type="group.membership", content_type="application/json", sig=SIG,
                                   payload={"group": "", "actor_id": B, "op": "join"}))


# --- Allowed types per kind ----------------------------------------------

def test_allowed_types_per_kind():
    rr = {"type": "runtime.revision", "content_type": "application/json",
          "payload": {"revision_id": REV, "vendor": "v", "model": "m"}}
    assert V.validate_event(base(**rr)) == []
    for kind, ctx in (("human", HUMAN_CTX), ("service", SERVICE_CTX), ("device", DEVICE_CTX)):
        assert errs_with("not allowed for actor.kind", as_kind(kind, ctx, **rr)), kind
    ts = {"type": "tool.start", "content_type": "application/json", "payload": {"tool": "grep"}}
    tr = {"type": "tool.result", "content_type": "application/json", "payload": {"ok": True},
          "causation_id": "01JADZ8Q2K7B9V6X0M3F5R8T2C"}
    for spec in (ts, tr):
        assert V.validate_event(base(**spec)) == []
        assert V.validate_event(as_kind("service", SERVICE_CTX, **spec)) == []
        assert errs_with("not allowed for actor.kind", as_kind("human", HUMAN_CTX, **spec))
        assert errs_with("not allowed for actor.kind", as_kind("device", DEVICE_CTX, **spec))
    # Every other v1 type is open to every kind (a control event with its sig).
    for kind, ctx in (("human", HUMAN_CTX), ("service", SERVICE_CTX), ("device", DEVICE_CTX)):
        assert V.validate_event(as_kind(kind, ctx, type="status", content_type="application/json",
                                        payload={"text": "ok"})) == []
        opener = as_kind(kind, ctx, type="stream.start", producer_seq=1, content_type="application/json",
                         payload={"store_label": "default", "protocol_capabilities": ["v1"]}, sig=SIG)
        assert V.validate_event(opener) == [], kind


# --- The external bridge-family boundary ---------

def test_external_family_boundary():
    # external.fact / external.intent are reserved v1 names (§5): service-only,
    # with required bridge context. The payload is a stored CloudEvent and `time_source` is the
    # {source, bridge} enum — "broker" was never a value of it.
    ext_payload = {"specversion": "1.0", "id": "x-1", "source": "https://example.test/x",
                   "type": "com.example.thing.created"}
    ext_ctx = {**SERVICE_CTX, "source_policy": "webhook", "time_source": "bridge",
               "external_type": "com.example.thing.created"}
    ext_env = {"content_type": "application/cloudevents+json", "payload": ext_payload,
               "on_behalf_of": {"kind": "service", "id": "https://example.test/x"}}
    for t in ("external.fact", "external.intent"):
        ok = as_kind("service", ext_ctx, type=t, **ext_env)
        if t == "external.intent":
            ok["retention_class"] = "directive"
        assert V.validate_event(ok) == [], t
    # data_content_type is an accepted optional bridge field on external.* — iff
    # the payload carries datacontenttype.
    assert V.validate_event(as_kind("service", {**ext_ctx, "data_content_type": "application/json"},
                                    type="external.fact", content_type="application/cloudevents+json",
                                    payload={**ext_payload, "datacontenttype": "application/json"},
                                    on_behalf_of=ext_env["on_behalf_of"])) == []
    # A non-service producer may not emit external.*.
    for kind, ctx in (("agent", AGENT_CTX), ("human", HUMAN_CTX), ("device", DEVICE_CTX)):
        e = as_kind(kind, ctx, type="external.fact", **ext_env)
        assert errs_with("not allowed for actor.kind", e), kind
    # A service external.* missing any mandatory bridge field is rejected.
    for miss in V.BRIDGE_CONTEXT_REQUIRED:
        ctx = {k: v for k, v in ext_ctx.items() if k != miss}
        e = as_kind("service", ctx, type="external.intent", retention_class="directive", **ext_env)
        assert errs_with("bridge field", e), miss
    # Bridge-only fields on a non-external service event are rejected.
    for bf in V.BRIDGE_CONTEXT_REQUIRED + V.BRIDGE_CONTEXT_OPTIONAL:
        e = as_kind("service", {**SERVICE_CTX, bf: "x"}, type="status",
                    content_type="application/json", payload={"text": "ok"})
        assert errs_with("bridge-only field", e), bf


# --- Payload / content_type coherence and core_digest --------------------

def test_payload_content_type_coherence():
    assert errs_with("incoherent", base(content_type="text/plain", payload={"text": "hi"}))
    assert errs_with("incoherent", base(content_type="text/markdown", payload=["a"]))
    assert errs_with("incoherent", base(content_type="image/png", payload={"b": 1}))
    assert errs_with("incoherent", base(content_type="application/octet-stream", payload="not base64url!"))
    assert V.validate_event(base(content_type="application/octet-stream", payload="AQID_-8")) == []
    assert V.validate_event(base(content_type="application/json", payload={"k": [1, None]})) == []
    assert V.validate_event(base(content_type="application/ld+json", payload=[1, 2])) == []
    assert V.validate_event(base(content_type="text/plain; charset=utf-8", payload="hi")) == []
    assert V.media_class("application/cloudevents+json") == "json"
    assert V.media_class("model/json") == "json"
    assert V.media_class("text/x-diff") == "text"
    assert V.media_class("video/mp4") == "binary"


def test_core_digest_shape():
    good = "sha256:" + "0" * 64
    assert V.validate_event(base(core_digest=good)) == []
    assert errs_with("core_digest", base(core_digest="sha256:" + "0" * 63))
    assert errs_with("core_digest", base(core_digest="sha256:" + "A" * 64))
    assert errs_with("core_digest", base(core_digest="0" * 64))


# --- fixture-level rules -------------------------------------------------------

def test_every_reason_token_has_a_reject_reason_shape():
    # Every token is a non-empty substring the validator can actually emit.
    assert all(isinstance(t, str) and t for t in V.REASON_TOKEN.values())


def test_event_inputs_collects_single_and_sequence():
    single = {"input": base()}
    pair = {"inputs": [stream_start(), base(producer_seq=2)], "input": {"note": "not an event"}}
    assert V.event_inputs(single) == [single["input"]]
    assert V.event_inputs(pair) == pair["inputs"]
    assert V.event_inputs({}) == []


def test_corpus_is_valid():
    assert V.validate(V.REPO_ROOT, sys.stdout, sys.stderr) == 0


def test_corpus_has_no_retired_names():
    # Belt and braces for the retired names: no retired wire name survives in a
    # non-grammar-reject fixture; the only retired names in the corpus are the
    # ones grammar-reject fixtures carry on purpose.
    import json
    retired_keys = set(V.RETIRED_FIELDS) | {"session.start", "session.end", "session.meta"}
    for p in V.fixture_files(V.REPO_ROOT):
        d = json.loads(p.read_text(encoding="utf-8"))
        for ev in V.event_inputs(d):
            if d.get("grammar_reject"):
                continue
            assert not (retired_keys & set(ev)), p.name
            assert ev.get("type") not in retired_keys, p.name
            assert ev.get("routing", {}).get("scope") != "runner", p.name


def test_grammar_reject_is_enforced(tmp_path):
    # A grammar_reject fixture whose input actually passes fails the corpus.
    import json
    fx = tmp_path / "conformance" / "fixtures"
    fx.mkdir(parents=True)
    ok = {"id": "x", "category": "envelope", "description": "d", "expected": "reject",
          "reject_reason": "retired_field", "grammar_reject": True, "input": base()}
    (fx / "x.json").write_text(json.dumps(ok))
    import io
    out, err = io.StringIO(), io.StringIO()
    assert V.validate(tmp_path, out, err) == 1
    assert "GRAMMAR REJECT NOT ENFORCED" in err.getvalue()
    # ... and a reason whose token no error carries is a mismatch.
    bad = dict(ok, input=base(routing={"scope": "runner"}))
    (fx / "x.json").write_text(json.dumps(bad))
    out, err = io.StringIO(), io.StringIO()
    assert V.validate(tmp_path, out, err) == 1
    assert "REJECT REASON MISMATCH" in err.getvalue()


def test_semantic_fixture_inputs_must_parse(tmp_path):
    # A non-grammar fixture (here a semantic reject) with a malformed event input fails.
    import io
    import json
    fx = tmp_path / "conformance" / "fixtures"
    fx.mkdir(parents=True)
    d = {"id": "y", "category": "stream-identity", "description": "d", "expected": "reject",
         "reject_reason": "epoch_gap", "inputs": [stream_start(stream_epoch=5), base(agent_id=A)]}
    (fx / "y.json").write_text(json.dumps(d))
    out, err = io.StringIO(), io.StringIO()
    assert V.validate(tmp_path, out, err) == 1
    assert "EVENT SHAPE" in err.getvalue() and "retired field" in err.getvalue()


def test_stream_identity_dedup_noop_needs_replay_precondition(tmp_path):
    # A stream-identity dedup-noop is a REPLAY: without an acceptance_index_before
    # entry for exactly the input's event_id + producer key, the outcome is
    # underdetermined (a new opener at the current epoch is stale), so the
    # corpus rejects the fixture.
    import io
    import json
    fx = tmp_path / "conformance" / "fixtures"
    fx.mkdir(parents=True)
    ev = stream_start()
    d = {"id": "z", "category": "stream-identity", "description": "d",
         "expected": "dedup-noop", "input": ev}
    (fx / "z.json").write_text(json.dumps(d))
    out, err = io.StringIO(), io.StringIO()
    assert V.validate(tmp_path, out, err) == 1
    assert "REPLAY PRECONDITION" in err.getvalue() and "missing acceptance_index_before" in err.getvalue()
    # An index entry for a DIFFERENT event_id does not make the input a replay either.
    wrong = dict(d, acceptance_index_before=[{"event_id": "01JADZ8Q2K7B9V6X0M3F5R8ZZZ",
                                              "stream_id": ev["stream_id"],
                                              "stream_epoch": ev["stream_epoch"],
                                              "producer_seq": ev["producer_seq"]}])
    (fx / "z.json").write_text(json.dumps(wrong))
    out, err = io.StringIO(), io.StringIO()
    assert V.validate(tmp_path, out, err) == 1
    assert "holds no entry matching the input" in err.getvalue()
    # The matching entry satisfies the precondition (only the coverage gaps remain).
    good = dict(d, acceptance_index_before=[{k: ev[k] for k in
                                             ("event_id", "stream_id", "stream_epoch", "producer_seq")}])
    (fx / "z.json").write_text(json.dumps(good))
    out, err = io.StringIO(), io.StringIO()
    V.validate(tmp_path, out, err)
    assert "REPLAY PRECONDITION" not in err.getvalue()


# =============================================================================
# The external bridge family — the stored CloudEvent payload, the lift
# consistency of every derived envelope field, the external-only envelope
# rules, and the bridge fixture shapes for an ingress request and an egress
# projection. These lock in that the validator RECOMPUTES the bridge's work
# (normalization, namespace matching, the retry-identity digest, the
# classification, the projection) instead of trusting what a fixture declares.
# =============================================================================

import base64  # noqa: E402
import copy  # noqa: E402
import json as _json  # noqa: E402

DROP = object()  # an `over` value that DELETES the key (a JSON null is not one)
GH_SRC = "https://hooks.example.test/hooks/gitlab"
GL_POLICY = {
    "name": "gitlab-hooks", "kind": "service",
    "namespaces": [{"scheme": "https", "authority": "hooks.example.test", "path_prefix": "/hooks/gitlab"}],
    "routing": {"scope": "domain"},
}


def ce(**over):
    """A complete stored CloudEvent in the §15.3 bounded profile."""
    c = {"specversion": "1.0", "id": "gl-1", "source": GH_SRC,
         "type": "com.gitlab.pipeline.success", "subject": "example/event-store#1284",
         "time": "2026-09-07T09:14:02.120Z", "datacontenttype": "application/json",
         "data": {"status": "success"}}
    c.update(over)
    return {k: v for k, v in c.items() if v is not DROP}


def ext_event(payload=None, **over):
    """An `external.fact` whose lifted fields all agree with its payload."""
    p = ce() if payload is None else payload
    obj = p if isinstance(p, dict) else {}
    ctx = {"host_id": H, "service": "gitlab-bridge", "source_policy": "gitlab-hooks",
           "time_source": "source" if "time" in obj else "bridge",
           "external_type": obj.get("type")}
    if "datacontenttype" in obj:
        ctx["data_content_type"] = obj["datacontenttype"]
    e = base(type="external.fact", actor={"kind": "service", "id": SV}, context=ctx,
             content_type="application/cloudevents+json", payload=p,
             producer_time="2026-09-07T09:14:02.120Z", routing={"scope": "domain"},
             on_behalf_of={"kind": "service", "id": obj.get("source")})
    if "subject" in obj:
        e["subject"] = obj["subject"]
    e.update(over)
    return {k: v for k, v in e.items() if v is not DROP}


# --- the stored CloudEvent payload schema (each reject reason) ----------------

def test_external_payload_valid_passes():
    assert V.validate_event(ext_event()) == []
    # A time-less CloudEvent lifts as time_source: bridge, with no producer_time rule.
    assert V.validate_event(ext_event(ce(time=DROP))) == []
    # No datacontenttype => no context.data_content_type (nothing is assumed).
    assert V.validate_event(ext_event(ce(datacontenttype=DROP))) == []


def test_external_payload_specversion():
    assert errs_with("specversion", ext_event(ce(specversion="0.3")))
    assert errs_with("specversion", ext_event(ce(specversion=DROP)))
    assert errs_with("specversion", ext_event(ce(specversion=1.0)))


def test_external_payload_required_attributes():
    for attr in ("id", "source", "type"):
        assert errs_with("malformed CloudEvent", ext_event(ce(**{attr: DROP}))), attr
        assert errs_with("is null", ext_event(ce(**{attr: None}))), attr
        assert errs_with("malformed CloudEvent", ext_event(ce(**{attr: ""}))), attr
        assert errs_with("malformed CloudEvent", ext_event(ce(**{attr: 7}))), attr
    # A stored `source` is an absolute, HIERARCHICAL URI in the closed
    # profile: v1 refuses a relative reference at ingress, an
    # authority-less absolute URI is not a source a namespace could ever match,
    # and a fragment is outside the profile — arriving or stored (§15.3).
    for bad in ("/hooks/gitlab/x", "pipelines/1284", "urn:example:pipeline:1284",
                "mailto:ops@example.test", "https://h.test:abc/x", "https://h.test/%ZZ"):
        assert errs_with("malformed CloudEvent", ext_event(ce(source=bad))), bad
    assert errs_with("hierarchical", ext_event(ce(source="urn:example:pipeline:1284")))
    assert errs_with("carries a fragment", ext_event(ce(source=GH_SRC + "#frag")))
    assert V.check_cloudevent(ce(source=GH_SRC + "#frag"), stored=False)[0][0] == "malformed_cloudevent"


def test_external_payload_optional_attributes():
    # Present-and-non-null optionals are non-empty strings; `datacontenttype` has
    # media-type syntax; a null optional never survives normalization.
    for attr in ("subject", "datacontenttype", "dataschema"):
        assert errs_with("malformed CloudEvent", ext_event(ce(**{attr: ""}))), attr
        assert errs_with("normalization unsets a null optional", ext_event(ce(**{attr: None}))), attr
    # `datacontenttype` is the RFC 7231 §3.1.1.1 grammar, parameters included.
    for bad in ("json", "application/", "/json", "application/json;", "application/json; nope",
                'application/json; charset="utf-8', "application/json; charset=", "app lication/json"):
        assert errs_with("media-type grammar", ext_event(ce(datacontenttype=bad))), bad
    for ok in ("application/json", "application/json; charset=utf-8", 'text/plain;charset="utf-8"',
               "application/vnd.example+json; v=1; charset=utf-8"):
        assert V.validate_event(ext_event(ce(datacontenttype=ok),
                                          context={**ext_event(ce(datacontenttype=ok))["context"]})) == [], ok
    # `dataschema` is an ABSOLUTE URI with an OPTIONAL fragment (CloudEvents
    # types it URI, not URI-reference), the one deliberate profile difference.
    assert V.validate_event(ext_event(ce(
        dataschema="https://schemas.example.test/pipeline.json#/definitions/pipeline"))) == []
    assert V.validate_event(ext_event(ce(dataschema="urn:example:schema:pipeline"))) == []
    for bad in ("schemas/pipeline.json", "/schemas/pipeline.json", "https://s.test/p.json#%ZZ",
                "https://s.test/p.json#a b"):
        assert errs_with("dataschema", ext_event(ce(dataschema=bad))), bad


def test_external_payload_time_is_rfc3339():
    assert errs_with("date-time", ext_event(ce(time="2026-09-07 09:14:02")))
    assert errs_with("date-time", ext_event(ce(time="not-a-time")))
    assert errs_with("date-time", ext_event(ce(time=17)))
    # A malformed time is reported ONCE: the producer_time lift comparison is
    # suppressed rather than echoing the same defect.
    assert len(errs_with("time", ext_event(ce(time="2026-09-07 09:14:02")))) == 1


def test_external_payload_extension_attributes():
    ok = ext_event(ce(traceparent="00-abc-def-01", retrycount=3, redelivered=True))
    assert V.validate_event(ok) == []
    assert errs_with("[a-z0-9]+", ext_event(ce(TraceParent="x")))
    assert errs_with("[a-z0-9]+", ext_event(ce(trace_parent="x")))
    for bad in ({"k": 1}, ["a"]):
        assert errs_with("an object or array", ext_event(ce(meta=bad))), bad
    assert errs_with("normalization unsets it", ext_event(ce(meta=None)))
    # A JSON number is a CloudEvents `Integer`: integral and within 32 bits.
    for bad in (1.5, 1.0, -0.5):
        assert errs_with("a non-integral number", ext_event(ce(meta=bad))), bad
    for bad in (V.CE_INTEGER_MAX + 1, V.CE_INTEGER_MIN - 1, 10 ** 12):
        assert errs_with("outside the CloudEvents Integer range", ext_event(ce(meta=bad))), bad
    assert V.validate_event(ext_event(ce(low=V.CE_INTEGER_MIN, high=V.CE_INTEGER_MAX))) == []


def test_external_payload_data_members():
    assert errs_with("at most one of data / data_base64",
                     ext_event(ce(data_base64="aGk=")))
    assert errs_with("standard base64", ext_event(ce(data=DROP, data_base64="AQID_-8")))
    assert errs_with("standard base64", ext_event(ce(data=DROP, data_base64="aGk")))  # unpadded
    assert V.validate_event(ext_event(ce(data=DROP, data_base64="aGk="))) == []
    # `data` may be any JSON value, `null` included (a value, not an omission).
    for value in (None, 0, "", [], {}, False):
        assert V.validate_event(ext_event(ce(data=value))) == [], value


def test_external_payload_must_be_an_object():
    for bad in ("a string", ["a"], 7, True):
        assert errs_with("must be a JSON object", ext_event(bad)), bad
    # A JSON `null` body is not a CloudEvent either (the payload member exists,
    # so the body-cardinality rule is satisfied and only this rule fires).
    assert errs_with("must be a JSON object", dict(ext_event(), payload=None))


# --- lift consistency (each row of the event-schemas.md table) ----------------

def test_external_lift_consistency_rows():
    assert errs_with("lift inconsistent", ext_event(subject="other"))
    assert errs_with("lift inconsistent", ext_event(subject=DROP))          # payload has one
    assert errs_with("lift inconsistent", ext_event(ce(subject=DROP), subject="x"))
    ctx = ext_event()["context"]
    assert errs_with("external_type", ext_event(context={**ctx, "external_type": "com.other"}))
    assert errs_with("data_content_type",
                     ext_event(context={k: v for k, v in ctx.items() if k != "data_content_type"}))
    assert errs_with("data_content_type",
                     ext_event(ce(datacontenttype=DROP), context={**ctx}))  # ctx keeps it
    assert errs_with("time_source", ext_event(context={**ctx, "time_source": "bridge"}))
    assert errs_with("time_source",
                     ext_event(ce(time=DROP), context={**ctx}))  # ctx still says source
    assert errs_with("same instant", ext_event(producer_time="2026-09-07T09:14:03.120Z"))
    # The same instant, but rendered with different precision than the source wrote.
    assert errs_with("fractional digit", ext_event(producer_time="2026-09-07T09:14:02.120000Z"))
    assert errs_with("content_type", ext_event(content_type="application/json"))
    assert errs_with("requires on_behalf_of", ext_event(on_behalf_of=DROP))
    assert errs_with("lift inconsistent",
                     ext_event(on_behalf_of={"kind": "service", "id": "https://other.test/x"}))
    # An offset time lifts to the same instant in UTC, digits preserved.
    assert V.validate_event(ext_event(ce(time="2026-09-07T11:14:02.120+02:00"))) == []


def test_external_retention_class_by_type():
    intent = ext_event(type="external.intent", retention_class="directive")
    assert V.validate_event(intent) == []
    assert errs_with("must be 'directive'", ext_event(type="external.intent"))
    assert errs_with("must be absent or 'default'", ext_event(retention_class="directive"))
    assert V.validate_event(ext_event(retention_class="default")) == []


def test_external_only_envelope_rules():
    for field in ("correlation_id", "causation_id", "parent_id", "conversation_id"):
        assert errs_with("no correlation field", ext_event(**{field: A})), field
    assert errs_with("carries `ext`", ext_event(ext={"vendor": "x"}))
    assert errs_with("carries `attachment`", ext_event(
        attachment={"digest": {"alg": "sha-256", "value": "x"}, "byte_length": 1,
                    "media_type": "application/json"}))
    assert errs_with("source_policy", ext_event(context={**ext_event()["context"],
                                                         "source_policy": "not a policy name!"}))


# --- normalization, resolution and namespace matching -------------------------

def test_normalization_strips_nulls_and_keeps_the_source_as_received():
    arriving = ce(subject=None, dataschema=None, meta=None, source=GH_SRC + "/pipelines/1284")
    resolved, code = V.resolve_source(arriving["source"])
    assert code is None and resolved == GH_SRC + "/pipelines/1284"
    stored = V.normalize_cloudevent(arriving, resolved)
    assert "subject" not in stored and "dataschema" not in stored and "meta" not in stored
    assert stored["source"] == resolved
    # A null-valued REQUIRED attribute is malformed, never normalized away.
    assert [c for c, _ in V.check_cloudevent(ce(id=None), stored=False)] == ["malformed_cloudevent"]
    # An arriving null OPTIONAL is legal (normalization is what removes it).
    assert V.check_cloudevent(ce(subject=None), stored=False) == []
    assert V.check_cloudevent(ce(subject=None), stored=True)


def test_source_resolution_separates_unresolvable_from_malformed():
    # v1 resolves nothing: a genuine RELATIVE reference is `source_unresolvable`
    # (relative-source resolution is deferred to v1.x); a reference
    # that starts with a scheme is MEANT to be absolute, so failing the closed
    # profile makes it `malformed_cloudevent` (§15.3, one URI profile).
    for rel in ("pipelines/1284", "/pipelines/1284", "./a:b", "?q=1"):
        assert V.resolve_source(rel) == (None, "source_unresolvable"), rel
    assert V.resolve_source(GH_SRC) == (GH_SRC, None)
    assert V.resolve_source("urn:example:x") == ("urn:example:x", None)  # profile ok, 403 later
    for bad in ("https://h.test:abc/x", "https://h.test/%ZZ", GH_SRC + "#frag", "https://u@@h.test/x",
                "https://[::1]/x", "https://[", "x:", ":foo", "%ZZ"):
        assert V.resolve_source(bad) == (None, "malformed_cloudevent"), bad
    for bad in ("", None, 7, [], {}):
        assert V.resolve_source(bad) == (None, "malformed_cloudevent"), bad


def test_namespace_matching_is_canonical():
    ns = GL_POLICY["namespaces"]
    for ok in (GH_SRC, GH_SRC + "/x", GH_SRC + "/x/y", "HTTPS://Hooks.Example.TEST:443/hooks/gitlab",
               "https://hooks.example.test/hooks/%67itlab", "https://hooks.example.test/hooks/gitlab?q=1",
               "https://hooks.example.test/hooks/./gitlab", "https://hooks.example.test:443/hooks/gitlab"):
        assert V.namespace_match(ns, ok), ok
    for bad in ("https://hooks.example.test/hooks/gitlab-evil", "https://evil.example.test/hooks/gitlab",
                "http://hooks.example.test/hooks/gitlab", "https://hooks.example.test:8443/hooks/gitlab",
                "https://hooks.example.test/hooks", "https://token@hooks.example.test/hooks/gitlab",
                "https://hooks.example.test/hooks/gitlab/../gitlab-evil"):
        assert not V.namespace_match(ns, bad), bad
    # A `source` carrying userinfo is rejected outright, never matched.
    assert V.normalized_uri_parts("https://token@hooks.example.test/hooks/gitlab") is None


# --- the retry-identity digest ------------------------------------------------

def digest_of(policy, arriving):
    code, cand = V.ingress_candidate(policy, arriving)
    assert cand, code
    return cand["digest"]


def test_digest_is_stable_across_normalization():
    # null-vs-omitted is the SAME event: the digest is
    # computed over the normalized payload, so the null and omitted retries are exact retries.
    assert digest_of(GL_POLICY, ce(subject=DROP)) == digest_of(GL_POLICY, ce(subject=None))
    # And a one-byte change is a different event (a source_id_conflict on reuse).
    assert digest_of(GL_POLICY, ce()) != digest_of(GL_POLICY, ce(data={"status": "failed"}))
    assert digest_of(GL_POLICY, ce()) != digest_of(GL_POLICY, ce(subject="example/event-store#1285"))
    assert V.admitted_digest({"a": 1}).startswith("sha256:")
    assert len(V.admitted_digest({"a": 1})) == len("sha256:") + 64


def test_digest_excludes_receive_time_and_policy_name():
    # `producer_time`, `time_source`, `context.host_id`, `context.service` and
    # `context.source_policy` are excluded on purpose (§15.3): only the payload,
    # the type, subject, on_behalf_of, routing, retention_class and the
    # external_type / data_content_type context pair are hashed.
    ident = V.retry_identity({"specversion": "1.0"}, "external.fact", None,
                             {"kind": "service", "id": GH_SRC}, {"scope": "domain"}, None,
                             "com.gitlab.pipeline.success", None)
    assert set(ident) == {"payload", "type", "on_behalf_of", "routing", "context"}
    assert set(ident["context"]) == {"external_type"}
    renamed = dict(GL_POLICY, name="another-policy")
    assert digest_of(GL_POLICY, ce()) == digest_of(renamed, ce())


def test_jcs_is_rfc8785_in_full():
    assert V.jcs({"b": 1, "a": [1, {"d": True, "c": None}]}) == b'{"a":[1,{"c":null,"d":true}],"b":1}'
    # RFC 8785 §3.2.3, the specification's own worked example.
    rfc_input = {"numbers": [333333333.33333329, 1E30, 4.50, 2e-3, 0.000000000000000000000000001],
                 "string": "\u20ac$\u000f\nA'B\"\\\"/", "literals": [None, True, False]}
    assert V.jcs_text(rfc_input) == (
        '{"literals":[null,true,false],"numbers":[333333333.3333333,1e+30,4.5,0.002,1e-27],'
        '"string":"\u20ac$\\u000f\\nA\'B\\"\\\\\\"/"}')
    # ES6 `Number.prototype.toString` (RFC 8785 §3.2.2.3).
    for value, want in ((1.0, "1"), (-0.0, "0"), (0.0, "0"), (1e21, "1e+21"), (1e20,
                        "100000000000000000000"), (1e-7, "1e-7"), (123e-7, "0.0000123"), (0.1, "0.1"),
                        (5e-324, "5e-324"), (1.7976931348623157e308, "1.7976931348623157e+308"),
                        (333333333.33333329, "333333333.3333333"), (1e30, "1e+30"), (4.50, "4.5"),
                        (2e-3, "0.002"), (1e-27, "1e-27"), (-1.5, "-1.5"), (1e-6, "0.000001"),
                        (2, "2"), (-3, "-3"), (True, "True")):
        assert V.es6_number(value) == want, value
    # Strings: only `"`, `\` and C0 are escaped; DEL and non-ASCII stay literal.
    assert V.jcs_string("a\x7f\u00e9\U0001f600") == '"a\x7f\u00e9\U0001f600"'
    assert V.jcs_string("\x00\x1f\b\f\n\r\t") == '"\\u0000\\u001f\\b\\f\\n\\r\\t"'
    # Members sort by UTF-16 code units, so a non-BMP key (surrogate pair
    # D83D DE00) sorts BEFORE U+FFFF, which code-point order would reverse.
    assert V.jcs_text({"\uffff": 1, "\U0001f600": 2}) == '{"\U0001f600":2,"\uffff":1}'
    assert sorted(["\uffff", "\U0001f600"]) == ["\uffff", "\U0001f600"]  # code-point order differs
    # NaN / Infinity are not JSON values and never reach a digest.
    for constant in (float("nan"), float("inf"), float("-inf")):
        try:
            V.es6_number(constant)
            assert False, constant
        except ValueError:
            pass


def test_digests_are_stable_under_float_spelling():
    # Two spellings of one number are one event: the canonical form is what is
    # hashed, so `1.00` retries `1.0` and `-0` retries `-0.0` exactly.
    assert digest_of(GL_POLICY, ce(data={"a": 1.0, "b": -0.0})) == \
        digest_of(GL_POLICY, ce(data={"a": 1.00, "b": -0.0}))
    assert digest_of(GL_POLICY, ce(data={"a": 1.0})) != digest_of(GL_POLICY, ce(data={"a": 1.5}))
    assert digest_of(GL_POLICY, ce(data={"\U0001f600": 1, "\uffff": 2})) == \
        digest_of(GL_POLICY, ce(data={"\uffff": 2, "\U0001f600": 1}))


# --- ingress classification ---------------------------------------------------

def outcome(request, policy=GL_POLICY, prior=None, authenticated=True, capacity=None):
    out, problems = V.ingress_outcome(policy, prior or {}, authenticated, capacity, request)
    assert problems == [], problems
    return out


def single(body):
    return {"content_type": "application/cloudevents+json", "body": body}


def batch(members):
    return {"content_type": "application/cloudevents-batch+json", "body": members}


def statuses(out):
    return [m["status"] for m in out["members"]]


def test_ingress_content_modes():
    assert outcome(single(ce()))["kind"] == "ok"
    assert outcome(batch([ce()]))["kind"] == "ok"
    # Binary mode (ce-* headers + a plain JSON body) and every other media type
    # are 415, refused before any parsing.
    binary = {"content_type": "application/json", "headers": {"ce-specversion": "1.0"},
              "body": {"status": "success"}}
    assert outcome(binary) == {"kind": "error", "code": "unsupported_content_mode",
                               "members": None, "batch": None}
    assert V.INGRESS_CODE_STATUS["unsupported_content_mode"] == 415
    # A charset parameter is allowed on both adopted modes.
    assert outcome({"content_type": "application/cloudevents+json; charset=utf-8",
                    "body": ce()})["kind"] == "ok"
    # The body must have the shape the mode declares.
    assert outcome(single([ce()]))["code"] == "malformed_cloudevent"
    assert outcome(batch(ce()))["code"] == "malformed_cloudevent"
    assert outcome(batch([ce(), "not an event"]))["code"] == "malformed_cloudevent"


def test_ingress_authentication_and_backpressure():
    assert outcome(single(ce()), authenticated=False)["code"] == "unauthenticated"
    assert set(V.INGRESS_CODE_STATUS) == {
        "unauthenticated", "unsupported_content_mode", "malformed_cloudevent",
        "unsupported_specversion", "source_unresolvable", "time_malformed",
        "source_unauthorized", "source_id_conflict", "too_large", "outbox_full"}
    assert outcome(single(ce()), capacity=0)["code"] == "outbox_full"
    assert outcome(batch([ce(), ce(id="gl-2")]), capacity=1)["code"] == "outbox_full"
    assert outcome(batch([ce(), ce(id="gl-2")]), capacity=2)["kind"] == "ok"


def test_ingress_bounds():
    assert outcome(single(ce()), policy=dict(GL_POLICY, max_event_bytes=64))["code"] == "too_large"
    assert outcome(batch([ce(), ce(id="gl-2")]),
                   policy=dict(GL_POLICY, max_batch_members=1))["code"] == "too_large"


def test_ingress_source_rules():
    assert outcome(single(ce(source="pipelines/1")))["code"] == "source_unresolvable"
    assert outcome(single(ce(source="https://evil.test/hooks/gitlab")))["code"] == "source_unauthorized"
    assert outcome(single(ce(source=GH_SRC + "-evil")))["code"] == "source_unauthorized"
    assert outcome(single(ce(source="https://u@hooks.example.test/hooks/gitlab")))["code"] == \
        "source_unauthorized"


def test_ingress_batch_classes_and_coalescing():
    # The §15.3 worked example: [A, B, A, C, B] -> classes A{0,2}, B{1,4}, C{3}.
    a, b, c = ce(id="A"), ce(id="B"), ce(id="C")
    out = outcome(batch([a, b, copy.deepcopy(a), c, copy.deepcopy(b)]))
    assert statuses(out) == ["admitted", "admitted", "coalesced", "admitted", "coalesced"]
    assert [cls["rep"] for cls in out["classes"]] == [0, 1, 3]
    assert [cls["members"] for cls in out["classes"]] == [[0, 2], [1, 4], [3]]
    # An unequal duplicate rejects the WHOLE batch, naming the offending member.
    unequal = outcome(batch([a, b, ce(id="A", data={"status": "failed"})]))
    assert unequal == {"kind": "error", "code": "source_id_conflict",
                       "members": [(2, "source_id_conflict")], "batch": True}
    # An invalid member rejects the whole batch with THAT member's code.
    invalid = outcome(batch([a, ce(id="D", type=DROP)]))
    assert invalid["code"] == "malformed_cloudevent" and invalid["members"] == [(1, "malformed_cloudevent")]
    # An empty batch is valid and admits nothing.
    empty = outcome(batch([]))
    assert empty["kind"] == "ok" and empty["classes"] == [] and empty["members"] == []


def test_ingress_classification_against_prior_mapping():
    a, b, c = ce(id="A"), ce(id="B"), ce(id="C")
    prior = {(GH_SRC, "A"): {"event_id": A, "admitted_digest": digest_of(GL_POLICY, a),
                             "queued_at": "2026-09-07T09:14:02.480Z"},
             (GH_SRC, "B"): {"event_id": B, "admitted_digest": digest_of(GL_POLICY, b),
                             "queued_at": "2026-09-07T09:14:02.480Z"}}
    partial = outcome(batch([a, b, c]), prior=prior)
    assert statuses(partial) == ["replayed", "replayed", "admitted"]
    assert partial["classes"][0]["event_id"] == A
    # An exact retry of a single event is idempotent; a different body conflicts.
    assert statuses(outcome(single(a), prior=prior)) == ["replayed"]
    assert outcome(single(ce(id="A", data={"status": "failed"})), prior=prior)["code"] == \
        "source_id_conflict"


def test_ingress_policy_outcomes_are_bridge_owned():
    intent_policy = dict(GL_POLICY, type_map={"com.gitlab.pipeline.success": "external.intent"})
    cand = outcome(single(ce()), policy=intent_policy)["classes"][0]["cand"]
    assert cand["type"] == "external.intent" and cand["retention_class"] == "directive"
    # An unmapped type stays external.fact with no retention_class.
    plain = outcome(single(ce()))["classes"][0]["cand"]
    assert plain["type"] == "external.fact" and plain["retention_class"] is None
    # Routing is the policy's, never the payload's; a routing-shaped extension
    # stays verbatim in the stored payload.
    routed = outcome(single(ce(trenzarouting="direct:" + A)))["classes"][0]["cand"]
    assert routed["routing"] == GL_POLICY["routing"]
    assert routed["payload"]["trenzarouting"] == "direct:" + A
    # The principal mapping (v1): on_behalf_of.id is the source as received.
    assert plain["on_behalf_of"] == {"kind": "service", "id": GH_SRC}


# --- the egress projection ----------------------------------------------------

def native(**over):
    e = base(routing={"scope": "domain"}, content_type="application/json",
             payload={"text": "pipeline 1284 is green"})
    e.update(over)
    return {k: v for k, v in e.items() if v is not DROP}


def test_projection_external_is_the_stored_payload_verbatim():
    event = ext_event()
    projected, reason = V.project_cloudevent(event)
    assert reason is None and projected == event["payload"]
    assert projected is event["payload"]  # verbatim, not rebuilt
    # No `time` is materialized for a time-less payload (producer_time is envelope-only).
    timeless = ext_event(ce(time=DROP))
    assert "time" not in V.project_cloudevent(timeless)[0]


def test_projection_native_branches():
    ev = native(subject="example/event-store#1284")
    projected, reason = V.project_cloudevent(ev)
    assert reason is None
    assert projected == {"specversion": "1.0", "id": ev["event_id"],
                         "source": f"trenza://actor/{A}", "type": "io.trenza.message",
                         "time": ev["producer_time"], "subject": ev["subject"],
                         "datacontenttype": "application/json", "data": ev["payload"]}
    # text/* -> the string itself.
    text = native(content_type="text/markdown", payload="**green**")
    assert V.project_cloudevent(text)[0]["data"] == "**green**"
    # any other media type -> the SAME bytes, base64url in, standard base64 out.
    raw = bytes([1, 2, 3, 4])
    binary = native(content_type="application/octet-stream",
                    payload=base64.urlsafe_b64encode(raw).rstrip(b"=").decode())
    got = V.project_cloudevent(binary)[0]
    assert got["data_base64"] == base64.b64encode(raw).decode() and "data" not in got
    # a bodyless event -> neither data nor data_base64, and NO datacontenttype.
    bodyless = native(type="heartbeat", payload=DROP)
    got = V.project_cloudevent(bodyless)[0]
    assert "data" not in got and "data_base64" not in got and "datacontenttype" not in got
    # content_encoding never reaches CloudEvents: it is transport-level (§11.3),
    # so the stored payload is ALREADY the logical value, it passes through as
    # `data`, and no encoding attribute is emitted.
    value = {"text": "green", "lines": 512}
    encoded_hop = V.project_cloudevent(native(content_encoding="gzip", payload=value))[0]
    assert encoded_hop["data"] == value
    assert encoded_hop == V.project_cloudevent(native(payload=value))[0]
    assert not any(k.startswith("content") or k == "encoding" for k in encoded_hop)
    # an attachment -> the reference object, `capability` stripped, under its own
    # media type and schema; the native content_type describes the REFERENCED bytes.
    attachment = {"digest": {"alg": "sha-256", "value": "3q2-7w"}, "byte_length": 5242880,
                  "media_type": "application/x-ndjson", "locator": "trenza-cas://d/3q2-7w",
                  "capability": "cap-token"}
    ref = V.project_cloudevent(native(content_type="application/x-ndjson", payload=DROP,
                                      attachment=attachment))[0]
    assert ref["datacontenttype"] == V.ATTACHMENT_REF_MEDIA_TYPE
    assert ref["dataschema"] == V.ATTACHMENT_REF_SCHEMA
    assert "capability" not in ref["data"] and ref["data"]["media_type"] == "application/x-ndjson"


def test_projection_refuses_an_incoherent_pair():
    assert V.project_cloudevent(native(content_type="text/plain", payload={"t": 1})) == \
        (None, "egress_incoherent")
    assert V.project_cloudevent(native(content_type="image/png", payload="not base64url!")) == \
        (None, "egress_incoherent")
    # An encoding outside identity|gzip|zstd is incoherent; the three legal ones
    # are all pass-throughs.
    assert V.project_cloudevent(native(content_encoding="br", payload={"t": 1}))[1] == "egress_incoherent"
    for encoding in ("identity", "gzip", "zstd"):
        assert V.project_cloudevent(native(content_encoding=encoding, payload={"t": 1}))[1] is None


# --- the bridge shapes are total over arbitrary JSON --------------------------

def test_bridge_shapes_never_raise_on_malformed_json():
    junk = [["x"], {"k": "v"}, None, 7, True, ""]
    for bad in junk:
        assert isinstance(V.validate_event(ext_event(bad)), list)
        assert isinstance(V.validate_event(ext_event(ce(specversion=bad, id=bad, source=bad, type=bad,
                                                        subject=bad, time=bad, datacontenttype=bad,
                                                        dataschema=bad, meta=bad, data_base64=bad))), list)
        assert isinstance(V.validate_bridge_ingress({"policy": bad, "request": bad}), list)
        assert isinstance(V.validate_bridge_ingress(
            {"policy": dict(GL_POLICY, namespaces=bad, routing=bad, type_map=bad, kind=bad, name=bad),
             "prior": bad, "outbox_capacity": bad, "authenticated": bad,
             "request": {"content_type": bad, "body": bad}, "response": bad, "admitted": bad}), list)
        assert isinstance(V.validate_bridge_ingress(
            {"policy": GL_POLICY, "arrivals": [{"request": {"content_type": bad, "body": bad},
                                                "crash_after": bad, "response": bad}]}), list)
        assert isinstance(V.validate_bridge_egress({"event": bad, "cloudevent": bad}), list)
        assert isinstance(V.validate_bridge_egress(
            {"event": native(content_type=bad, payload=bad, content_encoding=bad, attachment=bad),
             "expected": "accept", "cloudevent": bad}), list)
        assert isinstance(V.project_cloudevent(native(content_type=bad, payload=bad)), tuple)
        assert isinstance(V.check_cloudevent(bad, stored=True), list)
        assert isinstance(V.namespace_match(bad, GH_SRC), bool)
        assert isinstance(V.resolve_source(bad), tuple)
        assert isinstance(V.parse_rfc3339(bad), (tuple, type(None)))


# --- the bridge fixture shapes are recomputed, not trusted --------------------

def bridge_fixture(name):
    import json as _json
    # The deferred (v1.x) set is not validated by the corpus run, but its
    # fixtures still exercise the retained egress-projection code here.
    for sub in ("fixtures", "deferred"):
        path = V.REPO_ROOT / "conformance" / sub / f"{name}.json"
        if path.exists():
            data = _json.loads(path.read_text(encoding="utf-8"))
            if sub == "deferred" and isinstance(data.get("policy"), dict):
                data["policy"].pop("base_uri", None)   # a v1 policy has none
            return data
    raise FileNotFoundError(name)


_CORPUS_RUN = [0]


def corpus_with(tmp_path, fixture):
    """Run the whole corpus validation over a ONE-fixture corpus, so a tampered
    bridge fixture is checked in isolation (a fresh directory per call)."""
    import io
    _CORPUS_RUN[0] += 1
    root = tmp_path / f"run{_CORPUS_RUN[0]}"
    fx = root / "conformance" / "fixtures"
    fx.mkdir(parents=True)
    (fx / f"{fixture['id']}.json").write_text(_json.dumps(fixture))
    out, err = io.StringIO(), io.StringIO()
    V.validate(root, out, err)
    return err.getvalue()


def test_ingress_fixture_claims_are_recomputed(tmp_path):
    good = bridge_fixture("ingress-structured-admitted")
    assert "BRIDGE INGRESS" not in corpus_with(tmp_path, good)
    # A tampered admitted payload no longer equals the normalized CloudEvent.
    tampered = copy.deepcopy(good)
    tampered["admitted"][0]["payload"]["data"]["status"] = "failed"
    assert "payload must be the normalized CloudEvent" in corpus_with(tmp_path, tampered)
    # The response status is derived from the classification, not declared.
    wrong_status = copy.deepcopy(good)
    wrong_status["response"]["status"] = 200
    assert "answers 201" in corpus_with(tmp_path, wrong_status)
    # Routing is bridge-owned: an admitted envelope may not carry another routing.
    rerouted = copy.deepcopy(good)
    rerouted["admitted"][0]["routing"] = {"scope": "host"}
    assert "bridge-owned" in corpus_with(tmp_path, rerouted)
    # And the declared outcome vocabulary must match the recomputed verdict.
    mislabelled = copy.deepcopy(good)
    mislabelled["expected"] = "dedup-noop"
    assert "does not match the recomputed outcome" in corpus_with(tmp_path, mislabelled)


def test_dedup_noop_fixture_must_carry_the_matching_digest(tmp_path):
    # An exact retry is PROVEN: the recomputed digest must equal the prior row's,
    # so a fixture cannot claim a replay of an event it did not admit.
    good = bridge_fixture("ingress-exact-retry-replayed")
    assert "BRIDGE INGRESS" not in corpus_with(tmp_path, good)
    tampered = copy.deepcopy(good)
    tampered["prior"][0]["admitted_digest"] = "sha256:" + "0" * 64
    out = corpus_with(tmp_path, tampered)
    assert "source_id_conflict" in out and "does not match the recomputed outcome" in out
    # A retry that changed one byte is a conflict, not a replay.
    changed = copy.deepcopy(good)
    changed["request"]["body"]["data"]["status"] = "failed"
    assert "source_id_conflict" in corpus_with(tmp_path, changed)


def test_egress_fixture_projection_is_recomputed(tmp_path):
    good = bridge_fixture("egress-native-json-inline")
    assert "BRIDGE EGRESS" not in corpus_with(tmp_path, good)
    tampered = copy.deepcopy(good)
    tampered["cloudevent"]["source"] = "trenza://actor/somebody-else"
    assert "projection mismatch" in corpus_with(tmp_path, tampered)
    dropped = copy.deepcopy(good)
    del dropped["cloudevent"]["datacontenttype"]
    assert "projection mismatch" in corpus_with(tmp_path, dropped)
    # An `egress_incoherent` fixture must actually be incoherent.
    refusal = bridge_fixture("egress-native-incoherent-refused")
    assert "BRIDGE EGRESS" not in corpus_with(tmp_path, refusal)
    repaired = copy.deepcopy(refusal)
    repaired["event"]["payload"] = "a string after all"
    assert "the projection accepts this event" in corpus_with(tmp_path, repaired)


def test_bridge_shape_and_vocabulary_are_declared(tmp_path):
    unknown = dict(bridge_fixture("egress-native-json-inline"), shape="bridge-sideways")
    assert "BAD SHAPE" in corpus_with(tmp_path, unknown)
    assert "retry-later" in V.EXPECTED_VOCAB
    assert "bridge" in V.REQUIRED_CATEGORIES


def test_arrivals_walk_is_recomputed(tmp_path):
    # Crash point 1: nothing durable, nothing answered, and the retry is a FRESH
    # admission — the fixture cannot declare a response or a commit for the
    # crashed arrival, nor a replay for the retry.
    fresh = bridge_fixture("ingress-crash-before-commit-retry-fresh")
    assert "BRIDGE INGRESS" not in corpus_with(tmp_path, fresh)
    answered = copy.deepcopy(fresh)
    answered["arrivals"][0]["response"] = {"status": 201, "body": {}}
    assert "leaves nothing durable" in corpus_with(tmp_path, answered)
    as_replay = copy.deepcopy(fresh)
    as_replay["arrivals"][1]["response"]["body"]["status"] = "replayed"
    assert "the event is 'admitted'" in corpus_with(tmp_path, as_replay)
    # Crash point 2: the mapping row IS durable, so the retry is answered
    # `replayed` with the committed event_id — losing the commit breaks both.
    committed = bridge_fixture("ingress-crash-after-commit-before-2xx")
    assert "BRIDGE INGRESS" not in corpus_with(tmp_path, committed)
    lost = copy.deepcopy(committed)
    lost["arrivals"][0]["crash_after"] = "before_commit"
    out = corpus_with(tmp_path, lost)
    assert "leaves nothing durable" in out and "the event is 'admitted'" in out
    # The sequence-level vocabulary follows the recomputed walk: a race that
    # never refuses anything is not a `reject`.
    race = dict(bridge_fixture("ingress-concurrent-same-key-race"), expected="reject")
    assert "does not match the recomputed walk" in corpus_with(tmp_path, race)


# =============================================================================
# The closed URI profile, the narrowed
# media-type / content-mode / integer / time grammars, totality over
# JSON-reachable policy and source input, and the commit invariants of one
# transaction.
# =============================================================================

def test_one_uri_profile_covers_every_uri_the_bridge_handles():
    # `source`: absolute + hierarchical, no fragment. `on_behalf_of.id` (rule 2):
    # absolute, no fragment, hierarchical NOT required. `dataschema`: absolute
    # with an OPTIONAL fragment. each namespace: hierarchical.
    assert V.is_hier_abs_uri("https://h.test/x") and V.is_abs_uri("urn:example:x")
    assert not V.is_hier_abs_uri("urn:example:x")
    assert not V.is_hier_abs_uri("https:///x") and not V.is_hier_abs_uri("https://")
    assert not V.is_abs_uri("https://h.test/x#f") and V.is_abs_uri_with_fragment("https://h.test/x#f")
    assert V.is_abs_uri_with_fragment("urn:example:s#/defs/a")
    for bad in ("schemas/p.json", "/schemas/p.json", "https://h.test/p#a b", "https://h.test/p#%ZZ",
                "https://h.test/p#f#g", 7, None):
        assert not V.is_abs_uri_with_fragment(bad), bad
    assert V.has_uri_scheme("urn:x") and not V.has_uri_scheme("a/b:c")


def test_non_hierarchical_source_is_unauthorized_not_malformed():
    # It passes the URI profile, so it is not malformed — but a namespace is
    # `scheme://authority/path_prefix`, so it can match none: 403.
    assert outcome(single(ce(source="urn:example:gitlab:1284")))["code"] == "source_unauthorized"
    assert outcome(single(ce(source="mailto:ops@example.test")))["code"] == "source_unauthorized"
    # A fragment, a broken authority and a bad escape are malformed instead.
    for bad in (GH_SRC + "#frag", "https://hooks.example.test:abc/hooks/gitlab",
                "https://hooks.example.test/hooks/gitlab/%ZZ"):
        assert outcome(single(ce(source=bad)))["code"] == "malformed_cloudevent", bad


def test_content_mode_takes_at_most_one_charset_utf8_parameter():
    for ok in ("application/cloudevents+json", "application/cloudevents+json; charset=utf-8",
               "APPLICATION/CLOUDEVENTS+JSON;CHARSET=UTF-8", 'application/cloudevents+json; charset="utf-8"',
               "application/cloudevents+json ; charset = utf-8 "):
        assert V.content_mode(ok) == "single", ok
    assert V.content_mode("application/cloudevents-batch+json; charset=utf-8") == "batch"
    for bad in ("application/cloudevents+json; charset=iso-8859-1",
                "application/cloudevents+json; charset=utf-8; boundary=x",
                "application/cloudevents+json; boundary=x", "application/cloudevents+json;",
                "application/cloudevents+json; charset", "application/json", "", None, 7, ["x"]):
        assert V.content_mode(bad) is None, bad


def test_time_grammar_is_exact_and_narrowed():
    # Case-insensitive T/Z, -00:00 as UTC, exact fractions, no leap second.
    assert V.parse_rfc3339("2026-09-07t09:14:02.120z") == V.parse_rfc3339("2026-09-07T09:14:02.120Z")
    # RFC 3339 §4.3: `-00:00` is the UNKNOWN local offset, not UTC.
    assert V.parse_rfc3339("2026-09-07T09:14:02-00:00") is None
    assert V.parse_rfc3339("2026-09-07T09:14:02+00:00") == V.parse_rfc3339("2026-09-07T09:14:02Z")
    assert V.parse_rfc3339("2026-09-07T09:14:02.120-00:00") is None
    assert V.parse_rfc3339("2026-06-30T23:59:60Z") is None          # leap second: out of profile
    assert V.parse_rfc3339("2026-09-07T09:14:02.1234567891Z")[:2] != \
        V.parse_rfc3339("2026-09-07T09:14:02.1234567892Z")[:2]      # never truncated
    # The same instant written with different precision: equal instants, and the
    # digit count is kept separately (the lift rule needs both).
    coarse, fine = V.parse_rfc3339("2026-09-07T09:14:02.12Z"), V.parse_rfc3339("2026-09-07T09:14:02.120Z")
    assert coarse[:2] == fine[:2] and coarse[2] != fine[2]
    for bad in ("2026-09-07 09:14:02Z", "2026-09-07T09:14:02", "2026-13-01T00:00:00Z",
                "2026-09-07T09:14:02+24:00", "2026-09-07T09:14:02.Z", None, 7, ["x"]):
        assert V.parse_rfc3339(bad) is None, bad
    # Lift consistency: the same instant AND the same digits. The Z rendering is
    # the form rule of `producer_time` itself, so it is reported once, by that rule.
    assert V.validate_event(ext_event(ce(time="2026-09-07t09:14:02.120z"))) == []
    offset = V.validate_event(ext_event(ce(time="2026-09-07T09:14:02.120Z"),
                                        producer_time="2026-09-07T11:14:02.120+02:00"))
    assert len(offset) == 1 and "is not an RFC 3339 UTC time" in offset[0]
    assert errs_with("fractional digit", ext_event(ce(time="2026-09-07T09:14:02.12Z")))
    assert V.validate_event(ext_event(ce(time="2026-09-07T09:14:02.1234567891Z"),
                                      producer_time="2026-09-07T09:14:02.1234567891Z")) == []
    # Two events differing only in the tenth fractional digit are different
    # events: different instants, different retry identities.
    assert digest_of(GL_POLICY, ce(time="2026-09-07T09:14:02.1234567891Z")) != \
        digest_of(GL_POLICY, ce(time="2026-09-07T09:14:02.1234567892Z"))


def test_policy_components_are_validated_before_use():
    def policy_errs(**over):
        errs = []
        V.check_bridge_policy(dict(GL_POLICY, **over), errs)
        return errs

    assert policy_errs() == []
    # `base_uri` and `on_behalf_of_template` are deferred to v1.x.
    assert any("base_uri" in e for e in policy_errs(base_uri="https://h.test/"))
    assert any("on_behalf_of_template" in e for e in policy_errs(on_behalf_of_template="{source}/x"))
    for bad_ns in ({"scheme": "ht tp", "authority": "h.test", "path_prefix": "/x"},
                   {"scheme": "https", "authority": "[", "path_prefix": "/x"},
                   {"scheme": "https", "authority": "h.test:abc", "path_prefix": "/x"},
                   {"scheme": "https", "authority": "u@h.test", "path_prefix": "/x"},
                   {"scheme": "https", "authority": "[::1]", "path_prefix": "/x"},
                   {"scheme": "https", "authority": "h.test", "path_prefix": "x"},
                   {"scheme": "https", "authority": "h.test", "path_prefix": "/x?q=1"},
                   {"scheme": "https", "authority": "h.test", "path_prefix": "/x#f"},
                   {"authority": "h.test"}, "not-an-object", None, 7):
        assert any("namespaces[0]" in e for e in policy_errs(namespaces=[bad_ns])), bad_ns


def test_uri_helpers_never_raise_on_json_reachable_input():
    # urllib raises ValueError on some bracket / port forms; every entry point
    # that touches a URI must turn that into an ordinary validation error.
    hostile = ["https://[", "https://[::1]/x", "https://h.test:abc/x", "http://[:::]", "%ZZ",
               "https://u@@h.test/p", "", "urn:", "//h.test/x", 7, None, ["x"], {"k": "v"}]
    for bad in hostile:
        assert V.normalized_uri_parts(bad) is None or isinstance(V.normalized_uri_parts(bad), tuple), bad
        assert isinstance(V.namespace_match(GL_POLICY["namespaces"], bad), bool), bad
        assert isinstance(V.resolve_source(bad), tuple), bad
        errs = []
        V.check_bridge_policy(dict(GL_POLICY, base_uri=bad,
                                   namespaces=[{"scheme": "https", "authority": bad, "path_prefix": bad}]),
                              errs)
        assert errs, bad
        out = V.validate_bridge_ingress({"policy": dict(GL_POLICY, base_uri=bad),
                                         "request": single(ce(source=bad)),
                                         "response": {"status": 400, "body": {"error": "x"}},
                                         "expected": "reject"})
        assert isinstance(out, list) and out, bad


def test_commit_invariants_of_one_transaction():
    a, b, c = ce(id="A"), ce(id="B"), ce(id="C")
    out = outcome(batch([a, b, c]))
    envelopes = []
    for i, cls in enumerate(out["classes"]):
        env = ext_event(cls["cand"]["payload"], event_id=f"01JADZ8Q2K7B9V6X0M3F5R8T0{i}",
                        producer_seq=2 + i, routing=GL_POLICY["routing"],
                        context={**ext_event()["context"], "source_policy": "gitlab-hooks"},
                        subject=cls["cand"]["payload"]["subject"])
        envelopes.append(env)

    def commit_errs(envs, state=None):
        errs = []
        V.check_admitted_envelopes(GL_POLICY, out["classes"], envs, "response", errs,
                                   state if state is not None else V.commit_state({}))
        return errs

    assert commit_errs(envelopes) == []
    # A repeated event_id, a non-contiguous run, and a second stream all fail.
    dup = copy.deepcopy(envelopes)
    dup[1]["event_id"] = dup[0]["event_id"]
    assert any("already spent" in e for e in commit_errs(dup))
    gaps = copy.deepcopy(envelopes)
    for i, seq in enumerate((12, 22, 32)):
        gaps[i]["producer_seq"] = seq
    assert any("CONTIGUOUS" in e for e in commit_errs(gaps))
    other_stream = copy.deepcopy(envelopes)
    other_stream[1]["stream_id"] = "01JADZSTRMBKM4P6R8S0V2W4XR"
    assert any("one transaction commits to one stream" in e for e in commit_errs(other_stream))
    other_host = copy.deepcopy(envelopes)
    other_host[2]["context"] = {**other_host[2]["context"], "host_id": "01JADZH0STBKM4P6R8S0V2W4XS"}
    assert any("one transaction commits to one stream" in e for e in commit_errs(other_host))
    # An event_id the durable mapping already holds is not fresh, and a commit
    # never restarts the sequence behind an earlier arrival's last.
    spent = V.commit_state({("s", "i"): {"event_id": envelopes[0]["event_id"]}})
    assert any("already spent" in e for e in commit_errs(envelopes, spent))
    behind = V.commit_state({})
    behind["last_seq"] = 9
    assert any("DENSE per epoch" in e for e in commit_errs(envelopes, behind))


def test_prior_rows_are_unique(tmp_path):
    fixture = bridge_fixture("ingress-exact-retry-after-compaction")
    assert "BRIDGE INGRESS" not in corpus_with(tmp_path, fixture)
    dup_key = copy.deepcopy(fixture)
    dup_key["prior"].append(copy.deepcopy(dup_key["prior"][0]))
    assert "repeats the mapping key" in corpus_with(tmp_path, dup_key)
    dup_eid = copy.deepcopy(fixture)
    row = copy.deepcopy(dup_eid["prior"][0])
    row["id"] = "gl-pipeline-other"
    dup_eid["prior"].append(row)
    assert "is already used by another" in corpus_with(tmp_path, dup_eid)


def test_batch_commit_fixture_mutations_are_caught(tmp_path):
    good = bridge_fixture("ingress-batch-admitted-in-order")
    assert "BRIDGE INGRESS" not in corpus_with(tmp_path, good)
    dup = copy.deepcopy(good)
    dup["admitted"][1]["event_id"] = dup["admitted"][0]["event_id"]
    dup["response"]["body"]["results"][1]["event_id"] = dup["admitted"][0]["event_id"]
    assert "already spent" in corpus_with(tmp_path, dup)
    gaps = copy.deepcopy(good)
    for i, seq in enumerate((12, 22, 32)):
        gaps["admitted"][i]["producer_seq"] = seq
    assert "CONTIGUOUS" in corpus_with(tmp_path, gaps)
    moved = copy.deepcopy(good)
    moved["admitted"][2]["stream_id"] = "01JADZSTRMZZK4P6R8S0V2W4X7"
    assert "one transaction commits to one stream" in corpus_with(tmp_path, moved)


# =============================================================================
# A stream that is dense ACROSS commits, scheme-independent RFC 3986 §5.2
# reference resolution, canonical base64url, and the unknown local offset.
# =============================================================================

def test_producer_seq_is_dense_across_commits():
    out = outcome(single(ce()))
    def env_at(seq, event_id):
        return ext_event(out["classes"][0]["cand"]["payload"], event_id=event_id, producer_seq=seq,
                         routing=GL_POLICY["routing"], subject=ce()["subject"],
                         context={**ext_event()["context"], "source_policy": "gitlab-hooks"})

    def commit(seq, event_id, state):
        errs = []
        V.check_admitted_envelopes(GL_POLICY, out["classes"], [env_at(seq, event_id)], "response",
                                   errs, state)
        return errs

    # Adjacent commits are dense: 2 then 3. A jump 3 -> 99 is a GAP: a check
    # for "strictly greater" alone would accept it.
    state = V.commit_state({})
    assert commit(2, "01JADZ8Q2K7B9V6X0M3F5R8T01", state) == []
    assert commit(3, "01JADZ8Q2K7B9V6X0M3F5R8T02", state) == []
    gap = V.commit_state({})
    assert commit(2, "01JADZ8Q2K7B9V6X0M3F5R8T03", gap) == []
    assert any("DENSE per epoch" in e for e in commit(99, "01JADZ8Q2K7B9V6X0M3F5R8T04", gap))
    # `bridge_stream` pins the durable prior state: after 7, only 8 continues it.
    stream = {"actor": {"kind": "service", "id": SV}, "stream_id": S, "stream_epoch": 1,
              "host_id": H, "last_producer_seq": 7}
    assert any("DENSE per epoch" in e
               for e in commit(9, "01JADZ8Q2K7B9V6X0M3F5R8T05", V.commit_state({}, stream)))
    assert commit(8, "01JADZ8Q2K7B9V6X0M3F5R8T06", V.commit_state({}, stream)) == []
    # ... and the identity too: a commit on another stream is not this bridge's.
    other = dict(stream, stream_id="01JADZSTRMBKM4P6R8S0V2W4XR")
    assert any("one transaction commits to one stream" in e
               for e in commit(8, "01JADZ8Q2K7B9V6X0M3F5R8T07", V.commit_state({}, other)))


def test_bridge_stream_field_is_validated(tmp_path):
    good = bridge_fixture("ingress-arrivals-dense-across-commits")
    assert "BRIDGE INGRESS" not in corpus_with(tmp_path, good)
    # The declared prior sequence is load-bearing: 7 -> 8, 9 is the only walk.
    shifted = copy.deepcopy(good)
    shifted["bridge_stream"]["last_producer_seq"] = 6
    assert "DENSE per epoch" in corpus_with(tmp_path, shifted)
    jumped = copy.deepcopy(good)
    jumped["arrivals"][1]["admitted"][0]["producer_seq"] = 99
    assert "DENSE per epoch" in corpus_with(tmp_path, jumped)
    for bad in ({"actor": {"kind": "agent", "id": A}}, {"last_producer_seq": 0}, {"stream_id": "nope"},
                {"stream_epoch": "1"}, {"host_id": None}, {"unknown": 1}):
        broken = copy.deepcopy(good)
        broken["bridge_stream"].update(bad)
        assert "BRIDGE INGRESS" in corpus_with(tmp_path, broken), bad
    for bad in ("x", 7, ["x"]):
        broken = dict(copy.deepcopy(good), bridge_stream=bad)
        assert "bridge_stream" in corpus_with(tmp_path, broken), bad


def test_reference_resolution_is_the_generic_rfc3986_algorithm():
    # Relative-source resolution is not part of v1: the v1 ingress path does not
    # call the helper, and only the deferred fixtures use its result.
    # RFC 3986 §5.4.1 normal examples, and the SAME expectations under a scheme
    # `urllib.parse.urljoin` does not know (it would return the reference
    # unresolved, so a `trenza://` policy could never accept a relative source).
    normal = {"g": "/b/c/g", "./g": "/b/c/g", "g/": "/b/c/g/", "/g": "/g", "?y": "/b/c/d;p?y",
              "g?y": "/b/c/g?y", ";x": "/b/c/;x", "g;x": "/b/c/g;x", ".": "/b/c/", "./": "/b/c/",
              "..": "/b/", "../": "/b/", "../g": "/b/g", "../..": "/", "../../": "/", "../../g": "/g"}
    for scheme in ("http", "trenza", "x-vendor+w"):
        base = f"{scheme}://a/b/c/d;p?q"
        assert V.resolve_reference(base, "//g") == f"{scheme}://g"
        for ref, tail in normal.items():
            assert V.resolve_reference(base, ref) == f"{scheme}://a{tail}", (scheme, ref)
    # An absolute reference is already the target; a broken one resolves to None.
    assert V.resolve_reference("http://a/b/", "https://h.test/x") == "https://h.test/x"
    for bad in ("https://[", "%ZZ", None, 7, ["x"]):
        assert V.resolve_reference("http://a/b/", bad) is None, bad
        assert V.resolve_reference(bad, "g") is None, bad
    assert V.resolve_reference("/not-absolute", "g") is None


def test_canonical_base64url_is_required_and_never_raises():
    assert V.is_canonical_b64url("QQ") and V.is_canonical_b64url("AQIDBA")
    for bad in ("A", "_____", "QR", "QQ=", "QQ==", "A/B", "a b", "", None, 7, ["QQ"], {"k": "v"}):
        assert not V.is_canonical_b64url(bad), bad          # length ≡ 1 mod 4, pad bits, padding, …
    # The §11.3 coherence rule uses it, so a non-canonical inline body is an
    # ordinary `payload_content_type_incoherent` rejection.
    assert errs_with("incoherent", base(content_type="image/png", payload="A"))
    assert errs_with("incoherent", base(content_type="image/png", payload="_____"))
    assert V.validate_event(base(content_type="image/png", payload="QQ")) == []
    # ... and egress refuses instead of raising, whatever the stored value is.
    for payload in ("A", "_____", "QR", "QQ=", "", "not base64url!"):
        event = native(content_type="image/png", payload=payload)
        assert V.project_cloudevent(event) == (None, "egress_incoherent"), payload
        errs = V.validate_bridge_egress({"event": event, "expected": "accept", "cloudevent": {}})
        assert errs and isinstance(errs, list), payload


def test_unknown_local_offset_is_time_malformed():
    assert outcome(single(ce(time="2026-09-07T09:14:02.120-00:00")))["code"] == "time_malformed"
    assert outcome(single(ce(time="2026-09-07T09:14:02.120+00:00")))["kind"] == "ok"
    assert V.check_cloudevent(ce(time="2026-09-07T09:14:02-00:00"), stored=True)[0][0] == "time_malformed"
    # `+00:00` and `Z` name the same instant, so both lift to the same envelope.
    plus = ext_event(ce(time="2026-09-07T09:14:02.120+00:00"))
    assert V.validate_event(plus) == [] and plus["producer_time"].endswith("Z")
    assert errs_with("date-time", ext_event(ce(time="2026-09-07T09:14:02.120-00:00")))


# =============================================================================
# Closed grammars consume the WHOLE scalar and control characters never reach a
# URI parser, `content_type` is the media-type grammar and the projection is
# validated as a stored CloudEvent, totality over arbitrary JSON in `prior` /
# `admitted` / `bridge_stream`, and the closed ingress-result schema.
# =============================================================================

def test_no_closed_grammar_accepts_a_terminal_line_feed():
    # `re.match(..."$")` accepts a trailing "\n"; every closed grammar here uses
    # fullmatch / \Z, so the complete scalar must be consumed.
    assert not V.is_ulid(A + "\n") and V.is_ulid(A)
    assert not V.is_uuid7(UUID7 + "\n")
    assert not V.is_abs_uri(GH_SRC + "\n") and V.is_abs_uri(GH_SRC)
    assert not V.is_abs_uri_with_fragment("https://s.test/p.json#/defs\n")
    assert not V.is_hier_abs_uri(GH_SRC + "\n")
    assert not V.is_canonical_b64url("QQ\n") and V.is_canonical_b64url("QQ")
    assert not V.is_std_base64("aGk=\n") and V.is_std_base64("aGk=")
    assert not V.is_media_type("application/json\n") and V.is_media_type("application/json")
    assert V.parse_rfc3339("2026-09-07T09:14:02.120Z\n") is None
    assert V.parse_uri_reference("g\n") is None and V.parse_uri_reference("g") is not None
    assert V.resolve_reference("http://a/b/", "g\n") is None
    assert V.normalized_uri_parts(GH_SRC + "\n") is None
    assert not V.namespace_match(GL_POLICY["namespaces"], GH_SRC + "\n")
    # ... and through the envelope grammar: ULIDs, times, digests, store labels,
    # the policy name, extension names, content types.
    assert errs_with("ULID", base(event_id="01JADZ8Q2K7B9V6X0M3F5R8T2C\n"))
    assert errs_with("RFC 3339", base(producer_time="2026-09-04T18:20:05.120Z\n"))
    assert errs_with("core_digest", base(core_digest="sha256:" + "0" * 64 + "\n"))
    assert errs_with("store_label", stream_start(payload={"store_label": "default\n",
                                                          "protocol_capabilities": ["v1"]}))
    assert errs_with("media-type grammar", base(content_type="text/plain\n"))
    assert errs_with("source_policy", ext_event(context={**ext_event()["context"],
                                                         "source_policy": "gitlab-hooks\n"}))
    # A control character in an extension NAME is caught as a control character
    # (predicates run control-before-grammar); the name grammar itself is
    # exercised by a name that is merely out of the alphabet.
    assert errs_with("control character", ext_event(ce(**{"trace\n": "x"})))
    assert errs_with("[a-z0-9]+", ext_event(ce(**{"Trace": "x"})))


def test_control_characters_never_reach_a_uri_parser():
    # `urlsplit` STRIPS \t, \n and \r, so a namespace decision could be made on
    # a different string from the stored one. Every screened scalar rejects them
    # before any parsing or normalization.
    for ctrl in ("\n", "\r", "\t", "\x00", "\x1f", "\x7f"):
        assert V.has_control("x" + ctrl) and not V.has_control("x")
        assert V.resolve_source(GH_SRC + ctrl) == (None, "malformed_cloudevent"), ctrl
        assert V.normalized_uri_parts(GH_SRC + ctrl) is None, ctrl
        assert outcome(single(ce(source=GH_SRC + ctrl)))["code"] == "malformed_cloudevent", ctrl
        assert errs_with("control character", ext_event(ce(subject="p" + ctrl))), ctrl
        assert errs_with("control character", ext_event(ce(id="gl-1" + ctrl))), ctrl
        assert errs_with("control character", ext_event(ce(**{"trace": "x" + ctrl}))), ctrl
        errs = []
        V.check_bridge_policy(dict(GL_POLICY, namespaces=[
            {"scheme": "https", "authority": "hooks.example.test" + ctrl, "path_prefix": "/hooks"}]), errs)
        assert any("control character" in e for e in errs), ctrl
    # A control character in `time` is reported as time_malformed, its own code.
    assert V.check_cloudevent(ce(time="2026-09-07T09:14:02.120Z\n"), stored=True)[0][0] == "time_malformed"
    assert outcome(single(ce(time="2026-09-07T09:14:02.120Z\n")))["code"] == "time_malformed"


def test_content_type_grammar_is_enforced_and_the_projection_is_validated():
    assert errs_with("media-type grammar", base(content_type="garbage"))
    assert errs_with("media-type grammar", base(content_type="application/json;"))
    assert V.REASON_TOKEN["content_type_invalid"] == "media-type grammar"
    assert V.validate_event(base(content_type="application/json", payload={"k": 1})) == []
    # The `garbage` + `"QQ"` mutation: the event does not validate, and the
    # projection it WOULD produce is not a valid stored CloudEvent either — the
    # egress shape checks that with the same validator.
    broken = native(content_type="garbage", payload="QQ")
    assert any("media-type grammar" in e for e in V.validate_event(broken))
    projected, reason = V.project_cloudevent(broken)
    assert reason is None and projected["datacontenttype"] == "garbage"
    assert [c for c, _ in V.check_cloudevent(projected, stored=True)] == ["malformed_cloudevent"]
    errs = V.validate_bridge_egress({"event": broken, "expected": "accept", "cloudevent": projected})
    assert any("projected CloudEvent" in e for e in errs) and any("event:" in e for e in errs)


def test_prior_and_admitted_are_total_over_arbitrary_json():
    junk = [[], {}, 1, None, True, ["x"], {"k": "v"}]
    for bad in junk:
        errs = []
        mapping = V.prior_mapping([{"source": bad, "id": bad, "admitted_digest": bad,
                                    "event_id": bad, "queued_at": bad}], errs)
        assert errs and isinstance(mapping, dict), bad
        state = V.commit_state(mapping, {"actor": bad, "stream_id": bad, "stream_epoch": bad,
                                         "host_id": bad, "last_producer_seq": bad})
        # `last_seq` reaches arithmetic, so only a real integer is ever seeded.
        assert isinstance(state["event_ids"], set), bad
        assert state["last_seq"] is None or V.is_int(state["last_seq"]), bad
        assert isinstance(V.identity_tuple(bad, bad, bad, bad), tuple), bad
        out = outcome(single(ce()))
        env = ext_event(out["classes"][0]["cand"]["payload"], event_id=bad, stream_id=bad,
                        subject=ce()["subject"], routing=GL_POLICY["routing"],
                        context={**ext_event()["context"], "source_policy": "gitlab-hooks"})
        errs = []
        V.check_admitted_envelopes(GL_POLICY, out["classes"], [env], "response", errs, state)
        assert errs, bad
        # ... and through the whole fixture entry point, arrivals included.
        for shape in ({"prior": [{"source": bad, "id": bad, "admitted_digest": bad, "event_id": bad,
                                  "queued_at": bad}], "request": single(ce()),
                       "response": {"status": 201, "body": {}}, "admitted": [env]},
                      {"bridge_stream": bad, "arrivals": [{"request": single(ce()),
                                                           "response": {"status": 201, "body": {}},
                                                           "admitted": bad}]}):
            got = V.validate_bridge_ingress({"policy": GL_POLICY, "expected": "accept", **shape})
            assert isinstance(got, list) and got, (bad, shape)


def test_ingress_result_objects_are_closed_and_integer_typed(tmp_path):
    batch_fx = bridge_fixture("ingress-batch-admitted-in-order")
    assert "BRIDGE INGRESS" not in corpus_with(tmp_path, batch_fx)
    for count in (False, True, "3", 3.0, None, [3]):
        mutated = copy.deepcopy(batch_fx)
        mutated["response"]["body"]["count"] = count
        assert "must be the JSON INTEGER member count" in corpus_with(tmp_path, mutated), count
    for index in (False, "0", None, [0]):
        mutated = copy.deepcopy(batch_fx)
        mutated["response"]["body"]["results"][0]["index"] = index
        assert "`index` is a JSON integer" in corpus_with(tmp_path, mutated), index
    extra_result = copy.deepcopy(batch_fx)
    extra_result["response"]["body"]["results"][1]["queued_at"] = "2026-09-07T09:14:02.480Z"
    assert "a result entry is exactly {index, status, event_id}" in corpus_with(tmp_path, extra_result)
    # The same for a batch error body's `members` entries.
    conflict = bridge_fixture("ingress-batch-unequal-duplicate-rejected")
    assert "BRIDGE INGRESS" not in corpus_with(tmp_path, conflict)
    extra_member = copy.deepcopy(conflict)
    extra_member["response"]["body"]["members"][0]["hint"] = "member 2"
    assert "a `members` entry is exactly {index, error}" in corpus_with(tmp_path, extra_member)
    bool_index = copy.deepcopy(conflict)
    bool_index["response"]["body"]["members"][0]["index"] = False
    assert "members index" in corpus_with(tmp_path, bool_index)
    not_an_object = copy.deepcopy(conflict)
    not_an_object["response"]["body"]["members"] = ["member 2"]
    assert "a `members` entry is exactly {index, error}" in corpus_with(tmp_path, not_an_object)


# =============================================================================
# RFC 3986 `path-noscheme`, the members comparison over mixed JSON types, the
# normative error precedence, and control characters in a Content-Type / media
# type. test_jcs_is_rfc8785_in_full above covers the RFC 8785 canonicalizer.
# =============================================================================

def test_relative_reference_has_no_colon_in_its_first_segment():
    # RFC 3986 §4.2: `:foo` and `a:b/c` are not relative references — the first
    # would read as an empty scheme, the second as scheme `a`.
    assert V.parse_uri_reference(":foo") is None
    assert V.parse_uri_reference("a:b/c")["scheme"] == "a"      # a URI, never relative
    for ok in ("./a:b", "a/b:c", "/a:b", "g", "?y", "", "//h.test/a:b"):
        parsed = V.parse_uri_reference(ok)
        assert parsed is not None, ok
    assert V.parse_uri_reference("./a:b")["scheme"] is None     # ... and relative
    assert V.parse_uri_reference("a/b:c")["scheme"] is None
    # Through the ingress path: a colon-first-segment source is malformed, while
    # the valid relative forms are `source_unresolvable` in v1.
    assert outcome(single(ce(source=":foo")))["code"] == "malformed_cloudevent"
    assert V.resolve_source(":foo") == (None, "malformed_cloudevent")
    assert V.resolve_source("./a:b") == (None, "source_unresolvable")
    assert V.resolve_reference("http://a/b/c/d;p?q", ":foo") is None


def test_members_comparison_is_total_over_mixed_json():
    conflict = bridge_fixture("ingress-batch-unequal-duplicate-rejected")
    valid = copy.deepcopy(conflict["response"]["body"]["members"][0])
    for bad in ({"index": {}, "error": []}, {"index": "0"}, {"index": 0, "error": None},
                {"index": True, "error": "source_id_conflict"}, ["not an object"], None, 7):
        mutated = copy.deepcopy(conflict)
        mutated["response"]["body"]["members"] = [valid, bad]
        errs = V.validate_bridge_ingress(mutated)     # must diagnose, never raise
        assert errs and all(isinstance(e, str) for e in errs), bad


def test_error_precedence_is_total_and_by_member_index():
    # Within one member: rule 1, then rules 2-5, then rule 6, then resolution,
    # then namespace (§15.3, ingress response). The order is the reference
    # profile's (a SHOULD in v1); the validator recomputes it.
    unknown_scheme = ce(specversion="0.3", time="not-a-time", source="urn:example:x")
    assert outcome(single(unknown_scheme))["code"] == "unsupported_specversion"
    assert outcome(single(ce(time="not-a-time", source="urn:example:x")))["code"] == "time_malformed"
    assert outcome(single(ce(source="urn:example:x")))["code"] == "source_unauthorized"
    # rule 6 (`too_large`) sits AFTER rules 1-5 and BEFORE resolution.
    small = dict(GL_POLICY, max_event_bytes=64)
    assert outcome(single(ce(specversion="0.3")), policy=small)["code"] == "unsupported_specversion"
    assert outcome(single(ce(source="urn:example:x")), policy=small)["code"] == "too_large"
    # A control character is rule 2, so rule 1 still wins over it.
    assert outcome(single(ce(specversion="0.3", subject="p\n")))["code"] == "unsupported_specversion"
    assert outcome(single(ce(subject="p\n")))["code"] == "malformed_cloudevent"
    # Across a batch the top-level code follows the lowest INDEX, not a ranking
    # of codes: the same two members reordered answer differently.
    forward = outcome(batch([ce(id="A", specversion="0.3"), ce(id="B", time="nope")]))
    assert forward["code"] == "unsupported_specversion"
    assert forward["members"] == [(0, "unsupported_specversion"), (1, "time_malformed")]
    reverse = outcome(batch([ce(id="B", time="nope"), ce(id="A", specversion="0.3")]))
    assert reverse["code"] == "time_malformed"
    assert reverse["members"] == [(0, "time_malformed"), (1, "unsupported_specversion")]


def test_control_characters_in_content_types_and_data():
    # A Content-Type header is matched as received: no stripping, so a control
    # character is 415 rather than an accepted media type.
    for ctrl in ("\n", "\r", "\t", "\x00", "\x7f"):
        assert V.content_mode("application/cloudevents+json" + ctrl) is None, ctrl
        assert V.content_mode("application/cloudevents+json; charset=utf-8" + ctrl) is None, ctrl
        assert not V.is_media_type("application/json" + ctrl), ctrl
        assert not V.is_media_type("application/json;" + ctrl + "charset=utf-8"), ctrl
        assert errs_with("media-type grammar", base(content_type="text/plain" + ctrl)), ctrl
    # Ordinary SP as OWS around a parameter stays legal (RFC 7231).
    assert V.content_mode("application/cloudevents+json ; charset = utf-8 ") == "single"
    # Every context attribute rejects them; `data` is exempt and carried verbatim.
    for attr in ("id", "type", "subject", "datacontenttype", "dataschema"):
        assert errs_with("control character", ext_event(ce(**{attr: "x\n"}))), attr
    assert errs_with("control character", ext_event(ce(trace="x\x01")))
    assert errs_with("control character", ext_event(ce(**{"tra\nce": "x"})))
    opaque = ce(data={"text": "line one\nline two\ttabbed\x00", "nested": ["a\rb"]})
    assert V.validate_event(ext_event(opaque)) == []
    assert outcome(single(opaque))["kind"] == "ok"


# =============================================================================
# The closed JSON domain of rule 0, the four-digit UTC year range, and
# attribute-major predicate order within rules 2-4.
# =============================================================================

def domain_ok(text):
    """Parse a JSON document the way rule 0 requires and report its problems."""
    try:
        return V.json_domain_problems(V.loads_json_document(text))
    except ValueError as exc:            # a non-JSON constant
        return [str(exc)]


def test_rule_zero_closes_the_json_domain():
    # (a) no repeated member name, at any depth
    for text in ('{"a":1,"a":2}', '{"o":{"a":1,"a":2}}', '{"l":[{"a":1,"a":2}]}',
                 '{"o":{"p":{"q":[0,{"a":null,"a":null}]}}}'):
        assert domain_ok(text), text
    assert domain_ok('{"a":1,"b":2}') == []
    # (b) no lone surrogate, literal or escaped, anywhere — keys included
    for text in ('{"s":"\\ud83d"}', '{"s":"\\udc00"}', '{"s":"a\\udfffb"}', '{"\\ud800":1}'):
        assert domain_ok(text), text
    assert domain_ok('{"s":"\\ud83d\\ude00"}') == []      # a proper surrogate PAIR
    assert domain_ok('{"s":"\\u20ac\\u007f"}') == []
    # (c) every number exactly representable as binary64
    assert domain_ok('{"n":9007199254740992}') == []      # 2^53
    assert domain_ok('{"n":-9007199254740992}') == []     # -2^53
    assert domain_ok('{"n":9007199254740993}')            # 2^53 + 1
    assert domain_ok('{"n":1000000000000000000000000000000}')   # 10^30
    assert domain_ok('{"n":1e308}') == []
    assert domain_ok('{"n":1e400}')                       # parses to an infinity
    assert domain_ok('{"n":-1e400}')
    assert domain_ok('{"n":0.1}') == [] and domain_ok('{"n":-0.0}') == []
    assert domain_ok('{"n":NaN}') and domain_ok('{"n":Infinity}')
    # Rule 0 runs BEFORE rule 1 and reports `malformed_cloudevent`.
    domain_broken = V.loads_json_document('{"specversion":"0.3","data":{"a":1,"a":2}}')
    assert V.check_cloudevent(domain_broken, stored=False)[0][0] == "malformed_cloudevent"
    # ... and it holds for a stored payload just as much as an arriving one.
    assert [c for c, _ in V.check_cloudevent(ce(data={"n": 2 ** 53 + 1}), stored=True)] == \
        ["malformed_cloudevent"]
    assert V.validate_event(ext_event(ce(data={"n": 2 ** 53 + 1})))
    assert V.validate_event(ext_event(ce(data={"n": 2 ** 53}))) == []


def test_body_text_states_what_a_parsed_body_cannot(tmp_path):
    duplicate = bridge_fixture("ingress-data-duplicate-member-rejected")
    assert "BRIDGE INGRESS" not in corpus_with(tmp_path, duplicate)
    assert "body_text" in duplicate["request"] and "body" not in duplicate["request"]
    # `body_text` takes precedence and is parsed with the rule-0 hooks.
    repaired = copy.deepcopy(duplicate)
    repaired["request"]["body_text"] = repaired["request"]["body_text"].replace(
        '"status": "success", "status": "failed"', '"status": "success"')
    assert "does not match the recomputed outcome" in corpus_with(tmp_path, repaired)
    # A document that is not JSON at all refuses the whole request, naming no member.
    not_json = copy.deepcopy(duplicate)
    not_json["request"]["body_text"] = "{oops"
    assert "BRIDGE INGRESS" not in corpus_with(tmp_path, not_json)
    for bad in (7, None, ["{}"], {"a": 1}):
        broken = copy.deepcopy(duplicate)
        broken["request"]["body_text"] = bad
        assert "body_text" in corpus_with(tmp_path, broken), bad


def test_utc_year_range_is_four_digits():
    assert V.parse_rfc3339("9999-12-31T23:59:59Z") is not None
    assert V.parse_rfc3339("0001-01-01T00:00:00Z") is not None
    assert V.parse_rfc3339("9999-12-31T23:59:59-23:59") is None      # year 10000 in UTC
    assert V.parse_rfc3339("0001-01-01T00:00:00+23:59") is None      # year 0000 in UTC
    # The offsets that stay inside the range are still fine.
    assert V.parse_rfc3339("9999-12-31T23:59:59+23:59") is not None
    assert V.parse_rfc3339("0001-01-01T00:00:00-23:59") is not None
    assert outcome(single(ce(time="9999-12-31T23:59:59-23:59")))["code"] == "time_malformed"
    assert outcome(single(ce(time="0001-01-01T00:00:00+23:59")))["code"] == "time_malformed"
    assert outcome(single(ce(time="9999-12-31T23:59:59Z")))["kind"] == "ok"


def test_attribute_major_predicate_order():
    # An all-broken event, peeled one attribute at a time: the reported code is
    # always the earliest attribute in the documented order, and within an
    # attribute the predicates run presence → not-null → type → control →
    # grammar (§15.3, ingress response precedence).
    broken = ce(specversion="0.3", id=DROP, source="https://h.test/x#f", type="",
                subject="s\n", time="nope", datacontenttype="application/json;",
                dataschema="schemas/rel.json", meta={"k": 1})
    peel = [("unsupported_specversion", {}),                                  # rule 1
            ("malformed_cloudevent", {"specversion": "1.0"}),                 # id missing
            ("malformed_cloudevent", {"id": "gl-1"}),                         # source fragment
            ("malformed_cloudevent", {"source": GH_SRC}),                     # type empty
            ("malformed_cloudevent", {"type": "com.example.t"}),              # subject control
            ("time_malformed", {"subject": "s"}),                             # time grammar
            ("malformed_cloudevent", {"time": "2026-09-07T09:14:02Z"}),       # datacontenttype
            ("malformed_cloudevent", {"datacontenttype": "application/json"}),  # dataschema
            ("malformed_cloudevent", {"dataschema": "https://s.test/a.json"}),  # extension value
            (None, {"meta": "ok"})]
    current = dict(broken)
    for want, repair in peel:
        current.update({k: v for k, v in repair.items()})
        current = {k: v for k, v in current.items() if v is not DROP}
        problems = V.check_cloudevent(current, stored=False)
        got = problems[0][0] if problems else None
        assert got == want, (repair, problems[:1])
    # The two documented examples, end to end.
    assert outcome(single(ce(id=DROP, time="2026-09-07T09:14:02.120Z\n")))["code"] == \
        "malformed_cloudevent"
    assert outcome(single(ce(time="07/09/2026 09:14",
                             datacontenttype="application/json;")))["code"] == "time_malformed"
    # Extensions are reported in UTF-16 name order, like the JCS members.
    assert V.ce_extension_names({"b": 1, "a": 2, "\U0001f600": 3, "￿": 4}) == \
        ["a", "b", "\U0001f600", "￿"]


# =============================================================================
# The closed JSON domain and the
# no-control-character rule on the projected strings close native admission, so
# egress is TOTAL — every accepted native event projects to a valid CloudEvent
# — and the namespace port is compared by decimal value.
# =============================================================================

def test_json_domain_covers_the_whole_envelope():
    assert V.REASON_TOKEN["json_domain_violation"] == "JSON domain"
    assert errs_with("JSON domain", base(content_type="application/json",
                                         payload={"n": 2 ** 53 + 1}))
    assert V.validate_event(base(content_type="application/json", payload={"n": 2 ** 53})) == []
    attachment = {"digest": {"alg": "sha-256", "value": "3q2-7w"}, "byte_length": 2 ** 53 + 1,
                  "media_type": "application/x-ndjson"}
    oversized = base(attachment=attachment)
    oversized.pop("payload")
    assert errs_with("JSON domain", oversized)
    assert errs_with("JSON domain", base(priority=2 ** 53 + 1))
    assert errs_with("JSON domain", base(ext={"vendor": {"count": 10 ** 30}}))
    assert errs_with("JSON domain", base(content_type="application/json", payload={"s": "\ud83d"}))
    assert V.validate_event(base(content_type="application/json",
                                 payload={"s": "\U0001f600", "f": 1.5, "neg": -0.0})) == []


def test_input_text_carries_a_repeated_member_name(tmp_path):
    import io
    import json as _json2
    fx = tmp_path / "conformance" / "fixtures"
    fx.mkdir(parents=True)
    text = _json2.dumps(base(content_type="application/json", payload={"a": 1}))
    duplicated = text.replace('"payload": {"a": 1}', '"payload": {"a": 1, "a": 2}')
    fixture = {"id": "dup", "category": "envelope", "description": "d", "expected": "reject",
               "reject_reason": "json_domain_violation", "grammar_reject": True,
               "input_text": duplicated}
    (fx / "dup.json").write_text(_json2.dumps(fixture))
    out, err = io.StringIO(), io.StringIO()
    V.validate(tmp_path, out, err)
    assert "GRAMMAR REJECT NOT ENFORCED" not in err.getvalue()
    assert "REJECT REASON MISMATCH" not in err.getvalue()
    # Without the duplicate the same document is a valid event, so the fixture's
    # claim rests on the raw text and nothing else.
    repaired = dict(fixture, input_text=text)
    (fx / "dup.json").write_text(_json2.dumps(repaired))
    out, err = io.StringIO(), io.StringIO()
    V.validate(tmp_path, out, err)
    assert "GRAMMAR REJECT NOT ENFORCED" in err.getvalue()
    for bad in (7, None, ["{}"], "{oops"):
        (fx / "dup.json").write_text(_json2.dumps(dict(fixture, input_text=bad)))
        out, err = io.StringIO(), io.StringIO()
        V.validate(tmp_path, out, err)
        assert "INPUT_TEXT" in err.getvalue(), bad


def test_projected_strings_carry_no_control_character():
    assert V.REASON_TOKEN["envelope_control_character"] == "control character"
    for ctrl in ("\n", "\r", "\t", "\x00", "\x1f", "\x7f"):
        assert errs_with("control character", base(type="message" + ctrl)), ctrl
        assert errs_with("control character", base(subject="server" + ctrl)), ctrl
        # ... including on an unknown minor-extension type: it is about the string.
        assert errs_with("control character", base(type="vendor.thing" + ctrl, schema_minor=1)), ctrl
    assert V.validate_event(base(subject="server-17")) == []


def test_egress_is_total_over_accepted_native_events():
    """No event the validator accepts can be refused by the projection, and the
    document it emits always passes the stored-CloudEvent validator."""
    raw = bytes([0x01, 0x02, 0x03, 0x04])
    attachment = {"digest": {"alg": "sha-256", "value": "3q2-7w"}, "byte_length": 5242880,
                  "media_type": "application/x-ndjson", "locator": "trenza-cas://d/3q2-7w",
                  "capability": "cap-token"}
    bodyless = base(type="heartbeat")
    bodyless.pop("payload")
    attached = base(content_type="application/x-ndjson", attachment=attachment)
    attached.pop("payload")
    candidates = [
        base(),                                                          # text/plain
        base(subject="example/event-store#1284"),
        base(content_type="application/json", payload={"k": [1, None, True]}),
        base(content_type="application/json", payload={"f": 1.5, "neg": -0.0, "big": 2 ** 53}),
        base(content_type="application/json", payload={"\U0001f600": "grin", "￿": "nc"}),
        base(content_type="application/json", payload="a string is a JSON value"),
        base(content_type="text/markdown", payload="**bold**"),
        base(content_type="application/octet-stream",
             payload=base64.urlsafe_b64encode(raw).rstrip(b"=").decode()),
        base(content_type="application/json; charset=utf-8", payload={"k": 1}),
        base(content_encoding="gzip", content_type="application/json", payload={"k": 1}),
        base(type="vendor.thing", schema_minor=1, content_type="application/json", payload={"k": 1}),
        base(producer_time="0001-01-01T00:00:00Z"),
        base(producer_time="9999-12-31T23:59:59.999999999Z"),
        bodyless,
        attached,
        ext_event(),                                                     # an external.* event
        ext_event(ce(time=DROP)),
        # ... and events that have no valid projection: admission must REFUSE them.
        base(type="message\n"), base(subject="s\n"), base(content_type="garbage"),
        base(content_type="application/json", payload={"n": 2 ** 53 + 1}),
        base(content_type="image/png", payload="A"),
        base(producer_time="2026-06-30T23:59:60Z"),
        base(content_type="application/json", payload={"s": "\udc00"}),
    ]
    accepted = 0
    for event in candidates:
        if V.validate_event(event):
            continue                       # refused at admission: nothing to project
        accepted += 1
        projected, reason = V.project_cloudevent(event)
        assert reason is None, event.get("content_type")
        assert V.check_cloudevent(projected, stored=True) == [], (event, projected)
    assert accepted >= 15, accepted


def test_namespace_port_is_compared_by_decimal_value():
    ns = GL_POLICY["namespaces"]
    for source in ("https://hooks.example.test/hooks/gitlab",
                   "https://hooks.example.test:443/hooks/gitlab",
                   "https://hooks.example.test:0443/hooks/gitlab",
                   "https://hooks.example.test:00443/hooks/gitlab",
                   "https://hooks.example.test:/hooks/gitlab"):
        assert V.normalized_uri_parts(source)[1] == "hooks.example.test", source
        assert V.namespace_match(ns, source), source
    # A non-default port is part of the authority, canonically rendered.
    assert V.normalized_uri_parts("https://hooks.example.test:08443/x")[1] == "hooks.example.test:8443"
    assert not V.namespace_match(ns, "https://hooks.example.test:08443/hooks/gitlab")
    # ... and a namespace declared WITH that port matches either spelling.
    with_port = [{"scheme": "https", "authority": "hooks.example.test:8443",
                  "path_prefix": "/hooks/gitlab"}]
    for source in ("https://hooks.example.test:8443/hooks/gitlab",
                   "https://hooks.example.test:08443/hooks/gitlab"):
        assert V.namespace_match(with_port, source), source
    assert not V.namespace_match(with_port, "https://hooks.example.test/hooks/gitlab")
    # http's default is 80, and the two schemes do not share a table entry.
    http_ns = [{"scheme": "http", "authority": "hooks.example.test", "path_prefix": "/hooks/gitlab"}]
    assert V.namespace_match(http_ns, "http://hooks.example.test:080/hooks/gitlab")
    assert not V.namespace_match(http_ns, "http://hooks.example.test:443/hooks/gitlab")
    assert V.DEFAULT_PORTS == {"http": 80, "https": 443}


# --- The authority family and the enrollment-transcript shape ------------

import copy  # noqa: E402
import json  # noqa: E402

BROKER = "01JADZBRKRAKM4P6R8S0V2W4XT"
ENROLLMENT = "01JADZENRA0000000000000000"
# The portable artifacts (an `authority.attestation` payload, a root-rotation
# `identity.revision` payload) carry an INNER signature by the domain authority
# key. Its bytes are only verified when a fixture supplies `authority_key`, so a
# shape-only test uses a well-formed container.
INNER_SIG = {"alg": "ed25519", "key_id": KEY_ID, "value": "base64url-authority-signature"}


def authority_event(etype, payload, **over):
    e = as_kind("service", SERVICE_CTX, type=etype, content_type="application/json",
                payload=payload, sig=SIG)
    e.update(over)
    return e


def test_authority_family_is_always_signed():
    payloads = {
        "enrollment.pending": {"enrollment_id": ENROLLMENT, "actor_kind": "device",
                               "key": KEY_RECORD, "host": {"new": "db-01"},
                               "requested_at": "2026-09-07T12:00:00.000Z",
                               "expires_at": "2026-09-07T13:00:00.000Z"},
        "enrollment.decision": {"enrollment_id": ENROLLMENT, "decision": "approve"},
        "authority.attestation": {"broker_id": BROKER, "revoked": True, "sig": INNER_SIG},
        "principal.grants": {"actor_id": B, "delegation": ["service"]},
    }
    assert set(payloads) == V.AUTHORITY_TYPES
    for etype, payload in payloads.items():
        e = authority_event(etype, payload)
        assert V.validate_event(e) == [], etype
        e.pop("sig")
        assert errs_with("always-signed control event", e), etype
        # The event grammar admits every actor kind. The authority of the signer
        # is a separate Phase A check (§17.2.3), which this test does not cover.
        for kind, ctx in (("agent", AGENT_CTX), ("human", HUMAN_CTX), ("device", DEVICE_CTX)):
            other = as_kind(kind, ctx, type=etype, content_type="application/json",
                            payload=payload, sig=SIG)
            assert V.validate_event(other) == [], (etype, kind)


def test_enrollment_decision_shape():
    assert errs_with("decision", authority_event(
        "enrollment.decision", {"enrollment_id": ENROLLMENT, "decision": "defer"}))
    assert errs_with("enrollment_id must be a ULID", authority_event(
        "enrollment.decision", {"enrollment_id": "e-1", "decision": "approve"}))
    assert errs_with("host_id must be a ULID", authority_event(
        "enrollment.decision", {"enrollment_id": ENROLLMENT, "decision": "approve",
                                "host_id": "host-1"}))
    # `delegation` is authority-issued and never names an agent.
    assert errs_with("delegation must be an array", authority_event(
        "enrollment.decision", {"enrollment_id": ENROLLMENT, "decision": "approve",
                                "delegation": ["agent"]}))


def test_authority_attestation_is_exactly_one_form():
    good_key = dict(KEY_RECORD)
    attest = {"broker_id": BROKER, "broker_key": good_key, "domain": "LEAF-A",
              "not_before": "2026-09-01T00:00:00.000Z",
              "valid_until": "2026-12-01T00:00:00.000Z", "sig": INNER_SIG}
    assert V.validate_event(authority_event("authority.attestation", attest)) == []
    assert V.validate_event(authority_event(
        "authority.attestation",
        {"broker_id": BROKER, "revoked": True, "sig": INNER_SIG})) == []
    # The inner signature is what makes the artifact portable.
    assert errs_with("inner `sig`", authority_event(
        "authority.attestation", {k: v for k, v in attest.items() if k != "sig"}))
    assert errs_with("revocation form carries", authority_event(
        "authority.attestation", {**attest, "revoked": True}))
    assert errs_with("requires", authority_event(
        "authority.attestation", {"broker_id": BROKER, "broker_key": good_key,
                                  "sig": INNER_SIG}))
    assert errs_with("not_before must precede", authority_event(
        "authority.attestation", {**attest, "not_before": "2026-12-02T00:00:00.000Z"}))
    # The attested broker key is a real KeyRecord, and it is ed25519.
    assert errs_with("key_id", authority_event(
        "authority.attestation", {**attest, "broker_key": {**good_key, "key_id": "x"}}))
    es256 = KP.key_record(KP.ES256, KP.p256_public_key(11))
    assert errs_with("must be ed25519", authority_event(
        "authority.attestation", {**attest, "broker_key": es256}))


def test_protocol_revision_supported_algs():
    base_payload = {"supported_majors": [1], "supported_minors": [0]}
    ok = authority_event("protocol.revision", {**base_payload,
                                               "supported_algs": ["ed25519", "es256"]})
    assert V.validate_event(ok) == []
    assert errs_with("supported_algs must be a non-empty array", authority_event(
        "protocol.revision", {**base_payload, "supported_algs": ["rsa2048"]}))
    assert errs_with("mandatory-to-implement", authority_event(
        "protocol.revision", {**base_payload, "supported_algs": ["es256"]}))


def test_identity_revision_new_key_is_a_key_record():
    def revision(new_key):
        return base(type="identity.revision", content_type="application/json", sig=SIG,
                    payload={"actor_id": A, "key_epoch": 2, "new_key": new_key,
                             "authority": "enrollment"})
    assert V.validate_event(revision(KEY_RECORD)) == []
    assert errs_with("KeyRecord", revision("ed25519:base64url"))
    assert errs_with("key_id", revision({**KEY_RECORD, "key_id": "chosen-by-me"}))
    # The epoch rides on the revision, never on the record.
    assert "key_epoch" not in KEY_RECORD
    bad_epoch = base(type="identity.revision", content_type="application/json", sig=SIG,
                     payload={"actor_id": A, "key_epoch": 0, "new_key": KEY_RECORD,
                              "authority": "enrollment"})
    assert errs_with("key_epoch must be an integer", bad_epoch)


# --- the enrollment-transcript shape ------------------------------------------

def transcript(fid="enrollment-token-happy-path"):
    path = V.REPO_ROOT / "conformance" / "fixtures" / f"{fid}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def problems(data):
    return V.validate_enrollment_transcript(data)


def test_the_committed_transcripts_are_valid():
    assert V.ENROLLMENT_SHAPE in V.FIXTURE_SHAPES and "enrollment" in V.REQUIRED_CATEGORIES
    for fid in ("enrollment-token-happy-path", "enrollment-pending-approval-then-committed",
                "credential-reissue-revokes-previous", "host-enrollment-additional-host"):
        assert problems(transcript(fid)) == [], fid


def test_a_transcript_cannot_claim_an_outcome_it_does_not_produce():
    data = transcript()
    consumed = dict(data, token_uses_before={k: 1 for k in data["token_uses_before"]})
    assert any("recomputed outcome is token_consumed" in e for e in problems(consumed))
    lying = dict(data, expected="reject", reject_reason="proof_invalid")
    assert any("recomputed outcome is accept" in e for e in problems(lying))
    unknown = dict(data, expected="reject", reject_reason="not_a_typed_failure")
    assert any("typed enrollment failures" in e for e in problems(unknown))


def test_a_suspended_or_retired_pin_is_store_realizable():
    """`pin_before` is a snapshot of the pin store (REFERENCE.md §9.3): while
    suspended or retired the CURRENT key is NULL, the verification key travels
    as `history_key`, and every credential of the subject is already revoked —
    the same transaction that suspends or retires revokes them (§17.2)."""
    for fid, state in (("credential-reissue-refused-while-suspended", "suspended"),
                       ("enrollment-status-poll-after-retirement-refused", "retired")):
        data = transcript(fid)
        pin = data["pin_before"]
        assert pin["state"] == state and pin["key"] is None and isinstance(pin["history_key"], dict), fid
        assert all(r["state"] == "revoked" for r in data["credentials_before"]
                   if r["actor_id"] == pin["actor_id"]), fid
        assert problems(data) == [], fid
        # mutation 1: a current key while suspended/retired is not a store state
        m = copy.deepcopy(data)
        m["pin_before"]["key"] = m["pin_before"]["history_key"]
        assert any("current key is NULL" in e for e in problems(m)), fid
        # mutation 2: no verification key at all
        m = copy.deepcopy(data)
        del m["pin_before"]["history_key"]
        assert any("carries history_key" in e for e in problems(m)), fid
        # mutation 3: a credential of the subject still active after the suspension
        m = copy.deepcopy(data)
        m["credentials_before"] = [dict(r, state="active") for r in m["credentials_before"]]
        assert any("is active while the subject is " + state in e for e in problems(m)), fid
        # mutation 3b: the credential rule cannot be switched off by dropping the actor_id
        m = copy.deepcopy(data)
        m["credentials_before"] = [dict(r, state="active") for r in m["credentials_before"]]
        del m["pin_before"]["actor_id"]
        assert any("pin_before carries" in e for e in problems(m)), fid
        m = copy.deepcopy(data)
        del m["pin_before"]["actor_id"]
        assert problems(m) != [], fid
        # mutation 4: the historical verifier row is BOUND to an epoch below the state epoch
        assert pin["key_epoch"] >= 2 and 1 <= pin["history_epoch"] < pin["key_epoch"], fid
        m = copy.deepcopy(data)
        m["pin_before"]["key_epoch"] = 1
        assert any("key_epoch >= 2" in e for e in problems(m)), fid
        m = copy.deepcopy(data)
        del m["pin_before"]["history_epoch"]
        assert any("carries history_epoch" in e for e in problems(m)), fid
        m = copy.deepcopy(data)
        m["pin_before"]["history_epoch"] = m["pin_before"]["key_epoch"]
        assert any("must lie below key_epoch" in e for e in problems(m)), fid
    # and the converse: a pinned subject carries its key and no history_key
    data = transcript("host-enrollment-additional-host")
    assert data["pin_before"].get("state", "pinned") == "pinned"
    m = copy.deepcopy(data)
    m["pin_before"]["history_key"] = m["pin_before"]["key"]
    assert any("are carried only while" in e for e in problems(m))
    m = copy.deepcopy(data)
    m["pin_before"]["key"] = None
    assert any("a pinned subject carries its current key" in e for e in problems(m))


def test_a_pin_snapshot_carries_the_verifiers_exact_key_record():
    """`key` / `history_key` is the persisted KeyRecord (closed profile, derived
    key_id) and the SAME material the transcript's signatures verify against."""
    for fid, member in (("credential-reissue-refused-while-suspended", "history_key"),
                        ("host-enrollment-additional-host", "key")):
        data = transcript(fid)
        assert problems(data) == [], fid
        # key-id only: not a KeyRecord
        m = copy.deepcopy(data)
        m["pin_before"][member] = {"key_id": m["pin_before"][member]["key_id"]}
        assert any(f"pin_before.{member}:" in e and "key_encoding_invalid" in e for e in problems(m)), fid
        # the right key_id over other public-key bytes: the derived id no longer matches
        m = copy.deepcopy(data)
        pk = m["pin_before"][member]["public_key"]
        m["pin_before"][member]["public_key"] = ("A" if pk[0] != "A" else "B") + pk[1:]
        assert any(f"pin_before.{member}:" in e for e in problems(m)), fid
        # an extra member: the profile is closed
        m = copy.deepcopy(data)
        m["pin_before"][member]["comment"] = "x"
        assert any(f"pin_before.{member}:" in e and "key_encoding_invalid" in e for e in problems(m)), fid
        # a well-formed record the verifier does not hold
        m = copy.deepcopy(data)
        other = next(rec for role, rec in m["keys"].items()
                     if rec["key_id"] != m["pin_before"][member]["key_id"])
        m["pin_before"][member] = dict(other)
        m["keys"] = {role: rec for role, rec in m["keys"].items() if rec["key_id"] != other["key_id"]}
        assert any("names no key in `keys`" in e for e in problems(m)), fid


def test_a_suspended_subjects_status_poll_is_refused():
    """The poll is an exchange about an existing subject and needs the current
    pin (PROTOCOL.md §17.2); a suspended subject has none."""
    data = transcript("enrollment-status-poll-while-suspended-refused")
    assert data["expected"] == "reject" and data["reject_reason"] == "principal_suspended"
    assert problems(data) == []
    assert not any(m["name"] == "EnrollStatusResponse" for m in data["messages"])
    answered = dict(data, expected="accept")
    answered.pop("reject_reason")
    assert any("recomputed outcome is principal_suspended" in e for e in problems(answered))


def _reservation_fixture(fid="crash-reservation-finalized-as-recorded"):
    return transcript(fid)


def test_the_restart_barrier_finalizes_a_reservation_from_the_row():
    """REFERENCE.md §9.2 step 7: a landed record is finalized from the recorded
    decision — tombstone at the reserved position, cursor at the reserved
    producer key, entitlement rows never re-resolved under the restart
    membership, a rotation's key claim kept — an unlanded reservation is
    discarded with nothing written and its claim released, and the row is
    cleared either way."""
    ok = V.validate_reservation_recovery
    data = _reservation_fixture()
    assert ok(data) == []
    discarded = _reservation_fixture("crash-reservation-discarded-record-never-landed")
    assert ok(discarded) == []
    # an EMPTY recipient set is a valid entitlement effect (a group with no members)
    empty = _reservation_fixture("crash-reservation-empty-recipients-finalized")
    assert empty["reservation"]["recipients"] == [] and ok(empty) == []
    # rows re-resolved under the restart membership: the mutation the shape exists to refuse
    m = copy.deepcopy(data)
    m["after"]["entitlement_rows"] = [dict(r, entitled_at_watermark=41) for r in m["membership_at_restart"]]
    assert any("never re-resolved under the membership the restart finds" in e for e in ok(m))
    m = copy.deepcopy(empty)
    m["after"]["entitlement_rows"] = [dict(r, entitled_at_watermark=41) for r in m["membership_at_restart"]]
    assert any("never re-resolved" in e for e in ok(m))
    # a row at the restart watermark instead of the recorded one
    m = copy.deepcopy(data)
    m["after"]["entitlement_rows"][0]["entitled_at_watermark"] = 42
    assert any("RECORDED watermark" in e for e in ok(m))
    # the reservation left behind
    m = copy.deepcopy(data)
    m["after"]["reservation_present"] = True
    assert any("clears every pending_acceptance row" in e for e in ok(m))
    # finalizing a record that never landed
    m = copy.deepcopy(data)
    m["log_has_record"] = False
    assert any("unlanded reservation is discarded" in e for e in ok(m))
    # the tombstone and the cursor are the reservation's, or nothing
    m = copy.deepcopy(data)
    m["after"]["tombstone"] = {"result": "accepted", "origin_seq": 1208}
    assert any("accepted tombstone at its reserved position" in e for e in ok(m))
    m = copy.deepcopy(data)
    m["after"]["registry_cursor"] = dict(m["cursor_before"])
    assert any("advances the registry cursor to the reserved producer key" in e for e in ok(m))
    m = copy.deepcopy(discarded)
    m["after"]["tombstone"] = {"result": "accepted", "origin_seq": 1207}
    assert any("leaves no tombstone" in e for e in ok(m))
    m = copy.deepcopy(discarded)
    m["after"]["registry_cursor"] = {"stream_epoch": 3, "producer_seq": 8}
    assert any("leaves the registry cursor where it was" in e for e in ok(m))
    m = copy.deepcopy(discarded)
    m["after"]["entitlement_rows"] = [{"actor_id": "01JADZAGENTAKM4P6R8S0V2W4X", "entitled_at_watermark": 41}]
    assert any("writes nothing" in e for e in ok(m))
    # the reserved producer key is the cursor's successor
    m = copy.deepcopy(data)
    m["reservation"]["producer_seq"] = 9
    assert any("not the successor of cursor_before" in e for e in ok(m))


def test_a_rotations_key_claim_is_kept_on_finalize_and_released_on_discard():
    """REFERENCE.md §9.2 step 6 / §9.3: a rotation claims its key in the
    reservation transaction; the finalization keeps the claim as the pin, the
    discard deletes it — the one deletion key_ownership ever sees."""
    ok = V.validate_reservation_recovery
    kept = _reservation_fixture("crash-reservation-rotation-claim-kept-on-finalize")
    released = _reservation_fixture("crash-reservation-rotation-claim-released-on-discard")
    assert ok(kept) == [] and ok(released) == []
    k3 = lambda rows: next((r["source"] for r in rows if r["key"] == "k3"), None)   # noqa: E731
    assert k3(kept["key_ownership_before"]) == "reserved" and k3(kept["after"]["key_ownership"]) == "pinned"
    assert k3(released["key_ownership_before"]) == "reserved" and k3(released["after"]["key_ownership"]) is None
    # the projection is EXACT: finalization changes the claim's row and nothing else
    m = copy.deepcopy(kept)
    m["after"]["key_ownership"] = [r for r in m["after"]["key_ownership"] if r["key"] != "k3"]
    assert any("exactly one row — the claim, turned into the pin" in e for e in ok(m))
    m = copy.deepcopy(kept)
    m["after"]["key_ownership"] = m["after"]["key_ownership"] + [{"key": "k9", "source": "pinned"}]
    assert any("exactly one row — the claim, turned into the pin" in e for e in ok(m))
    m = copy.deepcopy(kept)
    m["after"]["key_ownership"] = [dict(r, source="reserved") if r["key"] == "k3" else r for r in m["after"]["key_ownership"]]
    assert any("exactly one row" in e for e in ok(m))   # the claim not turned into the pin
    # ... and a discard deletes the claim and nothing else
    m = copy.deepcopy(released)
    m["after"]["key_ownership"] = m["key_ownership_before"]
    assert any("exactly one row — the claim, deleted" in e for e in ok(m))
    m = copy.deepcopy(released)
    m["after"]["key_ownership"] = [r for r in m["after"]["key_ownership"] if r["key"] != "k1"]
    assert any("exactly one row — the claim, deleted" in e for e in ok(m))
    # the primary key: a label bound twice is refused in either projection
    m = copy.deepcopy(kept)
    m["after"]["key_ownership"] = m["after"]["key_ownership"] + [{"key": "k1", "source": "pinned"}]
    assert any("binds 'k1' twice" in e for e in ok(m))
    m = copy.deepcopy(kept)
    m["key_ownership_before"] = m["key_ownership_before"] + [{"key": "k2", "source": "reserved"}]
    assert any("binds 'k2' twice" in e for e in ok(m))
    # the claim must be in the before-state as reserved, and be the only reserved row
    m = copy.deepcopy(kept)
    m["key_ownership_before"] = [r for r in m["key_ownership_before"] if r["key"] != "k3"]
    assert any("holds the claim 'k3' with source reserved" in e for e in ok(m))
    m = copy.deepcopy(kept)
    m["key_ownership_before"] = m["key_ownership_before"] + [{"key": "k8", "source": "reserved"}]
    assert any("holds at most one reservation" in e for e in ok(m))
    # no claim: ownership is untouched by finalize and discard alike
    for fid in ("crash-reservation-finalized-as-recorded", "crash-reservation-discarded-record-never-landed"):
        m = _reservation_fixture(fid)
        m["after"]["key_ownership"] = m["after"]["key_ownership"] + [{"key": "k9", "source": "pinned"}]
        assert any("exactly one row" in e for e in ok(m)), fid


def test_a_reserved_key_claim_is_exclusive_against_every_other_writer():
    """The window between a rotation's reservation and its finalization admits
    no second owner: an enrollment presenting the claimed key is
    key_already_enrolled at step 1, and a remote copy applied at a domain whose
    pending local rotation claimed the key is deferred until the claim resolves."""
    data = transcript("enrollment-candidate-key-reserved-by-pending-rotation-rejected")
    assert data["expected"] == "reject" and data["reject_reason"] == "key_already_enrolled"
    assert problems(data) == []
    req = next(m for m in data["messages"] if m["name"] == "EnrollRequest")["body"]
    assert req["key"]["key_id"] == data["reserved_keys"][0]["key_id"]
    # without the claim the same exchange would enroll: the claim is what refuses it
    free = copy.deepcopy(data)
    del free["reserved_keys"]
    assert any("recomputed outcome is accept" in e for e in problems(free))
    # a reserved key must be a closed KeyRecord
    m = copy.deepcopy(data)
    m["reserved_keys"] = [{"key_id": data["reserved_keys"][0]["key_id"]}]
    assert any("reserved_keys[0]:" in e for e in problems(m))
    # ... while the federation finalizer, which cannot pick another key for an
    # authoritative record, DEFERS on the transient claim (cursor unadvanced, no
    # stop) instead of raising a permanent key_collision
    trace = transcript("identity-revision-remote-apply-defers-on-reserved-claim")
    assert trace["expected"] == "transition-valid" and trace["steps"][-1]["outcome"]["result"] == "deferred"
    assert V.validate_identity_revision_trace(trace) == []
    unclaimed = copy.deepcopy(trace)
    del unclaimed["remote"]["reserved_keys"]
    assert V.validate_identity_revision_trace(unclaimed) != []   # it would apply, not defer
    collided = copy.deepcopy(trace)
    collided["steps"][-1]["outcome"] = {"phase": "apply", "result": "reject", "reject_reason": "key_collision",
                                        "sequence_consumed": False}
    collided.update(expected="reject", reject_reason="key_collision")
    assert V.validate_identity_revision_trace(collided) != []   # a claim is never a collision
    # a deferral commits nothing: it is a valid transition, never an acceptance
    accepted = copy.deepcopy(trace)
    accepted["expected"] = "accept"
    assert any("does not commit an acceptance" in e for e in V.validate_identity_revision_trace(accepted))
    # the key sets are a store-realizable projection: a label in both other_keys and
    # reserved_keys would let the transient claim mask the durable collision
    masked = copy.deepcopy(trace)
    masked["remote"]["other_keys"] = ["z5"]
    assert any("both hold ['z5']" in e for e in V.validate_identity_revision_trace(masked))
    dup = copy.deepcopy(trace)
    dup["remote"]["reserved_keys"] = ["z5", "z5"]
    assert any("names a key twice" in e for e in V.validate_identity_revision_trace(dup))
    current = copy.deepcopy(trace)
    current["remote"]["reserved_keys"] = ["k2"]          # the remote copy's own current key
    assert any("both hold ['k2']" in e for e in V.validate_identity_revision_trace(current))
    subj = copy.deepcopy(trace)
    subj["subject"]["other_keys"] = ["k1"]               # the subject's own historical key
    assert any("subject.history_keys and subject.other_keys both hold ['k1']" in e
               for e in V.validate_identity_revision_trace(subj))


def test_an_applied_record_mirrors_the_home_revision_it_replicates():
    """One key namespace between home and copy — the home's (§14.6): a copy is
    a replica of the subject's own history (never ahead, never divergent), and
    every apply step mirrors a revision the home made — at a pre-trace epoch
    the home's next key IN ORDER (or a key the copy already pinned, which is
    the key_collision decision), a revocation the home's declared state has
    room for, and at a trace epoch exactly the accepted revision there. So a
    key the home refuses key_already_enrolled can never be certified applied."""
    ok = V.validate_identity_revision_trace
    base = transcript("identity-revision-remote-applies-home-order")
    assert ok(base) == []
    # a rotation BACK to k2 at epoch 5 the home never made (a trace epoch)
    back = {"kind": "apply", "operation": "rotation", "key_epoch": 5, "origin_seq": 43, "key": "k2",
            "outcome": {"phase": "apply", "result": "applied", "sequence_consumed": False},
            "after": {"state": "pinned", "key_epoch": 5, "key": "k2", "streams": "live", "cursor": 43}}
    probe = copy.deepcopy(base); probe["steps"].append(back)
    assert any("the home accepted no revision at epoch 5" in e for e in ok(probe))
    # the copy applies kX (a record the home never made), then the
    # home rotates to kX — refused at the apply, so the home step never certifies
    a = copy.deepcopy(base)
    a["remote"] = {"state": "pinned", "key_epoch": 2, "key": "k2", "cursor": 40, "history_keys": ["k1"]}
    a["steps"] = [{"kind": "apply", "operation": "rotation", "key_epoch": 3, "origin_seq": 41, "key": "kX",
                   "outcome": {"phase": "apply", "result": "applied", "sequence_consumed": False},
                   "after": {"state": "pinned", "key_epoch": 3, "key": "kX", "streams": "live", "cursor": 41}},
                  {"kind": "revision", "route": "self", "operation": "rotation", "key_epoch": 3, "signer_epoch": 2,
                   "key": "kX", "outcome": {"phase": "B", "result": "accept", "sequence_consumed": True},
                   "after": {"state": "pinned", "key_epoch": 3, "key": "kX", "credentials": "c1", "streams": "live"}}]
    assert any("the home accepted no revision at epoch 3" in e for e in ok(a))
    # a copy at r1 — a key the home never pinned — is not a replica
    b = copy.deepcopy(a)
    b["remote"] = {"state": "pinned", "key_epoch": 2, "key": "r1", "cursor": 40, "history_keys": ["k1"]}
    b["steps"] = [{"kind": "apply", "operation": "rotation", "key_epoch": 3, "origin_seq": 41, "key": "k2",
                   "outcome": {"phase": "apply", "result": "applied", "sequence_consumed": False},
                   "after": {"state": "pinned", "key_epoch": 3, "key": "k2", "streams": "live", "cursor": 41}}]
    assert any("not a prefix of the home's" in e for e in ok(b))
    # a declared copy history that is not a prefix of the home's, or a copy ahead of the home
    m = copy.deepcopy(base); m["remote"]["history_keys"] = ["k9"]
    assert any("not a prefix of the home's" in e for e in ok(m))
    m = copy.deepcopy(base); m["remote"]["key_epoch"] = 3
    assert any("is ahead of the home's" in e for e in ok(m))
    # the same trace epoch, a different key: not the home's record
    m = copy.deepcopy(base); m["steps"][2]["key"] = "k9"; m["steps"][2]["after"]["key"] = "k9"
    assert any("mirrors the home's revision at epoch 3" in e for e in ok(m))
    # a prefix copy behind the home, and every existing remote path, still validate
    m = copy.deepcopy(base); m["remote"]["history_keys"] = ["k1"]
    assert ok(m) == []
    for fid in ("identity-revision-cross-home-duplicate-key-halts-source",
                "identity-revision-cross-home-duplicate-key-resolved",
                "identity-revision-remote-apply-defers-on-reserved-claim",
                "identity-revision-remote-apply-rejects-own-historical-key"):
        assert ok(transcript(fid)) == [], fid

    # ---- the PRE-TRACE half is total too: the home pinned at k5 (epoch 5,
    # history k1..k4), the copy behind at k2 (epoch 2, history k1) — a proper prefix
    def pre(steps, expected="transition-valid", reason=None):
        d = {"id": "probe", "category": "event-schema", "shape": "identity-revision-trace", "expected": expected,
             "description": "probe",
             "subject": {"kind": "ordinary", "state": "pinned", "key_epoch": 5, "key": "k5", "credential": "c1",
                         "history_keys": ["k1", "k2", "k3", "k4"]},
             "remote": {"state": "pinned", "key_epoch": 2, "key": "k2", "cursor": 40, "history_keys": ["k1"]},
             "steps": steps}
        if reason:
            d["reject_reason"] = reason
        return d

    def ap(key, epoch, seq, result="applied", reason=None, after=True):
        st = {"kind": "apply", "operation": "rotation", "key_epoch": epoch, "origin_seq": seq, "key": key,
              "outcome": {"phase": "apply", "result": result, "sequence_consumed": False}}
        if reason:
            st["outcome"]["reject_reason"] = reason
        if result == "applied" and after:
            st["after"] = {"state": "pinned", "key_epoch": epoch, "key": key, "streams": "live", "cursor": seq}
        return st

    def rv(epoch, seq, retire, result="applied"):
        st = {"kind": "apply", "operation": "revocation", "key_epoch": epoch, "origin_seq": seq, "retire": retire,
              "outcome": {"phase": "apply", "result": result, "sequence_consumed": False}}
        if result == "applied":
            st["after"] = {"state": "retired" if retire else "suspended", "key_epoch": epoch, "key": None,
                           "streams": "retired" if retire else "live", "cursor": seq}
        return st
    k3 = ap("k3", 3, 41)
    # control G/J: the home's real history in order applies, and converges to the home at epoch 5
    assert ok(pre([k3, ap("k4", 4, 42), ap("k5", 5, 43)])) == []
    # D / E / F: a key the copy already pinned — its declared history, its start key, the
    # key it applied one step earlier — is the key_collision DECISION, never `applied`
    for key in ("k1", "k2", "k3"):
        assert any("give 'key_collision'" in e for e in ok(pre([k3, ap(key, 4, 42)]))), key
        assert ok(pre([k3, ap(key, 4, 42, result="reject", reason="key_collision", after=False)],
                      expected="reject", reason="key_collision")) == [], key
    # out of order: k5 before k4 is not the home's next key
    assert any("the home's next key in order ('k4')" in e for e in ok(pre([k3, ap("k5", 4, 42)])))
    # H / I: a revocation at a pre-trace epoch the home's declared state has no room for
    assert any("revocation epoch(s) strictly before" in e for e in ok(pre([k3, rv(4, 42, True)])))
    assert any("revocation epoch(s) strictly before" in e for e in ok(pre([k3, rv(4, 42, False)])))
    # a home that IS suspended at its last epoch has room for exactly that suspension —
    # at its last epoch, not earlier, and never a retirement
    sus = pre([k3, ap("k4", 4, 42), ap("k5", 5, 43), rv(6, 44, False)])
    sus["subject"].update(state="suspended", key_epoch=6, key=None, credential=None, history_keys=["k1", "k2", "k3", "k4", "k5"])
    assert ok(sus) == []
    early = copy.deepcopy(sus); early["steps"] = [k3, rv(4, 42, False)]
    assert any("0 revocation epoch(s) strictly before its current epoch" in e for e in ok(early))
    ret = copy.deepcopy(sus); ret["steps"][-1] = rv(6, 44, True)
    assert any("an applied retirement mirrors the home's own" in e for e in ok(ret))
    # ---- the copy's POSITION is explicit: history_keys is required on a
    # remote, so a copy beyond genesis can never be silently placed back at genesis
    def rem(**kw):
        d = pre([k3]); d["remote"] = dict({"cursor": 40}, **kw); return d
    # K: a copy at k3 (epoch 3) without history_keys is not a well-formed remote
    k = rem(state="pinned", key_epoch=3, key="k3"); k["steps"] = [ap("k2", 4, 41)]
    assert any("remote must be {state, key_epoch, key, cursor, history_keys}" in e for e in ok(k))
    # N (control): the same copy declaring [k1, k2] — k2 again is the key_collision decision
    n = rem(state="pinned", key_epoch=3, key="k3", history_keys=["k1", "k2"]); n["steps"] = [ap("k2", 4, 41)]
    assert any("give 'key_collision'" in e for e in ok(n))
    # M / M' : the honest next key k4 applies for that copy
    m_ = rem(state="pinned", key_epoch=3, key="k3", history_keys=["k1", "k2"]); m_["steps"] = [ap("k4", 4, 41), ap("k5", 5, 42)]
    assert ok(m_) == []
    # L: a suspended copy at epoch 3 that declares no keys at all cannot have reached epoch 3
    l = rem(state="suspended", key_epoch=3, key=None, history_keys=[]); l["steps"] = [ap("k1", 4, 41)]
    assert any("does not fit 0 declared key(s)" in e for e in ok(l))
    # O: after an operator resolution consumed the home's k2 record, the copy's next key is k3
    o = {"id": "probe", "category": "event-schema", "shape": "identity-revision-trace", "expected": "transition-valid",
         "description": "probe",
         "subject": {"kind": "ordinary", "state": "pinned", "key_epoch": 4, "key": "k4", "credential": "c1",
                     "history_keys": ["k1", "k2", "k3"]},
         "remote": {"state": "pinned", "key_epoch": 1, "key": "k1", "cursor": 40, "history_keys": [], "other_keys": ["k2"]},
         "steps": [{"kind": "apply", "operation": "rotation", "key_epoch": 2, "origin_seq": 41, "key": "k2", "resolve": True,
                    "outcome": {"phase": "apply", "result": "resolved", "sequence_consumed": False},
                    "after": {"state": "suspended", "key_epoch": 2, "key": None, "streams": "live", "cursor": 41}},
                   {"kind": "apply", "operation": "rotation", "key_epoch": 3, "origin_seq": 42, "key": "k3",
                    "outcome": {"phase": "apply", "result": "applied", "sequence_consumed": False},
                    "after": {"state": "pinned", "key_epoch": 3, "key": "k3", "streams": "live", "cursor": 42}}]}
    assert ok(o) == []
    o2 = copy.deepcopy(o); o2["steps"][1]["key"] = "k2"; o2["steps"][1]["after"]["key"] = "k2"
    assert any("the home's next key in order ('k3')" in e for e in ok(o2))   # the resolved record is consumed
    # a home suspended at its current epoch 5 (keys k1..k4): the copy applies the
    # keys in order and then the suspension at 5 — and converges to the home's
    # state; a rotation to a fresh key at 5 is not the home's record
    conv = pre([k3, ap("k4", 4, 42), rv(5, 43, False)])
    conv["subject"].update(state="suspended", key=None, credential=None, history_keys=["k1", "k2", "k3", "k4"])
    assert ok(conv) == []
    fresh = copy.deepcopy(conv); fresh["steps"][-1] = ap("k9", 5, 43)
    assert any("the home's next key in order (None)" in e for e in ok(fresh))


def test_a_committing_record_of_a_retired_subject_fails_at_redrive():
    """REFERENCE.md §17.7: the restart re-drive of a `committing` record whose
    subject was retired meanwhile is refused actor_retired and FAILS the record
    — the one refusal that changes it — writing nothing else."""
    data = transcript("enrollment-committing-redrive-fenced-by-retirement")
    assert data["crash_after"] == "committing" and data["states"][-1] == "failed"
    assert data["expected"] == "reject" and data["reject_reason"] == "actor_retired"
    assert problems(data) == []
    # the record cannot stay at committing: it must reach the terminal
    m = copy.deepcopy(data); m["states"] = ["challenged", "proof_received", "committing"]
    assert any("ends at 'failed'" in e for e in problems(m))
    # ... while every other actor_retired refusal leaves the record where it was
    poll = transcript("enrollment-status-poll-after-retirement-refused")
    m = copy.deepcopy(poll); m["states"] = list(m["states"]) + ["failed"]
    assert any("writes nothing: the record is unchanged" in e for e in problems(m))
    # nothing else is written: no credential appears
    m = copy.deepcopy(data); m["credentials_after"] = [dict(r, state="active") for r in m["credentials_after"]]
    assert problems(m) != []
    # the exemption is keyed on the re-drive itself, not on the crash marker: a
    # POLL-ONLY transcript about the crashed record (the genesis exchange dropped,
    # crash_after kept) is a read that leaves the record where it was
    poll_only = copy.deepcopy(data)
    poll_only["messages"] = [msg for msg in poll_only["messages"]
                             if msg["name"] not in {"EnrollToken", "EnrollRequest", "EnrollChallenge", "EnrollProof"}]
    poll_only["broker_time"] = next(msg for msg in poll_only["messages"]
                                    if msg["name"] == "EnrollStatusChallenge")["body"]["broker_time"]
    poll_only["states"] = ["challenged", "proof_received", "committing"]
    assert problems(poll_only) == []
    failed_poll = copy.deepcopy(poll_only); failed_poll["states"] = poll_only["states"] + ["failed"]
    assert any("writes nothing: the record is unchanged" in e for e in problems(failed_poll))


def test_a_stored_result_naming_a_superseded_credential_is_redelivered_without_issuing():
    """The ledger-wide replay rule: a status poll re-delivers the stored result
    verbatim even when the credential it names has been superseded (revoked)
    — a credential_id is issued exactly once and a poll never issues."""
    data = transcript("enrollment-status-poll-redelivers-superseded-credential")
    assert problems(data) == []
    ledger = {r["credential_id"]: r["state"] for r in data["credentials_after"]}
    result = next(m for m in data["messages"] if m["name"] == "EnrollStatusResponse")["body"]["result"]
    assert ledger[result["credential_id"]] == "revoked" and "active" in ledger.values()
    # a replay scoped to the pair would revoke the live credential and re-add the
    # stored one: that ledger is refused
    m = copy.deepcopy(data)
    m["credentials_after"] = [dict(r, state="active" if r["credential_id"] == result["credential_id"] else "revoked")
                              for r in m["credentials_after"]]
    assert any("credentials_after is not the ledger this exchange produces" in e for e in problems(m))


def test_a_candidate_key_the_broker_holds_is_key_already_enrolled():
    """One key namespace across every history the domain holds (PROTOCOL.md
    §17.2, §17.2.1 step 1; REFERENCE.md §9.3 `key_ownership`): a candidate key
    that is the enrolling broker's attested key — token-bound and validly
    proved with — is refused before anything is pinned."""
    data = transcript("enrollment-candidate-key-is-broker-key-rejected")
    assert data["expected"] == "reject" and data["reject_reason"] == "key_already_enrolled"
    assert problems(data) == []
    req = next(m for m in data["messages"] if m["name"] == "EnrollRequest")["body"]
    chal = next(m for m in data["messages"] if m["name"] == "EnrollChallenge")["body"]
    assert req["key"]["key_id"] == chal["broker_attestation"]["broker_key"]["key_id"]
    # the transcript cannot claim the key was pinned
    lying = dict(data, expected="accept", reject_reason=None)
    lying.pop("reject_reason")
    assert any("recomputed outcome is key_already_enrolled" in e for e in problems(lying))


def test_every_transcript_signature_is_verified():
    data = copy.deepcopy(transcript())
    proof = next(m for m in data["messages"] if m["name"] == "EnrollProof")
    proof["body"]["sig"]["value"] = "A" + proof["body"]["sig"]["value"][1:]
    assert any("does not verify" in e for e in problems(data))
    # An unknown key_id is not a silent pass: a transcript declares its signers.
    data = copy.deepcopy(transcript())
    challenge = next(m for m in data["messages"] if m["name"] == "EnrollChallenge")
    challenge["body"]["broker_sig"]["key_id"] = "unknown"
    assert any("names no key in `keys`" in e for e in problems(data))


def test_message_shapes_are_closed_and_echoes_are_checked():
    data = copy.deepcopy(transcript())
    request = next(m for m in data["messages"] if m["name"] == "EnrollRequest")
    request["body"]["nonce_c"] = "AAAAAAAAAAAAAAAAAAAAAA"
    assert any("does not echo" in e for e in problems(data))
    data = copy.deepcopy(transcript())
    request = next(m for m in data["messages"] if m["name"] == "EnrollRequest")
    request["body"]["surprise"] = True
    assert any("closed EnrollRequest shape" in e for e in problems(data))
    data = copy.deepcopy(transcript())
    result = next(m for m in data["messages"] if m["name"] == "EnrollResult")
    result["body"].pop("credential_id")
    assert any("missing member 'credential_id'" in e for e in problems(data))
    data = copy.deepcopy(transcript())
    data["messages"].append({"name": "EnrollHandshake", "body": {}})
    assert any("is not an enrollment message" in e for e in problems(data))


def test_the_state_walk_follows_the_closed_machine():
    data = dict(transcript(), states=["challenged", "committed"])
    assert any("is not an edge" in e for e in problems(data))
    data = dict(transcript(), states=["proof_received", "committing", "committed"])
    assert any("starts at 'challenged'" in e for e in problems(data))
    # The result is delivered at `committed`, never at `approved`.
    data = copy.deepcopy(transcript("enrollment-pending-approval-then-committed"))
    for entry in data["messages"]:
        if entry["name"] == "EnrollStatusResponse" and entry["body"]["state"] == "approved":
            entry["body"]["result"] = {"stub": True}
    assert any("carries `result` exactly when" in e for e in problems(data))


def test_the_client_decides_the_bootstrap_refusals_against_its_anchor():
    for fid, reason in (("enrollment-broker-unanchored", "broker_unanchored"),
                        ("enrollment-attestation-stale", "attestation_stale"),
                        ("enrollment-attestation-revoked", "attestation_revoked")):
        data = transcript(fid)
        assert data["reject_reason"] == reason and data["client_abort"] is True
        assert problems(data) == [], fid
        assert any("client_abort" in e for e in problems({k: v for k, v in data.items()
                                                          if k != "client_abort"}))
    assert V.ENROLL_CLIENT_REASONS <= V.ENROLL_REJECT_REASONS


def test_credential_reissue_revokes_only_its_own_pair():
    data = copy.deepcopy(transcript("credential-reissue-revokes-previous"))
    data["credentials_after"] = [dict(r, state="active") for r in data["credentials_after"]]
    assert any("live credentials" in e for e in problems(data))
    data = copy.deepcopy(transcript("credential-reissue-revokes-previous"))
    data["credentials_after"] = [r for r in data["credentials_after"]
                                 if r["host_id"] == data["messages"][0]["body"]["host_id"]]
    assert any("not the ledger this exchange produces" in e for e in problems(data))
    # A credential operation walks no enrollment state machine.
    data = dict(transcript("credential-reissue-revokes-previous"),
                states=["challenged", "committed"])
    assert any("walks no enrollment state machine" in e for e in problems(data))


def test_a_refused_exchange_issues_and_revokes_nothing():
    data = copy.deepcopy(transcript("credential-reissue-key-not-pinned"))
    data["credentials_after"] = data["credentials_after"] + [
        {"credential_id": "01JADZCRDC0000000000000000", "actor_id": A,
         "host_id": "01JADZH0STAKM4P6R8S0V2W4XR", "state": "active"}]
    assert any("issues and revokes nothing" in e for e in problems(data))


def test_the_walk_must_end_where_the_outcome_says():
    ok = ["challenged", "proof_received", "committing", "committed"]
    assert any("ends at 'failed'" in e
               for e in problems(dict(transcript("enrollment-token-consumed"), states=ok)))
    assert any("ends at 'rejected'" in e
               for e in problems(dict(transcript("enrollment-pending-rejected"), states=ok)))
    assert any("ends at 'committed'" in e for e in problems(
        dict(transcript(), states=["challenged", "proof_received", "failed"],
             expected="accept")))
    aborted = transcript("enrollment-broker-unanchored")
    assert any("leaves the broker's record at 'challenged'" in e
               for e in problems(dict(aborted, states=["challenged", "failed"])))


def test_every_committed_transcript_is_recomputed_clean():
    fixtures = V.REPO_ROOT / "conformance" / "fixtures"
    walked = 0
    for path in sorted(fixtures.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("shape") != V.ENROLLMENT_SHAPE:
            continue
        walked += 1
        assert problems(data) == [], data["id"]
        assert data["category"] == "enrollment"
        assert data["anchor"] == "authority"
    assert walked >= 20


def test_enrollment_pending_carries_the_candidate_and_its_host_proposal():
    payload = {"enrollment_id": ENROLLMENT, "actor_kind": "device", "key": KEY_RECORD,
               "requested_at": "2026-09-07T12:00:00.000Z",
               "expires_at": "2026-09-07T13:00:00.000Z"}
    assert V.validate_event(authority_event("enrollment.pending", payload)) == []
    for host in ({"id": H}, {"new": "db-01"}):
        assert V.validate_event(authority_event(
            "enrollment.pending", {**payload, "host": host})) == [], host
    # A proposal is EXACTLY one of {id} / {new}: never both, never a bare string.
    for bad in ({"id": H, "new": "db-01"}, {}, "db-01", {"id": "host-1"}, {"new": ""}):
        assert errs_with("host", authority_event("enrollment.pending", {**payload, "host": bad})), bad
    assert errs_with("KeyRecord", authority_event(
        "enrollment.pending", {**payload, "key": "ed25519:base64url"}))
    assert errs_with("requested_at must be an RFC 3339", authority_event(
        "enrollment.pending", {**payload, "requested_at": "yesterday"}))
    assert errs_with("actor_kind", authority_event(
        "enrollment.pending", {**payload, "actor_kind": "robot"}))


def test_a_rejecting_decision_selects_no_host():
    reject = {"enrollment_id": ENROLLMENT, "decision": "reject", "reason": "unknown device"}
    assert V.validate_event(authority_event("enrollment.decision", reject)) == []
    assert errs_with("carries no host_id", authority_event(
        "enrollment.decision", {**reject, "host_id": H}))
    # An empty delegation array is meaningful: principal.grants removes every grant.
    assert V.validate_event(authority_event(
        "principal.grants", {"actor_id": B, "delegation": []})) == []


def test_nested_signed_objects_are_as_closed_as_standalone_ones():
    data = copy.deepcopy(transcript())
    challenge = next(m for m in data["messages"] if m["name"] == "EnrollChallenge")
    challenge["body"]["broker_attestation"]["extra"] = 1
    assert any("closed authority.attestation shape" in e for e in problems(data))
    data = copy.deepcopy(transcript())
    challenge = next(m for m in data["messages"] if m["name"] == "EnrollChallenge")
    challenge["body"]["attestation_status"].pop("issued_at")
    assert any("an attestation status is exactly" in e for e in problems(data))
    data = copy.deepcopy(transcript())
    proof = next(m for m in data["messages"] if m["name"] == "EnrollProof")
    proof["body"]["token"]["scope"] = "all"
    assert any("closed EnrollToken shape" in e for e in problems(data))


def test_time_and_freshness_inputs_are_typed():
    assert any("non-negative integer" in e
               for e in problems(dict(transcript(), attestation_status_max_age="a day")))
    assert any("RFC 3339 UTC instant" in e
               for e in problems(dict(transcript(), broker_time="yesterday")))
    # The client judges the status age by its own clock (`client_time`), so shrinking the window flips it.
    tightened = dict(transcript(), attestation_status_max_age=60)
    assert any("recomputed outcome is attestation_stale" in e for e in problems(tightened))


def test_host_proposals_are_exactly_one_form():
    # The proposal's form is a closed VALUE domain, so a malformed one is the
    # typed refusal of the side that received the request, not a shape error.
    data = copy.deepcopy(transcript())
    request = next(m for m in data["messages"] if m["name"] == "EnrollRequest")
    request["body"]["host"] = {"id": H, "new": "db-01"}
    assert any("recomputed outcome is message_malformed" in e for e in problems(data))
    assert V.enroll_value_problems("EnrollRequest", request["body"])[0].startswith(
        "EnrollRequest.host must be exactly")


def test_sig_key_id_is_the_content_derived_key_id():
    signed = base(type="group.membership", content_type="application/json", sig=SIG,
                  payload={"group": "g", "actor_id": B, "op": "join"})
    assert V.validate_event(signed) == []
    for bad in (A + "#k1", "", None, KEY_ID + "=", KP.b64u(b"short")):
        broken = base(type="group.membership", content_type="application/json",
                      payload={"group": "g", "actor_id": B, "op": "join"},
                      sig={**SIG, "key_id": bad})
        assert errs_with("content-derived key_id", broken), bad
    # `broker_sig` uses the same container and the same rule.
    annotated = dict(signed, broker_sig={**SIG, "key_id": A + "#b1"})
    assert errs_with("content-derived key_id", annotated)


def test_delegation_is_a_set():
    assert V.validate_event(authority_event(
        "principal.grants", {"actor_id": B, "delegation": ["human", "device"]})) == []
    assert errs_with("without a repeated kind", authority_event(
        "principal.grants", {"actor_id": B, "delegation": ["human", "device", "human"]}))
    assert errs_with("without a repeated kind", authority_event(
        "enrollment.decision", {"enrollment_id": ENROLLMENT, "decision": "approve",
                                "delegation": ["service", "service"]}))
    assert V.delegation_problems([], "x") == []          # empty removes every grant


def test_a_replayed_proof_is_its_own_typed_failure():
    data = transcript("enrollment-replayed-proof-rejected")
    assert data["reject_reason"] == "proof_replayed"
    assert problems(data) == []
    # It is NOT proof_invalid: the signature is good, the nonces are spent.
    assert any("recomputed outcome is proof_replayed" in e
               for e in problems(dict(data, reject_reason="proof_invalid")))
    assert {"proof_replayed", "proof_invalid"} <= V.ENROLL_REJECT_REASONS


def test_expired_and_failed_edges_are_the_normative_ones():
    # every pre-commit state, and `committed`: the record deadline reached before
    # the credential was first used
    assert V.ENROLL_EXPIRED_FROM == {"challenged", "proof_received", "pending", "approved",
                                     "committed"}
    assert V.ENROLL_FAILED_FROM == {"proof_received", "pending", "approved", "committing"}
    # `failed` never follows `challenged` (no proof was received yet) and
    # `expired` never follows `committing` (the local commit has begun).
    assert any("is not an edge" in e
               for e in problems(dict(transcript(), states=["challenged", "failed"])))
    assert any("is not an edge" in e for e in problems(dict(
        transcript(), states=["challenged", "proof_received", "committing", "expired"])))


def test_the_normative_check_order_puts_the_host_proposal_before_token_missing():
    # A tokenless host proposal at a broker that forbids host decisions reports
    # host_approval_required even when the policy also requires a token.
    data = copy.deepcopy(transcript("enrollment-host-proposal-not-permitted"))
    challenge = next(m for m in data["messages"] if m["name"] == "EnrollChallenge")
    challenge["body"]["policy"]["token_required"] = True
    assert any("recomputed outcome is host_approval_required" in e
               for e in problems(dict(data, expected="reject",
                                      reject_reason="token_missing")))


def test_a_loopback_request_makes_no_host_proposal():
    # On loopback the broker ignores the request's `host` (PROTOCOL.md 17.2.1), so
    # the policy on host decisions refuses nothing there.
    data = copy.deepcopy(transcript("enrollment-host-proposal-not-permitted"))
    assert problems(data) == [] and data["channel"] == "offhost"
    del data["tls_key"]
    data["channel"] = "loopback"
    data["messages"] = [m for m in data["messages"] if not m["name"].startswith("EnrollHello")]
    assert any("recomputed outcome is accept," in e for e in problems(data))


# --- Causality, relational checks, root chain, ledger -------------------------

def test_host_enrollment_causality_is_closed():
    data = transcript("host-enrollment-additional-host")
    request = next(m["body"] for m in data["messages"] if m["name"] == "HostEnrollRequest")
    proof = next(m["body"] for m in data["messages"] if m["name"] == "EnrollProof")
    challenge = next(m["body"] for m in data["messages"] if m["name"] == "EnrollChallenge")
    # The token is in the REQUEST, the challenge echoes the host it claims, and
    # the proof echoes the EXACT token.
    assert request["token"] == proof["token"]
    assert challenge["host_id"] == request["token"]["host_id"]
    assert proof["key"] == data["pin_before"]["key"]
    assert proof["actor_kind"] == data["pin_before"]["actor_kind"]
    for fid in ("host-enrollment-token-missing-in-request", "host-enrollment-token-changed",
                "host-enrollment-late-token"):
        assert transcript(fid)["reject_reason"] == "token_invalid", fid
        assert problems(transcript(fid)) == [], fid
    assert transcript("host-enrollment-kind-mismatch")["reject_reason"] == "proof_invalid"
    # Dropping the token from the request breaks the causal order.
    broken = copy.deepcopy(data)
    del next(m for m in broken["messages"] if m["name"] == "HostEnrollRequest")["body"]["token"]
    assert any("recomputed outcome is token_invalid" in e for e in problems(broken))


def test_the_bootstrap_checks_are_relational():
    assert transcript("enrollment-status-other-broker")["reject_reason"] == "attestation_stale"
    assert transcript("enrollment-status-future-dated")["reject_reason"] == "attestation_stale"
    for fid in ("enrollment-status-other-broker", "enrollment-status-future-dated"):
        assert problems(transcript(fid)) == [], fid
        assert transcript(fid)["client_abort"] is True
    # An attestation about another broker is not this broker's anchor.
    data = copy.deepcopy(transcript())
    challenge = next(m["body"] for m in data["messages"] if m["name"] == "EnrollChallenge")
    challenge["broker_attestation"]["broker_id"] = "01JADZBRKRBKM4P6R8S0V2W4XV"
    assert any("recomputed outcome is broker_unanchored" in e for e in problems(data))


def test_challenge_expiry_is_typed_both_ways():
    data = transcript("enrollment-challenge-expired")
    assert data["reject_reason"] == "challenge_expired" and problems(data) == []
    assert data["states"][-1] == "failed" and "client_abort" not in data
    # The other branch: a proof that does not carry the challenge's own expiry.
    mutated = copy.deepcopy(transcript())
    next(m for m in mutated["messages"]
         if m["name"] == "EnrollProof")["body"]["expires_at"] = "2026-09-07T12:04:00.000Z"
    assert any("recomputed outcome is challenge_expired" in e for e in problems(mutated))
    assert "challenge_expired" in V.ENROLL_REJECT_REASONS


def test_token_issuer_and_host_claim():
    assert transcript("enrollment-token-issuer-not-anchor")["reject_reason"] == "token_invalid"
    assert transcript("enrollment-token-host-mismatch")["reject_reason"] == "token_host_mismatch"
    for fid in ("enrollment-token-issuer-not-anchor", "enrollment-token-host-mismatch"):
        assert problems(transcript(fid)) == [], fid
    # The issuer is the EXACT KeyRecord, not merely a key with the right id.
    data = copy.deepcopy(transcript())
    token = next(m for m in data["messages"] if m["name"] == "EnrollToken")["body"]
    token["issuer"] = dict(token["issuer"], public_key=data["keys"]["broker"]["public_key"])
    # Changing the issuer also breaks the token's own signature, so either the
    # signature check or the recomputed verdict may report it first.
    assert any("recomputed outcome is token_invalid" in e or "does not verify" in e
               for e in problems(data))
    assert "token_host_mismatch" in V.ENROLL_REJECT_REASONS


def test_the_root_chain_and_its_clock_rule():
    upgraded = transcript("enrollment-root-rotation-chain-upgrades-anchor")
    chain = next(m["body"] for m in upgraded["messages"]
                 if m["name"] == "EnrollChallenge")["root_chain"]
    assert len(chain) == 1 and chain[0].keys() == V.ROOT_ROTATION_KEYS
    for fid, reason in (("enrollment-root-rotation-chain-upgrades-anchor", None),
                        ("enrollment-root-rotation-old-root-within-grace", None),
                        ("enrollment-root-rotation-old-root-after-grace", "broker_unanchored"),
                        ("enrollment-root-rotation-chain-broken", "broker_unanchored")):
        data = transcript(fid)
        assert problems(data) == [], fid
        assert data.get("reject_reason") == reason, fid
    # The deadline is the only difference between the two old-root cases. Both
    # clocks move together (they must stay inside max_clock_skew), and past
    # grace_until the old-root attestation is no longer accepted.
    after = copy.deepcopy(transcript("enrollment-root-rotation-old-root-within-grace"))
    past = "2026-10-01T00:00:01.000Z"
    after["broker_time"] = after["client_time"] = past
    next(m for m in after["messages"]
         if m["name"] == "EnrollChallenge")["body"]["broker_time"] = past
    assert any("recomputed outcome is broker_unanchored" in e for e in problems(after))
    # An empty chain is legal and means the root never rotated.
    assert next(m["body"] for m in transcript()["messages"]
                if m["name"] == "EnrollChallenge")["root_chain"] == []


def test_the_credential_ledger_is_replayed_not_asserted():
    for fid in ("credential-reissue-concurrent-two-proofs",
                "credential-reissue-lost-result-retry",
                "credential-reissue-fresh-nonces-supersede"):
        assert problems(transcript(fid)) == [], fid
    # The retry mints nothing: one active credential, and it is the first one.
    retry = transcript("credential-reissue-lost-result-retry")
    issued = [m["body"]["credential_id"] for m in retry["messages"]
              if m["name"] == "CredentialResult"]
    assert len(issued) == 2 and issued[0] == issued[1]
    host = next(m["body"]["host_id"] for m in retry["messages"]
                if m["name"] == "CredentialResult")
    active = [r for r in retry["credentials_after"]
              if r["state"] == "active" and r["host_id"] == host]
    assert [r["credential_id"] for r in active] == [issued[0]]
    # A "retry" that answers with a different credential is not a retry.
    broken = copy.deepcopy(retry)
    results = [m for m in broken["messages"] if m["name"] == "CredentialResult"]
    results[-1]["body"] = dict(results[-1]["body"], credential_id="01JADZCRDD0000000000000000")
    assert any("different results name the credential" in e or "not the ledger" in e
               for e in problems(broken))
    # Two independent proofs supersede in order.
    concurrent = transcript("credential-reissue-concurrent-two-proofs")
    assert len([r for r in concurrent["credentials_after"] if r["state"] == "active"]) == 2
    stale = copy.deepcopy(concurrent)
    stale["credentials_after"] = [dict(r, state="active") for r in stale["credentials_after"]]
    assert any("live credentials" in e for e in problems(stale))


def test_the_attestation_artifact_is_one_object_in_two_places():
    data = transcript("authority-attestation-artifact-round-trip")
    assert problems(data) == []
    logged = data["logged_event"]
    challenge = next(m["body"] for m in data["messages"] if m["name"] == "EnrollChallenge")
    assert logged["type"] == "authority.attestation"
    assert logged["payload"] == challenge["broker_attestation"]
    assert "sig" in logged["payload"]        # the inner signature travels with it
    # Swapping in a DIFFERENT, validly signed artifact is caught by the compare.
    errs = []
    V.check_attestation_round_trip(
        dict(data, logged_event=dict(logged, payload=dict(logged["payload"], domain="LEAF-B"))),
        {"EnrollChallenge": [challenge]}, data["keys"], errs)
    assert any("carried VERBATIM" in e or "inner signature does not verify" in e for e in errs)


def test_the_root_rotation_form_on_the_wire():
    rotation = {"actor_id": A, "key_epoch": 2, "authority": "self", "new_key": KEY_RECORD,
                "grace_until": "2026-10-01T00:00:00.000Z", "sig": INNER_SIG}
    event = base(type="identity.revision", content_type="application/json", sig=SIG,
                 payload=rotation)
    # the root form is admitted only for the declared domain authority principal
    assert V.validate_event(event, authority_actor_id=A) == []
    assert errs_with("root rotation", event)
    # `grace_until` and the inner sig go together, and only on a self-rotation.
    for payload in ({k: v for k, v in rotation.items() if k != "sig"},
                    {k: v for k, v in rotation.items() if k != "grace_until"},
                    dict(rotation, authority="enrollment"),
                    {k: v for k, v in rotation.items() if k != "new_key"} | {"revoked": True}):
        broken = base(type="identity.revision", content_type="application/json", sig=SIG,
                      payload=payload)
        assert errs_with("root rotation", broken), payload.keys()


# --- Rollback, pin binding, two clocks, authority -----------------------------

def test_two_clocks_are_used_for_different_decisions():
    skew = transcript("enrollment-clock-skew-rejected")
    assert skew["reject_reason"] == "clock_skew" and skew["client_abort"] is True
    assert problems(skew) == [] and "clock_skew" in V.ENROLL_CLIENT_REASONS
    # Bootstrap freshness is judged by the CLIENT's clock: a status dated after
    # the broker's instant but before the client's is fresh.
    lenient = transcript("enrollment-status-fresh-by-client-clock")
    assert problems(lenient) == [] and lenient["expected"] == "accept"
    status = next(m["body"] for m in lenient["messages"]
                  if m["name"] == "EnrollChallenge")["attestation_status"]
    assert lenient["broker_time"] < status["issued_at"] < lenient["client_time"]
    assert any("recomputed outcome is attestation_stale" in e
               for e in problems(dict(lenient, client_time=lenient["broker_time"])))
    # The transcript's broker_time is the ISSUANCE instant the first challenge
    # states, which is the one the client compares its own clock against.
    drifted = copy.deepcopy(transcript())
    drifted["broker_time"] = "2026-09-07T12:00:06.000Z"
    assert any("is the ISSUANCE instant" in e for e in problems(drifted))


def test_the_chain_cannot_be_truncated_or_rolled_back():
    for fid in ("enrollment-root-chain-truncated-rejected",
                "enrollment-root-chain-below-client-epoch-rejected"):
        data = transcript(fid)
        assert data["reject_reason"] == "broker_unanchored", fid
        assert data["client_abort"] is True and problems(data) == [], fid
    # The status names the epoch the chain must end at.
    truncated = transcript("enrollment-root-chain-truncated-rejected")
    challenge = next(m["body"] for m in truncated["messages"]
                     if m["name"] == "EnrollChallenge")
    assert challenge["root_chain"] == []
    assert challenge["attestation_status"]["root_epoch"] == 2
    # The anchor is a PAIR and only ever advances.
    assert transcript("enrollment-root-chain-below-client-epoch-rejected")[
        "client_anchor_epoch"] == 2
    assert any("recomputed outcome is broker_unanchored" in e
               for e in problems(dict(transcript(), client_anchor_epoch=2)))
    assert V.ATTESTATION_STATUS_KEYS == {"broker_id", "attestation_digest", "root_epoch",
                                         "revoked", "issued_at", "sig"}


def test_credential_proof_is_bound_through_actor_id():
    shape = V.ENROLL_MESSAGES["CredentialProof"]
    assert set(shape["required"]) == {"nonce_c", "nonce_b", "broker_id", "actor_id", "host_id",
                                      "expires_at", "sig"}
    assert not (set(shape["required"]) & {"actor_kind", "key"})
    not_pinned = transcript("credential-reissue-key-not-pinned")
    assert not_pinned["reject_reason"] == "proof_invalid" and problems(not_pinned) == []
    # The retry and the replay are separated by equality of the WHOLE message.
    replayed = transcript("credential-reissue-changed-message-spent-nonces")
    assert replayed["reject_reason"] == "proof_replayed" and problems(replayed) == []
    proofs = [m["body"] for m in replayed["messages"] if m["name"] == "CredentialProof"]
    assert len(proofs) == 2
    assert (proofs[0]["nonce_c"], proofs[0]["nonce_b"]) == (proofs[1]["nonce_c"],
                                                            proofs[1]["nonce_b"])
    assert proofs[0] != proofs[1]
    retry = transcript("credential-reissue-lost-result-retry")
    retried = [m["body"] for m in retry["messages"] if m["name"] == "CredentialProof"]
    assert retried[0] == retried[1] and problems(retry) == []
    # A proof whose actor_id is not the pin's is not bound to it.
    stray = copy.deepcopy(transcript("credential-reissue-revokes-previous"))
    stray["pin_before"] = dict(stray["pin_before"], actor_id=B)
    assert any("recomputed outcome is proof_invalid" in e for e in problems(stray))


def test_only_the_root_or_an_attested_broker_key_decides():
    data = transcript("enrollment-decision-by-non-authority-rejected")
    assert data["reject_reason"] == "authority_invalid" and problems(data) == []
    decision = next(m["body"] for m in data["messages"] if m["name"] == "enrollment.decision")
    assert decision["sig"]["key_id"] == data["keys"]["candidate"]["key_id"]
    # A refused decision is a Phase A rejection of the EVENT: it writes nothing,
    # so the record stays `pending` for a valid decision rather than failing.
    assert data["states"][-1] == "pending"
    assert any("writes nothing" in e
               for e in problems(dict(data, states=data["states"] + ["failed"])))
    # The approving transcript is signed by the root and passes.
    assert problems(transcript("enrollment-pending-approval-then-committed")) == []
    # There is no capability role: `keys` is a closed set with no grantee in it.
    assert V.ENROLL_KEY_ROLES == {"authority", "broker", "broker_next", "candidate", "impostor",
                                  "rogue_authority", "new_root", "next_root", "branch_root",
                                  "fresh_candidate"}
    # `broker_next` is a second DELEGATED key of the same broker, not a second
    # decider: which broker key may decide is the effective attestation's, at the
    # commit's own instant, and never a role.
    assert V.ENROLL_BROKER_ROLES == {"broker", "broker_next"}


def test_a_mislabeled_container_is_caught_before_the_cryptography():
    record = dict(KEY_RECORD)
    other = KP.key_record(KP.ED25519, KP.b64u_decode(
        "_VC447FE6iRPv3c39VC8jdDCZQu8Gq2oM8oX_42_Mps"))
    value = KP.b64u(bytes(64))          # well-formed encoding, wrong signature
    container = {"alg": "ed25519", "key_id": other["key_id"], "value": value}
    codes = [code for code, _ in KP.signature_problems(record, container, b"{}")]
    # The label is refused BEFORE the cryptography, so this never reaches verify.
    assert codes == ["key_id_mismatch"]
    # The rule reaches inner artifact signatures too.
    payload = {"broker_id": BROKER, "revoked": True,
               "sig": {"alg": "ed25519", "key_id": other["key_id"], "value": value}}
    assert any("key_id" in p for p in
               V.artifact_signature_problems(payload, "artifact", record))


# --- Anchor state, preflight, broker as principal -----------------------------

def test_the_anchor_is_the_genesis_root_plus_what_it_upgraded_to():
    for fid in ("enrollment-from-upgraded-anchor-accepted",
                "credential-reissue-from-upgraded-anchor-accepted"):
        data = transcript(fid)
        assert problems(data) == [], fid
        assert data["anchor"] == "authority"          # always the GENESIS root
        assert data["client_anchor_epoch"] == 2 and data["client_current_root"] == "new_root"
    # The whole chain is re-verified from the genesis anchor, never a suffix.
    upgraded = transcript("enrollment-from-upgraded-anchor-accepted")
    chain = next(m["body"] for m in upgraded["messages"]
                 if m["name"] == "EnrollChallenge")["root_chain"]
    assert len(chain) == 1
    assert chain[0]["sig"]["key_id"] == upgraded["keys"]["authority"]["key_id"]
    # Claiming another root at the held epoch is not a fixture-shape slip: the
    # chain no longer contains the client's pair, so it is a different history.
    assert any("recomputed outcome is broker_unanchored" in e
               for e in problems(dict(upgraded, client_current_root="authority")))
    assert any("recomputed outcome is broker_unanchored" in e
               for e in problems(dict(upgraded, client_anchor_epoch=3)))
    # The rollback negative states a coherent client state: epoch 2 AND its root.
    rollback = transcript("enrollment-root-chain-below-client-epoch-rejected")
    assert rollback["client_current_root"] == "new_root"
    assert rollback["reject_reason"] == "broker_unanchored" and problems(rollback) == []


def test_the_offhost_preflight_authenticates_before_any_secret():
    happy = transcript("enrollment-offhost-preflight-happy-path")
    assert problems(happy) == [] and happy["channel"] == "offhost"
    names = [m["name"] for m in happy["messages"]]
    assert names[:2] == ["EnrollHello", "EnrollHelloResult"]
    assert names.index("EnrollRequest") > names.index("EnrollHelloResult")
    result = next(m["body"] for m in happy["messages"] if m["name"] == "EnrollHelloResult")
    assert result["broker_attestation"]["broker_key"]["public_key"] == happy["tls_key"]
    # An EnrollHello carries a nonce and nothing else: no key, no token.
    hello = next(m["body"] for m in happy["messages"] if m["name"] == "EnrollHello")
    assert set(hello) == {"nonce_h"}
    # A relay that terminates TLS presents a key that is not the attested one.
    relay = transcript("enrollment-offhost-tls-relay-rejected")
    assert relay["reject_reason"] == "broker_unanchored" and relay["client_abort"] is True
    assert "states" not in relay          # the broker never opened a record
    assert problems(relay) == []
    assert any("recomputed outcome is broker_unanchored" in e for e in problems(
        dict(happy, tls_key=happy["keys"]["candidate"]["public_key"])))
    # Ordering and channel consistency are fixture-shape rules.
    assert any("opens with the secret-free preflight" in e for e in problems(
        dict(happy, messages=happy["messages"][2:])))
    assert any("carries no preflight" in e for e in problems(dict(happy, channel="loopback")))
    # The challenge repeats the preflight's attestation verbatim.
    drifted = copy.deepcopy(happy)
    challenge = next(m for m in drifted["messages"] if m["name"] == "EnrollChallenge")
    challenge["body"]["attestation_status"] = next(
        m for m in transcript("enrollment-status-future-dated")["messages"]
        if m["name"] == "EnrollChallenge")["body"]["attestation_status"]
    assert any("is not the preflight's" in e for e in problems(drifted))
    # Every other transcript is the loopback trace and carries no preflight.
    assert transcript()["channel"] == "loopback"


def envelope_fixture(fid):
    path = V.REPO_ROOT / "conformance" / "fixtures" / f"{fid}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_a_broker_is_a_principal_and_publishes_as_itself():
    broker_id = "01JADZBRKRAKM4P6R8S0V2W4XT"
    for fid in ("event-schema-identity-revision-genesis-by-broker-principal",
                "event-schema-enrollment-pending-by-broker-principal",
                "event-schema-enrollment-decision-by-broker-principal"):
        data = envelope_fixture(fid)
        assert data["input"]["actor"] == {"kind": "service", "id": broker_id}, fid
        assert V.authority_event_problems(data, data["input"]) == [], fid
        # Its pinned key is the ATTESTED broker_key, and it signs with that.
        attested = data["attestations"][0]["broker_key"]
        assert data["input"]["sig"]["key_id"] == attested["key_id"], fid
    # The domain authority principal publishes with the root.
    authority = envelope_fixture("event-schema-enrollment-decision-valid")
    assert authority["input"]["actor"]["id"] == authority["authority_actor_id"]
    assert V.authority_event_problems(authority, authority["input"]) == []


def test_authority_is_the_attestation_being_current():
    for fid, code in (("event-schema-authority-event-attestation-expired", "authority_invalid"),
                      ("event-schema-authority-event-attestation-revoked", "authority_invalid"),
                      ("event-schema-authority-event-unrelated-key", "authority_invalid"),
                      ("event-schema-authority-event-root-key-actor-mismatch", "sig_invalid")):
        data = envelope_fixture(fid)
        assert data["reject_reason"] == code, fid
        found = V.authority_event_problems(data, data["input"])
        assert found and found[0].startswith(code), (fid, found)
    # Phase A comes first: the root key signing a broker principal's envelope is
    # a signature failure, not a subtle authority question.
    mismatch = envelope_fixture("event-schema-authority-event-root-key-actor-mismatch")
    assert mismatch["input"]["sig"]["key_id"] == mismatch["authority_key"]["key_id"]
    assert mismatch["input"]["actor"]["id"] != mismatch["authority_actor_id"]
    # Moving the clock inside the expired window restores the authority.
    expired = envelope_fixture("event-schema-authority-event-attestation-expired")
    inside = dict(expired, broker_time=expired["attestations"][0]["not_before"])
    assert V.authority_event_problems(inside, expired["input"]) == []


# --- Value domains, chain binding, attestation selection ----------------------

def value_problems(name, body):
    return V.enroll_value_problems(name, body)


def test_the_enrollment_value_domains_are_closed():
    good = "Bvcgkti1U1AhfFkTWG0Vig"                       # 16 bytes, canonical, 22 chars
    assert V.is_enroll_nonce(good) and len(good) == V.ENROLL_NONCE_CHARS
    # Every way a nonce can be wrong while its 16 bytes look right.
    for bad in (good[:-1] + "+",            # outside the base64url alphabet
                good + "==",                # padded: a second spelling
                good + "AA",                # 18 bytes: the wrong width
                good[:-1] + "B",            # 22 chars, trailing pad bits set
                good[:21], "", None, 16):
        assert not V.is_enroll_nonce(bad), bad
        assert value_problems("EnrollChallenge", {"nonce_b": bad}), bad
    for member in V.ENROLL_NONCE_MEMBERS:
        assert value_problems("EnrollHello", {member: "nope"})
        assert value_problems("EnrollHello", {member: good}) == []
    # ULIDs, RFC 3339 UTC times, and counters.
    for member in V.ENROLL_ULID_MEMBERS:
        assert value_problems("EnrollResult", {member: A}) == []
        for bad in (UUID7, "host-1", A.lower(), A + "0", 7, None):
            assert value_problems("EnrollResult", {member: bad}), (member, bad)
    for member in V.ENROLL_TIME_MEMBERS:
        assert value_problems("EnrollToken", {member: "2026-09-07T12:00:05.000Z"}) == []
        for bad in ("2026-09-07T12:00:05+02:00",     # the envelope profile is Z-suffixed
                    "2026-09-07T23:59:60Z",          # a leap second is outside the profile
                    "2026-02-30T00:00:00Z", "yesterday", 0, None):
            assert value_problems("EnrollToken", {member: bad}), (member, bad)
    for member in V.ENROLL_COUNT_MEMBERS:
        assert value_problems("EnrollToken", {member: 1}) == []
        for bad in (0, -1, 1.0, True, "1", None):
            assert value_problems("EnrollToken", {member: bad}), (member, bad)
    # The closed kind, decision and state vocabularies.
    assert value_problems("EnrollProof", {"actor_kind": "agent"}) == []
    assert value_problems("EnrollProof", {"actor_kind": "robot"})
    assert value_problems("EnrollToken", {"allowed_kinds": ["agent", "service"]}) == []
    for bad in ([], ["agent", "agent"], ["robot"], "agent", None):
        assert value_problems("EnrollToken", {"allowed_kinds": bad}), bad
    assert V.ENROLL_DECISIONS == {"approve", "reject"}
    for good_decision in sorted(V.ENROLL_DECISIONS):
        assert value_problems("enrollment.decision", {"decision": good_decision}) == []
    assert value_problems("enrollment.decision", {"decision": "approved"})
    for state in sorted(V.ENROLL_STATES):
        assert value_problems("EnrollStatusResponse", {"state": state}) == []
    assert value_problems("EnrollStatusResponse", {"state": "nearly"})
    # The opaque credential material is still ONE value on the wire.
    assert value_problems("CredentialResult", {"transport_credential": good}) == []
    for bad in ("", good + "=", "not base64url!", None):
        assert value_problems("CredentialResult", {"transport_credential": bad}), bad
    # The host proposal and the challenge policy.
    assert value_problems("EnrollRequest", {"host": {"id": H}}) == []
    assert value_problems("EnrollRequest", {"host": {"new": "db-01"}}) == []
    assert value_problems("EnrollRequest", {"host": {"id": H, "new": "db-01"}})
    policy = {"allowed_algs": ["ed25519", "es256"], "token_required": False,
              "approval_required": True}
    assert value_problems("EnrollChallenge", {"policy": policy}) == []
    for bad in ({**policy, "allowed_algs": []}, {**policy, "allowed_algs": ["rsa2048"]},
                {**policy, "allowed_algs": ["ed25519", "ed25519"]},
                {**policy, "allowed_algs": "ed25519"}, {**policy, "token_required": "true"},
                {**policy, "approval_required": 1}, "closed"):
        assert value_problems("EnrollChallenge", {"policy": bad}), bad


def test_message_malformed_is_first_and_refused_by_the_receiving_side():
    assert "message_malformed" in V.ENROLL_REJECT_REASONS
    # It is NOT a client-only code: the side that RECEIVES the message refuses it.
    assert "message_malformed" not in V.ENROLL_CLIENT_REASONS
    broker_side = ("enrollment-hello-nonce-h-invalid-alphabet-rejected",
                   "enrollment-request-nonce-c-padded-rejected")
    client_side = ("enrollment-challenge-nonce-b-wrong-length-rejected",
                   "enrollment-challenge-nonce-b-noncanonical-rejected",
                   "enrollment-challenge-policy-string-boolean-rejected",
                   "enrollment-challenge-policy-unknown-alg-rejected",
                   "enrollment-challenge-policy-duplicate-alg-rejected",
                   "enrollment-challenge-policy-empty-algs-rejected")
    for fid in broker_side + client_side:
        data = transcript(fid)
        assert data["reject_reason"] == "message_malformed" and problems(data) == [], fid
        index, name, _why = V.enroll_first_malformed(data)
        assert index == len(data["messages"]) - 1, fid
        assert (name in V.ENROLL_BROKER_TO_CLIENT) == (fid in client_side), fid
        assert (data.get("client_abort") is True) == (fid in client_side), fid
    # A message the BROKER receives is not a client abort, and one the client
    # receives is not a broker refusal: the direction is not the fixture's choice.
    broker_refusal = transcript(broker_side[1])
    assert any("client_abort is for the checks a client makes" in e
               for e in problems(dict(broker_refusal, client_abort=True)))
    client_refusal = transcript(client_side[0])
    assert any("must declare client_abort: true" in e for e in problems(
        {k: v for k, v in client_refusal.items() if k != "client_abort"}))
    # It is checked FIRST: an empty allowed_algs reports the malformed message,
    # not the alg_unsupported its own key would otherwise produce.
    empty = transcript("enrollment-challenge-policy-empty-algs-rejected")
    challenge = next(m["body"] for m in empty["messages"] if m["name"] == "EnrollChallenge")
    assert challenge["policy"]["allowed_algs"] == []
    assert any("recomputed outcome is message_malformed" in e
               for e in problems(dict(empty, expected="reject",
                                      reject_reason="alg_unsupported")))
    # The signature is not what is wrong: every one of them still verifies.
    assert problems(empty) == []


def test_the_root_chain_is_bound_to_the_pair_the_client_holds():
    for fid in ("enrollment-root-chain-equivocated-branch-rejected",
                "enrollment-root-chain-skips-held-epoch-rejected"):
        data = transcript(fid)
        assert data["reject_reason"] == "broker_unanchored", fid
        assert data["client_abort"] is True and problems(data) == [], fid
        chain = next(m["body"] for m in data["messages"]
                     if m["name"] == "EnrollChallenge")["root_chain"]
        held = data["keys"][data["client_current_root"]]
        # The chain is valid, ends ABOVE the held epoch, and still does not
        # contain the held pair: neither the walk nor the rollback rule sees it.
        assert chain[-1]["key_epoch"] > data["client_anchor_epoch"], fid
        assert not any(link["key_epoch"] == data["client_anchor_epoch"]
                       and link["new_key"] == held for link in chain), fid
    # A chain that PASSES THROUGH the held pair still advances the anchor.
    advances = transcript("enrollment-from-upgraded-anchor-advances-accepted")
    assert advances["expected"] == "accept" and problems(advances) == []
    chain = next(m["body"] for m in advances["messages"]
                 if m["name"] == "EnrollChallenge")["root_chain"]
    held = advances["keys"][advances["client_current_root"]]
    assert [link["key_epoch"] for link in chain] == [2, 3]
    assert chain[0]["new_key"] == held
    status = next(m["body"] for m in advances["messages"]
                  if m["name"] == "EnrollChallenge")["attestation_status"]
    assert status["root_epoch"] == 3
    # The anchor is a PAIR, so an upgraded client states both halves — and only
    # an upgraded one does.
    assert any("states `client_current_root`" in e for e in problems(
        {k: v for k, v in advances.items() if k != "client_current_root"}))
    assert any("belongs to an UPGRADED anchor" in e for e in problems(
        dict(transcript(), client_current_root="new_root")))
    assert any("names no role in `keys`" in e
               for e in problems(dict(advances, client_current_root="impostor")))


def test_the_effective_attestation_is_deterministic():
    def att(key, not_before, valid_until="2026-12-01T00:00:00.000Z", **over):
        return {"broker_id": BROKER, "broker_key": key, "domain": "LEAF-A",
                "not_before": not_before, "valid_until": valid_until, **over}

    first = att("KEY-A", "2026-09-01T00:00:00.000Z")
    later = att("KEY-B", "2026-09-05T00:00:00.000Z")
    pending = att("KEY-B", "2026-10-01T00:00:00.000Z")
    now = V._instant("2026-09-07T12:00:05.000Z")
    # The greatest activated not_before wins, whatever the list order.
    for order in ([first, later], [later, first]):
        assert V.effective_attestation(order, BROKER, now)[0] is later
    # An attestation that has not activated is not a candidate at all.
    assert V.effective_attestation([first, pending], BROKER, now)[0] is first
    # A revocation for the broker leaves it with none, whatever else it holds.
    revoked = {"broker_id": BROKER, "revoked": True}
    assert V.effective_attestation([first, later, revoked], BROKER, now) == (
        None, "this broker's attestation is revoked")
    # Two candidates sharing the greatest not_before are ambiguous, not ordered.
    twin = att("KEY-C", later["not_before"])
    selected, why = V.effective_attestation([first, later, twin], BROKER, now)
    assert selected is None and "equal" in why
    # Nothing for this broker, and nothing activated yet, are distinct answers.
    assert V.effective_attestation([], BROKER, now)[0] is None
    assert V.effective_attestation([pending], BROKER, now) == (
        None, "no attestation for this broker has activated at broker_time")
    assert V.effective_attestation([first], "01JADZBRKRBKM4P6R8S0V2W4XV", now)[0] is None


def test_the_selection_fixtures_pin_every_side_of_the_rule():
    for fid, code in (
            ("event-schema-authority-event-attestation-pre-activation-rejected", "sig_invalid"),
            ("event-schema-authority-event-attestation-superseded-key-rejected", "sig_invalid"),
            ("event-schema-authority-event-attestation-superseded-after-expiry-rejected",
             "sig_invalid"),
            ("event-schema-authority-event-attestation-latest-expired-rejected",
             "authority_invalid"),
            ("event-schema-authority-event-attestation-ambiguous-rejected",
             "authority_invalid")):
        data = envelope_fixture(fid)
        assert data["reject_reason"] == code, fid
        found = V.authority_event_problems(data, data["input"])
        assert found and found[0].startswith(code), (fid, found)
    for fid in ("event-schema-authority-event-attestation-pre-activation-current-key-accepted",
                "event-schema-authority-event-attestation-overlap-current-key-accepted"):
        data = envelope_fixture(fid)
        assert data["expected"] == "accept", fid
        assert V.authority_event_problems(data, data["input"]) == [], fid
    # The overlap pair is one state read two ways: the SAME attestations, the
    # older key refused and the newer accepted.
    older = envelope_fixture("event-schema-authority-event-attestation-superseded-key-rejected")
    newer = envelope_fixture(
        "event-schema-authority-event-attestation-overlap-current-key-accepted")
    assert older["attestations"] == newer["attestations"]
    assert older["input"]["sig"]["key_id"] != newer["input"]["sig"]["key_id"]
    assert newer["input"]["sig"]["key_id"] == older["attestations"][1]["broker_key"]["key_id"]
    # Both of the older attestation's own bounds still hold at broker_time: it is
    # supersession, not expiry, that retires it.
    superseded = older["attestations"][0]
    assert superseded["not_before"] < older["broker_time"] < superseded["valid_until"]


def test_the_genesis_revision_has_exactly_one_route():
    by_broker = envelope_fixture("event-schema-identity-revision-genesis-by-broker-principal")
    by_authority = envelope_fixture(
        "event-schema-genesis-revision-by-authority-principal-rejected")
    assert by_broker["input"]["payload"] == by_authority["input"]["payload"]
    assert by_broker["input"]["payload"]["authority"] == "enrollment"
    assert by_broker["input"]["payload"]["key_epoch"] == 1
    # The broker route is the one: the publisher is the broker principal and it
    # signs with the key its effective attestation names.
    assert V.authority_event_problems(by_broker, by_broker["input"]) == []
    assert by_broker["input"]["actor"]["id"] == by_broker["attestations"][0]["broker_id"]
    # The authority principal's own root-signed copy verifies perfectly and is
    # still refused: the route is the rule, not the signature.
    assert by_authority["reject_reason"] == "authority_invalid"
    assert by_authority["input"]["actor"]["id"] == by_authority["authority_actor_id"]
    assert by_authority["input"]["sig"]["key_id"] == by_authority["authority_key"]["key_id"]
    found = V.authority_event_problems(by_authority, by_authority["input"])
    assert found and found[0].startswith("authority_invalid") and "genesis" in found[0]
    # Only the GENESIS is routed, not `identity.revision` as a type: the
    # authority principal still publishes its own root rotation, with a real
    # signature, and holds authority over it.
    rotation = envelope_fixture("event-schema-identity-revision-root-rotation-valid")
    assert rotation["input"]["type"] == "identity.revision"
    assert rotation["input"]["actor"]["id"] == rotation["authority_actor_id"]
    assert rotation["input"]["payload"]["key_epoch"] >= 2
    assert V.authority_event_problems(rotation, rotation["input"]) == []


def test_the_value_oracle_and_the_selection_are_total_over_arbitrary_json():
    # Both new oracles read parsed fixture JSON, so every one of them must
    # answer rather than raise on a value the grammar never promised.
    weird = [None, True, False, 0, -1, 1.5, "", "x", [], [1], [[]], [{}], {}, {"a": 1},
             {"id": []}, {"new": {}}, {"allowed_algs": [{}], "token_required": []},
             {"name": "EnrollHello"}, {"name": [], "body": []}]
    members = (set(V.ENROLL_NONCE_MEMBERS) | set(V.ENROLL_ULID_MEMBERS)
               | set(V.ENROLL_TIME_MEMBERS) | set(V.ENROLL_COUNT_MEMBERS)
               | {"actor_kind", "allowed_kinds", "decision", "state", "transport_credential",
                  "host", "policy"})
    for name in V.ENROLL_MESSAGES:
        for value in weird:
            assert isinstance(V.enroll_value_problems(name, value), list)
            for member in members:
                assert isinstance(V.enroll_value_problems(name, {member: value}), list)
            V.enroll_first_malformed({"messages": value})
            V.enroll_first_malformed({"messages": [value]})
            V.enroll_first_malformed({"messages": [{"name": name, "body": value}]})
            V.effective_attestation(value if isinstance(value, list) else [value], BROKER, 0)
            V.effective_attestation([{"broker_id": BROKER, "not_before": value,
                                      "valid_until": value}], BROKER, 0)


# --- Session binding, action-local instants, the digest -----------------------

import hashlib  # noqa: E402


def named_of(data):
    named = {}
    for entry in data["messages"]:
        named.setdefault(entry["name"], []).append(entry["body"])
    return named


def verdict(data):
    return V.derive_enrollment_verdict(data, named_of(data), [])


def body_of(data, name, index=0):
    return [m["body"] for m in data["messages"] if m["name"] == name][index]


def entry_of(data, name, index=0):
    return [m for m in data["messages"] if m["name"] == name][index]


# --- Session binding of broker-issued nonces ----------------------------------

def test_a_broker_nonce_is_answered_only_on_the_connection_it_was_issued_on():
    assert "session_mismatch" in V.ENROLL_REJECT_REASONS
    # Broker-side: the client makes no such check, so there is no client_abort.
    assert "session_mismatch" not in V.ENROLL_CLIENT_REASONS
    # ...and it writes nothing, so the record is left exactly as it was.
    assert "session_mismatch" in V.ENROLL_RECORD_UNCHANGED
    for fid in ("enrollment-proof-on-other-connection-rejected",
                "credential-proof-on-other-connection-rejected",
                "enrollment-status-preplay-on-other-connection-rejected"):
        data = transcript(fid)
        assert problems(data) == [] and data["reject_reason"] == "session_mismatch", fid
        assert "client_abort" not in data, fid
        assert any("client_abort is for the checks a client makes" in e
                   for e in problems(dict(data, client_abort=True))), fid
        # It is the CONNECTION alone: put every entry back on one and it passes.
        same = copy.deepcopy(data)
        for entry in same["messages"]:
            entry["conn"] = "c1"
        assert verdict(same) != "session_mismatch", fid


def test_session_binding_covers_each_kind_of_nonce_answering_message():
    assert V.ENROLL_NONCE_B_ISSUERS == {"EnrollChallenge", "CredentialChallenge",
                                        "EnrollStatusChallenge"}
    assert V.ENROLL_NONCE_B_ANSWERS == {"EnrollProof", "CredentialProof", "EnrollStatus"}
    # Each answering kind, moved off the connection its nonce was issued on.
    for fid, answer in (("enrollment-token-happy-path", "EnrollProof"),
                        ("credential-reissue-revokes-previous", "CredentialProof"),
                        ("enrollment-status-recovery-two-step-accepted", "EnrollStatus")):
        clean = transcript(fid)
        assert problems(clean) == [] and clean["expected"] == "accept", fid
        moved = copy.deepcopy(clean)
        entry_of(moved, answer)["conn"] = "c2"
        assert verdict(moved) == "session_mismatch", fid
    # The default connection is `c1`, so a corpus fixture that names none is
    # one session and an entry naming `c1` explicitly changes nothing.
    assert V.ENROLL_DEFAULT_CONN == "c1"
    explicit = copy.deepcopy(transcript())
    entry_of(explicit, "EnrollProof")["conn"] = "c1"
    assert problems(explicit) == []
    # `conn` is part of the ENTRY, never of the signed body.
    assert "conn" in V.ENROLL_ENTRY_KEYS and "conn" not in V.ENROLL_ENTRY_REQUIRED
    for message in transcript("enrollment-proof-on-other-connection-rejected")["messages"]:
        assert "conn" not in message["body"]
    bad = copy.deepcopy(transcript())
    entry_of(bad, "EnrollProof")["conn"] = ""
    assert any("names the connection" in e for e in problems(bad))
    # The wrapper members must not hide the message from the value oracle: a
    # malformed body on an entry that carries `conn` is still message_malformed,
    # which stays FIRST in the normative order.
    hidden = copy.deepcopy(transcript("enrollment-proof-on-other-connection-rejected"))
    body_of(hidden, "EnrollProof")["nonce_c"] = "not-a-nonce"
    assert V.enroll_first_malformed(hidden)[1] == "EnrollProof"
    assert verdict(hidden) == "message_malformed"


def test_the_session_check_sits_after_the_proof_signature():
    # A proof that is BOTH on the wrong connection and signed by the wrong key
    # reports proof_invalid: the signature is what makes it an answer at all.
    data = copy.deepcopy(transcript("enrollment-proof-on-other-connection-rejected"))
    assert verdict(data) == "session_mismatch"
    proof = body_of(data, "EnrollProof")
    proof["sig"]["key_id"] = data["keys"]["broker"]["key_id"]
    assert verdict(data) == "proof_invalid"
    # ...and before the challenge expiry, which is the next step of the order.
    late = copy.deepcopy(transcript("enrollment-proof-on-other-connection-rejected"))
    challenge = body_of(late, "EnrollChallenge")
    entry_of(late, "EnrollProof")["at"] = "2026-09-07T13:00:00.000Z"
    assert challenge["expires_at"] < "2026-09-07T13:00:00.000Z"
    assert verdict(late) == "session_mismatch"


def test_the_status_poll_is_two_steps_and_its_nonce_is_single_use():
    two_step = transcript("enrollment-status-recovery-two-step-accepted")
    assert problems(two_step) == [] and two_step["expected"] == "accept"
    assert [m["name"] for m in two_step["messages"]] == [
        "EnrollStatusRequest", "EnrollStatusChallenge", "EnrollStatus", "EnrollStatusResponse"]
    # The request is UNSIGNED: it only asks for a challenge.
    assert "sig" not in body_of(two_step, "EnrollStatusRequest")
    assert V.ENROLL_MESSAGES["EnrollStatusRequest"] == {"required": ("enrollment_id", "nonce_s"),
                                                        "optional": ()}
    # The poll answers the broker's nonce and echoes the client's.
    poll = body_of(two_step, "EnrollStatus")
    challenge = body_of(two_step, "EnrollStatusChallenge")
    assert poll["nonce_b"] == challenge["nonce_b"] != poll["nonce_s"]
    assert poll["nonce_s"] == challenge["nonce_s"] == body_of(
        two_step, "EnrollStatusRequest")["nonce_s"]
    assert body_of(two_step, "EnrollStatusResponse")["nonce_s"] == poll["nonce_s"]
    assert V.ENROLL_SIGNERS[("EnrollStatus", "sig")] == "candidate"
    assert V.ENROLL_SIGNERS[("EnrollStatusChallenge", "broker_sig")] == "broker"
    # A poll that answers another challenge's nonce is not this exchange.
    forged = copy.deepcopy(two_step)
    body_of(forged, "EnrollStatus")["nonce_b"] = body_of(forged, "EnrollStatus")["nonce_s"]
    assert any("does not match its status challenge" in e for e in problems(forged))
    # A standalone recovery poll opens no enrollment, and it still bootstraps:
    # the status CHALLENGE carries the attestation, its fresh status and the
    # chain, so the client authenticates the broker it is about to hand a poll to
    # from its anchor alone, on the connection it is recovering on.
    assert not any(m["name"] in ("EnrollChallenge", "EnrollHelloResult")
                   for m in two_step["messages"])
    assert V.enroll_presented_attestations(two_step) == [challenge["broker_attestation"]]
    assert two_step["broker_time"] == challenge["broker_time"]
    # Where the transcript DOES carry the bootstrap, every broker_sig of the
    # exchange — the result carried inside an answer included — verifies against
    # the key attested there.
    swapped = copy.deepcopy(transcript("enrollment-lost-result-recovered-via-status"))
    body_of(swapped, "EnrollStatusResponse")["result"]["broker_sig"]["key_id"] = \
        swapped["keys"]["candidate"]["key_id"]
    assert verdict(swapped) == "broker_unanchored"


def test_a_consumed_status_nonce_is_status_replayed_on_its_own_connection():
    data = transcript("enrollment-status-replayed-second-poll-rejected")
    assert problems(data) == [] and data["reject_reason"] == "status_replayed"
    polls = [m for m in data["messages"] if m["name"] == "EnrollStatus"]
    challenges = [m for m in data["messages"] if m["name"] == "EnrollStatusChallenge"]
    # ONE challenge, the SAME signed poll twice, on the SAME connection.
    assert len(challenges) == 1 and len(polls) == 2
    assert polls[0]["body"] == polls[1]["body"]
    assert {p.get("conn", "c1") for p in polls} == {"c1"}
    # Exactly one answer came back, and it carried the result.
    responses = [m["body"] for m in data["messages"] if m["name"] == "EnrollStatusResponse"]
    assert len(responses) == 1 and "result" in responses[0]
    # Drop the repeat and the same transcript is the ordinary recovery.
    once = copy.deepcopy(data)
    once["messages"] = once["messages"][:-1]
    assert verdict(once) is None
    # The refusal is of the POLL: the record already committed and is unchanged.
    assert data["states"][-1] == "committed"
    assert any("refuses one action and writes nothing" in e
               for e in problems(dict(data, states=data["states"] + ["activated"])))


def test_consumption_is_per_nonce_so_a_fresh_challenge_still_recovers():
    fresh = transcript("enrollment-status-fresh-challenge-after-consumed-accepted")
    assert problems(fresh) == [] and fresh["expected"] == "accept"
    challenges = [m["body"] for m in fresh["messages"] if m["name"] == "EnrollStatusChallenge"]
    polls = [m["body"] for m in fresh["messages"] if m["name"] == "EnrollStatus"]
    assert len(challenges) == 2 and challenges[0]["nonce_b"] != challenges[1]["nonce_b"]
    assert len(polls) == 2 and all("result" in m["body"] for m in fresh["messages"]
                                   if m["name"] == "EnrollStatusResponse")
    # Answer the FIRST nonce twice instead and it is the replay refusal.
    replayed = copy.deepcopy(fresh)
    body_of(replayed, "EnrollStatus", 1)["nonce_b"] = challenges[0]["nonce_b"]
    assert verdict(replayed) == "status_replayed"


def test_a_status_challenge_expires_at_the_instant_the_poll_is_processed():
    data = transcript("enrollment-status-challenge-expired-rejected")
    assert problems(data) == [] and data["reject_reason"] == "challenge_expired"
    challenge = body_of(data, "EnrollStatusChallenge")
    poll_at = entry_of(data, "EnrollStatus")["at"]
    # The challenge was ISSUED well inside its own window; the poll came later.
    assert challenge["broker_time"] < challenge["expires_at"] < poll_at
    # Answer it a second before the deadline and the same poll is answered.
    inside = copy.deepcopy(data)
    entry_of(inside, "EnrollStatus")["at"] = challenge["expires_at"]
    assert verdict(inside) is None
    # A poll refused this way reads the record and writes nothing, so the walk
    # ends where the record stood — even though `challenge_expired` is not in
    # the always-record-unchanged set (an enrollment proof that arrives late
    # fails the record).
    assert "challenge_expired" not in V.ENROLL_RECORD_UNCHANGED
    assert data["states"][-1] == "committed"
    assert any("refuses one action and writes nothing" in e
               for e in problems(dict(data, states=data["states"] + ["activated"])))
    assert transcript("enrollment-challenge-expired")["states"][-1] == "failed"


def test_the_status_challenge_is_a_bootstrap_carrying_challenge():
    # Its shape holds the bootstrap trio and the broker it speaks for, with the
    # members of a status challenge.
    assert V.ENROLL_MESSAGES["EnrollStatusChallenge"] == {
        "required": ("enrollment_id", "nonce_s", "nonce_b", "broker_id", "broker_time",
                     "broker_attestation", "attestation_status", "root_chain", "expires_at",
                     "broker_sig"),
        "optional": ()}
    assert "EnrollStatusChallenge" in V.ENROLL_BOOTSTRAP
    assert V.ENROLL_SIGNERS[("EnrollStatusChallenge", "broker_sig")] == "broker"
    assert V.ENROLL_ACTION_INSTANT["EnrollStatusChallenge"] == "broker_time"
    # Every status-only transcript in the corpus presents it, and its issuance is
    # the exchange's opening instant.
    for path in sorted((V.REPO_ROOT / "conformance" / "fixtures").glob("*.json")):
        fixture = json.loads(path.read_text(encoding="utf-8"))
        if fixture.get("shape") != V.ENROLLMENT_SHAPE:
            continue
        for entry in fixture["messages"]:
            if entry["name"] != "EnrollStatusChallenge":
                continue
            body = entry["body"]
            assert body.keys() == set(
                V.ENROLL_MESSAGES["EnrollStatusChallenge"]["required"]), fixture["id"]
            assert body["attestation_status"]["attestation_digest"] == V.attestation_digest(
                body["broker_attestation"]), fixture["id"]
        first = next((m["body"] for m in fixture["messages"]
                      if m["name"] in V.ENROLL_BOOTSTRAP), None)
        if first is not None:
            assert first["broker_time"] == fixture["broker_time"], fixture["id"]

    # Every client-side code of §17.2.1 is reachable ON the status challenge,
    # in a transcript that carries no other bootstrap message at all.
    data = transcript("enrollment-status-recovery-two-step-accepted")
    assert problems(data) == [] and verdict(data) is None
    skewed = copy.deepcopy(data)
    skewed["client_time"] = "2026-09-07T13:00:00.000Z"
    assert verdict(skewed) == "clock_skew"
    unanchored = copy.deepcopy(data)
    body_of(unanchored, "EnrollStatusChallenge")["broker_attestation"]["sig"]["key_id"] = \
        unanchored["keys"]["candidate"]["key_id"]
    assert verdict(unanchored) == "broker_unanchored"
    other_broker = copy.deepcopy(data)
    body_of(other_broker, "EnrollStatusChallenge")["broker_attestation"]["broker_id"] = \
        "01JADZBRKRBKM4P6R8S0V2W4XV"
    assert verdict(other_broker) == "broker_unanchored"
    stale = copy.deepcopy(data)
    body_of(stale, "EnrollStatusChallenge")["attestation_status"]["issued_at"] = \
        "2026-08-01T00:00:00.000Z"
    assert verdict(stale) == "attestation_stale"
    foreign = copy.deepcopy(data)
    body_of(foreign, "EnrollStatusChallenge")["attestation_status"]["broker_id"] = \
        "01JADZBRKRBKM4P6R8S0V2W4XV"
    assert verdict(foreign) == "attestation_stale"
    revoked = copy.deepcopy(data)
    body_of(revoked, "EnrollStatusChallenge")["attestation_status"]["revoked"] = True
    assert verdict(revoked) == "attestation_revoked"
    # The window is judged against the client's RECEIPT of this message.
    late = copy.deepcopy(data)
    body_of(late, "EnrollStatusChallenge")["broker_attestation"]["valid_until"] = \
        "2026-09-07T11:00:00.000Z"
    assert verdict(late) == "attestation_stale"
    # ...and off-host, the attested delegated key must be the TLS identity key.
    relay = dict(copy.deepcopy(data), channel="offhost", tls_key="not-the-attested-key")
    # Off-host the request needs its connection's OWN preflight first (else it
    # is session_mismatch before anything else); give it one presenting the
    # same attestation, so the TLS-key relation is what fails - on the
    # preflight answer, and it would again on the status challenge.
    presented = body_of(relay, "EnrollStatusChallenge")
    relay["messages"] = [
        {"name": "EnrollHello", "body": EV.enroll_hello(nonce_h=EV.nonce("h-relay"))},
        {"name": "EnrollHelloResult", "body": EV.enroll_hello_result(
            nonce_h=EV.nonce("h-relay"), att=presented["broker_attestation"],
            status=presented["attestation_status"], root_chain=presented["root_chain"],
            broker_time=presented["broker_time"])},
    ] + relay["messages"]
    assert V.enroll_unpreflighted_request(relay) is None
    assert verdict(relay) == "broker_unanchored"
    unpreflighted = dict(copy.deepcopy(data), channel="offhost", tls_key="not-the-attested-key")
    assert verdict(unpreflighted) == "session_mismatch"
    # The chain is verified from the genesis anchor here too: the status names
    # the root epoch the chain must end at, and a truncated one cannot pass it.
    rolled_back = copy.deepcopy(data)
    body_of(rolled_back, "EnrollStatusChallenge")["attestation_status"]["root_epoch"] = 2
    assert verdict(rolled_back) == "broker_unanchored"


def test_the_poll_order_puts_the_bootstrap_checks_before_the_polls_own():
    # A poll is judged in the order value domains -> clock_skew -> the client's
    # bootstrap checks -> the broker's authority at the challenge's instant ->
    # candidate signature -> session binding -> the nonce -> state. Each step is
    # shown by making the NEXT one fail as well and reading back the earlier code.
    data = transcript("enrollment-status-signed-by-other-key-rejected")
    assert verdict(data) == "proof_invalid"
    malformed = copy.deepcopy(data)
    body_of(malformed, "EnrollStatusChallenge")["nonce_b"] = "not-a-nonce"
    assert verdict(malformed) == "message_malformed"
    skewed = dict(copy.deepcopy(data), client_time="2026-09-07T13:00:00.000Z")
    assert verdict(skewed) == "clock_skew"
    stale = copy.deepcopy(data)
    body_of(stale, "EnrollStatusChallenge")["attestation_status"]["issued_at"] = \
        "2026-08-01T00:00:00.000Z"
    assert verdict(stale) == "attestation_stale"
    # The broker's own authority at the challenge's instant comes NEXT — before
    # the poll's signature, which in this fixture is already wrong.
    lapsed = copy.deepcopy(data)
    challenge = body_of(lapsed, "EnrollStatusChallenge")
    challenge["broker_attestation"]["valid_until"] = "2026-09-07T12:00:09.000Z"
    challenge["attestation_status"]["attestation_digest"] = \
        V.attestation_digest(challenge["broker_attestation"])
    challenge["broker_time"] = "2026-09-07T12:00:12.000Z"
    # The client's own window still holds at its receipt instant; only the
    # broker's authority at the issuance does not.
    assert V.parse_rfc3339(lapsed["client_time"])[0] \
        <= V.parse_rfc3339(challenge["broker_attestation"]["valid_until"])[0] \
        < V.parse_rfc3339(challenge["broker_time"])[0]
    assert verdict(lapsed) == "authority_invalid"


def test_the_brokers_authority_is_gated_at_the_status_challenges_instant():
    data = transcript("enrollment-status-challenge-after-attestation-expiry-rejected")
    assert problems(data) == [] and data["reject_reason"] == "authority_invalid"
    challenge = body_of(data, "EnrollStatusChallenge")
    window = challenge["broker_attestation"]

    def at(value):
        return V.parse_rfc3339(value)[0]

    # The client's own checks all PASS: the challenge is within skew and the
    # attestation's window still contains the client's receipt instant.
    assert at(window["not_before"]) <= at(data["client_time"]) <= at(window["valid_until"])
    assert abs(at(data["client_time"]) - at(challenge["broker_time"])) <= 300
    # What fails is the broker's authority at the challenge's OWN instant.
    assert at(challenge["broker_time"]) > at(window["valid_until"])
    scope = {}
    assert V.derive_enrollment_verdict(data, named_of(data), [], scope) == "authority_invalid"
    # The client reaches it from the wire, so the fixture is a client abort —
    # and the refusal writes nothing, so the record stays where it stood.
    assert scope["client_decided"] is True and data["client_abort"] is True
    assert data["states"][-1] == "committed"
    assert data["credentials_after"] == data["credentials_before"]
    # No nonce becomes redeemable: nothing answers the challenge.
    assert [m["name"] for m in data["messages"]] == ["EnrollStatusRequest",
                                                     "EnrollStatusChallenge"]
    # Move the issuance back inside the window and the same challenge stands.
    inside = copy.deepcopy(data)
    body_of(inside, "EnrollStatusChallenge")["broker_time"] = window["valid_until"]
    assert verdict(inside) is None
    # The sibling: the renewal PRESENTED in the status challenge itself.
    renewed = transcript("enrollment-status-challenge-under-renewed-attestation-accepted")
    assert problems(renewed) == [] and renewed["expected"] == "accept"
    fresh = body_of(renewed, "EnrollStatusChallenge")
    assert fresh["broker_attestation"]["broker_key"] == window["broker_key"]
    assert at(window["valid_until"]) < at(fresh["broker_attestation"]["not_before"])
    assert at(fresh["broker_attestation"]["not_before"]) <= at(fresh["broker_time"])
    assert "result" in body_of(renewed, "EnrollStatusResponse")


def test_a_status_response_is_judged_at_its_own_answer_instant():
    data = transcript("enrollment-status-response-after-attestation-expiry-rejected")
    assert problems(data) == [] and data["reject_reason"] == "authority_invalid"
    challenge = body_of(data, "EnrollStatusChallenge")
    response = body_of(data, "EnrollStatusResponse")
    window = challenge["broker_attestation"]

    def at(value):
        return V.parse_rfc3339(value)[0]

    # The challenge is issued INSIDE the window and the answer is not, and the
    # only attestation the client has seen is the one the challenge presented.
    assert V.enroll_presented_attestations(data) == [window]
    assert at(challenge["broker_time"]) <= at(window["valid_until"]) \
        < at(response["broker_time"])
    # The result it carries is pinned inside the window and does not rescue it:
    # the delivering action is gated in its own right.
    assert at(response["result"]["pinned_at"]) <= at(window["valid_until"])
    scope = {}
    assert V.derive_enrollment_verdict(data, named_of(data), [], scope) == "authority_invalid"
    assert scope["client_decided"] is True and data["client_abort"] is True
    # A client abort writes nothing, so a poll refused this way leaves the
    # record at the state it was in rather than at a terminal.
    assert data["states"][-1] == "committed"
    assert any("leaves the record at the state it was in" in e
               for e in problems(dict(data, states=data["states"] + ["activated"])))
    # Answer inside the window and the same exchange delivers the result.
    inside = copy.deepcopy(data)
    body_of(inside, "EnrollStatusResponse")["broker_time"] = window["valid_until"]
    assert verdict(inside) is None


def test_received_at_is_the_clients_clock_at_one_messages_receipt():
    assert "received_at" in V.ENROLL_ENTRY_KEYS
    assert "received_at" not in V.ENROLL_ENTRY_REQUIRED
    data = transcript("enrollment-status-recovery-two-step-accepted")
    # The default is the transcript's `client_time`, for every entry.
    default = V.parse_rfc3339(data["client_time"])[0]
    assert V.enroll_receipt_instants(data) == [default] * len(data["messages"])
    # An entry that states one overrides it, for that entry alone.
    stated = copy.deepcopy(data)
    entry_of(stated, "EnrollStatusChallenge")["received_at"] = "2026-09-07T12:00:20.000Z"
    receipts = V.enroll_receipt_instants(stated)
    names = [m["name"] for m in stated["messages"]]
    assert receipts[names.index("EnrollStatusChallenge")] \
        == V.parse_rfc3339("2026-09-07T12:00:20.000Z")[0]
    assert receipts[names.index("EnrollStatusRequest")] == default
    # It is what the skew and the client-side window and freshness checks of
    # THAT message are judged at.
    assert verdict(stated) is None
    far = copy.deepcopy(data)
    entry_of(far, "EnrollStatusChallenge")["received_at"] = "2026-09-07T13:00:00.000Z"
    assert verdict(far) == "clock_skew"
    # It describes the DELIVERY, so it never appears in a signed body, and only
    # a message the client RECEIVES has one.
    wrong_side = copy.deepcopy(data)
    entry_of(wrong_side, "EnrollStatus")["received_at"] = data["client_time"]
    assert any("only a message the CLIENT receives" in e for e in problems(wrong_side))
    malformed = copy.deepcopy(data)
    entry_of(malformed, "EnrollStatusChallenge")["received_at"] = "not-a-time"
    assert any("the CLIENT's clock when it" in e for e in problems(malformed))
    for path in sorted((V.REPO_ROOT / "conformance" / "fixtures").glob("*.json")):
        fixture = json.loads(path.read_text(encoding="utf-8"))
        if fixture.get("shape") != V.ENROLLMENT_SHAPE:
            continue
        for entry in fixture["messages"]:
            assert "received_at" not in entry["body"], fixture["id"]
            if "received_at" in entry:
                assert entry["name"] in V.ENROLL_BROKER_TO_CLIENT, fixture["id"]
    # The corpus uses it where two bootstrap messages are genuinely received at
    # different clocks: the renewal recovered after the original window closed.
    renewed = transcript("enrollment-pending-commit-under-renewed-attestation-accepted")
    late = entry_of(renewed, "EnrollStatusChallenge")["received_at"]
    opened = body_of(renewed, "EnrollStatusChallenge")["broker_attestation"]["not_before"]
    assert V.parse_rfc3339(opened)[0] <= V.parse_rfc3339(late)[0]
    assert V.parse_rfc3339(renewed["client_time"])[0] < V.parse_rfc3339(opened)[0]
    dropped = copy.deepcopy(renewed)
    entry_of(dropped, "EnrollStatusChallenge").pop("received_at")
    assert verdict(dropped) == "attestation_stale"


# --- Action-local broker instants ---------------------------------------------

def test_every_broker_signed_message_states_its_own_action_instant():
    assert V.ENROLL_ACTION_INSTANT == {
        "EnrollHelloResult": "broker_time", "EnrollChallenge": "broker_time",
        "CredentialChallenge": "broker_time", "EnrollStatusChallenge": "broker_time",
        "EnrollPending": "broker_time", "EnrollResult": "pinned_at",
        "CredentialResult": "issued_at", "EnrollStatusResponse": "broker_time"}
    # The two new members are REQUIRED, not optional.
    assert "broker_time" in V.ENROLL_MESSAGES["EnrollPending"]["required"]
    assert "issued_at" in V.ENROLL_MESSAGES["CredentialResult"]["required"]
    pending = transcript("enrollment-pending-approval-then-committed")
    assert problems(pending) == []
    # The pending answer is the PROOF-PROCESSING instant, the result the commit.
    assert body_of(pending, "EnrollPending")["broker_time"] \
        < body_of(pending, "EnrollStatusResponse", 3)["result"]["pinned_at"]
    reissue = transcript("credential-reissue-revokes-previous")
    assert problems(reissue) == []
    assert V.is_enroll_time(body_of(reissue, "CredentialResult")["issued_at"])
    # A message that states its own instant may not also carry `at`.
    doubled = copy.deepcopy(pending)
    entry_of(doubled, "EnrollPending")["at"] = pending["broker_time"]
    assert any("STATES its own instant" in e for e in problems(doubled))


def test_the_entry_instant_defaults_are_the_normative_ones():
    def instants(data):
        return V.enroll_action_instants(data)

    data = transcript("enrollment-token-happy-path")
    at = instants(data)
    names = [m["name"] for m in data["messages"]]
    # A client -> broker message with no `at` takes the NEXT broker-signed
    # message's instant: the request the challenge's, the proof the commit's.
    assert at[names.index("EnrollRequest")] == at[names.index("EnrollChallenge")]
    assert at[names.index("EnrollProof")] == at[names.index("EnrollResult")]
    # An explicit `at` wins over that default.
    forced = copy.deepcopy(data)
    entry_of(forced, "EnrollProof")["at"] = "2026-09-07T12:04:00.000Z"
    assert instants(forced)[names.index("EnrollProof")] \
        == V.parse_rfc3339("2026-09-07T12:04:00.000Z")[0]
    # With no broker-signed message following, the fallback is the transcript's
    # broker_time — which is why a refused action must state `at` itself.
    trailing = copy.deepcopy(data)
    trailing["messages"] = [m for m in trailing["messages"] if m["name"] != "EnrollResult"]
    assert instants(trailing)[-1] == V.parse_rfc3339(data["broker_time"])[0]
    # `broker_time` is the ISSUANCE instant, and instants never go backwards.
    assert data["broker_time"] == body_of(data, "EnrollChallenge")["broker_time"]
    backwards = copy.deepcopy(transcript("enrollment-pending-approval-then-committed"))
    body_of(backwards, "EnrollPending")["broker_time"] = "2026-09-07T12:00:04.000Z"
    assert any("non-decreasing in message order" in e for e in problems(backwards))
    for path in sorted((V.REPO_ROOT / "conformance" / "fixtures").glob("*.json")):
        fixture = json.loads(path.read_text(encoding="utf-8"))
        if fixture.get("shape") != V.ENROLLMENT_SHAPE:
            continue
        ordered = [i for i in instants(fixture) if i is not None]
        assert ordered == sorted(ordered), fixture["id"]


def test_a_challenge_expires_at_the_instant_the_proof_is_processed():
    late = transcript("enrollment-proof-processed-after-challenge-expiry-rejected")
    assert problems(late) == [] and late["reject_reason"] == "challenge_expired"
    challenge = body_of(late, "EnrollChallenge")
    # The challenge was ISSUED inside its own window — the expiry moved to the
    # instant of the action that consumes it.
    assert challenge["broker_time"] < challenge["expires_at"] \
        < entry_of(late, "EnrollProof")["at"]
    assert late["broker_time"] == challenge["broker_time"]
    inside = copy.deepcopy(late)
    entry_of(inside, "EnrollProof")["at"] = challenge["expires_at"]
    assert verdict(inside) is None
    # The token's expiry is judged at the same instant.
    token = body_of(late, "EnrollToken")
    shortened = copy.deepcopy(inside)
    for holder in (body_of(shortened, "EnrollToken"),
                   body_of(shortened, "EnrollRequest")["token"],
                   body_of(shortened, "EnrollProof")["token"]):
        holder["expires_at"] = "2026-09-07T12:00:04.000Z"
    assert token["expires_at"] > challenge["expires_at"]
    assert verdict(shortened) == "token_expired"


def test_the_brokers_authority_is_judged_at_the_commits_own_instant():
    bad = transcript("enrollment-pending-commit-after-attestation-expiry-rejected")
    good = transcript("enrollment-pending-commit-before-attestation-expiry-accepted")
    assert problems(bad) == [] and problems(good) == []
    assert bad["reject_reason"] == "authority_invalid" and good["expected"] == "accept"
    window = body_of(bad, "EnrollChallenge")["broker_attestation"]

    def at(value):
        return V.parse_rfc3339(value)[0]

    # The pair differs in the COMMIT instant alone; the challenge is issued
    # inside the window in both, and the client's own check passes in both.
    assert window == body_of(good, "EnrollChallenge")["broker_attestation"]
    for data in (bad, good):
        assert at(window["not_before"]) <= at(data["client_time"]) <= at(window["valid_until"])
        assert at(window["not_before"]) <= at(data["broker_time"]) <= at(window["valid_until"])
        decision = body_of(data, "enrollment.decision")
        assert decision["sig"]["key_id"] == data["keys"]["broker"]["key_id"]
    commit_bad = entry_of(bad, "enrollment.decision")["at"]
    commit_good = body_of(good, "EnrollResult")["pinned_at"]
    assert at(commit_bad) > at(window["valid_until"]) >= at(commit_good)
    # The refusal writes nothing: the record stays pending for a valid decision.
    assert bad["states"][-1] == "pending" and good["states"][-1] == "committed"
    # A DIRECT enrollment processes the proof and commits in one action, so the
    # proof entry's own instant is the commit instant.
    direct = transcript("enrollment-direct-commit-after-attestation-expiry-rejected")
    assert problems(direct) == [] and direct["reject_reason"] == "authority_invalid"
    names = [m["name"] for m in direct["messages"]]
    assert "EnrollPending" not in names and "enrollment.decision" not in names
    assert "EnrollResult" not in names and direct["credentials_after"] == []
    direct_window = body_of(direct, "EnrollChallenge")["broker_attestation"]
    assert at(direct["broker_time"]) <= at(direct_window["valid_until"]) \
        < at(entry_of(direct, "EnrollProof")["at"])
    inside = copy.deepcopy(direct)
    entry_of(inside, "EnrollProof")["at"] = direct_window["valid_until"]
    assert verdict(inside) is None
    # And it is judged BEFORE the token, so one normative code comes back.
    spent = {token_id: 1 for token_id in direct["token_uses_before"]}
    assert verdict(dict(direct, token_uses_before=spent)) == "authority_invalid"
    assert verdict(dict(inside, token_uses_before=spent)) == "token_consumed"


def test_every_broker_side_action_is_gated_at_its_own_instant():
    # Retaining a proof pending and answering a poll are broker-side actions
    # like issuing and committing, so each is judged at ITS instant.
    good = transcript("enrollment-pending-commit-before-attestation-expiry-accepted")
    assert verdict(good) is None
    window = body_of(good, "EnrollChallenge")["broker_attestation"]
    late_pending = copy.deepcopy(good)
    body_of(late_pending, "EnrollPending")["broker_time"] = "2026-09-07T12:00:10.000Z"
    assert window["valid_until"] < "2026-09-07T12:00:10.000Z"
    assert verdict(late_pending) == "authority_invalid"
    polled = transcript("enrollment-pending-approval-then-committed")
    assert verdict(polled) is None
    late_answer = copy.deepcopy(polled)
    body_of(late_answer, "EnrollStatusResponse", 4)["broker_time"] = \
        "2027-01-01T00:00:00.000Z"
    assert body_of(polled, "EnrollChallenge")["broker_attestation"]["valid_until"] \
        < "2027-01-01T00:00:00.000Z"
    assert verdict(late_answer) == "authority_invalid"


def test_a_renewed_attestation_carries_the_commit_across_the_boundary():
    renewed = transcript("enrollment-pending-commit-under-renewed-attestation-accepted")
    assert problems(renewed) == [] and renewed["expected"] == "accept"
    # The renewal is ON THE WIRE: the original challenge presents A, and the
    # status challenge of the exchange that recovers the result presents A'.
    first = body_of(renewed, "EnrollChallenge")["broker_attestation"]
    second = body_of(renewed, "EnrollStatusChallenge")["broker_attestation"]
    commit = body_of(renewed, "EnrollStatusResponse")["result"]["pinned_at"]
    assert V.enroll_presented_attestations(renewed) == [first, second]
    # A RENEWAL: the same delegated key over a later window.
    assert second["broker_key"] == first["broker_key"]
    assert first["valid_until"] < second["not_before"] <= commit <= second["valid_until"]
    # The commit instant is the one the RECOVERED result states, so the gate
    # weighs the commit itself and not the delivery that reports it.
    assert V.enroll_commit_instant(renewed) == (V.parse_rfc3339(commit)[0], True)
    # Presenting A' is what makes it accept: replay the same exchange with only
    # A on the wire — the status exchange pulled back inside A's window so the
    # client still accepts the challenge — and the identical commit is refused.
    lone = copy.deepcopy(renewed)
    for entry in lone["messages"]:
        if entry["name"] == "EnrollStatusChallenge":
            entry["body"]["broker_attestation"] = copy.deepcopy(first)
            entry["body"]["attestation_status"] = copy.deepcopy(
                body_of(renewed, "EnrollChallenge")["attestation_status"])
            entry["body"]["broker_time"] = "2026-09-07T12:00:08.000Z"
            entry.pop("received_at", None)
        if entry["name"] == "EnrollStatusResponse":
            entry["body"]["broker_time"] = "2026-09-07T12:00:08.500Z"
    assert verdict(lone) == "authority_invalid"
    # There is NO transcript-level history to fall back on: the field is not
    # part of the shape, and the oracle never reads one.
    stray = dict(renewed, attestations=[first, second])
    assert "attestations" not in V.ENROLL_FIXTURE_KEYS
    assert any("transcript keys" in e for e in problems(stray))
    assert verdict(stray) is None and verdict(dict(lone, attestations=[first, second])) \
        == "authority_invalid"
    # The selection is `effective_attestation` at that instant, over the
    # PRESENTED set alone — so a renewal under ANOTHER key would be selected too.
    rekeyed = copy.deepcopy(second)
    rekeyed["broker_key"] = dict(rekeyed["broker_key"], key_id="another-key")
    assert V.effective_attestation([first, rekeyed], first["broker_id"],
                                   V.parse_rfc3339(commit)[0])[0] == rekeyed
    # ...and a re-keyed renewal never survives the client's checks to be
    # selected. Two independent checks refuse it, in the normative order: the
    # challenge presenting it is no longer signed by the key it presents
    # (broker_unanchored), and presenting it changed the artifact, so the status
    # that named the renewal names another one and counts as absent.
    presented_rekey = copy.deepcopy(renewed)
    body_of(presented_rekey, "EnrollStatusChallenge")["broker_attestation"]["broker_key"] = \
        dict(second["broker_key"], key_id="another-key")
    assert verdict(presented_rekey) == "broker_unanchored"
    body_of(presented_rekey, "EnrollStatusChallenge")["broker_sig"]["key_id"] = "another-key"
    assert verdict(presented_rekey) == "attestation_stale"
    # A broker_sig by a key no presented attestation names is `broker_unanchored`
    # — the carried result included.
    swapped = copy.deepcopy(renewed)
    body_of(swapped, "EnrollStatusResponse")["result"]["broker_sig"]["key_id"] = \
        swapped["keys"]["candidate"]["key_id"]
    assert verdict(swapped) == "broker_unanchored"


def test_every_transcripts_broker_instants_are_covered_by_a_presented_attestation():
    """The corpus audit: in every transcript the exchange does NOT refuse for
    authority, each broker action's instant lies inside a presented attestation
    effective there; every transcript's entry instants are non-decreasing; and
    every bootstrap-carrying message is within `max_clock_skew` of the client's
    clock at its receipt — unless the fixture's declared code IS the one that
    check produces."""
    gated, seen_skew = set(), 0
    for path in sorted((V.REPO_ROOT / "conformance" / "fixtures").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("shape") != V.ENROLLMENT_SHAPE:
            continue
        fid, reason = data["id"], data.get("reject_reason")
        instants = [i for i in V.enroll_action_instants(data) if i is not None]
        assert instants == sorted(instants), fid
        presented = V.enroll_presented_attestations(data)
        broker_id = presented[0]["broker_id"] if presented else None
        receipts = V.enroll_receipt_instants(data)
        skew = data.get("max_clock_skew", 300)
        for index, entry in enumerate(data["messages"]):
            if entry["name"] not in V.ENROLL_BOOTSTRAP:
                continue
            gap = abs(receipts[index] - V.parse_rfc3339(entry["body"]["broker_time"])[0])
            if gap > skew:
                assert reason == "clock_skew", fid
                seen_skew += 1
        _proof_at, _commit_at, derived = V.enroll_commit_scope(data)
        for action, at, _on_wire in V.enroll_broker_actions(data, derived):
            problem = V.broker_authority_problem(presented, broker_id, at)
            if problem is not None:
                assert reason == "authority_invalid", f"{fid}: {action} at {at}"
                gated.add(fid)
    # The audit is not vacuous: some transcripts DO trip each check, and the
    # authority ones are exactly the ones the enrollment channel samples.
    assert seen_skew >= 1
    assert sorted(
        json.loads(path.read_text(encoding="utf-8"))["id"]
        for path in (V.REPO_ROOT / "conformance" / "fixtures").glob("*.json")
        if json.loads(path.read_text(encoding="utf-8")).get("shape") == V.ENROLLMENT_SHAPE
        and json.loads(path.read_text(encoding="utf-8")).get("reject_reason")
        == "authority_invalid") == [
        "enrollment-authority-expired-and-challenge-expired-rejected",
        "enrollment-authority-expired-and-foreign-session-rejected",
        "enrollment-authority-expired-and-replayed-proof-rejected",
        "enrollment-authority-expired-and-signature-invalid-rejected",
        "enrollment-decision-by-non-authority-rejected",
        "enrollment-direct-commit-after-attestation-expiry-rejected",
        "enrollment-mid-exchange-rekey-decision-by-superseded-key-rejected",
        "enrollment-pending-commit-after-attestation-expiry-rejected",
        "enrollment-status-challenge-after-attestation-expiry-rejected",
        "enrollment-status-response-after-attestation-expiry-rejected"]
    # Eight of the ten trip the attestation gate (the four record-deadline pairs among them: a
    # proof that is ALSO badly signed, on another connection, past its nonce
    # window, or a replay, refused at the broker's own authority first); the other
    # two are DECISION signers with no authority at that instant — a principal that
    # never held any, and a delegated broker key a later attestation superseded —
    # both refused at the signer check, with every action's own attestation intact.
    assert len(gated) == 8 and not gated & {
        "enrollment-decision-by-non-authority-rejected",
        "enrollment-mid-exchange-rekey-decision-by-superseded-key-rejected"}


def test_the_authority_history_is_exactly_what_the_broker_presented():
    # Off-host, the preflight and the challenge carry the SAME artifact: they
    # present ONE attestation, never two with an equal `not_before` — which
    # `effective_attestation` would call ambiguous and refuse.
    offhost = transcript("enrollment-offhost-preflight-happy-path")
    assert problems(offhost) == [] and verdict(offhost) is None
    hello = body_of(offhost, "EnrollHelloResult")["broker_attestation"]
    assert body_of(offhost, "EnrollChallenge")["broker_attestation"] == hello
    assert V.enroll_presented_attestations(offhost) == [hello]
    assert V.ENROLL_BOOTSTRAP == ("EnrollHelloResult", "EnrollChallenge",
                                  "CredentialChallenge", "EnrollStatusChallenge")
    # A transcript that presents nothing states no authority to judge.
    assert V.enroll_presented_attestations(
        transcript("enrollment-hello-nonce-h-invalid-alphabet-rejected")) == []
    # `enrollment-pending-commit-after-attestation-expiry-rejected` refuses on
    # the wire alone: it declares no history, and there is no field to declare.
    bad = transcript("enrollment-pending-commit-after-attestation-expiry-rejected")
    assert "attestations" not in bad
    assert V.enroll_presented_attestations(bad) == [
        body_of(bad, "EnrollChallenge")["broker_attestation"]]
    assert problems(bad) == [] and verdict(bad) == "authority_invalid"


# --- The fresh status names the effective attestation -------------------------

def test_the_status_names_the_attestation_it_speaks_about():
    happy = transcript()
    challenge = body_of(happy, "EnrollChallenge")
    artifact = challenge["broker_attestation"]
    status = challenge["attestation_status"]
    # The digest is over the artifact's SIGNED members — the same preimage its
    # own signature covers — as unpadded base64url.
    assert status["attestation_digest"] == V.attestation_digest(artifact)
    assert V.is_canonical_b64url(status["attestation_digest"])
    assert V.attestation_digest(artifact) != V.attestation_digest(
        {**artifact, "not_before": "2026-01-01T00:00:00.000Z"})
    # Every status in the corpus names its own attestation.
    for path in sorted((V.REPO_ROOT / "conformance" / "fixtures").glob("*.json")):
        fixture = json.loads(path.read_text(encoding="utf-8"))
        if fixture.get("shape") != V.ENROLLMENT_SHAPE:
            continue
        for entry in fixture["messages"]:
            body = entry["body"]
            if "attestation_status" in body and "attestation_digest" not in body:
                assert "attestation_digest" in body["attestation_status"], fixture["id"]
    # The member is required in BOTH forms, the revocation included.
    revoked = transcript("enrollment-attestation-revoked")
    assert "attestation_digest" in body_of(revoked, "EnrollChallenge")["attestation_status"]
    missing = copy.deepcopy(happy)
    del body_of(missing, "EnrollChallenge")["attestation_status"]["attestation_digest"]
    assert any("an attestation status is exactly" in e for e in problems(missing))


def test_a_poll_is_a_proof_of_key_possession():
    data = transcript("enrollment-status-signed-by-other-key-rejected")
    assert problems(data) == [] and data["reject_reason"] == "proof_invalid"
    # No new code: the poll is judged by the SAME typed failure as a proof.
    poll = body_of(data, "EnrollStatus")
    assert poll["sig"]["key_id"] == data["keys"]["impostor"]["key_id"]
    assert poll["sig"]["key_id"] != data["pin_before"]["key"]["key_id"]
    assert V.ENROLL_SIGNERS[("EnrollStatus", "sig")] == "candidate"
    # Everything else about the poll is right: same connection, right nonces,
    # inside the window. Sign it with the pin and the same transcript is answered.
    challenge = body_of(data, "EnrollStatusChallenge")
    assert poll["nonce_b"] == challenge["nonce_b"] and poll["nonce_s"] == challenge["nonce_s"]
    assert entry_of(data, "EnrollStatus").get("conn") == entry_of(
        data, "EnrollStatusChallenge").get("conn")
    assert entry_of(data, "EnrollStatus")["at"] < challenge["expires_at"]
    # It is broker-side and only READS the record, so nothing moves.
    assert "client_abort" not in data
    assert data["states"][-1] == "committed"
    assert data["credentials_after"] == data["credentials_before"]
    assert any("refuses one action and writes nothing" in e
               for e in problems(dict(data, states=data["states"] + ["activated"])))
    # The signature step comes BEFORE session binding and before the nonce.
    wrong_conn = copy.deepcopy(transcript("enrollment-status-preplay-on-other-connection-rejected"))
    assert verdict(wrong_conn) == "session_mismatch"
    body_of(wrong_conn, "EnrollStatus")["sig"]["key_id"] = \
        wrong_conn["keys"]["broker"]["key_id"]
    assert verdict(wrong_conn) == "proof_invalid"
    expired = copy.deepcopy(data)
    body_of(expired, "EnrollStatusChallenge")["expires_at"] = "2026-09-07T11:00:00.000Z"
    assert verdict(expired) == "proof_invalid"


def test_a_status_about_another_attestation_counts_as_absent():
    superseded = transcript("enrollment-superseded-attestation-with-fresh-status-rejected")
    assert problems(superseded) == []
    assert superseded["reject_reason"] == "attestation_stale"
    assert superseded["client_abort"] is True
    challenge = body_of(superseded, "EnrollChallenge")
    older = challenge["broker_attestation"]
    status = challenge["attestation_status"]
    # A is presented and still inside its own window, and the status names B —
    # an artifact the broker never put on the wire, so the client has nothing to
    # weigh it against and only the digest tells it so.
    assert V.enroll_presented_attestations(superseded) == [older]
    assert V.parse_rfc3339(older["not_before"])[0] \
        <= V.parse_rfc3339(superseded["client_time"])[0] \
        <= V.parse_rfc3339(older["valid_until"])[0]
    assert status["attestation_digest"] != V.attestation_digest(older)
    assert status["revoked"] is False
    # Freshness alone would pass: it is the digest that refuses it.
    assert V.parse_rfc3339(status["issued_at"])[0] \
        <= V.parse_rfc3339(superseded["client_time"])[0]
    named = named_of(superseded)
    repaired = copy.deepcopy(superseded)
    body_of(repaired, "EnrollChallenge")["attestation_status"]["attestation_digest"] = \
        V.attestation_digest(older)
    assert V.derive_enrollment_verdict(repaired, named_of(repaired), []) is None
    assert V.derive_enrollment_verdict(superseded, named, []) == "attestation_stale"


def test_the_digest_is_relational_and_precedes_reading_the_status():
    revoking = transcript("enrollment-revoked-status-for-another-attestation-rejected")
    assert problems(revoking) == []
    status = body_of(revoking, "EnrollChallenge")["attestation_status"]
    presented = body_of(revoking, "EnrollChallenge")["broker_attestation"]
    # It DOES say revoked, about an attestation that is not the one presented.
    assert status["revoked"] is True
    assert status["attestation_digest"] != V.attestation_digest(presented)
    # A revocation of B is not a revocation of A: it counts as ABSENT.
    assert revoking["reject_reason"] == "attestation_stale"
    assert revoking["client_abort"] is True
    # Point the same revoking status at the presented artifact and it bites.
    real = copy.deepcopy(revoking)
    body_of(real, "EnrollChallenge")["attestation_status"]["attestation_digest"] = \
        V.attestation_digest(presented)
    assert verdict(real) == "attestation_revoked"
    # ...which is exactly the sibling fixture, where the digest always matched.
    matching = transcript("enrollment-attestation-revoked")
    assert matching["reject_reason"] == "attestation_revoked"
    assert body_of(matching, "EnrollChallenge")["attestation_status"]["attestation_digest"] \
        == V.attestation_digest(body_of(matching, "EnrollChallenge")["broker_attestation"])
    # The digest sits with the other relational check, before freshness reads it.
    stale = copy.deepcopy(transcript("enrollment-status-digest-mismatch-rejected"))
    body_of(stale, "EnrollChallenge")["attestation_status"]["broker_id"] = \
        "01JADZBRKRBKM4P6R8S0V2W4XV"
    assert verdict(stale) == "attestation_stale"


def test_the_digest_preimage_is_the_artifact_minus_its_signature():
    mismatch = transcript("enrollment-status-digest-mismatch-rejected")
    assert problems(mismatch) == []
    assert mismatch["reject_reason"] == "attestation_stale"
    assert mismatch["client_abort"] is True
    challenge = body_of(mismatch, "EnrollChallenge")
    artifact = challenge["broker_attestation"]
    claimed = challenge["attestation_status"]["attestation_digest"]
    # The digest is of the RIGHT artifact hashed the WRONG way: with `sig` in.
    assert claimed != V.attestation_digest(artifact)
    assert claimed == base64.urlsafe_b64encode(
        hashlib.sha256(V.jcs(artifact)).digest()).rstrip(b"=").decode("ascii")
    # It is refused as absent, not as an unanchored broker: the attestation
    # itself chains to the anchor perfectly well.
    assert V.derive_enrollment_verdict(mismatch, named_of(mismatch), []) == "attestation_stale"
    repaired = copy.deepcopy(mismatch)
    body_of(repaired, "EnrollChallenge")["attestation_status"]["attestation_digest"] = \
        V.attestation_digest(artifact)
    assert V.derive_enrollment_verdict(repaired, named_of(repaired), []) is None


# --- One key per action, and a pair that only advances ------------------------

def test_a_bootstrap_message_is_signed_by_the_key_it_presents():
    """A bootstrap-carrying message carries the key that authenticates it,
    so its `broker_sig` is verified against ITS OWN presented `broker_key` and
    against nothing else."""
    data = transcript("enrollment-mid-exchange-rekey-accepted")
    assert problems(data) == [] and verdict(data) is None
    first, second = (body_of(data, "EnrollStatusChallenge", index) for index in (0, 1))
    att_a, att_b = first["broker_attestation"], second["broker_attestation"]
    # A real REKEY: two attestations of one broker, the later one naming ANOTHER
    # delegated key — not the renewal, which re-attests the same key.
    assert V.enroll_presented_attestations(data) == [att_a, att_b]
    assert att_a["broker_id"] == att_b["broker_id"]
    assert att_a["broker_key"]["key_id"] == data["keys"]["broker"]["key_id"]
    assert att_b["broker_key"]["key_id"] == data["keys"]["broker_next"]["key_id"]
    assert att_a["not_before"] < att_b["not_before"] <= second["broker_time"]
    # Each challenge is signed by the key it presents.
    assert first["broker_sig"]["key_id"] == att_a["broker_key"]["key_id"]
    assert second["broker_sig"]["key_id"] == att_b["broker_key"]["key_id"]
    # The adversarial transcript: the second challenge presents B and is signed
    # by A — a key that is IN the set of attested keys and is not the one this
    # message presents. The union of the keys seen in an exchange authenticates
    # nothing, so it is refused client-side, before the broker's own authority.
    stale_challenge = copy.deepcopy(data)
    body_of(stale_challenge, "EnrollStatusChallenge", 1)["broker_sig"]["key_id"] = \
        data["keys"]["broker"]["key_id"]
    assert verdict(stale_challenge) == "broker_unanchored"
    assert "broker_unanchored" in V.ENROLL_CLIENT_REASONS
    # ...and the mirror image: the FIRST challenge, which presents A, signed by
    # B — the key that is effective later. Neither direction passes.
    early_rekey = copy.deepcopy(data)
    body_of(early_rekey, "EnrollStatusChallenge", 0)["broker_sig"]["key_id"] = \
        data["keys"]["broker_next"]["key_id"]
    assert verdict(early_rekey) == "broker_unanchored"


def test_a_broker_signature_binds_to_the_key_effective_at_its_own_action():
    """Every other broker-signed message verifies against the `broker_key`
    of the attestation effective at ITS instant, so a superseded key signs
    nothing the client accepts."""
    bad = transcript("enrollment-mid-exchange-rekey-superseded-signatures-rejected")
    good = transcript("enrollment-mid-exchange-rekey-accepted")
    assert problems(bad) == [] and problems(good) == []
    assert bad["reject_reason"] == "broker_unanchored" and bad["client_abort"] is True
    assert verdict(good) is None
    # The two transcripts differ in exactly ONE member: who signed the second
    # poll's answer. Everything else — both attestations, both statuses, both
    # chains, every nonce and every instant — is identical.
    answer_bad = body_of(bad, "EnrollStatusResponse", 1)
    answer_good = body_of(good, "EnrollStatusResponse", 1)
    assert {k: v for k, v in answer_bad.items() if k != "broker_sig"} \
        == {k: v for k, v in answer_good.items() if k != "broker_sig"}
    assert answer_bad["broker_sig"]["key_id"] == bad["keys"]["broker"]["key_id"]
    assert answer_good["broker_sig"]["key_id"] == good["keys"]["broker_next"]["key_id"]
    # B is the effective attestation at the answer's own instant, and A — the key
    # that signed it — is superseded there even though its own window still holds.
    presented = V.enroll_presented_attestations(bad)
    at = V.parse_rfc3339(answer_bad["broker_time"])[0]
    current, _why = V.effective_attestation(presented, presented[0]["broker_id"], at)
    assert current == body_of(bad, "EnrollStatusChallenge", 1)["broker_attestation"]
    assert at <= V.parse_rfc3339(presented[0]["valid_until"])[0]
    # Re-pointing that one signature at the effective key is the accepted sibling.
    repaired = copy.deepcopy(bad)
    body_of(repaired, "EnrollStatusResponse", 1)["broker_sig"]["key_id"] = \
        bad["keys"]["broker_next"]["key_id"]
    assert verdict(repaired) is None
    # The binding is per ACTION, not per message order: the RESULT the answer
    # carries is pinned back inside A's reign, so it is signed by A quite
    # correctly — and signing it with the currently effective key is the refusal.
    carried = answer_good["result"]
    assert carried["broker_sig"]["key_id"] == good["keys"]["broker"]["key_id"]
    assert V.parse_rfc3339(carried["pinned_at"])[0] \
        < V.parse_rfc3339(presented[1]["not_before"])[0]
    resigned_result = copy.deepcopy(good)
    body_of(resigned_result, "EnrollStatusResponse", 1)["result"]["broker_sig"]["key_id"] = \
        good["keys"]["broker_next"]["key_id"]
    assert verdict(resigned_result) == "broker_unanchored"
    # A key NO presented attestation names is refused by the same rule: no
    # separate check against the union of attested keys is necessary.
    stranger = copy.deepcopy(good)
    body_of(stranger, "EnrollStatusResponse", 1)["broker_sig"]["key_id"] = \
        good["keys"]["candidate"]["key_id"]
    assert verdict(stranger) == "broker_unanchored"


def test_a_superseded_delegated_key_decides_nothing():
    """An `enrollment.decision` by a delegated key is signed by the
    `broker_key` effective at the COMMIT's instant."""
    data = transcript("enrollment-mid-exchange-rekey-decision-by-superseded-key-rejected")
    assert problems(data) == [] and data["reject_reason"] == "authority_invalid"
    # Every broker-signed message of this exchange IS bound correctly: what fails
    # is the decision alone, so the code is the decision's own.
    assert "client_abort" not in data          # broker-side: the delivery states the instant
    assert data["states"][-1] == "pending"     # a Phase A refusal writes nothing
    decision = body_of(data, "enrollment.decision")
    commit_at = V.parse_rfc3339(entry_of(data, "enrollment.decision")["at"])[0]
    presented = V.enroll_presented_attestations(data)
    current, _why = V.effective_attestation(presented, presented[0]["broker_id"], commit_at)
    assert decision["sig"]["key_id"] == data["keys"]["broker"]["key_id"]
    assert current["broker_key"]["key_id"] == data["keys"]["broker_next"]["key_id"]
    # A is still attested and still unexpired at the commit — it is SUPERSEDED,
    # and that alone is what takes its authority away.
    superseded = presented[0]
    assert V.parse_rfc3339(superseded["not_before"])[0] <= commit_at \
        <= V.parse_rfc3339(superseded["valid_until"])[0]
    assert V.broker_authority_problem(presented, presented[0]["broker_id"], commit_at) is None
    # Signed by the effective delegated key, the identical decision commits.
    by_effective = copy.deepcopy(data)
    body_of(by_effective, "enrollment.decision")["sig"]["key_id"] = \
        data["keys"]["broker_next"]["key_id"]
    assert verdict(by_effective) is None
    # ...and so does the same decision applied BEFORE B activates, where A is the
    # effective attestation: the key is not banned, its supersession is dated.
    earlier = copy.deepcopy(data)
    entry_of(earlier, "enrollment.decision")["at"] = "2026-09-07T12:00:11.000Z"
    assert V.parse_rfc3339("2026-09-07T12:00:11.000Z")[0] \
        < V.parse_rfc3339(presented[1]["not_before"])[0]
    assert verdict(earlier) is None
    # The domain root's own route is untouched by any of this.
    by_root = copy.deepcopy(data)
    body_of(by_root, "enrollment.decision")["sig"]["key_id"] = \
        data["keys"]["authority"]["key_id"]
    assert verdict(by_root) is None


def test_every_transcripts_broker_signatures_are_bound_to_one_key():
    """The corpus audit of the key binding: in every transcript each bootstrap-carrying
    message is signed by the `broker_key` it presents, and every other
    broker-signed object by the one effective at its own instant — unless the
    fixture's declared code is exactly what that binding produces."""
    seen = 0
    for path in sorted((V.REPO_ROOT / "conformance" / "fixtures").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("shape") != V.ENROLLMENT_SHAPE:
            continue
        fid, reason = data["id"], data.get("reject_reason")
        presented = V.enroll_presented_attestations(data)
        broker_id = presented[0]["broker_id"] if presented else None
        for name, signed, at, bootstrap in V.enroll_broker_signed(data):
            if bootstrap:
                att = signed.get("broker_attestation") or {}
                if att.get("revoked") is True:
                    continue           # the revocation form attests no key
                expected = (att.get("broker_key") or {}).get("key_id")
            else:
                current, _why = V.effective_attestation(presented, broker_id, at)
                if current is None:
                    continue           # no key to bind to; the authority gate answers
                expected = (current.get("broker_key") or {}).get("key_id")
            if signed["broker_sig"]["key_id"] != expected:
                assert reason == "broker_unanchored", f"{fid}: {name} at {at}"
                seen += 1
    assert seen == 1                   # the mid-exchange rekey transcript, and only it


def test_the_held_root_pair_advances_within_an_exchange():
    """Each bootstrap-carrying message that passes its checks moves the
    client's `(root, root_epoch)` pair to that chain's end, and the next one is
    resolved against the moved pair."""
    data = transcript("enrollment-multi-bootstrap-root-rollback-rejected")
    assert problems(data) == []
    assert data["reject_reason"] == "broker_unanchored" and data["client_abort"] is True
    # The client OPENS at the genesis anchor: the rollback is refused by a pair
    # it upgraded to inside this exchange, not by one it was configured with.
    assert "client_anchor_epoch" not in data and "client_current_root" not in data
    forward, back = (body_of(data, "EnrollStatusChallenge", index) for index in (0, 1))
    anchor = data["keys"]["authority"]
    at = V.parse_rfc3339(data["client_time"])[0]
    accepted, root, epoch, problem = V.resolve_root_chain(forward, anchor, 1, None, at, [])
    assert problem is None and epoch == 3 and root == data["keys"]["next_root"]
    # The second chain is a perfectly good chain — verified from the genesis
    # anchor it ends at epoch 2, with a real epoch-2 status — and it is a
    # ROLLBACK only against the pair the first one left behind.
    assert [link["key_epoch"] for link in back["root_chain"]] == [2]
    assert back["attestation_status"]["root_epoch"] == 2
    _a, _r, _e, alone = V.resolve_root_chain(back, anchor, 1, None, at, [])
    assert alone is None
    _a, _r, _e, rolled = V.resolve_root_chain(back, anchor, epoch, root, at, [])
    assert rolled == "broker_unanchored"
    # ...which is exactly what the transcript says: presented on its own — the
    # first poll dropped — the same second poll is accepted.
    standalone = copy.deepcopy(data)
    standalone["messages"] = standalone["messages"][4:]
    standalone["broker_time"] = back["broker_time"]
    del standalone["reject_reason"], standalone["client_abort"]
    standalone["expected"] = "accept"
    assert [entry["name"] for entry in standalone["messages"]] == [
        "EnrollStatusRequest", "EnrollStatusChallenge"]
    assert verdict(standalone) is None
    # The rule is the held-pair rule the client already applies ACROSS exchanges:
    # an equally well-signed chain that ends below the pair is another history.
    assert V.resolve_root_chain(back, anchor, 3, data["keys"]["next_root"], at, [])[3] \
        == "broker_unanchored"


def test_a_repeated_or_forward_chain_still_passes():
    """The moving root pair refuses no honest chain: re-presenting the chain the client already
    holds, and rotating on from it, both pass."""
    data = transcript("enrollment-multi-bootstrap-root-forward-accepted")
    assert problems(data) == [] and verdict(data) is None and data["expected"] == "accept"
    opened, same, advanced = (body_of(data, "EnrollStatusChallenge", index)
                              for index in (0, 1, 2))
    # Poll 2 repeats poll 1's chain VERBATIM — the identical-chain case — and
    # poll 3 carries it plus the epoch-3 link.
    assert same["root_chain"] == opened["root_chain"]
    assert [link["key_epoch"] for link in opened["root_chain"]] == [2]
    assert [link["key_epoch"] for link in advanced["root_chain"]] == [2, 3]
    assert advanced["root_chain"][:1] == opened["root_chain"]
    assert advanced["attestation_status"]["root_epoch"] == 3
    # The two attestations the polls present are deduplicated by digest — the
    # repeat presents ONE — so a repeated bootstrap can never manufacture the
    # equal-`not_before` ambiguity.
    presented = V.enroll_presented_attestations(data)
    assert presented == [opened["broker_attestation"], advanced["broker_attestation"]]
    assert same["broker_attestation"] == opened["broker_attestation"]
    # Downgrading the LAST poll to the chain the client already holds is still
    # accepted — the rollback rule refuses a chain below the held epoch, not one
    # that ends exactly at it.
    at = V.parse_rfc3339(data["client_time"])[0]
    anchor = data["keys"]["authority"]
    assert V.resolve_root_chain(same, anchor, 2, data["keys"]["new_root"], at, [])[3] is None
    assert V.resolve_root_chain(advanced, anchor, 2, data["keys"]["new_root"], at, [])[1:3] \
        == (data["keys"]["next_root"], 3)


def test_the_offhost_preflight_binds_the_connection_it_ran_on():
    # The preflight authenticates exactly the TLS connection it ran on. A
    # metadata-only split - the preflight on c1, every secret-bearing message
    # on c2 - leaves every signature valid and is still refused: the request
    # on the unauthenticated connection is session_mismatch before anything
    # else about it is examined (PROTOCOL.md 17.2.1, server authentication).
    happy = transcript("enrollment-offhost-preflight-happy-path")
    assert problems(happy) == [] and happy["expected"] == "accept"
    split = copy.deepcopy(happy)
    for entry in split["messages"]:
        if not entry["name"].startswith("EnrollHello"):
            entry["conn"] = "c2"
    assert V.enroll_unpreflighted_request(split) == (3, "EnrollRequest")
    assert verdict(split) == "session_mismatch"
    assert problems(split) != []          # it claims accept, so it is invalid as written
    # The same connection throughout is one authenticated session: unchanged.
    same = copy.deepcopy(happy)
    for entry in same["messages"]:
        entry["conn"] = "c2"
    assert V.enroll_unpreflighted_request(same) is None and problems(same) == []
    # The corpus negative is the same split, ending at the refused
    # request: no challenge, no record, no token use, nothing written.
    negative = transcript("enrollment-offhost-request-on-unpreflighted-connection-rejected")
    assert problems(negative) == [] and negative["reject_reason"] == "session_mismatch"
    assert "client_abort" not in negative and "states" not in negative
    assert [m["name"] for m in negative["messages"]][-1] == "EnrollRequest"
    # A second connection is lawful once it has run its OWN preflight: the
    # recovery on c2 opens with a fresh EnrollHello / EnrollHelloResult there.
    positive = transcript("enrollment-offhost-fresh-preflight-on-second-connection-accepted")
    assert problems(positive) == [] and positive["expected"] == "accept"
    conns = [(m["name"], m.get("conn", V.ENROLL_DEFAULT_CONN)) for m in positive["messages"]]
    assert ("EnrollHelloResult", "c2") in conns and ("EnrollStatusRequest", "c2") in conns
    # Drop c2's preflight and the recovery request is the refused message.
    stripped = copy.deepcopy(positive)
    stripped["messages"] = [m for m in stripped["messages"]
                            if not (m["name"].startswith("EnrollHello") and m.get("conn") == "c2")]
    assert V.enroll_unpreflighted_request(stripped)[1] == "EnrollStatusRequest"
    assert verdict(stripped) == "session_mismatch"
    # Loopback has no preflight and no such rule.
    assert V.enroll_unpreflighted_request(transcript()) is None


# ---------------------------------------------------------------------------
# identity.revision: the closed forms and the `identity-revision-trace` shape
# (PROTOCOL.md §17.2)
# ---------------------------------------------------------------------------

def _ir_trace(steps, subject=None, expected="transition-valid", **extra):
    d = {"id": "t", "category": "event-schema", "shape": V.IDENTITY_REVISION_SHAPE,
         "description": "d", "expected": expected,
         "subject": subject or {"kind": "ordinary", "state": "pinned", "key_epoch": 2, "key": "k2",
                                "credential": "c1", "history_keys": ["k1"]},
         "steps": steps}
    d.update(extra)
    return d


def _rev(route, op, e, **kw):
    s = {"kind": "revision", "route": route, "operation": op, "key_epoch": e}
    if route == "self":
        s["signer_epoch"] = kw.pop("signer_epoch", e - 1)
    else:
        s["publisher"] = kw.pop("publisher", "root")
    if op == "revocation":
        s["retire"] = kw.pop("retire", False)
    else:
        s["key"] = kw.pop("key", f"k{e}")
    s["outcome"] = kw.pop("outcome")
    s.update(kw)
    return s


ACCEPT = {"phase": "B", "result": "accept", "sequence_consumed": True}
APPENDED = {"phase": "log", "result": "appended", "sequence_consumed": False}
PENDING = {"phase": "crash", "result": "pending", "sequence_consumed": False}
REAPPLIED = {"phase": "barrier", "result": "re-applied", "sequence_consumed": True}
DISCARDED = {"phase": "barrier", "result": "discarded", "sequence_consumed": False}
APPLIED = {"phase": "apply", "result": "applied", "sequence_consumed": False}


def _rej(phase, reason):
    return {"phase": phase, "result": "reject", "reject_reason": reason,
            "sequence_consumed": phase == "B"}


def _P(e, key, creds="c1"):
    return {"state": "pinned", "key_epoch": e, "key": key, "credentials": creds, "streams": "live"}


def _S(e):
    return {"state": "suspended", "key_epoch": e, "key": None, "credentials": "revoked", "streams": "live"}


def _R(e):
    return {"state": "retired", "key_epoch": e, "key": None, "credentials": "revoked", "streams": "retired"}


def _ir_envelope(payload):
    return {"event_id": "01JADZ8Q2K7B9V6X0M3F5R8TC1", "schema": "trenza.event",
            "schema_major": 1, "schema_minor": 0, "type": "identity.revision",
            "actor": {"kind": "agent", "id": A}, "stream_id": S, "stream_epoch": 1,
            "producer_seq": 14, "producer_time": "2026-09-04T18:28:00.000Z",
            "context": {"host_id": H, "harness": "claude", "runtime_revision": REV},
            "routing": {"scope": "domain"}, "content_type": "application/json",
            "payload": payload, "sig": dict(SIG)}


def test_ir_trace_four_signer_orders_reach_phase_b_conflict():
    for first, second in (("self", "self"), ("self", "authority"),
                          ("authority", "self"), ("authority", "authority")):
        d = _ir_trace([_rev(first, "rotation", 3, key="k3", outcome=ACCEPT, after=_P(3, "k3")),
                       _rev(second, "rotation", 3, key="k3b", outcome=_rej("B", "identity_conflict"))])
        assert V.validate_identity_revision_trace(d) == [], (first, second)


def test_ir_trace_refuses_a_misstated_outcome():
    d = _ir_trace([_rev("self", "rotation", 3, outcome=ACCEPT, after=_P(3, "k3")),
                   _rev("self", "rotation", 3, key="k3b", outcome=_rej("A", "sig_invalid"))])
    assert any("identity_conflict" in e for e in V.validate_identity_revision_trace(d))


def test_ir_trace_predecessor_rule_and_self_gap_are_phase_a():
    for e, signer in ((3, 1), (4, 3)):
        d = _ir_trace([_rev("self", "rotation", e, signer_epoch=signer,
                            outcome=_rej("A", "sig_invalid"))], expected="reject",
                      reject_reason="sig_invalid")
        assert V.validate_identity_revision_trace(d) == [], (e, signer)
    auth_gap = _ir_trace([_rev("authority", "rotation", 4, outcome=_rej("B", "identity_epoch_gap"))],
                         expected="reject", reject_reason="identity_epoch_gap")
    assert V.validate_identity_revision_trace(auth_gap) == []


def test_ir_trace_the_key_is_part_of_every_effect():
    # a rotation must name the key it installs, and the post-state must carry it
    ok = _ir_trace([_rev("self", "rotation", 3, key="k3", outcome=ACCEPT, after=_P(3, "k3"))],
                   expected="accept")
    assert V.validate_identity_revision_trace(ok) == []
    retained = _ir_trace([_rev("self", "rotation", 3, key="k3", outcome=ACCEPT, after=_P(3, "k2"))])
    assert any("after.key" in e for e in V.validate_identity_revision_trace(retained))
    substituted = _ir_trace([_rev("self", "rotation", 3, key="k3", outcome=ACCEPT, after=_P(3, "k9"))])
    assert any("after.key" in e for e in V.validate_identity_revision_trace(substituted))
    omitted = _ir_trace([_rev("self", "rotation", 3, key="k3", outcome=ACCEPT,
                              after={k: v for k, v in _P(3, "k3").items() if k != "key"})])
    assert any("missing ['key']" in e for e in V.validate_identity_revision_trace(omitted))
    nokey = _ir_trace([{k: v for k, v in _rev("self", "rotation", 3, outcome=ACCEPT).items() if k != "key"}])
    assert any("names the key it installs" in e for e in V.validate_identity_revision_trace(nokey))
    # a suspension or retirement clears the current key
    cleared = _ir_trace([_rev("self", "revocation", 3, outcome=ACCEPT, after={**_S(3), "key": "k2"})])
    assert any("after.key" in e for e in V.validate_identity_revision_trace(cleared))


def test_ir_trace_requires_the_complete_effect_of_an_accepted_revision():
    partial = _ir_trace([_rev("authority", "revocation", 3, retire=True, outcome=ACCEPT,
                              after={"state": "retired"})])
    assert any("complete post-state" in e for e in V.validate_identity_revision_trace(partial))
    wrong = _ir_trace([_rev("authority", "revocation", 3, retire=True, outcome=ACCEPT,
                            after={**_R(3), "credentials": "active"})])
    assert any("after.credentials" in e for e in V.validate_identity_revision_trace(wrong))
    frozen = _ir_trace([_rev("authority", "revocation", 3, retire=True, outcome=ACCEPT,
                             after={**_R(3), "key_epoch": 2})])
    assert any("after.key_epoch" in e for e in V.validate_identity_revision_trace(frozen))
    assert V.validate_identity_revision_trace(
        _ir_trace([_rev("authority", "revocation", 3, retire=True, outcome=ACCEPT, after=_R(3))],
                  expected="accept")) == []


def test_ir_trace_reserved_decision_is_finalized_never_rejudged():
    # a re-issuance by the enrollment responder inside the reservation window does
    # not change the recorded decision: the barrier finalizes it
    d = _ir_trace([{"kind": "publish", "credential": "c1", "append_only": True, "outcome": APPENDED},
                   {"kind": "reissue", "credential": "c2", "outcome": {"phase": "B", "result": "accept", "sequence_consumed": False}},
                   {"kind": "crash", "outcome": PENDING},
                   {"kind": "barrier", "outcome": REAPPLIED},
                   {"kind": "publish", "credential": "c1", "outcome": _rej("transport", "credential_revoked")}])
    assert V.validate_identity_revision_trace(d) == []
    # removing the re-issuance must break the trace: c1 would still be active
    without = _ir_trace([d["steps"][0], d["steps"][2], d["steps"][3], d["steps"][4]])
    assert any("stated reject_reason='credential_revoked'" in e
               for e in V.validate_identity_revision_trace(without))
    # an engine that re-judged at the barrier would have to say so; the stated
    # re-judgement is refused as a misstated outcome
    rejudged = _ir_trace(d["steps"][:3] + [{"kind": "barrier",
                                            "outcome": _rej("barrier", "credential_revoked") | {"sequence_consumed": False}}])
    assert any("the §17.2 rules give 're-applied'" in e for e in V.validate_identity_revision_trace(rejudged))
    # no admission step may run while a reservation is pending
    for kind_step in ({"kind": "publish", "credential": "c2", "outcome": ACCEPT},
                      _rev("self", "rotation", 3, outcome=ACCEPT, after=_P(3, "k3"))):
        blocked = _ir_trace([d["steps"][0], kind_step, {"kind": "crash", "outcome": PENDING},
                             {"kind": "barrier", "outcome": REAPPLIED}])
        assert any("admission resumes only after the barrier" in e
                   for e in V.validate_identity_revision_trace(blocked))


def test_ir_trace_crash_models_the_pending_append_and_the_lost_append():
    ok = _ir_trace([_rev("authority", "revocation", 3, retire=True, outcome=APPENDED, append_only=True),
                    {"kind": "crash", "outcome": PENDING},
                    {"kind": "barrier", "outcome": REAPPLIED, "after": _R(3)},
                    {"kind": "publish", "credential": "c1", "outcome": _rej("transport", "principal_retired")}])
    assert V.validate_identity_revision_trace(ok) == []
    no_barrier = _ir_trace([ok["steps"][0], ok["steps"][1], ok["steps"][3]])
    assert any("admission resumes only after the barrier" in e
               for e in V.validate_identity_revision_trace(no_barrier))
    partial = _ir_trace([ok["steps"][0], ok["steps"][1],
                         {"kind": "barrier", "outcome": REAPPLIED, "after": {"state": "retired"}}])
    assert any("complete post-state" in e for e in V.validate_identity_revision_trace(partial))
    # a key lost on re-drive is a misstated post-state
    rot = _ir_trace([_rev("self", "rotation", 3, key="k3", outcome=APPENDED, append_only=True),
                     {"kind": "crash", "outcome": PENDING},
                     {"kind": "barrier", "outcome": REAPPLIED, "after": _P(3, "k2")}])
    assert any("after.key" in e for e in V.validate_identity_revision_trace(rot))
    # the lost-append branch: reserved but never appended, the barrier discards
    lost = _ir_trace([_rev("self", "rotation", 3, key="k3", reserve_only=True,
                           outcome={"phase": "log", "result": "reserved", "sequence_consumed": False}),
                      {"kind": "crash", "outcome": PENDING},
                      {"kind": "barrier", "outcome": DISCARDED, "after": {"state": "pinned", "key_epoch": 2, "key": "k2"}},
                      _rev("self", "rotation", 3, key="k3", outcome=ACCEPT, after=_P(3, "k3"))])
    assert V.validate_identity_revision_trace(lost) == []
    dangling = _ir_trace([ok["steps"][0], ok["steps"][1]])
    assert any("no barrier" in e for e in V.validate_identity_revision_trace(dangling))


def test_ir_trace_remote_apply_commits_effect_with_cursor_and_key():
    remote = {"state": "pinned", "key_epoch": 2, "key": "k2", "cursor": 40, "history_keys": ["k1"]}
    ok = _ir_trace([_rev("self", "rotation", 3, key="k3", outcome=ACCEPT, after=_P(3, "k3")),
                    {"kind": "apply", "operation": "rotation", "key_epoch": 3, "key": "k3", "origin_seq": 41,
                     "outcome": APPLIED,
                     "after": {"state": "pinned", "key_epoch": 3, "key": "k3", "streams": "live", "cursor": 41}}],
                   remote=remote)
    assert V.validate_identity_revision_trace(ok) == []
    for bad in ({"state": "pinned", "key_epoch": 2, "key": "k2", "streams": "live", "cursor": 41},
                {"state": "pinned", "key_epoch": 3, "key": "k3", "streams": "live", "cursor": 40},
                {"state": "pinned", "key_epoch": 3, "key": "k2", "streams": "live", "cursor": 41}):
        d = _ir_trace([ok["steps"][0], {**ok["steps"][1], "after": bad}], remote=remote)
        assert any("stated after." in e for e in V.validate_identity_revision_trace(d)), bad
    gap_step = {k: v for k, v in ok["steps"][1].items() if k != "after"}
    gap = _ir_trace([ok["steps"][0], {**gap_step, "origin_seq": 42,
                                      "outcome": _rej("apply", "apply_out_of_order")}], remote=remote)
    assert V.validate_identity_revision_trace(gap) == []


def test_ir_trace_partition_and_attestations():
    broker = {"kind": "broker", "state": "pinned", "key_epoch": 1, "key": "b1", "credential": "cb1", "other_keys": ["k9"]}
    refused = _ir_trace([_rev("authority", "rotation", 2, key="b2", publisher="broker",
                              outcome=_rej("A", "authority_invalid"))],
                        subject=broker, expected="reject", reject_reason="authority_invalid")
    assert V.validate_identity_revision_trace(refused) == []
    attested = _ir_trace([{"kind": "attest", "key": "k9", "outcome": _rej("B", "key_already_enrolled")},
                          {"kind": "attest", "key": "b2", "outcome": ACCEPT, "after": _P(2, "b2", "cb1")}],
                         subject=broker)
    assert V.validate_identity_revision_trace(attested) == []
    not_a_broker = _ir_trace([{"kind": "attest", "key": "b2", "outcome": ACCEPT, "after": _P(3, "b2", "cb1")}])
    assert any("BROKER principal" in e for e in V.validate_identity_revision_trace(not_a_broker))
    root = {"kind": "root", "state": "pinned", "key_epoch": 2, "key": "r2", "credential": "cr1", "history_keys": ["r1"]}
    revoked = _ir_trace([_rev("self", "revocation", 3, outcome=_rej("A", "authority_invalid"))],
                        subject=root, expected="reject", reject_reason="authority_invalid")
    assert V.validate_identity_revision_trace(revoked) == []


def test_ir_trace_a_key_belongs_to_one_principal_for_all_time():
    own = _ir_trace([_rev("self", "rotation", 3, key="k3", outcome=ACCEPT, after=_P(3, "k3")),
                     _rev("self", "rotation", 4, key="k2", outcome=_rej("B", "key_already_enrolled"))])
    assert V.validate_identity_revision_trace(own) == []
    other = _ir_trace([_rev("authority", "rotation", 3, key="k9", outcome=_rej("B", "key_already_enrolled"))],
                      subject={"kind": "ordinary", "state": "pinned", "key_epoch": 2, "key": "k2",
                               "credential": "c1", "other_keys": ["k9"]}, expected="reject",
                      reject_reason="key_already_enrolled")
    assert V.validate_identity_revision_trace(other) == []
    current = _ir_trace([_rev("self", "rotation", 3, key="k2", outcome=_rej("B", "key_already_enrolled"))],
                        expected="reject", reject_reason="key_already_enrolled")
    assert V.validate_identity_revision_trace(current) == []


def test_ir_trace_suspension_fences_transport_and_restore_keeps_credentials_revoked():
    d = _ir_trace([_rev("self", "revocation", 3, outcome=ACCEPT, after=_S(3)),
                   _rev("self", "rotation", 4, key="k4", outcome=_rej("transport", "principal_suspended")),
                   _rev("authority", "rotation", 4, key="k4", outcome=ACCEPT, after=_P(4, "k4", "revoked")),
                   {"kind": "publish", "credential": "c1", "outcome": _rej("transport", "credential_revoked")},
                   {"kind": "reissue", "credential": "c2", "outcome": {"phase": "B", "result": "accept", "sequence_consumed": False}},
                   {"kind": "publish", "credential": "c2", "outcome": ACCEPT}])
    assert V.validate_identity_revision_trace(d) == []


def test_identity_revision_closed_forms():
    base = {"actor_id": A, "key_epoch": 2, "authority": "self"}
    for payload, needle in (
        ({**base, "revoked": True}, "revocation_form_invalid"),
        ({**base, "new_key": KEY_RECORD, "retire": False}, "revocation_form_invalid"),
        ({**base, "revoked": True, "retire": True}, "retire_not_authorized"),
        ({**base, "new_key": KEY_RECORD, "unknown_security_flag": True}, "identity_revision_form_invalid"),
        ({**base, "new_key": KEY_RECORD, "revoked": False}, "identity_revision_form_invalid"),
        ({**base, "revoked": True, "retire": False, "note": "x"}, "identity_revision_form_invalid"),
        ({**base, "new_key": KEY_RECORD, "grace_until": "2026-10-01T00:00:00.000Z",
          "sig": dict(SIG)}, "root_rotation_form_invalid"),
    ):
        errs = V.validate_event(_ir_envelope(payload))
        assert any(needle in e for e in errs), (payload, errs)
    ok = V.validate_event(_ir_envelope({**base, "revoked": True, "retire": False}))
    assert not any("form_invalid" in e or "retire_not_authorized" in e for e in ok)
    root = {**base, "new_key": KEY_RECORD, "grace_until": "2026-10-01T00:00:00.000Z", "sig": dict(SIG)}
    errs = V.validate_event(_ir_envelope(root), authority_actor_id=A)
    assert not any("root_rotation_form_invalid" in e or "identity_revision_form_invalid" in e
                   for e in errs), errs


def test_ir_trace_cross_home_duplicate_key_halts_the_source():
    remote = {"state": "pinned", "key_epoch": 2, "key": "k2", "cursor": 40, "history_keys": ["k1"], "other_keys": ["z5"]}
    halted = _ir_trace([_rev("self", "rotation", 3, key="z5", outcome=ACCEPT, after=_P(3, "z5")),
                        {"kind": "apply", "operation": "rotation", "key_epoch": 3, "key": "z5", "origin_seq": 41,
                         "outcome": _rej("apply", "key_collision"),
                         "after": {"state": "pinned", "key_epoch": 2, "key": "k2", "streams": "live", "cursor": 40}}],
                       remote=remote, expected="reject", reject_reason="key_collision")
    assert V.validate_identity_revision_trace(halted) == []
    # applying it anyway, or advancing the cursor past it, is a misstated outcome
    applied = _ir_trace([halted["steps"][0], {**halted["steps"][1], "outcome": APPLIED,
                                              "after": {"state": "pinned", "key_epoch": 3, "key": "z5", "streams": "live", "cursor": 41}}],
                        remote=remote)
    assert any("the §17.2 rules give 'reject'" in e for e in V.validate_identity_revision_trace(applied))


def test_ir_trace_first_attestation_and_collision_resolution():
    unattested = {"kind": "broker", "state": "unattested", "key_epoch": 0, "key": None,
                  "credential": None, "other_keys": ["k9"]}
    first = _ir_trace([{"kind": "attest", "key": "k9", "outcome": _rej("B", "key_already_enrolled")},
                       {"kind": "attest", "key": "b1", "outcome": ACCEPT, "after": _P(1, "b1", "revoked")}],
                      subject=unattested)
    assert V.validate_identity_revision_trace(first) == []
    bad = _ir_trace([first["steps"][1]], subject={**unattested, "key_epoch": 1}, expected="accept")
    assert any("unattested subject is a broker at key_epoch 0" in e for e in V.validate_identity_revision_trace(bad))
    remote = {"state": "pinned", "key_epoch": 2, "key": "k2", "cursor": 40, "history_keys": ["k1"], "other_keys": ["z5"]}
    resolved = _ir_trace([_rev("self", "rotation", 3, key="z5", outcome=ACCEPT, after=_P(3, "z5")),
                          {"kind": "apply", "operation": "rotation", "key_epoch": 3, "key": "z5", "origin_seq": 41,
                           "resolve": True,
                           "outcome": {"phase": "apply", "result": "resolved", "sequence_consumed": False},
                           "after": {"state": "suspended", "key_epoch": 3, "key": None, "streams": "live", "cursor": 41}},
                          _rev("authority", "rotation", 4, key="k4", outcome=ACCEPT, after=_P(4, "k4")),
                          {"kind": "apply", "operation": "rotation", "key_epoch": 4, "key": "k4", "origin_seq": 42,
                           "outcome": APPLIED,
                           "after": {"state": "pinned", "key_epoch": 4, "key": "k4", "streams": "live", "cursor": 42}}],
                         remote=remote)
    assert V.validate_identity_revision_trace(resolved) == []
    # resolve is only for a collision; a non-boolean append_only is refused
    stray = _ir_trace([_rev("self", "rotation", 3, key="k3", outcome=ACCEPT, after=_P(3, "k3")),
                       {"kind": "apply", "operation": "rotation", "key_epoch": 3, "key": "k3", "origin_seq": 41,
                        "resolve": True, "outcome": _rej("apply", "apply_out_of_order")}],
                      remote={"state": "pinned", "key_epoch": 2, "key": "k2", "cursor": 40, "history_keys": ["k1"]})
    assert V.validate_identity_revision_trace(stray) == []
    ao = _ir_trace([{"kind": "publish", "credential": "c1", "append_only": "yes", "outcome": APPENDED}])
    assert any("append_only? (boolean)" in e for e in V.validate_identity_revision_trace(ao))


def test_ir_trace_reservation_and_append_are_monotonic():
    RESERVED = {"phase": "log", "result": "reserved", "sequence_consumed": False}
    # reserved, never appended → discarded
    lost = _ir_trace([_rev("self", "rotation", 3, key="k3", outcome=RESERVED, reserve_only=True),
                      {"kind": "crash", "outcome": PENDING},
                      {"kind": "barrier", "outcome": DISCARDED, "after": {"state": "pinned", "key_epoch": 2, "key": "k2"}},
                      _rev("self", "rotation", 3, key="k3", outcome=ACCEPT, after=_P(3, "k3"))])
    assert V.validate_identity_revision_trace(lost) == []
    # reserved, appended, crashed → finalized; a landed record can never be discarded
    landed = _ir_trace([_rev("self", "rotation", 3, key="k3", outcome=RESERVED, reserve_only=True),
                        {"kind": "append", "outcome": APPENDED},
                        {"kind": "crash", "outcome": PENDING},
                        {"kind": "barrier", "outcome": REAPPLIED, "after": _P(3, "k3")}])
    assert V.validate_identity_revision_trace(landed) == []
    unappend = _ir_trace(landed["steps"][:3] + [{"kind": "barrier", "outcome": DISCARDED}])
    assert any("the §17.2 rules give 're-applied'" in e for e in V.validate_identity_revision_trace(unappend))
    # the old impossible history — an appended record then "not appended" — has no grammar
    old = _ir_trace([_rev("self", "rotation", 3, key="k3", outcome=APPENDED, append_only=True),
                     {"kind": "crash", "appended": False, "outcome": PENDING},
                     {"kind": "barrier", "outcome": DISCARDED}])
    assert any("a crash step is {kind, outcome}" in e for e in V.validate_identity_revision_trace(old))
    twice = _ir_trace([_rev("self", "rotation", 3, key="k3", outcome=APPENDED, append_only=True),
                       {"kind": "append", "outcome": APPENDED}, {"kind": "crash", "outcome": PENDING},
                       {"kind": "barrier", "outcome": REAPPLIED, "after": _P(3, "k3")}])
    assert any("not in the log yet" in e for e in V.validate_identity_revision_trace(twice))


def test_ir_trace_kind_state_matrix_and_terminal_broker_revocation():
    for subject, needle in (
        ({"kind": "broker", "state": "suspended", "key_epoch": 2, "key": None, "credential": None}, "no suspended state"),
        ({"kind": "root", "state": "retired", "key_epoch": 2, "key": None, "credential": None}, "never suspended, retired"),
        ({"kind": "root", "state": "suspended", "key_epoch": 2, "key": None, "credential": None}, "never suspended, retired"),
        ({"kind": "ordinary", "state": "unattested", "key_epoch": 0, "key": None, "credential": None}, "never unattested"),
    ):
        d = _ir_trace([{"kind": "publish", "credential": "c1", "outcome": ACCEPT}], subject=subject, expected="accept")
        assert any(needle in e for e in V.validate_identity_revision_trace(d)), subject
    broker = {"kind": "broker", "state": "pinned", "key_epoch": 2, "key": "b2", "credential": "cb1", "history_keys": ["b1"]}
    retired = _ir_trace([{"kind": "attest", "revoke": True, "outcome": ACCEPT,
                          "after": {"state": "retired", "key_epoch": 2, "key": None, "credentials": "revoked", "streams": "retired"}},
                         {"kind": "attest", "key": "b3", "outcome": _rej("B", "actor_retired")}], subject=broker)
    assert V.validate_identity_revision_trace(retired) == []
    # a retired broker re-attested to a fresh key must NOT come back
    resurrect = _ir_trace([{"kind": "attest", "key": "b3", "outcome": ACCEPT, "after": _P(3, "b3", "cb1")}],
                          subject={**broker, "state": "retired", "key": None, "credential": None}, expected="accept")
    assert any("the §17.2 rules give 'reject'" in e for e in V.validate_identity_revision_trace(resurrect))


def test_ir_trace_apply_forms_are_closed():
    remote = {"state": "pinned", "key_epoch": 2, "key": "k2", "cursor": 40, "history_keys": ["k1"]}
    base = [_rev("self", "rotation", 3, key="k3", outcome=ACCEPT, after=_P(3, "k3"))]
    for step in (
        {"kind": "apply", "operation": "rotation", "key_epoch": 3, "key": "k3", "retire": True, "origin_seq": 41, "outcome": APPLIED},
        {"kind": "apply", "operation": "rotation", "key_epoch": 3, "key": "k3", "retire": "yes", "origin_seq": 41, "outcome": APPLIED},
        {"kind": "apply", "operation": "revocation", "key_epoch": 3, "origin_seq": 41, "outcome": APPLIED},
        {"kind": "apply", "operation": "revocation", "key_epoch": 3, "retire": "yes", "origin_seq": 41, "outcome": APPLIED},
        {"kind": "apply", "operation": "rotation", "key_epoch": 0, "key": "k3", "origin_seq": 41, "outcome": APPLIED},
        {"kind": "apply", "operation": "rotation", "key_epoch": 3, "key": "k3", "origin_seq": "41", "outcome": APPLIED},
    ):
        errs = V.validate_identity_revision_trace(_ir_trace(base + [step], remote=remote))
        assert any("appl" in e and ("carries" in e or "names" in e) for e in errs), step


def test_ir_trace_after_a_crash_only_the_barrier_may_run():
    RESERVED = {"phase": "log", "result": "reserved", "sequence_consumed": False}
    reserve = _rev("self", "rotation", 3, key="k3", outcome=RESERVED, reserve_only=True)
    append = {"kind": "append", "outcome": APPENDED}
    crash = {"kind": "crash", "outcome": PENDING}
    # reserve → crash → append → barrier must fail
    swapped = _ir_trace([reserve, crash, append, {"kind": "barrier", "outcome": REAPPLIED, "after": _P(3, "k3")}])
    assert any("after a crash the barrier is the only legal next step" in e
               for e in V.validate_identity_revision_trace(swapped))
    # neither a re-issuance nor a second crash may run while the index is in doubt
    for step in ({"kind": "reissue", "credential": "c2", "outcome": {"phase": "B", "result": "accept", "sequence_consumed": False}},
                 crash):
        d = _ir_trace([reserve, append, crash, step, {"kind": "barrier", "outcome": REAPPLIED, "after": _P(3, "k3")}])
        assert any("only legal next step" in e for e in V.validate_identity_revision_trace(d)), step
    # the two legal windows stand
    assert V.validate_identity_revision_trace(
        _ir_trace([reserve, crash, {"kind": "barrier", "outcome": DISCARDED}], expected="transition-valid")) == []
    # ... but a discard commits nothing, so the same trace is not an `accept`
    assert any("does not commit an acceptance" in e for e in V.validate_identity_revision_trace(
        _ir_trace([reserve, crash, {"kind": "barrier", "outcome": DISCARDED}], expected="accept")))
    assert V.validate_identity_revision_trace(
        _ir_trace([reserve, append, crash, {"kind": "barrier", "outcome": REAPPLIED, "after": _P(3, "k3")}])) == []


def test_root_rotation_form_is_selected_by_the_subject():
    base = {"actor_id": A, "key_epoch": 2, "authority": "self", "new_key": KEY_RECORD}
    # the root subject without the artifact members: never an ordinary rotation
    errs = V.validate_event(_ir_envelope(base), authority_actor_id=A)
    assert any("root_rotation_form_invalid" in e for e in errs), errs
    for partial in ({**base, "grace_until": "2026-10-01T00:00:00.000Z"}, {**base, "sig": dict(SIG)}):
        assert any("root rotation" in e for e in V.validate_event(_ir_envelope(partial), authority_actor_id=A))
    # the same payload for an ordinary subject is a well-formed ordinary rotation
    assert not any("form_invalid" in e for e in V.validate_event(_ir_envelope(base), authority_actor_id=B))


def test_deferred_fixtures_are_not_part_of_the_validated_set():
    files = V.fixture_files(V.REPO_ROOT)
    assert files and all(f.parent.name == "fixtures" for f in files)
    deferred = sorted((V.REPO_ROOT / "conformance" / "deferred").glob("*.json"))
    assert deferred
    assert not {f.name for f in files} & {f.name for f in deferred}


# --- The record deadline, a clock of its own -------------------------

DEADLINE_FAMILY = ("enrollment-status-poll-before-record-deadline-delivers-result",
                   "enrollment-status-poll-at-record-deadline-answers-expired",
                   "enrollment-status-poll-after-record-deadline-answers-expired")


def has_problem(data, fragment):
    return any(fragment in e for e in problems(data))


def test_the_record_deadline_is_a_clock_separate_from_the_nonce_window():
    before, at, after = (transcript(fid) for fid in DEADLINE_FAMILY)
    for data in (before, at, after):
        assert problems(data) == [], data["id"]
        deadline = V._exact(data["record_expires_at"])
        challenge = [b for b in (m["body"] for m in data["messages"]
                                 if m["name"] == "EnrollStatusChallenge")][-1]
        response = [b for b in (m["body"] for m in data["messages"]
                                if m["name"] == "EnrollStatusResponse")][-1]
        # the nonce is inside ITS window at the answer, in every case: the record
        # clock is the only one that decides the state
        assert V._exact(response["broker_time"]) <= V._exact(challenge["expires_at"])
        assert V._exact(challenge["broker_time"]) < deadline
        assert V._exact(challenge["expires_at"]) != deadline
    # t < D, t = D, t > D: committed with the result, then expired without it
    answers = [[b for b in (m["body"] for m in d["messages"] if m["name"] == "EnrollStatusResponse")][-1]
               for d in (before, at, after)]
    assert [a["state"] for a in answers] == ["committed", "expired", "expired"]
    assert "result" in answers[0] and "result" not in answers[1] and "result" not in answers[2]
    deadline = V._exact(at["record_expires_at"])
    assert V._exact(answers[0]["broker_time"]) == deadline - Fraction(1, 1000)
    assert V._exact(answers[1]["broker_time"]) == deadline
    assert V._exact(answers[2]["broker_time"]) == deadline + 1
    # the instant D itself is the expired side, and the millisecond before it is not
    for data, fid in ((at, "t=D"), (before, "t=D-1ms")):
        moved = copy.deepcopy(data)
        last = [m for m in moved["messages"] if m["name"] == "EnrollStatusResponse"][-1]["body"]
        if data is at:
            last["broker_time"] = V_plus(data["record_expires_at"], -0.001)
            assert has_problem(moved, "before the record deadline"), fid
        else:
            last["broker_time"] = data["record_expires_at"]
            assert has_problem(moved, "at or after the record deadline"), fid


def V_plus(instant, seconds):
    return EV.plus(instant, seconds)


from fractions import Fraction  # noqa: E402


def test_the_record_deadline_has_one_source_and_pending_announces_it():
    data = transcript("enrollment-committed-unactivated-expires-at-record-deadline")
    assert problems(data) == []
    challenge = body_of(data, "EnrollChallenge")
    # D = the first challenge's broker_time + enrollment_expiry; the challenge's own
    # expires_at is the NONCE window and is nowhere near it
    assert V._exact(data["record_expires_at"]) == \
        V._exact(challenge["broker_time"]) + data["enrollment_expiry"]
    assert V._exact(challenge["expires_at"]) < V._exact(data["record_expires_at"])
    wrong = dict(copy.deepcopy(data), enrollment_expiry=data["enrollment_expiry"] + 1)
    assert has_problem(wrong, "first challenge `broker_time` plus")
    nonce_window = dict(copy.deepcopy(data), record_expires_at=challenge["expires_at"])
    assert has_problem(nonce_window, "first challenge `broker_time` plus")
    # EnrollPending.expires_at IS the record deadline
    pending = transcript("enrollment-pending-approval-then-committed")
    assert problems(pending) == []
    assert V._exact(body_of(pending, "EnrollPending")["expires_at"]) == \
        V._exact(pending["record_expires_at"])
    moved = copy.deepcopy(pending)
    body_of(moved, "EnrollPending")["expires_at"] = body_of(moved, "EnrollChallenge")["expires_at"]
    assert has_problem(moved, "EnrollPending.expires_at states the record deadline")
    stripped = {k: v for k, v in pending.items()
                if k not in ("record_expires_at", "enrollment_expiry", "activation_at")}
    assert has_problem(stripped, "states the record deadline in its `expires_at`")


def test_committed_to_expired_is_an_edge_and_committing_to_expired_is_not():
    assert "committed" in V.ENROLL_EXPIRED_FROM and "expired" not in V.ENROLL_EXPIRED_FROM
    assert "committing" not in V.ENROLL_EXPIRED_FROM
    data = transcript("enrollment-committed-unactivated-expires-at-record-deadline")
    assert data["states"][-2:] == ["committed", "expired"] and data["expected"] == "accept"
    bad = dict(copy.deepcopy(data), states=["challenged", "proof_received", "committing", "expired"])
    assert has_problem(bad, "'committing' -> 'expired' is not an edge")
    # an accepted exchange may end expired only after it committed
    never = dict(copy.deepcopy(data), states=["challenged", "proof_received", "expired"])
    assert has_problem(never, "an accepted enrollment ends")


def test_expiry_ends_the_exchange_and_not_the_identity():
    for fid in ("enrollment-committed-unactivated-expires-at-record-deadline",
                "host-enrollment-expired-unactivated-credential-revoked",
                "enrollment-status-poll-at-record-deadline-answers-expired"):
        data = transcript(fid)
        assert problems(data) == [], fid
        assert data["pin_after"]["key"] == data["keys"]["candidate"]
        # the pin survives as the commit wrote it, never suspended or retired
        suspended = dict(copy.deepcopy(data), pin_after=EV.pin(key=EV.KEYS["candidate"],
                                                               key_epoch=2, state="suspended"))
        assert has_problem(suspended, "stays pinned") or has_problem(suspended, "pin_after"), fid
        gone = {k: v for k, v in data.items() if k != "pin_after"}
        assert has_problem(gone, "states `pin_after`"), fid
    initial = transcript("enrollment-committed-unactivated-expires-at-record-deadline")
    other = dict(copy.deepcopy(initial))
    other["pin_after"] = dict(other["pin_after"], actor_id=EV.ACTOR_ID_2)
    assert has_problem(other, "pin_after is not the pin the commit wrote")


def test_a_pin_the_transcript_creates_carries_the_grants_the_token_issued():
    fid = "enrollment-committed-unactivated-expires-at-record-deadline"
    data = transcript(fid)
    assert problems(data) == []
    assert data["pin_after"]["delegation"] == []
    # a grant the token never issued
    widened = copy.deepcopy(data)
    widened["pin_after"]["delegation"] = ["service"]
    assert has_problem(widened, "pin_after delegation differs from the grants the token issued")
    # the token's grants are compared as a set, in any order
    token_grants = EV.token(token_id=EV.TOKEN_A, host_id=EV.HOST_ID,
                            binding=EV.KEYS["candidate"], delegation=["service", "human"])
    reordered = copy.deepcopy(data)
    for m in reordered["messages"]:
        if m["name"] == "EnrollToken":
            m["body"] = token_grants
        if m["name"] == "EnrollRequest":
            m["body"]["token"] = token_grants
    reordered["pin_after"]["delegation"] = ["human", "service"]
    assert not has_problem(reordered, "pin_after delegation differs")
    reordered["pin_after"]["delegation"] = []
    assert has_problem(reordered, "pin_after delegation differs")
    # malformed grant elements on either operand are diagnostics, never a crash
    for bad in ([{}], [[]]):
        broken_pin = copy.deepcopy(data)
        broken_pin["pin_after"]["delegation"] = bad
        assert isinstance(problems(broken_pin), list)
        broken_tok = copy.deepcopy(data)
        for m in broken_tok["messages"]:
            if m["name"] == "EnrollRequest":
                m["body"]["token"]["delegation"] = bad
            if m["name"] == "EnrollToken":
                m["body"]["delegation"] = bad
        assert isinstance(problems(broken_tok), list)
    # pre-existing pins keep their own grants
    for other in ("host-enrollment-expired-unactivated-credential-revoked",
                  "enrollment-status-poll-at-record-deadline-answers-expired"):
        assert problems(transcript(other)) == [], other


def test_an_expired_record_revokes_its_own_credential_and_no_other():
    data = transcript("host-enrollment-expired-unactivated-credential-revoked")
    assert problems(data) == []
    revoked = [r for r in data["credentials_after"] if r["state"] == "revoked"]
    assert [r["host_id"] for r in revoked] == [EV.HOST_ID_2]
    # the first host's ACTIVE credential survives
    assert any(r["host_id"] == EV.HOST_ID and r["state"] == "active" for r in data["credentials_after"])
    wide = copy.deepcopy(data)
    wide["credentials_after"] = [dict(r, state="revoked") for r in wide["credentials_after"]]
    assert has_problem(wide, "credentials_after is not the ledger")
    kept = copy.deepcopy(data)
    kept["credentials_after"] = [dict(r, state="active") for r in kept["credentials_after"]]
    assert has_problem(kept, "credentials_after is not the ledger")
    # an expired record that delivered no credential names none to revoke
    initial = transcript("enrollment-committed-unactivated-expires-at-record-deadline")
    unrevoked = copy.deepcopy(initial)
    unrevoked["credentials_after"] = [dict(r, state="active") for r in unrevoked["credentials_after"]]
    assert has_problem(unrevoked, "credentials_after is not the ledger")


def test_an_activated_record_never_expires():
    data = transcript("enrollment-activated-before-record-deadline-never-expires")
    assert problems(data) == []
    assert V._exact(data["activation_at"]) < V._exact(data["record_expires_at"])
    answered = [b for b in (m["body"] for m in data["messages"]
                            if m["name"] == "EnrollStatusResponse")][-1]
    assert answered["state"] == "activated"
    assert V._exact(answered["broker_time"]) > V._exact(data["record_expires_at"])
    late = dict(copy.deepcopy(data), activation_at=data["record_expires_at"])
    assert has_problem(late, "activation_at must precede the record deadline")
    silent = {k: v for k, v in data.items() if k != "activation_at"}
    assert has_problem(silent, "states `activation_at`")


def test_recovery_after_expiry_is_reissue_or_a_new_key():
    reissue = transcript("credential-reissue-after-enrollment-expiry-accepted")
    assert problems(reissue) == [] and reissue["expected"] == "accept"
    assert any(r["state"] == "revoked" for r in reissue["credentials_before"])
    same_key = transcript("enrollment-expired-key-reenroll-rejected")
    assert problems(same_key) == [] and same_key["reject_reason"] == "key_already_enrolled"
    assert verdict(same_key) == "key_already_enrolled"
    # without the permanent key history the identical request commits
    forgotten = {k: v for k, v in same_key.items() if k != "owned_keys"}
    assert verdict(forgotten) is None
    new_key = transcript("enrollment-expired-new-key-enrollment-accepted")
    assert problems(new_key) == [] and verdict(new_key) is None
    assert body_of(new_key, "EnrollResult")["actor_id"] != EV.ACTOR_ID
    assert [k["key_id"] for k in new_key["owned_keys"]] == [EV.KEYS["candidate"]["key_id"]]


# --- authority_invalid writes nothing and sits before the signature --

AUTHORITY_PAIRS = ("enrollment-authority-expired-and-signature-invalid-rejected",
                   "enrollment-authority-expired-and-foreign-session-rejected",
                   "enrollment-authority-expired-and-challenge-expired-rejected",
                   "enrollment-authority-expired-and-replayed-proof-rejected")


def test_authority_invalid_is_judged_before_every_other_proof_check_and_writes_nothing():
    for fid in AUTHORITY_PAIRS + ("enrollment-direct-commit-after-attestation-expiry-rejected",):
        data = transcript(fid)
        assert problems(data) == [] and verdict(data) == "authority_invalid", fid
    # each pair differs from its sibling only by the authority: with the broker's
    # attestation still effective the NEXT check in the order answers
    expect = {AUTHORITY_PAIRS[0]: "proof_invalid", AUTHORITY_PAIRS[1]: "session_mismatch",
              AUTHORITY_PAIRS[2]: "challenge_expired", AUTHORITY_PAIRS[3]: "proof_replayed"}
    for fid, code in expect.items():
        data = copy.deepcopy(transcript(fid))
        challenge = body_of(data, "EnrollChallenge")
        challenge["broker_attestation"]["valid_until"] = EV.ATT_VALID_UNTIL
        challenge["attestation_status"]["attestation_digest"] = \
            V.attestation_digest(challenge["broker_attestation"])
        assert verdict(data) == code, fid
    # the refusal writes nothing: a refused FIRST proof leaves the record challenged
    refused = transcript("enrollment-direct-commit-after-attestation-expiry-rejected")
    assert refused["states"] == ["challenged"]
    received = dict(copy.deepcopy(refused), states=["challenged", "proof_received"])
    assert has_problem(received, "refused before it is received")
    # ... and a refused REPLAY leaves the settled record committed
    replay = transcript(AUTHORITY_PAIRS[3])
    assert replay["states"][-1] == "committed"
    assert replay["credentials_after"] == [EV.credential(EV.CRED_A, EV.HOST_ID)]


def test_a_replay_is_session_mismatch_after_a_restart_and_proof_replayed_before_one():
    same = transcript("enrollment-replayed-proof-rejected")
    assert problems(same) == [] and verdict(same) == "proof_replayed"
    # the first presentation COMPLETES: a result, a commit walk, a ledger row
    assert "EnrollResult" in [m["name"] for m in same["messages"]]
    assert same["states"][-1] == "committed" and same["credentials_after"]
    restarted = transcript("enrollment-replayed-proof-after-restart-session-mismatch")
    assert problems(restarted) == [] and verdict(restarted) == "session_mismatch"
    assert [m.get("conn", "c1") for m in restarted["messages"]][-1] == "c2"
    moved = copy.deepcopy(restarted)
    moved["messages"][-1]["conn"] = "c1"
    assert verdict(moved) == "proof_replayed"
    changed = transcript("credential-reissue-changed-message-spent-nonces")
    assert problems(changed) == [] and verdict(changed) == "proof_replayed"
    proofs = [m["body"] for m in changed["messages"] if m["name"] == "CredentialProof"]
    challenges = [m["body"] for m in changed["messages"] if m["name"] == "CredentialChallenge"]
    # the SPENT challenge is reused: one challenge, two proofs, changed bytes
    assert len(challenges) == 1 and len(proofs) == 2 and proofs[0] != proofs[1]
    assert (proofs[0]["nonce_c"], proofs[0]["nonce_b"]) == (proofs[1]["nonce_c"], proofs[1]["nonce_b"])
    assert "CredentialResult" in [m["name"] for m in changed["messages"]]
    after = transcript("credential-reissue-replay-after-restart-session-mismatch")
    assert problems(after) == [] and verdict(after) == "session_mismatch"
    identical = copy.deepcopy(changed)
    identical["messages"][-1]["body"] = identical["messages"][-3]["body"]
    assert verdict(identical) is None        # byte-identical: the stored result, not a replay


MATRIX = "enrollment-refusal-precedence-matrix"


def test_the_refusal_matrix_recomputes_code_and_effect():
    data = transcript(MATRIX)
    assert V.validate_refusal_matrix(data) == []
    assert data["order"] == list(V.ENROLL_CHECK_ORDER)
    index = {tuple(sorted(r["defects"])): r for r in data["rows"]}
    both = index[tuple(sorted(["authority_invalid", "proof_invalid"]))]
    assert both["reject_reason"] == "authority_invalid" and both["after"] == both["before"]
    # a first presentation refused after the authority check fails the record
    assert index[("proof_invalid",)]["after"] == {"record": "failed", "nonce_b": "spent"}
    # ... but ANY refusal of a message under a spent nonce leaves it alone
    assert index[tuple(sorted(["challenge_expired", "proof_replayed"]))]["after"] == \
        index[tuple(sorted(["challenge_expired", "proof_replayed"]))]["before"]
    for mutate, fragment in (
            (lambda d: d["rows"][1].update(reject_reason="proof_invalid"), "first check the message fails"),
            (lambda d: d["rows"][1].update(after={"record": "failed", "nonce_b": "spent"}), "writes"),
            (lambda d: d.update(order=list(reversed(d["order"]))), "normative check order"),
            (lambda d: d["rows"][0].update(before={"record": "challenged", "nonce_b": "spent"}), "before"),
            (lambda d: d["rows"].append(dict(d["rows"][0])), "appears twice")):
        bad = copy.deepcopy(data)
        mutate(bad)
        assert any(fragment in e for e in V.validate_refusal_matrix(bad)), fragment


def test_every_matrix_witness_is_a_real_transcript_with_the_rows_verdict():
    data = transcript(MATRIX)
    by_id = {}
    for path in (V.REPO_ROOT / "conformance" / "fixtures").glob("*.json"):
        loaded = json.loads(path.read_text(encoding="utf-8"))
        by_id[loaded["id"]] = loaded
    assert V.refusal_matrix_witness_problems(data, by_id) == []
    witnesses = [r["witness"] for r in data["rows"] if "witness" in r]
    assert len(witnesses) >= 10
    wrong = copy.deepcopy(data)
    wrong["rows"][0]["witness"] = "enrollment-token-happy-path"
    assert V.refusal_matrix_witness_problems(wrong, by_id)
    missing = copy.deepcopy(data)
    missing["rows"][0]["witness"] = "no-such-fixture"
    assert V.refusal_matrix_witness_problems(missing, by_id)


# --- Enrollment records: the deadline and the instant of each action ----------

def test_the_deadline_reaches_only_the_states_that_can_expire():
    for fid, kept in (("enrollment-committing-record-not-swept-at-record-deadline", "committing"),
                      ("enrollment-rejected-state-preserved-at-record-deadline", "rejected"),
                      ("enrollment-failed-state-preserved-at-record-deadline", "failed")):
        data = transcript(fid)
        assert problems(data) == [], fid
        answered = [m["body"] for m in data["messages"] if m["name"] == "EnrollStatusResponse"][-1]
        assert answered["state"] == kept
        assert V._exact(answered["broker_time"]) == V._exact(data["record_expires_at"])
    # a record the deadline DOES reach may not answer its old state at D
    pending = copy.deepcopy(transcript("enrollment-status-poll-at-record-deadline-answers-expired"))
    last = [m for m in pending["messages"] if m["name"] == "EnrollStatusResponse"][-1]["body"]
    last["state"] = "committing"
    assert not has_problem(pending, "at or after the record deadline: a record in that state")
    for state in ("committed",):
        last["state"] = state
        assert has_problem(pending, "at or after the record deadline")
    rejected = copy.deepcopy(transcript("enrollment-rejected-state-preserved-at-record-deadline"))
    resp = [m for m in rejected["messages"] if m["name"] == "EnrollStatusResponse"][-1]["body"]
    resp["state"] = "pending"
    assert has_problem(rejected, "a record in that state is 'expired' from `D` on")


def test_expiry_writes_no_pin_and_a_state_poll_is_not_fenced():
    for state in ("suspended", "retired"):
        data = transcript(f"enrollment-status-poll-expired-answer-while-{state}")
        assert problems(data) == [] and verdict(data) is None, state
        assert data["pin_before"]["state"] == state and data["pin_after"] == data["pin_before"]
        assert all(r["state"] == "revoked" for r in data["credentials_after"])
        moved = dict(copy.deepcopy(data), pin_after=EV.pin(key=EV.KEYS["candidate"]))
        assert has_problem(moved, "pin_after differs from pin_before")
        # the same subject is still refused the DELIVERY of a stored result
        refused = transcript("enrollment-status-poll-while-suspended-refused" if state == "suspended"
                             else "enrollment-status-poll-after-retirement-refused")
        assert problems(refused) == []


def test_every_presentation_is_judged_at_its_own_instant_and_a_repeat_settles_nothing():
    late = transcript("enrollment-replay-after-challenge-window-challenge-expired-rejected")
    assert problems(late) == [] and verdict(late) == "challenge_expired"
    expires = body_of(late, "EnrollChallenge")["expires_at"]
    inside = copy.deepcopy(late)
    [m for m in inside["messages"] if m["name"] == "EnrollProof"][-1]["at"] = expires
    assert verdict(inside) == "proof_replayed"
    just_after = copy.deepcopy(late)
    [m for m in just_after["messages"] if m["name"] == "EnrollProof"][-1]["at"] = EV.plus(expires, 1)
    assert verdict(just_after) == "challenge_expired"
    # the settled record stays committed; a FIRST late presentation fails it
    assert late["states"][-1] == "committed" and late["credentials_after"]
    assert has_problem(dict(copy.deepcopy(late), states=late["states"] + ["failed"]), "writes nothing")
    first = transcript("enrollment-proof-processed-after-challenge-expiry-rejected")
    assert first["states"][-1] == "failed" and problems(first) == []
    assert has_problem(dict(copy.deepcopy(first), states=["challenged", "proof_received"]), "ends at")
    # bad signature on a spent nonce: proof_invalid, record untouched
    bad = transcript("enrollment-replay-with-invalid-signature-proof-invalid-rejected")
    assert problems(bad) == [] and verdict(bad) == "proof_invalid" and bad["states"][-1] == "committed"
    cred = transcript("credential-reissue-replay-after-challenge-window-challenge-expired-rejected")
    assert problems(cred) == [] and verdict(cred) == "challenge_expired"
    in_window = copy.deepcopy(cred)
    [m for m in in_window["messages"] if m["name"] == "CredentialProof"][-1]["at"] = \
        body_of(cred, "CredentialChallenge")["expires_at"]
    assert verdict(in_window) is None          # inside the window: the identical retry
    assert V.refusal_effect("challenge_expired", {"record": "committed", "nonce_b": "spent"}) \
        == {"record": "committed", "nonce_b": "spent"}
    assert V.refusal_effect("challenge_expired", {"record": "challenged", "nonce_b": "unspent"}) \
        == {"record": "failed", "nonce_b": "spent"}


def test_activation_chronology_and_witness_binding():
    data = transcript("enrollment-activated-before-record-deadline-never-expires")
    early = dict(copy.deepcopy(data), activation_at=EV.plus(body_of(data, "EnrollChallenge")["broker_time"], -60))
    assert has_problem(early, "precedes the credential's issuance")
    last_answer = [m["body"] for m in data["messages"] if m["name"] == "EnrollStatusResponse"][-1]
    after = dict(copy.deepcopy(data), activation_at=EV.plus(last_answer["broker_time"], 0))
    assert has_problem(after, "must precede the record deadline") or has_problem(after, "before `activation_at`")
    matrix = transcript(MATRIX)
    by_id = {}
    for path in (V.REPO_ROOT / "conformance" / "fixtures").glob("*.json"):
        loaded = json.loads(path.read_text(encoding="utf-8"))
        by_id[loaded["id"]] = loaded
    assert V.refusal_matrix_witness_problems(matrix, by_id) == []
    swapped = copy.deepcopy(matrix)
    swapped["rows"][1]["witness"] = "enrollment-direct-commit-after-attestation-expiry-rejected"
    assert any("does not declare this row's defects" in e
               for e in V.refusal_matrix_witness_problems(swapped, by_id))
    # a witness cannot claim a defect its messages do not exhibit
    liar = copy.deepcopy(transcript("enrollment-direct-commit-after-attestation-expiry-rejected"))
    liar["refusal"]["defects"] = ["authority_invalid", "session_mismatch"]
    assert has_problem(liar, "no message answers a nonce on another connection")
    lie2 = copy.deepcopy(transcript("enrollment-direct-commit-after-attestation-expiry-rejected"))
    lie2["refusal"]["defects"] = ["authority_invalid", "proof_replayed"]
    assert has_problem(lie2, "no nonce pair is presented twice")


# --- Enrollment records: delivery, first proof and approval at the deadline ---

def _revoked(rows):
    return [dict(row, state="revoked") for row in rows]


def test_the_result_delivery_fence_is_per_poll_not_per_final_state():
    base = transcript("enrollment-status-poll-at-record-deadline-answers-expired")
    assert problems(base) == [] and verdict(base) is None
    # the FIRST poll still delivers a committed result: under a suspended or retired
    # pin it is refused whatever state the walk ends in
    for state in ("suspended", "retired"):
        data = copy.deepcopy(base)
        snap = EV.pin(key=EV.KEYS["candidate"], key_epoch=2, state=state)
        data.update(pin_before=snap, pin_after=copy.deepcopy(snap),
                    credentials_before=_revoked(base["credentials_before"]),
                    credentials_after=_revoked(base["credentials_after"]))
        assert verdict(data) == ("actor_retired" if state == "retired" else "principal_suspended")
        assert problems(data), state
    # a genuinely state-only expired poll stays unfenced
    for state in ("suspended", "retired"):
        assert verdict(transcript(f"enrollment-status-poll-expired-answer-while-{state}")) is None


def test_lost_result_expiry_revokes_the_records_own_credential_only():
    fid = "enrollment-status-poll-lost-result-expiry-revokes-own-credential"
    data = transcript(fid)
    assert problems(data) == []
    assert not any(m["name"] in ("EnrollResult",) or "result" in m["body"] for m in data["messages"])
    own = data["record_credential_id"]
    kept = copy.deepcopy(data)
    kept["credentials_after"] = copy.deepcopy(kept["credentials_before"])
    assert has_problem(kept, "credentials_after is not the ledger")
    others = copy.deepcopy(data)
    others["credentials_after"] = _revoked(others["credentials_after"])
    assert has_problem(others, "credentials_after is not the ledger")
    anonymous = copy.deepcopy(data)
    del anonymous["record_credential_id"]
    assert has_problem(anonymous, "record_credential_id")
    stray = dict(copy.deepcopy(data), record_credential_id="01JADZZZZZZZZZZZZZZZZZZZZZ")
    assert has_problem(stray, "names no row of the credential ledger")
    assert own in {row["credential_id"] for row in data["credentials_before"]}
    # a delivered result must name the same credential
    delivered = transcript("enrollment-status-poll-at-record-deadline-answers-expired")
    delivered["record_credential_id"] = EV.CRED_B
    assert has_problem(delivered, "record_credential_id is the credential the record's commit issued")


def _first_proof_at(seconds):
    data = copy.deepcopy(transcript(
        "enrollment-first-proof-after-record-deadline-challenge-expired-rejected"))
    [m for m in data["messages"] if m["name"] == "EnrollProof"][-1]["at"] = \
        EV.plus(EV.BROKER_TIME, seconds)
    return data


def test_the_record_deadline_is_checked_before_the_first_proof_commits():
    data = transcript("enrollment-first-proof-after-record-deadline-challenge-expired-rejected")
    assert problems(data) == [] and verdict(data) == "challenge_expired"
    chal = body_of(data, "EnrollChallenge")
    proof_at = [m for m in data["messages"] if m["name"] == "EnrollProof"][-1]["at"]
    # the nonce is live: only the RECORD clock refuses
    assert V._exact(proof_at) < V._exact(chal["expires_at"])
    assert V._exact(proof_at) > V._exact(data["record_expires_at"])
    # t = D is the expired side; one millisecond before it the record is live
    assert verdict(_first_proof_at(1)) == "challenge_expired"
    assert verdict(_first_proof_at(0.999)) is None
    # a refusal writes no pin, charges no token and issues no credential
    issued = copy.deepcopy(data)
    issued["credentials_after"] = [EV.credential(EV.CRED_A, EV.HOST_ID)]
    assert problems(issued)
    failed = dict(copy.deepcopy(data), states=["challenged", "proof_received", "failed"])
    assert has_problem(failed, "ends at 'expired'")


def test_the_same_proof_commits_before_the_deadline_and_a_commit_that_began_earlier_finishes():
    happy = copy.deepcopy(transcript("enrollment-token-happy-path"))
    happy.update(enrollment_expiry=1, record_expires_at=EV.plus(EV.BROKER_TIME, 1))
    [m for m in happy["messages"] if m["name"] == "EnrollProof"][-1]["at"] = \
        EV.plus(EV.BROKER_TIME, 2)
    late = EV.enroll_result(enrollment_id=body_of(happy, "EnrollResult")["enrollment_id"],
                            actor_id=EV.ACTOR_ID, host_id=EV.HOST_ID, credential_id=EV.CRED_A,
                            pinned_at=EV.plus(EV.BROKER_TIME, 2))
    [m for m in happy["messages"] if m["name"] == "EnrollResult"][-1]["body"] = late
    # proof and commit both after D -> not an accept
    assert verdict(happy) == "challenge_expired" and problems(happy)
    assert has_problem(happy, "recomputed outcome is challenge_expired")
    # a COMMITTING record whose proof was processed before D finishes after it
    redrive = copy.deepcopy(happy)
    [m for m in redrive["messages"] if m["name"] == "EnrollProof"][-1]["at"] = EV.BROKER_TIME
    [m for m in redrive["messages"] if m["name"] == "EnrollResult"][-1]["body"] = late
    assert verdict(redrive) is None
    assert has_problem(redrive, "committed at or after the record deadline")
    redrive["crash_after"] = "committing"
    assert not has_problem(redrive, "committed at or after the record deadline")


def test_an_approval_at_or_after_the_deadline_commits_nothing():
    data = transcript("enrollment-approval-at-record-deadline-commits-nothing")
    assert problems(data) == [] and verdict(data) is None
    assert data["credentials_before"] == data["credentials_after"] == []
    decision = [m for m in data["messages"] if m["name"] == "enrollment.decision"][-1]
    assert V._exact(decision["at"]) == V._exact(data["record_expires_at"])
    approved = dict(copy.deepcopy(data),
                    states=["challenged", "proof_received", "pending", "approved", "expired"])
    assert has_problem(approved, "applied at or after the record deadline")
    # the approval strictly BEFORE D is a different story: it may approve
    early = copy.deepcopy(data)
    [m for m in early["messages"] if m["name"] == "enrollment.decision"][-1]["at"] = \
        EV.plus(EV.ENROLLMENT_EXPIRES, -1)
    early["states"] = ["challenged", "proof_received", "pending", "approved", "expired"]
    assert not has_problem(early, "applied at or after the record deadline")


def test_a_refused_poll_preserves_an_already_terminal_record():
    fid = "enrollment-status-poll-refused-on-expired-record-preserves-it"
    data = transcript(fid)
    assert problems(data) == [] and verdict(data) == "challenge_expired"
    assert data["states"][-1] == "expired" and data["pin_after"] == data["pin_before"]
    # a refusal cannot be the transition: observed before D, the record was not expired
    early = copy.deepcopy(data)
    [m for m in early["messages"] if m["name"] == "EnrollStatus"][-1]["at"] = \
        EV.plus(EV.ENROLLMENT_EXPIRES, -1)
    assert any("a refusal writes nothing" in e for e in
               V._preserved_terminal_problems(early, {}, "challenge_expired"))
    assert V._preserved_terminal_problems(data, {}, "challenge_expired") == []
    # every terminal state a pure status-poll transcript may preserve
    for terminal in ("rejected", "failed", "activated"):
        poll_only = {"messages": data["messages"], "states": ["challenged", terminal]}
        assert V._preserved_terminal_problems(poll_only, {}, "status_replayed") == [], terminal
    # ... and nothing that can move the record may share the transcript
    for writer in ("EnrollProof", "EnrollPending", "enrollment.decision"):
        moving = {"messages": data["messages"] + [{"name": writer, "body": {}}],
                  "states": ["challenged", "rejected"]}
        assert V._preserved_terminal_problems(moving, {}, "proof_invalid"), writer


def test_each_presentation_is_judged_to_the_millisecond_against_its_nonce_window():
    late = transcript("enrollment-replay-after-challenge-window-challenge-expired-rejected")
    expires = body_of(late, "EnrollChallenge")["expires_at"]
    for plus, expected in ((0, "proof_replayed"), (0.001, "challenge_expired"),
                           (1, "challenge_expired")):
        data = copy.deepcopy(late)
        [m for m in data["messages"] if m["name"] == "EnrollProof"][-1]["at"] = EV.plus(expires, plus)
        assert verdict(data) == expected, plus
    cred = transcript("credential-reissue-replay-after-challenge-window-challenge-expired-rejected")
    expires = body_of(cred, "CredentialChallenge")["expires_at"]
    for plus, expected in ((0, None), (0.001, "challenge_expired")):
        data = copy.deepcopy(cred)
        [m for m in data["messages"] if m["name"] == "CredentialProof"][-1]["at"] = EV.plus(expires, plus)
        assert verdict(data) == expected, plus


# --- Enrollment records: whose credential expires, and spent nonces -----------

def test_expiry_revokes_only_a_credential_of_the_records_own_subject():
    data = transcript("enrollment-status-poll-lost-result-expiry-revokes-own-credential")
    assert problems(data) == []
    other = "01JADZOTHERAKM4P6R8S0V2W4X"
    own_row, second = data["credentials_before"]
    swapped = copy.deepcopy(data)
    swapped["record_credential_id"] = second["credential_id"]
    for key in ("credentials_before", "credentials_after"):
        for row in swapped[key]:
            if row["credential_id"] == second["credential_id"]:
                row["actor_id"] = other
    for row in swapped["credentials_after"]:
        row["state"] = "revoked" if row["credential_id"] == second["credential_id"] else "active"
    assert has_problem(swapped, "not to the record's subject")
    # the foreign row is preserved, the record's actual credential is the one revoked
    assert [r["state"] for r in data["credentials_after"]] == ["revoked", "active"]
    retained = copy.deepcopy(data)
    retained["credentials_after"] = copy.deepcopy(retained["credentials_before"])
    assert has_problem(retained, "credentials_after is not the ledger")
    # the host binds too, when the record's host is known
    wrong_host = copy.deepcopy(transcript("enrollment-committed-unactivated-expires-at-record-deadline"))
    wrong_host["record_credential_id"] = wrong_host["credentials_after"][0]["credential_id"]
    for key in ("credentials_before", "credentials_after"):
        for row in wrong_host[key]:
            row["host_id"] = EV.HOST_ID_2
    assert has_problem(wrong_host, "is bound to host") or has_problem(wrong_host, "credentials_after")


def _after_activation_fixture(fid):
    data = transcript(fid)
    assert data["states"][-1] == "activated" and data["record_state_before"] == "activated"
    return data


def test_a_spent_nonce_refusal_preserves_an_activated_record_after_a_full_exchange():
    for fid, code in (("enrollment-replayed-proof-after-activation-rejected", "proof_replayed"),
                      ("enrollment-replay-with-invalid-signature-after-activation-proof-invalid-rejected",
                       "proof_invalid")):
        data = _after_activation_fixture(fid)
        assert problems(data) == [] and verdict(data) == code, fid
        assert V._exact(data["activation_at"]) < V._exact(
            [m for m in data["messages"] if m["name"] == "EnrollProof"][-1]["at"])
        # a refusal that is the transition is rejected
        undeclared = {k: v for k, v in data.items() if k != "record_state_before"}
        assert has_problem(undeclared, "unless the record was ALREADY terminal")
        extra = copy.deepcopy(data)
        extra["messages"].append(copy.deepcopy(
            [m for m in data["messages"] if m["name"] == "EnrollResult"][-1]))
        assert has_problem(extra, "follow the refused"), fid
        early = copy.deepcopy(data)
        early["activation_at"] = EV.plus(early["activation_at"], 60)
        assert has_problem(early, "before the record's `activation_at`") \
            or has_problem(early, "must precede"), fid
        silent = {k: v for k, v in data.items() if k != "activation_at"}
        assert problems(silent)
    # a FIRST proof refused fails the record: it cannot preserve a terminal one
    first = copy.deepcopy(_after_activation_fixture("enrollment-replayed-proof-after-activation-rejected"))
    proofs = [m for m in first["messages"] if m["name"] == "EnrollProof"]
    first["messages"] = [m for m in first["messages"] if m is not proofs[-1]]
    first["messages"].append(dict(proofs[0], at=proofs[-1]["at"]))
    first["messages"][-1]["body"] = copy.deepcopy(proofs[0]["body"])
    first["messages"][-1]["body"]["nonce_c"] = "A" * 22
    assert V._preserved_terminal_problems(first, {}, "proof_replayed")


def test_a_late_first_proof_consumes_its_nonce_and_a_sweep_alone_does_not():
    fid = "enrollment-first-proof-after-record-deadline-challenge-expired-rejected"
    data = transcript(fid)
    assert problems(data) == [] and data["nonce_effect"] == {"before": "unspent", "after": "spent"}
    assert data["states"] == ["challenged", "proof_received", "expired"]
    stays = dict(copy.deepcopy(data), nonce_effect={"before": "unspent", "after": "unspent"})
    assert has_problem(stays, "a received proof consumes it")
    # the sweep-only control: the same record, no proof presented, the nonce stays unspent
    sweep = copy.deepcopy(data)
    sweep["messages"] = [m for m in sweep["messages"] if m["name"] != "EnrollProof"]
    sweep.update(expected="accept", states=["challenged", "expired"],
                 nonce_effect={"before": "unspent", "after": "unspent"})
    del sweep["reject_reason"]
    assert not has_problem(sweep, "nonce_effect")
    spent = dict(sweep, nonce_effect={"before": "unspent", "after": "spent"})
    assert has_problem(spent, "never received the proof")
    # an already-spent replay is judged before the record clock and writes nothing
    done = copy.deepcopy(transcript("enrollment-token-happy-path"))
    done.update(enrollment_expiry=1, record_expires_at=EV.plus(EV.BROKER_TIME, 1))
    proof = [m for m in done["messages"] if m["name"] == "EnrollProof"][-1]
    done["messages"].append(dict(proof, at=EV.plus(EV.BROKER_TIME, 2)))
    assert verdict(done) == "proof_replayed"


# --- Enrollment records: refused polls and malformed times --------------------

def test_a_refused_poll_of_an_expired_record_validates_its_own_credential():
    """A refusal writes nothing, so it cannot revoke: the starting snapshot of an
    already-expired record must already hold its own credential revoked, bound to
    the record's subject and host (ExpiredHoldsNoLiveCredential)."""
    fid = "enrollment-status-poll-refused-on-expired-record-preserves-it"
    data = transcript(fid)
    assert problems(data) == []
    # a pinned (non-suspended) candidate snapshot, with
    # only the record's own credential row flipped to active, before and after
    pinned = copy.deepcopy(data)
    pb = pinned["pin_before"]
    pb.update(state="pinned", key=pb.pop("history_key"))
    del pb["history_epoch"]
    pinned["pin_after"] = copy.deepcopy(pinned["pin_before"])
    assert problems(pinned) == [], problems(pinned)       # the control: own credential revoked
    own = pinned["record_credential_id"]
    live = copy.deepcopy(pinned)
    for key in ("credentials_before", "credentials_after"):
        for row in live[key]:
            if row["credential_id"] == own:
                row["state"] = "active"
    assert has_problem(live, "ExpiredHoldsNoLiveCredential")
    # the refusal still writes nothing: it does not get to perform the revocation
    revoking = copy.deepcopy(live)
    for row in revoking["credentials_after"]:
        if row["credential_id"] == own:
            row["state"] = "revoked"
    assert has_problem(revoking, "issues and revokes nothing")
    # another host's live credential is preserved, not flagged
    other = copy.deepcopy(pinned)
    extra = {"credential_id": "01JADZCRDB0000000000000000", "actor_id": other["pin_before"]["actor_id"],
             "host_id": "01JADZH0STBKM4P6R8S0V2W4XR", "state": "active"}
    for key in ("credentials_before", "credentials_after"):
        other[key].append(dict(extra))
    assert problems(other) == [], problems(other)
    # the record's credential must exist, and belong to the record's subject and host
    missing = copy.deepcopy(pinned)
    missing["record_credential_id"] = "01JADZCRDZ0000000000000000"
    assert has_problem(missing, "names no row")
    foreign = copy.deepcopy(pinned)
    for key in ("credentials_before", "credentials_after"):
        for row in foreign[key]:
            if row["credential_id"] == own:
                row["actor_id"] = "01JADZOTHERAKM4P6R8S0V2W4X"
    assert has_problem(foreign, "not to the record's subject")
    unstated = copy.deepcopy(pinned)
    del unstated["record_credential_id"]
    assert problems(unstated)
    # a pre-commit expiry never issued a credential: no own credential is owed
    for walk in (["challenged", "expired"], ["challenged", "proof_received", "pending", "expired"]):
        pre = copy.deepcopy(data)
        pre["states"] = list(walk)
        del pre["record_credential_id"]
        for key in ("pin_before", "pin_after"):
            pre.pop(key, None)
        pre["credentials_before"] = []
        pre["credentials_after"] = []
        assert not has_problem(pre, "record_credential_id"), problems(pre)
        assert not has_problem(pre, "ExpiredHoldsNoLiveCredential"), problems(pre)


def test_a_malformed_issuance_time_is_a_problem_not_a_crash():
    data = transcript("enrollment-activated-before-record-deadline-never-expires")
    assert problems(data) == []
    bad = copy.deepcopy(data)
    for message in bad["messages"]:
        if message["name"] == "EnrollResult":
            message["body"] = EV.resigned("broker", message["body"], field="broker_sig",
                                          pinned_at="bad")
    assert problems(bad)       # reported, not raised


# --- The bridge-recovery shape is recomputed, not trusted ------

def _recovery(name):
    return copy.deepcopy(bridge_fixture(name))


def _step(fx, op, nth=0):
    return [s for s in fx["steps"] if s["op"] == op][nth]


def test_recovery_fixtures_validate():
    for name in ("ingress-recovery-drop-reference-trace", "ingress-recovery-release-fact-source-time",
                 "ingress-recovery-release-fact-bridge-time", "ingress-recovery-release-intent-source-time",
                 "ingress-recovery-release-intent-bridge-time", "ingress-recovery-release-crash-before-commit",
                 "ingress-recovery-expire-refused-while-replacement-live",
                 "ingress-recovery-expire-refused-within-drop-horizon",
                 "ingress-recovery-release-with-causation-id-rejected",
                 "ingress-recovery-release-fresh-producer-time-rejected",
                 "ingress-recovery-history-purge-after-expiry",
                 "ingress-recovery-history-purge-refused-before-expiry",
                 "ingress-recovery-history-purge-refused-live-replacement",
                 "ingress-recovery-history-purge-refused-mid-chain",
                 "ingress-recovery-history-purge-release-chain",
                 "ingress-recovery-history-purge-crash-before-commit",
                 "ingress-recovery-history-bound-accounting",
                 "ingress-recovery-history-purge-two-invocations",
                 "ingress-recovery-rejected-purge-original", "ingress-recovery-rejected-purge-successor",
                 "ingress-recovery-rejected-purge-two-hop", "ingress-recovery-compaction-ignores-unrelated-purge",
                 "ingress-recovery-resequence-drop-retains-history"):
        assert V.validate_bridge_recovery(_recovery(name)) == [], name


def test_recovery_retry_before_expiry_answers_the_original_ids():
    fx = _recovery("ingress-recovery-release-fact-source-time")
    # Naming the replacement in the retry answer is not the contract.
    retry = [s for s in fx["steps"] if s["op"] == "arrive"][2]
    retry["response"]["body"]["event_id"] = _step(fx, "release")["replacement"]["event_id"]
    assert any("event_id" in e for e in V.validate_bridge_recovery(fx))
    # Nor is a fresh admission while the mapping is live.
    fx = _recovery("ingress-recovery-drop-reference-trace")
    retry = [s for s in fx["steps"] if s["op"] == "arrive"][2]
    retry["response"] = {"status": 201, "body": {"event_id": "01JB0QRNTN00000000000000E9",
                                                  "status": "admitted", "queued_at": retry["at"]}}
    assert V.validate_bridge_recovery(fx)


def test_recovery_release_never_writes_the_mapping_and_links_the_replacement():
    fx = _recovery("ingress-recovery-release-fact-source-time")
    rel = _step(fx, "release")
    rel["durable"]["mapping"][0]["event_id"] = rel["replacement"]["event_id"]
    assert any("durable.mapping" in e for e in V.validate_bridge_recovery(fx))
    fx = _recovery("ingress-recovery-release-fact-source-time")
    rel = _step(fx, "release")
    del rel["durable"]["outbox"][0]["released_as"]
    assert any("durable.outbox" in e for e in V.validate_bridge_recovery(fx))


def test_recovery_replacement_copies_the_held_event():
    # A time-less payload passes the lift rule with any producer_time, so only
    # the copy rule catches a release that mints a fresh one.
    fx = _recovery("ingress-recovery-release-fact-bridge-time")
    _step(fx, "release")["replacement"]["producer_time"] = "2026-10-21T08:00:00Z"
    assert any("'producer_time' differs" in e for e in V.validate_bridge_recovery(fx))
    fx = _recovery("ingress-recovery-release-fact-source-time")
    _step(fx, "release")["replacement"]["producer_seq"] = 5
    assert any("next producer_seq" in e for e in V.validate_bridge_recovery(fx))
    fx = _recovery("ingress-recovery-release-fact-source-time")
    _step(fx, "release")["replacement"]["stream_epoch"] = 1
    assert any("CURRENT stream and epoch" in e for e in V.validate_bridge_recovery(fx))


def test_recovery_expiry_eligibility_is_recomputed():
    # Compacting the replacement first makes the refused expiry legal, so the
    # fixture's transition-invalid claim no longer holds.
    fx = _recovery("ingress-recovery-expire-refused-while-replacement-live")
    exp = fx["steps"].pop()
    fx["steps"].append({"op": "ack_compact", "at": exp["at"], "event_id": "01JB0QRNTN00000000000000R1",
                        "durable": {"outbox": [exp["durable"]["outbox"][0]], "mapping": exp["durable"]["mapping"]}})
    fx["steps"].append(dict(exp, durable={"outbox": [exp["durable"]["outbox"][0]], "mapping": []}))
    assert any("transition-valid" in e for e in V.validate_bridge_recovery(fx))
    # An expiry inside the horizon after a drop is refused even in a valid walk.
    fx = _recovery("ingress-recovery-drop-reference-trace")
    _step(fx, "expire")["at"] = "2026-10-23T08:00:00Z"
    assert V.validate_bridge_recovery(fx)
    # Quarantine keeps the mapping: expiring it while the row is quarantined is refused.
    fx = _recovery("ingress-recovery-drop-reference-trace")
    fx["steps"][2:] = [{"op": "expire", "at": "2026-12-01T00:00:00Z", "source": "https://hooks.example.test/hooks/gitlab",
                        "id": "gl-pipeline-q29", "durable": fx["steps"][1]["durable"]}]
    fx["expected"] = "transition-invalid"
    assert V.validate_bridge_recovery(fx) == []


def test_recovery_rejects_are_typed_and_crash_writes_nothing():
    fx = _recovery("ingress-recovery-release-with-causation-id-rejected")
    fx["reject_reason"] = "lift_inconsistent"
    assert any("matches none" in e for e in V.validate_bridge_recovery(fx))
    fx = _recovery("ingress-recovery-release-crash-before-commit")
    _step(fx, "release")["durable"] = _step(fx, "release", 1)["durable"]
    assert any("durable.outbox" in e for e in V.validate_bridge_recovery(fx))


# --- History rows, their purge and the bound -------------------

def test_rejected_purge_audits_only_removed_rows_and_is_atomic():
    fx = _recovery("ingress-recovery-rejected-purge-two-hop")
    idx = next(i for i, s in enumerate(fx["steps"]) if s["op"] == "purge_rejected")
    fx["steps"] = fx["steps"][:idx + 1]
    step = fx["steps"][-1]
    step["durable"]["purge_audit"][0]["event_ids"] = list(step["event_ids"]) + ["unrelated"]
    assert any("durable.purge_audit" in e for e in V.validate_bridge_recovery(fx))
    # The targeted rejected row and all history bytes survive a pre-commit crash.
    step["crash_after"] = "before_commit"
    step["durable"] = copy.deepcopy(fx["steps"][-2]["durable"])
    assert V.validate_bridge_recovery(fx) == []
    # An unfiltered purge declares its affected set; the declared list cannot
    # add a history row or omit one of several rejected rows.
    del step["crash_after"]
    step["event_ids"].append(_step(fx, "release")["event_id"])
    assert any("every rejected row" in e for e in V.validate_bridge_recovery(fx))
    state = {"rows": {"a": {"state": "rejected"}, "b": {"state": "rejected"}}, "audit": []}
    step["event_ids"] = ["a"]
    errors = []
    assert V._recovery_purge(state, step, "purge", errors)[0] == "error"
    assert any("every rejected row" in e for e in errors)
    assert set(state["rows"]) == {"a", "b"} and not state["audit"]


def test_rejected_purge_floor_applies_to_exact_chain_and_instant():
    # Move the sweep from just before the purge horizon to its boundary while
    # still claiming refusal. Exercise the original, a successor, and two hops.
    for variant in ("original", "successor", "two-hop"):
        fx = _recovery("ingress-recovery-rejected-purge-" + variant)
        idx = next(i for i, s in enumerate(fx["steps"]) if s["op"] == "expire")
        boundary = next(s["at"] for s in fx["steps"][idx + 1:] if s["at"] > fx["steps"][idx]["at"])
        fx["steps"] = fx["steps"][:idx + 1]
        fx["steps"][-1]["at"] = boundary
        assert any("declared refusal" in e for e in V.validate_bridge_recovery(fx)), variant
    # Purging another key cannot extend the horizon of an acknowledged, compacted row.
    fx = _recovery("ingress-recovery-compaction-ignores-unrelated-purge")
    _step(fx, "expire", 1)["refused"] = True
    assert any("declared refusal" in e for e in V.validate_bridge_recovery(fx))


def test_recovery_refusals_require_real_targets():
    fx = _recovery("ingress-recovery-rejected-purge-successor")
    _step(fx, "expire")["id"] = "other"
    assert any("existing mapping" in e for e in V.validate_bridge_recovery(fx))
    fx = _recovery("ingress-recovery-rejected-purge-two-hop")
    _step(fx, "purge_history")["event_ids"] = ["absent-row"]
    assert any("existing history rows" in e for e in V.validate_bridge_recovery(fx))


def test_blocked_head_stops_drain_and_requires_resequencing():
    # Two arrivals in the same epoch; the first row is blocked while the
    # second remains queued behind it. No outcome for that successor is legal.
    fx = _recovery("ingress-recovery-compaction-ignores-unrelated-purge")
    first, _, second = fx["steps"][:3]
    head = first["durable"]["outbox"][0]
    later = second["durable"]["outbox"][0]["event_id"]
    second["durable"]["outbox"].append(copy.deepcopy(head))
    second["durable"]["outbox_bytes"] += first["durable"]["outbox_bytes"]
    after = copy.deepcopy(second["durable"])
    next(r for r in after["outbox"] if r["event_id"] == head["event_id"])["state"] = "blocked"
    block = {"op": "block", "at": second["at"], "event_id": head["event_id"], "durable": after}
    fx["expected"] = "transition-invalid"
    for action in ({"op": "rebaseline", "stream_epoch": 2, "quarantined": [later]},
                   {"op": "ack_compact", "event_id": later}, {"op": "reject", "event_id": later},
                   {"op": "block", "event_id": later}):
        fx["steps"] = [first, second, block, {**action, "at": block["at"], "durable": after}]
        assert V.validate_bridge_recovery(fx) == [], action


def test_resequence_drop_preserves_disposition_and_opens_next_epoch():
    fx = _recovery("ingress-recovery-resequence-drop-retains-history")
    step = _step(fx, "resequence_drop")
    step["durable"]["outbox"][0].pop("disposed_by")
    assert any("durable.outbox" in e for e in V.validate_bridge_recovery(fx))
    fx = _recovery("ingress-recovery-resequence-drop-retains-history")
    _step(fx, "resequence_drop")["stream_epoch"] += 1
    assert any("next stream_epoch" in e for e in V.validate_bridge_recovery(fx))


def test_history_purge_requires_actual_expiry_not_elapsed_time():
    # Claiming the refused purge succeeds is caught: the mapping row still exists.
    fx = _recovery("ingress-recovery-history-purge-refused-before-expiry")
    fx["expected"] = "transition-valid"
    assert any("transition-invalid" in e for e in V.validate_bridge_recovery(fx))
    # Purging mid-chain while the mapping lives is refused even though the row's own chain is settled.
    fx = _recovery("ingress-recovery-history-purge-refused-mid-chain")
    fx["expected"] = "transition-valid"
    assert any("live mapping row" in e for e in V.validate_bridge_recovery(fx))


def test_history_purge_commits_its_audit_with_the_deletion():
    fx = _recovery("ingress-recovery-history-purge-after-expiry")
    # A purge whose rows vanish without the audit record is not the contract.
    del _step(fx, "purge_history")["durable"]["purge_audit"]
    assert any("purge_audit" in e for e in V.validate_bridge_recovery(fx))
    # The audit keeps the disposing operator's identity.
    fx = _recovery("ingress-recovery-history-purge-after-expiry")
    _step(fx, "purge_history")["durable"]["purge_audit"][0]["dispositions"][0]["disposed_by"] = "someone-else"
    assert any("purge_audit" in e for e in V.validate_bridge_recovery(fx))
    # The audit outlives the purge: a later step must still state it.
    fx = _recovery("ingress-recovery-history-purge-after-expiry")
    del fx["steps"][-1]["durable"]["purge_audit"]
    assert any("purge_audit" in e for e in V.validate_bridge_recovery(fx))
    # A crash before the commit removes nothing and audits nothing.
    fx = _recovery("ingress-recovery-history-purge-crash-before-commit")
    _step(fx, "purge_history")["durable"] = _step(fx, "purge_history", 1)["durable"]
    assert any("durable" in e for e in V.validate_bridge_recovery(fx))


def test_purge_audit_is_append_only_across_invocations():
    # The second purge appends its own record; a fixture that drops the first fails.
    fx = _recovery("ingress-recovery-history-purge-two-invocations")
    last = fx["steps"][-1]["durable"]
    assert len(last["purge_audit"]) == 2
    last["purge_audit"] = last["purge_audit"][1:]
    assert any("purge_audit" in e for e in V.validate_bridge_recovery(fx))
    # And it cannot rewrite the first record.
    fx = _recovery("ingress-recovery-history-purge-two-invocations")
    fx["steps"][-1]["durable"]["purge_audit"][0]["rows_removed"] = 2
    assert any("purge_audit" in e for e in V.validate_bridge_recovery(fx))


def test_disposition_records_the_operator():
    fx = _recovery("ingress-recovery-drop-reference-trace")
    del _step(fx, "drop")["operator"]
    assert any("operator's identity" in e for e in V.validate_bridge_recovery(fx))
    fx = _recovery("ingress-recovery-release-fact-source-time")
    _step(fx, "release")["durable"]["outbox"][0].pop("disposed_by")
    assert any("durable.outbox" in e for e in V.validate_bridge_recovery(fx))


def test_history_rows_count_toward_the_bound():
    fx = _recovery("ingress-recovery-history-bound-accounting")
    # A history row's bytes are in the operand: claiming they are not is caught.
    _step(fx, "drop")["durable"]["outbox_bytes"] = 0
    assert any("outbox_bytes" in e for e in V.validate_bridge_recovery(fx))
    # The exact bound is accepted; one byte less and the final admission is refused.
    fx = _recovery("ingress-recovery-history-bound-accounting")
    fx["outbox_max_bytes"] -= 1
    assert any("outbox_full" in e for e in V.validate_bridge_recovery(fx))



def test_refused_arrival_bytes_come_from_validated_envelopes():
    # A refusal cannot be manufactured by declaring bytes. At the exact bound the first
    # arrival fits, so a fixture claiming outbox_full for it fails.
    fx = _recovery("ingress-recovery-history-bound-accounting")
    first = fx["steps"][0]
    fx["steps"] = [dict(first, projected=first.pop("admitted"),
                        response={"status": 503, "body": {"error": "outbox_full"}},
                        durable={"outbox": [], "mapping": [], "outbox_bytes": 0})]
    fx["steps"][0].pop("admitted", None)
    assert any("outbox_full" in e or "projected" in e for e in V.validate_bridge_recovery(fx))
    # An inflated projected envelope is not the arrival's envelope: its payload is checked.
    fx = _recovery("ingress-recovery-history-bound-accounting")
    refused = [s for s in fx["steps"] if s.get("response", {}).get("status") == 503][0]
    refused["projected"][0]["payload"]["data"]["padding"] = "x" * 4096
    assert any("projected" in e and "payload" in e for e in V.validate_bridge_recovery(fx))
    # A refusal without its envelopes states nothing the validator can check.
    fx = _recovery("ingress-recovery-history-bound-accounting")
    refused = [s for s in fx["steps"] if s.get("response", {}).get("status") == 503][0]
    del refused["projected"]
    assert any("`projected`" in e for e in V.validate_bridge_recovery(fx))
    # `projected` on an arrival that commits is refused too.
    fx = _recovery("ingress-recovery-history-bound-accounting")
    fx["steps"][-1]["projected"] = fx["steps"][-1]["admitted"]
    assert any("never both" in e for e in V.validate_bridge_recovery(fx))


def test_recovery_shape_never_raises_on_malformed_json():
    for bad in (None, 1, "x", [], {}, {"steps": [None, 1, {"op": "nope", "at": "x"}]}):
        assert isinstance(V.validate_bridge_recovery(bad if isinstance(bad, dict) else {"steps": bad}), list)
    fx = _recovery("ingress-recovery-drop-reference-trace")
    fx["steps"] = [{"op": op, "at": "2026-09-07T09:14:02.480Z", "event_id": [1], "replacement": {"a": 1},
                    "request": {"body": [1, "x"]}, "durable": None} for op in sorted(V.RECOVERY_OPS)]
    assert isinstance(V.validate_bridge_recovery(fx), list)


def _set_pipeline_id(node, value):
    """Every `pipeline_id` in a fixture tree set to `value` (requests, admissions, replacements)."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "pipeline_id":
                node[k] = value
            else:
                _set_pipeline_id(v, value)
    elif isinstance(node, list):
        for v in node:
            _set_pipeline_id(v, value)


def test_recovery_copy_rule_is_json_type_aware():
    # Python `==` treats
    # true as 1 and false as 0, so the copy rule compares JCS bytes instead.
    for number, boolean in ((1, True), (0, False)):
        fx = _recovery("ingress-recovery-release-fact-source-time")
        _set_pipeline_id(fx, number)
        assert V.validate_bridge_recovery(fx) == [], number          # an exact copy stays valid
        _step(fx, "release")["replacement"]["payload"]["data"]["pipeline_id"] = boolean
        assert any("'payload' differs" in e for e in V.validate_bridge_recovery(fx)), boolean
    # Presence counts too: an absent member is not a copied one.
    fx = _recovery("ingress-recovery-release-fact-source-time")
    del _step(fx, "release")["replacement"]["context"]["service_version"]
    assert any("'context' differs" in e for e in V.validate_bridge_recovery(fx))


def test_recovery_snapshot_carries_the_durable_audit_fields():
    # The retained held row stores the operator's note and the disposition time.
    for name, op in (("ingress-recovery-drop-reference-trace", "drop"),
                     ("ingress-recovery-release-fact-source-time", "release")):
        fx = _recovery(name)
        row = _step(fx, op)["durable"]["outbox"][0]
        assert row["audit_note"] and row["disposed_at"] == _step(fx, op)["at"]
        del row["audit_note"]
        assert any("durable.outbox" in e for e in V.validate_bridge_recovery(fx)), name
        fx = _recovery(name)
        _step(fx, op)["durable"]["outbox"][0]["disposed_at"] = "2026-10-21T09:00:00Z"
        assert any("durable.outbox" in e for e in V.validate_bridge_recovery(fx)), name
        fx = _recovery(name)
        _step(fx, op)["note"] = "a different note than the row stores"
        assert any("durable.outbox" in e for e in V.validate_bridge_recovery(fx)), name
    # Before the commit neither field exists: the crashed release left the row quarantined.
    fx = _recovery("ingress-recovery-release-crash-before-commit")
    crashed = _step(fx, "release")["durable"]["outbox"][0]
    assert "audit_note" not in crashed and "disposed_at" not in crashed
    crashed.update(audit_note="operator: deliver the held event", disposed_at=_step(fx, "release")["at"])
    assert any("durable.outbox" in e for e in V.validate_bridge_recovery(fx))
# --- The receipt cut, the typed ack recipient, the broker outbox bound -------------


def _fx28(fid):
    return _json.loads((V.REPO_ROOT / "conformance" / "fixtures" / f"{fid}.json").read_text(encoding="utf-8"))


def _ack28(**payload_over):
    ev = copy.deepcopy(_fx28("event-schema-ack-recipient-valid")["input"])
    ev["payload"].update(payload_over)
    return ev


def test_the_ack_recipient_member_rules():
    """event-schemas.md `ack`: a CLOSED `recipient {principal, host_id?}`, valid only on the two
    recipient rungs, an additive `schema_minor >= 1` member (PROTOCOL.md §6.2, §19)."""
    ev = _ack28()
    assert V.validate_event(ev) == []
    assert V.validate_event(_fx28("event-schema-ack-recipient-host-valid")["input"]) == []
    # an ack WITHOUT the member is still a v1.0 ack: nothing about it changes
    plain = _fx28("event-schema-ack-valid")["input"]
    assert V.validate_event(plain) == []
    assert any("closed object" in e for e in V.validate_event(_ack28(recipient={"principal": ev["payload"]["recipient"]["principal"], "x": 1})))
    assert any("principal is required" in e for e in V.validate_event(_ack28(recipient={})))
    assert any("not an object" in e or "must be an object" in e for e in V.validate_event(_ack28(recipient="agentB")))
    assert any("host_id must be a ULID" in e for e in V.validate_event(
        _ack28(recipient={"principal": ev["payload"]["recipient"]["principal"], "host_id": "h"})))
    assert any("valid only on delivered or processed" in e for e in V.validate_event(_ack28(state="completed")))
    old = copy.deepcopy(ev)
    old["schema_minor"] = 0
    assert any("requires schema_minor >= 1" in e for e in V.validate_event(old))


def test_the_receipt_cut_and_the_outbox_bound_are_recomputed():
    """A delivery-trace states nothing the validator does not recompute (REFERENCE.md §7.4, §12.1)."""
    ok = V.validate_delivery_trace
    names = ["delivery-ack-event-not-receipted", "delivery-mixed-batch-ack-event-not-receipted",
             "delivery-ack-event-at-full-outbox", "delivery-outbox-exact-bound",
             "delivery-outbox-refused-decision-leaves-state-unchanged",
             "delivery-outbox-emission-restores-capacity"]
    for name in names:
        assert ok(_fx28(name)) == [], name
    # the cut: a receipt claimed for the `ack`-event row is refused (and so is a receipt it was never owed)
    m = _fx28("delivery-mixed-batch-ack-event-not-receipted")
    m["steps"][0]["projected_bytes"]["receipt-1"] = 100
    assert any("exactly the rows that author a receipt" in e for e in ok(m))
    m = _fx28("delivery-ack-event-not-receipted")
    m["steps"][1]["receipts"] = [{"event": "receipt-1", "state": "processed", "producer_seq": 10, "bytes": 100,
                                  "recipient": m["rows"][0]["recipient"]}]
    assert any("never itself receipted" in e for e in ok(m))
    # an `ack` event is acknowledged even at the bound, never refused for room
    m = _fx28("delivery-ack-event-at-full-outbox")
    m["steps"][2]["outcome"] = "outbox_full"
    assert any("acknowledged like any other" in e for e in ok(m))
    # the exact boundary is accepted; one byte over is refused
    m = _fx28("delivery-outbox-exact-bound")
    m["bound_bytes"] = 999
    assert any("exceeds the bound" in e for e in ok(m))
    m = _fx28("delivery-outbox-exact-bound")
    m["steps"][1]["outcome"] = "answered"
    assert any("exceeds the bound" in e for e in ok(m))
    # the refusal payload is recomputed: size, bound and the OLDEST un-emitted producer_seq
    m = _fx28("delivery-outbox-refused-decision-leaves-state-unchanged")
    m["steps"][1]["refusal"]["oldest_producer_seq"] = 10
    assert any("outbox_full payload" in e for e in ok(m))
    # a refused decision changes nothing: not the rows, the cursor, the outbox, or the fetch ids
    for key, value in (("next_producer_seq", 12), ("outbox_bytes", 700), ("unemitted", [8]),
                       ("fetch_ids_used", ["fetch-1", "fetch-2"])):
        m = _fx28("delivery-outbox-refused-decision-leaves-state-unchanged")
        m["steps"][1]["after"][key] = value
        assert any(f"after.{key}" in e for e in ok(m)), key
    m = _fx28("delivery-outbox-refused-decision-leaves-state-unchanged")
    m["steps"][2]["after"]["rows"]["msg-1"] = "processed"
    assert any("after.rows" in e for e in ok(m))
    # a refused fetch leaves its fetch_id unused, so the identifier is selectable again; a used one is not
    m = _fx28("delivery-outbox-emission-restores-capacity")
    m["steps"][2]["fetch_id"] = "fetch-2"
    m["steps"][2]["after"]["fetch_ids_used"] = ["fetch-2"]
    assert ok(m) == []
    reuse = _fx28("delivery-outbox-exact-bound")
    reuse["steps"][1]["fetch_id"] = "fetch-1"
    assert any("already used" in e for e in ok(reuse))
    # emission releases capacity, and takes the OLDEST row
    m = _fx28("delivery-outbox-emission-restores-capacity")
    m["steps"][1]["producer_seq"] = 9
    assert any("OLDEST un-emitted" in e for e in ok(m))
    # the enrollment commit shares the bound
    m = _fx28("delivery-outbox-refused-decision-leaves-state-unchanged")
    m["steps"][3]["outcome"] = "committed"
    assert any("shares the bound" in e for e in ok(m))


def test_broadcast_receipts_are_read_from_the_emitted_payloads():
    """PROTOCOL.md §6.2: a producer reads each receipt as concerning only the recipient it names."""
    ok = V.validate_broadcast_receipts
    names = ["broadcast-receipts-group-recipients-distinguished",
             "broadcast-receipts-host-scoped-identities-distinguished",
             "broadcast-receipts-single-recipient-attribution-optional"]
    for name in names:
        assert ok(_fx28(name)) == [], name
    for name in ("broadcast-receipt-recipient-missing-group-rejected",
                 "broadcast-receipt-processed-claimed-for-uncovered-rejected",
                 "broadcast-receipt-host-id-missing-on-host-scope-rejected",
                 "broadcast-receipt-host-id-on-principal-wide-row-rejected"):
        assert ok(_fx28(name)) == [], name
    # an accepted fixture whose producer over-claims is refused (one recipient's receipt covering another)
    m = _fx28("broadcast-receipts-group-recipients-distinguished")
    m["producer_view"]["processed"].append({"principal": m["delivery_rows"][1]["principal"]})
    assert any("collapsed_broadcast_ack" in e for e in ok(m))
    # ... and so is one that under-claims: the view is exactly what the attributed receipts support
    m = _fx28("broadcast-receipts-group-recipients-distinguished")
    m["producer_view"]["delivered"].pop()
    assert any("exactly what the attributed receipts support" in e for e in ok(m))
    # dropping the recipient from a group receipt is refused; it is optional for a single-recipient delivery
    m = _fx28("broadcast-receipts-group-recipients-distinguished")
    del m["receipts"][0]["payload"]["recipient"]
    assert any("ack_recipient_required" in e for e in ok(m))
    # a receipt that names a recipient with no delivery row, and one for another event
    m = _fx28("broadcast-receipts-group-recipients-distinguished")
    m["receipts"][0]["payload"]["recipient"] = {"principal": "01JADZAGENTDKM4P6R8S0V2W4Z"}
    assert any("ack_recipient_unknown" in e for e in ok(m))
    m = _fx28("broadcast-receipts-group-recipients-distinguished")
    m["receipts"][0]["payload"]["acked_event_id"] = "01JADZ8Q2K7B9V6X0M3F5R8TZ9"
    assert any("ack_wrong_event" in e for e in ok(m))
    # a reject fixture must name the FIRST recomputed problem
    m = _fx28("broadcast-receipt-recipient-missing-group-rejected")
    m["reject_reason"] = "collapsed_broadcast_ack"
    assert any("not the first recomputed problem" in e for e in ok(m))
    # a host-keyed event is host-local: rows on two hosts cannot be one event's entitlement set
    m = _fx28("broadcast-receipts-host-scoped-identities-distinguished")
    m["delivery_rows"][1]["host_id"] = "01JADZH0STBKM4P6R8S0V2W4XS"
    assert any("host_broadcast_crosses_hosts" in e for e in ok(m))
    # the production requirement binds schema_minor >= 1; a legacy receipt is merely unattributed
    m = _fx28("broadcast-receipts-group-recipients-distinguished")
    for r in m["receipts"]:
        del r["payload"]["recipient"]
        r["schema_minor"] = 0
    m["producer_view"] = {"delivered": [], "processed": []}
    assert ok(m) == []
    m["producer_view"]["delivered"] = [{"principal": m["delivery_rows"][0]["principal"]}]
    assert any("collapsed_broadcast_ack" in e for e in ok(m))
    m = _fx28("broadcast-receipts-group-recipients-distinguished")
    del m["receipts"][0]["payload"]["recipient"]     # a minor-1 receipt omitting a required member
    assert any("ack_recipient_required" in e for e in ok(m))
    # unattributed receipts among several recipients cover none of them
    m = _fx28("broadcast-receipts-single-recipient-attribution-optional")
    m["delivery_rows"].append({"principal": "01JADZAGENTDKM4P6R8S0V2W4Z"})
    assert any("producer_view" in e for e in ok(m))



# --- key_epoch in a path-versioned v1.1 credential re-issuance ------

V11_FIXTURES = ("credential-reissue-v1-path-legacy-shapes-from-v11-broker",
                "credential-reissue-v11-client-falls-back-on-v10-broker",
                "credential-reissue-v11-extended-result-epoch-learned",
                "credential-reissue-v11-authority-revision-between-challenge-and-proof",
                "credential-reissue-v11-lost-result-retry-identical",
                "credential-reissue-v11-stale-result-does-not-lower-known-epoch",
                "credential-reissue-v11-refusal-is-final-no-fallback")


def _v11_result(data):
    return next(m for m in data["messages"] if m["name"] == "CredentialResult")


def test_the_v11_compatibility_matrix_validates_and_every_signature_verifies():
    for fid in V11_FIXTURES:
        assert problems(transcript(fid)) == [], fid
    # `make check-signatures` verifies the real signatures, the extended result's
    # key_epoch included (the broker signs the WHOLE message).
    assert EV.cmd_verify(open("/dev/null", "w")) == []


def test_the_old_strict_reader_accepts_v1_path_bytes_and_rejects_the_extended_result():
    # cell 1: the v1.0 client's closed reader (the v1 shapes, unchanged) accepts every
    # message of the v1-path transcript from a v1.1 broker
    legacy = transcript("credential-reissue-v1-path-legacy-shapes-from-v11-broker")
    assert legacy["reissue_path"] == "v1"
    for entry in legacy["messages"]:
        assert V.enroll_message_problems(entry["name"], entry["body"]) == [], entry["name"]
    assert "key_epoch" not in _v11_result(legacy)["body"]
    # the extended result is NOT readable by that reader: the member is outside its closed
    # shape, which is why the extension needs a path of its own and not a minor bump
    extended = _v11_result(transcript("credential-reissue-v11-extended-result-epoch-learned"))
    assert any("key_epoch" in p and "closed" in p
               for p in V.enroll_message_problems("CredentialResult", extended["body"]))
    assert V.enroll_message_problems("CredentialResult", extended["body"], "v1.1") == []
    # a v1.1 broker never sends the extended shape on the v1 path
    on_v1 = copy.deepcopy(transcript("credential-reissue-v11-extended-result-epoch-learned"))
    on_v1["reissue_path"] = "v1"
    assert any("not part of the closed CredentialResult shape" in e for e in problems(on_v1))
    # and the v1.1 result without its REQUIRED member is a broken v1.1 result
    bare = copy.deepcopy(transcript("credential-reissue-v11-extended-result-epoch-learned"))
    del _v11_result(bare)["body"]["key_epoch"]
    assert any("missing member 'key_epoch'" in e for e in problems(bare))
    # the challenge carries no epoch on either path
    chal = copy.deepcopy(transcript("credential-reissue-v11-extended-result-epoch-learned"))
    next(m for m in chal["messages"] if m["name"] == "CredentialChallenge")["body"]["key_epoch"] = 2
    assert any("CredentialChallenge" in e and "key_epoch" in e for e in problems(chal))


def test_the_result_epoch_is_the_epoch_read_at_the_commit():
    # a result whose epoch is not the pin epoch at the commit is refused
    data = copy.deepcopy(transcript("credential-reissue-v11-extended-result-epoch-learned"))
    _v11_result(data)["body"]["key_epoch"] = 3
    assert any("not the pin epoch at the re-issuance commit" in e for e in problems(data))
    # an authority revision between the challenge and the proof: the epoch is the one the
    # COMMIT read (3), never the suspended snapshot of the challenge instant (2)
    between = copy.deepcopy(transcript(
        "credential-reissue-v11-authority-revision-between-challenge-and-proof"))
    assert between["pin_before"]["key_epoch"] == 2 and between["pin_at_commit"]["key_epoch"] == 3
    assert _v11_result(between)["body"]["key_epoch"] == 3
    stale = copy.deepcopy(between)
    _v11_result(stale)["body"]["key_epoch"] = 2
    assert any("not the pin epoch at the re-issuance commit" in e for e in problems(stale))
    # the revision moves the epoch forward, never back or in place
    same = copy.deepcopy(between)
    same["pin_at_commit"] = dict(same["pin_at_commit"], key_epoch=2)
    assert any("must be greater than pin_before.key_epoch" in e for e in problems(same))
    # ... and the pin at the commit is what the proof is judged against: with the
    # subject still suspended there, the refusal is principal_suspended, not an accept
    still = copy.deepcopy(between)
    still["pin_at_commit"] = EV.pin(key=EV.KEYS["candidate"], key_epoch=3, state="suspended")
    assert any("recomputed outcome is principal_suspended" in e for e in problems(still))
    # retirement is absorbing: no commit snapshot can follow a retired pin
    retired = copy.deepcopy(between)
    retired["pin_before"]["state"] = "retired"
    assert any("revises a RETIRED pin" in e for e in problems(retired))
    # a lost-result retry re-delivers the stored result byte for byte
    retry = transcript("credential-reissue-v11-lost-result-retry-identical")
    results = [m["body"] for m in retry["messages"] if m["name"] == "CredentialResult"]
    assert len(results) == 2 and results[0] == results[1] and results[0]["key_epoch"] == 3
    changed = copy.deepcopy(retry)
    [m for m in changed["messages"] if m["name"] == "CredentialResult"][-1]["body"]["key_epoch"] = 4
    assert any("two different results name the credential" in e for e in problems(changed))


def test_the_known_epoch_is_monotone_and_never_guessed():
    # a stale lower epoch does not lower the cache
    stale = copy.deepcopy(transcript("credential-reissue-v11-stale-result-does-not-lower-known-epoch"))
    assert stale["known_epoch_before"] == 4 and stale["known_epoch_after"] == 4
    assert _v11_result(stale)["body"]["key_epoch"] == 3
    lowered = dict(stale, known_epoch_after=3)
    assert any("known epoch after the exchange is 4" in e for e in problems(lowered))
    # a higher epoch is adopted; an unknown cache adopts the first one
    adopt = transcript("credential-reissue-v11-extended-result-epoch-learned")
    assert adopt["known_epoch_before"] is None and adopt["known_epoch_after"] == 2
    assert any("known epoch after the exchange is 2" in e
               for e in problems(dict(adopt, known_epoch_after=None)))
    # a v1.1 transcript states the outcome
    missing = {k: v for k, v in adopt.items() if k != "known_epoch_after"}
    assert any("states `known_epoch_after`" in e for e in problems(missing))
    # a refusal changes nothing
    refused = transcript("credential-reissue-v11-refusal-is-final-no-fallback")
    assert refused["known_epoch_before"] == refused["known_epoch_after"] == 1
    assert any("known epoch after the exchange is 1" in e
               for e in problems(dict(refused, known_epoch_after=2)))
    # the cache members belong to a v1.1 client's transcript only
    plain = dict(transcript("credential-reissue-revokes-previous"), known_epoch_before=2)
    assert any("belongs to a transcript on the v1.1 path" in e for e in problems(plain))


def test_only_404_or_405_triggers_the_v1_fallback_and_it_leaves_the_epoch_unknown():
    fallback = transcript("credential-reissue-v11-client-falls-back-on-v10-broker")
    assert fallback["v11_probe"] == {"status": 404} and fallback["reissue_path"] == "v1"
    assert fallback["known_epoch_before"] == 2 and fallback["known_epoch_after"] is None
    assert not any("key_epoch" in m["body"] for m in fallback["messages"])
    # 405 is the other fallback status; any other status is a refusal and is final
    assert problems(dict(fallback, v11_probe={"status": 405})) == []
    for status in (400, 401, 403, 409, 410, 500, 503):
        assert any("is FINAL" in e for e in problems(dict(fallback, v11_probe={"status": status}))), status
    # a v1 fallback leaves the epoch unknown: keeping the cached one is a guess
    assert any("known epoch after the exchange is None" in e
               for e in problems(dict(fallback, known_epoch_after=2)))
    # a v1.1-path transcript is the v1.1 exchange itself: no probe, no fallback after a refusal
    refused = transcript("credential-reissue-v11-refusal-is-final-no-fallback")
    assert refused["reissue_path"] == "v1.1" and refused["reject_reason"] == "principal_suspended"
    assert refused["messages"][-1]["name"] == "CredentialProof"
    assert any("v11_probe precedes a fallback" in e
               for e in problems(dict(refused, v11_probe={"status": 404})))
    # the members belong to a credential re-issuance
    enrollment = dict(transcript(), reissue_path="v1.1")
    assert any("belong to a credential re-issuance" in e for e in problems(enrollment))
    assert any("reissue_path" in e for e in problems(dict(fallback, reissue_path="v2")))


def test_a_malformed_key_epoch_is_message_malformed():
    good = {"key_epoch": 3}
    assert V.enroll_value_problems("CredentialResult", good) == []
    for bad in ("3", 0, -1, 3.0, True, None):
        assert V.enroll_value_problems("CredentialResult", {"key_epoch": bad}), bad


# --- The HTTP binding (PROTOCOL.md §22, HTTP-BINDING.md) ----------------
# Every response of an `http-exchange` fixture is recomputed; these tests
# tamper with real fixtures and require the validator to notice.

def http_fixture(name: str) -> dict:
    import json
    path = V.REPO_ROOT / "conformance" / "fixtures" / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def http_problems(data: dict) -> list[str]:
    return V.validate_http_exchange(data)


def test_http_corpus_fixtures_pass():
    for path in sorted((V.REPO_ROOT / "conformance" / "fixtures").glob("http-*.json")):
        data = http_fixture(path.stem)
        if data.get("shape") == V.HTTP_ENROLL_SHAPE:
            assert enroll_problems(data) == [], path.stem
        else:
            assert http_problems(data) == [], path.stem


def test_http_status_and_code_are_recomputed():
    data = http_fixture("http-submit-seq-gap")
    data["steps"][0]["response"]["status"] = 422
    assert any("the binding answers 409 seq_gap" in e for e in http_problems(data))
    data = http_fixture("http-submit-seq-gap")
    data["steps"][0]["response"]["body"]["error"] = "seq_stale"
    assert any("body" in e for e in http_problems(data))


def test_http_replay_of_a_carrier_ignores_the_minors_of_the_broker():
    """A repeat after a rollback of the broker gets the stored outcome, not a
    content refusal (PROTOCOL.md §19, TRZ-VER-004, TRZ-VER-007)."""
    good = http_fixture("http-submit-carrier-replay-after-rollback")
    assert good["envelopes"]["e"]["schema_minor"] == 99
    assert not http_problems(good)
    refused = copy.deepcopy(good)
    refused["steps"][0]["response"].update(status=422, body={
        "error": "type_not_allowed_for_kind", "phase": "B",
        "event_id": good["envelopes"]["e"]["event_id"], "replayed": False})
    assert http_problems(refused)


def test_http_exact_replay_cannot_be_claimed_fresh_or_with_other_values():
    data = http_fixture("http-submit-exact-replay-accepted")
    data["steps"][0]["response"]["body"]["replayed"] = False
    assert http_problems(data)
    data = http_fixture("http-submit-exact-replay-accepted")
    data["steps"][0]["response"]["body"]["origin_seq"] = 4211
    assert http_problems(data)


def test_http_lost_after_commit_is_a_replay_and_before_commit_is_fresh():
    data = http_fixture("http-submit-lost-response-identical-retry")
    data["steps"][0]["lost"] = "before-commit"
    assert http_problems(data)   # the repeat is then fresh, not replayed
    data = http_fixture("http-submit-lost-response-identical-retry")
    del data["steps"][0]["broker_time"]
    assert any("broker_time" in e for e in http_problems(data))


def test_http_fence_precedes_the_exact_replay():
    data = http_fixture("http-submit-replay-after-revocation-fenced")
    good = http_fixture("http-submit-exact-replay-accepted")
    data["steps"][0]["response"] = good["steps"][0]["response"]
    assert any("the binding answers 403 credential_revoked" in e for e in http_problems(data))


def test_http_required_headers_are_checked():
    data = http_fixture("http-submit-data-event-accepted")
    del data["steps"][0]["response"]["headers"]["Cache-Control"]
    assert any("headers" in e for e in http_problems(data))
    data = http_fixture("http-submit-outbox-full-transient")
    data["steps"][0]["response"]["headers"]["Retry-After"] = "soon"
    assert any("retry-after" in e for e in http_problems(data))
    data = http_fixture("http-submit-unauthenticated")
    del data["steps"][0]["response"]["headers"]["WWW-Authenticate"]
    assert http_problems(data)


def test_http_phase_b_rejection_consumes_the_sequence_except_a_first_registration():
    data = http_fixture("http-submit-phase-b-permanent-rejection")
    data["after"]["registry"][0]["last_seq"] = 17
    assert any("after.registry" in e for e in http_problems(data))
    data = http_fixture("http-submit-first-registration-phase-b-records-nothing")
    data["steps"][1]["response"]["body"]["replayed"] = True
    assert http_problems(data)


def test_http_phase_b_code_must_match_the_content_defect():
    data = http_fixture("http-submit-phase-b-permanent-rejection")
    for step in data["steps"][:2]:
        step["response"]["body"]["error"] = "type_not_allowed_for_kind"
    assert http_problems(data)


def test_http_size_limits():
    data = http_fixture("http-submit-above-inline-limit-phase-b")
    data["steps"][0]["request"]["pad"]["length"] = 1000
    assert http_problems(data)   # below the inline limit the message is accepted
    data = http_fixture("http-submit-above-transport-ceiling")
    data["steps"][0]["request"]["content_length"] = 1048576
    assert http_problems(data)   # at the ceiling the request is read


def test_http_expected_and_requirements_are_checked():
    data = http_fixture("http-submit-data-event-accepted")
    data["expected"] = "dedup-noop"
    assert any("expected" in e for e in http_problems(data))
    data = http_fixture("http-submit-data-event-accepted")
    data["requirements"] = ["TRZ-HTTP-999"]
    assert any("requirements.md" in e for e in http_problems(data))
    data = http_fixture("http-submit-data-event-accepted")
    data["requirements"] = ["TRZ-ENV-001"]
    assert http_problems(data)


def test_http_registry_read_and_discovery_are_recomputed():
    data = http_fixture("http-submit-stream-key-conflict-then-registry-read")
    data["steps"][1]["response"]["body"]["last_seq"] = 18
    assert http_problems(data)
    data = http_fixture("http-registry-read-none")
    data["steps"][0]["response"] = {"status": 404}
    assert http_problems(data)
    data = http_fixture("http-discovery-document")
    data["steps"][0]["response"]["body"]["limits"]["transport_ceiling_bytes"] = 2097152
    assert http_problems(data)


def test_http_structure_error_phase_follows_the_binding_members():
    data = http_fixture("http-submit-unbindable-structure-error")
    assert http_problems(data) == []
    data["steps"][0]["response"]["status"] = 422
    assert http_problems(data)
    for member in ("schema_major", "event_id", "type", "actor", "stream_id", "stream_epoch",
                   "producer_seq", "context"):
        data = http_fixture("http-submit-unbindable-structure-error")
        data["envelopes"]["no-stream"] = copy.deepcopy(data["envelopes"]["no-stream-corrected"])
        del data["envelopes"]["no-stream"][member]
        assert http_problems(data) == [], member
    data = http_fixture("http-submit-bound-structure-error")
    assert http_problems(data) == []
    data["steps"][0]["response"] = {"status": 400, "headers": data["steps"][0]["response"]["headers"],
                                    "body": {"error": "envelope_unparseable", "phase": "A"}}
    assert http_problems(data)


def test_http_envelope_invalid_never_replaces_a_stated_code():
    data = http_fixture("http-submit-phase-b-permanent-rejection")
    for step in data["steps"][:2]:
        step["response"]["body"]["error"] = "envelope_invalid"
    assert http_problems(data)


def test_http_refusal_code_does_not_follow_the_declared_response():
    # One defect has one code, whatever code the fixture declares.
    for code, accepted in (("unknown_context_field", True), ("invalid_actor_kind", False),
                           ("envelope_invalid", False)):
        data = http_fixture("http-submit-bound-structure-error")
        first = data["steps"][0]["request"]["envelope"]
        data["envelopes"][first]["producer_time"] = "2026-12-02T18:04:10.000Z"
        data["envelopes"][first]["context"]["nonsense"] = "x"
        for step in data["steps"]:
            if step["request"].get("envelope") == first:
                step["response"]["body"]["error"] = code
        assert (http_problems(data) == []) is accepted, code


def test_http_refusal_code_does_not_follow_a_value_of_the_event():
    # A message quotes the values of the fixture. A code or a message inside
    # such a value has no effect on the derived code.
    for name in ("example (retired_field)", "(envelope_invalid)", "retired field 'x' "):
        for code in ("unknown_context_field", "retired_field", "envelope_invalid"):
            data = http_fixture("http-submit-bound-structure-error")
            first = data["steps"][0]["request"]["envelope"]
            data["envelopes"][first]["producer_time"] = "2026-12-02T18:04:10.000Z"
            data["envelopes"][first]["context"][name] = "x"
            for step in data["steps"]:
                if step["request"].get("envelope") == first:
                    step["response"]["body"]["error"] = code
            assert (http_problems(data) == []) is (code == "unknown_context_field"), (name, code)


def test_http_carrier_refusal_follows_the_carrier_support_of_the_broker():
    # A broker without carriers refuses the type; one with carriers refuses the minor.
    for minors, code in (([0], "type_not_allowed_for_kind"), ([0, 1], "type_not_allowed_for_kind"),
                         ([0, 1, 2], "carrier_minor_unsupported"),
                         ([0, 1, 2, 3], "carrier_minor_unsupported")):
        for declared in ("type_not_allowed_for_kind", "carrier_minor_unsupported"):
            data = http_fixture("http-submit-carrier-minor-unsupported")
            data["broker"]["supported_minors"] = minors
            assert data["steps"][0]["response"]["status"] == 422
            data["steps"][0]["response"]["body"]["error"] = declared
            assert (http_problems(data) == []) is (declared == code), (minors, declared)


def test_http_direct_succession_follows_the_minors_of_the_broker():
    # TRZ-FAM-250: the highest supported minor that is not higher than the event's.
    for own, minors, code in ((3, [0, 1, 2], "type_not_allowed_for_kind"), (3, [0, 1, 2, 3], None),
                              (4, [0, 1, 2, 3], None), (4, [0, 1, 2], "type_not_allowed_for_kind"),
                              (2, [0, 1, 2, 3], "type_not_allowed_for_kind")):
        for status in (200, 422):
            data = http_fixture("http-submit-bound-structure-error")
            source = http_fixture("event-schema-key-succession-minor-3-valid")["input"]
            first = data["steps"][0]["request"]["envelope"]
            env = {**data["envelopes"][first], "producer_time": "2026-12-02T18:04:10.000Z",
                   "schema_minor": own}
            for name in ("type", "payload", "content_type"):
                env[name] = source[name]
            data["envelopes"] = {first: env}
            data["broker"]["supported_minors"] = minors
            data["steps"] = data["steps"][:1]
            data.pop("after", None)
            step = data["steps"][0]
            if status == 422:
                step["response"]["body"]["error"] = "type_not_allowed_for_kind"
            else:
                step["response"] = {"status": 200, "headers": step["response"]["headers"], "body": {
                    "result": "accepted", "ack": "persisted_local", "event_id": env["event_id"],
                    "stream_id": env["stream_id"], "stream_epoch": env["stream_epoch"],
                    "producer_seq": env["producer_seq"],
                    "origin_seq": data["broker"]["log_last_origin_seq"] + 1,
                    "broker_time": "2026-12-02T18:04:11.000Z", "replayed": False}}
            data["expected"] = "accept" if status == 200 else "reject"
            wrong = http_problems(data)
            assert (not wrong) is ((status == 422) == (code is not None)), (own, minors, status, wrong)


def test_http_direct_succession_with_an_invalid_minor_is_an_envelope_defect():
    # The selection of a catalog never hides an invalid minor. Without a valid
    # minor, the broker uses the table of its highest minor (TRZ-ACC-004).
    for own in (-1, True, "3"):
        data = http_fixture("http-submit-bound-structure-error")
        source = http_fixture("event-schema-key-succession-minor-3-valid")["input"]
        first = data["steps"][0]["request"]["envelope"]
        data["envelopes"][first].update(
            {name: source[name] for name in ("type", "payload", "content_type")},
            producer_time="2026-12-02T18:04:10.000Z", schema_minor=own)
        for step in data["steps"]:
            if step["request"].get("envelope") == first:
                step["response"]["body"]["error"] = "type_not_allowed_for_kind"
        assert http_problems(data), own
        for step in data["steps"]:
            if step["request"].get("envelope") == first:
                step["response"]["body"]["error"] = "envelope_invalid"
        assert not http_problems(data), own


def test_http_required_signature_fails_outside_the_domain():
    # PROTOCOL.md §4.2: a missing `sig` comes first; a present one never verifies.
    state = {"require_signatures": True, "supported_algs": ["ed25519"]}
    env = {"type": "message", "payload": {"n": 2 ** 53 + 1}}
    assert V._http_signature_refusal(state, {}, env) == "sig_missing"
    for sig in (None, {}, {"alg": "es256"}, {"alg": "unknown"}):
        assert V._http_signature_refusal(state, {}, {**env, "sig": sig}) == "sig_invalid"
    assert V._http_signature_refusal({**state, "require_signatures": False}, {}, env) is None


def test_http_only_an_absent_sig_member_is_a_missing_signature():
    # PROTOCOL.md §9: a `sig` member with any value is present, also null.
    for name, out_of_domain in (("event-schema-stream-start-unsigned", False),
                                ("event-schema-stream-start-unsigned", True)):
        data = http_fixture(name)
        if out_of_domain:
            data["input"]["payload"]["n"] = 2 ** 53 + 1
        assert _submit_answer(data, 3) == "sig_missing"
        for sig in (None, {}, "text", False):
            data["input"]["sig"] = sig
            assert _submit_answer(data, 3) == "sig_invalid", (out_of_domain, sig)


def test_http_sig_that_is_not_required_is_content():
    # TRZ-ACC-003: without a required signature, a malformed `sig` is Phase B.
    data = http_fixture("event-schema-stream-start-unsigned")
    event = http_fixture("http-submit-require-signatures")
    data["input"] = copy.deepcopy(next(iter(event["envelopes"].values())))
    for sig in (None, {}, "text"):
        data["input"]["sig"] = sig
        assert _submit_answer(data, 3) == "envelope_invalid", sig
    data["input"]["payload"] = 2 ** 53 + 1
    assert _submit_answer(data, 3) == "json_domain_violation"


def test_submit_seed_epoch_fits_each_accepted_identity_revision():
    # conformance.md, procedure `submit`: the seeded pin has key_epoch 1, and
    # another subject has no pin, so its accepted revision is the genesis one.
    import json
    found = 0
    for path in sorted((V.REPO_ROOT / "conformance" / "fixtures").glob("event-schema-*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        event = data.get("input")
        if data["expected"] != "accept" or not isinstance(event, dict) \
                or event.get("type") != "identity.revision":
            continue
        own = event["payload"]["actor_id"] == event["actor"]["id"]
        assert event["payload"]["key_epoch"] == (2 if own else 1), data["id"]
        found += 1
    assert found


def test_aliases_have_precedence_over_the_wire_code_rule():
    # conformance.md "Matching a refusal", rule 2: these reasons are code spans
    # in event-schemas.md, but the answer of a broker is another code.
    catalog = (V.REPO_ROOT / "docs" / "event-schemas.md").read_text(encoding="utf-8")
    for name, answer in (("event-schema-stream-start-unsigned", "sig_missing"),
                         ("event-schema-authority-attestation-unsigned", "sig_missing"),
                         ("envelope-actor-kind-not-string-rejected", "envelope_unparseable")):
        data = http_fixture(name)
        assert f"`{data['reject_reason']}`" in catalog
        for top in range(4):
            assert _submit_answer(data, top) == answer, (name, top)


def _submit_answer(data: dict, top_minor: int) -> str:
    return _submit_outcome(data, top_minor).body["error"]


def _submit_outcome(data: dict, top_minor: int):
    """The answer of a broker to the event of a fixture, with the seed of the
    `submit` procedure (conformance.md)."""
    event = data["input"]
    authority = data.get("authority_actor_id", "01JADZATHRTY00000000000000")
    key = data["authority_key"] if "authority_key" in data and event["actor"]["id"] == authority \
        else data.get("key_record")
    cred = {"actor_id": event["actor"]["id"], "actor_kind": event["actor"]["kind"],
            "host_id": event["context"]["host_id"], "key_record": key}
    entry = {"actor_id": cred["actor_id"], "host_id": cred["host_id"], "store_label": "default",
             "stream_id": event["stream_id"], "last_epoch": event["stream_epoch"],
             "last_seq": event["producer_seq"] - 1}
    registry = [entry]
    if event["type"] == "stream.start":  # it opens its epoch, so the entry is of the epoch before
        entry.update(last_epoch=event["stream_epoch"] - 1, last_seq=1)
        registry = [entry] if event["stream_epoch"] > 1 else []
    state = {"index": {}, "retired": {}, "registry": registry, "transient": None, "log_last": 0,
             "supported_minors": list(range(top_minor + 1)),
             "supported_algs": ["ed25519", "es256"], "require_signatures": False}
    return V._http_submit(state, cred, copy.deepcopy(event), 1000, None)


def test_submit_refusals_have_only_the_members_whose_condition_holds():
    # TRZ-HTTP-152 and the expected error body of the `submit` procedure.
    for name, status, members in (
            ("envelope-missing-event-id", 400, {"error", "phase"}),
            ("event-schema-identity-revision-unsigned", 403, {"error", "phase", "event_id"}),
            ("event-schema-message-bodyless", 422, {"error", "phase", "event_id", "replayed"})):
        outcome = _submit_outcome(http_fixture(name), 3)
        assert (outcome.status, set(outcome.body)) == (status, members), name
        assert outcome.body.get("replayed", False) is False


def test_fixtures_without_a_wire_code_have_an_expected_answer():
    """conformance.md "Matching a refusal", "No code of its own". A new fixture
    without a wire code fails this test until the table has its answer."""
    invalid = "envelope_invalid"
    answers = {
        "envelope-direct-without-target": invalid,
        "envelope-missing-event-id": "envelope_unparseable",
        "envelope-on-behalf-of-uri-bad-authority-rejected": invalid,
        "envelope-on-behalf-of-uri-bad-percent-rejected": invalid,
        "envelope-on-behalf-of-uri-fragment-rejected": invalid,
        "envelope-on-behalf-of-uri-ip-literal-rejected": invalid,
        "event-schema-ack-recipient-host-id-not-ulid-rejected": invalid,
        "event-schema-ack-recipient-minor-zero-rejected": invalid,
        "event-schema-ack-recipient-missing-principal-rejected": invalid,
        "event-schema-ack-recipient-unknown-member-rejected": invalid,
        "event-schema-ack-recipient-wrong-state-rejected": invalid,
        "event-schema-answer-missing-causation": invalid,
        "event-schema-authority-attestation-artifact-unsigned": "attestation_form_invalid",
        "event-schema-authority-attestation-es256-broker-key": invalid,
        "event-schema-identity-revision-unsigned": "sig_missing",
        "event-schema-key-succession-payload-invalid-rejected": invalid,
        "event-schema-message-bodyless": invalid,
        "event-schema-sig-key-id-not-derived": "sig_invalid",
    }
    # These fixtures move to `attest`: the harness cannot seed the identity, the
    # signature is a placeholder, or the publisher has no attested key.
    attested = {
        "envelope-actor-id-uuidv7-rejected", "envelope-actor-kind-missing",
        "envelope-host-broadcast-missing-host-id", "envelope-invalid-ulid-rejected",
        "event-schema-enrollment-decision-unknown-decision",
        "event-schema-identity-revision-both-ops",
        "event-schema-stream-end-attachment-only-rejected",
        "event-schema-stream-start-extra-payload-key-rejected",
    }
    aliases = {"producer_signature_invalid", "signature_invalid", "signature_scalar_out_of_range",
               "signature_high_s", "control_event_unsigned", "invalid_actor_kind"}
    found = set()
    for path in sorted((V.REPO_ROOT / "conformance/fixtures").glob("e*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["category"] in ("envelope", "event-schema") and data["expected"] == "reject" \
                and isinstance(data.get("input"), dict) \
                and data["reject_reason"] not in V._http_documented_codes() | aliases:
            found.add(data["id"])
    assert found == set(answers) | attested
    for name, code in answers.items():
        assert _submit_answer(http_fixture(name), 3) == code, name
    assert _submit_answer(http_fixture("event-schema-key-succession-payload-invalid-rejected"), 2) \
        == "type_not_allowed_for_kind"


def test_http_answer_for_an_event_without_a_usable_minor():
    # The table of PROTOCOL.md §9 (TRZ-ACC-004), for a broker of each highest minor.
    denied, invalid, needs = "type_not_allowed_for_kind", "envelope_invalid", "carrier_requires_minor"
    for name, answers in (("standalone-carriage-application-type-inner", (denied, denied, needs, needs)),
                          ("event-schema-key-succession-minor-3-valid", (denied, denied, denied, invalid)),
                          ("envelope-human-cli-message", (invalid,) * 4)):
        for own in (None, -1, True, "3"):
            data = http_fixture(name)
            data["input"].pop("schema_minor", None)
            if own is not None:
                data["input"]["schema_minor"] = own
            for top, code in enumerate(answers):
                assert _submit_answer(data, top) == code, (name, own, top)


def test_http_type_check_is_before_the_other_content_checks():
    for name, code in (("event-schema-external-fact-non-service-rejected", "type_not_allowed_for_kind"),
                       ("event-schema-external-fact-missing-bridge-context-rejected",
                        "missing_bridge_context_field")):
        data = http_fixture(name)
        assert data["reject_reason"] == code
        assert _submit_answer(data, 3) == code


def test_http_absent_and_unequal_data_content_type_have_two_codes():
    # TRZ-FAM-165 requires the member; TRZ-FAM-155 compares a present one.
    data = http_fixture("event-schema-external-fact-valid")
    assert "datacontenttype" in data["input"]["payload"]
    context = data["input"]["context"]
    context["data_content_type"] = "text/other"
    assert _submit_answer(data, 3) == "lift_inconsistent"
    del context["data_content_type"]
    assert _submit_answer(data, 3) == "missing_bridge_context_field"
    del data["input"]["payload"]["datacontenttype"]
    assert _submit_outcome(data, 3).status == 200
    context["data_content_type"] = "application/json"
    assert _submit_answer(data, 3) == "lift_inconsistent"


def test_http_each_single_omission_has_one_code():
    # PROTOCOL.md §9: an absent member breaks only the rule that requires it.
    import json
    binding = {("actor",), ("context",), ("context", "host_id"), ("stream_id",),
               ("stream_epoch",), ("producer_seq",), ("type",)}
    answers = {}
    for path in sorted((V.REPO_ROOT / "conformance" / "fixtures").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        event = data.get("input")
        if not path.name.startswith(("event-schema-", "envelope-", "external-")) \
                or data["expected"] != "accept" or not isinstance(event, dict) \
                or not isinstance(event.get("context"), dict) or "stream_id" not in event \
                or _submit_outcome(data, 3).status != 200:
            continue
        for parent in (None, "context", "payload", "on_behalf_of", "routing"):
            for name in list(event if parent is None else event.get(parent) or ()):
                where = (name,) if parent is None else (parent, name)
                if where in binding or not isinstance(event if parent is None else event[parent], dict):
                    continue
                case = copy.deepcopy(data)
                del (case["input"] if parent is None else case["input"][parent])[name]
                outcome = _submit_outcome(case, 3)
                if outcome.status != 200:
                    code = outcome.body["error"]
                    assert not code.startswith("<"), (path.name, where, code)
                    answers[event["type"], where] = code
    for where in (("producer_time",), ("content_type",), ("payload",), ("on_behalf_of",), ("on_behalf_of", "id")):
        assert answers["external.fact", where] == "envelope_invalid", where
    assert answers["external.fact", ("payload", "type")] == "malformed_cloudevent"
    assert answers["external.fact", ("context", "external_type")] == "missing_bridge_context_field"


def _member_paths(node, prefix=()):
    if isinstance(node, dict):
        for name, value in node.items():
            yield prefix + (name,)
            yield from _member_paths(value, prefix + (name,))


def test_http_each_single_malformed_member_has_one_code():
    # PROTOCOL.md §9: a comparison applies only to members with a valid form.
    import json
    binding = {"actor", "sig", "stream_id", "stream_epoch", "producer_seq", "type", "event_id",
               "schema", "schema_major"}
    # Members to add where the event does not have them, allowed or not.
    absent_members = {(name,) for name in ("subject", "retention_class", "ext", "correlation_id",
                                           "causation_id", "parent_id", "on_behalf_of", "attachment")} \
        | {("routing", "target"), ("on_behalf_of", "extra")} \
        | {("context", name) for name in ("service", "harness", "tool", "runtime_revision", "unknown",
                                          *V.BRIDGE_CONTEXT_FIELDS)}
    refused = 0
    for path in sorted((V.REPO_ROOT / "conformance" / "fixtures").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        event = data.get("input")
        if not path.name.startswith(("event-schema-", "envelope-", "external-")) \
                or data["expected"] != "accept" or not isinstance(event, dict) \
                or not isinstance(event.get("context"), dict) or "stream_id" not in event \
                or _submit_outcome(data, 3).status != 200:
            continue
        members = set(_member_paths(event)) | absent_members
        if event["type"].startswith("external."):
            members |= {("payload", name) for name in V.CE_OPTIONAL_ATTRS + ("data_base64", "extone")}
        for where in sorted(members):
            if where[0] in binding or where in {("context",), ("context", "host_id")}:
                continue
            for value in (None, 7, True, "", "bad", "\x01x", [], {}, "x y/z"):
                if where == ("payload",) and value == {} and event["type"].startswith("external."):
                    continue  # each absent member of the CloudEvent is a defect of its own
                case = copy.deepcopy(data)
                node = case["input"]
                for name in where[:-1]:
                    node = node.get(name)
                if not isinstance(node, dict):
                    continue  # no parent object to add the member to
                node[where[-1]] = value
                outcome = _submit_outcome(case, 3)
                if outcome.status != 200:
                    refused += 1
                    code = outcome.body["error"]
                    assert not code.startswith("<"), (path.name, where, value, code)
    assert refused > 1000


def test_content_code_of_each_single_defect_of_an_accepted_event():
    # As the test before, but without the signature check, so it also reaches the
    # content of the signed event types. It includes an absent member.
    import json
    extra = {("payload", n) for n in ("zz", "retire", "revoked", "new_key", "grace_until", "sig", "host_id")} \
        | {("context", n) for n in ("zz", "runtime_revision", "source_policy")} | {("routing", "target")}
    absent, seen = object(), collections.defaultdict(set)
    for path in sorted((V.REPO_ROOT / "conformance" / "fixtures").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        event = data.get("input")
        if data["expected"] != "accept" or not isinstance(event, dict) or "context" not in event \
                or event.get("type") in (None, V.CARRIER_TYPE):  # a carrier has an order of checks
            continue
        root = {"authority_actor_id": data["authority_actor_id"]} if "authority_actor_id" in data else {}
        if V.validate_event(event, **root):
            continue
        for where in sorted(set(_member_paths(event)) | extra):
            if where[0] in ("actor", "sig", "broker_sig") or where == ("context",):
                continue
            for value in (absent, None, 7, True, "", "bad", "\x01x", [], {}, ["human", "human"]):
                if where == ("payload",) and value == {} and event["type"].startswith("external."):
                    continue  # each absent member of the CloudEvent is a defect of its own
                case = copy.deepcopy(event)
                node = case
                for name in where[:-1]:
                    node = node.get(name)
                if not isinstance(node, dict):
                    continue
                if value is absent:
                    node.pop(where[-1], None)
                else:
                    node[where[-1]] = value
                problems = V.validate_event(case, **root)
                if problems:
                    code = V._http_content_refusal(problems)
                    assert not code.startswith("<"), (path.name, where, value, code)
                    seen[event["type"]].add(code)
    assert {"identity_revision_form_invalid", "revocation_form_invalid",
            "root_rotation_form_invalid"} <= seen["identity.revision"]
    assert "delegation_kind_invalid" in seen["principal.grants"]


def test_content_code_of_a_value_that_is_valid_elsewhere():
    # Each member gets the values that the same member has in other accepted events.
    import json
    events, pool = [], collections.defaultdict(list)
    for path in sorted((V.REPO_ROOT / "conformance" / "fixtures").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        event = data.get("input")
        if data["expected"] != "accept" or not isinstance(event, dict) or "context" not in event \
                or event.get("type") in (None, V.CARRIER_TYPE):
            continue
        root = {"authority_actor_id": data["authority_actor_id"]} if "authority_actor_id" in data else {}
        if not V.validate_event(event, **root):
            events.append((path.name, event, root))
    pool.update({("routing", "scope"): sorted(V.VALID_SCOPES),
                 ("routing", "target", "kind"): sorted(V.TARGET_KINDS),
                 ("routing", "target", "id"): ["review-team"],
                 ("on_behalf_of", "kind"): ["agent", *sorted(V.DELEGATE_KINDS)],
                 ("retention_class",): sorted(V.RETENTION_CLASSES),
                 ("content_type",): ["text/plain", "image/png", "application/x+json"],
                 ("payload", "authority"): ["self", "enrollment"]})
    for _, event, _ in events:
        for where in _member_paths(event):
            value = event
            for name in where:
                value = value[name]
            if where != ("payload",) and value not in pool[where] and len(pool[where]) < 25:
                pool[where].append(value)
    cases = 0
    for name, event, root in events:
        for where, values in pool.items():
            if where[0] in ("actor", "sig", "broker_sig", "stream_id", "event_id", "type") or where == ("context",):
                continue
            for value in values:
                case = copy.deepcopy(event)
                node = case
                for step in where[:-1]:
                    node = node.get(step) if isinstance(node, dict) else None
                if not isinstance(node, dict):
                    continue
                node[where[-1]] = copy.deepcopy(value)
                problems = V.validate_event(case, **root)
                cases += 1
                if problems:
                    code = V._http_content_refusal(problems)
                    assert not code.startswith("<"), (name, where, value, code)
    assert cases > 5000


def _content_code(event, **changes):
    return V._http_content_refusal(V.validate_event(event | changes))


def test_each_code_applies_where_its_rule_says():
    human = http_fixture("envelope-human-cli-message")
    service = http_fixture("event-schema-bridge-fields-on-non-external-rejected")
    for name in ("source_policy", "time_source", "external_type"):  # TRZ-FAM-165: every kind
        service["input"]["context"].pop(name)
    for data in (human, service):
        data["input"]["context"]["source_policy"] = "feed"
        assert _submit_answer(data, 3) == "bridge_field_on_non_external"
        data["input"]["context"].pop("source_policy")
        data["input"]["context"]["zz"] = "feed"
        assert _submit_answer(data, 3) == "unknown_context_field"
        data["input"]["context"].pop("zz")
    event = human["input"]  # TRZ-FAM-010
    for scope, kind in (("direct", "group"), ("group", "actor"), ("group", "stream"), ("direct", "host")):
        for target in (A, "review-team", None):
            assert _content_code(event, routing={"scope": scope, "target": {"kind": kind, "id": target}}) \
                == "target_kind_invalid"
    assert V.validate_event(event | {"routing": {"scope": "group", "target": {
        "kind": "group", "id": "review-team"}}}) == []
    assert _content_code(event, routing={"scope": "direct", "target": {"id": A}}) == "envelope_invalid"
    attest = http_fixture("event-schema-authority-attestation-both-forms")["input"]  # TRZ-FAM-120
    both = attest["payload"]
    one = {k: v for k, v in both.items() if k != "revoked"}
    for payload in (both, both | {"revoked": False}, *({k: v for k, v in one.items() if k != gone}
                                                       for gone in one)):
        assert _content_code(attest, payload=payload) == "attestation_form_invalid", payload.keys()
    grants = http_fixture("event-schema-principal-grants-duplicate-kind")["input"]  # TRZ-FAM-126
    for value, code in ((["human", "human"], "delegation_kind_invalid"), (["agent"], "delegation_kind_invalid"),
                        ("human", "envelope_invalid")):
        assert _content_code(grants, payload=grants["payload"] | {"delegation": value}) == code
    revision = http_fixture("event-schema-identity-revision-both-ops")["input"]  # TRZ-FAM-088
    assert _content_code(revision) == "identity_revision_form_invalid"


def test_http_payload_coherence_needs_a_valid_media_type():
    data = http_fixture("envelope-human-cli-message")
    for media, code in (("bad", "content_type_invalid"), ("", "content_type_invalid"),
                        ("image/png", "payload_content_type_incoherent")):
        data["input"]["content_type"] = media
        assert _submit_answer(data, 3) == code


def test_http_a_malformed_cloudevent_time_is_time_malformed():
    # TRZ-FAM-146, with and without an earlier `time`; the row of time_source is skipped.
    for time_source in ("source", "bridge"):
        data = http_fixture("event-schema-external-fact-valid")
        event = data["input"]
        event["context"]["time_source"] = time_source
        for bad in ("bad", "", None, 7):
            event["payload"]["time"] = bad
            assert _submit_answer(data, 3) == "time_malformed", (time_source, bad)
    event["payload"]["time"] = event["producer_time"]
    assert _submit_answer(data, 3) == "lift_inconsistent"


def test_http_a_forbidden_member_is_refused_for_its_presence():
    data = http_fixture("event-schema-external-fact-valid")
    for name, code in (("ext", "external_ext_forbidden"), ("attachment", "external_attachment_forbidden"),
                       ("parent_id", "external_correlation_forbidden")):
        for value in (None, 7, "x", {}):
            case = copy.deepcopy(data)
            case["input"][name] = value
            assert _submit_answer(case, 3) == code, (name, value)
    data["input"]["context"]["runtime_revision"] = 7
    assert _submit_answer(data, 3) == "runtime_revision_on_non_agent"


def test_http_two_independent_bridge_defects_match_no_response():
    # HTTP-BINDING.md §5.4: a fixture has one defect among these checks.
    data = http_fixture("event-schema-external-fact-valid")
    del data["input"]["context"]["data_content_type"]
    data["input"]["context"]["external_type"] = "com.other"
    assert _submit_answer(data, 3) == "<several codes: lift_inconsistent, missing_bridge_context_field>"


def test_http_transient_refusal_keeps_the_lifetime_of_a_fetch_id():
    data = http_fixture("http-fetch-transient-then-expired-fetch-id")
    assert http_problems(data) == []
    data["steps"][2]["at"] = "2026-12-03T18:09:00.000Z"  # inside the replay horizon
    assert http_problems(data)


def test_http_json_domain_is_checked_before_the_inline_limit():
    name = "http-submit-json-domain-before-inline-limit"
    assert not http_problems(http_fixture(name))
    data = http_fixture(name)
    for step in data["steps"]:
        step["response"]["body"]["error"] = "inline_event_too_large"
    assert http_problems(data)
    # Without the domain defect, the same size gives the refusal of the limit.
    data = http_fixture(name)
    for step in data["steps"]:
        step["request"]["body_text"] = step["request"]["body_text"].replace("\\ud800", "x")
    assert http_problems(data)
    for step in data["steps"]:
        step["response"]["body"]["error"] = "inline_event_too_large"
    assert not http_problems(data)
    # `pad` makes the body longer, and never shorter.
    for length in (10, 0, "9"):
        data = http_fixture(name)
        data["steps"][0]["request"]["pad"] = {"length": length}
        assert any("pad" in e for e in http_problems(data)), length


def test_http_retry_after_is_a_number_of_seconds_and_can_be_zero():
    for name, check in (("http-enroll-transient-refusal-then-identical-proof", V.validate_http_enrollment),
                        ("http-submit-outbox-full-transient", http_problems)):
        steps = http_fixture(name)["steps"]
        index = next(i for i, s in enumerate(steps) if s.get("response", {}).get("status") == 503)
        for value, valid in (("0", True), ("5", True), ("-1", False), ("1.5", False), ("", False),
                             ("\u0665", False), ("Fri, 31 Dec 1999 23:59:59 GMT", False), (5, False)):
            data = http_fixture(name)
            header = next(k for k in data["steps"][index]["response"]["headers"] if k.lower() == "retry-after")
            data["steps"][index]["response"]["headers"][header] = value
            assert (not check(data)) is valid, (name, value)


def test_http_enrollment_error_body_has_only_the_code():
    name, index = next((p.stem, i) for p in sorted((V.REPO_ROOT / "conformance/fixtures").glob("http-enroll*.json"))
                       for i, s in enumerate(json.loads(p.read_text(encoding="utf-8"))["steps"])
                       if s.get("response", {}).get("status") == 503)
    assert V.validate_http_enrollment(http_fixture(name)) == []
    for member, value in (("phase", "B"), ("note", "x")):
        data = http_fixture(name)
        data["steps"][index]["response"]["body"][member] = value
        assert V.validate_http_enrollment(data), member


def test_http_delegation_code_is_the_same_for_both_events():
    for etype in ("principal.grants", "enrollment.decision"):
        errs = []
        V.validate_authority_event(etype, {"delegation": ["human", "human"]}, errs)
        assert "delegation_kind_invalid" in {V._http_problem_code(e) for e in errs}, etype


def test_http_refusal_without_event_id_never_states_one():
    data = http_fixture("http-submit-unbindable-structure-error")
    for i, step in enumerate(data["steps"]):
        if step["response"]["status"] == 400:
            broken = copy.deepcopy(data)
            broken["steps"][i]["response"]["body"]["event_id"] = "01JADZ8Q2K7B9V6X0M3F5R8V60"
            assert http_problems(broken), i


def test_http_refusal_code_of_the_corpus_is_the_declared_reason():
    # Fixtures that break more than one rule, so that no single code follows.
    several = set()
    phase_a = {"control_event_unsigned", "unsupported_schema_major"}
    checked = set()
    for path in sorted((V.REPO_ROOT / "conformance" / "fixtures").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        event, reason = data.get("input"), data.get("reject_reason")
        if not isinstance(event, dict) or reason in phase_a or reason not in V._http_documented_codes() \
                or not V._http_bindable(event):
            continue
        problems = V.validate_event(event)
        if not problems:
            continue
        code = V._http_content_refusal(problems)
        if data["id"] in several:
            assert code.startswith("<several codes"), data["id"]
        elif not any(p.startswith("JSON domain") for p in problems):
            assert code == reason, data["id"]
            checked.add(reason)
    assert len(checked) > 30


def test_http_binding_member_without_its_form_is_unparseable():
    good = http_fixture("http-submit-unbindable-structure-error")["envelopes"]["no-stream-corrected"]
    assert V._http_bindable(good)
    for path, value in ((("producer_seq",), 2 ** 53 + 1), (("stream_epoch",), 2 ** 60),
                        (("event_id",), "\ud800"), (("actor", "id"), "x\udfff"),
                        (("context", "host_id"), "\ud800"), (("schema_major",), 2 ** 60),
                        # The form of each member (PROTOCOL.md §9).
                        (("event_id",), "not-a-ulid"), (("stream_id",), good["stream_id"].lower() + "0"),
                        (("actor", "id"), "018f3c1e-7b1a-7cc0-9c3e-2f4d5a6b7c8d"), (("context", "host_id"), ""),
                        (("actor", "kind"), "robot"), (("actor", "kind"), ["agent"]),
                        (("schema_major",), 0), (("stream_epoch",), 0), (("producer_seq",), -1),
                        (("producer_seq",), True)):
        env = copy.deepcopy(good)
        target = env
        for name in path[:-1]:
            target = target[name]
        target[path[-1]] = value
        assert not V._http_bindable(env), path


def test_http_phase_a_refusal_leaves_the_event_id_free():
    data = http_fixture("http-submit-unbindable-structure-error")
    refused = [s for s in data["steps"] if s["response"]["status"] == 400]
    fresh = [s for s in data["steps"] if s["response"]["status"] == 200]
    ids = {re.search(r'"event_id": "(\w+)"', s["request"]["body_text"]).group(1) if "body_text" in s["request"]
           else data["envelopes"][s["request"]["envelope"]]["event_id"] for s in refused}
    accepted = {s["response"]["body"]["event_id"] for s in fresh}
    assert len(accepted & ids) == 5 and len(accepted) == 6 and len(refused) == 12 and len(ids) == 7
    fresh[0]["response"]["body"]["replayed"] = True
    assert http_problems(data)


def test_http_structure_refusal_comes_before_the_lookup_of_the_event_id():
    # TRZ-RPL-006: the last steps repeat two refused events after the broker
    # accepted an event with the same event_id.
    for offset, code in ((-3, "unsupported_schema_major"), (-2, "envelope_unparseable")):
        data = http_fixture("http-submit-unbindable-structure-error")
        assert http_problems(data) == []
        step = data["steps"][offset]
        assert step["response"]["body"]["error"] == code
        event_id = data["envelopes"][step["request"]["envelope"]]["event_id"]
        assert any(s["response"]["body"].get("event_id") == event_id for s in data["steps"][:offset])
        step["response"]["status"] = 409
        step["response"]["body"] = {"error": "event_id_reuse", "phase": "A", "event_id": event_id}
        assert http_problems(data)


def test_http_identity_refusal_comes_before_the_lookup_of_the_event_id():
    # TRZ-RPL-006: a stored event_id with another valid actor.kind.
    data = http_fixture("http-submit-unbindable-structure-error")
    step = data["steps"][-3]
    data["envelopes"]["other-kind"] = copy.deepcopy(data["envelopes"]["major-2-corrected"])
    data["envelopes"]["other-kind"]["actor"]["kind"] = "service"
    event_id = data["envelopes"]["other-kind"]["event_id"]
    step["request"]["envelope"] = "other-kind"
    step["response"]["status"] = 403
    step["response"]["body"] = {"error": "principal_mismatch", "phase": "A", "event_id": event_id}
    assert http_problems(data) == []
    step["response"]["status"] = 409
    step["response"]["body"]["error"] = "event_id_reuse"
    assert http_problems(data)


def test_http_carrier_checks_are_before_the_other_content_checks():
    # TRZ-ACC-004, TRZ-FAM-222, TRZ-FAM-249: each carrier has three defects, and
    # the first one in the order decides. The next position stays usable.
    for minor, code in ((99, "carrier_minor_unsupported"), (1, "carrier_requires_minor"),
                        (3, "carrier_payload_invalid")):
        data = http_fixture("http-submit-carrier-minor-unsupported")
        carrier = data["envelopes"]["carrier"]
        carrier["schema_minor"] = minor
        carrier["payload"] = "text"
        del carrier["producer_time"]
        for answer in ("carrier_minor_unsupported", "carrier_requires_minor",
                       "carrier_payload_invalid", "envelope_invalid"):
            data["steps"][0]["response"]["body"]["error"] = answer
            assert (http_problems(data) == []) == (answer == code), (minor, answer)


def test_http_schema_major_is_judged_first():
    # The table of PROTOCOL.md §9 (TRZ-ACC-002). Each major is sent alone and
    # together with an error in another binding member.
    unparseable, unsupported = "envelope_unparseable", "unsupported_schema_major"
    for major, code in (("0", unparseable), ("true", unparseable), ('"2"', unparseable),
                        ("null", unparseable), ("9007199254740993", unparseable),
                        ('1, "schema_major": 2', unparseable), ('2, "schema_major": 2', unparseable),
                        ("2", unsupported), ("9007199254740992", unsupported)):
        for other in ("none", "missing", "domain"):
            data = http_fixture("http-submit-unbindable-structure-error")
            event = dict(data["envelopes"]["major-2"])
            if other == "missing":
                del event["stream_id"]
            elif other == "domain":
                event["producer_seq"] = 9007199254740993
            step = next(s for s in data["steps"] if s["request"].get("envelope") == "major-2")
            del step["request"]["envelope"]
            step["request"]["body_text"] = json.dumps(event).replace(
                '"schema_major": 2', f'"schema_major": {major}')
            step["response"]["body"]["error"] = code
            assert http_problems(data) == [], (major, other)


def test_http_phase_a_refusal_comes_before_the_inline_limit():
    # TRZ-HTTP-044: the size is judged in Phase B only.
    data = http_fixture("http-submit-unbindable-structure-error")
    assert http_problems(data) == []
    (large,) = [s for s in data["steps"] if "pad" in s["request"]]
    assert large["request"]["pad"]["length"] == V.HTTP_INLINE_LIMIT + 1
    large["response"]["status"] = 422
    large["response"]["body"] = {"error": "inline_event_too_large", "phase": "B", "replayed": False}
    assert http_problems(data)


def test_http_document_outside_the_domain_is_identified_by_its_octets():
    data = http_fixture("http-submit-json-domain-repeat-octets")
    assert http_problems(data) == []
    data["steps"][1]["response"] = copy.deepcopy(data["steps"][2]["response"])
    assert http_problems(data)
    data = http_fixture("http-submit-json-domain-repeat-octets")
    data["steps"][2]["response"] = copy.deepcopy(data["steps"][1]["response"])
    assert http_problems(data)


def test_http_carrier_minor_must_be_supported():
    data = http_fixture("http-submit-carrier-minor-unsupported")
    assert http_problems(data) == []
    data["envelopes"]["carrier"]["schema_minor"] = 2
    assert http_problems(data)
    data = http_fixture("http-submit-carrier-minor-unsupported")
    data["envelopes"]["carrier"]["schema_minor"] = 3
    data["broker"]["supported_minors"] = [0, 1, 2]
    assert http_problems(data) == []


def test_http_transient_refusal_records_nothing():
    data = http_fixture("http-fetch-transient-then-same-fetch-id")
    assert http_problems(data) == []
    data["steps"][2]["response"]["body"]["replayed"] = True
    assert http_problems(data)
    data = http_fixture("http-fetch-transient-then-same-fetch-id")
    data["steps"][1]["transient"] = "busy"
    assert http_problems(data)
    data = http_fixture("http-enroll-transient-refusal-then-identical-proof")
    assert V.validate_http_enrollment(data) == []
    del data["steps"][3]
    assert V.validate_http_enrollment(data)
    data = http_fixture("http-enroll-transient-refusal-then-identical-proof")
    data["steps"][2]["response"]["body"]["error"] = "outbox_full"
    assert V.validate_http_enrollment(data)


def test_http_discovery_states_the_supported_minors():
    data = http_fixture("http-discovery-supported-minors-2")
    assert http_problems(data) == []
    data["steps"][0]["response"]["body"]["supported_minors"] = [0, 1, 2, 3]
    assert http_problems(data)
    data = http_fixture("http-discovery-supported-minors-2")
    del data["steps"][0]["response"]["body"]["supported_minors"]
    assert http_problems(data)


def test_http_discovery_document_is_never_stored_by_a_cache():
    for value in ("no-store", "No-Store", " NO-STORE "):
        data = http_fixture("http-discovery-supported-minors-3")
        data["steps"][0]["response"]["headers"]["Cache-Control"] = value
        assert http_problems(data) == [], value
    for value in (None, "", "no-cache", "max-age=60", "no-store, must-understand", "no-store=1", 1):
        data = http_fixture("http-discovery-supported-minors-3")
        headers = data["steps"][0]["response"]["headers"]
        del headers["Cache-Control"]
        if value is not None:
            headers["Cache-Control"] = value
        assert http_problems(data), value
    data = http_fixture("http-discovery-document")   # also without `supported_minors`
    assert "supported_minors" not in data["steps"][0]["response"]["body"]
    del data["steps"][0]["response"]["headers"]["Cache-Control"]
    assert http_problems(data)


def test_http_fixture_states_each_header_name_one_time():
    lines = [("Cache-Control", "must-understand"), ("cache-control", "no-store")]
    for order in (lines, lines[::-1]):
        data = http_fixture("http-discovery-supported-minors-3")
        headers = data["steps"][0]["response"]["headers"]
        del headers["Cache-Control"]
        headers.update(order)
        assert any("more than one time" in p for p in http_problems(data)), order
    for name, validate in (("http-submit-alg-unsupported", V.validate_http_exchange),
                           ("http-enroll-additional-host", V.validate_http_enrollment)):
        data = http_fixture(name)
        headers = data["steps"][0]["request"]["headers"]
        headers["AUTHORIZATION"] = headers["Authorization"]
        assert any("more than one time" in p for p in validate(data)), name


def test_http_response_comparison_separates_booleans_from_numbers():
    data = http_fixture("http-discovery-supported-minors-2")
    data["steps"][0]["response"]["body"]["supported_minors"] = [False, True, 2]
    assert http_problems(data)
    assert V._json_equal({"a": [1, {"b": None}]}, {"a": [1.0, {"b": None}]})
    for left, right in ((True, 1), ([0], [False]), ({"a": 1}, {"a": True}), ({"a": 1}, {"a": 1, "b": 2}),
                        ([1], [1, 2]), (None, False)):
        assert not V._json_equal(left, right) and not V._json_equal(right, left)


def test_http_supported_minors_has_each_minor_from_zero():
    for minors in ([], [3], [1, 2], [0, 2], [2, 1, 0], [0, 0], [0, 1, 1], [-1], [-1, 0], [True], ["2"], "2", None, {"2": 1}):
        data = http_fixture("http-discovery-supported-minors-2")
        data["broker"]["supported_minors"] = minors
        assert any("TRZ-HTTP-139" in e for e in http_problems(data)), minors


def test_http_fixture_never_carries_a_credential_value():
    data = http_fixture("http-submit-data-event-accepted")
    data["steps"][0]["request"]["headers"]["Authorization"] = "Bearer dHJlbnphLWNyZWQ"
    assert any("never carries one" in e for e in http_problems(data))
    data = http_fixture("http-submit-data-event-accepted")
    data["credentials"] = {"dHJlbnphLWNyZWQ": data["credentials"]["a-active"]}
    assert any("never a credential value" in e for e in http_problems(data))


def test_http_required_signature_is_verified_in_phase_a():
    data = http_fixture("http-submit-stream-start-first-registration")
    data["envelopes"]["start"]["sig"]["value"] = "A" * 86
    assert any("403 sig_invalid" in e for e in http_problems(data))
    data = http_fixture("http-submit-sig-invalid")
    data["steps"][0]["response"] = {"status": 422, "headers": {}, "body": {}}
    assert any("403 sig_invalid" in e for e in http_problems(data))


def test_http_registered_opener_label_is_a_phase_b_check():
    data = http_fixture("http-submit-registered-opener-malformed-label")
    data["steps"] = data["steps"][:1]
    data["steps"][0]["response"] = {"status": 409, "headers": {}, "body": {}}
    assert any("the binding answers 422" in e for e in http_problems(data))


def test_http_retirement_releases_the_key_and_reserves_the_id():
    data = http_fixture("http-submit-retire-releases-key")
    data["steps"][1]["response"]["body"] = {"store_label": "default", "state": "live",
                                            "stream_id": data["envelopes"]["retire"]["stream_id"],
                                            "last_epoch": 3, "last_seq": 18}
    assert http_problems(data)
    data = http_fixture("http-submit-retire-releases-key")
    data["steps"][3]["response"]["status"] = 200
    assert any("409 stream_id_conflict" in e for e in http_problems(data))


def test_http_out_of_domain_json_is_a_typed_refusal_not_a_crash():
    data = http_fixture("http-submit-json-domain-violation")
    data["steps"][0]["response"]["body"]["error"] = "message_missing_body"
    assert http_problems(data)


def test_http_non_string_type_is_a_typed_refusal_not_a_crash():
    for bad in ([], {}):
        data = http_fixture("http-submit-data-event-accepted")
        data["envelopes"]["e"]["type"] = bad
        found = http_problems(data)
        assert any("the binding answers 400 envelope_unparseable" in e for e in found), found


def test_http_auth_scheme_is_case_insensitive():
    data = http_fixture("http-submit-data-event-accepted")
    data["steps"][0]["request"]["headers"]["Authorization"] = "bearer {{credential:a-active}}"
    assert http_problems(data) == []


def test_http_repeated_member_is_never_an_exact_replay():
    data = http_fixture("http-submit-duplicate-member-not-a-replay")
    good = http_fixture("http-submit-exact-replay-accepted")
    data["steps"][0]["response"] = good["steps"][0]["response"]
    assert any("the binding answers 409 event_id_reuse" in e for e in http_problems(data))


# --- The HTTP binding: the enrollment channel (HTTP-BINDING.md §9) ------
# An `http-enrollment` fixture carries a committed transcript; the validator
# recomputes every status, header and body and the connection rules.

def enroll_problems(data: dict) -> list[str]:
    return V.validate_http_enrollment(data)


def test_http_enrollment_corpus_covers_the_recovery_cases():
    # A committed proof whose response is lost, recovered
    # on a new connection, and a lost status response.
    lost_result = http_fixture("http-recover-lost-result-new-connection")
    assert lost_result["steps"][2]["lost"] == "connection-closed"
    assert lost_result["steps"][2]["request"]["message"] == "EnrollProof"
    assert {s["request"]["conn"] for s in lost_result["steps"][3:]} == {"c2"}
    lost_status = http_fixture("http-recover-lost-status-response")
    assert lost_status["steps"][1]["request"]["message"] == "EnrollStatus"
    assert "lost" in lost_status["steps"][1]
    assert enroll_problems(lost_result) == [] and enroll_problems(lost_status) == []


def test_http_enrollment_status_and_body_are_recomputed():
    data = http_fixture("http-enroll-challenge-expired-rejected")
    data["steps"][-1]["response"]["status"] = 403
    assert any("the binding answers 410 challenge_expired" in e for e in enroll_problems(data))
    data = http_fixture("http-enroll-challenge-expired-rejected")
    data["steps"][-1]["response"]["body"] = {"error": "challenge_expired", "phase": "A"}
    assert any("body" in e for e in enroll_problems(data))
    data = http_fixture("http-enroll-loopback-token-enrollment")
    data["steps"][-1]["response"]["message"] = "EnrollPending"
    assert any("names the transcript's message" in e for e in enroll_problems(data))
    data = http_fixture("http-enroll-loopback-token-enrollment")
    del data["steps"][-1]["response"]["headers"]["Cache-Control"]
    assert any("cache-control" in e for e in enroll_problems(data))


def test_http_enrollment_paths_and_generations_are_checked():
    data = http_fixture("http-enroll-loopback-token-enrollment")
    data["steps"][1]["request"]["path"] = "/enroll/v1/status"
    assert any("travels on /enroll/v1/proof" in e for e in enroll_problems(data))
    data = http_fixture("http-reissue-v11-extended-result")
    data["broker"]["generations"] = ["v1"]
    assert any("serves `v1.1`" in e for e in enroll_problems(data))
    data = http_fixture("http-reissue-v11-falls-back-on-v10-broker")
    del data["steps"][0]
    assert any("probed /enroll/v1.1" in e for e in enroll_problems(data))
    data = http_fixture("http-reissue-v11-falls-back-on-v10-broker")
    data["steps"][0]["response"]["status"] = 405
    assert any("the binding answers [404]" in e for e in enroll_problems(data))


def test_http_enrollment_every_message_is_carried_once_in_order():
    data = http_fixture("http-enroll-loopback-token-enrollment")
    del data["steps"][-1]
    assert any("every one is carried" in e for e in enroll_problems(data))
    data = http_fixture("http-enroll-loopback-token-enrollment")
    data["steps"][0]["request"]["message"] = "EnrollProof"
    assert any("the next message of the transcript is EnrollRequest" in e
               for e in enroll_problems(data))
    data = http_fixture("http-enroll-proof-on-other-connection-rejected")
    data["steps"][-1]["request"]["conn"] = "c1"
    assert any("travels on connection c2" in e for e in enroll_problems(data))
    data = http_fixture("http-enroll-loopback-token-enrollment")
    data["expected"] = "reject"
    assert any("the carried transcript is 'accept'" in e for e in enroll_problems(data))


def test_http_enrollment_lost_responses_follow_br8():
    # An unanswered message must be declared lost; a refusal is never lost.
    data = http_fixture("http-recover-lost-result-new-connection")
    del data["steps"][2]["lost"]
    data["steps"][2]["response"] = {"status": 200, "message": "EnrollResult", "headers": {
        "Content-Type": "application/json", "Cache-Control": "no-store"}}
    assert enroll_problems(data) == []        # the transcript has the result: delivered
    data = http_fixture("http-enroll-challenge-expired-rejected")
    data["steps"][-1] = {"request": data["steps"][-1]["request"], "lost": "connection-closed"}
    assert any("never a refusal" in e for e in enroll_problems(data))
    # A lost answer to a proof is recovered on a NEW connection (§9.7).
    data = http_fixture("http-recover-replayed-proof-after-restart-rejected")
    data["steps"][1]["lost"] = "undefined-response"
    data["steps"][2]["request"]["conn"] = "c1"
    assert any("travels on connection c2" in e or "was closed" in e for e in enroll_problems(data))
    data = http_fixture("http-recover-lost-status-response")
    data["steps"][1]["lost"] = "connection-closed"
    assert any("was closed after a lost response" in e for e in enroll_problems(data))


def test_http_enrollment_preflight_and_credentials():
    data = http_fixture("http-enroll-offhost-preflight")
    data["steps"][0]["request"]["headers"]["Authorization"] = "Bearer {{credential:enroll-secret}}"
    assert any("secret-free" in e for e in enroll_problems(data))
    data = http_fixture("http-enroll-offhost-preflight")
    data["credentials"]["enroll-secret"]["kind"] = "runtime"
    assert any("the binding answers 401" in e for e in enroll_problems(data))
    data = http_fixture("http-enroll-loopback-token-enrollment")
    data["steps"][0]["request"]["headers"]["Authorization"] = "bEaReR {{credential:runner}}"
    assert enroll_problems(data) == []
    data = http_fixture("http-enroll-loopback-token-enrollment")
    data["steps"][0]["request"]["headers"]["Authorization"] = "Bearer c2VjcmV0LXZhbHVl"
    assert any("never carries one" in e for e in enroll_problems(data))
    # The preflight refusal must be the transcript's own refusal.
    data = http_fixture("http-enroll-offhost-unpreflighted-connection-rejected")
    del data["steps"][-1]["request"]["headers"]["Authorization"]
    data["steps"][-1]["response"]["status"] = 401
    assert any("the binding answers 403 session_mismatch" in e for e in enroll_problems(data))


def test_http_enrollment_body_text_is_never_a_valid_message():
    data = http_fixture("http-enroll-carriage-refusals")
    data["steps"][4]["request"]["body_text"] = '{"actor_kind":"agent"}'
    assert any("a valid message is the transcript's" in e for e in enroll_problems(data))
    data = http_fixture("http-enroll-carriage-refusals")
    data["steps"][4]["request"]["body_text"] = '{"a":1,"a":1}'
    assert enroll_problems(data) == []        # repeated member: outside the closed domain


def test_http_enrollment_malformed_fixtures_never_crash():
    base = http_fixture("http-enroll-loopback-token-enrollment")
    mutations = [
        lambda d: d.update(steps=[[]]),
        lambda d: d.update(steps=["x"]),
        lambda d: d["steps"][0].update(lost=None),
        lambda d: d["steps"][0].update(lost=[]),
        lambda d: d["steps"][0]["request"].update(conn=[]),
        lambda d: d["steps"][0]["request"].update(path=None),
        lambda d: d["steps"][0]["request"].update(method={}),
        lambda d: d["steps"][0]["request"].update(headers=[]),
        lambda d: d["steps"][0]["request"].update(message=[]),
        lambda d: d["steps"][0]["request"].update(body_text=3),
        lambda d: d["steps"][0]["response"].update(status=[]),
        lambda d: d["steps"][0]["response"].update(headers="x"),
        lambda d: d["steps"][0].update(response=[]),
        lambda d: d.update(broker={"generations": [[]]}),
        lambda d: d.update(broker=[]),
        lambda d: d.update(credentials=[]),
        lambda d: d.update(credentials={"runner": []}),
        lambda d: d.update(transcript=["x"]),
        lambda d: d.update(transcript="../../tools/x"),
        lambda d: d.update(transcript="no-such-transcript"),
        lambda d: d.update(transcript="http-submit-data-event-accepted"),
        lambda d: d.update(requirements=[{}]),
    ]
    for mutate in mutations:
        data = copy.deepcopy(base)
        mutate(data)
        assert enroll_problems(data), mutate


def _enroll_lose(data: dict, index: int, kind: str = "undefined-response") -> dict:
    step = data["steps"][index]
    data["steps"][index] = {"request": step["request"], "lost": kind}
    return data


def test_http_enrollment_a_lost_opening_response_cannot_be_continued():
    # The client never saw a lost preflight answer: it sends no secret on it.
    data = _enroll_lose(http_fixture("http-enroll-offhost-preflight"), 0)
    assert any("never authenticated the peer" in e for e in enroll_problems(data))
    # Nor a lost challenge: the proof would answer a nonce_b it never received.
    data = _enroll_lose(http_fixture("http-enroll-loopback-token-enrollment"), 0)
    assert any("never received that nonce_b" in e for e in enroll_problems(data))
    data = _enroll_lose(http_fixture("http-recover-lost-status-response"), 0)
    assert any("never received that nonce_b" in e for e in enroll_problems(data))
    data = _enroll_lose(http_fixture("http-reissue-v11-extended-result"), 0)
    assert any("never received that nonce_b" in e for e in enroll_problems(data))
    # A lost CredentialResult keeps its challenge: the identical retry stays lawful.
    assert enroll_problems(http_fixture("http-reissue-lost-result-identical-retry")) == []


def test_http_enrollment_size_gate_precedes_the_parse():
    ceiling = V.HTTP_CEILING
    def with_body(text=None, length=None, ctype="application/json", status=None, error=None):
        data = http_fixture("http-enroll-carriage-refusals")
        step = data["steps"][4]
        step["request"].pop("body_text", None)
        step["request"]["headers"]["Content-Type"] = ctype
        if text is not None:
            step["request"]["body_text"] = text
        if length is not None:
            step["request"]["content_length"] = length
        step["response"]["status"] = status
        step["response"]["body"] = {"error": error}
        return enroll_problems(data)
    assert with_body("x" * ceiling, status=400, error="message_malformed") == []
    assert with_body("x" * (ceiling + 1), status=413, error="request_too_large") == []
    assert any("the binding answers 413" in e
               for e in with_body("x" * (ceiling + 1), status=400, error="message_malformed"))
    # The ceiling counts UTF-8 bytes, not characters.
    assert with_body("\u00e9" * (ceiling // 2 + 1), status=413, error="request_too_large") == []
    assert with_body(length=ceiling + 1, status=413, error="request_too_large") == []
    assert any("only for a body above" in e
               for e in with_body(length=ceiling, status=413, error="request_too_large"))
    # The media type is checked before the size.
    assert with_body(length=ceiling + 1, ctype="text/plain", status=415,
                     error="unsupported_media_type") == []
    for bad in (0, -1, "9", [], True):
        assert with_body(length=bad, status=413, error="request_too_large"), bad

# --- The HTTP binding: delivery, acknowledgement, resumption, query -----

def test_http_delivery_fixtures_pass():
    for prefix in ("http-fetch-", "http-ack-", "http-query-"):
        paths = sorted((V.REPO_ROOT / "conformance" / "fixtures").glob(prefix + "*.json"))
        assert paths, prefix
        for path in paths:
            assert http_problems(http_fixture(path.stem)) == [], path.stem


def test_http_fetch_selection_is_recomputed():
    data = http_fixture("http-fetch-delivers-entitled-rows")
    items = data["steps"][0]["response"]["body"]["deliveries"]
    items.reverse()                                   # not in recv_seq order
    assert http_problems(data)
    data = http_fixture("http-fetch-max-events-bounds-batch")
    data["steps"][0]["request"]["body"]["max_events"] = 3
    assert http_problems(data)
    data = http_fixture("http-fetch-delivers-entitled-rows")
    data["steps"][0]["response"]["body"]["deliveries"][0]["ack_deadline"] = "2026-12-02T18:11:00.000Z"
    assert http_problems(data)
    data = http_fixture("http-fetch-delivers-entitled-rows")
    data["after"]["deliveries"]["e1"]["attempt"] = 0
    assert any("after.deliveries" in e for e in http_problems(data))


def test_http_fetch_replay_cannot_be_claimed_fresh_or_select_again():
    data = http_fixture("http-fetch-lost-response-replayed")
    data["steps"][1]["response"]["body"]["replayed"] = False
    assert http_problems(data)
    data = http_fixture("http-fetch-empty-consumes-fetch-id")
    data["deliveries"][0].update(state="entitled", attempt=0)
    data["steps"][1]["response"]["body"]["deliveries"] = [
        {"event": data["envelopes"]["e1"], "recv_seq": 4201, "attempt": 1,
         "delivery_token": "{{token:t1}}", "ack_deadline": "2026-12-02T18:10:30.000Z"}]
    assert http_problems(data)       # the first fetch already selected it, or the repeat may not
    data = http_fixture("http-fetch-replay-after-ack-omits-token")
    data["steps"][2]["response"]["body"]["deliveries"][0].update(
        delivery_token="{{token:t1}}", ack_deadline="2026-12-02T18:10:30.000Z")
    assert http_problems(data)


def test_http_tokens_are_bound_by_name_and_never_carried():
    data = http_fixture("http-fetch-held-rows-first-same-token")
    data["steps"][1]["response"]["body"]["deliveries"][0]["delivery_token"] = "{{token:t9}}"
    assert any("keeps its token" in e for e in http_problems(data))
    data = http_fixture("http-fetch-held-rows-first-same-token")
    data["steps"][1]["response"]["body"]["deliveries"][1]["delivery_token"] = "{{token:t1}}"
    assert any("fresh token" in e for e in http_problems(data))
    data = http_fixture("http-fetch-delivers-entitled-rows")
    data["steps"][0]["response"]["body"]["deliveries"][0]["delivery_token"] = "dt_6f1c0a"
    assert any("never as a value" in e for e in http_problems(data))


def test_http_fetch_id_resolution_order():
    data = http_fixture("http-fetch-endpoint-mismatch")
    data["steps"][1]["response"] = http_fixture("http-fetch-lost-response-replayed")["steps"][1]["response"]
    assert any("the binding answers 403 fetch_endpoint_mismatch" in e for e in http_problems(data))
    data = http_fixture("http-fetch-expired-after-retry-horizon")
    data["steps"][1]["at"] = "2026-12-02T18:19:59.999Z"
    assert any("the binding answers 200" in e for e in http_problems(data))


def test_http_fetch_id_before_the_cutoff_never_selects():
    name = "http-fetch-id-before-cutoff"
    assert http_problems(http_fixture(name)) == []

    def with_selection(data):
        # The answer of a broker that treats the identifier as fresh.
        step = data["steps"][0]
        fid = step["request"]["body"]["fetch_id"]
        step["response"]["status"] = 200
        step["response"]["body"] = {"fetch_id": fid, "replayed": False, "deliveries": [
            {"event": data["envelopes"]["e1"], "recv_seq": 4201, "attempt": 1,
             "delivery_token": "{{token:t1}}", "ack_deadline": "2026-12-02T18:10:30.000Z"}]}
        data["after"]["deliveries"]["e1"] = {"state": "delivered", "attempt": 1}
        data["expected"] = "accept"
        return data

    assert any("the binding answers 410 fetch_expired" in e
               for e in http_problems(with_selection(http_fixture(name))))
    # Only the cutoff refuses the identifier: without it, the selection is the answer.
    data = with_selection(http_fixture(name))
    del data["broker"]["delivery"]["fetch_cutoff"]
    assert http_problems(data) == []
    # The cutoff itself is not earlier than the cutoff.
    data = with_selection(http_fixture(name))
    data["broker"]["delivery"]["fetch_cutoff"] = "2026-11-01T18:10:00.000Z"
    assert http_problems(data) == []
    data["broker"]["delivery"]["fetch_cutoff"] = "2026-11-01T18:10:00.001Z"
    assert http_problems(data)


def test_http_fetch_cutoff_can_be_later_than_now():
    # The clock went back after the cutoff advanced. The identifier is minted at `now`.
    data = http_fixture("http-fetch-id-before-cutoff")
    data["steps"][0]["request"]["body"]["fetch_id"] = http_fixture(
        "http-fetch-expired-after-retry-horizon")["steps"][0]["request"]["body"]["fetch_id"]
    data["broker"]["delivery"]["fetch_cutoff"] = "2026-12-03T18:10:00.000Z"
    assert http_problems(data) == []
    del data["broker"]["delivery"]["fetch_cutoff"]
    assert any("the binding answers 200" in e for e in http_problems(data))


def test_http_fetch_cutoff_is_a_time_in_milliseconds():
    for bad in (None, 7, "", "2026-11-02", [], "2026-11-02T18:10:00.0001Z"):
        data = http_fixture("http-fetch-id-before-cutoff")
        data["broker"]["delivery"]["fetch_cutoff"] = bad
        assert any("fetch_cutoff" in e for e in http_problems(data)), bad


def test_http_host_keyed_row_stays_on_its_host():
    data = http_fixture("http-fetch-host-keyed-row-other-host")
    data["deliveries"][1]["recipient"]["host_id"] = data["credentials"]["r-h2"]["host_id"]
    assert http_problems(data)
    data = http_fixture("http-fetch-host-keyed-row-other-host")
    del data["deliveries"][1]["recipient"]["host_id"]
    assert any("host-keyed" in e for e in http_problems(data))


def test_http_ack_judgement_is_total_and_recomputed():
    data = http_fixture("http-ack-other-endpoint-stale")
    data["steps"][1]["response"] = {"status": 200, "headers": {}, "body": {}}
    assert any("the binding answers 409 stale_delivery" in e for e in http_problems(data))
    data = http_fixture("http-ack-processed-then-replayed")
    data["steps"][2]["response"]["body"]["state"] = "terminated"
    assert http_problems(data)
    data = http_fixture("http-ack-exhausted-at-max-deliver")
    data["broker"]["delivery"]["max_deliver"] = 3
    assert http_problems(data)
    data = http_fixture("http-fetch-deadline-redelivers-stale-token")
    data["steps"][1]["at"] = "2026-12-02T18:10:29.999Z"   # before the deadline: still held
    assert http_problems(data)


def test_http_query_is_recomputed():
    data = http_fixture("http-query-readable-entries-paged")
    entries = data["steps"][0]["response"]["body"]["entries"]
    entries[1] = data["projection"][2]               # another principal's entry
    assert http_problems(data)
    data = http_fixture("http-query-readable-entries-paged")
    data["steps"][1]["response"]["body"]["more"] = True
    assert http_problems(data)
    data = http_fixture("http-query-history-expired")
    data["steps"][0]["response"]["body"]["missing"]["to_recv_seq"] = 4202
    assert http_problems(data)
    data = http_fixture("http-query-cursor-overtaken-by-retention")
    del data["steps"][1]
    assert any("the binding answers 200" in e for e in http_problems(data))
    data = http_fixture("http-query-filter-body-less")
    data["projection"][3]["payload"] = "hello"
    assert any("no payload" in e for e in http_problems(data))


def test_http_delivery_malformed_bodies_never_crash():
    import copy
    bad_values = ([], {}, None, 1.5, True, "x", -1, 2 ** 60)
    for name in ("http-fetch-delivers-entitled-rows", "http-ack-processed-then-replayed",
                 "http-ack-nak-redelivers-attempt-kept", "http-query-readable-entries-paged",
                 "http-query-request-invalid", "http-query-filter-body-less"):
        base = http_fixture(name)
        for index, step in enumerate(base["steps"]):
            body = step.get("request", {}).get("body")
            if not isinstance(body, dict):
                continue
            for member in list(body) + ["filter", "cursor"]:
                for bad in bad_values:
                    data = copy.deepcopy(base)
                    data["steps"][index]["request"]["body"][member] = bad
                    assert isinstance(http_problems(data), list)
                    data = copy.deepcopy(base)
                    data["steps"][index]["request"]["body"]["filter"] = {member: bad}
                    assert isinstance(http_problems(data), list)
            data = copy.deepcopy(base)
            del data["steps"][index]["request"]["body"]
            data["steps"][index]["request"]["body_text"] = '{"limit":1,"limit":2}'
            assert isinstance(http_problems(data), list)
    for bad in ([], "x", {"x": 1}, [{"event": []}], [{"event": "e1", "recipient": [], "recv_seq": 1}]):
        data = http_fixture("http-fetch-delivers-entitled-rows")
        data["deliveries"] = bad
        assert http_problems(data)
    for bad in ([], "x", [{"detail": "envelope"}], [[]]):
        data = http_fixture("http-query-readable-entries-paged")
        data["projection"] = bad
        assert http_problems(data)


def test_http_delivery_repeated_member_is_request_invalid():
    data = http_fixture("http-fetch-request-invalid")
    data["steps"][4]["response"] = http_fixture("http-fetch-delivers-entitled-rows")["steps"][0]["response"]
    assert any("the binding answers 400 request_invalid" in e for e in http_problems(data))


def test_http_malformed_fixture_structure_is_a_problem_not_a_crash():
    for member, bad in (("credentials", 1.5), ("deliveries", [{"event": []}]),
                        ("broker", {"generations": [[]]}), ("projection", [[]])):
        data = http_fixture("http-fetch-delivers-entitled-rows")
        if member == "broker":
            data["broker"]["generations"] = bad["generations"]
        else:
            data[member] = bad
        assert http_problems(data), member
    data = http_fixture("http-fetch-delivers-entitled-rows")
    data["broker"]["delivery"]["ack_wait_seconds"] = 2 ** 60
    assert http_problems(data)


def test_http_attempt_ceiling_limits_new_attempts_only():
    data = http_fixture("http-fetch-final-attempt-held")
    data["steps"][1]["response"]["body"]["deliveries"] = []
    assert http_problems(data)          # the last attempt is still held
    data = http_fixture("http-fetch-final-attempt-held")
    data["steps"][3]["response"]["body"].update(result="ack_replayed", state="exhausted", replayed=True)
    assert http_problems(data)          # a processed ack before the deadline advances
    data = http_fixture("http-fetch-final-attempt-held")
    data["after"]["deliveries"]["e2"]["state"] = "entitled"
    assert http_problems(data)          # after a nak of the last attempt the row is exhausted


def test_http_broadcast_rows_are_per_recipient():
    data = http_fixture("http-fetch-broadcast-recipients-independent")
    data["steps"][3]["response"] = {"status": 200, "headers": {}, "body": {}}
    assert any("the binding answers 409 stale_delivery" in e for e in http_problems(data))
    data = http_fixture("http-fetch-broadcast-recipients-independent")
    data["after"]["deliveries"]["g-o"]["state"] = "processed"
    assert any("after.deliveries" in e for e in http_problems(data))
    data = http_fixture("http-fetch-broadcast-recipients-independent")
    data["deliveries"][1]["recipient"] = dict(data["deliveries"][0]["recipient"])
    assert any("one row per (event, recipient)" in e for e in http_problems(data))
    data = http_fixture("http-fetch-broadcast-recipients-independent")
    data["deliveries"][1]["recv_seq"] = 4207
    assert any("shared by that event's rows" in e for e in http_problems(data))


def test_http_projection_entry_shape_is_enforced():
    import copy
    base = http_fixture("http-query-readable-entries-paged")
    for member in ("stream_id", "stream_epoch", "producer_seq", "core_digest", "origin_seq",
                   "origin_domain", "actor_id", "type"):
        data = copy.deepcopy(base)
        del data["projection"][0][member]
        data["steps"][0]["response"]["body"]["entries"][0].pop(member, None)
        assert any("projection[0]" in e for e in http_problems(data)), member
    for member, bad in (("stream_epoch", "3"), ("core_digest", "md5:00"), ("origin_seq", 0),
                        ("routing_target", {"kind": "actor", "id": "x", "extra": 1}),
                        ("attachments", [{"payload": "SECRET"}]),
                        ("attachments", [{"digest": "sha256:" + "0" * 64, "byte_length": 1,
                                          "media_type": "text/plain", "data": "x"}])):
        data = copy.deepcopy(base)
        data["projection"][0][member] = bad
        data["steps"][0]["response"]["body"]["entries"][0][member] = bad
        assert any("projection[0]" in e for e in http_problems(data)), member
    data = copy.deepcopy(base)
    data["projection"][3]["origin_domain"] = "upstream-b"      # sourced: no actor, no host
    assert any("projection[3]" in e for e in http_problems(data))


def test_http_entry_actor_and_host_presence_matrix():
    import copy
    base = http_fixture("http-query-attachment-metadata")
    sourced = base["projection"][1]
    for names in ((), ("actor_id",), ("host_id",), ("actor_id", "host_id")):
        data = copy.deepcopy(base)
        for name in names:
            data["projection"][1][name] = data["projection"][0][name]
            data["steps"][0]["response"]["body"]["entries"][1][name] = data["projection"][0][name]
        found = http_problems(data)
        assert (found == []) == (names == ()), (names, found)
    assert "actor_id" not in sourced
    local = http_fixture("http-query-filter-body-less")
    for name in ("actor_id", "host_id"):
        data = copy.deepcopy(local)
        del data["projection"][3][name]
        assert any("projection[3]" in e for e in http_problems(data)), name
    data = copy.deepcopy(local)
    del data["projection"][0]["host_id"]
    assert any("projection[0]" in e for e in http_problems(data))


def test_http_attachment_digest_is_the_envelope_object():
    import copy
    base = http_fixture("http-query-attachment-metadata")
    good = base["projection"][0]["attachments"][0]["digest"]
    for bad in ("sha256:" + "0" * 64, {"alg": "SHA-256", "value": good["value"]},
                {"alg": "sha-256", "value": good["value"][:-1]},
                {"alg": "sha-256", "value": good["value"][:-1] + "="},
                {"alg": "sha-256", "value": good["value"], "extra": 1}, {"alg": "sha-256"}, []):
        data = copy.deepcopy(base)
        data["projection"][0]["attachments"][0]["digest"] = bad
        data["steps"][0]["response"]["body"]["entries"][0]["attachments"][0]["digest"] = bad
        assert any("projection[0]" in e for e in http_problems(data)), bad
    data = copy.deepcopy(base)
    data["steps"][0]["response"]["body"]["entries"][0]["attachments"][0]["byte_length"] = 1
    assert http_problems(data)


# --- Type names and the event-format layer (event-schemas.md)

SCHEMAS_TEXT = (V.REPO_ROOT / "docs" / "event-schemas.md").read_text(encoding="utf-8")
EXAMPLES_TEXT = V.appendix_b(
    (V.REPO_ROOT / "docs" / "protocol" / "PROTOCOL.md").read_text(encoding="utf-8"))


def test_event_type_document_checks_pass_on_the_repository():
    assert V.event_type_problems(V.REPO_ROOT) == []


def test_every_v1_type_is_classified_exactly_once():
    assert V.EXCHANGE_ONLY_TYPES.isdisjoint(V.FORMAT_TYPES)
    assert V.EXCHANGE_ONLY_TYPES | V.FORMAT_TYPES == V.V1_TYPES
    assert V.type_classification_problems(SCHEMAS_TEXT) == []


def test_grammar_rejects_every_protocol_type_name():
    for etype in V.V1_TYPES | set(V.RETIRED_TYPES):
        assert not V.is_application_type(etype), etype


def test_grammar_accepts_the_appendix_b_3_type_and_a_versioned_name():
    assert V.is_application_type("com.example.wf:step.accepted")
    assert V.is_application_type("com.example.wf:step.accepted.v2")
    assert V.is_application_type("com.example:door_opened")
    assert V.application_type_problems(SCHEMAS_TEXT, EXAMPLES_TEXT) == []


def test_grammar_rejects_malformed_application_types():
    bad = [
        "wf:step", "com.example.wf:Step", "Com.example.wf:step", "com.example.wf:",
        ":step", "com.example.wf:step..accepted", "com.example.wf:.step",
        "com.example.wf:step.", "com.example.wf:step:accepted", "com.-example.wf:step",
        "com.example-.wf:step", "com..wf:step", "com_example.wf:step",
        "com.example.wf:step\n", " com.example.wf:step", "com.example.wf:st ep",
        "com.example.wf:stép", "cóm.example:step", "com.example.wf:step\u0000",
    ]
    for etype in bad:
        assert not V.is_application_type(etype), etype


def test_grammar_never_crashes_on_a_non_string():
    for value in (None, 1, 1.5, True, [], {}, ["dev.x:y"], {"type": "dev.x:y"}):
        assert V.is_application_type(value) is False


def test_length_bounds():
    ns = "dev.example"
    name = "a" * (V.APP_TYPE_MAX - len(ns) - 1)
    assert V.is_application_type(f"{ns}:{name}")
    assert not V.is_application_type(f"{ns}:{name}a")
    label = "a" * V.APP_LABEL_MAX
    assert V.is_application_type(f"{label}.example:x")
    assert not V.is_application_type(f"{label}a.example:x")


def _replace_once(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new)


def test_classification_flags_a_type_classified_twice():
    text = _replace_once(SCHEMAS_TEXT, "| [TRZ-FAM-203] Format | `message`, `reply`, `reaction` |",
                         "| [TRZ-FAM-203] Format | `message`, `reply`, `reaction`, `ack` |")
    assert any("'ack' is classified more than once" in p
               for p in V.type_classification_problems(text))


def test_classification_flags_an_unclassified_type():
    text = _replace_once(SCHEMAS_TEXT, "| [TRZ-FAM-206] Format | `checkpoint`, `handoff` |",
                         "| [TRZ-FAM-206] Format | `checkpoint` |")
    assert any("'handoff' is not classified" in p for p in V.type_classification_problems(text))


def test_classification_flags_a_type_in_the_wrong_class():
    text = _replace_once(SCHEMAS_TEXT, "| [TRZ-FAM-199] Exchange-only | `ack` |", "| [TRZ-FAM-199] Format | `ack` |")
    assert any("'ack' is classified 'Format'" in p for p in V.type_classification_problems(text))


def test_classification_flags_an_unknown_type_and_class():
    text = _replace_once(SCHEMAS_TEXT, "| [TRZ-FAM-208] Format | `runtime.revision` |",
                         "| [TRZ-FAM-208] Format | `runtime.revision`, `carrier.batch` |")
    assert any("'carrier.batch' is not a v1 type" in p
               for p in V.type_classification_problems(text))
    text = _replace_once(SCHEMAS_TEXT, "| [TRZ-FAM-208] Format | `runtime.revision` |",
                         "| [TRZ-FAM-208] Both | `runtime.revision` |")
    problems = V.type_classification_problems(text)
    assert any("class 'Both'" in p for p in problems)
    assert any("'runtime.revision' is not classified" in p for p in problems)


def test_classification_flags_a_missing_table_and_a_kind_table_drift():
    text = SCHEMAS_TEXT.replace("| Class | Types |", "| Kategorie | Types |")
    assert V.type_classification_problems(text)[0].startswith("event-schemas.md has no classification")
    text = _replace_once(SCHEMAS_TEXT, "| [TRZ-FAM-029] `runtime.revision` |",
                         "| [TRZ-FAM-029] `runtime.revision`, `dev.x:y` |")
    assert any("'dev.x:y' is in only one" in p for p in V.type_classification_problems(text))


def test_classification_never_crashes_on_a_short_row():
    text = _replace_once(SCHEMAS_TEXT, "| [TRZ-FAM-208] Format | `runtime.revision` | Metadata of an agent's runtime. |",
                         "| [TRZ-FAM-208] Format |")
    problems = V.type_classification_problems(text)
    assert any("no Types cell" in p for p in problems)


def test_examples_flag_a_wrong_verdict_and_a_missing_block():
    text = _replace_once(SCHEMAS_TEXT, "wf:step.accepted                 invalid",
                         "wf:step.accepted                 valid  ")
    assert any("'wf:step.accepted' is listed valid" in p
               for p in V.application_type_problems(text))
    text = _replace_once(SCHEMAS_TEXT, "com.example.wf:step.accepted     valid",
                         "com.example.wf:step.accepted     invalid")
    problems = V.application_type_problems(text)
    assert any("Appendix B.3 type" in p for p in problems)
    text = SCHEMAS_TEXT.replace(V.APP_TYPE_EXAMPLES_MARKER, "<!-- moved:")
    assert "no application-type example block" in V.application_type_problems(text)[-1]


def test_examples_flag_a_malformed_line_and_a_printed_type_the_grammar_rejects():
    text = _replace_once(SCHEMAS_TEXT, "message                          invalid",
                         "message                          maybe  ")
    assert any("is not '<type> valid|invalid" in p for p in V.application_type_problems(text))
    examples = '{"type": "com.example.wf:Step"}'
    assert any("Appendix B's 'com.example.wf:Step'" in p
               for p in V.application_type_problems(SCHEMAS_TEXT, examples))


# --- The standalone.event carrier (event-schemas.md "Standalone family")

PROTOCOL_TEXT = (V.REPO_ROOT / "docs" / "protocol" / "PROTOCOL.md").read_text(encoding="utf-8")
INNER = {
    "schema": "trenza.event", "schema_major": 1,
    "event_id": "01JB0Q6V7M3K8T2R5X9C4N1PZD", "type": "message",
    "actor": {"id": f"key:ed25519:{PUBKEY}"},
    "content_type": "text/plain", "payload": "Nightly backup finished.",
}


def carrier(inner=None, **over):
    e = base(type="standalone.event", schema_minor=2, content_type="application/json",
             payload=copy.deepcopy(INNER if inner is None else inner))
    e.update(over)
    return e


def test_a_carrier_passes_for_every_kind():
    assert V.validate_event(carrier()) == []
    for kind, ctx in (("human", HUMAN_CTX), ("service", SERVICE_CTX), ("device", DEVICE_CTX)):
        e = as_kind(kind, ctx, type="standalone.event", schema_minor=2,
                    content_type="application/json", payload=copy.deepcopy(INNER))
        assert V.validate_event(e) == [], kind


def test_a_carrier_inner_application_type_passes():
    inner = dict(INNER, type="com.example.wf:step.accepted", content_type="application/json",
                 payload={"step": 1})
    assert V.validate_event(carrier(inner)) == []


def test_a_carrier_requires_minor_two():
    for minor in (0, 1, None, "2", True, 1.5):
        e = carrier(schema_minor=minor)
        assert errs_with("(carrier_requires_minor", e), minor
    assert not errs_with("carrier_requires_minor", carrier(schema_minor=3))


def test_a_carrier_payload_must_be_an_inline_json_object():
    bad = [
        carrier(content_type="application/json; charset=utf-8"),
        carrier(content_type="text/plain", payload="x"),
        carrier(payload=[copy.deepcopy(INNER)]),
        carrier(payload="{}"),
        carrier(payload=None),
    ]
    no_body = carrier()
    del no_body["payload"]
    with_attachment = carrier()
    with_attachment["attachment"] = {"digest": "sha256:" + "0" * 64}
    for e in bad + [no_body, with_attachment]:
        assert errs_with("(carrier_payload_invalid)", e), e.get("payload")


def test_a_carrier_inner_event_carries_no_annotation():
    for member in sorted(V.PRODUCER_CORE_EXCLUDE):
        inner = dict(INNER, **{member: 1})
        assert errs_with("(inner_event_annotated)", carrier(inner)), member


def test_a_carrier_inner_type_is_never_exchange_only():
    for etype in sorted(V.EXCHANGE_ONLY_TYPES):
        assert errs_with("(inner_event_exchange_only)", carrier(dict(INNER, type=etype))), etype
    nested = dict(INNER, type="standalone.event", payload=copy.deepcopy(INNER))
    assert errs_with("carriers do not nest", carrier(nested))
    for etype in sorted(V.FORMAT_TYPES):
        assert not errs_with("inner_event_exchange_only", carrier(dict(INNER, type=etype))), etype


def test_carrier_checks_never_crash_on_malformed_input():
    for payload in ({}, {"type": None}, {"type": 7}, {"type": ["ack"]}, {1: 2}):
        V.carrier_problems(carrier(payload=payload))
    for minor in ({}, [], -1):
        V.carrier_problems(carrier(schema_minor=minor))
    assert V.carrier_problems({}) != []


def test_every_kind_may_carry_a_carrier():
    # TYPE_KINDS and the document agree that every kind may carry a carrier.
    assert V.TYPE_KINDS["standalone.event"] == V.ACTOR_KINDS
    assert V.kind_table_problems(SCHEMAS_TEXT) == []
    text = _replace_once(SCHEMAS_TEXT, "| [TRZ-FAM-210] `standalone.event` | ✓ | ✓ | ✓ | ✓ |",
                         "| [TRZ-FAM-210] `standalone.event` | ✓ | — | ✓ | ✓ |")
    assert any("'standalone.event' is not allowed for 'human'" in p
               for p in V.kind_table_problems(text))


def test_kind_table_flags_drift_of_any_row_and_a_bad_cell():
    text = _replace_once(SCHEMAS_TEXT, "| [TRZ-FAM-029] `runtime.revision` | ✓ | — | — | — |",
                         "| [TRZ-FAM-029] `runtime.revision` | ✓ | ✓ | — | — |")
    assert any("'runtime.revision' is allowed for 'human'" in p
               for p in V.kind_table_problems(text))
    text = _replace_once(SCHEMAS_TEXT, "| [TRZ-FAM-210] `standalone.event` | ✓ | ✓ | ✓ | ✓ |",
                         "| [TRZ-FAM-210] `standalone.event` | ✓ | ✓ | ? | ✓ |")
    assert any("is '?', not ✓ or —" in p for p in V.kind_table_problems(text))
    text = _replace_once(SCHEMAS_TEXT, "| [TRZ-FAM-210] `standalone.event` | ✓ | ✓ | ✓ | ✓ |",
                         "| [TRZ-FAM-210] `standalone.event` | ✓ |")
    assert any("no cell for every kind" in p for p in V.kind_table_problems(text))


def test_carrier_documents_agree_on_the_repository():
    assert V.carrier_document_problems(SCHEMAS_TEXT, PROTOCOL_TEXT) == []


def test_carrier_classification_rows_are_required():
    text = _replace_once(SCHEMAS_TEXT, "| [TRZ-FAM-209] Exchange-only | `standalone.event` |",
                         "| [TRZ-FAM-209] Format | `standalone.event` |")
    assert any("'standalone.event' is classified 'Format'" in p
               for p in V.type_classification_problems(text))
    text = _replace_once(SCHEMAS_TEXT, "| [TRZ-FAM-210] `standalone.event` | ✓ | ✓ | ✓ | ✓ |\n", "")
    assert any("'standalone.event' is in only one" in p
               for p in V.type_classification_problems(text))


def test_carrier_phase_b_table_must_name_the_codes_in_order():
    text = _replace_once(SCHEMAS_TEXT, "| `inner_event_malformed` |", "| `inner_malformed` |")
    assert any("not the checker's refusal codes" in p
               for p in V.carrier_document_problems(text, PROTOCOL_TEXT))
    text = _replace_once(SCHEMAS_TEXT, "| [TRZ-FAM-225] 2 |", "| [TRZ-FAM-225] 7 |")
    assert any("row 2 is numbered '7'" in p
               for p in V.carrier_document_problems(text, PROTOCOL_TEXT))
    text = SCHEMAS_TEXT.replace("| Order | Check | Refusal code |", "| Step | Check | Code |")
    assert any("no carrier Phase B table" in p
               for p in V.carrier_document_problems(text, PROTOCOL_TEXT))


def test_protocol_family_table_must_list_the_carrier():
    row = next(line for line in PROTOCOL_TEXT.split("\n") if line.startswith("| Standalone |"))
    text = PROTOCOL_TEXT.replace(row + "\n", "")
    assert any("'standalone.event' is in only one of the PROTOCOL.md §5 family table" in p
               for p in V.carrier_document_problems(SCHEMAS_TEXT, text))
    text = PROTOCOL_TEXT.replace("| Standalone | `standalone.event` |", "| Carriage | `standalone.event` |")
    assert any("not 'Standalone'" in p for p in V.carrier_document_problems(SCHEMAS_TEXT, text))
    text = PROTOCOL_TEXT.replace("| Status | `status`, `progress`, `summary` |",
                                 "| Status | `status`, `progress`, `summary`, `ack` |")
    assert any("'ack' in two families" in p
               for p in V.carrier_document_problems(SCHEMAS_TEXT, text))


# --- The Key family in the catalog checks ---

def test_key_succession_is_a_format_type_of_minor_3_for_every_kind():
    assert "key.succession" in V.V1_TYPES and "key.succession" in V.FORMAT_TYPES
    assert "key.succession" not in V.EXCHANGE_ONLY_TYPES
    assert V.TYPE_KINDS["key.succession"] == V.ACTOR_KINDS
    assert V.type_class("key.succession") == "format"
    assert not V.catalog_has("key.succession", 2)
    assert V.catalog_has("key.succession", 3)
    assert V.type_classification_problems(SCHEMAS_TEXT) == []
    assert V.kind_table_problems(SCHEMAS_TEXT) == []
    assert V.carrier_document_problems(SCHEMAS_TEXT, PROTOCOL_TEXT) == []


def test_key_succession_rows_are_required_in_every_catalog_table():
    text = _replace_once(SCHEMAS_TEXT,
                         "| [TRZ-FAM-244] Format | `key.succession` |",
                         "| [TRZ-FAM-244] Exchange-only | `key.succession` |")
    assert any("'key.succession' is classified 'Exchange-only'" in p
               for p in V.type_classification_problems(text))
    row = next(line for line in SCHEMAS_TEXT.split("\n")
               if line.startswith("| [TRZ-FAM-244] Format |"))
    text = SCHEMAS_TEXT.replace(row + "\n", "")
    assert any("'key.succession' is not classified" in p
               for p in V.type_classification_problems(text))
    text = _replace_once(SCHEMAS_TEXT,
                         "| [TRZ-FAM-245] `key.succession` (from minor 3) | ✓ | ✓ | ✓ | ✓ |\n", "")
    assert any("'key.succession' is in only one" in p
               for p in V.type_classification_problems(text))
    text = _replace_once(SCHEMAS_TEXT,
                         "| [TRZ-FAM-245] `key.succession` (from minor 3) | ✓ | ✓ | ✓ | ✓ |",
                         "| [TRZ-FAM-245] `key.succession` (from minor 3) | ✓ | — | ✓ | ✓ |")
    assert any("'key.succession' is not allowed for 'human'" in p
               for p in V.kind_table_problems(text))
    row = next(line for line in PROTOCOL_TEXT.split("\n") if line.startswith("| Key |"))
    text = PROTOCOL_TEXT.replace(row + "\n", "")
    assert any("'key.succession' is in only one of the PROTOCOL.md §5 family table" in p
               for p in V.carrier_document_problems(SCHEMAS_TEXT, text))


def test_key_succession_membership_follows_the_controlling_minor():
    # The same bytes fail membership against
    # the catalog of minor 2, pass against minor 3, and pass in an ad hoc check
    # of a minor-3 checker with no writer minor.
    a = "key:ed25519:TLWr9q15-_WrvMr8wmnYXNJlHtS4hbWGnyQa7fCluik"
    event = {"schema": "trenza.event", "schema_major": 1, "schema_minor": 3,
             "event_id": "01JB1A1C0M1T2Q3R4S5T6V7W8X", "type": "key.succession",
             "actor": {"id": a}, "stream_id": "01JB1A0S7T9V1W3X5Y7Z9A1B3C",
             "producer_seq": 1,
             "payload": {"from": a, "next_key_id": "LJ0pIn5bzfOLglrVxw92R4sCFN5PjOW_IDU2_7PFhGI"}}

    def membership(ctx):
        return [(e["verdict"], e["code"]) for e in V.writer_event_verdicts(event, ctx)
                if e["check"] == "membership"]
    assert membership({"schema_minor": 2}) == [("fail", "reserved_type_name")]
    assert membership({"schema_minor": 3}) == [("pass", None)]
    assert membership({}) == [("pass", None)]
    assert membership({"schema_minor": 2}) != membership({"schema_minor": 3})


HTTP_TEXT = (V.REPO_ROOT / "docs" / "protocol" / "HTTP-BINDING.md").read_text(encoding="utf-8")


def test_carrier_codes_are_distinct_from_phase_a_codes():
    # An inner unsupported alg must not reuse the
    # Phase A code alg_unsupported (403); every carrier code is Phase B (422).
    assert "alg_unsupported" not in V.CARRIER_REFUSALS
    assert "sig_invalid" not in V.CARRIER_REFUSALS
    assert V.CARRIER_REFUSALS.index("inner_alg_unsupported") < V.CARRIER_REFUSALS.index("inner_sig_invalid")
    assert V.carrier_http_problems(HTTP_TEXT) == []
    text = HTTP_TEXT.replace("`alg_unsupported`, `authority_invalid`",
                             "`alg_unsupported`, `inner_alg_unsupported`, `authority_invalid`")
    assert text != HTTP_TEXT
    assert any("'inner_alg_unsupported'" in p for p in V.carrier_http_problems(text))
    assert V.carrier_http_problems("no table") == ["HTTP-BINDING.md has no §5.3 status table"]
    assert not any("alg_unsupported" in line and "| [TRZ-FAM-" in line
                   and "inner_alg_unsupported" not in line for line in SCHEMAS_TEXT.split("\n"))


def test_carrier_reports_only_the_first_failing_row():
    # A broker returns the code of the FIRST
    # failing row (TRZ-FAM-222). Two failures: an annotation (row 3) and an
    # exchange-only type (row 4).
    e = carrier(dict(INNER, origin_broker_id=B, type="ack"))
    errs = V.validate_event(e)
    assert errs_with("(inner_event_annotated)", e)
    assert not errs_with("inner_event_exchange_only", e)
    assert V.carrier_reason_problems(e, "inner_event_annotated") == []
    assert V.carrier_reason_problems(e, "inner_event_exchange_only")
    # Every earlier row masks every later one.
    e = carrier(dict(INNER, origin_broker_id=B, type="ack"), schema_minor=1)
    assert [c for c in V.CARRIER_REFUSALS if any(f"({c}" in x for x in V.validate_event(e))] \
        == ["carrier_requires_minor"]
    e = carrier(schema_minor=2, content_type="text/plain")
    assert V.carrier_refusal(e)[0] == "carrier_payload_invalid"
    assert V.carrier_refusal(carrier()) is None
    assert V.carrier_reason_problems(base(), "inner_event_annotated") == []



def test_grammar_reject_needs_the_first_carrier_code():
    # The fixture-level gate: matching any emitted message is not enough for a
    # carrier code; the declared code must be the first failing row's.
    e = carrier(dict(INNER, origin_broker_id=B, type="ack"))
    assert V.REASON_TOKEN["inner_event_exchange_only"] not in " ".join(V.validate_event(e))
    for reason, ok in (("inner_event_annotated", True), ("inner_event_exchange_only", False)):
        token = V.REASON_TOKEN[reason]
        matched = any(token in x for x in V.validate_event(e))
        assert (matched and not V.carrier_reason_problems(e, reason)) == ok, reason


# --- Standalone events: the reader, the writer and carriage (PROTOCOL.md §4.8;
# event-schemas.md). One test per rule of the
# standalone checker; the corpus itself is generated by tools/signature_vectors.py.

import json as _json  # noqa: E402

FIXDIR = V.REPO_ROOT / "conformance" / "fixtures"
ED_KEY_FORM = f"key:ed25519:{PUBKEY}"


def sa_fixture(fid):
    return V.loads_json_document((FIXDIR / f"{fid}.json").read_text(encoding="utf-8"))


def sa_min(**over):
    e = {"schema": "trenza.event", "schema_major": 1, "event_id": "01JB1A0M1N1MA1E5E7NT5F1VE5",
         "type": "com.example:door_opened", "actor": {"id": B}}
    e.update(over)
    return e


def rids(event):
    return sorted({rid for rid, _ in V.standalone_rule_problems(event)})


EX1 = sa_fixture("standalone-example-1-key-form-signed-valid")["input"]
EX3 = sa_fixture("standalone-example-3-unknown-application-type-valid")["input"]
ES256 = sa_fixture("standalone-es256-key-form-signed-valid")["input"]


def test_key_form_record_accepts_only_a_profiled_key():
    record = V.key_form_record(ED_KEY_FORM)
    assert record == KEY_RECORD
    assert V.key_form_record(ES256["actor"]["id"])["alg"] == "es256"
    small_order = "AQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"   # the identity point
    for bad in (None, 7, ["key"], B, "key:", "key:ed25519", "key:ed25519:", f"key:rsa:{PUBKEY}",
                f"key:ed25519:{PUBKEY}=", f"key:ed25519:{PUBKEY}:x", "key:ed25519:AAAA",
                f"key:ed25519:{small_order}", f"KEY:ed25519:{PUBKEY}",
                f"key:es256:{PUBKEY}"):
        assert V.key_form_record(bad) is None, bad


def test_type_class_names_every_class():
    cases = {"message": "format", "ack": "exchange-only", "standalone.event": "exchange-only",
             "com.example.wf:step.accepted": "application", "future.type": "unknown-protocol",
             "session.start": "retired", "wf:step": "invalid", "a\nb": "invalid",
             None: "invalid", 7: "invalid"}
    for etype, cls in cases.items():
        assert V.type_class(etype) == cls, etype
    assert V.type_class(["message"]) == "invalid"   # unhashable: never raises


def test_the_minimal_and_the_printed_examples_pass_the_standalone_rules():
    assert V.standalone_rule_problems(sa_min()) == []
    assert V.standalone_rule_problems(EX1) == []
    assert V.standalone_rule_problems(EX3) == []
    assert V.standalone_rule_problems(ES256) == []
    # producer_seq 1 opens a standalone stream: the stream.start rule is a full-event rule.
    assert V.standalone_rule_problems(sa_min(stream_id=S, producer_seq=1)) == []


def test_each_standalone_rule_names_its_requirement():
    # A value inside the 64-byte profile of both algorithms (r = s = 1 for
    # es256; s = 2^248 < L for ed25519), so each case keeps its one defect.
    in_profile = V.KP.b64u(bytes(31) + b"\x01" + bytes(31) + b"\x01")
    sig = {"alg": "ed25519", "key_id": KEY_ID, "value": in_profile}
    cases = [
        (sa_min(schema="trenza"), ["TRZ-ENV-022"]),
        (sa_min(schema_major=0), ["TRZ-ENV-022"]),
        (sa_min(schema_major=2), ["TRZ-FAM-015"]),
        (sa_min(event_id="x"), ["TRZ-ENV-022"]),
        ({k: v for k, v in sa_min().items() if k != "type"}, ["TRZ-ENV-022"]),
        (sa_min(actor={}), ["TRZ-ENV-022"]),
        (sa_min(actor=B), ["TRZ-ENV-022"]),
        (sa_min(actor={"id": UUID7}), ["TRZ-ENV-041"]),
        (sa_min(actor={"id": "key:ed25519:AAAA"}), ["TRZ-ENV-041"]),
        (sa_min(actor={"id": B, "kind": "robot"}), ["TRZ-ENV-023"]),
        (sa_min(actor={"id": ED_KEY_FORM}, sig=dict(sig, alg="es256")), ["TRZ-ENV-042"]),
        (sa_min(actor={"id": ED_KEY_FORM}, sig=dict(sig, key_id=KEY_ID[:-1] + "A")),
         ["TRZ-ENV-042"]),
        (sa_min(stream_id=S), ["TRZ-ENV-024"]),
        (sa_min(producer_seq=2), ["TRZ-ENV-024"]),
        (sa_min(stream_id=S, producer_seq=0), ["TRZ-ENV-024"]),
        (sa_min(stream_id="x", producer_seq=1), ["TRZ-FAM-006"]),
        (sa_min(stream_epoch=1), ["TRZ-ENV-025"]),
        (sa_min(stream_id=S, producer_seq=1, stream_epoch=0), ["TRZ-ENV-025"]),
        (sa_min(schema_minor=-1), ["TRZ-ENV-021"]),
        (sa_min(producer_time="yesterday"), ["TRZ-ENV-021"]),
        (sa_min(expiry="soon"), ["TRZ-ENV-029"]),
        (sa_min(subject=""), ["TRZ-ENV-029"]),
        (sa_min(priority=10), ["TRZ-ENV-029"]),
        (sa_min(content_encoding="br"), ["TRZ-ENV-029"]),
        (sa_min(retention_class="forever"), ["TRZ-ENV-029"]),
        (sa_min(on_behalf_of={"kind": "agent", "id": B}), ["TRZ-ENV-029"]),
        (sa_min(routing={"scope": "host", "target": {"kind": "actor", "id": B}}), ["TRZ-ENV-026"]),
        (sa_min(context={"host_id": H}), ["TRZ-ENV-028"]),
        (sa_min(actor={"id": B, "kind": "device"}, context={"tool": "x"}), ["TRZ-ENV-028"]),
        (sa_min(actor={"id": B, "kind": "service"}, context={"external_type": "x"}),
         ["TRZ-ENV-028"]),
        (sa_min(actor={"id": B, "kind": "device"}, context={"host_id": "x"}), ["TRZ-ENV-028"]),
        (sa_min(actor={"id": B, "kind": "device"}, context=[]), ["TRZ-ENV-028"]),
        (sa_min(payload=1, attachment={"digest": {"alg": "a", "value": "b"}, "byte_length": 1,
                                       "media_type": "x/y"}), ["TRZ-ENV-030"]),
        (sa_min(attachment={"digest": "d"}), ["TRZ-ENV-030"]),
        (sa_min(content_type="text"), ["TRZ-FAM-015"]),
        (sa_min(content_type="text/plain", payload={}), ["TRZ-ENV-027"]),
        (sa_min(content_type="image/png", payload="A"), ["TRZ-ENV-027"]),
        (sa_min(origin_seq=4), ["TRZ-ENV-031"]),
        (sa_min(sig={"alg": "ed25519"}), ["TRZ-ENV-037"]),
        (sa_min(sig=dict(sig, alg="rsa")), ["TRZ-ENV-037"]),
        (sa_min(type="wf:step"), ["TRZ-FAM-181"]),
        (sa_min(type="com.example.wf:" + "a" * 120), ["TRZ-FAM-182"]),
        (sa_min(type="com." + "a" * 64 + ":x"), ["TRZ-FAM-182"]),
        (sa_min(type="a\tb"), ["TRZ-FAM-018"]),
        (sa_min(type=7), ["TRZ-ENV-022"]),
        (sa_min(subject="a\nb"), ["TRZ-FAM-018"]),
        (sa_min(type="session.start"), ["TRZ-FAM-011"]),
        (sa_min(agent_id=B), ["TRZ-FAM-011"]),
        (sa_min(type="heartbeat"), ["TRZ-FAM-194"]),
        (sa_min(type="standalone.event", payload={}), ["TRZ-FAM-194"]),
        (sa_min(type="status", payload={}), ["TRZ-FAM-196"]),
        (sa_min(type="message"), ["TRZ-FAM-196"]),
        (sa_min(type="reply", payload="x"), ["TRZ-FAM-196"]),
        (sa_min(type="presence"), ["TRZ-FAM-194"]),
        (sa_min(type="progress", payload={"fraction": 2}), ["TRZ-FAM-196"]),
        (sa_min(type="tool.start", payload={"tool": "x"}, actor={"id": B, "kind": "human"}),
         ["TRZ-ENV-023"]),
        (sa_min(payload={"n": 2 ** 60}), ["TRZ-FAM-017"]),
    ]
    for event, want in cases:
        assert rids(event) == want, (event, V.standalone_rule_problems(event))


def test_an_application_type_and_an_unknown_protocol_type_need_no_body():
    assert rids(sa_min()) == []
    assert rids(sa_min(type="future.type")) == []
    # Every kind may write an application type (TRZ-FAM-188).
    for kind in sorted(V.ACTOR_KINDS):
        assert rids(sa_min(actor={"id": B, "kind": kind})) == [], kind


def test_a_duplicate_member_is_outside_the_json_domain():
    text = ('{"schema":"trenza.event","schema_major":1,"event_id":"01JB1A0M1N1MA1E5E7NT5F1VE5",'
            '"type":"a.b:c","type":"a.b:d","actor":{"id":"' + B + '"}}')
    assert rids(V.loads_json_document(text)) == ["TRZ-FAM-017"]


def test_an_application_type_is_refused_in_a_full_event():
    errs = V.validate_event(base(type="com.example.wf:step.accepted", content_type="application/json",
                                 payload={}))
    assert any("(type_not_allowed_for_kind, TRZ-FAM-180)" in e for e in errs)
    assert V.full_event_rule_problems([]) != []


def test_a_carrier_without_body_has_one_refusal():
    # The payload rule replaces the body rule.
    e = carrier()
    del e["payload"]
    errs = V.validate_event(e)
    assert errs == [next(x for x in errs if "(carrier_payload_invalid)" in x)]
    both = carrier(attachment={"digest": {"alg": "a", "value": "b"}, "byte_length": 1,
                               "media_type": "x/y"})
    assert [x for x in V.validate_event(both) if "both payload and attachment" in x] == []
    assert V.carrier_refusal(both)[0] == "carrier_payload_invalid"
    # Row 1 precedes row 2.
    e["schema_minor"] = 1
    assert V.carrier_refusal(e)[0] == "carrier_requires_minor"


def test_carrier_rows_five_to_seven():
    assert V.carrier_refusal(carrier(EX1)) is None
    assert V.carrier_refusal(carrier(dict(EX1, payload="changed")))[0] == "inner_sig_invalid"
    bad_alg = dict(EX1, sig=dict(EX1["sig"], alg="es256"))
    assert V.carrier_refusal(carrier(bad_alg))[0] == "inner_event_malformed"
    assert V.carrier_refusal(carrier(sa_min(stream_id=S)))[0] == "inner_event_malformed"
    assert V.carrier_refusal(carrier(ES256)) is None
    assert V.carrier_refusal(carrier(ES256), ("ed25519",))[0] == "inner_alg_unsupported"
    # Row 6 precedes row 7: a broken es256 signature on an ed25519-only broker.
    broken = dict(ES256, payload={"text": "changed"})
    assert V.carrier_refusal(carrier(broken), ("ed25519",))[0] == "inner_alg_unsupported"
    assert V.carrier_refusal(carrier(broken))[0] == "inner_sig_invalid"
    # Row 5 precedes rows 6 and 7.
    assert V.carrier_refusal(carrier(dict(bad_alg, payload="changed")), ("ed25519",))[0] \
        == "inner_event_malformed"
    # A ULID inner actor: the inner sig is never checked (TRZ-FAM-231).
    ulid_signed = sa_min(sig={"alg": "ed25519", "key_id": KEY_ID, "value": "A" * 86})
    assert V.carrier_refusal(carrier(ulid_signed)) is None
    # The token of each code is found by a grammar_reject fixture.
    for code in ("inner_event_malformed", "inner_alg_unsupported", "inner_sig_invalid"):
        assert V.REASON_TOKEN[code] == f"({code})"
    assert errs_with("(inner_sig_invalid)", carrier(dict(EX1, payload="changed")))


def test_signature_results():
    assert V.signature_result(dict(EX1)) == "valid"
    assert V.signature_result(dict(EX1, payload="changed")) == "invalid"
    unsigned = {k: v for k, v in EX1.items() if k != "sig"}
    assert V.signature_result(unsigned) == "unsigned"
    pinned = sa_fixture("standalone-ulid-actor-signature-pinned-valid")
    event = pinned["input"]
    assert V.signature_result(event) == "unverifiable"
    assert V.signature_result(event, pinned["pinned_keys"]) == "valid"
    assert V.signature_result(event, {event["actor"]["id"]: KP.key_record(
        KP.ES256, KP.b64u_decode(ES256["actor"]["id"].split(":")[2]))}) == "invalid"
    assert V.signature_result(dict(EX1, sig="x")) == "invalid"
    assert V.signature_result(dict(EX1, payload=float("inf"))) == "invalid"
    for junk in (None, [], "x", {"sig": 1}, {"sig": {}, "actor": []}):
        assert V.signature_result(junk) in V.SIGNATURE_RESULTS


def test_reader_outcome_reads_by_either_rule_set():
    assert V.reader_outcome(EX1)["read_as"] == "standalone"
    full = sa_fixture("standalone-reader-full-ack")["input"]
    out = V.reader_outcome(full)
    assert (out["read_as"], out["well_formed"], out["carriage"]) == \
        ("full-event", True, "inner_event_exchange_only")
    out = V.reader_outcome(sa_min(stream_id=S))
    assert (out["read_as"], out["well_formed"], out["signature"]) == (None, False, None)
    assert V.reader_outcome(base())["read_as"] == "standalone"
    assert V.reader_outcome([])["carriage"] == "carrier_payload_invalid"


def test_effective_members_state_the_defaults():
    assert V.effective_members(sa_min()) == {
        "schema_minor": 0, "actor_kind": None, "position": None,
        "content_type": "application/json", "priority": 4, "body": "empty"}
    assert V.effective_members(EX3)["position"] == [EX3["stream_id"], 1, 7]
    assert V.effective_members(sa_min(actor=[]))["actor_kind"] is None


def sa_check(fid, mutate):
    data = sa_fixture(fid)
    mutate(data)
    return V.standalone_fixture_problems(data)


def test_a_standalone_event_fixture_cannot_state_a_wrong_outcome():
    fid = "standalone-example-1-key-form-signed-valid"
    assert sa_check(fid, lambda d: None) == []
    for key, value in (("signature", "invalid"), ("well_formed", 1), ("carriage", "accept_"),
                       ("read_as", "full-event"), ("type_class", "application"),
                       ("standalone_rules", "fail"), ("full_event_rules", "pass")):
        assert any(f"outcome.{key}=" in p for p in
                   sa_check(fid, lambda d: d["outcome"].__setitem__(key, value))), key
    assert any("outcome.signature is missing" in p
               for p in sa_check(fid, lambda d: d["outcome"].pop("signature")))
    assert any("outcome.extra is not a recomputed result" in p
               for p in sa_check(fid, lambda d: d["outcome"].__setitem__("extra", 1)))
    assert any("expected='reject'" in p
               for p in sa_check(fid, lambda d: d.__setitem__("expected", "reject")))
    assert any("outcome must be an object" in p
               for p in sa_check(fid, lambda d: d.__setitem__("outcome", [])))
    # A changed payload makes the stated `valid` signature wrong.
    assert any("outcome.signature='valid', recomputed 'invalid'" in p for p in
               sa_check(fid, lambda d: d["input"].__setitem__("payload", "changed")))


def test_a_standalone_event_fixture_states_exactly_the_violated_rules():
    fid = "standalone-key-form-alg-mismatch-rejected"
    assert sa_check(fid, lambda d: None) == []
    assert any("violates=" in p for p in sa_check(fid, lambda d: d.pop("violates")))
    assert any("violates=" in p
               for p in sa_check(fid, lambda d: d.__setitem__("violates", ["TRZ-ENV-041"])))
    assert any("violates=" in p for p in sa_check(
        fid, lambda d: d.__setitem__("violates", ["TRZ-ENV-042", "TRZ-ENV-041"])))
    assert any("passes the standalone rules" in p for p in sa_check(
        "standalone-key-form-unsigned", lambda d: d.__setitem__("violates", ["TRZ-ENV-042"])))


def test_effective_members_are_recomputed():
    fid = "standalone-minimal-five-members-valid"
    assert any("outcome.effective=" in p for p in sa_check(
        fid, lambda d: d["outcome"]["effective"].__setitem__("priority", 5)))
    assert any("outcome.effective=" in p for p in sa_check(
        fid, lambda d: d["outcome"]["effective"].__setitem__("schema_minor", False)))
    assert any("not well-formed" in p for p in sa_check(
        "standalone-missing-actor-id-rejected",
        lambda d: d["outcome"].__setitem__("effective", {})))


def test_pinned_keys_and_input_text_are_checked():
    fid = "standalone-ulid-actor-signature-pinned-valid"
    assert any("pinned_keys must be an object" in p
               for p in sa_check(fid, lambda d: d.__setitem__("pinned_keys", [])))
    assert any("not a ULID" in p for p in sa_check(
        fid, lambda d: d.__setitem__("pinned_keys", {"x": KEY_RECORD})))
    assert any("not a usable KeyRecord" in p for p in sa_check(
        fid, lambda d: d.__setitem__("pinned_keys", {B: {"alg": "ed25519"}})))
    dup = "standalone-duplicate-member-rejected"
    assert sa_check(dup, lambda d: None) == []
    assert any("input_text must be" in p for p in sa_check(dup, lambda d: d.__setitem__(
        "input_text", {})))
    assert any("not a JSON document" in p for p in sa_check(dup, lambda d: d.__setitem__(
        "input_text", "{")))
    assert any("needs `input` or `input_text`" in p for p in sa_check(
        "standalone-key-form-unsigned", lambda d: d.pop("input")))


def test_stream_outcomes_are_recomputed():
    held = sa_fixture("standalone-stream-ordered-no-gap")["events"]
    out = V.standalone_stream_outcome(held)
    stream = held[0]["stream_id"]
    assert [e["producer_seq"] for e in held] == [2, 1, 1, 3]
    assert out["order"][stream] == [held[1]["event_id"], held[0]["event_id"],
                                    held[3]["event_id"], held[2]["event_id"]]
    gap = V.standalone_stream_outcome([held[1], held[3]])
    assert gap["gaps"] == [{"stream_id": stream, "stream_epoch": 1, "missing": [2]}]
    # Positions outside the held part are not a gap (TRZ-ENV-058).
    assert V.standalone_stream_outcome([held[3]])["gaps"] == []
    # The same core twice is one event; a different core at one position is a conflict.
    assert V.standalone_stream_outcome([held[0], dict(held[0])])["conflicts"] == []
    other = dict(held[0], payload={"step": "other"})
    kinds = [c["kind"] for c in V.standalone_stream_outcome([held[0], other])["conflicts"]]
    assert kinds == ["position", "event_id"]
    # A sig is outside the signed core: a signed and an unsigned copy are one core.
    signed = dict(held[0], sig={"alg": "ed25519", "key_id": KEY_ID, "value": "v"})
    assert V.standalone_stream_outcome([held[0], signed])["conflicts"] == []
    author = dict(held[3], actor={"id": B})
    assert [c["kind"] for c in V.standalone_stream_outcome([held[0], author])["conflicts"]] \
        == ["actor"]


def test_a_stream_fixture_cannot_state_a_wrong_outcome():
    fid = "standalone-stream-gap-detected"
    assert sa_check(fid, lambda d: None) == []
    assert any("outcome.gaps=" in p for p in sa_check(fid, lambda d: d["outcome"].__setitem__(
        "gaps", [])))
    assert any("expected='accept'" in p
               for p in sa_check(fid, lambda d: d.__setitem__("expected", "accept")))
    assert any("outcome.order=" in p for p in sa_check(
        fid, lambda d: d["outcome"]["order"][next(iter(d["outcome"]["order"]))].reverse()))
    assert any("fails the standalone rules" in p for p in sa_check(
        fid, lambda d: d["events"][0].__setitem__("broker_time", "2026-12-02T21:20:00.180Z")))
    for junk in (None, [], [1], {}):
        assert sa_check(fid, lambda d, j=junk: d.__setitem__("events", j)) == \
            ["events must be a non-empty array of event objects"]
    assert any("expected='accept', recomputed 'conflict-detected'" in p for p in sa_check(
        "standalone-stream-actor-conflict", lambda d: d.__setitem__("expected", "accept")))


def test_a_carriage_fixture_cannot_state_a_wrong_answer():
    fid = "standalone-carriage-example-2-inner-signature-verifies"
    V._STANDALONE_FORMS["standalone-example-1-key-form-signed-valid"] = copy.deepcopy(EX1)
    assert sa_check(fid, lambda d: None) == []
    assert any("expected accept, recomputed 'inner_sig_invalid'" in p for p in sa_check(
        fid, lambda d: d["input"]["payload"].__setitem__("payload", "changed")))
    assert any("outcome.carrier_signature=" in p for p in sa_check(
        fid, lambda d: d["input"].__setitem__("producer_seq", 13)))
    assert any("not the standalone event" in p for p in sa_check(
        fid, lambda d: d.__setitem__("standalone_form", "standalone-example-1-key-form-signed-valid")
        or d["input"]["payload"].__setitem__("event_id", "01JB1A0M1N1MA1E5E7NT5F1VE5")))
    assert any("names no standalone-event fixture" in p
               for p in sa_check(fid, lambda d: d.__setitem__("standalone_form", "nope")))
    assert any("not a usable KeyRecord" in p
               for p in sa_check(fid, lambda d: d.__setitem__("carrier_key", {})))
    assert any("repeats the inner sig" in p for p in sa_check(
        fid, lambda d: d["input"].__setitem__("sig", dict(d["input"]["payload"]["sig"]))))
    alg = "standalone-carriage-es256-inner-alg-unsupported"
    assert sa_check(alg, lambda d: None) == []
    assert any("recomputed 'accept'" in p
               for p in sa_check(alg, lambda d: d.pop("broker_supported_algs")))
    assert any("broker_supported_algs must be" in p
               for p in sa_check(alg, lambda d: d.__setitem__("broker_supported_algs", ["es256"])))
    # A declared later row is refused: the first failing row decides (TRZ-FAM-222).
    minor = "standalone-carriage-requires-minor"
    assert any("reject_reason='inner_sig_invalid'" in p for p in sa_check(minor, lambda d: (
        d.__setitem__("reject_reason", "inner_sig_invalid"),
        d["input"]["payload"].__setitem__("payload", "changed"))))
    assert any("outside the carrier Phase B table" in p for p in sa_check(
        minor, lambda d: d["input"].__setitem__("routing", {"scope": "nowhere"})))
    assert any("must be a standalone.event carrier" in p
               for p in sa_check(minor, lambda d: d["input"].__setitem__("type", "message")))
    assert any("must be accept or reject" in p
               for p in sa_check(minor, lambda d: d.__setitem__("expected", "dedup-noop")))
    assert any("category 'standalone'" in p
               for p in sa_check(minor, lambda d: d.__setitem__("category", "signature")))


def test_standalone_checks_never_crash_on_malformed_input():
    junk = [None, 0, 1.5, True, "x", [], {}, [None], {"x": None}, float("nan"), 2 ** 70,
            "key:ed25519:", {"id": None}, {"alg": [], "key_id": {}, "value": 7}]
    members = ["schema", "schema_major", "schema_minor", "event_id", "type", "actor", "stream_id",
               "stream_epoch", "producer_seq", "routing", "context", "content_type", "payload",
               "attachment", "sig", "on_behalf_of", "subject", "priority", "expiry",
               "retention_class", "content_encoding", "producer_time", "ext"]
    for member in members:
        for value in junk:
            event = dict(EX1, **{member: value})
            V.standalone_rule_problems(event)
            V.reader_outcome(event)
            V.carrier_refusal(carrier(event))
            V.carrier_refusal(carrier(event), ("ed25519",))
            V.standalone_stream_outcome([event, dict(EX3, **{member: value})])
            for fid in ("standalone-example-1-key-form-signed-valid",
                        "standalone-stream-ordered-no-gap",
                        "standalone-carriage-example-2-inner-signature-verifies"):
                data = sa_fixture(fid)
                data[member] = value
                V.standalone_fixture_problems(data)
                data = sa_fixture(fid)
                if "input" in data:
                    target = data["input"].get("payload") if "carriage" in fid else data["input"]
                    target[member] = value
                else:
                    data["events"][0][member] = value
                V.standalone_fixture_problems(data)
    for value in junk:
        V.standalone_rule_problems(value)
        V.reader_outcome(value)
        V.signature_result(value)
        V.key_form_record(value)
        V.type_class(value)
        for key in ("outcome", "pinned_keys", "input", "violates", "standalone_form",
                    "carrier_key", "broker_supported_algs", "expected"):
            for fid in ("standalone-example-1-key-form-signed-valid",
                        "standalone-carriage-example-2-inner-signature-verifies"):
                data = sa_fixture(fid)
                data[key] = value
                V.standalone_fixture_problems(data)


def test_the_corpus_has_every_standalone_shape_and_a_wrong_shape_is_refused(tmp_path):
    shapes = {sa_fixture(p.stem).get("shape") for p in FIXDIR.glob("standalone-*.json")}
    assert shapes == V.STANDALONE_SHAPES
    root = tmp_path / "conformance" / "fixtures"
    root.mkdir(parents=True)
    bad = sa_fixture("standalone-key-form-unsigned")
    del bad["shape"]
    (root / "x.json").write_text(_json.dumps(bad), encoding="utf-8")
    import io
    err = io.StringIO()
    V.validate(tmp_path, io.StringIO(), err)
    assert "a `standalone` fixture is one of" in err.getvalue()


def test_format_payload_member_shapes_are_checked():
    # A member's value type is part of the payload schema (TRZ-FAM-196), in both rule sets.
    bad = [("status", {"text": {}}), ("command", {"name": []}),
           ("runtime.revision", {"revision_id": "bad", "vendor": 7, "model": False}),
           ("reaction", {"reaction": ""}), ("question", {"text": "q", "options": [1]}),
           ("command", {"name": "x", "args": []}), ("tool.start", {"tool": 1}),
           ("answer", {"selected": 3}), ("handoff", {"summary": "s", "pointer": 1}),
           ("checkpoint", {"name": "n", "value_ref": {}}), ("summary", {"text": None}),
           ("directive", {"text": "t", "command": 1}), ("progress", {"text": 1})]
    for etype, payload in bad:
        event = sa_min(type=etype, payload=payload, parent_id=B, causation_id=B)
        assert rids(event) == ["TRZ-FAM-196"], (etype, V.standalone_rule_problems(event))
        assert V.reader_outcome(event)["carriage"] == "inner_event_malformed", etype
        assert any(f"type {etype!r} payload" in e for e in V.validate_event(
            base(type=etype, payload=payload, content_type="application/json",
                 parent_id=B, causation_id=B))), etype
    good = sa_min(type="runtime.revision", actor={"id": B, "kind": "agent"},
                  payload={"revision_id": REV, "vendor": "v", "model": "m", "runtime": "r"})
    assert rids(good) == []


def test_correlation_members_and_ext_keep_their_shape():
    # A present optional member keeps its shape in both rule sets (TRZ-ENV-029).
    for member in V.CORRELATION_MEMBERS:
        assert rids(sa_min(**{member: 42})) == ["TRZ-ENV-029"], member
        assert any(member in e for e in V.validate_event(base(**{member: 42}))), member
        assert rids(sa_min(**{member: B})) == [], member
    for ext in ([], "x", 1, None):
        assert rids(sa_min(ext=ext)) == ["TRZ-ENV-029"], ext
        assert any("ext=" in e for e in V.validate_event(base(ext=ext))), ext
    # Any key, namespace or not (TRZ-FAM-192).
    assert rids(sa_min(ext={"note": 1, "com.example": {}})) == []


def test_a_present_context_label_keeps_its_non_empty_rule():
    # An empty context label breaks TRZ-ENV-028 for every actor kind.
    for kind, member in (("agent", "harness"), ("human", "tool"), ("service", "service")):
        event = sa_min(actor={"id": B, "kind": kind}, context={member: ""})
        assert rids(event) == ["TRZ-ENV-028"], kind
        assert V.reader_outcome(event)["carriage"] == "inner_event_malformed", kind
        assert rids(sa_min(actor={"id": B, "kind": kind}, context={member: "x"})) == [], kind
        assert rids(sa_min(actor={"id": B, "kind": kind}, context={})) == [], kind


def test_a_huge_sparse_stream_is_judged_without_listing_every_position():
    # Positions 1 and 1,000,000,000 must not
    # materialize a billion missing positions.
    import time
    held = sa_fixture("standalone-stream-ordered-no-gap")["events"]
    first, last = dict(held[1]), dict(held[3], producer_seq=1_000_000_000)
    stream = first["stream_id"]
    start = time.monotonic()
    out = V.standalone_stream_outcome([first, last])
    assert out["gaps"] == [{"stream_id": stream, "stream_epoch": 1,
                            "missing_count": 999_999_998,
                            "missing_ranges": [[2, 999_999_999]]}]
    fid = "standalone-stream-gap-detected"
    assert sa_check(fid, lambda d: None) == []
    problems = sa_check(fid, lambda d: d["events"][-1].__setitem__(
        "producer_seq", 1_000_000_000))
    assert any("outcome.gaps=" in p for p in problems)
    assert time.monotonic() - start < 5
    # Below the bound, the holes between adjacent positions list exactly.
    small = V.standalone_stream_outcome([first, dict(held[3], producer_seq=5)])
    assert small["gaps"][0]["missing"] == [2, 3, 4]


def test_a_standalone_form_reference_is_the_complete_event_verbatim():
    # Annotations count, and a missing or
    # non-object payload is a mismatch, never a crash.
    assert V._signed_core_bytes(None) is None and V._signed_core_bytes([1]) is None
    fid = "standalone-carriage-inner-annotated"
    payload = sa_fixture(fid)["input"]["payload"]
    stripped = {k: v for k, v in payload.items() if k not in V.PRODUCER_CORE_EXCLUDE}
    assert stripped != payload
    V._STANDALONE_FORMS["test-stripped-form"] = stripped
    try:
        assert any("not the standalone event of 'test-stripped-form' verbatim" in p
                   for p in sa_check(fid, lambda d: d.__setitem__(
                       "standalone_form", "test-stripped-form")))
    finally:
        del V._STANDALONE_FORMS["test-stripped-form"]
    V._STANDALONE_FORMS["standalone-example-1-key-form-signed-valid"] = copy.deepcopy(EX1)
    ex2 = "standalone-carriage-example-2-inner-signature-verifies"
    for mutate in (lambda d: d["input"].pop("payload"),
                   lambda d: d["input"].__setitem__("payload", [1]),
                   lambda d: d["input"].__setitem__("payload", "x")):
        assert any("verbatim" in p for p in sa_check(ex2, mutate))


def test_an_unknown_type_full_event_keeps_the_common_envelope_rules():
    # An unknown type skips the rules of the type, not the common rules.
    fid = "standalone-reader-full-message-passes-both"
    full = dict(sa_fixture(fid)["input"], type="future.type")
    control = V.reader_outcome(full)
    assert control["well_formed"] is True and V.full_event_rule_problems(full) == []
    attachment = {"digest": {"alg": "sha-256", "value": "q" * 43}, "byte_length": 2,
                  "media_type": "image/jpeg"}
    without_payload = {k: v for k, v in full.items() if k != "payload"}
    for bad in (dict(full, attachment=attachment), dict(full, sig=[]),
                # An explicit null is present, and not an object.
                dict(full, sig=None), dict(full, broker_sig=None),
                dict(without_payload, attachment=None)):
        assert V.full_event_rule_problems(bad) != []
        out = V.reader_outcome(bad)
        assert out["well_formed"] is False and out["signature"] is None
    assert any("outcome." in p or "expected=" in p for p in sa_check(
        fid, lambda d: d["input"].update(type="future.type", attachment=attachment)))


def test_a_declared_gap_list_widens_only_its_own_epoch():
    # One long declaration must not expand any other epoch,
    # and a mismatch diagnostic stays bounded.
    held = sa_fixture("standalone-stream-ordered-no-gap")["events"]
    base = held[1]
    stream = base["stream_id"]
    events = []
    for epoch in (1, 2, 3, 4):
        events += [dict(base, stream_epoch=epoch, producer_seq=2,
                        event_id=f"01JB1A0M1N1MA1E5E7NT5F1V{epoch}A"),
                   dict(base, stream_epoch=epoch, producer_seq=30_003,
                        event_id=f"01JB1A0M1N1MA1E5E7NT5F1V{epoch}B")]
    limits = V._declared_missing({"outcome": {"gaps": [
        {"stream_id": stream, "stream_epoch": 1, "missing": list(range(20_000))}]}})
    assert limits == {(stream, 1): 20_000}
    out = V.standalone_stream_outcome(events, limits)
    # 30,000 missing per epoch: over the bound everywhere, listed nowhere.
    assert all("missing" not in g and g["missing_count"] == 30_000 for g in out["gaps"])
    data = {"events": events, "expected": "gap-detected",
            "outcome": {"order": out["order"], "conflicts": [], "gaps": [
                {"stream_id": stream, "stream_epoch": 1, "missing": list(range(20_000))}]}}
    errs = V.validate_standalone_stream(data)
    assert any(e.startswith("outcome.gaps=") for e in errs)
    assert all(len(e) < 1_000 for e in errs)


def test_a_conflicted_position_stays_unresolved_whatever_the_storage_order():
    # Storage order never picks a winner
    # (TRZ-ENV-053, TRZ-ENV-059).
    import itertools
    held = sa_fixture("standalone-stream-position-conflict")["events"]
    first = V.standalone_stream_outcome(held)
    assert any(isinstance(entry, list) and len(entry) == 2
               for entries in first["order"].values() for entry in entries)
    for permutation in itertools.permutations(held):
        assert V.standalone_stream_outcome(list(permutation)) == first
    # A resolved position is a single event id.
    plain = sa_fixture("standalone-stream-ordered-no-gap")["events"]
    assert all(isinstance(e, str) for entries in V.standalone_stream_outcome(plain)["order"].values()
               for e in entries)


def test_a_signature_value_outside_the_profile_is_malformed_without_a_key():
    # The closed §17.2.4 value profile is level (a)
    # (TRZ-ENV-037), with or without a key.
    one_byte = "AA"
    keyed = sa_fixture("standalone-example-1-key-form-signed-valid")["input"]
    unkeyed = sa_fixture("standalone-ulid-actor-signature-unverifiable")["input"]
    for event in (keyed, unkeyed):
        bad = dict(event, sig=dict(event["sig"], value=one_byte))
        assert "TRZ-ENV-037" in rids(bad)
        out = V.reader_outcome(bad)
        assert out["well_formed"] is False and out["signature"] is None
        assert out["carriage"] == "inner_event_malformed"
        extra = dict(event, sig=dict(event["sig"], note="x"))
        assert "TRZ-ENV-037" in rids(extra)
    # A well-formed value that does not verify stays a level (b) result.
    tampered = sa_fixture("standalone-key-form-signature-invalid")["input"]
    assert rids(tampered) == [] and V.reader_outcome(tampered)["signature"] == "invalid"


# --- Minor 3: the check report and the writer verdicts (conformance.md,
# procedure `read`; §12 "Writer verdicts") --------------------------------

def _stream_of(report):
    (stream,) = report["streams"].values()
    return stream


def _core_of(report, index):
    return report["cores"][report["events"][index]["core"]]


def test_a_type_that_breaks_grammar_and_length_reports_both_rules():
    # Each standalone requirement is evaluated on
    # its own, so `com.example:` and 120 uppercase `A` breaks both.
    both = sa_min(type="com.example:" + "A" * 120)
    assert rids(both) == ["TRZ-FAM-181", "TRZ-FAM-182"]
    assert rids(sa_min(type="acme.example:A")) == ["TRZ-FAM-181"]
    assert rids(sa_min(type="acme.example:" + "a" * 120)) == ["TRZ-FAM-182"]
    assert rids(sa_min(type="a" * 64 + ".example:x")) == ["TRZ-FAM-182"]
    entries = V.writer_event_verdicts(both, {"namespaces": ["acme.example"]})
    assert [(e["check"], e["subject"], e["verdict"], e["code"]) for e in entries] == [
        ("standalone_rules", "TRZ-FAM-181", "fail", "application_type_invalid"),
        ("standalone_rules", "TRZ-FAM-182", "fail", "application_type_invalid"),
        ("annotation", None, "pass", None),
        ("version_suffix", None, "not-evaluated", "type_invalid"),
        ("membership", None, "pass", None),
        ("namespace", None, "not-evaluated", "type_invalid")]


def test_the_minor_3_report_of_a_stream_fixture_cannot_be_changed():
    # The validator recomputes every member of `report`: a changed disposition,
    # fork, top-level collision, copy signature, candidate result or local
    # finding fails validation.
    forged = "standalone-stream-forged-line"
    assert sa_check(forged, lambda d: None) == []

    def set_disposition(d, value):
        core = d["report"]["events"][-1]["core"]
        d["report"]["cores"][core]["disposition"] = value
    assert any(p.startswith("report.cores=")
               for p in sa_check(forged, lambda d: set_disposition(d, "member")))
    assert any(p.startswith("report.streams=") for p in sa_check(
        forged, lambda d: _stream_of(d["report"])["forks"].append({"position": [1, 9]})))
    assert any(p.startswith("report.id_collisions=") for p in sa_check(
        forged, lambda d: d["report"]["id_collisions"].append({"event_id": "x"})))
    assert any(p.startswith("report.events=") for p in sa_check(
        forged, lambda d: d["report"]["events"][-1].__setitem__("signature", "valid")))
    assert any(p.startswith("report.streams=") for p in sa_check(
        forged, lambda d: _stream_of(d["report"])["local_findings"].append({})))
    assert any("report is missing" in p or "report must be an object" in p
               for p in sa_check(forged, lambda d: d.pop("report")))
    assert any("not a member of the check report" in p
               for p in sa_check(forged, lambda d: d["report"].__setitem__("verdict", 1)))
    reuse = "standalone-stream-unrelated-signer-reuses-event-id"
    assert any(p.startswith("report.id_collisions=") for p in sa_check(
        reuse, lambda d: d["report"]["id_collisions"].clear()))
    assert any(p.startswith("report.id_collisions=") for p in sa_check(
        reuse, lambda d: d["report"]["id_collisions"][0]["attributed_to"].append("A")))
    contested = "standalone-stream-contested-equivocation"
    assert any(p.startswith("report.streams=") for p in sa_check(
        contested, lambda d: _stream_of(d["report"])["candidates"].reverse()))
    assert any(p.startswith("report.streams=") for p in sa_check(
        contested, lambda d: [c["local_findings"].clear()
                              for c in _stream_of(d["report"])["candidates"]]))
    assert any(p.startswith("report.streams=") for p in sa_check(
        "standalone-stream-uncontested-equivocation-one-event-id",
        lambda d: _stream_of(d["report"])["local_findings"].clear()))


def test_the_forged_line_pair_is_judged_per_copy_in_both_orders():
    # A's valid event and an invalid-only different core
    # under the same event_id: no top-level entry, no equivocation, and the
    # per-copy results stay visible.
    for fid, forged_index in (("standalone-stream-forged-line", -1),
                              ("standalone-stream-forged-line-reversed", 0)):
        report = sa_fixture(fid)["report"]
        events = report["events"]
        assert events[forged_index]["signature"] == "invalid"
        assert [e["signature"] for e in events].count("valid") == 11
        assert _core_of(report, forged_index)["disposition"] == "invalid"
        assert report["id_collisions"] == []
        assert _stream_of(report)["local_findings"] == []
        assert _stream_of(report)["gaps"] == []
    # The same input holds an event_id conflict at minor 2.
    kinds = {c["kind"] for c in sa_fixture("standalone-stream-forged-line")["outcome"]["conflicts"]}
    assert kinds == {"position", "event_id"}


def test_unsigned_and_invalid_copies_of_one_opening_are_one_unsigned_event():
    for fid in ("standalone-stream-unsigned-and-invalid-opening-copies",
                "standalone-stream-unsigned-and-invalid-opening-copies-reversed"):
        report = sa_fixture(fid)["report"]
        assert sorted(e["signature"] for e in report["events"]) == ["invalid", "unsigned"]
        (core,) = report["cores"].values()
        assert core["signature"] == "unsigned" and core["copies"] == [0, 1]
        assert core["disposition"] == "member"
        stream = _stream_of(report)
        assert (stream["authority"], stream["step"]) == ("unauthenticated", 4)
        assert stream["duplicates"] == [{"core": next(iter(report["cores"])), "copies": [0, 1]}]


def test_positionless_reuse_is_a_minor_2_conflict_and_a_minor_3_entry():
    # The same bytes give both results.
    data = sa_fixture("standalone-stream-positionless-id-collision")
    assert data["outcome"] == {"order": {}, "gaps": [],
                               "conflicts": [{"kind": "event_id",
                                              "event_id": data["events"][0]["event_id"]}]}
    report = data["report"]
    assert report["streams"] == {}
    (entry,) = report["id_collisions"]
    assert sorted(c["copies"] for c in entry["cores"]) == [[0], [1]]
    assert entry["attributed_to"] == []
    assert all(c["disposition"] is None for c in report["cores"].values())


def test_contested_id_entries_name_the_authors_they_are_attributed_to():
    a = sa_fixture("standalone-stream-contested-equivocation")
    actor_a = a["events"][0]["actor"]["id"]
    (entry,) = a["report"]["id_collisions"]
    assert len(entry["cores"]) == 2 and entry["attributed_to"] == [actor_a]
    b = sa_fixture("standalone-stream-contested-equivocation-third-core-reversed")
    (entry,) = b["report"]["id_collisions"]
    assert len(entry["cores"]) == 3 and entry["attributed_to"] == [actor_a]
    under_a = next(c for c in _stream_of(b["report"])["candidates"] if c["author"] == actor_a)
    assert [f["finding"] for f in under_a["local_findings"]] == ["equivocation"]
    u = sa_fixture("standalone-stream-uncontested-equivocation-one-event-id")["report"]
    assert u["id_collisions"] == []
    assert [(f["finding"], f["criterion"]) for f in _stream_of(u)["local_findings"]] == [
        ("equivocation", "event_id")]


def test_the_report_does_not_depend_on_the_storage_order():
    import itertools
    # Valid openings by A and B, an unsigned opening by C, and B's core under
    # the event_id that A's two cores share.
    events = sa_fixture("standalone-stream-mixed-openings")["events"][1:3] \
        + sa_fixture("standalone-stream-contested-equivocation-third-core")["events"][2:]
    first = V._order_free(V.check_report(events))
    for permutation in itertools.permutations(events):
        assert V._order_free(V.check_report(list(permutation))) == first
    # A checker whose result depends on the order is reported.
    original = V.check_report
    try:
        V.check_report = lambda ev, *a, **k: original(ev[:1], *a, **k)
        assert V.storage_order_problems(events, None, None, original(events)) != []
    finally:
        V.check_report = original


def test_anchors_select_step_1_and_are_checked():
    fid = "standalone-stream-checkpoint-other-actors"
    stream = _stream_of(sa_fixture(fid)["report"])
    assert (stream["authority"], stream["step"], stream["first_author"]) == (
        "authenticated", 1, None)
    assert any("anchors must be an object" in p
               for p in sa_check(fid, lambda d: d.__setitem__("anchors", [])))
    assert any("names no stream" in p for p in sa_check(
        fid, lambda d: d.__setitem__("anchors", {"01JB2S00000000000000000000": {"author": B}})))
    key = next(iter(sa_fixture(fid)["anchors"]))
    assert any("position must be" in p for p in sa_check(fid, lambda d: d["anchors"][key].__setitem__(
        "position", {"stream_epoch": 1})))
    assert any("not a ULID or a key-form" in p for p in sa_check(
        fid, lambda d: d["anchors"][key].__setitem__("author", 7)))
    assert any("with a required author" in p for p in sa_check(
        fid, lambda d: d["anchors"][key].pop("author")))
    # Without the anchor the same events give another verification
    # configuration and another result (TRZ-ENV-080).
    assert any(p.startswith("report.") for p in sa_check(fid, lambda d: d.pop("anchors")))
    # A ULID anchor without a held key gives an unauthenticated walk.
    events = sa_fixture(fid)["events"]
    report = V.check_report(events, None, {key: {"author": B}})
    assert _stream_of(report)["authority"] == "unauthenticated"


def test_check_report_never_crashes_on_malformed_input():
    good = sa_fixture("standalone-stream-two-valid-openings")["events"]
    dup = V.loads_json_document('{"schema": "trenza.event", "schema": "trenza.event"}')
    junk = [None, 7, [], {}, {"type": 5}, {"actor": "x"}, dup,
            dict(good[0], type=["x"]), dict(good[0], stream_epoch="1"), dict(good[0], actor=None)]
    for anchors in (None, [], {"x": 1}, {good[0]["stream_id"]: {"author": 7}},
                    {good[0]["stream_id"]: {"author": B, "position": [1, 2]}},
                    {good[0]["stream_id"]: {"author": B, "position": {"stream_epoch": "x"}}}):
        report = V.check_report(good + junk, None, anchors, {})
        assert [e["well_formed"] for e in report["events"][2:]] == [False] * len(junk)
    assert V.check_report("not a list")["events"] == []
    assert [e["check"] for e in V.writer_event_verdicts(None, {})] == ["output"]
    assert V.writer_event_verdicts(dup, {})[0]["code"] == "json_domain_violation"
    for ctx in (None, [], {"namespaces": "a"}, {"defines_types": [1]}, {"schema_minor": 1},
                {"schema_minor": True}, {"extra": 1}):
        assert V.writer_context_problems(ctx) != []
    fid = "standalone-check-message-no-context"
    assert any("writer_context must be an object" in p
               for p in sa_check(fid, lambda d: d.pop("writer_context")))
    assert sa_check(fid, lambda d: d.__setitem__("input", [])) == ["input must be an event object"]


def test_a_check_case_cannot_state_a_wrong_writer_verdict():
    fid = "standalone-check-suffix-v1-writer-minor-3"
    assert sa_check(fid, lambda d: None) == []
    assert any(p.startswith("report.events=") for p in sa_check(
        fid, lambda d: d["report"]["events"][0]["writer"][2].__setitem__("verdict", "pass")))
    assert any(p.startswith("report.events=") for p in sa_check(
        fid, lambda d: d["report"]["events"][0]["writer"].pop()))
    assert any(p.startswith("report.writer=") for p in sa_check(
        fid, lambda d: d["report"]["writer"].pop(0)))
    # The writer catalog and rules follow writer_context.schema_minor.
    assert any(p.startswith("report.events=") for p in sa_check(
        fid, lambda d: d["writer_context"].__setitem__("schema_minor", 2)))
    assert any("expected='reject'" in p
               for p in sa_check(fid, lambda d: d.__setitem__("expected", "reject")))


def test_writer_verdicts_follow_the_controlling_minor():
    y_v1 = sa_fixture("standalone-check-suffix-v1-writer-minor-3")["input"]
    checks = {2: [], 3: ["version_suffix"], None: ["version_suffix"]}
    for minor, suffix in checks.items():
        ctx = {"namespaces": ["com.example"]} | ({"schema_minor": minor} if minor else {})
        entries = V.writer_event_verdicts(y_v1, ctx)
        assert [e["check"] for e in entries if e["check"] == "version_suffix"] == suffix
    notice = sa_fixture("standalone-check-catalog-too-old")["input"]
    assert V.writer_event_verdicts(notice, {"schema_minor": 3})[-1]["code"] == "reserved_type_name"
    assert V.writer_event_verdicts(notice, {"schema_minor": 4})[-1]["code"] == "catalog_too_old"
    message = sa_fixture("standalone-check-message-no-context")["input"]
    assert V.writer_event_verdicts(message, {"schema_minor": 4})[-1]["verdict"] == "pass"
    for name, ok in (("com.example:s.v2", True), ("com.example:s.v10", True),
                     ("com.example:s.v1", False), ("com.example:s.v02", False),
                     ("com.example:s.v0", False), ("com.example:v1", True),
                     ("com.example:s.va", True)):
        assert V.version_suffix_ok(name) is ok, name
    ctx = V.writer_context_verdicts({"namespaces": [], "defines_types": ["b", "a", "x:y", "a"]})
    assert [(e["check"], e["subject"], e["verdict"]) for e in ctx] == [
        ("namespaces", None, "fail"), ("intent", "a", "fail"), ("intent", "b", "fail"),
        ("outside_format", None, "not-evaluated")]
    long_ns = ".".join(["a" * 63, "b" * 62])
    assert V.namespace_declaration_ok(long_ns) and not V.namespace_declaration_ok(long_ns + "c")


def _writer_corpus():
    import requirement_ids as R
    fixtures = R.load_fixtures(V.REPO_ROOT)
    model, findings = R.check_roles(V.REPO_ROOT, R.collect(V.REPO_ROOT)[0],
                                    R.parse_retired((V.REPO_ROOT / R.INDEX).read_text("utf-8")))
    return fixtures, model.fixtures_of("writer", fixtures)


def test_a_writer_only_claim_writes_an_application_type_after_substitution():
    # A claim limited to acme.example exercises an
    # application-type write after the substitution; a claim without
    # namespaces sends the input unchanged and its namespace verdict is a
    # non-failing not-evaluated.
    fixtures, candidates = _writer_corpus()
    assert not any(fixtures[f].get("shape") == "standalone-check" for f in candidates)
    acme = {"schema_minor": 3, "namespaces": ["acme.example"]}
    selection = V.write_selection(fixtures, candidates, acme)
    app = {fid: e["type"] for fid, e in selection.items() if ":" in e["type"]}
    assert app["write-minimal-application-type"] == "acme.example:a"
    assert app["standalone-minimal-five-members-valid"] == "acme.example:door_opened"
    for fid in app:
        entries = V.writer_event_verdicts(selection[fid], acme, 3)
        assert ("namespace", "pass") in {(e["check"], e["verdict"]) for e in entries}
        assert not V.write_output_fails(selection[fid], acme)
    bare = {"schema_minor": 3}
    selection = V.write_selection(fixtures, candidates, bare)
    door = selection["standalone-minimal-five-members-valid"]
    assert door["type"] == "com.example:door_opened"
    entries = V.writer_event_verdicts(door, bare, 3)
    assert ("namespace", "not-evaluated", "missing_context") in {
        (e["check"], e["verdict"], e["code"]) for e in entries}
    assert not V.write_output_fails(door, bare)
    # A failing claim check runs no write.
    assert V.write_selection(fixtures, candidates, {"schema_minor": 3, "namespaces": []}) == {}
    assert V.write_selection(fixtures, candidates,
                             {"schema_minor": 3, "defines_types": ["message"]}) == {}


def test_a_versioned_application_type_reaches_a_writer_only_claim():
    # TRZ-FAM-237: a valid versioned type survives the namespace
    # substitution and is in the effective minor-3 selection of a writer-only
    # claim with a declared non-default namespace; a well-formed output whose
    # suffix is invalid at minor 3 fails version_suffix_invalid.
    fid = "standalone-versioned-application-type-valid"
    fixtures, candidates = _writer_corpus()
    assert fid in candidates
    claim = {"schema_minor": 3, "namespaces": ["acme.example"]}
    selection = V.write_selection(fixtures, candidates, claim)
    sent = selection[fid]
    assert sent["type"] == "acme.example:sensor.v2"
    verdicts = {(e["check"], e["verdict"]) for e in V.writer_event_verdicts(sent, claim, 3)}
    assert ("version_suffix", "pass") in verdicts and ("namespace", "pass") in verdicts
    assert not V.write_output_fails(sent, claim)
    returned = dict(sent, type="acme.example:sensor.v02")
    assert V.standalone_rule_problems(returned) == []
    entries = V.writer_event_verdicts(returned, claim, 3)
    assert [(e["check"], e["verdict"], e["code"]) for e in entries if e["verdict"] != "pass"] == [
        ("version_suffix", "fail", "version_suffix_invalid")]
    assert V.write_output_fails(returned, claim)
    # At minor 2 the suffix check does not run: the same output has no
    # version_suffix entry and fails no verdict.
    minor_2 = dict(claim, schema_minor=2)
    assert "version_suffix" not in {e["check"] for e in V.writer_event_verdicts(returned, minor_2, 2)}
    assert not V.write_output_fails(returned, minor_2)
    # A namespace of 126 characters makes the substituted type too long, so
    # the input is not eligible (conformance.md, "Writer claims").
    long_ns = {"schema_minor": 3, "namespaces": [".".join(["a" * 63, "b" * 62])]}
    assert fid not in V.write_selection(fixtures, candidates, long_ns)


def test_a_writer_claim_is_graded_on_the_bytes_that_write_returns():
    # A matching failing verdict passes a check case; the
    # same verdict on the bytes that `write` returns fails the writer claim.
    check = sa_fixture("standalone-check-suffix-v1-writer-minor-3")
    assert V.validate_standalone_check(check) == []
    assert check["report"]["events"][0]["writer"][2]["code"] == "version_suffix_invalid"
    claim = {"schema_minor": 3, "namespaces": ["com.example"]}
    returned = {k: v for k, v in check["input"].items() if k != "sig"}
    assert V.write_output_fails(returned, claim)
    assert not V.write_eligible(returned, claim)
    assert not V.write_output_fails(returned, dict(claim, schema_minor=2))


def test_a_check_case_states_its_bytes_as_input_only():
    # The request sends the JCS bytes of
    # `input`, so `input_text` would grade other bytes.
    assert sa_check("standalone-check-message-no-context",
                    lambda d: d.__setitem__("input_text", "null")) == [
        "a standalone-check fixture states its bytes as `input` only, found ['input_text']"]


def test_the_duplicate_baseline_needs_only_ed25519():
    # No stream fixture depends on an
    # optional algorithm, except the es256 X-recovery pair that conformance.md selects
    # only for a reader claim with es256 (TRZ-CNF-015).
    es256 = {"standalone-stream-succession-example-unrelated-recovery-es256",
             "standalone-stream-succession-example-unrelated-recovery-es256-reversed"}
    for f in FIXDIR.glob("standalone-stream-*.json"):
        data = _json.loads(f.read_text(encoding="utf-8"))
        algs = {e.get("sig", {}).get("alg", "ed25519") for e in data.get("events", [])}
        assert algs <= {"ed25519"} or f.stem in es256, f.name
        assert V.es256_dependent(data) == (f.stem in es256), f.name


def test_a_control_character_does_not_hide_the_type_rules():
    # Each standalone rule is evaluated on its
    # own, so a control character, the grammar and the length bound are all
    # reported.
    bad = sa_min(type="com.example:" + "a" * 120 + "\n")
    assert len(bad["type"]) == 133
    assert rids(bad) == ["TRZ-FAM-018", "TRZ-FAM-181", "TRZ-FAM-182"]
    entries = V.writer_event_verdicts(bad, {})
    assert [e["subject"] for e in entries if e["check"] == "standalone_rules"] == [
        "TRZ-FAM-018", "TRZ-FAM-181", "TRZ-FAM-182"]
    # A protocol-type name with a control character breaks only TRZ-FAM-018.
    assert rids(sa_min(type="mess\nage")) == ["TRZ-FAM-018"]


def test_fixtures_state_their_request_bytes_in_one_member():
    # The request byte precedence never
    # selects bytes other than the ones the validator judges.
    stream = "standalone-stream-valid-and-invalid-copies-duplicate"
    for member, value in (("input_text", "null"), ("input", {}), ("inputs", [])):
        assert sa_check(stream, lambda d, m=member, v=value: d.__setitem__(m, v)) == [
            f"a standalone-stream fixture states its bytes as `events` only, found ['{member}']"]
    check = "standalone-check-message-no-context"
    for member, value in (("input_text", "null"), ("inputs", []), ("events", [])):
        assert sa_check(check, lambda d, m=member, v=value: d.__setitem__(m, v)) == [
            f"a standalone-check fixture states its bytes as `input` only, found ['{member}']"]


def test_the_fixture_report_leaves_out_key_records():
    # The fixture report is the check report
    # without `key_records`, which procedure `read` requires to be [] here.
    text = (V.REPO_ROOT / "docs" / "conformance.md").read_text(encoding="utf-8")
    assert "every member except\n`key_records` and `carried`" in text
    for fid in ("standalone-stream-valid-and-invalid-copies-duplicate",
                "standalone-check-message-no-context"):
        for member in ("key_records", "carried"):
            assert member not in sa_fixture(fid)["report"]
            assert any("not a member of the check report" in p for p in sa_check(
                fid, lambda d: d["report"].__setitem__(member, [])))


def test_a_fixture_without_a_jcs_form_is_refused():
    # The request sends JCS bytes, so a
    # lone surrogate makes a fixture unsendable, whatever report it states.
    check = "standalone-check-message-no-context"

    def lone(d):
        d["input"]["subject"] = "\ud800"
        report = V.check_report([d["input"]], None, None, d["writer_context"])
        d["report"], d["expected"] = report, "reject"
    assert V._jcs_or_none({"subject": "\ud800"}) is None
    assert any(p.startswith("no check request can carry the fixture: $.subject")
               or "input" in p and "surrogate" in p for p in sa_check(check, lone))
    assert sa_check(check, lone) and all(p.startswith("no check request can carry the fixture")
                                         for p in sa_check(check, lone))
    stream = "standalone-stream-valid-and-invalid-copies-duplicate"
    errs = sa_check(stream, lambda d: d["events"][1].__setitem__("subject", "\ud800"))
    assert errs and all(p.startswith("no check request can carry the fixture") for p in errs)
    assert any("events[1]" in p for p in errs)


def _repeated(fid, path, key, value):
    """The fixture `fid` as a fixture file holding a real repeated member name
    `key` at `path`, loaded by the fixture parser."""
    data = sa_fixture(fid)
    target = data
    for step in path:
        target = target[step]
    target[key] = value
    text = _json.dumps(data)
    needle = _json.dumps(key) + ": " + _json.dumps(value)
    assert text.count(needle) == 1
    return V.loads_json_document(text.replace(needle, needle + ", " + needle))


def test_a_repeated_member_in_request_bytes_refuses_the_fixture():
    # The request carries JCS bytes, which keep one member of a
    # repeated name, so the validator refuses the fixture before grading,
    # even when the stated report matches the parsed object.
    check = _repeated("standalone-check-message-no-context", ["input"], "subject", "x")
    assert check["input"].duplicate_name == "subject"
    check["report"] = V.check_report([check["input"]], None, None, check["writer_context"])
    check["expected"] = "reject"
    assert check["report"]["events"][0]["well_formed"] is False
    errs = V.standalone_fixture_problems(check)
    assert errs and all(p.startswith("no check request can carry the fixture") for p in errs)
    assert any("repeated" in p or "duplicate" in p for p in errs), errs
    for fid, path in (("standalone-stream-valid-and-invalid-copies-duplicate", ["events", 0]),
                      ("standalone-stream-checkpoint-other-actors", ["anchors"]),
                      ("standalone-check-suffix-v1-writer-minor-2", ["writer_context"]),
                      ("standalone-example-1-key-form-signed-valid", ["input"])):
        data = _repeated(fid, path, "zz", 1)
        errs = V.standalone_fixture_problems(data)
        assert errs and errs[0].startswith("no check request can carry the fixture"), (fid, errs)
    # The committed repeated-member case states its bytes as input_text.
    assert V.standalone_fixture_problems(sa_fixture("standalone-duplicate-member-rejected")) == []


# --- Key succession (PROTOCOL.md §4.8 "Key succession") --------

KS_EXAMPLE = "standalone-stream-succession-example"


def _ks_event(**over):
    """A positioned key.succession of the example of PROTOCOL.md Appendix B.4 (A's opening
    commitment), unsigned unless `over` gives a sig."""
    event = {k: v for k, v in sa_fixture(KS_EXAMPLE)["events"][0].items() if k != "sig"}
    event.update(over)
    return event


def test_the_succession_payload_schema_names_each_broken_rule():
    a = _ks_event()["payload"]["from"]
    kid = _ks_event()["payload"]["next_key_id"]
    assert rids(_ks_event()) == []
    assert rids(_ks_event(payload={"from": a, "to": a})) == []      # no form, still well-formed
    for payload, want in (({"from": a}, ["TRZ-FAM-240"]),
                          ({"next_key_id": kid}, ["TRZ-FAM-240"]),
                          ({"from": a, "next_key_id": kid, "x": 1}, ["TRZ-FAM-240"]),
                          ({"from": "01JB1A0ACT0R2B4C6D8E0F2G4H", "next_key_id": kid},
                           ["TRZ-FAM-241"]),
                          ({"from": a, "to": "key:ed25519:abc"}, ["TRZ-FAM-241"]),
                          ({"from": a, "next_key_id": kid + "A"}, ["TRZ-FAM-241"]),
                          ({"from": a, "next_key_id": 7}, ["TRZ-FAM-241"]),
                          ([a], ["TRZ-FAM-240"]), ("text", ["TRZ-FAM-240"])):
        assert rids(_ks_event(payload=payload)) == want, payload
    assert rids(_ks_event(content_type="application/ld+json")) == ["TRZ-FAM-242"]
    assert rids(_ks_event(content_type="application/json")) == []
    no_body = _ks_event()
    del no_body["payload"]
    assert rids(no_body) == ["TRZ-FAM-196", "TRZ-FAM-240"]


def test_the_succession_catalog_follows_the_selected_minor():
    broken = _ks_event(payload={"from": _ks_event()["payload"]["from"]})
    assert V.type_class("key.succession", 2) == "unknown-protocol"
    assert V.type_class("key.succession", 3) == V.type_class("key.succession") == "format"
    assert V.standalone_rule_problems(broken, 2) == []
    assert rids(broken) == ["TRZ-FAM-240"]
    # Row 5 takes the carrier's minor, never the inner minor (TRZ-FAM-247).
    for inner_minor in (None, 2, 3):
        inner = dict(broken) if inner_minor is None else dict(broken, schema_minor=inner_minor)
        assert V.carrier_refusal(dict(V.REFERENCE_CARRIER, payload=inner)) is None
        assert V.carrier_refusal(dict(V.REFERENCE_CARRIER, payload=inner,
                                      schema_minor=3))[0] == "inner_event_malformed"
    # The reader result of the inner event
    # does not follow the carrier's minor (TRZ-CNF-011, TRZ-ENV-039).
    assert V.carriage_inner_signature(dict(V.REFERENCE_CARRIER, payload=broken)) is None
    assert V.carriage_inner_signature(dict(V.REFERENCE_CARRIER, payload=broken,
                                           schema_minor=3)) is None


def test_a_directly_submitted_succession_follows_the_event_minor():
    valid = sa_fixture("event-schema-key-succession-minor-3-valid")["input"]
    assert V.validate_event(valid) == []
    for minor in (None, 0, 2):
        event = dict(valid, schema_minor=minor) if minor is not None else \
            {k: v for k, v in valid.items() if k != "schema_minor"}
        assert any("not allowed for actor.kind" in e and "type_not_allowed_for_kind" in e
                   for e in V.validate_event(event)), minor
    broken = dict(valid, payload={"from": valid["payload"]["from"]})
    assert any("key.succession payload" in e for e in V.validate_event(broken))
    assert V.validate_event(dict(valid, payload=[1])) != []


def _ks_stream(*events, anchors=None, keys=None):
    return _stream_of(V.check_report(list(events), keys, anchors))


def test_a_changed_succession_result_fails_validation():
    # The effective author, a disposition and the branch membership are
    # pinned. A changed value fails even when `expected` stays the same.
    assert sa_check(KS_EXAMPLE, lambda d: None) == []

    def author(d):
        _stream_of(d["report"])["successions"][-1]["author"] = \
            _stream_of(d["report"])["successions"][0]["author"]
    problems = sa_check(KS_EXAMPLE, author)
    assert problems and all(p.startswith("report.streams=") for p in problems)
    fork = "standalone-stream-succession-two-recoveries-and-successor-event"
    assert sa_check(fork, lambda d: None) == []

    def branch(d):
        branches = _stream_of(d["report"])["forks"][0]["branches"]
        branches[0]["event_ids"], branches[1]["event_ids"] = \
            branches[1]["event_ids"], branches[0]["event_ids"]
    assert any(p.startswith("report.streams=") for p in sa_check(fork, branch))
    assert any(p.startswith("report.streams=") for p in sa_check(
        fork, lambda d: _stream_of(d["report"])["forks"][0]["members"].pop()))
    assert any(p.startswith("report.streams=") for p in sa_check(
        fork, lambda d: _stream_of(d["report"])["forks"].clear()))
    assert any(p.startswith("report.cores=") for p in sa_check(
        "standalone-stream-succession-recovery-against-handoff",
        lambda d: [c.__setitem__("disposition", "refused-succession")
                   for c in d["report"]["cores"].values() if c["disposition"] == "superseded"]))


def test_the_succession_step_follows_the_form_rules():
    fixture = sa_fixture("standalone-stream-succession-two-handoffs-one-honors")
    by_label = {e["event_id"]: e for e in fixture["events"]}
    events = list(by_label.values())
    stream = _ks_stream(*events)
    assert [s["form"] for s in stream["successions"]] == ["commitment", "handoff"]
    # Without the commitment both handoffs are admissible in A's walk and
    # fork, so B's event is after-fork there and B is not subsumed: two
    # candidates with valid signatures (TRZ-ENV-099, TRZ-ENV-100).
    stream = _ks_stream(*events[1:])
    assert stream["authority"] == "contested"
    (fork,) = stream["candidates"][[c["author"] for c in stream["candidates"]].index(
        events[1]["actor"]["id"])]["forks"]
    assert len(fork["branches"]) == 2 and stream["forks"] == []
    # A recovery that commits to its own key has no form.
    ex = sa_fixture(KS_EXAMPLE)["events"]
    core = V._read_copies([ex[2]], None)[1]
    (recovery,) = core.values()
    assert V.succession_form(recovery) == "recovery"
    for payload in ({**ex[2]["payload"], "next_key_id": V._key_id_of(ex[2]["payload"]["to"])},
                    {"from": ex[2]["payload"]["to"], "to": ex[2]["payload"]["to"]}):
        assert V.succession_form(dict(recovery, payload=payload)) is None
    for state in ("unsigned", "invalid", "unverifiable"):
        assert V.succession_form(dict(recovery, signature=state)) is None
    assert V.succession_form(dict(recovery, position=None)) is None
    assert V.succession_form(dict(recovery, actor="01JB1A0ACT0R2B4C6D8E0F2G4H")) is None
    assert V.succession_form(dict(recovery, type="message")) is None


def test_the_checkpoint_states_the_incoming_commitment():
    fid = "standalone-stream-succession-checkpoint-at-recovery"
    assert sa_check(fid, lambda d: None) == []
    key = next(iter(sa_fixture(fid)["anchors"]))
    # Without the commitment the recovery is refused: another configuration.
    assert any(p.startswith("report.") for p in sa_check(
        fid, lambda d: d["anchors"][key].pop("commitment")))
    for bad in (None, 7, "abc", sa_fixture(fid)["anchors"][key]["commitment"] + "A"):
        assert any("commitment=" in p and "content-derived key_id" in p for p in sa_check(
            fid, lambda d: d["anchors"][key].__setitem__("commitment", bad))), bad
    assert any("with a required author" in p for p in sa_check(
        fid, lambda d: d["anchors"][key].__setitem__("extra", 1)))
    events = sa_fixture(fid)["events"]
    # A malformed anchor anchors nothing (anchors_problems reports it).
    assert V._anchor_of({key: {"author": events[0]["payload"]["from"], "commitment": []}},
                        key) is None


def test_candidate_subsumption_needs_a_succession():
    fid = "standalone-stream-succession-commitment-and-recovery-no-opening"
    stream = _stream_of(sa_fixture(fid)["report"])
    assert (stream["authority"], stream["step"]) == ("provisional", 6)
    events = sa_fixture(fid)["events"]
    # Without A's commitment, B's recovery is refused in B's walk and A has
    # no event: B is the only candidate.
    stream = _ks_stream(*events[1:])
    assert stream["first_author"] == events[1]["actor"]["id"]
    # Without the recovery, A and B are two candidates with valid signatures.
    stream = _ks_stream(events[0], events[2])
    assert stream["authority"] == "contested"
    assert all(set(c) == set(V.CANDIDATE_MEMBERS) for c in stream["candidates"])


def test_the_writer_result_is_recomputed():
    fid = "standalone-stream-succession-recovery-reuses-event-id"
    assert sa_check(fid, lambda d: None) == []
    for wrong in ("conformant", [], [{"write": 2, "breaks": ["TRZ-ENV-073"]}],
                  [{"write": 1, "breaks": ["TRZ-ENV-073", "TRZ-ENV-124"]}], None):
        assert any(p.startswith("writer_result=") for p in sa_check(
            fid, lambda d: d.__setitem__("writer_result", wrong))), wrong
    ok = "standalone-stream-succession-successor-continues"
    # B's writes are conformant; A's E3 after A's own handoff is not.
    assert sa_fixture(ok)["writer_result"] == [{"write": 2, "breaks": ["TRZ-ENV-128"]}]
    events = sa_fixture(ok)["events"]
    # Written in another order, the old author's event at 3 comes after the
    # successor's: it is A's re-emission, not an exception.
    reordered = events[:2] + events[3:] + [events[2]]
    assert V.scenario_writer_result(reordered) == [
        {"write": 4, "breaks": ["TRZ-ENV-051", "TRZ-ENV-073", "TRZ-ENV-128"]}]
    # A copy of an earlier core is not a new write (TRZ-ENV-077).
    assert V.scenario_writer_result(events + [events[0]]) == sa_fixture(ok)["writer_result"]
    # A recovery written later does not
    # excuse the successor's earlier write at a position of the replaced
    # author, and the successor continues at p+1 (TRZ-ENV-129).
    c1, h2, e3, r2, e4 = events
    assert V.scenario_writer_result([c1, h2, e3, e4, r2]) == [
        {"write": 2, "breaks": ["TRZ-ENV-128"]},
        {"write": 3, "breaks": ["TRZ-ENV-051", "TRZ-ENV-073"]}]
    # A signed copy written later does not
    # change the finding of an earlier write (signature state at write time).
    two = sa_fixture("standalone-stream-succession-two-commitments")["events"]
    a1, c2b, c2c, a3 = two
    unsigned = {k: v for k, v in c2b.items() if k != "sig"}
    # The signed copy at index 4 signs a second succession of
    # the same key at that position, so TRZ-ENV-122 lands there; an ordinary
    # repeat of an already signed core adds nothing.
    assert V.scenario_writer_result([a1, unsigned, c2c, a3, c2b]) == [
        {"write": 2, "breaks": ["TRZ-ENV-051", "TRZ-ENV-073"]},
        {"write": 4, "breaks": ["TRZ-ENV-122"]}]
    assert V.scenario_writer_result(two + [c2b, c2c]) == \
        sa_fixture("standalone-stream-succession-two-commitments")["writer_result"]
    second = sa_fixture("standalone-stream-succession-second-commitment")["events"]
    c1, c2, r3, b4 = second
    assert V.scenario_writer_result(second) == [{"write": 1, "breaks": ["TRZ-ENV-121"]}]
    bare = {k: v for k, v in c1.items() if k != "sig"}
    # With the first commitment unsigned when the second is written, no
    # commitment is in force then: no TRZ-ENV-121, and the signed copy written
    # last, at the opening where nothing is in force, adds none. The second
    # commitment (to C) is then in force, so B's recovery is not admissible
    # and B's two writes have no succession (TRZ-ENV-127, TRZ-ENV-128).
    assert V.scenario_writer_result([bare, c2, r3, b4, c1]) == [
        {"write": 2, "breaks": ["TRZ-ENV-127", "TRZ-ENV-128"]},
        {"write": 3, "breaks": ["TRZ-ENV-127", "TRZ-ENV-128"]}]
    # A copy that first signs a second commitment while one is in force
    # breaks TRZ-ENV-121 at its own index.
    c2_bare = {k: v for k, v in c2.items() if k != "sig"}
    assert V.scenario_writer_result([c1, c2_bare, r3, b4, c2]) == [
        {"write": 4, "breaks": ["TRZ-ENV-121"]}]
    # After a recovery at 3, B continues at 4; 2 and 5 break
    # TRZ-ENV-129.
    back = sa_fixture("standalone-stream-succession-successor-writes-backward")["events"]
    k1, r3, b2 = back
    b4, b5 = (dict(b2, producer_seq=n, event_id=b2["event_id"][:-2] + f"{n:02d}")
              for n in (4, 5))
    assert V.scenario_writer_result([k1, r3, b2]) == [
        {"write": 2, "breaks": ["TRZ-ENV-127", "TRZ-ENV-128", "TRZ-ENV-129"]}]
    assert V.scenario_writer_result([k1, r3, {k: v for k, v in b4.items() if k != "sig"}]) \
        == "conformant"
    assert V.scenario_writer_result([k1, r3, {k: v for k, v in b5.items() if k != "sig"}]) \
        == [{"write": 2, "breaks": ["TRZ-ENV-129"]}]
    skip = sa_fixture("standalone-stream-succession-successor-skips-position")
    assert skip["writer_result"] == [{"write": 2, "breaks": ["TRZ-ENV-128"]},
                                     {"write": 4, "breaks": ["TRZ-ENV-129"]}]
    assert any(p.startswith("writer_result=") for p in sa_check(
        "standalone-stream-succession-successor-skips-position",
        lambda d: d.__setitem__("writer_result", "conformant")))


def _events(name):
    return sa_fixture(f"standalone-stream-succession-{name}")["events"]


def test_every_writer_rule_is_judged_on_the_written_prefix():
    # Each writer rule of the
    # scenario is judged on the history written so far, at the index that
    # first makes it true, in order and out of order.
    W = V.scenario_writer_result
    # TRZ-ENV-051, TRZ-ENV-073 (position part): the second core at a used
    # position is the one flagged, whichever comes second.
    c1, e1, o2 = _events("ordinary-event-at-used-position")
    assert W([c1, e1, o2]) == [{"write": 2, "breaks": [
        "TRZ-ENV-051", "TRZ-ENV-073", "TRZ-ENV-127", "TRZ-ENV-128"]}]
    assert W([c1, o2, e1]) == [{"write": 1, "breaks": ["TRZ-ENV-127", "TRZ-ENV-128"]},
                               {"write": 2, "breaks": ["TRZ-ENV-051", "TRZ-ENV-073"]}]
    # TRZ-ENV-073 (identifier part) and TRZ-ENV-124: only the later write.
    c1, e1, e2, b3 = _events("recovery-reuses-event-id")
    assert W([c1, e1, e2, b3]) == [{"write": 2, "breaks": ["TRZ-ENV-073", "TRZ-ENV-124"]}]
    assert W([c1, e2, e1, b3]) == [{"write": 2, "breaks": [
        "TRZ-ENV-051", "TRZ-ENV-073", "TRZ-ENV-128"]}]
    # TRZ-ENV-123: the exemption covers the recovery, not a write after it.
    c1, e1, e2, b3 = _events("recovery-at-used-position")
    assert W([c1, e1, e2, b3]) == "conformant"
    assert W([c1, e2, e1, b3]) == [{"write": 2, "breaks": [
        "TRZ-ENV-051", "TRZ-ENV-073", "TRZ-ENV-128"]}]
    # TRZ-ENV-077: a copy is no new write.
    example = _events("example")
    assert W(example) == W(example + [example[1], example[2]]) == "conformant"
    # TRZ-ENV-127, TRZ-ENV-128: a new key before its
    # admissible succession, at a fresh position.
    c1, m2, m4, r3 = _events("successor-writes-fresh-position-before-recovery")
    assert W([c1, m2, m4, r3]) == [{"write": 2, "breaks": ["TRZ-ENV-127", "TRZ-ENV-128"]}]
    assert W([c1, m2, r3, m4]) == "conformant"
    # The authority that judges a write comes from the history
    # before it, so B's early write cannot make the stream contested and so
    # escape TRZ-ENV-127 and TRZ-ENV-128.
    c2, r3, b4 = _events("commitment-and-recovery-no-opening")
    assert W([c2, r3, b4]) == "conformant"
    assert W([c2, b4, r3]) == [{"write": 1, "breaks": ["TRZ-ENV-127", "TRZ-ENV-128"]}]
    # TRZ-ENV-121 and TRZ-ENV-122, TRZ-ENV-129: see
    # test_the_writer_result_is_recomputed (in order, out of order, and
    # copies that first sign a core).


def test_the_writer_catalog_selects_the_succession_payload_schema():
    # The writer's standalone rules use the
    # writer's catalog; the reader's level (a) stays the reader's.
    broken = sa_fixture("standalone-check-key-succession-payload-broken-writer-minor-2")["input"]
    two = {e["check"]: e for e in V.writer_event_verdicts(broken, {"schema_minor": 2})}
    three = {e["check"]: e for e in V.writer_event_verdicts(broken, {"schema_minor": 3})}
    assert two["standalone_rules"]["verdict"] == "pass"
    assert two["membership"]["code"] == "reserved_type_name"
    assert three["standalone_rules"]["code"] == "TRZ-FAM-240"
    assert three["membership"]["verdict"] == "pass"
    for minor in (2, 3):
        fid = f"standalone-check-key-succession-payload-broken-writer-minor-{minor}"
        assert sa_fixture(fid)["report"]["events"][0]["well_formed"] is False
        assert sa_check(fid, lambda d: None) == []


def test_succession_checks_never_crash_on_malformed_input():
    good = sa_fixture(KS_EXAMPLE)["events"]
    weird = [dict(good[2], payload=p) for p in
             (None, [], "x", {"from": None, "to": ["x"]}, {"to": {}}, {"from": 1, "next_key_id": {}})]
    junk = [None, 7, {"type": "key.succession"}, dict(good[0], actor={"id": 5})]
    for anchors in (None, {good[0]["stream_id"]: {"author": 7, "commitment": 5}},
                    {good[0]["stream_id"]: {"author": good[0]["actor"]["id"], "commitment": []}}):
        V.check_report(good + weird + junk, None, anchors, {})
        V.scenario_writer_result(good + weird + junk, None, anchors)
    for event in weird + junk:
        V.standalone_rule_problems(event)
        V.standalone_rule_problems(event, 2)
        V.reader_outcome(event, minor="x")
        if isinstance(event, dict):
            V.validate_event(event)
    assert V.scenario_writer_result("x") == "conformant"
    for value in (None, [1], {"x": 1}, 7.5):
        V.type_class(value, 2)
        V.key_succession_problems({"payload": value, "content_type": value}) if not isinstance(
            value, list) else V.key_succession_problems({"payload": value})


# --- Carried inner events (TRZ-ENV-066; TRZ-FAM-220) --------------------------

CARRIED_SAME = "standalone-carried-same-inner-core-twice"
CARRIED_TWO = "standalone-carried-two-inner-cores-one-event-id"


def test_carried_inner_events_follow_the_claimed_minor():
    same, two = sa_fixture(CARRIED_SAME), sa_fixture(CARRIED_TWO)
    assert V.standalone_fixture_problems(same) == []
    assert V.standalone_fixture_problems(two) == []
    # Minor 3: one inner core carried twice is one event with two copies; two
    # inner cores under one event_id are two events.
    assert [e["copies"] for e in same["report"]["carried"]] == [[0, 1]]
    assert sorted(e["copies"] for e in two["report"]["carried"]) == [[0], [1]]
    assert len({e["event_id"] for e in two["report"]["carried"]}) == 1
    # Minor 2: deduplicated by the inner event_id; a conflict only for two cores.
    assert same["outcome"]["carried"] == [
        {"event_id": same["events"][0]["payload"]["event_id"], "copies": [0, 1],
         "conflict": False}]
    assert two["outcome"]["carried"][0]["conflict"] is True
    assert two["outcome"]["carried"][0]["copies"] == [0, 1]
    # The same carriers run at both minors.
    assert same["events"][0] == two["events"][0]


def test_a_minor_3_report_that_groups_by_inner_event_id_fails():
    two = sa_fixture(CARRIED_TWO)
    grouped = [{"core": two["report"]["carried"][0]["core"],
                "event_id": two["report"]["carried"][0]["event_id"], "copies": [0, 1]}]
    assert any(p.startswith("report.carried=") for p in sa_check(
        CARRIED_TWO, lambda d: d["report"].__setitem__("carried", grouped)))
    assert not V.read_passes(two, 3, dict(_honest_report(two, 3), carried=grouped))
    # The minor-2 form in the minor-3 slot, and the reverse, also fail.
    assert sa_check(CARRIED_TWO, lambda d: d.__setitem__("report", d["outcome"])) != []
    assert sa_check(CARRIED_TWO, lambda d: d.__setitem__("outcome", d["report"])) != []
    assert sa_check(CARRIED_TWO, lambda d: d["outcome"]["carried"][0].__setitem__(
        "conflict", False)) != []


def test_a_carried_fixture_refuses_malformed_input():
    def problems(mutate):
        return sa_check(CARRIED_SAME, mutate)
    assert problems(lambda d: d.__setitem__("events", "x")) != []
    assert problems(lambda d: d.__setitem__("events", [d["events"][0]])) != []
    assert problems(lambda d: d["events"].__setitem__(1, 7)) != []
    assert problems(lambda d: d.__setitem__("input", d["events"][0])) != []
    assert problems(lambda d: d.__setitem__("pinned_keys", {})) != []
    assert problems(lambda d: d["events"][1].__setitem__("type", 3)) != []
    assert problems(lambda d: d["events"][1].pop("payload")) != []
    assert problems(lambda d: d["events"][1]["payload"].__setitem__("payload", "x")) != []
    assert problems(lambda d: d["events"][1].__setitem__("schema_minor", 1)) != []
    assert problems(lambda d: d.__setitem__("expected", "reject")) != []
    assert problems(lambda d: d.pop("outcome")) != []
    assert problems(lambda d: d["report"].__setitem__("extra", [])) != []
    assert problems(lambda d: d["events"][1]["payload"].__setitem__("n", 2 ** 60)) != []
    # A carrier in a check case is refused: that shape states carried as [].
    check = sa_fixture("standalone-check-message-no-context")
    check["input"] = sa_fixture(CARRIED_SAME)["events"][0]
    assert V.standalone_fixture_problems(check) == [
        "a standalone-check fixture holds no standalone.event carrier"]


def test_carried_ignores_copies_that_are_no_carrier():
    carrier = sa_fixture(CARRIED_SAME)["events"][0]
    assert V.carried_report([EX1, carrier, None, "x"], 3) == [
        {"core": V.core_id(V._signed_core_bytes(carrier["payload"])),
         "event_id": carrier["payload"]["event_id"], "copies": [1]}]
    broken = dict(carrier, payload=dict(carrier["payload"], type="Bad Type"))
    assert V.carried_report([broken], 3) == [] and V.carried_report([broken], 2) == []


# --- The algorithms of a reader claim (TRZ-CNF-014, TRZ-CNF-015) --------------

ES256_EVENT = "standalone-es256-key-form-signed-valid"
ES256_STREAM = "standalone-stream-succession-example-unrelated-recovery-es256"
ED_CONTROL = "standalone-stream-succession-example-unrelated-recovery"
RETENTION_ID = "standalone-retention-key-succession-minor-2"


def _reader_corpus():
    import requirement_ids as R
    fixtures = R.load_fixtures(V.REPO_ROOT)
    model, _ = R.check_roles(V.REPO_ROOT, R.collect(V.REPO_ROOT)[0],
                             R.parse_retired((V.REPO_ROOT / R.INDEX).read_text("utf-8")))
    return fixtures, model.fixtures_of("reader", fixtures)


def _honest_report(data, minor, ed25519_only=False):
    """The check report of a correct reader; an Ed25519-only reader reports
    each es256 signature as unverifiable."""
    events = data.get("events") or [
        V.loads_json_document(data["input_text"]) if "input_text" in data else data.get("input")]
    report = V.check_report(events, data.get("pinned_keys"),
                            data.get("anchors") if minor >= 3 else None,
                            data.get("writer_context") if data.get("shape")
                            == "standalone-check" else None)
    if minor < 3:
        report = dict(V.standalone_stream_outcome(events),
                      events=[V.minor_2_entry(e, data.get("pinned_keys")) for e in events])
    report["key_records"] = []
    report["carried"] = V.carried_report(events, minor)
    if ed25519_only:
        for event, entry in zip(events, report["events"]):
            sig = event.get("sig") if isinstance(event, dict) else None
            if isinstance(sig, dict) and sig.get("alg") == "es256" \
                    and entry.get("signature") in ("valid", "invalid"):
                entry["signature"] = "unverifiable"
    return report


def test_the_es256_dependent_fixtures_are_exactly_the_es256_verifications():
    fixtures, selected = _reader_corpus()
    assert sorted(f for f in selected if V.es256_dependent(fixtures[f])) == [
        ES256_EVENT, ES256_STREAM, ES256_STREAM + "-reversed"]
    # The level (a) refusal of an es256 sig under an ed25519 key-form id needs
    # no verification, so every reader runs it.
    assert not V.es256_dependent(fixtures["standalone-key-form-alg-mismatch-rejected"])
    assert not V.es256_dependent(fixtures[ED_CONTROL])


def test_a_reader_claim_selects_the_es256_cases_by_its_algorithms():
    fixtures, selected = _reader_corpus()
    for minor in (2, 3):
        applicable = [f for f in selected if V.applies_to_minor(fixtures[f], minor)]
        ed_only = V.reader_selection(fixtures, selected, {"schema_minor": minor})
        assert ed_only == V.reader_selection(
            fixtures, selected, {"schema_minor": minor, "algorithms": ["ed25519"]})
        both = V.reader_selection(fixtures, selected,
                                  {"schema_minor": minor, "algorithms": ["ed25519", "es256"]})
        assert both == [f for f in applicable if f != RETENTION_ID]
        assert set(applicable) - set(ed_only) == {ES256_EVENT, ES256_STREAM,
                                                ES256_STREAM + "-reversed"} | (
            {RETENTION_ID} if minor == 2 else set())
        stores = V.reader_selection(fixtures, selected,
                                    {"schema_minor": minor, "retains": True})
        assert (RETENTION_ID in stores) == (minor == 2)
        assert V.reader_selection(fixtures, selected,
                                  {"schema_minor": minor, "retains": 1}) == []
        assert ED_CONTROL in ed_only
    for bad in (["es256"], [], ["ed25519", "ed25519"], ["ed25519", "rsa"], "ed25519", [1]):
        claim = {"schema_minor": 3, "algorithms": bad}
        assert V.reader_algorithms_problems(claim) != [], bad
        assert V.reader_selection(fixtures, selected, claim) == []


def test_an_ed25519_only_reader_passes_and_an_es256_reader_is_checked_for_valid():
    fixtures, selected = _reader_corpus()
    for minor in (2, 3):
        ed_only = V.reader_selection(fixtures, selected, {"schema_minor": minor})
        for fid in ed_only:
            data = fixtures[fid]
            if data.get("category") != "standalone":
                continue
            assert V.read_passes(data, minor, _honest_report(data, minor, True)), (fid, minor)
        for fid in (ES256_EVENT, ES256_STREAM):
            data = fixtures[fid]
            assert V.read_passes(data, minor, _honest_report(data, minor)), (fid, minor)
    # A claim that lists es256 and reports unverifiable fails the stated valid.
    assert not V.read_passes(fixtures[ES256_EVENT], 2,
                             _honest_report(fixtures[ES256_EVENT], 2, True))
    assert not V.read_passes(fixtures[ES256_EVENT], 3,
                             _honest_report(fixtures[ES256_EVENT], 3, True))
    assert not V.read_passes(fixtures[ES256_STREAM], 3,
                             _honest_report(fixtures[ES256_STREAM], 3, True))
    # The pinned minor-3 stream report: X valid, its recovery refused-succession.
    x3 = next(i for i, e in enumerate(fixtures[ES256_STREAM]["events"])
              if e["sig"]["alg"] == "es256")
    entry = fixtures[ES256_STREAM]["report"]["events"][x3]
    assert entry["signature"] == "valid"
    assert fixtures[ES256_STREAM]["report"]["cores"][entry["core"]]["disposition"] == \
        "refused-succession"


# --- Retention by a storing reader (TRZ-CNF-016) ------------------------------

RETENTION = "standalone-retention-key-succession-minor-2"


def _stored(events):
    return _json.dumps({"events": [V.jcs(e).decode("utf-8") for e in events]})


def test_a_storing_reader_that_keeps_the_events_passes():
    data = sa_fixture(RETENTION)
    assert V.standalone_fixture_problems(data) == []
    events = data["events"]
    assert sum(e["type"] == "key.succession" for e in events) == 2
    assert all("sig" in e for e in events)
    assert V.retention_passes(data, _stored(events))
    # Any storage order and any JSON layout of a string: JCS bytes compare.
    layout = _json.dumps({"events": [_json.dumps(e, indent=3) for e in reversed(events)]})
    assert V.retention_passes(data, layout)


def test_a_storing_reader_that_loses_a_payload_or_a_sig_fails():
    data = sa_fixture(RETENTION)
    events = data["events"]
    k = next(i for i, e in enumerate(events) if e["type"] == "key.succession")

    def changed(**edit):
        out = [dict(e) for e in events]
        for key, value in edit.items():
            if value is None:
                out[k].pop(key)
            else:
                out[k][key] = value
        return _stored(out)
    assert not V.retention_passes(data, changed(payload=None))
    assert not V.retention_passes(data, changed(payload={}))
    assert not V.retention_passes(data, changed(sig=None))
    assert not V.retention_passes(data, changed(sig=dict(events[k]["sig"], value="A" * 86)))
    assert not V.retention_passes(data, _stored(events[:k] + events[k + 1:]))
    assert not V.retention_passes(data, _stored(events + [EX1]))
    assert not V.retention_passes(data, _stored(events + [events[0]]))
    for bad in ("", "[]", "{}", '{"events": "x"}', '{"events": [1]}', '{"events": ["{"]}',
                '{"events": [], "x": 1}', '{"events": ["[]"]}', None,
                '{"events": [], "events": []}'):
        assert not V.retention_passes(data, bad), bad
    dup = V.jcs(events[0]).decode("utf-8")[:-1] + ', "type": "message"}'
    assert not V.retention_passes(data, _json.dumps({"events": [dup] + [
        V.jcs(e).decode("utf-8") for e in events[1:]]}))


def test_a_retention_fixture_refuses_malformed_input():
    def problems(mutate):
        return sa_check(RETENTION, mutate)
    assert problems(lambda d: d.__setitem__("events", [])) != []
    assert problems(lambda d: d.__setitem__("events", "x")) != []
    assert problems(lambda d: d["events"].append(d["events"][0])) != []
    assert problems(lambda d: d.__setitem__("outcome", {})) != []
    assert problems(lambda d: d.__setitem__("expected", "reject")) != []
    assert problems(lambda d: d["events"][0].pop("event_id")) != []
    assert problems(lambda d: d["events"][1].__setitem__("n", 2 ** 60)) != []
    # Without a type unknown at minor 2 the fixture tests no preservation.
    assert problems(lambda d: d.__setitem__(
        "events", [e for e in d["events"] if e["type"] != "key.succession"])) != []
    assert V.reader_retains_problems({"retains": "yes"}) != []
    assert V.reader_retains_problems({"retains": True}) == []
    assert V.reader_retains_problems({}) == []


# --- Reader and writer claims: event entries and retention --------------------

def test_a_report_needs_one_entry_per_request_string():
    # An empty, short or extra `events`
    # fails, whatever `carried` or the level (c) members hold.
    for fid, minors in ((CARRIED_TWO, (2, 3)), (CARRIED_SAME, (2, 3)),
                        ("standalone-stream-ordered-no-gap", (2,)),
                        ("standalone-minimal-five-members-valid", (2, 3))):
        data = sa_fixture(fid)
        for minor in minors:
            good = _honest_report(data, minor)
            assert V.read_passes(data, minor, good), (fid, minor)
            entry = good["events"][0]
            for events in ([], good["events"][:-1], good["events"] + [entry]):
                assert not V.read_passes(data, minor, dict(good, events=events)), (fid, minor)


def test_the_retention_filter_is_part_of_the_effective_reader_selection():
    # Omitted, false and true `retains` at both
    # minors; only true at minor 2 selects the retention fixture.
    fixtures, selected = _reader_corpus()
    assert RETENTION_ID in selected
    for minor in (2, 3):
        for retains, want in ((None, False), (False, False), (True, minor == 2)):
            claim = {"schema_minor": minor}
            if retains is not None:
                claim["retains"] = retains
            got = V.reader_selection(fixtures, selected, claim)
            assert (RETENTION_ID in got) == want, (minor, retains)
            applicable = {f for f in selected if V.applies_to_minor(fixtures[f], minor)}
            assert applicable - set(got) - {RETENTION_ID} == {
                ES256_EVENT, ES256_STREAM, ES256_STREAM + "-reversed"}


class _ToyReader:
    """A reader command with a read-and-retain path and a load path, as
    procedure `store` drives it. `persist` is its retention path: it maps an
    event that the reader has read to the event it keeps."""

    def __init__(self, persist=lambda event: event):
        self.persist = persist
        self.disk: dict = {}

    def run(self, request_text: str) -> str:
        request = V.loads_json_document(request_text)
        if "load" in request:
            return _json.dumps({"events": [V.jcs(e).decode("utf-8")
                                           for e in self.disk.get(request["load"], [])]})
        events = [V.loads_json_document(t) for t in request["events"]]
        report = dict(V.standalone_stream_outcome(events),
                      events=[V.minor_2_entry(e) for e in events],
                      key_records=[], carried=V.carried_report(events, 2))
        if "store" in request:
            self.disk[request["store"]] = [self.persist(e) for e in events]
        return _json.dumps(report)


def _drive_store(reader: _ToyReader, data: dict) -> bool:
    location = "/store/68"
    call_1 = {"events": [V.jcs(e).decode("utf-8") for e in data["events"]], "keys": {},
              "key_records": [], "store": location}
    report = _json.loads(reader.run(_json.dumps(call_1)))
    return V.store_passes(data, report, reader.run(_json.dumps({"load": location})))


def test_a_reader_whose_retention_path_loses_a_payload_or_a_sig_fails():
    # The reader reads and accepts every event in
    # call 1; only its retention path differs.
    data = sa_fixture(RETENTION)
    assert _drive_store(_ToyReader(), data)

    def unknown(event):
        return event.get("type") == "key.succession"
    no_payload = _ToyReader(lambda e: {k: v for k, v in e.items()
                                       if not (unknown(e) and k == "payload")})
    no_sig = _ToyReader(lambda e: {k: v for k, v in e.items()
                                   if not (unknown(e) and k == "sig")})
    core_only = _ToyReader(lambda e: {k: v for k, v in e.items() if k != "sig"})
    for reader in (no_payload, no_sig, core_only):
        assert not _drive_store(reader, data)
    # A reader that keeps nothing for the unknown type fails as well.
    skip = _ToyReader()
    original = skip.run

    def run(text):
        out = original(text)
        request = V.loads_json_document(text)
        if "store" in request:
            skip.disk[request["store"]] = [e for e in skip.disk[request["store"]]
                                           if not unknown(e)]
        return out
    skip.run = run
    assert not _drive_store(skip, data)
    # Call 1 must report every event it read.
    assert not V.store_passes(data, {"events": []}, _stored(data["events"]))
    assert not V.store_passes(data, None, _stored(data["events"]))


# --- Reader and writer claims: selection by minor, complete reports, writers ---

def test_the_selector_applies_the_claimed_minor():
    # A check case applies to minor 3
    # only, and the selector itself removes it at minor 2.
    fixtures, selected = _reader_corpus()
    check = "standalone-check-message-no-context"
    assert check not in V.reader_selection(fixtures, selected, {"schema_minor": 2})
    assert check in V.reader_selection(fixtures, selected, {"schema_minor": 3})
    minor_2 = V.reader_selection(fixtures, selected, {"schema_minor": 2})
    assert not any(fixtures[f].get("shape") == "standalone-check" for f in minor_2)


def test_an_incomplete_check_report_fails_before_the_comparison():
    # The pinned `carried` with
    # skeletal entries, or a missing member of the minor, fails.
    two = sa_fixture(CARRIED_TWO)
    for minor, member in ((2, "outcome"), (3, "report")):
        good = _honest_report(two, minor)
        assert V.read_passes(two, minor, good)
        skeletal = {"events": [{"well_formed": True}, {"well_formed": True}],
                    "carried": two[member]["carried"]}
        assert not V.read_passes(two, minor, skeletal)
        for key in [k for k in good if k != "events"]:
            assert not V.read_passes(two, minor, {k: v for k, v in good.items() if k != key}), key
        bad_entry = dict(good, events=[dict(good["events"][0], read_as="x"), good["events"][1]])
        assert not V.read_passes(two, minor, bad_entry)
    # A minor-3 report given to a claim of minor 2 (and the reverse) fails.
    assert not V.read_passes(two, 2, {k: v for k, v in _honest_report(two, 3).items()
                                      if k not in ("order", "gaps", "conflicts")})
    # An incomplete store call 1 fails even when call 2 returns every event.
    data = sa_fixture(RETENTION)
    stored = _stored(data["events"])
    assert not V.store_passes(data, {"events": [{"well_formed": True}] * 4}, stored)
    reader = _ToyReader()
    full = _json.loads(reader.run(_json.dumps({"events": [V.jcs(e).decode("utf-8")
                                                          for e in data["events"]]})))
    assert V.store_passes(data, full, stored)
    assert not V.store_passes(data, {k: v for k, v in full.items() if k != "carried"}, stored)


_TOY_WRITER = """
import json, sys
request = json.loads(sys.stdin.read())
event = request["event"]
if sys.argv[1] == "v02":
    event = dict(event, type=event["type"].replace(".v2", ".v02"))
if sys.argv[1] == "drop":
    event = {k: v for k, v in event.items() if k != "type"}
sys.stdout.write(json.dumps(event))
open(sys.argv[2], "w").write(json.dumps(request))
"""


def test_the_versioned_input_runs_through_a_writer_command(tmp_path):
    # Procedure `write` over the
    # stdin/stdout contract of a writer command, for a writer-only minor-3
    # claim with the non-default namespace acme.example.
    import subprocess
    import sys
    fid = "standalone-versioned-application-type-valid"
    fixtures, candidates = _writer_corpus()
    claim = {"schema_minor": 3, "namespaces": ["acme.example"]}
    assert fid in V.write_selection(fixtures, candidates, claim)
    request = V.write_request(fixtures[fid]["input"], claim)
    script = tmp_path / "writer.py"
    script.write_text(_TOY_WRITER, encoding="utf-8")

    def write(mode):
        seen = tmp_path / f"seen-{mode}.json"
        done = subprocess.run([sys.executable, "-I", str(script), mode, str(seen)],
                              input=_json.dumps(request), capture_output=True, text=True,
                              check=True)
        assert _json.loads(seen.read_text("utf-8"))["event"]["type"] == "acme.example:sensor.v2"
        return done.stdout
    ok = write("faithful")
    assert V.write_passes(request, ok, claim)
    assert ("version_suffix", "pass") in {(e["check"], e["verdict"]) for e in
                                           V.writer_event_verdicts(_json.loads(ok), claim, 3)}
    bad = write("v02")
    assert _json.loads(bad)["type"] == "acme.example:sensor.v02"
    assert V.standalone_rule_problems(_json.loads(bad)) == []
    assert not V.write_passes(request, bad, claim)
    assert [(e["check"], e["code"]) for e in V.writer_event_verdicts(_json.loads(bad), claim, 3)
            if e["verdict"] == "fail"] == [("version_suffix", "version_suffix_invalid")]
    assert not V.write_passes(request, write("drop"), claim)
    assert not V.write_passes(request, "{", claim)
    # The same bytes for a claim of minor 2: the suffix check does not run, and
    # the output still differs from the event, so the write fails.
    minor_2 = dict(claim, schema_minor=2)
    assert not V.write_output_fails(_json.loads(bad), minor_2)
    assert not V.write_passes(V.write_request(fixtures[fid]["input"], minor_2), bad, minor_2)


# --- Reader and writer claims: required members of an event entry -------------

def test_an_entry_without_a_required_member_fails():
    # Each member of an event entry, deleted from an otherwise complete
    # report, fails at the minors that require it; explicit nulls stay where
    # the report allows them.
    two = sa_fixture(CARRIED_TWO)
    for minor, members in ((2, ("well_formed", "read_as", "signature")),
                           (3, ("well_formed", "read_as", "signature", "core"))):
        good = _honest_report(two, minor)
        assert V.read_passes(two, minor, good)
        for member in members:
            for index in range(len(good["events"])):
                events = [dict(e) for e in good["events"]]
                del events[index][member]
                assert not V.read_passes(two, minor, dict(good, events=events)), (minor, member)
            events = [dict(e, **{member: None}) for e in good["events"]]
            assert not V.read_passes(two, minor, dict(good, events=events)), (minor, member)
        if minor == 3:
            bad = [dict(e, core="sha256:XYZ") for e in good["events"]]
            assert not V.read_passes(two, 3, dict(good, events=bad))
    # A malformed event keeps its explicit nulls (the reject fixtures).
    reject = sa_fixture("standalone-missing-actor-id-rejected")
    for minor in (2, 3):
        report = _honest_report(reject, minor)
        assert report["events"][0]["read_as"] is None
        assert V.read_passes(reject, minor, report)
    # The same deletions in store call 1, with a correct call 2.
    data = sa_fixture(RETENTION)
    stored = _stored(data["events"])
    full = _json.loads(_ToyReader().run(_json.dumps(
        {"events": [V.jcs(e).decode("utf-8") for e in data["events"]]})))
    assert V.store_passes(data, full, stored)
    for member in ("well_formed", "read_as", "signature"):
        events = [{k: v for k, v in e.items() if k != member} for e in full["events"]]
        assert not V.store_passes(data, dict(full, events=events), stored), member
    assert not V.store_passes(data, dict(full, events=[{"well_formed": True}] * 4), stored)


# --- Reader and writer claims: the collections of a report --------------------

def test_a_malformed_report_collection_fails_the_carried_and_store_checks():
    # The fixture states the whole report part of its minor, so the harness
    # compares every member: a changed `key_records`, `cores` or `gaps` fails
    # while `carried` (or store call 2) stays intact.
    two = sa_fixture(CARRIED_TWO)
    for minor, edits in ((2, {"key_records": [False], "gaps": [False], "conflicts": [False],
                              "order": {"x": []}}),
                         (3, {"key_records": [False], "cores": {}, "streams": {"x": {}},
                              "id_collisions": [False]})):
        good = _honest_report(two, minor)
        assert V.read_passes(two, minor, good)
        for key, value in edits.items():
            assert not V.read_passes(two, minor, dict(good, **{key: value})), (minor, key)
        signature = [dict(e, signature="valid") for e in good["events"]]
        assert not V.read_passes(two, minor, dict(good, events=signature)), minor
    data = sa_fixture(RETENTION)
    stored = _stored(data["events"])
    full = _json.loads(_ToyReader().run(_json.dumps(
        {"events": [V.jcs(e).decode("utf-8") for e in data["events"]]})))
    assert V.store_passes(data, full, stored)
    for key, value in (("key_records", [False]), ("gaps", [False]), ("conflicts", []),
                       ("order", {})):
        assert not V.store_passes(data, dict(full, **{key: value}), stored), key


# --- Reader and writer claims: a report belongs to its request ----------------

def test_a_report_of_another_request_fails_every_reader_shape():
    # key_records is [] for these requests, carried is [] without a carrier,
    # and at minor 3 the core of each well-formed copy is in `cores`.
    for fid, minors in ((ES256_EVENT, (2, 3)), (ES256_STREAM, (2, 3)),
                        ("standalone-missing-actor-id-rejected", (2, 3)),
                        ("standalone-check-message-no-context", (3,)),
                        (CARRIED_SAME, (2, 3))):
        data = sa_fixture(fid)
        for minor in minors:
            good = _honest_report(data, minor)
            assert V.read_passes(data, minor, good), (fid, minor)
            assert not V.read_passes(data, minor, dict(good, key_records=[False])), (fid, minor)
            if data["shape"] != "standalone-carried":
                assert not V.read_passes(data, minor, dict(good, carried=[False])), (fid, minor)
            if minor == 3 and any(e["well_formed"] for e in good["events"]):
                assert not V.read_passes(data, minor, dict(good, cores={})), (fid, minor)
    carrier = sa_fixture(CARRIED_SAME)["events"][0]
    event = sa_fixture(ES256_EVENT)
    event["input"] = carrier
    assert V.standalone_fixture_problems(event) == [
        "a standalone-event fixture holds no standalone.event carrier"]


# --- Reader and writer claims: single-event reports and selectors -------------

def test_a_minor_3_single_event_report_is_bound_to_its_own_core():
    es, ex1 = sa_fixture(ES256_EVENT), sa_fixture("standalone-example-1-key-form-signed-valid")
    good = _honest_report(es, 3)
    assert V.read_passes(es, 3, good)
    # The report of the other pinned single event fails, though it agrees on
    # well_formed, read_as and signature.
    other = _honest_report(ex1, 3)
    assert other["events"][0]["signature"] == good["events"][0]["signature"]
    assert not V.read_passes(es, 3, other)
    cid = good["events"][0]["core"]
    for broken in (dict(good, cores={cid: False}),
                   dict(good, cores={cid: dict(good["cores"][cid], copies=[1])}),
                   dict(good, cores={cid: dict(good["cores"][cid], signature="unverifiable")}),
                   dict(good, cores={**good["cores"], "sha256:" + "0" * 64: good["cores"][cid]}),
                   dict(good, streams={"x": {}}), dict(good, id_collisions=[{}])):
        assert not V.read_passes(es, 3, broken)
    # A malformed event has no core and no stream.
    bad = sa_fixture("standalone-missing-actor-id-rejected")
    report = _honest_report(bad, 3)
    assert V.read_passes(bad, 3, report)
    assert not V.read_passes(bad, 3, dict(report, cores=good["cores"]))


def test_expected_minor_2_results_use_the_reader_rules_of_minor_2():
    # The key.succession payload that passes minor 2 and fails minor 3.
    event = sa_fixture("standalone-check-key-succession-payload-broken-writer-minor-2")["input"]
    assert V.standalone_rule_problems(event, 2) == []
    assert V.standalone_rule_problems(event, 3) != []
    data = {"id": "x", "category": "standalone", "shape": "standalone-retention",
            "expected": "accept", "description": "x", "events": [event],
            "outcome": V.expected_report([event], 2)}
    assert data["outcome"]["events"] == [V.minor_2_entry(event)]
    assert data["outcome"]["events"][0]["well_formed"] is True
    assert V.standalone_fixture_problems(data) == []
    reader = _ToyReader()
    assert _drive_store(reader, data)
    minor_3 = _json.loads(reader.run(_json.dumps({"events": [V.jcs(event).decode("utf-8")]})))
    minor_3["events"] = [{k: e[k] for k in ("well_formed", "read_as", "signature")}
                         for e in V.check_report([event])["events"]]
    assert minor_3["events"][0]["well_formed"] is False
    assert not V.store_passes(data, minor_3, _stored([event]))
    # A standalone-event fixture states one outcome for both minors, so one
    # whose result depends on the minor is refused.
    fixture = sa_fixture("standalone-minimal-five-members-valid")
    fixture["input"] = event
    assert any("differs between minor 2" in p for p in V.standalone_fixture_problems(fixture))


def test_every_reader_selector_covers_every_shape():
    # The es256 filter reads the stated per-copy results of every shape, and
    # the minor filter covers retention as well as check cases.
    data = sa_fixture(RETENTION)
    es256 = sa_fixture(ES256_EVENT)["input"]
    widened = dict(data, events=data["events"] + [es256])
    widened["outcome"] = V.expected_report(widened["events"], 2)
    assert V.standalone_fixture_problems(widened) == []
    assert widened["outcome"]["events"][-1]["signature"] == "valid"
    assert V.es256_dependent(widened) and not V.es256_dependent(data)
    fixtures, selected = _reader_corpus()
    fixtures = dict(fixtures, **{"x-es256-retention": widened})
    pool = selected + ["x-es256-retention"]
    ed_store = V.reader_selection(fixtures, pool, {"schema_minor": 2, "retains": True})
    es_store = V.reader_selection(fixtures, pool, {"schema_minor": 2, "retains": True,
                                                   "algorithms": ["ed25519", "es256"]})
    assert RETENTION_ID in ed_store and "x-es256-retention" not in ed_store
    assert "x-es256-retention" in es_store
    carried = sa_fixture(CARRIED_SAME)
    faked = dict(carried, events=[dict(e, sig={"alg": "es256", "key_id": "k", "value": "v"})
                                  for e in carried["events"]])
    faked["report"] = dict(carried["report"], events=[dict(e, signature="valid")
                                                      for e in carried["report"]["events"]])
    assert V.es256_dependent(faked) and not V.es256_dependent(carried)
    for shape in V.STANDALONE_SHAPES - {"standalone-carriage"}:
        assert V.applies_to_minor({"shape": shape}, 2) or V.applies_to_minor({"shape": shape}, 3)
    assert not V.applies_to_minor({"shape": "standalone-retention"}, 3)
    assert not V.applies_to_minor({"shape": "standalone-check"}, 2)


# --- Reader and writer claims: computed reports and es256 selection -----------

def test_a_singleton_report_matches_the_computed_report_member_for_member():
    positioned = sa_fixture("standalone-defaults-position-and-partial-context")
    good = _honest_report(positioned, 3)
    assert V.read_passes(positioned, 3, good) and good["streams"]
    stream = next(iter(good["streams"]))
    assert not V.read_passes(positioned, 3, dict(good, streams={stream: False}))
    ex1 = sa_fixture("standalone-example-1-key-form-signed-valid")
    good = _honest_report(ex1, 3)
    cid = good["events"][0]["core"]
    assert good["cores"][cid]["disposition"] is None and good["cores"][cid]["copies"] == [0]
    assert V.read_passes(ex1, 3, good)
    for edit in ({"copies": [False]}, {"disposition": "invalid"}, {"event_id": "x"}):
        assert not V.read_passes(ex1, 3, dict(good, cores={cid: dict(good["cores"][cid], **edit)}))


def test_es256_selection_uses_the_event_that_the_request_sends():
    es = sa_fixture(ES256_EVENT)
    ex1 = sa_fixture("standalone-example-1-key-form-signed-valid")
    as_text = {k: v for k, v in es.items() if k != "input"}
    as_text["input_text"] = _json.dumps(es["input"])
    shadowed = dict(as_text, input=ex1["input"])
    fixtures, selected = _reader_corpus()
    for fid, data in (("x-text", as_text), ("x-shadowed", shadowed)):
        assert V.standalone_fixture_problems(data) == [], fid
        assert V.es256_dependent(data), fid
        pool = dict(fixtures, **{fid: data})
        for minor in (2, 3):
            assert fid not in V.reader_selection(pool, selected + [fid], {"schema_minor": minor})
            assert fid in V.reader_selection(pool, selected + [fid], {
                "schema_minor": minor, "algorithms": ["ed25519", "es256"]})
            assert V.read_passes(data, minor, _honest_report(data, minor))
    # An ed25519 input_text that shadows an es256 input is not es256-dependent.
    reverse = dict(ex1, input=es["input"], input_text=_json.dumps(ex1["input"]))
    assert not V.es256_dependent(reverse)


def test_http_exchange_body_outside_the_json_domain_is_a_body_text():
    data = http_fixture("http-submit-json-domain-violation")
    assert V.validate_http_exchange(data) == []
    for step in data["steps"]:
        request = step["request"]
        if "body_text" in request:
            structured = copy.deepcopy(data)
            target = structured["steps"][data["steps"].index(step)]["request"]
            target["body"] = V.loads_json_document(target.pop("body_text"))
            if V.json_domain_problems(target["body"]):
                assert any("no JCS bytes" in p for p in V.validate_http_exchange(structured))
                target["path"] += "/unknown"  # also when the broker does not read the body
                assert any("no JCS bytes" in p for p in V.validate_http_exchange(structured))
                target["envelope"] = "outside"
                structured.setdefault("envelopes", {})["outside"] = target.pop("body")
                assert any("no JCS bytes" in p for p in V.validate_http_exchange(structured))
                break
    else:
        raise AssertionError("no step with a body outside the JSON domain")
    data["steps"][0]["request"].pop("body", None)
    data["steps"][0]["request"]["body_text"] = '{"x":"\ud800"}'
    assert any("no UTF-8 form" in p for p in V.validate_http_exchange(data))


def _http_discovery_with(envelopes=None, **request) -> list[str]:
    """Problems of a discovery exchange (the broker never reads the body) with `request`."""
    for path in sorted((V.REPO_ROOT / "conformance" / "fixtures").glob("http-*.json")):
        data = http_fixture(path.stem)
        step = next((s for s in data["steps"] if data.get("shape") == "http-exchange"
                     and s.get("request", {}).get("path") == V.HTTP_DISCOVERY_PATH
                     and s["request"]["method"] == "GET"), None)
        if step is not None:
            assert V.validate_http_exchange(data) == []
            step["request"].update(request)
            data.setdefault("envelopes", {}).update(envelopes or {})
            return V.validate_http_exchange(data)
    raise AssertionError("no discovery exchange")


def test_http_declared_body_has_bytes_when_the_broker_does_not_read_it():
    ceiling = V.HTTP_CEILING
    for good in ({"body_text": "x"}, {"body": {}}, {"body_text": "x", "pad": {"length": 9}},
                 {"content_length": ceiling + 1}):
        assert _http_discovery_with(**good) == [], good
    for bad in ({"body_text": 7}, {"body_text": None}, {"envelope": "undefined"},
                {"envelope": None}, {"envelope": ["x"]}, {"body": {"x": 2**60}},
                {"body_text": "\ud800"}, {"pad": {"length": 9}}, {"pad": None},
                {"body_text": "xx", "pad": {"length": 1}}, {"body_text": "x", "pad": {"length": "9"}},
                {"body": {}, "pad": {"field": 7, "length": 9}}, {"content_length": 5},
                {"content_length": "9"}, {"body_text": "x", "content_length": ceiling + 1}):
        found = _http_discovery_with(**bad)
        assert found and not any("malformed fixture structure" in p for p in found), (bad, found)


def test_a_fixture_file_repeats_no_member_name(tmp_path):
    import io
    source = V.REPO_ROOT / "conformance" / "fixtures" / "http-discovery-document.json"
    fixtures = tmp_path / "conformance" / "fixtures"
    fixtures.mkdir(parents=True)
    target = fixtures / source.name
    text = source.read_text(encoding="utf-8")
    opening = '"request": {'
    assert opening in text

    def judge(request_members, top=""):
        """(direct problems, reported by the corpus check) of the fixture TEXT."""
        changed = text.replace(opening, opening + request_members, 1).replace("{", "{" + top, 1)
        target.write_text(changed, encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        V.validate(tmp_path, out, err)
        return V.validate_http_exchange(V.load_fixture(target)), "REPEATED NAME" in err.getvalue()

    one = '"envelopes": {"e": {"x": 1}},'
    assert judge("") == ([], False)
    assert judge('"envelope": "e",', one) == ([], False)
    assert judge('"body_text": "{\\"x\\": 1, \\"x\\": 2}",') == ([], False)  # in a string
    for members, top in (('"body": {}, "body": {"x": 1},', ""),
                         ('"body": {"x": 1, "x": 2},', ""),
                         ('"envelope": "e",', '"envelopes": {"e": {"x": 1}, "e": {"x": 2}},'),
                         ('"envelope": "e",', one + one),
                         ('"body_text": "x", "pad": {"length": 8, "length": 9},', "")):
        problems, reported = judge(members, top)
        assert problems and all("repeats the member name" in p for p in problems), (members, top)
        assert reported, (members, top)


def test_http_structured_pad_replaces_an_existing_field_of_a_named_envelope():
    named = {"padded": {"payload": "x", "target": {"id": "y"}, "nothing": None}}

    def problems(field, **body):
        return _http_discovery_with(named, pad={"field": field, "length": 9}, **body)

    for field in ("payload", "target", "target.id", "nothing"):
        assert problems(field, envelope="padded") == [], field
        assert any("`pad`" in p for p in problems(field, body=named["padded"])), field
        assert any("`pad`" in p for p in problems(field, body_text="{}")), field
    for field in ("absent", "target.absent", "absent.id", "payload.id", "", "target."):
        assert any("`pad`" in p for p in problems(field, envelope="padded")), field
    request = {"envelope": "padded", "pad": {"field": "target.id", "length": 9}}
    sent, text, problem = V._http_request_body(request, named)
    assert (sent, text, problem) == ({**named["padded"], "target": {"id": "a" * 9}}, None, None)
    assert named["padded"]["target"] == {"id": "y"}  # the fixture's own envelope is not changed


def test_http_submission_rules_need_a_response_that_judges_a_submission():
    # The statuses and codes of steps 1 to 5 of HTTP-BINDING.md §5.4.
    before_parse = {"unauthenticated", "principal_retired", "principal_suspended",
                    "credential_revoked", "unsupported_media_type",
                    "unsupported_content_encoding", "request_too_large"}
    known = V._http_requirement_ids()
    seen = set()
    for path in sorted((V.REPO_ROOT / "conformance" / "fixtures").glob("http-*.json")):
        data = http_fixture(path.stem)
        validate = {"http-exchange": V.validate_http_exchange,
                    "http-enrollment": V.validate_http_enrollment}.get(data.get("shape"))
        if validate is None:
            continue
        judged = data["shape"] == "http-exchange" and any(
            s["request"]["method"] == "POST" and s["request"]["path"].endswith("/events")
            and s["response"]["status"] not in (404, 405)
            and s["response"].get("body", {}).get("error") not in before_parse
            for s in data["steps"] if "response" in s)
        seen.add((data["shape"], judged))
        for ident in sorted(V.HTTP_SUBMISSION_REQ_IDS):
            data["requirements"] = [ident]
            found = validate(data, known)
            assert (found == []) == judged, (path.stem, ident, found)
    assert len(seen) == 3
    data = http_fixture("http-submit-unsupported-media-type")
    data["requirements"] = ["TRZ-RPL-006"]
    assert any("TRZ-RPL-006 is a rule of a submission" in p for p in V.validate_http_exchange(data))


def test_http_submission_without_a_response_shows_no_submission_rule():
    data = http_fixture("http-submit-lost-response-identical-retry")
    data["requirements"] = ["TRZ-RPL-006"]
    refused = "requirement TRZ-RPL-006 is a rule of a submission"
    assert V.validate_http_exchange(data) == []
    lost = [s for s in data["steps"] if "lost" in s]
    assert lost
    discovery = http_fixture("http-discovery-document")
    discovery["requirements"] = ["TRZ-RPL-006"]
    for member in ("envelopes", "credentials", "registry", "acceptance_index"):
        if member in data:
            discovery[member] = data[member]
    unsent = copy.deepcopy(lost[0])
    unsent.pop("broker_time", None)
    discovery["steps"].insert(0, {**unsent, "lost": "before-commit"})
    assert [p for p in V.validate_http_exchange(discovery) if refused in p]


def test_http_fixtures_name_the_submission_rules():
    import json
    named = set()
    for path in (V.REPO_ROOT / "conformance" / "fixtures").glob("http-*.json"):
        named |= set(json.loads(path.read_text(encoding="utf-8")).get("requirements", []))
    assert V.HTTP_SUBMISSION_REQ_IDS <= named
    data = http_fixture("http-submit-carrier-minor-unsupported")
    for ident in ("TRZ-FAM-001", "TRZ-ACC-999", 7):
        data["requirements"] = [ident]
        assert V.validate_http_exchange(data)

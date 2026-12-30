"""Unit tests for the Ed25519 signature conformance vectors
(tools/signature_vectors.py). These prove the vectors are real: the producer
signature verifies in the queued and broker-annotated forms with the same
signature, a covered-field mutation fails, `core_digest` is the SHA-256 of the
JCS producer-signed core, `broker_sig` covers exactly {event_id, core_digest,
origin_domain, origin_seq, broker_time}, and the vectors are reproducible from
the committed seeds.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import signature_vectors as SV  # noqa: E402
import validate_fixtures as V  # noqa: E402

QUEUED = "sig-producer-core-verifies-queued"
FED = "sig-producer-core-verifies-after-federation"
TAMPERED = "sig-tampered-core-rejected"
TAMPERED_SUBJECT = "sig-tampered-subject-rejected"


def load(fid):
    return json.loads((SV.FIXDIR / f"{fid}.json").read_text(encoding="utf-8"))


def test_all_vectors_verify():
    assert SV.cmd_verify(sys.stdout, sys.stderr) == 0


def test_vectors_use_the_new_envelope():
    # The vectors sign the v1 envelope: actor/stream/context, no retired names.
    for fid in (QUEUED, FED, TAMPERED, TAMPERED_SUBJECT):
        ev = load(fid)["input"]
        assert ev["actor"] == {"kind": "agent", "id": SV.ACTOR}
        assert ev["stream_id"] == SV.STREAM and ev["stream_epoch"] == 1
        assert ev["context"]["host_id"] == SV.HOST
        assert not (set(V.RETIRED_FIELDS) & set(ev))
        assert ev["routing"] == {"scope": "host"}
        # `subject` rides inside the signed core on every vector.
        assert isinstance(ev["subject"], str) and ev["subject"]
    # The accept vectors are also grammatically valid v1 events.
    assert V.validate_event(load(QUEUED)["input"]) == []
    assert V.validate_event(load(FED)["input"]) == []


def test_queued_and_federated_share_signature():
    q = load(QUEUED)["input"]["sig"]["value"]
    f = load(FED)["input"]["sig"]["value"]
    assert q == f
    # And both verify against the producer core.
    for fid in (QUEUED, FED):
        d = load(fid)
        ev = d["input"]
        assert SV.verify(d["public_key"]["value"], ev["sig"]["value"],
                         SV.canonical(SV.producer_core(ev)))


def test_tamper_fails():
    d = load(QUEUED)
    ev = dict(d["input"])
    ev["payload"] = "EVIL"
    assert not SV.verify(d["public_key"]["value"], ev["sig"]["value"],
                         SV.canonical(SV.producer_core(ev)))
    # A change inside the new nested core fields is covered too, and so is
    # `subject`: re-pointing, dropping, or adding one breaks the signature.
    for mutate in (lambda e: e["actor"].update(id=SV.ACTOR[:-1] + "0"),
                   lambda e: e["context"].update(harness="codex"),
                   lambda e: e.update(stream_epoch=2),
                   lambda e: e.update(subject="urn:trenza:host:db-02"),
                   lambda e: e.pop("subject")):
        ev = json.loads(json.dumps(d["input"]))
        mutate(ev)
        assert not SV.verify(d["public_key"]["value"], ev["sig"]["value"],
                             SV.canonical(SV.producer_core(ev)))
    # The committed subject-tamper vector is exactly that failure.
    t = load(TAMPERED_SUBJECT)
    assert t["tampered_field"] == "subject" and t["expected"] == "reject"
    assert t["input"]["subject"] != d["input"]["subject"]
    assert not SV.verify(t["public_key"]["value"], t["input"]["sig"]["value"],
                         SV.canonical(SV.producer_core(t["input"])))


def test_exclude_set_is_the_signature_scope():
    assert SV.EXCLUDE == {"sig", "broker_sig", "origin_broker_id", "origin_domain", "origin_seq",
                          "broker_time", "recv_seq", "fed_path", "core_digest"}
    for fid in (QUEUED, FED, TAMPERED):
        assert load(fid)["signed_core_excludes"] == sorted(SV.EXCLUDE)
    # Nothing excluded survives in the producer core; every core field does.
    fed = load(FED)["input"]
    core = SV.producer_core(fed)
    assert not (set(core) & SV.EXCLUDE)
    assert set(core) == set(fed) - SV.EXCLUDE


def test_core_digest_is_sha256_of_jcs_core():
    fed = load(FED)["input"]
    expected = "sha256:" + hashlib.sha256(SV.canonical(SV.producer_core(fed))).hexdigest()
    assert fed["core_digest"] == expected == SV.core_digest(fed)
    assert V.CORE_DIGEST_RE.match(fed["core_digest"])
    # The queued form (no annotations) has the identical core, hence the identical digest:
    # the digest is over the producer-signed core only.
    assert SV.core_digest(load(QUEUED)["input"]) == fed["core_digest"]
    # ... and a core mutation changes it.
    mutated = dict(fed, payload="TAMPERED")
    assert SV.core_digest(mutated) != fed["core_digest"]


def test_broker_sig_covers_digest_and_origin_facts():
    d = load(FED)
    ev = d["input"]
    assert d["broker_sig_covers"] == list(SV.BROKER_SIG_FIELDS) == \
        ["event_id", "core_digest", "origin_domain", "origin_seq", "broker_time"]
    msg = SV.canonical({k: ev[k] for k in SV.BROKER_SIG_FIELDS})
    assert SV.broker_message(ev) == msg
    assert SV.verify(d["broker_public_key"]["value"], ev["broker_sig"]["value"], msg)
    # Changing a covered annotation breaks broker_sig; a non-covered one does not.
    for field, value in (("origin_seq", 8802), ("broker_time", "2026-09-04T18:23:01.000Z"),
                         ("origin_domain", "LEAF-B"), ("core_digest", "sha256:" + "0" * 64)):
        mutated = dict(ev, **{field: value})
        assert not SV.verify(d["broker_public_key"]["value"], ev["broker_sig"]["value"],
                             SV.broker_message(mutated)), field
    for field, value in (("recv_seq", 1), ("fed_path", ["X"]), ("origin_broker_id", SV.HOST)):
        mutated = dict(ev, **{field: value})
        assert SV.verify(d["broker_public_key"]["value"], ev["broker_sig"]["value"],
                         SV.broker_message(mutated)), field


def test_broker_sig_binds_the_core_through_the_digest():
    # A peer without the producer key still detects a core mutation: the recomputed
    # digest no longer matches the digest the broker signed.
    d = load(FED)
    ev = json.loads(json.dumps(d["input"]))
    ev["payload"] = "TAMPERED"
    assert SV.core_digest(ev) != ev["core_digest"]
    # The broker_sig itself still verifies (its message did not change) ...
    assert SV.verify(d["broker_public_key"]["value"], ev["broker_sig"]["value"], SV.broker_message(ev))
    # ... so it is the digest recomputation in cmd_verify that catches the mutation.
    assert "sha256(JCS(producer core))" in _verify_with(ev, d)


def _verify_with(ev, d) -> str:
    """Run cmd_verify against a temp copy of the corpus with one vector replaced."""
    import io
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        tmpd = Path(tmp)
        for f in SV.FIXDIR.glob("sig-*.json"):
            (tmpd / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
        (tmpd / f"{d['id']}.json").write_text(json.dumps(dict(d, input=ev)), encoding="utf-8")
        orig = SV.FIXDIR
        SV.FIXDIR = tmpd
        try:
            out, err = io.StringIO(), io.StringIO()
            SV.cmd_verify(out, err)
            return err.getvalue()
        finally:
            SV.FIXDIR = orig


def test_producer_sig_ignores_core_digest_and_annotations():
    # Appending core_digest / annotations to the queued form leaves the producer signature valid.
    d = load(QUEUED)
    ev = dict(d["input"])
    ev.update(SV.broker_annotations())
    ev["core_digest"] = SV.core_digest(ev)
    assert SV.verify(d["public_key"]["value"], ev["sig"]["value"], SV.canonical(SV.producer_core(ev)))


def test_verify_rejects_a_stale_exclusion_set():
    d = load(QUEUED)
    stale = dict(d, signed_core_excludes=sorted(SV.EXCLUDE - {"core_digest"}))
    assert "signed_core_excludes" in _verify_with(stale["input"], stale)


def test_vectors_are_reproducible():
    regenerated = SV.gen_vectors()
    for fid, body in regenerated.items():
        on_disk = load(fid)
        assert on_disk["input"]["sig"]["value"] == body["input"]["sig"]["value"]
        if "broker_sig" in body["input"]:
            assert on_disk["input"]["broker_sig"]["value"] == body["input"]["broker_sig"]["value"]
            assert on_disk["input"]["core_digest"] == body["input"]["core_digest"]
        assert on_disk["input"] == body["input"]


# --- The es256 profile, the reject vectors, and the transcripts ----------

import enrollment_vectors as EV  # noqa: E402
import key_profiles as KP  # noqa: E402

ES256_ACCEPT = "sig-es256-producer-core-verifies"
DIGEST_MISMATCH = "sig-broker-sig-over-core-digest-tampered-core-rejected"


def profile_vectors():
    return {fid: body for fid, body in SV.all_vectors().items() if "key_record" in body}


def test_es256_vector_verifies_with_both_implementations():
    d = load(ES256_ACCEPT)
    core = SV.canonical(SV.producer_core(d["input"]))
    record, value = d["key_record"], d["input"]["sig"]["value"]
    assert record["alg"] == "es256" and d["input"]["sig"]["alg"] == "es256"
    # The library path (DER, after the module's own P1363 range checks) ...
    assert SV.es256_verify(record["public_key"], value, core)
    # ... and the stdlib path in tools/key_profiles.py.
    assert KP.verify("es256", record["public_key"], value, core)
    assert KP.signature_problems(record, d["input"]["sig"], core) == []
    # A 33-byte compressed key and a 64-byte low-S r || s value.
    assert len(KP.b64u_decode(record["public_key"])) == 33
    raw = KP.b64u_decode(value)
    assert len(raw) == 64 and int.from_bytes(raw[32:], "big") <= KP.P256_HALF_N


def test_every_profile_vector_raises_exactly_its_declared_reason():
    for fid, body in profile_vectors().items():
        d = load(fid)
        assert ("input" in d) == ("input" in body) and d.get("input") == body.get("input")
        supported = d.get("supported_algs", list(KP.ALGS))
        if "input" in d:
            problems = KP.signature_problems(d["key_record"], d["input"]["sig"],
                                             SV.canonical(SV.producer_core(d["input"])), supported)
        else:
            problems = KP.key_problems(d["key_record"], supported)
        got = [code for code, _ in problems]
        assert got == ([] if d["expected"] == "accept" else [d["reject_reason"]]), fid


def test_the_closed_reject_vocabulary_is_fully_covered():
    declared = {d["reject_reason"] for d in
                (json.loads(f.read_text(encoding="utf-8")) for f in SV.FIXDIR.glob("sig-*.json"))
                if d.get("reject_reason")}
    assert declared == set(KP.SIG_REJECT_REASONS)


def test_key_id_round_trip_vector_is_recomputable():
    d = load("sig-keyrecord-roundtrip")
    record, derivation = d["key_record"], d["key_id_derivation"]
    jcs_bytes = KP.key_record_jcs(record["alg"], record["public_key"])
    assert derivation["jcs"] == jcs_bytes.decode("ascii")
    assert derivation["sha256"] == hashlib.sha256(jcs_bytes).hexdigest()
    assert derivation["key_id"] == record["key_id"] == \
        KP.b64u(hashlib.sha256(jcs_bytes).digest())
    assert "input" not in d      # the round trip is about the record, not an event


def test_federation_detects_a_tampered_core_without_a_producer_signature():
    d = load(DIGEST_MISMATCH)
    ev = d["input"]
    # No producer signature at all: this is the require_signatures-off case.
    assert "sig" not in ev
    # broker_sig still verifies — its covered message did not change ...
    assert SV.verify(d["broker_public_key"]["value"], ev["broker_sig"]["value"],
                     SV.broker_message(ev))
    # ... and the digest recomputed from the RECEIVED core no longer matches.
    assert SV.core_digest(ev) != ev["core_digest"]
    # Restoring the core reproduces exactly the attested digest, so the mismatch
    # is attributable to the tampered field and to nothing else.
    assert SV.core_digest(dict(ev, payload=SV.base_event()["payload"])) == ev["core_digest"]


def test_every_transcript_signature_verifies_and_is_reproducible():
    files = EV.transcript_files()
    assert len(files) >= 20
    assert EV.cmd_verify(sys.stdout) == []
    regenerated = EV.gen_transcripts()
    for path in files:
        on_disk = json.loads(path.read_text(encoding="utf-8"))
        assert on_disk == regenerated[on_disk["id"]], on_disk["id"]


def test_transcript_signatures_cover_the_message_minus_the_signature():
    # The one signing rule: change any covered member and the signature fails.
    data = json.loads((SV.FIXDIR / "enrollment-token-happy-path.json").read_text())
    by_key_id = {r["key_id"]: r for r in data["keys"].values()}
    proof = next(m["body"] for m in data["messages"] if m["name"] == "EnrollProof")
    covered = {k: v for k, v in proof.items() if k != "sig"}
    record = by_key_id[proof["sig"]["key_id"]]
    assert SV.verify_alg(record["alg"], record["public_key"], proof["sig"]["value"],
                         EV.jcs(covered))
    for member in ("nonce_c", "nonce_b", "broker_id", "host_id", "actor_kind", "expires_at"):
        mutated = dict(covered, **{member: "changed"})
        assert not SV.verify_alg(record["alg"], record["public_key"], proof["sig"]["value"],
                                 EV.jcs(mutated)), member
    # Dropping the optional token breaks it too: `token?` is inside the proof.
    assert not SV.verify_alg(record["alg"], record["public_key"], proof["sig"]["value"],
                             EV.jcs({k: v for k, v in covered.items() if k != "token"}))


def test_generated_and_committed_vectors_match():
    for fid, body in SV.all_vectors().items():
        assert load(fid) == {"id": fid, **body}, fid


def test_key_ids_are_derived_and_the_signatures_are_pinned():
    # `sig` is outside the producer-signed core (§4.7), so the form of
    # `sig.key_id` does not change a signature value.
    # These four values are pinned so a seed or canonicalization change cannot
    # rewrite them in silence.
    assert SV.key_id(SV.PRODUCER_SEED) == "bmOk-cTEB4WF3kFu_uLTFSWzSwUQeBpsdB9Pt821WiU"
    assert SV.key_id(SV.BROKER_SEED) == "LJ0pIn5bzfOLglrVxw92R4sCFN5PjOW_IDU2_7PFhGI"
    queued, fed = load(QUEUED), load(FED)
    assert queued["input"]["sig"]["value"] == (
        "wyNikmj5O2QaPs8UdopoMgTJl8GebRyJXCc1VenKQIAX0ZfKJMxjtOO3Pbr4KVmASadxCXcXJylBswkNu1UdBA")
    assert fed["input"]["broker_sig"]["value"] == (
        "LicN-rC1tW5mLp_clyXa-BScj2URIBAlscb7Agh-ewEwBRVJX8Jg5mRepK6uoZx-NcXPjyyEMZVT2guJj_P7Cg")
    assert fed["input"]["core_digest"] == (
        "sha256:848cf9a2309da5b25b508348e3efe336edd867bcca476e9b19de962669f8dcb0")
    # Every container in the corpus names its key the one way §17.2.4 defines.
    for path in sorted(SV.FIXDIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for where, container in _containers(data):
            raw = KP.b64u_decode(container.get("key_id"))
            if path.name == "event-schema-sig-key-id-not-derived.json":
                assert raw is None, path.name       # the vector that proves the rule
            else:
                assert raw is not None and len(raw) == 32, f"{path.name} {where}"


def _containers(value, path=""):
    if isinstance(value, dict):
        for name in sorted(value):
            if name in ("sig", "broker_sig") and isinstance(value[name], dict) \
                    and "key_id" in value[name]:
                yield f"{path}.{name}", value[name]
            yield from _containers(value[name], f"{path}.{name}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _containers(item, f"{path}[{index}]")


def test_the_two_producer_core_exclusion_sets_agree():
    # tools/validate_fixtures.py stays stdlib-only, so it carries its own copy of
    # the §4.7 annotation set. The two must never drift: `sig` is excluded there
    # by the signing rule (cover the object minus its signature), not by the set.
    import validate_fixtures as V
    assert V.PRODUCER_CORE_EXCLUDE | {"sig"} == SV.EXCLUDE
    event = load(FED)["input"]
    assert V.producer_core_of(event) == dict(SV.producer_core(event),
                                             sig=event["sig"])


# --- The standalone category (PROTOCOL.md §4.8) ---------------

def test_standalone_fixtures_are_the_generator_output():
    errors: list[str] = []
    SV.check_standalone_vectors(errors, open("/dev/null", "w"))
    assert errors == []
    # Every vector has an expectation written by hand; a `-reversed` vector
    # shares the one of its pair. The succession vectors state theirs
    # inline (ks_want, ks_carriage, ks_check_case).
    succession = {fid for fid, _ in SV.gen_succession_vectors()
                  + SV.gen_succession_admission_vectors()}
    assert {fid.removesuffix(SV.REVERSED) for fid in SV.gen_standalone_vectors()} \
        == set(SV.SA_WANT) | set(SV.SA_WANT3) | set(SV.SA_CARRIED_WANT) \
        | set(SV.SA_RETENTION_WANT) | {f.removesuffix(SV.REVERSED) for f in succession}
    assert not (set(SV.SA_WANT) | set(SV.SA_WANT3) | set(SV.SA_CARRIED_WANT)
            | set(SV.SA_RETENTION_WANT)) & succession


def test_the_printed_examples_are_reproduced_from_the_seeds():
    # PROTOCOL.md Appendix B prints these signatures as real vectors of the committed seeds.
    ex1 = load("standalone-example-1-key-form-signed-valid")["input"]
    assert ex1["sig"]["value"] == ("C57OpJbZwZSjv_OhzFgeUe552jGtoFNotdJEvTpuLzyKOjLuNkSetk1JAB-"
                                   "xWUjy54oK-1YZLrfvCp6bu3XbDQ")
    assert ex1["sig"]["key_id"] == "bmOk-cTEB4WF3kFu_uLTFSWzSwUQeBpsdB9Pt821WiU"
    ex3 = load("standalone-example-3-unknown-application-type-valid")["input"]
    assert ex3["sig"]["value"].startswith("gvNtFYTEkGJCLRgTGrytodFpdUslRHDq")
    ex2 = load("standalone-carriage-example-2-inner-signature-verifies")["input"]
    assert ex2["payload"] == ex1
    assert ex2["sig"]["value"].startswith("KWX-_qZ6o6VuQ9Pa0_cxYbAQxNBEUbD")


def test_a_minor_3_generator_mismatch_writes_nothing(monkeypatch):
    # A stream vector states its minor-2 outcome and its minor-3 summary by
    # hand; a check case states its writer verdicts by hand.
    for fid, wrong in (("standalone-stream-forged-line",
                        ("conflict-detected", "authenticated/2 member=12 findings=0 ids=[]")),
                       ("standalone-check-suffix-v1-writer-minor-2",
                        SV.SA_WANT3["standalone-check-suffix-v1-writer-minor-3"])):
        monkeypatch.setitem(SV.SA_WANT3, fid, wrong)
        try:
            SV.gen_standalone_vectors()
        except SV.GeneratorMismatch as exc:
            assert fid in str(exc)
        else:
            raise AssertionError("a wrong written expectation must stop the generator")
        monkeypatch.undo()


def test_a_generator_mismatch_writes_nothing(monkeypatch):
    fid = "standalone-key-form-signature-invalid"
    monkeypatch.setitem(SV.SA_WANT, fid, ("accept", "valid", "accept"))
    try:
        SV.gen_standalone_vectors()
    except SV.GeneratorMismatch as exc:
        assert fid in str(exc)
    else:
        raise AssertionError("a wrong written expectation must stop the generator")


def test_a_tampered_standalone_fixture_fails_verify(tmp_path, monkeypatch):
    for f in SV.FIXDIR.glob("standalone-*.json"):
        (tmp_path / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    target = tmp_path / "standalone-example-1-key-form-signed-valid.json"
    data = json.loads(target.read_text(encoding="utf-8"))
    data["input"]["payload"] = "changed"
    target.write_text(json.dumps(data), encoding="utf-8")
    (tmp_path / "standalone-carriage-no-body.json").unlink()
    (tmp_path / "standalone-unknown.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(SV, "FIXDIR", tmp_path)
    errors: list[str] = []
    SV.check_standalone_vectors(errors, open("/dev/null", "w"))
    text = "\n".join(errors)
    assert "standalone-example-1-key-form-signed-valid.json: differs from the generator" in text
    assert "the signature is stated 'valid', the library verifier says 'invalid'" in text
    assert "standalone-carriage-no-body.json is missing" in text
    assert "standalone-unknown.json: no generator" in text


def test_the_library_agrees_with_the_stdlib_verifier_on_every_standalone_signature():
    for f in sorted(SV.FIXDIR.glob("standalone-*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        events = []
        if d["shape"] == "standalone-event" and "input" in d:
            events.append((d["input"], d.get("pinned_keys")))
        if d["shape"] == "standalone-carriage" and isinstance(d["input"].get("payload"), dict):
            events.append((d["input"]["payload"], None))
        if d["shape"] == "standalone-stream":
            events += [(event, d.get("pinned_keys")) for event in d["events"]]
        if d["shape"] == "standalone-check":
            events.append((d["input"], d.get("pinned_keys")))
        for event, pinned in events:
            actor = event.get("actor") if isinstance(event.get("actor"), dict) else {}
            record = SV._key_form_record(actor.get("id")) or (pinned or {}).get(actor.get("id"))
            if "sig" in event and record is not None:
                assert SV._library_result(event, record) == V.signature_result(event, pinned), f.name


def test_the_library_checks_a_held_key_for_each_copy(tmp_path, monkeypatch):
    # A ULID copy with a held key is verified
    # by the library too, not only a key-form copy.
    event = SV.sa_ulid_actor()
    record = SV.KP.key_record(SV.KP.ED25519, SV.KP.b64u_decode(SV.pub_b64(SV.PRODUCER_SEED)))
    fixture = {"id": "standalone-stream-forged-line", "shape": "standalone-stream",
               "events": [event], "pinned_keys": {event["actor"]["id"]: record},
               "report": {"events": [{"signature": "invalid"}]}}
    (tmp_path / "standalone-stream-forged-line.json").write_text(json.dumps(fixture),
                                                               encoding="utf-8")
    monkeypatch.setattr(SV, "FIXDIR", tmp_path)
    errors: list[str] = []
    SV.check_standalone_vectors(errors, open("/dev/null", "w"))
    assert any("copy 0 signature is stated 'invalid', the library verifier says 'valid'" in e
               for e in errors)


def _generator_stops(fragment: str) -> None:
    try:
        SV.gen_standalone_vectors()
    except SV.GeneratorMismatch as exc:
        assert fragment in str(exc), str(exc)
    else:
        raise AssertionError("a validator that computes another result must stop the generator")


def test_a_changed_effective_author_stops_the_succession_generator(monkeypatch):
    # The effective author of each succession vector is written by hand
    # from PROTOCOL.md §4.8. A checker that keeps the old author after a handoff
    # stops the generator, although the minor-2 result is the same.
    original = V._next_state

    def keep_author(core, form, incoming):
        state = original(core, form, incoming)
        return (incoming[0], state[1]) if form == "handoff" else state
    monkeypatch.setattr(V, "_next_state", keep_author)
    _generator_stops("standalone-stream-succession-example-handoff")


def test_a_changed_branch_stops_the_succession_generator(monkeypatch):
    # A checker that drops the next commitment of a recovery merges the two
    # branches of a fork into one state.
    original = V._next_state

    def no_commitment(core, form, incoming):
        state = original(core, form, incoming)
        return (state[0], None) if form == "recovery" else state
    monkeypatch.setattr(V, "_next_state", no_commitment)
    _generator_stops("standalone-stream-succession-two-recoveries-and-successor-event")


def test_a_changed_writer_rule_stops_the_succession_generator(monkeypatch):
    monkeypatch.setattr(V, "scenario_writer_result", lambda *a, **k: "conformant")
    _generator_stops("standalone-stream-succession-two-commitments")


def test_the_succession_example_keeps_its_printed_signatures(monkeypatch):
    # PROTOCOL.md Appendix B.4 prints the signatures of its example; the generator reproduces
    # them from the seeds and refuses a value that differs.
    # X's es256 event is in the es256 X-recovery fixture.
    for eid, value in SV.KS_PRINTED_SIGS.items():
        assert any(e.get("event_id") == eid and e["sig"]["value"] == value
                   for fid in ("standalone-stream-succession-example",
                               "standalone-stream-succession-example-handoff",
                               "standalone-stream-succession-example-unrelated-recovery-es256")
                   for e in load(fid)["events"])
    monkeypatch.setitem(SV.KS_PRINTED_SIGS, "01JB1A3E2P3W4S5T6V7W8X9Y0Z", "x")
    try:
        SV.ks_printed_example()
    except SV.GeneratorMismatch as exc:
        assert "01JB1A3E2P3W4S5T6V7W8X9Y0Z" in str(exc)
    else:
        raise AssertionError("a changed printed signature must stop the generator")


def test_the_carriage_columns_share_the_inner_bytes():
    # Both columns of the TRZ-FAM-247 carriage table carry the same inner
    # bytes; only the carrier's schema_minor differs.
    names = sorted(f.stem[:-len("-minor-2")] for f in
                   SV.FIXDIR.glob("standalone-carriage-key-succession-*-minor-2.json"))
    assert len(names) == 9
    for name in names:
        two, three = load(f"{name}-minor-2"), load(f"{name}-minor-3")
        assert two["input"]["payload"] == three["input"]["payload"], name
        assert {k: v for k, v in two["input"].items() if k != "schema_minor"} == \
            {k: v for k, v in three["input"].items() if k != "schema_minor"}, name
        assert (two["input"]["schema_minor"], three["input"]["schema_minor"]) == (2, 3)
        # One reader result for the same inner bytes (TRZ-ENV-039).
        assert two["outcome"] == three["outcome"], name
    pair = ("standalone-carriage-key-succession-payload-broken-minor-2",
            "standalone-carriage-key-succession-payload-broken-minor-3")
    assert [load(f)["expected"] for f in pair] == ["accept", "reject"]
    assert load(pair[1])["reject_reason"] == "inner_event_malformed"
    assert "schema_minor" not in load(pair[0])["input"]["payload"]


def test_appendix_b_prints_the_events_of_the_fixtures():
    # Each JSON block of PROTOCOL.md Appendix B is an event of a committed
    # standalone fixture, signature included.
    import json
    import re
    import validate_fixtures as V
    text = V.appendix_b((V.REPO_ROOT / "docs/protocol/PROTOCOL.md").read_text(encoding="utf-8"))
    blocks = [json.loads(b) for b in re.findall(r"```json\n(.*?)```", text, re.S)]
    assert len(blocks) == 8
    held = []

    def collect(node):
        if isinstance(node, dict):
            if "sig" in node:
                held.append(node)
            node = list(node.values())
        if isinstance(node, list):
            for item in node:
                collect(item)

    for path in (V.REPO_ROOT / "conformance/fixtures").glob("standalone-*.json"):
        collect(json.loads(path.read_text(encoding="utf-8")))
    missing = [b["event_id"] for b in blocks if b not in held]
    assert not missing

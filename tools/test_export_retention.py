"""Unit tests for the export-retention trace shapes (tools/export_retention.py).

Every `export-retention-*` and `remote-pin-kind-*` fixture must validate, and a
fixture that states a wrong outcome for any rule of REFERENCE.md §14.6 — the delete
eligibility, publish-before-delete, the progress verification order, the
incarnation filter, hole coverage, per-origin contiguity, the NULL remote kind —
must fail. Each negative below edits one stated fact of a real fixture.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import export_retention as ER  # noqa: E402
import validate_fixtures as V  # noqa: E402

FIXTURES = Path(__file__).resolve().parents[1] / "conformance" / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def problems(data: dict) -> list[str]:
    if data["shape"] == ER.EXPORT_TRACE_SHAPE:
        return ER.validate_export_retention_trace(data, V.jcs)
    return ER.validate_remote_pin_copy(data)


def ours() -> list[Path]:
    return sorted(p for p in FIXTURES.glob("*.json")
                  if p.name.startswith(("export-retention-", "remote-pin-kind-")))


def test_corpus_has_the_32_fixtures():
    assert len(ours()) >= 45


@pytest.mark.parametrize("path", ours(), ids=lambda p: p.stem)
def test_fixture_is_valid(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["shape"] in {ER.EXPORT_TRACE_SHAPE, ER.REMOTE_PIN_SHAPE}
    assert problems(data) == []


def step_of(data, kind, nth=0):
    return [s for s in data["steps"] if s["kind"] == kind][nth]


def test_tok_matches_reference_6_4():
    assert ER.tok("leaf-a") == "nrswczrnme"   # base32("leaf-a") = NRSWCZRNME======
    assert ER.export_stream_of("agg") == "trenza_fed_mftwo"   # base32("agg") = MFTWO===


def test_subject_matching_is_whole_token():
    assert ER.subject_matches("_trenza.fed.x.>", "_trenza.fed.x.a.b")
    assert not ER.subject_matches("_trenza.fed.x.>", "_trenza.fed.x")
    assert not ER.subject_matches("$JS.API.DIRECT.GET.trenza_fedack_*", "$JS.API.DIRECT.GET.trenza_fedack_ab")


# --- exporter -----------------------------------------------------------------

def test_sweep_that_trims_a_pin_record_fails():
    d = load("export-retention-pin-chain-splits-trim-run")
    step_of(d, "sweep")["outcome"]["intents"][0]["export_to"] = 3
    assert problems(d)


def test_sweep_that_trims_a_pending_row_fails():
    d = load("export-retention-pending-row-never-trimmed")
    step_of(d, "sweep")["outcome"]["intents"] = [
        {"control_id": d["steps"][0]["outcome"]["intents"][0]["control_id"],
         "export_from": 1, "export_to": 3}]
    assert problems(d)


def test_horizon_is_inclusive_at_the_boundary_only():
    d = load("export-retention-horizon-boundary")
    d["steps"][0]["outcome"]["intents"] = d["steps"][1]["outcome"]["intents"]
    assert problems(d)


def test_sweep_before_every_floor_fails():
    d = load("export-retention-trim-waits-for-every-peer-floor")
    d["steps"][0]["outcome"]["intents"][0]["export_to"] = 3
    assert problems(d)


def test_delete_before_publish_is_refused():
    d = load("export-retention-crash-before-publish-same-control-id")
    d["steps"][1]["outcome"] = {"result": "deleted"}
    assert problems(d)


def test_restart_recovery_is_computed():
    d = load("export-retention-crash-after-publish-before-delete")
    step_of(d, "crash_restart")["outcome"]["recovery"][0]["action"] = "publish"
    assert problems(d)


def test_published_control_must_be_the_signed_intent_map():
    d = load("export-retention-published-control-is-the-intent-map")
    pub = step_of(d, "publish")
    pub["control"]["body"]["positions"][1]["origin_seq"] = 41
    assert problems(d)


@pytest.mark.parametrize("name", [
    "export-retention-progress-stale-incarnation",
    "export-retention-progress-future-floor",
    "export-retention-progress-other-exporter-stream",
    "export-retention-progress-delayed-lower-ignored",
])
def test_progress_refusal_cannot_be_restated_as_accepted(name):
    d = load(name)
    d["steps"][-1]["outcome"] = {"result": "accepted"}
    assert problems(d)


def test_forged_progress_is_unauthorized():
    d = load("export-retention-progress-forged-or-misdirected")
    d["steps"][0]["outcome"] = {"result": "accepted"}
    assert problems(d)


def test_peer_cannot_publish_the_control_subject():
    d = load("export-retention-grant-rows-exact")
    for s in d["steps"]:
        if s["role"].startswith("peer:") and s["subject"].endswith(".ctl"):
            s["outcome"]["result"] = "allowed"
    assert problems(d)


# --- receiver -----------------------------------------------------------------

def test_interleavings_advance_different_origin_sets():
    one = load("export-retention-partial-deletion-interleaving-1")
    two = load("export-retention-partial-deletion-interleaving-2")
    adv_two = step_of(two, "accept_gap")["outcome"]["advanced"]
    step_of(one, "accept_gap")["outcome"]["advanced"] = adv_two
    assert problems(one)


def test_old_incarnation_control_is_never_stored():
    d = load("export-retention-old-incarnation-trim-ignored")
    d["steps"][2]["outcome"] = {"result": "stored"}
    assert problems(d)


def test_old_incarnation_row_never_covers_a_hole():
    d = load("export-retention-old-incarnation-trim-ignored")
    d["steps"][1]["outcome"]["reason"] = "export_gap"
    assert problems(d)


def test_behind_cursor_is_refused_and_changes_nothing():
    d = load("export-retention-origin-cursor-behind-refused")
    step_of(d, "accept_gap")["outcome"] = {"result": "accepted", "advanced": {"dom-b": 200}}
    assert problems(d)


def test_retry_is_a_noop_not_a_second_row():
    d = load("export-retention-accept-gap-retry-is-noop")
    d["steps"][-1]["after"]["audit_rows"] = 2
    assert problems(d)


def test_lag_horizon_boundary():
    d = load("export-retention-control-lag-horizon")
    d["steps"][1]["after"]["stopped_reason"] = "export_hole_unexplained"
    assert problems(d)


def test_unexplained_hole_cannot_be_accepted():
    d = load("export-retention-unexplained-hole-never-accepted")
    d["steps"][-1]["outcome"] = {"result": "accepted", "advanced": {"leaf-a": 4}}
    assert problems(d)


def test_tampered_trim_digest_is_detected():
    d = load("export-retention-control-valid-and-duplicate")
    c = d["steps"][0]["control"]
    c["export_stream_incarnation"] = "01JE0000000000000000000099"   # altered after signing
    assert problems(d)


def test_expected_must_match_the_trace():
    d = load("export-retention-control-lag-horizon")
    d["expected"] = "transition-valid"
    assert problems(d)


# --- The remote pin copy ---------------------------------------------------------

def test_remote_copy_kind_is_null_not_a_value():
    d = load("remote-pin-kind-agent-copy-is-null")
    d["steps"][0]["after"]["actor_kind"] = "agent"
    assert problems(d)


def test_remote_copy_steps_assert_the_null():
    d = load("remote-pin-kind-agent-copy-is-null")
    del d["steps"][1]["after"]["actor_kind"]
    assert problems(d)


def test_envelope_kind_is_not_copied_locally():
    d = load("remote-pin-kind-local-validation-unchanged")
    d["steps"][0]["after"]["actor_kind"] = "service"
    assert problems(d)


def test_remote_genesis_carries_no_enrolled_kind():
    d = load("remote-pin-kind-service-copy-is-null")
    d["steps"][0]["enrolled_kind"] = "service"
    assert problems(d)


def test_local_kind_mismatch_still_refused():
    d = load("remote-pin-kind-local-validation-unchanged")
    d["steps"][-1]["outcome"] = {"result": "accepted"}
    assert problems(d)


def test_validator_dispatches_both_shapes(tmp_path):
    (tmp_path / "conformance" / "fixtures").mkdir(parents=True)
    for p in FIXTURES.glob("*.json"):
        (tmp_path / "conformance" / "fixtures" / p.name).write_text(p.read_text(encoding="utf-8"),
                                                                     encoding="utf-8")
    bad = copy.deepcopy(load("remote-pin-kind-agent-copy-is-null"))
    bad["steps"][0]["after"]["actor_kind"] = "agent"
    (tmp_path / "conformance" / "fixtures" / "remote-pin-kind-agent-copy-is-null.json").write_text(
        json.dumps(bad), encoding="utf-8")

    class Sink(list):
        def write(self, s):
            self.append(s)

        def flush(self):
            pass

    out, err = Sink(), Sink()
    assert V.validate(tmp_path, out, err) == 1
    assert any("REMOTE PIN COPY" in line for line in err)


@pytest.mark.parametrize("name", ["export-retention-trim-waits-for-every-peer-floor",
                                  "export-retention-old-incarnation-trim-ignored"])
def test_malformed_trace_is_reported_not_raised(name):
    d = load(name)
    side = "exporter" if "exporter" in d else "receiver"
    d[side] = {"peers": [1, 2], "source": "x", "records": "nope", "controls": [1]}
    assert problems(d)


def test_malformed_pin_trace_is_reported_not_raised():
    d = load("remote-pin-kind-agent-copy-is-null")
    d["steps"][1] = {"kind": "rotation", "after": [1]}
    assert problems(d)


# --- Resigned malformed controls, late conflicts and history pairing ----------

def _resign(control, key):
    c = {k: v for k, v in control.items() if k != "sig"}
    c["sig"] = {"key_id": key, "digest": ER.control_digest(c, V.jcs)}
    return c


@pytest.mark.parametrize("edit", [
    lambda c: c.update(v=True), lambda c: c.update(v=1.0), lambda c: c.pop("control_id"),
    lambda c: c.update(control_id="x"),
    lambda c: c["body"]["positions"][0].update(export_seq=True),
    lambda c: c["body"]["positions"][0].update(export_seq=4.0),
])
def test_resigned_malformed_trim_is_never_stored(edit):
    d = load("export-retention-control-valid-and-duplicate")
    c = copy.deepcopy(d["steps"][0]["control"])
    edit(c)
    d["steps"] = [{"kind": "control", "control": _resign(c, c["sig"]["key_id"]),
                   "outcome": {"result": "refused", "reason": "control_malformed"},
                   "after": {"controls_total": 0}}]
    d["expected"] = "reject"
    assert problems(d) == []


@pytest.mark.parametrize("edit", [
    lambda c: c.update(v=True), lambda c: c.update(v=1.0), lambda c: c.pop("control_id"),
    lambda c: c["body"].update(export_seq_floor=True),
    lambda c: c["body"].update(export_seq_floor=1.0),
])
def test_resigned_malformed_progress_never_moves_the_floor(edit):
    d = load("export-retention-progress-floor-not-landing")
    c = copy.deepcopy(d["steps"][0]["control"])
    edit(c)
    d["steps"] = [{"kind": "progress", "subject_peer": d["steps"][0]["subject_peer"],
                   "control": _resign(c, c["sig"]["key_id"]),
                   "outcome": {"result": "rejected", "reason": "control_malformed"},
                   "after": {"ack_floors": {"agg": 0}}}]
    d["expected"] = "reject"
    assert problems(d) == []


def test_late_conflict_cannot_be_accepted():
    d = load("export-retention-late-conflicting-trim-unexplains-gap")
    d["steps"][-1]["outcome"] = {"result": "accepted", "advanced": {"leaf-a": 5}}
    assert problems(d)


def test_history_pairing_refused_while_trim_outstanding():
    d = load("export-retention-history-pairing-waits-for-trims")
    d["steps"][1]["outcome"] = {"result": "paired"}
    assert problems(d)


# --- Control signers, revocation and recreated export streams -----------------

@pytest.mark.parametrize("name,index", [
    ("export-retention-control-signer-authority", 0),     # another domain's authority
    ("export-retention-control-signer-authority", 1),     # not an authority key
    ("export-retention-control-signer-authority", 2),     # expired at issued_at
    ("export-retention-control-signer-authority", 3),     # not yet active
    ("export-retention-control-superseded-key-refused", 0),
    ("export-retention-control-signer-revoked", 0),
])
def test_unauthenticated_signer_is_never_stored(name, index):
    d = load(name)
    d["steps"][index]["outcome"] = {"result": "stored"}
    assert problems(d)


def test_historical_trim_after_rotation_is_valid_evidence():
    d = load("export-retention-trim-delivered-after-key-rotation")
    d["steps"][1]["outcome"] = {"result": "refused", "reason": "control_unauthorized"}
    assert problems(d)


def test_revocation_withdraws_coverage():
    d = load("export-retention-revocation-withdraws-stored-evidence")
    d["steps"][-1]["outcome"] = {"result": "accepted", "advanced": {"leaf-a": 4}}
    assert problems(d)


def test_progress_signer_needs_the_peer_authority():
    d = load("export-retention-progress-signer-authority")
    d["steps"][0]["outcome"] = {"result": "accepted"}
    assert problems(d)


def test_recreation_locators_are_recomputed():
    d = load("export-retention-recreation-scopes-locators")
    step = [s for s in d["steps"] if s["kind"] == "recreate"][0]
    step["after"]["locators"][4]["export_seq"] = 1     # an I2 position reused for two rows
    assert problems(d)


def test_abandoned_intent_never_deletes_in_the_new_incarnation():
    d = load("export-retention-recreation-scopes-locators")
    for s in d["steps"]:
        if s.get("outcome") == {"result": "refused", "reason": "intent_abandoned"}:
            s["outcome"] = {"result": "deleted"}
    assert problems(d)


def _ddl(names):
    """The REFERENCE.md §9.3 statements that create or index the named tables."""
    import re
    text = (Path(__file__).resolve().parents[1] / "docs" / "reference" / "REFERENCE.md").read_text()
    text = re.sub(r"--[^\n]*", "", text)          # SQL comments may hold a ';'
    out = []
    for m in re.finditer(r"CREATE (?:UNIQUE )?(?:TABLE|INDEX)[^;]*;", text):
        stmt = m.group(0)
        if any(re.search(rf"\b(TABLE {n} \(|ON {n} )", stmt) for n in names):
            out.append(stmt)
    return out


def test_reference_ddl_scopes_the_export_locator_by_incarnation():
    """Executes the actual §9.3 DDL: a recreated stream reuses export_seq 1 for a
    new row while the old row keeps its own locator history — unique per
    incarnation, never across; a second row at one (incarnation, seq) fails."""
    import sqlite3
    db = sqlite3.connect(":memory:")
    stmts = _ddl(["federated_records", "export_incarnations", "export_locator_history"])
    assert len(stmts) >= 6
    for s in stmts:
        db.execute(s)
    row = ("INSERT INTO federated_records (event_id, origin_domain, origin_seq, recv_seq, log_seq, "
           "envelope, fed_path, export_state, export_incarnation, export_seq, received_at) "
           "VALUES (?, 'leaf-a', ?, ?, ?, x'00', '[]', 'exported', ?, ?, 't')")
    db.execute(row, ("E1", 1, 1, 1, "I1", 1))
    db.execute("INSERT INTO export_locator_history VALUES ('I1', 1, 'E1')")
    db.execute(row, ("E2", 2, 2, 2, "I2", 1))                 # I2 reuses sequence 1
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(row, ("E3", 3, 3, 3, "I2", 1))             # but never within I2
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO export_locator_history VALUES ('I1', 1, 'E9')")


# --- Superseded and equal attestation activations -----------------------------

@pytest.mark.parametrize("variant", ["after-hole", "before-hole", "across-restart"])
def test_learned_supersession_withdraws_stored_trim(variant):
    d = load(f"export-retention-learned-supersession-withdraws-trim-{variant}")
    d["steps"][-1]["outcome"] = {"result": "accepted", "advanced": {"leaf-a": 4}}
    assert problems(d)


@pytest.mark.parametrize("index", [0, 1])
def test_equal_activation_never_authorizes(index):
    d = load("export-retention-equal-activation-attestations-refused")
    d["steps"][index]["outcome"] = {"result": "stored"}
    assert problems(d)


def test_identical_replay_is_not_a_tie():
    d = load("export-retention-identical-attestation-replay-is-not-a-tie")
    d["steps"][0]["outcome"] = {"result": "refused", "reason": "control_unauthorized"}
    assert problems(d)


def test_progress_tie_never_moves_the_floor():
    d = load("export-retention-progress-equal-activation-refused")
    d["steps"][0]["outcome"] = {"result": "accepted"}
    assert problems(d)


# --- The exported attestation history is permanent, and every record is
# authenticated against the attestations finalized from its origin ----------

ATTESTATION_TRACES = {
    1: "export-retention-attestation-history-pairing-after-class-window",
    2: "export-retention-attestation-lagging-peer-body-holes",
    3: "export-retention-attestation-historical-rotation-and-revocation",
    4: "export-retention-attestation-survives-receiver-restart",
    5: "export-retention-attestation-relayed-origin",
    6: "export-retention-attestation-missing-refused",
    7: "export-retention-attestation-wrong-origin-refused",
    8: "export-retention-attestation-learned-revocation-refused",
}


@pytest.mark.parametrize("n", sorted(ATTESTATION_TRACES))
def test_attestation_trace_is_valid(n):
    assert problems(load(ATTESTATION_TRACES[n])) == []


@pytest.mark.parametrize("n", [3, 6, 7, 8])
def test_removing_the_authentication_step_fails_the_refusal_traces(n, monkeypatch):
    """The refusal traces depend on the authentication step of
    `Receiver.message`: without that step they do not validate, because the
    receiver would advance its cursor on origin coordinates alone."""
    d = load(ATTESTATION_TRACES[n])
    assert problems(copy.deepcopy(d)) == []
    monkeypatch.setattr(ER.Receiver, "authenticate", lambda self, step, where, errs: None)
    assert problems(d)


def test_authenticating_against_the_relay_fails_the_relayed_trace(monkeypatch):
    d = load(ATTESTATION_TRACES[5])
    monkeypatch.setattr(ER.Receiver, "trust_for", lambda self, origin: self.authority)
    assert problems(d)


def test_forgetting_finalized_attestations_at_restart_fails(monkeypatch):
    d = load(ATTESTATION_TRACES[4])

    def forget(self):
        self.attestations, self.revoked = [], set()
    monkeypatch.setattr(ER.Authority, "rebuild", forget)
    assert problems(d)


@pytest.mark.parametrize("n", [1, 2, 5])
def test_a_trimmable_attestation_fails_the_permanence_traces(n, monkeypatch):
    d = load(ATTESTATION_TRACES[n])
    monkeypatch.setattr(ER, "PERMANENT_KINDS", {"pin"})
    assert problems(d)


def test_superseded_key_after_activation_cannot_be_restated_as_finalized():
    d = load(ATTESTATION_TRACES[3])
    probe = next(s for s in d["steps"] if s.get("probe") and s["broker_time"] == "2026-11-05T00:00:00Z")
    probe["outcome"] = {"result": "finalized", "progress_floor": 4}
    assert problems(d)


def test_old_timestamp_replay_after_revocation_is_refused():
    d = load(ATTESTATION_TRACES[3])
    replay = next(s for s in d["steps"] if s.get("probe") and s["broker_time"] == "2026-10-15T00:00:00Z")
    replay["outcome"] = {"result": "finalized", "progress_floor": 6}
    assert problems(d)


def test_a_probe_leaves_the_state_unchanged():
    d = load(ATTESTATION_TRACES[3])
    probe = next(s for s in d["steps"] if s.get("probe"))
    probe["after"]["export_checkpoint"] = 4
    assert problems(d)


def test_accepted_losses_never_include_the_attestation():
    d = load(ATTESTATION_TRACES[2])
    d["steps"][-1]["after"]["accepted_losses"] = [2, 3, 4]
    assert problems(d)


def test_tampered_record_digest_is_refused():
    d = load(ATTESTATION_TRACES[1])
    d["steps"][-1]["broker_sig"]["digest"] = "sha256:" + "0" * 64
    assert problems(d)


def test_record_authentication_needs_an_authenticating_trace():
    d = load(ATTESTATION_TRACES[4])
    del d["receiver"]["authenticate_records"]
    assert any("authenticate_records" in e for e in problems(d))


def test_unsigned_record_in_an_authenticating_trace_is_a_fixture_error():
    d = load(ATTESTATION_TRACES[4])
    del d["steps"][-1]["broker_sig"]
    assert any("broker_sig" in e for e in problems(d))


def test_a_probe_leaves_the_receiver_clock_unchanged():
    """A probe's `now` is judged on the copy only: a later real step at an
    earlier instant is still valid, and the clock in the trace never moved."""
    d = load(ATTESTATION_TRACES[4])
    probe = copy.deepcopy(d["steps"][-1])
    probe.update(probe=True, now=3600, after={"export_checkpoint": 1, "cursors": {"leaf-a": 1}})
    d["steps"].insert(2, probe)
    d["steps"][-1]["now"] = 10
    assert problems(d) == []

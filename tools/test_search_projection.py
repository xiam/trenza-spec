"""Break tests for the search-projection fixture engine.

The `search-projection` shape recomputes the metadata-only projection of
PROTOCOL.md §13.2 / REFERENCE.md §13.2 from the four durable sources a fixture
states. These tests lock in that the engine refuses a fixture whose stated rows,
answers or equivalence claims differ from what the rules produce, so the corpus
cannot drift into asserting a payload index, a single-horizon retention rule, or
an actor on a sourced body-less entry.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import validate_fixtures as V  # noqa: E402

FIXTURES = Path(__file__).resolve().parent.parent / "conformance" / "fixtures"


def fixture(fid):
    return json.loads((FIXTURES / f"{fid}.json").read_text())


def problems(data):
    return V.validate_search_projection(data)


def has(data, token):
    return any(token in e for e in problems(data))


SEARCH_FIXTURES = sorted(p.stem for p in FIXTURES.glob("search-*.json"))


def test_the_search_fixtures_are_valid_and_cover_the_seven_acceptance_lines():
    assert len(SEARCH_FIXTURES) == 9
    for fid in SEARCH_FIXTURES:
        assert problems(fixture(fid)) == [], fid


def test_a_body_less_row_is_the_demoted_row_not_the_envelope():
    data = fixture("search-body-expiry-demotes-to-body-less")
    assert problems(data) == []
    bad = copy.deepcopy(data)
    for step in bad["steps"]:
        if step["do"] == "reconcile":
            # the envelope-only members survived the demotion
            step["expect"]["projection"][0]["type"] = "message"
            break
    assert has(bad, "expect.projection differs")


def test_a_body_less_row_is_found_by_nothing_only_the_envelope_held():
    data = fixture("search-body-expiry-demotes-to-body-less")
    bad = copy.deepcopy(data)
    after = [s for s in bad["steps"] if s["do"] == "query" and s["filter"] == {"type": "message"}][1]
    after["expect"]["found"] = [bad["sources"]["log"][0]["event_id"]]
    assert has(bad, "finds []")


def test_a_row_is_removed_only_when_both_sources_are_gone():
    data = fixture("search-removal-only-when-both-sources-gone")
    bad = copy.deepcopy(data)
    # claim the row vanished when only the body expired
    first = [s for s in bad["steps"] if s["do"] == "reconcile"][0]
    first["expect"]["projection"] = []
    assert has(bad, "expect.projection differs")


def test_a_body_outliving_its_tombstone_keeps_its_envelope_row():
    data = fixture("search-body-outlives-tombstone")
    bad = copy.deepcopy(data)
    first = [s for s in bad["steps"] if s["do"] == "reconcile"][0]
    first["expect"]["projection"] = []
    assert has(bad, "expect.projection differs")
    wrong_equiv = copy.deepcopy(data)
    rebuild = [s for s in wrong_equiv["steps"] if s["do"] == "rebuild"][0]
    rebuild["expect"]["equals_live"] = False
    assert has(wrong_equiv, "equals the live one")


def test_a_sourced_body_less_row_names_no_actor():
    data = fixture("search-body-less-local-vs-federated")
    bad = copy.deepcopy(data)
    last = [s for s in bad["steps"] if s["do"] == "reconcile"][0]
    sourced = [r for r in last["expect"]["projection"] if "origin_domain" in r][0]
    sourced["actor_id"] = "01JADZAGENTRKM4P6R8S0V2W4Z"
    assert has(bad, "expect.projection differs")


def test_a_local_body_less_entry_needs_a_permanent_reservation():
    data = fixture("search-body-expiry-demotes-to-body-less")
    bad = copy.deepcopy(data)
    bad["sources"]["stream_reservations"] = []
    assert has(bad, "no permanent reservation")


def test_a_rejected_row_is_never_indexed():
    data = fixture("search-rejected-rows-excluded")
    bad = copy.deepcopy(data)
    rejected = [a for a in bad["sources"]["acceptance_index"] if a["result"] == "rejected"][0]
    # flipping the tombstone to accepted must change the rebuilt projection
    rejected["result"], rejected["origin_seq"] = "accepted", 9999
    rejected.pop("reason")
    assert problems(bad)


def test_a_rejected_tombstone_with_a_retained_body_is_refused():
    data = fixture("search-rejected-rows-excluded")
    bad = copy.deepcopy(data)
    for a in bad["sources"]["acceptance_index"]:
        a["result"], a["reason"] = "rejected", "presence_invalid_state"
        a.pop("origin_seq", None)
    assert has(bad, "the log holds accepted events only")


def test_payload_text_is_never_a_term():
    data = fixture("search-payload-not-indexed-plaintext")
    bad = copy.deepcopy(data)
    witness_query = [s for s in bad["steps"] if s["do"] == "query" and s["filter"] == {"q": "zebrafish"}][0]
    witness_query["expect"]["found"] = [bad["sources"]["log"][0]["event_id"]]
    assert has(bad, "finds []")
    # a projection that carried the payload is refused
    leaky = copy.deepcopy(data)
    feed = leaky["steps"][0]
    feed["expect"]["projection"][0]["payload"] = "zebrafish quartz meridian handoff"
    assert has(leaky, "expect.projection differs")


def test_a_witness_must_be_present_in_a_plaintext_payload_and_absent_from_a_sealed_one():
    plain = fixture("search-payload-not-indexed-plaintext")
    bad = copy.deepcopy(plain)
    bad["payload_witness"] = {bad["sources"]["log"][0]["event_id"]: "absentword"}
    assert has(bad, "must carry the witness text")
    sealed = fixture("search-payload-not-indexed-encrypted")
    bad = copy.deepcopy(sealed)
    bad["sources"]["log"][0]["payload"] = "quartzAAAA"
    assert has(bad, "must not carry the witness text in the clear")


def test_rows_stay_inside_their_field_sets():
    rows = {"X": {"event_id": "X", "detail": "body-less", "actor_id": "a", "host_id": "h", "type": "message"}}
    assert V.sp_row_problems(rows)
    rows = {"X": {"event_id": "X", "detail": "envelope", "payload": "p"}}
    assert V.sp_row_problems(rows)


def test_a_sourced_recv_seq_annotation_may_differ_and_the_overlay_wins():
    data = fixture("search-sourced-receiving-sequence-overlay")
    assert problems(data) == []
    env = [e for e in data["sources"]["log"] if e["origin_domain"] != data["domain"]][0]
    assert env["recv_seq"] != 41
    feed = data["steps"][0]["expect"]["projection"]
    assert {r["recv_seq"] for r in feed} == {41, 42}
    bad = copy.deepcopy(data)
    for r in bad["steps"][0]["expect"]["projection"]:
        if r["recv_seq"] == 41:
            r["recv_seq"] = env["recv_seq"]
    assert has(bad, "expect.projection differs")

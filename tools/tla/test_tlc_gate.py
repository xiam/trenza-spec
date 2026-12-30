"""Unit tests for tlc_gate (parsing, classification, evaluation, verification).

The end-to-end failure paths run real TLC through `make check-specs` in
test_gate_integration.py; these pin the pure functions and the orchestration
with an injected runner.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

from check_specs import run
from test_check_specs import GOOD_LOG, repo  # noqa: F401  (fixture)
from tlc_gate import TlcRun, classify, parse_constants, parse_output, verify_record

WARN = """Warning: The variable x was changed while it is specified as UNCHANGED at
line 12, col 5 to line 12, col 20 of module Foo
"""
HEADER_WITH_LOCATION = "<Act line 5, col 1 to line 5, col 4 of module M (7 9 9 20)>: 0:5\n"


def test_parse_frame_warning_wrapped_across_lines() -> None:
    p = parse_output(WARN + GOOD_LOG)
    assert p["frame_warnings"] == [{"module": "Foo", "line": 12, "variable": "x"}]


def test_parse_actions_stats_and_location_suffix() -> None:
    p = parse_output(GOOD_LOG + "The coverage statistics at later\n" + HEADER_WITH_LOCATION)
    assert p["distinct_states"] == 10 and p["states_left"] == 0 and p["depth"] == 3
    assert p["action_counts"]["Act"] == {"distinct": 0, "generated": 5}  # only the last coverage block counts


def test_classify() -> None:
    done = parse_output(GOOD_LOG)
    assert classify(0, done) == "completed"
    assert classify(-9, done) == "interrupted"
    assert classify(0, parse_output("Progress: 5 states generated, 3 distinct states found, 2 states left on queue.\n")) == "incomplete"
    assert classify(255, done) == "error"
    viol = parse_output("Error: Invariant Inv is violated.\nState 1: <Init>\nState 2: <A>\n")
    assert viol["violated"] == "Inv" and viol["trace_length"] == 2
    assert classify(12, viol) == "counterexample"
    assert classify(12, parse_output("junk")) == "error"
    assert parse_output("Error: Temporal properties were violated.\n")["violated"] == "temporal"


def test_parse_constants() -> None:
    cfg = "SPECIFICATION Spec\nCONSTANTS\n  N = 3   \\* size\n  K = 2\nINVARIANT Inv\nCONSTANT M = 1\nSYMMETRY X\n"
    assert parse_constants(cfg) == {"N": "3", "K": "2", "M": "1"}


def _run(repo: Path, log: str, rc: int = 0, gate: dict | None = None):
    if gate is not None:
        (repo / "specs/tlc-gate.json").write_text(json.dumps(gate))

    def runner(jar, specs_dir, cfg, stdout, stderr):
        return TlcRun(returncode=rc, output=log, command=("java",))

    out, err = io.StringIO(), io.StringIO()
    code = run(repo, single="Foo", stdout=out, stderr=err, install=False, tlc_runner=runner)
    return code, err.getvalue(), json.loads((repo / "build/tlc-evidence/Foo.json").read_text())


def test_frame_warning_fails_even_with_exit_zero(repo: Path) -> None:  # noqa: F811
    code, err, rec = _run(repo, WARN + GOOD_LOG)
    assert code == 1 and "FRAME WARNING" in err and rec["exit_code"] == 0


def test_unreachable_action_fails(repo: Path) -> None:  # noqa: F811
    log = GOOD_LOG.replace("<Act line 5, col 1 to line 5, col 4 of module M>: 3:9", "<Act line 5, col 1 to line 5, col 4 of module M>: 0:0")
    code, err, _ = _run(repo, log)
    assert code == 1 and "UNREACHABLE ACTION" in err and "never fired" in err


def test_interrupted_and_incomplete_are_not_results(repo: Path) -> None:  # noqa: F811
    code, err, rec = _run(repo, GOOD_LOG, rc=-9)
    assert code == 1 and rec["classification"] == "interrupted" and "NOT A RESULT" in err
    code, err, rec = _run(repo, "Progress: 9 states generated, 5 distinct states found, 3 states left on queue.\n")
    assert code == 1 and rec["classification"] == "incomplete"


def test_stale_declaration_for_a_removed_config_fails(repo: Path) -> None:  # noqa: F811
    gate = json.loads((repo / "specs/tlc-gate.json").read_text())
    gate["configs"]["Gone"] = {"outcome": "pass", "required_actions": ["Act"]}
    (repo / "specs/tlc-gate.json").write_text(json.dumps(gate))

    def runner(jar, specs_dir, cfg, stdout, stderr):
        return TlcRun(returncode=0, output=GOOD_LOG)

    out, err = io.StringIO(), io.StringIO()
    assert run(repo, single=None, stdout=out, stderr=err, install=False, tlc_runner=runner) == 1
    assert "STALE DECLARATION" in err.getvalue()


def test_verify_record_paths(repo: Path) -> None:  # noqa: F811
    _run(repo, GOOD_LOG)
    path = repo / "build/tlc-evidence/Foo.json"
    specs = repo / "specs"
    assert verify_record(path, specs, claim_distinct_states=10) == []
    assert any("CLAIM MISMATCH" in f for f in verify_record(path, specs, claim_distinct_states=9))
    rec = json.loads(path.read_text())
    rec["exit_code"] = None
    path.write_text(json.dumps(rec))
    assert any("NO EXIT CODE" in f for f in verify_record(path, specs))
    assert any("UNREADABLE" in f for f in verify_record(repo / "nope.json", specs))

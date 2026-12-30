"""The TLC evidence gate, end to end, through the real ``make check-specs``.

Parser tests alone are not sufficient: each failure path below is a
deliberate break of a tiny model, run against the pinned TLC jar by the same
``make check-specs`` that checks the models, in a scratch repository (Makefile + tools
copied, ``specs/`` replaced). The model is named ``Smoke`` because that module
is the one pairing-exempt name, so the full-suite run needs no prose partner.
"""

from __future__ import annotations

import json
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
JAR = REPO / "tools/tla/tla2tools.jar"

GOOD_TLA = """---- MODULE Smoke ----
EXTENDS Naturals
VARIABLES x, y
Init == x = 0 /\\ y = 0
Inc == x < 3 /\\ x' = x + 1 /\\ UNCHANGED y
Bump == y < 2 /\\ y' = y + 1 /\\ UNCHANGED x
Never == x > 10 /\\ x' = x /\\ UNCHANGED y
Done == y = 2 /\\ UNCHANGED <<x, y>>
Next == Inc \\/ Bump \\/ Never \\/ Done
Spec == Init /\\ [][Next]_<<x, y>>
Inv == x \\in 0..3
Low == x < 2
====
"""
CFG = "SPECIFICATION Spec\nINVARIANT Inv\n"


def gate(required, outcome="pass", violated=None) -> str:
    decl = {"outcome": outcome, "required_actions": required}
    if violated:
        decl["violated"] = violated
    return json.dumps({"schema": "trenza-tlc-gate/v1", "configs": {"Smoke": decl}})


@pytest.fixture(scope="module", autouse=True)
def _require_jar():
    # Fails, not skips: a skipped integration test is the silent-green this gate exists to stop.
    assert JAR.is_file(), "tools/tla/tla2tools.jar missing -- run `make install-tla` (test-py does)"
    assert shutil.which("java"), "java is required for the gate integration tests"


def make_repo(tmp: Path, tla: str, cfg: str, gate_json: str | None, extra: dict | None = None) -> Path:
    shutil.copy2(REPO / "Makefile", tmp / "Makefile")
    shutil.copytree(REPO / "tools/tla", tmp / "tools/tla", ignore=shutil.ignore_patterns("__pycache__", "test_*"))
    (tmp / "specs").mkdir()
    (tmp / "specs/Smoke.tla").write_text(tla)
    (tmp / "specs/Smoke.cfg").write_text(cfg)
    for name, text in (extra or {}).items():
        (tmp / "specs" / name).write_text(text)
    if gate_json is not None:
        (tmp / "specs/tlc-gate.json").write_text(gate_json)
    return tmp


def make_check_specs(repo: Path, env_path: str | None = None):
    env = None
    if env_path:
        import os
        env = {**os.environ, "PATH": env_path + os.pathsep + os.environ["PATH"]}
    return subprocess.run(["make", "check-specs"], cwd=repo, capture_output=True, text=True, env=env)


def record(repo: Path) -> dict:
    return json.loads((repo / "build/tlc-evidence/Smoke.json").read_text())


# The model has `Never`, which cannot fire; the passing baseline does not declare it.
def test_baseline_passes_and_writes_a_record(tmp_path):
    repo = make_repo(tmp_path, GOOD_TLA, CFG, gate(["Inc", "Bump"]))
    r = make_check_specs(repo)
    assert r.returncode == 0, r.stdout + r.stderr
    rec = record(repo)
    assert rec["classification"] == "completed" and rec["exit_code"] == 0
    assert rec["distinct_states"] == 12 and rec["states_left"] == 0
    assert rec["required_actions"]["Inc"] > 0 and rec["gate_passed"] is True
    assert rec["model"]["digest"] and "Smoke.tla" in rec["model"]["files"]
    # ... and a claim backed by that record verifies; a wrong claim does not.
    ok = subprocess.run(["make", "verify-evidence", "RECORD=build/tlc-evidence/Smoke.json", "CLAIM_STATES=12"], cwd=repo, capture_output=True, text=True)
    assert ok.returncode == 0, ok.stderr
    bad = subprocess.run(["make", "verify-evidence", "RECORD=build/tlc-evidence/Smoke.json", "CLAIM_STATES=11"], cwd=repo, capture_output=True, text=True)
    assert bad.returncode != 0 and "CLAIM MISMATCH" in bad.stderr


def test_frame_warning_fails_check_specs(tmp_path):
    clash = GOOD_TLA.replace("x' = x + 1 /\\ UNCHANGED y", "x' = x + 1 /\\ UNCHANGED <<x, y>>", 1)
    repo = make_repo(tmp_path, clash, CFG, gate(["Bump"]))
    r = make_check_specs(repo)
    assert r.returncode != 0
    assert "FRAME WARNING" in r.stderr and "variable x" in r.stderr
    rec = record(repo)
    assert rec["exit_code"] == 0, "TLC itself stays green on the clash -- the gate must catch this"
    assert rec["frame_warnings"] and rec["gate_passed"] is False


@pytest.mark.parametrize("freeze", ["UNCHANGED x", "UNCHANGED <<x, y>>"])
def test_clash_through_a_called_operator_is_caught_by_the_declared_action(tmp_path, freeze):
    # An action whose clash is reached through a called operator (`Effects`, as in
    # Enrollment's Finalize -> FinalizeEffects) is dead, and TLC 2.19 reports NOTHING:
    # exit 0, no warning. A static lint is blind to it too. Only the declared-action
    # gate sees it, which is why the two mechanisms are both required.
    clash = GOOD_TLA.replace(
        "Inc == x < 3 /\\ x' = x + 1 /\\ UNCHANGED y",
        f"Effects == x' = x + 1 /\\ UNCHANGED y\nInc == x < 3 /\\ Effects /\\ {freeze}",
    )
    repo = make_repo(tmp_path, clash, CFG, gate(["Inc", "Bump"]))
    r = make_check_specs(repo)
    assert r.returncode != 0
    assert "UNREACHABLE ACTION" in r.stderr and "Inc" in r.stderr
    rec = record(repo)
    assert rec["exit_code"] == 0 and not rec["frame_warnings"]


def test_unreachable_declared_action_fails(tmp_path):
    repo = make_repo(tmp_path, GOOD_TLA, CFG, gate(["Inc", "Bump", "Never"]))
    r = make_check_specs(repo)
    assert r.returncode != 0
    assert "UNREACHABLE ACTION" in r.stderr and "Never" in r.stderr
    assert record(repo)["exit_code"] == 0  # TLC was green; the gate refused it


def test_misspelled_declared_action_fails(tmp_path):
    repo = make_repo(tmp_path, GOOD_TLA, CFG, gate(["Inc", "Bumpp"]))
    r = make_check_specs(repo)
    assert r.returncode != 0 and "no such action" in r.stderr


def test_undeclared_config_and_missing_declarations_fail(tmp_path):
    repo = make_repo(tmp_path / "a", GOOD_TLA, CFG, None) if (tmp_path / "a").mkdir() is None else None
    r = make_check_specs(repo)
    assert r.returncode != 0 and "MISSING GATE DECLARATIONS" in r.stderr
    (tmp_path / "b").mkdir()
    repo = make_repo(tmp_path / "b", GOOD_TLA, CFG, json.dumps({"schema": "trenza-tlc-gate/v1", "configs": {}}))
    r = make_check_specs(repo)
    assert r.returncode != 0 and "UNDECLARED CONFIG" in r.stderr


def fake_java(tmp: Path, body: str) -> str:
    d = tmp / "fakebin"
    d.mkdir()
    j = d / "java"
    j.write_text("#!/bin/bash\n" + body)
    j.chmod(j.stat().st_mode | stat.S_IEXEC)
    return str(d)


def test_interrupted_run_is_not_a_result(tmp_path):
    # TLC killed by a signal (the host memory guard) after printing partial progress.
    path = fake_java(tmp_path, 'echo "Progress(9) at 2026: 1,984 states generated, 900 distinct states found, 400 states left on queue."\nkill -9 $$\n')
    repo = make_repo(tmp_path, GOOD_TLA, CFG, gate(["Inc"]))
    r = make_check_specs(repo, path)
    assert r.returncode != 0 and "NOT A RESULT" in r.stderr and "interrupted" in r.stderr
    rec = record(repo)
    assert rec["classification"] == "interrupted" and rec["distinct_states"] is None


def test_exit_zero_without_completion_is_not_a_result(tmp_path):
    path = fake_java(tmp_path, 'echo "Progress(9): 1,984 states generated, 900 distinct states found, 400 states left on queue."\nexit 0\n')
    repo = make_repo(tmp_path, GOOD_TLA, CFG, gate(["Inc"]))
    r = make_check_specs(repo, path)
    assert r.returncode != 0 and "incomplete" in r.stderr
    # The record cannot back a published count either.
    v = subprocess.run(["make", "verify-evidence", "RECORD=build/tlc-evidence/Smoke.json"], cwd=repo, capture_output=True, text=True)
    assert v.returncode != 0 and "EVIDENCE REJECTED" in v.stderr


def test_unrelated_failure_is_not_a_result(tmp_path):
    path = fake_java(tmp_path, 'echo "Error: parse failure"\nexit 255\n')
    repo = make_repo(tmp_path, GOOD_TLA, CFG, gate(["Inc"]))
    r = make_check_specs(repo, path)
    assert r.returncode != 0 and record(repo)["classification"] == "error"


def test_tampered_record_without_exit_code_is_rejected(tmp_path):
    repo = make_repo(tmp_path, GOOD_TLA, CFG, gate(["Inc", "Bump"]))
    assert make_check_specs(repo).returncode == 0
    path = repo / "build/tlc-evidence/Smoke.json"
    rec = json.loads(path.read_text())
    del rec["exit_code"]
    path.write_text(json.dumps(rec))
    v = subprocess.run(["make", "verify-evidence", f"RECORD={path}"], cwd=repo, capture_output=True, text=True)
    assert v.returncode != 0 and "NO EXIT CODE" in v.stderr


def test_stale_record_is_rejected_after_the_model_changes(tmp_path):
    repo = make_repo(tmp_path, GOOD_TLA, CFG, gate(["Inc", "Bump"]))
    assert make_check_specs(repo).returncode == 0
    (repo / "specs/Smoke.tla").write_text(GOOD_TLA.replace("x < 3", "x < 4", 1))
    v = subprocess.run(["make", "verify-evidence", "RECORD=build/tlc-evidence/Smoke.json"], cwd=repo, capture_output=True, text=True)
    assert v.returncode != 0 and "STALE EVIDENCE" in v.stderr


# ---- a probe is its own expected outcome ------------------------------------


def probe_cfg() -> str:
    return "SPECIFICATION Spec\nINVARIANT Low\n"


def test_probe_ending_in_its_named_counterexample_passes_as_a_probe(tmp_path):
    repo = make_repo(tmp_path, GOOD_TLA, probe_cfg(), gate(["Inc"], "counterexample", "Low"))
    r = make_check_specs(repo)
    assert r.returncode == 0, r.stdout + r.stderr
    rec = record(repo)
    assert rec["classification"] == "counterexample" and rec["exit_code"] == 12
    assert rec["violated"] == "Low" and rec["trace_length"] == 3


def test_probe_that_unexpectedly_passes_fails(tmp_path):
    repo = make_repo(tmp_path, GOOD_TLA, CFG, gate(["Inc"], "counterexample", "Inv"))
    r = make_check_specs(repo)
    assert r.returncode != 0 and "PROBE DID NOT FAIL" in r.stderr


def test_probe_ending_in_the_wrong_counterexample_fails(tmp_path):
    repo = make_repo(tmp_path, GOOD_TLA, probe_cfg(), gate(["Inc"], "counterexample", "Inv"))
    r = make_check_specs(repo)
    assert r.returncode != 0 and "PROBE FAILED WRONG" in r.stderr


def test_a_counterexample_is_not_a_pass(tmp_path):
    repo = make_repo(tmp_path, GOOD_TLA, probe_cfg(), gate(["Inc"]))
    r = make_check_specs(repo)
    assert r.returncode != 0 and "NOT A RESULT" in r.stderr


# ---- evidence goes stale, and a probe names its violation --------------------


def verify(repo: Path, *extra: str):
    return subprocess.run(["make", "verify-evidence", "RECORD=build/tlc-evidence/Smoke.json", *extra], cwd=repo, capture_output=True, text=True)


def test_commented_extends_dependency_edit_makes_evidence_stale(tmp_path):
    tla = GOOD_TLA.replace("EXTENDS Naturals", "EXTENDS Naturals, Helper  \\* the local helper\n(* more\n   comment *)")
    tla = tla.replace("x < 3", "x < Bound")
    helper = "---- MODULE Helper ----\nBound == 3\n====\n"
    repo = make_repo(tmp_path, tla, CFG, gate(["Inc", "Bump"]), {"Helper.tla": helper})
    r = subprocess.run(["make", "check-spec", "SPEC=Smoke"], cwd=repo, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Helper.tla" in record(repo)["model"]["files"]
    assert verify(repo, "CLAIM_STATES=12").returncode == 0
    (repo / "specs/Helper.tla").write_text(helper.replace("3", "4"))
    v = verify(repo, "CLAIM_STATES=12")
    assert v.returncode != 0 and "STALE EVIDENCE" in v.stderr


def test_probe_must_name_its_violation(tmp_path):
    for decl in ({"outcome": "counterexample", "required_actions": ["Inc"]},
                 {"outcome": "counterexample", "required_actions": ["Inc"], "violated": None},
                 {"outcome": "counterexample", "required_actions": ["Inc"], "violated": ""}):
        d = tmp_path / str(len(list(tmp_path.iterdir())))
        d.mkdir()
        repo = make_repo(d, GOOD_TLA, probe_cfg(), json.dumps({"schema": "trenza-tlc-gate/v1", "configs": {"Smoke": decl}}))
        r = make_check_specs(repo)
        assert r.returncode != 0 and "must name the violated" in r.stderr


def test_verify_rechecks_the_current_declaration(tmp_path):
    repo = make_repo(tmp_path, GOOD_TLA, CFG, gate(["Inc", "Bump"]))
    assert make_check_specs(repo).returncode == 0
    assert verify(repo, "CLAIM_STATES=12").returncode == 0
    gate_path = repo / "specs/tlc-gate.json"
    # A declaration-only edit that requires an action the record never saw fire.
    gate_path.write_text(gate(["Inc", "Bump", "Never"]))
    v = verify(repo)
    assert v.returncode != 0 and "UNREACHABLE ACTION" in v.stderr
    # Removing the declaration.
    gate_path.write_text(json.dumps({"schema": "trenza-tlc-gate/v1", "configs": {}}))
    v = verify(repo)
    assert v.returncode != 0 and "UNDECLARED CONFIG" in v.stderr
    gate_path.unlink()
    assert verify(repo).returncode != 0


def test_verify_rechecks_a_changed_probe_expectation(tmp_path):
    repo = make_repo(tmp_path, GOOD_TLA, probe_cfg(), gate(["Inc"], "counterexample", "Low"))
    assert make_check_specs(repo).returncode == 0
    assert verify(repo).returncode == 0
    (repo / "specs/tlc-gate.json").write_text(gate(["Inc"], "counterexample", "Inv"))
    v = verify(repo)
    assert v.returncode != 0 and "PROBE FAILED WRONG" in v.stderr


def test_string_literals_with_comment_delimiters_do_not_hide_an_instance(tmp_path):
    tla = GOOD_TLA.replace("VARIABLES x, y", 'VARIABLES x, y\nBefore == "(*"\nH == INSTANCE Helper\nAfter == "*)"')
    tla = tla.replace("x < 3", "x < H!Bound")
    helper = "---- MODULE Helper ----\nBound == 3\n====\n"
    repo = make_repo(tmp_path, tla, CFG, gate(["Inc", "Bump"]), {"Helper.tla": helper})
    r = subprocess.run(["make", "check-spec", "SPEC=Smoke"], cwd=repo, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Helper.tla" in record(repo)["model"]["files"]
    (repo / "specs/Helper.tla").write_text(helper.replace("3", "4"))
    v = verify(repo)
    assert v.returncode != 0 and "STALE EVIDENCE" in v.stderr


INIT_FAIL = GOOD_TLA.replace("Low == x < 2", "Low == x < 2\nBad == x > 0")


def test_probe_failing_in_the_initial_state_is_a_named_counterexample(tmp_path):
    cfg = "SPECIFICATION Spec\nINVARIANT Bad\n"
    repo = make_repo(tmp_path, INIT_FAIL, cfg, gate([], "counterexample", "Bad"))
    r = make_check_specs(repo)
    assert r.returncode == 0, r.stdout + r.stderr
    rec = record(repo)
    assert rec["classification"] == "counterexample" and rec["exit_code"] == 12
    assert rec["violated"] == "Bad" and rec["trace_length"] == 1
    # wrong name still rejected
    (repo / "specs/tlc-gate.json").write_text(gate([], "counterexample", "Low"))
    assert make_check_specs(repo).returncode != 0


def test_instance_qualified_action_is_declared_by_its_reported_name(tmp_path):
    helper = "---- MODULE Helper ----\nEXTENDS Naturals\nVARIABLES x, y\nInc == x < 3 /\\ x' = x + 1 /\\ UNCHANGED y\n====\n"
    tla = GOOD_TLA.replace("VARIABLES x, y", "VARIABLES x, y\nLocal == INSTANCE Helper").replace("Next == Inc \\/", "Next == Local!Inc \\/ Inc \\/")
    ok = make_repo(tmp_path / "a", tla, CFG, gate(["Local!Inc", "Bump"]), {"Helper.tla": helper}) if (tmp_path / "a").mkdir() is None else None
    r = subprocess.run(["make", "check-spec", "SPEC=Smoke"], cwd=ok, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert record(ok)["required_actions"]["Local!Inc"] > 0
    (tmp_path / "b").mkdir()
    # a dead unqualified Inc still fails when declared
    dead = tla.replace("Inc == x < 3 /\\ x' = x + 1 /\\ UNCHANGED y", "Inc == x > 10 /\\ x' = x /\\ UNCHANGED y")
    bad = make_repo(tmp_path / "b", dead, CFG, gate(["Local!Inc", "Inc"]), {"Helper.tla": helper})
    r = subprocess.run(["make", "check-spec", "SPEC=Smoke"], cwd=bad, capture_output=True, text=True)
    assert r.returncode != 0 and "UNREACHABLE ACTION" in r.stderr and "declares Inc but it never fired" in r.stderr


def test_deep_config_uses_its_module_and_binds_evidence_to_its_config(tmp_path):
    repo = make_repo(tmp_path, GOOD_TLA, CFG, gate(["Inc", "Bump"]).replace('"Smoke"', '"Smoke.deep"'))
    cfg = repo / "specs/Smoke.deep.cfg"
    (repo / "specs/Smoke.cfg").rename(cfg)
    result = make_check_specs(repo)
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = repo / "build/tlc-evidence/Smoke.deep.json"
    rec = json.loads(evidence.read_text())
    assert set(rec["model"]["files"]) == {"Smoke.tla", "Smoke.deep.cfg"}
    cfg.write_text(cfg.read_text() + "\n")
    result = subprocess.run(["make", "verify-evidence", f"RECORD={evidence}"],
                            cwd=repo, capture_output=True, text=True)
    assert result.returncode != 0 and "STALE EVIDENCE" in result.stderr

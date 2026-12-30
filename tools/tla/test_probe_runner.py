"""Unit tests for probe_runner's pure parts (edit anchors, trap and cfg building)."""

import pytest

from probe_runner import ProbeError, add_traps, apply_edits, probe_cfg


def test_edit_must_match_exactly_once():
    assert apply_edits("a b a", [{"old": "b", "new": "c"}], "X") == "a c a"
    with pytest.raises(ProbeError):
        apply_edits("a b a", [{"old": "a", "new": "c"}], "X")
    with pytest.raises(ProbeError):
        apply_edits("a b a", [{"old": "z", "new": "c"}], "X")


def test_trap_is_added_before_the_closing_rule():
    text, name = add_traps("---- MODULE M ----\nInit == TRUE\n====\n", "T1", "x = 1")
    assert name == "Trap_T1"
    assert "Trap_T1 == ~(x = 1)" in text
    assert text.index("Trap_T1") < text.index("====")


def test_cfg_keeps_only_the_named_property():
    cfg = "SPECIFICATION Spec\nINVARIANT A\nINVARIANT B\nPROPERTY C\n"
    out = probe_cfg(cfg, "invariant", "B")
    assert "INVARIANT A" not in out and "PROPERTY C" not in out
    assert out.count("INVARIANT B") == 1
    assert "PROPERTY D" in probe_cfg(cfg, "liveness", "D")


def test_a_frame_warning_fails_the_probe(tmp_path):
    """A real TLC run: an action clashing with its own UNCHANGED must not be certified."""
    import json
    import shutil
    import subprocess
    import sys
    from pathlib import Path

    repo = Path(__file__).resolve().parents[2]
    jar = repo / "tools/tla/tla2tools.jar"
    assert jar.is_file(), "run `make install-tla`"
    (tmp_path / "tools/tla").mkdir(parents=True)
    shutil.copy(jar, tmp_path / "tools/tla/tla2tools.jar")
    specs = tmp_path / "specs"
    specs.mkdir()
    (specs / "W.tla").write_text(
        "---- MODULE W ----\nEXTENDS Naturals\nVARIABLES x, y\n"
        "Init == x = 0 /\\ y = 0\n"
        "Inc == x < 3 /\\ x' = x + 1 /\\ UNCHANGED <<x, y>>\n"
        "Bump == y < 2 /\\ y' = y + 1 /\\ UNCHANGED x\n"
        "Next == Inc \\/ Bump\nSpec == Init /\\ [][Next]_<<x, y>>\n"
        "Low == y = 0\n====\n"
    )
    (specs / "W.cfg").write_text("SPECIFICATION Spec\nINVARIANT Low\n")
    probes = tmp_path / "p.json"
    probes.write_text(json.dumps({
        "schema": "trenza-tlc-probes/v1", "module": "W",
        "mutations": [{"id": "M1", "config": "W", "desc": "d", "kind": "invariant",
                       "violated": "Low", "edits": [{"old": "x < 3", "new": "x < 2"}]}],
        "reachability": []}))
    proc = subprocess.run(
        [sys.executable, str(repo / "tools/tla/probe_runner.py"), str(probes), "--repo-root", str(tmp_path)],
        capture_output=True, text=True)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    rec = json.loads((tmp_path / "build/tlc-evidence/probes/W/M1.json").read_text())
    assert rec["outcome"] == "frame_warning" and rec["frame_warnings"] and not rec["passed"]


def test_trace_basis_is_observed_unless_one_worker():
    import inspect

    import probe_runner

    src = inspect.getsource(probe_runner.run_probe)
    assert 'workers != 1' in src and '"observed"' in src

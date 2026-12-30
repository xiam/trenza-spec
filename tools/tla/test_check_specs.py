"""Tests for check_specs.py.

TLC itself is not invoked — a fake ``tlc_runner`` is injected so only the
dispatch logic is under test. ``make check-specs`` and
``test_gate_integration.py`` run the real TLC.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from check_specs import discover_cfgs, run
from tlc_gate import TlcRun
import json

GOOD_LOG = """Model checking completed. No error has been found.
The coverage statistics at 2026-01-01 00:00:00
<Init line 1, col 1 to line 1, col 4 of module M>: 1:1
<Act line 5, col 1 to line 5, col 4 of module M>: 3:9
End of statistics.
12 states generated, 10 distinct states found, 0 states left on queue.
The depth of the complete state graph search is 3.
"""


def write(path: Path, content: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    specs = tmp_path / "specs"
    specs.mkdir()
    # Two paired spec/cfg files. Both carry the back-reference convention so
    # the full-suite run() path stays clean.
    write(specs / "Foo.tla", "---- MODULE Foo ----\nREFERENCES:\n  - docs/foo.md\n====\n")
    write(specs / "Foo.cfg", "INIT Init\nNEXT Next\n")
    write(specs / "Bar.tla", "---- MODULE Bar ----\nREFERENCES:\n  - docs/bar.md\n====\n")
    write(specs / "Bar.cfg", "INIT Init\nNEXT Next\n")
    write(tmp_path / "docs/foo.md", "> **Spec:** `specs/Foo.tla` is the model.\n")
    gate = {"schema": "trenza-tlc-gate/v1", "configs": {
        "Foo": {"outcome": "pass", "required_actions": ["Act"]},
        "Bar": {"outcome": "pass", "required_actions": ["Act"]},
    }}
    write(specs / "tlc-gate.json", json.dumps(gate))
    write(tmp_path / "docs/bar.md", "> **Spec:** `specs/Bar.tla` is the model.\n")
    return tmp_path


# ---- discover_cfgs ----


def test_discover_cfgs_all(repo: Path) -> None:
    cfgs = discover_cfgs(repo / "specs", single=None)
    assert [c.name for c in cfgs] == ["Bar.cfg", "Foo.cfg"]


def test_discover_cfgs_single(repo: Path) -> None:
    cfgs = discover_cfgs(repo / "specs", single="Foo")
    assert [c.name for c in cfgs] == ["Foo.cfg"]


def test_discover_cfgs_single_missing_raises(repo: Path) -> None:
    with pytest.raises(FileNotFoundError):
        discover_cfgs(repo / "specs", single="Nope")


# ---- run() with injected tlc_runner ----


def make_runner(returns: dict[str, int]):
    """Fake TLC runner: returns the rc keyed by cfg name. Records calls."""
    calls: list[str] = []

    def runner(jar, specs_dir, cfg, stdout, stderr):
        calls.append(cfg.name)
        rc = returns.get(cfg.name, 0)
        return TlcRun(returncode=rc, output=GOOD_LOG if rc == 0 else "boom\n")

    return runner, calls


def test_run_all_pass_returns_zero(repo: Path) -> None:
    runner, calls = make_runner({})
    out, err = io.StringIO(), io.StringIO()
    rc = run(repo, single=None, stdout=out, stderr=err, install=False, tlc_runner=runner)
    assert rc == 0
    assert calls == ["Bar.cfg", "Foo.cfg"]


def test_run_full_suite_enforces_backrefs(repo: Path) -> None:
    """A missing back-reference fails the full suite even when TLC passes."""
    (repo / "docs/foo.md").write_text("no backref here\n", encoding="utf-8")
    runner, _calls = make_runner({})
    out, err = io.StringIO(), io.StringIO()
    rc = run(repo, single=None, stdout=out, stderr=err, install=False, tlc_runner=runner)
    assert rc == 1
    assert "MISSING BACK-REF" in err.getvalue()


def test_run_single_skips_backrefs(repo: Path) -> None:
    (repo / "docs/foo.md").write_text("no backref here\n", encoding="utf-8")
    runner, calls = make_runner({})
    out, err = io.StringIO(), io.StringIO()
    rc = run(repo, single="Foo", stdout=out, stderr=err, install=False, tlc_runner=runner)
    assert rc == 0
    assert calls == ["Foo.cfg"]


def test_run_propagates_tlc_failure(repo: Path) -> None:
    runner, calls = make_runner({"Foo.cfg": 1})
    out, err = io.StringIO(), io.StringIO()
    rc = run(repo, single="Foo", stdout=out, stderr=err, install=False, tlc_runner=runner)
    assert rc == 1
    assert calls == ["Foo.cfg"]


def test_run_continues_after_one_failure(repo: Path) -> None:
    runner, calls = make_runner({"Bar.cfg": 1})
    out, err = io.StringIO(), io.StringIO()
    rc = run(repo, single=None, stdout=out, stderr=err, install=False, tlc_runner=runner)
    assert rc == 1
    # Both should be attempted even after Bar fails.
    assert calls == ["Bar.cfg", "Foo.cfg"]


def test_run_dispatches_every_cfg_including_orphans(repo: Path) -> None:
    """run() hands every cfg to the runner, orphans included.

    The runner decides the outcome; run_tlc fails on a missing .tla (see
    test_run_tlc_fails_when_tla_missing). This test only pins the dispatch.
    """
    write(repo / "specs/Orphan.cfg")
    runner, calls = make_runner({})
    out, err = io.StringIO(), io.StringIO()
    run(repo, single=None, stdout=out, stderr=err, install=False, tlc_runner=runner)
    assert "Orphan.cfg" in calls


def test_run_tlc_fails_when_tla_missing(tmp_path: Path) -> None:
    """A .cfg whose module is gone is a failure, never a skip.

    Treating it as success is how a spec silently stops being checked while
    `make check` and CI stay green.
    """
    from check_specs import run_tlc

    specs = tmp_path / "specs"
    specs.mkdir()
    cfg = specs / "Orphan.cfg"
    cfg.write_text("INIT Init\nNEXT Next\n", encoding="utf-8")
    out, err = io.StringIO(), io.StringIO()
    rc = run_tlc(tmp_path / "tla.jar", specs, cfg, out, err).returncode
    assert rc == 1
    assert "ORPHAN CONFIG: Orphan.cfg" in err.getvalue()


def test_run_fails_on_tla_without_cfg(repo: Path) -> None:
    """The other orphan direction: a module with no config is never checked.

    Discovery globs *.cfg, so without this the spec is simply absent from the
    run and its silence is indistinguishable from a pass.
    """
    write(repo / "specs/Unchecked.tla")
    runner, calls = make_runner({})
    out, err = io.StringIO(), io.StringIO()
    rc = run(repo, single=None, stdout=out, stderr=err, install=False, tlc_runner=runner)
    assert rc == 1
    assert "ORPHAN SPEC: Unchecked.tla" in err.getvalue()
    assert "Unchecked.cfg" not in calls


def test_run_missing_specs_dir_errors(tmp_path: Path) -> None:
    runner, _calls = make_runner({})
    out, err = io.StringIO(), io.StringIO()
    rc = run(tmp_path, single=None, stdout=out, stderr=err, install=False, tlc_runner=runner)
    assert rc == 1
    assert "No specs/" in err.getvalue()


def test_run_no_cfgs_errors(tmp_path: Path) -> None:
    (tmp_path / "specs").mkdir()
    runner, _calls = make_runner({})
    out, err = io.StringIO(), io.StringIO()
    rc = run(tmp_path, single=None, stdout=out, stderr=err, install=False, tlc_runner=runner)
    assert rc == 1
    assert "No .cfg files" in err.getvalue()

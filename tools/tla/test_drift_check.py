"""Tests for drift_check.py.

Each test sets up a real git repo in ``tmp_path``, commits a baseline, makes
changes for the scenario, commits, and runs ``drift_check.run`` against the
``HEAD~1`` baseline.
"""

from __future__ import annotations

import io
import subprocess
import textwrap
from pathlib import Path

import pytest

from drift_check import default_base_ref, run


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content).lstrip("\n"), encoding="utf-8")


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Initialize a git repo with a baseline spec/prose pair committed."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "test@example.com")
    _git(tmp_path, "config", "user.name", "Test")

    write(
        tmp_path / "specs/Foo.tla",
        """
        ---- MODULE Foo ----
        EXTENDS Naturals

        REFERENCES:
          - shared/foo.md

        VARIABLES x
        ====
        """,
    )
    write(
        tmp_path / "shared/foo.md",
        """
        # Foo

        See specs/Foo.tla for the model.
        """,
    )
    write(
        tmp_path / "specs/Smoke.tla",
        """
        ---- MODULE Smoke ----
        ====
        """,
    )

    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "baseline")
    return tmp_path


def commit_change(repo: Path, msg: str = "change") -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", msg)


def invoke(repo: Path) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    rc = run(repo, "HEAD~1", stdout=out, stderr=err)
    return rc, out.getvalue(), err.getvalue()


# ---- direction 1: prose changed, spec not touched ----


def test_prose_only_change_fails(repo: Path) -> None:
    write(repo / "shared/foo.md", "# Foo\n\nNew prose. specs/Foo.tla.\n")
    commit_change(repo, "prose only")

    rc, _out, err = invoke(repo)
    assert rc == 1
    assert "DRIFT" in err
    assert "shared/foo.md" in err
    assert "specs/Foo.tla" in err


def test_prose_only_with_marker_passes(repo: Path) -> None:
    write(
        repo / "shared/foo.md",
        """
        # Foo

        <!-- prose-internal: phrasing tweak only -->
        New prose. specs/Foo.tla.
        """,
    )
    commit_change(repo, "prose only with marker")

    rc, _out, err = invoke(repo)
    assert rc == 0
    assert "DRIFT" not in err


# ---- direction 2: spec changed, no prose touched ----


def test_spec_only_change_fails(repo: Path) -> None:
    write(
        repo / "specs/Foo.tla",
        """
        ---- MODULE Foo ----
        EXTENDS Naturals

        REFERENCES:
          - shared/foo.md

        VARIABLES x, y
        ====
        """,
    )
    commit_change(repo, "spec only")

    rc, _out, err = invoke(repo)
    assert rc == 1
    assert "DRIFT" in err
    assert "specs/Foo.tla" in err


def test_spec_only_with_marker_passes(repo: Path) -> None:
    write(
        repo / "specs/Foo.tla",
        """
        ---- MODULE Foo ----
        EXTENDS Naturals
        \\* spec-internal: rename of internal helper, no semantic change

        REFERENCES:
          - shared/foo.md

        VARIABLES x
        ====
        """,
    )
    commit_change(repo, "spec only with marker")

    rc, _out, err = invoke(repo)
    assert rc == 0
    assert "DRIFT" not in err


# ---- both sides edited together ----


def test_paired_edit_passes(repo: Path) -> None:
    write(
        repo / "specs/Foo.tla",
        """
        ---- MODULE Foo ----
        EXTENDS Naturals

        REFERENCES:
          - shared/foo.md

        VARIABLES x, y
        ====
        """,
    )
    write(
        repo / "shared/foo.md",
        "# Foo\n\nUpdated prose covering y. specs/Foo.tla.\n",
    )
    commit_change(repo, "paired edit")

    rc, _out, err = invoke(repo)
    assert rc == 0
    assert "DRIFT" not in err


# ---- false-positive guard ----


def test_unrelated_file_change_does_not_trigger_drift(repo: Path) -> None:
    write(repo / "README.md", "# Repo\n")
    commit_change(repo, "unrelated")

    rc, _out, err = invoke(repo)
    assert rc == 0
    assert "DRIFT" not in err


# ---- malformed marker — must NOT silently allow-list ----


def test_malformed_prose_internal_marker_still_fails(repo: Path) -> None:
    """A token like ``proseinternal`` (no hyphen, no colon) must not pass.

    We test by adding a near-miss marker; the script must still flag drift.
    """
    write(
        repo / "shared/foo.md",
        """
        # Foo

        <!-- proseinternal phrasing tweak only -->
        New prose. specs/Foo.tla.
        """,
    )
    commit_change(repo, "near-miss marker")

    rc, _out, err = invoke(repo)
    assert rc == 1
    assert "DRIFT" in err


# ---- Smoke spec is exempt ----


def test_smoke_spec_changes_do_not_trigger_drift(repo: Path) -> None:
    write(
        repo / "specs/Smoke.tla",
        "---- MODULE Smoke ----\nEXTENDS Naturals\n====\n",
    )
    commit_change(repo, "smoke change")

    rc, _out, err = invoke(repo)
    assert rc == 0
    assert "DRIFT" not in err


# ---- unresolvable base ref ----


def test_unresolvable_base_ref_errors(repo: Path) -> None:
    out, err = io.StringIO(), io.StringIO()
    rc = run(repo, "origin/does-not-exist", stdout=out, stderr=err)
    assert rc == 1
    assert "not resolvable" in err.getvalue()


# ---- no-changes path ----


def test_no_changes_passes_quietly(repo: Path) -> None:
    out, err = io.StringIO(), io.StringIO()
    rc = run(repo, "HEAD", stdout=out, stderr=err)
    assert rc == 0
    assert "No changes" in out.getvalue()


# ---- default base ref ----


@pytest.mark.parametrize(
    "env,expected",
    [
        # CI exports the variable as an EMPTY string outside a merge-request
        # pipeline, and `docker run -e VAR` forwards it — the case a
        # `get(name, default)` would miss, leaving `rev-parse ""` to fail.
        ({"CI_MERGE_REQUEST_DIFF_BASE_SHA": ""}, "origin/main"),
        ({}, "origin/main"),
        ({"CI_MERGE_REQUEST_DIFF_BASE_SHA": "abc1234"}, "abc1234"),
    ],
)
def test_default_base_ref(env: dict[str, str], expected: str) -> None:
    assert default_base_ref(env) == expected

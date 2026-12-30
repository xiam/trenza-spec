"""Tests for check_backrefs.py."""

from __future__ import annotations

import io
import textwrap
from pathlib import Path

import pytest

from check_backrefs import check_spec, parse_references, run


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content).lstrip("\n"), encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "specs").mkdir()
    return tmp_path


# ---- parse_references ----


def test_parse_references_simple(tmp_path: Path) -> None:
    spec = tmp_path / "Foo.tla"
    write(
        spec,
        """
        ---- MODULE Foo ----
        EXTENDS Naturals

        REFERENCES:
          - docs/foo.md
          - docs/runbooks/foo.md (rationale)

        VARIABLES x
        ====
        """,
    )
    assert parse_references(spec) == [
        "docs/foo.md",
        "docs/runbooks/foo.md",
    ]


def test_parse_references_no_block(tmp_path: Path) -> None:
    spec = tmp_path / "Foo.tla"
    write(spec, "---- MODULE Foo ----\n====\n")
    assert parse_references(spec) == []


def test_parse_references_block_terminated_by_blank(tmp_path: Path) -> None:
    spec = tmp_path / "Foo.tla"
    write(
        spec,
        """
        REFERENCES:
          - docs/foo.md

          - docs/bar.md
        """,
    )
    assert parse_references(spec) == ["docs/foo.md"]


def test_parse_references_strips_trailing_paren(tmp_path: Path) -> None:
    spec = tmp_path / "Foo.tla"
    write(
        spec,
        """
        REFERENCES:
          - docs/foo.md (the rationale lives here)
        """,
    )
    assert parse_references(spec) == ["docs/foo.md"]


# ---- check_spec ----


def test_check_spec_passes_when_backref_present(repo: Path) -> None:
    spec = repo / "specs/Foo.tla"
    write(spec, "REFERENCES:\n  - docs/foo.md\n")
    write(
        repo / "docs/foo.md",
        "> **Spec:** `specs/Foo.tla` formalises the model.\n",
    )
    assert check_spec(spec, repo) == []


def test_check_spec_accepts_indented_blockquote(repo: Path) -> None:
    spec = repo / "specs/Foo.tla"
    write(spec, "REFERENCES:\n  - docs/foo.md\n")
    write(repo / "docs/foo.md", "  > **Spec:** `specs/Foo.tla` is the model.\n")
    assert check_spec(spec, repo) == []


def test_check_spec_rejects_plain_mention(repo: Path) -> None:
    """A bare path mention is not the blockquote back-reference."""
    spec = repo / "specs/Foo.tla"
    write(spec, "REFERENCES:\n  - docs/foo.md\n")
    write(repo / "docs/foo.md", "See specs/Foo.tla for the model.\n")
    errors = check_spec(spec, repo)
    assert len(errors) == 1
    assert "MISSING BACK-REF" in errors[0]


def test_check_spec_fails_when_backref_missing(repo: Path) -> None:
    spec = repo / "specs/Foo.tla"
    write(spec, "REFERENCES:\n  - docs/foo.md\n")
    write(repo / "docs/foo.md", "Nothing here points at the spec.\n")
    errors = check_spec(spec, repo)
    assert len(errors) == 1
    assert "MISSING BACK-REF" in errors[0]
    assert "docs/foo.md" in errors[0]
    assert "specs/Foo.tla" in errors[0]


def test_check_spec_fails_when_prose_file_missing(repo: Path) -> None:
    spec = repo / "specs/Foo.tla"
    write(spec, "REFERENCES:\n  - docs/missing.md\n")
    errors = check_spec(spec, repo)
    assert len(errors) == 1
    assert "MISSING FILE" in errors[0]
    assert "docs/missing.md" in errors[0]


def test_check_spec_requires_references_block(repo: Path) -> None:
    spec = repo / "specs/Foo.tla"
    write(spec, "---- MODULE Foo ----\n====\n")
    errors = check_spec(spec, repo)
    assert len(errors) == 1
    assert "MISSING REFERENCES BLOCK" in errors[0]


def test_check_spec_skips_smoke(repo: Path) -> None:
    spec = repo / "specs/Smoke.tla"
    write(spec, "---- MODULE Smoke ----\n====\n")
    assert check_spec(spec, repo) == []


# ---- run() ----


def test_run_clean_repo_exits_zero(repo: Path) -> None:
    write(repo / "specs/Foo.tla", "REFERENCES:\n  - docs/foo.md\n")
    write(repo / "docs/foo.md", "> **Spec:** `specs/Foo.tla` is the model.\n")
    out, err = io.StringIO(), io.StringIO()
    rc = run(repo, strict=False, stdout=out, stderr=err)
    assert rc == 0
    assert "All spec back-references present" in out.getvalue()


def test_run_advisory_exits_zero_with_summary(repo: Path) -> None:
    write(repo / "specs/Foo.tla", "REFERENCES:\n  - docs/foo.md\n")
    write(repo / "docs/foo.md", "no backref here\n")
    out, err = io.StringIO(), io.StringIO()
    rc = run(repo, strict=False, stdout=out, stderr=err)
    assert rc == 0
    assert "1 spec/prose pairing problem(s)" in err.getvalue()
    assert "Advisory mode" in err.getvalue()


def test_run_strict_exits_one(repo: Path) -> None:
    write(repo / "specs/Foo.tla", "REFERENCES:\n  - docs/foo.md\n")
    write(repo / "docs/foo.md", "no backref here\n")
    out, err = io.StringIO(), io.StringIO()
    rc = run(repo, strict=True, stdout=out, stderr=err)
    assert rc == 1
    assert "strict mode" in err.getvalue().lower()


def test_run_missing_specs_dir_errors(tmp_path: Path) -> None:
    out, err = io.StringIO(), io.StringIO()
    rc = run(tmp_path, strict=False, stdout=out, stderr=err)
    assert rc == 1
    assert "No specs/" in err.getvalue()

"""Unit tests for the public-text check (tools/check_public_text.py).

They lock in what the check must reject: a private name in any public file, a
link to an internal file, and a repository that holds internal files but lost
the private-name list. They also lock in what it must not do: skip a public
document through the internal path list, or accept more than a temporary
exclusion states. The names used here are invented.
"""

from __future__ import annotations

import io
import re
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_public_text as C  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]

LIST = r"""
[[deny]]
pattern = '(?:[a-z0-9-]+\.)*corp\.example'
reason = "private host"

[[deny]]
pattern = '\bwidgetworks\b'
reason = "in-house project"

[[temporary]]
ticket = "#1"
paths = ["data/**/*.json"]

[[temporary]]
ticket = "#2"
paths = ["docs/examples.md"]
allow = 'example\.widgetworks:step'
"""


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    write(tmp_path, C.NAMES, LIST)
    write(tmp_path, "README.md", "# Public\n")
    return tmp_path


def write(root: Path, path: str, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def test_clean_repository_passes(repo, capsys):
    assert C.run(repo) == 0
    assert "OK (1 public files, 1 internal files)" in capsys.readouterr().out


@pytest.mark.parametrize("path", ["README.md", "docs/a.md", "specs/M.tla", "tools/x.py", "Makefile", "NOTICE"])
def test_private_name_fails_with_file_and_line(repo, capsys, path):
    write(repo, path, "one\ntwo https://git.corp.example/x\n")
    assert C.run(repo) == 1
    assert f"{path}:2: private name 'git.corp.example' (private host)" in capsys.readouterr().err


def test_names_match_without_regard_to_case(repo, capsys):
    write(repo, "README.md", "WidgetWorks\n")
    assert C.run(repo) == 1
    assert "README.md:1:" in capsys.readouterr().err


@pytest.mark.parametrize("path", ["AGENTS.md", ".gitlab-ci.yml", ".ai_review/deep/p.md", "docs/internal/x.md"])
def test_internal_files_are_not_checked(repo, path):
    write(repo, path, "corp.example\n")
    assert C.run(repo) == 0


@pytest.mark.parametrize("path", [
    "docs/internal.md", "docs/internals/x.md", "docs/AGENTS.md", "tools/tla/image",
    "x/docs/internal/y.md", "docs/designs/README.md", "README.md"])
def test_internal_paths_match_exactly(path):
    assert not C.is_internal(path)


def test_internal_path_list_is_exact():
    # A new entry hides a file from the check. Change this set on purpose only.
    assert set(C.INTERNAL_PATHS) == {
        ".gitattributes", ".ai_review/**", ".gitlab-ci.yml", "AGENTS.md", "CLAUDE.md", "docs/internal/**"}


def export_difference(root: Path) -> tuple[set[str], set[str]]:
    """Public files that a real ``git archive`` leaves out, and internal files in it.

    The archive decides, not the attributes of single files: Git also applies
    ``export-ignore`` to a directory, and then leaves out everything below it.
    """
    git = ["git", "-C", str(root)]
    archive = subprocess.run(
        [*git, "archive", "--format=tar", "--worktree-attributes", "HEAD"], check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        exported = {m.name for m in tar.getmembers() if not m.isdir()}
    tracked = set(subprocess.run(
        [*git, "ls-tree", "-r", "-z", "--name-only", "HEAD"],
        check=True, capture_output=True, text=True).stdout.split("\0")) - {""}
    public = {p for p in tracked if not C.is_internal(p)}
    return public - exported, exported - public


def tracked_internal_files(root: Path) -> set[str]:
    """The internal files that Git tracks. Empty in a public copy, with or without Git.

    These files decide if the export is checked, never the export rules: a lost
    rules file must fail the check, not skip it.
    """
    listed = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, text=True)
    return {p for p in listed.stdout.split("\0") if p and C.is_internal(p)} if listed.returncode == 0 else set()


def check_export(root: Path) -> None:
    if not tracked_internal_files(root):
        pytest.skip("public copy: no internal files")
    assert (root / ".gitattributes").is_file(), "internal files are tracked, but the export rules are missing"
    assert export_difference(root) == (set(), set())


def test_the_export_leaves_out_exactly_the_internal_files():
    check_export(REPO_ROOT)


RULES = "/.gitattributes export-ignore\n/AGENTS.md export-ignore\n"


def commit_all(root: Path) -> None:
    git = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@host.example"]
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "x"], check=True)


@pytest.mark.parametrize("committed", [True, False])
def test_missing_export_rules_fail_the_export_check(tmp_path, committed):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    write(tmp_path, "README.md", "text\n")
    write(tmp_path, "AGENTS.md", "text\n")
    write(tmp_path, ".gitattributes", RULES)
    commit_all(tmp_path)
    check_export(tmp_path)
    (tmp_path / ".gitattributes").unlink()
    if committed:
        commit_all(tmp_path)
    with pytest.raises(AssertionError, match="export rules are missing"):
        check_export(tmp_path)


@pytest.mark.parametrize("with_git", [True, False])
def test_a_public_copy_skips_the_export_check(tmp_path, with_git):
    write(tmp_path, "README.md", "text\n")
    if with_git:
        subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
        commit_all(tmp_path)
        write(tmp_path, "AGENTS.md", "a reader's own untracked file\n")
    with pytest.raises(pytest.skip.Exception):
        check_export(tmp_path)


@pytest.mark.parametrize("rules, missing, leaked", [
    ("/.gitattributes export-ignore\n/AGENTS.md export-ignore\n", set(), set()),
    ("/.gitattributes export-ignore\n/AGENTS.md export-ignore\n/docs export-ignore\n", {"docs/a.md", "docs/b/c.md"}, set()),
    ("/.gitattributes export-ignore\n/AGENTS.md export-ignore\n/docs/b export-ignore\n", {"docs/b/c.md"}, set()),
    ("/.gitattributes export-ignore\n", set(), {"AGENTS.md"}),
])
def test_the_export_comparison_finds_each_difference(tmp_path, rules, missing, leaked):
    git = ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@host.example"]
    subprocess.run([*git, "init", "-q"], check=True)
    for path in ("README.md", "AGENTS.md", "docs/a.md", "docs/b/c.md"):
        write(tmp_path, path, "text\n")
    write(tmp_path, ".gitattributes", rules)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "x"], check=True)
    assert export_difference(tmp_path) == (missing, leaked)


@pytest.mark.parametrize("target", ["internal/x.md", "../AGENTS.md", "../AGENTS.md#checks", "internal/", "internal"])
def test_link_to_an_internal_file_fails(repo, capsys, target):
    write(repo, "docs/a.md", f"See [x]({target}).\n")
    assert C.run(repo) == 1
    assert "docs/a.md:1: link to the internal file" in capsys.readouterr().err


def test_reference_style_link_to_an_internal_file_fails(repo):
    write(repo, "docs/a.md", "See [x][y].\n\n[y]: ../AGENTS.md\n")
    assert C.run(repo) == 1


@pytest.mark.parametrize(("text", "line"), [
    ("[x]( internal/x.md )", 1),
    ("[x](\ninternal/x.md\n)", 2),
    ("[x](\n  internal/x.md 'title')", 2),
    ("> [x](\n> internal/x.md)", 2),
    ("[two\nlines](internal/x.md)", 2),
    ("[x](internal/x.md \"title\")", 1),
    ("[x](<internal/x.md>)", 1),
    ("[x](< internal/x.md >)", 1),
    ("[x](<internal/my file.md>)", 1),
    ("[x](internal/x(1).md)", 1),
    ("![x](internal/x.png)", 1),
    ("[![x](a.png)](internal/x.md)", 1),
    ("[x](/docs/internal/x.md)", 1),
    ("[x](%69nternal/x.md)", 1),
    ("[x](internal&#47;x.md)", 1),
    ("[x](internal/x\\.md)", 1),
    ("[x](internal/x.md?plain=1#L3)", 1),
    ("[x](./b/../internal/x.md)", 1),
    ("[y]:\n  internal/x.md", 2),
    ("[y]: <internal/x.md>", 1),
    ("> [y]: internal/x.md", 1),
    ("- [y]: internal/x.md", 1),
    ("<a href=\"internal/x.md\">x</a>", 1),
    ("<a\nhref = 'internal/x.md'>x</a>", 2),
    ("<img src=internal/x.png>", 1),
])
def test_every_form_of_a_link_to_an_internal_file_fails(repo, capsys, text, line):
    write(repo, "docs/a.md", f"{text}\n")
    assert C.run(repo) == 1
    assert f"docs/a.md:{line}: link to the internal file 'docs/internal/" in capsys.readouterr().err


def test_a_name_of_two_words_is_found_across_a_line_break(repo, capsys):
    write(repo, C.NAMES, LIST + "\n[[deny]]\npattern = '\\bacme[\\s>#*_-]*desk\\b'\nreason = 'in-house'\n")
    write(repo, "docs/a.md", "one\n> the Acme\n> Desk\n")
    assert C.run(repo) == 1
    assert "docs/a.md:2: private name 'Acme > Desk'" in capsys.readouterr().err


def test_an_accepted_pattern_keeps_the_line_numbers(repo, capsys):
    write(repo, "docs/examples.md", "example.widgetworks:step\n\nwidgetworks\n")
    assert C.run(repo) == 1
    assert "docs/examples.md:3:" in capsys.readouterr().err


@pytest.mark.parametrize("text", [
    "[a](#here) [b](b.md) [c](https://host.example/AGENTS.md)",
    "[a](//host.example/docs/internal/x.md)", "[a](mailto:x@host.example)", "[a]()", "[a](<>)",
    "[a](internals/x.md) [b](notes/internal/x.md)", "The path `docs/internal/x.md` is not a link.",
])
def test_other_links_pass(repo, text):
    write(repo, "docs/a.md", f"{text}\n")
    assert C.run(repo) == 0


def test_temporary_file_exclusion_covers_only_its_paths(repo, capsys):
    write(repo, "data/deep/x.json", "widgetworks\n")
    write(repo, "data/y.json", "widgetworks\n")
    assert C.run(repo) == 0
    assert "temporary exclusion #1: 2 files excluded" in capsys.readouterr().out
    write(repo, "data/README.md", "widgetworks\n")
    assert C.run(repo) == 1


def test_temporary_pattern_accepts_only_its_text(repo, capsys):
    write(repo, "docs/examples.md", "example.widgetworks:step\n")
    assert C.run(repo) == 0
    write(repo, "docs/examples.md", "example.widgetworks:step by widgetworks\n")
    assert C.run(repo) == 1
    assert "docs/examples.md:1:" in capsys.readouterr().err
    write(repo, "docs/examples.md", "ok\n")
    write(repo, "docs/other.md", "example.widgetworks:step\n")
    assert C.run(repo) == 1


def test_missing_list_fails_while_internal_files_exist(repo, capsys):
    (repo / C.NAMES).unlink()
    write(repo, "AGENTS.md", "notes\n")
    assert C.run(repo) == 1
    assert "is missing" in capsys.readouterr().err


def test_public_copy_without_a_list_passes(repo, capsys):
    (repo / C.NAMES).unlink()
    assert C.run(repo) == 0
    assert "nothing to check" in capsys.readouterr().out


def test_public_archive_without_git_passes(tmp_path, capsys):
    write(tmp_path, "docs/a.md", "text\n")
    assert C.run(tmp_path) == 0
    assert "nothing to check" in capsys.readouterr().out


def test_archive_without_git_that_holds_an_internal_file_fails(tmp_path, capsys):
    write(tmp_path, "docs/internal/x.md", "text\n")
    assert C.run(tmp_path) == 1
    assert "is missing" in capsys.readouterr().err


@pytest.mark.parametrize("text", ["", "deny = []", "[[deny]]\npattern = '('\nreason = 'x'", "[[deny]]\npattern = 'x'", "not toml"])
def test_malformed_list_fails(repo, text):
    write(repo, C.NAMES, text)
    assert C.run(repo) == 1


def test_this_repository_passes():
    assert C.run(REPO_ROOT) == 0


@pytest.mark.skipif(not (REPO_ROOT / C.NAMES).is_file(), reason="public copy: no private-name list")
def test_the_list_rejects_a_shared_template_project_in_prose():
    # This file is public text, so the test reads the name from an internal file.
    names = C.load_names(REPO_ROOT / C.NAMES)
    pipeline = (REPO_ROOT / ".gitlab-ci.yml").read_text(encoding="utf-8")
    name = re.search(r"project: '[^']*/([^/']+)'", pipeline).group(1)
    for text in (f"the pinned `{name}` templates", f"the {name} project", f"the {name.upper()} templates"):
        assert [f.line for f in C.check_text("docs/a.md", text, names)] == [1], text
    assert C.check_text("docs/a.md", "a CI/CD pipeline; CI, CD and other jobs", names) == []


@pytest.mark.skipif(not (REPO_ROOT / C.NAMES).is_file(), reason="public copy: no private-name list")
def test_temporary_exclusions_never_exclude_a_document():
    names = C.load_names(REPO_ROOT / C.NAMES)
    public = [p for p in C.repository_files(REPO_ROOT) if not C.is_internal(p)]
    for entry in names.temporary:
        assert entry.ticket.startswith("#")
        if entry.allow is None:
            covered = [p for p in public if any(C.path_matches(p, q) for q in entry.paths)]
            assert covered and all(p.endswith((".json", ".py")) for p in covered)


@pytest.mark.skipif(not (REPO_ROOT / C.NAMES).exists(), reason="the public copy has no name list")
@pytest.mark.parametrize("text", [
    "The reason is in {record}.", "See the {kind}s.", "[why](docs/{directory}/README.md)"])
def test_the_repository_list_rejects_an_internal_record(repo, text):
    # This file is public text, so the test reads the names from an internal path:
    # a record file is "<directory>/<kind>-<number>-<title>.md".
    path = sorted((REPO_ROOT / C.NAMES).parent.glob("*/*-[0-9]*-*.md"))[0]
    kind, number = path.stem.split("-")[:2]
    private = text.format(record=f"{kind}-{number}", kind=kind, directory=path.parent.name)
    write(repo, C.NAMES, (REPO_ROOT / C.NAMES).read_text(encoding="utf-8"))
    write(repo, "README.md", "# Title\n")
    assert C.run(repo) == 0
    write(repo, "README.md", private + "\n")
    assert C.run(repo) == 1

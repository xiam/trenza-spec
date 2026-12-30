#!/usr/bin/env python3
"""Reject private names and links to internal files in public text.

The specification is published without the files listed in ``INTERNAL_PATHS``.
Every other tracked file is public text. This check fails, with ``file:line``,
when public text

- contains a private host or an in-house name, or
- links (Markdown) to an internal file, which a public reader cannot open.

The file ``NAMES`` lists the names. That file is internal, because a published
list would publish the names. A public copy of the
repository therefore has no list. There the check has nothing to compare with,
says so, and passes. A repository that still holds any internal file must have
the list: if it is missing, the check fails.

The list can hold temporary exclusions. Each one has a reference, and the check
prints how many files each one covers.

Usage:
    tools/check_public_text.py [--repo-root DIR]
"""

from __future__ import annotations

import argparse
import html
import posixpath
import re
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

REPO_ROOT = Path(__file__).resolve().parents[1]
NAMES = "docs/internal/private-names.toml"

# The internal paths: files that the public copy does not contain. Keep this
# list short and exact. A document that a public reader needs never belongs here.
# A trailing "/**" covers a directory; any other entry is one file.
# The export rules of the repository exclude the same files from the public
# snapshot. A test compares the two lists.
INTERNAL_PATHS = (
    ".gitattributes",
    ".ai_review/**",
    ".gitlab-ci.yml",
    "AGENTS.md",
    "CLAUDE.md",
    "docs/internal/**",
)

# The forms in which Markdown writes a link destination. Whitespace, which can
# hold a line break and the ">" of a quotation, can precede a destination. A
# destination in angle brackets can hold spaces.
_GAP = r"[\s>]*"
_DESTINATION = r"(?:<([^<>\n]*)>|([^\s<>]+))"
LINK_RES = (
    re.compile(r"\]\(" + _GAP + r"(?:<([^<>\n]*)>|([^\s<>()]*(?:\([^\s()]*\)[^\s<>()]*)*))"),  # [text](destination)
    re.compile(r"^[ \t>*+-]*\[[^\]]+\]:" + _GAP + _DESTINATION, re.MULTILINE),  # [label]: destination
    re.compile(r"\b(?:href|src)\s*=\s*(?:[\"']\s*([^\"'<>]*)|([^\s\"'<>]+))", re.IGNORECASE),  # HTML
)


class ConfigError(Exception):
    """The private-name list is missing or malformed."""


@dataclass(frozen=True)
class Temporary:
    ticket: str
    paths: tuple[str, ...]
    allow: re.Pattern[str] | None  # None excludes the files completely


@dataclass(frozen=True)
class Names:
    deny: tuple[tuple[re.Pattern[str], str], ...]
    temporary: tuple[Temporary, ...]


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    message: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.message}"


def path_matches(path: str, pattern: str) -> bool:
    """Match one path. ``**`` crosses directories, ``*`` does not."""
    regex = re.escape(pattern)
    regex = regex.replace(r"\*\*/", "(?:.*/)?").replace(r"\*\*", ".*").replace(r"\*", "[^/]*")
    return re.fullmatch(regex, path) is not None


def is_internal(path: str) -> bool:
    return any(path_matches(path, pattern) for pattern in INTERNAL_PATHS)


def load_names(path: Path) -> Names:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        deny = tuple((re.compile(entry["pattern"], re.IGNORECASE), entry["reason"])
                     for entry in data["deny"])
        temporary = tuple(
            Temporary(entry["ticket"], tuple(entry["paths"]),
                      re.compile(entry["allow"], re.IGNORECASE) if "allow" in entry else None)
            for entry in data.get("temporary", []))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, re.error, KeyError, TypeError) as exc:
        raise ConfigError(f"{path}: {type(exc).__name__}: {exc}") from exc
    if not deny:
        raise ConfigError(f"{path}: the deny list is empty")
    return Names(deny, temporary)


def repository_files(repo_root: Path) -> list[str]:
    """Tracked files, and new files that git does not ignore.

    An archive that was downloaded without Git has no ``.git``. There, all files.
    """
    if not (repo_root / ".git").exists():
        return sorted(p.relative_to(repo_root).as_posix() for p in repo_root.rglob("*") if p.is_file())
    out = subprocess.run(
        ["git", "-C", str(repo_root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        check=True, capture_output=True).stdout.decode("utf-8")
    return sorted({p for p in out.split("\0") if p and (repo_root / p).is_file()})


def line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def link_targets(text: str) -> list[tuple[int, str]]:
    """Each link destination of a Markdown text, with its offset."""
    found = []
    for regex in LINK_RES:
        for match in regex.finditer(text):
            group = 1 if match.group(1) is not None else 2
            found.append((match.start(group), match.group(group).strip()))
    return found


def resolve_link(path: str, target: str) -> str | None:
    """The repository path of a relative link, or None for any other link."""
    target = re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", html.unescape(target))
    if re.match(r"[a-z][a-z0-9+.-]*:|//", target, re.IGNORECASE):
        return None
    target = unquote(re.split(r"[?#]", target)[0])
    if not target:
        return None
    # A leading "/" starts at the root of the repository.
    base = "" if target.startswith("/") else posixpath.dirname(path)
    return posixpath.normpath(posixpath.join(base, target.lstrip("/")))


def check_text(path: str, text: str, names: Names) -> list[Finding]:
    """The findings of one public file."""
    for entry in names.temporary:
        if any(path_matches(path, pattern) for pattern in entry.paths):
            if entry.allow is None:
                return []
            # Blank the accepted text, but keep every offset and line break.
            text = entry.allow.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)
    findings = []
    for pattern, reason in names.deny:
        for match in pattern.finditer(text):
            shown = " ".join(match.group(0).split())
            findings.append(Finding(path, line_of(text, match.start()), f"private name {shown!r} ({reason})"))
    if path.endswith(".md"):
        for offset, target in link_targets(text):
            resolved = resolve_link(path, target)
            if resolved is not None and (is_internal(resolved) or is_internal(resolved + "/")):
                findings.append(Finding(path, line_of(text, offset), f"link to the internal file {resolved!r}"))
    return sorted(findings, key=lambda f: f.line)


def run(repo_root: Path) -> int:
    files = repository_files(repo_root)
    names_path = repo_root / NAMES
    if not names_path.is_file():
        internal = [p for p in files if is_internal(p)]
        if internal:
            print(f"check_public_text: {NAMES} is missing, but the repository holds "
                  f"the internal file {internal[0]}", file=sys.stderr)
            return 1
        print("check_public_text: no private-name list (public copy); nothing to check")
        return 0
    try:
        names = load_names(names_path)
    except ConfigError as exc:
        print(f"check_public_text: {exc}", file=sys.stderr)
        return 1
    public = [p for p in files if not is_internal(p)]
    findings = []
    for path in public:
        text = (repo_root / path).read_text(encoding="utf-8", errors="replace")
        findings.extend(check_text(path, text, names))
    for finding in findings:
        print(finding, file=sys.stderr)
    for entry in names.temporary:
        count = sum(any(path_matches(p, pattern) for pattern in entry.paths) for p in public)
        kind = "excluded" if entry.allow is None else "checked with one allowed pattern"
        print(f"check_public_text: temporary exclusion {entry.ticket}: {count} files {kind}")
    if findings:
        print(f"check_public_text: {len(findings)} findings", file=sys.stderr)
        return 1
    print(f"check_public_text: OK ({len(public)} public files, {len(files) - len(public)} internal files)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    return run(parser.parse_args(argv).repo_root)


if __name__ == "__main__":
    raise SystemExit(main())

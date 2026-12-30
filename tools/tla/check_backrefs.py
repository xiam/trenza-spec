#!/usr/bin/env python3
"""Back-reference linter for TLA+ specs.

Enforces the spec/prose pairing convention in both directions.

1. Every module under ``specs/*.tla`` carries a ``REFERENCES:`` block in its
   header comment, listing the prose files it formalises::

       ---- MODULE DataContract ----
       (*
       What this module models.

       REFERENCES:
         - docs/data-contract.md
         - docs/runbooks/intake.md (operational detail)
       *)

   The block must start at the beginning of a line (TLA+ comments do not
   indent it) and ends at the first blank or unindented line.

2. Every prose file named in such a block carries the matching blockquote
   back-reference, so a reader of the prose finds the model::

       > **Spec:** `specs/DataContract.tla` formalises the seed contract.

3. Every blockquote back-reference in the prose points at a spec that exists
   AND that names that prose file in its own ``REFERENCES:`` block. Without
   this, a renamed or deleted module leaves the prose pointing at nothing, and
   a prose file can claim a pairing the spec has never heard of. Back-references
   inside fenced code blocks are examples, not claims, and are skipped.

Usage:
    tools/tla/check_backrefs.py [--strict]

Without ``--strict`` problems are reported but the script exits 0 (advisory
mode, for fast local iteration). ``make check-backrefs``, ``make check-specs``
and CI always pass ``--strict``, so the convention is enforced where it counts.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# Modules exempt from the pairing convention. ``Smoke`` is the toolchain
# smoke-test module: it proves TLC runs at all and formalises no prose.
# ``DeliveryResponderLiveness`` models nothing of its own — it extends
# ``DeliveryResponder`` so the termination obligations can run under their own
# bounded configuration, and shares that module's prose partner.
SKIP = {
    "Smoke",
    "DeliveryResponderLiveness",
    "EnrollmentRecordChannel",
    "IngressTwoPurges",
    "EnrollmentRecordLiveness",
    "EnrollmentRemoteDivergent",
    "EnrollmentRemoteLiveness",
}


def backref_pattern(spec_rel: str) -> re.Pattern[str]:
    """Blockquote back-reference matcher for ``specs/<Module>.tla``.

    Matches a line such as::

        > **Spec:** `specs/DataContract.tla` formalises the seed contract.

    Leading whitespace and extra blockquote markers are tolerated; the
    ``**Spec:**`` label followed by the backticked spec path is required.
    """
    return re.compile(
        r"^[ \t]*>[ \t>]*\*\*Spec:\*\*[ \t]*`" + re.escape(spec_rel) + r"`",
        re.MULTILINE,
    )


def parse_references(tla_path: Path) -> list[str]:
    """Extract prose paths from a spec's ``REFERENCES:`` block.

    The block starts at a line beginning with ``REFERENCES:`` and continues
    while the lines are indented bullet entries (``  - path``). Trailing
    parenthetical notes and whitespace are stripped.
    """
    refs: list[str] = []
    in_block = False
    for raw in tla_path.read_text(encoding="utf-8").splitlines():
        if raw.startswith("REFERENCES:"):
            in_block = True
            continue
        if not in_block:
            continue
        stripped = raw.strip()
        if not stripped:
            break
        if not raw[0].isspace():
            break
        if not stripped.startswith("- "):
            continue
        entry = stripped[2:]
        # Drop trailing parenthetical note: "path (reason)" -> "path".
        paren = entry.find("(")
        if paren != -1:
            entry = entry[:paren]
        entry = entry.strip()
        if entry:
            refs.append(entry)
    return refs


# A back-reference to any spec, for the prose-side sweep. Mirrors
# backref_pattern() but captures the spec path instead of matching a known one.
ANY_BACKREF_RE = re.compile(
    r"^[ \t]*>[ \t>]*\*\*Spec:\*\*[ \t]*`(specs/[^`]+\.tla)`"
)
FENCE_RE = re.compile(r"^[ \t]*(```|~~~)")

# Directories whose markdown is not project prose.
PROSE_SKIP_DIRS = {".git", "tools", "node_modules"}


def prose_files(repo_root: Path):
    """Every markdown file that counts as project prose."""
    for path in sorted(repo_root.rglob("*.md")):
        rel = path.relative_to(repo_root)
        if rel.parts and rel.parts[0] in PROSE_SKIP_DIRS:
            continue
        yield path


def find_prose_backrefs(prose_path: Path) -> list[tuple[int, str]]:
    """Back-references in one prose file, as ``(line number, spec path)``.

    Fenced code blocks are skipped: a back-reference shown inside a fence is
    documentation of the convention, not an instance of it.
    """
    found: list[tuple[int, str]] = []
    fenced = False
    text = prose_path.read_text(encoding="utf-8")
    for lineno, line in enumerate(text.splitlines(), start=1):
        if FENCE_RE.match(line):
            fenced = not fenced
            continue
        if fenced:
            continue
        match = ANY_BACKREF_RE.match(line)
        if match:
            found.append((lineno, match.group(1)))
    return found


def check_prose(repo_root: Path, spec_refs: dict[str, list[str]]) -> list[str]:
    """Return errors for back-references the specs do not corroborate."""
    errors: list[str] = []
    for prose in prose_files(repo_root):
        rel = prose.relative_to(repo_root).as_posix()
        for lineno, spec_rel in find_prose_backrefs(prose):
            name = Path(spec_rel).stem
            if name in SKIP:
                continue
            if not (repo_root / spec_rel).is_file():
                errors.append(
                    f"DANGLING BACK-REF: {rel}:{lineno} points at {spec_rel}, "
                    "which does not exist"
                )
            elif rel not in spec_refs.get(name, []):
                errors.append(
                    f"ORPHAN BACK-REF: {rel}:{lineno} claims to pair with "
                    f"{spec_rel}, but that spec's REFERENCES block does not "
                    f"list {rel}"
                )
    return errors


def check_spec(tla_path: Path, repo_root: Path) -> list[str]:
    """Return the list of error messages for one spec (empty list = clean)."""
    name = tla_path.stem
    if name in SKIP:
        return []
    spec_rel = f"specs/{name}.tla"
    refs = parse_references(tla_path)
    if not refs:
        return [
            f"MISSING REFERENCES BLOCK: {spec_rel} has no `REFERENCES:` block — "
            "list the prose file(s) this module formalises"
        ]
    pattern = backref_pattern(spec_rel)
    errors: list[str] = []
    for ref in refs:
        prose = repo_root / ref
        if not prose.is_file():
            errors.append(f"MISSING FILE: {ref} (referenced by {spec_rel})")
            continue
        if not pattern.search(prose.read_text(encoding="utf-8")):
            errors.append(
                f"MISSING BACK-REF: {ref} should contain the blockquote line: "
                f"> **Spec:** `{spec_rel}`"
            )
    return errors


def run(repo_root: Path, strict: bool, stdout, stderr) -> int:
    specs_dir = repo_root / "specs"
    if not specs_dir.is_dir():
        print(f"No specs/ directory found at {specs_dir}", file=stderr)
        return 1

    missing = 0
    specs = sorted(specs_dir.glob("*.tla"))
    for tla in specs:
        for err in check_spec(tla, repo_root):
            print(err, file=stderr)
            missing += 1

    spec_refs = {tla.stem: parse_references(tla) for tla in specs}
    for err in check_prose(repo_root, spec_refs):
        print(err, file=stderr)
        missing += 1

    if missing == 0:
        print("All spec back-references present.", file=stdout)
        return 0

    print("", file=stderr)
    print(f"{missing} spec/prose pairing problem(s).", file=stderr)
    if strict:
        print("Exiting non-zero (strict mode).", file=stderr)
        return 1
    print("Advisory mode: exiting 0. Add --strict to enforce.", file=stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--strict",
        action="store_true",
        help="exit non-zero on any missing back-reference",
    )
    args = parser.parse_args(argv)
    return run(REPO_ROOT, args.strict, sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())

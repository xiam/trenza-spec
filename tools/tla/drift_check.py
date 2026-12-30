#!/usr/bin/env python3
"""Spec / prose drift sentinel.

For every spec under ``specs/*.tla``, parse its ``REFERENCES`` block and
enforce the spec/prose consolidation rule bidirectionally:

- if any referenced prose file changed without the spec being touched, FAIL
- if the spec changed without any referenced prose being touched, FAIL

Escapes for partner-neutral edits:

- ``spec-internal: <reason>`` line added to the spec diff -> spec-only OK
- ``prose-internal: <reason>`` line added to the prose diff -> prose-only OK

Both markers are matched on added diff lines.

Usage:
    tools/tla/drift_check.py [base-ref]

``base-ref`` defaults to ``$CI_MERGE_REQUEST_DIFF_BASE_SHA`` (CI) or
``origin/main``.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

from check_backrefs import parse_references

REPO_ROOT = Path(__file__).resolve().parents[2]
SKIP = {
    "Smoke",
    "DeliveryResponderLiveness",
    "EnrollmentRecordChannel",
    "IngressTwoPurges",
    "EnrollmentRecordLiveness",
    "EnrollmentRemoteDivergent",
    "EnrollmentRemoteLiveness",
}
DEFAULT_BASE_REF = "origin/main"


def default_base_ref(env: Mapping[str, str] | None = None) -> str:
    """The base ref to diff against when none is given on the command line.

    Uses ``or``, not ``dict.get(name, default)``: CI exports
    ``CI_MERGE_REQUEST_DIFF_BASE_SHA`` as an EMPTY string outside a merge-request
    pipeline, and ``docker run -e VAR`` forwards that empty value into the
    container. A ``get()`` default would only cover the unset case, leaving
    ``git rev-parse --verify ""`` to fail.
    """
    environ = os.environ if env is None else env
    return environ.get("CI_MERGE_REQUEST_DIFF_BASE_SHA") or DEFAULT_BASE_REF


def _git(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "core.quotePath=false", "-C", str(repo_root), *args],
        check=False,
        capture_output=True,
        text=True,
    )


def base_ref_resolves(repo_root: Path, base_ref: str) -> bool:
    return _git(repo_root, "rev-parse", "--verify", base_ref).returncode == 0


def changed_files(repo_root: Path, base_ref: str) -> list[str]:
    proc = _git(repo_root, "diff", "--name-only", f"{base_ref}...HEAD")
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "git diff failed")
    return [line for line in proc.stdout.splitlines() if line]


def diff_has_marker(
    repo_root: Path, base_ref: str, path: str, marker: str
) -> bool:
    """True if the diff for ``path`` has an added line containing ``marker``.

    The same match as ``grep -E "^\\+[^+].*${pattern}"`` — added
    lines (single ``+``, not the ``+++`` header) that contain the marker.
    Substring match: callers pass literal markers like ``prose-internal:``.
    """
    proc = _git(repo_root, "diff", f"{base_ref}...HEAD", "--", path)
    if proc.returncode != 0:
        return False
    for line in proc.stdout.splitlines():
        if not line.startswith("+"):
            continue
        if line.startswith("+++"):
            continue
        if marker in line:
            return True
    return False


def check_spec(
    repo_root: Path,
    base_ref: str,
    tla: Path,
    changed: set[str],
    stderr,
) -> bool:
    """Return True if drift is detected for this spec."""
    name = tla.stem
    if name in SKIP:
        return False
    refs = parse_references(tla)
    if not refs:
        return False

    spec_path = f"specs/{name}.tla"
    spec_changed = spec_path in changed

    drifted: list[str] = []
    for ref in refs:
        if ref in changed:
            if diff_has_marker(repo_root, base_ref, ref, "prose-internal:"):
                continue
            drifted.append(ref)

    failed = False

    # Direction 1: prose changed without prose-internal marker, spec untouched.
    if drifted and not spec_changed:
        print(
            f"DRIFT: prose referenced by {spec_path} changed without the spec "
            "being touched:",
            file=stderr,
        )
        for ref in drifted:
            print(f"  - {ref}", file=stderr)
        print(
            f"  Update {spec_path} (touch suffices if TLC still passes — add a",
            file=stderr,
        )
        print(
            "  '-- why:' note documenting the semantic no-op), or add a",
            file=stderr,
        )
        print(
            "  'prose-internal: <reason>' marker to the prose if the spec is "
            "unrelated.",
            file=stderr,
        )
        failed = True

    # Direction 2: spec changed, no referenced prose touched.
    if spec_changed and not drifted:
        if not diff_has_marker(repo_root, base_ref, spec_path, "spec-internal:"):
            print(
                f"DRIFT: {spec_path} changed without any referenced prose "
                "being touched:",
                file=stderr,
            )
            for ref in refs:
                print(f"  - {ref}", file=stderr)
            print(
                "  Touch the relevant prose file (add a '<!-- why: -->' note "
                "if the",
                file=stderr,
            )
            print(
                "  change is prose-neutral), or add a 'spec-internal: <reason>' "
                "line",
                file=stderr,
            )
            print("  to the spec diff to declare the edit partner-neutral.", file=stderr)
            failed = True

    return failed


def run(repo_root: Path, base_ref: str, stdout, stderr) -> int:
    if not base_ref_resolves(repo_root, base_ref):
        print(
            f"Error: base ref '{base_ref}' is not resolvable. "
            "Run 'git fetch' first.",
            file=stderr,
        )
        return 1

    changed = changed_files(repo_root, base_ref)
    if not changed:
        print(f"No changes relative to {base_ref}.", file=stdout)
        return 0
    changed_set = set(changed)

    specs_dir = repo_root / "specs"
    failed = False
    for tla in sorted(specs_dir.glob("*.tla")):
        if check_spec(repo_root, base_ref, tla, changed_set, stderr):
            failed = True

    if failed:
        print("", file=stderr)
        print(
            "Spec/prose consolidation rule: any edit to one side of a "
            "REFERENCES",
            file=stderr,
        )
        print(
            "pair must come with a paired edit, or an explicit marker "
            "declaring",
            file=stderr,
        )
        print(
            "the edit partner-neutral. See specs/README.md, "
            "section 'Spec ↔ prose pairing'.",
            file=stderr,
        )
        return 1

    print("No spec drift detected.", file=stdout)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "base_ref",
        nargs="?",
        default=default_base_ref(),
        help="git ref to diff against (default: origin/main)",
    )
    args = parser.parse_args(argv)
    return run(REPO_ROOT, args.base_ref, sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Run TLC over the specs in ``specs/`` that have a matching ``.cfg``, and gate it.

Default: every spec. With the ``SPEC=<Module>`` env var: only that one (module
basename, without extension).

A TLC exit code of 0 is not enough. Each run is captured and gated
by ``tlc_gate``: a frame warning fails, every action a configuration declares in
``specs/tlc-gate.json`` must have fired, and only a run that completed (or, for a
declared probe, ended in its named counterexample) counts. Every run writes a
machine-readable record under ``build/tlc-evidence/``.

Usage:
    tools/tla/check_specs.py
    SPEC=DataContract tools/tla/check_specs.py
    tools/tla/check_specs.py --verify-record build/tlc-evidence/X.json \
        [--claim-distinct-states N] [--claim-trace-length N]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

# Run either as `python3 tools/tla/check_specs.py` or from another cwd; the
# sibling module import must resolve in both cases.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_backrefs import run as run_backrefs  # noqa: E402
from tlc_gate import (  # noqa: E402
    EVIDENCE_DIR,
    GATE_FILE,
    TlcRun,
    build_record,
    config_path,
    load_declarations,
    verify_record,
    write_record,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def discover_cfgs(specs_dir: Path, single: str | None) -> list[Path]:
    if single:
        cfg = config_path(specs_dir, single)
        if not cfg.is_file():
            raise FileNotFoundError(
                f"No config at {cfg} — SPEC must match a file basename in specs/"
            )
        return [cfg]
    return sorted(specs_dir.glob("*.cfg"))


def run_tlc(jar: Path, specs_dir: Path, cfg: Path, stdout, stderr) -> TlcRun:
    """Invoke TLC for one (.cfg, .tla) pair and capture its output for the gate.

    TLC's output is echoed live to ``stdout`` while it is also kept, so the gate
    can read the warnings, the completion line and the per-action coverage.
    ``-coverage 1`` makes TLC report how often each action fired; ``-workers
    auto`` keeps the runs fast, except declared probes, which run ``-workers 1``.
    """
    name = cfg.stem
    tla = specs_dir / f"{name.removesuffix('.deep')}.tla"
    if not tla.is_file():
        # Not a skip. A .cfg whose module vanished means a spec stopped being
        # checked; treating that as success is how formal coverage disappears
        # while the suite stays green.
        print(f"ORPHAN CONFIG: {name}.cfg has no matching {name}.tla", file=stderr)
        return TlcRun(returncode=1)
    print(f"==> TLC {name}", file=stdout)
    command = [
        "java",
        "-XX:+UseParallelGC",
        "-cp",
        str(jar),
        "tlc2.TLC",
        "-config",
        cfg.name,
        "-workers",
        "auto",
        "-coverage",
        "1",
        "-cleanup",
        tla.name,
    ]
    # The published trace length of a safety probe must be the SHORTEST
    # counterexample, which only a single worker guarantees. One worker does not make
    # a liveness lasso minimal (specs/README.md). Everything else runs wide.
    decl = load_declarations(specs_dir)[0].get(name) or {}
    if decl.get("outcome") == "counterexample":
        command[command.index("auto")] = "1"
    started = time.monotonic()
    chunks: list[str] = []
    with subprocess.Popen(
        command,
        cwd=specs_dir,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    ) as proc:
        assert proc.stdout is not None
        for line in proc.stdout:
            chunks.append(line)
            stdout.write(line)
        rc = proc.wait()
    stdout.flush()
    shown = [c if c != str(jar) else "tools/tla/tla2tools.jar" for c in command]
    return TlcRun(
        returncode=rc,
        output="".join(chunks),
        command=tuple(shown),
        duration_seconds=round(time.monotonic() - started, 2),
    )


def install_tla(repo_root: Path) -> None:
    """Obtain the shared image’s TLC jar for the project evidence pass."""
    subprocess.run(
        ["make", "install-tla"], cwd=repo_root,
        check=True,
    )


def run(
    repo_root: Path,
    single: str | None,
    stdout,
    stderr,
    *,
    install: bool = True,
    tlc_runner=None,
    evidence_dir: Path | None = None,
) -> int:
    """Orchestrate spec verification.

    ``tlc_runner`` is injected by tests; defaults to ``run_tlc``.
    """
    runner = tlc_runner or run_tlc
    specs_dir = repo_root / "specs"
    jar = repo_root / "tools/tla/tla2tools.jar"

    if install:
        install_tla(repo_root)

    if not specs_dir.is_dir():
        print(f"No specs/ directory found at {specs_dir}", file=stderr)
        return 1

    try:
        cfgs = discover_cfgs(specs_dir, single)
    except FileNotFoundError as exc:
        print(str(exc), file=stderr)
        return 1

    if not cfgs:
        print(f"No .cfg files under {specs_dir}", file=stderr)
        return 1

    fail = 0
    evidence_dir = evidence_dir or repo_root / EVIDENCE_DIR

    decls, decl_errors = load_declarations(specs_dir)
    for err in decl_errors:
        print(err, file=stderr)
        fail = 1
    if single is None and decls:
        # A declaration for a configuration that no longer exists would let a
        # removed model keep "passing" on paper.
        for name in sorted(set(decls) - {c.stem for c in cfgs}):
            print(f"STALE DECLARATION: {GATE_FILE} declares {name} but specs/{name}.cfg does not exist", file=stderr)
            fail = 1

    # The other orphan direction: a module with no config is never model-checked
    # at all, because discovery globs *.cfg. Silence there is indistinguishable
    # from a passing spec. Only meaningful for a full-suite run.
    if single is None:
        for tla in sorted(specs_dir.glob("*.tla")):
            if not config_path(specs_dir, tla.stem).is_file():
                print(
                    f"ORPHAN SPEC: {tla.stem}.tla has no matching "
                    f"{tla.stem}.cfg, so it is never model-checked",
                    file=stderr,
                )
                fail = 1

    for cfg in cfgs:
        result = runner(jar, specs_dir, cfg, stdout, stderr)
        record = build_record(cfg.stem, specs_dir, result, decls.get(cfg.stem))
        write_record(evidence_dir, record)
        print(
            f"==> gate {cfg.stem}: {record['classification']} (exit {record['exit_code']}), "
            f"{record['distinct_states']} distinct states",
            file=stdout,
        )
        for failure in record["gate_failures"]:
            print(f"GATE FAILURE [{cfg.stem}] {failure}", file=stderr)
        if not record["gate_passed"]:
            fail = 1
        # TLC's own verdict also stands: a non-zero exit that the gate expected
        # (a declared probe's counterexample) is the only exception.
        elif result.returncode != 0 and record["classification"] != "counterexample":
            fail = 1

    # When running the full suite, also enforce the spec/prose back-references.
    # Skipped for SPEC=<one> so single-spec iteration stays fast and local.
    if single is None:
        print("==> check-backrefs --strict", file=stdout)
        if run_backrefs(repo_root, strict=True, stdout=stdout, stderr=stderr) != 0:
            fail = 1

    return fail


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-install",
        action="store_true",
        help="skip jar installation (assume the jar is already present)",
    )
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT, help="repository to check (default: this one)")
    parser.add_argument("--verify-record", type=Path, help="verify a published TLC run record instead of running TLC")
    parser.add_argument("--claim-distinct-states", type=int, help="with --verify-record: the distinct-state count being claimed")
    parser.add_argument("--claim-trace-length", type=int, help="with --verify-record: the trace length being claimed")
    args = parser.parse_args(argv)
    if args.verify_record:
        failures = verify_record(
            args.verify_record,
            args.repo_root / "specs",
            claim_distinct_states=args.claim_distinct_states,
            claim_trace_length=args.claim_trace_length,
        )
        for f in failures:
            print(f"EVIDENCE REJECTED: {f}", file=sys.stderr)
        if not failures:
            print(f"evidence accepted: {args.verify_record}")
        return 1 if failures else 0
    single = os.environ.get("SPEC") or None
    return run(
        args.repo_root,
        single,
        sys.stdout,
        sys.stderr,
        install=not args.no_install,
    )


if __name__ == "__main__":
    sys.exit(main())

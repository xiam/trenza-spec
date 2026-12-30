#!/usr/bin/env python3
"""Run a model's mutation and reachability probes and record each as its own TLC run.

A mutation table row is one guard removed (or inverted) in a SCRATCH COPY of the
module; a reachability row is the scenario's negation added as a trap invariant.
Both must end in a TLC violation naming the expected property. The default is the
repository convention: ``-workers 1``, so a SAFETY or reachability trace (a BFS
witness) is the shortest one. A LIVENESS counterexample is a lasso that TLC finds
in its temporal check; ``-workers 1`` does not make it a minimum, so its length is
recorded as ``trace_basis: "observed"`` and must not be published as shortest.
Any run with ``--workers`` other than 1 is ``observed`` too.

A probe whose run emits a frame warning (an unsatisfiable action TLC drops
silently) fails, as in the main gate. A probe that completes without a violation is a SURVIVING mutation (the guard is
not load-bearing) or an UNREACHABLE scenario; both fail. A probe that ends in a
different violation than the one it names fails too. Every run writes a record
under ``build/tlc-evidence/probes/<Module>/<id>.json`` (schema
``trenza-tlc-probe/v1``): the real model's digest, the probe's own digest, the
command, the actual constants, TLC's exit code and classification, the violated
property and the trace length.

Probe file (``tools/tla/probes/<Module>.json``)::

    {"schema": "trenza-tlc-probes/v1", "module": "EnrollmentRecord",
     "mutations":    [{"id", "config", "desc", "kind": "invariant|property",
                       "violated", "edits": [{"old", "new"}]}],
     "reachability": [{"id", "config", "scenario", "predicate", "fixtures"}]}

Usage:
    tools/tla/probe_runner.py tools/tla/probes/EnrollmentRecord.json [--only M01,R02]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from tlc_gate import (  # noqa: E402
    TlcRun,
    classify,
    config_path,
    model_digest,
    parse_constants,
    parse_output,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
PROBE_SCHEMA = "trenza-tlc-probes/v1"
RECORD_SCHEMA = "trenza-tlc-probe/v1"
OUT_DIR = Path("build") / "tlc-evidence" / "probes"
PROPERTY_LINE = re.compile(r"^\s*(INVARIANTS?|PROPERTY|PROPERTIES)\b.*$", re.M)


class ProbeError(Exception):
    """A probe definition that cannot be applied (a stale edit anchor, a bad name)."""


def apply_edits(text: str, edits: list[dict], probe_id: str) -> str:
    for n, edit in enumerate(edits, 1):
        old, new = edit["old"], edit["new"]
        count = text.count(old)
        if count != 1:
            raise ProbeError(
                f"{probe_id}: edit {n} anchor matches {count} times (must be exactly 1): {old[:70]!r}"
            )
        text = text.replace(old, new)
    return text


def add_traps(text: str, probe_id: str, predicate: str) -> tuple[str, str]:
    """Append ``Trap_<id> == ~(<predicate>)`` before the module's closing rule."""
    name = f"Trap_{probe_id}"
    close = re.search(r"^={4,}\s*$", text, re.M)
    if not close:
        raise ProbeError(f"{probe_id}: module has no closing ==== line")
    trap = f"\n\\* trap: the scenario's negation\n{name} == ~({predicate})\n\n"
    return text[: close.start()] + trap + text[close.start():], name


def probe_cfg(cfg_text: str, kind: str, name: str) -> str:
    base = PROPERTY_LINE.sub("", cfg_text).rstrip() + "\n"
    keyword = "PROPERTY" if kind in ("property", "liveness") else "INVARIANT"
    return base + f"\n{keyword} {name}\n"


def run_tlc(jar: Path, workdir: Path, config: str, workers: int) -> TlcRun:
    command = [
        "java", "-XX:+UseParallelGC", "-cp", str(jar), "tlc2.TLC",
        "-config", f"{config}.cfg", "-workers", str(workers), "-cleanup", f"{config}.tla",
    ]
    started = time.monotonic()
    proc = subprocess.run(
        command, cwd=workdir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, errors="replace", check=False,
    )
    shown = ["tools/tla/tla2tools.jar" if c == str(jar) else c for c in command]
    return TlcRun(
        returncode=proc.returncode, output=proc.stdout, command=tuple(shown),
        duration_seconds=round(time.monotonic() - started, 2),
    )


def run_probe(spec: dict, kind: str, probe: dict, specs_dir: Path, jar: Path, workers: int) -> dict:
    module = spec["module"]
    pid, config = probe["id"], probe["config"]
    cfg_path = config_path(specs_dir, config)
    if not cfg_path.is_file():
        raise ProbeError(f"{pid}: no configuration {config}.cfg")
    with tempfile.TemporaryDirectory(prefix=f"probe-{pid}-") as tmp:
        work = Path(tmp)
        for tla in specs_dir.glob("*.tla"):
            shutil.copy(tla, work / tla.name)
        module_path = work / f"{module}.tla"
        text = module_path.read_text(encoding="utf-8")
        if kind == "mutation":
            text = apply_edits(text, probe["edits"], pid)
            expected, prop_kind, prop_name = probe["violated"], probe.get("kind", "invariant"), probe["violated"]
            expected_violation = "temporal" if prop_kind == "liveness" else expected
        else:
            text, trap = add_traps(text, pid, probe["predicate"])
            expected = expected_violation = trap
            prop_kind, prop_name = "invariant", trap
        module_path.write_text(text, encoding="utf-8")
        cfg_text = cfg_path.read_text(encoding="utf-8")
        (work / f"{config}.cfg").write_text(probe_cfg(cfg_text, prop_kind, prop_name), encoding="utf-8")
        constants = parse_constants(cfg_text)
        run = run_tlc(jar, work, config, workers)
    parsed = parse_output(run.output)
    cls = classify(run.returncode, parsed)
    if parsed["frame_warnings"]:
        outcome = "frame_warning"
    elif cls == "counterexample" and parsed["violated"] == expected_violation:
        outcome = "reached" if kind == "reachability" else "killed"
    elif cls in ("completed", "incomplete"):
        outcome = "unreachable" if kind == "reachability" else "survived"
    else:
        outcome = "wrong" if cls == "counterexample" else cls
    record = {
        "schema": RECORD_SCHEMA,
        "module": module,
        "probe": pid,
        "kind": kind,
        "config": config,
        "description": probe.get("desc") or probe.get("scenario"),
        "model": model_digest(specs_dir, config),
        "probe_digest": hashlib.sha256(json.dumps(probe, sort_keys=True).encode()).hexdigest(),
        "constants": constants,
        "command": list(run.command),
        "tlc_version": parsed["tlc_version"],
        "workers": workers,
        "expected_violation": expected_violation,
        "exit_code": run.returncode,
        "classification": cls,
        "violated": parsed["violated"],
        "trace_length": parsed["trace_length"],
        "trace_basis": "observed" if (workers != 1 or (kind == "mutation" and probe.get("kind") == "liveness")) else "shortest",
        "frame_warnings": parsed["frame_warnings"],
        "states_generated": parsed["states_generated"],
        "distinct_states": parsed["distinct_states"],
        "duration_seconds": run.duration_seconds,
        "outcome": outcome,
        "passed": outcome in ("killed", "reached"),
    }
    return record


def render_table(records: list[dict]) -> str:
    rows = ["| Probe | Config | Outcome | Violated | Trace length | Basis | Exit |", "|---|---|---|---|---|---|---|"]
    for r in records:
        rows.append(
            f"| {r['probe']} | {r['config']} | {r['outcome']} | {r['violated']} | "
            f"{r['trace_length']} | {r['trace_basis']} | {r['exit_code']} |"
        )
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("probes", type=Path, help="probe definition file")
    ap.add_argument("--only", default="", help="comma-separated probe ids")
    ap.add_argument("--workers", type=int, default=1, help="TLC workers (1 = shortest traces)")
    ap.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    args = ap.parse_args(argv)

    spec = json.loads(args.probes.read_text(encoding="utf-8"))
    if spec.get("schema") != PROBE_SCHEMA:
        print(f"BAD PROBE FILE: schema must be {PROBE_SCHEMA}", file=sys.stderr)
        return 2
    only = {x for x in args.only.split(",") if x}
    specs_dir = args.repo_root / "specs"
    jar = args.repo_root / "tools" / "tla" / "tla2tools.jar"
    if not jar.is_file():
        print("MISSING tools/tla/tla2tools.jar (run `make install-tla`)", file=sys.stderr)
        return 2
    out = args.repo_root / OUT_DIR / spec["module"]
    out.mkdir(parents=True, exist_ok=True)

    ids = [p["id"] for k in ("mutations", "reachability") for p in spec.get(k, [])]
    if len(ids) != len(set(ids)):
        print("BAD PROBE FILE: duplicate probe ids", file=sys.stderr)
        return 2
    unknown = only - set(ids)
    if unknown:
        print(f"UNKNOWN PROBES: {sorted(unknown)}", file=sys.stderr)
        return 2

    records: list[dict] = []
    for kind, key in (("mutation", "mutations"), ("reachability", "reachability")):
        for probe in spec.get(key, []):
            if only and probe["id"] not in only:
                continue
            try:
                rec = run_probe(spec, kind, probe, specs_dir, jar, args.workers)
            except ProbeError as exc:
                print(f"BAD PROBE: {exc}", file=sys.stderr)
                return 2
            (out / f"{probe['id']}.json").write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
            records.append(rec)
            flag = "ok " if rec["passed"] else "FAIL"
            print(
                f"{flag} {probe['id']:<5} {rec['outcome']:<11} {str(rec['violated']):<44} "
                f"trace={rec['trace_length']} exit={rec['exit_code']} {rec['duration_seconds']}s",
                flush=True,
            )
    table = render_table(records)
    (out / "SUMMARY.md").write_text(table + "\n", encoding="utf-8")
    failed = [r["probe"] for r in records if not r["passed"]]
    if failed:
        print(f"PROBES FAILED: {', '.join(failed)}", file=sys.stderr)
        return 1
    print(f"{len(records)} probes passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

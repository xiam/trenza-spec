#!/usr/bin/env python3
"""TLC evidence gate: parse a TLC run, record it, and decide whether it counts.

A green TLC exit code is evidence only when the run *finished* and *exercised
the behaviour claimed*. Three ways a run goes green or reports a number without
having done so:

1. **Frame warnings.** An action that assigns a variable and freezes it in the
   same ``UNCHANGED`` is unsatisfiable. TLC reports it as a *warning*, treats the
   action as never enabled, and exits 0 -- the model checked is smaller than the
   model written. TLC is the authority on this; the gate only refuses to let its
   report be ignored (it does not reimplement TLC's frame semantics).
2. **Unreachable declared actions.** Each configuration declares the actions that
   carry its load in ``specs/tlc-gate.json``; the run fails if any of them never
   fired (TLC ``-coverage`` counts). "The model was checked" is asserted by the
   model, not assumed. A per-configuration list lets a liveness abstraction omit
   an action it deliberately excludes.
3. **Incomplete runs.** A state count or trace length is a result only when the
   run completed (exit 0 + TLC's completion line + an empty queue). A count taken
   at a wall-clock cap is a rate, not a size.

Every run writes a machine-readable record (schema ``trenza-tlc-run/v1``, see
``specs/README.md`` (the TLC evidence gate)); ``verify_record`` is the check a published
verification claim must pass.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

RECORD_SCHEMA = "trenza-tlc-run/v1"
GATE_SCHEMA = "trenza-tlc-gate/v1"
GATE_FILE = "tlc-gate.json"
EVIDENCE_DIR = Path("build") / "tlc-evidence"

# TLC exit codes for a violation: 12 for an invariant or an assertion, 13 for an
# action property (TLC names it) and for a liveness property (TLC does not).
VIOLATION_EXIT_CODES = (12, 13)

FRAME_WARNING_RE = re.compile(
    r"Warning:\s+The variable\s+(\w+)\s+was changed while it is specified as UNCHANGED at\s*"
    r"line\s+(\d+),\s*col\s+\d+\s+to\s+line\s+\d+,\s*col\s+\d+\s+of module\s+(\w+)",
    re.I,
)
COMPLETED_RE = re.compile(r"^Model checking completed\. No error has been found\.", re.M)
STATS_RE = re.compile(
    r"^(\d+) states generated, (\d+) distinct states found, (\d+) states left on queue\.", re.M
)
DEPTH_RE = re.compile(r"^The depth of the complete state graph search is (\d+)\.", re.M)
VERSION_RE = re.compile(r"^(TLC2 Version [^\n]+)", re.M)
ACTION_RE = re.compile(
    r"^<([\w!]+) line \d+, col \d+ to line \d+, col \d+ of module \w+(?: \([^)]*\))?>: (\d+):(\d+)\s*$", re.M
)
VIOLATION_RES = (
    re.compile(r"^Error: Invariant (\w+) is violated(?: by the initial state)?[.:]", re.M),
    re.compile(r"^Error: Action property (\w+) is violated(?: by the initial state)?[.:]", re.M),
)
TEMPORAL_RE = re.compile(r"^Error: Temporal properties were violated\.", re.M)
STATE_RE = re.compile(r"^State \d+:", re.M)
COVERAGE_MARK = "The coverage statistics at"


@dataclass
class TlcRun:
    """What the runner hands the gate: the process outcome and its full output."""

    returncode: int
    output: str = ""
    command: tuple[str, ...] = ()
    duration_seconds: float | None = None


# ---- parsing -----------------------------------------------------------------


def parse_output(text: str) -> dict:
    """Facts extracted from a TLC log. Absent facts are None, never guessed."""
    frame = sorted(
        {(m.group(3), int(m.group(2)), m.group(1)) for m in FRAME_WARNING_RE.finditer(text)}
    )
    stats = None
    for m in STATS_RE.finditer(text):
        stats = m  # the last block is the final one
    depth = None
    for m in DEPTH_RE.finditer(text):
        depth = int(m.group(1))

    # Coverage is printed periodically and at the end; only the last block counts.
    tail = text[text.rfind(COVERAGE_MARK):] if COVERAGE_MARK in text else ""
    actions: dict[str, dict[str, int]] = {}
    for m in ACTION_RE.finditer(tail):
        slot = actions.setdefault(m.group(1), {"distinct": 0, "generated": 0})
        slot["distinct"] += int(m.group(2))
        slot["generated"] += int(m.group(3))

    violated = None
    for rx in VIOLATION_RES:
        m = rx.search(text)
        if m:
            violated = m.group(1)
    if violated is None and TEMPORAL_RE.search(text):
        violated = "temporal"

    version = VERSION_RE.search(text)
    return {
        "tlc_version": version.group(1) if version else None,
        "completed_line": bool(COMPLETED_RE.search(text)),
        "states_generated": int(stats.group(1)) if stats else None,
        "distinct_states": int(stats.group(2)) if stats else None,
        "states_left": int(stats.group(3)) if stats else None,
        "depth": depth,
        "violated": violated,
        "trace_length": (len(STATE_RE.findall(text)) or (1 if "is violated by the initial state" in text else 0)) if violated else None,
        "frame_warnings": [{"module": m, "line": ln, "variable": v} for m, ln, v in frame],
        "action_counts": actions,
    }


def classify(returncode: int, parsed: dict) -> str:
    """completed | counterexample | error | interrupted | incomplete.

    ``completed`` needs exit 0, TLC's own completion line and an empty queue --
    any one missing is not a result. ``counterexample`` is a run that ended in a
    reported violation with a violation exit code.
    """
    if returncode < 0:
        return "interrupted"  # killed by a signal (the host memory guard, a timeout)
    if returncode == 0:
        if parsed["completed_line"] and parsed["states_left"] == 0:
            return "completed"
        return "incomplete"
    if returncode in VIOLATION_EXIT_CODES and parsed["violated"] is not None:
        return "counterexample"
    return "error"


# ---- model identity ----------------------------------------------------------

def config_path(specs_dir: Path, name: str) -> Path:
    """An exact config wins. A module name can also select its deep-only config."""
    normal = specs_dir / f"{name}.cfg"
    deep = specs_dir / f"{name}.deep.cfg"
    return deep if not normal.is_file() and deep.is_file() else normal


def model_files(specs_dir: Path, module: str) -> list[Path]:
    """The .cfg, the .tla and every local module it can reach, transitively.

    Reachability is deliberately over-inclusive rather than a parse of EXTENDS /
    INSTANCE syntax (commented, multi-line, ``LOCAL`` and ``Name == INSTANCE M``
    forms all exist, and string literals can contain comment delimiters, so
    comments are not stripped either): any identifier in the file that names
    another ``specs/*.tla`` module counts as a dependency. A false dependency
    only makes evidence go stale early; a missed one would accept a changed model.
    """
    local = {p.stem for p in specs_dir.glob("*.tla")}
    seen: dict[str, Path] = {}
    queue = [module.removesuffix(".deep")]
    while queue:
        name = queue.pop()
        path = specs_dir / f"{name}.tla"
        if name in seen or not path.is_file():
            continue
        seen[name] = path
        text = path.read_text(encoding="utf-8", errors="replace")
        queue.extend(sorted((set(re.findall(r"\w+", text)) & local) - set(seen)))
    cfg = config_path(specs_dir, module)
    files = [cfg] if cfg.is_file() else []
    return files + [seen[k] for k in sorted(seen)]


def model_digest(specs_dir: Path, module: str) -> dict:
    files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in model_files(specs_dir, module)}
    blob = "\n".join(f"{n} {h}" for n, h in sorted(files.items()))
    return {"files": files, "digest": hashlib.sha256(blob.encode()).hexdigest()}


CONST_RE = re.compile(r"^\s*(?:CONSTANTS?\s+)?([A-Za-z_]\w*)\s*(?:=|<-)\s*(.+?)\s*$")
SECTION_KEYWORDS = {"SPECIFICATION", "INIT", "NEXT", "INVARIANT", "INVARIANTS", "PROPERTY",
                    "PROPERTIES", "CONSTRAINT", "CONSTRAINTS", "SYMMETRY", "VIEW", "CHECK_DEADLOCK"}


def parse_constants(cfg_text: str) -> dict[str, str]:
    """The ``Name = value`` bindings of a .cfg, as written (the actual bounds)."""
    out: dict[str, str] = {}
    in_consts = False
    for raw in cfg_text.splitlines():
        line = re.sub(r"\\\*.*$", "", raw).strip()
        if not line:
            continue
        head = line.split()[0]
        if head in ("CONSTANT", "CONSTANTS"):
            in_consts = True
        elif head in SECTION_KEYWORDS:
            in_consts = False
        else:
            if not in_consts:
                continue
        m = CONST_RE.match(line)
        if m and m.group(1) not in SECTION_KEYWORDS:
            out[m.group(1)] = m.group(2)
    return out


# ---- declarations ------------------------------------------------------------


def load_declarations(specs_dir: Path) -> tuple[dict, list[str]]:
    path = specs_dir / GATE_FILE
    if not path.is_file():
        return {}, [f"MISSING GATE DECLARATIONS: {path.name} -- no configuration declares its required actions"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {}, [f"BAD GATE DECLARATIONS: {path.name}: {exc}"]
    if data.get("schema") != GATE_SCHEMA or not isinstance(data.get("configs"), dict):
        return {}, [f"BAD GATE DECLARATIONS: {path.name} must be {{\"schema\": \"{GATE_SCHEMA}\", \"configs\": {{...}}}}"]
    return data["configs"], []


def evaluate(config: str, decl: dict | None, record: dict) -> list[str]:
    """Reasons this run does not count. Empty means it passed the gate."""
    fails: list[str] = []
    for w in record["frame_warnings"]:
        fails.append(
            f"FRAME WARNING: specs/{w['module']}.tla:{w['line']}: variable {w['variable']} is "
            "assigned and UNCHANGED in one action, so TLC drops the action from the model"
        )
    if decl is None:
        fails.append(f"UNDECLARED CONFIG: {config}.cfg has no entry in specs/{GATE_FILE}")
        return fails

    expected = decl.get("outcome", "pass")
    cls = record["classification"]
    if expected == "pass":
        if cls != "completed":
            fails.append(
                f"NOT A RESULT: {config} ended '{cls}' (exit {record['exit_code']}); only a completed "
                "run (exit 0, completion line, empty queue) is a pass"
            )
    elif expected == "counterexample":
        want = decl.get("violated")
        if not isinstance(want, str) or not want.strip():
            fails.append(f"BAD DECLARATION: {config}: a counterexample probe must name the violated invariant/property in 'violated'")
        elif cls != "counterexample":
            fails.append(f"PROBE DID NOT FAIL: {config} expected a counterexample, got '{cls}' (exit {record['exit_code']})")
        elif record["violated"] != want:
            fails.append(f"PROBE FAILED WRONG: {config} expected {want} violated, got {record['violated']}")
    else:
        fails.append(f"BAD DECLARATION: {config}: outcome must be 'pass' or 'counterexample', got {expected!r}")

    required = decl.get("required_actions")
    if not isinstance(required, list) or (expected == "pass" and not required):
        fails.append(f"BAD DECLARATION: {config}: a passing configuration must declare a non-empty required_actions list")
        required = required if isinstance(required, list) else []
    # An action that is missing or fired zero times is the same failure; a run that
    # produced no coverage at all (not completed) has already failed above.
    if cls in ("completed", "counterexample") or record["action_counts"]:
        for name in required:
            fired = record["action_counts"].get(name, {}).get("generated", 0)
            if fired == 0:
                known = name in record["action_counts"]
                fails.append(
                    f"UNREACHABLE ACTION: {config} declares {name} but it never fired"
                    + ("" if known else " (TLC reported no such action -- misspelled or not in Next?)")
                )
    return fails


# ---- records -----------------------------------------------------------------


def build_record(config: str, specs_dir: Path, run: TlcRun, decl: dict | None) -> dict:
    parsed = parse_output(run.output)
    cls = classify(run.returncode, parsed)
    cfg_path = config_path(specs_dir, config)
    cfg_text = cfg_path.read_text(encoding="utf-8", errors="replace") if cfg_path.is_file() else ""
    required = list((decl or {}).get("required_actions") or [])
    record = {
        "schema": RECORD_SCHEMA,
        "config": config,
        "command": list(run.command),
        "model": model_digest(specs_dir, config),
        "constants": parse_constants(cfg_text),
        "tlc_version": parsed["tlc_version"],
        "expected_outcome": (decl or {}).get("outcome", "pass") if decl else None,
        "expected_violation": (decl or {}).get("violated") if decl else None,
        "exit_code": run.returncode,
        "classification": cls,
        "violated": parsed["violated"],
        "states_generated": parsed["states_generated"],
        "distinct_states": parsed["distinct_states"],
        "states_left": parsed["states_left"],
        "depth": parsed["depth"],
        "trace_length": parsed["trace_length"],
        "duration_seconds": run.duration_seconds,
        "frame_warnings": parsed["frame_warnings"],
        "action_counts": parsed["action_counts"],
        "required_actions": {n: parsed["action_counts"].get(n, {}).get("generated", 0) for n in required},
    }
    record["gate_failures"] = evaluate(config, decl, record)
    record["gate_passed"] = not record["gate_failures"]
    return record


def write_record(evidence_dir: Path, record: dict) -> Path:
    evidence_dir.mkdir(parents=True, exist_ok=True)
    path = evidence_dir / f"{record['config']}.json"
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def verify_record(
    path: Path,
    specs_dir: Path,
    *,
    claim_distinct_states: int | None = None,
    claim_trace_length: int | None = None,
) -> list[str]:
    """Reasons a published verification claim backed by ``path`` must be rejected."""
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"UNREADABLE EVIDENCE: {path}: {exc}"]
    if not isinstance(record, dict) or record.get("schema") != RECORD_SCHEMA:
        return [f"WRONG SCHEMA: {path} is not a {RECORD_SCHEMA} record"]
    fails: list[str] = []
    code = record.get("exit_code")
    if not isinstance(code, int) or isinstance(code, bool):
        fails.append("NO EXIT CODE: the record carries no process exit code, so the run's completion is unproven")
    cls = record.get("classification")
    if cls not in ("completed", "counterexample"):
        fails.append(f"NOT A RESULT: classification is {cls!r}; only completed or expected-counterexample runs qualify")
    if record.get("gate_passed") is not True or record.get("gate_failures"):
        fails.append(f"GATE FAILED: {record.get('gate_failures')}")
    # Never trust the stored verdict: re-evaluate the record against the CURRENT
    # declaration, so an edited or removed declaration cannot ride on old evidence.
    decls, decl_errors = load_declarations(specs_dir)
    fails.extend(decl_errors)
    if not decl_errors and isinstance(record.get("config"), str):
        try:
            fails.extend(f"CURRENT GATE: {f}" for f in evaluate(record["config"], decls.get(record["config"]), record))
        except KeyError as exc:
            fails.append(f"MALFORMED RECORD: missing field {exc}")
    if record.get("frame_warnings"):
        fails.append("FRAME WARNING recorded for this run")
    config = record.get("config")
    if isinstance(config, str):
        current = model_digest(specs_dir, config)["digest"]
        if (record.get("model") or {}).get("digest") != current:
            fails.append(f"STALE EVIDENCE: model digest differs from the current specs/{config}.tla/.cfg")
    else:
        fails.append("NO CONFIG NAME in record")
    if cls == "completed":
        if code != 0:
            fails.append(f"INCONSISTENT: classification 'completed' with exit code {code}")
        if record.get("states_left") != 0 or not isinstance(record.get("distinct_states"), int):
            fails.append("INCOMPLETE: no distinct-state count with an empty queue")
    if cls == "counterexample" and code not in VIOLATION_EXIT_CODES:
        fails.append(f"INCONSISTENT: classification 'counterexample' with exit code {code}")
    if claim_distinct_states is not None and record.get("distinct_states") != claim_distinct_states:
        fails.append(
            f"CLAIM MISMATCH: claimed {claim_distinct_states} distinct states, record has {record.get('distinct_states')}"
        )
    if claim_trace_length is not None and record.get("trace_length") != claim_trace_length:
        fails.append(
            f"CLAIM MISMATCH: claimed trace length {claim_trace_length}, record has {record.get('trace_length')}"
        )
    return fails

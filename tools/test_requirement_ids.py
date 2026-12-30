"""Unit tests for the requirement-identifier linter (tools/requirement_ids.py).

They lock in what the linter must reject (PROTOCOL.md §1.3): a BCP 14 statement
without a tag, a misplaced or malformed tag, a duplicate identifier, an unknown
area, an untagged rule unit of event-schemas.md (a validation rule, a table row,
an event type without its field-set tag), a stale index, an identifier
dropped from the index without being retired, and an identifier or a fixture
category that no conformance role covers (PROTOCOL.md §21). The corpus tests run the linter
over the real documents, so a broken linter cannot pass silently.
"""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import requirement_ids as R  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]

AREAS = """
| Area | Topic | Sections |
|------|-------|----------|
| `GEN` | General | §1 |
| `ENV` | Envelope | §4 |
| `FAM` | Families | §5 |
| `HTTP` | The HTTP binding | `HTTP-BINDING.md` |
"""

BINDING = """# Binding

## 1. Transport

[TRZ-HTTP-001] A client MUST send HTTP/1.1.
"""

INDEX_SKELETON = f"""# Index

{R.RETIRED_HEADING}

| Identifier | Retired by | Former statement |
|------------|------------|------------------|
{{retired}}
## Index

{R.GENERATED_BEGIN}
{R.GENERATED_END}
"""

SCHEMAS = """# Schemas

## Validation rules that apply to every event

1. [TRZ-FAM-002] The envelope MUST satisfy §4.3.
2. [TRZ-FAM-003] **Ids.** Every id is a ULID.

## Messaging family

| Type | Payload (R/O) | Required correlation | Notes |
|------|---------------|----------------------|-------|
| `message` | [TRZ-FAM-004] body (R) | — | <!-- not-a-requirement: description --> A message. |
| `answer` | [TRZ-FAM-005] `{ selected?: string }` (R) | — | [TRZ-FAM-006] `selected` MUST be one of the options. |

## Extension points (not in v1)

- richer reaction semantics;
"""


ROLES = """
| Code | Role | Layer | Includes | Exchanges |
|------|------|-------|----------|-----------|
| `writer` | Standalone event writer | Event-format | — | None |
| `broker` | Broker | Exchange | — | X1–X10 |
| `leaf` | Federation leaf | Exchange | `broker` | X11 |
"""

CONFORMANCE_DOC = """# Conformance

## Categories and fixtures

### Fixtures per role

| Category | Shape | Role | Selection |
|----------|-------|------|-----------|
| `envelope` | — | `broker` | all |
| `envelope` | — | `writer` | accept |
| `search` | `projection` | `reference` | all |
"""

FIXTURES = {
    "env-ok": {"category": "envelope", "expected": "accept"},
    "env-grammar": {"category": "envelope", "expected": "reject", "grammar_reject": True},
    "env-state": {"category": "envelope", "expected": "reject"},
    "search-1": {"category": "search", "shape": "projection", "expected": "accept"},
}


def write_fixtures(repo: Path, fixtures: dict[str, dict]) -> None:
    directory = repo / R.FIXTURES_DIR
    if directory.exists():
        shutil.rmtree(directory)
    directory.mkdir(parents=True)
    for ident, body in fixtures.items():
        (directory / f"{ident}.json").write_text(json.dumps({"id": ident, **body}), encoding="utf-8")


def assignment(*sources: str, roles: str = "`writer`, `broker`, `leaf`") -> str:
    """An assignment table that assigns every tag of ``sources`` to ``roles``."""
    idents = sorted({m.group(1) for text in sources for m in R.TAG_RE.finditer(text)})
    rows = "\n".join(f"| `{ident}` | {roles} | test |" for ident in idents)
    return f"| Identifiers | Roles | Basis |\n|---|---|---|\n{rows}\n"


def protocol(body: str, schemas: str = SCHEMAS, binding: str = BINDING, table: str | None = None) -> str:
    if table is None:
        table = assignment(body, schemas, binding)
    return (
        f"# Protocol\n\n## 1. Introduction\n\n### 1.3 Terminology\n{AREAS}\n## 4. Envelope\n\n{body}\n\n"
        f"## 21. Conformance\n\n### 21.1 Roles\n{ROLES}\n### 21.4 Requirement assignment\n\n{table}"
    )


def make_repo(tmp_path: Path, body: str, schemas: str = SCHEMAS, retired: str = "",
              binding: str = BINDING, table: str | None = None,
              conformance: str = CONFORMANCE_DOC, fixtures: dict | None = None) -> Path:
    for rel, text in (
        (R.PROTOCOL, protocol(body, schemas, binding, table)),
        (R.CONFORMANCE, conformance),
        (R.SCHEMAS, schemas),
        (R.HTTP_BINDING, binding),
        (R.INDEX, INDEX_SKELETON.format(retired=retired)),
    ):
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    write_fixtures(tmp_path, FIXTURES if fixtures is None else fixtures)
    return tmp_path


def lint(repo: Path, write: bool = True, base_ref: str | None = None) -> tuple[int, str]:
    out, err = io.StringIO(), io.StringIO()
    code = R.run(repo, write, base_ref, stdout=out, stderr=err)
    return code, err.getvalue()


GOOD = "[TRZ-ENV-001] A consumer MUST reject an unknown major."


def test_minimal_repo_passes_and_writes_index(tmp_path):
    repo = make_repo(tmp_path, GOOD)
    code, err = lint(repo)
    assert code == 0, err
    index = (repo / R.INDEX).read_text(encoding="utf-8")
    for ident in ("TRZ-ENV-001", "TRZ-FAM-002", "TRZ-FAM-004", "TRZ-FAM-006"):
        assert f"| `{ident}` |" in index
    assert "| `TRZ-FAM-004` |" in index and "| field set |" in index
    assert lint(repo, write=False)[0] == 0


def test_http_binding_is_linted_and_indexed(tmp_path):
    """The binding document (PROTOCOL.md §22) is a third normative document: its
    four-letter area tags are indexed, and an untagged statement fails."""
    repo = make_repo(tmp_path, GOOD)
    code, err = lint(repo)
    assert code == 0, err
    index = (repo / R.INDEX).read_text(encoding="utf-8")
    assert "| `TRZ-HTTP-001` | [HTTP-BINDING.md](HTTP-BINDING.md) §1 | MUST |" in index
    assert "### HTTP — The HTTP binding" in index
    code, err = lint(make_repo(tmp_path, GOOD, binding=BINDING + "\nA broker MUST answer.\n"))
    assert code == 1
    assert "docs/protocol/HTTP-BINDING.md" in err and "MUST statement has no identifier" in err


def test_four_letter_area_needs_the_area_table(tmp_path):
    code, err = lint(make_repo(tmp_path, GOOD + " [TRZ-BIND-001] A binding MUST correlate."))
    assert code == 1
    assert "unknown area 'BIND'" in err
    code, err = lint(make_repo(tmp_path, GOOD + " [TRZ-BINDS-001] A binding MUST correlate."))
    assert code == 1
    assert "malformed or bare identifier" in err


def test_untagged_keyword_statement_rejected(tmp_path):
    code, err = lint(make_repo(tmp_path, GOOD + " A broker MUST NOT write `ext`."))
    assert code == 1
    assert "MUST NOT statement has no identifier" in err


def test_tag_after_the_keyword_rejected(tmp_path):
    code, err = lint(make_repo(tmp_path, "A consumer MUST reject [TRZ-ENV-001] an unknown major."))
    assert code == 1
    assert "has no identifier before its first key word" in err


def test_abbreviation_does_not_split_a_sentence(tmp_path):
    body = "[TRZ-ENV-001] A type defines an empty body (e.g. `heartbeat`) and MUST say so."
    assert lint(make_repo(tmp_path, body))[0] == 0


def test_keyword_in_code_span_is_not_a_statement(tmp_path):
    body = GOOD + " The literal `MUST` names a key word."
    assert lint(make_repo(tmp_path, body))[0] == 0


def test_not_a_requirement_marker_exempts_a_sentence(tmp_path):
    body = GOOD + " This is a <!-- not-a-requirement: rationale --> MUST because of rule 0."
    assert lint(make_repo(tmp_path, body))[0] == 0


def test_tag_without_keyword_rejected_in_protocol(tmp_path):
    code, err = lint(make_repo(tmp_path, GOOD + " [TRZ-ENV-002] A plain fact."))
    assert code == 1
    assert "TRZ-ENV-002 identifies no BCP 14 statement" in err


def test_duplicate_identifier_rejected(tmp_path):
    code, err = lint(make_repo(tmp_path, GOOD + " [TRZ-ENV-001] A broker MAY sign."))
    assert code == 1
    assert "duplicate identifier TRZ-ENV-001" in err


def test_unknown_area_rejected(tmp_path):
    code, err = lint(make_repo(tmp_path, "[TRZ-XYZ-001] A consumer MUST reject it."))
    assert code == 1
    assert "unknown area 'XYZ'" in err


def test_malformed_tag_rejected(tmp_path):
    code, err = lint(make_repo(tmp_path, GOOD + " [TRZ-ENV-01] A broker MAY sign."))
    assert code == 1
    assert "malformed or bare identifier" in err


def test_table_cell_and_first_cell_row_tags(tmp_path):
    body = textwrap.dedent(
        """
        | Field | Rule |
        |-------|------|
        | `ext` | [TRZ-ENV-001] A broker MUST NOT write it. |
        | [TRZ-ENV-002] `sig` | REQUIRED on control events |
        | `subject` | A producer MAY set it. |
        """
    )
    code, err = lint(make_repo(tmp_path, body))
    assert code == 1
    assert err.count("has no identifier") == 1 and "MAY statement" in err


def test_new_untagged_validation_rule_rejected(tmp_path):
    schemas = SCHEMAS.replace(
        "2. [TRZ-FAM-003] **Ids.** Every id is a ULID.\n",
        "2. [TRZ-FAM-003] **Ids.** Every id is a ULID.\n3. **New.** A `group` id is an opaque token.\n",
    )
    code, err = lint(make_repo(tmp_path, GOOD, schemas))
    assert code == 1
    assert "rule unit (list item) does not start with an identifier" in err


def test_new_event_type_without_field_set_tag_rejected(tmp_path):
    schemas = SCHEMAS.replace(
        "| `message` |", "| `reply` | body (R) | [TRZ-FAM-007] `parent_id` (R) | |\n| `message` |"
    )
    code, err = lint(make_repo(tmp_path, GOOD, schemas))
    assert code == 1
    assert "payload cell does not start with its field-set identifier" in err


def test_untagged_constraint_in_tagged_event_row_rejected(tmp_path):
    schemas = SCHEMAS.replace(" A message. |", " A message. An empty body is rejected. |")
    code, err = lint(make_repo(tmp_path, GOOD, schemas))
    assert code == 1
    assert err.count("constraint without an identifier") == 1 and "An empty body is rejected." in err


def test_tagged_and_marked_event_row_sentences_pass(tmp_path):
    schemas = SCHEMAS.replace(
        " A message. |",
        " A message. [TRZ-FAM-007] An empty body is rejected. |",
    )
    repo = make_repo(tmp_path, GOOD, schemas)
    code, err = lint(repo)
    assert code == 0, err
    index = (repo / R.INDEX).read_text(encoding="utf-8")
    assert "| `TRZ-FAM-007` |" in index and "An empty body is rejected." in index


def test_new_untagged_table_rejected(tmp_path):
    schemas = SCHEMAS + "\n## Lift\n\n| Envelope | MUST equal |\n|---|---|\n| `subject` | the payload's `subject` |\n"
    code, err = lint(make_repo(tmp_path, GOOD, schemas))
    assert code == 1
    assert "rule unit (table row) carries no identifier" in err


def test_not_in_v1_section_takes_no_identifier(tmp_path):
    schemas = SCHEMAS.replace("- richer reaction semantics;", "- [TRZ-FAM-009] richer reaction semantics;")
    code, err = lint(make_repo(tmp_path, GOOD, schemas))
    assert code == 1
    assert "non-normative section" in err


def test_stale_index_fails_check(tmp_path):
    repo = make_repo(tmp_path, GOOD)
    assert lint(repo)[0] == 0
    (repo / R.PROTOCOL).write_text(protocol(GOOD + " [TRZ-ENV-002] A broker MAY sign."), encoding="utf-8")
    code, err = lint(repo, write=False)
    assert code == 1 and "index is out of date" in err
    assert lint(repo, write=True)[0] == 0
    assert lint(repo, write=False)[0] == 0


def test_retired_identifier_still_tagged_rejected(tmp_path):
    repo = make_repo(tmp_path, GOOD, retired="| `TRZ-ENV-001` | #99 | old |\n")
    code, err = lint(repo)
    assert code == 1 and "listed as retired but still tagged" in err


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        check=True,
        capture_output=True,
    )


def test_dropped_identifier_must_be_retired(tmp_path):
    body = GOOD + " [TRZ-ENV-002] A broker MAY sign."
    repo = make_repo(tmp_path, body)
    assert lint(repo)[0] == 0
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    protocol_path = repo / R.PROTOCOL
    protocol_path.write_text(protocol(GOOD), encoding="utf-8")
    code, err = lint(repo, write=True, base_ref="HEAD")
    assert code == 1 and "TRZ-ENV-002 is indexed at HEAD but neither tagged nor retired" in err
    index_path = repo / R.INDEX
    index_path.write_text(
        index_path.read_text(encoding="utf-8").replace(
            "|------------|------------|------------------|\n",
            "|------------|------------|------------------|\n| `TRZ-ENV-002` | #99 | A broker MAY sign. |\n",
        ),
        encoding="utf-8",
    )
    assert lint(repo, write=True, base_ref="HEAD")[0] == 0


def _retire_env_002(repo: Path) -> None:
    index_path = repo / R.INDEX
    index_path.write_text(
        index_path.read_text(encoding="utf-8").replace(
            "|------------|------------|------------------|\n",
            "|------------|------------|------------------|\n| `TRZ-ENV-002` | #99 | A broker MAY sign. |\n",
        ),
        encoding="utf-8",
    )


def test_base_retired_identifier_stays_retired(tmp_path):
    repo = make_repo(tmp_path, GOOD)
    _retire_env_002(repo)
    assert lint(repo)[0] == 0
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    (repo / R.INDEX).write_text(INDEX_SKELETON.format(retired=""), encoding="utf-8")
    code, err = lint(repo, write=True, base_ref="HEAD")
    assert code == 1 and "TRZ-ENV-002 is retired at HEAD; it stays listed" in err
    (repo / R.PROTOCOL).write_text(protocol(GOOD + " [TRZ-ENV-002] A broker MUST publish another event."), encoding="utf-8")
    for write in (True, False):
        code, err = lint(repo, write=write, base_ref="HEAD")
        assert code == 1 and "TRZ-ENV-002 is retired at HEAD and is tagged again" in err


def test_base_retired_identifier_kept_retired_passes(tmp_path):
    repo = make_repo(tmp_path, GOOD)
    _retire_env_002(repo)
    assert lint(repo)[0] == 0
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    (repo / R.PROTOCOL).write_text(protocol("[TRZ-ENV-001] A consumer MUST reject an unknown major version."), encoding="utf-8")
    assert lint(repo, write=True, base_ref="HEAD")[0] == 0
    assert lint(repo, write=False, base_ref="HEAD")[0] == 0


def test_real_corpus_rejects_new_untagged_event_row_constraint(tmp_path):
    for rel in (R.PROTOCOL, R.SCHEMAS, R.HTTP_BINDING, R.INDEX, R.CONFORMANCE):
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO_ROOT / rel, target)
    shutil.copytree(REPO_ROOT / R.FIXTURES_DIR, tmp_path / R.FIXTURES_DIR)
    path = tmp_path / R.SCHEMAS
    source = path.read_text(encoding="utf-8")
    anchor = "`reaction` is a short token (emoji or name). |"
    assert anchor in source
    path.write_text(source.replace(anchor, anchor[:-2] + " An empty reaction is rejected. |"), encoding="utf-8")
    code, err = lint(tmp_path, write=False)
    assert code == 1 and "An empty reaction is rejected." in err


def test_unresolvable_base_is_skipped(tmp_path):
    repo = make_repo(tmp_path, GOOD)
    assert lint(repo, base_ref="no-such-ref")[0] == 0


# --- Conformance roles (PROTOCOL.md §21) -----------------------------------


def table_of(*rows: str) -> str:
    return "| Identifiers | Roles | Basis |\n|---|---|---|\n" + "\n".join(rows) + "\n"


ALL_TEST_IDS = "`TRZ-ENV-001`, `TRZ-FAM-002`–`TRZ-FAM-006`, `TRZ-HTTP-001`"


def test_index_carries_roles_and_per_role_counts(tmp_path):
    table = table_of(
        "| `TRZ-ENV-001` | `writer` | a |",
        "| `TRZ-FAM-002`–`TRZ-FAM-006` | `broker` | b |",
        "| `TRZ-HTTP-001` | `role-independent` | c |",
    )
    repo = make_repo(tmp_path, GOOD, table=table)
    code, err = lint(repo)
    assert code == 0, err
    index = (repo / R.INDEX).read_text(encoding="utf-8")
    assert "| Identifier | Source | Kind | Roles | Summary |" in index
    assert "| `TRZ-ENV-001` | [PROTOCOL.md](PROTOCOL.md) §4 | MUST | `writer` |" in index
    assert "| `TRZ-HTTP-001` | [HTTP-BINDING.md](HTTP-BINDING.md) §1 | MUST | `role-independent` |" in index
    # A leaf includes the broker: it satisfies the broker's five identifiers.
    assert "| Federation leaf | `leaf` | `broker` | 5 |" in index
    assert "| Broker | `broker` | — | 5 |" in index
    assert "| Standalone event writer | `writer` | — | 1 |" in index
    assert "1 identifiers are `role-independent`." in index


def test_new_identifier_fails_until_assigned(tmp_path):
    table = table_of(f"| {ALL_TEST_IDS} | `writer`, `broker` | all |")
    repo = make_repo(tmp_path, GOOD, table=table)
    assert lint(repo)[0] == 0
    body = GOOD + " [TRZ-ENV-002] A broker MAY sign."
    (repo / R.PROTOCOL).write_text(protocol(body, table=table), encoding="utf-8")
    code, err = lint(repo)
    assert code == 1
    assert "TRZ-ENV-002 belongs to no conformance role and is not marked role-independent" in err
    # A range cannot reach ahead: its endpoint must already be tagged or retired.
    ahead = table_of(f"| {ALL_TEST_IDS}, `TRZ-ENV-002`–`TRZ-ENV-009` | `writer` | all |")
    (repo / R.PROTOCOL).write_text(protocol(GOOD, table=ahead), encoding="utf-8")
    code, err = lint(repo)
    assert code == 1 and "TRZ-ENV-009 is neither tagged nor retired" in err
    fixed = table_of(f"| {ALL_TEST_IDS} | `writer` | all |", "| `TRZ-ENV-002` | `broker` | new |")
    (repo / R.PROTOCOL).write_text(protocol(body, table=fixed), encoding="utf-8")
    assert lint(repo)[0] == 0


def test_retired_identifier_may_end_a_range(tmp_path):
    table = table_of(
        "| `TRZ-ENV-001`–`TRZ-ENV-002` | `writer` | a |",
        "| `TRZ-FAM-002`–`TRZ-FAM-006`, `TRZ-HTTP-001` | `broker` | b |",
    )
    repo = make_repo(tmp_path, GOOD, table=table, retired="| `TRZ-ENV-002` | #99 | old |\n")
    code, err = lint(repo)
    assert code == 0, err


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        (("| `TRZ-ENV-001` | `writer` | a |", f"| {ALL_TEST_IDS} | `broker` | b |"),
         "TRZ-ENV-001 is assigned again"),
        ((f"| {ALL_TEST_IDS} | `writer`, `nobody` | a |",), "unknown role code(s) nobody"),
        ((f"| {ALL_TEST_IDS} | `role-independent`, `writer` | a |",), "`role-independent` is combined with a role"),
        ((f"| {ALL_TEST_IDS} | writer | a |",), "is not a list of role codes in code spans"),
        ((f"| {ALL_TEST_IDS}, TRZ-ENV-001 | `writer` | a |",), "is not a list of identifiers and ranges"),
        ((f"| {ALL_TEST_IDS}, `TRZ-FAM-006`–`TRZ-HTTP-001` | `writer` | a |",), "is not an ascending range of one area"),
        ((f"| {ALL_TEST_IDS}, `TRZ-FAM-006`–`TRZ-FAM-002` | `writer` | a |",), "is not an ascending range of one area"),
    ],
)
def test_malformed_assignment_rows_rejected(tmp_path, rows, message):
    repo = make_repo(tmp_path, GOOD, table=table_of(*rows))
    code, err = lint(repo)
    assert code == 1 and message in err, err


def test_role_without_identifier_rejected(tmp_path):
    repo = make_repo(tmp_path, GOOD, table=table_of(f"| {ALL_TEST_IDS} | `writer` | a |"))
    code, err = lint(repo)
    assert code == 1 and "role `broker` has no assigned identifier" in err
    # The leaf reaches identifiers only through the broker it includes.
    assert "role `leaf` has no assigned identifier" in err


def test_missing_role_or_assignment_table_rejected(tmp_path):
    repo = make_repo(tmp_path, GOOD)
    (repo / R.PROTOCOL).write_text(protocol(GOOD).replace("| Code | Role |", "| Kode | Role |"), encoding="utf-8")
    code, err = lint(repo)
    assert code == 1 and "no role table" in err
    (repo / R.PROTOCOL).write_text(protocol(GOOD, table="No table.\n"), encoding="utf-8")
    code, err = lint(repo)
    assert code == 1 and "no role assignment table" in err


def test_role_includes_are_checked(tmp_path):
    repo = make_repo(tmp_path, GOOD)
    source = protocol(GOOD)
    (repo / R.PROTOCOL).write_text(source.replace("| `broker` | Broker | Exchange | — |", "| `broker` | Broker | Exchange | `leaf` |"), encoding="utf-8")
    code, err = lint(repo)
    assert code == 1 and "includes itself through a cycle" in err
    (repo / R.PROTOCOL).write_text(source.replace("| Exchange | `broker` | X11 |", "| Exchange | `hub` | X11 |"), encoding="utf-8")
    code, err = lint(repo)
    assert code == 1 and "includes the unknown role `hub`" in err


@pytest.mark.parametrize(
    ("edit", "fixtures", "message"),
    [
        (lambda s: s, {**FIXTURES, "std-1": {"category": "standalone", "expected": "accept"}},
         "fixtures of category `standalone` and shape `—` are selected for no role"),
        (lambda s: s.replace("| `search` | `projection` | `reference` | all |",
                             "| `search` | `projection` | `reference` | all |\n| `ghost` | — | `broker` | all |"),
         None, "no fixture has category `ghost`"),
        (lambda s: s.replace("| `envelope` | — | `writer` | accept |", "| `envelope` | — | `nobody` | accept |"),
         None, "unknown role `nobody`"),
        (lambda s: s.replace("| `envelope` | — | `writer` | accept |", "| `envelope` | — | `writer` | most |"),
         None, "is not one of"),
        (lambda s: s.replace("| `envelope` | — | `writer` | accept |", "| `envelope` | — | `writer` | only |"),
         None, "is not one of"),
        (lambda s: s.replace("| `envelope` | — | `writer` | accept |", "| `envelope` | — | `writer` | except `search-1` |"),
         None, "`search-1` is not a fixture of category `envelope`"),
        (lambda s: s.replace("| `envelope` | — | `writer` | accept |", "| `envelope` | — | `broker` | accept |"),
         None, "`broker` has two rows"),
        (lambda s: s.replace("| `search` | `projection` | `reference` | all |",
                             "| `search` | `projection` | `reference` | all |\n| `search` | `projection` | `broker` | all |"),
         None, "marked `reference` and also selected for a role"),
        (lambda s: s.replace("| Category | Shape | Role | Selection |", "| Category | Shape | Roles | Selection |"),
         None, "no fixtures-per-role table"),
    ],
)
def test_every_fixture_is_selected_for_a_role(tmp_path, edit, fixtures, message):
    repo = make_repo(tmp_path, GOOD, conformance=edit(CONFORMANCE_DOC), fixtures=fixtures)
    code, err = lint(repo)
    assert code == 1 and message in err, err


def test_fixture_selection_follows_the_vocabulary(tmp_path):
    repo = make_repo(tmp_path, GOOD)
    requirements, _, _ = R.collect(repo)
    model, findings = R.check_roles(repo, requirements, {})
    assert not findings
    fixtures = R.load_fixtures(repo)
    # accept: the accept fixtures only.
    assert model.fixtures_of("writer", fixtures) == ["env-ok"]
    assert model.fixtures_of("broker", fixtures) == ["env-grammar", "env-ok", "env-state"]
    # A leaf includes the broker; reference fixtures bind no role.
    assert model.fixtures_of("leaf", fixtures) == model.fixtures_of("broker", fixtures)
    for selection, extra, chosen in (
        ("client", {"env-abort": {"category": "envelope", "expected": "reject", "client_abort": True}},
         ["env-abort", "env-ok"]),
        ("not client", {"env-abort": {"category": "envelope", "expected": "reject", "client_abort": True}},
         ["env-grammar", "env-ok", "env-state"]),
        ("only `env-state`", {}, ["env-state"]),
        ("except `env-state`", {}, ["env-grammar", "env-ok"]),
    ):
        doc = CONFORMANCE_DOC.replace("| `writer` | accept |", f"| `writer` | {selection} |")
        repo = make_repo(tmp_path / selection.replace("`", "").replace(" ", "-"), GOOD,
                         conformance=doc, fixtures={**FIXTURES, **extra})
        model, findings = R.check_roles(repo, R.collect(repo)[0], {})
        assert not findings, findings
        assert model.fixtures_of("writer", R.load_fixtures(repo)) == chosen, selection


# --- The real corpus --------------------------------------------------------


@pytest.fixture
def corpus(tmp_path: Path) -> Path:
    for rel in (R.PROTOCOL, R.SCHEMAS, R.HTTP_BINDING, R.INDEX, R.CONFORMANCE):
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO_ROOT / rel, target)
    shutil.copytree(REPO_ROOT / R.FIXTURES_DIR, tmp_path / R.FIXTURES_DIR)
    return tmp_path


def test_real_corpus_passes(corpus):
    code, err = lint(corpus, write=False)
    assert code == 0, err


def test_real_corpus_traces(corpus):
    requirements, findings, _ = R.collect(corpus)
    assert not findings
    by_id = {req.ident: req for req in requirements}
    assert "`answer`" in by_id["TRZ-FAM-063"].summary and "options" in by_id["TRZ-FAM-063"].summary
    assert "`stream.start`" in by_id["TRZ-FAM-045"].summary
    assert "MUST NOT repeat envelope" in by_id["TRZ-FAM-045"].summary


def test_real_corpus_rejects_new_untagged_schema_rule(corpus):
    path = corpus / R.SCHEMAS
    source = path.read_text(encoding="utf-8")
    anchor = "\n### Per-kind `context` schemas (closed)"
    assert anchor in source
    path.write_text(
        source.replace(anchor, "15. **New rule.** A `group` id is at most 64 characters.\n" + anchor, 1),
        encoding="utf-8",
    )
    code, err = lint(corpus, write=False)
    assert code == 1
    assert "rule unit (list item) does not start with an identifier" in err


def test_real_corpus_rejects_new_untagged_protocol_statement(corpus):
    path = corpus / R.PROTOCOL
    source = path.read_text(encoding="utf-8")
    anchor = "### 1.4 Design invariants (summary)"
    path.write_text(source.replace(anchor, "A broker SHOULD log it.\n\n" + anchor, 1), encoding="utf-8")
    code, err = lint(corpus, write=False)
    assert code == 1
    assert "SHOULD statement has no identifier" in err


def test_real_corpus_rejects_new_untagged_binding_statement(corpus):
    path = corpus / R.HTTP_BINDING
    source = path.read_text(encoding="utf-8")
    anchor = "## 11. Security considerations\n"
    assert anchor in source
    path.write_text(source.replace(anchor, anchor + "\nA broker MUST rotate its TLS key.\n"),
                    encoding="utf-8")
    code, err = lint(corpus, write=False)
    assert code == 1 and "A broker MUST rotate its TLS key." in err


def test_real_corpus_assigns_every_identifier(corpus):
    requirements, _, _ = R.collect(corpus)
    retired = R.parse_retired((corpus / R.INDEX).read_text(encoding="utf-8"))
    model, findings = R.check_roles(corpus, requirements, retired)
    assert not findings
    assert set(model.assigned) == {req.ident for req in requirements}
    # The minimal role needs no exchange: no binding or broker requirement.
    reader = set(model.identifiers_of("reader"))
    assert not any(ident.startswith(("TRZ-HTTP-", "TRZ-BIND-", "TRZ-RPL-")) for ident in reader)
    assert "TRZ-ENV-033" in reader and "TRZ-ENV-054" in reader
    # A bridge includes the durable producer; a leaf includes the broker.
    assert set(model.identifiers_of("producer")) <= set(model.identifiers_of("bridge"))
    assert set(model.identifiers_of("broker")) <= set(model.identifiers_of("leaf"))
    fixtures = R.load_fixtures(corpus)
    selected = {code: set(model.fixtures_of(code, fixtures)) for code in model.roles}
    # The minimal role excludes broker-state admission decisions.
    for broker_state in ("event-schema-identity-revision-stale-epoch",
                         "event-schema-authority-event-attestation-superseded-key-rejected",
                         "sig-alg-unsupported-rejected"):
        assert broker_state not in selected["reader"] and broker_state in selected["broker"]
    assert "envelope-valid-message" in selected["reader"] and "sig-tampered-core-rejected" in selected["reader"]
    # A full-event grammar refusal is no reader rejection: the event can pass the
    # standalone rules (a context without host_id, TRZ-ENV-028; TRZ-ENV-033).
    assert "envelope-host-broadcast-missing-host-id" in selected["broker"]
    assert "envelope-host-broadcast-missing-host-id" not in selected["reader"]
    # The reader's rejections are signature results and the standalone category,
    # which holds the reader's malformed-event, gap and conflict fixtures.
    assert all(fixtures[i]["expected"] == "accept"
               or fixtures[i]["category"] in ("signature", "standalone")
               for i in selected["reader"])
    assert "standalone-payload-and-attachment-rejected" in selected["reader"]
    assert "standalone-stream-gap-detected" in selected["reader"]
    # A writer emits events that pass the standalone rules (TRZ-ENV-032): the
    # full-event-only reader cases are not writer output.
    writer = {i for i in selected["writer"] if fixtures[i]["category"] == "standalone"}
    assert "standalone-minimal-five-members-valid" in writer
    assert all(fixtures[i]["expected"] == "accept"
               and fixtures[i]["outcome"]["standalone_rules"] == "pass"
               and fixtures[i]["outcome"]["signature"] != "invalid" for i in writer)
    for full_only in ("standalone-reader-full-ack", "standalone-reader-full-external-fact",
                      "standalone-reader-full-event-from-broker-log"):
        assert full_only in selected["reader"] and full_only not in writer
    assert "standalone-carriage-inner-annotated" in selected["broker"]
    # The ingress-only producer is never judged on the bridge's outbox.
    assert "ingress-outbox-full" in selected["bridge"] and not selected["ingress"]
    # A durable producer is never judged on the delivery server.
    assert "http-fetch-outbox-full-transient" in selected["broker"]
    assert "http-fetch-outbox-full-transient" not in selected["producer"]
    # The enrolling client decides only its own aborts; the broker decides the rest.
    aborts = {i for i, f in fixtures.items() if f.get("client_abort") is True and f.get("expected") == "reject"}
    assert aborts and aborts <= selected["consumer"] and not aborts & selected["broker"]
    # Every fixture is selected for a role or marked reference.
    reference = {i for i, f in fixtures.items() if R.REFERENCE_ONLY in model.fixture_rules.get(R.fixture_key(f), {})}
    assert set().union(*selected.values()) | reference == set(fixtures)


def test_real_corpus_rejects_unassigned_new_identifier(corpus):
    path = corpus / R.PROTOCOL
    source = path.read_text(encoding="utf-8")
    anchor = "### 1.4 Design invariants (summary)"
    path.write_text(source.replace(anchor, "[TRZ-GEN-099] A broker SHOULD log it.\n\n" + anchor, 1), encoding="utf-8")
    code, err = lint(corpus, write=False)
    assert code == 1
    assert "TRZ-GEN-099 belongs to no conformance role" in err


def test_real_corpus_rejects_unselected_new_fixture_category(corpus):
    (corpus / R.FIXTURES_DIR / "standalone-new.json").write_text(
        json.dumps({"id": "standalone-new", "category": "standalone", "expected": "accept"}), encoding="utf-8")
    code, err = lint(corpus, write=False)
    assert code == 1 and "fixtures of category `standalone` and shape `—` are selected for no role" in err

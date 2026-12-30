#!/usr/bin/env python3
"""Requirement-identifier linter and index generator (PROTOCOL.md §1.3).

Every normative statement of the three normative documents carries a stable
identifier ``TRZ-<AREA>-<NNN>``, written as the tag ``[TRZ-<AREA>-<NNN>]``
immediately before the statement it identifies. ``<AREA>`` is a code of three
or four capital letters from the area table of PROTOCOL.md §1.3.

- ``docs/protocol/PROTOCOL.md`` — every sentence that contains a BCP 14 key
  word (MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT,
  RECOMMENDED, MAY, OPTIONAL) carries a tag before its first key word.
- ``docs/protocol/HTTP-BINDING.md`` — the mandatory wire binding (PROTOCOL.md
  §22): the same key-word rule as PROTOCOL.md.
- ``docs/event-schemas.md`` — the same key-word rule, plus the rule units of
  the schema catalog: every list item and every table data row in a normative
  section starts with (list item) or contains (table row) a tag, and the
  payload cell of an event-type table row starts with the field-set tag.

Every identifier belongs to a conformance role or is marked role-independent
(PROTOCOL.md §21). The role table of §21.1 (``| Code | Role | … |``) names
the roles and the roles each one includes; the assignment table of §21.4
(``| Identifiers | Roles | … |``) maps every identifier — singly or as a range
``A``–``B`` of one area — to its roles. Each tagged identifier sits in exactly
one row, and a range endpoint is a tagged or retired identifier, so a new
identifier fails the check until a row assigns it. The "Fixtures per role"
table of ``docs/conformance.md`` selects, for every ``(category, shape)`` of
the fixtures in ``conformance/fixtures/``, the fixtures each role passes, or
marks them ``reference``. The generated index carries each identifier's roles and a per-role
count.

A key word that is not itself a requirement (the BCP 14 boilerplate, a
sentence that talks about a key word) carries the marker
``<!-- not-a-requirement: <reason> -->`` instead of a tag.

The index ``docs/protocol/requirements.md`` is generated from the tags between
two marker lines; ``--write`` regenerates it and ``--check`` fails when the
committed index differs. The index also holds the hand-maintained list of
retired identifiers. An identifier that the base revision's index lists must
still be tagged or be listed as retired, so an identifier is never silently
dropped and never reused.

Usage:
    tools/requirement_ids.py --check [--base REF]
    tools/requirement_ids.py --write

``REF`` defaults to ``$CI_MERGE_REQUEST_DIFF_BASE_SHA`` or ``origin/main``; the
base comparison is skipped when the ref does not resolve or has no index yet.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = "docs/protocol/PROTOCOL.md"
SCHEMAS = "docs/event-schemas.md"
HTTP_BINDING = "docs/protocol/HTTP-BINDING.md"
INDEX = "docs/protocol/requirements.md"
CONFORMANCE = "docs/conformance.md"

# (path, mode): "keywords" checks BCP 14 sentences only; "rules" adds the
# rule-unit structure of the schema catalog.
DOCUMENTS = ((PROTOCOL, "keywords"), (SCHEMAS, "rules"), (HTTP_BINDING, "keywords"))

TAG_RE = re.compile(r"\[(TRZ-([A-Z]{3,4})-(\d{3}))\]")
LOOSE_TAG_RE = re.compile(r"\bTRZ-[A-Za-z0-9]+-[A-Za-z0-9]+\b")
EXEMPT_RE = re.compile(r"<!--\s*not-a-requirement:[^>]*?-->")
KEYWORD_RE = re.compile(
    r"\b(MUST NOT|MUST|REQUIRED|SHALL NOT|SHALL|SHOULD NOT|SHOULD|RECOMMENDED|MAY|OPTIONAL)\b"
)
CODE_SPAN_RE = re.compile(r"(`+)(.+?)\1")
LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
LIST_ITEM_RE = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+")
TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
# A sentence ends at . ! or ? (optionally closing bold/italic), followed by
# whitespace and something that can open a sentence.
BOUNDARY_RE = re.compile(r"[.!?](?:\*\*|\*)?\s+(?=[A-Z\[`*(<\"])")
ABBREVIATIONS = ("e.g.", "i.e.", "cf.", "vs.", "etc.", "approx.", "resp.")
# A section whose heading matches this pattern specifies nothing normative.
EXEMPT_SECTION_RE = re.compile(r"deferred|not in v1", re.IGNORECASE)
AREA_HEADER = ("Area", "Topic")
GENERATED_BEGIN = "<!-- BEGIN GENERATED requirement index: tools/requirement_ids.py --write -->"
GENERATED_END = "<!-- END GENERATED requirement index -->"
RETIRED_HEADING = "## Retired identifiers"
DEFAULT_BASE_REF = "origin/main"
# Conformance roles (PROTOCOL.md §21).
ROLE_HEADER = ("Code", "Role")
ASSIGNMENT_HEADER = ("Identifiers", "Roles")
FIXTURE_ROLE_HEADER = ("Category", "Shape", "Role", "Selection")
FIXTURES_DIR = "conformance/fixtures"
ROLE_INDEPENDENT = "role-independent"
REFERENCE_ONLY = "reference"
NO_SHAPE = "—"
# The closed selection vocabulary of conformance.md, "Fixtures per role".
SELECTIONS = ("all", "accept", "client", "not client", "only", "except")
IDENT_ITEM_RE = re.compile(r"`(TRZ-([A-Z]{3,4})-(\d{3}))`(?:\s*[–-]\s*`(TRZ-([A-Z]{3,4})-(\d{3}))`)?")
CODE_SPAN_TEXT_RE = re.compile(r"`([^`]*)`")


@dataclass
class Unit:
    """One Markdown block: a paragraph, list item, table row or blockquote."""

    kind: str  # "paragraph" | "item" | "row"
    text: str
    line_starts: list[tuple[int, int]]  # (offset in text, 1-based line number)
    section: str
    exempt_section: bool
    cells: list[tuple[int, int]] = field(default_factory=list)  # row cell spans
    event_table: bool = False

    def line_of(self, offset: int) -> int:
        line = self.line_starts[0][1]
        for start, number in self.line_starts:
            if start <= offset:
                line = number
            else:
                break
        return line


@dataclass
class Requirement:
    ident: str
    area: str
    number: int
    doc: str
    section: str
    kind: str
    summary: str
    line: int


@dataclass
class Finding:
    doc: str
    line: int
    message: str

    def __str__(self) -> str:
        return f"{self.doc}:{self.line}: {self.message}"


COMMENT_RE = re.compile(r"<!--.*?-->")


def masked(text: str) -> str:
    """Text with code spans and comment bodies blanked (offsets stay valid).

    A comment keeps its opening ``<!--`` so it can still open a sentence; a key
    word inside code or inside a comment never counts.
    """
    text = CODE_SPAN_RE.sub(lambda m: m.group(1) + " " * len(m.group(2)) + m.group(1), text)
    return COMMENT_RE.sub(lambda m: "<!--" + " " * (len(m.group(0)) - 4), text)


def split_cells(text: str) -> list[tuple[int, int]]:
    """Cell spans of a table row; a pipe inside a code span or escaped is text."""
    plain = masked(text)
    bounds = [i for i, ch in enumerate(plain) if ch == "|" and (i == 0 or plain[i - 1] != "\\")]
    spans = []
    for left, right in zip(bounds, bounds[1:]):
        spans.append((left + 1, right))
    if bounds and plain[bounds[-1] + 1 :].strip():
        spans.append((bounds[-1] + 1, len(text)))
    if not bounds:
        spans.append((0, len(text)))
    return spans


def sentence_spans(text: str, start: int, end: int) -> list[tuple[int, int]]:
    """Sentence spans of ``text[start:end]`` (code spans never split)."""
    plain = masked(text)
    spans = []
    cursor = start
    for match in BOUNDARY_RE.finditer(plain, start, end):
        head = plain[cursor : match.start() + 1]
        last_word = head.rsplit(None, 1)[-1] if head.split() else ""
        if last_word.lower().lstrip("(") in ABBREVIATIONS:
            continue
        cut = match.end()
        spans.append((cursor, cut))
        cursor = cut
    spans.append((cursor, end))
    return [(a, b) for a, b in spans if text[a:b].strip()]


def parse_units(source: str) -> list[Unit]:
    """Split a Markdown document into blocks, skipping fenced code."""
    units: list[Unit] = []
    lines = source.split("\n")
    section = ""
    exempt_level: int | None = None
    in_fence = False
    in_comment = False
    current: Unit | None = None
    in_table = False
    event_table = False

    def close() -> None:
        nonlocal current
        if current is not None and current.text.strip():
            units.append(current)
        current = None

    def start(kind: str, text: str, number: int) -> None:
        nonlocal current
        close()
        current = Unit(kind, text, [(0, number)], section, exempt_level is not None)

    for index, raw in enumerate(lines):
        number = index + 1
        if FENCE_RE.match(raw):
            close()
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        stripped = raw.strip()
        if in_comment:
            if "-->" in stripped:
                in_comment = False
            continue
        if stripped.startswith("<!--") and "-->" not in stripped:
            close()
            in_comment = True
            continue
        if not stripped:
            close()
            in_table = False
            continue
        heading = HEADING_RE.match(raw)
        if heading:
            close()
            level = len(heading.group(1))
            section = heading.group(2)
            if exempt_level is not None and level <= exempt_level:
                exempt_level = None
            if exempt_level is None and EXEMPT_SECTION_RE.search(section):
                exempt_level = level
            continue
        following = lines[index + 1] if index + 1 < len(lines) else ""
        if stripped.startswith("|") and TABLE_SEP_RE.match(following):
            # Header row: names the columns, states nothing.
            close()
            header = [stripped[a:b].strip() for a, b in split_cells(stripped)]
            event_table = bool(header) and header[0] == "Type" and len(header) > 1
            in_table = True
            continue
        if in_table and stripped.startswith("|"):
            if TABLE_SEP_RE.match(raw):
                continue
            start("row", stripped, number)
            assert current is not None
            current.cells = split_cells(stripped)
            current.event_table = event_table
            close()
            continue
        in_table = False
        event_table = False
        text = stripped[1:].strip() if stripped.startswith(">") else stripped
        item = LIST_ITEM_RE.match(raw)
        if item:
            start("item", raw[item.end() :].strip(), number)
            continue
        if current is None:
            start("paragraph", text, number)
            continue
        current.line_starts.append((len(current.text) + 1, number))
        current.text += " " + text
    close()
    return units


def unit_sentences(unit: Unit) -> list[tuple[int, int]]:
    """Sentence spans of a unit; a row tagged in its first cell is one statement."""
    if unit.kind == "row" and unit.cells:
        left, right = unit.cells[0]
        if TAG_RE.search(masked(unit.text), left, right):
            return [(0, len(unit.text))]
        spans = []
        for left, right in unit.cells:
            spans.extend(sentence_spans(unit.text, left, right))
        return spans
    return sentence_spans(unit.text, 0, len(unit.text))


def strip_inline(text: str) -> str:
    text = EXEMPT_RE.sub("", text)
    text = LINK_RE.sub(r"\1", text)
    text = text.replace("**", "").replace("|", "\\|")
    return " ".join(text.split())


def summarize(text: str, limit: int = 140) -> str:
    text = strip_inline(text)
    if len(text) > limit:
        cut = text[:limit].rsplit(" ", 1)[0].rstrip(",;:")
        # Close a code span the cut opened, so the row renders.
        text = cut + " …`" if cut.count("`") % 2 else cut + " …"
    return text.rstrip(",;")


def section_label(section: str) -> str:
    match = re.match(r"^(\d+(?:\.\d+)*)\.?\s", section)
    if match:
        return "§" + match.group(1)
    if section.startswith("Appendix"):
        return section.split(".")[0]
    return re.sub(r"\s*\(.*\)$", "", strip_inline(section).replace("`", ""))


def lint_document(doc: str, mode: str, source: str) -> tuple[list[Requirement], list[Finding]]:
    """Collect the tagged requirements of one document and its violations."""
    requirements: list[Requirement] = []
    findings: list[Finding] = []
    in_fence = False
    for raw_number, raw in enumerate(source.split("\n"), start=1):
        if FENCE_RE.match(raw):
            in_fence = not in_fence
        if in_fence:
            continue
        line = masked(raw)
        for loose in LOOSE_TAG_RE.finditer(line):
            if not TAG_RE.fullmatch(line[max(0, loose.start() - 1) : loose.end() + 1]):
                findings.append(Finding(doc, raw_number, f"malformed or bare identifier {loose.group(0)!r}: tag as [TRZ-<AREA>-<NNN>], cite in a code span"))
    for unit in parse_units(source):
        plain = masked(unit.text)
        tags = list(TAG_RE.finditer(plain))
        exempts = list(EXEMPT_RE.finditer(unit.text))
        if unit.exempt_section:
            for tag in tags:
                findings.append(Finding(doc, unit.line_of(tag.start()), f"{tag.group(1)} sits in a non-normative section ({unit.section})"))
            continue
        covered_item = (
            mode == "rules" and unit.kind == "item" and plain.lstrip().startswith("[TRZ-")
        )
        if mode == "rules" and unit.kind == "item" and not covered_item:
            findings.append(Finding(doc, unit.line_of(0), "rule unit (list item) does not start with an identifier"))
        if mode == "rules" and unit.kind == "row":
            if not tags:
                findings.append(Finding(doc, unit.line_of(0), "rule unit (table row) carries no identifier"))
            elif unit.event_table and len(unit.cells) > 1:
                left, right = unit.cells[1]
                if not plain[left:right].lstrip().startswith("[TRZ-"):
                    findings.append(Finding(doc, unit.line_of(0), "event-type row: the payload cell does not start with its field-set identifier"))
                # Every further sentence of the row is an additional constraint
                # (tagged) or explicitly informative (marked).
                for left, right in unit.cells[1:]:
                    for start, end in sentence_spans(unit.text, left, right):
                        opening = plain[start:end].lstrip()
                        if opening.strip("—- ") and not opening.startswith(("[TRZ-", "<!--")):
                            findings.append(Finding(doc, unit.line_of(start), f"event-type row: constraint without an identifier or a not-a-requirement marker: {summarize(unit.text[start:end], 90)}"))
        spans = [(0, len(unit.text))] if covered_item else unit_sentences(unit)
        for start, end in spans:
            sentence_tags = [t for t in tags if start <= t.start() < end]
            sentence_exempt = [e for e in exempts if start <= e.start() < end]
            keywords = list(KEYWORD_RE.finditer(plain, start, end))
            if keywords and not covered_item:
                first = keywords[0].start()
                if not any(t.start() < first for t in sentence_tags) and not any(e.start() < first for e in sentence_exempt):
                    findings.append(Finding(doc, unit.line_of(first), f"{keywords[0].group(1)} statement has no identifier before its first key word: {summarize(unit.text[start:end], 90)}"))
            for position, tag in enumerate(sentence_tags):
                seg_end = sentence_tags[position + 1].start() if position + 1 < len(sentence_tags) else end
                segment = plain[tag.end() : seg_end]
                seg_keywords = []
                for match in KEYWORD_RE.finditer(segment):
                    if match.group(1) not in seg_keywords:
                        seg_keywords.append(match.group(1))
                if mode == "keywords" and not seg_keywords:
                    findings.append(Finding(doc, unit.line_of(tag.start()), f"{tag.group(1)} identifies no BCP 14 statement"))
                kind = ", ".join(seg_keywords)
                if not kind:
                    if unit.kind == "item":
                        kind = "rule"
                    elif unit.kind == "row" and unit.event_table:
                        payload = unit.cells[1] if len(unit.cells) > 1 else (0, 0)
                        opening = plain[payload[0] : payload[1]].lstrip().startswith(tag.group(0))
                        kind = "field set" if opening and payload[0] <= tag.start() < payload[1] else "constraint"
                    elif unit.kind == "row":
                        kind = "table row"
                    else:
                        kind = "constraint"
                text = unit.text[tag.end() : seg_end]
                if unit.kind == "row":
                    first_cell = strip_inline(unit.text[unit.cells[0][0] : unit.cells[0][1]])
                    first_cell = TAG_RE.sub("", first_cell).strip()
                    if unit.cells[0][0] <= tag.start() < unit.cells[0][1]:
                        cells = [unit.text[a:b] for a, b in unit.cells]
                        text = " — ".join(TAG_RE.sub("", c).strip() for c in cells)
                    elif first_cell:
                        text = f"{first_cell}: {text}"
                requirements.append(
                    Requirement(
                        ident=tag.group(1),
                        area=tag.group(2),
                        number=int(tag.group(3)),
                        doc=doc,
                        section=section_label(unit.section),
                        kind=kind,
                        summary=summarize(TAG_RE.sub("", text)),
                        line=unit.line_of(tag.start()),
                    )
                )
    return requirements, findings


def parse_areas(protocol_source: str) -> dict[str, str]:
    """The area table of PROTOCOL.md §1.3: code -> topic, in table order."""
    areas: dict[str, str] = {}
    lines = protocol_source.split("\n")
    for index, line in enumerate(lines):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and tuple(cells[:2]) == AREA_HEADER:
            for row in lines[index + 2 :]:
                if not row.strip().startswith("|"):
                    break
                code, topic = [c.strip() for c in row.strip().strip("|").split("|")][:2]
                areas[code.strip("`")] = topic
            break
    return areas


def parse_retired(index_source: str) -> dict[str, str]:
    """Retired identifiers from the hand-maintained section of the index."""
    retired: dict[str, str] = {}
    in_section = False
    for line in index_source.split("\n"):
        if line.startswith("## "):
            in_section = line.strip() == RETIRED_HEADING
            continue
        if in_section and line.strip().startswith("|"):
            match = re.match(r"^\|\s*`?(TRZ-[A-Z]{3,4}-\d{3})`?\s*\|(.*)$", line.strip())
            if match:
                retired[match.group(1)] = match.group(2).strip().strip("|").strip()
    return retired


def indexed_ids(index_source: str) -> set[str]:
    """Every identifier the generated part of an index lists."""
    begin = index_source.find(GENERATED_BEGIN)
    end = index_source.find(GENERATED_END)
    if begin < 0 or end < 0:
        return set()
    return set(re.findall(r"^\|\s*`(TRZ-[A-Z]{3,4}-\d{3})`", index_source[begin:end], re.MULTILINE))


@dataclass
class Role:
    code: str
    name: str
    includes: list[str]
    line: int


@dataclass
class RoleModel:
    """The conformance roles and the role assignment of every identifier."""

    roles: dict[str, Role] = field(default_factory=dict)
    assigned: dict[str, list[str]] = field(default_factory=dict)  # ident -> codes
    # (category, shape) -> {role code or "reference": (selection, fixture ids)}
    fixture_rules: dict[tuple[str, str], dict[str, tuple[str, list[str]]]] = field(default_factory=dict)

    def closure(self, code: str) -> list[str]:
        """The role and every role it includes, transitively, in table order."""
        seen: set[str] = set()
        stack = [code]
        while stack:
            current = stack.pop()
            if current in seen or current not in self.roles:
                continue
            seen.add(current)
            stack.extend(self.roles[current].includes)
        return [c for c in self.roles if c in seen]

    def identifiers_of(self, code: str) -> list[str]:
        """Every identifier a claim of ``code`` satisfies (§21.1, inclusion)."""
        wanted = set(self.closure(code))
        return [ident for ident, codes in self.assigned.items() if wanted & set(codes)]

    def fixtures_of(self, code: str, fixtures: dict[str, dict]) -> list[str]:
        """The fixture ids that a claim of ``code`` passes (conformance.md, "Fixtures per role")."""
        wanted = set(self.closure(code))
        chosen = []
        for ident, fixture in sorted(fixtures.items()):
            rules = self.fixture_rules.get(fixture_key(fixture), {})
            if any(role in wanted and selects(rule, ident, fixture) for role, rule in rules.items()):
                chosen.append(ident)
        return chosen


def fixture_key(fixture: dict) -> tuple[str, str]:
    shape = fixture.get("shape")
    return (str(fixture.get("category")), shape if isinstance(shape, str) else NO_SHAPE)


def selects(rule: tuple[str, list[str]], ident: str, fixture: dict) -> bool:
    """Whether a selection of conformance.md, "Fixtures per role", takes a fixture."""
    selection, ids = rule
    expected = fixture.get("expected")
    if selection == "all":
        return True
    if selection == "accept":
        return expected == "accept"
    if selection == "client":
        return expected == "accept" or (expected == "reject" and fixture.get("client_abort") is True)
    if selection == "not client":
        return not (expected == "reject" and fixture.get("client_abort") is True)
    if selection == "only":
        return ident in ids
    if selection == "except":
        return ident not in ids
    return False


def find_table(source: str, header: tuple[str, ...]) -> tuple[list[str], list[tuple[int, list[str]]]] | None:
    """The first table (outside fenced code) whose header row starts with ``header``.

    Returns the header cells and the data rows as (1-based line, cells).
    """
    lines = source.split("\n")
    in_fence = False
    for index, line in enumerate(lines):
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence or not line.strip().startswith("|"):
            continue
        following = lines[index + 1] if index + 1 < len(lines) else ""
        if not TABLE_SEP_RE.match(following):
            continue
        cells = [line.strip()[a:b].strip() for a, b in split_cells(line.strip())]
        if tuple(cells[: len(header)]) != header:
            continue
        rows = []
        for offset, row in enumerate(lines[index + 2 :], start=index + 3):
            if not row.strip().startswith("|"):
                break
            rows.append((offset, [row.strip()[a:b].strip() for a, b in split_cells(row.strip())]))
        return cells, rows
    return None


def code_list(cell: str) -> tuple[list[str], str]:
    """The code-span entries of a cell and the text left over besides separators."""
    codes = [c.strip() for c in CODE_SPAN_TEXT_RE.findall(cell)]
    rest = CODE_SPAN_TEXT_RE.sub("", cell)
    rest = re.sub(r"[,\s]|\band\b|—", "", rest)
    return codes, rest


def parse_roles(protocol_source: str, findings: list[Finding]) -> dict[str, Role]:
    table = find_table(protocol_source, ROLE_HEADER)
    roles: dict[str, Role] = {}
    if table is None:
        findings.append(Finding(PROTOCOL, 1, "no role table (| Code | Role | … |) in §21.1"))
        return roles
    header, rows = table
    includes_col = header.index("Includes") if "Includes" in header else None
    for line, cells in rows:
        codes, rest = code_list(cells[0])
        if len(codes) != 1 or rest or not re.fullmatch(r"[a-z][a-z-]*", codes[0]):
            findings.append(Finding(PROTOCOL, line, f"role table: the code cell {cells[0]!r} is not one lowercase code in a code span"))
            continue
        code = codes[0]
        if code in (ROLE_INDEPENDENT, REFERENCE_ONLY) or code in roles:
            findings.append(Finding(PROTOCOL, line, f"role table: code `{code}` is reserved or defined twice"))
            continue
        includes: list[str] = []
        if includes_col is not None and includes_col < len(cells):
            includes, rest = code_list(cells[includes_col])
            if rest:
                findings.append(Finding(PROTOCOL, line, f"role table: the Includes cell of `{code}` holds text other than role codes"))
        roles[code] = Role(code, strip_inline(cells[1]) if len(cells) > 1 else "", includes, line)
    for role in roles.values():
        for included in role.includes:
            if included not in roles:
                findings.append(Finding(PROTOCOL, role.line, f"role table: `{role.code}` includes the unknown role `{included}`"))
    for role in roles.values():
        # A role that reaches itself through its includes is a cycle.
        stack, seen = list(role.includes), set()
        while stack:
            current = stack.pop()
            if current == role.code:
                findings.append(Finding(PROTOCOL, role.line, f"role table: `{role.code}` includes itself through a cycle"))
                break
            if current in seen or current not in roles:
                continue
            seen.add(current)
            stack.extend(roles[current].includes)
    return roles


def parse_assignment(protocol_source: str, model: RoleModel, active: dict[str, "Requirement"],
                     retired: dict[str, str], findings: list[Finding]) -> None:
    table = find_table(protocol_source, ASSIGNMENT_HEADER)
    if table is None:
        findings.append(Finding(PROTOCOL, 1, "no role assignment table (| Identifiers | Roles | … |) in §21.4"))
        return
    _, rows = table
    known = set(active) | set(retired)
    rows_of: dict[str, int] = {}
    for line, cells in rows:
        if len(cells) < 2:
            findings.append(Finding(PROTOCOL, line, "assignment table: a row needs an Identifiers and a Roles cell"))
            continue
        codes, rest = code_list(cells[1])
        if rest or not codes:
            findings.append(Finding(PROTOCOL, line, f"assignment table: the Roles cell {cells[1]!r} is not a list of role codes in code spans"))
            continue
        if ROLE_INDEPENDENT in codes and len(codes) > 1:
            findings.append(Finding(PROTOCOL, line, f"assignment table: `{ROLE_INDEPENDENT}` is combined with a role"))
            continue
        bad = [c for c in codes if c != ROLE_INDEPENDENT and c not in model.roles]
        if bad:
            findings.append(Finding(PROTOCOL, line, f"assignment table: unknown role code(s) {', '.join(bad)}"))
            continue
        if len(set(codes)) != len(codes):
            findings.append(Finding(PROTOCOL, line, "assignment table: a role code is repeated in one row"))
        items = list(IDENT_ITEM_RE.finditer(cells[0]))
        leftover = re.sub(r"[,\s]|\band\b", "", IDENT_ITEM_RE.sub("", cells[0]))
        if not items or leftover:
            findings.append(Finding(PROTOCOL, line, f"assignment table: the Identifiers cell {cells[0]!r} is not a list of identifiers and ranges in code spans"))
            continue
        for item in items:
            first, area, number = item.group(1), item.group(2), int(item.group(3))
            last = item.group(4) or first
            last_area, last_number = (item.group(5), int(item.group(6))) if item.group(4) else (area, number)
            if last_area != area or last_number < number:
                findings.append(Finding(PROTOCOL, line, f"assignment table: {first}–{last} is not an ascending range of one area"))
                continue
            for endpoint in {first, last}:
                if endpoint not in known:
                    findings.append(Finding(PROTOCOL, line, f"assignment table: {endpoint} is neither tagged nor retired"))
            for value in range(number, last_number + 1):
                ident = f"TRZ-{area}-{value:03d}"
                if ident not in active:
                    continue
                if ident in rows_of:
                    findings.append(Finding(PROTOCOL, line, f"assignment table: {ident} is assigned again (first in the row at line {rows_of[ident]})"))
                    continue
                rows_of[ident] = line
                model.assigned[ident] = codes
    for ident, req in active.items():
        if ident not in model.assigned:
            findings.append(Finding(req.doc, req.line, f"{ident} belongs to no conformance role and is not marked {ROLE_INDEPENDENT}: add it to the assignment table of PROTOCOL.md §21.4"))
    for code in model.roles:
        if not model.identifiers_of(code):
            findings.append(Finding(PROTOCOL, model.roles[code].line, f"role `{code}` has no assigned identifier"))


def load_fixtures(repo_root: Path) -> dict[str, dict]:
    """The fixtures of the v1 set by id; an unreadable fixture is the validator's finding."""
    fixtures: dict[str, dict] = {}
    for path in sorted((repo_root / FIXTURES_DIR).glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and isinstance(data.get("id"), str):
            fixtures[data["id"]] = data
    return fixtures


def parse_fixture_roles(source: str, model: RoleModel, fixtures: dict[str, dict], findings: list[Finding]) -> None:
    """Every (category, shape) of the fixtures is selected for its roles or marked reference."""
    table = find_table(source, FIXTURE_ROLE_HEADER)
    if table is None:
        findings.append(Finding(CONFORMANCE, 1, "no fixtures-per-role table (| Category | Shape | Role | Selection |)"))
        return
    _, rows = table
    present: dict[tuple[str, str], list[str]] = {}
    for ident, fixture in fixtures.items():
        present.setdefault(fixture_key(fixture), []).append(ident)
    for line, cells in rows:
        if len(cells) < 4:
            findings.append(Finding(CONFORMANCE, line, "fixtures per role: a row needs a Category, a Shape, a Role and a Selection cell"))
            continue
        category, _ = code_list(cells[0])
        shape_codes, _ = code_list(cells[1])
        roles, rest = code_list(cells[2])
        shape = shape_codes[0] if shape_codes else strip_inline(cells[1])
        if len(category) != 1 or (not shape_codes and shape != NO_SHAPE) or len(roles) != 1 or rest:
            findings.append(Finding(CONFORMANCE, line, "fixtures per role: Category, Shape and Role are one code span each (Shape `—` when the fixtures have none)"))
            continue
        key, role = (category[0], shape), roles[0]
        if role != REFERENCE_ONLY and role not in model.roles:
            findings.append(Finding(CONFORMANCE, line, f"fixtures per role: unknown role `{role}`"))
            continue
        if key not in present:
            findings.append(Finding(CONFORMANCE, line, f"fixtures per role: no fixture has category `{key[0]}` and shape `{key[1]}`"))
            continue
        selection_text = strip_inline(CODE_SPAN_TEXT_RE.sub("", cells[3])).strip(" .:,").lower()
        ids = [c for c in CODE_SPAN_TEXT_RE.findall(cells[3])]
        if selection_text not in SELECTIONS or (selection_text in ("only", "except")) != bool(ids):
            findings.append(Finding(CONFORMANCE, line, f"fixtures per role: selection {cells[3]!r} is not one of: {', '.join(SELECTIONS)} (only/except name fixture ids)"))
            continue
        for ident in ids:
            if ident not in present[key]:
                findings.append(Finding(CONFORMANCE, line, f"fixtures per role: `{ident}` is not a fixture of category `{key[0]}` and shape `{key[1]}`"))
        rules = model.fixture_rules.setdefault(key, {})
        if role in rules:
            findings.append(Finding(CONFORMANCE, line, f"fixtures per role: `{role}` has two rows for `{key[0]}` / `{key[1]}`"))
            continue
        rules[role] = (selection_text, ids)
    for key in sorted(present):
        rules = model.fixture_rules.get(key)
        if not rules:
            findings.append(Finding(CONFORMANCE, 1, f"fixtures of category `{key[0]}` and shape `{key[1]}` are selected for no role and not marked `{REFERENCE_ONLY}` in the fixtures-per-role table"))
        elif REFERENCE_ONLY in rules and len(rules) > 1:
            findings.append(Finding(CONFORMANCE, 1, f"fixtures of category `{key[0]}` and shape `{key[1]}` are marked `{REFERENCE_ONLY}` and also selected for a role"))


def check_roles(repo_root: Path, requirements: list["Requirement"], retired: dict[str, str]) -> tuple[RoleModel, list[Finding]]:
    findings: list[Finding] = []
    model = RoleModel()
    protocol_source = (repo_root / PROTOCOL).read_text(encoding="utf-8")
    model.roles = parse_roles(protocol_source, findings)
    active = {req.ident: req for req in requirements}
    parse_assignment(protocol_source, model, active, retired, findings)
    conformance_path = repo_root / CONFORMANCE
    if conformance_path.exists():
        parse_fixture_roles(conformance_path.read_text(encoding="utf-8"), model, load_fixtures(repo_root), findings)
    else:
        findings.append(Finding(CONFORMANCE, 1, "file is missing"))
    return model, findings


def roles_cell(codes: list[str] | None) -> str:
    if not codes:
        return "?"
    return ", ".join(f"`{c}`" for c in codes)


def render_index(requirements: list[Requirement], areas: dict[str, str], model: RoleModel | None = None) -> str:
    model = model or RoleModel()
    order = {code: position for position, code in enumerate(areas)}
    links = {PROTOCOL: "PROTOCOL.md", SCHEMAS: "../event-schemas.md", HTTP_BINDING: "HTTP-BINDING.md"}
    names = {PROTOCOL: "PROTOCOL.md", SCHEMAS: "event-schemas.md", HTTP_BINDING: "HTTP-BINDING.md"}
    by_area: dict[str, list[Requirement]] = {}
    for req in requirements:
        by_area.setdefault(req.area, []).append(req)
    out = [GENERATED_BEGIN, ""]
    out.append(f"{len(requirements)} identifiers in {len(by_area)} areas.")
    if model.roles:
        independent = sum(1 for codes in model.assigned.values() if codes == [ROLE_INDEPENDENT])
        out += ["", "### Identifiers per role", ""]
        out.append(
            "A claim of a role satisfies the identifiers assigned to it and to every role it "
            "includes ([PROTOCOL.md §21](PROTOCOL.md)). The count below is that total."
        )
        out += ["", "| Role | Code | Includes | Identifiers |", "|---|---|---|---|"]
        for code, role in model.roles.items():
            includes = ", ".join(f"`{c}`" for c in role.includes) or "—"
            out.append(f"| {role.name} | `{code}` | {includes} | {len(model.identifiers_of(code))} |")
        out += ["", f"{independent} identifiers are `{ROLE_INDEPENDENT}`."]
    for area in sorted(by_area, key=lambda a: (order.get(a, len(order)), a)):
        rows = sorted(by_area[area], key=lambda r: r.number)
        out += ["", f"### {area} — {areas.get(area, '?')}", ""]
        out += ["| Identifier | Source | Kind | Roles | Summary |", "|---|---|---|---|---|"]
        for req in rows:
            source = f"[{names[req.doc]}]({links[req.doc]}) {req.section}"
            out.append(f"| `{req.ident}` | {source} | {req.kind} | {roles_cell(model.assigned.get(req.ident))} | {req.summary} |")
    out += ["", GENERATED_END]
    return "\n".join(out)


def splice_index(index_source: str, generated: str) -> str:
    begin = index_source.find(GENERATED_BEGIN)
    end = index_source.find(GENERATED_END)
    if begin < 0 or end < 0:
        raise ValueError(f"{INDEX} lacks the generated-section marker lines")
    return index_source[:begin] + generated + index_source[end + len(GENERATED_END) :]


def collect(repo_root: Path) -> tuple[list[Requirement], list[Finding], dict[str, str]]:
    protocol_source = (repo_root / PROTOCOL).read_text(encoding="utf-8")
    areas = parse_areas(protocol_source)
    requirements: list[Requirement] = []
    findings: list[Finding] = []
    if not areas:
        findings.append(Finding(PROTOCOL, 1, "no area table (| Area | Topic | … |) in §1.3"))
    for doc, mode in DOCUMENTS:
        source = protocol_source if doc == PROTOCOL else (repo_root / doc).read_text(encoding="utf-8")
        reqs, found = lint_document(doc, mode, source)
        requirements += reqs
        findings += found
    seen: dict[str, Requirement] = {}
    for req in requirements:
        if req.ident in seen:
            first = seen[req.ident]
            findings.append(Finding(req.doc, req.line, f"duplicate identifier {req.ident} (first at {first.doc}:{first.line})"))
        else:
            seen[req.ident] = req
        if areas and req.area not in areas:
            findings.append(Finding(req.doc, req.line, f"{req.ident}: unknown area {req.area!r} (PROTOCOL.md §1.3)"))
    unique = list(seen.values())
    return unique, findings, areas


def base_index(repo_root: Path, base_ref: str) -> str | None:
    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", "-C", str(repo_root), *args], check=False, capture_output=True, text=True)

    if not base_ref or git("rev-parse", "--verify", "--quiet", f"{base_ref}^{{commit}}").returncode != 0:
        return None
    shown = git("show", f"{base_ref}:{INDEX}")
    return shown.stdout if shown.returncode == 0 else None


def run(repo_root: Path, write: bool, base_ref: str | None, stdout=sys.stdout, stderr=sys.stderr) -> int:
    requirements, findings, areas = collect(repo_root)
    index_path = repo_root / INDEX
    index_source = index_path.read_text(encoding="utf-8") if index_path.exists() else ""
    if not index_source:
        findings.append(Finding(INDEX, 1, "index file is missing"))
    retired = parse_retired(index_source)
    active = {req.ident for req in requirements}
    for ident in sorted(active & set(retired)):
        findings.append(Finding(INDEX, 1, f"{ident} is listed as retired but still tagged; a retired identifier is never reused"))
    if base_ref is not None:
        previous = base_index(repo_root, base_ref)
        if previous is not None:
            for ident in sorted(parse_retired(previous)):
                if ident in active:
                    findings.append(Finding(INDEX, 1, f"{ident} is retired at {base_ref} and is tagged again; a retired identifier is never reused"))
                elif ident not in retired:
                    findings.append(Finding(INDEX, 1, f"{ident} is retired at {base_ref}; it stays listed under '{RETIRED_HEADING}'"))
            for ident in sorted(indexed_ids(previous)):
                if ident not in active and ident not in retired:
                    findings.append(Finding(INDEX, 1, f"{ident} is indexed at {base_ref} but neither tagged nor retired; list it under '{RETIRED_HEADING}'"))
    model, role_findings = check_roles(repo_root, requirements, retired)
    findings += role_findings
    generated = render_index(requirements, areas, model) if areas else ""
    if index_source and generated:
        try:
            wanted = splice_index(index_source, generated)
        except ValueError as error:
            findings.append(Finding(INDEX, 1, str(error)))
            wanted = index_source
        if write and not findings:
            if wanted != index_source:
                index_path.write_text(wanted, encoding="utf-8")
                print(f"requirement_ids: wrote {INDEX} ({len(requirements)} identifiers)", file=stdout)
        elif not write and wanted != index_source:
            findings.append(Finding(INDEX, 1, "index is out of date with the tags; run `make requirements-index`"))
    for finding in findings:
        print(f"requirement_ids: {finding}", file=stderr)
    if findings:
        print(f"requirement_ids: FAIL ({len(findings)} finding(s))", file=stderr)
        return 1
    print(f"requirement_ids: OK ({len(requirements)} identifiers)", file=stdout)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true", help="lint the tags and fail on a stale index")
    action.add_argument("--write", action="store_true", help="lint the tags and regenerate the index")
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--base", default=None, help="base ref whose index the change must not drop identifiers from")
    args = parser.parse_args(argv)
    base_ref = args.base or os.environ.get("CI_MERGE_REQUEST_DIFF_BASE_SHA") or DEFAULT_BASE_REF
    return run(args.repo_root.resolve(), args.write, base_ref)


if __name__ == "__main__":
    sys.exit(main())

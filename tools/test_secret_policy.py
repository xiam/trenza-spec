"""The scanner exceptions name only public values, and the register approves them."""

from __future__ import annotations

import hashlib
import re
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
POLICY = tomllib.loads((REPO_ROOT / ".gitleaks.toml").read_text(encoding="utf-8"))
# The members that hold public key material, and the author of an event.
PUBLIC_MEMBER = re.compile(
    r'"(?:key_id|next_key_id|public_key|broker_key|tls_key|first_author)": "([^"]+)"')


# An ordinary word in a tool that the rule reads as a value.
WORDS = {"^es256_candidate$"}


def listed() -> list[str]:
    expressions = POLICY["rules"][0]["allowlist"]["regexes"]
    assert WORDS <= set(expressions)
    return [e for e in expressions if e not in WORDS]


def test_the_policy_keeps_the_default_rules_and_has_no_global_exception():
    assert POLICY["extend"] == {"useDefault": True}
    assert "allowlist" not in POLICY
    assert [rule["id"] for rule in POLICY["rules"]] == ["generic-api-key"]
    assert set(POLICY["rules"][0]["allowlist"]) == {"description", "regexes"}


# The scanner reads a large file in parts and can cut a value at the end of a part.
# A key or a key_id is accepted complete, or as a beginning of at least 12 characters.
SHORTEST = 12
FIXTURES = REPO_ROOT / "conformance" / "fixtures"


def pattern(value: str) -> str:
    """The one expression that accepts `value` and its beginnings, and nothing else."""
    rest = value[SHORTEST:]
    return "^" + value[:SHORTEST] + "".join("(?:" + c for c in rest) + ")?" * len(rest) + "$"


def values() -> dict[str, str]:
    """Each listed value, with its expression."""
    return {re.sub(r"\(\?:|\)\?", "", e)[1:-1]: e for e in listed()}


def test_each_exception_is_one_value_and_its_beginnings():
    assert len(values()) == len(listed())
    for value, expression in values().items():
        assert re.fullmatch(r"[A-Za-z0-9_-]{26,87}", value), value
        if re.fullmatch(r"[0-9A-Z]{26}", value):  # a ULID, accepted only complete
            assert expression == f"^{value}$"
        else:
            assert expression == pattern(value)


def test_an_exception_refuses_every_other_text():
    for value, expression in values().items():
        shortest = len(value) if expression == f"^{value}$" else SHORTEST
        accepted = [n for n in range(len(value) + 1) if re.search(expression, value[:n])]
        assert accepted == list(range(shortest, len(value) + 1)), value
        assert not re.search(expression, value + "A")
        assert not re.search(expression, "A" + value)
        for n in range(shortest):
            other = "A" if value[n] != "A" else "B"
            assert not re.search(expression, value[:n] + other + value[n + 1:])
        assert not re.search(expression, value[:-1] + "~")


def public_values(path: Path) -> set[str]:
    return set(PUBLIC_MEMBER.findall(path.read_text(encoding="utf-8")))


def test_each_value_is_public_material_of_a_fixture():
    public = set().union(*(public_values(p) for p in FIXTURES.glob("*.json")))
    assert set(values()) <= public


def test_the_register_approves_exactly_this_policy():
    register = REPO_ROOT / "docs" / "repository-exceptions.md"
    digest = hashlib.sha256((REPO_ROOT / ".gitleaks.toml").read_bytes()).hexdigest()
    assert digest in register.read_text(encoding="utf-8")


def test_the_register_names_the_exact_publish_gate_files():
    register = (REPO_ROOT / "docs" / "repository-exceptions.md").read_text(encoding="utf-8")
    for name in (".github/publish-policy/policy_gate.py",
                 ".github/workflows/publish-policy-gate.yml"):
        digest = hashlib.sha256((REPO_ROOT / name).read_bytes()).hexdigest()
        assert f"`{name}`, `{digest}`" in register


def test_each_entry_has_a_direct_link_to_its_approval():
    if not (REPO_ROOT / "docs" / "internal").is_dir():
        return  # the public copy holds no internal documents
    register = (REPO_ROOT / "docs" / "repository-exceptions.md").read_text(encoding="utf-8")
    links = (REPO_ROOT / "docs" / "internal" / "exception-approvals.md").read_text(encoding="utf-8")
    entries = re.findall(r"^## (TRZ-EXC-\d+):.*?note (\d+)", register, re.M | re.S)
    assert len(entries) == register.count("\n## TRZ-EXC-")
    for entry, note in entries:
        assert re.search(rf"^\| {entry} \| .*#note_{note}\)", links, re.M), entry

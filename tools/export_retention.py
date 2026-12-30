"""Recompute the export-retention and remote-pin-kind traces.

Two fixture shapes, both ``"category": "federated-replay"``, are recomputed
here rather than trusted (``docs/conformance.md`` §7b):

``"shape": "export-retention-trace"`` — the export retention control plane of
REFERENCE.md §13.1, §14.2, §14.6 and §17.6. A fixture states the initial
``exporter`` and/or ``receiver`` state and an ordered list of ``steps``; every
step states its ``outcome`` and may state an ``after`` view, and this module
recomputes both from the rules of REFERENCE.md §14.6:

- exporter steps: ``sweep`` (delete eligibility, maximal contiguous runs, the
  batch bound, trim intents), ``publish`` (the emitter's signed ``trim``
  control, idempotent by ``control_id``), ``delete`` (only a published
  intent's positions), ``crash_restart`` (the recovery each intent needs),
  ``mark`` (the §14.2 export fence), ``progress`` (the verification order of a
  ``progress`` control), ``pair_peer`` / ``remove_peer``, ``recreate``;
- receiver steps: ``control`` (the control reader's verification and storage),
  ``message`` (finalization, hole detection and coverage, and — in a trace
  that sets ``authenticate_records`` — the authentication of every
  record against the attestations finalized from its origin), ``tick``
  (``control_lag_horizon``), ``accept_gap`` (hole-restricted, contiguity-
  checked, forward-only, idempotent acceptance), ``repair``, ``restart``;
- ``permission``: one publish or JetStream API request against the §17.6
  grant rows, instantiated with ``tok``.

``"shape": "remote-pin-copy"`` — the ``actor_kind`` of a remote pin copy
is SQL NULL when ``home_domain`` is another domain (``unknown`` is only its
display label), the publishing broker's envelope kind is never copied, local
enrollment-kind validation is unchanged, and a federated record is never
kind-checked against a remote copy.

Signatures are symbolic: a control's ``sig`` is ``{"key_id": <the signer's
content-derived §17.2.4 key_id>, "digest": "sha256:<hex>"}`` where the digest
is over the JCS form of the object without ``sig`` — for a control and for the
``authority.attestation`` artifact it carries alike. A control's signer is
authenticated by REFERENCE.md §14.6 rule S (``Authority.signer_ok``): through the carried
attestation, verified against the paired domain's pinned authority keys and
effective at the control's ``issued_at``. A digest that does not match the
members is a forged object.

An ordinary record's ``broker_sig`` is symbolic the same way, over the JCS form
of its origin facts ``{origin_domain, origin_seq, broker_time}``; in a trace that
sets ``receiver.authenticate_records`` it is authenticated (``Receiver.message``)
against the attestation set the receiver has FINALIZED from that record's origin
— the origin's own exported ``authority.attestation`` records, which are
permanent in every export stream that carries them — judged at the
record's ``broker_time``, before any cursor or checkpoint advance. The model
``specs/ExportRetention.tla`` checks the retention rules within its finite
bounds and has no signatures. This module checks authentication only for the
fixture traces, with the symbolic signatures above. ``check-signatures``
exercises the real algorithm profiles of §17.2.4.
"""

from __future__ import annotations

import base64
import copy
import datetime
import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import key_profiles as KP  # noqa: E402  (stdlib-only)

EXPORT_TRACE_SHAPE = "export-retention-trace"
REMOTE_PIN_SHAPE = "remote-pin-copy"

ULID_RE = re.compile(r"^[0-7][0-9A-HJKMNP-TV-Z]{25}$")
KEY_ID_RE = re.compile(r"^[A-Za-z0-9_-]{42}[AEIMQUYcgkosw048]$")   # canonical b64u of 32 bytes
RFC3339_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$")

CONTROL_KEYS = {"v", "kind", "exporter_domain", "exporter_broker_id", "export_stream",
                "export_stream_incarnation", "control_id", "issued_at", "attestation", "body",
                "sig"}
CONTROL_REQUIRED = CONTROL_KEYS - {"export_stream_incarnation"}
TRIM_BODY_KEYS = {"export_from", "export_to", "positions"}
POSITION_KEYS = {"export_seq", "origin_domain", "origin_seq"}
PROGRESS_BODY_KEYS = {"receiver_domain", "receiver_broker_id", "pairing_id",
                      "export_seq_floor", "src_seq", "finalized_at"}
ATTEST_KEYS = {"broker_id", "broker_key", "domain", "not_before", "valid_until", "sig"}
REVOKE_KEYS = {"broker_id", "revoked", "sig"}
KEY_RECORD_KEYS = {"alg", "key_id", "public_key"}
EPOCH = datetime.datetime(2026, 10, 9, tzinfo=datetime.timezone.utc)
SIG_KEYS = {"key_id", "digest"}

# Rule E: an exported identity.revision (`pin`) and an
# exported authority.attestation (`attestation`, every form) are permanent for the
# life of the incarnation; every other kind is a body record.
PERMANENT_KINDS = {"pin", "attestation"}
RECORD_KINDS = {"body"} | PERMANENT_KINDS
RECORD_SIG_FACTS = ("origin_domain", "origin_seq", "broker_time")
EXPORT_STATES = {"pending", "exported"}
DEFAULT_CONFIG = {"peer_gap_horizon": 604800, "control_lag_horizon": 3600,
                  "export_trim_batch": 1000}

EXPORTER_STEPS = {"sweep", "publish", "delete", "crash_restart", "mark", "progress", "pair_peer",
                  "remove_peer", "recreate"}
RECEIVER_STEPS = {"control", "message", "tick", "accept_gap", "repair", "restart", "authority"}
STEP_KINDS = EXPORTER_STEPS | RECEIVER_STEPS | {"permission"}

REFUSED_RESULTS = {"refused", "rejected", "ignored"}


def tok(value: str) -> str:
    """REFERENCE.md §6.4: unpadded lowercase RFC 4648 base32 of the UTF-8 bytes."""
    return base64.b32encode(value.encode("utf-8")).decode("ascii").rstrip("=").lower()


def export_stream_of(domain: str) -> str:
    return f"trenza_fed_{tok(domain)}"


def is_ulid(value) -> bool:
    return isinstance(value, str) and bool(ULID_RE.fullmatch(value))


def is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def control_digest(control: dict, jcs) -> str:
    unsigned = {k: v for k, v in control.items() if k != "sig"}
    return "sha256:" + hashlib.sha256(jcs(unsigned)).hexdigest()


def signed_by(control: dict, key: str, jcs) -> bool:
    """The symbolic signature check: the stated key is `key` — a content-derived
    §17.2.4 `key_id` (43 base64url characters, 32 bytes) — and the digest covers
    exactly the members the control carries (every one of them)."""
    sig = control.get("sig")
    return (isinstance(sig, dict) and set(sig) == SIG_KEYS and isinstance(key, str)
            and KEY_ID_RE.fullmatch(key) is not None and sig.get("key_id") == key
            and sig.get("digest") == control_digest(control, jcs))


def control_shape_ok(c, kind: str) -> bool:
    """The closed `fed-control/v1` structure (REFERENCE.md §14.6 rule C), checked before
    any authority or state is consulted: `v` the integer 1 (a JSON boolean is not
    an integer), the named `kind`, a ULID `control_id` and broker id, string
    domain and stream, a ULID incarnation when present (its ABSENCE is
    `control_unauthorized`, not malformed), the `sig` container, and the kind's
    closed body with typed members."""
    if not isinstance(c, dict) or set(c) - CONTROL_KEYS or not CONTROL_REQUIRED <= set(c):
        return False
    if not (is_int(c["v"]) and c["v"] == 1 and c["kind"] == kind and is_ulid(c["control_id"])
            and is_ulid(c["exporter_broker_id"]) and isinstance(c["exporter_domain"], str)
            and isinstance(c["export_stream"], str) and isinstance(c["sig"], dict)
            and instant(c["issued_at"]) is not None and isinstance(c["attestation"], dict)):
        return False
    if "export_stream_incarnation" in c and not is_ulid(c["export_stream_incarnation"]):
        return False
    body = c["body"]
    if kind == "trim":
        return map_ok(body)
    return (isinstance(body, dict) and set(body) == PROGRESS_BODY_KEYS
            and isinstance(body["receiver_domain"], str) and is_ulid(body["receiver_broker_id"])
            and is_ulid(body["pairing_id"])
            and is_int(body["export_seq_floor"]) and body["export_seq_floor"] >= 0
            and is_int(body["src_seq"]) and body["src_seq"] >= 0
            and isinstance(body["finalized_at"], str)
            and RFC3339_RE.fullmatch(body["finalized_at"]) is not None)


def map_ok(body) -> bool:
    """A trim's map: one entry per position, contiguous over [export_from,
    export_to], integer (never boolean) positions and origin sequences, strictly
    ascending per origin."""
    if not isinstance(body, dict) or set(body) != TRIM_BODY_KEYS:
        return False
    f, t, pos = body.get("export_from"), body.get("export_to"), body.get("positions")
    if not (is_int(f) and is_int(t) and 1 <= f <= t and isinstance(pos, list)):
        return False
    if len(pos) != t - f + 1:
        return False
    last = {}
    for i, p in enumerate(pos):
        if not (isinstance(p, dict) and set(p) == POSITION_KEYS and is_int(p.get("export_seq"))
                and p["export_seq"] == f + i and isinstance(p.get("origin_domain"), str)
                and is_int(p.get("origin_seq")) and p["origin_seq"] >= 1):
            return False
        o = p["origin_domain"]
        if o in last and p["origin_seq"] <= last[o]:
            return False
        last[o] = p["origin_seq"]
    return True


def instant(value):
    """An RFC 3339 instant as an aware datetime, or None."""
    if not (isinstance(value, str) and RFC3339_RE.fullmatch(value)):
        return None
    try:
        return datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def at_seconds(seconds: int) -> str:
    """The abstract integer clock of a trace as an RFC 3339 instant."""
    return (EPOCH + datetime.timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


def artifact_signed(artifact: dict, keys, jcs) -> bool:
    """A portable authority artifact (an attestation or its revocation form)
    whose symbolic inner `sig` verifies against one of the domain's pinned
    authority keys (its root chain, §17.2.3)."""
    sig = artifact.get("sig")
    return (isinstance(sig, dict) and set(sig) == SIG_KEYS and sig.get("key_id") in keys
            and sig.get("digest") == control_digest(artifact, jcs))


class Authority:
    """What a domain knows about a PAIRED domain's authority (§17.2.3): its
    pinned authority keys (the root chain established at pairing) and the
    attestation artifacts it has learned from that domain's replicated
    `authority.attestation` events — attesting forms and revocation forms."""

    def __init__(self, spec, jcs, errs, where):
        spec = spec if isinstance(spec, dict) else {}
        self.jcs = jcs
        self.domain = spec.get("domain")
        self.keys = list(spec.get("authority_keys") or [])
        self.attestations = []
        self.revoked = set()
        self.learned = []          # every artifact learned, in order (the durable trust state)
        if not (isinstance(self.domain, str) and self.keys
                and all(isinstance(k, str) and KEY_ID_RE.fullmatch(k) for k in self.keys)):
            errs.append(f"{where}: authority needs the paired domain and its pinned authority "
                        "key ids (content-derived, §17.2.4)")
        for a in spec.get("known", []):
            if self.learn(a) is not True:
                errs.append(f"{where}: a known authority artifact does not verify: {a!r}")

    def revocation_ok(self, a) -> bool:
        return (isinstance(a, dict) and set(a) == REVOKE_KEYS and a.get("revoked") is True
                and is_ulid(a.get("broker_id")) and artifact_signed(a, self.keys, self.jcs))

    def verifies(self, a) -> bool:
        """An authority artifact of this domain — attesting or revoking form —
        that verifies against its pinned authority keys."""
        return self.revocation_ok(a) or self.attestation_ok(a)

    def learn(self, a) -> bool:
        if not self.verifies(a):
            return False
        self._apply(a)
        self.learned.append(a)
        return True

    def _apply(self, a) -> None:
        if self.revocation_ok(a):
            self.revoked.add(a["broker_id"])
        elif all(self.jcs(x) != self.jcs(a) for x in self.attestations):
            self.attestations.append(a)

    def rebuild(self) -> None:
        """Restart: the trust state is rebuilt from what was durably learned —
        the attestations and revocations finalized (or learned) before the
        crash survive it."""
        self.attestations, self.revoked = [], set()
        for a in self.learned:
            self._apply(a)

    def effective(self, broker_id: str, t, carried=None):
        """PROTOCOL §17.2.3's deterministic selection at instant `t` over every
        attestation of `broker_id` known here (plus a carried one): none after a
        revocation form (broker-wide, at every instant); otherwise the candidates
        activated at `t`, the greatest `not_before` wins, and two DIFFERENT
        attestations sharing it leave the broker with none (fail closed).
        Replaying the identical artifact is not a tie."""
        if broker_id in self.revoked:
            return None
        cands = {}
        for x in self.attestations + ([carried] if carried is not None else []):
            if x["broker_id"] == broker_id and instant(x["not_before"]) <= t:
                cands[self.jcs(x)] = x
        if not cands:
            return None
        latest = max(instant(x["not_before"]) for x in cands.values())
        current = [x for x in cands.values() if instant(x["not_before"]) == latest]
        return current[0] if len(current) == 1 else None

    def record_signer(self, key_id, t):
        """The broker of this domain whose effective, unexpired attestation at `t`
        attests `key_id`, judged over the attestations learned here ONLY — an
        ordinary record carries no artifact. None when no broker holds
        authority for that key at `t`."""
        for b in sorted({x["broker_id"] for x in self.attestations}):
            eff = self.effective(b, t)
            if eff is not None and eff["broker_key"]["key_id"] == key_id \
                    and t <= instant(eff["valid_until"]):
                return b
        return None

    def attestation_ok(self, a) -> bool:
        if not (isinstance(a, dict) and set(a) == ATTEST_KEYS and is_ulid(a.get("broker_id"))
                and a.get("domain") == self.domain and isinstance(a.get("broker_key"), dict)
                and set(a["broker_key"]) == KEY_RECORD_KEYS
                and instant(a.get("not_before")) is not None
                and instant(a.get("valid_until")) is not None):
            return False
        k = a["broker_key"]
        if not (isinstance(k.get("alg"), str) and isinstance(k.get("public_key"), str)
                and k.get("key_id") == KP.key_id_of(k["alg"], k["public_key"])):
            return False
        return artifact_signed(a, self.keys, self.jcs)

    def signer_ok(self, c: dict, broker_id: str) -> bool:
        """The control's signer is broker `broker_id` of this domain, holding
        authority at the control's own instant `issued_at` (§17.2.3): the
        presented attestation verifies against the pinned authority, names this
        domain and broker, is the EFFECTIVE one at `issued_at` (activated, not
        superseded by a later-activated attestation the domain has learned, not
        expired — `not_before <= issued_at <= valid_until`), the broker has no
        revocation form, and the control's `sig` is by that attestation's
        `broker_key`. Old evidence therefore verifies after a key rotation (the
        older attestation was effective at its instant) and never after a
        revocation, and an obsolete key cannot sign a control dated after the
        attestation that superseded it."""
        a, t = c.get("attestation"), instant(c.get("issued_at"))
        if t is None or not self.attestation_ok(a) or a["broker_id"] != broker_id \
                or broker_id in self.revoked:
            return False
        if not (instant(a["not_before"]) <= t <= instant(a["valid_until"])):
            return False
        # the deterministic selection over everything known about the broker plus
        # the carried artifact; the carried one must be the winner
        current = self.effective(broker_id, t, carried=a)
        if current is None or self.jcs(current) != self.jcs(a):
            return False
        return signed_by(c, a["broker_key"]["key_id"], self.jcs)


# --- §17.6 grants -------------------------------------------------------------------

def subject_matches(pattern: str, subject: str) -> bool:
    """NATS subject matching: `*` is exactly one whole token, `>` the tail."""
    pt, st = pattern.split("."), subject.split(".")
    for i, p in enumerate(pt):
        if p == ">":
            return len(st) > i
        if i >= len(st):
            return False
        if p != "*" and p != st[i]:
            return False
    return len(pt) == len(st)


def grant_rows(this_domain: str, peers: list[str], sources: list[str]) -> dict:
    """The §17.6 publish grants the control plane needs, per role, for the
    domain `this_domain` with its paired downstream `peers` (domains that source
    its export) and its configured `sources` (exporters it sources from). The
    rows are generated per peer / per source because `*` cannot match part of a
    token (§17.6)."""
    t = tok(this_domain)
    emitter = [f"_trenza.fed.{t}.>", f"_trenza.fdl.{t}.ctl",
               f"$JS.API.DIRECT.GET.trenza_fed_{t}", f"$JS.API.DIRECT.GET.trenza_fed_{t}.>"]
    for d in sources:
        emitter.append(f"_trenza.fdl.{tok(d)}.ack.{t}")
    sweep = [f"$JS.API.STREAM.MSG.DELETE.trenza_log", f"$JS.API.STREAM.MSG.DELETE.trenza_fed_{t}"]
    for p in peers:
        sweep += [f"$JS.API.DIRECT.GET.trenza_fedack_{tok(p)}",
                  f"$JS.API.DIRECT.GET.trenza_fedack_{tok(p)}.>"]
    for d in sources:
        sweep.append(f"$JS.API.STREAM.MSG.DELETE.trenza_src_{tok(d)}")
    rows = {"finalizer_emitter": emitter, "retention_sweep": sweep}
    for p in peers:
        # The paired peer's user in this domain's federation account: it may
        # source the export and control streams (consumer creation, not a
        # publish to any data subject) and publish exactly its own ack subject.
        rows[f"peer:{p}"] = [f"_trenza.fdl.{t}.ack.{tok(p)}",
                             f"$JS.API.CONSUMER.CREATE.trenza_fed_{t}.>",
                             f"$JS.API.CONSUMER.CREATE.trenza_fedctl_{t}.>"]
    return rows


def permission_allowed(rows: dict, role: str, subject: str):
    if role not in rows:
        return None
    return any(subject_matches(p, subject) for p in rows[role])


# --- exporter -----------------------------------------------------------------------

class Exporter:
    def __init__(self, spec: dict, config: dict, jcs, errs: list[str]):
        self.jcs = jcs
        self.cfg = config
        self.domain = spec.get("domain")
        self.broker_id = spec.get("broker_id")
        self.key = spec.get("broker_key")
        self.attestation = spec.get("attestation")
        self.stream = export_stream_of(self.domain) if isinstance(self.domain, str) else None
        self.incarnation = spec.get("incarnation")
        self.now = spec.get("now", 0)
        self.records = {}
        self.unplaced = []         # pending rows never published: no export position yet
        self.history = []          # export_locator_history: (incarnation, export_seq, event_id)
        for r in spec.get("records", []):
            if not (isinstance(r, dict) and (is_int(r.get("export_seq")) or (
                        r.get("export_seq") is None and r.get("export_state") == "pending"))
                    and is_ulid(r.get("event_id"))
                    and isinstance(r.get("origin_domain"), str) and is_int(r.get("origin_seq"))
                    and r.get("kind") in RECORD_KINDS and r.get("export_state") in EXPORT_STATES
                    and (r.get("class_expiry") is None or is_int(r.get("class_expiry")))):
                errs.append(f"exporter.records: malformed record {r!r}")
                continue
            if r["export_seq"] is None:
                self.unplaced.append(dict(r))
            else:
                self.records[r["export_seq"]] = dict(r)
        self.last = spec.get("last_export_seq", max(self.records, default=0))
        self.deleted = set(spec.get("deleted", []))
        self.peers = {}
        for name, p in (spec.get("peers") or {}).items():
            self.peers[name] = {"pairing_id": p.get("pairing_id"),
                                "authority": Authority(p.get("authority"), jcs, errs,
                                                       f"exporter.peers.{name}"),
                                "active": p.get("active", True), "ack_floor": p.get("ack_floor", 0)}
        self.intents = []          # [{control_id, positions:[seq], state, deleted:set}]
        self.control_stream = []   # control_ids, publication order
        if not (isinstance(self.domain, str) and is_ulid(self.broker_id) and isinstance(self.key, str)
                and is_ulid(self.incarnation) and is_int(self.now)):
            errs.append("exporter: domain, broker_id (ULID), broker_key, incarnation (ULID) and now "
                        "(integer seconds) are required")

    # delete eligibility (REFERENCE.md §13.1, §14.6 rule E)
    def eligible(self, seq: int) -> bool:
        r = self.records.get(seq)
        if r is None or seq in self.deleted or r["kind"] in PERMANENT_KINDS \
                or r["export_state"] != "exported":
            return False
        if r["class_expiry"] is None or r["class_expiry"] > self.now:
            return False
        if any(seq in i["positions"] and i["state"] in ("intended", "published")
               for i in self.intents):
            return False
        past_horizon = self.now - r["class_expiry"] >= self.cfg["peer_gap_horizon"]
        return all(p["ack_floor"] >= seq or past_horizon for p in self.peers.values() if p["active"])

    def runs(self) -> list[list[int]]:
        out, run = [], []
        for seq in range(1, self.last + 1):
            if self.eligible(seq):
                run.append(seq)
                if len(run) == self.cfg["export_trim_batch"]:
                    out.append(run); run = []
            elif run:
                out.append(run); run = []
        if run:
            out.append(run)
        return out

    def trim_control(self, intent: dict) -> dict:
        pos = intent["positions"]
        body = {"export_from": pos[0], "export_to": pos[-1],
                "positions": [{"export_seq": s, "origin_domain": self.records[s]["origin_domain"],
                               "origin_seq": self.records[s]["origin_seq"]} for s in pos]}
        c = {"v": 1, "kind": "trim", "exporter_domain": self.domain,
             "exporter_broker_id": self.broker_id, "export_stream": self.stream,
             "export_stream_incarnation": self.incarnation, "control_id": intent["control_id"],
             "issued_at": intent["issued_at"], "attestation": self.attestation, "body": body}
        c["sig"] = {"key_id": self.key, "digest": control_digest(c, self.jcs)}
        return c

    def intent(self, control_id):
        return next((i for i in self.intents if i["control_id"] == control_id), None)

    def view(self) -> dict:
        return {"ack_floors": {n: p["ack_floor"] for n, p in self.peers.items()},
                "retained": sorted(s for s in self.records if s not in self.deleted),
                "intents": [{"control_id": i["control_id"], "state": i["state"]} for i in self.intents],
                "control_stream": list(self.control_stream),
                "incarnation": self.incarnation,
                "locators": [{"event_id": self.records[s]["event_id"], "export_seq": s}
                             for s in sorted(self.records)],
                "locator_history": len(self.history)}

    def step(self, step: dict, where: str, errs: list[str]) -> dict:
        kind = step["kind"]
        if "now" in step:
            if not is_int(step["now"]) or step["now"] < self.now:
                errs.append(f"{where}: `now` must be an integer that never goes back")
            else:
                self.now = step["now"]
        if kind == "mark":
            r = self.records.get(step.get("export_seq"))
            if r is None:
                errs.append(f"{where}: mark names no record"); return {}
            r["export_state"] = "exported"
            return {"result": "marked"}
        if kind == "sweep":
            stated = (step.get("outcome") or {}).get("intents", [])
            runs = self.runs()
            if not isinstance(stated, list) or len(stated) != len(runs):
                errs.append(f"{where}: the sweep selects the runs {[[r[0], r[-1]] for r in runs]}, "
                            f"stated {stated!r}")
                return {"intents": stated}
            for run, s in zip(runs, stated):
                if not isinstance(s, dict) or not is_ulid(s.get("control_id")) \
                        or [s.get("export_from"), s.get("export_to")] != [run[0], run[-1]] \
                        or self.intent(s.get("control_id")) is not None:
                    errs.append(f"{where}: intent {s!r} is not the run {[run[0], run[-1]]} with a "
                                "fresh ULID control_id")
                    continue
                self.intents.append({"control_id": s["control_id"], "positions": run,
                                     "state": "intended", "deleted": set()})
            return {"intents": stated}
        if kind == "publish":
            it = self.intent(step.get("control_id"))
            if it is None:
                errs.append(f"{where}: publish names no trim intent"); return {}
            if it.get("issued_at") is None:
                it["issued_at"] = at_seconds(self.now)
            stated_control = step.get("control")
            if stated_control is not None and stated_control != self.trim_control(it):
                errs.append(f"{where}: the published control is not the intent's signed trim "
                            f"(expected {self.trim_control(it)!r})")
            if it["state"] == "abandoned":
                return {"result": "refused", "reason": "intent_abandoned"}
            if it["state"] != "intended":
                return {"result": "dedup"}
            it["state"] = "published"
            self.control_stream.append(it["control_id"])
            return {"result": "published"}
        if kind == "delete":
            it = self.intent(step.get("control_id"))
            positions = step.get("positions")
            if it is None or not isinstance(positions, list):
                errs.append(f"{where}: delete names no trim intent or no positions"); return {}
            if it["state"] == "abandoned":
                return {"result": "refused", "reason": "intent_abandoned"}
            if it["state"] == "intended":
                return {"result": "refused", "reason": "control_not_published"}
            if any(p not in it["positions"] for p in positions):
                errs.append(f"{where}: a delete outside the intent's declared run"); return {}
            for p in positions:
                self.deleted.add(p); it["deleted"].add(p)
            if set(it["positions"]) <= it["deleted"]:
                it["state"] = "deleted"
            return {"result": "deleted"}
        if kind == "crash_restart":
            rec = []
            for it in self.intents:
                if it["state"] == "intended":
                    rec.append({"control_id": it["control_id"], "action": "publish"})
                elif it["state"] == "published":
                    rec.append({"control_id": it["control_id"], "action": "complete_delete"})
            return {"result": "recovered", "recovery": rec}
        if kind == "pair_peer":
            name, start = step.get("peer"), step.get("start")
            if not isinstance(name, str) or start not in {"tail", "history"} \
                    or not is_ulid(step.get("pairing_id")):
                errs.append(f"{where}: pair_peer needs peer, pairing_id (ULID), start tail|history")
                return {}
            if start == "history" and any(i["state"] in ("intended", "published")
                                          for i in self.intents):
                # Rule E: a history baseline is set only when no trim is in flight,
                # so no record it advertises as retained is already being deleted.
                return {"result": "refused", "reason": "trim_outstanding"}
            retained = [s for s in self.records if s not in self.deleted]
            floor = self.last if start == "tail" else (min(retained, default=self.last + 1) - 1)
            self.peers[name] = {"pairing_id": step["pairing_id"],
                                "authority": Authority(step.get("authority"), self.jcs, errs, where),
                                "active": True, "ack_floor": floor}
            return {"result": "paired"}
        if kind == "remove_peer":
            p = self.peers.get(step.get("peer"))
            if p is None:
                errs.append(f"{where}: remove_peer names no peer"); return {}
            p["active"] = False
            return {"result": "removed"}
        if kind == "recreate":
            if not is_ulid(step.get("incarnation")) or step["incarnation"] == self.incarnation:
                errs.append(f"{where}: recreate needs a NEW incarnation ULID"); return {}
            # One transaction (REFERENCE §14.6 rule I): every row's locator moves to
            # export_locator_history, every row — trimmed, exported or pending — is
            # re-queued and re-exported into the NEW stream in acceptance order
            # (the rows hold the envelope bytes), and every live intent of the old
            # incarnation is abandoned: it can never publish or delete again.
            old = self.incarnation
            rows = [self.records[s] for s in sorted(self.records)] + self.unplaced
            for s in sorted(self.records):
                self.history.append((old, s, self.records[s]["event_id"]))
            for it in self.intents:
                if it["state"] in ("intended", "published"):
                    it["state"] = "abandoned"
            self.incarnation = step["incarnation"]
            self.records, self.deleted, self.unplaced = {}, set(), []
            for n, r in enumerate(rows, start=1):
                self.records[n] = dict(r, export_seq=n, export_state="exported")
            self.last = len(rows)
            for name, p in self.peers.items():
                p["pairing_id"] = (step.get("pairing_ids") or {}).get(name)
                p["ack_floor"] = 0
            return {"result": "recreated"}
        if kind == "progress":
            return self.progress(step, where, errs)
        errs.append(f"{where}: {kind!r} is not an exporter step")
        return {}

    def progress(self, step: dict, where: str, errs: list[str]) -> dict:
        """The exporter's verification order for one `progress` control that
        arrived on the ack subject of `subject_peer` (REFERENCE.md §14.6 rule P)."""
        c, peer_name = step.get("control"), step.get("subject_peer")
        peer = self.peers.get(peer_name)
        if peer is None:
            errs.append(f"{where}: subject_peer names no paired peer"); return {}
        if not control_shape_ok(c, "progress"):
            return {"result": "rejected", "reason": "control_malformed"}
        b = c["body"]
        if b["receiver_domain"] != peer_name or peer["authority"].domain != peer_name \
                or not peer["authority"].signer_ok(c, b["receiver_broker_id"]) \
                or c.get("exporter_domain") != self.domain or c.get("export_stream") != self.stream \
                or c.get("exporter_broker_id") != self.broker_id \
                or "export_stream_incarnation" not in c:
            return {"result": "rejected", "reason": "control_unauthorized"}
        if not peer["active"] or b["pairing_id"] != peer["pairing_id"] \
                or c["export_stream_incarnation"] != self.incarnation:
            return {"result": "ignored", "reason": "progress_stale_incarnation"}
        if b["export_seq_floor"] > self.last:
            return {"result": "rejected", "reason": "progress_future_floor"}
        if b["export_seq_floor"] <= peer["ack_floor"]:
            return {"result": "ignored", "reason": "progress_stale_floor"}
        peer["ack_floor"] = b["export_seq_floor"]
        return {"result": "accepted"}


# --- receiver -----------------------------------------------------------------------

class Receiver:
    def __init__(self, spec: dict, config: dict, jcs, errs: list[str]):
        self.jcs = jcs
        self.cfg = config
        self.domain = spec.get("domain")
        src = spec.get("source") or {}
        self.exporter = src.get("exporter_domain")
        self.exporter_broker_id = src.get("exporter_broker_id")
        self.stream = export_stream_of(self.exporter) if isinstance(self.exporter, str) else None
        self.authority = Authority(src.get("authority"), jcs, errs, "receiver.source")
        # In an authenticating trace every record is authenticated
        # against the attestations finalized from ITS origin. The source
        # exporter's own authority serves its own records; every other origin a
        # relay carries is pinned separately (REFERENCE §14.2 step 1).
        self.authenticated = spec.get("authenticate_records", False)
        if not isinstance(self.authenticated, bool):
            errs.append("receiver.authenticate_records must be a boolean")
        self.origins = {self.exporter: self.authority}
        for name, a in (spec.get("origins") or {}).items():
            if name == self.exporter or not isinstance(a, dict) or a.get("domain") != name:
                errs.append(f"receiver.origins.{name}: the pinned authority of another origin "
                            "domain, naming it")
                continue
            self.origins[name] = Authority(a, jcs, errs, f"receiver.origins.{name}")
        self.incarnation = src.get("incarnation")
        self.pairing_id = src.get("pairing_id")
        self.checkpoint = src.get("export_checkpoint", 0)
        self.state = src.get("state", "active")
        self.reason = src.get("stopped_reason")
        self.detail = None
        self.hole = None           # (from, to, next)
        self.hole_since = None
        self.gap_controls = []
        self.cursors = dict(spec.get("cursors") or {})
        self.now = spec.get("now", 0)
        self.controls = {}         # (incarnation, control_id) -> control
        self.audit = []
        self.ignored = {}
        self.progress = []
        for c in spec.get("controls", []):
            self.controls[(c.get("export_stream_incarnation"), c.get("control_id"))] = c
        if not (isinstance(self.domain, str) and isinstance(self.exporter, str)
                and is_ulid(self.exporter_broker_id) and self.authority.domain == self.exporter
                and is_ulid(self.incarnation) and is_ulid(self.pairing_id)
                and is_int(self.checkpoint)):
            errs.append("receiver: domain, source.exporter_domain, exporter_broker_id (ULID), "
                        "the exporter domain's authority, incarnation (ULID), pairing_id (ULID) "
                        "and export_checkpoint are required")

    def view(self) -> dict:
        return {"export_checkpoint": self.checkpoint, "cursors": dict(self.cursors),
                "state": self.state, "stopped_reason": self.reason,
                "stopped_detail": self.detail,
                "accepted_losses": sorted(p for a in self.audit for p in a["positions"]),
                "attestations_finalized": {o: len(a.attestations) + len(a.revoked)
                                           for o, a in sorted(self.origins.items())},
                "hole": [self.hole[0], self.hole[1]] if self.hole else None,
                "control_ids": sorted(self.gap_controls), "audit_rows": len(self.audit),
                "controls_current": sum(1 for (i, _) in self.controls if i == self.incarnation),
                "controls_total": len(self.controls), "ignored": dict(self.ignored),
                "progress_floor": self.progress[-1] if self.progress else None,
                "incarnation": self.incarnation}

    # the control reader (REFERENCE.md §14.6 rule R)
    def control(self, c, where: str, errs: list[str]) -> dict:
        if not control_shape_ok(c, "trim"):
            return {"result": "refused", "reason": "control_malformed"}
        if "export_stream_incarnation" not in c \
                or c["exporter_domain"] != self.exporter or c["export_stream"] != self.stream \
                or c["exporter_broker_id"] != self.exporter_broker_id \
                or not self.authority.signer_ok(c, self.exporter_broker_id):
            return {"result": "refused", "reason": "control_unauthorized"}
        if c["export_stream_incarnation"] != self.incarnation:
            self.ignored["control_stale_incarnation"] = \
                self.ignored.get("control_stale_incarnation", 0) + 1
            return {"result": "ignored", "reason": "control_stale_incarnation"}
        key = (c["export_stream_incarnation"], c["control_id"])
        if key in self.controls:
            if self.controls[key] != c:
                return {"result": "refused", "reason": "control_malformed"}
            return {"result": "duplicate"}
        self.controls[key] = c
        self.recheck()
        return {"result": "stored"}

    def coverage(self, lo: int, hi: int):
        """Per hole position, the current-incarnation entries that name it."""
        cover = {s: [] for s in range(lo, hi + 1)}
        for (inc, cid), c in self.controls.items():
            # stored evidence is re-authenticated whenever it is used (rule S): a
            # learned revocation, supersession or equal-activation tie withdraws it
            if inc != self.incarnation \
                    or not self.authority.signer_ok(c, self.exporter_broker_id):
                continue
            for p in c["body"]["positions"]:
                if lo <= p["export_seq"] <= hi:
                    cover[p["export_seq"]].append((cid, p["origin_domain"], p["origin_seq"]))
        return cover

    def classify_hole(self):
        lo, hi, _ = self.hole
        cover = self.coverage(lo, hi)
        if any(len(v) > 1 for v in cover.values()):
            return "export_hole_unexplained", []
        if all(len(v) == 1 for v in cover.values()):
            return "export_gap", sorted({v[0][0] for v in cover.values()})
        return None, []

    def recheck(self):
        """Re-classify a stopped source's hole against the stored evidence after
        every upsert, every learned authority artifact and at restart — an
        EXPLAINED hole included (rule H). A later trim that double-covers a
        position turns `export_gap` into `export_hole_unexplained`; a revocation
        that withdraws covering evidence turns it back into `export_gap_pending`,
        whose `control_lag_horizon` starts again."""
        if self.state == "stopped" and self.reason in {"export_gap", "export_gap_pending",
                                                        "export_hole_unexplained"}:
            reason, ids = self.classify_hole()
            if reason is not None:
                self.reason, self.gap_controls = reason, ids
            elif self.reason == "export_gap":
                self.reason, self.gap_controls, self.hole_since = "export_gap_pending", [], self.now

    def message(self, step: dict, where: str, errs: list[str]) -> dict:
        n, o, s = step.get("export_seq"), step.get("origin_domain"), step.get("origin_seq")
        if not (is_int(n) and isinstance(o, str) and is_int(s)):
            errs.append(f"{where}: a message needs export_seq, origin_domain, origin_seq"); return {}
        if self.state == "stopped":
            return {"result": "stopped", "reason": self.reason}
        if n <= self.checkpoint:
            return {"result": "duplicate"}
        if n > self.checkpoint + 1:
            self.hole = (self.checkpoint + 1, n - 1, n)
            self.state = "stopped"
            reason, ids = self.classify_hole()
            if reason is None:
                self.reason, self.hole_since, self.gap_controls = "export_gap_pending", self.now, []
            else:
                self.reason, self.gap_controls = reason, ids
            return {"result": "stopped", "reason": self.reason}
        refusal = self.authenticate(step, where, errs)
        if refusal is not None:
            # the finalizer commits nothing: the source stops at this record with
            # neither its origin cursor nor its export checkpoint advanced
            self.state, self.reason, self.detail = "stopped", refusal["reason"], refusal.get("detail")
            return refusal
        cur = self.cursors.get(o, 0)
        if s > cur + 1:
            self.state, self.reason = "stopped", "gap"
            return {"result": "stopped", "reason": "gap"}
        result = "finalized" if s == cur + 1 else "dedup"
        if s == cur + 1:
            self.cursors[o] = s
            if self.authenticated and "attestation" in step:
                # an exported authority.attestation (either form) is finalized in
                # the same transaction as the cursor: from here on it judges every
                # later record of its origin, and it survives a restart
                self.trust_for(o).learn(step["attestation"])
                self.recheck()
        self.checkpoint = n
        self.progress.append(n)
        return {"result": result, "progress_floor": n}

    def trust_for(self, origin: str):
        """The trust state finalized from `origin` itself — for a relayed record
        the ORIGIN's pinned authority and attestations, never the relay's."""
        return self.origins.get(origin)

    def authenticate(self, step: dict, where: str, errs: list[str]):
        """REFERENCE §14.2 step 1: before any cursor advance, a record
        is authenticated against the trust state finalized from ITS origin — never
        the forwarding relay's. An exported `authority.attestation` verifies
        against the origin's pinned authority keys. An ordinary record's
        `broker_sig` must be by the `broker_key` of a broker whose EFFECTIVE
        attestation at the record's `broker_time` (§17.2.3's deterministic
        selection, broker-wide revocation, `broker_time <= valid_until`) is among
        those finalized from the origin; it carries no artifact of its own.
        Otherwise `origin_conflict` (`broker_unattested`). None when authentic."""
        o = step["origin_domain"]
        record_members = {"attestation", "broker_time", "broker_sig"} & set(step)
        if not self.authenticated:
            if record_members:
                errs.append(f"{where}: {sorted(record_members)} need receiver.authenticate_records")
            return None
        auth = self.trust_for(o)
        if auth is None:
            return {"result": "refused", "reason": "origin_unpinned"}
        if "attestation" in step:
            if record_members != {"attestation"}:
                errs.append(f"{where}: an attestation record carries the artifact only")
            if not auth.verifies(step["attestation"]):
                return {"result": "refused", "reason": "origin_conflict", "detail": "authority_invalid"}
            return None
        t, sig = instant(step.get("broker_time")), step.get("broker_sig")
        if t is None or not isinstance(sig, dict) or set(sig) != SIG_KEYS:
            errs.append(f"{where}: an ordinary record in an authenticating trace states its "
                        "broker_time (RFC 3339) and its broker_sig {key_id, digest}")
            return {"result": "refused", "reason": "origin_conflict", "detail": "broker_unattested"}
        facts = {k: step[k] for k in RECORD_SIG_FACTS}
        if sig.get("digest") != "sha256:" + hashlib.sha256(self.jcs(facts)).hexdigest() \
                or auth.record_signer(sig.get("key_id"), t) is None:
            return {"result": "refused", "reason": "origin_conflict", "detail": "broker_unattested"}
        return None

    def tick(self, step: dict) -> dict:
        if self.state == "stopped" and self.reason == "export_gap_pending" \
                and self.now - self.hole_since >= self.cfg["control_lag_horizon"]:
            self.reason = "export_hole_unexplained"
        return {"result": "ticked"}

    def accept_gap(self, step: dict, where: str, errs: list[str]) -> dict:
        ids = step.get("control_ids")
        if not (isinstance(ids, list) and ids and all(is_ulid(i) for i in ids)):
            errs.append(f"{where}: accept_gap names its control_ids (ULIDs)"); return {}
        if not (isinstance(step.get("operator"), str) and step["operator"]
                and isinstance(step.get("note"), str) and step["note"].strip()):
            return {"result": "refused", "reason": "audit_note_required"}
        key_ids = tuple(sorted(ids))
        if self.state != "stopped" or self.reason != "export_gap":
            if any(a["control_ids"] == key_ids and a["incarnation"] == self.incarnation
                   for a in self.audit) and self.state == "active":
                return {"result": "noop", "reason": "already_accepted"}
            return {"result": "refused", "reason": "gap_not_explained"}
        lo, hi, n = self.hole
        if any(a["key"] == (self.incarnation, key_ids, lo, hi) for a in self.audit):
            return {"result": "noop", "reason": "already_accepted"}
        # the acceptance re-evaluates coverage in its own transaction: exact single
        # coverage by exactly the named controls, or nothing changes
        reason, current = self.classify_hole()
        if reason != "export_gap":
            self.recheck()
            return {"result": "refused", "reason": "gap_not_explained"}
        if key_ids != tuple(current):
            return {"result": "refused", "reason": "gap_evidence_mismatch"}
        cover = self.coverage(lo, hi)
        per_origin = {}
        for seq in range(lo, hi + 1):
            _, o, s = cover[seq][0]
            per_origin.setdefault(o, []).append(s)
        advance = {}
        for o, seqs in sorted(per_origin.items()):
            new = sorted(x for x in seqs if x > self.cursors.get(o, 0))
            cur = self.cursors.get(o, 0)
            if new != list(range(cur + 1, cur + 1 + len(new))):
                return {"result": "refused", "reason": "gap_origin_not_contiguous", "origin": o}
            if new:
                advance[o] = new[-1]
        self.cursors.update(advance)
        self.audit.append({"key": (self.incarnation, key_ids, lo, hi), "control_ids": key_ids,
                           "incarnation": self.incarnation, "operator": step["operator"],
                           "positions": list(range(lo, hi + 1))})
        self.checkpoint = hi
        self.state, self.reason, self.hole, self.gap_controls = "active", None, None, []
        return {"result": "accepted", "advanced": advance}

    def repair(self, step: dict, where: str, errs: list[str]) -> dict:
        inc, pid = step.get("incarnation"), step.get("pairing_id")
        if not (is_ulid(inc) and is_ulid(pid)) or pid == self.pairing_id:
            errs.append(f"{where}: a re-pair mints a NEW pairing_id and names the incarnation")
            return {}
        self.pairing_id = pid
        if inc == self.incarnation:
            return {"result": "repaired", "incarnation": "kept"}
        base = step.get("export_checkpoint")
        if not is_int(base):
            errs.append(f"{where}: a re-pair to a new incarnation sets the baseline checkpoint")
            return {}
        self.incarnation, self.checkpoint = inc, base
        self.state, self.reason, self.hole, self.gap_controls = "active", None, None, []
        return {"result": "repaired", "incarnation": "new"}

    def step(self, step: dict, where: str, errs: list[str]) -> dict:
        kind = step["kind"]
        if kind == "message" and step.get("probe") is True:
            # a judgment only: what the receiver would do with this record at its
            # head now. The WHOLE step — its clock included — runs on a copy, so
            # the trace's state is left exactly as it was.
            return copy.deepcopy(self).step({k: v for k, v in step.items() if k != "probe"},
                                            where, errs)
        if "now" in step:
            if not is_int(step["now"]) or step["now"] < self.now:
                errs.append(f"{where}: `now` must be an integer that never goes back")
            else:
                self.now = step["now"]
        if kind == "control":
            return self.control(step.get("control"), where, errs)
        if kind == "message":
            return self.message(step, where, errs)
        if kind == "tick":
            return self.tick(step)
        if kind == "accept_gap":
            return self.accept_gap(step, where, errs)
        if kind == "repair":
            return self.repair(step, where, errs)
        if kind == "restart":
            for a in {id(a): a for a in self.origins.values()}.values():
                a.rebuild()
            self.recheck()
            return {"result": "recovered"}
        if kind == "authority":
            # a replicated authority.attestation of the exporter's domain: an
            # attesting form (supersession) or a revocation form
            if not self.authority.learn(step.get("artifact")):
                return {"result": "refused", "reason": "authority_invalid"}
            self.recheck()
            return {"result": "learned"}
        errs.append(f"{where}: {kind!r} is not a receiver step")
        return {}


def _compare(stated, computed: dict, where: str, what: str) -> list[str]:
    if stated is None:
        return [f"{where}: every step states its {what}"] if what == "outcome" else []
    if not isinstance(stated, dict):
        return [f"{where}: {what} must be an object"]
    errs = []
    for k, v in stated.items():
        if k not in computed:
            errs.append(f"{where}: {what}.{k} is not a member the rules compute "
                        f"({sorted(computed)})")
        elif v != computed[k]:
            errs.append(f"{where}: stated {what}.{k}={v!r}, the rules of REFERENCE.md §14.6 give {computed[k]!r}")
    if what == "outcome":
        for k in ("result", "reason"):
            if k in computed and k not in stated:
                errs.append(f"{where}: the outcome must state `{k}` ({computed[k]!r})")
    return errs


def validate_export_retention_trace(data: dict, jcs) -> list[str]:
    """Recompute an `export-retention-trace` fixture; a structurally malformed
    trace is reported, never a crash."""
    try:
        return _validate_export_retention_trace(data, jcs)
    except (AttributeError, KeyError, TypeError, ValueError, IndexError) as exc:
        return [f"malformed trace: {type(exc).__name__}: {exc}"]


def _validate_export_retention_trace(data: dict, jcs) -> list[str]:
    errs: list[str] = []
    config = dict(DEFAULT_CONFIG)
    for k, v in (data.get("config") or {}).items():
        if k not in DEFAULT_CONFIG or not is_int(v) or v <= 0:
            errs.append(f"config.{k}: not a positive integer §18.3 key")
        else:
            config[k] = v
    exporter = Exporter(data["exporter"], config, jcs, errs) if "exporter" in data else None
    receiver = Receiver(data["receiver"], config, jcs, errs) if "receiver" in data else None
    steps = data.get("steps")
    if not isinstance(steps, list) or not steps:
        return errs + ["steps: a trace has at least one step"]
    last = {}
    for i, step in enumerate(steps):
        where = f"steps[{i}]"
        if not isinstance(step, dict) or step.get("kind") not in STEP_KINDS:
            errs.append(f"{where}: kind must be one of {sorted(STEP_KINDS)}"); continue
        kind = step["kind"]
        if kind == "permission":
            rows = grant_rows(data.get("this_domain", ""), data.get("peers", []),
                              data.get("sources", []))
            allowed = permission_allowed(rows, step.get("role"), step.get("subject", ""))
            if allowed is None:
                errs.append(f"{where}: role {step.get('role')!r} is not a §17.6 row"); continue
            computed = {"result": "allowed" if allowed else "refused"}
            errs += _compare(step.get("outcome"), computed, where, "outcome")
            last = computed
            continue
        side = exporter if kind in EXPORTER_STEPS else receiver
        if side is None:
            errs.append(f"{where}: a {kind} step needs the {'exporter' if kind in EXPORTER_STEPS else 'receiver'} state")
            continue
        computed = side.step(step, where, errs)
        errs += _compare(step.get("outcome"), computed, where, "outcome")
        errs += _compare(step.get("after"), side.view(), where, "after")
        last = computed
    derived = ("reject" if last.get("result") in REFUSED_RESULTS
               else "gap-detected" if receiver is not None and receiver.state == "stopped"
               else "transition-valid")
    if data.get("expected") != derived:
        errs.append(f"expected {data.get('expected')!r}, the trace ends {derived!r} (last outcome "
                    f"{last.get('result')!r}, receiver {receiver.state if receiver else 'n/a'})")
    return errs


# --- The remote pin copy's actor_kind ------------------------------------

ACTOR_KINDS = {"agent", "human", "service", "device"}
PIN_STEPS = {"genesis", "rotation", "revocation", "restart", "admit"}


def validate_remote_pin_copy(data: dict) -> list[str]:
    try:
        return _validate_remote_pin_copy(data)
    except (AttributeError, KeyError, TypeError, ValueError, IndexError) as exc:
        return [f"malformed trace: {type(exc).__name__}: {exc}"]


def _validate_remote_pin_copy(data: dict) -> list[str]:
    """Recompute `pin_store.actor_kind` across a subject's life at THIS domain:
    the enrolled kind for a local principal (home_domain = this domain), SQL NULL
    — displayed `unknown` — for a remote copy, whatever the genesis envelope's
    `actor.kind` (the publishing broker's, never the subject's) says; and the
    admission rule `principal_mismatch` applied to local principals only."""
    errs: list[str] = []
    this = data.get("this_domain")
    steps = data.get("steps")
    if not isinstance(this, str) or not isinstance(steps, list) or not steps:
        return ["this_domain and a non-empty steps list are required"]
    pin = None
    last = {}
    for i, step in enumerate(steps):
        where = f"steps[{i}]"
        if not isinstance(step, dict) or step.get("kind") not in PIN_STEPS:
            errs.append(f"{where}: kind must be one of {sorted(PIN_STEPS)}"); continue
        kind = step["kind"]
        if kind == "genesis":
            home = step.get("home_domain")
            if step.get("envelope_actor_kind") not in ACTOR_KINDS or not isinstance(home, str):
                errs.append(f"{where}: a genesis states home_domain and the envelope actor.kind")
                continue
            if home == this:
                enrolled = step.get("enrolled_kind")
                if enrolled not in ACTOR_KINDS:
                    computed = {"result": "rejected", "reason": "enrolled_kind_required"}
                else:
                    pin = {"home": home, "actor_kind": enrolled, "key_epoch": 1, "state": "pinned"}
                    computed = {"result": "admitted"}
            else:
                if "enrolled_kind" in step:
                    errs.append(f"{where}: a remote genesis carries no enrolled kind — the closed "
                                "identity.revision payload has none (event-schemas.md)")
                pin = {"home": home, "actor_kind": None, "key_epoch": 1, "state": "pinned"}
                computed = {"result": "applied"}
        elif kind in {"rotation", "revocation"}:
            if pin is None:
                errs.append(f"{where}: no pin yet"); continue
            pin["key_epoch"] += 1
            pin["state"] = "pinned" if kind == "rotation" else (
                "retired" if step.get("retire") is True else "suspended")
            computed = {"result": "applied" if pin["home"] != this else "admitted"}
        elif kind == "restart":
            computed = {"result": "recovered"}
        else:  # admit: an event BY the subject reaching this domain
            if pin is None:
                errs.append(f"{where}: no pin yet"); continue
            k = step.get("envelope_actor_kind")
            if pin["home"] == this:
                computed = ({"result": "accepted"} if k == pin["actor_kind"]
                            else {"result": "rejected", "reason": "principal_mismatch"})
            else:
                computed = {"result": "finalized"}   # by origin facts and broker_sig (§14.6)
        view = {} if pin is None else {
            "actor_kind": pin["actor_kind"],
            "display_kind": pin["actor_kind"] if pin["actor_kind"] is not None else "unknown",
            "key_epoch": pin["key_epoch"], "state": pin["state"],
            "home_domain": pin["home"]}
        errs += _compare(step.get("outcome"), computed, where, "outcome")
        errs += _compare(step.get("after"), view, where, "after")
        if pin is not None and pin["home"] != this and step.get("after") is not None \
                and "actor_kind" not in step["after"]:
            errs.append(f"{where}: a remote-copy step asserts actor_kind (SQL NULL) in `after`")
        last = computed
    derived = "reject" if last.get("result") in REFUSED_RESULTS else "transition-valid"
    if data.get("expected") != derived:
        errs.append(f"expected {data.get('expected')!r}, the trace ends {derived!r}")
    return errs

#!/usr/bin/env python3
"""Reproducible enrollment-transcript conformance vectors (PROTOCOL.md §17.2.1,
§17.2.2, §17.2.3).

Enrollment is not a Trenza *event* — events presuppose an enrolled producer — so
it cannot be sampled with an envelope fixture. It is a signed request/response
exchange on the enrollment channel, and what two implementations must agree on
is the whole **transcript**: which fields each message carries, which key signs
which bytes, which nonces echo, and which state the enrollment record is in
after each step.

A transcript fixture (`"shape": "enrollment-transcript"`, category
`enrollment`) is therefore a sequence of real messages carrying **real
signatures**, produced here from committed seeds:

  generate  rewrite the conformance/fixtures/{enrollment,host-enrollment,
            credential}-*.json transcripts from the seeds
  verify    verify every signature in every transcript with the `cryptography`
            library (`tools/validate_fixtures.py` checks the same transcripts —
            shapes, echoes, state walk and typed verdict — with its own
            stdlib verification, so each one is checked twice)

**The signing rule.** Every `sig` / `broker_sig` in an enrollment message covers
the JCS form of **that message with the signature member removed**. Where
§17.2.1 names the covered fields explicitly — `EnrollProof`
(`{enrollment_id, nonce_c, nonce_b, broker_id, host_id, actor_kind, key, token?,
expires_at}`), `EnrollStatus` (`{enrollment_id, nonce_s, nonce_b}`), the status response
(`{enrollment_id, nonce_s, state, result?, broker_time}`), `CredentialProof`
(`{nonce_c, nonce_b, broker_id, actor_id, host_id, expires_at}`) and the token
(`every other member`) — that list *is* the message minus its signature, so the
one rule reproduces all of them.

**Who signs what.** `sig` on a proof or a status request is the candidate (or,
for a recovery, the pinned) key; `broker_sig` is the broker's
authority-delegated key; `sig` on a token, a broker attestation, an attestation
status, an `authority.attestation` or an `enrollment.decision` is the **domain
enrollment-authority key** — the single anchor a client provisions out of band.
Signers are resolved by the container's content-derived `key_id` (§17.2.4), so
a transcript names its keys once and every signature points at one of them.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import key_profiles as KP  # noqa: E402
import signature_vectors as SV  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXDIR = REPO_ROOT / "conformance" / "fixtures"

# --- Committed seeds ----------------------------------------------------------
# ed25519 everywhere the protocol requires it (broker and authority keys, so a
# bootstrap client can verify before any negotiation, §17.2.1); one es256
# candidate so the optional principal algorithm is exercised in a transcript.
SEEDS = {
    "authority": bytes.fromhex("00" * 31 + "03"),
    # The SAME broker key the §4.7 vectors sign `broker_sig` with: one broker
    # test key across the corpus, so its content-derived key_id names the same
    # principal in an envelope and in an enrollment transcript.
    "broker": SV.BROKER_SEED,
    "candidate": bytes.fromhex("00" * 31 + "05"),
    "impostor": bytes.fromhex("00" * 31 + "06"),
    "rogue_authority": bytes.fromhex("00" * 31 + "07"),
    # The successors a root rotation introduces (§17.2.3): `new_root` is the
    # root a one-link chain pins, `next_root` the second link of a two-link one.
    "new_root": bytes.fromhex("00" * 31 + "08"),
    "next_root": bytes.fromhex("00" * 31 + "09"),
    # The successor of an EQUIVOCATED branch: a validly root-signed history that
    # is NOT the one the client's held (root, root_epoch) pair sits on.
    "branch_root": bytes.fromhex("00" * 31 + "0a"),
    # The broker's SECOND delegated key: the one a later attestation activates,
    # so the effective-attestation selection has two candidates to order
    # (§17.2.3, deterministic attestation selection).
    "broker_next": bytes.fromhex("00" * 31 + "0b"),
    # The NEW key a client enrolls under after its first enrollment expired: the
    # expired identity's key stays owned by that identity for good.
    "fresh_candidate": bytes.fromhex("00" * 31 + "0c"),
}
ES256_CANDIDATE_SEED = SV.ES256_ALTERNATE_SEED

KEYS = {role: KP.key_record(KP.ED25519, SV.b64u_dec(SV.pub_b64(seed)))
        for role, seed in SEEDS.items()}
ES256_CANDIDATE = KP.key_record(KP.ES256, SV.b64u_dec(SV.es256_pub(ES256_CANDIDATE_SEED)))

# --- Committed identities, nonces and instants --------------------------------
DOMAIN = "LEAF-A"
BROKER_ID = SV.BROKER
OTHER_BROKER_ID = "01JADZBRKRBKM4P6R8S0V2W4XV"
ACTOR_ID = SV.ACTOR
HOST_ID = SV.HOST
HOST_ID_2 = "01JADZH0STBKM4P6R8S0V2W4XS"

REQUESTED_AT = "2026-09-07T12:00:00.000Z"
BROKER_TIME = "2026-09-07T12:00:05.000Z"
# The client's own clock (§17.2.1, two clocks): normally within max_clock_skew
# of the broker's, and deliberately far from it in the skew fixture.
CLIENT_TIME = "2026-09-07T12:00:07.000Z"
CLIENT_TIME_SKEWED = "2026-09-07T12:10:07.000Z"     # 10 min ahead: outside 300 s
CLIENT_TIME_NEAR = "2026-09-07T12:01:05.000Z"       # 60 s ahead: inside 300 s
CHALLENGE_EXPIRES = "2026-09-07T12:05:00.000Z"
# The RECORD deadline D (PROTOCOL.md §17.2.1): the record's first challenge
# (BROKER_TIME) plus `enrollment_expiry` -- a clock of its own, never the nonce
# window of a challenge's `expires_at` (CHALLENGE_EXPIRES).
ENROLLMENT_LIFETIME = 3600
ENROLLMENT_EXPIRES = "2026-09-07T13:00:05.000Z"
POLL_AFTER = "2026-09-07T12:00:10.000Z"
ATT_NOT_BEFORE = "2026-09-01T00:00:00.000Z"
ATT_VALID_UNTIL = "2026-12-01T00:00:00.000Z"
# The second delegated key's windows, around BROKER_TIME (2026-09-07T12:00:05Z):
# one that has not activated yet, one that activated AFTER the first attestation
# (so it supersedes it), and the deadline that closes it before broker_time.
ATT_NOT_ACTIVE_YET = "2026-10-01T00:00:00.000Z"
ATT_LATER_NOT_BEFORE = "2026-09-05T00:00:00.000Z"
ATT_LATER_VALID_UNTIL = "2026-09-06T00:00:00.000Z"
# The broker attestation's window closed just past the CLIENT's clock: the
# client's own check at client_time passes, and broker_time falls either side of
# it. That is the whole point of the two clocks — an attestation can be live for
# the client and already dead at the instant the BROKER acts (§17.2.1, the
# broker's own authority at broker_time).
ATT_VALID_UNTIL_SOON = "2026-09-07T12:00:09.000Z"    # client_time + 2 s
COMMIT_AFTER_ATT = "2026-09-07T12:00:12.000Z"        # client_time + 5 s: past it
COMMIT_WITHIN_ATT = "2026-09-07T12:00:08.000Z"       # client_time + 1 s: inside it
# The RENEWAL: the SAME broker_key attested again over a later window, which is
# how an exchange survives an expiry boundary without a key change. After a
# mid-exchange KEY change, each broker_sig must verify against the key that is
# effective at its own action (§17.2.1, §17.2.3).
ATT_RENEWED_NOT_BEFORE = "2026-09-07T12:00:10.000Z"  # activates after A's window closes
# The status exchange that carries the RENEWAL to the client: the challenge is
# issued after the commit, the client receives it at its own clock (inside A''s
# window, which A's client_time is not), and the broker answers a second later.
RENEWED_CHALLENGE_AT = "2026-09-07T12:00:13.000Z"
RENEWED_RECEIVED_AT = "2026-09-07T12:00:13.500Z"
RENEWED_ANSWER_AT = "2026-09-07T12:00:14.000Z"
# The REKEY, as opposed to the renewal: attestation B names the broker's SECOND
# delegated key (`broker_next`) over a window that opens mid-exchange. From
# REKEY_ACTIVATES on, B is the effective attestation, so every broker action
# after it is signed by B's key and A's signs nothing the client accepts — while
# the actions BEFORE it stay A's (§17.2.1, §17.2.3).
REKEY_ACTIVATES = "2026-09-07T12:00:12.000Z"
# The recovery poll that PRESENTS B (the client's receipt and the broker's answer
# are one second later), and the instant the decision is applied at.
REKEY_POLL_AT = "2026-09-07T12:00:13.000Z"
REKEY_DECISION_AT = "2026-09-07T12:00:15.000Z"
# The broker's proof-processing instant when the proof is retained pending.
PENDING_AT = "2026-09-07T12:00:06.000Z"
# The five recovery polls of a pending enrollment, one instant each, all after
# `poll_after` (12:00:10) and strictly increasing.
POLL_AT = tuple(f"2026-09-07T12:00:{second}.000Z" for second in (11, 12, 13, 14, 15))
# A proof the broker observes AFTER the challenge it answers has expired
# (CHALLENGE_EXPIRES is 12:05:00), while the challenge's own issuance instant was
# well inside its window: the expiry moved to the instant of the action.
PROOF_AFTER_CHALLENGE = "2026-09-07T12:06:00.000Z"
STATUS_FRESH = "2026-09-07T09:00:00.000Z"      # 3 h old: inside the 24 h default
STATUS_STALE = "2026-09-01T00:00:00.000Z"      # 6 days old: outside it
TOKEN_EXPIRES = "2026-10-01T00:00:00.000Z"
TOKEN_EXPIRED = "2026-08-01T00:00:00.000Z"
STATUS_MAX_AGE = 86400
# Root-rotation deadlines around BROKER_TIME (2026-09-07T12:00:05Z): one still
# open, one already passed.
GRACE_OPEN = "2026-10-01T00:00:00.000Z"
GRACE_PASSED = "2026-09-01T00:00:00.000Z"
STATUS_FUTURE = "2026-09-08T00:00:00.000Z"     # dated after broker_time
CHALLENGE_PAST = "2026-09-07T11:00:00.000Z"    # already expired at broker_time

_ULID_RE = re.compile(r"^[0-7][0-9A-HJKMNP-TV-Z]{25}$")


def plus(instant: str, seconds: int) -> str:
    """`instant` advanced by `seconds`, in the same RFC 3339 UTC millisecond
    rendering — how a fixture states a deadline relative to an action instant."""
    moment = datetime.datetime.strptime(instant, "%Y-%m-%dT%H:%M:%S.%fZ").replace(
        tzinfo=datetime.timezone.utc) + datetime.timedelta(seconds=seconds)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def ulid(tag: str) -> str:
    """A committed ULID for a fixture identity: a fixed prefix plus a tag, padded
    to 26 Crockford base32 characters (the alphabet has no I, L, O or U)."""
    value = ("01JADZ" + tag + "0" * 26)[:26]
    assert _ULID_RE.fullmatch(value), value
    return value


# The domain authority principal (§17.2.3): a `service` allocated at bootstrap,
# the first control principal, on whose stream every authority event is published.
AUTHORITY_ACTOR_ID = ulid("ATHRTY")
AUTHORITY_STREAM_ID = ulid("STRMATHRTY")
# A broker is a PRINCIPAL (§17.2.3): its actor.id is its broker_id, its pinned
# key is the attested broker_key, and it publishes on its own stream.
BROKER_STREAM_ID = ulid("STRMBRKR")


def nonce(label: str) -> str:
    """A committed 128-bit nonce, derived from its label so the corpus is
    reproducible without a table of magic strings."""
    return SV.b64u(hashlib.sha256(f"trenza/enroll/nonce/{label}".encode()).digest()[:16])


def credential_material(credential_id: str) -> str:
    """Opaque transport-credential material — the protocol never inspects it; the
    channel's confidentiality is what protects it (§17.2.1)."""
    return SV.b64u(hashlib.sha256(f"trenza/credential/{credential_id}".encode()).digest())


# --- Signing ------------------------------------------------------------------

def jcs(obj) -> bytes:
    """RFC 8785 for the enrollment value subset (objects, arrays, ASCII strings,
    integers and booleans) — the same argument as the envelope canonicalization
    in `tools/signature_vectors.py`."""
    return SV.canonical(obj)


def key_of(role: str) -> dict:
    return ES256_CANDIDATE if role == "es256_candidate" else KEYS[role]


def sign_as(role: str, message: bytes) -> str:
    if role == "es256_candidate":
        return SV.es256_sign(ES256_CANDIDATE_SEED, message)
    return SV.sign(SEEDS[role], message)


def signed(role: str, body: dict, field: str = "sig") -> dict:
    """`body` plus its signature container: the signature covers the JCS form of
    the message WITHOUT the signature member (the one rule of the module
    docstring), and names its key by the content-derived `key_id`."""
    record = key_of(role)
    return {**body, field: {"alg": record["alg"], "key_id": record["key_id"],
                            "value": sign_as(role, jcs(body))}}


def resigned(role: str, body: dict, field: str = "sig", **overrides) -> dict:
    """`body` with `overrides` applied and its signature REMADE over the result.

    A value-domain fixture must be wrong about ONE thing: re-signing means the
    signature verifies perfectly and it is the member's VALUE, alone, that the
    receiving side refuses (`message_malformed`, §17.2.1)."""
    core = {name: value for name, value in body.items() if name != field}
    core.update(overrides)
    return signed(role, core, field)


# --- Message builders ---------------------------------------------------------

def attestation(*, signer: str = "authority", broker_key: dict | None = None,
                not_before: str = ATT_NOT_BEFORE, valid_until: str = ATT_VALID_UNTIL,
                revoked: bool = False) -> dict:
    """The authority-signed broker attestation `EnrollChallenge` carries —
    byte-identical to the `authority.attestation` control event's payload plus
    its signature (§17.2.3) — or its revocation form."""
    if revoked:
        return signed(signer, {"broker_id": BROKER_ID, "revoked": True})
    return signed(signer, {"broker_id": BROKER_ID, "broker_key": broker_key or KEYS["broker"],
                           "domain": DOMAIN, "not_before": not_before,
                           "valid_until": valid_until})


def attestation_digest(artifact: dict) -> str:
    """`base64url(SHA-256(JCS(artifact minus sig)))`, unpadded — the digest of the
    attesting artifact's SIGNED members, which is exactly the preimage its own
    signature covers. A status names the attestation it is a statement about
    through this digest, so a status issued for another attestation cannot be
    presented alongside this one (§17.2.1, fresh status)."""
    core = {name: value for name, value in artifact.items() if name != "sig"}
    return SV.b64u(hashlib.sha256(jcs(core)).digest())


def attestation_status(*, signer: str = "authority", issued_at: str = STATUS_FRESH,
                       broker_id: str = BROKER_ID, root_epoch: int = 1,
                       revoked: bool = False, about: dict | None = None,
                       digest: str | None = None) -> dict:
    """The fresh authority-signed non-revocation statement: a bootstrap client
    cannot read the log, so non-revocation is proven by freshness (§17.2.1).

    It NAMES the attestation it speaks about (`attestation_digest`), in both
    forms — for `revoked: true` the digest names the attestation being
    presented. `about` is the artifact the status is a statement about (the
    canonical default one when omitted); `digest` overrides it verbatim, which
    is how a fixture states a digest that names something else."""
    named = attestation() if about is None else about
    return signed(signer, {"broker_id": broker_id,
                           "attestation_digest": (attestation_digest(named)
                                                  if digest is None else digest),
                           "root_epoch": root_epoch,
                           "revoked": revoked, "issued_at": issued_at})


def token(*, token_id: str, allowed_kinds=("agent",), audience: str = BROKER_ID,
          max_uses: int = 1, expires_at: str = TOKEN_EXPIRES, host_id: str | None = None,
          binding: dict | None = None, delegation=None, signer: str = "authority",
          issuer: dict | None = None) -> dict:
    body = {"v": 1, "token_id": token_id,
            "issuer": issuer if issuer is not None else key_of(signer), "audience": audience,
            "allowed_kinds": list(allowed_kinds), "max_uses": max_uses,
            "expires_at": expires_at}
    if delegation is not None:
        body["delegation"] = list(delegation)
    if host_id is not None:
        body["host_id"] = host_id
    if binding is not None:
        body["binding"] = {"alg": binding["alg"], "public_key": binding["public_key"]}
    return signed(signer, body)


def enroll_request(*, actor_kind: str, key: dict, nonce_c: str, tok: dict | None = None,
                   host: dict | None = None) -> dict:
    body = {"actor_kind": actor_kind, "key": key, "nonce_c": nonce_c,
            "requested_at": REQUESTED_AT}
    if tok is not None:
        body["token"] = tok
    if host is not None:
        body["host"] = host
    return body


def host_enroll_request(*, actor_id: str, nonce_c: str, tok: dict | None = None,
                        host: dict | None = None) -> dict:
    """The token travels HERE, before the challenge: the broker validates its
    `host_id` claim and echoes that host in the challenge it signs, so every
    input that selects the host exists before the signature (§17.2.2)."""
    body = {"actor_id": actor_id, "nonce_c": nonce_c}
    if tok is not None:
        body["token"] = tok
    if host is not None:
        body["host"] = host
    return body


def root_rotation(*, key_epoch: int, new_key: dict, grace_until: str = GRACE_OPEN,
                  signer: str = "authority") -> dict:
    """A portable root-rotation artifact (§17.2.3): the `identity.revision`
    payload on the authority principal, signed by the CURRENT root over the JCS
    form of its other members, so a challenge can carry it verbatim."""
    return signed(signer, {"actor_id": AUTHORITY_ACTOR_ID, "key_epoch": key_epoch,
                           "authority": "self", "new_key": new_key,
                           "grace_until": grace_until})


def enroll_challenge(*, enrollment_id: str, nonce_c: str, nonce_b: str, host_id: str,
                     allowed_algs=("ed25519", "es256"), token_required: bool = False,
                     approval_required: bool = False, att: dict | None = None,
                     status: dict | None = None, signer: str = "broker",
                     root_chain=(), expires_at: str = CHALLENGE_EXPIRES,
                     broker_time: str = BROKER_TIME) -> dict:
    att = att if att is not None else attestation()
    return signed(signer, {
        "enrollment_id": enrollment_id, "nonce_c": nonce_c, "nonce_b": nonce_b,
        "broker_id": BROKER_ID, "broker_time": broker_time,
        "broker_attestation": att,
        "attestation_status": status if status is not None else attestation_status(about=att),
        "root_chain": list(root_chain),
        "host_id": host_id,
        "policy": {"allowed_algs": list(allowed_algs), "token_required": token_required,
                   "approval_required": approval_required},
        "expires_at": expires_at}, "broker_sig")


def enroll_proof(*, challenge: dict, actor_kind: str, key: dict, tok: dict | None = None,
                 signer: str = "candidate") -> dict:
    body = {"enrollment_id": challenge["enrollment_id"], "nonce_c": challenge["nonce_c"],
            "nonce_b": challenge["nonce_b"], "broker_id": challenge["broker_id"],
            "host_id": challenge["host_id"], "actor_kind": actor_kind, "key": key,
            "expires_at": challenge["expires_at"]}
    if tok is not None:
        body["token"] = tok
    return signed(signer, body)


def enroll_result(*, enrollment_id: str, actor_id: str, host_id: str, credential_id: str,
                  key_epoch: int = 1, pinned_at: str = BROKER_TIME,
                  signer: str = "broker") -> dict:
    """`signer` is the broker's delegated key that signs the COMMIT: the
    `broker_key` of the attestation effective at `pinned_at` (§17.2.3)."""
    return signed(signer, {
        "enrollment_id": enrollment_id, "actor_id": actor_id, "key_epoch": key_epoch,
        "host_id": host_id, "credential_id": credential_id,
        "transport_credential": credential_material(credential_id),
        "pinned_at": pinned_at}, "broker_sig")


def enroll_pending(*, enrollment_id: str, broker_time: str = PENDING_AT) -> dict:
    """`broker_time` is the broker's PROOF-PROCESSING instant: the moment it
    verified the proof and retained it pending a decision (§17.2.1, action-local
    instants)."""
    return signed("broker", {"enrollment_id": enrollment_id, "broker_time": broker_time,
                             "poll_after": POLL_AFTER,
                             "expires_at": ENROLLMENT_EXPIRES}, "broker_sig")


def enroll_status_request(*, enrollment_id: str, nonce_s: str) -> dict:
    """Step one of the two-step recovery poll: unsigned, client -> broker. It
    only asks the broker for a challenge, so it carries no secret and proves
    nothing (§17.2.1, result recovery)."""
    return {"enrollment_id": enrollment_id, "nonce_s": nonce_s}


def enroll_status_challenge(*, enrollment_id: str, nonce_s: str, nonce_b: str,
                            broker_time: str = BROKER_TIME,
                            expires_at: str = CHALLENGE_EXPIRES,
                            att: dict | None = None, status: dict | None = None,
                            root_chain=(), signer: str = "broker") -> dict:
    """Step two: the broker's single-use, connection-bound challenge. `nonce_b`
    is bound to the connection it was issued on and consumed atomically with the
    answer (§17.2.1, session binding).

    It is a CHALLENGE, so it carries the bootstrap trio — the attestation, the
    fresh status about it and the root chain — and the client runs the same
    §17.2.1 anchor checks on it before it answers. That is also how a RENEWED
    attestation reaches a client recovering a result across an expiry boundary:
    the broker's authority is judged against what it PRESENTED, so the renewal
    has to be on the wire (§17.2.3).

    It is signed by the `broker_key` of the attestation it presents ITSELF: a
    bootstrap-carrying message carries the key that authenticates it (§17.2.1)."""
    att = att if att is not None else attestation()
    return signed(signer, {"enrollment_id": enrollment_id, "nonce_s": nonce_s,
                             "nonce_b": nonce_b, "broker_id": BROKER_ID,
                             "broker_time": broker_time,
                             "broker_attestation": att,
                             "attestation_status": (status if status is not None
                                                    else attestation_status(about=att)),
                             "root_chain": list(root_chain),
                             "expires_at": expires_at}, "broker_sig")


def enroll_status(*, enrollment_id: str, nonce_s: str, nonce_b: str,
                  signer: str = "candidate") -> dict:
    """Step three: the candidate-signed poll over the other members. It answers
    ONE broker nonce, on the connection that nonce was issued on."""
    return signed(signer, {"enrollment_id": enrollment_id, "nonce_s": nonce_s,
                           "nonce_b": nonce_b})


def enroll_status_response(*, enrollment_id: str, nonce_s: str, state: str,
                           result: dict | None = None,
                           broker_time: str = BROKER_TIME,
                           signer: str = "broker") -> dict:
    """`signer` is the delegated key effective at the ANSWER's own instant: the
    answer is a broker action in its own right, so a key a later attestation
    superseded does not sign it (§17.2.1, §17.2.3)."""
    body = {"enrollment_id": enrollment_id, "nonce_s": nonce_s, "state": state,
            "broker_time": broker_time}
    if result is not None:
        body["result"] = result
    return signed(signer, body, "broker_sig")


def status_poll(*, enrollment_id: str, label: str, state: str | None = None,
                result: dict | None = None, at: str = BROKER_TIME,
                expires_at: str | None = None, conn: str | None = None,
                poll_conn: str | None = None, poll_at: str | None = None,
                answered: bool = True, att: dict | None = None,
                status: dict | None = None, received_at: str | None = None,
                answered_at: str | None = None, signer: str = "candidate",
                root_chain=(), challenge_signer: str = "broker",
                response_signer: str = "broker") -> list:
    """One two-step recovery poll, as the four entries it is on the wire:
    `EnrollStatusRequest` -> `EnrollStatusChallenge` -> `EnrollStatus` ->
    `EnrollStatusResponse` (§17.2.1, result recovery).

    `conn` is the connection the broker issues on; `poll_conn` moves ONLY the
    answering `EnrollStatus` to another one, which is the session-binding
    refusal. `answered: False` drops the response — the broker refuses the poll,
    so nothing broker-signed follows and `poll_at` states the instant instead.
    `att` / `status` / `root_chain` are the bootstrap trio the CHALLENGE presents
    (the canonical attestation and an empty chain when omitted), `received_at`
    the client's clock when it received that challenge, and `answered_at` the
    broker's own answer instant when it is later than the issuance.
    `challenge_signer` / `response_signer` name the broker's delegated key on
    each broker-signed message: the challenge is signed by the key IT presents,
    the response by the one effective at the answer's instant (§17.2.3)."""
    ns, nb = nonce("s-" + label), nonce("b-" + label)
    signed_poll = enroll_status(enrollment_id=enrollment_id, nonce_s=ns, nonce_b=nb,
                                signer=signer)
    entries = [
        message("EnrollStatusRequest",
                enroll_status_request(enrollment_id=enrollment_id, nonce_s=ns), conn=conn),
        message("EnrollStatusChallenge",
                enroll_status_challenge(enrollment_id=enrollment_id, nonce_s=ns, nonce_b=nb,
                                        broker_time=at, att=att, status=status,
                                        root_chain=root_chain, signer=challenge_signer,
                                        expires_at=expires_at or plus(at, 300)), conn=conn,
                received_at=received_at),
        # A refused poll has no broker-signed answer to carry its instant, so
        # the ENTRY states it (default: the challenge's own).
        message("EnrollStatus", signed_poll, conn=poll_conn or conn,
                at=poll_at if poll_at is not None else (None if answered else at)),
    ]
    if answered:
        entries.append(message(
            "EnrollStatusResponse",
            enroll_status_response(enrollment_id=enrollment_id, nonce_s=signed_poll["nonce_s"],
                                   state=state, result=result, signer=response_signer,
                                   broker_time=answered_at or at), conn=conn))
    return entries


def enrollment_decision(*, enrollment_id: str, decision: str, host_id: str | None = None,
                        delegation=None, reason: str | None = None,
                        signer: str = "authority") -> dict:
    body = {"enrollment_id": enrollment_id, "decision": decision}
    if delegation is not None:
        body["delegation"] = list(delegation)
    if host_id is not None:
        body["host_id"] = host_id
    if reason is not None:
        body["reason"] = reason
    return signed(signer, body)


def credential_request(*, actor_id: str, host_id: str, nonce_c: str) -> dict:
    return {"actor_id": actor_id, "host_id": host_id, "nonce_c": nonce_c}


def credential_challenge(*, nonce_c: str, nonce_b: str, actor_id: str, host_id: str,
                         att: dict | None = None, status: dict | None = None,
                         root_chain=(), broker_time: str = BROKER_TIME) -> dict:
    att = att if att is not None else attestation()
    return signed("broker", {
        "nonce_c": nonce_c, "nonce_b": nonce_b, "broker_id": BROKER_ID,
        "broker_time": broker_time,
        "broker_attestation": att,
        "attestation_status": status if status is not None else attestation_status(about=att),
        "root_chain": list(root_chain),
        "actor_id": actor_id, "host_id": host_id,
        "expires_at": CHALLENGE_EXPIRES}, "broker_sig")


def credential_proof(*, challenge: dict, signer: str = "candidate") -> dict:
    return signed(signer, {
        "nonce_c": challenge["nonce_c"], "nonce_b": challenge["nonce_b"],
        "broker_id": challenge["broker_id"], "actor_id": challenge["actor_id"],
        "host_id": challenge["host_id"], "expires_at": challenge["expires_at"]})


def credential_result(*, credential_id: str, host_id: str,
                      issued_at: str = BROKER_TIME, key_epoch: int | None = None) -> dict:
    """`issued_at` is the re-issuance COMMIT instant: the broker's own
    observation of the atomic revoke-previous / issue-new write (§17.2.2).
    `key_epoch`, given, makes the v1.1 extended result: the subject's pin epoch
    the broker read in that same commit transaction. Omitted, the
    legacy v1 shape, byte for byte."""
    body = {"credential_id": credential_id, "host_id": host_id, "issued_at": issued_at,
            "transport_credential": credential_material(credential_id)}
    if key_epoch is not None:
        body["key_epoch"] = key_epoch
    return signed("broker", body, "broker_sig")


def enroll_hello(*, nonce_h: str) -> dict:
    """The secret-free preflight request: no key, no token, just a nonce."""
    return {"nonce_h": nonce_h}


def enroll_hello_result(*, nonce_h: str, att: dict | None = None, status: dict | None = None,
                        root_chain=(), broker_time: str = BROKER_TIME) -> dict:
    """The broker's preflight answer, carrying exactly what the client needs to
    authenticate the TLS peer from its anchor before any secret crosses the
    channel (§17.2.1, server authentication). `broker_time` is the issuance
    instant — a later connection's fresh preflight states its own."""
    att = att if att is not None else attestation()
    return signed("broker", {
        "nonce_h": nonce_h, "broker_id": BROKER_ID, "broker_time": broker_time,
        "broker_attestation": att,
        "attestation_status": status if status is not None else attestation_status(about=att),
        "root_chain": list(root_chain)}, "broker_sig")


TLS_KEY = KEYS["broker"]["public_key"]


def message(name: str, body: dict, *, conn: str | None = None,
            at: str | None = None, received_at: str | None = None) -> dict:
    """One transcript ENTRY. `conn` names the connection the message travelled
    on (default `c1`) — the loopback socket connection or the authenticated TLS
    session — `at` states the broker's observation instant for a
    client -> broker message the broker REFUSES, where no broker-signed message
    follows to carry it, and `received_at` the CLIENT's clock when it received a
    broker -> client message, which is the instant the skew and the client-side
    window and freshness checks of THAT message are judged at (§17.2.1, session
    binding, action-local instants and two clocks)."""
    entry = {"name": name, "body": body}
    if conn is not None:
        entry["conn"] = conn
    if at is not None:
        entry["at"] = at
    if received_at is not None:
        entry["received_at"] = received_at
    return entry


def pin(*, key: dict, actor_kind: str = "agent", key_epoch: int = 1,
        delegation=("service",), state: str | None = None) -> dict:
    """The pin-store entry §17.2.1 step 4 writes: the KeyRecord plus the epoch and
    the authority-issued grants. `key_epoch` lives here, never on the record.
    `state` is the pin state of PROTOCOL.md §17.2 the broker reads at the commit
    step (default pinned; `suspended` / `retired` model a revocation that
    committed before this exchange's commit)."""
    entry = {"actor_id": ACTOR_ID, "key_epoch": key_epoch, "key": key,
             "actor_kind": actor_kind, "delegation": list(delegation)}
    if state is not None:
        entry["state"] = state
        if state != "pinned":
            # a store-realizable snapshot (REFERENCE.md §9.3): the current key is
            # NULL while suspended or retired; the key the subject's messages are
            # verified against is the pin_history row at the subject's LAST
            # KEY-BEARING epoch — carried as history_key / history_epoch. The
            # revocation advanced key_epoch without a key row, so the state epoch
            # is at least 2 and the history row sits below it (genesis = 1 here).
            assert key_epoch >= 2, "a suspended or retired subject is past its genesis epoch"
            entry["key"] = None
            entry["history_key"] = key
            entry["history_epoch"] = key_epoch - 1
    return entry


def credential(cid: str, host_id: str, state: str = "active", actor_id: str = ACTOR_ID) -> dict:
    return {"credential_id": cid, "actor_id": actor_id, "host_id": host_id, "state": state}


def transcript(fid: str, description: str, messages: list, **fields) -> dict:
    # A transcript that carries an EnrollPending states the record deadline it
    # announces in `expires_at`, and the lifetime that deadline comes from.
    if any(m["name"] == "EnrollPending" for m in messages):
        fields.setdefault("enrollment_expiry", ENROLLMENT_LIFETIME)
        fields.setdefault("record_expires_at", ENROLLMENT_EXPIRES)
    body = {"category": "enrollment", "shape": "enrollment-transcript",
            "expected": fields.pop("expected", "accept"), "description": description,
            "anchor": "authority", "broker_time": fields.pop("broker_time", BROKER_TIME),
            "client_time": fields.pop("client_time", CLIENT_TIME),
            # The credential file at mode 0600 IS the server authentication on
            # loopback; the off-host trace adds the secret-free preflight.
            "channel": fields.pop("channel", "loopback"),
            "attestation_status_max_age": fields.pop("attestation_status_max_age",
                                                     STATUS_MAX_AGE),
            "keys": fields.pop("keys", {role: KEYS[role]
                                        for role in ("authority", "broker", "candidate")}),
            "messages": messages}
    for key in ("reject_reason", "client_abort", "crash_after", "states", "pin_before",
                "token_uses_before", "credentials_before", "credentials_after",
                "host_decisions_allowed", "logged_event", "max_clock_skew",
                "client_anchor_epoch", "client_current_root", "tls_key", "reserved_keys",
                "record_expires_at", "enrollment_expiry", "activation_at", "pin_after",
                "owned_keys", "refusal", "record_credential_id", "record_state_before", "nonce_effect",
                "reissue_path", "v11_probe", "pin_at_commit", "known_epoch_before",
                "known_epoch_after"):
        if key in fields:
            body[key] = fields.pop(key)
    assert not fields, f"{fid}: unexpected transcript fields {sorted(fields)}"
    return body


# --- The transcripts ----------------------------------------------------------

ENROLL_A = ulid("ENRA")
ENROLL_B = ulid("ENRB")
ENROLL_C = ulid("ENRC")
TOKEN_A = ulid("TKNA")
TOKEN_B = ulid("TKNB")
CRED_A = ulid("CRDA")
CRED_B = ulid("CRDB")
CRED_C = ulid("CRDC")
CRED_D = ulid("CRDD")


def _happy_path() -> dict:
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, delegation=["service"],
                binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c1"), tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_A, nonce_c=nonce("c1"), nonce_b=nonce("b1"),
                            host_id=HOST_ID)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    res = enroll_result(enrollment_id=ENROLL_A, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_A)
    return transcript(
        "enrollment-token-happy-path",
        "The whole token enrollment: an authority-signed token the client verifies against "
        "its anchor, a challenge carrying the authority-signed broker attestation and a "
        "fresh non-revocation status, a candidate-signed proof binding both nonces, the "
        "broker, the proposed host and the whole KeyRecord, and the broker-signed result "
        "that names the allocated actor.id, key_epoch 1 and the host-bound credential "
        "(PROTOCOL.md 17.2.1). delegation comes from the token, never from the client.",
        [message("EnrollToken", tok), message("EnrollRequest", req),
         message("EnrollChallenge", chal), message("EnrollProof", prf),
         message("EnrollResult", res)],
        states=["challenged", "proof_received", "committing", "committed"],
        token_uses_before={TOKEN_A: 0},
        credentials_before=[], credentials_after=[credential(CRED_A, HOST_ID)])


def _pending_approval() -> dict:
    req = enroll_request(actor_kind="service", key=KEYS["candidate"], nonce_c=nonce("c2"))
    chal = enroll_challenge(enrollment_id=ENROLL_B, nonce_c=nonce("c2"), nonce_b=nonce("b2"),
                            host_id=HOST_ID, approval_required=True)
    prf = enroll_proof(challenge=chal, actor_kind="service", key=KEYS["candidate"])
    # The commit happens between the third poll (still `committing`) and the
    # fourth (`committed`, carrying the result), so `pinned_at` sits there.
    res = enroll_result(enrollment_id=ENROLL_B, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_B, pinned_at=POLL_AT[3])
    polls = []
    for index, (label, state, carried) in enumerate(
            (("s1", "pending", None), ("s2", "approved", None),
             ("s3", "committing", None), ("s4", "committed", res),
             ("s5", "activated", None))):
        polls.append(status_poll(enrollment_id=ENROLL_B, label=label, state=state,
                                 result=carried, at=POLL_AT[index]))
    decision = enrollment_decision(enrollment_id=ENROLL_B, decision="approve",
                                   delegation=["human"])
    return transcript(
        "enrollment-pending-approval-then-committed",
        "A tokenless enrollment under approval_required: the broker retains the verified "
        "proof and answers EnrollPending, the client polls a signed, nonce-bound "
        "EnrollStatus through pending, approved and committing, and the EnrollResult is "
        "returned ONLY at committed - never at approved, which precedes the commit. The "
        "authority-signed enrollment.decision carries the delegation the pin records "
        "(PROTOCOL.md 17.2.1).",
        [message("EnrollRequest", req), message("EnrollChallenge", chal),
         message("EnrollProof", prf),
         message("EnrollPending", enroll_pending(enrollment_id=ENROLL_B))]
        + polls[0] + [message("enrollment.decision", decision)]
        + polls[1] + polls[2] + polls[3] + polls[4],
        states=["challenged", "proof_received", "pending", "approved", "committing",
                "committed", "activated"],
        # the credential's first authenticated use, between the fourth poll (the
        # result delivered at `committed`) and the fifth (`activated`)
        activation_at="2026-09-07T12:00:14.500Z",
        credentials_before=[], credentials_after=[credential(CRED_B, HOST_ID)])


def _lost_result() -> dict:
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c3"), tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_C, nonce_c=nonce("c3"), nonce_b=nonce("b3"),
                            host_id=HOST_ID)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    res = enroll_result(enrollment_id=ENROLL_C, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_A)
    return transcript(
        "enrollment-lost-result-recovered-via-status",
        "The EnrollResult never reaches the client. Because step 4 commits the identity "
        "before replying, the result is re-deliverable through a candidate-signed "
        "EnrollStatus until activation: the first poll returns state committed WITH the "
        "result, and after the credential's first authenticated use the same query answers "
        "activated WITHOUT the credential. The consumed proof nonces are never re-run "
        "(PROTOCOL.md 17.2.1).",
        [message("EnrollToken", tok), message("EnrollRequest", req),
         message("EnrollChallenge", chal), message("EnrollProof", prf, at=BROKER_TIME)]
        + status_poll(enrollment_id=ENROLL_C, label="s6", state="committed", result=res,
                      at=POLL_AT[0])
        + status_poll(enrollment_id=ENROLL_C, label="s7", state="activated", at=POLL_AT[1]),
        states=["challenged", "proof_received", "committing", "committed", "activated"],
        token_uses_before={TOKEN_A: 0},
        credentials_before=[], credentials_after=[credential(CRED_A, HOST_ID)])


# The record every standalone recovery poll asks about: it committed on an
# EARLIER connection, so the transcript states its walk and its ledger without
# re-modelling the exchange that produced them (§17.2.1, result recovery). The
# exchange's OPENING instant is the status challenge's own: it is the first
# bootstrap-carrying message the client reads, and the one it compares its clock
# against.
_RECOVERED_RECORD = dict(
    broker_time=POLL_AT[0],
    states=["challenged", "proof_received", "committing", "committed"],
    pin_before=pin(key=KEYS["candidate"]),
    credentials_before=[credential(CRED_A, HOST_ID)],
    credentials_after=[credential(CRED_A, HOST_ID)])


def _status_two_step() -> dict:
    """The whole recovery poll, in its two steps, on one connection."""
    return transcript(
        "enrollment-status-recovery-two-step-accepted",
        "Result recovery in its two steps: an unsigned EnrollStatusRequest asks for a "
        "challenge, the broker answers a signed EnrollStatusChallenge whose nonce_b is bound "
        "to THIS connection and single-use, the candidate signs an EnrollStatus over both "
        "nonces, and the broker answers with the committed result and consumes the nonce. "
        "The client-chosen nonce_s is only an echo - it never authorises anything - so a "
        "poll cannot be constructed offline: the credential is re-delivered exactly to the "
        "key holder that answered a challenge the broker issued to it. The status challenge "
        "is a CHALLENGE and carries the bootstrap trio - the attestation, the fresh status "
        "naming it and the root chain - so the client authenticates the broker it is about "
        "to hand a poll to from its anchor alone, on the connection it is recovering on, and "
        "the broker's authority at the challenge's own instant is checked before the nonce "
        "is redeemable (PROTOCOL.md 17.2.1, result recovery).",
        status_poll(enrollment_id=ENROLL_C, label="two-step", state="committed", at=POLL_AT[0],
                    result=enroll_result(enrollment_id=ENROLL_C, actor_id=ACTOR_ID,
                                         host_id=HOST_ID, credential_id=CRED_A,
                                         pinned_at=BROKER_TIME)),
        **_RECOVERED_RECORD)


def _status_poll_under_state(fid: str, description: str, *, state: str, reason: str) -> dict:
    """A standalone recovery poll about a subject whose pin is SUSPENDED or RETIRED
    (PROTOCOL.md §17.2; REFERENCE.md §17.7): the poll is an exchange about an
    existing subject and needs its CURRENT pin, so a suspended subject — signing
    with the key that WAS pinned, verified against pin_history — is refused
    principal_suspended and a retired one actor_retired, both at the commit
    step, the record and the ledger untouched. The broker answers the refused
    poll with the typed error, never with a response."""
    record = dict(_RECOVERED_RECORD)
    # the revocation that suspended or retired the subject advanced its epoch past
    # the genesis pin (1) the recovered record was committed under, and revoked
    # every credential of the subject (§17.2)
    record["pin_before"] = pin(key=KEYS["candidate"], key_epoch=2, state=state)
    record["credentials_before"] = [credential(CRED_A, HOST_ID, "revoked")]
    record["credentials_after"] = [credential(CRED_A, HOST_ID, "revoked")]
    result = enroll_result(enrollment_id=ENROLL_C, actor_id=ACTOR_ID, host_id=HOST_ID,
                           credential_id=CRED_A, pinned_at=BROKER_TIME)
    msgs = [m for m in status_poll(enrollment_id=ENROLL_C, label=f"st-{state}", state="committed",
                                   at=POLL_AT[0], result=result)
            if m["name"] != "EnrollStatusResponse"]
    return transcript(fid, description, msgs, expected="reject", reject_reason=reason, **record)

def _status_preplay_other_connection() -> dict:
    """The captured poll, presented on another connection before the holder's own."""
    return transcript(
        "enrollment-status-preplay-on-other-connection-rejected",
        "The broker issues a status challenge on connection c1 and the signed EnrollStatus "
        "that answers it arrives FIRST on another connection, c2 - a capture pre-played "
        "ahead of the key holder's own poll. Every broker-issued nonce_b is bound to the "
        "connection it was issued on, so the answer is accepted only there: on c2 it is "
        "session_mismatch and yields nothing - no state, no result, no transport_credential "
        "- while the nonce stays unconsumed for c1, where the holder can still redeem it. "
        "The refusal is broker-side and writes nothing, so the record stays committed "
        "(PROTOCOL.md 17.2.1, session binding).",
        status_poll(enrollment_id=ENROLL_C, label="preplay", at=POLL_AT[0],
                    conn="c1", poll_conn="c2", answered=False),
        expected="reject", reject_reason="session_mismatch", **_RECOVERED_RECORD)


def _status_challenge_expired() -> dict:
    """A poll answered after its own status challenge's deadline."""
    return transcript(
        "enrollment-status-challenge-expired-rejected",
        "The status challenge is issued inside its window and the EnrollStatus that answers "
        "it is observed by the broker after the challenge's expires_at. Expiry is judged at "
        "the instant of the action that consumes the nonce, not at some transcript-wide "
        "time, so the poll is refused with challenge_expired: a captured challenge cannot be "
        "answered later, and the deadline the broker signed is the deadline it enforces. The "
        "refusal is of the POLL - the enrollment record already committed and is unchanged "
        "(PROTOCOL.md 17.2.1, result recovery; action-local instants).",
        status_poll(enrollment_id=ENROLL_C, label="stale-challenge", at=POLL_AT[0],
                    expires_at=plus(POLL_AT[0], 300),
                    poll_at=plus(POLL_AT[0], 600), answered=False),
        expected="reject", reject_reason="challenge_expired", **_RECOVERED_RECORD)


def _status_replayed_second_poll() -> dict:
    """The same signed `EnrollStatus`, twice on one connection: the first poll is
    answered with the committed result, the second is refused."""
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c-sr2"),
                         tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_C, nonce_c=nonce("c-sr2"),
                            nonce_b=nonce("b-sr2"), host_id=HOST_ID)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    res = enroll_result(enrollment_id=ENROLL_C, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_A)
    first = status_poll(enrollment_id=ENROLL_C, label="sr2", state="committed", result=res,
                        at=POLL_AT[0])
    return transcript(
        "enrollment-status-replayed-second-poll-rejected",
        "The EnrollResult is lost and recovered through the two-step poll, and then the "
        "IDENTICAL EnrollStatus is presented a second time on the SAME connection. The "
        "challenge's nonce_b was consumed atomically with the first answer, so the second "
        "poll is refused with status_replayed and returns neither state nor result - the "
        "credential is handed out once, to the poll that spent the nonce, and a fresh "
        "recovery needs a fresh challenge. The refusal is of the POLL: the enrollment "
        "record already committed and is unchanged, so the walk ends at committed rather "
        "than at a terminal (PROTOCOL.md 17.2.1, result recovery).",
        [message("EnrollToken", tok), message("EnrollRequest", req),
         message("EnrollChallenge", chal), message("EnrollProof", prf, at=BROKER_TIME)]
        + first + [dict(first[2], at=plus(POLL_AT[0], 1))],
        expected="reject", reject_reason="status_replayed",
        states=["challenged", "proof_received", "committing", "committed"],
        token_uses_before={TOKEN_A: 0},
        credentials_before=[], credentials_after=[credential(CRED_A, HOST_ID)])


def _status_signed_by_other_key() -> dict:
    """A well-formed two-step poll whose EnrollStatus is signed by a key that is
    not the pin: a poll is a proof of KEY POSSESSION, so the signature is what
    the whole recovery rests on."""
    entries = status_poll(enrollment_id=ENROLL_C, label="other-key", at=POLL_AT[0],
                          answered=False)
    challenge = entries[1]["body"]
    entries[2] = message("EnrollStatus",
                         enroll_status(enrollment_id=ENROLL_C, nonce_s=challenge["nonce_s"],
                                       nonce_b=challenge["nonce_b"], signer="impostor"),
                         at=POLL_AT[0])
    return transcript(
        "enrollment-status-signed-by-other-key-rejected",
        "The broker issues a status challenge and the EnrollStatus answering it is signed by "
        "a key that is not the pin for this record - on the right connection, with the right "
        "nonces, inside the window. A poll is a PROOF OF KEY POSSESSION over the broker's "
        "nonce, so it is refused with proof_invalid before the connection or the nonce is "
        "even considered: recovering a lost result requires the private key, and nothing "
        "else recovers it. The refusal only READS the record, so the record is unchanged and "
        "the nonce is not spent (PROTOCOL.md 17.2.1, check order; result recovery).",
        entries, expected="reject", reject_reason="proof_invalid",
        keys={"authority": KEYS["authority"], "broker": KEYS["broker"],
              "candidate": KEYS["candidate"], "impostor": KEYS["impostor"]},
        **_RECOVERED_RECORD)


def _status_fresh_challenge_after_consumed() -> dict:
    """A second poll under a FRESH challenge, after the first nonce was spent."""
    res = enroll_result(enrollment_id=ENROLL_C, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_A, pinned_at=BROKER_TIME)
    return transcript(
        "enrollment-status-fresh-challenge-after-consumed-accepted",
        "The same record polled twice on one connection, each poll under its OWN status "
        "challenge. The first nonce_b is consumed by its answer; the second poll answers a "
        "fresh nonce_b and is answered exactly as the first. Consumption is per NONCE, not "
        "per record and not per connection, so a spent poll never denies the key holder its "
        "result - which is what makes the replay refusal a replay defence rather than a "
        "denial of service (PROTOCOL.md 17.2.1, result recovery).",
        status_poll(enrollment_id=ENROLL_C, label="fresh-1", state="committed", result=res,
                    at=POLL_AT[0])
        + status_poll(enrollment_id=ENROLL_C, label="fresh-2", state="committed", result=res,
                      at=POLL_AT[1]),
        **_RECOVERED_RECORD)


def _status_challenge_after_attestation_expiry() -> dict:
    """A status challenge the broker issues past its own attestation's window."""
    return transcript(
        "enrollment-status-challenge-after-attestation-expiry-rejected",
        "A standalone recovery poll whose EnrollStatusChallenge is issued five seconds after "
        "the valid_until of the attestation it presents. A status challenge is a CHALLENGE, "
        "so it carries the bootstrap trio and is gated like every other one: the client's own "
        "checks all pass - the challenge is within skew, the attestation chains to the anchor "
        "and its window still contains the client's receipt instant, and the fresh status "
        "names it - and what fails is the BROKER's authority at the challenge's own "
        "broker_time. Issuing a challenge is a broker-side action like committing, so it is "
        "refused with authority_invalid and the challenge has no effect: no nonce_b becomes "
        "redeemable, nothing is consumed, and the record is left exactly where it stood. The "
        "client reaches the same verdict from the wire alone, because the instant and the "
        "attestation it must be weighed against are both in the message "
        "(PROTOCOL.md 17.2.1, check order; 17.2.3, authority from the wire).",
        # Request and challenge only: the challenge is refused, so nothing
        # answers it and the poll never leaves the client.
        status_poll(enrollment_id=ENROLL_C, label="chal-expired", at=COMMIT_AFTER_ATT,
                    att=attestation(valid_until=ATT_VALID_UNTIL_SOON),
                    answered=False)[:2],
        expected="reject", reject_reason="authority_invalid", client_abort=True,
        **dict(_RECOVERED_RECORD, broker_time=COMMIT_AFTER_ATT))


def _status_challenge_under_renewed_attestation() -> dict:
    """The renewal presented in the status challenge itself."""
    renewed = attestation(not_before=ATT_RENEWED_NOT_BEFORE)
    res = enroll_result(enrollment_id=ENROLL_C, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_A, pinned_at=COMMIT_AFTER_ATT)
    return transcript(
        "enrollment-status-challenge-under-renewed-attestation-accepted",
        "The same recovery poll at a broker whose authority RENEWED its attestation: the "
        "EnrollStatusChallenge presents A' - the same broker_key over a later window that has "
        "already opened - with a fresh status naming A' and the applicable chain. The client "
        "verifies A' against its anchor at the instant it received the challenge, and the "
        "effective attestation at the challenge's own broker_time is A', so the challenge is "
        "authorized, the poll is answered and the committed result is delivered. This is the "
        "sibling of the refusal above: the same instants, the same key, and the only "
        "difference is that the attestation covering them is on the wire "
        "(PROTOCOL.md 17.2.1, result recovery; 17.2.3, authority from the wire).",
        status_poll(enrollment_id=ENROLL_C, label="chal-renewed", state="committed", result=res,
                    at=RENEWED_CHALLENGE_AT, att=renewed,
                    status=attestation_status(about=renewed),
                    received_at=RENEWED_RECEIVED_AT, answered_at=RENEWED_ANSWER_AT),
        **dict(_RECOVERED_RECORD, broker_time=RENEWED_CHALLENGE_AT))


def _status_response_after_attestation_expiry() -> dict:
    """The ANSWER instant, judged against what the client has been shown."""
    res = enroll_result(enrollment_id=ENROLL_C, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_A, pinned_at=COMMIT_WITHIN_ATT)
    return transcript(
        "enrollment-status-response-after-attestation-expiry-rejected",
        "A recovery poll whose EnrollStatusChallenge is issued well inside attestation A's "
        "window and whose EnrollStatusResponse is answered five seconds after A closed, with "
        "no renewal presented anywhere in the exchange. Answering a poll is a broker-side "
        "action judged at ITS own instant, and the only authority history a client holds is "
        "the set of attestations the broker put on the wire - here A alone - so the response "
        "is authority_invalid and the client discards it: client_abort, with the record left "
        "exactly as it was. The result the response carries is pinned INSIDE A's window and "
        "does not rescue the delivery: a commit the broker was entitled to make does not "
        "entitle it to hand the credential back once its attestation has lapsed, and the "
        "remedy is a fresh challenge presenting the renewal "
        "(PROTOCOL.md 17.2.1, action-local instants; 17.2.3, authority from the wire).",
        status_poll(enrollment_id=ENROLL_C, label="resp-expired", state="committed", result=res,
                    at=BROKER_TIME, att=attestation(valid_until=ATT_VALID_UNTIL_SOON),
                    answered_at=COMMIT_AFTER_ATT),
        expected="reject", reject_reason="authority_invalid", client_abort=True,
        **dict(_RECOVERED_RECORD, broker_time=BROKER_TIME))


def _replayed_proof() -> dict:
    """The first presentation COMPLETES (commit, result, ledger) and is then
    replayed, byte for byte, on the connection that spent its nonces."""
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c4"), tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_A, nonce_c=nonce("c4"), nonce_b=nonce("b4"),
                            host_id=HOST_ID)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    res = enroll_result(enrollment_id=ENROLL_A, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_A)
    return transcript(
        "enrollment-replayed-proof-rejected",
        "The first EnrollProof is processed normally: the token is accounted, the identity is "
        "pinned, the credential is issued and the EnrollResult answers - the record walks to "
        "committed and the ledger holds the credential. The IDENTICAL proof is then presented "
        "a second time on the SAME connection. Both nonces are single-use and the first "
        "presentation spent them, so the replay is refused with proof_replayed - distinct from "
        "proof_invalid, because the signature is perfectly good and it is the nonces that are "
        "spent. The refusal writes nothing: the first presentation's effects stand, the record "
        "stays committed and the ledger is exactly what the first proof made it. A captured "
        "proof can never be re-run, which is why recovery after a lost reply is EnrollStatus "
        "and never re-proving (PROTOCOL.md 17.2.1, anti-replay and session binding).",
        [message("EnrollToken", tok), message("EnrollRequest", req),
         message("EnrollChallenge", chal), message("EnrollProof", prf),
         message("EnrollResult", res), message("EnrollProof", prf, at=COMMIT_WITHIN_ATT)],
        expected="reject", reject_reason="proof_replayed",
        states=["challenged", "proof_received", "committing", "committed"],
        token_uses_before={TOKEN_A: 0},
        credentials_before=[], credentials_after=[credential(CRED_A, HOST_ID)])


def _replayed_proof_after_restart() -> dict:
    """The same replay, sent after a broker restart: a new connection."""
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c4r"), tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_A, nonce_c=nonce("c4r"), nonce_b=nonce("b4r"),
                            host_id=HOST_ID)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    res = enroll_result(enrollment_id=ENROLL_A, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_A)
    return transcript(
        "enrollment-replayed-proof-after-restart-session-mismatch",
        "The first EnrollProof completes on connection c1 (commit, EnrollResult, ledger). The "
        "broker then restarts, which ends every connection and with it the binding of every "
        "nonce_b issued on one, and the IDENTICAL proof arrives on a new connection, c2. "
        "Session binding precedes the replay check, so the answer is session_mismatch - not "
        "proof_replayed - even though the nonces are spent: a message that answers a nonce on "
        "a connection other than the one it was issued on yields nothing and is judged for "
        "nothing else. The refusal writes nothing; the record stays committed and the ledger "
        "is the first proof's (PROTOCOL.md 17.2.1, anti-replay and session binding).",
        [message("EnrollToken", tok, conn="c1"), message("EnrollRequest", req, conn="c1"),
         message("EnrollChallenge", chal, conn="c1"), message("EnrollProof", prf, conn="c1"),
         message("EnrollResult", res, conn="c1"),
         message("EnrollProof", prf, conn="c2", at=COMMIT_WITHIN_ATT)],
        expected="reject", reject_reason="session_mismatch",
        states=["challenged", "proof_received", "committing", "committed"],
        token_uses_before={TOKEN_A: 0},
        credentials_before=[], credentials_after=[credential(CRED_A, HOST_ID)])


def _token_case(fid: str, description: str, reason: str, *, tok=None, actor_kind="agent",
                token_required=False, uses=0, key_role="candidate",
                allowed_algs=("ed25519", "es256"), host_id=HOST_ID,
                status=None, expires_at=CHALLENGE_EXPIRES,
                roles=("authority", "broker"), client_time: str = CLIENT_TIME,
                expected="reject") -> dict:
    key = key_of(key_role)
    req = enroll_request(actor_kind=actor_kind, key=key, nonce_c=nonce("c-" + fid), tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_A, nonce_c=nonce("c-" + fid),
                            nonce_b=nonce("b-" + fid), host_id=host_id, status=status,
                            allowed_algs=allowed_algs, token_required=token_required,
                            expires_at=expires_at)
    prf = enroll_proof(challenge=chal, actor_kind=actor_kind, key=key, tok=tok,
                       signer=key_role)
    keys = {role: KEYS[role] for role in roles}
    keys["candidate"] = key
    fields = {"expected": expected, "keys": keys, "client_time": client_time,
              "credentials_before": [], "credentials_after": []}
    if expected == "reject":
        fields["reject_reason"] = reason
        fields["states"] = ["challenged", "proof_received", "failed"]
    else:
        fields["states"] = ["challenged", "proof_received", "committing", "committed"]
        fields["credentials_after"] = [credential(CRED_A, HOST_ID)]
    if tok is not None:
        fields["token_uses_before"] = {tok["token_id"]: uses}
    msgs = ([message("EnrollToken", tok)] if tok is not None else []) + [
        message("EnrollRequest", req), message("EnrollChallenge", chal),
        message("EnrollProof", prf)]
    if expected == "accept":
        msgs.append(message("EnrollResult",
                            enroll_result(enrollment_id=ENROLL_A, actor_id=ACTOR_ID,
                                          host_id=HOST_ID, credential_id=CRED_A)))
    return transcript(fid, description, msgs, **fields)


def _client_abort(fid: str, description: str, reason: str, *, att=None, status=None,
                  keys=None, extra_messages=(), root_chain=(),
                  broker_time: str = BROKER_TIME, client_time: str = CLIENT_TIME,
                  client_anchor_epoch: int | None = None,
                  client_current_root: str | None = None) -> dict:
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c-" + fid))
    chal = enroll_challenge(enrollment_id=ENROLL_A, nonce_c=nonce("c-" + fid),
                            nonce_b=nonce("b-" + fid), host_id=HOST_ID, att=att, status=status,
                            root_chain=root_chain)
    return transcript(
        fid, description,
        [message("EnrollRequest", req), message("EnrollChallenge", chal)]
        + list(extra_messages),
        expected="reject", reject_reason=reason, client_abort=True, states=["challenged"],
        broker_time=broker_time, client_time=client_time,
        keys=keys or {role: KEYS[role] for role in ("authority", "broker", "candidate")},
        credentials_before=[], credentials_after=[],
        **({} if client_anchor_epoch is None
           else {"client_anchor_epoch": client_anchor_epoch}),
        **({} if client_current_root is None
           else {"client_current_root": client_current_root}))


def _pending_rejected() -> dict:
    req = enroll_request(actor_kind="device", key=KEYS["candidate"], nonce_c=nonce("c9"))
    chal = enroll_challenge(enrollment_id=ENROLL_B, nonce_c=nonce("c9"), nonce_b=nonce("b9"),
                            host_id=HOST_ID, approval_required=True)
    prf = enroll_proof(challenge=chal, actor_kind="device", key=KEYS["candidate"])
    return transcript(
        "enrollment-pending-rejected",
        "The authority rejects a pending enrollment with a signed enrollment.decision. The "
        "record moves pending -> rejected, a terminal state: the retained proof is "
        "discarded, no actor.id is allocated and no credential is issued "
        "(PROTOCOL.md 17.2.1).",
        [message("EnrollRequest", req), message("EnrollChallenge", chal),
         message("EnrollProof", prf),
         message("EnrollPending", enroll_pending(enrollment_id=ENROLL_B)),
         message("enrollment.decision",
                 enrollment_decision(enrollment_id=ENROLL_B, decision="reject",
                                     reason="unknown device on an untrusted network"))]
        + status_poll(enrollment_id=ENROLL_B, label="s9", state="rejected", at=POLL_AT[0]),
        expected="reject", reject_reason="approval_rejected",
        states=["challenged", "proof_received", "pending", "rejected"],
        credentials_before=[], credentials_after=[])


def _host_proposal(fid: str, description: str, *, permitted: bool) -> dict:
    """A tokenless host proposal. It is off-host, after the preflight: on loopback the
    broker ignores the request's `host` (§17.2.1)."""
    att, status = attestation(), attestation_status()
    req = enroll_request(actor_kind="service", key=KEYS["candidate"], nonce_c=nonce("c-" + fid),
                         host={"new": "db-01"})
    chal = enroll_challenge(enrollment_id=ENROLL_C, nonce_c=nonce("c-" + fid),
                            nonce_b=nonce("b-" + fid), host_id=HOST_ID_2, att=att, status=status)
    prf = enroll_proof(challenge=chal, actor_kind="service", key=KEYS["candidate"])
    msgs = [message("EnrollHello", enroll_hello(nonce_h=nonce("h-" + fid))),
            message("EnrollHelloResult",
                    enroll_hello_result(nonce_h=nonce("h-" + fid), att=att, status=status)),
            message("EnrollRequest", req), message("EnrollChallenge", chal),
            message("EnrollProof", prf)]
    if not permitted:
        return transcript(fid, description, msgs, expected="reject",
                          reject_reason="host_approval_required",
                          channel="offhost", tls_key=TLS_KEY,
                          states=["challenged", "proof_received", "failed"],
                          host_decisions_allowed=False,
                          credentials_before=[], credentials_after=[])
    res = enroll_result(enrollment_id=ENROLL_C, actor_id=ACTOR_ID, host_id=HOST_ID_2,
                        credential_id=CRED_C, pinned_at=plus(PENDING_AT, 4))
    return transcript(
        fid, description,
        msgs + [message("EnrollPending", enroll_pending(enrollment_id=ENROLL_C)),
                message("enrollment.decision",
                        enrollment_decision(enrollment_id=ENROLL_C, decision="approve",
                                            host_id=HOST_ID_2, delegation=["device"])),
                message("EnrollResult", res)],
        channel="offhost", tls_key=TLS_KEY,
        states=["challenged", "proof_received", "pending", "approved", "committing",
                "committed"],
        host_decisions_allowed=True,
        credentials_before=[], credentials_after=[credential(CRED_C, HOST_ID_2)])


def _crash_redrive_fenced_by_retirement() -> dict:
    """The committing record of a subject the authority retired before the
    genesis was re-driven: the restart reconciliation re-reads the pin state at
    the commit step and FAILS the record (REFERENCE.md §17.7) — the one refusal
    that changes the record, because a committing record must reach a terminal
    and can never finalize once the retirement is absorbing; nothing else is
    written (the retirement already revoked the credential the record would
    have activated)."""
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c11r"), tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_A, nonce_c=nonce("c11r"), nonce_b=nonce("b11r"),
                            host_id=HOST_ID)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    return transcript(
        "enrollment-committing-redrive-fenced-by-retirement",
        "The broker crashed after the local commit and before the genesis identity.revision "
        "was finalized; while the record sat at committing, the authority RETIRED the subject "
        "(the retirement revoked the credential the record would have activated). On restart "
        "the reconciliation re-drives the genesis through the normal path, which re-reads the "
        "pin state at the commit step and refuses actor_retired: the record can never "
        "finalize once the retirement is absorbing, so it FAILS - the one refusal that "
        "changes the record, to failed - and nothing else is written: no pin change (it stays "
        "retired), no credential, no token use (PROTOCOL.md 17.2, 17.2.1 commit protocol; "
        "REFERENCE.md 17.7).",
        [message("EnrollToken", tok), message("EnrollRequest", req),
         message("EnrollChallenge", chal), message("EnrollProof", prf, at=BROKER_TIME)]
        # the crash at committing is observable: a poll (before the retirement
        # committed) answered committing and carried no result
        + status_poll(enrollment_id=ENROLL_A, label="s11r", state="committing", result=None,
                      at=POLL_AT[0]),
        expected="reject", reject_reason="actor_retired",
        states=["challenged", "proof_received", "committing", "failed"],
        crash_after="committing", token_uses_before={TOKEN_A: 0},
        pin_before=pin(key=KEYS["candidate"], key_epoch=2, state="retired"),
        credentials_before=[credential(CRED_A, HOST_ID, "revoked")],
        credentials_after=[credential(CRED_A, HOST_ID, "revoked")])


def _status_poll_superseded_credential() -> dict:
    """A recovery poll re-delivers the STORED result verbatim (§17.2.1) even
    when the credential it names has since been superseded by a re-issuance on
    the same host: the ledger holds it revoked and the re-delivery issues
    nothing — a credential_id is issued exactly once, and a status poll never
    issues (the ledger-wide replay rule of tools/validate_fixtures.py)."""
    record = dict(_RECOVERED_RECORD)
    record["credentials_before"] = [credential(CRED_A, HOST_ID, "revoked"), credential(CRED_B, HOST_ID)]
    record["credentials_after"] = [credential(CRED_A, HOST_ID, "revoked"), credential(CRED_B, HOST_ID)]
    return transcript(
        "enrollment-status-poll-redelivers-superseded-credential",
        "Result recovery for a committed record whose credential (CRED_A) was later superseded "
        "by a re-issuance on the same host: the ledger holds CRED_A revoked and CRED_B active. "
        "The poll re-delivers the STORED result verbatim - it names CRED_A - and issues "
        "nothing: a credential_id is issued exactly once, a status poll never issues, and the "
        "ledger is unchanged (CRED_B stays the one live credential of the pair). The client "
        "learns from the ledger, not from the replay, which credential is live "
        "(PROTOCOL.md 17.2.1 result recovery, 17.2.2 one credential per host).",
        status_poll(enrollment_id=ENROLL_C, label="superseded", state="committed", at=POLL_AT[0],
                    result=enroll_result(enrollment_id=ENROLL_C, actor_id=ACTOR_ID,
                                         host_id=HOST_ID, credential_id=CRED_A,
                                         pinned_at=BROKER_TIME)),
        **record)


def _crash_redrive() -> dict:
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c11"), tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_A, nonce_c=nonce("c11"), nonce_b=nonce("b11"),
                            host_id=HOST_ID)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    res = enroll_result(enrollment_id=ENROLL_A, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_A)
    polls = []
    for index, (label, state, carried) in enumerate((("s11", "committing", None),
                                                     ("s12", "committing", None),
                                                     ("s13", "committed", res))):
        polls += status_poll(enrollment_id=ENROLL_A, label=label, state=state,
                             result=carried, at=POLL_AT[index])
    return transcript(
        "enrollment-committing-redriven-after-crash",
        "The broker crashes after the local commit but before the genesis identity.revision "
        "is finalized. The record stays committing - the pin is not usable for admission and "
        "the credential is not activatable - EnrollStatus keeps answering committing, and on "
        "restart the genesis is re-submitted through the normal admission path, which "
        "resolves it as an exact replay from the acceptance-index tombstone. Only then does "
        "the record finalize to committed (PROTOCOL.md 17.2.1, commit protocol).",
        [message("EnrollToken", tok), message("EnrollRequest", req),
         message("EnrollChallenge", chal), message("EnrollProof", prf, at=BROKER_TIME)]
        + polls,
        states=["challenged", "proof_received", "committing", "committed"],
        crash_after="committing", token_uses_before={TOKEN_A: 0},
        credentials_before=[], credentials_after=[credential(CRED_A, HOST_ID)])


def _host_case(fid: str, description: str, *, request_token, proof_token, reason=None,
               actor_kind="agent", proof_key=None, host=None) -> dict:
    """One additional-host enrollment. The causal order is closed: the token is
    in the REQUEST, the challenge echoes the host it claims, and the proof
    echoes the EXACT token — so every input that selected the host existed
    before the broker signed the challenge (§17.2.2)."""
    host_id = (request_token or {}).get("host_id", HOST_ID_2)
    req = host_enroll_request(actor_id=ACTOR_ID, nonce_c=nonce("c-" + fid),
                              tok=request_token, host=host)
    chal = enroll_challenge(enrollment_id=ENROLL_B, nonce_c=nonce("c-" + fid),
                            nonce_b=nonce("b-" + fid), host_id=host_id)
    prf = enroll_proof(challenge=chal, actor_kind=actor_kind,
                       key=proof_key or KEYS["candidate"], tok=proof_token)
    msgs = [message("HostEnrollRequest", req), message("EnrollChallenge", chal),
            message("EnrollProof", prf)]
    common = {"pin_before": pin(key=KEYS["candidate"]),
              "credentials_before": [credential(CRED_A, HOST_ID)]}
    if request_token is not None or proof_token is not None:
        common["token_uses_before"] = {TOKEN_A: 0}
    if reason is not None:
        return transcript(fid, description, msgs, expected="reject", reject_reason=reason,
                          states=["challenged", "proof_received", "failed"],
                          credentials_after=[credential(CRED_A, HOST_ID)], **common)
    res = enroll_result(enrollment_id=ENROLL_B, actor_id=ACTOR_ID, host_id=host_id,
                        credential_id=CRED_C)
    return transcript(fid, description, msgs + [message("EnrollResult", res)],
                      states=["challenged", "proof_received", "committing", "committed"],
                      credentials_after=[credential(CRED_A, HOST_ID),
                                         credential(CRED_C, HOST_ID_2)], **common)


def _host_enrollment() -> dict:
    tok = token(token_id=TOKEN_A, host_id=HOST_ID_2, binding=KEYS["candidate"])
    return _host_case(
        "host-enrollment-additional-host",
        "An already-enrolled principal joins a SECOND host. The token is in the REQUEST, so "
        "the broker validates its host_id claim and echoes that host in the challenge it "
        "signs; the proof is by the PINNED key, carries the pinned actor_kind and KeyRecord, "
        "and echoes the exact token. The result issues that host's credential: one credential "
        "per host, the same actor.id and key_epoch, no new identity, and the first host's "
        "credential untouched (PROTOCOL.md 17.2.2).",
        request_token=tok, proof_token=tok)


def _changed_credential_proof(exchange: list, *, host_id: str) -> dict:
    """A `CredentialProof` that REUSES the spent challenge's nonces under CHANGED
    bytes: the challenge's own members except `host_id`, signed afresh by the
    pinned key. It is not a fresh request manufacturing the old broker nonce -
    the challenge is the one already answered."""
    chal = exchange[1]["body"]
    return signed("candidate", {
        "nonce_c": chal["nonce_c"], "nonce_b": chal["nonce_b"],
        "broker_id": chal["broker_id"], "actor_id": chal["actor_id"],
        "host_id": host_id, "expires_at": chal["expires_at"]})


def _reissue_changed_message(*, restart: bool = False) -> dict:
    """Spent nonces under a DIFFERENT message: a replay, not a retry. The first
    proof completes (new credential, previous revoked); the second reuses the
    spent challenge under changed bytes."""
    label = "cc6r" if restart else "cc6"
    exchange = _reissue_exchange(label)
    result = message("CredentialResult",
                     credential_result(credential_id=CRED_C, host_id=HOST_ID))
    changed = message("CredentialProof", _changed_credential_proof(exchange, host_id=HOST_ID_2),
                      conn="c2" if restart else None)
    if restart:
        return transcript(
            "credential-reissue-replay-after-restart-session-mismatch",
            "The first CredentialProof completes on connection c1: the previous credential "
            "is revoked, a new one is issued and the CredentialResult answers. The broker "
            "then restarts - every connection ends, and with it the binding of every nonce_b "
            "issued on one - and a proof reusing the spent challenge's nonces under changed "
            "bytes arrives on a new connection, c2. Session binding precedes the replay "
            "check, so it is session_mismatch, not proof_replayed: the message answers a "
            "nonce on a connection other than the one it was issued on and yields nothing. "
            "The ledger is the first proof's (PROTOCOL.md 17.2.1, anti-replay and session "
            "binding; 17.2.2).",
            exchange + [result, changed], expected="reject", reject_reason="session_mismatch",
            keys={"authority": KEYS["authority"], "broker": KEYS["broker"],
                  "candidate": KEYS["candidate"]},
            pin_before=pin(key=KEYS["candidate"]),
            credentials_before=[credential(CRED_A, HOST_ID)],
            credentials_after=[credential(CRED_A, HOST_ID, "revoked"),
                               credential(CRED_C, HOST_ID)])
    return transcript(
        "credential-reissue-changed-message-spent-nonces",
        "The first CredentialProof completes: the previous credential is revoked, a new one "
        "is issued and the CredentialResult answers, so the ledger holds the re-issuance. A "
        "second CredentialProof then REUSES the spent challenge's nonces under CHANGED "
        "bytes - the host_id is another, the signature fresh and valid, on the same "
        "connection. That is not the idempotent retry: the retry is byte-identical and is "
        "answered from the stored result, while any other message reusing spent nonces is a "
        "replay. The two cases are separated by equality of the whole message, not by the "
        "nonces alone, and the refusal writes nothing (PROTOCOL.md 17.2.1 check order, "
        "17.2.2).",
        exchange + [result, changed], expected="reject", reject_reason="proof_replayed",
        keys={"authority": KEYS["authority"], "broker": KEYS["broker"],
              "candidate": KEYS["candidate"]},
        pin_before=pin(key=KEYS["candidate"]),
        credentials_before=[credential(CRED_A, HOST_ID)],
        credentials_after=[credential(CRED_A, HOST_ID, "revoked"), credential(CRED_C, HOST_ID)])


def _credential_reissue(fid: str, description: str, *, signer: str) -> dict:
    keys = {"authority": KEYS["authority"], "broker": KEYS["broker"],
            "candidate": KEYS["candidate"]}
    msgs = _reissue_exchange(fid, signer=signer)
    common = {"keys": keys, "pin_before": pin(key=KEYS["candidate"]),
              "credentials_before": [credential(CRED_A, HOST_ID),
                                     credential(CRED_B, HOST_ID_2)]}
    if signer != "candidate":
        keys["impostor"] = KEYS[signer]
        return transcript(fid, description, msgs, expected="reject",
                          reject_reason="proof_invalid",
                          credentials_after=[credential(CRED_A, HOST_ID),
                                             credential(CRED_B, HOST_ID_2)], **common)
    return transcript(
        fid, description,
        msgs + [message("CredentialResult",
                        credential_result(credential_id=CRED_C, host_id=HOST_ID))],
        credentials_after=[credential(CRED_A, HOST_ID, "revoked"),
                           credential(CRED_B, HOST_ID_2),
                           credential(CRED_C, HOST_ID)], **common)


def _enroll_with_broker_key() -> dict:
    """An enrollment whose candidate key IS the broker's attested key: a key
    belongs to one principal for all time, in every history the domain holds —
    the attested broker keys included — so step 1 refuses key_already_enrolled
    (PROTOCOL.md §17.2, §17.2.1; REFERENCE.md §9.3 key_ownership)."""
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["broker"])
    req = enroll_request(actor_kind="agent", key=KEYS["broker"], nonce_c=nonce("c-bkey"), tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_B, nonce_c=nonce("c-bkey"), nonce_b=nonce("b-bkey"),
                            host_id=HOST_ID)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["broker"], tok=tok, signer="broker")
    return transcript(
        "enrollment-candidate-key-is-broker-key-rejected",
        "An enrollment whose candidate key is the enrolling broker's own attested key - the "
        "token even binds it and the proof is validly signed with it. A key belongs to ONE "
        "principal for all time, in every history the domain holds, the attested broker keys "
        "and the root's included: step 1 reads the durable key ownership and refuses "
        "key_already_enrolled before anything is pinned (PROTOCOL.md 17.2, 17.2.1 step 1; "
        "REFERENCE.md 9.3, 17.7).",
        [message("EnrollToken", tok), message("EnrollRequest", req),
         message("EnrollChallenge", chal), message("EnrollProof", prf)],
        expected="reject", reject_reason="key_already_enrolled",
        states=["challenged", "proof_received", "failed"], token_uses_before={TOKEN_A: 0},
        credentials_before=[], credentials_after=[])


def _enroll_with_reserved_key() -> dict:
    """An enrollment whose candidate key is one a PENDING local rotation claimed
    at its reservation (REFERENCE.md §9.2 step 6, §9.3 key_ownership source
    'reserved'): the claim is exclusive from the reservation on, so step 1
    refuses key_already_enrolled exactly as against a pin — the window between
    a reservation and its finalization admits no second owner."""
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c-rkey"), tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_B, nonce_c=nonce("c-rkey"), nonce_b=nonce("b-rkey"),
                            host_id=HOST_ID)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    return transcript(
        "enrollment-candidate-key-reserved-by-pending-rotation-rejected",
        "An enrollment whose candidate key is a key another principal's rotation has CLAIMED "
        "at its reservation and not yet finalized - the record is between the reservation "
        "and the append. The claim is a key_ownership row from the reservation transaction "
        "on, so the enrollment responder meets it at step 1 exactly as it would meet a pin "
        "and refuses key_already_enrolled before anything is pinned; the token is valid and "
        "the proof well-signed. Without the claim the rotation's finalization could meet a "
        "taken key AFTER its record was authoritative (PROTOCOL.md 17.2, 17.2.1 step 1; "
        "REFERENCE.md 9.2 step 6, 9.3).",
        [message("EnrollToken", tok), message("EnrollRequest", req),
         message("EnrollChallenge", chal), message("EnrollProof", prf)],
        expected="reject", reject_reason="key_already_enrolled",
        states=["challenged", "proof_received", "failed"], token_uses_before={TOKEN_A: 0},
        credentials_before=[], credentials_after=[], reserved_keys=[KEYS["candidate"]])


def _reissue_fenced_by_state(fid: str, description: str, *, state: str, reason: str) -> dict:
    """A re-issuance whose proof is perfectly valid — signed by the key that was
    pinned — but whose subject's pin state, read at the COMMIT step, refuses it
    (PROTOCOL.md §17.2; REFERENCE.md §17.7). The suspension or retirement that
    committed first already revoked every credential of the subject, and the
    refusal writes nothing: the ledger after equals the ledger before."""
    keys = {"authority": KEYS["authority"], "broker": KEYS["broker"],
            "candidate": KEYS["candidate"]}
    ledger = [credential(CRED_A, HOST_ID, "revoked"), credential(CRED_B, HOST_ID_2, "revoked")]
    return transcript(fid, description, _reissue_exchange(fid, signer="candidate"),
                      expected="reject", reject_reason=reason, keys=keys,
                      pin_before=pin(key=KEYS["candidate"], key_epoch=2, state=state),
                      credentials_before=ledger, credentials_after=list(ledger))


def _reissue_concurrent() -> dict:
    """Two valid re-issuances applied in order: the second supersedes the first."""
    first = _reissue_exchange("cc1")
    second = _reissue_exchange("cc2")
    return transcript(
        "credential-reissue-concurrent-two-proofs",
        "Two concurrent, individually valid re-issuance proofs for the SAME "
        "(actor_id, host_id). Re-issuance is linearized in the broker's serialized local "
        "transaction - revoke-previous and issue-new are one atomic write - so they are "
        "applied in order: the first supersedes the pre-existing credential, the second "
        "supersedes the first, and exactly one credential is active afterwards. Nothing on "
        "the other host moves (PROTOCOL.md 17.2.2).",
        first + [message("CredentialResult",
                         credential_result(credential_id=CRED_C, host_id=HOST_ID))]
        + second + [message("CredentialResult",
                            credential_result(credential_id=CRED_D, host_id=HOST_ID))],
        keys={"authority": KEYS["authority"], "broker": KEYS["broker"],
              "candidate": KEYS["candidate"]},
        pin_before=pin(key=KEYS["candidate"]),
        credentials_before=[credential(CRED_A, HOST_ID), credential(CRED_B, HOST_ID_2)],
        credentials_after=[credential(CRED_A, HOST_ID, "revoked"),
                           credential(CRED_B, HOST_ID_2),
                           credential(CRED_C, HOST_ID, "revoked"),
                           credential(CRED_D, HOST_ID)])


def _reissue_lost_result_retry() -> dict:
    """The IDENTICAL proof re-sent returns the stored result: no second credential."""
    exchange = _reissue_exchange("cc3")
    result = message("CredentialResult",
                     credential_result(credential_id=CRED_C, host_id=HOST_ID))
    return transcript(
        "credential-reissue-lost-result-retry",
        "The CredentialResult is lost and the client re-sends the IDENTICAL proof - same "
        "nonces, same signature. The result is stored against the proof's "
        "(actor_id, host_id, nonce_c) until the challenge expires, so the broker re-delivers "
        "it verbatim: the same credential_id, no second live credential, the ledger "
        "unchanged. A lost reply never mints a credential (PROTOCOL.md 17.2.2).",
        exchange + [result, exchange[-1], result],
        keys={"authority": KEYS["authority"], "broker": KEYS["broker"],
              "candidate": KEYS["candidate"]},
        pin_before=pin(key=KEYS["candidate"]),
        credentials_before=[credential(CRED_A, HOST_ID), credential(CRED_B, HOST_ID_2)],
        credentials_after=[credential(CRED_A, HOST_ID, "revoked"),
                           credential(CRED_B, HOST_ID_2),
                           credential(CRED_C, HOST_ID)])


def _reissue_fresh_nonces() -> dict:
    """A proof with FRESH nonces after a lost reply is a new re-issuance."""
    first = _reissue_exchange("cc4")
    second = _reissue_exchange("cc5")
    return transcript(
        "credential-reissue-fresh-nonces-supersede",
        "The reply is lost and the client starts over with FRESH nonces rather than re-sending "
        "the proof. That is a new re-issuance, not a retry: it mints a new credential and "
        "revokes the previous one, so a client that cannot tell a lost reply from a lost "
        "request is still left with exactly one live credential (PROTOCOL.md 17.2.2).",
        first + [message("CredentialResult",
                         credential_result(credential_id=CRED_C, host_id=HOST_ID))]
        + second + [message("CredentialResult",
                            credential_result(credential_id=CRED_D, host_id=HOST_ID))],
        keys={"authority": KEYS["authority"], "broker": KEYS["broker"],
              "candidate": KEYS["candidate"]},
        pin_before=pin(key=KEYS["candidate"]),
        credentials_before=[credential(CRED_A, HOST_ID)],
        credentials_after=[credential(CRED_A, HOST_ID, "revoked"),
                           credential(CRED_C, HOST_ID, "revoked"),
                           credential(CRED_D, HOST_ID)])


def _v11_keys(*extra: str) -> dict:
    return {"authority": KEYS["authority"], "broker": KEYS["broker"],
            "candidate": KEYS["candidate"], **{role: KEYS[role] for role in extra}}


def _reissue_v1_legacy_from_v11_broker() -> dict:
    """Cell 1 of the compatibility matrix: a v1.0 client against a v1.1 broker."""
    return transcript(
        "credential-reissue-v1-path-legacy-shapes-from-v11-broker",
        "Compatibility matrix, cell 1 - a v1.0 client against a v1.1 broker. The client "
        "calls the v1 path (POST /enroll/v1/credential_request, /enroll/v1/credential_proof), "
        "and a v1.1 broker serves it the LEGACY closed shapes byte for byte: the "
        "CredentialResult has no key_epoch, so the old strict reader - closed, rejecting "
        "every unknown member - accepts it and the signature verifies over the same bytes "
        "it always did. A v1.1 broker never sends the extended result on the v1 path "
        "(PROTOCOL.md 17.2.2).",
        _reissue_exchange("v11a") + [message(
            "CredentialResult", credential_result(credential_id=CRED_C, host_id=HOST_ID))],
        reissue_path="v1", keys=_v11_keys(),
        pin_before=pin(key=KEYS["candidate"], key_epoch=2),
        credentials_before=[credential(CRED_A, HOST_ID)],
        credentials_after=[credential(CRED_A, HOST_ID, "revoked"), credential(CRED_C, HOST_ID)])


def _reissue_v11_fallback_to_v1() -> dict:
    """Cell 2: a v1.1 client against a v1.0 broker."""
    return transcript(
        "credential-reissue-v11-client-falls-back-on-v10-broker",
        "Compatibility matrix, cell 2 - a v1.1 client against a v1.0 broker. The client "
        "posts its CredentialRequest to the v1.1 path first (/enroll/v1.1/credential_request) "
        "and the v1.0 broker answers 404 with no protocol message. 404 and 405 are the ONLY "
        "answers that mean 'no v1.1 path': the client repeats the exchange on the v1 path "
        "and the legacy result carries no epoch, so the client marks its cached epoch "
        "UNKNOWN (known_epoch_after null even though it held 2) - the operator-provided "
        "fallback, never a guess (PROTOCOL.md 17.2.2).",
        _reissue_exchange("v11b") + [message(
            "CredentialResult", credential_result(credential_id=CRED_C, host_id=HOST_ID))],
        reissue_path="v1", v11_probe={"status": 404}, known_epoch_before=2,
        known_epoch_after=None, keys=_v11_keys(),
        pin_before=pin(key=KEYS["candidate"], key_epoch=3),
        credentials_before=[credential(CRED_A, HOST_ID)],
        credentials_after=[credential(CRED_A, HOST_ID, "revoked"), credential(CRED_C, HOST_ID)])


def _reissue_v11(fid: str, description: str, *, label: str, epoch: int, results: int = 1,
                 known_before=None, known_after=None, **fields) -> dict:
    """A v1.1-path re-issuance that commits: the v1 request, challenge and proof, then
    the EXTENDED result (`results` > 1 re-delivers the stored result verbatim after an
    identical proof retry)."""
    exchange = _reissue_exchange(label)
    result = message("CredentialResult",
                     credential_result(credential_id=CRED_C, host_id=HOST_ID, key_epoch=epoch))
    messages = exchange + [result]
    for _ in range(results - 1):
        messages += [exchange[-1], result]
    fields.setdefault("keys", _v11_keys())
    fields.setdefault("credentials_before", [credential(CRED_A, HOST_ID)])
    fields.setdefault("credentials_after", [credential(CRED_A, HOST_ID, "revoked"),
                                            credential(CRED_C, HOST_ID)])
    return transcript(fid, description, messages, reissue_path="v1.1",
                      known_epoch_before=known_before, known_epoch_after=known_after, **fields)


def _reissue_v11_extended() -> dict:
    return _reissue_v11(
        "credential-reissue-v11-extended-result-epoch-learned",
        "Compatibility matrix, cell 3 - a v1.1 client against a v1.1 broker, a plain "
        "re-issuance (the subject's pin is untouched, epoch 2). The exchange runs on "
        "/enroll/v1.1/credential_request and /enroll/v1.1/credential_proof; the "
        "CredentialChallenge is the unchanged v1 shape (no epoch), and the "
        "CredentialResult is the distinct closed shape: the v1 members plus a REQUIRED "
        "key_epoch, the pin epoch the broker read in the commit transaction. The broker "
        "signs the WHOLE extended result (the signature covers key_epoch) and the client, "
        "which knew no epoch, adopts 2 (PROTOCOL.md 17.2.2).",
        label="v11c", epoch=2, known_after=2,
        pin_before=pin(key=KEYS["candidate"], key_epoch=2))


def _reissue_v11_restore_between() -> dict:
    old, new = KEYS["impostor"], KEYS["candidate"]
    return _reissue_v11(
        "credential-reissue-v11-authority-revision-between-challenge-and-proof",
        "An authority restore commits BETWEEN the challenge and the proof. The challenge "
        "was issued while the subject was suspended(2) (its credentials all revoked, its "
        "last key-bearing pin the retired key); the restore - an identity.revision with "
        "authority enrollment and new_key at p+2 - then pinned the restored key at epoch "
        "3, and the proof, signed by the restored key, commits against THAT pin. The "
        "challenge carries no epoch, so nothing earlier can disagree: the signed result "
        "carries the epoch the broker read at the commit, 3, and it is what the client "
        "adopts (PROTOCOL.md 17.2.1, 17.2.2).",
        label="v11d", epoch=3, known_after=3, keys=_v11_keys("impostor"),
        pin_before=pin(key=old, key_epoch=2, state="suspended"),
        pin_at_commit=pin(key=new, key_epoch=3),
        credentials_before=[credential(CRED_A, HOST_ID, "revoked")],
        credentials_after=[credential(CRED_A, HOST_ID, "revoked"), credential(CRED_C, HOST_ID)])


def _reissue_v11_lost_result_retry() -> dict:
    return _reissue_v11(
        "credential-reissue-v11-lost-result-retry-identical",
        "The extended CredentialResult is lost and the client re-sends the IDENTICAL "
        "proof. The broker re-delivers the STORED result verbatim - the same credential_id, "
        "the same key_epoch, the same broker_sig, byte for byte - and never re-reads the "
        "pin: the epoch is the commit snapshot, not a fresh query, and no second "
        "credential is minted. The client adopts the epoch once (PROTOCOL.md 17.2.2).",
        label="v11e", epoch=3, results=2, known_after=3,
        pin_before=pin(key=KEYS["candidate"], key_epoch=3))


def _reissue_v11_stale_result() -> dict:
    return _reissue_v11(
        "credential-reissue-v11-stale-result-does-not-lower-known-epoch",
        "A stale observation never rolls the client's epoch back. The client already knows "
        "epoch 4 (an operator-provided value, read from a later authority restore's reply) "
        "when the re-delivered stored result of an EARLIER commit arrives; that result's "
        "key_epoch is 3, the pin epoch at its own commit. known_epoch is monotone - a "
        "result's epoch is adopted only when greater than the known one - so it stays 4. "
        "The epoch of a result is current only as of its commit; a later authority revision "
        "makes it stale, which a client that uses it for a self revision learns from the "
        "refusal, not from the result (PROTOCOL.md 17.2.2).",
        label="v11f", epoch=3, known_before=4, known_after=4,
        pin_before=pin(key=KEYS["candidate"], key_epoch=3))


def _reissue_v11_refusal_is_final() -> dict:
    return transcript(
        "credential-reissue-v11-refusal-is-final-no-fallback",
        "A refusal on the v1.1 path is final. The subject is suspended(2), so the v1.1 "
        "re-issuance is refused principal_suspended at the commit step (nothing written). "
        "That is a protocol answer from a broker that DOES serve v1.1, not a missing path, "
        "so the client does NOT retry on /enroll/v1: a v1 retry could only repeat the same "
        "refusal without the epoch contract. Only 404/405 trigger the fallback; the "
        "transcript ends here and the client's cached epoch is unchanged (PROTOCOL.md "
        "17.2.2).",
        _reissue_exchange("v11g"), expected="reject", reject_reason="principal_suspended",
        reissue_path="v1.1", known_epoch_before=1, known_epoch_after=1,
        keys=_v11_keys(), pin_before=pin(key=KEYS["candidate"], key_epoch=2, state="suspended"),
        credentials_before=[credential(CRED_A, HOST_ID, "revoked")],
        credentials_after=[credential(CRED_A, HOST_ID, "revoked")])


_chain_roles = ("new_root", "next_root")


def _root_rotation_case(fid: str, description: str, *, chain, artifact_signer,
                        broker_time: str = BROKER_TIME, client_time: str = CLIENT_TIME,
                        reason=None, client_anchor_epoch=None, client_current_root=None,
                        chain_roles=_chain_roles,
                        roles=("authority", "broker", "candidate", "new_root")) -> dict:
    """A transcript whose challenge carries a `root_chain`. Every artifact the
    client must accept — the attestation, its status, and the token — is signed
    by `artifact_signer`, so the fixture turns on the clock rule alone.
    `chain_roles` names the role each link INTRODUCES, in order, so the status
    can be issued by the root the chain actually ends at."""
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"],
                signer=artifact_signer)
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c-" + fid),
                         tok=tok)
    # The STATUS is always issued by the CURRENT root at its epoch — that is
    # what makes a truncated chain unusable; only the attestation and the token
    # exercise the grace window.
    current_role = "authority" if not chain else chain_roles[len(chain) - 1]
    current_epoch = 1 if not chain else chain[-1]["key_epoch"]
    att = attestation(signer=artifact_signer)
    chal = enroll_challenge(enrollment_id=ENROLL_A, nonce_c=nonce("c-" + fid),
                            nonce_b=nonce("b-" + fid), host_id=HOST_ID, root_chain=chain,
                            att=att,
                            status=attestation_status(signer=current_role, about=att,
                                                      root_epoch=current_epoch))
    keys = {role: KEYS[role] for role in roles}
    msgs = [message("EnrollToken", tok), message("EnrollRequest", req),
            message("EnrollChallenge", chal)]
    extra = {}
    if client_anchor_epoch is not None:
        extra["client_anchor_epoch"] = client_anchor_epoch
    if client_current_root is not None:
        extra["client_current_root"] = client_current_root
    if reason is not None:
        return transcript(fid, description, msgs, expected="reject", reject_reason=reason,
                          client_abort=True, states=["challenged"], broker_time=broker_time,
                          client_time=client_time, keys=keys, credentials_before=[],
                          credentials_after=[], **extra)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    res = enroll_result(enrollment_id=ENROLL_A, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_A)
    return transcript(
        fid, description, msgs + [message("EnrollProof", prf), message("EnrollResult", res)],
        states=["challenged", "proof_received", "committing", "committed"],
        broker_time=broker_time, client_time=client_time, keys=keys,
        token_uses_before={TOKEN_A: 0},
        credentials_before=[], credentials_after=[credential(CRED_A, HOST_ID)], **extra)


def _reissue_exchange(label: str, *, host_id: str = HOST_ID, signer: str = "candidate"):
    """One `CredentialRequest` / `CredentialChallenge` / `CredentialProof` triple."""
    req = credential_request(actor_id=ACTOR_ID, host_id=host_id, nonce_c=nonce("c-" + label))
    chal = credential_challenge(nonce_c=nonce("c-" + label), nonce_b=nonce("b-" + label),
                                actor_id=ACTOR_ID, host_id=host_id)
    prf = credential_proof(challenge=chal, signer=signer)
    return [message("CredentialRequest", req), message("CredentialChallenge", chal),
            message("CredentialProof", prf)]


def authority_envelope(etype: str, payload: dict, seq: int, *, event_tag: str,
                       signer: str = "authority") -> dict:
    """A control event on the domain authority principal's stream (§17.2.3),
    carrying a REAL envelope signature over the JCS producer-signed core (§4.7)
    — so a fixture's envelope `sig` and its payload's inner `sig` are both
    verifiable, not placeholders."""
    return _envelope(etype, payload, seq, event_tag=event_tag, signer=signer,
                     actor_id=AUTHORITY_ACTOR_ID, stream_id=AUTHORITY_STREAM_ID,
                     service="trenza-authority")


def _decision_by_non_authority() -> dict:
    """v1 has no capability-style grant: only the root or an attested broker key."""
    req = enroll_request(actor_kind="service", key=KEYS["candidate"], nonce_c=nonce("c-dna"))
    chal = enroll_challenge(enrollment_id=ENROLL_B, nonce_c=nonce("c-dna"),
                            nonce_b=nonce("b-dna"), host_id=HOST_ID, approval_required=True)
    prf = enroll_proof(challenge=chal, actor_kind="service", key=KEYS["candidate"])
    return transcript(
        "enrollment-decision-by-non-authority-rejected",
        "A pending enrollment is approved by a signed enrollment.decision - signed by the "
        "candidate's own key. It is refused: a decision is signed by the domain root or by a "
        "currently attested delegated broker key, and by nothing else. v1 has no "
        "capability-style grant that would let another principal decide, so a principal "
        "cannot approve its own enrollment. The refusal is a Phase A rejection of the EVENT: "
        "it writes nothing, so the record stays pending for a valid decision rather than "
        "failing (PROTOCOL.md 17.2.1, decision authority).",
        [message("EnrollRequest", req), message("EnrollChallenge", chal),
         message("EnrollProof", prf),
         message("EnrollPending", enroll_pending(enrollment_id=ENROLL_B)),
         message("enrollment.decision",
                 enrollment_decision(enrollment_id=ENROLL_B, decision="approve",
                                     signer="candidate"), at=plus(PENDING_AT, 4))],
        expected="reject", reject_reason="authority_invalid",
        states=["challenged", "proof_received", "pending"],
        credentials_before=[], credentials_after=[])


def _pending_commit_window(fid: str, description: str, *, commit_at: str,
                           expected: str = "reject") -> dict:
    """One pending enrollment whose approval is signed by the DELEGATED broker
    key, with attestation A expiring two seconds after `client_time`. The
    challenge is ISSUED inside A's window; only the instant of the commit —
    where the decision is applied and the identity is pinned — moves between the
    fixtures, so the pair isolates the authority check at the commit's own
    instant (§17.2.1, action-local instants)."""
    att = attestation(valid_until=ATT_VALID_UNTIL_SOON)
    req = enroll_request(actor_kind="service", key=KEYS["candidate"], nonce_c=nonce("c-" + fid))
    chal = enroll_challenge(enrollment_id=ENROLL_B, nonce_c=nonce("c-" + fid),
                            nonce_b=nonce("b-" + fid), host_id=HOST_ID, att=att,
                            approval_required=True)
    prf = enroll_proof(challenge=chal, actor_kind="service", key=KEYS["candidate"])
    decision = enrollment_decision(enrollment_id=ENROLL_B, decision="approve",
                                   delegation=["service"], signer="broker")
    msgs = [message("EnrollRequest", req), message("EnrollChallenge", chal),
            message("EnrollProof", prf),
            message("EnrollPending", enroll_pending(enrollment_id=ENROLL_B)),
            # The broker refuses to apply the decision, so no broker-signed
            # message follows to carry the instant: the ENTRY states it.
            message("enrollment.decision", decision,
                    at=None if expected == "accept" else commit_at)]
    if expected == "reject":
        return transcript(fid, description, msgs, expected="reject",
                          reject_reason="authority_invalid",
                          states=["challenged", "proof_received", "pending"],
                          credentials_before=[], credentials_after=[])
    res = enroll_result(enrollment_id=ENROLL_B, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_B, pinned_at=commit_at)
    return transcript(fid, description, msgs + [message("EnrollResult", res)],
                      states=["challenged", "proof_received", "pending", "approved",
                              "committing", "committed"],
                      credentials_before=[], credentials_after=[credential(CRED_B, HOST_ID)])


def _pending_commit_under_renewed_attestation() -> dict:
    """The renewal ON THE WIRE. The `EnrollChallenge` presents A, whose window
    closes two seconds after `client_time`; the proof is retained pending, the
    decision arrives, and the commit lands five seconds past A. The client
    recovers the result through a status exchange whose `EnrollStatusChallenge`
    presents A' — the SAME `broker_key` over a later window — with a fresh status
    naming A' and the applicable (empty) chain.

    Both A and A' are therefore attestations the CLIENT has seen and verified
    against its anchor, and the effective one at the commit's own instant is A'.
    There is no transcript-level history: authority is verifiable from the wire
    (§17.2.1, action-local instants; §17.2.3)."""
    fid = "enrollment-pending-commit-under-renewed-attestation-accepted"
    att = attestation(valid_until=ATT_VALID_UNTIL_SOON)
    renewed = attestation(not_before=ATT_RENEWED_NOT_BEFORE)
    req = enroll_request(actor_kind="service", key=KEYS["candidate"], nonce_c=nonce("c-" + fid))
    chal = enroll_challenge(enrollment_id=ENROLL_B, nonce_c=nonce("c-" + fid),
                            nonce_b=nonce("b-" + fid), host_id=HOST_ID, att=att,
                            approval_required=True)
    prf = enroll_proof(challenge=chal, actor_kind="service", key=KEYS["candidate"])
    decision = enrollment_decision(enrollment_id=ENROLL_B, decision="approve",
                                   delegation=["service"], signer="broker")
    res = enroll_result(enrollment_id=ENROLL_B, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_B, pinned_at=COMMIT_AFTER_ATT)
    return transcript(
        fid,
        "A pending enrollment whose commit lands five seconds past attestation A's "
        "valid_until, at a broker whose authority renewed it: A' carries the SAME broker_key "
        "over a later window. The renewal is not declared out of band - it is PRESENTED, in "
        "the EnrollStatusChallenge of the status exchange the client recovers the result "
        "through, with a fresh status naming A' and the applicable chain. A client judges a "
        "broker action only against attestations the broker put on the wire and it verified "
        "against its anchor, and the effective one at the commit's own instant is A', so the "
        "commit is authorized and the result is delivered. Renewal under the same key is how "
        "an exchange survives an expiry boundary without a key change. After a mid-exchange "
        "KEY change, each broker_sig must verify against the attested key that is effective "
        "at its own action (PROTOCOL.md 17.2.1, action-local instants; 17.2.3, authority from the wire).",
        [message("EnrollRequest", req), message("EnrollChallenge", chal),
         message("EnrollProof", prf),
         message("EnrollPending", enroll_pending(enrollment_id=ENROLL_B)),
         message("enrollment.decision", decision)]
        + status_poll(enrollment_id=ENROLL_B, label="renewed", state="committed", result=res,
                      at=RENEWED_CHALLENGE_AT, att=renewed,
                      status=attestation_status(about=renewed),
                      received_at=RENEWED_RECEIVED_AT, answered_at=RENEWED_ANSWER_AT),
        states=["challenged", "proof_received", "pending", "approved", "committing",
                "committed"],
        credentials_before=[], credentials_after=[credential(CRED_B, HOST_ID)])


def _direct_commit_after_attestation_expiry() -> dict:
    """No pending path at all: a direct token enrollment whose commit — the same
    action as processing the proof — is what the expired attestation gates."""
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c-dbae"),
                         tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_A, nonce_c=nonce("c-dbae"),
                            nonce_b=nonce("b-dbae"), host_id=HOST_ID,
                            att=attestation(valid_until=ATT_VALID_UNTIL_SOON))
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    return transcript(
        "enrollment-direct-commit-after-attestation-expiry-rejected",
        "A direct token enrollment - no approval, no decision - whose challenge is issued "
        "well inside the broker's attestation and whose proof reaches the broker after it "
        "has lapsed. For a direct enrollment, processing the proof IS the commit, so the "
        "instant that governs is the proof entry's own: the client's window check at "
        "client_time still passes and the broker's authority at the commit does not. "
        "Committing an identity is a broker-side action like any other, so the exchange is "
        "refused with authority_invalid before the token is even accounted. The refusal "
        "writes nothing, and that includes the proof itself: authority_invalid is the first "
        "broker-side check, before the signature, so the proof is never received - no nonce "
        "is consumed, no actor.id is allocated, no credential is issued, and the record ends "
        "where it stood, challenged. The client starts over with a fresh challenge that "
        "presents the renewal (PROTOCOL.md 17.2.1, check order and what a refusal writes; "
        "17.2.3).",
        [message("EnrollToken", tok), message("EnrollRequest", req),
         message("EnrollChallenge", chal), message("EnrollProof", prf, at=COMMIT_AFTER_ATT)],
        expected="reject", reject_reason="authority_invalid",
        states=["challenged"], token_uses_before={TOKEN_A: 0},
        credentials_before=[], credentials_after=[])


def _proof_after_challenge_expiry() -> dict:
    """The challenge was issued inside its own window; the PROOF arrives after it."""
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c-pace"),
                         tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_A, nonce_c=nonce("c-pace"),
                            nonce_b=nonce("b-pace"), host_id=HOST_ID)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    return transcript(
        "enrollment-proof-processed-after-challenge-expiry-rejected",
        "The challenge's own broker_time is well inside its expires_at, and the broker "
        "observes the proof answering it a minute after that deadline. A challenge's expiry "
        "is judged at the instant of the action that CONSUMES it - processing the proof - "
        "not at the instant it was issued and not at one transcript-wide time, so the "
        "exchange is challenge_expired. Without action-local instants a broker could hold a "
        "proof indefinitely and still commit it under the clock it stamped on the challenge "
        "(PROTOCOL.md 17.2.1, check order; action-local instants).",
        [message("EnrollToken", tok), message("EnrollRequest", req),
         message("EnrollChallenge", chal),
         message("EnrollProof", prf, at=PROOF_AFTER_CHALLENGE)],
        expected="reject", reject_reason="challenge_expired",
        states=["challenged", "proof_received", "failed"], token_uses_before={TOKEN_A: 0},
        credentials_before=[], credentials_after=[])


def _proof_on_other_connection() -> dict:
    """The enrollment proof presented on a connection that never held the nonce."""
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c-poc"))
    chal = enroll_challenge(enrollment_id=ENROLL_A, nonce_c=nonce("c-poc"),
                            nonce_b=nonce("b-poc"), host_id=HOST_ID)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"])
    return transcript(
        "enrollment-proof-on-other-connection-rejected",
        "The broker issues the EnrollChallenge on connection c1 and a perfectly valid, "
        "candidate-signed EnrollProof answering it arrives on c2. Every broker-issued nonce_b "
        "is bound to the connection it was issued on - the loopback socket connection, or the "
        "authenticated TLS session off-host - so an answer is accepted only there. The proof "
        "is refused with session_mismatch and yields nothing, while nonce_b stays unconsumed "
        "for c1: an attacker who captures a proof in flight cannot redeem it on a connection "
        "of its own, and the legitimate client is not locked out by the attempt. The refusal "
        "writes nothing, so the record stays challenged "
        "(PROTOCOL.md 17.2.1, session binding).",
        [message("EnrollRequest", req, conn="c1"), message("EnrollChallenge", chal, conn="c1"),
         message("EnrollProof", prf, conn="c2")],
        expected="reject", reject_reason="session_mismatch", states=["challenged"],
        credentials_before=[], credentials_after=[])


def _credential_proof_on_other_connection() -> dict:
    """The same rule on the re-issuance path, where the prize is a credential."""
    req = credential_request(actor_id=ACTOR_ID, host_id=HOST_ID, nonce_c=nonce("c-cpoc"))
    chal = credential_challenge(nonce_c=nonce("c-cpoc"), nonce_b=nonce("b-cpoc"),
                                actor_id=ACTOR_ID, host_id=HOST_ID)
    prf = credential_proof(challenge=chal)
    return transcript(
        "credential-proof-on-other-connection-rejected",
        "A credential re-issuance whose CredentialChallenge is issued on c1 and whose "
        "pinned-key CredentialProof answers it on c2. Session binding is the same rule on the "
        "recovery path, where the answer would hand back a transport credential: the proof is "
        "refused with session_mismatch, no credential is issued and none is revoked, so the "
        "ledger is exactly what it was. Recovery therefore needs the private key AND the "
        "connection the broker challenged (PROTOCOL.md 17.2.1 session binding, 17.2.2).",
        [message("CredentialRequest", req, conn="c1"),
         message("CredentialChallenge", chal, conn="c1"),
         message("CredentialProof", prf, conn="c2")],
        expected="reject", reject_reason="session_mismatch",
        keys={"authority": KEYS["authority"], "broker": KEYS["broker"],
              "candidate": KEYS["candidate"]},
        pin_before=pin(key=KEYS["candidate"]),
        credentials_before=[credential(CRED_A, HOST_ID)],
        credentials_after=[credential(CRED_A, HOST_ID)])


def _superseded_attestation_status(fid: str, description: str, *, digest: str,
                                   revoked: bool = False) -> dict:
    """A challenge whose fresh, anchor-signed status names an attestation OTHER
    than the one presented: it proves nothing about this one, so it counts as
    absent (§17.2.1, the status names its attestation)."""
    att = attestation()
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c-" + fid))
    chal = enroll_challenge(enrollment_id=ENROLL_A, nonce_c=nonce("c-" + fid),
                            nonce_b=nonce("b-" + fid), host_id=HOST_ID, att=att,
                            status=attestation_status(digest=digest, revoked=revoked))
    return transcript(
        fid, description,
        [message("EnrollRequest", req), message("EnrollChallenge", chal)],
        expected="reject", reject_reason="attestation_stale", client_abort=True,
        states=["challenged"], credentials_before=[], credentials_after=[])


def _attestation_round_trip() -> dict:
    """The portable artifact, proven: the logged event's payload IS the object
    the challenge carries (§17.2.1, §17.2.3)."""
    artifact = attestation()
    event = authority_envelope("authority.attestation", artifact, 4, event_tag="EVATTRT")
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c-rt"),
                         tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_C, nonce_c=nonce("c-rt"), nonce_b=nonce("b-rt"),
                            host_id=HOST_ID, att=artifact)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    res = enroll_result(enrollment_id=ENROLL_C, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_A)
    return transcript(
        "authority-attestation-artifact-round-trip",
        "The attestation is ONE object in two places. The authority.attestation control event "
        "on the authority principal's stream carries the portable artifact as its payload - "
        "inner sig included - under the ordinary envelope sig of 4.7; the EnrollChallenge "
        "carries that payload verbatim. The validator deep-compares the two and verifies both "
        "signatures against the anchor, so a bootstrap client that cannot read the log and a "
        "peer that replays it reach the same verdict from the same bytes "
        "(PROTOCOL.md 17.2.1, 17.2.3).",
        [message("EnrollToken", tok), message("EnrollRequest", req),
         message("EnrollChallenge", chal), message("EnrollProof", prf),
         message("EnrollResult", res)],
        logged_event=event, token_uses_before={TOKEN_A: 0},
        states=["challenged", "proof_received", "committing", "committed"],
        credentials_before=[], credentials_after=[credential(CRED_A, HOST_ID)])


def _offhost(fid: str, description: str, *, tls_key: str = TLS_KEY, reason=None) -> dict:
    """An off-host enrollment: TLS, and the preflight before any secret."""
    att, status = attestation(), attestation_status()
    hello = enroll_hello(nonce_h=nonce("h-" + fid))
    result = enroll_hello_result(nonce_h=nonce("h-" + fid), att=att, status=status)
    msgs = [message("EnrollHello", hello), message("EnrollHelloResult", result)]
    if reason is not None:
        # The client refuses at the preflight: the broker never created an
        # enrollment record, so there is no state walk at all.
        return transcript(fid, description, msgs, expected="reject", reject_reason=reason,
                          client_abort=True, channel="offhost", tls_key=tls_key,
                          credentials_before=[], credentials_after=[])
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c-" + fid),
                         tok=tok, host={"id": HOST_ID})
    chal = enroll_challenge(enrollment_id=ENROLL_A, nonce_c=nonce("c-" + fid),
                            nonce_b=nonce("b-" + fid), host_id=HOST_ID, att=att, status=status)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    res = enroll_result(enrollment_id=ENROLL_A, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_A)
    return transcript(
        fid, description,
        msgs + [message("EnrollToken", tok), message("EnrollRequest", req),
                message("EnrollChallenge", chal), message("EnrollProof", prf),
                message("EnrollResult", res)],
        channel="offhost", tls_key=tls_key, token_uses_before={TOKEN_A: 0},
        states=["challenged", "proof_received", "committing", "committed"],
        credentials_before=[], credentials_after=[credential(CRED_A, HOST_ID)])


def _offhost_request_on_unpreflighted_connection() -> dict:
    """The preflight ran on c1; the enrollment request arrives on c2, a connection
    the client never authenticated — the metadata-only split a relay or a
    careless client would produce. Every signature is genuine."""
    fid = "enrollment-offhost-request-on-unpreflighted-connection-rejected"
    att, status = attestation(), attestation_status()
    hello = enroll_hello(nonce_h=nonce("h-" + fid))
    result = enroll_hello_result(nonce_h=nonce("h-" + fid), att=att, status=status)
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c-" + fid),
                         tok=tok, host={"id": HOST_ID})
    return transcript(
        fid,
        "Off-host, the preflight binds exactly the TLS connection it ran on. Here the "
        "EnrollHello / EnrollHelloResult preflight completes on connection c1 and the token "
        "and EnrollRequest then travel on c2, a connection whose peer the client never "
        "authenticated from its anchor. Every signature is genuine; only the delivery "
        "differs. The broker refuses the request on the unauthenticated connection with "
        "session_mismatch before it examines anything else about it - no challenge is "
        "issued, no record is created, the token is not accounted - and a client that wants "
        "to use c2 runs a fresh preflight there first (PROTOCOL.md 17.2.1, server "
        "authentication before any secret crosses the channel).",
        [message("EnrollHello", hello, conn="c1"), message("EnrollHelloResult", result, conn="c1"),
         message("EnrollToken", tok, conn="c2"), message("EnrollRequest", req, conn="c2")],
        expected="reject", reject_reason="session_mismatch", channel="offhost", tls_key=TLS_KEY,
        token_uses_before={TOKEN_A: 0}, credentials_before=[], credentials_after=[])


def _offhost_fresh_preflight_on_second_connection() -> dict:
    """A whole enrollment on c1, then a result recovery on a NEW connection c2
    that runs its own preflight first — the lawful multi-connection shape."""
    fid = "enrollment-offhost-fresh-preflight-on-second-connection-accepted"
    att, status = attestation(), attestation_status()
    hello = enroll_hello(nonce_h=nonce("h-" + fid))
    result = enroll_hello_result(nonce_h=nonce("h-" + fid), att=att, status=status)
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c-" + fid),
                         tok=tok, host={"id": HOST_ID})
    chal = enroll_challenge(enrollment_id=ENROLL_A, nonce_c=nonce("c-" + fid),
                            nonce_b=nonce("b-" + fid), host_id=HOST_ID, att=att, status=status)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    res = enroll_result(enrollment_id=ENROLL_A, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_A, pinned_at=BROKER_TIME)
    hello2 = enroll_hello(nonce_h=nonce("h2-" + fid))
    result2 = enroll_hello_result(nonce_h=nonce("h2-" + fid), att=att, status=status,
                                  broker_time=POLL_AT[0])
    return transcript(
        fid,
        "The lawful multi-connection shape off-host: the preflight and the whole enrollment "
        "run on connection c1, the reply is lost, and the client recovers the result later "
        "on a NEW connection c2 - which it first authenticates with its own fresh "
        "EnrollHello / EnrollHelloResult preflight, so the status request, the challenge the "
        "broker issues on c2, the signed poll and the re-delivered result all travel on an "
        "authenticated connection. Each preflight binds only the connection it ran on; a "
        "second connection is never covered by the first (PROTOCOL.md 17.2.1, server "
        "authentication; result recovery).",
        [message("EnrollHello", hello), message("EnrollHelloResult", result),
         message("EnrollToken", tok), message("EnrollRequest", req),
         message("EnrollChallenge", chal), message("EnrollProof", prf),
         message("EnrollResult", res),
         message("EnrollHello", hello2, conn="c2"),
         message("EnrollHelloResult", result2, conn="c2")]
        + status_poll(enrollment_id=ENROLL_A, label="c2-" + fid, state="committed",
                      at=POLL_AT[0], conn="c2", att=att, status=status, result=res),
        channel="offhost", tls_key=TLS_KEY, token_uses_before={TOKEN_A: 0},
        states=["challenged", "proof_received", "committing", "committed"],
        credentials_before=[], credentials_after=[credential(CRED_A, HOST_ID)])


# --- closed value domains: `message_malformed` (§17.2.1) ----------------------
# A nonce is 16 bytes as canonical unpadded base64url — 22 characters whose four
# trailing pad bits are zero. These build the four ways that can be false while
# the signature over the message stays perfectly valid.

def nonce_wrong_alphabet(label: str) -> str:
    """The same 22 characters with one outside the base64url alphabet: the
    standard-base64 `+`, the classic spelling mistake."""
    return nonce(label)[:-1] + "+"


def nonce_padded(label: str) -> str:
    """The canonical nonce with its base64 padding restored: one value, two
    spellings — which is exactly what the canonical form forbids."""
    return nonce(label) + "=="


def nonce_wrong_length(label: str) -> str:
    """24 characters of the alphabet: canonical base64url for 18 bytes, so only
    the LENGTH is wrong — a nonce is 16 bytes, not "some bytes"."""
    return nonce(label) + "AA"


def nonce_noncanonical(label: str) -> str:
    """22 characters of the alphabet whose trailing pad bits are NOT zero, so
    the string does not re-encode to itself: a second spelling of one nonce."""
    value = nonce(label)[:-1] + "B"
    assert len(value) == 22 and value[-1] not in "AQgw", value
    return value


def _malformed_client_message(fid: str, description: str, messages: list, **fields) -> dict:
    """A message the BROKER receives with a member outside its closed value
    domain. The broker refuses it (`message_malformed`) before opening a record,
    so the transcript walks no enrollment state machine and declares no
    `client_abort`: the refusing side is the receiving side (§17.2.1)."""
    return transcript(fid, description, messages, expected="reject",
                      reject_reason="message_malformed", credentials_before=[],
                      credentials_after=[], **fields)


def _malformed_challenge(fid: str, description: str, **mutation) -> dict:
    """A challenge the broker SIGNED over a member outside its closed value
    domain. Every signature verifies; the CLIENT refuses the message it received
    and sends no proof, so the broker's record stays at `challenged`."""
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c-" + fid))
    chal = resigned("broker",
                    enroll_challenge(enrollment_id=ENROLL_A, nonce_c=nonce("c-" + fid),
                                     nonce_b=nonce("b-" + fid), host_id=HOST_ID),
                    "broker_sig", **mutation)
    return transcript(fid, description,
                      [message("EnrollRequest", req), message("EnrollChallenge", chal)],
                      expected="reject", reject_reason="message_malformed", client_abort=True,
                      states=["challenged"], credentials_before=[], credentials_after=[])


def _malformed_policy(fid: str, description: str, **policy) -> dict:
    return _malformed_challenge(fid, description,
                                policy={"allowed_algs": ["ed25519", "es256"],
                                        "token_required": False, "approval_required": False,
                                        **policy})


def _credential_from_upgraded_anchor() -> dict:
    """A credential re-issuance judged from an anchor the client already upgraded."""
    chain = [root_rotation(key_epoch=2, new_key=KEYS["new_root"], grace_until=GRACE_PASSED)]
    att = attestation(signer="new_root")
    status = attestation_status(signer="new_root", about=att, root_epoch=2)
    req = credential_request(actor_id=ACTOR_ID, host_id=HOST_ID, nonce_c=nonce("c-cua"))
    chal = credential_challenge(nonce_c=nonce("c-cua"), nonce_b=nonce("b-cua"),
                                actor_id=ACTOR_ID, host_id=HOST_ID, att=att, status=status,
                                root_chain=chain)
    prf = credential_proof(challenge=chal)
    return transcript(
        "credential-reissue-from-upgraded-anchor-accepted",
        "A credential re-issuance judged from an anchor the client has ALREADY upgraded to "
        "epoch 2. The chain is re-verified in full from the immutable GENESIS anchor - link "
        "one against it, never a suffix - and accepted because it ends at the epoch the "
        "client holds; the attestation and its status are the new root's. The recovery path "
        "and the enrollment path read the same anchor state (PROTOCOL.md 17.2.1, 17.2.3).",
        [message("CredentialRequest", req), message("CredentialChallenge", chal),
         message("CredentialProof", prf),
         message("CredentialResult",
                 credential_result(credential_id=CRED_C, host_id=HOST_ID))],
        client_anchor_epoch=2, client_current_root="new_root",
        keys={"authority": KEYS["authority"], "broker": KEYS["broker"],
              "candidate": KEYS["candidate"], "new_root": KEYS["new_root"]},
        pin_before=pin(key=KEYS["candidate"]),
        credentials_before=[credential(CRED_A, HOST_ID)],
        credentials_after=[credential(CRED_A, HOST_ID, "revoked"),
                           credential(CRED_C, HOST_ID)])


# --- the mid-exchange REKEY: one key per action (§17.2.1, §17.2.3) ------------
# Attestation A names `broker`; B names `broker_next` over a window that opens at
# REKEY_ACTIVATES. Both are presented on the wire, both chain to the anchor, and
# both carry a fresh status naming their own digest, so nothing about either is
# doubtful: what separates the fixtures is WHICH key signs each action.

_REKEY_KEYS = {"authority": KEYS["authority"], "broker": KEYS["broker"],
               "broker_next": KEYS["broker_next"], "candidate": KEYS["candidate"]}


def _rekey_attestations() -> tuple:
    """`(A, B)`: the same broker, the same domain, a later window and ANOTHER
    delegated key."""
    return attestation(), attestation(broker_key=KEYS["broker_next"],
                                      not_before=REKEY_ACTIVATES)


def _mid_exchange_rekey(fid: str, description: str, *, response_signer: str,
                        expected: str = "accept") -> dict:
    """Two recovery polls of one committed record, across a rekey. The first
    presents A and is answered before B opens; the second presents B — and is
    signed by B, because a bootstrap-carrying message carries the key that
    authenticates it — and is answered AFTER B is effective. Only the answer's
    signer differs between the two fixtures."""
    att_a, att_b = _rekey_attestations()
    res = enroll_result(enrollment_id=ENROLL_C, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_A, pinned_at=BROKER_TIME)
    first = status_poll(enrollment_id=ENROLL_C, label="rekey-a", state="committed", result=res,
                        at=POLL_AT[0], att=att_a, status=attestation_status(about=att_a))
    second = status_poll(enrollment_id=ENROLL_C, label="rekey-b", state="committed", result=res,
                         at=REKEY_POLL_AT, att=att_b, status=attestation_status(about=att_b),
                         received_at=plus(REKEY_POLL_AT, 1), answered_at=plus(REKEY_POLL_AT, 1),
                         challenge_signer="broker_next", response_signer=response_signer)
    outcome = ({} if expected == "accept"
               else dict(expected="reject", reject_reason="broker_unanchored",
                         client_abort=True))
    return transcript(fid, description, first + second, keys=_REKEY_KEYS,
                      **dict(_RECOVERED_RECORD, broker_time=POLL_AT[0]), **outcome)


def _mid_exchange_rekey_decision() -> dict:
    """The other half of the rule: a decision applied by the SUPERSEDED delegated
    key. Every broker-signed message here is signed by the key effective at its
    own instant — A before the rekey, B after — so the exchange reaches the
    decision, and the decision alone carries A's key at a commit instant where B
    is effective."""
    fid = "enrollment-mid-exchange-rekey-decision-by-superseded-key-rejected"
    att_a, att_b = _rekey_attestations()
    req = enroll_request(actor_kind="service", key=KEYS["candidate"], nonce_c=nonce("c-" + fid))
    chal = enroll_challenge(enrollment_id=ENROLL_B, nonce_c=nonce("c-" + fid),
                            nonce_b=nonce("b-" + fid), host_id=HOST_ID, att=att_a,
                            status=attestation_status(about=att_a), approval_required=True)
    prf = enroll_proof(challenge=chal, actor_kind="service", key=KEYS["candidate"])
    decision = enrollment_decision(enrollment_id=ENROLL_B, decision="approve",
                                   delegation=["service"], signer="broker")
    return transcript(
        fid,
        "A pending enrollment at a broker that REKEYED mid-exchange: attestation A names the "
        "broker_key the challenge and the EnrollPending are signed with, and B - presented in "
        "the EnrollStatusChallenge of the poll that follows, with its own fresh status - names "
        "another delegated key over a window that opens before the decision is applied. Every "
        "broker-signed message carries the key effective at its own instant, so the exchange "
        "runs; the enrollment.decision does not. Applying a decision and pinning the identity "
        "are ONE action, and the only delegated key with authority at that instant is the "
        "broker_key of the attestation effective THERE - B's. A decision signed by the key B "
        "superseded is authority_invalid however recently A was attested and however well the "
        "signature verifies: supersession is permanent, and the union of the keys seen in an "
        "exchange authorises nothing. The Phase A refusal writes nothing, so the record stays "
        "pending for a valid decision (PROTOCOL.md 17.2.1, decision authority; 17.2.3).",
        [message("EnrollRequest", req), message("EnrollChallenge", chal),
         message("EnrollProof", prf),
         message("EnrollPending", enroll_pending(enrollment_id=ENROLL_B))]
        + status_poll(enrollment_id=ENROLL_B, label="rekey-dec", state="pending",
                      at=REKEY_POLL_AT, att=att_b, status=attestation_status(about=att_b),
                      received_at=plus(REKEY_POLL_AT, 1), answered_at=plus(REKEY_POLL_AT, 1),
                      challenge_signer="broker_next", response_signer="broker_next")
        + [message("enrollment.decision", decision, at=REKEY_DECISION_AT)],
        expected="reject", reject_reason="authority_invalid",
        states=["challenged", "proof_received", "pending"], keys=_REKEY_KEYS,
        credentials_before=[], credentials_after=[])


# --- the held root pair advances WITHIN an exchange (§17.2.1) -----------------
# Two rotations the domain really made: epoch 2 introduces `new_root` and epoch 3
# `next_root`, each signed by the root before it, both deadlines passed so only
# the newest root of a chain is accepted. A client that opens at the genesis
# anchor upgrades from the first chain it accepts and holds THAT pair for the
# rest of the exchange.

def _root_chain_links() -> tuple:
    return (root_rotation(key_epoch=2, new_key=KEYS["new_root"], grace_until=GRACE_PASSED),
            root_rotation(key_epoch=3, new_key=KEYS["next_root"], grace_until=GRACE_PASSED,
                          signer="new_root"))


_ROOT_CHAIN_KEYS = {"authority": KEYS["authority"], "broker": KEYS["broker"],
                    "candidate": KEYS["candidate"], "new_root": KEYS["new_root"],
                    "next_root": KEYS["next_root"]}


def _multi_bootstrap_root_rollback() -> dict:
    """The rollback the in-exchange pair closes: a first challenge that advances
    the client to epoch 3, then a second carrying a perfectly valid chain that
    ends at epoch 2."""
    rot2, rot3 = _root_chain_links()
    at_three = attestation(signer="next_root")
    # The epoch-2 bootstrap activates later, so the two presented attestations
    # never share a `not_before` (which would be the ambiguous pair of §17.2.3).
    at_two = attestation(signer="new_root", not_before=POLL_AT[1])
    res = enroll_result(enrollment_id=ENROLL_C, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_A, pinned_at=BROKER_TIME)
    return transcript(
        "enrollment-multi-bootstrap-root-rollback-rejected",
        "Two recovery polls on one exchange. The first EnrollStatusChallenge carries the "
        "domain's whole rotation history - genesis to epoch 2 to epoch 3, every link signed by "
        "the root before it - with the attestation and the fresh status of the epoch-3 root, so "
        "the client verifies it from its genesis anchor and ADVANCES its (root, root_epoch) "
        "pair to epoch 3. The second challenge then presents a chain that is equally well "
        "signed and stops at epoch 2, with a real epoch-2 attestation and a real epoch-2 "
        "status. Nothing in that message is forged: it is simply an older history, and a client "
        "that has already upgraded never goes back to it. The held pair advances WITHIN an "
        "exchange exactly as it does across them, so the second challenge is refused with "
        "broker_unanchored and the client aborts before it answers. Otherwise one exchange "
        "would be a rollback window: show the current chain once, then serve everything else "
        "under a superseded root (PROTOCOL.md 17.2.1, client anchor state; 17.2.3).",
        status_poll(enrollment_id=ENROLL_C, label="roots-fwd", state="committed", result=res,
                    at=POLL_AT[0], att=at_three, root_chain=[rot2, rot3],
                    status=attestation_status(signer="next_root", about=at_three, root_epoch=3))
        + status_poll(enrollment_id=ENROLL_C, label="roots-back", at=REKEY_POLL_AT, att=at_two,
                      root_chain=[rot2], received_at=plus(REKEY_POLL_AT, 1), answered=False,
                      status=attestation_status(signer="new_root", about=at_two,
                                                root_epoch=2))[:2],
        expected="reject", reject_reason="broker_unanchored", client_abort=True,
        keys=_ROOT_CHAIN_KEYS, **dict(_RECOVERED_RECORD, broker_time=POLL_AT[0]))


def _multi_bootstrap_root_forward() -> dict:
    """The sibling that must still pass: the same chain repeated verbatim, then
    one that rotates on."""
    rot2, rot3 = _root_chain_links()
    at_two = attestation(signer="new_root")
    at_three = attestation(signer="next_root", not_before=POLL_AT[2])
    res = enroll_result(enrollment_id=ENROLL_C, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_A, pinned_at=BROKER_TIME)
    epoch_two = dict(att=at_two, root_chain=[rot2],
                     status=attestation_status(signer="new_root", about=at_two, root_epoch=2))
    return transcript(
        "enrollment-multi-bootstrap-root-forward-accepted",
        "Three recovery polls on one exchange, and the client's held pair only ever moves "
        "forward. The first EnrollStatusChallenge carries the epoch-2 chain and upgrades the "
        "client from its genesis anchor; the second repeats that chain VERBATIM and is accepted "
        "unchanged - a chain that ends exactly at the held epoch passes through the held pair, "
        "so re-presenting it is not a rollback; the third carries the epoch-2 and epoch-3 links "
        "and advances the client again, with the epoch-3 root's attestation and status. "
        "Advancing the pair inside an exchange is what refuses the rollback in the sibling "
        "fixture, and this transcript is what stops that rule from freezing a client on the "
        "epoch it first saw (PROTOCOL.md 17.2.1, client anchor state; 17.2.3).",
        status_poll(enrollment_id=ENROLL_C, label="roots-open", state="committed", result=res,
                    at=POLL_AT[0], **epoch_two)
        + status_poll(enrollment_id=ENROLL_C, label="roots-same", state="committed", result=res,
                      at=POLL_AT[1], **epoch_two)
        + status_poll(enrollment_id=ENROLL_C, label="roots-next", state="committed", result=res,
                      at=POLL_AT[2], att=at_three, root_chain=[rot2, rot3],
                      received_at=plus(POLL_AT[2], 1),
                      status=attestation_status(signer="next_root", about=at_three,
                                                root_epoch=3)),
        keys=_ROOT_CHAIN_KEYS, **dict(_RECOVERED_RECORD, broker_time=POLL_AT[0]))


# --- The record deadline (PROTOCOL.md §17.2.1, §17.2.2) -----------------
#
# Two clocks that never stand in for each other: the NONCE window (a challenge's
# `expires_at`, `enrollment_challenge_expiry`) and the RECORD deadline D
# (`enrollment_expiry`, ENROLLMENT_EXPIRES here). A record is live for t < D and
# `expired` for t >= D; every status poll below is a challenge issued INSIDE its
# own nonce window and answered at the instant that decides the record's state.

DEADLINE_CHALLENGE_AT = plus(ENROLLMENT_EXPIRES, -2)       # a status challenge, 2 s before D
DEADLINE_RECEIVED_AT = plus(ENROLLMENT_EXPIRES, -1.5)      # the client's clock at its receipt
EARLY_POLL_AT = "2026-09-07T12:30:00.000Z"                 # a poll well before D
ACTOR_ID_2 = ulid("ACT2")
CRED_E = ulid("CRDE")


def _deadline_poll(label: str, *, state: str, answered_at: str, result=None,
                   at: str = DEADLINE_CHALLENGE_AT, received_at: str = DEADLINE_RECEIVED_AT,
                   enrollment_id: str = ENROLL_C) -> list:
    return status_poll(enrollment_id=enrollment_id, label=label, state=state, result=result,
                       at=at, answered_at=answered_at, received_at=received_at)


def _delivered_before_deadline(label: str, *, enrollment_id: str = ENROLL_C,
                               credential_id: str = CRED_A, host_id: str = HOST_ID) -> list:
    """A poll well before D that delivers the stored result: the record is live,
    the key holder has the credential, and has not yet used it."""
    res = enroll_result(enrollment_id=enrollment_id, actor_id=ACTOR_ID, host_id=host_id,
                        credential_id=credential_id, pinned_at=BROKER_TIME)
    return status_poll(enrollment_id=enrollment_id, label=label, state="committed",
                       result=res, at=EARLY_POLL_AT, received_at=plus(EARLY_POLL_AT, 0.5))


def _deadline_family(fid: str, description: str, *, answered_at: str, state: str) -> dict:
    """One recovery poll at one instant around D, about a committed record that
    was never activated. Before D the answer is the stored result; at D and
    after, `expired` and no result - while the poll's own nonce is still inside
    its window in every case."""
    early = _delivered_before_deadline(fid)
    if state == "committed":
        res = enroll_result(enrollment_id=ENROLL_C, actor_id=ACTOR_ID, host_id=HOST_ID,
                            credential_id=CRED_A, pinned_at=BROKER_TIME)
        msgs = _deadline_poll(fid, state="committed", result=res, answered_at=answered_at)
        states = ["challenged", "proof_received", "committing", "committed"]
        after = [credential(CRED_A, HOST_ID)]
        extra = {}
    else:
        msgs = early + _deadline_poll(fid + "-d", state="expired", answered_at=answered_at)
        states = ["challenged", "proof_received", "committing", "committed", "expired"]
        after = [credential(CRED_A, HOST_ID, "revoked")]
        extra = {"pin_after": pin(key=KEYS["candidate"])}
    return transcript(
        fid, description, msgs,
        states=states, pin_before=pin(key=KEYS["candidate"]),
        record_expires_at=ENROLLMENT_EXPIRES, record_credential_id=CRED_A,
        broker_time=EARLY_POLL_AT if state != "committed" else DEADLINE_CHALLENGE_AT,
        client_time=plus(EARLY_POLL_AT, 0.5) if state != "committed" else DEADLINE_RECEIVED_AT,
        credentials_before=[credential(CRED_A, HOST_ID)], credentials_after=after, **extra)


def _initial_expiry() -> dict:
    """The whole initial-enrollment story: commit, result delivered, never used,
    expired at D. The pin, the key and the token use stand."""
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c-ie"),
                         tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_C, nonce_c=nonce("c-ie"),
                            nonce_b=nonce("b-ie"), host_id=HOST_ID)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    res = enroll_result(enrollment_id=ENROLL_C, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_A)
    return transcript(
        "enrollment-committed-unactivated-expires-at-record-deadline",
        "An initial token enrollment commits and its EnrollResult is delivered - and the "
        "client never uses the credential. The record's deadline is D = the first "
        "challenge's broker_time plus enrollment_expiry (one hour here, seven days by "
        "default), a clock of its own: the challenge's expires_at is the nonce window and "
        "is long past, and the status challenge below is issued two seconds BEFORE D and "
        "answered AT D with its own nonce still redeemable. The state is judged at the "
        "answer's instant and t = D is the expired side, so the poll answers expired with no "
        "result: the committed record became expired (committed -> expired), its own "
        "credential is revoked - the ledger shows it - and the stored result is no longer "
        "deliverable. The exchange ended, the identity did not: pin_after is the pin the "
        "commit wrote, pinned and unchanged, and the key stays owned by it for good "
        "(PROTOCOL.md 17.2.1, the record deadline).",
        [message("EnrollToken", tok), message("EnrollRequest", req),
         message("EnrollChallenge", chal), message("EnrollProof", prf),
         message("EnrollResult", res)]
        + _deadline_poll("ie", state="expired", answered_at=ENROLLMENT_EXPIRES),
        states=["challenged", "proof_received", "committing", "committed", "expired"],
        enrollment_expiry=ENROLLMENT_LIFETIME, record_expires_at=ENROLLMENT_EXPIRES,
        token_uses_before={TOKEN_A: 0},
        # the token carries no `delegation`, so the commit wrote no grants
        pin_after=pin(key=KEYS["candidate"], delegation=[]),
        credentials_before=[], credentials_after=[credential(CRED_A, HOST_ID, "revoked")])


def _activated_before_deadline() -> dict:
    """The race's other winner: the first authenticated use lands before D."""
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c-ab"),
                         tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_C, nonce_c=nonce("c-ab"),
                            nonce_b=nonce("b-ab"), host_id=HOST_ID)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    res = enroll_result(enrollment_id=ENROLL_C, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_A)
    return transcript(
        "enrollment-activated-before-record-deadline-never-expires",
        "The race at the deadline, won by the client: the credential's first authenticated "
        "connection lands at activation_at, thirty seconds BEFORE D. Activation and expiry "
        "are two writes of the one serialized transaction and exactly one wins, so the record "
        "is activated for good: a poll answered after D still says activated (with no "
        "credential), never expired, and the ledger keeps the credential active. An "
        "activated record never expires (PROTOCOL.md 17.2.1, the race at the deadline).",
        [message("EnrollToken", tok), message("EnrollRequest", req),
         message("EnrollChallenge", chal), message("EnrollProof", prf),
         message("EnrollResult", res)]
        + status_poll(enrollment_id=ENROLL_C, label="ab", state="activated",
                      at=plus(ENROLLMENT_EXPIRES, 60), received_at=plus(ENROLLMENT_EXPIRES, 60.5)),
        states=["challenged", "proof_received", "committing", "committed", "activated"],
        enrollment_expiry=ENROLLMENT_LIFETIME, record_expires_at=ENROLLMENT_EXPIRES,
        activation_at=plus(ENROLLMENT_EXPIRES, -30), token_uses_before={TOKEN_A: 0},
        credentials_before=[], credentials_after=[credential(CRED_A, HOST_ID)])


def _host_expiry() -> dict:
    """An additional host's unactivated credential expires; nothing else does."""
    tok = token(token_id=TOKEN_A, host_id=HOST_ID_2, binding=KEYS["candidate"])
    req = host_enroll_request(actor_id=ACTOR_ID, nonce_c=nonce("c-hx"), tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_B, nonce_c=nonce("c-hx"),
                            nonce_b=nonce("b-hx"), host_id=HOST_ID_2)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    res = enroll_result(enrollment_id=ENROLL_B, actor_id=ACTOR_ID, host_id=HOST_ID_2,
                        credential_id=CRED_C)
    return transcript(
        "host-enrollment-expired-unactivated-credential-revoked",
        "A principal that already holds an ACTIVE credential on host 1 enrolls a second host "
        "and never uses that credential. The host exchange is a record of its own with its "
        "own deadline D (its challenge's broker_time plus enrollment_expiry), and at D the "
        "poll answers expired: ONLY the second host's credential is revoked. The first "
        "host's credential stays active, the pin is exactly as it was (pin_after equals "
        "pin_before: a host record never created the identity, so nothing identity-wide can "
        "follow from it), and no identity.revision is written; the key history is untouched. "
        "The recovery is the credential re-issuance for that (actor_id, host_id) "
        "(PROTOCOL.md 17.2.2, an unactivated host credential expires on its own).",
        [message("EnrollToken", tok), message("HostEnrollRequest", req),
         message("EnrollChallenge", chal), message("EnrollProof", prf),
         message("EnrollResult", res)]
        + _deadline_poll("hx", state="expired", answered_at=ENROLLMENT_EXPIRES,
                         enrollment_id=ENROLL_B),
        states=["challenged", "proof_received", "committing", "committed", "expired"],
        enrollment_expiry=ENROLLMENT_LIFETIME, record_expires_at=ENROLLMENT_EXPIRES,
        token_uses_before={TOKEN_A: 0},
        pin_before=pin(key=KEYS["candidate"]), pin_after=pin(key=KEYS["candidate"]),
        credentials_before=[credential(CRED_A, HOST_ID)],
        credentials_after=[credential(CRED_A, HOST_ID), credential(CRED_C, HOST_ID_2, "revoked")])


def _reissue_after_expiry() -> dict:
    """Recovery after an expired host record: the credential re-issuance."""
    after = plus(ENROLLMENT_EXPIRES, 60)
    req = credential_request(actor_id=ACTOR_ID, host_id=HOST_ID_2, nonce_c=nonce("c-rae"))
    chal = credential_challenge(nonce_c=nonce("c-rae"), nonce_b=nonce("b-rae"),
                                actor_id=ACTOR_ID, host_id=HOST_ID_2, broker_time=after)
    chal = signed("broker", {**{k: v for k, v in chal.items() if k != "broker_sig"},
                             "expires_at": plus(after, 120)}, "broker_sig")
    prf = credential_proof(challenge=chal)
    res = credential_result(credential_id=CRED_D, host_id=HOST_ID_2, issued_at=plus(after, 1))
    return transcript(
        "credential-reissue-after-enrollment-expiry-accepted",
        "The recovery path after an expired enrollment: the principal is still pinned and "
        "its key survives, so the host-2 credential that expired unactivated is, for it, a "
        "lost transport credential. The credential re-issuance of 17.2.2 - a "
        "CredentialRequest on the enrollment channel, a proof by the PINNED key - issues a "
        "new credential_id for that (actor_id, host_id) and leaves host 1's active "
        "credential and the expired row alone. No second HostEnrollRequest is needed: the "
        "binding was authorized by the token that selected the host and stands "
        "(PROTOCOL.md 17.2.1, recovery after expiry; 17.2.2).",
        [message("CredentialRequest", req), message("CredentialChallenge", chal),
         message("CredentialProof", prf), message("CredentialResult", res)],
        broker_time=after, client_time=plus(after, 0.5),
        keys={"authority": KEYS["authority"], "broker": KEYS["broker"],
              "candidate": KEYS["candidate"]},
        pin_before=pin(key=KEYS["candidate"]),
        credentials_before=[credential(CRED_A, HOST_ID), credential(CRED_C, HOST_ID_2, "revoked")],
        credentials_after=[credential(CRED_A, HOST_ID), credential(CRED_C, HOST_ID_2, "revoked"),
                           credential(CRED_D, HOST_ID_2)])


def _expired_key_reenroll() -> dict:
    """Starting over with the SAME key: it belongs to the expired identity for good."""
    tok = token(token_id=TOKEN_B, host_id=HOST_ID, binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c-rk"),
                         tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_C, nonce_c=nonce("c-rk"),
                            nonce_b=nonce("b-rk"), host_id=HOST_ID)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    return transcript(
        "enrollment-expired-key-reenroll-rejected",
        "After the first enrollment expired unactivated its identity is still pinned, so its "
        "candidate key is owned by that principal for good (the key namespace is permanent: "
        "retirement is the only absorbing end, and an expiry is not a retirement). A client "
        "that starts over with a fresh token but the SAME key is refused "
        "key_already_enrolled at the commit step - nothing is pinned, no token use is "
        "charged - so starting over as a NEW identity requires a NEW key "
        "(PROTOCOL.md 17.2.1, recovery after expiry; 17.2).",
        [message("EnrollToken", tok), message("EnrollRequest", req),
         message("EnrollChallenge", chal), message("EnrollProof", prf)],
        expected="reject", reject_reason="key_already_enrolled",
        states=["challenged", "proof_received", "failed"], token_uses_before={TOKEN_B: 0},
        owned_keys=[KEYS["candidate"]],
        credentials_before=[credential(CRED_A, HOST_ID, "revoked")],
        credentials_after=[credential(CRED_A, HOST_ID, "revoked")])


def _expired_new_key_enroll() -> dict:
    """Starting over with a NEW key: a new identity, a new actor.id."""
    tok = token(token_id=TOKEN_B, host_id=HOST_ID, binding=KEYS["fresh_candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["fresh_candidate"],
                         nonce_c=nonce("c-nk"), tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_C, nonce_c=nonce("c-nk"),
                            nonce_b=nonce("b-nk"), host_id=HOST_ID)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["fresh_candidate"], tok=tok,
                       signer="fresh_candidate")
    res = enroll_result(enrollment_id=ENROLL_C, actor_id=ACTOR_ID_2, host_id=HOST_ID,
                        credential_id=CRED_B)
    return transcript(
        "enrollment-expired-new-key-enrollment-accepted",
        "The other half of starting over: a NEW key, with a token of its own (the expired "
        "enrollment's token use stands and is not refunded). The enrollment commits as a new "
        "identity with a new actor.id and its own credential; the expired identity keeps its "
        "pin, its key and its revoked credential, and the permanent key history lists both "
        "keys (PROTOCOL.md 17.2.1, recovery after expiry).",
        [message("EnrollToken", tok), message("EnrollRequest", req),
         message("EnrollChallenge", chal), message("EnrollProof", prf),
         message("EnrollResult", res)],
        keys={"authority": KEYS["authority"], "broker": KEYS["broker"],
              "fresh_candidate": KEYS["fresh_candidate"]},
        states=["challenged", "proof_received", "committing", "committed"],
        token_uses_before={TOKEN_B: 0}, owned_keys=[KEYS["candidate"]],
        credentials_before=[credential(CRED_A, HOST_ID, "revoked")],
        credentials_after=[credential(CRED_A, HOST_ID, "revoked"),
                           credential(CRED_B, HOST_ID, actor_id=ACTOR_ID_2)])


# --- authority_invalid against every other defect (PROTOCOL.md §17.2.1) ----------
#
# The broker's own authority is the FIRST broker-side check: judged before the
# proof signature, the session binding, the challenge expiry and the replay check,
# and a refusal writes nothing. Each transcript below is the same direct token
# enrollment whose proof reaches a broker whose attestation lapsed (COMMIT_AFTER_ATT)
# and is wrong in one MORE way; the record stays `challenged` (or `committed`, for the
# replay) and every nonce is exactly as the refusal found it.

def _authority_pair(fid: str, description: str, *, proof_signer: str = "candidate",
                    proof_conn: str | None = None, proof_at: str = COMMIT_AFTER_ATT) -> dict:
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c-" + fid),
                         tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_A, nonce_c=nonce("c-" + fid),
                            nonce_b=nonce("b-" + fid), host_id=HOST_ID,
                            att=attestation(valid_until=ATT_VALID_UNTIL_SOON))
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok,
                       signer=proof_signer)
    keys = {role: KEYS[role] for role in ("authority", "broker", "candidate")}
    if proof_signer == "impostor":
        keys["impostor"] = KEYS["impostor"]
    return transcript(
        fid, description,
        [message("EnrollToken", tok, conn="c1" if proof_conn else None),
         message("EnrollRequest", req, conn="c1" if proof_conn else None),
         message("EnrollChallenge", chal, conn="c1" if proof_conn else None),
         message("EnrollProof", prf, conn=proof_conn, at=proof_at)],
        expected="reject", reject_reason="authority_invalid", keys=keys,
        states=["challenged"], token_uses_before={TOKEN_A: 0},
        credentials_before=[], credentials_after=[])


def _authority_and_replay() -> dict:
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c-aar"),
                         tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_A, nonce_c=nonce("c-aar"),
                            nonce_b=nonce("b-aar"), host_id=HOST_ID,
                            att=attestation(valid_until=ATT_VALID_UNTIL_SOON))
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    res = enroll_result(enrollment_id=ENROLL_A, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_A, pinned_at=COMMIT_WITHIN_ATT)
    return transcript(
        "enrollment-authority-expired-and-replayed-proof-rejected",
        "The first proof is processed inside the attestation's window and commits (the "
        "result is pinned at COMMIT_WITHIN_ATT). The IDENTICAL proof is replayed after the "
        "window closed: it is a replay AND it reaches a broker with no authority, and "
        "authority_invalid is the first broker-side check, so that is the answer - not "
        "proof_replayed. The refusal writes nothing: the first presentation's effects stand, "
        "the nonces stay spent, the record stays committed and the ledger is the first "
        "proof's (PROTOCOL.md 17.2.1, check order and what a refusal writes).",
        [message("EnrollToken", tok), message("EnrollRequest", req),
         message("EnrollChallenge", chal), message("EnrollProof", prf),
         message("EnrollResult", res), message("EnrollProof", prf, at=COMMIT_AFTER_ATT)],
        expected="reject", reject_reason="authority_invalid",
        states=["challenged", "proof_received", "committing", "committed"],
        token_uses_before={TOKEN_A: 0},
        credentials_before=[], credentials_after=[credential(CRED_A, HOST_ID)])


def _refusal_matrix() -> dict:
    fresh = {"record": "challenged", "nonce_b": "unspent"}
    settled = {"record": "committed", "nonce_b": "spent"}
    failed = {"record": "failed", "nonce_b": "spent"}

    def row(defects, before, code, after, witness=None):
        out = {"defects": defects, "before": before, "reject_reason": code, "after": after}
        if witness is not None:
            out["witness"] = witness
        return out

    return {
        "category": "enrollment", "shape": "enrollment-refusal-matrix", "expected": "reject",
        "description":
            "The normative check order of PROTOCOL.md 17.2.1 and what each refusal writes, "
            "as a table the validator recomputes. The code of a multiply-invalid message is "
            "the first check in `order` that it fails; the effect follows from the code "
            "alone. authority_invalid - the broker's own authority at the action's instant - "
            "is the first broker-side check, judged before the proof signature, the session "
            "binding, the challenge expiry and the replay check, and it WRITES NOTHING: no "
            "nonce consumed, no record moved, no token accounted, whatever else is wrong. "
            "The control rows show the next checks: a bad signature or an expired challenge "
            "fails the record and spends the nonce (the proof was received), a foreign "
            "session or a replay writes nothing, and ANY refusal of a message under an "
            "already-spent nonce leaves the settled record alone. Each witness is a real "
            "signed transcript that earns the row's verdict.",
        "order": list(ENROLL_CHECK_ORDER_FIXTURE),
        "rows": [
            row(["authority_invalid"], fresh, "authority_invalid", fresh,
                "enrollment-direct-commit-after-attestation-expiry-rejected"),
            row(["authority_invalid", "proof_invalid"], fresh, "authority_invalid", fresh,
                "enrollment-authority-expired-and-signature-invalid-rejected"),
            row(["authority_invalid", "session_mismatch"], fresh, "authority_invalid", fresh,
                "enrollment-authority-expired-and-foreign-session-rejected"),
            row(["authority_invalid", "challenge_expired"], fresh, "authority_invalid", fresh,
                "enrollment-authority-expired-and-challenge-expired-rejected"),
            row(["authority_invalid", "proof_replayed"], settled, "authority_invalid", settled,
                "enrollment-authority-expired-and-replayed-proof-rejected"),
            row(["authority_invalid", "proof_invalid", "session_mismatch", "challenge_expired"],
                fresh, "authority_invalid", fresh),
            row(["proof_invalid"], fresh, "proof_invalid", failed, "host-enrollment-kind-mismatch"),
            row(["session_mismatch"], fresh, "session_mismatch", fresh,
                "enrollment-proof-on-other-connection-rejected"),
            row(["challenge_expired"], fresh, "challenge_expired", failed,
                "enrollment-proof-processed-after-challenge-expiry-rejected"),
            row(["proof_replayed"], settled, "proof_replayed", settled,
                "enrollment-replayed-proof-rejected"),
            row(["session_mismatch", "proof_replayed"], settled, "session_mismatch", settled,
                "enrollment-replayed-proof-after-restart-session-mismatch"),
            row(["challenge_expired", "proof_replayed"], settled, "challenge_expired", settled,
                "enrollment-replay-after-challenge-window-challenge-expired-rejected"),
            row(["proof_invalid", "proof_replayed"], settled, "proof_invalid", settled,
                "enrollment-replay-with-invalid-signature-proof-invalid-rejected"),
        ],
    }


ENROLL_CHECK_ORDER_FIXTURE = ("message_malformed", "clock_skew", "broker_unanchored",
                              "attestation_stale", "attestation_revoked", "authority_invalid",
                              "proof_invalid", "session_mismatch", "challenge_expired",
                              "proof_replayed")


# --- the late replay, the state-only poll, the states the deadline preserves ------

def _settled_enrollment(label: str):
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c-" + label),
                         tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_A, nonce_c=nonce("c-" + label),
                            nonce_b=nonce("b-" + label), host_id=HOST_ID)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    res = enroll_result(enrollment_id=ENROLL_A, actor_id=ACTOR_ID, host_id=HOST_ID,
                        credential_id=CRED_A)
    return tok, req, chal, prf, res


def _late_enrollment_replay() -> dict:
    tok, req, chal, prf, res = _settled_enrollment("lrp")
    return transcript(
        "enrollment-replay-after-challenge-window-challenge-expired-rejected",
        "The first proof commits inside its nonce window. The IDENTICAL proof is presented "
        "again one second AFTER the challenge's expires_at. Every presentation is judged at "
        "its OWN processing instant against the challenge its nonce was issued by, and "
        "challenge expiry precedes the replay check, so the answer is challenge_expired - "
        "not proof_replayed. As a message under an already-spent nonce it settles nothing: "
        "the record stays committed and the ledger is the first proof's, unlike a FIRST "
        "presentation refused challenge_expired, which fails the record "
        "(PROTOCOL.md 17.2.1, check order and what a refusal writes).",
        [message("EnrollToken", tok), message("EnrollRequest", req),
         message("EnrollChallenge", chal), message("EnrollProof", prf),
         message("EnrollResult", res), message("EnrollProof", prf, at=plus(CHALLENGE_EXPIRES, 1))],
        expected="reject", reject_reason="challenge_expired",
        states=["challenged", "proof_received", "committing", "committed"],
        token_uses_before={TOKEN_A: 0},
        refusal={"defects": ["challenge_expired", "proof_replayed"],
                 "before": {"record": "committed", "nonce_b": "spent"},
                 "after": {"record": "committed", "nonce_b": "spent"}},
        credentials_before=[], credentials_after=[credential(CRED_A, HOST_ID)])


def _invalid_signature_replay() -> dict:
    tok, req, chal, prf, res = _settled_enrollment("irp")
    bad = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok,
                       signer="impostor")
    return transcript(
        "enrollment-replay-with-invalid-signature-proof-invalid-rejected",
        "The first proof commits. A second message under the SAME spent nonces carries a "
        "signature by a key that is not the candidate's. The proof signature precedes the "
        "replay check, so the answer is proof_invalid - but the message answers an "
        "already-spent nonce, so it settles nothing: the record stays committed, the "
        "credential stays issued and the token use stands. A FIRST proof refused "
        "proof_invalid fails the record; a repeat never does (PROTOCOL.md 17.2.1, what a "
        "refusal writes).",
        [message("EnrollToken", tok), message("EnrollRequest", req),
         message("EnrollChallenge", chal), message("EnrollProof", prf),
         message("EnrollResult", res), message("EnrollProof", bad, at=COMMIT_WITHIN_ATT)],
        expected="reject", reject_reason="proof_invalid",
        keys={"authority": KEYS["authority"], "broker": KEYS["broker"],
              "candidate": KEYS["candidate"], "impostor": KEYS["impostor"]},
        states=["challenged", "proof_received", "committing", "committed"],
        token_uses_before={TOKEN_A: 0},
        refusal={"defects": ["proof_invalid", "proof_replayed"],
                 "before": {"record": "committed", "nonce_b": "spent"},
                 "after": {"record": "committed", "nonce_b": "spent"}},
        credentials_before=[], credentials_after=[credential(CRED_A, HOST_ID)])


def _late_credential_replay() -> dict:
    exchange = _reissue_exchange("cc7")
    result = message("CredentialResult", credential_result(credential_id=CRED_C, host_id=HOST_ID))
    return transcript(
        "credential-reissue-replay-after-challenge-window-challenge-expired-rejected",
        "The first CredentialProof completes inside its window (previous credential revoked, "
        "a new one issued). The BYTE-IDENTICAL proof is sent again one second after the "
        "challenge's expires_at. The identical retry is answered from the stored result only "
        "inside the window; after it the presentation is judged at its own instant and is "
        "challenge_expired, which precedes both the retry and the replay rules. Nothing is "
        "written (PROTOCOL.md 17.2.1, check order; 17.2.2).",
        exchange + [result, message("CredentialProof", exchange[2]["body"],
                                    at=plus(CHALLENGE_EXPIRES, 1))],
        expected="reject", reject_reason="challenge_expired",
        keys={"authority": KEYS["authority"], "broker": KEYS["broker"],
              "candidate": KEYS["candidate"]},
        pin_before=pin(key=KEYS["candidate"]),
        credentials_before=[credential(CRED_A, HOST_ID)],
        credentials_after=[credential(CRED_A, HOST_ID, "revoked"), credential(CRED_C, HOST_ID)])


def _expired_under_pin_state(state: str) -> dict:
    return transcript(
        f"enrollment-status-poll-expired-answer-while-{state}",
        f"A committed, never-activated record reaches its deadline while its subject is "
        f"{state.upper()}: the suspension or retirement had already revoked every credential, "
        f"and the sweep is not a request, so it expires the record all the same and writes "
        f"no pin (pin_after equals pin_before: same state, epoch and history). The poll answers "
        f"its STATE - expired, no result - so the subject-state fence, which guards the "
        f"delivery of a stored result, does not apply; the result-delivering poll of the same "
        f"subject stays refused (enrollment-status-poll-while-suspended-refused, "
        f"-after-retirement-refused) (PROTOCOL.md 17.2.1, the record deadline; REFERENCE.md "
        f"17.7).",
        _deadline_poll(state, state="expired", answered_at=ENROLLMENT_EXPIRES),
        states=["challenged", "proof_received", "committing", "committed", "expired"],
        broker_time=DEADLINE_CHALLENGE_AT, client_time=DEADLINE_RECEIVED_AT,
        record_expires_at=ENROLLMENT_EXPIRES, record_credential_id=CRED_A,
        pin_before=pin(key=KEYS["candidate"], key_epoch=2, state=state),
        pin_after=pin(key=KEYS["candidate"], key_epoch=2, state=state),
        credentials_before=[credential(CRED_A, HOST_ID, "revoked")],
        credentials_after=[credential(CRED_A, HOST_ID, "revoked")])


def _lost_result_expiry() -> dict:
    """The result was LOST: no EnrollResult is in this transcript and no earlier
    poll delivered one, yet the committed record's own credential exists - it is
    persisted record context (`record_credential_id`), not wire state - and
    expiry revokes it. The principal's credential on another host is untouched."""
    return transcript(
        "enrollment-status-poll-lost-result-expiry-revokes-own-credential",
        "A committed, never-activated record whose EnrollResult was lost and never "
        "re-delivered reaches its deadline. The transcript carries no result at all: the "
        "record's own credential is persisted record context (record_credential_id), so "
        "the sweep revokes it all the same - and revokes ONLY it: the same principal's "
        "credential on another host stays active. The identity and the pin stand "
        "(PROTOCOL.md 17.2.1, the record deadline; REFERENCE.md 17.7).",
        _deadline_poll("lr", state="expired", answered_at=ENROLLMENT_EXPIRES),
        states=["challenged", "proof_received", "committing", "committed", "expired"],
        broker_time=DEADLINE_CHALLENGE_AT, client_time=DEADLINE_RECEIVED_AT,
        record_expires_at=ENROLLMENT_EXPIRES, record_credential_id=CRED_A,
        pin_before=pin(key=KEYS["candidate"]), pin_after=pin(key=KEYS["candidate"]),
        credentials_before=[credential(CRED_A, HOST_ID), credential(CRED_B, HOST_ID_2)],
        credentials_after=[credential(CRED_A, HOST_ID, "revoked"), credential(CRED_B, HOST_ID_2)])


def _first_proof_after_deadline() -> dict:
    """A FIRST proof observed after D with its nonce still inside its window."""
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, delegation=["service"],
                binding=KEYS["candidate"])
    req = enroll_request(actor_kind="agent", key=KEYS["candidate"], nonce_c=nonce("c-fp"), tok=tok)
    chal = enroll_challenge(enrollment_id=ENROLL_A, nonce_c=nonce("c-fp"),
                            nonce_b=nonce("b-fp"), host_id=HOST_ID)
    prf = enroll_proof(challenge=chal, actor_kind="agent", key=KEYS["candidate"], tok=tok)
    return transcript(
        "enrollment-first-proof-after-record-deadline-challenge-expired-rejected",
        "A record with a one-second lifetime: its deadline D is one second after the first "
        "challenge. The first EnrollProof is observed two seconds after the challenge - after "
        "D, while its nonce_b is still well inside its own 300 s window, so the nonce clock "
        "alone would accept it. The record clock decides first (every message that reads a "
        "record checks D first): the record is expired, the proof is refused "
        "challenge_expired, and nothing is written but the record's own expiry - no pin, no "
        "token use, no credential. The broker RECEIVED the proof, so its nonce_b is consumed "
        "(nonce_effect unspent to spent, the record walking proof_received to expired); a "
        "sweep alone spends no nonce (PROTOCOL.md 17.2.1, the record deadline).",
        [message("EnrollToken", tok), message("EnrollRequest", req),
         message("EnrollChallenge", chal),
         message("EnrollProof", prf, at=plus(BROKER_TIME, 2))],
        expected="reject", reject_reason="challenge_expired",
        states=["challenged", "proof_received", "expired"], token_uses_before={TOKEN_A: 0},
        enrollment_expiry=1, record_expires_at=plus(BROKER_TIME, 1),
        nonce_effect={"before": "unspent", "after": "spent"},
        credentials_before=[], credentials_after=[])


def _approval_after_deadline() -> dict:
    """The authority's approval arrives at D: the pending record is expired."""
    req = enroll_request(actor_kind="service", key=KEYS["candidate"], nonce_c=nonce("c-ad"))
    chal = enroll_challenge(enrollment_id=ENROLL_B, nonce_c=nonce("c-ad"), nonce_b=nonce("b-ad"),
                            host_id=HOST_ID, approval_required=True)
    prf = enroll_proof(challenge=chal, actor_kind="service", key=KEYS["candidate"])
    decision = enrollment_decision(enrollment_id=ENROLL_B, decision="approve",
                                   delegation=["human"])
    return transcript(
        "enrollment-approval-at-record-deadline-commits-nothing",
        "A pending enrollment whose approval is applied exactly AT the record deadline. A "
        "record is expired for t >= D, so the decision finds nothing to approve: no pin is "
        "written, no token use charged, no credential issued, and the next poll answers "
        "expired with no result. (An approval applied before D commits; a COMMITTING record "
        "that began before D finishes after it - enrollment-committing-record-not-swept-at-"
        "record-deadline.) (PROTOCOL.md 17.2.1, the record deadline).",
        [message("EnrollRequest", req), message("EnrollChallenge", chal),
         message("EnrollProof", prf), message("EnrollPending", enroll_pending(enrollment_id=ENROLL_B)),
         message("enrollment.decision", decision, at=ENROLLMENT_EXPIRES)]
        + _deadline_poll("ad", state="expired", answered_at=ENROLLMENT_EXPIRES,
                         at=ENROLLMENT_EXPIRES, received_at=plus(ENROLLMENT_EXPIRES, 0.5),
                         enrollment_id=ENROLL_B),
        states=["challenged", "proof_received", "pending", "expired"],
        credentials_before=[], credentials_after=[])


def _after_activation(base: dict, fid: str, description: str) -> dict:
    """A completed first exchange, the credential's first use, then a refused repeat:
    the record stays `activated` and the ledger is the first proof's."""
    data = dict(base, description=description)
    data["states"] = list(base["states"]) + ["activated"]
    data.update(activation_at=plus(BROKER_TIME, 1), enrollment_expiry=ENROLLMENT_LIFETIME,
                record_expires_at=ENROLLMENT_EXPIRES, record_state_before="activated")
    return data


def _replay_after_activation() -> dict:
    return _after_activation(
        _replayed_proof(), "enrollment-replayed-proof-after-activation-rejected",
        "The full first exchange commits (result, ledger), the credential is USED one second "
        "later (the record is activated), and the identical proof is then replayed on the "
        "connection that spent its nonces. The replay is proof_replayed and writes nothing: the "
        "activated record stays activated (record_state_before) and the ledger is the first "
        "proof's. The earlier exchange is history the transcript establishes; only the refused "
        "second presentation is judged (PROTOCOL.md 17.2.1, what a refusal writes).")


def _invalid_signature_after_activation() -> dict:
    return _after_activation(
        _invalid_signature_replay(),
        "enrollment-replay-with-invalid-signature-after-activation-proof-invalid-rejected",
        "As the replay after activation, but the repeated message carries a signature by a key "
        "that is not the candidate's: proof_invalid precedes the replay check, yet the message "
        "answers a spent nonce, so it settles nothing - the activated record, the credential "
        "and the token use stand (PROTOCOL.md 17.2.1, what a refusal writes).")


def _refused_poll_on_expired_record() -> dict:
    """A refused poll preserves a record that was already expired."""
    refused = status_poll(enrollment_id=ENROLL_C, label="rx", at=DEADLINE_CHALLENGE_AT,
                          received_at=DEADLINE_RECEIVED_AT, answered=False,
                          poll_at=plus(DEADLINE_CHALLENGE_AT, 301))
    return transcript(
        "enrollment-status-poll-refused-on-expired-record-preserves-it",
        "A poll about a record the deadline already expired is itself refused: the status "
        "challenge's nonce window closed (challenge_expired, one second past expires_at). A "
        "refusal leaves the poll's record exactly as it was - here already expired, with its "
        "credential already revoked and the pin untouched - so the walk ends at the terminal "
        "state it was already in; the refusal attempts no transition (PROTOCOL.md 17.2.1, "
        "what a refusal writes).",
        refused, expected="reject", reject_reason="challenge_expired",
        states=["challenged", "proof_received", "committing", "committed", "expired"],
        broker_time=DEADLINE_CHALLENGE_AT, client_time=DEADLINE_RECEIVED_AT,
        record_expires_at=ENROLLMENT_EXPIRES, record_credential_id=CRED_A,
        record_state_before="expired",
        pin_before=pin(key=KEYS["candidate"], key_epoch=2, state="suspended"),
        pin_after=pin(key=KEYS["candidate"], key_epoch=2, state="suspended"),
        credentials_before=[credential(CRED_A, HOST_ID, "revoked")],
        credentials_after=[credential(CRED_A, HOST_ID, "revoked")])


def _committing_at_deadline() -> dict:
    """`committing` is not swept: the poll at D still answers committing."""
    base = _crash_redrive()
    tok = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])
    msgs = [m for m in base["messages"] if m["name"] in ("EnrollToken", "EnrollRequest",
                                                          "EnrollChallenge", "EnrollProof")]
    msgs = [dict(m, at=BROKER_TIME) if m["name"] == "EnrollProof" else m for m in msgs]
    polls = (status_poll(enrollment_id=ENROLL_A, label="s11d", state="committing", at=POLL_AT[0])
             + _deadline_poll("s12d", state="committing", answered_at=ENROLLMENT_EXPIRES,
                              enrollment_id=ENROLL_A))
    return transcript(
        "enrollment-committing-record-not-swept-at-record-deadline",
        "The broker crashed after the local commit and the re-drive has not finished when the "
        "record deadline arrives. The deadline reaches only the states that can expire: a "
        "committing record is NOT swept - the commit completes first - so a poll answered "
        "exactly at D still answers committing (no result). Once the re-drive finalizes it "
        "and no credential was used, the next sweep expires it like any committed record "
        "(PROTOCOL.md 17.2.1, the record deadline).",
        msgs + polls, states=["challenged", "proof_received", "committing"],
        crash_after="committing", token_uses_before={TOKEN_A: 0},
        enrollment_expiry=ENROLLMENT_LIFETIME, record_expires_at=ENROLLMENT_EXPIRES,
        credentials_before=[credential(CRED_A, HOST_ID)],
        credentials_after=[credential(CRED_A, HOST_ID)])


def _rejected_at_deadline() -> dict:
    base = _pending_rejected()
    msgs = base["messages"] + _deadline_poll("rj", state="rejected",
                                             answered_at=ENROLLMENT_EXPIRES,
                                             enrollment_id=ENROLL_B)
    return transcript(
        "enrollment-rejected-state-preserved-at-record-deadline",
        "A pending enrollment the authority rejected is terminal. A poll answered at the "
        "record deadline still answers rejected: the deadline reaches only the states that "
        "can expire, and rejected, failed and activated keep theirs "
        "(PROTOCOL.md 17.2.1, the record deadline).",
        msgs, expected="reject", reject_reason="approval_rejected",
        states=["challenged", "proof_received", "pending", "rejected"],
        credentials_before=[], credentials_after=[])


def _failed_at_deadline() -> dict:
    base = _crash_redrive_fenced_by_retirement()
    msgs = base["messages"] + _deadline_poll("fl", state="failed",
                                             answered_at=ENROLLMENT_EXPIRES,
                                             enrollment_id=ENROLL_A)
    return transcript(
        "enrollment-failed-state-preserved-at-record-deadline",
        "A committing record whose subject was retired failed at its re-drive "
        "(actor_retired). A poll answered at the record deadline still answers failed - a "
        "state answer, so the retired subject's fence does not apply - and the deadline "
        "changes nothing: failed is terminal (PROTOCOL.md 17.2.1, the record deadline).",
        msgs, expected="reject", reject_reason="actor_retired",
        states=["challenged", "proof_received", "committing", "failed"],
        crash_after="committing", token_uses_before={TOKEN_A: 0},
        enrollment_expiry=ENROLLMENT_LIFETIME, record_expires_at=ENROLLMENT_EXPIRES,
        pin_before=pin(key=KEYS["candidate"], key_epoch=2, state="retired"),
        credentials_before=[credential(CRED_A, HOST_ID, "revoked")],
        credentials_after=[credential(CRED_A, HOST_ID, "revoked")])


FRESH_NONCE = {"record": "challenged", "nonce_b": "unspent"}
SETTLED_NONCE = {"record": "committed", "nonce_b": "spent"}
FAILED_NONCE = {"record": "failed", "nonce_b": "spent"}
# What each matrix witness demonstrates (checked against its messages by the
# transcript validator and against the matrix row by the matrix validator).
WITNESS_REFUSALS = {
    "enrollment-direct-commit-after-attestation-expiry-rejected":
        (["authority_invalid"], FRESH_NONCE, FRESH_NONCE),
    "enrollment-authority-expired-and-signature-invalid-rejected":
        (["authority_invalid", "proof_invalid"], FRESH_NONCE, FRESH_NONCE),
    "enrollment-authority-expired-and-foreign-session-rejected":
        (["authority_invalid", "session_mismatch"], FRESH_NONCE, FRESH_NONCE),
    "enrollment-authority-expired-and-challenge-expired-rejected":
        (["authority_invalid", "challenge_expired"], FRESH_NONCE, FRESH_NONCE),
    "enrollment-authority-expired-and-replayed-proof-rejected":
        (["authority_invalid", "proof_replayed"], SETTLED_NONCE, SETTLED_NONCE),
    "host-enrollment-kind-mismatch": (["proof_invalid"], FRESH_NONCE, FAILED_NONCE),
    "enrollment-proof-on-other-connection-rejected":
        (["session_mismatch"], FRESH_NONCE, FRESH_NONCE),
    "enrollment-proof-processed-after-challenge-expiry-rejected":
        (["challenge_expired"], FRESH_NONCE, FAILED_NONCE),
    "enrollment-replayed-proof-rejected": (["proof_replayed"], SETTLED_NONCE, SETTLED_NONCE),
    "enrollment-replayed-proof-after-restart-session-mismatch":
        (["session_mismatch", "proof_replayed"], SETTLED_NONCE, SETTLED_NONCE),
}


def gen_issue30_vectors() -> dict:
    d_pre = plus(ENROLLMENT_EXPIRES, -0.001)
    return {
        "enrollment-committed-unactivated-expires-at-record-deadline": _initial_expiry(),
        "enrollment-activated-before-record-deadline-never-expires": _activated_before_deadline(),
        "enrollment-status-poll-before-record-deadline-delivers-result": _deadline_family(
            "enrollment-status-poll-before-record-deadline-delivers-result",
            "t < D: a committed, never-activated record polled one millisecond BEFORE its "
            "record deadline is live. The status challenge is issued two seconds earlier and "
            "answered at D minus 1 ms, so the answer is judged at its own instant, inside the "
            "record's life, and delivers the stored result. The sibling transcripts differ in "
            "the answer's instant alone - and every one of them has its nonce inside its "
            "window, so the record clock is the only one that decides (PROTOCOL.md 17.2.1, "
            "the record deadline).",
            answered_at=d_pre, state="committed"),
        "enrollment-status-poll-at-record-deadline-answers-expired": _deadline_family(
            "enrollment-status-poll-at-record-deadline-answers-expired",
            "t = D: the deadline instant itself is the EXPIRED side. A poll answered exactly at "
            "the record deadline answers expired with no result, although its own nonce is "
            "still redeemable - the nonce window and the record deadline are two clocks. The "
            "committed record became expired and its own credential is revoked (the ledger), "
            "while the pin stays pinned (pin_after) (PROTOCOL.md 17.2.1, the record "
            "deadline).",
            answered_at=ENROLLMENT_EXPIRES, state="expired"),
        "enrollment-status-poll-after-record-deadline-answers-expired": _deadline_family(
            "enrollment-status-poll-after-record-deadline-answers-expired",
            "t > D: a poll answered one second AFTER the record deadline answers expired and "
            "returns no result, even though its challenge was issued before D and its nonce "
            "is inside its window: the state is judged at the answer's instant, and the stored "
            "result is no longer deliverable. The key holder's way back is the credential "
            "re-issuance of 17.2.2 (PROTOCOL.md 17.2.1, the record deadline).",
            answered_at=plus(ENROLLMENT_EXPIRES, 1), state="expired"),
        "host-enrollment-expired-unactivated-credential-revoked": _host_expiry(),
        "credential-reissue-after-enrollment-expiry-accepted": _reissue_after_expiry(),
        "enrollment-expired-key-reenroll-rejected": _expired_key_reenroll(),
        "enrollment-expired-new-key-enrollment-accepted": _expired_new_key_enroll(),
        "enrollment-authority-expired-and-signature-invalid-rejected": _authority_pair(
            "enrollment-authority-expired-and-signature-invalid-rejected",
            "A direct enrollment whose proof reaches a broker with a lapsed attestation AND is "
            "signed by a key that is not the candidate's. The authority check precedes the "
            "proof signature, so the answer is authority_invalid and the signature is never "
            "even examined: the refusal reveals nothing about it and writes nothing - the "
            "proof is not received, its nonces are unspent and the record stays challenged. "
            "(Past the authority check the same proof is proof_invalid.) (PROTOCOL.md 17.2.1, "
            "check order and what a refusal writes).",
            proof_signer="impostor"),
        "enrollment-authority-expired-and-foreign-session-rejected": _authority_pair(
            "enrollment-authority-expired-and-foreign-session-rejected",
            "A direct enrollment whose proof reaches a broker with a lapsed attestation AND "
            "arrives on a connection other than the one its nonce_b was issued on. The "
            "authority check precedes session binding, so the answer is authority_invalid, "
            "not session_mismatch; either way nothing is written - the nonce stays unconsumed "
            "for its own connection and the record stays challenged (PROTOCOL.md 17.2.1, "
            "check order and what a refusal writes).",
            proof_conn="c2"),
        "enrollment-authority-expired-and-challenge-expired-rejected": _authority_pair(
            "enrollment-authority-expired-and-challenge-expired-rejected",
            "A direct enrollment whose proof reaches a broker with a lapsed attestation AND "
            "after the challenge's own nonce window closed. The authority check precedes the "
            "challenge expiry, so the answer is authority_invalid, not challenge_expired - "
            "and, unlike challenge_expired, it does not fail the record: nothing is written, "
            "the nonces are unspent and the record stays challenged (PROTOCOL.md 17.2.1, "
            "check order and what a refusal writes).",
            proof_at=PROOF_AFTER_CHALLENGE),
        "enrollment-authority-expired-and-replayed-proof-rejected": _authority_and_replay(),
        "enrollment-replayed-proof-after-restart-session-mismatch": _replayed_proof_after_restart(),
        "credential-reissue-replay-after-restart-session-mismatch": _reissue_changed_message(restart=True),
        "enrollment-replay-after-challenge-window-challenge-expired-rejected": _late_enrollment_replay(),
        "enrollment-replay-with-invalid-signature-proof-invalid-rejected": _invalid_signature_replay(),
        "credential-reissue-replay-after-challenge-window-challenge-expired-rejected": _late_credential_replay(),
        "enrollment-status-poll-expired-answer-while-suspended": _expired_under_pin_state("suspended"),
        "enrollment-status-poll-expired-answer-while-retired": _expired_under_pin_state("retired"),
        "enrollment-status-poll-lost-result-expiry-revokes-own-credential": _lost_result_expiry(),
        "enrollment-first-proof-after-record-deadline-challenge-expired-rejected":
            _first_proof_after_deadline(),
        "enrollment-approval-at-record-deadline-commits-nothing": _approval_after_deadline(),
        "enrollment-status-poll-refused-on-expired-record-preserves-it":
            _refused_poll_on_expired_record(),
        "enrollment-replayed-proof-after-activation-rejected": _replay_after_activation(),
        "enrollment-replay-with-invalid-signature-after-activation-proof-invalid-rejected":
            _invalid_signature_after_activation(),
        "enrollment-committing-record-not-swept-at-record-deadline": _committing_at_deadline(),
        "enrollment-rejected-state-preserved-at-record-deadline": _rejected_at_deadline(),
        "enrollment-failed-state-preserved-at-record-deadline": _failed_at_deadline(),
        "enrollment-refusal-precedence-matrix": _refusal_matrix(),
    }


def gen_transcripts() -> dict[str, dict]:
    es_binding_token = token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["impostor"])
    vectors = {
        "enrollment-token-happy-path": _happy_path(),
        "enrollment-pending-approval-then-committed": _pending_approval(),
        "enrollment-lost-result-recovered-via-status": _lost_result(),
        "enrollment-replayed-proof-rejected": _replayed_proof(),
        "enrollment-token-missing-when-required": _token_case(
            "enrollment-token-missing-when-required",
            "policy.token_required is on and the request carries no token: the proof fails "
            "with token_missing and there is NO pending path - token_required is not an "
            "approval workflow (PROTOCOL.md 17.2.1, state machine).",
            "token_missing", token_required=True),
        "enrollment-token-consumed": _token_case(
            "enrollment-token-consumed",
            "A single-use token whose durable per-token_id counter already reads 1 of 1. Use "
            "accounting is incremented atomically with the pin and linearized across "
            "concurrent enrollments, so the loser is refused deterministically rather than "
            "re-accounted (PROTOCOL.md 17.2.1, token profile).",
            "token_consumed",
            tok=token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"]), uses=1),
        "enrollment-token-expired": _token_case(
            "enrollment-token-expired",
            "The token's expires_at is in the past at broker_time. Expired token_ids are "
            "retained past expiry so a replay is rejected rather than re-accounted "
            "(PROTOCOL.md 17.2.1, token profile).",
            "token_expired",
            tok=token(token_id=TOKEN_A, host_id=HOST_ID, expires_at=TOKEN_EXPIRED,
                      binding=KEYS["candidate"])),
        "enrollment-token-audience-mismatch": _token_case(
            "enrollment-token-audience-mismatch",
            "The token's audience names another broker, so this broker refuses it: a token "
            "is admissible only at the broker or domain it was issued for "
            "(PROTOCOL.md 17.2.1, token profile).",
            "token_audience_mismatch",
            tok=token(token_id=TOKEN_A, host_id=HOST_ID, audience=OTHER_BROKER_ID,
                      binding=KEYS["candidate"])),
        "enrollment-token-binding-mismatch": _token_case(
            "enrollment-token-binding-mismatch",
            "The token is pre-bound to a DIFFERENT exact {alg, public_key}. The binding is "
            "on the exact key, never on a key_id, so a token captured in transit cannot be "
            "redeemed with another key (PROTOCOL.md 17.2.1, token profile).",
            "token_binding_mismatch", tok=es_binding_token),
        "enrollment-kind-not-allowed": _token_case(
            "enrollment-kind-not-allowed",
            "The request enrolls a device with a token whose allowed_kinds is [agent]: the "
            "enrolled actor.kind is fixed by the authority-signed token, not chosen by the "
            "client (PROTOCOL.md 17.2.1, token profile).",
            "kind_not_allowed", actor_kind="device",
            tok=token(token_id=TOKEN_A, host_id=HOST_ID, allowed_kinds=["agent"])),
        "enrollment-alg-unsupported": _token_case(
            "enrollment-alg-unsupported",
            "The candidate offers an es256 principal key to a domain whose "
            "policy.allowed_algs is [ed25519]. es256 is optional for principal keys and "
            "negotiated at enrollment; ed25519 is the mandatory-to-implement algorithm and "
            "verifies everywhere by construction (PROTOCOL.md 17.2.1, 17.2.4).",
            "alg_unsupported", key_role="es256_candidate", allowed_algs=["ed25519"]),
        "enrollment-attestation-stale": _client_abort(
            "enrollment-attestation-stale",
            "The attestation status is six days old against a 24 h "
            "attestation_status_max_age. A bootstrap client holds only the root anchor and "
            "cannot read the log, so non-revocation is proven by FRESHNESS: an absent or "
            "stale status is refused before anything is signed (PROTOCOL.md 17.2.1).",
            "attestation_stale", status=attestation_status(issued_at=STATUS_STALE)),
        "enrollment-attestation-revoked": _client_abort(
            "enrollment-attestation-revoked",
            "The authority has revoked this broker's delegated key: the fresh status says "
            "revoked: true and the matching authority.attestation {broker_id, revoked: true} "
            "is in the log. The client refuses the challenge - a revoked attestation "
            "invalidates challenge signing and genesis signing from that point "
            "(PROTOCOL.md 17.2.1, 17.2.3).",
            "attestation_revoked", status=attestation_status(revoked=True),
            extra_messages=[message("authority.attestation", attestation(revoked=True))]),
        "enrollment-broker-unanchored": _client_abort(
            "enrollment-broker-unanchored",
            "The broker attestation is signed by a key that is NOT the client's provisioned "
            "domain-authority anchor. It chains to nothing, so broker_sig cannot be trusted "
            "either and the client aborts: with no anchor a client MUST refuse, and "
            "trust-on-first-use is never a default (PROTOCOL.md 17.2.1).",
            "broker_unanchored", att=attestation(signer="rogue_authority"),
            keys={"authority": KEYS["authority"], "broker": KEYS["broker"],
                  "candidate": KEYS["candidate"],
                  "rogue_authority": KEYS["rogue_authority"]}),
        "enrollment-pending-rejected": _pending_rejected(),
        "enrollment-tokenless-offhost-host-proposal-requires-decision": _host_proposal(
            "enrollment-tokenless-offhost-host-proposal-requires-decision",
            "A tokenless off-host request proposes a new host. Even with approval_required "
            "false the enrollment enters pending: approval_required governs IDENTITY "
            "approval only, and a host binding is authoritative only through a token's "
            "host_id claim or an authority decision. The decision selects the host_id and "
            "the delegation, and only then does the record commit (PROTOCOL.md 17.2.1).",
            permitted=True),
        "enrollment-host-proposal-not-permitted": _host_proposal(
            "enrollment-host-proposal-not-permitted",
            "The same tokenless off-host proposal at a broker whose policy disallows pending "
            "host decisions: the request is refused outright with host_approval_required "
            "rather than parked in pending forever. A connection never binds a host by its "
            "own declaration (PROTOCOL.md 17.2.1).",
            permitted=False),
        "enrollment-committing-redriven-after-crash": _crash_redrive(),
        "enrollment-committing-redrive-fenced-by-retirement": _crash_redrive_fenced_by_retirement(),
        "enrollment-status-poll-redelivers-superseded-credential": _status_poll_superseded_credential(),
        "host-enrollment-additional-host": _host_enrollment(),
        "credential-reissue-revokes-previous": _credential_reissue(
            "credential-reissue-revokes-previous",
            "The private key survives, the transport credential is lost. Re-issuance is "
            "proven by the PINNED key over both nonces, the broker, the (actor_id, host_id) "
            "pair and expires_at; the broker revokes the previous credential_id for that "
            "pair - a stolen credential dies - issues a new one, and leaves the principal's "
            "credential on every other host untouched (PROTOCOL.md 17.2.2).",
            signer="candidate"),
        "credential-reissue-key-not-pinned": _credential_reissue(
            "credential-reissue-key-not-pinned",
            "The same re-issuance exchange with the proof signed by a key that is not the pin "
            "for this actor_id. The CredentialProof carries no actor_kind and no key - it is "
            "bound to the pin THROUGH its actor_id, so its sig.key_id must be that pin's "
            "current key. A transport credential is therefore issued only to the holder of "
            "the pinned private key: credential loss is recoverable and credential theft is "
            "not an escalation (PROTOCOL.md 17.2.1 check order, 17.2.2).",
            signer="impostor"),
        "credential-reissue-changed-message-spent-nonces": _reissue_changed_message(),
        "credential-reissue-concurrent-two-proofs": _reissue_concurrent(),
        "credential-reissue-lost-result-retry": _reissue_lost_result_retry(),
        "credential-reissue-fresh-nonces-supersede": _reissue_fresh_nonces(),
        "credential-reissue-v1-path-legacy-shapes-from-v11-broker": _reissue_v1_legacy_from_v11_broker(),
        "credential-reissue-v11-client-falls-back-on-v10-broker": _reissue_v11_fallback_to_v1(),
        "credential-reissue-v11-extended-result-epoch-learned": _reissue_v11_extended(),
        "credential-reissue-v11-authority-revision-between-challenge-and-proof": _reissue_v11_restore_between(),
        "credential-reissue-v11-lost-result-retry-identical": _reissue_v11_lost_result_retry(),
        "credential-reissue-v11-stale-result-does-not-lower-known-epoch": _reissue_v11_stale_result(),
        "credential-reissue-v11-refusal-is-final-no-fallback": _reissue_v11_refusal_is_final(),
        "enrollment-candidate-key-is-broker-key-rejected": _enroll_with_broker_key(),
        "enrollment-candidate-key-reserved-by-pending-rotation-rejected": _enroll_with_reserved_key(),
        "credential-reissue-fenced-by-retirement": _reissue_fenced_by_state(
            "credential-reissue-fenced-by-retirement",
            "A CredentialProof that was valid when its challenge was issued - signed by the "
            "key that was pinned - arrives after an authority retirement of the subject "
            "committed. The enrollment responder re-reads the pin state at the COMMIT step, "
            "inside the same serialized transaction as the pin, and refuses actor_retired; "
            "the retirement had already revoked every credential of the subject, and the "
            "refusal writes nothing (PROTOCOL.md 17.2, 17.2.1 commit step; REFERENCE.md 17.7).",
            state="retired", reason="actor_retired"),
        "enrollment-status-poll-while-suspended-refused": _status_poll_under_state(
            "enrollment-status-poll-while-suspended-refused",
            "A standalone recovery poll about a SUSPENDED subject. The protocol lists the "
            "status poll among the exchanges about an existing subject, each of which needs "
            "the subject's CURRENT pin to prove with, and a suspended subject has none: the "
            "EnrollStatus is well-signed by the key that WAS pinned - verified against the pin "
            "history at that epoch, the current key columns being cleared - so it reaches the "
            "commit step and is refused there, principal_suspended, never proof_invalid; the "
            "record and the (already revoked) credential ledger are untouched, and nothing "
            "could have been re-delivered anyway (PROTOCOL.md 17.2; REFERENCE.md 17.7, 9.3).",
            state="suspended", reason="principal_suspended"),
        "enrollment-status-poll-after-retirement-refused": _status_poll_under_state(
            "enrollment-status-poll-after-retirement-refused",
            "The same standalone recovery poll about a RETIRED subject: every exchange about "
            "a retired subject is refused actor_retired at the commit step, a poll that would "
            "deliver a result included; the record and the (already revoked) credential ledger "
            "are untouched (PROTOCOL.md 17.2; REFERENCE.md 17.7).",
            state="retired", reason="actor_retired"),
        "credential-reissue-refused-while-suspended": _reissue_fenced_by_state(
            "credential-reissue-refused-while-suspended",
            "A re-issuance for a SUSPENDED subject: the proof is signed by the key that was "
            "pinned, but a suspended subject has no current pin to prove with, so the commit "
            "step refuses principal_suspended until an authority restores the subject - after "
            "which the restored key re-issues per host while every credential issued under a "
            "retired key stays revoked (PROTOCOL.md 17.2, 17.2.2; REFERENCE.md 17.7).",
            state="suspended", reason="principal_suspended"),
        "authority-attestation-artifact-round-trip": _attestation_round_trip(),
        # --- the relational bootstrap checks (§17.2.1, trust anchors) ---------
        "enrollment-status-other-broker": _client_abort(
            "enrollment-status-other-broker",
            "The attestation status is fresh, signed by the anchor and says revoked: false - "
            "about ANOTHER broker. It proves nothing about this one, so it is as good as "
            "absent: the client's checks are relational, and attestation.broker_id, "
            "attestation_status.broker_id and the challenge's broker_id must be ONE value "
            "(PROTOCOL.md 17.2.1).",
            "attestation_stale", status=attestation_status(broker_id=OTHER_BROKER_ID)),
        "enrollment-status-future-dated": _client_abort(
            "enrollment-status-future-dated",
            "The attestation status is dated AFTER the client's client_time. Freshness is a "
            "window by the client's clock, not a lower bound: "
            "0 <= client_time - issued_at <= max_age, so a future-dated status "
            "is as stale as an old one - otherwise a broker could mint one status far in the "
            "future and never prove non-revocation again (PROTOCOL.md 17.2.1).",
            "attestation_stale", status=attestation_status(issued_at=STATUS_FUTURE)),
        "enrollment-challenge-expired": _token_case(
            "enrollment-challenge-expired",
            "The challenge's expires_at has passed at broker_time. The proof carries that same "
            "expires_at inside its signature, so a captured challenge cannot be re-used after "
            "its window - the deadline is bound into the proof rather than trusted from the "
            "wire (PROTOCOL.md 17.2.1, check order).",
            "challenge_expired", expires_at=CHALLENGE_PAST,
            tok=token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])),
        "enrollment-token-issuer-not-anchor": _token_case(
            "enrollment-token-issuer-not-anchor",
            "The token is well-formed and its sig verifies - against an issuer that is not the "
            "domain authority the client anchored. issuer MUST be the pinned authority's EXACT "
            "KeyRecord: a token that names its own trust root proves nothing "
            "(PROTOCOL.md 17.2.1, token profile).",
            "token_invalid", roles=("authority", "broker", "rogue_authority"),
            tok=token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"],
                      signer="rogue_authority")),
        # --- two clocks (§17.2.1) ---------------------------------------------
        "enrollment-clock-skew-rejected": _client_abort(
            "enrollment-clock-skew-rejected",
            "The challenge states a broker_time ten minutes behind the client's own clock. "
            "Before comparing any window the client refuses the exchange: with the two clocks "
            "further apart than max_clock_skew, a freshness check means nothing - a stale "
            "status could be made to look fresh, or a live one stale, purely by moving the "
            "instant it is judged against (PROTOCOL.md 17.2.1, two clocks).",
            "clock_skew", client_time=CLIENT_TIME_SKEWED),
        "enrollment-status-fresh-by-client-clock": _token_case(
            "enrollment-status-fresh-by-client-clock",
            "The status is dated AFTER the challenge's broker_time and BEFORE the client's "
            "client_time. Bootstrap freshness is judged by the CLIENT's clock, so the status "
            "is fresh and the enrollment commits - a broker whose clock lags does not make "
            "its own attestation status look future-dated (PROTOCOL.md 17.2.1, two clocks).",
            None, expected="accept", client_time=CLIENT_TIME_NEAR,
            status=attestation_status(issued_at="2026-09-07T12:00:30.000Z"),
            tok=token(token_id=TOKEN_A, host_id=HOST_ID, binding=KEYS["candidate"])),
        # --- chain completeness and rollback (§17.2.1) ------------------------
        "enrollment-root-chain-truncated-rejected": _client_abort(
            "enrollment-root-chain-truncated-rejected",
            "The status is issued by the CURRENT root and names root_epoch 2, but the "
            "challenge presents an EMPTY chain. A broker that drops the chain would hold a "
            "client on a superseded root forever, so the client requires the chain to END at "
            "the epoch the status names - truncation is refused, not silently tolerated "
            "(PROTOCOL.md 17.2.1, chain completeness).",
            "broker_unanchored",
            status=attestation_status(signer="new_root", root_epoch=2),
            keys={"authority": KEYS["authority"], "broker": KEYS["broker"],
                  "candidate": KEYS["candidate"], "new_root": KEYS["new_root"]}),
        "enrollment-root-chain-below-client-epoch-rejected": _client_abort(
            "enrollment-root-chain-below-client-epoch-rejected",
            "The client already holds root epoch 2 - its current root is the one a rotation "
            "introduced - and the challenge offers an empty chain with an epoch-1 status. The "
            "anchor is TWO things: the immutable genesis anchor every chain is verified from, "
            "and the (root, root_epoch) it has upgraded to. It advances only forward, so a "
            "chain ending below the epoch it holds is a rollback and is refused "
            "(PROTOCOL.md 17.2.1, chain completeness).",
            "broker_unanchored", client_anchor_epoch=2, client_current_root="new_root",
            keys={"authority": KEYS["authority"], "broker": KEYS["broker"],
                  "candidate": KEYS["candidate"], "new_root": KEYS["new_root"]}),
        "enrollment-from-upgraded-anchor-accepted": _root_rotation_case(
            "enrollment-from-upgraded-anchor-accepted",
            "The client has ALREADY upgraded to root epoch 2 and the challenge presents the "
            "same one-link chain again. It is re-verified in full from the immutable GENESIS "
            "anchor - a client never verifies a suffix - and accepted because it ends exactly "
            "at the epoch the client holds; the token is signed by the new root. An upgraded "
            "client and a fresh one therefore reach the same root from the same chain "
            "(PROTOCOL.md 17.2.1, client anchor state).",
            chain=[root_rotation(key_epoch=2, new_key=KEYS["new_root"],
                                 grace_until=GRACE_PASSED)],
            artifact_signer="new_root", client_anchor_epoch=2,
            client_current_root="new_root"),
        "credential-reissue-from-upgraded-anchor-accepted": _credential_from_upgraded_anchor(),
        # --- off-host: server authentication before any secret (§17.2.1) ------
        "enrollment-offhost-preflight-happy-path": _offhost(
            "enrollment-offhost-preflight-happy-path",
            "The off-host trace in full. The client opens TLS without yet trusting the peer, "
            "records the server certificate's public key, and sends a secret-free EnrollHello; "
            "the broker's EnrollHelloResult carries the attestation, its status and the root "
            "chain. The client runs every anchor check on that answer AND requires the "
            "attested broker_key to BE the TLS key - only then does a token or a credential "
            "cross the channel. The challenge repeats the attestation verbatim, so the "
            "transcript is self-contained (PROTOCOL.md 17.2.1, server authentication).",
        ),
        "enrollment-offhost-tls-relay-rejected": _offhost(
            "enrollment-offhost-tls-relay-rejected",
            "A relay terminates TLS and presents its own certificate. Every signature in the "
            "preflight answer is genuine - the relay simply forwards the broker's real "
            "attestation - but the attested broker_key is not the key the TLS session was "
            "established with, so the client refuses before sending anything. The attested "
            "delegated key IS the broker's TLS identity: a relay never sees a token or a "
            "credential (PROTOCOL.md 17.2.1, server authentication).",
            tls_key=KEYS["impostor"]["public_key"], reason="broker_unanchored"),
        "enrollment-offhost-request-on-unpreflighted-connection-rejected":
            _offhost_request_on_unpreflighted_connection(),
        "enrollment-offhost-fresh-preflight-on-second-connection-accepted":
            _offhost_fresh_preflight_on_second_connection(),
        "enrollment-decision-by-non-authority-rejected": _decision_by_non_authority(),
        "enrollment-token-host-mismatch": _token_case(
            "enrollment-token-host-mismatch",
            "The token claims a host_id that is not the one the challenge echoes. The claim is "
            "what binds the host without an authority decision, so it MUST equal the host the "
            "broker signed into the challenge - otherwise a token for one host would enrol a "
            "credential on another (PROTOCOL.md 17.2.1, check order).",
            "token_host_mismatch",
            tok=token(token_id=TOKEN_A, host_id=HOST_ID_2, binding=KEYS["candidate"])),
        # --- host enrollment causality (§17.2.2) ------------------------------
        "host-enrollment-token-missing-in-request": _host_case(
            "host-enrollment-token-missing-in-request",
            "The HostEnrollRequest carries no token and the proof produces one. The broker "
            "signed a challenge without ever seeing that token, so the token cannot have "
            "selected the host it echoes: a proof carrying a token the request did not carry "
            "is token_invalid (PROTOCOL.md 17.2.2).",
            request_token=None,
            proof_token=token(token_id=TOKEN_A, host_id=HOST_ID_2, binding=KEYS["candidate"]),
            reason="token_invalid"),
        "host-enrollment-token-changed": _host_case(
            "host-enrollment-token-changed",
            "The proof echoes a DIFFERENT token from the one the request carried. The proof "
            "echoes the EXACT token, so a second token cannot be swapped in after the "
            "challenge is signed (PROTOCOL.md 17.2.2).",
            request_token=token(token_id=TOKEN_A, host_id=HOST_ID_2,
                                binding=KEYS["candidate"]),
            proof_token=token(token_id=TOKEN_B, host_id=HOST_ID_2, binding=KEYS["candidate"]),
            reason="token_invalid"),
        "host-enrollment-late-token": _host_case(
            "host-enrollment-late-token",
            "A tokenless HostEnrollRequest PROPOSES a host - which always needs an authority "
            "decision - and the proof then produces a token claiming one, trying to convert a "
            "pending proposal into a token-bound host after the fact. The causal order is "
            "closed: the token must exist before the challenge is signed "
            "(PROTOCOL.md 17.2.2).",
            request_token=None, host={"new": "db-02"},
            proof_token=token(token_id=TOKEN_A, host_id=HOST_ID_2, binding=KEYS["candidate"]),
            reason="token_invalid"),
        "host-enrollment-kind-mismatch": _host_case(
            "host-enrollment-kind-mismatch",
            "The proof is signed by the pinned key but declares a different actor_kind. A host "
            "enrollment is a CREDENTIAL operation on an existing identity, so the proof's "
            "actor_kind and key are the pinned record's - an additional host never re-opens "
            "the enrolled kind (PROTOCOL.md 17.2.1 check order, 17.2.2).",
            request_token=token(token_id=TOKEN_A, host_id=HOST_ID_2,
                                binding=KEYS["candidate"]),
            proof_token=token(token_id=TOKEN_A, host_id=HOST_ID_2, binding=KEYS["candidate"]),
            actor_kind="device", reason="proof_invalid"),
        # --- root rotation (§17.2.3) ------------------------------------------
        "enrollment-root-rotation-chain-upgrades-anchor": _root_rotation_case(
            "enrollment-root-rotation-chain-upgrades-anchor",
            "The client holds the OLD anchor; the challenge carries a one-link root_chain. The "
            "client verifies the link against its anchor, pins the new root, and only then "
            "verifies the attestation, the status and the token - all signed by the NEW root, "
            "after the grace deadline. The chain is what lets a stale client catch up without "
            "an out-of-band re-provisioning (PROTOCOL.md 17.2.3).",
            chain=[root_rotation(key_epoch=2, new_key=KEYS["new_root"],
                                 grace_until=GRACE_PASSED)],
            artifact_signer="new_root"),
        "enrollment-root-rotation-old-root-within-grace": _root_rotation_case(
            "enrollment-root-rotation-old-root-within-grace",
            "The same chain with the artifacts still signed by the OLD root and broker_time "
            "BEFORE grace_until: both roots verify during the grace window, so a domain can "
            "rotate its root without invalidating everything it signed the day before "
            "(PROTOCOL.md 17.2.3, clock rule).",
            chain=[root_rotation(key_epoch=2, new_key=KEYS["new_root"],
                                 grace_until=GRACE_OPEN)],
            artifact_signer="authority"),
        "enrollment-root-rotation-old-root-after-grace": _root_rotation_case(
            "enrollment-root-rotation-old-root-after-grace",
            "The identical exchange with broker_time at or after grace_until. Only the new root "
            "is accepted now, so the old-root attestation is refused - the deadline is a hard "
            "edge both parties compute from the same chain, and the rotation artifact itself "
            "still verifies from the old root so the client keeps its upgrade path "
            "(PROTOCOL.md 17.2.3, clock rule).",
            chain=[root_rotation(key_epoch=2, new_key=KEYS["new_root"],
                                 grace_until=GRACE_PASSED)],
            artifact_signer="authority", reason="broker_unanchored"),
        # --- the chain is bound to the held PAIR (§17.2.1, client anchor state)
        "enrollment-root-chain-equivocated-branch-rejected": _root_rotation_case(
            "enrollment-root-chain-equivocated-branch-rejected",
            "The client holds root epoch 2 - the root a rotation introduced - and the challenge "
            "presents a chain that is signed perfectly and is NOT that history: a DIFFERENT "
            "epoch-2 rotation by the same genesis root, then an epoch-3 successor of it. Every "
            "link verifies from its predecessor and the chain ends above the epoch the client "
            "holds, so neither the chain walk nor the rollback rule catches it. The anchor is a "
            "PAIR, so the chain must CONTAIN it - a link at the held key_epoch introducing "
            "exactly the held root. Two epoch-2 rotations by one root is equivocation, and a "
            "client that already committed to one of them never crosses to the other "
            "(PROTOCOL.md 17.2.1, client anchor state; 17.2.3).",
            chain=[root_rotation(key_epoch=2, new_key=KEYS["next_root"],
                                 grace_until=GRACE_PASSED),
                   root_rotation(key_epoch=3, new_key=KEYS["branch_root"],
                                 grace_until=GRACE_PASSED, signer="next_root")],
            chain_roles=("next_root", "branch_root"), artifact_signer="branch_root",
            reason="broker_unanchored", client_anchor_epoch=2, client_current_root="new_root",
            roles=("authority", "broker", "candidate", "new_root", "next_root",
                   "branch_root")),
        "enrollment-root-chain-skips-held-epoch-rejected": _root_rotation_case(
            "enrollment-root-chain-skips-held-epoch-rejected",
            "The client holds root epoch 2 and the challenge presents a chain that jumps from "
            "the genesis root straight to an epoch-3 rotation. It is well formed - strictly "
            "increasing, every link signed by its predecessor - and it ends ABOVE the epoch the "
            "client holds, but it never passes through the pair the client committed to. A gap "
            "is not an upgrade path: the client cannot tell a domain that skipped an epoch from "
            "one that rewrote it, so it refuses rather than re-anchoring "
            "(PROTOCOL.md 17.2.1, client anchor state).",
            chain=[root_rotation(key_epoch=3, new_key=KEYS["next_root"],
                                 grace_until=GRACE_PASSED)],
            chain_roles=("next_root",), artifact_signer="next_root",
            reason="broker_unanchored", client_anchor_epoch=2, client_current_root="new_root",
            roles=("authority", "broker", "candidate", "new_root", "next_root")),
        "enrollment-from-upgraded-anchor-advances-accepted": _root_rotation_case(
            "enrollment-from-upgraded-anchor-advances-accepted",
            "The client holds root epoch 2 and the challenge presents a two-link chain that "
            "PASSES THROUGH it and advances: link one introduces exactly the root the client "
            "holds, link two rotates on to epoch 3. The chain is re-verified in full from the "
            "immutable genesis anchor, binds to the held pair, and the client advances to the "
            "epoch-3 root - which is what signs the attestation and its status. Binding the "
            "chain to the held pair refuses another history without freezing the client on the "
            "epoch it happens to hold (PROTOCOL.md 17.2.1, client anchor state; 17.2.3).",
            chain=[root_rotation(key_epoch=2, new_key=KEYS["new_root"],
                                 grace_until=GRACE_PASSED),
                   root_rotation(key_epoch=3, new_key=KEYS["next_root"],
                                 grace_until=GRACE_PASSED, signer="new_root")],
            artifact_signer="next_root", client_anchor_epoch=2, client_current_root="new_root",
            roles=("authority", "broker", "candidate", "new_root", "next_root")),
        # --- closed value domains: message_malformed (§17.2.1) ----------------
        "enrollment-hello-nonce-h-invalid-alphabet-rejected": _malformed_client_message(
            "enrollment-hello-nonce-h-invalid-alphabet-rejected",
            "The preflight's nonce_h is spelled in standard base64: 22 characters, one of them "
            "the '+' that base64url does not have. Value domains are closed and are checked "
            "FIRST, so the BROKER - the side that received this message - refuses it with "
            "message_malformed and answers nothing: there is no record, no challenge, and "
            "nothing for the client to abort at (PROTOCOL.md 17.2.1, value domains).",
            [message("EnrollHello",
                     enroll_hello(nonce_h=nonce_wrong_alphabet("h-mal-alphabet")))],
            channel="offhost", tls_key=TLS_KEY),
        "enrollment-request-nonce-c-padded-rejected": _malformed_client_message(
            "enrollment-request-nonce-c-padded-rejected",
            "The request's nonce_c is the canonical nonce with its base64 padding restored. The "
            "bytes are the same and the string is not: a nonce is a canonical unpadded "
            "base64url value, so one nonce has exactly one spelling and an anti-replay index "
            "cannot be split by re-spelling the same 16 bytes. The broker refuses the message "
            "it received (PROTOCOL.md 17.2.1, value domains).",
            [message("EnrollRequest",
                     enroll_request(actor_kind="agent", key=KEYS["candidate"],
                                    nonce_c=nonce_padded("c-mal-padded")))]),
        "enrollment-challenge-nonce-b-wrong-length-rejected": _malformed_challenge(
            "enrollment-challenge-nonce-b-wrong-length-rejected",
            "The challenge's nonce_b is canonical base64url of 18 bytes rather than 16. The "
            "broker signed it, so every signature verifies; the CLIENT refuses the message it "
            "received, because a nonce's WIDTH is part of its domain - 'some bytes' is not an "
            "anti-replay guarantee two implementations can agree on "
            "(PROTOCOL.md 17.2.1, value domains).",
            nonce_b=nonce_wrong_length("b-mal-length")),
        "enrollment-challenge-nonce-b-noncanonical-rejected": _malformed_challenge(
            "enrollment-challenge-nonce-b-noncanonical-rejected",
            "The challenge's nonce_b is 22 characters of the right alphabet whose trailing pad "
            "bits are NOT zero, so it does not re-encode to itself: a second spelling of one "
            "nonce. Length and alphabet alone would accept it, which is why the domain is "
            "canonicity - two spellings of one nonce are two entries in a spent-nonce index "
            "(PROTOCOL.md 17.2.1, value domains).",
            nonce_b=nonce_noncanonical("b-mal-canon")),
        "enrollment-challenge-policy-string-boolean-rejected": _malformed_policy(
            "enrollment-challenge-policy-string-boolean-rejected",
            "policy.token_required is the STRING \"true\". JSON has a boolean and this is not "
            "it: a client that coerces truthiness and a client that does not would read "
            "opposite policies from the same signed challenge, so the value is refused rather "
            "than guessed (PROTOCOL.md 17.2.1, value domains).",
            token_required="true"),
        "enrollment-challenge-policy-unknown-alg-rejected": _malformed_policy(
            "enrollment-challenge-policy-unknown-alg-rejected",
            "policy.allowed_algs offers an algorithm outside the closed set {ed25519, es256}. "
            "The negotiation vocabulary is closed, so an unknown name is not a forward-"
            "compatible extension the client may ignore: it is a policy the client cannot "
            "evaluate, and a silently ignored member would let a domain advertise a strength it "
            "never had (PROTOCOL.md 17.2.1, 17.2.4).",
            allowed_algs=["ed25519", "rsa2048"]),
        "enrollment-challenge-policy-duplicate-alg-rejected": _malformed_policy(
            "enrollment-challenge-policy-duplicate-alg-rejected",
            "policy.allowed_algs repeats ed25519. The member is a SET, so a repeat has no "
            "meaning and no canonical form - the same argument the closed JSON domain makes "
            "about a repeated member name (PROTOCOL.md 17.2.1, value domains).",
            allowed_algs=["ed25519", "ed25519"]),
        "enrollment-challenge-policy-empty-algs-rejected": _malformed_policy(
            "enrollment-challenge-policy-empty-algs-rejected",
            "policy.allowed_algs is the EMPTY array. It is not a domain that accepts nothing - "
            "it is a challenge with no negotiation input at all, and message_malformed comes "
            "before alg_unsupported in the normative order precisely so the client reports the "
            "malformed message rather than blaming its own key "
            "(PROTOCOL.md 17.2.1, check order).",
            allowed_algs=[]),
        # --- session binding and the two-step status poll (§17.2.1) ----------
        "enrollment-status-recovery-two-step-accepted": _status_two_step(),
        "enrollment-status-preplay-on-other-connection-rejected":
            _status_preplay_other_connection(),
        "enrollment-status-replayed-second-poll-rejected": _status_replayed_second_poll(),
        "enrollment-status-challenge-expired-rejected": _status_challenge_expired(),
        "enrollment-status-fresh-challenge-after-consumed-accepted":
            _status_fresh_challenge_after_consumed(),
        "enrollment-status-signed-by-other-key-rejected": _status_signed_by_other_key(),
        # --- the status challenge is a challenge, gated like every other -----
        "enrollment-status-challenge-after-attestation-expiry-rejected":
            _status_challenge_after_attestation_expiry(),
        "enrollment-status-challenge-under-renewed-attestation-accepted":
            _status_challenge_under_renewed_attestation(),
        "enrollment-status-response-after-attestation-expiry-rejected":
            _status_response_after_attestation_expiry(),
        "enrollment-proof-on-other-connection-rejected": _proof_on_other_connection(),
        "credential-proof-on-other-connection-rejected":
            _credential_proof_on_other_connection(),
        # --- the broker's authority at the COMMIT's own instant (§17.2.1) ----
        "enrollment-pending-commit-after-attestation-expiry-rejected": (
            _pending_commit_window(
                "enrollment-pending-commit-after-attestation-expiry-rejected",
                "The broker's attestation expires two seconds after client_time. The challenge "
                "is issued inside that window, and the delegated-broker-signed "
                "enrollment.decision reaches the broker five seconds after it closed. "
                "Applying a decision and pinning the identity are ONE action, judged at ITS "
                "own instant - not at the instant the challenge was signed - so the commit is "
                "refused with authority_invalid. The client's window check at client_time "
                "passes: it is the other clock, and a client's view of an attestation is not "
                "the broker's authority to act. The Phase A refusal writes nothing, so the "
                "record stays pending for a valid decision "
                "(PROTOCOL.md 17.2.1, check order; 17.2.3).",
                commit_at=COMMIT_AFTER_ATT)),
        "enrollment-pending-commit-before-attestation-expiry-accepted": (
            _pending_commit_window(
                "enrollment-pending-commit-before-attestation-expiry-accepted",
                "The identical exchange with the commit one second earlier, still inside the "
                "same attestation window: the delegated broker key holds authority at the "
                "instant it applies the decision and pins the identity, so the enrollment "
                "commits. The pair isolates the check - only the commit instant differs "
                "between the two transcripts - so a conforming implementation cannot pass "
                "both by ignoring the window (PROTOCOL.md 17.2.1, check order; 17.2.3).",
                commit_at=COMMIT_WITHIN_ATT, expected="accept")),
        "enrollment-pending-commit-under-renewed-attestation-accepted":
            _pending_commit_under_renewed_attestation(),
        # --- one key per action: the mid-exchange REKEY (§17.2.1, §17.2.3) ---
        "enrollment-mid-exchange-rekey-superseded-signatures-rejected": _mid_exchange_rekey(
            "enrollment-mid-exchange-rekey-superseded-signatures-rejected",
            "The broker REKEYS mid-exchange: attestation A names the delegated key the first "
            "recovery poll is served with, and B - presented in the second poll's "
            "EnrollStatusChallenge, with its own fresh status and matching digest - names "
            "ANOTHER delegated key over a window that opens between the two polls. Both "
            "attestations are on the wire, both chain to the client's anchor, and every "
            "signature in the transcript verifies. The second challenge is signed by B, as a "
            "bootstrap-carrying message must be; the EnrollStatusRESPONSE that follows it is "
            "still signed by A - the key B superseded - at an instant where B is the effective "
            "attestation. A broker signature is bound to ONE key, the broker_key of the "
            "attestation effective at that action's own instant, never to the union of the keys "
            "seen in the exchange, so the answer is refused with broker_unanchored and the "
            "client aborts. The result the response carries is pinned back inside A's reign and "
            "is signed by A quite correctly: what is superseded is the key's authority to sign "
            "NEW actions, not the artifacts it signed while it held it "
            "(PROTOCOL.md 17.2.1, relational checks; 17.2.3).",
            response_signer="broker", expected="reject"),
        "enrollment-mid-exchange-rekey-accepted": _mid_exchange_rekey(
            "enrollment-mid-exchange-rekey-accepted",
            "The identical wire with the answer signed by B. A rekey carries an exchange when "
            "every action is signed by the key effective at IT: the first poll is issued, "
            "answered and its result pinned under A; the second poll's challenge presents B and "
            "is signed by B; the answer that follows B's activation is signed by B. The pair "
            "isolates the binding - only the response's signer differs between the two "
            "transcripts - so an implementation cannot pass both by accepting any attested key, "
            "and the rule refuses a superseded key without refusing a legitimate rekey "
            "(PROTOCOL.md 17.2.1, relational checks; 17.2.3).",
            response_signer="broker_next"),
        "enrollment-mid-exchange-rekey-decision-by-superseded-key-rejected":
            _mid_exchange_rekey_decision(),
        # --- the held root pair advances within an exchange (§17.2.1) --------
        "enrollment-multi-bootstrap-root-rollback-rejected": _multi_bootstrap_root_rollback(),
        "enrollment-multi-bootstrap-root-forward-accepted": _multi_bootstrap_root_forward(),
        "enrollment-direct-commit-after-attestation-expiry-rejected":
            _direct_commit_after_attestation_expiry(),
        "enrollment-proof-processed-after-challenge-expiry-rejected":
            _proof_after_challenge_expiry(),
        # --- the status names the attestation it speaks about (§17.2.1) ------
        "enrollment-superseded-attestation-with-fresh-status-rejected": (
            _superseded_attestation_status(
                "enrollment-superseded-attestation-with-fresh-status-rejected",
                "The broker holds two attestations - A, older and still inside its window, "
                "and B, newer, active and naming a DIFFERENT delegated key - and presents A "
                "with a fresh, anchor-signed, current-root status whose attestation_digest "
                "names B. Freshness alone would pass; the digest binds the statement to an "
                "artifact, and a status about B proves nothing about A. It therefore counts "
                "as ABSENT and the client aborts with attestation_stale - not "
                "broker_unanchored, because the presented attestation chains to the anchor "
                "perfectly well; what is missing is a current statement about IT "
                "(PROTOCOL.md 17.2.1, the status names its attestation).",
                digest=attestation_digest(attestation(broker_key=KEYS["broker_next"],
                                                      not_before=ATT_LATER_NOT_BEFORE)))),
        "enrollment-status-digest-mismatch-rejected": _superseded_attestation_status(
            "enrollment-status-digest-mismatch-rejected",
            "The status names a digest computed over the presented artifact WITH its "
            "signature member included, rather than over its signed members. The preimage is "
            "exactly the bytes the artifact's own signature covers - JCS(artifact minus sig) "
            "- so hashing the wrong bytes names no attestation the broker holds, and the "
            "status counts as absent: attestation_stale. This pins the preimage itself, "
            "which is the half of the rule a plausible implementation gets wrong "
            "(PROTOCOL.md 17.2.1, the status names its attestation).",
            digest=SV.b64u(hashlib.sha256(jcs(attestation())).digest())),
        "enrollment-revoked-status-for-another-attestation-rejected": (
            _superseded_attestation_status(
                "enrollment-revoked-status-for-another-attestation-rejected",
                "A fresh, anchor-signed status that says revoked: true - about ANOTHER "
                "attestation. A revocation of B is not a revocation of A: the digest binds "
                "the statement to one artifact, so the status proves nothing about the one "
                "presented and counts as ABSENT, exactly as a non-revoking status naming "
                "another artifact does. The verdict is attestation_stale, not "
                "attestation_revoked - the relational digest check comes BEFORE the status "
                "is read as evidence either way, so a broker cannot be made to look revoked "
                "by a statement about someone else's attestation, and cannot escape a real "
                "revocation by presenting a different one "
                "(PROTOCOL.md 17.2.1, the status names its attestation).",
                digest=attestation_digest(attestation(broker_key=KEYS["broker_next"],
                                                      not_before=ATT_LATER_NOT_BEFORE)),
                revoked=True)),
        "enrollment-root-rotation-chain-broken": _root_rotation_case(
            "enrollment-root-rotation-chain-broken",
            "A two-link chain whose SECOND link is not signed by the root the first introduced. "
            "A chain is only a chain if every link is signed by its predecessor; a break means "
            "the client cannot reach the claimed root from its anchor and must refuse "
            "(PROTOCOL.md 17.2.3).",
            chain=[root_rotation(key_epoch=2, new_key=KEYS["new_root"],
                                 grace_until=GRACE_PASSED),
                   root_rotation(key_epoch=3, new_key=KEYS["next_root"],
                                 grace_until=GRACE_PASSED, signer="authority")],
            artifact_signer="next_root", reason="broker_unanchored",
            roles=("authority", "broker", "candidate", "new_root", "next_root")),
    }
    vectors.update(gen_issue30_vectors())
    for fid, (defects, before, after) in WITNESS_REFUSALS.items():
        vectors[fid]["refusal"] = {"defects": defects, "before": before, "after": after}
    return {fid: {"id": fid, **body} for fid, body in vectors.items()}


# --- The Authority-family envelope fixtures (conformance.md §1b) --------------
# Generated here rather than hand-written, because each of them carries
# a REAL envelope signature by the authority principal AND, for the portable
# artifacts, a real inner signature the validator re-verifies.

def broker_envelope(etype: str, payload: dict, seq: int, *, event_tag: str,
                    signer: str = "broker", actor_id: str = BROKER_ID) -> dict:
    """A control event published by the **broker principal** (§17.2.3): a broker
    is an enrolled `service` whose `actor.id` is its `broker_id` and whose pinned
    key is the attested `broker_key`, so it publishes as itself, on its own
    stream, and Phase A is the ordinary rule."""
    return _envelope(etype, payload, seq, event_tag=event_tag, signer=signer,
                     actor_id=actor_id, stream_id=BROKER_STREAM_ID,
                     service="trenza-broker")


def _envelope(etype: str, payload: dict, seq: int, *, event_tag: str, signer: str,
              actor_id: str, stream_id: str, service: str) -> dict:
    event = {
        "event_id": ulid(event_tag), "schema": "trenza.event", "schema_major": 1,
        "schema_minor": 0, "type": etype,
        "actor": {"kind": "service", "id": actor_id},
        "stream_id": stream_id, "stream_epoch": 1, "producer_seq": seq,
        "producer_time": "2026-09-07T12:00:06.000Z",
        "context": {"host_id": HOST_ID, "service": service},
        "routing": {"scope": "domain"}, "content_type": "application/json",
        "payload": payload,
    }
    record = key_of(signer)
    return {**event, "sig": {"alg": record["alg"], "key_id": record["key_id"],
                             "value": sign_as(signer, SV.canonical(event))}}


def gen_authority_events() -> dict[str, dict]:
    """The Authority-family envelope fixtures, with REAL envelope signatures and
    real inner artifact signatures, each stating the attestation state it is
    judged under."""
    artifact = attestation()
    revocation = attestation(revoked=True)
    expired = attestation(not_before="2026-01-01T00:00:00.000Z",
                          valid_until="2026-06-01T00:00:00.000Z")
    # The broker's SECOND delegated key, attested in four states around
    # broker_time (2026-09-07T12:00:05Z) so the selection rule is pinned from
    # every side (§17.2.3, deterministic attestation selection).
    next_key = KEYS["broker_next"]
    pre_activation = attestation(broker_key=next_key, not_before=ATT_NOT_ACTIVE_YET)
    overlapping = attestation(broker_key=next_key, not_before=ATT_LATER_NOT_BEFORE)
    latest_expired = attestation(broker_key=next_key, not_before=ATT_LATER_NOT_BEFORE,
                                 valid_until=ATT_LATER_VALID_UNTIL)
    ambiguous = attestation(broker_key=next_key)          # the SAME not_before as `artifact`
    es256_broker = KP.key_record(KP.ES256, SV.b64u_dec(SV.es256_pub(SV.ES256_PRODUCER_SEED)))
    anchor = KEYS["authority"]
    judged = {"authority_key": anchor, "authority_actor_id": AUTHORITY_ACTOR_ID,
              "broker_time": BROKER_TIME, "attestations": [artifact]}

    def fixture(description, event, *, expected="accept", reject_reason=None,
                grammar_reject=False, extra=None, judge=True):
        body = {"category": "event-schema", "expected": expected,
                "description": description, "authority_key": anchor}
        if reject_reason is not None:
            body["reject_reason"] = reject_reason
        if grammar_reject:
            body["grammar_reject"] = True
        if judge:
            body.update(judged)
        body.update(extra or {})
        body["inputs" if isinstance(event, list) else "input"] = event
        return body

    pending_payload = {"enrollment_id": ENROLL_A, "actor_kind": "service",
                       "key": KEYS["candidate"], "host": {"new": "db-01"},
                       "requested_at": REQUESTED_AT, "expires_at": ENROLLMENT_EXPIRES}
    decision_payload = {"enrollment_id": ENROLL_A, "decision": "approve",
                        "host_id": HOST_ID, "delegation": ["device"]}
    genesis_payload = {"actor_id": ACTOR_ID, "key_epoch": 1, "authority": "enrollment",
                       "new_key": KEYS["candidate"]}

    return {
        # --- published by the domain authority principal ----------------------
        "event-schema-authority-attestation-valid": fixture(
            "Both forms of authority.attestation on the authority principal's stream. The "
            "payload IS the portable artifact - the inner sig by the domain authority key "
            "over the JCS form of its other members travels with it - under the ordinary "
            "envelope sig of 4.7, so a challenge carries the payload verbatim and it verifies "
            "unchanged in both places (PROTOCOL.md 17.2.1, 17.2.3).",
            [authority_envelope("authority.attestation", artifact, 4, event_tag="EVATTA"),
             authority_envelope("authority.attestation", revocation, 5, event_tag="EVATTB")]),
        "event-schema-enrollment-decision-valid": fixture(
            "A valid enrollment.decision published by the domain authority principal: it "
            "approves a pending enrollment, SELECTS the host binding and issues the delegation "
            "the pin records. delegation never comes from the client - a token, a decision, or "
            "principal.grants is its only source (PROTOCOL.md 17.2.1, 17.2.3).",
            authority_envelope("enrollment.decision", decision_payload, 6,
                               event_tag="EVDECA")),
        "event-schema-principal-grants-valid": fixture(
            "A valid principal.grants: the authority changes an enrolled principal's "
            "delegation set after enrollment. It is the ONLY way a grant changes once the pin "
            "exists, and it is always signed (PROTOCOL.md 17.2.1, 17.2.3).",
            authority_envelope("principal.grants",
                               {"actor_id": ACTOR_ID, "delegation": ["human", "device"]}, 7,
                               event_tag="EVGRNT")),
        "event-schema-identity-revision-root-rotation-valid": fixture(
            "The root rotation on the wire: an identity.revision on the domain authority "
            "principal, signed by the CURRENT root, whose payload is the portable "
            "root-rotation artifact - the one revision that carries grace_until and an inner "
            "sig, so a challenge's root_chain can lift it verbatim and a client holding the "
            "old anchor can upgrade (PROTOCOL.md 17.2.3).",
            authority_envelope("identity.revision",
                               root_rotation(key_epoch=2, new_key=KEYS["new_root"]), 8,
                               event_tag="EVREVRT")),
        # --- published by the BROKER principal (§17.2.3) ----------------------
        "event-schema-identity-revision-genesis-by-broker-principal": fixture(
            "The genesis identity.revision an enrolment writes, published by the ENROLLING "
            "BROKER as itself: actor.id is its broker_id, the stream is its own, and the "
            "envelope sig is by its pinned - attested - key. Phase A is therefore the "
            "ordinary rule for a broker exactly as for any principal; what makes it an "
            "authority operation is that the pin's attestation is current "
            "(PROTOCOL.md 9, 17.2.1 step 4, 17.2.3).",
            broker_envelope("identity.revision", genesis_payload, 4, event_tag="EVREVGN")),
        "event-schema-enrollment-pending-by-broker-principal": fixture(
            "enrollment.pending, published by the enrolling broker principal on its own "
            "stream: the operator-visible notice that a tokenless enrollment awaits an "
            "authority decision, carrying the candidate KeyRecord and the host PROPOSAL "
            "({id} or {new: name}) - the binding is not authoritative until a decision selects "
            "it (PROTOCOL.md 17.2.1; event-schemas.md Authority family).",
            broker_envelope("enrollment.pending", pending_payload, 5, event_tag="EVPEND")),
        "event-schema-enrollment-decision-by-broker-principal": fixture(
            "An enrollment.decision published by an attested BROKER principal rather than the "
            "domain authority principal. Both hold authority in v1 - the domain root and a "
            "currently attested delegated broker key - and nothing else does "
            "(PROTOCOL.md 17.2.1 decision authority, 17.2.3).",
            broker_envelope("enrollment.decision", decision_payload, 6, event_tag="EVDECB")),
        # --- the genesis route is exactly one (§17.2.3) -----------------------
        "event-schema-genesis-revision-by-authority-principal-rejected": fixture(
            "The genesis identity.revision an enrolment writes, published by the DOMAIN "
            "AUTHORITY principal on its own stream and signed by the root. Every signature "
            "verifies and the publisher holds every other authority in the domain - and it is "
            "still refused. The genesis has exactly ONE route: the broker that committed the "
            "enrollment publishes it as the broker principal, signed with its effective "
            "attested key, so an enrolment's first fact is attributable to the broker that "
            "made the pin. A second route would let the authority mint identities no broker "
            "ever enrolled, and a reader could not tell which principal to hold responsible "
            "for the pin. Non-genesis authority: enrollment revisions - an operator rotation "
            "or revocation at key_epoch >= 2 - keep both routes "
            "(PROTOCOL.md 17.2.1 step 4, 17.2.3).",
            authority_envelope("identity.revision", genesis_payload, 23,
                               event_tag="EVREVGA"),
            expected="reject", reject_reason="authority_invalid"),
        # --- deterministic attestation selection (§17.2.3) --------------------
        "event-schema-authority-event-attestation-pre-activation-rejected": fixture(
            "The broker holds two attestations: the current one naming its first key, and a "
            "second naming a NEW key whose not_before is still in the future at broker_time. "
            "The event is signed with that new key. An attestation that has not activated is "
            "not a candidate, so the effective attestation is still the first one and the pin "
            "is still the first key: this fails Phase A as an ordinary signature failure, not "
            "as an authority question. Pre-publishing the next attestation is how a rotation is "
            "staged, and staging it never moves the pin early (PROTOCOL.md 9, 17.2.3).",
            broker_envelope("enrollment.decision", decision_payload, 24, event_tag="EVATPRX",
                            signer="broker_next"),
            expected="reject", reject_reason="sig_invalid",
            extra={"attestations": [artifact, pre_activation]}),
        "event-schema-authority-event-attestation-pre-activation-current-key-accepted": fixture(
            "The same staged rotation, with the event signed by the key that is actually "
            "effective at broker_time. The pending attestation changes nothing until it "
            "activates, so the broker keeps publishing with its current key and the domain can "
            "stage the next delegation without a flag day (PROTOCOL.md 17.2.3).",
            broker_envelope("enrollment.decision", decision_payload, 25, event_tag="EVATPRA"),
            extra={"attestations": [artifact, pre_activation]}),
        "event-schema-authority-event-attestation-superseded-key-rejected": fixture(
            "Both attestations are inside their windows at broker_time, and the event is signed "
            "by the OLDER key. Selection is by the greatest not_before, so the newer "
            "attestation is effective and the older key is permanently superseded - even though "
            "its own valid_until has not passed. Without that rule an overlap would leave two "
            "keys simultaneously pinned for one principal, and a compromised old key would stay "
            "usable for the whole remainder of its window (PROTOCOL.md 9, 17.2.3).",
            broker_envelope("enrollment.decision", decision_payload, 26, event_tag="EVATSPX"),
            expected="reject", reject_reason="sig_invalid",
            extra={"attestations": [artifact, overlapping]}),
        "event-schema-authority-event-attestation-overlap-current-key-accepted": fixture(
            "The same overlap with the event signed by the NEWER key. The rotation takes effect "
            "the moment the new attestation activates, not when the old one expires, so the "
            "overlap is a hand-over window for the RELYING parties and never a period of two "
            "live pins (PROTOCOL.md 17.2.3).",
            broker_envelope("enrollment.decision", decision_payload, 27, event_tag="EVATSPA",
                            signer="broker_next"),
            extra={"attestations": [artifact, overlapping]}),
        "event-schema-authority-event-attestation-latest-expired-rejected": fixture(
            "The newer attestation activated and has since expired, while the older one's "
            "window still holds. The event is signed by the newer - effective - key, so Phase A "
            "passes and the AUTHORITY fails: supersession is permanent, so an expired latest "
            "attestation is not repaired by an older window. Otherwise a broker could let its "
            "current delegation lapse and silently fall back to a key the authority had already "
            "replaced (PROTOCOL.md 17.2.3).",
            broker_envelope("enrollment.decision", decision_payload, 28, event_tag="EVATEXX",
                            signer="broker_next"),
            expected="reject", reject_reason="authority_invalid",
            extra={"attestations": [artifact, latest_expired]}),
        "event-schema-authority-event-attestation-superseded-after-expiry-rejected": fixture(
            "The same state with the event signed by the OLDER key, whose window still holds. "
            "It is the mirror of the previous case and it fails EARLIER: the effective "
            "attestation is still the expired newer one, so the older key is not this "
            "principal's pin at all and the envelope fails Phase A. A broker whose delegation "
            "lapsed cannot reach back to a superseded key (PROTOCOL.md 9, 17.2.3).",
            broker_envelope("enrollment.decision", decision_payload, 29, event_tag="EVATEXS"),
            expected="reject", reject_reason="sig_invalid",
            extra={"attestations": [artifact, latest_expired]}),
        "event-schema-authority-event-attestation-ambiguous-rejected": fixture(
            "Two attestations for one broker, naming DIFFERENT keys with the SAME not_before. "
            "There is no greatest one, so the effective attestation is undefined and the broker "
            "has none: the state is refused rather than resolved by list order, document order "
            "or arrival order, any of which would let two implementations pin different keys "
            "for one principal. The authority MUST NOT issue such a pair "
            "(PROTOCOL.md 17.2.3).",
            broker_envelope("enrollment.decision", decision_payload, 30, event_tag="EVATAMB"),
            expected="reject", reject_reason="authority_invalid",
            extra={"attestations": [artifact, ambiguous]}),
        # --- authority negatives ---------------------------------------------
        "event-schema-authority-event-attestation-expired": fixture(
            "A broker principal publishes an enrollment.decision while its attestation's "
            "[not_before, valid_until] window has already closed at broker_time. The envelope "
            "signature is perfectly valid - Phase A passes - and it is the AUTHORITY that "
            "fails: an expired attestation invalidates the broker's authority operations from "
            "that point, while pins it already committed keep their origin facts "
            "(PROTOCOL.md 17.2.3).",
            broker_envelope("enrollment.decision", decision_payload, 7, event_tag="EVDECEX"),
            expected="reject", reject_reason="authority_invalid",
            extra={"attestations": [expired]}),
        "event-schema-authority-event-attestation-revoked": fixture(
            "The same event from a broker whose attestation has been REVOKED. Revocation is "
            "the artifact form {broker_id, revoked: true}: the broker principal keeps its "
            "identity but holds no authority, so it can enrol nobody "
            "(PROTOCOL.md 17.2.3).",
            broker_envelope("enrollment.decision", decision_payload, 8, event_tag="EVDECRV"),
            expected="reject", reject_reason="authority_invalid",
            extra={"attestations": [artifact, revocation]}),
        "event-schema-authority-event-unrelated-key": fixture(
            "An enrollment.decision published by an ordinary enrolled principal - neither the "
            "domain authority principal nor a broker with any attestation. There is no "
            "capability-style grant in v1, so no other principal has authority and the event "
            "is refused before any content check (PROTOCOL.md 17.2.1, 17.2.3).",
            _envelope("enrollment.decision", decision_payload, 9, event_tag="EVDECNA",
                      signer="candidate", actor_id=ACTOR_ID, stream_id=SV.STREAM,
                      service="reporter"),
            expected="reject", reject_reason="authority_invalid"),
        "event-schema-authority-event-root-key-actor-mismatch": fixture(
            "An envelope whose actor is the BROKER principal but whose signature is by the "
            "domain ROOT key. A broker publishes as ITSELF: Phase A verifies the envelope "
            "against the ACTOR's own pin, and the root key is not that principal's key, so "
            "this fails as an ordinary signature failure rather than as a subtle authority "
            "question (PROTOCOL.md 9, 17.2.3).",
            broker_envelope("enrollment.decision", decision_payload, 10, event_tag="EVDECRK",
                            signer="authority"),
            expected="reject", reject_reason="sig_invalid"),
        # --- shape negatives (grammar rejects; no authority judgement) --------
        "event-schema-authority-attestation-unsigned": fixture(
            "An authority.attestation with no ENVELOPE sig. An unsigned attestation would let "
            "any writer on the authority stream mint a broker delegation, so it is refused in "
            "Phase A (PROTOCOL.md 5, 9, 17.2.3).",
            {k: v for k, v in authority_envelope("authority.attestation", revocation, 11,
                                                 event_tag="EVATTNS").items() if k != "sig"},
            expected="reject", reject_reason="control_event_unsigned", grammar_reject=True,
            judge=False),
        "event-schema-authority-attestation-artifact-unsigned": fixture(
            "An authority.attestation whose ENVELOPE sig is present but whose payload carries "
            "no inner sig. The envelope signature only says who published the event; it is the "
            "inner sig that makes the artifact portable, so a payload without one cannot be "
            "carried into a challenge and verified there (PROTOCOL.md 17.2.1, 17.2.3).",
            authority_envelope("authority.attestation",
                               {k: v for k, v in artifact.items() if k != "sig"}, 12,
                               event_tag="EVATTNA"),
            expected="reject", reject_reason="attestation_artifact_unsigned",
            grammar_reject=True, judge=False),
        "event-schema-authority-attestation-artifact-key-id-mislabeled": fixture(
            "An authority.attestation whose payload signature verifies against the domain "
            "authority key but whose inner sig.key_id names another key. The rule reaches "
            "INNER artifact signatures too: a container names the key it was made with, so an "
            "artifact that mislabels its signer cannot be resolved by key_id in the log and "
            "out of band in a challenge and give the same answer "
            "(PROTOCOL.md 4.3, 17.2.4; event-schemas.md Authority family).",
            authority_envelope(
                "authority.attestation",
                {**artifact, "sig": dict(artifact["sig"],
                                         key_id=KEYS["candidate"]["key_id"])}, 13,
                event_tag="EVATTKM"),
            expected="reject", reject_reason="key_id_mismatch", grammar_reject=True,
            judge=False),
        "event-schema-authority-attestation-both-forms": fixture(
            "An authority.attestation carrying revoked: true AND the attestation members. Like "
            "identity.revision, it performs exactly one operation: a record that both attests "
            "and revokes has no defined effect (PROTOCOL.md 17.2.3).",
            authority_envelope("authority.attestation",
                               signed("authority", {"broker_id": BROKER_ID, "revoked": True,
                                                    "broker_key": KEYS["broker"],
                                                    "domain": DOMAIN,
                                                    "not_before": ATT_NOT_BEFORE,
                                                    "valid_until": ATT_VALID_UNTIL}), 14,
                               event_tag="EVATTX"),
            expected="reject", reject_reason="attestation_form_invalid", grammar_reject=True,
            judge=False),
        "event-schema-authority-attestation-es256-broker-key": fixture(
            "An authority.attestation attesting an es256 broker key. Broker and authority keys "
            "are ed25519 in v1 so a bootstrap client can verify a challenge, a token and a "
            "genesis revision before any algorithm negotiation; es256 is optional for "
            "principal keys only (PROTOCOL.md 17.2.1, 17.2.4).",
            authority_envelope("authority.attestation",
                               signed("authority", {"broker_id": BROKER_ID,
                                                    "broker_key": es256_broker,
                                                    "domain": DOMAIN,
                                                    "not_before": ATT_NOT_BEFORE,
                                                    "valid_until": ATT_VALID_UNTIL}), 15,
                               event_tag="EVATTE"),
            expected="reject", reject_reason="key_alg_not_ed25519", grammar_reject=True,
            judge=False),
        "event-schema-identity-revision-root-rotation-missing-artifact": fixture(
            "A rotation whose subject IS the domain authority principal but that carries "
            "neither grace_until nor the inner sig, signed by the current root like any root "
            "rotation. The root form is selected by the SUBJECT, never by the presence of its "
            "members: a root rotation must be the portable six-field artifact, so this is "
            "root_rotation_form_invalid rather than an ordinary rotation (PROTOCOL.md 17.2.3).",
            authority_envelope("identity.revision",
                               {"actor_id": AUTHORITY_ACTOR_ID, "key_epoch": 2,
                                "authority": "self", "new_key": KEYS["new_root"]}, 31,
                               event_tag="EVREVRM"),
            expected="reject", reject_reason="root_rotation_form_invalid",
            grammar_reject=True, judge=False,
            extra={"authority_actor_id": AUTHORITY_ACTOR_ID}),
        "event-schema-identity-revision-grace-on-ordinary-rotation": fixture(
            "An ordinary principal rotation that carries grace_until. Only the ROOT rotation "
            "has a grace deadline and an inner sig: on any other revision they are malformed, "
            "because nothing downstream would know which key the deadline governs "
            "(PROTOCOL.md 17.2.3).",
            authority_envelope("identity.revision",
                               {"actor_id": ACTOR_ID, "key_epoch": 2, "authority": "enrollment",
                                "new_key": KEYS["candidate"], "grace_until": GRACE_OPEN}, 16,
                               event_tag="EVREVGR"),
            expected="reject", reject_reason="root_rotation_form_invalid",
            grammar_reject=True, judge=False),
        "event-schema-enrollment-decision-unsigned": fixture(
            "An enrollment.decision with no sig. The Authority family is always signed "
            "regardless of require_signatures, and the check is Phase A: nothing is written "
            "and no sequence advances (PROTOCOL.md 5, 9).",
            {k: v for k, v in broker_envelope("enrollment.decision", decision_payload, 17,
                                              event_tag="EVDECNS").items() if k != "sig"},
            expected="reject", reject_reason="control_event_unsigned", grammar_reject=True,
            judge=False),
        "event-schema-enrollment-decision-unknown-decision": fixture(
            "An enrollment.decision whose decision is outside {approve, reject}. The "
            "vocabulary is closed: a pending enrollment is approved or rejected, never "
            "deferred by a third verb (PROTOCOL.md 17.2.1).",
            broker_envelope("enrollment.decision",
                            {"enrollment_id": ENROLL_A, "decision": "maybe"}, 18,
                            event_tag="EVDECX"),
            expected="reject", reject_reason="enrollment_decision_invalid",
            grammar_reject=True, judge=False),
        "event-schema-principal-grants-agent-delegation": fixture(
            "A principal.grants granting delegation over agent. An agent is always a "
            "first-class enrolled principal and never a delegate, so the grantable set is "
            "{human, service, device} - the same closed set on_behalf_of.kind draws from "
            "(PROTOCOL.md 4.3, 17.2.3).",
            authority_envelope("principal.grants",
                               {"actor_id": ACTOR_ID, "delegation": ["agent"]}, 19,
                               event_tag="EVGRNX"),
            expected="reject", reject_reason="delegation_kind_invalid", grammar_reject=True,
            judge=False),
        "event-schema-principal-grants-duplicate-kind": fixture(
            "A principal.grants whose delegation repeats a kind. The grant is a SET, so a "
            "repeat has no meaning and no canonical form - the same reason the closed JSON "
            "domain forbids a repeated member name. An EMPTY array is meaningful and "
            "accepted: it removes every grant (PROTOCOL.md 17.2.3).",
            authority_envelope("principal.grants",
                               {"actor_id": ACTOR_ID,
                                "delegation": ["service", "device", "service"]}, 20,
                               event_tag="EVGRND"),
            expected="reject", reject_reason="delegation_kind_invalid", grammar_reject=True,
            judge=False),
        "event-schema-sig-key-id-not-derived": fixture(
            "A signed control event whose sig.key_id is the retired per-principal label "
            "'<actor_id>#k<epoch>' instead of the content-derived key_id of the signing "
            "KeyRecord. key_id has exactly one definition - "
            "base64url(SHA-256(JCS({alg, public_key}))) unpadded - so a container that names a "
            "key any other way names no key at all (PROTOCOL.md 4.3, 17.2.1, 17.2.4).",
            _mislabel(authority_envelope("principal.grants",
                                         {"actor_id": ACTOR_ID, "delegation": ["service"]}, 21,
                                         event_tag="EVGRNK")),
            expected="reject", reject_reason="sig_key_id_malformed", grammar_reject=True,
            judge=False),
        "event-schema-protocol-revision-supported-algs-valid": fixture(
            "A protocol.revision advertising the domain's supported_algs. This is the "
            "negotiation input enrollment refuses a principal key against (alg_unsupported): "
            "ed25519 is always present - it is mandatory-to-implement and required for broker "
            "and authority keys - and es256 is the optional principal algorithm "
            "(PROTOCOL.md 17.2.4, 19).",
            authority_envelope("protocol.revision",
                               {"supported_majors": [1], "supported_minors": [0],
                                "supported_algs": ["ed25519", "es256"]}, 22,
                               event_tag="EVPRTC"),
            judge=False),
    }


def _mislabel(event: dict) -> dict:
    """The retired per-principal label, for the fixture that proves it is refused."""
    return {**event, "sig": dict(event["sig"], key_id=AUTHORITY_ACTOR_ID + "#k1")}


# --- Commands -----------------------------------------------------------------

def cmd_generate() -> int:
    everything = {**gen_transcripts(),
                  **{fid: {"id": fid, **body} for fid, body in gen_authority_events().items()}}
    for fid, body in everything.items():
        (FIXDIR / f"{fid}.json").write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {fid}.json")
    return 0


def transcript_files() -> list[Path]:
    files = []
    for path in sorted(FIXDIR.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("shape") == "enrollment-transcript":
            files.append(path)
    return files


def signed_members(body: dict) -> list[str]:
    return [field for field in ("sig", "broker_sig") if field in body]


def walk_signatures(body, path: str = ""):
    """Every signed object inside a message, outermost first: a message may nest
    an authority-signed attestation, status or token inside a broker-signed
    challenge, and each one is verified in its own right."""
    if isinstance(body, dict):
        if signed_members(body):
            yield path or "<message>", body
        for name in sorted(body):
            yield from walk_signatures(body[name], f"{path}.{name}" if path else name)


def cmd_verify(stdout) -> list[str]:
    """Verify every signature of every transcript with the `cryptography`
    library. Returns the problems found (the caller prints and counts them)."""
    errors: list[str] = []
    files = transcript_files()
    if not files:
        return ["no enrollment-transcript fixtures found"]
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        keys = data.get("keys", {})
        by_key_id = {record["key_id"]: (role, record) for role, record in keys.items()}
        checked = 0
        for entry in data.get("messages", []):
            for where, body in walk_signatures(entry.get("body", {})):
                for field in signed_members(body):
                    container = body[field]
                    covered = {name: value for name, value in body.items() if name != field}
                    resolved = by_key_id.get(container.get("key_id"))
                    if resolved is None:
                        errors.append(f"{path.name}: {entry['name']}.{where}.{field} names an "
                                      f"unknown key_id {container.get('key_id')!r}")
                        continue
                    _role, record = resolved
                    if not SV.verify_alg(record["alg"], record["public_key"],
                                         container.get("value", ""), jcs(covered)):
                        errors.append(f"{path.name}: {entry['name']}.{where}.{field} does not "
                                      f"verify against the {_role} key over the JCS message "
                                      "minus its signature member")
                    checked += 1
        print(f"==> {path.name}: {checked} signature(s) verified", file=stdout)
    return errors


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "generate":
        return cmd_generate()
    problems = cmd_verify(sys.stdout)
    for problem in problems:
        print("TRANSCRIPT ERROR: " + problem, file=sys.stderr)
    if problems:
        print(f"\n{len(problems)} transcript problem(s).", file=sys.stderr)
        return 1
    print("\nAll enrollment transcripts verified.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

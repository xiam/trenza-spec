#!/usr/bin/env python3
"""Reproducible sign/verify conformance vectors for the producer-signed core
(PROTOCOL.md §4.7) and for the closed `ed25519` / `es256` validation profiles
(PROTOCOL.md §17.2.4).

These are executable conformance vectors, not placeholders. Fixed test keypairs
(derived from committed seeds, so the vectors are byte-for-byte reproducible)
sign and verify real events:

  generate  regenerate the conformance/fixtures/sig-*.json vectors from the
            seeds, and — through tools/enrollment_vectors.py — the signed
            enrollment transcripts
  verify    verify every sig-* vector and every enrollment transcript: the
            producer signature must verify in the queued and broker-annotated
            forms with the SAME signature, a covered-field mutation must fail,
            the broker-appended `core_digest` must equal SHA-256 over the JCS
            producer-signed core, `broker_sig` must verify over {event_id,
            core_digest, origin_domain, origin_seq, broker_time}, and every
            profile vector must be refused with exactly the `reject_reason` it
            declares

Canonicalization is RFC 8785 (JCS) for the JSON value subset the envelope uses
(objects, arrays, ASCII strings, and integers — no floats, no non-ASCII), which
`json.dumps(sort_keys=True, separators=(",",":"), ensure_ascii=False)` produces
exactly. The producer-signed core is the envelope with `sig`, `broker_sig`,
`core_digest`, and the broker/receiver annotation fields removed (PROTOCOL.md
§4.7). `core_digest` lets a federation peer verify the core without the
producer's key: the broker signs the digest, not the annotations alone.

**Two independent implementations.** The cryptography here is the
`cryptography` library (Ed25519 per RFC 8032; ECDSA over P-256 through the DER
form the library takes, after this module's own IEEE P1363 range checks). The
closed profile — encoding, key shape, point validity, scalar ranges, the
content-derived `key_id` — and a second, pure-stdlib verification of both
algorithms live in `tools/key_profiles.py`, which `tools/validate_fixtures.py`
uses. Every vector is therefore checked twice, by two different code paths.

ES256 signatures are produced with **deterministic** ECDSA (RFC 6979) and
normalized to low S: the library signs with a random `k`, which would rewrite
every committed signature on each regeneration.

Usage:
    tools/signature_vectors.py verify        # CI / make check-signatures
    tools/signature_vectors.py generate      # rewrite the vectors (dev only)
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric import utils as asym_utils
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

sys.path.insert(0, str(Path(__file__).resolve().parent))

import key_profiles as KP  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXDIR = REPO_ROOT / "conformance" / "fixtures"

# Fields excluded from the producer-signed core (PROTOCOL.md §4.7): the signature
# itself, every broker/receiver annotation, and the broker-appended core digest.
EXCLUDE = {"sig", "broker_sig", "origin_broker_id", "origin_domain", "origin_seq",
           "broker_time", "recv_seq", "fed_path", "core_digest"}
# What `broker_sig` covers (§4.7): the event's identity, the digest of its
# producer-signed core, and the origin facts the broker is authoritative for.
BROKER_SIG_FIELDS = ("event_id", "core_digest", "origin_domain", "origin_seq", "broker_time")

# Committed test seeds — the vectors are reproducible from these.
PRODUCER_SEED = bytes.fromhex("00" * 31 + "01")
BROKER_SEED = bytes.fromhex("00" * 31 + "02")
# The es256 producer key (§17.2.4): a committed 32-byte seed read big-endian as
# the private scalar `d`. The leading 0x0f keeps `d` far below the group order
# `n`, so the seed is a valid scalar by construction and needs no reduction.
ES256_PRODUCER_SEED = bytes.fromhex("0f" + "00" * 30 + "01")
# A second es256 key: the "right shape, wrong key" vector, and the optional
# principal key an enrollment transcript negotiates (tools/enrollment_vectors.py).
ES256_ALTERNATE_SEED = bytes.fromhex("0f" + "00" * 30 + "02")

ACTOR = "01JADZAGENTAKM4P6R8S0V2W4X"
STREAM = "01JADZSTRMAKM4P6R8S0V2W4XQ"
HOST = "01JADZH0STAKM4P6R8S0V2W4XR"
BROKER = "01JADZBRKRAKM4P6R8S0V2W4XT"
REV = "01JADZREVMD4P6R8S0V2W4XYZ2"


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def b64u_dec(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def canonical(obj) -> bytes:
    """RFC 8785 JCS for the envelope value subset (no floats / non-ASCII)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def producer_core(event: dict) -> dict:
    return {k: v for k, v in event.items() if k not in EXCLUDE}


def core_digest(event: dict) -> str:
    """`core_digest = "sha256:" + hex(SHA-256(JCS(core)))` (PROTOCOL.md §4.3, §4.7)."""
    return "sha256:" + hashlib.sha256(canonical(producer_core(event))).hexdigest()


def broker_message(event: dict) -> bytes:
    """The JCS bytes `broker_sig` signs: {event_id, core_digest, origin_domain,
    origin_seq, broker_time} taken from the annotated event."""
    return canonical({k: event[k] for k in BROKER_SIG_FIELDS})


def sign(seed: bytes, msg: bytes) -> str:
    return b64u(Ed25519PrivateKey.from_private_bytes(seed).sign(msg))


def pub_b64(seed: bytes) -> str:
    return b64u(Ed25519PrivateKey.from_private_bytes(seed).public_key().public_bytes_raw())


def verify(pub_b64u: str, sig_b64u: str, msg: bytes) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(b64u_dec(pub_b64u)).verify(b64u_dec(sig_b64u), msg)
        return True
    except (InvalidSignature, ValueError):
        return False


# --- es256: deterministic signing, library verification (§17.2.4) -------------

def es256_scalar(seed: bytes) -> int:
    """The private scalar of a committed es256 seed, read big-endian."""
    d = int.from_bytes(seed, "big")
    if not 1 <= d < KP.P256_N:
        raise ValueError("the es256 seed is not a valid P-256 private scalar")
    return d


def es256_pub(seed: bytes) -> str:
    """The 33-byte compressed SEC 1 public key, base64url without padding."""
    return b64u(KP.p256_public_key(es256_scalar(seed)))


def es256_sign(seed: bytes, msg: bytes) -> str:
    """A deterministic (RFC 6979) low-S ECDSA signature in the fixed-width IEEE
    P1363 `r || s` form the protocol carries — 64 bytes, never DER."""
    r, s = KP.p256_sign_rfc6979(es256_scalar(seed), msg)
    return b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))


def es256_verify(pub_b64u: str, sig_b64u: str, msg: bytes) -> bool:
    """Verify an `r || s` value with the `cryptography` library: the range checks
    of the closed profile run FIRST (a library takes DER and would silently
    accept a high-S twin), then the pair is re-encoded as DER for the call."""
    raw_key, raw_sig = KP.b64u_decode(pub_b64u), KP.b64u_decode(sig_b64u)
    if raw_key is None or raw_sig is None or len(raw_sig) != 64:
        return False
    r = int.from_bytes(raw_sig[:32], "big")
    s = int.from_bytes(raw_sig[32:], "big")
    if not (1 <= r < KP.P256_N and 1 <= s <= KP.P256_HALF_N):
        return False
    try:
        pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw_key)
        pub.verify(asym_utils.encode_dss_signature(r, s), msg, ec.ECDSA(hashes.SHA256()))
        return True
    except (InvalidSignature, ValueError):
        return False


def verify_alg(alg: str, pub_b64u: str, sig_b64u: str, msg: bytes) -> bool:
    """Verify with the library implementation for the named algorithm."""
    if alg == KP.ED25519:
        return verify(pub_b64u, sig_b64u, msg)
    if alg == KP.ES256:
        return es256_verify(pub_b64u, sig_b64u, msg)
    return False


def base_event() -> dict:
    return {
        "event_id": "01JADZ8Q2K7B9V6X0M3F5R8TS1",
        "schema": "trenza.event", "schema_major": 1, "schema_minor": 0,
        "type": "message",
        "actor": {"kind": "agent", "id": ACTOR},
        "stream_id": STREAM, "stream_epoch": 1, "producer_seq": 5,
        "producer_time": "2026-09-04T18:23:00.000Z",
        "context": {"host_id": HOST, "harness": "claude", "runtime_revision": REV},
        "routing": {"scope": "host"},
        # `subject` names what the event is about (§4.3) and is inside the
        # producer-signed core (§4.7): the tamper vector below flips it.
        "subject": "urn:trenza:host:db-01",
        "content_type": "text/plain", "payload": "hi",
    }


def broker_annotations() -> dict:
    return {"origin_broker_id": BROKER, "origin_domain": "LEAF-A", "origin_seq": 8801,
            "broker_time": "2026-09-04T18:23:00.180Z", "recv_seq": 4096,
            "fed_path": ["LEAF-A", "AGG"]}


def key_id(seed: bytes) -> str:
    """The content-derived `key_id` of a committed ed25519 test key: what a
    `sig` / `broker_sig` container names (PROTOCOL.md §4.3, §17.2.4)."""
    return KP.key_id_of(KP.ED25519, pub_b64(seed))


def gen_vectors() -> dict[str, dict]:
    ppub, bpub = pub_b64(PRODUCER_SEED), pub_b64(BROKER_SEED)
    pkid, bkid = key_id(PRODUCER_SEED), key_id(BROKER_SEED)
    core = base_event()
    psig = sign(PRODUCER_SEED, canonical(producer_core(core)))

    queued = dict(core)
    queued["sig"] = {"alg": "ed25519", "key_id": pkid, "value": psig}

    # Federated form: same producer sig + broker annotations + core_digest + broker_sig.
    fed = dict(core)
    fed.update(broker_annotations())
    fed["core_digest"] = core_digest(fed)
    fed["sig"] = {"alg": "ed25519", "key_id": pkid, "value": psig}
    fed["broker_sig"] = {"alg": "ed25519", "key_id": bkid,
                         "value": sign(BROKER_SEED, broker_message(fed))}

    # Tampered: a covered field changed after signing.
    tampered = dict(queued)
    tampered["payload"] = "TAMPERED"
    # Tampered subject: `subject` is part of the producer-signed core (§4.7),
    # so re-pointing an event at another entity must invalidate the signature.
    tampered_subject = dict(queued)
    tampered_subject["subject"] = "urn:trenza:host:db-02"

    pk = {"alg": "ed25519", "key_id": pkid, "value": ppub}
    bk = {"alg": "ed25519", "key_id": bkid, "value": bpub}
    return {
        "sig-producer-core-verifies-queued": {
            "category": "signature", "expected": "accept", "form": "queued_client",
            "description": "A real Ed25519 producer signature over the producer-signed "
            "core verifies in the queued_client form, before any broker annotation "
            "(PROTOCOL.md 4.7). Reproducible from tools/signature_vectors.py.",
            "public_key": pk, "signed_core_excludes": sorted(EXCLUDE), "input": queued,
        },
        "sig-producer-core-verifies-after-federation": {
            "category": "signature", "expected": "accept", "form": "federated",
            "description": "The SAME producer signature verifies after the broker and an "
            "aggregator append origin_broker_id, origin_seq, broker_time, recv_seq, "
            "core_digest and broker_sig, because those are excluded from the "
            "producer-signed core (PROTOCOL.md 4.7). core_digest is SHA-256 over the JCS "
            "producer-signed core, and broker_sig verifies over {event_id, core_digest, "
            "origin_domain, origin_seq, broker_time} — a peer verifies the core "
            "without the producer's key.",
            "public_key": pk, "broker_public_key": bk,
            "appended_unsigned_fields": sorted(broker_annotations().keys() | {"broker_sig", "core_digest"}),
            "broker_sig_covers": list(BROKER_SIG_FIELDS),
            "signed_core_excludes": sorted(EXCLUDE), "input": fed,
        },
        "sig-tampered-core-rejected": {
            "category": "signature", "expected": "reject",
            "reject_reason": "producer_signature_invalid", "tampered_field": "payload",
            "description": "Changing a producer-core field (payload) after signing makes "
            "the real Ed25519 producer signature fail to verify (PROTOCOL.md 4.7).",
            "public_key": pk, "signed_core_excludes": sorted(EXCLUDE), "input": tampered,
        },
        "sig-tampered-subject-rejected": {
            "category": "signature", "expected": "reject",
            "reject_reason": "producer_signature_invalid", "tampered_field": "subject",
            "description": "Changing `subject` after signing makes the real Ed25519 "
            "producer signature fail to verify: subject is inside the producer-signed "
            "core (PROTOCOL.md 4.3, 4.7), so an event cannot be re-pointed at another "
            "entity without re-signing.",
            "public_key": pk, "signed_core_excludes": sorted(EXCLUDE), "input": tampered_subject,
        },
    }


# --- The §17.2.4 profile vectors ---------------------------------------------
# One vector per reject code of the closed validation profiles, each carrying
# EXACTLY ONE defect: `tools/key_profiles.py` must return that code and nothing
# else, so a vector proves the rule it names instead of a nearby one.

def _profile_vector(fid: str, description: str, key_record: dict, *,
                    expected: str = "reject", reject_reason: str | None = None,
                    signature: str | None = None, supported_algs=None,
                    container_key_id: str | None = None, extra: dict | None = None) -> dict:
    """One profile vector. When it carries a `signature`, the §4.7 base event is
    built around it and the `sig` container NAMES the vector's own KeyRecord by
    its content-derived `key_id` (§4.3, §17.2.4) — so the container always points
    at the key the verification is made against."""
    body = {"category": "signature", "expected": expected, "profile": key_record["alg"],
            "description": description, "key_record": key_record,
            "supported_algs": list(supported_algs or KP.ALGS)}
    if reject_reason is not None:
        body["reject_reason"] = reject_reason
    if signature is not None:
        event = base_event()
        event["sig"] = {"alg": key_record["alg"],
                        "key_id": container_key_id or key_record["key_id"],
                        "value": signature}
        body["signed_core_excludes"] = sorted(EXCLUDE)
        body["input"] = event
    if extra:
        body.update(extra)
    return body


def _off_curve_x() -> int:
    """The smallest `x` in range for which `x³ − 3x + b` is a quadratic
    non-residue mod p — i.e. no P-256 point has that `x`. Searched rather than
    written down so the vector stays derivable from the curve parameters."""
    for x in range(1, 1000):
        alpha = (x * x * x + KP.P256_A * x + KP.P256_B) % KP.P256_P
        if pow(alpha, (KP.P256_P - 1) // 2, KP.P256_P) != 1:
            return x
    raise AssertionError("no off-curve x found in the search range")


def gen_profile_vectors() -> dict[str, dict]:
    ed_pub = pub_b64(PRODUCER_SEED)
    ed_record = KP.key_record(KP.ED25519, b64u_dec(ed_pub))
    es_pub = es256_pub(ES256_PRODUCER_SEED)
    es_record = KP.key_record(KP.ES256, b64u_dec(es_pub))
    core = canonical(producer_core(base_event()))

    ed_value = sign(PRODUCER_SEED, core)
    es_value = es256_sign(ES256_PRODUCER_SEED, core)
    es_raw = b64u_dec(es_value)
    r_int = int.from_bytes(es_raw[:32], "big")
    s_int = int.from_bytes(es_raw[32:], "big")

    # An uncompressed SEC 1 point (the 65-byte `0x04 || x || y` form) and two
    # invalid compressed ones, all with a correctly derived key_id so the ONLY
    # defect each vector carries is the key encoding it is named for.
    point = KP.p256_mul(es256_scalar(ES256_PRODUCER_SEED), KP.P256_G)
    uncompressed = b"\x04" + point[0].to_bytes(32, "big") + point[1].to_bytes(32, "big")
    off_curve = b"\x02" + _off_curve_x().to_bytes(32, "big")
    x_ge_p = b"\x02" + KP.P256_P.to_bytes(32, "big")
    # y = p is the non-reduced encoding of y = 0; the identity (0, 1) is the
    # order-1 member of the 8-torsion subgroup Ed25519 keys must not be in.
    ed_noncanonical = KP.ED_P.to_bytes(32, "little")
    ed_identity = (1).to_bytes(32, "little")

    return {
        "sig-es256-producer-core-verifies": _profile_vector(
            "sig-es256-producer-core-verifies",
            "A real deterministic (RFC 6979) es256 signature over the JCS producer-signed "
            "core verifies: a 33-byte compressed P-256 key, a 64-byte IEEE P1363 r || s "
            "value with low S, SHA-256 over the JCS bytes (PROTOCOL.md 17.2.4). es256 is "
            "optional and only ever a principal key.",
            es_record, expected="accept",
            signature=es_value),
        "sig-es256-high-s-rejected": _profile_vector(
            "sig-es256-high-s-rejected",
            "The high-S twin of the accepted signature (s replaced by n - s) is a DISTINCT "
            "value over the same message: low S is mandatory, so it is rejected rather than "
            "treated as the same signature (PROTOCOL.md 17.2.4).",
            es_record, reject_reason="signature_high_s",
            signature=b64u(es_raw[:32] + (KP.P256_N - s_int).to_bytes(32, "big"))),
        "sig-es256-der-rejected": _profile_vector(
            "sig-es256-der-rejected",
            "The same (r, s) pair wrapped in the ASN.1 DER SEQUENCE an ECDSA library hands "
            "back is rejected: v1 carries the fixed-width IEEE P1363 form and nothing else, "
            "so a DER-shaped value is not a signature at all (PROTOCOL.md 17.2.4).",
            es_record, reject_reason="signature_encoding_invalid",
            signature=b64u(asym_utils.encode_dss_signature(r_int, s_int))),
        "sig-es256-r-zero-rejected": _profile_vector(
            "sig-es256-r-zero-rejected",
            "r = 0 is outside 1 <= r < n and is rejected on the scalar range, before any "
            "curve arithmetic (PROTOCOL.md 17.2.4).",
            es_record, reject_reason="signature_scalar_out_of_range",
            signature=b64u(bytes(32) + es_raw[32:])),
        "sig-es256-s-zero-rejected": _profile_vector(
            "sig-es256-s-zero-rejected",
            "s = 0 is outside 1 <= s <= (n - 1) / 2 and is rejected on the scalar range "
            "(PROTOCOL.md 17.2.4).",
            es_record, reject_reason="signature_scalar_out_of_range",
            signature=b64u(es_raw[:32] + bytes(32))),
        "sig-es256-uncompressed-key-rejected": _profile_vector(
            "sig-es256-uncompressed-key-rejected",
            "The 65-byte uncompressed SEC 1 encoding (0x04 || x || y) of the SAME valid "
            "point is rejected: an es256 public_key is exactly 33 compressed bytes, so one "
            "key has exactly one encoding and therefore exactly one key_id "
            "(PROTOCOL.md 17.2.4).",
            KP.key_record(KP.ES256, uncompressed), reject_reason="key_encoding_invalid",
            signature=es_value),
        "sig-es256-off-curve-key-rejected": _profile_vector(
            "sig-es256-off-curve-key-rejected",
            "A 33-byte compressed key whose x has no y on P-256 (x^3 - 3x + b is a quadratic "
            "non-residue) is rejected: the encoding names no point, so nothing can be "
            "verified against it (PROTOCOL.md 17.2.4).",
            KP.key_record(KP.ES256, off_curve), reject_reason="key_not_on_curve",
            signature=es_value),
        "sig-es256-x-ge-p-rejected": _profile_vector(
            "sig-es256-x-ge-p-rejected",
            "x = p is not a field element (x >= p), so the encoding is refused before the "
            "curve equation is evaluated (PROTOCOL.md 17.2.4).",
            KP.key_record(KP.ES256, x_ge_p), reject_reason="key_x_out_of_range",
            signature=es_value),
        "sig-padded-base64url-rejected": _profile_vector(
            "sig-padded-base64url-rejected",
            "The accepted ed25519 signature value with its base64url padding restored is "
            "rejected: every binary field is base64url WITHOUT padding, in its canonical "
            "spelling, so one byte string has exactly one spelling (PROTOCOL.md 17.2.4).",
            ed_record, reject_reason="encoding_not_canonical",
            signature=ed_value + "=="),
        "sig-ed25519-noncanonical-key-rejected": _profile_vector(
            "sig-ed25519-noncanonical-key-rejected",
            "An ed25519 public key encoding y = p is not reduced (y < p is required): it is "
            "a second spelling of y = 0, so accepting it would give one point two key_ids "
            "(PROTOCOL.md 17.2.4).",
            KP.key_record(KP.ED25519, ed_noncanonical), reject_reason="key_not_canonical",
            signature=ed_value),
        "sig-ed25519-small-order-key-rejected": _profile_vector(
            "sig-ed25519-small-order-key-rejected",
            "The identity point (0, 1) is the order-1 member of the 8-torsion subgroup: a "
            "small-order public key proves possession of nothing, so the profile rejects it "
            "before verification (PROTOCOL.md 17.2.4).",
            KP.key_record(KP.ED25519, ed_identity), reject_reason="key_small_order",
            signature=ed_value),
        "sig-ed25519-s-ge-l-rejected": _profile_vector(
            "sig-ed25519-s-ge-l-rejected",
            "The accepted ed25519 signature with L added to its scalar s verifies under a "
            "naive implementation but is rejected here: RFC 8032 requires s < L, so the "
            "malleable twin of a valid signature is not a valid signature "
            "(PROTOCOL.md 17.2.4).",
            ed_record, reject_reason="signature_scalar_out_of_range",
            signature=b64u(b64u_dec(ed_value)[:32]
                           + (int.from_bytes(b64u_dec(ed_value)[32:], "little")
                              + KP.ED_L).to_bytes(32, "little"))),
        "sig-key-id-mismatch-rejected": _profile_vector(
            "sig-key-id-mismatch-rejected",
            "A KeyRecord whose key_id is the derived id of ANOTHER key is malformed: key_id "
            "is content-derived from {alg, public_key} and is therefore never chosen by its "
            "bearer (PROTOCOL.md 17.2.4).",
            {"alg": KP.ED25519, "key_id": KP.key_id_of(KP.ED25519, pub_b64(BROKER_SEED)),
             "public_key": ed_pub},
            reject_reason="key_id_mismatch",
            signature=ed_value),
        "sig-es256-wrong-key-rejected": _profile_vector(
            "sig-es256-wrong-key-rejected",
            "A well-formed es256 signature checked against a DIFFERENT well-formed es256 "
            "key: every profile rule passes and the verification is what fails. This is the "
            "one vector whose reject needs the curve arithmetic rather than the encoding "
            "rules (PROTOCOL.md 17.2.4).",
            KP.key_record(KP.ES256, b64u_dec(es256_pub(ES256_ALTERNATE_SEED))),
            reject_reason="signature_invalid",
            signature=es_value),
        "sig-container-key-id-mislabeled-rejected": _profile_vector(
            "sig-container-key-id-mislabeled-rejected",
            "A container whose signature verifies perfectly but whose key_id names ANOTHER "
            "key. The label is checked before the cryptography: a container names the key it "
            "was made with, and that name has exactly one definition, so a verifier that "
            "resolves the key by key_id and one handed it out of band reach the same verdict "
            "(PROTOCOL.md 4.3, 17.2.4).",
            ed_record, reject_reason="key_id_mismatch",
            container_key_id=KP.key_id_of(KP.ED25519, pub_b64(BROKER_SEED)),
            signature=ed_value),
        "sig-alg-unsupported-rejected": _profile_vector(
            "sig-alg-unsupported-rejected",
            "A KeyRecord naming an algorithm outside the domain's supported_algs is refused "
            "with alg_unsupported: the algorithm set is closed and negotiated, never "
            "inferred from the key (PROTOCOL.md 17.2.4, 19).",
            {"alg": "rsa2048", "key_id": KP.key_id_of("rsa2048", ed_pub), "public_key": ed_pub},
            reject_reason="alg_unsupported"),
        "sig-keyrecord-roundtrip": _profile_vector(
            "sig-keyrecord-roundtrip",
            "A KeyRecord serialized, parsed and re-derived: JCS({alg, public_key}) hashed "
            "with SHA-256 and encoded as unpadded base64url reproduces the record's key_id "
            "exactly, so two records naming the same key always share a key_id "
            "(PROTOCOL.md 17.2.4).",
            ed_record, expected="accept",
            extra={"key_id_derivation": {
                "jcs": KP.key_record_jcs(KP.ED25519, ed_pub).decode("ascii"),
                "sha256": hashlib.sha256(KP.key_record_jcs(KP.ED25519, ed_pub)).hexdigest(),
                "key_id": ed_record["key_id"]}}),
    }


def gen_federation_vector() -> dict[str, dict]:
    """The federation-side reject: `broker_sig` verifies, the core does not."""
    bpub = pub_b64(BROKER_SEED)
    clean = base_event()
    clean.update(broker_annotations())
    clean["core_digest"] = core_digest(clean)
    clean["broker_sig"] = {"alg": "ed25519", "key_id": key_id(BROKER_SEED),
                           "value": sign(BROKER_SEED, broker_message(clean))}
    # The producer never signed this event (`require_signatures` is off at the
    # origin); after acceptance a relay flips a core field.
    tampered = dict(clean)
    tampered["payload"] = "TAMPERED"
    return {
        "sig-broker-sig-over-core-digest-tampered-core-rejected": {
            "category": "signature", "expected": "reject",
            "reject_reason": "core_digest_mismatch", "form": "federated",
            "tampered_field": "payload",
            "description": "A federated event with NO producer signature whose core was "
            "tampered with after acceptance. broker_sig still verifies — its message "
            "{event_id, core_digest, origin_domain, origin_seq, broker_time} did not change "
            "— but the core_digest recomputed from the received core no longer equals the "
            "digest the origin broker attested, so the peer rejects it. This is what makes "
            "federation tamper-evident when producer signatures are optional "
            "(PROTOCOL.md 4.7, 14.6, 17.2.3).",
            "broker_public_key": {"alg": "ed25519", "key_id": key_id(BROKER_SEED), "value": bpub},
            "broker_sig_covers": list(BROKER_SIG_FIELDS),
            "signed_core_excludes": sorted(EXCLUDE), "input": tampered,
        },
    }


# --- The standalone category (PROTOCOL.md §4.8; event-schemas.md "Type names
# and the event-format layer" and "Standalone family") ---------
# Every `conformance/fixtures/standalone-*.json` fixture is generated here from
# the committed seeds, so its signatures are reproducible. The fixture
# validator (tools/validate_fixtures.py) recomputes every declared outcome with
# the stdlib verifier of tools/key_profiles.py; `verify` below re-checks every
# signature result with the `cryptography` library and refuses a committed
# fixture that differs from the generator.

STANDALONE_PREFIX = "standalone-"
# PROTOCOL.md Appendix B.1: the minimal signed event, and Appendix B.3: the workflow step.
SA_EVENT = "01JB0Q6V7M3K8T2R5X9C4N1PZD"
SA_WORKFLOW_EVENT = "01JB0R2C8N5V7W1X3Y6Z9A4B5D"
SA_WORKFLOW_STREAM = "01JB0R0J4K6M8N0P2Q4R6S8T9V"
SA_WORKFLOW_RUN = "01JB0R0F1G3H5J7K9M1N3P5Q7R"
SA_STREAM = "01JB1A0S7R3E4A5M6N7P8Q9R0S"
SA_OTHER_ACTOR = "01JB1A0ACT0R2B4C6D8E0F2G4H"
SA_CARRIER = {
    "event_id": "01JB0S5D7F9G1H3J5K7M9N1P3Q", "schema": "trenza.event",
    "schema_major": 1, "schema_minor": 2, "type": "standalone.event",
    "actor": {"kind": "service", "id": "01JB0S0A2B4C6D8E0F2G4H6J8K"},
    "stream_id": "01JB0S0M3N5P7Q9R1S3T5V7W9X", "stream_epoch": 1, "producer_seq": 12,
    "producer_time": "2026-12-02T21:20:00.000Z",
    "routing": {"scope": "group", "target": {"kind": "group", "id": "ops"}},
    "content_type": "application/json",
    "context": {"host_id": "01JB0S0B1C3D5E7F9G1H3J5K7M", "service": "backup-relay"},
}


def key_form(seed: bytes, alg: str = "ed25519") -> str:
    """The key-form `actor.id` of a committed test key (PROTOCOL.md §4.8,
    TRZ-ENV-041): `key:<alg>:<public_key>`."""
    return f"key:{alg}:{pub_b64(seed) if alg == 'ed25519' else es256_pub(seed)}"


def sa_sign(event: dict, seed: bytes, alg: str = "ed25519",
            key_id_seed: bytes | None = None) -> dict:
    """Sign a standalone event: the signed core is the event without `sig`
    (TRZ-ENV-038). `key_id_seed` builds the mismatch vectors: the key_id of
    another seed's ed25519 key."""
    core = canonical({k: v for k, v in event.items() if k != "sig"})
    value = sign(seed, core) if alg == "ed25519" else es256_sign(seed, core)
    kid_seed = key_id_seed or seed
    kid_alg = alg if key_id_seed is None else "ed25519"
    kid = KP.key_id_of(kid_alg, pub_b64(kid_seed) if kid_alg == "ed25519" else es256_pub(kid_seed))
    return {**event, "sig": {"alg": alg, "key_id": kid, "value": value}}


def sa_example_1(signed: bool = True) -> dict:
    event = {
        "schema": "trenza.event", "schema_major": 1, "event_id": SA_EVENT, "type": "message",
        "actor": {"id": key_form(PRODUCER_SEED)},
        "content_type": "text/plain", "payload": "Nightly backup finished.",
    }
    return sa_sign(event, PRODUCER_SEED) if signed else event


def sa_example_3(signed: bool = True, **over) -> dict:
    event = {
        "schema": "trenza.event", "schema_major": 1, "event_id": SA_WORKFLOW_EVENT,
        "type": "com.example.wf:step.accepted", "actor": {"id": key_form(PRODUCER_SEED)},
        "stream_id": SA_WORKFLOW_STREAM, "producer_seq": 7,
        "producer_time": "2026-12-02T21:14:03.250Z", "correlation_id": SA_WORKFLOW_RUN,
        "payload": {"workflow": "release", "step": "build", "outcome": "succeeded", "attempt": 1},
    }
    event.update(over)
    return sa_sign(event, PRODUCER_SEED) if signed else event


def sa_es256() -> dict:
    event = {
        "schema": "trenza.event", "schema_major": 1, "event_id": "01JB1A0E5256K3Y4F0RM5V7W9X",
        "type": "status", "actor": {"id": key_form(ES256_PRODUCER_SEED, "es256")},
        "payload": {"text": "door sensor online"},
    }
    return sa_sign(event, ES256_PRODUCER_SEED, "es256")


def sa_ulid_actor() -> dict:
    event = {
        "schema": "trenza.event", "schema_major": 1, "event_id": "01JB1A0V1D7A2C4E6G8J0M2P4R",
        "type": "summary", "actor": {"id": ACTOR},
        "payload": {"text": "three runs succeeded"},
    }
    return sa_sign(event, PRODUCER_SEED)


def sa_fixture_input(name: str) -> dict:
    """The input of a committed fixture of another category, read from the
    repository (never from a redirected FIXDIR)."""
    path = REPO_ROOT / "conformance" / "fixtures" / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8"))["input"]


def sa_federated_message() -> dict:
    """A full event taken from a broker's log: the §4.7 vector in the federated
    form, with its broker annotations."""
    return sa_fixture_input("sig-producer-core-verifies-after-federation")


def sa_minimal(**over) -> dict:
    """The smallest valid event: the five members."""
    event = {"schema": "trenza.event", "schema_major": 1, "event_id": "01JB1A0M1N1MA1E5E7NT5F1VE5",
             "type": "com.example:door_opened", "actor": {"id": SA_OTHER_ACTOR}}
    event.update(over)
    return event


# What each standalone vector is written to show, stated by hand: a
# standalone-event vector as (expected, signature result, carriage outcome), a
# stream vector as its expected outcome, and a carriage vector as its inner
# signature result. The generator refuses to write a vector whose recomputation
# differs, so a checker defect cannot become a committed expectation silently.
_MALFORMED = ("reject", None, "inner_event_malformed")
SA_WANT = {
    "standalone-minimal-five-members-valid": ("accept", "unsigned", "accept"),
    "standalone-example-1-key-form-signed-valid": ("accept", "valid", "accept"),
    "standalone-example-3-unknown-application-type-valid": ("accept", "valid", "accept"),
    "standalone-es256-key-form-signed-valid": ("accept", "valid", "accept"),
    "standalone-key-form-alg-mismatch-rejected": _MALFORMED,
    "standalone-key-form-key-id-mismatch-rejected": _MALFORMED,
    "standalone-key-form-signature-invalid": ("accept", "invalid", "inner_sig_invalid"),
    "standalone-key-form-unsigned": ("accept", "unsigned", "accept"),
    "standalone-ulid-actor-signature-unverifiable": ("accept", "unverifiable", "accept"),
    "standalone-ulid-actor-signature-pinned-valid": ("accept", "valid", "accept"),
    "standalone-defaults-position-and-partial-context": ("accept", "unsigned", "accept"),
    "standalone-missing-actor-id-rejected": _MALFORMED,
    "standalone-stream-id-without-producer-seq-rejected": _MALFORMED,
    "standalone-stream-epoch-without-position-rejected": _MALFORMED,
    "standalone-context-without-actor-kind-rejected": _MALFORMED,
    "standalone-context-bridge-only-member-rejected": _MALFORMED,
    "standalone-payload-and-attachment-rejected": _MALFORMED,
    "standalone-context-empty-label-rejected": _MALFORMED,
    "standalone-broker-annotation-rejected": ("reject", None, "inner_event_annotated"),
    "standalone-actor-id-not-ulid-nor-key-form-rejected": _MALFORMED,
    "standalone-application-type-invalid-rejected": _MALFORMED,
    "standalone-exchange-only-type-rejected": ("reject", None, "inner_event_exchange_only"),
    "standalone-duplicate-member-rejected": _MALFORMED,
    "standalone-type-not-allowed-for-claimed-kind-rejected": _MALFORMED,
    "standalone-format-type-payload-schema-rejected": _MALFORMED,
    "standalone-format-type-empty-body-rejected": _MALFORMED,
    "standalone-format-type-payload-member-type-rejected": _MALFORMED,
    "standalone-runtime-revision-id-not-ulid-rejected": _MALFORMED,
    "standalone-correlation-id-not-string-rejected": _MALFORMED,
    "standalone-ext-not-object-rejected": _MALFORMED,
    "standalone-ext-any-key-valid": ("accept", "unsigned", "accept"),
    "standalone-versioned-application-type-valid": ("accept", "unsigned", "accept"),
    "standalone-reader-full-external-fact": ("accept", "unsigned", "inner_event_exchange_only"),
    "standalone-reader-full-ack": ("accept", "unsigned", "inner_event_exchange_only"),
    "standalone-reader-full-event-from-broker-log": ("accept", "valid", "inner_event_annotated"),
    "standalone-reader-full-message-passes-both": ("accept", "unsigned", "accept"),
    "standalone-carriage-example-2-inner-signature-verifies": "valid",
    "standalone-carriage-es256-inner-signature-verifies": "valid",
    "standalone-carriage-es256-inner-alg-unsupported": "valid",
    "standalone-carriage-inner-sig-invalid": "invalid",
    "standalone-carriage-inner-key-id-mismatch": None,
    "standalone-carriage-ulid-inner-signature-not-checked": "unverifiable",
    "standalone-carriage-application-type-inner": "valid",
    "standalone-carriage-requires-minor": "valid",
    "standalone-carriage-no-body": None,
    "standalone-carriage-inner-annotated": "unverifiable",
    "standalone-carriage-inner-ack-refused": "unsigned",
    "standalone-carriage-inner-external-fact-refused": "unsigned",
}


class GeneratorMismatch(AssertionError):
    """The validator's recomputation disagrees with what a vector is written to
    show: the vector or the validator is wrong, and nothing is written."""


def _sa_check(fid: str, label: str, written, computed) -> None:
    if written != computed:
        raise GeneratorMismatch(f"{fid}: {label} is written as {written!r}, the validator "
                                f"computes {computed!r}")


def _sa_event(fid: str, description: str, event, *, violates=None, pinned=None,
              effective: bool = False, text: str | None = None) -> tuple[str, dict]:
    """A `standalone-event` fixture. ``SA_WANT`` holds ``(expected, signature
    result, carriage outcome)`` as the vector is written to show; the `outcome` is
    the fixture validator's recomputation, and generation stops when the two
    disagree. The checker recomputes the outcome again on every run."""
    import validate_fixtures as V  # stdlib-only; imported here to avoid a cycle
    judged = V.loads_json_document(text) if text is not None else event
    outcome = V.reader_outcome(judged, pinned)
    if effective:
        outcome["effective"] = V.effective_members(judged)
    expected = "accept" if outcome["well_formed"] else "reject"
    _sa_check(fid, "(expected, signature, carriage)", SA_WANT[fid],
              (expected, outcome["signature"], outcome["carriage"]))
    _sa_check(fid, "violates", violates,
              sorted({rid for rid, _ in V.standalone_rule_problems(judged)}) or None)
    body = {"category": "standalone", "shape": "standalone-event", "expected": expected,
            "description": description}
    if text is not None:
        body["input_text"] = text
    else:
        body["input"] = event
    if pinned is not None:
        body["pinned_keys"] = pinned
    body["outcome"] = outcome
    if violates is not None:
        body["violates"] = violates
    return fid, body


def _sa_carriage(fid: str, description: str, carrier: dict, *, reason=None,
                 algs=None, form=None, carrier_key=None) -> tuple[str, dict]:
    import validate_fixtures as V
    refusal = V.carrier_refusal(carrier, tuple(algs or KP.ALGS))
    _sa_check(fid, "reject_reason", reason, refusal[0] if refusal else None)
    outcome = {"inner_signature": V.carriage_inner_signature(carrier)}
    _sa_check(fid, "inner_signature", SA_WANT[fid], outcome["inner_signature"])
    if carrier_key is not None:
        outcome["carrier_signature"] = "valid"
    body = {"category": "standalone", "shape": "standalone-carriage",
            "expected": "reject" if reason else "accept", "description": description}
    if reason:
        body["reject_reason"] = reason
    if algs is not None:
        body["broker_supported_algs"] = algs
    if form is not None:
        body["standalone_form"] = form
    if carrier_key is not None:
        body["carrier_key"] = carrier_key
    body["input"] = carrier
    body["outcome"] = outcome
    return fid, body


def sa_carrier(inner, signed: bool = False, **over) -> dict:
    carrier = {**SA_CARRIER, "payload": inner}
    carrier.update(over)
    if "payload" in over and over["payload"] is None:
        del carrier["payload"]
    if signed:
        carrier["sig"] = {"alg": "ed25519", "key_id": key_id(BROKER_SEED),
                          "value": sign(BROKER_SEED, canonical(producer_core(carrier)))}
    return carrier


def _sa_stream_event(seq: int, epoch: int | None = None, actor: str | None = None,
                     event_id: str | None = None, step: str = "build") -> dict:
    """An event of one standalone stream: workflow journal records, unsigned."""
    event = {"schema": "trenza.event", "schema_major": 1,
             "event_id": event_id or f"01JB1B0{seq:02d}{epoch or 1}STREAMEVENT00000",
             "type": "com.example.wf:step.accepted",
             "actor": {"id": actor or key_form(PRODUCER_SEED)},
             "stream_id": SA_STREAM, "producer_seq": seq,
             "payload": {"workflow": "release", "step": step}}
    if epoch is not None:
        event["stream_epoch"] = epoch
    return event


# --- Minor 3: stream authority, copies and writer verdicts
# (PROTOCOL.md §4.8; conformance.md §12) ------------
# The worked cases that need no succession rule. Each key-form actor signs with
# a committed seed; `A` is the producer key of the other vectors.
SA_ACTOR_SEEDS = {
    "A": PRODUCER_SEED,
    "B": bytes.fromhex("00" * 31 + "21"),
    "C": bytes.fromhex("00" * 31 + "22"),
    "D": bytes.fromhex("00" * 31 + "23"),
    "X": bytes.fromhex("00" * 31 + "24"),
}
# One letter per stream in an event id; the streams of the worked cases.
SA_STREAMS = {"S": "01JB2S0000000000000000000S", "T": "01JB2S0000000000000000000T",
              "V": "01JB2S0000000000000000000V"}


def sa_actor(name: str) -> str:
    return key_form(SA_ACTOR_SEEDS[name])


def sa_eid(actor: str, variant: str, stream: str, seq: int) -> str:
    """A ULID event id that names its actor, variant, stream and position."""
    return f"01JB2{actor}{variant}{stream}{seq:018d}"


def sa_ev(actor: str, seq, *, stream: str = "S", variant: str = "0", eid: str | None = None,
          sign: str = "valid", payload: dict | None = None, epoch: int | None = None) -> dict:
    """An event of a worked case: `actor` at `seq` of `stream` (no position
    when `seq` is None), signed by the actor's key (`valid`), without `sig`
    (`unsigned`), or with A's original `sig` over a changed payload
    (`invalid`, the case `forged-line-in-stream`)."""
    event = {"schema": "trenza.event", "schema_major": 1,
             "event_id": eid or sa_eid(actor, variant, stream, seq or 0),
             "type": "com.example.wf:step.accepted", "actor": {"id": sa_actor(actor)}}
    if seq is not None:
        event.update({"stream_id": SA_STREAMS[stream], "producer_seq": seq})
        if epoch is not None:
            event["stream_epoch"] = epoch
    event["payload"] = payload if payload is not None else {"step": seq, "variant": variant}
    if sign == "unsigned":
        return event
    signed = sa_sign(event, SA_ACTOR_SEEDS[actor])
    if sign == "invalid":
        signed = {**signed, "payload": {**event["payload"], "forged": True}}
    return signed


def sa_foreign_sig(event: dict, actor: str) -> dict:
    """The same canonical core with an invalid `sig`: a valid value of another
    core, in the closed profile, that does not verify over this one."""
    other = sa_sign({**event, "payload": {"forged": True}}, SA_ACTOR_SEEDS[actor])
    return {**event, "sig": other["sig"]}


def sa_run(actor: str, first: int, last: int, **kw) -> list:
    return [sa_ev(actor, seq, **kw) for seq in range(first, last + 1)]


def sa_summary(report: dict) -> str:
    """A short statement of a check report of minor 3, written by hand for each
    vector in SA_WANT3: the authority and step of each stream, the top-level
    dispositions, the number of local findings (stream and candidates) and the
    `event_id` entries as (cores, attributed actors)."""
    authorities = " ".join(f"{s['authority']}/{s['step']}" for s in report["streams"].values())
    counts: dict = {}
    for core in report["cores"].values():
        if core["disposition"] is not None:
            counts[core["disposition"]] = counts.get(core["disposition"], 0) + 1
    findings = sum(len(s["local_findings"]) + sum(len(c["local_findings"])
                                                  for c in s["candidates"])
                   for s in report["streams"].values())
    ids = [(len(e["cores"]), len(e["attributed_to"])) for e in report["id_collisions"]]
    return " ".join([authorities or "-"] + [f"{d}={n}" for d, n in sorted(counts.items())]
                    + [f"findings={findings}", f"ids={ids}"])


def sa_verdicts(report: dict) -> str:
    """A short statement of the writer verdicts of a check case: the entries of
    the event, then `|`, then the checks of the writer context."""
    def text(entries):
        return " ".join(f"{e['check']}={e['verdict']}" + (f":{e['code']}" if e["code"] else "")
                        + (f"@{e['subject']}" if e["subject"] else "") for e in entries)
    return f"{text(report['events'][0]['writer'])} | {text(report['writer'])}"


_OF = "outside_format=not-evaluated:outside_format"
_NO_INTENT = "intent=not-evaluated:missing_context"
# What each minor-3 vector is written to show, stated by hand (see SA_WANT): a
# stream vector as (expected at minor 2, sa_summary of its report at minor 3),
# a check case as sa_verdicts of its report.
SA_WANT3 = {
    "standalone-stream-ordered-no-gap": ("accept", "unauthenticated/4 member=4 findings=0 ids=[]"),
    "standalone-stream-gap-detected": ("gap-detected",
                                       "unauthenticated/4 member=3 findings=0 ids=[]"),
    "standalone-stream-partial-hold-no-gap": ("accept", "provisional/6 member=3 findings=0 ids=[]"),
    "standalone-stream-position-conflict": ("conflict-detected",
                                            "unauthenticated/4 member=3 findings=1 ids=[]"),
    "standalone-stream-event-id-conflict": ("conflict-detected", "- findings=0 ids=[(2, 0)]"),
    "standalone-stream-actor-conflict": ("conflict-detected",
                                         "unauthenticated/4 member=1 unattested=1 findings=0 ids=[]"),
    "standalone-stream-duplicate-is-not-conflict": ("accept",
                                                    "unauthenticated/4 member=2 findings=0 ids=[]"),
    "standalone-stream-forged-line": ("conflict-detected",
                                      "authenticated/2 invalid=1 member=11 findings=0 ids=[]"),
    "standalone-stream-unrelated-signer-at-held-position": (
        "conflict-detected", "authenticated/2 foreign=1 member=11 findings=0 ids=[]"),
    "standalone-stream-unrelated-signer-reuses-event-id": (
        "conflict-detected", "authenticated/2 foreign=1 member=11 findings=0 ids=[(2, 0)]"),
    "standalone-stream-unrelated-signer-at-distant-position": (
        "conflict-detected", "authenticated/2 foreign=1 member=11 findings=0 ids=[]"),
    "standalone-stream-same-author-equivocation": (
        "conflict-detected", "authenticated/2 member=12 findings=1 ids=[]"),
    "standalone-stream-unsigned-forged-line": (
        "conflict-detected", "authenticated/2 member=11 unattested=1 findings=0 ids=[(2, 0)]"),
    "standalone-stream-no-anchor-contested": (
        "conflict-detected", "contested/6 contested=8 findings=0 ids=[]"),
    "standalone-stream-no-anchor-with-anchor": (
        "conflict-detected", "authenticated/1 foreign=1 member=7 findings=0 ids=[]"),
    "standalone-stream-key-changed-at-resume": (
        "conflict-detected", "authenticated/2 foreign=4 member=7 findings=0 ids=[]"),
    "standalone-stream-forged-opening": (
        "accept", "provisional/6 invalid=1 member=10 findings=0 ids=[]"),
    "standalone-stream-unsigned-stream": ("accept", "unauthenticated/4 member=11 findings=0 ids=[]"),
    "standalone-stream-unauthenticated-two-cores-at-position": (
        "conflict-detected", "unauthenticated/4 member=12 findings=1 ids=[]"),
    "standalone-stream-provisional-two-cores-at-position": (
        "conflict-detected", "provisional/6 invalid=1 member=11 findings=1 ids=[]"),
    "standalone-stream-provisional-unauthenticated-two-cores-at-position": (
        "conflict-detected", "provisional/6 member=11 findings=1 ids=[]"),
    "standalone-stream-unsigned-and-invalid-opening-copies": (
        "accept", "unauthenticated/4 member=1 findings=0 ids=[]"),
    "standalone-stream-retained-tail-opening-kept": (
        "conflict-detected", "authenticated/2 foreign=101 member=1 findings=0 ids=[]"),
    "standalone-stream-retained-tail-invalid-opening": (
        "gap-detected", "provisional/6 invalid=1 member=101 findings=0 ids=[]"),
    "standalone-stream-retained-tail-of-the-author": (
        "gap-detected", "authenticated/2 member=102 findings=0 ids=[]"),
    "standalone-stream-checkpoint-other-actors": (
        "conflict-detected",
        "authenticated/1 before-anchor=1 foreign=1 member=7 unattested=1 findings=0 ids=[]"),
    "standalone-stream-retained-tail-opening-anchor": (
        "conflict-detected", "authenticated/1 foreign=1 member=101 findings=0 ids=[]"),
    "standalone-stream-retained-tail-no-anchor": (
        "conflict-detected", "contested/6 contested=102 findings=0 ids=[]"),
    "standalone-stream-retained-tail-checkpoint": (
        "accept", "authenticated/1 member=101 findings=0 ids=[]"),
    "standalone-stream-checkpoint-inside-held-stream": (
        "conflict-detected", "authenticated/1 before-anchor=4 invalid=1 member=7 findings=0 ids=[]"),
    "standalone-stream-two-valid-openings": (
        "conflict-detected", "contested/3 contested=2 findings=0 ids=[]"),
    "standalone-stream-mixed-openings": (
        "conflict-detected", "contested/3 contested=3 invalid=1 findings=0 ids=[]"),
    "standalone-stream-unsigned-openings-two-actors": (
        "conflict-detected", "contested/5 contested=6 findings=0 ids=[]"),
    "standalone-stream-contested-equivocation": (
        "conflict-detected", "contested/3 contested=4 findings=1 ids=[(2, 1)]"),
    "standalone-stream-contested-equivocation-third-core": (
        "conflict-detected", "contested/3 contested=5 findings=1 ids=[(3, 1)]"),
    "standalone-stream-contested-equivocation-invalid-core": (
        "conflict-detected", "contested/3 contested=4 invalid=1 findings=1 ids=[(2, 1)]"),
    "standalone-stream-uncontested-equivocation-one-event-id": (
        "conflict-detected", "authenticated/2 member=3 findings=1 ids=[]"),
    "standalone-stream-one-event-id-three-cores": (
        "conflict-detected",
        "authenticated/2 authenticated/2 authenticated/2 member=3 findings=0 ids=[(3, 1)]"),
    "standalone-stream-event-id-reused-across-streams": (
        "conflict-detected", "authenticated/2 authenticated/2 member=2 findings=0 ids=[(2, 1)]"),
    "standalone-stream-positionless-id-collision": ("conflict-detected", "- findings=0 ids=[(2, 0)]"),
    "standalone-stream-killed-before-and-after-repair": (
        "accept", "authenticated/2 member=11 findings=0 ids=[]"),
    "standalone-stream-rewritten-from-trail": (
        "conflict-detected", "authenticated/2 member=22 findings=22 ids=[]"),
    "standalone-stream-valid-and-invalid-copies-duplicate": (
        "accept", "authenticated/2 member=2 findings=0 ids=[]"),
    "standalone-check-message-defines-no-types":
        f"standalone_rules=pass annotation=pass membership=pass | intent=pass {_OF}",
    "standalone-check-message-defines-message":
        "standalone_rules=pass annotation=pass membership=pass | "
        f"intent=fail:reserved_type_name@message {_OF}",
    "standalone-check-message-no-context":
        f"standalone_rules=pass annotation=pass membership=pass | {_NO_INTENT} {_OF}",
    "standalone-check-type-without-namespace":
        "standalone_rules=pass annotation=pass membership=fail:reserved_type_name | "
        f"{_NO_INTENT} {_OF}",
    "standalone-check-catalog-too-old":
        "standalone_rules=pass annotation=pass membership=not-evaluated:catalog_too_old | "
        f"{_NO_INTENT} {_OF}",
    "standalone-check-application-type-full-context":
        "standalone_rules=pass annotation=pass version_suffix=pass membership=pass "
        f"namespace=pass | namespaces=pass intent=pass {_OF}",
    "standalone-check-application-type-no-context":
        "standalone_rules=pass annotation=pass version_suffix=pass membership=pass "
        f"namespace=not-evaluated:missing_context | {_NO_INTENT} {_OF}",
    "standalone-check-version-suffix-v1":
        "standalone_rules=pass annotation=pass version_suffix=fail:version_suffix_invalid "
        f"membership=pass namespace=pass | namespaces=pass {_NO_INTENT} {_OF}",
    "standalone-check-version-suffix-v2":
        "standalone_rules=pass annotation=pass version_suffix=pass membership=pass "
        f"namespace=pass | namespaces=pass {_NO_INTENT} {_OF}",
    "standalone-check-one-segment-v2":
        "standalone_rules=pass annotation=pass version_suffix=pass membership=pass "
        f"namespace=pass | namespaces=pass {_NO_INTENT} {_OF}",
    "standalone-check-suffix-v1-writer-minor-2":
        "standalone_rules=pass annotation=pass membership=pass namespace=pass | "
        f"namespaces=pass {_NO_INTENT} {_OF}",
    "standalone-check-suffix-v1-writer-minor-3":
        "standalone_rules=pass annotation=pass version_suffix=fail:version_suffix_invalid "
        f"membership=pass namespace=pass | namespaces=pass {_NO_INTENT} {_OF}",
}
REVERSED = "-reversed"


def _sa_stream(fid: str, description: str, events: list, anchors=None) -> tuple[str, dict]:
    """A `standalone-stream` fixture: `expected` and `outcome` are the result
    of a claim of minor 2, `report` the check report of minor 3. A `-reversed`
    vector holds the same events in the reverse storage order and is written to
    show the same results (TRZ-ENV-080)."""
    import validate_fixtures as V
    outcome = V.standalone_stream_outcome(events)
    report = V.check_report(events, None, anchors)
    expected = "conflict-detected" if outcome["conflicts"] \
        else "gap-detected" if outcome["gaps"] else "accept"
    _sa_check(fid, "(expected at minor 2, report at minor 3)",
              SA_WANT3[fid.removesuffix(REVERSED)], (expected, sa_summary(report)))
    body = {"category": "standalone", "shape": "standalone-stream", "expected": expected,
            "description": description}
    if anchors is not None:
        body["anchors"] = anchors
    body.update({"events": events, "outcome": outcome, "report": report})
    return fid, body


def _sa_both_orders(fid: str, description: str, events: list, anchors=None) -> list:
    return [_sa_stream(fid, description, events, anchors),
            _sa_stream(fid + REVERSED, description + " The events are held in the reverse "
                       "storage order; every result is the same (TRZ-ENV-080).",
                       list(reversed(events)), anchors)]


def _sa_check_case(fid: str, description: str, event: dict, ctx: dict) -> tuple[str, dict]:
    """A `standalone-check` fixture: fixed bytes and a writer context; the
    report is the check report of minor 3 with the writer verdicts."""
    import validate_fixtures as V
    report = V.check_report([event], None, None, ctx)
    _sa_check(fid, "writer verdicts", SA_WANT3[fid], sa_verdicts(report))
    return fid, {"category": "standalone", "shape": "standalone-check",
                 "expected": "accept" if report["events"][0]["well_formed"] else "reject",
                 "description": description, "writer_context": ctx, "input": event,
                 "report": report}


def sa_anchor(author: str, position=None) -> dict:
    anchor = {"author": sa_actor(author)}
    if position is not None:
        anchor["position"] = {"stream_epoch": position[0], "producer_seq": position[1]}
    return anchor


def sa_typed(etype: str) -> dict:
    """A signed standalone event of `etype` by A, with no position."""
    event = {"schema": "trenza.event", "schema_major": 1, "event_id": sa_eid("A", "W", "S", 0),
             "type": etype, "actor": {"id": sa_actor("A")}}
    return sa_sign(event, PRODUCER_SEED)


def gen_minor3_vectors() -> list:
    """The worked cases that need no succession rule
    (PROTOCOL.md §4.8; conformance.md §12, "Writer verdicts"). The
    stream is A's: an opening with a valid signature and members 1 to 11."""
    S = SA_STREAMS["S"]
    base = sa_run("A", 1, 11)
    forged9 = sa_ev("A", 9, sign="invalid")
    shared = sa_eid("A", "E", "S", 0)
    opening_u = sa_ev("A", 1, sign="unsigned")
    contested = [sa_ev("A", 1), sa_ev("B", 1), sa_ev("A", 2, eid=shared),
                 sa_ev("A", 3, eid=shared)]
    one_id = sa_eid("A", "K", "S", 0)
    rewritten = [sa_sign({**{k: v for k, v in e.items() if k != "sig"},
                          "payload": {**e["payload"], "shape": 2}}, PRODUCER_SEED) for e in base]
    streams = [
        *_sa_both_orders(
            "standalone-stream-forged-line",
            "The case forged-line-in-stream: A's members 1 to 11 and a copy of position 9 "
            "with a changed payload and A's original sig. Minor 2: a conflict at position 9 "
            "and under its event_id (TRZ-ENV-057). Minor 3: the copy's own signature is "
            "invalid, so the new core is invalid (TRZ-ENV-067, TRZ-ENV-105 row 1); it takes no "
            "part in the event_id comparison (TRZ-ENV-091), so no event_id entry; members 1-11, "
            "no gap, no equivocation.",
            base + [forged9]),
        _sa_stream(
            "standalone-stream-unrelated-signer-at-held-position",
            "An unrelated key-form signer X writes position 9 with a valid signature under its "
            "own key. Minor 2: conflicts. Minor 3: X's event is foreign (TRZ-ENV-105 row 8); no "
            "gap, no equivocation.",
            base + [sa_ev("X", 9)]),
        _sa_stream(
            "standalone-stream-unrelated-signer-reuses-event-id",
            "X writes position 9 with the event_id of A's position 9. Minor 3: X's event is "
            "foreign; the event_id is an id collision with one entry of two cores, attributed "
            "to no actor (TRZ-ENV-092, TRZ-ENV-096); no equivocation.",
            base + [sa_ev("X", 9, eid=base[8]["event_id"])]),
        _sa_stream(
            "standalone-stream-unrelated-signer-at-distant-position",
            "X writes position 10000. Minor 2: a gap of 9988 positions and a conflict. Minor 3: "
            "X's event is foreign and creates no gap (TRZ-ENV-088).",
            base + [sa_ev("X", 10000)]),
        _sa_stream(
            "standalone-stream-same-author-equivocation",
            "A signs two different cores at position 9, with different event_id values. Minor "
            "3: both are members; one local finding, an equivocation at position 9 "
            "(TRZ-ENV-089, TRZ-ENV-090).",
            base + [sa_ev("A", 9, variant="1")]),
        _sa_stream(
            "standalone-stream-unsigned-forged-line",
            "An unsigned copy of position 9 with a changed payload and the event_id of "
            "position 9. Minor 3: the event is unattested (row 6); its core is eligible, so the "
            "event_id is an id collision attributed to no actor; no equivocation.",
            base + [dict(sa_ev("A", 9, sign="unsigned"), payload={"step": 9, "forged": True})]),
        _sa_stream(
            "standalone-stream-no-anchor-contested",
            "The reader holds A's positions 5 to 11 and X's valid event at position 7, and no "
            "anchor. Minor 3: step 6, two candidates with a valid signature, so contested "
            "(TRZ-ENV-100); every event is contested; candidate A has members 5-11, candidate X "
            "member 7; listed by actor.id (TRZ-ENV-102).",
            sa_run("A", 5, 11) + [sa_ev("X", 7)]),
        _sa_stream(
            "standalone-stream-no-anchor-with-anchor",
            "The same events with a configured anchor for A at the opening position. Minor 3: "
            "step 1, authenticated, first author A; members 5-11; X's event foreign.",
            sa_run("A", 5, 11) + [sa_ev("X", 7)], {S: sa_anchor("A")}),
        _sa_stream(
            "standalone-stream-key-changed-at-resume",
            "The case key-changed-at-resume: A's events 1 to 7, then events 8 to 11 "
            "signed by a second key B, with no succession. Minor 2: a conflict (two actor.id "
            "values, TRZ-ENV-057). Minor 3: step 2, authenticated, first author A; members 1-7; "
            "B's four events are foreign; no gap.",
            sa_run("A", 1, 7) + sa_run("B", 8, 11)),
        _sa_stream(
            "standalone-stream-forged-opening",
            "A's events 2 to 11 and an opening whose signature is invalid. Minor 3: the opening "
            "is invalid; step 6, one candidate A with valid signatures, so provisional with "
            "author A; members 2-11; no gap.",
            sa_run("A", 2, 11) + [sa_ev("A", 1, sign="invalid")]),
        _sa_stream(
            "standalone-stream-unsigned-stream",
            "Every event, the opening included, is unsigned and by A. Minor 3: step 4, "
            "unauthenticated, first author A; members 1-11; every result is a claim.",
            sa_run("A", 1, 11, sign="unsigned")),
        _sa_stream(
            "standalone-stream-unauthenticated-two-cores-at-position",
            "The unsigned stream and a second unsigned core by A at position 9 with a different "
            "event_id. Minor 3: both cores are members; one local finding, a conflict of claims "
            "(TRZ-ENV-090), no equivocation.",
            sa_run("A", 1, 11, sign="unsigned") + [sa_ev("A", 9, variant="1", sign="unsigned")]),
        _sa_stream(
            "standalone-stream-provisional-two-cores-at-position",
            "The forged-opening input and a second valid core by A at position 9 with a "
            "different event_id. Minor 3: step 6, provisional, the member test of an "
            "authenticated stream; one equivocation at position 9.",
            sa_run("A", 2, 11) + [sa_ev("A", 1, sign="invalid"), sa_ev("A", 9, variant="1")]),
        _sa_stream(
            "standalone-stream-provisional-unauthenticated-two-cores-at-position",
            "A's unsigned events 2 to 11, no opening, and a second unsigned core by A at "
            "position 9. Minor 3: step 6, one candidate without a valid signature, so "
            "provisional with the member test of an unauthenticated stream; one conflict of "
            "claims at position 9.",
            sa_run("A", 2, 11, sign="unsigned") + [sa_ev("A", 9, variant="1", sign="unsigned")]),
        *_sa_both_orders(
            "standalone-stream-unsigned-and-invalid-opening-copies",
            "Two copies of A's opening with one canonical core: one unsigned, one with an "
            "invalid sig. Minor 3: one event with two copies; the copies are unsigned and "
            "invalid, the event is unsigned (TRZ-ENV-068); step 4, unauthenticated, first author "
            "A; the opening is a member.",
            [opening_u, sa_foreign_sig(opening_u, "A")]),
        _sa_stream(
            "standalone-stream-retained-tail-opening-kept",
            "A's opening and B's events 900 to 1000, no other event. Minor 3: step 2, "
            "authenticated, first author A; member 1; B's events foreign; no gap, because no "
            "member lies after the opening.",
            [sa_ev("A", 1)] + sa_run("B", 900, 1000)),
        _sa_stream(
            "standalone-stream-retained-tail-invalid-opening",
            "An opening held only with an invalid signature and A's events 900 to 1000. Minor "
            "3: the opening is invalid; step 6, provisional with author A; members 900-1000; no "
            "gap before 900, because the opening is not a member.",
            [sa_ev("A", 1, sign="invalid")] + sa_run("A", 900, 1000)),
        _sa_stream(
            "standalone-stream-retained-tail-of-the-author",
            "A's opening and A's events 900 to 1000 in epoch 1. Minor 3: step 2, "
            "authenticated; members 1 and 900-1000; gap 2-899, which an application that knows "
            "its retention boundary can disregard.",
            [sa_ev("A", 1)] + sa_run("A", 900, 1000)),
        _sa_stream(
            "standalone-stream-checkpoint-other-actors",
            "A checkpoint {author: A, position: (1, 5)}, A's events 5 to 11, B's valid event at "
            "3, B's valid event at 8 and B's unsigned event at 9. Minor 3: step 1, "
            "authenticated, first author null (TRZ-ENV-084); B's 3 before-anchor, B's 8 "
            "foreign, B's 9 unattested; members 5-11; no gap.",
            sa_run("A", 5, 11) + [sa_ev("B", 3), sa_ev("B", 8), sa_ev("B", 9, sign="unsigned")],
            {S: sa_anchor("A", (1, 5))}),
        _sa_stream(
            "standalone-stream-retained-tail-opening-anchor",
            "A configured anchor {author: A} at the opening position, A's events 900 to 1000 "
            "and B's event at 950; no opening event is held. Minor 3: step 1, authenticated, "
            "first author A; members 900-1000; B's event foreign; no gap.",
            sa_run("A", 900, 1000) + [sa_ev("B", 950)], {S: sa_anchor("A")}),
        _sa_stream(
            "standalone-stream-retained-tail-no-anchor",
            "The same events with no configured anchor. Minor 3: step 6, two candidates with a "
            "valid signature, so contested; candidate A: members 900-1000, B's event foreign; "
            "candidate B: member 950, A's events foreign.",
            sa_run("A", 900, 1000) + [sa_ev("B", 950)]),
        _sa_stream(
            "standalone-stream-retained-tail-checkpoint",
            "A checkpoint {author: B, position: (1, 900)} and B's events 900 to 1000. Minor 3: "
            "step 1, authenticated, first author null (reduced claims); members 900-1000; no "
            "gap.",
            sa_run("B", 900, 1000), {S: sa_anchor("B", (1, 900))}),
        _sa_stream(
            "standalone-stream-checkpoint-inside-held-stream",
            "A checkpoint {author: A, position: (1, 5)}, A's events 1 to 11 and a second core at "
            "position 2 held only with an invalid signature. Minor 3: step 1, authenticated, "
            "first author null; A's 1-4 before-anchor; the invalid core invalid (row 1); "
            "members 5-11; no gap.",
            base + [sa_ev("A", 2, sign="invalid")], {S: sa_anchor("A", (1, 5))}),
        *_sa_both_orders(
            "standalone-stream-two-valid-openings",
            "Openings by A and by B with valid signatures, no anchor. Minor 3: step 3, "
            "contested, candidates A and B, listed by actor.id (TRZ-ENV-102); both openings "
            "contested; under candidate A, A's opening member and B's foreign; under B the "
            "reverse.",
            [sa_ev("A", 1), sa_ev("B", 1)]),
        *_sa_both_orders(
            "standalone-stream-mixed-openings",
            "Openings by A and by B with valid signatures, an unsigned opening by C and an "
            "opening by D with an invalid signature. Minor 3: step 3, contested, candidates A "
            "and B only (TRZ-ENV-081); D's opening invalid; under each candidate C's opening "
            "unattested and D's invalid.",
            [sa_ev("A", 1), sa_ev("B", 1), sa_ev("C", 1, sign="unsigned"),
             sa_ev("D", 1, sign="invalid")]),
        *_sa_both_orders(
            "standalone-stream-unsigned-openings-two-actors",
            "Unsigned openings by A and by B, A's unsigned events 2 to 4 and A's event 5 with a "
            "valid signature. Minor 3: step 5, contested (TRZ-ENV-082). Candidate A, member "
            "test of an unauthenticated stream: members 1-5, no gap, B's opening unattested. "
            "Candidate B: member 1; A's opening and 2-4 unattested, A's 5 foreign; no gap.",
            [sa_ev("A", 1, sign="unsigned"), sa_ev("B", 1, sign="unsigned")]
            + sa_run("A", 2, 4, sign="unsigned") + [sa_ev("A", 5)]),
        *_sa_both_orders(
            "standalone-stream-contested-equivocation",
            "Openings by A and by B with different event_id values; A signs two different "
            "events at positions 2 and 3 with one shared event_id. Minor 3: step 3, contested; "
            "candidate A reports an equivocation of the two A cores; one event_id entry because "
            "the stream is contested (TRZ-ENV-093): two cores, attributed to A.",
            contested),
        *_sa_both_orders(
            "standalone-stream-contested-equivocation-third-core",
            "As the contested equivocation, and a third core under the same event_id, signed "
            "by B at position 2, a member only of candidate B's walk. Minor 3: candidate A still "
            "reports its equivocation; the event_id is an id collision; one entry with three "
            "cores, attributed to A.",
            contested + [sa_ev("B", 2, eid=shared)]),
        *_sa_both_orders(
            "standalone-stream-contested-equivocation-invalid-core",
            "As the contested equivocation, and a third core under the same event_id held only "
            "with an invalid signature. Minor 3: the third core is invalid and is not listed; "
            "candidate A reports its equivocation; one entry with the two A cores, attributed "
            "to A.",
            contested + [sa_ev("A", 3, eid=shared, sign="invalid")]),
        *_sa_both_orders(
            "standalone-stream-uncontested-equivocation-one-event-id",
            "A's valid opening and two valid A members at positions 2 and 3 that share an "
            "event_id with different cores. Minor 3: step 2, authenticated; an equivocation of "
            "the stream; no event_id entry (TRZ-ENV-094).",
            [sa_ev("A", 1), sa_ev("A", 2, eid=shared), sa_ev("A", 3, eid=shared)]),
        _sa_stream(
            "standalone-stream-one-event-id-three-cores",
            "Cores by A in stream S (held twice), by A in stream T and by B in stream V, under "
            "one event_id, all valid. Minor 3: one id collision; one entry with three cores, "
            "the duplicated core with both request indexes, attributed to A; no equivocation "
            "in any stream.",
            [sa_ev("A", 1, eid=one_id), sa_ev("A", 1, stream="T", eid=one_id),
             sa_ev("B", 1, stream="V", eid=one_id), sa_ev("A", 1, eid=one_id)]),
        _sa_stream(
            "standalone-stream-event-id-reused-across-streams",
            "A's members in streams S and T, one event_id, different cores. Minor 3: an id "
            "collision attributed to A; no equivocation in either stream.",
            [sa_ev("A", 1, eid=one_id), sa_ev("A", 1, stream="T", eid=one_id)]),
        _sa_stream(
            "standalone-stream-positionless-id-collision",
            "Two well-formed events with no stream_id, one event_id and different cores, by A "
            "and by X, both valid. Minor 2: an event_id conflict, empty order and gaps. Minor 3: "
            "one event_id entry with both cores and their request indexes, attributed to no "
            "actor; no stream result.",
            [sa_ev("A", None, eid=one_id), sa_ev("X", None, eid=one_id)]),
        _sa_stream(
            "standalone-stream-killed-before-and-after-repair",
            "The case killed-before-and-after-repair: the 7 events held before a restart "
            "and the 11 held after it; positions 1-7 appear in both with identical cores. Minor "
            "3: positions 1-7 hold duplicates, one event with two copies each (TRZ-ENV-070); "
            "members 1-11; no gap, no equivocation.",
            base[:7] + base),
        _sa_stream(
            "standalone-stream-rewritten-from-trail",
            "The case rewritten-from-trail: the 11 events again, with the same event_id "
            "values and positions and a new optional payload member. Minor 3: step 2, "
            "authenticated; all 22 events are members; 22 equivocations, one per position and "
            "one per event_id; no event_id entry, because every core is a member of one "
            "stream.",
            base + rewritten),
        _sa_stream(
            "standalone-stream-valid-and-invalid-copies-duplicate",
            "A's opening held twice with one core: one copy with A's valid sig, one copy with "
            "an invalid sig value in the closed profile; and A's event 2. Minor 3: the two "
            "copies are one event (TRZ-ENV-065, TRZ-ENV-070); the copies are valid and invalid, "
            "the event is valid (TRZ-ENV-067, TRZ-ENV-068); members 1 and 2; no equivocation. "
            "The case uses ed25519 only, which every verifier supports (§17.2.4).",
            [sa_ev("A", 1), sa_foreign_sig(sa_ev("A", 1, sign="unsigned"), "A"), sa_ev("A", 2)]),
    ]
    message = sa_example_1()
    app_ns = "com.example.wf"
    checks = [
        _sa_check_case("standalone-check-message-defines-no-types",
                       "A signed message with a key-form actor and defines_types: []. Membership "
                       "pass, intent pass; no namespace check for a protocol type.",
                       message, {"defines_types": []}),
        _sa_check_case("standalone-check-message-defines-message",
                       "The same bytes with defines_types: [\"message\"]: intent fails with "
                       "reserved_type_name (TRZ-FAM-179); membership passes.",
                       message, {"defines_types": ["message"]}),
        _sa_check_case("standalone-check-message-no-context",
                       "The same bytes with an empty writer context: membership passes; intent "
                       "is not-evaluated, missing_context.",
                       message, {}),
        _sa_check_case("standalone-check-type-without-namespace",
                       "The case type-without-namespace: type wf.trail.accept, signed. "
                       "The reader accepts it (an unknown protocol type, TRZ-FAM-190); "
                       "membership fails with reserved_type_name.",
                       sa_typed("wf.trail.accept"), {}),
        _sa_check_case("standalone-check-catalog-too-old",
                       "A type notice (no ':') that the checker's catalog does not hold, and a "
                       "writer schema_minor newer than the checker's minor 3: membership "
                       "not-evaluated, catalog_too_old.",
                       sa_typed("notice"), {"schema_minor": 4}),
        _sa_check_case("standalone-check-application-type-full-context",
                       "com.example.wf:trail.accept with namespaces and defines_types declared: "
                       "every verdict passes.",
                       sa_typed(f"{app_ns}:trail.accept"),
                       {"namespaces": [app_ns], "defines_types": [f"{app_ns}:trail.accept"]}),
        _sa_check_case("standalone-check-application-type-no-context",
                       "com.example.wf:trail.accept with an empty writer context: namespace and "
                       "intent not-evaluated, missing_context.",
                       sa_typed(f"{app_ns}:trail.accept"), {}),
        _sa_check_case("standalone-check-version-suffix-v1",
                       "com.example.wf:trail.accept.v1 with its namespace declared: the version "
                       "suffix fails with version_suffix_invalid (TRZ-FAM-237), a check of minor "
                       "3 (the checker's minor).",
                       sa_typed(f"{app_ns}:trail.accept.v1"), {"namespaces": [app_ns]}),
        _sa_check_case("standalone-check-version-suffix-v2",
                       "com.example:sensor.v2 with its namespace declared: every verdict passes; "
                       "base name com.example:sensor, version 2 (TRZ-FAM-236).",
                       sa_typed("com.example:sensor.v2"), {"namespaces": ["com.example"]}),
        _sa_check_case("standalone-check-one-segment-v2",
                       "com.example:v2 with its namespace declared: a name of one segment has "
                       "no suffix, so every verdict passes.",
                       sa_typed("com.example:v2"), {"namespaces": ["com.example"]}),
        _sa_check_case("standalone-check-suffix-v1-writer-minor-2",
                       "com.example:y.v1 with its namespace declared and writer schema_minor 2: "
                       "the result of minor 2, no verdict fails; the version-suffix check does "
                       "not apply and has no entry.",
                       sa_typed("com.example:y.v1"),
                       {"namespaces": ["com.example"], "schema_minor": 2}),
        _sa_check_case("standalone-check-suffix-v1-writer-minor-3",
                       "The same bytes with writer schema_minor 3: the version suffix fails with "
                       "version_suffix_invalid.",
                       sa_typed("com.example:y.v1"),
                       {"namespaces": ["com.example"], "schema_minor": 3}),
    ]
    return streams + checks


# --- Minor 3: key succession
# (PROTOCOL.md §4.8 "Key succession"; conformance.md §12)
# The expected results of each succession vector are written by hand below
# from the worked cases of PROTOCOL.md §4.8 and Appendix B.4, as a `ks_view`:
# the authority, the first author, the disposition of each event (by label),
# the member successions with the author and commitment after them, the forks
# with their branches and members, the gaps, the local findings, the
# `event_id` entries, the result at minor 2 and, when stated, the writer
# result. The generator stops when the validator computes another view, so a
# checker defect cannot become a committed expectation.
KS_STREAM = "01JB1A0S7T9V1W3X5Y7Z9A1B3C"     # the stream of the example of PROTOCOL.md Appendix B.4
# The example of PROTOCOL.md Appendix B.4 signs A with PRODUCER_SEED, B with BROKER_SEED and the
# unrelated X with ES256_ALTERNATE_SEED; its five signature values are pinned
# here from PROTOCOL.md Appendix B.4.
KS_PRINTED_SEEDS = {"A": (PRODUCER_SEED, "ed25519"), "B": (BROKER_SEED, "ed25519"),
                "X": (ES256_ALTERNATE_SEED, "es256")}
KS_PRINTED_SIGS = {
    "01JB1A1C0M1T2Q3R4S5T6V7W8X": "gZrS6-3gGNY_URk8hOolRhmL705RR1EK_Ig9KzzzbBumgIPtLpN5ZzuYpB5EOqRXIS7V0ZBRsZVFXcjGDKcbCA",
    "01JB1A2D1N2V3R4S5T6V7W8X9Y": "DDorKZ0pdowyIyQShBLJHdnCCWRbu_LpQiWUKGmal_g7GUeNFRKic9hB9LxyYMphdHfmRVInGq3pABWRotnECA",
    "01JB1A3E2P3W4S5T6V7W8X9Y0Z": "zV4D87XfKH30ASm7yandKHUk5wL6GUjzT6o23Sw7RqrRU5g7Q5B3bH-0uo6DQh0Eh_z03-FIFgjWaAMfp5lXAQ",
    "01JB1A4F3Q4X5T6V7W8X9Y0Z1A": "m8i4oVKKblDG3MtMFIk02Ezf5i0zdoQF8lKpHt5Hv-Z9gLcbWJpyRA28sBCcT6e5pM5MgDE6pKifThDMPb8DCg",
    "01JB1A5G4R5Y6V7W8X9Y0Z1A2B": "L1vaCsWGX0dGMWUwctlqnrA9HIzKeun63JeJOaQX4614yKC-8mloaD3GVCjh5zd9A_UFAQcY2G6pFphqG5a-Qg",
    "01JB1A6H5S6Z7W8X9Y0Z1A2B3C": "R2ReCjwppR3uw3nvb-4mscVVwPanAg6VZTpWN2Edlyj7iZ3teiMgH_xWHgcW-VUgLfq40PLgZ0Ly2618lSDODA",
}
# A ULID actor that writes a key.succession, and the key that a reader holds for it.
KS_ULID_ACTOR = "01JB2Q0000000000000000000Q"
KS_ULID_UNPINNED = "01JB2R0000000000000000000R"


def ks_printed_id(name: str) -> str:
    seed, alg = KS_PRINTED_SEEDS[name]
    return key_form(seed, alg)


def ks_printed_event(eid: str, signer: str, seq: int, time: str, etype: str, payload) -> dict:
    """An event of the example of PROTOCOL.md Appendix B.4, signed; its value must be the one
    that PROTOCOL.md Appendix B.4 prints."""
    seed, alg = KS_PRINTED_SEEDS[signer]
    event = {"schema": "trenza.event", "schema_major": 1, "schema_minor": 3, "event_id": eid,
             "type": etype, "actor": {"id": ks_printed_id(signer)}, "stream_id": KS_STREAM,
             "producer_seq": seq, "producer_time": time}
    if etype == "message":
        event["content_type"] = "text/plain"
    event["payload"] = payload
    signed = sa_sign(event, seed, alg)
    if signed["sig"]["value"] != KS_PRINTED_SIGS[eid]:
        raise GeneratorMismatch(f"the Appendix B.4 event {eid} does not reproduce its printed sig")
    return signed


def ks_printed_example() -> dict:
    """The five events of the example of PROTOCOL.md Appendix B.4 and its handoff variant."""
    a, b, x = ks_printed_id("A"), ks_printed_id("B"), ks_printed_id("X")
    recovery = {"from": a, "to": b}
    return {
        "c1": ks_printed_event("01JB1A1C0M1T2Q3R4S5T6V7W8X", "A", 1, "2026-12-08T09:00:00.000Z",
                           "key.succession", {"from": a, "next_key_id": key_id(BROKER_SEED)}),
        "m2": ks_printed_event("01JB1A2D1N2V3R4S5T6V7W8X9Y", "A", 2, "2026-12-08T09:00:05.000Z",
                           "message", "Build 41 started."),
        "r3": ks_printed_event("01JB1A3E2P3W4S5T6V7W8X9Y0Z", "B", 3, "2026-12-08T11:40:00.000Z",
                           "key.succession", recovery),
        "m4": ks_printed_event("01JB1A4F3Q4X5T6V7W8X9Y0Z1A", "B", 4, "2026-12-08T11:40:02.000Z",
                           "message", "Build 41 finished."),
        "x3": ks_printed_event("01JB1A5G4R5Y6V7W8X9Y0Z1A2B", "X", 3, "2026-12-08T11:41:00.000Z",
                           "key.succession", {"from": a, "to": x}),
        "h3": ks_printed_event("01JB1A6H5S6Z7W8X9Y0Z1A2B3C", "A", 3, "2026-12-08T11:40:00.000Z",
                           "key.succession", recovery),
    }


def sa_kid(name: str) -> str:
    """The content-derived key_id of a worked-case actor's key."""
    return KP.key_id_of("ed25519", pub_b64(SA_ACTOR_SEEDS[name]))


def ks(signer: str, seq, *, frm: str, to: str | None = None, nk: str | None = None,
       variant: str = "K", eid: str | None = None, sign: str = "valid",
       stream: str = "S", actor_id: str | None = None, key_seed: bytes | None = None) -> dict:
    """A `key.succession` of a worked case: `signer` writes `{from, to?,
    next_key_id?}` at `seq` of `stream`. `sign` is `valid`, `unsigned` or
    `invalid` (a value of another core, in the closed profile). `actor_id`
    replaces the signer's key-form id (a ULID actor), signed with `key_seed`."""
    payload = {"from": sa_actor(frm)}
    if to is not None:
        payload["to"] = sa_actor(to)
    if nk is not None:
        payload["next_key_id"] = sa_kid(nk)
    event = {"schema": "trenza.event", "schema_major": 1,
             "event_id": eid or sa_eid(signer, variant, stream, seq),
             "type": "key.succession", "actor": {"id": actor_id or sa_actor(signer)},
             "stream_id": SA_STREAMS[stream], "producer_seq": seq, "payload": payload}
    if sign == "unsigned":
        return event
    seed = key_seed or SA_ACTOR_SEEDS[signer]
    if sign == "invalid":
        other = sa_sign({**event, "payload": {**payload, "forged": True}}, seed)
        return {**event, "sig": other["sig"]}
    return sa_sign(event, seed)


def _ranges(missing: list) -> list:
    out: list = []
    for seq in missing:
        if out and out[-1][1] == seq - 1:
            out[-1][1] = seq
        else:
            out.append([seq, seq])
    return out


def ks_view(report: dict, events: dict, actors: dict, outcome: dict | None = None,
            writer=None) -> dict:
    """The results of a succession vector by label: see the section comment.
    `events` maps a label to its event, `actors` a letter to a key-form or
    ULID actor.id; a commitment names the letter of the key whose key_id it
    is."""
    import validate_fixtures as V
    label_of = {V.core_id(V._signed_core_bytes(e)): name for name, e in events.items()}
    by_eid: dict = {}
    for name, e in events.items():
        by_eid.setdefault(e["event_id"], set()).add(name)
    letter = {aid: name for name, aid in actors.items()}
    kid = {V._key_id_of(aid): name for name, aid in actors.items() if V._key_id_of(aid)}

    def labels(eids):
        return ["|".join(sorted(by_eid[e])) for e in eids]
    streams = list(report["streams"].values())
    stream = streams[0] if len(streams) == 1 else None
    view = {"disp": {label_of[c]: core["disposition"] for c, core in report["cores"].items()},
            "ids": [(len(e["cores"]), [letter[a] for a in e["attributed_to"]])
                    for e in report["id_collisions"]]}
    if stream is not None:
        view.update({
            "auth": f"{stream['authority']}/{stream['step']}",
            "first": letter.get(stream["first_author"]),
            "succ": [(label_of[s["core"]], s["form"], letter[s["author"]],
                      kid.get(s["commitment"])) for s in stream["successions"]],
            "forks": [(f["producer_seq"], [(letter[b["author"]], kid.get(b["commitment"]),
                                            labels(b["event_ids"])) for b in f["branches"]],
                       labels(f["members"])) for f in stream["forks"]],
            "gaps": [(g["stream_epoch"], _ranges(g["missing"]) if "missing" in g
                      else g["missing_ranges"]) for g in stream["gaps"]],
            "findings": len(stream["local_findings"]),
            "candidates": [letter[c["author"]] for c in stream["candidates"]]})
    if outcome is not None:
        view["m2"] = "conflict-detected" if outcome["conflicts"] \
            else "gap-detected" if outcome["gaps"] else "accept"
    if writer is not None:
        view["writer"] = writer if isinstance(writer, str) else \
            [(w["write"], w["breaks"]) for w in writer]
    return view


def ks_want(m2: str, auth: str, first, disp: dict, *, succ=(), forks=(), gaps=(), findings=0,
            ids=(), candidates=(), writer=None) -> dict:
    """A hand-written view of a succession vector (see ks_view)."""
    view = {"disp": disp, "ids": list(ids), "auth": auth, "first": first, "succ": list(succ),
            "forks": [(seq, list(branches), list(members)) for seq, branches, members in forks],
            "gaps": list(gaps), "findings": findings, "candidates": list(candidates), "m2": m2}
    if writer is not None:
        view["writer"] = writer
    return view


def members(*names) -> dict:
    return {n: "member" for n in names}


def _ks_stream(fid: str, description: str, events: dict, actors: dict, want: dict, *,
               anchors=None, pinned=None, writer: bool = False,
               reverse: bool = False) -> tuple[str, dict]:
    """A succession `standalone-stream` vector: the minor-2 outcome, the
    minor-3 report and, with `writer`, the writer result of the events in
    their order. The validator's results must equal the hand-written `want`."""
    import validate_fixtures as V
    held = list(events.values())
    if reverse:
        held.reverse()
    outcome = V.standalone_stream_outcome(held)
    report = V.check_report(held, pinned, anchors)
    result = V.scenario_writer_result(held, pinned, anchors) if writer else None
    got = ks_view(report, events, actors, outcome, result)
    expected = dict(want)
    if not writer:
        expected.pop("writer", None)
    if got != expected:
        raise GeneratorMismatch(f"{fid}: the validator computes {got!r}, the vector is "
                                f"written to show {expected!r}")
    body = {"category": "standalone", "shape": "standalone-stream",
            "expected": want["m2"], "description": description}
    if anchors is not None:
        body["anchors"] = anchors
    if pinned is not None:
        body["pinned_keys"] = pinned
    body.update({"events": held, "outcome": outcome, "report": report})
    if writer:
        body["writer_result"] = result
    return fid, body


def _ks_both(fid: str, description: str, events: dict, actors: dict, want: dict,
             **kw) -> list:
    """The vector in its storage order and reversed: the same results apart
    from the request indexes (TRZ-ENV-080, TRZ-ENV-119). A writer result
    belongs to the stated write order only."""
    return [_ks_stream(fid, description, events, actors, want, **kw),
            _ks_stream(fid + REVERSED, description + " The events are held in the reverse "
                       "storage order; every reader result is the same (TRZ-ENV-080, "
                       "TRZ-ENV-119).", events, actors, want,
                       **{**kw, "writer": False, "reverse": True})]


def gen_succession_vectors() -> list:
    """The succession vectors: the reader cases
    of PROTOCOL.md §4.8 that need succession, and its "Worked cases (writer)"."""
    S = SA_STREAMS["S"]
    printed = ks_printed_example()
    printed_actors = {k: ks_printed_id(k) for k in KS_PRINTED_SEEDS}
    sa = {k: sa_actor(k) for k in ("A", "B", "C", "D", "X")}
    ab = {"A": sa["A"], "B": sa["B"]}
    abc = {"A": sa["A"], "B": sa["B"], "C": sa["C"]}
    abcd = {k: sa[k] for k in ("A", "B", "C", "D")}
    commit_b = ks("A", 1, frm="A", nk="B", variant="C")   # A's opening commitment to key_id(B)

    def ev(actor, seq, variant="0", **kw):
        return sa_ev(actor, seq, variant=variant, **kw)

    # A writes an ordinary event after its own handoff in the writer cases.
    E3 = ("A's E3 at 3 comes after A's own handoff to B at 2, so A is not the author at 3: "
          "TRZ-ENV-128. ")

    out = []
    example = {k: printed[k] for k in ("c1", "m2", "r3", "m4")}
    out.append(_ks_stream(
        "standalone-stream-succession-example",
        "The example of PROTOCOL.md Appendix B.4 with its printed signatures: A commits to key_id(B) at the "
        "opening (1), writes 2, B recovers at 3 and writes 4. Minor 2: key.succession is an "
        "unknown protocol type that the reader preserves; the stream has two actor.id values, a "
        "conflict. Minor 3: step 2, authenticated, first author A; members 1-4; the commitment "
        "is in force from 2; the recovery is admissible (TRZ-ENV-117), so B is the author from "
        "3; no gap, no local finding. Writer result, in this order: conformant.",
        example, printed_actors,
        ks_want("conflict-detected", "authenticated/2", "A", members("c1", "m2", "r3", "m4"),
                succ=[("c1", "commitment", "A", "B"), ("r3", "recovery", "B", None)],
                writer="conformant"),
        writer=True))
    out.append(_ks_stream(
        "standalone-stream-succession-example-handoff",
        "The planned-handoff variant of the example of PROTOCOL.md Appendix B.4: A signs position 3 as a handoff "
        "to B, with the printed signature. Minor 2: a conflict (two actor.id values). Minor 3: "
        "the key_id of B equals the commitment in force, so the handoff is admissible "
        "(TRZ-ENV-116); members 1-4; B is the author after 3.",
        {"c1": printed["c1"], "m2": printed["m2"], "h3": printed["h3"], "m4": printed["m4"]}, printed_actors,
        ks_want("conflict-detected", "authenticated/2", "A", members("c1", "m2", "h3", "m4"),
                succ=[("c1", "commitment", "A", "B"), ("h3", "handoff", "B", None)])))
    x_ed = {"schema": "trenza.event", "schema_major": 1, "schema_minor": 3,
            "event_id": "01JB1A5G4R5Y6V7W8X9Y0Z1A2D", "type": "key.succession",
            "actor": {"id": sa_actor("X")}, "stream_id": KS_STREAM, "producer_seq": 3,
            "producer_time": "2026-12-08T11:41:00.000Z",
            "payload": {"from": printed_actors["A"], "to": sa_actor("X")}}
    out += _ks_both(
        "standalone-stream-succession-example-unrelated-recovery",
        "The example of PROTOCOL.md Appendix B.4 and X's recovery at 3 that names X as to. PROTOCOL.md Appendix B.4 prints X's "
        "event with an es256 key; here X signs with an ed25519 key, which every reader "
        "verifies (§17.2.4). It is the control of the printed es256 vector, "
        "standalone-stream-succession-example-unrelated-recovery-es256. Minor 2: conflicts "
        "(two cores at 3, three actor.id values). Minor 3: the key_id of X is not the committed "
        "one, so X's recovery is refused-succession (TRZ-ENV-117, TRZ-ENV-105 row 7); B's "
        "recovery stays the member; members 1-4.",
        {**example, "x3": sa_sign(x_ed, SA_ACTOR_SEEDS["X"])},
        {**printed_actors, "X": sa_actor("X")},
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("c1", "m2", "r3", "m4"), "x3": "refused-succession"},
                succ=[("c1", "commitment", "A", "B"), ("r3", "recovery", "B", None)]))
    out += _ks_both(
        "standalone-stream-succession-example-unrelated-recovery-es256",
        "The example of PROTOCOL.md Appendix B.4 and X's recovery at 3 exactly as PROTOCOL.md Appendix B.4 prints it, signed with "
        "X's es256 key. The expected result needs an es256 verification, so the harness runs "
        "this fixture only for a reader claim whose algorithms include es256 (TRZ-CNF-014, "
        "TRZ-CNF-015); standalone-stream-succession-example-unrelated-recovery is the ed25519 "
        "control that every reader runs. Minor 2: conflicts (two cores at 3, three actor.id "
        "values). Minor 3: X's signature is valid, but the key_id of X is not the committed "
        "one, so X's recovery is refused-succession (TRZ-ENV-117, TRZ-ENV-105 row 7); B's "
        "recovery stays the member; members 1-4.",
        {**example, "x3": printed["x3"]}, printed_actors,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("c1", "m2", "r3", "m4"), "x3": "refused-succession"},
                succ=[("c1", "commitment", "A", "B"), ("r3", "recovery", "B", None)]))
    out.append(_ks_stream(
        "standalone-stream-succession-checkpoint-at-recovery",
        "A checkpoint {author: A, position: (1, 3), commitment: key_id(B)} and the events 3 and "
        "4 of the example of PROTOCOL.md Appendix B.4. Minor 3: step 1, authenticated, first author null "
        "(TRZ-ENV-084); the recovery at 3 is admissible against the incoming state "
        "(A, key_id(B)) that the anchor states (TRZ-ENV-110), so B is the effective author of 3 "
        "and the author of 4; members 3 and 4.",
        {"r3": printed["r3"], "m4": printed["m4"]}, printed_actors,
        ks_want("accept", "authenticated/1", None,
                members("r3", "m4"), succ=[("r3", "recovery", "B", None)]),
        anchors={KS_STREAM: {"author": printed_actors["A"],
                             "position": {"stream_epoch": 1, "producer_seq": 3},
                             "commitment": key_id(BROKER_SEED)}}))
    out.append(_ks_stream(
        "standalone-stream-succession-checkpoint-other-author",
        "The same events 3 and 4 with a checkpoint {author: B, position: (1, 3)}. Minor 3: step "
        "1, authenticated, first author null; the recovery names from A, who is not the "
        "incoming author B, so it is refused-succession and no succession is admitted; B's "
        "event at 4 is a member, because B is the incoming author. A checkpoint states the "
        "incoming state.",
        {"r3": printed["r3"], "m4": printed["m4"]}, printed_actors,
        ks_want("accept", "authenticated/1", None,
                {"r3": "refused-succession", "m4": "member"}),
        anchors={KS_STREAM: {"author": printed_actors["B"],
                             "position": {"stream_epoch": 1, "producer_seq": 3}}}))

    # PROTOCOL.md §4.8 "Worked cases (reader)".
    a15 = {f"a{n}": ev("A", n) for n in range(1, 6)}
    b79 = {f"b{n}": ev("B", n) for n in range(7, 10)}
    out.append(_ks_stream(
        "standalone-stream-succession-missing-link",
        "A's events 1-5 and B's events 7-9; A's handoff to B at 6 is not held. Minor 3: "
        "position 6 keeps the state (A, none) (TRZ-ENV-110); B's events are foreign, because B "
        "is not the author at their positions; members 1-5. The reader cannot tell a missing "
        "link from a forgery.",
        {**a15, **b79}, ab,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members(*a15), **{k: "foreign" for k in b79}})))
    out.append(_ks_stream(
        "standalone-stream-succession-missing-link-arrives",
        "The same events and A's handoff to B at 6 (no commitment in force), a planned "
        "handoff. Minor 3: the handoff is admissible (TRZ-ENV-116); B is the author after 6; "
        "members 1-9.",
        {**a15, "h6": ks("A", 6, frm="A", to="B", variant="H"), **b79}, ab,
        ks_want("conflict-detected", "authenticated/2", "A", members(*a15, "h6", *b79),
                succ=[("h6", "handoff", "B", None)])))
    out.append(_ks_stream(
        "standalone-stream-succession-missing-link-no-anchor",
        "Only B's events 7-9, a tail of the stream, with no opening and no anchor. Minor 3: "
        "step 6, one candidate B with valid signatures, so provisional with the provisional "
        "author B (TRZ-ENV-100); members 7-9.",
        b79, ab, ks_want("accept", "provisional/6", "B", members(*b79))))
    recovery_b2 = ks("B", 2, frm="A", to="B", variant="R")
    out += _ks_both(
        "standalone-stream-succession-recovery-against-handoff",
        "A committed to B at 1. At 2, B's admissible recovery and A's valid handoff to C; then "
        "B's event at 3. Minor 3: the recovery takes the position (TRZ-ENV-111): it is a "
        "member, and A's handoff is superseded (row 6 comes before row 7); no fork; B is the "
        "author from 2.",
        {"c1": commit_b, "r2": recovery_b2, "h2": ks("A", 2, frm="A", to="C", variant="H"),
         "b3": ev("B", 3)}, abc,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("c1", "r2", "b3"), "h2": "superseded"},
                succ=[("c1", "commitment", "A", "B"), ("r2", "recovery", "B", None)]))
    out += _ks_both(
        "standalone-stream-succession-two-handoffs-one-honors",
        "A committed to B at 1. At 2, A's handoff to B and A's handoff to C; then B's event at "
        "3. Minor 3: the handoff to B is admissible; the handoff to C is refused-succession "
        "(TRZ-ENV-116); no fork; the next state is (B, none).",
        {"c1": commit_b, "hb2": ks("A", 2, frm="A", to="B", variant="H"),
         "hc2": ks("A", 2, frm="A", to="C", variant="J"), "b3": ev("B", 3)}, abc,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("c1", "hb2", "b3"), "hc2": "refused-succession"},
                succ=[("c1", "commitment", "A", "B"), ("hb2", "handoff", "B", None)]))
    out += _ks_both(
        "standalone-stream-succession-recovery-and-successor-event",
        "A committed to B at 1. At 2, B's admissible recovery and B's ordinary event; then B's "
        "event at 3. Minor 3: both events at 2 are members, because B is the effective author "
        "of 2 (TRZ-ENV-111); both give the next state (B, none), so no fork; one local finding, "
        "an equivocation by B at 2 (TRZ-ENV-113).",
        {"c1": commit_b, "r2": recovery_b2, "o2": ev("B", 2), "b3": ev("B", 3)}, ab,
        ks_want("conflict-detected", "authenticated/2", "A", members("c1", "r2", "o2", "b3"),
                succ=[("c1", "commitment", "A", "B"), ("r2", "recovery", "B", None)],
                findings=1))
    rk1 = ks("B", 2, frm="A", to="B", nk="C", variant="R")
    rk2 = ks("B", 2, frm="A", to="B", nk="D", variant="S")
    out += _ks_both(
        "standalone-stream-succession-two-recoveries-and-successor-event",
        "A committed to B at 1. At 2, two recoveries by B with the next_key_id values "
        "key_id(C) and key_id(D), and B's ordinary event; then B's event at 3. Minor 3: all "
        "three events at 2 are members, and every pair is an equivocation; a fork at 2 with "
        "the branches (B, key_id(C)) and (B, key_id(D)), each with its recovery; the ordinary "
        "event gives no next state and is listed among the members of 2, in no branch "
        "(TRZ-ENV-112, TRZ-ENV-114); B's event at 3 is after-fork.",
        {"c1": commit_b, "r2c": rk1, "r2d": rk2, "o2": ev("B", 2), "b3": ev("B", 3)}, abcd,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("c1", "r2c", "r2d", "o2"), "b3": "after-fork"},
                succ=[("c1", "commitment", "A", "B"), ("r2c", "recovery", "B", "C"),
                      ("r2d", "recovery", "B", "D")],
                forks=[(2, [("B", "D", ["r2d"]), ("B", "C", ["r2c"])], ["o2", "r2c", "r2d"])],
                findings=3))
    out += _ks_both(
        "standalone-stream-succession-same-successor-different-commitments",
        "A committed to B at 1. At 2, two recoveries by B with different next_key_id values; "
        "then B's event at 3. Minor 3: a fork at 2, because the next states (B, key_id(C)) and "
        "(B, key_id(D)) differ (TRZ-ENV-114); one equivocation at 2; B's event at 3 is "
        "after-fork.",
        {"c1": commit_b, "r2c": rk1, "r2d": rk2, "b3": ev("B", 3)}, abcd,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("c1", "r2c", "r2d"), "b3": "after-fork"},
                succ=[("c1", "commitment", "A", "B"), ("r2c", "recovery", "B", "C"),
                      ("r2d", "recovery", "B", "D")],
                forks=[(2, [("B", "D", ["r2d"]), ("B", "C", ["r2c"])], ["r2c", "r2d"])],
                findings=1))
    out += _ks_both(
        "standalone-stream-succession-same-successor-same-state",
        "A committed to B at 1. At 2, two recoveries by B with different cores and no "
        "next_key_id; then B's event at 3. Minor 3: both give the next state (B, none), so no "
        "fork (TRZ-ENV-113); one equivocation at 2; B's event at 3 is a member.",
        {"c1": commit_b, "r2": recovery_b2, "r2x": ks("B", 2, frm="A", to="B", variant="S"),
         "b3": ev("B", 3)}, ab,
        ks_want("conflict-detected", "authenticated/2", "A",
                members("c1", "r2", "r2x", "b3"),
                succ=[("c1", "commitment", "A", "B"), ("r2", "recovery", "B", None),
                      ("r2x", "recovery", "B", None)],
                findings=1))
    two_commit = {"a1": ev("A", 1), "c2b": ks("A", 2, frm="A", nk="B", variant="C"),
                  "c2c": ks("A", 2, frm="A", nk="C", variant="D"), "a3": ev("A", 3)}
    out += _ks_both(
        "standalone-stream-succession-two-commitments",
        "No commitment in force. At 2, two commitments by A to key_id(B) and key_id(C); then "
        "A's event at 3. Minor 3: a fork at 2 with the branches (A, key_id(B)) and "
        "(A, key_id(C)); one equivocation at 2; A's event at 3 is after-fork. Writer result, "
        "in the order of the events: the second commitment breaks TRZ-ENV-122 (one key signs "
        "two successions at one position) and is a reuse of the position (TRZ-ENV-051, "
        "TRZ-ENV-073).",
        two_commit, abc,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("a1", "c2b", "c2c"), "a3": "after-fork"},
                succ=[("c2b", "commitment", "A", "B"), ("c2c", "commitment", "A", "C")],
                forks=[(2, [("A", "B", ["c2b"]), ("A", "C", ["c2c"])], ["c2b", "c2c"])],
                findings=1,
                writer=[(2, ["TRZ-ENV-051", "TRZ-ENV-073", "TRZ-ENV-122"])]),
        writer=True)
    out.append(_ks_stream(
        "standalone-stream-succession-handoff-with-next-key-id",
        "A's opening, A's handoff to B at 2 that carries a next_key_id, B's event at 3 and A's "
        "event at 4. Minor 3: the handoff has no form (TRZ-ENV-109): refused-succession; the "
        "author stays A, so B's event is foreign and A's event at 4 is a member; positions 2 "
        "and 3 hold no member and are gaps (TRZ-ENV-118).",
        {"a1": ev("A", 1), "h2": ks("A", 2, frm="A", to="B", nk="C", variant="H"),
         "b3": ev("B", 3), "a4": ev("A", 4)}, abc,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("a1", "a4"), "h2": "refused-succession", "b3": "foreign"},
                gaps=[(1, [[2, 3]])])))
    out.append(_ks_stream(
        "standalone-stream-succession-self-commitment",
        "A's opening, A's commitment to its own key_id at 2, A's commitment to key_id(B) at 3, "
        "B's recovery at 4 and B's event at 5. Minor 3: the first commitment has no form: "
        "refused-succession, and it changes nothing; the second puts key_id(B) in force, so "
        "the recovery at 4 is admissible; a gap at 2.",
        {"a1": ev("A", 1), "s2": ks("A", 2, frm="A", nk="A", variant="C"),
         "c3": ks("A", 3, frm="A", nk="B", variant="C"),
         "r4": ks("B", 4, frm="A", to="B", variant="R"), "b5": ev("B", 5)}, ab,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("a1", "c3", "r4", "b5"), "s2": "refused-succession"},
                succ=[("c3", "commitment", "A", "B"), ("r4", "recovery", "B", None)],
                gaps=[(1, [[2, 2]])])))
    out.append(_ks_stream(
        "standalone-stream-succession-second-commitment",
        "A committed to B at 1. A's commitment to key_id(C) at 2, then B's recovery at 3 and "
        "B's event at 4. Minor 3: the second commitment is refused-succession (TRZ-ENV-115); "
        "the commitment to B stays in force, so B's recovery is admissible; a gap at 2. Writer "
        "result: the second commitment breaks TRZ-ENV-121.",
        {"c1": commit_b, "c2": ks("A", 2, frm="A", nk="C", variant="D"),
         "r3": ks("B", 3, frm="A", to="B", variant="R"), "b4": ev("B", 4)}, abc,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("c1", "r3", "b4"), "c2": "refused-succession"},
                succ=[("c1", "commitment", "A", "B"), ("r3", "recovery", "B", None)],
                gaps=[(1, [[2, 2]])], writer=[(1, ["TRZ-ENV-121"])]),
        writer=True))
    out += _ks_both(
        "standalone-stream-succession-two-handoffs-same-successor",
        "No commitment in force. At 2, two handoffs by A, both to B, with different cores; "
        "then B's event at 3. Minor 3: both are members and give (B, none), so no fork; one "
        "equivocation at 2; B is the author from 3.",
        {"a1": ev("A", 1), "h2": ks("A", 2, frm="A", to="B", variant="H"),
         "h2x": ks("A", 2, frm="A", to="B", variant="J"), "b3": ev("B", 3)}, ab,
        ks_want("conflict-detected", "authenticated/2", "A", members("a1", "h2", "h2x", "b3"),
                succ=[("h2", "handoff", "B", None), ("h2x", "handoff", "B", None)],
                findings=1))
    out += _ks_both(
        "standalone-stream-succession-competing-handoffs",
        "No commitment in force. At 2, two handoffs by A, to B and to C; then A's event at 3. "
        "Minor 3: a fork at 2 with the branches (B, none) and (C, none); one equivocation at "
        "2; A's event at 3 is after-fork. Which branch to follow is the decision of the "
        "application (TRZ-ENV-059).",
        {"a1": ev("A", 1), "hb2": ks("A", 2, frm="A", to="B", variant="H"),
         "hc2": ks("A", 2, frm="A", to="C", variant="J"), "a3": ev("A", 3)}, abc,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("a1", "hb2", "hc2"), "a3": "after-fork"},
                succ=[("hb2", "handoff", "B", None), ("hc2", "handoff", "C", None)],
                forks=[(2, [("B", None, ["hb2"]), ("C", None, ["hc2"])], ["hb2", "hc2"])],
                findings=1))
    later = {"a1": ev("A", 1), "h2": ks("A", 2, frm="A", to="C", variant="H"),
             "c3": ev("C", 3)}
    out.append(_ks_stream(
        "standalone-stream-succession-later-succession-by-old-author",
        "A's handoff to C at 2, C's event at 3, a later handoff signed by A that names A as "
        "from at 4, and C's event at 5. Minor 3: the earlier succession decides: after 2 the "
        "author is C, so A's later handoff is superseded (row 6); C stays the author; a gap "
        "at 4.",
        {**later, "h4": ks("A", 4, frm="A", to="B", variant="H"), "c5": ev("C", 5)},
        abc,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("a1", "h2", "c3", "c5"), "h4": "superseded"},
                succ=[("h2", "handoff", "C", None)], gaps=[(1, [[4, 4]])])))
    out.append(_ks_stream(
        "standalone-stream-succession-later-succession-by-other-key",
        "A's handoff to C at 2, C's event at 3, a later recovery signed by X that names A as "
        "from and X as to at 4, and C's event at 5. Minor 3: after 2 the author is C; X's "
        "succession is refused-succession (row 7: a valid succession that is not admissible); "
        "C stays the author; a gap at 4.",
        {**later, "x4": ks("X", 4, frm="A", to="X", variant="R"), "c5": ev("C", 5)},
        {"A": sa["A"], "C": sa["C"], "X": sa["X"]},
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("a1", "h2", "c3", "c5"), "x4": "refused-succession"},
                succ=[("h2", "handoff", "C", None)], gaps=[(1, [[4, 4]])])))
    a111 = {f"a{n}": ev("A", n) for n in (*range(1, 10), 11)}
    out.append(_ks_stream(
        "standalone-stream-succession-unauthorized-recovery-between-members",
        "A's members 1-9 and 11, and X's recovery at 10 that names X as to, with no "
        "commitment to X; X's event is the only event held at 10. Minor 3: X's event is "
        "refused-succession; no member at 10, so the state stays (A, none) and 10 is a gap "
        "(TRZ-ENV-118).",
        {**a111, "x10": ks("X", 10, frm="A", to="X", variant="R")},
        {"A": sa["A"], "X": sa["X"]},
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members(*a111), "x10": "refused-succession"}, gaps=[(1, [[10, 10]])])))
    out.append(_ks_stream(
        "standalone-stream-succession-positioned-without-effect",
        "In A's authenticated stream: A's unsigned commitment to key_id(C) at 2, A's "
        "commitment to key_id(C) at 3 with an invalid signature, A's commitment to key_id(B) "
        "at 4, B's recovery at 5 and B's event at 6. Minor 3: the commitment at 2 is "
        "unattested (row 9) and the one at 3 is invalid (row 1); neither takes effect "
        "(TRZ-ENV-108), so the commitment at 4 is admissible and B's recovery at 5 is a member; "
        "gaps at 2 and 3.",
        {"a1": ev("A", 1), "u2": ks("A", 2, frm="A", nk="C", variant="C", sign="unsigned"),
         "i3": ks("A", 3, frm="A", nk="C", variant="C", sign="invalid"),
         "c4": ks("A", 4, frm="A", nk="B", variant="C"),
         "r5": ks("B", 5, frm="A", to="B", variant="R"), "b6": ev("B", 6)}, abc,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("a1", "c4", "r5", "b6"), "u2": "unattested", "i3": "invalid"},
                succ=[("c4", "commitment", "A", "B"), ("r5", "recovery", "B", None)],
                gaps=[(1, [[2, 3]])])))
    pinned_ulid = {KS_ULID_ACTOR: KP.key_record(KP.ED25519, KP.b64u_decode(
        pub_b64(SA_ACTOR_SEEDS["D"])))}
    out.append(_ks_stream(
        "standalone-stream-succession-ulid-actor",
        "A's events 1 and 5, and three positioned key.succession events by ULID actors that "
        "name A as from and B as to: at 2 signed with the key that the reader holds for the "
        "actor (valid), at 3 by the same actor unsigned, at 4 by another ULID actor signed with "
        "no held key (unverifiable). Minor 3: a ULID actor takes no effect (TRZ-ENV-108): the "
        "event at 2 is refused-succession (row 7), the events at 3 and 4 are unattested (row "
        "9); the author stays A; gaps 2-4.",
        {"a1": ev("A", 1),
         "u2": ks("D", 2, frm="A", to="B", variant="W", actor_id=KS_ULID_ACTOR),
         "u3": ks("D", 3, frm="A", to="B", variant="W", actor_id=KS_ULID_ACTOR,
                  sign="unsigned"),
         "v4": ks("D", 4, frm="A", to="B", variant="Y", actor_id=KS_ULID_UNPINNED),
         "a5": ev("A", 5)},
        {"A": sa["A"], "B": sa["B"], "Q": KS_ULID_ACTOR, "R": KS_ULID_UNPINNED},
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("a1", "a5"), "u2": "refused-succession", "u3": "unattested",
                 "v4": "unattested"}, gaps=[(1, [[2, 4]])]),
        pinned=pinned_ulid))
    shared = sa_eid("A", "E", "S", 0)
    out.append(_ks_stream(
        "standalone-stream-succession-event-id-reused",
        "A's opening, A's member at 5, A's handoff to B at 50 and B's member at 60, where the "
        "events at 5 and 60 share one event_id. Minor 3: one local finding, an equivocation "
        "under that event_id: a predecessor and its admitted successor are one succession "
        "chain (TRZ-ENV-090); no event_id entry (TRZ-ENV-094); gaps 2-4, 6-49 and 51-59.",
        {"a1": ev("A", 1), "a5": ev("A", 5, eid=shared),
         "h50": ks("A", 50, frm="A", to="B", variant="H"), "b60": ev("B", 60, eid=shared)}, ab,
        ks_want("conflict-detected", "authenticated/2", "A", members("a1", "a5", "h50", "b60"),
                succ=[("h50", "handoff", "B", None)],
                gaps=[(1, [[2, 4], [6, 49], [51, 59]])], findings=1)))
    tail = {f"b{n}": ev("B", n) for n in range(900, 1001)}
    out.append(_ks_stream(
        "standalone-stream-succession-retained-tail-with-chain",
        "A's opening, A's handoff to B at 50 and B's events 900-1000: the consumer kept the "
        "succession chain. Minor 3: authenticated, first author A; members 1, 50 and "
        "900-1000; B is the author from 51; gaps 2-49 and 51-899, which an application that "
        "knows its retention boundary can disregard. The tail resolves to B only because the "
        "position 50 that it keeps holds no other event (see the fork-kept vector).",
        {"a1": ev("A", 1), "h50": ks("A", 50, frm="A", to="B", variant="H"), **tail}, ab,
        ks_want("conflict-detected", "authenticated/2", "A", members("a1", "h50", *tail),
                succ=[("h50", "handoff", "B", None)], gaps=[(1, [[2, 49], [51, 899]])])))
    out.append(_ks_stream(
        "standalone-stream-succession-fork-kept-through-retention",
        "No commitment in force. A's opening, A's handoff to B and A's ordinary event at 50, "
        "then B's events 900-1000: the consumer kept position 50 with both events. Minor 3: a "
        "fork at 50 with the branches (A, none), with no succession, and (B, none), with A's "
        "handoff; A's ordinary event is a member of 50 in no branch; B's events are after-fork. "
        "Keeping only the handoff at 50 would resolve the tail to B, which the rule for "
        "retained tails forbids.",
        {"a1": ev("A", 1), "h50": ks("A", 50, frm="A", to="B", variant="H"),
         "a50": ev("A", 50), **tail}, ab,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("a1", "h50", "a50"), **{k: "after-fork" for k in tail}},
                succ=[("h50", "handoff", "B", None)],
                forks=[(50, [("B", None, ["h50"]), ("A", None, [])], ["a50", "h50"])],
                gaps=[(1, [[2, 49]])], findings=1)))
    out += _ks_both(
        "standalone-stream-succession-commitment-and-recovery-no-opening",
        "A's commitment to key_id(B) at 2, B's recovery at 3 and B's event at 4; no opening "
        "and no anchor. Minor 3: step 6, candidates A and B (TRZ-ENV-107). A's walk makes 2, 3 "
        "and 4 members; B's walk makes A's commitment and B's recovery refused-succession. B "
        "is subsumed by A and dropped (TRZ-ENV-099): provisional, provisional author A, members "
        "2-4. Writer result, in this order: conformant.",
        {"c2": ks("A", 2, frm="A", nk="B", variant="C"),
         "r3": ks("B", 3, frm="A", to="B", variant="R"), "b4": ev("B", 4)}, ab,
        ks_want("conflict-detected", "provisional/6", "A", members("c2", "r3", "b4"),
                succ=[("c2", "commitment", "A", "B"), ("r3", "recovery", "B", None)],
                writer="conformant"),
        writer=True)
    out.append(_ks_stream(
        "standalone-stream-succession-no-opening-successor-writes-first",
        "The events of the commitment and recovery with no opening, written in the order 2, 4, "
        "3: B writes its event at 4 before its recovery at 3. Writer result: after the first "
        "write A is the only author that the history shows; B's write at 4 has no admissible "
        "succession, so it breaks TRZ-ENV-127 and TRZ-ENV-128. The authority that judges a "
        "write comes from the history written before it, so the write cannot remove the "
        "author by adding a candidate. Minor 3: the same reader result as the commitment and "
        "recovery with no opening.",
        {"c2": ks("A", 2, frm="A", nk="B", variant="C"), "b4": ev("B", 4),
         "r3": ks("B", 3, frm="A", to="B", variant="R")}, ab,
        ks_want("conflict-detected", "provisional/6", "A", members("c2", "r3", "b4"),
                succ=[("c2", "commitment", "A", "B"), ("r3", "recovery", "B", None)],
                writer=[(1, ["TRZ-ENV-127", "TRZ-ENV-128"])]),
        writer=True))
    full = {"a1": ev("A", 1), "h50": ks("A", 50, frm="A", to="B", variant="H"),
            "b60": ev("B", 60), "a70": ev("A", 70)}
    out.append(_ks_stream(
        "standalone-stream-succession-full-history",
        "The full history: A's opening, A's handoff to B at 50, B's member at 60 and an event "
        "signed by A at 70. Minor 3: first author A; B's 60 is a member; A's 70 is superseded "
        "(row 6: an earlier author after a member succession); gaps 2-49 and 51-59.",
        full, ab,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("a1", "h50", "b60"), "a70": "superseded"},
                succ=[("h50", "handoff", "B", None)], gaps=[(1, [[2, 49], [51, 59]])])))
    out.append(_ks_stream(
        "standalone-stream-succession-checkpoint-tail",
        "The same stream held as a checkpoint tail: a checkpoint {author: B, position: (1, "
        "60)} and the events 60 and 70. Minor 3: first author null (reduced claims, "
        "TRZ-ENV-084); B's 60 is a member; A is not an author of this walk, so A's 70 is "
        "foreign.",
        {"b60": full["b60"], "a70": full["a70"]}, ab,
        ks_want("conflict-detected", "authenticated/1", None,
                {"b60": "member", "a70": "foreign"}),
        anchors={S: {"author": sa["B"], "position": {"stream_epoch": 1, "producer_seq": 60}}}))

    # PROTOCOL.md §4.8 "Worked cases (writer)": the writer result of the events
    # in their order, apart from the reader report.
    e1 = ev("A", 2)
    out += _ks_both(
        "standalone-stream-succession-recovery-at-used-position",
        "A committed to B at 1. A's event E1 exists at 2; B writes an admissible recovery E2 "
        "at 2 with a fresh event_id, then B's event at 3. Writer result: conformant "
        "(TRZ-ENV-123, TRZ-ENV-124). Minor 3: E2 is a member and E1 is superseded.",
        {"c1": commit_b, "e1": e1, "e2": recovery_b2, "b3": ev("B", 3)}, ab,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("c1", "e2", "b3"), "e1": "superseded"},
                succ=[("c1", "commitment", "A", "B"), ("e2", "recovery", "B", None)],
                writer="conformant"),
        writer=True)
    out.append(_ks_stream(
        "standalone-stream-succession-recovery-reuses-event-id",
        "As the recovery at a used position, but E2 has the event_id of E1. Writer result: E2 "
        "is a re-emission under the identifier part of TRZ-ENV-073, a writer error "
        "(TRZ-ENV-124). Minor 3: decided by the step at one position: E2 is a member and E1 is "
        "superseded; the event_id is an id collision with one entry of two cores, attributed "
        "to no actor.",
        {"c1": commit_b, "e1": e1,
         "e2": ks("B", 2, frm="A", to="B", variant="R", eid=e1["event_id"]), "b3": ev("B", 3)},
        ab,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("c1", "e2", "b3"), "e1": "superseded"},
                succ=[("c1", "commitment", "A", "B"), ("e2", "recovery", "B", None)],
                ids=[(2, [])], writer=[(2, ["TRZ-ENV-073", "TRZ-ENV-124"])]),
        writer=True))
    out.append(_ks_stream(
        "standalone-stream-succession-ordinary-event-at-used-position",
        "A committed to B at 1. A's event E1 exists at 2, and B writes an ordinary event at 2, "
        "which is not a recovery. Writer result: a re-emission (TRZ-ENV-073) and a reuse of "
        "the position (TRZ-ENV-051); and B, a key that no succession admits, is not the "
        "author at 2 (TRZ-ENV-127, TRZ-ENV-128). Minor 3: decided by the step at one position: no "
        "recovery at 2, so E1 is a member and B's event is foreign.",
        {"c1": commit_b, "e1": e1, "o2": ev("B", 2)}, ab,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("c1", "e1"), "o2": "foreign"},
                succ=[("c1", "commitment", "A", "B")],
                writer=[(2, ["TRZ-ENV-051", "TRZ-ENV-073", "TRZ-ENV-127", "TRZ-ENV-128"])]),
        writer=True))
    handoff_b2 = ks("A", 2, frm="A", to="B", variant="H")
    out += _ks_both(
        "standalone-stream-succession-recovery-at-handoff-position",
        "A committed to B at 1. A's key signs a handoff to B at 2; then B's key signs an "
        "admissible recovery at 2 with a fresh event_id, and B writes 3. Writer result: "
        "conformant: each key signs one succession at 2 (TRZ-ENV-122), and the recovery is the "
        "exception of TRZ-ENV-123. Minor 3: the recovery takes the position: it is a member, "
        "and A's handoff is superseded.",
        {"c1": commit_b, "h2": handoff_b2, "r2": recovery_b2, "b3": ev("B", 3)}, ab,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("c1", "r2", "b3"), "h2": "superseded"},
                succ=[("c1", "commitment", "A", "B"), ("r2", "recovery", "B", None)],
                writer="conformant"),
        writer=True)
    continues = {"c1": commit_b, "h2": handoff_b2, "e3": ev("A", 3), "r2": recovery_b2,
                 "e4": ev("B", 3)}
    out += _ks_both(
        "standalone-stream-succession-successor-continues",
        "A committed to B at 1. A's key signs a handoff to B at 2 and an ordinary event E3 at "
        "3; then B's key signs an admissible recovery at 2 and an ordinary event E4 at 3, each "
        "with its own event_id. Writer result: B's writes are conformant: the recovery takes 2 "
        "(TRZ-ENV-123), and E4 takes 3 by the increment from the recovery, a position that "
        "only an event of the replaced author A holds (TRZ-ENV-129). " + E3 + "Minor "
        "3: the recovery and E4 are members, and B is the author from 2; A's handoff and E3 "
        "are superseded (row 6); no fork.",
        continues, ab,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("c1", "r2", "e4"), "h2": "superseded", "e3": "superseded"},
                succ=[("c1", "commitment", "A", "B"), ("r2", "recovery", "B", None)],
                writer=[(2, ["TRZ-ENV-128"])]),
        writer=True)
    out.append(_ks_stream(
        "standalone-stream-succession-successor-writes-before-recovery",
        "The events of the successor continues, written in another order: B writes E4 at 3 "
        "before its recovery at 2. Writer result: when B writes E4, no recovery exists, so E4 "
        "is a re-emission under the position part and a reuse of the position (TRZ-ENV-051, "
        "TRZ-ENV-073); a later recovery does not excuse it. The recovery itself is conformant "
        "(TRZ-ENV-123). " + E3 + "Minor 3: the same reader result as the successor continues.",
        {"c1": commit_b, "h2": handoff_b2, "e3": ev("A", 3), "e4": ev("B", 3),
         "r2": recovery_b2}, ab,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("c1", "r2", "e4"), "h2": "superseded", "e3": "superseded"},
                succ=[("c1", "commitment", "A", "B"), ("r2", "recovery", "B", None)],
                writer=[(2, ["TRZ-ENV-128"]), (3, ["TRZ-ENV-051", "TRZ-ENV-073"])]),
        writer=True))
    out.append(_ks_stream(
        "standalone-stream-succession-successor-skips-position",
        "As the successor continues, but after its recovery at 2 B writes its next event at 4, "
        "not at 3. Writer result: TRZ-ENV-129 is broken: the successor continues at p+1 by the "
        "increment from the position of the recovery. " + E3 + "Minor 3: B's event at 4 is a "
        "member; A's "
        "event at 3 is superseded, so 3 is a gap.",
        {"c1": commit_b, "h2": handoff_b2, "e3": ev("A", 3), "r2": recovery_b2,
         "e4": ev("B", 4)}, ab,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("c1", "r2", "e4"), "h2": "superseded", "e3": "superseded"},
                succ=[("c1", "commitment", "A", "B"), ("r2", "recovery", "B", None)],
                gaps=[(1, [[3, 3]])], writer=[(2, ["TRZ-ENV-128"]), (4, ["TRZ-ENV-129"])]),
        writer=True))
    out.append(_ks_stream(
        "standalone-stream-succession-successor-writes-backward",
        "A committed to B at 1. B writes an admissible recovery at 3, then an ordinary event at "
        "the unused position 2. Writer result: TRZ-ENV-129 is broken: after the recovery at 3 "
        "the successor continues at 4, and a write before the recovery is no continuation; at "
        "2 the author is still A, so B breaks TRZ-ENV-127 and TRZ-ENV-128 too. "
        "Minor 3: the recovery at 3 is a member; at 2 the author is still A, so B's event is "
        "foreign; 2 is a gap.",
        {"c1": commit_b, "r3": ks("B", 3, frm="A", to="B", variant="R"), "b2": ev("B", 2)},
        ab,
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("c1", "r3"), "b2": "foreign"},
                succ=[("c1", "commitment", "A", "B"), ("r3", "recovery", "B", None)],
                gaps=[(1, [[2, 2]])],
                writer=[(2, ["TRZ-ENV-127", "TRZ-ENV-128", "TRZ-ENV-129"])]),
        writer=True))
    out.append(_ks_stream(
        "standalone-stream-succession-successor-writes-fresh-position-before-recovery",
        "The four events of the example of PROTOCOL.md Appendix B.4, written in another order: B writes its event "
        "at 4, a position that no one used, before its recovery at 3. Writer result: when B "
        "writes 4, the author at 4 is still A, so B, a new key without an admissible "
        "succession, breaks TRZ-ENV-127 and TRZ-ENV-128; the recovery written later does not "
        "excuse it. In the order of the example the same events are conformant (see "
        "standalone-stream-succession-example). Minor 3: the same reader result as the "
        "example.",
        {"c1": printed["c1"], "m2": printed["m2"], "m4": printed["m4"], "r3": printed["r3"]}, printed_actors,
        ks_want("conflict-detected", "authenticated/2", "A", members("c1", "m2", "r3", "m4"),
                succ=[("c1", "commitment", "A", "B"), ("r3", "recovery", "B", None)],
                writer=[(2, ["TRZ-ENV-127", "TRZ-ENV-128"])]),
        writer=True))
    out.append(_ks_stream(
        "standalone-stream-succession-successor-at-other-author-position",
        "As the successor continues, but position 3 also holds an event by X, an unrelated "
        "signer, written before B writes E4 at 3. Writer result: X's event and E4 are each a "
        "re-emission under the position part and a reuse of the position (TRZ-ENV-051, "
        "TRZ-ENV-073): TRZ-ENV-129 covers only a position that only the replaced author "
        "holds; X, a key that no succession admits, is not the author at 3 (TRZ-ENV-127, "
        "TRZ-ENV-128). " + E3 + "Minor 3: decided by the step at one position: E4 is a member and X's event is "
        "foreign.",
        {"c1": commit_b, "h2": handoff_b2, "e3": ev("A", 3), "x3": ev("X", 3),
         "r2": recovery_b2, "e4": ev("B", 3)},
        {"A": sa["A"], "B": sa["B"], "X": sa["X"]},
        ks_want("conflict-detected", "authenticated/2", "A",
                {**members("c1", "r2", "e4"), "h2": "superseded", "e3": "superseded",
                 "x3": "foreign"},
                succ=[("c1", "commitment", "A", "B"), ("r2", "recovery", "B", None)],
                writer=[(2, ["TRZ-ENV-128"]),
                        (3, ["TRZ-ENV-051", "TRZ-ENV-073", "TRZ-ENV-127", "TRZ-ENV-128"]),
                        (5, ["TRZ-ENV-051", "TRZ-ENV-073"])]),
        writer=True))
    return out


def ks_check_case(fid: str, description: str, event: dict, ctx: dict, want: str):
    import validate_fixtures as V
    report = V.check_report([event], None, None, ctx)
    _sa_check(fid, "writer verdicts", want, sa_verdicts(report))
    return fid, {"category": "standalone", "shape": "standalone-check",
                 "expected": "accept" if report["events"][0]["well_formed"] else "reject",
                 "description": description, "writer_context": ctx, "input": event,
                 "report": report}


def ks_carriage(fid: str, description: str, inner: dict, minor: int, *, reason=None,
                algs=None, signature=None) -> tuple[str, dict]:
    """A carriage vector of the TRZ-FAM-247 table: the inner event in a carrier
    at `minor`, judged by a broker that supports minors 2 and 3. `reason` and
    `signature` are written by hand."""
    import validate_fixtures as V
    carrier = sa_carrier(inner, schema_minor=minor)
    refusal = V.carrier_refusal(carrier, tuple(algs or KP.ALGS))
    _sa_check(fid, "reject_reason", reason, refusal[0] if refusal else None)
    outcome = {"inner_signature": V.carriage_inner_signature(carrier)}
    _sa_check(fid, "inner_signature", signature, outcome["inner_signature"])
    body = {"category": "standalone", "shape": "standalone-carriage",
            "expected": "reject" if reason else "accept", "description": description}
    if reason:
        body["reject_reason"] = reason
    if algs is not None:
        body["broker_supported_algs"] = algs
    body["input"] = carrier
    body["outcome"] = outcome
    return fid, body


def gen_succession_admission_vectors() -> list:
    """The catalog cases of the writer verdicts with key.succession, and the
    carriage table (TRZ-FAM-247) in both carrier minors, with the same
    inner bytes in both columns."""
    a, x = sa_actor("A"), key_form(ES256_ALTERNATE_SEED, "es256")
    succession = ks("A", 1, frm="A", nk="B", variant="C")
    checks = [
        ks_check_case("standalone-check-key-succession-writer-minor-2",
                      "A signed key.succession (a commitment of A to key_id(B)) and writer "
                      "schema_minor 2: membership fails with reserved_type_name, because the "
                      "catalog of minor 2 has no such type.",
                      succession, {"schema_minor": 2},
                      "standalone_rules=pass annotation=pass membership=fail:reserved_type_name "
                      f"| {_NO_INTENT} {_OF}"),
        ks_check_case("standalone-check-key-succession-writer-minor-3",
                      "The same bytes and writer schema_minor 3: membership passes.",
                      succession, {"schema_minor": 3},
                      f"standalone_rules=pass annotation=pass membership=pass | {_NO_INTENT} {_OF}"),
        ks_check_case("standalone-check-key-succession-no-writer-minor",
                      "The same bytes with no writer minor: an ad hoc check by a checker of "
                      "minor 3 uses its own catalog, so membership passes.",
                      succession, {},
                      f"standalone_rules=pass annotation=pass membership=pass | {_NO_INTENT} {_OF}"),
    ]
    # The inner events of the carriage table. Each is used in both columns.
    unsigned = {k: v for k, v in succession.items() if k != "sig"}
    ulid = ks("D", 1, frm="A", nk="B", variant="W", actor_id=KS_ULID_ACTOR)
    positionless = sa_sign({k: v for k, v in unsigned.items()
                            if k not in ("stream_id", "producer_seq")}, PRODUCER_SEED)
    es = {"schema": "trenza.event", "schema_major": 1, "event_id": sa_eid("X", "C", "S", 1),
          "type": "key.succession", "actor": {"id": x}, "stream_id": SA_STREAMS["S"],
          "producer_seq": 1, "payload": {"from": x, "next_key_id": sa_kid("B")}}
    es_signed = sa_sign(es, ES256_ALTERNATE_SEED, "es256")
    invalid = ks("A", 1, frm="A", nk="B", variant="C", sign="invalid")
    broken = {"schema": "trenza.event", "schema_major": 1, "event_id": sa_eid("A", "Z", "S", 1),
              "type": "key.succession", "actor": {"id": a}, "stream_id": SA_STREAMS["S"],
              "producer_seq": 1, "payload": {"from": a}}
    broken_valid = sa_sign(broken, PRODUCER_SEED)
    checks += [
        ks_check_case("standalone-check-key-succession-payload-broken-writer-minor-2",
                      "A signed key.succession whose payload has only from, and writer "
                      "schema_minor 2. The reader of minor 3 finds it malformed (TRZ-FAM-240, "
                      "level (a)). The writer verdicts use the catalog of minor 2, which has no "
                      "key.succession: the payload schema does not apply, so the standalone "
                      "rules pass, and membership fails with reserved_type_name.",
                      broken_valid, {"schema_minor": 2},
                      "standalone_rules=pass annotation=pass membership=fail:reserved_type_name "
                      f"| {_NO_INTENT} {_OF}"),
        ks_check_case("standalone-check-key-succession-payload-broken-writer-minor-3",
                      "The same bytes and writer schema_minor 3: the same reader result; the "
                      "writer's standalone rules fail with TRZ-FAM-240, and membership passes.",
                      broken_valid, {"schema_minor": 3},
                      "standalone_rules=fail:TRZ-FAM-240@TRZ-FAM-240 annotation=pass "
                      f"membership=pass | {_NO_INTENT} {_OF}"),
    ]
    broken_invalid = {**broken, "sig": sa_sign({**broken, "payload": {"from": a, "forged": True}},
                                               PRODUCER_SEED)["sig"]}
    broken_es = sa_sign({**es, "event_id": sa_eid("X", "Z", "S", 1), "payload": {"from": x}},
                        ES256_ALTERNATE_SEED, "es256")
    rows = [
        ("valid", "the payload schema is met; a key-form actor; a supported alg; the signature "
         "is valid", succession, None, None, None, "valid"),
        ("unsigned", "the payload schema is met; unsigned", unsigned, None, None, None,
         "unsigned"),
        ("ulid-actor", "the payload schema is met; a ULID actor whose sig the broker does not "
         "check (TRZ-FAM-231)", ulid, None, None, None, "unverifiable"),
        ("positionless", "the payload schema is met; no position (no stream_id and no "
         "producer_seq); a valid signature over its own core", positionless, None, None, None,
         "valid"),
        ("es256-alg-unsupported", "the payload schema is met; sig.alg es256, which the broker "
         "does not support", es_signed, "inner_alg_unsupported", "inner_alg_unsupported",
         ["ed25519"], "valid"),
        ("sig-invalid", "the payload schema is met; a supported alg; the signature is invalid",
         invalid, "inner_sig_invalid", "inner_sig_invalid", None, "invalid"),
        ("payload-broken", "the payload schema is broken (only from); a supported alg; the "
         "signature is valid; no inner schema_minor", broken_valid, None,
         "inner_event_malformed", None, None),
        ("payload-broken-sig-invalid", "the payload schema is broken; a supported alg; the "
         "signature is invalid", broken_invalid, "inner_sig_invalid", "inner_event_malformed",
         None, None),
        ("payload-broken-alg-unsupported", "the payload schema is broken; sig.alg es256, "
         "which the broker does not support", broken_es, "inner_alg_unsupported",
         "inner_event_malformed", ["ed25519"], None),
    ]
    carriages = []
    for name, what, inner, at2, at3, algs, signature in rows:
        for minor, reason in ((2, at2), (3, at3)):
            answer = reason or "accept"
            row = {"inner_alg_unsupported": "row 6", "inner_sig_invalid": "row 7",
                   "inner_event_malformed": {"payload-broken-sig-invalid": "row 5, before row 7",
                                             "payload-broken-alg-unsupported":
                                                 "row 5, before row 6"}.get(name, "row 5"),
                   None: None}[reason]
            minor_note = ("the catalog of minor 2 has no key.succession, so row 5 does not "
                          "check its payload: an unknown protocol type that the broker "
                          "preserves (TRZ-FAM-004)" if minor == 2 else
                          "row 5 checks the key.succession payload schema of the catalog of "
                          "minor 3")
            carriages.append(ks_carriage(
                f"standalone-carriage-key-succession-{name}-minor-{minor}",
                f"Carriage table (TRZ-FAM-247), carrier at schema_minor {minor}, for a broker that "
                f"supports minors 2 and 3. The inner key.succession: {what}. Row 5 uses the "
                f"catalog of the carrier's own schema_minor (TRZ-FAM-247): {minor_note}. "
                f"Answer: {answer}" + (f" ({row})." if row else "."),
                inner, minor, reason=reason, algs=algs, signature=signature))
    # The mixed minors (TRZ-FAM-247): the inner minor never selects the catalog.
    carriages.append(ks_carriage(
        "standalone-carriage-key-succession-inner-minor-3-in-minor-2-carrier",
        "The broken-payload inner key.succession with a valid signature, now with its own "
        "schema_minor 3, in a carrier at schema_minor 2: row 5 uses the catalog of the "
        "carrier's minor, never the inner minor (TRZ-FAM-247), so the answer is accept.",
        sa_sign({**broken, "schema_minor": 3}, PRODUCER_SEED), 2, signature=None))
    carriages.append(ks_carriage(
        "standalone-carriage-key-succession-inner-minor-2-in-minor-3-carrier",
        "The broken-payload inner key.succession with a valid signature and its own "
        "schema_minor 2, in a carrier at schema_minor 3: row 5 uses the catalog of the "
        "carrier's minor 3, so the answer is inner_event_malformed (row 5).",
        sa_sign({**broken, "schema_minor": 2}, PRODUCER_SEED), 3, reason="inner_event_malformed",
        signature=None))
    return checks + carriages


def gen_standalone_vectors() -> dict[str, dict]:
    ed_record = KP.key_record(KP.ED25519, KP.b64u_decode(pub_b64(PRODUCER_SEED)))
    broker_record = KP.key_record(KP.ED25519, KP.b64u_decode(pub_b64(BROKER_SEED)))
    tampered = dict(sa_example_1(), payload="Nightly backup failed.")
    # A well-formed es256 value under the ed25519 key_id: only the alg disagrees.
    alg_mismatch = sa_sign(sa_example_1(False), PRODUCER_SEED, alg="es256", key_id_seed=PRODUCER_SEED)
    kid_mismatch = sa_sign(sa_example_1(False), PRODUCER_SEED, key_id_seed=BROKER_SEED)
    external_fact = sa_fixture_input("event-schema-external-fact-valid")
    ack = sa_fixture_input("event-schema-ack-valid")
    dup_text = ('{"schema": "trenza.event", "schema_major": 1, "event_id": '
                '"01JB1A0D0P11CA7EMEMBER0000", "type": "com.example:door_opened", '
                '"type": "com.example:door_closed", "actor": {"id": "' + SA_OTHER_ACTOR + '"}}')
    events = [
        _sa_event("standalone-minimal-five-members-valid",
                  "The smallest standalone event: schema, schema_major, event_id, type and "
                  "actor.id only (PROTOCOL.md 4.8, TRZ-ENV-022). The type is an application "
                  "type, which defines no body, so the body is empty. A reader assumes "
                  "schema_minor 0, no kind, no position, application/json and priority 4. "
                  "The full-event rules refuse it, the standalone rules accept it, so it is "
                  "well-formed and read as a standalone event.",
                  sa_minimal(), effective=True),
        _sa_event("standalone-example-1-key-form-signed-valid",
                  "PROTOCOL.md Appendix B.1: a minimal event signed with the key that its key-form "
                  "actor.id embeds. The signed core is the whole event without sig "
                  "(TRZ-ENV-038). The reader verifies it with no lookup (TRZ-ENV-041): valid.",
                  sa_example_1()),
        _sa_event("standalone-example-3-unknown-application-type-valid",
                  "PROTOCOL.md Appendix B.3: the workflow step event. A reader that does not know the "
                  "application type still checks the envelope and the signature and does not "
                  "refuse the event (TRZ-FAM-189). stream_epoch is absent, so the position "
                  "is epoch 1, sequence 7; content_type is absent, so it is application/json.",
                  sa_example_3(), effective=True),
        _sa_event("standalone-es256-key-form-signed-valid",
                  "A status event signed with an es256 key whose key-form actor.id is "
                  "key:es256:<compressed point> (TRZ-ENV-041, PROTOCOL.md 17.2.4): valid.",
                  sa_es256()),
        _sa_event("standalone-key-form-alg-mismatch-rejected",
                  "A key-form ed25519 actor.id with sig.alg es256: sig.alg does not equal the "
                  "alg of the id, so the event is malformed (TRZ-ENV-042). No signature result "
                  "is established for an event that is not well-formed.",
                  alg_mismatch, violates=["TRZ-ENV-042"]),
        _sa_event("standalone-key-form-key-id-mismatch-rejected",
                  "A key-form actor.id whose sig.key_id names another key: sig.key_id is not "
                  "the content-derived key_id of the id's KeyRecord, so the event is malformed "
                  "(TRZ-ENV-042).",
                  kid_mismatch, violates=["TRZ-ENV-042"]),
        _sa_event("standalone-key-form-signature-invalid",
                  "PROTOCOL.md Appendix B.1 with its payload changed after signing. The event is "
                  "well-formed (level a), and its signature is invalid (level b, TRZ-ENV-054). "
                  "A carrier of it is refused with inner_sig_invalid.",
                  tampered),
        _sa_event("standalone-key-form-unsigned",
                  "PROTOCOL.md Appendix B.1 without sig. The result of level (b) is unsigned, which is "
                  "not a failure of the format (TRZ-ENV-055); the key-form actor is a claim "
                  "(TRZ-ENV-044).",
                  sa_example_1(False)),
        _sa_event("standalone-ulid-actor-signature-unverifiable",
                  "A signed event whose actor.id is a ULID. The reader holds no key for that "
                  "principal, so the signature is unverifiable, which is not invalid "
                  "(TRZ-ENV-041, TRZ-ENV-054). A broker does not check it in a carrier "
                  "(TRZ-FAM-231).",
                  sa_ulid_actor()),
        _sa_event("standalone-ulid-actor-signature-pinned-valid",
                  "The same event, read by a reader that holds the principal's pinned key from "
                  "elsewhere (pinned_keys): the signature is valid.",
                  sa_ulid_actor(), pinned={ACTOR: ed_record}),
        _sa_event("standalone-defaults-position-and-partial-context",
                  "An agent's event with a position and a partial context: producer_seq 1 is "
                  "the first event of a standalone stream (no stream.start), stream_epoch is "
                  "absent so it is 1, and every context member is optional (TRZ-ENV-024, "
                  "TRZ-ENV-025, TRZ-ENV-028).",
                  {"schema": "trenza.event", "schema_major": 1,
                   "event_id": "01JB1A0DEFA0175P05C0NTEXT0", "type": "progress",
                   "actor": {"kind": "agent", "id": key_form(PRODUCER_SEED)},
                   "context": {"harness": "claude"}, "stream_id": SA_STREAM, "producer_seq": 1,
                   "payload": {"fraction": 0.5}}, effective=True),
        _sa_event("standalone-missing-actor-id-rejected",
                  "actor without its member id: one of the five required members is missing "
                  "(TRZ-ENV-022).",
                  sa_minimal(actor={}), violates=["TRZ-ENV-022"]),
        _sa_event("standalone-stream-id-without-producer-seq-rejected",
                  "stream_id without producer_seq: the two come as a pair (TRZ-ENV-024).",
                  sa_minimal(stream_id=SA_STREAM), violates=["TRZ-ENV-024"]),
        _sa_event("standalone-stream-epoch-without-position-rejected",
                  "stream_epoch without stream_id and producer_seq (TRZ-ENV-025).",
                  sa_minimal(stream_epoch=2), violates=["TRZ-ENV-025"]),
        _sa_event("standalone-context-without-actor-kind-rejected",
                  "context without actor.kind: the member set of context is the table of a "
                  "kind, so context requires actor.kind (TRZ-ENV-028).",
                  sa_minimal(context={"host_id": HOST}), violates=["TRZ-ENV-028"]),
        _sa_event("standalone-context-bridge-only-member-rejected",
                  "A service context with the bridge-only member source_policy: the "
                  "bridge-only members are absent from a standalone event (TRZ-ENV-028).",
                  sa_minimal(actor={"kind": "service", "id": SA_OTHER_ACTOR},
                             context={"service": "door-hub", "source_policy": "hooks"}),
                  violates=["TRZ-ENV-028"]),
        _sa_event("standalone-context-empty-label-rejected",
                  "An agent context with harness \"\": every context member is optional in a "
                  "standalone event, and a present member keeps its value rule; harness is a "
                  "non-empty string (TRZ-FAM-019, TRZ-ENV-028).",
                  sa_minimal(actor={"kind": "agent", "id": SA_OTHER_ACTOR},
                             context={"harness": ""}), violates=["TRZ-ENV-028"]),
        _sa_event("standalone-payload-and-attachment-rejected",
                  "Both payload and attachment: a standalone event carries at most one "
                  "(TRZ-ENV-030).",
                  sa_minimal(payload={"door": "front"},
                             attachment={"digest": {"alg": "sha-256", "value": "q" * 43},
                                         "byte_length": 2048, "media_type": "image/jpeg"}),
                  violates=["TRZ-ENV-030"]),
        _sa_event("standalone-broker-annotation-rejected",
                  "A standalone event with broker_time: a standalone writer never writes a "
                  "broker or receiver annotation (TRZ-ENV-031). A carrier of it is refused "
                  "with inner_event_annotated.",
                  sa_minimal(broker_time="2026-12-02T21:20:00.180Z"), violates=["TRZ-ENV-031"]),
        _sa_event("standalone-actor-id-not-ulid-nor-key-form-rejected",
                  "actor.id key:ed25519:AAAA: the embedded public key is not a 32-byte ed25519 "
                  "key, so the id is neither a ULID nor a key-form id (TRZ-ENV-041).",
                  sa_minimal(actor={"id": "key:ed25519:AAAA"}), violates=["TRZ-ENV-041"]),
        _sa_event("standalone-application-type-invalid-rejected",
                  "type wf:step.accepted contains ':' and its namespace has one label: "
                  "application_type_invalid (TRZ-FAM-181).",
                  sa_minimal(type="wf:step.accepted"), violates=["TRZ-FAM-181"]),
        _sa_event("standalone-exchange-only-type-rejected",
                  "A minimal presence event: presence is exchange-only, so a standalone writer "
                  "never writes it (TRZ-FAM-194). It is not a full event either. A carrier of it "
                  "is refused with inner_event_exchange_only.",
                  sa_minimal(type="presence", payload={"state": "online"}),
                  violates=["TRZ-FAM-194"]),
        _sa_event("standalone-duplicate-member-rejected",
                  "The member name type occurs twice: a repeated member name is outside the "
                  "closed JSON domain (TRZ-FAM-017, json_domain_violation), so neither rule set "
                  "passes.",
                  None, text=dup_text, violates=["TRZ-FAM-017"]),
        _sa_event("standalone-type-not-allowed-for-claimed-kind-rejected",
                  "A runtime.revision with the claimed actor.kind human: when actor.kind is "
                  "present, the allowed types per kind apply as a shape check, and "
                  "runtime.revision is for agents only (TRZ-ENV-023).",
                  sa_minimal(type="runtime.revision", actor={"kind": "human", "id": SA_OTHER_ACTOR},
                             payload={"revision_id": REV, "vendor": "anthropic",
                                      "model": "claude"}),
                  violates=["TRZ-ENV-023"]),
        _sa_event("standalone-format-type-payload-schema-rejected",
                  "A status event whose payload has no text: the payload schema of a format "
                  "type applies unchanged in a standalone event (TRZ-FAM-196).",
                  sa_minimal(type="status", payload={}), violates=["TRZ-FAM-196"]),
        _sa_event("standalone-format-type-payload-member-type-rejected",
                  "A status event whose payload text is an object: the payload schema of a "
                  "format type fixes the type of each member, and status.text is a string "
                  "(TRZ-FAM-053, TRZ-FAM-196).",
                  sa_minimal(type="status", payload={"text": {}}), violates=["TRZ-FAM-196"]),
        _sa_event("standalone-runtime-revision-id-not-ulid-rejected",
                  "A runtime.revision whose revision_id is not a ULID (TRZ-FAM-080, "
                  "TRZ-FAM-196).",
                  sa_minimal(type="runtime.revision",
                             payload={"revision_id": "rev-1", "vendor": "anthropic",
                                      "model": "claude"}), violates=["TRZ-FAM-196"]),
        _sa_event("standalone-correlation-id-not-string-rejected",
                  "correlation_id is the number 42: the optional members keep their shape in a "
                  "standalone event, and correlation_id is a string (PROTOCOL.md 4.3, "
                  "TRZ-ENV-029).",
                  sa_minimal(correlation_id=42), violates=["TRZ-ENV-029"]),
        _sa_event("standalone-ext-not-object-rejected",
                  "ext is an array: ext is an object (PROTOCOL.md 4.3, TRZ-ENV-029).",
                  sa_minimal(ext=[]), violates=["TRZ-ENV-029"]),
        _sa_event("standalone-ext-any-key-valid",
                  "ext keyed by the application's namespace and by a name that is not a "
                  "namespace: a reader does not refuse an ext key (TRZ-FAM-191, TRZ-FAM-192).",
                  sa_minimal(ext={"com.example": {"zone": "lobby"}, "note": "manual"})),
        _sa_event("standalone-versioned-application-type-valid",
                  "An application type with a version suffix in the writer form: "
                  "com.example:sensor.v2, base name com.example:sensor, version 2 "
                  "(TRZ-FAM-236, TRZ-FAM-237). A reader of every minor accepts it "
                  "(TRZ-FAM-239). The writer row selects it, so a writer claim of minor 3 "
                  "with declared namespaces writes <namespace>:sensor.v2 and the harness "
                  "grades the version suffix of the bytes that write returns.",
                  sa_minimal(event_id="01JB1A0VERS10N2SENS0R0V2AA", type="com.example:sensor.v2")),
        _sa_event("standalone-format-type-empty-body-rejected",
                  "A message with no body: the empty body of TRZ-ENV-030 is open to a type that "
                  "defines no body, and the message row requires a body (TRZ-FAM-033, "
                  "TRZ-FAM-196).",
                  sa_minimal(type="message"), violates=["TRZ-FAM-196"]),
        _sa_event("standalone-reader-full-external-fact",
                  "A valid external.fact taken from a broker's log, with the bridge-only context "
                  "members. It fails the standalone rules (an exchange-only type, bridge-only "
                  "members) and passes the full-event rules, so a reader reads it as a full "
                  "event outside the exchange layer (TRZ-ENV-033, TRZ-ENV-034). A standalone "
                  "writer never writes it, and a carrier of it is refused with "
                  "inner_event_exchange_only.",
                  external_fact, violates=["TRZ-ENV-028", "TRZ-FAM-194"]),
        _sa_event("standalone-reader-full-ack",
                  "A valid ack: well-formed for a reader under the full-event rules, refused as "
                  "a standalone writer's output (exchange_only_type, TRZ-FAM-194) and as a "
                  "carrier's inner event (inner_event_exchange_only).",
                  ack, violates=["TRZ-FAM-194"]),
        _sa_event("standalone-reader-full-event-from-broker-log",
                  "A full message taken from a broker's log, with broker annotations. The reader "
                  "ignores the annotations (TRZ-ENV-035): the producer signature verifies with "
                  "the pinned key over the core without them. The annotations fail the "
                  "standalone rules (TRZ-ENV-031), so a carrier of it is refused with "
                  "inner_event_annotated.",
                  sa_federated_message(), pinned={ACTOR: ed_record}, violates=["TRZ-ENV-031"]),
        _sa_event("standalone-reader-full-message-passes-both",
                  "A full message without annotations passes both rule sets; a reader reads it "
                  "as a standalone event, and a carrier may carry it.",
                  base_event()),
    ]
    streams = [
        _sa_stream("standalone-stream-ordered-no-gap",
                   "Four events of one standalone stream held in storage order 2, 1, (2, 1), 3. "
                   "The order is (stream_epoch, producer_seq) only (TRZ-ENV-051, TRZ-ENV-053): "
                   "1, 2, 3 of epoch 1, then 1 of epoch 2. No gap and no conflict.",
                   [_sa_stream_event(2), _sa_stream_event(1, step="plan"),
                    _sa_stream_event(1, epoch=2, step="retry"), _sa_stream_event(3, step="test")]),
        _sa_stream("standalone-stream-gap-detected",
                   "Positions 1, 2 and 4 of epoch 1: position 3 is a gap (TRZ-ENV-056).",
                   [_sa_stream_event(1), _sa_stream_event(2, step="test"),
                    _sa_stream_event(4, step="ship")]),
        _sa_stream("standalone-stream-partial-hold-no-gap",
                   "The reader holds positions 5, 6 and 7 only. It checks only the part it holds "
                   "(TRZ-ENV-058): positions 1 to 4 are not a gap.",
                   [_sa_stream_event(5), _sa_stream_event(6, step="test"),
                    _sa_stream_event(7, step="ship")]),
        _sa_stream("standalone-stream-position-conflict",
                   "Two different signed cores at position 2 of epoch 1 (TRZ-ENV-057).",
                   [_sa_stream_event(1), _sa_stream_event(2, step="test"),
                    _sa_stream_event(2, step="ship", event_id="01JB1B0C0NF1CTP0S1T10N0000")]),
        _sa_stream("standalone-stream-event-id-conflict",
                   "Two events without a position under one event_id with different signed "
                   "cores (TRZ-ENV-057).",
                   [sa_minimal(payload={"door": "front"}), sa_minimal(payload={"door": "back"})]),
        _sa_stream("standalone-stream-actor-conflict",
                   "Two actor.id values in one stream: a standalone stream has one author "
                   "(TRZ-ENV-046, TRZ-ENV-057).",
                   [_sa_stream_event(1), _sa_stream_event(2, actor=SA_OTHER_ACTOR, step="test")]),
        _sa_stream("standalone-stream-duplicate-is-not-conflict",
                   "The same event held twice has one signed core: it is not a conflict "
                   "(TRZ-ENV-057).",
                   [_sa_stream_event(1), _sa_stream_event(1), _sa_stream_event(2, step="test")]),
    ]
    carriages = [
        _sa_carriage("standalone-carriage-example-2-inner-signature-verifies",
                     "PROTOCOL.md Appendix B.2: an enrolled service carries the event of B.1 verbatim. The "
                     "inner signature verifies after carriage with the same value as in the "
                     "standalone form (TRZ-ENV-039). The carrier's own sig verifies with the "
                     "carrier's key over the carrier's core and attests carriage, not "
                     "authorship (TRZ-ENV-040).",
                     sa_carrier(sa_example_1(), signed=True),
                     form="standalone-example-1-key-form-signed-valid", carrier_key=broker_record),
        _sa_carriage("standalone-carriage-es256-inner-signature-verifies",
                     "A broker that verifies es256 carries an es256-signed inner event: the inner "
                     "signature verifies after carriage (TRZ-FAM-229).",
                     sa_carrier(sa_es256()), form="standalone-es256-key-form-signed-valid"),
        _sa_carriage("standalone-carriage-es256-inner-alg-unsupported",
                     "A broker that verifies ed25519 only: the es256 inner key-form signature is "
                     "refused at row 6 with inner_alg_unsupported, a permanent Phase B refusal, "
                     "never the Phase A code alg_unsupported (TRZ-FAM-230, TRZ-FAM-233).",
                     sa_carrier(sa_es256()), reason="inner_alg_unsupported", algs=["ed25519"]),
        _sa_carriage("standalone-carriage-inner-sig-invalid",
                     "The inner key-form signature does not verify: inner_sig_invalid "
                     "(TRZ-FAM-229). The same signature is invalid in the standalone form.",
                     sa_carrier(tampered), reason="inner_sig_invalid",
                     form="standalone-key-form-signature-invalid"),
        _sa_carriage("standalone-carriage-inner-key-id-mismatch",
                     "The inner sig.key_id does not agree with the key-form actor.id: the inner "
                     "event fails the standalone rules at row 5 (inner_event_malformed, "
                     "TRZ-FAM-228) before any signature is verified.",
                     sa_carrier(kid_mismatch), reason="inner_event_malformed"),
        _sa_carriage("standalone-carriage-ulid-inner-signature-not-checked",
                     "A ULID inner actor with a sig: the broker holds no key for it and does not "
                     "refuse the carrier because of the inner sig (TRZ-FAM-231); a reader finds "
                     "it unverifiable.",
                     sa_carrier(sa_ulid_actor()),
                     form="standalone-ulid-actor-signature-unverifiable"),
        _sa_carriage("standalone-carriage-application-type-inner",
                     "The inner event has an application type (PROTOCOL.md Appendix B.3). The broker "
                     "does not refuse it for its type (TRZ-FAM-232).",
                     sa_carrier(sa_example_3()),
                     form="standalone-example-3-unknown-application-type-valid"),
        _sa_carriage("standalone-carriage-requires-minor",
                     "A carrier at schema_minor 1: carrier_requires_minor (row 1, TRZ-FAM-224).",
                     sa_carrier(sa_example_1(), schema_minor=1), reason="carrier_requires_minor"),
        _sa_carriage("standalone-carriage-no-body",
                     "A carrier with no body: the payload rule replaces the body rule for a "
                     "carrier, so the refusal is carrier_payload_invalid (row 2, TRZ-FAM-214, "
                     "TRZ-FAM-225).",
                     sa_carrier(None, payload=None), reason="carrier_payload_invalid"),
        _sa_carriage("standalone-carriage-inner-annotated",
                     "The inner event is a full event taken from a broker's log, with broker "
                     "annotations: inner_event_annotated (row 3, TRZ-FAM-226).",
                     sa_carrier(sa_federated_message()), reason="inner_event_annotated"),
        _sa_carriage("standalone-carriage-inner-ack-refused",
                     "A valid ack as the inner event: inner_event_exchange_only (row 4, "
                     "TRZ-FAM-227).",
                     sa_carrier(ack), reason="inner_event_exchange_only"),
        _sa_carriage("standalone-carriage-inner-external-fact-refused",
                     "A valid external.fact as the inner event: inner_event_exchange_only "
                     "(row 4, TRZ-FAM-227).",
                     sa_carrier(external_fact), reason="inner_event_exchange_only"),
    ]
    return dict(events + streams + carriages + gen_minor3_vectors() + gen_succession_vectors()
                + gen_succession_admission_vectors() + list(gen_carried_vectors().items())
                + list(gen_retention_vectors().items()))


# --- Carried inner events (PROTOCOL.md §4.8 TRZ-ENV-066, worked cases "Two
# carriers of the same inner event" and "Two carriers of different inner
# events under one inner event_id"; event-schemas.md TRZ-FAM-220) -------
# What each fixture is written to show, stated by hand: per claimed minor, the
# number of `carried` entries, the sorted copy lists of the entries and, at
# minor 2, the `conflict` of each entry.
SA_CARRIED_WANT = {
    "standalone-carried-same-inner-core-twice": {
        3: {"copies": [[0, 1]]},
        2: {"copies": [[0, 1]], "conflict": [False]}},
    "standalone-carried-two-inner-cores-one-event-id": {
        3: {"copies": [[0], [1]]},
        2: {"copies": [[0, 1]], "conflict": [True]}},
}
SA_SECOND_CARRIER = {"event_id": "01JB0S5D7F9G1H3J5K7M9N1P3R", "producer_seq": 13}


def _sa_carried(fid: str, description: str, events: list) -> tuple[str, dict]:
    import validate_fixtures as V
    body = {"category": "standalone", "shape": "standalone-carried", "expected": "accept",
            "description": description, "events": events}
    for member, minor in (("report", 3), ("outcome", 2)):
        whole = V.expected_report(events, minor)
        carried = whole["carried"]
        want = SA_CARRIED_WANT[fid][minor]
        _sa_check(fid, f"carried copies (minor {minor})", want["copies"],
                  sorted(e["copies"] for e in carried))
        if "conflict" in want:
            _sa_check(fid, "carried conflict (minor 2)", want["conflict"],
                      [e["conflict"] for e in carried])
            # The two carriers are positions 12 and 13 of one carrier stream:
            # no gap and no conflict of the carriers themselves.
            _sa_check(fid, "carrier level (c) (minor 2)", ([], []),
                      (whole["gaps"], whole["conflicts"]))
        body[member] = whole
    body = {k: body[k] for k in ("category", "shape", "expected", "description", "events",
                                 "outcome", "report")}
    return fid, body


def gen_carried_vectors() -> dict[str, dict]:
    finished = sa_example_1()
    failed = sa_sign({**sa_example_1(False), "payload": "Nightly backup failed."}, PRODUCER_SEED)
    return dict([
        _sa_carried("standalone-carried-same-inner-core-twice",
                    "PROTOCOL.md 4.8 worked case 'Two carriers of the same inner event': two "
                    "carriers, each with its own carrier event_id and position, hold the same "
                    "inner canonical core (PROTOCOL.md Appendix B.1). Minor 3: one inner event with "
                    "two copies (TRZ-ENV-066). Minor 2: one inner event, deduplicated by its "
                    "inner event_id, and no conflict (TRZ-FAM-220).",
                    [sa_carrier(finished), sa_carrier(finished, **SA_SECOND_CARRIER)]),
        _sa_carried("standalone-carried-two-inner-cores-one-event-id",
                    "PROTOCOL.md 4.8 worked case 'Two carriers of different inner events under "
                    "one inner event_id': the second carrier holds an inner event with the same "
                    "event_id and another payload, signed by the same key. Minor 3: two inner "
                    "events, one copy each (TRZ-ENV-066); a reader that groups them by the inner "
                    "event_id fails. Minor 2: one inner event, deduplicated by its inner "
                    "event_id, and a conflict, because the two inner cores differ (TRZ-FAM-220; "
                    "TRZ-ENV-064 keeps the minor-3 rule out of minor 2).",
                    [sa_carrier(finished), sa_carrier(failed, **SA_SECOND_CARRIER)]),
    ])


# --- Retention by a storing reader (PROTOCOL.md TRZ-CNF-016; conformance.md
# procedure `store`) -------------------------------------------
# Stated by hand: the events of the example of PROTOCOL.md Appendix B.4, two of them key.succession
# events, which the catalog of minor 2 does not hold (TRZ-FAM-004).
SA_RETENTION_WANT = {"standalone-retention-key-succession-minor-2": {
    "events": 4, "unknown": 2, "conflicts": ["actor"], "gaps": 0}}


def gen_retention_vectors() -> dict[str, dict]:
    import validate_fixtures as V
    fid = "standalone-retention-key-succession-minor-2"
    printed = ks_printed_example()
    events = [printed[k] for k in ("c1", "m2", "r3", "m4")]
    _sa_check(fid, "(events, unknown types at minor 2)", SA_RETENTION_WANT[fid],
              {"events": len(events),
               "unknown": sum(V.type_class(e["type"], 2) == "unknown-protocol" for e in events),
               "conflicts": [c["kind"] for c in V.standalone_stream_outcome(events)["conflicts"]],
               "gaps": len(V.standalone_stream_outcome(events)["gaps"])})
    return {fid: {
        "category": "standalone", "shape": "standalone-retention", "expected": "accept",
        "description": "The four signed events of the example of PROTOCOL.md Appendix B.4: A's commitment at 1, "
                       "A's message at 2, B's recovery at 3 and B's message at 4. A reader of "
                       "minor 2 reads the two key.succession events as an unknown protocol type "
                       "and preserves them (TRZ-FAM-004, TRZ-VER-002). A reader claim with "
                       "retains: true stores the events (call 1) and returns them with no event "
                       "in the request (call 2); the JCS bytes of each stored event, sig "
                       "included, equal the bytes sent (TRZ-CNF-016). A reader that loses a "
                       "payload or a sig fails.",
        "events": events, "outcome": V.expected_report(events, 2)}}


def all_vectors() -> dict[str, dict]:
    return {**gen_vectors(), **gen_profile_vectors(), **gen_federation_vector(),
            **gen_standalone_vectors()}


def cmd_generate() -> int:
    for fid, body in all_vectors().items():
        out = {"id": fid, **body}
        (FIXDIR / f"{fid}.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {fid}.json")
    return 0


def check_profile_vector(name: str, d: dict, errors: list[str], stdout) -> None:
    """A §17.2.4 profile vector: run the closed profile over the vector's
    `KeyRecord` (and its signature, when it carries an event) and require the
    outcome to be EXACTLY what the vector declares — an accept with no problem
    at all, or a reject whose single problem carries the declared
    `reject_reason`. A vector cannot claim a rule it does not break."""
    record = d["key_record"]
    supported = d.get("supported_algs", list(KP.ALGS))
    event = d.get("input")
    if event is not None:
        if d.get("signed_core_excludes") != sorted(EXCLUDE):
            errors.append(f"{name}: signed_core_excludes does not match EXCLUDE {sorted(EXCLUDE)}")
        problems = KP.signature_problems(record, event.get("sig"),
                                         canonical(producer_core(event)), supported)
    else:
        problems = KP.key_problems(record, supported)
    codes = [code for code, _ in problems]
    for code in codes:
        if code not in KP.SIG_REJECT_REASONS:
            errors.append(f"{name}: profile produced {code!r}, which is not a declared reject reason")
    if d["expected"] == "accept":
        if codes:
            errors.append(f"{name}: an accept vector must raise no profile problem, got {codes}")
        # An accepted signature must ALSO verify with the `cryptography` library,
        # not only with the stdlib verifier in tools/key_profiles.py.
        if event is not None and not verify_alg(record["alg"], record["public_key"],
                                                event["sig"]["value"],
                                                canonical(producer_core(event))):
            errors.append(f"{name}: the library verification of an accept vector failed")
    elif codes != [d.get("reject_reason")]:
        errors.append(f"{name}: expected exactly one profile problem "
                      f"[{d.get('reject_reason')!r}], got {codes}")
    # The key_id round-trip vector states its own derivation; recompute it.
    derivation = d.get("key_id_derivation")
    if isinstance(derivation, dict):
        jcs_bytes = KP.key_record_jcs(record["alg"], record["public_key"])
        digest = hashlib.sha256(jcs_bytes)
        for label, want, got in (("jcs", derivation.get("jcs"), jcs_bytes.decode("ascii")),
                                 ("sha256", derivation.get("sha256"), digest.hexdigest()),
                                 ("key_id", derivation.get("key_id"), b64u(digest.digest())),
                                 ("record key_id", record["key_id"], b64u(digest.digest()))):
            if want != got:
                errors.append(f"{name}: key_id_derivation {label}={want!r}, recomputed {got!r}")
    print(f"==> {name}: profile problems={codes or 'none'} "
          f"(expected {d.get('reject_reason') or 'accept'})", file=stdout)


def check_core_vector(name: str, d: dict, sigs: dict[str, str], errors: list[str], stdout) -> None:
    """A §4.7 core-scope vector: the producer signature over the JCS
    producer-signed core, and — in the federated form — the broker's
    `core_digest` attestation."""
    ev = d["input"]
    if d.get("signed_core_excludes") != sorted(EXCLUDE):
        errors.append(f"{name}: signed_core_excludes does not match EXCLUDE {sorted(EXCLUDE)}")
    core = canonical(producer_core(ev))
    reason = d.get("reject_reason")
    ok = None
    if "sig" in ev:
        ok = verify(d["public_key"]["value"], ev["sig"]["value"], core)
        # A producer signature must verify unless the vector is precisely the
        # `producer_signature_invalid` case.
        want = reason != "producer_signature_invalid"
        if ok != want:
            errors.append(f"{name}: producer sig verify={ok}, expected {want}")
        sigs[d["id"]] = ev["sig"]["value"]
    if "broker_sig" in ev:
        digest_matches = ev.get("core_digest") == core_digest(ev)
        if reason == "core_digest_mismatch":
            if digest_matches:
                errors.append(f"{name}: a core_digest_mismatch vector must NOT reproduce the "
                              "attested digest from the received core")
        elif not digest_matches:
            errors.append(f"{name}: core_digest does not equal sha256(JCS(producer core))")
        # `broker_sig` itself always verifies: it is what makes the mismatch
        # attributable to the core rather than to the broker's attestation.
        if not verify(d["broker_public_key"]["value"], ev["broker_sig"]["value"],
                      broker_message(ev)):
            errors.append(f"{name}: broker_sig failed to verify")
    print(f"==> {name}: producer verify={ok} (reject_reason={reason or 'none'})", file=stdout)


def _library_result(event, record) -> str:
    """The `cryptography` library's verdict on an event's signature with a
    KeyRecord: the second implementation of level (b)."""
    sig = event.get("sig")
    core = canonical({k: v for k, v in event.items() if k != "sig" and k not in EXCLUDE})
    if not isinstance(sig, dict) or sig.get("key_id") != record["key_id"] \
            or sig.get("alg") != record["alg"]:
        return "invalid"
    return "valid" if verify_alg(record["alg"], record["public_key"], sig["value"], core) \
        else "invalid"


def _key_form_record(actor_id):
    if not (isinstance(actor_id, str) and actor_id.startswith("key:")):
        return None
    parts = actor_id.split(":")
    if len(parts) != 3 or parts[1] not in KP.ALGS:
        return None
    return {"alg": parts[1], "public_key": parts[2], "key_id": KP.key_id_of(parts[1], parts[2])}


def check_standalone_vectors(errors: list[str], stdout) -> None:
    """The standalone category: every committed `standalone-*` fixture is
    exactly what the generator writes from the seeds, and every signature
    result it states (valid or invalid) agrees with the library verifier.
    Signatures whose key is not available state `unverifiable`, which needs no
    verifier."""
    want = gen_standalone_vectors()
    seen = set()
    for f in sorted(FIXDIR.glob(f"{STANDALONE_PREFIX}*.json")):
        fid = f.stem
        seen.add(fid)
        d = json.loads(f.read_text(encoding="utf-8"))
        if fid not in want:
            errors.append(f"{f.name}: no generator for this standalone fixture")
            continue
        if d != {"id": fid, **want[fid]}:
            errors.append(f"{f.name}: differs from the generator; run "
                          "tools/signature_vectors.py generate")
        checked = []
        if d.get("shape") == "standalone-event" and "input" in d:
            event = d["input"]
            stated = d["outcome"]["signature"]
            actor_id = event.get("actor", {}).get("id") if isinstance(event.get("actor"), dict) \
                else None
            record = _key_form_record(actor_id) or (d.get("pinned_keys") or {}).get(actor_id)
            if stated in ("valid", "invalid") and record is not None:
                checked.append(("signature", stated, _library_result(event, record)))
        # The per-copy results of a check report of minor 3 (TRZ-ENV-067).
        held = d.get("events") if d.get("shape") == "standalone-stream" else \
            [d.get("input")] if d.get("shape") == "standalone-check" else []
        for index, event in enumerate(held):
            stated = d["report"]["events"][index]["signature"]
            actor_id = event.get("actor", {}).get("id")
            record = _key_form_record(actor_id) or (d.get("pinned_keys") or {}).get(actor_id)
            if stated in ("valid", "invalid") and record is not None:
                checked.append((f"copy {index} signature", stated,
                                _library_result(event, record)))
        if d.get("shape") == "standalone-carriage":
            carrier = d["input"]
            inner = carrier.get("payload")
            stated = d["outcome"]["inner_signature"]
            record = _key_form_record(inner.get("actor", {}).get("id")) \
                if isinstance(inner, dict) and isinstance(inner.get("actor"), dict) else None
            if stated in ("valid", "invalid") and record is not None:
                checked.append(("inner signature", stated, _library_result(inner, record)))
            if "carrier_key" in d:
                checked.append(("carrier signature", d["outcome"]["carrier_signature"],
                                _library_result(carrier, d["carrier_key"])))
        for label, stated, library in checked:
            if stated != library:
                errors.append(f"{f.name}: the {label} is stated {stated!r}, the library "
                              f"verifier says {library!r}")
        print(f"==> {f.name}: {', '.join(f'{l}={r}' for l, _, r in checked) or 'no signature'}",
              file=stdout)
    for fid in sorted(set(want) - seen):
        errors.append(f"{fid}.json is missing; run tools/signature_vectors.py generate")


def cmd_verify(stdout, stderr) -> int:
    errors: list[str] = []
    files = sorted(FIXDIR.glob("sig-*.json"))
    if not files:
        print("no sig-* vectors found", file=stderr)
        return 1
    sigs: dict[str, str] = {}
    seen_reasons: set[str] = set()
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("reject_reason"):
            seen_reasons.add(d["reject_reason"])
        if "key_record" in d:
            check_profile_vector(f.name, d, errors, stdout)
        else:
            check_core_vector(f.name, d, sigs, errors, stdout)
    # Cross-check: queued and federated forms carry the identical producer signature.
    q, fed = sigs.get("sig-producer-core-verifies-queued"), sigs.get("sig-producer-core-verifies-after-federation")
    if q and fed and q != fed:
        errors.append("queued and federated forms do not share the same producer signature")
    # Coverage: the closed reject vocabulary of §17.2.4 has a vector per code.
    for missing in sorted(set(KP.SIG_REJECT_REASONS) - seen_reasons):
        errors.append(f"no sig-* vector exercises the reject reason {missing!r}")
    check_standalone_vectors(errors, stdout)
    errors.extend(enrollment_vectors().cmd_verify(stdout))
    for e in errors:
        print("SIGNATURE ERROR: " + e, file=stderr)
    if errors:
        print(f"\n{len(errors)} signature-vector problem(s).", file=stderr)
        return 1
    print("\nAll signature vectors verified.", file=stdout)
    return 0


def enrollment_vectors():
    """The enrollment-transcript generator/verifier, imported lazily so the two
    modules can import each other's helpers without an import cycle."""
    import enrollment_vectors as EV
    return EV


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "generate":
        rc = cmd_generate()
        return rc or enrollment_vectors().cmd_generate()
    return cmd_verify(sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())

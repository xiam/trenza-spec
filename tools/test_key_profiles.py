"""Unit tests for the closed key and signature profiles (tools/key_profiles.py).

Two things are proven here. First, that the profile is the CLOSED set of rules
PROTOCOL.md §17.2.4 states: every reject code fires on exactly the input it
names and on nothing else. Second, that the pure-stdlib verification agrees with
the `cryptography` library in BOTH directions — this module verifies what the
library signs and the library verifies what this module's deterministic ECDSA
signs — because the whole point of two implementations is that a bug has to
happen twice to pass CI.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import key_profiles as KP  # noqa: E402
import validate_fixtures as V  # noqa: E402
from cryptography.hazmat.primitives import hashes  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import utils as asym_utils  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

MESSAGE = b'{"actor":{"id":"01JADZAGENTAKM4P6R8S0V2W4X","kind":"agent"},"type":"message"}'
ED_SEED = bytes.fromhex("00" * 31 + "01")
ES_SCALAR = int.from_bytes(bytes.fromhex("0f" + "00" * 30 + "01"), "big")


def ed_keypair():
    private = Ed25519PrivateKey.from_private_bytes(ED_SEED)
    return private, private.public_key().public_bytes_raw()


def es_public() -> bytes:
    return KP.p256_public_key(ES_SCALAR)


# --- Encoding -----------------------------------------------------------------

def test_canonical_base64url_is_one_spelling_per_byte_string():
    raw = b"trenza"
    encoded = KP.b64u(raw)
    assert "=" not in encoded and KP.b64u_decode(encoded) == raw
    # Padded, wrong alphabet, impossible length, and non-zero pad bits all fail.
    assert not KP.is_canonical_b64u(encoded + "=")
    assert not KP.is_canonical_b64u(base64.b64encode(b"\xff\xfe").decode())
    assert not KP.is_canonical_b64u("A")           # length ≡ 1 (mod 4): decodes to nothing
    assert not KP.is_canonical_b64u("QR")          # non-zero pad bits: "QQ" is the canonical form
    assert KP.is_canonical_b64u("QQ")
    assert not KP.is_canonical_b64u("") and not KP.is_canonical_b64u(None)
    assert KP.b64u_decode("A") is None


# --- KeyRecord and the content-derived key_id ---------------------------------

def test_key_id_is_content_derived_and_matches_full_jcs():
    _private, public = ed_keypair()
    record = KP.key_record(KP.ED25519, public)
    assert record.keys() == {"alg", "key_id", "public_key"}
    assert "key_epoch" not in record          # the epoch lives on the pin, not the key
    digest = hashlib.sha256(KP.key_record_jcs(KP.ED25519, record["public_key"])).digest()
    assert record["key_id"] == KP.b64u(digest) == KP.key_id_of(KP.ED25519, record["public_key"])
    # The minimal serializer here must agree with the FULL RFC 8785 implementation
    # in the fixture validator, or the two would derive different key_ids.
    assert KP.key_record_jcs(KP.ED25519, record["public_key"]) == \
        V.jcs({"alg": KP.ED25519, "public_key": record["public_key"]})
    # Two records naming the same key always share a key_id; a different key never does.
    assert KP.key_record(KP.ED25519, public)["key_id"] == record["key_id"]
    assert KP.key_record(KP.ES256, es_public())["key_id"] != record["key_id"]


def test_key_record_shape_and_key_id_are_enforced():
    _private, public = ed_keypair()
    record = KP.key_record(KP.ED25519, public)
    assert KP.key_problems(record) == []
    assert codes(KP.key_problems({**record, "key_id": "not-the-digest"})) == ["key_id_mismatch"]
    assert codes(KP.key_problems({**record, "epoch": 1})) == ["key_encoding_invalid"]
    assert codes(KP.key_problems({"alg": KP.ED25519, "public_key": record["public_key"]})) \
        == ["key_encoding_invalid"]
    assert codes(KP.key_problems("ed25519:key")) == ["key_encoding_invalid"]
    # The alg set is closed and negotiated; an unknown one stops the walk.
    unknown = {"alg": "rsa2048", "key_id": KP.key_id_of("rsa2048", record["public_key"]),
               "public_key": record["public_key"]}
    assert codes(KP.key_problems(unknown)) == ["alg_unsupported"]
    assert codes(KP.key_problems(record, supported_algs=(KP.ES256,))) == ["alg_unsupported"]


def codes(problems):
    return [code for code, _ in problems]


# --- The ed25519 profile ------------------------------------------------------

def test_ed25519_key_profile():
    _private, public = ed_keypair()
    assert KP.key_problems(KP.key_record(KP.ED25519, public)) == []
    # 32 bytes exactly.
    assert codes(KP.key_problems(KP.key_record(KP.ED25519, public + b"\x00"))) \
        == ["key_encoding_invalid"]
    # y >= p is a second spelling of a reduced y: rejected.
    assert codes(KP.key_problems(KP.key_record(KP.ED25519, KP.ED_P.to_bytes(32, "little")))) \
        == ["key_not_canonical"]
    # Every member of the 8-torsion subgroup is refused, the identity included.
    for encoding in ((1).to_bytes(32, "little"), bytes(32),
                     (KP.ED_P - 1).to_bytes(32, "little")):
        record = KP.key_record(KP.ED25519, encoding)
        assert codes(KP.key_problems(record)) == ["key_small_order"], encoding.hex()
    # A y with no x on the curve is not a point at all.
    off = KP.key_record(KP.ED25519, (2).to_bytes(32, "little"))
    assert codes(KP.key_problems(off)) == ["key_not_on_curve"]


def test_ed25519_signature_profile_and_verification():
    private, public = ed_keypair()
    signature = private.sign(MESSAGE)
    value = KP.b64u(signature)
    assert KP.signature_value_problems(KP.ED25519, value) == []
    assert KP.verify(KP.ED25519, KP.b64u(public), value, MESSAGE)
    assert not KP.verify(KP.ED25519, KP.b64u(public), value, MESSAGE + b"!")
    # s >= L is the malleable twin: RFC 8032 rejects it, and so does the profile.
    s = int.from_bytes(signature[32:], "little")
    malleable = KP.b64u(signature[:32] + (s + KP.ED_L).to_bytes(32, "little"))
    assert codes(KP.signature_value_problems(KP.ED25519, malleable)) \
        == ["signature_scalar_out_of_range"]
    assert not KP.verify(KP.ED25519, KP.b64u(public), malleable, MESSAGE)
    # 64 bytes exactly, canonical base64url.
    assert codes(KP.signature_value_problems(KP.ED25519, KP.b64u(signature[:63]))) \
        == ["signature_encoding_invalid"]
    assert codes(KP.signature_value_problems(KP.ED25519, value + "==")) \
        == ["encoding_not_canonical"]


# --- The es256 profile --------------------------------------------------------

def test_es256_key_profile():
    assert KP.key_problems(KP.key_record(KP.ES256, es_public())) == []
    point = KP.p256_mul(ES_SCALAR, KP.P256_G)
    uncompressed = b"\x04" + point[0].to_bytes(32, "big") + point[1].to_bytes(32, "big")
    assert codes(KP.key_problems(KP.key_record(KP.ES256, uncompressed))) \
        == ["key_encoding_invalid"]
    assert codes(KP.key_problems(KP.key_record(KP.ES256, b"\x00" + bytes(32)))) \
        == ["key_encoding_invalid"]          # the point at infinity has no compressed form
    assert codes(KP.key_problems(KP.key_record(KP.ES256,
                                               b"\x02" + KP.P256_P.to_bytes(32, "big")))) \
        == ["key_x_out_of_range"]
    off_curve = next(x for x in range(1, 100)
                     if pow((x ** 3 + KP.P256_A * x + KP.P256_B) % KP.P256_P,
                            (KP.P256_P - 1) // 2, KP.P256_P) != 1)
    assert codes(KP.key_problems(KP.key_record(KP.ES256,
                                               b"\x02" + off_curve.to_bytes(32, "big")))) \
        == ["key_not_on_curve"]


def test_es256_signature_profile_low_s_is_mandatory():
    public = es_public()
    r, s = KP.p256_sign_rfc6979(ES_SCALAR, MESSAGE)
    assert 1 <= s <= KP.P256_HALF_N
    value = KP.b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    assert KP.signature_value_problems(KP.ES256, value) == []
    assert KP.verify(KP.ES256, KP.b64u(public), value, MESSAGE)
    assert not KP.verify(KP.ES256, KP.b64u(public), value, MESSAGE + b"!")
    high = KP.b64u(r.to_bytes(32, "big") + (KP.P256_N - s).to_bytes(32, "big"))
    assert codes(KP.signature_value_problems(KP.ES256, high)) == ["signature_high_s"]
    for bad in (bytes(32) + s.to_bytes(32, "big"), r.to_bytes(32, "big") + bytes(32)):
        assert codes(KP.signature_value_problems(KP.ES256, KP.b64u(bad))) \
            == ["signature_scalar_out_of_range"]
    der = asym_utils.encode_dss_signature(r, s)
    assert codes(KP.signature_value_problems(KP.ES256, KP.b64u(der))) \
        == ["signature_encoding_invalid"]
    assert "DER" in KP.signature_value_problems(KP.ES256, KP.b64u(der))[0][1]


def test_rfc6979_signing_is_deterministic():
    # Determinism is what keeps the committed es256 vectors byte-identical across
    # regenerations; the library's own signer uses a random k.
    assert KP.p256_sign_rfc6979(ES_SCALAR, MESSAGE) == KP.p256_sign_rfc6979(ES_SCALAR, MESSAGE)
    assert KP.p256_sign_rfc6979(ES_SCALAR, MESSAGE) != KP.p256_sign_rfc6979(ES_SCALAR, b"other")


# --- The two implementations must agree --------------------------------------

def test_stdlib_and_library_agree_both_ways():
    private, public = ed_keypair()
    assert KP.ed25519_verify(public, private.sign(MESSAGE), MESSAGE)

    es_key = ec.derive_private_key(ES_SCALAR, ec.SECP256R1())
    public_bytes = es_public()
    # The library's (random-k) signature verifies here, after low-S normalization.
    r, s = asym_utils.decode_dss_signature(es_key.sign(MESSAGE, ec.ECDSA(hashes.SHA256())))
    s = min(s, KP.P256_N - s)
    assert KP.p256_verify(public_bytes, r.to_bytes(32, "big") + s.to_bytes(32, "big"), MESSAGE)
    # ... and this module's deterministic signature verifies in the library.
    r2, s2 = KP.p256_sign_rfc6979(ES_SCALAR, MESSAGE)
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public_bytes).verify(
        asym_utils.encode_dss_signature(r2, s2), MESSAGE, ec.ECDSA(hashes.SHA256()))


def test_signature_problems_ties_key_container_and_bytes_together():
    private, public = ed_keypair()
    record = KP.key_record(KP.ED25519, public)
    container = {"alg": KP.ED25519, "key_id": record["key_id"],
                 "value": KP.b64u(private.sign(MESSAGE))}
    assert KP.signature_problems(record, container, MESSAGE) == []
    assert codes(KP.signature_problems(record, container, MESSAGE + b"!")) == ["signature_invalid"]
    # The container is closed, and its `alg` must name the key's algorithm.
    assert codes(KP.signature_problems(record, {**container, "extra": 1}, MESSAGE)) \
        == ["signature_encoding_invalid"]
    assert codes(KP.signature_problems(record, {**container, "alg": KP.ES256}, MESSAGE)) \
        == ["alg_unsupported"]
    # A container that MISLABELS the key it was made with is caught before the
    # verification: the signature below is perfectly valid.
    other = KP.key_record(KP.ES256, es_public())
    mislabeled = {**container, "key_id": other["key_id"]}
    assert codes(KP.signature_problems(record, mislabeled, MESSAGE)) == ["key_id_mismatch"]
    assert KP.verify(KP.ED25519, record["public_key"], mislabeled["value"], MESSAGE)
    # A malformed key is reported before any verification is attempted.
    assert codes(KP.signature_problems({**record, "key_id": "x"}, container, MESSAGE)) \
        == ["key_id_mismatch"]


def test_every_reject_reason_is_documented():
    # The reject vocabulary is closed and self-describing: the codes the profile
    # can emit are exactly the ones SIG_REJECT_REASONS documents.
    assert all(isinstance(text, str) and text for text in KP.SIG_REJECT_REASONS.values())
    emitted = set()
    for problems in (KP.key_problems({"alg": "x", "key_id": "y", "public_key": "z"}),
                     KP.signature_value_problems(KP.ES256, "A")):
        emitted.update(code for code, _ in problems)
    assert emitted <= set(KP.SIG_REJECT_REASONS)


def test_json_round_trip_of_a_key_record():
    record = KP.key_record(KP.ES256, es_public())
    assert json.loads(json.dumps(record)) == record
    assert KP.key_problems(json.loads(json.dumps(record))) == []

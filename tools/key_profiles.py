#!/usr/bin/env python3
"""The closed key and signature validation profiles of PROTOCOL.md §17.2.4.

This module is the single, **stdlib-only** home of everything a conforming
implementation must decide about a key or a signature *before* it trusts one:

- the **`KeyRecord`** shape `{alg, key_id, public_key}` and its **content-derived**
  `key_id` — ``base64url(SHA-256(JCS({alg, public_key})))`` without padding, so
  two records naming the same key always share a `key_id` and a record whose
  `key_id` does not match its `{alg, public_key}` is malformed;
- the **encoding** rule: every binary field is base64url **without** padding, in
  its canonical spelling (a padded, non-canonical, or wrong-length encoding is
  rejected);
- the closed **`ed25519`** profile: `public_key` exactly 32 bytes, a canonical
  encoding (`y < p`), not a small-order or identity point; `value` exactly 64
  bytes; RFC 8032 verification with `s < L`;
- the closed **`es256`** profile: `public_key` exactly 33 bytes with prefix
  `0x02`/`0x03`, `x < p`, on P-256 (off-curve, `x ≥ p` and the point at infinity
  rejected); `value` = fixed-width `r || s`, exactly 64 bytes (IEEE P1363),
  `1 ≤ r < n`, `1 ≤ s ≤ (n − 1) / 2` (**low-S mandatory**: `r = 0`, `s = 0`, a
  high `s`, a DER-wrapped value and any non-64-byte value are rejected); the
  hash is SHA-256 over the signed bytes.

Both algorithms are **verified here in pure Python** (RFC 8032 for Ed25519,
SEC 1 / FIPS 186-4 ECDSA for P-256) so the fixture validator stays stdlib-only
and can check a whole enrollment transcript on its own.
`tools/signature_vectors.py` verifies the same vectors with the `cryptography`
library, so the corpus is checked by **two independent implementations** and the
unit tests cross-check them against each other.

Every rejection carries a code from the closed `SIG_REJECT_REASONS` set below;
`conformance/fixtures/sig-*.json` has one vector per code.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re

# --- The closed algorithm set (§17.2.1, §17.2.4) ------------------------------
# `ed25519` is mandatory-to-implement and REQUIRED for broker and authority
# keys, so a bootstrap client can verify a challenge, a token, and a genesis
# revision before any negotiation; `es256` is optional and only ever a
# **principal** key, negotiated at enrollment through `policy.allowed_algs`.
ED25519 = "ed25519"
ES256 = "es256"
ALGS = (ED25519, ES256)
# The algorithms an authority / broker key may use (§17.2.1, no bootstrap circle).
AUTHORITY_ALGS = (ED25519,)

# --- The closed reject vocabulary (§17.2.4; one conformance vector each) -------
SIG_REJECT_REASONS = {
    # negotiation
    "alg_unsupported": "the `alg` is not one this domain supports",
    # encoding
    "encoding_not_canonical": "a binary field is not canonical, unpadded base64url",
    # key profile
    "key_encoding_invalid": "the public key is not the algorithm's fixed encoding "
                            "(wrong length, or an es256 prefix other than 0x02/0x03)",
    "key_not_canonical": "an ed25519 public key whose y is not reduced (y >= p)",
    "key_small_order": "an ed25519 public key that is a small-order or identity point",
    "key_not_on_curve": "an es256 public key that does not decode to a point on P-256",
    "key_x_out_of_range": "an es256 public key whose x is not a field element (x >= p)",
    "key_id_mismatch": "key_id is not base64url(SHA-256(JCS({alg, public_key})))",
    # signature profile
    "signature_encoding_invalid": "the signature value is not the algorithm's fixed 64-byte "
                                  "form (a DER-wrapped ECDSA signature is the classic case)",
    "signature_scalar_out_of_range": "a signature scalar is outside its permitted range "
                                     "(ed25519 s >= L; es256 r or s zero or >= n)",
    "signature_high_s": "an es256 signature with s > (n - 1) / 2 (low-S is mandatory)",
    "signature_invalid": "the signature does not verify against the key over the signed bytes",
    # the two whole-event rules the §4.7 vectors exercise
    "producer_signature_invalid": "the producer signature does not verify over the "
                                  "producer-signed core (a covered field changed)",
    "core_digest_mismatch": "the recomputed core_digest does not equal the digest the "
                            "broker attested in broker_sig",
}

# Canonical base64url without padding (RFC 4648 §5): the alphabet only.
_B64URL_RE = re.compile(r"^[A-Za-z0-9_-]+$")

# --- Ed25519 (RFC 8032) -------------------------------------------------------
ED_P = 2 ** 255 - 19
ED_L = 2 ** 252 + 27742317777372353535851937790883648493
_ED_D = -121665 * pow(121666, ED_P - 2, ED_P) % ED_P
_ED_SQRT_M1 = pow(2, (ED_P - 1) // 4, ED_P)
_ED_BX = 15112221349535400772501151409588531511454012693041857206046113283949847762202
_ED_BY = 46316835694926478169428394003475163141307993866256225615783033603165251855960

# --- NIST P-256 (SEC 2 secp256r1) --------------------------------------------
P256_P = 0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff
P256_A = P256_P - 3
P256_B = 0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b
P256_N = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
P256_G = (0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296,
          0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5)
# Low-S boundary: a valid es256 signature has 1 <= s <= (n - 1) / 2.
P256_HALF_N = (P256_N - 1) // 2


# --- Encoding -----------------------------------------------------------------

def b64u(raw: bytes) -> str:
    """Canonical base64url **without** padding — the one binary encoding v1 uses."""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def is_canonical_b64u(value) -> bool:
    """True only for the canonical, unpadded base64url spelling of some byte
    string: the alphabet (so a `=` fails), a length never ≡ 1 (mod 4), and zero
    pad bits — the string must re-encode to itself, so one byte string has
    exactly one spelling and a digest over it is implementation-independent."""
    if not (isinstance(value, str) and value and _B64URL_RE.fullmatch(value)):
        return False
    if len(value) % 4 == 1:
        return False
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except Exception:
        return False
    return b64u(raw) == value


def b64u_decode(value):
    """The bytes of a canonical unpadded base64url string, or None."""
    if not is_canonical_b64u(value):
        return None
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


# --- KeyRecord ----------------------------------------------------------------

def key_record_jcs(alg: str, public_key: str) -> bytes:
    """The JCS (RFC 8785) bytes `key_id` is the digest of: the two-member object
    `{alg, public_key}`. Both members are ASCII strings and `"alg"` sorts before
    `"public_key"` in UTF-16 code-unit order, so the compact sorted `json.dumps`
    form *is* the RFC 8785 serialization (the unit tests check this against the
    full JCS implementation in `tools/validate_fixtures.py`)."""
    return json.dumps({"alg": alg, "public_key": public_key},
                      sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def key_id_of(alg: str, public_key: str) -> str:
    """`key_id = base64url(SHA-256(JCS({alg, public_key})))`, no padding
    (§17.2.4). Content-derived, so two records naming the same key always share
    a `key_id` and a `key_id` can never be chosen by its bearer."""
    return b64u(hashlib.sha256(key_record_jcs(alg, public_key)).digest())


def key_record(alg: str, public_key_bytes: bytes) -> dict:
    """Build the canonical `KeyRecord` for a raw public key: the encoded key plus
    its derived `key_id`. There is no `key_epoch` on a record — the epoch is a
    property of the pin / revision record that carries it (§17.2.4)."""
    encoded = b64u(public_key_bytes)
    return {"alg": alg, "key_id": key_id_of(alg, encoded), "public_key": encoded}


KEY_RECORD_KEYS = {"alg", "key_id", "public_key"}
SIG_CONTAINER_KEYS = {"alg", "key_id", "value"}


# --- Ed25519 point arithmetic (extended coordinates, RFC 8032) ----------------

def _ed_add(pt, other):
    x1, y1, z1, t1 = pt
    x2, y2, z2, t2 = other
    a = (y1 - x1) * (y2 - x2) % ED_P
    b = (y1 + x1) * (y2 + x2) % ED_P
    c = 2 * t1 * t2 * _ED_D % ED_P
    d = 2 * z1 * z2 % ED_P
    e, f, g, h = b - a, d - c, d + c, b + a
    return (e * f % ED_P, g * h % ED_P, f * g % ED_P, e * h % ED_P)


def _ed_mul(scalar: int, pt):
    result = (0, 1, 1, 0)          # the neutral element (0, 1)
    while scalar > 0:
        if scalar & 1:
            result = _ed_add(result, pt)
        pt = _ed_add(pt, pt)
        scalar >>= 1
    return result


def _ed_equal(pt, other) -> bool:
    return ((pt[0] * other[2] - other[0] * pt[2]) % ED_P == 0
            and (pt[1] * other[2] - other[1] * pt[2]) % ED_P == 0)


def _ed_recover_x(y: int, sign: int):
    """The x of the curve point with this y and this sign bit, or None when no
    such point exists (the encoding is not on the curve)."""
    if y >= ED_P:
        return None
    x2 = (y * y - 1) * pow(_ED_D * y * y + 1, ED_P - 2, ED_P) % ED_P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (ED_P + 3) // 8, ED_P)
    if (x * x - x2) % ED_P != 0:
        x = x * _ED_SQRT_M1 % ED_P
    if (x * x - x2) % ED_P != 0:
        return None
    if (x & 1) != sign:
        x = ED_P - x
    return x


def ed25519_decode_point(raw: bytes):
    """Decode a 32-byte Ed25519 point encoding.

    Returns `(point, problem)`: `problem` is `key_not_canonical` when `y ≥ p`
    (the encoding is not reduced, so one point would have several spellings) or
    `key_not_on_curve` when no curve point has that `y` and sign."""
    if len(raw) != 32:
        return None, "key_encoding_invalid"
    value = int.from_bytes(raw, "little")
    sign = value >> 255
    y = value & ((1 << 255) - 1)
    if y >= ED_P:
        return None, "key_not_canonical"
    x = _ed_recover_x(y, sign)
    if x is None:
        return None, "key_not_on_curve"
    return (x, y, 1, x * y % ED_P), None


def ed25519_is_small_order(point) -> bool:
    """True for a point in the order-8 torsion subgroup (the identity included):
    `[8]P` is then the neutral element. Such a key proves possession of nothing,
    so the profile rejects it before any verification."""
    eight = _ed_mul(8, point)
    return eight[0] % ED_P == 0 and (eight[1] - eight[2]) % ED_P == 0


def ed25519_verify(public_key: bytes, signature: bytes, message: bytes) -> bool:
    """RFC 8032 verification with the mandatory `s < L` check. The profile checks
    (lengths, canonical key, small order, scalar range) run before this."""
    point, problem = ed25519_decode_point(public_key)
    if problem is not None or len(signature) != 64:
        return False
    r_point, r_problem = ed25519_decode_point(signature[:32])
    if r_problem is not None:
        return False
    s = int.from_bytes(signature[32:], "little")
    if s >= ED_L:
        return False
    digest = hashlib.sha512(signature[:32] + public_key + message).digest()
    h = int.from_bytes(digest, "little") % ED_L
    left = _ed_mul(s, (_ED_BX, _ED_BY, 1, _ED_BX * _ED_BY % ED_P))
    right = _ed_add(r_point, _ed_mul(h, point))
    return _ed_equal(left, right)


# --- P-256 point arithmetic (affine; the profile needs no fast path) ----------

def p256_add(pt, other):
    """Short-Weierstrass addition on P-256; `None` is the point at infinity."""
    if pt is None:
        return other
    if other is None:
        return pt
    x1, y1 = pt
    x2, y2 = other
    if x1 == x2 and (y1 + y2) % P256_P == 0:
        return None
    if pt == other:
        lam = (3 * x1 * x1 + P256_A) * pow(2 * y1, P256_P - 2, P256_P) % P256_P
    else:
        lam = (y2 - y1) * pow(x2 - x1, P256_P - 2, P256_P) % P256_P
    x3 = (lam * lam - x1 - x2) % P256_P
    return (x3, (lam * (x1 - x3) - y1) % P256_P)


def p256_mul(scalar: int, pt=P256_G):
    result = None
    scalar %= P256_N
    while scalar > 0:
        if scalar & 1:
            result = p256_add(result, pt)
        pt = p256_add(pt, pt)
        scalar >>= 1
    return result


def p256_decompress(raw: bytes):
    """Decode a 33-byte SEC 1 compressed point.

    Returns `(point, problem)` with `problem` one of `key_encoding_invalid` (a
    wrong length or a prefix other than `0x02`/`0x03` — the single-byte `0x00`
    encoding of the point at infinity and the 65-byte uncompressed form both land
    here), `key_x_out_of_range` (`x ≥ p`, not a field element) or
    `key_not_on_curve`."""
    if len(raw) != 33 or raw[0] not in (2, 3):
        return None, "key_encoding_invalid"
    x = int.from_bytes(raw[1:], "big")
    if x >= P256_P:
        return None, "key_x_out_of_range"
    alpha = (x * x * x + P256_A * x + P256_B) % P256_P
    y = pow(alpha, (P256_P + 1) // 4, P256_P)     # p ≡ 3 (mod 4)
    if y * y % P256_P != alpha:
        return None, "key_not_on_curve"
    if y % 2 != raw[0] - 2:
        y = P256_P - y
    return (x, y), None


def p256_verify(public_key: bytes, signature: bytes, message: bytes) -> bool:
    """ECDSA-with-SHA-256 verification over a fixed-width `r || s` value. The
    profile checks (33-byte key, on-curve, 64-byte value, ranges, low-S) run
    before this."""
    point, problem = p256_decompress(public_key)
    if problem is not None or len(signature) != 64:
        return False
    r = int.from_bytes(signature[:32], "big")
    s = int.from_bytes(signature[32:], "big")
    if not (1 <= r < P256_N and 1 <= s < P256_N):
        return False
    e = int.from_bytes(hashlib.sha256(message).digest(), "big")
    w = pow(s, P256_N - 2, P256_N)
    combined = p256_add(p256_mul(e * w % P256_N, P256_G), p256_mul(r * w % P256_N, point))
    if combined is None:
        return False
    return combined[0] % P256_N == r


def p256_sign_rfc6979(private_scalar: int, message: bytes):
    """Deterministic ECDSA (RFC 6979, HMAC-SHA-256) normalized to **low S**.

    Determinism is what makes the committed `es256` vectors reproducible:
    `cryptography` signs with a random `k`, so regenerating the corpus would
    rewrite every signature. Returns `(r, s)`."""
    def bits2octets(digest: bytes) -> bytes:
        return (int.from_bytes(digest, "big") % P256_N).to_bytes(32, "big")

    h1 = hashlib.sha256(message).digest()
    x_octets = private_scalar.to_bytes(32, "big")
    v = b"\x01" * 32
    k = b"\x00" * 32
    k = hmac.new(k, v + b"\x00" + x_octets + bits2octets(h1), hashlib.sha256).digest()
    v = hmac.new(k, v, hashlib.sha256).digest()
    k = hmac.new(k, v + b"\x01" + x_octets + bits2octets(h1), hashlib.sha256).digest()
    v = hmac.new(k, v, hashlib.sha256).digest()
    e = int.from_bytes(h1, "big")
    while True:
        v = hmac.new(k, v, hashlib.sha256).digest()
        candidate = int.from_bytes(v, "big")
        if 1 <= candidate < P256_N:
            point = p256_mul(candidate, P256_G)
            if point is not None:
                r = point[0] % P256_N
                if r != 0:
                    s = pow(candidate, P256_N - 2, P256_N) * (e + r * private_scalar) % P256_N
                    if s != 0:
                        return (r, min(s, P256_N - s))   # low-S is mandatory
        k = hmac.new(k, v + b"\x00", hashlib.sha256).digest()
        v = hmac.new(k, v, hashlib.sha256).digest()


def p256_public_key(private_scalar: int) -> bytes:
    """The 33-byte compressed SEC 1 encoding of `[d]G`."""
    point = p256_mul(private_scalar, P256_G)
    return bytes([2 + (point[1] & 1)]) + point[0].to_bytes(32, "big")


# --- The closed profiles ------------------------------------------------------

def key_problems(record, supported_algs=ALGS) -> list[tuple[str, str]]:
    """Every reason the closed profile refuses this `KeyRecord`, as
    `(reject_reason, message)` pairs in the order the checks are made. An empty
    list means the record is usable: the shape is closed, the `alg` is
    supported, the encoding is canonical, the point is valid for the algorithm,
    and the `key_id` is the derived one."""
    problems: list[tuple[str, str]] = []
    if not isinstance(record, dict):
        return [("key_encoding_invalid", f"a KeyRecord is a JSON object, got {type(record).__name__}")]
    missing = KEY_RECORD_KEYS - record.keys()
    extra = record.keys() - KEY_RECORD_KEYS
    if missing or extra:
        problems.append(("key_encoding_invalid",
                         f"a KeyRecord is exactly {sorted(KEY_RECORD_KEYS)}"
                         + (f", missing {sorted(missing)}" if missing else "")
                         + (f", unexpected {sorted(extra)}" if extra else "")))
        if missing:
            return problems
    alg, encoded = record["alg"], record["public_key"]
    if not _member(alg, supported_algs):
        problems.append(("alg_unsupported",
                         f"alg={alg!r} is not supported here (supported: {sorted(supported_algs)})"))
        return problems
    if not is_canonical_b64u(encoded):
        problems.append(("encoding_not_canonical",
                         f"public_key={encoded!r} is not canonical unpadded base64url"))
        return problems
    raw = b64u_decode(encoded)
    if alg == ED25519:
        if len(raw) != 32:
            problems.append(("key_encoding_invalid",
                             f"an ed25519 public key is exactly 32 bytes, got {len(raw)}"))
        else:
            point, problem = ed25519_decode_point(raw)
            if problem is not None:
                problems.append((problem, f"the ed25519 public key is rejected: {problem}"))
            elif ed25519_is_small_order(point):
                problems.append(("key_small_order",
                                 "the ed25519 public key is a small-order or identity point: it "
                                 "proves possession of nothing"))
    else:
        if len(raw) != 33:
            problems.append(("key_encoding_invalid",
                             f"an es256 public key is exactly 33 compressed bytes (prefix 0x02 or "
                             f"0x03), got {len(raw)}"))
        else:
            _point, problem = p256_decompress(raw)
            if problem is not None:
                problems.append((problem, f"the es256 public key is rejected: {problem}"))
    derived = key_id_of(alg, encoded)
    if record["key_id"] != derived:
        problems.append(("key_id_mismatch",
                         f"key_id={record['key_id']!r} is not the derived "
                         f"base64url(SHA-256(JCS({{alg, public_key}}))) = {derived!r}"))
    return problems


def signature_value_problems(alg: str, value) -> list[tuple[str, str]]:
    """Every reason the closed profile refuses this signature **value**, before
    any verification: the encoding, the fixed width, and the scalar ranges
    (including the mandatory low-S rule for `es256`)."""
    problems: list[tuple[str, str]] = []
    if not _member(alg, ALGS):
        return [("alg_unsupported", f"alg={alg!r} is not a v1 signature algorithm")]
    if not is_canonical_b64u(value):
        return [("encoding_not_canonical",
                 f"the signature value {value!r} is not canonical unpadded base64url")]
    raw = b64u_decode(value)
    if len(raw) != 64:
        detail = (" (these bytes are a DER-wrapped ECDSA signature; v1 uses the fixed-width "
                  "IEEE P1363 r || s form)" if _looks_like_der(raw) else "")
        return [("signature_encoding_invalid",
                 f"a {alg} signature value is exactly 64 bytes, got {len(raw)}{detail}")]
    if alg == ED25519:
        s = int.from_bytes(raw[32:], "little")
        if s >= ED_L:
            problems.append(("signature_scalar_out_of_range",
                             "the ed25519 scalar s is not reduced (s >= L): the signature is "
                             "malleable and RFC 8032 verification rejects it"))
    else:
        r = int.from_bytes(raw[:32], "big")
        s = int.from_bytes(raw[32:], "big")
        if not 1 <= r < P256_N:
            problems.append(("signature_scalar_out_of_range",
                             f"the es256 scalar r must satisfy 1 <= r < n, got r={r}"))
        if not 1 <= s < P256_N:
            problems.append(("signature_scalar_out_of_range",
                             f"the es256 scalar s must satisfy 1 <= s < n, got s={s}"))
        elif s > P256_HALF_N:
            problems.append(("signature_high_s",
                             "the es256 scalar s is above (n - 1) / 2: low-S is mandatory, so the "
                             "high-S twin of a valid signature is a distinct, rejected value"))
    return problems


def verify(alg: str, public_key: str, value: str, message: bytes) -> bool:
    """Verify a signature whose key and value have already passed the profile.
    Returns False for anything the profile would have rejected, so a caller that
    skips the profile is never told a malformed input verified."""
    raw_key, raw_sig = b64u_decode(public_key), b64u_decode(value)
    if raw_key is None or raw_sig is None:
        return False
    if alg == ED25519:
        return ed25519_verify(raw_key, raw_sig, message)
    if alg == ES256:
        return p256_verify(raw_key, raw_sig, message)
    return False


def signature_problems(record, container, message: bytes,
                       supported_algs=ALGS) -> list[tuple[str, str]]:
    """The complete decision for one signature: the `KeyRecord` profile, the
    `sig = {alg, key_id, value}` container, the value profile, and finally the
    cryptographic verification over `message`.

    `container["key_id"]` is the content-derived `key_id` of the signing
    `KeyRecord` (PROTOCOL.md §4.3, §17.2.4): the caller resolves the record
    **by** that id, so `container.key_id == record.key_id` holds by
    construction whenever a record was found, and `key_problems` proves the
    record's own `key_id` is the derived one (`key_id_mismatch`). The fixture
    validator additionally rejects a `sig.key_id` that is not the unpadded
    base64url of a 32-byte digest (`sig_key_id_malformed`), so the retired
    `<actor_id>#k<epoch>` label never resolves."""
    problems = list(key_problems(record, supported_algs))
    if not isinstance(container, dict):
        problems.append(("signature_encoding_invalid",
                         "a signature container is a JSON object {alg, key_id, value}"))
        return problems
    if container.keys() != SIG_CONTAINER_KEYS:
        problems.append(("signature_encoding_invalid",
                         f"a signature container is exactly {sorted(SIG_CONTAINER_KEYS)}, got "
                         f"{sorted(container)}"))
        return problems
    if not _member(container["alg"], supported_algs):
        problems.append(("alg_unsupported",
                         f"sig.alg={container['alg']!r} is not supported here"))
        return problems
    if isinstance(record, dict) and container["alg"] != record.get("alg"):
        problems.append(("alg_unsupported",
                         f"sig.alg={container['alg']!r} does not name the key's algorithm "
                         f"{record.get('alg')!r}"))
    # A record whose OWN key_id is wrong already reported it; do not say it twice.
    if isinstance(record, dict) and container["key_id"] != record.get("key_id") \
            and not any(code == "key_id_mismatch" for code, _ in problems):
        problems.append(("key_id_mismatch",
                         f"sig.key_id={container['key_id']!r} is not the content-derived key_id "
                         f"of the verifying key ({record.get('key_id')!r}): a container names "
                         "the key it was made with, and that name has one definition"))
    problems.extend(signature_value_problems(container["alg"], container["value"]))
    if problems:
        return problems
    if not verify(record["alg"], record["public_key"], container["value"], message):
        problems.append(("signature_invalid",
                         "the signature does not verify against the key over the signed bytes"))
    return problems


def _looks_like_der(raw: bytes) -> bool:
    """A DER `SEQUENCE { INTEGER r, INTEGER s }` — the encoding an implementation
    reaches for by accident when its ECDSA library hands back the ASN.1 form."""
    return len(raw) >= 8 and raw[0] == 0x30 and raw[1] == len(raw) - 2 and raw[2] == 0x02


def _member(value, allowed) -> bool:
    """Membership that never raises on an unhashable JSON value (a list or
    object is simply not a member) — the same totality guard the fixture
    validator uses for every discriminator read straight from parsed input."""
    try:
        return value in allowed
    except TypeError:
        return False

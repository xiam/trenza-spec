# Deferred conformance fixtures (the v1.x set)

These 31 fixtures are kept apart from `conformance/fixtures/`. Each tests only a
behaviour the bridge v1 profile defers or relaxes to SHOULD. They have the same
file format as the fixtures of the v1 set.

**They are not part of the v1 conformance set.** `tools/validate_fixtures.py`
validates only `conformance/fixtures/`, `make check-fixtures` never reads this
directory, and an implementation is not required to pass them. The unit tests in
`tools/test_validate_fixtures.py` load a few of them to exercise the
egress-projection code of the validator.

This specification has no normative text for the deferred behaviours. PROTOCOL.md
§20.1 lists each deferral with its v1 rule.

## Deferred to v1.x

| Behaviour | Fixtures |
|---|---|
| Native → CloudEvents egress projection (and `egress_incoherent`) | `egress-native-attachment-reference`, `egress-native-binary-base64url-to-data-base64`, `egress-native-bodyless-heartbeat`, `egress-native-content-encoding-transport-only`, `egress-native-incoherent-refused`, `egress-native-json-inline`, `egress-native-text-inline` |
| `on_behalf_of` templates | `ingress-on-behalf-of-template`, `ingress-template-result-invalid-uri` |
| Relative-`source` resolution | `ingress-relative-source-custom-scheme-resolved`, `ingress-relative-source-resolved`, `ingress-relative-then-absolute-exact-retry` |

The v1 rule for a relative `source` (`400 source_unresolvable`) stays tested by
`ingress-relative-source-no-base` in `conformance/fixtures/`; a string that is not a URI-reference at all (`:foo`) stays `400 malformed_cloudevent`, tested by `ingress-relative-source-colon-first-segment-rejected`.

Policies in the relative-`source` and template fixtures carry `base_uri` or
`on_behalf_of_template`. These members are not in v1, and the validator refuses
them. The unit tests drop
`base_uri` when they load a deferred fixture.

## Relaxed to SHOULD in v1 (PROTOCOL.md §15.3)

| Rule | Fixtures |
|---|---|
| `time` narrowings (leap second, `-00:00`, UTC year range, exact instants) | `ingress-time-leap-second-rejected`, `ingress-time-unknown-offset-rejected`, `ingress-time-utc-year-boundaries-accepted`, `ingress-time-utc-year-overflow-rejected`, `ingress-time-utc-year-underflow-rejected`, `ingress-time-long-fraction-distinct-instants` |
| `source` port-value and percent-encoding normalization | `ingress-source-default-port-leading-zero-matches`, `ingress-source-http-default-port-leading-zero-matches` |
| Extension attribute name and typed-value rules | `external-fact-extension-integer-bounds-valid`, `external-payload-extension-non-integral`, `external-payload-extension-object-value`, `external-payload-extension-out-of-range` |
| `datacontenttype` grammar and `dataschema` absolute-URI rule | `external-payload-datacontenttype-trailing-semicolon`, `external-payload-datacontenttype-unterminated-quote`, `external-payload-dataschema-relative` |
| Error precedence (within a member and across a batch) | `ingress-multi-failure-missing-id-outranks-controlled-time`, `ingress-multi-failure-time-outranks-datacontenttype`, `ingress-batch-mixed-errors-precedence`, `ingress-batch-mixed-errors-precedence-reversed` |

A bridge that implements a SHOULD rule can still use its fixtures as a check.
`tools/validate_fixtures.py` implements these rules, so it accepts these fixtures
when they are in the validated directory.

## Rule 0 and the JCS retry stay MUST

The closed JSON domain is a MUST for every native Trenza document (PROTOCOL.md
§4.2) and for every CloudEvent at the bridge (§15.3 rule 0), because the bridge
alone sees the raw document and its own size bound and digest need one that
RFC 8785 JCS serializes losslessly. These fixtures therefore stay in
`conformance/fixtures/`: `envelope-payload-integer-beyond-2p53`,
`envelope-attachment-byte-length-beyond-2p53`, `external-payload-integer-beyond-2p53`,
the four `ingress-data-*-rejected` fixtures, and `ingress-data-float-canonicalized`
(a retry spelled `1.00` for `1.0` is an exact retry).

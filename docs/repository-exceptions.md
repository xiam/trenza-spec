# Repository exceptions

The register of the approved exceptions to the content policy of this
repository. The approval evidence is in the source repository, which is not
public: each entry names the ticket and the note. A maintainer finds the direct
link there by the ID of the entry.

## TRZ-EXC-001: public test keys in the secret scan

| Field | Record |
| --- | --- |
| Stable ID | TRZ-EXC-001 |
| Rule | "Preserve safeguards" (a change to a scanner), and the scoped exception for credential-shaped fixtures |
| Scope | `.gitleaks.toml` with SHA-256 `109b14122e9bb7321e68d6bd31aef387e41545d3b338c7b52bd61775126593ed`. It holds 70 entries for the rule `generic-api-key` only: 68 public keys and key identifiers of `conformance/fixtures/*.json` (some also occur in `docs/` and `tools/`), one author identifier of a fixture, and the ordinary word `es256_candidate` of `tools/enrollment_vectors.py`. An entry for a key or a key identifier accepts the complete value, or a beginning of it with at least 12 characters, and no other text. Use: the scan of the public copy and of the text generated for its publication. |
| Necessity | The fixtures are signed events. A reader needs the public keys and the key identifiers to verify them. The scanner reports 5,493 false findings for these values, which stops the publication. The scanner reads a large file in parts and can cut a value at the end of a part. An edit of the file moves this place, so a list of complete values only gives new false findings. |
| Alternatives | Keys made at test time: an implementer then has no ready signed examples. Exceptions by field name or length: a real secret in such a field could pass. The rule switched off: it then finds nothing anywhere. |
| Safeguards | All other rules stay active, and the rule itself stays active for every other value. `tools/test_secret_policy.py` proves that this digest matches the file, that no exception is global, that each complete value is public key material of a fixture, and that each entry refuses a shorter, longer or different text. Before publication, Gitleaks 8.18.4 must report 0 findings on the export and must report planted secrets. The private test keys come from fixed seeds in `tools/signature_vectors.py` and protect nothing. |
| Approval | The Owner, 2026-12-29: ticket #75 of the source repository, note 825801. It replaces the approval of the first list (2026-12-28, note 822363). |
| Status | Active |
| Lifetime and owner | Owner: the maintainers of this repository. The entry ends when the digest of `.gitleaks.toml` changes; a changed list needs a new approval. Remove the entry when the fixtures no longer hold these values. |

## TRZ-EXC-002: internal names in the publish gate

| Field | Record |
| --- | --- |
| Stable ID | TRZ-EXC-002 |
| Rule | "Preserve safeguards" (a change to the check for private names) |
| Scope | Two files, for the exact versions with these SHA-256 values: `.github/publish-policy/policy_gate.py`, `e917fd041015ad120cb96fa1c39e5425dfa59d9443a893c755c2ede6d05bb89b`; and `.github/workflows/publish-policy-gate.yml`, `7965307e7c3e938c19f7c2521e5e012407c87e97f2d708c9e3bfb4bade4aaea8`. In these files the check accepts two ticket numbers, one title, one script path and the name of the publisher bot. |
| Necessity | The files protect the public copy: they refuse a pull request that changes a blocked path. The publication service supplies them and compares their bytes. |
| Alternatives | Edited copies: the service refuses them. No gate: the public copy then has no protection. |
| Safeguards | The exception is one pattern for two paths in the private-name list, and every other name stays blocked in these files too. `tools/test_secret_policy.py` compares the SHA-256 values. The same bytes are already public in other repositories of the Owner. |
| Approval | The Owner, 2026-12-28: ticket #75 of the source repository, note 822770. The note also permits the publication of the two files under Apache-2.0. |
| Status | Active |
| Lifetime and owner | Owner: the maintainers of this repository. The entry ends when one of the two files changes; a new version needs a new approval. |

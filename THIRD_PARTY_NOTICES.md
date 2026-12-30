# Third-party notices

This file states which third-party components this repository redistributes, and
where the notices of the Trenza reference product are, per the dependency policy
([`docs/dependency-policy.md`](docs/dependency-policy.md)).

## Status: no redistributed dependencies

This repository is a **specification package**. It ships documents,
TLA+ models, and conformance fixtures — **no runtime code and no redistributed
third-party binaries or libraries.** There is therefore nothing to attribute
here.

Two files are not from this project's own work on the specification. They come without
change from the publication service of the same owner, who licenses them here under
Apache-2.0: `.github/publish-policy/policy_gate.py` and
`.github/workflows/publish-policy-gate.yml`.

Development-time tooling used to *check* the specification (not redistributed in
any product) includes the TLA+ Tools (`tla2tools.jar`, MIT-licensed, fetched by
`make install-tla`, gitignored), Python's standard library, and the packages in
[`tools/requirements.txt`](tools/requirements.txt). These are build
tools, not distributed components.

## Core dependencies of the reference product

The product repository, which is not public, holds the notices for every dependency that a release ships, with exact versions and license texts.
The core set of the design (permissive, allowed by policy) is:

| Component | License | Notice |
|-----------|---------|--------|
| `nats-server` (embedded, unmodified) | Apache-2.0 | Copyright The NATS Authors |
| `nats.go` | Apache-2.0 | Copyright The NATS Authors |
| `modernc.org/sqlite` (pure-Go SQLite) | BSD-3-Clause | Copyright The modernc.org authors; SQLite itself is public domain |

The reference product embeds an **unmodified** `nats-server`. Its version and
license text are in the `THIRD_PARTY_NOTICES.md` of the product repository, not in
this file.

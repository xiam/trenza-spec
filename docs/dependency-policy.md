# Dependency-license policy

Governs which third-party licenses may be linked into, or redistributed with, the
Trenza reference product. The project license is
**Apache-2.0** ([`LICENSE`](../LICENSE)).

This policy is a merge gate for this repository and a CI obligation of the
product repository, which holds the
implementation dependencies.

## Allow (permissive — no recorded decision needed)

Dependencies under these licenses may be added to the distributed binary:

- Apache-2.0
- BSD-2-Clause, BSD-3-Clause
- MIT
- ISC
- MPL-2.0 (file-scoped copyleft; acceptable for a dependency, not chosen as the
  project license)
- Unlicense, CC0-1.0, Public Domain

## Deny (do not link into the distributed binary)

- GPL-2.0, GPL-3.0
- AGPL-3.0
- LGPL (any version) when static-linked into the binary
- SSPL, BUSL, and other source-availability-restricting or strong-copyleft
  licenses
- Any license without a clear OSI-approved grant

A dependency under a denied license may be used only as an **external, optional**
tool the user installs separately (never bundled), and only with a recorded decision of
the maintainers that documents the boundary.

## Review process

1. Every new **shipped** dependency records its license in the
   `THIRD_PARTY_NOTICES.md` of the product repository. A dependency
   reachable only through tests, code-generation tooling or other
   non-distributed build machinery is not shipped and is not recorded there.
2. A dependency outside the allow list requires a recorded decision of the maintainers before it is added.
3. The CI of the product repository runs a license scanner over **the modules
   actually linked into or redistributed with a shipped artefact** and fails on
   a denied or unknown license. It also fails when the committed
   `THIRD_PARTY_NOTICES.md` is missing or stale; it does not change the file. A
   developer regenerates the file with `make licenses` in the product repository
   and commits the result. The scanner's subject is the deterministic **union of
   the non-main modules in the package closure of every shipped entry point across every declared release
   build tuple** — the same `GOOS`, `GOARCH`, build tags and `CGO_ENABLED=0`
   settings the release matrix declares — and **never a single host tuple**. An
   **absent or empty release matrix is a hard failure**: the scanner must not
   fall back to the host. Modules reachable only through tests, code-generation
   tooling or other non-distributed build machinery are outside both this gate
   and `THIRD_PARTY_NOTICES.md`; third-party material **copied or embedded** into
   a shipped artefact remains inside both, however it arrives. A shipped
   dependency with a missing, denied, unknown, unreadable or unreviewed
   licensing document remains a hard failure.

## Core dependencies (reference implementation)

These are the load-bearing dependencies of the design; all three are permissive
and pass this policy. The product uses them. Its own `THIRD_PARTY_NOTICES.md`
lists every shipped dependency.

| Dependency | Purpose | License | Verdict |
|------------|---------|---------|---------|
| `nats-server` (embedded) | broker / JetStream substrate | Apache-2.0 | allow |
| `nats.go` | NATS client | Apache-2.0 | allow |
| pure-Go SQLite (`modernc.org/sqlite`) | client + projection store, dependency-free cross-compile | BSD-3-Clause | allow |

The pure-Go SQLite driver is required so SQLite use supports dependency-free
cross-compilation (no cgo).

# Contributing to Trenza

This repository contains the Trenza v1 **draft**: the protocol text, the formal
models and the conformance fixtures. The draft needs readers and implementers.
The most useful contribution is a report of a place where the text did not let
you build or test something.

[`docs/process.md`](docs/process.md) states what can still change, who decides,
and what is necessary for 1.0.

## Report a security problem

Do not open a public issue. Use the private channel in
[`SECURITY.md`](SECURITY.md).

## Ask a question or report a defect

Open an issue in the GitHub repository. Include:

- the commit of this repository that you read;
- the section, and the requirement identifier if there is one, for example
  `TRZ-ENV-004`;
- what the text says, and what you expected or could not decide;
- for a fixture, its file name and the result that your implementation gives.

These are all defects:

- two statements that contradict each other;
- a statement that two readers can implement in different ways;
- a fixture that disagrees with the text;
- a missing rule that you had to invent.

## Propose a change

1. Open an issue before you write text. State the problem first, then the
   change.
2. Say if an existing implementation or a stored event would stop being valid.
3. If you have text, a fixture or a patch, put it in the issue.

[`docs/process.md`](docs/process.md#how-a-change-is-made) describes what happens
next.

### Pull requests

The GitHub repository is a one-way mirror. Work happens in an internal
repository, and each publication replaces the public files with a new snapshot.
A change that exists only on GitHub would be lost at the next publication, so
pull requests from contributors are not merged there. The only merged pull
requests are those that publish a snapshot or update the repository settings.

A maintainer imports an accepted contribution by hand into the internal
repository, runs the checks, and records the contributor as an author. The change
then appears in a later snapshot.

## Report an implementation

Tell us if you implement a part of the protocol, also if it is not complete.
Open an issue with your conformance claim
([PROTOCOL.md §21.3](docs/protocol/PROTOCOL.md)), or with the roles that you
implement in part, the commit you used, and the fixtures that pass and fail. Independent implementations are a condition for 1.0.

## Check a change

```bash
make check-fixtures      # fixtures against the validator
make check-requirements  # requirement identifiers and their index
make check               # the checks of a change, with the formal models
```

[`README.md`](README.md#checking-the-specification) lists the tools and packages
that the checks need.

## License

The project license is Apache-2.0 ([`LICENSE`](LICENSE)). A contribution that you
submit for inclusion is under the same license, unless you explicitly state
otherwise (section 5 of the license). There is no separate contribution
agreement.

# Specification process

How the Trenza specification changes while it is a draft, and what is necessary
for 1.0. How to send a report or a proposal is in
[`CONTRIBUTING.md`](../CONTRIBUTING.md).

## Status of the draft

The present text is a **v1 draft that seeks implementers**. It is not a 1.0
release. The known limitations are in the
[`README.md`](../README.md#known-limitations-of-this-draft).

## What can change

Any part of the draft can change before 1.0. This includes the envelope, the
bindings, the fixtures and the meaning of a requirement. A change can make an
existing implementation, a stored event or a signature invalid.

[PROTOCOL.md §19](protocol/PROTOCOL.md) gives the compatibility rules of
`schema_major` and `schema_minor`. The project follows them during the draft where
it can. A correction can break them before 1.0. Such a change is a **breaking
change** and is recorded as described below.

New protocol features wait until an independent reader implementation has passed
the conformance harness. Until then, changes are corrections and clarifications.

These promises hold during the draft:

- **A requirement identifier keeps its meaning.** A statement that is removed,
  split, merged or changed in meaning retires its identifier, and each resulting
  statement gets a new one. An editorial change keeps the identifier. An
  identifier is never used again ([PROTOCOL.md §1.3](protocol/PROTOCOL.md)). The
  [list of retired identifiers](protocol/requirements.md#retired-identifiers)
  gives the replacement, if there is one.
- **A breaking change is announced** in the table below, in the same revision that
  contains it.

Section numbers can change. Cite a requirement identifier where one exists.

## Breaking changes of the draft

| Published revision | Change | Retired identifiers | What an implementer must do |
|---|---|---|---|
| The first public revision | None. No earlier revision is public. | — | — |

## How to cite a revision

Cite the GitHub repository and the full commit identifier. Each publication is one
commit, and published commits are not rewritten. The branch name is not
sufficient, because the branch moves.

[PROTOCOL.md §21.3](protocol/PROTOCOL.md) defines what a conformance claim
contains. During the draft, also state the commit, because two revisions can have
the same version numbers.

## How a change is made

1. **Report.** An issue describes a problem or a proposal.
2. **Triage.** A maintainer answers in the issue: accepted, declined, or a request
   for more information. A declined proposal gets a reason.
3. **Decision.** The maintainers decide, and the project owner has the final word.
   A change of architecture needs a recorded decision. The maintainers
   keep the records, and the changed text states the reasons that a reader needs.
   A correction needs only the changed text.
4. **Change.** One change updates everything that it affects: the text, the
   requirement index, the fixtures and the formal models with their prose. All
   repository checks must pass.
5. **Review.** Someone other than the author reviews the change.
6. **Publication.** The change appears in a later public snapshot. A maintainer
   publishes snapshots by hand, so there can be a delay.

## New values

Until the registries exist, the maintainers assign each new value of these spaces,
through the process above:

- event families and protocol event types;
- error codes and refusal codes;
- acknowledgement states;
- actor kinds;
- signature algorithm names;
- `application/vnd.trenza.*` media types and paths under `/.well-known/trenza`.

Do not use a value of these spaces that the specification does not define. Another
implementation can receive the same value later with a different meaning.

You do not need an assignment for your own data. A standalone event can have an
application type, which contains a namespace that you control (`TRZ-FAM-180`,
`TRZ-FAM-181`). Any event can hold application data that describes it under `ext`
(`TRZ-FAM-191`).

The well-known path and the media types are not registered with IANA yet. The
registration is planned before 1.0.

## Criteria for 1.0

The project claims 1.0 only when all of these are true:

1. Two independent implementations pass the shared conformance harness for the
   same roles. Independent means that neither uses the code of the other.
2. One external review round is complete: people outside the project have reviewed
   the specification, and every finding has a recorded answer.

After 1.0, the compatibility rules of [PROTOCOL.md §19](protocol/PROTOCOL.md) hold
without the exception above.

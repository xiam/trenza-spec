# Security policy

## Report a vulnerability

Use GitHub's private vulnerability reporting. In the GitHub repository, open the
**Security and quality** tab and select **Report a vulnerability**. You need a
GitHub account. GitHub's
[instructions](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately)
describe each step.

The report is not public. The maintainers can read it, and they can give access to
other people who help with the correction.

This is the only private channel. Do not put details of a vulnerability in a
public issue.

Include:

- the commit of this repository that you read;
- the section or the requirement identifiers that are involved;
- what an attacker can do, and what access the attacker needs;
- the event, the message sequence or the model trace that shows the problem, if
  you have one.

## What to report

Report a problem that lets someone break a security property that the text states
([PROTOCOL.md §17](docs/protocol/PROTOCOL.md)). Examples:

- a forged or changed event that a conformant reader accepts;
- an enrollment, a key rotation or a revocation that can be bypassed or replayed;
- a disclosure of data that the text says is protected;
- a rule that makes conformant implementations open to denial of service.

You can also use this channel for a vulnerability in the reference product.

A defect without a security effect goes in a public issue
([`CONTRIBUTING.md`](CONTRIBUTING.md)).

## Supported revisions

This is a draft. Corrections go into the newest published revision only. Earlier
revisions are not corrected.

## What happens next

A maintainer confirms the report, decides on a correction with you, and publishes
it in a new revision. The change record names the affected requirements and credits
you, unless you do not want this. The draft has no guaranteed response time.
Please keep the report private until the correction is published, or until you and
a maintainer agree on a date.

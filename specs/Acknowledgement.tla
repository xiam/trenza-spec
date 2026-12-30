-------------------------- MODULE Acknowledgement --------------------------
(*
Trenza acknowledgement ladder (PROTOCOL.md §7) for both producer profiles
(§7.2).

Models the six-rung delivery ladder for a single event and the outbox
compaction-authority rule. The producer-durability track advances
  queued_client -> persisted_local -> replicated_upstream
(then compacted, also directly from persisted_local under the local policy)
and the recipient track advances
  delivered -> processed -> completed
independently once the local broker has durably accepted the event.

The producer PROFILE is chosen in Init and never changes:

  - "durable": the origin actor owns an outbox; its ladder starts at
    queued_client when the client commits the event to that outbox.
  - "ingress": the origin actor (an external source behind a bridge) holds no
    outbox and no ladder state. The bridge that admits the event is the durable
    producer, so the bridge's `Commit` IS the queued_client rung, and the
    external source is acknowledged (`sourceAcked`) only AFTER that commit.
    `persisted_local` keeps its single meaning: the local broker accepted.

The main safety claim is the compaction-authority rule (§7.1): the
client may drop an outbox entry only after a compaction-authorizing ack, which
is persisted_local when local durability suffices, or replicated_upstream when
policy requires upstream durability. The guard CanCompact also requires that the
client learned the ack, so a lost ack (broker accepted, the client did not
learn) never authorizes compaction. For the ingress profile the second claim is
SourceAckAfterCommit: the external source is never acknowledged before the
bridge holds the event durably. The model has no crash action.

REFERENCES:
  - docs/models/acknowledgement.md
*)
EXTENDS Naturals

VARIABLES
    pstate,            \* producer/client durability state
    rstate,            \* recipient delivery state
    brokerAccepted,    \* local broker durably accepted (persisted_local fact)
    upstreamAccepted,  \* upstream domain durably accepted
    policy,            \* "local" | "upstream": compaction durability requirement
    profile,           \* "durable" | "ingress": who owns the outbox (§7.2)
    sourceAcked        \* ingress only: the external source was acknowledged

vars == <<pstate, rstate, brokerAccepted, upstreamAccepted, policy, profile, sourceAcked>>

PStates == {"none", "queued_client", "persisted_local", "replicated_upstream", "compacted"}
RStates == {"none", "delivered", "processed", "completed"}
Profiles == {"durable", "ingress"}

PRank(s) ==
    CASE s = "none" -> 0
      [] s = "queued_client" -> 1
      [] s = "persisted_local" -> 2
      [] s = "replicated_upstream" -> 3
      [] s = "compacted" -> 4

RRank(s) ==
    CASE s = "none" -> 0
      [] s = "delivered" -> 1
      [] s = "processed" -> 2
      [] s = "completed" -> 3

TypeOK ==
    /\ pstate \in PStates
    /\ rstate \in RStates
    /\ brokerAccepted \in BOOLEAN
    /\ upstreamAccepted \in BOOLEAN
    /\ policy \in {"local", "upstream"}
    /\ profile \in Profiles
    /\ sourceAcked \in BOOLEAN

Init ==
    /\ pstate = "none"
    /\ rstate = "none"
    /\ brokerAccepted = FALSE
    /\ upstreamAccepted = FALSE
    /\ policy \in {"local", "upstream"}   \* both policies explored
    /\ profile \in Profiles               \* both producer profiles explored
    /\ sourceAcked = FALSE

\* --- Producer-durability track ---------------------------------------------

\* The durable producer commits the event to its durable outbox (queued_client).
\* Under the "durable" profile that is the origin actor's client; under the
\* "ingress" profile it is the BRIDGE — the origin has no outbox, and this
\* single step is where the event's ladder begins.
Commit ==
    /\ pstate = "none"
    /\ pstate' = "queued_client"
    /\ UNCHANGED <<rstate, brokerAccepted, upstreamAccepted, policy, profile, sourceAcked>>

\* Ingress only: the bridge acknowledges the external source. Guarded on the
\* commit having happened — the source is acked only after the bridge holds the
\* event durably (queued_client or beyond; pstate never regresses).
\* Mutation: drop `pstate # "none"` -> SourceAckAfterCommit is violated.
CanAckSource == profile = "ingress" /\ pstate # "none" /\ ~sourceAcked
AckSource ==
    /\ CanAckSource
    /\ sourceAcked' = TRUE
    /\ UNCHANGED <<pstate, rstate, brokerAccepted, upstreamAccepted, policy, profile>>

\* The local broker durably accepts the event. This is a
\* broker-side fact; the client may or may not learn it (ack may be lost).
BrokerAccept ==
    /\ pstate \in {"queued_client"}
    /\ ~brokerAccepted
    /\ brokerAccepted' = TRUE
    /\ UNCHANGED <<pstate, rstate, upstreamAccepted, policy, profile, sourceAcked>>

\* The client learns persisted_local (records the ack). Distinct from
\* BrokerAccept: not taking this action models a lost ack.
LearnLocal ==
    /\ pstate = "queued_client"
    /\ brokerAccepted
    /\ pstate' = "persisted_local"
    /\ UNCHANGED <<rstate, brokerAccepted, upstreamAccepted, policy, profile, sourceAcked>>

\* The configured upstream domain durably accepts the event.
UpstreamAccept ==
    /\ brokerAccepted
    /\ ~upstreamAccepted
    /\ upstreamAccepted' = TRUE
    /\ UNCHANGED <<pstate, rstate, brokerAccepted, policy, profile, sourceAcked>>

\* The client learns replicated_upstream.
LearnUpstream ==
    /\ pstate = "persisted_local"
    /\ upstreamAccepted
    /\ pstate' = "replicated_upstream"
    /\ UNCHANGED <<rstate, brokerAccepted, upstreamAccepted, policy, profile, sourceAcked>>

\* Compaction authority (§7.1). local policy: persisted_local (or better)
\* authorizes. upstream policy: only replicated_upstream authorizes.
CanCompact ==
    /\ pstate \in {"persisted_local", "replicated_upstream"}
    /\ (policy = "local" \/ pstate = "replicated_upstream")

Compact ==
    /\ CanCompact
    /\ pstate' = "compacted"
    /\ UNCHANGED <<rstate, brokerAccepted, upstreamAccepted, policy, profile, sourceAcked>>

\* --- Recipient track --------------------------------------------------------

Deliver ==
    /\ brokerAccepted
    /\ rstate = "none"
    /\ rstate' = "delivered"
    /\ UNCHANGED <<pstate, brokerAccepted, upstreamAccepted, policy, profile, sourceAcked>>

Process ==
    /\ rstate = "delivered"
    /\ rstate' = "processed"
    /\ UNCHANGED <<pstate, brokerAccepted, upstreamAccepted, policy, profile, sourceAcked>>

Complete ==
    /\ rstate = "processed"
    /\ rstate' = "completed"
    /\ UNCHANGED <<pstate, brokerAccepted, upstreamAccepted, policy, profile, sourceAcked>>

Actions ==
    \/ Commit \/ AckSource \/ BrokerAccept \/ LearnLocal \/ UpstreamAccept \/ LearnUpstream
    \/ Compact \/ Deliver \/ Process \/ Complete

\* Explicit terminal stutter so a finished ladder is not reported as a deadlock.
Enabled_Any ==
    \/ (pstate = "none")
    \/ CanAckSource
    \/ (pstate = "queued_client" /\ ~brokerAccepted)
    \/ (pstate = "queued_client" /\ brokerAccepted)
    \/ (brokerAccepted /\ ~upstreamAccepted)
    \/ (pstate = "persisted_local" /\ upstreamAccepted)
    \/ CanCompact
    \/ (brokerAccepted /\ rstate = "none")
    \/ (rstate = "delivered")
    \/ (rstate = "processed")

Done ==
    /\ ~Enabled_Any
    /\ UNCHANGED vars

Next == Actions \/ Done

Spec == Init /\ [][Next]_vars

\* --- Invariants -------------------------------------------------------------

\* Producer durability states never regress; recipient states never regress;
\* the profile is fixed for the event's lifetime; a source ack is never withdrawn.
Monotone ==
    [][ /\ PRank(pstate') >= PRank(pstate)
        /\ RRank(rstate') >= RRank(rstate)
        /\ profile' = profile
        /\ (sourceAcked => sourceAcked') ]_vars

\* A recipient state is reachable only after the broker durably accepted.
DeliveredImpliesAccepted == (rstate # "none") => brokerAccepted

\* persisted_local and replicated_upstream imply broker acceptance.
PersistedImpliesAccepted ==
    (pstate \in {"persisted_local", "replicated_upstream"}) => brokerAccepted

\* replicated_upstream implies upstream durably accepted.
ReplicatedImpliesUpstream ==
    (pstate = "replicated_upstream") => upstreamAccepted

\* The compaction-authority safety property. Under upstream policy a compacted
\* entry requires upstream durability; under any policy it requires local broker
\* acceptance. That the client learned the ack is the guard CanCompact.
CompactedImpliesAuthorized ==
    (pstate = "compacted") =>
        /\ brokerAccepted
        /\ (policy = "upstream" => upstreamAccepted)

\* The ingress-only profile's safety property: the external source is
\* acknowledged only after the bridge committed the event (queued_client or
\* beyond), and never under the durable profile, which has no external source.
\* Mutation: removing the `pstate # "none"` guard on AckSource lets the
\* source be acked from Init.
SourceAckAfterCommit == sourceAcked => (profile = "ingress" /\ pstate # "none")

\* spec-internal: comments only; no action, invariant or bound changes.
=============================================================================

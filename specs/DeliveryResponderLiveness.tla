----------------------- MODULE DeliveryResponderLiveness ----------------------
(*
The delivery responder's TERMINATION obligations, checked as their own bounded
run. Nothing is modelled here: this module extends `DeliveryResponder.tla` and
exists only so the liveness pass has a configuration of its own.

Why the split. Liveness checking also builds the behaviour graph, so it needs more
memory than a safety pass over the same constants. The two obligations are therefore two runs:

  * `DeliveryResponder.deep.cfg`          — SPECIFICATION Spec, every invariant and
                                       action property, at the full constants.
  * `DeliveryResponderLiveness.cfg`  — SPECIFICATION FairSpec, the three
                                       termination properties, at smaller
                                       constants.

Both run in `make check-specs`. The prose partner of both is
`docs/models/delivery-responder.md`, which states the constants each pass uses
and what the smaller ones leave out.
*)
EXTENDS DeliveryResponder

===============================================================================

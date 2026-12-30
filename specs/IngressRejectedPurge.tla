------------------------- MODULE IngressRejectedPurge -------------------------
(*
Timed configuration of the Ingress rejected-purge and mapping-expiry rules.

REFERENCES:
  - docs/models/ingress.md
*)
EXTENDS Ingress
\* -- why: docs/models/ingress.md corrects statements about this configuration;
\* no action, invariant or bound changes.
===============================================================================

----------------------------- MODULE IngressTwoPurges -----------------------------
(*
The ingress bridge's second checked configuration: ONE key walked through a
two-row release chain and TWO separate history purges. Nothing is
modelled here: this module extends `Ingress.tla` and exists so the configuration
has a `.cfg` of its own.

Why a configuration of its own: `MaxPurge = 1` in `Ingress.deep.cfg` cannot tell an
append-only purge audit from one that a later purge overwrites, and raising it
there multiplies the default graph. Here `MaxProbe`, `MaxCrash` and `MaxCompact` are zero so
two purges are cheap. `docs/models/ingress.md`, "Why these bounds".
*)
EXTENDS Ingress

===============================================================================

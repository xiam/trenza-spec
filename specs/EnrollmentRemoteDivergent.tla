---------------------- MODULE EnrollmentRemoteDivergent -----------------------
(*
The remote copy against a DIVERGENT source. Nothing is modelled here: this
module extends `EnrollmentRemote.tla` so the configuration that lets the source
emit one record an honest home never makes has a module of its own.
*)
EXTENDS EnrollmentRemote

=============================================================================

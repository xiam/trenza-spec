------------------------ MODULE EnrollmentRemoteLiveness ----------------------
(*
The remote copy's TERMINATION obligations, checked as their own bounded run.
Nothing is modelled here: this module extends `EnrollmentRemote.tla` so the
liveness pass has a configuration of its own, WITHOUT the key symmetry the safety
runs use (TLC's symmetry reduction is unsound for temporal properties).
*)
EXTENDS EnrollmentRemote

=============================================================================

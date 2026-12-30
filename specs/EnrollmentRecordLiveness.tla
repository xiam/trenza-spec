-------------------- MODULE EnrollmentRecordLiveness --------------------------
(*
The enrollment channel's TERMINATION obligations, checked as their own bounded
run under `FairSpec`. Nothing is modelled here: this module extends
`EnrollmentRecord.tla` and exists so the liveness pass has a configuration of its
own, without the symmetry reduction TLC does not support for temporal properties.

See `docs/models/enrollment-record.md`.
*)
EXTENDS EnrollmentRecord

=============================================================================

-------------------- MODULE EnrollmentRecordChannel ---------------------------
(*
The enrollment channel's second checked configuration: ONE subject through the
status poll, host enrollment and credential re-issuance. Nothing is modelled
here: this module extends `EnrollmentRecord.tla` and exists so the configuration
has a `.cfg` of its own (`SpecChannel`, from `NextChannel`).

Why a configuration of its own: `docs/models/enrollment-record.md`, "Why the
checked configurations split".
*)
EXTENDS EnrollmentRecord

=============================================================================

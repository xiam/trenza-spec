------------------------------- MODULE Smoke -------------------------------
(*
Toolchain smoke test. Proves the pinned TLA+ Tools jar parses and TLC runs at
all. Formalises no prose, so it is exempt from the spec/prose pairing
convention (it is in the SKIP set of the linters).
*)
EXTENDS Naturals

VARIABLE x

Init == x = 0
Next == x' = (x + 1) % 3
Spec == Init /\ [][Next]_x

Inv == x \in 0..2

=============================================================================

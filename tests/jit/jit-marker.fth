\ jit-marker.fth - after extend.4 and coreext.4 (Iteration 515; lab/evolve/engines-check.py): a word without the JIT
\ header (a CONSTANT) used by native code, the dictionary rolled back by MARKER, and a different CONSTANT made at the same
\ address - its translation must be its own (jit_k was keyed by the address alone: 5 came back for 7). And a user word
\ shaped like EXECUTE (>R EXIT) is EXECUTE in the interpreter too - the JIT's helper must run it the same.
MARKER M1  5 CONSTANT KK  : USE KK ;  USE .  ' KK EXECUTE .  : USE2 ['] KK EXECUTE ;  USE2 .
M1
MARKER M1  7 CONSTANT KK  : USE KK ;  USE .  ' KK EXECUTE .  : USE2 ['] KK EXECUTE ;  USE2 .
M1
MARKER M1  -1 CONSTANT KK  : USE KK 1+ ;  USE .
: MY-TOR >R ;  : TT 5 ['] DUP MY-TOR + . ;  TT
\ Iteration 789: the same for a DOES> child whose DOES> code changed and nothing else - called, compiled in, EXECUTEd often
\ enough to be kept at the call - and for two CONSTANTs alike in their low four bytes (at 8-byte cells)
VARIABLE HK  : GO 0 200 0 DO DROP HK @ EXECUTE LOOP ;
MARKER M2  : MK CREATE , DOES> @ ;  -1 MK A  : U A ;  ' A HK !  GO .  A .  U .  U .
M2
MARKER M2  : MK CREATE , DOES> C@ ;  -1 MK A  : U A ;  ' A HK !  GO .  A .  U .  U .
M2
MARKER M2  : W @ ;  : MK CREATE , DOES> W ;  -1 MK A  ' A HK !  GO .  A .
M2
MARKER M2  : W C@ ;  : MK CREATE , DOES> W ;  -1 MK A  ' A HK !  GO .  A .
M2
MARKER M2  1 16 LSHIFT 16 LSHIFT 5 + CONSTANT K  ' K HK !  GO .  K .
M2
MARKER M2  2 16 LSHIFT 16 LSHIFT 5 + CONSTANT K  ' K HK !  GO .  K .
BYE

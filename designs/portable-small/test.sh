#!/bin/sh
# test.sh - `make test` in a design's directory: each engine built here runs its image - a definition, a call, a number
# printed; THROW and CATCH across the JIT's levels (forth-vm-evolution's Iteration 672, relf's report - its Iteration
# 942): a THROW in native code, or in an interpreter nested under it, whose CATCH is an outer interpreter's, goes on
# after that CATCH - the C stack unwound to it - and an uncaught one, many times over, frees what it left. And what a
# program can get wrong (776): a last line without its newline runs, -1 SPACES ends, a line over 256 characters, a THEN
# without its IF and includes nested past their buffer are refused, with a message, and the next line runs. And relf's
# four (777, its Iteration 1005): a file included from an EVALUATEd string leaves the including line whole, UNTIL and
# LOOP alone are named as THEN is, a long unknown word is named, a line of just 256 characters runs. And output to a
# full disk is an error (783). forth32 and forth-libc too where they are built (forth-arm is another machine's). Nothing
# outside the design's directory is read.
# (forth-vm-evolution's tools/design-test.sh, Iteration 774; designs/test.sh ran them all from the top until 773.)
cd "$(dirname "$0")" || exit 1
N=$(basename "$(pwd)")
fail=0
leak=$(mktemp) || exit 1
self=$(mktemp) || exit 1
wide=$(mktemp) || exit 1
ev=$(mktemp) || exit 1
trap 'rm -f "$leak" "$self" "$wide" "$ev"' EXIT
printf '12 .%80s\n' '' > "$wide"                                                 # an included line longer than what asks for it
printf ': INC S" %s" INCLUDED ;\nS" INC" EVALUATE 1 . 2 . 3 .\n' "$wide" > "$ev"
full=$(printf '%-255s.' '5 . 6')                                                # 256 characters
printf 'S" %s" INCLUDED\n' "$self" > "$self"                                    # a file that includes itself
build='CREATE B 2000 ALLOT VARIABLE N
: +S ( a u --- ) DUP >R B N @ + SWAP CMOVE R> N +! ;
: +N ( c n --- ) 0 DO DUP B N @ + C! 1 N +! LOOP DROP ;
: QS 34 1 +N 32 1 +N ; : QE 34 1 +N ;
: RUN B N @ EVALUATE ;'                                                         # a text longer than a line, EVALUATEd
long=$(i=0; while [ $i -lt 40 ]; do printf '1 DROP '; i=$((i + 1)); done)       # 280 characters
{ echo ': T ABORT ;'; i=0; while [ $i -lt 30000 ]; do echo T; i=$((i + 1)); done; echo '7 . BYE'; } > "$leak"
check() {   # check ENGINE IMAGE NAME EXPECTED INPUT - the output must hold EXPECTED
    out=$(printf '%s\n' "$5" | timeout 60 ./"$1" "$2" 2>&1 | head -c 4000)
    case $out in *"$4"*) return 0 ;; esac
    echo "$N $1: $3 FAILED - $(printf '%s' "$out" | tail -n 2 | tr '\n' ' ' | cut -c1-100)"; fail=1; return 1
}
[ -x forth ] || { echo "$N: FAILED - no ./forth (make)"; exit 1; }
for e in forth forth32 forth-libc; do
    img=image.img; [ $e = forth32 ] && img=image32.img
    [ -x $e ] || continue
    ok=1
    check $e $img square '49' ': SQ DUP * ; 7 SQ . BYE' || ok=0
    check $e $img throw-abort '-1 5 ' ": T2 ABORT ; : T3 ['] T2 CATCH . ; : T5 ['] T3 EXECUTE 5 . ; T5 CR BYE" || ok=0
    check $e $img throw '-1 5 ' ": T2 -1 THROW ; : T3 ['] T2 CATCH . ; : T5 ['] T3 EXECUTE 5 . ; T5 CR BYE" || ok=0
    check $e $img throw-outer '-1 4 5 ' ": T2 ABORT ; : T3 ['] T2 CATCH . ; : T4 ['] T3 EXECUTE 4 . ; : T5 ['] T4 EXECUTE 5 . ; T5 CR BYE" || ok=0
    check $e $img throw-nested '-1 5 ' ": T2 ABORT ; : T7 ['] T2 EXECUTE RP@ DROP ; : T6 ['] T7 EXECUTE ; : T3 ['] T6 CATCH . ; : T5 ['] T3 EXECUTE 5 . ; T5 CR BYE" || ok=0
    out=$(printf ': SQ DUP * ;\n7 SQ .' | timeout 60 ./$e $img 2>&1)
    case $out in *49*) ;; *) echo "$N $e: a last line without a newline FAILED"; fail=1; ok=0 ;; esac
    check $e $img spaces '[]7 ' ': T ." [" -1 SPACES ." ]" 7 . ; T BYE' || ok=0
    check $e $img long-line '7 ' "$long 5 .
7 . BYE" || ok=0
    check $e $img long-line 'Line too long' "$long 5 .
7 . BYE" || ok=0
    check $e $img then-alone '7 ' ': T THEN ;
7 . BYE' || ok=0
    check $e $img line-256 '5 6 ' "$full
7 . BYE" || ok=0
    check $e $img until-alone 'Incomplete control structure' ': T UNTIL ;
7 . BYE' || ok=0
    check $e $img loop-alone 'Incomplete control structure' ': T LOOP ;
7 . BYE' || ok=0
    check $e $img long-word 'Undefined word A-WORD-OF-MORE-THAN-THIRTY-ONE-CHARACTERS' 'A-WORD-OF-MORE-THAN-THIRTY-ONE-CHARACTERS
7 . BYE' || ok=0
    check $e $img include-evaluate '12 1 2 3 ' "S\" $ev\" INCLUDED
7 . BYE" || ok=0
    # 779 (relf): what a counted string cannot hold is refused, a word and a string both - 259 characters from DUP ran DUP
    check $e $img long-token '7 Over 255 characters' "$build
7 . 0 N !  S\" 5 DUP\" +S 97 256 +N RUN . .
BYE" || ok=0
    check $e $img long-string 'Over 255 characters' "$build
0 N !  S\" S\" +S QS 97 300 +N QE S\"  . DROP\" +S RUN
BYE" || ok=0
    check $e $img long-string-compiled 'Over 255 characters' "$build
0 N !  S\" : T S\" +S QS 97 300 +N QE S\"  . DROP ; T\" +S RUN
BYE" || ok=0
    check $e $img include-itself 'Includes too deep' "S\" $self\" INCLUDED
7 . BYE" || ok=0
    # 783 (the owner): output that cannot be written ends the run with a message and a status; it was lost, the status 0
    out=$(echo '7 . BYE' | timeout 60 ./$e $img 2>&1 > /dev/full); st=$?
    [ "$st $out" = '74 relf: cannot write output' ] || { echo "$N $e: full-disk FAILED - status $st: $out"; fail=1; ok=0; }
    out=$(timeout 120 ./$e $img < "$leak" 2>&1 | tail -n 1)
    [ "$out" = "7 " ] || { echo "$N $e: uncaught FAILED - $(printf '%s' "$out" | cut -c1-100)"; fail=1; ok=0; }
    [ $ok = 1 ] && echo "$N $e: ok"
done
exit $fail

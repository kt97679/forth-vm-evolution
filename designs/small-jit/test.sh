#!/bin/sh
# test.sh - `make test` in a design's directory: each engine built here runs its image - a definition, a call, a number
# printed; THROW and CATCH across the JIT's levels (forth-vm-evolution's Iteration 672, relf's report - its Iteration
# 942): a THROW in native code, or in an interpreter nested under it, whose CATCH is an outer interpreter's, goes on
# after that CATCH - the C stack unwound to it - and an uncaught one, many times over, frees what it left. forth32 and
# forth-libc too where they are built (forth-arm is another machine's). Nothing outside the design's directory is read.
# (forth-vm-evolution's tools/design-test.sh, Iteration 774; designs/test.sh ran them all from the top until 773.)
cd "$(dirname "$0")" || exit 1
N=$(basename "$(pwd)")
fail=0
leak=$(mktemp) || exit 1
trap 'rm -f "$leak"' EXIT
{ echo ': T ABORT ;'; i=0; while [ $i -lt 30000 ]; do echo T; i=$((i + 1)); done; echo '7 . BYE'; } > "$leak"
check() {   # check ENGINE IMAGE NAME EXPECTED INPUT - the output must hold EXPECTED
    out=$(printf '%s\n' "$5" | timeout 60 ./"$1" "$2" 2>&1)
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
    out=$(timeout 120 ./$e $img < "$leak" 2>&1 | tail -n 1)
    [ "$out" = "7 " ] || { echo "$N $e: uncaught FAILED - $(printf '%s' "$out" | cut -c1-100)"; fail=1; ok=0; }
    [ $ok = 1 ] && echo "$N $e: ok"
done
exit $fail

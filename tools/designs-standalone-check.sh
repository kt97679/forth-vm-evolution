#!/bin/sh
# tools/designs-standalone-check.sh [NAME...] - each design's directory stands alone (Iteration 774, the owner: each
# winning design in its own directory, self-hosted, usable without forth-vm-evolution). Each designs/NAME (default all
# ten) copied alone into an empty directory, then there: no `..` path and no absolute path into a repository in its
# Makefile or scripts; make (forth), make forth32, make test (every engine built), make tight; make forth-libc where its
# Makefile has it; make selfhost selfhost32 where it has them (a design TRANSLATOR-BUILT names has none - said); make
# forth-arm for a clang design without the JIT, run under qemu-arm when there is one (a GCC design's is built on the ARM
# host by its own GCC - said, not built). One line a design; exit 1 if any failed. As the build user, from the top.
# About a minute a design (the self-hosting): run it detached for all ten.
set -u
cd "$(dirname "$0")/.." || exit 1
NAMES=${*:-$(cd designs && for d in */; do [ -f "$d/record.json" ] && echo "${d%/}"; done)}
W=$(mktemp -d) || exit 1
trap 'rm -rf "$W"' EXIT
fail=0
for n in $NAMES; do
    [ -f "designs/$n/Makefile" ] || { echo "$n: FAIL - no designs/$n"; fail=1; continue; }
    A=$W/$n.alone; mkdir -p "$A"; cp -r "designs/$n" "$A/"; D=$A/$n; L=$W/$n.log; did=; bad=
    ( cd "$D" && make -s clean > /dev/null 2>&1 )
    leak=$(grep -n -E '(^|[^.])\.\./|/home/|forth-vm-evolution/' "$D/Makefile" "$D"/*.sh 2> /dev/null | grep -v '^[^:]*:[0-9]*:#' | head -n 1)
    [ -z "$leak" ] || bad="$bad; a path outside it: $(echo "$leak" | cut -c1-80)"
    step() {   # LABEL TARGET... - make in the copy, alone
        if ( cd "$D" && make -s "$@" ) >> "$L" 2>&1; then did="$did $1"; else bad="$bad; make $* FAILED ($(tail -n 1 "$L" | cut -c1-60))"; fi
    }
    step forth forth; step forth32 forth32
    grep -q '^forth-libc:' "$D/Makefile" && step forth-libc forth-libc
    step test test; step tight tight
    if grep -q '^selfhost:' "$D/Makefile"; then
        step selfhost selfhost selfhost32
        [ "$(grep -c ' ok - rebuilt from source byte for byte' "$L")" -ge 2 ] || bad="$bad; selfhost: not both widths ok"
    elif grep -q "^$n " designs/TRANSLATOR-BUILT 2> /dev/null; then did="$did (translator-built: no selfhost)"
    else bad="$bad; no selfhost rules, and TRANSLATOR-BUILT does not name it"; fi
    # 778: by the other compiler, as designs/README.md says - trim-source.py had cut GCC's branch out of clang's designs
    # (776: all ten stopped on rt_errno); portable-arm's -fno-crossjumping is GCC's own
    O=gcc; grep -q '^CC = clang' "$D/Makefile" || O=clang
    # 786: asked of the compiler, not one flag known by name - a GCC design may have several clang refuses
    F=$(cd "$D" && make -n -B forth CC=$O 2> /dev/null | tr ' ' '\n' | grep -e '^-f[a-z]' | sort -u | tr '\n' ' ')
    if command -v $O > /dev/null && ! echo 'int x;' | $O $F -x c -c -o /dev/null - 2> /dev/null; then did="$did (by $O: it has not the design's flags)"
    elif command -v $O > /dev/null; then
        ( cd "$D" && make -s clean ) > /dev/null 2>&1
        if ( cd "$D" && make -s forth forth32 test CC=$O CC32=$O ) >> "$L" 2>&1; then did="$did by-$O-too"; else bad="$bad; make CC=$O FAILED ($(tail -n 1 "$L" | cut -c1-60))"; fi
        ( cd "$D" && make -s clean ) > /dev/null 2>&1
    fi
    if [ ! -f "$D/src/jit.c" ] && [ ! -f "$D/src/jitgen.c" ] && command -v aarch64-linux-gnu-gcc > /dev/null && command -v qemu-aarch64 > /dev/null; then
        # 776: "any host" had never been tried - the C did not compile on one: the C library's build for 64-bit ARM, run
        if ( cd "$D" && rm -f forth-libc && make -s forth-libc CC='aarch64-linux-gnu-gcc -static' ) >> "$L" 2>&1; then
            o=$(cd "$D" && printf ': SQ DUP * ; 7 SQ .\nS" /dev/null" 2 OPEN-FILE . DROP 9 ALLOCATE . FREE .\nBYE\n' | timeout 60 qemu-aarch64 ./forth-libc image.img 2>&1 | tr -d '\r' | tr '\n' ' ')
            case $o in *"49 OK 0 0 0 OK"*) did="$did forth-libc-on-ARM64-under-qemu" ;; *) bad="$bad; forth-libc on ARM64: $(echo "$o" | cut -c1-60)" ;; esac
        else bad="$bad; forth-libc for ARM64 does not build"; fi
        rm -f "$D/forth-libc"
    fi
    if grep -q '^forth-arm:' "$D/Makefile"; then
        if grep -q '^CCARM = clang' "$D/Makefile"; then
            step forth-arm forth-arm
            if [ -x "$D/forth-arm" ] && command -v qemu-arm > /dev/null; then
                o=$(cd "$D" && printf ': SQ DUP * ; 7 SQ . BYE\n' | timeout 60 qemu-arm ./forth-arm image32.img 2>&1)
                case $o in *49*) did="$did forth-arm-under-qemu" ;; *) bad="$bad; forth-arm under qemu-arm: $(echo "$o" | tail -n 1 | cut -c1-60)" ;; esac
            fi
        else did="$did (forth-arm: its GCC on the ARM host)"; fi
    fi
    if [ -z "$bad" ]; then echo "$n: ok -$did"; else echo "$n: FAIL${bad}"; fail=1; fi
done
exit $fail

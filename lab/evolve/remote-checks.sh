#!/bin/sh
# lab/evolve/remote-checks.sh probe|start|gather|stop|clean CHAIN [nowait] - the previous front
# measured on other machines alongside a seed chain (Iteration 315; the hosts in
# lab/evolve/REMOTES; results/drafts/runner-protocol.md). next-run.sh and chainctl.py call it:
#
#   probe   in the foreground, at a chain's start: each host tried (ssh, no password asked);
#           one that does not answer is said here and skipped
#   (Iteration 315: every host builds the stages - prebuilt too: evolve.py's setup refuses an
#   incomplete build/, and the test's prebuilt host failed so; the first run would have on dream)
#   start   in the seed step, before the evolution: a sample of the previous front
#           (xcheck.py --sample, and for prebuilt the laptop's binaries), the commit as a
#           bundle, copied to HOST:fve-xcheck/CHAIN/ and run there detached, to a deadline.
#           Iteration 379: only the sampling before the evolution (it builds on the laptop's
#           CPUs, which the run's timings need); the copying and starting go to remote/launch.sh,
#           in the background - seed 57's run waited 52 minutes for them, 38 of it the Tegra's
#   gather  at the chain's end (chainctl.py pack): each host's results copied back,
#           xcheck.py --report into CHAIN/remote/HOST.md, the host's directory removed - a
#           host not done waits until its own deadline, unless nowait (stopped, interrupted)
#   stop    each host's run ended - by its process group, not by name
#   clean   (Iteration 628) each host's fve-xcheck emptied of this chain and every earlier one - gather's last step,
#           and probe's first (the earlier chains' only); by hand, the same as gather's
#
# Iteration 429 (the owner: the Tegra slow, its checks in parallel with everything, never slowing it): with
# RUN_UNTIL (next-run.sh's evolution deadline, epoch seconds) no check's deadline lies past the evolution's end
# less 5 minutes - so gather, after the re-measure, never waits on a host; minutes "run" in REMOTES - all the time
# the evolution has left (after the host's earlier checks); a check with under 15 minutes left is skipped.
#
# Iteration 381 (the owner): probes - each host's connection timed, each check's copy timed with
# its bytes (remote/HOST-HOW/transfer.txt), and the host's load at the check's start and every 30 s
# while it runs (load-start.txt, load.log): both appended to the host's report by gather.
#
# Iteration 570 (the owner: the Tegra's clang designs built on the laptop): prebuiltarm - the sample's clang designs
# cross-built here for ARMv7 (xcheck.py --arm; lld, libc6-dev-armhf-cross, libgcc-13-dev-armhf-cross installed), shipped;
# s6 and the GCC designs built there, by the host's GCC - every ARM engine without the C library (rt-linux-armv7.c).
#
# Iteration 790 (the owner: one command, not a script beside it): --ready DIR in a line's options - nothing sampled or built
# here: DIR (from the repository's top) has the line's designs.json and bins.tar.gz, made before the bundle was
# (notebook/drafts/arm-ready.sh), so a laptop without lld measures clang's ARM engines too. next-run.sh checks them at the start.
#
# Never costs the chain: whatever fails is a line in CHAIN/steps and the next host goes on.
# SSH and SCP may name stand-ins (the tests), and REMOTES_FILE the hosts' file (Iteration 379).
set -u
CMD=${1:-}; CHAIN=${2:-}; NOWAIT=${3:-}
[ -n "$CMD" ] && [ -d "$CHAIN" ] || { echo "usage: remote-checks.sh probe|start|gather|stop|clean CHAIN [nowait]" >&2; exit 2; }
REPO=$(cd "$(dirname "$0")/../.." && pwd)
CONF=${REMOTES_FILE:-$( [ -d "${NOTEBOOK:-$REPO/notebook}/run" ] && echo "${NOTEBOOK:-$REPO/notebook}/run/REMOTES" || echo "$REPO/lab/evolve/REMOTES")}   # 768: notebook/run/ after the switch
SSH=${SSH:-ssh}; SCP=${SCP:-scp}
O="-o BatchMode=yes -o ConnectTimeout=10 -o ControlMaster=auto -o ControlPath=/tmp/fve-ssh-%C -o ControlPersist=120"   # 379: one connection a host
R=$CHAIN/remote
RDIR=fve-xcheck/$(basename "$CHAIN")
note() { echo "remote $1: $2" >> "$CHAIN/steps"; echo "next-run: remote $1: $2"; }
conf() { sed -n '/^[^#]/p' "$CONF" 2>/dev/null; }
# Iteration 628 (the owner: "proper cleanup on both rage and dream" after the run). gather removed each line's directory
# once, its failure unsaid, and a chain cut off before its gather (seed 87's crash) left its directories and could leave
# its processes; nothing said what a host kept. clean: on each host, the chain directories under fve-xcheck in range -
# MODE "upto" this chain's and every earlier chain's (by name, chain-YYYYMMDD-HHMMSS: one chain at a time, so an earlier
# one is over), "before" the earlier ones only - their processes stopped first (by working directory, TERM then KILL),
# never a process with a terminal - a shell the owner left there -, the directories removed, fve-xcheck removed when empty; anything else there, and a later chain's, left as it is. One
# line a host in CHAIN/steps: what went, what fve-xcheck keeps, the home's free space. The script goes on ssh's stdin.
clean_script() {
    cat << 'EOS'
mode=$1; cur=$2; cd || exit 1
free() { df -Pk . 2> /dev/null | awk 'NR == 2 {printf "%d MB free in the home", $4 / 1024}'; }
[ -d fve-xcheck ] || { echo "nothing there (no fve-xcheck); $(free)"; exit 0; }
B=$(cd fve-xcheck && pwd -P); c1=${cur%-*}; c2=${cur#*-}
take() {
    case $1 in chain-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9][0-9][0-9]) ;; *) return 1 ;; esac
    x=${1#chain-}; x1=${x%-*}; x2=${x#*-}
    [ "$x1" -lt "$c1" ] || { [ "$x1" -eq "$c1" ] && [ "$x2" -lt "$c2" ]; } && return 0
    [ "$mode" = upto ] && [ "$x1" -eq "$c1" ] && [ "$x2" -eq "$c2" ]
}
pids() {
    for p in /proc/[0-9]*; do
        w=$(readlink "$p/cwd" 2> /dev/null) || continue
        case $w in "$B"/*) ;; *) continue ;; esac
        d=${w#"$B"/}; d=${d%%/*}; take "$d" && [ "${p#/proc/}" != "$$" ] || continue
        st=$(cat "$p/stat" 2> /dev/null) || continue; set -- ${st##*) }; [ "${5:-1}" = 0 ] && echo "${p#/proc/}"
    done
}
k=$(pids | wc -l)
if [ "$k" -gt 0 ]; then kill -TERM $(pids) 2> /dev/null; sleep 3; q=$(pids); [ -n "$q" ] && kill -KILL $q 2> /dev/null; sleep 1; fi
n=0; kb=0
for d in "$B"/chain-*; do
    [ -d "$d" ] && take "$(basename "$d")" || continue
    s=$(du -sk "$d" 2> /dev/null | cut -f1); rm -rf "$d" && { n=$((n + 1)); kb=$((kb + ${s:-0})); }
done
rmdir "$B" 2> /dev/null
if [ -d "$B" ]; then left="fve-xcheck keeps: $(ls -A "$B" | tr '\n' ' ' | sed 's/ $//' | cut -c1-160)"; else left="fve-xcheck removed"; fi
command -v readlink > /dev/null || left="$left (no readlink: processes not looked for)"
echo "$n chain directories removed ($((kb / 1024)) MB), $k processes stopped; $left; $(free)"
EOS
}
clean() {
    c=$(basename "$CHAIN"); c=${c#chain-}
    case $c in [0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9][0-9][0-9]) ;;
        *) note all "clean: $(basename "$CHAIN") is not a chain's name - nothing cleaned"; return 0 ;; esac
    for host in $(sort -u "$R/hosts" 2> /dev/null); do
        r=$(clean_script | $SSH $O "$host" "sh -s $1 $c" 2> /dev/null | tail -n 1)
        note "clean $host" "${r:-could not be reached - left as it was}"
    done
}

case $CMD in
probe)
    conf | grep -q . || exit 0
    mkdir -p "$R"; : > "$R/hosts"
    conf | while read -r host how n rounds minutes opts; do
        t0=$(date +%s%N)                                              # Iteration 381: the connection, timed
        if $SSH $O "$host" true < /dev/null > /dev/null 2>&1; then ms=$(( ($(date +%s%N) - t0) / 1000000 )); echo "$host $ms" >> "$R/connect"; echo "$host" >> "$R/hosts"; echo "next-run: remote $host answers in $ms ms - its check runs alongside the seed run"
        else note "$host" "does not answer (ssh, no password asked) - skipped"; fi
    done
    clean before ;;                                                   # 628: an earlier chain's leftovers, first
start)
    [ -s "$R/hosts" ] || exit 0
    rep=$(ls -d "$(dirname "$CHAIN")"/archived-*/build/evolve/report.md 2>/dev/null | sort | tail -1)
    # 795: a line with its designs in the bundle (--ready), or another line's (--from), samples no front
    [ -n "$rep" ] || ! conf | grep -v -e ' --ready ' -e ' --from ' | grep -q . || { note all "no archived front to sample - skipped"; exit 0; }
    git -C "$REPO" bundle create "$R/repo.bundle" HEAD > /dev/null 2>&1 || { note all "git bundle failed - skipped"; exit 0; }
    # Iteration 331: a check is a host and a mode - dream.lan has two (64-bit and 32-bit x86) -
    # each with its own directories; one host's checks run one after another (run.sh waits on the
    # host's lock), each deadline from its own start; the laptop waits at most their sum
    : > "$R/queued"
    L=$R/launch.sh                                                   # Iteration 379: the copying, in the background
    # 586: a line's remote start detached (cd || exit; run.sh &) - with 'cd && run.sh &' the backgrounded list's shell held
    # the ssh session until run.sh ended, so each line ran to its end inside the launch, one after another, and was noted
    # "started" only then: chain A's rage line, launched last, was not done at the pack; chain B's, first, held the rest
    printf '#!/bin/sh\n# the copying and starting of %s'"'"'s checks (remote-checks.sh start, Iteration 379)\n' "$(basename "$CHAIN")" > "$L"
    printf 'note() { echo "remote $1: $2" >> "%s/steps"; echo "next-run: remote $1: $2"; }\n' "$CHAIN" >> "$L"
    conf | while read -r host how n rounds minutes opts; do
        grep -qx "$host" "$R/hosts" || continue
        CHK=$host-$how; H=$R/$CHK; RD=$RDIR/$how; mkdir -p "$H"
        before=$(awk -v h="$host" '$1 == h {s += $2} END {print s + 0}' "$R/queued")
        if [ -n "${RUN_UNTIL:-}" ] && [ "${RUN_UNTIL:-0}" -gt 0 ]; then   # Iteration 429: never past the evolution's end
            left=$(( (RUN_UNTIL - $(date +%s)) / 60 - 5 - before ))
            if [ "$minutes" = run ] || [ "$minutes" -gt "$left" ]; then minutes=$left; fi
            [ "$minutes" -ge 15 ] || { note "$host-$how" "skipped - $minutes minutes left before the evolution's end"; continue; }
        elif [ "$minutes" = run ]; then minutes=120; fi                # no deadline given: as before
        echo "$host $minutes" >> "$R/queued"
        offset=$(( (before + minutes) * 60 ))                         # 379: the deadline counted from the start
        ses=1; case " $opts " in *" --sessions "*)                    # Iteration 591 (chain D): sessions repeated in the line
            ses=$(printf '%s\n' $opts | awk 'p {print; exit} $1 == "--sessions" {p = 1}')
            opts=$(printf ' %s' $opts | sed "s| --sessions $ses||") ;; esac
        sest=; [ "$ses" -gt 1 ] && sest=", up to $ses sessions"
        case " $opts " in *" --from "*)                               # Iteration 335: another check's designs
            frm=$(printf '%s\n' $opts | awk 'p {print; exit} $1 == "--from" {p = 1}')
            [ -s "$R/$host-$frm/designs.json" ] || { note "$CHK" "FAILED - its pair $host-$frm sampled nothing"; continue; }
            opts=$(printf ' %s' $opts | sed "s| --from $frm| --ids $R/$host-$frm/designs.json|") ;;
        esac
        rdy=; case " $opts " in *" --ready "*) rdy=$(printf '%s\n' $opts | awk 'p {print; exit} $1 == "--ready" {p = 1}') ;; esac   # 790
        set -- --n "$n" $opts
        case $how in prebuilt|prebuilt32|prebuilt64) set -- "$@" --bundle "$H/bins.tar.gz" ;;
            prebuiltarm) set -- "$@" --bundle "$H/bins.tar.gz" --arm ;; esac   # Iteration 570: clang's ARMv7 engines, built here
        if [ -n "$rdy" ]; then cp "$REPO/$rdy/designs.json" "$REPO/$rdy/bins.tar.gz" "$H/" > "$H/sample.log" 2>&1
        else (cd "$REPO" && python3 lab/evolve/xcheck.py --sample "$rep" "$H/designs.json" "$@") > "$H/sample.log" 2>&1; fi \
            || { note "$CHK" "FAILED - the sample (remote/$CHK/sample.log)"; continue; }
        w=$(sed -n 's/^xcheck: WARNING - //p' "$H/sample.log" | head -n 1); [ -z "$w" ] || note "$CHK" "WARNING - $w (remote/$CHK/sample.log)"   # 786
        rm -rf "$REPO"/build/evolve/xcheck-b-* "$REPO/build/evolve/xcheck-bundle"
        cat > "$H/run.sh" << RUN
#!/bin/sh
# $CHK's check of $(basename "$CHAIN") (lab/evolve/remote-checks.sh): $how, $rounds rounds, $minutes minutes from its start$sest
cd "\$(dirname "\$0")" || exit 1
W=\$(pwd); echo \$\$ > "\$W/pid"
# Iteration 381: the host's load - at the start, and every 30 s while this check runs
{ echo "start \$(date +%s)"; echo "nproc \$(nproc 2>/dev/null || grep -c ^processor /proc/cpuinfo)"; echo "loadavg \$(cat /proc/loadavg)"; ps -eo pcpu,comm --sort=-pcpu 2>/dev/null | sed -n '2,6p'; } > "\$W/load-start.txt" 2>&1
( while kill -0 \$\$ 2>/dev/null; do echo "\$(date +%s) \$(cut -d' ' -f1-3 /proc/loadavg)" >> "\$W/load.log"; sleep 30; done ) &
fail() { echo "\$*" > "\$W/FAILED"; echo 1 > "\$W/DONE"; exit 1; }
exec 9> "\$W/../.lock"; flock 9 || fail "the host's lock"          # one check at a time on a host
UNTIL=\$(( \$(date +%s) + $minutes * 60 ))
git clone -q "\$W/repo.bundle" "\$W/repo" || fail "the clone of the bundle failed"
cd "\$W/repo" || fail "no clone"
PRE=
LAYOUTS=1 bash tools/build-stages.sh > "\$W/build.log" 2>&1 || fail "build-stages.sh failed (build.log)"
case $how in prebuilt|prebuilt32|prebuilt64|prebuiltarm) mkdir -p "\$W/bins" && tar -xzf "\$W/bins.tar.gz" -C "\$W/bins" || fail "the binaries did not unpack"; PRE="--prebuilt \$W/bins/bin" ;; esac
if [ $how = prebuilt32 ]; then              # the 4-byte references this host cannot make
    cp "\$W"/bins/bin/build32/* build/ && touch build/s0-cell-32 build/s0-cell-s32.img build/k32-b.txt || fail "the 4-byte references did not install"
    export EVOLVE_CELL=4 EVOLVE_PREBUILT_REF="\$W/bins/bin/s6"
fi
# Iteration 591 (chain D): up to $ses sessions of the same designs, each its own out file (out.json, out-s2.json, ...) -
# another only while one as long as the last ends by the deadline
s=1; O=out.json; L=xcheck.log
while :; do
    t0=\$(date +%s)
    python3 lab/evolve/xcheck.py "\$W/designs.json" "\$W/\$O" --rounds $rounds --until \$UNTIL \$PRE > "\$W/\$L" 2>&1 || fail "xcheck.py failed (\$L)"
    t=\$(( \$(date +%s) - t0 )); echo "session \$s: \$t s, \$O" >> "\$W/sessions.txt"
    s=\$((s + 1)); [ \$s -le $ses ] || break
    [ \$(( \$(date +%s) + t )) -le \$UNTIL ] || { echo "session \$s not started: another of \$t s would end past the deadline" >> "\$W/sessions.txt"; break; }
    O=out-s\$s.json; L=xcheck-s\$s.log
done
echo 0 > "\$W/DONE"
RUN
        files="$R/repo.bundle $H/designs.json $H/run.sh"; case $how in prebuilt|prebuilt32|prebuilt64|prebuiltarm) files="$files $H/bins.tar.gz" ;; esac
        ndes=$(python3 -c 'import json, sys; d = json.load(open(sys.argv[1])); print(len(d.get("designs", d)) if isinstance(d, dict) else len(d))' "$H/designs.json" 2>/dev/null || echo '?')
        cat >> "$L" << LAUNCH
t0=\$(date +%s%N)
if $SSH $O "$host" "mkdir -p $RD" < /dev/null > "$H/ssh.log" 2>&1 && t1=\$(date +%s%N) \\
    && $SCP -q $O $files "$host:$RD/" >> "$H/ssh.log" 2>&1 && t2=\$(date +%s%N) \\
    && $SSH $O "$host" "cd $RD || exit 1; setsid nohup sh run.sh > run.log 2>&1 < /dev/null &" < /dev/null >> "$H/ssh.log" 2>&1 && t3=\$(date +%s%N); then
    b=\$(cat $files | wc -c)                                    # Iteration 381: the copy, timed
    tx=\$(awk -v b=\$b -v m=\$(( (t1 - t0) / 1000000 )) -v c=\$(( (t2 - t1) / 1000000 )) -v st=\$(( (t3 - t2) / 1000000 )) 'BEGIN { cs = c / 1000; printf "%.1f MB in %dm %02ds (%.0f KB/s); mkdir %d ms, start %d ms", b / 1048576, cs / 60, cs % 60, (cs > 0 ? b / 1024 / cs : 0), m, st }')
    echo "\$tx" > "$H/transfer.txt"
    echo \$(( \$(date +%s) + $offset )) > "$H/until"; echo "$host $RD" > "$H/where"
    note "$CHK" "started - $ndes designs, $how, $minutes minutes from its start$sest - copied \$tx"
else note "$CHK" "FAILED - copying or starting there (remote/$CHK/ssh.log)"; fi
LAUNCH
    done
    if [ -s "$L" ] && grep -q '^if ' "$L"; then                   # 379: the run does not wait for the network
        : > "$R/launched"
        nohup sh "$L" >> "$CHAIN/chain.log" 2>&1 < /dev/null &
        echo $! > "$R/launch.pid"                                  # 585: gather waits for it
        echo "next-run: remote checks sampled - copied and started in the background (remote/launch.sh); the run starts now"
    fi ;;
stop)
    for H in "$R"/*/; do
        [ -f "$H/until" ] || continue; CHK=$(basename "$H"); read -r host RD < "$H/where"
        $SSH $O "$host" "[ -f $RD/pid ] && kill -TERM -\$(cat $RD/pid) 2>/dev/null; true" < /dev/null > /dev/null 2>&1 \
            && note "$CHK" "stopped" || note "$CHK" "could not be reached to stop"
    done ;;
gather)
    # 585: a launch still copying and starting lines is waited for, at most LAUNCH_WAIT minutes (default 120), unless
    # stopped - in a chain with no seed step the laptop's step can end first: chain A's rage line was still starting at
    # the pack and was dropped without a word. A line that never started is said so.
    p=$(cat "$R/launch.pid" 2> /dev/null); w=$(( $(date +%s) + ${LAUNCH_WAIT:-120} * 60 ))
    if [ -z "$NOWAIT" ] && [ -n "$p" ]; then while kill -0 "$p" 2> /dev/null && [ "$(date +%s)" -lt "$w" ]; do sleep 30; done; fi
    for H in "$R"/*/; do
        [ -d "$H" ] && [ ! -f "$H/until" ] || continue; CHK=$(basename "$H")
        grep -q "^remote $CHK: FAILED" "$CHAIN/steps" 2> /dev/null || note "$CHK" "NOT STARTED - left out: its launch $( [ -n "$p" ] && kill -0 "$p" 2> /dev/null && echo still running || echo ended) at the gather (remote/$CHK/)"
    done
    for H in "$R"/*/; do
        [ -f "$H/until" ] || continue; CHK=$(basename "$H"); until=$(cat "$H/until"); read -r host RD < "$H/where"
        if [ -z "$NOWAIT" ]; then
            while [ "$(date +%s)" -lt $(( until + 300 )) ] && ! $SSH $O "$host" "[ -f $RD/DONE ]" < /dev/null > /dev/null 2>&1; do sleep 30; done
        fi
        for f in out.json run.log xcheck.log build.log FAILED DONE load.log load-start.txt; do $SCP -q $O "$host:$RD/$f" "$H/" > /dev/null 2>&1 || true; done
        for f in $($SSH $O "$host" "cd $RD 2> /dev/null && ls out-s*.json xcheck-s*.log sessions.txt 2> /dev/null" < /dev/null 2> /dev/null); do
            $SCP -q $O "$host:$RD/$f" "$H/" > /dev/null 2>&1 || true; done                       # 591: the further sessions
        $SSH $O "$host" "[ -f $RD/pid ] && kill -TERM -\$(cat $RD/pid) 2>/dev/null; rm -rf $RD" < /dev/null > /dev/null 2>&1 || true
        if [ -s "$H/out.json" ] && (cd "$REPO" && python3 lab/evolve/xcheck.py --report "$H/out.json") > "$R/$CHK.md" 2> "$H/report.log"; then
            {   # Iteration 381: how the check was copied, and the host's load while it ran
                echo; [ -s "$H/transfer.txt" ] && echo "Copied there: $(cat "$H/transfer.txt"); the connection $(awk -v h="$host" '$1 == h {print $2 " ms"}' "$R/connect" 2>/dev/null) at the chain's start."
                [ -s "$H/load.log" ] && awk -v np="$(sed -n 's/^nproc //p' "$H/load-start.txt" 2>/dev/null)" -v st="$(sed -n 's/^loadavg //p' "$H/load-start.txt" 2>/dev/null | cut -d' ' -f1)" -v top="$(sed -n '4,6p' "$H/load-start.txt" 2>/dev/null | awk '{printf "%s%s %s%%", (NR > 1 ? ", " : ""), $2, $1}')" \
                    '{n++; s += $2; if ($2 > m) m = $2} END {if (n) printf "The host'"'"'s load while the check ran: the 1-minute load average %.2f on average, %.2f at most, over %d samples 30 s apart%s; at its start %s, the busiest then: %s.\n", s / n, m, n, (np ? ", on " np (np == 1 ? " CPU" : " CPUs") : ""), st, top}' "$H/load.log"
            } >> "$R/$CHK.md"
            note "$CHK" "gathered - remote/$CHK.md$( [ -f "$H/FAILED" ] && echo ", though: $(cat "$H/FAILED")")"
        else note "$CHK" "FAILED - no results$( [ -f "$H/FAILED" ] && echo ": $(cat "$H/FAILED")") (remote/$CHK/)"; fi
        for o in "$H"/out-s*.json; do                               # 591: each further session its own report
            [ -s "$o" ] || continue; sn=$(basename "$o" .json); sn=${sn#out-}
            if (cd "$REPO" && python3 lab/evolve/xcheck.py --report "$o") > "$R/$CHK-$sn.md" 2>> "$H/report.log"; then
                note "$CHK" "session ${sn#s} gathered - remote/$CHK-$sn.md"
            else note "$CHK" "session ${sn#s} FAILED - no report (remote/$CHK/)"; fi
        done
        if [ -s "$H/sessions.txt" ]; then
            note "$CHK" "$(grep -c '^session [0-9]*:' "$H/sessions.txt") sessions measured$(grep -q 'not started' "$H/sessions.txt" && echo ' - the next not started: it would end past the deadline')"
        fi
    done
    for host in $(cat "$R/hosts" 2>/dev/null); do $SSH $O "$host" "rmdir $RDIR 2>/dev/null; rm -f $RDIR/.lock; rmdir $RDIR 2>/dev/null; true" < /dev/null > /dev/null 2>&1 || true
    done
    clean upto ;;                                                     # 628: whatever this chain and earlier ones left
clean) clean upto ;;
*) echo "remote-checks.sh: no command $CMD" >&2; exit 2 ;;
esac
exit 0

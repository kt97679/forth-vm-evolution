#!/bin/sh
# lab/evolve/test-pause.sh - next-run.sh's pause and resume, end to end (Iteration 750; the owner: "I may need to interrupt
# the laptop run today, please ensure you have logic to resume"). A throwaway repository - the real next-run.sh,
# chainctl.py, repeat-fits.sh and tools/clean-runs.sh, stubs for the build, the tests, the validation and the jail, and
# lab/evolve/tick.py, an experiment that sleeps - in a clone of this repository, and its chains run for real:
#   1. paused in its second step: nothing packed, the step cut short recorded; resumed by the next start of the same
#      bundle: the same chain directory, the first step not run again, the rest run, one archive at the end (done);
#   2. a crash (the chain's session killed with KILL) in the second step: the next start keeps it as paused (recover)
#      and resumes it - the same end;
#   3. paused, then another line started (as a new bundle's commit would be): the paused chain packed as stopped, the
#      new line started afresh;
#   4. stop on a paused chain: packed as stopped;
#   5. paused with every step done (waiting for the remote lines at its pack): the resume packs it, nothing run again;
#   6. (751, run before 5) paused with a bundle waiting in BUNDLES: the start resumes at the chain's commit, pulling nothing.
# About two minutes; not in run-tests.sh (it starts detached chains of its own - its RUNS, its lock - and waits for them).
# Run as the build user, never root (next-run.sh refuses root). Exit 0: PASS.
set -u
HERE=$(cd "$(dirname "$0")/../.." && pwd)
T=$(mktemp -d /tmp/test-pause-XXXXXX); trap 'pkill -KILL -f "$T/" 2>/dev/null; [ -n "${KEEP:-}" ] || rm -rf "$T"' EXIT   # KEEP=1: its directory kept
fail() { echo "test-pause: FAIL - $*"; for f in "$T"/repo/runs/chain-*/steps; do echo "== $f"; cat "$f"; done 2>/dev/null
         for f in "$T"/repo/runs/chain-*/chain.log; do echo "== $f (tail)"; tail -n 15 "$f"; done 2>/dev/null; exit 1; }
# the repository itself cloned (its commits; no new one made - a sandbox may not commit), this tree's four scripts over it
git clone -q "$HERE" "$T/repo" 2> /dev/null || fail "the clone of $HERE"
R=$T/repo; RUNS=$R/runs
for f in lab/evolve/next-run.sh lab/evolve/chainctl.py lab/evolve/repeat-fits.sh tools/clean-runs.sh; do cp "$HERE/$f" "$R/$f"; done
printf '#!/bin/sh\necho "build-stages: stub"\n' > "$R/tools/build-stages.sh"
printf '#!/bin/sh\necho "PASS: stub tests"\n' > "$R/tools/run-tests.sh"
printf 'import sys\nif "--validate" in sys.argv:\n    for i in range(7): print("stage%%d IDENTICAL" %% i)\n' > "$R/lab/evolve/evolve.py"
printf 'print("jail: stub ok")\n' > "$R/lab/evolve/test-jail.py"
printf 'import sys, time\nprint("tick: %%s s" %% sys.argv[1], flush=True); time.sleep(float(sys.argv[1])); print("tick: done")\n' > "$R/lab/evolve/tick.py"
: > "$R/lab/evolve/REMOTES"                                     # no remote line: the laptop's part alone
( cd "$R" && git add lab/evolve/tick.py ) || fail "tick.py not tracked"     # next-run.sh runs tracked tools only
LINE1='experiment tick.py 1 then experiment tick.py 12 then experiment tick.py 12 then experiment tick.py 1'
mkdir -p "$RUNS/archived-20260101-000000/build/evolve"; : > "$RUNS/archived-20260101-000000/build/evolve/db.jsonl"
# NEXT_RUN_PULLED: the pull is the laptop's (nothing to pull here); its one other duty before a start, the recover, by hand
# 768: the stand-in has no notebook/ - next-run.sh reads lab/evolve/REMOTES then; NOTEBOOK and REMOTES_FILE pinned to it
nr() { REPO=$R RUNS=$RUNS NOTEBOOK=$R/notebook REMOTES_FILE=$R/lab/evolve/REMOTES NEXT_RUN_PULLED=1 sh "$R/lab/evolve/next-run.sh" "$@" < /dev/null; }
start() { (cd "$R" && python3 lab/evolve/chainctl.py recover "$RUNS" "$R"); nr "$@"; }
newest() { ls -d "$RUNS"/chain-* 2>/dev/null | sort | tail -n 1; }
status() { sed -n 1p "$(newest)/status" 2>/dev/null; }
wait_for() {   # wait_for SECONDS WHAT COMMAND...
    w_=$1; shift; d_=$1; shift; t_=$(( $(date +%s) + w_ ))
    until "$@"; do [ "$(date +%s)" -lt "$t_" ] || fail "waited ${w_} s for $d_"; sleep 1; done; }
in_step2() { grep -q 'lab/evolve/tick.py 12' "$(newest)/chain.log" 2>/dev/null && grep -q '^ok lab/evolve/tick.py 1 ' "$(newest)/steps" 2>/dev/null \
             && grep -q 'tick: 12 s' "$RUNS/tick-$(cat "$(newest)/head")/tick.md" 2>/dev/null; }
is() { [ "$(status)" = "$1" ]; }
oks() { grep -c '^ok lab/evolve/' "$(newest)/steps"; }
archives() { ls "$RUNS"/forth-vm-evolution-chain-*.tar.gz 2>/dev/null | wc -l; }

# 1. pause in step 2, resume
start $LINE1 > "$T/start1.log" 2>&1 || fail "the first start ($(tail -n 3 "$T/start1.log"))"
wait_for 60 "chain 1 in its second step" in_step2
C1=$(newest)
nr pause > "$T/pause1.log" 2>&1 || fail "pause ($(cat "$T/pause1.log"))"
is paused || fail "status $(status) after the pause, not paused"
[ "$(archives)" = 0 ] || fail "an archive made at the pause"
grep -q '^paused in: lab/evolve/tick.py 12' "$C1/steps" || fail "the step cut short not recorded"
[ "$(oks)" = 1 ] || fail "$(oks) steps ok at the pause, not 1"
nr status 2>&1 | grep -q 'paused - 1 of 4 steps done' || fail "status does not say paused ($(nr status 2>&1 | tail -n 2))"
start $LINE1 > "$T/resume1.log" 2>&1 || fail "the resume ($(tail -n 3 "$T/resume1.log"))"
grep -q "resuming $(basename "$C1")" "$T/resume1.log" || fail "the start did not resume ($(tail -n 3 "$T/resume1.log"))"
[ "$(newest)" = "$C1" ] || fail "a new chain directory at the resume"
wait_for 90 "chain 1 done" is done
[ "$(oks)" = 4 ] || fail "$(oks) steps ok at the end, not 4"
[ "$(grep -c '^ok lab/evolve/tick.py 1 ' "$C1/steps")" = 2 ] || fail "the first step run again"
grep -q '^resumed: ' "$C1/steps" || fail "no resumed line"
[ -s "$C1/paused-seconds" ] || fail "no paused-seconds"
[ "$(archives)" = 1 ] || fail "$(archives) archives after chain 1, not 1"
tar -tzf "$(cat "$C1/archive")" | grep -c 'packs/forth-vm-evolution-tick-' | grep -qx 4 || fail "the archive does not hold 4 step packs"
echo "test-pause: 1 ok - paused in step 2 of 4, resumed in the same chain, the first step kept, one archive (done)"

# 2. a crash in step 2 (the session killed), recovered as paused, resumed
sleep 1; start $LINE1 > "$T/start2.log" 2>&1 || fail "the second start ($(tail -n 3 "$T/start2.log"))"
wait_for 60 "chain 2 in its second step" in_step2
C2=$(newest); [ "$C2" != "$C1" ] || fail "chain 2 is chain 1's directory"
pkill -KILL -s "$(cat "$C2/sid")" || fail "no session to kill"
gone() { ! (cd "$R" && python3 lab/evolve/chainctl.py alive "$RUNS"); }
wait_for 20 "the killed session gone" gone; is running || fail "status $(status) after the kill"
start $LINE1 > "$T/resume2.log" 2>&1 || fail "the start after the crash ($(tail -n 3 "$T/resume2.log"))"
grep -q 'Kept as paused' "$T/resume2.log" && grep -q "resuming $(basename "$C2")" "$T/resume2.log" \
    || fail "the crash not resumed ($(cat "$T/resume2.log" | tail -n 4))"
wait_for 90 "chain 2 done" is done
[ "$(oks)" = 4 ] || fail "$(oks) steps ok after the crash's resume, not 4"
[ "$(archives)" = 2 ] || fail "$(archives) archives after chain 2, not 2"
echo "test-pause: 2 ok - a crash in step 2 kept as paused at the next start, resumed, one archive (done)"

# 3. paused, then another line (or another bundle's commit - the same test): the paused chain packed as stopped, the new afresh
sleep 1; start $LINE1 > "$T/start3.log" 2>&1 || fail "the third start"
wait_for 60 "chain 3 in its second step" in_step2
C3=$(newest); nr pause > /dev/null 2>&1; is paused || fail "chain 3 not paused"
start experiment tick.py 1 then experiment tick.py 12 > "$T/start4.log" 2>&1 || fail "the start of another line ($(tail -n 3 "$T/start4.log"))"
grep -q 'not a resume' "$T/start4.log" || fail "the paused chain at another commit not said ($(tail -n 4 "$T/start4.log"))"
[ "$(sed -n 1p "$C3/status")" = stopped ] || fail "chain 3 is $(sed -n 1p "$C3/status"), not stopped"
C4=$(newest); [ "$C4" != "$C3" ] || fail "no new chain for bundle two"
echo "test-pause: 3 ok - paused, then another line: the paused chain packed as stopped, the new line started afresh"

# 4. stop on a paused chain
wait_for 60 "chain 4 in its second step" in_step2
nr pause > /dev/null 2>&1; is paused || fail "chain 4 not paused"
nr stop > "$T/stop4.log" 2>&1; is stopped || fail "stop on a paused chain left it $(status)"
[ "$(archives)" = 4 ] || fail "$(archives) archives after chain 4, not 4"
echo "test-pause: 4 ok - stop on a paused chain packs it (stopped)"

# 6. (751) paused, and a bundle in BUNDLES: the start resumes at the chain's commit, pulling nothing (a stand-in bundle
#    that git cannot read - pulled, the start would die)
nrp() { REPO=$R BUNDLES=$T/bundles RUNS=$RUNS sh "$R/lab/evolve/next-run.sh" "$@" < /dev/null; }
sleep 1; start $LINE1 > "$T/start6.log" 2>&1 || fail "the start of chain 6"
wait_for 60 "chain 6 in its second step" in_step2
C6=$(newest); nr pause > /dev/null 2>&1; is paused || fail "chain 6 not paused"
mkdir -p "$T/bundles"; echo 'not a bundle' > "$T/bundles/forth-vm-evolution-claude-iter9999-29991231-000000.bundle"
nrp $LINE1 > "$T/resume6.log" 2>&1 || fail "the start with a bundle there ($(tail -n 3 "$T/resume6.log"))"
grep -q 'no bundle pulled' "$T/resume6.log" && grep -q "resuming $(basename "$C6")" "$T/resume6.log" \
    || fail "a paused chain not resumed before the pull ($(tail -n 4 "$T/resume6.log"))"
wait_for 90 "chain 6 done" is done
echo "test-pause: 6 ok - paused with a newer bundle waiting: resumed at its own commit, nothing pulled (751)"

# 5. paused after its last step (the chain waiting for its remote lines at its pack): the resume only packs it
C5=$RUNS/chain-29991231-000000; cp -r "$C4" "$C5"; rm -f "$C5/archive" "$C5/sid"
grep -v -e '^paused' -e '^STOPPED' -e '^skipped' "$C4/steps" > "$C5/steps"
echo "ok lab/evolve/tick.py 12 over every run's database here, at $(cat "$C5/head") - a pack" >> "$C5/steps"
echo paused > "$C5/status"; date +%s > "$C5/paused-at"
start experiment tick.py 1 then experiment tick.py 12 > "$T/start5.log" 2>&1 || fail "the start of chain 5"
grep -q 'only its pack to make' "$T/start5.log" || fail "chain 5 not packed alone ($(tail -n 3 "$T/start5.log"))"
wait_for 30 "chain 5 packed" is done
[ -s "$C5/archive" ] && [ -f "$(cat "$C5/archive")" ] || fail "chain 5 has no archive"
echo "test-pause: 5 ok - paused with every step done: the resume packs it (done)"
echo "test-pause: PASS - pause and resume, a crash resumed, another line, stop when paused, a pause at the pack, no pull when paused"

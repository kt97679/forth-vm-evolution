#!/bin/sh
# tools/quiet-check.sh [BUNDLE] - this project's yes or no before tools/pull-bundle.sh moves the checkouts
# (Iteration 763): a chain runs the tree it started on, and a paused one resumes at its own commit (751) - so no pull
# while one runs or waits. Running: lab/evolve/chainctl.py alive, or the run lock held (762: alive once missed a
# running chain; the lock is held through every step); paused: chainctl.py paused; and no lab process. Exit 0: yes;
# 1: no, the reason on the last line.
RUNS=${RUNS:-$PWD/runs}
if python3 lab/evolve/chainctl.py alive "$RUNS" > /dev/null 2>&1; then echo "a chain is running in $RUNS - pull after its archive"; exit 1; fi
if [ -e "$RUNS/.lock" ] && command -v flock > /dev/null && ! flock -n "$RUNS/.lock" true; then
    echo "a run holds $RUNS/.lock - a chain's step is running; pull after its archive"; exit 1; fi
if python3 lab/evolve/chainctl.py paused "$RUNS" > /dev/null 2>&1; then
    echo "a chain is paused in $RUNS - it resumes at its own commit; finish it (sh lab/evolve/next-run.sh stop) first"; exit 1; fi
# 763: the processes running the lab's scripts (sh or python3 with the script as its argument) - not an editor or any
# command line that only names them
# 768: QUIET_PID - the caller's own process (next-run.sh pulling through kit/tools/pull-bundle.sh) not counted
p=$(ps -eo pid=,args= | awk -v me="${QUIET_PID:-}" '$1 == me { next } { i = ($2 ~ /(^|\/)(sh|dash|bash)$/ ? $3 : ($2 ~ /(^|\/)python3?(\.[0-9]+)?$/ ? ($3 == "-I" || $3 == "-u" ? $4 : $3) : "")); if (i ~ /lab\/evolve\/(next-run\.sh|evolve\.py|loadtest\.py|measure-ids\.py|xcheck\.py)$/) print }' | head -n 3)
if [ -n "$p" ]; then echo "lab processes are running: $(echo "$p" | tr '\n' ';' | cut -c1-200)"; exit 1; fi
echo "nothing running or paused in $RUNS"

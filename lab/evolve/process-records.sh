#!/bin/sh
# lab/evolve/process-records.sh N ITERATION - HANDOFF.md's "Processing a returned seed" step 6, its mechanical part, for
# seed N (Iteration 560; done by hand until seed 77 - at 372 a batch's citations were left behind). In order:
#   1. the batch: results/pending/ moved to results/applied-after-seedN/ - only when every patch its ORDER.md applies
#      is applied (git apply -R --check), else it stops - its citations followed in every .md, README.md's line renamed;
#   2. results/progress-by-run.md (progress-table.py);
#   3. the gene votes appended to results/gene-votes.md, the stopping line to results/stopping-series.md (STRIKE=ID,...
#      STRIKE_WHY='...' - Iteration 701: the records the chat has shown wrong left out, stopping.py --strike; its curve
#      computed so first, detached: stopping.py DB --seed N --strike ID --why TEXT --curve /tmp/process/curve.json) - each skipped
#      when the ledger already has seed N, so a second run adds nothing; the stopping line too for the confirmation run
#      (process-seed.sh's marker, PROCESS/confirmation - Iteration 573: no series run; confirm.py --append writes its
#      {"confirmation": N} line, which stopping.py passes over and a later confirmation run pools); the random baseline
#      (PROCESS/random): baseline.py --append's {"random": N} line, and no gene votes;
#   4. NEXT_METHOD='why' set: the next series' method line (from seed N+1, the extremes from every alive design) - a
#      method change (GOALS.md: the hours among it) restarts the count.
# DB= the seed pack's db.jsonl (default process-seed.sh's under /tmp/process). Commits nothing: prints what it did and
# what stays the chat's - the predictions, NEXT-RUN, HANDOFF.md, the PROGRESS entry. As the build user.
set -u
[ $# -ge 2 ] || { sed -n '2,12p' "$0"; exit 2; }
N=$1; I=$2; cd "$(dirname "$0")/../.." || exit 1
# 768 (the history's switch): the batch, the ledgers and the index are the notebook's - notebook/ (NOTEBOOK=)
NB=${NOTEBOOK:-$PWD/notebook}; [ -d "$NB/results" ] || { echo "process-records: no $NB/results - the private branch's checkout (kit/tools/project.sh setup)"; exit 1; }
DB=${DB:-$(ls /tmp/process/*-seed"$N"-*/pack/db.jsonl 2>/dev/null | head -1)}
RES=$(ls results/evolve-*-seed"$N".md 2>/dev/null | head -1)
[ -n "$RES" ] || { echo "process-records: no results/evolve-*-seed$N.md - draft-results.py first"; exit 1; }
[ -f "$DB" ] || { echo "process-records: no db.jsonl (DB=, or process-seed.sh first)"; exit 1; }
say() { echo "process-records: $*"; }

if [ -d "$NB/pending" ]; then                                                # 1. the batch (notebook/pending/ - results/pending/ before 768)
    # ORDER.md's lines say `git apply results/pending/X.patch` (written before the switch) or notebook/pending/X.patch
    P=$(sed -n 's|^ *git apply \(results/pending/[^ ]*\.patch\).*|\1|p; s|^ *git apply \(notebook/pending/[^ ]*\.patch\).*|\1|p' "$NB/pending/ORDER.md" | sed "s|^results/pending/|$NB/pending/|; s|^notebook/pending/|$NB/pending/|")
    [ -n "$P" ] || { say "notebook/pending/ORDER.md names no patch - left as it is"; exit 1; }
    # applied: each patch reverses cleanly, or - a later commit touched its lines - a commit says so (the convention:
    # "Iteration I: the after-seed-N batch applied"; master's subject, the notebook's message)
    C=$( { git log --format=%h -1 --grep="the after-seed-$N batch applied"; git -C "$NB" log --format=%h -1 --grep="the after-seed-$N batch applied"; } | head -n 1)
    for p in $P; do git apply -R --check "$p" 2> /dev/null || [ -n "$C" ] || { say "$p is not applied - apply the batch first"; exit 1; }; done
    [ -z "$C" ] || say "the batch applied at $C"
    [ ! -e "$NB/results/applied-after-seed$N" ] || { say "notebook/results/applied-after-seed$N exists already - pending left as it is"; exit 1; }
    git -C "$NB" mv pending "results/applied-after-seed$N" || exit 1
    git -C "$NB" grep -lz 'results/pending/' -- '*.md' | (cd "$NB" && xargs -0 -r sed -i \
        "s|results/pending/\([A-Za-z0-9._-]*-after-seed$N\.patch\)|results/applied-after-seed$N/\1|g; s|results/pending/ORDER\.md|results/applied-after-seed$N/ORDER.md|g")
    sed -i "s|^- \`pending/ORDER\.md\` - [^:]*:|- \`applied-after-seed$N/\` - the after-seed-$N batch, applied at seed $N's processing (Iteration $I):|" "$NB/results/README.md"
    say "the batch ($(echo $P | wc -w) patches) moved to notebook/results/applied-after-seed$N/, citations followed; README: $(grep -c "applied-after-seed$N/\`" "$NB/results/README.md") line"
    L=$(git -C "$NB" grep -lE 'results/pending/[A-Za-z0-9._-]+-after-seed[0-9]+\.patch' -- '*.md' | grep -vE '^(PROGRESS\.md|results/applied-after-seed[0-9]+/)' | tr '\n' ' ')
    [ -z "$L" ] || say "still citing results/pending/ (a batch queued behind? check): $L"
else
    say "no notebook/pending/ - no batch to move"
fi

python3 lab/evolve/progress-table.py > "$NB/results/progress-by-run.md" && say "notebook/results/progress-by-run.md written"   # 2.

PD=$(dirname "$(dirname "$(dirname "$DB")")")                              # process-seed.sh's markers (573)
if [ -f "$PD/random" ]; then say "seed $N is the random baseline - no gene votes (random designs vote for nothing)"   # 573
elif [ -f "$PD/portable" ]; then say "seed $N is the portable run - no gene votes (the JIT forced off would vote against every JIT gene)"   # 602
elif grep -q "^| $N | " "$NB/results/gene-votes.md"; then say "gene-votes.md has seed $N already - not appended"      # 3.
else python3 lab/evolve/review-checks.py votes "$RES" --seed "$N" --db "$DB" --ledger "$NB/results/gene-votes.md" --append > /dev/null &&
    say "gene votes appended: $(grep -c "^| $N | " "$NB/results/gene-votes.md") genes"; fi
if [ -f "$PD/random" ]; then if grep -q "\"random\": $N," "$NB/results/stopping-series.md"; then say "stopping-series.md has random $N already - not appended"
    else python3 lab/evolve/baseline.py "$DB" --seed "$N" --ledger "$NB/results/stopping-series.md" --append | grep '^The final front' | cut -c1-200 | sed 's/^/process-records: random line appended, no series line - /'; fi
elif [ -f "$PD/portable" ]; then if grep -q "\"portable\": $N," "$NB/results/stopping-series.md"; then say "stopping-series.md has portable $N already - not appended"   # 602
    else python3 lab/evolve/portable.py "$DB" --seed "$N" --ledger "$NB/results/stopping-series.md" --append | grep '^verdict' | sed 's/^/process-records: portable line appended, no series line - /'; fi
elif [ -f "$PD/confirmation" ]; then if grep -q "\"confirmation\": $N," "$NB/results/stopping-series.md"; then say "stopping-series.md has confirmation $N already - not appended"   # 573
    else python3 lab/evolve/confirm.py "$DB" --seed "$N" --ledger "$NB/results/stopping-series.md" --append | grep '^verdict' | sed 's/^/process-records: confirmation line appended, no series line - /'; fi
elif grep -q "\"seed\": $N," "$NB/results/stopping-series.md"; then say "stopping-series.md has seed $N already - not appended"
else python3 lab/evolve/stopping.py "$DB" --seed "$N" --ledger "$NB/results/stopping-series.md" $([ -f /tmp/process/curve.json ] && echo --curve /tmp/process/curve.json) ${STRIKE:+--strike "$STRIKE" --why "$STRIKE_WHY"} --append 2>&1 | grep -E '^verdict|^stopping.py' |
    sed 's/^/process-records: stopping: /'; fi

if [ -n "${NEXT_METHOD:-}" ]; then                                           # 4.
    M=$((N + 1))
    if grep -q "\"method\": \"from seed $M\"" "$NB/results/stopping-series.md"; then say "the method line from seed $M is there already"
    else python3 -c 'import json, sys; print(json.dumps(dict(method="from seed " + sys.argv[1], why=sys.argv[2], extremes="alive"), ensure_ascii=False))' \
        "$M" "$NEXT_METHOD" >> "$NB/results/stopping-series.md" && say "a new series from seed $M - its method line appended"; fi
fi
say "the chat's: the predictions scored and written, NEXT-RUN, HANDOFF.md, the PROGRESS entry, then make-bundle.sh"

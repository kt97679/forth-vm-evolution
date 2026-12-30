#!/bin/sh
# lab/evolve/process-followup.sh N ITERATION ROLES [ARCHIVE] - a returned follow-up chain's processing, its mechanical
# part, in one command (Iteration 615: 611's steps by hand, results/followup-pick-seed87.md's and
# results/followup-roles-seed87.md's). In order:
#   1. the archive unpacked as process-seed.sh unpacks it (OUT/chain-*, each pack in OUT/<pack>);
#   2. the chain's own lines - its NEXT-RUN line and head, the laptop's steps done and skipped, each remote line's
#      sessions - and each loadtest pack's step;
#   3. the readings laid out by session: chain-sessions.py OUT DEST/chain-followupN (kept, as results/chain-followup87);
#   4. the pooled pick: final-pick.py over every session -> DEST/followup-pick-seedN.md (its title and command, as 611's)
#      and its set as DEST/followup-pick-seedN.json (617: the next follow-up's PICK);
#   5. each role against its holder: lab/evolve/followup-roles.py -> OUT/roles.txt (PRED= the iteration whose predictions
#      it prints, HANDOFF= the handoff file, default results/handoff-relf-657.md, the final one - 657).
#   6. (Iteration 616) the rule after the follow-up: followup-roles.py --gain -> OUT/gain.txt - another portable run, or the
#      search stops (results/drafts/portable-plan-602.md, "After the follow-up").
# OUT/summary.md, printed at the end, is the screen to judge from. N: the portable run's seed (results/followup-seedN.md
# the list); ROLES: the handoff's portable roles, role=id,... (followup-roles.py); ARCHIVE: default the newest
# forth-vm-evolution-chain-*_tar.gz in /mnt/user-data/uploads. OUT=/tmp/followup, DEST=results - the rehearsal's another
# (results/drafts/followup-rehearsal-615.sh: 611's readings made into an archive, every output against 611's). About a
# minute, as the build user. A chain's measure-ids packs (713) go into the list first (lab/evolve/ids-records.py: C
# rewritten; IDS_SIZES=keep, laptop or all when the list was made before a change that moved bytes on purpose - ids-records.py
# --sizes, 750), and pool-sizes.py's findings into the summary. A chain paused and resumed (next-run.sh pause, 750) is one
# chain and one archive: its pauses are listed in the summary. The judgment stays in the chat: the roles (the owner's trades - 611),
# results/followup-roles-seedN.md, the package and designs/ when a role changes (pack-designs.py, export-designs.py).
set -u
N=${1:?N}; I=${2:?ITERATION}; ROLES=${3:?ROLES}
A=${4:-$(ls -t /mnt/user-data/uploads/*forth-vm-evolution-chain-*[_.]tar.gz 2>/dev/null | head -n 1)}   # 675: any prefix
cd "$(dirname "$0")/../.." || exit 1
# 768 (the history's switch): the list (results/followup-seedN.md) is master's, the readings, the pick and the handoff the
# notebook's - notebook/results/ (NOTEBOOK=)
NB=${NOTEBOOK:-$PWD/notebook}
O=${OUT:-/tmp/followup}; D=${DEST:-$NB/results}; C=results/followup-seed$N.md; K=$D/chain-followup$N; F=$D/followup-pick-seed$N.md
die() { echo "process-followup: STOP - $*"; exit 1; }
[ -f "$A" ] || die "no chain archive (ARCHIVE, or forth-vm-evolution-chain-*_tar.gz or .tar.gz in /mnt/user-data/uploads)"
[ -f "$C" ] || die "no $C"
[ ! -e "$K" ] || die "$K there already - remove it to lay the readings out again"
case $A in /*) ;; *) A=$PWD/$A ;; esac
rm -rf "$O"; mkdir -p "$O"; S=$O/summary.md
(cd "$O" && tar xzf "$A") 2> "$O/unpack.log" || die "cannot unpack $A ($O/unpack.log)"     # 1.
H=$(ls -d "$O"/chain-* 2>/dev/null | head -n 1); [ -n "$H" ] || die "no chain-* in $A"
for t in "$H"/packs/*.tar.gz; do [ -f "$t" ] || continue; p=$O/$(basename "$t" .tar.gz); mkdir -p "$p"; tar xzf "$t" -C "$p" || die "cannot unpack $t"; done
{                                                                                              # 2.
echo "# Seed $N's follow-up chain - $(basename "$A") (lab/evolve/process-followup.sh, Iteration $I)"
echo
echo "the chain at $(cat "$H/head" 2>/dev/null): $(grep -o 'experiment loadtest.py --ids [^ ]*' "$H/line" | sort | uniq -c | sed 's/^ *//') listed"
echo "the laptop: $(grep -c 'this step DONE' "$H/chain.log") steps done, $(ls "$O"/*-loadtest-*/pack/loadtest.md 2>/dev/null | wc -l) loadtest packs"
grep -h -E 'skipp|deadline|not started|FAIL|STOP|crash|Traceback' "$H/chain.log" | sed 's/^next-run: /  /' | cut -c1-200 | head -n 8
grep -h 'sessions measured' "$H/chain.log" | sed 's/^next-run: /  /'
grep -h -E '^(paused|resumed)' "$H/steps" 2> /dev/null | sed 's/^/  /' | cut -c1-200   # 750: a chain paused and resumed
python3 lab/evolve/remote-load.py "$H/remote" 2>/dev/null | sed 's/^/  /' | cut -c1-260   # 633: another load on a host (630)
for p in "$O"/*-pool-sizes-*/pack/pool-sizes.md; do [ -f "$p" ] || continue   # 713: a design pool-sizes.py names needs measuring
  echo "pool-sizes.py: $(grep -c '^{"' "$p") below its threshold - $(grep -E '^(JIT|built)' "$p" | tr '\n' ' ' | cut -c1-200)"
  grep '^- ' "$p" | head -n 8 | sed 's/^/  /'; done
echo
} > "$S"
w=$(grep -l '^written ids: ' "$O"/*-pool-sizes-*/pack/pool-sizes.md 2>/dev/null)  # 721: a pool-sizes.py --write list (chain D) - its
if [ -n "$w" ]; then                                                          # finds the laptop measured beside C's, into C first
  python3 lab/evolve/written-list.py "$C" $w > "$O/written-list.log" 2>&1 || die "written-list.py ($O/written-list.log)"
  cat "$O/written-list.log" >> "$S"
fi
m=$(ls "$O"/*-measure-ids-*/pack/measure-ids.md 2>/dev/null | sort)            # 713: the laptop's sizes and memory into the list
if [ -n "$m" ]; then                                                           # (oldest first: a design read more than once -
  python3 lab/evolve/ids-records.py ${IDS_SIZES:+--sizes "$IDS_SIZES"} "$C" $m > "$O/ids-records.log" 2>&1 \
      || die "ids-records.py ($O/ids-records.log)"                             # the median memory); C rewritten
  echo "the list's records from $(echo "$m" | wc -l) measure-ids pack(s): $(tail -n 1 "$O/ids-records.log")" >> "$S"
fi
python3 lab/evolve/chain-sessions.py "$O" "$K" > "$O/sessions.log" 2>&1 || die "chain-sessions.py ($O/sessions.log)"   # 3.
head -n 1 "$O/sessions.log" >> "$S"
ss=$(ls -d "$K"/s[0-9]* 2>/dev/null | sed 's/.*\/s//' | sort -n)                                # 4.
[ -n "$ss" ] || die "one session only - $K is flat; final-pick.py on it by hand"
if ! ls "$K"/s[0-9]*/loadtest.md > /dev/null 2>&1; then     # 796: a host alone was measured (the Tegra's 14 JIT builds) - no pick over three machines
    cat "$S"; echo "process-followup: DONE as far as it goes - the laptop timed nothing: the readings $K, the list's records $C; judge by the run's own rules"; exit 0
fi
also=$(for k in $ss; do [ "$k" = 1 ] || printf -- '--also-session %s/s%s ' "$K" "$k"; done)
python3 lab/evolve/final-pick.py "$C" "$K"/s1/loadtest.md "$K"/s1/*.out.json $also --json "$O/pick.json" > "$O/pick.out" 2>&1 \
    || die "final-pick.py ($O/pick.out)"
n() { ls "$K"/s[0-9]*/"$1" 2>/dev/null | wc -l; }
last=$(echo "$ss" | tail -n 1)
{ echo "# Seed $N's best beside the portable designs found before, re-measured on three machines, every session pooled (Iteration $I)"
  echo
  echo "\`python3 lab/evolve/final-pick.py $C $K/s1/loadtest.md $K/s1/*.out.json --also-session $K/s2 ... s$last\` - the laptop $(n loadtest.md) sessions (10 rounds), dream $(n dream.lan-prebuilt64.out.json) at 8-byte cells and $(n dream.lan-prebuilt32.out.json) at 4-byte, the Tegra $(n rage.lan-prebuiltarm.out.json) (lab/evolve/process-followup.sh). The roles against ${HANDOFF:-results/handoff-relf-657.md}: results/followup-roles-seed$N.md."
  echo
  cat "$O/pick.out"; } > "$F"
cp "$O/pick.json" "$D/followup-pick-seed$N.json"         # 617: the next follow-up's PICK (portable-followup.py)
X=; ls "$K"/s[0-9]*/rage*.out.json > /dev/null 2>&1 || X=--x86      # 794: no Tegra line ran - the two x86 classes alone
python3 lab/evolve/followup-roles.py "$C" "$K" $X --roles "$ROLES" --handoff "${HANDOFF:-$NB/results/handoff-relf-657.md}" \
    ${PRED:+--predictions "$PRED"} > "$O/roles.txt" 2>&1 || die "followup-roles.py ($O/roles.txt)"   # 5.
python3 lab/evolve/followup-roles.py "$C" "$K" $X --roles "$ROLES" --handoff "${HANDOFF:-$NB/results/handoff-relf-657.md}" --gain \
    > "$O/gain.txt" 2>&1 || die "followup-roles.py --gain ($O/gain.txt)"                     # 6. (616) the rule after the follow-up
{ echo; echo "the pick: $F (OUT/pick.json); its set:"; grep '^| [0-9]' "$O/pick.out" | cut -c1-160 | head -n 16
  echo; cat "$O/roles.txt"; echo; cat "$O/gain.txt"; } >> "$S"
cat "$S"
echo "process-followup: DONE - $S; the readings $K, the pick $F; judge the roles, then notebook/results/followup-roles-seed$N.md"

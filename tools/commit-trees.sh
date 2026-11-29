#!/bin/sh
# tools/commit-trees.sh MESSAGE - a session's commit in the three-branch layout (Iteration 768, the history's switch:
# results/drafts/history-rework-756.md). Each tree is committed apart, as the replay split the old commits:
#   master (the main tree) first - MESSAGE's first line and its Co-Authored-By trailers (the public history's policy,
#     subject+coauthor - decision 2), so write the subject for the public;
#   then notebook/ (the branch private) - MESSAGE whole and the trailers `Code: <master's commit>` and, with kit/,
#     `Shared: <the kit's commit>`, as the replay's private commits have them.
# kit/ is not committed here: the kit's changes are their own commits, made in kit/ (it is shared with other projects).
# A tree with nothing to commit is left as it is; nothing in either - said, exit 0. As the build user, from the
# repository's top. NOTEBOOK= another checkout of the private branch (the tests). Exit 1: a commit failed.
set -u
M=${1:?commit-trees.sh MESSAGE}
NB=${NOTEBOOK:-$PWD/notebook}
[ -e "$NB/.git" ] || { echo "commit-trees: no $NB - the private branch's checkout (kit/tools/project.sh setup)"; exit 1; }
[ "$(git rev-parse --show-toplevel 2>/dev/null)" = "$PWD" ] || { echo "commit-trees: run from the repository's top"; exit 1; }
subj=$(printf '%s\n' "$M" | sed 1q)
tr=$(printf '%s\n' "$M" | grep -i '^Co-Authored-By:' || true)
n=0
git add -A || exit 1
if git diff --cached --quiet; then echo "commit-trees: master - nothing to commit"
else
    { printf '%s\n' "$subj"; [ -z "$tr" ] || printf '\n%s\n' "$tr"; } | git commit -q -F - || { echo "commit-trees: master's commit failed"; exit 1; }
    echo "commit-trees: master $(git log --oneline -1 | cut -c1-110)"; n=$((n + 1))
fi
git -C "$NB" add -A || exit 1
if git -C "$NB" diff --cached --quiet; then echo "commit-trees: notebook - nothing to commit"
else
    k=; [ -e kit/.git ] && k=$(git -C kit rev-parse HEAD)
    printf '%s\n' "$M" | git interpret-trailers --trailer "Code: $(git rev-parse HEAD)" ${k:+--trailer "Shared: $k"} | git -C "$NB" commit -q -F - \
        || { echo "commit-trees: the notebook's commit failed"; exit 1; }
    echo "commit-trees: notebook $(git -C "$NB" log --oneline -1 | cut -c1-110)"; n=$((n + 1))
fi
[ "$n" -gt 0 ] || echo "commit-trees: nothing to commit in either tree"
exit 0

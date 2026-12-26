#!/usr/bin/env python3
"""lab/evolve/nbpath.py [path OLD ... | where] - where a file of the old one-tree layout lives now (Iteration 768, the
history's switch: the repository's three branches - master public in the main tree, `private` checked out at notebook/,
`shared` (the kit) at kit/). The map is the replay's (tools/migrate/replay.py's MAP and KIT.draft), so a path written
before the switch, in a document or a NEXT-RUN line, still finds its file:

  public, unchanged      everything master holds, results/evolve-*.md and results/followup-seed*.md among it
  notebook/drafts/       results/drafts/            notebook/pending/     results/pending/
  notebook/run/NEXT-RUN  lab/evolve/NEXT-RUN        notebook/run/REMOTES  lab/evolve/REMOTES
  notebook/<the same>    every other private path: results/* (the ledgers, the lists, the records by id), PROGRESS.md,
                         HANDOFF*.md, GOALS.md, RELF.md, article/, tools/publish/, the session tools
  kit/<the same>         prompts/, tools/{wait-for,kit,project,pull-bundle,test-pull-bundle,test-project}.sh
  notebook/tools/        tools/disposable.sh, tools/migrate/ - the kit's until 771 (the owner: the kit trimmed), so
                         kit/tools/disposable.sh and kit/tools/migrate/ of 768-770's documents map there too

NOTEBOOK= and KIT= override the two directories (the tests; a scratch tree's batch-check); by default they are notebook/
and kit/ at the repository's top. A public checkout has neither: notebook() is then a path that does not exist, and a
reader of the notebook's files finds none (results_glob() returns master's alone).

  python3 lab/evolve/nbpath.py path results/stopping-series.md lab/evolve/NEXT-RUN   -> one path a line
  python3 lab/evolve/nbpath.py where                                                 -> NOTEBOOK=... KIT=..."""
import fnmatch, glob, os, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
PUBLIC_RESULTS = ('evolve-*.md', 'followup-seed*.md')          # the records master keeps (decision 1, Iteration 758)
RENAMED = [('results/drafts/', 'drafts/'), ('results/pending/', 'pending/'),
           ('lab/evolve/NEXT-RUN', 'run/NEXT-RUN'), ('lab/evolve/REMOTES', 'run/REMOTES')]
PRIVATE = ('PROGRESS.md', 'GOALS.md', 'RELF.md', 'INDEX.md', 'history-map.txt', 'tools/setup-sandbox.sh', 'tools/make-bundle.sh', 'tools/handoff-check.py',
           'tools/disposable.sh')                                  # 771: disposable.sh and tools/migrate/ out of the kit
PRIVATE_GLOBS = ('HANDOFF*.md',)
PRIVATE_DIRS = ('article/', 'tools/publish/', 'tools/migrate/', 'results/')
KIT_FILES = tuple('tools/%s' % f for f in ('wait-for.sh', 'kit.sh', 'project.sh', 'pull-bundle.sh',
                                            'test-pull-bundle.sh', 'test-project.sh'))
KIT_DIRS = ('prompts/',)
MOVED = [('kit/tools/disposable.sh', 'tools/disposable.sh'), ('kit/tools/migrate/', 'tools/migrate/')]   # 771: 768-770's kit paths


def notebook():
    return os.environ.get('NOTEBOOK') or os.path.join(ROOT, 'notebook')


def kit():
    return os.environ.get('KIT') or os.path.join(ROOT, 'kit')


def side(old):
    """'master', 'private' or 'shared' for a path of the old layout (relative to the top)."""
    p = old[2:] if old.startswith('./') else old
    if p in KIT_FILES or p.startswith(KIT_DIRS): return 'shared'
    if p.startswith('results/') and '/' not in p[8:] and any(fnmatch.fnmatch(p[8:], g) for g in PUBLIC_RESULTS):
        return 'master'
    if any(p == a or (p + '/').startswith(a) for a, _ in RENAMED): return 'private'   # 783: a directory without its slash too
    if p in PRIVATE or p.startswith(PRIVATE_DIRS) or any(fnmatch.fnmatch(p, g) for g in PRIVATE_GLOBS): return 'private'
    return 'master'


def rel(old):
    """the path inside its own tree: the notebook's renamed, the rest as they were."""
    p = old[2:] if old.startswith('./') else old
    for a, b in RENAMED:
        if p + '/' == a: return b.rstrip('/')           # 783: `results/pending`, batch-check.sh's default, was notebook/results/pending
        if p == a or p.startswith(a): return b + p[len(a):]
    return p


def moved(p):
    """771: a kit path of 768-770 whose file the notebook holds now -> its absolute path; else None."""
    for a, b in MOVED:
        if p == a or p.startswith(a): return os.path.join(notebook(), b + p[len(a):])
    return None


def path(old):
    """an old-layout path (relative to the top, or absolute under it) -> its absolute path now."""
    if os.path.isabs(old):
        r = os.path.relpath(old, ROOT)
        if r.startswith('..'): return old                                           # outside the tree
        if r.startswith(('notebook/', 'kit/')): return moved(r) or old              # new already (771: or moved since)
        old = r
    m = moved(old[2:] if old.startswith('./') else old)
    if m: return m
    s = side(old)
    base = {'master': ROOT, 'private': notebook(), 'shared': kit()}[s]
    return os.path.join(base, rel(old))


def results(*names):
    """a private results file: notebook/results/NAME."""
    return os.path.join(notebook(), 'results', *names)


def results_glob(pattern):
    """results/PATTERN in both trees, master's first, each sorted - a reader of every results file."""
    return sorted(glob.glob(os.path.join(ROOT, 'results', pattern))) + sorted(glob.glob(os.path.join(notebook(), 'results', pattern)))


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['path'] and len(a) > 1:
        for x in a[1:]: print(path(x))
    elif a == ['where']:
        print('NOTEBOOK=%s KIT=%s' % (notebook(), kit()))
    else:
        sys.exit(__doc__)

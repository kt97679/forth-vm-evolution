#!/usr/bin/env python3
"""tools/design-flags.py DIR [NAME...] - a design's compiler flags outside its genome, written into its Makefile (Iteration
778). FLAGS: what lab/evolve/flags-speed.py passed on the laptop - at most 1.01 of the time without them at both cell
widths (2026-12-25, clang 23.1.6; notebook/results/flags-speed-778.md). `FLAGS = ...` after the compiler's line, $(FLAGS)
first in the commands of forth and forth32 - the two builds measured; forth-libc and forth-arm stay as they were. A name
the table has not: any FLAGS taken out. `make FLAGS=` builds without them. Run by tools/selfhost-ship.sh, after a fresh
export too; a second run changes nothing. GCC's names
for the vectorizer's switches, which clang takes too (the same bytes as its own), so `make CC=gcc` still builds.

DISPATCH (Iteration 782; notebook/results/seed100-compilers-782.md): clang's designs but the ones of ONE - a dispatch jump of
its own for every instruction, as clang 18 and 20 give without asking, 19, 22 and 23 not: portable-fastest 1.2 to 1.8
times slower by those. Each command asks its own compiler first; where it does not know the options (clang 18, GCC)
nothing is added, and the bytes are the measured ones. A design built with clang's -flto (786) has its engine compiled at
the link, so there the linker's plugin is told too: DISPATCHL. A record of the search's since 778 has its flags among its
genes: FLAGS is for the older ones."""
import json, os, re, sys
FLAGS = {
    'smallest': ('-flto', 'link-time optimisation: needs the linker\'s LLVM plugin, which Debian and Ubuntu install with clang'),
}
ONE = ('smallest',)       # one dispatch for the whole engine, by its genes: nothing to copy
TAILDUP = '-mllvm -tail-dup-pred-size=9999 -mllvm -tail-dup-succ-size=9999'      # lab/evolve/evolve.py's TAILDUP
TAILDUPL = '-Wl,-plugin-opt=-tail-dup-pred-size=9999 -Wl,-plugin-opt=-tail-dup-succ-size=9999'
def dispatch(mk, name):
    """the Makefile's text with DISPATCH in each of a clang design's commands, or without it"""
    out = [re.sub(r'^\t\$\((\w+)\) \$\(call DISPATCHL?,\$\(\1\)\) ', r'\t$(\1) ', l) for l in mk.split('\n')
           if not l.startswith(('# DISPATCH: ', '#   ', 'TAILDUP = ', 'TAILDUPL = ', 'DISPATCH = ', 'DISPATCHL = '))]
    if name in ONE or 'CC = clang' not in out: return '\n'.join(out)
    done = 0; rule = lto = False
    for i, l in enumerate(out):
        if not l.startswith('\t'): rule = re.match(r'forth(32|-arm|-libc)?:', l); continue
        m = re.match(r'\t\$\((CC|CC32|CCARM)\) ', l)
        if m and rule:
            v = m.group(1); done += ' -c ' not in l; L = ' -flto' in l and ' -c ' not in l; lto |= L      # 786: an object of the recipe is no build
            # 791: exported by a clang that evolve.py gives the options itself (19, 22, 23): they stand in the command too, and
            # GCC refuses them there - only the call has them
            rest = re.sub(' +', ' ', l[m.end():].replace(TAILDUP, '').replace(TAILDUPL, '')).lstrip()
            out[i] = '\t$(%s) $(call DISPATCH%s,$(%s)) %s' % (v, 'L' * L, v, rest)
    if done < 3: sys.exit('design-flags: %s - %d of its commands found' % (name, done))
    at = out.index('CC = clang')
    out[at + 1:at + 1] = ['# DISPATCH: a jump of its own for every instruction. clang 18 and 20 give it without asking, 19, 22 and 23',
                          '#   not, and run up to 1.8 times slower: asked of the compiler, left out where it does not know the options.',
                          'TAILDUP = ' + TAILDUP,
                          "DISPATCH = $(shell echo 'int x;' | $(1) $(TAILDUP) -x c -c -o /dev/null - 2> /dev/null && echo '$(TAILDUP)')"] + [
                          'TAILDUPL = ' + TAILDUPL, 'DISPATCHL = $(if $(call DISPATCH,$(1)),$(TAILDUP) $(TAILDUPL))'] * lto
    return '\n'.join(out)
OWN = set()               # designs whose record has the flags among its genes (NEWCC, 778)
def rewrite(mk, name):
    """the Makefile's text with this design's flags, whatever flags it had"""
    return dispatch(flags(dispatch(mk, ONE[0]), name), name)
def flags(mk, name):
    out = [l.replace('$(CC) $(FLAGS) ', '$(CC) ').replace('$(CC32) $(FLAGS) ', '$(CC32) ') for l in mk.split('\n')
           if not l.startswith(('FLAGS = ', '# FLAGS: '))]
    if name not in FLAGS or name in OWN: return '\n'.join(out)
    f, why = FLAGS[name]; at = next(i for i, l in enumerate(out) if re.match(r'CC = ', l)); done = 0
    out[at + 1:at + 1] = ['# FLAGS: %s (measured; `make FLAGS=` builds without)' % why, 'FLAGS = ' + f]
    for i, l in enumerate(out):
        if i and out[i - 1].startswith(('forth:', 'forth32:')):
            n = re.sub(r'^\t\$\((CC|CC32)\) ', r'\t$(\1) $(FLAGS) ', l); done += n != l; out[i] = n
    if done != 2: sys.exit('design-flags: %s - %d of its 2 commands found' % (name, done))
    return '\n'.join(out)
if __name__ == '__main__':
    if len(sys.argv) < 2: sys.exit(__doc__)
    ds = sys.argv[1]
    for n in sys.argv[2:] or sorted(x for x in os.listdir(ds) if os.path.exists(os.path.join(ds, x, 'record.json'))):
        g = json.load(open(os.path.join(ds, n, 'record.json')))['genome']
        if g.get('cfewjmp'): ONE += (n,)    # its gene: clang's own limits
        if 'clto' in g: OWN.add(n)
        p = os.path.join(ds, n, 'Makefile'); t = open(p).read(); u = rewrite(t, n)
        if rewrite(u, n) != u: sys.exit('design-flags: %s - not idempotent' % n)
        if u != t: open(p, 'w').write(u)
        if n in FLAGS and n not in OWN: print('design-flags: %s %s' % (n, FLAGS[n][0]))
        if 'DISPATCH = ' in u: print('design-flags: %s DISPATCH' % n)

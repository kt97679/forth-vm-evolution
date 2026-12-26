#!/usr/bin/env python3
"""tools/design-flags.py DIR [NAME...] - a design's compiler flags outside its genome, written into its Makefile (Iteration
778). FLAGS: what lab/evolve/flags-speed.py passed on the laptop - at most 1.01 of the time without them at both cell
widths (2026-12-25, clang 23.1.6; notebook/results/flags-speed-778.md). `FLAGS = ...` after the compiler's line, $(FLAGS)
first in the commands of forth and forth32 - the two builds measured; forth-libc and forth-arm stay as they were. A name
the table has not: any FLAGS taken out. `make FLAGS=` builds without them. Run by tools/selfhost-ship.sh, after a fresh
export too; a second run changes nothing. GCC's names
for the vectorizer's switches, which clang takes too (the same bytes as its own), so `make CC=gcc` still builds."""
import os, re, sys
FLAGS = {
    'smallest': ('-flto', 'link-time optimisation: needs the linker\'s LLVM plugin, which Debian and Ubuntu install with clang'),
    'fastest-x86-64': ('-fno-unroll-loops -fno-tree-vectorize -fno-tree-slp-vectorize', 'smaller, and no slower'),
    'fastest-x86-32': ('-fno-pie', 'the engine is linked at a fixed address: smaller, and no slower'),
}
def rewrite(mk, name):
    """the Makefile's text with this design's flags, whatever flags it had"""
    out = [l.replace('$(CC) $(FLAGS) ', '$(CC) ').replace('$(CC32) $(FLAGS) ', '$(CC32) ') for l in mk.split('\n')
           if not l.startswith(('FLAGS = ', '# FLAGS: '))]
    if name not in FLAGS: return '\n'.join(out)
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
        p = os.path.join(ds, n, 'Makefile'); t = open(p).read(); u = rewrite(t, n)
        if rewrite(u, n) != u: sys.exit('design-flags: %s - not idempotent' % n)
        if u != t: open(p, 'w').write(u)
        if n in FLAGS: print('design-flags: %s %s' % (n, FLAGS[n][0]))

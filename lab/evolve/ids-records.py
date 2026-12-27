#!/usr/bin/env python3
"""lab/evolve/ids-records.py [--sizes keep|laptop] LIST PACK_MD [PACK_MD ...] - a list's records replaced by a chain's measure-ids packs'
(measure-ids.md: the laptop's memory and speeds; the binary, image and programs' code the same bytes), before
process-followup.sh. Chain A (713): the ten holders in results/followup-seed96-roles.md, one pack. Chain B: every design of
results/followup-seed96-roles-b.md, its first pack the whole list's and four more the lean end's
(results/followup-seed96-roles-b-lean.md) - a design read in several packs gets the MEDIAN of its reads as its memory,
rss and each workload's mem (the 8 KB close call at the lean end: five reads, the medians - the plan's step 1, the owner
at 708), the rest from its first pack (the packs in the order given: name them oldest first); "rss_reads" keeps the reads.
Each replaced line keeps its place; the list's "why" kept. Prints a line per design - the memory and speed before and
after. Refuses when a pack's design is missing from LIST, or a size differs (another build). LIST is rewritten.
--sizes (Iteration 750): the list made before a change that moves bytes on purpose - endgame step 2's jitguard, +112-128 B
on a JIT engine without the guard gene at 8-byte cells, applied after seed 99's screen was listed. keep: the list's sizes
stay, the laptop's printed beside them (chain A of seed 99: the 382 JIT candidates were not rebuilt, so the holders keep
the list's frame); laptop: the laptop's sizes taken (chain B: every design of its list measured at master). Either way the
packs must agree with each other (one build), and a JIT-free design's size must not move (step 2 moved no x86 byte). all
(786): laptop, with a JIT-free design's size free to move by up to 200 bytes too - 784's outerr, applied after the list's
readings, moved every engine: +24 to +96 bytes, a fsys 3 one's -96."""
import json, statistics, sys

A = sys.argv[1:]; MODE = None
if not A: sys.exit(__doc__)
if A[:1] == ['--sizes']:
    MODE = A[1]; A = A[2:]
    if MODE not in ('keep', 'laptop', 'all'): sys.exit('--sizes keep, laptop or all')
lst, packs = A[0], A[1:]
SK = ('bin', 'size', 'app', 'total')
if not packs: sys.exit(__doc__)
def jitx(r):                                           # the JIT as expressed (followup-roles.py's reading)
    if 'jit' in r: return bool(r['jit'])
    import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); a = sys.argv; sys.argv = ['x']
    import evolve as E; sys.argv = a
    return bool(E.express(E.canon(r['genome'])).get('jit'))
new, reads = {}, {}
for p in packs:
    for l in open(p):
        if l.startswith('{"'):
            r = json.loads(l)
            if r.get('status') != 'ok': continue
            new.setdefault(r['id'], r); reads.setdefault(r['id'], []).append(r)
out, seen = [], set()
for l in open(lst):
    if l.startswith('{"') and '"genome": {' in l:
        r = json.loads(l)
        if r['id'] in new:
            n = dict(new[r['id']]); rs = reads[r['id']]
            for k in SK:
                if any(x.get(k) != rs[0].get(k) for x in rs): sys.exit('%s: %s differs between packs - two builds' % (r['id'], k))
            moved = ['%s %s -> %s' % (k, r.get(k), rs[0].get(k)) for k in SK if r.get(k) is not None and r.get(k) != rs[0].get(k)]
            if moved and MODE is None: sys.exit('%s: %s here, in a pack - another build (--sizes keep or laptop, if meant)' % (r['id'], moved[0]))
            if moved and MODE == 'all' and abs((rs[0].get('total') or 0) - (r.get('total') or 0)) > 200: sys.exit('%s: %s - more than 200 bytes, another build' % (r['id'], moved[-1]))
            if moved and MODE != 'all' and not jitx(r): sys.exit('%s: a JIT-free design\'s size moved (%s) - another build' % (r['id'], moved[0]))
            if moved and MODE == 'keep':
                for k in SK:
                    if r.get(k) is not None: n[k] = r[k]
            if moved: print('%s  size: %s - %s' % (r['id'], ', '.join(moved), 'the list\'s kept' if MODE == 'keep' else 'the laptop\'s taken'))
            if len(rs) > 1:
                n['rss'] = statistics.median(x['rss'] for x in rs); n['rss_reads'] = [x['rss'] for x in rs]
                n['mem'] = {w: statistics.median(x['mem'][w] for x in rs if w in x.get('mem', {})) for w in n.get('mem', {})}
            g = lambda k, f: (f % r[k]) if isinstance(r.get(k), (int, float)) else '-'   # 750: a placeholder record (a challenger's) has none
            print('%s  memory %s -> %5.1f KB%s  speed %s -> %.4f  at 32 bits %s -> %.4f  (%s)' % (r['id'], g('rss', '%3d'), n['rss'],
                  ' (%d reads: %s)' % (len(rs), ' '.join(str(x['rss']) for x in rs)) if len(rs) > 1 else '',
                  g('speed', '%.4f'), n['speed'], g('speed32', '%.4f'), n['speed32'], r.get('src')))
            n['why'] = r.get('why', n.get('why')); n['src'] = 'measure-ids.py (the laptop, %d read%s)%s' % (len(rs), 's' if len(rs) > 1 else '', ', the list\'s sizes' if MODE == 'keep' and moved else '')
            l = json.dumps(n, sort_keys=True) + '\n'; seen.add(r['id'])
    out.append(l)
miss = set(new) - seen
if miss: sys.exit('not in %s: %s' % (lst, ' '.join(sorted(miss))))
open(lst, 'w').write(''.join(out))
print('%d records replaced in %s (%d read more than once)' % (len(seen), lst, sum(len(reads[i]) > 1 for i in seen)))

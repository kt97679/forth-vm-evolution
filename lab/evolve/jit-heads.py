#!/usr/bin/env python3
"""lab/evolve/jit-heads.py --ids FILE --id ID [--rounds R] [--starts N] [DB ...] - what the gene jithead is worth on this
machine, told apart from luck (Iteration 792): the design ID of FILE (its record's genome) built with each value of the gene
- a loop's head as it falls, or at a multiple of 16, 32, 64 bytes - and each of these with its first word's code at N
places 32 bytes apart (JIT_START, engine/jitgen.c; default 4): where code falls moves a small program's time by up to 20 %,
a tight loop's twofold, and one build is one throw of it. The selection's workloads and seven loops of its own; every output
compared; R rounds (default 15), the order shuffled each. CPU time of the process. Both widths, one after the other.
stdout: a table a width - each value's time against the first's, both the means of the N places, with the spread between
places as +/-; and the worst place of all against the best. The databases a chain's step passes are ignored."""
import json, math, os, random, resource, statistics as st, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__)); A = sys.argv[1:]
def opt(name, default=None):
    if name not in A: return default
    i = A.index(name); v = A[i + 1]; del A[i:i + 2]; return v
ids, want, rounds, starts = opt('--ids'), opt('--id'), int(opt('--rounds', '15')), int(opt('--starts', '4'))
if not ids or not want: sys.exit(__doc__)
sys.argv = ['x']; sys.path.insert(0, HERE)
import evolve as E

LOOPS = {   # each a definition and its call; about 10 ms on the VM
    'sum': ': T 0 SWAP 0 DO I + LOOP ; 20000000 T .',
    'step': 'CREATE F 60000 ALLOT : T 0 SWAP 0 DO F 60000 1 FILL 200 2 DO 60000 I DUP * DO 0 F I + C! J +LOOP LOOP F 59999 + C@ + LOOP ; 40 T .',
    'until': ': T 0 SWAP BEGIN DUP WHILE SWAP OVER + SWAP 1- REPEAT DROP ; 8000000 T .',
    'collatz': ': T 0 SWAP 1 DO I BEGIN DUP 1 > WHILE DUP 1 AND IF DUP 2* + 1+ ELSE 1 RSHIFT THEN SWAP 1+ SWAP REPEAT DROP LOOP ; 20000 T .',
    'nest': ': T 0 SWAP 0 DO 40 0 DO J I XOR 7 AND + LOOP LOOP ; 200000 T .',
    'fetch': 'CREATE F 8000 ALLOT F 8000 3 FILL : T 0 SWAP 0 DO F 8000 OVER + SWAP DO I C@ + LOOP LOOP ; 1000 T .',
    'short': ': T 0 SWAP 0 DO 4 0 DO I + LOOP LOOP ; 1500000 T .',
}
def main():
    E.setup(); W = [w for w in E.WORK_SEL if not (E.cellw() == 4 and w == 'apps')]
    r = next((json.loads(l) for l in open(ids if os.path.exists(ids) else os.path.join(E.ROOT, ids)) if l.startswith('{"') and want in l and json.loads(l)['id'] == want), None)
    if not r: sys.exit('%s: no record in %s' % (want, ids))
    if not (r['genome'].get('jit') and r['genome'].get('jitgen')): sys.exit('%s: no jitgen, so no jithead' % want)
    T = tempfile.mkdtemp(prefix='heads-'); V, P = {}, {}
    for w in W: P[w] = E.program(w)
    for n, t in LOOPS.items(): P[n] = ('DECIMAL ' + t + ' CR\nBYE\n').encode()
    for h in range(len(E.JITHEADS)):
        for k in range(starts):
            E._EXTRA_CFLAGS[:] = ['-DJIT_START=%d' % (16 + 32 * k)]
            V[h, k] = E.build(E.canon(dict(r['genome'], jithead=h)), '%s/%d-%d' % (T, h, k))
    pw = E.private_work(T); X, O = {}, {}; jobs = [(v, p) for v in V for p in P]
    for _ in range(rounds):
        random.shuffle(jobs)
        for v, p in jobs:
            a = resource.getrusage(resource.RUSAGE_CHILDREN)
            q = subprocess.run(E.PIN + list(V[v]), cwd=pw, input=P[p], capture_output=True, timeout=300)
            b = resource.getrusage(resource.RUSAGE_CHILDREN)
            X.setdefault((v, p), []).append(b.ru_utime + b.ru_stime - a.ru_utime - a.ru_stime); O.setdefault(p, set()).add((q.returncode, q.stdout))
    bad = [p for p in P if len(O[p]) > 1 or any(c for c, _ in O[p])]
    print('## %d-byte cells: %s, %d rounds, %d places%s\n' % (E.cellw(), want, rounds, starts, '; WRONG OUTPUT: ' + ' '.join(bad) if bad else ''))
    M = lambda h, k, p: st.median(X[(h, k), p]); g = lambda v: math.exp(st.fmean(map(math.log, v)))
    for name, ps in (('the selection', W), ('loops', list(LOOPS))):
        print('| %s: heads at | %s | mean | worst / best place |\n|%s' % (name, ' | '.join(ps), '---|' * (len(ps) + 3)))
        for h in range(len(E.JITHEADS)):
            c = [g([M(h, k, p) for k in range(starts)]) / g([M(0, k, p) for k in range(starts)]) for p in ps]
            e = [g([M(h, k, p) for p in ps]) for k in range(starts)]
            print('| %s | %s | %.3f +/- %.3f | %.2f |' % (E.JITHEADS[h] or 'any place', ' | '.join('%.3f' % x for x in c), g(c), st.stdev(e) / st.fmean(e) / math.sqrt(starts),
                  max(max(M(h, k, p) for k in range(starts)) / min(M(j, k, p) for j in range(len(E.JITHEADS)) for k in range(starts)) for p in ps)))
        print()
    print('best places, ms:', ' '.join('%s %.1f' % (p, 1000 * min(M(h, k, p) for h, k in V)) for p in P), '\n', flush=True)
if E.cellw() == 8:
    print('# jit-heads.py: the gene jithead on %s\n' % os.uname().nodename, flush=True); main()
    sys.exit(subprocess.run([sys.executable, '-B', os.path.abspath(__file__), '--ids', ids, '--id', want, '--rounds', str(rounds), '--starts', str(starts)],
                            env=dict(os.environ, **E.W4_ENV)).returncode)
main()

#!/usr/bin/env python3
"""lab/evolve/flags-speed.py [--rounds R] [--pairs K] [NAME ...] [DB ...] - compiler flags outside the genome, timed (Iteration
776). FLAGS: for each design the switches a greedy search on the sandbox kept (results of notebook/drafts/flagsearch-776.py:
the engine's bytes and the instructions of six workloads under cachegrind, neither allowed to grow). Bytes are exact
anywhere; whether fewer instructions are less time is this machine's to say. Each design of designs/ built twice in a
scratch copy - as its Makefile says, and with `CC="CC FLAGS"` - and alternated over the selection workloads by
evolve.measure as selfhost-speed.py does, at both cell widths, the same image: per width the ratio with / without, the
median of K alternations and its range. The reading: at most 1.01 at both widths and the design takes the flags. A
chain's laptop step - NEXT-RUN's `experiment flags-speed.py` (the databases next-run.sh passes: unused). One JSON line a
design at the end. designs/ is not touched."""
import atexit, json, math, os, shutil, statistics, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE)); D = os.path.join(ROOT, 'designs')
U = '-fno-unroll-loops -fno-vectorize -fno-slp-vectorize'
FLAGS = {
    # documented switches only: LLVM's own (-mllvm ...) come and go with its versions, and a design builds anywhere
    'fastest-x86-64': U, 'best-all-round': U, 'portable-fastest': U,
    'portable-small': '-fno-guess-branch-probability',
    'least-memory': '-fno-pie -fno-ivopts -fno-align-jumps -fno-align-labels',
    'smallest': '-flto',
    'fastest-x86-32': '-fno-pie',        # its 4-byte build has it already: that column is the control, about 1
}
A = sys.argv[1:]
def opt(n, d):
    if n not in A: return d
    i = A.index(n); v = A[i + 1]; del A[i:i + 2]; return v
rounds, K = int(opt('--rounds', '10')), int(opt('--pairs', '11'))
names = [x for x in A if x in FLAGS] or sorted(FLAGS)
sys.argv = ['x']; sys.path.insert(0, HERE)
import evolve as E
E.TWO_WIDTHS[0] = True; E.setup_widths(); E.setup()
gm = lambda t: math.exp(sum(math.log(t[w]) for w in E.WORK_SEL) / len(E.WORK_SEL))
T = tempfile.mkdtemp(prefix='flags-speed-'); atexit.register(shutil.rmtree, T, True)
print('# Compiler flags outside the genome, timed (lab/evolve/flags-speed.py, Iteration 776)\n')
print('%d designs, with the flags against without, %d alternations of %d rounds over %s at both widths.\n' % (len(names), K, rounds, ', '.join(E.WORK_SEL)))
print('| design | flags | bytes (8-byte engine, tight) | 8-byte: with / without, median (range) | 4-byte: with / without, median (range) | at most 1.01 |')
print('|---|---|---|---|---|---|', flush=True)
out = []
def tight(f, d):
    subprocess.run([sys.executable, os.path.join(d, 'elf_tight.py'), f, f + '.tight'], check=True, capture_output=True); return os.path.getsize(f + '.tight')
for n in names:
    a, b = os.path.join(T, n, 'without'), os.path.join(T, n, 'with'); row = {'name': n, 'flags': FLAGS[n]}
    for d, fl in ((a, ''), (b, ' ' + FLAGS[n])):
        shutil.copytree(os.path.join(D, n), d); mk = open(os.path.join(d, 'Makefile')).read()
        cc = [l.split('=', 1)[1].strip() for l in mk.split('\n') if l.startswith('CC = ')][0]
        cc32 = [l.split('=', 1)[1].strip() for l in mk.split('\n') if l.startswith('CC32 = ')][:1] or [cc]
        r = subprocess.run(['make', '-s', '-B', '-C', d, 'forth', 'forth32', 'CC=' + cc + fl, 'CC32=' + cc32[0] + fl], capture_output=True, text=True)
        if r.returncode: row['error'] = r.stderr[-200:]
    if 'error' in row: print('| %s | `%s` | does not build: %s |' % (n, FLAGS[n], row['error'].replace('\n', ' ')), flush=True); out.append(row); continue
    row['bytes'] = [tight(os.path.join(d, 'forth'), d) for d in (a, b)]
    for w, eng, img in (('8', 'forth', 'image.img'), ('4', 'forth32', 'image32.img')):
        pw = E.private_work(os.path.join(T, n, 'work' + w)); q, by = [], {x: [] for x in E.WORK_SEL}
        def go():
            for d in (a, b): E.alive(os.path.join(d, eng), os.path.join(d, img), pw, far=True)
            for k in range(K):
                v = {}
                for d in ((a, b) if k % 2 == 0 else (b, a)): v[d] = E.measure(os.path.join(d, eng), os.path.join(d, img), pw, E.WORK_SEL, rounds)[0]
                q.append(gm(v[b]) / gm(v[a]))
                for x in E.WORK_SEL: by[x].append(v[b][x] / v[a][x])
        try:
            if w == '8': go()
            else:
                with E.at_width(E.WIDTH4): go()
            row[w] = {'median': round(statistics.median(q), 4), 'range': [round(min(q), 4), round(max(q), 4)], 'by': {x: round(statistics.median(y), 4) for x, y in by.items()}}
        except RuntimeError as x: row[w] = {'error': str(x)[:120]}
    s = lambda r: r.get('error') or '%.4f (%.4f-%.4f)' % (r['median'], *r['range'])
    row['pass'] = all(row[w].get('median', 9) <= 1.01 for w in '84')
    print('| %s | `%s` | %d -> %d (%+d) | %s | %s | %s |' % (n, FLAGS[n], *row['bytes'], row['bytes'][1] - row['bytes'][0], s(row['8']), s(row['4']), 'yes' if row['pass'] else 'NO'), flush=True)
    out.append(row)
print()
for r in out: print(json.dumps(r))

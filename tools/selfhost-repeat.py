#!/usr/bin/env python3
"""tools/selfhost-repeat.py DESIGNDIR 8|4 [SECONDS [JOBS]] - a design's self-build that wrote no image, run again and again
(Iteration 780: small-jit's 4-byte one did on the laptop, not here, and the report had kept only the message's first line;
781: it failed there every time - an engine built long ago, tested in place of today's). DESIGNDIR: built (forth, forth32). Each run as selfhost.sh's: the engine compiles a new image from
forth-src/ and the genes, which must be the shipped one byte for byte. Prints the count and, for the first failures, how each
ended - the exit status (70: the engine's own report of a fault; -N: signal N), how far it got, its last words. Exit 0
if at least 100 ran and none failed; 1 if one did; 2 if fewer ran. Default 60 seconds, 2 at a time. Run by
tools/run-tests.sh."""
import collections, os, shutil, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
if len(sys.argv) < 3 or sys.argv[2] not in ('8', '4'): sys.exit(__doc__)
D, secs, jobs = os.path.abspath(sys.argv[1]), float((sys.argv[3:4] or ['60'])[0]), int((sys.argv[4:5] or ['2'])[0])
E, I, G = ('forth32', 'image32.img', 'genes32.4') if sys.argv[2] == '4' else ('forth', 'image.img', 'genes.4')
WANT = open(os.path.join(D, I), 'rb').read(); T0 = time.time()
IN = b'S" extend.4" INCLUDED\nS" genes.4" INCLUDED\nS" cross-cv8.4" INCLUDED\n'
def worker(k):
    n, bad = collections.Counter(), []
    with tempfile.TemporaryDirectory(prefix='selfhost-repeat-') as t:
        for f in os.listdir(os.path.join(D, 'forth-src')): shutil.copy(os.path.join(D, 'forth-src', f), t)
        shutil.copy(os.path.join(D, G), os.path.join(t, 'genes.4')); p = os.path.join(t, 'cv8-self.img')
        while time.time() - T0 < secs:
            if os.path.exists(p): os.remove(p)
            b = time.time()
            try: r = subprocess.run([os.path.join(D, E), os.path.join(D, I)], input=IN, cwd=t, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
            except subprocess.TimeoutExpired as x: r = subprocess.CompletedProcess(x.cmd, 'timed out', x.output or b'')
            got = open(p, 'rb').read() if os.path.exists(p) else b''
            how = 'ok' if got == WANT else 'another image' if got else 'no image'
            n[how] += 1
            if how != 'ok': bad.append((how, r.returncode, time.time() - b, len(r.stdout), r.stdout[-300:]))
    return n, bad
with ThreadPoolExecutor(jobs) as x: R = list(x.map(worker, range(jobs)))
N = sum((n for n, _ in R), collections.Counter()); bad = [b for _, l in R for b in l]; runs = sum(N.values())
print('selfhost-repeat: %s %s - %d runs in %.0f s, %d failed%s' % (os.path.basename(D), I, runs, time.time() - T0, len(bad),
      ''.join(', %s %d' % (k, v) for k, v in sorted(N.items()) if k != 'ok')))
for how, rc, s, ln, tail in bad[:5]: print('  %s: exit %s after %.2f s and %d bytes of output, the last: %r' % (how, rc, s, ln, tail))
sys.exit(1 if bad else 0 if runs >= 100 else 2)

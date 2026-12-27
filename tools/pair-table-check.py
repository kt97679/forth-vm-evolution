#!/usr/bin/env python3
"""tools/pair-table-check.py - code compiled at run time fuses only the pairs a design has (Iteration 784; run-tests.sh).

A design's superinstructions are fused twice: in the image by its converter, and in new definitions by the running system, from
SUPER-TABLE (forth/cv8-fuse.4) - three bytes a pair. Under the gene escape=2 nine primitives are two bytes, ESC and a selector, and a
pair with one of them went in under its selector, another primitive's opcode: with R> UM/MOD every R> EXIT compiled at run time
was a division. Seed 101's four deaths in apps; no shipped design has escape=2. Built here: portable-knee's genes with
escape=2 and such pairs. The table must hold none of them, and definitions with the pairs they were taken for must work.
Exit 1 on a failure. As the build user, in a built tree."""
import json, os, re, subprocess, sys, tempfile
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); sys.argv = ['x']
sys.path.insert(0, os.path.join(ROOT, 'lab', 'evolve')); os.chdir(ROOT)
import evolve as E
ESCAPED = [['R>', 'UM/MOD'], ['OVER', 'UM*'], ['D+', 'OVER']]
PLAIN = [['DUP', '>R'], ['R>', 'SWAP']]
E.setup()
g = json.load(open('designs/portable-knee/record.json'))['genome']
g = E.canon(E.require(dict(g, escape=2, supers=ESCAPED + PLAIN, rtfuse=1)))
assert g.get('escape') == 2 and all(p in [list(x) for x in g['supers']] for p in ESCAPED), 'the genes changed: this test builds nothing it is about'
PROG = b""": Q1 >R 1 IF 2DROP R> EXIT THEN R> 1+ ;  7 8 5 Q1 .
: Q2 >R R> UM/MOD ;  100 0 7 Q2 . .
: Q3 OVER UM* ;  3 5 Q3 . . .
: Q4 D+ OVER ;  1 0 2 0 Q4 . . .
: DT SUPER-TABLE DUP C@ 3 * 1+ 1 DO DUP I + C@ . LOOP DROP ;  CR DT
BYE
"""
with tempfile.TemporaryDirectory() as d:
    e, i = E.build(g, d); code = {tuple(p[:2]): p[2] for p in json.load(open(os.path.join(d, 'supers.json')))}
    p = subprocess.run([e, i], input=PROG, capture_output=True, timeout=60, cwd=d)
out = re.sub(rb'Welcome to Forth|OK|\r|\n', b' ', p.stdout).split(); want = b'5 14 2 0 15 3 3 0 3'.split()
t = [int(x) for x in out[len(want):]]; t = [tuple(t[k:k + 3]) for k in range(0, len(t), 3)]
bad = [] if p.returncode == 0 and out[:len(want)] == want else ['exit %d, %s for %s' % (p.returncode, b' '.join(out[:len(want)]).decode(), b' '.join(want).decode())]
bad += ['%s %s is in the table' % tuple(q) for q in ESCAPED if code[tuple(q)] in {x[2] for x in t if len(x) == 3}]
bad += ['%s %s is not in the table' % tuple(q) for q in PLAIN if code[tuple(q)] not in {x[2] for x in t if len(x) == 3}]
print('  %-14s %s' % ('pair table', 'FAIL   ' + '; '.join(bad) if bad else 'ok     %d entries, none of an escaped primitive\'s; the definitions right' % len(t)))
sys.exit(1 if bad else 0)

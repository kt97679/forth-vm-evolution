#!/usr/bin/env python3
"""tools/dispatch-check.py [DIR] - does this machine's compiler give every instruction a dispatch jump of its own
(Iteration 782)? clang makes one jump of a function's computed gotos and copies it back late; 19, 22 and 23 stop at a
limit, and portable-fastest's 171 jumps are 32 by clang 23, its time 1.6-1.8 of clang 18's - seed 100 bred on such engines,
unseen. Counted: `jmp *` in the shipped designs built in DIR (DIR/NAME/forth and forth32 - run-tests.sh's copies) and in
engines the search builds (lab/evolve/evolve.py, taildup), without LTO and with clang's. At least LEAST in each: the fewest
by clang 18 is 126 (118 before 787). Without clang: said, no failure. Exit 1 on a failure. Run by tools/run-tests.sh."""
import json, os, re, shutil, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEAST, NAMES = 105, ('portable-fastest', 'portable-knee', 'portable-small', 'fastest-x86-64')
if not shutil.which('clang'): print('  %-17s -      no clang here' % 'dispatch'); sys.exit(0)
def jumps(f, bits=64):
    """the indirect jumps of an engine; one without section headers (elf_tight.py's) disassembled as plain bytes"""
    run = lambda *a: len(re.findall(r'\sjmp +\*', subprocess.run(['objdump', '-w', *a, f], capture_output=True, text=True).stdout))
    return run('-d') or run('-D', '-b', 'binary', '-m', 'i386:x86-64' if bits == 64 else 'i386')
bad = 0
def said(what, n):
    global bad
    ok = all(v >= LEAST for v in n.values()); bad += not ok
    print('  %-17s %-6s %s' % (what, 'ok' if ok else 'FAIL', ', '.join('%s %d' % x for x in n.items()) + ('' if ok else ' - %d and more expected' % LEAST)))
if len(sys.argv) > 1:
    said('designs', {n + ('' if e == 'forth' else ' 32'): jumps(os.path.join(sys.argv[1], n, e), 64 if e == 'forth' else 32)
                     for n in NAMES for e in ('forth', 'forth32')})
sys.argv = ['x']; os.chdir(ROOT); sys.path.insert(0, 'lab/evolve')
out, sys.stdout = sys.stdout, open(os.devnull, 'w')          # evolve.py names its pinned variables
import evolve as E
n = {}
with tempfile.TemporaryDirectory(prefix='dispatch-check-') as T:
    E.setup()
    for name in NAMES[:2]:
        g = E.canon(dict(json.load(open('designs/%s/record.json' % name))['genome'], thumb=0))
        for k in ({}, {'clto': 1}):
            try: n[name + (' -flto' if k else '')] = jumps(E.build(dict(g, **k), os.path.join(T, '%s%d' % (name, len(k))))[0])
            except Exception as x: n[name + (' -flto' if k else '')] = 0; print(x, file=sys.stderr)
sys.stdout = out; said("the search's", n)
sys.exit(1 if bad else 0)

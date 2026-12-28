#!/usr/bin/env python3
"""tools/trim-source.py DESIGNDIR [--check] - a design's C cut to the code it uses (Iteration 776). The lab's engine carries
every gene as an #if; a design compiles about a quarter of it. For each source file of DESIGNDIR/src: which branch of
each conditional every build of the design takes (forth, forth32, forth-libc and, for a design with an ARM build,
forth-arm; forth-libc also as another 64-bit host's, x86's macros undefined after the headers; and x86's three with the
other compiler too, GCC for clang's designs and clang for GCC's, where it takes the design's flags - 778: until then the
branch for the other one went, and `make CC=gcc` stopped on rt_errno), asked of the preprocessor itself - a
marker after each directive, `cc -E` with the Makefile's own flags. A branch no build takes goes; a conditional that goes
the same way in every build goes, its live branch kept; one that differs between builds stays. No other text changes but
two or more blank lines, made one, and vm.c's opening comment: the lab file's history, replaced by what the file is, its
copyright and its licence. src32/ and srcarm/, where they only repeat src/ (the designs without the JIT: a JIT design's
two vm-jit-ops.h differ), go into it - one copy of each file, the three runtimes side by side. Then every build is
compiled before and after (and forth-libc for ARM64 where aarch64-linux-gnu-gcc is), and the two must be the same file byte for byte - else nothing is changed. A second run
changes nothing; --check says whether there is anything to cut and writes nothing. As the build user."""
import os, re, shlex, shutil, subprocess, sys, tempfile

D = os.path.abspath(sys.argv[1]); CHECK = '--check' in sys.argv
DIRECTIVE = re.compile(r'\s*#\s*(if|ifdef|ifndef|elif|else|endif)\b')


class Cmd(list):
    """a compile command, and the ones before it in its recipe: the objects it links (786, clang's -flto with the JIT)"""
    pre = ()
def cmd(argv, pre=()): c = Cmd(argv); c.pre = tuple(pre); return c


def make_commands():
    """target -> its compile command, by make itself, for the targets the Makefile has"""
    mk = open(os.path.join(D, 'Makefile')).read(); out = {}
    for t in ('forth', 'forth32', 'forth-libc', 'forth-arm'):
        if not re.search(r'(?m)^%s:' % re.escape(t), mk): continue
        a = []
        if t == 'forth-arm' and re.search(r'(?m)^CCARM = cc$', mk) and not os.uname().machine.startswith('arm'):
            a = ['CCARM=arm-linux-gnueabihf-gcc']                 # a GCC design's ARM build is the ARM host's own: here, the cross GCC
            if not shutil.which(a[0][6:]): sys.exit('trim-source: %s needs %s' % (os.path.basename(D), a[0][6:]))
        p = subprocess.run(['make', '-n', '-B', '-C', D, t] + a, capture_output=True, text=True)
        c = [l for l in p.stdout.split('\n') if ' -o %s ' % t in l]
        if len(c) != 1: sys.exit('trim-source: no one compile command for %s' % t)
        o = [shlex.split(l) for l in p.stdout.split('\n') if ' -c ' in l and ' -o %s-' % t in l]
        out[t] = cmd(shlex.split(c[0]), o)
        if [a for a in out[t] if a.endswith('.o')] != [a[a.index('-o') + 1] for a in o]: sys.exit('trim-source: %s - an object without its command' % t)
    return out


def scan(lines):
    """the file's conditionals: a list of groups, each [(first line, last line, kind), ...] - #if, #elif..., #endif"""
    groups, stack, i, com = [], [], 0, False
    while i < len(lines):
        if not com:
            m = DIRECTIVE.match(lines[i])
            if m:
                j = i
                while lines[j].rstrip().endswith('\\'): j += 1
                txt = ''.join(lines[i:j + 1])
                while txt.count('/*') > txt.count('*/'): j += 1; txt += lines[j]
                k = m.group(1)
                if k in ('if', 'ifdef', 'ifndef'): stack.append([(i, j, k)])
                else:
                    stack[-1].append((i, j, k))
                    if k == 'endif': groups.append(stack.pop())
                i = j + 1; continue
        s, k = lines[i], 0
        while True:                                     # the comment state at the line's end
            if com:
                e = s.find('*/', k)
                if e < 0: break
                com, k = False, e + 2
            else:
                b, l, q = s.find('/*', k), s.find('//', k), re.compile(r'"(?:[^"\\]|\\.)*"').search(s, k)
                if q and (b < 0 or q.start() < b) and (l < 0 or q.start() < l): k = q.end(); continue
                if b < 0 or 0 <= l < b: break
                com, k = True, b + 2
        i += 1
    assert not stack
    return groups


def compile_units(argv):
    """the command's C files, and its flags with the output and the files out"""
    files = [a for c in (argv, *getattr(argv, 'pre', ())) for a in c[1:] if a.endswith('.c')]
    skip, flags = False, []
    for a in argv[1:]:
        if skip: skip = False; continue
        if a == '-o': skip = True; continue
        if a.endswith(('.c', '.o')) or a.startswith('-Wl,') or a.startswith('-l') or a in ('-static', '-no-pie', '-nostdlib'): continue
        flags.append(a)
    return files, flags


def second(argv):
    """the same command by the other compiler, or None: not one of x86's, not here, or it refuses the design's flags"""
    o = {'clang': 'gcc', 'cc': 'clang', 'gcc': 'clang'}.get(argv[0])
    if not o or '--target=arm-linux-gnueabihf' in argv or not shutil.which(o): return None
    own = lambda v: [a for i, a in enumerate(v) if i and a != '-mllvm' and v[i - 1] != '-mllvm' and not a.startswith('-Wl,-plugin-opt=')]    # 782: clang's own, DISPATCH's, out
    rest = own(argv)
    flags = [a for a in compile_units(argv[:1] + rest)[1] if a.startswith(('-f', '-O', '-m', '-W')) or a == '--param' or a.startswith('max-')]
    p = subprocess.run([o] + flags + ['-x', 'c', '-c', '-o', os.devnull, '-'], input='int x;\n', capture_output=True, text=True)
    return None if p.returncode else cmd([o] + rest, [[o] + own(c) for c in getattr(argv, 'pre', ())])


def trim(f, srcdirs, cmds):
    """the file's new text"""
    path = os.path.join(D, srcdirs[0], f); text = open(path).read(); lines = text.splitlines(True)
    groups = scan(lines)
    if not groups: return text
    marked, at = list(lines), {}
    for g, gr in enumerate(groups):
        for b, (i, j, k) in enumerate(gr[:-1]): at[j] = '\nTRIMMARK_%d_%d\n' % (g, b)
    # in a header read inside a table or an expression a bare word is still one token to `cc -E`: nothing is compiled here
    seen, builds = [set() for _ in groups], 0
    with tempfile.TemporaryDirectory() as T:
        for t, argv in [(t + x, a) for t, c in cmds.items() for x, a in (('', c), (' second', second(c))) if a]:
            files, flags = compile_units(argv); sd = os.path.dirname(files[0])
            W = os.path.join(T, t); shutil.copytree(os.path.join(D, sd), os.path.join(W, sd))
            with open(os.path.join(W, sd, f), 'w') as o:
                for n, l in enumerate(lines): o.write(l + at.get(n, ''))
            for other in ((False, True) if t.startswith('forth-libc') and not is_jit(os.path.join(W, sd)) else (False,)):
                here = [set() for _ in groups]; hit = False
                for c in files:
                    if other:       # another 64-bit host: the system's headers read as this one's, then x86's macros undefined
                        inc = sorted({h for x in os.listdir(os.path.join(W, sd)) for h in re.findall(r'(?m)^\s*#\s*include\s*(<[^>]+>)', open(os.path.join(W, sd, x)).read())})
                        c2 = os.path.join(sd, 'other-host-' + os.path.basename(c))
                        open(os.path.join(W, c2), 'w').write(''.join('#include %s\n' % h for h in inc) + '#undef __x86_64__\n#undef __i386__\n#include "%s"\n' % os.path.basename(c))
                    else: c2 = c
                    p = subprocess.run([argv[0]] + flags + ['-E', '-P', c2], cwd=W, capture_output=True, text=True)
                    if other: os.remove(os.path.join(W, c2))
                    if p.returncode: sys.exit('trim-source: cc -E failed: ' + p.stderr[-300:])
                    for m in re.finditer(r'TRIMMARK_(\d+)_(\d+)', p.stdout): here[int(m.group(1))].add(int(m.group(2))); hit = True
                if not hit and f not in [os.path.basename(c) for c in files]: continue    # this build never reads the file
                builds += 1
                for g in range(len(groups)): seen[g].add(frozenset(here[g]))
    if not builds: return text
    drop, edit = [False] * len(lines), {}
    for g, gr in enumerate(groups):
        ways = seen[g]; live = set().union(*ways); has_else = gr[-2][2] == 'else'
        def cut(a, b):
            for x in range(a, b): drop[x] = True
        spans = [(gr[b][1] + 1, gr[b + 1][0]) for b in range(len(gr) - 1)]
        for b, (a, e) in enumerate(spans):
            if b not in live: cut(a, e)
        if len(ways) == 1 and len(live) <= 1:                     # every build the same way: the conditional goes
            for i, j, k in gr: cut(i, j + 1)
        elif not live or len(live) < len(spans):                  # some branch dead: its directive goes too
            keep = [b for b in range(len(spans)) if b in live]
            if keep and keep[0] == 0 or all(b not in live for b in range(1, len(spans))):
                for b in range(1, len(spans)):
                    if b not in live and not (b < len(spans) - 1 and any(c in live for c in range(b + 1, len(spans)))): cut(gr[b][0], gr[b][1] + 1)
    out = [l for n, l in enumerate(lines) if not drop[n]]
    s = ''.join(out)
    s = re.sub(r'\n[ \t]*\n(?:[ \t]*\n)+', '\n\n', s)
    return s


OTHER = 'aarch64-linux-gnu-gcc'      # another host's build compared too, where its compiler is here


def with_other(cmds):
    cmds = dict(cmds, **{'%s by %s' % (t, s[0]): s for t, s in ((t, second(c)) for t, c in cmds.items()) if s})
    if 'forth-libc' not in cmds or not shutil.which(OTHER) or is_jit(os.path.join(D, 'src')): return cmds
    return dict(cmds, **{'forth-libc on ARM64': [OTHER] + cmds['forth-libc'][1:]})


def build_all(root, cmds):
    """target -> the built file's bytes (section headers and symbols out, as elf_tight.py), or its error"""
    r = {}
    for t, argv in cmds.items():
        for c in getattr(argv, 'pre', ()): subprocess.run(c, cwd=root, capture_output=True)
        o = os.path.join(root, 'out-' + t.replace(' ', '-')); a = [o if (argv[i - 1] == '-o') else x for i, x in enumerate(argv)]
        p = subprocess.run(a, cwd=root, capture_output=True, text=True)
        if p.returncode: r[t] = 'error: ' + p.stderr[-200:]; continue
        if 'arm' not in t.lower().split(' by ')[0]: subprocess.run(['strip', '-s', o], capture_output=True)
        r[t] = open(o, 'rb').read(); os.remove(o)
    return r


HEAD = """/*
 *  vm.c - the engine of the Forth system in this directory (README.md): it loads image.img, the compiled Forth, and runs
 *  its byte code - a computed-goto interpreter%s, with the few operations that must be C.
 *
 *  RelF - Relative Forth, based on SOD32 by L.C. Benschop. Copyright 2001 - 2005, Kirill Timofeev, kt97679@gmail.com.
 *  The program is released under the GNU General Public License version 2 (COPYING). There is NO WARRANTY.
 *
 *  Changed since: this is forth-vm-evolution's engine/vm-lab.c - one source for every design its search tried - cut by
 *  tools/trim-source.py to the code this design compiles, the binary the same byte for byte. Iteration N and results/...
 *  in the comments are that project's log and notes.
 */
"""

def is_jit(d): return next((f for f in ('jitgen.c', 'jit.c') if os.path.exists(os.path.join(d, f))), None)   # 789: which
def new_head(s, jit):
    """vm.c's opening comments (up to the first line of code) replaced"""
    if s.startswith('/*\n *  vm.c - the engine of'): return s
    s = re.sub(r'^#define TR_TOP3 .*\n', '', s)            # the tracer's (PROFILE builds), before the comment in a cached-top engine
    m = re.match(r'(?:\s*/\*(?:[^*]|\*(?!/))*\*/)+\s*\n', s)
    if not m or 'GNU General Public License' not in m.group(0): sys.exit('trim-source: vm.c does not open with the comment expected')
    return HEAD % (' and a JIT compiler, ' + jit if jit else '') + '\n' + s[m.end():]


cmds = make_commands()
srcdirs = sorted({os.path.dirname([a for a in c if a.endswith('.c')][0]) for c in cmds.values()})
names = sorted({f for sd in srcdirs for f in os.listdir(os.path.join(D, sd)) if f.endswith(('.c', '.h', '.inc'))})
new = {}
for f in names:
    same = [s for s in srcdirs if os.path.exists(os.path.join(D, s, f))]
    if len({open(os.path.join(D, s, f)).read() for s in same}) == 1:
        t = trim(f, same, cmds)
        if f == 'vm.c': t = new_head(t, is_jit(os.path.join(D, 'src')))
        new[f] = (same, t)
extra = [s for s in srcdirs if s != 'src']
rd = lambda *p: open(os.path.join(D, *p), 'rb').read()
merge = [s for s in extra if all(not os.path.exists(os.path.join(D, 'src', f)) or rd('src', f) == rd(s, f) for f in os.listdir(os.path.join(D, s)))]
def lines_of(root): return sum(open(os.path.join(root, s, f), errors='replace').read().count('\n') for s in srcdirs if os.path.isdir(os.path.join(root, s))
                               for f in os.listdir(os.path.join(root, s)))
def files_of(root): return sum(len(os.listdir(os.path.join(root, s))) for s in srcdirs if os.path.isdir(os.path.join(root, s)))
def merged_make(mk):
    if not merge: return mk
    for s in merge:
        v = {'src32': 'SRC32', 'srcarm': 'SRCARM'}[s]
        mk = re.sub(r'(?m)^%s = .*\n' % v, '', mk).replace('$(%s)' % v, '$(SRC)')
        mk = re.sub(r'(?<![\w/])%s(?=[/\s]|$)' % s, 'src', mk).replace('-I%s' % s, '-Isrc')
    return re.sub(r'(?m)^SRC = .*$', 'SRC = $(wildcard src/*)', mk)
with tempfile.TemporaryDirectory() as T:
    A, B = os.path.join(T, 'a'), os.path.join(T, 'b')
    for X in (A, B):
        shutil.copytree(D, X, ignore=shutil.ignore_patterns('forth', 'forth32', 'forth-arm', 'forth-libc', '*.img'))
    for f, (same, s) in new.items():
        for d in same: open(os.path.join(B, d, f), 'w').write(s)
    for s in merge:
        for f in os.listdir(os.path.join(B, s)): shutil.copy2(os.path.join(B, s, f), os.path.join(B, 'src', f))
        shutil.rmtree(os.path.join(B, s))
    mk = merged_make(open(os.path.join(B, 'Makefile')).read()); open(os.path.join(B, 'Makefile'), 'w').write(mk)
    ca = with_other(cmds); ra = build_all(A, ca); D0, D = D, B; cb = with_other(make_commands()); D = D0; rb = build_all(B, cb)
    for t in ca:
        if isinstance(ra[t], str) or ra[t] != rb.get(t):
            sys.exit('trim-source: %s %s FAIL - %s' % (os.path.basename(D), t, 'it does not build: ' + ra[t] if isinstance(ra[t], str)
                                                       else 'the trimmed source builds another file ' + (rb[t] if isinstance(rb.get(t), str) else '')))
    was, now, nf, mf = lines_of(A), lines_of(B), files_of(A), files_of(B)
    changed = bool(merge) or any(open(os.path.join(D, sm[0], f)).read() != s for f, (sm, s) in new.items())
    if changed and not CHECK:
        for s in srcdirs: shutil.rmtree(os.path.join(D, s))
        for s in srcdirs:
            if os.path.isdir(os.path.join(B, s)): shutil.copytree(os.path.join(B, s), os.path.join(D, s))
        open(os.path.join(D, 'Makefile'), 'w').write(mk)
print('trim-source: %s %s - %d lines in %d files%s; %s byte for byte the same' % (
    os.path.basename(D), 'would change' if CHECK and changed else 'ok', was, nf, ' to %d in %d' % (now, mf) if changed else ', nothing to cut', ', '.join(ca)))
sys.exit(1 if CHECK and changed else 0)

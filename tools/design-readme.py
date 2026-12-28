#!/usr/bin/env python3
"""tools/design-readme.py DIR NAME... - each design directory's README.md (Iteration 774, the owner: each winning design
in its own directory, self-hosted, usable without forth-vm-evolution). Written from what the directory holds: its
Makefile's targets, record.json, whether DIR/TRANSLATOR-BUILT names it. Run last in a build-out, by
tools/selfhost-ship.sh; idempotent - the same directory, the same file."""
import json, os, re, sys, textwrap
DS, NAMES = sys.argv[1], sys.argv[2:]
tb = os.path.join(DS, 'TRANSLATOR-BUILT')
TB = {l.split()[0]: l.split(None, 1)[1].strip() for l in open(tb) if l.strip() and not l.startswith('#')} if os.path.exists(tb) else {}
for n in NAMES:
    d = os.path.join(DS, n); mk = open(os.path.join(d, 'Makefile')).read()
    rec = json.load(open(os.path.join(d, 'record.json')))
    has = lambda t: re.search(r'^%s:' % re.escape(t), mk, re.M) is not None
    cc = re.search(r'^CC = (\S+)', mk, re.M).group(1)
    L = ['# %s' % n, '',
         'A Forth system: one of the ten winning designs of forth-vm-evolution\'s search (design %s) - an engine in C and' % rec['id'],
         'its image, the Forth that runs on it. This directory stands alone: copy it anywhere, build and check it there;',
         'nothing outside it is read. GPLv2 only (LICENCE.md; the text: COPYING).', '',
         '## Build and run', '',
         '- `make` - `./forth`, 8-byte cells, x86-64 Linux, no C library (its own runtime: src/rt-linux-*.c); needs %s.' % cc,
         '  Run: `./forth image.img` - type Forth; names are upper case; `BYE` leaves.',
         '- `make forth32` - 4-byte cells (32-bit support: gcc-multilib); `./forth32 image32.img`.']
    fl = re.search(r'^# FLAGS: (.*) \(measured; .*\nFLAGS = (.*)$', mk, re.M)     # 778: tools/design-flags.py's
    if fl: L += ['- Both are built with `%s` - %s; found after the search, and timed on the project\'s machine.' % (fl.group(2), fl.group(1)),
                 '  Without: `make FLAGS=`.']
    if '\nDISPATCH = ' in mk: L += ['- Built by clang 19, 22 or 23 it is given two LLVM options (`DISPATCH` in the Makefile), without which those',
                                    '  versions share one dispatch jump among many instructions and the engine runs up to 1.8 times slower.']
    jit = any(os.path.exists(os.path.join(d, 'src', f)) for f in ('jit.c', 'jitgen.c'))   # 789
    if has('forth-libc'):
        L.append('- `make forth-libc` - the same design with the C library%s.'
                 % (' (x86 Linux still: its JIT writes x86 code); `./forth-libc image.img`' if jit else ': another CPU, little-endian, 8-byte'
                    ' cells (64-bit ARM and RISC-V Linux checked: `make forth-libc CC=cc`); `./forth-libc image.img`'))
    if has('forth-arm'):
        ccarm = re.search(r'^CCARM = (.*)$', mk, re.M).group(1)
        L.append('- `make forth-arm` - 4-byte cells, 32-bit ARM Linux (ARMv7, hard float), no C library; `./forth-arm image32.img`.')
        L.append('  ' + ('Cross-built from any host by clang and lld (`%s`).' % ccarm if ccarm.startswith('clang')
                         else 'Built on the ARM machine by its own compiler (`CCARM = %s`; another: `make forth-arm CCARM=...`).' % ccarm))
    L += ['- `make tight` - `./forth` exactly as measured: the loaded bytes, no section headers (python3).', '',
          '## Check it', '',
          '- `make test` - each engine built here runs its image: a definition, THROW and CATCH across interpreter levels,',
          '  30,000 uncaught ABORTs, and what a program can get wrong - a last line without its newline, a line over 256'
          ' characters, a word or a string over 255, a THEN without its IF, a file that includes itself: refused with a message, the session going on.']
    if has('selfhost'):
        L += ['- `make selfhost` (`make selfhost32`) - self-hosting: the engine runs the image, which compiles a new image',
              '  from source - forth-src/ (the kernel, the overlays the genes name, the CV8 cross compiler cross-cv8.4) and the',
              '  design\'s genes as Forth (genes.4, genes32.4); the new image must be image.img (image32.img) byte for byte.']
    elif n in TB:
        m = re.search(r'(\d)-byte self / translator ([\d.]+) median of (\d+) alternations \(([\d.]+)-([\d.]+)\)', TB[n])
        why = ('the image it compiles for itself ran %.1f %% slower than the converter\'s at %s-byte cells on the project\'s'
               ' benchmark machine (the median of %s timed alternations, %s-%s), and the project ships a self-built image only'
               ' within 2 %%' % ((float(m.group(2)) - 1) * 100, m.group(1), m.group(3), m.group(4), m.group(5))
               if m else TB[n])    # 774: the reason in plain words, not the lab's
        L += ['- Not self-built: image.img and image32.img are the project\'s converter\'s (tools/layout.py there) - %s.' % why,
              '  forth-src/ and genes.4 are their source all the same; the image the cross compiler makes from them is not',
              '  byte for byte the shipped one, so there is no `make selfhost` here (selfhost.sh would FAIL).']
    L += ['', '## Files', '',
          ('- src/, src32/ - the engine\'s C, at 8- and 4-byte cells (vm-jit-ops.h, the JIT\'s map of the image, differs).' if os.path.isdir(os.path.join(d, 'src32'))
           else '- src/ - the engine\'s C, the same for every build: vm.c, a runtime for each host built without the C library (rt-linux-*.c),'
                ' the opcode tables.'),
          '- image.img, image32.img - the images; forth-src/, genes.4, genes32.4 - their source.',
          '- record.json - the design\'s genome and forth-vm-evolution\'s record of it (its measurements).',
          '- selfhost.sh, test.sh, elf_tight.py - the checks above; LICENCE.md, COPYING.', '',
          'Its role among the ten and its figures: forth-vm-evolution\'s designs/README.md',
          '(https://github.com/kt97679/forth-vm-evolution). Generated by its tools/design-readme.py.', '']
    W = []                                                 # each bullet joined, then wrapped at 118
    for l in L:
        if l.startswith('  ') and W and W[-1].startswith('- '): W[-1] += ' ' + l.strip()
        else: W.append(l)
    W = [textwrap.fill(l, 118, subsequent_indent='  ', break_long_words=False, break_on_hyphens=False) if l.startswith('- ') else l for l in W]
    open(os.path.join(d, 'README.md'), 'w').write('\n'.join(W))
    print('design-readme: %s/README.md' % n)

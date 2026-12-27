#!/usr/bin/env python3
"""
tools/layout.py - the layout pass: place every word, then re-encode.

Iteration 173, on branch token16. Reads the addressed dictionary dump,
lays the whole image out again with token bodies instead of cell
bodies, recomputes every reference that the new spacing invalidates,
and CHECKS the result rather than asserting it.

WHAT THE LAYOUT PASS ACTUALLY HAS TO DO

tools/sod16.py translates one word body in isolation. That is enough to
measure size and to prove the encoding reversible, and not enough to
boot: a token body is a different size from a cell body, so every
address in the image moves. This tool does the whole image.

The image is a strict ascending sequence, confirmed in Iteration 171:

    [prologue: 2 code cells, then filler, then the first link cell]
    [link][name field, aligned][body]      per word, oldest first
    ...                                    ending at HERE

The older word's body ends exactly where the newer word's link cell
begins - checked here on every consecutive pair, not assumed.

WHAT MOVES, AND WHAT DOES NOT

  link fields    relative, so the VALUE changes when spacing does.
  call offsets   become word numbers, which do not move at all. This
                 is the category that vanishes, and it is why
                 Iteration 167 could say re-layout is a list rather
                 than a search.
  branch offsets token units, converted in sod16.py.
  (LOOP) operand a byte offset in a cell, recomputed for the new
                 spacing.
  DEFER xts      stored START-relative; become word numbers.

CODE IS NOT TOLD FROM DATA BY WHETHER IT DECODES

26 CONSTANTs decode cleanly as code and ARE code, because CONSTANT
compiles `LIT-TOK , , EXIT-TOK ,`. Meanwhile 404 DOVAR words and 93
DOES> words are data sitting behind a call. The classifier is the first
cell of the body, not the success of a decoder - getting this backwards
translates constants correctly and silently corrupts every variable.

A data body keeps its cells. Its first cell is a call to a runtime that
does `R>` to get the parameter field address, so the parameter field
must stay CELL aligned - which is arranged by padding with NOOPs BEFORE
the call token, exactly as (LOOP) is. Padding after the token would be
what the parameter field pointed at.

THE DOES> TAILS

A DOES>-created word's body[0] calls a MID-WORD address: (;CODE) points
it just past the DOES> in the defining word. A SOD16 call token is a
word number and a word number can only name a word start, so these have
no representation - see SOD16.md.

Measured, there are exactly TWO such targets in this image, inside
BUFFER: and inside DEFER, shared by 81 and 12 words. So they are given
word numbers past the end of the chain, and the image carries a small
side table of (word number, byte offset) pairs so the loader can
rebuild those entries after it has rebuilt the chain ones. Two entries.
The word table itself stays derived and unsaved; this table describes
how to finish deriving it.
"""
import re, sys, collections, json   # json: Iteration 77 - the tag's ranking used it unimported

ARGV = list(sys.argv)          # sod16.py's argv is faked below; keep ours
DUMP = sys.argv[1] if len(sys.argv) > 1 else '/tmp/dump64.txt'
CELL = int(sys.argv[2]) if len(sys.argv) > 2 else 8

sys.argv = ['sod16.py', DUMP, str(CELL)]
_src = open(__file__.replace('layout.py', 'sod16.py')).read()
_lib = _src[:_src.index("# ---- optional emission")]
G = {'__name__': 'sod16lib'}
exec(compile(_lib, 'sod16lib', 'exec'), G)

# Encoding options, parsed BEFORE any body is classified, because they
# change what read_ops() returns and so the size of every body.
def _opt(name, default=None):
    return ARGV[ARGV.index(name) + 1] if name in ARGV else default
CPT = int(_opt('--cpt')) if '--cpt' in ARGV else None   # scale shift S
DATAPRIMS = '--dataprims' in ARGV
if '--fold' in ARGV: G['FOLD'] = True
if '--long-branches' in ARGV:   # Iteration 199: short branches the tag-2 encoding found out of range, kept long
    import json as _json, os as _osl
    if _osl.path.exists(_opt('--long-branches')): G['FORCE_LONG'].update(map(tuple, _json.load(open(_opt('--long-branches')))))
def _short_fails_out():
    """Iteration 199: out-of-range short branches written (with those kept long already) for the next conversion."""
    if not G['SHORT_FAILS']: return
    _all = sorted(set(G['FORCE_LONG']) | set(G['SHORT_FAILS']))
    if '--long-branches' in ARGV:
        import json as _json
        _json.dump([list(x) for x in _all], open(_opt('--long-branches'), 'w'))
    print('short branch out of range: %d branch(es) - kept long next conversion (%d in all)' % (len(set(G['SHORT_FAILS'])), len(_all)))
    sys.exit(4)
if '--fold-set' in ARGV: G['FOLDSET'] = set(_opt('--fold-set').split(','))
if CPT is not None and CPT > 1: G['ALIGN_TAILS'] = 1 << CPT
V8 = '--v8' in ARGV
if V8:
    G['V8'] = True
    G['V8_FOLDLIST'] = _opt('--fold-set', '').split(',')
    if '--ops10-file' in ARGV:      # colon words as opcodes: [[name, opcode], ...]
        import json
        G['X_OPS10'].update({n: op for n, op in json.load(open(_opt('--ops10-file')))})
    if '--supers-file' in ARGV:     # superinstructions: [[first, second, opcode], ...]
        import json
        G['SUPERS'] = {(a, b): op for a, b, op in json.load(open(_opt('--supers-file')))}
    if '--opcall-file' in ARGV:     # Iteration 121: op;CALL opcodes: [[name, opcode, label], ...]
        import json
        G['OPCALL'].update({n: op for n, op, _ in json.load(open(_opt('--opcall-file')))})
    if '--hotcalls-file' in ARGV:   # one-byte calls: [[old target address, opcode, name], ...]
        import json                 # (Iteration 13: the image side, for pricing; no engine runs them yet)
        G['HOTCALLS'].update({a: op for a, op, _ in json.load(open(_opt('--hotcalls-file')))})

# --bytehdr: byte-granular dictionary headers. The link is 1-3 bytes with
# its tag byte LAST (read backward from the nfa), names are not padded,
# code bodies are not padded at the end, and the call scale is 0. Only
# bodies that hold cell-sized things - data words, and code with inline
# cell operands or a builtin tail - get their START aligned. This needs
# the cv8b.4 overlay in the image, since the kernel's own SEARCH-WORDLIST
# and NAME> assume a cell link and an aligned name.
# Every CV8 image's form since bytehdr retired at 1 (Iteration 594): --v8 without it - CV8's full
# headers, s4's and s5's (frozen) - is refused, so a CV8 image is at --cpt 0 and its calls unscaled.
# The full-header side below is cpt16's.
BYTEHDR = '--bytehdr' in ARGV
if BYTEHDR and not (V8 and CPT == 0):
    sys.exit("--bytehdr requires --v8 --cpt 0")
if V8 and not BYTEHDR:
    sys.exit("--v8 requires --bytehdr: CV8's full headers retired (Iteration 594)")


# ---- the two-bit tag (Iteration 66, FORMAT-TAG2.md): --tag2 -----------
TAG2_ON = '--tag2' in ARGV
if TAG2_ON and not (V8 and CPT == 0):
    sys.exit("--tag2 requires --v8 --cpt 0")
# Iteration 95, the gene t2wide: --tag2-wide drops the 3-byte call; its first
# bytes 0x80-0xBF become 64 more one-byte codes (127 with 0x00-0x3E)
T2WIDE_ON = TAG2_ON and '--tag2-wide' in ARGV
G['T2WIDE'] = T2WIDE_ON
# Iteration 329: tag 2 at 4-byte cells too (FORMAT-TAG2.md's "left: 32-bit cells - before the
# Tegra"). A CREATE'd word's code field is [DOVAR or DODOES][the 4 bytes a DOES> call needs]
# padded to a cell - 5 bytes, align_up(5, CELL): 8 at both widths, so at 8-byte cells nothing
# changes, and at 4 it is two cells. The engine already finds the parameter field at
# align(body + 5) (DOVAR's and DODOES's TAG2 branches), as CREATE8 reserves and >BODY8 computes.


CO_ON = '--chainorder' in ARGV   # Iteration 732: chainorder - forward links their own three-byte form, carved from the four-byte one

def linklen(d):
    if TAG2_ON:
        assert not CO_ON or d < (1 << 29), 'link %d out of reach (chainorder: four bytes back keep 29 bits)' % d
        return 1 if d < 64 else 2 if d < (1 << 14) else 3 if d < (1 << 22) else 4
    assert d < (1 << (28 if CO_ON else 29)), 'link %d out of reach' % d                    # Iteration 416: four forms (732: 28 bits with chainorder)
    return 1 if d < 128 else 2 if d < 16384 else 3 if d < (1 << 21) else 4


def linkbytes(d, n):
    if d < 0:                                    # Iteration 732: chainorder's forward link - three bytes, its own tag
        e = -d; assert CO_ON and n == 3 and e < (1 << (21 if TAG2_ON else 20)), 'forward link %d out of reach' % e
        return bytes([e & 0xFF, (e >> 8) & 0xFF, (0xE0 if TAG2_ON else 0xF0) | (e >> 16)])
    if TAG2_ON:
        # tag 2: low byte first, the tag in the top two bits of the LAST byte -
        # the one before the name, read first (vm-lab.c PREVNFA)
        assert 0 <= d < (1 << (8 * n - 2)), "link %d out of %d bits" % (d, 8 * n - 2)
        return bytes([(d >> (8 * i)) & 0xFF for i in range(n - 1)] + [((n - 1) << 6) | (d >> (8 * (n - 1)))])
    if n == 1: return bytes([d])
    if n == 2: return bytes([d & 0xFF, 0x80 | (d >> 8)])
    if n == 3: assert d < (1 << 21); return bytes([d & 0xFF, (d >> 8) & 0xFF, 0xC0 | (d >> 16)])
    return bytes([d & 0xFF, (d >> 8) & 0xFF, (d >> 16) & 0xFF, 0xE0 | (d >> 24)])   # Iteration 416: 29 bits
if '--spec' in ARGV: G['SPEC'].update(_opt('--spec').split(','))
if '--escape' in ARGV:
    G['ESCAPE'] = True
    G['ESC_PRIMS'].update(G['ESC_PRIMS_ALL'])
    if '--escape2' in ARGV: G['ESC_PRIMS'].update(G['ESC2_PRIMS'])
if '--no-varslot' in ARGV: G['VARSLOT'] = False
HASHK_K = int(_opt('--hashk')) if '--hashk' in ARGV else None   # Iteration 729: the gene hashk's K (forth/cv8-hashk.4)
UB = 1 if V8 else 2                # bytes per stream unit
DOVARP = len(G['prims']) + 1       # after LIT32
DODOES = len(G['prims']) + 2

# --- phase 3: swap the CV8 compiler words in (cv8.4) -----------------
# cv8.4 defines its words as `;8`, `IF8`, ... because redefining `;` in
# the CELL image would break the cell compiler on the very next
# definition. Here the body of each `X8` becomes the body of `X`, so the
# emitted image's compiler emits CV8. The `X8` names stay, harmlessly.
# The suffix is a parameter, not a constant: every stage that emits its
# own encoding ships an overlay using the same trick with a different
# suffix (cv8.4 uses '8', cpt16.4 uses '16').
if '--compiler-overlay' in ARGV:
    OVERLAY_SUFFIX = ARGV[ARGV.index('--compiler-overlay') + 1]
elif '--cv8-compiler' in ARGV:
    OVERLAY_SUFFIX = '8'
else:
    OVERLAY_SUFFIX = None
CV8_COMPILER = OVERLAY_SUFFIX is not None
SRC_OF = {}          # destination word start -> source word start
SWAPPED = {}         # an X8 word whose body went into X: its start -> X's start (Iteration 38)

words, cells, tokn = G['words'], G['cells'], G['tokn']
read_ops, to_tokens, layout = G['read_ops'], G['to_tokens'], G['layout']
retag = G['retag']
idx_of, prims, stub_ops = G['idx_of'], G['prims'], G['stub_ops']

# Iteration 205 (fsys 2): --rebind NAMES - each primitive's compiled uses made
# calls to its Forth redefinition (the newest word of the name - the highest
# address - that is not the primitive's stub), so its handler can leave the engine. Set before any body
# is read; a name with no redefinition is left as it was.
if '--rebind' in ARGV:
    for _n in _opt('--rebind').split(','):
        _defs = [w for w in words if w['n'] == _n and stub_ops(w) is None]
        if _defs: G['REBIND'][_n] = max(_defs, key=lambda w: w['s'])['s']   # Iteration 211: the NEWEST - the dump lists words newest first
    print('rebind: %s' % ', '.join(sorted(G['REBIND'])))

align_up, LOOPS, STR = G['align_up'], G['LOOPS'], G['STR']
code_end = G['code_end']

# ---- the anchor -----------------------------------------------------
START = None
for l in open(DUMP, errors='replace'):
    m = re.match(r'^S (\d+) (\d+)', l)
    if m: START, HERE = int(m.group(1)), int(m.group(2)); break
if START is None:
    sys.exit("no S anchor line in %s - regenerate the dump with the "
             "current tools/dict-dump-addr.4" % DUMP)

# ---- the dictionary, oldest first ----------------------------------
order = list(reversed(words))          # definition order, as sod16.py numbers
for w in order:
    w['nfa']  = w['s'] - align_up(len(w['n']) + 1, CELL)
    w['link'] = w['nfa'] - CELL
starts = {w['s']: w for w in order}
num = {w['s']: i for i, w in enumerate(order)}

# The structure is checked, not assumed.
gaps = sum(1 for i in range(len(order) - 1)
           if order[i]['e'] != order[i + 1]['link'])
PROLOGUE = order[0]['link'] - START    # bytes before the first link cell

# ---- classify every body -------------------------------------------
# body[0] is a call to a runtime => the body is DATA behind that call.
DOVAR = {w['s'] for w in order if w['n'] == 'DOVAR'}
tails = collections.Counter()
for w in order:
    v = cells.get(w['s'])
    if v is not None and not (v & 1):
        t = w['s'] + CELL + v
        if t not in starts: tails[t] += 1
TAILS = sorted(tails)                  # deterministic: ascending address
tailnum = {t: len(order) + i for i, t in enumerate(TAILS)}

def classify(w):
    """('code', ops) or ('data', first-cell-target or None)."""
    v = cells.get(w['s'])
    if v is not None and not (v & 1):
        t = w['s'] + CELL + v
        if t in DOVAR or t in TAILS:
            return 'data', t
    ops = read_ops(w)
    if ops is not None and to_tokens(ops) is not None:
        return 'code', ops
    return 'data', None

# ---- numfirst (Iteration 733): forth/cv8-numfirst.4's (cv8t-numfirst.4's) words, in every dump ------
# The file's words from NUMFIRST-MARK on. Without --numfirst all of them out, before the hot-inline pass and the X8 rule
# below see its HEADER8 and INTERPRET8 (hot-inline foresees the swap: the last HEADER8 its HEADER); with --numfirst c (klookup: the engine's (FIND) skips, -DNUMFIRST) INTERPRET8 out too; the marker
# always out, DIGITS? and NF-FLAG headerless. The flag: the prologue's last padding byte (below).
NF_MODE = _opt('--numfirst') if '--numfirst' in ARGV else None
assert NF_MODE in (None, 'c', 'forth'), '--numfirst c or forth'
NF_HL = set()
_nfm = [i for i, w in enumerate(order) if w['n'] == 'NUMFIRST-MARK']
if _nfm:
    _nfw = [w for w in order[_nfm[-1]:] if w['n'] in ('NUMFIRST-MARK', 'DIGITS?', 'NF-FLAG', 'HEADER8', 'INTERPRET8')]
    _keep = set() if NF_MODE is None else {'DIGITS?', 'NF-FLAG', 'HEADER8'} | ({'INTERPRET8'} if NF_MODE == 'forth' else set())
    _drop = {w['s'] for w in _nfw if w['n'] not in _keep}
    order = [w for w in order if w['s'] not in _drop]
    NF_HL = {w['s'] for w in _nfw if w['n'] in ('DIGITS?', 'NF-FLAG') and w['s'] not in _drop}
    if NF_MODE:
        assert not [w for w in order if re.fullmatch(r'-?[0-9]+', w['n'])], 'numfirst: the image defines a name of digits'
    print('numfirst: %s' % {None: 'off', 'c': 'the C form - HEADER8 sets the flag', 'forth': 'the Forth form - INTERPRET8 and HEADER8'}[NF_MODE])
elif NF_MODE: sys.exit('numfirst: --numfirst, and no cv8-numfirst.4 in the dump')

# ---- inlining at the hottest call sites (Iteration 92): --hot-inline FILE K
# The list (lab/evolve/hotsites.py): [[caller, callee, k, share], ...], the
# hottest first. The first K this design can inline safely (sod16.py,
# inline_body) are spliced in as the bodies are read, just below.
import os as _os
# the words whose bodies this file rewrites after reading them - the run-time
# compiler's opcode constants under the tag (checked against that section)
T2_CONSTS = ('EXIT-OP', 'LIT16-OP', 'BRANCH-OP', '0BRANCH-OP', 'LIT32-OP', 'DOVAR-OP', 'DODOES-OP', 'LIT8-OP', 'LIT64-OP',
             'BRANCH8-OP', '?BRANCH8-OP', 'JIT-OP', 'CALL,')     # CALL,: its 3-byte limit, under t2wide (Iteration 95)
G['HOT_PATCHED'].update(T2_CONSTS)
if '--guard-abort' in ARGV: G['GUARD_ABORT'][0] = True      # Iteration 117: the gene abortif (sod16.guard_aborts)
if '--hot-inline' in ARGV and not _os.environ.get('SOD16_NO_HOTINL'):
    _want, _sel = int(ARGV[ARGV.index('--hot-inline') + 2]), []
    if CV8_COMPILER:                                 # the swap below, foreseen (sod16.py, final_word)
        _by8 = collections.defaultdict(list)
        for _w in order: _by8[_w['n']].append(_w)
        for _n, _ws in _by8.items():
            if len(_n) > len(OVERLAY_SUFFIX) and _n.endswith(OVERLAY_SUFFIX) and _n[:-len(OVERLAY_SUFFIX)] in _by8 and G['raw_read'](_ws[-1]):
                _dst = _by8[_n[:-len(OVERLAY_SUFFIX)]][-1]
                G['HOT_FINAL'][_ws[-1]['s']] = _dst['n']; G['HOT_BODY'][_dst['s']] = _ws[-1]['s']
                G['HOT_SKIP'].add(_dst['s']); G['HOT_SKIP'].update(x['s'] for x in _ws[:-1])
    for _c, _t, _k, _ in json.load(open(_opt('--hot-inline'))):
        if len(_sel) >= _want: break
        for _w in [x for x in order if G['HOT_FINAL'].get(x['s'], x['n']) == _c and x['s'] not in G['HOT_SKIP']]:
            _ops = G['raw_read'](_w) or []
            _at = [j for j, v in G['hot_sites'](_w, _ops).items() if v == (_t, _k)]
            if _at and G['inline_body'](_ops[_at[0]][1]) is not None and not any(_w['s'] < e < _w['e'] for e in G['ENTRIES']):
                _sel.append((_c, _t, _k)); break
            if _os.environ.get('SOD16_HOTINL_WHY'): print('hot-inline: not %s>%s#%d - %s' % (_c, _t, _k, G['HOT_WHY'][0] if _at else 'no such call'))
    G['HOTINL'].update(_sel)
    print('hot-inline: %d sites - %s' % (len(_sel), ', '.join('%s>%s#%d' % x for x in _sel)))

kind, info, tok = {}, {}, {}
for w in order:
    k, i = classify(w)
    kind[w['s']], info[w['s']] = k, i


if CV8_COMPILER:
    # `X8` body becomes `X`'s body, so the image's compiler emits CV8.
    _by = {}
    for w in order:
        _by.setdefault(w['n'], []).append(w)
    _n, _miss, _unmatched = 0, [], []
    for w in order:
        if (len(w['n']) <= len(OVERLAY_SUFFIX)
                or not w['n'].endswith(OVERLAY_SUFFIX) or w['n'] in ('HASH8', 'LINK-LEN8', 'NEXT-NFA88')): continue   # 731-732: hashk's, chainorder's - their own swaps below
        tgt = w['n'][:-len(OVERLAY_SUFFIX)]
        if tgt not in _by:
            _unmatched.append(w['n']); continue
        dst = _by[tgt][-1]
        if kind[w['s']] != 'code' or info[w['s']] is None:
            _miss.append(w['n']); continue
        kind[dst['s']], info[dst['s']] = 'code', list(info[w['s']])
        # A swapped body's operand offsets are relative to the SOURCE
        # word's old address, so anything that resolves an inline
        # address must use that base, not the destination's.
        SRC_OF[dst['s']] = w['s']
        SWAPPED[w['s']] = dst['s']
        _n += 1
    print("compiler overlay '%s': %d word bodies swapped in%s%s"
          % (OVERLAY_SUFFIX, _n, "; NOT translatable: %s" % _miss if _miss else "",
             "; no such target: %s" % _unmatched if _unmatched else ""))

# ---- the X8 copies dropped (Iteration 38): --drop-x8 -----------------
# After the swap every X8 word is a second copy of its X's code, kept only
# because something reaches it: copied bodies call X8 words (VARIABLE,
# with VARIABLE8's body, calls CREATE8) and POSTPONE them. Each such call
# goes to X - the same code - and (POSTPONE) operands resolve to X through
# body_at below; then the X8 words leave the image: 8.1% of seed 6's
# smallest design, 7.7% of its fastest (lab/evolve, Iteration 38).
#
# Every call or (POSTPONE) of any X8 goes to its X - the latest code under
# that name: cv8.4's WHILE8 calls IF8, and with run-time fusion IF is
# cv8-fuse.4's, as seed 7's designs were built. One exception (Iteration
# 41): a later X8 that defers to the one it replaces (cv8-fuse-loop.4, retired at 641; kept general)
# calls an EARLIER X8 OF ITS OWN NAME - from X too, whose code it is - and
# that call stays, keeping the earlier one; sent to X it would call itself.
def _refs(ws, skip=(), chain=None):       # every call target and (POSTPONE) target in these words' code
    r = set()
    for _w in ws:
        if kind[_w['s']] != 'code' or not info[_w['s']]: continue
        _, _cs, _, _, _ = layout(info[_w['s']])
        for _j, (_k, _pl) in enumerate(info[_w['s']]):
            if _k == 'C': r.add(_pl)
            elif _k == 'XT':
                # a (POSTPONE) of a swapped X8 resolves to its X (body_at) -
                # unless it is a deferral to an earlier one of its own name:
                # POSTPONE of an IMMEDIATE word compiles (POSTPONE), not a
                # call, so cv8-fuse-loop.4's ?DO8 reaches the old ?DO8 so
                _t = SRC_OF.get(_w['s'], _w['s']) + _cs[_j] + _pl
                if _t not in skip or (chain and chain(_w['s'], _t)): r.add(_t)
    return r
DROPPED = {}
import os as _os
if CV8_COMPILER and '--drop-x8' in ARGV and SWAPPED:   # 589: the lean-off switches (SOD16_NO_LEAN, _NO_DROPX8, _NO_DROPTOOL) retired with lean 0
    _nm = {w['s']: w['n'] for w in order}
    def _chain(caller, t):                # a later X8 (or its X) deferring to an earlier one of its name
        src = SRC_OF.get(caller, caller)
        return src in SWAPPED and _nm.get(src) == _nm.get(t) and t < src
    for _w in order:
        if kind[_w['s']] == 'code' and info[_w['s']]:
            info[_w['s']] = [('C', SWAPPED[_pl]) if _k == 'C' and _pl in SWAPPED and not _chain(_w['s'], _pl) else (_k, _pl)
                             for _k, _pl in info[_w['s']]]
    _cand = set(SWAPPED)                                        # every X8: out unless a deferral still calls it
    while True:
        _r = _refs([w for w in order if w['s'] not in _cand], skip=SWAPPED, chain=_chain)
        _back = {s for s in _cand if s in _r}
        if not _back: break
        _cand -= _back
    DROPPED = {s: SWAPPED[s] for s in _cand}
    _out = set(DROPPED)
    _gone = [w for w in order if w['s'] in _out]
    order = [w for w in order if w['s'] not in _out]
    print('drop-x8: %d copies out, %d bytes of the old image' % (len(_gone), sum(w['e'] - w['link'] for w in _gone)))

# ---- hashk (Iteration 729): forth/cv8-hashk.4's HASH8 (HASHK until 731), in every dump ------
# With --hashk its body becomes the newest HASH's (unless HASH is a primitive's stub - the engine's hash then, by
# -DHASHK); with or without, HASH8 leaves the image - nothing may refer to it.
_hk = [w for w in order if w['n'] == 'HASH8']
if _hk:
    _h = _hk[-1]
    assert _h['s'] not in _refs([w for w in order if w['s'] != _h['s']]), 'hashk: a word refers to HASH8'
    if HASHK_K:
        _d = [w for w in order if w['n'] == 'HASH' and w['s'] < _h['s']]
        assert _d and kind[_h['s']] == 'code' and info[_h['s']] is not None, 'hashk: no HASH, or HASH8 not translatable'
        if stub_ops(_d[-1]) is None:
            kind[_d[-1]['s']], info[_d[-1]['s']] = 'code', list(info[_h['s']]); SRC_OF[_d[-1]['s']] = _h['s']
    order = [w for w in order if w['s'] != _h['s']]
    print('hashk: %s; HASH8 out' % ('K %d, HASH its body' % HASHK_K if HASHK_K else 'off'))
elif HASHK_K: sys.exit('hashk: --hashk, and no HASH8 in the dump (forth/cv8-hashk.4)')

# ---- chainorder (Iteration 732): forth/cv8-chainorder.4's (cv8t-chainorder.4's) link words, in every dump ----
# With --chainorder each X8's body becomes its X's (unless that X is a primitive's stub - the engine's PREVNFA then,
# by -DCHAINORDER); with or without, they leave the image - nothing may refer to them.
_CO8 = {'LINK-LEN8': 'LINK-LEN', 'NEXT-NFA88': 'NEXT-NFA8'}
_c8 = {w['n']: w for w in order if w['n'] in _CO8}
if _c8:
    _c8s = {w['s'] for w in _c8.values()}
    assert not (_c8s & set(_refs([w for w in order if w['s'] not in _c8s]))), 'chainorder: a word refers to its link words'
    if '--chainorder' in ARGV:
        assert len(_c8) == 2, 'chainorder: not both link words in the dump'
        for _x8, _w8 in _c8.items():
            _d = [w for w in order if w['n'] == _CO8[_x8] and w['s'] < _w8['s']]
            assert _d and kind[_w8['s']] == 'code' and info[_w8['s']] is not None, 'chainorder: no %s' % _CO8[_x8]
            if stub_ops(_d[-1]) is None:
                kind[_d[-1]['s']], info[_d[-1]['s']] = 'code', list(info[_w8['s']]); SRC_OF[_d[-1]['s']] = _w8['s']
    order = [w for w in order if w['s'] not in _c8s]
    print('chainorder: %s; its link words out' % ('on, forward links their own form' if '--chainorder' in ARGV else 'off'))
elif '--chainorder' in ARGV: sys.exit('chainorder: --chainorder, and no cv8-chainorder.4 in the dump')

# ---- the dump tool and dead shadowed words left out (Iteration 39) ---
# tools/dict-dump-addr.4 is loaded LAST, to write this very dump: its
# words (NFA ... DUMP) came into every image, 490-688 bytes of seed 6's
# front, and nothing in the running system uses them. And a word defined
# again under the same name is reachable by name no more; if nothing calls
# it or (POSTPONE)s it either (cv8.4's FOLD-OP under cv8-fuse.4's), it is
# reachable not at all. Both leave `order` only where nothing refers to
# them - checked, not assumed.
DUMPTOOL = ('NFA', 'BP', 'BE', 'NFATAB', '#NFA', 'TA', 'CELLB', 'INIT-NFATAB', 'COLLECT', 'SWAPC', 'SORTNFA', 'DUMP', 'PROLOGUE-DUMP')
if '--drop-dumptool' in ARGV:
    _names = [w['n'] for w in order]
    _k = len(_names) - 1 - _names[::-1].index('NFA') if 'NFA' in _names else None
    _tool = order[_k:] if _k is not None and all(w['n'] in DUMPTOOL for w in order[_k:]) else []
    _keep = order[:_k] if _tool else order
    _r = _refs(_keep)
    if any(w['s'] in _r for w in _tool):
        print('drop-dumptool: a word refers to the dump tool - kept'); _tool = []
    _seen, _shadow = set(), []
    for w in reversed(_keep):
        if w['n'] in _seen and kind[w['s']] == 'code' and w['s'] not in _r: _shadow.append(w)
        _seen.add(w['n'])
    _out = set(w['s'] for w in _tool + _shadow)
    order = [w for w in order if w['s'] not in _out]
    print('drop-dumptool: %d dump-tool words, %d dead shadowed (%s) out, %d bytes of the old image'
          % (len(_tool), len(_shadow), ' '.join(w['n'] for w in _shadow) or '-', sum(w['e'] - w['link'] for w in _tool + _shadow)))

# ---- scratch buffers out of the file (Iteration 44): --bss ----------
# TIB, POCKET and INCLUDE-BUFFER are VARIABLEs with an ALLOT: 1,296 bytes
# of every image that are only ever written before they are read. Each
# becomes a word that pushes START + an offset past the image's end - a
# LITOFF patched once the layout is known - and its parameter field moves
# there: v8pfa and remap_pfa_off send references to it, DP starts past
# them, and the engine's memory there is zero (a static array). NAMEBUF
# stays: FIND reads it for every candidate, and a call would cost more
# than a variable.
BSS_WORDS = ('TIB', 'POCKET', 'INCLUDE-BUFFER')
BSS, BSS_OFF, BSS_END = {}, {}, None
if V8 and CV8_COMPILER and '--bss' in ARGV and not _os.environ.get('SOD16_NO_BSS'):
    _start = [w for w in order if w['n'] == 'START']
    for _n in BSS_WORDS:
        _ws = [w for w in order if w['n'] == _n]
        if not _ws or not _start: continue
        _w = _ws[-1]
        if kind[_w['s']] != 'data' or not G['is_var'](_w['s']): continue    # only a VARIABLE and its ALLOT
        BSS[_w['s']] = (_w['s'] - START + CELL, _w['e'] - (_w['s'] + CELL))  # old parameter field, its bytes
        kind[_w['s']], info[_w['s']] = 'code', [('LITOFF', 0), ('C', _start[-1]['s']), ('P', '@'), ('P', '+'), ('P', 'EXIT')]
    print('bss: %s out of the file, %d bytes' % (' '.join(w['n'] for w in order if w['s'] in BSS), sum(n for _, n in BSS.values())))

# ---- FILL and CMOVE: their own bodies the opcode too (Iteration 50) --
# With FILL or CMOVE a format-10 opcode, calls in the image's code become it
# (ops10_rewrite); code compiled at RUN time still calls the colon word -
# the sieve's FILL. So its body becomes the opcode and EXIT: the same work -
# the body was checked against the definition the opcode does (ops10_at) -
# for a call and two dispatches instead of 12-14 a byte, and its loop gone.
# Only these two, which never look at their caller's return address (I J
# UNLOOP (DO) do), and only where the design has them: no recorded design.
_OPB = ('FILL', 'CMOVE', 'SCAN', 'SKIP', '(PARSE)', 'HASH', 'PLACE')   # TABS>BL gone: Iteration 148     # Iteration 54: the input side's too
if '--op-bodies' in ARGV: _OPB += ('(FIND)', '(>NUMBER)', 'THREAD-FIND', '+!', '?DUP', '2@', '2!', '>', '0=')   # Iteration 92: the gene opbody; 290: 2@ 2!
for _n in _OPB:
    if _n not in G['X_OPS10']: continue
    _at = {a: n for a, n in G['ops10_at']().items() if n == _n}
    _w = [w for w in order if w['s'] in _at]
    if _w: kind[_w[-1]['s']], info[_w[-1]['s']] = 'code', [('P', _n), ('P', 'EXIT')]

# ---- the [opcode EXIT] words among the primitives (Iteration 292): --op-inline ----
# PRIMITIVE? asks by address - below (PRIMITIVES-END) - so placed there, a word the loop
# above made [opcode EXIT] is compiled at run time as its opcode, not called: every
# COMPILE, copies a primitive's body (the cv8 and cv8t overlays one byte, or the escape's
# two; cpt16's one token), so code compiled at run time - bubble's 2@ and 2! - saves the
# call and the EXIT. Only a word defined once: a later definition of a name must stay the
# one FIND finds, and this moves the word to the dictionary's start.
if '--op-inline' in ARGV:
    _nm = [w['n'] for w in order]
    if '(PRIMITIVES-END)' in _nm:
        _k = _nm.index('(PRIMITIVES-END)')
        _mv = [w for w in order[_k + 1:] if kind[w['s']] == 'code' and info[w['s']] == [('P', w['n']), ('P', 'EXIT')] and _nm.count(w['n']) == 1]
        _ids = {id(w) for w in _mv}
        order = order[:_k] + _mv + [w for w in order[_k:] if id(w) not in _ids]
        print('op-inline: %d word(s) among the primitives: %s' % (len(_mv), ' '.join(w['n'] for w in _mv) or '-'))

# ---- one-byte calls (Iteration 14): --hotcalls N --------------------
# The targets with the most call sites in the image's code take the bytes
# 0xE0-0xFF, through a table in the header (2 bytes an entry). Chosen here,
# from the design's own code, before anything is sized: a site before an
# inline operand counts last (its operand stays aligned, so what it saves
# depends on where it lands), and a target must have three sites - two
# would only pay for its entry. lab/evolve/callsites.py priced it.
import os as _os
HOT = []
if V8 and '--hotcalls' in ARGV and not TAG2_ON and not _os.environ.get('SOD16_NO_HOTCALLS'):
    _free, _all = collections.Counter(), collections.Counter()
    for w in order:
        if kind[w['s']] != 'code': continue
        _ops = info[w['s']]
        for _j, (_k, _pl) in enumerate(_ops):
            if _k != 'C': continue
            _all[_pl] += 1
            if not G['before_operand'](_ops, _j): _free[_pl] += 1
    _rank = sorted(_all, key=lambda a: (-_free[a], -_all[a], a))
    HOT = [a for a in _rank if _free[a] >= 3][:min(32, int(_opt('--hotcalls')))]
    G['HOTCALLS'].update({a: 0xE0 + i for i, a in enumerate(HOT)})
    print('one-byte calls: %d targets, %d sites' % (len(HOT), sum(_all[a] for a in HOT)))

# ---- the two-bit tag: the design's operations ranked ------------------
# Every operation this design's engine has (sod16 t2_names) gets a code: the
# pinned ones - NOOP at 0 (padding is NOOPs), what the run-time compiler
# writes by constant - then the rest by the reference profile's weight
# (--tag2-rank FILE: name -> weight, each selected workload equal), then by
# how often the image's code uses it. 63 one-byte codes, the escape at 0x3F,
# the rest escaped. Exact counts, so the numbering - and the image - are
# reproducible. Before anything is sized: sizes depend on it.
T2MAP = None
G['JIT_ON'] = '--jit' in ARGV           # Iteration 81: the JIT's opcode among the tag's operations (sod16 t2_names)
# Iteration 710, the gene jitdead (mechanism 9's V1', results/drafts/triz-706.md): the JIT's header the code alone - the
# native offset kept in a translated word's dead body, its trigger then JITN (engine/jit.c), a code of its own, pinned
G['JITDEAD_ON'] = G['JIT_ON'] and '--jit-dead' in ARGV
JITDEAD = G['JITDEAD_ON']
if V8 and _os.environ.get('SOD16_T2NAMES'):        # the names behind the reference ranking (lab/evolve/tag2-rank.py)
    json.dump({str(k): v for k, v in G['t2_names']().items()}, open(_os.environ['SOD16_T2NAMES'], 'w'))
if TAG2_ON:
    _names = G['t2_names']()
    _static = collections.Counter()
    for w in order:
        if kind[w['s']] != 'code': continue
        _ops = info[w['s']]
        for _j in range(len(_ops)):
            _L = G['opcode_L'](_ops, _j)
            if _L is not None: _static[_L] += 1
    _ref = json.load(open(_opt('--tag2-rank'))) if '--tag2-rank' in ARGV else {}
    _pin = [idx_of[n] for n in ('NOOP', 'EXIT', 'LIT', 'BRANCH', '?BRANCH')]
    _pin += [G['V8_LIT8'], G['V8_LIT32'], G['V8_LIT64'], G['V8_DOVAR'], G['V8_DODOES']]
    _pin += [G['X_OPS10'][n] for n in ('BRANCH8', '?BRANCH8') if n in G['X_OPS10']]
    _pin += [G['T2_JIT']] if '--jit' in ARGV else []   # Iterations 80-81: every run-time word's first byte - no slot
    _pin += [G['T2_JITN']] if JITDEAD else []           # Iteration 710: a translated word's trigger (engine/jit.c)
    # the run-time loop compiler (cv8-fuse-loopall.4; the partial cv8-fuse-loop.4
    # retired at 641): its loop opcodes, pinned - loopall has no fallback
    if any(x['n'] == 'LOOPTAB' for x in order):
        _pin += [G['X_OPS10'][n] for n in ('(DO)', '(LOOP)', '(+LOOP)', '(?DO)', '(LEAVE)', 'I', 'J', 'UNLOOP')
                 if n in G['X_OPS10'] and G['X_OPS10'][n] not in _pin]
    # the run-time immediates (forth/cv8t-fuse-imm.4): IMM-OPS holds one-byte
    # codes, as the loop tables do - so its keeping forms are pinned where the
    # design has them (Iteration 176: escaped, fib's DUP -1 + and DUP 2 < went
    # unfused, and an escaped form costs the two dispatches it saves)
    if any(x['n'] == 'VAR-OPS' for x in order):    # 689: rtvar's vf and vs (forth/cv8-fuse-var.4) in one byte under the tag
        _pin += [x for x in (G['X_VF'], G['X_VS']) if x not in _pin]
    if any(x['n'] == 'IMM-OPS' for x in order):
        _pin += [G['X_OPS10'][n] for n in ('DUP+I', 'DUP<I') if n in G['X_OPS10'] and G['X_OPS10'][n] not in _pin]
    # Iteration 412: rtiplus's I+ - the run-time fuser's (I, +) -> I+ entry in SUPER-TABLE, which on the tag holds
    # one-byte codes as the loop tables do - pinned where it is in the table: escaped, the entry was dropped and the
    # fusion never fired (seed 60's 4ac602c8bd: the loop's I, a fifth of its dispatches, unfused with rtiplus on).
    if ('--rtfuse' in ARGV and any(x['n'] == 'SUPER-TABLE' for x in order) and 'I+' in G['X_OPS10'] and 'I' in G['X_OPS10']
            and G['X_OPS10']['I+'] not in _pin):
        _pin += [G['X_OPS10']['I+']]
    assert all(p in _names for p in _pin), [p for p in _pin if p not in _names]
    # --tag2-hot W: an operation weighing at least W in the reference is hot -
    # ranked first, by weight; the rest by how often the image uses it. 0:
    # every weighed operation hot (speed first); large: none (size first).
    _hot = float(_opt('--tag2-hot')) if '--tag2-hot' in ARGV else 0.0
    def _key(x):
        wt = _ref.get(_names[x], 0)
        return (0, -wt, -_static[x], x) if wt > 0 and wt >= _hot else (1, -_static[x], -wt, x)
    _rest = sorted((x for x in _names if x not in _pin), key=_key)
    _all = _pin + _rest
    _bytes = list(range(63)) + (list(range(0x80, 0xC0)) if T2WIDE_ON else [])   # the one-byte codes, in rank order
    assert len(_all) <= len(_bytes) + 256, "%d operations: more than %d one-byte codes and 256 escaped" % (len(_all), len(_bytes))
    T2MAP = {'one': {x: _bytes[c] for c, x in enumerate(_all[:len(_bytes)])}, 'esc': {x: s for s, x in enumerate(_all[len(_bytes):])}, 'escc': 0x3F}
    # Iteration 180 kept X;CALL to the base band (0x00-0x3E) after five wrong
    # corpora; Iteration 191 found the cause - padding between an X;CALL and
    # its call (tools/sod16.py opcall_rewrite) - and every band is open again.
    G['TAG2'][0] = T2MAP
    print('tag 2: %d operations, %d one-byte, %d escaped; %d escaped uses in the image (a byte each)'
          % (len(_all), len(T2MAP['one']), len(T2MAP['esc']), sum(_static[x] for x in T2MAP['esc'])))
    # the run-time compiler's opcode constants (forth/cv8t.4) - each a body
    # [LIT n][EXIT] - rewritten to this design's codes; the short branches'
    # to their codes, or 0 where the design has none
    _cn = {'EXIT-OP': 1, 'LIT16-OP': 2, 'BRANCH-OP': 3, '0BRANCH-OP': 4, 'LIT32-OP': 68,
           'DOVAR-OP': 69, 'DODOES-OP': 70, 'LIT8-OP': 71, 'LIT64-OP': 124}
    _cx = {'BRANCH8-OP': 'BRANCH8', '?BRANCH8-OP': '?BRANCH8', 'JIT-OP': None}   # JIT-OP: forth/cv8t-jit.4
    assert set(_cn) | set(_cx) <= set(T2_CONSTS), 'tag 2: an opcode constant --hot-inline does not know (T2_CONSTS)'
    _done = set()
    for w in order:
        if w['n'] not in _cn and w['n'] not in _cx: continue
        _ops = info[w['s']]
        _lj = [j for j, (k, _p) in enumerate(_ops) if k in ('LIT', 'LITX')]
        assert kind[w['s']] == 'code' and len(_lj) == 1, ('tag 2: an opcode constant not [LIT n][EXIT]', w['n'], _ops)
        _k, _p = _ops[_lj[0]]
        if w['n'] in _cn:
            assert _p == _cn[w['n']], ('tag 2: unexpected value', w['n'], _p)
            _ops[_lj[0]] = (_k, T2MAP['one'][_p])
        else:
            _x = G['X_OPS10'].get(_cx[w['n']]) if _cx[w['n']] else (G['T2_JIT'] if '--jit' in ARGV else None)
            _ops[_lj[0]] = (_k, T2MAP['one'][_x] if _x is not None else 0)
        _done.add(w['n'])
    print('tag 2: %d opcode constants rewritten' % len(_done))
    if T2WIDE_ON:     # Iteration 95: CALL, (cv8t.4) takes 3 bytes below 4 MB; wide, 4 past 16 KB
        _hit = 0
        for w in order:
            if w['n'] != 'CALL,' or kind[w['s']] != 'code': continue
            for _j, (_k, _p) in enumerate(info[w['s']]):
                if _k in ('LIT', 'LITX') and _p == 4194304: info[w['s']][_j] = (_k, 16384); _hit += 1
        assert _hit, 'tag 2 wide: no CALL, holding the 3-byte limit 4194304'
        print('tag 2 wide: CALL,\'s 3-byte limit patched to 16 KB in %d place(s)' % _hit)

# ---- the gene factor (Iteration 267): --factor [--factor-hot FILE] ----------
# Repeated straight-line code moved into bodies the converter makes and never
# names (results/drafts/factor-plan.md; Iteration 263 priced it at 154 bytes of
# the smallest image). A run - two or more whole operations, none of which
# depends on where it sits (no branch, branch target, inline operand, string,
# alignment or relocated literal) or on the return stack below it (no EXIT, no
# RA_WORDS - I, J, EXECUTE, the loop words - no unbalanced >R or R>, no call to
# a word that reads its caller's return address) - that recurs in cold code
# becomes one headerless body [run][EXIT] past the end of the image, and each
# use a call to it: 2 bytes under the tag, against the run's own.
#
# A use keeps the run's size in CELLS: the call, then a GAP holding the rest
# (sod16 op_cells - no bytes in the image). Branches, loop operands, xts, DOES>
# entries and the relocated literals are all found by old cell offsets or by
# op adjacency, so every one of them in the word stays right untouched.
#
# The compiler's swapped bodies (SRC_OF) take part: their xts resolve from
# the source word's address plus an old cell offset, which a GAP keeps.
#
# Hot words keep their code, by the reference profile (--factor-hot FILE,
# lab/evolve/hotwords.py: name -> the largest share of the selection
# workloads' dispatches the word took in the reference designs): a word
# missing from it, or at --factor-share of the dispatches or more, is left as
# it is - a use costs a call and a return every time it runs. Counted on the
# smallest design (3456ac1e5e, Iteration 267): below 0.1% -41 image bytes for
# +0.007% dispatches; below 1% -95 for +0.17%; every word -127 for +1.98%.
# Greedy by net bytes, k uses x (len - 2) - (len + 1), with lazy
# re-evaluation (a run's worth only falls as others take its places).
import heapq as _hq
FACTOR_KEYS, FACTOR_RUNS, FACTOR_USES = set(), {}, {}
FACTOR_INWORD = 0                   # Iteration 276: the changed words' code, encoded before minus after
FACTOR_HOT = float(_opt('--factor-share') or 1e-3)   # --factor-share X: a word below X of the dispatches is factored
FACTOR_MAXLEN = 16                        # operations in a run, at most
if V8 and TAG2_ON and BYTEHDR and '--factor' in ARGV and not _os.environ.get('SOD16_NO_FACTOR'):
    _hotw = json.load(open(_opt('--factor-hot'))) if '--factor-hot' in ARGV else {}
    _LRT = set()                          # the locals runtime: a LIT before a call to one is relocated by adjacency
    for _n in ('L-LSAVE-XT', 'L-L!-XT', 'L-LZERO-XT', 'L-LRESTORE-XT'):
        _w = [x for x in order if x['n'] == _n]
        _v = cells.get(_w[0]['s'] + CELL) if _w else None
        if _v: _LRT.add(START + _v)
    _NO_P = {'EXIT'} | set(G['RA_WORDS'])
    _OK = ('P', 'C', 'LIT', 'VF', 'VS', 'LOC', 'SP', 'ADDI', 'EQI', 'SADDI', 'DADDI', 'DLTI')
    def _safe(ops, j):
        k, pl = ops[j]
        if k not in _OK: return False
        if k == 'P' and pl in _NO_P: return False
        if k == 'SP' and set(pl) & _NO_P: return False
        if k == 'C' and (pl in _LRT or G['before_operand'](ops, j) or not G['ra_safe'](pl)): return False
        if k == 'LIT' and j + 1 < len(ops) and ops[j + 1][0] == 'C' and ops[j + 1][1] in _LRT: return False
        if j and ops[j - 1][0] == 'OC': return False      # X;CALL's call stays right behind it
        return True
    def _rs_ok(run):                      # balanced, and nothing below its own entry: sod16 rs_walk, pairs expanded
        return G['rs_walk']([('P', x) for k, pl in run for x in ((pl,) if k == 'P' else pl if k == 'SP' else ())], True)
    _sz = {}
    def _bytes(op):
        if op not in _sz: G['OP_CTX'][0] = None; _sz[op] = G['op_bytes'](op[0], op[1], 0)
        return _sz[op]
    _tails = set(G['ENTRIES']) | set(TAILS)
    _segs, _kept = [], 0
    for w in order:
        s0 = w['s']
        if kind[s0] != 'code' or not info[s0] or stub_ops(w) is not None: continue
        if w['n'] in G['HOT_PATCHED'] or w['n'] in DUMPTOOL or s0 in BSS: continue
        if any(s0 < e < w['e'] for e in _tails): continue
        if _hotw.get(w['n'], 1.0) >= FACTOR_HOT: _kept += 1; continue
        ops = info[s0]
        cs, tg = G['branch_targets'](ops)
        j = 0
        while j < len(ops):
            if not _safe(ops, j): j += 1; continue
            i = j; j += 1
            while j < len(ops) and _safe(ops, j) and cs[j] not in tg: j += 1
            if j - i >= 2: _segs.append((s0, i, j))
    _occ = collections.defaultdict(list)
    for s0, a, b in _segs:
        ops = info[s0]
        for i in range(a, b - 1):
            for j in range(i + 2, min(b, i + FACTOR_MAXLEN) + 1):
                _occ[tuple(ops[i:j])].append((s0, i))
    _len = {r: sum(_bytes(x) for x in r) for r, o in _occ.items() if len(o) >= 2}
    _occ = {r: o for r, o in _occ.items() if r in _len and _len[r] > 2 and _rs_ok(r)}
    _taken = collections.defaultdict(set)          # word -> op indices now in a chosen use
    def _free(r):
        n, out, last = len(r), [], {}
        for s0, i in _occ[r]:                      # in order: the dump's words, then positions
            if i < last.get(s0, -1) or any(x in _taken[s0] for x in range(i, i + n)): continue
            out.append((s0, i)); last[s0] = i + n
        return out
    def _worth(r, k): return k * (_len[r] - 2) - (_len[r] + 1)
    _heap = [(-_worth(r, len(o)), r) for r, o in _occ.items()]
    _hq.heapify(_heap)
    _chosen = []
    while _heap:
        _v, r = _hq.heappop(_heap)
        f = _free(r); v = _worth(r, len(f))
        if v <= 0: continue
        if _heap and v < -_heap[0][0]: _hq.heappush(_heap, (-v, r)); continue
        _chosen.append((r, f))
        for s0, i in f: _taken[s0].update(range(i, i + len(r)))
    _base = max(w['e'] for w in order) + 4096 * CELL
    _repl = collections.defaultdict(list)
    for n_, (r, f) in enumerate(_chosen):
        key = _base + n_ * 64 * CELL
        c_ = sum(G['op_cells'](*x) for x in r)
        w = {'n': '(F%d)' % n_, 's': key, 'e': key + c_ + CELL, 'nfa': key, 'link': key}
        order.append(w); starts[key] = w
        kind[key] = 'code'; body = list(r) + [('P', 'EXIT')]
        info[key] = G['fold_exit'](body) if G['FOLD'] else body
        FACTOR_KEYS.add(key); FACTOR_RUNS[key] = r; FACTOR_USES[key] = len(f)
        for s0, i in f: _repl[s0].append((i, len(r), key, c_))
    _sf, _cw = list(G['SHORT_FAILS']), G['CUR_WORD'][0]       # measuring must leave no short-branch record
    def _tlen(s0, ops): G['CUR_WORD'][0] = s0; return len(to_tokens(ops))
    _before = {s0: _tlen(s0, info[s0]) for s0 in _repl}
    for s0, rs in _repl.items():
        ops = list(info[s0])
        for i, n, key, c_ in sorted(rs, reverse=True):
            ops[i:i + n] = [('C', key), ('GAP', c_ - CELL)]
        info[s0] = ops
    FACTOR_INWORD = sum(_before[s0] - _tlen(s0, info[s0]) for s0 in _repl)
    G['SHORT_FAILS'][:] = _sf; G['CUR_WORD'][0] = _cw
    print('factor: %d bodies, %d uses; %d words kept as hot, %d runs considered' % (len(_chosen), sum(FACTOR_USES.values()), _kept, len(_occ)))

for w in order:
    G['CUR_WORD'][0] = w['s']          # Iteration 199
    if kind[w['s']] == 'code': tok[w['s']] = to_tokens(info[w['s']])
_short_fails_out()
if FACTOR_KEYS:                         # Iteration 276: measured, not estimated - each changed word encoded before and after
    _bod = sum(len(tok[k]) for k in FACTOR_KEYS)
    print("factor: the words' code %d bytes smaller (the runs out, the calls and any padding in), the bodies %d: %d bytes before placement"
          % (FACTOR_INWORD, _bod, FACTOR_INWORD - _bod))

# ---- new sizes ------------------------------------------------------
def tail_bytes(w):
    """Unheadered data compiled after this word's code - see code_end.

    A PRIMITIVE stub is read by shape, not by walking, so code_end does
    not apply to it and would report its second cell as a tail."""
    if kind[w['s']] != 'code' or w['s'] in FACTOR_KEYS or stub_ops(w) is not None: return 0
    return w['e'] - code_end(w)

def body_needs_align(w):
    """In bytehdr mode only these bodies start on a cell boundary."""
    if kind[w['s']] != 'code': return True
    if tail_bytes(w): return True
    return any(k in ('OPD', 'XT', 'STR', 'ALN') for k, _ in (info[w['s']] or []))


def cfd(s):
    """Iteration 329: the code field's bytes of data word s - two cells for a tag-2 CREATE'd
    word at 4-byte cells (opcode + the 4-byte DOES> call), one cell otherwise."""
    return align_up(5, CELL) if (TAG2_ON and DATAPRIMS and info.get(s) is not None) else CELL

# Iteration 341, the gene jitimg (results/drafts/next-genes.md): the image's own words JIT
# candidates - each given the header a word compiled at run time gets (forth/cv8t-jit.4): [the JIT
# opcode][its bytecode's length | 2^31], translated on its first call or left bytecode (the length
# word 0). 1: the outer interpreter - the words jitleft.py found left (INTERPRET, PARSE-WORD, ...);
# 2: every code word. Only plain ones: no inline aligned data, no tail, not headerless, and nothing
# that lands inside them - the body's address unchanged (the kernel finds it from the name), the
# header its first five bytes, the tokens after.
JITIMG = int(_opt('--jitimg')) if '--jitimg' in ARGV else 0
JITIMG_OUTER = ('INTERPRET', 'PARSE-WORD', 'REFILL', 'WORD', '?STACK', 'C,', 'HERE', 'CMOVE>', 'PARSE',
                '(PARSE)', 'SOURCE', 'COMPILE,', 'LITERAL', 'NUMBER?', '(NUMBER?)', '>NUMBER', 'FIND', 'COUNT')
JH = set()
def _jitimg_pick():
    if not (JITIMG and G.get('JIT_ON')): return
    refs = set()
    for w in order:
        for k, pl in ((info[w['s']] or []) if kind[w['s']] == 'code' else []):
            if k in ('C', 'XT') and isinstance(pl, int): refs.add(pl)
        if kind[w['s']] == 'data' and isinstance(cells.get(w['s']), int): refs.add(cells.get(w['s']))
    for w in order:
        s0 = w['s']
        if kind[s0] != 'code' or s0 in HL or tail_bytes(w): continue
        if JITIMG == 1 and w['n'] not in JITIMG_OUTER: continue
        if any(k in ('OPD', 'XT', 'STR', 'ALN') for k, _ in (info[s0] or [])): continue
        if any(s0 < r < w['e'] for r in refs): continue
        JH.add(s0)

def jh_pad(w):
    """Iteration 710 (jitdead): the bytes after a JIT-headed image word's tokens - its body made four bytes long, room
    for the native offset (engine/jit.c); 0 for any other word."""
    return max(0, 4 - len(tok[w['s']]) * UB) if JITDEAD and w['s'] in JH else 0
def new_body_bytes(w):
    if kind[w['s']] == 'code':
        jh = (1 + jh_pad(w) if JITDEAD else 5) if w['s'] in JH else 0          # Iteration 341: the JIT header; 710: jitdead's
        if BYTEHDR:
            return jh + len(tok[w['s']]) * UB + tail_bytes(w)
        return align_up(jh + len(tok[w['s']]) * UB, CELL) + tail_bytes(w)
    if info[w['s']] is not None:
        # [pad][call token][parameter field, CELL aligned]
        # The pad goes BEFORE the token so the parameter field, which is
        # the address just past it, stays CELL aligned for `@`.
        return cfd(w['s']) + (w['e'] - w['s'] - CELL) + ((NT_NEW - NT_OLD) * CELL if w['s'] == FW_S0 else 0)   # Iteration 204; 329: cfd
    return w['e'] - w['s']             # opaque: copied verbatim

# The thread each word belongs to, needed BEFORE placement in bytehdr
# mode: a link's length depends on its distance, and its distance is to
# the previous word in the same thread. Hashing needs only the name and
# the thread count, both known now.
_FW = [w for w in order if w['n'] == 'FORTH-WORDLIST']
if not _FW:
    sys.exit("no FORTH-WORDLIST in the dump")
_NTH = cells.get(_FW[0]['s'] + CELL, 0)
if not (1 <= _NTH <= 4096):
    sys.exit("FORTH-WORDLIST declares %r threads" % _NTH)


if '--threads' in ARGV:    # Iteration 204: the links are sized by the chains they will be on
    _NTH = int(_opt('--threads'))

def _wl_hash(name):
    b = name.encode('latin-1')
    v = len(b) ^ (b[0] << 1)
    if len(b) > 1:
        v ^= b[1] << 2
    if HASHK_K: return ((v * HASHK_K) >> 8) & (_NTH - 1)   # Iteration 729: hashk (forth/cv8-hashk.4's HASHK)
    return v & (_NTH - 1)


# Iteration 190: --headerless NAMES. Words whose code stays and whose header
# goes: no link, no name, on no thread - reached only by the calls and
# operands already compiled to them, as an overlay's internal words are
# (forth/cv8-fuse-loop.4: rtloop=2). Only a name defined once: hiding the
# later of two would hand its name back to the earlier.
import collections as _co
_hl_req = [n for n in (_opt('--headerless') or '').split(',') if n]
_hl_count = _co.Counter(w['n'] for w in order)
HL = {w['s'] for w in order if w['n'] in _hl_req and _hl_count[w['n']] == 1}
HL |= FACTOR_KEYS                     # Iteration 267: the gene factor's bodies - code alone, never named
HL |= NF_HL                           # Iteration 733: numfirst's DIGITS? and NF-FLAG - reached by their calls alone
if _hl_req:
    _kept = [n for n in _hl_req if _hl_count[n] != 1]
    print('headerless: %d words, %d header bytes out%s' % (len(HL),
          sum(len(w['n']) + 1 + (2 if BYTEHDR else CELL) for w in order if w['s'] in HL),
          ('; kept: ' + ', '.join('%s (%s)' % (n, 'none' if not _hl_count[n] else '%d of that name' % _hl_count[n]) for n in _kept)) if _kept else ''))

_prev_in_thread, _last = {}, {}
for w in order:
    if w['s'] in HL: continue
    h = _wl_hash(w['n'])
    _prev_in_thread[w['s']] = _last.get(h)
    _last[h] = w['s']

# Iteration 732: chainorder - each chain starts with its most looked-up names (--chainorder FILE, COUNT NAME lines -
# lab/evolve/chainorder-use.txt; those counted at least --chainorder-min times, most first), the rest newest first as
# before; a name's duplicates keep newest first (one count each). A link names the next word of its chain - forward
# links (to a word laid later) three bytes in their own form (linkbytes), backward ones sized as before.
CO_USE, CO_WALK = None, {}
if CO_ON:
    assert BYTEHDR, 'chainorder: byte headers only'
    CO_MIN = int(_opt('--chainorder-min') or 1); CO_USE = {}
    for _l in open(_opt('--chainorder'), encoding='latin-1'):
        if _l.strip() and not _l.startswith('#'):
            _k, _n = _l.rstrip('\n').split(' ', 1)
            if int(_k) >= CO_MIN: CO_USE[_n] = int(_k)
    _nm = {w['s']: w['n'] for w in order}; _th = _co.defaultdict(list)
    for w in order:
        if w['s'] not in HL: _th[_wl_hash(w['n'])].append(w['s'])
    for _h, _L in _th.items():
        _L = _L[::-1]; _L.sort(key=lambda s: -CO_USE.get(_nm[s], 0))      # stable: newest first among equals
        CO_WALK[_h] = _L
        for _i, _s in enumerate(_L): _prev_in_thread[_s] = _L[_i + 1] if _i + 1 < len(_L) else None

new_off, off = {}, PROLOGUE
LINKLEN = {}
# Iteration 204, the gene threads (results/loop-audit.md): --threads N - the
# dictionary filed into N chains, not the dump's 32: FORTH-WORDLIST's body is
# its count and N heads. Lookups walk one chain (the Forth and native HASH and
# FIND take the count from the word list, WORDLIST copies FORTH-WORDLIST's),
# so N=64 halves the walk for 256 bytes; N=16 saves 128 for longer walks.
_FW0 = [w for w in order if w['n'] == 'FORTH-WORDLIST']
FW_S0 = _FW0[0]['s'] if _FW0 else None
NT_OLD = cells.get(FW_S0 + CELL, 0) if FW_S0 is not None else 0
NT_NEW = int(_opt('--threads')) if '--threads' in ARGV else NT_OLD
assert NT_NEW and not (NT_NEW & (NT_NEW - 1)) and NT_NEW <= 4096, '--threads: a power of two up to 4096'

# Iteration 337: a body's start is a call's target, and a scaled call (--cpt S) reaches only
# multiples of 2^S - so bodies align to that, if it is more than a cell: at 4-byte cells with
# S = 3, half the word starts were unreachable ("call target ... not 8-aligned"). The scale gene's
# S is 0-3: at 8-byte cells this is the cell, as before.
CALIGN = max(CELL, 1 << CPT) if CPT else CELL
_jitimg_pick()                                   # Iteration 341: which words get the JIT header
if JITIMG and __import__('os').environ.get('JITIMG_REPORT'): print('jitimg %d: %d words given the JIT header: %s' % (JITIMG, len(JH), ' '.join(sorted(w['n'] for w in order if w['s'] in JH)[:40])), file=__import__('sys').stderr)
for w in order:
    if w['s'] in HL:                                 # Iteration 190: the code alone
        LINKLEN[w['s']] = 0
        new_off[w['s']] = {'link': off, 'nfa': off}
        if not BYTEHDR or body_needs_align(w): off = align_up(off, CALIGN)
        new_off[w['s']]['body'] = off;  off += new_body_bytes(w)
        continue
    if BYTEHDR:
        pv = _prev_in_thread[w['s']]
        # Bound from above: the nfa lands at most 3 bytes past `off`, so
        # a link sized for that distance always fits the real one.
        ll = 1 if pv is None else 3 if pv not in new_off else linklen(off + 3 - new_off[pv]['nfa'])   # 732: forward, three
        LINKLEN[w['s']] = ll
        new_off[w['s']] = {'link': off}; off += ll
        new_off[w['s']]['nfa'] = off;   off += len(w['n']) + 1
        if body_needs_align(w): off = align_up(off, CALIGN)
        new_off[w['s']]['body'] = off;  off += new_body_bytes(w)
    else:
        new_off[w['s']] = {'link': off}
        off += CELL
        new_off[w['s']]['nfa']  = off; off += align_up(len(w['n']) + 1, CELL)
        new_off[w['s']]['body'] = off; off += new_body_bytes(w)
NEW_HERE = off
if BSS:                                              # Iteration 44: the buffers' place past the image
    _o = align_up(NEW_HERE, CELL)
    for _s, (_opfa, _n) in BSS.items(): BSS_OFF[_s] = _o; _o += align_up(_n, CELL)
    BSS_END = _o
# SYMMAP=file: write each word's body range in the NEW image, one line
# per word - start, end, name. tools/attribute.py joins it with an
# engine profile (-DPROFILE=1, VMPROF=file) to charge every dispatched
# VM instruction to the Forth word it executed in.
import os as _os
if _os.environ.get('SYMMAP'):
    with open(_os.environ['SYMMAP'], 'w') as _f:
        for _w in order:
            _b = new_off[_w['s']]['body']
            _f.write('%d %d %s\n' % (_b, _b + new_body_bytes(_w), _w['n']))
OLD_HERE = [w for w in order if w['s'] not in FACTOR_KEYS][-1]['e'] - START   # Iteration 267: not a factored body

# ---- recompute the link chains, and re-walk them to prove it --------
# The word list is HASHED: as many chains as there are threads, each
# linked newest to oldest. The thread count is read out of the image
# being translated rather than assumed, so this file has no opinion
# about it and cannot disagree with kernel.4.
FW = [w for w in order if w['n'] == 'FORTH-WORDLIST']
if not FW:
    sys.exit("no FORTH-WORDLIST in the dump")
FW = FW[0]
FW_PF = FW['s'] + CELL                       # parameter field: [n][heads]
NTHREADS = cells.get(FW_PF, 0)
if NT_NEW != NTHREADS: NTHREADS = NT_NEW; cells[FW_PF] = NT_NEW   # Iteration 204: --threads
if not (1 <= NTHREADS <= 4096):
    sys.exit("FORTH-WORDLIST declares %r threads" % NTHREADS)


def wl_hash(name):
    """kernel.4's HASH, and cross.4's THASH. All three must agree."""
    b = name.encode('latin-1')
    v = len(b) ^ (b[0] << 1)
    if len(b) > 1:
        v ^= b[1] << 2
    if HASHK_K: return ((v * HASHK_K) >> 8) & (NTHREADS - 1)   # Iteration 729: hashk - all must agree
    return v & (NTHREADS - 1)


# Definition order within each thread; `order` is already oldest first.
threads = [[] for _ in range(NTHREADS)]
for w in order:
    if w['s'] not in HL: threads[wl_hash(w['n'])].append(w)

linkval = {}
if CO_USE is not None:                               # Iteration 732: chainorder - the next name of the chain, back or forward
    _bys = {w['s']: w for w in order}
    for w in order:
        if w['s'] in HL: continue
        assert _wl_hash(w['n']) == wl_hash(w['n']), 'chainorder: the two hashes disagree at %s' % w['n']
        pv = _prev_in_thread[w['s']]; d = 0 if pv is None else new_off[w['s']]['nfa'] - new_off[pv]['nfa']
        linkval[w['s']] = d
        assert d >= 0 or LINKLEN[w['s']] == 3, 'chainorder: a forward link not three bytes at %s' % w['n']
        assert d < ((1 << (8 * LINKLEN[w['s']] - 2)) if TAG2_ON else
                    (1 << LINKLEN[w['s']] * 7 + (1 if LINKLEN[w['s']] > 1 else 0))), 'link does not fit at %s' % w['n']
    threads = [[_bys[s] for s in CO_WALK.get(_h, [])[::-1]] for _h in range(NTHREADS)]   # each chain's head last, as below
for t in (threads if CO_USE is None else []):
    for i, w in enumerate(t):
        if i == 0:
            linkval[w['s']] = 0                          # end of chain
        elif BYTEHDR:
            # a DISTANCE backward from this nfa, always positive
            linkval[w['s']] = (new_off[w['s']]['nfa']
                               - new_off[t[i - 1]['s']]['nfa'])
            assert linkval[w['s']] < ((1 << (8 * LINKLEN[w['s']] - 2)) if TAG2_ON else
                                      (1 << LINKLEN[w['s']] * 7 + (1 if LINKLEN[w['s']] > 1 else 0))), \
                "link does not fit at %s" % w['n']
        else:
            linkval[w['s']] = (new_off[t[i - 1]['s']]['nfa']
                               - new_off[w['s']]['link'])

# The heads, as offsets from START, which is how the image stores them
# and what COLD relocates. An empty thread stays 0.
HEADS = [new_off[t[-1]['s']]['nfa'] if t else 0 for t in threads]

# Walk every chain back and check the union is exactly the dictionary.
by_nfa = {new_off[w['s']]['nfa']: w for w in order if w['s'] not in HL}
seen_names, broken = [], False
for t, head in zip(threads, HEADS):
    if not head:
        continue
    cur, n = by_nfa[head], 0
    while True:
        seen_names.append(cur['n'])
        lv = linkval[cur['s']]
        if lv == 0:
            break
        nxt = by_nfa.get(new_off[cur['s']]['nfa'] - lv if BYTEHDR
                         else new_off[cur['s']]['link'] + lv)
        if nxt is None:
            broken = True
            break
        cur = nxt
        n += 1
        if n > len(order) + 2:
            broken = True
            break
chain_ok = (not broken
            and sorted(seen_names) == sorted(w['n'] for w in order if w['s'] not in HL))   # Iteration 190: headerless words on no chain

# The heads live in FORTH-WORDLIST's own parameter field, which is DATA
# and would otherwise be copied out of the dump verbatim - with the
# addresses of the image we were translating FROM. Overwrite them.
for i, h in enumerate(HEADS):
    if i < NT_OLD: cells[FW_PF + (i + 1) * CELL] = h      # Iteration 204: beyond the dump's heads, the next word's cells - emitted below

# ---- xts are ADDRESSES, and get relocated --------------------------
# Iteration 176. `: EXECUTE ( xt --- ) >R ;` is pure Forth, not a
# primitive: it makes the xt the return address, and EXIT jumps to it.
# So an xt has to be an executable address in either engine. A CALL
# TOKEN is a word number; an XT is an address. Iteration 165 conflated
# them, and 175 refused (POSTPONE) on the strength of that.
#
# Nothing here converts an xt to a word number. Everything here moves
# an offset to where its target landed.
body_at = {w['s'] - START: w for w in order}
for _a, _b in DROPPED.items():                     # a (POSTPONE) of a dropped X8 lands on its X
    body_at[_a - START] = next(w for w in order if w['s'] == _b)

def remap_body_off(off):
    w = body_at.get(off)
    return new_off[w['s']]['body'] if w else None

# (POSTPONE)'s inline operand: a relative address from the operand cell
# to another word's body. sod16.py passes it through because a per-word
# translator cannot see where other words land.
xt_ok, xt_bad, xt_new = 0, [], {}
for w in order:
    if kind[w['s']] != 'code': continue
    ops = info[w['s']]
    _, cs, ts, _, _ = layout(ops)
    for j, (k, pl) in enumerate(ops):
        if k != 'XT': continue
        tgt = (SRC_OF.get(w['s'], w['s']) + cs[j]) + pl - START
        n2 = remap_body_off(tgt)
        if n2 is None: xt_bad.append((w['n'], tgt))
        else:
            xt_ok += 1
            # RELOCATE it, do not merely count it: the operand is a byte
            # offset from its own cell to the target's body, and both
            # move. Until Iteration 196 the old value was passed through
            # and only checked, which no translated image ever noticed -
            # nothing in one COMPILES, so (POSTPONE) never ran. It runs
            # as soon as the image has its own compiler (cv8.4).
            xt_new[(w['s'], j)] = n2 - (new_off[w['s']]['body'] + ts[j])

# ---- DEFER xts -----------------------------------------------------
# A DEFER cell holds its xt as a START-relative offset (shell.4's
# !XT/@XT), which is what makes it survive a save. Under SOD16 an xt is
# a word number instead - Iteration 165 - so these convert, and the
# conversion is checked: every one must land on a word start.
#
# The BUFFER: words are NOT this. Their second cell is a live malloc'd
# pointer in this dump, and RESET-BUFFERS zeroes it before SAVE-SYSTEM,
# so in a saved image it carries nothing. That is the difference
# Iteration 167 was pointing at when it said the handful of
# image-range values come from a live-process dump.
DEFER_TAIL = None
for t in TAILS:
    h = [w for w in order if w['s'] < t < w['e']][0]
    if h['n'] == 'DEFER': DEFER_TAIL = t

# A DEFER cell holds a START-relative offset to a word body (shell.4's
# !XT/@XT). It stays an offset; it just points somewhere else now.
defers, defer_bad = {}, []
for w in order:
    if info.get(w['s']) != DEFER_TAIL or DEFER_TAIL is None: continue
    xt = cells.get(w['s'] + CELL)
    new = remap_body_off(xt) if xt is not None else None
    if new is not None: defers[w['s']] = new
    else: defer_bad.append((w['n'], xt))

# ---- BUFFER: parameter fields --------------------------------------
# pool.4: [+0 ptr][+1 size][+2 link]. The ptr is a live malloc'd address
# in this dump and RESET-BUFFERS zeroes it before a save, so it is
# written as 0 - the "not yet allocated" state ALLOC-BUFFERS expects.
# The link is a START-relative offset to the PREVIOUS buffer's body,
# and bodies move, so it is remapped. That is a relocation category the
# layout list in SOD16.md did not have.
BUF_TAIL = None
for t in TAILS:
    h = [w for w in order if w['s'] < t < w['e']][0]
    if h['n'] == 'BUFFER:': BUF_TAIL = t

# BUF-BODY is HERE at the moment CREATE has laid down the header and
# the leading call cell, so a buffer link points at the PARAMETER
# FIELD - one cell past the body start - not at the body start. In the
# new layout the parameter field is also one cell in, because the
# padding plus the call token come to exactly one cell.
pfa_at = {w['s'] - START + CELL: w for w in order}
buf_bad = []
def remap_pfa_off(off):
    """old START-relative parameter-field offset -> new one, or None."""
    w = pfa_at.get(off)
    if w and w['s'] in BSS_OFF: return BSS_OFF[w['s']]              # Iteration 44: past the image
    return new_off[w['s']]['body'] + cfd(w['s']) if w else None

bufs = 0
for w in order:
    if BUF_TAIL is None or info.get(w['s']) != BUF_TAIL: continue
    bufs += 1
    lnk = cells.get(w['s'] + 3 * CELL)
    if lnk: 
        if remap_pfa_off(lnk) is None: buf_bad.append((w['n'], lnk))

# ---- the BUILTIN table ---------------------------------------------
# shell.4 compiles its builtin table at HERE between definitions, so
# the entries have no headers and land inside the previous word's tail
# (see code_end). Each is [link][xt][len][name], and BOTH the link and
# the xt are START-relative offsets into an image whose bodies have all
# moved. BUILTIN-LIST holds the head, also as an offset.
#
# The entries move as a block with the tail that contains them, so a
# new offset is the tail's new position plus the same distance in.
tail_start = {}          # old address of a code word's tail
for w in order:
    if tail_bytes(w):
        tail_start[w['s']] = code_end(w)

def remap_tail_addr(addr):
    """old absolute address inside some tail -> new image offset."""
    for s0, ts_ in tail_start.items():
        w = starts[s0]
        if ts_ <= addr < w['e']:
            head = align_up(len(tok[s0]) * UB, CELL)
            return new_off[s0]['body'] + head + (addr - ts_)
    return None

BL = [w for w in order if w['n'] == 'BUILTIN-LIST']
builtins, bi_bad = 0, []
if BL:
    head = cells.get(BL[0]['s'] + CELL)          # parameter field
    o = head
    seen = set()
    while o and o not in seen:
        seen.add(o)
        a = START + o
        if remap_tail_addr(a) is None: bi_bad.append(('entry', o)); break
        xt = cells.get(a + CELL)
        if remap_body_off(xt) is None: bi_bad.append(('xt', o, xt))
        builtins += 1
        o = cells.get(a)                          # link to previous
    if remap_tail_addr(START + head) is None: bi_bad.append(('head', head))

# ---- the four remaining offset cells --------------------------------
# save-system.4 enumerates these, so they do not have to be guessed.
# SS-UNRELOCATE: "COLD is the authority on which cells these are, and
# there are exactly two: DP and FORTH-WORDLIST." SET-BOOT adds BOOT,
# and pool.4 adds BUF-LIST. Everything else that holds an offset is
# either scrubbed by SS-SCRUB or is one of the categories above.
#
# DP and FORTH-WORDLIST are ABSOLUTE in a live dump, because COLD added
# START to them at boot, and are written back as offsets. BOOT and
# BUF-LIST are offsets at rest.
def pfa_of(name):
    w = [x for x in order if x['n'] == name]
    return w[0]['s'] + CELL if w else None

fixed, fixed_bad = {}, []
_dp = pfa_of('DP')
if _dp: fixed['DP'] = BSS_END if BSS_END is not None else NEW_HERE   # past the buffers (Iteration 44)
_fw = pfa_of('FORTH-WORDLIST')
# The first cell of the word list is the THREAD COUNT, not a chain head.
# It used to be the head, and this line still forced it to the newest
# word's nfa - so a translated image began its boot relocation loop with
# `<address> 1 DO`, which counts up to 2^64. The image hung before it
# printed its banner. The heads themselves are patched into `cells`
# where the threads are computed.
if _fw: fixed['FORTH-WORDLIST'] = NTHREADS
_bt = pfa_of('BOOT')
if _bt:
    v = cells.get(_bt)
    # The dump session never runs SET-BOOT, so BOOT is 0 and the image
    # comes up at the Forth interpreter. Point it at MAIN so the image
    # is turnkey, which is what relfsh's image is: otherwise the only
    # way in is to type MAIN, and that eats the stdin a shell script
    # needs.
    _main = [x for x in order if x['n'] == 'MAIN']
    if not v and _main: fixed['BOOT'] = new_off[_main[0]['s']]['body']
    elif not v: fixed['BOOT'] = 0
    elif remap_body_off(v) is not None: fixed['BOOT'] = remap_body_off(v)
    else: fixed_bad.append(('BOOT', v))
# ---- live-session scratch -------------------------------------------
# The dump is of a LIVE session, and nothing scrubs it: these hold the
# build session's absolute addresses, so two builds of the same sources
# differed in exactly these cells. save-system.4's SS-SCRUB blanks the
# kernel's ones in a saved image - COLD, WARM, QUIT or the shell's MAIN
# set each again before it is read - and the last five are the dump
# tool's own variables (tools/dict-dump-addr.4). LAST matters beyond
# reproducibility: it is not reset at boot, so until the first
# definition it pointed into the build session's address space, and an
# IMMEDIATE typed straight after boot wrote to an arbitrary address.
# Zeroed, as in a saved image, it is at least the same every time.
# pool.4's, locals.4's and the saver's own scratch are SS-SCRUB's too;
# BUF-BODY and BUF-PTR held heap addresses in the full self image.
SCRUB = {'START', 'S0', 'R0', 'HLD', 'SRC', '#SRC', '>IN', 'SID', '#TIB',
         'SPAN', 'LAST', 'CURRENT', 'CSP', "'LEAVE", 'INCLUDE-POINTER',
         'CONTEXT', 'BUF-BODY', 'BUF-SIZE', 'BUF-PTR', 'LSAVE-SP',
         'SS-FID', 'SS-LEN', 'SS-BUF',
         'NFA', 'BP', 'BE', 'NFATAB', 'TA'}
_bl = pfa_of('BUF-LIST')
if _bl:
    v = cells.get(_bl)
    if not v: fixed['BUF-LIST'] = 0
    elif remap_pfa_off(v) is not None: fixed['BUF-LIST'] = remap_pfa_off(v)
    else: fixed_bad.append(('BUF-LIST', v))
if BL:
    h = cells.get(BL[0]['s'] + CELL)
    if h: fixed['BUILTIN-LIST'] = remap_tail_addr(START + h)

def tk(v): return (v & 0xFFFF).to_bytes(2, 'little')

# ---- CPT16: call tokens are scaled image offsets, not word numbers ---
SKIPPAD = '--skip-pad' in ARGV
def new_target_off(target):
    """old absolute call-target address -> new image offset."""
    if target in new_off:
        # A data body is [NOOP pad][call token][parameter field]. The pad
        # exists only to align the parameter field; a call may land on
        # the token itself and skip executing the NOOPs.
        # Iteration 337: ... where a scaled call can reach it - else the body itself, its pad run:
        # at CPT >= 2 body + CELL - 2 is never reachable (seed 54's one converter death, "call
        # target 1390 not 8-aligned": 1390 = 6 mod 8)
        if (SKIPPAD and not DATAPRIMS and kind[target] == 'data'
                and info[target] is not None
                and (CPT is None or (new_off[target]['body'] + CELL - 2) % (1 << CPT) == 0)):
            return new_off[target]['body'] + CELL - 2
        return new_off[target]['body']
    h = [x for x in order if x['s'] < target < x['e']][0]
    c2t_, _, _, _, _ = layout(info[h['s']])
    return new_off[h['s']]['body'] + c2t_[target - h['s']]
def calltok_addr(target):
    if CPT is None:
        return 256 + (num[target] if target in num else tailnum[target])
    off = new_target_off(target)
    assert off % (1 << CPT) == 0, "call target %d not %d-aligned" % (off, 1 << CPT)
    v = 256 + (off >> CPT)
    assert v <= 0xFFFF, "call target offset %d beyond CPT16 reach" % off
    return v
if CPT is not None:
    G['G_CALLTOK'][0] = lambda target, n: calltok_addr(target)
def v8val(target):          # CV8 calls name a byte offset - --cpt 0, unscaled (Iteration 594)
    return new_target_off(target)
if V8: G['V8_CALLTOK'][0] = v8val
def v8pfa(target):
    off = BSS_OFF[target] if target in BSS_OFF else new_off[target]['body'] + cfd(target)   # [DOVAR][pad]: one cell, two at tag 2 and 4-byte cells
    assert off < (1 << 23)
    return off
def v8loc(old):
    n2 = remap_pfa_off(old)
    if n2 is None: n2 = remap_body_off(old)
    assert n2 is not None, old
    assert n2 < (1 << 23), "locals slot %d beyond 23-bit reach" % n2
    return n2
G['V8_PFA'][0] = v8pfa
G['V8_LOC'][0] = v8loc
def _v8_dodoes(n):
    # Iteration 416: a DOES> word's code field - [DODOES][call][pad] to a cell. A far call (3 bytes) counts CELLS, as the
    # engine's DODOES reads it - a DOES> tail is aligned - so 22 bits reach 32 MB, 16 at 4-byte cells. Every CV8 design's
    # form since doesfar retired at 1 (Iteration 593): --does-far gone.
    v = v8val(n)
    if v >= (1 << 14):
        assert v % CELL == 0, 'a DOES> tail not cell-aligned'
        vc = v // CELL; assert vc < (1 << 22), 'a DOES> tail out of reach'
        b = bytes([0xC0 | (vc >> 16), (vc >> 8) & 0xFF, vc & 0xFF])
    else: b = callbytes(n)
    assert 1 + len(b) <= CELL, 'a DOES> call longer than its code field'
    return bytes([70]) + b + b'\x00' * (CELL - 1 - len(b))
def callbytes(target):
    if V8 and TAG2_ON:
        v = v8val(target); return G['t2call'](v, G['t2calllen'](v))
    if V8:
        v = v8val(target)
        if v < (1 << 14): return bytes([0x80 | (v >> 8), v & 0xFF])
        return bytes([0xC0 | (v >> 16), (v >> 8) & 0xFF, v & 0xFF])   # 592: always the variable form (--no-varcall retired)
    return tk(calltok_addr(target))

# ---- emit the token image -------------------------------------------
def emit(path):
    """Write the token image. Layout and values all come from above."""
    # Name flag bytes and prologue cells come from the dump's H and P
    # lines; DUMP itself masks the flags off and never walks the
    # prologue, so both were added in Iteration 174.
    flag, pro = {}, {}
    for l in open(DUMP, errors='replace'):
        m = re.match(r'^H (\d+) (\d+)', l)
        if m: flag[int(m.group(1))] = int(m.group(2)) & 0xFF
        m = re.match(r'^P (\d+) (-?\d+)', l)
        if m: pro[int(m.group(1))] = int(m.group(2))

    M = (1 << (8 * CELL)) - 1
    def cel(v): return (v & M).to_bytes(CELL, 'little')
    def tk(v):  return (v & 0xFFFF).to_bytes(2, 'little')

    img = bytearray()
    # CALLMAP=file (Iteration 13): every call site and every operation's
    # first byte in the code bodies, for lab/evolve/callsites.py:
    #   H header-bytes image-bytes scale
    #   C offset length target-offset old-target forced caller target
    #   O offset kind first-byte name
    #   T offset                        a branch target (Iteration 88)
    #   W body-start body-end code|data name      every word (Iteration 88)
    #   M 1 code name / M 2 selector name / M E code   the tag's codes (88)
    # Offsets from the image's start - the engine's base, as SYMMAP's.
    # forced: a call before an inline operand, always the long form. name:
    # the operation's design-independent name (sod16 t2_names, the tag's).
    _cm = [] if (V8 and _os.environ.get('CALLMAP')) else None
    _NM = G['t2_names']() if _cm is not None else {}
    def _tname(a):
        if a in starts: return starts[a]['n']
        h = [x for x in order if x['s'] < a < x['e']]
        return '%s+%d' % (h[0]['n'], a - h[0]['s']) if h else '?%d' % a
    # Prologue. The first two cells are calls - ip = base starts here -
    # and become call tokens. The remaining cells are kept at their own
    # cell positions, so the region keeps its size and the first link
    # cell stays where the layout expects it.
    for i in (0, 1):
        v = pro[START + i * CELL]
        if _cm is not None:
            _t = START + i * CELL + CELL + v
            _cm.append('C %d %d %d %d 1 (prologue) %s' % (len(img), len(callbytes(_t)), new_target_off(_t), _t, _tname(_t)))
        img += callbytes(START + i * CELL + CELL + v)
    if NF_MODE: assert PROLOGUE == 5 * CELL and len(img) < PROLOGUE - 3 * CELL, 'numfirst: no padding byte in the prologue for its flag'   # 733: NF-FLAG, START + 2 cells - 1, zero
    while len(img) < PROLOGUE - 3 * CELL: img += b'\x00'
    for i in (2, 3, 4): img += cel(pro[START + i * CELL])
    assert len(img) == PROLOGUE, "prologue emitted %d, expected %d" % (len(img), PROLOGUE)

    # Builtin entries: old address -> new image offset, for the links.
    bi_new = {START + o: remap_tail_addr(START + o) for o in seen} if BL else {}

    for w in order:
        s0 = w['s']
        assert len(img) == new_off[s0]['link'], "link drift at %s" % w['n']
        if s0 not in HL:                             # Iteration 190: a headerless word, its code alone
            if BYTEHDR: img += linkbytes(linkval[s0], LINKLEN[s0])
            else:       img += cel(linkval[s0])
            nm = w['n'].encode('latin-1')
            img += bytes([flag.get(w['nfa'], len(nm)) & 0x7F]) + nm      # Iteration 244: bit 7 free, no marker
        # pad to the body: a cell boundary in the classic layout, or only
        # as far as body_needs_align() asked for in the byte layout
        while len(img) < new_off[s0]['body']: img += b'\x00'
        assert len(img) == new_off[s0]['body'], "body drift at %s" % w['n']

        if kind[s0] == 'code':
            # Re-encode with the relocated locals-slot literals. Safe to
            # do after the layout was computed because a LITOFF is
            # always the 32-bit form, so its size does not depend on its
            # value; the assertion below is what proves that held.
            ops2 = list(info[s0])
            for (ws, j), nv in lit_new.items():
                if ws == s0: ops2[j] = ('LITOFF', nv)
            for (ws, j), nv in xt_new.items():
                if ws == s0: ops2[j] = ('XT', nv)
            G['CUR_WORD'][0] = s0          # Iteration 199
            jh = (1 if JITDEAD else 5) if s0 in JH else 0    # Iteration 341: the JIT header first, as a run-time word's
            if jh and JITDEAD:                             # 710: the code alone (jitdead)
                img += bytes([T2MAP['one'][G['T2_JIT']]])
            elif jh:
                _tb = bytes(to_tokens(ops2)) if V8 else b''.join(tk(t_) for t_ in to_tokens(ops2))
                img += bytes([T2MAP['one'][G['T2_JIT']]]) + (len(_tb) | 0x80000000).to_bytes(4, 'little')
            if V8: img += bytes(to_tokens(ops2))
            else:
                for t_ in to_tokens(ops2): img += tk(t_)
            if jh and JITDEAD: img += bytes(jh_pad(w))     # NOOPs after the EXIT, never run
            if _cm is not None:
                _c2t, _, _ts, _, _ = layout(ops2)
                for _j, (_k, _pl) in enumerate(ops2):
                    if _k in ('ALN', 'XT', 'OPD', 'STR', 'EQIT', 'EQITS', 'GAP'): continue    # data, not operations; a GAP has no bytes
                    _at = new_off[s0]['body'] + jh + _ts[_j]
                    if _k == 'C':      # tag 2: 01, 10, 11 in the top bits - 2, 3, 4 bytes (Iteration 88)
                        _cm.append('C %d %d %d %d %d %s %s' % (_at, (img[_at] >> 6) + 1 if TAG2_ON else 1 if _pl in G['HOTCALLS'] else 3 if img[_at] >= 0xC0 else 2,
                                   new_target_off(_pl), _pl, 1 if G['before_operand'](ops2, _j) else 0, w['n'], _tname(_pl)))
                    else:              # Iteration 88: and the operation's name, design-independent (sod16 t2_names)
                        _cm.append('O %d %s %d %s' % (_at, _k, img[_at], _NM.get(G['opcode_L'](ops2, _j), _k)))
                for _c in sorted(G['branch_targets'](ops2)[1]):      # Iteration 88: where branches land
                    if _c in _c2t: _cm.append('T %d' % (new_off[s0]['body'] + jh + _c2t[_c]))
            if not BYTEHDR:
                while len(img) % CELL: img += b'\x00'
            # Unheadered tail, with its builtin entries relocated.
            # Derived from tail_bytes, not from code_end directly, so a
            # PRIMITIVE stub - which code_end does not apply to - cannot
            # grow a spurious tail here while the layout says it has none.
            a = w['e'] - tail_bytes(w)
            while a < w['e']:
                v = cells.get(a, 0)
                if a in bi_new:                      # [link][xt][len][name]
                    lk = cells.get(a, 0)
                    img += cel(bi_new.get(START + lk, 0) if lk else 0)
                    img += cel(remap_body_off(cells.get(a + CELL, 0)) or 0)
                    img += cel(cells.get(a + 2 * CELL, 0))
                    a += 3 * CELL
                    continue
                img += cel(v); a += CELL
        else:
            n = info[s0]
            if n is None:                            # opaque, copied whole
                a = s0
                while a < w['e']: img += cel(cells.get(a, 0)); a += CELL
            else:
                if DATAPRIMS and n in DOVAR:
                    # [DOVAR][pad][PFA]: the primitive pushes ALIGNED(ip)
                    img += (bytes([T2MAP['one'][G['V8_DOVAR']]]) + b'\x00' * (cfd(s0) - 1)) if TAG2_ON \
                        else (bytes([69]) + b'\x00' * (CELL - 1)) if V8 else (tk(DOVARP) + b'\x00' * (CELL - 2))
                elif DATAPRIMS:
                    # [DODOES][tail][pad][PFA]: pushes ALIGNED(ip) as the
                    # return address the tail's R> expects, jumps to tail
                    # tag 2: always the 4-byte call - DODOES finds the parameter
                    # field at align(body + 5), as CREATE reserves (FORMAT-TAG2.md)
                    img += (bytes([T2MAP['one'][G['V8_DODOES']]]) + G['t2call'](v8val(n), 4) + b'\x00' * (cfd(s0) - 5)) if TAG2_ON \
                        else _v8_dodoes(n) if V8 else (tk(DODOES) + tk(calltok_addr(n)) + b'\x00' * (CELL - 4))
                else:
                    img += b'\x00' * (CELL - 2)     # pad BEFORE the token
                    img += tk(calltok_addr(n))
                vals = [cells.get(s0 + k * CELL, 0)
                        for k in range(1, (w['e'] - s0) // CELL)]
                if s0 in defers: vals[0] = defers[s0]
                elif n == BUF_TAIL:
                    vals[0] = 0                      # ptr, as RESET-BUFFERS
                    if len(vals) > 2 and vals[2]:
                        vals[2] = remap_pfa_off(vals[2])
                elif w['n'] in fixed: vals[0] = fixed[w['n']]
                elif w['n'] in SCRUB: vals = [0] * len(vals)
                if s0 == FW_S0 and NT_NEW != NT_OLD: vals = [NT_NEW] + list(HEADS)   # Iteration 204: the count, its heads
                for v in vals: img += cel(v)
        if _cm is not None:    # Iteration 88: every word's body - start, end, code or data, name
            _cm.append('W %d %d %s %s' % (new_off[s0]['body'], new_off[s0]['body'] + new_body_bytes(w), kind[s0], w['n']))
        assert len(img) == new_off[s0]['body'] + new_body_bytes(w), \
            "body size drift at %s" % w['n']

    assert len(img) == NEW_HERE, "image %d, layout said %d" % (len(img), NEW_HERE)
    # The compiler's own tables (forth/cv8-fuse.4), when this dump has
    # them: its fold list and, with --rtfuse, the superinstruction pairs,
    # so that code compiled at RUN time uses the opcodes this image's
    # engine gives them. FOLD-TABLE always gets this design's folds.
    # cv8.4's own FOLD-OPS gets this design's folds too, in fold-opcode
    # order, padded with 255 (no opcode): its compiler scans all 23, and
    # the default list writes back exactly the bytes it already had.
    # --set-compiler-vars: the compiler's call shift and DOES> form, which
    # cv8.4 and cv8b.4 set as a PAIR - shift 3, near DOES> calls, 2 bytes
    # reserved; or shift 0, far calls, 3 bytes - shift 0 in every CV8 image (594), the
    # DOES> form always far since doesfar retired at 1 (Iteration 593). Without
    # this, code compiled at run time encodes calls the engine misreads.
    CVARS = {}
    if '--set-compiler-vars' in ARGV:
        CVARS = {'CV8-SHIFT-V': 0, 'CV8-DOES-FAR?': -1, 'CV8-DOES-RESERVE': 3}   # shift 0: --cpt 0 (594)
        if TAG2_ON: CVARS = {'CV8-SHIFT-V': 0, 'CV8-DOES-FAR?': -1, 'CV8-DOES-RESERVE': 4}   # the 4-byte call
    # Iteration 159: whether calls may take cv8's 3-byte far form - VARCALL -
    # written for EVERY cv8 design, compiler vars or not: hand-made s4 has no
    # VARCALL, kept the overlay's default and wrote far calls its engine misread.
    if V8: CVARS['DICT-MAX'] = 256 << 20   # Iteration 184: vm-lab.c's MEMMAX - the stacks apart, the dictionary its own
    if V8 and TAG2_ON: CVARS['LOOP-ALIGN'] = -1 if G.get('JIT_ON') else 0   # Iteration 181: no loop pad without the JIT
    if V8 and not TAG2_ON: CVARS['CV8-VARCALL-V'] = -1   # 592: varcall retired at 1
    for w in order:
        if not V8 or w['n'] not in ('FOLD-OPS', 'FOLD-TABLE', 'SUPER-TABLE', 'IMM-OPS', 'LOOPTAB', 'VAR-OPS', 'INL-OPS') + tuple(CVARS): continue
        at, op = new_off[w['s']]['body'] + cfd(w['s']), G['cv8_op']   # [DOVAR][pad], then the data
        if w['n'] in CVARS:
            data = (CVARS[w['n']] & ((1 << (8 * CELL)) - 1)).to_bytes(CELL, 'little')
        elif w['n'] == 'FOLD-OPS':
            ops = [op(x)[0] for x in G['V8_FOLDLIST'] if x]
            assert len(ops) <= 23, "more folds than FOLD-OPS holds"
            data = bytes(ops + [255] * (23 - len(ops)))
        elif w['n'] == 'LOOPTAB':
            # Iteration 43: the compact run-time loop compiler
            # (forth/cv8-fuse-loopall.4) - the eight loop opcodes, I's image
            # offset in 16 bits, J's and UNLOOP's distance past it in a byte
            # each. Only for a design with all eight: there is no fallback.
            _lw = ['(DO)', '(LOOP)', '(+LOOP)', '(?DO)', '(LEAVE)', 'I', 'J', 'UNLOOP']
            assert all(n in G['X_OPS10'] for n in _lw), 'LOOPTAB: rtloopall needs all eight loop opcodes'
            _byn = {x['n']: x for x in order}
            _o = [new_off[_byn[n]['s']]['body'] for n in ('I', 'J', 'UNLOOP')]
            assert _o[0] < 65536 and 0 < _o[1] - _o[0] < 256 and 0 < _o[2] - _o[0] < 256, 'LOOPTAB: I J UNLOOP not neighbours %r' % _o
            data = bytes([G['X_OPS10'][n] for n in _lw] + [_o[0] & 255, _o[0] >> 8, _o[1] - _o[0], _o[2] - _o[0]])
        elif w['n'] == 'VAR-OPS':
            # Iteration 687: vf and vs for code compiled at run time (forth/cv8-fuse-var.4, the gene rtvar) - where this
            # design has them (spec var), on the byte header; @ and ! to compare against; VARSLOT; SCALE 0, the
            # translator's own slots being unscaled offsets (v8pfa). Zeros: the fusion off.
            rt = 'var' in G['SPEC'] and bool(G['VARSLOT'])   # 688: 16-bit slots reach 64 KB - too near; 689: the tag too
            data = bytes([G['X_VF'], G['X_VS'], op('@')[0], op('!')[0]] if rt else [0, 0, 0, 0]) + bytes([1 if G['VARSLOT'] else 0, 0, 0, 0])
            # 695: DOES> @ too - the tail's codes, in this design's final one-byte codes (not remapped below): R>, @ with
            # its EXIT folded in, the pair R> @; which of them it has; the family, for the tail's call form
            _inv = {nm: x for x, nm in G['t2_names']().items()}
            _b = lambda nm: ((T2MAP['one'].get(_inv[nm]) if TAG2_ON else (_inv[nm] if _inv[nm] < 128 else None)) if nm in _inv else None)
            _t = [_b(nm) for nm in ('R>', '@;EXIT', 'R> @')] if rt and not _os.environ.get('SOD16_NO_DOESAT') else [None] * 3   # =1: off, to measure
            data = data[:6] + bytes([1 if TAG2_ON else 0, 0] + [x or 0 for x in _t] + [sum(1 << k for k, x in enumerate(_t) if x is not None)])
        elif w['n'] == 'INL-OPS':
            # Iteration 694: what code compiled at run time may copy for a call (forth/cv8-fuse-inline.4, the gene
            # rtinline) - in this design's one-byte codes, either family (not remapped below): two bits a code, its
            # length with its operand; the JIT's code and header; the codes with the EXIT folded in, and their plain
            # forms. A whitelist: an operation that cannot tell where it sits - no call, branch, loop operation, the
            # return stack's or the locals', no EXECUTE (a callee sees one frame less).
            _pure = {'NOOP', 'DROP', 'DUP', 'SWAP', 'ROT', 'OVER', 'C@', '@', 'C!', '!', 'AND', 'OR', 'XOR', '=', 'U<', '<',
                     '+', 'NEGATE', 'LSHIFT', 'RSHIFT', 'UM*', 'UM/MOD', 'D+', 'SP@', '0=', '-', '<>', '0<', '>', '2DUP',
                     '2DROP', 'CHAR+', '1+', 'CELL+', 'CELLS', '1-', 'INVERT', 'COUNT', 'ALIGNED', 'lit0', 'lit1', 'litm1',
                     '+!', '?DUP', '2@', '2!', 'FILL', 'CMOVE'}
            _opnd = {'LIT8': 2, 'LIT': 3, 'ADDI': 2, 'EQI': 2, 'SWAP+I': 2, 'DUP+I': 2, 'DUP<I': 2}
            _names = G['t2_names']()
            _byte = (lambda x: T2MAP['one'].get(x)) if TAG2_ON else (lambda x: x if x < 128 else None)
            def _ilen(nm):
                if nm in _pure: return 1
                if nm in _opnd: return _opnd[nm]
                if ' ' in nm and all(p in _pure for p in nm.split(' ', 1)): return 1   # a pair of them
                return 0
            _bits = [0] * 256; _code = {}
            for x_, nm in _names.items():
                b_ = _byte(x_)
                if b_ is None: continue
                _code[nm] = b_; _bits[b_] = _ilen(nm)
            _fold = {nm: nm[:-5] for nm in _names.values() if nm.endswith(';EXIT')}; _fold.update({'LIT8X': 'LIT8', 'ADDIX': 'ADDI', 'EQIX': 'EQI'})
            _pairs = [(_code[f_], _code[p_]) for f_, p_ in sorted(_fold.items()) if f_ in _code and p_ in _code and _ilen(p_)][:26]
            _jit = _byte(0xFFFD) if (TAG2_ON and G.get('JIT_ON')) else None
            _fb = [0] * 32
            for f_, p_ in _pairs: _fb[f_ >> 3] |= 1 << (f_ & 7)      # 695: which codes are folds - the pairs searched only for them
            data = (bytes(sum(_bits[4 * i + k] << (2 * k) for k in range(4)) for i in range(64)) + bytes(_fb)
                    + bytes([_jit or 0, (1 if JITDEAD else 5) if _jit is not None else 0, len(_pairs)]) + bytes(x for e in _pairs for x in e))
            assert len(data) <= 152, 'INL-OPS overflows'
            if _os.environ.get('SOD16_NO_INLINE'): data = bytes(len(data))   # =1: nothing copied - the overlay's cost alone, to measure
        elif w['n'] == 'IMM-OPS':
            # Iteration 37: ADDI and SWAP+I for code compiled at run time
            # (forth/cv8-fuse.4, IMM+) - with --rtfuse, where this design has
            # them; zeros otherwise. SOD16_NO_RTIMM=1 writes zeros, to measure.
            rt = '--rtfuse' in ARGV and not _os.environ.get('SOD16_NO_RTIMM') and 'imm' in G['SPEC']
            data = bytes([G['X_IMM']['ADDI'] if rt else 0, G['X_OPS10'].get('SWAP+I', 0) if rt else 0,
                          op('+')[0], op('SWAP')[0],      # the overlay compares against these
                          G['X_OPS10'].get('DUP+I', 0) if rt else 0, G['X_OPS10'].get('DUP<I', 0) if rt else 0,
                          op('DUP')[0], op('<')[0]])      # Iteration 176: the keeping forms
        elif w['n'] == 'FOLD-TABLE':
            ops = [op(x)[0] for x in G['V8_FOLDLIST'] if x]
            data = bytes([len(ops)] + ops); assert len(data) <= 24, "fold table overflows"
        else:
            # Iteration 784: a pair with an escaped primitive cannot sit in the table - its entry held the ESC selector, another
            # primitive's opcode: under escape=2 R> UM/MOD (selector 1) made of every R> EXIT a division. In the image alone.
            pairs = sorted((kv for kv in G['SUPERS'].items() if not any(op(n)[1] for n in kv[0])), key=lambda kv: kv[1]) if '--rtfuse' in ARGV else []
            # A test then ?BRANCH, fused as the compiler compiles IF, UNTIL and
            # WHILE (forth/cv8-fuse.4, ?BRANCH,; Iteration 9) - first in the
            # table: code compiled at run time has no other way to them. A
            # test the compiler does not emit as one opcode is left out.
            tests = []
            if '--rtfuse' in ARGV and not _os.environ.get('SOD16_NO_TESTBR'):
                for t, v in G['TESTBR'].items():
                    if v[2] not in G['X_OPS10']: continue
                    try: tests.append((op(t)[0], op('?BRANCH')[0], G['X_OPS10'][v[2]]))
                    except Exception: pass
            # Iteration 60: I then + as I+ (forth/cv8-fuse-iplus.4 points LAST-OP
            # at I's byte; the fuser finds this entry) - first, never cut.
            if '--rtfuse' in ARGV and 'I+' in G['X_OPS10'] and 'I' in G['X_OPS10']:
                tests = [(G['X_OPS10']['I'], op('+')[0], G['X_OPS10']['I+'])] + tests
            pairs = pairs[:24 - len(tests)]      # the table's room (forth/cv8-fuse.4); the rest fused in the image only
            data = bytes([len(tests) + len(pairs)] + [x for e in tests for x in e]
                         + [x for (a, b), f in pairs for x in (op(a)[0], op(b)[0], f)])
            assert len(data) <= 73, "superinstruction table overflows"
        if TAG2_ON and w['n'] in ('FOLD-OPS', 'FOLD-TABLE', 'SUPER-TABLE', 'IMM-OPS', 'LOOPTAB', 'VAR-OPS'):
            # tag 2: the tables in this design's one-byte codes. An escaped
            # operation cannot sit in a byte: its entry goes (0 means none, as
            # the overlays read it). Folds at run time go entirely - their
            # opcode was the fold base plus a position, which ranking undoes.
            _c = lambda x: T2MAP['one'].get(x, 0) if x else 0
            if w['n'] == 'FOLD-OPS': data = bytes([255] * 23)
            elif w['n'] == 'FOLD-TABLE': data = bytes([0])
            elif w['n'] == 'SUPER-TABLE':
                _t = [tuple(data[1 + 3 * i:4 + 3 * i]) for i in range(data[0])]
                _t = [tuple(T2MAP['one'][x] for x in e) for e in _t if all(x in T2MAP['one'] for x in e)]
                data = bytes([len(_t)] + [x for e in _t for x in e])
            elif w['n'] == 'LOOPTAB':
                assert all(x in T2MAP['one'] for x in data[:8]), 'tag 2: LOOPTAB opcodes not pinned'
                data = bytes([T2MAP['one'][x] for x in data[:8]]) + data[8:]
            elif w['n'] == 'VAR-OPS':     # 689: the four codes in one-byte codes - all, or none (the fusion off)
                _m = [_c(x) for x in data[:4]]; data = bytes(_m if all(_m) else [0, 0, 0, 0]) + data[4:]
            else: data = bytes(_c(x) for x in data)
        img[at:at + len(data)] = data

    _flags = (1 | (2 if G['VARSLOT'] else 0)
              | (4 if G['SPEC'] else 0) | 8 | (16 if BYTEHDR else 0) | (32 if HOT else 0)
              | (64 if TAG2_ON else 0)) if V8 else 0
    hdr = (b'SOD1' if CPT is None else (b'CV8' if V8 else b'CPT') + bytes([48 + CPT]))
    hdr += bytes([CELL, ord('L') if G['SPEC'] else 0, 1 if V8 else 0, _flags])
    # The engine cannot derive the word table from one chain any more,
    # so the header carries every thread head: a count, then that many
    # START-relative offsets. SOD16 needs them to number its calls; the
    # other encodings name a call by address and ignore this entirely.
    # Iteration 58: --thin-header. Only SOD16 reads the heads (the loader
    # returns before its word table for every other encoding); the loader
    # wants a count of at least 1, so a CV8 image can carry one, zero: 16
    # bytes where 32 heads took 264.
    if V8 and '--thin-header' in ARGV:
        hdr += cel(1) + cel(0)
    else:
        hdr += cel(NTHREADS)
        for h in HEADS:
            hdr += cel(h)
    hdr += cel(len(TAILS))
    for t in TAILS:
        h = [x for x in order if x['s'] < t < x['e']][0]
        c2t_, _, _, _, _ = layout(info[h['s']])
        hdr += cel(num[h['s']]) + cel(c2t_[t - h['s']])
    # SPEC images always carry the 5-cell locals header, so the format
    # does not depend on what was loaded. A bare kernel has no save
    # stack: the header is zeroed, and no LOC opcode is ever emitted
    # (there are no calls to a locals runtime to rewrite).
    if G['SPEC'] and not [w for w in order if w['n'] == 'LSAVE-MAX']:
        hdr += cel(0) * 5
    if G['SPEC'] and [w for w in order if w['n'] == 'LSAVE-MAX']:
        # CV8 locals opcodes: where the save stack lives, its limit, and the
        # Forth words to fall back to. Offsets from base, one cell each.
        def body_of(n): return new_off[[w for w in order if w['n'] == n][-1]['s']]['body']
        lmax = [w for w in order if w['n'] == 'LSAVE-MAX'][-1]
        lmax_v = [pl for k, pl in info[lmax['s']] if k in ('LIT', 'LITX')][0]
        hdr += cel(body_of('LSAVE-SP') + CELL) + cel(body_of('LSAVE-STACK') + CELL)
        hdr += cel(lmax_v) + cel(body_of('LSAVE')) + cel(body_of('LRESTORE'))
    if V8:             # Iteration 229: THROW's body, for UM/MOD's zero divisor (-10 THROW); 0 if the image has none
        _thr = [w for w in order if w['n'] == 'THROW']
        hdr += cel(new_off[_thr[-1]['s']]['body'] if _thr else 0)
    if HOT:            # last in the header: one-byte calls' targets, as image offsets
        _o = [new_target_off(a) for a in HOT]
        assert all(0 <= x < 1 << 16 for x in _o), "a one-byte call's target beyond 64 KB"
        hdr += bytes([len(_o)]) + b''.join(x.to_bytes(2, 'little') for x in _o)
    open(path, 'wb').write(hdr + bytes(img))
    if _cm is not None:
        with open(_os.environ['CALLMAP'], 'w') as _f:
            _f.write('H %d %d %d\n' % (len(hdr), len(img), CPT or 0))
            if TAG2_ON:          # Iteration 88: the tag's codes - one byte, or the escape and a selector
                _f.write('M E %d\n' % T2MAP['escc'])
                _f.write(''.join('M 1 %d %s\n' % (c, _NM[x]) for x, c in sorted(T2MAP['one'].items(), key=lambda kv: kv[1])))
                _f.write(''.join('M 2 %d %s\n' % (c, _NM[x]) for x, c in sorted(T2MAP['esc'].items(), key=lambda kv: kv[1])))
            _f.write(''.join(x + '\n' for x in _cm))
    return len(hdr), len(img)

# ---- literals that hold offsets -------------------------------------
# locals.4's L-EMIT: "Two cells: the offset as a literal, then a
# relative call to the runtime word, which does the + START itself."
#
# So a locals-using word's body carries LIT <offset from START to a
# slot word's body>. That is position-INDEPENDENT, which is why it
# survives a save, and it is not layout-INDEPENDENT, which is why SOD16
# has to move it: the bodies are all somewhere else now.
#
# The four runtime words are found through the variables that hold
# their xts, not by name, so renaming them cannot silently break this.
# The signature is positional, like every other operand in this file:
# a LIT is an offset only when a call to one of those four follows it.
LOCALS_RT = set()
for _n in ('L-LSAVE-XT', 'L-L!-XT', 'L-LZERO-XT', 'L-LRESTORE-XT'):
    _p = pfa_of(_n)
    if _p:
        _v = cells.get(_p)
        if _v: LOCALS_RT.add(START + _v)

lit_ok, lit_bad, lit_new = 0, [], {}
for w in order:
    if kind[w['s']] != 'code': continue
    ops = info[w['s']]
    for j in range(len(ops) - 1):
        if ops[j][0] not in ('LIT', 'LITOFF'): continue
        if ops[j + 1][0] != 'C': continue
        if ops[j + 1][1] not in LOCALS_RT: continue
        v = ops[j][1]
        n2 = remap_pfa_off(v)
        if n2 is None: n2 = remap_body_off(v)
        if n2 is None: lit_bad.append((w['n'], v))
        else: lit_ok += 1; lit_new[(w['s'], j)] = n2
for _s, _o in BSS_OFF.items(): lit_new[(_s, 0)] = _o        # Iteration 44: each buffer word's LITOFF

# ---- report ---------------------------------------------------------
c = collections.Counter(kind.values())
codeb = sum(w['e'] - w['s'] for w in order if kind[w['s']] == 'code' and w['s'] not in FACTOR_KEYS)
datab = sum(w['e'] - w['s'] for w in order if kind[w['s']] == 'data')
newcode = sum(new_body_bytes(w) for w in order if kind[w['s']] == 'code')
tails_kept = [(w['n'], tail_bytes(w)) for w in order if tail_bytes(w)]
newdata = sum(new_body_bytes(w) for w in order if kind[w['s']] == 'data')
heads = sum(CELL + align_up(len(w['n']) + 1, CELL) for w in order)
heads_new = (sum(LINKLEN[w['s']] + len(w['n']) + 1 for w in order if w['s'] not in HL)
             if BYTEHDR else heads)

EMIT = None
for i, a in enumerate(ARGV):
    if a == '--emit-image': EMIT = ARGV[i + 1]

print("dump %s   cell %d" % (DUMP, CELL))
print("structure: %d words, prologue %d B, %d header-adjacency gaps"
      % (len(order), PROLOGUE, gaps))
print("DOES> tails: %d distinct, %d words behind them"
      % (len(TAILS), sum(tails.values())))
for t in TAILS:
    h = [w for w in order if w['s'] < t < w['e']][0]
    print("   word number %d = %s +%d   (%d words)"
          % (tailnum[t], h['n'], t - h['s'], tails[t]))
print()
print("%-22s %12s %12s %8s" % ("", "cell image", "token image", "ratio"))
print("%-22s %12d %12d %8.3f" % ("code bodies", codeb, newcode, newcode/codeb))
print("%-22s %12d %12d %8.3f" % ("data bodies", datab, newdata, newdata/datab))
print("%-22s %12d %12d %8.3f" % ("headers + names", heads, heads_new,
                                     heads_new / heads))
print("%-22s %12d %12d %8.3f"
      % ("whole image", OLD_HERE, NEW_HERE, NEW_HERE/OLD_HERE))
print()
untranslated = [w for w in order
                if kind[w['s']] == 'data' and info[w['s']] is None
                and cells.get(w['s']) is not None]
print("code words %d, data words %d" % (c['code'], c['data']))
print("UNTRANSLATED code bodies: %d  (copied verbatim would be wrong)"
      % len(untranslated))
print("unheadered tails carried after code: %s" % (tails_kept or "none"))
if tails_kept:
    print("BUILTIN table: %d entries relocated, %d unresolved %s"
          % (builtins, len(bi_bad), bi_bad[:3] if bi_bad else ""))
for w in untranslated:
    print("   %s" % w['n'])
print("link chain re-walks to the same %d words in the same order: %s%s"
      % (len(order) - len(HL), "yes" if chain_ok else "NO", ' (%d headerless, on no chain)' % len(HL) if HL else ''))
print("(POSTPONE) operands relocated: %d resolved, %d unresolved %s"
      % (xt_ok, len(xt_bad), xt_bad[:3] if xt_bad else ""))
print("DEFER xts relocated: %d resolved, %d unresolved %s"
      % (len(defers), len(defer_bad), defer_bad if defer_bad else ""))
print("BUFFER: fields: %d words, ptr zeroed, %d links unremappable %s"
      % (bufs, len(buf_bad), buf_bad[:3] if buf_bad else ""))
print("locals slot literals relocated: %d resolved, %d unresolved %s"
      % (lit_ok, len(lit_bad), lit_bad[:3] if lit_bad else ""))
print("named offset cells: %d set, %d unresolved %s"
      % (len(fixed), len(fixed_bad), fixed_bad if fixed_bad else ""))
for k in sorted(fixed): print("   %-16s -> %d" % (k, fixed[k]))
for i, a in enumerate(ARGV):
    if a == '--symbols':
        with open(ARGV[i + 1], 'w') as f:
            for w in order:
                f.write("%d %d %s %s\n" % (new_off[w['s']]['body'],
                        new_body_bytes(w), kind[w['s']], w['n']))
if EMIT:
    h, b = emit(EMIT)
    print("wrote %s: %d B header + %d B image" % (EMIT, h, b))
    if TAG2_ON:
        # the engine's map (vm-lab.c TAG2): each code's logical operation
        _one = ['T2_NONE'] * (128 if T2WIDE_ON else 64); _one[0x3F] = 'T2_ESC'
        for _x, _c in T2MAP['one'].items(): _one[_c if _c < 64 else _c - 64] = str(_x)   # wide: 0x80-0xBF the second half
        _esc = ['T2_NONE'] * 256
        for _x, _s in T2MAP['esc'].items(): _esc[_s] = str(_x)
        _d = _os.path.dirname(_os.path.abspath(EMIT))
        open(_os.path.join(_d, 'vm-tag2-one.h'), 'w').write(', '.join(_one) + '\n')
        open(_os.path.join(_d, 'vm-tag2-esc.h'), 'w').write(', '.join(_esc) + '\n')
        print("wrote the tag-2 map: vm-tag2-one.h, vm-tag2-esc.h")
        if '--jit' in ARGV:
            # Iteration 80 (JIT.md): each logical operation as SPN stencils,
            # for engine/jit.c - the stencils, the operand's kind (0 none,
            # 1 u8, 2 u16, 3 s32, 4 s64, 5 s8, 6 an 8-bit branch, 7 a
            # 16-bit one) and a constant for the literal holes the operand
            # does not fill. What is not here stays bytecode.
            S1 = {'DUP': ['DUP'], 'DROP': ['DROP'], 'SWAP': ['SWAP'], 'OVER': ['OVER'], 'ROT': ['ROT'],
                  '+': ['PLUS'], '-': ['NEGATE', 'PLUS'], 'AND': ['AND'], 'OR': ['OR'], 'XOR': ['XOR'],
                  'NEGATE': ['NEGATE'], '=': ['EQ'], '<': ['LT'], '>': ['GT'], 'U<': ['ULT'],
                  'LSHIFT': ['LSHIFT'], 'RSHIFT': ['RSHIFT'], '@': ['FETCH'], '!': ['STORE'],
                  'C@': ['CFETCH'], 'C!': ['CSTORE'], 'I': ['I'], 'J': ['J'], 'UNLOOP': ['UNLOOP'],
                  'I+': ['I', 'PLUS'], '(DO)': ['DO'], 'EXIT': ['EXIT'], '2DUP': ['OVER', 'OVER'],
                  '2DROP': ['DROP', 'DROP'], 'NOOP': []}
            if '--jitx' in ARGV:   # Iteration 108, the gene jitx: the return stack, in words that balance it (engine/jit.c)
                S1.update({'>R': ['TOR'], 'R>': ['FROMR'], 'R@': ['RFETCH'], 'FILL': ['FILL']})
            K = {'lit0': (['LIT'], 0), 'lit1': (['LIT'], 1), 'litm1': (['LIT'], -1), '0=': (['LIT', 'EQ'], 0),
                 '0<': (['LIT', 'LT'], 0), 'INVERT': (['LIT', 'XOR'], -1), '<>': (['EQ', 'LIT', 'XOR'], -1),
                 '1+': (['ADDI'], 1), '1-': (['ADDI'], -1), 'CELL+': (['ADDI'], CELL), 'CHAR+': (['ADDI'], 1),
                 'CELLS': (['LIT', 'LSHIFT'], 3 if CELL == 8 else 2),   # 493: the cell's width - 4-byte cells at 32 bits
                 # Iteration 290: 2@ and 2! as opcodes - five stencils each, CELL+'s ADDI the one constant;
                 # without them a JIT design that takes the opcodes leaves every word holding one to the
                 # interpreter (jit.c: all or nothing), 2@ and 2! themselves among them
                 '2@': (['DUP', 'ADDI', 'FETCH', 'SWAP', 'FETCH'], CELL), '2!': (['SWAP', 'OVER', 'STORE', 'ADDI', 'STORE'], CELL)}   # 507/509: the cell, as CELL+ (493)
            O = {'LIT8': (['LIT'], 1), 'LIT': (['LIT'], 2), 'LIT32': (['LIT'], 3), 'LIT64': (['LIT'], 4),
                 'ADDI': (['ADDI'], 5), 'EQI': (['LIT', 'EQ'], 5), 'SWAP+I': (['SWAP', 'ADDI'], 5), 'DUP+I': (['DUP', 'ADDI'], 5), 'DUP<I': (['DUP', 'LIT', 'LT'], 5),
                 'BRANCH': (['BRANCH'], 7), 'BRANCH8': (['BRANCH'], 6), '?BRANCH': (['0BRANCH'], 7),
                 '?BRANCH8': (['0BRANCH'], 6), '(LOOP)': (['LOOP'], 7), '(LEAVE)': (['LEAVE'], 7),
                 '<?BRANCH': (['LT', '0BRANCH'], 7), '<?BRANCH8': (['LT', '0BRANCH'], 6),
                 '=?BRANCH': (['EQ', '0BRANCH'], 7), '=?BRANCH8': (['EQ', '0BRANCH'], 6),
                 'U<?BRANCH': (['ULT', '0BRANCH'], 7), 'U<?BRANCH8': (['ULT', '0BRANCH'], 6),
                 '>?BRANCH': (['GT', '0BRANCH'], 7), '>?BRANCH8': (['GT', '0BRANCH'], 6),
                 '?NBRANCH': (['LIT', 'EQ', '0BRANCH'], 7), '?NBRANCH8': (['LIT', 'EQ', '0BRANCH'], 6),
                 '<>?BRANCH': (['EQ', 'LIT', 'EQ', '0BRANCH'], 7), '<>?BRANCH8': (['EQ', 'LIT', 'EQ', '0BRANCH'], 6)}
            if '--jitloop' in ARGV:   # Iteration 129, the gene jitloop: SPN's (+LOOP) and (?DO) stencils, a branch operand as (LOOP)'s
                O.update({'(+LOOP)': (['PLOOP'], 7), '(?DO)': (['QDO'], 7)})
            # Iteration 504: jithelp retired (frozen since 455) - its C helpers and the rows' function field gone
            if '--jitvar' in ARGV:    # Iteration 342, the gene jitvar: vf and vs - a literal of the slot's address, then @ or !
                O['vf'] = (['LIT', 'FETCH'], 9 if G['VARSLOT'] else 8); O['vs'] = (['LIT', 'STORE'], 9 if G['VARSLOT'] else 8)
            if '--jitmul' in ARGV:    # Iteration 472, the gene jitmul: UM* and UM/MOD (spn-stencils.c, JITMUL); COUNT from stencils there are
                # 475: UM/MOD too - a zero divisor leaves native code as -10 THROW (jit.c's jit_throw0)
                S1.update({'UM*': ['UMSTAR'], 'UM/MOD': ['UMMOD'], 'SP@': ['SPFETCH'], 'ALIGNED': ['ALIGNED']})   # 484: SP@, ALIGNED
                K.setdefault('COUNT', (['DUP', 'ADDI', 'SWAP', 'CFETCH'], 1))
            if '--jitinl' in ARGV:    # Iteration 137, the gene jitinl: D+'s stencil (spn-stencils.c, JITINL)
                S1.update({'D+': ['DPLUS']})
            def _jd(nm):
                if nm in ('LIT8X', 'ADDIX', 'EQIX') or nm.endswith(';EXIT'):
                    d = _jd(nm[:-1] if nm in ('LIT8X', 'ADDIX', 'EQIX') else nm[:-5])
                    return d and (d[0] + ['EXIT'], d[1], d[2])
                if nm in S1: return (S1[nm], 0, 0)
                if nm in K: return (K[nm][0], 0, K[nm][1])
                if nm in O: return (O[nm][0], O[nm][1], 0)
                if ' ' in nm:      # a pair: both parts without operands, at most one constant
                    a_, b_ = nm.split(' ', 1); da, db = _jd(a_), _jd(b_)
                    if da and db and not da[1] and not db[1] and not (da[2] and db[2]):
                        return (da[0] + db[0], 0, da[2] or db[2])
                return None
            _jl, _rows, _miss = 0, [], []
            for _x, _nm in sorted(G['t2_names']().items()):
                _dj = _jd(_nm)        # (not _d: that is the directory the headers go to)
                if _dj and len(_dj[0]) <= 5:
                    assert -128 <= _dj[2] <= 127, 'jit_op.k is a signed char: %s has %d' % (_nm, _dj[2])   # 531: a constant that fits (a review)
                    _rows.append('[%d] = {1, %d, %d, %d, {%s}%s},  /* %s */' % (_x, len(_dj[0]), _dj[1], _dj[2],
                                 ', '.join('S_' + s for s in _dj[0]) or '0', '', _nm.replace('*/', '* /')))
                else: _miss.append('/* [%d] %s - no stencils */' % (_x, _nm.replace('*/', '* /')))   # 472: named, for jitapps.py
            if '--jitexec' in ARGV:    # Iteration 476, the gene jitexec: EXECUTE - a row no bytecode maps to, and the primitive if any
                _le = max(k for k in G['t2_names']().keys() if k < 0xFE00) + 2   # 517: not past T2_JIT (0xFE00) - the rows
                assert _le + 2 < 0xFE00, 'jitexec rows %d-%d reach T2_JIT (0xFE00)' % (_le, _le + 2)   # 531: the bound itself (a review)
                # there made jit_ops 65,029 rows, 585 KB of every jitexec engine: why no search ever kept jitexec
                _rows.append('[%d] = {1, 1, 4, 0, {S_EXECUTE}%s},  /* EXECUTE (jitexec) - its operand the site\'s cache (481) */' % (_le, ''))
                _rows.append('[%d] = {1, 1, 4, 0, {S_CALLX}%s},  /* a cold call through the helper (486) */' % (_le + 1, ''))
                _rows.append('[%d] = {1, 1, 4, 0, {S_ABORTQ}%s},  /* (ABORT") - the flag here, the interpreter on a true one (488) */' % (_le + 2, ''))
            _lint = ''                  # Iteration 504: jitre retired (frozen since 455) - its interpreted-call row gone
            _jc = T2MAP['one'][G['T2_JIT']]
            def _wends():              # Iteration 489: every image word's body, start and end - the decoder's end for a word reached
                rows_ = sorted((new_off[w_['s']]['body'], new_off[w_['s']]['body'] + new_body_bytes(w_) - jh_pad(w_)) for w_ in order
                               if w_['s'] in new_off and kind.get(w_['s']) == 'code'   # 710: jitdead's pad not decoded;
                               and ('--jitx' in ARGV or not JITDEAD or w_['s'] in JH))   # with jitdead, no jitx: the jitimg words'
                # Iteration 710 (the sweep): two bytes a number where the image's code is under 64 KB, as it is (8-11 KB) -
                # the table was 2.6 KB of every jitx engine's 5-6 KB of rodata
                return ('#define JIT_NWENDS %d\nstatic const unsigned %s jit_wends[][2] = {%s};\n'
                        % (len(rows_), 'short' if max([e_ for _, e_ in rows_] or [0]) < 65536 else 'int',
                           ', '.join('{%d, %d}' % r_ for r_ in rows_) or '{0, 0}'))
            def _woff(nm):             # Iteration 485: a word's offset in the image (its body, as the call map's W lines), -1 if none
                ws_ = [w_ for w_ in order if w_['n'] == nm]
                return new_off[ws_[0]['s']]['body'] if ws_ else -1
            def _one(nm):              # Iteration 473, the gene jitdoes: an operation's one-byte code, -1 if it has none
                xs = [x for x, n_ in G['t2_names']().items() if n_ == nm]
                return T2MAP['one'].get(xs[0], -1) if xs and isinstance(T2MAP['one'], dict) else (T2MAP['one'][xs[0]] if xs and xs[0] < len(T2MAP['one']) else -1)
            open(_os.path.join(_d, 'vm-jit-ops.h'), 'w').write(
                '/* vm-jit-ops.h - this design\'s operations as SPN stencils (layout.py --jit, JIT.md) */\n'
                '#define JIT_CODE %d\n#define JIT_DOVAR %d\n#define JIT_DODOES %d\n#define JIT_FROMR %d\n%s%sstatic const struct jit_op jit_ops[] = {\n%s\n};\n'
                % (_jc, T2MAP['one'][[x for x, nm in G['t2_names']().items() if nm == 'DOVAR'][0]],
                   _one('DODOES'), _one('R>'), _lint + _wends() + ('#define JITN_CODE %d\n' % T2MAP['one'][G['T2_JITN']] if JITDEAD else ''), (('#define JIT_L_EXECUTE %d\n' % _le) + ''.join('#define JIT_W_%s %d\n' % (k_, _woff(n_))
                   for k_, n_ in (('SQ', '(S")'), ('DQ', '(.")'), ('TYPE', 'TYPE')))
                   + '#define JIT_L_ABORTQ %d\n#define JIT_W_AQ %d\n' % (_le + 2, _woff('(ABORT")'))
                   + '#define JIT_L_CALLX %d\n#define JIT_W_COLD %s\n' % (_le + 1, ', '.join(str(_woff(n_)) for n_ in
                   ('EMIT', 'TYPE', 'CR', 'SPACE', 'SPACES', '.', 'U.', '.R', 'ABORT', 'THROW', 'KEY', 'ACCEPT')))) if '--jitexec' in ARGV else '', '\n'.join(_rows))   # not (ABORT"): it reads its caller's bytecode
                + '/* the operations without stencils (Iteration 472) */\n' + '\n'.join(_miss) + '\n')
            print("wrote vm-jit-ops.h: %d of %d operations translatable; JIT is code %d" % (len(_rows), len(G['t2_names']()), _jc))

_short_fails_out()
sys.exit(0 if chain_ok and gaps == 0 and not defer_bad and not xt_bad
         and not buf_bad and not untranslated and not bi_bad and not fixed_bad
         and not lit_bad else 1)

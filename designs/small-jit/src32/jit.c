/*
 *  jit.c - a minimal lazy JIT (JIT.md, Iteration 74): phase 1, x86-64.
 *
 *  SPN's stencils (spn-stencils.c: one Forth operation an ordinary C
 *  function, never called) are read out of the running engine, copied
 *  back to back into executable memory and patched - the rules of
 *  forth/spn.4, in C. This file, so far: reading the stencils.
 *
 *  A stencil's body starts at its address (after an endbr64) and ends
 *  after its last jump to NEXT or JUMP - or, for EXIT, at its first ret.
 *  Its holes are found exactly: a 32-bit relative field aimed precisely
 *  at a marker (NEXT, JUMP, CALL), or one of the magic constants (an
 *  8-byte literal, the 4-byte literal, the return stack's address). A
 *  stencil of any other shape is not used: slower, never wrong.
 */
#include <stdint.h>
#include <string.h>
#include "spn-abi.h"
extern const void *const spn_table[];
extern const int spn_table_len;

enum { J_NEXT, J_JUMP, J_CALL,                  /* the markers: only their addresses matter */
       S_LIT, S_DUP, S_DROP, S_SWAP, S_OVER, S_ROT, S_PLUS, S_ADDI, S_EQ, S_GT, S_LT, S_XOR,
       S_AND, S_NEGATE, S_0BRANCH, S_BRANCH, S_CALL, S_EXIT, S_ADDI32, S_DUP_GTI_BR, S_TOR,
       S_FROMR, S_RFETCH, S_FETCH, S_STORE, S_CFETCH, S_CSTORE, S_OR, S_ULT, S_LSHIFT,
       S_RSHIFT, S_INTERP, S_DO, S_QDO, S_LOOP, S_PLOOP, S_I, S_J, S_UNLOOP, S_LEAVE, S_PICK,
       S_FILL,                                   /* Iteration 108: forth-vm-evolution's own */
       S_DPLUS,                                  /* Iteration 137: the gene jitinl */
       S_UMSTAR, S_UMMOD,                        /* Iteration 472: the gene jitmul */
       S_SPFETCH, S_ALIGNED,                     /* Iteration 484: jitmul's too */
       S_N };                                    /* spn_table's order, the first 44 (45 with jitx) */
#define JIT_NST S_N

#if defined(__i386__)                           /* Iteration 460: 32-bit x86 - the holes a cell wide, 4 bytes */
#define JIT_IMM64 0x5ea1ed01U
#define JIT_FN64  0x6ea1ed03U
#define JIT_RP64  0x7ea1ed02U
#define JIT_HOLEW 4
typedef uint32_t jit_hole_t;
#else
#define JIT_IMM64 0x5ea1ed5ea1ed5ea1ULL         /* spn-stencils.c's SPN_IMM_VALUE */
#define JIT_FN64 0x6ea1ed5ea1ed5e66ULL          /* spn-stencils.c's SPN_FN_VALUE: a helper's address (jithelp) */
#define JIT_RP64  0x7ea1ed5ea1ed5e77ULL         /* SPN_RP_VALUE */
#define JIT_HOLEW 8
typedef uint64_t jit_hole_t;
#endif
#define JIT_IMM32 0x3c1a5e77U                   /* IMM32 */

#if defined(__i386__)
#define JIT_TH64 0x3ea1ed05U                   /* Iteration 493: 32 bits */
#else
#define JIT_TH64 0x3ea1ed5ea1ed5e33ULL         /* Iteration 475: spn-stencils.c's SPN_TH_VALUE, the throw helper's hole */
#endif
struct jit_st {             /* a stencil as read: offsets into its body, -1 for none */
    const unsigned char *src;
    int len, imm, imm32, rp, tailnext;          /* tailnext: the body ends "jmp NEXT" - dropped */
    int th;                                     /* Iteration 475: the throw helper's hole, or -1 */
    int nnext, njump, ncall;                    /* how many holes of each */
};
static struct jit_st jit_st[JIT_NST];

static int32_t jit_rel32(const unsigned char *p) { int32_t v; memcpy(&v, p, 4); return v; }
/* Iteration 557: every copy of a value hole patched, not the one jit_scan noted last. -ftracer duplicates blocks, and a
   copy can survive - st_callx's under -ftracer alone, seed 76's st_execute's with -fno-crossjumping too (the sweep, 558) -
   so a stencil can hold a hole twice: one copy patched, the other left at its marker value, a jump to nowhere
   (results/drafts/corpus-deaths-555.md). */
static void jit_fill(unsigned char *dst, int n, jit_hole_t hole, const void *v) {
    int p;
    for (p = 0; p + JIT_HOLEW <= n; p++) {
        jit_hole_t x; memcpy(&x, dst + p, JIT_HOLEW);
        if (x == hole) { memcpy(dst + p, v, JIT_HOLEW); p += JIT_HOLEW - 1; }
    }
}
static int jit_relto(const unsigned char *p, const void *t) { return p + 4 + jit_rel32(p) == (const unsigned char *)t; }

/* Iteration 129: a stencil is read up to the next table function, or this
   far. 64 cut (+LOOP)'s stencil (87 bytes since Iteration 125's rule) before
   either exit, and (?DO)'s (76) after its fall-through, before its skip -
   neither was mapped until the gene jitloop, which reads further. */
/* Iteration 312: 160 in every build - jitloop-less builds read 64, and seed 52 found a design
   whose (LOOP) stencil was 72 bytes there: read to its fall-through, its loop-back missed,
   copied short, a segmentation fault on the corpus's first loop. The end is the last jump to
   NEXT or JUMP, which only stencils make, and the next table function still bounds a scan. */
/* Iteration 567: 512 - under -falign-*=64 (the gene alignhot=3, unfrozen from seed 77) GCC pads inside a stencil:
   st_execute's last exit ended at byte 164, the scan took its first, and the copy kept the short je to the cache's hit
   path past its end - a jump into the next stencil, seed 80's two deaths on sim16 (results/drafts/jitexec-alignhot-566.md).
   The longest stencil over 42 flag sets: 146 bytes at 32-byte alignment, 242 at 64 (st_ummod, -Os); no build without
   64 copies a byte more. stencil-check.py reads this window and fails a stencil it cuts. */
#define JIT_SCAN_MAX 512
static const unsigned char *jit_addr(int i) {
    return (const unsigned char *)spn_table[i];
}
/*  Iteration 463: a stencil is copied only if no call or jump in it leaves it for anything but a marker -
 *  Gforth's relocatability rule (Ertl and Paysan, "Code-Copying Compilation in Production", 2025). A call GCC
 *  put in - memset, __stack_chk_fail, mcount: E8, or on x86-64 FF 15 / FF 25 through the GOT - would point
 *  elsewhere once copied. Such a stencil is not used: slower, never wrong. What bytes cannot show safely -
 *  RIP-relative data, a short jump to a cold block past the copied part (a stack check's failure path) - is
 *  lab/evolve/stencil-check.py's: objdump's reading of the object file, exact; engines-check runs it. */
extern char __executable_start[], _end[];
static int jit_leaves(const unsigned char *a, const unsigned char *end) {
    const unsigned char *p, *t;
    for (p = a + 1; p + 4 <= end; p++) {
        int b1 = p[-1], b2 = p - 2 >= a ? p[-2] : -1;
        int rel = b1 == 0xE8 || b1 == 0xE9 || (b2 == 0x0F && (b1 & 0xF0) == 0x80);
#if defined(__x86_64__)
        rel = rel || (b2 == 0xFF && (b1 == 0x15 || b1 == 0x25));
#endif
        if (!rel) continue;
        t = p + 4 + jit_rel32(p);
        if (t >= a && t <= end) continue;                                       /* inside: copied with it */
        if (t == (const unsigned char *)spn_table[J_NEXT] || t == (const unsigned char *)spn_table[J_JUMP]
            || t == (const unsigned char *)spn_table[J_CALL]) continue;          /* a marker: a hole */
        if (t >= (const unsigned char *)__executable_start && t < (const unsigned char *)_end) return 1;
    }
    return 0;
}
static void jit_scan(void) {
    int i, k;
    for (i = S_LIT; i < JIT_NST; i++) {
        struct jit_st *s = &jit_st[i];
        const unsigned char *a0, *a, *hi, *end = 0, *p;
        if (i < S_N && i >= spn_table_len) continue;
        a0 = a = jit_addr(i); hi = a + JIT_SCAN_MAX;
        s->len = -1;
        if (a[0] == 0xF3 && a[1] == 0x0F && a[2] == 0x1E && (a[3] == 0xFA || a[3] == 0xFB)) a += 4;     /* endbr64, endbr32 (460) */
        for (k = 0; k < spn_table_len; k++) {
            const unsigned char *e = spn_table[k];
            if (e > a0 && e < hi) hi = e;
        }
        if (i == S_EXIT) { for (p = a; p < hi; p++) if (*p == 0xC3) { end = p + 1; break; } }
        else for (p = a; p + 5 <= hi; p++)
            if (*p == 0xE9 && (jit_relto(p + 1, spn_table[J_NEXT]) || jit_relto(p + 1, spn_table[J_JUMP]))) end = p + 5;
        if (!end) continue;
        if (jit_leaves(a, end)) continue;              /* 463: a reference out of it - its len stays -1, not used */
        s->src = a; s->len = (int)(end - a); s->imm = s->imm32 = s->rp = -1;
        s->th = -1;
        s->nnext = s->njump = s->ncall = 0;
        for (p = a; p < end; p++) {
            jit_hole_t v; uint32_t w;
            if (p + JIT_HOLEW <= end) { memcpy(&v, p, JIT_HOLEW); if (v == JIT_IMM64) s->imm = (int)(p - a); if (v == JIT_RP64) s->rp = (int)(p - a);
                if (v == JIT_TH64) s->th = (int)(p - a);
            }
            if (p + 4 <= end) {
                memcpy(&w, p, 4); if (w == JIT_IMM32) s->imm32 = (int)(p - a);
                if (jit_relto(p, spn_table[J_NEXT])) s->nnext++;
                if (jit_relto(p, spn_table[J_JUMP])) s->njump++;
                if (jit_relto(p, spn_table[J_CALL])) s->ncall++;
            }
        }
        s->tailnext = end - 5 >= a && end[-5] == 0xE9 && jit_relto(end - 4, spn_table[J_NEXT]);
    }
}

/* ---- the translator (Iteration 80): phase 1, x86-64, the two-bit tag ----
 *
 *  A colon word compiled at run time begins [JIT][four bytes] (forth/
 *  cv8t-jit.4): its body's length, top bit set, until its first call;
 *  then the native code's offset in jit_mem, or 0 - it stays bytecode.
 *  All or nothing: every operation must have stencils (vm-jit-ops.h, the
 *  converter's, from the operation's name) and every call must reach a
 *  native word or this one. Native words call each other with the C
 *  stack's call and ret; loops and the return stack use the engine's
 *  return stack, through jit_rp.  */
#include <sys/mman.h>
struct jit_op { unsigned char ok, n, opnd; signed char k; unsigned char st[5]; };
/* Iteration 344: an operand that fills the first literal hole - kinds 1-5, and with jitvar the slot
   kinds 8 and 9 (without them vf's literal took k, 0: a fetch from 0 - latent while no word with vf
   was translated). Without JITVAR the very expression it was. */
#define JIT_LITOPND(o) (((o)->opnd >= 1 && (o)->opnd <= 5) || (o)->opnd >= 8)
#define JIT_BROPND(o) ((o)->opnd == 6 || (o)->opnd == 7)   /* 690: a branch - 8 and 9 are jitvar's slots, not targets */
#include "vm-jit-ops.h"                 /* jit_ops[], JIT_CODE: this design's */
/*  Iteration 710, the gene jitdead (mechanism 9's V1', results/drafts/triz-706.md): the header is the JIT's code
 *  alone, [JIT] - no 4-byte field. The length is found as the converter finds a body's end (the first EXIT no branch
 *  reaches past; an image word's from jit_wends), and the native offset is kept in the body itself once it is dead:
 *  translated, a word's trigger becomes JITN_CODE and its first four bytes the offset - native code runs the whole
 *  word, so its bytecode is not run again (what it reads there at run time - an inline string, (ABORT")'s resume
 *  point - is copied first: jit_keep). Left bytecode - refused, or a body under four bytes (jit_rd) - the trigger
 *  becomes a NOOP (code 0): the bytecode intact, its callers re-pointed past it as before, and to native code it is
 *  what a field of 0 was. The run-time words' bodies are padded with NOOPs to four bytes (forth/cv8t-jitd.4), the
 *  image's (--jitimg) by the converter: the room is the body and the NOOPs after its end.  */
#define JIT_HDR 1
#define JIT_NOPS ((int)(sizeof jit_ops / sizeof jit_ops[0]))
#define T2_ESC  0xFFFE
#define T2_NONE 0xFFFF
#define T2_JONES 64
#define T2_CALL(b) ((b) >= 0x40)
#define T2_CALLW(b) ((b) < 0x80 ? 2 : (b) < 0xC0 ? 3 : 4)
#define T2_ONEIX(b) (b)
#define T2_WSTEP 1
static const unsigned short jit_one[T2_JONES] = {
#include "vm-tag2-one.h"
};
static const unsigned short jit_esc[256] = {
#include "vm-tag2-esc.h"
};
#define JIT_MEM    (1u << 20)           /* the executable region: reserved; touched as used */
#define JIT_MAXOPS 1024                 /* a longer word stays bytecode (488: 256 refused cd16sim's PROCESS, fcp's) */
/*  A word's operations as they are read, on one stack - a callee's, translated while its caller waits, above the caller's: as
 *  many pages as the operations take. (Until Iteration 792 five arrays of 1024 in each call's frame, 24 KB: a page a head at
 *  every depth, and where the compiler probes a frame, -fstack-clash-protection, every page of it; the gene jitfew, 713, had
 *  made them short first, for 450 bytes of engine.) l: the logical operation; 0xFFFF a call to w, 0xFFFE a call resolved, 0xFFFD a
 *  literal. nat: where its code is, from the word's. t: a tail call, a jump (246); before that the return stack's depth a branch
 *  gives its target, and d the depth there (482). */
struct jit_o { UNS64 at, arg; uint32_t nat; unsigned short l; signed char t, d; };
#define JIT_OPROOM (4 * JIT_MAXOPS)
static struct jit_o jit_oo[JIT_OPROOM], *jit_J = jit_oo;       /* jit_J: the word's own */
static unsigned char *jit_mem;
static uint32_t jit_used = 16;             /* offsets 0 and 1 mean: not native */
static ucell jit_rp;                    /* the return stack while native code runs: IMM_RP */
/*  Iteration 475: the throw path. The interpreter enters native code through jit_call, which keeps a return
 *  point (__builtin_setjmp - an engine links no C library, as jit_interp's); UM/MOD's stencil, at a zero divisor,
 *  calls jit_throw0, which longjmps there with the stack; the interpreter then does what L_umdiv does: -10 where
 *  the divisor was, and THROW. The native frames are dropped with the C stack; the return stack is jit_rp's.  */
static void **jit_tb; static cell *jit_tsp;
static UNS64 jit_rip; static cell jit_ttos;     /* 488: where the interpreter resumes, and the top - 0 for UM/MOD's throw */
__attribute__((force_align_arg_pointer)) static spn_st jit_throw0(cell *sp, cell tos) { (void)tos; jit_rip = 0; jit_tsp = sp; __builtin_longjmp(jit_tb, 1); }
__attribute__((force_align_arg_pointer)) static spn_st jit_resume0(cell *sp, cell tos, cell ip) { jit_tsp = sp; jit_ttos = tos; jit_rip = (UNS64)ip; __builtin_longjmp(jit_tb, 1); }
static int jit_call(uint32_t f, cell *sp, cell tos, spn_st *r) {
    void *tb[5]; void **prev = jit_tb; jit_tb = tb;
    if (__builtin_setjmp(tb)) { jit_tb = prev; return 1; }
    *r = ((spn_st (SPN_CC *)(cell *, cell))(void *)(jit_mem + f))(sp, tos);
    jit_tb = prev; return 0;
}
static UNS64 jit_cbase;                 /* the image base: calls are offsets from it */

static uint32_t jit_ld32(UNS64 a) {
    return (uint32_t)BYTE(a) | (uint32_t)BYTE(a + 1) << 8 | (uint32_t)BYTE(a + 2) << 16 | (uint32_t)BYTE(a + 3) << 24;
}
static void jit_st32(UNS64 a, uint32_t v) {
    BYTE(a) = (UNS8)v; BYTE(a + 1) = (UNS8)(v >> 8); BYTE(a + 2) = (UNS8)(v >> 16); BYTE(a + 3) = (UNS8)(v >> 24);
}
static int jit_init(void) {
    static int state;                   /* 0 not yet, 1 ready, -1 none */
    if (!state) {
        void *m = mmap(0, JIT_MEM, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        jit_scan();
        if (m == MAP_FAILED) state = -1; else { jit_mem = m; state = 1; }
    }
    return state == 1;
}
/* A stencil the translator may use: read, and no call hole unless CALL. */
static int jit_usable(int s) {
    /* Iterations 129, 312: a stencil with two exits - on, and to its branch target - read
       without both holes would jump nowhere, so it is not used: slower, never wrong. Every
       build, every branching stencil - Iteration 129 checked (+LOOP) and (?DO) only, and
       only with jitloop, and a (LOOP) read short (seed 52) went through. */
    if ((s == S_0BRANCH || s == S_LOOP || s == S_PLOOP || s == S_QDO || s == S_DUP_GTI_BR)
        && (jit_st[s].nnext < 1 || jit_st[s].njump != 1)) return 0;
    if ((s == S_BRANCH || s == S_LEAVE) && jit_st[s].njump != 1) return 0;
    if (jit_st[s].imm32 >= 0) return 0;      /* 515: a 32-bit hole is found but never patched here (st_addi32, st_dup_gti_br -
                                                no operation maps to them; refused, never copied with the marker in it) */
    return jit_st[s].len > 0 && jit_st[s].ncall == (s == S_CALL) && jit_st[s].njump <= 1;
}
static int jit_len(int s) { return jit_st[s].len - (jit_st[s].tailnext ? 5 : 0); }
/* Copy stencil s to dst and patch it: the literal, the return stack, NEXT
   (the end of the copy), JUMP and CALL. Its trailing jmp NEXT is dropped. */
static unsigned char *jit_put(unsigned char *dst, int s, UNS64 val, UNS64 jump, UNS64 call) {
    const struct jit_st *t = &jit_st[s];
    int n = jit_len(s), p;
    memcpy(dst, t->src, (size_t)n);
    for (p = 0; p + 4 <= n; p++) {
        UNS64 to = 0;
        if (jit_relto(t->src + p, spn_table[J_NEXT])) to = (UNS64)(uintptr_t)(dst + n);
        else if (jit_relto(t->src + p, spn_table[J_JUMP])) to = jump;
        else if (jit_relto(t->src + p, spn_table[J_CALL])) to = call;
        if (to) { int32_t r = (int32_t)(to - (UNS64)(uintptr_t)(dst + p + 4)); memcpy(dst + p, &r, 4); p += 3; }
    }
    if (t->imm >= 0) jit_fill(dst, n, JIT_IMM64, &val);
    if (t->rp >= 0) { UNS64 v = (UNS64)(uintptr_t)&jit_rp; jit_fill(dst, n, JIT_RP64, &v); }
    if (t->th >= 0) { UNS64 v = (UNS64)(uintptr_t)jit_throw0; jit_fill(dst, n, JIT_TH64, &v); }
    return dst + n;
}
/* Iteration 81: a word that stays bytecode should cost its callers
   nothing. The call that reached w's JIT opcode ends at ra, the return
   address: if the 2, 3 or 4 bytes before ra are a call naming w exactly,
   point it past the header - that call site then skips the JIT dispatch
   for good. Anything else (EXECUTE, a target past the width) is left. */
static void jit_repoint(UNS64 w, UNS64 ra) {
    UNS64 t = w + JIT_HDR - jit_cbase, x;
    int wd, i;
    for (wd = 2; wd <= 4; wd += T2_WSTEP) {
        UNS64 a = ra - (UNS64)wd;
        UNS8 b = BYTE(a);
        if ((b >> 6) != wd - 1) continue;                 /* tag 01: 2 bytes, 10: 3, 11: 4 */
        for (x = b & 0x3F, i = 1; i < wd; i++) x = x << 8 | BYTE(a + i);
        if (jit_cbase + x != w) continue;
        if (t >> (8 * wd - 2)) return;                    /* past the header: too far for this width */
        BYTE(a) = (UNS8)((b & 0xC0) | (t >> (8 * (wd - 1))));
        for (i = 1; i < wd; i++) BYTE(a + i) = (UNS8)(t >> (8 * (wd - 1 - i)));
        return;
    }
}
#define JITNOTE(w, e)

/* Iteration 441: out of JITX's block - jitre (Iteration 346) calls it without jitx; three of seed 63's designs did not compile */
static inline int jit_ends(unsigned L) { const struct jit_op *o = &jit_ops[L]; return o->n && o->st[o->n - 1] == S_EXIT; }
/*  Iteration 108, the gene jitx: the translator reaches further (results/
 *  jit-kernel-words.md).
 *  - A call to a variable (DOVAR) is a literal: its parameter field's
 *    address, align8(body + 5) under the tag (L_dovar) - fixed for the run.
 *  - A word without the JIT header - a kernel word in the image, a CONSTANT
 *    made at run time - is translated too, once, kept by its address in
 *    jit_k; its end found as the converter finds a body's: the first EXIT
 *    no branch reaches past.
 *  - >R, R> and R@ have stencils (layout.py --jitx), in a word whose return
 *    stack balances in order - never below its entry, back to it at every
 *    EXIT: a word that reads its own return address stays bytecode, since
 *    native words return through the C stack, not the engine's.  */
#define JIT_DEPTH 16                    /* 490: 8 refused fcp's DABS, nine calls below MAKEMOVE */
#define JIT_KN 256
static struct { UNS64 w; uint32_t f, sig; } jit_k[JIT_KN];   /* f: native offset; 0 bytecode; 1 being translated; top bit: not yet */
/* Iteration 515: what a translation of w read - its bytes to its end, found as jit_body finds a body's end (the first
   EXIT no branch reaches past), hashed. MARKER rolls the dictionary back, and a word made after it can sit where an
   old one sat: keyed by the address alone, jit_k handed the new word the old one's code (a CONSTANT 7 answered 5 - the
   bug hunt of 513-515). A signature that differs is a different word: translated again. */
static uint32_t jit_ksig(UNS64 w) {
    UNS64 a = w, far = 0; uint32_t h = 2166136261u; int n;
    for (n = 0; n < JIT_MAXOPS; n++) {
        UNS64 a0 = a; UNS8 b = BYTE(a); unsigned L = (unsigned)JIT_NOPS; int stop;
        if (T2_CALL(b)) a += (UNS64)T2_CALLW(b);
        else {
            L = jit_one[T2_ONEIX(b)]; a++;
            if (L == T2_ESC) { L = jit_esc[BYTE(a)]; a++; }
            if (L < (unsigned)JIT_NOPS && jit_ops[L].ok)
                switch (jit_ops[L].opnd) {
                case 1: case 5: a += 1; break;
                case 2: case 8: a += 2; break;
                case 3: a += 4; break;
                case 4: a += 8; break;
                case 6: { UNS64 t_ = a + (UNS64)(INT64)(int8_t)BYTE(a); if (t_ > far) far = t_; a += 1; } break;
                case 7: { UNS64 t_ = a + (UNS64)(INT64)(int16_t)LD16(a); if (t_ > far) far = t_; a += 2; } break;
                case 9: a += (BYTE(a) & 0x80) ? 3 : 2; break;
                default: break;
                }
        }
        stop = L >= (unsigned)JIT_NOPS ? !T2_CALL(b) : !jit_ops[L].ok || (jit_ends(L) && a > far);
        for (; a0 < a; a0++) h = (h ^ BYTE(a0)) * 16777619u;
        if (stop) break;
    }
    return h;
}
static uint32_t *jit_kslot(UNS64 w) {
    unsigned h = (unsigned)((w * 0x9E3779B97F4A7C15ULL) >> 56), n;
    uint32_t sg = jit_ksig(w); int made = 0;
    for (n = 0; n < JIT_KN; n++, h = (h + 1) % JIT_KN) {
        if (jit_k[h].w == w) {
            if ((jit_k[h].sig != sg || made) && jit_k[h].f != 1) { jit_k[h].sig = sg; jit_k[h].f = 0x80000000u; }   /* 515: another word now */
            return &jit_k[h].f;
        }
        if (!jit_k[h].w) { jit_k[h].w = w; jit_k[h].sig = sg; jit_k[h].f = 0x80000000u; return &jit_k[h].f; }
    }
    return 0;                           /* full: the rest stay bytecode */
}

/* Iteration 137 (the gene jitinl): a word of one operation and EXIT - 1+,
   0=, CELL+ - is that operation in its caller, not a call: call and return
   were a quarter of a small recursive word's native time. Not an operation
   that branches, ends the word, or touches the return stack or the
   interpreter, whose meaning a call changes; anything else stays a call. */
static int jit_inl1(UNS64 a, unsigned short *op, UNS64 *v) {
    UNS8 b = BYTE(a); unsigned L, L2, j; UNS64 x;
    if (T2_CALL(b)) return 0;
    L = jit_one[T2_ONEIX(b)]; a++;
    if (L == T2_ESC) { L = jit_esc[BYTE(a)]; a++; }
    if (L >= (unsigned)JIT_NOPS || !jit_ops[L].ok || JIT_BROPND(&jit_ops[L])) return 0;
    for (j = 0; j < jit_ops[L].n; j++) {
        int s = jit_ops[L].st[j];
        if (s == S_EXIT || s == S_CALL || s == S_INTERP || s == S_TOR || s == S_FROMR || s == S_RFETCH ||
            s == S_DO || s == S_QDO || s == S_LOOP || s == S_PLOOP || s == S_I || s == S_J ||
            s == S_UNLOOP || s == S_LEAVE || jit_st[s].njump) return 0;
    }
    switch (jit_ops[L].opnd) {
    case 0: x = (UNS64)(INT64)jit_ops[L].k; break;
    case 1: x = BYTE(a); a += 1; break;
    case 2: x = LD16(a); a += 2; break;
    case 3: x = (UNS64)(INT64)(int32_t)jit_ld32(a); a += 4; break;
    case 4: x = (UNS64)jit_ld32(a) | (UNS64)jit_ld32(a + 4) << 32; a += 8; break;
    case 5: x = (UNS64)(INT64)(int8_t)BYTE(a); a += 1; break;
    default: return 0;
    }
    b = BYTE(a);
    if (T2_CALL(b)) return 0;
    L2 = jit_one[T2_ONEIX(b)]; a++;
    if (L2 == T2_ESC) { L2 = jit_esc[BYTE(a)]; a++; }
    if (L2 >= (unsigned)JIT_NOPS || !jit_ops[L2].ok || jit_ops[L2].n != 1 || jit_ops[L2].st[0] != S_EXIT) return 0;
    *op = (unsigned short)L; *v = x; return 1;
}
static uint32_t jit_body(UNS64 w, UNS64 a, UNS64 end, int depth);
/* Translate the word whose JIT opcode is at w. The native offset, or 0. */
static int jit_deep;                    /* 490: a translation refused below the depth limit - its callers may try again */
/*  Iteration 710 (jitdead): w is being translated at depth i while jit_busy[i] is w - a call to it from below is to a
 *  word not native meanwhile (the field's 0 did that); jit_rd[i]: its body and the NOOPs after it are under four
 *  bytes - no room for the offset (the run-time words' and the image's are padded: never, but for a word laid
 *  otherwise).  */
static UNS64 jit_busy[JIT_DEPTH + 2]; static unsigned char jit_rd[JIT_DEPTH + 2];
__attribute__((noinline)) static uint32_t jit_word(UNS64 w, int depth) {   /* not in the interpreter's loop: once a word */
    uint32_t f; int i, d = depth > JIT_DEPTH ? JIT_DEPTH + 1 : depth;   /* past the limit jit_body refuses at once */
    for (i = 0; i < d; i++) if (jit_busy[i] == w) return 0;
    if (!depth) jit_deep = 0;
    jit_busy[d] = w; jit_rd[d] = 0;
    f = jit_body(w, w + 1, 0, depth);       /* one call: without jitx jit_body is inlined where it is called */
    jit_busy[d] = 0;
    if (f && !jit_rd[d]) { jit_st32(w + 1, f); BYTE(w) = (UNS8)JITN_CODE; return f; }
    if (!(jit_deep && depth)) BYTE(w) = 0;             /* bytecode for good: a NOOP for the trigger */
    return 0;                                          /* 490: refused for depth - its JIT code left, to translate again */
}
/*  Iteration 246, the gene jittail (results/price-jit-calls.md): a call to a
 *  native word whose next operation is EXIT - or a BRANCH, or a chain of them,
 *  ending at an EXIT - becomes a jump to that word: its ret returns to our
 *  caller, and tail recursion runs in place. Return addresses are on the
 *  machine stack, so >R, R> and the loops' parameters are untouched; anything
 *  else after the call (R>, LOOP, UNLOOP) is not a tail call.  */
static int jit_tail(int i, int n, const struct jit_o *J) {
    int k = i + 1, hops = 0, j;
    if (!jit_usable(S_BRANCH)) return 0;
    while (k < n && hops++ < 8) {
        const struct jit_op *o;
        if (J[k].l >= 0xFFFD) return 0;
        o = &jit_ops[J[k].l];
        if (o->n == 1 && o->st[0] == S_EXIT) return 1;
        if (!(o->n == 1 && o->st[0] == S_BRANCH && JIT_BROPND(o))) return 0;
        for (j = 0; j < n && J[j].at != J[k].arg; j++) ;
        k = j;
    }
    return 0;
}

/* The operations from a to end - end 0: find it, a word without a header
   (jitx) - of the word w: a call to w is a call to this code itself. */
static uint32_t jit_body(UNS64 w, UNS64 a, UNS64 end, int depth) {
    struct jit_o *const J = jit_J; UNS64 far = 0;
    uint32_t size = 0, off;
    int n = 0, i, j;
    (void)far;
    if (depth > JIT_DEPTH || J > jit_oo + JIT_OPROOM - JIT_MAXOPS - 1) {            /* 490: too deep - not cached as bytecode below the top (jit_word, the kslot) */
        jit_deep = 1;
        return 0;
    }
    if (!jit_init()) return 0;
    if (!end && (a == w || a == w + JITDEAD) && w >= jit_cbase) {     /* 489: an image word reached without its header - its
                                       end from the converter's table, not the first EXIT no branch passes (DABS ran on into
                                       FM/MOD's header); 710: under jitdead an image word with the header too, at w + 1 */
        UNS64 o_ = w - jit_cbase; int lo_ = 0, hi_ = JIT_NWENDS - 1;
        while (lo_ <= hi_) { int m_ = (lo_ + hi_) / 2;
            if (jit_wends[m_][0] == o_) { end = jit_cbase + jit_wends[m_][1]; break; }
            if (jit_wends[m_][0] < o_) lo_ = m_ + 1; else hi_ = m_ - 1; }
    }
    for (; !end || a < end; n++) {      /* decode, as the engine does */
        UNS8 b = BYTE(a);
        if (n >= JIT_MAXOPS) return 0;
        J[n].at = a;
        if (T2_CALL(b)) {               /* a call of 2, 3 or 4 bytes (2 or 4: t2wide) */
            int wd = T2_CALLW(b); UNS64 t = b & 0x3F;
            for (i = 1; i < wd; i++) t = t << 8 | BYTE(a + i);
            J[n].arg = jit_cbase + t; J[n].l = 0xFFFF; a += (UNS64)wd;
        } else {
            unsigned L = jit_one[T2_ONEIX(b)];
            a++;
            if (L == T2_ESC) { L = jit_esc[BYTE(a)]; a++; }
            if (L >= (unsigned)JIT_NOPS || !jit_ops[L].ok) return 0;
            J[n].l = (unsigned short)L;
            switch (jit_ops[L].opnd) {
            case 0: J[n].arg = (UNS64)(INT64)jit_ops[L].k; break;
            case 1: J[n].arg = BYTE(a); a += 1; break;
            case 2: J[n].arg = LD16(a); a += 2; break;
            case 3: J[n].arg = (UNS64)(INT64)(int32_t)jit_ld32(a); a += 4; break;
            case 4: J[n].arg = (UNS64)jit_ld32(a) | (UNS64)jit_ld32(a + 4) << 32; a += 8; break;
            case 5: J[n].arg = (UNS64)(INT64)(int8_t)BYTE(a); a += 1; break;
            case 6: J[n].arg = a + (UNS64)(INT64)(int8_t)BYTE(a); a += 1; break;
            case 7: J[n].arg = a + (UNS64)(INT64)(int16_t)LD16(a); a += 2; break;
            /* Iteration 342, the gene jitvar: a variable's slot - vf and vs (getstatic, putstatic) as
               a literal of the address, then @ or ! - the address the engine's SLOT() makes */
            case 8: J[n].arg = jit_cbase + (UNS64)LD16(a); a += 2; break;   /* 590: SCALE 0 (TAG2) */
            case 9: { UNS64 t_ = BYTE(a);       /* VARSLOT: two bytes, or three with the top bit */
                if (t_ & 0x80) { t_ = ((t_ & 0x7F) << 16) | ((UNS64)BYTE(a + 1) << 8) | BYTE(a + 2); a += 3; }
                else { t_ = (t_ << 8) | BYTE(a + 1); a += 2; }
                J[n].arg = jit_cbase + t_; } break;
            default: return 0;
            }
            if (JIT_BROPND(&jit_ops[L]) && J[n].arg > far) far = J[n].arg;
            if (!end && jit_ends(L) && a > far) { n++; end = a; break; }   /* the end: an EXIT no branch reaches past */
        }
    }
    if (a != end) return 0;
    J[n].at = end;
    {   UNS64 k_ = end - (w + 1);                        /* 710: the offset's room - the body's bytes, or the NOOPs */
        if (k_ < 4 && jit_ld32(w + 1) >> (8 * k_)) jit_rd[depth] = 1;   /* after its EXIT (read by jit_word alone) */
    }
    {   int d = 0;                      /* the return stack in order: never below the entry, at it at every EXIT */
        for (i = 0; i < n; i++) {
            if (J[i].l >= 0xFFFD) continue;      /* 474: a call, or a literal - jitdoes's PFA, the first operation - no return-stack effect */
            for (j = 0; j < jit_ops[J[i].l].n; j++) {
                int s = jit_ops[J[i].l].st[j];
                if (s == S_TOR) d++;
                else if (s == S_FROMR) { if (!d) return 0; d--; }
                else if (s == S_RFETCH) { if (!d) return 0; }
                else if (s == S_EXIT && d) return 0;
            }
        }
    }
    for (i = 0; i < n; i++) {           /* callees first: native, or no translation */
        uint32_t f;
        if (J[i].l != 0xFFFF || J[i].arg == w) continue;
        if (BYTE(J[i].arg) == JIT_CODE) { jit_J = J + n + 1; (void)jit_word(J[i].arg, depth + 1); jit_J = J; }   /* 710: then JITN, a NOOP, or still JIT (depth) */
        if (BYTE(J[i].arg) == (UNS8)JITN_CODE) f = jit_ld32(J[i].arg + 1);    /* native */
        else if (BYTE(J[i].arg) == JIT_CODE || !BYTE(J[i].arg)) f = 0;         /* refused for depth, being translated - or a NOOP:
                                                                              left bytecode, as a field of 0 was */
        else if (BYTE(J[i].arg) == JIT_DOVAR) {         /* a variable: its address, a literal */
            J[i].arg = (J[i].arg + 5 + CELL_BYTES - 1) & ~(UNS64)(CELL_BYTES - 1); J[i].l = 0xFFFD; continue;   /* 460: a cell's alignment - 4 at 32 bits, as L_dovar's */
        }
        else if (jit_inl1(J[i].arg, &J[i].l, &J[i].arg)) continue;     /* one operation: inline */
        else {                                      /* a word without the header: translated once */
            uint32_t *k = jit_kslot(J[i].arg);
            if (!k) return 0;
            if (*k & 0x80000000u) { *k = 1; jit_J = J + n + 1; *k = jit_body(J[i].arg, J[i].arg, 0, depth + 1); jit_J = J;
                if (!*k && jit_deep) *k = 0x80000000u;                 /* 490: refused for depth - not yet, not never */
            }
            f = *k & 0x80000000u ? 0 : *k;      /* 792: 490's not yet is no code either - the caller had called that address: a wild jump */
        }
        if (f < 2) return 0;
        J[i].arg = (UNS64)(uintptr_t)(jit_mem + f); J[i].l = 0xFFFE;
    }
    for (i = 0; i < n; i++) {           /* sizes, and every stencil usable */
        J[i].nat = size;
        if (J[i].l == 0xFFFD) { if (!jit_usable(S_LIT)) return 0; size += (uint32_t)jit_len(S_LIT); continue; }
        if (J[i].l >= 0xFFFE) {
            int c = (J[i].t = (unsigned char)jit_tail(i, n, J)) ? S_BRANCH : S_CALL;
            if (!jit_usable(c)) return 0;
            size += (uint32_t)jit_len(c); continue;
        }
        for (j = 0; j < jit_ops[J[i].l].n; j++) {
            int s = jit_ops[J[i].l].st[j];
            if (!jit_usable(s) || (jit_st[s].njump && !JIT_BROPND(&jit_ops[J[i].l]))) return 0;
            size += (uint32_t)jit_len(s);
        }
    }
    J[n].nat = size;
    off = (jit_used + 15) & ~15u;
    if (off + size > JIT_MEM) return 0;
    for (i = 0; i < n; i++) {           /* copy and patch */
        unsigned char *p = jit_mem + off + J[i].nat;
        const struct jit_op *o;
        UNS64 jt = 0;
        int lit = 1;
        if (J[i].l == 0xFFFD) { jit_put(p, S_LIT, J[i].arg, 0, 0); continue; }
        if (J[i].l >= 0xFFFE) {
            UNS64 to = J[i].l == 0xFFFF ? (UNS64)(uintptr_t)(jit_mem + off) : J[i].arg;
            if (J[i].t) jit_put(p, S_BRANCH, 0, to, 0);      /* a tail call: a jump */
            else jit_put(p, S_CALL, 0, 0, to);
            continue;
        }
        o = &jit_ops[J[i].l];
        if (JIT_BROPND(o)) {             /* a branch: to one of this word's operations */
            for (j = 0; j < n && J[j].at != J[i].arg; j++) ;
            if (j == n) return 0;
            jt = (UNS64)(uintptr_t)(jit_mem + off + J[j].nat);
        }
        for (j = 0; j < o->n; j++) {    /* the operand's value fills the first literal hole; k the rest */
            int s = o->st[j];
            UNS64 v = (UNS64)(INT64)o->k;
            if (jit_st[s].imm >= 0 && lit && JIT_LITOPND(o)) { v = J[i].arg; lit = 0; }
            p = jit_put(p, s, v, jt, 0);
        }
    }
    jit_used = off + size;
    return off;
}


/*
 *  jitgen-arm.h - jitgen.c's code maker for 32-bit ARM (Iteration 793): A32 instructions, any ARMv7-A processor (none
 *  divides: a Cortex-A9 cannot). Included by jitgen.c in the place of its x86 half, which it follows function by function:
 *  the items v[], the state at joins and calls (canon), prim one operation. What ARM makes different:
 *
 *  - The state a word is entered and left with, the stack pointer and the top, is where the C calls have it: r0 and r1.
 *    Calling the engine and coming back moves nothing.
 *  - Loads and stores are apart from the arithmetic, which has three operands: no copy before an addition, and the offsets of
 *    two items added are added when they are translated. The last operand may be shifted, an address's index too: a shift by a
 *    number waits in its item (s) for what uses it, and `I CELLS A + @` is one load, once A is in DX.
 *  - The stack pointers move with the load or the store beside them where there is one (bump).
 *  - A loop's index and its limit are both in registers, the outer loop's on the return stack in the cells x86 has them.
 *  - An address takes two instructions to make. BASE holds one in the image, for the whole run; DX the last far one a load or
 *    a store was given (g_dx): what lies within 4 KB of either takes none, or one.
 *  - The return address is in LR. A word that calls nothing, or only as its last act, leaves it there.
 *  - The instruction cache does not see what is written: jit_clean, once a translation, before any of its code runs.
 *
 *  The code's room is in the engine's own .bss: a branch reaches 32 MB, mmap() gives an address far from the engine.
 */
enum { SPR, TOS, R2, R3, RPR, IX, LIM, R7, R8, R9, BASE, DX, AX, XSP, LR, PC };
#define VMAX 5
static const UNS8 g_pool[] = { TOS, R2, R3, R7, R8, R9 };
#define W ((int)sizeof(cell))
enum { NUM = -1, MEM = -2, CC = -3, NOC = 99 };
struct g_item { signed char b, c; unsigned short s; cell o; };        /* b: the register, or a kind; s: its shift, as an operand has it; o: offset added, number, cell, condition; c: the cell it is in too */
static struct g_item v[VMAX + 2];
static int vn, vm;                                    /* items known; cells of the stack taken into them */
static UNS8 *gp;                                      /* the next instruction */
static UNS8 *g_lab;                                   /* a jump lands here: nothing before it is changed */
static UNS8 *g_spi;                                   /* the last load or store through SPR, on this path only; or 0 */
static ucell g_dx; static int g_dxk;                  /* what is in DX; is it known */
ASMREF ucell g_base;                                  /* what is in BASE */
static int g_pend;                                    /* UM* or NEGATE, waiting for what follows */
static int g_leaf;                                    /* the return address stays in LR */

/* conditions, a pair apart by one; the arithmetic's operations with the bit that sets the flags; an immediate */
enum { EQ, NE, HS, LO, VC = 7, HI, GE = 10, LT, GT, AL = 14 };
enum { AND = 0, EOR = 2, SUB = 4, SUBS, RSB, ADD = 8, ADDS, ADC, CMP = 21, CMN = 23, ORR, MOV = 26, BIC = 28, MVN = 30 };
#define IMM 0x02000000u
#define LDR 0x05900000u
#define LDRB 0x05D00000u
#define STR 0x05800000u
#define STRB 0x05C00000u
#define LOOPREGS (1u << IX | 1u << LIM)

#define NI __attribute__((noinline))
NI static void lay(uint32_t x) { *(uint32_t *)(void *)gp = x; gp += 4; }
NI static void dp(int op, int d, int n, uint32_t m) { lay((uint32_t)AL << 28 | (uint32_t)op << 20 | (uint32_t)n << 16 | (uint32_t)d << 12 | m); }
NI static int enc(ucell x) {                          /* x as an immediate, eight bits turned right by an even number; or -1 */
    int r;
    for (r = 0; r < 32; r += 2, x = x << 2 | x >> 30) if (x < 256) return r << 7 | (int)x;
    return -1;
}
NI static void ldi(int r, cell n) {                   /* the flags kept */
    int e; ucell x = (ucell)n;
    if ((e = enc(x)) >= 0) dp(MOV, r, 0, IMM | (uint32_t)e);
    else if ((e = enc(~x)) >= 0) dp(MVN, r, 0, IMM | (uint32_t)e);
    else if ((e = enc(x - g_base)) >= 0) dp(ADD, r, BASE, IMM | (uint32_t)e);
    else if ((e = enc(g_base - x)) >= 0) dp(SUB, r, BASE, IMM | (uint32_t)e);
    else if (g_dxk && (e = enc(x - g_dx)) >= 0) dp(ADD, r, DX, IMM | (uint32_t)e);
    else {
        lay(0xE3000000u | (x >> 12 & 15) << 16 | (uint32_t)r << 12 | (x & 0xFFF));
        if (x >> 16) lay(0xE3400000u | x >> 28 << 16 | (uint32_t)r << 12 | (x >> 16 & 0xFFF));
    }
    if (r == DX) { g_dx = x; g_dxk = 1; }
}
NI static void dpi(int op, int d, int n, cell k) {    /* with a number: itself, its twin (add and subtract, compare, and and clear), or through AX */
    int e = enc((ucell)k), x = op == AND ? BIC : op == CMP ? 2 : op == ADD || op == ADDS ? 12 : 0;
    if (e < 0 && x && (e = enc(op == AND ? ~(ucell)k : -(ucell)k)) >= 0) op ^= x;
    if (e >= 0) dp(op, d, n, IMM | (uint32_t)e);
    else if (op == AND && k == 0xFFFF) lay(0xE6FF0070u | (uint32_t)d << 12 | (uint32_t)n);       /* UXTH */
    else { ldi(AX, k); dp(op, d, n, AX); }
}
NI static void mov(int d, int s) { if (d != s) dp(MOV, d, 0, (uint32_t)s); }
#ifndef BASE_AT
#define BASE_AT 4096
#endif
#define NEAR(x) ((x) + 0xFFF < 0x1FFF)
NI static void ldst(uint32_t op, int r, int b, uint32_t sh, cell o) {      /* r and [b shifted + o]; b under 0: [o] */
    uint32_t m = 0;
    if (b < 0) {
        ucell x = (ucell)o;
        if (NEAR(x - g_base)) { b = BASE; o = (cell)(x - g_base); }
        else { if (!g_dxk || !NEAR(x - g_dx)) ldi(DX, (cell)(g_base + ((x - g_base) & ~(ucell)0xFFF))); b = DX; o = (cell)(x - g_dx); }
    } else if (sh || !NEAR((ucell)o)) {
        if ((!g_dxk || g_dx != (ucell)o) && NEAR((ucell)o - g_base) && r != AX) { dp(ADD, AX, BASE, (uint32_t)b | sh); b = AX; o = (cell)((ucell)o - g_base); }
        else { if (!g_dxk || g_dx != (ucell)o) ldi(DX, o); m = IMM | (uint32_t)b | sh; b = DX; o = 0; }      /* IMM here: the offset is a register */
    }
    if (o < 0) { op ^= 0x00800000u; o = -o; }
    if (b == SPR) g_spi = gp;
    lay((uint32_t)AL << 28 | op | (uint32_t)b << 16 | (uint32_t)r << 12 | (uint32_t)o | m);
}
static void bump(int r, cell d) {                     /* r += d: by the last load or store through r, where there is one (SPR's may lie further back) */
    uint32_t *p = (uint32_t *)(void *)(r == SPR ? g_spi : gp - 4), x; cell o;
    if (!d) return;
    if (p && (UNS8 *)p >= g_lab && ((x = *p) & 0xFF2F0000u) == (0xE5000000u | (uint32_t)r << 16)) {
        o = (cell)(x & 0xFFF); if (!(x & 0x00800000u)) o = -o;
        if (o == d) { *p = x | 0x00200000u; return; }                                                 /* moved, then used */
        if (!o) { *p = (x & ~0x01800FFFu) | (d < 0 ? (uint32_t)-d : 0x00800000u | (uint32_t)d); return; }     /* used, then moved */
    }
    dpi(ADD, r, r, d);
}
static void G_LAND(void) { g_dxk = 0; g_lab = gp; g_spi = 0; }      /* a jump lands here, or a call comes back: what was known is not */

#define PLAIN(x) ((x).b >= 0 && !(x).o && !(x).s)
static int uses(int r) { int i, n = 0; for (i = 0; i < vn; i++) n += v[i].b == r; return n; }
static int getr(void) { const UNS8 *p = g_pool; while (uses(*p)) p++; return *p; }
NI static void ld(int i, int r) {
    struct g_item *x = &v[i]; uint32_t m = (uint32_t)x->b | x->s;
    if (x->b == NUM) ldi(r, x->o);
    else if (x->b == MEM) ldst(LDR, r, SPR, 0, x->o * W);
    else if (enc((ucell)x->o) < 0 && enc(-(ucell)x->o) < 0) {     /* a far offset: from DX if it is there */
        int t = g_dxk && g_dx == (ucell)x->o ? DX : r == x->b ? AX : r;
        if (t != DX) ldi(t, x->o);
        dp(ADD, r, t, m);
    } else {
        if (x->s) { dp(MOV, r, 0, m); m = (uint32_t)r; }
        if (x->o) dpi(ADD, r, (int)(m & 15), x->o); else mov(r, (int)(m & 15));
    }
}
static int g_set(int i, int r) { ld(i, r); v[i].c = v[i].b == MEM ? (signed char)v[i].o : NOC; v[i].b = (signed char)r; v[i].o = 0; v[i].s = 0; return r; }
static int owned(int i) { return v[i].b >= 0 && v[i].b != IX && uses(v[i].b) == 1; }
NI static int rv(int i) { return PLAIN(v[i]) ? v[i].b : g_set(i, owned(i) ? v[i].b : getr()); }      /* in a register */
static int own(int i) { int r = owned(i) ? rv(i) : g_set(i, getr()); v[i].c = NOC; return r; }               /* and in no other item */
NI static void uncc(void) {
    int i, r; uint32_t c;
    for (i = 0; i < vn; i++) if (v[i].b == CC) {
        r = getr(); c = (uint32_t)v[i].o;
        lay(c << 28 | 0x03E00000u | (uint32_t)r << 12); lay((c ^ 1) << 28 | 0x03A00000u | (uint32_t)r << 12);       /* all ones, or 0 */
        v[i].b = (signed char)r; v[i].o = 0; v[i].s = 0; v[i].c = NOC;
    }
}
static void st(int i, int c) {                        /* item i into cell c; what waits in it read first */
    int j;
    for (j = 0; j < vn; j++) if (j != i && v[j].b == MEM && v[j].o == c) rv(j);
    if ((v[i].b == MEM && v[i].o == c) || (PLAIN(v[i]) && v[i].c == c)) return;
    for (j = 0; j < vn; j++) if (v[j].c == c) v[j].c = NOC;
    if (PLAIN(v[i])) j = v[i].b; else ld(i, j = AX);
    ldst(STR, j, SPR, 0, c * W);
}
static void know(int n) {
    while (vn < n) { memmove(v + 1, v, sizeof v - sizeof v[0]); v[0].b = MEM; v[0].o = vm++; v[0].s = 0; v[0].c = NOC; vn++; }
}
static void room(void) { if (vn >= VMAX) uncc(); while (vn >= VMAX) { st(0, vm - 1); vm--; vn--; memmove(v, v + 1, sizeof v - sizeof v[0]); } }
#define T (v[vn - 1])
#define S2 (v[vn - 2])
static void top(int b, cell o) { T.b = (signed char)b; T.s = 0; T.o = o; T.c = NOC; }
static void push(int b, cell o) { room(); vn++; top(b, o); }
static void canon(void) { vn = 1; vm = 0; top(TOS, 0); }
static void flush(void) {                             /* the stack as the joins have it; the flags kept, but for a condition's own */
    int i, d;
    know(1); uncc();
    for (i = 0; i < vn - 1; i++) st(i, vm - 1 - i);
    d = vm - vn + 1;
    if (d < 0) { bump(SPR, d * W); if (T.b == MEM) T.o -= d; }
    ld(vn - 1, TOS);
    if (d > 0) bump(SPR, d * W);
    canon();
}
static void swapv(void) { struct g_item t; know(2); t = T; T = S2; S2 = t; }
static int res(void) { return owned(vn - 1) && (T.b == TOS || uses(TOS)) ? T.b : getr(); }      /* where what is made of the top goes: TOS if it is free */
static void addoff(cell n) { know(1); uncc(); if (T.b == MEM) rv(vn - 1); T.o += n; }
static void alu(int op) {                             /* the second item and the top, both gone, the result there */
    int a, b, d; cell o = 0;
    know(2); uncc();
    if (op != SUB && S2.b == NUM) swapv();
    if (T.b == NUM) {
        o = T.o; vn--;
        if (op == ADD || op == SUB) { addoff(op == ADD ? o : -o); return; }
        a = rv(vn - 1); d = res(); dpi(op, d, a, o); top(d, 0); return;
    }
    if (S2.b == NUM) { o = S2.o; swapv(); vn--; a = rv(vn - 1); d = res(); dpi(RSB, d, a, o); top(d, 0); return; }
    if (T.b == MEM) rv(vn - 1);
    if (S2.b == MEM) rv(vn - 2);
    if (op == ADD || op == SUB) o = op == ADD ? S2.o + T.o : S2.o - T.o;
    else { if (T.o) rv(vn - 1); if (S2.o) rv(vn - 2); }
    if (S2.s) { if (T.s) { cell x = S2.o; S2.o = 0; rv(vn - 2); S2.o = x; } else { swapv(); if (op == SUB) op = RSB; } }      /* the shifted one last */
    a = S2.b; b = T.b;
    d = owned(vn - 2) && (a == TOS || (b != TOS && uses(TOS))) ? a : res();
    dp(op, d, a, (uint32_t)b | T.s); vn--; top(d, o);
}
static void test(int r) {                             /* is r 0: EQ or NE. The flags of the instruction that made it, if that is the last one */
    uint32_t *p = (uint32_t *)(void *)(gp - 4), x = *p, op = x >> 21 & 15;
    if (gp > g_lab && x >> 26 == (uint32_t)AL << 2 && (op < 8 || op > 11) && (x & 0x02000090u) != 0x90 && (x >> 12 & 15) == (uint32_t)r) *p = x | 1u << 20;
    else dpi(CMP, 0, r, 0);
}
static void cmp(int cc) {
    int r;
    know(2);
    if (cc == EQ && T.b == NUM && !T.o && S2.b == CC) { S2.o ^= 1; vn--; return; }        /* 0= of a condition */
    uncc();
    if (S2.b == NUM) { swapv(); cc = cc == LO ? HI : cc >= LT ? LT + GT - cc : cc; }
    r = rv(vn - 2);
    if (T.b == NUM) { if (!T.o && cc == EQ) test(r); else dpi(CMP, 0, r, T.o); } else { if (T.b < 0 || T.o) rv(vn - 1); dp(CMP, 0, r, (uint32_t)T.b | T.s); }
    vn -= 2; push(CC, cc);
}
static int g_flag(void) {                             /* the top as a condition, taken: the one that holds when it is true */
    int c = NE;
    know(1);
    if (T.b == CC) c = (int)T.o; else { uncc(); test(rv(vn - 1)); }
    vn--; flush(); return c;
}
static int adr(int i, cell *o) {                      /* item i as an address */
    if (v[i].b == MEM) rv(i);
    *o = v[i].o; return v[i].b;                       /* a number is NUM, under 0; its shift is in the item */
}
static void fetch(uint32_t op) {
    int b, r; cell o;
    know(1); uncc(); b = adr(vn - 1, &o); r = res(); ldst(op, r, b, T.s, o); top(r, 0);
}
static void store(uint32_t op) {
    int b, r; cell o;
    know(2); uncc(); b = adr(vn - 1, &o);
    if (S2.b == NUM) ldi(r = AX, S2.o); else r = rv(vn - 2);
    ldst(op, r, b, T.s, o); vn -= 2;
}
static void shift(int k) {                            /* 0 left, 1 right; a count's low byte, as the processor takes one from a register */
    int r, d; uint32_t n;
    know(2); uncc();
    if (T.b == NUM) {
        n = (uint32_t)T.o & 255; vn--;
        if (n > 31) { top(NUM, 0); return; }
        if (T.b == NUM) { T.o = (cell)(k ? (ucell)T.o >> n : (ucell)T.o << n); return; }
        if (!n) return;
        if (T.b == MEM || (k && (T.o || T.s)) || (T.s & 0x60) || (T.s >> 7) + n > 31) rv(vn - 1);
        T.o = (cell)((ucell)T.o << n); T.s = (unsigned short)(((T.s >> 7) + n) << 7 | (uint32_t)k << 5); T.c = NOC; return;
    }
    n = (uint32_t)rv(vn - 1); r = rv(vn - 2); d = owned(vn - 2) ? r : res();
    dp(MOV, d, 0, n << 8 | (uint32_t)k << 5 | 0x10 | (uint32_t)r); vn--; top(d, 0);
}
static void noix(void) { int i; for (i = 0; i < vn; i++) if (v[i].b == IX) own(i); }
static void unloop(void) { noix(); lay(0xE8B00000u | (uint32_t)RPR << 16 | LOOPREGS); }
static void pend(int s) {                             /* what waited, now that s follows it */
    int p = g_pend, a, b, d;
    g_pend = 0;
    if (p == S_NEGATE) { know(1); uncc(); a = rv(vn - 1); d = res(); dpi(RSB, d, a, 0); top(d, 0); }
    if (p != S_UMSTAR) return;
    know(2); uncc(); b = rv(vn - 1); a = rv(vn - 2);
    if (s == S_DROP) {                                /* the high cell not wanted: MUL */
        d = owned(vn - 2) ? a : res(); lay(0xE0000090u | (uint32_t)d << 16 | (uint32_t)b << 8 | (uint32_t)a);
        vn--; top(d, 0); push(NUM, 0); return;
    }
    vn -= 2; d = getr(); push(d, 0); p = getr();
    lay(0xE0800090u | (uint32_t)p << 16 | (uint32_t)d << 12 | (uint32_t)b << 8 | (uint32_t)a); push(p, 0);
}
static void rel(uint32_t op, const UNS8 *to) { lay(op | ((uint32_t)(to - (gp + 8)) >> 2 & 0xFFFFFFu)); }
/* the fixed pieces: C to native and back; EXECUTE, and a call of a word that may not be native; the interpreter's sentinel; ABORT"; UM/MOD; FILL */
extern const UNS8 g_leave[], g_exec[], g_callx[], g_resume[], g_ummod[], g_fill[];
spn_st g_enter(cell *sp, cell tos, const void *code);
HELPER spn_st jit_ummod(cell *sp, cell tos) {
    ucell d = (ucell)tos, hi = (ucell)sp[0], lo = (ucell)sp[1], q;
    if (!d) jit_throw0(sp, tos);
    if (hi) { uint64_t u = (uint64_t)hi << 32 | lo; q = (ucell)(u / d); sp[1] = (cell)(u % d); }
    else { q = lo / d; sp[1] = (cell)(lo - q * d); }
    return SPN_ST(sp + 1, (cell)q);
}
HELPER spn_st jit_fill(cell *sp, cell tos) {
    if (sp[0] > 0) memset((void *)sp[1], (int)tos, (size_t)sp[0]);
    return SPN_ST(sp + 3, sp[2]);
}
#define STR_(x) #x
#define STR1(x) STR_(x)
#define FUN(n) ".globl " #n "\n.type " #n ",%function\n" #n ":\n"
#define SYM(r, s) "movw " #r ",#:lower16:" #s "\nmovt " #r ",#:upper16:" #s "\n"
__asm__(".text\n.arm\n.align 2\n"
FUN(g_enter) "push {r3-r11,lr}\n" SYM(r12, g_base) "ldr r10,[r12]\n" SYM(r12, jit_rp) "ldr r4,[r12]\nblx r2\n" SYM(r12, jit_rp) "str r4,[r12]\npop {r3-r11,pc}\n"
FUN(g_exec) "mov r2,r1\nldr r1,[r0],#4\n"             /* the token on top */
FUN(g_callx) "ldrb r12,[r2]\ncmp r12,#" STR1(JIT_CODE) "\nbne 1f\nldr r12,[r2,#1]\ncmp r12,#1\nble 5f\n" SYM(r3, g_code) "add r12,r12,r3\nbx r12\n"   /* native at once where the header says so */
"1: and r12,r2,#63\nadd r12,r12,r12,lsl #1\n" SYM(r3, jit_ic) "add r3,r3,r12,lsl #2\n"
"ldr r12,[r3]\ncmp r12,r2\nbne 5f\nldr r7,[r2,#1]\nldr r12,[r3,#4]\ncmp r12,r7\nbne 5f\nldr r12,[r3,#8]\nbx r12\n"
"5:\n" SYM(r12, jit_exec)
"6:\n" SYM(r9, jit_rp) "str r4,[r9]\nmov r8,lr\nmov r7,sp\nbic sp,sp,#7\nblx r12\nmov sp,r7\nldr r4,[r9]\nmov lr,r8\nbx lr\n"   /* C's stack stands at a multiple of 8 */
FUN(g_leave) SYM(r12, jit_leave) "b 6b\n"
FUN(g_resume) SYM(r12, jit_resume0) "b 6b\n"
FUN(g_ummod) SYM(r12, jit_ummod) "b 6b\n"
FUN(g_fill) SYM(r12, jit_fill) "b 6b\n");
/* a jump between a word's operations: back known, on patched as its target is laid - till then it holds the one that waits before it */
static int g_out(int t);
static void jump(int cc, int t) {
    uint32_t *q = &g_o[t].nat, op = (uint32_t)(cc < 0 ? AL : cc) << 28 | 0x0A000000u, here = (uint32_t)(gp - jit_mem);
    g_spi = 0;                                        /* what is laid is on both paths now */
    if (g_out(t)) { lay((op & 0xF0000000u) | (g_leaf ? 0x012FFF1Eu : 0x049DF004u)); return; }       /* there is EXIT: leave from here */
    if (t <= g_i) { rel(op, jit_mem + *q); return; }
    lay(op | *q); *q = here;
}
static void G_PATCH(uint32_t f, uint32_t here) { uint32_t *p = (uint32_t *)(void *)(jit_mem + f); *p = (*p & 0xFF000000u) | ((here - f - 8) >> 2 & 0xFFFFFFu); }
#define G_WAIT(x) ((x) & 0xFFFFFFu)
#define G_PAD(k) while ((ucell)gp & (JITHEAD - 1)) lay(0xE1A00000u)
static void call(const UNS8 *to, int op) {            /* op: 0xE9 the word's last act, 0xE8 not (x86's, jitgen.c) */
    flush();
    if (op == 0xE9) { if (!g_leaf) lay(0xE49DE004u); rel(0xEA000000u, to); g_dead = 1; }
    else { rel(0xEB000000u, to); G_LAND(); }
}
static void prim(int s, cell k, int t) {
    int r;
    if (g_pend == S_NEGATE && s == S_PLUS) { g_pend = 0; alu(SUB); return; }
    if (g_pend) pend(s);
    switch (s) {
    case S_LIT: push(NUM, k); break;
    case S_DUP: know(1); uncc(); if (T.b == MEM) rv(vn - 1); { int x = T.s; push(T.b, T.o); T.s = (unsigned short)x; } break;
    case S_OVER: know(2); uncc(); if (S2.b == MEM) rv(vn - 2); { int x = S2.s; push(S2.b, S2.o); T.s = (unsigned short)x; } break;
    case S_DROP: know(1); vn--; break;
    case S_SWAP: swapv(); break;
    case S_ROT: { struct g_item x; know(3); x = v[vn - 3]; v[vn - 3] = S2; S2 = T; T = x; } break;
    case S_PLUS: alu(ADD); break;
    case S_OR: alu(ORR); break;
    case S_AND: alu(AND); break;
    case S_XOR: alu(EOR); break;
    case S_ADDI: addoff(k); break;
    case S_EQ: cmp(EQ); break;
    case S_GT: cmp(GT); break;
    case S_LT: cmp(LT); break;
    case S_ULT: cmp(LO); break;
    case S_NEGATE: case S_UMSTAR: g_pend = s; break;
    case S_FETCH: fetch(LDR); break;
    case S_CFETCH: fetch(LDRB); break;
    case S_STORE: store(STR); break;
    case S_CSTORE: store(STRB); break;
    case S_LSHIFT: shift(0); break;
    case S_RSHIFT: shift(1); break;
    case S_ALIGNED: addoff(W - 1); push(NUM, -W); alu(AND); break;
    case S_TOR: know(1); uncc(); if (T.b == NUM) ldi(r = AX, T.o); else r = rv(vn - 1);
        ldst(STR, r, RPR, 0, -W); bump(RPR, -W); vn--; break;
    case S_FROMR: case S_RFETCH: case S_J: uncc(); room(); r = getr();
        ldst(LDR, r, RPR, 0, 0); if (s == S_FROMR) bump(RPR, W); push(r, 0); break;
    case S_I: uncc(); push(IX, 0); break;
    case S_DO: case S_QDO: know(2); uncc(); noix();
        lay(0xE9200000u | (uint32_t)RPR << 16 | LOOPREGS); ld(vn - 1, IX); ld(vn - 2, LIM); vn -= 2;
        if (s == S_QDO) { flush(); dp(CMP, 0, IX, LIM); lay(0x08B00000u | (uint32_t)RPR << 16 | LOOPREGS); jump(EQ, t); }
        break;
    case S_LOOP: flush(); dpi(ADD, IX, IX, 1); dp(CMP, 0, IX, LIM); jump(NE, t); unloop(); break;
    case S_PLOOP: know(1); uncc(); r = T.b == NUM && T.o && (enc((ucell)T.o) & enc(-(ucell)T.o)) >= 0; k = T.o;
        if (!r) { ld(vn - 1, DX); g_dxk = 0; }
        vn--; flush();
        if (r) {                                      /* by a number: past the limit if what is past it is less than the step */
            dpi(ADD, IX, IX, k); dp(SUB, AX, IX, LIM); dpi(CMP, 0, AX, k); jump(k > 0 ? HS : LO, t);
        } else {                                      /* index less limit, the sign turned: it overflows as it crosses */
            dp(SUB, AX, IX, LIM); dpi(EOR, AX, AX, (cell)0x80000000u); dp(ADD, IX, IX, DX); dp(ADDS, AX, AX, DX); jump(VC, t);
        }
        unloop(); break;
    case S_UNLOOP: uncc(); unloop(); break;
    case S_LEAVE: flush(); unloop(); /* on */
    case S_BRANCH: flush(); jump(-1, t); g_dead = 1; break;
    case S_0BRANCH: if (vn && T.b == NUM) { k = T.o; vn--; flush(); if (!k) { jump(-1, t); g_dead = 1; } break; }
        r = g_flag(); jump(r ^ 1, t); break;
    case S_EXIT: flush(); lay(g_leaf ? 0xE12FFF1Eu : 0xE49DF004u); g_dead = 1; break;
    case S_UMMOD: call(g_ummod, 0xE8); break;
    case S_DPLUS: { int a, b, c, d;
        know(4); uncc(); b = rv(vn - 2); d = rv(vn - 1); a = rv(vn - 4); c = rv(vn - 3);
        r = owned(vn - 4) ? a : getr(); dp(ADDS, r, a, (uint32_t)b); v[vn - 4].b = (signed char)r; v[vn - 4].c = NOC;
        r = owned(vn - 3) ? c : getr(); dp(ADC, r, c, (uint32_t)d); vn -= 2; top(r, 0); } break;
    case S_SPFETCH: flush(); ldst(STR, TOS, SPR, 0, -W); bump(SPR, -W); mov(TOS, SPR); break;
    case S_FILL: call(g_fill, 0xE8); break;
    case S_EXECUTE: call(g_exec, 0xE8); break;
    case S_CALLX: flush(); ldi(R2, k); call(g_callx, 0xE8); break;
    case S_ABORTQ: r = g_flag(); { UNS8 *p = gp, *q; gp += 4; ldi(R2, k); rel(0xEA000000u, g_resume);
        q = gp; gp = p; rel((uint32_t)(r ^ 1) << 28 | 0x0A000000u, q); gp = q; } break;
    default: g_dead = -1;
    }
}
static int jit_init(void) {
    if (!jit_sentinel[0]) {
        g_base = (ucell)jit_cbase + BASE_AT;
        if (mprotect(jit_mem, JIT_MEM, PROT_READ | PROT_WRITE | PROT_EXEC)) return 0;
        gp = jit_mem + 8; rel(0xEA000000u, g_leave);
        jit_sentinel[0] = (UNS8)JIT_CODE; jit_sentinel[1] = 8;
    }
    return 1;
}
static void jit_clean(void) {                         /* what was laid since the last time, seen by the instruction cache */
    static uint32_t done;
    if (done != jit_used) { __builtin___clear_cache((char *)jit_mem + done, (char *)jit_mem + jit_used); done = jit_used; }
}
#define G_CLEAN(depth) do { if (!(depth)) jit_clean(); } while (0)

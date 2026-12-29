/*
 *  jitgen.c - the lazy JIT that makes machine code itself (Iterations 788-789, the gene jitgen), in the place of
 *  jit.c's copied stencils: x86-64 and x86-32, and 32-bit ARM (jitgen-arm.h). The idea is relf's (its forth/jit.4).
 *
 *  A colon word is translated at its first call, whole or not at all, and the words it calls before it. jit_body
 *  reads the bytecode into a list of operations, checks that the return stack balances, lays the short words it
 *  calls in their place (g_inl), then walks the list once and makes code (prim). What the translator knows at any
 *  point is the top of the data stack, up to VMAX items (v[]), each one of
 *    a register plus an offset;  a number;  a cell of the stack in memory, not read yet;  a condition in the flags.
 *  So a DUP is no code, `1+ 1+ @` one load, `= IF` a compare and a jump. Where paths meet - a branch, its target, a
 *  call - the state is always the same (canon): the top in TOS, the rest in memory.
 *
 *  What reads a word is the same for every processor; what makes its code is here for x86, in jitgen-arm.h for ARM.
 *
 *  Registers: SPR the data stack, its cells under the top; RPR the return stack; IX the innermost loop's index - the
 *  outer index and the loop's limit are on the return stack, two cells as the interpreter's; TOS and the pool the
 *  items; AX CX DX for one operation at a time. The engine must be linked below 2 GB (static, or -no-pie): the code
 *  and the fixed pieces reach each other by 32-bit addresses.
 */
#include <stdint.h>
#include <string.h>
#include <sys/mman.h>
#include "spn-abi.h"
enum { J_NEXT, J_JUMP, J_CALL,                  /* the markers: only their addresses matter */
       S_LIT, S_DUP, S_DROP, S_SWAP, S_OVER, S_ROT, S_PLUS, S_ADDI, S_EQ, S_GT, S_LT, S_XOR,
       S_AND, S_NEGATE, S_0BRANCH, S_BRANCH, S_CALL, S_EXIT, S_ADDI32, S_DUP_GTI_BR, S_TOR,
       S_FROMR, S_RFETCH, S_FETCH, S_STORE, S_CFETCH, S_CSTORE, S_OR, S_ULT, S_LSHIFT,
       S_RSHIFT, S_INTERP, S_DO, S_QDO, S_LOOP, S_PLOOP, S_I, S_J, S_UNLOOP, S_LEAVE, S_PICK,
       S_FILL,                                   /* Iteration 108: forth-vm-evolution's own */
       S_DPLUS,                                  /* Iteration 137: the gene jitinl */
       S_UMSTAR, S_UMMOD,                        /* Iteration 472: the gene jitmul */
       S_SPFETCH, S_ALIGNED,                     /* Iteration 484: jitmul's too */
       S_EXECUTE, S_CALLX, S_ABORTQ,             /* Iterations 476, 486, 488: the gene jitexec */
       S_LTI, S_GTI, S_EQI, S_XORI, S_ANDI, S_ORI, S_IPLUS, S_I2FETCH,   /* Iteration 507: the gene jitfuse */
       S_N };                                    /* spn_table's order, the first 44 (45 with jitx) */

struct jit_op { unsigned char ok, n, opnd; signed char k; unsigned char st[5]; };
#define JIT_LITOPND(o) (((o)->opnd >= 1 && (o)->opnd <= 5) || (o)->opnd >= 8)
#define JIT_BROPND(o) ((o)->opnd == 6 || (o)->opnd == 7)
#include "vm-jit-ops.h"
#define JIT_HDR 5
#define JIT_NOPS ((int)(sizeof jit_ops / sizeof jit_ops[0]))
#define T2_ESC  0xFFFE
#define T2_NONE 0xFFFF
#if T2WIDE
#define T2_JONES 128
#define T2_CALL(b) ((b) & 0x40)
#define T2_CALLW(b) ((b) < 0x80 ? 2 : 4)
#define T2_ONEIX(b) ((b) < 64 ? (b) : (b) - 64)
#define T2_WSTEP 2
#else
#define T2_JONES 64
#define T2_CALL(b) ((b) >= 0x40)
#define T2_CALLW(b) ((b) < 0x80 ? 2 : (b) < 0xC0 ? 3 : 4)
#define T2_ONEIX(b) (b)
#define T2_WSTEP 1
#endif
#pragma GCC diagnostic ignored "-Wconstant-conversion"
#pragma GCC diagnostic ignored "-Woverflow"
static const UNS8 jit_one[T2_JONES] = {               /* the low byte is enough: 254 the escape, 253 and 255 none */
#include "vm-tag2-one.h"
};
static const UNS8 jit_esc[256] = {
#include "vm-tag2-esc.h"
};
#define JIT_MEM (1u << 20)           /* the code's room: reserved, touched as used */
#define JIT_MAXOPS 1024              /* a longer word stays bytecode */
#ifndef JITHEAD
#define JITHEAD 0                    /* the gene jithead: a loop's head at a multiple of 16, 32 or 64 bytes - a short loop across a line of the processor's can run at half speed */
#endif
#ifndef JIT_START
#define JIT_START 16                 /* where the first word's code goes: lab/evolve/jit-heads.py moves it, to tell a design from its luck */
#endif
/* a function or a variable the assembly below names: kept, and by its own name, under -flto too */
#if defined(__clang__)
#define ASMREF __attribute__((used))
#else
#define ASMREF __attribute__((used, externally_visible))
#endif
#if defined(__x86_64__)
#define ENTER
#elif defined(__i386__)
#define ENTER __attribute__((regparm(3)))
#endif
#if defined(__arm__)
#define HELPER ASMREF
ASMREF UNS8 g_code[JIT_MEM] __attribute__((aligned(4096)));
#define jit_mem g_code
#else
#define HELPER ASMREF __attribute__((force_align_arg_pointer)) ENTER      /* called from native code */
ASMREF unsigned char *jit_mem;
#endif
static uint32_t jit_used = JIT_START;     /* offsets 0 and 1 mean: not native; 8 is the sentinel's */
static UNS8 jit_sentinel[5];
ASMREF ucell jit_rp;                      /* the return stack where C and native code meet */
static void **jit_tb; static cell *jit_tsp;
static UNS64 jit_rip; static cell jit_ttos;
static UNS64 jit_cbase;
/* EXECUTE of a word without the JIT's header (the kernel's): its native code, by the token's low bits - the token, the
   cell after its first byte (another word may come to stand there: MARKER), the code */
#define JIT_NIC 64
ASMREF ucell jit_ic[JIT_NIC][3];
HELPER spn_st jit_exec(cell *sp, cell tos, cell xt);
static spn_st jit_interp(cell *sp, cell tos, cell body);
HELPER spn_st jit_leave(cell *sp, cell tos);
HELPER spn_st jit_throw0(cell *sp, cell tos) { (void)tos; jit_rip = 0; jit_tsp = sp; __builtin_longjmp(jit_tb, 1); }
HELPER spn_st jit_resume0(cell *sp, cell tos, cell ip) { *--sp = tos; jit_tsp = sp; jit_ttos = -1; jit_rip = (UNS64)ip; __builtin_longjmp(jit_tb, 1); }
static uint32_t jit_ld32(UNS64 a) { uint32_t v_; memcpy(&v_, (const void *)(ucell)a, 4); return v_; }
static void jit_st32(UNS64 a, uint32_t x) { memcpy((void *)(ucell)a, &x, 4); }
/* an operation: where it is; where its code is, an offset in jit_mem - before it is laid the last jump to it that waits, 1 none,
   2 none and a loop's head, 0 nothing jumps to it; its number; the return stack's depth; what I or R@ is really, S_RFETCH or S_I, or RF_NOEXIT, its EXIT
   left out; its operand. A word's operations stand on one stack, those of a word its caller waits for above the caller's: as
   many pages as they take (792: they were an array of 1024 in each call's frame, 24 KB, and where the compiler probes a frame
   every page of it was touched) */
struct g_op { uint32_t at, nat; unsigned short l; signed char d; UNS8 rf; UNS64 x; };
#define RF_NOEXIT 255
#define JIT_OPROOM (4 * JIT_MAXOPS)
static struct g_op g_ops[JIT_OPROOM], *g_o = g_ops;      /* g_o: the word's own */
static int g_i, g_dead;
/* ---- the code maker ---- */
#if defined(__arm__)
#include "jitgen-arm.h"
#else
#if defined(__x86_64__)
#define X64 1
enum { AX, CX, DX, SPR, XSP, RPR, TOS, DI, R8, R9, R10, R11, IX };
#define VMAX 5
static const UNS8 g_pool[] = { TOS, DI, R8, R9, R10, R11 };
#define S32(v) ((cell)(int32_t)(v) == (v))
#else
#define X64 0
enum { AX, CX, DX, SPR, XSP, RPR, TOS, IX };
#define VMAX 2
static const UNS8 g_pool[] = { TOS, CX, DX };
#define S32(v) 1
#endif
#define W ((int)sizeof(cell))
enum { NUM = -1, MEM = -2, CC = -3, NOC = 99 };
struct g_item { signed char b, c; cell o; };          /* b: the register, or a kind; o: offset, number, cell, condition; c: the cell it is in too */
static struct g_item v[VMAX + 2];
static int vn, vm;                                    /* items known; cells of the stack taken into them */
static UNS8 *gp;                                      /* the next byte of code */
static int g_pend;                                    /* UM* or NEGATE, waiting for what follows */

#define NI __attribute__((noinline))
NI static void b1(int x) { *gp++ = (UNS8)x; }
NI static void b4(cell x) { int32_t y = (int32_t)x; memcpy(gp, &y, 4); gp += 4; }
NI static void opc(int op, int r, int b) {
#if X64
    b1(0x48 | (r >> 3 & 1) << 2 | (b >> 3 & 1));
#endif
    if (op > 255) b1(0x0F);
    b1(op);
}
NI static void rr(int op, int r, int m) { opc(op, r, m); b1(0xC0 | (r & 7) << 3 | (m & 7)); }
NI static void rm(int op, int r, int b, cell o) {        /* r and [b+o]; b under 0: [o] */
    int m;
    opc(op, r, b < 0 ? 0 : b);
    if (b < 0) { if (X64) { b1((r & 7) << 3 | 4); b1(0x25); } else b1((r & 7) << 3 | 5); b4(o); return; }
    m = !o && (b & 7) != 5 ? 0 : (int8_t)o == o ? 1 : 2;
    b1(m << 6 | (r & 7) << 3 | (b & 7));
    if ((b & 7) == 4) b1(0x24);
    if (m == 1) b1((int)o); else if (m) b4(o);
}
static void alui(int k, int r, cell n) { int s = (int8_t)n == n; rr(s ? 0x83 : 0x81, k, r); if (s) b1((int)n); else b4(n); }
static void ldi(int r, cell n) {                      /* the flags kept */
#if X64
    if ((ucell)n >> 32) {
        if (S32(n)) { rr(0xC7, 0, r); b4(n); return; }
        b1(0x48 | r >> 3); b1(0xB8 | (r & 7)); memcpy(gp, &n, 8); gp += 8; return;
    }
    if (r > 7) b1(0x41);
#endif
    b1(0xB8 | (r & 7)); b4(n);
}
NI static void mov(int d, int s) { if (d != s) rr(0x8B, d, s); }
static void lea(int d, int b, cell o) { if (o) rm(0x8D, d, b, o); else mov(d, b); }

static int uses(int r) { int i, n = 0; for (i = 0; i < vn; i++) n += v[i].b == r; return n; }
static int getr(void) { const UNS8 *p = g_pool; while (uses(*p)) p++; return *p; }
static void ld(int i, int r) {
    struct g_item *x = &v[i];
    if (x->b == NUM) ldi(r, x->o); else if (x->b == MEM) rm(0x8B, r, SPR, x->o * W); else lea(r, x->b, x->o);
}
static int g_set(int i, int r) { ld(i, r); v[i].c = v[i].b == MEM ? (signed char)v[i].o : NOC; v[i].b = (signed char)r; v[i].o = 0; return r; }
static int owned(int i) { return v[i].b >= 0 && v[i].b != IX && uses(v[i].b) == 1; }
NI static int rv(int i) { return v[i].b >= 0 && !v[i].o ? v[i].b : g_set(i, owned(i) ? v[i].b : getr()); }      /* in a register */
static int own(int i) { int r = owned(i) ? rv(i) : g_set(i, getr()); v[i].c = NOC; return r; }               /* and in no other item */
NI static void uncc(void) {
    int i, r;
    for (i = 0; i < vn; i++) if (v[i].b == CC) {
        b1(0x0F); b1(0x90 | (int)v[i].o); b1(0xC0); r = getr(); rr(0x1B6, r, AX); rr(0xF7, 3, r);
        v[i].b = (signed char)r; v[i].o = 0; v[i].c = NOC;
    }
}
static void st(int i, int c) {                        /* item i into cell c; what waits in it read first */
    int j;
    for (j = 0; j < vn; j++) if (j != i && v[j].b == MEM && v[j].o == c) rv(j);
    if ((v[i].b == MEM && v[i].o == c) || (v[i].b >= 0 && !v[i].o && v[i].c == c)) return;
    for (j = 0; j < vn; j++) if (v[j].c == c) v[j].c = NOC;
    if (v[i].b == NUM && S32(v[i].o)) { rm(0xC7, 0, SPR, c * W); b4(v[i].o); return; }
    if (v[i].b >= 0 && !v[i].o) j = v[i].b; else ld(i, j = AX);
    rm(0x89, j, SPR, c * W);
}
static void know(int n) {
    while (vn < n) { memmove(v + 1, v, sizeof v - sizeof v[0]); v[0].b = MEM; v[0].o = vm++; v[0].c = NOC; vn++; }
}
static void room(void) { if (vn >= VMAX) uncc(); while (vn >= VMAX) { st(0, vm - 1); vm--; vn--; memmove(v, v + 1, sizeof v - sizeof v[0]); } }
static void push(int b, cell o) {
    room();
    v[vn].b = (signed char)b; v[vn].o = o; v[vn++].c = NOC;
}
static void canon(void) { vn = 1; vm = 0; v[0].b = TOS; v[0].o = 0; v[0].c = NOC; }
static void flush(void) {                             /* the stack as the joins have it; the flags kept, but for a condition's own */
    int i;
    know(1); uncc();
    for (i = 0; i < vn - 1; i++) st(i, vm - 1 - i);
    ld(vn - 1, TOS); lea(SPR, SPR, (vm - vn + 1) * W); canon();
}
#define T (v[vn - 1])
#define S2 (v[vn - 2])
static void swapv(void) { struct g_item t; know(2); t = T; T = S2; S2 = t; }
static int isnum(int i) { return v[i].b == NUM && S32(v[i].o); }
static void addoff(cell n) {
    know(1); uncc();
    if (T.b == NUM) { T.o += n; return; }
    if (T.b == MEM) rv(vn - 1);
    if (S32(T.o + n) && S32(n)) { T.o += n; return; }
    ldi(AX, n); rr(3, own(vn - 1), AX);
}
static void alu(int k) {                              /* 0 add 1 or 4 and 5 sub 6 xor: the second item, the top gone */
    int a, r;
    know(2); uncc();
    if (k != 5 && v[vn - 2].b == NUM) swapv();
    if (isnum(vn - 1)) { cell n = T.o; vn--; if (!k) addoff(n); else if (k == 5) addoff(-n); else alui(k, own(vn - 1), n); return; }
    if (k != 5 && !owned(vn - 2) && owned(vn - 1)) swapv();
    a = k << 3 | 3;
    if (T.b == MEM) { cell o = T.o; r = own(vn - 2); if (T.b == MEM) { rm(a, r, SPR, o * W); vn--; return; } }
    k = rv(vn - 1); r = own(vn - 2); rr(a, r, k); vn--;
}
static void cmp(int cc) {
    int r;
    know(2);
    if (cc == 4 && T.b == NUM && !T.o && S2.b == CC) { S2.o ^= 1; vn--; return; }        /* 0= of a condition */
    uncc();
    if (S2.b == NUM) { swapv(); cc = "\0\0\7\0\4\5\0\2\0\0\0\0\17\0\0\14"[cc]; }           /* b a, e, l g */
    r = rv(vn - 2);
    if (isnum(vn - 1)) { if (T.o) alui(7, r, T.o); else rr(0x85, r, r); }
    else if (T.b == MEM) rm(0x3B, r, SPR, T.o * W); else rr(0x3B, r, rv(vn - 1));
    vn -= 2; push(CC, cc);
}
static int g_flag(void) {                             /* the top as a condition, taken: the one that holds when it is true */
    int c = 5;
    know(1);
    if (T.b == CC) c = (int)T.o; else { uncc(); c = rv(vn - 1); rr(0x85, c, c); c = 5; }
    vn--; flush(); return c;
}
static int adr(int i, cell *o) {                      /* item i as an address */
    if (isnum(i)) { *o = v[i].o; return -1; }
    if (v[i].b < 0) rv(i);
    *o = v[i].o; return v[i].b;
}
static void fetch(int op) {
    int b, r; cell o;
    know(1); uncc(); b = adr(vn - 1, &o); r = owned(vn - 1) ? T.b : getr();
    rm(op, r, b, o); T.b = (signed char)r; T.o = 0; T.c = NOC;
}
static void store(int op) {
    int b, r; cell o;
    know(2); uncc(); b = adr(vn - 1, &o);
    if (op == 0x89 && isnum(vn - 2)) { rm(0xC7, 0, b, o); b4(S2.o); vn -= 2; return; }
    if (op == 0x88 && isnum(vn - 2)) { rm(0xC6, 0, b, o); b1((int)S2.o); vn -= 2; return; }
    if (op == 0x88 && !X64) { ld(vn - 2, AX); r = AX; } else r = rv(vn - 2);
    rm(op, r, b, o); vn -= 2;
}
static void shift(int k) {
    know(2); uncc();
    if (T.b == NUM) { cell n = T.o & (8 * W - 1); vn--; if (T.b == NUM) { T.o = k == 4 ? (cell)((ucell)T.o << n) : (cell)((ucell)T.o >> n); return; } if (n) { rr(0xC1, k, own(vn - 1)); b1((int)n); } return; }
    if (!X64) { flush(); know(2); }
    ld(vn - 1, CX); vn--; rr(0xD3, k, own(vn - 1));
}
static void noix(void) { int i; for (i = 0; i < vn; i++) if (v[i].b == IX) own(i); }
static void unloop(void) { noix(); rm(0x8B, IX, RPR, 0); lea(RPR, RPR, 2 * W); }
static void pend(int s) {                             /* what waited, now that s follows it */
    int p = g_pend, r;
    g_pend = 0;
    if (p == S_NEGATE) { know(1); uncc(); rr(0xF7, 3, own(vn - 1)); }
    if (p != S_UMSTAR) return;
    know(2); uncc();
    if (s == S_DROP) {
        if (S2.b == NUM) swapv();
        if (isnum(vn - 1)) { cell n = T.o; vn--; p = rv(vn - 1); r = owned(vn - 1) ? p : getr(); rr(0x69, r, p); b4(n); T.b = (signed char)r; T.c = NOC; }
        else { p = rv(vn - 1); r = own(vn - 2); rr(0x1AF, r, p); vn--; }
        push(NUM, 0); return;                         /* the high cell, about to go */
    }
    if (!X64) { flush(); know(2); }
    p = rv(vn - 1); ld(vn - 2, AX); rr(0xF7, 4, p); vn -= 2;
    r = getr(); mov(r, AX); push(r, 0); r = getr(); mov(r, DX); push(r, 0);
}
static void rel(int op, const UNS8 *to) { b1(op); b4((cell)(to - (gp + 4))); }
/* the fixed pieces: C to native and back; EXECUTE, and a call of a word that may not be native; the interpreter's sentinel; ABORT"; UM/MOD; FILL */
extern const UNS8 g_leave[], g_exec[], g_callx[], g_resume[], g_ummod[], g_fill[];
spn_st ENTER g_enter(cell *sp, cell tos, const void *code);
#define STR_(x) #x
#define STR(x) STR_(x)
#define G_NAMES ".globl g_enter,g_exec,g_callx,g_leave,g_resume,g_ummod,g_fill\n"
#if X64
__asm__(".text\n" G_NAMES
"g_enter: push %rbx; push %rbp; push %r12; mov %rdi,%rbx; mov jit_rp(%rip),%rbp; call *%rdx\n"
"mov %rbp,jit_rp(%rip); mov %rbx,%rax; mov %rsi,%rdx; pop %r12; pop %rbp; pop %rbx; ret\n"
"g_exec: mov %rsi,%rdx; mov (%rbx),%rsi; add $8,%rbx\n"                       /* the token on top */
"g_callx: cmpb $" STR(JIT_CODE) ",(%rdx); jne 1f; movslq 1(%rdx),%rax; cmp $1,%eax; jle 5f; add jit_mem(%rip),%rax; jmp *%rax\n"   /* native at once where the header says so */
"1: mov %edx,%eax; and $63,%eax; lea (%rax,%rax,2),%eax; lea jit_ic(,%rax,8),%rax\n"
"cmp %rdx,(%rax); jne 5f; mov 1(%rdx),%rcx; cmp %rcx,8(%rax); jne 5f; jmp *16(%rax)\n"
"5: mov $jit_exec,%eax\n"
"g_c: mov %rbp,jit_rp(%rip); mov %rbx,%rdi; call *%rax; mov %rax,%rbx; mov %rdx,%rsi; mov jit_rp(%rip),%rbp; ret\n"
"g_leave: mov $jit_leave,%eax; jmp g_c\n"
"g_resume: mov $jit_resume0,%eax; jmp g_c\n"
"2: mov $jit_throw0,%eax; jmp g_c\n"
"g_ummod: test %rcx,%rcx; jz 2b; cmp %rcx,%rdx; jb 3f; push %rax; mov %rdx,%rax; xor %edx,%edx; div %rcx; pop %rax; 3: div %rcx; ret\n"
"g_fill: mov 8(%rbx),%rdi; mov (%rbx),%rcx; mov %esi,%eax; mov 16(%rbx),%rsi; add $24,%rbx; test %rcx,%rcx; jle 4f; rep stosb; 4: ret\n");
#else
__asm__(".text\n" G_NAMES
"g_enter: push %ebx; push %ebp; push %esi; push %edi; mov %eax,%ebx; mov %edx,%esi; mov jit_rp,%ebp; call *%ecx\n"
"mov %ebp,jit_rp; mov %ebx,%eax; mov %esi,%edx; pop %edi; pop %esi; pop %ebp; pop %ebx; ret\n"
"g_exec: mov %esi,%edx; mov (%ebx),%esi; add $4,%ebx\n"
"g_callx: cmpb $" STR(JIT_CODE) ",(%edx); jne 1f; mov 1(%edx),%eax; cmp $1,%eax; jle 5f; add jit_mem,%eax; jmp *%eax\n"
"1: mov %edx,%eax; and $63,%eax; lea (%eax,%eax,2),%eax; lea jit_ic(,%eax,4),%eax\n"
"cmp %edx,(%eax); jne 5f; mov 1(%edx),%ecx; cmp %ecx,4(%eax); jne 5f; jmp *8(%eax)\n"
"5: mov $jit_exec,%eax\n"
"g_c: mov %ebp,jit_rp; mov %edx,%ecx; mov %esi,%edx; xchg %ebx,%eax; call *%ebx; mov %eax,%ebx; mov %edx,%esi; mov jit_rp,%ebp; ret\n"
"g_leave: mov $jit_leave,%eax; jmp g_c\n"
"g_resume: mov $jit_resume0,%eax; jmp g_c\n"
"2: mov $jit_throw0,%eax; jmp g_c\n"
"g_ummod: test %ecx,%ecx; jz 2b; cmp %ecx,%edx; jb 3f; push %eax; mov %edx,%eax; xor %edx,%edx; div %ecx; pop %eax; 3: div %ecx; ret\n"
"g_fill: push %edi; mov 4(%ebx),%edi; mov (%ebx),%ecx; mov %esi,%eax; mov 8(%ebx),%esi; add $12,%ebx; test %ecx,%ecx; jle 4f; rep stosb; 4: pop %edi; ret\n");
#endif
/* a jump between a word's operations: back known, on patched as its target is laid - till then it holds the one that waits before it */
static void jump(int cc, int t) {
    uint32_t *q = &g_o[t].nat; cell e = (cell)*q; int back = t <= g_i;
    if (back) { e -= (cell)(gp - jit_mem) + 2; if (e >= -128) { b1(cc < 0 ? 0xEB : 0x70 | cc); b1((int)e); return; } }
    if (cc < 0) b1(0xE9); else { b1(0x0F); b1(0x80 | cc); }
    if (back) e -= cc < 0 ? 3 : 4; else *q = (uint32_t)(gp - jit_mem);
    b4(e);
}
static void call(const UNS8 *to, int op) { flush(); rel(op, to); canon(); if (op == 0xE9) g_dead = 1; }
static void prim(int s, cell k, int t) {
    int r;
    if (g_pend == S_NEGATE && s == S_PLUS) { g_pend = 0; alu(5); return; }
    if (g_pend) pend(s);
    switch (s) {
    case S_LIT: push(NUM, k); break;
    case S_DUP: know(1); uncc(); if (T.b == MEM || (T.b == NUM && !S32(T.o))) rv(vn - 1); push(T.b, T.o); break;
    case S_OVER: know(2); uncc(); if (S2.b == MEM) rv(vn - 2); push(S2.b, S2.o); break;
    case S_DROP: know(1); vn--; break;
    case S_SWAP: swapv(); break;
    case S_ROT: { struct g_item x; know(3); x = v[vn - 3]; v[vn - 3] = S2; S2 = T; T = x; } break;
    case S_PLUS: alu(0); break;
    case S_OR: alu(1); break;
    case S_AND: alu(4); break;
    case S_XOR: alu(6); break;
    case S_ADDI: addoff(k); break;
    case S_EQ: cmp(4); break;
    case S_GT: cmp(15); break;
    case S_LT: cmp(12); break;
    case S_ULT: cmp(2); break;
    case S_NEGATE: case S_UMSTAR: g_pend = s; break;
    case S_FETCH: fetch(0x8B); break;
    case S_CFETCH: fetch(0x1B6); break;
    case S_STORE: store(0x89); break;
    case S_CSTORE: store(0x88); break;
    case S_LSHIFT: shift(4); break;
    case S_RSHIFT: shift(5); break;
    case S_ALIGNED: addoff(W - 1); alui(4, own(vn - 1), -W); break;
    case S_TOR: know(1); uncc(); if (T.b == NUM && S32(T.o)) { lea(RPR, RPR, -W); rm(0xC7, 0, RPR, 0); b4(T.o); }
        else { r = rv(vn - 1); lea(RPR, RPR, -W); rm(0x89, r, RPR, 0); } vn--; break;
    case S_FROMR: case S_RFETCH: case S_J: uncc(); room(); r = getr();
        rm(0x8B, r, RPR, 0); if (s == S_FROMR) lea(RPR, RPR, W); push(r, 0); break;
    case S_I: uncc(); push(IX, 0); break;
    case S_DO: case S_QDO: if (!X64) flush();
        know(2); uncc(); ld(vn - 1, DX); ld(vn - 2, CX); vn -= 2; noix();
        if (s == S_QDO) { flush(); rr(0x3B, CX, DX); jump(4, t); }
        lea(RPR, RPR, -2 * W); rm(0x89, IX, RPR, 0); rm(0x89, CX, RPR, W); mov(IX, DX); break;
    case S_LOOP: flush(); rr(0xFF, 0, IX); rm(0x3B, IX, RPR, W); jump(5, t); unloop(); break;
    case S_PLOOP: know(1); uncc(); r = isnum(vn - 1); k = T.o; if (!r) { if (!X64) flush(); ld(vn - 1, DX); } vn--; flush();
        mov(AX, IX); rm(0x2B, AX, RPR, W); rr(0x1BA, 7, AX); b1(8 * W - 1);     /* index less limit, the sign turned: it overflows as it crosses */
        if (r) { alui(0, IX, k); alui(0, AX, k); } else { rr(3, IX, DX); rr(3, AX, DX); }
        jump(1, t); unloop(); break;
    case S_UNLOOP: uncc(); unloop(); break;
    case S_LEAVE: flush(); unloop(); /* on */
    case S_BRANCH: flush(); jump(-1, t); g_dead = 1; break;
    case S_0BRANCH: if (vn && T.b == NUM) { k = T.o; vn--; flush(); if (!k) { jump(-1, t); g_dead = 1; } break; }
        r = g_flag(); jump(r ^ 1, t); break;
    case S_EXIT: flush(); b1(0xC3); g_dead = 1; break;
    case S_UMMOD: if (!X64) flush(); know(3); uncc(); ld(vn - 1, CX); ld(vn - 2, DX); ld(vn - 3, AX); vn -= 3; rel(0xE8, g_ummod);
        r = getr(); mov(r, DX); push(r, 0); r = getr(); mov(r, AX); push(r, 0); break;
    case S_DPLUS: flush(); rm(0x8B, AX, SPR, 0); rm(1, AX, SPR, 2 * W); rm(0x13, TOS, SPR, W); lea(SPR, SPR, 2 * W); break;
    case S_SPFETCH: flush(); lea(SPR, SPR, -W); rm(0x89, TOS, SPR, 0); mov(TOS, SPR); break;
    case S_FILL: call(g_fill, 0xE8); break;
    case S_EXECUTE: call(g_exec, 0xE8); break;
    case S_CALLX: flush(); ldi(DX, k); call(g_callx, 0xE8); break;
    case S_ABORTQ: r = g_flag(); { UNS8 *p; b1(0x70 | (r ^ 1)); p = gp++; ldi(DX, k); rel(0xE8, g_resume); *p = (UNS8)(gp - p - 1); } break;
    default: g_dead = -1;
    }
}

#ifndef MAP_32BIT
#define MAP_32BIT 0x40
#endif
static int jit_init(void) {                           /* the code within a call's reach of the fixed pieces */
    if (!jit_mem) {
        void *m = mmap(0, JIT_MEM, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANONYMOUS | (X64 ? MAP_32BIT : 0), -1, 0);
        if (m == MAP_FAILED) return 0;
        jit_mem = gp = m; gp += 8; rel(0xE9, g_leave);
        jit_sentinel[0] = (UNS8)JIT_CODE; jit_sentinel[1] = 8;
    }
    return 1;
}
#define G_PAD(k) for (k = (int)(-(ucell)gp & (JITHEAD - 1)); k--; ) b1(k & 3 ? 0x66 : 0x90)       /* NOOPs of up to four bytes */
#define G_PATCH(f, here) jit_st32((UNS64)(ucell)(jit_mem + (f)), (here) - (f) - 4)      /* the jump at f, which waited, lands here */
#define G_WAIT(x) (x)
#define G_LAND()
#define G_CLEAN(depth)
#endif
#define g_in(f, sp, tos) g_enter(sp, tos, jit_mem + (f))
static int jit_call(uint32_t f, cell *sp, cell tos, spn_st *r) {
    void *tb[5]; void **prev = jit_tb; jit_tb = tb;
    if (__builtin_setjmp(tb)) { jit_tb = prev; return 1; }
    *r = g_in(f, sp, tos);
    jit_tb = prev; return 0;
}
/* a word that stays bytecode: the call that reached its header, if it is one, goes past it from now on */
static void jit_repoint(UNS64 w, UNS64 ra) {
    UNS64 t = w + JIT_HDR - jit_cbase, x;
    int wd, i;
    for (wd = 2; wd <= 4; wd += T2_WSTEP) {
        UNS64 a = ra - (UNS64)wd;
        UNS8 b = BYTE(a);
        if ((b >> 6) != wd - 1) continue;
        for (x = b & 0x3F, i = 1; i < wd; i++) x = x << 8 | BYTE(a + i);
        if (jit_cbase + x != w) continue;
        if (t >> (8 * wd - 2)) return;
        BYTE(a) = (UNS8)((b & 0xC0) | (t >> (8 * (wd - 1))));
        for (i = 1; i < wd; i++) BYTE(a + i) = (UNS8)(t >> (8 * (wd - 1 - i)));
        return;
    }
}
/* the operation at *ap: its number - 0xFFFF a call, *x where to; -1 one the translator has not; *x the operand; *ap past it */
#define O_CALL 0xFFFF
#define O_NAT 0xFFFE
#define O_LIT 0xFFFD
static int g_dec(UNS64 *ap, UNS64 *x) {
    UNS64 a = *ap; UNS8 b = BYTE(a); unsigned L; int i;
    if (T2_CALL(b)) {
        int wd = T2_CALLW(b); UNS64 t = b & 0x3F;
        for (i = 1; i < wd; i++) t = t << 8 | BYTE(a + i);
        *x = jit_cbase + t; *ap = a + (UNS64)wd; return O_CALL;
    }
    L = jit_one[T2_ONEIX(b)]; a++;
    if (L == (UNS8)T2_ESC) { L = jit_esc[BYTE(a)]; a++; }
    if (L >= (unsigned)JIT_NOPS || !jit_ops[L].ok) { *ap = a; return -1; }
    switch (jit_ops[L].opnd) {
    case 0: *x = (UNS64)(INT64)jit_ops[L].k; break;
    case 1: *x = BYTE(a); a += 1; break;
    case 2: *x = LD16(a); a += 2; break;
    case 3: *x = (UNS64)(INT64)(int32_t)jit_ld32(a); a += 4; break;
    case 4: *x = (UNS64)jit_ld32(a) | (UNS64)jit_ld32(a + 4) << 32; a += 8; break;
    case 5: *x = (UNS64)(INT64)(int8_t)BYTE(a); a += 1; break;
    case 6: *x = a + (UNS64)(INT64)(int8_t)BYTE(a); a += 1; break;
    case 7: *x = a + (UNS64)(INT64)(int16_t)LD16(a); a += 2; break;
    case 8: *x = jit_cbase + (UNS64)LD16(a); a += 2; break;
    case 9: { UNS64 t = BYTE(a); if (t & 0x80) { t = (t & 0x7F) << 16 | (UNS64)BYTE(a + 1) << 8 | BYTE(a + 2); a += 3; } else { t = t << 8 | BYTE(a + 1); a += 2; }
        *x = jit_cbase + t; } break;
    default: *ap = a; return -1;
    }
    *ap = a; return (int)L;
}
static int g_last(int L) { const struct jit_op *o; if (L < 0 || L >= O_LIT) return -1; o = &jit_ops[L]; return o->n ? o->st[o->n - 1] : -1; }
#define ENDS(L) (g_last(L) == S_EXIT)
#define IS1(L, s) (g_last(L) == (s) && jit_ops[L].n == 1)
#define JIT_DEPTH 16                 /* callees translated before their callers, so deep */
/* the image's words, which have no header: their native code, by address and a hash of their bytes - after MARKER
   another word may stand where one stood. f: the offset, 0 bytecode, 1 being translated, the top bit: not yet */
#define JIT_KN 256
static struct { uint32_t w, f, sig; } jit_k[JIT_KN];
static uint32_t jit_ksig(UNS64 w) {
    UNS64 a = w, far = 0, x, a0; uint32_t h = 2166136261u; int n, L;
    for (n = 0; n < JIT_MAXOPS; n++) {
        a0 = a; L = g_dec(&a, &x);
        if (L >= 0 && L < O_LIT && JIT_BROPND(&jit_ops[L]) && x > far) far = x;
        for (; a0 < a; a0++) h = (h ^ BYTE(a0)) * 16777619u;
        if (L < 0 || (ENDS(L) && a > far)) break;
    }
    return h;
}
static uint32_t *jit_kslot(UNS64 w) {
    unsigned h = (unsigned)((w * 0x9E3779B97F4A7C15ULL) >> 56), n;
    uint32_t sg = jit_ksig(w); int made = 0;
    /* a DOES> child's bytes say where its DOES> code is, not what it is: the top bit of the call DOES> lays (the engine masks it)
       says a child is new - cleared here, once it is in the table */
    if (JIT_DODOES >= 0 && BYTE(w) == (UNS8)JIT_DODOES && BYTE(w + 1) & 0x80) { BYTE(w + 1) &= 0x7F; made = 1; }
    for (n = 0; n < JIT_KN; n++, h = (h + 1) % JIT_KN) {
        if (jit_k[h].w && jit_k[h].w != (uint32_t)w) continue;
        if (!jit_k[h].w || ((jit_k[h].sig != sg || made) && jit_k[h].f != 1)) { jit_k[h].w = (uint32_t)w; jit_k[h].sig = sg; jit_k[h].f = 0x80000000u; }
        return &jit_k[h].f;
    }
    return 0;
}
#define INL 16
/* a short straight word's operations, to be laid in its caller, and those of the short words it calls: op and x from n on; the count, or 0 */
static int g_inl(UNS64 a, unsigned short *op, UNS64 *x, int n, int depth) {
    int L, j, d = 0;
    if (BYTE(a) == JIT_CODE) a += JIT_HDR;
    if (BYTE(a) == JIT_DOVAR) { if (n == INL) return 0; op[n] = O_LIT; x[n] = (a + 5 + CELL_BYTES - 1) & ~(UNS64)(CELL_BYTES - 1); return n + 1; }
    for (; n < INL; n++) {
        L = g_dec(&a, &x[n]);
        if (L == O_CALL) { if (depth > 3 || !(n = g_inl(x[n], op, x, n, depth + 1))) return 0; n--; continue; }
        if (L < 0 || JIT_BROPND(&jit_ops[L])) return 0;
        op[n] = (unsigned short)L;
        for (j = 0; j < jit_ops[L].n; j++) switch (jit_ops[L].st[j]) {
            case S_EXIT: if (d) return 0; if (j) { op[n] |= 0x4000; n++; } return n;
            case S_TOR: d++; break;
            case S_FROMR: if (!d--) return 0; break;
            case S_RFETCH: if (!d) return 0; break;
            case S_DO: case S_I: case S_J: case S_UNLOOP: case S_SPFETCH: case S_EXECUTE: case S_ABORTQ: case S_CALLX: return 0;
        }
    }
    return 0;
}
static int jit_deep;
static uint32_t jit_body(UNS64 w, UNS64 a, UNS64 end, int depth);
/* the word whose JIT code is at w, [code][its length, the top bit set]: translated; the field then its native offset, or 0 */
static uint32_t jit_word(UNS64 w, int depth) {
    uint32_t f, orig = jit_ld32(w + 1);
    if (!depth) jit_deep = 0;
    jit_st32(w + 1, 0);
    f = jit_body(w, w + 5, w + 5 + (orig & 0x7FFFFFFFu), depth);
    if (f) jit_st32(w + 1, f); else if (jit_deep && depth) jit_st32(w + 1, orig);
    G_CLEAN(depth);
    return f;
}
static uint32_t g_find(UNS64 w, int depth) {          /* a word's native offset, translated now if it was not; under 2: none */
    uint32_t f, *k;
    if (BYTE(w) == JIT_CODE) { f = jit_ld32(w + 1); return f & 0x80000000u ? jit_word(w, depth) : f; }
    if (!(k = jit_kslot(w))) return 0;
    if (*k & 0x80000000u) { *k = 1; f = jit_body(w, w, 0, depth); k = jit_kslot(w); *k = !f && jit_deep && depth ? 0x80000000u : f; G_CLEAN(depth); }
    return *k & 0x80000000u ? 0 : *k;                 /* 792: refused for its depth, not yet, is no code either: its caller had jumped there */
}
HELPER spn_st jit_exec(cell *sp, cell tos, cell xt) {
    UNS64 w = (UNS64)(ucell)xt; uint32_t f = BYTE(w) == JIT_DOVAR ? 0 : g_find(w, 0);
    if (f > 1 && BYTE(w) != JIT_CODE) { ucell *c = jit_ic[w % JIT_NIC]; c[0] = (ucell)w; memcpy(&c[1], (const void *)(ucell)(w + 1), sizeof c[1]); c[2] = (ucell)(jit_mem + f); }
    return f > 1 ? g_in(f, sp, tos) : jit_interp(sp, tos, xt);
}
static int g_at(const struct g_op *o, int n, UNS64 a) { int k; for (k = 0; k < n && o[k].at != (uint32_t)a; k++) ; return k; }
static int g_tail(int k, int n, const struct g_op *o) {   /* is EXIT all that comes from k on */
    int hops = 0;
    while (k < n && hops++ < 8) {
        if (IS1(o[k].l, S_EXIT)) return 1;
        if (!IS1(o[k].l, S_BRANCH)) return 0;
        k = g_at(o, n, o[k].x);
    }
    return 0;
}
#if defined(__arm__)
/* the word's first instruction, where it calls and comes back: the return address on the stack */
static void g_entry(const struct g_op *o, int n) {
    int i, j;
    g_leaf = 1;
    for (i = 0; i < n; i++) {
        if (o[i].l == O_LIT) continue;
        if (o[i].l >= O_NAT) { if (!g_tail(i + 1, n, o)) g_leaf = 0; continue; }
        for (j = 0; j < jit_ops[o[i].l].n; j++) switch (jit_ops[o[i].l].st[j]) { case S_UMMOD: case S_FILL: case S_EXECUTE: case S_CALLX: g_leaf = 0; }
    }
    if (!g_leaf) lay(0xE52DE004u);
    G_LAND();
}
static int g_out(int t) { return IS1(g_o[t].l, S_EXIT); }
#define G_ENTRY(o, n) g_entry(o, n)
#else
#define G_ENTRY(o, n)
#endif
#define PSEUDO 0xFFFFFFFFu           /* where an operation is that the bytecode has not: no branch lands on it */
static void g_new(struct g_op *p, UNS64 at, int l, UNS64 x) { p->at = (uint32_t)at; p->nat = 0; p->x = x; p->l = (unsigned short)l; p->d = 0; p->rf = 0; }
static uint32_t jit_body(UNS64 w, UNS64 a, UNS64 end, int depth) {
    struct g_op *const o = g_o; UNS64 far = 0, tx[INL + 1]; unsigned short tmp[INL + 1];
    signed char ls[16]; int n = 0, i, j, k, L, d = 0, live = 1, ln = 0; uint32_t f, off, at;
    if (depth > JIT_DEPTH || o > g_ops + JIT_OPROOM - JIT_MAXOPS) { jit_deep = 1; return 0; }
    if (!jit_init()) return 0;
    if (!end && a == w && w >= jit_cbase)
        for (i = 0; i < JIT_NWENDS; i++) if (jit_wends[i][0] == w - jit_cbase) end = jit_cbase + jit_wends[i][1];
    if (BYTE(a) == (UNS8)JIT_DODOES && JIT_DODOES >= 0) {     /* a DOES> child: its field's address, then the DOES> code after its R> */
        UNS64 t = 0; for (i = 1; i < 5; i++) t = t << 8 | BYTE(a + i);
        g_new(o, a, O_LIT, (a + 5 + CELL_BYTES - 1) & ~(UNS64)(CELL_BYTES - 1)); n = 1;
        a = jit_cbase + (t & 0x3FFFFFFF); end = 0;
        if (BYTE(a) == (UNS8)JIT_FROMR) a++;
        else {
            for (i = 0; i < JIT_NOPS && !IS1(i, S_TOR); i++) ;
            if (i == JIT_NOPS) return 0;
            g_new(o + 1, PSEUDO, i, 0); n = 2;
        }
    }
    while (!end || a < end) {
        struct g_op *p = &o[n++];
        if (n >= JIT_MAXOPS - 4) return 0;
        g_new(p, a, 0, 0); L = g_dec(&a, &p->x);
        if (L < 0) return 0;
        p->l = (unsigned short)L;
        if (L == O_CALL) {
            long t = (long)(p->x - jit_cbase); int c = BYTE(a);
            if (t == JIT_W_AQ) { p->l = JIT_L_ABORTQ; p->x = p->at; a += 1 + c; }
            else if (t == JIT_W_SQ || t == JIT_W_DQ) {
                p->l = O_LIT; p->x = a + 1; g_new(++p, PSEUDO, O_LIT, (UNS64)c); n++;
                if (t == JIT_W_DQ) { g_new(++p, PSEUDO, JIT_L_CALLX, jit_cbase + (UNS64)JIT_W_TYPE); n++; }
                a += 1 + c;
            }
        } else {
            if (JIT_BROPND(&jit_ops[L]) && p->x > far) far = p->x;
            if (!end && ENDS(L) && a > far) end = a;
        }
    }
    if (a != end) return 0;
    /* the return stack's depth along the paths: >R and R> balanced on each; and what I and R@ mean where a loop is open. d: a depth plus 1, 0 not known, -1 behind us unreached */
    for (i = 0; i < n; i++) {
        int in;
        if (o[i].d) { if (live && d != o[i].d - 1) return 0; d = o[i].d - 1; live = 1; }
        else if (!live) { o[i].d = -1; continue; }
        o[i].d = (signed char)(d + 1);
        if (o[i].l >= O_LIT) continue;
        for (j = 0; j < jit_ops[o[i].l].n; j++) {
            in = ln && d == ls[ln - 1];
            switch (jit_ops[o[i].l].st[j]) {
            case S_TOR: if (d++ >= 100) return 0; break;
            case S_FROMR: if (in || !d--) return 0; break;
            case S_RFETCH: if (!d) return 0; if (in) o[i].rf = S_I; break;
            case S_I: if (!in) { if (!d) return 0; o[i].rf = S_RFETCH; } break;
            case S_DO: case S_QDO: if (ln == 16) return 0; ls[ln++] = (signed char)d; break;
            case S_LOOP: case S_PLOOP: if (!ln--) return 0; break;
            case S_EXIT: if (d) return 0; /* on */
            case S_BRANCH: case S_LEAVE: live = 0;
            }
        }
        if (JIT_BROPND(&jit_ops[o[i].l])) {
            k = g_at(o, n, o[i].x);
            if (k == n || (o[k].d && o[k].d != d + 1)) return 0;
            o[k].d = (signed char)(d + 1); if (k <= i) o[k].nat = 2; else if (!o[k].nat) o[k].nat = 1;
        }
    }
    for (i = 0; i < n; i++) {                         /* the callees first: laid in, native, a cold one by the helper - or this word stays bytecode */
        if (o[i].l != O_CALL || o[i].x == w) continue;
        {   UNS64 e = o[i].x; if (BYTE(e) == JIT_CODE) e += JIT_HDR;      /* >R EXIT is EXECUTE */
            L = g_dec(&e, tx);
            if (L >= 0 && L < O_LIT && jit_ops[L].st[0] == S_TOR && (ENDS(L) || (k = g_dec(&e, tx), IS1(k, S_EXIT)))) { o[i].l = JIT_L_EXECUTE; continue; } }
        if (n + INL < JIT_MAXOPS && (k = g_inl(o[i].x, tmp, tx, 0, 0))) {
            memmove(o + i + k, o + i + 1, (size_t)(n - i - 1) * sizeof o[0]);
            n += k - 1;
            for (j = 0; j < k; j++, i++) {
                if (j) { o[i].at = PSEUDO; o[i].nat = 0; }
                o[i].x = tx[j]; o[i].l = tmp[j]; o[i].rf = 0;
                if (tmp[j] < O_LIT && tmp[j] & 0x4000) { o[i].l ^= 0x4000; o[i].rf = RF_NOEXIT; }
            }
            i--; continue;
        }
        g_o = o + n; f = g_find(o[i].x, depth + 1); g_o = o;
        if (f < 2) {
            static const short cold[] = { JIT_W_COLD };
            for (j = 0; cold[j] != (short)(o[i].x - jit_cbase) || o[i].x - jit_cbase > 32767; ) if (++j == (int)(sizeof cold / sizeof cold[0])) return 0;
            o[i].l = JIT_L_CALLX; continue;
        }
        o[i].x = f; o[i].l = O_NAT;
    }
    off = (jit_used + 15) & ~15u;
    if (off + 128 * (uint32_t)n + 64 > JIT_MEM) return 0;
    gp = jit_mem + off; g_dead = 0; g_pend = 0; canon();
    G_ENTRY(o, n);
    for (i = 0; i < n; i++) {
        const struct jit_op *q = &jit_ops[o[i].l]; int lit, t = 0;
        g_i = i;
        if ((f = o[i].nat)) { if (!g_dead) { pend(0); flush(); } canon(); g_dead = 0; }
        if (JITHEAD && f == 2) G_PAD(k);
        o[i].nat = (uint32_t)(gp - jit_mem);
        if (f) G_LAND();
        for (; f > 2; f = at) { at = G_WAIT(jit_ld32((UNS64)(ucell)(jit_mem + f))); G_PATCH(f, o[i].nat); }       /* those that waited for it, each holding the one before */
        if (g_dead) continue;
        if (o[i].l == O_LIT) { prim(S_LIT, (cell)o[i].x, 0); continue; }
        if (o[i].l >= O_NAT) { pend(0); call(jit_mem + (o[i].l == O_CALL ? off : (uint32_t)o[i].x), g_tail(i + 1, n, o) ? 0xE9 : 0xE8); continue; }
        lit = JIT_LITOPND(q);
        if (JIT_BROPND(q)) t = g_at(o, n, o[i].x);
        for (j = 0; j < q->n - (o[i].rf == RF_NOEXIT); j++) {
            int s = q->st[j]; cell x = q->k;
            if (lit && (s == S_LIT || s == S_ADDI || s >= S_EXECUTE)) { x = (cell)o[i].x; lit = 0; }
            if (o[i].rf && (s == S_I || s == S_RFETCH)) s = o[i].rf;
            prim(s, x, t);
            if (g_dead < 0) return 0;
        }
    }
    if (!g_dead) return 0;
    jit_used = (uint32_t)(gp - jit_mem);
    return off;
}
#if PROFILE
static void jit_dump(int fd) { (void)fd; }            /* jit.c's list of refused words: not kept here */
#endif

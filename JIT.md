# JIT.md - a minimal lazy JIT, as a gene (a plan, Iteration 73)

The owner (2026-10-06): a JIT may be a gene - lazy, so the image stays
small and speed grows - but **no significant growth in code complexity or
memory**, and both tracked (done: every design's engine code and peak
memory are recorded since Iteration 73). The project's aim decides the
rest (GOALS.md, "The aim"): the smallest mechanism that pays, behind a
gene, measured, and taken out if it does not pay.

## What is borrowed

SPN (FINDINGS-SPN.md) proved copy-and-patch on this system, on x86-64 and
32-bit ARM. Borrowed as they are: its stencils (`engine/spn-stencils.c`,
one Forth operation an ordinary C function the compiler builds and nobody
calls), its markers and native convention (`spn-markers.c`, `spn-abi.h`:
the stack as `(sp, tos)` in registers both ways), and its rule that a
stencil of an unexpected shape is not used - slower, never wrong. NOT
borrowed: SPN's engine copy (1,861 lines) or its translator (~2,600 lines
of Forth, a whole CV8 decoder).

## The design

- **Only words compiled at run time**: the image never grows - no native
  code in it, no translator in it.
- **Lazy, on the first call**: the run-time compiler begins each colon
  word with a one-byte `JIT?` opcode and four bytes reserved (in the
  dictionary at run time, not the image). Its first execution runs the
  translator; then `JIT?` becomes `NATIVE` and the four bytes the native
  code's offset - or, if the word cannot be translated, a branch over
  them, and the word stays bytecode for good. A word never called is
  never translated.
- **All or nothing per word**: the translator (C, in the engine) walks the
  word's bytecode; every operation must have a stencil - a short list:
  the stack operations, arithmetic and comparisons, literals, @ ! C@ C!,
  branches, the fused tests and ADDI the run-time compiler writes, the
  loop opcodes, EXIT - and every call must reach a word already native,
  or itself (recursion). Anything else: no translation, no fallback code.
- **Memory**: native code in one executable region, allocated once,
  growing by what is translated; full, nothing more is translated.

## Budgets - measured, or it comes out

Since Iteration 75 the evolution itself weighs these: binary + image and
memory (pages touched) are objectives beside speed, equal - so the JIT's
stencils and translator count in the binary, and its native code in the
memory, of every design that carries the gene.


- **Code**: new C at most ~300 lines beside SPN's stencils; engine code
  (the tracked .text) at most +15 KB over the design without the gene.
- **Memory**: peak resident memory at most +1 MB on any workload.
- **Image**: unchanged (the Forth side: a few lines in forth/cv8t.4,
  counted in the image as always).
- **It must pay**: counted and timed on the code it targets - fib, loop,
  the sieve, the kernel workload's cross-compiler - or it is removed, as
  `rtlit` was (Iteration 59).

## Phase 1's numbers (Iteration 80)

Built as designed: `forth/cv8t-jit.4` (the header, an overlay loaded only
with the gene), `engine/jit.c` (the scanner and the translator, 246
lines with the check's main), the handler `L_x_jit` (vm-lab.c), the
converter's per-design table `vm-jit-ops.h` (each operation's stencils
from its name: 86 of seed 19's fastest design's 168 operations), the gene
`jit` (lab/evolve: the two-bit tag, byte headers, the cached top, one
state, no tail calls; x86-64). Seed 19's fastest, cc0b1e2aeb, measured
with and without it, 5 rounds:

| | without | with the JIT | ratio |
|---|---|---|---|
| fib | 0.605 | 0.221 | 0.37 |
| loop | 0.173 | 0.070 | 0.41 |
| kernel | 0.307 | 0.337 | 1.10 |
| parse | 0.102 | 0.115 | 1.13 |
| corpus | 0.192 | 0.212 | 1.11 |
| sieve (held out) | 0.438 | 0.472 | 1.08 |
| speed (geometric mean) | 0.229 | 0.166 | 0.72 |
| image / binary / memory | 9,064 / 33,448 / 212 KB | 9,200 / 41,736 / 216 KB | |

Budgets: engine code +8.3 KB (15 allowed), new C ~250 lines (~300),
memory +4 KB (1 MB), the image +136 bytes (the new : and ;). It pays where
code is compiled at run time and runs hot; elsewhere every run-time word's
call pays the JIT dispatch, and most such words stay bytecode - they call
kernel words. Across gene combinations: eight more seed-19 front designs with the gene
on - the four with the cached top pass the corpus and the kernel
workload (fib 0.21-0.29, loop 0.07-0.08 where loops compile to opcodes at
run time); the other four keep it dormant. Where a word cannot be
translated, the cost is more than the JIT dispatch: the smallest design's
loop, its INNER calling the kernel's loop words, 1.51 -> 1.70 - the new
engine code moving the interpreter's layout, likely. **Next
optimisations, priced first**: a word that stays
bytecode should cost nothing per call (e.g. its callers re-pointed past
the header); calls from native code to bytecode words (SPN's st_interp);
?DO and +LOOP; 32-bit ARM.

## Iteration 81: two fixes, and where the overhead is

- **No format-10 slot.** The JIT opcode took the first format-10 slot,
  which the pairs share: seed 19's fastest lost R> =. Now it is an
  operation of its own under the tag (T2_JIT = 0xFFFD): a pinned one-byte
  code and no slot; designs keep their pairs.
- **Bytecode words cost their call sites nothing**: the first call
  through the header re-points the call past it (jit_repoint).

Neither moved the overhead on kernel, parse and corpus (10-17% on this
VM), and with translation switched off it was there too: it belongs to
the design, not the translator - the pinned code pushes CELLS into the
escaped band, the engine's ~8 KB move the interpreter's layout - and to
this VM's noise. The laptop's comparison (10 rounds, two CPUs) weighs it.

**The binary objective moves in 4 KB steps**: a static engine's segments
are page aligned, so a few bytes can cost a page (41,736 -> 45,832 here) -
why the converged front's engines came in sizes 4 KB apart. To raise
with the owner: link without page alignment, so the objective sees bytes.

## Seed 21: on the laptop (Iteration 82)

Evolution took the gene up in generation 6; the four fastest designs of
all runs carry it (6fd52398b1, 0.204). Four designs measured with and
without it, nothing else different: fib 0.17, loop 0.42, kernel, parse
and corpus 0.98, sieve 0.96 - **no cost on the bytecode workloads on the
laptop**; the VM's 10-17% was the VM. Linked without page padding
(Iteration 82) the JIT costs 3.4 KB of engine (seed 19's fastest: 31,448
-> 34,872 bytes).

## Iteration 108: the gene jitx (results/jitx.md)

Variables as literals, words without the JIT header (kernel words, run-time
constants) translated once each, >R/R>/R@ in words that balance the return
stack, and a FILL stencil: the kernel workload's bytecode dispatches -10%, the
held-out sieve's -99.9% (its PRIMES native; 3.4x faster on the VM).

## Iteration 90: where the JIT stops

Measured with lab/evolve/callsites.py (the profiler logs every word the
translator met, and why each left bytecode stayed so) on the five JIT
designs of the front of all runs: the JIT leaves 44.5-46.6% of the kernel
workload's dispatches in bytecode, 3.8-4.2% of the corpus's, 78.8-80.1% of
the sieve's. The blockers come together - calls into the image, calls to
data words and constants (run-time ones have no JIT header), operations
without stencils (>R first in words holding 30.1% of the kernel's
dispatches) - so no single change frees much except native code calling
bytecode (SPN's st_interp): 10% of the kernel's dispatches, 80% of the
sieve's. Inlining short words at run time frees nothing for the JIT.

## The phases

1. **A prototype on the VM** - begun, Iteration 74: engine/jit.c reads
   SPN's stencils in C (tools/jit-check.sh prints how a compiler shaped
   them: at gcc -O2 and -Os every stencil fib and loop need has the
   expected holes; ?DO's does not, so it would stay bytecode). Next: the
   converter's per-design table (each logical operation's stencils and
   operand), the translator, JIT? and NATIVE, executable memory, the
   run-time compiler's header. The plan: x86-64, tag-2 designs: `JIT?`/`NATIVE`, the
   translator for the short list, executable memory. Measured: fib and
   loop's time, engine code, peak memory, image size; the life test.
   Decision with the owner on its numbers.
2. If it pays: the gene `jit`, the evolver's build, 32-bit ARM (SPN's
   stencils already run there; the patcher's ARM forms and an icache
   flush), the proofs as for the tag (all engine forms, past 4 MB).
3. A laptop run.

## The second JIT: the code made, not copied (Iterations 788-789)

`engine/jitgen.c`, the gene `jitgen`. The idea is relf's (its `forth/jit.4`, Iteration 1018 there): not to copy what a C compiler
made of each operation, but to make machine code for the word, x86-64, x86-32 and (Iteration 793, below) 32-bit ARM. It reads bytecode as `jit.c` does, through the
same table (`vm-jit-ops.h`), and keeps the same promises: a word is translated at its first call, whole or not at all, and an
image without the JIT runs the same. What it can do that stencils cannot: hold the top of the stack in registers across
operations (five items, two at 32 bits), a loop's index in one, a comparison in the flags for the branch after it, a number or an
address inside the instruction that uses it; lay short words in place of their calls.

One file of about 650 lines for the 1,750 of `jit.c`, `spn-stencils.c` and `spn-markers.c`; no compiler's output is read, so its code does not
depend on the compiler's version. Measured (791; the Ryzen and the i7, 26 designs): the best takes 30 % less time on x86-64 and 22 % less on
x86-32 than the best of the stencils' JIT, designs/best-all-round. It holds every table gene at 1 and knows nothing of `jitfuse`, `jittail`, `jitrp`, `jitret`,
`jitk`, `jitfew`, `jitdead`, `jitos`. Its limits: the engine linked below 2 GB (static, or `-no-pie`), and the dictionary there too, so
that an address is an operand. The stencils' JIT, x86's only, stays: its engine is 6 KB smaller, small-jit's.

**What a translation may remember** (789). A word without the JIT's header - a constant, a `DOES>` child - is remembered by its
address and its bytes, since `MARKER` may put another in its place. A child's bytes name its `DOES>` code by address alone: after
`MARKER` and changed source, a new child at the old one's place ran the old code, in both JITs. The top bit of the call `DOES>` lays,
which the interpreter masks off, now says that a child is new; the translator clears it. `tests/jit/jit-marker.fth` has the cases.

**Its memory** (792). Until 791 a JIT design took 100-190 KB more than the others: both translators kept a word's operations in arrays of
1,024 in the function's own frame, 24 KB for each word that waits for another's translation. Where the compiler touches every page of a frame
(`-fstack-clash-protection`, Gentoo's and Ubuntu GCC's default) all of it became real. Now the operations of all the words waiting stand on one stack, in
records of 24 bytes, as many pages as they take; a jump on to code not yet laid holds the jump that waits before it, so the
tables of offsets and patches went too. best-all-round 296 KB to 152, small-jit 228 to 148 on the VM with that option; on the Ryzen 308 to 152 and 236 to 144 (794). The machine code is the same to the byte. The
gene `jitfew` (713), which had made the frame short for 450 bytes of engine, is retired.

**What else relf's translator had** (792), priced one by one with the code laid at four places (where code falls moves a small program by up to 20 %, a tight
loop twofold): a loop's step and limits held in registers - `+LOOP` had written its step to the stack and read it back - and `C!` of a
number, taken; loop heads aligned, the gene `jithead` (0; 16, 32 or 64 bytes; best-all-round has 32 since Iteration 794, 1.2 % +/- 0.4 % faster on the two x86 machines with it); not taken, as nothing was measured: more than five
items held, the loop's limit in a register, an addition by `lea`, `D+` in registers, two items kept at joins (faster and slower by 10 %, 270 bytes), a mask tested
for its flags alone (half a per cent for 190 bytes). Words of up to 16 operations laid in line is the best length: 8 loses 2-14 %, 32 gains nothing.

**A word refused for its depth** (792). A chain of calls deeper than 16 is not translated at once. A word of the image so refused was marked "not yet" with a number the
caller then took for its code's address, in both JITs since 490: thirteen words, each calling the next, and a `.` at the bottom ended in a wild
jump. `tests/jit/jit-deep.fth` has the chains, first in the tests, on a system just started.

## On 32-bit ARM (Iteration 793)

`engine/jitgen-arm.h`, about 380 lines, takes the place of `jitgen.c`'s x86 half in an ARM build: the same items, the same state at joins and calls, one function an
operation, A32 instructions for any ARMv7-A processor; the engine around it in A32 or Thumb-2. What the processor makes different:

- Three operands and loads apart from arithmetic: nothing is copied before an addition. An operand may be shifted, so a shift by a number waits for what uses
  it, and a load or a store moves the stack pointer beside it.
- Registers enough: five items held, a loop's index and its limit too; the return address stays in LR in a word that calls nothing, or only as its last act.
- An address takes two instructions to make. One register holds an address in the image for the whole run, another the last far one used; what lies within 4 KB of
  either takes none, or one.
- `+LOOP` by a number is four instructions: past the limit if what is past it is less than the step.
- No divide (a Cortex-A9 has none): `UM/MOD` is a call of C, as `FILL` is.
- The instruction cache does not see what is written: it is told once a translation, before any of the code runs. The emulator needs none of this, so no test
  there would miss it: the proof was a build that writes its code to one place and runs it from another, copying across only what it tells the cache about.
- The code's room is 1 MB of the engine's own .bss, since a branch reaches 32 MB; what is not used takes no memory. Where the system refuses to make it executable, the engine interprets.

Counted under the emulator (instructions run, seven workloads): 0.20 of portable-fastest's, 0.91 without the JIT. On the Tegra (Iteration 796; 5 sessions): **0.060 of s6's time**, for 0.403 without the JIT, 0.321
for portable-fastest and 0.285 for portable-arm, the fastest there until then. fib, loops and bubble take a tenth or less of their time without the JIT, the applications an eighth, compiling the kernel 0.60, the
corpus - mostly new definitions run once - 0.86. The engine in A32 is 0.9 % slower than in Thumb-2, loop heads at 16 or 32 bytes change nothing there. designs/best-all-round builds it: `make forth-arm`. The engine is 26 KB in Thumb-2, 36 in A32, 16 without the JIT. By GCC it is 27 KB and runs the same code.

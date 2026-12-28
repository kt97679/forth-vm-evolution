# The winning designs - build one with `make`

Ten Forth systems found by this project's genetic algorithm, each the best at something - none is best at
everything (article/article-en-draft.md, section 15). Every one is a complete Forth: an engine in C and an image, the
compiled Forth system it runs (the dictionary, every word, the language), shipped here as SOD32 shipped its own.
Every engine is compiled from source.

## Quick start

    make                       # from the repository's top: all ten (x86-64 Linux)
    make test                  # each one runs a definition: : SQ DUP * ; 7 SQ .
    designs/portable-knee/forth designs/portable-knee/image.img

Then type Forth - names in upper case, `BYE` to leave:

    : SQ DUP * ;  7 SQ .       \ 49

One design: `make portable-knee`, or `make` in its directory. A file: `./forth image.img < program.fth`.

Each design's directory stands alone: copy it anywhere and build, test and self-host it there - nothing outside it is
read. It carries its engine's C, its images and their Forth source (`forth-src/`, `genes.4`), its checks (`test.sh`,
`selfhost.sh`), its licence (`LICENCE.md`, `COPYING`) and a `README.md` of its own:

    cp -a designs/portable-knee /tmp && cd /tmp/portable-knee && make && make test && make selfhost

Their READMEs, generated from what each directory holds (tools/design-readme.py): `best-all-round/README.md`,
`fastest-x86-32/README.md`, `fastest-x86-64/README.md`, `least-memory/README.md`, `portable-arm/README.md`,
`portable-fastest/README.md`, `portable-knee/README.md`, `portable-small/README.md`, `small-jit/README.md`,
`smallest/README.md`. Their licences, the same text in each (tools/design-licence.txt): `best-all-round/LICENCE.md`,
`fastest-x86-32/LICENCE.md`, `fastest-x86-64/LICENCE.md`, `least-memory/LICENCE.md`, `portable-arm/LICENCE.md`,
`portable-fastest/LICENCE.md`, `portable-knee/LICENCE.md`, `portable-small/LICENCE.md`, `small-jit/LICENCE.md`,
`smallest/LICENCE.md`.

## Which to use

Speed is CPU time against the hand-made s6 the search started from, so lower is faster - 0.163 is 6.1 times s6's
speed; each class the geometric mean of its machines (x86-64: an AMD Ryzen 7 PRO 8840HS and an Intel i7-6700; x86-32:
the same at 4-byte cells; ARMv7: an NVIDIA Tegra), every session pooled. The ten were chosen at Iteration 787, after seeds
100 and 101: 79 candidates side by side on the two x86 machines (8 and 10 sessions a width), 72 builds on the Tegra (8
sessions); the lists: results/followup-seed101-roles.md and results/followup-seed101-roles-arm.md. Built by clang 23.1.6 and GCC
16.2.1, s6 as well, so the figures do not compare with the ones here before, which were clang 18's and GCC 13's. Bytes:
engine, image and the five selection programs' code at 8-byte cells, the engine as measured (`make tight`). Memory: peak
resident, on the Ryzen.

| `make` target | design | what it wins | x86-64 | x86-32 | ARMv7 | bytes | memory | JIT |
|---|---|---|---|---|---|---|---|---|
| `fastest-x86-64` | 8962b09cf1 | fastest on x86-64 † | 0.163 | 0.187 | - | 51,593 | 292 KB | yes |
| `fastest-x86-32` | bbe4ec26a2 | fastest on x86-32 ‡ | 0.176 | 0.180 | - | 46,853 | 172 KB | yes |
| `best-all-round` | df097ba2e2 | best mean of x86-64, x86-32 and ARMv7 | 0.162 | 0.186 | 0.389* | 54,833 | 296 KB | yes |
| `small-jit` | 957e810981 | smallest of the JIT designs | 0.227 | 0.229 | - | 35,652 | 236 KB | yes |
| `portable-fastest` | 98c6caf339 | fastest without the JIT, by the mean | 0.329 | 0.370 | 0.323 | 35,584 | 120 KB | no |
| `portable-arm` | 59dbf7a693 | fastest on ARMv7 | 0.409 | 0.346 | 0.283 | 47,471 | 116 KB | no |
| `portable-knee` | 42e774d70e | fast without the JIT; small | 0.374 | 0.366 | 0.350 | 27,085 | 120 KB | no |
| `portable-small` | ca2115feaa | small, fast on ARMv7 | 0.369 | 0.359 | 0.345 | 27,826 | 116 KB | no |
| `least-memory` | 382a9a13a9 | fastest within 8 KB of the least memory § | 0.561 | 0.446 | 0.348 | 26,283 | 108 KB | no |
| `smallest` | c04bb82761 | smallest; least memory | 1.235 | 1.190 | 1.102 | 21,768 | 100 KB | no |

\* on ARMv7 without its JIT: the JIT generates x86 code, so the JIT designs are for x86 only. - : not measured on the Tegra.
† Another design reads as well in this role's own column: a role changes hands only by margins fixed beforehand - 2 %
faster at two standard errors for a speed role; 1 % smaller or 2 % faster with nothing 2 % slower for portable-knee and
portable-small; smaller, with nothing 2 % slower, for small-jit and smallest; 8 KB less for memory. best-all-round reads 0.4 % +/-
0.5 % faster on x86-64 than fastest-x86-64. portable-fastest's closest rival is 1.6 % +/- 0.4 % faster by the mean, and portable-arm's
the same speed on the Tegra (+0.3 % +/- 0.7 %) in 9.6 % fewer bytes: both held.
‡ The figures are the converter's images', as the search measured them. fastest-x86-32's self-built image, the one shipped here,
runs the same instructions (cachegrind) but read 2.4-2.9 % slower on the AMD Ryzen and within 1.5 % on an Intel Xeon:
about 0.185 on x86-32 (Iteration 775: the owner took the self-built over the 1.02 rule).
§ The one role chosen by hand. No candidate had 8 KB less than the design that held it (104 KB, 0.950 / 0.724 / 0.480), so by
the rule it would have stayed; the owner took this one, 4 KB more and 27-41 % faster in every class (Iteration 787).
The least measured is 100 KB, smallest's and its rivals' - memory is counted in 4 KB pages.

portable-knee and portable-small have come close together: portable-small is 741 bytes larger and 1-2 % faster in each class.

## Builds

- `make` (in a design's directory) - `forth`, the build the project measured: 8-byte cells, x86-64 Linux, without the
  C library (its own small runtime, `src/rt-linux-x86_64.c`), static. Needs gcc or clang - each design names its own
  compiler in its Makefile (`make CC=gcc` works in all ten, `make CC=clang` in all but portable-arm, whose
  `-fno-crossjumping` is GCC's own; another compiler gives other bytes, the same Forth).
- **Compiler options are genes** since Iteration 778, so each Makefile's command holds what the search chose:
  fastest-x86-64 is built without loop unrolling and vectorising, fastest-x86-32 and smallest with `-fno-pie`, small-jit with
  clang's `-flto` (needs the linker's LLVM plugin; Debian and Ubuntu install it with clang) - its two stencil files, which the JIT
  copies machine code from, compiled first and outside it.
- **clang 19, 22 and 23** (Iteration 782) - these engines are fast because every instruction ends in a jump of its own.
  clang 18 and 20 copy that jump everywhere without asking; 19, 22 and 23 stop at a limit (portable-fastest: 171 jumps by 18,
  32 by 23), and the engine runs slower. The Makefiles of clang's designs lift the limit on a `DISPATCH =` line, where the compiler
  knows the option - all but `smallest`'s, whose engine has one jump by design, and `small-jit`'s, whose search chose the
  shared jumps for their size. Time over clang 18's build, 8-byte
  cells, on a shared x86-64 virtual machine - 5 % is noise there (Iteration 782):

  | design | clang 19: without, with | clang 23: without, with | GCC 13 |
  |---|---|---|---|
  | portable-fastest | 1.25, 0.96 | 1.59, 0.95 | - |
  | fastest-x86-64 | - | 1.10, 1.03 | 1.15 |

  So `make CC=gcc` works in clang's designs, and costs them speed - and portable-small its size too: 33,384 bytes by GCC 13. The
  table at the top is clang 23's, with the options, and GCC 16's.
- `make forth-arm` - 4-byte cells for 32-bit ARM Linux (ARMv7, hard float), without the C library (its own runtime,
  `srcarm/rt-linux-armv7.c`), static - the build the lab measured on the Tegra (`./forth-arm image32.img`). A clang design
  cross-builds from any host with clang and lld; a GCC design builds on the ARM host with its own GCC
  (`make forth-arm CCARM=arm-linux-gnueabihf-gcc` to cross-build; the Tegra measured GCC 16). The six designs without
  the JIT; `make arm` from the top builds them all. All six build it in Thumb-2 (`-mthumb`). Against the same design in A32 on
  the Tegra portable-knee takes 0.952 of the time, and the five of November took 0.951-0.997; clang's engines are 24-32 % smaller:
  18,408 to 12,832 bytes for portable-fastest, 12,820 to 8,724 for portable-knee, 13,320 to 9,048 for portable-small, 5,710 to 4,326
  for smallest.
- `make forth-libc` - the same design with the C library, for another CPU: 8-byte cells, little-endian, a C compiler
  (`make forth-libc CC=cc`). The six designs without the JIT; `make libc` from the top builds them all. Checked on
  64-bit ARM and RISC-V Linux under qemu (Iteration 776: the corpus, the five programs and the file words give the
  bytes x86-64 gives) - until then the engine's C compiled on x86 and 32-bit ARM alone, whatever this line said.
- `make forth32` - 4-byte cells (`./forth32 image32.img`); needs 32-bit support (gcc-multilib); `make 32` from the top.
- `make tight` - the file exactly as measured: the same loaded bytes, without section headers or symbols (python3).
- `make test` - each engine built in the directory runs its image: a definition, THROW and CATCH across the JIT's
  levels, 30,000 uncaught ABORTs, and what a program can get wrong - a last line without its newline, a line over 256
  characters, a word or a string over 255, a THEN without its IF, a file that includes itself (`test.sh`); `make test` from the top runs it in all ten.
- `make selfhost` (`make selfhost32`) - the image rebuilt from its source by its own engine: `image.img` runs the CV8
  cross compiler (`forth-src/cross-cv8.4`) on the kernel and overlays in `forth-src/` with the design's genes (`genes.4`,
  `genes32.4`), and the image it writes must be `image.img` byte for byte (`selfhost.sh`); `make selfhost` from the
  top checks all ten at both widths - all but those `TRANSLATOR-BUILT` names, if any.

Warnings about an optimize attribute and an RWX segment are expected. Each engine here is byte for byte the one the
project measured once tightened, checked when these directories were generated - but for the JIT designs' layout lines
(`src/vm-jit-ops.h`, `src32/vm-jit-ops.h`: `JIT_NWENDS`, `jit_wends`, `JIT_W_` in best-all-round, fastest-x86-64,
fastest-x86-32 and small-jit), which describe the self-built images they ship.

## Where they come from

Generated by `lab/evolve/export-designs.py` from the ten roles' records (Iteration 787; Iteration 611's first ten,
each role made again since as the search found better): each design built by the project's own build, the compiler
asked for the files it really reads, those copied into `src/` (and `src32/`, kept apart only for the JIT designs), the
compile command written into the Makefile. `record.json` in each directory is the design's genome and the project's
record of it - its line in the records file, one JSON object a line. The C is the lab's, cut to what the design
compiles (tools/trim-source.py, Iteration 776: the lab's engine carries every gene as an `#if`, three quarters of it
another design's; the binaries the same byte for byte), and one copy of it where the builds share it. Regenerate after
a change to the project:

    python3 lab/evolve/export-designs.py designs RECORDS NAME=ID,...

in a built and validated tree (README.md, "Build and test").

The images are self-built (Iteration 675): the project's converter (`tools/layout.py`) made the first image of each
design, that image cross-compiled its successor from source, and the successor rebuilt itself byte for byte - 239-352
bytes smaller than the converter's at 8-byte cells, 57-235 at 4; the converter's are the ones the search measured. All ten since
Iteration 775, each new one after the speed check (fastest-x86-32: see ‡ above).
`tools/selfhost-ship.sh designs` makes them, after `export-designs.py` and
`lab/evolve/export-arm.py`. A design the cross compiler cannot yet build, or one ruled too slow self-built, keeps the
converter's images, and `TRANSLATOR-BUILT` here names it with the reason (`make selfhost` and the tests skip it); with
no such design there is no such file.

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

Speed is CPU time against the hand-made s6 the search started from, so lower is faster - 0.159 is 6.3 times s6's
speed; each class the geometric mean of its machines (x86-64: an AMD Ryzen 7 PRO 8840HS and an Intel i7-6700; x86-32:
the same at 4-byte cells; ARMv7: an NVIDIA Tegra), every session pooled - the candidates re-measured side by side in
the roles' chains A, B and C after seeds 97-99 (Iterations 749-766; the lists they measured:
results/followup-seed99-roles*.md), the ten chosen at Iteration 766. Each row is one chain's: chain B's where its
sessions cover the design's classes, else chain C's; the Thumb-2 builds of portable-arm and least-memory, which only
chain A measured on the Tegra, chain A's. A Thumb-2 design (Builds: `make forth-arm`) is its base design on x86, byte for byte, so
its x86 figures are its base's readings and its ARMv7 figure its own. Bytes: engine, image and the five selection
programs' code at 8-byte cells (the search's size since Iteration 686), the engine as measured (`make tight`). Memory:
peak resident.

| `make` target | design | what it wins | x86-64 | x86-32 | ARMv7 | bytes | memory | JIT |
|---|---|---|---|---|---|---|---|---|
| `fastest-x86-64` | 9b15ba26f7 | fastest on x86-64 † | 0.159 | 0.183 | 0.434* | 53,615 | 252 KB | yes |
| `fastest-x86-32` | d841faac97 | fastest on x86-32 ‡ | 0.169 | 0.175 | - | 45,131 | 172 KB | yes |
| `best-all-round` | df097ba2e2 | best mean of x86-64, x86-32 and ARMv7 | 0.157 | 0.185 | 0.412* | 54,695 | 252 KB | yes |
| `small-jit` | 15eda54ebd | smallest of the JIT designs | 0.218 | 0.233 | - | 36,456 | 188 KB | yes |
| `portable-fastest` | 98c6caf339 | fastest without the JIT, by the mean | 0.300 | 0.309 | 0.298 | 34,605 | 120 KB | no |
| `portable-arm` | 59dbf7a693 | fastest on ARMv7 | 0.340 | 0.430 | 0.283 | 45,274 | 116 KB | no |
| `portable-knee` | af2a646ac5 | fast without the JIT; small | 0.352 | 0.350 | 0.380 | 26,822 | 116 KB | no |
| `portable-small` | ae99617f06 | small, fast on ARMv7 | 0.450 | 0.442 | 0.320 | 26,261 | 108 KB | no |
| `least-memory` | 3e9b44e9b3 | least memory † | 0.845 | 0.882 | 0.463 | 25,569 | 100 KB | no |
| `smallest` | b374fcf1d4 | smallest | 1.439 | 1.254 | 1.160 | 21,643 | 100 KB | no |

\* on ARMv7 without its JIT: the JIT generates x86 code, so the JIT designs are for x86 only. - : not measured on the Tegra.
† Another design reads as well or better in this role's own column - the role held by the chains' margins, which a
role's challenger must clear: for a speed role 2 % faster at two standard errors, for a size role 1 % smaller with no
class 2 % slower, for memory 8 KB less. fastest-x86-64: best-all-round reads 1.2 % faster on x86-64 here (chain B; 0.5 %
in chain C; 0.83 % +/- 0.25 % with the two pooled, paired by session - and 0.74 % slower on x86-32), and the designs
closest to it 1.0-1.2 % pooled (Iteration 766: under the margin, the holder kept).
least-memory: smallest reads the same 100 KB - memory is the peak resident set, counted in 4 KB pages, and the two
designs are 25 pages each; least-memory is faster in every class (0.845 against 1.439 on x86-64).
‡ The figures in the table are the converter's images', as the search measured them. fastest-x86-32's self-built
image, the one shipped here, runs the same instructions (cachegrind) but read 2.4-2.9 % slower on the AMD Ryzen (1.029
at 8-byte cells, 1.024 at 4-byte; 15 alternations) and within 1.5 % on an Intel Xeon: about 0.177 on x86-32, still the
fastest (Iteration 775: the owner took the self-built over the 1.02 rule). The other nine read within 1.02.

## Builds

- `make` (in a design's directory) - `forth`, the build the project measured: 8-byte cells, x86-64 Linux, without the
  C library (its own small runtime, `src/rt-linux-x86_64.c`), static. Needs gcc or clang - each design names its own
  compiler in its Makefile (`make CC=gcc` works in all ten, `make CC=clang` in all but portable-arm, whose
  `-fno-crossjumping` is GCC's own; another compiler gives other bytes, the same Forth).
- **Flags outside the genome** (Iteration 778) - three designs are built, at both widths, with options the search never
  had, on a `FLAGS =` line (`make FLAGS=` builds without). Each time with them over the time without, on the AMD Ryzen
  (clang 23, 11 alternations), and what they change in the engine, by clang 18:

  | design | flags | 8-byte cells | 4-byte cells | engine, bytes |
  |---|---|---|---|---|
  | smallest | `-flto` (needs the linker's LLVM plugin; Debian and Ubuntu install it with clang) | 0.884 | 0.954 | -112 / -240 |
  | fastest-x86-64 | `-fno-unroll-loops -fno-tree-vectorize -fno-tree-slp-vectorize` | 0.987 | 0.999 | -2,400 / -2,672 |
  | fastest-x86-32 | `-fno-pie` | 0.993 | 1.004 (no change: always built so) | -16 / 0 |

  The table above is without them. Four other designs were tried and keep none: the flags cost them more than 1 % at
  one width or both.
- **clang 19, 22 and 23** (Iteration 782) - these engines are fast because every instruction ends in a jump of its own.
  clang 18 and 20 copy that jump everywhere without asking; 19, 22 and 23 stop at a limit (portable-fastest: 171 jumps by 18,
  32 by 23), and the engine runs slower. The Makefiles of clang's designs, `smallest` aside, whose engine has one jump by
  design, lift the limit on a `DISPATCH =` line, where the compiler knows the option. Time over clang 18's build, 8-byte
  cells, on a shared x86-64 virtual machine - 5 % is noise there:

  | design | clang 19: without, with | clang 23: without, with | GCC 13 |
  |---|---|---|---|
  | portable-fastest | 1.25, 0.96 | 1.59, 0.95 | - |
  | portable-knee | 1.60, 0.95 | 0.98, 0.96 | 1.35 |
  | small-jit | - | 1.03, 1.00 | 1.22 |
  | fastest-x86-64 | - | 1.10, 1.03 | 1.15 |

  So `make CC=gcc` works in clang's designs, and costs them speed. The table at the top is clang 18's and GCC 13's.
- `make forth-arm` - 4-byte cells for 32-bit ARM Linux (ARMv7, hard float), without the C library (its own runtime,
  `srcarm/rt-linux-armv7.c`), static - the build the lab measured on the Tegra (`./forth-arm image32.img`). A clang design
  cross-builds from any host with clang and lld; a GCC design builds on the ARM host with its own GCC
  (`make forth-arm CCARM=arm-linux-gnueabihf-gcc` to cross-build; the Tegra measured GCC 16). The six designs without
  the JIT; `make arm` from the top builds them all. Five build it in Thumb-2 (`-mthumb`) - each the Thumb-2 record of
  a base design, its x86 builds the base's bytes: portable-fastest 98c6caf339 (of ea080f759f), portable-arm 59dbf7a693
  (of a8d35bdccc), portable-knee af2a646ac5 (of f62adfe30a), least-memory 3e9b44e9b3 (of fb0d57c8a2) and smallest
  b374fcf1d4 (of 525d4b04b2). On the Tegra they take 0.951-0.997 of the base's time in A32, and their ARM engines are
  20-31 % smaller: clang's (cross-built, as the Tegra runs them) 18,520 to 12,944 B, 12,780 to 8,764 and 6,124 to 4,448
  for portable-fastest, portable-knee and smallest; the Tegra's GCC 16,782 to 12,554 for portable-arm and 11,158 to
  8,902 for least-memory.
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

Generated by `lab/evolve/export-designs.py` from the ten roles' records (Iteration 766; Iteration 611's first ten,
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
design, that image cross-compiled its successor from source, and the successor rebuilt itself byte for byte - 16-304
bytes smaller than the converter's; the converter's are the ones the search measured. The kernel fixes of Iterations
776, 777 and 779 (what `make test` checks last, above) made every image 112-152 bytes larger than the table's (128-156 at
4-byte cells), on code no workload runs hot but the length asked of each word read: 1-2 % of the instructions of
compiling, 0.2-0.4 % over the seven workloads. All ten since Iteration 775 (the last three after the speed check on the
laptop - see ‡ above). `tools/selfhost-ship.sh designs` makes them, after `export-designs.py` and
`lab/evolve/export-arm.py`. A design the cross compiler cannot yet build, or one ruled too slow self-built, keeps the
converter's images, and `TRANSLATOR-BUILT` here names it with the reason (`make selfhost` and the tests skip it); with
no such design there is no such file.

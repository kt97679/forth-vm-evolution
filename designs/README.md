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
| `fastest-x86-64` | 9b15ba26f7 | fastest on x86-64 | 0.159 | 0.183 | 0.434* | 53,615 | 252 KB | yes |
| `fastest-x86-32` | d841faac97 | fastest on x86-32 | 0.169 | 0.175 | - | 45,131 | 172 KB | yes |
| `best-all-round` | df097ba2e2 | best mean of x86-64, x86-32 and ARMv7 | 0.157 | 0.185 | 0.412* | 54,695 | 252 KB | yes |
| `small-jit` | 15eda54ebd | smallest of the JIT designs | 0.218 | 0.233 | - | 36,456 | 188 KB | yes |
| `portable-fastest` | 98c6caf339 | fastest without the JIT, by the mean | 0.300 | 0.309 | 0.298 | 34,605 | 120 KB | no |
| `portable-arm` | 59dbf7a693 | fastest on ARMv7 | 0.340 | 0.430 | 0.283 | 45,274 | 116 KB | no |
| `portable-knee` | af2a646ac5 | fast without the JIT; small | 0.352 | 0.350 | 0.380 | 26,822 | 116 KB | no |
| `portable-small` | ae99617f06 | small, fast on ARMv7 | 0.450 | 0.442 | 0.320 | 26,261 | 108 KB | no |
| `least-memory` | 3e9b44e9b3 | least memory | 0.845 | 0.882 | 0.463 | 25,569 | 100 KB | no |
| `smallest` | b374fcf1d4 | smallest | 1.439 | 1.254 | 1.160 | 21,643 | 100 KB | no |

\* on ARMv7 without its JIT: the JIT generates x86 code, so the JIT designs are for x86 only. - : not measured on the Tegra.
A role changes hands only by the chains' margin - for a speed role a challenger 2 % faster at two standard errors,
for a size role 1 % smaller with no class 2 % slower and memory within 8 KB - so a neighbour can read a little faster
in a class: best-all-round on x86-64 here (1.2 % in chain B, 0.5 % in chain C), and the designs closest to
fastest-x86-64 1.0-1.2 % pooled (Iteration 766: under the margin, the holder kept).

## Builds

- `make` (in a design's directory) - `forth`, the build the project measured: 8-byte cells, x86-64 Linux, without the
  C library (its own small runtime, `src/rt-linux-x86_64.c`), static. Needs gcc or clang - each design names its own
  compiler in its Makefile (`make CC=gcc` works with either; another compiler gives other bytes, the same Forth).
- `make forth-arm` - 4-byte cells for 32-bit ARM Linux (ARMv7, hard float), without the C library (its own runtime,
  `srcarm/rt-linux-armv7.c`), static - the build the lab measured on the Tegra (`./forth-arm image32.img`). A clang design
  cross-builds from any host with clang and lld; a GCC design builds on the ARM host with its own GCC
  (`make forth-arm CCARM=arm-linux-gnueabihf-gcc` to cross-build; the Tegra measured GCC 16). The six designs without
  the JIT; `make arm` from the top builds them all. Five build it in Thumb-2 (`-mthumb`): portable-fastest,
  portable-arm, portable-knee, least-memory and smallest - on the Tegra 0.951-0.997 of the time of the same design in
  A32; their x86 builds are their base designs' bytes (record.json's `why` names the base).
- `make forth-libc` - the same design with the C library, for any other host with a C compiler (other Unixes). The six
  designs without the JIT; `make libc` from the top builds them all.
- `make forth32` - 4-byte cells (`./forth32 image32.img`); needs 32-bit support (gcc-multilib); `make 32` from the top.
- `make tight` - the file exactly as measured: the same loaded bytes, without section headers or symbols (python3).
- `make selfhost` (`make selfhost32`) - the image rebuilt from its source by its own engine: `image.img` runs the CV8
  cross compiler (`forth/cross-cv8.4`) on the kernel and overlays in `forth/` with the design's genes (`genes.4`,
  `genes32.4`), and the image it writes must be `image.img` byte for byte (`selfhost.sh`); `make selfhost` from the
  top checks all ten at both widths - all but those `TRANSLATOR-BUILT` names, if any.

Warnings about an optimize attribute and an RWX segment are expected. Each engine here is byte for byte the one the
project measured once tightened, checked when these directories were generated - but for the self-built JIT design's
layout lines (best-all-round's `src/vm-jit-ops.h`: `JIT_NWENDS`, `jit_wends`, `JIT_W_`), which describe the self-built
image it ships.

## Where they come from

Generated by `lab/evolve/export-designs.py` from the ten roles' records (Iteration 766; Iteration 611's first ten,
each role made again since as the search found better): each design built by the project's own build, the compiler
asked for the files it really reads, those copied into `src/` (and `src32/`), the compile command written into the
Makefile. `record.json` in each directory is the design's genome and the project's record of it - its line in the
records file, one JSON object a line. Regenerate after a change to the project:

    python3 lab/evolve/export-designs.py designs RECORDS NAME=ID,...

in a built and validated tree (README.md, "Build and test").

The images are self-built (Iteration 675): the project's converter
(`tools/layout.py`) made the first image of each design, that image cross-compiled its successor from source, and
the successor rebuilt itself byte for byte - 16-304 bytes smaller than the converter's; the converter's are the
ones the search measured. `tools/selfhost-ship.sh designs` makes them, after `export-designs.py` and
`lab/evolve/export-arm.py`.
A design the cross compiler cannot yet build keeps the converter's images, and `TRANSLATOR-BUILT` here names it
with the reason (`make selfhost` and the tests skip it); with no such design there is no such file.

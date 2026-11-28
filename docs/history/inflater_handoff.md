# Inflater reverse-engineering — handoff notes

Goal: decompress the 3 packed sections (the Zcam camera app) offline, so the
Zcam code bodies can be disassembled without a device RAM dump.

## Where the decompressor lives
- **Zboot loader segment**: file `0x205ef8`, loads to **vaddr `0x84100000`**, size `0x1b5a44`.
  Carved: `analysis/inflater/zboot_loader_vaddr_0x84100000.bin` (disassemble at base 0x84100000, MIPS32-LE).
- Relevant strings (vaddr): `DirectDecompressRaw`@0x8410f1c8, `Inflater`@0x841e4a38,
  `[Segment Inflate] - Start/End`@0x841e4a44, `Inflater: Unrecognized type`@0x841e4a78,
  `InflaterQueue`@0x841e4a28. Source files: `Zcam/Zboot/Inflater/Inflater.c`,
  `Zcam/Zboot/Loader/Loader.c`, `Os/Inflate/StreamHandling/InflateStream.c`,
  **`Os/Inflate/HwAcceleration/InflateProcessor.c`**.
- Also: mod06 (Av/DMC codec module) has two `Decompress` fns (vaddr 0xa008 file 0xd134d4;
  vaddr 0xfea4 file 0xd19370) in similar byte/shift/jalr style — may be the same or a
  related media codec; worth comparing.

## The 3 compressed sections (source → decompressed)
| # | comp @file | comp size | decomp size | load vaddr |
|---|---|---|---|---|
| 1 | 0x3c0364 | 0x264140 | 0x426c00 | 0x842b5b00 |
| 2 | 0x6244f8 | 0x25aa88 | 0x458600 | 0x846dc780 |
| 3 | 0x87efd4 | 0x0b39f0 | 0x101500 | 0x84b34e00 |

Sample carved: `section3_compressed_0x87efd4.bin`, first chunk `section3_chunk0.bin`.

## Container/chunk format (observed)
- Each section = ~192-206 **chunks**, each starting magic `0x02000000`, ~12KB apart.
- Chunk0 header (u32 LE): `[0x02, uncomp_size?, 0x2980, ...]` then what looks like an
  explicit table (descending u32s) before the bitstream — suggests LZ + explicit
  Huffman/entropy tables per chunk. `0x02` is a type id ("Inflater: Unrecognized type"
  is the dispatch error, so there are multiple methods).

## What has already been RULED OUT (don't repeat)
- NOT zlib / raw-deflate / gzip / lzma / bz2 — tested at every offset 0..0x200,
  including reversed bit order. No match. (`tools/*` has the probes.)
- Software-only emulation attempt: mapped the loader in Unicorn, drove 50 candidate
  functions × 2 calling conventions with a real chunk — none produced output
  (`tools/emu_inflate.py`).
- Static bit-op density in the loader is LOW (max ~9%) — no dense software LZ/Huffman
  inner loop is visible.

## HONEST RISK (check this early)
The `Os/Inflate/HwAcceleration/InflateProcessor.c` module + the absence of a software
bit-decode loop strongly suggest the actual decode is done by a **COACH hardware block**.
If so, a pure offline reverse may be **impossible** without Zoran's (non-public) HW spec —
the CPU code would only be setting up a job (src/dst/len → registers) and polling status.
**Recommended first move:** find the InflateProcessor function, check whether it writes
job parameters to MMIO (hardware registers, likely kseg1 0xa.../0xb... or a COACH reg base)
and reads results back. If yes → it's hardware, and the device RAM-dump route (patch-and-flash,
see FIRMWARE_MAP.md §15/§18) is the reliable fallback. If the decode is actually in software,
isolate that function and emulate it per-chunk.

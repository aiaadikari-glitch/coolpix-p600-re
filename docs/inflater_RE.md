# P600 "Inflater" — Full Offline Reverse Engineering

Scope: the proprietary Zoran "Inflater" that compresses the three big Zcam
sections of `firmware.bin`. Goal was to reconstruct the format offline by
disassembling `Inflater.c` / `InflateProcessor.c` in the uncompressed Zboot
loader segment (file 0x205ef8, VA 0x84100000, 0x1b5a44 bytes).

Tooling added this session: `tools/zb.py` (raw-segment MIPS disassembly lib,
dual-window 0x84.. code / 0xc4.. data mapping), `tools/zdis.py`, `tools/zdis2.py`
(annotated function dumps). Call graph + string xrefs saved to
`analysis/zb_callgraph.json`, `analysis/zb_xref_str.json`.

---

## 0. Verdict (read this first)

- The Inflater **software** is fully reversed: a ThreadX task, a message queue,
  a 6-way dispatch, an OO stream pump, and a DMA driver. All addresses below are
  confirmed from disassembly.
- The **container + chunk framing** is fully reconstructed and verified against
  the data (see §3–§4).
- The **entropy decode itself runs in COACH hardware** (MMIO block @0xb9800000),
  not in software. There is **no software bit-decoder anywhere in the firmware**.
  So the exact bit-level encoding of the Huffman tables + LZ token stream is
  defined in silicon and **cannot be byte-reconstructed from firmware alone.**
- It is **not** zlib/DEFLATE/gzip and **not** plain LZSS — both ruled out
  empirically (§6). It is a Zoran-proprietary **explicit-table Huffman + LZ**
  codec (DEFLATE-family in spirit, incompatible bitstream).
- Practical path to the decompressed Zcam code remains the **live UART RAM dump**
  (§7).

---

## 1. Software architecture (all [confirmed] from disasm)

```
Loader (Boot.c)                 0x841e04dc   "[Loader] - Start/End"
  -> Inflater_Init              0x841e248c   creates task + "InflaterQueue"
  -> per-section loader         0x841df980   "[Load Segment %d]"
       -> load+decompress one   0x841e1dd0   reads ELF hdr, walks phdrs, posts msg
            -> queue send        0x841ca918   -> InflaterQueue (obj @0xc594a144)

Inflater task body              0x841e2608   "Segment Inflate"
  dequeues msg (0x841ca4e8), switches on msg.type (offset +0x38), 6-entry
  jump table @0xc41e4a94:
     type 0 -> 0x841e279c  (feed/open stream, IS_feed 0x841f297c)
     type 1 -> 0x841e2784  (stream step,       IS_b   0x841f28dc)
     type 2 -> 0x841e2754  (reply/continue)
     type 3 -> 0x841e26b4  (**inflate segment** -> IS_pump 0x841f24c0)  <<< the work
     type 4 -> 0x841e27cc  (stop: clears loop flag)
     type 5 -> 0x841e27b4  (0x841def20)
  type>=6 -> "Inflater: Unrecognized type", fatal spin.

Stream pump   IS_pump          0x841f24c0   InflateStream.c
  OO loop over an input object (s0) and a processor object (s5) via vtables
  ([s0+4],[s0+8],[s0+0xc],[s0+0x10],[s5+4]); watchdog 10,000,000 iters ->
  "Inflate stuck". Globals 0xc41f3fc8 / 0xc41f3fcc = bytes-in / bytes-out.

Stream data   InflateStreamData.c  init 0x841f3af0, vtable funcs @0xc41f3c04 etc.
  Presents the compressed input to the processor as raw (addr,len) buffers.
  It does NOT parse the chunk header in software -> the HW does.

Processor (HW driver)  InflateProcessor.c  (Os/Inflate/HwAcceleration/)
  IP_setup    0x841f2cd8   alloc 5 work buffers, register 2 done-ISRs (vec 0xc4,0x12d)
  IP_create   0x841f369c   build job from descriptor flags, program + kick
  IP_setaddr  0x841f2ac4   program scatter-gather DMA address/length regs
  IP_kick     0x841f334c   set control, trigger, poll status -> "Inflate stuck"
  IP_status   0x841f2c58   read status reg
```

## 2. Hardware inflate block — MMIO register map @0xb9800000

Reconstructed from the IP_* functions. This is a scatter-gather DMA-fed
decompression accelerator (COACH "Inflate" unit).

| Reg      | R/W | Meaning (reconstructed) |
|----------|-----|--------------------------|
| +0x00    | W   | Trigger / start (IP_kick writes to launch) |
| +0x04    | W   | setup (IP_setup / IP_feed) |
| +0x0c    | W   | setup (IP_setup) |
| +0x10    | W   | control = 2 (phase/mode) |
| +0x14    | R   | status/handshake (IP_status) |
| +0x18    | W   | enable bitmask (per-channel enables, built with `ins`) |
| +0x1c    | W   | current input segment (addr, from ctx) |
| +0x20    | W   | index reset = 0 |
| +0x24    | W   | scatter-gather descriptor feed (list of word addresses, looped) |
| +0x28/2c | W   | input/output buffer base (channel-selected by flag bit) |
| +0x30/34 | W   | input/output length (channel-selected) |
| +0x3c    | R   | completion status; polled until `(reg & 0xfff)==0xa0` = done |

Constraints found in code: input buffers must be word-aligned
("Input buffer size doesn't meet alignment requirement", InflateProcessor.c:0x44b).
No "format/mode" register is ever written -> the HW implements **one fixed
format**, selected by nothing. Decode is driven entirely by DMA + IRQ; the CPU
never touches the bitstream (0 shift instructions in the whole inflate cluster).

## 3. Container format (fully reconstructed, [confirmed] from 0x841e1dd0)

`firmware.bin` is a sequence of flash sections. Each compressed section is
introduced by a tiny **marker ELF** (ELF32-MIPS-LE, ET_EXEC, e_entry 0x80000600,
0x34-byte header + program headers, no section headers). The loader
(0x841e1dd0) reads the 0x34-byte ELF header, then each 0x20-byte program header:

```
PT_LOAD phdr:
  p_offset  -> compressed blob position (relative to section base)
  p_vaddr   -> decompressed load address (dest)   [p_paddr = uncached mirror]
  p_filesz  -> compressed size
  p_memsz   -> decompressed size
  p_align   -> 4
```

For each PT_LOAD it posts a type-3 inflate message
`{src = base+p_offset, dst = p_vaddr(+window bits), comp = p_filesz, decomp = p_memsz}`.

The three Zcam sections (from their marker ELFs):

| Sec | comp@ (file) | p_filesz   | p_memsz    | load vaddr / paddr      |
|-----|--------------|-----------:|-----------:|-------------------------|
| 1   | 0x3c0364     | 0x264140   | 0x426c00   | 0x842b5b00 / 0xc42b5b00 |
| 2   | 0x6244f8     | 0x25aa88   | 0x458600   | 0x846dc780 / 0xc46dc780 |
| 3   | 0x87efd4     | 0x0b39f0   | 0x101500   | 0x84b34e00 / 0xc4b34e00 |

## 4. Chunk format (reconstructed + verified against data)

The compressed blob is a sequence of independently-coded **chunks**. Verified on
section 3 (38 chunks measured): `chunk_total = 12 + table_size + comp_size`, and
`gap_between_02_markers - comp_size = table_size` is consistent at 1304-1720 B.

```
struct chunk {               // little-endian
  u32 magic;        // 0x00000002  = compressed (Huffman+LZ) chunk
  u32 decomp_size;  // bytes this chunk expands to
  u32 comp_size;    // size of the entropy-coded payload (bytes)
  u8  tables[T];    // ~1.3-1.7 KB, LOW entropy (3.2-3.9) = Huffman/coding tables
  u8  payload[comp_size]; // HIGH entropy (~7.1 b/byte) = entropy-coded LZ stream
};                  // next chunk follows immediately
```

Entropy proof (chunk 0): bytes 0x000-0x600 = 3.2-3.9 (tables), 0x600-0x2f00 =
~7.1 (payload), drop back to ~3.1 at 0x2fac where chunk 1's tables start.

Per-chunk decomp/comp ratio tracks content: ~2.0-2.7x on code chunks, ~1.03x on
the incompressible resource tail. The incompressible tail chunks use a different
magic (not 2), which is why an `02 00 00 00` scan only covers ~62% of the blob.

## 5. Why offline bitstream reconstruction is blocked

The decode of `tables[]` + `payload[]` is performed by the COACH hardware inflate
unit (§2). The firmware only: (a) DMAs the raw chunk bytes into the HW input,
(b) programs addresses/lengths/enables, (c) triggers, (d) waits for the done IRQ.
There is no software that interprets a single bit of the payload. Therefore the
exact table encoding (how code lengths are stored), the bit order, and the LZ
token layout are not present anywhere in the image and cannot be derived from it.

## 6. What was ruled out (empirical)

- zlib / raw-DEFLATE / gzip at every offset 0-0x30 x 6 window sizes: all reject.
  (So NOT RFC-1951 compatible, despite the "inflate" naming.)
- Classic LZSS incl. Okumura 4K-ring (N=2048/4096/8192, F=18/34/66, thresh 1-3,
  both bit orders, both flag polarities, 3 token packings): no parameter set
  yields valid MIPS code (ring-prefill never referenced -> false positives only).
- No public tool decodes Zoran COACH firmware compression (confirmed via search;
  COACH-6 data book is "Applications & Features" only, no inflate register spec).

The weak overall ratio (~1.43x) + the ~1.5 KB low-entropy table per chunk ==
explicit-table Huffman + LZ. Generic DEFLATE fails because Zoran encodes the
tables and packs bits their own way; raw LZSS fails because there IS a Huffman
layer.

## 7. Paths forward

1. **Live UART RAM dump (reliable).** Console already enabled (HceGetMonitorType
   = 0x21, UART0 @115200, no patch). At boot the HW inflates the 3 sections to
   0x842b5b00 / 0x846dc780 / 0x84b34e00. Dump those ranges from the running
   camera -> exact decompressed Zcam code. Needs a 3.3V UART hookup + opening the
   camera. This is the recommended route for the RAW/AF work.
2. **Decode the tables[] offline (research, uncertain).** The tables are explicit
   and low-entropy, so the header grammar is parseable. If the table format can
   be decoded (code-length lists -> canonical Huffman), the payload MIGHT follow
   once the LZ token format and bit order are guessed and validated against known
   decompressed bytes. Without a reference decoder or a known-plaintext oracle
   this is a large, uncertain effort — best seeded by (1) (dump one chunk's
   output to use as ground truth, then fit the decoder).
3. **Zoran SDK / HW spec.** A COACH 12/14 register manual or SDK would give the
   inflate unit's format directly. Not public so far.

---

## 8. Chunk table[] structure — deeper analysis (2026-11-28)

Pushed on the per-chunk `tables[]` (the low-entropy ~1.5 KB header). Findings —
the table is an **array of u32 little-endian entries** (chunk0 sec3: 392 entries;
chunk1: 399). It is a **canonical-Huffman flat decode table**, not raw symbol data:

- **Structural vs per-chunk split:** comparing chunk0 vs chunk1 aligned entries,
  `287/392` share bits `[12:]` and `197/392` share bits `[8:]`. I.e. the **upper
  bits are the Huffman tree (code/length) — nearly identical across chunks because
  both are MIPS code with similar symbol statistics — and the low ~8–12 bits carry
  the per-chunk symbol.** Example idx5–7: chunk0 `0x2b494/0x2b394/0x2b294` vs
  chunk1 `0x2b4a4/0x2b3a4/0x2b2a4` — identical `>>12`, differing low byte.
- **Flat direct-lookup signature:** entries occur in **power-of-2 consecutive
  duplicate runs** (×1, ×2, ×4) — the hallmark of a direct-indexed decode table
  where a code of length `L` fills `2^(root-L)` adjacent slots (zlib
  `inflate_table` style). So short codes repeat 4×/2×, longest codes appear once.
- **Symbol list:** the table tail (and scattered singletons) are pure `<0x100`
  byte values (e.g. idx361-391: `6b 5b 3f db 03 1f 6f 7b 8b ...`) — the literal
  symbol alphabet.
- **Config field:** chunk `+0x10` is near-constant across all chunks
  (`0x00069801` / `0x0006a001`) — a codec parameter (window/mode), not data.
- Entry layout appears multi-level (a root table + sub-tables for long codes); the
  exact `(op,bits,val)` field packing and sub-table linkage were not pinned down.

**Ruled out at table level:** entry != simple (sym=low byte, len=sentinel(high))
— produces out-of-range lengths. It is a built lookup table, not a symbol-ordered
code-length list, so the payload decode needs the table's exact index/consume
semantics.

**What this means:** the codec is confirmed **canonical Huffman + LZ** with the
Huffman decode tables shipped explicitly per chunk (so they ARE in the firmware),
but the payload bit decode (how the table is indexed, bits consumed, and LZ tokens
formed) is executed by the HW and is the missing piece. The practical unlock is a
**single ground-truth chunk** (one UART RAM-dump of a decompressed region): with
known input+output for one chunk, the table interpretation and payload grammar can
be fitted and verified directly, then generalized. Absent that oracle, the exact
bitstream is not recoverable from static analysis alone.

---

## 9. CRACKED — offline decode confirmed (2026-11-28)

The Inflater was fully cracked offline (external work by "GPT Astra", in
`inflater/`), and independently VERIFIED here. This supersedes the
"not reconstructable offline" conclusion in §5/§7 — that inference was wrong.

**The codec is DEFLATE semantics** (literal / length / distance / end-of-block,
standard length bases 3–258, canonical RFC-1951 symbol ordering) with Zoran-specific
(a) table serialization, (b) chunk framing, (c) numeric extra-bit packing, and a
32 KiB LZ history that continues ACROSS chunk boundaries within a section.

Corrected chunk header (16 bytes): `u32 type(=2); u32 expanded_size; u32
stored_payload_size; u16 litlen_table_bytes; u16 dist_table_bytes`. Then the two
tables, then the payload. Payload bits are read MSB-first in increasing byte order
(no word-swap). The ~1.5 KB "tables" we found ARE the serialized canonical Huffman
codebooks (lit/len + distance) — §8 was on the right track.

**Two things that had blocked me:**
1. **Residual XOR mask in 8× 64 KiB blocks** of `p600_decrypted.bin` (file offsets
   0x3e0000,0x400000 = ^0x5f; 0x7a0000,0x8f0000,0x900000,0x910000,0x920000,0x930000
   = ^0x11). Recovered from known chunk boundaries (`byte ^ 2`). This is why an
   `02 00 00 00` scan only covered ~62% — the tail chunks were masked. **Root cause:
   our T3 cipher table has 8 wrong entries** (index = (off>>16)&0xff): T3[0x3e],
   T3[0x40] off by 0x5f; T3[0x7a],T3[0x8f..0x93] off by 0x11. Fixing these 8 bytes in
   `analysis/p600_key.json` makes re-decryption byte-exact (important for repack).
2. The table **serialization grammar** (tag 0/1/3 node encoding) — fully documented
   in `inflater/inflater_format.md`.

**Outputs (verified):** `inflater/zcam_section_{1,2,3}.bin`, load at
0x842b5b00 / 0x846dc780 / 0x84b34e00. Sizes 0x426c00 / 0x458600 / 0x101500 (exact).
SHA-256 736ffee7… / b986d0c2… / 2767c56b… (all match).

**Independent verification done here (not relying on their scripts):**
- Plaintext witness A: `s1[0x134f00:+176]` == firmware plaintext `dec[0x252e58:+176]`
  == the string "Failed assertion `%s' at line %d of `%s'". 176 contiguous bytes.
- Plaintext witness B: `s2[0x1b0200:+272]` == `dec[0x37363c:+272]` (MIPS, starts
  `0800e003 1800bd27 27c4063c`). 272 contiguous bytes.
- Section 3 head = `27bdffd0 afb20020 afb1001c 00a09021` (MIPS prologue).
- `jr ra` (0x03e00008) aligned counts: 13177 / 6186 / 2558 — match.
A 176- and 272-byte match to independent plaintext is conclusive proof of correctness.

**Impact:** 100% instruction-level coverage of the image is now available. The Zcam
camera app (capture pipeline, AF, sensor, Bayer→YUV, IPU) can be disassembled from
the three decoded images — directly enabling the RAW-tap and AF work (map §9/§13).
Tool: `inflater/p600_inflate.py` (stdlib-only; reusable for v1.0 once obtained).

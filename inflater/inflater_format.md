# Nikon COOLPIX P600 Inflater bitstream

The three Zcam sections of the P600 v1.2 image decode offline. Each chunk supplies two hardware lookup tables encoding canonical DEFLATE alphabets. The payload uses DEFLATE literal, length, distance and end-of-block semantics. CODEC-specific details are the table serialization, the chunk framing and the packing of numeric extra bits. The 32 KiB LZ history continues across chunk boundaries within each section.

## Reproduce

From the directory containing the two Python scripts, run the following commands. Both use the Python 3 standard library.

```sh
python3 p600_inflate.py ../analysis/p600_decrypted.bin decoded
python3 verify_with_zlib.py ../analysis/p600_decrypted.bin decoded
```

The first command writes three flat memory images. Load each as MIPS32 little-endian at the address below. The input tested was 48,496,896 bytes with SHA-256 `b18d357371de9e798e602e29255c24782b675ea8cf13a1e6af43974cb84192c8`. The command-line extractor uses the three v1.2 section offsets. Its `decode_section` function also accepts a single, already unmasked compressed section and its expected output size.

| Output | Load VA | Chunks | Output bytes | SHA-256 |
|---|---:|---:|---:|---|
| zcam_section_1.bin | `0x842b5b00` | 202 | `0x426c00` | `736ffee7b482e34524d34792099efd0c4a8398c1e12ea43b9bd1e5be878f1f40` |
| zcam_section_2.bin | `0x846dc780` | 212 | `0x458600` | `b986d0c22166eb939e8aa8416f45d22ee03817f961e55e7b6bbcf91b5f738966` |
| zcam_section_3.bin | `0x84b34e00` | 64 | `0x101500` | `2767c56b47928df45dab3d32fb0d02a2cf545f78704b2e01a1787a0066143121` |

## Header and input correction

All 478 chunks have type 2. Walk each section from its supplied PT_LOAD start to its exact stored end. Each chunk begins with this 16-byte little-endian header.

| Offset | Type | Field |
|---:|---|---|
| 0 | u32 | Type, always 2 in this corpus |
| 4 | u32 | Expanded byte count |
| 8 | u32 | Stored payload byte count, including padding |
| 12 | u16 | Literal/length table byte count |
| 14 | u16 | Distance table byte count |

The two tables follow the header, then the payload. For section 3 chunk 0, the header starts at `0x87efd4`, the literal/length table at `0x87efe4` (0x594 bytes), the distance table at `0x87f578` (0x88 bytes), the payload at `0x87f600` (0x2980 bytes), and the next header at `0x881f80`. End-of-block consumes 83,951 bits through the final Huffman symbol, leaving 1,041 zero bits in this payload. All payload bits following end-of-block in this image were zero.

The supplied decrypted file retains a constant XOR in eight 64 KiB blocks within the three compressed sections. At a known chunk boundary the first byte gives the mask as `input_byte ^ 2`. The other three type bytes independently confirm it. Walking by header sizes supplies multiple checks per block. Apply the mask to the **whole intersecting block**, including payload bytes of a chunk whose header lies in a neighboring block. The extractor does this in memory.

| 64 KiB block starts, absolute file offsets | XOR |
|---|---:|
| `0x3e0000`, `0x400000` | `0x5f` |
| `0x7a0000`, `0x8f0000`, `0x900000`, `0x910000`, `0x920000`, `0x930000` | `0x11` |

For example, the section 3 header at `0x8f0284` starts with `13 11 11 11`. Applying `0x11` yields `02 00 00 00`. This accounts for the previously missing tail chunks. Section 3 walks to `0x9329c4` and its chunk sizes sum to the ELF's exact output count.

## Lookup table grammar

Both tables are arrays of little-endian 32-bit words. Start at word index 0 of each table. In the notation below, `tag = w & 3`, `v = (w >> 2) & 511`, `a = (w >> 11) & 15`, and `b = w >> 15`. All indices are in **words from the beginning of the current table**. Three tags occur in the sample.

**Tag 1, run branches.** For each `n` from 1 through `a`, child `v+n` has prefix `n` zeros followed by a one if `n < a`. For each `n` from 1 through `b`, child `v+a+n` has prefix `n` ones followed by a zero if `n < b`. At either cap the run itself is the full branch prefix. Recurse into the selected child.

**Tag 0, indexed lookup.** Peek `a` bits as a big-endian unsigned number `k` and select child `table[v+k]`. For an internal child consume all `a` bits and recurse. For a leaf, the number of prefix bits consumed at this lookup is `b + child.b - (child.a >> 1)`. Shorter codes occupy consecutive replicated slots. The subtracted term counts numerical length extra bits, which the payload decoder reads separately.

**Tag 3, leaf.** The leaf's value and field `a` describe the symbol. In the literal/length table, `a=0` makes values 0–255 literal bytes and value 256 the end-of-block symbol. Odd `a` selects a match with length `v + read(a >> 1)`. The bases are the standard DEFLATE length bases 3 through 258. In the distance table all leaves have `a=0`.

For example, section 3's first table begins with `0x00069801`, a tag-1 node with caps 3 and 13. Prefix `000` selects word 3, `0x0000080f`, which means a match of length 3. Prefix `0010` reaches literal zero. Reconstructing both codebooks by this grammar yields canonical RFC 1951 symbol ordering in all 956 tables.

## Payload and LZ history

Read bytes in increasing file address order, bit 7 first in each byte. Read the same way for Huffman prefixes and numerical extra fields. On section 3 chunk 0, reversing bytes inside each 32-bit word before reading MSB-first produces an impossible distance of 7 at output offset zero. In file byte order the first four decoded bytes are `d0 ff bd 27`.

After a match length, decode a symbol from the distance table. For its stored value `v`, the numerical extra width is `e = v >> 2`. The distance base is `v+1` for `v < 2` and otherwise `1 + ((2 + (v & 1)) << e)`. Add the next `e` bits to that base. Copy from that many bytes behind the write position, allowing overlap. Equivalently, the RFC distance symbol number is `2*(v >> 2) + (v & 3)`.

Start a section with empty history. At a chunk boundary replace both tables, discard payload padding, and retain up to 32,768 output bytes of history. In section 3 chunk 1, after just 11 output bytes, a length-3 match requests distance 3,848. Resetting history here makes a valid back-reference impossible. Enforce both the end symbol and the declared expanded length per chunk.

## Validation evidence

- The native decoder consumed every chunk through its end symbol and matched every chunk and ELF output size. The separate verifier shares the table parser, checks every prefix against DEFLATE's canonical assignment, writes a standard dynamic header, and repacks the extra fields and bit order. Python's stock zlib then performs Huffman decoding and all length/distance copies independently. It reproduced every output byte in all 478 chunks.
- Section 3 begins with the aligned words `27bdffd0 afb20020 afb1001c 00a09021`, a stack frame allocation, two register saves and a register move. Sections 1, 2 and 3 contain 13,177, 6,186 and 2,558 aligned instances of `03e00008` (return through `ra`), respectively. Sections also contain data, so instruction counts cover only one observable feature of each flat image.
- The uncompressed Zboot segment supplies two offline plaintext witnesses. The 176 bytes at section 1 output offset `0x134f00` equal input file offset `0x252e58` and begin with assertion text. The 272 bytes at section 2 output offset `0x1b0200` equal input file offset `0x37363c` and begin with MIPS words `03e00008 27bd0018 3c06c427`. These checks compare against bytes outside the compressed sections.
- Hardware RAM was unavailable for a device-to-file comparison. The three hashes above identify the exact offline outputs used in these checks.

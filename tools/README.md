# tools/

Run everything from the repository root, after `python3 tools/setup_from_official.py <dmg>`.

## Start here
| Tool | What it does |
|---|---|
| `setup_from_official.py` | One command: official DMG -> exact key, decrypted image, all unpacked sections, symbol map (each step SHA-256 checked). `--db` also runs `build_db.py`. |
| `check_image.py` | **Pre-flash checker.** Header rules, updater byte sum, full decode of every changed section, Huffman tables unchanged, stock chunk padding rule, no stray byte changes. Correctly fails stage 2 and stages 3d/3e. |
| `disz.py` | Named MIPS disassembler: `python3 tools/disz.py <Symbol or 0xADDR>` (needs capstone). |
| `nrw_info.py` | Structure of a P600 .NRW: IFDs, embedded thumbnail/preview JPEGs, CFA strip. |
| `dmg_extract.py` | Read-only UDIF/HFS+ extractor (nothing in the image is executed). |

## Building patches
| Tool | Status |
|---|---|
| `build_raw_menu_patch.py` | Stage 3b, **works on the camera**: RAW (NRW) + Fine in the shooting menu. |
| `build_stage3c.py` | Stage 3c: Fn popup with all 5 qualities (built-in icons), RGGB CFA tag. Passes `check_image`, never flashed. |
| `build_raw_patch.py` | Stage 3 (crashes when the Fn popup opens); also holds shared helpers (exact key, keystream, updater checksum). |
| `build_stage3d.py` | Stages 3d/3e. **3e bricked the camera.** Now aborts at the offending chunk (padding rule). Kept as a record. |
| `zrecode.py` | Token surgery on one chunk with its own Huffman codes (the 3b/3c method). |
| `zopt.py` | Whole-chunk optimal re-parse. **Caused the brick** (output too short for the chunk's stored size). |
| `mips_asm.py` | Small MIPS32 encoder, self-tested against stock instruction words. |
| `repack.py`, `cipher.py` | Early decrypt/edit/re-encrypt helpers (`cipher.py` uses the older key file). |

## Analysis helpers (early-stage, kept for reproducibility)
`decrypt_v2.py` / `recover.py` (key recovery from padding), `decrypt_p600.py`, `cipher_id.py`,
`t1cmp.py`, `ecbmap.py`, `entropy.py`, `structure.py`, `regions.py`, `carve.py`, `modmeta.py`
(container triage); `build_db.py` (function DB), `secs.py` (section table), `xref.py`, `disfn.py`,
`disrange.py`; `zb.py`, `zdis.py`, `zdis2.py`, `emu_inflate.py` (Zboot/Inflater reverse
engineering; `emu_inflate.py` is the abandoned emulation approach). Several of these expect files
from the very first decryption pass and may need paths adjusting.

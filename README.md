# Nikon COOLPIX P600 firmware: reverse engineering, RAW unlock, and one brick

Hobbyist reverse engineering of the Nikon COOLPIX P600 (2014 superzoom; Zoran COACH SoC,
MIPS32 little-endian, ThreadX + Linux). Everything here was worked out from Nikon's public
firmware update, plus tests on the author's own camera.

- **Confirmed:** the update file's encryption, container, integrity check and compression, all
  reversed. A fully reproducible unpacking pipeline. A working **RAW (NRW) capture unlock**,
  tested on the camera. A pre-flash checker that predicts the camera's real behaviour.
- **Lesson learned:** a later build (stage 3e) bricked the camera. The cause and the lessons are
  in [docs/POSTMORTEM_stage3e_brick.md](docs/POSTMORTEM_stage3e_brick.md).

> **No Nikon code or data is in this repository.** You download the official update from Nikon
> yourself, and `tools/setup_from_official.py` rebuilds every derived file from it, checking each
> step against a published SHA-256.
>
> **Flashing modified firmware can permanently brick your camera. It did ours.** Nothing here is
> endorsed by, or affiliated with, Nikon or Zoran. Use at your own risk.

## Quick start

```bash
pip install numpy capstone            # capstone only for the disassembler
```

```bash
python3 tools/setup_from_official.py path/to/F-P600-V12M.dmg
```

```bash
python3 tools/disz.py fSTO_OnPreParseImage
```

The setup takes about ten seconds. It writes the exact key, the decrypted image, every unpacked
section and the symbol map into `analysis/` (git-ignored). Add `--db` to also build the
function cross-reference database (`analysis/functions.json`).

## What is confirmed

| Topic | Result | Where |
|---|---|---|
| Encryption | XOR keystream `T1[i&ff]^T2[(i>>8)&ff]^T3[(i>>16)&ff]` from byte 0x20. The exact tables are the camera's own `g_ucFRM_ScrambleTable`, bootstrapped from the image's padding. Exact round-trip proven. | `tools/setup_from_official.py`, `tools/cipher.py`, docs/FIRMWARE_MAP.md §2 |
| Update integrity | The menu updater checks model "P600", header shape, and a **32-bit byte sum** of the payload. No signature, no version check. Proven on the camera: stage 2 (sum not fixed) was refused, and 3b (sum fixed) was accepted. | `tools/build_raw_patch.py` (`menu_checksum`) |
| Container | Marker ELFs per section; boot header; section map | docs/FIRMWARE_MAP.md §3, §19 |
| Compression | Zoran HW "Inflater" = DEFLATE semantics with a custom table serialisation and chunk framing; 32 KiB history across chunks. The decoder is cross-checked with stock zlib on all chunks. | `inflater/` |
| Chunk framing rule | `stored*8 == roundup(bits_used + 65, 1024)` on 787/787 stock chunks; breaking it is the most likely cause of the brick | `tools/check_image.py`, post-mortem |
| Symbols | An nm-style linker map inside the resource volume: ~121k names | `tools/setup_from_official.py` |
| RAW capture | Hidden in the firmware (shared Coolpix code). Stage 3b adds "RAW (NRW) + Fine" to the shooting menu. **Tested: writes a 4624×3472 12-bit RAW file.** | `tools/build_raw_menu_patch.py`, docs/RESEARCH_LOG.md |
| NRW format | A Zoran TIFF: 160×120 thumbnail, 4000×3000 JPEG preview, uncompressed 12-bit CFA. The CFA tag says BGGR but the data is RGGB. | `tools/nrw_info.py`, docs/functionality_map/subsystems/capture_raw.md |
| Sensor gain | ISO 100 = analog gain code 0 = 1.0× (Sony-style `2048/(2048-code)` table). A true sub-100 ISO is not available. | docs/RESEARCH_LOG.md |

## Builds and their status

The builds are produced by the scripts from your own official file. Run
`python3 tools/check_image.py <build>` before flashing anything.

| Stage | Script | Status |
|---|---|---|
| 1 | official v1.2 | flashed, OK |
| 2 | (manual 1-byte change) | camera refused it ("update error"); `check_image` also fails it |
| 3 | `build_raw_patch.py` | flashed; crashes when the Fn RAW popup opens (missing icon files) |
| **3b** | `build_raw_menu_patch.py` | **flashed, works** (RAW + Fine in the shooting menu) |
| 3c | `build_stage3c.py` | passes `check_image`; **never flashed** |
| 3d / 3e | `build_stage3d.py` | **3e bricked the camera.** The script now refuses to build them (padding rule). |

## Repository map

- `tools/`: everything we wrote (see [tools/README.md](tools/README.md))
- `inflater/`: the P600 Inflater decoder, the zlib cross-check, and the bitstream spec
- `docs/FIRMWARE_MAP.md`: the firmware atlas
- `docs/functionality_map/`: subsystem write-ups (sensor, IPU, 3A/AF, capture/RAW, face
  detection, display, movie, lens, storage, Wi-Fi/Linux, UI/boot)
- `docs/RESEARCH_LOG.md`: the chronological working log, including wrong turns
- `docs/inflater_RE.md`, `docs/raw_noise_sharpness_research.md`, `docs/feature_targets.md`
- `docs/POSTMORTEM_stage3e_brick.md`, `docs/brick_recovery.md`: what went wrong, and the
  recovery analysis (service modes, strap, burner `DownloadCard`)

## Credits

Work by the camera's owner with AI assistance. The Inflater bitstream was cracked with GPT
Astra (Open AI), see `inflater/`. Claude Opus 4.8 and 5.5(Anthropic) did the rest of the analysis, tooling and the
3b–3e builds. Prior art that helped: Simeon Pilgrim's and the Nikon Hacker community's Nikon
firmware work, and ea/lytro_unlock (Zoran COACH).

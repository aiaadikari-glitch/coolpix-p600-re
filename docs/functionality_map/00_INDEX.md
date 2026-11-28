# Nikon COOLPIX P600 — Firmware Functionality Map (INDEX)

Purpose: a cached, code-grounded knowledge base so any future question like
"how does face detection work?" can be answered **without re-doing any decoding**.
All decryption, decompression, symbolization and indexing is already done and
cached in this folder.

## What is cached (the backbone — don't redo)
- `analysis/p600_decrypted.bin` — full decrypted firmware (48,496,896 B).
- `analysis/zcam_decoded/zcam_section_{1,2,3}.bin` — decompressed app code
  (= firmware sections 2/3/4), load addrs 0x842b5b00 / 0x846dc780 / 0x84b34e00.
- `analysis/symbols.json` — 102,662 (address, name) pairs from the linker map.
- `analysis/functions.json` — per-function DB: 52,681 functions, each with
  {addr, name, section, size, srcfile, callees[], refs[], strings[], hwregs[]}.
- `analysis/feature_targets.md` — AF / RAW / capture function shortlists.
- `tools/disz.py` — named MIPS disassembler (give it a symbol name or 0xADDR).
- `tools/build_db.py`, `tools/cipher.py`, `inflater/p600_inflate.py` — the
  decrypt/decompress/index pipeline (re-runnable, but outputs are already here).

## How to answer a "how does X work?" question (future agent recipe)
1. Read `01_architecture.md` for the system frame + hardware peripheral map.
2. Open the relevant `subsystems/<name>.md` (written narratives, grounded in code).
3. For detail: grep `analysis/functions.json` / `analysis/symbols.json` for the
   feature's names; run `python3 tools/disz.py <FunctionName>` to read the code.
4. Hardware angle: the MMIO page in `01_architecture.md` names the driver funcs.

## Subsystem docs (all written)
- 01_architecture.md       — SoC, dual-OS, memory/section map, full MMIO->driver hardware map
- subsystems/sensor.md      — CMOS sensor + SDI, frame queue, optical-black/BLC
- subsystems/imaging_ipu.md — IPU pipeline + Path pass-graph (Bayer->YUV->NR/Imc->IDRC->scale)
- subsystems/3a_autofocus.md— AF contrast hill-climb, AE (APEX), AWB (CDSC); HW stats engine
- subsystems/capture_raw.md — still-capture STL sequence, RAW Bayer path, Exif/MakerNote, DCF
- subsystems/facedetect.md  — FDTA HW detector + FFC task; smile/blink/red-eye
- subsystems/display.md     — VOPU/OSD/LCD panels/HDMI/CVE, GDI, slot-machine routing
- subsystems/movie.md       — DirectMovie filter graph, H.264/MJPEG, RIFF/AVI, DMA
- subsystems/zoom_lens.md   — DirectMotor steppers (zoom/focus), aperture/iris control
- subsystems/storage_fs.md  — FileX FAT, DirectFs IPC API, DCF naming, SD/NAND drivers
- subsystems/wifi_linux.md  — Linux bring-up, Wi-Fi driver, PTP/IP, Eye-Fi
- subsystems/ui_boot.md     — App boot/init, slot-machine (SMDB) modes, UI commands, flash update
- subsystems/imaging_libs.md— fw5 libs: jpegz/libpng/FreeType/Morpho stabilizer + HW inflate

- subsystems/languages.md   — 36 language menu entries (35 distinct + PT BR/PT), Higlyph fonts, no Sinhala

Lower-level image format / repack history: see FIRMWARE_MAP.md and NOTES.md
(cipher, DEFLATE codec, residual-XOR, flash integrity, update path).

# HANDOFF — Nikon COOLPIX P600 will not boot after flashing a modified firmware (recovery needed)

You are joining a hobbyist reverse-engineering project on the owner's own Nikon COOLPIX P600
(Zoran COACH SoC, MIPS32 little-endian, ThreadX app + Linux for Wi-Fi). The project is this
repository (start with `README.md`, `docs/RESEARCH_LOG.md`, `docs/FIRMWARE_MAP.md`). Another
agent (Claude) is working on the same problem in parallel; write your findings to
`analysis/report/brick_recovery_<yourname>.md` and do not overwrite other files.

**Do not ask the owner to flash, short, or open anything until you have written down why it is
safe.** The camera is currently not starting; the next mistake must not make it worse.

---

## 1. What happened

| Stage | File (in `patches/`) | Result on the camera |
|---|---|---|
| 1 | official v1.2 (`firmware/stock/extracted/P600Update/firmware/firmware.bin`) | OK (camera v1.0 -> v1.2) |
| 2 | 1 byte changed, checksum not fixed | "update error", camera fine (verify-before-burn) |
| 2b | header label only | installs, OK |
| 3 | Fn popup byte | installs; crashes only when that popup opens |
| 3b | `stage3b_raw_menu` (3 bytes in fw5 chunk 240, token surgery) | **works**, boots, RAW capture OK |
| 3e | `stage3e_raw_playback_BRICKED_do_not_flash` (md5 5fea3695d0d1d25606fdb1fd0085b262) | **installed ("done"), now dead** |

Symptoms after 3e, with a fully charged battery and no SD card:
- Power button: the power lamp lights briefly, then goes off. No screen, no lens movement, no beep.
- Plugging into USB (Mac) or the wall charger: same short lamp flash. Before, the camera would
  beep and the charge lamp would blink (charge mode is run by the main app firmware). The Mac
  sees **no USB device** (`system_profiler SPUSBDataType` shows nothing Nikon).
- So it dies early, in start-up code common to every mode (shooting, playback, charge, USB).

## 2. Most likely root cause (please confirm or refute)

Stage 3e changed five compressed chunks. Four used "token surgery" (`tools/zrecode.py`, the
3b method). One — **fw5 chunk 232** — was fully re-tokenised by a new optimal-parse encoder
(`tools/zopt.py`), which made its bitstream ~1,700 bits shorter than stock while the chunk's
stored payload size (header field) was kept unchanged.

**Stock invariant (holds for 787 of 787 chunks in fw2..fw6 + data):**

    stored_payload_bytes * 8 == roundup(bits_used_through_EOB + 65, 1024)

i.e. the stock encoder leaves 65..1088 bits of zero padding and pads to a 128-byte unit.
In 3e, chunk 232 has `bits_used = 91951`, `stored = 11776 B` (rule would give 11520 B):
**2257 bits of padding — one whole 128-byte unit more than the rule allows.** All other changed
chunks obey the rule. 3b's changed chunk obeyed it too.

Hypothesis: the Zboot loader / hardware inflater advances to the next chunk using the consumed
position rounded up (the rule above), not the header's stored size. It then lands 256 bytes
early inside chunk 232's zero padding, reads a zero "chunk header" (type 0 ->
`Inflater: Unrecognized type`), and the boot aborts before the app starts.

Things already checked offline for 3e (all fine): every Huffman code used by the new chunks
also occurs in the stock stream of the same chunk; max match distance (32272) and cross-chunk
reach are within stock ranges; overlapping copies / len-258 / dist-1 matches all occur in stock;
our decoder decodes every section to exactly the intended bytes; no pointer anywhere (all
sections decoded with the exact key, incl. data segment and fw6) refers into the reused block;
the only boot-time code edit (CFA pattern bytes in `ApsDngCreate`, run from `AppInit`) just
stores different constants.

**Task A — verify the cause** by reversing how the loader walks chunks:
`Zcam/Zboot/Inflater/Inflater.c`, `Os/Inflate/StreamHandling/InflateStream.c`,
`Os/Inflate/HwAcceleration/InflateProcessor.c` in the uncompressed Zboot segment
(file 0x205ef8 -> VA 0x84100000, size 0x1b5a44; use the exact-key decrypt, see §5).
Known anchors (FIRMWARE_MAP.md §19): InflaterQueue task, 6-entry dispatch table @0xc41e4a94
(type 3 -> `IS_pump` @0x841f24c0), section loader @0x841e1dd0, HW block MMIO 0xb9800000
(+00 trigger, +10/+18 control, +24 SG descriptor feed, +28/+2c base, +30/+34 length,
+3c status, done when `&0xfff == 0xa0`). Question: does the next chunk offset come from the
header's stored size, or from a HW "consumed" count (128-byte bursts)? What happens on error
(halt / power off / retry / fall back)?

## 3. Recovery — the real goal

The main app (fw2..fw6) never starts, so the normal SD-card update menu is unreachable.
Everything that runs before the failure is unmodified: boot ROM, the first-stage boot stubs
(mod09..mod12, file 0x156c710.., entry 0xbfc08000), mod02/Zboot (fw1) and mod00.

**Task B — find any recovery path, cheapest first:**
1. **Software fallback:** does Zboot or the boot stub fall back to a second copy (boot header
   has MainAddr/Size +0x0/+0x8 and AltAddr/Size +0x10/+0xc; strings `Restore boot header from
   recover area`, `InitRecoverSection`, `PrintRecoverHeaderProperties`) when a section fails?
   Did the update overwrite the Alt copy too? Is there any key-held-at-power-on check?
2. **Service / burn mode without opening:** `BurnMain` (mod00, VA 0x80010b14 = sym 0xc0010b14)
   reads the boot-mode word at **0xbfc37dfc** (on-chip SRAM): if `& 0x1000` -> mode 0x1c,
   else mode = bits[7:2]; if < 0x24 jump table @0xc00a96b8 -> `DownloadCard` (0xc001991c),
   `DownloadUart` (0xc0010940), `DownloadUsb` (0xc001c484); else print and return.
   Who writes 0xbfc37dfc — the mask ROM from strap pins, or the boot stub (mod09-12) from GPIOs
   or buttons? Can any button combination, USB state or SD-card content select a download
   mode? (GPIO data reg 0xb0802024 is read but not used for the choice.)
3. **SD-card service download:** what exactly does `DownloadCard` look for (FileX, an `.ELF`
   on the card — file name, folder, format)? How is the payload checked (`BurnHash*` = plain
   MD5 over all but the last 16 bytes; flag at burn header +0x3c / 0x55aa @+0x3e)? Can stock
   v1.2 be repackaged into that format?
4. **USB download:** `DownloadUsb` / `UsbProtocol.c` / `UsbOnWriteFlashBurst` — VID/PID it
   enumerates with, command format — so a host tool could send stock firmware.
5. **Hardware routes (last resort, needs opening the camera):** UART0 console is enabled at boot
   (115200 8N1, `HceGetMonitorType` returns 0x21) — likely prints exactly where boot fails;
   pad location unknown. Strap pin(s) that set the burn mode. COACH-6 ROM boot sources reported
   as UART/USB/SD/MMC/CF (FCC data book).
6. Mention Nikon service (firmware rewrite) as an option with its trade-offs.

Deliver: a ranked list of recovery options with evidence (addresses, disassembly), exact steps
for the owner, and the exact file(s) they would need (prefer the official v1.2 image — known
good on this camera).

## 4. Image format essentials (all reversed and verified)

- `firmware.bin` = 48,496,928 B. Bytes 0..0x1f plaintext label `"P600\0..\0 Ver.1.x"`; the rest
  XOR: `out[i] = in[i] ^ T1[i&ff] ^ T2[(i>>8)&ff] ^ T3[(i>>16)&ff]`, tables in
  `analysis/p600_key_exact.json` (camera's own `g_ucFRM_ScrambleTable`). The older
  `p600_key.json` / `p600_decrypted.bin` have 27 wrong T3 entries — do not use them for exact work.
- Menu updater check (fw6, `fFRM_*`): header[0:6] == "P600", n_sections, hdrlen 0x50, then a
  32-bit byte sum of decrypted [0x50, 0x50+size) stored u32 LE at 0x2e40110. No version check,
  no signature. Burn-stage MD5 disabled in the official file.
- Sections (marker ELFs, exact key): mod00 @file 0x250 (burn/platform, VA 0x80010000);
  mod02 @0x202710 -> fw1/Zboot @file 0x205ef8 -> 0x84100000 (uncompressed); compressed:
  fw2 @0x3c0364 -> 0x842b5b00, fw3 @0x6244f8 -> 0x846dc780, fw4 @0x87efd4 -> 0x84b34e00,
  fw6 @0x932a18 -> 0x84c36380, fw5 @0x9378d0 -> 0x84c4e680 (+ data seg @0xc83360 -> 0x8583ac00);
  boot stubs mod09..12 @0x156c710.. (entry 0xbfc08000).
- Chunk format (`inflater/inflater_format.md`, decoder `inflater/p600_inflate.py`):
  16-B header {u32 type=2, u32 expanded, u32 stored_payload, u16 litlen_table_bytes,
  u16 dist_table_bytes}, two HW lookup tables, MSB-first DEFLATE-semantics payload, 32 KiB
  history across chunks of a section.

## 5. Files and tools

- Stock: `firmware/stock/extracted/P600Update/firmware/firmware.bin` (v1.2, known good).
- Exact-key decrypt: `tools/build_raw_patch.py` (`load_exact_key`, `keystream`, `menu_checksum`).
- Builders: `tools/build_raw_menu_patch.py` (3b, worked), `tools/build_stage3c.py` (not flashed),
  `tools/build_stage3d.py` (3d + 3e — **both contain the bad chunk 232; do not flash either**).
- Chunk tools: `tools/zrecode.py` (token surgery), `tools/zopt.py` (optimal parse — the change that
  broke the padding rule).
- Symbols: `analysis/symbols.json` (102k names, app VAs as 0xc4.. = exec 0x84..),
  `analysis/functions.json`, mod00 symbols in `analysis/modules/mod00_0x00000250_EM_MIPS.elf`
  (symtab; VA = sym - 0x40000000). Disassembler: `tools/disz.py` (needs capstone).
- History and all reasoning: `NOTES.md` (latest sections at the end).

## 6. Update from Claude (later the same day) — read analysis/report/brick_recovery_claude.md

- 0xbfc37dfc is `DmaCfgShadow`: the reset-time copy of the hardware configuration (strap)
  register in on-chip scratchpad; nothing in the firmware writes it -> service modes are
  hardware-strap only. Mode table: card download = modes 1/4/6/0x1d/0x21/0x23, UART = 3,
  USB = 0x1c (bit 0x1000).
- mod09..12 are audio co-processor (COP) code, not boot stubs. Normal boot = mod02/Zboot.
- Halt path: `Inflate stuck` -> OsSysHalt -> OsSysCrash (UART crash dump) -> watchdog reset.
- Prepared `recovery/service_mode_sd_card/HCEMAIN.ELF` = official v1.2 payload for DownloadCard.
- Still open (good targets for you): the exact HW/SW chunk-advance rule (confirm the cause);
  any boot path that could select a download mode without the strap; the COACH-6 strap pins /
  boot-source encoding; the `DownloadUsb` protocol (UsbClientCommand 2-byte setup commands,
  UsbOnWriteFlashBurst) if a USB service mode can be entered.

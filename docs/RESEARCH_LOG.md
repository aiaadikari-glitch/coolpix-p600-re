# Research log (chronological, unedited working notes)

> This is the raw day-by-day log, kept as written so the reasoning (including wrong turns) stays
> visible. Early entries are superseded by later ones; the README and docs/FIRMWARE_MAP.md hold
> the current, confirmed picture.

# Nikon Coolpix P600 firmware project

## Goals
1. RAW capture (save the sensor data as DNG)
2. Autofocus features: focus limiter, trap focus, focus peaking, focus bracketing

## Known facts
- Sensor: 1/2.3" 16 MP BSI-CMOS. JPEG only from the factory.
- AF: contrast-detect, no on-sensor phase detection.
- Latest official firmware: v1.2 (Nikon updater F-P600-V12W.exe / F-P600-V12M.dmg, contains firmware.bin)
- No public reverse-engineering work found for this camera (as of Nov 2026).

## Plan
1. Unpack firmware.bin: is it encrypted or compressed, and what CPU does it target? (no camera risk)
2. Get the camera to accept a harmless modified firmware, e.g. one changed menu string (first risky step)
3. Find the capture pipeline and the focus routines
4. Build features and test them on the camera

## Folder layout
- firmware/stock/  original Nikon files. Never modify anything in here.
- analysis/        extracted pieces, disassembly, Ghidra project
- patches/         modified firmware builds and patch scripts

## Log
- 2026-11-27: project folder set up. Camera charging; battery, body and charger in good condition.
- 2026-11-27: Nikon Download Center page (downloadcenter.nikonimglib.com/en/download/fw/43.html) confirms "COOLPIX P600 Firmware" v1.2, for upgrading P600 from v1.0/v1.1. Files: F-P600-V12W.exe (~40.24 MB, Windows) and F-P600-V12M.dmg (~45.74 MB, Mac), each containing firmware.bin. No checksums published. Download requires accepting Nikon's EULA. Not downloaded yet, waiting for go-ahead.
- 2026-11-27: REA (Reverse Engineer Anything, github.com/morluto/rea) is available but only to be used if standard tools fall short; running it needs the owner's OK. Relevant tools: inspect_byte_entropy for triage, Binwalk/Unblob region scan (Linux only), Ghidra raw-binary import (supports little-endian ARM, A32 state only).

## Firmware analysis — 2026-11-27
- Downloaded F-P600-V12M.dmg (47,958,042 bytes). SHA-256 a03d9423...1aea7.
- Extracted P600Update/firmware/firmware.bin — 48,496,928 bytes. SHA-256 9e0f2f2d...a53a6.
- Header (first 32 bytes) is PLAINTEXT: "P600" then " Ver.1.2". Confirms correct model+version. Body starts at offset 0x20.
- Entropy: 8.0 bits/byte across the ENTIRE body (741/741 blocks). => encrypted or compressed.
- Size is a multiple of 16 (block-cipher aligned).
- Repeated 16-byte blocks: ~13,950 distinct repeated blocks, top one x106. For random/stream-cipher/strong-compression output this should be ~0. This many repeats = ciphertext blocks leaking plaintext structure.
- Repeated-block density map (1 MiB windows) is highly NON-uniform: some windows ~0 repeats (e.g. 42-45), others 40k-54k (e.g. 1, 23-27). Classic ECB "penguin" leakage.
=> CONCLUSION: body is encrypted with a 16-byte block cipher in ECB mode (AES-128-ECB or a proprietary 128-bit block cipher). NOT a stream cipher, NOT plain compression. High confidence.
- The decryption key is NOT in this file. It lives on the camera (boot ROM / bootloader that decrypts updates on-device). No public P600 decryption known.
- REA / Ghidra NOT run: disassembly of encrypted bytes is meaningless until we can decrypt. Correctly deferred.

## Where this leaves the two goals
- RAW + AF both require reading/patching the code, which requires decrypting firmware.bin first.
- Blocker: obtaining the key. Realistic options:
  1. Find prior art for this camera family's encryption (searched: none public so far).
  2. Hardware route: dump the camera's flash/boot ROM (UART/JTAG, or chip-off) to recover key + bootloader. This is a hardware RE project, not pure software.
  3. Known-plaintext / weakness analysis on the ECB ciphertext (long shot without the algorithm).

## Existing work found — 2026-11-27
- Nikon Hacker / simeonpilgrim's nikon-firmware-tools: reverse-engineered Nikon DSLR firmware "encryption" (D5100/D7000 etc). The scheme is a position-dependent byte SUBSTITUTION (Xor_Ord / "T3" tables), NOT a real cipher. Weak and fully reversible once tables known.
- nikon-fw-key-tool (2026): recovers those XOR/substitution tables from a set of images that collectively contain constant-fill padding across all 256 T3 block indices; decrypts images; repacks Z8/Z9 with valid SHA1 header signature (header[0:20]==SHA1(decrypt(body)||K8), K8 per-model). Recent finding: Nikon REUSED the legacy tables even on EXPEED 7 (Z8/Z9). "Same tables work across supported models."
- These target EXPEED DSLR/mirrorless. Coolpix compacts (different SoC) not covered by published tables — but the construction may be shared.

## Cipher fingerprint of OUR P600 file — decisive test
- XOR-autocorrelation: NO spike at any small shift (256 included) => NOT a simple repeating-XOR keystream.
- Distance between repeated identical 16-byte ciphertext blocks: gcd = 256; all common gaps are exact multiples of 256 bytes.
=> The cipher is a POSITION-DEPENDENT BYTE SUBSTITUTION with period 256 bytes. Identical plaintext only collides to identical ciphertext when positions match mod 256. Flat 8.0 entropy comes from the substitution, not real encryption.
=> This is the SAME STRUCTURE as the Nikon T3/Xor_Ord scheme (256 indices). Strong evidence the P600 uses the same family => SOFTWARE-only decryption is realistic. (Revises earlier "probably need hardware" note.)

## Revised path (software-only, no camera teardown needed to decrypt)
1. Read the published algorithm (nikon-firmware-tools / nikon-fw-key-tool) exactly.
2. Recover the 256 per-position substitution tables for the Coolpix family using known-plaintext: constant-fill regions in our firmware + sibling images (P600 v1.0, v1.1; P610; B700 all use firmware.bin). Each constant region reveals table entries; multiple images give full 256-index coverage.
3. Apply tables -> decrypt firmware.bin -> confirm by ARM/Thumb code + 'Nikon' strings + entropy drop.
4. THEN disassemble (Ghidra/REA) for the RAW + AF work, and work out the header signature (SHA1 + per-model K8) for repacking a modified image.

## Decryption attempt on single P600 image — 2026-11-27
- Confirmed exact scheme from published nikon-fw-key-tool: plain[0x20+i] = cipher[0x20+i] ^ T1[i&0xFF] ^ T2[(i>>8)&0xFF] ^ T3[(i>>16)&0xFF]. Pure XOR, three 256-byte tables. Body from 0x20. (Coolpix has NO 32-space label at 0x20 that DSLR/Z images have, so published tool skips our file; reimplemented the math ourselves.)
- Stage 1 (T1 up to global const) recovered: after XOR with candidate T1^T1[0], 254 full sectors become perfectly constant. That is mathematically impossible by chance => SCHEME CONFIRMED. The P600 uses the same Nikon T1/T2/T3 XOR cipher as the DSLR/Z line (different table values).
- BUT one image lacks padding coverage: only 113 of 256 T3 blocks have a constant-fill sector; T2/T3 bipartite solve collapsed (1/256, 0/256). Need more images to cover all 256 T3 blocks (the tool's authors needed 4 images).

## Plan: sibling firmwares
- Download close-era Coolpix superzooms that likely share the same tables: P610 (2015), B700 (2016). Each is a self-extracting exe/dmg with firmware.bin.
- Table-sharing test (no guessing): recover T1^T1[0] from each independently (single-image stage 1). Images that AGREE on T1^T1[0] share the family and are safe to COMBINE for T2/T3 recovery.
- Combine agreeing images -> solve full T1/T2/T3 -> resolve global constant by scoring decrypted output (ASCII strings / ARM code / 'Nikon'/'COOLPIX') -> validate.

## DECRYPTED — 2026-11-27  (single P600 image, no siblings needed)
- Key correction: sector grid is aligned to file offset 0x00 (not 0x20). First 32 bytes are a plaintext label ("P600  Ver.1.2"); cipher applies on the 256-byte grid from offset 0.
- At offset 0: stage-1 T1^T1[0] family = 256, padding sectors = 13,884 (vs 254 at 0x20). Propagation solved T1 + T2 (256/256), T3 to 208/256; frequency pass (stage 5) filled all 256/256.
- Result: analysis/p600_decrypted.bin. Entropy 8.0 -> 6.98. "Nikon" x478, "Copyright" x84, "ThreadX" x24, 291k printable strings. CONFIRMED CORRECT.
- Recovered key saved: analysis/p600_key.json (T1^T1[0], T2, effT3; grid offset 0). Lets us decrypt AND re-encrypt (repack) later.

## Hardware identified (revises earlier ARM guess)
- Processor: ZORAN COACH (COACH6 / "COACH6 (I62)"), Zoran microelectronics. NOT Fujitsu/EXPEED/ARM.
- Code is 32-bit little-endian MIPS. 15 ELF headers in the image (e.g. 0x250, 0x200710...); modules "Main.elf", "hcemain.elf". RTOS: ThreadX. Updater/bootloader = "Zburn" subsystem (readable source paths).
- Entropy map: several packed/compressed blobs remain (the main app image) inside the now-decrypted firmware — that's compression, not encryption. Decompression is the next layer, much easier than the crypto.
- Siblings P610/B700: not needed for decryption. (P610 did not align to the same grid cleanly — possibly a different container/variant; B700 dmg extraction still TODO. Both kept for cross-check; B700 natively shoots RAW/NRW and may be a useful reference for the RAW work.)

## Next phase (normal RE now — crypto wall is behind us)
1. Carve the ELF modules; identify + decompress the packed app blob(s).
2. Load MIPS32-LE ELFs into Ghidra (via REA) -> locate image-capture pipeline (RAW) and autofocus routines.
3. Patch, then repack using p600_key.json + fix the file's checksum/trailer so the camera's "Zburn" updater accepts it.

## Access/dump + Wi-Fi findings — 2026-11-27
- Monitor console ENABLED at boot: HceGetMonitorType()=0x21 (console on, 115200, UART0). DebugGetMonitorType reads runtime var @0xc00cdc50. => UART dump works with NO patch (needs 3.3V adapter + opening camera).
- Core monitor in mod00 (MonitorParse/DumpAll@0xc0054330=OsSysDump); full cmd set registered at runtime by Zcam CMonitorCmdParser (compressed). Transports: UsbClientCommand@0xc001ce9c (USB control 2-byte), UartClientCommand@0xc0010cfc, DownloadUsb/Uart/Card.
- No-hardware USB dump route: patch mod00 (flip monitor port bit, or add RAM dumper) -> repack (BurnHash) -> flash via SD card. All enabling code in decrypted mod00.
- DUAL-OS: ThreadX (camera) + Linux (networking/Wi-Fi). Linux kernel "PREEMPT Tue Dec 10 2013", console=ttyS0,115200n8, full net/ipv4 + NFSv4 + drivers/net. Bridge: IPC-over-BSD-sockets (Os/Ipc/Coach14b). Chip = COACH 14b.
- Wi-Fi: SDIO module "Pollux" (C2V_18Mpx_Pollux_WiFi), FcuSdio* driver. Exposes PTP/IP (AppPtpIp*) = Wireless Mobile Utility only; no memory access, no telnet/httpd.
- LEAD: Linux kernel/rootfs is in the tail ~0x2800000 (40MB) as raw MIPS + possible gzip @0x29f1f10 -> STANDARD formats, extractable with binwalk/gzip (unlike Zcam codec). Parallel coverage path + possible Wi-Fi access vector (IPC bridge / Linux services).
- Recorded in FIRMWARE_MAP.md sections 15-16.

## Linux extraction — 2026-11-27
- Carved kernel: analysis/linux/vmlinux_raw_0x2860000.bin (raw, uncompressed). Linux 2.6.32-ts-mipsisa32r2, gcc 4.4.6, #4 Dec 2013. OPEN-SOURCE base => only vendor bits need RE.
- Kernel has: full inet TCP/IP, NFSv4+lockd+sunrpc, packet/netlink/unix/pfkey sockets, block+journaling FS, tty, module loading. Vendor bridge: Ipc_Connector_Video (ThreadX<->Linux IPC over sockets).
- NO wifi driver in kernel region (SDIO/wifi is ThreadX-side FcuSdio in mod00 + ApiLinuxSdioSetup). NO userspace rootfs/daemons in this update image => Linux rootfs is a SEPARATE flash partition, not in firmware.bin.
- Wi-Fi over-the-air surface = PTP/IP (via IPC bridge to Zcam) only; no shell/telnet/httpd. IPC connector + NFS are the only other net services; bind-to-WLAN unknown (likely loopback).
- Recorded FIRMWARE_MAP.md section 17 (incl. coverage scoreboard).

## Project context
- Hobbyist reverse-engineering and feature work (RAW capture, AF) on the author's own camera, in the spirit of CHDK, Magic Lantern and Nikon Hacker. Not affiliated with Nikon or Zoran.

## VERSION MISMATCH discovered — 2026-11-27
- Camera's installed firmware (Setup menu): COOLPIX P600 **Ver. 1.0**.
- Our decrypted/analyzed image is **Ver. 1.2** (F-P600-V12M.dmg).
- Implications:
  * Decryption scheme (T1/T2/T3 tables) is per-MODEL, not per-version -> our recovered key should decrypt v1.0 too.
  * Architecture map (subsystems, Zcam classes, dual-OS) still applies; v1.0->v1.2 official change was only the flat-battery charging fix, so code is ~identical.
  * BUT exact code ADDRESSES can shift between versions -> for precise dump/patch work on THIS camera we must match versions.
  * Flashing headroom: camera on v1.0 means a modified image labeled v1.1/v1.2 would read as "newer" and pass the updater's version check. Updating the camera to v1.2 now would spend that headroom.
- Options: (A) obtain v1.0 firmware, decrypt with our key, diff vs v1.2 (keeps camera pristine, validates key on a 2nd version, preserves flashing headroom) [PREFERRED]; (B) officially update camera to v1.2 to match our map (safe, but spends headroom).
- Not yet resolved — awaiting decision.

## On-device USB verification — 2026-11-27 (camera connected to Mac)
- System Report USB entry: "NIKON DSC COOLPIX P600-PTP"
  * USB Vendor ID 0x04b0 (Nikon) -> CONFIRMS our finding.
  * USB Product ID 0x0348 (P600 PTP PID) [new data point].
  * USB Product Version 0x0100 = firmware 1.0 -> CROSS-CONFIRMS camera is on v1.0 (matches Setup-menu reading).
  * Link 480 Mb/s (USB2 HS), class = PTP still-image (shows in Image Capture, not Finder).
- Serial-port check `ls /dev/cu.* /dev/tty.*` with camera attached: only Bluetooth-Incoming-Port, debug-console, wlan-debug.
  * NOTE: debug-console and wlan-debug are the Mac's OWN built-in Apple-Silicon serial ports (present with camera unplugged too) — NOT the camera.
  * NO new camera serial device (no /dev/cu.usbmodem*/usbserial*) appeared.
  * => CONFIRMS on real hardware: camera exposes ONLY PTP over USB, no USB debug console. Matches HceGetMonitorType=0x21 (monitor on UART0, not USB).

## Repack/integrity cracked — 2026-11-27
- Integrity = PLAIN UNKEYED MD5. Layout [payload][16B MD5]. Verify: BurnHashUpdate(buf,len-16)+Fanalize(buf+len-16); BurnHashManager does md5_init/append/finish + memcmp 16 -> success code 3. md5_* @0xc0051550/0xc00513d0/0xc005140c.
- NO secret key in the hash; NO asymmetric signature anywhere (no rsa/ecdsa/sha/x509/sign symbols). Firmware is UNSIGNED => modified firmware is forgeable/installable.
- Callers: DownloadCard (SD, FileX/FAT, looks for .ELF file) + DownloadUsb.
- Repack recipe: edit payload -> recompute section CRCs -> recompute+append MD5 -> re-encrypt (XOR key) -> restore label -> version>=installed. No signing key needed.
- CONCLUSION: no crypto barrier to patch-and-flash. Remaining risk = exact byte layout + physical-flash brick risk. Recorded FIRMWARE_MAP.md section 18.

## Container layout reversed — 2026-11-27
- Boot header (PrintBootHeaderProperties @0xc001a800): MainAddr/Size(+0x0/+0x8), AltAddr/Size(+0x10/+0xc)=recovery copy, ResourceA/B/C FileSize(+0x204/8/c)=compressed, VirtualSize(+0x214/8/c)=decompressed, UserArea(+0x210/220/22c/230/310/314), Code/Image area sizes(+0x224/228).
- Resource A/B/C = our 3 compressed Zcam sections (file=compressed, virtual=decompressed). Boot header is authoritative for sizes.
- Section entries 36 bytes (GetSectionFromBootHeader): i>=1 at hdr+0x214+i*36, i==0 at hdr+0x3bc. Sizes in 512B sectors.
- BurnMain @0xc0010b14 = RECOVERY path: reads HW strap @0xbfc37dfc (bit12 + 6-bit mode) -> jump table -> DownloadCard/Uart/Usb. Factory/service entry (strap-selected). Normal flash = menu update -> DownloadCard.
- Brick-recovery: Main+Alt dual areas + strap recovery download = some fallback exists (not guaranteed).
- Recorded FIRMWARE_MAP.md section 19. Still TODO for repack tool: exact 36-byte section-entry field layout + section CRC algorithm.

## Inflater fully reverse-engineered (offline) — 2026-11-28
- Disassembled Inflater.c / InflateStream.c / InflateProcessor.c in the Zboot loader
  segment (VA 0x84100000). Key fix: code runs at 0x84.. but reaches data/strings via
  the uncached mirror 0xc4.. (same physical RAM) — that's why earlier lui-based string
  xrefs found nothing. New tools: tools/zb.py, tools/zdis.py, tools/zdis2.py.
- RESULT: the Inflater software is fully mapped (task + InflaterQueue + 6-way message
  dispatch @0xc41e4a94, OO stream pump IS_pump@0x841f24c0, HW driver InflateProcessor).
  Full write-up in analysis/report/inflater_RE.md.
- DECODE IS IN HARDWARE. The InflateProcessor just programs a scatter-gather DMA
  decompression accelerator at MMIO 0xb9800000 (regs mapped: +00 trigger, +18 enable,
  +24 SG descriptor feed, +28/2c base, +30/34 len, +3c status poll ==0xa0 done; done-IRQ
  vectors 0xc4/0x12d). ZERO shift instructions in the whole inflate cluster = no software
  bit-decoder exists. The stream layer hands the HW raw buffers; the HW parses everything.
  => the exact bitstream (Huffman table encoding + LZ tokens + bit order) is defined in
  COACH silicon and CANNOT be byte-reconstructed from firmware alone. (Confirms + sharpens
  the earlier "probably HW-assisted" note into a definitive finding.)
- CONTAINER FORMAT reconstructed (confirmed from loader 0x841e1dd0): each compressed
  section is a marker ELF; each PT_LOAD phdr gives p_offset=comp blob, p_vaddr=load addr,
  p_filesz=comp size, p_memsz=decomp size, p_align=4. The loader posts a type-3 inflate
  message {src,dst,comp,decomp} per phdr.
- CHUNK FORMAT reconstructed + verified vs data: chunk = {u32 magic=2; u32 decomp_size;
  u32 comp_size; u8 tables[~1.5KB, entropy 3.2-3.9]; u8 payload[comp_size, entropy ~7.1]}.
  Verified on all 38 section-3 chunks: gap - comp_size = table_size (1304-1720 B, consistent),
  entropy transition tables->payload at the predicted offset. dec/comp ratio 2.0-2.7x on
  code chunks, 1.03x on the incompressible resource tail (which uses a non-2 magic).
- RULED OUT empirically: zlib/DEFLATE/gzip (reject at all offsets) and plain LZSS incl.
  Okumura 4K-ring (no params yield MIPS). It's a Zoran explicit-table Huffman+LZ codec,
  DEFLATE-family in spirit but incompatible. No public COACH decompressor exists.
- PATH FORWARD: the reliable route to the decompressed Zcam code is the live UART RAM dump
  (console already enabled, sections inflate to 0x842b5b00 / 0x846dc780 / 0x84b34e00).
  Offline table-decoding is possible-but-uncertain and best seeded by one dumped chunk as
  ground truth.

## 2026-11-28: other-agent synthesis + MD5 granularity
- Other agent (analysis/report/inflater_RE.md) CONFIRMED: Inflater decode is in COACH HARDWARE (MMIO inflate unit @0xb9800000, scatter-gather DMA + done-IRQ; poll (reg&0xfff)==0xa0). Zero software bit-decoder. Offline decompression CONCLUSIVELY impossible. Full software arch + chunk format {u32 magic=2, u32 decomp_size, u32 comp_size, tables[~1.3-1.7KB], payload[comp_size]} reconstructed; incompressible tail chunks use a different magic. Recommended path = live RAM dump (matches our patch-and-flash/UART route).
- MD5 granularity: NOT a single whole-file hash (tested md5(enc[0/32/0x250 : L-16]) vs last16 = no match). => PER-SECTION MD5 (matches DownloadCard verify loop: read section, md5(section[:-16]), check last16, seek next). Section sizes come from boot-header section table (36B entries, 512B-sector units).
- STATUS: repack is FEASIBLE and structurally mapped (XOR key + per-section plain MD5 + no signature). Exact per-section MD5 boundaries / 36B entry field layout / any section CRC = the "build the tool" detail, best pinned+VALIDATED at flash time (can't verify a repack offline without the camera).

---
## 2026-11-28 — Repack verifier reversed (DownloadCard), CRC ruled out

Traced `DownloadCard` @0xc001991c end-to-end (disrange 0xc0019d00–0xc001a170):
open FAT → find `*.ELF*` → parse header (seek, read 0x40 B, check a `0x55aa`
signature, read more) → `_fx_file_tell` captures a NON-zero start → `md5_init`
→ loop(`_fx_file_read`→`md5_append`) → `md5_finish` → read 16 B → `memcmp` →
`BurnGetHandle`+`Burn`.

Decisive facts for repack:
- **No decrypt call in DownloadCard.** MD5 is over the file bytes exactly as
  stored on the card (for firmware.bin, the encrypted bytes).
- **No CRC anywhere.** No `crc` symbol in mod00, no polynomial constant, no crc
  jal. Integrity = plain MD5 only. (The speculative "recompute section CRC" step
  in §18 recipe is RULED OUT for this path — one less thing to get right.)
- **Not a single trailing-16 MD5.** Empirically, no contiguous `enc[S:L-16]`
  (S swept 0..0x2000, 0x200000±) hashes to the file's last 16 bytes, AND the
  decrypted image ends in all-zero padding. ⇒ verification is a **multi-section
  container with embedded per-section digests**, parsed from the `0x55aa` header,
  NOT one appended hash.
- **Offset 0 = plaintext `"P600"` label** (`50 36 30 30…`), identical in enc and
  dec ⇒ the 32-byte label is NOT encrypted; XOR encryption begins after it.
- `xref` finds **no direct caller** of DownloadCard ⇒ it is reached via the
  strap-dispatched jump table in `BurnMain` (the service/recovery path). The
  normal menu-update verifier may be a different routine/format — to be confirmed.

### Consequence for patch-and-flash
The exact verified-container framing (section-map field layout + where each
per-section digest sits) is **not reliably reconstructable from firmware.bin
alone**, and — as already noted — **no repack can be validated offline**; the
first flash is itself the test. Ground-truth framing comes from either (a) the
bytes the official v1.2 updater writes to a card, or (b) the hardware.

### Routes to the decompressed Zcam code (total coverage), honestly ranked
- **Route A — UART RAM dump (safest, standard):** monitor console is already
  enabled at boot (115200/UART0, §15). Needs physical UART tap (open camera +
  ~US$5 USB-UART adapter). No flashing, no brick risk. User has deferred opening
  the camera/buying hardware.
- **Route B — patch-and-flash a RAM dumper (no extra hardware, highest risk):**
  needs the exact verified-container format (not fully pinned) + a working dumper
  patch + accepting unvalidatable brick risk. The de-risking step is to first
  flash an UNMODIFIED repack to prove the toolchain.

---
## 2026-11-28 (cont.) — Cipher round-trip PROVEN; integrity is in Zcam

### MILESTONE: exact encrypt/decrypt round-trip
`tools/cipher.py`. Keystream `K[i] = T1x[i&0xFF] ^ T2[(i>>8)&0xFF] ^ effT3[(i>>16)&0xFF] ^ delta`,
**delta = 0x00**, first 32 bytes = plaintext "P600" label (no keystream).
- decrypt(stock) matches the old tool over the whole range, AND
- **re-encrypt(decrypt(stock)) == stock, byte-for-byte, all 48,496,928 bytes.**
⇒ We can decrypt → change any plaintext byte → re-encrypt into a valid ciphertext
that differs from the original ONLY where we intended. The cipher is no longer a
blocker. (delta saved into p600_key.json.)

### Update-file integrity: not offline-resolvable, but iteration is SAFE
- No global trailing MD5: no `enc[S:L-16]` or `dec[S:L-16]` hashes to the tail.
- Decrypted image ends in zero padding with a lone 4-byte word `b8ebc5fe` near the
  end — not a 16-byte MD5; not matched by CRC32/bytesum/wordsum over any tried
  region. Looks like padding/alignment, not a global integrity field.
- The ONLY hash machinery in mod00 (BurnHash/md5) is reached solely by `DownloadCard`
  (service/.ELF) and `DownloadUsb` — NOT by a normal-menu-update verifier. The
  normal-update read+verify lives in the **Zcam app (compressed, not yet dumped)**.
⇒ The exact menu-update verification cannot be pinned from firmware.bin alone.
- BUT `DownloadCard` verifies BEFORE calling `Burn` (verify-then-write). If the
  normal path does the same, a wrong repack is **rejected, not written** → safe to
  iterate. (Caveat: can't PROVE the normal path verifies-before-burn offline; if it
  writes per-section, a verified-but-bad image could partial-write. Residual brick
  risk is here, not in the cipher.)

### Consequences for the plan
- `mod00` (platform) is UNCOMPRESSED in the image → a dumper patched into mod00
  needs no inflater and is directly editable + re-encryptable with cipher.py.
- Discovering the exact verify is an on-camera, staged experiment:
  - Stage 1 (zero added risk): flash our re-encrypted stock = byte-identical to the
    official v1.2 file = a normal v1.0→v1.2 official update. Proves the flash
    mechanism on THIS camera + aligns it to the v1.2 we mapped.
  - Stage 2: flash a 1-byte-modified image (no integrity recompute). Accepted+boots
    ⇒ no effective update-file integrity check (modification trivial). Rejected ⇒
    a check exists; learn from the behavior. Either way verify-before-burn =
    (very likely) safe.
  - Stage 3: build the mod00 RAM-dumper patch accordingly.

---
## 2026-11-28 (cont.) — FLASH RESULTS: Stage 1 OK, Stage 2 rejected

- **Stage 1 (official v1.2):** SUCCESS. Camera v1.0 -> v1.2. Confirms the flash
  mechanism works on this unit (battery, card, flash health OK) + aligns to our map.
- **Stage 2 (version 1.2->1.3 + 1 cosmetic mod00 payload byte):** "update error".
  Camera OFFERED the 1.3 update (so the version read/compare PASSED), then errored
  DURING the update = a CONTENT/INTEGRITY check failed. No brick (verify-before-burn
  held exactly as predicted; camera still fine on v1.2).

### Where the content check lives (bad news for the easy path)
- `firmware.bin` string: 0 occurrences in the image. The file-by-name reader +
  verifier for the MENU-update path is NOT in mod00 (the uncompressed code we can
  read). The only MD5 machinery in mod00 serves DownloadCard(.ELF)/DownloadUsb
  (service paths), not the menu path.
- The header directory ("hcemain.elf" @0x30) carries NO recomputable checksum of
  mod00 (tested CRC32/bytesum/wordsum/MD5 over enc & dec mod00 vs all header u32s —
  none match).
- ⇒ The menu-update content check is in the **compressed Zcam app** → not readable
  or computable offline. The menu path likely won't accept ANY payload change until
  we can satisfy that check (which needs the Zcam dump → circular).

### Next test queued: Stage 2b (version-only, payload == official)
Isolates version-mechanism vs payload-content:
- 2b installs & shows 1.3  -> error was our PAYLOAD byte -> content gate on payload
  confirmed -> menu path blocked for the dumper; pivot to service mode / Zcam dump.
- 2b also errors -> the version bump itself is the problem (label hashed, or a 2nd
  version field) -> possibly fixable; investigate version mechanism.

### Alternative paths if content gate confirmed
1. Service/recovery mode (DownloadCard .ELF / DownloadUsb) — MD5 we CAN compute.
   Entry = HW strap @0xbfc37dfc (needs opening camera) OR a button combo / magic
   card file at power-on (unknown for P600 — research needed).
2. Dump Zcam to read the menu verifier — but that needs a flash (circular) unless
   service mode provides the dump route.

---
## 2026-11-28 (cont.) — Published-work checksum research

Sources: Simeon Pilgrim (simeonpilgrim.com) + Nikon Hacker; op-co.de Samsung Zoran
COACH writeup; dashcamtalk; nikonrumors/zsystemuser (2026 AI-firmware wave).

Findings:
- **Nikon DSLR (EXPEED/Fujitsu) integrity** = per-sub-file **CRC-16, poly 0x1021
  (CCITT)**, with a **per-model init/"start"** (e.g. D5100 B: start=0x4ED4), stored
  as the **last 2 bytes** of each extracted sub-file. The bundle-level checksum is
  NOT checked; the per-sub-file one IS. Found by brute-forcing the init.
- **Nikon allows reflashing the SAME version over itself** (confirmed on DSLRs).
  -> gives a cleaner test than version-bumping (see Stage 2c idea).
- Modern Nikon mirrorless (Z) = **SHA-256** integrity + signature; 2026 "AI firmware"
  wave re-computes the SHA-256 after patching to pass the menu update.
- Canon (EOS) = whole-file **byte-sum** stored in header @0x20 (different vendor).
- **Coolpix / Zoran COACH specifically: NO public checksum spec.** Zoran is poorly
  documented ("no publicly available tools"). Closest lead: @jam1garner WB35F
  (Samsung Zoran COACH) dissection tools on GitHub — worth checking.

Tested on our P600: fixed-init CRC-16-CCITT (inits 0,0xFFFF,0x4ED4,0x1D0F,0xC6C6;
LE/BE; trailing-2 and following-2) at every module boundary <300KB -> NO match.
So it is NOT a simple per-module CRC-CCITT at our ELF boundaries. The menu verifier
stays in Zcam (compressed). CRC-16/CCITT remains a hypothesis to test with a SOLVED
(not fixed) init once Stage 2b narrows whether the content gate is on the payload.

### Cleaner test enabled by "same-version reflash allowed": Stage 2c
Keep version at 1.2 (unchanged), change ONLY the mod00 payload byte, reflash.
- If camera offers + accepts -> NO payload content check (Stage 2's error was the
  version bump interaction) -> huge, menu path open.
- If rejected -> payload content check confirmed (independent of version).
- If it won't offer the update (same version refused) -> inconclusive.
Prepare after Stage 2b result.

---
## 2026-11-28 (cont.) — Content check not a stored hash; service mode = HW strap

### Stage 2b result interpreted
2b (version-only, 1.3 header, official payload) INSTALLED, said done, rebooted —
but Settings shows **1.2**. => displayed version is baked into the PAYLOAD (Zcam),
the header "Ver.1.x" is only update-gate metadata. Confirms: (a) we can flash a
modified-header file and the camera writes+reboots cleanly; (b) the blocker is the
PAYLOAD content check (the lone mod00 byte in Stage 2 is what tripped it).

### Content-check value is NOT plainly stored
Searched the whole file (enc & dec) for MD5/SHA1/SHA256/CRC32 of mod00 and of
several payload ranges — NONE stored anywhere. So it's a non-standard/transformed
scheme, computed by the Zcam verifier (compressed, unreadable offline). Blind
offline crack = low odds.

### BurnMain boot-mode selector (0xc0010b14) reversed
Reads strap reg **0xbfc37dfc**:
- if (strap & 0x1000): mode index = 0x1c -> dispatch table[0x1c]
- else: mode = (strap>>2)&0x3f; if <0x24 dispatch table[mode], else NORMAL boot.
Jump table @0xc00a96b8 -> DownloadCard / DownloadUart / DownloadUsb / normal.
Also reads 0xb0802024 (a GPIO data reg) but discards it for mode selection.
=> Service/recovery mode is a **hardware strap latched at reset** (PCB pins). No
software trigger in the firmware. A camera button *might* be wired to a strap pin
(factory mode) — PCB-dependent, only testable by holding button combos at power-on.

### Honest status of no-hardware path
- Menu path: blocked by payload content check (unreadable/un-recomputable offline).
- Service path: needs the HW strap (open camera) unless a power-on button combo
  happens to map to it (unknown, worth a free try).
- Reliable route remains UART (open camera + ~$5 adapter) -> dump Zcam directly
  (total coverage, no flashing) AND read the verifier.

---
## 2026-11-28 (cont.) — Service-manual / service-mode search (EN/RU/ZH, multi-model)

Goal: find a documented no-hardware service-mode entry. Result: none found;
everything converges on service mode = hardware strap/test-point.

- NO public P600 service manual. elektrotanya/monitor.net.ru only have OLDER
  Coolpix service manuals (S610, P60, P80, P6000, S1, 5900, 7900, 8400, 995, L100,
  7600) and the P600 USER manual only — nothing for the P600/P610/B700 generation.
- Nikon OFFICIAL self-service repair portal exists (ssr.downloadcenter.nikonimglib.com,
  nikonusa.com/content/self-service) but JS-loaded list; "products not listed are not
  supported"; P600 (2014 compact) almost certainly not covered (portal targets recent
  Z/DSLR). Could still check live search.
- COACH-6 data book (via FCC): boot options = UART/USB/SD/MMC/CF; on boot it downloads
  mandatory code into on-chip RAM. P600 = COACH 6p (ZR36442, <=16MP).
- General SoC pattern (Qualcomm EDL test-point; Allwinner FEL pin) + our BurnMain RE
  (strap @0xbfc37dfc) => the controllable download mode is forced by a HARDWARE
  strap/test-point (short a pad / set a pin), i.e. opening the camera — same category
  as UART. A button *might* be wired to it (FEL-pin style) but that's undocumented,
  camera-specific; only testable physically.
- Button-combo diagnostic/service modes have precedent in OTHER brands (Sony DSC:
  MENU->AE-LOCK->release->EXECUTE+DOWN; Casio: version screen then DOWN,DOWN,DISP,MENU;
  Olympus: hold buttons at power-on). Not confirmed for Nikon Coolpix.

Bottom line: service-manual route gives no no-hardware unlock. Remaining no-hardware
options: (a) power-on button-combo experiment (low odds), (b) continued low-odds
offline crack of the payload content check. Reliable route stays hardware (UART, or
the service test-point) — both need opening the camera.

## Reference: ea/lytro_unlock (sibling COACH RE) — 2026-11-28
- https://github.com/ea/lytro_unlock — RE of the original Lytro light-field camera,
  which runs the SAME Zoran COACH (MIPS "Camera On A Chip") SoC family as the P600.
- Relevance = ACCESS/DUMP phase, NOT decompression:
  * Lytro firmware is UNCOMPRESSED (flat statically-linked MIPS32 ELFs at fixed addrs,
    "no discernable file system"). So that product has no Inflater HW path and gives us
    nothing on the Huffman+LZ bitstream. Different/earlier COACH product.
  * BUT it documents a COACH camera's built-in monitor/shell command set, which is almost
    certainly the same interpreter family as our P600 CMonitorCmdParser (whose command list
    we can't see statically because it's registered at runtime by the compressed Zcam):
    dump ("dump memory to screen"), dumpx (DRAM hex dump), dumpf ("dump memory to file"),
    rl/wl (32-bit read/write), mf (fill), md5sum; command classes CTRL/FW/LOAD/CLR/READ/FW_UP/QUERY.
    => expect a dumpf/rl-style interface when we get UART access on the P600; dumpf is exactly
    how we'd pull the decompressed sections 0x842b5b00 / 0x846dc780 / 0x84b34e00.
  * Console UNLOCK gate to check for: on Lytro the UART was silent until an EXEC command with
    a SHA1 hash derived from the camera serial set a global enabling the locked console. Our
    P600 console is enabled at boot (HceGetMonitorType=0x21) but MonitorRegisterFunctions is a
    stub -> look for a similar runtime/serial gate before the full command set is live.
  * WiFi route: Lytro reached the shell over WiFi via CmdExec/SerialSync -> supports the P600
    no-teardown idea (monitor over the WiFi/IPC bridge / PTP-IP).

## Inflater table[] deeper analysis — 2026-11-28
- Each chunk's ~1.5KB tables[] = array of u32 LE entries = a canonical-Huffman FLAT
  DECODE TABLE (zlib inflate_table style): entries repeat in power-of-2 runs (x1/x2/x4);
  upper bits = tree structure (287/392 identical across chunks = similar MIPS stats),
  low ~8 bits = per-chunk symbol; tail = literal symbol list; chunk+0x10 near-constant
  = codec config. So the Huffman tables ARE shipped in the firmware. Missing piece is the
  HW's exact table index/consume + LZ token semantics. Fastest unlock = 1 ground-truth
  chunk from a RAM dump to fit against. Detail in analysis/report/inflater_RE.md §8.

## INFLATER CRACKED — 2026-11-28 (external GPT Astra work, verified here)
- The Inflater is fully decoded offline. My earlier "HW-only, not reconstructable offline"
  conclusion was WRONG. See analysis/report/inflater_RE.md §9 + inflater/.
- Codec = DEFLATE semantics (lit/len/dist/EOB, RFC-1951 canonical, length bases 3-258) with
  Zoran table serialization + chunk framing + extra-bit packing; 32KB LZ history across chunks.
- KEY unlock I missed: a residual constant XOR in 8x 64KiB blocks of p600_decrypted.bin hid the
  tail chunks (why 02-scan stopped at 62%). Root cause = 8 wrong T3 cipher-table entries
  (T3[0x3e],T3[0x40]^0x5f ; T3[0x7a],T3[0x8f..0x93]^0x11). Fix in p600_key.json for exact repack.
- Verified independently: decoded zcam_section_{1,2,3}.bin sizes exact (0x426c00/0x458600/0x101500),
  SHA-256 match, and 176B + 272B plaintext witnesses match firmware plaintext (Failed-assertion
  string; MIPS). Section3 head = valid MIPS prologue. jr-ra counts match.
- 100% instruction-level coverage now available. NEXT: disassemble the 3 decoded Zcam images for
  the RAW capture pipeline + AF routines (the actual project goals). Decoder: inflater/p600_inflate.py.

---
## 2026-11-28 (cont.) — BREAKTHROUGH: offline decompression works; full symbol map

ChatGPT/Astra cracked what we wrongly called impossible. INDEPENDENTLY VERIFIED by me:
- Our decryption left a **residual constant XOR in 8x 64KiB blocks** inside the
  compressed sections (sec1: 0x3e0000/0x400000 ^0x5f; sec2: 0x7a0000 ^0x11;
  sec3: 0x8f0000..0x930000 ^0x11), recovered via known chunk-header byte (^2).
  The codec is DEFLATE-family with a custom hardware-table serialization (NOT a
  pure HW codec). Our earlier "offline unpack impossible" conclusion = WRONG.
- Reproduced: ran `inflater/p600_inflate.py` on our stock decrypted image
  -> byte-identical SHA-256 to Astra's 3 outputs; `verify_with_zlib.py` re-decoded
  all 478 chunks via stock zlib (independent engine) and matched; 2 plaintext
  witnesses (output == uncompressed copies at dec 0x252e58 / 0x37363c) pass.
- Decompressed sections (in analysis/zcam_decoded/ + inflater/):
  s1 load 0x842b5b00 size 0x426c00 (Display stack), s2 0x846dc780 0x458600
  (Hce app incl. afc_* AUTOFOCUS, stl capture seq, FFC face), s3 0x84b34e00
  0x101500 (Nikon MakerNote/Exif).

### Linker map recovered -> analysis/symbols.json (102,662 symbols)
Found an nm-style map in the RESOURCE_A FAT16 volume (dec offset ~0x2032b40..0x24d05cc).
Addresses use +0x40000000 alias (0xc4XXXXXX = load 0x84XXXXXX). ~50.6k global T +
46.1k local t functions named, plus data. Section layout (load addrs):
  fb_section_1: 0x84100000-0x842b5a84   (zboot/loader region)
  fb_section_2: 0x842b5a94-0x846dc700   <- our decompressed s1
  fb_section_3: 0x846dc710-0x84b34d80   <- our decompressed s2
  fb_section_4: 0x84b34d90-0x84c36300   <- our decompressed s3
  fb_section_6: 0x84c36310-0x84c4e600   (TODO decode)
  fb_section_5: 0x84c4e610-0x8583ac00   (TODO decode, ~14MB: png/freetype/jpeg/morpho)
Also named: Linux (__linux_mem 0x84100000 alias c0100000 side), ThreadX, libstl,
libgcc, libsupc++, ARC coprocessor blobs (arc0-3 code/data, mfnr), DVS stabilizer.

### Remaining for total coverage
- Decode fb_section_5 and fb_section_6 (and confirm section_1 is the uncompressed
  zboot). Their compressed blobs' marker-ELF headers are XOR-masked (find them).
- Apply symbols.json names to the decompressed sections; decompile.
- Feature targets: RAW = HceCreateMakerNote/ulAppRawMakerNoteSize (sec s3) + still
  pipeline; AF = afc_main/afc_module_eva (sec s2).

---
## 2026-11-28 (cont.) — ALL sections decoded; full-image function DB
Located the remaining compressed segments via XOR-masked marker-ELF scan (mask 0x11):
- fw6 @0x84c36380: comp 0x932a18 /0x4e44 -> 0x18280 (Zoran "Camera Parameters Form" CSV)
- fw5 @0x84c4e680: comp 0x9378d0 /0x34ba90 -> 0xbec580 (~12.5MB png/jpeg/freetype/morpho libs)
- data @0x8583ac00: comp 0xc83360 /0x7112c -> 0xcd388 (__data segment)
- fw1 @0x84100000: UNCOMPRESSED flat segment (file 0x205ef8, 0x1b5a44) = zboot/base
All decoded into analysis/zcam_decoded/. Section list cached in tools/secs.py.
functions.json rebuilt over ALL sections: 98,109 functions
(fw1 7458, fw2/display 19936, fw3/hce 30963, fw4/maker 1782, fw6 253, fw5/libs 36613, data 1104).
tools/disz.py + tools/build_db.py now cover the whole image.

---
## 2026-11-28 (cont.) — RAW menu feasibility + menu-update check CRACKED + stage 3 built

### 1. The RAW feature is already in the P600 firmware, hidden behind the UI
Shared Coolpix codebase: the P600 build carries the whole NRW (RAW) path.
- UI: Fn-button popup page 0x0f `FN_IMAGE_COMPRESSRATIO_RAW` (Fine / Normal / RAW+Fine /
  RAW+Normal / RAW + a 6th entry) exists next to page 0x10 `..._WITHOUT_RAW` (Fine / Normal).
  Each item just sets setting 0xc32 (image quality) = 1/2/5/6/7 via fINF_API_ChangeCameraValue.
  Also present: playback "RAW processing" (fPLY_RAWDEV_*, PLAY_TOP_RAW menu), status icons for
  0xc32 = 5/6/7 (gUI_MenuIcon_STATUS_REC_IMAGE_COMPRESSRATIO: icons 0x1c2/0x1c3/0x1c4).
- The ONLY gate found: fTHR_FUNCMENU_GetFirstPageID @0x84fdaf74 hard-codes page 0x10
  (`addiu $a0,$zero,0x10`) when Fn = Image quality. Page 0x0f is never selected.
- Settings layer handles RAW: stINF_ApiCompressTable (5/6/7 -> JPEG q 2/0xa/0xa),
  fINF_Multiset_SUB_CompressRatio + fINF_ReplaceRawRatioToJpegRatio drop RAW in modes that
  can't use it (scene modes, some continuous modes).
- Capture: fSTL_Lib_SetSystemInfo copies 0xc32 to g_stSTL_SysInfo+0x22. fSTL_StartStill ->
  fSTL_Lib_IsRecordTypeRaw (0xc32 in 5..7, exposure mode 1..5) -> fSTL_Cw_SetRecodeType ->
  I43_ConfigCapture(1, 0x200) = Zoran record type RAW (1 = JPEG, 0x201 = DNG via debug
  `set_dng`), and fSTL_Cw_SetStartStill_Start keeps the raw buffer (cap 0x84
  CAPTURE_VAR_STILL_RAW_FREE_STAGE). DCF knows the NRW extension (ApsDcfGetExtension,
  "%s\DSCN%04d.NRW"); Zoran StillImageCompress has CAPTURE_VAR_EXTRA_JPEG_ADD_RAW (cap 0x71).
- Not the user path: SysInfo+0x1e 0xff = debug record type ("R06" ext + raw appended), only
  when SysInfo+0x1c (debug mode) == 1.
- UART-only alternative (no flash): monitor commands `set_dng <0|1>` (MonitorSetDngType) and
  MonitorModeValueSet could test RAW/DNG capture live once a UART tap exists.

### 2. Menu-update integrity = 32-bit BYTE SUM (Stage 2 error explained)
Found in decoded fw6 (Main/Hce/user/system/frm_main.c):
fFRM_IsValidFirmware ("I:\firmware\firmware.bin") -> fFRM_FirmwareCheck -> HeaderDeScramble +
fFRM_FirmwareFileCheck (header[0:6] == model "P600", n_sections 1..2, hdrlen 0x50/0x70; NO
version compare) -> fFRM_ExecuteFirmwareUp -> FileDeScramble -> fFRM_MainFirmareUp ->
**fFRM_FirmwareCheckSum** -> DRAM drive (hcemain.elf) -> I43_UpgradeFlashFromCard ->
BurnUfcMain -> DownloadCard -> Burn.
- Checksum: sum of decrypted bytes [hdrlen, hdrlen+section_size) = [0x50, 0x2e40110), stored
  u32 LE at 0x2e40110 (the lone `b8ebc5fe` word). Reproduced on stock: 0xfec5ebb8 MATCH.
- Second stage MD5 is DISABLED in the official file: burn header at payload+0x200000 has
  u16@0x3c = 0 (hash flag) and u16@0x3e = 0x55aa, so DownloadCard skips MD5, and the burn
  handle's per-block hash (handle[0x13a0] = same flag) is off too.
- So: patched payload + recomputed byte sum = should pass. Stage 2 failed only because the
  sum wasn't fixed. No boot-time integrity code found in the loader.

### 3. Cipher key correction: camera's own table
g_ucFRM_ScrambleTable @0x84c4dcd8 (fw6) is the descramble table (T1|T2|T3, 3x256 B; entry 0 =
P600). Versus p600_key.json: T1 256/256, T2 256/256, **T3 only 229/256** -> 27 wrong entries
(not just the 8 known), i.e. 76 x 64 KiB blocks (4.98 MB) of p600_decrypted.bin are wrong,
incl. fw1 block 0x27 (fw1 VA ~0x8416a108-0x8417a108) and parts of the RESOURCE_A volume.
Exact key saved: analysis/p600_key_exact.json. With it the three zcam sections decode with
no residual-XOR fix-up and the menu checksum matches. TODO: regenerate p600_decrypted.bin,
fw1_0x84100000.bin and the symbol map from the exact key.

### 4. Stage 3 built (NOT flashed): RAW in the Fn "Image quality" popup
tools/build_raw_patch.py -> patches/stage3_raw_fn/firmware/firmware.bin
(md5 e95416af135cbd383601490f6bc14161; stock 7f8fd39d1f15268949cb63ded6549cce).
- Patch: fw5 VA 0x84fdaf74 `addiu $a0,$zero,0x10` -> `0x0f` (decompressed fw5 off 0x38c8f4).
- The byte is a single 7-bit literal in fw5 chunk 170 (file 0x9378d0 + chunk), no later match
  copies it; re-encoded with the chunk's own code for 0x0f (8 bits), 573 spare bits remain.
  Chunk/section sizes unchanged. Label " Ver.1.3" (as stage 2b), byte sum fixed (0xfec5d32d).
- Verified offline: full fw5 decode of the output differs from stock fw5 at exactly 1 byte;
  zcam sections 1-3 decode identical; output passes the checksum + header rules; burn MD5
  flag still 0. 5649 file bytes differ (rest of chunk 170 bit-shifted, label, checksum).
- Test plan: flash via Setup > Firmware version; set the Fn button to Image quality; in
  P/S/A/M press Fn -> should show 5 quality entries. Try RAW+Fine first; check card for .NRW.
- Unknowns only a camera test can answer: whether the P600's Zoran capture actually writes
  the RAW file (memory/timing), its exact container, and whether RAW converters read it.

---
## 2026-11-28 (cont.) — Stage 3 camera result: Fn RAW popup CRASHES; stage 3b built

### Stage 3 on the camera
- Update installed fine. Settings still shows "1.2" (expected: the shown version is baked
  into the payload, fCOM_GetHceVerName "1.2"; header label only appears in the update prompt).
- Fn -> Fn button function menu -> Image quality => freeze + power off.
### Root cause (two bugs, first one fatal)
1. Missing icon files. The RAW popup (page 0x0f) items use icons 0x659/0x65a/0x65b =
   icon\popup\pu11_02/03/04.zbm. The RESOURCE_A FAT volume (dec 0xcf4710) icon\POPUP dir
   is complete+sorted and has PU11_00, PU11_01, then PU12_00: the RAW ones are absent.
   fUIParts_DrawResourceFile_BMP -> fRSC_SetCacheIcon -> fUIParts_LoadZbmEx, then draws the
   returned bitmap with NO null check -> fault. (Icon entries in gUI_ResourceInventory
   with +0x18 != 0 are built-in bitmaps g_RSC_*; 629 of 2126 are.)
2. Page/cursor mismatch: fTHR_FUNCMENU_Draw always renders from GetFirstPageID() (now 0x0f)
   while the Fn function list (page 0x29) links Image quality to page 0x10, and
   fTHR_FUNCMENU_GetDefaultCursorPosition has no case for page 0x0f (returns -1).
=> The Fn RAW popup is unusable without new icon files. Build renamed
   patches/stage3_raw_fn_CRASHES_do_not_flash/.

### Stage 3b (NOT yet flashed): RAW (NRW) + Fine in the main shooting menu
tools/build_raw_menu_patch.py (+ tools/zrecode.py token re-encoder) ->
patches/stage3b_raw_menu/firmware/firmware.bin, md5 3961cb823e30243ed34b61408c672211.
Starts from STOCK (Fn popup untouched). Edits main-menu Image quality item 2 (was Normal):
- 0x8525cd18 value 2 -> 5 (fTHR_RECMENU_ExecuteAction does ChangeCameraValue(LID,value)
  from the item's HighlightCondition record {0xc32, value}).
- 0x8525cd3c icon 0x197 me13_01 -> 0x1c2 me18_03 (RAW+Fine menu icon; present in
  icon\menu\rec, which has ME18_00..06).
- 0x8525cd80 label 0x2f4 "Normal" -> 0x2f6 "RAW (NRW) + Fine". Text ID = record index in
  <LANG>.BST ("ZST\0", u32 count 1199, records [u16 bytelen][UTF-16][00 00] from 0x14);
  0x2f6/0x2f7/0x2f8 = "RAW (NRW) + Fine" / "+ Normal" / "RAW (NRW)" in all 36 languages.
- fw5 chunk 240: two literal swaps + one 15-byte match split into 3 + lit + 11; +30 bits,
  302 spare. Re-encoding stock tokens is bit-identical; full fw5 decode differs at exactly
  the 3 bytes; other sections identical; checksum 0xfec5e2f5; MD5 flag still 0.
Other displays of quality=5 checked: live view/playback use built-in g_RSC_th01_04 (RAW+Fine,
also th01_03/05 present); menu status icon me18_03 present; image-mode list draws nothing on
no match (returns 0); Fn guide bounds-checks < 8; shots-remaining uses fSTO_GetImageSizeRaw
= JPEG + 4032x3024xbits/8 (non-zero).
Note: that 4032x3024 constant is a 12 MP RAW geometry (P330/P340-class NRW models), not the
P600's 16 MP. Capture-time RAW buffer sizing is the main remaining risk; only the camera test
answers it.

### Stage 3b camera result — 2026-11-28: WORKS
Flashed patches/stage3b_raw_menu (md5 3961cb82...). Shooting menu > Image quality shows
"RAW (NRW) + Fine"; a shot saves both a JPEG and an .NRW file. First user-visible RAW
capture on the P600. Still to check: NRW contents (full 16 MP Bayer data or the 12 MP
geometry the shared code assumes), container format, and whether RAW converters read it.
Possible follow-ups: RAW-only (0xc32 = 7) / RAW + Normal (6) entries, DNG output (Zoran
record type 0x201, see `set_dng`).

### First RAW file analysed — DSCN2574.NRW (2026-11-28)
Pair: DSCN2574.NRW (26,737,820 B) + DSCN2574.JPG (4608x3456, Nikon Exif: 1/8 s, f/3.3,
ISO 100, 4.3 mm). Previews in analysis/nrw_test/.
- Container = Zoran's generic TIFF raw writer, NOT Nikon NRW: IFD0 Make "Zoran Corporation",
  Model "COACH", Software "COACHWare 1.0"; 160x120 thumbnail; SubIFD0 = 4000x3000 JPEG
  preview (2,650,300 B @24087520); SubIFD1 = CFA raw; ExifIFD. No MakerNote, no DNG tags.
- Raw: 4624 x 3472 (16.05 MP, full sensor incl. margins vs 4608x3456 JPEG), 12-bit,
  uncompressed, packed MSB-first (2 px / 3 B), one strip @0x1660 of 24,081,792 B
  (= 4624*3472*12/8 exactly). So the 12 MP constant in fSTO_GetImageSizeRaw only affects
  the shots-remaining estimate; the real capture is full 16 MP.
- CFAPattern tag says [2,1,1,0] = BGGR but the data is RGGB (driveway red only with RGGB;
  G sites at (0,1)/(1,0) match within 3.6). Zoran writer has R/B swapped in the tag.
- Levels: min 214, clip at 4094 (~1.5-3% clipped in this bright frame); black ~200
  (estimate; take a lens-cap frame to measure). No masked/OB border pixels in the frame.
- Exif inside the NRW is wrong/incomplete (ExposureTime 0.088 s, FNumber 0, ISO 0,
  FocalLength 8.0) -> use the JPEG's Exif.
- Raw is uncorrected: strong barrel distortion + dark rounded corners at 4.3 mm (the JPEG
  gets LDC + crop in camera), and a wider field of view than the JPEG.
- Practical consequence: normal RAW software won't recognise "Zoran COACH" and the CFA tag
  is wrong. Path forward: an NRW->DNG converter (RGGB, BlackLevel ~200, WhiteLevel 4094,
  AsShotNeutral, a fitted ColorMatrix, Exif from the JPEG).

---
## 2026-11-28 (cont.) — Stage 3c: RAW-only via Fn popup + RGGB tag; preview/Exif diagnosis
Built (NOT yet flashed): tools/build_stage3c.py -> patches/stage3c_raw_full/firmware/firmware.bin
md5 ec432c397c7a8f63906f9e15e29698a5, from STOCK. tools/zrecode.py now re-encodes any chunk
whose output changes, incl. later back-references that copy an edited byte (fw2 had one:
3-byte match ~2 KB after the CFA code), and reuses original bits for untouched tokens (fw5
chunk 231 has lengths/distances with several valid codes). Proof per section: full decode ==
stock + edited bytes; fw3/fw4 identical; checksum 0xfec5dcc5.
1. CFA tag fix (fw2, ApsDngCreate @0x8456a020/0x8456a02c): pattern constants {2,1,1,0}
   -> {0,1,1,2} = RGGB. Tag-only; the JPEG path uses the sensor first-pixel colour separately.
2. Fn popup with all five qualities: gUI_PopupPage[0x10] Title/Main/Other -> the
   FN_IMAGE_COMPRESSRATIO_RAW structures (page id stays 0x10, so GetFirstPageID, the Fn
   function list link, default-cursor and active-item switches all stay consistent). Missing
   item icons pu11_02..04 -> built-in 72x36 live-view bitmaps 0x3f0 th01_04 (RAW+Fine),
   0x3f1 th01_05 (RAW+Normal), 0x3ef th01_03 (RAW). Other popup resources verified present
   (cursor icons 3/4/0x606, title texts 0x2f3,0x2f4,0x2f6,0x2f7,0x2f8,0x265).
   Known cosmetic: page 0x10's default-cursor case maps only quality 1/2, so with a RAW
   quality set the cursor opens on Fine (the current-value highlight is still correct).
3. Main menu item 2 = RAW (NRW) + Fine (same as 3b).
Why RAW files don't preview in camera: playback parses type-0x200 files via
fSTO_OnPreParseImage -> fSTO_GetPreImageInfoRaw, which is an empty stub in the P600 build
(prints a log, returns -1). Needs new code (preview = SubIFD0 JPEG 4000x3000).
Why NRW Exif is wrong: ApsDngCreate builds a TIFF template once at boot with constants
(ExposureTime 0x1699810/2^28, FNumber 0/1, FocalLength 80/10, ISO 0); nothing updates them at
capture. Fix needs new code (copy Nikon's values into the DNG DB, TiffSetTag) - code cave in
uncompressed fw1 + hook is the likely route.
Sharpness: 100% centre crops (analysis/nrw_test/sharpness_jpeg_vs_raw_100pct.png): plain RAW
decode (no NR/sharpening) resolves the same detail as the JPEG; the JPEG is already strongly
sharpened (~9x Laplacian variance). Softness is optics/sensor/handholding (1/8 s), not NR at
ISO 100. Best gains: RAW + capture sharpening/deconvolution in the editor, steadier shutter
speeds; firmware sharpening changes would only add halos.

---
## 2026-11-28 (cont.) — AI-agent feasibility: Wi-Fi remote-control surface (PTP/IP)
- Camera Wi-Fi = access-point mode for the phone app ("wl ap 1", WPA2-PSK); it does not join
  other networks, so it cannot reach the internet itself. Linux 2.6.32 (MIPS) only runs Wi-Fi.
- Remote commands over Wi-Fi (Nikon Wireless Mobile Utility protocol, pcm_ptpip.c):
  fPCM_W_PTP_StartLiveView / GetLiveViewImage / GetAfAtLiveView / EndLiveView,
  InitiateCaptureRecInMedia (shutter), standard GetObjectHandles/GetObject/GetThumb/
  GetObjectInfo/DeleteObject, SetDevicePropValue.
- Settable/readable props over Wi-Fi (g_usPCM_PTP_WmaSupportedDevProp): 0x5001 Battery,
  0x5004 CompressionSetting (image quality), 0x5007 FNumber, 0x500a FocusMode,
  0x500e ExposureProgramMode, 0x5011 DateTime, Nikon 0xd05d 0xd100 0xd101 0xd102 0xd1a2
  0xd1a4 0xd1ac 0xd280 0xd303, 0xd406/0xd407. Events 0x4001-0x400d.
- Agent architecture that fits: agent + model on Mac/phone/Raspberry Pi joined to the
  camera's Wi-Fi, driving it via PTP/IP (live view, AF, shutter, download, a few settings).
  Firmware patch could later widen the remote prop list (ISO, WB, exp. comp, zoom).

---
## 2026-11-28 (cont.) — Stage 3d BUILT (menus) + stage 3e BUILT (RAW playback, experimental)
Neither flashed yet. `python3 tools/build_stage3d.py` writes both:
- patches/stage3d_raw_menus_BROKEN_do_not_flash/firmware/firmware.bin — md5 eb27b0fd7e0efa1bdf46480d916656a3
- patches/stage3e_raw_playback_BRICKED_do_not_flash/firmware/firmware.bin — md5 5fea3695d0d1d25606fdb1fd0085b262
Both start from STOCK and contain all stage-3c changes (Fn popup with 5 qualities, built-in
popup icons, RGGB CFA tag) EXCEPT 3b/3c's overwrite of the shooting-menu "Normal" item.

### Stage 3d: shooting menu = Fn popup (Fine / Normal / RAW+Fine / RAW+Normal / RAW)
- gUI_MenuMain_IMAGE_COMPRESSRATIO_0 @0x8525cbc0: +0 = item array ptr, +0x18 = item count
  (count field equals the item count in 215 of 217 menus). Items 0x1c B {Property*,1,0,0,0,-1,-1};
  Property 0x60 {Label*,0,Icon*,0,HighlightCond*,-1,-1,itemID,..}; HC 0x24 {LID,value,..,2,..};
  Icon 0x28 {IconColor*,iconID,4,..}; Label 0xc {textID,0,0}. Page table entry for this menu:
  gUI_MenuPage_MenuDiffCommon_King (P600 = "King" model-diff menus).
- fTHR_RECMENU_MenuSettingChange_Exec applies (HC[0], HC[1]) via fINF_API_ChangeCameraValue -> no
  code needed for new items. Help text uses Property+0x24 (not the +0x1c itemID); new items reuse
  itemIDs 0xbf/0xc0/0xbf (Fine/Normal-like), meaning of +0x1c still unknown.
- Icons = the camera's own status icons per value (gUI_MenuIcon_STATUS_REC_IMAGE_COMPRESSRATIO):
  1->0x1bf me18_00, 2->0x1c0 me18_01, 5->0x1c2 me18_03, 6->0x1c3 me18_04, 7->0x1c4 me18_05
  (icon IDs -> files via gUI_ResourceFile, 28-B entries {0, path*, w, h, .., builtin*}).
- Space: no dead code exists in fw1 (every >=256 B symbol is reached by jal/j/data word). Instead
  the 1212-B Fn popup block FN_IMAGE_COMPRESSRATIO_WITHOUT_RAW (0x8515261c..0x85152ad8) is
  referenced only by gUI_PopupPage[0x10] Title/Main/Other, which 3c points elsewhere -> dead.
  New 5-entry array + 3 item clusters (0x2b4 B) go at 0x8515261c; menu main ptr/count edited.
- NEW TOOL tools/zopt.py: minimum-bit re-parse of a whole chunk using ONLY that chunk's own
  Huffman codes (tables, headers, sizes unchanged); original matches are offered as hints so it
  never loses to stock. Stock fw5 chunks 231/232/240 shrink by 2115/2639/1347 bits. Token features
  of the re-parsed chunk 232 (overlapping copies, refs into the previous chunk, len 258, dist 1)
  all occur in stock streams. Chunk distance tables can lack codes (chunk 240 has no code for
  distances 3, 5, 6) - zopt handles it. NB: the camera has only ever decoded token-surgery
  chunks (3b); a fully re-parsed chunk is new on hardware, though built from the same constructs.
- Other fw5/fw2 edits use zrecode token surgery as before. Full-section decodes == target.

### Stage 3e: RAW (NRW) playback — EXPERIMENTAL
- Display side already supports NRW: ApsLoadObject -> ApsDngLoad (used by BrowseImageMain,
  IndexDrawObject, DirectImageOpen2/fEDT_StartDevelopRawPreview) opens the TIFF, reads Orientation,
  MakerNote (absence handled, no assert), 0x201/0x202 JPEG of the chosen IFD, finds SOF0, decodes.
  Our NRW: IFD0 = 160x120 thumbnail JPEG, SubIFD0 = 4000x3000 preview JPEG, SubIFD1 = CFA raw.
  The JPEG preview is INSIDE every NRW (written by ApsExifCreateDng) - no separate .JPG needed.
- Blocker was only Nikon's pre-parse: fSTO_OnPreParseImage type 0x200 -> fSTO_GetPreImageInfoRaw
  (stub). fSTO_GetPreImageInfoImg rejects non-Exif-JPEG (fSTO_IsExifJpeg) and builds a .JPG path.
- Patch (3 sites): 0x84b88bc8 jal Raw-stub -> jal fSTO_GetPreImageInfoImg; 0x84b88404/08 (JPG/MPO
  path test) -> j 0x851528d0 + nop; trampoline (24 words, freed popup block): JPEG/MPO rejoin the
  stock code unchanged; type 0x200: memset(stSTO_ExifInfo,0,0x9ec) (no stale Exif from the
  previous photo), width/height 4000x3000, join the fill-info tail 0x84b88324 with result 0.
  fSTO_CheckFileType maps 0x200 -> RAW codes 0x1a/0x1b. fSTO_GetLargeThumbnail still calls the
  stub (falls back). Encoder: tools/mips_asm.py (self-test against stock words).
- Expected camera outcomes: (a) NRW shows its preview + thumbnail (goal); (b) no change ("cannot
  display"); (c) playback misbehaves on NRW files -> reflash stage 3d. Shooting-info overlay for
  NRW will be blank (its own Exif is unreliable). `tools/nrw_info.py FILE.NRW` checks a file has
  both embedded JPEGs (verify a RAW-only shot after flashing).

### ISO below 100: not available in hardware
sSDISV_TABLEInit (the sensor gain table) follows gain = 2048/(2048-code) in 1/24 EV steps =
the Sony IMX analog-gain formula; ISO 100 = code 0 = 1.0x, the formula's floor. A "Lo/ISO 50"
setting could only be +1 EV exposure at 1.0x with a digital pull: for RAW that is identical to
ISO 100 + more exposure (ETTR) and costs a stop of highlight headroom.

### Lens correction data located (for a RAW converter, not baked into Bayer data)
fw3: g_byLENSC_LDC_DistortionMatrix (0xc46e7200) + _Z00, g_ulLENSC_LDC_Param(_16_9),
g_stLENSC_LDC, LSC shading LUTs g_uiLENSC_LSC_DataLut_R, g_byLENSC_LSC_LUT_R/G/B_Control,
CA/ACA params; setters fSeqLensCorrect_Lib_SetParam_LDC/CA/LSC/ACA, and
fSeqLensCorrect_Api_SetParam_RAWDevelop (dormant in-camera NRW development with distortion
compensation, menus PLAY_DEVELOPING_*). Next: decode the grid/LUT format per zoom step and emit
DNG OpcodeList3 WarpRectilinear + FixVignetteRadial in an NRW->DNG converter.

### Tooling
capstone needs a venv (pip install capstone numpy). keystone's dylib does not load on this Mac
(arm64) -> tools/mips_asm.py (small encoder, self-tested against stock instruction words).

---
## 2026-11-28 (cont.) — STAGE 3e BRICKED THE CAMERA (no boot)
Flashed stage 3e: updater said done; afterwards, with a charged battery and no SD card, the power
lamp flashes briefly and goes off — no screen, no lens, no beep; on USB/wall charger the same (the
normal beep + blinking charge lamp, run by the app, is gone); the Mac sees no USB device. => dies in
start-up common to all modes, before the app.
Most likely cause: fw5 chunk 232, fully re-tokenised by tools/zopt.py, broke a stock invariant that
holds for 787/787 stock chunks: stored_payload*8 == roundup(bits_used_through_EOB + 65, 1024)
(padding 65..1088 bits). Chunk 232 in 3d/3e: 91951 bits used, stored 11776 B -> 2257 bits padding
(rule: 11520 B). Hypothesis: the loader/HW advances to the next chunk by consumed position rounded
to 128 B, lands in zero padding, sees chunk type 0, aborts. All other changed chunks (and 3b's)
obey the rule. Not yet confirmed from the Zboot code.
Actions: folders renamed patches/stage3d_raw_menus_BROKEN_do_not_flash and
patches/stage3e_raw_playback_BRICKED_do_not_flash; build_stage3d.py now aborts on any chunk that
breaks the rule and writes to *_UNTESTED folders. Recovery analysis + handoff for a second agent:
HANDOFF_brick_recovery.md. mod00 BurnMain (0x80010b14) is only the burn/service entry (boot-mode
word at 0xbfc37dfc, latched by the ROM/boot stub; modes < 0x24 -> DownloadCard/Uart/Usb).
- Recovery analysis: analysis/report/brick_recovery_claude.md. Key facts: 0xbfc37dfc =
  DmaCfgShadow (HW strap copy, never written by firmware) -> service modes need the strap;
  mod09-12 are COP audio blobs (not boot stubs); halt path = Inflate stuck -> OsSysCrash (UART
  dump) -> watchdog; recovery/service_mode_sd_card/HCEMAIN.ELF = stock v1.2 payload for
  DownloadCard (service mode only).

# P600 brick after stage 3e — diagnosis and recovery options (Claude, 2026-11-28)

## Diagnosis (high confidence, not yet proven on hardware)

- Symptom: lamp flashes, then off; no screen/lens/beep; no charge mode; no USB device. With a
  charged battery and no card. => halt before the app runs, in start-up common to all modes.
- Cause: fw5 chunk 232 in stage 3d/3e breaks the stock invariant
  `stored*8 == roundup(bits_used_through_EOB + 65, 1024)` (787/787 stock chunks): 2257 bits of
  padding instead of 65..1088. All other changed chunks obey it.
- Mechanism (consistent with the code): Zboot's inflater (fw1, `Os/Inflate/...`) feeds the
  section to the HW block (MMIO 0xb9800000) and reacts to HW events — strings
  `Inflate EOO has no job!`, `Inflate EOI has no job!` (end of output / end of input) and
  `Inflate stuck` (InflateStream.c, InflateProcessor.c). If the HW walks chunks itself by
  consumed position (128-byte units), it reaches chunk 232's extra zero unit, sees no valid
  header, the stream stalls -> `Inflate stuck` -> OsSysHalt.
- Halt path (fw1): `OsSysHaltActualEx` -> `OsSysCrash` 0x841d23b8: disables the watchdog,
  `DebugSaveCrash`, `OsSysCrashInitUart`, `OsSysDump` (system dump on the UART console),
  crash handlers; `HceSysHaltHandler` -> `fDBG_CB_HceSysHaltHandler` -> `I43_WdiEnable`
  (release build) -> watchdog reset. => the "lamp on, then off" behaviour.
- Confirmation needs either the UART log (it should print `Inflate stuck` or similar) or a
  reversal of the HW chunk-advance rule in `InflateStream*.c`.

## What can and cannot select a recovery mode

- `0xbfc37dfc` = `DmaCfgShadow` (on-chip scratchpad): the copy of the chip's hardware
  configuration (boot strap) register taken at reset. Only READ in the flashed code
  (mod00 `BurnMain` 0x80010be8, mod00 `DmaCfgShadowRead` 0x80067124, fw1 `DmaCfgShadowRead`
  0x84154b78). No firmware code writes it. => the service modes are hardware-strap only; no
  button, card file or USB state chosen in software can enter them.
- `BurnMain` (mod00 = burner image, VA 0x80010b14) mode = cfg bits[7:2] (or 0x1c if bit 0x1000):
  - card download `DownloadCard`: modes 1, 4, 6, 0x1d, 0x21, 0x23
  - UART download `DownloadUart`: mode 3
  - USB download `DownloadUsb`: mode 0x1c (bit 0x1000)
  - every other mode: print and return (not a service boot)
- `DownloadCard` (Zburn/Download/Card/Card.c): mounts the card (SD / SD_ALT / MMC / MS /
  MSPRO / CF / SSFDC), takes the first root entry whose upper-cased name contains `.ELF`,
  reads it, verifies the trailing MD5 only if the burn header enables it, `Burn`s it,
  `DoReboot` / `PowerOff`. It is the same routine the normal menu update calls on its RAM
  drive file `hcemain.elf`.
- Correction to older notes: mod09..mod12 are NOT boot stubs; they are COP (audio
  co-processor) blobs (CopMasking.c, CopNmrLoop1.c, CopQTTable.c, CopTransform.c). The normal
  boot image is mod02 (Zboot: SRAM stage 0x9fc20000 + fw1 0x84100000); mod00 is the burner.
- No Main/Alt fallback was found on the inflate-failure path (it halts and the watchdog resets).

## Recovery file prepared

`recovery/service_mode_sd_card/HCEMAIN.ELF` (48,496,832 B, md5 fb2815e3fbbe1cb78b9cd4e4abd3303e)
= official v1.2 decrypted payload [0x50, 0x50+0x2e400c0), exactly what fFRM_WriteFirmwareToDram
writes to the updater's RAM drive and what DownloadCard burns (burn-header MD5 flag 0, as in the
official file). Usable only once a card-download service mode is entered.

## Options, ranked

1. **Nikon service repair** (most reliable, no risk to you): their service jig enters the strap
   mode and rewrites the firmware (or they replace the main board). Say it stopped starting after
   a firmware update; the fix is a standard firmware rewrite.
2. **DIY with the camera opened** (advanced; risk of damage). DANGER: the built-in flash's
   capacitor holds a high voltage even with the battery out; it must be discharged safely
   before touching the board.
   a. Find the UART0 pads (3.3 V, 115200 8N1) and read the boot log: confirms the diagnosis.
   b. Find the boot-strap configuration pins (COACH-6 boot source select) and set a card- or
      USB-download mode; put `HCEMAIN.ELF` on a FAT32 card (or write a host tool for the
      `DownloadUsb` protocol in Zburn/Download/Usb). Pin locations are unknown (no P600 service
      manual is public).
3. Low-odds, harmless: power on with USB connected while holding button combinations, and watch
   for any new USB device. Only useful if a button happens to be wired to a strap pin.

## Prevention (done)

`tools/build_stage3d.py` now aborts on any chunk that breaks the stock padding rule. Future
whole-chunk re-encodes must land their bit count in [stored*8 - 1088, stored*8 - 65].

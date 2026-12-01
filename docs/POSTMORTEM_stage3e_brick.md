# Post-mortem: how stage 3e bricked the camera

**Short version:** one re-compressed chunk was *too small*. Every check we ran said the image was
perfect, because every check compared the image against our own model of the decompressor. The
camera's decompressor follows a rule our model did not know about, and the official image always
obeys it.

## What happened

| Build | What it changed | Outcome |
|---|---|---|
| 3b | 3 bytes in one fw5 chunk (token surgery) | worked |
| 3e | 3c's changes + 5-item shooting menu + RAW playback; one chunk (fw5 #232) fully re-encoded by a new optimal-parse encoder (`tools/zopt.py`) | updater said "done"; the camera never started again |

After 3e, with a full battery and no card, the power lamp flashes and goes off: no screen, no
lens, no charge-mode beep, no USB device. So the failure happens in start-up code that every mode
shares, before the camera application runs.

## The cause (most likely; strong evidence, not yet observed on the serial console)

The compressed sections are a series of chunks. Each chunk header holds `stored_payload_bytes`.
In the official image, **all 787 chunks** obey

    stored_payload_bytes * 8 == roundup(bits_used_through_end_of_block + 65, 1024)

i.e. the stock encoder leaves 65..1088 bits of padding and rounds up to a 128-byte unit.

`zopt.py` found a parse of chunk 232 that was ~1,700 bits shorter than stock. We kept the chunk's
stored size unchanged (to avoid moving anything), so the chunk ended with **2,257 bits** of zero
padding: one whole 128-byte unit more than the rule allows. No other changed chunk broke the rule.

Boot-time decompression is done by a hardware block fed by Zboot (`Os/Inflate/...` in fw1). Its
error strings include `Inflate EOO has no job!`, `Inflate EOI has no job!` (end of output / end
of input) and `Inflate stuck`. The likely story: the hardware advances to the next chunk by the
position it actually consumed, rounded to 128 bytes, not by the header's size field. It lands in
our extra zero unit, finds no valid chunk, stalls, `Inflate stuck` -> `OsSysHalt` -> `OsSysCrash`
(dumps to the serial console) -> watchdog reset. That matches the "lamp on, then off" exactly.

## Why our checks missed it

We verified a lot, and all of it passed:

- the image decrypts, the updater byte sum matches, header rules pass;
- every changed section decodes, with our decoder, to exactly the intended bytes;
- every Huffman code used by the new chunks is also used by the stock stream of the same chunk;
- match distances, cross-chunk references, overlapping copies and length-258 matches all stay
  inside the ranges the stock streams use;
- nothing else in the image points into the memory block we reused.

All of these compare the image with **our model** of the decoder. The model decodes a chunk
correctly whatever its padding, so it could never see this problem. The question we did not ask:
*is this chunk shaped like every chunk the official encoder has ever produced?*

## Lessons

1. **Check against the official file's invariants, not only against your own decoder.** Before
   shipping a new encoding method, list properties that hold for 100% of stock data (sizes,
   alignment, padding, ordering, ranges) and require your output to keep them.
   `tools/check_image.py` now does this for every chunk.
2. **A new technique deserves a minimal first test.** 3e combined a new encoder with many other
   changes. A build changing one byte through the new encoder would have bricked the camera just
   the same, but we would have known which piece did it. Keep a "one new technique per flash" rule.
3. **"Only runs in playback" is not a safety argument for data that must be unpacked at boot.**
   Everything in a compressed section is unpacked at every start-up, so a framing mistake anywhere
   breaks the whole boot.
4. **Keep a recovery path before taking risks.** The P600's service download modes
   (`DownloadCard` / `DownloadUsb` / `DownloadUart` in the burner) are selected only by hardware
   strap pins; nothing in software can enter them. Find the serial console and strap pads
   *before* experimenting with anything that runs at boot.
5. **Read your own "dead code" claims with suspicion.** We were right that the reused block was
   unused, but only after re-checking with the exact key, since the first scan used data decoded with
   an older, slightly wrong key.

## State of the camera and recovery

See [brick_recovery.md](brick_recovery.md). Nothing written in flash before the app
(boot ROM, Zboot, burner) was modified, so a service-mode reflash with the official v1.2 payload
should restore it. Entering that mode needs the hardware strap (Nikon service jig, or a board-level
procedure that is not public). The camera is going to a repair technician.

## Update 2026-12-01: emulator evidence

Tested with the project's firmware emulator (the 3e image byte-for-byte as flashed, MD5 matched):

1. **3e boots fine when its sections are unpacked correctly.** Through the emulator's software
   decoder, 3e reaches shooting mode and live view with a console log identical to stock. The
   patched code itself is sound; the fault is the packing of fw5 chunk 232, nothing else.
2. **The hardware framing rule stalls on chunk 232.** Advancing to the next chunk by
   `payload + roundup(bits_used + 65, 1024)` bits lands exactly on the next header for stock
   chunks 231-233, but for 3e chunk 232 (2,257 bits of padding) it lands **256 bytes (two 128-byte
   units) early, on all-zero bytes**, where no chunk header (`02 00 00 00`) exists.
   (Correction to the wording above: two units early, not one.)
3. **What the firmware does after "Inflate stuck".** Forcing the firmware's own
   `OsSysHaltActualEx("Inflate stuck", Os/Inflate/StreamHandling/InflateStream.c, 171)` at the
   boot-loader stage: the message goes to the binary in-memory log, not the UART; the crash handler
   then fails because the UART driver cannot create event flags during start-up
   (`Attempt to call a OsEventFlagsCreateEx during initialization or ISR processing!!!! Failed to
   run CUSTOM CRASH HANDLER !!!!`, x9), gives up after 10 cascades ("Cannot store crash! Too many
   cascades!", never printed) and spins. Nothing reaches the serial port, which matches the
   silent "lamp on, then off" failure, so a serial console may show little or nothing.

Status: consistent and strongly supported, **still not observed on the hardware**. The emulator
bypasses the real loader and decompressor, so the stall itself was simulated from the inferred
rule, not reproduced.

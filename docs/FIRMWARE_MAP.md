# Nikon COOLPIX P600 — Firmware Atlas

A reverse-engineering map of `firmware.bin` (official update **P600 Ver.1.2**).
Built for reuse on future projects (other COOLPIX bodies share this platform).

- Source image: `F-P600-V12M.dmg` → `firmware/stock/extracted/P600Update/firmware/firmware.bin`
  - encrypted size 48,496,928 bytes, SHA-256 `9e0f2f2d…a53a6`
- Decrypted image: `analysis/p600_decrypted.bin` (48,496,896 bytes after the 32-byte label)
- Recovered cipher key: `analysis/p600_key.json`
- Supporting dumps: `analysis/report/` (symbols, source paths, class lists, per-subsystem symbol lists)

> Status legend used throughout:
> **[confirmed]** = read from ELF symbol tables / headers (addresses are real).
> **[named]** = taken from in-image C++/debug strings (role certain, address still inside packed/raw region).
> **[inferred]** = deduced from naming + context.

---

## 1. At a glance

| Property | Value | Source |
|---|---|---|
| Camera | Nikon COOLPIX P600 (2014 superzoom) | — |
| SoC | **Zoran COACH** (COACH-6 class, "C14" generation) | [confirmed] strings `COACH6 (I62)`, `Zoran microelectronics` |
| CPU | **MIPS32, little-endian** | [confirmed] 13 ELF headers = EM_MIPS, EI_DATA=LE |
| RTOS | **ThreadX** (+ FileX/USBX stack) | [confirmed] `Os*` wrappers, `_fx_*`, `_tx_*` |
| Toolchain | GCC 3.4.4, MIPS SDE 6.05 (Sourcery), 2006 | [confirmed] `.comment` sections |
| Build label | `COACH/Camera/Customers/Releases/Nikon/NextGen/Release/CW_N18/…` | [confirmed] source paths |
| App core | **Zcam** (Zoran camera app, C++ filter-graph) | [confirmed] source tree + RTTI |
| Sensor codename | **"Vega", 10-channel** (`CNikonCustomVega_10ch`) | [named] |
| Encryption | Nikon T1/T2/T3 XOR tables (256-byte grid, broken) | [confirmed] decrypts to code |
| Section compression | Zoran "Inflater" HW block (Huffman+LZ, chunked, magic `0x02`) | [confirmed] container+chunk format reconstructed; bitstream CRACKED offline (see Â§20) |

**One-line architecture:** a ThreadX/MIPS platform (`mod00`) boots a set of
relocatable modules and a large C++ camera application (**Zcam**) built as a
graph of image-processing *filters* driving Zoran COACH hardware blocks
(IPU/ICA/IPS/CBC/DEA) from the sensor through Bayer→YUV→JPEG.

---

## 2. How the image was decrypted (reproducible)

The body is scrambled with Nikon's legacy firmware cipher — the same family the
Nikon-Hacker tools (`nikon-firmware-tools`, `nikon-fw-key-tool`) break on DSLR /
Z bodies, but with **P600-specific tables** and a **different frame**:

```
plain[i] = cipher[i] ^ T1[i & 0xFF] ^ T2[(i>>8) & 0xFF] ^ T3[(i>>16) & 0xFF]
```

- **Grid starts at file offset 0** (DSLRs start at 0x20). The first 32 bytes are a
  plaintext label: `"P600\0…\0 Ver.1.2"`.
- Each table is 256 bytes → total key is 768 bytes, period 16 MiB.
- Recovery needs **no secret from the camera**: it bootstraps from the image's own
  constant-fill padding.
  - `T1 ^ T1[0]`: normalise repeated padding sectors (`sector ^ sector[0]`); the
    dominant family (here 256 members, 13,884 padding sectors) is the table.
  - `T2`,`T3`: majority vote of `T2[a]^T3[b]` over padding sectors, bipartite
    propagation, then a per-block frequency pass fills the gaps (256/256).
- Validation: entropy 8.0 → 7.0; `"Nikon"` ×478, readable source paths, 13 valid
  MIPS ELF headers. The P600 image is self-sufficient (no sibling firmware needed).

Scripts: `tools/decrypt_v2.py` (full pipeline), `tools/recover.py`, key in
`analysis/p600_key.json`. The same code re-encrypts (XOR is symmetric) for any
future repack.

---

## 3. Container format of `firmware.bin`

The file is a concatenation of flash **sections**. Each section is introduced by a
tiny **loader ELF** (0x54–0xb4 bytes, `ET_EXEC`, entry `0x80000600`) that the ROM
boot uses as a section descriptor; its payload follows. Boot-header / section-map
handling is in `mod00`: `GetSectionFromBootHeader`, `BurnGetSectionsMap`,
`InitRecoverSection`. A "recover area" holds a fallback copy (strings
`Restore boot header from recover area`).

Two payload kinds:
- **Raw ELF module** — directly `\x7fELF`, loaded as-is (mod00/01/06/07/08/09-12).
- **Compressed block** — header magic `0x00000002`, then ~192–206 chunks of the
  Zoran Inflater stream (see §10).

---

## 4. Full region map

`0x…` are file offsets in the **decrypted** image. (`tools/regions.py` regenerates.)

| Range | Size | Entropy | Contents |
|---|---:|---:|---|
| `0x0000_0000`–`0x0000_0250` | 592 B | 4.3 | Header + plaintext label (`P600 … Ver.1.2`), boot header, `hcemain.elf` ref |
| `0x0000_0250`–`0x0015_ebc7` | 1.4 MB | 5.7 | **mod00** — platform / bootloader / updater (ELF, 1853 funcs) |
| `0x0015_ebc7`–`0x0020_0710` | 662 KB | ~0 | zero padding (align to 2 MiB) |
| `0x0020_0710`–`0x0020_1914` | 4.6 KB | 6.3 | **mod01** — secondary loader stub (entry `0x81000401`) |
| `0x0020_2710`–`…` | 180 B | — | **mod02** — section-marker loader ELF |
| `0x0020_27c4`–`0x003c_0310` | 1.8 MB | 6.2 | uncompressed app table/strings: `Main.elf`, `Inflater.c`, `App*`, `AvFx*` |
| `0x003c_0364`–`0x0062_44a4` | 2.5 MB | 7.78 | **compressed section #1** (Inflater, 192 chunks) |
| `0x0062_44f8`–`0x0087_ef80` | 2.5 MB | 7.75 | **compressed section #2** (206 chunks) |
| `0x0087_efd4`–`0x00d0_8710` | 4.8 MB | 7.81 | **compressed section #3** |
| `0x00d0_8710`–`0x00d3_3ff8` | 178 KB | 5.9 | **mod06** — A/V codec module + media decompressors (ET_REL) |
| `0x00d3_4710`–`0x00d7_b54c` | 290 KB | 5.8 | **mod07** — A/V container/format module (ET_REL) |
| `0x00d7_b710`–`0x00d7_c5b4` | 3.7 KB | 4.1 | **mod08** — `DllExample` template module |
| `0x00d7_c5b4`–`0x0156_c710` | 8.3 MB | 6.6 | data region (tables / resources) |
| `0x0156_c710`–`0x0157_3bb2` | ~28 KB | 4.6–5.2 | **mod09–12** — ROM boot / reset-vector code (entry `0xbfc08000`) |
| `0x0157_3bb2`–`0x02e4_0100` | **26 MB** | 4.5 | **Zcam app region** — RTTI/debug strings (≈28–34 MB) + raw MIPS code (≈40 MB+) + resources/LUTs |

---

## 5. Module catalogue (the 13 ELFs)

All MIPS32-LE, GCC 3.4.4. `[confirmed]` from symbol tables.

| mod | File off | Type | Load addr | Funcs | Role |
|---|---|---|---|---:|---|
| **00** | 0x250 | EXEC | `.text 0xc00100c8`, entry `0x80010000` | 1853 | **Platform**: ThreadX wrappers, HW drivers, storage, updater, media framework, debug monitor |
| 01 | 0x200710 | EXEC | entry `0x81000401` | — | secondary loader stub |
| 02–05 | 0x2027xx… | EXEC | entry `0x80000600` | — | section-marker loaders (descriptors) |
| **06** | 0xd08710 | REL | module `Av`/codec | 214 | **AvCodec**: decoders/encoders + media `Decompress` routines; imports `DMC`,`sys` |
| **07** | 0xd34710 | REL | module `Av` | 486 | **AvFormat**: AVI/ASF/EXIF muxers, stream info; imports `Av`,`DMC`,`sys` |
| 08 | 0xd7b710 | REL | `DllExample` | 6 | module-system example/template |
| 09–12 | 0x156c710… | EXEC | entry `0xbfc08000` | 8–21 | **ROM/reset** code (`CopBoot`), scratch-pad (`.spc0`/`.spd2`), frequency setup |

Module system (COACH dynamic linker): `ET_REL` modules carry `.mod.header`,
`.mod.import.modules` (deps) and `.mod.export.list/table` (API). Observed module
names: **`sys`** (platform), **`DMC`** (Digital Media Camera core), **`Av`** (media).
`DMC`/`sys` bodies live in the packed/raw Zcam region, imported by the Av modules.

---

## 6. Platform layer — mod00 (1853 functions, fully symbol-mapped)

Dominant name prefixes (counts across image) and what they are:

| Prefix | ~n | Subsystem |
|---|---:|---|
| `Os*` | 246 | ThreadX OS abstraction (threads, semaphores, mutexes, queues, pools, timers) |
| `Usb*` | 116 | USB device stack (USBX-derived) — PTP/MTP + mass-storage + the UART/USB download path |
| `Fcu*` | 107 | **Flash Control Unit** — NAND/NOR/OneNAND/SD programming |
| `Dcu*` | 125 | Data/Display Control Unit |
| `Av* / avi / asf / mov / wav / url` | 150+ | FFmpeg-derived media framework (libavformat/libavcodec lineage) |
| `Cbc*` | 58 | **CBC** co-processor command server (config "chunks" fed to COACH HW) |
| `Gpio Rtc Uart Dma Cgu Cpu Cop` | ~200 | low-level peripheral drivers; `Cgu`=clock-gen, `Cop`=coprocessor |
| `Zlog / Debug / Printf / Monitor / TEST` | ~80 | logging + interactive debug monitor + command parser |
| `Burn*` | 19 | firmware **updater** (see §11) |
| `Pool List Linked Smdb Tl Timing Power` | ~230 | data structures / timing / power |

Source tree under mod00 + platform (from `analysis/report/source_paths.txt`):
`Os/` (391 files), `lib/` (66), `kit/` (58), `fs/` (49 — filesystem), `net/`
(44 — TCP/IP + Wi-Fi), `kernel/` (33), `drivers/` (29 — incl. `drivers/net/gmac`,
`drivers/input`, `drivers/serial/8250`, `drivers/char/*`), `mm/` (17 — memory),
`crypto/` (3), `block/`, `Messaging/`.

> Note the `drivers/*` tree mirrors Linux driver names (`tty_io.c`, `gpiolib.c`,
> `random.c`) — a Linux-derived driver layer ported onto ThreadX, typical of COACH.

---

## 7. Media framework — Av modules (mod06/07, 700 funcs)

A libav-lineage stack exposed through the module API:
- **mod06 AvCodec** [confirmed exports]: `AvCodecInit/Open/Close`,
  `AvCodecDecodeVideo/Audio`, `AvCodecEncodeVideo/Audio`,
  `AvCodecFindDecoder/Encoder[ByName]`, plus the two `Decompress` routines and
  `IMAAdpcmExpandSample` (ADPCM audio). RAWZ (`AvGetRawzDecoder/Encoder`),
  Motion-JPEG (`AvGetAdpcmImaSmjpeg…`).
- **mod07 AvFormat** [confirmed exports]: `AvAviDecInit/EncInit`, `AvAsfInit`,
  `AvExifInit`, `AvFindStreamInfo`, `AvDumpFormat`, `AvAddStream`,
  `AvFileEntryGet/Set`, `AvEstimateTrailerSize`.

These drive **movie record/playback** (the P600 does 1080p). EXIF writing for
stills also flows through here (`AvExifInit`).

---

## 8. Zcam — the camera application (C++ filter graph)

Zcam is the heart of the camera: a C++ framework where a **CDependencyGraph** of
**filters** (`CIpuHighLevelFilter`, `CSyncFilter`, `CDisplayPreparerFilter`, …)
is scheduled by **logic machines** (`CLogicMachineRTS`, `CLogicMachinePPS`) to move
frames from sensor to output. Top classes (ref counts in image):

| Class family | Role |
|---|---|
| `CIpuHighLevelFilter` / `CIpuIcaFilter` / `CIpuTask` / `CIPU_Registers` / `CIpuWritePhysical/CbcRegisterClass` | **IPU** = Image Processing Unit driver (the HW pixel pipeline + register programming via CBC) |
| `CImageProcessor` / `CStillImageServices` / `CFullResolutionSnapshot` / `CJpegCreator` | still-image processing + JPEG encode |
| `CSensorHandler` / `CSensorDriver` / `CSensorGeometry[C14]` / `CDsiDriver` / `CCustomSensor` / `CNikonCustomVega_10ch` | **sensor** subsystem (DSI = sensor interface) |
| `CExposureCtl` / `CInuDriver` / `CInuMode` | auto-exposure / integration-time control |
| `CShutter` | mechanical/electronic shutter |
| `CIpsAfStat` / `CIpsStatAfNrFilter` / `CIpsAfNrFilterData` / `CDfd` / `CDeaDriver` | **autofocus** statistics + depth engine |
| `CBayerToYuv420[Base]` / `CBpfFilter` / `CBrfFilter` / `CFullPassFilter` | Bayer processing → YUV (RAW tap) |
| `CMFPAlgorithm` / `CMfpAlgorithmMFNR` / `CMFPFlowController` | multi-frame processing / noise reduction |
| `CVideoStream` / `CVideoEncoderStream` / `CVideoConfigurationImpl` | video |
| `CArcSoundMipsAppServer` | audio DSP server |
| `CFileSystemServer` / `CServerFile` / `CPictureAlbumApplication` | storage + playback UI |
| `CMonitorCmdParser` / `CExpressionEvaluator` / `CParseObj` | debug monitor / scripting |
| `CCbcServer` / `CCbcServerExecGroup` / `CIppDriver` / `CIeuDriver` / `CDvsFlowProxyC14` | HW co-processor servers (CBC/IPP/IEU/DVS) |

Build/customisation layer: `CW_N18`, `CNikonCustomVega_10ch` (Nikon-specific sensor
tuning), `Main/Hce/*` (HCE = Host Camera Engine: `Main.c`, `HceCallbacks.c`,
`HceGpioInit.c`, `HceI2CAccess.c`, boot `Hce_1st.c`).

---

## 9. Key subsystems in depth

### 9.1 Still-capture pipeline — and the RAW tap  *(goal: RAW)*
`StillCapture*` is the most-referenced symbol group (1063). Flow
(PreCaptureProcessing → sensor read → Bayer filters → BayerToYuv → JPEG →
PostCaptureProcessing), with these concrete tap points **[named]**:

- `CFullResolutionSnapshot` — the full-res capture path. Methods incl.
  `ApplyRawSnapshotFilters()`, `CBufferLoaderThread::AllocateAndLoadOneSetOfBuffers()`,
  `CWaitForSnapshotThread::WaitForSnapshotBuffer(tagSSENSORFRAMEAINFO…)`.
  **→ a "raw snapshot" filter path already exists in the firmware.**
- `CFullPassFilter::SaveRawGeometryInSample(tagSVIDEOINFO*)` — raw geometry is
  already captured into the sample descriptor.
- `CBayerToYuv420Base::CreateGraph()/InitGraphParameters()` and
  `CDvsFlowProxyC14::Feed_1_1_BayerImage()` — the Bayer→YUV conversion. **The
  Bayer buffer that feeds this is the DNG source.** A RAW feature = intercept the
  1:1 Bayer buffer before `CBayerToYuv420` and write it out (sensor geometry from
  `CSensorGeometryC14`, which the B700's NRW path also uses).
- `CJpegCreator` — where the JPEG is emitted (parallel output point).

### 9.2 Autofocus  *(goal: better AF)*
Contrast-detect statistics engine **[named]** (`AfStat*`, driven by `CIpsAfStat`):
`AfStatOpenProcessFrame[Capture]`, `AfStatProcessFrame`, `AfStatGetEdges`,
`AfStatGetSampleLine[Capture]`, `AfStatSetThresholds`, `AfStatSetNoise`,
`AfStatSetRequestedDimensions`, `AfStatPreviewOpen/Process/Close`,
`AppAfStatGetEdges`. These compute the edge/contrast score the lens-drive loop
hill-climbs.

Plus a full **Depth-from-Defocus** engine — `CDfd` (~30 methods:
`DfdRun`, `CreateDepthMap`, `CalculateCurrentDepthEstimation`,
`AnalyseAndEstimateParabolic`, `DfdGetFocusPositionList`,
`CalculateSubWinFocusPositions`, `DfdParabolicEstimate(float)`) backed by a HW
**Depth Estimation Accelerator** (`CDeaDriver::WriteDfdLutsToRegs`,
`CDeaTask::ConfigureDfd`) and calibration (`CDfdCalibDataParser::DumpZoomApertureDfd`,
`GetAperturesNum`). AF improvements (focus limiter, trap focus, peaking,
bracketing) would hook the `AfStat*`/lens-drive loop; a faster search can exploit
the existing `CDfd` depth hint.

### 9.3 Exposure / metering
`CExposureCtl` **[named]**: `Apply()`, `AntiFlicker(float)`,
`GetIntTimeFromEvtt(float)`; App API `AppSetExposure[Ex]`, `AppSetCustomExposure`,
`AppSetExposureDeviation[Ex]`, `AppGetExposureValueStep`. Integration time is
written to the sensor via `CInuDriver::SetExposure` /
`CDvsFlowProxyC14::FeedExposureTime` and rolling-shutter correction
(`FeedRollingShutterCorrection`).

### 9.4 Sensor
`CSensorDriver`/`CSensorHandler` over `CDsiDriver` (DSI port config
`WritePortParametersBySensorMode`), geometry `CSensorGeometryC14`, Nikon tuning
`CNikonCustomVega_10ch`, power `ESensorPowerMode`. Base API `SensorGetCaps`,
`SensorSetMode`.

### 9.5 Image Processing Unit (COACH HW)
`CIPU_Registers` + `CIpuWritePhysicalRegisterClass`/`CIpuWriteCbcRegisterClass`
program the pixel hardware; `CIpsCfg`/`CIpsStatisticsBlock`/`CIpsHighLevelDriver`
= IPS statistics (AF/AE/AWB stats come from here); `CIca*` (ICA grid memory /
tasks) = geometric correction (`CStillCaptureLdcZeroGrid` = lens-distortion
correction, `CIpsLsSensorFilterData` = lens-shading).

---

## 10. Section compression (status + how to finish)

The three big sections (§4) are a **custom Zoran "Inflater"** stream, source
`Zcam/Zboot/Inflater/Inflater.c`, loaded by `Zcam/Zboot/Loader/Loader.c`.
Characterised so far:
- Per-section header: `u32 magic=0x02`, then fields `[uncomp?, …]`; followed by
  ~192–206 **chunks**, each itself starting `0x02` + a small header, ~12 KB each.
- It is **not** zlib/lzma/lz4 (all rejected). It uses explicit in-stream tables
  (Huffman/LZ hybrid) — the media-codec `Decompress` in mod06 (@`0xa008`, @`0xfea4`,
  file `0xd134d4`/`0xd19370`) shows the token/shift style but the firmware-section
  inflater is the `Zboot` one.

**To fully unpack** (next sub-project): disassemble the `Zboot` Inflater (MIPS),
reimplement it in Python, expand the 3 sections, then re-run `tools/carve.py` on the
result to recover **Zcam function addresses** (the `CDfd`/`StillCapture`/`AfStat`
code bodies). Not required for the architectural map above — most Zcam RTTI, the
sensor/AF/exposure method names and the capture-pipeline shape are already readable
in the raw region.

---

## 11. Update / burn path  *(for a future flash)*

The on-camera updater is **Zburn** (`Zburn/*`, `mod00` `Burn*`). Menu "Firmware
version → update" runs: validate → `Decompress`/apply records → reboot
(strings: `START BURNING`, `UNABLE TO UPGRADE. FULL BURN MUST BE PERFORMED!`,
`Restore boot header from recover area`).

Functions to satisfy when repacking **[confirmed]**:
- `BurnMain`, `Burn`, `BurnGetSectionsMap`, `GetSectionFromBootHeader`,
  storage back-ends `BurnSdMmc/Nand/Nor/OneNand/LbaNand/Ide`.
- **Integrity**: `BurnHashInit/Update/Fanalize[sic]/Exit/Manager`,
  `BurnSetUniqueId`, `InitRecoverSection`. A modified image must recompute these
  hashes/CRCs or the updater refuses it.
- Transport in: SD card (`Zburn/Download/Card/Card.c`), USB
  (`Zburn/Download/Usb/UsbProtocol.c`), UART (`Zburn/Download/Uart/Protocol.c`).

Repack recipe (when ready): edit decrypted bytes → fix module/section CRCs
(`decrypt_firmware.py` CRC16-0x1021 model is the DSLR analogue; confirm the P600's
in `BurnHash*`) → re-apply the XOR tables (`p600_key.json`) → restore the 32-byte
label → write `firmware/firmware.bin` into a DMG/update folder.
**Flashing risk is real and starts here; nothing above touches the camera.**

---

## 12. Reproduction / toolbox

In `tools/`:
- `dmg_extract.py` — pull `firmware.bin` out of the Nikon `.dmg` (read-only UDIF/HFS+).
- `decrypt_v2.py` — recover tables + decrypt (writes `analysis/p600_decrypted.bin`).
- `carve.py` — find/parse/carve ELF modules → `analysis/modules/`.
- `modmeta.py` — module import/export + symbol dump → `analysis/report/`.
- `regions.py` — full region/entropy map.
- `cipher_id.py`, `structure.py`, `entropy.py` — cipher diagnostics.

Dumps in `analysis/report/`: `all_symbols.txt`, `func_names.txt`,
`source_paths.txt`, `zcam_classes.txt`, `af_syms.txt`, `raw_syms.txt`,
`ae_syms.txt`, `burn_syms.txt`, `module_meta.json`.

---

## 13. Where to start for the two features

- **RAW:** intercept the 1:1 Bayer buffer at `CDvsFlowProxyC14::Feed_1_1_BayerImage`
  / before `CBayerToYuv420`, using geometry from `CSensorGeometryC14` and the
  existing `CFullResolutionSnapshot::ApplyRawSnapshotFilters` / `SaveRawGeometryInSample`
  scaffolding; emit DNG. (The sibling **B700** natively writes NRW raw and shares this
  platform — its enabled path is the reference.)
- **Autofocus:** hook the `AfStat*` edge-score loop and the lens-drive command for a
  focus limiter / trap focus / peaking / bracketing; the `CDfd` depth engine offers a
  coarse distance prior to speed up search.

Both require unpacking the Zcam sections (§10) to get code addresses before patching.

---

## 14. Decompression investigation (the remaining wall)

**Goal:** unpack the three compressed sections to expose the Zcam code bodies at
instruction level (total coverage).

### Section load / decompress map (recovered from the marker ELFs)
Each compressed section's loader ELF gives source, compressed size, decompressed
size and RAM target:

| Section | Compressed @ | Comp size | Decompressed size | Loads to (vaddr / paddr) |
|---|---|---:|---:|---|
| 1 | `0x3c0364` | `0x264140` (2.50 MB) | `0x426c00` (4.35 MB) | `0x842b5b00` / `0xc42b5b00` |
| 2 | `0x6244f8` | `0x25aa88` (2.46 MB) | `0x458600` (4.55 MB) | `0x846dc780` / `0xc46dc780` |
| 3 | `0x87efd4` | `0xb39f0` (0.72 MB) | `0x101500` (1.05 MB) | `0x84b34e00` / `0xc4b34e00` |

The uncompressed **Zboot loader** is the mod02 payload at file `0x205ef8`, loaded to
`0x84100000` (1.78 MB of real code; ~4470 function starts). It contains the
decompressor: strings `DirectDecompressRaw`, `Inflater`, `[Segment Inflate] - Start/End`,
`Inflater: Unrecognized type`, `InflaterQueue`, and source files
`Zcam/Zboot/Inflater/Inflater.c`, `Zcam/Zboot/Loader/Loader.c`,
`Os/Inflate/StreamHandling/InflateStream.c`, **`Os/Inflate/HwAcceleration/InflateProcessor.c`**.

### What the codec is — and why offline unpack is hard
- **Proprietary Zoran "Inflater"**, type-dispatched (chunk magic `0x02` = a method id;
  `Inflater: Unrecognized type` is the dispatch error). Chunks ~12 KB, ~192–206 per
  section, each `02 00 00 00` + header.
- **Not** zlib / raw-deflate / gzip / lzma / bz2 — tested at every offset 0–0x200,
  including reversed bit order (the hardware-inflate gotcha). No match.
- **Evidence it is hardware-assisted:** the explicit `…/HwAcceleration/InflateProcessor.c`
  module, and the software loader shows **no dense bit-manipulation inner loop**
  (max ~9% bit-ops) — i.e. no software LZ/Huffman decoder. The CPU appears to set up a
  job and let a COACH hardware block do the decode.
- **Emulation attempt:** mapped the loader in a MIPS emulator (Unicorn) and drove 50
  candidate functions × 2 calling conventions with a real chunk — no function produced
  decompressed output. Consistent with the decode not being pure CPU software.
- **Published work:** the SoC is the Zoran **COACH-6 (ZR3644x)**; there is **no public
  tool** to decompress COACH firmware. (Closest precedent: Samsung-NX / Fujitsu-M7MU
  LZSS was cracked by reversing the camera's own software decompressor — but that one
  was software, not a HW block.)

### Two routes to true total coverage (code bodies)
1. **Reverse the Inflater fully (offline).** Disassemble `Inflater.c` + `InflateProcessor.c`
   in the Zboot segment, recover the exact bit format and (if HW) the register/DMA
   programming, reimplement it. Uncertain: if the actual bit-decode is in silicon, the
   format may be underivable without Zoran's (non-public) HW spec.
2. **Dump decompressed RAM from the running camera (reliable).** At boot the camera
   inflates all three sections to `0x842b5b00 / 0x846dc780 / 0x84b34e00`. Read those
   ranges from a live P600 via its debug path — the firmware has an on-board monitor
   (`CMonitorCmdParser`, `CExpressionEvaluator`) and the Zburn USB/UART download
   protocol (`Zburn/Download/{Usb,Uart}/…`). This needs the physical camera and a
   debug/UART or USB-monitor hookup, but yields the exact decompressed image.

### Coverage status
- **Decrypted:** 100% of the image.
- **Instruction-level code:** platform `mod00` (1853 fns), media `mod06/07` (~700),
  Zboot loader (~hundreds), ROM boot — **all covered**.
- **Architecture-level (names/pipeline, not yet addresses):** the **Zcam camera app**
  (capture, AF, AE, sensor, Bayer→YUV, IPU) — bodies still inside the compressed
  sections above.

---

## 15. Debug / dump access surfaces (verified from decrypted mod00)

The core debug **Monitor** and its transports are in `mod00` (decrypted, symbol-mapped),
so these are confirmed by disassembly.

### Monitor console is ENABLED at boot (UART, 115200)
- `HceGetMonitorType()` @`0xc001ce94` returns a **hardcoded `0x21`**.
  Per the COACH monitor-type bitfield (bit0=console on, bit5=115200 baud, port bits
  select the port; clear = UART0): **console ON, 115200 baud, UART0**.
- `DebugConvertMonitorTypeToBaudRate()` @`0xc005342c` confirms bit5 → 115200.
- `DebugGetMonitorType()` @`0xc0052440` instead reads a **runtime variable at
  `0xc00cdc50`** — the monitor type can also be changed at run time.
- Implication: a live serial debug console exists on the UART pads **with no patch** —
  this is the cleanest dump path once a 3.3V UART adapter is attached.

### Monitor internals
- `MonitorParse`, `MonitorPreParse`, `MonitorPrompt`, `MonitorGetC0Reg`,
  `MonitorDumpAll` @`0xc0054330` (calls `OsSysDump` — a task/system state dump, not a
  read-by-address), `MonitorCrash*`.
- `MonitorRegisterFunctions` @`0xc001ce3c` is a **stub (returns 1)** — the full command
  set (incl. any read-memory-by-address command) is registered at runtime by the app's
  `CMonitorCmdParser` (inside the compressed Zcam). So the stock rich command list isn't
  visible until Zcam is decompressed or dumped.

### Transports (all in mod00)
- `UsbClientCommand` @`0xc001ce9c` — 2-byte command/response over USB **control (setup)**
  transfers (`UsbDeviceReadSetup`/`UsbDeviceWrite`), buffer `0xc013f054`.
- `UartClientCommand` @`0xc0010cfc` — 2-byte exchange over UART FIFO (`UartReadFifo`/
  `UartWriteFifo`), echoes `'T'` (0x54).
- `DownloadUsb` / `DownloadUart` / `DownloadCard`; flash-write handlers
  `UsbOnWriteFlashBurst` / `UartOnWriteFlashBurst`.

### Dump routes to the decompressed Zcam (`0x842b5b00` / `0x846dc780` / `0x84b34e00`)
1. **UART (hardware, no firmware change):** console is already live at 115200/UART0.
   Attach adapter, drive the monitor. Simplest once opened up.
2. **USB, no hardware:** patch `mod00` — either flip `HceGetMonitorType` (change the
   `0x21` constant to set the USB port bit) **or** add a tiny routine that dumps the three
   regions over USB — then repack (satisfy `BurnHash*`) and flash via **SD card**. All the
   enabling code is in the decrypted `mod00`, so this patch is writable now; only the
   repack + flash risk remain.
3. A stock-USB, no-patch dump depends on whether `UsbClientCommand` reaches a
   read-memory command in the runtime monitor — unconfirmable until Zcam is dumped
   (chicken-and-egg). Route 2 sidesteps it.

---

## 16. Dual-OS architecture + Wi-Fi (new)

**The P600 runs TWO operating systems**, like other COACH/Z-Camera designs:
- **ThreadX** — the camera: platform (`mod00`), Zcam app, image pipeline, AF/AE/capture.
- **Linux** — networking / connectivity. Kernel banner `#4 PREEMPT Tue Dec 10 10:54:52
  JST 2013`, cmdline `console=ttyS0,115200n8`. Linux tree present: `net/core`,
  `net/ipv4` (tcp/ip/route/fib/igmp…), `drivers/net` (`gmac`, `ks8842`, `tun`),
  `drivers/char` (tty/vt/random), `fs/`, `mm/`, and a full **NFSv4 client**.
- **Bridge:** IPC over BSD sockets — `Os/Ipc/Coach14b/Ipc{ListenerServer,MessageHandlers,
  Messages,SenderStubs,Services}BsdSockets.c`. (Chip generation: **COACH 14b**.)

### Wi-Fi
- **SDIO-attached Wi-Fi module**, platform codename **"Pollux"** (`C2V_18Mpx_Pollux_WiFi`).
  Driver: `FcuSdio*` (`FcuSdioInitialize/MultipleRead/MultipleWrite/ReadRegister…`),
  `ApiLinuxSdioSetup`, `_fx_sd_driver_sdio`.
- **What it exposes:** **PTP/IP** (`AppPtpIpConnect/Disconnect/Initialize/SetEnabled/
  Start/Stop`) — i.e. the Wireless Mobile Utility: remote capture + image download. Same
  command *surface* as USB PTP; **no memory access** by itself.
- No `telnet` / `httpd` / `gdbserver` strings found. Connectivity is PTP/IP + the Linux
  net stack.

### Why Wi-Fi matters for access (leads, not yet proven)
1. **The Linux subsystem is a bigger, more familiar attack surface** than the ThreadX
   monitor. It has a full TCP/IP stack and NFS. If any service binds to the WLAN
   interface, it's reachable over Wi-Fi.
2. **The IPC-over-sockets bridge** (ThreadX↔Linux) may be reachable over WLAN — needs RE
   of its bind address/port and message set (handlers are in Zcam/Linux side).
3. **The Linux kernel/rootfs looks separately extractable.** Linux code+strings cluster at
   **~`0x2800000` (40 MB)** in the resource tail as **raw MIPS** (disassemblable), with a
   possible **gzip** blob at ~`0x29f1f10`. Linux uses **standard formats** (gzip, raw, maybe
   JFFS2) — unlike the proprietary Zcam "Inflater" — so this OS can likely be extracted with
   ordinary tools (binwalk/gzip). That is a **parallel path to coverage** of the whole
   networking/Wi-Fi half, and the place to look for a Wi-Fi access vector.

### Net effect on the two goals
- Wi-Fi does **not** hand us a RAM dump directly (PTP/IP only).
- But the **Linux half is extractable now** (standard formats), and may host a
  network-reachable service (IPC bridge) — worth pursuing both for total coverage and as a
  no-hardware access route.

---

## 17. Linux subsystem — extracted & inventoried

Carved raw kernel: `analysis/linux/vmlinux_raw_0x2860000.bin` (image region ~`0x2860000`–`0x29f1000`, ~40–44 MB). It is **uncompressed** (banner + kernel strings are plaintext), so it's directly analyzable.

### Identity
- **Linux 2.6.32-ts-mipsisa32r2**, gcc 4.4.6, build `#4 … Tue Dec 10 2013` (JST). MIPS32r2.
- Boot: `console=ttyS0,115200n8` (same UART as the ThreadX monitor).
- **Key consequence:** 2.6.32 is **open source** — the generic kernel is already "known"; only
  the *vendor additions* need reverse engineering. That makes the Linux half a small RE target.

### What the kernel contains
- Full **TCP/IP** (`inet_init`: ICMP/TCP/UDP/IPv4), packet / netlink / unix / **pfkey** (IPsec) sockets.
- **NFSv4 client** + `lockd` + `sunrpc` (heavy presence) — `nfsaddrs=`, NFS-root capable.
- Block layer + a **journaling filesystem**, tty layer, devtmpfs, `request_module`/`modprobe` module loading.
- **Vendor bridge:** `Ipc_Connector_Video_Create` — the ThreadX↔Linux **IPC-over-sockets** connector (carries video/data between the two OSes).

### What is NOT here
- **No Wi-Fi driver in this kernel region** (no `cfg80211`/`mac80211`/`sdio` wireless strings).
  SDIO/Wi-Fi is handled largely **ThreadX-side** (`FcuSdio*` in mod00) plus `ApiLinuxSdioSetup`;
  any Wi-Fi `.ko` would be in the userspace partition.
- **No userspace rootfs in this update image** — no busybox, hostapd, wpa_supplicant, daemons, or
  `.ko` files. The Linux **rootfs is a separate flash partition**, not contained in `firmware.bin`.
  (So `firmware.bin` = boot + ThreadX/Zcam + Linux **kernel** + resources; the Linux userspace lives
  elsewhere on the camera's flash.)

### Wi-Fi access — refined conclusion
- Over the air, Wi-Fi exposes **PTP/IP** (Wireless Mobile Utility: remote capture + image download),
  serviced through the **IPC bridge** to the ThreadX/Zcam side. Same command surface as USB PTP —
  **no memory access, no shell**.
- The kernel also has NFS and the `Ipc_Connector_Video` socket service. These are the only non-PTP
  network surfaces seen; whether any binds to the WLAN interface (vs loopback for the internal
  ThreadX↔Linux link) is the open question and the thing to probe for a wireless access vector.
- No `telnet`/`httpd`/`gdbserver` anywhere.

### Coverage scoreboard (total-coverage goal)
| Component | State |
|---|---|
| Decryption of whole image | ✅ done |
| ThreadX platform `mod00` (1853 fns) | ✅ instruction-level |
| Media modules `mod06/07` | ✅ instruction-level |
| Zboot loader + ROM boot | ✅ instruction-level |
| Zcam camera app (AF/AE/capture/Bayer) | ⛔ bodies behind proprietary HW "Inflater" — needs device dump |
| Linux **kernel** | ✅ extracted (open-source 2.6.32 base + small vendor surface: IPC connector, board drivers) |
| Linux **userspace/rootfs** | ❓ not in this image — separate flash partition |

---

## 18. Update integrity / repack requirements (reverse-engineered from mod00)

The updater's integrity check is **plain, unkeyed MD5** — the weakest practical scheme, and fully forgeable.

### How the check works (`DownloadCard` / `DownloadUsb` → `BurnHash*`)
- The image payload is laid out as **`[ payload ][ 16-byte MD5(payload) ]`** (digest appended at the end).
- Verify flow per block/section:
  - `BurnHashInit(ctx)` → `md5_init`
  - `BurnHashUpdate(ctx, buf, len-16)` → `md5_append` over everything **except the last 16 bytes**
  - `BurnHashFanalize(ctx, buf+len-16)` → `BurnHashManager` does `md5_finish` then `memcmp(computed, last16, 16)`; equal ⇒ success code 3.
- `BurnHashManager` @`0xc001bde4`; `md5_init`@`0xc00513d0`, `md5_append`@`0xc005140c`, `md5_finish`@`0xc0051550`.

### Why it's forgeable
- **No secret key** is mixed into the MD5 (not HMAC/keyed — `md5_finish` runs on the data context alone).
- **No asymmetric signature** anywhere in the image — grep for rsa/ecdsa/ecc/sha1/sha256/x509/sign/verify/pkcs/pubkey returns **nothing**. The firmware is **not signed**.
- ⇒ A modified image is accepted as long as the appended MD5 matches the (modified) payload. Anyone can recompute it.

### Transport / container
- `DownloadCard` uses **FileX (FAT)** (`_fx_media_open`, `_fx_directory_*`, `_fx_file_read`) and looks for an **`.ELF`** file on the card. `DownloadUsb` is the USB-service equivalent. Both feed the same MD5 verify.

### Repack recipe (what a valid modified image requires)
1. Edit the decrypted payload (the patch).
2. ~~Recompute section/module CRCs~~ — **RULED OUT (2026-11-28):** no CRC anywhere in mod00 (no symbol, no polynomial, no call). Integrity is plain MD5 only.
3. **Recompute MD5** over the payload and write it as the trailing 16 bytes.
4. **Re-encrypt** with the recovered XOR tables (`p600_key.json`) and restore the 32-byte label.
5. Label version **≥ the installed one** (camera is v1.0 → label v1.1/v1.2) to pass the updater's version gate.
6. No signing key is needed — there is none.

**Bottom line:** there is **no cryptographic barrier** to installing modified firmware on the P600. The only real risks left are getting the byte layout exactly right and the physical-flash brick risk.

## 19. Container / boot-header layout (for repack tooling)

### Boot header fields (from `PrintBootHeaderProperties` @0xc001a800, base = header ptr)
| off | field | meaning |
|---|---|---|
| 0x000 | MainAddr | main code area address |
| 0x008 | MainSize | main code size |
| 0x010 | AltAddr | **alternate/recovery** copy address |
| 0x00c | AltSize | alternate size |
| 0x204 | ulResourceAFileSize | **Resource A stored (compressed) size** |
| 0x208 | ulResourceBFileSize | Resource B stored size |
| 0x20c | ulResourceCFileSize | Resource C stored size |
| 0x210 | ulUserAreaFileSize | user-area stored size |
| 0x214 | ulResourceAVirtualSize | **Resource A decompressed size** |
| 0x218 | ulResourceBVirtualSize | Resource B decompressed size |
| 0x21c | ulResourceCVirtualSize | Resource C decompressed size |
| 0x220 | ulUserAreaVirtualSize | user-area virtual size |
| 0x224 | Code area size | |
| 0x228 | Image Area Size | |
| 0x22c | User area mode | |
| 0x230 / 0x310 | User Area Start / Phys Start | user partition location |
| 0x314 | User Area Actual Size | |

**Resource A/B/C (File vs Virtual size) = the three compressed Zcam sections** (file=compressed @0x3c0364/0x6244f8/0x87efd4, virtual=decompressed 0x426c00/0x458600/0x101500). The boot header is the authoritative source for their sizes.

### Section table
- `GetSectionFromBootHeader(hdr, i)`: entry size **36 (0x24) bytes**; entry i≥1 at `hdr+0x214+i*36`, entry 0 at `hdr+0x3bc`. (Exact 36-byte field layout — offset/size/loadaddr/CRC — still to be pinned from the burn-write code.)
- Sizes are counted in **512-byte sectors** (`<<9` in `BurnGetSectionsMap`).

### Update entry points
- **Normal menu update** (what we'd use): running Zcam → "Firmware version → update" → `DownloadCard` (SD/FileX/FAT, looks for `.ELF`) → MD5 verify (§18) → burn.
- **Recovery mode** `BurnMain` @0xc0010b14: minimal init, then reads a **hardware strap** at `0xbfc37dfc` (bit12 + a 6-bit mode field) and dispatches via a jump table to `DownloadCard` / `DownloadUart` / `DownloadUsb`. This is the factory/service path — strap-selected, not needed for a normal flash.

### Brick-recovery note
The **Main + Alt dual areas** plus the strap-triggered `BurnMain` recovery download suggest a genuine recovery path exists (bad Main may fall back to Alt, and a service strap can force a re-download). Not a guarantee, but better than a single-bank design.

---

## 19. Inflater fully reverse-engineered (2026-11-28)

Full write-up: `analysis/report/inflater_RE.md`. New tools: `tools/zb.py`,
`tools/zdis.py`, `tools/zdis2.py`; data: `analysis/zb_callgraph.json`,
`analysis/zb_xref_str.json`.

**Software (fully mapped, [confirmed]):** a ThreadX task drains an `InflaterQueue`
(obj @0xc594a144), dispatching on `msg.type` via a 6-entry table @0xc41e4a94
(type 3 = inflate-segment -> `IS_pump` @0x841f24c0). The loader `0x841e1dd0` reads
each section's marker-ELF header and posts one message per `PT_LOAD` phdr. The
stream-data layer (`InflateStreamData.c`) hands the HW raw `(addr,len)` buffers.

**Decode is HARDWARE.** `InflateProcessor.c` (`Os/Inflate/HwAcceleration/`) just
programs a scatter-gather DMA decompression accelerator at **MMIO 0xb9800000**:
`+00` trigger, `+10`/`+18` control/enable, `+24` SG descriptor feed, `+28/2c`
base, `+30/34` length, `+3c` status (poll `&0xfff==0xa0` = done); done-IRQs on
vectors 0xc4/0x12d; word-aligned input required. The inflate cluster contains
**zero shift instructions** -> there is no software bit-decoder. The exact
Huffman-table encoding + LZ token bitstream is defined in COACH silicon and is
**not reconstructable from firmware alone.**

**Container (reconstructed):** marker ELF per section; each `PT_LOAD` phdr =
{p_offset=comp blob, p_vaddr=load addr, p_filesz=comp size, p_memsz=decomp size,
p_align=4}.

**Chunk (reconstructed + verified vs data):**
`{u32 magic=2; u32 decomp_size; u32 comp_size; u8 tables[~1.5KB]; u8 payload[comp_size]}`.
Tables are low-entropy (3.2-3.9), payload high-entropy (~7.1). Verified on all 38
section-3 chunks (gap - comp_size = table_size = 1304-1720 B). dec/comp ratio
2.0-2.7x (code) down to 1.03x (incompressible resource tail, non-2 magic).

**Ruled out:** zlib/DEFLATE/gzip and plain/Okumura LZSS (empirical). It is a Zoran
explicit-table Huffman+LZ codec, DEFLATE-family but bitstream-incompatible. No
public COACH decompressor exists.

**Path forward:** live UART RAM dump of 0x842b5b00 / 0x846dc780 / 0x84b34e00
(console already enabled) is the reliable route to the decompressed Zcam code.

---

## 20. Inflater CRACKED — Zcam decompressed (2026-11-28)

The proprietary Inflater was fully cracked offline (external work in
`inflater/`, independently verified here) — correcting §19's "bitstream
HW-defined / not reconstructable" conclusion. Full detail: `analysis/report/inflater_RE.md` §9.

- Codec = **DEFLATE semantics** (lit/len/dist/EOB, length bases 3-258, canonical
  RFC-1951) with Zoran-specific table serialization, chunk framing, extra-bit
  packing; 32 KiB LZ history carries across chunks within a section.
- Chunk header (16B): type(=2), expanded_size, stored_payload_size, u16 litlen_table_bytes,
  u16 dist_table_bytes; then 2 Huffman tables; then payload (MSB-first, byte order).
- **Also fixes our cipher key:** `p600_decrypted.bin` had a residual constant XOR in
  8× 64 KiB blocks = 8 wrong T3 entries (T3[0x3e],T3[0x40]^0x5f; T3[0x7a],T3[0x8f..0x93]^0x11).
  Correct these in p600_key.json for byte-exact re-decryption / repack.
- Decoded images (verified by plaintext witnesses + hashes + MIPS): 
  `inflater/zcam_section_{1,2,3}.bin` @ 0x842b5b00 / 0x846dc780 / 0x84b34e00.
- Coverage is now 100% instruction-level. Next: carve/disassemble the Zcam images for
  the RAW tap (CBayerToYuv/CDvsFlowProxyC14) and AF (AfStat/CDfd) per §13.

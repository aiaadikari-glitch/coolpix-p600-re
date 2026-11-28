# P600 Firmware — System Architecture & Hardware Map

## 1. SoC and CPU
- **Zoran COACH** "Camera On A CHip" (ZR3644x family; COACH-6p / ZR36442-class,
  supporting up to 16 MP — the P600 is 16 MP). Source tree references `B_C14/Src`
  and `C14/Src` (COACH-14 generation naming).
- **MIPS32 little-endian** core (M4KE-class, ~108 MHz). Code executes from DRAM via
  cache. Confirmed by: valid MIPS prologues throughout, `03e00008` (`jr $ra`) counts,
  and the toolchain symbols (`__libgcc`, `__libstl`, `__libsupcpp`).
- Dedicated hardware accelerators do the heavy imaging (see §5): IPU, scaler, face
  detector, composite/HDMI video, JPEG/CBC, an inflate unit, and an ARC co-processor.

## 2. Operating systems (dual-OS)
- **ThreadX RTOS** runs the camera application (the `Hce`/`Zcam`/`Os` C++ world).
  Symbols: `_tx_*`, `crt0_start` @0xc0000600, `cop_crt0_start` @0xc0000764.
- **Linux** runs alongside for specific tasks (networking/Wi-Fi, V4L). Markers:
  `__linux_mem_start` 0xc0100000, `LinuxLoadRamDisk`, `LinuxStartKernel`,
  `cam/Linux/LinuxEnv.c`, `Os/Linux/VideoForLinux`. The Linux kernel + a gzip
  initramfs are carried in the image (see subsystems/wifi.md, FIRMWARE_MAP §17).

## 3. Address spaces
- **Code executes at 0x84xxxxxx**; the **same memory is aliased at 0xc4xxxxxx**
  (+0x40000000) for data access (cached vs uncached views). The linker map lists
  symbols in the 0xc4 space; subtract 0x40000000 to get the load/exec address.
- Platform/ThreadX core + boot live at **0xc0xxxxxx** (this is `mod00`, the
  uncompressed platform ELF analysed separately; HAL: GPIO/UART/DMA/USB/FileX/Burn).
- **MMIO hardware registers at 0xb0000000–0xbfffffff** (see §5).

## 4. Flash image layout (6 sections)
From the linker map `__fb_section_N_start/end` markers (load addresses):
| Sec | Load range | Contents | Decompressed? |
|----|---|---|---|
| 1 | 0x84100000–0x842b5a84 | zboot/loader, embedded module headers, profiler | n/a (loader) |
| 2 | 0x842b5a94–0x846dc700 | **Display stack** (Os/Display, VOPU/OSD/LCD) | yes → zcam_section_1.bin |
| 3 | 0x846dc710–0x84b34d80 | **Hce camera app**: 3A/AF, capture seq, face, AWB | yes → zcam_section_2.bin |
| 4 | 0x84b34d90–0x84c36300 | **Nikon MakerNote / Exif / metadata** | yes → zcam_section_3.bin |
| 6 | 0x84c36310–0x84c4e600 | camera-parameter table (Zoran "Camera Parameters Form") | yes → fw6_0x84c36380.bin |
| 5 | 0x84c4e610–0x8583ac00 | **imaging/codec libs**: png, freetype, jpegz, morpho ImageStabilizer (~12.5 MB) | yes → fw5_0x84c4e680.bin |
Plus ARC co-processor blobs (`_binary_arc{0-3}_code/data`, `*_mfnr_*` = multi-frame
NR) and DVS (digital video stabilizer) test blobs near `__bss`.

Image is XOR-encrypted (T1/T2/T3 keystream + 8 residual-XOR blocks, see NOTES) and
the app sections are DEFLATE-family compressed (custom hardware-table serialization,
decoder in `inflater/p600_inflate.py`).

## 5. Hardware peripheral map (MMIO page → driver functions)
Derived by aggregating every `lui`→MMIO address across all 52,681 functions
(`analysis/functions.json`). This is the hardware-level index: to see how a block is
driven, grep functions.json for the page or the listed functions.
| MMIO page | Hardware block | Representative driver functions |
|---|---|---|
| 0xb6000000 / b6001000 / b6004000 | **IPU** (Image Processing Unit) | IsrIpuDoneWrapper |
| 0xb3800000 | **FDTA — face/feature detector** | FdtaFileToDram, LoadFeaturesTable, FdGo, Wait |
| 0xb1001000 | **LCD controller** | LcdControllerOn, IsrDisplayEof, ResetOtg |
| 0xb1003000 | **OSD / face-window overlay** | IsrFdWind, IsrOsd, IsrOsdShow, InitVOPU2OSD1 |
| 0xb2000000 / b2001000 / b2002000 / b2003000 | **VOPU / OSD / DIFS** (display output, color LUT, composite) | InitVOPU1OSD2, DifsInit, IsrImageComposite, IsrWriteColorLut |
| 0xb4000000 | **CVE** (composite video encoder) | CveSetBlackLevel/White/Burst/Blank |
| 0xb4001000 / b4002000 | **HDMI** | WriteInfoFrame(s), ConfigureHDMIPacket, IsrDisplayEof |
| 0xb0110000 / b0120000 | **Scaler / mix path** | FnScaleDone, IMixPathSetActionMask, Go |
| 0xb8003000 | **CBC / LAD / JPEG timing** | CbcConfigWriteStatus, CbcMarkEndOfTask, JpegTimeCalculations, LADSetTimestampFrmt |
| 0xbc15f000 | **JPEG VLM tables** | LoadVlmTables, JpegTimeCalculations |
| 0xba400000 / ba800000 / ba801000 / ba802000 | **Sensor interface / SDI statistics / BLC** | SensorSetData, StatisticsSendDummy, Sdi_HCEAPI_UpdateVideoBLC, CaptureDphcCreate |
| 0xb60b6000 | **ARC co-processor (COP)** | ExecuteCommandOnCop, DirectAffineGenerateRotation, OMR_F_PD_* |
| 0xb0040000 / b0400000 | **Audio clock / codec** | AudioLinearClockEnable, AudioSelectGpioFunc |
| 0xb0802000 | **SD host + lens motor** | _fx_sd_driver_ex, MotorGo |
| 0xb0088000 | **FCU (flash control) clock** | FcuConfigSetClockPhase |
| 0xb7040000 | **video decompress/splitter (DirectMovie HW)** | CreateVideoDecompressorRetrieveFilter |
| 0xbffff000 | **system control** | LinuxStartKernel, LinuxLoadRamDisk |
(77 MMIO pages total; full list is derivable from functions.json.)

## 6. Software layering (how the app is organized)
- **Os/** — platform services on ThreadX: Display, Sensor, Fs (FileX), Gdi, Audio,
  Statistics/IpsDriver (3A stats), Path/Isp2 (imaging pipeline), Cbc/Lad, Inu
  (sensor wrapper), Dcf (file naming), Effect/Pip (picture-in-picture/effects).
- **Main/Hce/** — the camera engine ("Hce"): `user/3a` (AF/AE/AWB), `user/sequence`
  (stl_* still-capture state machine), `user/app/ffc` (face find), `user/app/pcc`
  (pet/scene cognition), `user/storage` (sto_*), AfOpen.c.
- **Zcam/** — the command/server layer: Zcapture, Zmovie, Servers, Commands/App*
  (the UI-facing command handlers), Algorithms/Awb.
- **DirectMovie/** — a DirectShow-style filter-graph for video record/playback
  (Filters/Transform, Source, Renderer; Engine/Pin/Filter; Graphs/Recorder).
- **Riff/** — RIFF/AVI container muxing.

## 7. Using this map for a feature question
Example — "how does face detection work?":
1. HW block = FDTA @0xb3800000 (this doc §5).
2. `grep -i 'fd\|face\|ffc' analysis/symbols.json` → FdGo, FdtaFileToDram,
   LoadFeaturesTable, IsrFdWind, FFC_Facefind, FFC_Main.
3. `python3 tools/disz.py FdGo` (and FFC_Facefind, IsrFdWind) to read the flow:
   features table → DRAM → FdGo kicks the detector → done-IRQ → results → OSD
   face window. Written up in subsystems/facedetect.md.

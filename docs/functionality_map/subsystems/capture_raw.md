# Subsystem: Still Capture Pipeline + RAW + Exif/MakerNote

**One-line:** A shutter press runs the **STL** (Still) capture state machine: the
sensor reads a full-res Bayer frame into DRAM, the IPU converts Bayer→YUV and applies
lens-distortion/HDR/date-stamp, a JPEG is encoded, and the result is written as a DCF
file (DSC_xxxx.JPG) carrying Exif + a Nikon **MakerNote**. A **raw Bayer buffer**
exists in the pipeline and can already be serialized to a file (today behind a debug
path), and dedicated RAW-MakerNote buffers exist — the two hooks a RAW feature needs.

Grounded in: symbols.json/functions.json; disasm of fSTL_Lib_SaveRawForDebug
@0x84721b58 and HceCreateMakerNote @0x84b34e00. Source tree: `Main/Hce/user/sequence`
(stl_*), `Zcam/Zcapture`, `Zcam/Servers/Still`, `Os/Dcf`.

## Capture sequence (STL / SEQ)
- Request path: UI/shutter → `fSEQ_Rcv*` release/capture requests → the STL sequence
  (`fSTL_*`). `HceCaptureDramManipulation`/`...Ex` (0x842b5d7c) manage the captured
  frame in DRAM; `fSTL_CB_HceViewYUVManipulation`, `fSTL_CB_HceEnableRgb2YuvPassEx`
  drive the YUV passes; `fSTL_Cw_SetScreennailParam` builds the embedded thumbnail.
- Post-capture image processing (`Os/Path`, IPU — see imaging_ipu.md):
  `StillCaptureImageProcessCreateImageProcessing`/`CreatePath`,
  `StillCaptureLDCPass` (lens-distortion correction), `StillCaptureGetHdrFilter`
  (HDR), `StillCaptureSetImageSize`, date stamp `StillCaptureDrawDateStamp`/
  `StillCaptureStampDate*`.

## RAW path (Bayer)
- The sensor delivers raw Bayer into a buffer: `HceGetRawBuffer` (0x842bc180),
  `SensorQueueSetRawBuffer` (0x843665ec), `gsRawBuffer`, sized by
  `fSTL_Api_GetRawLineSize` (0x847212ac) / `fSTL_Lib_GetRawBufferSize` (0x84726820);
  freed by `StillPreviewFreeRawBuffers`.
- **Latent raw-to-file writer:** `fSTL_Lib_SaveRawForDebug` (0x84721b58) and
  `..._Snapshot` (0x84721db8). Disasm shows it: timestamps a filename, gets the raw
  line size, `DirectFsFileOpen`s a file (`Os/Fs`), and writes the raw buffer lines.
- **RAW-MakerNote buffers already allocated:** `ulAppRawMakerNoteSize` /
  `pbyAppRawMakerNoteBuff` (0x841e3af4/af8) exist alongside the normal MakerNote
  buffers — evidence the design anticipated a RAW output carrying its own MakerNote.
- **→ Feature hook (RAW capture):** route the existing raw Bayer buffer to a proper
  container (.NRW/DNG) during normal still capture instead of only the debug path,
  attach the RAW MakerNote, and register a new DCF extension. The buffers, line-size
  API, file I/O and MakerNote writer all already exist.

## Exif / MakerNote / file output
- `HceCreateMakerNote` (0x84b34e00) = timing-mark → `fSTL_CB_HceCreateMakerNote`
  (0x8472dec0, builds the Nikon MakerNote TIFF IFD: lens/exposure/AF/face/scene tags)
  → `fSTO_HceCreateMakerNote` (0x84b513b0, writes it). Read-back: `HceParseMakerNote`
  (0x84b34e94). Version/quality: `ucSTO_MAKERNOTEVERSION`, `pstSTO_QUALITY_MAKERNOTE`.
- TIFF IFD insertion into the JPEG/Exif: `ApsSetTiffMakerNoteIfdInfomation`
  (0x8452df10), `AppSetTiffMakerNoteIfdInfomation`, `AppTiffReplaceMakerNote`,
  `gbIsMakerNoteOutOfCurrentIfd`.
- JPEG encode: `CreateMjpegEncoderFilter`, `StillGetMjpegEncodeFlags`,
  `g_bSTL_EnableWaitJpegEncode`; HW JPEG/CBC at MMIO 0xb8003000 / VLM tables 0xbc15f000.
- DCF file naming/creation: `DcfMakePath` (0x84460b90, builds DCIM/xxxNIKON/DSC_xxxx),
  `DirectFsFileOpen` (0x8448cd08), `ApsDcfMakeWindow`.

## Key functions (quick index)
| Addr | Name | Role |
|---|---|---|
| 0x842b5d7c | HceCaptureDramManipulation | manage captured frame in DRAM |
| 0x8450c8e0 | StillCaptureImageProcessCreateImageProcessing | build capture image-process path |
| 0x8450d260 | StillCaptureLDCPass | lens-distortion correction |
| 0x842bc180 | HceGetRawBuffer | obtain raw Bayer buffer |
| 0x847212ac | fSTL_Api_GetRawLineSize | raw line size |
| 0x84721b58 | fSTL_Lib_SaveRawForDebug | write raw Bayer to file (latent RAW) |
| 0x84b34e00 | HceCreateMakerNote | build+write Nikon MakerNote |
| 0x84b34e94 | HceParseMakerNote | parse MakerNote |
| 0x8452df10 | ApsSetTiffMakerNoteIfdInfomation | insert MakerNote IFD into Exif |
| 0x84460b90 | DcfMakePath | DCF filename |

## Dig deeper
`python3 tools/disz.py fSTL_Lib_SaveRawForDebug` / `fSTL_CB_HceCreateMakerNote` /
`StillCaptureImageProcessCreatePath`. Grep symbols.json for `STL_`/`Raw`/`MakerNote`/
`Dcf`. HW: JPEG/CBC 0xb8003000, IPU 0xb6000000 (see imaging_ipu.md).

## User RAW (NRW) path — present but hidden (2026-11-28)
Setting 0xc32 (image quality): 1 Fine, 2 Normal, 5 RAW+Fine, 6 RAW+Normal, 7 RAW.
UI: Fn popup page 0x0f `FN_IMAGE_COMPRESSRATIO_RAW` exists but fTHR_FUNCMENU_GetFirstPageID
(0x84fdaf74) only ever returns page 0x10 (no-RAW). Capture: fSTL_StartStill ->
fSTL_Lib_IsRecordTypeRaw (0xc32 in 5..7) -> fSTL_Cw_SetRecodeType -> I43_ConfigCapture(1,
0x200) (Zoran record type RAW; 0x201 = DNG, set by the debug monitor `set_dng`). DCF ext NRW.
Stage 3 (Fn popup page 0x0f) crashes: its icons pu11_02..04.zbm are not in RESOURCE_A.
Stage 3b puts RAW (NRW) + Fine on the shooting menu's Image quality list instead:
tools/build_raw_menu_patch.py (see NOTES.md, 'Stage 3 camera result').

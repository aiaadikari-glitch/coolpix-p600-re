# Subsystem: Face Detection (FDTA + FFC)

**One-line:** A dedicated hardware detector (FDTA) runs a trained cascade over the
live preview/captured YUV image; a ThreadX task "FFC" (Face Find Control) drives it,
collects results, derives smile/blink/red-eye attributes, feeds face info into Exif,
and the GDI/OSD layer draws the on-screen face boxes.

Grounded in: analysis/symbols.json, functions.json; disasm of FdGo @0x84406680 and
fFFC_main @0x8470bc70 (via `tools/disz.py`). Addresses are load addresses (0x84..).

## Hardware
- **FDTA detector block @ MMIO 0xb3800000.** Driver funcs: `FdtaCreate`/`FdtaCreateEx`
  (0x843f376c), `FdtaSetFrame` (sets the source image), `FdtaSetAttribute`,
  `LoadFeaturesTable` (0x84406370, loads the trained classifier into the engine),
  `FdtaFileToDram` (0x843edef8, stages a features file into DRAM), `FdaBegin`
  (0x84406630), `FdGo` (0x84406680, kicks a detection pass), `FdtaDestroyGo/Wait`.
- **Interrupts:** FdGo clears+unmasks ISR vectors **0xc7 and 0xc8** (`_tx_isr_clear`/
  `_tx_isr_unmask`) — the detector's done/line IRQs. The FDTA instance struct carries
  state at +0x84 (flags, bit7 tested), +0xd0 (state), +0xd8 (active ptr), +0x134.
- A software fallback exists: `FaceDetectionFwEmulation` (0x843f1ed8), used when the
  HW path is unavailable (hStillEmulationFdta, txEmulationFdtaEvents).

## Detector configuration (what kind of detector)
`PathFaceDetect*` setters configure a **boosted cascade (Viola-Jones family)**:
`PathFaceDetectSetTypingStages`, `...SetTypingClassifierEnable`, `...SetTypingAttributes`,
`...SetInitialParabolaLimit`, `...SetLowContrastThr`, `...SetStddevMode`,
`...SetPassedBlocksAttr`, `...EnableDownscaledImage`, `...SetFeaturesTable`,
`...SetMaxResultsNum`, `...SetReducedBatch`. Results retrieved via
`PathFaceDetectGetResultsNum/Size`. (Cascade inference is HW; these set stage count,
per-stage classifiers, contrast/stddev gating, and an image pyramid "downscaled image".)

## Software layers (top → bottom)
1. **FFC app task** (`Main/Hce/user/app/ffc`, section s2): `fFFC_main` (0x8470bc70)
   runs `fFFC_DataSet → fFFC_Init → fFFC_Manage`, then loops
   `fCOM_RcvMessage(queue 0xe) → fFFC_MessageProc`. Key workers: `fFFC_Manage`,
   `fFFC_RecThroughCapture` (live), `fFFC_StillImageFaceFind` (on a still),
   `fFFC_GetFaceInfo`/`fFFC_GetFaceFindData`, `fFFC_DrawNtf`/`fFFC_EndNtf`.
   State: `ucFFC_State`, `g_stFFC_Data`, `g_stFFC_FaceInfo`, `g_stFaceFindData`.
2. **Preview control** (`fPVW_*`): `fPVW_CtrlFaceFind`, `fPVW_Lib_StartFDTA`/`EndFDTA`,
   result callbacks `fPVW_Cb_FdtaResultCb`/`FdtaSingleFrameCb`/`FdtaAbortCb`,
   `fPVW_Lib_FDTA_DrawNtf`. These bridge the preview pipeline to the FDTA driver.
3. **Sequence** (`fSEQ_*`): `fSEQ_RcvFaceFindStartReq/EndReq/StartRes/EndRes`,
   state `g_stSEQ_COM_FaceFindInfo`. Orchestrates face-find within a shoot sequence.
4. **Still-preview server**: `StillPreviewFaceDetectionServerInit/Start/Stop/Release`,
   `StillPreviewGet/SetFdtaProfile`, queue `faceDetectionServerQueue`.
5. **APS wrapper**: `ApsFdtaCreate/SetFrame/SetAttribute/GetFDTAScaledSize` — the
   application-facing FDTA API used by capture/movie.
6. **Display (GDI/OSD)**: `GdiSetFdWindow`, `GdiEnableFdWindow(Ex)`, `GdiShowFdWindows(Ex)`,
   `GdiSetFdWindowColor/ClutEntry`; the OSD ISR `IsrFdWind` (MMIO 0xb1003000) renders
   the boxes each frame. `gsProcFdWindows` processes the window list.

## Runtime flow (live preview)
preview YUV frame ready → `fFFC_YUVtoFFCMessage` posts to FFC queue (0xe) →
`fFFC_MessageProc` → `fFFC_Manage`/`fFFC_RecThroughCapture` → `fPVW_Lib_StartFDTA`
sets the frame (`FdtaSetFrame`) and calls `FdGo` → HW runs the cascade → done-IRQ
(0xc7/0xc8) → `fPVW_Cb_FdtaResultCb` collects results into `sFdtaFaces`/`g_stFaceFindData`
→ `fFFC_GetFaceInfo` + attribute passes → `fPVW_Lib_FDTA_DrawNtf`/`GdiShowFdWindows`
draw boxes. On a still, `fFFC_StillImageFaceFind` runs the same over the full image and
`fFFC_GetFaceExifInfo` writes face data into Exif (`stFFC_FaceExifInfo`).

## Derived per-face attributes (sub-features)
- **Smile detection:** `fFFC_GetSmileReq` (0x8470b784), tables `uiFFC_SmlChgLoTbl`/
  `uiFFC_SmlChgHiTbl`, `fFFC_Api_IsSMLStartUp` (smart-portrait smile shutter).
- **Blink detection:** `fFFC_BlinkDetection`, `fFFC_BlinkDetect_Init/TimerCheck`,
  `fFFC_SetBlinkDetectExifInfo`, results `g_ucFFC_BlinkResult`/`g_ucFFC_BlinkFFResult`.
- **Face effects / red-eye:** `fFFC_CheckFaceEffect`/`fFFC_ExecuteFaceEffect`,
  `pfRedEyeStillFdtaFuncApi`, editor `EditImageStillFaceDetect`.
- **Pet/scene detection (PCC):** `g_stPCC_FDTA_Data` (`Main/Hce/user/app/pcc`,
  PCC_Petcognition.c) reuses FDTA for pet-face.
- **Movie face-tracking:** `StillMpeg4SetFdtaEnabled`, `DirectMovieApiRecorderSetFdta*`
  (FDTA smoothing for video), `IfFdtaSet*`.

## Key functions (quick index)
| Addr | Name | Role |
|---|---|---|
| 0x84406680 | FdGo | kick a detection pass (IRQ setup + FdaBegin + LoadFeaturesTable) |
| 0x84406630 | FdaBegin | arm the detector HW |
| 0x84406370 | LoadFeaturesTable | load trained cascade into engine |
| 0x843edef8 | FdtaFileToDram | stage features file to DRAM |
| 0x843f376c | FdtaCreateEx | create FDTA instance |
| 0x843f46ac | FdtaSetFrame | set source image |
| 0x8470bc70 | fFFC_main | FFC task loop (queue 0xe) |
| 0x8470b974 | fFFC_Manage | per-cycle face-find management |
| 0x8471b01c | fFFC_StillImageFaceFind | run detection on a captured still |
| 0x8470be48 | fFFC_GetFaceInfo | read back detected faces |
| 0x8470a778 | fFFC_GetFaceExifInfo | face data → Exif |
| 0x8484590c | GdiSetFdWindow | define an on-screen face box |
| 0x84845ba0 | GdiShowFdWindows | render face boxes |
| 0x842c8e04 | IsrFdWind | OSD face-window ISR (per frame) |

## Dig deeper
`python3 tools/disz.py <name>` for any function above (e.g. `FdaBegin`,
`fFFC_Manage`, `fPVW_Cb_FdtaResultCb`). Grep `analysis/symbols.json` for `Fdta`/`FFC`/
`FaceDetect` to enumerate everything. HW register detail: MMIO 0xb3800000 (detector),
0xb1003000 (OSD window), IRQ vectors 0xc7/0xc8.

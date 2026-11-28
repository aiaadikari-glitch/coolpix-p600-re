# Subsystem: 3A — Autofocus / Auto-Exposure / Auto-White-Balance

**One-line:** A hardware **statistics engine** computes per-window luma, contrast
(sharpness) and color metrics on every sensor frame; three control loops consume
them — **AF** (contrast hill-climb driving the lens motor), **AE** (APEX exposure
math driving shutter/gain/aperture), and **AWB** (color-gate matrices driving WB
gains). Source tree: `Main/Hce/user/3a`, `Os/Statistics/IpsDriver`,
`Os/Inu/SensorWrapper.cpp`, `Zcam/Algorithms/Awb`.

Grounded in: analysis/symbols.json + functions.json; disasm of fAFC_Init @0x84740e94,
StatisticsAfSetMode @0x843690e8, AeCalculateEv @0x84482634, fAFC_main @0x84741330.

## The statistics engine (the shared 3A data source)
Hardware: sensor-interface / SDI statistics block at **MMIO 0xba400000 / 0xba800000**
(see 01_architecture.md). API: `StatisticsOpen`/`StatisticsRelease`,
`StatisticsAfSetMode` (0x843690e8), `StatisticsAfSetThresholds`, `StatisticsUseAfs`,
`StatisticsGetWindowSize`, `StatisticsGetNextType`, `Sdi_HCEAPI_*`. Each frame the
engine fills AF/AE/AWB stat arrays (per-window) that the loops below read.
`StatisticsAfSetMode` logs via `ZlogTimingMarkF` and gates on a config bit — i.e.
the AF stats mode is runtime-configurable.

## Autofocus (contrast-detection)
Task + flow: `fAFC_main` (0x84741330) runs `fAFC_Init`→`fAFC_InitAllData`
(0x846f8cec), waits on messages (`fAFC_WaitingMessage`), pulls camera state
(`fAFC_GetCameraInfo_*`), then runs a ~21-state machine per shoot phase.
- **AF area setup:** `fAFC_AreaSet_SelectAreaType`/`SelectFilterType`/`SetStatistics`/
  `SetGeometry` with variants `_Manual`, `_Face` (uses FDTA faces — see
  facedetect.md), `_TM` (target/subject tracking), `_Label`. This chooses which
  statistics windows and sharpness filter feed the search.
- **Search:** contrast hill-climb — `fAFC_GetAFSearchResult` (0x84602e14),
  `fAFC_GetStableFocusPosition` (0x84602e08), `fAFC_Common_ConvertSVtoIndex`,
  ISO-dependent thresholds (`fAFC_Common_CalcISOth`). `StatisticsUseAfs` enables the
  AF-sharpness ("AFS") stat. The loop maximizes the sharpness metric vs lens position.
- **Lens drive:** `fPVW_CtrlFocusDrive` (0x8460e628), `fAFC_LM_RollShut` (lens mech),
  motor hardware `MotorGo` @ MMIO 0xb0802000; `MON_FocusDriveType`,
  `bMON_CheckFocusDriveTimeout`. Capture-time: `AfCaptureProcessFrame` (0x8447cd7c).
- **Config hooks (for "better AF"):** area/filter selection (`fAFC_AreaSet_*`),
  stat thresholds (`StatisticsAfSetThresholds`/`AfSetMode`), search result logic
  (`fAFC_GetAFSearchResult`), and the `fAFC_main` state machine.

## Auto-exposure (AE / metering)
- Metering math in APEX/EV fixed point: `AeCalculateEv` (0x84482634, 64-bit fixed
  shifts), `AeCalculateEvStep`, `AeCalculateLumaPercentThreshold` (luma histogram
  thresholding). Preview vs capture EV: `I43_SetPreviewExposure(Ex2)`,
  `I43_GetCaptureExposure`.
- Actuation: `SensorSetExposure` (0x84367a84, shutter+gain to sensor),
  `SensorWriteExposureBuffer`, `SdiPreExposureProc`/`Wait`,
  `HceSensorNotifyExposureFrameStart`; aperture via `fMON_ApertureCalcDrivePulse`
  (0x841fb200, stepper pulses to the iris). Over/under indication:
  `DisplayEnableOverUnderExposureIndication`.

## Auto white balance (AWB)
- Per-frame processing: `AwbOpenProcessFrame` (0x842b83a0), `Awb1OpenProcessFrame`;
  reads color statistics and level gates `Sdi_HCEAPI_UpdateAWB1LevelGate`,
  `stSdiAWB1statStill`/`Video`. Raw pixels for WB: `HceGetRawBuffer`,
  `SensorQueueSetRawBuffer`.
- Calibration data (in the Hce section, fw3): CDSC matrices/tables
  `T_sAWB_CDSC_110_STATICS_MATRIX`, `T_sAWB_CDSC_120_ZOOM_MATRIX`,
  `T_sAWB_CDSC_180_F_HOSEI`, `T_usAWB_CDSC_040_STATICS_LEVEL_GATE`, etc. — these are
  the tuned color-temperature decision surfaces; output is per-channel WB gains.
- `Zcam/Algorithms/Awb` holds the higher-level estimator.

## Key functions (quick index)
| Addr | Name | Role |
|---|---|---|
| 0x84741330 | fAFC_main | AF control task + state machine |
| 0x846f8cec | fAFC_InitAllData | AF init |
| 0x84602b40 | fAFC_AreaSet_SetGeometry | choose AF windows (Manual/Face/TM/Label) |
| 0x84602e14 | fAFC_GetAFSearchResult | contrast-search result (peak) |
| 0x8460e628 | fPVW_CtrlFocusDrive | drive lens to position |
| 0x843690e8 | StatisticsAfSetMode | configure AF statistics |
| 0x84482634 | AeCalculateEv | exposure value (APEX) math |
| 0x84367a84 | SensorSetExposure | apply shutter/gain |
| 0x841fb200 | fMON_ApertureCalcDrivePulse | iris stepper drive |
| 0x842b83a0 | AwbOpenProcessFrame | per-frame AWB |
| 0x84387418 | Sdi_HCEAPI_UpdateAWB1LevelGate | AWB color gates |

## Dig deeper
`python3 tools/disz.py fAFC_main` / `fAFC_GetAFSearchResult` / `AwbOpenProcessFrame`.
Grep symbols.json for `AFC`/`Ae`/`Awb`/`Statistics`. HW: stats 0xba400000/0xba800000,
lens motor 0xb0802000.

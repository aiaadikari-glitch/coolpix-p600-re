# Subsystem: Display (VOPU / OSD / LCD panels / HDMI / GDI)

**One-line:** A display server composites the live view, OSD overlays and GDI 2D
graphics through the VOPU video-output unit and routes them to the on-board LCD/EVF
panel or HDMI, with per-panel-vendor LCD drivers and a "slot-machine" routing config.

Grounded in: symbols.json/functions.json; HW map (LCD 0xb1001000, OSD 0xb1003000,
VOPU/OSD/DIFS 0xb2000000-b2003000, CVE 0xb4000000, HDMI 0xb4001000). Source:
`Os/Display` (Driver/Layer/Display.c), `Os/Gdi`, `Os/Gsiu`.

## Server & composition
`DisplayServerThread` (0x84188b6c) owns the display. Content is organized into
**layers** (`Os/Display/Layer`): live image layer, OSD layer, PiP/effect layer —
composited by the VOPU (`InitVOPU1OSD2`/`InitVOPU2OSD1`, `IsrImageComposite`,
`IsrWriteColorLut`, HW 0xb2000000). DIFS (`DifsInit`/`DifsCgcStart`) handles the
image-feed scaling to the panel. Frame-end IRQ `IsrDisplayEof` (HW 0xb1001000/b4001000).

## OSD (overlays)
`Osd*` + `IsrOsd`/`IsrOsdShow`/`IsrFdWind` (face boxes, HW 0xb1003000); GDI draws into
OSD buffers (`GdiSetFdWindow`, `GdiShowFdWindows`, see facedetect.md). Over/under
exposure zebra: `DisplayEnableOverUnderExposureIndication` (see 3a_autofocus.md).

## LCD / EVF panel drivers (multi-vendor)
`HceGetLcdType`/`HceSetLcdType` select the fitted panel at boot; per-vendor serial
drivers: `TopplyDlcdInit`, `AuoDlcdInit/SendData`, `CasioDlcdSendData`,
`CitizenDlcdSendData`, `TD015DlcdSendData`, `ILIDlcdSend9Bits`, pins via
`HceDlcdSetPins`/`ResetPins`, `sLCDSerialPin`. `LcdControllerOn` brings up the
controller (HW 0xb1001000).

## HDMI / composite TV out
HDMI: `WriteInfoFrame(s)`, `ConfigureHDMIPacket`, variant `s_cguHdmiVariant`,
`fHce_1st_BootHdmiMode` (HW 0xb4001000). Composite encoder (CVE):
`CveSetBlackLevel`/`WhiteLevel`/`BurstLevel` (HW 0xb4000000). Output routing uses
"slot-machine" topology defs `sSlotMacDef_*` (e.g. STILL_PLAY/HDMI/MAIN/EXTERNAL).

## Key functions
| Addr | Name | Role |
|---|---|---|
| 0x84188b6c | DisplayServerThread | display compositor/server task |
| 0x8410dedc | HceGetLcdType | detect fitted LCD panel |
| 0x842b9aec | TopplyDlcdInit | example panel init (one of several vendors) |

Dig deeper: `tools/disz.py DisplayServerThread`/`HceGetLcdType`. Grep `Display`/`Osd`/
`Vopu`/`Dlcd`/`Hdmi`/`Cve`. HW: 0xb1001000/0xb1003000/0xb2000000/0xb4000000/0xb4001000.

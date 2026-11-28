# Subsystem: Imaging Pipeline (IPU / Path framework)

**One-line:** Raw Bayer is turned into a finished YUV/RGB image by a graph of
hardware-accelerated passes managed by the **Path** framework and executed on the
**IPU** (Image Processing Unit): black-level → demosaic/RGB → RGB-to-YUV → noise
reduction & sharpening (Imc tables) → dynamic-range compression (IDRC) → scale →
rotate → (JPEG encode or display).

Grounded in: symbols.json/functions.json; HW map (IPU 0xb6000000, scaler 0xb0110000,
CBC/LAD 0xb8003000). Source: `Os/Path`, `Os/Path/Isp2`, `Os/Cbc`, `Os/Lad`, `Imc*`.

## Path framework (the pass graph)
`PathInit` (0x84409658), `PathCreate`/`PathCreateInPlace` (0x84409b08), `PathGetSize`,
`PathGetEventGroup`, `PathDestroy(InPlace)`, `PathSetCreationPoolSize`. A "path" is a
chain of image-processing passes built per use (still vs preview vs movie);
`StillCaptureImageProcessCreatePath` (see capture_raw.md) builds the capture path.

## The passes
- **RGB→YUV:** `HceEnableRgb2YuvPass`/`...Ex` (0x842b5ec8).
- **Imc correction tables** (per-mode image-correction filter coefficients):
  `ImcTable_IpFltFc*`, `ImcTable_IpFltFcSelDnum`, `ImcTable_IpComSvArea*` — these
  configure the noise-reduction / false-color / sharpening filters.
- **IDRC** (Intelligent Dynamic Range Compression / tone): `IdrcInit` (0x842e95c4),
  `IdrcSetImage` (0x842e9744), `IdrcStop`, state `eIdrcState` (HW page 0xb2002000).
- **Rotation/affine:** `IpuIcaDegreeToRotationAngle` (0x842c1b20); heavier affine on
  the ARC co-processor (`DirectAffineGenerateRotation`, HW 0xb60b6000).
- **CBC / LAD:** `Os/Cbc`, `Os/Lad` program the JPEG/codec block and timestamping
  (HW 0xb8003000); VLM tables at 0xbc15f000 (see capture_raw.md JPEG).
- **Scaler:** HW 0xb0110000 (`FnScaleDone`, `IMixPathSetActionMask`).

## IPU execution / completion
The IPU runs a programmed pass and raises a done-IRQ handled by `IsrIpuDoneWrapper`
(HW 0xb6000000/b6001000); the Path event group wakes the waiting task.

## Key functions
| Addr | Name | Role |
|---|---|---|
| 0x84409b08 | PathCreateInPlace | build an image-process pass graph |
| 0x842b5ec8 | HceEnableRgb2YuvPass | enable RGB→YUV conversion pass |
| 0x842e9744 | IdrcSetImage | configure dynamic-range compression |
| 0x842c1b20 | IpuIcaDegreeToRotationAngle | rotation setup |

Dig deeper: `tools/disz.py PathCreate`/`IdrcSetImage`/`HceEnableRgb2YuvPassEx`.
Grep `Ipu`/`Path`/`Idrc`/`Imc`/`Cbc`. HW: IPU 0xb6000000, scaler 0xb0110000.

# P600 RAW: cleanest/sharpest capture, sub-base ISO, and the host converter

Research notes, 2026-11-28. Claims are tied to primary sources (specs, papers, vendor/tool docs,
source code); anything secondary is labelled. Camera facts used: 1/2.3" BSI CMOS, 4624x3472 12-bit
RGGB, ~1.34 µm pitch, black ~200, clip 4094, base ISO 100, f/3.3-6.5. *calc* marks my own arithmetic
from the cited formulas (λ = 0.55 µm).

---

## Bottom line for the P600

Ranked by what each actually buys:

1. **Stack frames at ISO 100.** This is the only real "ISO below 100". Averaging N frames divides
   temporal noise by √N: 4 frames gain 1 stop, 16 frames 2 stops, 64 frames 3 stops (*calc*). On a
   tripod, a plain mean of calibrated CFA frames is enough. Handheld, use an HDR+-style
   align-and-merge ([Hasinoff 2016][hdrp]), for example [Burst Photo][burst] (DNG in, RAW-DNG out).
2. **ETTR at ISO 100, judged on raw values.** Put the brightest highlight you care about just under
   4094. SNR depends on collected photons ([Martinec][mart]; [EMVA 1288][emva]).
3. **Shoot wide open and never stop down.** The Airy-disk diameter in pixels is about equal to the
   f-number. Diffraction contrast at Nyquist is 0.21 at f/3.3 and zero from about f/4.9 (*calc*), so
   the whole tele range (f/6.5-8.2, [Nikon manual][p600]) is diffraction-limited.
4. **Calibrate.** Stacking does not remove fixed-pattern nonuniformity ([EMVA §4][emva]). Make a
   master bias/dark, a hot-pixel map and per-zoom-step flats.
5. **Correct the lens with DNG opcodes, not by resampling the mosaic.**
   - Vignetting and colour shading go in a GainMap (OpcodeList2).
   - Distortion and lateral CA go in WarpRectilinear (OpcodeList3, applied after demosaic,
     [DNG ch. 7][dng]).
   - Adobe and darktable ≥4.4 apply both. RawTherapee applies only the GainMap. LibRaw, rawpy and
     dcraw apply neither.
6. **Denoise** with Adobe Denoise (Adobe lists Bayer mosaic and linear DNGs as supported) or
   darktable 5.6 neural raw denoise. **DxO PureRAW refuses DNGs from unlisted cameras**
   ([DxO][dxo]). The P600 never shipped raw, so it will never be listed.
7. **Capture hygiene.** On a tripod: VR off ([manual][p600]) and the 2 s self-timer. Handheld at the
   long end: VR on, short shutter, and bursts with sharpest-frame selection.

**Can ISO go below 100?** Almost certainly not usefully. The stock P600 has no "Lo" (ISO 100-1600,
3200/6400 in P/S/A/M, [manual][p600]). Elsewhere, "Lo/ISO 50" is base gain plus a digital pull, and
it costs dynamic range ([Sony][sony]). True sub-unity analog gain helps only if the full well
exceeds the charge at ADC clip, and a comparable Sony sensor (IMX477) stops at 1.0x ([IMX477][imx477h]). §1
gives a test. The raw equivalent of "Lo" is ISO 100 at +1 EV with `BaselineExposure` −1, which is
just ETTR.

---

## 1. Sub-base ISO: real gain or overexposure plus pull?

**What "Lo" is.** With the same analog gain, "ISO 50" records exactly the raw data that ISO 100
would at that exposure; only the rendering is pulled 1 EV. The benefit is the extra light it invites,
and the price is 1 EV less highlight headroom above mid-grey. Sony warns that the "range for
recordable subject brightness (dynamic range) may decrease" below ISO 100 ([Sony][sony]).

**When gain below unity really helps.** DNG's white point is the maximum useful value "limited by
either sensor saturation or analog to digital converter clipping" ([DNG ch. 5][dng]). EMVA notes that
saturation capacity is normally *below* full well because the top digital code is reached first
([EMVA §2.7][emva]).
- **ADC-limited at ISO 100:** lower gain recovers headroom, up to the full well.
- **Full-well-limited (plausible if base ISO was tuned for maximum DR; unverified for the P600):**
  lower gain buys nothing.
- **Either way:** noise from circuits after the gain stage is divided by the gain, so lower gain
  raises shadow noise ([Martinec][mart]).

**Test on the P600 (photon transfer, [EMVA §6.5-6.6][emva]).**
1. Point the camera at a uniform target (opal diffuser over the lens, or a defocused, evenly lit
   matte card). Use a tripod, M mode, ISO 100 and a fixed aperture.
2. Step the shutter in 1/3 EV from about 5 EV below clip to 1.5 EV past it, two frames per step.
3. For each CFA channel in a centre crop:
   - plot the black-subtracted mean against exposure time;
   - plot var(A−B)/2 against the mean. The slope is the gain K (DN/e⁻), and clip mean ÷ K is the
     saturation in electrons.
4. Read the signature:
   - **ADC clip:** linear up to a hard ceiling at the same code (4094) for every pixel and channel;
     the histogram becomes a spike and the variance collapses abruptly.
   - **Full-well clip:** a knee before the ceiling; saturated values spread below the top code (EMVA
     lists full-well variation as a spatial nonuniformity it does not yet cover); variance falls
     gradually; possible blooming.
5. Repeat at ISO 200 and 400. ADC-limited behaviour halves the saturation electrons per ISO doubling.
   If ISO 100 holds less than 2× the ISO 200 electrons, or shows a knee, the full well is the limit
   and sub-100 is pointless.

A gradient on a wall shows the whole curve in one frame. If a knee exists, record it with
`LinearResponseLimit` ([DNG][dng]).

**Register check.** Find the analog-gain code that the firmware writes at ISO 100. If it is the
register minimum, analog sub-100 is impossible.
- The IMX477 formula, for example, is gain = 1024/(1024−code): code 0 gives 1.0x, and digital gain
  also has a 1.0x floor ([libcamera][imx477h], [driver][imx477d]).
- The project's symbol dumps mention `Sony_IMX078CQK` and `IMX083`. Which sensor the P600 actually
  uses is unverified.

---

## 2. Multi-frame methods without sensor shift

| Method | Tripod | Handheld | Tools (raw/DNG in) |
|---|---|---|---|
| Mean or sigma-clipped average | **best**; no alignment | needs alignment | [Siril][sircal] (LibRaw input), [Burst Photo][burst] "simple temporal averaging" |
| HDR+ align and merge | works | **designed for it** | [Burst Photo][burst] (macOS, Bayer, robust merge, hot-pixel suppression, bundles the DNG SDK) |
| Handheld super-resolution | no motion, so no SR | works, but little gain here | [Jamy-L code][hhsr] for [Wronski 2019][wron] ([IPOL][ipol]); needs DNG bursts and a per-camera noise LUT |
| Sensor pixel shift | not available (lens-shift VR only, [manual][p600]) | n/a | none |
| Adobe Super Resolution | single-frame learned 2× upscale, not measured detail | same | ACR/LR, mosaic files only ([Adobe][adenh]) |

- **Noise.** Shot and read noise are temporal and average as 1/√N. DSNU and PRNU are "not noise
  that makes the signal vary in time" ([EMVA §4][emva]). They become the floor of a tripod stack
  unless you calibrate (§3) or dither.
- **HDR+ ([Hasinoff 2016][hdrp])** merges a constant-exposure, underexposed raw burst. It aligns
  tiles (shifts up to 169 px) on 2×2-averaged grayscale, in 2-px multiples so "displaced Bayer
  samples have coincident colors". It merges 16×16 tiles with a robust frequency-domain filter, and
  takes the sharpest early frame as reference ("lucky imaging"), which helps against heat shimmer at
  1440 mm.
- **Super-resolution ([Wronski 2019][wron]):**
  - Uses 8-12 Hz hand tremor and replaces demosaicing. On a tripod the authors move the OIS or
    sensor deliberately (§7.3).
  - The gain depends on the "sampling ratio" (diffraction spot ÷ pixel); a ratio of 2 or more means
    no aliasing. Phones sit at 1.5-1.8 and gain little past 2× (§7.1).
  - The P600's luminance ratio is 3.3 at f/3.3 to 6.5 at f/6.5 (*calc*), so there is essentially
    nothing to super-resolve.
  - At 1× it can still reduce R/B aliasing at the wide end (R/B pitch 2.68 µm, ratio about 1.65) and
    it denoises.
- **Keep merged output as a mosaic DNG.** Adobe Raw Details and Super Resolution exclude linear
  DNGs; Denoise accepts them ([Adobe][adenh]).

---

## 3. Calibration frames for raw stills

Calibrate in the CFA domain before demosaicing, as [Siril][sircal] does:
L_c = (L − D) / (F − O), with D the master dark, F the master flat and O the offset.

- **Bias/black.**
  - Take 32-64 capped frames per ISO at the fastest shutter (1/4000 s at f/7.6 wide,
    [manual][p600]).
  - Check the per-channel mean against 200 and look for row/column patterns. Siril also accepts a
    constant synthetic bias (`=200`).
  - The raw is 4624×3472 against 4608×3456 for the JPEG. If the extra 16 px are masked, declare them
    with `MaskedAreas` for per-frame black; otherwise crop them with `ActiveArea`/`DefaultCrop`
    ([DNG][dng]).
- **Darks.**
  - Match exposure time, ISO and temperature.
  - Below about 1/30 s a dark is roughly a bias (verify). At 1-15 s, darks matter for hot pixels and
    glow.
  - After subtracting, **add back a 200 DN pedestal** so negative noise is not clipped.
- **Flats.**
  - Use the same zoom, aperture and focus as the lights (vignetting depends on all three).
  - Expose at 30-60 % of clip and average 16 or more frames.
  - Normalise each CFA plane to 1 at the centre. This corrects vignetting, colour shading and PRNU.
    Encode as GainMaps (§5) or divide in the converter.
- **Hot and dead pixels.**
  - Flag hot pixels in a long master dark at more than k·σ from the median (Siril's cosmetic rule).
    Flag dead pixels from flats.
  - Patch from same-colour neighbours in the converter (most portable), or write `FixBadPixelsList`
    ([DNG opcode 5][dng]). rawspeed implements it for OpcodeList1 ([DngOpcodes.cpp][rsop]).
  - **Gotcha:** the spec's BayerPhase is wrong. The SDK uses 0=GRBG, **1=RGGB**, 2=BGGR, 3=GBRG,
    confirmed by Adobe to Android ([DngUtils.h][aosph]).

---

## 4. Raw-domain denoisers and DNG tags

| Tool | DNG from an unknown camera? | Notes |
|---|---|---|
| Adobe LR/ACR Denoise | **Yes.** Supported: Bayer/X-Trans mosaic, linear DNG, smart proxies ([Adobe][adenh]) | Raw Details/SR are mosaic-only, and Adobe excludes some DNG sources (e.g. "Google Pixel Raw"), so test yours |
| DxO PureRAW/PhotoLab | **No.** Only native DNGs from supported cameras, or uncompressed, uncorrected Adobe-converted DNGs of supported raws; linear DNGs rejected ([DxO][dxo]) | Not usable for the P600 |
| darktable | **Yes.** rawspeed: "DNG Images are assumed to be decodable" ([DngDecoder.cpp][rsdng]) | Profiled denoise keys a JSON file by maker+model and falls back to "generic poissonian" ([noiseprofiles.c][dtnp]). Build your own with `tools/noise/darktable-gen-noiseprofile` ([repo][dtnt]). 5.6 adds neural raw denoise (RawNIND, optional AI build) that writes a DNG ([notes][dt56]) |
| RawTherapee | Yes (dcraw-derived parser, [rtengine][rtdc]) | GainMap from metadata ([5.10][rt510]); Capture Sharpening deconvolves after demosaic ([5.8][rt58]) |
| LibRaw / rawpy / Siril | Yes, generic DNG | No opcodes (§5) |

**Tags** (definitions from the [DNG spec][dng]):
- **Needed:**
  - `DNGVersion`, `UniqueCameraModel`;
  - CFA photometric interpretation, `CFARepeatPatternDim` 2,2, `CFAPattern` 0,1,1,2;
  - `BlackLevelRepeatDim` 2,2 with four `BlackLevel` values, and `WhiteLevel` 4094;
  - `ColorMatrix1` ("required for all non-monochrome DNG files") with `CalibrationIlluminant1`;
  - `AsShotNeutral`, `ActiveArea`, and `DefaultCropOrigin`/`DefaultCropSize`.
- **Beneficial:**
  - `ColorMatrix2` with a second illuminant (the spec recommends Standard-A plus D65);
  - `ForwardMatrix1/2`, `BaselineExposure`, `LinearResponseLimit`, `MaskedAreas`;
  - EXIF ISO, exposure, f-number and focal length (darktable interpolates its profiles by ISO);
  - **`NoiseProfile`**: per plane, noise(x) = √(S·x + O) on 0-1 data. From the §1 photon-transfer
    data, with W = 4094 − 200, K in DN/e⁻ and read noise σ_r in DN: **S = K/W, O = σ_r²/W²**
    (*calc*, from the spec's model).
- Adobe does not document which tags Denoise reads.
- Validate with Adobe's `dng_validate` (DNG SDK), as the [SR code][hhsr] does.

---

## 5. Lens distortion and vignetting

**Stages** ([DNG ch. 7][dng]):
- **List1** applies to raw values as read.
- **List2** applies after linearisation, black subtraction and scaling to 0-1.
- **List3** applies after demosaic.
- Lists are always big-endian. Flag bit 0 means "optional"; Android sets it on everything it writes
  ([DngUtils.cpp][aospc]).

**Exact models:**
- **WarpRectilinear (ID 1).** N sets (1, or one per plane, which allows lateral CA) of kr0-kr3,
  kt0, kt1 and the normalised centre ĉx, ĉy. For each *output* pixel:
  - m = distance from the centre to the farthest corner;
  - Δx = (x−cx)/m, Δy = (y−cy)/m, r² = Δx² + Δy²;
  - f = kr0 + kr1·r² + kr2·r⁴ + kr3·r⁶;
  - x′ = cx + m·(f·Δx + kt0·2ΔxΔy + kt1·(r² + 2Δx²));
  - y′ = cy + m·(f·Δy + kt1·2ΔxΔy + kt0·(r² + 2Δy²));
  - the output is resampled from source position (x′, y′).
  - kr0 = 1 with the other terms 0 is the identity. w(r) = kr0·r + kr1·r³ + kr2·r⁵ + kr3·r⁷ must
    increase. The spec recommends cubic-spline resampling.
- **WarpRectilinear2 (ID 14, DNG 1.6).** Adds kr0-kr14, an optional reciprocal model and a valid
  radius range. Pair it, marked optional, with a fallback WarpRectilinear; the spec's skip rule
  prevents applying both.
- **FixVignetteRadial (ID 3).** I = g·I′ with g = 1 + k0·r² + k1·r⁴ + k2·r⁶ + k3·r⁸ + k4·r¹⁰ and the
  same normalisation. It is a single function for all planes, so it cannot fix colour shading.
- **GainMap (ID 9).**
  - Parameters: Top, Left, Bottom, Right, Plane, Planes, RowPitch, ColPitch, MapPointsV/H,
    MapSpacingV/H, MapOriginV/H (relative units), MapPlanes, float gains.
  - Bilinear inside the map, edge values replicated outside.
  - Android writes four maps (R, Gr, Gb, B) with pitch 2 and spacing 1/(points−1) in List2
    ([DngUtils.cpp][aospc], [DngCreator][aospd]). Copy that layout: readers are tested against it.

**Why not warp the Bayer mosaic.** Each CFA plane is undersampled (R/B at ¼ density, G at ½).
Warping the mosaic interpolates inside sparse planes, which is a crude demosaic before the real one:
two low-pass steps plus colour aliasing. HDR+ restricts raw shifts to 2-px multiples for this reason
([Hasinoff §4][hdrp]), and DNG warps after demosaic. Vignetting gain is pointwise and safe on the
mosaic.

**Reader support:**

| Reader | List1 | List2 GainMap | List3 WarpRectilinear | FixVignetteRadial |
|---|---|---|---|---|
| Adobe ACR/LR (DNG SDK reference; ships `dng_lens_correction.cpp`, `dng_gain_map.cpp`) | yes | yes | yes | yes |
| darktable ≥4.4 | rawspeed, when stage-1 opcodes are enabled ([src][rsop]) | yes, since 4.0, raw black/white point "flat field" ([manual][dtraw]) | yes, 1 or 3 planes ([4.4 notes][dt44], [dng_opcode.c][dtop]) | yes (List3) |
| RawTherapee ≥5.10 | not verified | yes, Flat-Field "From Metadata" ([notes][rt510]) | not found in rtengine | not found |
| LibRaw | only with the Adobe DNG SDK built in and `DNG_STAGE2/3` flags ([docs][libraw]) | same | same | same |
| rawpy (wheels have no DNG SDK, [README][rawpy]) / dcraw 9.28 (MapPolynomial only, [src][dcraw]) | no | no | no | no |

None of the non-Adobe readers checked handles WarpRectilinear2.

**Deriving coefficients.** All of these need a table indexed by zoom step (and focus, if it matters),
interpolated from the shot's focal length.
1. **Chart.**
   - Run OpenCV `calibrateCamera` per zoom step. Its model (k1-k3, p1, p2) maps ideal to distorted
     coordinates, the same direction as DNG ([OpenCV][ocv]).
   - Convert as Android does: kr0 = 1, kr1 = k1·(m/f)², kr2 = k2·(m/f)⁴, kr3 = k3·(m/f)⁶,
     kt0 = p1·m/f, kt1 = p2·m/f, with f and m in pixels. Then rescale so that all output samples land
     inside the source ([DngCreator][aospd]).
   - Fit R, G and B separately to get N = 3 sets for lateral CA.
2. **JPEG vs raw.** If the camera's JPEG is distortion-corrected, match features between the
   demosaiced raw and the JPEG. Least-squares fit x′ = c + m·f(r)·Δ from JPEG to raw coordinates
   (directly the DNG direction), leaving the centre, scale (kr0) and crop offset free (4608×3456
   against 4624×3472). Take vignetting from flats, not from the tone-mapped JPEG.
3. **Firmware tables.** The JPEG pipeline's per-zoom tables would give Nikon's exact correction.
   Symbols such as `IMX078_EE_LensDependantParams` hint they exist (unverified).
4. **[Lensfun][lf] models** (ptlens/poly3/poly5) use a different radius normalisation and need
   conversion.

---

## 6. Capture-side sharpness

| f-number (P600) | Airy Ø = 2.44·λ·N ([Edmund][eo]) | px | cutoff 1/(λN) | MTF at Nyquist (373 cy/mm) | MTF at Nyquist/2 |
|---|---|---|---|---|---|
| f/3.3 (wide, open) | 4.4 µm | 3.3 | 551 cy/mm | 0.21 | 0.58 |
| f/4 | 5.4 µm | 4.0 | 455 | 0.09 | 0.49 |
| f/6.5 (tele, open) | 8.7 µm | 6.5 | 280 | 0 | 0.22 |
| f/7.6 (wide, min) | 10.2 µm | 7.6 | 239 | 0 | 0.12 |
| f/8.2 (tele, min) | 11.0 µm | 8.2 | 222 | 0 | 0.07 |

MTF columns are *calc* for an ideal aperture; real lenses are worse.

- **Aperture.** Use the widest aperture everywhere (f/3.3-7.6 wide, f/6.5-8.2 tele, 6-blade iris,
  [manual][p600]). Diffraction starts to bite (Airy = 2 px) at f/2.0 (*calc*), so the P600 is past
  that at every setting. Only test f/4 against f/3.3 at the wide end, for corner aberrations. At the
  tele end the optics cut off below Nyquist: deconvolution ([RawTherapee 5.8][rt58]) and stacking
  help, super-resolution cannot.
- **Tripod and VR.** Set VR Off and use the 2 s or 10 s timer ([manual][p600]). The shutter is
  "mechanical and CMOS electronic" with no mirror, so the button press, wind and head flex at
  1440 mm equivalent dominate. Compare 2 s against 10 s timer shots of a distant edge at
  1/30-1/2 s.
- **Focus.** AF is contrast-detect. Refine in MF with the 2×/4× view and peaking ([manual][p600]).
  At long range, shoot a burst and keep or merge the sharpest frames ([HDR+][hdrp]).
- **ETTR.** The camera histogram is JPEG-based. Measure once how much raw headroom is left when the
  JPEG clips, then use exposure compensation (±2 EV).

---

## What firmware could add vs what belongs in the host converter

**Firmware** (needs sensor, timing or actuator access):
- **Locked-exposure raw bursts** (fixed shutter, gain, WB and focus), dumped per frame. Stock
  firmware already has about 7 fps continuous and a multi-frame "Noise reduction burst" in Landscape
  mode ([manual][p600]), so the capture path exists.
- **A raw histogram or zebra on code 4094.**
- **Dark and bias capture modes**, tagged as such.
- **Per-frame metadata:** analog/digital gain codes, exposure, aperture, zoom/focus step, VR state,
  and sensor temperature if available. NoiseProfile, the lens tables and dark matching need these.
- **Keep optical-black and margin pixels**, and confirm the dump comes before any ISP defect, shading
  or NR stage.
- **Experiments, only after the §1 test:** analog gain below the ISO-100 code; commanded sub-pixel
  lens-shift dither between frames (Wronski §7.3); exporting the camera's own lens tables.

**Host converter** (reproducible, reversible):
- **NRW→DNG with the §4 tags:** colour matrices from a ColorChecker or raw-vs-JPEG fits, a
  `NoiseProfile` from the photon-transfer curve, and `ActiveArea`/`DefaultCrop`.
- **Calibration:** bias/dark subtraction with the pedestal re-added, hot-pixel patching (BayerPhase 1
  for RGGB if you use the opcode), and flats.
- **Opcodes:** per-zoom GainMaps (four Bayer maps) in List2 and WarpRectilinear (N = 3) in List3.
  Do not stack FixVignetteRadial on top of a GainMap.
- **Merged output as a mosaic 16-bit DNG** with black and white scaled ×16 (3200/65504). That keeps
  the extra precision and Adobe Raw Details/SR eligibility.
- **Validation:** `dng_validate`, then test renders in Adobe, darktable and RawTherapee.

---

## Sources

1. Adobe, *DNG Specification* 1.7.1.0 ([PDF][dng]); text checked against the 1.6.0.0 edition (ch. 5,
   ch. 7, tag definitions).
2. Hasinoff et al., "Burst photography for high dynamic range and low-light imaging on mobile
   cameras", *ACM TOG* 35(6), 2016 ([PDF][hdrp]).
3. Wronski et al., "Handheld Multi-Frame Super-Resolution", *ACM TOG* 38(4), 2019 ([arXiv][wron]).
4. Lafenetre, Facciolo, Eboli, "Implementing Handheld Burst Super-Resolution", *IPOL* 13, 2023
   ([article][ipol]); code ([GitHub][hhsr]).
5. EMVA Standard 1288, Release 4.0 Linear, 2021 ([PDF][emva]).
6. E. Martinec, "Noise, dynamic range and bit depth in digital SLRs", 2008, p. 3 ([page][mart]).
7. Nikon, COOLPIX P600 User's Manual ([PDF][p600]).
8. Sony, α9 II Help Guide, "ISO" ([page][sony]).
9. Raspberry Pi `cam_helper_imx477.cpp` ([src][imx477h]) and `imx477.c` ([src][imx477d]).
10. AOSP `DngUtils.cpp`/`.h` ([cpp][aospc], [h][aosph]) and `DngCreator` JNI ([src][aospd]).
11. darktable `dng_opcode.c` ([src][dtop]), `noiseprofiles.c` ([src][dtnp]), `tools/noise`
    ([src][dtnt]), release notes ([4.4][dt44], [5.6][dt56]), manual ([page][dtraw]).
12. rawspeed `DngDecoder.cpp` ([src][rsdng]) and `DngOpcodes.cpp` ([src][rsop]).
13. RawTherapee 5.10 notes ([txt][rt510]), 5.8 release ([post][rt58]), `dcraw.cc` ([src][rtdc]).
14. LibRaw data-structure docs ([doc][libraw]), rawpy README ([doc][rawpy]), dcraw 9.28
    ([src][dcraw]).
15. Burst Photo / hdr-plus-swift README ([GitHub][burst]).
16. Siril calibration docs ([page][sircal]).
17. Adobe Help, "Improve image quality using Enhance" (updated May 2026) ([page][adenh]); DxO Help,
    PureRAW DNG input ([page][dxo]).
18. OpenCV calib3d ([doc][ocv]); Lensfun lens models ([doc][lf]); Edmund Optics Airy-disk
    application note (vendor) ([page][eo]).

[dng]: https://helpx.adobe.com/content/dam/help/en/photoshop/pdf/DNG_Spec_1_7_1_0.pdf
[hdrp]: http://static.googleusercontent.com/media/www.hdrplusdata.org/en//hdrplus.pdf
[wron]: https://arxiv.org/abs/1905.03277
[ipol]: https://www.ipol.im/pub/art/2023/460/
[hhsr]: https://github.com/Jamy-L/Handheld-Multi-Frame-Super-Resolution
[emva]: https://www.emva.org/wp-content/uploads/EMVA1288Linear_4.0Release.pdf
[mart]: https://homes.psd.uchicago.edu/~ejmartin/pix/20d/tests/noise/noise-p3.html
[p600]: https://download.nikonimglib.com/archive1/AyHsh00aOD3Q00AGh5O92Br4zU31/P600UMNIND_CH(En)03.pdf
[sony]: https://helpguide.sony.net/ilc/1960/v1/en/contents/TP0002782477.html
[imx477h]: https://github.com/raspberrypi/libcamera/blob/main/src/ipa/rpi/cam_helper/cam_helper_imx477.cpp
[imx477d]: https://github.com/raspberrypi/linux/blob/rpi-6.6.y/drivers/media/i2c/imx477.c
[aospc]: https://android.googlesource.com/platform/frameworks/av/+/refs/heads/main/media/img_utils/src/DngUtils.cpp
[aosph]: https://android.googlesource.com/platform/frameworks/av/+/refs/heads/main/media/img_utils/include/img_utils/DngUtils.h
[aospd]: https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/core/jni/android_hardware_camera2_DngCreator.cpp
[dtop]: https://github.com/darktable-org/darktable/blob/master/src/common/dng_opcode.c
[dtnp]: https://github.com/darktable-org/darktable/blob/master/src/common/noiseprofiles.c
[dtnt]: https://github.com/darktable-org/darktable/tree/master/tools/noise
[dt44]: https://github.com/darktable-org/darktable/blob/release-4.4.0/RELEASE_NOTES.md
[dt56]: https://github.com/darktable-org/darktable/blob/release-5.6.0/RELEASE_NOTES.md
[dtraw]: https://docs.darktable.org/usermanual/stable/en/module-reference/processing-modules/raw-black-white-point/
[rsdng]: https://github.com/darktable-org/rawspeed/blob/develop/src/librawspeed/decoders/DngDecoder.cpp
[rsop]: https://github.com/darktable-org/rawspeed/blob/develop/src/librawspeed/common/DngOpcodes.cpp
[rt510]: https://github.com/Beep6581/RawTherapee/blob/5.10/RELEASE_NOTES.txt
[rt58]: https://rawtherapee.com/2020/02/rawtherapee-5.8-released/
[rtdc]: https://github.com/Beep6581/RawTherapee/blob/dev/rtengine/dcraw.cc
[libraw]: https://github.com/LibRaw/LibRaw/blob/master/doc/API-datastruct.html
[rawpy]: https://github.com/letmaik/rawpy
[dcraw]: http://www.dechifro.org/dcraw/dcraw.c
[burst]: https://github.com/martin-marek/hdr-plus-swift
[sircal]: https://siril.readthedocs.io/en/stable/preprocessing/calibration.html
[adenh]: https://helpx.adobe.com/lightroom-classic/desktop/process-and-develop-photos/enhance-details.html
[dxo]: https://support.dxo.com/hc/en-us/articles/4433898493329-Which-DNG-files-are-supported-by-DxO-PureRAW-as-input
[ocv]: https://docs.opencv.org/4.x/d9/d0c/group__calib3d.html
[lf]: https://lensfun.github.io/manual/latest/group__Lens.html
[eo]: https://www.edmundoptics.com/knowledge-center/application-notes/imaging/limitations-on-resolution-and-contrast-the-airy-disk/

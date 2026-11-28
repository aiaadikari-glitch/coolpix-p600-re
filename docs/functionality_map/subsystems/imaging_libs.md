# Subsystem: Imaging & Media Libraries (fw5) + Inflate engine

**One-line:** Section fw5 (~12.5 MB, load 0x84c4e680) holds the supporting media and
graphics libraries the camera links against: a JPEG codec (jpegz), libpng, FreeType
(UI fonts), the Morpho image-stabilizer, plus the hardware-inflate driver used to
unpack the firmware's own sections at boot.

Grounded in: symbols.json/functions.json; HW map (inflate 0xb9800000, ARC COP
0xb60b6000). These are mostly standard third-party libraries; the camera-specific
glue is the interesting part.

## Inflate engine (how the firmware unpacks itself)
`CreateInflater`/`DestroyInflater`, `InflateElfStream`, `InflateProcessorCreate`/
`Destroy`, `gsInflateProcessor`, `sInflateCguUnits`. This drives the **hardware
inflate accelerator at MMIO 0xb9800000**: at boot the loader reads each section's
marker-ELF, feeds the DEFLATE-family chunks (custom table serialization) to the HW
unit, and writes the decompressed section to its load address. (This is the exact
format we decoded offline — see FIRMWARE_MAP §14/§19 and inflater/p600_inflate.py.)

## JPEG (jpegz)
`jpegz_decoder`/`jpegz_decode` dynamic module + the HW JPEG/CBC block (0xb8003000,
VLM tables 0xbc15f000). Used for thumbnail/playback decode and still encode
(see capture_raw.md, movie.md).

## libpng
`png_*` (e.g. `png_read_end`, `png_pass_start`) — PNG decode for UI assets/skins.

## FreeType (fonts)
`FT_*`/`ft_*` (e.g. `ft_stroker_*`, `_bdf_parse_*`, `ps_dimension_*`) — glyph
rasterization for menu/on-screen text rendered via GDI (see display.md).

## Morpho image stabilizer
`StabilizerContextCreate`/`Alloc`/`Free`, `StabilizerSetParams`, `StabilizerDefault`,
`StabilizerReducedDcWindow`/`GetActualDcWindow`, `StabilizerDrawBar`, plus the ARC
co-processor motion-estimation blobs (`_binary_arc*_code`, DvsMain_* — digital video
stabilization, HW 0xb60b6000). Provides electronic VR for stills/video.

Dig deeper: `tools/disz.py StabilizerContextCreate`/`InflateProcessorCreate`/`png_read_end`.
Grep `png_`/`jpegz`/`FT_`/`Stabilizer`/`Inflate`.

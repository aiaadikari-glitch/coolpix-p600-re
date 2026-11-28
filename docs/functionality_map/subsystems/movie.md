# Subsystem: Movie Record/Playback (DirectMovie filter graph)

**One-line:** Video is handled by a DirectShow-style **filter graph** ("DirectMovie"):
source (sensor/file) → transform (scale/rotate/FDTA-smooth) → codec (H.264 or MJPEG)
→ RIFF/AVI (or MOV) muxer → file; playback runs the graph in reverse. DMA moves data.

Grounded in: symbols.json/functions.json; HW map (video decompress 0xb7040000, JPEG
0xb8003000). Source: `DirectMovie/{Engine,Filters,Graphs}`, `Os/Riff`, `Zcam/Zmovie`.

## Graph engine
`DirectMovie/Engine`: `Pin`, `Filter`, `Graph` (connect pins, negotiate media types,
run/stop). Recorder graph: `DirectMovie/Graphs/Recorder.cpp`,
`DirectMovieApiRecorder*` (SetMjpegEncoderOutputFormat, SetFdtaHandle/SmoothRatio for
face-tracked video, DQT callback). Filters live in `DirectMovie/Filters/{Source,
Transform,Renderer}`; `CreateVideoFrameSplitterFilter`, `CreateVideoDecompressor
RetrieveFilter` (HW 0xb7040000), `CreateMjpegEncoderFilter`.

## Codecs
- **H.264** encode/decode as dynamic modules: `H264EncoderInit/EncodeFrame/EncoderEnd`,
  `H264DecoderInit/DecodeFrame/DecoderEnd` (hardware-assisted).
- **MJPEG**: `CreateMjpegEncoderFilter`, `IfSetMjpegEncoderOutputFormat`, DQT tables.
- Container: `Os/Riff/Chunk.c` (RIFF/AVI chunk muxing), `Zcam/Zmovie/*`.

## Data movement
The DMA engine shuttles frames: `DmaMemCopy(Ex)`, `DmaFastCopySequence(Ex)`,
`DmaAddTransaction`/`DmaExecutePendingTransactions`, `DmaBlockCopy*`.

## Key functions
| Addr | Name | Role |
|---|---|---|
| 0x848eace4 | DirectMovieApiRecorderSetFdtaHandle | face-tracked video |
| 0x84894dc4 | CreateMjpegEncoderFilter | MJPEG encode filter |
| — | H264EncodeFrame (dynamic module) | H.264 encode |

Dig deeper: grep `DirectMovie`/`H264`/`Riff`/`Mjpeg`; `tools/disz.py CreateMjpegEncoderFilter`.

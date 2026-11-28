# Subsystem: Storage & Filesystem (FileX + DirectFs IPC + DCF)

**One-line:** The SD/NAND media carries a FAT filesystem driven by **FileX**; the
camera app reaches it through a **DirectFs IPC API** (messages to the FS service),
and photos/movies are named/placed per the **DCF** standard (DCIM/xxxNIKON/DSC_xxxx).

Grounded in: symbols.json/functions.json; HW map (SD 0xb0802000, NAND/FCU 0xb0088000).
Source: `Os/Fs/Fx` (FileX), `Os/Fs/Media`, `Os/Dcf`, `DirectFs`.

## FileX (FAT)
Standard ThreadX FileX: `_fx_media_open`, `_fx_file_open/read/write/seek`,
`_fx_directory_*`, FAT12/16/exFAT support (`_fx_media_boot_info_*`). Media drivers:
`_fx_sd_driver(_ex)` (SD, HW 0xb0802000), `_fx_nand_driver`, `_fx_onenand_driver`,
`_fx_lbanand_driver` (internal flash via FCU).

## DirectFs IPC API (app ↔ FS)
The application CPU does not call FileX directly; it sends IPC messages handled by
`Ipc_On_Message_CoachApi_DirectFs_*`: `FileOpen/Close/Read/Write/Tell/Seek/RelSeek/
GetLine`, `DirectoryCreate/Change/EntryGet(Ex)`, `Delete`/`UnicodeDelete`, `Rename`,
`MediaMount`, `SetInterruptedBurst`. App-side entry: `DirectFsFileOpen` (0x8448cd08,
used by capture — see capture_raw.md).

## DCF naming / media
`DcfMakePath` (0x84460b90) builds DCIM/xxxNIKON/DSC_xxxx with correct numbering;
`Os/Dcf/Utils.c`. Card format/partition: `AppMediaSetPartitionSize`, media-format
helpers; the camera formats cards in-camera (FileX mkfs).

Dig deeper: grep `_fx_`/`DirectFs`/`Dcf`; `tools/disz.py DcfMakePath`/`DirectFsFileOpen`.

# Subsystem: App orchestration, UI/Commands, Boot & Update

**One-line:** The `App*` layer boots the camera (init sequence, ELF segment loading,
"slot-machine" mode/phase state machine), the `Zcam/Commands` layer services UI
commands, and the boot/update path reads the flash boot header, loads sections, can
start Linux, and performs firmware updates.

Grounded in: symbols.json/functions.json; FIRMWARE_MAP §18-19 (update/burn, verified
earlier). Source: `Zcam/Commands/App*`, `Os/Smdb`, `Os/Fcu`, `cam/Linux`.

## App boot & orchestration
`AppInitVersion/SysCheck/Debug/Smdb/Adc/Pin/SlotMachine/RegisterLcd` run the startup
sequence; `AppElfLoad`/`AppElfLoadFile`/`AppUnloadSegment` load code sections on
demand; `AppBootStartSectionProc`, `AppStartHcePreBootProc`, `AppPrintVersion`.
`AppFastBootWaitEventRequest` = fast-boot path.

## Slot machine (SMDB) — mode/phase state machine
The camera's top-level state is a "slot machine": `SmdbSwitchToMode`,
`SmdbSwitchToPhase(ByCbc)`, `SmdbSwitchToSlotMac`, `SmdbSwitchToModeAndPhase`,
`SmdbSwitchToBootSlotMac`. Mode definitions are the `sSlotMacDef_*` tables (e.g.
STILL_PLAY/HDMI/MAIN/EXTERNAL — see display.md). This routes which filters/paths/
display topology are active per camera mode (shoot/play/movie/HDMI/USB).

## UI / commands
`Zcam/Commands/App{General,Media,Display,ImageProcessing}.c` service UI-originated
commands; menu/browse layers (`Browse*`, `fUIFrame_*`), key input handlers.

## Boot & update (flash)
Boot header read: `FcuNandFindAndReadBootHeader` (0x8415df28),
`FcuNandReadRomBootHeader`, `FcuMmc4bitFindAndReadBootHeader` — locate and load the
section table from NAND/MMC. Firmware update over SD/USB: the mod00 path
`BurnMain`→`DownloadCard`/`DownloadUsb`→`Burn` with plain-MD5 integrity (fully
reversed in FIRMWARE_MAP §18-19); `BurnUfcMain`. Linux bring-up: `ApiLinuxStart`,
`LinuxLoadKernel` (0x8458b938), `LinuxLoadRamDisk`, `LinuxStartKernel` (see wifi.md).

Dig deeper: `tools/disz.py AppInitSlotMachine`/`SmdbSwitchToMode`/`FcuNandFindAndReadBootHeader`.
See FIRMWARE_MAP.md §18-19 for the update/flash internals.

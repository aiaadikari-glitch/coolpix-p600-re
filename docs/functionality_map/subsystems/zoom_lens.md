# Subsystem: Zoom / Focus / Aperture (lens mechanism)

**One-line:** Stepper motors driven via a `DirectMotor` API move the zoom barrel and
focus group, and a separate aperture (iris) controller steps the diaphragm; all are
pulse/step based with settle detection, ticked by a 1 ms timer.

Grounded in: symbols.json/functions.json; HW map (motor @0xb0802000). Source: `fMON_*`
(mechanism monitor), `DirectMotor*`.

## Motor driver
`DirectMotorConfig` (0x841e69cc), `DirectMotorSet`, `DirectMotorGo` (0x841e6a58),
`DirectMotorWait` → low-level `MotorGo`/`MotorGetStatus` (HW 0xb0802000). Zoom and
focus groups are driven as stepper axes (focus drive: `fPVW_CtrlFocusDrive`,
`MON_FocusDriveType`, see 3a_autofocus.md; zoom tracking tables
`fMON_ZoomSetTrakingTable_FocusDrive_Start` keep focus tracking across zoom).

## Aperture / iris
A dedicated controller: `fMON_ApertureCalcDrivePulse` (0x841fb200),
`fMON_ConvertAperturePulseToStep`, `fMON_ApertureSettleJudge`/`SettleDriveStart`/
`DriveEnd`, `fMON_UpdateApertureState`, `fMON_IsDrivableApertureCmd`,
`fMON_CtrlExciteAperture` (coil excitation), ticked by `fMON_int1ms_Aperture` (1 ms
ISR). Sleep handling: `fMON_PreSleepCupAperture`/`PostSleepCupAperture`.

Dig deeper: `tools/disz.py DirectMotorGo`/`fMON_ApertureCalcDrivePulse`. Grep `Motor`/
`fMON_Aperture`/`Zoom`. HW 0xb0802000.

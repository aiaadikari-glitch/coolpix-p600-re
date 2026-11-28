# Subsystem: Image Sensor + SDI (Sensor Data Interface)

**One-line:** The CMOS sensor is initialized and mode-switched by the Sensor driver;
each exposure it streams a Bayer frame through the SDI block into a queued DRAM
buffer, with optical-black (black-level) correction, and signals the app via events.

Grounded in: symbols.json/functions.json; HW map (sensor/SDI @0xba400000/0xba800000).
Source: `Os/Sensor/SensorDrivers`, `Os/Inu/SensorWrapper.cpp`, `Sdi_*`.

## Init & modes
`SensorPreInit` (0x84100f90) → `SensorInit` (0x84366994); clocking
`SensorSetCclkout(Ex)`. Operating modes: `SensorSetMode` (0x84366858),
`SensorSetCurrentSubMode` — select resolution/framerate/binning per shoot mode
(the mode tables come from the Camera-Parameters form in fw6, see 01_architecture.md).

## Frame queue model
Frames flow through a buffer queue: `SensorQueueSet`/`SensorQueueGet`/`...Get2`,
`SensorQueueSetStruct`, `SensorQueueSetMultisurface`, `SensorQueueSetRawBuffer`
(0x843665ec, hands the raw Bayer buffer — see capture_raw.md), `SensorQueueObsmGet`/
`SensorCountObsmBuffers` (OBSM = observation/stat buffers), `SensorQueueSendDummy`/
`SensorCleanQueues`.

## Black level / optical black
`SensorGetOpticalBlackLines` (0x84366498), `SensorUpdateOpticalBlack` (0x843664fc)
read the masked (optical-black) rows and feed black-level correction; video BLC is
pushed via `Sdi_HCEAPI_UpdateVideoBLC` (see HW 0xba800000).

## Events / timing
`SensorSetEvent`/`ClearEvent`/`WaitForEvent` synchronize the app to frame boundaries;
`HceSensorNotifyExposureFrameStart` (see 3a_autofocus.md) ties AE to frame start;
`SDI_API_ConvertTVvaluetoMicrosec` converts APEX shutter (Tv) to microseconds.

## Key functions
| Addr | Name | Role |
|---|---|---|
| 0x84366994 | SensorInit | bring up the sensor |
| 0x84366858 | SensorSetMode | resolution/framerate/binning mode |
| 0x8436667c | SensorQueueSet | enqueue a capture buffer |
| 0x843665ec | SensorQueueSetRawBuffer | provide raw Bayer buffer |
| 0x84366498 | SensorGetOpticalBlackLines | read OB rows (black level) |
| 0x841012b8 | SensorWaitForEvent | sync to sensor event |

Dig deeper: `tools/disz.py SensorInit`/`SensorSetMode`/`SensorQueueGet`. HW 0xba400000.

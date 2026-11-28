# Subsystem: Wi-Fi + Linux subsystem

**One-line:** Wi-Fi (and Eye-Fi SD cards) runs on the **second OS — Linux** — booted
on demand; the ThreadX camera side drives it through a `fDRV_WIFI_*` driver that
starts Linux, brings up an access point or client, and tunnels **PTP/IP** for
wireless image transfer.

Grounded in: symbols.json/functions.json; HW map (sysctrl 0xbffff000). Source:
`cam/Linux/LinuxEnv.c`, `Os/Linux/VideoForLinux`, `fDRV_WIFI_*`, `fDRV_EYE_FI_*`.

## Linux bring-up
`ApiLinuxStart` → `LinuxLoadKernel` (0x8458b938) + `LinuxLoadRamDisk` (gzip initramfs)
→ `LinuxStartKernel` (0x8458bbd0, HW 0xbffff000). Linux owns the Wi-Fi hardware and
the TCP/IP stack; the two OSes communicate via IPC/shared memory. (The kernel +
initramfs + ~85 ELF userspace binaries are carried in the image — see FIRMWARE_MAP
§17 for the Linux extraction inventory.)

## Wi-Fi driver (ThreadX side)
`fDRV_WIFI_Create`/`InitializeValue`, `fDRV_WIFI_StartLinux`/`StopLinux`,
`fDRV_WIFI_StartAP`/`StopAP`/`C_Association` (AP vs client), sockets
(`OpenSocket`/`SocketSend`/`ReceiveSocketThread`), `fDRV_WIFI_ExecuteDhcpServer`,
`fDRV_WIFI_NegotiationThread`, and **PTP/IP** `fDRV_WIFI_NotifyPtpIp` (wireless
tethered/transfer). Test hooks: `fDRV_WIFI_TestStartWiFi`/`TestSetSSID`/`TestSetIpAddr`.

## Eye-Fi (wireless SD cards)
`fDRV_EYE_FI_*` supports Eye-Fi cards: `IsEyeFiCard`, `GetStatus`/`GetToken`/`SetToken`,
`SetWiFiMode`, `ConnectingEyeFi`, driven as a storage+network hybrid.

Dig deeper: `tools/disz.py fDRV_WIFI_C_StartAP`/`LinuxStartKernel`. Grep `fDRV_WIFI`/
`fDRV_EYE_FI`/`Linux`. See FIRMWARE_MAP §16-17 for the dual-OS / Linux details.

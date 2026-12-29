# How the R30 protocol was worked out

The work ran from August to December 2026. At the start, the only way to use
the scanner on Linux was a Windows virtual machine with the scanner passed
through to it over USB. The goal was to drop the VM.

The write-up includes the dead ends. Most of the time went into them, and they
are what finally pointed to the answer.

## 1. Capture the USB traffic

Setup:

- Scanner attached to a VirtualBox Windows 11 VM, running Canon's
  CaptureOnTouch Lite.
- Linux host capturing the VM's USB traffic with `usbmon` and Wireshark.
- A udev rule giving the capture group access to `/dev/usbmon*`.

The traffic was plain **USB Mass Storage, Bulk-Only Transport**: SCSI
`READ(10)` and `WRITE(10)` to a handful of fixed block addresses, and no
scanner protocol in sight. The first big data bursts looked like image data
but were not. Pulling a ZIP header out of the stream and inflating it showed
that the "scan" was the launcher unpacking its own bundled application from
the scanner's built-in drive. A clean capture had to start only once the app
was fully loaded and idle.

## 2. Read Canon's software (static analysis)

The bundled application was carved out of the capture: 58 files, recovered by
finding ZIP local-file headers and raw-inflating each one. The interesting
files were:

- `TouchDR.exe`: the user interface
- `CsdDrvCtrl.dll`: scan sequencing
- `CsdCore.dll`: the device driver core
- `CeiFIO.dll`: low-level I/O

These were loaded into **Ghidra**, run headless from a script
(`tools/ghidra/R30Dump.java`) that decompiles every function and dumps every
RTTI vtable slot by slot. Useful footholds:

- **Exported functions keep their MSVC-mangled names and types.** For example,
  `CsdReadPageEx(tagCEIIMAGEINFO*, ...)` gave the image-info structure for
  free.
- **A debug BMP writer** behind a registry flag showed that the image buffer
  is plain uncompressed raster at 1, 8 or 24 bits per pixel.
- **The Windows API imports** were only `CreateFile`, `ReadFile`, `WriteFile`
  and `SetFilePointer`, with no `DeviceIoControl`. The app does ordinary file
  I/O, and Windows turns it into the SCSI block commands seen on the wire.

## 3. Watch it live (dynamic analysis)

The next step was **x64dbg** inside the VM, with logging breakpoints on
`kernelbase!ReadFile` and `WriteFile`. These used conditions such as
"size ≥ 4096" or "size == 512" and *Fast Resume*, so the app kept running at
full speed while every call was logged. Two refinements were needed:

- **Logging on the function's own `ret` instruction instead of its entry.**
  The buffer contents are only valid at the `ret`. Ctrl+F9 ("run to return")
  was unreliable in this heavily multithreaded app.
- **Logging `EAX` on return of the paper-check function** gave clean ground
  truth: 0 means paper present, 6 means no paper.

Several attempts to *replay* the captured command sequence from Linux reached
the same protocol states but never moved the paper. Comparing snapshots of the
response buffers produced one convincing false positive. A third and fourth
data point disproved it: a reused buffer still held stale bytes from an
earlier command. Lesson: two samples prove nothing in a protocol like this.

## 4. The reframe

Mapping the paper-check function through its vtables
(`CsdDriver::FeederLoaded`) showed that it sends **SCSI OBJECT POSITION**. On
"no paper" the scanner answers CHECK CONDITION, and the app sends REQUEST SENSE
and gets sense key 3 / ASC `0x3A` ("medium not present").

At that point the "command bytes" seen so far turned out to be **standard
SCSI-2 scanner CDBs, tunneled inside the 512-byte writes**. INQUIRY, SET
WINDOW, SCAN, READ(10) with data-type codes `0x80`, `0x84`, `0x8B` and so on.
That is exactly the command set of SANE's `canon_dr` backend, which already
supports the R30's sibling, the **R40**.

The earlier replays had failed because they never checked the inner SCSI
status or sense after each command. Every CHECK CONDITION was invisible.

## 5. The transport

`CeiFIO.dll`'s decompiled code showed the last piece. It doesn't use block
addresses at all: it finds the scanner's removable drive and opens two
**files**, `transfer.dat` and `INDATA.dat`, unbuffered and overlapped, always
at offset 0. The "magic" block addresses in the USB capture were simply where
those two files sit on the FAT volume. Overlapped I/O also explained why
logged buffers had looked one read stale.

On Linux the drive auto-mounts, so plain `open`, `pread` and `pwrite` with
`O_DIRECT` on the two files worked on the first try. `tools/r30.py` was the
prototype.

## 6. Patch SANE `canon_dr`

The rest of the work was in SANE:

- **Transport:** added a third connection type to `canon_dr` that sends
  commands through the file tunnel.
- **Model:** set the R30 up like the R40.
- **Status race:** the status must be polled. Python and `strace` had hidden
  this because they are slow enough that the firmware was always done before
  the read.
- **Duplex:** `duplex-offset 320` lines up the back side.
- **Mirroring:** the front side arrived mirrored left to right. A per-side
  mirror flag fixes it.
- **Blank backs:** skipping blank backs exposed a bug, and the blank-page test
  needed a better method (dark pixels per block, not average darkness).

First native scan: 3 December 2026. It has been in office use since then. Throughput is bound
by the scanner, not the driver: reads run at about 18 MB/s, and each command
takes about 66 ms inside the scanner.

## Tools used

- **Capture:** VirtualBox, Wireshark/usbmon, sg3-utils
- **Analysis:** Ghidra (headless, with a custom script), x64dbg
- **Prototyping:** Python
- **Driver:** C, inside SANE's autotools build

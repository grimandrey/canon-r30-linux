# Canon imageFORMULA R30 on Linux

A native Linux driver for the **Canon imageFORMULA R30** document scanner
(USB `1083:1686`), for which Canon ships only Windows and macOS software.

It is a patch to the existing SANE [`canon_dr`](https://gitlab.com/sane-project/backends)
backend. Everything that speaks to SANE works with it: `scanimage`,
Document Scanner (simple-scan), XSane, and so on. A small GTK window and a
scan-to-PDF script are included for everyday use.

## Why the R30 needs a patch

The R30 does not show up as a scanner on USB. It shows up as a small USB
drive labelled `ONTOUCHLITE`, which holds Canon's "CaptureOnTouch Lite"
app. The scanner itself is driven through **two files on that drive**:

| File | Write | Read |
|---|---|---|
| `transfer.dat` | command packet (a SCSI scanner command) | status of that command |
| `INDATA.dat` | — | data the command returned (image data, settings, sensors) |

Both files are always accessed at offset 0, unbuffered (`O_DIRECT`). Each
write to `transfer.dat` is taken by the scanner's firmware as a new command,
not stored as file data. The commands inside are the same SCSI-2 scanner
commands, with the same USB packet framing, that `canon_dr` already uses for
Canon's DR-series and the R40. So the patch adds a third way of connecting to
`canon_dr`, next to SCSI and USB. The rest of the backend, including scan
settings, calibration, duplex and image processing, is reused unchanged.

[docs/protocol.md](docs/protocol.md) describes the transport.
[docs/reverse-engineering.md](docs/reverse-engineering.md) describes how it was
worked out.

## What works

Tested on one R30 (firmware 1.01), in office use since December 2026:

- Feeding from the document tray, simplex and duplex
- Black & white, grayscale and color
- 300, 400 and 600 dpi. The scanner also offers 100, 150, 200 and 240 dpi; those are untested.
- US Letter pages
- Skipping blank backs (`option swskip`)
- Paper-present detection, and "no paper" reported as a normal SANE error

Known limits:

- **Linux only.** The transport uses `O_DIRECT` and needs the scanner's drive
  mounted. Desktops mount it automatically when the scanner is switched on.
- The drive's mount point is set in `canon_dr.conf`. The default is
  `/media/$USER/ONTOUCHLITE`.
- The hardware has no real black & white mode. It always sends gray, and
  `canon_dr` thresholds the image in software.
- Not tested: legal-size or longer pages, card scanning, and more than one R30
  attached at once.

## Build

There is no system install, and root isn't needed. The build goes into
`./install` in this folder.

1. Install the build tools (Debian/Ubuntu):

   ```bash
   sudo apt install build-essential pkg-config libusb-1.0-0-dev libjpeg-dev imagemagick poppler-utils
   ```

2. Download the **sane-backends 1.4.0** release tarball from
   <https://gitlab.com/sane-project/backends/-/releases>.

3. Build:

   ```bash
   ./build.sh ~/Downloads/sane-backends-1.4.0.tar.gz
   ```

Switch the scanner on, then check that it is found:

```bash
scripts/r30-scanimage -L
```

You should see `device 'canon_dr:/media/you/ONTOUCHLITE' is a CANON R30 scanner`.

## Use

**Scan to PDF:**

```bash
scripts/r30-scan-pdf                     # B&W, 400 dpi, both sides, blank backs skipped
scripts/r30-scan-pdf --gray --dpi 300 report.pdf
scripts/r30-scan-pdf --ocr               # searchable PDF (needs tesseract-ocr)
```

**Window:** `scripts/r30-scanner-gui.py` offers mode, quality, sides, folder,
file name and OCR. It needs `python3-gi` and GTK 3.

**Open the window when the scanner is switched on:** add
`scripts/r30-autoopen-watch` to your desktop's startup applications.

**Other SANE apps:** run them with this build's library and config, for example:

```bash
SANE_CONFIG_DIR=$PWD/install/etc/sane.d LD_LIBRARY_PATH=$PWD/install/lib simple-scan
```

## What the patch changes

The patch is `patches/sane-backends-1.4.0-canon_dr-r30.patch`, about 270 lines
in `canon_dr.c` and `canon_dr.h`.

- **New connection type `CONNECTION_R30FILE`:**
  - Config keyword: `r30file <mount point>`.
  - Command, status and data-in go through `transfer.dat` and `INDATA.dat`.
  - Status is polled until the firmware fills it in.
- **R30 model setup:** the R30 is handled like the R40. It has the same
  settings, plus `duplex-offset 320`.
- **Front-side mirror fix:** the R30 sends its front side mirrored left to
  right, so those lines are flipped per side. SANE master has since merged a
  similar fix for the R40, upstream merge request !924.
- **`option swskip <pct>` in `canon_dr.conf`:** sets a default for skipping
  blank pages.
- **Bug fix:** `--swskip` was ignored unless deskew, crop or despeckle was also
  on.
- **Blank-page test:** it now counts dark pixels per half-inch block. The old
  test averaged darkness, so show-through and tinted paper counted as content.

## Tools

- `tools/r30.py` sends one raw SCSI command through the file tunnel and shows
  the result, with no SANE needed:

  ```bash
  tools/r30.py identify            # reads vendor, model and firmware
  tools/r30.py cmd 00000000000000000000    # TEST UNIT READY
  tools/r30.py cmd 28008b00000000000100 1  # READ sensors: 01 = paper in the tray
  ```

- `tools/ghidra/R30Dump.java` is a Ghidra headless script that dumps
  decompiled C and RTTI vtables. It was used during reverse engineering.

## Legal

This driver was written for interoperability, from observed USB traffic and
the behaviour of Canon's own software. It contains no Canon code or binaries.
Canon and imageFORMULA are trademarks of Canon Inc. This project is not
affiliated with or endorsed by Canon.

License: GPL-2.0-or-later, the same as sane-backends (see `LICENSE`).

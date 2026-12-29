# R30 transport

The R30 has no conventional scanner USB interface. Instead, these steps work:

1. **Enumeration:** the kernel's `usb-storage` driver sees a mass-storage
   device with two LUNs. LUN 0 holds a small FAT file system labelled
   `ONTOUCHLITE`, which the desktop mounts.

2. **Identification:** read 512 bytes from `transfer.dat` at offset 0 without
   writing anything first. The result contains:

   | Offset | Content |
   |---|---|
   | `0x1C` | vendor `"CANON   "` |
   | `0x24` | model `"R30             "` |
   | `0x34` | firmware `"1.01"` |

   Canon's own I/O library checks exactly these bytes.

3. **Opening the files:** open both files `O_RDWR | O_DIRECT | O_SYNC`. Use
   page-aligned buffers and whole 512-byte sectors, and always read and write
   at offset 0.

## Command (write `transfer.dat`)

The command uses `canon_dr`'s USB framing, followed by a placeholder:

```
+0x00  00 00 00 14  00 01 90 00  00 00 00 00   command header (length 0x14, type 0x01 0x90)
+0x0C  CDB, zero-padded to 12 bytes
+0x18  FF FF FF FF                              status placeholder (the firmware overwrites it)
+0x1C  optional data-out packet:
       00 LL LL LL  00 02 B0 00  00 00 00 00    header, LL = payload length + 8
       payload
       ... zero padding to a multiple of 512
```

## Status (read `transfer.dat`)

The status read returns the command packet echoed back, with the 4-byte status
packet at `0x18`. The SCSI status is in byte `0x1B`:

- `0x00`: GOOD
- `0x02`: CHECK CONDITION. Send `REQUEST SENSE` (`03 00 00 00 0e 00`) to get the
  sense data.

The firmware fills in the status only when the command has finished, so
**poll**. Re-read until bytes `0x18`–`0x1B` are no longer `FF FF FF FF`.
Sleeping about 2 ms between reads works well. A single read straight after the
write often returns the placeholder.

## Data in (read `INDATA.dat`)

Read `INDATA.dat` from offset 0, rounded up to whole sectors. The file is
exactly 2 MiB, so a single read can't be larger than that. Set
`option buffer-size 2094592` in `canon_dr.conf` so that image reads fit.

## Commands

The CDBs are the standard SCSI-2 scanner commands that `canon_dr` already uses:

| Command | CDB start | Notes |
|---|---|---|
| TEST UNIT READY | `00` | |
| REQUEST SENSE | `03`, length 14 | |
| INQUIRY | `12` | standard and VPD |
| MODE SELECT | `15` | |
| SCAN | `1B` | |
| SET WINDOW | `24` | |
| READ(10) | `28` | byte 2 = data type (see below) |
| OBJECT POSITION | `31` | byte 1: 1 = feed a page, 0 = eject |
| GET / SET SCAN MODE | `D5` / `D6` | |
| CANCEL | `D8` | |
| coarse calibration | `E1` | |

READ(10) data types (byte 2):

| Code | Data | Length |
|---|---|---|
| `0x00` | image | |
| `0x80` | pixel size | 16 |
| `0x84` | panel and buttons | 8 |
| `0x8B` | sensors | 1 (bit 0 = paper in the tray) |
| `0x8C` | counters | 0x80 |

Some useful sense codes:

| Sense key | ASC/ASCQ | Meaning |
|---|---|---|
| 3 | `3A 00` | no paper |
| 3 | `80 00` / `80 02` | jam |
| 3 | `80 01` | cover open |
| 3 | `81 01` | double feed |
| 6 | `29 00` | power-on reset (first command after switching on) |

The end of a page arrives as a CHECK CONDITION with the EOM bit set and a
residual count, which `canon_dr` already handles.

## Model quirks (R30 vs R40)

- VPD reports 100/150/200/240/300/400/600 dpi, a maximum width of 8.64 in and
  a maximum length of 14.14 in.
- `duplex-offset 320` lines up the back side.
- The front side arrives mirrored left to right. The back side is correct.
- The imprinter probe returns CHECK CONDITION, which is harmless.

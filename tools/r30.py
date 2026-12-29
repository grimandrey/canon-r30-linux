#!/usr/bin/env python3
"""Minimal R30 transport (protocol probe, no SANE needed), mirroring Canon's CeiFIO.dll:
commands/status via transfer.dat, data-in via INDATA.dat, both unbuffered (O_DIRECT) at offset 0.
Usage: r30.py identify | r30.py cmd <CDB hex> [data-in length]   (R30_VOL = mount point)
Command framing is SANE canon_dr's USB framing (12-byte header + CDB padded to 12)."""
import mmap, os, sys

VOL = os.environ.get("R30_VOL", f"/media/{os.environ.get('USER', '')}/ONTOUCHLITE")
SECT = 512


def hexdump(b, n=None):
    b = bytes(b[:n] if n else b)
    out = []
    for i in range(0, len(b), 16):
        chunk = b[i:i + 16]
        hx = " ".join(f"{x:02x}" for x in chunk)
        asc = "".join(chr(x) if 32 <= x < 127 else "." for x in chunk)
        out.append(f"  {i:04x}: {hx:<47}  {asc}")
    return "\n".join(out)


class R30:
    def __init__(self, vol=VOL):
        flags = os.O_RDWR | os.O_DIRECT | os.O_SYNC
        self.tf = os.open(os.path.join(vol, "transfer.dat"), flags)
        self.df = os.open(os.path.join(vol, "INDATA.dat"), flags)

    def _read(self, fd, length=SECT):
        length = (length + SECT - 1) // SECT * SECT
        buf = mmap.mmap(-1, length)
        n = os.preadv(fd, [buf], 0)
        return bytes(buf[:n])

    def _write(self, fd, data):
        length = (len(data) + SECT - 1) // SECT * SECT
        buf = mmap.mmap(-1, length)
        buf[:len(data)] = data
        return os.pwritev(fd, [buf], 0)

    def read_status(self):
        return self._read(self.tf)

    def read_data(self, length=SECT):
        return self._read(self.df, length)

    @staticmethod
    def frame(cdb, data_out=b""):
        """canon_dr USB framing: cmd header (len=0x14, [5]=1, [6]=0x90) + CDB padded to 12,
        then (Canon tunnel) 0xFFFFFFFF, then optional data-out packet (len+8, [5]=2, [6]=0xB0)."""
        cmd = bytearray(24)
        cmd[1:4] = (20).to_bytes(3, "big")
        cmd[5], cmd[6] = 0x01, 0x90
        cmd[12:12 + len(cdb)] = cdb
        pkt = bytes(cmd) + b"\xff\xff\xff\xff"
        if data_out:
            hdr = bytearray(12)
            hdr[1:4] = (len(data_out) + 8).to_bytes(3, "big")
            hdr[5], hdr[6] = 0x02, 0xB0
            pkt += bytes(hdr) + bytes(data_out)
        return pkt

    def send(self, cdb, data_out=b""):
        return self._write(self.tf, self.frame(cdb, data_out))


if __name__ == "__main__":
    r = R30()
    step = sys.argv[1] if len(sys.argv) > 1 else "identify"
    if step == "identify":
        s = r.read_status()
        print("transfer.dat first 128 bytes (passive read, nothing sent):")
        print(hexdump(s, 128))
        print("vendor@0x1c:", s[0x1C:0x24], " model@0x24:", s[0x24:0x34])
    elif step == "cmd":
        # usage: cmd <cdb hex> [data_in_len]
        cdb = bytes.fromhex(sys.argv[2])
        din = int(sys.argv[3], 0) if len(sys.argv) > 3 else 0
        r.send(cdb)
        s = r.read_status()
        print(f"CDB {cdb.hex(' ')}\nstatus read (first 64):")
        print(hexdump(s, 64))
        if din:
            d = r.read_data(din)
            print(f"data-in (first {min(din, 64)}):")
            print(hexdump(d, min(din, 64)))

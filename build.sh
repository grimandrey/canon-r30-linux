#!/bin/bash
# Build SANE backends 1.4.0 with the Canon R30 patch into ./install (no root needed).
# Usage: ./build.sh /path/to/sane-backends-1.4.0.tar.gz
# Build deps (Debian/Ubuntu): build-essential libusb-1.0-0-dev libjpeg-dev pkg-config
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
tarball=${1:?"usage: $0 /path/to/sane-backends-1.4.0.tar.gz (release tarball from gitlab.com/sane-project/backends/-/releases)"}
expected=f99205c903dfe2fb8990f0c531232c9a00ec9c2c66ac7cb0ce50b4af9f407a72
actual=$(sha256sum "$tarball" | cut -d' ' -f1)
if [ "$actual" != "$expected" ]; then
  echo "warning: $tarball has sha256 $actual, the patch was made against $expected" >&2
fi

rm -rf "$here/build"; mkdir -p "$here/build"
tar xzf "$tarball" -C "$here/build"
cd "$here/build/sane-backends-1.4.0"
patch -p1 < "$here/patches/sane-backends-1.4.0-canon_dr-r30.patch"
./configure --prefix="$here/install" BACKENDS=canon_dr --disable-locking --disable-nls \
  --without-avahi --without-snmp --without-libcurl --without-poppler-glib
make -j"$(nproc)"
make install

# Only the R30 in this private SANE install. Options must come before the device line.
vol=${R30_VOL:-/media/$USER/ONTOUCHLITE}
cat > "$here/install/etc/sane.d/canon_dr.conf" <<CONF
# Canon imageFORMULA R30 (USB 1083:1686) through its file tunnel.
# INDATA.dat on the scanner is exactly 2 MiB, so reads must fit in it.
option buffer-size 2094592
option duplex-offset 320
# skip sides with less than 2% dark pixels (blank backs); scanimage --swskip overrides
option swskip 2
r30file $vol
CONF
echo "canon_dr" > "$here/install/etc/sane.d/dll.conf"
echo
echo "Built. Scanner volume expected at $vol (edit install/etc/sane.d/canon_dr.conf if not)."
echo "Try: scripts/r30-scanimage -L"

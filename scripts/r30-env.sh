# Shared settings for the R30 helper scripts (sourced, not run).
# R30_HOME: this repository. R30_PREFIX: where build.sh installed the patched SANE.
R30_HOME=${R30_HOME:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}
R30_PREFIX=${R30_PREFIX:-$R30_HOME/install}

# The scanner shows up as a small FAT drive labelled ONTOUCHLITE when switched on.
r30_vol() {
  local d
  for d in "${R30_VOL:-}" "/media/$USER/ONTOUCHLITE" "/run/media/$USER/ONTOUCHLITE"; do
    if [ -n "$d" ] && [ -e "$d/transfer.dat" ]; then echo "$d"; return 0; fi
  done
  d=$(findmnt -rn -S LABEL=ONTOUCHLITE -o TARGET 2>/dev/null | head -n1)
  [ -n "$d" ] && [ -e "$d/transfer.dat" ] && { echo "$d"; return 0; }
  return 1
}

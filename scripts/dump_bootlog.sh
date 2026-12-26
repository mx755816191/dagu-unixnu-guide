#!/system/bin/sh
set -e
DEV=/dev/block/by-name/unixnu
[ -b "$DEV" ] || DEV=/dev/block/sda35
SIZE=$(blockdev --getsize64 "$DEV")
BLOCKS=$(expr "$SIZE" / 4096)
SKIP=$(expr "$BLOCKS" - 8192)
echo "DEV=$DEV SIZE=$SIZE BLOCKS=$BLOCKS SKIP=$SKIP"
dd if="$DEV" of=/tmp/bootlog_32m.bin bs=4096 skip="$SKIP" count=8192
ls -lh /tmp/bootlog_32m.bin
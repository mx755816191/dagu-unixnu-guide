#!/system/bin/sh
set -e
umount /data 2>/dev/null || true
umount /sdcard 2>/dev/null || true
echo "=== CHECK IF sda34 OR userdata IS MOUNTED ==="
mount | grep -E 'sda34|userdata|/data ' || echo "NOT_MOUNTED"
echo "=== CHECK PARTITION 34 BEFORE RM ==="
/tmp/parted -s /dev/block/sda unit s print | grep -E '^ *3[34] '
echo "=== REPARTITIONING sda34 -> userdata + unixnu ==="
/tmp/parted -s /dev/block/sda rm 34
/tmp/parted -s /dev/block/sda unit s mkpart userdata 2686976s 49323775s
/tmp/parted -s /dev/block/sda unit s mkpart unixnu 49323776s 61906687s
sync
blockdev --rereadpt /dev/block/sda 2>/dev/null || true
sleep 2
echo "=== VERIFY NEW GPT TABLE ==="
/tmp/parted -s /dev/block/sda unit s print | tail -n 10
echo "=== VERIFY SIZES ==="
ls -l /dev/block/sda34 /dev/block/sda35 2>&1 || true
ls -l /dev/block/by-name/userdata /dev/block/by-name/unixnu 2>&1 || true
if [ -b /dev/block/sda35 ]; then
  echo -n "sda35_bytes="
  blockdev --getsize64 /dev/block/sda35
fi
if [ -b /dev/block/sda34 ]; then
  echo -n "sda34_bytes="
  blockdev --getsize64 /dev/block/sda34
fi
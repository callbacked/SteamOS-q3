#!/system/bin/sh
# Quest OS, root. The installer's steps on the headset. Only "reserve", "finish", "keep", "unkeep" and "remove" change anything, and only in /data/steamos.
# B: the startup partition of the half Quest OS runs from (boot_a or boot_b).
H=/data/steamos; B=/dev/block/by-name/boot$(getprop ro.boot.slot_suffix); U=/dev/block/by-name/userdata
no() { echo "NO $*"; exit 1; }
sum() { sha256sum < "$1" | cut -c1-64; }
part() { d=$(basename $(readlink -f $1)); echo "$d $(cat /sys/class/block/$d/start) $(cat /sys/class/block/$d/size)"; }
undo() { chattr -i /data/steamos/disk.img 2>/dev/null; rm -f /data/steamos/disk.img /data/steamos/disk.map; no "$*"; }
[ "$(id -u)" = 0 ] || no "no root"
case $1 in
facts)   # only reads
  echo "device $(getprop ro.product.device)"
  echo "build $(getprop ro.build.version.incremental)"
  echo "slot $(getprop ro.boot.slot_suffix)"
  echo "state $(getprop ro.boot.verifiedbootstate) $(getprop ro.boot.flash.locked)"
  echo "boot $(part $B)"
  echo "userdata $(part $U)"
  echo "lun $(basename $(readlink -f /sys/block/sde/device)) $(basename $(readlink -f /sys/block/sda/device))"
  echo "blocks $(cat /sys/block/sda/queue/logical_block_size) $(cat /sys/block/sde/queue/logical_block_size)"
  echo "data $(awk '$2 == "/data" { print $3; exit }' /proc/mounts)"
  echo "free $(df -k /data | tail -n 1 | awk '{ print $4 }')"
  echo "battery $(cat /sys/class/power_supply/battery/capacity) $(cat /sys/class/power_supply/battery/temp)"
  d=$(basename $(readlink -f $B))   # its line in the partition table: 128 bytes each, the first one at byte 8192
  echo "mark $(dd if=/dev/block/sde bs=128 skip=$((63 + ${d#sde})) count=1 2>/dev/null | od -An -v -tx1 | tr -d ' \n')"
  echo "boot_sum $(sum $B)"
  echo "ours $(dd if=$B bs=4096 count=1 2>/dev/null | grep -c q3s_rootdev=dm-0)"
  echo "there $([ -e $H ] && echo yes || echo no)"
  echo "OK";;
reserve)   # $2: bytes. $H holds q3setup and q3disk already
  [ -e $H/disk.img ] && no "$H/disk.img exists already"
  # in awk: this shell only counts to 2^31
  df -k /data | tail -n 1 | awk -v size="$2" '{ exit !($4 * 1024 > size + 12000000000) }' || no "not enough free space"
  fallocate -l $2 $H/disk.img || undo "the space could not be reserved"
  chmod 600 $H/disk.img; sync
  $H/q3setup map $H/disk.img > $H/disk.map 2> $H/map.txt || { cat $H/map.txt; undo "the reserved file cannot be used"; }
  # Quest OS encrypts what goes through its file system, SteamOS reads the bare storage. So SteamOS is written to the bare storage, at this file's places.
  # First the proof that they are this file's: test blocks written into the file have to show up exactly there.
  $H/q3setup prove $H/disk.map $H/disk.img $U > $H/map.txt 2>&1 || { cat $H/map.txt; undo "the file's places on the storage could not be proven. It was deleted again."; }
  chattr +i $H/disk.img || undo "the file could not be locked against moving"
  sync; echo 3 > /proc/sys/vm/drop_caches
  $H/q3setup mark $H/disk.map $H/disk.img $U > $H/map.txt 2>&1 || { cat $H/map.txt; undo "the markers could not be written"; }
  $H/q3disk check $H/disk.map $U > $H/map.txt 2>&1 || { cat $H/map.txt; undo "the markers are not readable. The file was deleted again."; }
  echo "OK $(wc -l < $H/disk.map) pieces";;
finish)
  $H/q3setup map $H/disk.img 2>/dev/null | cmp -s - $H/disk.map || no "SteamOS's space has moved"
  $H/q3disk check $H/disk.map $U > /dev/null 2>&1 || no "a marker is damaged"
  chmod 600 $H/disk.img $H/disk.map $H/start.img $H/start.sha $H/questos.img $H/questos.sha; chmod 700 $H/q3disk $H/q3setup $H/switch.sh
  chattr +i $H/disk.img || no "the file could not be locked against moving"
  sync; echo "OK";;
keep)   # before an update: the start that works now is kept, the app is switched off until the new one has worked
  [ "$(sum $H/start.img)" = "$(cat $H/start.sha)" ] || no "SteamOS's start is damaged"
  rm -rf /data/steamos/before.new; mkdir -m 700 $H/before.new && cp $H/start.img $H/start.sha $H/before.new/ || no "no space for a copy"
  sync; [ "$(sum $H/before.new/start.img)" = "$(cat $H/start.sha)" ] || no "the copy is not right"
  rm -rf /data/steamos/before; mv $H/before.new $H/before && rm -f $H/armed; sync; echo "OK";;
unkeep)
  [ -e $H/before/start.img ] && [ "$(sum $H/before/start.img)" = "$(cat $H/before/start.sha)" ] || no "there is no start from before an update"
  rm -f $H/armed; for f in start.img start.sha; do cp $H/before/$f $H/$f.new && mv $H/$f.new $H/$f || no "$f could not be put back"; done
  sync; [ "$(sum $H/start.img)" = "$(cat $H/start.sha)" ] || no "the old start did not arrive whole"
  echo "OK";;
remove)
  [ "$(dd if=$B bs=4096 count=1 2>/dev/null | grep -c q3s_rootdev=dm-0)" = 0 ] || no "The startup partition still holds SteamOS's start. Run the rescue first."
  chattr -i /data/steamos/disk.img 2>/dev/null
  rm -f /data/steamos/armed /data/steamos/start.img /data/steamos/start.sha /data/steamos/questos.img /data/steamos/questos.sha /data/steamos/disk.map \
    /data/steamos/disk.img /data/steamos/map.txt /data/steamos/written.txt /data/steamos/disk.ranges /data/steamos/q3disk /data/steamos/q3setup /data/steamos/switch.sh /data/steamos/headset.sh /data/steamos/disk.id /data/steamos/version /data/steamos/slot
  rm -rf /data/steamos/before /data/steamos/before.new
  rmdir /data/steamos 2>/dev/null; sync; [ ! -e /data/steamos/disk.img ] || no "it could not be deleted"
  echo "OK $(ls $H 2>/dev/null | wc -l) other files left in $H";;
*) no "unknown step";;
esac

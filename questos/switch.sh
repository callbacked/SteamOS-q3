#!/system/bin/sh
# Quest OS, root. "check": is everything ready to start SteamOS? "go": put SteamOS's startup into Quest OS's startup partition, restart. SteamOS puts Quest OS's back at once.
H=/data/steamos; U=/dev/block/by-name/userdata
no() { echo "NO $*"; exit 1; }
sum() { sha256sum < "$1" | cut -c1-64; }
[ "$(id -u)" = 0 ] || no "The app has no root. Allow it in Magisk."
# The half Quest OS runs from, and its startup partition's line in the partition table: first and last block, then its name. An installation that did not write its slot down is in slot A.
S=$(getprop ro.boot.slot_suffix)
case $S in
  _a) PLACE=865300000000000085b3000000000000; NAME=62006f006f0074005f006100;;
  _b) PLACE=aae8010000000000a948020000000000; NAME=62006f006f0074005f006200;;
  *) no "Quest OS runs from a half this does not know.";;
esac
[ "$(cat $H/slot 2>/dev/null || echo _a)" = "$S" ] || no "Quest OS runs from its other half after an update. SteamOS has to be set up again with the PC."
B=/dev/block/by-name/boot$S; D=$(basename $(readlink -f $B))
if [ "$1" = back ]; then   # from the PC's rescue file: Quest OS's startup returns, but only over SteamOS's
  [ "$(sum $B)" = "$(cat $H/questos.sha)" ] && { echo "OK Quest OS's startup is in place already."; exit 0; }
  dd if=$B bs=4096 count=1 2>/dev/null | grep -q q3s_rootdev=dm-0 || no "The startup is neither SteamOS's nor the known one. Nothing was changed."
  [ "$(sum $H/questos.img)" = "$(cat $H/questos.sha)" ] || no "The copy of Quest OS's startup is damaged."
  for i in 1 2 3; do dd if=$H/questos.img of=$B bs=1048576 conv=fsync 2>/dev/null; sync; echo 3 > /proc/sys/vm/drop_caches; [ "$(sum $B)" = "$(cat $H/questos.sha)" ] && { echo "OK Quest OS's startup is back. You can restart."; exit 0; }; done
  no "Could not put it back. Do not restart. Follow docs/RESCUE.md on the PC."
fi
for f in start.img start.sha questos.img questos.sha q3disk q3setup disk.map disk.img; do [ -e $H/$f ] || no "$f is missing. SteamOS has to be set up again with the PC."; done
[ "$(cat /sys/class/block/$(basename $(readlink -f $B))/size)" = 196608 ] || no "The startup partition has another size."
# the headset's own mark: started well (then it never gives up on this half), not switched off
m=$(dd if=${GPT:-/dev/block/sde} bs=128 skip=$((63 + ${D#sde})) count=1 2>/dev/null | od -An -v -tx1 | tr -d ' \n')   # the startup partition's line in the partition table
case $m in ????????????????????????????????????????????????????????????????$PLACE????????????[4-7]???${NAME}00000000*) ;; *) no "Quest OS is not marked as started well yet. Wait a minute and try again.";; esac
[ "$(sum $B)" = "$(cat $H/questos.sha)" ] || no "Quest OS's startup has changed (update or Magisk). SteamOS has to be set up again with the PC."
[ "$(sum $H/questos.img)" = "$(cat $H/questos.sha)" ] && [ "$(sum $H/start.img)" = "$(cat $H/start.sha)" ] || no "A startup file is damaged."
$H/q3setup map $H/disk.img 2>/dev/null | cmp -s - $H/disk.map || no "SteamOS's space has moved."
$H/q3disk check $H/disk.map $U > /dev/null 2>&1 || no "SteamOS's space is damaged."
c=$(cat /sys/class/power_supply/battery/capacity); t=$(cat /sys/class/power_supply/battery/temp)
[ "$c" -ge 15 ] || no "The battery is at $c %. Charge it to 15 % first."
[ "$t" -le 420 ] || no "The headset is too warm ($((t / 10)) C). Let it cool down first."
[ "$1" = go ] || { echo "OK Ready. Battery $c %, $((t / 10)) C"; exit 0; }
[ -e $H/armed ] || no "Not switched on yet. Run the installer's last step on the PC."
dd if=$H/start.img of=$B bs=1048576 conv=fsync 2>/dev/null; sync; echo 3 > /proc/sys/vm/drop_caches
if [ "$(sum $B)" != "$(cat $H/start.sha)" ]; then
  for i in 1 2 3; do dd if=$H/questos.img of=$B bs=1048576 conv=fsync 2>/dev/null; sync; echo 3 > /proc/sys/vm/drop_caches; [ "$(sum $B)" = "$(cat $H/questos.sha)" ] && no "Writing failed, Quest OS's startup is back in place."; done
  no "DO NOT RESTART. Writing failed and Quest OS's startup could not be put back. Keep it on and follow docs/RESCUE.md on the PC."
fi
echo "OK Starting SteamOS"; sleep 1; svc power reboot || reboot

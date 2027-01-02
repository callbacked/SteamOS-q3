#!/bin/bash
# programs.sh [BASE]: builds the programs that differ from the base's own: SteamVR's display layer and headset driver, the hands, the cameras.
# They go to their places in the base (default work/base, patched) and in steamos/files. Needs Docker, nothing else.
set -euo pipefail
cd "$(dirname "$0")/.."; repo=$PWD base=$(cd "${1:-work/base}" && pwd)
if [ -z "${INSIDE:-}" ]; then
  docker build -q -t steamos-q3-programs -f tools/programs.Dockerfile tools > /dev/null
  exec docker run --rm -e INSIDE=1 -v "$repo:/repo" -v "$base:/base" steamos-q3-programs bash /repo/tools/programs.sh /base
fi
src=$base/image/src out=$base/quest3/prebuilt tmp=$(mktemp -d); cd "$tmp"
linux="--target=aarch64-linux-gnu -O2 -nostdlib -ffreestanding -fno-stack-protector -mno-outline-atomics -fuse-ld=lld"
android="--target=aarch64-linux-android30 -O2 -w -nostdlib -fuse-ld=lld -Wl,-z,max-page-size=4096"

# the display layer
mkdir layer; cp "$src"/layer/* layer/; cd layer
for name in q2warp q3see q3paint q3aim q3mask q3sort; do glslangValidator -V --target-env vulkan1.1 --vn ${name}_spv -o ${name}_spv.h $name.comp > /dev/null; done
for n in 1 2 3; do glslangValidator -V --target-env vulkan1.1 -DLENS=$n --vn q3lens${n}_spv -o q3lens${n}_spv.h q3paint.comp > /dev/null; done
clang --target=aarch64-linux-gnu -shared -nostdlib -fuse-ld=lld -w -Wl,-soname,libc.so.6 -o libc.so.6 libcstub.c
clang $linux -w -fPIC -shared -fvisibility=hidden -I/usr/include -Wl,-soname,libq2vrdisplay.so -o "$out/libq2vrdisplay.so" q2vrdisplay.c libc.so.6

# SteamVR's headset driver
cd "$src/hmd"
clang --target=aarch64-linux-gnu -shared -nostdlib -fuse-ld=lld -w -Wl,-soname,libc.so.6 -o "$tmp/libc.so.6" libcstub.c
clang++ $linux -w -fPIC -shared -fno-exceptions -fno-rtti -fno-threadsafe-statics -fno-math-errno -fvisibility=hidden -std=c++17 -isystem stub -I. -Wl,--version-script=exports.map -Wl,-z,defs \
  -Wl,-soname,driver_q2hmd.so -o "$out/driver_q2hmd.so" driver_q2hmd.cpp "$tmp/libc.so.6"

# the hands, and the helper that starts Meta's tracker with them
cd "$src/island"
clang $linux -w -static -fno-builtin -fno-math-errno -DQ3S -o "$out/tracking/q2metapose" metapose.c
program="-fPIE -pie -mno-outline-atomics -Wl,-dynamic-linker,/system/bin/linker64 -Wl,-z,now -Wl,--hash-style=gnu"
clang $android $program -DQ3S -DQUEST3 -o "$out/tracking/q2islandhost" host.c -Lstub -l:libc.so -l:libdl.so

# the colour cameras
cd "$tmp"
for name in c dl; do clang --target=aarch64-linux-android30 -shared -nostdlib -fuse-ld=lld -w -Wl,-soname,lib$name.so -o lib$name.so "$repo/tools/passthrough/stub/$name.c"; done
clang $android $program -fno-builtin -o "$repo/steamos/files/opt/q3pass/q3pass" "$repo/tools/passthrough/q3pass.c" -L. -l:libc.so -l:libdl.so

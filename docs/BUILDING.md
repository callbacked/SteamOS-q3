# Building the parts yourself

The installer needs these files in `work/parts`, and compares them with `installer/parts.sha256`. When you build them yourself, put your own checksums there (`sha256sum`).

| File | How |
| --- | --- |
| `Image`, `modules.tar.gz` | The base's workflow `build-quest3-kernel`. Fork [jrvr-cs/quest3-steamos](https://github.com/jrvr-cs/quest3-steamos) and run it under Actions |
| `q2gl.tar.gz` | The base's workflow `build-mesa-gl`, with Mesa `4e1e46921e19f071437d67caaeaa0aa91da8a536` |
| `ufs.tar` | `kernel/build-ufs.sh SRC OUT RESULT`, with the kernel source and output folder of the first step, built on your own Linux |
| `q3disk`, `q3setup` | `tools/build.sh work/parts` (needs `gcc-aarch64-linux-gnu`) |
| `picture` | `assets/src/picture.c` with clang, without any library: `clang --target=aarch64-linux-gnu -O2 -ffreestanding -fno-stack-protector -fno-builtin -static -nostdlib -fuse-ld=lld -idirafter /usr/include -s -o picture picture.c` |
| `q3stone` | `tools/q3stone.c` and `tools/q3stone-start.c`, linked against the headset's own `libc.so`, `libm.so`, `libdl.so` and `liblog.so` |
| `SteamOS.apk` | `app/`, with Android's `aapt2`, `javac`, `d8` and `apksigner` and your own key |

The driver and the kernel have to come from the same build, otherwise the driver does not load.

## The changed base

`patches/base.patch` holds our changes to the base, with the finished programs in it. To change them:

1. Run `python installer/setup.py prepare` once. It puts the base with our changes into `work/base`.
2. Change the sources there.
3. Run `bash tools/programs.sh`. It builds the display layer, the headset driver, the hands and the cameras, and needs Docker.
4. Run `bash tools/patch.sh`. It writes the patch again and checks that it fits an untouched base.
5. Run `python installer/setup.py update --here` to bring it onto your headset.

## Tests

On Linux, without a headset:

```
cd installer
python3 -m unittest test_storage test_passthrough test_clock
```

With `MODULE=/path/to/ufs_qcom.ko` the finished driver's table is tested too. The tests check the rule in the driver with 30,000 random places for each of 5 tables, and take a small disk through mapping, writing and reading back.

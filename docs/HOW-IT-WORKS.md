# How it works

## One file inside Quest OS

The installer reserves one big file, `/data/steamos/disk.img`. Quest OS sees an ordinary file. SteamOS never opens it as a file: it gets a list of the places on the storage where the file's pieces lie, and joins them into one disk.

The first 4096 bytes of every piece hold a marker. If the file was ever deleted or moved, a marker is missing, and SteamOS does not start.
Quest OS encrypts everything that goes through its file system, and SteamOS does not have that key. So the installer writes SteamOS to the bare storage, at the places of this file. Before that it proves that the places are right: it writes test blocks into the file through Quest OS and looks whether exactly those places change on the bare storage, at the start and the end of every piece. If one does not, it deletes the file and stops. The file is locked against moving before the first bare write.

## A driver that can only write there

SteamOS's kernel gets its own storage driver (`kernel/limit_ufs.py`). It lets reading through and refuses everything else, with two exceptions:

- the pieces of that file, without the markers,
- Quest OS's startup partition (`boot_a` or `boot_b`, the slot Quest OS runs from), until SteamOS has put Quest OS's startup back. Then this door closes, and nothing can open it again until the next start.

The places are different in every headset, so they are in a table inside the finished driver. As built the table is empty, and the driver can write nowhere. The installer fills it in.

## Switching

1. The app runs `questos/switch.sh`. It compares every file with its checksum, looks at the slot, the markers, the battery and the heat, and only then writes SteamOS's start image into the startup partition and restarts.
2. SteamOS's start (`steamos/own-start`) checks the markers. The **first thing it writes** is Quest OS's own startup, back into that partition. It compares it and closes the door.
3. So every restart leads to Quest OS, also after a crash or an empty battery.

The headset gives up on a startup after 7 failed tries, unless it is marked as good. The app only switches when that mark is there.

The gap: between step 1 and 2, about 20 seconds, the startup partition holds SteamOS's start. If that start itself were broken, the headset would need the [rescue](RESCUE.md). That is why `setup.py try` has to work before `enable`.

## What is made on your PC

| | From |
| --- | --- |
| SteamOS 0.5.12 | Valve's servers, compared with Valve's checksum |
| Kernel, graphics driver, small programs | This version's release |
| Files for graphics, Wi-Fi, sound and tracking, and the calibration | Your own headset |
| The start image | All of these, and your headset's own numbers. It only fits your headset |

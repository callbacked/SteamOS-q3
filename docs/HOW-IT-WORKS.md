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

## Hands

Meta's own hand tracker runs next to the head tracking, in the same small Android root. `q2metapose` reads its hands and turns them into the two controllers that SteamVR knows, so every menu and every game can use them.

| Gesture | Button |
| --- | --- |
| Thumb to index finger | Trigger |
| Thumb to middle finger | Grip |
| Thumb to ring finger | A or X |
| Palm to your face, thumb to index or little finger | Menu |
| The same, held for 1.2 s | Recenter |
| Two taps on the headset | Passthrough on and off |

The pointer starts where thumb and index finger meet. Its direction is half the line from your side through the wrist, and half the wrist's own direction. So you point at something without a twist of the wrist, and a small turn does not throw the pointer across the room.

A press needs fingers that touch: `q2metapose` measures between the last pieces of the thumb and the finger, the pads included, and learns how far your hand opens and closes. These rules keep a hand at rest from pressing something:

- A press begins only when the tracker is sure of the hand, the thumb and the finger.
- The two fingertips must be near each other. The thumb often rests on the last joint of a finger.
- Only one finger counts at a time, and it must have been open before.
- The menu needs a palm that looks at your face. Such a palm presses nothing else.

In SteamVR you see your own hand, with every finger. `/opt/q3hand/make.py` makes the two models on the headset, from the hands in its own copy of Meta's tracking. SteamVR loads them as ordinary models, and the display layer bends the fingers while SteamVR draws. Games that ask SteamVR for a skeleton get all the fingers too. The models do not show while the passthrough is on: there you see your real hands.

A real controller comes first as soon as you move it or press a button on it. After it lies still for a second, your hand leads again. This switch is tested in simulation only.

To see controllers instead of hands, create `/var/lib/q3s/nohandmodel` and restart SteamVR. To switch the hands off, create `/var/lib/q3s/nohands`.

## Passthrough

1. `q3pass` asks Meta's sensor service for the pictures of the two colour cameras, in the same way as Meta's tracker asks for its own cameras.
2. SteamVR's display layer (`q2vrdisplay.c`) gets each picture with the head's place at that moment.
3. Right before a picture goes to the screens, the layer turns the camera picture to where the head is now, and draws it where SteamVR's picture is empty.

In the terminal, `passthrough toggle` does the same as the two taps.

## On time

A picture that is late is shown twice, and that is the jitter you see when you turn your head. These parts keep the pictures on time:

- SteamVR begins each picture a fixed time before its refresh: 23 ms at 72 Hz, 21 at 90, 16 at 120. The times to the light of the screens are measured, so the head's place is predicted for the right moment.
- SteamVR's compositor draws in the graphics chip's first lane. Steam's menus wait.
- While the room shows, the lens correction and the camera's picture are one step. SteamVR bends each eye's picture for the lenses, and passthrough went over the whole screens again after it. Now a block of the screen is drawn once. Blocks with only the room skip the menu work, and blocks outside the lens stay black. A game's picture still takes SteamVR's own way.
- SteamVR's background world is a soft picture, so the graphics chip works out one colour for 2 x 2 points there. Menus and games stay as they are.
- `q3clock` picks the graphics clock from the time that is left before the refresh. It uses Meta's own steps up to 640 MHz, and lower ones when the headset is warm.
- SteamVR's server has real-time priority. Without it the compositor waits for the server each time a setting changes, for example while you move the brightness slider.

To turn the two drawing changes off, write `0` into `/var/lib/q3s/lensmerge` or `1` into `/var/lib/q3s/backcoarse` and restart SteamVR.

## What is made on your PC

| | From |
| --- | --- |
| SteamOS 0.5.12 | Valve's servers, compared with Valve's checksum |
| Kernel, graphics driver, small programs | This version's release |
| Files for graphics, Wi-Fi, sound and tracking, and the calibration | Your own headset |
| The start image | All of these, and your headset's own numbers. It only fits your headset |

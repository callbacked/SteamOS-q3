# Installing

Read [DISCLAIMER.md](../DISCLAIMER.md) first. Plan about an hour, most of it waiting.

## You need

- A **Quest 3** (not 3S) with an **unlocked bootloader** and **root**: Magisk, or a debuggable Quest OS where `adb shell` is root. Quest OS may run from slot A or slot B.
- Quest OS build **53145330037100520**, **53145330044500520** or **53145330047400520**. Other builds are refused: the tracking helper only fits these.
- **112 GB free** on the headset. With `--size 60` it is 72 GB, 40 is the least.
- A PC with **about 40 GB free**, `adb` and `fastboot`, `git` and **Python 3.10 or newer** with `pip install zstandard pillow`.
- On Windows also **WSL** with Ubuntu (`wsl --install -d Ubuntu`). It needs about 18 GB of its own while SteamOS's disk is made. Set Ubuntu as the default (`wsl --set-default Ubuntu`).
- On a Mac also **Docker** (Docker Desktop or OrbStack) for the Linux steps, and a Python with tkinter for the window (`brew install python-tk`).
- USB debugging switched on in the headset. With Magisk, "Shell" allowed in it.

Download this repository, then the parts of the same version from its [releases](../../../releases), and unpack them into `work/parts`.

## Steps

Run them one after the other in the folder of this repository, with the headset plugged in:

| Command | What it does | Changes the headset? |
| --- | --- | --- |
| `python installer/setup.py check` | Looks if this headset is one it can work with | No |
| `python installer/setup.py prepare` | Downloads SteamOS from Valve, copies files from your headset to the PC | No |
| `python installer/setup.py install` | Saves Quest OS's startup, reserves the space, puts SteamOS into it, installs the app | Makes `/data/steamos` and the app |
| `python installer/setup.py try` | Starts SteamOS once, only from memory | No |
| `python installer/setup.py enable` | Lets the app switch by itself | From now on the app writes to Quest OS's startup partition (`boot_a` or `boot_b`) |
| `python installer/setup.py start` | Starts SteamOS from memory again, without questions | No |

The app needs Magisk's `su`. On a headset where only `adb shell` is root, leave `enable` out and use `start` each time. The app's switch is not tested on slot B yet.

After `install`, **copy `work/backup` to a second place**, for example a USB stick. It is the way back.

It stops at the first thing that is not as it should be, and says why. Do not work round such a stop: it is there because the next step could break something.

## The first start

Keep the cable in. `setup.py try` opens a window on your PC that shows SteamOS's desktop: type and click there, the headset has no keyboard of its own.

1. The ring turns for about a minute.
2. SteamOS lists the Wi-Fi networks. Type the number of yours, then its password (nothing shows while you type).
3. Steam starts by itself. The first time takes some minutes. Then sign in.
4. Restart the headset: Quest OS comes back.

**The window on the PC stays black?** Then the PC blocks the cable's network (a VPN, a firewall; before 0.6.1 also IPv6 switched off, or NetworkManager on Linux). Use the other way: `python installer/setup.py terminal` in a second command line opens SteamOS's terminal over the same cable. Type `wifi`. For Steam's sign-in, scan its QR code with the Steam app on your phone.

SteamOS goes straight into SteamVR from the next start on.

If the picture looks bent, measure your lenses: [LENS.md](LENS.md).

## Every day

- **To SteamOS:** open the SteamOS app, press Start SteamOS. Without the app: plug the cable in and run `python installer/setup.py start`.
- **To Quest OS:** restart the headset.
- **Sleep:** lay it down. It sleeps after 5 minutes of lying still and wakes when you pick it up.
- **Hands:** lay the controllers down or switch them off, and hold your hands in view. [The gestures](HOW-IT-WORKS.md#hands).
- **Passthrough:** tap the headset twice.
- **The refresh rate:** in SteamVR's settings under Video, 72, 90 or 120 Hz.
- **The power button:** a short press puts it to sleep, the next one wakes it. Hold it for 2 seconds for a menu with Shut down and Restart. Holding it for 8 seconds switches it off by force.
- **The terminal:** hold both volume buttons for 2 seconds, the same hides it. With a keyboard: Ctrl+Alt+T.
- **Watch along on the PC:** with the cable in, `python installer/setup.py view` opens a window with what you see in the headset, in SteamOS (with sound) and in Quest OS (without). It stays open and follows when you restart from one to the other. Good for recording. Keys: L left eye, R right eye, B both, + and - size, F full screen, Esc leaves it, M sound on and off. Without a [lens table of your own](LENS.md) the picture looks bent in the window. It needs Pillow (`python -m pip install pillow`), and for Quest OS also [ffmpeg](https://ffmpeg.org). In Quest OS it may show your room: think of that before you share it.

## Updating

Games, saves and the Steam sign-in stay. [UPDATING.md](UPDATING.md) has the steps, also from 0.5 and older, and the way back to the version before.

## Getting rid of it

`python installer/setup.py remove` in Quest OS. SteamOS with all its games and saves is deleted, Quest OS stays as it is.

## After a Quest OS update or a change in Magisk

The app refuses to switch, because Quest OS's startup is another one now. Run `remove`, then install again. An update also puts Quest OS on its other slot. The installer works with both slots.

# SteamOS-q3

SteamOS **next to** Quest OS on a Meta Quest 3. Both stay on the headset: open the SteamOS app in Quest OS and press **Start SteamOS**. Restart the headset, and Quest OS is back. No PC and no USB stick needed once it is set up.

![The loading ring](assets/loading.png)

> **Experimental, and it can break your headset.** It has run on one Quest 3 so far. Read [DISCLAIMER.md](DISCLAIMER.md) before anything else.

## Built on

SteamOS on Quest headsets is the work of others, and this would not exist without them:

- **[URFAVF3MBOY/quest2-steamos](https://github.com/URFAVF3MBOY/quest2-steamos)** got SteamOS running on the Quest 2 in the first place.
- **[jrvr-cs/quest3-steamos](https://github.com/jrvr-cs/quest3-steamos)** continued it and brought it to the Quest 3: kernel, display, graphics, Wi-Fi, Meta's tracking, SteamVR.

Please give both a star. The installer downloads the second one and adds the changes in [`patches/`](patches).

## What this adds

| | |
| --- | --- |
| **Dual boot** | SteamOS lives in one reserved file inside Quest OS's storage. Your Quest OS apps and saves stay |
| **The SteamOS app** | One button in Quest OS, with checks before it switches |
| **A storage driver that cannot write anywhere else** | It refuses every write outside SteamOS's own file ([how it works](docs/HOW-IT-WORKS.md)) |
| **Sound and Bluetooth** | The headset's speakers, and the Bluetooth radio |
| **Lens correction** | A way to measure your own headset's lenses ([docs/LENS.md](docs/LENS.md)), and a fix for the picture stretching when you look up or down |
| **Hand tracking** | Meta's own hand tracker. You see your hands in SteamVR, and they work as the two controllers ([gestures](docs/HOW-IT-WORKS.md#hands)) |
| **Colour passthrough** | Two taps on the headset show the room behind the menus |
| **72, 90 and 120 Hz** | 90 is the default. SteamVR's picture is timed for each rate, and the graphics clock follows the work |
| **Cooling** | The fan and charging follow the battery's heat |
| **The headset's view on your PC** | `python installer/setup.py view` opens a window with what you see in the headset, in SteamOS (with sound) and in Quest OS ([how](docs/INSTALL.md#every-day)) |
| **Looks** | A loading ring, a night sky instead of the grid, straight into SteamVR, and a hidden terminal (hold both volume buttons for 2 seconds) |

## What works

| | On the one headset it was tested on |
| --- | --- |
| Switching both ways | Works, several times |
| Head tracking and controllers | Work |
| Hand tracking | Works, with every finger. The change between a hand and a real controller is not tried on the headset yet |
| Passthrough | Works at 72, 90 and 120 Hz. It assumes that everything is a fixed distance away, so near things look a little shifted |
| The brightness slider | Works |
| SteamVR and Steam's VR interface | Work |
| Gorilla Tag (the Android version) | Works |
| Windows VR games through Proton | Clamb runs at about 36 fps |
| Speakers | Work, limited on purpose: Meta's speaker protection does not run |
| Built-in microphones | Work, and are on only while a program listens. No echo cancellation yet: others may hear your game through your speakers. Off for good: `touch /var/lib/quest3/nomic` as root |
| Bluetooth | The radio finds devices, pairing not tested |
| Sleep | Works, both screens come back. After 5 minutes of lying still it sleeps by itself, except during downloads, and it wakes when picked up. Asleep, the screens stay powered but dark, so it uses a bit more battery. Other time: number of seconds in `/var/lib/q3s/stillsleep`, 0 is never |
| The installer | Ran from start to finish twice on that headset, up to the Wi-Fi chooser. **No full install on a second headset yet** |

## Install

You need a Quest 3 with an unlocked bootloader and root (Magisk, or an `adb shell` that is root), 112 GB free on it, and a PC with about 40 GB free: Windows with WSL, Linux, or a Mac with Docker. Then follow [docs/INSTALL.md](docs/INSTALL.md).

## Update

You have it already, and want the newest version? Games and saves stay, also when you come from an old version: [docs/UPDATING.md](docs/UPDATING.md).

Something went wrong? [docs/RESCUE.md](docs/RESCUE.md).

## What is not in here

No files of Meta, Qualcomm or Valve. The installer downloads SteamOS from Valve's own servers and copies the drivers' files from **your** headset to **your** PC. What it makes in `work/` is only for your headset: **never share that folder**.

## License

Our own code and pictures: MIT ([LICENSE](LICENSE)). The kernel part ([`kernel/`](kernel)) is GPL-2.0, like Linux. The parts of others keep their licenses ([NOTICE.md](NOTICE.md)).

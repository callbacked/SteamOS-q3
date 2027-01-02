"""Puts the start image and the files for SteamOS's disk together. Only works on the PC."""
import gzip
import hashlib
import io
import pathlib
import sys
import tarfile

import storage

REPO = pathlib.Path(__file__).resolve().parent.parent
SOUND = """q6_pdr_dlkm q6_notifier_dlkm snd_event_dlkm gpr_dlkm spf_core_dlkm adsp_loader_dlkm audpkt_ion_dlkm audio_prm_dlkm q6_dlkm pinctrl_lpi_dlkm stub_dlkm hdmi_dlkm
mbhc_dlkm wcd_core_dlkm wcd9xxx_dlkm swr_dlkm swr_ctrl_dlkm lpass_cdc_dlkm lpass_cdc_va_macro_dlkm lpass_cdc_rx_macro_dlkm lpass_cdc_tx_macro_dlkm lpass_cdc_wsa_macro_dlkm
lpass_cdc_wsa2_macro_dlkm swr_dmic_dlkm wcd937x_slave_dlkm wcd937x_dlkm wcd938x_slave_dlkm wcd938x_dlkm wsa883x_dlkm snd-soc-max98388 snd-soc-ak4333 bt_fm_slim audio_pkt_dlkm
machine_dlkm""".split()
SERVICES = "q3sound q3still q3cable q3-eyes-pc q3tap q3cool q3bt q3vrstart q3-loading q3-background q3-first q3pass q3clock".split()
# tuprio: SteamVR's compositor draws before everything else. overlayq, panelscale: sharp menus. sleepstandby: sleep is allowed. defaults185, defaults435: made already. stillsleep: by itself after so many seconds of lying still
SETTINGS = {"var/lib/q3s/vrhz": "90\n", "var/lib/q3s/tuprio": "4,4,8,9\n", "var/lib/q3s/overlayq": "2\n", "var/lib/q3s/panelscale": "100\n",
            "var/lib/q3s/defaults185": "", "var/lib/q3s/defaults435": "", "var/lib/q3s/sleepstandby": "", "var/lib/q3s/stillsleep": "300\n", "var/lib/quest3/loud": "1.0 0.2\n"}
PICTURES = ("opt/q3look/background.png", "opt/q3look/loading.q2a")   # too big for the start image: an update leaves them alone
TRACKING = {"island-inner.sh": "quest3s/island-inner.sh", "q2logd.py": "image/src/island/q2logd.py", "q2ctlinput.py": "image/src/island/q2ctlinput.py", "q2metapose": "quest3/prebuilt/tracking/q2metapose",
            "q2/libq2island.so": "quest3/prebuilt/tracking/libq2island.so", "q2/q2islandhost": "quest3/prebuilt/tracking/q2islandhost", "q2/q2haptics": "image/prebuilt/island/q2haptics"}
EDITS = (   # (file, before, after): the dual boot's changes to the base's start script
    ("init.q3s", b"in nbd*) R=$(getarg q3s_rootdev)", b"in nbd*|dm-*) R=$(getarg q3s_rootdev)"),
    ("init.q3s", b"\ninstall_userdata() {\n", b"\ninstall_userdata() {\n  log 'INSTALL: not in this image'; return 1\n"),
    # the terminal is hidden: steamos/files/opt/q3look/terminal
    ("init.q3s", b"\nfails=0\nwhile [ $fails -lt 4 ]; do\n", b"\n[ -x /opt/q3look/terminal ] && while :; do sleep 3600; done   # the terminal is hidden: q3-terminal.service\nfails=0\nwhile [ $fails -lt 4 ]; do\n"),
    ("init.q3s", b"xsetroot -solid '#1060d0'", b"xsetroot -solid '#0a1020'"),
    ("init.q3s", b"row[x] == 0xd0 and row[x + 1] == 0x60 and row[x + 2] == 0x10", b"row[x] == 0x20 and row[x + 1] == 0x10 and row[x + 2] == 0x0a"),
    ("init.q3s", b'    <keybind key="C-A-t"><action name="Execute"><command>xterm -geometry 110x32</command></action></keybind>\n', b""),
    ("init.q3s", b"lambda: run('xterm', '-geometry', '110x32')", b"lambda: run('/opt/q3look/terminal', 'toggle')"),
    ("init.q3s", b"HOT[49] = DESK[49]", b"HOT[20] = DESK[20]; HOT[49] = DESK[49]"),
    ("init.q3s", b"    elif a == 'pc': bg(start_pc, 'both volume buttons held 2 s')",
     b"    elif a == 'pc': log('both volume buttons held: terminal'); bg(subprocess.run, ['/opt/q3look/terminal', 'toggle'])"),
    ("etc/q3s-watch", b"the USB drive is gone", b"SteamOS's disk is gone"),
)


def plain(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def our_files():
    """Our own files for SteamOS's disk: [(name, data, mode)]"""
    ours = REPO / "steamos" / "files"
    for path in sorted(ours.rglob("*")):
        if path.is_file() and path.suffix != ".pyc":
            data = path.read_bytes()
            text = b"\0" not in data[:4096] and path.suffix not in (".png", ".q2a")
            yield path.relative_to(ours).as_posix(), data.replace(b"\r\n", b"\n") if text else data, 0o755 if data.startswith((b"#!", b"\x7fELF")) else 0o644


def small_files(base, parts):
    """What an update brings onto SteamOS's disk, packed for the start image. steamos/own-files unpacks it. Nothing of Meta or Valve is in it."""
    held = io.BytesIO()
    with gzip.GzipFile(fileobj=held, mode="wb", compresslevel=9, mtime=0) as packed, tarfile.open(fileobj=packed, mode="w", format=tarfile.GNU_FORMAT) as archive:
        def put(name, data, mode=0o644, link=None):
            item = tarfile.TarInfo(name)
            item.mode = mode
            if link:
                item.type, item.linkname = tarfile.SYMTYPE, link
            else:
                item.size = len(data)
            archive.addfile(item, None if link else io.BytesIO(data))
        for folder in ("files", "settings"):
            item = tarfile.TarInfo(folder)
            item.type, item.mode = tarfile.DIRTYPE, 0o755
            archive.addfile(item)
        for name, data, mode in our_files():
            if name not in PICTURES:
                put(f"files/{name}", data, mode)
        for name in SERVICES:
            put(f"files/etc/systemd/system/multi-user.target.wants/{name}.service", b"", link=f"../{name}.service")
        put("files/opt/q3sound/android/vendor/bin/q3stone", (parts / "q3stone").read_bytes(), 0o755)
        for name, source in TRACKING.items():
            put(f"files/opt/q3s/meta/{name}", plain(base / source) if source.endswith((".py", ".sh")) else (base / source).read_bytes(), 0o755)
        for name, text in SETTINGS.items():
            put(f"settings/{name}", text.encode())
    return held.getvalue()


PLACES = (("sde9", "boot_a"), ("sde30", "boot_b"))      # Quest OS's startup partition: the only names the start script may write to


def start_image(base, parts, stock, found, userdata, boot, place=PLACES[0]):
    """The whole startup partition with SteamOS's start. stock: this headset's own one, found: the pieces of its reserved file.
    boot: (first sector, sectors) of that partition, place: (its device, its name)."""
    if tuple(place) not in PLACES:
        raise ValueError(f"{' '.join(place)} is not a startup partition this knows")
    sys.path[:0] = [str(base / "quest3"), str(base / "quest3s")]
    import image
    desktop, tail = image.desktop, image.text("usb-root")

    def own(mesa, usb=False):
        files = {name: (data, mode) for name, data, mode in desktop(mesa, True)}
        root, mode = files["etc/q3s"]
        if not root.endswith(b"\n" + tail):
            raise ValueError("the base's start files have changed")
        files["etc/q3s"] = root[:-len(tail)] + plain(REPO / "steamos" / "own-files") + plain(REPO / "steamos" / "own-root"), mode
        files["etc/steamos-start"] = plain(REPO / "steamos" / "own-start"), 0o100644
        for name, before, after in EDITS:
            data, mode = files[name]
            if data.count(before) != 1:
                raise ValueError(f"the base's {name} has changed: {before[:60]}")
            files[name] = data.replace(before, after), mode
        script = files["etc/steamos-start"][0]
        known = b"|".join(b'"%s %s"' % (part.encode(), name.encode()) for part, name in PLACES)
        if script.count(b"of=/dev/") != 1 or script.count(b"of=/dev/$bpart ") != 1 or script.count(b'case "$bpart $bname" in ' + known + b") ;;") != 1:
            raise ValueError("the start script may only write to Quest OS's startup partition")
        return [(name, data, mode) for name, (data, mode) in files.items()]

    class Here(type(image.HERE)):       # our loading picture instead of the test picture
        def __truediv__(self, name):
            return parts / "picture" if self.name == "prebuilt" and name == "picture" else type(self)(super().__truediv__(name))

    old = image.desktop, image.HERE, image.STEAMOS
    try:
        image.desktop, image.HERE = own, Here(image.HERE)
        image.STEAMOS = image.STEAMOS.replace("q3s_rootdev=nbd0", "q3s_rootdev=dm-0") + " q3s_log=0"
        text = "".join(f"{start} {length}\n" for start, length in found).encode()
        extra = image.graphics(base / "quest3" / "firmware")
        extra += [("lib/modules/own", b"", 0o40755), ("bin/q3disk", (parts / "q3disk").read_bytes(), 0o100755), ("etc/q3disk.map", text, 0o100644),
                  ("etc/q3boot.sha", hashlib.sha256(stock).hexdigest().encode() + b"\n", 0o100644), ("etc/q3disk.place", b"%d %d\n" % userdata, 0o100644),
                  ("etc/q3boot.place", b"%s %s %d %d\n" % (place[0].encode(), place[1].encode(), *boot), 0o100644),
                  ("etc/q3files.tgz", small_files(base, parts), 0o100644)]
        with tarfile.open(parts / "ufs.tar") as archive:
            for item in archive:
                if item.isfile():
                    name, data = pathlib.PurePosixPath(item.name).name, archive.extractfile(item).read()
                    extra.append((f"lib/modules/own/{name}", storage.driver(data, found, userdata, boot) if name == "ufs_qcom.ko" else data, 0o100644))
        made, _ = image.build(parts / "Image", parts / "modules.tar.gz", extra, parts / "q2gl.tar.gz")
    finally:
        image.desktop, image.HERE, image.STEAMOS = old
    return storage.start_image(made, stock)


def sound_drivers(modules):
    """The sound drivers in the order they have to be loaded: [(name, data)]"""
    base = lambda path: path.rsplit("/", 1)[-1]
    with tarfile.open(modules) as archive:
        items = {base(item.name): item for item in archive if item.isfile()}
        needs = {}
        for line in archive.extractfile(items["modules.dep"]).read().decode().splitlines():
            name, others = line.split(":")
            needs[base(name)] = [base(other) for other in others.split()]
        order = []

        def add(name):
            if name not in order:
                for other in reversed(needs.get(name, [])):
                    add(other)
                if name not in order:
                    order.append(name)
        for name in SOUND:
            add(name + ".ko")
        return [(name, archive.extractfile(items[name]).read()) for name in order]


def payload(out, parts, sound, stock, version):
    """Everything of ours, and of this headset's Quest OS, that goes onto SteamOS's disk (the tracking files go there as their own archive)."""
    with tarfile.open(out, "w", format=tarfile.GNU_FORMAT) as archive:
        folders = set()

        def put(name, data, mode=0o644, link=None):
            for depth in range(1, name.count("/") + 1):
                folder = "/".join(name.split("/")[:depth])
                if folder not in folders and folder not in ("etc", "opt", "usr", "usr/bin", "var", "var/lib"):
                    folders.add(folder)
                    item = tarfile.TarInfo(folder)
                    item.type, item.mode = tarfile.DIRTYPE, 0o755
                    archive.addfile(item)
            item = tarfile.TarInfo(name)
            item.mode = mode
            if link:
                item.type, item.linkname = tarfile.SYMTYPE, link
                archive.addfile(item)
            else:
                item.size = len(data)
                archive.addfile(item, io.BytesIO(data))
        for name, data, mode in our_files():
            put(name, data, mode)
        for name in SERVICES:
            put(f"etc/systemd/system/multi-user.target.wants/{name}.service", b"", link=f"../{name}.service")
        for name, text in SETTINGS.items():
            put(name, text.encode())
        drivers = sound_drivers(parts / "modules.tar.gz")
        for name, data in drivers:
            put(f"opt/q3sound/modules/{name}", data)
        put("opt/q3sound/modules/order", "".join(name + "\n" for name, _ in drivers).encode())
        files = sound / "files"
        for path in sorted(files.rglob("*")):
            if path.is_file():
                name = path.relative_to(files).as_posix()
                put(f"opt/q3sound/android/{name}", path.read_bytes(), 0o755 if "/bin/" in name else 0o644)
        put("opt/q3sound/android/system/bin/linker64", (files / "apex/com.android.runtime/bin/linker64").read_bytes(), 0o755)
        put("opt/q3sound/android/vendor/bin/q3stone", (parts / "q3stone").read_bytes(), 0o755)
        for path in sorted((sound / "firmware").iterdir()):
            put(f"opt/q3sound/firmware/{path.name}", path.read_bytes())
        put("opt/q3s/tracking.version", version.encode())
        put("var/lib/quest3/questos-boot.img", stock, 0o600)
    return out

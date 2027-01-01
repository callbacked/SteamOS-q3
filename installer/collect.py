"""Copies what SteamOS needs from the headset's own Quest OS into work/. Only reads on the headset. The files belong to Meta and Qualcomm: never share them."""
import json
import re
import shlex
import struct
import subprocess
import sys


DIRECT = False      # adb itself is root (a debuggable Quest OS): there is no su, and none is needed


def root(line):
    return line if DIRECT else "su -c " + shlex.quote(line)


def as_root(base):
    """The base project's own collectors, but every reading command runs as root: newer Quest OS builds hide the files from adb."""
    sys.path[:0] = [str(base / "quest3"), str(base / "quest3s")]
    import firmware
    import probe
    import tracking
    ask, run = probe.ask, subprocess.run

    def asked(program, *words, seconds=45):
        return ask(program, *words[:-1], root(words[-1]), seconds=seconds) if "shell" in words else ask(program, *words, seconds=seconds)

    def ran(words, **more):
        return run([*words[:-1], root(words[-1])] if "exec-out" in words else words, **more)
    probe.ask = asked
    for module in (firmware, tracking):
        module.subprocess = type("Subprocess", (), {"run": staticmethod(ran), "TimeoutExpired": subprocess.TimeoutExpired})
    return firmware, tracking


def word(data, address):
    start, size, count = struct.unpack_from("<Q", data, 32)[0], *struct.unpack_from("<HH", data, 54)
    for number in range(count):
        part = struct.unpack_from("<IIQQQQQQ", data, start + number * size)
        if part[0] == 1 and part[3] <= address < part[3] + part[5]:
            return struct.unpack_from("<I", data, address - part[3] + part[2])[0]
    return None


def matches(files):
    """The tracking helper changes Meta's programs in memory at fixed places. Is this a Quest OS build where they are right? Returns what is wrong."""
    find = lambda name: next((path for path in sorted(files.rglob(name)) if path.is_file()), None)
    wrong = []
    for name, places in (("libtrackingengines.so", {0xa61d30: 0xd63f0100, 0xa61d34: 0x360010a0}), ("libsyncboss.so", {0x57dfc: 0x97ff0ec7, 0x57e00: 0x37000080})):
        path = find(name)
        data = path.read_bytes() if path else b""
        if not data or any(word(data, address) != value for address, value in places.items()):
            wrong.append(name)
    path = find("libripcclient.oculus.so")
    if not path or path.read_bytes().count(bytes.fromhex("9c7e089b")) != 1:
        wrong.append("libripcclient.oculus.so")
    return wrong


VENDOR = ["/vendor/lib64", "/vendor/lib64/hw", "/apex/com.android.vndk.v34/lib64", "/system/lib64", "/apex/com.android.runtime/lib64/bionic",
          "/apex/com.android.runtime/lib64", "/system_ext/lib64"]
SYSTEM = ["/system/lib64", "/apex/com.android.runtime/lib64/bionic", "/apex/com.android.runtime/lib64", "/apex/com.android.vndk.v34/lib64", "/vendor/lib64"]
PROGRAMS = ["/vendor/bin/pd-mapper", "/vendor/bin/audioadsprpcd",
            *(f"/vendor/lib64/{name}.so" for name in ("libagm", "libadsprpc", "libadsp_default_listener", "liblog", "libar-pal"))]
SINGLE = ["/system/bin/tinymix", "/apex/com.android.runtime/bin/linker64", "/system/bin/linker64", "/system/bin/sh", "/system/etc/ld.config.txt", "/vendor/etc/group", "/vendor/etc/passwd"]
TREES = ("/vendor/etc/acdbdata/", "/vendor/dsp/adsp/", "/vendor/lib/rfsa/adsp/xra")
NAMES = re.compile(r"/vendor/etc/(audio.*\.(xml|conf)|backend_conf\.xml|card-defs\.xml|mixer_paths.*|resourcemanager.*|usecaseKv.*)")
ADSP = re.compile(r"adsp\.(mdt|b\d\d)|adsp[a-z]+\.jsn")


def sound(tracking, adb, serial, target):
    """Meta's sound programs with everything they load, and the audio processor's files."""
    tracking.TARGET = target
    headset = tracking.Headset(adb, serial)
    headset.look()
    files, nothing, seen = headset.files, re.compile(r"$^"), set()

    def there(name, folders):
        return next((f"{folder}/{name}" for folder in folders if f"{folder}/{name}" in files), None)

    def closure(start, folders):
        todo = [start]
        while todo:
            path = todo.pop()
            if not path or path in seen or path not in files:
                continue
            seen.add(path)
            real, data = headset.take(path, nothing)
            if real:
                todo += [there(name, folders) for name in tracking.needed(data)]
    for path in PROGRAMS:
        closure(path, VENDOR)
    for path in SINGLE + [there(name, SYSTEM) for name in ("liblog.so", "libm.so", "libdl.so", "libc.so")]:
        closure(path, SYSTEM)
    for path in list(files):
        if path.startswith(TREES) or NAMES.fullmatch(path):
            headset.take(path, nothing)
    count = 0
    for name in headset.shell("ls /vendor/firmware").split():
        if ADSP.fullmatch(name):
            size = headset.shell(f"stat -L -c %s /vendor/firmware/{name}").strip()
            count += bool(size.isdigit() and headset.fetch(f"/vendor/firmware/{name}", target / "firmware" / name, int(size)))
    missing = [path for path in (*PROGRAMS[:2], *SINGLE[:2]) if path not in headset.taken]
    return missing + ([] if count >= 40 else ["the audio processor's files"]), headset.problems


def collect(base, adb, serial, target, direct=False):
    global DIRECT
    DIRECT = bool(direct)
    firmware, tracking = as_root(base)
    for step in (firmware.main, tracking.main):
        problem = step()
        if problem:
            raise SystemExit(problem)
    wrong = matches(tracking.TARGET / "files")
    if wrong:
        raise SystemExit(f"Meta changed {', '.join(wrong)} in this Quest OS build. Head tracking would not work, so the installer stops here. Nothing was changed on the headset.")
    archive, version = tracking.archive()
    if not archive:
        raise SystemExit(version)
    print("Copying the sound files ...")
    missing, problems = sound(tracking, adb, serial, target / "sound")
    if missing:
        raise SystemExit(f"Not found on this headset: {', '.join(missing)}")
    (target / "collected.json").write_text(json.dumps({"tracking": str(archive), "version": version, "not copied": problems}, indent=1), encoding="utf-8")

"""SteamOS next to Quest OS on a Quest 3. Read DISCLAIMER.md and docs/INSTALL.md first.

  python installer/setup.py check      looks at the headset, changes nothing
  python installer/setup.py prepare    downloads SteamOS from Valve and copies what it needs from your headset to this PC
  python installer/setup.py install    reserves the space in Quest OS and puts SteamOS into it. The startup is not changed yet
  python installer/setup.py try        starts SteamOS once from the PC, only from memory
  python installer/setup.py enable     lets the SteamOS app in Quest OS switch by itself (after "try" worked)
  python installer/setup.py start      starts SteamOS from this PC, from memory: the startup partition is not written (after "try" worked)
  python installer/setup.py terminal   SteamOS's terminal on this PC, over the cable: for Wi-Fi when the desktop's window stays black
  python installer/setup.py view       shows what you see in the headset in a window on this PC, in SteamOS and Quest OS
  python installer/setup.py update     gets the newest version from GitHub and puts it onto the headset. Games, sign-in and settings stay
  python installer/setup.py undo       puts the start from before the last update back
  python installer/setup.py rescue     gets Quest OS back when the headset does not start any more
  python installer/setup.py remove     deletes SteamOS and gives the space back to Quest OS
"""
import argparse
import hashlib
import json
import pathlib
import re
import shlex
import shutil
import struct
import subprocess
import sys
import time
import urllib.request
import zipfile

import build
import collect
import online
import storage
import terminal

REPO = pathlib.Path(__file__).resolve().parent.parent
WORK = REPO / "work"
VERSION = (REPO / "VERSION").read_text().strip()
BASE_URL, BASE_COMMIT = "https://github.com/jrvr-cs/quest3-steamos", "3b9f4b8b139deb9b3a53ba91512f8993ab69ad9c"
VALVE = "https://steamdeck-images.steamos.cloud/vr"
BUNDLE = f"{VALVE}/20261217.6101148/deckard-20261217.6101148-0.5.12.raucb"
STORES = [f"{VALVE}/20261217.6101148/deckard-20261217.6101148-0.5.12.castr", f"{VALVE}/chunks.castr"]
ROOTFS = "f03ef918f226eb76ad99222542c5321daeceb7dc01e397ed92b0aa97801d3503"
OLD_DISK = "f03ef918f226eb76 53460a65"   # what versions 0.1 to 0.5 put onto the disk, they did not write it down
PARTS = "Image modules.tar.gz q2gl.tar.gz ufs.tar q3disk q3setup picture q3stone SteamOS.apk".split()
BUILDS = {"53145330037100520", "53145330044500520", "53145330047400520"}
# Quest OS's startup partition in each half of the storage: (partition, first sector, sectors), as on the tested headsets
SLOTS = {"_a": ("sde9", 171056, 196608), "_b": ("sde30", 1000784, 196608)}
LINUX = "steamos-q3-linux"          # the Docker image that runs our Linux scripts on a Mac
H = "/data/steamos"
U = "/dev/block/by-name/userdata"


def marked(slot):
    """This half's startup partition in the headset's partition table: at its place, started well, not marked as broken."""
    _, first, count = SLOTS[slot]
    place = struct.pack("<QQ", first // 8, (first + count) // 8 - 1).hex()
    return re.compile(rf".{{64}}{place}.{{12}}[4-7].{{3}}{f'boot{slot}'.encode('utf-16-le').hex()}00000000.*")
AGREE = "I have read the disclaimer"
FLASH = "switch the startup"


def stop(text):
    raise SystemExit(f"\nSTOPPED: {text}")


def judge(facts, size=None):
    """What speaks against this headset: a list, empty when it is fine. facts: the output of questos/headset.sh facts."""
    f = {line.split(" ", 1)[0]: line.split(" ", 1)[1].split() if " " in line else [] for line in facts.splitlines() if line.strip()}
    problems = []

    def need(right, text):
        if not right:
            problems.append(text)
    try:
        need("OK" in f, "the headset did not answer completely")
        need(f["device"] == ["eureka"], f"this is '{' '.join(f['device'])}', not a Quest 3")
        need(f["build"][0] in BUILDS, f"Quest OS build {f['build'][0]} was never tested. Known: {', '.join(sorted(BUILDS))}")
        need(f["state"] == ["orange", "0"], "the bootloader is not unlocked")
        slot = " ".join(f["slot"])
        need(slot in SLOTS, f"Quest OS runs from slot '{slot}', this only knows {' and '.join(sorted(SLOTS))}")
        need(slot not in SLOTS or f["boot"] == [*map(str, SLOTS[slot])], f"the startup partition is not where it is on the tested headsets: {' '.join(f['boot'])}")
        need(f["userdata"][0] == "sda11" and int(f["userdata"][1]) % 8 == 0 and int(f["userdata"][2]) > 0, f"the storage is laid out differently: {' '.join(f['userdata'])}")
        need(f["lun"][0].endswith(":4") and f["lun"][1].endswith(":0"), f"the storage is numbered differently: {' '.join(f['lun'])}")
        need(f["blocks"] == ["4096", "4096"], "the storage has another block size")
        need(f["data"] == ["ext4"], f"Quest OS's data is {' '.join(f['data'])}, only ext4 works")
        need(slot not in SLOTS or marked(slot).fullmatch(f["mark"][0]), "the startup is not marked as good yet. Leave the headset on for some minutes and try again")
        need(f["ours"] == ["0"], "the startup partition holds SteamOS's start. Run the rescue first")
        need(int(f["battery"][0]) >= 50, f"the battery is at {f['battery'][0]} %, charge it to 50 % first")
        need(int(f["battery"][1]) <= 420, "the headset is too warm, let it cool down")
        if size:
            need(f["there"] == ["no"], f"{H} exists already. Run remove first")
            need(int(f["free"][0]) * 1024 > size + 12 * 10**9, f"{int(f['free'][0]) // 10**6} GB are free, {size // 10**9 + 12} GB are needed")
    except (KeyError, IndexError, ValueError) as missing:
        problems.append(f"the headset did not say everything ({missing})")
    return problems


class Headset:
    def __init__(self):
        self.adb, self.fastboot = shutil.which("adb"), shutil.which("fastboot")
        if not self.adb or not self.fastboot:
            stop("adb and fastboot were not found. Install Android's platform tools and put them into PATH.")
        self.direct = None

    def as_root(self, line):
        """The command line for a root shell: through Magisk's su, or as it is where adb itself is root (a debuggable Quest OS, no su there)."""
        if self.direct is None:
            # without stdin: adb would take what the user types next, or what a script sends for the questions
            said = subprocess.run([self.adb, "-s", self.serial, "shell", "id -u"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30).stdout
            self.direct = said.strip() == "0"
        return line if self.direct else "su -c " + shlex.quote(line)

    def devices(self, program):
        said = subprocess.run([program, "devices"], capture_output=True, text=True, timeout=30).stdout
        return [line.split()[0] for line in said.splitlines() if len(line.split()) == 2 and line.split()[1] in ("device", "fastboot")]

    def one(self):
        found = self.devices(self.adb)
        if len(found) != 1:
            stop(f"{len(found)} headsets in Quest OS, exactly one is needed (USB debugging on, allowed in the headset).")
        self.serial = found[0]
        if "uid=0" not in self.root("id"):
            stop("No root. Magisk has to be installed, and 'Shell' has to be allowed in it. (Or adb itself has to be root.)")
        return self

    def root(self, line, seconds=60, data=None):
        words = [self.adb, "-s", self.serial, "exec-in" if data else "shell", self.as_root(line)]
        given = {"input": data} if isinstance(data, bytes) else {"stdin": data or subprocess.DEVNULL}
        done = subprocess.run(words, **given, capture_output=True, timeout=seconds)
        return self.hide((done.stdout + done.stderr).decode("utf-8", "replace").replace("\r", ""))

    def hide(self, text):
        """Messages end up in bug reports: without the headset's serial number."""
        return text.replace(self.serial, "(serial)")

    def pull(self, source, target):
        with open(target, "wb") as file:
            subprocess.run([self.adb, "-s", self.serial, "exec-out", self.as_root(f"cat {source}")], stdin=subprocess.DEVNULL, stdout=file, timeout=300, check=True)

    def checksum(self, path):
        return self.root(f"sha256sum < {path}", 300)[:64]

    def send(self, source, target, mode="600"):
        """adb can return before everything has arrived: only a right checksum counts."""
        want = hashlib.sha256(source.read_bytes()).hexdigest()
        for _ in range(3):
            with open(source, "rb") as file:
                self.root(f"cat > {target}.new", 600, file)
            for _ in range(20):
                if self.checksum(f"{target}.new") == want:
                    # a copy, not mv: the program that received the file can still have it open, then it cannot be run ("Text file busy")
                    self.root(f"rm -f {target}; cp {target}.new {target} && rm -f {target}.new; chmod {mode} {target}; sync", 300)
                    if self.checksum(target) == want:
                        return
                time.sleep(1)
        stop(f"{source.name} did not arrive whole.")

    def write(self, stream):
        """SteamOS's disk in small portions, each confirmed by the headset. adb takes in everything at once and runs out of memory with the whole.
        A portion can be sent again: it only ever writes the same bytes to the same places."""
        whole, sent = stream.stat().st_size, 0
        with open(stream, "rb") as file:
            for portion, count in storage.portions(file):
                said = ""
                for _ in range(4):
                    self.root(f"rm -f {H}/written.txt")
                    self.root(f"{H}/q3setup write {H}/disk.map {H}/disk.img {U} > {H}/written.new 2>&1; mv {H}/written.new {H}/written.txt", 600, portion)
                    for _ in range(60):   # adb can return before the headset is done
                        said = self.root(f"cat {H}/written.txt 2>/dev/null").strip()
                        if said:
                            break
                        time.sleep(0.5)
                    if said == f"OK {count} bytes":
                        break
                    time.sleep(3)
                else:
                    stop(f"SteamOS did not arrive: {said or 'no answer'}. Run remove, then install again.")
                sent += len(portion)
                print(f"\r  {min(100, 100 * sent // whole)} %", end="", flush=True)
        print()

    def step(self, name, *words, seconds=60):
        """One step of questos/headset.sh. Returns its answer, stops at everything but OK."""
        script = build.plain(REPO / "questos" / "headset.sh").decode()
        done = subprocess.run([self.adb, "-s", self.serial, "shell", self.as_root(" ".join(["sh -s", name, *map(str, words)]))], input=script.encode(), capture_output=True, timeout=seconds)
        said = self.hide(done.stdout.decode("utf-8", "replace").replace("\r", ""))
        if not re.search(r"^OK", said, re.M):
            stop(f"{said.strip() or self.hide(done.stderr.decode('utf-8', 'replace').strip()) or 'no answer'}")
        return said


def linux(script, *words, seconds=3600):
    """Runs one of our scripts as root in Linux: in WSL on Windows, in a Docker container on a Mac, with sudo elsewhere."""
    place = lambda path: subprocess.run(["wsl", "-u", "root", "--", "wslpath", "-a", str(path).replace("\\", "/")], capture_output=True, text=True, check=True).stdout.strip() if sys.platform == "win32" else str(path)
    front = ["wsl", "-u", "root", "--"] if sys.platform == "win32" else ["sudo"]
    if sys.platform == "darwin":
        if not shutil.which("docker"):
            stop("a Mac needs Docker for the Linux steps (Docker Desktop or OrbStack).")
        if subprocess.run(["docker", "image", "inspect", LINUX], capture_output=True).returncode:
            subprocess.run(["docker", "build", "-q", "-t", LINUX, "-f", str(REPO / "installer" / "Dockerfile"), str(REPO / "installer")], check=True)
        # this repository at the same path, so the scripts find their files. /dev: the loop device the script makes has to show up inside
        front = ["docker", "run", "--rm", "--privileged", "-v", "/dev:/dev", "-v", f"{REPO}:{REPO}", LINUX]
    words = [place(word) if isinstance(word, pathlib.Path) else word for word in words]
    if subprocess.run([*front, "bash", place(script), *words], timeout=seconds).returncode:
        stop(f"{script.name} did not finish.")


def ask(phrase):
    print(f'\nType "{phrase}" to go on, anything else stops.')
    try:
        said = input("> ").strip()
    except EOFError:
        said = ""
    if said != phrase:
        stop("nothing was changed.")


def state(**new):
    path = WORK / "state.json"
    now = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    if new:
        now |= new
        path.write_text(json.dumps(now, indent=1), encoding="utf-8")
    return now


def looked(headset, size=None):
    facts = headset.step("facts")
    problems = judge(facts, size)
    if problems:
        stop("this headset is not ready:\n  - " + "\n  - ".join(problems))
    return {line.split()[0]: line.split()[1:] for line in facts.splitlines() if line.strip()}


def new_files(patch):
    """The files a patch makes: left over from an older one they would stop it."""
    lines = patch.splitlines()
    return [line.split(" b/", 1)[1] for line, after in zip(lines, lines[1:]) if line.startswith("diff --git a/") and after.startswith("new file mode")]


def base():
    """The project this builds on, at the commit it was tested with, with our changes."""
    folder, ready, patch = WORK / "base", WORK / "base" / ".ready", (REPO / "patches" / "base.patch").read_bytes().replace(b"\r\n", b"\n")
    wanted = f"{BASE_COMMIT} {hashlib.sha256(patch).hexdigest()}"   # with the patch: an older version of this installer may have left its own here
    if not ready.is_file() or ready.read_text().strip() != wanted:
        git = lambda *words: subprocess.run(["git", "-C", str(folder), "-c", "core.autocrlf=false", *words], check=True)
        if not (folder / ".git").is_dir():
            subprocess.run(["git", "clone", "-q", "-c", "core.autocrlf=false", BASE_URL, str(folder)], check=True)
        git("checkout", "-q", "-f", BASE_COMMIT)
        for name in new_files(patch.decode("utf-8", "replace")):
            (folder / name).unlink(missing_ok=True)
        git("apply", "--whitespace=nowarn", str(REPO / "patches" / "base.patch"))
        ready.write_text(wanted)
    return folder


def parts():
    folder, known = WORK / "parts", {line.split()[1]: line.split()[0] for line in (REPO / "installer" / "parts.sha256").read_text().splitlines()}
    for name in PARTS:
        path = folder / name
        if not path.is_file():
            stop(f"{path} is missing. Unpack the parts of this version's release into {folder}, or build them: docs/BUILDING.md.")
        if hashlib.sha256(path.read_bytes()).hexdigest() != known.get(name):
            stop(f"{path} is not the file this version was tested with. If you built it yourself, put its checksum into installer/parts.sha256.")
    return folder


def disk_id():
    """What an update cannot change: Valve's SteamOS and the drivers on its disk. Another one needs a new installation."""
    known = {line.split()[1]: line.split()[0] for line in (REPO / "installer" / "parts.sha256").read_text().splitlines()}
    return f"{ROOTFS[:16]} {known['modules.tar.gz'][:8]}"


def tools(headset, have):
    """The two programs that check SteamOS's space: an older version's, or missing."""
    for name in ("q3setup", "q3disk"):
        if headset.checksum(f"{H}/{name}") != hashlib.sha256((have / name).read_bytes()).hexdigest():
            headset.send(have / name, f"{H}/{name}", "700")


def give(headset, have, *more):
    """The start's files go into the headset, each checked. The start image comes last: until then the old one works."""
    switch = WORK / "switch.sh"
    switch.write_bytes(build.plain(REPO / "questos" / "switch.sh"))
    (WORK / "disk.id").write_text(disk_id() + "\n", newline="\n")
    for source, target, mode in ((switch, "switch.sh", "700"), (WORK / "disk.id", "disk.id", "600"), (WORK / "slot", "slot", "600"), *more, (WORK / "start.img", "start.img", "600"), (WORK / "start.sha", "start.sha", "600")):
        headset.send(source, f"{H}/{target}", mode)
    headset.step("finish", seconds=300)
    subprocess.run([headset.adb, "-s", headset.serial, "install", "-r", str(have / "SteamOS.apk")], check=True)
    headset.send(REPO / "VERSION", f"{H}/version")   # last: without it "update" goes on where it was interrupted


def start_files(have, stock, found, facts):
    image, slot = WORK / "start.img", facts["slot"][0]
    part, first, count = SLOTS[slot]
    image.write_bytes(build.start_image(base(), have, stock, found, (int(facts["userdata"][1]), int(facts["userdata"][2])), (first, count), (part, f"boot{slot}")))
    (WORK / "slot").write_text(slot + "\n", newline="\n")
    (WORK / "start.sha").write_text(hashlib.sha256(image.read_bytes()).hexdigest() + "\n", newline="\n")


def check(_):
    headset = Headset().one()
    facts = looked(headset)
    print(f"This headset is ready. {int(facts['free'][0]) // 10**6} GB free, battery {facts['battery'][0]} %.")


def prepare(_):
    WORK.mkdir(exist_ok=True)
    headset = Headset().one()
    looked(headset)
    parts()
    folder = base()
    rootfs = WORK / "rootfs.img"
    if state().get("rootfs") != ROOTFS:
        print("Downloading SteamOS 0.5.12 from Valve (10 GB on this PC) ...")
        bundle = WORK / "bundle.raucb"
        urllib.request.urlretrieve(BUNDLE, bundle)
        linux(REPO / "installer" / "bundle.sh", bundle, WORK)
        subprocess.run([sys.executable, str(folder / "steamos-install" / "steamos_fetch.py"), "--caibx", str(WORK / "rootfs.img.caibx"), "--out", str(rootfs), "--raw", "--sha256", ROOTFS,
                        *(word for store in STORES for word in ("--store", store))], check=True)
        state(rootfs=ROOTFS)
    print("Copying what SteamOS needs from your headset (this only reads) ...")
    collect.collect(folder, headset.adb, headset.serial, WORK, headset.direct)
    state(serial=hashlib.sha256(headset.serial.encode()).hexdigest())
    print("Prepared. Next: install")


def same(headset):
    if state().get("serial") != hashlib.sha256(headset.serial.encode()).hexdigest():
        stop("these files were prepared for another headset. Every headset needs its own: run prepare.")


def install(options):
    size = options.size * 10**9 // (1 << 20) * (1 << 20)
    headset = Headset().one()
    same(headset)
    facts = looked(headset, size)
    print((REPO / "DISCLAIMER.md").read_text(encoding="utf-8"))
    print(f"\nThis reserves {options.size} GB inside Quest OS and puts SteamOS there. The startup is not changed in this step.")
    ask(AGREE)
    # 1. Quest OS's own startup, saved twice and compared
    backup, boot = WORK / "backup", f"boot{facts['slot'][0]}"
    backup.mkdir(exist_ok=True)
    stock = backup / f"{boot}.img"
    if stock.is_file() and hashlib.sha256(stock.read_bytes()).hexdigest() != facts["boot_sum"][0]:
        stock.rename(backup / time.strftime(f"{boot}-%Y%m%d-%H%M%S.img"))
    headset.pull(f"/dev/block/by-name/{boot}", stock)
    if hashlib.sha256(stock.read_bytes()).hexdigest() != facts["boot_sum"][0]:
        stop(f"the copy of {boot} is not the same as in the headset.")
    (backup / f"{boot}.sha256").write_text(facts["boot_sum"][0] + "\n", newline="\n")
    state(slot=facts["slot"][0])
    print(f"Quest OS's startup is saved: {stock}. Keep a copy of it somewhere else too.")
    # 2. SteamOS's disk on this PC
    have = parts()
    collected = json.loads((WORK / "collected.json").read_text(encoding="utf-8"))
    build.payload(WORK / "payload.tar", have, WORK / "sound", stock.read_bytes(), collected["version"])
    linux(REPO / "installer" / "disk.sh", WORK / "rootfs.img", WORK / "payload.tar", pathlib.Path(collected["tracking"]), WORK / "disk.stream")
    # 3. the space in the headset
    headset.root(f"mkdir -m 700 {H}")
    for name in ("q3setup", "q3disk"):
        headset.send(have / name, f"{H}/{name}", "700")
    try:
        print(headset.step("reserve", size, seconds=300).strip())
    except SystemExit:
        headset.step("remove", seconds=300)   # nothing of SteamOS is there yet: the next try can start from the beginning
        raise
    found = storage.pieces(headset.root(f"cat {H}/disk.map"), int(facts["userdata"][2]))
    if sum(length for _, length in found) * 512 != size or storage.room(found) < 20 << 30:
        stop("the reserved file is not as big as it should be. Run remove.")
    (WORK / "disk.map").write_text("".join(f"{start} {length}\n" for start, length in found), newline="\n")
    # 4. SteamOS goes in, and is read back
    print("Sending SteamOS, this takes some minutes ...")
    headset.write(WORK / "disk.stream")
    print("Comparing it ...")
    headset.send(pathlib.Path(f"{WORK / 'disk.stream'}.ranges"), f"{H}/disk.ranges")
    want = pathlib.Path(f"{WORK / 'disk.stream'}.sha256").read_text().split()[0]
    got = headset.root(f"echo 3 > /proc/sys/vm/drop_caches; {H}/q3setup read {H}/disk.map {H}/disk.img {U} {H}/disk.ranges | sha256sum", 1800)[:64]
    if got != want:
        stop("SteamOS in the headset is not the same as on this PC. Run remove, then install again.")
    # 5. the start image, the app and the last checks
    start_files(have, stock.read_bytes(), found, facts)
    give(headset, have, (stock, "questos.img", "600"), (backup / f"{boot}.sha256", "questos.sha", "600"))
    state(installed=True, tried=False)
    print("SteamOS is in the headset. Next: try")


def installed(headset):
    """SteamOS is there and can be started: what Quest OS says about this headset."""
    facts = looked(headset)
    if facts["there"] != ["yes"]:
        stop("SteamOS is not on this headset. Run prepare and install.")
    said = headset.root(f"sh {H}/switch.sh check", 120)
    if "OK " not in said:
        stop(said.strip() + "\nWas an update interrupted? Then run undo, and update again.")
    return facts


def renew():
    """This program's own files from the newest release. True: they were replaced, the new program has to go on."""
    print(f"This installer: {VERSION}")
    try:
        release = online.newest()
    except (OSError, ValueError, KeyError) as problem:
        print(f"GitHub could not be asked ({problem}). Going on with {VERSION}.")
        return False
    print(f"Newest on GitHub: {release['version']}")
    if online.number(release["version"]) <= online.number(VERSION):
        return False
    name = f"SteamOS-q3-update-{release['version']}.zip"
    if name not in release["files"]:
        stop(f"{release['version']} has no file for updates, see its notes: https://github.com/GreenSurge/SteamOS-q3/releases")
    print(f"\n{release['notes'].strip()}\n\nThis downloads {release['files'][name][2] // 1024} KB and replaces this installer's files. Your copies are kept in {WORK}.")
    ask("download")
    new = online.unpack(online.download(release["files"][name], WORK / name), WORK / "new")
    count = online.replace(new, REPO, WORK / f"installer-{VERSION}")
    shutil.rmtree(new)
    print(f"{count} files of the installer are new.\n")
    return True


def parts_for(version):
    """The parts are big and seldom change: only downloaded when one is missing or another one is needed."""
    folder, known = WORK / "parts", {line.split()[1]: line.split()[0] for line in (REPO / "installer" / "parts.sha256").read_text().splitlines()}
    right = lambda name: (folder / name).is_file() and hashlib.sha256((folder / name).read_bytes()).hexdigest() == known[name]
    if not all(right(name) for name in PARTS):
        release, name = online.newest(), f"SteamOS-q3-parts-{version}.zip"
        if release["version"] != version or name not in release["files"]:
            return parts()   # says what is missing
        print(f"Downloading this version's parts ({release['files'][name][2] >> 20} MB) ...")
        folder.mkdir(exist_ok=True)
        with zipfile.ZipFile(online.download(release["files"][name], WORK / name)) as packed:
            for part in PARTS:
                (folder / part).write_bytes(packed.read(part))
    return parts()


def update(options):
    WORK.mkdir(exist_ok=True)
    if not options.here and renew():
        raise SystemExit(subprocess.run([sys.executable, str(REPO / "installer" / "setup.py"), "update", "--here"]).returncode)
    headset = Headset().one()
    if looked(headset)["there"] != ["yes"]:
        stop("SteamOS is not on this headset. Run prepare and install.")
    there_version = headset.root(f"cat {H}/version 2>/dev/null").strip()
    print(f"On the headset: {there_version or '0.5 or older'}. This installer: {VERSION}")
    there = headset.root(f"cat {H}/disk.id 2>/dev/null").strip() or OLD_DISK
    if there != disk_id():
        stop("this version brings another SteamOS or other drivers, an update cannot change those. It needs a new installation: remove (this deletes games and saves), prepare, install.")
    have, folder = parts_for(VERSION), base()
    tools(headset, have)
    facts = installed(headset)
    if state().get("serial") != hashlib.sha256(headset.serial.encode()).hexdigest() or not (WORK / "collected.json").is_file() or not (folder / "quest3" / "firmware").is_dir():
        print("Copying what SteamOS's start needs from your headset (this only reads) ...")
        collect.collect(folder, headset.adb, headset.serial, WORK, headset.direct)
        state(serial=hashlib.sha256(headset.serial.encode()).hexdigest())
    backup, boot = WORK / "backup", f"boot{facts['slot'][0]}"
    backup.mkdir(exist_ok=True)
    stock = backup / f"{boot}.img"
    if not stock.is_file() or hashlib.sha256(stock.read_bytes()).hexdigest() != facts["boot_sum"][0]:
        if stock.is_file():
            stock.rename(backup / time.strftime(f"{boot}-%Y%m%d-%H%M%S.img"))
        headset.pull(f"{H}/questos.img", stock)
        if hashlib.sha256(stock.read_bytes()).hexdigest() != facts["boot_sum"][0]:
            stop(f"the copy of {boot} is not the same as in the headset.")
        (backup / f"{boot}.sha256").write_text(facts["boot_sum"][0] + "\n", newline="\n")
    state(slot=facts["slot"][0])
    found = storage.pieces(headset.root(f"cat {H}/disk.map"), int(facts["userdata"][2]))
    start_files(have, stock.read_bytes(), found, facts)
    same_start = headset.root(f"cat {H}/start.sha").strip() == (WORK / "start.sha").read_text().strip()
    if same_start and there_version == VERSION:
        state(installed=True)
        print("This headset has this version already.")
        return
    print("\nThis replaces SteamOS's start in Quest OS's storage. The next start of SteamOS then replaces our small files on its disk.\n"
          "Games, saves, the Steam sign-in and Wi-Fi stay. The old start is kept (undo). The app is switched off until the new start has worked once.")
    ask("update")
    if not same_start:   # else an update was interrupted, and the start before it is kept already
        headset.step("keep", seconds=300)
    state(installed=True, tried=False)
    give(headset, have)
    print("Updated. Next: try, then enable")


def undo(_):
    headset = Headset().one()
    looked(headset)   # without "switch.sh check": this is also the way out when an update was interrupted
    print("This puts the start from before the last update back. The small files on SteamOS's disk: run q3undo in SteamOS's terminal first.")
    ask("undo")
    headset.step("unkeep", seconds=300)
    WORK.mkdir(exist_ok=True)
    headset.pull(f"{H}/start.img", WORK / "start.img")
    if hashlib.sha256((WORK / "start.img").read_bytes()).hexdigest() != headset.root(f"cat {H}/start.sha").strip():
        stop("the start on this PC is not the same as in the headset. Run undo's next step, try, only after this works.")
    state(installed=True, tried=False, serial=hashlib.sha256(headset.serial.encode()).hexdigest())
    print("The old start is back. Next: try, then enable")


def bootloader(headset):
    for _ in range(60):
        found = headset.devices(headset.fastboot)
        if len(found) == 1:
            said = {}
            for name in ("product", "unlocked"):
                done = subprocess.run([headset.fastboot, "-s", found[0], "getvar", name], capture_output=True, text=True, timeout=30)
                said[name] = (re.search(rf"^(?:\(bootloader\) )?{name}: *(\S+)", done.stdout + done.stderr, re.M) or [0, ""])[1]
            if said != {"product": "eureka", "unlocked": "yes"}:
                stop(f"the bootloader says {said}, this is not an unlocked Quest 3.")
            return found[0]
        time.sleep(2)
    stop("the headset did not show up in its bootloader.")


def memory_start(headset, image):
    """fastboot boot: the image only goes into memory. This program knows no other fastboot command that sends something."""
    serial = bootloader(headset)
    if subprocess.run([headset.fastboot, "-s", serial, "boot", str(image)], timeout=180).returncode:
        stop("the bootloader did not start it. Nothing was written.")


def desktop():
    """SteamOS's desktop in a window on this PC, over the cable: for typing the Wi-Fi password and Steam's sign-in."""
    if subprocess.run([sys.executable, "-c", "import PIL.ImageTk, tkinter"], capture_output=True).returncode:
        print("No window with SteamOS's desktop on this PC: it needs Pillow and tkinter (python -m pip install pillow).")
        return None
    return subprocess.Popen([sys.executable, str(REPO / "installer" / "desktop.py"), str(base())], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def connected(seconds=180):
    """Waits for SteamOS's desktop. The window needs the cable's network, and some PCs block that."""
    end = time.time() + seconds
    while time.time() < end:
        if terminal.desktop_answers():
            return True
        time.sleep(3)
    print("\nThe window does not reach the headset, it will stay black. Often a VPN or a firewall blocks the headset's network adapter, or it is switched off.\n"
          "You do not need it: open a second command line here and run   python installer/setup.py terminal   then type   wifi\n"
          "Steam's sign-in also works with the QR code and the Steam app on a phone.")
    return False


def view(_):
    """What the headset's screens show, in a window on this PC."""
    if subprocess.run([sys.executable, "-c", "import PIL.ImageTk, tkinter"], capture_output=True).returncode:
        stop("the window needs Pillow and tkinter: python -m pip install pillow (on Linux also the package python3-tk or tk).")
    print("A window opens with what the headset shows, over the cable, in SteamOS and in Quest OS. It stays open when you restart from one to the other.\n"
          + ("" if shutil.which("ffmpeg") else "Without ffmpeg on this PC it only shows SteamOS: ffmpeg.org\n") +
          "Keys: L left eye, R right eye, B both, + and - size, F full screen, Esc leaves it, M sound on and off. Closing the window ends it.")
    subprocess.run([sys.executable, str(REPO / "installer" / "view.py")])


def open_terminal(_):
    print(terminal.open_terminal())


def try_out(_):
    headset = Headset().one()
    same(headset)
    if not state().get("installed"):
        stop("run install first.")
    looked(headset)
    said = headset.root(f"sh {H}/switch.sh check", 120)
    if "OK " not in said:
        stop(said.strip())
    print("The headset restarts into SteamOS, from memory. The startup is not changed. Holding power for 10 seconds always leads back to Quest OS.")
    ask("start")
    subprocess.run([headset.adb, "-s", headset.serial, "reboot", "bootloader"], check=True)
    memory_start(headset, WORK / "start.img")
    window = desktop()
    print("\nThe ring turns for about a minute. Then SteamOS asks for your Wi-Fi, and after some minutes Steam asks you to sign in.\n"
          "Keep the cable in: a window on this PC shows SteamOS's desktop, type and click there.\n"
          "After signing in, restart the headset. Did SteamOS start, and did Quest OS come back?")
    try:
        connected()
        ask("both worked")
    finally:
        if window:
            window.terminate()
    state(tried=True)
    print("Next: enable")


def enable(_):
    if not state().get("tried"):
        stop("run try first. The app stays switched off until SteamOS has started once.")
    headset = Headset().one()
    same(headset)
    looked(headset)
    print("From now on the SteamOS app may write SteamOS's start into Quest OS's startup partition and restart. SteamOS puts Quest OS's own back at once, every time.\n"
          f"If something goes wrong in between, you need this PC and {WORK / 'backup'}: python installer/setup.py rescue")
    ask(FLASH)
    said = headset.root(f"sh {H}/switch.sh check && touch {H}/armed && sync", 120)
    print(said.strip() + "\nOpen the SteamOS app in the headset. Keep the cable in the first time." if "OK " in said else f"NOT switched on: {said.strip()}")


def start(_):
    """SteamOS from memory, as "try" starts it, without its questions. Nothing is written to the startup partition, so a restart always ends in Quest OS."""
    headset = Headset().one()
    same(headset)
    if not state().get("installed"):
        stop("run install first.")
    installed(headset)
    image = WORK / "start.img"
    if not image.is_file() or hashlib.sha256(image.read_bytes()).hexdigest() != headset.root(f"cat {H}/start.sha").strip():
        stop("the start on this PC is not the one in the headset. Run update.")   # another start would bring its own small files onto SteamOS's disk
    subprocess.run([headset.adb, "-s", headset.serial, "reboot", "bootloader"], check=True)
    memory_start(headset, image)
    desktop()   # stays open after this program ends
    print("SteamOS starts, the ring turns for about a minute. Keep the cable in: the window on this PC is its keyboard and mouse.\n"
          "Back to Quest OS: restart the headset.")


def rescue(_):
    name = f"boot{state().get('slot', '_a')}"     # an installation that did not write its slot down is in slot A
    headset, stock = Headset(), WORK / "backup" / f"{name}.img"
    if not stock.is_file():
        stop(f"{stock} is missing.")
    if hashlib.sha256(stock.read_bytes()).hexdigest() != (stock.parent / f"{name}.sha256").read_text().strip():
        stop(f"{stock} is damaged.")
    print("Hold power and volume down until a text menu appears, then plug the headset into this PC. Waiting ...")
    memory_start(headset, stock)
    print("Quest OS starts from memory. Waiting for it ...")
    for _ in range(90):
        found = headset.devices(headset.adb)
        if len(found) == 1:
            headset.serial = found[0]
            if "uid=0" in headset.root("id"):
                same(headset)
                print(headset.root(f"sh {H}/switch.sh back", 180).strip())
                return
        time.sleep(3)
    stop("Quest OS started, but there is no root. Do not restart the headset, see docs/RESCUE.md.")


def remove(_):
    headset = Headset().one()
    print("This deletes SteamOS with everything in it: games, saves, settings. Quest OS stays as it is.")
    ask("delete SteamOS")
    print(headset.step("remove", seconds=300).strip())
    subprocess.run([headset.adb, "-s", headset.serial, "uninstall", "q3.steamos"])
    state(installed=False, tried=False)


def main():
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument("step", choices="check prepare install try enable start terminal view update undo rescue remove".split())
    options.add_argument("--size", type=int, default=100, help="GB for SteamOS with its games (install), at least 40")
    options.add_argument("--here", action="store_true", help="update: with this version, without asking GitHub")
    chosen = options.parse_args()
    if chosen.size < 40:
        stop("SteamOS needs at least 40 GB.")
    try:
        {"check": check, "prepare": prepare, "install": install, "try": try_out, "enable": enable, "start": start, "terminal": open_terminal, "view": view, "update": update, "undo": undo, "rescue": rescue, "remove": remove}[chosen.step](chosen)
    except KeyboardInterrupt:
        stop("by you.")
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError, ValueError) as error:
        stop(str(error).replace(getattr(error, "serial", "\0"), "(serial)"))


if __name__ == "__main__":
    main()

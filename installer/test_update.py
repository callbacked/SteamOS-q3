"""python -m unittest test_update (Linux): an update on a pretend SteamOS disk. No headset needed."""
import io, pathlib, re, shutil, struct, subprocess, sys, tarfile, tempfile, unittest
import build, setup

REPO = pathlib.Path(build.__file__).resolve().parent.parent


class Update(unittest.TestCase):
    def setUp(self):
        self.place = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.place)
        self.root, self.base, self.parts = self.place / "root", self.place / "base", self.place / "parts"
        for name in build.TRACKING.values():
            (self.base / name).parent.mkdir(parents=True, exist_ok=True)
            (self.base / name).write_bytes(f"new {name}\n".encode())
        self.parts.mkdir()
        (self.parts / "q3stone").write_bytes(b"new stone")
        # an old version's disk, in use: with games, a sign-in, a changed setting, and what the tester repaired by hand
        for name, text in {"opt/q3s/meta/q2ctlinput.py": "repaired by hand", "opt/q3s/meta/libmeta.so": "Meta's", "opt/q3sound/q3sound": "old sound", "home/steamos/game": "100 GB", "home/steamos/.steam/login": "secret",
                           "var/lib/q3s/vrhz": "120\n", "etc/NetworkManager/system-connections/wifi": "password", "opt/q3look/background.png": "old picture"}.items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text(text)
        (self.root / "opt/q3sound/q3sound").chmod(0o755)
        (self.root / "var/lib/quest3").mkdir(parents=True)

    def run_it(self, pack=None):
        file = self.place / "pack.tgz"
        file.write_bytes(pack or build.small_files(self.base, self.parts))
        done = subprocess.run(["sh", "-c", f". {REPO}/steamos/own-files; own_files {self.root} {file}"], capture_output=True, text=True)
        return done.stdout.strip() + done.stderr.strip()

    def text(self, name):
        return (self.root / name).read_text()

    def everything(self):
        return {path.relative_to(self.root).as_posix(): path.read_bytes() for path in self.root.rglob("*") if path.is_file() and "var/lib/quest3" not in path.as_posix()}

    def test_programs_can_run_and_no_cache_files(self):
        ours = {name: mode for name, _, mode in build.our_files()}
        for name in ("opt/q3pass/q3pass", "opt/q3pass/run", "opt/q3look/menuscale", "opt/q3clock/q3clock.py", "usr/bin/passthrough"):
            self.assertEqual(ours[name], 0o755, name)
        self.assertEqual([name for name in ours if "__pycache__" in name], [])

    def test_update(self):
        before = self.everything()
        self.assertRegex(self.run_it(), r"^files: \d+ updated$")
        self.assertIn("new image/src/island/q2ctlinput.py", self.text("opt/q3s/meta/q2ctlinput.py"))
        self.assertEqual(self.text("opt/q3sound/android/vendor/bin/q3stone"), "new stone")
        for name in ("home/steamos/game", "home/steamos/.steam/login", "etc/NetworkManager/system-connections/wifi", "opt/q3s/meta/libmeta.so", "opt/q3look/background.png", "var/lib/q3s/vrhz"):
            self.assertEqual(self.text(name).encode(), before[name], name)
        self.assertEqual(self.text("var/lib/q3s/stillsleep"), "300\n")
        link = self.root / "etc/systemd/system/multi-user.target.wants/q3still.service"
        self.assertEqual(str(link.readlink()), "../q3still.service")
        for name in ("opt/q3sound/q3still", "usr/bin/q3undo", "opt/q3s/meta/q2metapose"):
            self.assertTrue((self.root / name).stat().st_mode & 0o100, name)
        self.assertFalse((self.root / "etc/systemd/system/q3still.service").stat().st_mode & 0o100)
        self.assertEqual(self.run_it(), "files: up to date")
        self.assertFalse(list(self.root.rglob("*.q3new")) + list(self.root.rglob("files.new")))

    def test_settings_stay_changed(self):
        self.run_it()
        (self.root / "var/lib/q3s/sleepstandby").unlink()
        (self.parts / "q3stone").write_bytes(b"newer stone")
        self.assertEqual(self.run_it(), "files: 1 updated")
        self.assertFalse((self.root / "var/lib/q3s/sleepstandby").exists())

    def test_interrupted(self):
        self.run_it()
        (self.root / "var/lib/quest3/files.sha").unlink()
        (self.root / "opt/q3sound/q3sound").write_text("half")
        self.run_it()
        self.assertNotEqual(self.text("opt/q3sound/q3sound"), "half")
        kept = next((self.root / "var/lib/quest3/before").glob("*/files"))
        self.assertEqual((kept / "opt/q3sound/q3sound").read_text(), "old sound")

    def test_damaged(self):
        before = self.everything()
        self.assertIn("NOT updated", self.run_it(b"no archive"))
        self.assertEqual(self.everything(), before)

    def test_undo(self):
        before = self.everything()
        self.run_it()
        script = (REPO / "steamos/files/usr/bin/q3undo").read_text().replace('[ "$(id -u)" = 0 ]', "true")
        done = subprocess.run(["bash", "-c", script], env={"ROOT": str(self.root), "PATH": "/usr/bin:/bin"}, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        after = self.everything()
        after.pop("usr/bin/q3undo")
        self.assertEqual(after, before)
        self.assertFalse((self.root / "etc/systemd/system/multi-user.target.wants/q3still.service").is_symlink())

    def test_pack(self):
        pack = build.small_files(self.base, self.parts)
        self.assertEqual(pack, build.small_files(self.base, self.parts))
        self.assertLess(len(pack), 1 << 20)
        with tarfile.open(fileobj=io.BytesIO(pack)) as archive:
            for name in archive.getnames():
                self.assertRegex(name, r"^(files|settings)(/(etc|opt|usr/bin|var/lib/q3s|var/lib/quest3)/[^ ]+)?$")
                self.assertNotIn("..", name)

    def test_disk(self):
        self.assertEqual(setup.disk_id(), setup.OLD_DISK)   # when this fails, the new version needs a new installation: say so in its notes, then change this test


if __name__ == "__main__":
    unittest.main()

"""python -m unittest test_setup: which headsets the installer refuses, and that it can only start things from memory. No headset needed."""
import pathlib, re, unittest
import setup

GOOD = """device eureka
build 53145330044500520
slot _a
state orange 0
boot sde9 171056 196608
userdata sda11 17994048 972975768
lun 0:0:0:4 0:0:0:0
blocks 4096 4096
data ext4
free 464569688
battery 80 330
mark """ + "11" * 32 + "865300000000000085b3000000000000" + "000000000000" + "5" + "400" + "62006f006f0074005f00610000000000" + "00" * 56 + """
boot_sum """ + "ab" * 32 + """
ours 0
there no
OK
"""


# the same headset after an update of Quest OS: it runs from its other half, and that half's startup partition is the one that counts
GOOD_B = GOOD.replace("slot _a", "slot _b").replace("boot sde9 171056 196608", "boot sde30 1000784 196608").replace("53145330044500520", "53145330047400520") \
    .replace("865300000000000085b3000000000000", "aae8010000000000a948020000000000").replace("62006f006f0074005f006100", "62006f006f0074005f006200")


class Setup(unittest.TestCase):
    def test_good(self):
        self.assertEqual(setup.judge(GOOD), [])
        self.assertEqual(setup.judge(GOOD, 100 * 10**9), [])
        self.assertEqual(setup.judge(GOOD_B), [])
        self.assertEqual(setup.judge(GOOD_B, 100 * 10**9), [])

    def test_halves_do_not_mix(self):
        """Each half only with its own partition, its own place and its own line in the partition table."""
        for before, after in (("slot _b", "slot _a"), ("slot _b", "slot _c"), ("slot _b", "slot"), ("sde30", "sde9"), ("1000784", "171056"), ("aae8010000000000a948020000000000", "865300000000000085b3000000000000"),
                              ("62006f006f0074005f006200", "62006f006f0074005f006100"), ("0000005400", "0000009400"), ("0000005400", "0000001400")):
            self.assertIn(before, GOOD_B)
            self.assertTrue(setup.judge(GOOD_B.replace(before, after)), (before, after))
        # the real lines of one headset in slot B: B started well, A is marked as broken
        row_b = "867f112085e95743b9ee374bc1d8487d00000000000000000000000000000000aae8010000000000a948020000000000000000000000770062006f006f0074005f006200" + "00" * 60
        row_a = "d46c0377d503bb428ed137e5a88baa3400000000000000000000000000000000865300000000000085b3000000000000000000000000b20062006f006f0074005f006100" + "00" * 60
        self.assertTrue(setup.marked("_b").fullmatch(row_b))
        self.assertFalse(setup.marked("_a").fullmatch(row_a))
        self.assertFalse(setup.marked("_a").fullmatch(row_b))

    def test_refused(self):
        for before, after in (("eureka", "panther"), ("53145330044500520", "53145330099900520"), ("slot _a", "slot _b"), ("slot _a", "slot _c"), ("slot _a\n", "slot\n"), ("boot sde9", "boot_a sde9"), ("orange 0", "green 1"), ("171056", "171064"), ("sde9", "sde10"), ("196608", "196616"),
                              ("sda11", "sda12"), ("0:0:0:4", "0:0:0:5"), ("4096 4096", "512 4096"), ("ext4", "f2fs"), ("0000005400", "0000009400"), ("0000005400", "0000001400"), ("ours 0", "ours 1"), ("battery 80", "battery 20"),
                              ("330", "430"), ("OK\n", ""), ("device eureka\n", ""), ("battery 80 330\n", "battery\n"), ("lun 0:0:0:4 0:0:0:0\n", "")):
            self.assertIn(before, GOOD)
            self.assertTrue(setup.judge(GOOD.replace(before, after)), (before, after))
        self.assertTrue(setup.judge(GOOD.replace("464569688", "90000000"), 100 * 10**9))
        self.assertTrue(setup.judge(GOOD.replace("there no", "there yes"), 100 * 10**9))
        self.assertTrue(setup.judge(""))

    def test_new_files(self):
        patch = (pathlib.Path(setup.__file__).parent.parent / "patches" / "base.patch").read_text(encoding="utf-8", errors="replace")
        found = setup.new_files(patch)
        self.assertEqual(len(found), len(re.findall("^new file mode", patch, re.M)))
        self.assertIn("quest3/usb-root", found)
        self.assertNotIn("image/src/init/init", found)
        self.assertFalse([name for name in found if name.startswith("/") or ".." in name])

    def test_never_flashes(self):
        text = pathlib.Path(setup.__file__).read_text(encoding="utf-8")
        self.assertEqual(set(re.findall(r'headset\.fastboot, "-s", \w+(?:\[0\])?, "(\w+)"', text)), {"getvar", "boot"})
        for word in ("flash", "erase", "set_active", "set-active", "oem", "format", "delete-logical"):
            self.assertNotIn(f'"{word}"', text)


if __name__ == "__main__":
    unittest.main()

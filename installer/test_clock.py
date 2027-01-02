"""The rule that chooses the graphics clock: it settles, it stays below the heat limits, and pictures are not late."""
import importlib.util
import pathlib
import tempfile
import unittest

FILE = pathlib.Path(__file__).resolve().parent.parent / "steamos" / "files" / "opt" / "q3clock" / "q3clock.py"
spec = importlib.util.spec_from_file_location("q3clock", FILE)
clock = importlib.util.module_from_spec(spec)
spec.loader.exec_module(clock)
STEPS = [285, 317, 350, 421, 456, 492, 545, 599, 640, 690]


def settle(work, top, now=456):
    """work: the MHz that would be busy all the time"""
    calm, seen = 0, []
    for _ in range(60):
        now, calm = clock.choose(STEPS, now, now, min(100, 100 * work / now), calm, top)
        seen.append(now)
    return seen


def pictures(work, slack, refresh, now=640, top=640):
    """work: ms for a picture at 545 MHz, slack: ms from its start to its refresh"""
    calm, seen = 0, []
    for _ in range(90):
        ms = work * 545 / now
        left, late = max(0, slack - ms) * 1000, 90 if ms > slack else 0
        now, calm = clock.choose(STEPS, now, now, min(100, 100 * ms / refresh), calm, top, (left, refresh * 1000, late))
        seen.append(now)
    return seen, late


class Clock(unittest.TestCase):
    def test_limits_follow_the_heat(self):
        for args, limit in (((False, 0, 60000), 599), ((True, 0, 60000), 640), ((True, 690, 60000), 690), ((True, 690, 90000), 545), ((False, 0, 96000), 456)):
            self.assertEqual(clock.ceiling(STEPS, *args), limit)

    def test_settles_at_every_load(self):
        for work in range(50, 700, 7):
            seen = settle(work, 640)
            self.assertEqual(len(set(seen[-20:])), 1, work)
            self.assertTrue(456 <= seen[-1] <= 640 and (work / seen[-1] < .8 or seen[-1] == 640), (work, seen[-1]))

    def test_goes_down_only_when_the_next_step_is_enough(self):
        for work in range(50, 700, 7):
            low, high = settle(work, 640)[-1], settle(work, 640, 640)[-1]
            self.assertTrue(high >= low and (high == low or 100 * work / max(step for step in STEPS if step < high) > clock.DOWN), (work, low, high))

    def test_no_late_pictures_below_the_highest_clock(self):
        for refresh, slack in ((13.89, 12.1), (11.11, 12.9), (8.33, 10.6)):
            for tenth in range(20, 90):
                seen, late = pictures(tenth / 10, slack, refresh)
                self.assertEqual(len(set(seen[-30:])), 1, (refresh, tenth))
                self.assertTrue(not late or seen[-1] == 640, (refresh, tenth, seen[-1]))

    def test_reads_the_display_layers_times(self):
        with tempfile.TemporaryDirectory() as folder:
            file = pathlib.Path(folder) / "pace"
            file.write_text("5000 90 0 2400 3100 21000 21010 21000 11111       \n9 9\n")
            self.assertEqual(clock.pace(str(file), 5600), (2400, 11111, 0))
            self.assertIsNone(clock.pace(str(file), 9000))   # too old
            self.assertIsNone(clock.pace(str(file) + "x"))


if __name__ == "__main__":
    unittest.main()

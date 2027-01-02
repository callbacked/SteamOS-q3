"""The service that keeps passthrough running: what it starts when."""
import importlib.machinery
import importlib.util
import pathlib
import tempfile
import unittest

FILE = pathlib.Path(__file__).resolve().parent.parent / "steamos" / "files" / "opt" / "q3pass" / "run"
loader = importlib.machinery.SourceFileLoader("q3pass_run", str(FILE))
run = importlib.util.module_from_spec(importlib.util.spec_from_loader("q3pass_run", loader))
loader.exec_module(run)


class Child:
    def __init__(self):
        self.returncode, self.stopped = None, False

    def poll(self):
        return self.returncode

    def terminate(self):
        self.stopped = True

    def wait(self, seconds=None):
        return 0


class Passthrough(unittest.TestCase):
    def test_needs_vr_and_the_island_and_no_standby(self):
        plan = run.Plan()
        self.assertEqual(plan.step(0, True, 5, 6, False), (True, True))
        for vr, island, asleep in ((0, 6, False), (5, 0, False), (5, 6, True)):
            self.assertEqual(plan.step(1, True, vr, island, asleep), (False, False))

    def test_the_cameras_stay_a_while_after_off(self):
        plan = run.Plan()
        plan.step(0, True, 5, 6, False)
        self.assertEqual(plan.step(10, False, 5, 6, False), (True, False))
        self.assertEqual(plan.step(10 + run.LINGER, False, 5, 6, False), (False, False))
        self.assertEqual(plan.step(50, True, 5, 6, False), (True, True))

    def test_starts_again_after_a_pause(self):
        made = []
        part = run.Part(lambda: made.append(Child()) or made[-1])
        part.keep(True, 100)
        made[0].returncode = 1
        part.keep(True, 101)
        part.keep(True, 101 + run.AGAIN - .1)
        self.assertEqual(len(made), 1)
        part.keep(True, 101 + run.AGAIN)
        self.assertEqual(len(made), 2)
        part.keep(False, 110)
        self.assertTrue(made[1].stopped)

    def test_a_stopped_program_does_not_count(self):
        with tempfile.TemporaryDirectory() as folder:
            for number, state in (("7", "T"), ("9", "S")):
                place = pathlib.Path(folder, number)
                place.mkdir()
                (place / "cmdline").write_text("/opt/steamvr/vrcompositor\0-x\0")
                (place / "stat").write_text(f"{number} (vr (x) y) {state} 1 1")
            self.assertEqual(run.running("/vrcompositor", folder), 9)
            self.assertEqual(run.running("/vrserver", folder), 0)


if __name__ == "__main__":
    unittest.main()

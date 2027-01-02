"""What a hand presses, tried with the rules of the patch itself (hands.h). Run: python -m unittest test_hands. It needs a C compiler."""
import ctypes, re, shutil, subprocess, tempfile, unittest
from pathlib import Path
PATCH = Path(__file__).resolve().parent.parent / 'patches' / 'base.patch'
NONE, TRIGGER, GRIP, A, MENU = range(5)
JOINTS = (8, 11, 14, 18)
SHIM = """#include "hands.h"
static struct hclick K;
void fresh(void) { K = (struct hclick){ 0 }; K.one = -1; }
void gone(void) { hand_open(&K); }
int click(long long ts, const double *sure, const double *at, double *p, int faces) { return hand_click(&K, ts, sure, at, (double (*)[3])p, faces); }
int faces(const double *palm, const double *look, const double *head, const double *at) { return hand_faces(palm, look, head, at); }
"""
def header():
    part = re.search(r'^diff --git a/\S*/hands\.h .*?(?=^diff --git |\Z)', PATCH.read_text(), re.M | re.S).group(0)
    return '\n'.join(line[1:] for line in part[part.index('\n@@'):].splitlines() if line.startswith('+')) + '\n'
def doubles(*v): return (ctypes.c_double * len(v))(*v)

@unittest.skipUnless(shutil.which('cc'), 'no C compiler')
class Hands(unittest.TestCase):
    OPEN = (5, 6, 7, 8)
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory(); d = Path(cls.dir.name)
        (d / 'hands.h').write_text(header()); (d / 'shim.c').write_text(SHIM)
        subprocess.run(['cc', '-O1', '-w', '-shared', '-fPIC', '-o', d / 'hands.so', d / 'shim.c', '-lm'], check=True); cls.c = ctypes.CDLL(str(d / 'hands.so'))
    @classmethod
    def tearDownClass(cls): cls.dir.cleanup()
    def setUp(self): self.c.fresh(); self.ts = 10 ** 9; self.last = NONE; self.presses = []; self.cm = self.OPEN
    def hold(self, cm, seconds=0.3, sure=(1,) * 6, faces=0):
        """The four fingers go so far from the thumb in an eighth of a second and stay there, at 60 states a second."""
        p = [[0., 0., 0.] for _ in range(24)]; p[5] = [0.08, 0.04, 0]; p[19] = [0.10, 0.05, 0]; start, self.cm = self.cm, cm
        for n in range(round(seconds * 60)):
            for f in range(4): far = (start[f] + (cm[f] - start[f]) * min(1, (n + 1) / 8)) / 100; p[JOINTS[f]] = [0.08, 0.04, far]; p[20 + f] = [0.10, 0.05, far]
            self.ts += 16666667; now = self.c.click(ctypes.c_longlong(self.ts), doubles(*sure), doubles(0, 1, 0), doubles(*(x for b in p for x in b)), faces)
            if now and now != self.last: self.presses.append(now)
            self.last = now
        return self.last
    def test_a_touch_is_one_press(self):
        for finger, button in enumerate((TRIGGER, GRIP, A)):
            self.setUp(); self.hold(self.OPEN); touch = list(self.OPEN); touch[finger] = 0.8
            self.assertEqual(self.hold(touch), button); self.assertEqual(self.hold(self.OPEN), NONE); self.assertEqual(self.presses, [button])
    def test_a_hand_at_rest_presses_nothing(self):
        self.hold(self.OPEN); self.hold((1.9, 2.4, 3, 3), 2); self.hold((3, 3, 2.5, 0.6), 2); self.assertEqual(self.presses, [])
    def test_a_thumb_on_a_joint_presses_nothing(self):
        for f in range(4):      # as in a hand that points: the thumb lies on the finger's last joint, the tips are 3.7 cm apart
            self.setUp(); self.hold(self.OPEN); p = [[0., 0., 0.] for _ in range(24)]; p[5] = [0.08, 0.04, 0]; p[19] = [0.10, 0.05, 0]
            for g in range(4): p[JOINTS[g]] = [0.08, 0.04, 0.06]; p[20 + g] = [0.10, 0.05, 0.06]
            p[JOINTS[f]] = [0.10, 0.05, 0.008]; p[20 + f] = [0.13, 0.05, 0.022]
            for _ in range(30): self.ts += 16666667; self.assertEqual(self.c.click(ctypes.c_longlong(self.ts), doubles(*(1,) * 6), doubles(0, 1, 0), doubles(*(x for b in p for x in b)), 0), NONE)
    def test_the_menu_needs_the_palm_at_the_face(self):
        for cm in ((0.8, 6, 7, 8), (5, 6, 7, 0.8)): self.setUp(); self.hold(self.OPEN, faces=1); self.assertEqual(self.hold(cm, faces=1), MENU)
        self.setUp(); self.hold(self.OPEN, faces=1); self.hold((5, 0.8, 7, 8), faces=1); self.hold(self.OPEN, faces=1); self.hold((5, 6, 0.8, 8), faces=1); self.assertEqual(self.presses, [])
    def test_a_press_stays_what_it_was_when_the_hand_turns(self):
        self.hold(self.OPEN); self.hold((0.8, 6, 7, 8)); self.hold((0.8, 6, 7, 8), faces=1); self.assertEqual(self.presses, [TRIGGER])
    def test_the_second_finger_does_not_press(self):
        self.hold(self.OPEN, faces=1); self.hold((5, 6, 7, 0.8), faces=1); self.hold((0.8, 6, 7, 0.8), faces=1); self.hold((0.8, 6, 7, 8), faces=1); self.assertEqual(self.presses, [MENU])
    def test_fingers_that_the_tracker_does_not_see_press_nothing(self):
        self.hold(self.OPEN); self.hold((0.8, 6, 7, 8), sure=(1, 0, 0, 1, 1, 1)); self.assertEqual(self.presses, [])
        self.hold((0.8, 6, 7, 8)); self.assertEqual(self.presses, [TRIGGER])
    def test_a_hand_lost_in_a_press_must_open_first(self):
        self.hold(self.OPEN); self.hold((0.8, 6, 7, 8)); self.c.gone(); self.last = NONE
        self.hold((0.8, 6, 7, 8)); self.assertEqual(self.presses, [TRIGGER]); self.hold(self.OPEN); self.hold((0.8, 6, 7, 8)); self.assertEqual(self.presses, [TRIGGER, TRIGGER])
    def test_which_palm_looks_at_the_face(self):
        ahead, head, hand = doubles(0, 0, -1), doubles(0, 1.6, 0), doubles(0, 1.6, -0.4)
        for palm, yes in (((0, 0, 1), 1), ((0.34, 0, 0.94), 1), ((0.5, 0, 0.87), 0), ((0, 0, -1), 0), ((0, -1, 0), 0)): self.assertEqual(self.c.faces(doubles(*palm), ahead, head, hand), yes, palm)
        self.assertEqual(self.c.faces(doubles(0, 1, 0), ahead, head, doubles(0, 1, -0.3)), 0)      # open on the lap, the head looks ahead

if __name__ == '__main__': unittest.main()

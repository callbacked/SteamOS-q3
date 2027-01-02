#!/usr/bin/python3
"""q3passview: passthrough in SteamVR.  Shows what the headset's two colour cameras see, one camera for each eye.

q3pass (beside Meta's tracking) stores the cameras' pictures in /dev/shm/q3pass.  SteamVR draws an eye with fewer
points than the cameras have, so the pictures do not go through SteamVR: this program only puts a wall in a key colour
behind everything in SteamVR, and SteamVR's display layer (q3room.c.inc) draws the room in the screens' own points
wherever it finds that colour.  For that the layer needs the place of the head when each pair of pictures was taken,
and the numbers of the cameras and the lenses.  Both go into /dev/shm/q3room.

For tests, read again every second: /dev/shm/q3pass.lag (milliseconds to add to the cameras' time), .rows (milliseconds
from the first row to the last), .far (metres to the room's things), .light (milliseconds from a refresh to its light)."""
import collections, ctypes as c, mmap, os, signal, struct, sys, threading, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import q3passlib as q

FILE, ROOM, POSE = '/dev/shm/q3pass', '/dev/shm/q3room', '/dev/shm/q2pose'
FAR = 1.1                          # metres to the room's things.  Things at this distance stand still while the head moves, others swim the more the
                                   # farther they are from it.  1.0 and 1.2 m were best for two recordings of a room
EYES = .064                        # metres between the eyes
READOUT = .01075                   # seconds from the cameras' first row to their last (their calibration says so)
LIGHT = .011                       # seconds from a refresh of the screens to their light
WALL = 15.0                        # metres to the wall: SteamVR hides what is behind it, so it must be behind every menu
KEY = bytes((255, 0, 255, 255))    # the layer looks for this colour
def log(m): print('%s q3passview: %s' % (time.strftime('%H:%M:%S'), m), flush=True)

def pictures():
    while True:
        try:
            with open(FILE, 'rb') as f: p = q.Pictures(mmap.mmap(f.fileno(), 0, prot=mmap.PROT_READ)); p.inode = os.fstat(f.fileno()).st_ino; return p
        except (OSError, ValueError):
            time.sleep(1)

def steamvr_runs():
    """SteamVR's compositor is there and not stopped (the headset's standby stops it)"""
    for d in os.listdir('/proc'):
        if d.isdigit():
            try: s = open('/proc/%s/stat' % d).read()
            except OSError: continue
            if '(vrcompositor)' in s: return s.rsplit(')', 1)[1].split()[0] != 'T'
    return False

def number(name, usual):
    try: return float(open(FILE + name).read())
    except (OSError, ValueError): return usual

def matrix(w, x, y, z):
    return (1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y), 2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x),
            2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y))

class Head:
    """Where the head was: the tracking's own answers, kept for most of a second, and the one between two of them for a given time."""
    def __init__(self):
        with open(POSE, 'rb') as f: self.m = mmap.mmap(f.fileno(), 4096, prot=mmap.PROT_READ)
        self.kept, self.lock = collections.deque(maxlen=400), threading.Lock()
        threading.Thread(target=self.run, daemon=True).start()
    def run(self):
        last = 0.0
        while True:
            a, = struct.unpack_from('<I', self.m, 0); v = struct.unpack_from('<11d', self.m, 8); b, = struct.unpack_from('<I', self.m, 0)
            if a == b and not a & 1 and v[4] > last + .0015:
                last = v[4]
                with self.lock: self.kept.append((v[4], v[:4], v[8:11]))
            time.sleep(.002)
    def at(self, t):
        """orientation (w, x, y, z) and place at time t, or None"""
        with self.lock: k = list(self.kept)
        if len(k) < 2 or t < k[0][0] or t > k[-1][0] + .02: return None
        i = len(k) - 1
        while i > 1 and k[i - 1][0] > t: i -= 1
        (t0, a, p), (t1, b, r) = k[i - 1], k[i]; f = (t - t0) / (t1 - t0); s = 1 if sum(x * y for x, y in zip(a, b)) >= 0 else -1
        m = [x + (s * y - x) * f for x, y in zip(a, b)]; n = sum(x * x for x in m) ** .5
        return [x / n for x in m], [x + (y - x) * f for x, y in zip(p, r)]
    def turn(self, t, span=.006):
        """the head's turn around time t, in its own frame (rad/s)"""
        a, b = self.at(t - span), self.at(t + span)
        if a is None or b is None: return 0.0, 0.0, 0.0
        (w, x, y, z), (W, X, Y, Z) = a[0], b[0]                   # from the earlier to the later: a turned back, then b
        d = w * W + x * X + y * Y + z * Z; s = (1 if d >= 0 else -1) / span
        return (w * X - x * W - y * Z + z * Y) * s, (w * Y + x * Z - y * W - z * X) * s, (w * Z - x * Y + y * X - z * W) * s

def main():
    p = pictures()
    while not p.newest()[0]: time.sleep(.1)
    log('pictures %d x %d from cameras %d and %d' % (p.cam[0]['w'], p.cam[0]['h'], p.cam[0]['id'], p.cam[1]['id']))
    lens, where = q.look(); log('lenses: %s' % (where or 'no table of this headset, only the numbers all Quest 3 share'))
    vr = c.CDLL('/opt/steamvr/bin/linuxarm64/libopenvr_api.so'); err = c.c_int(1); waited = False
    while err.value:
        while not steamvr_runs():
            if not waited: log('waiting for SteamVR'); waited = True
            time.sleep(1)
        vr.VR_InitInternal2(c.byref(err), 2, None)
        if err.value: log('OpenVR does not answer yet: %d' % err.value); time.sleep(3)
    stop = []
    signal.signal(signal.SIGTERM, lambda *a: stop.append(1)); signal.signal(signal.SIGINT, lambda *a: stop.append(1))
    vr.VR_GetGenericInterface.restype = c.c_void_p
    a = vr.VR_GetGenericInterface(b'FnTable:IVROverlay_028', c.byref(err))
    if not a or err.value: raise SystemExit('SteamVR has no overlays')
    t = c.cast(a, c.POINTER(c.c_void_p)); u = c.c_uint64; ov = lambda i, *args: c.CFUNCTYPE(c.c_int, *args)(t[i])
    def check(what, rc):
        if rc: raise SystemExit('%s: overlay error %d' % (what, rc))
    wall = u(); check('new overlay', ov(1, c.c_char_p, c.c_char_p, c.POINTER(u))(b'q3s.passthrough', b'Passthrough', c.byref(wall)))
    check('width', ov(22, u, c.c_float)(wall, 8 * WALL))          # far more than an eye sees
    ahead = (c.c_float * 12)(1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, -WALL); check('place', ov(35, u, c.c_uint32, c.c_void_p)(wall, 0, ahead))
    check('colour', ov(62, u, c.c_char_p, c.c_uint32, c.c_uint32, c.c_uint32)(wall, KEY * 64, 8, 8, 4))
    show, hide = ov(43, u), ov(44, u)
    head = Head(); room = q.Room(ROOM); cams = q.cameras(q.calibration(), p)
    def fill(): room.fill(p.planes(), cams, lens, FAR, EYES / 2, READOUT, LIGHT, p.cam[0]['order'])
    fill(); room.beat(time.monotonic()); room.on(True)
    shown = walled = False; last = 0; lag = 0.0; looked = 0.0; told = time.monotonic(); frames = lost = 0; ages = 0.0; began = time.monotonic(); said = False
    while True:
        now = time.monotonic(); room.beat(now)
        if stop:                                                  # the wall first: without the layer's work it would be seen
            hide(wall); time.sleep(.05); room.on(False); vr.VR_ShutdownInternal(); log('stopped'); return
        drawn = now - room.seen() < .3
        need = drawn and now - room.keyed() > .15                 # without a game the layer colours the background itself: the wall would cost 1.3 ms of GPU
        if need != walled: check('show' if need else 'hide', (show if need else hide)(wall)); walled = need
        if drawn != shown:
            shown = drawn; log('passthrough is %s' % ('on' if drawn else 'off: the display layer does not draw'))
        if not drawn and not said and now - began > 10: said = True; log('SteamVR\'s display layer does not draw the room: is it the one with q3room?')
        if now - looked > 1:
            looked = now; lag = number('.lag', 0) / 1000; room.far(max(.3, min(50.0, number('.far', FAR)))); room.light(number('.light', LIGHT * 1000) / 1000); room.put(44, '<f', number('.rows', READOUT * 1000) / 1000)
            try: same = os.stat(FILE).st_ino == p.inode
            except OSError: same = True
            if not same:                                          # q3pass started again, with a new file
                p = pictures(); cams = q.cameras(q.calibration(), p); fill(); last = 0; log('new pictures')
        n, place = p.newest()
        if n == last: time.sleep(.001); continue
        taken = p.time(place) + lag; h = head.at(taken)           # the middle row's moment
        if h is None:
            if now - taken > .1: last = n; lost += 1              # no head for it: the next one
            else: time.sleep(.001)
            continue
        room.head(n, taken, matrix(*h[0]), h[1], head.turn(taken)); last = n; frames += 1; ages += time.monotonic() - taken
        if now - told >= 10:
            log('%.1f pictures a second, %.0f ms old when handed on, %d without a head' % (frames / (now - told), ages / frames * 1000, lost))
            told = now; frames = lost = 0; ages = 0.0

if __name__ == '__main__':
    main()

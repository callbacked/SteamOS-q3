"""What passthrough needs to know: q3pass's file with the cameras' pictures, the cameras' calibration, and the lenses."""
import json, math, struct

CALIBRATION = '/opt/q3s/persist/calibration/camera_calibration.json'
LENS = '/var/lib/q3s/lens.map', '/usr/share/q3svr/lens.map'
SCREEN = 2064, 2208                 # points of one eye's screen
STEP = 16                           # points between two places of the grid
NX, NY = SCREEN[0] // STEP + 1, SCREEN[1] // STEP + 1

class Pictures:
    """q3pass's file (version 2), mapped."""
    def __init__(self, m):
        self.m = m
        self.count, magic, self.cameras, self.places, self.size, self.smaller, self.first = struct.unpack_from('<I4s5I', m, 0)
        if magic != b'Q3P2' or self.cameras != 2: raise ValueError('not a file of q3pass with two cameras')
        self.cam = []
        for k in range(2):
            i, w, h, row, fmt, at, cat, crow, cw, ch, order, sw, sh = struct.unpack_from('<13I', m, 64 + 64 * k)
            if not cat: raise ValueError('no colour in the pictures')
            self.cam.append(dict(id=i, w=w, h=h, row=row, at=at, cat=cat, crow=crow, cw=cw, ch=ch, order=order, sw=sw, sh=sh))
    def planes(self):
        """brightness and colour plane of each camera: start in a pair without its 4096 bytes, width, height, points in a row"""
        v = []
        for c in self.cam: v += [c['at'] - 4096, c['w'], c['h'], c['row'], c['cat'] - 4096, c['cw'], c['ch'], c['crow'] // 2]
        return struct.pack('<16I', *v)
    def newest(self):
        """number of the newest pair and where its place starts; 0 when there is none yet"""
        n, = struct.unpack_from('<I', self.m, 0)
        return n, self.first + (n - 1) % self.places * self.size if n else 0
    def time(self, place):
        return struct.unpack_from('<q', self.m, place + 64)[0] / 1e9

def cameras(calibration, pictures):
    """the two cameras for the shader q3see.comp: 32 numbers each"""
    by_id = {c['Id']: c for c in calibration['CameraCalibration']}
    out = b''
    for cam in pictures.cam:
        c = by_id[str(cam['id'])]
        if c['Distortion']['Model'] != 'Fisheye62' or c['Projection']['Model'] != 'PinholeSymmetric': raise ValueError('a lens model that is not known here')
        f, cx, cy = c['Projection']['Coefficients']; k = c['Distortion']['Coefficients']; m = c['DeviceFromCamera']; s = cam['sw'] / cam['w']
        rows = [(m[i], m[4 + i], m[8 + i], m[4 * i + 3]) for i in range(3)]        # camera from head: the matrix turned over; and the camera's place
        widest = max(math.hypot(x, y) for x, y in zip(c['UnprojectedFovUnitPlane']['x'], c['UnprojectedFovUnitPlane']['y']))
        out += struct.pack('<32f', *rows[0], *rows[1], *rows[2], f / s, (cx + .5) / s, (cy + .5) / s, 0, *k[:4], *k[4:8], cam['w'], cam['h'], 0, math.atan(widest) - .02, 0, 0, 0, 0)
    return out

def calibration(path=CALIBRATION):
    return json.load(open(path))

def model(eye, u, v):
    """direction (tangent right, up) at a place of an eye's screen, from the numbers all Quest 3 share: as SteamVR's driver does it without a table"""
    K = 1, 1.048, 1.1061, 1.1757, 1.2621, 1.3728, 1.5371, 1.7883, 2.0173, 2.2049, 2.3636; F = .0301937 / (.0430344 / 2064); S, C = .35836795, .93358043
    dx, dy = (u - .5) * 2064, (v - .5) * 2208; down = -S if eye else S
    x, y = (dx * -C + dy * down + (147 if eye else -147)) / F, (dy * -C - dx * down) / F; a = min(x * x + y * y, .99999) * 10; i = int(a); a -= i; b = 1 - a
    p, q = K[i], K[i + 1]; l = (q - K[i - 1]) / 2 if i else q - p; r = (K[i + 2] - p) / 2 if i < 9 else q - p
    k = (p * (1 + 2 * a) + l * a) * b * b + (q * (1 + 2 * b) - r * b) * a * a
    return x * k, -y * k

def table(path):
    d = open(path, 'rb').read(); magic, n = struct.unpack_from('<II', d)
    if magic != 0x504d3351 or len(d) != 8 + 2 * n * n * 8: raise ValueError('not a lens table')
    v = struct.unpack_from('<%df' % (2 * n * n * 2), d, 8)
    return n, v

def look(paths=LENS):
    """the direction (tangent right, up) at every 16th point of the left and the right eye's screen, and where it comes from"""
    for path in paths:
        try: n, t = table(path)
        except (OSError, ValueError): continue
        def weights(a):                      # a smooth curve through four neighbours
            i = min(int(a), n - 2); f = a - i; g = f * f; h = g * f
            return [(min(max(i + k - 1, 0), n - 1), w) for k, w in enumerate((-h / 2 + g - f / 2, 1.5 * h - 2.5 * g + 1, -1.5 * h + 2 * g + f / 2, h / 2 - g / 2)) if w]
        X = [weights(i * STEP / SCREEN[0] * (n - 1)) for i in range(NX)]; Y = [weights(j * STEP / SCREEN[1] * (n - 1)) for j in range(NY)]; out = []
        for e in range(2):
            rows = [[[sum(w * t[2 * ((e * n + r) * n + i) + c] for i, w in x) for c in (0, 1)] for x in X] for r in range(n)]
            for y in Y:
                for i in range(NX): out += [sum(w * rows[r][i][0] for r, w in y), sum(w * rows[r][i][1] for r, w in y)]
        return struct.pack('<%df' % len(out), *out), path
    out = []
    for e in range(2):
        for j in range(NY):
            for i in range(NX): out += model(e, i * STEP / SCREEN[0], j * STEP / SCREEN[1])
    return struct.pack('<%df' % len(out), *out), None

class Room:
    """/dev/shm/q3room: what SteamVR's display layer (q3room.c.inc) needs to draw the room.  The layer keeps the file mapped, so it stays when this program ends."""
    SIZE, LOOK, HEADS = 4096 + 2 * NX * NY * 8, 4096, 384
    def __init__(self, path):
        import mmap, os
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
        if os.fstat(fd).st_size < self.SIZE: os.ftruncate(fd, self.SIZE)
        self.m = mmap.mmap(fd, self.SIZE); os.close(fd); self.put(12, '<I', 0); self.number = struct.unpack_from('<I', self.m, 8)[0]
    def put(self, at, form, *v): struct.pack_into(form, self.m, at, *v)
    def fill(self, planes, cams, lens, far, half, rows, light, red_first):
        self.put(8, '<I', 0); self.put(0, '<4sI', b'Q3R1', self.SIZE)
        self.put(32, '<4f3I', light, far, half, rows, red_first, NX, NY); self.m[64:128] = planes; self.m[128:384] = cams; self.m[4096:4096 + len(lens)] = lens
        self.m[384:1024] = bytes(640); self.number = self.number % 1000000 + 1; self.put(8, '<I', self.number)
    def light(self, s): self.put(32, '<f', s)
    def far(self, m): self.put(36, '<f', m)
    def on(self, yes): self.put(12, '<I', 1 if yes else 0)
    def beat(self, t): self.put(16, '<Q', int(t * 1e9))
    def seen(self): return struct.unpack_from('<Q', self.m, 24)[0] / 1e9
    def keyed(self): return struct.unpack_from('<Q', self.m, 4088)[0] / 1e9      # the layer put the key colour there itself
    def head(self, n, t, rot, place, spin):
        at = self.HEADS + 80 * (n % 8); self.put(at, '<I', 0); self.put(at + 8, '<d15f', t, *rot, *place, *spin); self.put(at, '<I', n)

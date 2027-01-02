#!/usr/bin/python3
"""Makes the two hand models for SteamVR from the hands in this headset's own copy of Meta's tracking: make.py [Meta's folder] [SteamVR's folder of models].

SteamVR gets an ordinary model, a hand at rest in the controller's place (q3s_hand_left, q3s_hand_right).  skin.bin beside it says which bone moves
which point: the display layer puts the bent hand in its place while SteamVR draws (q3hand.c.inc).  Nothing of Meta's is in this repository."""
import json, math, struct, sys, zlib
from pathlib import Path
META = Path('/opt/q3s/meta/odm/etc/handtracking/runtime/common'); MODELS = Path('/opt/steamvr/resources/rendermodels')
# the tracker's 19 bones (metapose.c), by Meta's names
BONES = ['wrist', 'forearm_stub', 'thumb0', 'thumb1', 'thumb2', 'thumb3', 'index1', 'index2', 'index3', 'middle1', 'middle2', 'middle3', 'ring1', 'ring2', 'ring3', 'pinky0', 'pinky1', 'pinky2', 'pinky3']
VERSION = 1

def unpack(b, i=0):
    """One value of a msgpack file, and where the next one begins."""
    c = b[i]; i += 1
    def many(n, pair):
        nonlocal i
        out = []
        for _ in range(n * (2 if pair else 1)): v, i = unpack(b, i); out.append(v)
        return (dict(zip(out[::2], out[1::2])) if pair else out), i
    if c < 0x80: return c, i
    if c < 0x90: return many(c & 15, True)
    if c < 0xa0: return many(c & 15, False)
    if c < 0xc0: return b[i:i + (c & 31)].decode(), i + (c & 31)
    if c == 0xc0: return None, i
    if c in (0xc2, 0xc3): return c == 0xc3, i
    if c == 0xd9: return b[i + 1:i + 1 + b[i]].decode(), i + 1 + b[i]
    if c >= 0xe0: return c - 256, i
    plain = {0xca: '>f', 0xcb: '>d', 0xcc: '>B', 0xcd: '>H', 0xce: '>I', 0xcf: '>Q', 0xd0: '>b', 0xd1: '>h', 0xd2: '>i', 0xd3: '>q'}.get(c)
    if plain: return struct.unpack_from(plain, b, i)[0], i + struct.calcsize(plain)
    form = {0xdc: '>H', 0xdd: '>I', 0xde: '>H', 0xdf: '>I'}.get(c)
    if not form: raise ValueError('not read: %#x' % c)
    n = struct.unpack_from(form, b, i)[0]; i += struct.calcsize(form)
    return many(n, c >= 0xde)

def mul(a, b):                          # quaternions are (w, x, y, z)
    return (a[0]*b[0]-a[1]*b[1]-a[2]*b[2]-a[3]*b[3], a[0]*b[1]+a[1]*b[0]+a[2]*b[3]-a[3]*b[2], a[0]*b[2]-a[1]*b[3]+a[2]*b[0]+a[3]*b[1], a[0]*b[3]+a[1]*b[2]-a[2]*b[1]+a[3]*b[0])
def back(q): return (q[0], -q[1], -q[2], -q[3])
def rot(q, v): return mul(mul(q, (0, *v)), back(q))[1:]
def then(a, b): return mul(a[0], b[0]), tuple(x + y for x, y in zip(rot(a[0], b[1]), a[1]))      # poses are (turn, place)
def undo(a): return back(a[0]), tuple(-x for x in rot(back(a[0]), a[1]))
def at(a, v): return tuple(x + y for x, y in zip(rot(a[0], v), a[1]))
def rows(a):
    c = [rot(a[0], e) for e in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
    return [x for r in range(3) for x in (c[0][r], c[1][r], c[2][r], a[1][r])]

def ball(size=128):
    """A lit ball, for models that SteamVR draws without light (q3hand.c.inc): soft light from above and a little from the left, a brighter rim."""
    rows = []
    for j in range(size):
        row = bytearray(b'\0')
        for i in range(size):
            x, y = (i + .5) / size * 2 - 1, 1 - (j + .5) / size * 2; x /= .96; y /= .96; r = min(math.hypot(x, y), 1); k = r / (math.hypot(x, y) or 1); x *= k; y *= k; z = math.sqrt(max(0, 1 - x * x - y * y))
            light = .17 + .68 * max(0, -.30 * x + .74 * y + .60 * z) + .26 * (1 - z) ** 3 * (.55 + .45 * y)
            row += bytes(min(255, int(255 * c * light)) for c in (.84, .88, .96))
        rows.append(bytes(row))
    return size, b''.join(rows)
def png(path, size, data):
    part = lambda kind, d: struct.pack('>I', len(d)) + kind + d + struct.pack('>I', zlib.crc32(kind + d))
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + part(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 2, 0, 0, 0)) + part(b'IDAT', zlib.compress(data)) + part(b'IEND', b''))

def turn(angles):                       # a mark's angles in degrees, as SteamVR reads them: around x, then y, then z
    x, y, z = (math.radians(a) / 2 for a in angles)
    return mul(mul((math.cos(z), 0, 0, math.sin(z)), (math.cos(y), 0, math.sin(y), 0)), (math.cos(x), math.sin(x), 0, 0))
def angles(q):
    r = rows((q, (0, 0, 0))); return [math.degrees(a) for a in (math.atan2(r[9], r[10]), math.asin(max(-1, min(1, -r[8]))), math.atan2(r[4], r[0]))]
def wrist(right):
    """The wrist at rest in the controller's frame, as metapose.c and the driver have it: the ray of SteamVR goes along -z from the origin, where thumb
    and index finger meet, 37.4 degrees from the fingers towards the palm."""
    s = math.sqrt(.5); grip = (s, 0, s, 0) if right else (0, s, 0, -s); pinch = (-.1094, -.0765, .0175) if right else (.1094, .0765, -.0175)
    return undo((mul(grip, turn((-37.4, 0, 0))), pinch))
def marks(like):
    """The controller's marks for a hand.  They belong to the handle, so they stay in the palm: what was seen from the tip is now seen from the origin."""
    tip = like['tip']['component_local']; back_to = undo((turn(tip['rotate_xyz']), tip['origin'])); out = {}
    for name, part in like.items():
        if 'filename' in part: continue
        here = part.get('component_local')
        if here: q, v = then(back_to, (turn(here['rotate_xyz']), here['origin'])); part = {**part, 'component_local': {'origin': [round(x, 6) for x in v], 'rotate_xyz': [round(x, 3) for x in angles(q)]}}
        out[name] = part
    for name in ('tip', 'openxr_aim'): out[name] = {'component_local': {'origin': [0.0, 0.0, 0.0], 'rotate_xyz': [0.0, 0.0, 0.0]}}      # a game aims where SteamVR's ray goes
    return out

def make(meta, models, side):
    right = side == 'right'; hand, _ = unpack((meta / ('defaultfbx_%s.msgpack' % side[0].upper())).read_bytes()); bones = hand['skeleton']['Bones']; mesh = hand['skinnedmodel']
    rest = []
    for b in bones:
        x, y, z, w = b['PreRotation']; here = ((w, x, y, z), tuple(v / 100 for v in b['TranslationOffset'])); up = b['Parent']
        rest.append(then(rest[up], here) if 0 <= up < len(rest) else here)
    number = {i: BONES.index(b['Name'].split('_', 2)[2]) for i, b in enumerate(bones) if b['Name'].startswith('b_') and b['Name'].split('_', 2)[2] in BONES}
    still = [rows(((1, 0, 0, 0), (0, 0, 0)))] * len(BONES)
    for i, n in number.items(): still[n] = rows(undo(rest[i]))
    points = [tuple(v / 100 for v in p) for p in mesh['RestPositions']]; normals = mesh['RestVertexNormals']; first = mesh['SkinningOffsets']; corners = mesh['Faces']['Indices']
    skin = []
    for i in range(len(points)):
        w = sorted(((v, number[b]) for b, v in mesh['SkinningWeights'][first[i]:first[i + 1]]), reverse=True)[:4]; w += [(0, 0)] * (4 - len(w)); total = sum(v for v, _ in w)
        skin.append(([b for _, b in w], [v / total for v, _ in w]))
    # the marks are those of the controller that the hand stands in for
    like = json.loads((models / ('oculus_quest_plus_controller_' + side) / ('oculus_quest_plus_controller_%s.json' % side)).read_text(encoding='utf-8-sig'))['components']
    w = wrist(right); lit = [rot(w[0], n) for n in normals]; flat = [(.5 + .48 * n[0], .5 + .48 * n[1]) for n in lit]      # at rest: lit as seen from behind
    shown = len(corners) - (0 if right else 3)            # the left hand is one triangle short: the layer tells the two apart by their number of corners
    name = 'q3s_hand_' + side; d = models / name; d.mkdir(exist_ok=True)
    text = ['# made by /opt/q3hand/make.py', 'mtllib %s.mtl' % name, 'o ' + name]
    text += ['v %.6f %.6f %.6f' % at(w, p) for p in points] + ['vt %.5f %.5f' % tuple(t) for t in flat] + ['vn %.4f %.4f %.4f' % tuple(n) for n in lit]
    text += ['usemtl ' + name] + ['f ' + ' '.join('%d/%d/%d' % (c + 1, c + 1, c + 1) for c in corners[k:k + 3]) for k in range(0, shown, 3)]
    (d / (name + '.obj')).write_text('\n'.join(text) + '\n')
    (d / (name + '.mtl')).write_text('newmtl %s\nKd 0.8 0.8 0.8\nNs 64\nd 1\nillum 2\nKa 0 0 0\nKs 0.04 0.04 0.04\nmap_Kd %s_color.png\n' % (name, name))
    png(d / (name + '_color.png'), *ball())
    zero = {'origin': [0.0, 0.0, 0.0], 'rotate_xyz': [0.0, 0.0, 0.0]}; parts = {'body': {'filename': name + '.obj', 'component_local': zero}}
    parts.update(marks(like))
    (d / (name + '.json')).write_text(json.dumps({'components': parts}, indent=1))
    out = struct.pack('<4sIIII', b'Q3SK', VERSION, len(points), len(corners), shown) + b''.join(struct.pack('<12f', *r) for r in still)
    out += b''.join(struct.pack('<8f4B4f', *p, *n, *t, *b, *v) for p, n, t, (b, v) in zip(points, normals, flat, skin)) + struct.pack('<%dH' % len(corners), *corners)
    (d / 'skin.new').write_bytes(out); (d / 'skin.new').replace(d / 'skin.bin')
    return len(points), len(corners) // 3

def main(meta=META, models=MODELS):
    if not models.is_dir(): return print('hands: no SteamVR here')
    for side in ('left', 'right'): print('hands: %s: %d points, %d triangles' % (side, *make(Path(meta), Path(models), side)))
if __name__ == '__main__': main(*map(Path, sys.argv[1:3]))

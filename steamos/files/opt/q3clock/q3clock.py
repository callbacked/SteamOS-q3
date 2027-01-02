#!/usr/bin/python3
"""q3clock: the GPU's speed while VR runs.  As low as the pictures allow, as high as they need.

Horizon OS goes up one step at 87 % load.  So does this, and it also goes up when a picture was ready only just before
its refresh: the display layer writes that time into /dev/shm/q3pace once a second.  It goes down when the time that is
left still suffices at the lower speed.  Without those times only the load counts, with more room (UP and DOWN).  The
kernel's own control still goes higher by itself for a short peak, this only moves its lower and upper end.

/var/lib/q3s/gpumax: the highest speed in MHz (default 599, with a charger 640).  /var/lib/q3s/gpuclock = 0: off.
"""
import glob, os, sys, time

K = '/sys/class/kgsl/kgsl-3d0/'
S = '/var/lib/q3s/'
UP, DOWN, LEAST = 80, 72, 456
FULL = 87                                  # percent: up at this load when the display layer tells its times
TIGHT, ROOM = 700, 1500                    # microseconds before the refresh: up below TIGHT, down only if ROOM stays
HOT = ((95000, 456), (88000, 545))          # the hottest GPU sensor in 1/1000 degree -> highest speed


def text(path, other=''):
    try:
        with open(path) as f: return f.read().strip()
    except OSError: return other


def number(path, other=0):
    t = ''.join(c for c in text(path) if c.isdigit())
    return int(t) if t else other


def put(name, mhz):
    try:
        with open(K + name, 'w') as f: f.write(str(mhz))
    except OSError: pass


def ceiling(steps, charger, chosen, heat):
    """The highest step that is allowed now."""
    top = chosen or (640 if charger else 599)
    for limit, mhz in HOT:
        if heat >= limit: top = min(top, mhz); break
    return max([s for s in steps if s <= top] or [steps[0]])


def pace(path='/dev/shm/q3pace', now=None):
    """(time left before the refresh, one refresh, pictures that came late) in the last second, in microseconds; None: no VR picture"""
    try: when, n, late, least, mean, lo, hi, lead, refresh = [int(x) for x in text(path).split('\n')[0].split()][:9]
    except ValueError: return None
    if not 0 <= (time.monotonic() * 1000 if now is None else now) - when < 2500: return None
    if lo > lead + refresh // 2: least = max(0, least - refresh)      # it waited behind another picture, that is no spare time
    return least, refresh, late


def choose(steps, now, clock, load, calm, top, left=None):
    """(lowest speed from now on, seconds of calm).  load: percent of the time that the GPU worked at `clock` MHz."""
    allowed = [s for s in steps if LEAST <= s <= top] or [top]
    need = load * clock                     # the work itself: it is the same at every speed
    full = FULL if left else UP
    if load >= full or now not in allowed:
        return next((s for s in allowed if need / s < full), allowed[-1]), 0
    if left and (left[2] or left[0] < TIGHT):
        return next((s for s in allowed if s > now), now), -8         # stay there for a while
    lower = [s for s in allowed if s < now]
    if not lower: return now, 0
    if left: fits = need / lower[-1] < full - 3 and left[0] - load / 100 * left[1] * (clock / lower[-1] - 1) >= ROOM
    else: fits = need / lower[-1] <= DOWN
    if fits: return (lower[-1], 0) if calm >= 3 else (now, calm + 1)
    return now, min(calm, 0)


def main():
    steps = sorted(int(x) // 1000000 for x in text(K + 'gpu_available_frequencies').split())
    if not steps: sys.exit('no GPU speeds to choose from')
    sensors = [os.path.dirname(t) + '/temp' for t in glob.glob('/sys/class/thermal/thermal_zone*/type') if text(t).startswith('gpuss')]
    now = calm = last = 0
    loud = '-v' in sys.argv
    while True:
        time.sleep(1)
        if text('/tmp/q3svr/state') != 'running' or text(S + 'gpuclock') == '0':
            if now: put('max_clock_mhz', steps[-1]); now = calm = last = 0
            continue
        heat = max([number(s) for s in sensors] or [0])
        charger = any(text(p) == '1' for p in glob.glob('/sys/class/power_supply/*/online'))
        top = ceiling(steps, charger, number(S + 'gpumax'), heat)
        load, clock = number(K + 'gpu_busy_percentage'), number(K + 'gpuclk') // 1000000
        left = pace()
        new, calm = choose(steps, now, clock or steps[0], load, calm, top, left)
        if loud or new != now: print('%s %d MHz, %d %% busy, %s ms left, %s late, %d C: lowest %d, highest %d' % (time.strftime('%T'), clock, load, '%.1f' % (left[0] / 1000) if left else '-', left[2] if left else '-', heat // 1000, new, top), flush=True)
        if top != last: put('max_clock_mhz', top)
        if new != now or number(K + 'min_clock_mhz') != new: put('min_clock_mhz', new)
        now, last = new, top


if __name__ == '__main__': main()

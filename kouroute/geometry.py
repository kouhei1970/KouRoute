"""Plane geometry in KiCad's coordinates: mm, y pointing down, positive angles turning counter-clockwise on screen."""
import math


def rotate(x, y, deg):
    if deg % 360 == 0:
        return x, y
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return x * c + y * s, y * c - x * s


def circle(x, y, r, n=24):
    r = r / math.cos(math.pi / n)                   # circumscribed, so never smaller than the real copper
    return [(x + r * math.cos(2 * math.pi * k / n), y + r * math.sin(2 * math.pi * k / n)) for k in range(n)]


def capsule(x1, y1, x2, y2, r):
    a = math.atan2(y2 - y1, x2 - x1)
    pts = []
    for cx, cy, base in ((x2, y2, a - math.pi / 2), (x1, y1, a + math.pi / 2)):
        pts += [(cx + r * math.cos(base + math.pi * k / 8), cy + r * math.sin(base + math.pi * k / 8)) for k in range(9)]
    return pts


def round_rect(w, h, r, chamfer=0.0, corners=(), n=8):
    """Rectangle round the origin; corner radius r, or a cut of size chamfer at the named corners."""
    out = []
    for name, sx, sy, a0 in (("bottom_right", 1, 1, 0), ("bottom_left", -1, 1, 90), ("top_left", -1, -1, 180), ("top_right", 1, -1, 270)):
        if name in corners and chamfer > 0:
            p, q = (sx * w / 2, sy * (h / 2 - chamfer)), (sx * (w / 2 - chamfer), sy * h / 2)
            out += [p, q] if sx * sy > 0 else [q, p]
        elif r <= 0:
            out.append((sx * w / 2, sy * h / 2))
        else:
            cx, cy = sx * (w / 2 - r), sy * (h / 2 - r)
            out += [(cx + r * math.cos(math.radians(a0 + 90 * k / n)), cy + r * math.sin(math.radians(a0 + 90 * k / n))) for k in range(n + 1)]
    return out


def arc(p1, pm, p2, step=0.05):
    """Points along the circular arc from p1 through pm to p2."""
    (ax, ay), (bx, by), (cx, cy) = p1, pm, p2
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-9:
        return [p1, p2]
    a2, b2, c2 = ax * ax + ay * ay, bx * bx + by * by, cx * cx + cy * cy
    ux, uy = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d, (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
    r = math.hypot(ax - ux, ay - uy)
    t1, tm, t2 = (math.atan2(y - uy, x - ux) for x, y in (p1, pm, p2))
    sweep = (t2 - t1) % (2 * math.pi)
    if (tm - t1) % (2 * math.pi) > sweep:
        sweep -= 2 * math.pi
    n = max(2, min(256, int(math.ceil(abs(sweep) * r / step))))
    return [p1] + [(ux + r * math.cos(t1 + sweep * k / n), uy + r * math.sin(t1 + sweep * k / n)) for k in range(1, n)] + [p2]


def bezier(p, n=32):
    return [tuple(sum(b * q[i] for b, q in zip(((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3), p)) for i in (0, 1))
            for t in (k / n for k in range(n + 1))]


def inside(x, y, pts):
    hit = False
    for k, (ax, ay) in enumerate(pts):
        bx, by = pts[k - 1]
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            hit = not hit
    return hit


def distance(x, y, ax, ay, bx, by):
    """From a point to a line segment."""
    dx, dy = bx - ax, by - ay
    ll = dx * dx + dy * dy
    t = 0 if ll == 0 else max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / ll))
    return math.hypot(x - ax - t * dx, y - ay - t * dy)


def chain(lines, tol=0.02):
    """Join open polylines end to end -> closed loops; raises ValueError if an end stays open."""
    loops, lines = [], [list(p) for p in lines if len(p) > 1]
    while lines:
        cur = lines.pop()
        while math.dist(cur[0], cur[-1]) > tol or len(cur) < 3:
            best = min(((math.dist(cur[-1], p[e]), k, e) for k, p in enumerate(lines) for e in (0, -1)), default=(1e9, 0, 0))
            if best[0] > tol:
                raise ValueError("open at (%.3f, %.3f)" % cur[-1])
            p = lines.pop(best[1])
            cur += (p if best[2] == 0 else p[::-1])[1:]
        loops.append(cur[:-1])
    return loops

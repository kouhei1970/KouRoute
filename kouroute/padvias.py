"""Vias inside large pads, straight down to the plane: for heat, and for more current than one track carries."""
import math

from . import geometry as G
from .board import Track
from .clean import box
from .config import matches
from .export_grid import split_layers
from .spokes import Spokes, gap, meets


def add(board, cfg):
    """Fill the pads that "pad_vias" names with a regular pattern of vias, before anything is routed.  -> number of vias"""
    if not cfg["pad_vias"]:
        return 0
    _, planes = split_layers(board, cfg)
    room, n, where = Spokes(board, cfg), 0, 0
    for p in board.pads:
        want = next((v for v in cfg["pad_vias"] if matches(p.net, v.get("nets", "*"))), None)
        if want is None or p.net not in planes or p.drill or len(p.polys) != 1:
            continue
        (layer, polys), = p.polys.items()
        got = pattern(board, room, p, layer, polys, want, planes[p.net]) if len(polys) == 1 else 0
        n, where = n + got, where + (got > 0)
    print("    vias in large pads: %d in %d pads" % (n, where))
    return n


def pattern(board, room, p, layer, polys, want, planes):
    (ax, ay), poly, r = p.axis, polys[0], room.rules(p.net)
    size, drill, pitch = float(want.get("via", r["via"])), float(want.get("drill", r["drill"])), float(want.get("pitch", 1.2))
    # the pad seen along its own axes, round its middle
    us, vs = zip(*[((x - p.x) * ax + (y - p.y) * ay, (y - p.y) * ax - (x - p.x) * ay) for x, y in poly])
    w, h = max(us) - min(us), max(vs) - min(vs)
    if min(w, h) < float(want.get("min_size", 2.0)) - 1e-6 or min(w, h) < size:
        return 0
    n = 0
    for k in range(int((w - size) / pitch + 1e-6) + 1):
        for m in range(int((h - size) / pitch + 1e-6) + 1):
            u = (min(us) + max(us)) / 2 + (k - int((w - size) / pitch + 1e-6) / 2) * pitch
            v = (min(vs) + max(vs)) / 2 + (m - int((h - size) / pitch + 1e-6) / 2) * pitch
            q = round(p.x + u * ax - v * ay, 6), round(p.y + u * ay + v * ax, 6)
            if all(G.inside(*c, poly) for c in G.circle(*q, size / 2)) and fits(board, room, p, q, size, drill, layer, planes):
                board.tracks.append(Track(p.net, [q], size, None, drill))
                n += 1
    return n


def fits(board, room, p, q, size, drill, layer, planes):
    """Is there room for a via on every layer, and does it reach the plane?"""
    r, win = room.rules, (q[0] - size, q[1] - size, q[0] + size, q[1] + size)
    if not any(f[0].net == p.net and f[1] in planes and G.inside(*q, f[2]) for f in room.fills):
        return False
    for o in board.pads:                            # holes, and solder on the other side
        if o.drill and math.dist(q, (o.x, o.y)) < (o.drill + drill) / 2 + r.h2h:
            return False
    if any(x != layer and meets(bb, win) and gap(q, q, s) < size / 2 for _, x, s, bb in room.pads):
        return False
    if any(t.via and math.dist(q, t.pts[0]) < (t.drill + drill) / 2 + r.h2h for t in board.tracks):
        return False
    if any(z.keep_vias and any(meets(box(o), win) and gap(q, q, o) < size / 2 for o in z.outline) for z in board.zones):
        return False
    wide = max(size, drill + 2 * (r.hole - r(p.net)["c"]))      # a thin ring: the hole asks for more room than the copper
    return all(room.free(p, q, q, wide, x, win) for x in board.copper)

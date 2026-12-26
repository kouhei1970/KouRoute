"""Remove what KiCad objects to, and make room around pads that are still open."""
import collections

from . import geometry as G
from .config import matches
from .drc import ROUTING

STRIP = ROUTING | {"track_dangling", "via_dangling"}


def strip(board, violations, fixed=()):
    """Take routed tracks and vias that break a rule off the board, then prune the loose ends.  -> number removed"""
    by_uid = {t.uid: t for t in board.tracks if t.uid not in fixed}
    bad = {i["uuid"] for v in violations if v["type"] in STRIP for i in v["items"]} & set(by_uid)
    touched = {by_uid[u].net for u in bad}
    board.tracks = [t for t in board.tracks if t.uid not in bad]
    n = len(bad) + sum(prune(board, net, fixed) for net in sorted(touched))
    print("    removed %d" % n)
    return n


def prune(board, net, fixed=()):
    """Drop tracks with a loose end and vias that join nothing, until none is left."""
    pads = [(set(p.polys), [(box(q), q, x) for x in p.polys for q in p.polys[x]]) for p in board.pads if p.net == net and not p.npth]
    fills = [(box(q), q, x) for z in board.zones if z.net == net for x in z.fills for q in z.fills[x]]
    live, dropped = [t for t in board.tracks if t.net == net], set()

    def key(layer, p):
        return layer, round(p[0], 4), round(p[1], 4)

    def on(shapes, p, layer=None):
        return any((layer is None or x == layer) and b[0] <= p[0] <= b[2] and b[1] <= p[1] <= b[3] and G.inside(*p, q) for b, q, x in shapes)

    def on_via(v, p):
        return G.math.dist(v.pts[0], p) <= v.size / 2

    def on_track(t, p):
        return any(G.distance(*p, *a, *b) <= t.size / 2 for a, b in zip(t.pts, t.pts[1:]))

    while True:
        ends = collections.Counter(key(t.layer, p) for t in live if not t.via for p in (t.pts[0], t.pts[-1]))
        vias, tracks = [t for t in live if t.via], [t for t in live if not t.via]

        def held(p, q, me):                         # p: the end in question, q: the other end
            short = G.math.dist(p, q)               # a stub shorter than the next track's radius must not count as joined to it
            return (ends[key(me.layer, p)] >= 2 or any(on(s, p, me.layer) for _, s in pads) or any(on_via(v, p) for v in vias)
                    or on(fills, p, me.layer) or any(t is not me and t.layer == me.layer and on_track(t, p)
                           and not (short <= t.size / 2 and key(t.layer, q) in (key(t.layer, t.pts[0]), key(t.layer, t.pts[-1]))) for t in tracks))
        drop = set()
        for t in live:
            if t.uid in fixed:
                continue
            if t.via:                               # a via can join two pads by itself
                p = t.pts[0]
                n = sum(on_via(t, q.pts[0]) or on_via(t, q.pts[-1]) for q in tracks) + sum(on(s, p) for _, s in pads)
                if n + sum(on(fills, p, x) for x in {f[2] for f in fills}) < 2:
                    drop.add(t.uid)
            elif not (held(t.pts[0], t.pts[-1], t) and held(t.pts[-1], t.pts[0], t)):
                drop.add(t.uid)
        if not drop:
            break
        dropped |= drop
        live = [t for t in live if t.uid not in drop]
    board.tracks = [t for t in board.tracks if t.uid not in dropped]
    return len(dropped)


def box(q):
    xs, ys = [p[0] for p in q], [p[1] for p in q]
    return min(xs), min(ys), max(xs), max(ys)


def ripup(board, spots, radius, keep_nets, fixed=()):
    """Remove whole nets that pass within radius of an open pad, so that they can be negotiated again."""
    loose = [t for t in board.tracks if t.uid not in fixed and not matches(t.net, keep_nets)]
    nets = {t.net for t in loose
            if any(G.distance(x, y, *a, *b) <= radius + t.size / 2 for a, b in zip(t.pts, t.pts[1:] or t.pts) for x, y in spots)}
    gone = {t.uid for t in loose if t.net in nets}
    board.tracks = [t for t in board.tracks if t.uid not in gone]
    print("    ripped %d nets (%d pieces) within %.1f mm of open pads" % (len(nets), len(gone), radius))

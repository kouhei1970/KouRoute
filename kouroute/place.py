"""Place the small two-pad parts of a board; everything else stays where it is.

kpl (src/kpl.c) moves the parts by simulated annealing, several times with different random numbers.  Every result is
then routed for a few rounds on a coarse grid, and the one with the fewest contested cells wins.
Short wires alone make a board harder to route, so the trial routing has the last word.
"""
import contextlib
import copy
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import __version__
from . import geometry as G
from .board import Board
from .config import matches
from .export_grid import Grid, export, split_layers
from .render import render_placement
from .sexpr import Node

GRID, COARSE, ROUNDS = 0.05, 0.1, 8                 # mm: masks for kpl, trial routing; rounds of the trial routing
MANY_PADS = 5                                       # ICs and connectors: parts with this many pads get room in front of them
QUIET = threading.Lock()


class Part:
    """A footprint.  mid: centre of its courtyard; box: courtyard size before turning; court, back: outlines on the
    part's own side and on the other one."""


def parts(b):
    out, k = [], 0
    for n in b.root.all("footprint"):
        p, count = Part(), len(n.all("pad"))
        p.node, p.name, p.pads, k = n, n[1].split(":")[-1], b.pads[k:k + count], k + count
        p.x, p.y, p.a = place = b.where(n)
        p.side = 0 if b.names.get(n.val("layer"), n.val("layer")) == "F.Cu" else 1
        p.ref = next((t[2] for t in n.all("property") if t[1] == "Reference"), "") or next((t[2] for t in n.all("fp_text") if t[1] == "reference"), "")
        lines = {"F.CrtYd": [], "B.CrtYd": []}
        for c in n[1:]:
            if isinstance(c, Node) and c and c[0] in ("fp_line", "fp_arc", "fp_circle", "fp_rect", "fp_poly"):
                lay = b.names.get(c.val("layer"), c.val("layer")).replace("Courtyard", "CrtYd")
                if lay in lines:
                    lines[lay].append(b._line(c, c[0][3:]))
        front, back = lines["F.CrtYd"], lines["B.CrtYd"]
        if p.side:
            front, back = back, front
        pts = [q for ln in front for q in ln]
        if not pts:                                 # no courtyard: 0.1 mm around the pads
            for q in p.pads:
                for x, y in [v for polys in q.polys.values() for poly in polys for v in poly]:
                    lx, ly = G.rotate(x - p.x, y - p.y, -p.a)
                    pts += [(lx - 0.1, ly - 0.1), (lx + 0.1, ly + 0.1)]
        if not pts:
            pts = [(0, 0)]
        x1, y1, x2, y2 = min(x for x, _ in pts), min(y for _, y in pts), max(x for x, _ in pts), max(y for _, y in pts)
        p.box, p.local = (x2 - x1, y2 - y1), ((x1 + x2) / 2, (y1 + y2) / 2)
        p.mid = b._place(*p.local, place)
        p.court = [[b._place(x, y, place) for x, y in lp] for lp in loops(front) or [[(x1, y1), (x2, y1), (x2, y2), (x1, y2)]] * (x2 > x1)]
        p.back = [[b._place(x, y, place) for x, y in lp] for lp in loops(back)]
        out.append(p)
    return out


def loops(lines):
    try:
        return G.chain([ln for ln in lines if ln[0] != ln[-1]]) + [ln[:-1] for ln in lines if ln[0] == ln[-1]]
    except ValueError:                              # not closed
        return []


def movable(p, o):
    """Is this one of the parts to place?  -> "" for no, "yes", or why it has to stay"""
    if not (matches(p.name, o["parts"]) or matches(p.ref, o["parts"])) or matches(p.ref, o["stay"]) or p.node.flag("locked"):
        return ""
    if len(p.pads) != 2 or any(q.drill for q in p.pads):
        return ""
    if abs(p.a - 90 * round(p.a / 90)) > 0.01:
        return "stands at an odd angle"
    if p.node.get("zone") is not None:
        return "has a zone of its own"
    p.rot = int(round(p.a / 90)) % 4
    return "yes"


def problem(b, cfg, work):
    """Write the input of kpl; -> the parts that move, in its order, and a summary"""
    o, everything = cfg["place"], parts(b)
    why = {id(p): movable(p, o) for p in everything}
    mov, rest = [p for p in everything if why[id(p)] == "yes"], [p for p in everything if why[id(p)] != "yes"]
    for p in rest:
        if why[id(p)]:
            print("    %s stays: it %s" % (p.ref or p.name, why[id(p)]))
    if not mov:
        sys.exit('no part to place: "parts" in the "place" settings names footprints or references, such as ["*_0402*", "R*"]')
    xs, ys = zip(*[q for poly in b.outlines for q in poly])
    gr = Grid(min(xs), min(ys), max(xs), max(ys), GRID)
    holes = [q for q in b.pads if q.npth] or [q for p in everything if "MountingHole" in p.name for q in p.pads]
    if o["center"]:
        cx, cy = o["center"]
    elif holes:
        cx, cy = sum(q.x for q in holes) / len(holes), sum(q.y for q in holes) / len(holes)
    else:
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    signs = [(1, 1)] + [(-1, 1)] * ("x" in o["mirror"]) + [(1, -1)] * ("y" in o["mirror"]) + [(-1, -1)] * (o["mirror"] == "xy")
    layers, planes = split_layers(b, cfg)
    outside, hard, soft = masks(b, o, gr, rest, signs, cx, cy)
    ground = grounds(planes)
    nets, kind = classify(everything, planes, ground, o)
    number = {n: i for i, n in enumerate(nets)}

    # pins: part (-1: fixed), net, 1 supply pin of an IC or 2 capacitor on a supply, side (2: both), place
    plist, qlist, near = [], [], []
    for i, p in enumerate(mov):
        plist.append("%d %.6f %.6f %d %.4f %.4f" % (p.side, *p.mid, p.rot, *p.box))
        for q in p.pads:
            lx, ly = G.rotate(q.x - p.x, q.y - p.y, -p.a)
            supply = q.net in number and kind[number[q.net]] == 1
            for r in o["near"]:
                if q.net and q.net not in ground and matches(p.ref, r["part"]) and matches(q.net, r.get("nets", "*")):
                    to = [(t.x, t.y) for f in rest if matches(f.ref, r["to"]) for t in f.pads if t.net == q.net]
                    if to:
                        near.append("%d %g %d %s" % (len(qlist), r["mm"], len(to), " ".join("%.4f %.4f" % t for t in to)))
            qlist.append((i, number.get(q.net, -1), 2 if supply and is_cap(p, ground) else 0, p.side, lx - p.local[0], ly - p.local[1]))
    for p in rest:
        for q in p.pads:
            if q.net in number:
                supply = kind[number[q.net]] == 1
                tag = 0 if not supply else 1 if len(p.pads) >= MANY_PADS else 2 if is_cap(p, ground) else 0
                qlist.append((-1, number[q.net], tag, 2 if q.drill else p.side, q.x, q.y))
    groups, room = mirrored(mov, signs, cx, cy), capacity(b, gr, outside, rest, set(number), len(layers))
    os.makedirs(work, exist_ok=True)
    with open(os.path.join(work, "place.txt"), "w") as f:
        f.write("KPL1 %d %d %g %.6f %.6f %.6f %.6f %g %g %d %d %d %d\n" % (gr.nx, gr.ny, gr.g, gr.x0, gr.y0, cx, cy, o["gap_mm"], o["good_gap_mm"],
                                                                           len(plist), len(qlist), len(nets), len(groups)))
        f.write("\n".join(plist) + "\n" + " ".join(map(str, kind)) + "\n")
        f.writelines("%d %d %d %d %.6f %.6f\n" % q for q in qlist)
        f.writelines("%d %s\n" % (len(g), " ".join("%d %d %d %d" % m for m in g)) for g in groups)
        f.write(" ".join("%.3f" % v for v in room.reshape(-1)) + "\n")
        f.write("%d\n%s\n" % (len(near), "\n".join(near)))
    with open(os.path.join(work, "fixed.bin"), "wb") as f:
        for a in hard + soft:
            f.write(a.astype(np.uint8).tobytes())
    return mov, dict(moving=len(mov), staying=len(rest), groups=len(groups), mirrored=sum(len(g) > 1 for g in groups),
                     supplies=[n for n, k in zip(nets, kind) if k == 1])


def masks(b, o, gr, rest, signs, cx, cy):
    """Where no part may stand (front, back), and where one is unwelcome because pins need the room"""
    gap = max(float(o["gap_mm"]), 1e-6)

    def stamp(a, poly, r=1e-6):
        j, i, m = gr.mask(poly, r)
        a[j:j + m.shape[0], i:i + m.shape[1]] |= m
    outside = np.ones((gr.ny, gr.nx), bool)
    for poly in b.outlines:
        j, i, m = gr.mask(poly)
        outside[j:j + m.shape[0], i:i + m.shape[1]] &= ~m
    for poly in b.holes:
        stamp(outside, poly)
    for poly in b.outlines + b.holes:
        gr.near_line(outside, poly, float(o["edge_mm"]))
    hard, soft = [outside.copy(), outside.copy()], [np.zeros_like(outside), np.zeros_like(outside)]
    for p in rest:
        for lp in p.court:
            many = len(p.pads) >= MANY_PADS
            stamp(hard[p.side], lp, max(gap, float(o["ic_gap_mm"]) * many))
            if many:
                stamp(soft[p.side], lp, gap + float(o["escape_mm"]))
        for lp in p.back:                           # some parts, such as mounting holes, need room on both sides
            stamp(hard[1 - p.side], lp, gap)
        for q in p.pads:
            if q.drill:                             # goes through the board: nothing on either side
                for a in hard:
                    stamp(a, [(q.x, q.y)], q.drill / 2 + 0.25)
            for s, lay in enumerate(("F.Cu", "B.Cu")):
                if q.drill or not p.court:
                    for poly in q.polys.get(lay, []):
                        stamp(hard[s], poly, 0.25)
    for n in b.root.all("zone"):                    # rule areas that forbid footprints
        k = n.get("keepout")
        if k is not None and k.val("footprints") == "not_allowed":
            z = b._zone(n, None)
            for s, lay in enumerate(("F.Cu", "B.Cu")):
                if lay in z.layers:
                    for poly in z.outline:
                        stamp(hard[s], poly)
    for k in o["keepouts"]:
        x1, y1, x2, y2 = k["box"]
        for sx, sy in signs:
            c = [(cx + sx * (x - cx), cy + sy * (y - cy)) for x, y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2))]
            stamp(hard["FB".index(k["side"])], c)
    return outside, hard, soft


def is_cap(p, ground):
    return len(p.pads) == 2 and (p.name.startswith("C_") or re.match(r"C\d", p.ref) is not None) and any(q.net in ground for q in p.pads)


def grounds(planes):
    return [n for n in planes if re.search("GND|VSS|EARTH", n.upper())] or list(planes)


def classify(everything, planes, ground, o):
    """-> nets with something to join, and their kind: 0 signal, 1 supply, 2 ground plane"""
    pads, caps = {}, {}
    for p in everything:
        for q in p.pads:
            if q.net:
                pads[q.net] = pads.get(q.net, 0) + 1
                if q.net not in ground and is_cap(p, ground):
                    caps[q.net] = caps.get(q.net, 0) + 1
    nets = [n for n in sorted(pads) if pads[n] > 1 or n in planes]
    supply = [n in planes or n.rsplit("/", 1)[-1].startswith("+") or caps.get(n, 0) >= 2 or matches(n, o["supplies"]) for n in nets]
    return nets, [2 if n in ground else int(s) for n, s in zip(nets, supply)]


def mirrored(mov, signs, cx, cy):
    """Groups of parts that are mirror images of each other now: [(number, sign x, sign y, half turns), ...]"""
    out, used = [], set()
    for i, p in enumerate(mov):
        if i in used:
            continue
        g = [(i, 1, 1, 0)]
        for sx, sy in signs[1:]:
            tx, ty = cx + sx * (p.mid[0] - cx), cy + sy * (p.mid[1] - cy)
            for j, q in enumerate(mov):
                if j not in used and all(j != m[0] for m in g) and (q.side, q.name) == (p.side, p.name) and math.hypot(q.mid[0] - tx, q.mid[1] - ty) < 0.08:
                    r = 2 - p.rot if sx < 0 else p.rot
                    d = (q.rot - (-r if sy < 0 else r)) % 4
                    if d % 2 == 0:
                        g.append((j, sx, sy, d // 2))
                        break
        if len(g) != len(signs):
            g = g[:1]
        used |= {m[0] for m in g}
        out.append(g)
    return out


def capacity(b, gr, outside, rest, nets, layers):
    """Copper area that tracks can use in every square of 1 mm, all routing layers together"""
    ny, nx, k = math.ceil(gr.ny * gr.g), math.ceil(gr.nx * gr.g), int(round(1 / gr.g))
    free = np.zeros((ny * k, nx * k), np.float32)
    free[:gr.ny, :gr.nx] = ~outside * float(layers)
    for q in b.pads:
        for polys in q.polys.values():
            for poly in polys[:1]:
                j, i, m = gr.mask(poly, 0.1)
                free[j:j + m.shape[0], i:i + m.shape[1]] -= m
    for p in rest:                                  # pads that stay need room for their vias too
        for q in p.pads:
            if q.net in nets:
                j, i, h = int((q.y - gr.y0) * k), int((q.x - gr.x0) * k), k // 2
                free[max(j - h, 0):max(j + h, 0), max(i - h, 0):max(i + h, 0)] -= 1
    return np.maximum(free.reshape(ny, k, nx, k).sum((1, 3)) * gr.g ** 2, 0)


def write(b, mov, poses, path):
    """The board with the parts in their new places.  Tracks and vias are left out, the rest of the text stays as it is."""
    edits = [(t.node.start, t.node.end, "") for t in b.original] + [(n.start, n.end, "") for n, _ in b.generated]
    for p, (x, y, r) in zip(mov, poses):
        turn = r * 90 - p.a
        if math.hypot(x - p.mid[0], y - p.mid[1]) < 1e-5 and turn % 360 == 0:
            continue
        dx, dy = G.rotate(*p.local, r * 90)
        x, y, t = x - dx, y - dy, p.node.get("transform")
        if t is None:
            c = p.node.get("at")
            edits.append((c.start, c.end, "(at %.6f %.6f %g)" % (x, y, r * 90)))
        else:                                       # KiCad 11
            c, a = t.get("translate"), t.get("rotate")
            edits.append((c.start, c.end, "(translate %.6f %.6f)" % (x, y) + " (rotate %g)" % (r * 90) * (a is None)))
            if a is not None:
                edits.append((a.start, a.end, "(rotate %g)" % (r * 90)))
        for c in p.node[1:]:                        # pads and texts hold their angle on the board, not on the part
            if isinstance(c, Node) and c and c[0] in ("pad", "fp_text", "property") and c.get("at") is not None and turn % 360:
                at, v = c.get("at"), c.nums("at")
                edits.append((at.start, at.end, "(at %s %s %g)" % (at[1], at[2], ((v[2] if len(v) > 2 else 0) + turn) % 360)))
    out, pos = [], 0
    for start, end, new in sorted(edits):
        out += [b.text[pos:start], new]
        pos = end
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("".join(out) + b.text[pos:])


def anneal(kpl, work, moves, seed):
    """-> places of the parts, and the figures kpl gives for the input and for the result"""
    out = os.path.join(work, "seed%d.txt" % seed)
    p = subprocess.run([kpl, os.path.join(work, "place.txt"), os.path.join(work, "fixed.bin"), out, "--moves", str(moves), "--seed", str(seed)],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    if p.returncode:
        sys.exit("kpl failed: " + p.stderr.strip())
    rows = {q["tag"]: q for q in map(json.loads, p.stdout.splitlines())}
    with open(out) as f:
        return [(float(x), float(y), int(r)) for x, y, r in map(str.split, f)], rows


def trial(pfr, path, cfg, work):
    """Route a few rounds on a coarse grid.  -> cells that several nets still want, and nets without any way"""
    from .cli import add_planes
    cfg, b, r = dict(copy.deepcopy(cfg), grid_mm=COARSE), Board(path), cfg["router"]
    with QUIET, contextlib.redirect_stdout(io.StringIO()):      # stdout is shared by the threads
        add_planes(b, cfg)
        for z in b.zones:                           # the planes are not filled yet; the outline is close enough here
            if not z.rule:
                z.fills = {lay: list(b.outlines) for lay in z.layers}
        if not export(b, work, cfg)["nets"]:
            return dict(contested=0, blocked=0)
    p = subprocess.run([str(v) for v in (pfr, work, os.path.join(work, "routes.txt"), "--iters", ROUNDS, "--time", 90, "--pf", r["pf_start"],
                                         "--pf-mul", r["pf_mul"], "--pf-max", r["pf_max"], "--history", r["history"], "--via-cost", r["via_cost"],
                                         "--max-expand", r["max_expand"])], stderr=subprocess.PIPE, universal_newlines=True)
    rows = re.findall(r"conflict_cells (\d+) nets_in_conflict \d+ failed (\d+)", p.stderr)
    if p.returncode or not rows:
        sys.exit("pfr failed: " + p.stderr.strip())
    return dict(contested=int(rows[-1][0]), blocked=int(rows[-1][1]))


def difficulty(t, row):
    """For choosing: a connection without a way counts as 200 cells, a millimetre too far from a partner as 5"""
    return t["contested"] + 200 * t["blocked"] + 5 * row["near"]


def too_far(everything, ground, o, slack=1.0):
    """[(distance, goal, part, other part, net), ...] of the "near" goals that are missed by more than the slack"""
    out = []
    for p in everything:
        for q in p.pads if movable(p, o) == "yes" else []:
            for r in o["near"]:
                if q.net and q.net not in ground and matches(p.ref, r["part"]) and matches(q.net, r.get("nets", "*")):
                    d = [(math.hypot(q.x - t.x, q.y - t.y), f.ref) for f in everything if matches(f.ref, r["to"]) for t in f.pads if t.net == q.net]
                    if d and min(d)[0] > r["mm"] + slack:
                        out.append((round(min(d)[0], 1), r["mm"], p.ref, min(d)[1], q.net))
    return sorted(out, reverse=True)


FIGURES = ("wire %(wire).0f mm, crossings %(crossings)d, supply pins to capacitors %(decap).0f mm, "
           "too far from its partner %(near).0f mm, lined up %(aligned)d of %(parts)d")


def cmd_place(a, cfg):
    from .cli import binary, copy_rules
    kpl, pfr, src, t0 = binary("kpl"), binary("pfr"), os.path.abspath(a.board), time.time()
    out = os.path.abspath(a.output or os.path.splitext(src)[0] + "_placed.kicad_pcb")
    if out == src:
        sys.exit("the output must not overwrite the input board")
    stem, b = os.path.splitext(out)[0], Board(src)
    work = stem + "_kouroute"
    if b.tracks and not a.drop_tracks:
        sys.exit("the board has %d tracks and vias, which do not fit any more once parts move.\n"
                 "Place first and draw tracks afterwards, or add --drop-tracks to leave them out of the new board." % len(b.tracks))
    mov, info = problem(b, cfg, work)
    print("parts to place %(moving)d (%(mirrored)d mirrored groups), parts that stay %(staying)d" % info, flush=True)

    def one(seed):
        poses, rows = anneal(kpl, work, a.moves or max(20000, 1000 * info["groups"]), seed)
        path = os.path.join(work, "seed%d.kicad_pcb" % seed)
        write(b, mov, poses, path)
        copy_rules(src, path)
        return dict(seed=seed, path=path, now=rows["input"], new=rows["placed"])
    start = os.path.join(work, "input.kicad_pcb")
    write(b, mov, [(*p.mid, p.rot) for p in mov], start)
    copy_rules(src, start)
    with ThreadPoolExecutor(max(1, a.jobs)) as ex:
        res = list(ex.map(one, range(a.seed, a.seed + max(1, a.seeds))))
        print("    now:    " + FIGURES % res[0]["now"])
        for r in res:
            print("    seed %d: " % r["seed"] + FIGURES % r["new"], flush=True)
        good = [r for r in res if r["new"]["hard"] < 1e-6] or res
        tests = list(ex.map(lambda q: trial(pfr, q, cfg, os.path.splitext(q)[0] + "_grid"), [start] + [r["path"] for r in good]))
    print("trial routing, %d rounds (contested cells + connections without a way):" % ROUNDS)
    print("    now %(contested)d+%(blocked)d" % tests[0] + "".join(", seed %d: %d+%d" % (r["seed"], t["contested"], t["blocked"]) for r, t in zip(good, tests[1:])))
    best, test = min(zip(good, tests[1:]), key=lambda v: difficulty(v[1], v[0]["new"]))
    if os.path.dirname(out):
        os.makedirs(os.path.dirname(out), exist_ok=True)
    shutil.copyfile(best["path"], out)
    copy_rules(src, out)
    overlaps = best["new"]["hard"] > 1e-6
    figures = [dict({k: v for k, v in r.items() if k in ("wire", "crossings", "decap", "near", "aligned", "parts")}, **t)
               for r, t in ((best["now"], tests[0]), (best["new"], test))]
    with open(stem + "_result.json", "w") as f:
        json.dump(dict(info, seed=best["seed"], overlaps=overlaps, before=figures[0], after=figures[1], version=__version__,
                       seconds=round(time.time() - t0, 1)), f, indent=1, ensure_ascii=False)
    if not a.no_render:
        render_placement(b, parts(b), parts(Board(out)), {id(p.node) for p in mov}, stem + ".svg")
    print("\n%s\n  seed %d, %.0f s.  Look at %s, then run kouroute route." % (out, best["seed"], time.time() - t0, os.path.basename(stem) + ".svg"))
    far = too_far(parts(Board(out)), grounds(split_layers(b, cfg)[1]), cfg["place"])
    for d, goal, ref, other, net in far[:8]:
        print("  %s is %.1f mm from %s on %s; the goal was %g mm" % (ref, d, other, net, goal))
    if len(far) > 8:
        print("  and %d more parts are too far from their partner" % (len(far) - 8))
    if (test["blocked"], test["contested"]) > (tests[0]["blocked"], tests[0]["contested"]):
        print("  note: the placement you had looks easier to route than this one")
    if overlaps:
        print("  some parts still overlap: there is not enough room for them")
    return int(overlaps)

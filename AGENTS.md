# Routing a board with KouRoute: steps for AI agents

You were asked to route a KiCad board whose parts are already placed. (If you were also asked to place parts, do step 3b as well.) Follow these steps in order. Talk to the person in their own language.
Run every command from this folder (the KouRoute folder), and give the full path of the board where it says `BOARD`.

## Rules

- Never change or overwrite the person's `.kicad_pcb` and `.kicad_pro`. Put every output in a new file.
- Do not move parts (except in step 3b, when the person asked for it), change the outline, or edit the design rules and net classes of the board. `net_rules` in the settings file only applies to this run: use it for widths the person gave you or agreed to, never for a spacing below the board's own rules.
- If you cannot get an answer to a question, keep the board's own values, go on, and list what you assumed in the report.
- Ask before you install anything outside this folder (KiCad, a compiler, Python).
- Report the numbers as they are. If connections are still open, say so. Do not order the board.

## 1. Set up

You need KiCad 10 or later (or 7 to 9 with the `pcbnew` Python module), Python 3.8 or later, a C compiler and make. In this folder:

```
python3 -m venv venv
venv/bin/pip install numpy
PYTHON=venv/bin/python sh tests/try.sh
```

Go on only if the last line starts with `OK`. If KiCad is not found, set `KICAD_CLI=/path/to/kicad-cli` (KiCad 7 to 9: `KICAD_PYTHON=/path/to/the/python/that/has/pcbnew`).

## 2. Look at the board

The `.kicad_pro` next to the `.kicad_pcb` holds the design rules. List what is on the board:

```
venv/bin/python - BOARD.kicad_pcb <<'PY'
import collections, sys
from kouroute.board import Board
b = Board(sys.argv[1])
xs, ys = zip(*[p for o in b.outlines for p in o])
print("size %.1f x %.1f mm, copper layers %s, tracks and vias already drawn %d, zones %s" % (max(xs) - min(xs), max(ys) - min(ys), b.copper,
      len(b.tracks), [(z.net, z.layers) for z in b.zones if not z.rule]))
print("design rules (.kicad_pro) found:", b.rules.found)
print("parts outside the outline:", sum(not (min(xs) < p.x < max(xs) and min(ys) < p.y < max(ys)) for p in b.pads), "pads")
for net, n in collections.Counter(p.net for p in b.pads if p.net).most_common():
    print("%4d pads  %-30s width %g, clearance %g, via %g, drill %g" % ((n, net) + tuple(b.rules.sizes(net))))
for p in b.pads:
    q = [v for polys in p.polys.values() for v in polys[0]]
    w, h = [max(c) - min(c) for c in zip(*q)] if q else (0, 0)
    if min(w, h) >= 1.5 and not p.drill:
        print("large pad %.1f x %.1f mm at (%.2f, %.2f), net %s" % (w, h, p.x, p.y, p.net))
PY
```

Stop and tell the person if it says that the outline is not closed, if parts are still outside it, or if the design rules were not found.

## 3. Ask before routing

Ask only what the person has not told you and the board does not show:

- Which nets should be a plane, and on which layer? (Usual for four layers: GND on `In1.Cu`.) Should the free space on the outer layers be filled with GND after routing (`pours`)?
- Which nets carry high current? KouRoute does not calculate current. Widths have to come from the person, and large currents need zones or wide tracks made in KiCad first.
- Are there fast signals or differential pairs (USB, camera, RF)? KouRoute does not match lengths. They should be drawn by hand first and kept with `--keep-tracks`.
- Are there large pads for heat or ground, such as the one under a QFN? KouRoute adds no vias for heat or current. Such a pad may end up joined by one thin track, and the DRC does not object. `via_in_pad` allows vias in pads (the board house must fill and cap them), but does not make sure that a large pad gets any. The person can put vias there in KiCad first and keep them with `--keep-tracks`, or add them afterwards.
- If tracks are already drawn: keep them (`--keep-tracks`) or route them again?

## 3b. Only if the person asked you to place parts

`kouroute place` moves small parts with two pads (capacitors, resistors) and leaves the rest, unless `large` in the settings names ICs, transistors and other large parts. It keeps every part on its side of the board. Never list connectors, mounting holes or pads for wires under `large`. Ask, if it is not clear:

- Which parts may move (`parts`), and which must stay (`stay`, or locked in KiCad)?
- Which small parts belong next to another part (`near`)? Look at the schematic or the net names for gate resistors, bootstrap capacitors, feedback dividers, crystal load capacitors, sense resistors and terminations, propose a list, and let the person confirm it. KouRoute cannot tell what a part is for.
- If large parts may move: which circuits belong together, where does the high current flow, what has to stay apart? Write that as `near`, `short` and `apart`, show the list to the person and let them confirm it. `examples/kouesc_hard/kouesc_hard_all.json` is an example.
- Which nets need wide copper (`wide`), from which parts to which, and how wide? KouRoute does not calculate the width: it has to come from the person. `place` prints how wide each strip became. Report every strip that is narrower than asked.
- Is the board symmetric on purpose (`mirror`)?
- If tracks are already drawn: may they be dropped (`--drop-tracks`)? They do not fit any more once parts move.

```
venv/bin/python kouroute place BOARD.kicad_pcb -c BOARD.kouroute.json -o BOARD_placed.kicad_pcb
```

The keys go under `"place"` in the settings file of step 4 ([docs/settings.md](docs/settings.md#placement)). Then:

- Look at `BOARD_placed.svg` (now on the left, new on the right) and show it to the person **before** routing. The decision is theirs.
- "the placement you had looks easier to route" means what it says: tell the person, and try another `--seed` or the old placement.
- Go on with `BOARD_placed.kicad_pcb` as the board in the steps below. The check "placement unchanged" in step 5 then compares with this board.

## 4. Route

Write a settings file next to the board, for example `BOARD.kouroute.json`. Leave out what the board already says. All keys are in [docs/settings.md](docs/settings.md#english).

```json
{
  "planes": {"GND": "In1.Cu"},
  "net_rules": [{"nets": ["VBAT", "+5V"], "width": 0.5}],
  "pours": [{"net": "GND", "layers": ["F.Cu", "B.Cu"]}]
}
```

```
venv/bin/python kouroute route BOARD.kicad_pcb -c BOARD.kouroute.json -o BOARD_routed.kicad_pcb
```

`-o` must not be the input board. Small boards take seconds, dense ones many minutes, so allow a long timeout.

## 5. Read the result

`BOARD_routed_result.json` holds the counts, `BOARD_routed_drc.json` KiCad's report, and `BOARD_routed.svg` a picture of every layer. The exit code is 0 when `unconnected` and `routing_errors` are both 0, otherwise 1. `BOARD_routed_kouroute/` holds logs and can be deleted.

Check this even when every count is 0:

```
venv/bin/python - BOARD.kicad_pcb BOARD_routed.kicad_pcb <<'PY'
import sys
from kouroute.board import Board
from kouroute.geometry import inside
a, b = Board(sys.argv[1]), Board(sys.argv[2])
place = lambda x: sorted((p.uid, round(p.x, 4), round(p.y, 4), p.net) for p in x.pads)
print("placement unchanged:", place(a) == place(b))
vias = [t for t in b.tracks if t.via]
for p in b.pads:
    q = next((polys[0] for polys in p.polys.values()), [(0, 0)])
    if min(max(c) - min(c) for c in zip(*q)) >= 1.5 and not p.drill:
        print("large pad at (%.2f, %.2f), net %s: %d vias in it" % (p.x, p.y, p.net, sum(inside(*v.pts[0], q) for v in vias)))
PY
```

- Look at the picture (convert the SVG to PNG if you cannot open it), above all at the power nets and the large pads.
- Warnings that were there before routing, such as `lib_footprint_issues`, are not from the router. `venv/bin/python kouroute drc BOARD.kicad_pcb` counts them on the original; it writes `BOARD_drc.json` next to it, so run it on a copy.
- KiCad rewrites the copy of the `.kicad_pro` that belongs to the routed board, so that file may look different. The original stays as it was.

If connections are open, try these in order, each into a new output file:

1. Give wide nets a smaller `retry_width`, if the person agrees to thinner tracks near narrow pins.
2. Raise `router.iterations`, `router.time_limit_s` and `cycles`.
3. Tell the person where it is crowded (the positions are under `unconnected_items` in the report). Moving parts there, or adding layers, helps most. That is their decision.

If `other_errors` is not 0, compare with the line "errors before routing": those were there before, and usually come from placement or footprints.

## 6. Report

Tell the person:

- the path of the routed board, and that the original is unchanged
- open connections, routing errors, other errors and warnings, as numbers
- the settings you chose, why, and what you assumed without an answer
- if you placed parts: which ones, the picture, and that noise, heat and current loops were not considered
- large pads for heat or ground that have no vias
- what to check in KiCad: run the DRC again, look at the width of power and high-current tracks, at large pads and at fast signals, and look over every layer before ordering

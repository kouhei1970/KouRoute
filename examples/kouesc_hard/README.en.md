# Hard example: the KouESC placement

> **Untested. Not manufacturing data.**
> This board has never been built or powered, and its high-current copper is missing. Do not order it, and do not connect a motor or a battery to it.

[日本語](README.md)

This is KouESC, a motor controller for four motors that the author is still designing, with its tracks and copper areas removed. Parts are packed on both sides, which makes it a hard exercise for KouRoute.

![The routed result](result.svg)

## Files

| File | Contents |
|---|---|
| `kouesc_hard.kicad_pcb`, `.kicad_pro` | the board before routing, and its design rules |
| `kouesc_hard.json` | settings for KouRoute |
| `result.svg` | a picture of the result of the command below |
| `result.json` | the numbers of that result |

- 45×61.5 mm including the tabs for the connectors, 6 layers, 331 footprints, 1099 pads.
- GND is a plane on the first inner layer; tracks use the other five.

## Run it

First set up KouRoute as described under [Install](../../README.en.md#install) (build and numpy). Then, in the KouRoute folder:

```
venv/bin/python kouroute route examples/kouesc_hard/kouesc_hard.kicad_pcb -c examples/kouesc_hard/kouesc_hard.json -o out/kouesc_hard_routed.kicad_pcb
```

The result appears in the folder `out`.

## Result

Run on 26 December 2026. With every version, 499 open connections became 0, with 0 DRC errors.

| KiCad | Computer | Tracks | Vias | Warnings | Time |
|---|---|---|---|---|---|
| 11.0.0 development build (nightly of 25 December) | Mac Studio (M3 Ultra) | 7493 | 754 | 398 | 268 s |
| 10.0.9 | Mac Studio (M3 Ultra) | 7493 | 754 | 398 | 269 s |
| 10.0.8 | Linux, 4 cores | 7428 | 756 | 398 | 399 s |
| 9.0.8 | Linux, 4 cores | 7428 | 756 | 223 | 401 s |
| 8.0.8 | Linux, 4 cores | 7428 | 756 | 223 | 404 s |
| 7.0.11 | Linux, 4 cores | 7309 | 750 | 223 | 406 s |

- The picture and `result.json` are from the run with 7.0.11.
- 199 of the warnings say that a footprint library is missing; the rest say that silkscreen overlaps copper. Both come from the placement, not from the routing.
- The search stops on a time limit, so the tracks, and even the number of open connections, can differ between runs and computers.
- The settings allow vias in pads (`via_in_pad`). To build such a board, those vias must be filled and capped.
- **Large pads without vias**: about half of the 48 pads of 1.5 mm square or more have no via in them. The DRC does not object, but this is not enough for heat or high current.

## What is missing

- **The high-current copper**: the wide areas from the battery to the FETs and on to the motors were removed. The 0.3 mm tracks in the result only show that the nets can be joined; they cannot carry motor current.
- Schematic, parts list, fabrication files and firmware
- Silkscreen text and logo

## Where the footprints come from

- Resistors, capacitors, ICs and connectors use footprints from the official KiCad libraries, which are [licensed under CC-BY-SA 4.0 with an exception for use in designs](https://www.kicad.org/libraries/license/index.html). If you extract them and pass them on as a library, CC-BY-SA 4.0 applies.
- The four kinds whose names start with `KouESC:` (FET, inductor, mounting hole, programming pads) were made by the author from datasheet dimensions. They have not been checked against real parts.
- No 3D models are included; the file only names the models that come with KiCad.

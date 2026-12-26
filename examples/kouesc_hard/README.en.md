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

In the KouRoute folder:

```
python3 kouroute route examples/kouesc_hard/kouesc_hard.kicad_pcb -c examples/kouesc_hard/kouesc_hard.json
```

## Result

Run on 26 December 2026 with KiCad 7.0.11 (Ubuntu 24.04, 4 cores). Not tried with KiCad 10 or 11 yet.

- **Open connections**: 499 before, 0 after
- **DRC errors**: 0. Of the 223 warnings, 199 say that a footprint library is missing and 24 that silkscreen overlaps copper.
- **Tracks and vias**: 7309 tracks, 750 vias
- **Time**: about 6 min 50 s

- The search stops on a time limit, so the tracks, and even the number of open connections, can differ between runs and computers.
- The settings allow vias in pads (`via_in_pad`). To build such a board, those vias must be filled and capped.

## What is missing

- **The high-current copper**: the wide areas from the battery to the FETs and on to the motors were removed. The 0.3 mm tracks in the result only show that the nets can be joined; they cannot carry motor current.
- Schematic, parts list, fabrication files and firmware
- Silkscreen text and logo

## Where the footprints come from

- Resistors, capacitors, ICs and connectors use footprints from the official KiCad libraries, which are [licensed under CC-BY-SA 4.0 with an exception for use in designs](https://www.kicad.org/libraries/license/index.html). If you extract them and pass them on as a library, CC-BY-SA 4.0 applies.
- The four kinds whose names start with `KouESC:` (FET, inductor, mounting hole, programming pads) were made by the author from datasheet dimensions. They have not been checked against real parts.
- No 3D models are included; the file only names the models that come with KiCad.

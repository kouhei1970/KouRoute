"""KiCad 7 to 9 only: refill zones and run the DRC through the pcbnew module, and write the report as JSON in the form
that kicad-cli of KiCad 10 uses.  Runs as a program of its own, because it may need KiCad's own Python.

usage: python swig.py BOARD REPORT.json [--save-board]
"""
import collections
import json
import os
import re
import sys

ERROR = re.compile(r";\s*(?:Severity:\s*)?error\b")      # KiCad 7: "; Severity: error", later versions: "; error"
ESCAPES = {"slash": "/", "backslash": "\\", "lt": "<", "gt": ">", "colon": ":", "dblquote": '"', "quote": "'",
           "bar": "|", "comma": ",", "dollar": "$", "space": " ", "tab": "\t", "return": "\n", "brace": "{"}
ITEM = re.compile(r"@\(([-\d.]+) mm, ([-\d.]+) mm\): (.*)")


def parse(text):
    """KiCad's text report -> {"violations": [...], "unconnected_items": [...]}"""
    if "** Drc report" not in text or "unconnected pads **" not in text:
        sys.exit("cannot read KiCad's DRC report; this KiCad version is not supported")
    out = {"violations": [], "unconnected_items": []}
    for blk in re.split(r"\n(?=\[)", text):
        if blk.startswith("["):
            v = {"type": blk[1:blk.find("]")], "severity": "error" if ERROR.search(blk) else "warning",
                 "items": [{"uuid": "", "description": d, "pos": {"x": float(x), "y": float(y)}} for x, y, d in ITEM.findall(blk)]}
            out["unconnected_items" if v["type"] == "unconnected_items" else "violations"].append(v)
    return out


def net_of(desc):
    """"Track [NET] on F.Cu, length ..." -> NET.  The name itself may hold brackets, as in DATA[0]."""
    m = re.search(r"\[(.*)\] (?:on|of)\b", desc)
    return m.group(1) if m else ""


def report_name(net):
    """KiCad stores some characters as {name}; the report shows them as they are."""
    return re.sub(r"\{(\w+)\}", lambda m: ESCAPES.get(m.group(1), m.group(0)), net)


def main(path, report, save=False):
    import pcbnew
    board = pcbnew.LoadBoard(path)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    units = pcbnew.EDA_UNITS_MM if hasattr(pcbnew, "EDA_UNITS_MM") else pcbnew.EDA_UNITS_MILLIMETRES
    if not pcbnew.WriteDRCReport(board, report + ".txt", units, True):
        sys.exit("KiCad could not run its design rule check")
    with open(report + ".txt", encoding="utf-8", errors="replace") as f:
        res = parse(f.read())
    os.remove(report + ".txt")
    by_net = collections.defaultdict(list)          # the text report has no identifiers: find the items again by place
    for t in board.GetTracks():
        by_net[report_name(t.GetNetname())].append([t, t.GetClass() == "PCB_VIA", False])
    for v in res["violations"]:
        for i in v["items"]:
            kind = i["description"].split()[0]
            if kind not in ("Track", "Via", "Arc"):
                continue
            pt = pcbnew.VECTOR2I(pcbnew.FromMM(i["pos"]["x"]), pcbnew.FromMM(i["pos"]["y"]))
            for r in by_net.get(net_of(i["description"]), []):
                t = r[0]
                if not r[2] and r[1] == (kind == "Via") and (
                        t.GetPosition() == pt or (not r[1] and (t.GetEnd() == pt or t.HitTest(pt, pcbnew.FromMM(0.01))))):
                    i["uuid"], r[2] = t.m_Uuid.AsString(), True
                    break
    if save:
        pcbnew.SaveBoard(path, board)
    with open(report, "w", encoding="utf-8") as f:
        json.dump(res, f)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], "--save-board" in sys.argv[3:])

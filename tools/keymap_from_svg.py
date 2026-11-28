#!/usr/bin/python3
# SPDX-FileCopyrightText: 2026 Trent Hardesty
# SPDX-License-Identifier: GPL-3.0-or-later

"""Extract the key -> matrix-cell map from a Polychromatic devicemap SVG.

Polychromatic's per-key editor locates keys by element id `x{col}-y{row}` and each
LED group embeds its own printed label, so the map is fully machine-readable --
no manual calibration needed.

The Blade devicemaps number columns 1..15; matrix column 0 exists in OpenRazer
but has no physical key, so SVG column N == matrix column N (verified on hardware).

    razer-keymap                 # print the grid as ASCII
    razer-keymap --json          # emit keymap JSON
    razer-keymap --write         # write ~/.config/razer-layouts/keymap.json
"""
import argparse
import json
import os
import re
import sys

SVG = os.environ.get(
    "RAZER_DEVMAP",
    "/usr/share/polychromatic/devicemaps/blade_16_2023_en_US.svg")
OUT = os.path.expanduser("~/.config/razer-layouts/keymap.json")

ID_RE = re.compile(r"^x(\d+)-y(\d+)$")
TRANS_RE = re.compile(r"translate\(\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*\)")


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def parse(svg_path=SVG):
    """Walk the SVG properly: each <g class="LED" id="xC-yR"> holds its own label.

    Regex-slicing the raw text mis-assigns labels whenever a key group contains a
    nested <g> (that is what put left-alt and space in the wrong cells once).
    """
    import xml.etree.ElementTree as ET

    root = ET.parse(svg_path).getroot()
    keys = []
    for g in root.iter():
        if _local(g.tag) != "g" or (g.get("class") or "") != "LED":
            continue
        m = ID_RE.match(g.get("id") or "")
        if not m:
            continue
        col, row = int(m.group(1)), int(m.group(2))
        tr = TRANS_RE.search(g.get("transform") or "")
        x, y = (float(tr.group(1)), float(tr.group(2))) if tr else (0.0, 0.0)
        texts = []
        for t in g.iter():
            if _local(t.tag) == "text":
                txt = "".join(t.itertext()).strip()
                if txt:
                    texts.append(txt)
        keys.append({"col": col, "row": row, "label": " / ".join(texts),
                     "x": round(x, 2), "y": round(y, 2)})
    keys.sort(key=lambda k: (k["row"], k["col"]))
    return keys

def grid(keys, rows=6, cols=16):
    cell = {}
    for k in keys:
        cell[(k["row"], k["col"])] = k["label"]
    lines = []
    for r in range(rows):
        lines.append(" ".join(f"{cell.get((r, c), '·'):^5}" for c in range(cols)))
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true", help="print keymap JSON")
    ap.add_argument("--write", action="store_true", help="write the keymap JSON")
    ap.add_argument("--svg", default=SVG)
    args = ap.parse_args()

    keys = parse(args.svg)
    if not keys:
        sys.exit("no LED groups found -- SVG format changed?")

    if args.json or args.write:
        blob = {"source": os.path.basename(args.svg), "rows": 6, "cols": 16, "keys": keys}
        text = json.dumps(blob, indent=1)
        if args.write:
            os.makedirs(os.path.dirname(OUT), exist_ok=True)
            with open(OUT, "w") as fh:
                fh.write(text)
            print(f"wrote {OUT}  ({len(keys)} keys)")
        if args.json:
            print(text)
        return

    print(f"{len(keys)} keys mapped from {os.path.basename(args.svg)}")
    print(f"{6 * 16 - len(keys)} of 96 matrix cells unused\n")
    print(grid(keys))


if __name__ == "__main__":
    main()

"""Cell templates for the in-browser recording reader (tools/expert_reader.js).

Each template is a GxG grid of mean RGB over the central part of a 45 px cell, computed from the client's
sprites (the media JAR is read as a zip, never redistributed): scale-free, so one set serves any video
scale. Classes: coins 0-3 and gems 4-5 (every animation frame, composited over the board background),
chest quadrants (6) and empty board (7).

python tools/expert_templates.py --art ordinary [--grid 5] > templates.json
"""
import argparse
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from thbot.sprites import CELL, SpriteJar  # noqa: E402

LO, HI = 6, 39          # central 33x33 of the 45 px cell (the cursor frame and neighbours stay out)


def grid_means(im, g):
    sub = im[LO:HI, LO:HI]
    n = sub.shape[0]
    edges = np.linspace(0, n, g + 1).round().astype(int)
    out = []
    for a in range(g):
        for b in range(g):
            out.extend(sub[edges[a]:edges[a + 1], edges[b]:edges[b + 1]].reshape(-1, 3).mean(0).tolist())
    return [round(x, 1) for x in out]


def templates(art_name, g=5):
    jar = SpriteJar()
    a = jar.art(art_name)
    ox, oy = a.origin
    out = []
    bgcells = [a.bg[oy + r * CELL:oy + (r + 1) * CELL, ox + c * CELL:ox + (c + 1) * CELL] for r in range(8) for c in range(8)]
    bgmean = np.mean(bgcells, axis=0)
    for k, strip in enumerate(a.pieces):
        for f in range(strip.shape[0]):
            sp = strip[f]
            al = sp[..., 3:4] / 255.0
            im = sp[..., :3] * al + bgmean * (1 - al)
            out.append({"cls": k, "v": grid_means(im, g)})
    for chs in a.chests:
        for f in range(chs.shape[0]):
            ch = chs[f]
            al = ch[..., 3:4] / 255.0
            for y in (0, CELL):
                for x in (0, CELL):
                    q = ch[y:y + CELL, x:x + CELL]
                    qa = al[y:y + CELL, x:x + CELL]
                    im = q[..., :3] * qa + bgmean * (1 - qa)
                    out.append({"cls": 6, "v": grid_means(im, g)})
    for im in bgcells[::3]:
        out.append({"cls": 7, "v": grid_means(im, g)})
    return {"art": art_name, "grid": g, "lo": LO / CELL, "hi": HI / CELL, "templates": out}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--art", default="ordinary")
    ap.add_argument("--grid", type=int, default=5)
    a = ap.parse_args()
    json.dump(templates(a.art, a.grid), sys.stdout, separators=(",", ":"))


if __name__ == "__main__":
    main()

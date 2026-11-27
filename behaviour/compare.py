"""Summarise and sanity-check decision-model promo tables in data/behaviour/*.json."""
from __future__ import annotations

import collections
import json
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def mean_by(rows, *keys):
    g = collections.defaultdict(list)
    for r in rows:
        g[tuple(r[k] for k in keys)].append(r["p"])
    return {k if len(k) > 1 else k[0]: round(st.mean(v), 3) for k, v in sorted(g.items())}


def checks(d):
    v = mean_by(d["visit"], "deal", "promo")
    dist = mean_by(d["visit"], "dist")
    pad = mean_by(d["padding"], "gap")
    bogo = mean_by(d["bogo"], "deal")
    hh = mean_by(d["bogo"], "hh")
    return {
        "multibuy lifts most under bogo": v[("multibuy", "bogo_half")] - v[("multibuy", "none")]
        > v[("neutral", "bogo_half")] - v[("neutral", "none")],
        "threshold prefers spend50 over bogo": v[("threshold", "spend50_save10")] > v[("threshold", "bogo_half")],
        "closer store -> more visits": dist[1] > dist[6],
        "smaller gap -> more padding": pad[2.5] > pad[13.5],
        "multibuy > neutral on 2nd unit": bogo["multibuy"] > bogo["neutral"],
        "bigger household -> more 2nd units": hh[4] > hh[1],
    }


def main(paths):
    for p in paths:
        d = json.loads(Path(p).read_text())
        print("==", d["model"])
        print(" visit by deal x promo:", mean_by(d["visit"], "deal", "promo"))
        print(" visit by distance:", mean_by(d["visit"], "dist"))
        print(" padding by gap:", mean_by(d["padding"], "gap"))
        print(" bogo by deal:", mean_by(d["bogo"], "deal"), "by hh:", mean_by(d["bogo"], "hh"))
        c = checks(d)
        print(f" sanity {sum(c.values())}/{len(c)}:", {k: ok for k, ok in c.items()})


if __name__ == "__main__":
    main(sys.argv[1:] or sorted(str(p) for p in (ROOT / "data" / "behaviour").glob("*.json")))

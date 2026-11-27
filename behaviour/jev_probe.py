"""Ask a Jev-style System One decision model how archetypal shoppers respond to each promotion.

Model: chaoliangUNSW/Jev-Style-2B-Decision-v4 (Apache-2.0, distilled from TypeSafe Jev), run
locally on CPU through its llama.cpp scorer. Each call returns a calibrated probability for a
true/false question about a JSON state. We query a small grid of shopper archetypes and save the
table to data/behaviour/jev_choices.json; the simulator reads the table and never calls the model.

Usage: JEV_STYLE_DIR=/path/to/Jev-Style-2B-Decision-v4-GGUF python -m behaviour.jev_probe
"""
from __future__ import annotations

import itertools
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "behaviour" / "jev_choices.json"

DEAL = {
    "threshold": "likes hitting a spend threshold to unlock a discount",
    "multibuy": "likes multi-buy deals and stocking up when the second item is cheaper",
    "neutral": "rarely pays attention to store promotions",
}
SENS = {"low": "not very price sensitive", "high": "very price sensitive, keeps the grocery bill low"}
PROMO = {
    "none": "No special promotion this week.",
    "spend50_save10": "Spend $50 or more in one trip and save $10 at checkout.",
    "bogo_half": "Buy one, get the second item half price on dairy, bakery, snacks, beverages and frozen food.",
}


def shopper(deal, hh, sens, dist=None):
    s = {"household_size": hh, "price_sensitivity": SENS[sens], "promotion_attitude": DEAL[deal],
         "usual_trips_per_week": 0.85, "typical_trip_spend_usd": 30}
    if dist is not None:
        s["distance_to_store_km"] = dist
    return s


def main() -> int:
    model_dir = os.environ.get("JEV_STYLE_DIR")
    if not model_dir:
        raise SystemExit("Set JEV_STYLE_DIR to the local Jev-Style runtime and model directory.")
    sys.path.insert(0, model_dir)
    from jev_style_decision_gguf import JevStyleDecisionGGUF  # noqa: E402

    t0 = time.time()
    eng = JevStyleDecisionGGUF(model_dir=model_dir,
                               quant="Q4_K_M", n_gpu_layers=0, threads=os.cpu_count())
    out = {"model": "chaoliangUNSW/Jev-Style-2B-Decision-v4 (Q4_K_M GGUF)", "visit": [], "padding": [], "bogo": []}
    try:
        for deal, hh, sens, dist in itertools.product(DEAL, (1, 2, 4), SENS, (1, 3, 6)):
            for promo, text in PROMO.items():
                state = {"shopper": shopper(deal, hh, sens, dist), "store_promotion_this_week": text,
                         "days_since_last_trip": 6}
                r = eng.decide(state, "Will this shopper make a trip to the grocery store this week?")
                out["visit"].append(dict(deal=deal, hh=hh, sens=sens, dist=dist, promo=promo,
                                         p=r["probabilities"]["true"]))
        for deal, sens, basket in itertools.product(DEAL, SENS, (36.5, 40.5, 44.5, 47.5)):
            state = {"shopper": shopper(deal, 2, sens), "store_promotion": PROMO["spend50_save10"],
                     "basket_total_at_checkout_usd": basket,
                     "cheapest_useful_item_to_reach_50_usd": round(50 - basket + 2, 2)}
            r = eng.decide(state, "Will this shopper go back and add an item to reach $50 before paying?")
            out["padding"].append(dict(deal=deal, sens=sens, basket=basket, gap=50 - basket,
                                       p=r["probabilities"]["true"]))
        for deal, sens, hh, (cat, price) in itertools.product(
                DEAL, SENS, (1, 4), (("dairy", 4.49), ("snacks", 5.99), ("beverages", 7.99), ("frozen", 8.49))):
            state = {"shopper": shopper(deal, hh, sens), "store_promotion": PROMO["bogo_half"],
                     "item_in_hand": {"category": cat, "unit_price_usd": price, "units_needed": 1}}
            r = eng.decide(state, "Will this shopper buy a second unit to get it half price?")
            out["bogo"].append(dict(deal=deal, sens=sens, hh=hh, category=cat, price=price,
                                    p=r["probabilities"]["true"]))
    finally:
        eng.close()
    out["seconds"] = round(time.time() - t0, 1)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1))
    print("DONE", len(out["visit"]), len(out["padding"]), len(out["bogo"]), out["seconds"], "s ->", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Ask hosted System One decision models how archetypal shoppers respond to each promotion.

Uses the OpenRouter Decisions API (POST https://openrouter.ai/api/alpha/decisions), which serves
TypeSafe Jev, Cloudflare Clef / Clef-flash, Liquid d1 and others behind one request shape. Each
call returns a calibrated probability for a yes/no ("noul") question about a JSON state.

The grid of archetypes, prompts and output schema match behaviour/jev_probe.py so models can be
compared. Output: data/behaviour/<model-slug>.json. The simulator only reads these tables.

Usage:
  OPENROUTER_API_KEY=... python -m behaviour.decision_probe --model cloudflare/clef-flash
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from behaviour.jev_probe import DEAL, PROMO, SENS, shopper

ROOT = Path(__file__).resolve().parents[1]
URL = os.environ.get("DECISIONS_URL", "https://openrouter.ai/api/alpha/decisions")


def endpoint(model: str) -> tuple[str, str, str | None]:
    """(url, model field, bearer token) for OpenRouter ids or Cloudflare Workers AI (cloudflare:clef-flash)."""
    if model.startswith("cloudflare:"):
        acct = os.environ["CLOUDFLARE_ACCOUNT_ID"]
        url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/@cf/cloudflare/{model.split(':', 1)[1]}"
        return url, model.split(":", 1)[1], os.environ.get("CLOUDFLARE_API_TOKEN")
    return URL, model, os.environ.get("OPENROUTER_API_KEY")


def ask(model: str, state: dict, instructions: str, retries: int = 4) -> float:
    url, name, key = endpoint(model)
    body = {"model": name, "state": state,
            "questions": {"q": {"type": "noul", "instructions": instructions}}}
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    if key:
        req.add_header("Authorization", f"Bearer {key}")
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                payload = json.loads(resp.read())
                payload = payload.get("result", payload)  # Workers AI wraps the System One body
                answer = payload["answers"]["q"]
                return float(answer["noul"])
        except Exception:  # noqa: BLE001 - retry transient API errors
            if attempt == retries - 1:
                raise
            time.sleep(2 ** attempt)
    raise RuntimeError("unreachable")


def jobs():
    for deal, hh, sens, dist in itertools.product(DEAL, (1, 2, 4), SENS, (1, 3, 6)):
        for promo, text in PROMO.items():
            state = {"shopper": shopper(deal, hh, sens, dist), "store_promotion_this_week": text,
                     "days_since_last_trip": 6}
            yield ("visit", dict(deal=deal, hh=hh, sens=sens, dist=dist, promo=promo), state,
                   "Will this shopper make a trip to the grocery store this week?")
    for deal, sens, basket in itertools.product(DEAL, SENS, (36.5, 40.5, 44.5, 47.5)):
        state = {"shopper": shopper(deal, 2, sens), "store_promotion": PROMO["spend50_save10"],
                 "basket_total_at_checkout_usd": basket,
                 "cheapest_useful_item_to_reach_50_usd": round(50 - basket + 2, 2)}
        yield ("padding", dict(deal=deal, sens=sens, basket=basket, gap=50 - basket), state,
               "Will this shopper go back and add an item to reach $50 before paying?")
    for deal, sens, hh, (cat, price) in itertools.product(
            DEAL, SENS, (1, 4), (("dairy", 4.49), ("snacks", 5.99), ("beverages", 7.99), ("frozen", 8.49))):
        state = {"shopper": shopper(deal, hh, sens), "store_promotion": PROMO["bogo_half"],
                 "item_in_hand": {"category": cat, "unit_price_usd": price, "units_needed": 1}}
        yield ("bogo", dict(deal=deal, sens=sens, hh=hh, category=cat, price=price), state,
               "Will this shopper buy a second unit to get it half price?")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    t0 = time.time()
    todo = list(jobs())
    with ThreadPoolExecutor(a.workers) as pool:
        ps = list(pool.map(lambda j: ask(a.model, j[2], j[3]), todo))
    out = {"model": a.model, "api": endpoint(a.model)[0].split("/accounts/")[0], "visit": [], "padding": [], "bogo": []}
    for (kind, meta, _, _), p in zip(todo, ps):
        out[kind].append({**meta, "p": p})
    out["seconds"] = round(time.time() - t0, 1)
    path = ROOT / "data" / "behaviour" / (a.model.replace("/", "__").replace(":", "__") + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1))
    print("DONE", a.model, len(todo), "calls", out["seconds"], "s ->", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

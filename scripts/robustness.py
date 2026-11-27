"""Compare weekly promotion decisions across seeds and behaviour tables."""

import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product

from shopfloor.agent.tools import ROOT
from shopfloor.behaviour import BehaviourTable
from shopfloor.rehearsal_config import load_config
from shopfloor.rehearse import run_report

MODELS = ("cloudflare__clef-flash", "cloudflare__clef", "jev_choices", "none")
SEEDS = (7, 11, 23, 42, 99)


def trial(pair):
    model, seed = pair
    config = load_config(ROOT / "examples/weekly_promo.yaml")
    behaviour = (None if model == "none" else
                 BehaviourTable(ROOT / "data" / "behaviour" / f"{model}.json", validate=True))
    report = run_report(replace(config, behaviour=behaviour), "offline", 15_000, 14, seed)
    return (model, seed, report["primary"]["estimate"]["lift"],
            report["guardrails"][0]["estimate"]["lift"], report["verdict"])


def render(rows):
    declines = sum(row[3] < -0.01 for row in rows)
    holds = sum(row[4] in ("Redesign", "Don't bother") for row in rows)
    lines = [
        "# Weekly promotion robustness", "",
        "Offline weekly_promo rehearsals use 15,000 generated shoppers per seed and 14 simulated days. "
        "Each model uses the same population calibration and seeds. jev_choices is Jev-Style 2B. "
        "The none model uses hand-set promotion response constants.", "",
        "| Behaviour model | Seed | Revenue lift | Margin lift | Verdict |",
        "| --- | ---: | ---: | ---: | --- |",
        *(f"| {model} | {seed} | {revenue:+.2%} | {margin:+.2%} | {verdict} |"
          for model, seed, revenue, margin, verdict in rows), "",
        f"{holds} of {len(rows)} runs returned Redesign or Don't bother, and {declines} of "
        f"{len(rows)} margin point estimates fell below the −1% tolerance. "
        + ("The decision to hold this offer held across all tested model and seed combinations. "
           if holds == len(rows) else
           "The decision to hold this offer varies across the tested model and seed combinations. ")
        + "These are sensitivity checks within one calibrated simulator, with matched seeds across "
          "models. They do not establish how real shoppers would respond.", "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    # A None table uses the simulator’s environment-based fallback.
    os.environ["SHOPFLOOR_BEHAVIOUR"] = "none"
    with ProcessPoolExecutor(max_workers=4) as executor:
        rows = list(executor.map(trial, product(MODELS, SEEDS)))
    output = render(rows)
    (ROOT / "docs/ROBUSTNESS.md").write_text(output)
    print(output, end="")

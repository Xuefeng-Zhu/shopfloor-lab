"""Query Minitaur-8B (Centaur family, trained on Psych-101 human choice data) for shopper choice probabilities.

Runs on a Kaggle T4x2 GPU notebook. For each prompt we read the next-token probabilities
after "You press <<" for the two response keys, and average over both key assignments
to cancel letter bias. Writes /kaggle/working/minitaur_choices.json.
"""
import itertools
import json
import time

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

MODEL = "marcelbinz/Llama-3.1-Minitaur-8B"
KEY_PAIRS = [("Q", "P"), ("P", "Q")]  # (yes_key, no_key), counterbalanced

DEAL = {
    "threshold": "You like hitting spend thresholds to unlock a discount.",
    "multibuy": "You like multi-buy deals and stocking up when a second item is cheaper.",
    "neutral": "You rarely pay attention to store promotions.",
}
SENS = {
    "low": "You are not very careful about prices.",
    "high": "You are very careful about prices and try to keep the grocery bill low.",
}
PROMO = {
    "none": "There is no special promotion this week.",
    "spend50_save10": "Spend $50 or more and save $10 at checkout.",
    "bogo_half": "Buy one, get the second item half price on dairy, bakery, snacks, beverages and frozen food.",
}


def persona(deal, hh, sens, dist):
    people = "You live alone." if hh == 1 else f"You shop for a household of {hh} people."
    return (f"{people} {SENS[sens]} {DEAL[deal]} "
            f"Your usual grocery store is {dist} km from your home.")


def visit_prompt(deal, hh, sens, dist, promo, yes, no):
    return (
        "In this task you decide each week whether to make a trip to your usual grocery store.\n"
        f"{persona(deal, hh, sens, dist)}\n"
        f"Press <<{yes}>> to go to the store this week or <<{no}>> to skip the trip this week.\n\n"
        f"This week's promotion: {PROMO[promo]} You press <<"
    )


def padding_prompt(deal, sens, basket, yes, no):
    gap = 50 - basket
    return (
        "In this task you are at the checkout of your grocery store and decide whether to add one more item.\n"
        f"{SENS[sens]} {DEAL[deal]}\n"
        "This week's promotion: spend $50 or more and save $10 at checkout.\n"
        f"Press <<{yes}>> to go back and add one more item you would use (about ${gap + 2:.0f}) "
        f"or <<{no}>> to pay for your basket as it is.\n\n"
        f"Your basket comes to ${basket:.2f}. You press <<"
    )


def bogo_prompt(deal, sens, hh, category, price, yes, no):
    people = "You live alone." if hh == 1 else f"You shop for a household of {hh} people."
    return (
        "In this task you decide how many units of an item to buy at the grocery store.\n"
        f"{people} {SENS[sens]} {DEAL[deal]}\n"
        "This week's promotion: buy one, get the second item half price.\n"
        f"Press <<{yes}>> to buy two units or <<{no}>> to buy just the one you came for.\n\n"
        f"You need one {category} item that costs ${price:.2f}. You press <<"
    )


def main():
    t0 = time.time()
    tok = AutoTokenizer.from_pretrained(MODEL)
    model = AutoModelForCausalLM.from_pretrained(MODEL, torch_dtype=torch.float16, device_map="auto")
    model.eval()
    ids = {k: tok.encode(k, add_special_tokens=False)[0] for k in ("Q", "P")}

    @torch.no_grad()
    def p_yes(builder):
        ps = []
        for yes, no in KEY_PAIRS:
            text = builder(yes, no)
            enc = tok(text, return_tensors="pt").to(model.device)
            logits = model(**enc).logits[0, -1].float()
            pair = torch.softmax(torch.stack([logits[ids[yes]], logits[ids[no]]]), 0)
            ps.append(pair[0].item())
        return sum(ps) / len(ps), ps

    out = {"model": MODEL, "visit": [], "padding": [], "bogo": []}
    for deal, hh, sens, dist in itertools.product(DEAL, (1, 2, 4), SENS, (1, 3, 6)):
        for promo in PROMO:
            p, raw = p_yes(lambda y, n: visit_prompt(deal, hh, sens, dist, promo, y, n))
            out["visit"].append(dict(deal=deal, hh=hh, sens=sens, dist=dist, promo=promo, p=p, raw=raw))
    for deal, sens, basket in itertools.product(DEAL, SENS, (36.5, 40.5, 44.5, 47.5)):
        p, raw = p_yes(lambda y, n: padding_prompt(deal, sens, basket, y, n))
        out["padding"].append(dict(deal=deal, sens=sens, basket=basket, gap=50 - basket, p=p, raw=raw))
    for deal, sens, hh, (cat, price) in itertools.product(
            DEAL, SENS, (1, 4), (("dairy", 4.49), ("snacks", 5.99), ("beverages", 7.99), ("frozen", 8.49))):
        p, raw = p_yes(lambda y, n: bogo_prompt(deal, sens, hh, cat, price, y, n))
        out["bogo"].append(dict(deal=deal, sens=sens, hh=hh, category=cat, price=price, p=p, raw=raw))
    out["seconds"] = time.time() - t0
    out["example_prompt"] = visit_prompt("threshold", 2, "high", 3, "spend50_save10", "Q", "P")
    json.dump(out, open("/kaggle/working/minitaur_choices.json", "w"), indent=1)
    print("DONE", len(out["visit"]), len(out["padding"]), len(out["bogo"]), round(out["seconds"]))


if __name__ == "__main__":
    main()

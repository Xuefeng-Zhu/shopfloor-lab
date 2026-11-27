"""Fit simulator baseline parameters from local Complete Journey CSVs."""

import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import brentq, minimize
from scipy.special import expit, logit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shopfloor import config as c
from shopfloor.population import population

PRICE_QUANTILES = [0, .05, .1, .2, .3, .4, .5, .6, .7, .8, .9, .95, 1]


def category_map(products):
    department = products.DEPARTMENT
    commodity = products.COMMODITY_DESC.fillna("")
    return pd.Series(np.select(
        [
            department.eq("FROZEN GROCERY") | commodity.str.match(r"FROZEN|FRZN|ICE CREAM"),
            department.eq("PRODUCE") | commodity.isin(["ORGANICS FRUIT & VEGETABLES", "DRIED FRUIT"]),
            department.eq("DAIRY DELI") | commodity.str.fullmatch(
                r"BUTTER|CANNED MILK|CHEESES?|EGGS|FLUID MILK PRODUCTS|MARGARINES|"
                r"MILK BY-PRODUCTS|MISC\. DAIRY|YOGURT"
            ),
            department.isin(["PASTRY", "GRO BAKERY"]) | commodity.str.match(
                r"BAKED |BREAD$|BAKING MIXES|REFRGRATD DOUGH"
            ),
            commodity.str.contains(r"SNACK|CANDY|COOKIES|CRACKERS|RICE CAKES"),
            department.eq("SPIRITS") | commodity.str.contains(
                r"BEVERAGE|JUICE|DRINK|COFFEE$|COFFEE SHOP|TEAS|WATER|"
                r"BEERS/ALES|WINE|LIQUOR|NEW AGE|DRNK MX|COCOA MIXES"
            ),
            department.isin(["COSMETICS", "HBC"]) | commodity.str.contains(
                r"PERSONAL CARE|DEODORANTS|HAIR CARE|FACIAL PRODUCTS|ORAL HYGIENE|"
                r"SHAVING|SOAP -|SUNTAN|FEMININE HYGIENE|BABY HBC|DIAPERS"
            ),
            department.eq("HOUSEWARES") | commodity.str.contains(
                r"HOUSEWARES|HOUSEHOLD|TISSUE|FACIAL TISS/|PAPER TOWELS|BLEACH|AIR CARE|"
                r"DETERGENTS|LAUNDRY|TRSH BG|BROOMS|COOKWARE|FOILWARE|DINNERWARE"
            ),
        ],
        ["frozen", "produce", "dairy", "bakery", "snacks", "beverages",
         "personal care", "household"],
        default="",
    ), index=products.index)


def fit_items(trips, sizes):
    sample = trips.join(sizes.rename("size"), on="household_key").dropna(subset=["size"])
    grouped = sample.groupby("size")["items"].agg(["sum", "size"])
    design = np.column_stack([np.ones(len(grouped)), grouped.index])
    totals, counts = grouped["sum"].to_numpy(), grouped["size"].to_numpy()

    def objective(coefficients):
        rate = design @ coefficients
        return np.sum(counts * rate - totals * np.log(rate)), design.T @ (counts - totals / rate)

    result = minimize(objective, [3., 1.], jac=True, method="L-BFGS-B",
                      bounds=[(1e-6, None), (0, None)])
    if not result.success:
        raise RuntimeError(result.message)
    return result.x.tolist()


def fit_visits(daily, days, households, beta):
    probabilities = daily.groupby("household_key").size().reindex(households, fill_value=0) / len(days)
    rates = daily.DAY.mod(7).value_counts().reindex(range(7), fill_value=0)
    day_effects = logit(rates / (days.to_series().mod(7).value_counts() * len(households)))
    day_effects -= day_effects.mean()
    logits = logit(probabilities.clip(0.5 / len(days), 1 - 0.5 / len(days)))

    rng = np.random.default_rng(412)
    cohort = [s for s in population(60000, rng, deal_beta=tuple(beta))
              if s.distance_km < c.CATCHMENT_KM]
    offsets = np.array([
        c.DISTANCE_COEFFICIENT * s.distance_km
        + c.VISIT_PRICE_COEFFICIENT * s.price_sensitivity
        + s.deal_proneness * c.THRESHOLD_APPEAL * (1 if s.deal_type == "threshold" else 0.2)
        for s in cohort
    ])
    noise_sd = np.hypot(c.WEATHER_SD, c.VISIT_NOISE_SD)
    habit_sd = np.sqrt(max(0, logits.var(ddof=0) - offsets.var()))
    residual = offsets + rng.normal(0, np.hypot(noise_sd, habit_sd), len(cohort))
    utility = residual[:, None] + day_effects.to_numpy()
    mean = brentq(lambda habit: expit(habit + utility).mean() - probabilities.mean(), -30, 30)
    return float(mean), float(habit_sd), day_effects.tolist(), probabilities


def distribution(values):
    return {"mean": float(values.mean()), "median": float(values.median()),
            "p10": float(values.quantile(.1)), "p90": float(values.quantile(.9))}


def calibrate(directory):
    products = pd.read_csv(directory / "product.csv", usecols=[
        "PRODUCT_ID", "DEPARTMENT", "COMMODITY_DESC",
    ]).set_index("PRODUCT_ID")
    products["category"] = category_map(products)
    demographics = pd.read_csv(directory / "hh_demographic.csv", dtype={"HOUSEHOLD_SIZE_DESC": str},
                               usecols=["household_key", "HOUSEHOLD_SIZE_DESC"]).set_index("household_key")
    lines = pd.read_csv(directory / "transaction_data.csv", usecols=[
        "household_key", "BASKET_ID", "DAY", "PRODUCT_ID", "QUANTITY", "SALES_VALUE",
        "RETAIL_DISC", "COUPON_DISC",
    ])
    days = pd.RangeIndex(lines.DAY.min(), lines.DAY.max() + 1)
    households = lines.household_key.unique()
    lines = lines.join(products, on="PRODUCT_ID")
    excluded = lines.DEPARTMENT.str.contains(
        r"KIOSK|PHARMACY|^RX$|MISC|COUP/|^\s*$", na=True
    ) | lines.COMMODITY_DESC.isin(["COUPON/MISC ITEMS", "BOTTLE DEPOSITS", "PROPANE"])
    lines = lines.loc[~excluded & lines.QUANTITY.gt(0) & lines.SALES_VALUE.ge(0)].copy()
    lines["deal_spend"] = lines.SALES_VALUE.where(
        lines.RETAIL_DISC.lt(0) | lines.COUPON_DISC.lt(0), 0
    )
    trips = lines.groupby(["household_key", "BASKET_ID"], as_index=False).agg(
        DAY=("DAY", "first"), items=("QUANTITY", "sum"), spend=("SALES_VALUE", "sum")
    )
    daily = trips[["household_key", "DAY"]].drop_duplicates()
    spend = lines.groupby("household_key")[["SALES_VALUE", "deal_spend"]].sum()
    deal_shares = spend.deal_spend / spend.SALES_VALUE.where(spend.SALES_VALUE.gt(0))
    deal_mean, deal_variance = deal_shares.mean(), deal_shares.var(ddof=0)
    concentration = deal_mean * (1 - deal_mean) / deal_variance - 1
    beta = [float(deal_mean * concentration), float((1 - deal_mean) * concentration)]
    habit_mean, habit_sd, day_effects, probabilities = fit_visits(daily, days, households, beta)

    mapped = lines.loc[lines.category.ne("")].copy()
    mapped["unit_price"] = (mapped.SALES_VALUE - mapped.RETAIL_DISC) / mapped.QUANTITY
    category_spend = mapped.groupby("category").SALES_VALUE.sum()
    shares = category_spend / category_spend.sum()
    # Weight each price by the number of units sold and clip sparse tails.
    price_levels = mapped.groupby(["category", "unit_price"]).QUANTITY.sum()
    prices = {}
    for name, levels in price_levels.groupby(level="category"):
        cumulative = levels.cumsum() / levels.sum()
        prices[name] = np.interp(
            [.01, *PRICE_QUANTILES[1:-1], .99], cumulative,
            levels.index.get_level_values("unit_price"),
        )
    sizes = demographics.HOUSEHOLD_SIZE_DESC.str.rstrip("+").astype(int)
    base, slope = fit_items(trips, sizes)
    size_probabilities = sizes.value_counts(normalize=True).reindex(range(1, 6), fill_value=0)
    histogram, edges = np.histogram(trips.spend, bins=np.arange(61))
    return {
        "households": len(households), "days": len(days), "trips": len(trips),
        "targets": {
            "trips_per_week": float(7 * probabilities.mean()),
            "baskets_per_week": 7 * len(trips) / (len(days) * len(households)),
            "items_per_trip": float(trips["items"].mean()),
            "spend_per_trip": distribution(trips.spend),
        },
        "daily_trip_probability": distribution(probabilities),
        "visit_habit_mean": habit_mean, "visit_habit_sd": habit_sd, "day_effects": day_effects,
        "base_items": base, "items_per_person": slope,
        "household_size_probabilities": size_probabilities.tolist(),
        "deal_proneness_beta": beta,
        "unit_price_quantiles": PRICE_QUANTILES,
        "categories": {
            name: {"spend_share": float(shares[name]), "affinity": float(np.log(shares[name])),
                   "unit_price_p10": float(prices[name][PRICE_QUANTILES.index(.1)]),
                   "unit_price_p90": float(prices[name][PRICE_QUANTILES.index(.9)]),
                   "unit_prices": prices[name].tolist()}
            for name, *_ in c.CATEGORIES
        },
        "mapped_spend_fraction": float(category_spend.sum() / trips.spend.sum()),
        "trip_spend_histogram": {
            "edges": edges.tolist(),
            "density": (histogram / len(trips)).tolist(),
        },
    }


if __name__ == "__main__":
    source = Path(os.environ.get("DUNNHUMBY_DIR", "/workspace/work/dunnhumby"))
    output = ROOT / "data" / "calibration.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(calibrate(source), indent=2, allow_nan=False) + "\n")

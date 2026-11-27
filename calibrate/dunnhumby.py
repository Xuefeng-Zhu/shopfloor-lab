"""Fit simulator baseline parameters from local Complete Journey CSVs."""

import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import brentq, minimize, root
from scipy.special import betainc, expit, gammainc, logit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shopfloor import config as c
from shopfloor.behaviour import DEFAULT_TABLE, BehaviourTable, visit_archetype
from shopfloor.choice import category_probabilities, visit_base_utility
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


def fit_basket_dispersion(trips, sizes, base, slope):
    # Fit the variance of counts above one. Remove the sampling variance
    # in each observed household mean before estimating persistent variation.
    stats = trips.assign(extra=trips["items"] - 1).groupby("household_key").extra.agg(
        ["mean", "var", "size"]
    ).dropna()
    household_sizes = sizes.reindex(stats.index).fillna(sizes.mean())
    expected = base + slope * household_sizes - 1
    sampling_variance = stats["var"] / stats["size"]
    relative_mean = stats["mean"] / expected
    between = max(0, relative_mean.var(ddof=0) - (sampling_variance / expected**2).mean())
    scale_sd = np.sqrt(np.log1p(between / relative_mean.mean()**2))
    within = (stats["var"] - stats["mean"]).sum()
    squared_means = (stats["mean"]**2 - sampling_variance).sum()
    return float(scale_sd), float(max(0, within / squared_means))


def fit_category_mix(mapped, prices, shares, mean_spend, cohort, base, slope, dispersion):
    names = [name for name, *_ in c.CATEGORIES]
    target = np.array([shares[name] for name in names])
    household_spend = mapped.groupby(["household_key", "category"]).SALES_VALUE.sum().unstack(
        fill_value=0
    ).reindex(columns=names, fill_value=0)
    observed = household_spend.div(household_spend.sum(axis=1).replace(0, np.nan), axis=0)
    spread = observed.var(ddof=0).sum()
    rng = np.random.default_rng(533)
    cohort = cohort[::10]
    sensitivity = np.array([shopper.price_sensitivity for shopper in cohort])[:, None, None]
    # Weight aggregate spend by visit probability and give households equal
    # weight in the dispersion target.
    weights = np.array([
        expit(visit_base_utility(shopper) + control_visit_shift(shopper))
        for shopper in cohort
    ])
    extra = np.array([
        (base + slope * shopper.household_size - 1) * shopper.basket_scale
        for shopper in cohort
    ])[:, None]
    draws = rng.random((len(cohort), 24, len(names)))
    sampled_prices = np.stack([
        np.interp(draws[..., i], PRICE_QUANTILES, prices[name])
        for i, name in enumerate(names)
    ], axis=-1)
    deviations = rng.standard_normal((len(cohort), 1, len(names)))

    def residual(parameters):
        # Fix the last intercept, since adding a constant leaves choice unchanged.
        affinities = np.r_[parameters[:-2], 0] + np.exp(parameters[-2]) * deviations
        scaled_prices = sampled_prices * np.exp(parameters[-1])
        probabilities = category_probabilities(affinities, sensitivity, scaled_prices)
        unit_spend = probabilities * scaled_prices
        basket_unit_price = unit_spend.sum(axis=-1)
        # Approximate eligibility by pricing all units at their expected price
        # for this draw. Allocate the expected discount by category gross share.
        qualifying_extra = np.ceil(c.THRESHOLD / basket_unit_price) - 1
        tail_start = np.maximum(1, qualifying_extra)
        if dispersion:
            redeem = betainc(tail_start, 1 / dispersion,
                             dispersion * extra / (1 + dispersion * extra))
        else:
            redeem = gammainc(tail_start, extra)
        redeem = np.where(qualifying_extra <= 0, 1, redeem)
        net = (1 + extra) - c.THRESHOLD_DISCOUNT * redeem / basket_unit_price
        spend = (unit_spend * net[..., None]).mean(axis=1)
        aggregate = weights @ spend
        household_shares = spend / spend.sum(axis=1, keepdims=True)
        return np.r_[np.log(aggregate[:-1] / aggregate[-1]) - np.log(target[:-1] / target[-1]),
                     np.log(household_shares.var(axis=0).sum() / spread),
                     np.log(aggregate.sum() / weights.sum() / mean_spend)]

    result = root(residual, np.r_[np.log(target[:-1] / target[-1]), np.log(.85), 0])
    if not result.success:
        raise RuntimeError(result.message)
    return np.r_[result.x[:-2], 0], *np.exp(result.x[-2:])


def control_visit_shift(shopper):
    return shopper.deal_proneness * c.THRESHOLD_APPEAL * (
        1 if shopper.deal_type == "threshold" else 0.2
    )


def fit_visits(daily, days, households, beta):
    probabilities = visit_probabilities(daily, days, households)
    counts = daily.DAY.mod(7).value_counts().reindex(range(7), fill_value=0)
    exposures = days.to_series().mod(7).value_counts().reindex(range(7), fill_value=0)
    # A half-count correction keeps the fit finite for sparse periods.
    rates = (counts + 0.5) / (exposures * len(households) + 1)
    logits = logit(probabilities.clip(0.5 / len(days), 1 - 0.5 / len(days)))

    rng = np.random.default_rng(412)
    cohort = [s for s in population(60000, rng, deal_beta=beta, basket_scale_log_sd=0)
              if s.distance_km < c.CATCHMENT_KM]
    offsets = np.array([
        c.DISTANCE_COEFFICIENT * s.distance_km
        + c.VISIT_PRICE_COEFFICIENT * s.price_sensitivity
        + control_visit_shift(s)
        for s in cohort
    ])
    noise_sd = np.hypot(c.WEEKLY_WEATHER_SD, c.VISIT_NOISE_SD)
    habit_sd = np.sqrt(max(0, logits.var(ddof=0) - offsets.var()))
    residual = offsets + rng.normal(0, np.hypot(noise_sd, habit_sd), len(cohort))
    # Invert the marginal logistic response after mixing over shopper utility
    # and shocks. Center the observed weekday intercepts for identifiability.
    intercepts = np.array([
        brentq(lambda level: expit(level + residual).mean() - rate, -30, 30)
        if exposure else np.nan
        for rate, exposure in zip(rates, exposures)
    ])
    mean = np.nanmean(intercepts)
    day_effects = np.nan_to_num(intercepts - mean)
    return float(mean), float(habit_sd), day_effects.tolist()


def distribution(values):
    return {"mean": float(values.mean()), "median": float(values.median()),
            "p10": float(values.quantile(.1)), "p90": float(values.quantile(.9))}


def estimate_promo_response(directory, trips, households, days, multi_unit_shares):
    campaigns = pd.read_csv(directory / "campaign_desc.csv")
    assignments = pd.read_csv(directory / "campaign_table.csv")
    redemptions = pd.read_csv(directory / "coupon_redempt.csv").merge(
        assignments.drop_duplicates(), on=["CAMPAIGN", "household_key"]
    )
    targeted, before, change, redeemed, truncated = [], [], [], [], []
    for campaign in campaigns.itertuples(index=False):
        start, end = campaign.START_DAY, min(campaign.END_DAY, days[-1])
        members = assignments.loc[assignments.CAMPAIGN.eq(campaign.CAMPAIGN), "household_key"]
        targeted.append(np.isin(households, members))
        redeemed.append(np.isin(households, redemptions.loc[
            redemptions.CAMPAIGN.eq(campaign.CAMPAIGN) & redemptions.DAY.between(start, end),
            "household_key",
        ]))
        if end < campaign.END_DAY:
            truncated.append(int(campaign.CAMPAIGN))

        def weekly_rates(first, last):
            activity = trips.loc[trips.DAY.between(first, last)].groupby("household_key")
            values = activity.agg(trips=("spend", "size"), spend=("spend", "sum"))
            return values.reindex(households, fill_value=0).to_numpy() * (7 / (last - first + 1))

        pre = weekly_rates(start - 56, start - 1)
        before.append(pre)
        change.append(weekly_rates(start, end) - pre)

    targeted = np.column_stack(targeted)
    redeemed = np.column_stack(redeemed)
    before = np.stack(before, axis=1)
    change = np.stack(change, axis=1)
    rng = np.random.default_rng(412)
    # Reuse each household's bootstrap weight across every campaign and both groups.
    weights = np.vstack([np.ones(len(households)), rng.multinomial(
        len(households), np.full(len(households), 1 / len(households)), size=2000
    )])
    target_counts = weights @ targeted
    control_counts = weights.sum(axis=1, keepdims=True) - target_counts

    def total(values):
        return (weights @ values.reshape(len(households), -1)).reshape(
            len(weights), len(campaigns), 2
        )

    target_pre = total(before * targeted[..., None]) / target_counts[..., None]
    target_change = total(change * targeted[..., None]) / target_counts[..., None]
    control_change = total(change * ~targeted[..., None]) / control_counts[..., None]
    relative_lift = (target_change - control_change) / (target_pre + control_change)
    results = {}
    for label in ("TypeA", "TypeB", "TypeC", "overall"):
        mask = (np.ones(len(campaigns), dtype=bool) if label == "overall"
                else campaigns.DESCRIPTION.eq(label).to_numpy())
        draws = relative_lift[:, mask].mean(axis=1)
        results[label] = {
            "campaigns": int(mask.sum()),
            "targeted_household_campaigns": int(targeted[:, mask].sum()),
            "redeeming_household_campaigns": int(redeemed[:, mask].sum()),
            **{
                metric: {"relative_lift": draws[0, index],
                         "ci95": np.percentile(draws[1:, index], [2.5, 97.5]).tolist()}
                for index, metric in enumerate(("trips_per_week", "spend_per_week"))
            },
        }
    return {
        "campaign_lift": results,
        "truncated_campaigns": truncated,
        "multi_unit_uptake": {
            "discounted_share": multi_unit_shares[True],
            "undiscounted_share": multi_unit_shares[False],
            "increment": float(np.clip(multi_unit_shares[True] - multi_unit_shares[False], 0, 1)),
        },
    }


def fit_promo_scales(calibration):
    rng = np.random.default_rng(412)
    categories = [name for name, *_ in c.CATEGORIES]
    eligible = [index for index, (*_, promoted) in enumerate(c.CATEGORIES) if promoted]
    cohort = [shopper for shopper in population(
        60000, rng,
        deal_beta=calibration["deal_proneness_beta"],
        size_probabilities=calibration["household_size_probabilities"],
        habit_mean=calibration["visit_habit_mean"], habit_sd=calibration["visit_habit_sd"],
        basket_scale_log_sd=calibration["basket_scale_log_sd"],
        affinity_log_sd=calibration["category_affinity_log_sd"],
        affinities=[calibration["categories"][name]["affinity"] for name in categories],
    ) if shopper.distance_km < c.CATCHMENT_KM]
    table = BehaviourTable(DEFAULT_TABLE)
    base = np.array([visit_base_utility(shopper) for shopper in cohort])
    shifts = np.array([table.visit_shifts[(*visit_archetype(shopper), c.VARIANT)] for shopper in cohort])
    # Integrate over weekdays and the combined Normal weather and visit shock.
    nodes, weights = np.polynomial.hermite.hermgauss(12)
    shocks = np.sqrt(2) * np.hypot(c.WEEKLY_WEATHER_SD, c.VISIT_NOISE_SD) * nodes
    offsets = np.add.outer(calibration["day_effects"], shocks).ravel()
    weights = np.tile(weights / (7 * np.sqrt(np.pi)), 7)

    def visit_rates(scale):
        return np.sum(expit((base + scale * shifts)[:, None] + offsets) * weights, axis=1)

    baseline = visit_rates(0).mean()
    response = calibration["promo_response"]
    trip_lift = response["campaign_lift"]["overall"]["trips_per_week"]["relative_lift"]
    def visit_lift(scale):
        return visit_rates(scale).mean() / baseline - 1

    # A negative target cannot be reached by shrinking a positive lift.
    feasible_lift = np.clip(trip_lift, 0, visit_lift(1))
    visit_scale = brentq(lambda scale: visit_lift(scale) - feasible_lift, 0, 1)

    # Thin the extra-unit count and include the independent first unit.
    # Weight each eligible category by that opportunity and its shopper's visit rate.
    draws = rng.random((len(cohort), 16, len(categories)))
    prices = np.round(np.stack([
        np.interp(draws[:, :, i], calibration["unit_price_quantiles"],
                  calibration["categories"][name]["unit_prices"])
        for i, name in enumerate(categories)
    ], axis=-1), 2)
    probabilities = category_probabilities(
        np.array([shopper.affinities for shopper in cohort])[:, None, :],
        np.array([shopper.price_sensitivity for shopper in cohort])[:, None, None],
        prices,
    )
    extra = np.array([
        (calibration["base_items"] + calibration["items_per_person"] * shopper.household_size - 1)
        * shopper.basket_scale for shopper in cohort
    ])
    first = probabilities[:, :, eligible]
    line_rates = extra[:, None, None] * first
    dispersion = calibration["basket_overdispersion"]
    if dispersion:
        denominator = 1 + dispersion * line_rates
        zero = denominator ** (-1 / dispersion)
        one = line_rates * zero / denominator
    else:
        zero = np.exp(-line_rates)
        one = line_rates * zero
    opportunity = (first * zero + (1 - first) * one).mean(axis=1)
    opportunity *= visit_rates(visit_scale)[:, None]
    scores = np.array([[table.bogo_score(shopper, categories[i]) for i in eligible]
                       for shopper in cohort])
    mean_score = np.average(scores, weights=opportunity)
    uptake_scale = float(np.clip(response["multi_unit_uptake"]["increment"] / mean_score, 0, 1))
    response["achieved"] = {
        "bogo_visit_lift_vs_none": float(visit_lift(visit_scale)),
        "bogo_second_unit_uptake": float(uptake_scale * mean_score),
    }
    return {"visit_shift": visit_scale, "multibuy_uptake": uptake_scale}


def load_transactions(directory):
    return pd.read_csv(directory / "transaction_data.csv", usecols=[
        "household_key", "BASKET_ID", "DAY", "PRODUCT_ID", "QUANTITY", "SALES_VALUE",
        "RETAIL_DISC", "COUPON_DISC",
    ])


def prepare_period(directory, lines, day_range=None):
    """Filter and aggregate the inclusive DAY range before fitting or scoring."""
    first, last = day_range if day_range is not None else (lines.DAY.min(), lines.DAY.max())
    if not lines.DAY.min() <= first <= last <= lines.DAY.max():
        raise ValueError("DAY range must be within the transaction panel.")
    days = pd.RangeIndex(first, last + 1)
    lines = lines.loc[lines.DAY.between(first, last)]
    households = lines.household_key.unique()
    products = pd.read_csv(directory / "product.csv", usecols=[
        "PRODUCT_ID", "DEPARTMENT", "COMMODITY_DESC",
    ]).set_index("PRODUCT_ID")
    products["category"] = category_map(products)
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
    return lines, trips, days, households


def visit_probabilities(daily, days, households):
    return daily.groupby("household_key").size().reindex(households, fill_value=0) / len(days)


def household_deal_shares(spend):
    return spend.deal_spend / spend.SALES_VALUE.where(spend.SALES_VALUE.gt(0))


def summarize_period(lines, trips, days, households):
    daily = trips[["household_key", "DAY"]].drop_duplicates()
    probabilities = visit_probabilities(daily, days, households)
    day_counts = daily.DAY.mod(7).value_counts().reindex(range(7), fill_value=0)
    spend = lines.groupby("household_key")[["SALES_VALUE", "deal_spend"]].sum()
    deal_shares = household_deal_shares(spend)
    mapped = lines.loc[lines.category.ne("")]
    category_spend = mapped.groupby("category").SALES_VALUE.sum()
    shares = category_spend / category_spend.sum()
    metrics = {
        "trips_per_week": float(7 * probabilities.mean()),
        "items_per_trip": float(trips["items"].mean()),
        "spend_per_trip": distribution(trips.spend),
        "category_spend_shares": shares.to_dict(),
        "day_of_week_trip_shares": (day_counts / day_counts.sum()).to_list(),
        "deal_share_mean": float(deal_shares.mean()),
    }
    return metrics, daily, probabilities, deal_shares, category_spend


def fit_baseline(directory, lines, trips, days, households):
    metrics, daily, probabilities, deal_shares, category_spend = summarize_period(
        lines, trips, days, households,
    )
    deal_mean, deal_variance = deal_shares.mean(), deal_shares.var(ddof=0)
    concentration = deal_mean * (1 - deal_mean) / deal_variance - 1
    beta = [float(deal_mean * concentration), float((1 - deal_mean) * concentration)]
    habit_mean, habit_sd, day_effects = fit_visits(daily, days, households, beta)

    mapped = lines.loc[lines.category.ne("")].copy()
    mapped["unit_price"] = (mapped.SALES_VALUE - mapped.RETAIL_DISC) / mapped.QUANTITY
    shares = metrics["category_spend_shares"]
    # Weight each price by the number of units sold and clip sparse tails.
    price_levels = mapped.groupby(["category", "unit_price"]).QUANTITY.sum()
    prices = {}
    for name, levels in price_levels.groupby(level="category"):
        cumulative = levels.cumsum() / levels.sum()
        prices[name] = np.interp(
            [.01, *PRICE_QUANTILES[1:-1], .99], cumulative,
            levels.index.get_level_values("unit_price"),
        )
    demographics = pd.read_csv(directory / "hh_demographic.csv", dtype={"HOUSEHOLD_SIZE_DESC": str},
                               usecols=["household_key", "HOUSEHOLD_SIZE_DESC"]).set_index("household_key")
    sizes = demographics.HOUSEHOLD_SIZE_DESC.str.rstrip("+").astype(int)
    sizes = sizes.loc[sizes.index.isin(households)]
    _, slope = fit_items(trips, sizes)
    # Retain the demographic slope and anchor the intercept to all trips.
    base = max(1, metrics["items_per_trip"] - slope * sizes.mean())
    basket_sd, dispersion = fit_basket_dispersion(trips, sizes, base, slope)
    size_probabilities = sizes.value_counts(normalize=True).reindex(range(1, 6), fill_value=0)
    cohort = [shopper for shopper in population(
        60000, np.random.default_rng(412), deal_beta=beta,
        size_probabilities=size_probabilities, habit_mean=habit_mean, habit_sd=habit_sd,
        basket_scale_log_sd=basket_sd,
    ) if shopper.distance_km < c.CATCHMENT_KM]
    affinities, affinity_sd, price_scale = fit_category_mix(
        mapped, prices, shares, metrics["spend_per_trip"]["mean"], cohort, base, slope, dispersion,
    )
    prices = {name: values * price_scale for name, values in prices.items()}
    histogram, edges = np.histogram(trips.spend, bins=np.arange(61))
    return {
        "households": len(households), "days": len(days), "trips": len(trips),
        "targets": {
            "trips_per_week": metrics["trips_per_week"],
            "baskets_per_week": 7 * len(trips) / (len(days) * len(households)),
            "items_per_trip": metrics["items_per_trip"],
            "spend_per_trip": metrics["spend_per_trip"],
        },
        "daily_trip_probability": distribution(probabilities),
        "visit_habit_mean": habit_mean, "visit_habit_sd": habit_sd, "day_effects": day_effects,
        "base_items": base, "items_per_person": slope,
        "basket_scale_log_sd": basket_sd, "basket_overdispersion": dispersion,
        "category_affinity_log_sd": affinity_sd,
        "household_size_probabilities": size_probabilities.tolist(),
        "deal_proneness_beta": beta,
        "unit_price_quantiles": PRICE_QUANTILES,
        "unit_price_scale": price_scale,
        "categories": {
            name: {"spend_share": float(shares[name]), "affinity": float(affinity),
                   "unit_price_p10": float(prices[name][PRICE_QUANTILES.index(.1)]),
                   "unit_price_p90": float(prices[name][PRICE_QUANTILES.index(.9)]),
                   "unit_prices": prices[name].tolist()}
            for (name, *_), affinity in zip(c.CATEGORIES, affinities)
        },
        "mapped_spend_fraction": float(category_spend.sum() / trips.spend.sum()),
        "trip_spend_histogram": {
            "edges": edges.tolist(),
            "density": (histogram / len(trips)).tolist(),
        },
    }


def calibrate(directory):
    raw = load_transactions(directory)
    multi_unit_shares = {
        discounted: raw.loc[mask, "QUANTITY"].ge(2).mean()
        for discounted, mask in ((True, raw.RETAIL_DISC.lt(0)), (False, raw.RETAIL_DISC.eq(0)))
    }
    lines, trips, days, households = prepare_period(directory, raw)
    del raw
    calibration = fit_baseline(directory, lines, trips, days, households)
    response = estimate_promo_response(directory, trips, households, days, multi_unit_shares)
    calibration["promo_response"] = response
    response["fitted_scales"] = fit_promo_scales(calibration)
    return calibration


if __name__ == "__main__":
    source = Path(os.environ.get("DUNNHUMBY_DIR", "/workspace/work/dunnhumby"))
    output = ROOT / "data" / "calibration.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(calibrate(source), indent=2, allow_nan=False) + "\n")

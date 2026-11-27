"""Equal-allocation sample size for a relative MDE."""

import math

import pandas as pd
from scipy.stats import norm

from . import config as c


def required_per_arm(revenue: pd.Series, mde: float, *,
                     alpha: float = c.ALPHA, power: float = c.POWER,
                     variant: pd.Series | None = None) -> int:
    mean, variance = revenue.mean(), revenue.var(ddof=1)
    combined_variance = 2 * variance if variant is None else variance + variant.var(ddof=1)
    if (not math.isfinite(mde) or mde <= 0 or not math.isfinite(mean) or mean == 0
            or not math.isfinite(combined_variance) or combined_variance <= 0):
        raise ValueError("Power needs a positive MDE and pilot outcomes with a nonzero control mean and positive combined variance.")
    critical = norm.ppf(1 - alpha / 2) + norm.ppf(power)
    return math.ceil(combined_variance * critical**2 / (mean * mde)**2)

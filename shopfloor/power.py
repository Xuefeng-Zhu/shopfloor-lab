"""Equal-allocation sample size for a relative revenue MDE."""

import math

import pandas as pd
from scipy.stats import norm

from . import config as c


def required_per_arm(revenue: pd.Series, mde: float) -> int:
    mean, variance = revenue.mean(), revenue.var(ddof=1)
    if mde <= 0 or not math.isfinite(mean) or mean <= 0 or not math.isfinite(variance) or variance <= 0:
        raise ValueError("Power needs a positive MDE and pilot revenue with positive mean and variance.")
    critical = norm.ppf(1 - c.ALPHA / 2) + norm.ppf(c.POWER)
    return math.ceil(2 * variance * critical**2 / (mean * mde)**2)

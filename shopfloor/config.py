"""Parameters of the synthetic store and its preregistered experiment."""

CONTROL = "spend50_save10"
VARIANT = "bogo_half"
FEATURE = "weekly_promo"
CATCHMENT_KM = 8.0
ALLOCATION = (0.5, 0.5)
RUN_DAYS = 14
RUN_SHOPPERS = 30000
REVENUE_MDE = 0.03
MARGIN_TOLERANCE = 0.01
ALPHA = 0.05
POWER = 0.80
EXPECTED_DIRECTIONS = {"revenue": 1, "margin": -1, "visit_rate": 1, "visit_occurrence": 1}

VISIT_HABIT_MEAN = -0.65
VISIT_HABIT_SD = 0.45
DISTANCE_COEFFICIENT = -0.20
VISIT_PRICE_COEFFICIENT = -0.65
DAY_EFFECTS = (-0.20, -0.25, -0.15, 0.0, 0.18, 0.46, 0.28)
WEATHER_SD = 0.23
VISIT_NOISE_SD = 0.24
THRESHOLD_APPEAL = 0.52
MULTIBUY_APPEAL = 0.53
HOUSEHOLD_APPEAL = 0.015
BASE_ITEMS = 3.85
ITEMS_PER_PERSON = 1.25
CATEGORY_PRICE_COEFFICIENT = -0.17
THRESHOLD = 50.0
THRESHOLD_DISCOUNT = 10.0
PADDING_WINDOW = 12.0
MULTIBUY_DISCOUNT = 0.50
MULTIBUY_UPTAKE = 0.335

# Category, low/high unit price, gross margin rate, BOGO eligibility.
CATEGORIES = (
    ("produce", 2, 8, 0.31, False),
    ("dairy", 3, 9, 0.28, True),
    ("bakery", 2, 8, 0.39, True),
    ("snacks", 3, 10, 0.37, True),
    ("beverages", 4, 12, 0.34, True),
    ("household", 5, 18, 0.30, False),
    ("personal care", 5, 16, 0.40, False),
    ("frozen", 4, 13, 0.35, True),
)

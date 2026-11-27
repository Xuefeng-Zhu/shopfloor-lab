# Decision-model promo response

The dunnhumby calibration in `data/calibration.json` supplies the simulator's
baseline visit habits, basket sizes, category preferences, and price
distributions. It also supplies aggregate campaign response anchors. The
simulator uses a System One decision model to vary promo response by shopper
archetype. Cloudflare Clef-flash, served by Workers
AI, answers structured yes/no questions with a Jev-compatible probability.
The prompts in `behaviour/decision_probe.py` fix the scenario and ask about a
trip, an extra item at checkout, or a second unit. This makes the responses
easy to compare across models and lets the simulator run entirely offline
from checked-in tables.

## How the simulator uses the tables

Set `SHOPFLOOR_BEHAVIOUR` to a local JSON path to select a table. The default is
`data/behaviour/cloudflare__clef-flash.json` and `none` selects the original
hand-set constants. Model outputs express confidence about prompted decisions.
The simulator anchors promo response to the calibrated baseline through the
following rules.

- **Visits.** Subtract the no-promo logit from the offer logit for the same
  archetype. Multiply by `VISIT_SHIFT_SCALE` and add the result to the
  baseline visit utility. The empirical overall trip lift is −3.18%.
  Clef-flash predicts a positive BOGO lift over no offer at positive scales.
  The constrained fit reaches zero, so the default adds no promo visit
  shift and both offers share the same modeled daily visit probability. Use
  the nearest household size (1, 2, 4) and distance (1, 3, 6 km), with ties
  going to the lower value. Price sensitivity
  is high above the median of the synthetic population distribution. Deal
  types other than threshold and multibuy map to neutral.
- **Threshold padding.** Multiply the existing linear padding rate, including
  shopper proneness, by the archetype response at that gap divided by the mean
  of the full padding grid. Interpolate between gaps and use the nearest
  endpoint outside the sampled range. Clamp to [0, 1]. The checkout rule
  allows an extra item only for a positive gap below the $12 padding window
  and when an available item can close the gap.
- **BOGO uptake.** For an eligible category with one unit in the basket, use
  the archetype's second-unit score times `MULTIBUY_UPTAKE_SCALE` (0.144925),
  clamped to [0, 1]. Map household size to the nearest of 1 and 4. Use the
  archetype's mean across probed categories for an unprobed category such as
  bakery. This fit gives 8.0130% average uptake per eligible opportunity,
  matching the 8.0130 percentage-point gap between the discounted and
  undiscounted multi-unit line shares.
  Existing pairs still receive the offer discount.

## Sanity checks

Output from `python -m behaviour.compare` for the three checked-in tables.

```text
== cloudflare:clef-flash
 visit by deal x promo: {('multibuy', 'bogo_half'): 0.81, ('multibuy', 'none'): 0.27, ('multibuy', 'spend50_save10'): 0.323, ('neutral', 'bogo_half'): 0.314, ('neutral', 'none'): 0.366, ('neutral', 'spend50_save10'): 0.313, ('threshold', 'bogo_half'): 0.653, ('threshold', 'none'): 0.318, ('threshold', 'spend50_save10'): 0.484}
 visit by distance: {1: 0.457, 3: 0.403, 6: 0.424}
 padding by gap: {2.5: 0.64, 5.5: 0.491, 9.5: 0.508, 13.5: 0.444}
 bogo by deal: {'multibuy': 0.752, 'neutral': 0.14, 'threshold': 0.384} by hh: {1: 0.365, 4: 0.486}
 sanity 5/6: {'multibuy lifts most under bogo': True, 'threshold prefers spend50 over bogo': False, 'closer store -> more visits': True, 'smaller gap -> more padding': True, 'multibuy > neutral on 2nd unit': True, 'bigger household -> more 2nd units': True}
== cloudflare:clef
 visit by deal x promo: {('multibuy', 'bogo_half'): 0.831, ('multibuy', 'none'): 0.788, ('multibuy', 'spend50_save10'): 0.687, ('neutral', 'bogo_half'): 0.839, ('neutral', 'none'): 0.828, ('neutral', 'spend50_save10'): 0.815, ('threshold', 'bogo_half'): 0.867, ('threshold', 'none'): 0.805, ('threshold', 'spend50_save10'): 0.696}
 visit by distance: {1: 0.821, 3: 0.807, 6: 0.757}
 padding by gap: {2.5: 0.485, 5.5: 0.466, 9.5: 0.409, 13.5: 0.313}
 bogo by deal: {'multibuy': 0.481, 'neutral': 0.044, 'threshold': 0.357} by hh: {1: 0.219, 4: 0.369}
 sanity 5/6: {'multibuy lifts most under bogo': True, 'threshold prefers spend50 over bogo': False, 'closer store -> more visits': True, 'smaller gap -> more padding': True, 'multibuy > neutral on 2nd unit': True, 'bigger household -> more 2nd units': True}
== chaoliangUNSW/Jev-Style-2B-Decision-v4 (Q4_K_M GGUF)
 visit by deal x promo: {('multibuy', 'bogo_half'): 0.415, ('multibuy', 'none'): 0.272, ('multibuy', 'spend50_save10'): 0.361, ('neutral', 'bogo_half'): 0.234, ('neutral', 'none'): 0.285, ('neutral', 'spend50_save10'): 0.257, ('threshold', 'bogo_half'): 0.366, ('threshold', 'none'): 0.282, ('threshold', 'spend50_save10'): 0.366}
 visit by distance: {1: 0.325, 3: 0.309, 6: 0.313}
 padding by gap: {2.5: 0.527, 5.5: 0.588, 9.5: 0.583, 13.5: 0.546}
 bogo by deal: {'multibuy': 0.627, 'neutral': 0.151, 'threshold': 0.486} by hh: {1: 0.387, 4: 0.455}
 sanity 4/6: {'multibuy lifts most under bogo': True, 'threshold prefers spend50 over bogo': False, 'closer store -> more visits': True, 'smaller gap -> more padding': False, 'multibuy > neutral on 2nd unit': True, 'bigger household -> more 2nd units': True}
```

## Limitations

The grid is coarse and its scores depend on prompt wording, product examples,
and model choice. Both Clef variants score BOGO above the threshold offer for
threshold-preferring shoppers, and Clef-flash's mean visit scores rise again
from 3 to 6 km. The comparison checks are qualitative and use rounded group
means. The visit prompt covers a week, while the simulator applies the log-odds
shift to each day. The empirical anchors pool campaigns and retail discounts
across offer types. The basket model has no inventory or substitution effects. Aggregate experiment lifts measure the consequences of these
assumptions in the simulator.

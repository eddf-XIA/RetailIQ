# Demand forecasting methodology

Full results with tables and figures: [`generated/forecasting/forecast_report.md`](generated/forecasting/forecast_report.md).

## 1. What is forecast, and what is not

- **Target:** weekly gross units sold (returns excluded) per **store x division**, 1-4 weeks ahead.
- This is **observed sales**. When an item is out of stock, demand is censored, so the forecast predicts what will
  sell given typical availability, not unconstrained demand. No lost-sales estimate is made.
- SKU-level planning uses **risk indicators** (current position, recent sell-through, weeks of cover), not SKU
  forecasts.

## 2. Choosing the grain from the data

| Grain | Series | Non-zero weeks | Series with 80%+ non-zero weeks | Mean units / series-week |
| --- | ---: | ---: | ---: | ---: |
| store x SKU | 50,191 | 4.7% | 0.0% | 0.05 |
| SKU (chain) | 2,326 | 41.4% | 4.5% | 1.15 |
| store x subcategory | 1,525 | 46.6% | 26.4% | 1.76 |
| store x category | 875 | 58.8% | 40.0% | 3.07 |
| **store x division** | **115** | **86.2%** | **84.3%** | **23.3** |

Store x division is the finest grain with a persistent signal. It also matches how stock is planned and moved
between stores.

## 3. Leakage prevention

1. **Features are computed at the end of the origin week** with backward-looking windows only (`lag`,
   `rowsBetween(-k, 0)`). Calendar features describe the *target* week (holidays, closures, seasons) and are known in
   advance.
2. **Direct multi-horizon strategy:** example (series, origin o, horizon h) has target y[o+h]. No recursive feeding
   of predictions.
3. **Rolling origin with refit:** for every origin o the models are re-trained only on examples whose target week is
   on or before o. The code enforces `check_no_leakage` on every fit, and unit tests prove it raises on future data.
4. **Model selection on a validation window** (8 weeks, 2025-12-29 to 2026-02-16). The **test window** (last 8
   complete weeks, 2026-02-23 to 2026-04-13) is used only for reporting.
5. Independent verification recomputes sampled lag/rolling features and all backtest actuals from the raw files,
   confirms `train_max_target_week <= origin_week` for every one of 37,120 forecasts, and recomputes WAPE.

## 4. Models

| Model | Description |
| --- | --- |
| naive_last_week | units in the origin week |
| moving_avg_4w / moving_avg_8w | mean of the last 4 / 8 weeks |
| hgb_demand_calendar | `HistGradientBoostingRegressor` (Poisson loss, native categorical store/division) on demand history, price mix and target-week calendar |
| hgb_demand_calendar_inventory | as above plus end-of-week inventory position |

Hyperparameters are fixed and conservative (learning rate 0.05, 300 iterations, 15 leaves, min 20 samples per leaf,
L2 1.0, seed 42), with no tuning on the test window.

## 5. Results (store x division x week, horizons 1-4)

| Model | Validation WAPE | Test WAPE (out-of-sample) | Validation + test combined WAPE | Combined bias |
| --- | ---: | ---: | ---: | ---: |
| **hgb_demand_calendar (champion)** | **48.8%** | 41.6% | **44.7%** | +3.3% |
| hgb_demand_calendar_inventory | 56.0% | 39.6% | 46.7% | +7.9% |
| moving_avg_8w | 72.2% | 39.6% | 53.8% | +22.1% |
| naive_last_week | 90.1% | 44.4% | 64.3% | +22.6% |
| moving_avg_4w | 91.5% | 44.6% | 65.0% | +25.2% |

**Reading the results honestly:**
- The champion was chosen on the validation window, which includes the post-holiday collapse. Moving averages carry
  the December peak forward (+57% bias), while the calendar-aware model stays near unbiased (+6%).
- In the stable spring test window, the 8-week moving average is **slightly more accurate** than the champion
  (39.6% vs 41.6% WAPE). The test window is the only out-of-sample estimate, because the validation window was used
  to pick the champion. The combined figures above include that selection window.
- The model's value is **robustness across regime changes**, not winning every period.
- Inventory features help in the test window but hurt in validation, which is consistent with the left-censored
  inventory coverage early in the history.
- Summed to chain x division, test WAPE falls to 26-40% by division as store-level noise cancels.
- Per-series weekly volume is small (median coefficient of variation 0.62), so a large part of the store-level error
  is irreducible count noise.

## 6. Forward forecast and planning output

From origin 2026-04-13, chain-total forecasts are about 1,950-1,990 units per week for 4 weeks. Store-level 80%
intervals use empirical quantiles of scaled residuals z = (actual - forecast) / sqrt(max(forecast, 1)) by horizon,
because count errors grow with the square root of the level. Fitted on the validation window, these intervals contain
**82.7%** of the 3,712 test-window store-division-week actuals (nominal 80%). This is a single 8-week check: the cells
are not independent (the same series and target weeks recur across horizons 1-4), so the effective sample is much
smaller than 3,712; coverage is marginal (one series, one week), not joint; and the forward intervals use quantiles
refit on both windows. A first version that pooled additive residuals by volume band was too
narrow for mid-size series and was replaced (Doc 08, section 6). Weekly store bounds are not summed into multi-week or chain
totals. The chain-level interval in the forecast report comes from chain-aggregated residuals, with only 16
chain-weeks per horizon, so it is indicative, not calibrated. The partially observed week of 2026-04-20 (5 of 7 days) shows 883 units.

`mart_replenishment_store_division` divides available units at the end of 2026-04-24 by the mean weekly forecast for
the full weeks that start **after** that date (2026-04-27 to 2026-05-17, horizons 2-4). The week of 2026-04-20 is
excluded because 5 of its 7 days precede the stock snapshot. Chain demand for those 3 weeks is 5,924 units, which
gives 19.0 weeks of cover. Of 116 store-division series: 67 have 12-26 weeks of cover (hold or reduce inbound), 26 have
more than 26 weeks (markdown or transfer review), 4 have 4-12 weeks (monitor), and 19 have negligible forecast demand. **None fall below 4 weeks.**
The bands are configurable planning parameters, because lead times and order costs are not in the data.

## 7. Limitations

- About 46 weeks of history: annual seasonality is seen once, so year-over-year effects come only from calendar
  features.
- Sales are censored by availability. The 3,191 out-of-stock store-SKUs with recent demand suggest real availability
  gaps, but their lost sales cannot be measured here.
- Inventory history is left-censored before about January 2026 (coverage ramp).
- No price elasticity or promotion-plan inputs exist for future weeks, so the price-mix features are as observed at
  the origin.

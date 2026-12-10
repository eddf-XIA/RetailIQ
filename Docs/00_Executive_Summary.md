# RetailIQ: executive summary

**Retail Demand Forecasting and Inventory Planning**, RetailIQ Analytics (Byron Xia, Alex Mao, Guozheng Wang)

## The business problem

A 40-store apparel and footwear retailer (three divisions: Scholar Footwear, Femme Footwear and Junior Apparel; 2,326
SKUs) has to decide each week how much stock to send, hold, move or mark down at every store. Today those decisions
rely on sales reports that are not linked to stock positions, so the chain can be overstocked and out of stock at the
same time. RetailIQ turns the retailer's raw sales and on-hand records into a governed data platform that gives
planners a forecast, a stock-position view and a ranked list of actions.

## Stakeholders and decision gates

| Stakeholder | Decision the platform supports | Cadence | Platform output |
| --- | --- | --- | --- |
| Merchandise planning lead (decision owner) | inbound quantities per store and division | weekly allocation review | 4-week forecast and weeks of cover per store x division |
| Store operations / allocation analysts | inter-store transfers, replenishment of selling SKUs | weekly | out-of-stock exceptions with transfer candidates |
| Pricing / markdown team | which idle stock to mark down or move | monthly markdown review | idle-stock list (no sale in 8 weeks), excess cover |
| Finance | inventory capital at stake | monthly close | available units and retail value by division |
| Data platform owner | whether the numbers can be trusted | every load | data-quality catalog, reconciliation, lineage |

## Questions answered

1. How many units will each store sell per division over the next four weeks, and how reliable is that forecast?
2. Where does on-hand stock exceed near-term demand, and how much capital does it represent?
3. Which store-SKUs are selling but have no stock, and can stock elsewhere in the chain cover them?
4. How do seasons, weekdays, promotions and markdowns shape demand?
5. Can the data be trusted, and where are its limits?

## Findings (full dataset, June 1, 2025 to April 24, 2026)

| # | Finding | Evidence |
| --- | --- | --- |
| 1 | **Inventory is heavy relative to demand:** 37,576 available units ($3.62M at current retail) equal **19.1 weeks** of forecast demand. 93 of 116 store-division series hold more than 12 weeks of cover, and none hold less than 4 | Gold `mart_replenishment_store_division` |
| 2 | **Stock is in the wrong places:** 69.1% of available units (25,968 units, $2.58M at retail) sit in store-SKUs with **no sale in 8 weeks** | Gold `mart_inventory_risk_store_sku` |
| 3 | At the same time, **3,191 store-SKUs sold in the last 4 weeks but have nothing on hand**. For **2,893 of them (90.7%)** the same SKU is idle or in excess at another store | risk mart; transfer query (verified independently) |
| 4 | Demand is strongly seasonal: December runs 1.95x and August (back-to-school) 1.78x the median month; Saturday runs 2.0x a weekday; Christmas Eve 7.5x a regular day | EDA report, Spark SQL g02 |
| 5 | 25.1% of units sell below full price, and the top 20% of SKUs carry 51% of units. Returns are 6.1% of units, and 12% in Femme Footwear Boot Collection | EDA, dashboard |
| 6 | Weekly store-division forecasts reach **44.7% WAPE** across two held-out windows vs. 53.8% for the best baseline (26-40% when summed to chain x division). In stable periods an 8-week average is equally accurate | forecast report |

## Recommendations

1. **Rebalance before buying.** Use the transfer-candidate list (2,893 store-SKUs) in the weekly allocation review:
   move idle units of the same SKU to stores that are selling it, starting with Trailblazer and Court Casual
   footwear, which have the most out-of-stock store-SKUs.
2. **Hold or reduce inbound** for the 66 store-division series with 12-26 weeks of cover, and put the 27 series with
   more than 26 weeks into the markdown/transfer review.
3. **Plan with store x division forecasts and their intervals**, not SKU forecasts. Review accuracy monthly on the
   dashboard. Treat SKU decisions as exception management.
4. **Close data gaps that limit decisions:** capture return reasons (empty for all 7,491 returns), snapshot every
   store-SKU's stock daily (the feed only records changes, which left-censors history), and reconcile the 321
   store-SKUs with negative book stock.

## How success should be measured (not yet measured)

The data cannot show lost sales or savings, and none are claimed. After adoption, the retailer should track the
in-stock rate of selling SKUs, weeks of cover by division, the share of units sold below full price, transfer volume,
and forecast WAPE and bias. The dashboard already computes the baselines for each.

## What was built

A reproducible platform:
- automated, checksum-verified ingestion from the Mendeley Data API;
- a 36-check data-quality catalog;
- a 3NF PostgreSQL 17 operational store with declarative integrity;
- a Spark 4.2 + Delta Lake 4.4 Medallion Lakehouse with a star schema, SCD Type 2 and a 9.4M-row daily inventory
  snapshot;
- rolling-origin demand forecasting;
- a six-page Streamlit dashboard;
- Docker and GitHub Actions automation;
- Terraform and gcloud scripts for Google Cloud.

Every number is reconciled across layers (40/40) and re-derived by an independent verification suite (58/58).

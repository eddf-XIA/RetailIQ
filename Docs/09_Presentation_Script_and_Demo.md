# Presentation script and live demo plan

Deck: [`presentation/RetailIQ_Final_Presentation.pptx`](presentation/RetailIQ_Final_Presentation.pptx) (18 slides, PDF alongside;
speaker notes on every slide carry the method and source details). Target length **12.5-13 minutes**, inside the
required 10-15 minutes, following the required structure. Speaking parts are proposed; the team should adjust them
to match each member's actual contribution.

| Segment (required) | Slides | Time | Speaker |
| --- | --- | ---: | --- |
| Business problem and architecture (3-4 min) | 1-5 | 3:50 | Alex Mao (1-3), Byron Xia (4-5) |
| Pipeline, code and live dashboard (4-6 min) | 6-12 + demo | 5:50 | Byron Xia (6-9), Guozheng Wang (10-12, demo) |
| Recommendations and lessons (2-3 min) | 13-18 | 3:00 | Alex Mao (13, 14, 16), Byron Xia (15), Guozheng Wang (17), all (18) |
| **Total** | | **12:40** | Alex 4:00 · Byron 4:30 · Guozheng 4:00 (+ shared close) |

## Script

**1. Title (Alex, 0:20).** "We are RetailIQ Analytics. Our question is a weekly one for any retailer: where should
stock go next week? We built a data platform that answers it for a 40-store apparel and footwear chain."

**2. The chain is overstocked and out of stock at the same time (Alex, 1:00).** Walk the four numbers left to right:
19.0 weeks of cover, 69% of units idle for 8 weeks, 3,191 selling store-SKUs with no stock, and 91% of those with
the same SKU idle at another store, a potential transfer source. Close with the recommendation: review transfers
before buying.

**3. Business use case (Alex, 0:45).** Stockouts, excess stock and the planner's decision. Name the stakeholders
(the planning lead owns the decision; allocation, markdown and finance consume it) and the two decision gates: the
weekly allocation review and the monthly markdown review.

**4. Data (Byron, 0:45).** 410,506 real records from the Mendeley dataset (DOI on the slide). The proposal named the
Favorita grocery data, but the supplied files are different, and we used only these files. Inventory rows are
stock states with validity intervals, not daily rows.

**5. Architecture (Byron, 1:00).** Ingest, validate, operational store, Lakehouse, decide. Every stage runs end to end
locally and in Docker on GitHub Actions; the Google Cloud version is written in Terraform and validated but not
deployed. Explain the move from Snowflake to Spark and Delta Lake: open formats, the same code on a laptop and on
Dataproc, and MERGE and time travel for idempotent loads.

**6. Data quality (Byron, 0:35).** 36 checks, none failing hard. Unusual values are kept and flagged, not deleted:
markdown sales below cost are real behavior, and negative stock is a book-keeping signal.

**7. Inventory semantics (Byron, 0:35).** "The proposal's naive join matched 74% of sales. Reading stock as end-of-day
states (opening stock is yesterday's close) explains 96%, and 99.6% of sell-throughs remove exactly the stock that
was left."

**8. Operational store (Byron, 0:35).** 12 tables in 3NF; the database itself rejects overlapping stock intervals,
wrong return signs and orphan keys. The load is one transaction; a rerun inserts nothing.

**9. Lakehouse (Byron, 0:35).** Bronze keeps raw text with lineage; Silver types, quarantines and merges; Gold is a
star schema with SCD Type 2 dimensions and a 9.4-million-row daily stock snapshot. 40 of 40 metrics reconcile across
layers.

**10. Demand (Guozheng, 0:30).** December is about 2x a normal month, back-to-school 1.8x, and Saturday 2x a weekday.
Thanksgiving and Christmas are the only closed days, so we use a US holiday calendar as features.

**11. Forecast accuracy (Guozheng, 0:50).** Forecast at store x division x week, because SKU-level weeks are 95%
zeros. Models are re-trained at every forecast origin on past data only. Be candid: in the calm spring test window the
8-week average is slightly better (39.6% vs 41.6%). Across the holiday drop the model is far less biased, so over
validation and test combined the error is 44.7% vs 53.8%. The test window is the out-of-sample figure.

**12. Dashboard (Guozheng, 0:20), then live demo (1:50, see below).**

**13. Idle stock (Alex, 0:35).** $2.58M of retail value (current selling price, not cost) in store-SKUs with
no sale in 8 weeks, against 19.0 weeks of cover overall. These are signals for review, not losses.

**14. Potential transfers (Alex, 0:35).** 2,893 of 3,191 stockouts have the same SKU idle at another store, and
those store-SKUs sold 3,605 units in four weeks. "The data points to transfer sources inside the chain. Planners still
confirm quantities, sizes and costs, because one source can appear for several shortages."

**15. Engineering quality (Byron, 0:25).** 58 of 58 independent checks, 40 of 40 reconciled metrics, automated tests on
every push, and two full runs with identical results.

**16. Recommendations (Alex, 0:45).** The four actions with their decision gate and the metric to track. No savings
are claimed; the dashboard sets the baselines.

**17. Lessons (Guozheng, 0:30).** Check the data before the design; semantics beat sophistication; pick the grain the
data supports; make reruns boring. Mention the limitations: 46 weeks of history, censored sales, and a cloud
deployment not applied because no credits were available.

**18. Team (all, 0:10).** Thank you, then questions.

## Live demo plan (Guozheng, 1:50)

Preparation (before recording): run `bash Docker/up.sh` or the native commands in the README so that
`http://localhost:8501` is up, and reset the filters. Close other tabs. Zoom the browser to 110%.

| Time | Page | Action | Say |
| --- | --- | --- | --- |
| 0:00 | Executive overview | point at the two KPI rows | "Sales on top, stock position below, all from Gold Delta tables" |
| 0:15 | sidebar | select Division = Femme Footwear | "Every page filters by division, store and period" |
| 0:25 | Forecasts and accuracy | move the horizon slider 1 -> 4; point at the shaded windows | "Validation and test windows, and the forward forecast" |
| 0:50 | Inventory risk and replenishment | scroll to Potential transfer sources; sort by units sold | "For each stockout, which store holds the same SKU idle" |
| 1:15 | same page | download the CSV of exceptions | "Planners take this list into the weekly review" |
| 1:25 | Data quality and pipeline | show reconciliation 40/40 and the Delta version table | "The numbers are reconciled and every table is versioned" |
| 1:45 | sidebar | clear filters | hand back to Alex |

Fallback if the live app fails while recording: use the screenshots in `Docs/generated/dashboard/` (produced by the
automated smoke test) and continue the narration.

## Recording checklist (human tasks)

- All three members on camera with clear audio; record in 1080p (MP4) or upload as an unlisted video.
- Rehearse once with a timer; the requirement is 10-15 minutes, strictly enforced.
- Put the final video link in `README.md` ("Presentation video") and `Video/README.md`.

# RetailIQ Analytics — Presentation Style Guide

Version 1.0 · November 8, 2026

This is the working visual standard for the team's future project presentations. It defines a new style; it does not preserve the burgundy-and-cream styling of the earlier deck. No new PPT has been created as part of this style-setting step.

## Visual direction

Use a white, editorial layout with charcoal typography and a restrained cobalt accent. Slides should feel like a team explaining its evidence, with the chart or diagram doing most of the work. Keep backgrounds plain and spacing generous. Avoid ornamental backgrounds, gradients, shadows, rounded card grids, repeated icons, and colored table headers.

## Brand and color

| Role | Color | Use |
| --- | --- | --- |
| Background | #FFFFFF | Default slide background |
| Main text | #202124 | Titles, body text, chart labels |
| Secondary text | #62666D | Captions, sources, secondary axes |
| Brand and focal series | #315BCD | RetailIQ wordmark and the one series the audience should follow |
| Reference marks | #D9DCE2 | Baselines, context series, light chart guides |
| Exceptions | #BB603E | Unmatched records, negative inventory, other issues needing attention |

Keep roughly 90% of the slide area white or neutral. Use color where it identifies a series or calls attention to an exception. Avoid filling the canvas with the accent color. Pair color with words, numbers, or line styles.

The brand is the text wordmark **RetailIQ**, with **Analytics** secondary when needed. Use a wordmark rather than inventing a pictorial AI, brain, cloud, or shopping-cart logo.

## Typography and geometry

- Canvas: 16:9 widescreen.
- Font: Arial throughout. Use regular and bold. Avoid combining several font families.
- Main cover title: 36–42 pt. Interior slide title: 30–34 pt.
- Body and key chart labels: 20–22 pt, with 18 pt as the minimum for necessary supporting text.
- Key numbers: 46–60 pt when the number is the main evidence on the slide.
- Source notes: 10–11 pt, placed consistently at the bottom left.
- Outer margins: at least 0.55 inches. Align titles, charts, and captions to the same left edge.
- Titles: sentence case. Avoid all-capital section labels throughout the deck.
- Footer: a small RetailIQ wordmark and page number. Do not repeat the course title, project title, and team name on every slide.
- Use one main visual and one takeaway per slide. Aim for 40–70 body words, excluding direct chart labels and citations. Use speaker notes for field lists and detailed methods.

## Five reusable slide layouts

### 1. Project overview

Use the project title at the upper left, followed by a single plain-language objective. Underneath, show a short visual relationship between the operational problem, the planned output, and the decision it supports. Keep the executive summary and expected business value concise. Do not add a separate decorative cover when only five slides are available.

### 2. Business use case

Show the two inventory consequences as parallel text blocks: stockouts and excess stock. Follow with the planner's decision and the proposed dashboard/forecast output. Use one simple diagram only if it clarifies the decision. Show cost figures only after a defensible calculation exists.

### 3. Data and pipeline

Use an editable left-to-right pipeline with short stage labels and the relevant tool under each stage. Keep the actual data sources visually distinct from proposed tools. Include no more than five main stages. Use a small technical inset only when the audience needs it.

### 4. Data profile and data quality

Let the question determine the visual:

| Information | Preferred visual |
| --- | --- |
| Stores, SKUs, rows, date coverage | A few large directly labeled numbers, plus a timeline where useful |
| Sales vs. inventory row counts or file sizes | Two directly labeled horizontal bars with the same scale and units |
| Sales-to-inventory match rate | A single 100% stacked bar with matched and unmatched counts |
| Missingness across fields | A sorted horizontal bar chart, omitting fields with no missing values if space is limited |
| Demand over time | A line chart with meaningful dates and units |
| Actuals vs. forecast | Actual and forecast lines, with a clearly marked holdout interval |
| Model performance | A small directly labeled comparison chart using a consistent error metric |
| Matching rules or transformations | A compact key diagram or short annotated sequence |

Use charts only when they communicate a relationship. Zero duplicate records can be stated in a short sentence rather than plotted. Do not mix unrelated percentages into one comparison chart. Always make the denominator clear.

A five-slide proposal may split the data story over two pages by combining executive summary and business use case on the first page. Prefer a clear six-page deck to an unreadable five-page deck only if the assignment allows it.

### 5. Team

Use three equally sized vertical columns for Byron Xia, Alex Mao, and Guozheng Wang, following the latest supplied roster. Use the same text hierarchy and spacing for each person. Include a one-line background and a one-line interest or confirmed project role. If photos are supplied, use the same rectangular crop and neutral treatment for all three. If photos are not supplied, use a clean typographic layout. Do not generate portraits of real team members.

Use **RetailIQ Analytics** as the team name. The uploaded earlier team deck uses **Leo Wang**; the latest user-provided text uses **Guozheng Wang**. Use Guozheng Wang going forward unless the team supplies a preferred display name.

## Chart rules

- Use directly labeled lines and bars whenever practical. Avoid legends that require repeated lookup.
- Keep comparable charts on comparable scales. Start quantitative bar axes at zero.
- Label units and distinguish observation counts from product-store combinations.
- Use charcoal or light gray for context and cobalt for the focal result. Reserve rust for exceptions.
- Avoid 3D charts, decorative gauges, donut charts for a single percentage, and screenshots of data tables.
- Keep required charts and diagrams editable in the final PPT.
- Use at most one small table per short proposal deck, only when exact lookup across several fields is necessary. Do not convert every paragraph into a table or cards.
- Avoid stock images and decorative icons on analytical slides. Use real visuals only when they contribute evidence or explain the business process.

## Writing and evidence

- Use a descriptive title for setup slides and a supported finding for results slides.
- Separate plans from completed work. Use 'Planned' for unimplemented tools and workflows.
- Keep business value tied to a decision and a measurable outcome.
- Do not claim realized savings or reduced stockouts before evaluation.
- Put source URLs, metric definitions, and methodological detail in speaker notes. Put material limitations beside the finding.
- Use American English, including 'color,' 'modeling,' and 'standardize.'

## Current project content rules

- Project: **Retail Demand Forecasting & Inventory Planning**.
- Team: **RetailIQ Analytics**.
- Team members: **Byron Xia, Alex Mao, Guozheng Wang**.
- Selected source: **Retail Transactions and Stocks Data, Mendeley Data, version 1**, DOI **10.17632/27x8mjm8k4.1**.
- Dataset URL: https://data.mendeley.com/datasets/27x8mjm8k4/1
- Do not describe this selected dataset as the Kaggle Corporación Favorita dataset. Those are different datasets.
- Use **Retail / Apparel & Footwear** for the selected data. Its three divisions are Femme Footwear, Junior Apparel, and Scholar Footwear. Grocery would describe a different business context.
- The user's proposed stack is Python/Pandas, PostgreSQL, Snowflake, scikit-learn, and Tableau or Streamlit. Treat the visualization choice as open, and the stack as planned.
- Stock Status records pricing tiers such as Full Price and Clearance. It is not a stockout indicator.

### Verified data profile for future decks

| Item | Sales | Inventory |
| --- | --- | --- |
| Filename | retail_sales_ml_apl.csv | retail_inventory_ml_apl.csv |
| Observations | 125,751 | 284,755 |
| Attributes | 17 | 18 |
| Uncompressed bytes | 39,072,489 | 99,994,250 |
| Decimal MB | 39.07 | 99.99 |
| Binary MiB | 37.26 | 95.36 |

Combined size: **139.07 MB**, equivalent to **132.62 MiB**. If the deck uses approximately 132.7, label the unit as MiB rather than MB. Both files cover 40 stores, 2,326 products and three divisions. Observed sales span June 1, 2025 through April 24, 2026. Inventory Start Date spans the same interval. End Date includes the sentinel 9999-12-31, which is not observed future coverage.

Initial profiling, performed November 8, 2026:

- Required join keys have no nulls, and both files have zero exact duplicate rows.
- Inventory quantity is negative in **1,380 / 284,755 rows (0.48%)**.
- Under the initial inclusive interval join, **92,591 / 125,751 sales rows match inventory (73.63%)**. The remaining **33,160 (26.37%)** do not match. These are initial linkage results, not a measured stockout rate.
- Join keys: Store, Product No, Sales Channel, with Transaction Date between Start Date and End Date. Verify endpoint semantics before finalizing the rule.
- All **7,491 return rows** lack Reason of Return. Is Return is populated and supports separating returns from gross sales.
- There are **22,701 open-ended inventory intervals**. Bound them at the analysis date when materializing a dated inventory mart.
- Do not treat unmatched inventory as zero inventory. Keep it unknown and investigate coverage gaps.

## Final review checklist

Check that the slide has a clear purpose, the data source is consistent, units and denominators are visible, labels fit, and planned work does not read as completed work. Review every slide at presentation size. Keep the same color mapping, font, margins, chart treatment and team naming across subsequent decks.

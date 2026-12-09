# Cross-layer reconciliation

Batch `mendeley-27x8mjm8k4-v1-a0e2ea857009`. Expected values come from the profile of the landed source files.
Each layer is measured independently. Currency sums use a tolerance of 0.01.

| Layer | Metric | Value | Expected | Difference | Status |
| --- | --- | ---: | ---: | ---: | --- |
| postgres | sales_rows | 125,751.00 | 125,751.00 | 0.00 | **PASS** |
| postgres | net_units | 116,995.00 | 116,995.00 | 0.00 | **PASS** |
| postgres | net_sales | 10,482,110.25 | 10,482,110.25 | 0.00 | **PASS** |
| postgres | net_cogs | 5,847,751.10 | 5,847,751.10 | -0.00 | **PASS** |
| postgres | return_lines | 7,491.00 | 7,491.00 | 0.00 | **PASS** |
| postgres | inventory_rows | 284,755.00 | 284,755.00 | 0.00 | **PASS** |
| postgres | open_intervals | 22,701.00 | 22,701.00 | 0.00 | **PASS** |
| postgres | negative_on_hand_rows | 1,380.00 | 1,380.00 | 0.00 | **PASS** |
| postgres | products | 2,326.00 | 2,326.00 | 0.00 | **PASS** |
| postgres | stores | 40.00 | 40.00 | 0.00 | **PASS** |
| bronze | sales_rows | 125,751.00 | 125,751.00 | 0.00 | **PASS** |
| bronze | net_units | 116,995.00 | 116,995.00 | 0.00 | **PASS** |
| bronze | net_sales | 10,482,110.25 | 10,482,110.25 | 0.00 | **PASS** |
| bronze | net_cogs | 5,847,751.10 | 5,847,751.10 | -0.00 | **PASS** |
| bronze | return_lines | 7,491.00 | 7,491.00 | 0.00 | **PASS** |
| bronze | inventory_rows | 284,755.00 | 284,755.00 | 0.00 | **PASS** |
| bronze | open_intervals | 22,701.00 | 22,701.00 | 0.00 | **PASS** |
| bronze | negative_on_hand_rows | 1,380.00 | 1,380.00 | 0.00 | **PASS** |
| silver | sales_rows | 125,751.00 | 125,751.00 | 0.00 | **PASS** |
| silver | net_units | 116,995.00 | 116,995.00 | 0.00 | **PASS** |
| silver | net_sales | 10,482,110.25 | 10,482,110.25 | 0.00 | **PASS** |
| silver | net_cogs | 5,847,751.10 | 5,847,751.10 | -0.00 | **PASS** |
| silver | return_lines | 7,491.00 | 7,491.00 | 0.00 | **PASS** |
| silver | gross_units | 124,542.00 | 124,542.00 | 0.00 | **PASS** |
| silver | inventory_rows | 284,755.00 | 284,755.00 | 0.00 | **PASS** |
| silver | open_intervals | 22,701.00 | 22,701.00 | 0.00 | **PASS** |
| silver | negative_on_hand_rows | 1,380.00 | 1,380.00 | 0.00 | **PASS** |
| silver | products | 2,326.00 | 2,326.00 | 0.00 | **PASS** |
| silver | stores | 40.00 | 40.00 | 0.00 | **PASS** |
| gold | sales_rows | 125,751.00 | 125,751.00 | 0.00 | **PASS** |
| gold | net_units | 116,995.00 | 116,995.00 | 0.00 | **PASS** |
| gold | net_sales | 10,482,110.25 | 10,482,110.25 | 0.00 | **PASS** |
| gold | net_cogs | 5,847,751.10 | 5,847,751.10 | -0.00 | **PASS** |
| gold | return_lines | 7,491.00 | 7,491.00 | 0.00 | **PASS** |
| gold | gross_units | 124,542.00 | 124,542.00 | 0.00 | **PASS** |
| gold | products | 2,326.00 | 2,326.00 | 0.00 | **PASS** |
| gold | stores | 40.00 | 40.00 | 0.00 | **PASS** |
| gold_weekly_mart | gross_units | 124,542.00 | 124,542.00 | 0.00 | **PASS** |
| gold_weekly_mart | net_sales | 10,482,110.25 | 10,482,110.25 | 0.00 | **PASS** |
| gold_inventory_daily | snapshot_rows | 9,366,984.00 | 9,366,984.00 | 0.00 | **PASS** |

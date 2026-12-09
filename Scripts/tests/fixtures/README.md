# Test fixtures

`retail_sales_ml_apl.csv` and `retail_inventory_ml_apl.csv` are verbatim line subsets (3 stores x 30 SKUs)
of the source files, produced by `Scripts/tools/make_fixtures.py`. `fixture_manifest.yaml` pins their SHA-256
digests so the automated tests run the real acquisition and verification code.

Source: Smith, J. (2026). *Retail Transactions and Stocks Data* (Version 1) [Data set]. Mendeley Data.
https://doi.org/10.17632/27x8mjm8k4.1. Licensed CC BY 4.0. The subset is unmodified apart from row selection.

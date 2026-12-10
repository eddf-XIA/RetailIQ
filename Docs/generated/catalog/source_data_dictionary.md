# Source data dictionary

Generated from the data contract (`retailiq/quality/contracts.py`) and the profiling run.
Source: Smith (2026), Retail Transactions and Stocks Data v1, Mendeley Data, doi:10.17632/27x8mjm8k4.1, CC BY 4.0.

## sales (`retail_sales_ml_apl.csv`)

| Source column | Canonical name | Type | Nullable | Null % | Distinct | Meaning |
| --- | --- | --- | --- | --- | --- | --- |
| `Transaction Date` | `transaction_date` | date | no | 0.0 | 326 | Business date of the sales line (ISO-8601). |
| `Sales Type` | `sales_type` | string | no | 0.0 | 5 | Price status at sale: Full Price, Promo, Markdown Tier 1/2, Clearance. |
| `Is Return` | `is_return` | flag | no | 0.0 | 2 | 1 when the line is a customer return (negative quantity and value). |
| `Reason of Return` | `return_reason` | string | yes | 100.0 | 1 | Return reason code. Empty for every row in version 1. |
| `Supplier` | `supplier` | string | no | 0.0 | 30 | Pseudonymised vendor code (Vendor NNNN). |
| `Product No` | `product_no` | string | no | 0.0 | 2326 | SKU identifier (PROD-NNNNNN). Natural key of a product. |
| `Product Description` | `product_description` | string | no | 0.0 | 2313 | Free-text description; embeds a style reference code and the segment code. |
| `Product Division` | `product_division` | string | no | 0.0 | 3 | Level 1 of the product hierarchy. |
| `Product Category` | `product_category` | string | no | 0.0 | 27 | Level 2 of the product hierarchy. |
| `Product Subcategory` | `product_subcategory` | string | no | 0.0 | 51 | Level 3 of the product hierarchy. |
| `Product Segment` | `product_segment` | string | no | 0.0 | 600 | Level 4: segment code (SEG-NNNNNN) followed by a label. |
| `Store` | `store` | string | no | 0.0 | 40 | Pseudonymised store code (STR-NNNN). |
| `Sales Channel` | `sales_channel` | string | no | 0.0 | 1 | Sales channel. Single value 'Channel Alpha' in version 1. |
| `Qty Sold` | `qty_sold` | decimal | no | 0.0 | 18 | Units on the line; negative for returns. |
| `Sales Amount` | `sales_amount` | decimal | no | 0.0 | 996 | Net sales value of the line in the source currency; negative for returns. |
| `Cogs` | `cogs` | decimal | no | 0.0 | 4992 | Cost of goods sold for the line; negative for returns. |
| `Number of Transactions` | `number_of_transactions` | int | no | 0.0 | 14 | Count of POS transactions aggregated into the line. |

## inventory (`retail_inventory_ml_apl.csv`)

| Source column | Canonical name | Type | Nullable | Null % | Distinct | Meaning |
| --- | --- | --- | --- | --- | --- | --- |
| `Start Date` | `start_date` | date | no | 0.0 | 328 | First business date on which the on-hand state applies (inclusive). |
| `End Date` | `end_date` | date | no | 0.0 | 328 | Last business date of the state (inclusive); 9999-12-31 marks an open (current) state. |
| `Stock Status` | `stock_status` | string | no | 0.0 | 5 | Price status of the stock: Full Price, Promo, Markdown Tier 1/2, Clearance. Not a stockout flag. |
| `Supplier` | `supplier` | string | no | 0.0 | 30 | Pseudonymised vendor code. |
| `Product No` | `product_no` | string | no | 0.0 | 2326 | SKU identifier (PROD-NNNNNN). |
| `Product Description` | `product_description` | string | no | 0.0 | 2313 | Free-text description. |
| `Product Division` | `product_division` | string | no | 0.0 | 3 | Level 1 of the product hierarchy. |
| `Product Category` | `product_category` | string | no | 0.0 | 27 | Level 2 of the product hierarchy. |
| `Product Subcategory` | `product_subcategory` | string | no | 0.0 | 51 | Level 3 of the product hierarchy. |
| `Product Segment` | `product_segment` | string | no | 0.0 | 600 | Level 4: segment code and label. |
| `Store` | `store` | string | no | 0.0 | 40 | Pseudonymised store code (STR-NNNN). |
| `Store Type` | `store_type` | string | no | 0.0 | 1 | Store format. Single value 'Retail Storefront' in version 1. |
| `Sales Channel` | `sales_channel` | string | no | 0.0 | 1 | Sales channel. Single value 'Channel Alpha'. |
| `Qty on hand` | `qty_on_hand` | int | no | 0.0 | 38 | End-of-day units on hand during the interval; can be negative. |
| `Stocks Selling Amount` | `stocks_selling_amount` | decimal | no | 0.0 | 633 | On-hand retail value = qty_on_hand x stock_unit_selling_price. |
| `Cost of Stocks` | `cost_of_stocks` | decimal | no | 0.0 | 20554 | On-hand book cost; zero-quantity records can carry a residual cost. |
| `Stock Unit Selling Price` | `stock_unit_selling_price` | decimal | no | 0.0 | 80 | Current unit retail price; 0 on zero-quantity records. |
| `Stock Unit Cost Price` | `stock_unit_cost_price` | decimal | no | 0.0 | 16137 | Current unit cost; 0 on zero-quantity records. |

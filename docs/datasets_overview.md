# Datasets Overview — Columns Present & Missing Features for Better Training

This guide explains every dataset available in `datasets/` (and synthetic data in `data-science/datasets/synthetic/`), the exact columns present in each file, and which missing operational columns would make ML training and real-time decision-making even stronger.

---

## 1. M5 Forecasting Dataset (`datasets/m5-forecasting-accuracy/`)
Used for **Demand Forecasting** (`XGBoost`) and **Inventory Optimisation**. It records 5+ years of daily Walmart retail unit sales (`2011-01-29` to `2016-06-19`) across `3,049` products and `10` stores (`CA`, `TX`, `WI`).

### Files & Columns Present
- **`calendar.csv` (`1,969` rows × `14` cols):**
  `date`, `wm_yr_wk`, `weekday`, `wday`, `month`, `year`, `d`, `event_name_1`, `event_type_1`, `event_name_2`, `event_type_2`, `snap_CA`, `snap_TX`, `snap_WI`
- **`sell_prices.csv` (`6,841,121` rows × `4` cols):**
  `store_id`, `item_id`, `wm_yr_wk`, `sell_price`
- **`sales_train_validation.csv` (`30,490` rows × `1,919` cols) & `sales_train_evaluation.csv` (`30,490` rows × `1,947` cols):**
  `id`, `item_id`, `dept_id`, `cat_id`, `store_id`, `state_id`, plus daily sales columns `d_1`..`d_1913` (validation) / `d_1`..`d_1941` (evaluation)
- **`sample_submission.csv`** (competition submission template)

### Missing Columns That Would Improve Training
- **`stockout_flag` / `on_hand_qty`:** Right now, `68%` of daily cells are `0` sales, and the model cannot tell whether `0` means "nobody wanted it" or "the shelf was empty". Having historical stockouts would prevent under-forecasting high-demand items.
- **`promo_flag` / `discount_pct`:** Knowing when items were on markdown or featured in flyers would sharpen spike predictions.
- **`unit_cost` & `supplier_lead_time_days`:** Needed for exact EOQ/Safety Stock calculations without cost margin assumptions.

---

## 2. DataCo Smart Supply Chain Dataset (`datasets/DataCoSupplyChainDataset.csv/`)
Used for **Shipment Delay Prediction** (`RandomForest` classifier & duration regressor) and **Anomaly Detection**. Contains `180,519` order-item rows (`172,765` active shipments after excluding `7,754` canceled orders).

### File & Columns Present (`53` cols)
- **Shipping & Delay Fields:** `Type`, `Days for shipping (real)`, `Days for shipment (scheduled)`, `Delivery Status`, `Late_delivery_risk`, `Shipping Mode`, `order date (DateOrders)`, `shipping date (DateOrders)`
- **Order & Financials:** `Order Id`, `Order Item Id`, `Order Status`, `Order Item Quantity`, `Order Item Product Price`, `Order Item Discount`, `Order Item Discount Rate`, `Order Item Profit Ratio`, `Sales`, `Sales per customer`, `Order Item Total`, `Benefit per order`, `Order Profit Per Order`
- **Geography & Customer:** `Market`, `Order Region`, `Order Country`, `Order State`, `Order City`, `Order Zipcode`, `Latitude`, `Longitude`, `Customer Id`, `Order Customer Id`, `Customer Segment`, `Customer Country`, `Customer State`, `Customer City`, `Customer Street`, `Customer Zipcode`, `Customer Fname`, `Customer Lname`, `Customer Email`, `Customer Password`
- **Product & Category:** `Product Card Id`, `Product Category Id`, `Category Id`, `Category Name`, `Department Id`, `Department Name`, `Product Name`, `Product Price`, `Product Status`, `Order Item Cardprod Id`, `Product Description`, `Product Image`

*(Leakage Note: `shipping date (DateOrders)` correlates `0.9974` with `Days for shipping (real)`, so it is excluded from pre-delivery prediction features.)*

### Missing Columns That Would Improve Training
- **`origin_lat` / `origin_lng` & `route_distance_km`:** DataCo has destination coordinates (`Latitude`, `Longitude`) but no origin warehouse coordinates or actual transit distance.
- **`carrier_id` & `carrier_historical_on_time_rate`:** Currently only `Shipping Mode` (`Standard Class`, `Second Class`, etc.) is available; knowing which specific carrier handled the shipment is one of the strongest delay predictors.
- **`weather_severity` / `port_congestion_index`:** External disruption signals at order/dispatch time would lift classification ROC-AUC well above `~0.78`.

---

## 3. Olist Brazilian E-Commerce Dataset (`datasets/olist_customers_dataset.csv/`)
Used for **Supplier Reliability Analysis** (`3,095` sellers), **Secondary Shipment Delay Benchmark** (`96,470` delivered orders), and **Freight Cost Anomaly Detection**.

### Files & Columns Present (`9` tables)
- **`olist_orders_dataset.csv` (`99,441` × `8`):** `order_id`, `customer_id`, `order_status`, `order_purchase_timestamp`, `order_approved_at`, `order_delivered_carrier_date`, `order_delivered_customer_date`, `order_estimated_delivery_date`
- **`olist_order_items_dataset.csv` (`112,650` × `7`):** `order_id`, `order_item_id`, `product_id`, `seller_id`, `shipping_limit_date`, `price`, `freight_value`
- **`olist_sellers_dataset.csv` (`3,095` × `4`):** `seller_id`, `seller_zip_code_prefix`, `seller_city`, `seller_state`
- **`olist_customers_dataset.csv` (`99,441` × `5`):** `customer_id`, `customer_unique_id`, `customer_zip_code_prefix`, `customer_city`, `customer_state`
- **`olist_order_reviews_dataset.csv` (`104,719` × `7`):** `review_id`, `order_id`, `review_score`, `review_comment_title`, `review_comment_message`, `review_creation_date`, `review_answer_timestamp`
- **`olist_products_dataset.csv` (`32,951` × `9`):** `product_id`, `product_category_name`, `product_name_lenght`, `product_description_lenght`, `product_photos_qty`, `product_weight_g`, `product_length_cm`, `product_height_cm`, `product_width_cm`
- **`olist_order_payments_dataset.csv` (`103,886` × `5`):** `order_id`, `payment_sequential`, `payment_type`, `payment_installments`, `payment_value`
- **`olist_geolocation_dataset.csv` (`1,000,163` × `5`):** `geolocation_zip_code_prefix`, `geolocation_lat`, `geolocation_lng`, `geolocation_city`, `geolocation_state`
- **`product_category_name_translation.csv` (`71` × `2`):** `product_category_name`, `product_category_name_english`

### Missing Columns That Would Improve Training
- **`defect_rejection_rate` / `return_reason`:** Olist has `review_score` (used as a satisfaction proxy), not factory quality-control rejection counts or structured return reasons.
- **`supplier_failure_label` / `contract_default_flag`:** Olist has no ground-truth supplier bankruptcy or default label, which is why our system uses a transparent weighted reliability score instead of a fabricated failure classifier.
- **`seller_capacity_per_day`:** Needed to know whether an alternative seller can actually absorb an emergency bulk reorder.

---

## 4. Synthetic Datasets (`data-science/datasets/synthetic/`)
Because public datasets do not include live warehouse stock or private fleet road matrices, two clearly labelled synthetic datasets exist for controlled experimentation:
- **`synthetic_inventory_levels.csv` (`is_synthetic_stock = True`):** Simulates `synthetic_stock_on_hand`, `assumed_lead_time_days`, `assumed_ordering_cost`, and `assumed_holding_rate` for 500 top M5 SKUs. In production, these come directly from the SQL `inventory` table.
- **`synthetic_routing_scenario.json` (`is_synthetic_routing_data = True`):** Simulates 15 delivery hub coordinates, demands, time windows, and `1.3x` Haversine road distances for OR-Tools VRPTW. In production, these come from live ERP orders and a road-routing matrix API (e.g., OSRM).

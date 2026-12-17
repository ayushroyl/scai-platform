# Dataset Documentation

## 1. M5 Forecasting Dataset (Walmart Retail Sales)
- **Source:** [Kaggle M5 Forecasting - Accuracy](https://www.kaggle.com/competitions/m5-forecasting-accuracy/data)
- **License & Attribution:** Hosted on Kaggle under the M5 competition terms (academic/non-commercial research and competition usage; Walmart / Makridakis Open Forecasting Center).
- **Files Used:**
  - `calendar.csv` (1,969 rows, 14 cols, `2011-01-29` to `2016-06-19`): Daily calendar dates, weekday indices, fiscal week ID (`wm_yr_wk`), special events (`event_name_1`, `event_type_1`, `event_name_2`, `event_type_2`), and state-level SNAP nutrition-assistance flags (`snap_CA`, `snap_TX`, `snap_WI`).
  - `sell_prices.csv` (6,841,121 rows, 4 cols): Weekly selling prices per `(store_id, item_id, wm_yr_wk)` ranging from `$0.01` to `$107.32` (median `$3.47`).
  - `sales_train_validation.csv` (30,490 rows, `d_1`..`d_1913`): Historical daily unit sales across 3,049 products × 10 stores (3 states: `CA`, `TX`, `WI`; 3 categories: `FOODS`, `HOBBIES`, `HOUSEHOLD`; 7 departments). Zero-sales rate: `68.20%`.
  - `sales_train_evaluation.csv` (30,490 rows, `d_1`..`d_1941`): Extended training/evaluation table adding 28 days (`d_1914`..`d_1941`). Zero-sales rate: `68.00%`.
- **Beginner-Friendly Explanation:**
  Think of `sales_train_evaluation.csv` as a wide spreadsheet where each row is one specific product at one specific store (e.g., `FOODS_1_001` at `CA_1`) and each column (`d_1` to `d_1941`) is the number of units sold on that day. To train machine learning models, we reshape ("melt") those 1,941 daily columns into rows, attach calendar dates/holidays using `d`, and attach weekly prices using `(store_id, item_id, wm_yr_wk)`. Missing prices before a product's launch week are explicitly flagged (`price_missing = 1`) rather than backfilled from future weeks.

## 2. DataCo Smart Supply Chain Dataset
- **Source:** [Kaggle DataCo Smart Supply Chain](https://www.kaggle.com/datasets/shashwatwork/dataco-smart-supply-chain-for-big-data-analysis)
- **License & Attribution:** Published on Kaggle (`CC0 / Public Dataset` attribution to DataCo Global supply chain repository).
- **Shape & Scope:** `180,519` order-item rows, `53` columns (`172,765` active/completed shipments after excluding `7,754` canceled shipments).
- **Leakage Guard:** Inspection showed `shipping date (DateOrders)` minus `order date (DateOrders)` has `0.9974` correlation with `Days for shipping (real)`. Therefore, `shipping date (DateOrders)`, `Days for shipping (real)`, `Delivery Status`, `Order Status`, and `Late_delivery_risk` are strictly excluded from prediction input features.

## 3. Olist Brazilian E-Commerce Dataset
- **Source:** [Kaggle Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)
- **License & Attribution:** `CC BY-NC-SA 4.0` (Olist Store).
- **Files Used:** `olist_orders_dataset.csv` (`99,441` orders), `olist_order_items_dataset.csv` (`112,650` items), `olist_sellers_dataset.csv` (`3,095` sellers), `olist_customers_dataset.csv` (`99,441` customers), `olist_order_reviews_dataset.csv` (`104,719` reviews), `olist_products_dataset.csv`, `olist_geolocation_dataset.csv`, `product_category_name_translation.csv`.
- **Limitation:** Olist has no ground-truth supplier bankruptcy/failure label or factory defect rejection count; customer `review_score` is explicitly documented as a satisfaction proxy.

## 4. Synthetic Datasets (`datasets/synthetic/`)
- **Inventory (`synthetic_inventory_levels.csv`):** Because M5 contains retail sales and prices—not live warehouse stock on hand—we generate a clearly labelled synthetic stock dataset (`is_synthetic_stock = True`) with simulated days-of-cover, lead times, and holding/ordering costs to run EOQ, ROP, Safety Stock, and stockout-risk optimization alongside real M5 demand statistics.
- **Routing (`synthetic_routing_nodes.csv`, `synthetic_routing_scenario.json`):** Clearly labelled synthetic warehouse-to-store coordinates, vehicle capacities, time windows, and 1.3x Haversine road-circuity distances for OR-Tools VRP demonstration (`is_synthetic_routing_data = True`). Not live GPS vehicle tracking.

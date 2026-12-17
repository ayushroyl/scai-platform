# Integration Contracts (`data-science` ↔ Backend, Agents, Frontend)

All inference modules validate outputs via Pydantic schemas defined in `src/common/schemas.py`.

---

## 1. Demand Forecasting (`inference/demand_inference.py`)
- **Python Entrypoint:**
  ```python
  from inference.demand_inference import predict_demand
  result = predict_demand(product_id="FOODS_1_001", store_id="CA_1", horizon_days=7)
  ```
- **Required Inputs:** `product_id: str`, `store_id: str`, `horizon_days: int` (`7`, `14`, or `28`; valid `1..28`).
- **Output JSON Schema:**
  ```json
  {
    "product_id": "FOODS_1_001",
    "store_id": "CA_1",
    "forecast_horizon_days": 7,
    "predicted_demand": 5.42,
    "model_name": "XGBoost",
    "model_version": "1.0.0",
    "daily_forecasts": [
      {
        "product_id": "FOODS_1_001",
        "store_id": "CA_1",
        "forecast_date": "2016-05-23",
        "forecast_horizon_days": 7,
        "predicted_demand": 0.77,
        "prediction_lower": 0.0,
        "prediction_upper": 2.01,
        "interval_method": "empirical_validation_residual_quantiles_80pct",
        "model_name": "XGBoost",
        "model_version": "1.0.0"
      }
    ]
  }
  ```

---

## 2. Shipment Delay Prediction (`inference/shipment_inference.py`)
- **Python Entrypoint:**
  ```python
  from inference.shipment_inference import predict_shipment_delay
  result = predict_shipment_delay({
      "shipment_id": "SH-1042",
      "scheduled_shipping_days": 2,
      "shipping_mode": "Second Class",
      "order_item_quantity": 2,
      "product_price": 99.99,
      "sales": 199.98,
      "latitude": 18.25,
      "longitude": -66.03,
      "order_date": "2026-12-01T10:30:00"
  })
  ```
- **Output JSON Schema:**
  ```json
  {
    "shipment_id": "SH-1042",
    "delay_probability": 0.82,
    "predicted_delay_flag": true,
    "predicted_delay_days": 1.65,
    "risk_level": "HIGH",
    "top_risk_factors": ["cat__Shipping Mode_Second Class", "..."],
    "model_name": "XGBoost",
    "model_version": "1.0.0"
  }
  ```

---

## 3. Supplier Reliability (`inference/supplier_inference.py`)
- **Python Entrypoint:**
  ```python
  from inference.supplier_inference import SupplierReliabilityService
  svc = SupplierReliabilityService()
  record = svc.get_supplier_reliability(supplier_id="<seller_id>")
  top_risk = svc.get_top_risk_suppliers(limit=10, min_orders=10)
  ```
- **Output JSON Schema:** `SupplierReliabilityResult` (`supplier_id`, `supplier_score`, `risk_category`, `on_time_delivery_rate`, `average_lead_time_days`, `lead_time_std_days`, `order_fulfilment_rate`, `historical_order_volume`, `risk_factors`).

---

## 4. Inventory, Routing & Anomaly Outputs
- **Inventory:** `src/inventory_optimisation/inventory_engine.py` → `InventoryRecommendation` (`product_id`, `store_id`, `current_stock_assumption`, `forecast_daily_demand`, `eoq`, `safety_stock`, `reorder_point`, `recommended_order_quantity`, `abc_class`, `xyz_class`, `stockout_risk_score`, `stockout_risk_level`, `is_synthetic_stock`).
- **Routing:** `src/route_optimisation/vrp_solver.py` → `solve_vrp_ortools()` (`baseline`, `optimised`, `savings`, per-vehicle `OptimisedRouteResult`).
- **Anomalies:** `src/anomaly_detection/anomaly_detector.py` → `AnomalyDetectionResult` (`entity_id`, `entity_type`, `anomaly_detected`, `anomaly_type`, `severity`, `anomaly_score`, `detector_consensus`, `supporting_features`).

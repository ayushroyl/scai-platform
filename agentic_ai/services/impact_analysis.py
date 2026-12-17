"""Supply-chain dependency graph and cascading impact analysis service."""

from __future__ import annotations

from typing import Any

import networkx as nx

from agentic_ai.schemas.recovery import ImpactReport


def analyze_disruption_impact(
    event_id: str,
    event_type: str,
    payload: dict[str, Any],
    agent_context: dict[str, Any] | None = None,
) -> ImpactReport:
    """Build a verified entity dependency graph and compute cascading impact.

    Never invents relationships across unrelated datasets (M5, DataCo, Olist);
    only links entities present in verified event fields or provided mapping tables.
    """
    ctx = agent_context or {}
    g = nx.DiGraph()

    shipments: list[str] = []
    orders: list[str] = []
    products: list[str] = []
    warehouses: list[str] = []
    suppliers: list[str] = []
    edges: list[dict[str, str]] = []
    limitations: list[str] = []
    cascading_risks: list[str] = []

    def _add_node(kind: str, val: Any, bucket: list[str]) -> str | None:
        if val is None or str(val).strip() == "":
            return None
        s = str(val).strip()
        node_id = f"{kind}:{s}"
        if node_id not in g:
            g.add_node(node_id, kind=kind, label=s)
        if s not in bucket:
            bucket.append(s)
        return node_id

    def _link(src: str | None, dst: str | None, rel: str) -> None:
        if src and dst:
            g.add_edge(src, dst, relation=rel)
            edges.append({"source": src, "target": dst, "relation": rel})

    sup_node = _add_node("supplier", payload.get("supplier_id"), suppliers)
    wh_node = _add_node(
        "warehouse",
        payload.get("store_id") or payload.get("warehouse_id"),
        warehouses,
    )
    prod_node = _add_node("product", payload.get("product_id"), products)
    ship_node = _add_node("shipment", payload.get("shipment_id"), shipments)
    ord_node = _add_node("order", payload.get("order_id"), orders)

    for oid in payload.get("dependent_order_ids", []) or []:
        dep_ord = _add_node("order", oid, orders)
        _link(ship_node, dep_ord, "fulfils_order")

    for pid in payload.get("affected_product_ids", []) or []:
        dep_prod = _add_node("product", pid, products)
        _link(sup_node or ship_node, dep_prod, "supplies_or_carries")

    _link(sup_node, prod_node, "supplies_product")
    _link(sup_node, ship_node, "dispatches_shipment")
    _link(wh_node, prod_node, "stocks_product")
    _link(ship_node, wh_node, "inbound_to_warehouse")
    _link(ship_node, ord_node, "delivers_order")
    _link(prod_node, ord_node, "ordered_item")

    if not suppliers:
        limitations.append("No verified supplier_id linked to event payload.")
    if not warehouses:
        limitations.append("No verified warehouse/store_id linked to event payload.")
    if not products:
        limitations.append("No verified product_id linked to event payload.")
    if not orders and not shipments:
        limitations.append("No shipment_id or order_id linked to event payload.")

    # Assess cascading risks using upstream agent evidence
    ship_res = ctx.get("shipment_agent", {})
    inv_res = ctx.get("inventory_agent", {})
    sup_res = ctx.get("supplier_agent", {})

    delay_prob = float(ship_res.get("delay_probability", 0.0))
    delay_days = float(ship_res.get("predicted_delay_days", 0.0))
    stockout_prob = float(inv_res.get("stockout_risk_score", 0.0))
    sup_risk = str(sup_res.get("supplier", {}).get("risk_category", "")).upper()

    if delay_prob >= 0.6 or event_type == "shipment_delayed":
        cascading_risks.append(
            f"Inbound delay ({delay_days:.1f} est. days, prob {delay_prob:.0%}) "
            f"threatens downstream order fulfilment SLAs."
        )
    if stockout_prob >= 0.30 or inv_res.get("reorder_triggered"):
        cascading_risks.append(
            f"Warehouse stockout risk ({stockout_prob:.0%}) could stall customer orders "
            "if replenishment arrives after safety buffer exhaustion."
        )
    if sup_risk == "HIGH" or event_type == "supplier_reliability_deteriorated":
        cascading_risks.append(
            "High-risk supplier performance increases likelihood of repeat lead-time slippage."
        )
    if not cascading_risks:
        cascading_risks.append("Localized operational impact; monitor linked entities.")

    # Deterministic scope score based on verified entity count + severity signals
    entity_count = len(shipments) + len(orders) + len(products) + len(warehouses) + len(suppliers)
    base_scope = min(40.0, entity_count * 7.0)
    severity_boost = (delay_prob * 30.0) + (stockout_prob * 25.0) + (15.0 if sup_risk == "HIGH" else 0.0)
    impact_score = round(min(100.0, max(10.0, base_scope + severity_boost)), 2)

    return ImpactReport(
        event_id=event_id,
        affected_shipments=shipments,
        affected_orders=orders,
        affected_products=products,
        affected_warehouses=warehouses,
        affected_suppliers=suppliers,
        cascading_risks=cascading_risks,
        dependency_edges=edges,
        impact_scope_score=impact_score,
        data_limitations=limitations,
    )

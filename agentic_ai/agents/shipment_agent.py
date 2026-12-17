"""Shipment Agent: evaluates shipment delay probability, duration, and escalation."""

from __future__ import annotations

from agentic_ai.adapters.anomaly_adapter import AnomalyAdapter, get_anomaly_adapter
from agentic_ai.adapters.shipment_adapter import ShipmentAdapter, get_shipment_adapter
from agentic_ai.agents.base_agent import BaseAgent
from agentic_ai.schemas.agent_responses import AgentResponse, AgentTask, DataQualityInfo


class ShipmentAgent(BaseAgent):
    agent_name = "shipment_agent"

    def __init__(
        self,
        shipment_adapter: ShipmentAdapter | None = None,
        anomaly_adapter: AnomalyAdapter | None = None,
    ) -> None:
        super().__init__()
        self._shipment = shipment_adapter or get_shipment_adapter()
        self._anomaly = anomaly_adapter or get_anomaly_adapter()

    def _execute(self, task: AgentTask) -> AgentResponse:
        p = task.payload
        shipment_id = p.get("shipment_id") or p.get("order_id")
        if not shipment_id:
            return AgentResponse(
                agent_name=self.agent_name,
                status="partial",
                event_id=task.event_id,
                risk_level="low",
                findings=["No shipment_id or order_id provided; skipped delay model call."],
                data_quality=DataQualityInfo(missing_fields=["shipment_id"]),
            )

        req_payload = {**p, "shipment_id": str(shipment_id)}
        pred = self._shipment.predict_delay(req_payload)
        prob = pred["delay_probability"]
        days = pred["predicted_delay_days"]
        risk = pred["risk_level"]
        escalate = risk in ("high", "critical") or prob >= 0.65 or days >= 1.5

        findings = [
            f"Shipment {shipment_id} delay probability: {prob:.1%} "
            f"(estimated delay: {days:.2f} days, risk: {risk.upper()}).",
        ]
        if pred.get("top_risk_factors"):
            findings.append(f"Top model drivers: {', '.join(pred['top_risk_factors'][:3])}.")

        recommendations: list[str] = []
        if escalate:
            recommendations.append(
                "Escalate shipment disruption to Impact, Inventory, and Distribution agents."
            )
        else:
            recommendations.append("Continue standard carrier monitoring.")

        evidence = [
            {
                "source": "ShipmentDelayPredictor",
                "model_name": pred["model_name"],
                "model_version": pred["model_version"],
                "delay_probability": prob,
                "predicted_delay_days": days,
                "dependent_orders": p.get("dependent_order_ids", []),
            }
        ]

        # Optional anomaly score if real shipping duration is already reported
        if p.get("Days for shipping (real)") is not None:
            anom = self._anomaly.score_shipment_order(
                str(shipment_id),
                {
                    "Days for shipping (real)": float(p["Days for shipping (real)"]),
                    "delay_days": days,
                    "Order Item Quantity": float(p.get("order_item_quantity", 1)),
                    "Sales": float(p.get("sales", 100.0)),
                    "Order Item Discount Rate": float(p.get("discount_rate", 0.0)),
                },
            )
            if anom.get("ok") and anom.get("anomaly_detected"):
                findings.append(
                    f"Statistical anomaly flagged (score={anom['anomaly_score']})."
                )
                evidence.append(anom)

        return AgentResponse(
            agent_name=self.agent_name,
            status="success",
            event_id=task.event_id,
            risk_level="high" if escalate and risk == "medium" else risk,
            findings=findings,
            recommendations=recommendations,
            evidence=evidence,
            structured_data={
                **pred,
                "escalated": escalate,
                "request_inventory_check": escalate,
                "request_distribution_check": escalate,
            },
            data_quality=DataQualityInfo(
                synthetic_data_used=False,
                historical_data_used=True,
                missing_fields=pred.get("missing_fields", []),
            ),
            requires_human_approval=escalate,
        )

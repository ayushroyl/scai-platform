"""Supplier Agent: evaluates seller reliability and identifies higher-scoring alternatives."""

from __future__ import annotations

from agentic_ai.adapters.supplier_adapter import SupplierAdapter, get_supplier_adapter
from agentic_ai.agents.base_agent import BaseAgent
from agentic_ai.schemas.agent_responses import AgentResponse, AgentTask, DataQualityInfo


class SupplierAgent(BaseAgent):
    agent_name = "supplier_agent"

    def __init__(self, supplier_adapter: SupplierAdapter | None = None) -> None:
        super().__init__()
        self._supplier = supplier_adapter or get_supplier_adapter()

    def _execute(self, task: AgentTask) -> AgentResponse:
        p = task.payload
        partner_distributors = p.get("partner_distributors")
        if isinstance(partner_distributors, list) and partner_distributors:
            active_partners = [
                d for d in partner_distributors if d.get("partnership_status") == "ACTIVE"
            ]
            unverified = [
                d for d in partner_distributors if not d.get("last_verified_at")
            ]
            findings = [
                f"Evaluated {len(partner_distributors)} operational partner distributor(s) "
                f"(distinct from historical Olist benchmark sellers): {len(active_partners)} ACTIVE, "
                f"{len(unverified)} unverified."
            ]
            recs = [
                "Prioritise verified ACTIVE partner distributors with reliability >= 0.85 for backup sourcing."
            ]
            return AgentResponse(
                agent_name=self.agent_name,
                status="success",
                event_id=task.event_id,
                risk_level="medium" if len(active_partners) < len(partner_distributors) else "low",
                findings=findings,
                recommendations=recs,
                evidence=[{"operational_partner_distributors": partner_distributors}],
                structured_data={
                    "ok": True,
                    "active_count": len(active_partners),
                    "unverified_count": len(unverified),
                    "operational_partners_evaluated": True,
                },
                data_quality=DataQualityInfo(
                    historical_data_used=False,
                    notes=["Operational partner distributor registry evaluated separately from Olist sellers."],
                ),
            )

        supplier_id = p.get("supplier_id")
        if not supplier_id:
            top_risk = self._supplier.get_top_risk_suppliers(limit=3, min_orders=10)
            return AgentResponse(
                agent_name=self.agent_name,
                status="partial",
                event_id=task.event_id,
                risk_level="low",
                findings=[
                    "No specific supplier_id in event; surfaced top high-risk Olist sellers for awareness."
                ],
                evidence=[{"top_risk_olist_sellers": top_risk}],
                structured_data={"ok": False, "alternatives": []},
                data_quality=DataQualityInfo(
                    historical_data_used=True,
                    missing_fields=["supplier_id"],
                    notes=["Olist seller records represent historical marketplace sellers."],
                ),
            )

        res = self._supplier.evaluate_supplier(str(supplier_id))
        sup = res["supplier"]
        alts = res["alternatives"]
        risk = str(sup["risk_category"]).lower()

        findings = [
            f"Seller {supplier_id} reliability score: {sup['supplier_score']}/100 ({sup['risk_category']} risk).",
            f"On-time delivery rate: {sup['on_time_delivery_rate']:.1%}, "
            f"fulfilment rate: {sup['order_fulfilment_rate']:.1%}, "
            f"avg lead time: {sup['average_lead_time_days']:.1f}d.",
        ]
        if sup.get("risk_factors"):
            findings.append(f"Risk factors: {'; '.join(sup['risk_factors'])}.")

        recommendations: list[str] = []
        if risk in ("medium", "high") and alts:
            best = alts[0]
            recommendations.append(
                f"Evaluate alternative Olist seller {best['supplier_id']} "
                f"(score {best['supplier_score']}/100, on-time {best['on_time_delivery_rate']:.1%}) "
                "subject to B2B supplier verification."
            )
        else:
            recommendations.append("Retain current seller under standard SLA monitoring.")

        return AgentResponse(
            agent_name=self.agent_name,
            status="success",
            event_id=task.event_id,
            risk_level=risk if risk in ("low", "medium", "high") else "medium",
            findings=findings,
            recommendations=recommendations,
            evidence=[{"supplier_record": sup, "candidate_alternatives": alts}],
            structured_data=res,
            data_quality=DataQualityInfo(
                synthetic_data_used=False,
                historical_data_used=True,
                notes=[res["caveat"]],
            ),
            requires_human_approval=risk == "high",
        )

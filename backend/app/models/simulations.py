"""SQLAlchemy model for isolated What-if Simulation runs (never mutates operational tables)."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SimulationRun(Base):
    __tablename__ = "simulation_runs"
    __table_args__ = (
        CheckConstraint(
            "scenario_type IN ('TRANSPORTATION_CALAMITY','DISTRIBUTOR_FAILURE',"
            "'DEMAND_SPIKE','WAREHOUSE_LOSS','SUPPLIER_DELAY','COMBINED')",
            name="ck_sim_scenario_type",
        ),
        CheckConstraint(
            "status IN ('COMPLETED','FAILED')",
            name="ck_sim_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    simulation_code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    scenario_type: Mapped[str] = mapped_column(String(40), index=True)
    title: Mapped[str] = mapped_column(String(200))
    warehouse_id: Mapped[int | None] = mapped_column(
        ForeignKey("warehouses.id"), nullable=True, index=True
    )
    input_params_json: Mapped[str] = mapped_column(Text, default="{}")
    snapshot_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    baseline_refs_json: Mapped[str] = mapped_column(Text, default="{}")
    model_versions_json: Mapped[str] = mapped_column(Text, default="{}")
    engine_version: Mapped[str] = mapped_column(String(32), default="scai-sim-v1.0")
    results_json: Mapped[str] = mapped_column(Text, default="{}")
    assumptions_json: Mapped[str] = mapped_column(Text, default="[]")
    warnings_json: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(20), default="COMPLETED", index=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )

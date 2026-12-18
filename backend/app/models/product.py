from decimal import Decimal
from sqlalchemy import String, Numeric, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.database import Base

class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("unit_cost >= 0", name="ck_product_unit_cost"),
        CheckConstraint("holding_rate >= 0", name="ck_product_holding_rate"),
        CheckConstraint("ordering_cost >= 0", name="ck_product_ordering_cost"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    sku: Mapped[str] = mapped_column(
        String(50), unique=True, index=True
    )

    name: Mapped[str] = mapped_column(String(150))

    category: Mapped[str] = mapped_column(
        String(100), default="Paper"
    )

    unit: Mapped[str] = mapped_column(
        String(30), default="boxes"
    )

    unit_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00")
    )

    holding_rate: Mapped[Decimal] = mapped_column(
        Numeric(6, 4), default=Decimal("0.2000")
    )

    ordering_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("50.00")
    )

    abc_class: Mapped[str | None] = mapped_column(String(1), nullable=True)

    xyz_class: Mapped[str | None] = mapped_column(String(1), nullable=True)
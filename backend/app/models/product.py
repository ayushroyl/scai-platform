from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column
from app.db.database import Base

class Product(Base):
    __tablename__ = "products"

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
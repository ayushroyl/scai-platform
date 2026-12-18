from sqlalchemy import String, Float
from sqlalchemy.orm import Mapped, mapped_column
from app.db.database import Base

class Warehouse(Base):
    __tablename__ = "warehouses"

    id: Mapped[int] = mapped_column(primary_key=True)

    code: Mapped[str] = mapped_column(
        String(50), unique=True
    )

    name: Mapped[str] = mapped_column(String(150))

    location: Mapped[str] = mapped_column(String(200))

    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)

    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
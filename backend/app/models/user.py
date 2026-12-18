from sqlalchemy import String, CheckConstraint, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from app.db.database import Base

class User(Base):
    __tablename__ = 'users'
    __table_args__ = (
        CheckConstraint(
            "role IN ('admin','operator','driver','distributor','customer','viewer')",
            name='ck_users_role',
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20))
    assigned_warehouse_id: Mapped[int | None] = mapped_column(
        ForeignKey('warehouses.id'), nullable=True, index=True
    )

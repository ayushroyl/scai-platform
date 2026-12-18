"""Idempotent local demo data seeder (never overwrites existing SQLite records)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select

from app.core.security import hasher
from app.db.database import SessionLocal
from app.models.distributors import DistributorProductInventory, PartnerDistributor
from app.models.inventory import Inventory
from app.models.product import Product
from app.models.shipment import Shipment, ShipmentEvent
from app.models.user import User
from app.models.warehouse import Warehouse
from app.services.ml_lifecycle import bootstrap_model_registry

DEFAULT_DEMO_PASSWORD = "scai-demo-2026"


def seed_demo_data() -> dict[str, int]:
    created = {"users": 0, "warehouses": 0, "products": 0, "inventory": 0, "shipments": 0}
    with SessionLocal() as db:
        bootstrap_model_registry(db)

        wh_blr = db.scalar(select(Warehouse).where(Warehouse.code == "WH-BLR"))
        if wh_blr is None:
            wh_blr = Warehouse(
                code="WH-BLR",
                name="Bengaluru Central Hub",
                location="Bengaluru, Karnataka",
                latitude=12.9716,
                longitude=77.5946,
            )
            db.add(wh_blr)
            db.flush()
            created["warehouses"] += 1

        wh_mys = db.scalar(select(Warehouse).where(Warehouse.code == "WH-MYS"))
        if wh_mys is None:
            wh_mys = Warehouse(
                code="WH-MYS",
                name="Mysuru Regional Depot",
                location="Mysuru, Karnataka",
                latitude=12.2958,
                longitude=76.6394,
            )
            db.add(wh_mys)
            db.flush()
            created["warehouses"] += 1

        users_spec = [
            ("adarsh@scai-platform.ai", "admin", None),
            ("operator@scai-platform.ai", "operator", wh_blr.id),
            ("viewer@scai-platform.ai", "viewer", wh_blr.id),
            ("driver@scai-platform.ai", "driver", None),
            ("distributor@scai-platform.ai", "distributor", None),
            ("customer@scai-platform.ai", "customer", None),
        ]
        user_map: dict[str, User] = {}
        for uname, role, wh_id in users_spec:
            u = db.scalar(select(User).where(User.username == uname))
            if u is None:
                u = User(
                    username=uname,
                    password_hash=hasher.hash(DEFAULT_DEMO_PASSWORD),
                    role=role,
                    assigned_warehouse_id=wh_id,
                )
                db.add(u)
                db.flush()
                created["users"] += 1
            user_map[uname] = u

        products_spec = [
            ("MCU-STM32-X9", "32-Bit Industrial Microcontroller", "Semiconductors"),
            ("SRV-DRV-400W", "400W Brushless Servo Drive", "Motion Control"),
            ("BAT-LFP-48V", "48V LiFePO4 Power Module", "Energy Systems"),
        ]
        prod_map: dict[str, Product] = {}
        for sku, name, cat in products_spec:
            p = db.scalar(select(Product).where(Product.sku == sku))
            if p is None:
                p = Product(sku=sku, name=name, category=cat)
                db.add(p)
                db.flush()
                created["products"] += 1
            prod_map[sku] = p

        inv_spec = [
            (prod_map["MCU-STM32-X9"].id, wh_blr.id, 1200, 300, 5),
            (prod_map["SRV-DRV-400W"].id, wh_blr.id, 90, 120, 7),
            (prod_map["BAT-LFP-48V"].id, wh_mys.id, 400, 100, 4),
        ]
        for pid, wid, on_hand, safety, lt in inv_spec:
            inv = db.scalar(
                select(Inventory).where(
                    Inventory.product_id == pid, Inventory.warehouse_id == wid
                )
            )
            if inv is None:
                db.add(
                    Inventory(
                        product_id=pid,
                        warehouse_id=wid,
                        on_hand_qty=on_hand,
                        reserved_qty=0,
                        damaged_qty=0,
                        available_stock=on_hand,
                        safety_stock=safety,
                        lead_time_days=lt,
                    )
                )
                created["inventory"] += 1

        dist = db.scalar(
            select(PartnerDistributor).where(
                PartnerDistributor.distributor_code == "DIST-BLR-01"
            )
        )
        if dist is None:
            dist = PartnerDistributor(
                distributor_code="DIST-BLR-01",
                name="Deccan Rapid Logistics Partner",
                location="Bengaluru, Karnataka",
                city_region="Bengaluru",
                service_coverage="Karnataka",
                latitude=12.9352,
                longitude=77.6245,
                partnership_status="ACTIVE",
                reliability_score=0.94,
                avg_fulfilment_hours=18.0,
                owner_user_id=user_map["distributor@scai-platform.ai"].id,
            )
            db.add(dist)
            db.flush()
            db.add(
                DistributorProductInventory(
                    distributor_id=dist.id,
                    product_id=prod_map["SRV-DRV-400W"].id,
                    physical_stock=250,
                    reserved_stock=0,
                    damaged_stock=0,
                    daily_capacity=120,
                    emergency_capacity=80,
                    unit_price=Decimal("210.00"),
                    lead_time_days=2,
                )
            )

        now = datetime.now(timezone.utc)
        if db.scalar(select(Shipment).where(Shipment.tracking_id == "SHP-BLR-1001")) is None:
            s1 = Shipment(
                tracking_id="SHP-BLR-1001",
                product_name="32-Bit Industrial Microcontroller",
                quantity=150,
                origin="Bengaluru",
                destination="Hubballi",
                origin_warehouse_id=wh_blr.id,
                origin_lat=12.9716,
                origin_lng=77.5946,
                destination_lat=15.3647,
                destination_lng=75.1240,
                current_location="Chitradurga",
                status="IN_TRANSIT",
                expected_delivery=now + timedelta(days=1),
                assigned_driver_id=user_map["driver@scai-platform.ai"].id,
            )
            db.add(s1)
            db.flush()
            db.add(
                ShipmentEvent(
                    shipment_id=s1.id,
                    previous_status=None,
                    new_status="CREATED",
                    location="Bengaluru",
                    remarks="Created at Bengaluru Central Hub",
                    updated_by=user_map["operator@scai-platform.ai"].id,
                    actor_role="operator",
                    event_type="CREATED",
                )
            )
            db.add(
                ShipmentEvent(
                    shipment_id=s1.id,
                    previous_status="CREATED",
                    new_status="IN_TRANSIT",
                    location="Chitradurga",
                    remarks="En route along NH48 corridor",
                    updated_by=user_map["driver@scai-platform.ai"].id,
                    actor_role="driver",
                    event_type="STATUS_CHANGED",
                )
            )
            created["shipments"] += 1

        db.commit()
    return created


if __name__ == "__main__":
    print("Seed result:", seed_demo_data())

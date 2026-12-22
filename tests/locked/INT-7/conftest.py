"""Deterministic fixtures at the approved app-factory/store injection seam."""

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.models import Order, OrderItem
from app.store import OrderStore


@pytest.fixture
def report_client():
    def build(rows=()):
        # Rows specify stored totals independently of line-item prices. The report
        # must use the stored cents, rather than recalculate an order's price.
        orders = [
            Order(
                id=f"ORD-{2001 + index}",
                customer_name=name,
                total_cents=total,
                status=status,
                created_at=datetime.fromisoformat(created),
                items=[OrderItem(sku="TEST", name="Synthetic item", quantity=1, unit_price_cents=1)],
            )
            for index, (name, total, status, created) in enumerate(rows)
        ]
        return TestClient(create_app(OrderStore(orders=orders)))

    return build

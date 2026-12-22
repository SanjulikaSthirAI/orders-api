"""US-1 edge cases supplementing the immutable acceptance tests."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, tzinfo
from threading import Event, Lock

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.models import Order, OrderItem
from app.store import OrderStore

NOW = datetime(2026, 11, 5, 10, tzinfo=UTC)
ITEM = OrderItem(sku="SYNTHETIC", name="Synthetic item", quantity=1, unit_price_cents=1)


def order(number, name, cents=100, created=NOW):
    return Order(id=f"ORD-{number}", customer_name=name, items=[ITEM], total_cents=cents,
                 status="placed", created_at=created)


def test_US1_AC_1_1_decomposes_before_casefolding_combining_marks():
    # NFD reorders the acute before ypogegrammeni, which casefold then turns into iota.
    store = OrderStore(orders=[order(2001, "α\u0345\u0301"), order(2002, "άι")])
    response = TestClient(create_app(store)).get("/orders/top-customers")
    assert response.status_code == 200
    assert response.json() == [{"customer_name": "άι", "order_count": 2, "total_value_cents": 200}]


def test_US1_AC_1_1_report_preserves_large_stored_integer_cents_and_next_order_id():
    cents = 2**60 + 1
    store = OrderStore(orders=[order(2001, "Synthetic customer", cents=cents)], clock=lambda: NOW)
    client = TestClient(create_app(store))
    assert client.get("/orders/top-customers").json() == [
        {"customer_name": "Synthetic customer", "order_count": 1, "total_value_cents": cents}
    ]
    placed = client.post("/orders", json={"customer_name": "Another synthetic customer", "items": [ITEM.model_dump()]})
    assert placed.status_code == 201
    assert placed.json()["id"] == "ORD-2002"


def test_US1_AC_1_1_latest_timestamp_compares_instants_during_timezone_fold():
    class FoldZone(tzinfo):
        def utcoffset(self, dt):
            return timedelta(hours=-4 if dt.fold == 0 else -5)

        def dst(self, dt):
            return timedelta(0)

    zone = FoldZone()
    early = datetime(2026, 11, 1, 1, 30, tzinfo=zone, fold=0)
    late = datetime(2026, 11, 1, 1, 30, tzinfo=zone, fold=1)
    store = OrderStore(orders=[order(2001, "Acme", created=early), order(2002, "acme", created=late)])
    response = TestClient(create_app(store)).get("/orders/top-customers")
    assert response.status_code == 200
    assert response.json() == [{"customer_name": "acme", "order_count": 2, "total_value_cents": 200}]


@pytest.mark.parametrize("query", [
    "limit=1%0A", "limit=1%09", "limit=%001", "limit=1e0", "limit=-1",
    "limit=１", "limit=1&%6cimit=2", "limit=1&limit=", "limit=00051",
])
def test_US1_AC_2_4_rejects_additional_malformed_decoded_values_without_store_access(query):
    class UnreadableStore(OrderStore):
        def __init__(self):
            pass

        def __getattribute__(self, name):
            pytest.fail(f"Malformed query accessed the store: {name}")

    response = TestClient(create_app(UnreadableStore())).get("/orders/top-customers?" + query)
    assert response.status_code == 422
    assert response.json() == {"detail": "limit must be an integer from 1 through 50 inclusive."}


class ObservedLock:
    def __init__(self):
        self.lock = Lock()
        self.attempted = Event()

    def __enter__(self):
        self.attempted.set()
        self.lock.acquire()

    def __exit__(self, *args):
        self.lock.release()


@pytest.mark.parametrize("method, path, payload, expected_status", [
    ("GET", "/orders/top-customers", None, 200),
    ("POST", "/orders", {"customer_name": "Synthetic customer", "items": [ITEM.model_dump()]}, 201),
    ("POST", "/orders/ORD-2001/cancel", None, 200),
])
def test_US1_AC_1_1_report_snapshot_and_writers_share_consistency_lock(method, path, payload, expected_status):
    store = OrderStore(orders=[order(2001, "Synthetic customer")], clock=lambda: NOW)
    lock = ObservedLock()
    store._lock = lock
    client = TestClient(create_app(store))
    with ThreadPoolExecutor(max_workers=1) as executor:
        lock.lock.acquire()
        try:
            future = executor.submit(client.request, method, path, json=payload)
            assert lock.attempted.wait(3), "Operation did not participate in store synchronization"
            assert not future.done(), "Operation completed while another writer held the lock"
        finally:
            lock.lock.release()
        assert future.result(timeout=3).status_code == expected_status


def test_US1_AC_1_1_seed_and_generated_order_ids_cannot_shadow_report():
    store = OrderStore(clock=lambda: NOW)
    assert all(o.id.startswith("ORD-") and o.id[4:].isascii() and o.id[4:].isdigit() for o in store.list())
    client = TestClient(create_app(store))
    placed = client.post("/orders", json={"customer_name": "Synthetic customer", "items": [ITEM.model_dump()]})
    assert placed.status_code == 201
    assert placed.json()["id"] == "ORD-1006"
    assert client.get("/orders/top-customers").status_code == 200

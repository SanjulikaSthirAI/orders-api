"""US-1 deployment boundary and edge cases supplementing the locked tests.

The shared test fixture explicitly enables the synthetic sandbox for each test.
The boundary tests below independently remove or override that configuration.
Run the full suite with the repository's standard command: pytest -q.
"""

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, tzinfo
from threading import Event, Lock

import pytest
from fastapi.testclient import TestClient
from uvicorn import Config
from uvicorn.protocols.http.h11_impl import H11Protocol
from uvicorn.server import ServerState

from app.main import create_app
from app.models import Order, OrderItem
from app.store import OrderStore

NOW = datetime(2026, 11, 5, 10, tzinfo=UTC)
ITEM = OrderItem(sku="SYNTHETIC", name="Synthetic item", quantity=1, unit_price_cents=1)


def order(number, name, cents=100, created=NOW):
    return Order(id=f"ORD-{number}", customer_name=name, items=[ITEM], total_cents=cents,
                 status="placed", created_at=created)


@pytest.mark.parametrize("configuration", [None, "", "0", "true", "yes", "production", " 1", "1 "])
def test_US1_AC_1_1_default_or_unrecognized_deployment_does_not_register_report(monkeypatch, configuration):
    if configuration is None:
        monkeypatch.delenv("ORDERS_SYNTHETIC_SANDBOX", raising=False)
    else:
        monkeypatch.setenv("ORDERS_SYNTHETIC_SANDBOX", configuration)

    class NoReportStore(OrderStore):
        def top_customers(self, limit):
            pytest.fail("Disabled deployment read customer report data")

    app = create_app(NoReportStore(orders=[order(2001, "Synthetic customer")]))
    assert all(route.path != "/orders/top-customers" for route in app.routes)
    assert "/orders/top-customers" not in app.openapi()["paths"]
    assert "TopCustomer" not in app.openapi()["components"]["schemas"]
    with TestClient(app) as client:
        for query in ("", "?limit=1", "?limit=abc", "?limit=1&limit=2"):
            assert client.get("/orders/top-customers" + query).status_code == 404


def test_US1_AC_1_1_explicit_synthetic_sandbox_registers_report_and_preserves_existing_contracts(monkeypatch):
    store = OrderStore(orders=[order(2001, "Synthetic customer")])
    monkeypatch.delenv("ORDERS_SYNTHETIC_SANDBOX", raising=False)
    default_app = create_app(store)
    baseline_paths = default_app.openapi()["paths"]
    baseline_schemas = default_app.openapi()["components"]["schemas"]
    monkeypatch.setenv("ORDERS_SYNTHETIC_SANDBOX", "1")
    sandbox_app = create_app(store)
    sandbox_contract = sandbox_app.openapi()
    assert set(sandbox_contract["paths"]) == {*baseline_paths, "/orders/top-customers"}
    for path, operations in baseline_paths.items():
        assert sandbox_contract["paths"][path] == operations
    for name, schema in baseline_schemas.items():
        assert sandbox_contract["components"]["schemas"][name] == schema
    with TestClient(default_app) as default, TestClient(sandbox_app) as sandbox:
        assert default.get("/orders/top-customers").status_code == 404
        report = sandbox.get("/orders/top-customers")
        assert report.status_code == 200
        assert report.json() == [{"customer_name": "Synthetic customer", "order_count": 1, "total_value_cents": 100}]
        for path in ("/orders", "/orders/summary", "/orders/ORD-2001"):
            before = default.get(path)
            after = sandbox.get(path)
            assert before.status_code == after.status_code == 200
            assert before.json() == after.json()


@pytest.mark.parametrize("configuration", [None, "1"])
def test_US1_AC_1_1_deployment_configuration_preserves_placement_and_cancellation(monkeypatch, configuration):
    if configuration is None:
        monkeypatch.delenv("ORDERS_SYNTHETIC_SANDBOX", raising=False)
    else:
        monkeypatch.setenv("ORDERS_SYNTHETIC_SANDBOX", configuration)
    client = TestClient(create_app(OrderStore(orders=[], clock=lambda: NOW)))
    placed = client.post("/orders", json={"customer_name": "Synthetic customer", "items": [ITEM.model_dump()]})
    assert placed.status_code == 201
    assert placed.json()["id"] == "ORD-1001"
    cancelled = client.post("/orders/ORD-1001/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"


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


@pytest.mark.parametrize("query, status", [("limit=1", 200), ("limit=REJECTED_QUERY_SENTINEL", 422)])
def test_US1_AC_1_1_AC_2_4_sandbox_server_omits_access_logs_for_valid_and_rejected_queries(
    monkeypatch, caplog, query, status
):
    """Exercise Uvicorn's HTTP protocol without opening a network listener."""
    assert "uvicorn app.main:app --reload --no-access-log" in create_app.__doc__
    access_logger = logging.getLogger("uvicorn.access")
    # Config changes the server logger; restore it after the test.
    monkeypatch.setattr(access_logger, "handlers", list(access_logger.handlers))
    monkeypatch.setattr(access_logger, "propagate", access_logger.propagate)
    caplog.set_level(logging.INFO, logger="uvicorn.access")
    config = Config(
        create_app(OrderStore(orders=[order(2001, "CUSTOMER_SENTINEL", cents=987654321)])),
        access_log=False, log_config=None,
    )

    class MemoryTransport(asyncio.Transport):
        def __init__(self):
            super().__init__()
            self.response = bytearray()
            self.closed = False

        def write(self, data):
            self.response.extend(data)

        def is_closing(self):
            return self.closed

        def close(self):
            self.closed = True

        def pause_reading(self):
            pass

        def resume_reading(self):
            pass

    async def request():
        protocol = H11Protocol(config, ServerState(), {})
        assert not protocol.access_log, "The documented server option must disable access logging"
        # Observe any accidental log calls after the protocol reads its configuration.
        access_logger.addHandler(caplog.handler)
        transport = MemoryTransport()
        protocol.connection_made(transport)
        protocol.data_received(
            f"GET /orders/top-customers?{query} HTTP/1.1\r\nHost: sandbox\r\nConnection: close\r\n\r\n".encode()
        )
        await asyncio.wait_for(asyncio.gather(*protocol.tasks), timeout=3)
        assert transport.response.startswith(f"HTTP/1.1 {status} ".encode())

    asyncio.run(request())
    assert not [record for record in caplog.records if record.name.startswith(("uvicorn.access", "app"))]

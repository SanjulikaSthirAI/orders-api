"""US-1 deployment boundary and edge cases supplementing the locked tests.

Report tests explicitly use a trusted synthetic seed source and startup capability.
Boundary tests separately exercise the ordinary factory and ASGI entry point.
Run the full suite with the repository's standard command: pytest -q.
"""

import asyncio
import json
import logging
import runpy
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, tzinfo
from pathlib import Path
from threading import Event, Lock
from unittest.mock import Mock, patch

import pytest
import yaml
from fastapi.testclient import TestClient
from opentelemetry import _logs, metrics, trace
from uvicorn import Server

from app.main import _SANDBOX_STARTUP, create_app
from app.models import Order, OrderItem
from app.store import OrderStore, _SyntheticSandboxStore

NOW = datetime(2026, 11, 5, 10, tzinfo=UTC)
ITEM = OrderItem(sku="SYNTHETIC", name="Synthetic item", quantity=1, unit_price_cents=1)


def order(number, name, cents=100, created=NOW):
    return Order(id=f"ORD-{number}", customer_name=name, items=[ITEM], total_cents=cents,
                 status="placed", created_at=created)


def synthetic_store(orders=None, clock=lambda: NOW):
    # Only this test helper substitutes the trusted source with known synthetic
    # fixtures. Production has no constructor argument for arbitrary seed data.
    if orders is None:
        store = _SyntheticSandboxStore()
    else:
        with patch("app.store._seed", return_value=orders):
            store = _SyntheticSandboxStore()
    store._clock = clock
    return store


def report_app(store):
    return create_app(store, _sandbox_startup=_SANDBOX_STARTUP)


def assert_report_disabled(app):
    assert all(route.path != "/orders/top-customers" for route in app.routes)
    assert "/orders/top-customers" not in app.openapi()["paths"]
    assert "TopCustomer" not in app.openapi()["components"]["schemas"]
    with TestClient(app) as client:
        for query in ("", "?limit=1", "?limit=abc", "?limit=1&limit=2"):
            assert client.get("/orders/top-customers" + query).status_code == 404


@pytest.mark.parametrize("configuration", [None, "", "0", "1", "true", "yes", "production", " 1", "1 "])
def test_US1_AC_1_1_ordinary_asgi_entry_point_cannot_enable_report_with_environment(monkeypatch, configuration):
    if configuration is None:
        monkeypatch.delenv("ORDERS_SYNTHETIC_SANDBOX", raising=False)
    else:
        monkeypatch.setenv("ORDERS_SYNTHETIC_SANDBOX", configuration)
    # Re-execute the actual module-level app initialization with the flag already
    # set; inspecting an app imported before the flag was set would miss this bug.
    namespace = runpy.run_path(str(Path(__file__).resolve().parents[1] / "app" / "main.py"))
    assert_report_disabled(namespace["app"])
    assert_report_disabled(create_app(synthetic_store()))


@pytest.mark.parametrize("startup", [None, False, True, object()])
def test_US1_AC_1_1_trusted_synthetic_store_requires_real_sandbox_startup_capability(startup):
    assert_report_disabled(create_app(synthetic_store(), _sandbox_startup=startup))


@pytest.mark.parametrize("source", ["injected-orders", "ordinary-seed", "synthetic-subclass"])
def test_US1_AC_1_1_unverified_injected_store_cannot_enable_report_even_with_sandbox_startup(monkeypatch, source):
    monkeypatch.setenv("ORDERS_SYNTHETIC_SANDBOX", "1")
    if source == "injected-orders":
        store = OrderStore(orders=[order(2001, "Unverified customer")])
    elif source == "ordinary-seed":
        store = OrderStore()
    else:
        class UnverifiedSource(_SyntheticSandboxStore):
            def __init__(self):
                OrderStore.__init__(self, orders=[order(2001, "Unverified customer")])

        store = UnverifiedSource()
    monkeypatch.setattr(store, "top_customers", Mock(side_effect=AssertionError("Unverified store report read")))
    assert_report_disabled(create_app(store, _sandbox_startup=_SANDBOX_STARTUP))
    store.top_customers.assert_not_called()


def test_US1_AC_1_1_synthetic_provenance_cannot_be_supplied_as_arbitrary_constructor_data():
    with pytest.raises(TypeError):
        _SyntheticSandboxStore(orders=[order(2001, "Unverified customer")])


def test_US1_AC_1_1_explicit_synthetic_sandbox_registers_report_and_preserves_existing_contracts():
    store = synthetic_store([order(2001, "Synthetic customer")])
    default_app = create_app(store)
    baseline_paths = default_app.openapi()["paths"]
    baseline_schemas = default_app.openapi()["components"]["schemas"]
    sandbox_app = report_app(store)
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


def test_US1_AC_1_1_AC_2_1_AC_2_2_AC_2_4_trusted_sandbox_contract_matches_published_yaml():
    published = yaml.safe_load((Path(__file__).resolve().parents[1] / "openapi.yaml").read_text(encoding="utf-8"))
    assert report_app(synthetic_store()).openapi() == published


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
    store = synthetic_store(orders=[order(2001, "α\u0345\u0301"), order(2002, "άι")])
    response = TestClient(report_app(store)).get("/orders/top-customers")
    assert response.status_code == 200
    assert response.json() == [{"customer_name": "άι", "order_count": 2, "total_value_cents": 200}]


def test_US1_AC_1_1_report_preserves_large_stored_integer_cents_and_next_order_id():
    cents = 2**60 + 1
    store = synthetic_store(orders=[order(2001, "Synthetic customer", cents=cents)], clock=lambda: NOW)
    client = TestClient(report_app(store))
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
    store = synthetic_store(orders=[order(2001, "Acme", created=early), order(2002, "acme", created=late)])
    response = TestClient(report_app(store)).get("/orders/top-customers")
    assert response.status_code == 200
    assert response.json() == [{"customer_name": "acme", "order_count": 2, "total_value_cents": 200}]


@pytest.mark.parametrize("query", [
    "limit=1%0A", "limit=1%09", "limit=%001", "limit=1e0", "limit=-1",
    "limit=１", "limit=1&%6cimit=2", "limit=1&limit=", "limit=00051",
])
def test_US1_AC_2_4_rejects_additional_malformed_decoded_values_without_store_access(query, monkeypatch):
    class UnreadableStore(OrderStore):
        def __init__(self):
            pass

        def __getattribute__(self, name):
            pytest.fail(f"Malformed query accessed the store: {name}")

    monkeypatch.setattr("app.main._SyntheticSandboxStore", UnreadableStore)
    response = TestClient(report_app(UnreadableStore())).get("/orders/top-customers?" + query)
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
    store = synthetic_store(orders=[order(2001, "Synthetic customer")], clock=lambda: NOW)
    lock = ObservedLock()
    store._lock = lock
    client = TestClient(report_app(store))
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
    store = synthetic_store(clock=lambda: NOW)
    assert all(o.id.startswith("ORD-") and o.id[4:].isascii() and o.id[4:].isdigit() for o in store.list())
    client = TestClient(report_app(store))
    placed = client.post("/orders", json={"customer_name": "Synthetic customer", "items": [ITEM.model_dump()]})
    assert placed.status_code == 201
    assert placed.json()["id"] == "ORD-1006"
    assert client.get("/orders/top-customers").status_code == 200


@pytest.mark.parametrize("configuration", [None, "0", "1"])
@pytest.mark.parametrize("query, status", [("limit=%30%31", 200), ("limit=REJECTED_QUERY_SENTINEL", 422)])
def test_US1_AC_1_1_AC_2_4_sandbox_entry_point_disables_request_logging_and_preserves_metrics(
    monkeypatch, caplog, configuration, query, status
):
    """Run the entry point and real server configuration, replacing only listener I/O."""
    if configuration is None:
        monkeypatch.delenv("ORDERS_SYNTHETIC_SANDBOX", raising=False)
    else:
        monkeypatch.setenv("ORDERS_SYNTHETIC_SANDBOX", configuration)
    monkeypatch.setattr("app.store._seed", lambda: [order(2001, "CUSTOMER_SENTINEL", cents=987654321)])
    # Observe the existing telemetry providers without adding an exporter dependency.
    meter_provider = Mock()
    tracer_provider = Mock()
    logger_provider = Mock()
    monkeypatch.setattr(metrics, "get_meter_provider", lambda: meter_provider)
    monkeypatch.setattr(trace, "get_tracer_provider", lambda: tracer_provider)
    monkeypatch.setattr(_logs, "get_logger_provider", lambda: logger_provider)
    for name in ("uvicorn", "uvicorn.access", "uvicorn.error"):
        logger = logging.getLogger(name)
        for attribute in ("handlers", "propagate", "level", "disabled"):
            monkeypatch.setattr(logger, attribute, getattr(logger, attribute))
    access_logger = logging.getLogger("uvicorn.access")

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

    async def request(server):
        server.config.load()
        assert server.config.host == "127.0.0.1"
        assert not server.config.proxy_headers
        protocol = server.config.http_protocol_class(server.config, server.server_state, {})
        assert not protocol.access_log, "The entry point must disable access logging without caller-supplied flags"
        # Observe any accidental log calls after the protocol reads its configuration.
        access_logger.addHandler(caplog.handler)
        transport = MemoryTransport()
        protocol.connection_made(transport)
        protocol.data_received(
            f"GET /orders/top-customers?{query} HTTP/1.1\r\nHost: sandbox\r\nConnection: close\r\n\r\n".encode()
        )
        await asyncio.wait_for(asyncio.gather(*protocol.tasks), timeout=3)
        assert transport.response.startswith(f"HTTP/1.1 {status} ".encode())
        body = json.loads(transport.response.split(b"\r\n\r\n", 1)[1])
        if status == 200:
            assert body == [{"customer_name": "CUSTOMER_SENTINEL", "order_count": 1, "total_value_cents": 987654321}]
        else:
            assert body == {"detail": "limit must be an integer from 1 through 50 inclusive."}

    def serve_in_memory(server, sockets=None):
        asyncio.run(request(server))
        server.started = True

    monkeypatch.setattr(Server, "run", serve_in_memory)
    # Execute the same __main__ guard as `python -m app.main`. The test supplies
    # neither logging flags nor a replacement Config/uvicorn.run implementation.
    runpy.run_path(str(Path(__file__).resolve().parents[1] / "app" / "main.py"), run_name="__main__")
    assert not [record for record in caplog.records if record.name.startswith(("uvicorn.access", "app"))]
    assert all(sentinel not in caplog.text for sentinel in (query, "CUSTOMER_SENTINEL", "987654321"))
    tracer_provider.get_tracer.assert_not_called()
    logger_provider.get_logger.assert_not_called()
    meter = meter_provider.get_meter.return_value
    meter.create_histogram.assert_called_once()
    assert meter.create_histogram.call_args.args == ("http.server.request.duration",)
    histogram = meter.create_histogram.return_value
    histogram.record.assert_called_once()
    duration, attributes = histogram.record.call_args.args
    assert duration >= 0
    assert attributes["http.route"] == "/orders/top-customers"
    assert attributes["http.response.status_code"] == status
    assert set(attributes) == {
        "url.scheme", "http.request.method", "network.protocol.version", "http.route", "http.response.status_code"
    }

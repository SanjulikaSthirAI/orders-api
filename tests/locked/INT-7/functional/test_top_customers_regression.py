"""TC-1.10 and Unicode edge cases required by the approved design."""

import pytest

TEN = "2026-11-05T10:00:00+00:00"
ELEVEN = "2026-11-05T11:00:00+00:00"
NOON = "2026-11-05T12:00:00+00:00"


def test_US1_AC_1_1_report_preserves_orders_summary_and_ordinary_id_routes(report_client):
    client = report_client(
        [
            ("Acme", 1200, "placed", TEN),
            ("acme", 800, "shipped", ELEVEN),
            ("ACME", 5000, "cancelled", NOON),
        ]
    )
    paths = ["/orders", "/orders/summary", "/orders/ORD-2001", "/orders/ORD-2002", "/orders/ORD-2003"]
    before = {}
    for path in paths:
        response = client.get(path)
        assert response.status_code == 200, response.text
        before[path] = response.json()

    report = client.get("/orders/top-customers")

    # Verify read-only behavior even if the report response is incorrect.
    for path in paths:
        response = client.get(path)
        assert response.status_code == 200, response.text
        assert response.json() == before[path]
    assert report.status_code == 200, report.text
    assert report.json() == [{"customer_name": "acme", "order_count": 2, "total_value_cents": 2000}]


def test_US1_AC_1_1_cancellation_via_existing_api_removes_order_and_its_display_spelling(report_client):
    client = report_client(
        [
            ("Acme", 1200, "placed", TEN),
            ("acme", 800, "placed", ELEVEN),
            ("ACME", 5000, "placed", NOON),
        ]
    )
    before = client.get("/orders/top-customers")
    assert before.status_code == 200, before.text
    assert before.json() == [{"customer_name": "ACME", "order_count": 3, "total_value_cents": 7000}]

    cancelled = client.post("/orders/ORD-2003/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    after = client.get("/orders/top-customers")
    assert after.status_code == 200, after.text
    assert after.json() == [{"customer_name": "acme", "order_count": 2, "total_value_cents": 2000}]


@pytest.mark.parametrize(
    "orders, expected",
    [
        pytest.param(
            [("Cafe", 500, "placed", TEN), ("Café", 400, "placed", TEN)],
            [
                {"customer_name": "Cafe", "order_count": 1, "total_value_cents": 500},
                {"customer_name": "Café", "order_count": 1, "total_value_cents": 400},
            ],
            id="accents-remain-significant",
        ),
        pytest.param(
            [(" Acme", 500, "placed", TEN), ("Acme", 400, "placed", TEN), ("Acme ", 300, "placed", TEN)],
            [
                {"customer_name": " Acme", "order_count": 1, "total_value_cents": 500},
                {"customer_name": "Acme", "order_count": 1, "total_value_cents": 400},
                {"customer_name": "Acme ", "order_count": 1, "total_value_cents": 300},
            ],
            id="names-are-not-trimmed",
        ),
    ],
)
def test_US1_AC_1_1_distinct_names_remain_separate(report_client, orders, expected):
    response = report_client(orders).get("/orders/top-customers")
    assert response.status_code == 200, response.text
    assert response.json() == expected


@pytest.mark.parametrize("names", [("Café", "Cafe\u0301"), ("Cafe\u0301", "Café")])
def test_US1_AC_1_2_equal_instants_compare_original_unnormalized_spelling(report_client, names):
    client = report_client([(name, 100, "placed", TEN) for name in names])
    response = client.get("/orders/top-customers")
    assert response.status_code == 200, response.text
    assert response.json() == [{"customer_name": "Cafe\u0301", "order_count": 2, "total_value_cents": 200}]


def test_US1_AC_1_1_latest_spelling_uses_timestamp_instant_across_offsets(report_client):
    client = report_client(
        [
            ("Acme", 1200, "placed", "2026-11-05T12:00:00+02:00"),
            ("acme", 800, "placed", ELEVEN),
        ]
    )
    response = client.get("/orders/top-customers")
    assert response.status_code == 200, response.text
    assert response.json() == [{"customer_name": "acme", "order_count": 2, "total_value_cents": 2000}]

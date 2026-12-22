"""Approved TC-1.1 through TC-1.9 through the public report endpoint."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.store import OrderStore

EARLY = "2026-11-05T09:00:00+00:00"
TEN = "2026-11-05T10:00:00+00:00"
ELEVEN = "2026-11-05T11:00:00+00:00"
NOON = "2026-11-05T12:00:00+00:00"
REPORT = "/orders/top-customers"
LIMIT_ERROR = {"detail": "limit must be an integer from 1 through 50 inclusive."}


def row(name, count, cents):
    return {"customer_name": name, "order_count": count, "total_value_cents": cents}


def assert_report(client, expected, query=""):
    response = client.get(REPORT + query)
    assert response.status_code == 200, response.text
    assert response.json() == expected
    for result in response.json():
        assert type(result["order_count"]) is int
        assert type(result["total_value_cents"]) is int


@pytest.mark.parametrize(
    "orders, expected",
    [
        pytest.param(
            [("Acme", 1200, "placed", TEN), ("acme", 800, "shipped", ELEVEN), ("ACME", 5000, "cancelled", NOON)],
            [row("acme", 2, 2000)],
            id="case-variants-ignore-later-cancelled",
        ),
        pytest.param(
            [("CAFÉ", 1200, "delivered", TEN), ("Cafe\u0301", 800, "placed", ELEVEN)],
            [row("Cafe\u0301", 2, 2000)],
            id="canonical-equivalents-retain-original-spelling",
        ),
        pytest.param(
            [("Straße", 1200, "placed", TEN), ("STRASSE", 800, "placed", ELEVEN)],
            [row("STRASSE", 2, 2000)],
            id="unicode-casefold",
        ),
    ],
)
def test_US1_AC_1_1_groups_names_and_excludes_cancelled_orders(report_client, orders, expected):
    assert_report(report_client(orders), expected)


@pytest.mark.parametrize(
    "latest",
    [
        pytest.param(["acme", "Acme"], id="lowercase-inserted-first"),
        pytest.param(["Acme", "acme"], id="uppercase-inserted-first"),
    ],
)
def test_US1_AC_1_2_latest_timestamp_tie_uses_original_spelling(report_client, latest):
    amounts = {"acme": 600, "Acme": 400}
    orders = [("ACME", 100, "placed", EARLY)]
    orders.extend((name, amounts[name], "placed", TEN) for name in latest)
    assert_report(report_client(orders), [row("Acme", 3, 1100)])


@pytest.mark.parametrize(
    "orders, expected",
    [
        pytest.param(
            [("Zebra", 2000, "placed", TEN), ("apple", 2000, "placed", TEN), ("Birch", 3000, "placed", TEN)],
            [row("Birch", 1, 3000), row("apple", 1, 2000), row("Zebra", 1, 2000)],
            id="total-then-casefolded-key",
        ),
        pytest.param(
            [("Éclair", 2000, "placed", TEN), ("Zebra", 2000, "placed", TEN)],
            [row("Zebra", 1, 2000), row("Éclair", 1, 2000)],
            id="unicode-codepoint-order",
        ),
        pytest.param(
            [("Åke", 2000, "placed", TEN), ("Zebra", 2000, "placed", TEN)],
            [row("Zebra", 1, 2000), row("Åke", 1, 2000)],
            id="zebra-before-ake",
        ),
    ],
)
def test_US1_AC_1_3_ranks_by_total_then_grouping_key(report_client, orders, expected):
    assert_report(report_client(orders), expected)


@pytest.mark.parametrize(
    "orders",
    [
        pytest.param([], id="empty-store"),
        pytest.param([(name, 100, "cancelled", TEN) for name in ("Acme", "acme", "Zebra")], id="all-cancelled"),
    ],
)
def test_US1_AC_1_4_returns_empty_array_when_no_orders_qualify(report_client, orders):
    assert_report(report_client(orders), [])


def test_US1_AC_2_1_default_returns_five_after_ranking_with_tie_at_cutoff(report_client):
    orders = [
        (name, cents, "placed", TEN)
        for name, cents in [("A", 100), ("Zebra", 200), ("apple", 200), ("C", 300), ("B", 400), ("D", 500), ("E", 600)]
    ]
    assert_report(
        report_client(orders),
        [row("E", 1, 600), row("D", 1, 500), row("B", 1, 400), row("C", 1, 300), row("apple", 1, 200)],
    )


# Literal worked-example ranking from TC-1.6, independent of the report algorithm.
RANKED_CUSTOMERS = [
    ("C01", 5100),
    ("C02", 5000),
    ("C03", 4900),
    ("C04", 4800),
    ("C05", 4700),
    ("C06", 4600),
    ("C07", 4500),
    ("C08", 4400),
    ("C09", 4300),
    ("C10", 4200),
    ("C11", 4100),
    ("C12", 4000),
    ("C13", 3900),
    ("C14", 3800),
    ("C15", 3700),
    ("C16", 3600),
    ("C17", 3500),
    ("C18", 3400),
    ("C19", 3300),
    ("C20", 3200),
    ("C21", 3100),
    ("C22", 3000),
    ("C23", 2900),
    ("C24", 2800),
    ("C25", 2700),
    ("C26", 2600),
    ("C27", 2500),
    ("C28", 2400),
    ("C29", 2300),
    ("C30", 2200),
    ("C31", 2100),
    ("C32", 2000),
    ("C33", 1900),
    ("C34", 1800),
    ("C35", 1700),
    ("C36", 1600),
    ("C37", 1500),
    ("C38", 1400),
    ("C39", 1300),
    ("C40", 1200),
    ("C41", 1100),
    ("C42", 1000),
    ("C43", 900),
    ("C44", 800),
    ("C45", 700),
    ("C46", 600),
    ("C47", 500),
    ("C48", 400),
    ("C49", 300),
    ("C50", 200),
    ("C51", 100),
]


@pytest.mark.parametrize(
    "query, size",
    [
        pytest.param("?limit=1", 1, id="one"),
        pytest.param("?limit=10", 10, id="ten"),
        pytest.param("?limit=50", 50, id="fifty"),
        pytest.param("?limit=00010", 10, id="leading-zeros"),
        pytest.param("?limit=%30%31", 1, id="decoded-ascii-digits"),
        pytest.param("?limit=" + "0" * 4500 + "1", 1, id="4500-leading-zeros"),
    ],
)
def test_US1_AC_2_2_accepted_limits_return_exact_ranked_prefix(report_client, query, size):
    orders = [(name, cents, "placed", TEN) for name, cents in reversed(RANKED_CUSTOMERS)]
    expected = [row(name, 1, cents) for name, cents in RANKED_CUSTOMERS[:size]]
    assert_report(report_client(orders), expected, query)


@pytest.mark.parametrize("query", [pytest.param("", id="default"), pytest.param("?limit=10", id="ten")])
def test_US1_AC_2_3_fewer_customers_than_limit_returns_all_in_rank_order(report_client, query):
    orders = [("Birch", 300, "placed", TEN), ("Acme", 200, "placed", TEN), ("Cedar", 400, "placed", TEN)]
    assert_report(report_client(orders), [row("Cedar", 1, 400), row("Birch", 1, 300), row("Acme", 1, 200)], query)


@pytest.mark.parametrize(
    "query",
    [
        pytest.param("?limit=0", id="below-range"),
        pytest.param("?limit=51", id="above-range"),
        pytest.param("?limit=2.5", id="fraction"),
        pytest.param("?limit=abc", id="non-numeric"),
        pytest.param("?limit=", id="empty"),
        pytest.param("?limit=000", id="all-zeros"),
        pytest.param("?limit=%2B1", id="plus-sign"),
        pytest.param("?limit=-1", id="minus-sign"),
        pytest.param("?limit=1%20", id="trailing-whitespace"),
        pytest.param("?limit=%201", id="leading-whitespace"),
        pytest.param("?limit=%D9%A1", id="non-ascii-digit"),
        pytest.param("?limit=" + "9" * 4500, id="4500-significant-digits"),
    ],
)
def test_US1_AC_2_4_invalid_limit_returns_exact_string_detail(report_client, query):
    response = report_client().get(REPORT + query)
    assert response.status_code == 422, response.text
    assert response.json() == LIMIT_ERROR


class UnreadableOrderStore(OrderStore):
    """Approved fail-on-read injection seam; no report-method name is assumed."""

    def __init__(self):
        pass

    def __getattribute__(self, name):
        if name.startswith("__"):
            return object.__getattribute__(self, name)
        pytest.fail(f"Invalid limit accessed the order store: {name}")


@pytest.mark.parametrize(
    "query",
    [
        pytest.param("?limit=1&limit=1", id="repeated-identical"),
        pytest.param("?limit=&limit=10", id="repeated-empty-and-valid"),
        pytest.param("?limit=abc", id="malformed-single"),
    ],
)
def test_US1_AC_2_4_rejects_repeated_or_malformed_limit_before_store_read(query):
    client = TestClient(create_app(UnreadableOrderStore()))
    response = client.get(REPORT + query)
    assert response.status_code == 422, response.text
    assert response.json() == LIMIT_ERROR

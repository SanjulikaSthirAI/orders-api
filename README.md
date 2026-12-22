# orders-api

A small orders service for the SDLC orchestrator demo. Data is synthetic and in memory.

| Method | Path | Does |
| --- | --- | --- |
| GET | `/orders?status=` | List orders, newest first; optional status filter |
| GET | `/orders/summary` | Counts by status and non-cancelled value |
| GET | `/orders/top-customers?limit=5` | Ranked customers in the synthetic sandbox |
| GET | `/orders/{order_id}` | One order |
| POST | `/orders` | Place an order (total is computed from the items) |
| POST | `/orders/{order_id}/cancel` | Cancel an order that is still `placed` |

Statuses: `placed`, `shipped`, `delivered`, `cancelled`. There is no refund or return flow yet.

## Run

```sh
pip install -r requirements-dev.txt
uvicorn app.main:app --reload      # http://localhost:8000/docs
pytest -q
ruff check .
```

`openapi.yaml` is the contract. After changing the API: `python scripts/export_openapi.py`.

## Top customers (INT-7 / US-1)

The unauthenticated report is disabled by default. Enable it only in the
synthetic-data sandbox with `ORDERS_SYNTHETIC_SANDBOX=1 uvicorn app.main:app --reload`.
The setting must be present when the app factory runs. Other values leave the
report unregistered and absent from that app's OpenAPI document. Keep real
customer data out of this deployment. The exporter explicitly generates the
sandbox contract; the test suite enables the sandbox per test and separately
checks the disabled configuration.

The report returns at most 50 rows containing `customer_name`, `order_count`, and
`total_value_cents`. It excludes cancelled orders, groups names using
`NFC(NFD(customer_name).casefold())` without trimming, and sums stored integer
cents. The latest contributing order supplies the original display spelling;
equal instants select the smallest original spelling by Unicode code point.
Rows rank by descending value, then ascending grouping key, before the limit.

Omitting `limit` selects five. A supplied limit must be exactly one decoded,
nonempty ASCII-digit value from 1 through 50. Leading zeros are accepted,
including `limit=00010` and `limit=%30%31` (decoded as `01`). Empty, repeated,
signed, fractional, whitespace-containing, non-ASCII, and out-of-range values
return 422 before any store read, with exactly:

```json
{"detail":"limit must be an integer from 1 through 50 inclusive."}
```

## Required release reviews

Contract code-owner review and security-specialist review remain **pending**;
the implementation and passing tests do not constitute either approval.
The current CODEOWNERS entry assigns the contract and data models/store to
`@SanjulikaSthirAI`. Obtain contract approval for the generated YAML and verify
the five existing operations and their referenced schemas against 1.1.0 using
`tests/locked/INT-7/functional/test_top_customers_contract.py`.

The security review must approve the unauthenticated synthetic-data exception
and confirm that the deployed sandbox flag, network boundary, and dataset keep
the report away from real customer data. Each valid request copies all N order
records under the store's writer lock, aggregates outside it, and sorts K
customer groups: O(N + K log K) time and O(N + K) extra memory, in addition to
processing customer-name characters. The response limit does not bound scan
cost. Review expected collection size, request rate, lock contention, and the
deployment's existing traffic controls before release.

Use deployment telemetry for route-template, status, and duration only. This
checkout has no telemetry integration; verify the existing deployment telemetry
and disable raw-query access logging there. Do not record report rows, customer
names, order totals, or raw query values in logs or metric labels. No reporting
logs are added by the application.

Current seed IDs are `ORD-1001` through `ORD-1005`; order placement generates
`ORD-<integer>`. Neither uses `top-customers`. The additional US-1 tests verify
this invariant, route precedence, store synchronization, and order preservation.
Confirm the deployed sandbox dataset also has no `top-customers` ID before
release if it differs from this repository's seed data.

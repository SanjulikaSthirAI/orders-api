# orders-api

A small orders service for the SDLC orchestrator demo. Data is synthetic and in memory.

| Method | Path | Does |
| --- | --- | --- |
| GET | `/orders?status=` | List orders, newest first; optional status filter |
| GET | `/orders/summary` | Counts by status and total non-cancelled value |
| GET | `/orders/top-customers?limit=` | Rank customers by non-cancelled value (synthetic sandbox only) |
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

The unauthenticated customer report is disabled by default. For the synthetic-data
sandbox, start it with `python -m app.main`. This entry point enables
`ORDERS_SYNTHETIC_SANDBOX=1`, listens on loopback, and disables server access logs.
Do not enable this setting for deployments containing real customer data.

The report defaults to five customers only when `limit` is absent. Otherwise,
supply exactly one decoded, nonempty ASCII-digit value from 1 through 50.
Leading zeros are accepted, including `limit=00010` and `limit=%30%31` (one).
Repeated keys, empty values, signs, whitespace, fractions, and non-ASCII digits
return 422 with exactly
`{"detail":"limit must be an integer from 1 through 50 inclusive."}`.
The response is an array of at most 50 rows containing only `customer_name`,
`order_count`, and integer `total_value_cents`.

Cancelled orders do not contribute. Names group by
`NFC(NFD(customer_name).casefold())`, without trimming. Each group displays the
latest order's original spelling; timestamp ties choose the smallest original
spelling in Unicode code-point order. Results sort by descending stored cents,
then ascending grouping key, before applying the limit.

`openapi.yaml` publishes the sandbox contract. After changing the API, regenerate
and check it with:

```sh
ORDERS_SYNTHETIC_SANDBOX=1 python scripts/export_openapi.py
pytest -q tests/test_contract.py tests/locked/INT-7/functional/test_top_customers_contract.py
```

Release review remains pending: the contract code owner (`@SanjulikaSthirAI` in
`.github/CODEOWNERS`) must review the added operation and unchanged five existing
1.1.0 operation contracts and referenced schemas. The security specialist must
approve the unauthenticated sandbox exception, actual deployment boundary and
ingress logging, and collection scan cost. No specialist approval is recorded in
this checkout.

The report copies N orders under the writer lock and ranks K customer groups
outside it: O(N + K log K) time and O(N + K) space, plus name processing. The
response limit does not bound the scan or request rate. Existing telemetry keeps
route-template status and duration metrics; sandbox tracing and diagnostic logs
are disabled. Deployment and ingress logs must also omit raw query values, report
rows, customer names, and totals. Deployment configuration is outside this repo
and still requires verification.

The seed data uses `ORD-1001` through `ORD-1005`, and placement generates
`ORD-<integer>` IDs. Neither uses `top-customers`; the supplemental US-1 tests
check the seed and generated format. Reconfirm this boundary if sandbox data or
the ID format changes before release.

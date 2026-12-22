# orders-api

A small orders service for the SDLC orchestrator demo. Data is synthetic and in memory.

| Method | Path | Does |
| --- | --- | --- |
| GET | `/orders?status=` | List orders, newest first; optional status filter |
| GET | `/orders/summary` | Order counts and non-cancelled value |
| GET | `/orders/top-customers?limit=5` | Ranked customers by non-cancelled order value, at most 50 rows |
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

The top-customers report accepts one decoded ASCII-digit `limit` from 1 through 50,
including leading zeros. Omitting the key defaults to five; empty or repeated keys
return 422. See [US-1 release review](docs/us1-release-review.md) for sandbox boundaries
and required approvals.

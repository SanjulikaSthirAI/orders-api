import os
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import Field

from app.models import Error, NewOrder, Order, OrderStatus, OrderSummary, TopCustomer
from app.store import OrderNotCancellable, OrderNotFound, OrderStore, _SyntheticSandboxStore

# The browser UI's origins. Override with ORDERS_UI_ORIGINS (comma-separated) outside local development.
DEFAULT_UI_ORIGINS = "http://localhost:8080,http://127.0.0.1:8080"

NOT_FOUND = {404: {"model": Error, "description": "No such order"}}
LIMIT_ERROR = "limit must be an integer from 1 through 50 inclusive."

# Private capability supplied only by the launcher that fixes server logging and
# network settings. An environment variable cannot establish this boundary.
_SANDBOX_STARTUP = object()


def _top_customers_limit(values: list[str]) -> int:
    if not values:
        return 5
    if len(values) != 1 or not values[0] or any(c < "0" or c > "9" for c in values[0]):
        raise HTTPException(422, LIMIT_ERROR)
    significant = values[0].lstrip("0")
    # Bound conversion even for query values longer than Python's integer conversion limit.
    if not significant or len(significant) > 2:
        raise HTTPException(422, LIMIT_ERROR)
    limit = int(significant)
    if limit > 50:
        raise HTTPException(422, LIMIT_ERROR)
    return limit


def create_app(store: OrderStore | None = None, *, _sandbox_startup: object | None = None) -> FastAPI:
    """The ordinary factory and ASGI entry point never enable the report via env.

    Registration requires both the private sandbox startup capability and the
    exact synthetic seed source. Arbitrary injected stores and subclasses are
    unverified and leave the report unregistered and undocumented.

    Supported sandbox startup (loopback only, access logging disabled in code):
        python -m app.main
    This entry point constructs the trusted source and supplies the startup
    capability itself; no environment setting or server logging flags are needed.
    Sandbox telemetry retains native duration metrics with route and status,
    while disabling traces and diagnostic telemetry logs that can contain input.
    The published contract describes this explicitly configured sandbox, while
    the ordinary app exposes only the five existing operations.

    Before release, the security specialist must verify that sandbox ingress and
    deployment logs also omit query strings. Neither configuration is in this
    checkout, so that verification remains pending. Existing telemetry must use
    only route template, status, and duration; never report rows, customer names,
    totals, or raw query values. Contract code-owner approval remains required.
    Security review must also approve the unauthenticated sandbox exception and
    scan cost: N orders copied under the writer lock, then K groups ranked outside
    it, using O(N + K log K) time and O(N + K) space (plus name processing).
    The response limit does not bound scan cost or request rate.
    """
    orders = store if store is not None else OrderStore()
    sandbox = _sandbox_startup is _SANDBOX_STARTUP and type(orders) is _SyntheticSandboxStore
    app = FastAPI(
        title="Orders API", version="1.1.0", description="Orders for the demo shop.",
        telemetry={"tracing": False, "logs": False, "metrics": True} if sandbox else None,
    )
    origins = os.environ.get("ORDERS_UI_ORIGINS", DEFAULT_UI_ORIGINS).split(",")
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST"], allow_headers=["*"])

    @app.get("/orders", response_model=list[Order], summary="List orders, newest first")
    def list_orders(
        status: OrderStatus | None = None, customer: str | None = Query(default=None, max_length=100)
    ) -> list[Order]:
        return orders.list(status, customer)

    @app.get("/orders/summary", response_model=OrderSummary, summary="Summarize the order book")
    def order_summary() -> OrderSummary:
        return orders.summary()

    if sandbox:
        @app.get(
            "/orders/top-customers",
            response_model=Annotated[list[TopCustomer], Field(max_length=50)],
            summary="Rank customers by non-cancelled order value",
            description=(
                "Read-only report registered only with the trusted synthetic seed source and sandbox startup boundary; "
                "environment flags and unverified injected stores cannot enable it. "
                "The supported sandbox entry point is `python -m app.main`; it constructs that source, "
                "binds to loopback, and disables raw-request access logging in code. "
                "The ordinary ASGI entry point does not expose this report. "
                "Sandbox telemetry preserves native route, status, and duration metrics while disabling "
                "tracing and diagnostic telemetry logs that could contain request input. "
                "Before release, the security specialist must verify that sandbox ingress and deployment logs "
                "also omit query strings; this deployment verification remains pending. Existing telemetry must "
                "contain only route template, status, and duration, never report rows, customer names, totals, "
                "or raw query values. Cancelled orders are excluded. "
                "Names group by NFC(NFD(customer_name).casefold()), without trimming or locale rules. "
                "Display the latest order's original spelling, breaking timestamp ties by Unicode code-point order. "
                "Rank by descending stored total cents, then ascending grouping key, before applying limit."
            ),
            responses={422: {"model": Error, "description": LIMIT_ERROR,
                             "content": {"application/json": {"example": {"detail": LIMIT_ERROR}}}}},
            openapi_extra={"parameters": [{
                "name": "limit",
                "in": "query",
                "required": False,
                "description": (
                    "Defaults to 5 only when absent. Supply exactly one decoded nonempty ASCII-digit value "
                    "from 1 through 50 inclusive; leading zeros are accepted (e.g. 00010 or %30%31). "
                    "Repeated limit keys, empty values, signs, whitespace and non-ASCII digits are rejected with 422."
                ),
                "schema": {"type": "string", "default": "5",
                           "pattern": r"^0*(?:[1-9]|[1-4][0-9]|50)(?![\s\S])"},
            }]},
        )
        def top_customers(request: Request) -> list[TopCustomer]:
            limit = _top_customers_limit(request.query_params.getlist("limit"))
            return orders.top_customers(limit)

    @app.get("/orders/{order_id}", response_model=Order, responses=NOT_FOUND, summary="Get one order")
    def get_order(order_id: str) -> Order:
        try:
            return orders.get(order_id)
        except OrderNotFound:
            raise HTTPException(404, f"Order {order_id} not found") from None

    @app.post("/orders", response_model=Order, status_code=201, summary="Place an order")
    def place_order(new: NewOrder) -> Order:
        return orders.add(new)

    @app.post("/orders/{order_id}/cancel", response_model=Order,
              responses={**NOT_FOUND, 409: {"model": Error, "description": "The order is no longer cancellable"}},
              summary="Cancel an order that has not shipped")
    def cancel_order(order_id: str) -> Order:
        try:
            return orders.cancel(order_id)
        except OrderNotFound:
            raise HTTPException(404, f"Order {order_id} not found") from None
        except OrderNotCancellable as e:
            raise HTTPException(409, str(e)) from None

    return app


def run_sandbox() -> None:
    """Start the synthetic sandbox with fixed server logging and network settings."""
    import uvicorn

    sandbox_app = create_app(_SyntheticSandboxStore(), _sandbox_startup=_SANDBOX_STARTUP)
    uvicorn.run(sandbox_app, host="127.0.0.1", port=8000, access_log=False, proxy_headers=False)


app = create_app()


if __name__ == "__main__":
    run_sandbox()

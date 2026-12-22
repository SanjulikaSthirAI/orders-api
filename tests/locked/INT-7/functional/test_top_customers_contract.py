"""TC-1.11: public OpenAPI and frozen 1.1.0 compatibility boundary.

The literal baseline below was captured from the published 1.1.0 contract
before the report existed. It must not be regenerated from the implementation.
"""

import json
import re
from pathlib import Path

import pytest
import yaml

from app.main import create_app
from app.store import OrderStore

ROOT = Path(__file__).resolve().parents[4]
LIMIT_ERROR = "limit must be an integer from 1 through 50 inclusive."
BASELINE_1_1_0 = {
    "paths": {
        "/orders": {
            "get": {
                "operationId": "list_orders_orders_get",
                "parameters": [
                    {
                        "in": "query",
                        "name": "status",
                        "required": False,
                        "schema": {
                            "anyOf": [{"$ref": "#/components/schemas/OrderStatus"}, {"type": "null"}],
                            "title": "Status",
                        },
                    },
                    {
                        "in": "query",
                        "name": "customer",
                        "required": False,
                        "schema": {
                            "anyOf": [{"maxLength": 100, "type": "string"}, {"type": "null"}],
                            "title": "Customer",
                        },
                    },
                ],
                "responses": {
                    "200": {
                        "content": {
                            "application/json": {
                                "schema": {
                                    "items": {"$ref": "#/components/schemas/Order"},
                                    "title": "Response List Orders Orders Get",
                                    "type": "array",
                                }
                            }
                        },
                        "description": "Successful Response",
                    },
                    "422": {
                        "content": {
                            "application/json": {"schema": {"$ref": "#/components/schemas/HTTPValidationError"}}
                        },
                        "description": "Validation Error",
                    },
                },
                "summary": "List orders, newest first",
            },
            "post": {
                "operationId": "place_order_orders_post",
                "requestBody": {
                    "content": {"application/json": {"schema": {"$ref": "#/components/schemas/NewOrder"}}},
                    "required": True,
                },
                "responses": {
                    "201": {
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Order"}}},
                        "description": "Successful Response",
                    },
                    "422": {
                        "content": {
                            "application/json": {"schema": {"$ref": "#/components/schemas/HTTPValidationError"}}
                        },
                        "description": "Validation Error",
                    },
                },
                "summary": "Place an order",
            },
        },
        "/orders/summary": {
            "get": {
                "operationId": "order_summary_orders_summary_get",
                "responses": {
                    "200": {
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/OrderSummary"}}},
                        "description": "Successful Response",
                    }
                },
                "summary": "Summarize the order book",
            }
        },
        "/orders/{order_id}": {
            "get": {
                "operationId": "get_order_orders__order_id__get",
                "parameters": [
                    {
                        "in": "path",
                        "name": "order_id",
                        "required": True,
                        "schema": {"title": "Order Id", "type": "string"},
                    }
                ],
                "responses": {
                    "200": {
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Order"}}},
                        "description": "Successful Response",
                    },
                    "404": {
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}},
                        "description": "No such order",
                    },
                    "422": {
                        "content": {
                            "application/json": {"schema": {"$ref": "#/components/schemas/HTTPValidationError"}}
                        },
                        "description": "Validation Error",
                    },
                },
                "summary": "Get one order",
            }
        },
        "/orders/{order_id}/cancel": {
            "post": {
                "operationId": "cancel_order_orders__order_id__cancel_post",
                "parameters": [
                    {
                        "in": "path",
                        "name": "order_id",
                        "required": True,
                        "schema": {"title": "Order Id", "type": "string"},
                    }
                ],
                "responses": {
                    "200": {
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Order"}}},
                        "description": "Successful Response",
                    },
                    "404": {
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}},
                        "description": "No such order",
                    },
                    "409": {
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}},
                        "description": "The order is no longer cancellable",
                    },
                    "422": {
                        "content": {
                            "application/json": {"schema": {"$ref": "#/components/schemas/HTTPValidationError"}}
                        },
                        "description": "Validation Error",
                    },
                },
                "summary": "Cancel an order that has not shipped",
            }
        },
    },
    "schemas": {
        "Error": {
            "properties": {"detail": {"title": "Detail", "type": "string"}},
            "required": ["detail"],
            "title": "Error",
            "type": "object",
        },
        "HTTPValidationError": {
            "properties": {
                "detail": {
                    "items": {"$ref": "#/components/schemas/ValidationError"},
                    "title": "Detail",
                    "type": "array",
                }
            },
            "title": "HTTPValidationError",
            "type": "object",
        },
        "NewOrder": {
            "properties": {
                "customer_name": {"maxLength": 100, "minLength": 1, "title": "Customer Name", "type": "string"},
                "items": {
                    "items": {"$ref": "#/components/schemas/OrderItem"},
                    "minItems": 1,
                    "title": "Items",
                    "type": "array",
                },
            },
            "required": ["customer_name", "items"],
            "title": "NewOrder",
            "type": "object",
        },
        "Order": {
            "properties": {
                "created_at": {"format": "date-time", "title": "Created At", "type": "string"},
                "customer_name": {"title": "Customer Name", "type": "string"},
                "delivered_at": {
                    "anyOf": [{"format": "date-time", "type": "string"}, {"type": "null"}],
                    "title": "Delivered At",
                },
                "id": {"title": "Id", "type": "string"},
                "items": {"items": {"$ref": "#/components/schemas/OrderItem"}, "title": "Items", "type": "array"},
                "status": {"$ref": "#/components/schemas/OrderStatus"},
                "total_cents": {"title": "Total Cents", "type": "integer"},
            },
            "required": ["id", "customer_name", "items", "total_cents", "status", "created_at"],
            "title": "Order",
            "type": "object",
        },
        "OrderItem": {
            "properties": {
                "name": {"maxLength": 120, "minLength": 1, "title": "Name", "type": "string"},
                "quantity": {"maximum": 100.0, "minimum": 1.0, "title": "Quantity", "type": "integer"},
                "sku": {"maxLength": 40, "minLength": 1, "title": "Sku", "type": "string"},
                "unit_price_cents": {"minimum": 0.0, "title": "Unit Price Cents", "type": "integer"},
            },
            "required": ["sku", "name", "quantity", "unit_price_cents"],
            "title": "OrderItem",
            "type": "object",
        },
        "OrderStatus": {
            "enum": ["placed", "shipped", "delivered", "cancelled"],
            "title": "OrderStatus",
            "type": "string",
        },
        "OrderStatusCounts": {
            "properties": {
                "cancelled": {"title": "Cancelled", "type": "integer"},
                "delivered": {"title": "Delivered", "type": "integer"},
                "placed": {"title": "Placed", "type": "integer"},
                "shipped": {"title": "Shipped", "type": "integer"},
            },
            "required": ["placed", "shipped", "delivered", "cancelled"],
            "title": "OrderStatusCounts",
            "type": "object",
        },
        "OrderSummary": {
            "properties": {
                "counts": {"$ref": "#/components/schemas/OrderStatusCounts"},
                "total_value_cents": {
                    "description": "Total value in cents of placed, shipped, and delivered orders",
                    "title": "Total Value Cents",
                    "type": "integer",
                },
            },
            "required": ["counts", "total_value_cents"],
            "title": "OrderSummary",
            "type": "object",
        },
        "ValidationError": {
            "properties": {
                "ctx": {"title": "Context", "type": "object"},
                "input": {"title": "Input"},
                "loc": {
                    "items": {"anyOf": [{"type": "string"}, {"type": "integer"}]},
                    "title": "Location",
                    "type": "array",
                },
                "msg": {"title": "Message", "type": "string"},
                "type": {"title": "Error Type", "type": "string"},
            },
            "required": ["loc", "msg", "type"],
            "title": "ValidationError",
            "type": "object",
        },
    },
}


@pytest.fixture
def generated_contract():
    return create_app(OrderStore(orders=[])).openapi()


def resolve_schema(contract, schema):
    while "$ref" in schema:
        reference = schema["$ref"]
        assert reference.startswith("#/components/schemas/")
        schema = contract["components"]["schemas"][reference.rsplit("/", 1)[1]]
    return schema


def test_US1_AC_1_1_AC_2_1_AC_2_2_AC_2_4_generated_contract_matches_published_yaml(generated_contract):
    published = yaml.safe_load((ROOT / "openapi.yaml").read_text(encoding="utf-8"))
    assert published == generated_contract, "openapi.yaml must be regenerated with the new operation"


@pytest.mark.parametrize(
    "path, method",
    [(path, method) for path, operations in BASELINE_1_1_0["paths"].items() for method in operations],
)
def test_US1_AC_1_1_existing_operation_contract_matches_1_1_0(generated_contract, path, method):
    assert generated_contract["paths"][path][method] == BASELINE_1_1_0["paths"][path][method]


@pytest.mark.parametrize("name", list(BASELINE_1_1_0["schemas"]))
def test_US1_AC_1_1_existing_referenced_schema_matches_1_1_0(generated_contract, name):
    assert generated_contract["components"]["schemas"][name] == BASELINE_1_1_0["schemas"][name]


def test_US1_AC_1_1_AC_2_2_report_contract_has_exact_row_fields_and_fifty_row_bound(generated_contract):
    assert "/orders/top-customers" in generated_contract["paths"], "Report operation is not published"
    operation = generated_contract["paths"]["/orders/top-customers"]["get"]
    array = resolve_schema(generated_contract, operation["responses"]["200"]["content"]["application/json"]["schema"])
    assert array["type"] == "array"
    assert array["maxItems"] == 50
    report_row = resolve_schema(generated_contract, array["items"])
    assert report_row["type"] == "object"
    assert set(report_row["required"]) == {"customer_name", "order_count", "total_value_cents"}
    assert set(report_row["properties"]) == {"customer_name", "order_count", "total_value_cents"}
    assert {name: field["type"] for name, field in report_row["properties"].items()} == {
        "customer_name": "string",
        "order_count": "integer",
        "total_value_cents": "integer",
    }


def test_US1_AC_2_1_AC_2_2_AC_2_4_limit_contract_describes_accepted_wire_spellings(generated_contract):
    assert "/orders/top-customers" in generated_contract["paths"], "Report operation is not published"
    operation = generated_contract["paths"]["/orders/top-customers"]["get"]
    parameters = [p for p in operation["parameters"] if p["name"] == "limit" and p["in"] == "query"]
    assert len(parameters) == 1
    parameter = parameters[0]
    assert parameter["required"] is False
    schema = resolve_schema(generated_contract, parameter["schema"])
    assert schema["type"] == "string"
    assert str(schema["default"]) == "5"
    pattern = schema["pattern"]
    for value in ["1", "5", "10", "50", "00010", "01", "0" * 4500 + "1"]:
        assert re.search(pattern, value) is not None, f"Contract rejects accepted spelling {value[:30]!r}"
    for value in ["", "0", "000", "51", "100", "2.5", "abc", "+1", "-1", "1 ", " 1", "١", "9" * 4500]:
        assert re.search(pattern, value) is None, f"Contract accepts rejected spelling {value[:30]!r}"
    # The scalar schema cannot express rejection of duplicate query keys.
    documentation = json.dumps(operation, ensure_ascii=False).lower()
    assert re.search(r"repeat|duplicat|more than once|multiple|only once|single value|one value", documentation), (
        "The operation must document that repeated limit parameters are rejected"
    )


def test_US1_AC_2_4_report_422_reuses_string_error_and_documents_exact_message(generated_contract):
    assert "/orders/top-customers" in generated_contract["paths"], "Report operation is not published"
    operation = generated_contract["paths"]["/orders/top-customers"]["get"]
    response = operation["responses"]["422"]
    assert response["content"]["application/json"]["schema"] == {"$ref": "#/components/schemas/Error"}
    assert generated_contract["components"]["schemas"]["Error"] == BASELINE_1_1_0["schemas"]["Error"]
    assert LIMIT_ERROR in json.dumps(response), "Document the exact string-detail validation error"

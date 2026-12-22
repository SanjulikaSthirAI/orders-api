"""Run the synthetic-data suite with the sandbox report explicitly enabled."""

import pytest


@pytest.fixture(autouse=True)
def synthetic_sandbox_configuration(monkeypatch):
    # Boundary tests remove this setting to exercise the disabled deployment.
    # Scope it to each test so imports and the deployed app retain their defaults.
    monkeypatch.setenv("ORDERS_SYNTHETIC_SANDBOX", "1")

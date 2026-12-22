"""Regenerate openapi.yaml from the app. `tests/test_contract.py` fails when the two disagree.

    python scripts/export_openapi.py
"""

import os
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.main import create_app  # noqa: E402

# The published contract describes the synthetic sandbox, including its report.
# Set this only in the exporter process; deployed apps remain disabled by default.
os.environ["ORDERS_SYNTHETIC_SANDBOX"] = "1"
contract = create_app().openapi()
(ROOT / "openapi.yaml").write_text(yaml.safe_dump(contract, sort_keys=False, allow_unicode=True), encoding="utf-8")
print("wrote openapi.yaml")

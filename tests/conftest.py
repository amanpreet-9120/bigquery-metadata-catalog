import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from catalog.config import Config  # noqa: E402


@pytest.fixture
def cfg():
    return Config(project="demo-project", region="eu", catalog_dataset="meta",
                  final_datasets=("sales_final", "ops_final"))


@pytest.fixture
def rows():
    return json.loads((ROOT / "sample_data" / "catalog_export.json").read_text())

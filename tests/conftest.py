import os
import tempfile
from pathlib import Path

import pytest

# Use an isolated temporary SQLite DB for tests before importing app
_tmp_dir = tempfile.mkdtemp(prefix="twiggy_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp_dir, 'test_twiggy.db').as_posix()}"
os.environ["ENABLE_ORDER_SIMULATOR"] = "false"
os.environ["LLM_PROVIDER"] = "deterministic"

from fastapi.testclient import TestClient  # noqa: E402
from backend.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c

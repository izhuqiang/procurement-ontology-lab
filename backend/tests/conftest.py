import pytest
from fulfillment.cli import migrate
from fulfillment.db import transaction
from fulfillment.application.datasets import init_demo


@pytest.fixture
def database(tmp_path, monkeypatch):
    path = tmp_path / "test.sqlite3"
    monkeypatch.setenv("FULFILLMENT_DB_PATH", str(path))
    migrate()
    with transaction(True) as c:
        init_demo(c)
    return path

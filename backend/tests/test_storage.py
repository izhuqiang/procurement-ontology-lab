import sqlite3
import time
import pytest
from fastapi.testclient import TestClient
from fulfillment.main import app
from fulfillment.db import Error, digest, transaction
from fulfillment.application.access import credential, issue, Principal
from fulfillment.application import drafts, queries


def test_foreign_keys_and_sealing(database):
    with transaction() as a, transaction() as b:
        assert (
            a.execute("PRAGMA foreign_keys").fetchone()[0]
            == b.execute("PRAGMA foreign_keys").fetchone()[0]
            == 1
        )
    with transaction(True) as c:
        with pytest.raises(sqlite3.IntegrityError, match="sealed"):
            c.execute("UPDATE order_lines SET ordered_qty=13")
        with pytest.raises(sqlite3.IntegrityError, match="published"):
            c.execute("DELETE FROM version WHERE version='v2'")
        c.execute(
            "INSERT INTO dataset(dataset_id,min_as_of,max_as_of,digest) VALUES('extra','2026-12-08','2026-12-09','test')"
        )
        with pytest.raises(sqlite3.IntegrityError):
            c.execute(
                "INSERT INTO purchase_orders VALUES('extra','PO-101','HD','buyer-02',NULL)"
            )
        c.execute("INSERT INTO suppliers VALUES('extra','HD','供应商')")
        c.execute(
            "INSERT INTO purchase_orders VALUES('extra','PO-101','HD','buyer-02',NULL)"
        )
        with pytest.raises(sqlite3.IntegrityError):
            c.execute(
                "INSERT INTO receipt_lines VALUES('extra','GR-1',1,'PO-101',10,'2026-12-01',1,'件')"
            )
        for qty in (0, -1, 1.5):
            with pytest.raises(sqlite3.IntegrityError):
                c.execute(
                    "INSERT INTO order_lines VALUES('extra','PO-101',10,'M',?,'件','2026-12-01',NULL)",
                    (qty,),
                )
        for n, qty, unit in [(10, 5, "件"), (20, 7, "千克")]:
            c.execute(
                "INSERT INTO order_lines VALUES('extra','PO-101',?,'M',?,?,'2026-12-01',NULL)",
                (n, qty, unit),
            )
        c.execute(
            "UPDATE dataset SET sealed_at=CURRENT_TIMESTAMP WHERE dataset_id='extra'"
        )

        def totals(subject):
            return queries.listing(c, Principal(subject), "extra", "2026-12-08", "v1")[
                "totals_by_unit"
            ]

        assert totals("buyer-02") == {"件": 5, "千克": 7}
        assert totals("buyer-01") == {}


def test_expired_and_agent_permissions(database):
    with transaction(True) as c:
        token = issue(c, "buyer-01", "agent")
        who = credential(c, token, "agent")
        with pytest.raises(Error) as denied:
            who.require("buyer")
        assert denied.value.status == 403
        c.execute(
            "UPDATE credential SET expires_at=? WHERE hash=?",
            (int(time.time()) - 1, digest(token)),
        )
        with pytest.raises(Error) as expired:
            credential(c, token, "agent")
        assert expired.value.status == 401
    client = TestClient(app)
    assert (
        client.post(
            "/mcp/", headers={"Authorization": "Bearer " + token}, json={}
        ).status_code
        == 401
    )


def test_unready(tmp_path, monkeypatch):
    monkeypatch.setenv("FULFILLMENT_DB_PATH", str(tmp_path / "empty.sqlite3"))
    client = TestClient(app)
    assert client.get("/health/live").status_code == 200
    res = client.get("/health/ready")
    assert (
        res.status_code == 503 and res.json()["error"]["code"] == "MIGRATION_REQUIRED"
    )

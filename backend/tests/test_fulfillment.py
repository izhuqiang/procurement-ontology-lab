import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import pytest
from fastapi.testclient import TestClient
from fulfillment.main import app, origin
from fulfillment.db import Error, root, transaction
from fulfillment.application import drafts, queries, versions
from fulfillment.application.access import Principal, issue
from fulfillment.application.datasets import init_demo, seal
from fulfillment.domain.evaluators.fulfillment_1 import evaluate

BUYER, ADMIN = Principal("buyer-01"), Principal("admin-01")
BASE = dict(dataset_id="demo-01", as_of="2026-12-08", version="v1")
TARGET = dict(**BASE, order_no="PO-102", line_no=10)
CONFIRM = dict(
    dataset_id="demo-01",
    as_of=BASE["as_of"],
    expected_version="v1",
    expected_activation_seq=1,
    expected_context_rev=1,
    order_no="PO-102",
    line_no=10,
    body=" 请确认交期。 ",
)
API = "/api/v1/fulfillment"


@pytest.mark.parametrize(
    "answer",
    json.loads((root() / "backend/tests/expected/demo-01.json").read_text("utf-8")),
)
def test_golden(database, answer):
    with transaction() as c:
        result = queries.listing(
            c, BUYER, "demo-01", answer["as_of"], answer["version"]
        )
    assert result["totals_by_unit"] == {answer["unit"]: answer["total"]}
    assert {
        f"{r['order_no']}/{r['line_no']}": r["outstanding_qty"] for r in result["items"]
    } == answer["lines"]


def test_evidence_and_paging(database):
    with transaction() as c:
        pages = [
            queries.listing(c, BUYER, **BASE, page=i, page_size=1) for i in range(1, 6)
        ]
        assert all(
            p["total"] == 4 and p["totals_by_unit"] == {"件": 110} for p in pages
        )
        assert (
            len({p["items"][0]["order_no"] for p in pages[:4]}) == 4
            and not pages[-1]["items"]
        )
        ev = queries.explain(c, BUYER, **BASE, order_no="PO-101", line_no=10)
        assert [r["receipt_no"] for r in ev["receipts"]] == ["GR-001", "GR-002"]
        assert ev["posted_qty"] == 70
        assert (
            queries.explain(c, BUYER, **BASE, order_no="PO-101", line_no=20)["reason"]
            == "FULLY_RECEIVED"
        )
        for old, new, kind in [("v1", "v2", "removed"), ("v2", "v1", "added")]:
            diff = queries.compare(c, BUYER, "demo-01", BASE["as_of"], old, new)
            (row,) = diff[kind]
            assert row["before"]["order_no"] == row["after"]["order_no"] == "PO-102"
            assert (
                row["after"]["outstanding_qty"] == 30
                and diff["unchanged_eligible_count"] == 3
            )
        same = queries.compare(c, BUYER, "demo-01", BASE["as_of"], "v2", "v2")
        assert not same["added"] and not same["removed"]
        for order, reason in [
            ("PO-105", "FULLY_RECEIVED"),
            ("PO-106", "ORDER_CANCELLED"),
            ("PO-103", "IN_GRACE_PERIOD"),
        ]:
            assert (
                queries.explain(c, BUYER, "demo-01", "2026-12-09", "v2", order, 10)[
                    "reason"
                ]
                == reason
            )


@pytest.mark.parametrize(
    ("day", "received", "cancel", "reason"),
    [
        ("2026-12-06", 0, None, "NOT_YET_DUE"),
        ("2026-12-08", 0, None, "IN_GRACE_PERIOD"),
        ("2026-12-09", 0, "2026-12-10", "OVERDUE"),
        ("2026-12-09", 101, None, "FULLY_RECEIVED"),
        ("2026-12-09", 100, "2026-12-09", "ORDER_CANCELLED"),
    ],
)
def test_boundaries(day, received, cancel, reason):
    line = dict(
        promised_date="2026-12-06",
        order_cancelled_on=cancel,
        line_cancelled_on=None,
        ordered_qty=100,
        posted_qty=received,
    )
    result = evaluate(line, day, 2)
    assert (result["reason"], result["outstanding_qty"]) == (
        reason,
        max(100 - received, 0),
    )


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("days: 0", "days: -1"),
        ("days: 0", "days: true"),
        ("to: Supplier", "to: OrderLine"),
        ("ordered_minus_posted_receipts", "unknown"),
        ("version: v1", "version: v1\nversion: v2"),
    ],
)
def test_bad_yaml(database, old, new):
    with transaction(True) as c, pytest.raises(Error) as err:
        versions.publish(
            c,
            (root() / "ontology/procurement_fulfillment/v1.yaml")
            .read_text()
            .replace(old, new),
        )
    assert err.value.status == 422 and err.value.payload["fields"]


def test_import_rollback(database, tmp_path):
    import shutil

    folder = tmp_path / "bad"
    shutil.copytree(root() / "fixtures/demo-01", folder)
    manifest = folder / "manifest.yaml"
    manifest.write_text(manifest.read_text().replace("demo-01", "bad"))
    with (folder / "receipt_lines.csv").open("a", encoding="utf-8") as f:
        f.write("GR-006,1,PO-101,10,2026-12-04,3,kg\n")
    with pytest.raises(Error, match="receipt_lines.csv"), transaction(True) as c:
        seal(c, folder)
    with transaction() as c:
        assert {r[0] for r in c.execute("SELECT dataset_id FROM dataset")} == {"demo-01", "cases-01"}


def test_rollback_replay_and_restart(database):
    with transaction(True) as c:
        c.execute(
            "CREATE TRIGGER fail BEFORE INSERT ON audit BEGIN SELECT RAISE(ABORT,'fault'); END"
        )
    with pytest.raises(sqlite3.IntegrityError), transaction(True) as c:
        drafts.save(c, BUYER, "test", "key", **CONFIRM)
    with transaction(True) as c:
        assert c.execute("SELECT count(*) FROM draft").fetchone()[0] == 0
        c.execute("DROP TRIGGER fail")
        result, status = drafts.save(c, BUYER, "test", "key", **CONFIRM)
        assert status == 201
        drafts.activate(c, ADMIN, "activate", "v2", 1)
    with transaction(True) as c:
        init_demo(c)
        assert drafts.save(c, BUYER, "retry", "key", **CONFIRM) == (result, 200)
        assert drafts.get_draft(c, BUYER, result["id"])["evidence"]["version"] == "v1"
        assert (
            c.execute(
                "SELECT count(*) FROM audit WHERE action='create_draft'"
            ).fetchone()[0]
            == 1
        )
        with pytest.raises(Error) as err:
            drafts.save(c, BUYER, "changed", "key", **(CONFIRM | {"body": "修改"}))
        assert err.value.payload["code"] == "IDEMPOTENCY_CONFLICT"
        drafts.activate(c, ADMIN, "back", "v1", 2)
        with pytest.raises(Error) as err:
            drafts.save(c, BUYER, "new", "key2", **CONFIRM)
        assert err.value.payload["code"] == "VERSION_CHANGED"


@pytest.mark.parametrize("first", ["save", "activate", "double", "different"])
def test_competing_transactions(database, first):
    barrier = Barrier(2, timeout=10)

    def leading():
        with transaction(True) as c:
            barrier.wait()
            if first == "activate":
                return drafts.activate(c, ADMIN, "change", "v2", 1)
            return drafts.save(c, BUYER, "first", "key", **CONFIRM)

    def following():
        barrier.wait()
        with transaction(True) as c:
            if first == "save":
                return drafts.activate(c, ADMIN, "change", "v2", 1)
            try:
                return drafts.save(
                    c,
                    BUYER,
                    "second",
                    "key2" if first == "different" else "key",
                    **CONFIRM,
                )
            except Error as e:
                return e.payload["code"]

    with ThreadPoolExecutor(2) as pool:
        a, b = pool.submit(leading), pool.submit(following)
        a.result()
        outcome = b.result()
    with transaction() as c:
        assert c.execute("SELECT count(*) FROM draft").fetchone()[0] == (
            0 if first == "activate" else 1
        )
    if first == "activate":
        assert outcome == "VERSION_CHANGED"
    if first == "double":
        assert outcome[1] == 200
    if first == "different":
        assert outcome == "DRAFT_EXISTS"


def test_busy_and_context(database):
    with transaction(True), pytest.raises(Error) as busy, transaction(True):
        pass
    assert busy.value.payload["code"] == "DATABASE_BUSY"
    with transaction(True) as c:
        drafts.switch(c, ADMIN, "away", "demo-01", "2026-12-09", 1)
        drafts.switch(c, ADMIN, "back", "demo-01", "2026-12-08", 2)
        with pytest.raises(Error) as stale:
            drafts.save(c, BUYER, "save", "key", **CONFIRM)
        assert stale.value.payload["code"] == "CONTEXT_CHANGED"
        assert (
            drafts.save(
                c, BUYER, "save", "key", **(CONFIRM | {"expected_context_rev": 3})
            )[1]
            == 201
        )


def test_http_access(database):
    client = TestClient(app)

    def sign_in(subject):
        with transaction(True) as c:
            code = issue(c, subject, "login")
        response = client.post(
            API + "/session", json={"code": code}, headers={"origin": origin()}
        )
        assert response.status_code == 200
        assert (
            client.post(
                API + "/session", json={"code": code}, headers={"origin": origin()}
            ).status_code
            == 401
        )
        return {"X-CSRF-Token": response.json()["csrf"], "Idempotency-Key": "test"}

    headers = sign_in("buyer-02")
    assert client.get(API + "/candidates", params=BASE).json()["total"] == 0
    assert (
        client.get(API + "/orders/PO-101/lines/10/explanation", params=BASE).status_code
        == 404
    )
    assert (
        client.post(API + "/drafts", json=CONFIRM, headers=headers).status_code == 404
    )
    for subject in ["reviewer-01", "admin-01"]:
        headers = sign_in(subject)
        assert (
            client.post(API + "/drafts", json=CONFIRM, headers=headers).status_code
            == 403
        )
    headers = sign_in("buyer-01")
    assert client.post(API + "/drafts", json=CONFIRM).status_code == 422
    assert (
        client.post(
            API + "/drafts", json=CONFIRM, headers={"Idempotency-Key": "x"}
        ).status_code
        == 403
    )
    assert (
        client.post(API + "/drafts", json=CONFIRM, headers=headers).status_code == 201
    )
    assert client.delete(API + "/session", headers=headers).status_code == 200
    assert client.get(API + "/context").status_code == 401

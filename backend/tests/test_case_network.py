from fulfillment.application.access import Principal
from fulfillment.application.queries import case_network
from fulfillment.db import transaction


def test_cases_across_days_and_versions(database):
    with transaction() as c:
        def snapshot(day, version):
            items = case_network(c, Principal("buyer-01"), day, version)["items"]
            return {(r["order_no"], r["line_no"]): r for r in items}
        first = snapshot("2026-12-08", "v1")
        grace = snapshot("2026-12-08", "v2")
        second = snapshot("2026-12-09", "v2")
        assert len(first) == 9
        assert len({r["supplier_code"] for r in first.values()}) == 3
        split = ("PO-201", 10)
        assert [r["qty"] for r in first[split]["receipts"]] == [40,45]
        assert first[split]["outstanding_qty"] == 35
        assert first[split]["first_fulfilled_on"] is None
        assert first[split]["last_receipt_on"] == "2026-12-06"
        assert second[split]["first_fulfilled_on"] == "2026-12-09"
        assert second[split]["delivery_delay_days"] == 5
        assert second[split]["fulfilled_on_time"] is False
        assert first["PO-201",20]["fulfilled_on_time"] is True
        assert grace["PO-201",20]["delivery_delay_days"] == 0
        assert second[split]["reason"] == "FULLY_RECEIVED"
        assert first["PO-203",10]["posted_qty"] == 1030
        assert first["PO-203",10]["outstanding_qty"] == 0
        assert first["PO-204",10]["reason"] == "LINE_CANCELLED"
        assert first["PO-205",10]["reason"] == "OVERDUE"
        assert grace["PO-205",10]["reason"] == "IN_GRACE_PERIOD"
        assert second["PO-205",10]["reason"] == "OVERDUE"
        assert second["PO-206",10]["reason"] == "ORDER_CANCELLED"
        assert case_network(c, Principal("buyer-02"), "2026-12-08", "v1") == {"items":[]}

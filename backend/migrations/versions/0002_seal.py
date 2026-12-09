"""Enforce immutability after transactional import."""

from alembic import op

revision = "0002"
down_revision = "0001"
TABLES = ("suppliers", "purchase_orders", "order_lines", "receipt_lines")


def upgrade():
    op.execute("ALTER TABLE dataset ADD COLUMN sealed_at TEXT")
    op.execute("UPDATE dataset SET sealed_at=CURRENT_TIMESTAMP")
    for table in TABLES + ("dataset",):
        for event in ("INSERT", "UPDATE", "DELETE"):
            if table == "dataset" and event == "INSERT":
                continue
            refs = {"INSERT": ["NEW"], "UPDATE": ["OLD", "NEW"], "DELETE": ["OLD"]}[
                event
            ]
            # The import's final unsealed -> sealed update must be allowed.
            condition = " OR ".join(
                f"EXISTS(SELECT 1 FROM dataset WHERE dataset_id={ref}.dataset_id AND sealed_at IS NOT NULL)"
                for ref in refs
            )
            op.execute(f"""CREATE TRIGGER seal_{table}_{event} BEFORE {event} ON {table}
                WHEN {condition} BEGIN SELECT RAISE(ABORT,'sealed dataset'); END""")
    for event in ("UPDATE", "DELETE"):
        op.execute(f"""CREATE TRIGGER immutable_version_{event} BEFORE {event} ON version
            BEGIN SELECT RAISE(ABORT,'published version'); END""")
    for table, columns in (
        ("order_lines", ("line_no", "ordered_qty")),
        ("receipt_lines", ("receipt_line_no", "qty")),
    ):
        for event in ("INSERT", "UPDATE"):
            condition = " OR ".join(
                f"typeof(NEW.{col}) != 'integer'" for col in columns
            )
            op.execute(f"""CREATE TRIGGER integer_{table}_{event} BEFORE {event} ON {table}
                WHEN {condition} BEGIN SELECT RAISE(ABORT,'integer required'); END""")


def downgrade():
    for table in TABLES + ("dataset",):
        for event in ("INSERT", "UPDATE", "DELETE"):
            op.execute(f"DROP TRIGGER IF EXISTS seal_{table}_{event}")
    for event in ("UPDATE", "DELETE"):
        op.execute(f"DROP TRIGGER immutable_version_{event}")
    for table in ("order_lines", "receipt_lines"):
        for event in ("INSERT", "UPDATE"):
            op.execute(f"DROP TRIGGER integer_{table}_{event}")
    op.execute("ALTER TABLE dataset DROP COLUMN sealed_at")

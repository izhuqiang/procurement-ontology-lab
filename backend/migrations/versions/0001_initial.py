"""Sealed source documents, published rules and local workflow state."""

from alembic import op

revision = "0001"
down_revision = None


def upgrade():
    statements = [
        """CREATE TABLE dataset(dataset_id TEXT PRIMARY KEY, min_as_of TEXT NOT NULL,
        max_as_of TEXT NOT NULL, digest TEXT NOT NULL)""",
        """CREATE TABLE suppliers(dataset_id TEXT REFERENCES dataset NOT NULL, supplier_code TEXT NOT NULL,
        name TEXT NOT NULL, PRIMARY KEY(dataset_id,supplier_code))""",
        """CREATE TABLE purchase_orders(dataset_id TEXT NOT NULL, order_no TEXT NOT NULL,
        supplier_code TEXT NOT NULL,buyer_id TEXT NOT NULL,cancelled_on TEXT,
        PRIMARY KEY(dataset_id,order_no), FOREIGN KEY(dataset_id,supplier_code) REFERENCES suppliers)""",
        """CREATE TABLE order_lines(dataset_id TEXT NOT NULL, order_no TEXT NOT NULL,
        line_no INTEGER NOT NULL CHECK(line_no>0), material_code TEXT NOT NULL,
        ordered_qty INTEGER NOT NULL CHECK(ordered_qty>0),unit TEXT NOT NULL,promised_date TEXT NOT NULL,
        cancelled_on TEXT, PRIMARY KEY(dataset_id,order_no,line_no), UNIQUE(dataset_id,order_no,line_no,unit),
        FOREIGN KEY(dataset_id,order_no) REFERENCES purchase_orders)""",
        """CREATE TABLE receipt_lines(dataset_id TEXT NOT NULL,receipt_no TEXT NOT NULL,
        receipt_line_no INTEGER NOT NULL CHECK(receipt_line_no>0),order_no TEXT NOT NULL,
        line_no INTEGER NOT NULL,posted_on TEXT NOT NULL,qty INTEGER NOT NULL CHECK(qty>0),unit TEXT NOT NULL,
        PRIMARY KEY(dataset_id,receipt_no,receipt_line_no),
        FOREIGN KEY(dataset_id,order_no,line_no,unit) REFERENCES order_lines(dataset_id,order_no,line_no,unit))""",
        "CREATE INDEX receipt_by_line ON receipt_lines(dataset_id,order_no,line_no,posted_on)",
        "CREATE INDEX orders_by_owner ON purchase_orders(dataset_id,buyer_id,supplier_code)",
        """CREATE TABLE version(version TEXT PRIMARY KEY,definition TEXT NOT NULL,digest TEXT NOT NULL,
        published_at TEXT DEFAULT CURRENT_TIMESTAMP NOT NULL)""",
        """CREATE TABLE environment(id INTEGER PRIMARY KEY CHECK(id=1),dataset_id TEXT REFERENCES dataset NOT NULL,
        business_date TEXT NOT NULL,version TEXT REFERENCES version NOT NULL,activation_seq INTEGER NOT NULL,
        context_rev INTEGER NOT NULL)""",
        """CREATE TABLE draft(id TEXT PRIMARY KEY,dataset_id TEXT NOT NULL,order_no TEXT NOT NULL,line_no INTEGER NOT NULL,
        business_date TEXT NOT NULL,created_by TEXT NOT NULL,idempotency_key TEXT NOT NULL,request_digest TEXT NOT NULL,
        body TEXT NOT NULL,evidence TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(created_by,idempotency_key), UNIQUE(dataset_id,order_no,line_no,business_date),
        FOREIGN KEY(dataset_id,order_no,line_no) REFERENCES order_lines)""",
        """CREATE TABLE audit(id INTEGER PRIMARY KEY,request_id TEXT NOT NULL,subject TEXT NOT NULL,action TEXT NOT NULL,
        details TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP NOT NULL)""",
        """CREATE TABLE credential(hash TEXT PRIMARY KEY,purpose TEXT NOT NULL,subject TEXT NOT NULL,
        expires_at INTEGER NOT NULL,consumed_at INTEGER)""",
        """CREATE TABLE web_session(hash TEXT PRIMARY KEY,subject TEXT NOT NULL,csrf_hash TEXT NOT NULL,
        expires_at INTEGER NOT NULL)""",
    ]
    for sql in statements:
        op.execute(sql)


def downgrade():
    for name in (
        "web_session",
        "credential",
        "audit",
        "draft",
        "environment",
        "version",
        "receipt_lines",
        "order_lines",
        "purchase_orders",
        "suppliers",
        "dataset",
    ):
        op.execute(f"DROP TABLE {name}")

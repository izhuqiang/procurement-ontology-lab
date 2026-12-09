from alembic import context
from sqlalchemy import URL, create_engine
from fulfillment.db import db_path

path = db_path()
path.parent.mkdir(parents=True, exist_ok=True)
engine = create_engine(URL.create("sqlite", database=str(path)))
with engine.begin() as conn:
    conn.exec_driver_sql("PRAGMA foreign_keys=ON")
    context.configure(connection=conn)
    with context.begin_transaction():
        context.run_migrations()

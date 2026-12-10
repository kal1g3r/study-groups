from pathlib import Path
from sqlalchemy import create_engine, event, text

ROOT = Path(__file__).resolve().parents[1]


def database(url):
    if url.startswith(("postgres://", "postgresql://")):
        url = "postgresql+psycopg://" + url.split("://", 1)[1]
    engine = create_engine(url, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def configure(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA busy_timeout=10000")

    return engine


def migrate(engine):
    with engine.begin() as conn:
        if engine.dialect.name == "postgresql":
            conn.execute(text("SELECT pg_advisory_xact_lock(3745521)"))
        else:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        conn.exec_driver_sql(
            "CREATE TABLE IF NOT EXISTS migrations (name TEXT PRIMARY KEY)"
        )
        applied = set(conn.execute(text("SELECT name FROM migrations")).scalars())
        for file in sorted((ROOT / "migrations").glob("*.sql")):
            if file.name not in applied:
                for sql in file.read_text(encoding="utf8").split(";"):
                    if sql.strip():
                        conn.exec_driver_sql(sql)
                conn.execute(
                    text("INSERT INTO migrations VALUES (:name)"), {"name": file.name}
                )


def run(conn, sql, **params):
    return conn.execute(text(sql), params)


def rows(conn, sql, **params):
    return [dict(row) for row in run(conn, sql, **params).mappings()]

import os
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base
from app.env_reader import env

Base = declarative_base()


# ClickHouse config
CLICKHOUSE_HOST = os.getenv("CLICKHOUSE_DB_HOST", "clickhouse")
CLICKHOUSE_PORT = int(os.getenv("CLICKHOUSE_DB_PORT", 8123))
CLICKHOUSE_USER = os.getenv("CLICKHOUSE_DB_USER", "log")
CLICKHOUSE_PASSWORD = os.getenv("CLICKHOUSE_DB_PASSWORD", "123456")
CLICKHOUSE_DB = os.getenv("CLICKHOUSE_DB_DATABASE", "logs")
VALID_SEVERITIES = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}

# Native protocol (recommended)
DATABASE_URL = (
    f"clickhouse+native://{CLICKHOUSE_USER}:{CLICKHOUSE_PASSWORD}"
    f"@{CLICKHOUSE_HOST}:{CLICKHOUSE_PORT}/{CLICKHOUSE_DB}"
)

print("ClickHouse DB URL:", DATABASE_URL)

# Create engine
engine = create_engine(
    DATABASE_URL,
    pool_size=20,
    max_overflow=0,
    echo=False,
)

# -------------------------------
# Utility helpers
# -------------------------------

def get_engine():
    """Return ClickHouse SQLAlchemy engine"""
    return engine


def create_tables():
    """
    Create tables defined using SQLAlchemy models.
    NOTE: Only works for DDL (CREATE TABLE).
    """
    print("Creating ClickHouse tables...")
    Base.metadata.create_all(bind=engine)


def execute_query(query: str):
    """Execute raw SQL (DDL / SELECT)"""
    with engine.connect() as conn:
        return conn.execute(query)

import os
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, declarative_base
from base_logger import log_handler
from env_reader import env
Base = declarative_base()

POSTGRES_USER = env.POSTGRES_USER
POSTGRES_PASSWORD = env.POSTGRES_PASSWORD
POSTGRES_HOST = env.POSTGRES_HOST
POSTGRES_PORT = env.POSTGRES_PORT
POSTGRES_DB  = env.POSTGRES_DB

# Create engine without database name (connect to PostgreSQL server)
DB_URL_WITHOUT_DB = f"postgresql://{POSTGRES_USER}:{POSTGRES_PASSWORD}@{POSTGRES_HOST}:{POSTGRES_PORT}/{POSTGRES_DB}"

log_handler.info(f"Database URL: {DB_URL_WITHOUT_DB}")
# Create engine for the actual database
DATABASE_URL = DB_URL_WITHOUT_DB
engine = create_engine(
        DATABASE_URL,
        pool_size=80,
        max_overflow=0
    )

# Session factory
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def enable_postgis():
    """Enable PostGIS extension in PostgreSQL."""
    with engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis;"))
        conn.commit()
        print("✅ PostGIS extension enabled successfully.")

# Dependency function to get a database session
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_db_session():
    """Get an async database session for use in non-endpoint functions"""
    log_handler.info("Getting DB session")
    db = SessionLocal()
    return db

import os
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from contextlib import asynccontextmanager
from contextlib import contextmanager
from env_reader import env


Base = declarative_base()


print("env.POSTGRES_DB", env.POSTGRES_DB)

# Create engine with the inventory database
DB_URL_WITHOUT_DB = f"postgresql+asyncpg://{env.POSTGRES_USER}:{env.POSTGRES_PASSWORD}@{env.POSTGRES_HOST}:{env.POSTGRES_PORT}/{env.POSTGRES_DB}"

# Create engine for the actual database
DATABASE_URL = DB_URL_WITHOUT_DB 

# Synchronous engine for table creation (alembic, etc.)
SYNC_DATABASE_URL = DATABASE_URL.replace("+asyncpg", "")
engine = create_engine(SYNC_DATABASE_URL)

# Async engine for async operations
async_engine = create_async_engine(
        DATABASE_URL,
        pool_size=80,
        max_overflow=0
    )

# Session factory
AsyncSessionLocal = sessionmaker(
    bind=async_engine,
    class_=AsyncSession,
    expire_on_commit=False
)

# Synchronous session factory
SessionLocal = sessionmaker(
    bind=engine,
    expire_on_commit=False
)

def enable_postgis():
    """Enable PostGIS extension in PostgreSQL."""
    with engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis;"))
        conn.commit()
        print("✅ PostGIS extension enabled successfully.")

# Dependency function to get a database session
async def get_db():
    db = AsyncSessionLocal()
    try:
        yield db
    finally:
        db.close()

@asynccontextmanager
async def get_db_session() -> AsyncSession:
    """Get an async database session for use in non-endpoint functions"""
    async with AsyncSessionLocal() as session:
        yield session



@contextmanager
def get_sync_db_session():
    """Get a synchronous database session for use in non-endpoint functions"""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
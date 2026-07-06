# isolated-location-service/db.py
import os
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker, declarative_base

TIMESCALE_DB_HOST = os.getenv("TIMESCALE_DB_HOST", "timescaledb")
TIMESCALE_DB_PORT = os.getenv("TIMESCALE_DB_PORT", "5432")
TIMESCALE_DB_USER = os.getenv("TIMESCALE_DB_USER", "postgres")
TIMESCALE_DB_PASSWORD = os.getenv("TIMESCALE_DB_PASSWORD", "1234567")
TIMESCALE_DB_NAME = os.getenv("TIMESCALE_DB_NAME", "timescale")

DATABASE_URL = (
    f"postgresql+asyncpg://{TIMESCALE_DB_USER}:{TIMESCALE_DB_PASSWORD}"
    f"@{TIMESCALE_DB_HOST}:{TIMESCALE_DB_PORT}/{TIMESCALE_DB_NAME}"
)

engine = create_async_engine(DATABASE_URL, echo=False, future=True)

AsyncSessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    class_=AsyncSession,
)

Base = declarative_base()


async def get_db():
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()
    
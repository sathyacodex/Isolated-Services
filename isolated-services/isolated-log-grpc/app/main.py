import asyncio
import logging
from fastapi import FastAPI
from app.clickhouse_database.deps import log_manager
from app.routes.log_service import router as logs_router
from app.kafka_consumer.consumer import consume_notifications

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="ClickHouse Logs API")

app.include_router(logs_router)


@app.on_event("startup")
async def startup_event():
    logger.info("⏳ Initializing ClickHouse...")
    await log_manager.init_clickhouse()
    logger.info("✅ ClickHouse initialized")

    asyncio.create_task(consume_notifications())


@app.on_event("shutdown")
async def shutdown_event():
    await log_manager.close()
    logger.info("🛑 ClickHouse session closed")

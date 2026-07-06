import os
import json
import asyncio
import logging
from typing import Any
from aiokafka import AIOKafkaConsumer
from app.models import LogBase
from app.clickhouse_database.clickhouse import LogStorageManager, VALID_SEVERITIES

logger = logging.getLogger(__name__)
logger.info("Kafka Consumer module loaded")

# ClickHouse Manager
log_manager = LogStorageManager()

KAFKA_HOST = os.getenv("KAFKA_HOST", "kafka")
KAFKA_PORT = os.getenv("KAFKA_PORT", "9092")
KAFKA_TOPIC = os.getenv("KAFKA_TOPIC", "log-service")
KAFKA_GROUP = os.getenv("KAFKA_CONSUMER_GROUP", "log-service-consumer-group")
KAFKA_BOOTSTRAP_SERVERS = f"{KAFKA_HOST}:{KAFKA_PORT}"


async def create_consumer() -> AIOKafkaConsumer:
    consumer = AIOKafkaConsumer(
        KAFKA_TOPIC,
        bootstrap_servers=KAFKA_BOOTSTRAP_SERVERS,
        group_id=KAFKA_GROUP,
        enable_auto_commit=True,
        auto_offset_reset="earliest",
    )
    await consumer.start()
    logger.info(f"Kafka consumer connected | Topic={KAFKA_TOPIC} | Group={KAFKA_GROUP}")
    return consumer


async def process_message(data: dict[str, Any]):
    """Validate and insert Kafka message into ClickHouse"""
    if "severity" in data and data["severity"] not in VALID_SEVERITIES:
        logger.warning(f"Invalid severity '{data['severity']}', defaulting to INFO")
        data["severity"] = "INFO"

    log_entry = LogBase(**data)
    await log_manager.store_log(log_entry)


async def consume_notifications():
    """Kafka consumer main loop"""
    await log_manager.init_clickhouse()
    logger.info("✅ ClickHouse initialized")

    consumer = await create_consumer()

    try:
        async for msg in consumer:
            raw = msg.value.decode("utf-8")
            if not raw:
                continue
            try:
                data = json.loads(raw)
                await process_message(data)
            except Exception:
                logger.exception(f"Failed to process Kafka message: {raw}")
    finally:
        await consumer.stop()
        await log_manager.close()
        logger.info("Kafka consumer stopped and ClickHouse session closed")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    try:
        asyncio.run(consume_notifications())
    except KeyboardInterrupt:
        logger.info("Shutdown by user")

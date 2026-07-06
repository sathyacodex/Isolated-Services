from app.env_reader import env
import json
import asyncio
import logging
from aiokafka import AIOKafkaConsumer

from app.send_notification import send_notification
from app.kafka_producer.kafka_log_service_producer import send_log_event

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logger = logging.getLogger(__name__)

KAFKA_HOST = env.KAFKA_HOST
KAFKA_PORT = env.KAFKA_PORT
KAFKA_TOPIC = env.KAFKA_TOPIC
KAFKA_GROUP = env.KAFKA_CONSUMER_GROUP

KAFKA_BOOTSTRAP_SERVERS = f"{KAFKA_HOST}:{KAFKA_PORT}"


async def create_consumer() -> AIOKafkaConsumer:
    consumer = AIOKafkaConsumer(
        KAFKA_TOPIC,
        bootstrap_servers=KAFKA_BOOTSTRAP_SERVERS,
        group_id=KAFKA_GROUP,
        enable_auto_commit=True,
        auto_offset_reset="earliest",
        value_deserializer=lambda m: json.loads(m.decode("utf-8")),
    )
    await consumer.start()
    logger.info(
        f"Kafka consumer connected | Topic={KAFKA_TOPIC} | Group={KAFKA_GROUP}"
    )
    return consumer


async def process_message(data: dict):
    """
    Kafka → send_notification()
    Log service is BEST-EFFORT:
    - Try once
    - Ignore if not connected
    """
    try:
        logger.info(f"Processing notification | payload={data}")
        # ------------------------
        # Core business logic
        # ------------------------
        await send_notification(data)

        logger.info(
            f"Notification sent | user_id={data.get('user_id')} | "
            f"type={data.get('notification_type')}"
        )

    except Exception as e:
        # Notification failed (real failure)
        logger.error(
            f"Notification failed | payload={data} | error={e}",
            exc_info=True,
        )
        return

    # ------------------------
    # Best-effort logging
    # ------------------------
    try:
        log_payload = {
            "service_name": "notification-service",
            "log_type": "NOTIFICATION",
            "severity": "INFO",
            "message": "Notification sent successfully",
            "metadata": {
                "user_id": str(data.get("user_id")),
                "notification_type": data.get("notification_type"),
                "status": "sent",
            },
        }

        await send_log_event(log_payload)

    except Exception as e:
        # DO NOTHING (by design)
        logger.debug(
            f"Log service not available, skipping log | error={e}"
        )


async def consume_notifications():
    consumer = await create_consumer()

    try:
        async for msg in consumer:
            await process_message(msg.value)
    except asyncio.CancelledError:
        logger.warning("Kafka consumer task cancelled")
    finally:
        await consumer.stop()
        logger.info("Kafka consumer stopped")

import asyncio
import logging
import signal

from app.kafka_consumer.consumer import consume_notifications

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logger = logging.getLogger(__name__)


async def main():
    logger.info("Starting Notification Kafka Consumer Service")

    stop_event = asyncio.Event()

    def shutdown():
        logger.warning("Shutdown signal received")
        stop_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, shutdown)
        except NotImplementedError:
            pass  # Windows

    consumer_task = asyncio.create_task(consume_notifications())

    await stop_event.wait()

    consumer_task.cancel()
    logger.info("Notification service stopped cleanly")


if __name__ == "__main__":
    asyncio.run(main())

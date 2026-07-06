from aiokafka import AIOKafkaConsumer
from config import get_settings


def create_pdf_consumer() -> AIOKafkaConsumer:
    settings = get_settings()

    return AIOKafkaConsumer(
        settings.PDF_REQUEST_TOPIC,
        bootstrap_servers=f"{settings.KAFKA_HOST}:{settings.KAFKA_PORT}",
        group_id=settings.PDF_CONSUMER_GROUP,
        auto_offset_reset="earliest",
    )

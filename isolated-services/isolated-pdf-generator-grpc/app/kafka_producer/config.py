from aiokafka import AIOKafkaProducer
from config import get_settings

settings = get_settings()


def create_producer() -> AIOKafkaProducer:
    return AIOKafkaProducer(
        bootstrap_servers=f"{settings.KAFKA_HOST}:{settings.KAFKA_PORT}"
    )

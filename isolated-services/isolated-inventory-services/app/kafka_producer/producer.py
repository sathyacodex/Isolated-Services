import logging
import json
from kafka_producer.config import KafkaProducerManager

logger = logging.getLogger(__name__)


async def cart_producer(data):
    """
    Send data to the 'cart' Kafka topic for cart creation.

    Args:
        data: Dictionary containing cart data to be processed
    """
    try:
        logger.info(f"Sending cart data to Kafka topic: account_id={data.get('account_id', 'Unknown')}")
        
        producer = await KafkaProducerManager.get_producer()
        encoded_data = json.dumps(data).encode("ascii")

        await producer.send_and_wait("cart", encoded_data)

        logger.info("Successfully sent cart data to Kafka topic")
    except Exception as e:
        logger.error(f"Error sending cart data to Kafka topic: {str(e)}")
        raise


import logging
import json
from kafka_producer.config import KafkaProducerManager
from base_logger import log_handler as logger

# logger = logging.getLogger(__name__)


async def chat_producer(data):
    """
    Send data to the 'cognito' Kafka topic for Cognito user creation.

    Args:
        data: Dictionary containing user data to be processed
    """
    try:
        logger.info(
            f"Sending data to cognito topic for user: {data.get('Trainee Contact Number', 'Unknown')}"
        )
        producer = await KafkaProducerManager.get_producer()
        encoded_data = json.dumps(data).encode("ascii")
        await producer.send_and_wait("chat", encoded_data)
        # await producer.send_and_wait("log-service", encoded_data)
        logger.info("Successfully sent data to cognito topic")
    except Exception as e:
        logger.exception(f"Error sending data to cognito topic: {str(e)}")
        raise


# async def db_producer(data):
#     """
#     Send data to the 'db' Kafka topic for database user creation.

#     Args:
#         data: Dictionary containing user data to be processed in database
#     """
#     try:
#         logger.info(
#             f"Sending data to db topic for user: {data.get('phone_number', 'Unknown')}"
#         )
#         encoded_data = json.dumps(data).encode("ascii")
#         await kafka_producer_config.send_and_wait("db", encoded_data)
#         logger.info("Successfully sent data to db topic")
#     except Exception as e:
#         logger.error(f"Error sending data to db topic: {str(e)}")
#         raise


# async def auth_id_update_producer(data):
#     """
#     Send data to the 'auth_id_update' Kafka topic for auth_id updates.

#     Args:
#         data: Dictionary containing user data with phone number and new auth_id
#     """
#     try:
#         logger.info(
#             f"Sending auth_id update for user: {data.get('phone_number', 'Unknown')}"
#         )
#         encoded_data = json.dumps(data).encode("ascii")
#         await kafka_producer_config.send_and_wait("auth_id_update", encoded_data)
#         logger.info("Successfully sent auth_id update data")
#     except Exception as e:
#         logger.error(f"Error sending auth_id update data: {str(e)}")
#         raise

# core/config.py
import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    # Service Name
    SERVICE_NAME: str = "log-service"

    # Kafka Configuration
    KAFKA_BOOTSTRAP: str = os.getenv("KAFKA_BOOTSTRAP", "kafka:9092")
    KAFKA_TOPIC: str = os.getenv("KAFKA_TOPIC", "notifications")

    # Optional: Kafka security (disabled by default)
    KAFKA_SECURITY_PROTOCOL: str = os.getenv("KAFKA_SECURITY_PROTOCOL", "PLAINTEXT")
    KAFKA_SASL_MECHANISM: str = os.getenv("KAFKA_SASL_MECHANISM", "")
    KAFKA_SASL_USERNAME: str = os.getenv("KAFKA_SASL_USERNAME", "")
    KAFKA_SASL_PASSWORD: str = os.getenv("KAFKA_SASL_PASSWORD", "")

    # gRPC Server Config
    GRPC_HOST: str = os.getenv("GRPC_HOST", "0.0.0.0")
    GRPC_PORT: int = int(os.getenv("GRPC_PORT", "50057"))

    # Email
    FROM_EMAIL: str = os.getenv("FROM_EMAIL", "harinisree.sreekabhilan@yitro.tech")
    # EMAIL_API_KEY: str = os.getenv("EMAIL_API_KEY", "")

    # SMS / AWS
    SMS_API_ID: str = os.getenv("SMS_API_ID", "b4xhhs7o2i")
    SMS_API_KEY: str = os.getenv(
        "SMS_API_KEY", "fefHCYE2BogBXw4hj2TMaWhH1AR6J32aEuE6rac9"
    )
    SMS_SENDER_ID: str = os.getenv("SMS_SENDER_ID", "JOBCONNECTZ")
    AWS_REGION: str = os.getenv("AWS_REGION", "eu-central-1")


settings = Settings()

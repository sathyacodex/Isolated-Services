import logging
from functools import lru_cache
from env_reader import env

log = logging.getLogger("uvicorn")


# ------------------------------------------------------------
# BACKWARD COMPATIBILITY LAYER
# ------------------------------------------------------------
class Settings:
    def __getattr__(self, key):
        try:
            return getattr(env, key)
        except AttributeError:
            raise AttributeError(f"Setting '{key}' not found in environment")


settings = Settings()


def get_settings():
    log.info("Loading merged environment config...")
    return settings

# ------------------------------------------------------------
# KAFKA CONFIGS
# ------------------------------------------------------------
# KAFKA_HOST = env.get("KAFKA_HOST", "kafka")
# KAFKA_PORT = env.get("KAFKA_PORT", 9092)

# PDF_REQUEST_TOPIC = env.get("PDF_REQUEST_TOPIC", "pdf.request")
# PDF_RESPONSE_TOPIC = env.get("PDF_RESPONSE_TOPIC", "pdf.response")
# PDF_CONSUMER_GROUP = env.get("PDF_CONSUMER_GROUP", "pdf-generator-group")

# ------------------------------------------------------------
# DEBUG
# ------------------------------------------------------------
if __name__ == "__main__":
    print("Config loaded successfully!")

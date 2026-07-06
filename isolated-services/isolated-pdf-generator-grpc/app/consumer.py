import os
import json
import asyncio
import logging
from aiokafka import AIOKafkaConsumer

# --- Configuration ---
KAFKA_HOST = os.getenv("KAFKA_HOST", "kafka")
KAFKA_PORT = os.getenv("KAFKA_PORT", "9092")
BOOTSTRAP_SERVERS = f"{KAFKA_HOST}:{KAFKA_PORT}"

# This must match the PDF_TOPIC in your Producer
INPUT_TOPIC = "pdf_generation_jobs" 
CONSUMER_GROUP = "pdf_generator_group"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)
logger = logging.getLogger("PDF_Consumer")

# Placeholder for your actual logic (import these from your local files)
# from pdf_generator import generate_pdf 
# from s3_uploader import upload_pdf_to_s3 

async def process_pdf_job(job_data: dict):
    """
    Parses the payload sent by KafkaProducerManager:
    {
        "job_id": "...",
        "type": "GENERATE_PDF",
        "payload": {"html": "...", "data": {...}}
    }
    """
    job_id = job_data.get("job_id")
    # Accessing nested payload as per your producer code
    inner_payload = job_data.get("payload", {})
    html_content = inner_payload.get("html")
    json_context = inner_payload.get("data")

    try:
        logger.info(f"⏳ Processing PDF Job ID: {job_id}")

        
        # 2. Upload to S3
        # pdf_url = await asyncio.to_thread(upload_pdf_to_s3, pdf_path)
        
        logger.info(f"✅ Successfully processed Job {job_id}")

    except Exception as e:
        logger.error(f"❌ Failed to process Job {job_id}: {str(e)}")

async def start_consumer():
    """Initializes and runs the Kafka Consumer loop."""
    consumer = AIOKafkaConsumer(
        INPUT_TOPIC,
        bootstrap_servers=BOOTSTRAP_SERVERS,
        group_id=CONSUMER_GROUP,
        auto_offset_reset="earliest",
        enable_auto_commit=True
    )

    await consumer.start()
    logger.info(f"🚀 Consumer connected to {BOOTSTRAP_SERVERS}")
    logger.info(f"📺 Listening for jobs on topic: {INPUT_TOPIC}")

    try:
        async for msg in consumer:
            try:
                raw_data = json.loads(msg.value.decode("utf-8"))
                await process_pdf_job(raw_data)
                
            except json.JSONDecodeError:
                logger.error("Failed to decode message JSON")
            except Exception as e:
                logger.error(f"Unexpected error during message consumption: {e}")
    finally:
        await consumer.stop()
        logger.info("🛑 Consumer stopped.")

if __name__ == "__main__":
    try:
        asyncio.run(start_consumer())
    except KeyboardInterrupt:
        pass
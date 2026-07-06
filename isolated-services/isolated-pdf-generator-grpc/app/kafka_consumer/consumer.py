import json
import logging
import base64
from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
from pdf_render import generate_pdf
from kafka_consumer.config import get_settings, create_pdf_consumer

logger = logging.getLogger(__name__)

settings = get_settings()


class PdfJobConsumer:
    def __init__(self):
        self.consumer = create_pdf_consumer()
        self.producer = AIOKafkaProducer(
            bootstrap_servers=f"{settings.KAFKA_HOST}:{settings.KAFKA_PORT}"
        )

    async def start(self):
        await self.consumer.start()
        await self.producer.start()
        logger.info("📥 Kafka PDF consumer started")

        try:
            async for msg in self.consumer:
                payload = json.loads(msg.value.decode())

                job_id = payload["job_id"]
                html = payload["html"]
                data = payload.get("data", {})

                logger.info("🛠 Generating PDF | job_id=%s", job_id)

                try:
                    pdf_bytes = await generate_pdf(html, data)

                    response_payload = {
                        "job_id": job_id,
                        "pdf_base64": base64.b64encode(pdf_bytes).decode(),
                    }

                    await self.producer.send_and_wait(
                        settings.PDF_RESPONSE_TOPIC,
                        json.dumps(response_payload).encode(),
                    )

                    logger.info("✅ PDF sent back | job_id=%s", job_id)

                except Exception:
                    logger.exception("❌ PDF generation failed")

        finally:
            await self.stop()

    async def stop(self):
        await self.consumer.stop()
        await self.producer.stop()

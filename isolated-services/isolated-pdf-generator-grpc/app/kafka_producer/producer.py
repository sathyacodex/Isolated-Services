import json
import uuid
from kafka_producer.config import create_producer
from config import get_settings

settings = get_settings()


class PdfJobProducer:
    def __init__(self):
        self.producer = None

    async def start(self):
        self.producer = create_producer()
        await self.producer.start()

    async def stop(self):
        if self.producer:
            await self.producer.stop()

    async def send_job(self, html: str, data: dict) -> str:
        job_id = str(uuid.uuid4())

        payload = {
            "job_id": job_id,
            "html": html,
            "data": data,
        }

        await self.producer.send_and_wait(
            settings.PDF_REQUEST_TOPIC,
            json.dumps(payload).encode(),
        )

        return job_id

import json
import base64
import logging
from aiokafka import AIOKafkaConsumer
from generated import pdf_pb2, pdf_pb2_grpc
from kafka_producer.producer import PdfJobProducer
from kafka_consumer.config import get_settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

settings = get_settings()


class PdfConverterServicer(pdf_pb2_grpc.PdfConverterServicer):
    def __init__(self):
        self.producer = PdfJobProducer()
        self.started = False

    async def start(self):
        if not self.started:
            await self.producer.start()
            self.started = True

    async def stop(self):
        if self.started:
            await self.producer.stop()
            self.started = False

    async def ConvertHtmlToPdf(self, request, context):
        # Ensure producer is started
        if not self.started:
            await self.start()

        html_content = request.html_content or ""
        data_dict = json.loads(request.data_json or "{}") if request.data_json else {}

        # ✅ Send job safely
        job_id = await self.producer.send_job(html_content, data_dict)

        consumer = AIOKafkaConsumer(
            settings.PDF_RESPONSE_TOPIC,
            bootstrap_servers=f"{settings.KAFKA_HOST}:{settings.KAFKA_PORT}",
            group_id=f"pdf-reply-{job_id}",
            auto_offset_reset="earliest",
        )
        await consumer.start()

        try:
            async for msg in consumer:
                response = json.loads(msg.value.decode())
                if response.get("job_id") == job_id:
                    pdf_bytes = base64.b64decode(response["pdf_base64"])
                    logger.info("✅ PDF received for job_id=%s", job_id)
                    return pdf_pb2.PdfResponse(pdf_content=pdf_bytes)
        finally:
            await consumer.stop()

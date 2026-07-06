import os
import json
import logging
from aiochclient import ChClient
from aiohttp import ClientSession
from app.models import LogBase
from typing import List
from app.schema import LogResponse

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


# ClickHouse config
CH_HOST = os.getenv("CLICKHOUSE_DB_HOST", "clickhouse")
CH_PORT = int(os.getenv("CLICKHOUSE_DB_PORT", 8123))
CH_USER = os.getenv("CLICKHOUSE_DB_USER", "log")
CH_PASSWORD = os.getenv("CLICKHOUSE_DB_PASSWORD", "123456")
CH_DATABASE = os.getenv("CLICKHOUSE_DB_DATABASE", "logs")
VALID_SEVERITIES = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


class LogStorageManager:
    def __init__(self):
        self.session: ClientSession | None = None
        self.client: ChClient | None = None

    async def init_clickhouse(self):
        self.session = ClientSession()
        self.client = ChClient(
            session=self.session,
            url=f"http://{CH_HOST}:{CH_PORT}",
            user=CH_USER,
            password=CH_PASSWORD,
            database=CH_DATABASE,
        )
        if not await self.client.is_alive():
            raise ConnectionError("ClickHouse not alive")

    async def close(self):
        if self.session and not self.session.closed:
            await self.session.close()
            logger.info("🛑 ClickHouse HTTP session closed")

    async def store_log(self, log_entry: LogBase):
        uuid_str = str(log_entry.id)
        created_at = log_entry.created_at.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        metadata_str = json.dumps(log_entry.metadata or {})

        # Use f-string to insert UUID literal
        query = f"""
        INSERT INTO logs.full_logs (id, created_at, metadata, service_name, log_type, 
        severity, message) VALUES (
            CAST('{uuid_str}' AS UUID),
            '{created_at}',
            '{metadata_str}',
            '{log_entry.service_name}',
            '{log_entry.log_type}',
            '{log_entry.severity}',
            '{log_entry.message}'
        )
        """

        await self.client.execute(query)

    async def fetch_logs(self, limit: int = 100) -> List[LogResponse]:
        """
        Fetch the latest logs from ClickHouse.
        """
        query = f"""
        SELECT id, created_at, metadata, service_name, log_type, severity, message
        FROM logs.full_logs
        ORDER BY created_at DESC
        LIMIT {limit}
        """
        rows = await self.client.fetch(query)

        logs = []
        for row in rows:
            logs.append(
                LogResponse(
                    id=row[0],
                    created_at=row[1],
                    metadata=json.loads(row[2]) if row[2] else {},
                    service_name=row[3],
                    log_type=row[4],
                    severity=row[5],
                    message=row[6],
                )
            )
        return logs

    async def update_log(self, log_id: str, fields: dict):
        if not fields:
            raise ValueError("No fields provided for update")

        update_parts = []

        for key, value in fields.items():
            if key == "metadata":
                value = json.dumps(value)
                update_parts.append(f"{key} = '{value}'")
            else:
                update_parts.append(f"{key} = '{value}'")

        update_expression = ", ".join(update_parts)

        query = f"""
        ALTER TABLE logs.full_logs
        UPDATE {update_expression}
        WHERE id = CAST('{log_id}' AS UUID)
        """

        await self.client.execute(query)
        return {"updated": True, "id": log_id}

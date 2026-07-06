import asyncio
import os
import json
import logging
from aiochclient import ChClient
from aiohttp import ClientSession, ClientTimeout
from app.models import LogBase
from typing import List
from app.schemas import LogResponse
from app.env_reader import env

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


CH_HOST = env.CLICKHOUSE_DB_HOST #clickhouse
CH_PORT = int(env.CLICKHOUSE_DB_PORT) # 8123
CH_USER = env.CLICKHOUSE_DB_USER # "log"
CH_PASSWORD = env.CLICKHOUSE_DB_PASSWORD # "123456"
CH_DATABASE = env.CLICKHOUSE_DB_DATABASE # "logs"
VALID_SEVERITIES = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


class LogStorageManager:
    def __init__(self):
        self.session: ClientSession | None = None
        self.client: ChClient | None = None

    # async def init_clickhouse(self, retries: int = 10):
    #     self.session = ClientSession()
    #     self.client = ChClient(
    #         session=self.session,
    #         url=f"http://{CH_HOST}:{CH_PORT}",
    #         user=CH_USER,
    #         password=CH_PASSWORD,
    #         database=CH_DATABASE,
    #     )
    #     for i in range(retries):
    #         try:
    #             if await self.client.is_alive():
    #                 logger.info("✅ ClickHouse is alive")
    #                 return
    #         except Exception as e:
    #             logger.warning(f"ClickHouse not reachable, retrying ({i+1}/{retries})... Exception: {e}")
    #             await asyncio.sleep(2)

    #     raise ConnectionError("ClickHouse not reachable after retries")
    async def init_clickhouse(self, retries: int = 10):
        timeout = ClientTimeout(total=5)
        self.session = ClientSession(timeout=timeout)
        self.client = ChClient(
            session=self.session,
            url=f"http://{CH_HOST}:{CH_PORT}",
            user=CH_USER,
            password=CH_PASSWORD,
            database=CH_DATABASE,
        )
        for i in range(retries):
            try:
                await self.client.fetch("SELECT 1")
                logger.info("✅ ClickHouse is alive")
                return
            except Exception as e:
                logger.warning(
                    f"ClickHouse not reachable "
                    f"(attempt {i+1}/{retries}): {e}"
                )
                await asyncio.sleep(2)
        raise ConnectionError("❌ ClickHouse not reachable after retries")

    async def close(self):
        if self.session and not self.session.closed:
            await self.session.close()
            logger.info("🛑 ClickHouse HTTP session closed")

    async def store_log(self, log_entry: LogBase):
        query = """
            INSERT INTO logs.full_logs
            (metadata, service_name, log_type, severity, message)
            SETTINGS input_format_defaults_for_omitted_fields = 1
            FORMAT JSONEachRow
        """

        row = {
            "metadata": log_entry.metadata or {},
            "service_name": log_entry.service_name,
            "log_type": log_entry.log_type,
            "severity": log_entry.severity,
            "message": log_entry.message,
        }

        await self.client.execute(query, [row])

    # async def get_total_logs(self, where_sql, parms):
    #     query = "SELECT count() FROM logs.full_logs "+ where_sql
    #     rows = await self.client.fetch(query, parms)
    #     return rows[0][0]

    # async def fetch_logs(self, limit: int = 1, offset: int = 20, where_sql = None, parms = None):
    #     """
    #     Fetch the latest logs from ClickHouse.
    #     """
    #     query = f"""
    #     SELECT id, created_at, toJSONString(metadata) AS metadata, service_name, log_type, severity, message
    #     FROM logs.full_logs {where_sql}
    #     ORDER BY created_at DESC
    #     LIMIT {limit} OFFSET {offset}
    #     """
    #     rows = await self.client.fetch(query, parms)
        
    #     logs = []
    #     for row in rows:
    #         logs.append(
    #             LogResponse(
    #                 id=str(row[0]),
    #                 created_at=str(row[1]),
    #                 metadata=json.loads(row[2]) if row[2] else {},
    #                 service_name=row[3],
    #                 log_type=row[4],
    #                 severity=row[5],
    #                 message=row[6],
    #             )
    #         )
    #     return logs

    async def get_total_logs(self, where_sql=""):
        query = f"SELECT count() FROM logs.full_logs {where_sql}"
        rows = await self.client.fetch(query)
        return rows[0][0]

    async def fetch_logs(self, limit=20, offset=0, where_sql=""):
        query = f"""
        SELECT
            id,
            created_at,
            updated_at,
            toJSONString(metadata) AS metadata,
            service_name,
            log_type,
            severity,
            message
        FROM logs.full_logs
        {where_sql}
        ORDER BY created_at DESC
        LIMIT {limit} OFFSET {offset}
        """

        rows = await self.client.fetch(query)

        logs = []
        for row in rows:
            logs.append(
                LogResponse(
                    id=str(row[0]),
                    created_at=str(row[1]),
                    updated_at=str(row[2]),
                    metadata=json.loads(row[3]) if row[3] else {},
                    service_name=row[4],
                    log_type=row[5],
                    severity=row[6],
                    message=row[7],
                )
            )
        return logs


    async def update_log(self, log_id: str, fields: dict):
        if not fields:
            raise ValueError("No fields provided for update")

        update_parts = []

        for key, value in fields.items():
            if key in ("created_at", "updated_at"):
                continue

            # if key == "metadata":
            #     # Convert dict → ClickHouse map syntax
            #     map_items = ", ".join(
            #         f"'{k}', '{v}'" for k, v in value.items()
            #     )
            #     update_parts.append(f"{key} = map({map_items})")
            if key == "metadata":
                map_items = ", ".join(
                    f"'{k}', '{v}'" for k, v in value.items()
                )

                # 🔥 merge instead of replace
                update_parts.append(
                    f"metadata = mapConcat(metadata, map({map_items}))"
                )
            else:
                update_parts.append(f"{key} = '{value}'")
        
        update_parts.append("updated_at = now64(3)")

        update_expression = ", ".join(update_parts)

        query = f"""
        ALTER TABLE logs.full_logs
        UPDATE {update_expression}
        WHERE id = CAST('{log_id}' AS UUID)
        """
        await self.client.execute(query)
        return {"updated": True, "id": log_id}
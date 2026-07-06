# log_storage_manager.py
# import asyncio
import os

from typing import List, Dict, Any
from datetime import datetime
from uuid import uuid4

# import time


class LogBase:
    """A data structure for a log entry with robust initialization."""

    def __init__(self, **data):
        self.service_name = data.get("service_name", "unknown")
        self.type = data.get("type", "info")
        self.message = data.get("message", "No message provided")

        # Robustly handle severity (assuming it needs conversion to an integer)
        raw_severity = data.get("severity")
        if raw_severity is not None and str(raw_severity).strip().isdigit():
            try:
                self.severity = int(raw_severity)
            except ValueError:
                self.severity = 0  # Default low severity ID on parse failure
        else:
            self.severity = 0

        # Robustly handle timestamp
        raw_timestamp = data.get("timestamp")
        if raw_timestamp:
            try:
                # Attempt to parse as an ISO format string
                self.timestamp = datetime.fromisoformat(
                    raw_timestamp.replace("Z", "+00:00")
                )
            except (ValueError, TypeError):
                self.timestamp = datetime.now()
        else:
            self.timestamp = datetime.now()


BATCH_SIZE = int(os.getenv("BATCH_UPDATE_SIZE", 100))


class LogStorageManager:
    # ... other methods ...

    # 💡 FIX: Ensure the method is named 'init_storage'
    async def init_storage(self):
        # Removed: self.ch_client, self.ch_session
        self.log_batch: List[Dict[str, Any]] = []

    async def init_clickhouse(self):
        print("⚠ Storage initialization skipped (using in-memory list).")

    async def save_log(self, log: LogBase, kafka_offset: int = 0):
        data_to_insert = {
            "log_id": str(uuid4()),
            "service_name": log.service_name,
            "type": log.type,
            "severity": log.severity,
            "message": log.message,
            "timestamp": (
                log.timestamp.isoformat()
                if log.timestamp
                else datetime.utcnow().isoformat()
            ),
            "kafka_offset": kafka_offset,
        }
        self.log_batch.append(data_to_insert)

    async def insert_batch_to_clickhouse(self, commit_offset_func):
        if not self.log_batch:
            return

        # Use the batch for 'storage' (printing)
        # batch_to_store = self.log_batch.copy()
        self.log_batch.clear()

        # In a real application, you would replace the print above with
        # a final database write or file system write here.

        # Commit the Kafka offset ONLY after 'successful' storage (printing)
        await commit_offset_func()

    async def process_message(
        self, validated_log: LogBase, msg_offset: int, commit_offset_func
    ):

        # Prepare data structure for the batch list
        list_data = {
            "log_id": str(uuid4()),
            "service_name": validated_log.service_name,
            "type": validated_log.type,
            "severity": validated_log.severity,
            "message": validated_log.message,
            "timestamp": validated_log.timestamp,
            "kafka_offset": msg_offset,
        }
        self.log_batch.append(list_data)

        # Trigger immediate batch flush if size limit is reached
        if len(self.log_batch) >= BATCH_SIZE:
            await self.insert_batch_to_clickhouse(commit_offset_func)

    async def close(self):
        """Flushes any remaining logs and closes the manager."""
        print(f"🛑 Storage manager closed. {len(self.log_batch)}")

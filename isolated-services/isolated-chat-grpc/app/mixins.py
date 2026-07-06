import os
import traceback
from redis.asyncio import Redis, RedisCluster
from redis.cluster import ClusterNode
from env_reader import env
from base_logger import log_handler as logger

class RedisMixin:
    async def connect_redis_cluster(self, nodes: str, password: str = None):
        """Connect to Redis Cluster (async version)."""
        for h in nodes.split(","):
            host, port = h.split(":")
            try:
                client = RedisCluster(
                    host=host.strip(),
                    port=int(port.strip()),
                    decode_responses=True,
                    password=password,
                    # skip_full_coverage_check=True,
                )
                pong = await client.ping()
                if pong:
                    print(f"✅ Connected successfully to Redis Cluster via {host}:{port}")
                    return client
            except Exception as e:
                traceback.print_exc()
                logger.exception(f"⚠️ Failed to connect via {host}:{port} - {e}")
        raise Exception("❌ All Redis cluster nodes unreachable")
    
    async def get_redis_client(self):
        if env.ENVIRONMENT != "production":
                redis_client = Redis(
                    host=env.REDIS_HOST,
                    port=env.REDIS_PORT,
                    decode_responses=True,
                    password=env.REDIS_PASSWORD,
                )
        else:
            redis_client = await self.connect_redis_cluster(
                env.REDIS_STARTUP_NODES, env.REDIS_PASSWORD
            )
        return redis_client

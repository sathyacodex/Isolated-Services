import os
from redis.asyncio import Redis, RedisCluster
from app.env_reader import env


REDIS_HOST = env.REDIS_HOST
REDIS_PORT = env.REDIS_PORT
ENVIRONMENT = env.ENVIRONMENT
REDIS_PASSWORD = env.REDIS_PASSWORD
REDIS_STARTUP_NODES = env.REDIS_STARTUP_NODES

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
                print(f"⚠️ Failed to connect via {host}:{port} - {e}")
        raise Exception("❌ All Redis cluster nodes unreachable")
    
    async def get_redis_client(self):
        if ENVIRONMENT != "production":
                redis_client = Redis(
                    host=REDIS_HOST,
                    port=REDIS_PORT,
                    decode_responses=True,
                    password=REDIS_PASSWORD,
                )
        else:
            redis_client = await self.connect_redis_cluster(self,
                REDIS_STARTUP_NODES, REDIS_PASSWORD
            )
        return redis_client
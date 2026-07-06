from neo4j import AsyncGraphDatabase, AsyncDriver
from typing import Optional
from contextlib import asynccontextmanager
import asyncio
from app.config import get_settings

settings = get_settings()

class Neo4jConnection:
    def __init__(self):
        self.driver: Optional[AsyncDriver] = None
        self._lock = asyncio.Lock()
    
    async def initialize(self):
        """Initialize the database connection"""
        async with self._lock:
            if not self.driver:
                self.driver = AsyncGraphDatabase.driver(
                    settings.NEO4J_URI,
                    auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD)
                )
                # Verify connection
                await self.driver.verify_connectivity()
                
                # Initialize constraints and indexes
                await self._init_constraints()
    
    async def _init_constraints(self):
        """Create necessary constraints and indexes"""
        constraints = [
            "CREATE CONSTRAINT IF NOT EXISTS FOR (r:Relationship) REQUIRE r.id IS UNIQUE",
            "CREATE INDEX IF NOT EXISTS FOR (r:Relationship) ON (r.source_id)",
            "CREATE INDEX IF NOT EXISTS FOR (r:Relationship) ON (r.target_id)",
            "CREATE INDEX IF NOT EXISTS FOR (r:Relationship) ON (r.relationship_type)",
            "CREATE INDEX IF NOT EXISTS FOR (r:Relationship) ON (r.created_at)",
            "CREATE INDEX IF NOT EXISTS FOR (r:Relationship) ON (r.lock_status)",
            "CREATE INDEX IF NOT EXISTS FOR (r:Relationship) ON (r.source_id, r.relationship_type)",
            "CREATE INDEX IF NOT EXISTS FOR (r:Relationship) ON (r.target_id, r.relationship_type)",
        ]
        
        async with self.driver.session() as session:
            for constraint in constraints:
                await session.run(constraint)
    
    @asynccontextmanager
    async def session(self):
        """Get a database session"""
        if not self.driver:
            await self.initialize()
        
        async with self.driver.session() as session:
            yield session
    
    async def close(self):
        """Close the database connection"""
        if self.driver:
            await self.driver.close()
            self.driver = None

# Global database instance
db = Neo4jConnection()

async def get_db() -> Neo4jConnection:
    """Dependency to get database connection"""
    if not db.driver:
        await db.initialize()
    return db
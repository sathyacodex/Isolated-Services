from pydantic_settings import BaseSettings
from typing import List, Optional, Set
from functools import lru_cache
import re
from env_reader import env

class Settings(BaseSettings):
    # Neo4j
    NEO4J_URI: str = env.NEO4J_URI
    NEO4J_USER: str = env.NEO4J_USER
    NEO4J_PASSWORD: str = env.NEO4J_PASSWORD

    # Service
    SERVICE_NAME: str = env.SERVICE_NAME
    ENVIRONMENT: str = env.ENVIRONMENT
    DEBUG: bool = env.DEBUG
    
    # gRPC
    GRPC_PORT: int = env.GRPC_PORT
    GRPC_MAX_WORKERS: int = env.GRPC_MAX_WORKERS
    
    # Relationship Locks
    LOCKED_RELATIONSHIPS: str = env.LOCKED_RELATIONSHIPS  # Comma-separated list
    LOCKED_RELATIONSHIP_PATTERNS: str = env.LOCKED_RELATIONSHIP_PATTERNS  # Comma-separated patterns with *
    
    # Admin
    ADMIN_KEY: str = env.ADMIN_KEY
    
    @property
    def locked_relationships_set(self) -> Set[str]:
        """Get set of locked relationship types"""
        if not self.LOCKED_RELATIONSHIPS:
            return set()
        return {r.strip().upper() for r in self.LOCKED_RELATIONSHIPS.split(",") if r.strip()}
    
    def is_relationship_locked(self, relationship_type: str) -> bool:
        """Check if a relationship type is locked (exact match or pattern match)"""
        rel_type = relationship_type.upper()
        
        # Check exact matches
        if rel_type in self.locked_relationships_set:
            return True
        
        # Check patterns
        if self.LOCKED_RELATIONSHIP_PATTERNS:
            patterns = [p.strip() for p in self.LOCKED_RELATIONSHIP_PATTERNS.split(",")]
            for pattern in patterns:
                if pattern:
                    # Convert glob pattern to regex
                    regex_pattern = pattern.replace("*", ".*").upper()
                    if re.match(f"^{regex_pattern}$", rel_type):
                        return True
        
        return False

@lru_cache()
def get_settings():
    return Settings()
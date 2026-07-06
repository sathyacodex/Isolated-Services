from pydantic import BaseModel, Field, model_validator
from typing import Optional, Dict, Any, List
import json


class Node(BaseModel):
    """Represents a node in the graph"""

    id: str
    type: str
    labels: List[str] = Field(default_factory=list)
    properties: Dict[str, Any] = Field(default_factory=dict)
    created_at: Optional[int] = None
    updated_at: Optional[int] = None


class RelationshipBase(BaseModel):
    source_id: str
    source_type: str
    target_id: str
    target_type: str
    relationship_type: str
    metadata: Optional[Dict[str, Any]] = Field(
        default_factory=dict
    )  # Changed to Any for nested dicts
    strength: Optional[int] = Field(default=50, ge=0, le=100)

    # These are for convenience - they'll be merged into metadata
    source_metadata: Optional[Dict[str, Any]] = None
    target_metadata: Optional[Dict[str, Any]] = None


class RelationshipCreate(RelationshipBase):
    pass


class RelationshipUpdate(BaseModel):
    metadata: Optional[Dict[str, Any]] = None
    source_metadata: Optional[Dict[str, Any]] = None
    target_metadata: Optional[Dict[str, Any]] = None
    strength: Optional[int] = Field(None, ge=0, le=100)


class Relationship(RelationshipBase):
    id: str
    created_at: int
    updated_at: int
    lock_status: str = "UNLOCKED"

    class Config:
        from_attributes = True


class RelationshipWithNodes(BaseModel):
    """Relationship including source and target nodes"""

    relationship: Relationship
    source: Node
    target: Node


class GraphData(BaseModel):
    """Graph data formatted for visualization"""

    nodes: List[Dict[str, Any]]
    links: List[Dict[str, Any]]

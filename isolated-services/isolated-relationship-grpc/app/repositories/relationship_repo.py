from typing import List, Optional, Dict, Any, Tuple
from datetime import datetime
import uuid
from neo4j import AsyncSession, Record
from app.schemas import Relationship, RelationshipCreate, RelationshipUpdate, Node
from app.config import get_settings
import json
import logging
import os

logger = logging.getLogger(__name__)
settings = get_settings()


class RelationshipRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, relationship: RelationshipCreate) -> Relationship:
        """
        Create source node, target node with their metadata, and relationship between them
        Supports source_metadata and target_metadata without APOC
        """
        logger.info(f"Creating relationship: {relationship}")

        # Check if relationship already exists (for locking)
        if settings.is_relationship_locked(relationship.relationship_type):
            existing = await self.find_exact(
                relationship.source_id,
                relationship.source_type,
                relationship.target_id,
                relationship.target_type,
                relationship.relationship_type,
            )
            if existing:
                raise ValueError(
                    f"Relationship of type {relationship.relationship_type} is locked and cannot be duplicated"
                )

        rel_id = str(uuid.uuid4())
        now = int(datetime.utcnow().timestamp())

        # Separate metadata for relationship, source, and target
        relationship_metadata = relationship.metadata or {}

        # Extract source metadata and target metadata from special keys
        source_metadata = {}
        target_metadata = {}

        # Also check if they were passed as direct attributes (for backward compatibility)
        if hasattr(relationship, "source_metadata") and relationship.source_metadata:
            source_metadata = relationship.source_metadata

        if hasattr(relationship, "target_metadata") and relationship.target_metadata:
            target_metadata = relationship.target_metadata

        # CRITICAL FIX: Convert all metadata to JSON strings for Neo4j storage
        # Neo4j cannot store dicts directly - they must be strings
        class CustomJSONEncoder(json.JSONEncoder):
            def default(self, obj):
                try:
                    return super().default(obj)
                except TypeError:
                    return str(obj)

        # Convert each metadata dict to JSON string
        source_metadata_json = (
            json.dumps(source_metadata, cls=CustomJSONEncoder)
            if source_metadata
            else "{}"
        )
        target_metadata_json = (
            json.dumps(target_metadata, cls=CustomJSONEncoder)
            if target_metadata
            else "{}"
        )
        relationship_metadata_json = (
            json.dumps(relationship_metadata, cls=CustomJSONEncoder)
            if relationship_metadata
            else "{}"
        )

        lock_status = (
            "LOCKED"
            if settings.is_relationship_locked(relationship.relationship_type)
            else "UNLOCKED"
        )

        # Get capitalized labels for nodes - use string formatting for labels only
        source_label = relationship.source_type.capitalize()
        target_label = relationship.target_type.capitalize()
        rel_type = relationship.relationship_type.upper()

        # Create source node, target node, and relationship in one query
        # Use string formatting ONLY for labels (they can't be parameters in Neo4j)
        query = f"""
        // Create or merge source node
        MERGE (source {{id: $source_id}})
        SET source:{source_label},
            source.type = $source_type,
            source.created_at = $now,
            source.updated_at = $now,
            source.metadata = $source_metadata,
            source.last_seen = $now
        
        // Create or merge target node
        MERGE (target {{id: $target_id}})
        SET target:{target_label},
            target.type = $target_type,
            target.created_at = $now,
            target.updated_at = $now,
            target.metadata = $target_metadata,
            target.last_seen = $now
        
        // Create relationship between them
        CREATE (source)-[r:{rel_type} {{
            id: $rel_id,
            relationship_type: $relationship_type,
            metadata: $relationship_metadata,
            strength: $strength,
            created_at: $now,
            updated_at: $now,
            lock_status: $lock_status
        }}]->(target)
        
        // Return everything
        RETURN r.id as rel_id, r.relationship_type as rel_type, r.metadata as rel_metadata, 
               r.strength as rel_strength, r.created_at as rel_created_at, r.updated_at as rel_updated_at, 
               r.lock_status as rel_lock_status, r.source_id as rel_source_id, r.source_type as rel_source_type,
               r.target_id as rel_target_id, r.target_type as rel_target_type,
               source, target
        """

        logger.info(
            f"Executing query with params: source_id={relationship.source_id}, target_id={relationship.target_id}"
        )

        try:
            result = await self.session.run(
                query,
                source_id=relationship.source_id,
                source_type=relationship.source_type,
                source_metadata=source_metadata_json,
                target_id=relationship.target_id,
                target_type=relationship.target_type,
                target_metadata=target_metadata_json,
                rel_id=rel_id,
                relationship_type=relationship.relationship_type.upper(),
                relationship_metadata=relationship_metadata_json,
                strength=relationship.strength or 50,
                now=now,
                lock_status=lock_status,
            )

            record = await result.single()

            if record:
                # Reconstruct relationship properties from flattened query result
                relationship_data = {
                    "id": record.get("rel_id"),
                    "relationship_type": record.get("rel_type"),
                    "metadata": record.get("rel_metadata"),
                    "strength": record.get("rel_strength", 50),
                    "created_at": record.get("rel_created_at"),
                    "updated_at": record.get("rel_updated_at"),
                    "lock_status": record.get("rel_lock_status", "UNLOCKED"),
                    "source_id": record.get("rel_source_id"),
                    "source_type": record.get("rel_source_type"),
                    "target_id": record.get("rel_target_id"),
                    "target_type": record.get("rel_target_type"),
                }
                source_node = record["source"]
                target_node = record["target"]

                logger.info(f"✅ Created relationship: {relationship_data['id']}")
                logger.info(
                    f"✅ Source node: {source_node['id']} ({source_node['type']})"
                )
                logger.info(
                    f"✅ Target node: {target_node['id']} ({target_node['type']})"
                )

                return self._record_to_model(relationship_data, source_node, target_node)
            else:
                logger.error("No record returned from query")
                raise Exception("Failed to create relationship - no record returned")

        except Exception as e:
            logger.error(f"Database error in create: {e}", exc_info=True)
            raise

    async def get(self, id: str) -> Optional[Relationship]:
        """Get relationship by ID with its nodes"""
        query = """
        MATCH (source)-[r]->(target)
        WHERE r.id = $id
        RETURN r.id as rel_id, r.relationship_type as rel_type, r.metadata as rel_metadata, 
               r.strength as rel_strength, r.created_at as rel_created_at, r.updated_at as rel_updated_at, 
               r.lock_status as rel_lock_status, r.source_id as rel_source_id, r.source_type as rel_source_type,
               r.target_id as rel_target_id, r.target_type as rel_target_type,
               source, target
        """
        result = await self.session.run(query, id=id)
        record = await result.single()

        if record:
            logger.info(
                f"Found relationship {id} between {record['source']['id']} and {record['target']['id']}"
            )
            # Reconstruct relationship properties from flattened query result
            rel_props = {
                "id": record.get("rel_id"),
                "relationship_type": record.get("rel_type"),
                "metadata": record.get("rel_metadata"),
                "strength": record.get("rel_strength", 50),
                "created_at": record.get("rel_created_at"),
                "updated_at": record.get("rel_updated_at"),
                "lock_status": record.get("rel_lock_status", "UNLOCKED"),
                "source_id": record.get("rel_source_id"),
                "source_type": record.get("rel_source_type"),
                "target_id": record.get("rel_target_id"),
                "target_type": record.get("rel_target_type"),
            }
            return self._record_to_model(rel_props, record["source"], record["target"])

        logger.warning(f"Relationship {id} not found")
        return None

    async def get_with_nodes(self, id: str) -> Optional[Dict[str, Any]]:
        """Get relationship with both nodes"""
        query = """
        MATCH (source)-[r]->(target)
        WHERE r.id = $id
        RETURN r.id as rel_id, r.relationship_type as rel_type, r.metadata as rel_metadata, 
               r.strength as rel_strength, r.created_at as rel_created_at, r.updated_at as rel_updated_at, 
               r.lock_status as rel_lock_status, r.source_id as rel_source_id, r.source_type as rel_source_type,
               r.target_id as rel_target_id, r.target_type as rel_target_type,
               source, target
        """
        result = await self.session.run(query, id=id)
        record = await result.single()

        if record:
            # Reconstruct relationship properties from flattened query result
            rel_props = {
                "id": record.get("rel_id"),
                "relationship_type": record.get("rel_type"),
                "metadata": record.get("rel_metadata"),
                "strength": record.get("rel_strength", 50),
                "created_at": record.get("rel_created_at"),
                "updated_at": record.get("rel_updated_at"),
                "lock_status": record.get("rel_lock_status", "UNLOCKED"),
                "source_id": record.get("rel_source_id"),
                "source_type": record.get("rel_source_type"),
                "target_id": record.get("rel_target_id"),
                "target_type": record.get("rel_target_type"),
            }
            return {
                "relationship": self._record_to_model(rel_props, record["source"], record["target"]),
                "source": self._node_to_dict(record["source"]),
                "target": self._node_to_dict(record["target"]),
            }
        return None

    async def update(
        self, id: str, update: RelationshipUpdate
    ) -> Optional[Relationship]:
        """Update relationship and optionally update source/target node metadata"""
        # Check if relationship is locked
        rel = await self.get(id)
        if not rel:
            return None

        if rel.lock_status == "LOCKED":
            raise ValueError(f"Relationship {id} is locked and cannot be updated")

        updates = []
        params = {"id": id}

        # Handle relationship metadata updates
        if update.metadata is not None:
            metadata = json.dumps(update.metadata, default=str)
            updates.append("r.metadata = $metadata")
            params["metadata"] = metadata
            updates.append("r.updated_at = $now")

        # Handle source node metadata updates
        if update.source_metadata is not None:
            source_metadata_json = json.dumps(
                update.source_metadata, default=str
            )
            updates.append("source.metadata = $source_metadata")
            params["source_metadata"] = source_metadata_json
            updates.append("source.updated_at = $now")

        # Handle target node metadata updates
        if update.target_metadata is not None:
            target_metadata_json = json.dumps(
                update.target_metadata, default=str
            )
            updates.append("target.metadata = $target_metadata")
            params["target_metadata"] = target_metadata_json
            updates.append("target.updated_at = $now")

        if update.strength is not None:
            updates.append("r.strength = $strength")
            params["strength"] = update.strength

        now = int(datetime.utcnow().timestamp())
        params["now"] = now

        if not updates:
            return await self.get(id)

        query = f"""
        MATCH (source)-[r]->(target)
        WHERE r.id = $id
        SET {', '.join(updates)}
        RETURN r.id as rel_id, r.relationship_type as rel_type, r.metadata as rel_metadata, 
               r.strength as rel_strength, r.created_at as rel_created_at, r.updated_at as rel_updated_at, 
               r.lock_status as rel_lock_status, r.source_id as rel_source_id, r.source_type as rel_source_type,
               r.target_id as rel_target_id, r.target_type as rel_target_type,
               source, target
        """

        result = await self.session.run(query, **params)
        record = await result.single()
        if not record:
            return None
        
        # Reconstruct relationship properties from flattened query result
        rel_props = {
            "id": record.get("rel_id"),
            "relationship_type": record.get("rel_type"),
            "metadata": record.get("rel_metadata"),
            "strength": record.get("rel_strength", 50),
            "created_at": record.get("rel_created_at"),
            "updated_at": record.get("rel_updated_at"),
            "lock_status": record.get("rel_lock_status", "UNLOCKED"),
            "source_id": record.get("rel_source_id"),
            "source_type": record.get("rel_source_type"),
            "target_id": record.get("rel_target_id"),
            "target_type": record.get("rel_target_type"),
        }
        return self._record_to_model(rel_props, record["source"], record["target"])


    async def delete(self, id: str, force: bool = False) -> bool:
        """Delete relationship only (keeps nodes)"""
        # Check if relationship is locked
        if not force:
            rel = await self.get(id)
            if rel and rel.lock_status == "LOCKED":
                raise ValueError(f"Relationship {id} is locked and cannot be deleted")

        query = """
        MATCH (source)-[r]->(target)
        WHERE r.id = $id
        DELETE r
        RETURN count(r) as deleted
        """
        result = await self.session.run(query, id=id)
        record = await result.single()
        return record["deleted"] > 0

    async def delete_with_nodes(self, id: str, force: bool = False) -> bool:
        """Delete relationship and both nodes (use with caution)"""
        if not force:
            rel = await self.get(id)
            if rel and rel.lock_status == "LOCKED":
                raise ValueError(f"Relationship {id} is locked and cannot be deleted")

        query = """
        MATCH (source)-[r]->(target)
        WHERE r.id = $id
        DETACH DELETE source, target, r
        RETURN count(r) as deleted
        """
        result = await self.session.run(query, id=id)
        record = await result.single()
        return record["deleted"] > 0

    async def find_exact(
        self,
        source_id: str,
        source_type: str,
        target_id: str,
        target_type: str,
        relationship_type: str,
    ) -> Optional[Relationship]:
        """Find exact relationship match"""
        query = """
        MATCH (source {id: $source_id})-[r]->(target {id: $target_id})
        WHERE source.type = $source_type 
        AND target.type = $target_type
        AND r.relationship_type = $relationship_type
        RETURN r.id as rel_id, r.relationship_type as rel_type, r.metadata as rel_metadata, 
               r.strength as rel_strength, r.created_at as rel_created_at, r.updated_at as rel_updated_at, 
               r.lock_status as rel_lock_status, r.source_id as rel_source_id, r.source_type as rel_source_type,
               r.target_id as rel_target_id, r.target_type as rel_target_type,
               source, target
        """

        result = await self.session.run(
            query,
            source_id=source_id,
            source_type=source_type,
            target_id=target_id,
            target_type=target_type,
            relationship_type=relationship_type.upper(),
        )

        record = await result.single()
        if not record:
            return None
        
        # Reconstruct relationship properties from flattened query result
        rel_props = {
            "id": record.get("rel_id"),
            "relationship_type": record.get("rel_type"),
            "metadata": record.get("rel_metadata"),
            "strength": record.get("rel_strength", 50),
            "created_at": record.get("rel_created_at"),
            "updated_at": record.get("rel_updated_at"),
            "lock_status": record.get("rel_lock_status", "UNLOCKED"),
            "source_id": record.get("rel_source_id"),
            "source_type": record.get("rel_source_type"),
            "target_id": record.get("rel_target_id"),
            "target_type": record.get("rel_target_type"),
        }
        return self._record_to_model(rel_props, record["source"], record["target"])

    async def find_relationships(
        self,
        source_id: Optional[str] = None,
        source_type: Optional[str] = None,
        target_id: Optional[str] = None,
        target_type: Optional[str] = None,
        relationship_type: Optional[str] = None,
        metadata_filters: Optional[Dict[str, str]] = None,
        limit: int = 100,
        offset: int = 0,
        min_strength: Optional[int] = None,
        max_strength: Optional[int] = None,
        lock_status: Optional[str] = None,
    ) -> Tuple[List[Relationship], int]:
        """Find relationships with filters"""
        conditions = []
        params = {"limit": limit, "offset": offset}

        if source_id:
            conditions.append("source.id = $source_id")
            params["source_id"] = source_id
        if source_type:
            conditions.append("source.type = $source_type")
            params["source_type"] = source_type
        if target_id:
            conditions.append("target.id = $target_id")
            params["target_id"] = target_id
        if target_type:
            conditions.append("target.type = $target_type")
            params["target_type"] = target_type
        if relationship_type:
            conditions.append("r.relationship_type = $relationship_type")
            params["relationship_type"] = relationship_type.upper()
        if min_strength is not None:
            conditions.append("r.strength >= $min_strength")
            params["min_strength"] = min_strength
        if max_strength is not None:
            conditions.append("r.strength <= $max_strength")
            params["max_strength"] = max_strength
        if lock_status:
            conditions.append("r.lock_status = $lock_status")
            params["lock_status"] = lock_status
        
        if metadata_filters:
            for idx, (key, value) in enumerate(metadata_filters.items()):
                # encode the value so that strings are quoted and other types are
                # correctly represented
                encoded_val = json.dumps(value)
                pattern = f'"{key}": {encoded_val}'
                param_name = f"meta_pattern_{idx}"
                conditions.append(f"r.metadata CONTAINS ${param_name}")
                params[param_name] = pattern
        where_clause = "WHERE " + " AND ".join(conditions) if conditions else ""

        # Count query
        count_query = f"""
        MATCH (source)-[r]->(target)
        {where_clause}
        RETURN count(r) as total
        """
        count_result = await self.session.run(count_query, **params)
        count_record = await count_result.single()
        total = count_record["total"] if count_record else 0

        # Data query
        query = f"""
        MATCH (source)-[r]->(target)
        {where_clause}
        RETURN r.id as rel_id, r.relationship_type as rel_type, r.metadata as rel_metadata, 
               r.strength as rel_strength, r.created_at as rel_created_at, r.updated_at as rel_updated_at, 
               r.lock_status as rel_lock_status, r.source_id as rel_source_id, r.source_type as rel_source_type,
               r.target_id as rel_target_id, r.target_type as rel_target_type,
               source, target
        ORDER BY r.created_at DESC
        SKIP $offset
        LIMIT $limit
        """
        result = await self.session.run(query, **params)
        records = await result.data()

        relationships = []
        for record in records:
            # Reconstruct relationship properties from flattened query result
            rel_props = {
                "id": record.get("rel_id"),
                "relationship_type": record.get("rel_type"),
                "metadata": record.get("rel_metadata"),
                "strength": record.get("rel_strength", 50),
                "created_at": record.get("rel_created_at"),
                "updated_at": record.get("rel_updated_at"),
                "lock_status": record.get("rel_lock_status", "UNLOCKED"),
                "source_id": record.get("rel_source_id"),
                "source_type": record.get("rel_source_type"),
                "target_id": record.get("rel_target_id"),
                "target_type": record.get("rel_target_type"),
            }
            relationships.append(self._record_to_model(rel_props, record["source"], record["target"]))
        return relationships, total

    async def get_node(self, node_id: str, node_type: str) -> Optional[Dict]:
        """Get a node by ID and type"""
        query = """
        MATCH (n {id: $node_id})
        WHERE n.type = $node_type
        RETURN n
        """
        result = await self.session.run(query, node_id=node_id, node_type=node_type)
        record = await result.single()
        return self._node_to_dict(record["n"]) if record else None

    async def get_node_relationships(
        self,
        node_id: str,
        node_type: str,
        direction: str = "BOTH",
        relationship_types: Optional[List[str]] = None,
        depth: int = 1,
    ) -> Dict[str, Any]:
        """Get all relationships for a node with optional traversal depth"""
        rel_filter = ""
        if relationship_types:
            types = "|".join(relationship_types)
            rel_filter = f":{types}"

        if depth == 1:
            # Direct relationships only
            query = f"""
            MATCH (n {{id: $node_id, type: $node_type}})
            OPTIONAL MATCH (n)-[r{rel_filter}]->(outgoing)
            OPTIONAL MATCH (incoming)-[r2{rel_filter}]->(n)
            RETURN n, 
                   collect(DISTINCT {{relationship: r, node: outgoing}}) as outgoing_rels,
                   collect(DISTINCT {{relationship: r2, node: incoming}}) as incoming_rels
            """
        else:
            # Traverse up to depth
            query = f"""
            MATCH (n {{id: $node_id, type: $node_type}})
            OPTIONAL MATCH path = (n)-[r{rel_filter}*1..{depth}]-(connected)
            RETURN n, path
            """

        result = await self.session.run(query, node_id=node_id, node_type=node_type)

        record = await result.single()
        if not record:
            return {"node": None, "relationships": []}

        return self._format_node_relationships(record)

    async def find_path(
        self,
        source_id: str,
        source_type: str,
        target_id: str,
        target_type: str,
        relationship_types: Optional[List[str]] = None,
        max_depth: int = 5,
        direction: str = "BOTH",
    ) -> Optional[Dict]:
        """Find path between two entities"""
        where_clause = ""
        if relationship_types:
            types_list = [f"'{t}'" for t in relationship_types]
            where_clause = f"WHERE ALL(r IN relationships(path) WHERE type(r) IN [{', '.join(types_list)}])"

        query = f"""
        MATCH path = (source {{id: $source_id, type: $source_type}})
                  -[*1..{max_depth}]-
                  (target {{id: $target_id, type: $target_type}})
        {where_clause}
        RETURN path
        LIMIT 1
        """

        result = await self.session.run(
            query,
            source_id=source_id,
            source_type=source_type,
            target_id=target_id,
            target_type=target_type,
        )

        record = await result.single()
        return self._path_to_dict(record["path"]) if record else None

    async def find_shortest_path(
        self,
        source_id: str,
        source_type: str,
        target_id: str,
        target_type: str,
        relationship_types: Optional[List[str]] = None,
        max_depth: int = 5,
        algorithm: str = "BFS",
    ) -> Optional[Dict]:
        """Find shortest path using BFS or Dijkstra"""
        where_clause = ""
        if relationship_types:
            types_list = [f"'{t}'" for t in relationship_types]
            where_clause = f"WHERE ALL(r IN relationships(path) WHERE type(r) IN [{', '.join(types_list)}])"

        if algorithm == "DIJKSTRA":
            query = f"""
            MATCH path = shortestPath(
                (source {{id: $source_id, type: $source_type}})
                -[*]-
                (target {{id: $target_id, type: $target_type}})
            )
            {where_clause}
            RETURN path, reduce(weight = 0, r IN relationships(path) | weight + r.strength) as total_weight
            """
        else:
            query = f"""
            MATCH path = shortestPath(
                (source {{id: $source_id, type: $source_type}})
                -[*..{max_depth}]-
                (target {{id: $target_id, type: $target_type}})
            )
            {where_clause}
            RETURN path
            """

        result = await self.session.run(
            query,
            source_id=source_id,
            source_type=source_type,
            target_id=target_id,
            target_type=target_type,
        )

        record = await result.single()
        if not record:
            return None

        path = self._path_to_dict(record["path"])
        if algorithm == "DIJKSTRA":
            path["total_weight"] = record.get("total_weight", 0)

        return path

    async def find_all_paths(
        self,
        source_id: str,
        source_type: str,
        target_id: str,
        target_type: str,
        relationship_types: Optional[List[str]] = None,
        max_depth: int = 5,
        limit: int = 10,
    ) -> List[Dict]:
        """Find all paths between two entities"""
        where_clause = ""
        if relationship_types:
            types_list = [f"'{t}'" for t in relationship_types]
            where_clause = f"WHERE ALL(r IN relationships(path) WHERE type(r) IN [{', '.join(types_list)}])"

        query = f"""
        MATCH path = (source {{id: $source_id, type: $source_type}})
                  -[*1..{max_depth}]-
                  (target {{id: $target_id, type: $target_type}})
        {where_clause}
        RETURN path
        LIMIT $limit
        """

        result = await self.session.run(
            query,
            source_id=source_id,
            source_type=source_type,
            target_id=target_id,
            target_type=target_type,
            limit=limit,
        )

        records = await result.data()
        return [self._path_to_dict(record["path"]) for record in records]

    async def get_entity_degrees(
        self,
        entity_id: str,
        entity_type: str,
        relationship_types: Optional[List[str]] = None,
        direction: str = "BOTH",
    ) -> Dict[str, Any]:
        """Get degree counts for an entity"""
        rel_filter = ""
        if relationship_types:
            types = [f"'{t}'" for t in relationship_types]
            rel_filter = f"AND type(r) IN [{', '.join(types)}]"

        query = f"""
        MATCH (n {{id: $entity_id, type: $entity_type}})
        OPTIONAL MATCH (n)-[r]->()
        WHERE 1=1 {rel_filter}
        WITH n, collect(DISTINCT {{type: type(r), rel: r}}) as outgoing
        OPTIONAL MATCH ()-[r2]->(n)
        WHERE 1=1 {rel_filter}
        RETURN n,
               outgoing,
               collect(DISTINCT {{type: type(r2), rel: r2}}) as incoming
        """

        result = await self.session.run(
            query, entity_id=entity_id, entity_type=entity_type
        )

        record = await result.single()
        if not record:
            return {
                "entity_id": entity_id,
                "entity_type": entity_type,
                "out_degrees": {},
                "in_degrees": {},
                "total_degree": 0,
            }

        # Count outgoing relationships by type
        out_degrees = {}
        for rel_info in record["outgoing"]:
            rel_type = rel_info["type"]
            out_degrees[rel_type] = out_degrees.get(rel_type, 0) + 1

        # Count incoming relationships by type
        in_degrees = {}
        for rel_info in record["incoming"]:
            rel_type = rel_info["type"]
            in_degrees[rel_type] = in_degrees.get(rel_type, 0) + 1

        return {
            "entity_id": entity_id,
            "entity_type": entity_type,
            "node": self._node_to_dict(record["n"]),
            "out_degrees": out_degrees,
            "in_degrees": in_degrees,
            "total_degree": sum(out_degrees.values()) + sum(in_degrees.values()),
        }

    async def get_graph_for_viz(
        self,
        center_node_id: Optional[str] = None,
        center_node_type: Optional[str] = None,
        depth: int = 2,
        limit: int = 50,
    ) -> Dict[str, List]:
        """
        Get graph data formatted for visualization
        Returns nodes and links for D3.js or similar visualization libraries
        """
        if center_node_id and center_node_type:
            # Get subgraph around a center node
            query = f"""
            MATCH path = (center {{id: $center_id, type: $center_type}})-[*1..{depth}]-(connected)
            WITH nodes(path) as all_nodes, relationships(path) as all_rels
            UNWIND all_nodes as node
            UNWIND all_rels as rel
            RETURN collect(DISTINCT {{
                id: node.id,
                type: node.type,
                labels: labels(node),
                properties: node
            }}) as nodes,
            collect(DISTINCT {{
                id: rel.id,
                source: startNode(rel).id,
                target: endNode(rel).id,
                type: type(rel),
                relationship_type: rel.relationship_type,
                properties: rel
            }}) as links
            LIMIT $limit
            """

            result = await self.session.run(
                query,
                center_id=center_node_id,
                center_type=center_node_type,
                limit=limit,
            )
        else:
            # Get random sample of graph
            query = f"""
            MATCH (n)
            WITH n LIMIT {limit}
            OPTIONAL MATCH (n)-[r]->(m)
            WHERE m IS NOT NULL
            RETURN collect(DISTINCT {{
                id: n.id,
                type: n.type,
                labels: labels(n),
                properties: n
            }}) as nodes,
            collect(DISTINCT {{
                id: r.id,
                source: n.id,
                target: m.id,
                type: type(r),
                relationship_type: r.relationship_type,
                properties: r
            }}) as links
            """

            result = await self.session.run(query)

        record = await result.single()

        return {
            "nodes": record["nodes"] if record else [],
            "links": record["links"] if record else [],
        }

    def _node_to_dict(self, node) -> Dict:
        """Convert Neo4j node to dictionary, parsing metadata JSON if needed"""
        if not node:
            return {}

        # Get all properties
        properties = dict(node)

        # Parse metadata if it's a JSON string
        if "metadata" in properties and isinstance(properties["metadata"], str):
            try:
                properties["metadata"] = json.loads(properties["metadata"])
            except:
                # Keep as string if parsing fails
                pass

        # Safely get labels
        labels = []
        if hasattr(node, 'labels'):
            labels = list(node.labels)

        return {
            "id": properties.get("id"),
            "type": properties.get("type"),
            "labels": labels,
            "properties": properties,
            "created_at": properties.get("created_at"),
            "updated_at": properties.get("updated_at"),
        }

    def _format_node_relationships(self, record) -> Dict[str, Any]:
        """Format node relationships for output"""
        node = self._node_to_dict(record["n"])
        relationships = []

        if "outgoing_rels" in record:
            for rel_data in record["outgoing_rels"]:
                if rel_data.get("relationship"):
                    relationships.append(
                        {
                            "direction": "outgoing",
                            "relationship": self._record_to_model(
                                rel_data["relationship"]
                            ),
                            "target": self._node_to_dict(rel_data["node"]),
                        }
                    )

        if "incoming_rels" in record:
            for rel_data in record["incoming_rels"]:
                if rel_data.get("relationship"):
                    relationships.append(
                        {
                            "direction": "incoming",
                            "relationship": self._record_to_model(
                                rel_data["relationship"]
                            ),
                            "source": self._node_to_dict(rel_data["node"]),
                        }
                    )

        return {"node": node, "relationships": relationships}

    def _build_relationship_pattern(
        self, relationship_types: Optional[List[str]], direction: str
    ) -> str:
        """Build relationship pattern for Cypher query"""
        if not relationship_types:
            rel_pattern = ""
        else:
            types = "|".join(relationship_types)
            rel_pattern = f":{types}"

        if direction == "OUTGOING":
            return f"[{rel_pattern}]->"
        elif direction == "INCOMING":
            return f"<-[{rel_pattern}]"
        else:
            return f"[{rel_pattern}]"

    def _path_to_dict(self, path) -> Dict[str, Any]:
        """Convert Neo4j path to dictionary"""
        nodes = []
        relationships = []

        for node in path.nodes:
            nodes.append(self._node_to_dict(node))

        for rel in path.relationships:
            rel_dict = self._record_to_model(rel).dict()
            rel_dict["source_id"] = rel.start_node.get("id")
            rel_dict["target_id"] = rel.end_node.get("id")
            relationships.append(rel_dict)

        return {
            "nodes": nodes,
            "relationships": relationships,
            "length": len(relationships),
        }

    def _record_to_model(self, record, source_node=None, target_node=None) -> Relationship:
        """Convert Neo4j record to Relationship model with proper metadata handling"""
        from app.schemas import Relationship
        logger.warning(f"records: {record}")

        # Handle different types of record objects
        if hasattr(record, 'get'):
            # Dict-like object (Record or dict)
            rel_props = record
        elif hasattr(record, 'items'):
            # Dict-like object
            rel_props = dict(record)
        elif hasattr(record, 'id') and hasattr(record, 'type'):
            # Neo4j relationship object
            rel_props = {
                "id": record.id,
                "relationship_type": record.type,
                **record.properties
            }
        elif isinstance(record, tuple):
            # Handle tuple format - check for (source_node, rel_type, target_node) format
            if len(record) == 3 and isinstance(record[1], str) and isinstance(record[0], dict) and isinstance(record[2], dict):
                # Format: (source_node_dict, relationship_type_string, target_node_dict)
                source_node = record[0]
                rel_type = record[1]
                target_node = record[2]
                
                rel_props = {
                    "relationship_type": rel_type,
                    "source_id": source_node.get("id"),
                    "source_type": source_node.get("type"), 
                    "target_id": target_node.get("id"),
                    "target_type": target_node.get("type"),
                    # Use source node's timestamps as defaults
                    "created_at": source_node.get("created_at"),
                    "updated_at": source_node.get("updated_at", source_node.get("created_at")),
                }
                # Generate an ID for the relationship since it's not provided
                rel_props["id"] = f"{rel_props['source_id']}-{rel_type}-{rel_props['target_id']}"
            else:
                # Fallback: try to treat as sequence of (key, value) pairs
                try:
                    rel_props = {}
                    for item in record:
                        if isinstance(item, (list, tuple)) and len(item) == 2:
                            k, v = item
                            if isinstance(k, (str, int)):
                                rel_props[k] = v
                    if not rel_props:
                        # If no valid pairs found, try to treat the tuple as a single value
                        logger.warning(f"Tuple record has no valid key-value pairs: {record}")
                        rel_props = {"value": record}
                except Exception as e:
                    logger.error(f"Failed to process tuple record: {e}, record: {record}")
                    rel_props = {"error": str(e), "raw": str(record)}
        else:
            # Try to convert Neo4j object to dict, but handle errors
            try:
                rel_props = dict(record)
            except (TypeError, ValueError) as e:
                logger.error(f"Failed to convert record to dict: {e}, type: {type(record)}")
                # Fallback: assume it's already a dict-like object
                rel_props = record

        logger.error(f"rel_props: {rel_props}")
        # Parse relationship metadata from JSON string
        metadata = {}
        if rel_props.get("metadata"):
            try:
                if isinstance(rel_props["metadata"], str):
                    metadata = json.loads(rel_props["metadata"])
                elif isinstance(rel_props["metadata"], dict):
                    metadata = rel_props["metadata"]
                else:
                    metadata = {"value": str(rel_props["metadata"])}
            except json.JSONDecodeError:
                metadata = {"raw": rel_props["metadata"]}
            except Exception as e:
                logger.error(f"Error parsing metadata: {e}")
                metadata = {}

        # Parse source metadata from source node
        source_metadata = None
        if source_node:
            if hasattr(source_node, 'get'):
                source_meta = source_node.get("metadata")
            else:
                try:
                    source_meta = dict(source_node).get("metadata")
                except:
                    source_meta = None

            if source_meta:
                try:
                    if isinstance(source_meta, str):
                        source_metadata = json.loads(source_meta)
                    elif isinstance(source_meta, dict):
                        source_metadata = source_meta
                except (json.JSONDecodeError, Exception) as e:
                    logger.warning(f"Error parsing source_metadata: {e}")
                    source_metadata = None

        # Parse target metadata from target node
        target_metadata = None
        if target_node:
            if hasattr(target_node, 'get'):
                target_meta = target_node.get("metadata")
            else:
                try:
                    target_meta = dict(target_node).get("metadata")
                except:
                    target_meta = None

            if target_meta:
                try:
                    if isinstance(target_meta, str):
                        target_metadata = json.loads(target_meta)
                    elif isinstance(target_meta, dict):
                        target_metadata = target_meta
                except (json.JSONDecodeError, Exception) as e:
                    logger.warning(f"Error parsing target_metadata: {e}")
                    target_metadata = None

        # Get source and target info
        source_id = rel_props.get("source_id")
        source_type = rel_props.get("source_type")
        target_id = rel_props.get("target_id")
        target_type = rel_props.get("target_type")

        # If not in record, try to get from nodes
        if source_node:
            if hasattr(source_node, 'get'):
                source_id = source_id or source_node.get("id")
                source_type = source_type or source_node.get("type")
            else:
                try:
                    node_dict = dict(source_node)
                    source_id = source_id or node_dict.get("id")
                    source_type = source_type or node_dict.get("type")
                except:
                    pass

        if target_node:
            if hasattr(target_node, 'get'):
                target_id = target_id or target_node.get("id")
                target_type = target_type or target_node.get("type")
            else:
                try:
                    node_dict = dict(target_node)
                    target_id = target_id or node_dict.get("id")
                    target_type = target_type or node_dict.get("type")
                except:
                    pass

        # Ensure required fields have values
        rel_id = rel_props.get("id")
        if rel_id is None:
            rel_id = str(uuid.uuid4())  # Generate a fallback ID

        rel_type = rel_props.get("relationship_type")
        if rel_type is None:
            rel_type = "UNKNOWN"  # Fallback type

        created_at = rel_props.get("created_at")
        if created_at is None:
            created_at = int(datetime.utcnow().timestamp())

        updated_at = rel_props.get("updated_at")
        if updated_at is None:
            updated_at = int(datetime.utcnow().timestamp())

        return Relationship(
            id=rel_id,
            source_id=source_id,
            source_type=source_type,
            target_id=target_id,
            target_type=target_type,
            relationship_type=rel_type,
            metadata=metadata,
            source_metadata=source_metadata,
            target_metadata=target_metadata,
            strength=rel_props.get("strength", 50),
            created_at=created_at,
            updated_at=updated_at,
            lock_status=rel_props.get("lock_status", "UNLOCKED"),
        )

    async def create_entity(
        self, entity_id: str, entity_type: str, metadata: Dict[str, str] = None
    ) -> Dict:
        """Create a standalone entity node"""
        now = int(datetime.utcnow().timestamp())
        metadata_json = json.dumps(metadata or {})

        query = (
            """
        MERGE (n:%s {id: $entity_id})
        ON CREATE SET 
            n.type = $entity_type,
            n.created_at = $now,
            n.updated_at = $now,
            n.metadata = $metadata
        ON MATCH SET 
            n.updated_at = $now,
            n.last_seen = $now
        RETURN n
        """
            % entity_type.capitalize()
        )

        result = await self.session.run(
            query,
            entity_id=entity_id,
            entity_type=entity_type,
            metadata=metadata_json,
            now=now,
        )

        record = await result.single()
        return self._node_to_dict(record["n"]) if record else None

    async def get_entity(self, entity_id: str, entity_type: str) -> Optional[Dict]:
        """Get an entity node by ID and type"""
        query = (
            """
        MATCH (n:%s {id: $entity_id})
        WHERE n.type = $entity_type
        RETURN n
        """
            % entity_type.capitalize()
        )

        result = await self.session.run(
            query, entity_id=entity_id, entity_type=entity_type
        )

        record = await result.single()
        return self._node_to_dict(record["n"]) if record else None

    async def update_entity(
        self, entity_id: str, entity_type: str, metadata: Dict[str, str]
    ) -> Optional[Dict]:
        """Update an entity node"""
        now = int(datetime.utcnow().timestamp())
        metadata_json = json.dumps(metadata)

        query = (
            """
        MATCH (n:%s {id: $entity_id})
        WHERE n.type = $entity_type
        SET n.metadata = $metadata,
            n.updated_at = $now
        RETURN n
        """
            % entity_type.capitalize()
        )

        result = await self.session.run(
            query,
            entity_id=entity_id,
            entity_type=entity_type,
            metadata=metadata_json,
            now=now,
        )

        record = await result.single()
        return self._node_to_dict(record["n"]) if record else None

    async def delete_entity(
        self, entity_id: str, entity_type: str, force: bool = False
    ) -> Dict[str, Any]:
        """Delete an entity node and optionally its relationships"""
        if force:
            # Delete node and all its relationships
            query = (
                """
            MATCH (n:%s {id: $entity_id})
            WHERE n.type = $entity_type
            OPTIONAL MATCH (n)-[r]-()
            DELETE r, n
            RETURN count(r) as rels_deleted
            """
                % entity_type.capitalize()
            )
        else:
            # Only delete if no relationships
            query = (
                """
            MATCH (n:%s {id: $entity_id})
            WHERE n.type = $entity_type
            OPTIONAL MATCH (n)-[r]-()
            WITH n, count(r) as rel_count
            WHERE rel_count = 0
            DELETE n
            RETURN rel_count
            """
                % entity_type.capitalize()
            )

        result = await self.session.run(
            query, entity_id=entity_id, entity_type=entity_type
        )

        record = await result.single()
        if record:
            rels_deleted = record.get("rels_deleted", 0) if force else 0
            return {"success": True, "relationships_deleted": rels_deleted}
        else:
            return {
                "success": False,
                "message": "Entity not found or has relationships (use force=true to delete anyway)",
            }

    async def list_entities(
        self,
        entity_type: Optional[str] = None,
        page: int = 1,
        page_size: int = 20,
        filters: Optional[Dict[str, str]] = None,
        metadata_filters: Optional[Dict[str, str]] = None,
    ) -> Tuple[List[Dict], int]:
        """List entities with pagination"""
        skip = (page - 1) * page_size

        # Build where clause
        where_clauses = []
        params = {"skip": skip, "limit": page_size}

        if entity_type:
            where_clauses.append("n.type = $entity_type")
            params["entity_type"] = entity_type

        # Apply metadata filters - metadata is stored as JSON string in Neo4j
        if metadata_filters:
            for idx, (key, value) in enumerate(metadata_filters.items()):
                # encode the value so that strings are quoted and other types are correctly represented
                encoded_val = json.dumps(value)
                pattern = f'"{key}": {encoded_val}'
                param_name = f"meta_pattern_{idx}"
                where_clauses.append(f"n.metadata CONTAINS ${param_name}")
                params[param_name] = pattern

        # Apply other filters
        if filters:
            for key, value in filters.items():
                # This is simplified - in production you'd want more sophisticated filtering
                where_clauses.append(f"n.{key} CONTAINS $filter_{key}")
                params[f"filter_{key}"] = value

        where_clause = "WHERE " + " AND ".join(where_clauses) if where_clauses else ""

        # Get total count
        count_query = f"""
        MATCH (n)
        {where_clause}
        RETURN count(n) as total
        """
        count_result = await self.session.run(count_query, **params)
        count_record = await count_result.single()
        total = count_record["total"] if count_record else 0

        # Get paginated results
        label_filter = f":{entity_type.capitalize()}" if entity_type else ""
        query = f"""
        MATCH (n{label_filter})
        {where_clause}
        RETURN n
        ORDER BY n.created_at DESC
        SKIP $skip
        LIMIT $limit
        """

        result = await self.session.run(query, **params)
        records = await result.data()

        entities = [self._node_to_dict(record["n"]) for record in records]
        return entities, total

    async def get_enhanced_graph_for_viz(
        self,
        center_node_id: Optional[str] = None,
        center_node_type: Optional[str] = None,
        depth: int = 2,
        limit: int = 50,
        relationship_types: Optional[List[str]] = None,
        include_isolated_nodes: bool = False,
    ) -> Dict[str, Any]:
        """
        Enhanced graph visualization with metrics and styling hints
        """

        if center_node_id and center_node_type:
            # Get subgraph around center node
            where_clause = ""
            if relationship_types:
                types_list = [f"'{t}'" for t in relationship_types]
                where_clause = f"WHERE ALL(r IN relationships(path) WHERE type(r) IN [{', '.join(types_list)}])"

            query = f"""
            MATCH path = (center:{center_node_type.capitalize()} {{id: $center_id}})-[*1..{depth}]-(connected)
            {where_clause}
            WITH nodes(path) as all_nodes, relationships(path) as all_rels
            UNWIND all_nodes as node
            UNWIND all_rels as rel
            WITH collect(DISTINCT node) as unique_nodes, collect(DISTINCT rel) as unique_rels
            
            // Calculate degree for each node
            UNWIND unique_nodes as n
            OPTIONAL MATCH (n)-[r]-()
            WITH unique_nodes, unique_rels, n, count(r) as degree
            
            RETURN 
                collect(DISTINCT {{
                    id: n.id,
                    type: n.type,
                    labels: labels(n),
                    properties: n,
                    degree: degree,
                    size: case when degree > 0 then 10 + (degree * 2) else 5 end,
                    color: case n.type
                        WHEN 'user' THEN '#4299E1'
                        WHEN 'profile' THEN '#48BB78'
                        WHEN 'post' THEN '#F6AD55'
                        WHEN 'comment' THEN '#9F7AEA'
                        ELSE '#A0AEC0'
                    end
                }}) as nodes,
                collect(DISTINCT {{
                    id: rel.id,
                    source: startNode(rel).id,
                    target: endNode(rel).id,
                    type: type(rel),
                    relationship_type: rel.relationship_type,
                    properties: rel,
                    strength: coalesce(rel.strength, 50),
                    width: case when rel.strength is not null then 1 + (rel.strength / 25) else 3 end
                }}) as links
            LIMIT $limit
            """

            result = await self.session.run(
                query, center_id=center_node_id, limit=limit
            )
        else:
            # Get sample of graph with isolated nodes option
            isolated_filter = (
                "" if include_isolated_nodes else "WHERE size((n)--()) > 0"
            )

            query = f"""
            MATCH (n)
            {isolated_filter}
            WITH n LIMIT {limit}
            
            // Get node degree
            OPTIONAL MATCH (n)-[r]-()
            WITH n, collect(DISTINCT r) as rels, count(r) as degree
            
            // Get connected nodes
            OPTIONAL MATCH (n)-[r2]-(connected)
            WHERE connected IS NOT NULL
            
            RETURN 
                collect(DISTINCT {{
                    id: n.id,
                    type: n.type,
                    labels: labels(n),
                    properties: n,
                    degree: degree,
                    size: case when degree > 0 then 10 + (degree * 2) else 5 end,
                    color: case n.type
                        WHEN 'user' THEN '#4299E1'
                        WHEN 'profile' THEN '#48BB78'
                        WHEN 'post' THEN '#F6AD55'
                        WHEN 'comment' THEN '#9F7AEA'
                        ELSE '#A0AEC0'
                    end
                }}) as nodes,
                collect(DISTINCT {{
                    id: r2.id,
                    source: startNode(r2).id,
                    target: endNode(r2).id,
                    type: type(r2),
                    relationship_type: r2.relationship_type,
                    properties: r2,
                    strength: coalesce(r2.strength, 50),
                    width: case when r2.strength is not null then 1 + (r2.strength / 25) else 3 end
                }}) as links
            """

            result = await self.session.run(query)

        record = await result.single()

        if not record:
            return {"nodes": [], "links": [], "total_nodes": 0, "total_links": 0}

        nodes = record["nodes"] if record else []
        links = record["links"] if record else []

        # Calculate metadata
        node_type_counts = {}
        for node in nodes:
            node_type = node["type"]
            node_type_counts[node_type] = node_type_counts.get(node_type, 0) + 1

        rel_type_counts = {}
        for link in links:
            rel_type = link["type"]
            rel_type_counts[rel_type] = rel_type_counts.get(rel_type, 0) + 1

        # Calculate graph density
        n = len(nodes)
        l = len(links)
        density = (2 * l) / (n * (n - 1)) if n > 1 else 0

        return {
            "nodes": nodes,
            "links": links,
            "total_nodes": len(nodes),
            "total_links": len(links),
            "node_type_counts": node_type_counts,
            "relationship_type_counts": rel_type_counts,
            "metadata": {
                "density": density,
                "avg_degree": (2 * l) / n if n > 0 else 0,
                "connected_components": 1,  # You'd need a separate query for this
            },
        }

    async def update_node_metadata(
        self, node_id: str, node_type: str, metadata: Dict[str, str]
    ) -> Optional[Dict]:
        """Update metadata for a specific node"""
        now = int(datetime.utcnow().timestamp())
        metadata_json = json.dumps(metadata)

        query = (
            """
        MATCH (n:%s {id: $node_id})
        WHERE n.type = $node_type
        SET n.metadata = apoc.map.merge(coalesce(n.metadata, '{}'), $metadata),
            n.updated_at = $now
        RETURN n
        """
            % node_type.capitalize()
        )

        try:
            result = await self.session.run(
                query,
                node_id=node_id,
                node_type=node_type,
                metadata=metadata_json,
                now=now,
            )

            record = await result.single()
            return self._node_to_dict(record["n"]) if record else None
        except Exception as e:
            logger.error(f"Error updating node metadata: {e}")
            # Fallback if APOC is not available
            return await self._update_node_metadata_fallback(
                node_id, node_type, metadata, now
            )

    async def _update_node_metadata_fallback(
        self, node_id: str, node_type: str, metadata: Dict[str, str], now: int
    ) -> Optional[Dict]:
        """Fallback method without APOC"""
        query = (
            """
        MATCH (n:%s {id: $node_id})
        WHERE n.type = $node_type
        SET n.updated_at = $now
        RETURN n
        """
            % node_type.capitalize()
        )

        # This is simplified - in production you'd need to handle metadata merging manually
        result = await self.session.run(
            query, node_id=node_id, node_type=node_type, now=now
        )

        record = await result.single()
        return self._node_to_dict(record["n"]) if record else None

    async def get_node_with_metadata(
        self, node_id: str, node_type: str
    ) -> Optional[Dict]:
        """Get node with its metadata parsed"""
        node = await self.get_node(node_id, node_type)

        if node and node.get("properties", {}).get("metadata"):
            try:
                metadata = json.loads(node["properties"]["metadata"])
                node["parsed_metadata"] = metadata
            except:
                node["parsed_metadata"] = {}

        return node

    async def get_stats(
        self,
        relationship_type: Optional[str] = None,
        time_range: Optional[str] = None,
        group_by: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Get relationship statistics"""
        # Implement or return placeholder
        return {
            "total_count": 0,
            "avg_strength": 0,
            "locked_count": 0,
            "type_breakdown": {},
            "time_series": {},
            "top_sources": {},
            "top_targets": {},
        }

    async def pattern_match(
        self, pattern: str, params: Dict, limit: int = 100
    ) -> List[Dict]:
        """Execute pattern matching query"""
        # Implement using Cypher
        query = pattern
        result = await self.session.run(query, **params)
        records = await result.data()
        return records[:limit]

    async def recommend_entities(
        self,
        entity_id: str,
        entity_type: str,
        target_entity_type: str,
        based_on_relationship: str,
        limit: int = 10,
    ) -> List[Dict]:
        """Generate recommendations"""
        # Simple collaborative filtering implementation
        query = """
        MATCH (user:%s {id: $entity_id})-[r:%s]->(item)
        MATCH (otherUser)-[:%s]->(item)
        WHERE otherUser.id <> $entity_id
        MATCH (otherUser)-[:%s]->(recommendation:%s)
        WHERE NOT EXISTS((user)-[:%s]->(recommendation))
        RETURN recommendation.id as entity_id, 
            recommendation.type as entity_type,
            count(*) as score,
            collect(DISTINCT item.id) as reasons
        ORDER BY score DESC
        LIMIT $limit
        """ % (
            entity_type.capitalize(),
            based_on_relationship,
            based_on_relationship,
            based_on_relationship,
            target_entity_type.capitalize(),
            based_on_relationship,
        )

        result = await self.session.run(query, entity_id=entity_id, limit=limit)
        records = await result.data()

        recommendations = []
        for record in records:
            recommendations.append(
                {
                    "entity_id": record["entity_id"],
                    "entity_type": record["entity_type"],
                    "score": record["score"],
                    "reasons": record["reasons"],
                    "metadata": {},
                }
            )

        return recommendations

    async def find_exact(
        self,
        source_id: str,
        source_type: str,
        target_id: str,
        target_type: str,
        relationship_type: str,
    ) -> Optional[Relationship]:
        """Find exact relationship match"""
        query = """
        MATCH (source {id: $source_id})-[r:Relationship {
            relationship_type: $relationship_type
        }]->(target {id: $target_id})
        WHERE source.type = $source_type AND target.type = $target_type
        RETURN r.id as rel_id, r.relationship_type as rel_type, r.metadata as rel_metadata, 
               r.strength as rel_strength, r.created_at as rel_created_at, r.updated_at as rel_updated_at, 
               r.lock_status as rel_lock_status, r.source_id as rel_source_id, r.source_type as rel_source_type,
               r.target_id as rel_target_id, r.target_type as rel_target_type,
               source, target
        """

        result = await self.session.run(
            query,
            source_id=source_id,
            source_type=source_type,
            target_id=target_id,
            target_type=target_type,
            relationship_type=relationship_type.upper(),
        )

        record = await result.single()
        if not record:
            return None
        
        # Reconstruct relationship properties from flattened query result
        rel_props = {
            "id": record.get("rel_id"),
            "relationship_type": record.get("rel_type"),
            "metadata": record.get("rel_metadata"),
            "strength": record.get("rel_strength", 50),
            "created_at": record.get("rel_created_at"),
            "updated_at": record.get("rel_updated_at"),
            "lock_status": record.get("rel_lock_status", "UNLOCKED"),
            "source_id": record.get("rel_source_id"),
            "source_type": record.get("rel_source_type"),
            "target_id": record.get("rel_target_id"),
            "target_type": record.get("rel_target_type"),
        }
        return self._record_to_model(rel_props, record["source"], record["target"])

    async def check_lock_status(
        self,
        source_id: str,
        source_type: str,
        target_id: str,
        target_type: str,
        relationship_type: str,
    ) -> Dict[str, Any]:
        """
        Check if a relationship is locked
        Returns lock status information
        """
        try:
            # First, check if the relationship exists
            rel = await self.find_exact(
                source_id=source_id,
                source_type=source_type,
                target_id=target_id,
                target_type=target_type,
                relationship_type=relationship_type,
            )

            if not rel:
                return {
                    "is_locked": False,
                    "lock_type": "NONE",
                    "lock_status": "NOT_FOUND",
                    "locked_since": None,
                    "locked_until": None,
                    "locked_by": None,
                    "message": "Relationship not found",
                    "can_override": False,
                }

            # Check if this relationship type is globally locked
            is_globally_locked = settings.is_relationship_locked(relationship_type)

            # Check individual relationship lock status
            is_individually_locked = rel.lock_status == "LOCKED"

            # Determine lock type
            if is_globally_locked:
                lock_type = "GLOBAL"
                lock_status = "LOCKED"
                message = f"Relationship type {relationship_type} is globally locked"
            elif is_individually_locked:
                lock_type = "INDIVIDUAL"
                lock_status = rel.lock_status
                message = f"Relationship {rel.id} is individually locked"
            else:
                lock_type = "NONE"
                lock_status = "UNLOCKED"
                message = "Relationship is not locked"

            # Check for permanent lock (special case)
            if rel.lock_status == "PERMANENT":
                lock_type = "PERMANENT"
                message = "Relationship is permanently locked and cannot be modified"

            return {
                "is_locked": is_globally_locked
                or is_individually_locked
                or rel.lock_status == "PERMANENT",
                "lock_type": lock_type,
                "lock_status": lock_status,
                "locked_since": rel.updated_at if is_individually_locked else None,
                "locked_until": None,  # You could implement expiry logic here
                "locked_by": None,  # You could track who locked it
                "message": message,
                "can_override": rel.lock_status
                != "PERMANENT",  # Permanent locks can't be overridden
            }

        except Exception as e:
            logger.error(f"Error checking lock status: {e}", exc_info=True)
            return {
                "is_locked": False,
                "lock_type": "ERROR",
                "lock_status": "ERROR",
                "locked_since": None,
                "locked_until": None,
                "locked_by": None,
                "message": f"Error checking lock status: {str(e)}",
                "can_override": False,
            }

    async def force_unlock(self, id: str, admin_key: str) -> bool:
        """
        Force unlock a relationship (admin only)
        Returns True if successful, False otherwise
        """
        try:
            # Verify admin key - get from environment or settings
            expected_admin_key = settings.ADMIN_KEY
            
            if admin_key != expected_admin_key:
                logger.warning(f"Invalid admin key attempt for relationship {id}")
                raise ValueError("Invalid admin key")

            # Get the relationship first to check if it exists
            rel = await self.get(id)
            if not rel:
                logger.warning(f"Relationship {id} not found for force unlock")
                return False

            # Update the relationship to unlock it
            now = int(datetime.utcnow().timestamp())

            # Get current metadata and add force unlock info
            current_metadata = rel.metadata or {}
            
            # Process metadata - convert any nested dicts to strings
            processed_metadata = {}
            for key, value in current_metadata.items():
                if isinstance(value, dict):
                    processed_metadata[key] = json.dumps(value, default=str)
                else:
                    processed_metadata[key] = value
            
            # Add force unlock metadata
            processed_metadata["_force_unlocked"] = True
            processed_metadata["_force_unlocked_at"] = now
            processed_metadata["_force_unlocked_by"] = "admin"

            query = """
            MATCH (source)-[r]->(target)
            WHERE r.id = $id
            SET r.lock_status = 'UNLOCKED',
                r.updated_at = $now,
                r.metadata = $metadata
            RETURN r
            """

            result = await self.session.run(
                query, 
                id=id, 
                now=now, 
                metadata=json.dumps(processed_metadata, default=str)
            )

            record = await result.single()

            if record:
                logger.info(f"✅ Successfully force unlocked relationship {id}")
                return True
            else:
                logger.error(f"Failed to force unlock relationship {id}")
                return False

        except ValueError as e:
            logger.error(f"Permission error in force_unlock: {e}")
            raise  # Re-raise permission errors
        except Exception as e:
            logger.error(f"Error in force_unlock: {e}", exc_info=True)
            return False

    async def get_lock_history(self, id: str) -> List[Dict[str, Any]]:
        """
        Get lock/unlock history for a relationship
        This is a helper method that could be useful for auditing
        """
        try:
            rel = await self.get(id)
            if not rel:
                return []

            history = []
            metadata = rel.metadata or {}

            # Check for force unlock events in metadata
            if metadata.get("_force_unlocked"):
                history.append(
                    {
                        "event": "force_unlock",
                        "timestamp": metadata.get("_force_unlocked_at"),
                        "by": metadata.get("_force_unlocked_by", "unknown"),
                        "reason": metadata.get("_unlock_reason", "No reason provided"),
                    }
                )

            # You could add more history tracking here
            # For example, if you maintain a separate audit log

            return history

        except Exception as e:
            logger.error(f"Error getting lock history: {e}", exc_info=True)
            return []

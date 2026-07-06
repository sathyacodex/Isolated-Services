from datetime import datetime
import json
import asyncio

import grpc
from app.config import get_settings
# Import generated gRPC code
from app.generated import relationship_pb2_grpc, relationship_pb2

from app.database import db
from app.repositories.relationship_repo import RelationshipRepository
from app.schemas import RelationshipCreate, RelationshipUpdate

settings = get_settings()

class RelationshipServicer(relationship_pb2_grpc.RelationshipServiceServicer):

    # Updated CreateRelationship in relationship.py

    async def CreateRelationship(self, request, context):
        """Create a new relationship with source/target metadata"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                # Combine all metadata
                all_metadata = dict(request.metadata)
                source_metadata = dict(request.source_metadata) if request.source_metadata else None
                target_metadata = dict(request.target_metadata) if request.target_metadata else None

                rel_create = RelationshipCreate(
                    source_id=request.source_id,
                    source_type=request.source_type,
                    target_id=request.target_id,
                    target_type=request.target_type,
                    relationship_type=request.relationship_type,
                    metadata=all_metadata,
                    source_metadata=source_metadata,
                    target_metadata=target_metadata,
                    strength=request.strength if request.strength else 50,
                )

                rel = await repo.create(rel_create)
                return self._relationship_to_proto(rel)

        except ValueError as e:
            context.set_code(grpc.StatusCode.FAILED_PRECONDITION)
            context.set_details(str(e))
            return relationship_pb2.Relationship()
        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.Relationship()

    async def GetRelationship(self, request, context):
        """Get relationship by ID"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)
                rel = await repo.get(request.id)

                if not rel:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details(f"Relationship {request.id} not found")
                    return relationship_pb2.Relationship()

                return self._relationship_to_proto(rel)

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.Relationship()

    async def UpdateRelationship(self, request, context):
        """Update relationship"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                # Build update data with all possible fields
                update_data = {}
                
                # Handle regular metadata updates
                if request.metadata:
                    update_data["metadata"] = dict(request.metadata)
                
                # Handle source/target metadata separately - they'll be merged in the schema
                if request.source_metadata:
                    update_data["source_metadata"] = dict(request.source_metadata)
                
                if request.target_metadata:
                    update_data["target_metadata"] = dict(request.target_metadata)
                
                if request.strength:
                    update_data["strength"] = request.strength

                # Only proceed if there's something to update
                if not update_data:
                    rel = await repo.get(request.id)
                    if rel:
                        return self._relationship_to_proto(rel)
                    else:
                        context.set_code(grpc.StatusCode.NOT_FOUND)
                        context.set_details(f"Relationship {request.id} not found")
                        return relationship_pb2.Relationship()

                # Create the update object - the schema will merge source/target metadata
                rel_update = RelationshipUpdate(**update_data)
                rel = await repo.update(request.id, rel_update)

                if not rel:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details(f"Relationship {request.id} not found")
                    return relationship_pb2.Relationship()

                return self._relationship_to_proto(rel)

        except ValueError as e:
            context.set_code(grpc.StatusCode.FAILED_PRECONDITION)
            context.set_details(str(e))
            return relationship_pb2.Relationship()
        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.Relationship()


    async def DeleteRelationship(self, request, context):
        """Delete relationship"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)
                success = await repo.delete(request.id, request.force)

                return relationship_pb2.DeleteRelationshipResponse(
                    success=success,
                    message=(
                        "Deleted successfully"
                        if success
                        else "Not found or already deleted"
                    ),
                )

        except ValueError as e:
            context.set_code(grpc.StatusCode.FAILED_PRECONDITION)
            context.set_details(str(e))
            return relationship_pb2.DeleteRelationshipResponse(
                success=False, message=str(e)
            )
        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.DeleteRelationshipResponse(
                success=False, message=str(e)
            )

    async def ListRelationships(self, request, context):
        """List relationships with pagination and filtering"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                # Safe filter extraction from proto map
                filters = {}
                if hasattr(request, 'filters') and request.filters:
                    try:
                        for key, value in request.filters.items():
                            filters[key] = value
                    except (AttributeError, TypeError):
                        # If filters is not a map, try direct access
                        filters = dict(request.filters) if request.filters else {}

                # Extract metadata_filters if present (as JSON string in map)
                metadata_filters = None
                if "metadata_filters" in filters:
                    try:
                        metadata_filters = json.loads(filters.pop("metadata_filters"))
                    except (json.JSONDecodeError, TypeError):
                        pass

                # Extract optional filters with type conversion
                min_strength = None
                max_strength = None
                if "min_strength" in filters:
                    try:
                        min_strength = int(filters.pop("min_strength"))
                    except (ValueError, TypeError):
                        pass

                if "max_strength" in filters:
                    try:
                        max_strength = int(filters.pop("max_strength"))
                    except (ValueError, TypeError):
                        pass

                relationships, total = await repo.find_relationships(
                    source_id=filters.get("source_id") if isinstance(filters, dict) else None,
                    source_type=filters.get("source_type") if isinstance(filters, dict) else None,
                    target_id=filters.get("target_id") if isinstance(filters, dict) else None,
                    target_type=filters.get("target_type") if isinstance(filters, dict) else None,
                    relationship_type=filters.get("relationship_type") if isinstance(filters, dict) else None,
                    metadata_filters=metadata_filters,
                    lock_status=filters.get("lock_status") if isinstance(filters, dict) else None,
                    min_strength=min_strength,
                    max_strength=max_strength,
                    limit=request.page_size,
                    offset=(request.page - 1) * request.page_size,
                )

                response = relationship_pb2.ListRelationshipsResponse(
                    total=total, page=request.page, page_size=request.page_size
                )

                for rel in relationships:
                    response.relationships.append(self._relationship_to_proto(rel))

                return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.ListRelationshipsResponse()

    async def FindRelationships(self, request, context):
        """Find relationships with filters"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                relationships, total = await repo.find_relationships(
                    source_id=request.source_id if request.source_id else None,
                    source_type=request.source_type if request.source_type else None,
                    target_id=request.target_id if request.target_id else None,
                    target_type=request.target_type if request.target_type else None,
                    relationship_type=(
                        request.relationship_type if request.relationship_type else None
                    ),
                    metadata_filters=(
                        dict(request.metadata_filters)
                        if request.metadata_filters
                        else None
                    ),
                    limit=request.limit if request.limit else 100,
                    offset=request.offset if request.offset else 0,
                    min_strength=request.min_strength if request.min_strength else None,
                    max_strength=request.max_strength if request.max_strength else None,
                    lock_status=request.lock_status if request.lock_status else None,
                )

                response = relationship_pb2.FindRelationshipsResponse(total=total)
                for rel in relationships:
                    response.relationships.append(self._relationship_to_proto(rel))

                return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.FindRelationshipsResponse()

    async def GetEntityRelationships(self, request, context):
        """Get all relationships for an entity"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                # Build direction-specific queries
                direction = request.direction if request.direction else "BOTH"
                rel_types = (
                    list(request.relationship_types)
                    if request.relationship_types
                    else None
                )

                # Get outgoing relationships
                outgoing = []
                incoming = []

                if direction in ["OUTGOING", "BOTH"]:
                    outgoing, _ = await repo.find_relationships(
                        source_id=request.entity_id,
                        source_type=request.entity_type,
                        relationship_type=None,  # We'll filter by list later
                        limit=request.limit if request.limit else 100,
                        offset=request.offset if request.offset else 0,
                        min_strength=request.min_strength if request.min_strength else None,
                        max_strength=request.max_strength if request.max_strength else None,
                        lock_status=request.lock_status if request.lock_status else None,
                    )

                if direction in ["INCOMING", "BOTH"]:
                    incoming, _ = await repo.find_relationships(
                        target_id=request.entity_id,
                        target_type=request.entity_type,
                        relationship_type=None,
                        limit=request.limit if request.limit else 100,
                        offset=request.offset if request.offset else 0,
                        min_strength=request.min_strength if request.min_strength else None,
                        max_strength=request.max_strength if request.max_strength else None,
                        lock_status=request.lock_status if request.lock_status else None,
                    )

                # Combine and filter by relationship types if needed
                all_rels = outgoing + incoming
                if rel_types:
                    all_rels = [r for r in all_rels if r.relationship_type in rel_types]

                # Count by type
                type_counts = {}
                for rel in all_rels:
                    type_counts[rel.relationship_type] = (
                        type_counts.get(rel.relationship_type, 0) + 1
                    )

                response = relationship_pb2.GetEntityRelationshipsResponse(
                    total=len(all_rels)
                )
                response.type_counts.update(type_counts)

                for rel in all_rels[: request.limit] if request.limit else all_rels:
                    response.relationships.append(self._relationship_to_proto(rel))

                return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.GetEntityRelationshipsResponse()

    async def FindPath(self, request, context):
        """Find a path between two entities"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                path = await repo.find_path(
                    source_id=request.source_id,
                    source_type=request.source_type,
                    target_id=request.target_id,
                    target_type=request.target_type,
                    relationship_types=(
                        list(request.relationship_types)
                        if request.relationship_types
                        else None
                    ),
                    max_depth=request.max_depth if request.max_depth else 5,
                    direction=request.direction if request.direction else "BOTH",
                )

                response = relationship_pb2.FindPathResponse(found=path is not None)
                if path:
                    response.path.CopyFrom(self._path_to_proto(path))

                return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.FindPathResponse(found=False)

    async def FindShortestPath(self, request, context):
        """Find shortest path between two entities"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                path = await repo.find_shortest_path(
                    source_id=request.source_id,
                    source_type=request.source_type,
                    target_id=request.target_id,
                    target_type=request.target_type,
                    relationship_types=(
                        list(request.relationship_types)
                        if request.relationship_types
                        else None
                    ),
                    max_depth=request.max_depth if request.max_depth else 5,
                    algorithm=request.algorithm if request.algorithm else "BFS",
                )

                response = relationship_pb2.FindShortestPathResponse(
                    found=path is not None
                )
                if path:
                    response.path.CopyFrom(self._path_to_proto(path))
                    if "total_weight" in path:
                        response.cost = int(path["total_weight"])

                return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.FindShortestPathResponse(found=False)

    async def FindAllPaths(self, request, context):
        """Find all paths between two entities"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                paths = await repo.find_all_paths(
                    source_id=request.source_id,
                    source_type=request.source_type,
                    target_id=request.target_id,
                    target_type=request.target_type,
                    relationship_types=(
                        list(request.relationship_types)
                        if request.relationship_types
                        else None
                    ),
                    max_depth=request.max_depth if request.max_depth else 5,
                    limit=request.limit if request.limit else 10,
                )

                response = relationship_pb2.FindAllPathsResponse(total=len(paths))
                for path in paths:
                    response.paths.append(self._path_to_proto(path))

                return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.FindAllPathsResponse()

    async def CountRelationships(self, request, context):
        """Count relationships with filters"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                # Build filter dict
                filters = {}
                if request.source_id:
                    filters["source_id"] = request.source_id
                if request.source_type:
                    filters["source_type"] = request.source_type
                if request.target_id:
                    filters["target_id"] = request.target_id
                if request.target_type:
                    filters["target_type"] = request.target_type
                if request.relationship_type:
                    filters["relationship_type"] = request.relationship_type

                filters.update(dict(request.filters))

                relationships, total = await repo.find_relationships(**filters, limit=1)

                # Get type breakdown
                type_breakdown = {}
                for rel in relationships[:100]:  # Limit to 100 for breakdown
                    type_breakdown[rel.relationship_type] = (
                        type_breakdown.get(rel.relationship_type, 0) + 1
                    )

                response = relationship_pb2.CountRelationshipsResponse(count=total)
                response.type_breakdown.update(type_breakdown)

                return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.CountRelationshipsResponse()

    async def GetRelationshipStats(self, request, context):
        """Get relationship statistics"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                stats = await repo.get_stats(
                    relationship_type=(
                        request.relationship_type if request.relationship_type else None
                    ),
                    time_range=request.time_range if request.time_range else None,
                    group_by=request.group_by if request.group_by else None,
                )

                response = relationship_pb2.GetRelationshipStatsResponse(
                    total_count=stats["total_count"],
                    avg_strength=stats["avg_strength"],
                    locked_count=stats["locked_count"],
                )

                # Convert dicts to protobuf maps
                for k, v in stats["type_breakdown"].items():
                    response.type_breakdown[k] = v

                for k, v in stats["time_series"].items():
                    response.time_series[str(k)] = v

                for k, v in stats["top_sources"].items():
                    response.top_sources[k] = v

                for k, v in stats["top_targets"].items():
                    response.top_targets[k] = v

                return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.GetRelationshipStatsResponse()

    async def GetEntityDegrees(self, request, context):
        """Get degree counts for an entity"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                degrees = await repo.get_entity_degrees(
                    entity_id=request.entity_id,
                    entity_type=request.entity_type,
                    relationship_types=(
                        list(request.relationship_types)
                        if request.relationship_types
                        else None
                    ),
                    direction=request.direction if request.direction else "BOTH",
                )

                response = relationship_pb2.GetEntityDegreesResponse(
                    entity_id=degrees["entity_id"],
                    entity_type=degrees["entity_type"],
                    total_degree=degrees["total_degree"],
                )

                for k, v in degrees["out_degrees"].items():
                    response.out_degrees[k] = v

                for k, v in degrees["in_degrees"].items():
                    response.in_degrees[k] = v

                return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.GetEntityDegreesResponse()

    async def PatternMatch(self, request, context):
        """Execute pattern matching query"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                results = await repo.pattern_match(
                    pattern=request.pattern,
                    params=dict(request.params),
                    limit=request.limit if request.limit else 100,
                )

                response = relationship_pb2.PatternMatchResponse(count=len(results))

                # Convert results to protobuf format
                for result in results:
                    proto_result = {}
                    for k, v in result.items():
                        proto_result[k] = str(v)  # Convert to string for simplicity
                    response.results.append(proto_result)

                return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.PatternMatchResponse()

    async def RecommendEntities(self, request, context):
        """Generate recommendations"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                recommendations = await repo.recommend_entities(
                    entity_id=request.entity_id,
                    entity_type=request.entity_type,
                    target_entity_type=request.target_entity_type,
                    based_on_relationship=request.based_on_relationship,
                    limit=request.limit if request.limit else 10,
                )

                response = relationship_pb2.RecommendEntitiesResponse()

                for rec in recommendations:
                    proto_rec = relationship_pb2.EntityRecommendation(
                        entity_id=rec["entity_id"],
                        entity_type=rec["entity_type"],
                        score=rec["score"],
                        reasons=rec["reasons"],
                    )
                    proto_rec.metadata.update(rec["metadata"])
                    response.recommendations.append(proto_rec)

                return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.RecommendEntitiesResponse()

    async def CheckLockStatus(self, request, context):
        """Check if a relationship is locked"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                status = await repo.check_lock_status(
                    source_id=request.source_id,
                    source_type=request.source_type,
                    target_id=request.target_id,
                    target_type=request.target_type,
                    relationship_type=request.relationship_type,
                )

                return relationship_pb2.CheckLockStatusResponse(
                    is_locked=status["is_locked"],
                    lock_type=status["lock_type"],
                    locked_since=status["locked_since"] or "",
                    message=status["message"],
                )

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.CheckLockStatusResponse()

    async def ForceUnlock(self, request, context):
        """Force unlock a relationship (admin only)"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                success = await repo.force_unlock(request.id, request.admin_key)

                return relationship_pb2.ForceUnlockResponse(
                    success=success,
                    message="Unlocked successfully" if success else "Failed to unlock",
                )

        except ValueError as e:
            context.set_code(grpc.StatusCode.PERMISSION_DENIED)
            context.set_details(str(e))
            return relationship_pb2.ForceUnlockResponse(success=False, message=str(e))
        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.ForceUnlockResponse(success=False, message=str(e))

    async def StreamRelationships(self, request, context):
        """Stream relationships in real-time for a specific node (like Instagram live updates)"""
        try:
            # Validate that we have a node to listen to
            if not request.relationship_type:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("relationship_type is required for streaming")
                return

            # Poll interval in seconds (how often to check for new changes)
            poll_interval = 0.5  # Check every 500ms for near real-time
            
            last_timestamp = request.since_timestamp if request.since_timestamp else int(datetime.utcnow().timestamp())
            
            async with db.session() as session:
                repo = RelationshipRepository(session)

                # Infinite loop to continuously listen for changes
                while True:
                    try:
                        # Check if client is still connected
                        await context.wait_for_cancellation()  # This will throw if cancelled
                    except:
                        # Client disconnected
                        break

                    # Get all relationships of the specified type created/updated since last check
                    relationships, total = await repo.find_relationships(
                        relationship_type=request.relationship_type,
                        limit=100,  # Fetch in batches
                        offset=0,
                    )

                    # Filter for new or updated relationships only
                    current_time = int(datetime.utcnow().timestamp())
                    new_relationships = [
                        rel for rel in relationships
                        if rel.created_at >= last_timestamp or rel.updated_at >= last_timestamp
                    ]

                    # Stream new relationships to client
                    for rel in new_relationships:
                        yield self._relationship_to_proto(rel)

                    # Update last timestamp for next poll
                    if new_relationships:
                        last_timestamp = max(
                            max(rel.updated_at for rel in new_relationships),
                            max(rel.created_at for rel in new_relationships)
                        )
                    else:
                        last_timestamp = current_time

                    # Wait before polling again (creates real-time effect)
                    await asyncio.sleep(poll_interval)

        except asyncio.CancelledError:
            # Client disconnected gracefully
            pass
        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))

    async def StreamNodeRelationships(self, request, context):
        """Stream relationships for a specific node in real-time (Instagram-like updates)"""
        try:
            # Validate required fields
            if not request.node_id or not request.node_type:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("node_id and node_type are required")
                return

            # Poll interval in seconds (how often to check for changes)
            poll_interval = 0.3  # ~300ms for near real-time updates
            
            # Start from now or from provided timestamp
            last_timestamp = request.since_timestamp if request.since_timestamp else int(datetime.utcnow().timestamp())
            
            async with db.session() as session:
                repo = RelationshipRepository(session)

                # Infinite loop to continuously listen for changes involving this node
                while True:
                    try:
                        # Check if client is still connected (non-blocking)
                        await asyncio.sleep(0)  # Yield control to let cancellation propagate
                    except asyncio.CancelledError:
                        break

                    # Get outgoing relationships from this node
                    outgoing_rels, outgoing_total = await repo.find_relationships(
                        source_id=request.node_id,
                        source_type=request.node_type,
                        limit=50,
                    )

                    # Get incoming relationships to this node
                    incoming_rels, incoming_total = await repo.find_relationships(
                        target_id=request.node_id,
                        target_type=request.node_type,
                        limit=50,
                    )

                    # Combine and deduplicate
                    all_rels = {rel.id: rel for rel in (outgoing_rels + incoming_rels)}

                    # Filter for new or updated relationships only
                    current_time = int(datetime.utcnow().timestamp())
                    new_or_updated_rels = [
                        rel for rel in all_rels.values()
                        if rel.created_at >= last_timestamp or rel.updated_at >= last_timestamp
                    ]

                    # Sort by most recent first
                    new_or_updated_rels.sort(key=lambda r: r.updated_at, reverse=True)

                    # Stream each relationship to client
                    for rel in new_or_updated_rels:
                        # Skip if timestamp filter applied
                        if request.since_timestamp and rel.created_at < request.since_timestamp:
                            continue

                        # Apply relationship type filter if specified
                        if request.relationship_types and rel.relationship_type not in request.relationship_types:
                            continue

                        yield self._relationship_to_proto(rel)

                    # Update last timestamp for next poll
                    if new_or_updated_rels:
                        last_timestamp = max(
                            max(rel.updated_at for rel in new_or_updated_rels),
                            max(rel.created_at for rel in new_or_updated_rels)
                        )
                    else:
                        last_timestamp = current_time

                    # Wait before polling again
                    await asyncio.sleep(poll_interval)

        except asyncio.CancelledError:
            # Client disconnected gracefully
            pass
        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))

    # Helper methods
    def _relationship_to_proto(self, rel):
        """Convert Relationship model to protobuf"""
        proto_rel = relationship_pb2.Relationship(
            id=rel.id,
            source_id=rel.source_id,
            source_type=rel.source_type,
            target_id=rel.target_id,
            target_type=rel.target_type,
            relationship_type=rel.relationship_type,
            created_at=rel.created_at,
            updated_at=rel.updated_at,
            lock_status=rel.lock_status,
            strength=rel.strength,
        )

        # Add relationship metadata
        if rel.metadata:
            for k, v in rel.metadata.items():
                proto_rel.metadata[k] = str(v)

        # Add source metadata if present
        if rel.source_metadata:
            for k, v in rel.source_metadata.items():
                proto_rel.source_metadata[k] = str(v)

        # Add target metadata if present
        if rel.target_metadata:
            for k, v in rel.target_metadata.items():
                proto_rel.target_metadata[k] = str(v)

        return proto_rel

    def _path_to_proto(self, path_dict):
        """Convert path dictionary to protobuf"""
        proto_path = relationship_pb2.Path(length=path_dict["length"])

        # Add nodes
        for node in path_dict["nodes"]:
            proto_path.node_ids.append(node["id"])
            proto_path.node_types.append(node["type"])

        # Add relationships
        for rel in path_dict["relationships"]:
            proto_rel = self._relationship_to_proto(rel)
            proto_path.relationships.append(proto_rel)

        return proto_path

    # Add this to your gRPC service

    async def GetGraphForVisualization(self, request, context):
        """Get graph data formatted for visualization"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                graph_data = await repo.get_graph_for_viz(
                    center_node_id=(
                        request.center_node_id
                        if request.HasField("center_node_id")
                        else None
                    ),
                    center_node_type=(
                        request.center_node_type
                        if request.HasField("center_node_type")
                        else None
                    ),
                    depth=request.depth if request.HasField("depth") else 2,
                    limit=request.limit if request.HasField("limit") else 50,
                )

                # Create response
                response = relationship_pb2.GraphVisualizationResponse()

                for node in graph_data["nodes"]:
                    proto_node = response.nodes.add()
                    proto_node.id = node["id"]
                    proto_node.type = node["type"]
                    proto_node.labels.extend(node["labels"])
                    # Add properties as needed

                for link in graph_data["links"]:
                    proto_link = response.links.add()
                    proto_link.id = link["id"]
                    proto_link.source = link["source"]
                    proto_link.target = link["target"]
                    proto_link.type = link["type"]
                    proto_link.relationship_type = link.get("relationship_type", "")

                return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.GraphVisualizationResponse()

    async def CreateEntity(self, request, context):
        """Create a standalone entity"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                entity = await repo.create_entity(
                    entity_id=request.id,
                    entity_type=request.type,
                    metadata=dict(request.metadata),
                )

                if entity:
                    return self._entity_to_proto(entity)
                else:
                    context.set_code(grpc.StatusCode.INTERNAL)
                    context.set_details("Failed to create entity")
                    return relationship_pb2.Entity()

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.Entity()

    async def GetEntity(self, request, context):
        """Get an entity by ID and type"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                entity = await repo.get_entity(
                    entity_id=request.id, entity_type=request.type
                )

                if entity:
                    return self._entity_to_proto(entity)
                else:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details(
                        f"Entity {request.id} of type {request.type} not found"
                    )
                    return relationship_pb2.Entity()

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.Entity()

    async def UpdateEntity(self, request, context):
        """Update an entity"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                entity = await repo.update_entity(
                    entity_id=request.id,
                    entity_type=request.type,
                    metadata=dict(request.metadata),
                )

                if entity:
                    return self._entity_to_proto(entity)
                else:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details(f"Entity {request.id} not found")
                    return relationship_pb2.Entity()

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.Entity()

    async def DeleteEntity(self, request, context):
        """Delete an entity"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                result = await repo.delete_entity(
                    entity_id=request.id, entity_type=request.type, force=request.force
                )

                return relationship_pb2.DeleteEntityResponse(
                    success=result.get("success", False),
                    message=result.get("message", ""),
                    relationships_deleted=result.get("relationships_deleted", 0),
                )

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.DeleteEntityResponse(success=False, message=str(e))

    async def ListEntities(self, request, context):
        """List entities with pagination"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                # Safe filter extraction from proto map
                filters = {}
                metadata_filters = None
                if hasattr(request, 'filters') and request.filters:
                    try:
                        for key, value in request.filters.items():
                            filters[key] = value
                    except (AttributeError, TypeError):
                        filters = dict(request.filters) if request.filters else {}

                # Extract metadata_filters if present (as JSON string in map)
                if "metadata_filters" in filters:
                    try:
                        metadata_filters = json.loads(filters.pop("metadata_filters"))
                    except (json.JSONDecodeError, TypeError):
                        pass

                entities, total = await repo.list_entities(
                    entity_type=request.type if request.type else None,
                    page=request.page if request.page else 1,
                    page_size=request.page_size if request.page_size else 20,
                    filters=filters,
                    metadata_filters=metadata_filters,
                )

                response = relationship_pb2.ListEntitiesResponse(
                    total=total, page=request.page, page_size=request.page_size
                )

                for entity in entities:
                    response.entities.append(self._entity_to_proto(entity))

                return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.ListEntitiesResponse()

    async def GetGraphForVisualization(self, request, context):
        """Get enhanced graph data for visualization"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                graph_data = await repo.get_enhanced_graph_for_viz(
                    center_node_id=(
                        request.center_node_id if request.center_node_id else None
                    ),
                    center_node_type=(
                        request.center_node_type if request.center_node_type else None
                    ),
                    depth=request.depth if request.depth else 2,
                    limit=request.limit if request.limit else 50,
                    relationship_types=(
                        list(request.relationship_types)
                        if request.relationship_types
                        else None
                    ),
                    include_isolated_nodes=request.include_isolated_nodes,
                )

                response = relationship_pb2.GraphVisualizationResponse(
                    total_nodes=graph_data["total_nodes"],
                    total_links=graph_data["total_links"],
                )

                # Add nodes
                for node in graph_data["nodes"]:
                    proto_node = response.nodes.add()
                    proto_node.id = node["id"]
                    proto_node.type = node["type"]
                    proto_node.labels.extend(node["labels"])
                    proto_node.size = node.get("size", 10)
                    proto_node.color = node.get("color", "#A0AEC0")

                    # Add properties
                    for key, value in node["properties"].items():
                        if isinstance(value, (str, int, float, bool)):
                            proto_node.properties[key] = str(value)

                    # Add metrics
                    if "degree" in node:
                        proto_node.metrics["degree"] = float(node["degree"])

                # Add links
                for link in graph_data["links"]:
                    proto_link = response.links.add()
                    proto_link.id = link["id"]
                    proto_link.source = link["source"]
                    proto_link.target = link["target"]
                    proto_link.type = link["type"]
                    proto_link.relationship_type = link.get("relationship_type", "")
                    proto_link.strength = link.get("strength", 50)
                    proto_link.width = link.get("width", 3)

                    # Add properties
                    for key, value in link["properties"].items():
                        if isinstance(value, (str, int, float, bool)):
                            proto_link.properties[key] = str(value)

                # Add type counts
                for node_type, count in graph_data["node_type_counts"].items():
                    response.node_type_counts[node_type] = count

                for rel_type, count in graph_data["relationship_type_counts"].items():
                    response.relationship_type_counts[rel_type] = count

                # Add metadata
                if "metadata" in graph_data:
                    response.metadata.density = graph_data["metadata"].get("density", 0)
                    response.metadata.avg_degree = graph_data["metadata"].get(
                        "avg_degree", 0
                    )
                    response.metadata.connected_components = graph_data["metadata"].get(
                        "connected_components", 1
                    )

                return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.GraphVisualizationResponse()

    # Helper method for entity conversion
    def _entity_to_proto(self, entity_dict):
        """Convert entity dict to protobuf Entity"""
        proto_entity = relationship_pb2.Entity(
            id=entity_dict["id"], type=entity_dict["type"]
        )

        # Add metadata from properties
        properties = entity_dict.get("properties", {})
        if "metadata" in properties and properties["metadata"] is not None:
            metadata = properties["metadata"]
            if isinstance(metadata, dict):
                for k, v in metadata.items():
                    proto_entity.metadata[k] = str(v)
            elif isinstance(metadata, str):
                try:
                    import json
                    metadata = json.loads(metadata)
                    for k, v in metadata.items():
                        proto_entity.metadata[k] = str(v)
                except:
                    pass

        return proto_entity

    async def GetRelationshipWithNodes(self, request, context):
        """Get relationship by ID with both nodes"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)
                result = await repo.get_with_nodes(request.id)

                if not result:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details(f"Relationship {request.id} not found")
                    return relationship_pb2.GetRelationshipWithNodesResponse()

                response = relationship_pb2.GetRelationshipWithNodesResponse()
                response.relationship.CopyFrom(
                    self._relationship_to_proto(result["relationship"])
                )
                response.source.CopyFrom(self._entity_to_proto(result["source"]))
                response.target.CopyFrom(self._entity_to_proto(result["target"]))

                return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.GetRelationshipWithNodesResponse()

    async def DeleteRelationshipWithNodes(self, request, context):
        """Delete relationship and both nodes"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)
                success = await repo.delete_with_nodes(request.id, request.force)

                return relationship_pb2.DeleteRelationshipResponse(
                    success=success,
                    message=(
                        "Deleted successfully with nodes" if success else "Not found"
                    ),
                )

        except ValueError as e:
            context.set_code(grpc.StatusCode.FAILED_PRECONDITION)
            context.set_details(str(e))
            return relationship_pb2.DeleteRelationshipResponse(
                success=False, message=str(e)
            )
        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.DeleteRelationshipResponse(
                success=False, message=str(e)
            )

    async def GetNode(self, request, context):
        """Get a node by ID and type"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)
                node = await repo.get_node(request.node_id, request.node_type)

                if not node:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details(
                        f"Node {request.node_id} of type {request.node_type} not found"
                    )
                    return relationship_pb2.GetNodeResponse()

                response = relationship_pb2.GetNodeResponse()
                response.node.CopyFrom(self._node_to_proto(node))
                return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.GetNodeResponse()

    async def GetNodeRelationships(self, request, context):
        """Get all relationships for a node with optional traversal depth"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                result = await repo.get_node_relationships(
                    node_id=request.node_id,
                    node_type=request.node_type,
                    direction=request.direction,
                    relationship_types=(
                        list(request.relationship_types)
                        if request.relationship_types
                        else None
                    ),
                    depth=request.depth if request.depth else 1,
                )

                response = relationship_pb2.GetNodeRelationshipsResponse()

                if result["node"]:
                    response.node.CopyFrom(self._node_to_proto(result["node"]))

                for rel_data in result["relationships"]:
                    proto_rel = self._relationship_to_proto(rel_data["relationship"])
                    if rel_data["direction"] == "outgoing":
                        response.outgoing_relationships.append(proto_rel)
                    else:
                        response.incoming_relationships.append(proto_rel)

                return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.GetNodeRelationshipsResponse()

    async def UpdateNodeMetadata(self, request, context):
        """Update metadata for a specific node"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                node = await repo.update_node_metadata(
                    node_id=request.node_id,
                    node_type=request.node_type,
                    metadata=dict(request.metadata),
                )

                if not node:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details(
                        f"Node {request.node_id} of type {request.node_type} not found"
                    )
                    return relationship_pb2.UpdateNodeMetadataResponse()

                response = relationship_pb2.UpdateNodeMetadataResponse()
                response.node.CopyFrom(self._node_to_proto(node))
                return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.UpdateNodeMetadataResponse()

    async def GetNodeWithMetadata(self, request, context):
        """Get node with its metadata parsed"""
        try:
            async with db.session() as session:
                repo = RelationshipRepository(session)

                node = await repo.get_node_with_metadata(
                    node_id=request.node_id,
                    node_type=request.node_type,
                )

                if not node:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details(
                        f"Node {request.node_id} of type {request.node_type} not found"
                    )
                    return relationship_pb2.GetNodeWithMetadataResponse()

                response = relationship_pb2.GetNodeWithMetadataResponse()
                response.node.CopyFrom(self._node_to_proto(node))

                if "parsed_metadata" in node:
                    for k, v in node["parsed_metadata"].items():
                        response.parsed_metadata[k] = str(v)

                return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.GetNodeWithMetadataResponse()

    # Helper method for node conversion
    def _node_to_proto(self, node_dict):
        """Convert node dict to protobuf VisualizationNode"""
        proto_node = relationship_pb2.VisualizationNode(
            id=node_dict["id"],
            type=node_dict["type"],
        )
        proto_node.labels.extend(node_dict.get("labels", []))

        properties = node_dict.get("properties", {})
        for k, v in properties.items():
            if isinstance(v, (str, int, float, bool)):
                proto_node.properties[k] = str(v)

        return proto_node

    async def ForceUnlock(self, request, context):
        """Force unlock a relationship (admin only)"""
        try:
            # Log the admin key comparison (remove in production)
            async with db.session() as session:
                repo = RelationshipRepository(session)

                success = await repo.force_unlock(request.id, request.admin_key)
                
                if success:
                    # Get the updated relationship to return
                    rel = await repo.get(request.id)
                    response = relationship_pb2.ForceUnlockResponse(
                        success=True,
                        message="Unlocked successfully",
                        unlocked_by="admin",
                        unlocked_at=str(int(datetime.utcnow().timestamp())),
                    )
                    if rel:
                        response.relationship.CopyFrom(self._relationship_to_proto(rel))
                    return response
                else:
                    return relationship_pb2.ForceUnlockResponse(
                        success=False,
                        message="Failed to unlock",
                    )

        except ValueError as e:
            context.set_code(grpc.StatusCode.PERMISSION_DENIED)
            context.set_details(str(e))
            return relationship_pb2.ForceUnlockResponse(success=False, message=str(e))
        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return relationship_pb2.ForceUnlockResponse(success=False, message=str(e))

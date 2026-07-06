import grpc
from generated import custom_attribute_pb2, custom_attribute_pb2_grpc
from database import get_sync_db_session
from models import CustomAttribute
import logging
from uuid import UUID
from sqlalchemy import select, cast, String, and_, func
from sqlalchemy.dialects.postgresql import ENUM

from google.protobuf.struct_pb2 import Struct
from google.protobuf.json_format import MessageToDict

logging.basicConfig(level=logging.INFO)

logger = logging.getLogger(__name__)


class CustomAttributeService(custom_attribute_pb2_grpc.CustomAttributeServiceServicer):

         
    async def CreateCustomAttribute(self, request, context):
        """Create Custom Attribute with metadatas and specifications support."""
        try:
            # --- Convert Struct → dict for metadatas ---
            metadatas_dict = MessageToDict(request.metadatas) if request.metadatas else {}
            
            # --- Convert Struct → dict for specifications ---
            specifications_dict = MessageToDict(request.specifications) if request.specifications else {}

            attribute_data = {
                "account_id": request.account_id,
                "name": request.name,
                "type": request.type,
                "value": request.value,
                "metadatas": metadatas_dict,
                "specifications": specifications_dict
            }

            with get_sync_db_session() as db:
                new_attr = CustomAttribute(**attribute_data)

                db.add(new_attr)
                db.commit()
                db.refresh(new_attr)

                # ---- Build response ----
                response = custom_attribute_pb2.CustomAttributeResponse(
                    id=str(new_attr.id),
                    account_id=str(new_attr.account_id),
                    name=new_attr.name,
                    type=new_attr.type,
                    value=new_attr.value,
                    created_at=new_attr.created_at.isoformat() if new_attr.created_at else "",
                    updated_at=new_attr.updated_at.isoformat() if new_attr.updated_at else "",
                    deleted_at=new_attr.deleted_at.isoformat() if new_attr.deleted_at else "",
                    is_active=new_attr.is_active if new_attr.is_active is not None else True,
                )

                # Adding metadatas to response
                if new_attr.metadatas:
                    struct_obj = Struct()
                    struct_obj.update(new_attr.metadatas)
                    response.metadatas.CopyFrom(struct_obj)
                
                # Adding specifications to response
                if new_attr.specifications:
                    struct_obj = Struct()
                    struct_obj.update(new_attr.specifications)
                    response.specifications.CopyFrom(struct_obj)

            return response

        except Exception as e:
            logger.exception("Error in CreateCustomAttribute")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            return custom_attribute_pb2.CustomAttributeResponse()
    
    async def GetCustomAttribute(self, request, context):
        """Get a single custom attribute by ID."""
        try:
            attr_id = request.id
            if not attr_id:
                await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "ID is required")
                return

            with get_sync_db_session() as db:
                custom_attr = (
                    db.query(CustomAttribute)
                    .filter(CustomAttribute.id == UUID(attr_id))
                    .first()
                )

                if not custom_attr:
                    await context.abort(grpc.StatusCode.NOT_FOUND, "Custom attribute not found")
                    return

                # Build response
                response = custom_attribute_pb2.CustomAttributeResponse(
                    id=str(custom_attr.id),
                    account_id=str(custom_attr.account_id),
                    name=custom_attr.name,
                    type=custom_attr.type,
                    value=custom_attr.value or "",
                    created_at=custom_attr.created_at.isoformat() if custom_attr.created_at else "",
                    updated_at=custom_attr.updated_at.isoformat() if custom_attr.updated_at else "",
                    deleted_at=custom_attr.deleted_at.isoformat() if custom_attr.deleted_at else "",
                    is_active=custom_attr.is_active if custom_attr.is_active is not None else True,
                )

                # Convert metadatas dict → Struct
                if custom_attr.metadatas:
                    struct_obj = Struct()
                    struct_obj.update(custom_attr.metadatas)
                    response.metadatas.CopyFrom(struct_obj)
                
                # Convert specifications dict → Struct
                if custom_attr.specifications:
                    struct_obj = Struct()
                    struct_obj.update(custom_attr.specifications)
                    response.specifications.CopyFrom(struct_obj)

                return response

        except Exception as e:
            logger.exception("Error in GetCustomAttribute")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            return custom_attribute_pb2.CustomAttributeResponse()
        
    async def UpdateCustomAttribute(self, request, context):
        """Update CustomAttribute with full metadata support."""
        try:
            attr_id = request.id  # IMPORTANT: Update should use ID, not account_id
            if not attr_id:
                await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "ID is required for update")
                return

            with get_sync_db_session() as db:
                # Fetch object
                custom_attr = (
                    db.query(CustomAttribute)
                    .filter(CustomAttribute.id == UUID(attr_id))
                    .first()
                )

                if not custom_attr:
                    await context.abort(grpc.StatusCode.NOT_FOUND, "Custom attribute not found")
                    return

                # ---------------------------
                #   Update normal fields
                # ---------------------------
                if request.account_id:
                    custom_attr.account_id = request.account_id

                if request.name:
                    custom_attr.name = request.name

                if request.type:
                    custom_attr.type = request.type

                if request.value:
                    custom_attr.value = request.value

                if request.is_active is not None:
                    custom_attr.is_active = request.is_active

                # ---------------------------
                #   Update metadatas (merge)
                # ---------------------------
                if request.metadatas is not None:
                    from google.protobuf.json_format import MessageToDict

                    # Convert Struct → python dict
                    new_meta = MessageToDict(request.metadatas)

                    # Ensure existing metadata is dict
                    current_meta = custom_attr.metadatas or {}

                    # Merge dictionaries (shallow merge)
                    current_meta.update(new_meta)

                    custom_attr.metadatas = current_meta

                # ---------------------------
                #   Update specifications
                # ---------------------------
                if request.specifications is not None:
                    from google.protobuf.json_format import MessageToDict

                    # Convert Struct → python dict
                    new_specs = MessageToDict(request.specifications)
                    custom_attr.specifications = new_specs

                db.add(custom_attr)
                db.commit()
                db.refresh(custom_attr)

                # ---------------------------
                #   Convert ORM → Proto
                # ---------------------------
                response = custom_attribute_pb2.CustomAttributeResponse(
                    id=str(custom_attr.id),
                    account_id=str(custom_attr.account_id),
                    name=custom_attr.name,
                    type=custom_attr.type,
                    value=custom_attr.value,
                    created_at=custom_attr.created_at.isoformat() if custom_attr.created_at else "",
                    updated_at=custom_attr.updated_at.isoformat() if custom_attr.updated_at else "",
                    deleted_at=custom_attr.deleted_at.isoformat() if custom_attr.deleted_at else "",
                    is_active=custom_attr.is_active,
                )

                # Convert metadatas dict → Struct
                if custom_attr.metadatas:
                    struct_obj = Struct()
                    struct_obj.update(custom_attr.metadatas)
                    response.metadatas.CopyFrom(struct_obj)
                
                # Convert specifications dict → Struct
                if custom_attr.specifications:
                    struct_obj = Struct()
                    struct_obj.update(custom_attr.specifications)
                    response.specifications.CopyFrom(struct_obj)

                return response

        except Exception as e:
            logger.exception("Error in UpdateCustomAttribute")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            return custom_attribute_pb2.CustomAttributeResponse()    

    async def DeleteCustomAttribute(self, request, context):
        """Delete a custom attribute"""
        try:
            # request fields
            attribute_id = request.id   # ID coming from proto

            if not attribute_id:
                await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "ID is required")
                return custom_attribute_pb2.DeleteCustomAttributeResponse(success=False)

            # DB Operations
            with get_sync_db_session() as db:
                custom_attr = (
                    db.query(CustomAttribute)
                    .filter(CustomAttribute.id == UUID(attribute_id))
                    .first()
                )

                if not custom_attr:
                    await context.abort(grpc.StatusCode.NOT_FOUND, "Custom attribute not found")
                    return custom_attribute_pb2.DeleteCustomAttributeResponse(success=False)

                db.delete(custom_attr)
                db.commit()

            # Success response - proto expects bool success
            return custom_attribute_pb2.DeleteCustomAttributeResponse(success=True)

        except Exception as e:
            logger.exception("Error in DeleteCustomAttribute")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            return custom_attribute_pb2.DeleteCustomAttributeResponse(success=False)    
    

    async def ListCustomAttribute(self, request, context):
        try:
            # --- Pagination: proto uses page/page_size ---
            page = getattr(request, "page", 1) if getattr(request, "page", 0) > 0 else 1
            page_size = getattr(request, "page_size", 20) if getattr(request, "page_size", 0) > 0 else 20
            
            # Calculate skip/limit from page/page_size for database query
            skip = (page - 1) * page_size
            limit = page_size

            # Build base select and collect where clauses so we can reuse them for count
            base_select = select(CustomAttribute)
            where_clauses = []

            # --- search_key    .fields (map<string,string>) ---
            if getattr(request, "search_key", None) and getattr(request.search_key, "fields", None):
                for key, value in request.search_key.fields.items():
                    column = getattr(CustomAttribute, key, None)

                    if column is None or value is None or str(value) == "":
                        continue

                    # ENUM → use exact match
                    if isinstance(column.type, ENUM):
                        where_clauses.append(column == value)

                    # Boolean → exact match
                    elif str(column.type).lower().startswith("boolean"):
                        where_clauses.append(column == value)

                    # Everything else → safe fuzzy search
                    else:
                        where_clauses.append(
                            cast(column, String).ilike(f"%{value}%")
                        )

            # --- search_key.metadatas (Struct) - search in metadatas field ---
            if getattr(request, "search_key", None) and getattr(request.search_key, "metadatas", None):
                try:
                    search_meta = MessageToDict(request.search_key.metadatas)
                except Exception:
                    search_meta = {}
                for key, value in (search_meta or {}).items():
                    # JSONB key existence + text match (Postgres JSONB)
                    try:
                        where_clauses.append(
                            and_(
                                CustomAttribute.metadatas.has_key(key),  # JSONB contains key
                                cast(CustomAttribute.metadatas[key].astext, String).ilike(f"%{value}%")
                            )
                        )
                    except Exception:
                        # fallback: try equality on textualized value
                        where_clauses.append(cast(CustomAttribute.metadatas[key].astext, String) == str(value))

            # --- filter.fields (map<string,string>) ---
            if getattr(request, "filter", None) and getattr(request.filter, "fields", None):
                for key, value in request.filter.fields.items():
                    column = getattr(CustomAttribute, key, None)
                    if column is not None:
                        where_clauses.append(column == value)

            # --- filter.metadatas (Struct) - filter in metadatas field ---
            if getattr(request, "filter", None) and getattr(request.filter, "metadatas", None):
                try:
                    filter_meta = MessageToDict(request.filter.metadatas)
                except Exception:
                    filter_meta = {}
                for key, value in (filter_meta or {}).items():
                    try:
                        where_clauses.append(
                            and_(
                                CustomAttribute.metadatas.has_key(key),
                                CustomAttribute.metadatas[key].astext == str(value)
                            )
                        )
                    except Exception:
                        where_clauses.append(cast(CustomAttribute.metadatas[key].astext, String) == str(value))

            # Apply where clauses to query
            for clause in where_clauses:
                base_select = base_select.where(clause)

            # Apply pagination
            query = base_select.offset(skip).limit(limit)

            # Execute queries (note: using sync-style session as in other methods)
            with get_sync_db_session() as db:
                result = db.execute(query)
                rows = result.scalars().all()

                # Count total matching rows — reuse where_clauses on a count query
                count_query = select(func.count()).select_from(CustomAttribute)
                for clause in where_clauses:
                    count_query = count_query.where(clause)
                total_result = db.execute(count_query)
                total = int(total_result.scalar() or 0)

            # Build response
            response = custom_attribute_pb2.ListCustomAttributeResponse()
            
            # Calculate total_pages
            total_pages = (total + page_size - 1) // page_size if page_size > 0 else 1
            
            # Set pagination fields directly (proto has total, page, page_size, total_pages)
            response.total = total
            response.page = page
            response.page_size = page_size
            response.total_pages = total_pages
            
            for row in rows:
                item = response.items.add()
                item.id = str(row.id)
                item.account_id = str(row.account_id) if row.account_id else ""
                item.name = row.name or ""
                item.type = str(row.type) if row.type else ""
                item.value = row.value or ""
                item.created_at = row.created_at.isoformat() if getattr(row, "created_at", None) else ""
                item.updated_at = row.updated_at.isoformat() if getattr(row, "updated_at", None) else ""
                item.deleted_at = row.deleted_at.isoformat() if getattr(row, "deleted_at", None) else ""
                item.is_active = row.is_active if getattr(row, "is_active", None) is not None else True

                # metadatas: convert dict -> Struct and CopyFrom
                if getattr(row, "metadatas", None):
                    try:
                        struct_obj = Struct()
                        # row.metadatas should be a dict (from your ORM)
                        struct_obj.update(row.metadatas)
                        item.metadatas.CopyFrom(struct_obj)
                    except Exception:
                        # safe fallback: populate keys as strings
                        for k, v in (row.metadatas or {}).items():
                            item.metadatas[k] = "" if v is None else str(v)
                
                # specifications: convert dict -> Struct and CopyFrom
                if getattr(row, "specifications", None):
                    try:
                        struct_obj = Struct()
                        struct_obj.update(row.specifications)
                        item.specifications.CopyFrom(struct_obj)
                    except Exception:
                        # safe fallback: populate keys as strings
                        for k, v in (row.specifications or {}).items():
                            item.specifications[k] = "" if v is None else str(v)

            return response

        except Exception as e:
            logger.exception("Error in ListCustomAttribute")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            # Return empty response on error
            return custom_attribute_pb2.ListCustomAttributeResponse(
                items=[],
                total=0,
                page=getattr(request, "page", 1) if hasattr(request, "page") else 1,
                page_size=getattr(request, "page_size", 20) if hasattr(request, "page_size") else 20,
                total_pages=0
            )
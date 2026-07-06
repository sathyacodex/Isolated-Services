from database import get_db_session
from models import  Support
from uuid import UUID
import math
from sqlalchemy import select, cast, String, and_, or_, func
from google.protobuf.struct_pb2 import Struct
from generated import support_pb2, support_pb2_grpc
from google.protobuf.json_format import MessageToDict
from base_logger import log_handler


def struct_to_dict(struct_obj: Struct):
    """Convert protobuf Struct to a Python dict."""
    return {k: v for k, v in struct_obj.items()}

def struct_to_dict(struct_obj):
    """Convert protobuf Struct to dict safely."""
    if struct_obj and struct_obj.ListFields():
        return MessageToDict(struct_obj)
    return {}


class SupportService(support_pb2_grpc.SupportServiceServicer):

         
    async def CreateSupport(self, request, context):
        """Create support service with meta_data support."""
        try:
            print("Request received:", request)

            # --- Convert Struct → dict ---
            meta_data_dict = dict(request.meta_data) if request.meta_data else {}

            support_data = {
                "account_id": request.account_id,
                "lookup_id": request.lookup_id,
                "title": request.title,
                "description": request.description,
                "type": request.type,
                "asset_path": request.asset_path,
                "room_id": request.room_id,
                "severity": request.severity,
                "status": request.status,
                "meta_data": meta_data_dict
            }
            
            log_handler.info(f"Creating Support with data: {support_data}")

            with get_db_session() as db:
                new_attr = Support(**support_data)

                db.add(new_attr)
                db.commit()
                db.refresh(new_attr)

                # ---- Build response ----
                response = support_pb2.BaseSupport(
                    id=str(new_attr.id),
                    account_id=str(new_attr.account_id),
                    lookup_id = str(new_attr.lookup_id),
                    title=new_attr.title,
                    description=new_attr.description,
                    type=new_attr.type,
                    asset_path=new_attr.asset_path,
                    room_id=new_attr.room_id,
                    severity=new_attr.severity,
                    status=new_attr.status,
                    created_at=new_attr.created_at.isoformat() if new_attr.created_at else "",
                    updated_at=new_attr.updated_at.isoformat() if new_attr.updated_at else "",
                    is_active=new_attr.is_active if new_attr.is_active is not None else True,
                )

                # Adding meta_data to response
                if new_attr.meta_data:
                    for k, v in new_attr.meta_data.items():
                        response.meta_data[k] = "" if v is None else str(v)

            return support_pb2.CreateSupportResponse(data=response)

        except Exception as e:
            log_handler.exception("Error in CreateSupport")
            return support_pb2.CreateSupportResponse(
                error=support_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
    
    async def GetSupport(self, request, context):
        try:
            log_handler.info(f"GetSupport request: {request}")
            with get_db_session() as db:
                item = db.query(Support).filter(Support.id == request.id).first()

                if not item:
                    log_handler.error(f"Support not found for ID: {request.id}")
                    return support_pb2.CreateSupportResponse(
                        error=support_pb2.ErrorResponse(
                            status="error",
                            message='Support not found'
                        )
                    )
                log_handler.info(f"Retrieved Feedback with ID: {item.id}")

                response = support_pb2.BaseSupport(
                    id=str(item.id),
                    account_id=str(item.account_id),
                    lookup_id = str(item.lookup_id),
                    title=item.title,
                    description=item.description,
                    type=item.type,
                    asset_path=item.asset_path,
                    room_id=item.room_id,
                    severity=item.severity,
                    status=item.status,
                    created_at=item.created_at.isoformat() if item.created_at else "",
                    updated_at=item.updated_at.isoformat() if item.updated_at else "",
                    is_active=item.is_active if item.is_active is not None else True,
                )
                # Adding meta_data to response
                if item.meta_data:
                    for k, v in item.meta_data.items():
                        response.meta_data[k] = "" if v is None else str(v)
                        
                return support_pb2.CreateSupportResponse(data=response)

        except Exception as e:
            log_handler.exception("Error in GetSupport")
            return support_pb2.CreateSupportResponse(
                error=support_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
        
    async def UpdateSupport(self, request, context):
        """Update support service with meta_data support."""
        try:
            log_handler.info(f"UpdateSupport request: {request}")
            with get_db_session() as db:

                #----------------------------------------------------
                # Fetch object using ID
                #----------------------------------------------------
                obj = db.query(Support).filter(Support.id == request.id).first()
                if not obj:
                    return support_pb2.CreateSupportResponse(
                        error=support_pb2.ErrorResponse(
                            status="error",
                            message="Support data not found"
                        )
                    )

                #----------------------------------------------------
                # Update normal fields only if provided
                #----------------------------------------------------
                if request.account_id:
                    obj.account_id = request.account_id

                if request.lookup_id:
                    obj.lookup_id = request.lookup_id

                if request.title:
                    obj.title = request.title

                if request.description:
                    obj.description = request.description

                if request.type:
                    obj.type = request.type

                if request.asset_path:
                    obj.asset_path = request.asset_path

                if request.room_id:
                    obj.room_id = request.room_id

                # FIXED incorrect field name: servity → severity
                if request.severity:
                    obj.severity = request.severity

                if request.status:
                    obj.status = request.status

                #----------------------------------------------------
                #   Update meta_data (MERGE) — same as reference
                #----------------------------------------------------
                if request.meta_data is not None:

                    # Convert Struct → python dict
                    new_meta = MessageToDict(request.meta_data)

                    # Ensure existing metadata is dict
                    current_meta = obj.meta_data or {}

                    # Merge
                    current_meta.update(new_meta)

                    obj.meta_data = current_meta

                #----------------------------------------------------
                # Save changes
                #----------------------------------------------------
                db.add(obj)
                db.commit()
                db.refresh(obj)

                #----------------------------------------------------
                # Build Response (NO build_base_support)
                #----------------------------------------------------
                response = support_pb2.BaseSupport(
                    id=str(obj.id),
                    created_at=obj.created_at.isoformat() if obj.created_at else "",
                    updated_at=obj.updated_at.isoformat() if obj.updated_at else "",
                    is_active=obj.is_active if obj.is_active is not None else True,
                    account_id=str(obj.account_id),
                    lookup_id=str(obj.lookup_id),
                    title=obj.title,
                    description=obj.description or "",
                    type=obj.type,
                    asset_path=obj.asset_path or "",
                    room_id=obj.room_id or "",
                    severity=obj.severity,
                    status=obj.status,
                )

                # Fill metadata Struct
                if obj.meta_data:
                    struct_obj = Struct()
                    struct_obj.update(obj.meta_data)
                    response.meta_data.CopyFrom(struct_obj)
                log_handler.info(f"Support updated successfully for ID: {obj.id}")

                return support_pb2.CreateSupportResponse(data=response)

        except Exception as e:
            log_handler.exception("Error in UpdateSupport")
            return support_pb2.CreateSupportResponse(
                error=support_pb2.ErrorResponse(status="error", message=str(e))
            )
    async def ListSupport(self, request, context):
        """List support records with search, filters, meta_data search, and pagination."""
        try:
            # --- normalize pagination from proto (page, page_size) ---
            page = request.page if getattr(request, "page", 0) and request.page > 0 else 1
            page_size = request.page_size if getattr(request, "page_size", 0) and request.page_size > 0 else 20
            skip = (page - 1) * page_size
            limit = page_size

            # Build base select and collect where clauses so we can reuse them for count
            base_select = select(Support)
            where_clauses = []

            # --- direct id / account_id filters from top-level fields ---
            # only add if provided and non-empty (prevents ''::uuid)
            if getattr(request, "id", None) and str(request.id).strip() != "":
                where_clauses.append(Support.id == request.id)

            if getattr(request, "account_id", None) and str(request.account_id).strip() != "":
                where_clauses.append(Support.account_id == request.account_id)

            # --- global search: apply to title and description (and type optionally) ---
            if getattr(request, "search", None) and str(request.search).strip() != "":
                search_val = f"%{request.search}%"
                where_clauses.append(
                    or_(
                        Support.title.ilike(search_val),
                        Support.description.ilike(search_val),
                        cast(Support.type, String).ilike(search_val)
                    )
                )

            # --- search_key.fields (map<string,string>) ---
            if getattr(request, "search_key", None) and getattr(request.search_key, "fields", None):
                for key, value in request.search_key.fields.items():
                    if value is None or str(value).strip() == "":
                        continue
                    column = getattr(Support, key, None)
                    if column is not None:
                        # try to inspect the column type and use ilike for text-like
                        try:
                            col_type = str(column.type).lower()
                        except Exception:
                            col_type = ""
                        if "varchar" in col_type or "text" in col_type:
                            where_clauses.append(column.ilike(f"%{value}%"))
                        else:
                            # cast non-text to string and ilike
                            where_clauses.append(cast(column, String).ilike(f"%{value}%"))

            # --- search_key.meta_data (Struct) ---
            if getattr(request, "search_key", None) and getattr(request.search_key, "meta_data", None):
                try:
                    search_meta = MessageToDict(request.search_key.meta_data)
                except Exception:
                    search_meta = {}
                for key, value in (search_meta or {}).items():
                    if value is None or str(value) == "":
                        continue
                    # JSONB key existence + text match
                    try:
                        where_clauses.append(
                            and_(
                                Support.meta_data.has_key(key),  # JSONB contains key
                                cast(Support.meta_data[key].astext, String).ilike(f"%{value}%")
                            )
                        )
                    except Exception:
                        # fallback: equality of textualized value
                        where_clauses.append(cast(Support.meta_data[key].astext, String) == str(value))

            # --- filter.fields (map<string,string>) exact matches ---
            if getattr(request, "filter", None) and getattr(request.filter, "fields", None):
                for key, value in request.filter.fields.items():
                    if value is None:
                        continue
                    column = getattr(Support, key, None)
                    if column is not None:
                        where_clauses.append(column == value)

            # --- filter.meta_data (Struct) exact matches ---
            if getattr(request, "filter", None) and getattr(request.filter, "meta_data", None):
                try:
                    filter_meta = MessageToDict(request.filter.meta_data)
                except Exception:
                    filter_meta = {}
                for key, value in (filter_meta or {}).items():
                    if value is None:
                        continue
                    try:
                        where_clauses.append(
                            and_(
                                Support.meta_data.has_key(key),
                                Support.meta_data[key].astext == str(value)
                            )
                        )
                    except Exception:
                        log_handler.warning(f"Failed to build meta_data filter for key: {key}, value: {value}")
                        where_clauses.append(cast(Support.meta_data[key].astext, String) == str(value))

            # Apply where clauses to base_select
            for clause in where_clauses:
                base_select = base_select.where(clause)

            # Apply ordering, pagination
            query = base_select.order_by(Support.created_at.desc()).offset(skip).limit(limit)
            
            # Print the actual SQL query to be executed
            print("SQL Query:", str(query.compile(compile_kwargs={"literal_binds": True})))

            # Execute queries
            with get_db_session() as db:
                result = db.execute(query)
                rows = result.scalars().all()

                # Count total matching rows — reuse where_clauses on a count query
                count_query = select(func.count()).select_from(Support)
                for clause in where_clauses:
                    count_query = count_query.where(clause)
                total_result = db.execute(count_query)
                total = int(total_result.scalar() or 0)

            # Build response
            response = support_pb2.SupportListResponse()
            for row in rows:
                item = support_pb2.BaseSupport()
                item.id = str(row.id)
                item.created_at = row.created_at.isoformat() if getattr(row, "created_at", None) else ""
                item.updated_at = row.updated_at.isoformat() if getattr(row, "updated_at", None) else ""
                item.is_active = row.is_active if getattr(row, "is_active", None) is not None else True
                item.account_id = str(row.account_id) if getattr(row, "account_id", None) else ""
                item.lookup_id = str(row.lookup_id) if getattr(row, "lookup_id", None) else ""
                item.title = row.title or ""
                item.description = row.description or ""
                item.type = str(row.type) if getattr(row, "type", None) else ""
                item.asset_path = row.asset_path or ""
                item.room_id = row.room_id or ""
                item.severity = str(row.severity) if getattr(row, "severity", None) else ""
                item.status = str(row.status) if getattr(row, "status", None) else ""

                # meta_data: convert dict -> Struct and CopyFrom
                if getattr(row, "meta_data", None):
                    try:
                        struct_obj = Struct()
                        struct_obj.update(row.meta_data)
                        item.meta_data.CopyFrom(struct_obj)
                    except Exception:
                        for k, v in (row.meta_data or {}).items():
                            item.meta_data[k] = "" if v is None else str(v)

                response.items.append(item)

            # pagination fields
            response.total = total
            response.page = page
            response.page_size = page_size
            response.total_pages = math.ceil(total / page_size) if page_size > 0 else 1

            return response

        except Exception as e:
            # keep the response type consistent with proto (no error field in SupportListResponse)
            # log the exception server-side and return an empty paginated response with error info in page_size=0
            log_handler.exception("Error in ListSupport")
            return support_pb2.SupportListResponse(
                items=[],
                total=0,
                page=1,
                page_size=page_size,
                total_pages=0
            )
        
    async def DeleteSupport(self, request, context):
        """Delete a support record"""
        try:
            support_id = request.id  # ID coming from proto
            log_handler.info(f"DeleteSupport request for ID: {support_id}")
            if not support_id:
                return support_pb2.DeleteSupportResponse(
                    error=support_pb2.ErrorResponse(
                        status="error",
                        message="id is required"
                    )
                )

            # DB Operations
            with get_db_session() as db:
                support_obj = (
                    db.query(Support)
                    .filter(Support.id == UUID(support_id))
                    .first()
                )

                if not support_obj:
                    return support_pb2.DeleteSupportResponse(
                        error=support_pb2.ErrorResponse(
                            status="error",
                            message="support not found"
                        )
                    )

                db.delete(support_obj)
                db.commit()

            # Success Response
            return support_pb2.DeleteSupportResponse(
                message="Support deleted successfully"
            )

        except Exception as e:
            log_handler.exception("Error in DeleteSupport")
            return support_pb2.DeleteSupportResponse(
                error=support_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )    
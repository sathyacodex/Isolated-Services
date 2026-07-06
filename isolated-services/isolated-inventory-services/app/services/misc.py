import grpc
from generated import misc_pb2
from generated import misc_pb2_grpc

from models import Misc
from database import get_sync_db_session
from datetime import datetime, timezone

from sqlalchemy import select, cast, String, and_, func
from google.protobuf.json_format import MessageToDict
from google.protobuf.struct_pb2 import Struct

import logging

logging.basicConfig(level=logging.INFO)

logger = logging.getLogger(__name__)

class MiscService(misc_pb2_grpc.MiscServiceServicer):

    async def CreateMisc(self, request, context):
        try:
            with get_sync_db_session() as db:
                # type, currency, and cost_type are plain strings now (no enums)
                new_misc = Misc(
                    account_id=str(request.account_id),
                    name=request.name,
                    currency=request.currency,
                    value=request.value,
                    type=request.type,
                    cost_type=request.cost_type,
                    metadatas=MessageToDict(request.metadatas) if request.metadatas else {},
                )

                db.add(new_misc)
                db.commit()
                db.refresh(new_misc)

                response = misc_pb2.MiscResponse(
                    id=str(new_misc.id),
                    account_id=str(new_misc.account_id),
                    name=new_misc.name,
                    currency=new_misc.currency or "",
                    value=new_misc.value or "",
                    type=new_misc.type or "",
                    cost_type=new_misc.cost_type or "",
                    created_at=new_misc.created_at.isoformat() if new_misc.created_at else "",
                    updated_at=new_misc.updated_at.isoformat() if new_misc.updated_at else "",
                    deleted_at=new_misc.deleted_at.isoformat() if new_misc.deleted_at else "",
                    is_active=new_misc.is_active if new_misc.is_active is not None else True,
                )

                # Convert metadatas dict → Struct
                if new_misc.metadatas:
                    struct_obj = Struct()
                    struct_obj.update(new_misc.metadatas)
                    response.metadatas.CopyFrom(struct_obj)

                return response

        except Exception as e:
            logger.exception("Misc creation failed")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            return misc_pb2.MiscResponse()

    async def GetMisc(self, request, context):
        try:
            with get_sync_db_session() as db:
                result = db.get(Misc, request.id)

                if not result:
                    await context.abort(grpc.StatusCode.NOT_FOUND, "Misc not found")
                    return

                # type, currency, and cost_type are stored as strings; just echo them back
                response = misc_pb2.MiscResponse(
                    id=str(result.id),
                    account_id=str(result.account_id),
                    name=result.name,
                    currency=result.currency or "",
                    value=result.value or "",
                    type=result.type or "",
                    cost_type=result.cost_type or "",
                    created_at=result.created_at.isoformat() if result.created_at else "",
                    updated_at=result.updated_at.isoformat() if result.updated_at else "",
                    deleted_at=result.deleted_at.isoformat() if result.deleted_at else "",
                    is_active=result.is_active if result.is_active is not None else True,
                )

                # Convert metadatas dict → Struct
                if result.metadatas:
                    struct_obj = Struct()
                    struct_obj.update(result.metadatas)
                    response.metadatas.CopyFrom(struct_obj)

                return response

        except Exception as e:
            logger.exception("Get misc failed")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            return misc_pb2.MiscResponse()

    async def UpdateMisc(self, request, context):
        try:
            with get_sync_db_session() as db:
                misc: Misc = db.get(Misc, request.id)

                if not misc:
                    await context.abort(grpc.StatusCode.NOT_FOUND, "Misc not found")
                    return

                # Simple string updates now that enums are removed from proto
                if request.name:
                    misc.name = request.name
                if request.value:
                    misc.value = request.value
                if request.type:
                    misc.type = request.type
                if request.currency:
                    misc.currency = request.currency
                if request.cost_type:
                    misc.cost_type = request.cost_type
                if request.is_active is not None:
                    misc.is_active = request.is_active

                # Update metadatas (merge)
                if request.metadatas is not None:
                    # Convert Struct → python dict
                    new_meta = MessageToDict(request.metadatas)
                    # Ensure existing metadata is dict
                    current_meta = misc.metadatas or {}
                    # Merge dictionaries (shallow merge)
                    current_meta.update(new_meta)
                    misc.metadatas = current_meta

                db.commit()
                db.refresh(misc)

                response = misc_pb2.MiscResponse(
                    id=str(misc.id),
                    account_id=str(misc.account_id),
                    name=misc.name,
                    currency=misc.currency or "",
                    value=misc.value or "",
                    type=misc.type or "",
                    cost_type=misc.cost_type or "",
                    created_at=misc.created_at.isoformat() if misc.created_at else "",
                    updated_at=misc.updated_at.isoformat() if misc.updated_at else "",
                    deleted_at=misc.deleted_at.isoformat() if misc.deleted_at else "",
                    is_active=misc.is_active if misc.is_active is not None else True,
                )

                # Convert metadatas dict → Struct
                if misc.metadatas:
                    struct_obj = Struct()
                    struct_obj.update(misc.metadatas)
                    response.metadatas.CopyFrom(struct_obj)

                return response

        except Exception as e:
            logger.exception("Misc update failed")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            return misc_pb2.MiscResponse()

    async def DeleteMisc(self, request, context):
        try:
            with get_sync_db_session() as db:
                misc = db.get(Misc, request.id)

                if not misc:
                    await context.abort(grpc.StatusCode.NOT_FOUND, "Misc not found")
                    return

                misc.is_active = False
                misc.deleted_at = datetime.now(timezone.utc) 

                db.commit()
                db.refresh(misc)

                return misc_pb2.DeleteMiscResponse(success=True)

        except Exception as e:
            logger.exception("Misc deletion failed")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            return misc_pb2.DeleteMiscResponse(success=False)
        

    async def ListMisc(self, request, context):
        try:
            with get_sync_db_session() as db:
                query = select(Misc)

                # Handle search_key.fields (map<string, string>)
                if getattr(request, "search_key", None) and request.search_key:
                    for key, value in getattr(request.search_key, "fields", {}).items():
                        column = getattr(Misc, key, None)
                        if column is not None:
                            try:
                                col_type = str(column.type).lower()
                            except Exception:
                                col_type = ""
                            if "varchar" in col_type or "text" in col_type:
                                query = query.where(column.ilike(f"%{value}%"))
                            else:
                                query = query.where(cast(column, String).ilike(f"%{value}%"))

                # --- search_key.metadatas (Struct) - search in metadatas field ---
                if getattr(request, "search_key", None) and getattr(request.search_key, "metadatas", None):
                    try:
                        search_meta = MessageToDict(request.search_key.metadatas)
                    except Exception:
                        search_meta = {}
                    for key, value in (search_meta or {}).items():
                        try:
                            query = query.where(
                                and_(
                                    Misc.metadatas.has_key(key),
                                    cast(Misc.metadatas[key].astext, String).ilike(f"%{value}%"),
                                )
                            )
                        except Exception:
                            query = query.where(cast(Misc.metadatas[key].astext, String) == str(value))

                # Handle filter.fields (map<string, string>)
                if getattr(request, "filter", None) and request.filter:
                    for key, value in getattr(request.filter, "fields", {}).items():
                        column = getattr(Misc, key, None)
                        if column is not None:
                            query = query.where(column == value)

                # --- filter.metadatas (Struct) - filter in metadatas field ---
                if getattr(request, "filter", None) and getattr(request.filter, "metadatas", None):
                    try:
                        filter_meta = MessageToDict(request.filter.metadatas)
                    except Exception:
                        filter_meta = {}
                    for key, value in (filter_meta or {}).items():
                        try:
                            query = query.where(
                                and_(
                                    Misc.metadatas.has_key(key),
                                    Misc.metadatas[key].astext == str(value),
                                )
                            )
                        except Exception:
                            query = query.where(cast(Misc.metadatas[key].astext, String) == str(value))

                # Pagination: request now uses page/page_size (changed from skip/limit)
                page = getattr(request, "page", 1) if getattr(request, "page", 0) > 0 else 1
                page_size = getattr(request, "page_size", 20) if getattr(request, "page_size", 0) > 0 else 20
                
                # Calculate skip/limit from page/page_size for database query
                skip = (page - 1) * page_size
                limit = page_size

                # Total count before pagination
                total_query = select(func.count()).select_from(query.subquery())
                total_result = db.execute(total_query)
                total = total_result.scalar() or 0

                query = query.offset(skip).limit(limit)

                # Execute query
                result = db.execute(query)
                units = result.scalars().all()

                response = misc_pb2.ListMiscResponse()

                # Calculate total_pages
                total_pages = (total + page_size - 1) // page_size if page_size > 0 else 1

                response.total = total
                response.page = page
                response.page_size = page_size
                response.total_pages = total_pages

                for mi in units:
                    item = response.items.add()
                    item.id = str(mi.id)
                    item.account_id = str(mi.account_id) if mi.account_id else ""
                    item.name = mi.name or ""
                    item.currency = mi.currency or ""
                    item.value = mi.value or ""
                    item.type = mi.type or ""
                    item.cost_type = mi.cost_type or ""
                    item.created_at = mi.created_at.isoformat() if mi.created_at else ""
                    item.updated_at = mi.updated_at.isoformat() if mi.updated_at else ""
                    item.deleted_at = mi.deleted_at.isoformat() if mi.deleted_at else ""
                    item.is_active = mi.is_active if mi.is_active is not None else True

                    # metadatas: convert dict -> Struct and CopyFrom
                    if mi.metadatas:
                        try:
                            struct_obj = Struct()
                            struct_obj.update(mi.metadatas)
                            item.metadatas.CopyFrom(struct_obj)
                        except Exception:
                            # safe fallback: populate keys as strings
                            for k, v in (mi.metadatas or {}).items():
                                item.metadatas[k] = "" if v is None else str(v)

                return response

        except Exception as e:
            logger.error(f"Error in ListMisc: {str(e)}")
            import traceback
            traceback.print_exc()
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            # Return empty response on error
            return misc_pb2.ListMiscResponse(
                items=[],
                total=0,
                page=getattr(request, "page", 1) if hasattr(request, "page") else 1,
                page_size=getattr(request, "page_size", 20) if hasattr(request, "page_size") else 20,
                total_pages=0
            )
    
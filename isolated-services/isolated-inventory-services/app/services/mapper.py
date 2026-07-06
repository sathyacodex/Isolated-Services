import logging
import grpc
from generated import mapper_pb2
from generated import mapper_pb2_grpc
from sqlalchemy import select, cast, String, and_, func
from models import Mapper
from database import get_sync_db_session
from datetime import datetime, timezone
from google.protobuf.timestamp_pb2 import Timestamp
from google.protobuf.json_format import MessageToDict
from google.protobuf.struct_pb2 import Struct

logger = logging.getLogger(__name__)

def to_timestamp(dt):
    ts = Timestamp()
    if dt:
        ts.FromDatetime(dt)
    return ts

def struct_to_dict(struct_obj: Struct):
    """Convert protobuf Struct to a Python dict."""
    return {k: v for k, v in struct_obj.items()}


class MapperService(mapper_pb2_grpc.MapperServiceServicer):

    async def CreateMapper(self, request, context):
        try:
            with get_sync_db_session() as db:
                meta_dict = MessageToDict(request.metadatas) if request.metadatas else {}

                new_mapper = Mapper(
                    from_id=str(request.from_id),
                    from_type=request.from_type,
                    to_id=str(request.to_id),
                    to_type=request.to_type,
                    metadatas=meta_dict
                )

                db.add(new_mapper)
                db.commit()
                db.refresh(new_mapper)

                response = mapper_pb2.MapperResponse(
                    id=str(new_mapper.id),
                    from_id=str(new_mapper.from_id),
                    from_type=new_mapper.from_type,
                    to_id=str(new_mapper.to_id),
                    to_type=new_mapper.to_type,
                    created_at=new_mapper.created_at.isoformat() if new_mapper.created_at else "",
                    updated_at=new_mapper.updated_at.isoformat() if new_mapper.updated_at else "",
                    deleted_at=new_mapper.deleted_at.isoformat() if new_mapper.deleted_at else "",
                    is_active=new_mapper.is_active if new_mapper.is_active is not None else True,
                )
                if new_mapper.metadatas:
                    response.metadatas.update(new_mapper.metadatas)

                return response
        except Exception as e:
            logger.exception("CreateMapper failed")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            return mapper_pb2.MapperResponse()


    async def GetMapper(self, request, context):
        try:
            with get_sync_db_session() as db:
                mapper_obj = db.get(Mapper, request.id)
                if not mapper_obj:
                    await context.abort(grpc.StatusCode.NOT_FOUND, "Mapper not found")
                    return mapper_pb2.MapperResponse()

                response = mapper_pb2.MapperResponse(
                    id=str(mapper_obj.id),
                    from_id=str(mapper_obj.from_id),
                    from_type=mapper_obj.from_type,
                    to_id=str(mapper_obj.to_id),
                    to_type=mapper_obj.to_type,
                    created_at=mapper_obj.created_at.isoformat() if mapper_obj.created_at else "",
                    updated_at=mapper_obj.updated_at.isoformat() if mapper_obj.updated_at else "",
                    deleted_at=mapper_obj.deleted_at.isoformat() if mapper_obj.deleted_at else "",
                    is_active=mapper_obj.is_active if mapper_obj.is_active is not None else True,
                )
                if mapper_obj.metadatas:
                    response.metadatas.update(mapper_obj.metadatas)

                return response
        except Exception as e:
            logger.exception("GetMapper failed")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            return mapper_pb2.MapperResponse()


    async def UpdateMapper(self, request, context):
        try:
            with get_sync_db_session() as db:
                mapper: Mapper = db.get(Mapper, request.id)

                if not mapper:
                    await context.abort(grpc.StatusCode.NOT_FOUND, "Mapper not found")
                    return mapper_pb2.MapperResponse()

                mapper.from_id = request.from_id or mapper.from_id
                mapper.from_type = request.from_type or mapper.from_type
                mapper.to_id = request.to_id or mapper.to_id
                mapper.to_type = request.to_type or mapper.to_type

                if request.metadatas:
                    mapper.metadatas = mapper.metadatas or {}
                    for k, v in request.metadatas.items():
                        mapper.metadatas[k] = v

                db.commit()
                db.refresh(mapper)

                response = mapper_pb2.MapperResponse(
                    id=str(mapper.id),
                    from_id=str(mapper.from_id),
                    from_type=mapper.from_type,
                    to_id=str(mapper.to_id),
                    to_type=mapper.to_type,
                    created_at=mapper.created_at.isoformat() if mapper.created_at else "",
                    updated_at=mapper.updated_at.isoformat() if mapper.updated_at else "",
                    deleted_at=mapper.deleted_at.isoformat() if mapper.deleted_at else "",
                    is_active=mapper.is_active if mapper.is_active is not None else True,
                )
                if mapper.metadatas:
                    response.metadatas.update(mapper.metadatas)

                return response
        except Exception as e:
            logger.exception("UpdateMapper failed")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            return mapper_pb2.MapperResponse()

    async def DeleteMapper(self, request, context):
        try:
            with get_sync_db_session() as db:
                mapper = db.get(Mapper, request.id)

                if not mapper:
                    await context.abort(grpc.StatusCode.NOT_FOUND, "Mapper not found")
                    return mapper_pb2.DeleteMapperResponse(success=False)

                mapper.is_active = False
                mapper.deleted_at = datetime.now(timezone.utc)

                db.commit()
                db.refresh(mapper)

                return mapper_pb2.DeleteMapperResponse(success=True)
        except Exception as e:
            logger.exception("DeleteMapper failed")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            return mapper_pb2.DeleteMapperResponse(success=False)
        

    async def ListMapper(self, request, context):
        try:
            with get_sync_db_session() as db:
                search_key = getattr(request, "search_key", None)
                filter_obj = getattr(request, "filter", None)

                query = select(Mapper)

                # ---------- SEARCH ----------
                for key, value in getattr(search_key, "fields", {}).items() if search_key else {}:
                    column = getattr(Mapper, key, None)
                    if column is None:
                        continue
                    col_type = column.type
                    if isinstance(col_type, String):
                        query = query.where(column.ilike(f"%{value}%"))
                    else:
                        query = query.where(cast(column, String).ilike(f"%{value}%"))

                search_meta = struct_to_dict(getattr(search_key, "metadatas", Struct()) or Struct()) if search_key else {}
                for key, value in search_meta.items():
                    query = query.where(
                        and_(
                            Mapper.metadatas.has_key(key),
                            cast(Mapper.metadatas[key].astext, String).ilike(f"%{value}%")
                        )
                    )

                # ---------- FILTER ----------
                for key, value in getattr(filter_obj, "fields", {}).items() if filter_obj else {}:
                    column = getattr(Mapper, key, None)
                    if column is not None:
                        query = query.where(column == value)

                filter_meta = struct_to_dict(getattr(filter_obj, "metadatas", Struct()) or Struct()) if filter_obj else {}
                for key, value in filter_meta.items():
                    query = query.where(
                        and_(
                            Mapper.metadatas.has_key(key),
                            Mapper.metadatas[key].astext == str(value)
                        )
                    )

                # ---------- PAGINATION (same as item_service: page, page_size, offset) ----------
                page = getattr(request, "page", 1) if getattr(request, "page", 0) > 0 else 1
                page_size = getattr(request, "page_size", 20) if getattr(request, "page_size", 0) > 0 else 20
                offset = (page - 1) * page_size

                # Total count with same filters (no offset/limit)
                total_query = select(func.count()).select_from(query.subquery())
                total_result = db.execute(total_query)
                total = total_result.scalar() or 0

                # Paginated rows
                query = query.offset(offset).limit(page_size)
                result = db.execute(query)
                mapper_rows = result.scalars().all()

                response = mapper_pb2.ListMapperResponse()

                for mi in mapper_rows:
                    item = response.items.add()
                    item.id = str(mi.id)
                    item.from_id = str(mi.from_id)
                    item.from_type = mi.from_type
                    item.to_id = str(mi.to_id)
                    item.to_type = mi.to_type
                    item.created_at = mi.created_at.isoformat() if mi.created_at else ""
                    item.updated_at = mi.updated_at.isoformat() if mi.updated_at else ""
                    item.deleted_at = mi.deleted_at.isoformat() if mi.deleted_at else ""
                    item.is_active = mi.is_active if mi.is_active is not None else True

                    if mi.metadatas:
                        for k, v in mi.metadatas.items():
                            item.metadatas[k] = v

                # ---------- RESPONSE: total, page, page_size, total_pages (per proto) ----------
                response.total = total
                response.page = page
                response.page_size = page_size
                response.total_pages = (total + page_size - 1) // page_size if page_size else 0

                return response
        except Exception as e:
            logger.exception("ListMapper failed")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            return mapper_pb2.ListMapperResponse()
        
import logging
from datetime import datetime
# from celery import uuid
from google.protobuf.timestamp_pb2 import Timestamp
from helper import  struct_to_dict

from google.protobuf.struct_pb2 import Struct
from sqlalchemy import  cast, String, and_

import grpc
import uuid
from generated import feedback_pb2, feedback_pb2_grpc
from database import get_db_session
from models import Feedback
from base_logger import log_handler

# logger = logging.getLogger(__name__)


def to_timestamp(dt):
    """Convert Python datetime → protobuf Timestamp."""
    if not dt:
        return None
    ts = Timestamp()
    ts.FromDatetime(dt)
    return ts


class FeedbackService(feedback_pb2_grpc.FeedbackServiceServicer):

    async def CreateFeedback(self, request, context):
        try:
            log_handler.info(f"CreateFeedback request: {request}")
            with get_db_session() as db:
                new_item = Feedback(
                    account_id=uuid.UUID(request.account_id),
                    parent_id=uuid.UUID(request.parent_id),
                    parent_type=request.parent_type,
                    title=request.title,
                    description=request.description,
                    asset_path=request.asset_path,
                    rating=request.rating,
                )

                db.add(new_item)
                db.commit()
                db.refresh(new_item)
                log_handler.info(f"Created Feedback with ID: {new_item.id}")

                return feedback_pb2.FeedbackResponse(
                    feedback=feedback_pb2.Feedback(
                        id=str(new_item.id),
                        account_id=str(new_item.account_id),
                        parent_id=str(new_item.parent_id),
                        parent_type=new_item.parent_type,
                        title=new_item.title,
                        description=new_item.description,
                        asset_path=new_item.asset_path,
                        rating=new_item.rating,
                        created_at=to_timestamp(new_item.created_at),
                        updated_at=to_timestamp(new_item.updated_at),
                    )
                )

        except Exception as e:
            log_handler.exception("CreateFeedback error")
            context.set_details(str(e))
            context.set_code(grpc.StatusCode.INTERNAL)
            return feedback_pb2.FeedbackResponse()

    async def GetFeedback(self, request, context):
        try:
            log_handler.info(f"GetFeedback request: {request}")
            with get_db_session() as db:
                item = db.query(Feedback).filter(Feedback.id == request.id).first()

                if not item:
                    log_handler.error(f"Feedback not found for ID: {request.id}")
                    context.set_details("Feedback not found")
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    return feedback_pb2.FeedbackResponse()
                log_handler.info(f"Retrieved Feedback with ID: {item.id}")

                return feedback_pb2.FeedbackResponse(
                    feedback=feedback_pb2.Feedback(
                        id=str(item.id),
                        account_id=str(item.account_id),
                        parent_id=str(item.parent_id),
                        parent_type=item.parent_type,
                        title=item.title,
                        description=item.description,
                        asset_path=item.asset_path,
                        rating=item.rating,
                        created_at=to_timestamp(item.created_at),
                        updated_at=to_timestamp(item.updated_at),
                    )
                )

        except Exception as e:
            log_handler.exception("GetFeedback error")
            context.set_details(str(e))
            context.set_code(grpc.StatusCode.INTERNAL)
            return feedback_pb2.FeedbackResponse()

    async def UpdateFeedback(self, request, context):
        try:
            log_handler.info(f"UpdateFeedback request: {request}")
            with get_db_session() as db:
                item = db.query(Feedback).filter(Feedback.id == request.id).first()

                if not item:
                    log_handler.error(f"Feedback not found for ID: {request.id}")
                    context.set_details("Feedback not found")
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    return feedback_pb2.FeedbackResponse()

                if request.title:
                    item.title = request.title
                if request.description:
                    item.description = request.description
                if request.asset_path:
                    item.asset_path = request.asset_path
                if request.rating is not None:
                    item.rating = request.rating

                db.commit()
                db.refresh(item)
                
                log_handler.info(f"Updated Feedback with ID: {item.id}")

                return feedback_pb2.FeedbackResponse(
                    feedback=feedback_pb2.Feedback(
                        id=str(item.id),
                        account_id=str(item.account_id),
                        parent_id=str(item.parent_id),
                        parent_type=item.parent_type,
                        title=item.title,
                        description=item.description,
                        asset_path=item.asset_path,
                        rating=item.rating,
                        created_at=to_timestamp(item.created_at),
                        updated_at=to_timestamp(item.updated_at),
                    )
                )

        except Exception as e:
            log_handler.exception("UpdateFeedback error")
            context.set_details(str(e))
            context.set_code(grpc.StatusCode.INTERNAL)
            return feedback_pb2.FeedbackResponse()

    async def DeleteFeedback(self, request, context):
        try:
            log_handler.info(f"DeleteFeedback request: {request}")
            with get_db_session() as db:
                item = db.query(Feedback).filter(Feedback.id == request.id).first()

                if not item:
                    log_handler.error(f"Feedback not found for ID: {request.id}")
                    context.set_details("Feedback not found")
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    return feedback_pb2.DeleteFeedbackResponse(success=False)

                db.delete(item)
                db.commit()
                log_handler.info(f"Deleted Feedback with ID: {item.id}")
                return feedback_pb2.DeleteFeedbackResponse(success=True)

        except Exception as e:
            log_handler.exception("DeleteFeedback error")
            context.set_details(str(e))
            context.set_code(grpc.StatusCode.INTERNAL)
            return feedback_pb2.DeleteFeedbackResponse(success=False)
        
    async def ListFeedback(self, request, context):
        try:
            with get_db_session() as db:
                query = db.query(Feedback)

                # ----------------------------
                # SEARCH (fields)
                # ----------------------------
                if request.HasField("search_key"):
                    for key, value in request.search_key.fields.items():
                        column = getattr(Feedback, key, None)
                        if column is not None:
                            query = query.filter(
                                cast(column, String).ilike(f"%{value}%")
                            )

                    search_meta = struct_to_dict(request.search_key.metadatas)
                    for key, value in search_meta.items():
                        query = query.filter(
                            and_(
                                Feedback.meta_data.has_key(key),
                                cast(Feedback.meta_data[key].astext, String)
                                .ilike(f"%{value}%")
                            )
                        )

                # ----------------------------
                # FILTER (fields)
                # ----------------------------
                if request.HasField("filter"):
                    for key, value in request.filter.fields.items():
                        column = getattr(Feedback, key, None)
                        if column is not None:
                            query = query.filter(column == value)

                    filter_meta = struct_to_dict(request.filter.metadatas)
                    for key, value in filter_meta.items():
                        query = query.filter(
                            and_(
                                Feedback.meta_data.has_key(key),
                                Feedback.meta_data[key].astext == str(value)
                            )
                        )
                # ----------------------------
                # SORT FIELD
                # ----------------------------
                if request.HasField("sort"):
                    sort_field = request.sort.field
                    sort_mode = request.sort.mode.lower()

                    column = getattr(Feedback, sort_field, None)
                    if column is not None:
                        if sort_mode == "asc":
                            query = query.order_by(column.asc())
                        elif sort_mode == "desc":
                            query = query.order_by(column.desc())
                else:
                    query.order_by(Feedback.created_at.desc())
                # ----------------------------
                # PAGINATION (SAFE)
                # ----------------------------
                if request.HasField("pagination"):
                    page = request.pagination.page or 1
                    page_size = request.pagination.page_size or 20
                else:
                    page = 1
                    page_size = 20

                offset = (page - 1) * page_size

                total = query.count()

                items = (
                    query
                    .offset(offset)
                    .limit(page_size)
                    .all()
                )

                # ----------------------------
                # RESPONSE
                # ----------------------------
                response = feedback_pb2.ListFeedbackResponse(
                    total=total,
                    page=page,
                    page_size=page_size,
                    total_pages=(total + page_size - 1) // page_size
                )

                for item in items:
                    fb = response.items.add()
                    fb.id = str(item.id)
                    fb.account_id = str(item.account_id)
                    fb.parent_id = str(item.parent_id)
                    fb.parent_type = item.parent_type or ""
                    fb.title = item.title or ""
                    fb.description = item.description or ""
                    fb.asset_path = item.asset_path or ""
                    fb.rating = item.rating

                    if item.created_at:
                        fb.created_at.FromDatetime(item.created_at)
                    if item.updated_at:
                        fb.updated_at.FromDatetime(item.updated_at)
                    if hasattr(item, "deleted_at") and item.deleted_at:
                        fb.deleted_at.FromDatetime(item.deleted_at)

                return response

        except Exception as e:
            log_handler.exception("ListFeedback error")
            context.set_details(str(e))
            context.set_code(grpc.StatusCode.INTERNAL)
            return feedback_pb2.ListFeedbackResponse()

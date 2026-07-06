import json
import logging
import traceback
from google.protobuf import empty_pb2
from generated import invoice_pb2, invoice_pb2_grpc
from helper import orm_to_proto, pydantic_error_to_struct, struct_to_dict
from database import get_db_session
from models import Invoice
from google.protobuf.json_format import MessageToDict
from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import JSONB, ENUM
from sqlalchemy import select, cast, String, and_, func
from google.protobuf.struct_pb2 import Struct
from collections import defaultdict
from google.protobuf import struct_pb2

logger = logging.getLogger(__name__)


class InvoiceService(invoice_pb2_grpc.InvoiceServiceServicer):

    async def List(self, request, context):
        try:
            with get_db_session() as db:
                query = db.query(Invoice)

                for key, value in getattr(request.search_key, "fields", {}).items():
                    column = getattr(Invoice, key, None)
                    if column is not None:
                        # Get the actual type class
                        column_type = type(column.type).__name__
                        logger.info(f"Column type class: {column_type}")
                        
                        # List of types that support ILIKE directly
                        text_types = ['String', 'VARCHAR', 'Text', 'Unicode', 'UnicodeText']
                        
                        if column_type in text_types:
                            query = query.filter(column.ilike(f"%{value}%"))
                        else:
                            # Cast everything else to String to be safe
                            query = query.filter(cast(column, String).ilike(f"%{value}%"))

                search_meta = struct_to_dict(getattr(request.search_key, "metadatas", Struct()))
                for key, value in search_meta.items():
                    query = query.filter(
                        and_(
                            Invoice.metadatas.has_key(key),
                            cast(Invoice.metadatas[key].astext, String).ilike(f"%{value}%")
                        )
                    )

                for key, value in getattr(request.filter, "fields", {}).items():
                    column = getattr(Invoice, key, None)
                    if column is not None:
                        query = query.filter(column == value)

                filter_meta = struct_to_dict(getattr(request.filter, "metadatas", Struct()))
                for key, value in filter_meta.items():
                    query = query.filter(
                        and_(
                            Invoice.metadatas.has_key(key),
                            Invoice.metadatas[key].astext == str(value)
                        )
                    )
                page = request.page or 1
                page_size = request.page_size or 20
                offset = (page - 1) * page_size
                total = query.count()
                result = query.offset(offset).limit(page_size).all()

                response = invoice_pb2.InvoiceListResponse()
                for invoice in result:
                    item = response.data.add()
                    item.id = str(invoice.id)
                    item.metadatas=invoice.metadatas if invoice.metadatas else {}
                    item.created_at=invoice.created_at.isoformat() if invoice.created_at else ""
                    item.updated_at=invoice.updated_at.isoformat() if invoice.updated_at else ""
                    item.deleted_at=invoice.deleted_at.isoformat() if invoice.deleted_at else ""
                    item.is_active=invoice.is_active
                    item.account_id = str(invoice.account_id)
                    item.transaction_id = str(invoice.transaction_id)
                    item.lookup_id = invoice.lookup_id
                    item.currency = invoice.currency
                    item.price = str(invoice.price)
                    item.item_id = str(invoice.item_id) if invoice.item_id else ""

                response.total = total
                response.page = page
                response.page_size = page_size
                response.total_pages = (total + page_size - 1) // page_size
                return response
        except Exception as e:
            traceback.print_exc()
            logger.info(f"Error listing Invoices: {e}")

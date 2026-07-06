import json
import logging
import traceback
from google.protobuf import empty_pb2
from generated import transaction_pb2, transaction_pb2_grpc
from helper import orm_to_proto, pydantic_error_to_struct, struct_to_dict
from database import get_db_session
from models import Invoice, Transaction
from google.protobuf.json_format import MessageToDict
from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import JSONB, ENUM
from sqlalchemy import select, cast, String, and_, func
from google.protobuf.struct_pb2 import Struct
from collections import defaultdict
from google.protobuf import struct_pb2

logger = logging.getLogger(__name__)


class TransactionService(transaction_pb2_grpc.TransactionServiceServicer):

    async def List(self, request, context):
        try:
            with get_db_session() as db:
                query = db.query(Transaction)

                for key, value in getattr(request.search_key, "fields", {}).items():
                    column = getattr(Transaction, key, None)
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
                            Transaction.metadatas.has_key(key),
                            cast(Transaction.metadatas[key].astext, String).ilike(f"%{value}%")
                        )
                    )

                for key, value in getattr(request.filter, "fields", {}).items():
                    column = getattr(Transaction, key, None)
                    if column is not None:
                        query = query.filter(column == value)

                filter_meta = struct_to_dict(getattr(request.filter, "metadatas", Struct()))
                for key, value in filter_meta.items():
                    query = query.filter(
                        and_(
                            Transaction.metadatas.has_key(key),
                            Transaction.metadatas[key].astext == str(value)
                        )
                    )
                page = request.page or 1
                page_size = request.page_size or 20
                offset = (page - 1) * page_size
                total = query.count()
                result = query.offset(offset).limit(page_size).all()

                response = transaction_pb2.TransactionListResponse()
                for transaction in result:
                    item = response.data.add()
                    item.id = str(transaction.id)
                    item.metadatas=transaction.metadatas if transaction.metadatas else {}
                    item.created_at=transaction.created_at.isoformat() if transaction.created_at else ""
                    item.updated_at=transaction.updated_at.isoformat() if transaction.updated_at else ""
                    item.deleted_at=transaction.deleted_at.isoformat() if transaction.deleted_at else ""
                    item.is_active=transaction.is_active
                    item.account_id = str(transaction.account_id)
                    item.order_id = str(transaction.order_id)
                    item.lookup_id = transaction.lookup_id
                    item.currency = transaction.currency
                    item.price = str(transaction.price)
                    item.transaction_type = transaction.transaction_type
                    item.provider_type = transaction.provider_type
                    item.provider = transaction.provider
                    item.provider_transaction_id = transaction.provider_transaction_id
                    item.status = transaction.status


                    # Get invoices for the transaction
                    invoice = db.query(Invoice).filter(Invoice.transaction_id == transaction.id).all()
                    if invoice:
                        for i in invoice:
                            inv = item.invoices.add()
                            inv['id'] = str(i.id)
                            inv['account_id'] = str(i.account_id)
                            inv['transaction_id'] = str(i.transaction_id)
                            inv['item_id'] = str(i.item_id) if i.item_id else ""
                            inv['lookup_id'] = i.lookup_id
                            inv['currency'] = i.currency
                            inv['price'] = i.price

                response.total = total
                response.page = page
                response.page_size = page_size
                response.total_pages = (total + page_size - 1) // page_size
                return response
        except Exception as e:
            traceback.print_exc()
            logger.info(f"Error listing Transactions: {e}")

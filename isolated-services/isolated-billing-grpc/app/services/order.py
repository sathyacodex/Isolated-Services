from datetime import datetime
import logging
import traceback
import uuid
import grpc
from google.protobuf import empty_pb2
from generated import order_pb2, order_pb2_grpc
from helper import generate_lookup_id, orm_to_proto, pydantic_error_to_struct, struct_to_dict
from database import get_db_session
from models import Invoice, InvoiceAdjustment, Order, Transaction
from google.protobuf.json_format import MessageToDict
from app.schemas.order import OrderCreate
from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import JSONB, ENUM
from sqlalchemy import select, cast, String, and_, func, text
from google.protobuf.struct_pb2 import Struct
from collections import defaultdict
from google.protobuf import struct_pb2
from app.orm_to_dict import orm_to_dict

logger = logging.getLogger(__name__)


class OrderService(order_pb2_grpc.OrderServiceServicer):

    async def Create(self, request, context):
        try:
            logger.info("Creating Order...")
            now = datetime.now()
            year_suffix = str(now.year)[-2:]
            month_suffix = f"{now.month:02d}"

            # Convert proto → dict
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True
            )

            # Validate with Pydantic
            try:
                request_dict['status'] = 'ORDERED'
                validated_data = OrderCreate(**request_dict)
            except ValidationError as e:
                struct_err = pydantic_error_to_struct(e.errors())
                return order_pb2.CreateOrderResponse(
                    error=order_pb2.ErrorResponse(
                        status="error",
                        errors=struct_err
                    )
                )
            
            logger.info(f"Validated data: {validated_data}")

            validated_data_dict = validated_data.dict()
            transaction_data = validated_data_dict.pop("transaction")
            invoice_datas = validated_data_dict.pop("invoice")
            applied_discounts = validated_data_dict.pop("applied_discounts")
            applied_taxes = validated_data_dict.pop("applied_taxes")

            with get_db_session() as db:
                order_seq = db.execute(text("SELECT nextval('order_lookup_seq')")).scalar()
                lookup_id = f"ORD-{month_suffix}{year_suffix}-{order_seq}"
                validated_data_dict['lookup_id'] = lookup_id
                new_order = Order(**validated_data_dict)
                db.add(new_order)
                db.flush()  # Get ID without committing

                if new_order:
                    logger.info("Creating Transaction...")
                    transaction_data["order_id"] = new_order.id
                    txn_seq = db.execute(text("SELECT nextval('transaction_lookup_seq')")).scalar()
                    lookup_id = f"TXN-{month_suffix}{year_suffix}-{txn_seq}"
                    transaction_data['lookup_id'] = lookup_id
                    logger.info(f"Transaction data: {transaction_data}")
                    new_transaction = Transaction(**transaction_data)
                    db.add(new_transaction)
                    db.flush()  # Get ID without committing

                    if new_transaction:
                        logger.info(f"New transaction: {new_transaction.id}")
                        logger.info("Creating Invoice...")
                        for invoice_data in invoice_datas:
                            invoice_data["transaction_id"] = new_transaction.id
                            inv_seq = db.execute(text("SELECT nextval('invoice_lookup_seq')")).scalar()
                            lookup_id = f"INV-{month_suffix}{year_suffix}-{inv_seq}"
                            invoice_data['lookup_id'] = lookup_id
                            new_invoice = Invoice(**invoice_data)
                            db.add(new_invoice)

                        db.flush()  # Get ID without committing
                        
                        logger.info(f"Creating Applied discounts...")
                        if applied_discounts:
                            for discount_data in applied_discounts:
                                inv_obj = db.query(Invoice).filter(Invoice.item_id == uuid.UUID(discount_data['item_id']), Invoice.transaction_id == new_transaction.id).first()
                                discount_data["invoice_id"] = inv_obj.id
                                discount_data.pop('item_id')
                                discount_data.pop('apply_type')
                                new_discount = InvoiceAdjustment(**discount_data)
                                db.add(new_discount)

                        logger.info(f"Creating Applied Miscs...")
                        if applied_taxes:
                            for tax_data in applied_taxes:
                                inv_obj = db.query(Invoice).filter(Invoice.item_id == uuid.UUID(tax_data['item_id']), Invoice.transaction_id == new_transaction.id).first()
                                tax_data["invoice_id"] = inv_obj.id
                                tax_data.pop('item_id')
                                tax_data.pop('apply_type')
                                tax_data.pop('value')
                                tax_data.pop('name')
                                new_discount = InvoiceAdjustment(**tax_data)
                                db.add(new_discount)
                
                # Commit everything at once
                db.commit()

                # Convert ORM → Proto
                base_order = orm_to_proto(new_order, order_pb2.BaseOrder)
                logger.info(f"Created Order: {base_order}")
                return order_pb2.CreateOrderResponse(data=base_order)
        except Exception as e:
            traceback.print_exc()
            return order_pb2.CreateOrderResponse(
                error=order_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )

    async def List(self, request, context):
        try:
            with get_db_session() as db:
                query = db.query(Order)
                # query = db.query(Payment, Transaction, Invoice)\
                # .join(Transaction, Payment.id == Transaction.payment_id)\
                # .join(Invoice, Transaction.id == Invoice.transaction_id)

                for key, value in getattr(request.search_key, "fields", {}).items():
                    column = getattr(Order, key, None)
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
                            Order.metadatas.has_key(key),
                            cast(Order.metadatas[key].astext, String).ilike(f"%{value}%")
                        )
                    )

                for key, value in getattr(request.filter, "fields", {}).items():
                    column = getattr(Order, key, None)
                    if column is not None:
                        query = query.filter(column == value)

                filter_meta = struct_to_dict(getattr(request.filter, "metadatas", Struct()))
                for key, value in filter_meta.items():
                    query = query.filter(
                        and_(
                            Order.metadatas.has_key(key),
                            Order.metadatas[key].astext == str(value)
                        )
                    )
                page = request.page or 1
                page_size = request.page_size or 20
                offset = (page - 1) * page_size
                total = query.count()
                result = query.offset(offset).limit(page_size).all()

                response = order_pb2.OrderListResponse()
                for order in result:
                    item = response.data.add()
                    # txn = item.transaction.add()
                    item.id = str(order.id)
                    item.metadatas=order.metadatas if order.metadatas else {}
                    item.created_at=order.created_at.isoformat() if order.created_at else ""
                    item.updated_at=order.updated_at.isoformat() if order.updated_at else ""
                    item.deleted_at=order.deleted_at.isoformat() if order.deleted_at else ""
                    item.is_active=order.is_active
                    item.account_id = str(order.account_id) if order.account_id else ""
                    item.payment_type = str(order.payment_type)
                    item.start_at = str(order.start_at) if order.start_at else ""
                    item.end_at = str(order.end_at) if order.end_at else ""
                    item.grace_period_days = str(order.grace_period_days) if order.grace_period_days else ""
                    item.cancelled_at = str(order.cancelled_at) if order.cancelled_at else ""
                    item.reason = str(order.reason) if order.reason else ""

                    # Get transactions for the order
                    transaction = db.query(Transaction).filter(Transaction.order_id == order.id).all()
                    if transaction:
                        for i in transaction:
                            txn = item.transaction.add()
                            txn['id'] = str(i.id)
                            txn['account_id'] = str(i.account_id)
                            txn['order_id'] = str(i.order_id)
                            txn['lookup_id'] = i.lookup_id
                            txn['currency'] = i.currency
                            txn['price'] = i.price
                            txn['transaction_type'] = i.transaction_type
                            txn['provider_type'] = i.provider_type
                            txn['provider'] = i.provider
                            txn['provider_transaction_id'] = i.provider_transaction_id
                            txn['status'] = i.status
                            

                            # Get invoices for the transaction
                            invoices = []
                            invoice = db.query(Invoice).filter(Invoice.transaction_id == i.id).all()
                            if invoice:
                                for j in invoice:
                                    invoices.append({
                                        'id': str(j.id),
                                        'account_id': str(j.account_id),
                                        'transaction_id': str(j.transaction_id),
                                        'item_id': str(j.item_id) if j.item_id else "",
                                        'lookup_id': j.lookup_id,
                                        'currency': j.currency,
                                        'price': j.price
                                    })
                                logger.info(invoices, 'invoices')
                                txn.update({'invoices': invoices})


                response.total = total
                response.page = page
                response.page_size = page_size
                response.total_pages = (total + page_size - 1) // page_size
                return response
        except Exception as e:
            traceback.print_exc()
            logger.info(f"Error listing Order: {e}")
    
    async def Update(self, request, context):
        """Receives message from client and sends to Kafka/Redis."""
        try:
            now = datetime.now()
            year_suffix = str(now.year)[-2:]
            month_suffix = f"{now.month:02d}"

            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=False
            )
            logger.info(request_dict, 'request_dict')
            id = request_dict.pop("id")
            metadatas = request_dict.pop("metadatas", {})
            transaction_data = request_dict.pop("transaction", None)
            invoice_datas = request_dict.pop("invoice", None)

            with get_db_session() as db:
                order_obj = db.query(Order).filter(Order.id == id).first()
                logger.info(order_obj, 'order_obj')
                if not order_obj:
                    return order_pb2.CreateOrderResponse(
                        error=order_pb2.ErrorResponse(
                            status="error",
                            message="Order not found"
                        )
                    )
                
                # Updating order
                for key, value in request_dict.items():
                    setattr(order_obj, key, value)

                if metadatas:
                    order_obj.metadatas = {
                        **(order_obj.metadatas or {}),
                        **metadatas
                    }

                #Create or update transaction
                if transaction_data:
                    txn_id = transaction_data.pop("id", None)
                    if txn_id:
                        transaction_obj = db.query(Transaction).filter(Transaction.id == txn_id).first()
                        if transaction_obj:
                            for key, value in transaction_data.items():
                                setattr(transaction_obj, key, value)
                    else:
                        transaction_data["order_id"] = id
                        txn_seq = db.execute(text("SELECT nextval('transaction_lookup_seq')")).scalar()
                        lookup_id = f"TXN-{month_suffix}{year_suffix}-{txn_seq}"
                        transaction_data['lookup_id'] = lookup_id
                        new_transaction = Transaction(**transaction_data)
                        db.add(new_transaction)
                        db.flush()  # Get ID without committing

                #Create or update invoice
                if invoice_datas:
                    for invoice_data in invoice_datas:
                        invoice_id = invoice_data.pop("id", None)
                        if invoice_id:
                            invoice_obj = db.query(Invoice).filter(Invoice.id == invoice_id).first()
                            if invoice_obj:
                                for key, value in invoice_data.items():
                                    setattr(invoice_obj, key, value)
                        else:
                            invoice_data["transaction_id"] = new_transaction.id
                            inv_seq = db.execute(text("SELECT nextval('invoice_lookup_seq')")).scalar()
                            lookup_id = f"INV-{month_suffix}{year_suffix}-{inv_seq}"
                            invoice_data['lookup_id'] = lookup_id
                            new_invoice = Invoice(**invoice_data)
                            db.add(new_invoice)

                db.commit()
                db.refresh(order_obj)

                # Convert ORM → Proto
                base_order = orm_to_proto(order_obj, order_pb2.BaseOrder)
            return order_pb2.CreateOrderResponse(data=base_order)
        except Exception as e:
            traceback.print_exc()
            return order_pb2.CreateOrderResponse(
                error=order_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
        

    async def Delete(self, request, context):
        with get_db_session() as db:
            acc_obj = db.query(Order).filter(Order.id == request.id).first()

            if not acc_obj:
                return order_pb2.ErrorResponse(
                    status="error",
                    message="Order not found"
                )

            db.delete(acc_obj)
            db.commit()
            return order_pb2.ErrorResponse(
                    status="success",
                    message="Record deleted successfully"
                )
        
    async def Read(self, request, context):
        try:
            logger.info(f"Reading order with ID: {request.id}")
            with get_db_session() as db:
                result = (
                    db.query(Order, Transaction, Invoice, InvoiceAdjustment)
                    .join(Transaction, Transaction.order_id == Order.id, isouter=True)
                    .join(Invoice, Invoice.transaction_id == Transaction.id, isouter=True)
                    .join(InvoiceAdjustment, InvoiceAdjustment.invoice_id == Invoice.id, isouter=True)
                    .filter(Order.id == request.id)
                    .all()
                )

                if not result:
                    logger.error(f"Order not found with ID: {request.id}")
                    return order_pb2.ReadOrder(data=Struct())

                logger.info(f"Raw query result len: {len(result)}")
                # ---------------------------
                # Base account
                # ---------------------------
                account_obj = result[0][0]
                response_dict = orm_to_dict(account_obj)

                response_dict["transaction"] = []
                response_dict["invoice"] = []
                response_dict['invoice_adjustment'] = []

                seen_transaction_ids = set()
                seen_invoice_ids = set()
                seen_invoice_discount_ids = set()

                for _, transaction, invoice, invoice_discount in result:

                    if transaction and transaction.id not in seen_transaction_ids:
                        response_dict["transaction"].append(orm_to_dict(transaction))
                        seen_transaction_ids.add(transaction.id)

                    if invoice and invoice.id not in seen_invoice_ids:
                        response_dict["invoice"].append(orm_to_dict(invoice))
                        seen_invoice_ids.add(invoice.id)

                    if invoice_discount and invoice_discount.id not in seen_invoice_discount_ids:
                        response_dict["invoice_adjustment"].append(orm_to_dict(invoice_discount))
                        seen_invoice_discount_ids.add(invoice_discount.id)

                # logger.info(f"Final response dict for account ID {request.id}: {response_dict}")
                return order_pb2.ReadOrder(data=response_dict)

        except Exception as e:
            logger.exception(f"Error reading Account: {e}")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return order_pb2.ReadOrder()


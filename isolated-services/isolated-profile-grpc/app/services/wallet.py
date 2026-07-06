# import aiofiles
import traceback
import grpc
import json
import logging
import tempfile
import os
from google.protobuf import empty_pb2
from generated import wallet_pb2, wallet_pb2_grpc
from helper import orm_to_proto, pydantic_error_to_struct, struct_to_dict
from database import get_db_session
from models import Wallet
from pydantic import ValidationError
from google.protobuf.json_format import MessageToDict
from app.schemas.wallet import WalletCreate
from sqlalchemy import select, cast, String, and_, func
from google.protobuf.struct_pb2 import Struct

logger = logging.getLogger(__name__)


class WalletService(wallet_pb2_grpc.WalletServiceServicer):

    async def Create(self, request, context):
        try:
            logger.info("Creating Wallet...")
            # Convert proto → dict
            request_dict = MessageToDict(request, preserving_proto_field_name=True)

            # Validate with Pydantic
            try:
                validated_data = WalletCreate(**request_dict)
            except ValidationError as e:
                struct_err = pydantic_error_to_struct(e.errors())
                return wallet_pb2.CreateWalletResponse(
                    error=wallet_pb2.ErrorResponse(status="error", errors=struct_err)
                )

            with get_db_session() as db:
                new_wallet = Wallet(**validated_data.dict())
                db.add(new_wallet)
                db.commit()
                db.refresh(new_wallet)

            # Convert ORM → Proto
            base_wallet = orm_to_proto(new_wallet, wallet_pb2.BaseWallet)
            logger.info(f"Created Wallet: {base_wallet}")
            return wallet_pb2.CreateWalletResponse(data=base_wallet)
        except Exception as e:
            return wallet_pb2.CreateWalletResponse(
                error=wallet_pb2.ErrorResponse(status="error", message=str(e))
            )

    async def List(self, request, context):
        try:
            with get_db_session() as db:
                query = db.query(Wallet)

                for key, value in getattr(request.search_key, "fields", {}).items():
                    column = getattr(Wallet, key, None)
                    if column is not None:
                        # Get the actual type class
                        column_type = type(column.type).__name__
                        logger.info(f"Column type class: {column_type}")

                        # List of types that support ILIKE directly
                        text_types = [
                            "String",
                            "VARCHAR",
                            "Text",
                            "Unicode",
                            "UnicodeText",
                        ]

                        if column_type in text_types:
                            query = query.filter(column.ilike(f"%{value}%"))
                        else:
                            # Cast everything else to String to be safe
                            query = query.filter(
                                cast(column, String).ilike(f"%{value}%")
                            )

                search_meta = struct_to_dict(
                    getattr(request.search_key, "metadatas", Struct())
                )
                for key, value in search_meta.items():
                    query = query.filter(
                        and_(
                            Wallet.metadatas.has_key(key),
                            cast(Wallet.metadatas[key].astext, String).ilike(
                                f"%{value}%"
                            ),
                        )
                    )

                for key, value in getattr(request.filter, "fields", {}).items():
                    column = getattr(Wallet, key, None)
                    if column is not None:
                        query = query.filter(column == value)

                filter_meta = struct_to_dict(
                    getattr(request.filter, "metadatas", Struct())
                )
                for key, value in filter_meta.items():
                    query = query.filter(
                        and_(
                            Wallet.metadatas.has_key(key),
                            Wallet.metadatas[key].astext == str(value),
                        )
                    )
                page = request.page or 1
                page_size = request.page_size or 20
                offset = (page - 1) * page_size
                total = query.count()
                result = query.offset(offset).limit(page_size).all()

                response = wallet_pb2.WalletListResponse()
                for wallet in result:
                    item = response.data.add()
                    item.id = str(wallet.id)
                    item.metadatas = (
                        json.dumps(wallet.metadatas) if wallet.metadatas else ""
                    )
                    item.created_at = (
                        wallet.created_at.isoformat() if wallet.created_at else ""
                    )
                    item.updated_at = (
                        wallet.updated_at.isoformat() if wallet.updated_at else ""
                    )
                    item.deleted_at = (
                        wallet.deleted_at.isoformat() if wallet.deleted_at else ""
                    )
                    item.is_active = wallet.is_active
                    item.account_id = str(wallet.account_id)
                    item.name = wallet.name
                    item.description = wallet.description if wallet.description else ""
                    item.currency = wallet.currency
                    item.balance = wallet.balance
                    item.wallet_type = wallet.wallet_type

                response.total = total
                response.page = page
                response.page_size = page_size
                response.total_pages = (total + page_size - 1) // page_size
                return response
        except Exception as e:
            traceback.print_exc()
            logger.info(f"Error listing Wallets: {e}")

    async def Update(self, request, context):
        """Receives message from client and sends to Kafka/Redis."""
        try:
            request_dict = MessageToDict(request, preserving_proto_field_name=True)
            id = request_dict.pop("id")

            with get_db_session() as db:
                wallet_obj = db.query(Wallet).filter(Wallet.id == id).first()
                logger.info(wallet_obj, "wallet_obj")
                if not wallet_obj:
                    return wallet_pb2.CreateWalletResponse(
                        error=wallet_pb2.ErrorResponse(
                            status="error", message="Wallet not found"
                        )
                    )

                # Dynamically update fields
                for key, value in request_dict.items():
                    setattr(wallet_obj, key, value)

                db.commit()
                db.refresh(wallet_obj)

                # Convert ORM → Proto
                base_wallet = orm_to_proto(wallet_obj, wallet_pb2.BaseWallet)
            return wallet_pb2.CreateWalletResponse(data=base_wallet)
        except Exception as e:
            return wallet_pb2.CreateWalletResponse(
                error=wallet_pb2.ErrorResponse(status="error", message=str(e))
            )

    async def Delete(self, request, context):
        with get_db_session() as db:
            wallet_obj = db.query(Wallet).filter(Wallet.id == request.id).first()

            if not wallet_obj:
                return wallet_pb2.ErrorResponse(
                    status="error", message="Wallet not found"
                )

            db.delete(wallet_obj)
            db.commit()
            return wallet_pb2.ErrorResponse(
                status="success", message="Record deleted successfully"
            )

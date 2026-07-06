import json
import logging

import grpc
from generated import account_pb2, account_pb2_grpc
from helper import get_account_status_count, orm_to_proto, pydantic_error_to_struct, struct_to_dict
from database import get_db_session
from models import Account, Address, Mapper, Role, Kyc, Resource
from google.protobuf.json_format import MessageToDict
from app.schemas.account import AccountCreate
from pydantic import ValidationError
from sqlalchemy import cast, String, and_, func, or_
from google.protobuf.struct_pb2 import Struct
from app.orm_to_dict import orm_to_dict
from google.protobuf.struct_pb2 import Struct

logger = logging.getLogger(__name__)

# def orm_to_dict(obj):
#     if obj is None:
#         return None
#     return {
#         c.key: getattr(obj, c.key)
#         for c in inspect(obj).mapper.column_attrs
#     }

# def orm_to_dict(obj):
#     if obj is None:
#         return None
#     data = {}
#     for c in inspect(obj).mapper.column_attrs:
#         val = getattr(obj, c.key)
#         if isinstance(val, (datetime, UUID, Decimal, date, ENUM)):
#             val = str(val)
#         data[c.key] = val
#     return data

class AccountService(account_pb2_grpc.AccountServiceServicer):

    async def Create(self, request, context):
        try:
            logger.info("Creating account...")
            # Convert proto → dict
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True
            )

            # Validate with Pydantic
            try:
                validated_data = AccountCreate(**request_dict)
            except ValidationError as e:
                logger.exception("Validation error while creating account")
                struct_err = pydantic_error_to_struct(e.errors())
                return account_pb2.CreateAccountResponse(
                    error=account_pb2.ErrorResponse(
                        status="error",
                        errors=struct_err
                    )
                )
            
            logger.info(f"Validated data: {validated_data}")

            with get_db_session() as db:
                new_acc = Account(**validated_data.dict())
                db.add(new_acc)
                db.commit()
                db.refresh(new_acc)

            # Convert ORM → Proto
            base_acc = orm_to_proto(new_acc, account_pb2.BaseAccount)
            logger.info(f"Created account: {base_acc}")
            return account_pb2.CreateAccountResponse(data=base_acc)
        except Exception as e:
            logger.exception("Exception while creating account")
            return account_pb2.CreateAccountResponse(
                error=account_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )

    # async def Read(self, request, context):
    #     try:
    #         with get_db_session() as db:
    #             # account = db.query(Account).filter(Account.id == request.id).first()
    #             result = db.query(Account, Mapper, Kyc, Payment).join(Mapper, Mapper.from_id == Account.id, isouter=True).join(Kyc, Kyc.account_id == Account.id, isouter=True).join(Payment, Payment.account_id == Account.id, isouter=True).filter(Account.id == request.id).all()

    #             if not result:
    #                 return account_pb2.CreateAccountResponse(
    #                     error=account_pb2.ErrorResponse(
    #                         status="error",
    #                         message="Account not found"
    #                     )
    #                 )

    #             account_obj = result[0][0]   # Account is same in all rows

    #             response_dict = orm_to_dict(account_obj)

    #             # initialize related lists
    #             response_dict["mapper"] = []
    #             response_dict["kyc"] = []
    #             response_dict["payment"] = []

    #             seen_mapper_ids = set()
    #             seen_kyc_ids = set()
    #             seen_payment_ids = set()

    #             for account, mapper, kyc, payment in result:

    #                 if mapper and mapper.id not in seen_mapper_ids:
    #                     response_dict["mapper"].append(orm_to_dict(mapper))
    #                     seen_mapper_ids.add(mapper.id)

    #                 if kyc and kyc.id not in seen_kyc_ids:
    #                     response_dict["kyc"].append(orm_to_dict(kyc))
    #                     seen_kyc_ids.add(kyc.id)

    #                 if payment and payment.id not in seen_payment_ids:
    #                     response_dict["payment"].append(orm_to_dict(payment))
    #                     seen_payment_ids.add(payment.id)


    #             logger.info(f"Response dict: {response_dict}")

    #             # Convert dict → Struct
    #             struct_data = Struct()
    #             ParseDict(response_dict, struct_data)

    #             return account_pb2.ReadAccount(data=struct_data)
    #     except Exception as e:
    #         logger.info(f"Error reading Account: {e}")
    #         return account_pb2.CreateAccountResponse(
    #             error=account_pb2.ErrorResponse(
    #                 status="error",
    #                 message=str(e)
    #             )
    #         )
        
    # async def Read(self, request, context):
    #     try:
    #         with get_db_session() as db:
    #             result = (
    #                 db.query(Account, Mapper, Kyc, Payment)
    #                 .join(Mapper, Mapper.from_id == Account.id, isouter=True)
    #                 .join(Kyc, Kyc.account_id == Account.id, isouter=True)
    #                 .join(Payment, Payment.account_id == Account.id, isouter=True)
    #                 .filter(Account.id == request.id)
    #                 .all()
    #             )

    #             if not result:
    #                 return account_pb2.ReadAccount(data=Struct())

    #             account_obj = result[0][0]

    #             response_dict = orm_to_dict(account_obj)
    #             response_dict["mapper"] = []
    #             response_dict["kyc"] = []
    #             response_dict["payment"] = []

    #             seen_mapper_ids = set()
    #             seen_kyc_ids = set()
    #             seen_payment_ids = set()

    #             for _, mapper, kyc, payment in result:
    #                 if mapper and mapper.id not in seen_mapper_ids:
    #                     response_dict["mapper"].append(orm_to_dict(mapper))
    #                     seen_mapper_ids.add(mapper.id)

    #                 if kyc and kyc.id not in seen_kyc_ids:
    #                     response_dict["kyc"].append(orm_to_dict(kyc))
    #                     seen_kyc_ids.add(kyc.id)

    #                 if payment and payment.id not in seen_payment_ids:
    #                     response_dict["payment"].append(orm_to_dict(payment))
    #                     seen_payment_ids.add(payment.id)

    #             # struct_data = Struct()
    #             # ParseDict(response_dict, struct_data)

    #             return account_pb2.ReadAccount(data=response_dict)

        # except Exception as e:
        #     context.set_code(grpc.StatusCode.INTERNAL)
        #     context.set_details(str(e))
        #     return account_pb2.ReadAccount()


    async def Read(self, request, context):
        try:
            logger.info(f"Reading account with ID: {request.id}")
            with get_db_session() as db:
                result = (
                    db.query(Account, Mapper, Kyc, Resource, Address)
                    .join(Mapper, Mapper.from_id == Account.id, isouter=True)
                    .join(Kyc, Kyc.account_id == Account.id, isouter=True)
                    .join(Resource, Resource.account_id == Account.id, isouter=True)
                    .join(Address, Address.account_id == Account.id, isouter=True)
                    .filter(Account.id == request.id)
                    .all()
                )

                if not result:
                    logger.error(f"Account not found with ID: {request.id}")
                    return account_pb2.ReadAccount(data=Struct())

                logger.info(f"Raw query result len: {len(result)}")
                # ---------------------------
                # Base account
                # ---------------------------
                account_obj = result[0][0]
                response_dict = orm_to_dict(account_obj)

                response_dict["kyc"] = []
                response_dict["resource"] = []
                response_dict['address'] = []
                response_dict.pop("pin", None)

                # ---------------------------
                # Collect mapper by to_type
                # ---------------------------
                mapper_group = {}   # { "category": set(ids), "role": set(ids) }

                seen_kyc_ids = set()
                seen_resource_ids = set()
                seen_address_ids = set()

                for _, mapper, kyc, resource, address in result:

                    if mapper:
                        mapper_group.setdefault(mapper.to_type, set()).add(mapper.to_id)

                    if kyc and kyc.id not in seen_kyc_ids:
                        response_dict["kyc"].append(orm_to_dict(kyc))
                        seen_kyc_ids.add(kyc.id)

                    if resource and resource.id not in seen_resource_ids:
                        response_dict["resource"].append(orm_to_dict(resource))
                        seen_resource_ids.add(resource.id)

                    if address and address.id not in seen_address_ids:
                        response_dict["address"].append(orm_to_dict(address))
                        seen_address_ids.add(address.id)

                # ---------------------------
                # Resolve mapper -> actual tables
                # ---------------------------
                TYPE_MODEL_MAP = {
                    # "category": Category,
                    "role": Role
                }
                logger.info(f"Mapper group: {mapper_group}")
                for to_type, ids in mapper_group.items():
                    logger.info(f"Resolving {to_type} with ids: {ids}")
                    model = TYPE_MODEL_MAP.get(to_type)
                    if not model:
                        continue

                    rows = (
                        db.query(model)
                        .filter(model.id.in_(ids))
                        .all()
                    )

                    response_dict[to_type] = [orm_to_dict(r) for r in rows]

                # ---------------------------
                # Return as Struct-compatible dict
                # ---------------------------
                # logger.info(f"Final response dict for account ID {request.id}: {response_dict}")
                return account_pb2.ReadAccount(data=response_dict)

        except Exception as e:
            logger.exception(f"Error reading Account: {e}")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return account_pb2.ReadAccount()

        
        
    async def List(self, request, context):
        try:
            with get_db_session() as db:
                query = db.query(Account)

                def _parse_in_values(raw_value):
                    if isinstance(raw_value, list):
                        return [str(v).strip() for v in raw_value if str(v).strip()]

                    if raw_value is None:
                        return []

                    if isinstance(raw_value, str):
                        val = raw_value.strip()
                        if not val:
                            return []

                        if val.startswith("[") and val.endswith("]"):
                            try:
                                parsed = json.loads(val)
                                if isinstance(parsed, list):
                                    return [str(v).strip() for v in parsed if str(v).strip()]
                            except Exception:
                                pass

                        return [v.strip() for v in val.split(",") if v.strip()]

                    return [str(raw_value).strip()]
                # Collect all search conditions
                search_conditions = []
                for key, value in getattr(request.search_key, "fields", {}).items():
                    column = getattr(Account, key, None)
                    if column is not None:
                        column_type = type(column.type).__name__
                        text_types = ['String', 'VARCHAR', 'Text', 'Unicode', 'UnicodeText']
                        
                        if column_type in text_types:
                            search_conditions.append(column.ilike(f"%{value}%"))
                        else:
                            search_conditions.append(cast(column, String).ilike(f"%{value}%"))

                # Apply all search conditions with OR


                search_meta = struct_to_dict(getattr(request.search_key, "meta_data", Struct()))
                for key, value in search_meta.items():
                    search_conditions.append(
                        and_(
                            Account.metadatas.has_key(key),
                            cast(Account.metadatas[key].astext, String).ilike(f"%{value}%")
                        )
                    )

                if search_conditions:
                    query = query.filter(or_(*search_conditions))
                for key, value in getattr(request.filter, "fields", {}).items():
                    column = getattr(Account, key, None)
                    if column is not None:
                        query = query.filter(column == value)
                        continue

                    if key.endswith("__in"):
                        field_name = key[:-4]
                        in_column = getattr(Account, field_name, None)
                        in_values = _parse_in_values(value)
                        if in_column is not None and in_values:
                            query = query.filter(in_column.in_(in_values))
                            

                filter_meta = struct_to_dict(getattr(request.filter, "meta_data", Struct()))
                for key, value in filter_meta.items():
                    query = query.filter(
                        and_(
                            Account.metadatas.has_key(key),
                            Account.metadatas[key].astext == str(value)
                        )
                    )
                #print the query for debugging
                # compiled_query = query.statement.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
                # logger.info(f'query to be executed: {compiled_query}')
                page = request.page or 1
                page_size = request.page_size or 20
                offset = (page - 1) * page_size
                total = query.count()
                result = query.offset(offset).limit(page_size).all()

                # logger.info(f'result: {result}')

                status_count = get_account_status_count(db)

                logger.info(f"Status count: {status_count}")

                response = account_pb2.AccountListResponse()
                for account in result:
                    item = response.data.add()
                    item.id = str(account.id)
                    item.metadatas=account.metadatas if account.metadatas else {}
                    item.created_at=account.created_at.isoformat() if account.created_at else ""
                    item.updated_at=account.updated_at.isoformat() if account.updated_at else ""
                    item.deleted_at=account.deleted_at.isoformat() if account.deleted_at else ""
                    item.is_active=account.is_active
                    item.auth_id = str(account.auth_id) if account.auth_id else ""
                    item.name = account.name if account.name else ""
                    item.first_name = account.first_name if account.first_name else ""
                    item.last_name = account.last_name if account.last_name else ""
                    item.middle_name = account.middle_name if account.middle_name else ""
                    item.country_code = account.country_code if account.country_code else ""
                    item.phone_number = account.phone_number if account.phone_number else ""
                    item.email = account.email if account.email else ""
                    item.dob = str(account.dob) if account.dob else ""
                    item.gender = account.gender if account.gender else ""
                    item.status = account.status if account.status else ""
                    item.account_status = account.account_status if account.account_status else ""
                    item.avatar_path = account.avatar_path if account.avatar_path else ""
                    item.notification_token = account.notification_token if account.notification_token else ""
                    # item.pin = account.pin if account.pin else ""

                    # Get Roles from Mapper
                    mapper = db.query(Mapper, Role).join(Role, Mapper.to_id == Role.id).filter(Mapper.from_id == account.id, Mapper.from_type == "account", Mapper.to_type == "role").all()
                    if mapper:
                        for _, role  in mapper:
                            roles = item.roles.add()
                            roles['id'] = str(role.id)
                            roles['title'] = str(role.title)
                            roles['description'] = str(role.description)
                            roles['permissions'] = role.permissions

                    # Get Address
                    address = db.query(Address).filter(Address.account_id == account.id).all()
                    if address:
                        for addr in address:
                            addresses = item.address.add()
                            addresses['id'] = str(addr.id)
                            addresses['title'] = addr.title if addr.title else ""
                            addresses['nickname'] = addr.nickname if addr.nickname else ""
                            addresses['address'] = addr.address if addr.address else ""

                response.total = total
                response.page = page
                response.page_size = page_size
                response.total_pages = (total + page_size - 1) // page_size
                response.meta_data = status_count
                return response
        except Exception as e:
            # traceback.print_exc()
            logger.exception(f"Error listing Accounts: {e}")
    
    async def Update(self, request, context):
        """Receives message from client and sends to Kafka/Redis."""
        try:
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True
            )
            id = request_dict.pop("id")
            metadatas = request_dict.pop("metadatas", {})
            logger.info(f'update request id:{id} received')

            with get_db_session() as db:
                acc_obj = db.query(Account).filter(Account.id == id).first()
                logger.info(acc_obj, 'acc_obj')
                if not acc_obj:
                    return account_pb2.CreateAccountResponse(
                        error=account_pb2.ErrorResponse(
                            status="error",
                            message="Account not found"
                        )
                    )
                
                logger.info(f"Before Request dict: {request_dict}")
                
                # Dynamically update fields
                for key, value in request_dict.items():
                    setattr(acc_obj, key, value)
                
                logger.info(f"Before Metadatas: {metadatas}")
                if metadatas:
                    acc_obj.metadatas = {
                        **(acc_obj.metadatas or {}),
                        **metadatas
                    }

                db.commit()
                db.refresh(acc_obj)
                if acc_obj.docs:
                    acc_obj.docs = [str(x) for x in acc_obj.docs]

                # Convert ORM → Proto
                base_acc = orm_to_proto(acc_obj, account_pb2.BaseAccount)
                logger.info(f"Base account: {base_acc}")
            return account_pb2.CreateAccountResponse(data=base_acc)
        except Exception as e:
            logger.exception(f"Exception while updating account for ID {request.id}")
            return account_pb2.CreateAccountResponse(
                error=account_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
        

    async def Delete(self, request, context):
        try:
            logger.info(f"Deleting account with ID: {request.id}")
            with get_db_session() as db:
                acc_obj = db.query(Account).filter(Account.id == request.id).first()

                if not acc_obj:
                    return account_pb2.ErrorResponse(
                        status="error",
                        message="Account not found"
                    )

                db.delete(acc_obj)
                db.commit()
                return account_pb2.ErrorResponse(
                        status="success",
                        message="Record deleted successfully"
                    )
        except Exception as e:
            logger.exception(f"Exception while deleting account for ID {request.id}")
            return account_pb2.ErrorResponse(
                status="error",
                message=str(e)
            )



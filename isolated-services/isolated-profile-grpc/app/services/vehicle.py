from multiprocessing import context
import traceback
import logging
from google.protobuf.json_format import MessageToDict
from google.protobuf.struct_pb2 import Struct
import grpc
from sqlalchemy import cast, String, and_

from generated import vehicle_pb2, vehicle_pb2_grpc
from helper import orm_to_proto, pydantic_error_to_struct, struct_to_dict
from database import get_db_session
from models import Vehicle
from app.schemas.vehicle import VehicleCreate
from pydantic import ValidationError
import json

logger = logging.getLogger(__name__)


class VehicleService(vehicle_pb2_grpc.VehicleServiceServicer):

    # ✅ CREATE
    async def Create(self, request, context):
        try:
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True,
                always_print_fields_with_no_presence=True
            )

            try:
                validated_data = VehicleCreate(**request_dict)
            except ValidationError as e:
                struct_err = pydantic_error_to_struct(e.errors())
                return vehicle_pb2.VehicleResponse(
                    error=vehicle_pb2.ErrorResponse(
                        status="error",
                        message=json.dumps(struct_err)
                    )
                )

            with get_db_session() as db:
                vehicle = Vehicle(**validated_data.dict())
                db.add(vehicle)
                db.commit()
                db.refresh(vehicle)

            proto_vehicle = orm_to_proto(vehicle, vehicle_pb2.Vehicle)
            return vehicle_pb2.VehicleResponse(data=proto_vehicle)

        except Exception as e:
            return vehicle_pb2.VehicleResponse(
                error=vehicle_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )


    async def Read(self, request, context):
        try:
            print(request.id, "request.id", flush=True)
            with get_db_session() as db:
                vehicle = db.query(Vehicle).filter(Vehicle.id == request.id).first()
                print(vehicle, "vehicle", flush=True)
                if not vehicle:
                    return vehicle_pb2.VehicleResponse(
                        error=vehicle_pb2.ErrorResponse(
                            status="error",
                            message="Vehicle not found"
                        )
                    )

            proto_vehicle = orm_to_proto(vehicle, vehicle_pb2.Vehicle)
            return vehicle_pb2.VehicleResponse(data=proto_vehicle)

        except Exception as e:
            return vehicle_pb2.VehicleResponse(
                error=vehicle_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
    async def Update(self, request, context):
        try:
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True
            )

            vehicle_id = request_dict.pop("id", None)
            metadatas = request_dict.pop("metadatas", {})

            with get_db_session() as db:
                vehicle = db.query(Vehicle).filter(Vehicle.id == vehicle_id).first()

                if not vehicle:
                    return vehicle_pb2.VehicleResponse(
                        error=vehicle_pb2.ErrorResponse(
                            status="error",
                            message="Vehicle not found"
                        )
                    )

                for key, value in request_dict.items():
                    setattr(vehicle, key, value)

                if metadatas:
                    vehicle.metadatas = {
                        **(vehicle.metadatas or {}),
                        **metadatas
                    }

                db.commit()
                db.refresh(vehicle)

            proto_vehicle = orm_to_proto(vehicle, vehicle_pb2.Vehicle)
            return vehicle_pb2.VehicleResponse(data=proto_vehicle)

        except Exception as e:
            return vehicle_pb2.VehicleResponse(
                error=vehicle_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
    async def Delete(self, request, context):
        with get_db_session() as db:
            vehicle = db.query(Vehicle).filter(Vehicle.id == request.id).first()

            if not vehicle:
                return vehicle_pb2.ErrorResponse(
                    status="error",
                    message="Vehicle not found"
                )

            db.delete(vehicle)
            db.commit()

            return vehicle_pb2.ErrorResponse(
                status="success",
                message="Record deleted successfully"
            )
    async def List(self, request, context):
        try:
            filters = struct_to_dict(request.filter) if request.filter else {}
            page = request.page if request.page > 0 else 1
            page_size = request.page_size if request.page_size > 0 else 10

            with get_db_session() as db:
                query = db.query(Vehicle)

                for key, value in filters.items():
                    column = getattr(Vehicle, key, None)
                    if column is not None:
                        query = query.filter(cast(column, String).ilike(f"%{value}%"))

                total_count = query.count()
                vehicles = query.offset((page - 1) * page_size).limit(page_size).all()

            proto_vehicles = [orm_to_proto(vehicle, vehicle_pb2.Vehicle) for vehicle in vehicles]

            return vehicle_pb2.VehicleListResponse(
                data=proto_vehicles
                # total_count=total_count,
                # page=page,
                # page_size=page_size
            )

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return vehicle_pb2.VehicleListResponse()

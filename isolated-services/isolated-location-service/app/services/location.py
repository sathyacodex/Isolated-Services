from generated import location_pb2
from generated import location_pb2_grpc
from database import AsyncSessionLocal as async_session  # your async SQLAlchemy session
from geoalchemy2.elements import WKTElement
from models import Location  # your SQLAlchemy Location model
from datetime import datetime
from sqlalchemy import text,cast, String, and_, func, select
from mixins import RedisMixin
from utils.helper import struct_to_dict
# from geoalchemy2.functions import ST_X, ST_Y
from geoalchemy2 import functions as geofunc
from uuid import UUID
import json
import asyncio
import time


class LocationService(location_pb2_grpc.LocationServiceServicer, RedisMixin):
    def __init__(self):
        self.redis = None

    async def init(self):
        """Initialize Redis connection (once)"""
        self.redis = await self.get_redis_client()
        print("✅ Redis connected for LocationService")

    async def save_to_db(self, req: location_pb2.Location):
        """Save the location to TimescaleDB"""
        async with async_session() as session:  # SQLAlchemy async session
            try:
                loc = req.location  # ✅ Use location from the request

                print(f"💾 Saving to DB → {loc.account_id}")

                # Create PostGIS POINT
                point = WKTElement(f"POINT({loc.coordinates.longitude} {loc.coordinates.latitude})", srid=4326)

                # Create SQLAlchemy Location object
                location = Location(
                    account_id=loc.account_id,
                    type=loc.type,
                    coordinates=point,
                    status=loc.status,
                    offset=loc.offset,
                    from_id=loc.from_id,
                    from_type=loc.from_type,
                    created_at=datetime.fromtimestamp(loc.timestamp / 1000)  # Convert ms → seconds
                )

                session.add(location)
                await session.commit()

                print(f"💾 Saved to DB → {loc.account_id}")

            except Exception as e:
                print("❌ Error saving to DB:", e)

    async def SyncLocation(self, request_iterator, context):
        print("📥 StreamLocation CALLED → waiting for messages...", flush=True)
        async for req in request_iterator:
            loc = req.location
            try:
                print(f"📍 Received location → {loc.account_id}", flush=True)
                lat = loc.coordinates.latitude
                lng = loc.coordinates.longitude

                geo_key = f"loc:{loc.type}"
                stream_key = f"stream:loc:{loc.type}:{loc.account_id}"

                await self.redis.geoadd(geo_key, (lng, lat, loc.account_id))

                await self.redis.xadd(stream_key, {
                    "account_id": loc.account_id,
                    "type": loc.type,
                    "lat": lat,
                    "lng": lng,
                    "status": loc.status,
                    "offset": loc.offset,
                    "from_id": loc.from_id,
                    "from_type": loc.from_type,
                    "timestamp": loc.timestamp,
                })

                await self.save_to_db(req)

                print(f"📍 Location stored → {loc.account_id}", flush=True)

            except Exception as e:
                print("❌ Error storing location:", e)

        return location_pb2.StreamLocationResponse(
            status="Stream received successfully"
        )
    
    #subscribe location
    async def SubscribeLocations(self, request, context):
        print("📡 SubscribeLocations CALLED → waiting for location updates...", flush=True)
        account_type = request.type
        account_id = request.account_id  # monitoring target

        stream_key = f"stream:loc:{account_type}:{account_id}"
        print(f"📡 SubscribeLocations → Subscribing to {stream_key}")

        last_id = "0-0"

        while True:
            try:
                messages = await self.redis.xread(
                    streams={stream_key: last_id},
                    count=1,
                    block=5000  # 5 sec wait
                )
                print(messages,"subscribe location messages")

                if not messages:
                    continue

                stream, events = messages[0]
                event_id, data = events[0]
                last_id = event_id

                yield location_pb2.LocationStream(
                    location=location_pb2.Location(
                        account_id=data["account_id"],
                        type=data["type"],
                        coordinates=location_pb2.Coordinates(
                            latitude=float(data["lat"]),
                            longitude=float(data["lng"])
                        ),
                        status=data["status"],
                        offset=float(data["offset"]),
                        from_id=data["from_id"],
                        from_type=data["from_type"],
                        timestamp=int(data["timestamp"]),
                    )
                )
                # print(f"📡 Sent location update → {data['account_id']}", flush=True)
                print(data,"subscribe location data")
            except Exception as e:
                print("❌ Error in SubscribeLocations:", e)
                break


    async def GetLocationHistory(self, request, context):
        print(f"📜 GetLocationHistory (WITH FILTERS) → {request.account_id}")

        async with async_session() as session:
            try:

                # -----------------------------
                # Extract main parameters
                # -----------------------------
                # account_id = UUID(str(request.account_id))
                start_ms = int(request.start_time)
                end_ms = int(request.end_time)

                page = request.page or 1
                page_size = request.page_size or 20
                offset = (page - 1) * page_size

                # -----------------------------
            # OPTIONAL account_id
            # -----------------------------
                account_id = None
                if request.account_id and request.account_id.strip() != "":
                    try:
                        account_id = UUID(str(request.account_id))
                    except:
                        account_id = None  # skip invalid UUID

                # -----------------------------
                # Base Query
                # -----------------------------
                query = select(
                    Location.account_id,
                    Location.coordinates,
                    Location.status,
                    Location.created_at,
                    Location.metadatas)
                # ).where(Location.account_id == account_id)
                
                # -----------------------------
            # Apply ONLY IF account_id provided
            # -----------------------------
                if account_id:
                    query = query.where(Location.account_id == account_id)
                    # -----------------------------
                # Time-range filter
                # -----------------------------
                query = query.where(
                    Location.created_at.between(
                        datetime.fromtimestamp(start_ms / 1000),
                        datetime.fromtimestamp(end_ms / 1000)
                    )
                )

                # =====================================================
                # 1️⃣ APPLY SEARCH FIELDS (ILIKE)
                # =====================================================
                search_fields = request.search_key.fields.items()
                for key, value in search_fields:
                    column = getattr(Location, key, None)
                    if column is not None:
                        # # Convert value if column is UUID
                        # if isinstance(column.type, UUID):
                        #     value = UUID(str(value))
                        query = query.where(
                            cast(column, String).ilike(f"%{value}%")
                        )

                # =====================================================
                # 2️⃣ APPLY SEARCH METADATAS (ILIKE)
                # =====================================================
                search_meta = struct_to_dict(request.search_key.meta_data)
                for key, value in search_meta.items():
                    query = query.where(
                        and_(
                            Location.metadatas.has_key(key),
                            cast(Location.metadatas[key].astext, String).ilike(f"%{value}%")
                        )
                    )

                # =====================================================
                # 3️⃣ APPLY FILTER FIELDS (EXACT)
                # =====================================================
                filter_fields = request.filter.fields.items()
                for key, value in filter_fields:
                    column = getattr(Location, key, None)
                    if column is not None:
                        # Convert UUID fields properly
                        # if isinstance(column.type, UUID):
                        #     value = UUID(str(value))
                        query = query.where(column == value)

                # =====================================================
                # 4️⃣ APPLY FILTER METADATAS (EXACT)
                # =====================================================
                filter_meta = struct_to_dict(request.filter.meta_data)
                for key, value in filter_meta.items():
                    query = query.where(
                        and_(
                            Location.metadatas.has_key(key),
                            Location.metadatas[key].astext == str(value)
                        )
                    )

                # =====================================================
                # PAGINATION
                # =====================================================
                count_query = select(func.count()).select_from(query.subquery())
                total_result = await session.execute(count_query)
                total = total_result.scalar_one()

                result = await session.execute(
                    query.order_by(Location.created_at.desc())
                        .limit(page_size)
                        .offset(offset)
                )
                rows = result.all()

                # =====================================================
                # BUILD RESPONSE
                # =====================================================
                items = []

                for r in rows:
                    # Proper geometry extraction
                    point_query = select(
                    geofunc.ST_Y(r.coordinates).label("lat"),
                    geofunc.ST_X(r.coordinates).label("lng")
                    )

                    result_xy = await session.execute(point_query)
                    lat, lng = result_xy.fetchone()

                    items.append(
                    location_pb2.LocationHistory(
                        account_id=str(r.account_id),
                        coordinates=location_pb2.Coordinates(
                            latitude=float(lat),
                            longitude=float(lng)
                        ),
                        status=r.status or "UNKNOWN",
                        timestamp=int(r.created_at.timestamp() * 1000)
                        )
                    )

                return location_pb2.LocationHistoryResponse(
                    items=items,
                    total=total,
                    page=page,
                    page_size=page_size,
                    total_pages=(total + page_size - 1) // page_size,
                )

            except Exception as e:
                print("❌ Error filtering LocationHistory:", e)
                raise e
    #getlocation history
    # async def GetLocationHistory(self, request, context):
    #     print(f"📜 GetLocationHistory CALLED → {request.account_id}", flush=True)
    #     async with async_session() as session:
    #         try:
    #             print("DEBUG RAW VALUES:", type(request.start_time),
    #   type(request.end_time))

    #             # SAFE parsing
    #             account_id = str(request.account_id)
    #             start_ms = int(str(request.start_time))
    #             end_ms = int(str(request.end_time))
    #             print(f"📜 Fetching history for {account_id} from {start_ms} to {end_ms}")

    #             page = request.page or 1
    #             page_size = request.page_size or 20
    #             offset = (page - 1) * page_size

    #             stmt = text("""
    #                 SELECT account_id,
    #                     ST_Y(coordinates::geometry) AS lat,
    #                     ST_X(coordinates::geometry) AS lng,
    #                     status,
    #                     extract(epoch from created_at) * 1000 AS timestamp
    #                 FROM location
    #                 WHERE account_id = :account_id
    #                 AND created_at IS NOT NULL
    #                 AND created_at BETWEEN 
    #                     TO_TIMESTAMP(:start_ms / 1000.0) AND 
    #                     TO_TIMESTAMP(:end_ms / 1000.0)
    #                 ORDER BY created_at DESC
    #                 LIMIT :limit OFFSET :offset;
    #             """)

    #             # EXECUTE
    #             result = await session.execute(
    #                 stmt,
    #                 {
    #                     "account_id": account_id,
    #                     "start_ms": start_ms,
    #                     "end_ms": end_ms,
    #                     "limit": page_size,
    #                     "offset": offset,
    #                 }
    #             )

    #             rows = result.fetchall()
    #             print(f"📜 Rows fetched: {len(rows)}")

    #             # BUILD RESPONSE
    #             items = []
    #             for r in rows:
    #                 ts = int(float(r.timestamp))

    #                 safe_status = r.status or "UNKNOWN"

    #                 items.append(
    #                     location_pb2.LocationHistory(
    #                         account_id=str(r.account_id),
    #                         coordinates=location_pb2.Coordinates(
    #                             latitude=float(r.lat),
    #                             longitude=float(r.lng)
    #                         ),
    #                         status=safe_status,
    #                         timestamp=ts
    #                     )
    #                 )

    #             return location_pb2.LocationHistoryResponse(
    #                 items=items,
    #                 total=len(items),
    #                 page=page,
    #                 page_size=page_size,
    #                 total_pages=1,
    #             )

    #         except Exception as e:
    #             print("❌ Error:", e)
    #             raise e
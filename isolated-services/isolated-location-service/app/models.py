import uuid
from sqlalchemy import (
    Column,
    String,
    Boolean,
    DateTime,
    func,
    Float,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.ext.declarative import declared_attr
from geoalchemy2 import Geometry
from utils.handlers import HypertableDDL
from utils.ddl import create_ddl

from database import Base

alembic_metadata = Base.metadata


class CommonBaseModel(Base):
    __abstract__ = True

    @declared_attr
    def id(cls):
        return Column(
            UUID(as_uuid=True),
            primary_key=True,
            default=uuid.uuid4,
            # unique=True,
            nullable=False,
        )

    @declared_attr
    def created_at(cls):
        # IMPORTANT: Timescale hypertable time column
        return Column(
            DateTime(timezone=True),
            primary_key=True,
            server_default=func.now(),
            nullable=False,
        )

    @declared_attr
    def updated_at(cls):
        return Column(
            DateTime(timezone=True),
            server_default=func.now(),
            onupdate=func.now()
        )

    @declared_attr
    def deleted_at(cls):
        return Column(DateTime(timezone=True), nullable=True)

    @declared_attr
    def is_active(cls):
        return Column(Boolean, server_default="TRUE", nullable=False)

    @declared_attr
    def metadatas(cls):
        return Column(JSONB, nullable=True)


class Location(CommonBaseModel):
    __tablename__ = "location"

    account_id = Column(UUID(as_uuid=True), nullable=False)
    type = Column(String, nullable=False)
    coordinates = Column(Geometry("POINT", srid=4326), nullable=False)
    status = Column(String, nullable=True)
    offset = Column(Float, nullable=True)
    from_id = Column(UUID(as_uuid=True), nullable=True)
    from_type = Column(String, nullable=True)

    
create_ddl(Location, HypertableDDL(time_column_name="created_at"))

from sqlalchemy import (
    Boolean,
    Column,
    Enum as SQLAEnum,
    String,
    DateTime,
    func,
    ForeignKey,
    Integer,
)
from enum import Enum
from sqlalchemy.sql.sqltypes import TIMESTAMP
from sqlalchemy.sql.expression import text
from database import Base
from sqlalchemy.ext.declarative import declared_attr
from sqlalchemy.dialects.postgresql import JSONB, UUID, ENUM
import uuid
from models_enum import MessageType, RoomStatus, RoomType


# Define the Enum types
from sqlalchemy.dialects.postgresql import ENUM

alembic_metadata = Base.metadata


class CommonBaseModel(Base):
    __abstract__ = True

    @declared_attr
    def id(cls):
        return Column(
            UUID(as_uuid=True),
            primary_key=True,
            default=uuid.uuid4,
            unique=True,
            nullable=False,
        )

    @declared_attr
    def created_at(cls):
        return Column(DateTime(timezone=True), server_default=func.now())

    @declared_attr
    def updated_at(cls):
        return Column(DateTime(timezone=True), onupdate=func.now())
    
    @declared_attr
    def deleted_at(cls):
        return Column(DateTime(timezone=True), onupdate=func.now())

    @declared_attr
    def is_active(cls):
        return Column(Boolean, server_default="TRUE", nullable=False)

    def as_dict(self):
        return {
            column.name: getattr(self, column.name) for column in self.__table__.columns
        }


class Room(CommonBaseModel):
    __tablename__ = "room"

    title = Column(String, nullable=False)
    description = Column(String, nullable=False)
    room_type = Column(ENUM(RoomType), nullable=False)
    status = Column(ENUM(RoomStatus), nullable=False, server_default=RoomStatus.OPEN)


class Participant(CommonBaseModel):
    __tablename__ = "participant"

    room_id = Column(UUID(as_uuid=True), ForeignKey("room.id"), nullable=False)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    last_active_at = Column(DateTime(timezone=True), onupdate=func.now())


class Message(CommonBaseModel):
    __tablename__ = "message"

    room_id = Column(UUID(as_uuid=True), ForeignKey("room.id"), nullable=False)
    from_user_id = Column(UUID(as_uuid=True), nullable=False)
    message = Column(String, nullable=False)
    message_type = Column(ENUM(MessageType), nullable=False)


class Files(CommonBaseModel):
    __tablename__ = "files"

    name = Column(String, nullable=False)
    url = Column(String, nullable=False)
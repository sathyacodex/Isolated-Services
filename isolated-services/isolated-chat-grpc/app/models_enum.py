from enum import Enum


class RoomType(str, Enum):
    SUPPORT = "SUPPORT"
    PERSONAL = "PERSONAL"
    GROUP = "GROUP"

class RoomStatus(str, Enum):
    OPEN = "OPEN"
    OCCUPIED = "OCCUPIED"
    RESOLVED = "RESOLVED"
    REOPENED = "REOPENED"
class MessageType(str, Enum):
    TEXT = "TEXT"
    IMAGE = "IMAGE"
    VIDEO = "VIDEO"
    AUDIO = "AUDIO"
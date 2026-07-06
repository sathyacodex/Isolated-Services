from enum import Enum


class SupportType(str, Enum):
    DISPUTE = "DISPUTE"
    ESCALATION = "ESCALATION"
    CANCELLATION = "CANCELLATION"
    ENQUIRY = "ENQUIRY"
    HELP = "HELP"

class SupportSeverityType(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    TOP = "TOP"
    URGENT = "URGENT"
   

class SupportStatus(str, Enum):
    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    WAITING_ON_USER = "WAITING_ON_USER"
    WAITING_ON_INTERNAL = "WAITING_ON_INTERNAL"
    ON_HOLD = "ON_HOLD"
    RESOLVED = "RESOLVED"


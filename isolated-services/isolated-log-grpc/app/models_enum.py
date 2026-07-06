from enum import Enum
from pydantic import BaseModel


class LogSeverity(str, Enum):
    INFO = "INFO"
    WARN = "WARNING"
    ERROR = "ERROR"
    DEBUG = "DEBUG"


class LogBase(BaseModel):
    severity: LogSeverity

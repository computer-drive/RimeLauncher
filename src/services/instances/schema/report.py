from datetime import datetime
from typing import Literal

from pydantic import BaseModel

class CrashReport(BaseModel):
    version: int = 1
    created_at: datetime

    class Instance(BaseModel):
        instance: str
        version: str
        arguments: list[str]
    instance: Instance

    class Exit(BaseModel):
        code: int
        signal: str
    exit: Exit

    class Log(BaseModel):
        stream: Literal["stdout", "stderr"]
        level: Literal["DEBUG", "INFO", "WARN", "ERROR", "FATAL", None]
        text: str
    logs: list[Log]


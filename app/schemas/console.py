from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, field_validator


class ConsoleCreateInstanceRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: Optional[str] = None
    key: Optional[str] = None
    gamemode: Optional[str] = None
    type_badge: Optional[str] = None
    port: Optional[Any] = None
    maxplayers: Optional[Any] = "8"
    map: Optional[str] = None
    hostname: Optional[str] = None
    io_encoding: Optional[str] = "UTF-8 / UTF-8"
    expires_at: Optional[str] = None
    extra_params: Optional[str] = ""


class ConsoleConfigSaveRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    path: Optional[str] = ""
    content: str = ""
    exec_instance: Optional[str] = ""


class ConsolePowerRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    operation: Optional[str] = None
    offset: Optional[int] = None

    @field_validator("operation")
    @classmethod
    def validate_operation(cls, val: Optional[str]) -> str:
        op = (val or "").strip().lower()
        if op not in {"start", "stop", "restart", "terminate"}:
            raise ValueError("无效的电源控制指令")
        return op


class ConsoleCommandRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    command: Optional[str] = None
    offset: Optional[int] = None

    @field_validator("command")
    @classmethod
    def validate_command(cls, val: Optional[str]) -> str:
        cmd = (val or "").strip()
        if not cmd:
            raise ValueError("命令不能为空")
        return cmd


class ConsoleOffsetRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    offset: Optional[int] = None


class ConsoleKickPlayerRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    userid: Optional[Any] = None
    name: Optional[str] = ""
    reason: Optional[str] = ""


class ConsoleBanPlayerRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    steam_id: Optional[str] = None
    minutes: Any = 0
    userid: Optional[Any] = None
    name: Optional[str] = ""
    reason: Optional[str] = ""


class ConsoleUnbanPlayerRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    steam_id: Optional[str] = None


class ConsoleAddAdminRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    steam_id: Optional[str] = None
    flags: Optional[str] = "z"
    immunity: Any = 99
    remark: Optional[str] = None
    name: Optional[str] = None


class ConsoleRemoveAdminRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    steam_id: Optional[str] = None


class ConsoleUpdateSettingsRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: Optional[str] = None
    hostname: Optional[str] = None
    gamemode: Optional[str] = None
    type_badge: Optional[str] = None
    port: Optional[Any] = None
    maxplayers: Optional[Any] = None
    map: Optional[str] = None
    io_encoding: Optional[str] = None
    expires_at: Optional[str] = None
    extra_params: Optional[str] = None


class ConsoleTaskOpRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    op: str = "add"
    id: Optional[str] = None
    name: Optional[str] = ""
    cron: Optional[str] = ""
    action: Optional[str] = "restart"
    payload: Optional[str] = ""


class ConsoleSwitchMapRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    map: Optional[str] = None
    offset: Optional[int] = None

from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, model_validator


class SystemActionRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    action: Optional[str] = None
    payload: Optional[Any] = None
    command: Optional[str] = None


class FileListRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    path: str = ""


class FilePathRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    path: Optional[str] = None

    @model_validator(mode="after")
    def validate_required_path(self) -> "FilePathRequest":
        if not self.path:
            raise ValueError("缺少路径")
        return self


class FileSaveContentRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    path: Optional[str] = None
    content: Optional[str] = None

    @model_validator(mode="after")
    def validate_save_params(self) -> "FileSaveContentRequest":
        if not self.path or self.content is None:
            raise ValueError("缺少参数")
        return self


class FileRenameRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    path: Optional[str] = None
    new_name: Optional[Any] = None

    @model_validator(mode="after")
    def validate_rename_params(self) -> "FileRenameRequest":
        if not self.path or not isinstance(self.new_name, str) or not self.new_name.strip():
            raise ValueError("缺少路径或新名称")
        cleaned = self.new_name.strip()
        if cleaned in {".", ".."} or "/" in cleaned or "\\" in cleaned:
            raise ValueError("新名称无效")
        self.new_name = cleaned
        return self


class FileMoveRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    source_path: Optional[str] = None
    destination_path: Optional[str] = None

    @model_validator(mode="after")
    def validate_move_params(self) -> "FileMoveRequest":
        if not self.source_path or self.destination_path is None:
            raise ValueError("缺少源文件夹或目标文件夹路径")
        return self

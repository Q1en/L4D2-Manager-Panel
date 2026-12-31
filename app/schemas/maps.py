from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, model_validator

from services.map_manager import DEFAULT_CHUNK_SIZE


class MapRenameRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    path: Optional[str] = None
    new_name: Optional[str] = None


class MapDeleteRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    paths: Optional[List[str]] = None
    path: Optional[str] = None

    def resolved_paths(self) -> Optional[List[str]]:
        if self.paths is not None:
            return self.paths
        if self.path:
            return [self.path]
        return None


class MapUploadInitRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    filename: Optional[str] = None
    file_size: Optional[Any] = None
    fingerprint: str = ""
    chunk_size: Any = DEFAULT_CHUNK_SIZE
    overwrite: bool = True


class MapUploadCompleteRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    upload_id: Optional[str] = None
    overwrite: Optional[bool] = None

    @model_validator(mode="after")
    def validate_upload_id(self) -> "MapUploadCompleteRequest":
        uid = str(self.upload_id or "").strip()
        if not uid:
            raise ValueError("缺少 upload_id 参数")
        self.upload_id = uid
        return self


class MapParseRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    inputs: Optional[Any] = None
    input: Optional[Any] = ""

    def resolved_input(self) -> Any:
        if "inputs" in self.model_fields_set:
            return self.inputs
        return self.input

    @model_validator(mode="after")
    def validate_non_empty(self) -> "MapParseRequest":
        raw = self.resolved_input()
        if not raw or (isinstance(raw, str) and not raw.strip()):
            raise ValueError("请输入需要解析的链接或工坊 ID")
        return self


class MapTaskCreateRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    inputs: Optional[Any] = None
    input: Optional[Any] = None
    items: Optional[List[Dict[str, Any]]] = None
    overwrite: bool = True

    def resolved_input(self) -> Any:
        if "inputs" in self.model_fields_set:
            return self.inputs
        return self.input


class MapTaskClearRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    scope: Optional[str] = "finished"

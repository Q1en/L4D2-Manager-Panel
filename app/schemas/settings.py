from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, field_validator

from services.settings_service import VALID_DEPLOY_MODES


class SteamCmdSourceInput(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: Optional[str] = None
    name: Optional[str] = None
    url: Optional[Any] = None
    enabled: bool = True
    builtin: Optional[bool] = None


class SteamAccountInput(BaseModel):
    model_config = ConfigDict(extra="allow")

    username: Optional[str] = None
    password: Optional[str] = None
    clear: Optional[bool] = None


class DeploySettingsUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    deploy_mode: Optional[str] = None
    steamcmd_sources: Optional[List[SteamCmdSourceInput]] = None
    steam_account: Optional[SteamAccountInput] = None

    @field_validator("deploy_mode")
    @classmethod
    def validate_deploy_mode(cls, val: Optional[str]) -> Optional[str]:
        if val is None:
            return None
        mode = str(val).strip()
        if mode not in VALID_DEPLOY_MODES:
            raise ValueError(f"不支持的下载方式: {mode}")
        return mode

    def to_update_dict(self) -> Dict[str, Any]:
        raw: Dict[str, Any] = {}
        if "deploy_mode" in self.model_fields_set:
            raw["deploy_mode"] = self.deploy_mode or ""
        if "steamcmd_sources" in self.model_fields_set:
            if self.steamcmd_sources is None:
                raw["steamcmd_sources"] = None
            else:
                raw["steamcmd_sources"] = [item.model_dump(exclude_none=True) for item in self.steamcmd_sources]
        if "steam_account" in self.model_fields_set:
            raw["steam_account"] = (
                self.steam_account.model_dump(exclude_unset=True)
                if self.steam_account is not None
                else None
            )
        return raw


class DeploySettingsResetRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    scope: Optional[str] = "all"

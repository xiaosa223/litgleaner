"""Persist and resolve settings for the dedicated profile."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError, ValidationInfo, field_validator

from litgleaner.domain.errors import InvalidRequest
from litgleaner.infra.campus_gateway import (
    DEFAULT_IV,
    DEFAULT_KEY,
    get_school,
    rewrite_campus_url,
    validate_gateway,
)

CARSI_PORTAL = "https://ds.carsi.edu.cn/login/index.html"


class AcademicBrowserSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    institution: str | None = None
    school: str | None = None
    webvpn_host: str | None = None
    ezproxy_prefix: str | None = None
    carsi_enabled: bool = False
    auto_launch: bool = True

    @field_validator("institution", "school", "webvpn_host", "ezproxy_prefix")
    @classmethod
    def normalize(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @field_validator("webvpn_host", "ezproxy_prefix")
    @classmethod
    def validate_proxy(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is not None:
            return validate_gateway(value, webvpn=info.field_name == "webvpn_host")
        return None

    @property
    def school_gateway(self) -> str | None:
        item = get_school(self.school or "")
        return item.host if item and item.school_type == "webvpn" else None

    def validated_rewriter(self) -> CampusRewriter:
        school = get_school(self.school or "")
        webvpn = self.webvpn_host or self.school_gateway
        ezproxy = self.ezproxy_prefix or (
            school.host if school and school.school_type == "ezproxy" else None
        )
        if webvpn:
            webvpn = validate_gateway(webvpn, webvpn=True, resolve=True)
        elif ezproxy:
            ezproxy = validate_gateway(ezproxy, webvpn=False, resolve=True)
        use_school_key = school is not None and self.webvpn_host is None
        return CampusRewriter(
            webvpn,
            ezproxy,
            school.key if use_school_key and school else DEFAULT_KEY,
            school.iv if use_school_key and school else DEFAULT_IV,
        )

    def portal_url(self, target: str) -> str | None:
        if target == "carsi" or (target == "portal" and self.carsi_enabled):
            return CARSI_PORTAL
        webvpn = self.webvpn_host or self.school_gateway
        if webvpn:
            return validate_gateway(webvpn, webvpn=True, resolve=True)
        if target == "webvpn":
            return None
        school = get_school(self.school or "")
        prefix = self.ezproxy_prefix or (school.host if school else None)
        if prefix:
            return validate_gateway(prefix, webvpn=False, resolve=True)
        return CARSI_PORTAL


class CampusRewriter:
    def __init__(self, webvpn: str | None, ezproxy: str | None, key: bytes, iv: bytes) -> None:
        self.webvpn = webvpn
        self.ezproxy = ezproxy
        self.key = key
        self.iv = iv

    def __call__(self, url: str) -> str:
        return rewrite_campus_url(
            url, webvpn_host=self.webvpn, key=self.key, iv=self.iv, ezproxy_prefix=self.ezproxy
        )


def load_settings(path: Path) -> AcademicBrowserSettings:
    if path.is_symlink():
        raise InvalidRequest("学术浏览器配置必须保存在独立文件中")
    try:
        return AcademicBrowserSettings.model_validate_json(path.read_bytes())
    except FileNotFoundError:
        return AcademicBrowserSettings()
    except (OSError, ValidationError):
        raise InvalidRequest("无法读取学术浏览器配置") from None


def save_settings(path: Path, settings: AcademicBrowserSettings) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(settings.model_dump_json().encode())
            stream.close()
            temporary.chmod(0o600)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

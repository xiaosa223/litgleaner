from pathlib import Path
from typing import Literal

from pydantic import Field

from litgleaner.domain.base import FrozenModel
from litgleaner.domain.errors import ConfigError
from litgleaner.infra.config_llm import AdapterConfig
from litgleaner.ports.blobstore import BlobStore


class StorageSettings(FrozenModel):
    backend: Literal["local", "s3"] = "local"
    remote: AdapterConfig = Field(default_factory=lambda: AdapterConfig(adapter="s3"))
    upload_snapshots: bool = False


def upload_snapshot(blobs: BlobStore, path: Path) -> str:
    if not path.is_file():
        raise ConfigError("备份文件不存在")
    key = f"snapshots/{path.name}"
    blobs.put(key, path.read_bytes())
    return key

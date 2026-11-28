import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from litgleaner.adapters.blobstore.local import LocalBlobStore
from litgleaner.adapters.blobstore.s3 import S3BlobStore
from litgleaner.domain.errors import ConfigError
from litgleaner.ports.blobstore import BlobStore
from litgleaner.ports.secrets import SecretStore


def build_storage(
    backend: str, local_path: Path, options: Mapping[str, Any], secrets: SecretStore
) -> BlobStore:
    if backend == "local":
        return LocalBlobStore(local_path)
    access_env = str(options.get("access_key_id_env", "AWS_ACCESS_KEY_ID"))
    secret_env = str(options.get("secret_access_key_env", "AWS_SECRET_ACCESS_KEY"))
    access = (
        os.environ.get(access_env)
        or secrets.get(access_env)
        or str(options.get("access_key_id", ""))
    )
    secret = (
        os.environ.get(secret_env)
        or secrets.get(secret_env)
        or str(options.get("secret_access_key", ""))
    )
    if backend != "s3":
        raise ConfigError("存储类型无效")
    return S3BlobStore(options, access_key_id=access, secret_access_key=secret)

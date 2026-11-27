"""把安装包内置的默认配置安全地初始化到用户数据目录。"""

import shutil
import tempfile
from pathlib import Path

from litgleaner.domain.errors import ConfigError
from litgleaner.infra.config import BASE_CONFIG_FILES


def _require_template(bundle_dir: Path) -> Path:
    source = bundle_dir / "config"
    app_path = source / "app.yaml"
    if not app_path.is_file():
        raise ConfigError(f"安装包默认配置缺少 app.yaml：{bundle_dir}")
    return source


def _check_target(config_dir: Path) -> bool:
    if not config_dir.exists():
        return False
    if not config_dir.is_dir():
        raise ConfigError(f"配置路径不是目录：{config_dir}")
    if (config_dir / "app.yaml").is_file():
        return True
    if any(config_dir.iterdir()):
        raise ConfigError(
            f"配置目录 {config_dir} 已存在但缺少 app.yaml，请先清空或移除该目录后再启动"
        )
    return False


def _copy_atomically(source: Path, config_dir: Path) -> None:
    parent = config_dir.parent
    temporary = Path(tempfile.mkdtemp(prefix=f".{config_dir.name}.seed-", dir=parent))
    temporary.rmdir()
    try:
        shutil.copytree(
            source,
            temporary,
            ignore=lambda directory, names: (
                set(BASE_CONFIG_FILES) if Path(directory) == source else set()
            ),
        )
        if config_dir.exists():
            config_dir.rmdir()
        temporary.replace(config_dir)
    except OSError as error:
        if temporary.exists():
            shutil.rmtree(temporary)
        raise ConfigError(f"复制默认配置失败：{config_dir}：{error}") from error


def seed_config(bundle_dir: Path, config_dir: Path) -> None:
    bundle = bundle_dir.resolve()
    target = config_dir.resolve()
    if _check_target(target):
        return
    source = _require_template(bundle)
    target.parent.mkdir(parents=True, exist_ok=True)
    _copy_atomically(source, target)

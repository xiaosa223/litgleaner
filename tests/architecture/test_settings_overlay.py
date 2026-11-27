"""界面保存只写本机覆盖文件，代码里不出现基底配置文件名（ADR 0034）。"""

from pathlib import Path

import pytest

SRC = Path(__file__).parents[2] / "src" / "litgleaner"
BASE_FILES = ("llm.yaml", "sources.yaml", "retention.yaml", "retention.local.yaml")
PY_FILES = sorted(path for path in SRC.rglob("*.py") if path != SRC / "infra/config.py")


@pytest.mark.parametrize("path", PY_FILES, ids=[str(p.relative_to(SRC)) for p in PY_FILES])
def test_no_code_names_base_settings_files(path: Path):
    text = path.read_text(encoding="utf-8")
    named = [name for name in BASE_FILES if f'"{name}"' in text]
    assert not named, (
        f"{path.name} 直接引用了 {named}：基底配置只读。读取走 infra/config_overlay.py 的 "
        "load_layered_model，界面保存走 LocalOverlay.for_stem(目录, 名称) "
        "写 *.local.yaml（ADR 0034）。"
    )

"""通过 InstSci 的可见浏览器工作流获取机构订阅论文全文。"""

import json
import os
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import Field

from litgleaner.adapters.common.options import FullTextOptions, parse_options
from litgleaner.adapters.common.records import alias_value
from litgleaner.domain.errors import ConfigError, SchemaChanged, TransientError, WaitingForWork
from litgleaner.domain.identity import normalize_doi
from litgleaner.ports.fulltext import FullText, FullTextRequest

_RUN_LOCK = threading.Lock()
_PDF_MAGIC = b"%PDF-"
_BROWSER_ENV = frozenset(
    {
        "PATH",
        "TMPDIR",
        "TEMP",
        "TMP",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "LANG",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "NO_PROXY",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "REQUESTS_CA_BUNDLE",
    }
)


def _browser_env(runs: Path) -> dict[str, str]:
    home = (runs / "session").resolve()
    home.mkdir(mode=0o700, exist_ok=True)
    env = {key: value for key, value in os.environ.items() if key.upper() in _BROWSER_ENV}
    return {
        **env,
        "HOME": str(home),
        "USERPROFILE": str(home),
        "CLOAKBROWSER_CACHE_DIR": str(home / "cloakbrowser"),
    }


class InstSciOptions(FullTextOptions):
    command: str = "instsci"
    institution: str | None = None
    runs_dir: str = "data/instsci/runs"
    timeout_seconds: float = Field(default=900, gt=0, le=7200)


class InstSciFullText:
    """调用用户安装的 InstSci CLI；登录凭据留在 InstSci 的本机浏览器配置中。"""

    name = "instsci"

    def __init__(self, options: Mapping[str, Any]) -> None:
        self._options = parse_options(InstSciOptions, options, self.name)

    def fetch(self, request: FullTextRequest) -> FullText | None:
        doi = alias_value(request.aliases, "doi")
        if doi is None:
            return None
        if not self._options.institution or not self._options.institution.strip():
            raise WaitingForWork("请先在全文来源配置中填写 institution（本人所属订阅机构）")
        command = shutil.which(self._options.command)
        if command is None:
            raise ConfigError(
                f"已启用 InstSci 全文来源，但找不到命令 {self._options.command!r}；"
                "请按 docs/SOURCES.md 安装独立的 InstSci CLI"
            )
        # InstSci 维护单一的持久浏览器会话；串行运行，避免并发任务互相抢占登录窗口。
        with _RUN_LOCK:
            runs = Path(self._options.runs_dir)
            runs.mkdir(parents=True, exist_ok=True, mode=0o700)
            root = Path(tempfile.mkdtemp(prefix="paper-", dir=runs)).resolve()
            return self._fetch_doi(command, doi, root)

    def _fetch_doi(self, command: str, doi: str, root: Path) -> FullText | None:
        input_file, output_dir = root / "doi.txt", root / "output"
        input_file.write_text(f"{doi}\n", encoding="utf-8")
        args = [
            command,
            "papers",
            str(input_file),
            "--publisher",
            "auto",
            "--output",
            str(output_dir),
            "--no-retry",
            "--login-timeout",
            str(max(1, int(self._options.timeout_seconds) - 180)),
        ]
        if self._options.institution:
            args.extend(("--institution", self._options.institution))
        try:
            completed = subprocess.run(
                args,
                env=_browser_env(root.parent),
                stdin=subprocess.DEVNULL,
                check=False,
                timeout=self._options.timeout_seconds,
            )
        except subprocess.TimeoutExpired as error:
            raise TransientError(
                "InstSci 获取全文超时；请检查可见浏览器中的登录或验证状态"
            ) from error
        except OSError as error:
            raise TransientError(f"InstSci 无法启动：{type(error).__name__}") from error
        if completed.returncode not in {0, 2}:
            raise TransientError(f"InstSci 未完成全文获取，退出码 {completed.returncode}")
        manifest = output_dir / "complete" / "manifest.json"
        content = (
            None
            if completed.returncode == 2 and not manifest.exists()
            else self._pdf_bytes(output_dir, doi)
        )
        if content:
            return FullText(content, "subscribed", self.name)
        if completed.returncode == 2:
            raise WaitingForWork("机构全文等待用户在 InstSci 可见浏览器完成认证或核对论文")
        return None

    def _pdf_bytes(self, output_dir: Path, doi: str) -> bytes | None:
        manifest = output_dir / "complete" / "manifest.json"
        if not manifest.exists():
            raise SchemaChanged("InstSci 缺少 complete/manifest.json，无法核对下载结果")
        try:
            entries = json.loads(manifest.read_text(encoding="utf-8"))
        except (ValueError, OSError) as error:
            raise SchemaChanged("InstSci 下载清单无法读取") from error
        if not isinstance(entries, list):
            raise SchemaChanged("InstSci 下载清单格式不兼容")
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("doi"), str):
                continue
            if normalize_doi(entry["doi"]) != normalize_doi(doi):
                continue
            if entry.get("status") != "success" or entry.get("verified_match") is not True:
                continue
            path = Path(str(entry.get("pdf_path", ""))).resolve()
            pdf_root = output_dir.absolute() / "complete" / "pdfs"
            if not path.is_relative_to(pdf_root):
                raise SchemaChanged("InstSci PDF 路径不在本次主论文目录中")
            try:
                with path.open("rb") as handle:
                    content = handle.read(self._options.max_pdf_mb * 1_000_000 + 1)
            except OSError:
                continue
            within_limit = len(content) <= self._options.max_pdf_mb * 1_000_000
            if within_limit and content.startswith(_PDF_MAGIC):
                # InstSci 的批量结果未提供可验证的许可证分类，保守按订阅材料保存。
                return content
        return None

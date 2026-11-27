"""Open the local reader without placing its token in a process argument."""

import html
import os
import webbrowser
from pathlib import Path


def open_in_browser(url: str, directory: Path) -> Path:
    """通过只有本人可读的跳转页打开启动链接。

    直接把链接交给浏览器时，令牌会出现在 open 等子进程的命令行参数里，本机其他用户用 ps 就能看到。
    """
    directory.mkdir(parents=True, exist_ok=True)
    path = (directory / "reader-launch.html").resolve()
    escaped = html.escape(url, quote=True)
    page = (
        '<!doctype html><meta charset="utf-8">'
        f'<meta http-equiv="refresh" content="0;url={escaped}">'
        f'<a href="{escaped}">打开拾穗领读器</a>'
    )
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(page)
    path.chmod(0o600)  # 文件已存在时 os.open 不会改权限
    webbrowser.open(path.as_uri())
    return path

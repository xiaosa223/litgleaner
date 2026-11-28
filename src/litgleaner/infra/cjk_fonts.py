import os
import platform
import stat
from pathlib import Path

_MEDIA_TYPES = {".ttf": "font/ttf", ".otf": "font/otf", ".ttc": "font/collection"}


def system_font_paths() -> tuple[Path, ...]:
    system = platform.system()
    if system == "Darwin":
        return (
            Path("/System/Library/Fonts/PingFang.ttc"),
            Path("/System/Library/Fonts/STHeiti Light.ttc"),
            Path("/System/Library/Fonts/Supplemental/Songti.ttc"),
            Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
        )
    if system == "Windows":
        fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        return tuple(fonts / name for name in ("msyh.ttc", "msyh.ttf", "simsun.ttc", "simhei.ttf"))
    if system == "Linux":
        return (
            Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
            Path("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc"),
            Path("/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc"),
            Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
        )
    return ()


def _read_font(path: Path) -> tuple[bytes, str] | None:
    media_type = _MEDIA_TYPES.get(path.suffix.lower())
    if media_type is None:
        return None
    try:
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or not before.st_mode & 0o444:
            return None
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        flags |= getattr(os, "O_BINARY", 0)
        with os.fdopen(os.open(path, flags), "rb") as stream:
            opened = os.fstat(stream.fileno())
            if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(before, opened):
                return None
            content = stream.read()
    except (OSError, ValueError):
        return None
    return (content, media_type) if content else None


def load_cjk_font() -> tuple[bytes, str] | None:
    override = os.environ.get("LITGLEANER_CJK_FONT")
    candidates = ((Path(override),) if override else ()) + system_font_paths()
    for path in candidates:
        font = _read_font(path)
        if font is not None:
            return font
    return None

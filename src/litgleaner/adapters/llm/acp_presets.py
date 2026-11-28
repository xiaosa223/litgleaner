import os
import re
import shutil
import subprocess
from pathlib import Path

from litgleaner.adapters.llm.local_agent_args import _launch_prefix
from litgleaner.domain.errors import PermanentError

PRESETS = {
    "codex": ("codex-acp", ()),
    "claude_code": ("claude-agent-acp", ()),
    "deepseek_harness": ("dsh", ("--profile", "acp")),
}
AGENTS = {"acp_codex": "codex", "acp_claude": "claude_code", "acp_dsh": "deepseek_harness"}


def process_environment(preset: str) -> dict[str, str]:
    env = dict(os.environ)
    if os.name != "nt":
        shell = env.get("SHELL", "/bin/sh")
        try:
            result = subprocess.run(
                [shell, "-lc", 'command printf "\\nLITGLEANER_PATH=%s\\n" "$PATH"'],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            paths = [
                line.removeprefix("LITGLEANER_PATH=")
                for line in result.stdout.splitlines()
                if line.startswith("LITGLEANER_PATH=")
            ]
            if result.returncode == 0 and paths:
                entries = (env.get("PATH", "") + os.pathsep + paths[-1]).split(os.pathsep)
                env["PATH"] = os.pathsep.join(dict.fromkeys(part for part in entries if part))
        except (OSError, subprocess.TimeoutExpired):
            pass
    if preset == "deepseek_harness":
        env["DSH_PERMISSION_MODE"] = "read-only"
    return env


def executable(command: str, env: dict[str, str]) -> str | None:
    return shutil.which(command, path=env.get("PATH"))


def launch_command(command: str, args: tuple[str, ...], env: dict[str, str]) -> list[str]:
    found = executable(command, env)
    if found is None:
        raise PermanentError("没有找到 ACP 程序，请安装后重新检测")
    if Path(found).suffix.casefold() in {".cmd", ".bat"}:
        node = executable("node", env)
        script = _node_entry(Path(found))
        if node and script is not None:
            return [node, str(script), *args]
        return [*_launch_prefix(found, command), *args]
    return [found, *args]


def _node_entry(wrapper: Path) -> Path | None:
    packages = {
        "codex-acp": "@zed-industries/codex-acp/dist/index.js",
        "claude-agent-acp": "@zed-industries/claude-agent-acp/dist/index.js",
    }
    known = wrapper.parent / "node_modules" / packages.get(wrapper.stem, "")
    if known.is_file():
        return known
    try:
        text = wrapper.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return None
    entries: list[str] = re.findall(
        r'["\'](?:%~?dp0%?[\\/]?)?(node_modules[\\/][^"\'\r\n]+?\.[cm]?js)["\']', text
    )
    for entry in entries:
        script = (wrapper.parent / entry.replace("\\", "/")).resolve()
        if script.is_relative_to(wrapper.parent.resolve()) and script.is_file():
            return script
    return None

"""Regression checks for the checked-in defaults and the launcher environment."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from litgleaner.infra.config import load_config
from tests.e2e.conftest import copy_checked_in_config

ROOT = Path(__file__).resolve().parents[2]


def test_checked_in_paper_qa_leaves_local_agent_opt_in(tmp_path):
    llm = load_config(copy_checked_in_config(tmp_path / "config")).llm
    assert llm.local_agents.selected is None
    assert "ask" in llm.tasks


@pytest.mark.skipif(sys.platform == "win32", reason="start.sh is the POSIX launcher")
@pytest.mark.parametrize(
    ("environment", "dotenv", "legacy_found", "expected"),
    [
        ({}, None, False, ("unset", "unset")),
        ({"MINERU_API_TOKEN": "shell-mineru"}, None, True, ("shell-mineru", "legacy-compat")),
        ({"COMPAT_API_KEY": "shell-compat"}, None, True, ("legacy-mineru", "shell-compat")),
        (
            {},
            "MINERU_API_TOKEN=dotenv-mineru\nCOMPAT_API_KEY=dotenv-compat\n",
            True,
            ("dotenv-mineru", "dotenv-compat"),
        ),
    ],
)
def test_launcher_credential_precedence(tmp_path, environment, dotenv, legacy_found, expected):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy(ROOT / "scripts/start.sh", scripts)
    shutil.copy(ROOT / ".env.example", tmp_path)
    if dotenv is not None:
        (tmp_path / ".env").write_text(dotenv)
    static = tmp_path / "src/litgleaner/server/static"
    static.mkdir(parents=True)
    (static / "index.html").touch()
    bash_env = tmp_path / "bash-env"
    bash_env.write_text(
        "function /usr/bin/security {\n"
        '    [[ "$LEGACY_FOUND" == "yes" ]] || return 44\n'
        '    case "$5" in\n'
        "        mineru.api.token) echo legacy-mineru ;;\n"
        "        compat.api.key) echo legacy-compat ;;\n"
        "        *) return 1 ;;\n"
        "    esac\n"
        "}\n"
    )
    uv = tmp_path / "uv"
    uv.write_text(
        '#!/bin/bash\nprintf "%s\\n" "${MINERU_API_TOKEN-unset}" "${COMPAT_API_KEY-unset}" "$@"\n'
    )
    uv.chmod(0o755)

    result = subprocess.run(
        ["bash", str(scripts / "start.sh"), "--port", "8765"],
        env={
            "PATH": f"{tmp_path}{os.pathsep}{os.defpath}",
            "USER": "litgleaner-test",
            "BASH_ENV": str(bash_env),
            "LEGACY_FOUND": "yes" if legacy_found else "no",
            **environment,
        },
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )

    assert result.stdout.splitlines() == [*expected, "run", "litgleaner", "serve", "--port", "8765"]

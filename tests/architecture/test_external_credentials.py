"""ADR 0031 permits only the loopback port in Magpie's non-secret settings.json."""

import ast
import re
from pathlib import Path

import pytest

SRC = Path(__file__).parents[2] / "src" / "litgleaner"
FILES = sorted(SRC.rglob("*.py"))
FORBIDDEN = re.compile(
    r"(?<![\w-])(?:auth\.json|\.credentials\.json|\.codex[/\\]auth|"
    r"\.claude[/\\]\.credentials|login data|local state|key4\.db|logins\.json)",
    re.IGNORECASE,
)
SETTINGS_ALLOWLIST = {"infra/local_gateway.py": {"settings.json"}}


@pytest.mark.parametrize("path", FILES, ids=[str(path.relative_to(SRC)) for path in FILES])
def test_external_credential_paths_are_forbidden(path):
    literals = {
        node.value
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    assert not {value for value in literals if FORBIDDEN.search(value)}
    for fragments in ({".codex", "auth"}, {".claude", ".credentials"}):
        assert not fragments <= {value.lower() for value in literals}
    settings = {value for value in literals if "settings.json" in value.lower()}
    assert settings <= SETTINGS_ALLOWLIST.get(path.relative_to(SRC).as_posix(), set())

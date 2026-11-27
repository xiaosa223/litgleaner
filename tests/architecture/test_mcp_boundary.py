import ast
import sys
from pathlib import Path

_SRC = Path(__file__).parents[2] / "src" / "litgleaner"


def test_mcp_transport_uses_only_standard_library():
    tree = ast.parse((_SRC / "mcp_server.py").read_text(encoding="utf-8"))
    imports = {
        alias.name.partition(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    imports.update(
        node.module.partition(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    )
    assert imports <= sys.stdlib_module_names

"""架构规则靠测试执行，不靠自觉。"""

import ast
import re
import tokenize
import tomllib
from pathlib import Path

import pytest

SRC = Path(__file__).parents[2] / "src" / "litgleaner"
MAX_FILE_LINES = 400
MAX_FUNCTION_LINES = 50
VENDOR = re.compile(
    r"mineru|telegram|crossref|ieee|arxiv|openalex|openaire|unpaywall|pubmed|europe_?pmc"
    r"|semantic.?scholar|openreview|zotero|zenodo|core\.ac\.uk"
    r"|anthropic|claude|openai|chatgpt|gpt|gemini|google|deepseek|qwen|feishu|lark|babeldoc|magpie",
    re.IGNORECASE,
)
PY_FILES = sorted(p for p in SRC.rglob("*.py") if "migrations" not in p.parts)


def test_import_linter_covers_every_top_level_module():
    with (SRC.parents[1] / "pyproject.toml").open("rb") as config:
        contracts = tomllib.load(config)["tool"]["importlinter"]["contracts"]
    layers = next(
        contract["layers"]
        for contract in contracts
        if contract["type"] == "layers" and "litgleaner" in contract["containers"]
    )
    covered = {name for layer in layers for name in re.findall(r"\w+", layer)}
    missing = {path.stem for path in SRC.glob("*.py") if path.stem != "__init__"} - covered
    assert not missing, f"Add top-level modules to the import-linter layers: {sorted(missing)}"


def _ids(paths: list[Path]) -> list[str]:
    return [str(path.relative_to(SRC)) for path in paths]


@pytest.mark.parametrize("path", PY_FILES, ids=_ids(PY_FILES))
def test_file_size(path: Path):
    assert len(path.read_text(encoding="utf-8").splitlines()) <= MAX_FILE_LINES


@pytest.mark.parametrize("path", PY_FILES, ids=_ids(PY_FILES))
def test_function_size(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    long_functions = [
        node.name
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and (node.end_lineno or 0) - node.lineno + 1 > MAX_FUNCTION_LINES
    ]
    assert long_functions == []


FLOW = sorted(p for layer in ("application", "ports") for p in (SRC / layer).rglob("*.py"))


@pytest.mark.parametrize("path", FLOW, ids=_ids(FLOW))
def test_flow_code_never_names_a_vendor(path: Path):
    assert VENDOR.findall(path.read_text(encoding="utf-8")) == []


DOMAIN_VENDOR = re.compile(
    r"mineru|telegram|zotero|zenodo|crossref|openalex|openaire|unpaywall|pubmed|europe_?pmc"
    r"|semantic.?scholar|openreview|core\.ac\.uk"
    r"|anthropic|claude|openai|chatgpt|gpt|gemini|google|deepseek|qwen|feishu|飞书|lark|babeldoc|magpie",
    re.IGNORECASE,
)
DOMAIN_FILES = sorted((SRC / "domain").rglob("*.py"))


@pytest.mark.parametrize("path", DOMAIN_FILES, ids=_ids(DOMAIN_FILES))
def test_domain_never_names_llm_or_api_vendors(path: Path):
    assert DOMAIN_VENDOR.findall(path.read_text(encoding="utf-8")) == []


def test_no_print_in_library_code():
    for path in PY_FILES:
        calls = [
            node
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "print"
        ]
        assert calls == [], path


def test_no_lint_or_type_suppressions():
    forbidden = re.compile(r"#\s*(?:noqa\b|type:\s*ignore\b)")
    for path in (*SRC.rglob("*.py"), *SRC.parents[1].joinpath("tests").rglob("*.py")):
        with path.open("rb") as source:
            violations = [
                token.start[0]
                for token in tokenize.tokenize(source.readline)
                if token.type == tokenize.COMMENT and forbidden.match(token.string)
            ]
        assert not violations, (path, violations)

from pathlib import Path

from litgleaner.bootstrap_args import BuildArgs


def _command(value: str) -> str:
    args = BuildArgs("instsci", {"command": value, "runs_dir": "data/runs"}, Path("/proj"), {})
    return args.options_with_paths("runs_dir", commands=("command",))["command"]


def test_bare_command_is_left_for_path_lookup():
    assert _command("instsci") == "instsci"


def test_relative_command_path_resolves_under_project_root():
    assert _command("data/instsci/venv/bin/instsci") == str(
        Path("/proj") / "data/instsci/venv/bin/instsci"
    )


def test_absolute_command_path_is_kept(tmp_path: Path):
    target = str(tmp_path / "opt" / "instsci" / "bin" / "instsci")
    assert _command(target) == target

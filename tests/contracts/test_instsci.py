"""InstSci CLI 的机构全文桥接。"""

import json
import subprocess
from pathlib import Path

import pytest

from litgleaner.adapters.fulltext.instsci import InstSciFullText
from litgleaner.domain.errors import ConfigError, SchemaChanged, TransientError, WaitingForWork
from litgleaner.domain.identity import Alias
from litgleaner.ports.fulltext import FullTextRequest

PDF = b"%PDF-1.7\nverified fixture"


def request(*aliases: Alias) -> FullTextRequest:
    return FullTextRequest("paper-1", "Example paper", aliases)


def test_fetches_doi_pdf_and_marks_license_conservatively(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    monkeypatch.setattr(
        "litgleaner.adapters.fulltext.instsci.shutil.which", lambda _: "/bin/instsci"
    )

    def run(args, **kwargs):
        assert args[1:2] == ["papers"]
        assert Path(args[2]).read_text(encoding="utf-8") == "10.1109/example.1\n"
        assert args[args.index("--institution") + 1] == "Example University"
        out = Path(args[args.index("--output") + 1])
        write_result(out, PDF)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr("litgleaner.adapters.fulltext.instsci.subprocess.run", run)
    provider = InstSciFullText(
        {"command": "instsci", "institution": "Example University", "runs_dir": str(tmp_path)}
    )
    found = provider.fetch(request(Alias("doi", "10.1109/example.1")))
    assert found is not None
    assert (found.content, found.license_basis, found.provider) == (PDF, "subscribed", "instsci")


def test_without_doi_does_not_launch_cli():
    provider = InstSciFullText(
        {"command": "missing-instsci-command", "institution": "Example University"}
    )
    assert provider.fetch(request()) is None


def test_missing_cli_is_reported_only_when_a_doi_requires_it(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("litgleaner.adapters.fulltext.instsci.shutil.which", lambda _: None)
    provider = InstSciFullText(
        {"command": "missing-instsci-command", "institution": "Example University"}
    )
    with pytest.raises(ConfigError, match="找不到命令"):
        provider.fetch(request(Alias("doi", "10.1109/example.1")))


def test_cli_timeout_is_retryable(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setattr(
        "litgleaner.adapters.fulltext.instsci.shutil.which", lambda _: "/bin/instsci"
    )
    provider = InstSciFullText(
        {
            "command": "instsci",
            "institution": "Example University",
            "runs_dir": str(tmp_path),
            "timeout_seconds": 1,
        }
    )

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])

    monkeypatch.setattr("litgleaner.adapters.fulltext.instsci.subprocess.run", timeout)
    with pytest.raises(TransientError, match="超时"):
        provider.fetch(request(Alias("doi", "10.1109/example.1")))


def test_invalid_pdf_output_is_ignored(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setattr(
        "litgleaner.adapters.fulltext.instsci.shutil.which", lambda _: "/bin/instsci"
    )

    def run(args, **kwargs):
        out = Path(args[args.index("--output") + 1])
        write_result(out, b"html")
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr("litgleaner.adapters.fulltext.instsci.subprocess.run", run)
    provider = InstSciFullText(
        {"command": "instsci", "institution": "Example University", "runs_dir": str(tmp_path)}
    )
    assert provider.fetch(request(Alias("doi", "10.1109/example.1"))) is None


def write_result(out: Path, content: bytes, **changes):
    folder = out / "complete" / "pdfs"
    folder.mkdir(parents=True)
    path = folder / "paper.pdf"
    path.write_bytes(content)
    entry = {
        "doi": "10.1109/example.1",
        "status": "success",
        "verified_match": True,
        "pdf_path": str(path),
    }
    entry.update(changes)
    (out / "complete" / "manifest.json").write_text(json.dumps([entry]), encoding="utf-8")


@pytest.mark.parametrize(
    "change", [{"doi": "10.1109/wrong.1"}, {"verified_match": False}, {"status": "unverified"}]
)
def test_rejects_wrong_or_unverified_paper(tmp_path: Path, change):
    write_result(tmp_path, PDF, **change)
    assert InstSciFullText({})._pdf_bytes(tmp_path, "10.1109/example.1") is None


def test_missing_institution_waits_without_starting_process():
    with pytest.raises(WaitingForWork, match="institution"):
        InstSciFullText({}).fetch(request(Alias("doi", "10.1109/example.1")))


def test_missing_manifest_is_not_accepted(tmp_path: Path):
    with pytest.raises(SchemaChanged, match="manifest"):
        InstSciFullText({})._pdf_bytes(tmp_path, "10.1109/example.1")


def test_manifest_cannot_select_file_outside_run(tmp_path: Path):
    write_result(tmp_path, PDF, pdf_path=str(tmp_path / "other.pdf"))
    with pytest.raises(SchemaChanged, match="路径"):
        InstSciFullText({})._pdf_bytes(tmp_path, "10.1109/example.1")


@pytest.mark.parametrize("with_pdf", [False, True])
def test_authentication_exit_waits_or_adopts_verified_pdf(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, with_pdf: bool
):
    monkeypatch.setattr(
        "litgleaner.adapters.fulltext.instsci.shutil.which", lambda _: "/bin/instsci"
    )

    def run(args, **kwargs):
        if with_pdf:
            write_result(Path(args[args.index("--output") + 1]), PDF)
        return subprocess.CompletedProcess(args, 2)

    monkeypatch.setattr("litgleaner.adapters.fulltext.instsci.subprocess.run", run)
    provider = InstSciFullText({"institution": "Example University", "runs_dir": str(tmp_path)})
    if with_pdf:
        found = provider.fetch(request(Alias("doi", "10.1109/example.1")))
        assert found is not None and found.content == PDF
    else:
        with pytest.raises(WaitingForWork, match="认证"):
            provider.fetch(request(Alias("doi", "10.1109/example.1")))

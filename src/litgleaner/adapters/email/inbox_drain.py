import email
import imaplib
import re
from collections.abc import Callable
from email.message import Message
from email.policy import default
from pathlib import Path
from typing import Any

from litgleaner.domain.identity import normalize_arxiv_id, normalize_doi

_IDENTIFIERS = re.compile(
    r"10\.\d{4,9}/[^\s<>\"\]]+|(?<!\w)(?:https?://arxiv\.org/(?:abs|pdf)/|arxiv:)?"
    r"(?:\d{2}(?:0[1-9]|1[0-2])\.\d{4,5}(?:v\d+)?|[a-z-]+/\d{7}(?:v\d+)?)",
    re.I,
)


def _text(message: Message) -> str:
    parts = [str(message.get("Subject", ""))]
    for part in message.walk():
        if part.get_content_type() not in {"text/plain", "text/html"}:
            continue
        payload = part.get_payload(decode=True)
        if isinstance(payload, bytes):
            try:
                parts.append(
                    payload.decode(part.get_content_charset() or "utf-8", errors="replace")
                )
            except LookupError:
                parts.append(payload.decode("utf-8", errors="replace"))
    return "\n".join(parts)


def enqueue_message(content: bytes, enqueue_fn: Callable[[str], object]) -> int:
    message = email.message_from_bytes(content, policy=default)
    identifiers: set[str] = set()
    for match in _IDENTIFIERS.finditer(_text(message)):
        value = match.group().rstrip(".,;)")
        identifier = normalize_doi(value) or normalize_arxiv_id(value)
        if identifier:
            identifiers.add(identifier)
    for identifier in sorted(identifiers):
        enqueue_fn(identifier)
    return len(identifiers)


def drain_eml_dir(directory: Path, enqueue_fn: Callable[[str], object]) -> int:
    count = 0
    for path in sorted(directory.glob("*.eml")):
        if path.is_symlink() or not path.is_file():
            continue
        count += enqueue_message(path.read_bytes(), enqueue_fn)
        path.rename(path.with_suffix(".eml.done"))
    return count


class EmailInboxDrain:
    def __init__(
        self,
        enqueue_fn: Callable[[str], object],
        *,
        client_factory: Callable[..., Any] = imaplib.IMAP4_SSL,
    ) -> None:
        self._enqueue = enqueue_fn
        self._factory = client_factory

    def drain_directory(self, directory: Path) -> int:
        return drain_eml_dir(directory, self._enqueue)

    def drain_imap(self, host: str, username: str, secret: str, mailbox: str = "INBOX") -> int:
        client = self._factory(host)
        try:
            client.login(username, secret)
            if client.select(mailbox)[0] != "OK":
                raise RuntimeError("无法打开邮件文件夹")
            status, data = client.uid("search", None, "UNSEEN")
            if status != "OK":
                raise RuntimeError("无法列出邮件")
            return sum(self._drain_uid(client, uid) for uid in data[0].split())
        finally:
            client.logout()

    def _drain_uid(self, client: Any, uid: bytes) -> int:
        status, data = client.uid("fetch", uid, "(BODY.PEEK[])")
        if status != "OK":
            raise RuntimeError("无法读取邮件")
        count = 0
        fetched = False
        for part in data:
            if isinstance(part, tuple) and isinstance(part[1], bytes):
                fetched = True
                count += enqueue_message(part[1], self._enqueue)
        if not fetched:
            raise RuntimeError("邮件响应没有正文，未标记已读")
        if client.uid("store", uid, "+FLAGS", "(\\Seen)")[0] != "OK":
            raise RuntimeError("邮件已入队，但无法标记已读")
        return count

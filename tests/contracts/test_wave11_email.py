import smtplib
from email import message_from_bytes

import pytest

from litgleaner.adapters.email.inbox_drain import EmailInboxDrain, drain_eml_dir
from litgleaner.adapters.email.smtp import EmailPublisher
from litgleaner.domain.errors import PermanentError, TransientError
from litgleaner.ports.publisher import Rendered

OPTIONS = {"host": "smtp.invalid", "sender": "from@example.org", "recipients": ["to@example.org"]}


class SMTP:
    def __init__(self):
        self.sent = []
        self.tls = False
        self.closed = False
        self.failure = None
        self.auth_failure = False

    def starttls(self, **kwargs):
        self.tls = True

    def login(self, username, secret):
        if self.auth_failure:
            raise smtplib.SMTPAuthenticationError(535, b"denied")

    def sendmail(self, sender, recipients, content):
        self.sent.append((sender, recipients, content))
        if self.failure:
            raise self.failure
        return {}

    def close(self):
        self.closed = True


def test_message_tls_and_receipt():
    client = SMTP()
    publisher = EmailPublisher(OPTIONS, smtp_factory=lambda *args, **kwargs: client)
    receipt = publisher.publish(Rendered("Paper digest", "Only the digest"))
    assert receipt.external_id.startswith("<")
    assert client.tls and client.closed
    message = message_from_bytes(client.sent[0][2])
    assert message["Subject"] == "Paper digest"
    assert b"Only the digest" in client.sent[0][2]


def test_only_connection_failure_is_retryable():
    def unavailable(*args, **kwargs):
        raise OSError("connection refused")

    publisher = EmailPublisher(OPTIONS, smtp_factory=unavailable)
    with pytest.raises(TransientError):
        publisher.publish(Rendered("title", "body"))
    client = SMTP()
    client.failure = OSError("connection lost after DATA")
    publisher = EmailPublisher(OPTIONS, smtp_factory=lambda *args, **kwargs: client)
    with pytest.raises(OSError):
        publisher.publish(Rendered("title", "body"))
    assert len(client.sent) == 1 and client.closed


def test_authentication_is_permanent_and_bad_config_is_rejected():
    client = SMTP()
    client.auth_failure = True
    publisher = EmailPublisher(
        {**OPTIONS, "username": "user"},
        secret="offline-credential",
        smtp_factory=lambda *args, **kwargs: client,
    )
    with pytest.raises(PermanentError):
        publisher.publish(Rendered("title", "body"))
    assert not client.sent and client.closed
    for invalid in (
        {"recipients": "to@example.org"},
        {"port": 0},
        {"use_tls": "yes"},
        {"sender": "a\nb"},
    ):
        with pytest.raises(PermanentError):
            EmailPublisher({**OPTIONS, **invalid})


def test_eml_drain_only_marks_after_enqueued(tmp_path):
    path = tmp_path / "alert.eml"
    path.write_bytes(
        b"Subject: paper\nContent-Type: text/plain\n\nhttps://doi.org/10.1000/abc and https://arxiv.org/abs/2401.12345\n"
    )
    found = []
    assert drain_eml_dir(tmp_path, found.append) == 2
    assert sorted(found) == ["10.1000/abc", "2401.12345"]
    assert drain_eml_dir(tmp_path, found.append) == 0


def test_bare_preprint_and_failed_enqueue_do_not_lose_mail(tmp_path):
    path = tmp_path / "alert.eml"
    path.write_bytes(b"Subject: 2401.12345\n\n10.1000/new")

    def unavailable(identifier):
        raise RuntimeError("inbox unavailable")

    with pytest.raises(RuntimeError):
        drain_eml_dir(tmp_path, unavailable)
    assert path.is_file()
    found = []
    assert drain_eml_dir(tmp_path, found.append) == 2
    assert "2401.12345" in found


def test_imap_peek_acknowledges_after_enqueue():
    calls, found = [], []

    class IMAP:
        def login(self, *args):
            pass

        def select(self, mailbox):
            return "OK", []

        def uid(self, *args):
            calls.append(args)
            if args[0] == "search":
                return "OK", [b"42"]
            if args[0] == "fetch":
                return "OK", [(b"42", b"Subject: doi\n\n10.1000/test")]
            assert found == ["10.1000/test"]
            return "OK", []

        def logout(self):
            pass

    drain = EmailInboxDrain(found.append, client_factory=lambda host: IMAP())
    assert drain.drain_imap("imap.invalid", "user", "offline-credential") == 1
    assert calls[1][2] == "(BODY.PEEK[])"

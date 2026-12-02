import smtplib
from email import message_from_bytes

import pytest

from litgleaner.adapters.email.smtp import EmailPublisher
from litgleaner.bootstrap import PUBLISHERS
from litgleaner.bootstrap_args import BuildArgs
from litgleaner.domain.errors import ConfigError, PermanentError, TransientError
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


@pytest.mark.parametrize("plaintext", [False, True])
def test_adapter_cannot_obtain_password_from_environment_or_options(monkeypatch, plaintext):
    monkeypatch.setenv("SMTP_PASSWORD", "environment-password")
    options = {**OPTIONS, "username": "user"}
    if plaintext:
        monkeypatch.delenv("SMTP_PASSWORD")
        options["secret"] = "plaintext-password"
    with pytest.raises(PermanentError, match="缺少密码"):
        EmailPublisher(options)


def test_email_assembly_looks_up_the_named_declared_secret(tmp_path, monkeypatch):
    client = SMTP()
    logins = []
    monkeypatch.setattr(client, "login", lambda *credentials: logins.append(credentials))
    monkeypatch.setattr(smtplib, "SMTP", lambda *args, **kwargs: client)

    class Secrets:
        def get(self, name):
            assert name == "MAIL_PASSWORD"
            return "secret-store-password"

    options = {**OPTIONS, "username": "user", "secret_env": "MAIL_PASSWORD"}
    args = BuildArgs("mail", options, tmp_path, {"OTHER": ""}, secrets=Secrets())
    with pytest.raises(ConfigError, match=r"credentials_env.*MAIL_PASSWORD"):
        PUBLISHERS["email"](args)
    args.credentials["MAIL_PASSWORD"] = ""
    PUBLISHERS["email"](args).publish(Rendered("title", "body"))
    assert logins == [("user", "secret-store-password")]

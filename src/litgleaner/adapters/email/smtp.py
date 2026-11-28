import os
import smtplib
import ssl
from collections.abc import Callable, Mapping
from email.message import EmailMessage
from email.utils import make_msgid
from typing import Any

from litgleaner.domain.errors import PermanentError, TransientError
from litgleaner.ports.publisher import Receipt, Rendered


class EmailPublisher:
    name = "email"

    def __init__(
        self,
        options: Mapping[str, Any],
        *,
        secret: str | None = None,
        smtp_factory: Callable[..., Any] | None = None,
    ) -> None:
        self._host = str(options.get("host", "")).strip()
        self._sender = str(options.get("sender", "")).strip()
        recipients = options.get("recipients", [])
        self._tls = str(options.get("use_tls", "starttls"))
        self._username = str(options.get("username", ""))
        env = str(options.get("secret_env", "SMTP_PASSWORD"))
        self._secret = secret or os.environ.get(env) or str(options.get("secret", ""))
        try:
            self._port = int(options.get("port", 587))
            self._timeout = float(options.get("timeout", 30))
        except (ValueError, TypeError) as error:
            raise PermanentError("邮件端口或超时配置无效") from error
        if (
            not self._host
            or not self._sender
            or self._tls not in {"starttls", "ssl", "none"}
            or not isinstance(recipients, list)
            or not recipients
            or any(not isinstance(item, str) or not item.strip() for item in recipients)
            or not 1 <= self._port <= 65535
            or self._timeout <= 0
        ):
            raise PermanentError("邮件配置无效")
        self._recipients: list[str] = recipients
        if any("\r" in item or "\n" in item for item in [self._sender, *recipients]):
            raise PermanentError("邮件地址不能含换行")
        if self._username and not self._secret:
            raise PermanentError("邮件认证缺少密码")
        self._factory = smtp_factory or (smtplib.SMTP_SSL if self._tls == "ssl" else smtplib.SMTP)

    def _connect(self) -> Any:
        client = None
        try:
            client = self._factory(self._host, self._port, timeout=self._timeout)
            if self._tls == "starttls":
                client.starttls(context=ssl.create_default_context())
            if self._username:
                client.login(self._username, self._secret)
            return client
        except (smtplib.SMTPAuthenticationError, smtplib.SMTPNotSupportedError) as error:
            if client is not None:
                client.close()
            raise PermanentError("邮件认证失败") from error
        except (OSError, smtplib.SMTPException) as error:
            if client is not None:
                client.close()
            raise TransientError("邮件连接失败，尚未发送") from error

    def publish(self, rendered: Rendered) -> Receipt:
        message = EmailMessage()
        try:
            message["Subject"] = rendered.title
            message["From"] = self._sender
            message["To"] = ", ".join(self._recipients)
            message["Message-ID"] = make_msgid()
        except ValueError as error:
            raise PermanentError("邮件标题或地址无效") from error
        message.set_content(rendered.body)
        content = message.as_bytes()
        client = self._connect()
        try:
            refused = client.sendmail(self._sender, self._recipients, content)
            if refused:
                raise RuntimeError("邮件部分收件人被拒绝，须人工确认已送达名单")
        finally:
            client.close()
        return Receipt(str(message["Message-ID"]))

import base64
import hashlib
import hmac
import logging
import uuid
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core.config import get_settings

logger = logging.getLogger("msme.email")


@dataclass(frozen=True)
class ProviderResult:
    message_id: str


class EmailSendError(RuntimeError):
    def __init__(self, status_code: int, message: str | None = None) -> None:
        self.status_code = status_code
        super().__init__(message or f"Email provider returned HTTP {status_code}")


class EmailProvider(Protocol):
    def send(
        self,
        *,
        to: str,
        subject: str,
        text: str,
        html: str,
        reply_to: str | None = None,
        headers: dict[str, str] | None = None,
        from_display_name: str | None = None,
    ) -> ProviderResult: ...


class ConsoleEmailProvider:
    """Development email provider that writes to application logs (never to disk)."""

    def send(
        self,
        *,
        to: str,
        subject: str,
        text: str,
        html: str,
        reply_to: str | None = None,
        headers: dict[str, str] | None = None,
        from_display_name: str | None = None,
    ) -> ProviderResult:
        msg_id = f"console-{uuid.uuid4()}"
        logger.info(
            "CONSOLE EMAIL [%s] from=%s to=%s reply_to=%s subject=%s\n%s",
            msg_id,
            from_display_name or "",
            to,
            reply_to or "",
            subject,
            text,
        )
        return ProviderResult(message_id=msg_id)


class ResendEmailProvider:
    """HTTP email provider using Resend API (no SMTP)."""

    def __init__(
        self,
        api_key: str,
        from_email: str,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self._from_email = from_email
        self._transport = transport

    def send(
        self,
        *,
        to: str,
        subject: str,
        text: str,
        html: str,
        reply_to: str | None = None,
        headers: dict[str, str] | None = None,
        from_display_name: str | None = None,
    ) -> ProviderResult:
        from_hdr = (
            f"{from_display_name} <{self._from_email}>"
            if from_display_name
            else self._from_email
        )
        body: dict[str, object] = {
            "from": from_hdr,
            "to": [to],
            "subject": subject,
            "text": text,
            "html": html,
        }
        if reply_to:
            body["reply_to"] = reply_to
        if headers:
            body["headers"] = headers

        client_kwargs: dict[str, object] = {"timeout": 10.0}
        if self._transport is not None:
            client_kwargs["transport"] = self._transport

        with httpx.Client(**client_kwargs) as client:  # type: ignore[arg-type]
            resp = client.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
                json=body,
            )

        if resp.status_code < 200 or resp.status_code >= 300:
            raise EmailSendError(resp.status_code)

        data = resp.json()
        return ProviderResult(message_id=str(data.get("id", "")))


def is_console_email_blocked_in_production() -> bool:
    settings = get_settings()
    return (
        settings.APP_ENV.strip().lower() == "production"
        and settings.EMAIL_PROVIDER.strip().lower() == "console"
    )


def validate_email_config() -> None:
    if is_console_email_blocked_in_production():
        logger.warning(
            "APP_ENV=production is running with EMAIL_PROVIDER=console; emails will only be logged."
        )


def get_email_provider() -> EmailProvider:
    settings = get_settings()
    provider_name = settings.EMAIL_PROVIDER.strip().lower()
    if provider_name == "resend":
        if not settings.RESEND_API_KEY:
            raise RuntimeError("RESEND_API_KEY is required when EMAIL_PROVIDER=resend")
        return ResendEmailProvider(
            api_key=settings.RESEND_API_KEY,
            from_email=settings.EMAIL_FROM,
        )
    return ConsoleEmailProvider()


def make_unsubscribe_token(buyer_id: uuid.UUID) -> str:
    settings = get_settings()
    if not settings.JWT_SECRET:
        raise RuntimeError("JWT_SECRET is required to sign unsubscribe tokens")
    bid_str = str(buyer_id)
    sig = hmac.new(
        settings.JWT_SECRET.encode("utf-8"),
        f"unsub:{bid_str}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    raw = f"{bid_str}|{sig}".encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def verify_unsubscribe_token(token: str) -> uuid.UUID | None:
    settings = get_settings()
    if not settings.JWT_SECRET:
        return None
    try:
        padded = token + "=" * (-len(token) % 4)
        decoded = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
        bid_str, sig = decoded.split("|", 1)
        expected = hmac.new(
            settings.JWT_SECRET.encode("utf-8"),
            f"unsub:{bid_str}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        return uuid.UUID(bid_str)
    except (ValueError, UnicodeDecodeError):
        return None

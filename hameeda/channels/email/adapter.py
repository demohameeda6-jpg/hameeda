import base64
import logging
import uuid
from email.mime.text import MIMEText
from email.utils import formataddr, make_msgid

from ..base import ChannelAdapter, SendResult
from .headers import LOOP_HEADER

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)


class EmailAdapter(ChannelAdapter):
    name = "email"
    rate_per_sec = 1.0
    burst = 5
    max_text = 20000

    def account_for(self, outbound):
        from app.models import EmailChannel
        return EmailChannel.objects.filter(pk=int(outbound.account_ref), active=True).first()

    def build_mime(self, channel, outbound):
        p = outbound.payload or {}
        msg = MIMEText(p.get("text", ""), "plain", "utf-8")
        msg["To"] = outbound.recipient
        msg["From"] = formataddr((p.get("from_name") or "", channel.email)) if p.get("from_name") else channel.email
        msg["Subject"] = p.get("subject") or "Re: your enquiry"
        domain = channel.email.split("@")[-1] if "@" in channel.email else "hameeda.local"
        msg["Message-ID"] = make_msgid(idstring=uuid.uuid4().hex[:12], domain=domain)
        if p.get("in_reply_to"):
            msg["In-Reply-To"] = p["in_reply_to"]
            refs = (p.get("references") or "").strip()
            msg["References"] = f"{refs} {p['in_reply_to']}".strip() if p["in_reply_to"] not in refs else refs
        msg["Auto-Submitted"] = "auto-replied" if outbound.origin == "ai" else "auto-generated" if outbound.origin == "followup" else "no"
        msg[LOOP_HEADER] = str(outbound.uuid)
        msg["X-Auto-Response-Suppress"] = "All"
        return msg

    def send(self, outbound) -> SendResult:
        channel = self.account_for(outbound)
        if channel is None:
            return SendResult(False, error="Email channel disconnected", retryable=False, permanent=True)
        msg = self.build_mime(channel, outbound)
        if channel.provider == "gmail_api":
            from app.utils_gmail_fetch import GmailAuthError, get_gmail_service
            try:
                svc = get_gmail_service(channel)
                body = {"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()}
                if (outbound.payload or {}).get("thread_id"):
                    body["threadId"] = outbound.payload["thread_id"]
                sent = svc.users().messages().send(userId="me", body=body).execute()
                return SendResult(True, external_id=sent.get("id", ""))
            except GmailAuthError as exc:
                return SendResult(False, error=str(exc), retryable=False, permanent=True, error_code="auth")
            except Exception as exc:
                _log.debug("suppressed %s", "error", exc_info=True)
                status = getattr(getattr(exc, "resp", None), "status", 0) or 0
                return SendResult(False, error=str(exc)[:300], error_code=str(status), retryable=status in (0, 429) or status >= 500,
                                  permanent=status in (400, 403, 404))
        import smtplib
        import ssl
        try:
            ctx = ssl.create_default_context()
            with smtplib.SMTP_SSL(channel.smtp_host, channel.smtp_port, context=ctx, timeout=20) as s:
                s.login(channel.email, channel.app_password)
                s.sendmail(channel.email, [outbound.recipient], msg.as_string())
            return SendResult(True, external_id=msg["Message-ID"])
        except smtplib.SMTPAuthenticationError as exc:
            return SendResult(False, error=str(exc)[:300], retryable=False, permanent=True, error_code="auth")
        except (smtplib.SMTPException, OSError) as exc:
            return SendResult(False, error=str(exc)[:300], retryable=True)


adapter = EmailAdapter()

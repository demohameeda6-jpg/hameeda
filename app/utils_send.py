import logging
import smtplib
import ssl
from email.mime.text import MIMEText

logger = logging.getLogger(__name__)


def send_email(channel, to_email, subject, body):
    msg = MIMEText(body, "plain", "utf-8")
    msg["From"] = channel.email
    msg["To"] = to_email
    msg["Subject"] = subject

    ctx = ssl.create_default_context()
    if channel.smtp_port == 465:
        server = smtplib.SMTP_SSL(channel.smtp_host, channel.smtp_port, timeout=20, context=ctx)
    else:
        server = smtplib.SMTP(channel.smtp_host, channel.smtp_port, timeout=20)
        server.ehlo()
        server.starttls(context=ctx)
        server.ehlo()
    try:
        server.login(channel.email, channel.app_password)
        server.sendmail(channel.email, to_email, msg.as_string())
    finally:
        server.quit()
    logger.info("SMTP sent to %s via %s", to_email, channel.email)


def send_channel_email(channel, to_email, subject, body, message_id=None, thread_id=None):
    if channel.provider == "gmail_api":
        from .utils_gmail_fetch import send_gmail_api
        return send_gmail_api(channel, to_email, subject, body, message_id=message_id, thread_id=thread_id)
    return send_email(channel, to_email, subject, body)

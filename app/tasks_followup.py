import logging

from celery import shared_task

from .followups import run_due_followups
from .locks import task_lock

logger = logging.getLogger(__name__)


@shared_task(name="app.tasks_followup.send_scheduled_followups")
def send_scheduled_followups():
    with task_lock("followups", timeout=300) as got:
        if not got:
            return "busy"
        sent, failed, skipped = run_due_followups()
    if sent or failed or skipped:
        logger.info("Follow-ups: sent=%d failed=%d skipped=%d", sent, failed, skipped)
    return f"sent={sent} failed={failed} skipped={skipped}"


@shared_task(bind=True, autoretry_for=(Exception,), retry_kwargs={"max_retries": 3, "countdown": 10})
def send_otp_email(self, email, otp, subject):
    from django.core.mail import send_mail
    send_mail(subject, f"Your OTP is {otp}", None, [email], fail_silently=False)

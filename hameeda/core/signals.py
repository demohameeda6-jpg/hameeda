import logging

from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.db.models.signals import post_save
from django.dispatch import receiver

logger = logging.getLogger(__name__)


@receiver(post_save, sender=get_user_model())
def _org_for_new_user(sender, instance, created, **kwargs):
    if not created:
        return
    try:
        from .tenancy import personal_org
        personal_org(instance)
    except Exception:
        logger.exception("could not create organization for user %s", instance.pk)


@receiver(user_logged_in)
def _audit_login(sender, request, user, **kwargs):
    from .audit import record
    from .tenancy import org_for_user
    record("auth.login", org=org_for_user(user), actor=user, request=request)


@receiver(user_login_failed)
def _audit_login_failed(sender, credentials, request=None, **kwargs):
    from .audit import record
    record("auth.login_failed", request=request, actor_kind="anonymous",
           username=str((credentials or {}).get("username", ""))[:120])

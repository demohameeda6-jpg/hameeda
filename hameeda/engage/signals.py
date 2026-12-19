import logging

from django.db import transaction
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

logger = logging.getLogger(__name__)


def _connect():
    from app.models import Property

    @receiver(pre_save, sender=Property, weak=False, dispatch_uid="heng_prev_status")
    def _remember(sender, instance, **kwargs):
        if instance.pk:
            instance._prev_status = Property.objects.filter(pk=instance.pk).values_list("status", flat=True).first()
        else:
            instance._prev_status = None

    @receiver(post_save, sender=Property, weak=False, dispatch_uid="heng_listing_alerts")
    def _alerts(sender, instance, created, **kwargs):
        became_available = instance.status == "available" and (created or getattr(instance, "_prev_status", None) not in (None, "available"))
        if not became_available or not instance.owner_id:
            return

        def go():
            try:
                from .tasks import listing_alerts
                listing_alerts.apply_async(args=[instance.pk], countdown=300)
            except Exception:
                logger.warning("listing alert task not queued for %s", instance.pk, exc_info=True)
        transaction.on_commit(go)


_connect()

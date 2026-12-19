import logging

from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

_log = logging.getLogger(__name__)

logger = logging.getLogger(__name__)


def _connect():
    from app.models import Property, ReplyCorrection

    @receiver(post_save, sender=Property, weak=False, dispatch_uid="hai_index_property")
    def _index_on_save(sender, instance, **kwargs):
        if not instance.owner_id:
            return

        def go():
            try:
                from .tasks import index_listing_photos, index_property
                index_property.delay(instance.pk)
                index_listing_photos.delay(instance.pk)
            except Exception:
                logger.warning("index task not queued for property %s", instance.pk, exc_info=True)
        transaction.on_commit(go)

    @receiver(post_delete, sender=Property, weak=False, dispatch_uid="hai_unindex_property")
    def _unindex(sender, instance, **kwargs):
        from .rag.indexer import remove
        try:
            remove(instance.pk, instance.owner_id)
        except Exception:
            _log.debug("suppressed %s", "error", exc_info=True)
            pass

    @receiver(post_save, sender=ReplyCorrection, weak=False, dispatch_uid="hai_correction_example")
    def _learn_from_correction(sender, instance, created, **kwargs):
        if not created:
            return
        from .models import TrainingExample
        try:
            TrainingExample.objects.create(kind="reply", text=instance.original_text[:2000], label="rejected",
                                           features={"corrected": instance.corrected_text[:2000], "rule": instance.rule[:500]},
                                           source="correction", conversation_id=instance.conversation_id)
        except Exception:
            logger.debug("correction example not stored", exc_info=True)


_connect()

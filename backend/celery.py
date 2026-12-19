import os

from celery import Celery
from celery.signals import task_prerun, worker_process_init

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")

app = Celery("backend")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
app.autodiscover_tasks(["hameeda.ai", "hameeda.channels", "hameeda.engage"])


@worker_process_init.connect
def _reset_connections(**kwargs):
    from hameeda.core.redis_client import reset_clients
    reset_clients()


@task_prerun.connect
def _request_id(task_id=None, task=None, **kwargs):
    from hameeda.core.observability import set_request_id
    set_request_id(f"task-{task_id}")

from celery import Celery

from app.core.config import get_settings

settings = get_settings()
celery = Celery("clipforge", broker=settings.redis_url, backend=settings.redis_url, include=["app.workers.tasks"])
celery.conf.update(task_acks_late=True, worker_prefetch_multiplier=1, task_track_started=True, task_routes={"app.workers.tasks.render_video": {"queue": "render"}, "app.workers.tasks.rerender_clip_task": {"queue": "render"}}, task_serializer="json", result_serializer="json", accept_content=["json"])

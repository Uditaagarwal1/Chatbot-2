from dotenv import load_dotenv
from celery import Celery

from .config import load_settings


load_dotenv()
settings = load_settings()

celery_app = Celery(
    "chatbot",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["chatbot.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    task_track_started=True,
    task_time_limit=settings.celery_task_timeout_sec,
    worker_prefetch_multiplier=1,
)

import os
from dataclasses import dataclass
from pathlib import Path


def _as_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    base_dir: Path
    static_dir: Path
    index_dir: Path
    llm_provider: str
    max_active_users: int
    max_queue_size: int
    queue_wait_timeout_sec: int
    rate_limit_rpm: int
    rate_limit_window_sec: int
    redis_url: str
    embed_model: str
    top_k: int
    ollama_base_url: str
    ollama_model: str
    celery_broker_url: str
    celery_result_backend: str
    celery_task_timeout_sec: int
    celery_worker_concurrency: int
    celery_worker_pool: str
    celery_worker_loglevel: str
    port: int



def load_settings() -> Settings:
    base_dir = Path(os.getenv("APP_BASE_DIR", Path(__file__).resolve().parents[2]))
    return Settings(
        base_dir=base_dir,
        static_dir=Path(os.getenv("STATIC_DIR", base_dir / "static")),
        index_dir=Path(os.getenv("INDEX_DIR", base_dir / "index")),
        llm_provider=os.getenv("LLM_PROVIDER", "groq").strip().lower(),
        max_active_users=_as_int("MAX_ACTIVE_USERS", 99),
        max_queue_size=_as_int("MAX_QUEUE_SIZE", 200),
        queue_wait_timeout_sec=_as_int("QUEUE_WAIT_TIMEOUT_SEC", 30),
        rate_limit_rpm=_as_int("RATE_LIMIT_RPM", 30),
        rate_limit_window_sec=_as_int("RATE_LIMIT_WINDOW_SEC", 60),
        redis_url=os.getenv("REDIS_URL", "redis://localhost:6379/0"),
        embed_model=os.getenv("EMBED_MODEL", "all-MiniLM-L6-v2"),
        top_k=_as_int("TOP_K", 8),
        ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
        ollama_model=os.getenv("OLLAMA_MODEL", "llama3.1:latest"),
        celery_broker_url=os.getenv("CELERY_BROKER_URL") or os.getenv("REDIS_URL", "redis://localhost:6379/0"),
        celery_result_backend=os.getenv("CELERY_RESULT_BACKEND") or os.getenv("REDIS_URL", "redis://localhost:6379/0"),
        celery_task_timeout_sec=_as_int("CELERY_TASK_TIMEOUT_SEC", 600),
        celery_worker_concurrency=_as_int("CELERY_WORKER_CONCURRENCY", 2),
        celery_worker_pool=os.getenv("CELERY_WORKER_POOL", "solo").strip().lower(),
        celery_worker_loglevel=os.getenv("CELERY_WORKER_LOGLEVEL", "info").strip().lower(),
        port=_as_int("PORT", 5000),
    )

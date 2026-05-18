from dotenv import load_dotenv

from .celery_app import celery_app
from .config import load_settings


def main() -> None:
    load_dotenv()
    settings = load_settings()
    argv = [
        "worker",
        f"--loglevel={settings.celery_worker_loglevel}",
        f"--concurrency={settings.celery_worker_concurrency}",
        f"--pool={settings.celery_worker_pool}",
    ]
    celery_app.worker_main(argv)


if __name__ == "__main__":
    main()

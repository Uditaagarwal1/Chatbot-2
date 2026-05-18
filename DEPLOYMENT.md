# Deployment and Scaling Guide (No Docker)

This build includes:
- Redis-backed global rate limiting
- Redis-backed global capacity counters (active + queued)
- User-friendly overload messages for `429` and `503`

## 1) Server setup

Install required packages:

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip redis-server nginx
```

Clone and prepare app:

```bash
cd /opt
sudo git clone <your-repo-url> chatbot
cd chatbot
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

## 2) Configure environment

Edit `.env` and set values you need:
- `LLM_PROVIDER=ollama` (or `groq` / `gemini`)
- `REDIS_URL=redis://localhost:6379/0`
- `INDEX_DIR=index`
- `STATIC_DIR=static`

If using Ollama on same server:
- `OLLAMA_BASE_URL=http://localhost:11434`
- `OLLAMA_MODEL=llama3`

## 3) Build the retrieval index

```bash
python scripts/ingest.py --html data/climate_academy.html --out index
```

## 4) Run with systemd (recommended)

```bash
sudo cp deploy/chatbot.service /etc/systemd/system/chatbot.service
sudo cp deploy/chatbot-celery.service /etc/systemd/system/chatbot-celery.service
sudo systemctl daemon-reload
sudo systemctl enable redis-server chatbot chatbot-celery
sudo systemctl start redis-server chatbot chatbot-celery
sudo systemctl status chatbot
sudo systemctl status chatbot-celery
```

## 5) Run Nginx reverse proxy

```bash
sudo cp nginx.conf /etc/nginx/nginx.conf
sudo nginx -t
sudo systemctl restart nginx
```

## 6) Endpoints

- `GET /health` includes Redis status.
- `GET /capacity` shows active/queue counts and limits.
- `POST /chat` streams SSE with admission + rate limiting.
- `POST /chat/jobs` queues a Celery chat job.
- `GET /chat/jobs/<job_id>` returns queued job status/result.

Run a Celery worker when using queued jobs:

```bash
PYTHONPATH=src python -m chatbot.celery_worker
```

## 7) Tuning suggestions

- Start with `MAX_ACTIVE_USERS=99` and `MAX_QUEUE_SIZE=200`.
- If responses are slow, reduce `MAX_ACTIVE_USERS`.
- If queue timeouts happen often, increase `QUEUE_WAIT_TIMEOUT_SEC` to `45`.
- For internal users, set `RATE_LIMIT_RPM` between `30` and `120`.

## 8) Load testing

```bash
python load_test.py --url http://localhost/chat --users 120 --message "What is climate change?"
```

Expected behavior:
- `200`: successful streaming replies
- `503`: capacity/queue protection triggered
- `429`: per-IP throttle triggered

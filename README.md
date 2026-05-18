# Climate Academy Chatbot (Server Deployment)

## Project layout

- `src/chatbot/`
- `src/chatbot/server.py` Flask app factory and routes
- `src/chatbot/config.py` centralized environment settings
- `src/chatbot/capacity.py` Redis rate-limit and queue controls
- `src/chatbot/llm.py` provider adapters (Groq/Gemini/Ollama)
- `src/chatbot/rag.py` retrieval and prompt assembly
- `scripts/ingest.py` index build script
- `wsgi.py` Gunicorn entrypoint
- `deploy/gunicorn.conf.py` Gunicorn production config
- `deploy/chatbot.service` systemd service template
- `deploy/chatbot-celery.service` optional Celery worker systemd template

## Quick run (without Docker)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python scripts/ingest.py --html data/climate_academy.html --out index
gunicorn wsgi:app -c deploy/gunicorn.conf.py
```

Optional async worker for queued chat jobs:

```bash
PYTHONPATH=src python -m chatbot.celery_worker
```

## Production (Linux server)

1. Install runtime packages:

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip redis-server nginx
```

2. Prepare app:

```bash
cd /opt
sudo git clone <your-repo-url> chatbot
cd chatbot
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python scripts/ingest.py --html data/climate_academy.html --out index
```

3. Enable Redis:

```bash
sudo systemctl enable redis-server
sudo systemctl start redis-server
```

4. Install systemd service:

```bash
sudo cp deploy/chatbot.service /etc/systemd/system/chatbot.service
sudo cp deploy/chatbot-celery.service /etc/systemd/system/chatbot-celery.service
sudo systemctl daemon-reload
sudo systemctl enable chatbot
sudo systemctl start chatbot
sudo systemctl enable chatbot-celery
sudo systemctl start chatbot-celery
sudo systemctl status chatbot
sudo systemctl status chatbot-celery
```

5. Install Nginx config:

```bash
sudo cp nginx.conf /etc/nginx/nginx.conf
sudo nginx -t
sudo systemctl restart nginx
```

6. Open your server URL on port 80.

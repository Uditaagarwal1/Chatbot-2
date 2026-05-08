# Deployment and Scaling Guide

This build now includes:
- Redis-backed global rate limiting
- Redis-backed global capacity counters (active + queued)
- User-friendly overload messages in frontend for `429` and `503`

## 1) Local Setup (Ollama + Redis)

1. Start Ollama and pull model:

```powershell
ollama pull llama3
ollama serve
```

2. Start Redis (local):

```powershell
docker run -d --name chatbot-redis -p 6379:6379 redis:7-alpine
```

3. Install dependencies and run backend:

```powershell
pip install -r requirements.txt
$env:LLM_PROVIDER="ollama"
$env:OLLAMA_BASE_URL="http://localhost:11434"
$env:OLLAMA_MODEL="llama3"
$env:REDIS_URL="redis://localhost:6379/0"
$env:MAX_ACTIVE_USERS="99"
$env:MAX_QUEUE_SIZE="200"
$env:QUEUE_WAIT_TIMEOUT_SEC="30"
$env:RATE_LIMIT_RPM="30"

gunicorn app:app -w 4 -k gevent --bind 0.0.0.0:5000
```

4. Open:
- [http://localhost:5000](http://localhost:5000)

## 2) Over-Capacity Behavior

- Active users `< MAX_ACTIVE_USERS`: request starts immediately.
- Otherwise enters queue until capacity is free.
- Queue full: `503` + `server_busy`.
- Queue wait timeout: `503` + `queue_timeout`.
- Per-IP rate exceeded: `429` + `rate_limited`.

Frontend now maps these to clear user messages.

## 3) Organization Server (Recommended)

Use Nginx in front of Gunicorn + Redis for shared limits.

- Nginx sample config: [nginx.conf](D:\Chatbot-2\nginx.conf)
- Compose stack sample: [docker-compose.yml](D:\Chatbot-2\docker-compose.yml)
- App container file: [Dockerfile](D:\Chatbot-2\Dockerfile)

## 4) API Endpoints

- `GET /health` -> includes Redis status.
- `GET /capacity` -> shows active/queue counts and configured limits.
- `POST /chat` -> SSE stream, with controlled admission and rate limiting.

## 5) Tuning Suggestions

- Start with `MAX_ACTIVE_USERS=99` and `MAX_QUEUE_SIZE=200`.
- If responses are slow, reduce `MAX_ACTIVE_USERS` to protect latency.
- If users get frequent queue timeouts, increase `QUEUE_WAIT_TIMEOUT_SEC` to `45`.
- For internal users, set `RATE_LIMIT_RPM` between `30` and `120` depending on policy.

## 6) Load Testing (99+ Concurrency)

Use the included script:

```powershell
python load_test.py --url http://localhost:5000/chat --users 120 --message "What is climate change?"
```

What to look for:
- `200` responses should be majority under normal capacity.
- `503` indicates queue/capacity protection is working.
- `429` indicates per-user/IP throttling is working.

If your test machine sends all requests from one IP, temporarily increase `RATE_LIMIT_RPM` so rate-limit does not dominate the results.

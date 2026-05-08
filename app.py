"""
app.py - Flask backend with RAG + streaming + Redis-backed global capacity controls.
"""

import os
import time
import uuid

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, request, send_from_directory, stream_with_context
from flask_cors import CORS
from gevent import sleep

from rag import build_prompt

load_dotenv()

app = Flask(__name__, static_folder="static")
CORS(app)

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq")

MAX_ACTIVE_USERS = int(os.getenv("MAX_ACTIVE_USERS", "99"))
MAX_QUEUE_SIZE = int(os.getenv("MAX_QUEUE_SIZE", "200"))
QUEUE_WAIT_TIMEOUT_SEC = int(os.getenv("QUEUE_WAIT_TIMEOUT_SEC", "30"))
RATE_LIMIT_RPM = int(os.getenv("RATE_LIMIT_RPM", "30"))
RATE_LIMIT_WINDOW_SEC = 60
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

try:
    import redis

    _redis = redis.Redis.from_url(REDIS_URL, decode_responses=True)
    _redis.ping()
except Exception:
    _redis = None

ADMISSION_LUA = """
local queue_key = KEYS[1]
local active_key = KEYS[2]
local queue_max = tonumber(ARGV[1])
local active_max = tonumber(ARGV[2])
local req_id = ARGV[3]
local qttl = tonumber(ARGV[4])

local q = tonumber(redis.call('GET', queue_key) or '0')
if q >= queue_max then
  return {0, q, tonumber(redis.call('GET', active_key) or '0')}
end
redis.call('INCR', queue_key)
redis.call('EXPIRE', queue_key, qttl)

local a = tonumber(redis.call('GET', active_key) or '0')
if a < active_max then
  redis.call('DECR', queue_key)
  redis.call('INCR', active_key)
  redis.call('EXPIRE', active_key, qttl)
  return {1, tonumber(redis.call('GET', queue_key) or '0'), tonumber(redis.call('GET', active_key) or '0')}
end
return {2, tonumber(redis.call('GET', queue_key) or '0'), a}
"""

PROMOTE_LUA = """
local queue_key = KEYS[1]
local active_key = KEYS[2]
local active_max = tonumber(ARGV[1])
local qttl = tonumber(ARGV[2])

local a = tonumber(redis.call('GET', active_key) or '0')
if a < active_max then
  redis.call('DECR', queue_key)
  if tonumber(redis.call('GET', queue_key) or '0') < 0 then redis.call('SET', queue_key, 0) end
  redis.call('INCR', active_key)
  redis.call('EXPIRE', queue_key, qttl)
  redis.call('EXPIRE', active_key, qttl)
  return 1
end
return 0
"""

RELEASE_LUA = """
local active_key = KEYS[1]
redis.call('DECR', active_key)
if tonumber(redis.call('GET', active_key) or '0') < 0 then redis.call('SET', active_key, 0) end
return 1
"""

RATE_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local win = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])

redis.call('ZREMRANGEBYSCORE', key, 0, now - win)
local c = redis.call('ZCARD', key)
if c >= limit then
  return 0
end
redis.call('ZADD', key, now, tostring(now) .. '-' .. redis.call('INCR', key .. ':seq'))
redis.call('EXPIRE', key, win + 5)
redis.call('EXPIRE', key .. ':seq', win + 5)
return 1
"""


def stream_groq(prompt: str, language: str):
    from groq import Groq

    client = Groq(api_key=os.getenv("GROQ_API_KEY"))
    stream = client.chat.completions.create(
        model="llama3-8b-8192",
        messages=[
            {"role": "system", "content": f"Reply in {language}. Be concise and accurate."},
            {"role": "user", "content": prompt},
        ],
        stream=True,
        max_tokens=1024,
    )
    for chunk in stream:
        token = chunk.choices[0].delta.content or ""
        if token:
            yield token


def stream_gemini(prompt: str, language: str):
    import google.generativeai as genai

    genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
    model = genai.GenerativeModel("gemini-1.5-flash")
    full_prompt = f"Reply in {language}.\n\n{prompt}"
    response = model.generate_content(full_prompt, stream=True)
    for chunk in response:
        if chunk.text:
            yield chunk.text


def stream_ollama(prompt: str, language: str):
    import json
    import requests

    payload = {
        "model": os.getenv("OLLAMA_MODEL", "llama3"),
        "prompt": f"Reply in {language}.\n\n{prompt}",
        "stream": True,
    }
    base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    with requests.post(f"{base_url}/api/generate", json=payload, stream=True, timeout=300) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if line:
                chunk = json.loads(line)
                yield chunk.get("response", "")


LLM_ADAPTERS = {"groq": stream_groq, "gemini": stream_gemini, "ollama": stream_ollama}


def _client_id() -> str:
    xff = request.headers.get("X-Forwarded-For", "")
    if xff:
        return xff.split(",")[0].strip()
    return request.remote_addr or "unknown"


def _check_rate_limit(client_id: str) -> bool:
    if _redis is None:
        return True
    now = int(time.time())
    key = f"chatbot:ratelimit:{client_id}"
    allowed = _redis.eval(RATE_LUA, 1, key, now, RATE_LIMIT_WINDOW_SEC, RATE_LIMIT_RPM)
    return int(allowed) == 1


def _acquire_global_slot(request_id: str):
    if _redis is None:
        return False, "redis_unavailable"

    queue_key = "chatbot:queue_count"
    active_key = "chatbot:active_count"
    ttl = max(QUEUE_WAIT_TIMEOUT_SEC + 30, 90)

    result = _redis.eval(ADMISSION_LUA, 2, queue_key, active_key, MAX_QUEUE_SIZE, MAX_ACTIVE_USERS, request_id, ttl)
    state = int(result[0])
    if state == 0:
        return False, "server_busy"
    if state == 1:
        return True, "active"

    deadline = time.time() + QUEUE_WAIT_TIMEOUT_SEC
    while time.time() < deadline:
        promoted = int(_redis.eval(PROMOTE_LUA, 2, queue_key, active_key, MAX_ACTIVE_USERS, ttl))
        if promoted == 1:
            return True, "queued"
        sleep(0.2)

    _redis.decr(queue_key)
    if int(_redis.get(queue_key) or "0") < 0:
        _redis.set(queue_key, 0)
    return False, "queue_timeout"


def _release_global_slot():
    if _redis is None:
        return
    _redis.eval(RELEASE_LUA, 1, "chatbot:active_count")


@app.route("/")
def index():
    return send_from_directory("static", "index.html")


@app.route("/health")
def health():
    return jsonify({"status": "ok", "redis": _redis is not None})


@app.route("/capacity")
def capacity():
    queue_count = int(_redis.get("chatbot:queue_count") or "0") if _redis else None
    active_count = int(_redis.get("chatbot:active_count") or "0") if _redis else None
    return jsonify(
        {
            "max_active_users": MAX_ACTIVE_USERS,
            "max_queue_size": MAX_QUEUE_SIZE,
            "queue_wait_timeout_sec": QUEUE_WAIT_TIMEOUT_SEC,
            "rate_limit_rpm": RATE_LIMIT_RPM,
            "llm_provider": LLM_PROVIDER,
            "redis_enabled": _redis is not None,
            "active_count": active_count,
            "queue_count": queue_count,
        }
    )


@app.route("/chat", methods=["POST"])
def chat():
    body = request.get_json(silent=True)
    if not body:
        return jsonify({"error": "Request body must be JSON"}), 400

    query = (body.get("query") or "").strip()
    language = (body.get("language") or "English").strip()
    if not query:
        return jsonify({"error": "query is required"}), 400

    client_id = _client_id()
    if not _check_rate_limit(client_id):
        return jsonify({"error": "rate_limited", "message": f"Max {RATE_LIMIT_RPM} requests per minute."}), 429

    request_id = str(uuid.uuid4())
    ok, reason = _acquire_global_slot(request_id)
    if not ok:
        if reason == "server_busy":
            return jsonify({"error": "server_busy", "message": "Server is at capacity. Please retry shortly."}), 503
        if reason == "queue_timeout":
            return jsonify({"error": "queue_timeout", "message": "Queue wait exceeded. Please retry."}), 503
        return jsonify({"error": "backend_unavailable", "message": "Capacity backend unavailable."}), 503

    try:
        prompt = build_prompt(query, language)
    except Exception as e:
        _release_global_slot()
        return jsonify({"error": f"RAG error: {str(e)}"}), 500

    adapter = LLM_ADAPTERS.get(LLM_PROVIDER)
    if not adapter:
        _release_global_slot()
        return jsonify({"error": f"Unknown LLM_PROVIDER: {LLM_PROVIDER}"}), 500

    def generate():
        try:
            for token in adapter(prompt, language):
                yield f"data: {token}\n\n"
        except Exception as e:
            yield f"data: [Error: {str(e)}]\n\n"
        finally:
            _release_global_slot()

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


if __name__ == "__main__":
    app.run(debug=True, port=5000)

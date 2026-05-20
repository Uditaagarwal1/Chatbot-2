from dotenv import load_dotenv
from flask import Flask, Response, jsonify, request, send_from_directory, stream_with_context
from flask_cors import CORS

from .capacity import CapacityManager
from .celery_app import celery_app
from .config import load_settings
from .llm import LLM_ADAPTERS
from .rag import get_rag_service
from .tasks import generate_answer


def _client_id() -> str:# it stores the user ip address
    xff = request.headers.get("X-Forwarded-For", "")
    if xff:
        return xff.split(",")[0].strip()
    return request.remote_addr or "unknown"


def create_app() -> Flask:
    settings = load_settings()

    app = Flask(__name__, static_folder=str(settings.static_dir))
    app.config["SETTINGS"] = settings
    CORS(app)

    try:
        import redis

        redis_client = redis.Redis.from_url(settings.redis_url, decode_responses=True)
        redis_client.ping()
    except Exception:
        redis_client = None

    capacity = CapacityManager(redis_client, settings)
    rag_service = get_rag_service(settings)

    @app.route("/")
    def index():
        return send_from_directory(settings.static_dir, "index.html")

    @app.route("/health")
    def health():
        return jsonify({"status": "ok", "redis": capacity.enabled})

    @app.route("/capacity")
    def capacity_status():
        active_count, queue_count = capacity.snapshot()
        return jsonify(
            {
                "max_active_users": settings.max_active_users,
                "max_queue_size": settings.max_queue_size,
                "queue_wait_timeout_sec": settings.queue_wait_timeout_sec,
                "rate_limit_rpm": settings.rate_limit_rpm,
                "llm_provider": settings.llm_provider,
                "redis_enabled": capacity.enabled,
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
        if not capacity.check_rate_limit(client_id):
            return jsonify({"error": "rate_limited", "message": f"Max {settings.rate_limit_rpm} requests per minute."}), 429

        ok, reason = capacity.acquire_slot()
        if not ok:
            if reason == "server_busy":
                return jsonify({"error": "server_busy", "message": "Server is at capacity. Please retry shortly."}), 503
            if reason == "queue_timeout":
                return jsonify({"error": "queue_timeout", "message": "Queue wait exceeded. Please retry."}), 503
            return jsonify({"error": "backend_unavailable", "message": "Capacity backend unavailable."}), 503

        try:
            prompt = rag_service.build_prompt(query, language)
        except Exception as e:
            capacity.release_slot()
            return jsonify({"error": f"RAG error: {str(e)}"}), 500

        adapter = LLM_ADAPTERS.get(settings.llm_provider)
        if not adapter:
            capacity.release_slot()
            return jsonify({"error": f"Unknown LLM_PROVIDER: {settings.llm_provider}"}), 500

        def generate():
            try:
                for token in adapter(prompt, language, settings):
                    yield f"data: {token}\n\n"
            except Exception as e:
                yield f"data: [Error: {str(e)}]\n\n"
            finally:
                capacity.release_slot()

        return Response(
            stream_with_context(generate()),
            mimetype="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.route("/chat/jobs", methods=["POST"])
    def create_chat_job():
        body = request.get_json(silent=True)
        if not body:
            return jsonify({"error": "Request body must be JSON"}), 400

        query = (body.get("query") or "").strip()
        language = (body.get("language") or "English").strip()
        if not query:
            return jsonify({"error": "query is required"}), 400

        client_id = _client_id()
        if not capacity.check_rate_limit(client_id):
            return jsonify({"error": "rate_limited", "message": f"Max {settings.rate_limit_rpm} requests per minute."}), 429

        task = generate_answer.delay(query, language)
        return jsonify({"job_id": task.id, "status": "queued"}), 202

    @app.route("/chat/jobs/<job_id>", methods=["GET"])
    def get_chat_job(job_id: str):
        result = celery_app.AsyncResult(job_id)
        payload = {"job_id": job_id, "status": result.state.lower()}

        if result.successful():
            payload.update(result.result)
        elif result.failed():
            payload["error"] = str(result.result)

        return jsonify(payload)

    return app

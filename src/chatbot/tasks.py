from dotenv import load_dotenv

from .celery_app import celery_app
from .config import load_settings
from .llm import LLM_ADAPTERS
from .rag import get_rag_service


@celery_app.task(name="chatbot.generate_answer")
def generate_answer(query: str, language: str = "English") -> dict:
    load_dotenv()
    settings = load_settings()
    rag_service = get_rag_service(settings)
    adapter = LLM_ADAPTERS.get(settings.llm_provider)
    if adapter is None:
        raise ValueError(f"Unknown LLM_PROVIDER: {settings.llm_provider}")

    prompt = rag_service.build_prompt(query, language)
    answer = "".join(adapter(prompt, language, settings)).strip()
    return {"answer": answer, "language": language}

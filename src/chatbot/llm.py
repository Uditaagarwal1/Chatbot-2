import json
import os
from collections.abc import Iterator

import requests

from .config import Settings


def stream_groq(prompt: str, language: str, _: Settings) -> Iterator[str]:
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


def stream_gemini(prompt: str, language: str, _: Settings) -> Iterator[str]:
    import google.generativeai as genai

    genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
    model = genai.GenerativeModel("gemini-1.5-flash")
    response = model.generate_content(f"Reply in {language}.\n\n{prompt}", stream=True)
    for chunk in response:
        if chunk.text:
            yield chunk.text


def stream_ollama(prompt: str, language: str, settings: Settings) -> Iterator[str]:
    payload = {
        "model": settings.ollama_model,
        "messages": [{"role": "user", "content": f"Reply in {language}.\n\n{prompt}"}],
        "stream": True,
    }
    with requests.post(f"{settings.ollama_base_url}/api/chat", json=payload, stream=True, timeout=300) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if line:
                chunk = json.loads(line)
                message = chunk.get("message", {})
                token = message.get("content", "")
                if token:
                    yield token


LLM_ADAPTERS = {
    "groq": stream_groq,
    "gemini": stream_gemini,
    "ollama": stream_ollama,
}

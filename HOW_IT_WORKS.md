# Climate Academy Chatbot — How It Works (Plain English)

> A step-by-step guide to understanding and running the chatbot.
> No jargon where avoidable. This covers both the big picture and the "why".

---

## The Big Picture

Imagine you have a very smart assistant who has read the entire Climate Academy book,
highlighted the most relevant sentences for each question, and then answers using
only those highlighted sentences. That is exactly what this chatbot does — in code.

The technical name is **RAG** (Retrieval-Augmented Generation).

---

## Step 1 — One-Time Preparation: Read the HTML Book

**File:** `ingest.py`  
**Run once:** `python ingest.py --html data/climate_academy.html --out index/`

### What happens:
1. The script opens your HTML book with **BeautifulSoup** (a Python HTML reader).
2. It finds every `<h1>`, `<h2>`, `<p>`, and `<li>` tag.
   - Headings (`<h1>`, `<h2>`) become section names.
   - Paragraphs become the text content.
3. All that text is split into **chunks** of ~500 words each, with 50-word overlaps.
   - *Why overlap? Because important sentences sometimes land right at the boundary
     between two chunks. With overlap, the sentence appears in both chunks.*
4. Each chunk is converted into a **vector** (a list of 384 numbers) by
   the `all-MiniLM-L6-v2` model. This runs free on your CPU.
   - *A vector is a mathematical fingerprint of meaning.
     Two sentences with similar meaning have similar vectors.*
5. All vectors are saved into a **FAISS index** — a file that lets you search
   millions of vectors in milliseconds.

### Output files:
```
index/
├── index.faiss    ← the searchable vector database (all book chunks as numbers)
└── chunks.json    ← the original text of each chunk (so we can show it to the LLM)
```

You never run this step again unless the book changes.

---

## Step 2 — At Runtime: Find the Right Passages

**File:** `rag.py`  
**Called automatically** for every user question.

### What happens:
1. The user types: *"What causes the greenhouse effect?"*
2. That question is converted to a vector using the **same model** as step 1.
3. The vector is compared against all book chunk vectors using **cosine similarity**
   (how close are two vectors in mathematical space?).
4. The **top 5 closest chunks** are returned — these are the most relevant
   passages from the book.
5. A **prompt** is assembled:

```
You are a helpful assistant. Answer ONLY using the book passages below.
Reply in English.

[Section: Chapter 2 — Earth's Energy Balance]
The greenhouse effect occurs when gases such as CO₂ and methane...

[Section: Chapter 2 — Earth's Energy Balance]
Without greenhouse gases, Earth's average temperature would be...

... (3 more passages) ...

User question: What causes the greenhouse effect?
Answer:
```

The LLM reads this prompt and answers using only those passages.

---

## Step 3 — Generate the Answer

**File:** `llm.py` (inside `app.py`)  
**Called automatically** after Step 2.

### What happens:
1. The assembled prompt is sent to your chosen LLM (Groq, Gemini, or Ollama).
2. The LLM reads the passages and writes an answer.
3. Instead of waiting for the full answer, **streaming** sends each word back
   to the browser as it is generated — so the user sees typing in real time.

### Free LLM options:

| Option | Cost | How to use |
|---|---|---|
| **Groq** | Free (14,400 req/day) | Get key at console.groq.com |
| **Gemini** | Free (60 req/min) | Get key at aistudio.google.com |
| **Ollama** | Completely free | Run on your own computer |

---

## Step 4 — Serve the Web Interface

**File:** `app.py` + `static/index.html`

Flask is a lightweight Python web server. It has just two jobs:

- **POST /chat** — receive the user's question, run Steps 2 & 3, stream the answer
- **GET /** — serve the HTML chat interface

For production, **Gunicorn + gevent** replaces Flask's built-in server:
```bash
gunicorn app:app -w 4 -k gevent --bind 0.0.0.0:5000
```
This lets hundreds of users chat simultaneously without requests queuing up.

---

## Step 5 — The Chat Interface

**File:** `static/index.html`

Plain HTML + JavaScript. No React, no build tool.

Features:
- **Language selector** → sends chosen language with every request → LLM replies in that language
- **Streaming display** → receives tokens via Server-Sent Events, appends them one by one
- **Copy button** → copies any Q+A pair to clipboard
- **Download button** → exports full session as `.txt` (entirely in-browser, nothing sent to server)
- **No login, no history** → everything disappears when the browser tab closes

---

## How to Run It (Quick Start)

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Ingest the HTML book (run once)
python ingest.py --html data/climate_academy.html --out index/

# 3. Add your API key to .env (or use Ollama locally)
echo "GROQ_API_KEY=gsk_..." > .env
echo "LLM_PROVIDER=groq"   >> .env

# 4. Start the server
gunicorn app:app -w 4 -k gevent --bind 0.0.0.0:5000

# 5. Open in browser
# → http://localhost:5000
```

---

## File Structure

```
climate-chatbot/
├── app.py              ← Flask server (routes + streaming)
├── rag.py              ← RAG pipeline (embed + search + prompt)
├── ingest.py           ← One-time HTML book ingestion
├── requirements.txt    ← Python packages
├── .env                ← API keys (NEVER commit this)
├── index/
│   ├── index.faiss     ← Vector database of book chunks
│   └── chunks.json     ← Raw text of each chunk
└── static/
    └── index.html      ← Chat UI (language picker, copy, download)
```

---

## Key Concepts Explained Simply

| Term | Plain English |
|---|---|
| **RAG** | Find relevant book passages first, then ask AI to answer using only those |
| **Vector / Embedding** | A list of numbers that represents the *meaning* of a sentence |
| **FAISS** | A library that finds the most similar vectors very quickly |
| **Chunk** | A ~500-word piece of the book. Smaller = faster search; bigger = more context |
| **Streaming** | Sending words to the browser one-by-one as they are generated (like typing) |
| **SSE** | Server-Sent Events — the browser connection that receives streamed tokens |
| **Gunicorn + gevent** | Production server that handles many users simultaneously |

---

*Built from the Climate Academy Chatbot Guide. HTML edition.*

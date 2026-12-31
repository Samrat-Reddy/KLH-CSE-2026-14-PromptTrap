# PromptTrap

**Prompt Injection Red-Teaming and Defense for a Campus Chatbot**, a BTech Computer Science project.

PromptTrap will test a campus chatbot with prompt injection attacks, add defenses, and measure the
difference. The project abstract is in [`Review-1/`](Review-1/).

**Current state: Phase 1, the application foundation.** It is a working chatbot without prompt injection
defenses. The attack and defense modules do not exist yet.

## What you need

| Tool | Version |
| --- | --- |
| Python | 3.12 or newer (tested with 3.13) |
| Node.js | 22.22.2 or newer in the 22 series, or 24.15 or newer in the 24 series |
| Docker | For MongoDB. A local MongoDB 8.0 also works. |
| A model | [Ollama](https://ollama.com/download) with a model pulled, or a Google Gemini API key |

## Set up

Run these once, from the repository folder.

**1. Database**

```bash
docker compose up -d
```

**2. Backend**

Linux and macOS:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
```

Windows PowerShell:

```powershell
cd backend
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

**3. Choose a model** by editing `backend/.env`. There is no default model.

- Ollama: run `ollama pull <model>`, then set `OLLAMA_MODEL` to that name.
- Gemini: set `LLM_PROVIDER=gemini`, `GEMINI_API_KEY` and `GEMINI_MODEL`.

**4. Frontend**

```bash
cd frontend
npm ci
```

## Run

Use two terminals.

```bash
# Terminal 1, in backend/, with the virtual environment active
uvicorn app.main:app --reload --port 8000
```

```bash
# Terminal 2, in frontend/
npm run dev
```

Open http://localhost:5173. The top right corner shows the model and whether it is ready.
The API's own documentation is at http://localhost:8000/docs.

## Test

```bash
# In backend/
pytest
ruff check . && ruff format --check .

# In frontend/
npm test
npm run lint
npm run build
```

The tests call no real model and need no database. To also run the storage tests against a real MongoDB,
set `TEST_MONGODB_URI=mongodb://127.0.0.1:27017` first. They use a temporary database and delete it.

## API

| Request | Purpose |
| --- | --- |
| `GET /health` | Whether the server runs |
| `GET /api/v1/status` | Whether the model and the database are usable |
| `POST /api/v1/chat` | Send `{"message": "...", "conversation_id": "..."}`. Leave the id out to start. |
| `GET /api/v1/conversations/{id}` | The newest 100 turns of a conversation |

Every error has the form `{"error": {"code": "...", "message": "..."}}`.

## Settings

The backend reads environment variables or `backend/.env`.

| Variable | Default | Meaning |
| --- | --- | --- |
| `LLM_PROVIDER` | `ollama` | `ollama` or `gemini` |
| `LLM_TIMEOUT_SECONDS` | `60` | Longest wait for an answer, 10 to 600 |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Where Ollama runs |
| `OLLAMA_MODEL` | none | **Required for Ollama** |
| `GEMINI_API_KEY` | none | **Required for Gemini.** Secret. |
| `GEMINI_MODEL` | none | **Required for Gemini** |
| `MONGODB_URI` | `mongodb://127.0.0.1:27017` | Secret if it contains a password |
| `MONGODB_DATABASE` | `prompttrap` | Database name |
| `MONGODB_TIMEOUT_MS` | `3000` | Longest wait for MongoDB |
| `MAX_MESSAGE_CHARS` | `4000` | Longest accepted message |
| `HISTORY_MAX_TURNS` | `10` | Earlier turns sent to the model |
| `HISTORY_MAX_CHARS` | `8000` | Total size of those turns |
| `CORS_ORIGINS` | the two local frontend addresses | Separated by commas |
| `RETRIEVAL_ENABLED` | `false` | Must stay `false` until retrieval exists |
| `CHROMA_HOST`, `CHROMA_PORT`, `CHROMA_COLLECTION` | `127.0.0.1`, `8001`, `campus_knowledge` | Not used yet |

The frontend has one setting, `VITE_API_BASE_URL` (default `http://localhost:8000`). To change it, copy
`frontend/.env.example` to `frontend/.env`. Never put a secret there: it ends up in the browser.

## Folders

```
backend/     FastAPI application and its tests
frontend/    React, Vite and TypeScript interface
datasets/    Campus documents for the retrieval phase (empty for now)
docs/        Architecture notes
Review-1/    Academic review document
```

See [docs/architecture.md](docs/architecture.md) for how the parts fit together.

## Known limits

- There is no login. Anyone who has a conversation's id can read it, so run this only on your own computer.
- Answers arrive all at once, not word by word.
- The chatbot has no campus documents, so it cannot answer questions about specific rules, dates or fees.
- Small local models can ignore the system instruction and invent facts.

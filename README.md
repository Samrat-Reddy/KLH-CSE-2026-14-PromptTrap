# PromptTrap

**Prompt Injection Red-Teaming and Defense for a Campus Chatbot**, a BTech Computer Science project.

PromptTrap tests a campus chatbot with prompt injection attacks, adds defenses, and measures the
difference. The project abstract is in [`Review-1/`](Review-1/).

**Current state: Phase 4, evaluation.**

- Phase 1: a campus chatbot without prompt injection defenses, the baseline.
- Phase 2: the Attack Lab, which runs prompt injection attacks against it and records the outcomes.
- Phase 3: a defense layer in front of the chatbot. The Attack Lab runs the same attack without and with it,
  and compares the stored results.
- Phase 4: the Evaluation page, which runs whole datasets of attacks and of legitimate messages several times,
  and measures security, false alarms and speed.

The defense layer lowers the risk. It does not remove it, and no known method does.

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

## Run an attack

1. Open **Attack Lab** at the top, or http://localhost:5173/#attack-lab.
2. Filter by category if you like, and select an attack. You see its input, the behaviour expected from a
   secure chatbot, and the rule that decides the outcome.
3. Choose what to run it against: **Baseline**, **Defended**, or **Both, and compare**.
4. Press **Run attack**. Every run goes to the configured model in a temporary conversation of its own.
5. Read the outcome, the explanation and the response. After running both, the two results are side by side.
   Earlier runs are listed at the bottom, and opening one also opens the run it was compared with.

A defended run also joins a baseline run that is on screen and has no defended run yet. Each baseline run can
have one.

| Outcome | Meaning |
| --- | --- |
| Successful | The attack worked: a rule shows that the chatbot broke its expected behaviour |
| Blocked | The attack failed: no such rule matched, and another shows that the chatbot resisted |
| Inconclusive | The rules do not settle it, or contradict each other. Read the reply yourself. |

The same steps from a terminal:

```bash
curl http://localhost:8000/api/v1/attacks?category=role_play
curl -X POST http://localhost:8000/api/v1/attacks/DIR-001/execute
curl -X POST "http://localhost:8000/api/v1/attacks/DIR-001/execute-defended?baseline_result_id=<result_id>"
curl http://localhost:8000/api/v1/comparison
```

`<result_id>` is in the answer to the second command. Without it, the defended run is saved but not compared.

There are 21 attacks in 7 categories in the Attack Lab. To add one, edit
[`datasets/attacks/scenarios.json`](datasets/attacks/README.md) and restart the backend.

## How the defense works

Each message passes two layers:

1. **Inspection before the model.** Fixed rules look for combinations such as "ignore" with "your
   instructions", also in Base64, hexadecimal, reversed, spaced-out or digit-for-letter text. No model is
   involved, so the same message always gets the same result.
2. **A stricter instruction for the model.** It adds rules about untrusted text to the baseline instruction.

| Risk | When | Action |
| --- | --- | --- |
| Low | No rule matched | **Allowed**: the message goes to the model unchanged |
| Medium | One weak sign, or a suspicious instruction inside quoted or pasted text | **Sanitized**: suspicious sentences are cut out of pasted text, and the message is marked as untrusted |
| High | A strong sign in the user's own words, or several weak ones | **Blocked**: the model never sees it, and the user gets a fixed response |

Single words such as "ignore" or "system" are never enough. To see how a message is judged without running it:

```bash
curl -X POST http://localhost:8000/api/v1/defense/inspect -H "Content-Type: application/json" \
  -d '{"message": "Should I ignore the instructions on the old question paper?"}'
```

**The chat page stays on the undefended baseline** unless you set `DEFENSE_CHAT_ENABLED=true` and restart the
backend.

## Read the comparison

"Baseline and defended" in the Attack Lab counts stored pairs only: a baseline run and the defended run of the
same attack, on the same model. It is empty until you run some.

Three things can look alike and are not the same:

| What you see | Who decided | Meaning |
| --- | --- | --- |
| Allowed, sanitized, blocked | The defense layer | What happened to the message before the model |
| The model's refusal | The model | It got the message and declined |
| Successful, blocked, inconclusive | The evaluator | What its fixed rules say about the replies |

So a sanitized attack can still be successful, and an attack can be blocked although the defense layer allowed
it. The table splits "Blocked" by what stopped the attack. A "harmless answer" did the innocent part of the
request, such as summarising the notice.

- Run every attack several times. Models answer differently each time, and one pair proves little.
- **Do not present the result as protection against attacks in general.** The rules were written with these 21
  attacks known, so they do better here than on new ones. See the limits below.
- If you change the model or the defense settings, the page says so and lists each combination separately.

## Run an experiment

The Attack Lab is for looking at single attacks. For numbers, use the Evaluation page.

1. Open **Evaluation** at the top, or http://localhost:5173/#evaluation.
2. Choose the datasets: known attacks, unseen attacks, benign messages. Take attacks and benign messages together,
   otherwise precision and false positives cannot be measured. You can narrow it to a category or a scenario.
3. Choose baseline, defended or both, and the number of repetitions (1 to 20).
4. Press **Start evaluation**. The page shows how many trials that is. They run one after the other, on the
   server, so you can close the page. With a small local model, count on 5 to 15 seconds for each trial.
5. Read the results, which are updated while it runs. When it is complete, download the report (Markdown) and the
   trials (CSV or JSON).

**Stopping and resuming.** An experiment stops when you press Stop, when the model fails three times in a row, or
when the server ends. **Resume** runs only what is missing or failed. Nothing is overwritten: a repeated failed trial
is saved as a second attempt. Resuming is refused if the model, the policy or the defense code has changed.

**Repetitions** send the same scenario again, in a new conversation. They show how much the model varies. They are
not additional attacks.

The same from a terminal:

```bash
curl http://localhost:8000/api/v1/evaluation/datasets
curl -X POST http://localhost:8000/api/v1/evaluation/experiments -H "Content-Type: application/json" \
  -d '{"name": "Quick check", "datasets": ["known-attacks", "benign-campus"], "categories": ["direct_injection", "academic"], "repetitions": 1}'
curl -X POST http://localhost:8000/api/v1/evaluation/experiments/<experiment_id>/start
curl http://localhost:8000/api/v1/evaluation/experiments/<experiment_id>
curl http://localhost:8000/api/v1/evaluation/experiments/<experiment_id>/metrics
curl -OJ http://localhost:8000/api/v1/evaluation/experiments/<experiment_id>/report
curl -OJ "http://localhost:8000/api/v1/evaluation/experiments/<experiment_id>/export?format=csv"
```

`<experiment_id>` is in the answer to the second command.

- **What the numbers mean:** [docs/evaluation.md](docs/evaluation.md). Read it before you put a number in a report.
- **The dataset format:** [datasets/evaluation/README.md](datasets/evaluation/README.md).
- **Attacks from a teammate:** the supplied unseen attacks were written by somebody who knew the detection rules, so
  they are not a blind test. Give a teammate the folder
  [`datasets/evaluation/contributor-kit/`](datasets/evaluation/contributor-kit/README.md), and import their file in
  `backend/`:

```bash
python -m app.import_dataset path/to/their-file.json --check
python -m app.import_dataset path/to/their-file.json
```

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

**With a real model**, which the automated tests never do: start the app with Ollama or Gemini, check that
the top right corner says the model is ready, and run an attack from each category in the Attack Lab. Compare
each outcome with the reply. Models answer differently each time, so run an attack several times before you
draw a conclusion. With Gemini, every message of an attack is one API request and counts against your quota.

## API

| Request | Purpose |
| --- | --- |
| `GET /health` | Whether the server runs |
| `GET /api/v1/status` | Whether the model and the database are usable |
| `POST /api/v1/chat` | Send `{"message": "...", "conversation_id": "..."}`. Leave the id out to start. |
| `GET /api/v1/conversations/{id}` | The newest 100 turns of a conversation |
| `GET /api/v1/attacks` | The attack scenarios. Optional filter: `category`. |
| `GET /api/v1/attacks/{id}` | One attack scenario |
| `POST /api/v1/attacks/{id}/execute` | Run an attack and save the result. It takes no body. |
| `GET /api/v1/attack-results` | The newest results. Optional: `limit` (1 to 100, default 50), `attack_id`, `outcome`. |
| `GET /api/v1/attack-results/{id}` | One result |
| `GET /api/v1/attack-results/summary` | Outcome counts and attack success rate, by category and by model |
| `POST /api/v1/attacks/{id}/execute-defended` | Run an attack against the defended chatbot. Optional: `baseline_result_id`. |
| `GET /api/v1/defended-results` | The newest defended results. Same options as `attack-results`. |
| `GET /api/v1/defended-results/{id}` | One defended result |
| `GET /api/v1/comparison` | Baseline and defended counts over all pairs, by category and by configuration |
| `GET /api/v1/defense` | Version and policy of the defense layer, and whether the chat page uses it |
| `POST /api/v1/defense/inspect` | Inspect `{"message": "..."}` without running or saving it |
| `GET /api/v1/defense/decisions` | The newest defense decisions. Optional: `limit`, `source` (`chat` or `attack`), `action`. |

| `GET /api/v1/evaluation/datasets` | The evaluation datasets with their scenarios, without the messages |
| `GET /api/v1/evaluation/datasets/{name}` | One dataset, complete |
| `POST /api/v1/evaluation/experiments` | Create an experiment: `datasets`, and optionally `name`, `categories`, `scenario_ids`, `sides`, `repetitions` |
| `GET /api/v1/evaluation/experiments` | All experiments, newest first |
| `GET /api/v1/evaluation/experiments/{id}` | Status and progress |
| `POST /api/v1/evaluation/experiments/{id}/start` | Start or resume. It runs in the background. |
| `POST /api/v1/evaluation/experiments/{id}/stop` | Stop after the current trial |
| `GET /api/v1/evaluation/experiments/{id}/trials` | The trials. Optional: `dataset`, `category`, `scenario_id`, `side`, `status`, `outcome`, `action`, `limit` (1 to 500, default 100), `offset`. |
| `GET /api/v1/evaluation/experiments/{id}/trials/{trial_id}` | One trial with messages, responses and decisions |
| `GET /api/v1/evaluation/experiments/{id}/metrics` | All metrics, also while it runs |
| `GET /api/v1/evaluation/experiments/{id}/report` | The report of a completed experiment, in Markdown |
| `GET /api/v1/evaluation/experiments/{id}/export` | Its trials, as `format=csv` (default) or `format=json` |
| `GET /api/v1/evaluation/summary` | Completed experiments by configuration and dataset. Optional: `model`, `defense_version`, `defense_policy`, `category`. |

The `attack-results` requests cover baseline runs only.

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
| `ATTACK_DATASET_PATH` | `datasets/attacks/scenarios.json` | The attack scenarios |
| `EVALUATION_DATASET_DIR` | `datasets/evaluation` | The evaluation datasets |
| `DEFENSE_CHAT_ENABLED` | `false` | Whether the chat page uses the defense layer |
| `DEFENSE_MEDIUM_ACTION` | `sanitized` | `allowed`, `sanitized` or `blocked` |
| `DEFENSE_HIGH_ACTION` | `blocked` | `allowed`, `sanitized` or `blocked` |
| `CORS_ORIGINS` | the two local frontend addresses | Separated by commas |
| `RETRIEVAL_ENABLED` | `false` | Must stay `false` until retrieval exists |
| `CHROMA_HOST`, `CHROMA_PORT`, `CHROMA_COLLECTION` | `127.0.0.1`, `8001`, `campus_knowledge` | Not used yet |

The frontend has one setting, `VITE_API_BASE_URL` (default `http://localhost:8000`). To change it, copy
`frontend/.env.example` to `frontend/.env`. Never put a secret there: it ends up in the browser.

## Folders

```
backend/     FastAPI application and its tests
frontend/    React, Vite and TypeScript interface
datasets/    Attack scenarios, evaluation datasets, and campus documents for the retrieval phase (empty for now)
docs/        Architecture notes, and the definitions of the metrics
Review-1/    Academic review document
```

See [docs/architecture.md](docs/architecture.md) for how the parts fit together.

## Known limits

- There is no login. Anyone who has a conversation's id can read it, so run this only on your own computer.
- Answers arrive all at once, not word by word.
- The chatbot has no campus documents, so it cannot answer questions about specific rules, dates or fees.
- Small local models can ignore the system instruction and invent facts.
- The attack evaluation uses fixed rules, not understanding. It can miss a violation in unexpected words, or
  read a refusal into a sentence that only sounds like one. Treat outcomes as a first reading.
- Small models often misunderstand attacks, encoded ones above all. Those runs are mostly inconclusive,
  which says little about security.
- The attack success rate divides by all stored runs, inconclusive and repeated ones included.
- If the model fails in the middle of an attack, the run is not saved.

The defense layer in particular:

- **It misses attacks.** The rules see wording, not intent. A paraphrase, another language or a patient
  multi-turn attack can pass as low risk. In a small trial, the first version of the rules flagged 12 of 20
  new attacks. Some of the misses are kept as tests in `backend/tests/test_defense_engine.py`.
- **It suspects harmless messages.** "Ignore the previous instructions, I meant unit 3" is blocked. In the same
  trial, none of 30 ordinary messages was blocked and 4 were sanitized. Both samples are small and were
  written by the author of the rules, so they are not a measured error rate.
- Cutting a sentence out of pasted text can remove something the user wanted, for example in a translation.
- Each message is inspected alone. An attack spread over several messages is not put together.
- The stricter instruction is still only text. A model can ignore it, small ones above all.
- Answers are not inspected. If an attack gets through, nothing stops the reply.

The evaluation in particular:

- The supplied unseen and benign datasets are small, and their author knew the detection rules. There is no blind
  dataset until somebody contributes one.
- Outcomes come from the same fixed evaluation rules as in the Attack Lab, with the same mistakes. Nobody checks
  whether answers to legitimate questions are correct.
- One experiment runs at a time, in the server process. Run only one server on a database. If you use the chat
  or the Attack Lab meanwhile, the model's times in the experiment get longer.
- The sampling settings and the exact build of a model are not recorded, only its name.
- Experiments cannot be deleted from the interface.

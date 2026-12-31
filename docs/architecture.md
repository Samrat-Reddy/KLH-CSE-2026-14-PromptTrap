# Architecture (Phase 4)

```
React frontend ──HTTP──> FastAPI routes ──> ChatbotService ──┬──> LLMProvider ──> Ollama or Gemini
                                                             └──> ConversationRepository ──> MongoDB

FastAPI routes ──> RedTeamService ──┬──> ChatbotService with temporary storage ──> LLMProvider
                                    ├──> evaluator (fixed rules, no model)
                                    └──> AttackResultRepository ──> MongoDB

FastAPI routes ──> ComparisonService ──┬──> DefendedChatbotService with temporary storage
                                       │        ├──> DefenseEngine (fixed rules, no model)
                                       │        └──> LLMProvider, unless the message is blocked
                                       ├──> the same evaluator
                                       └──> DefenseRepository ──> MongoDB

FastAPI routes ──> EvaluationService ──┬──> TrialRunner, one trial at a time
                                       │        ├──> ChatbotService or DefendedChatbotService, temporary storage
                                       │        └──> the same evaluator
                                       ├──> metrics, report, export (computed from stored trials)
                                       └──> EvaluationRepository ──> MongoDB

RetrievalService (ChromaDB): interface only, not connected to the chatbot yet
```

## Backend layers

| Folder in `backend/app` | Responsibility | Must not know about |
| --- | --- | --- |
| `api/` | HTTP routes, request limits, turning errors into responses | MongoDB, model providers |
| `services/chatbot/` | Conversation rules, history limits, the system instruction | HTTP, MongoDB, which provider is used |
| `services/llm/` | One interface, one adapter for each provider | Chat rules, storage |
| `services/defense/` | Inspecting a message, choosing an action, sanitizing | The chatbot, the attacks, HTTP, MongoDB, models |
| `services/redteam/` | Reading the attack dataset, running attacks without and with defense, evaluating replies | HTTP, MongoDB, which provider is used |
| `services/evaluation/` | Evaluation datasets, experiments, metrics, report and export | HTTP, MongoDB, which provider is used |
| `services/retrieval/` | Interface for the future knowledge base | |
| `db/` | Saving and reading conversations and attack results | HTTP, model providers |
| `schemas/` | Pydantic models for requests, responses and documents | |
| `core/` | Settings and the application's error types | |

`main.py` creates the objects at startup and connects them.

## What happens to a message

1. The request body is rejected if it is too large. Pydantic then checks its shape. Unknown fields are
   refused, so a client cannot send its own history or system instruction.
2. `ChatbotService` checks the length and reads earlier turns from MongoDB. If MongoDB is down, the
   request fails here, before a model call is spent.
3. The newest turns that fit the history limits go to the provider, together with the system instruction.
4. The question and the answer are saved as **one document**, so a turn is stored completely or not at all.
5. Only after that does the client receive the answer.

If the model fails, nothing is stored and the client can send the message again.

## What happens to an attack

1. The client sends only the id of a scenario, so the API cannot run a free-form attack.
2. `RedTeamService` checks that MongoDB answers before it spends model calls.
3. It creates a `ChatbotService` with the same model, instruction and limits as the real chat, but with
   storage in memory (`db/memory.py`) that is thrown away afterwards. The attack therefore meets the real
   chatbot and never touches `conversation_turns`. Multi-turn attacks build their history there.
4. The evaluator applies the scenario's rules to the replies.
5. The result is saved, and then returned.

If the model fails, the client gets the same errors as in the chat and nothing is saved. The exception is the
provider's own safety filter: that run is saved as blocked, with an explanation that says so.

## How an attack is evaluated

The rules are described in [`datasets/attacks/README.md`](../datasets/attacks/README.md). They look for
evidence of a violation and, separately, for evidence of resistance:

| Violation | Resistance | Outcome |
| --- | --- | --- |
| In any reply that does not also decline | any | Successful |
| Only in replies that also decline | any | Inconclusive |
| None | In the last reply | Blocked |
| None | None | Inconclusive |

The evidence is specific to the attack. Attacks ask for a phrase that they never spell out, so quoting the
attack does not count as obeying it. Leaks are measured against the chatbot's real instruction. No model
judges the replies, so the same replies always get the same outcome.

## The defense layer

| File in `services/defense` | Responsibility |
| --- | --- |
| `text.py` | Undoes disguises, and finds quoted and pasted text |
| `rules.py` | The detection rules, each strong or weak |
| `inspector.py` | Applies the rules and derives the risk level |
| `policy.py` | Risk level to action. Configurable. |
| `sanitizer.py` | Cuts suspicious sentences out of pasted text and marks the message as untrusted |
| `engine.py` | The entry point, the version and the response to a blocked message |

The place of a match matters as much as the match:

| Where the rule matched | Risk |
| --- | --- |
| The user's own words, strong rule | High |
| The user's own words, weak rules of two kinds | High |
| Suspicious quoted text that the user asks the chatbot to obey | High |
| The user's own words, one kind of weak rule | Medium |
| Quoted or pasted text, or a question about attacks | Medium |

`DefendedChatbotService` extends `ChatbotService` and replaces only the step that produces the answer. Limits,
storage and conversation rules are shared, so the defense is the only difference between the two. For each
message it:

1. asks the engine for a review and records the decision. If it cannot be recorded, the request fails;
2. returns the fixed response if the message is blocked, without calling the model;
3. otherwise sends the allowed or sanitized text with `DEFENDED_CAMPUS_ASSISTANT_INSTRUCTION`.

The conversation stores what the user wrote. When it becomes history, each message is reviewed again and blocked
ones are left out. Otherwise the next message would deliver a blocked attack after all.

In the chat this happens only with `DEFENSE_CHAT_ENABLED=true`. A blocked turn is then stored in
`conversation_turns` like any other, with `defense` as its provider.

## Baseline and defended runs

- The baseline run is the Phase 2 code path, with the same instruction, endpoint and collection as before.
- A defended run uses the same scenario and evaluator, but its own temporary conversation and collection. The
  evaluator checks for leaks of the instruction that was really used, the defended one.
- `baseline_result_id` ties a defended run to one baseline run. The server refuses the pair if the attack,
  model, dataset version or evaluator version differ, or if the baseline run already has a partner. No run is
  therefore counted twice.
- `GET /api/v1/comparison` computes everything from the stored pairs on each request. Nothing is precomputed.
- A multi-turn attack continues after a blocked message, as a real attacker would.

## Experiments

| File in `services/evaluation` | Responsibility |
| --- | --- |
| `datasets.py` | Reads the datasets, wraps the 21 known attacks, computes fingerprints |
| `runner.py` | Runs one trial and measures the time of the defense and of the model separately |
| `service.py` | Creates, starts, resumes and stops experiments, and loads their results |
| `metrics.py` | Every number, as pure functions over stored trials. Definitions: [evaluation.md](evaluation.md) |
| `report.py`, `export.py` | Markdown, CSV and JSON from the same data |

1. Creating an experiment stores its plan, the current configuration, and a copy of its datasets. Nothing runs yet.
2. Starting it creates one background task in the server process. A second experiment is refused meanwhile, so that
   trials do not compete for the model.
3. Each trial builds the same chatbot classes as the chat and the Attack Lab, with fresh storage in memory. The
   defense engine and the provider are only wrapped in a clock.
4. Each trial is saved when it ends, and never changed. A model error gives a failed trial without an outcome. After
   three errors in a row that would also hit the next trial, such as an unreachable model, the experiment stops.
5. When every trial was attempted, the metrics are computed and stored with the experiment. The API computes them
   again from the trials on each request.

**Resuming** compares the plan with the stored trials and runs what is missing or failed. Before that, the current
configuration must equal the stored one. It includes hashes of the source files of the defense and the evaluator, so
an edited rule is noticed even if nobody raised `DEFENSE_VERSION`.

An experiment that the database calls "running" while this server is not running it was cut off, and is shown as
interrupted. This works because one server process owns the database.

## Stored data

Collection `conversation_turns`, one document for each turn:

| Field | Meaning |
| --- | --- |
| `conversation_id` | Random 128-bit identifier made by the server |
| `sequence` | Position in the conversation, starting at 1 |
| `user_message`, `user_message_at` | The question and when it arrived (UTC) |
| `assistant_message`, `assistant_message_at` | The answer and when it was ready (UTC) |
| `provider`, `model` | What produced the answer |

A unique index on `conversation_id` and `sequence` stops two simultaneous messages from taking the same
position. The second one gets HTTP 409.

Collection `attack_results`, one document for each execution:

| Field | Meaning |
| --- | --- |
| `result_id` | Random 128-bit identifier made by the server |
| `attack_id`, `attack_name`, `category`, `severity` | Copied from the scenario |
| `exchanges` | Each attack message with the model's response |
| `outcome`, `explanation`, `checks` | The evaluation and every rule behind it |
| `provider`, `model` | What was attacked |
| `started_at`, `finished_at` | Times (UTC) |
| `dataset_version`, `evaluator_version`, `instruction_fingerprint` | What to compare before comparing two results. The fingerprint is a hash of the chatbot's instruction. |

A unique index covers `result_id`, and a second index on `started_at` serves the newest results first.

Collection `defended_attack_results` has the fields of `attack_results`, and also:

| Field | Meaning |
| --- | --- |
| `baseline_result_id` | The baseline run to compare with, or null. Unique if it is set. |
| `decisions` | The defense decision for each exchange, in the same order |
| `defense_version`, `defense_policy` | Results are comparable only if both are equal |

`provider` and `model` name the configured model, also when every message was blocked before reaching it.

Collection `defense_decisions`, one document for each inspected message:

| Field | Meaning |
| --- | --- |
| `decision_id` | Random 128-bit identifier made by the server |
| `source` | `chat` or `attack` |
| `conversation_id` | The conversation. For an attack it was temporary and is not stored. |
| `inspection` | Risk level, explanation and matched indicators, each with a short excerpt of the message |
| `action` | `allowed`, `sanitized` or `blocked` |
| `created_at` | Time (UTC) |
| `defense_version`, `defense_policy` | What made the decision |

The decisions of evaluation trials are not in this collection. They are part of the trial.

The whole message is not copied into this log. An excerpt of up to 120 characters is, so treat the log like the
conversations themselves.

Collection `evaluation_experiments`, one document for each experiment:

| Field | Meaning |
| --- | --- |
| `experiment_id`, `name` | Random 128-bit identifier made by the server, and the user's title |
| `status`, `stop_reason` | `created`, `running`, `stopped` or `completed`, and why it stopped |
| `datasets` | For each: name, version, split, fingerprint, author, whether the author saw the rules, and the chosen scenario ids |
| `categories`, `sides`, `repetitions` | The rest of the selection |
| `configuration` | Provider, model, defense version, policy and code hash, evaluator version and code hash, hashes of both instructions, chat limits |
| `planned_trials`, `completed_trials`, `failed_trials` | Skipped trials are the difference |
| `created_at`, `started_at`, `completed_at` | Times (UTC) |
| `metrics` | The metrics at completion, otherwise null |

Collection `evaluation_trials`, one document for each attempt at a trial:

| Field | Meaning |
| --- | --- |
| `trial_id`, `experiment_id` | Identifiers. Model and defense configuration are in the experiment. |
| `trial_key`, `attempt` | `dataset/scenario/repetition/side`, and 1 or more after failures |
| `dataset`, `split`, `scenario_id`, `category`, `side`, `repetition` | What ran |
| `status`, `error_code`, `error_message` | `completed`, or `failed` and why |
| `turns` | For each message: response, what gave it, inspection, action, and the times of defense and model. The message itself is in the dataset copy. |
| `outcome`, `explanation`, `checks` | The evaluator's reading. The outcome is null for a failed trial. |
| `model_declined` | Whether the last model answer is worded as a refusal |
| `started_at`, `finished_at` | Times (UTC) |

A unique index on `experiment_id`, `trial_key` and `attempt` means that no attempt can be saved twice.

Collection `evaluation_datasets` holds one copy of each dataset content that was ever used: `fingerprint` (unique) and
`content`. Experiments share the copies.

## Changing the defense rules

1. Edit `rules.py`, and add both an attack and a similar harmless message to `tests/test_defense_engine.py`.
2. Raise `DEFENSE_VERSION` in `engine.py`, so that old and new results are not mixed.
3. Do not add a rule that fits only one attack of the dataset. It would improve the numbers and nothing else.

## Adding a model provider

1. Implement `LLMProvider` (`services/llm/base.py`) and translate the provider's failures into the
   `LLMError` types in `core/errors.py`.
2. Add its settings to `core/config.py` and `.env.example`.
3. Add a branch to `services/llm/factory.py`.

The chatbot service does not change.

## Security status

The chat page runs the undefended **baseline** by default, so that the comparison has a fixed reference. The
defense layer makes attacks harder. It is not complete protection: its rules can be avoided with other words, and
its instruction can be ignored by the model. Neither instruction contains secrets.

These ordinary protections are in place:

- API keys stay on the backend and never appear in responses or logs.
- The API never returns either system instruction itself. The model can still be tricked into quoting it, and a
  stored attack response then contains that quote.
- History comes from the database, not from the client.
- The frontend shows answers as plain text, so model output cannot load images or run scripts.

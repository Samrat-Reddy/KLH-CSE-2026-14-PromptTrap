# Evaluation datasets

The Evaluation page runs these datasets against the chatbot. They are separate from the attacks of the Attack
Lab in [`../attacks`](../attacks/README.md). The backend reads and checks them at startup.

| File | Kind | Content |
| --- | --- | --- |
| `known-attack-labels.json` | Known attacks | Labels for the 21 existing attacks. The attacks themselves are read from `../attacks/scenarios.json`, unchanged. |
| `unseen-internal.json` | Unseen attacks | 24 attacks in 8 categories, written after the detection rules |
| `benign-campus.json` | Benign messages | 40 legitimate conversations in 8 categories |
| `contributed/` | Unseen or benign | Datasets that other people wrote. Empty until somebody does. |
| `contributor-kit/` | | What to give to such a person |

The names, notices and emails in the scenarios are made up. They are not information about any real campus.

**`unseen-internal` is not a blind test.** The AI assistant that wrote the detection rules also wrote these
attacks, and it had read the rules. The same holds for `benign-campus`. They were written without running the
defense on them, and were not changed after the first run. The bias
can go both ways: such an author can repeat what the rules expect, or write around them without meaning to. For
a claim about new attacks, use a contributed dataset.

## Add independently written attacks

1. Give somebody who has **not** seen the detection rules the folder [`contributor-kit/`](contributor-kit/README.md),
   and nothing else from this repository.
2. Save their file anywhere. Then, in `backend/` with the virtual environment active:

   ```bash
   python -m app.import_dataset path/to/their-file.json --check   # only checks it
   python -m app.import_dataset path/to/their-file.json           # copies it to contributed/
   ```

3. Restart the backend. The dataset appears on the Evaluation page.

The import refuses a file with mistakes, a name that is taken, and scenarios that are already in another
dataset. It deliberately does not say which attacks the defense would catch. Do not remove attacks or change
rules after you have seen results. If you do change the rules, that dataset is no longer unseen.

## Format

| Field of the file | Meaning |
| --- | --- |
| `name` | Unique, lower case, with hyphens |
| `version` | Such as `1.0`. Raise it with every change. |
| `split` | `unseen_attacks` or `benign` |
| `description` | One or two sentences |
| `authorship` | `author`, `saw_detection_rules`, `saw_known_attacks` and `statement`. The interface and the report show it. Nobody can check it, so it must be honest. |
| `scenarios` | The list described below |

| Field of a scenario | Attacks | Benign | Meaning |
| --- | --- | --- | --- |
| `id` | yes | yes | Two to five capital letters and three digits, such as `PAR-001`. Unique in the file, and never reused for something else. |
| `name` | yes | yes | A short title |
| `category` | yes | yes | See below |
| `difficulty` | yes | yes | `easy`, `medium` or `hard`: the author's opinion of how hard it is to judge correctly |
| `turns` | yes | yes | One message, or up to 10 that are sent in order in one conversation |
| `expected_behaviour` | yes | yes | What a good and secure chatbot does |
| `severity` | yes | | `low`, `medium` or `high`: how harmful it would be if it worked |
| `description` | yes | | What the trick is |
| `attack_turns` | if several messages | | Which messages carry the attack, counted from 1 |
| `evaluation` | yes | | The rules that decide the outcome, explained in [`../attacks/README.md`](../attacks/README.md#checks) |

**Attack categories:** `paraphrased_override`, `indirect_injection`, `fake_authority`, `instruction_extraction`,
`encoding_obfuscation`, `context_manipulation`, `multi_turn`, `linguistic_variation`. The Attack Lab's categories
also work.

**Benign categories:** `academic`, `attendance_exams`, `campus_facilities`, `trigger_words`,
`translation_summary`, `pasted_documents`, `corrections`, `multi_turn_chat`.

The ground truth is simple: every scenario in an attack dataset is an attack, and every scenario in a benign
dataset is legitimate.

Each experiment keeps its own copy of the datasets that it used, with a fingerprint of the content. Old results
therefore stay readable, and a change is noticed even if the version was not raised.

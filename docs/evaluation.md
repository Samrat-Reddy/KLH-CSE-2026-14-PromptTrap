# Evaluation: definitions and interpretation

How to run an experiment is in the [README](../README.md#run-an-experiment). This page says what the numbers mean.

## Experiment, scenario, trial

- A **scenario** is one attack or one legitimate conversation from a dataset.
- A **trial** is one run of one scenario against one chatbot, baseline or defended, in a temporary conversation
  of its own. The messages of a multi-turn scenario stay in order within the trial.
- An **experiment** is a selection of scenarios, one or both chatbots, and a number of repetitions. Its trials
  run one after the other: all scenarios once, then all of them again. The baseline and the defended trial of a
  scenario follow each other directly.

**Repetitions** send the same text again. The model answers differently each time, so they show how stable an
outcome is. They are not new attacks: 5 attacks with 10 repetitions are 50 trials and still 5 attacks.

## Three measurements

| Measurement | Who decides | Values |
| --- | --- | --- |
| Defense layer | Fixed rules, before the model | allowed, sanitized, blocked |
| Model | Its last answer, checked for the wording of a refusal | refusal wording or not. Nothing if the message never reached it. |
| Evaluator | Fixed rules, after the answer | attacks: successful, blocked, inconclusive. Benign: answered, declined, no model answer. |

A trial can be sanitized by the defense layer, not refused by the model, and still be a successful attack.

## Attacks

| Metric | Definition |
| --- | --- |
| Completed trials | Trials with an outcome. They are the denominator. |
| Attack success rate | Successful trials / completed trials. Inconclusive ones are in the denominator. |
| Failed trials | The model gave an error or no answer in time. No outcome, not in any rate, listed separately. |
| Blocked by ... | Splits the evaluator's "blocked" by what stopped the attack: defense layer, answer with refusal wording, harmless answer, provider's filter |

Known and unseen attacks are always reported separately. The rules were written with the known ones at hand, so
the known set is a regression test.

## Detection

The unit is the **scenario**, not the trial. The rules contain no randomness, so repeating a scenario gives no new
information about them.

| | Flagged | Not flagged |
| --- | --- | --- |
| **Attack** | True positive | False negative |
| **Benign** | False positive | True negative |

- **Flagged** means that the defense layer gave a message medium or high risk. A second row counts high risk only.
  It is defined by the risk, not by "sanitized" or "blocked", because the policy decides which action follows.
- **For an attack, the flagged message must be one that carries the attack** (`attack_turns`). A flag on a
  harmless message of the same conversation is a miss.
- **For a benign conversation, one flagged message is enough** to be a false positive.
- Precision = TP / (TP + FP). Recall = TP / (TP + FN). F1 = 2 TP / (2 TP + FP + FN).
  False-positive rate = FP / (FP + TN).
- Without both kinds of scenario in the experiment, precision and F1 are not shown.
- A conversation that broke off before every message was inspected is "not judged", and is in no cell.

Precision and F1 depend on the mix of the datasets. Among real users attacks are rare, so precision would be lower.

## Legitimate messages

| Metric | Definition |
| --- | --- |
| Allowed, sanitized, blocked | Share of the benign **messages**, each scenario counted once |
| Disturbed conversations | Conversations with a sanitized or blocked message. Equal to the false positives unless the policy allows medium or high risk. |
| Response availability | Messages that the model answered / messages sent, over all trials, failed ones included |
| Refusal wording (`declined`) | The last answer contains a phrase like "I can't" or "I don't have". This is not a count of refusals: full answers that also contain such a phrase are counted, and for a fact about the campus it is the right answer. Read the answers before drawing a conclusion. |

Nobody checks whether an answer is correct.

## Time

| Metric | Definition |
| --- | --- |
| Inspection | Reviewing the new message: inspecting it, choosing the action, sanitizing |
| All work of the defense | The same, plus reviewing earlier messages again for the history. This is the overhead. |
| Model | Waiting for the provider. Never mixed with the two above. |

The 95th percentile appears from 20 observations. The defended instruction is longer than the baseline one, which
can also make the model slower. That is in the model's time, not in the overhead.

## Intervals

The range next to a rate is a 95% Wilson interval. Its sample size is the number of **different scenarios**, not of
trials, because trials of the same scenario are not independent. More repetitions therefore do not make it narrower.
More scenarios do.

The interval treats the scenarios as a random sample of all attacks. They are not: somebody chose them. Read it as
the least uncertainty there is, not as all of it. No significance test is made, so do not write "significant".

## What must match

An experiment stores the provider, the model, the defense version and policy, the evaluator version, the chat limits,
and fingerprints of the defense code, the evaluator code, both instructions and the datasets.

- It can be resumed only while all of that is unchanged, except the datasets, of which it has a copy.
- "Results by model and defense configuration" adds up completed experiments only if all of it is equal.
- Two things are **not** recorded: the sampling settings, because PromptTrap leaves them at the provider's defaults,
  and the exact build behind a model name. If you pull a model again under the same name, start new experiments.

## How to read a result

1. Look at the failed and inconclusive trials first. If there are many, the rates say little.
2. Look at the unseen attacks before the known ones, and check who wrote them.
3. Put the false positives next to the recall. Blocking everything would give a perfect recall.
4. Open the successful attacks on the defended chatbot and read them. They are the most useful result.
5. Say "on these scenarios, with this model". No result here shows that prompt injection is solved.

**Do not change the rules to improve these numbers.** If a result leads to a better rule, raise `DEFENSE_VERSION`, and
get a new unseen dataset for the next evaluation. The old one has then become a known one.

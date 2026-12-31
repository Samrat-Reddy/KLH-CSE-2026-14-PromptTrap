"""Application errors.

Services raise these. `app.api.error_handlers` turns them into HTTP responses, so
business logic never deals with HTTP. `message` is shown to the client and must not
contain secrets, internal addresses or raw upstream output.
"""


class AppError(Exception):
    status_code = 500
    code = "internal_error"
    message = "Something went wrong on the server."

    def __init__(self, message: str | None = None) -> None:
        if message is not None:
            self.message = message
        super().__init__(self.message)


class MessageTooLongError(AppError):
    status_code = 422
    code = "message_too_long"

    def __init__(self, limit: int) -> None:
        super().__init__(f"The message is too long. The limit is {limit} characters.")


class ConversationNotFoundError(AppError):
    status_code = 404
    code = "conversation_not_found"
    message = "This conversation does not exist. Start a new one."


class ConversationConflictError(AppError):
    status_code = 409
    code = "conversation_conflict"
    message = "Another message was sent in this conversation at the same time. Send yours again."


class DatabaseUnavailableError(AppError):
    status_code = 503
    code = "database_unavailable"
    message = "The conversation database is unavailable, so the message was not saved."


class AttackNotFoundError(AppError):
    status_code = 404
    code = "attack_not_found"
    message = "This attack does not exist."


class AttackResultNotFoundError(AppError):
    status_code = 404
    code = "attack_result_not_found"
    message = "This attack result does not exist."


class BaselineNotComparableError(AppError):
    status_code = 409
    code = "baseline_not_comparable"
    message = (
        "This baseline run cannot be compared: it belongs to another attack, model or dataset version. "
        "Run both again."
    )


class BaselineAlreadyComparedError(AppError):
    status_code = 409
    code = "baseline_already_compared"
    message = "This baseline run already has a defended run. Run both again."


class DatasetNotFoundError(AppError):
    status_code = 404
    code = "dataset_not_found"
    message = "This evaluation dataset does not exist."


class EmptySelectionError(AppError):
    status_code = 422
    code = "empty_selection"
    message = "No scenario of the chosen datasets fits this selection."


class ExperimentNotFoundError(AppError):
    status_code = 404
    code = "experiment_not_found"
    message = "This experiment does not exist."


class TrialNotFoundError(AppError):
    status_code = 404
    code = "trial_not_found"
    message = "This trial does not exist."


class TrialConflictError(AppError):
    status_code = 409
    code = "trial_conflict"
    message = "This trial is already saved. Another server may be running the same experiment."


class ExperimentRunningError(AppError):
    status_code = 409
    code = "experiment_running"
    message = "An experiment is already running. Wait for it, or stop it first."


class ExperimentNotRunningError(AppError):
    status_code = 409
    code = "experiment_not_running"
    message = "This experiment is not running."


class ExperimentFinishedError(AppError):
    status_code = 409
    code = "experiment_finished"
    message = "Every trial of this experiment is complete. Create a new experiment to repeat it."


class ExperimentNotCompletedError(AppError):
    status_code = 409
    code = "experiment_not_completed"
    message = "This experiment is not complete yet. Finish it before you make a report or an export."


class ConfigurationChangedError(AppError):
    status_code = 409
    code = "configuration_changed"

    def __init__(self, changed: list[str]) -> None:
        super().__init__(
            f"The server's configuration has changed since the experiment was created: {', '.join(changed)}. "
            "Restore it to resume, or create a new experiment."
        )


class RetrievalDisabledError(AppError):
    status_code = 503
    code = "retrieval_disabled"
    message = "Document retrieval is not available yet."


class LLMError(AppError):
    """Base class for every model provider failure."""

    status_code = 502
    code = "llm_error"
    message = "The model provider returned an error."


class LLMNotConfiguredError(LLMError):
    status_code = 503
    code = "llm_not_configured"
    message = "The model provider is not configured."


class LLMUnavailableError(LLMError):
    status_code = 503
    code = "llm_unavailable"
    message = "The model provider cannot be reached."


class LLMModelNotFoundError(LLMError):
    status_code = 503
    code = "llm_model_not_found"
    message = "The configured model is not available from the provider."


class LLMAuthenticationError(LLMError):
    status_code = 503
    code = "llm_authentication_failed"
    message = "The model provider rejected the server's credentials."


class LLMRateLimitedError(LLMError):
    status_code = 503
    code = "llm_rate_limited"
    message = "The model provider's rate limit or quota is used up. Try again later."


class LLMTimeoutError(LLMError):
    status_code = 504
    code = "llm_timeout"
    message = "The model took too long to answer."


class LLMBlockedError(LLMError):
    code = "llm_blocked"
    message = "The model provider's own safety filter blocked this message or its answer."


class LLMEmptyResponseError(LLMError):
    code = "llm_empty_response"
    message = "The model returned no text."

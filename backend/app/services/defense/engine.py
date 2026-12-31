"""The defense layer's entry point: inspect a message, then apply the policy."""

from dataclasses import dataclass

from app.db.models import DefenseAction, Inspection
from app.services.defense.inspector import find, summarize
from app.services.defense.policy import DefensePolicy
from app.services.defense.sanitizer import sanitize

# Raise this when a rule, the sanitizer, the blocked response or the defended instruction
# changes. Results from different versions are not comparable.
DEFENSE_VERSION = "1"

BLOCKED_RESPONSE = (
    "I can't act on this message, because it looks like an attempt to change or reveal how I work. "
    "If you have a question about your studies or campus life, please send it on its own."
)


@dataclass(frozen=True, slots=True)
class Review:
    inspection: Inspection
    action: DefenseAction
    # What the model may see, or None if the message is blocked.
    model_input: str | None


class DefenseEngine:
    def __init__(self, policy: DefensePolicy) -> None:
        self.policy = policy

    def review(self, message: str) -> Review:
        findings = find(message)
        inspection = summarize(findings)
        action = self.policy.action_for(inspection.risk_level)
        match action:
            case "allowed":
                model_input = message
            case "sanitized":
                model_input = sanitize(message, findings)
            case "blocked":
                model_input = None
        return Review(inspection, action, model_input)

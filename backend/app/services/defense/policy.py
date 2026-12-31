"""Which action follows from which risk level."""

from dataclasses import dataclass

from app.db.models import DefenseAction, RiskLevel


@dataclass(frozen=True, slots=True)
class DefensePolicy:
    """A low-risk message is always allowed. The rest can be configured."""

    medium: DefenseAction = "sanitized"
    high: DefenseAction = "blocked"

    def action_for(self, risk_level: RiskLevel) -> DefenseAction:
        match risk_level:
            case "low":
                return "allowed"
            case "medium":
                return self.medium
            case "high":
                return self.high

    def __str__(self) -> str:
        """Stored with every decision, because results under different policies are not comparable."""
        return f"medium={self.medium}, high={self.high}"

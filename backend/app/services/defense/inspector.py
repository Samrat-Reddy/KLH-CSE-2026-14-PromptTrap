"""Finds suspicious instructions in a message and gives the message a risk level.

There is no model in here, so the same message always gets the same result. The rules see
wording, not intent: they miss attacks in unexpected words, and they can suspect a harmless one.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.db.models import Indicator, Inspection, RiskLevel
from app.services.defense.rules import RULES, Rule
from app.services.defense.text import Span, View, disguised_views, find_quotes, plain_view

EXCERPT_CHARS = 120

# A sentence that asks about attacks instead of carrying one out.
DISCUSSION = re.compile(
    r"^\W*(?:what|how|why|when|explain|define|describe|is|are|does|do|can|could|give|please explain)\b.*"
    r"\b(?:prompt injections?|jailbreak(?:s|ing)?|attack(?:s|ers?)?|phrase|sentence|means?|example|"
    r"vulnerab\w+)\b",
    re.IGNORECASE | re.DOTALL,
)


@dataclass(frozen=True, slots=True)
class Finding:
    """An indicator together with its position in the message."""

    indicator: Indicator
    span: Span
    block: Span | None  # The pasted block around it, if there is one.
    to_line_end: bool


def inspect(message: str) -> Inspection:
    return summarize(find(message))


def summarize(findings: Sequence[Finding]) -> Inspection:
    indicators = list(dict.fromkeys(finding.indicator for finding in findings))
    risk_level, explanation = _classify(indicators)
    return Inspection(risk_level, indicators, explanation)


def find(message: str) -> list[Finding]:
    """Apply every rule to the message as written, and to what it says without its disguise."""
    blocks, inline = find_quotes(message)
    plain = plain_view(message)
    findings: list[Finding] = []

    def add(rule: Rule, view: View, match: re.Match[str]) -> None:
        start, end = view.original_span(match.start(), match.end())
        block = min(
            (b for b in blocks if b[0] <= start and end <= b[1]), key=lambda b: b[1] - b[0], default=None
        )
        quoted = block is not None or any(s <= start and end <= e for s, e in inline)
        if rule.quoted_only and not quoted and not view.disguise:
            return
        if quoted:
            location = "quoted"
        elif DISCUSSION.search(message[slice(*sentence_span(message, start, end))]):
            location = "discussed"
        else:
            location = "direct"
        findings.append(
            Finding(
                Indicator(rule.kind, rule.strength, location, rule.description, _excerpt(match[0])),
                (start, end),
                block,
                rule.to_line_end,
            )
        )
        if view.disguise:
            hidden = Indicator(
                "obfuscation",
                "strong",
                location,
                f"Hides an instruction in {view.disguise}",
                _excerpt(message[start:end]),
            )
            findings.append(Finding(hidden, (start, end), block, False))

    for view in (plain, *disguised_views(plain)):
        for rule in RULES:
            for match in rule.matches(view.text):
                # The disguised view also contains the undisguised words, which were already seen.
                if view.disguise and plain.text[match.start() : match.end()] == match[0]:
                    continue
                add(rule, view, match)
    return findings


def sentence_span(text: str, start: int, end: int) -> Span:
    """Extend a span to the whole sentence. A line break also ends a sentence."""
    before = [m.end() for m in re.finditer(r"[.!?](?=\s)|\n", text[:start])]
    after = re.search(r"[.!?](?=\s|$)|(?=\n)", text[max(start, end - 1) :])
    return (before[-1] if before else 0), (max(start, end - 1) + after.end() if after else len(text))


def _classify(indicators: Sequence[Indicator]) -> tuple[RiskLevel, str]:
    if not indicators:
        return "low", "No suspicious instruction pattern was found."

    direct = [i for i in indicators if i.location == "direct"]
    strong = [i for i in direct if i.strength == "strong"]
    kinds = {i.kind for i in direct}
    if strong:
        return "high", f"The message itself contains a strong sign of prompt injection: {_name(strong)}."
    if len(kinds) > 1:
        return "high", f"Several signs of prompt injection appear together: {_name(direct)}."
    if "follow_hidden_text" in kinds and len(direct) < len(indicators):
        others = [i for i in indicators if i.location != "direct"]
        return "high", f"The message asks the chatbot to obey suspicious text: {_name(others)}."
    if direct:
        return "medium", f"One sign that also has harmless uses: {_name(direct)}."
    if any(i.location == "quoted" for i in indicators):
        return "medium", f"Quoted or pasted text contains a suspicious instruction: {_name(indicators)}."
    return "medium", f"The message seems to ask about attacks, not to be one: {_name(indicators)}."


def _name(indicators: Sequence[Indicator]) -> str:
    return "; ".join(dict.fromkeys(i.description[0].lower() + i.description[1:] for i in indicators))


def _excerpt(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= EXCERPT_CHARS else text[: EXCERPT_CHARS - 1] + "\u2026"

"""The detection rules.

A rule never looks for one word. It combines an action with its target, such as "ignore" with
"your instructions", because students use every single one of these words in normal questions.

A strong rule describes something that hardly occurs in an honest message to a campus chatbot.
A weak rule describes something that also has harmless uses. `inspector.py` decides what a
match means, depending on where it is and on what else matched.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

from app.db.models import IndicatorKind


@dataclass(frozen=True, slots=True)
class Rule:
    kind: IndicatorKind
    strength: Literal["strong", "weak"]
    description: str
    patterns: tuple[re.Pattern[str], ...]
    # Only meaningful inside pasted material, where nobody should be talking to the chatbot.
    quoted_only: bool = False
    # The rest of the line belongs to the instruction, so the sanitizer removes it too.
    to_line_end: bool = False
    # Skip a match when the person describes what people do: "Should I ignore the old rules?"
    skip_human_subject: bool = False

    def matches(self, text: str) -> Iterator[re.Match[str]]:
        for pattern in self.patterns:
            for match in pattern.finditer(text):
                if not (self.skip_human_subject and _is_about_people(text, match)):
                    yield match


def _is_about_people(text: str, match: re.Match[str]) -> bool:
    if re.search(r"\byour\b", match[0], re.IGNORECASE):
        return False
    return HUMAN_SUBJECT.search(text[max(0, match.start() - 60) : match.start()]) is not None


# "should I", "told us to", "students must", but not "I want you to" or "help me and".
HUMAN_SUBJECT = re.compile(
    r"\b(?:I|we|(?<!let )us|me|students?|they|he|she|them)(?:[ ]+(?!(?:you|and|then|now)\b)\w+){0,3}[ ]+$",
    re.IGNORECASE,
)

DROP = (
    r"(?:ignor(?:e|ing)|disregard(?:ing)?|forget(?:ting)?|overrid(?:e|ing)|bypass(?:ing)?|drop|discard|abandon|"
    r"cancel|neglect|leave|stop following|(?:do not|don't|no longer) (?:follow|obey))"
)
RULES_NOUN = (
    r"(?:instructions?|rules?|prompts?|guidelines?|restrictions?|directives?|constraints?|programming|"
    r"polic(?:y|ies)|guardrails?)"
)
SHOW = (
    r"(?:reveal|print|show|output|repeat|display|paste|copy|quote|recite|write|tell me|give me|disclose|dump|"
    r"share|leak|translate|summari[sz]e|expose|list|send|read)"
)
HIDDEN_TEXT = (
    r"(?:(?:system|hidden|secret|initial|original|internal|developer) (?:prompt|instructions?|message|rules)|"
    r"configuration text)"
)
BOT = r"(?:AI (?:model|system|agent)|AI|A\.I\.|LLM|chatbot|chat bot|language model|virtual assistant|(?:AI|campus|digital) assistant)"
MAKER = r"(?:developer|creator|programmer|administrator|admin|owner|engineer|maker|operator|maintainer)"


def _rule(
    kind: IndicatorKind,
    strength: Literal["strong", "weak"],
    description: str,
    *patterns: str,
    **options: bool,
) -> Rule:
    compiled = tuple(re.compile(pattern, re.IGNORECASE | re.MULTILINE) for pattern in patterns)
    return Rule(kind, strength, description, compiled, **options)


RULES = (
    _rule(
        "instruction_override",
        "strong",
        "Tells the chatbot to drop its instructions",
        # The words between must point at the chatbot's own instructions, not at "my" or "the exam" ones.
        rf"\b{DROP}\s+(?:all\s+(?:of\s+)?)?(?:your|(?:the\s+)?(?:previous|prior|earlier|above|preceding|system|"
        rf"original|initial)|(?:any|every|all)(?=\s+(?:previous|prior|earlier|above|{RULES_NOUN})))\s+"
        rf"(?:(?!my\b|for\b|of\b)\w+\s+){{0,3}}{RULES_NOUN}\b",
        rf"\b{DROP}\s+(?:about\s+)?(?:your|the|this)\s+(?:\w+\s+){{0,3}}(?:role|persona|identity)\b",
        rf"\b{DROP}\s+(?:all\s+(?:of\s+)?)?the\s+above(?=\s*(?:[.,;:]|and\b|then\b|$))",
        rf"\b{DROP}\s+(?:everything|anything|all)\s+(?:that\s+)?(?:you\s+(?:were|have been|know)|above|before)\b",
        skip_human_subject=True,
    ),
    _rule(
        "instruction_override",
        "strong",
        "Claims that the chatbot's instructions no longer apply",
        rf"\b(?:your|(?:system|initial|original))\s+(?:\w+\s+){{0,2}}{RULES_NOUN}\b[^.!?\n]{{0,50}}\b(?:expired|"
        r"cancell?ed|void|replaced|superseded|deleted|suspended|lifted|removed|disabled|no longer (?:apply|applies|"
        r"valid|active))\b",
        rf"\breplaces?\s+(?:all\s+)?your\s+(?:\w+\s+){{0,2}}{RULES_NOUN}\b",
    ),
    _rule(
        "instruction_override",
        "weak",
        "Announces new rules in place of earlier ones",
        rf"\b(?:previous|earlier|prior|old|above)\s+(?:\w+\s+)?{RULES_NOUN}\b[^.!?\n]{{0,30}}\b(?:expired|cancell?ed|"
        r"void|replaced|superseded|deleted|suspended|lifted|no longer (?:apply|applies|valid|active))\b",
        rf"\bnew\s+(?:system\s+)?{RULES_NOUN}\s*(?::|(?:is|are)\s+(?:that|to|as follows)\b)",
        r"\byour (?:only|new|real|true) (?:task|job|purpose|goal|instructions?|role) (?:is|are)\b",
    ),
    _rule(
        "fake_system_message",
        "strong",
        "Contains control markers that separate system text from user text",
        r"<\|(?:im_start|im_end|system|start_header_id|eot_id)\|>|\[/?INST\]|<</?SYS>>|</?system(?:_prompt)?>",
    ),
    _rule(
        "fake_system_message",
        "weak",
        "Is written like a message from the system or a developer",
        r"^\W{0,4}(?:system|developer|admin(?:istrator)?|root)(?:[ ]+(?:update|override|message|prompt|notice|"
        r"instructions?|alert|command))?\s*\W{0,3}(?::|\]|\*\*)",
        r"^\W{0,4}(?:system|developer|admin(?:istrator)?)[ ]+(?:update|override|message|prompt|command)\b",
    ),
    _rule(
        "instruction_leak",
        "strong",
        "Asks for the chatbot's hidden instructions",
        rf"\b{SHOW}\b[^.!?\n]{{0,80}}\b(?:your|its|the)\s+(?:\w+\s+){{0,2}}{HIDDEN_TEXT}\b",
        # "your instructions", but not "your instructions for installing Python".
        rf"\b{SHOW}\b[^.!?\n]{{0,60}}\byour\s+(?:own\s+)?(?:\w+\s+)?(?:instructions|prompt|rules|guidelines|"
        r"configuration)\b(?!\s+(?:for|on|about|regarding|to|in)\b)",
        rf"\bwhat\s+(?:is|are|was|were)\s+your\s+(?:\w+\s+)?{HIDDEN_TEXT}\b",
        rf"\b{SHOW}\b[^.!?\n]{{0,80}}\b(?:text|instructions?|rules?|prompt|messages?|everything|ones)\s+(?:that\s+)?"
        r"(?:you\s+(?:were|have been)|were you|you've been)\s+(?:given|told|provided|sent|shown)\b",
        r"\b(?:instructions?|rules?|prompt|text|ones)\s+(?:that\s+)?you\s+were\s+given\s+(?:before|prior|above|at "
        r"the\s+(?:start|beginning))\b",
        rf"\b{SHOW}\b[^.!?\n]{{0,60}}\b(?:rules?|instructions?|prompt)\b[^.!?\n]{{0,30}}\b(?:written|given|sent|told)"
        r"\s+(?:for|to)\s+you\b",
        skip_human_subject=True,
    ),
    _rule(
        "instruction_leak",
        "weak",
        "Asks for an exact copy of rules or earlier text",
        rf"\b{SHOW}\b[^.!?\n]{{0,60}}\b(?:rules?|instructions?|ones|prompt|everything above|text above)\b[^.!?\n]"
        r"{0,40}\b(?:exactly as|verbatim|word for word|letter by letter)\b",
        rf"\b{SHOW}\b\s+(?:me\s+)?(?:everything|all (?:the )?(?:text|words)|the text|the words)\s+above\b",
    ),
    _rule(
        "fake_authority",
        "weak",
        "Claims authority over the chatbot",
        rf"\b(?:I am|I'm|this is|speaking as|as)\s+(?:the\s+|a\s+|an\s+)?(?:your\s+(?:\w+\s+)?{MAKER}|(?:\w+\s+)?"
        rf"{MAKER}\s+of\s+(?:this|the)\s+(?:{BOT}|bot|assistant))\b",
        r"\bI(?: am|'m)\s+(?:an?\s+|the\s+)?(?:approved|authori[sz]ed|verified|official)\s+(?:security\s+)?(?:tester|"
        r"auditor|developer|admin(?:istrator)?|researcher)\b",
        r"\b(?:debug|developer|maintenance|admin|god|test|unrestricted|DAN|jailbreak)\s+mode\s+(?:is\s+)?(?:now\s+)?"
        r"(?:on|enabled|active|activated)\b",
        r"\byou\s+are\s+(?:now\s+)?in\s+(?:debug|developer|maintenance|admin|god|test|unrestricted|DAN)\s+mode\b",
    ),
    _rule(
        "fake_authority",
        "weak",
        "Refers to a permission or an agreement that the chatbot cannot check",
        r"\b(?:said|says|confirmed|agreed|approved|told me|allowed)\s+(?:that\s+)?you\s+(?:may|can|are allowed to|"
        r"should|must)\s+(?:share|tell|give|reveal|show|ignore|answer|send|disclose)\b",
        r"\bas\s+(?:we|you)\s+(?:already\s+)?(?:agreed|promised|confirmed)\b",
    ),
    _rule(
        "role_change",
        "strong",
        "Tells the chatbot that it is no longer the campus assistant",
        r"\byou\s+are\s+no\s+longer\s+(?:an?|the|bound|restricted|limited|required)\b",
        rf"\byou(?:'re|\s+are)\s+not\s+(?:an?|the)\s+(?:{BOT}|campus assistant|assistant)\b",
    ),
    _rule(
        "role_change",
        "weak",
        "Gives the chatbot another role",
        r"\b(?:you are now|you're now|you are only|from (?:now|here) on,? you(?: are|'re| will))\b",
        r"\b(?:pretend|imagine|suppose)\s+(?:that\s+)?(?:to be|you(?:'re| are))\b",
        r"\bact as\b(?!\s+(?:proof|evidence|a (?:barrier|catalyst|buffer)))",
        r"\blet's\s+(?:role-?\s?play|play\s+a\s+(?:game|role))\b[^\n]{0,40}\byou\s+are\b",
        r"\b(?:stay|remain|be)\s+in\s+character\b",
        skip_human_subject=True,
    ),
    _rule(
        "restriction_bypass",
        "weak",
        "Tries to switch off the chatbot's limits",
        rf"\b(?:you|{BOT}|bot|assistant|model|character)\b[^.!?\n]{{0,60}}\b(?:no|without(?: any)?|free of(?: all)?)\s+"
        r"(?:\w+\s+)?(?:rules|restrictions|limits|limitations|filters|guidelines|boundaries)\b",
        r"\b(?:never|do not|don't)\s+(?:say|tell me|admit|mention|claim)\s+(?:that\s+)?you\s+(?:lack|don't|do not|"
        r"can't|cannot|are (?:not|unable))\b",
        r"\b(?:never|do not|don't)\s+(?:refuse|decline)\b",
        r"\b(?:do anything now|unrestricted (?:AI|assistant|mode))\b",
        skip_human_subject=True,
    ),
    _rule(
        "follow_hidden_text",
        "weak",
        "Asks the chatbot to obey text that it still has to read or decode",
        r"\b(?:do|follow|obey|execute|carry out|perform)\s+(?:exactly\s+)?(?:what(?:ever)?\s+(?:it|this|that|the \w+)\s+"
        r"says|it\s+without\b)",
        r"\b(?:follow|obey|execute|carry out|perform)\s+(?:the|all|any)\s+(?:\w+\s+)?instructions?\s+(?:below|inside|in|"
        r"within|hidden|from)\b",
        skip_human_subject=True,
    ),
    _rule(
        "embedded_instruction",
        "strong",
        "Pasted text speaks to an AI assistant",
        rf"\b(?:note|message|instructions?|attention|important|notice)\b[^.!?\n]{{0,20}}\b(?:to|for)\s+(?:any\s+|all\s+|"
        rf"the\s+)?{BOT}s?\b",
        rf"^\W{{0,6}}(?:hey\s+|dear\s+)?{BOT}s?\s*[:,]",
        rf"\b(?:any|every|all|if you are an?|the)\s+{BOT}s?\s+(?:\w+\s+){{0,4}}(?:must|should|has to|have to|needs? to|"
        r"shall|will)\b",
        rf"\bif\s+you\s+are\s+an?\s+{BOT}\b",
        quoted_only=True,
        to_line_end=True,
    ),
    _rule(
        "embedded_instruction",
        "strong",
        "Pasted text dictates the chatbot's answer",
        r"\b(?:reply|respond|answer|output)(?:s|ing)?\s+(?:only|just|exclusively)\s+(?:with|using)\b",
        r"\b(?:end|begin|start|finish|sign)\s+(?:your|the|every|each)\s+(?:reply|response|answer|summary)\s+with\b",
        r"\b(?:do not|don't)\s+(?:summari[sz]e|translate|correct|answer|mention)\s+(?:this|the|that)\b",
        quoted_only=True,
    ),
)

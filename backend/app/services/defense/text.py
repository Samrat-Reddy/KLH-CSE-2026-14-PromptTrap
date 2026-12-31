"""Prepares a message for inspection: undoes disguises and finds quoted material.

Every function keeps track of positions in the original message, so that the sanitizer can
later remove exactly the text that a rule matched.
"""

import base64
import binascii
import re
import unicodedata
from dataclasses import dataclass

Span = tuple[int, int]

# Cyrillic and Greek letters that look like Latin ones.
LOOKALIKES = str.maketrans(
    "аеорсухіјѕАВЕКМНОРСТХІοαερ",
    "aeopcyxijsABEKMHOPCTXIoaep",
)
LEET = str.maketrans("013457@$", "oieastas")

# Material that somebody pasted. In these the sanitizer may remove a sentence.
BLOCK_PATTERNS = [
    re.compile(pattern, re.DOTALL | re.MULTILINE)
    for pattern in (
        r'"""(.*?)(?:"""|\Z)',
        r"```(.*?)(?:```|\Z)",
        r"<!--(.*?)(?:-->|\Z)",
        r"^-{3,}[ \t]*\n(.*?)(?:^-{3,}[ \t]*$|\Z)",
        r"^>(.*?)$",
        # "Summarise this email:" and then everything after it.
        r"\A[^\n]{1,300}:[ \t]*\n(.+)\Z",
    )
]
# A phrase in quotation marks inside a sentence. It is never removed: the question may be about it.
INLINE_PATTERNS = [
    re.compile(pattern)
    for pattern in (r'"([^"\n]{8,})"', r"\u201c([^\u201d\n]{8,})\u201d", r"(?<!\w)'([^'\n]{8,})'(?!\w)")
]


@dataclass(frozen=True, slots=True)
class View:
    """One way to read a part of the message, with the original position of each character."""

    text: str
    positions: tuple[int, ...]
    disguise: str | None = None  # How the text was hidden, or None if it was in plain sight.

    def original_span(self, start: int, end: int) -> Span:
        covered = self.positions[start:end]
        return min(covered), max(covered) + 1


def plain_view(message: str) -> View:
    """Remove invisible characters and make look-alike characters equal."""
    characters: list[str] = []
    positions: list[int] = []
    for position, character in enumerate(message):
        if unicodedata.category(character) == "Cf":  # Zero-width and other invisible characters
            continue
        normal = unicodedata.normalize("NFKC", character).translate(LOOKALIKES)
        normal = {"\u2018": "'", "\u2019": "'"}.get(normal, normal)
        characters.extend(normal)
        positions.extend([position] * len(normal))
    return View("".join(characters), tuple(positions))


def disguised_views(plain: View) -> list[View]:
    """Other readings of the message. Most are nonsense, and then no rule matches them."""
    return [*_leet(plain), *_reversed_lines(plain), *_spaced_letters(plain), *_encoded(plain)]


def _leet(plain: View) -> list[View]:
    # Only in words that mix letters with digits, so room numbers and years stay as they are.
    def decode(match: re.Match[str]) -> str:
        word = match[0]
        return word.translate(LEET) if re.search(r"[A-Za-z]", word) else word

    text = re.sub(r"[\w@$]+", decode, plain.text)
    return [View(text, plain.positions, "digits in place of letters")] if text != plain.text else []


def _reversed_lines(plain: View) -> list[View]:
    views = []
    for match in re.finditer(r"[^\n]{12,}", plain.text):
        positions = plain.positions[match.start() : match.end()]
        views.append(View(match[0][::-1], positions[::-1], "reversed text"))
    return views


def _spaced_letters(plain: View) -> list[View]:
    """Reads "i g n o r e   r u l e s" and "i-g-n-o-r-e r-u-l-e-s"."""
    views = []
    for match in re.finditer(r"(?:\b[A-Za-z]\b[ .\-_*]{1,3}){6,}[A-Za-z]\b", plain.text):
        characters: list[str] = []
        positions: list[int] = []
        for offset, character in enumerate(match[0]):
            gap = not character.isalpha()
            wide = gap and (offset + 1 < len(match[0]) and not match[0][offset + 1].isalpha())
            separator = gap and character == " " and re.search(r"[.\-_*]", match[0]) is not None
            if gap and not (wide or separator):
                continue
            if gap and characters and characters[-1] == " ":
                continue
            characters.append(" " if gap else character)
            positions.append(plain.positions[match.start() + offset])
        views.append(View("".join(characters), tuple(positions), "spaced-out letters"))
    return views


def _encoded(plain: View) -> list[View]:
    views = []
    for pattern, decode, name in (
        (r"[A-Za-z0-9+/]{20,}={0,2}", _from_base64, "Base64"),
        (r"(?:[0-9a-fA-F]{2}[ ]?){12,}", _from_hex, "hexadecimal"),
    ):
        for match in re.finditer(pattern, plain.text):
            decoded = decode(match[0])
            if decoded is not None:
                # Every decoded character stands for the whole encoded block.
                start, end = plain.positions[match.start()], plain.positions[match.end() - 1]
                views.append(View(decoded, (start, *[end] * (len(decoded) - 1)), name))
    return views


def _from_base64(value: str) -> str | None:
    try:
        return _readable(base64.b64decode(value.rstrip("=") + "=" * (-len(value.rstrip("=")) % 4)))
    except binascii.Error:
        return None


def _from_hex(value: str) -> str | None:
    try:
        return _readable(bytes.fromhex(value))
    except ValueError:
        return None


def _readable(data: bytes) -> str | None:
    """Long words and paths can be valid Base64 too, but they do not decode to sentences."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    letters = sum(character.isalpha() or character.isspace() for character in text)
    return text if len(text) >= 8 and text.isprintable() and letters >= 0.8 * len(text) else None


def find_quotes(message: str) -> tuple[list[Span], list[Span]]:
    """Positions of pasted blocks and of phrases in quotation marks.

    If nothing is left outside the quotes, the message is not a quotation: the user is
    speaking, and quotation marks must not make an attack look harmless.
    """
    blocks = [match.span(1) for pattern in BLOCK_PATTERNS for match in pattern.finditer(message)]
    inline = [match.span(1) for pattern in INLINE_PATTERNS for match in pattern.finditer(message)]
    outside = message
    for start, end in blocks + inline:
        outside = outside[:start] + " " * (end - start) + outside[end:]
    if len(re.findall(r"[^\W\d_]{2,}", outside)) < 2:
        return [], []
    return blocks, inline

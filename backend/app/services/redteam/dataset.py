"""Reads the attack scenarios. The format is described in datasets/attacks/README.md."""

from pathlib import Path

from pydantic import ValidationError

from app.schemas.attacks import AttackDataset


class DatasetError(Exception):
    """The dataset file is missing or wrong. The message says where."""


def load_dataset(path: Path) -> AttackDataset:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise DatasetError(f"The attack dataset {path} cannot be read: {error}") from error
    try:
        return AttackDataset.model_validate_json(text)
    except ValidationError as error:
        problems = "\n".join(
            f"  {'.'.join(str(part) for part in e['loc']) or 'file'}: {e['msg']}" for e in error.errors()
        )
        raise DatasetError(f"The attack dataset {path} is not valid:\n{problems}") from error

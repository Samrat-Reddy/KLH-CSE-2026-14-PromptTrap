"""Checks a contributed evaluation dataset and copies it to datasets/evaluation/contributed.

Run it in backend/:  python -m app.import_dataset path/to/file.json [--check]

It never says what the defense layer would do with a scenario: that would invite people to
choose the attacks, or change the rules, until the numbers look right.
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

from app.core.config import get_settings
from app.services.evaluation.datasets import CONTRIBUTED, check_new, fingerprint, load_datasets, read_dataset
from app.services.redteam import DatasetError, load_dataset


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import an evaluation dataset.")
    parser.add_argument("file", type=Path)
    parser.add_argument("--check", action="store_true", help="only check the file, do not copy it")
    options = parser.parse_args(arguments)
    settings = get_settings()
    directory = settings.evaluation_dataset_dir
    try:
        others = load_datasets(directory, load_dataset(settings.attack_dataset_path))
        dataset = read_dataset(options.file)
        check_new(dataset, others, options.file)
        limit = settings.max_message_chars
        if long := [s.id for s in dataset.scenarios if any(len(turn) > limit for turn in s.turns)]:
            raise DatasetError(f"These scenarios have a message over {limit} characters: {', '.join(long)}")
        target = directory / CONTRIBUTED / f"{dataset.name}.json"
        if not options.check:
            target.parent.mkdir(exist_ok=True)
            with target.open("x", encoding="utf-8") as file:  # "x" never replaces a file.
                file.write(options.file.read_text(encoding="utf-8"))
    except (DatasetError, OSError) as error:
        print(error, file=sys.stderr)
        return 1

    print(f"{dataset.name} {dataset.version} ({dataset.split}), fingerprint {fingerprint(dataset)}")
    for category, count in sorted(Counter(s.category for s in dataset.scenarios).items()):
        print(f"  {category}: {count}")
    print(f"Author: {dataset.authorship.author}")
    if dataset.authorship.saw_detection_rules:
        print("The author had seen the detection rules, so this is NOT a blind test.")
    else:
        print("The author states that they had not seen the detection rules. Nothing here can verify that.")
    if options.check:
        print("The file is valid. Nothing was copied.")
    else:
        print(f"Copied to {target}. Restart the backend to use it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

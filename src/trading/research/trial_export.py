"""Copy the trial log to text files, one for each trial, to be kept in the private repository.

The copy guards the number of trials: if the log was lost or changed, the next export fails.
"""

import json
from pathlib import Path

from trading.research.trials import TrialLog


def export_trials(log: TrialLog, folder: Path) -> int:
    """Write trials that are not there yet and compare the rest. Returns how many are new."""
    folder.mkdir(parents=True, exist_ok=True)
    known = {path.name for path in folder.glob("*.json")}
    new = 0
    for record in log.records():
        name = f"{record['trial']['id']:06}.json"
        text = json.dumps(record) + "\n"
        path = folder / name
        if name not in known:
            with path.open("x", encoding="utf-8") as file:
                file.write(text)
            new += 1
        elif path.read_text(encoding="utf-8") != text:
            raise ValueError(f"{path} differs from the trial log")
        known.discard(name)
    if known:
        raise ValueError(f"{len(known)} exported trials are missing from the trial log: {folder}")
    return new

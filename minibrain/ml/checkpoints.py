import re
import shutil
from pathlib import Path

SAVED = "train.checkpoint"
PAUSED = "train.paused"
STATE_FILE = "trainer_state.json"
FOLDER = re.compile(r"^checkpoint-(\d+)$")


def step_of(folder: Path) -> int | None:
    match = FOLDER.match(folder.name)
    return int(match.group(1)) if match else None


def saved_steps(checkpoints: Path) -> list[tuple[int, Path]]:
    if not checkpoints.is_dir():
        return []
    found = ((step_of(entry), entry) for entry in checkpoints.iterdir() if entry.is_dir())
    return sorted((step, entry) for step, entry in found if step is not None)


def resume_point(checkpoints: Path) -> Path | None:
    latest: Path | None = None
    for _, folder in saved_steps(checkpoints):
        if (folder / STATE_FILE).is_file():
            latest = folder
        else:
            shutil.rmtree(folder, ignore_errors=True)
    return latest

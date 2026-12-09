import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).parent.parent


def wheel_stage_files() -> set[str]:
    stage = (ROOT / "Dockerfile").read_text().split("AS wheel-build", 1)[1].split("\nFROM ", 1)[0]
    copied = re.findall(r"^COPY (?!--from)(.+) \./$", stage, flags=re.MULTILINE)
    return {name.replace("[d]", "d") for line in copied for name in line.split()}


def test_the_image_builds_the_wheel_from_every_file_its_metadata_names() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    named = {project["readme"], "pyproject.toml", "hatch_build.py"}
    allowed = {line[1:] for line in (ROOT / ".dockerignore").read_text().splitlines() if line.startswith("!")}
    assert named <= wheel_stage_files()
    assert named <= allowed

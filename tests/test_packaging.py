import tomllib
from pathlib import Path

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[1]


def requirements(path):
    return [Requirement(line.split("#", 1)[0].strip()) for line in path.read_text().splitlines()
            if line.strip() and not line.lstrip().startswith(("#", "-r", "--"))]


def test_project_dependencies_match_requirement_files():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert {str(Requirement(r)) for r in project["dependencies"]} == {
        str(r) for r in requirements(ROOT / "requirements.txt")}
    assert {str(Requirement(r)) for r in project["optional-dependencies"]["dev"]} == {
        str(r) for r in requirements(ROOT / "requirements-dev.txt")}
    assert project["scripts"]["radriskmap"] == "radriskmap.gui.app:main"
    assert project["requires-python"] == ">=3.12"


def test_executable_lock_is_fully_pinned_and_satisfies_ranges():
    locked = requirements(ROOT / "requirements-lock.txt")
    assert locked
    versions = {}
    for req in locked:
        assert len(list(req.specifier)) == 1
        pin = next(iter(req.specifier))
        assert pin.operator == "==" and "*" not in pin.version
        versions[req.name.lower()] = pin.version
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    for raw in project["dependencies"] + project["optional-dependencies"]["build"]:
        req = Requirement(raw)
        assert versions[req.name.lower()] in req.specifier

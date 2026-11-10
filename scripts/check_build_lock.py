"""Refuse executable builds with an environment that differs from the checked-in lock."""
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from packaging.requirements import Requirement


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    mismatches = []
    for line in (root / "requirements-lock.txt").read_text(encoding="utf-8").splitlines():
        raw = line.split("#", 1)[0].strip()
        if not raw or raw.startswith("--"):
            continue
        requirement = Requirement(raw)
        if requirement.marker and not requirement.marker.evaluate():
            continue
        try:
            found = version(requirement.name)
        except PackageNotFoundError:
            found = "missing"
        if found == "missing" or found not in requirement.specifier:
            mismatches.append(f"{requirement}: installed {found}")
    if mismatches:
        print("Executable build dependencies differ from requirements-lock.txt:")
        print("\n".join(mismatches))
        print("Install with: python -m pip install -r requirements-lock.txt")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Check host source boundaries and third-party inventory metadata."""

import argparse
import json
from pathlib import Path, PurePosixPath
import re

ROOT = Path(__file__).resolve().parents[1]
INCLUDE = re.compile(r'^\s*#\s*include\s*[<"]([^>"]+)[>"]', re.MULTILINE)
SOURCE_SUFFIXES = {".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".rs"}


def check_boundaries(root):
    errors = []
    firmware = (root / "firmware").resolve()
    for path in sorted((root / "core").rglob("*")):
        if not path.is_file():
            continue
        if path.suffix not in SOURCE_SUFFIXES and path.name != "CMakeLists.txt" and path.suffix != ".cmake":
            continue
        contents = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
        if path.suffix in SOURCE_SUFFIXES - {".rs"}:
            references = INCLUDE.findall(contents)
        else:
            references = re.findall(r'["\x27]([^"\x27\n]+)["\x27]|([^\s()"\x27]+)', contents)
            references = [quoted or bare for quoted, bare in references]
        for reference in references:
            normalized = reference.replace("\\", "/")
            candidates = [(base / normalized).resolve() for base in (root, path.parent)]
            if "firmware" in PurePosixPath(normalized).parts or any(
                candidate.is_relative_to(firmware) for candidate in candidates
            ):
                errors.append(f"{path.relative_to(root)}: forbidden core dependency {reference}")
    return errors


def check_inventory(path):
    inventory = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(inventory, dict) or inventory.get("schema_version") != 1 or not isinstance(inventory.get("components"), list):
        return ["expected inventory schema version 1 and a components array"]
    errors = []
    names = set()
    for index, component in enumerate(inventory["components"]):
        if not isinstance(component, dict):
            errors.append(f"component {index}: expected object")
            continue
        for key in ("name", "version", "license_spdx", "source", "scope"):
            if not isinstance(component.get(key), str) or not component[key].strip():
                errors.append(f"component {index}: missing {key}")
        name = component.get("name")
        if isinstance(name, str):
            if name in names:
                errors.append(f"component {index}: duplicate name {name}")
            names.add(name)
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    root = parser.parse_args().root.resolve()
    errors = check_boundaries(root) + check_inventory(root / "third_party/inventory.json")
    for error in errors:
        print(error)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())

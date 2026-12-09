"""Export and patch the pinned XCPlite source for the isolated host adapter."""
import argparse
from pathlib import Path
import subprocess

PIN = "52c3d13f96a64a144e66cdb567e86cfa95dbfb32"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    archive = subprocess.check_output(["git", "-C", str(args.checkout), "archive", PIN])
    subprocess.run(["tar", "-xf", "-"], cwd=args.output, input=archive, check=True)
    subprocess.run(["git", "apply", str(Path(__file__).with_name("readonly.patch").resolve())],
                   cwd=args.output, check=True)


if __name__ == "__main__":
    main()

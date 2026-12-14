"""Export and patch the pinned XCPlite source for the isolated host adapter."""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess

PIN = "52c3d13f96a64a144e66cdb567e86cfa95dbfb32"
PATCH_SHA256 = "926458deb787d660e4d2c2d90094834845827a202692113d945062f350f8bdfa"


def qualified_patch(patch):
    if sha256(patch).hexdigest() == PATCH_SHA256:
        return patch
    # Git normalizes the patch on a clean checkout, but the pinned xcpappl.c
    # has CRLF in its qualified hunk. Reconstruct the original bytes and
    # require the exact digest before applying any changes.
    result = []
    crlf_file = crlf_body = False
    for line in patch.splitlines(keepends=True):
        if line.startswith(b"diff --git "):
            crlf_file = line.startswith(b"diff --git a/src/xcpappl.c ")
            crlf_body = False
        elif line.startswith(b"@@ "):
            crlf_body = crlf_file
        elif crlf_body and line.endswith(b"\n") and not line.endswith(b"\r\n"):
            line = line[:-1] + b"\r\n"
        result.append(line)
    restored = b"".join(result)
    if sha256(restored).hexdigest() != PATCH_SHA256:
        raise ValueError("XCPlite patch does not match the qualified SHA-256")
    return restored


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    patch = qualified_patch(Path(__file__).with_name("readonly.patch").read_bytes())
    args.output.mkdir(parents=True, exist_ok=False)
    archive = subprocess.check_output(["git", "-C", str(args.checkout), "archive", PIN])
    subprocess.run(["tar", "-xf", "-"], cwd=args.output, input=archive, check=True)
    subprocess.run(["git", "apply", "-"], cwd=args.output, input=patch, check=True)


if __name__ == "__main__":
    main()

"""Validate and build the SAM package locally without deploying AWS resources."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    sam = shutil.which("sam")
    if not sam:
        print("AWS SAM CLI not found. Install SAM CLI before preparing the Lambda package.", file=sys.stderr)
        return 2
    commands = [
        [sam, "validate", "--lint", "--region", "ap-south-1", "--template-file", "template.yaml"],
        [sam, "build", "--use-container", "--template-file", "template.yaml"],
    ]
    for command in commands:
        result = subprocess.run(command, cwd=ROOT, check=False)
        if result.returncode:
            return result.returncode
    print("Preparation complete. No AWS resources were deployed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Publish the app to a Hugging Face Space (Docker SDK).

Assembles a clean build context (backend + frontend sources, the Space Dockerfile, start script and
Space card) in a temporary folder and uploads it in one commit. Secrets are never part of the upload:
.env files, local data, virtual environments and build output are excluded.

Usage (after `hf auth login`):
    python deploy/huggingface/push_space.py <user>/<space-name>
"""

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

from huggingface_hub import HfApi

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent

EXCLUDE = shutil.ignore_patterns(
    ".env",
    ".env.*",
    ".venv",
    "node_modules",
    ".next",
    "data",
    "prompts",
    "tests",
    "__pycache__",
    "*.pyc",
    ".ruff_cache",
    ".pytest_cache",
    "*.db",
    "*.tsbuildinfo",
    "next-env.d.ts",
)


def build_context(dest: Path) -> None:
    shutil.copytree(ROOT / "backend", dest / "backend", ignore=EXCLUDE)
    shutil.copytree(ROOT / "frontend", dest / "frontend", ignore=EXCLUDE)
    for name in ("Dockerfile", "start.sh", "README.md"):
        shutil.copy2(HERE / name, dest / name)
    # Belt and braces: refuse to upload anything that looks like a secrets file.
    leaked = [p for p in dest.rglob("*") if p.name == ".env" or (p.name.startswith(".env.") and p.name != ".env.example")]
    if leaked:
        sys.exit(f"Refusing to upload secrets files: {leaked}")
    # Shell scripts must keep Unix line endings to run in the container.
    start = dest / "start.sh"
    start.write_bytes(start.read_bytes().replace(b"\r\n", b"\n"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("repo_id", help="<user>/<space-name>")
    args = ap.parse_args()

    api = HfApi()
    api.create_repo(args.repo_id, repo_type="space", space_sdk="docker", private=False, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        ctx = Path(tmp)
        build_context(ctx)
        files = sum(1 for p in ctx.rglob("*") if p.is_file())
        print(f"Uploading {files} files to spaces/{args.repo_id} ...")
        api.upload_folder(
            folder_path=ctx,
            repo_id=args.repo_id,
            repo_type="space",
            commit_message="Deploy DocIntel",
        )
    print(f"Done: https://huggingface.co/spaces/{args.repo_id}")


if __name__ == "__main__":
    main()

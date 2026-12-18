"""Download pinned model files and verify them before use."""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from fetch_models import MARIAN, MARIAN_FILES, ROOT, fetch


def main():
    manifest = json.loads((HERE / "manifest.json").read_text())
    parser = argparse.ArgumentParser()
    parser.add_argument("models", nargs="+", choices=["opus", *manifest])
    args = parser.parse_args()
    for model in args.models:
        if model == "opus":
            for name, checksum in MARIAN_FILES.items():
                fetch(MARIAN, name, ROOT / "marian" / name, checksum)
            continue
        entry = manifest[model]
        repo = f"{entry['repo']}/resolve/{entry['revision']}"
        if "files" in entry:
            for name, checksum in entry["files"].items():
                fetch(repo, name, HERE / model / name, checksum)
        else:
            fetch(repo, entry["filename"], HERE / "weights" / f"{model}.gguf", entry["sha256"])


if __name__ == "__main__":
    main()

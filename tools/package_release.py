"""Create the submission ZIP while preserving dotfiles and excluding local state."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
DESTINATION = ROOT.parent / "RepoReady-submission.zip"
EXCLUDED_PARTS = {".git", ".qa", "__pycache__", "node_modules", "reports"}
EXCLUDED_NAMES = {".env", ".DS_Store"}


def included(path: Path) -> bool:
    relative = path.relative_to(ROOT)
    return not (set(relative.parts) & EXCLUDED_PARTS or path.name in EXCLUDED_NAMES or path.suffix in {".pyc", ".pyo"})


def main() -> None:
    files = sorted(path for path in ROOT.rglob("*") if path.is_file() and included(path))
    with ZipFile(DESTINATION, "w", ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, Path("repo-ready") / path.relative_to(ROOT))
    print(f"Created {DESTINATION} with {len(files)} files")


if __name__ == "__main__":
    main()

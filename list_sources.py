"""Print the title (first heading line) of each markdown file in data/."""
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"


def title_of(path: Path) -> str:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            return line.lstrip("#").strip()
    return "(no heading)"


def main() -> None:
    for path in sorted(DATA_DIR.glob("*.md")):
        print(f"{path.name}: {title_of(path)}")


if __name__ == "__main__":
    main()

"""Print the SHA-256 of the preregistration's exact bytes."""

from hashlib import sha256
from pathlib import Path

if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / "docs" / "PREREGISTRATION.md"
    print(sha256(path.read_bytes()).hexdigest())

"""Set or change the dashboard password.

Run it on the research machine, from the project root:

    python -m scripts.set_dashboard_password

It asks for the new password twice, without echoing it, and stores only a
salted scrypt hash in ``.env`` as ``DASHBOARD_PASSWORD_HASH``. Every other
line of ``.env`` is left exactly as it was. Restart the dashboard afterwards.

The password is never printed, logged or written anywhere.
"""

from __future__ import annotations

import getpass
import sys
from pathlib import Path
from typing import Final

from dipt.auth import MIN_PASSWORD_LENGTH, hash_password

_ENV_PATH: Final[Path] = Path(__file__).resolve().parents[1] / ".env"
_KEY: Final[str] = "DASHBOARD_PASSWORD_HASH"


def write_hash(env_path: Path, hashed: str) -> None:
    """Insert or replace the hash line in ``.env``, preserving the rest.

    The file is written to a temporary name and swapped into place, so an
    interruption cannot leave ``.env`` half written.

    Args:
        env_path: Path to the ``.env`` file. Created if it does not exist.
        hashed: The hash to store.
    """
    lines = (
        env_path.read_text(encoding="utf-8").splitlines()
        if env_path.exists()
        else []
    )
    entry = f"{_KEY}={hashed}"
    replaced = False
    for index, line in enumerate(lines):
        if line.strip().startswith(f"{_KEY}="):
            lines[index] = entry
            replaced = True
    if not replaced:
        lines.append(entry)

    temporary = env_path.with_name(env_path.name + ".tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temporary.replace(env_path)


def main() -> int:
    """Prompt for a password and store its hash.

    Returns:
        A process exit code.
    """
    print(f"Set the DIPT dashboard password (at least {MIN_PASSWORD_LENGTH} characters).")
    first = getpass.getpass("New password: ")
    if len(first) < MIN_PASSWORD_LENGTH:
        print(f"Too short. Use at least {MIN_PASSWORD_LENGTH} characters.")
        return 1
    second = getpass.getpass("Repeat it: ")
    if first != second:
        print("The two entries did not match. Nothing was changed.")
        return 1

    write_hash(_ENV_PATH, hash_password(first))
    print(f"Saved. Only a hash was written to {_ENV_PATH}.")
    print("Restart the dashboard for the new password to take effect.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

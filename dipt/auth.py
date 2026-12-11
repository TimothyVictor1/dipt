"""Password protection for the operator dashboard.

The dashboard can start pipeline runs, change the model each stage uses and
edit the prompts, so whoever can open it effectively operates the machine.
Once it is reachable from a phone over Tailscale, a password is required.

Only a salted scrypt hash is stored, in ``.env`` as
``DASHBOARD_PASSWORD_HASH``. It is created by
``python -m scripts.set_dashboard_password``, which asks for the password
interactively. The password itself is never written anywhere.

The dashboard fails closed: with no hash configured it refuses to open rather
than opening unprotected.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Final

#: scrypt cost parameters. n=2**15 takes roughly 50 to 100 ms here, slow
#: enough to make guessing expensive, quick enough not to annoy a person.
_N: Final[int] = 2**15
_R: Final[int] = 8
_P: Final[int] = 1
_KEY_BYTES: Final[int] = 32
_SALT_BYTES: Final[int] = 16
#: scrypt needs about 128 * n * r bytes; allow comfortable headroom.
_MAX_MEM: Final[int] = 64 * 1024 * 1024

MIN_PASSWORD_LENGTH: Final[int] = 12

_PREFIX: Final[str] = "scrypt"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def hash_password(password: str) -> str:
    """Return a salted scrypt hash suitable for storing in ``.env``.

    Args:
        password: The plain password.

    Returns:
        A string of the form ``scrypt$n$r$p$salt$key``.

    Raises:
        ValueError: If the password is shorter than the minimum.
    """
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"the password must be at least {MIN_PASSWORD_LENGTH} characters"
        )
    salt = secrets.token_bytes(_SALT_BYTES)
    key = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_N,
        r=_R,
        p=_P,
        maxmem=_MAX_MEM,
        dklen=_KEY_BYTES,
    )
    return f"{_PREFIX}${_N}${_R}${_P}${_b64(salt)}${_b64(key)}"


def verify_password(password: str, stored: str) -> bool:
    """Return whether ``password`` matches a stored hash.

    Never raises on malformed input: a broken hash simply matches nothing.
    The comparison is constant-time.

    Args:
        password: The attempt.
        stored: The value from ``.env``.

    Returns:
        ``True`` only on an exact match.
    """
    try:
        prefix, n, r, p, salt, key = stored.strip().split("$")
        if prefix != _PREFIX:
            return False
        expected = _unb64(key)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=_unb64(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            maxmem=_MAX_MEM,
            dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


@dataclass
class Lockout:
    """Slows down password guessing across every browser session.

    After ``max_failures`` wrong attempts within ``window_seconds``, every
    attempt is refused for ``lock_seconds``, whoever makes it. Held in the
    server process, so it survives a page reload but not a dashboard restart,
    which is acceptable: restarting needs access to the machine already.

    Attributes:
        max_failures: Wrong attempts allowed inside the window.
        window_seconds: How far back failures are counted.
        lock_seconds: How long the lock lasts once triggered.
    """

    max_failures: int = 5
    window_seconds: float = 15 * 60
    lock_seconds: float = 15 * 60
    _failures: list[float] = field(default_factory=list)
    _locked_until: float = 0.0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def seconds_remaining(self, now: float | None = None) -> float:
        """Return how long the lock still holds, or 0 if it does not."""
        now = time.monotonic() if now is None else now
        with self._lock:
            return max(0.0, self._locked_until - now)

    def record_failure(self, now: float | None = None) -> None:
        """Count a wrong attempt, locking once the limit is reached."""
        now = time.monotonic() if now is None else now
        with self._lock:
            self._failures = [
                t for t in self._failures if now - t < self.window_seconds
            ]
            self._failures.append(now)
            if len(self._failures) >= self.max_failures:
                self._locked_until = now + self.lock_seconds
                self._failures.clear()

    def record_success(self) -> None:
        """Clear the failure count after a correct password."""
        with self._lock:
            self._failures.clear()

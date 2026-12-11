"""Unit tests for :mod:`dipt.auth` and the password-setting script."""

from __future__ import annotations

import pytest

from dipt.auth import Lockout, hash_password, verify_password
from scripts.set_dashboard_password import write_hash

_PASSWORD = "correct horse battery"


def test_a_correct_password_verifies() -> None:
    assert verify_password(_PASSWORD, hash_password(_PASSWORD))


def test_a_wrong_password_does_not_verify() -> None:
    assert not verify_password("correct horse batterY", hash_password(_PASSWORD))


def test_hashes_are_salted() -> None:
    assert hash_password(_PASSWORD) != hash_password(_PASSWORD)


def test_the_password_is_not_in_the_hash() -> None:
    assert _PASSWORD not in hash_password(_PASSWORD)


def test_short_passwords_are_refused() -> None:
    with pytest.raises(ValueError, match="at least"):
        hash_password("short")


@pytest.mark.parametrize(
    "stored",
    ["", "garbage", "scrypt$1$2", "bcrypt$a$b$c$d$e", "scrypt$x$8$1$abc$def"],
)
def test_a_malformed_hash_matches_nothing_and_never_raises(stored: str) -> None:
    assert verify_password(_PASSWORD, stored) is False


def test_lockout_engages_after_repeated_failures() -> None:
    lockout = Lockout(max_failures=3, window_seconds=60, lock_seconds=300)
    for t in (0.0, 1.0, 2.0):
        lockout.record_failure(now=t)
    assert lockout.seconds_remaining(now=3.0) == pytest.approx(299.0)


def test_lockout_expires() -> None:
    lockout = Lockout(max_failures=1, window_seconds=60, lock_seconds=10)
    lockout.record_failure(now=0.0)
    assert lockout.seconds_remaining(now=11.0) == 0.0


def test_old_failures_fall_out_of_the_window() -> None:
    lockout = Lockout(max_failures=2, window_seconds=10, lock_seconds=300)
    lockout.record_failure(now=0.0)
    lockout.record_failure(now=100.0)
    assert lockout.seconds_remaining(now=101.0) == 0.0


def test_success_clears_the_count() -> None:
    lockout = Lockout(max_failures=2, window_seconds=60, lock_seconds=300)
    lockout.record_failure(now=0.0)
    lockout.record_success()
    lockout.record_failure(now=1.0)
    assert lockout.seconds_remaining(now=2.0) == 0.0


def test_write_hash_preserves_every_other_line(tmp_path) -> None:
    env = tmp_path / ".env"
    env.write_text("DB_PASSWORD=keepme\n# a comment\nLOG_LEVEL=INFO\n", encoding="utf-8")

    write_hash(env, "scrypt$first")
    write_hash(env, "scrypt$second")

    lines = env.read_text(encoding="utf-8").splitlines()
    assert lines[:3] == ["DB_PASSWORD=keepme", "# a comment", "LOG_LEVEL=INFO"]
    assert lines.count("DASHBOARD_PASSWORD_HASH=scrypt$second") == 1
    assert not any("scrypt$first" in line for line in lines)
    assert not (tmp_path / ".env.tmp").exists()


def test_write_hash_creates_a_missing_file(tmp_path) -> None:
    env = tmp_path / ".env"
    write_hash(env, "scrypt$x")
    assert env.read_text(encoding="utf-8") == "DASHBOARD_PASSWORD_HASH=scrypt$x\n"

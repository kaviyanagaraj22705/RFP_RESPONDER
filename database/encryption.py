"""Optional SQLCipher encryption at rest for the application database.

No custom cryptography: this only wires in SQLCipher (AES-256) via the `sqlcipher3` package. The key comes from the
DB_ENCRYPTION_KEY environment variable and is never stored by the app. Without a key the database stays a normal SQLite
file (protected only by file permissions and disk encryption such as BitLocker).
"""
from __future__ import annotations

import os
from pathlib import Path

PLAIN_HEADER = b"SQLite format 3\x00"


def available() -> bool:
    try:
        import sqlcipher3  # noqa: F401
        return True
    except ImportError:
        return False


def is_plain_sqlite(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(16) == PLAIN_HEADER
    except OSError:
        return False


def _quote(key: str) -> str:
    return key.replace("'", "''")


def connect(path: Path, key: str):
    import sqlcipher3
    con = sqlcipher3.connect(str(path), check_same_thread=False)
    con.execute(f"PRAGMA key = '{_quote(key)}'")
    return con


def encrypt_plain_database(path: Path, key: str) -> None:
    """Convert an existing plain SQLite file to an encrypted one (verified before the plain file is removed)."""
    import sqlcipher3
    tmp = path.with_suffix(".enc.tmp")
    tmp.unlink(missing_ok=True)
    con = sqlcipher3.connect(str(path))
    con.execute(f"ATTACH DATABASE '{tmp}' AS enc KEY '{_quote(key)}'")
    con.execute("SELECT sqlcipher_export('enc')")
    con.execute("DETACH DATABASE enc")
    con.close()
    check = connect(tmp, key)
    check.execute("SELECT count(*) FROM sqlite_master").fetchone()   # raises if the key/file is wrong
    check.close()
    path.unlink()
    tmp.rename(path)


def encryption_status(path: Path) -> str:
    if not path.exists():
        return "no database yet"
    if is_plain_sqlite(path):
        return "plain SQLite (not encrypted)"
    return "encrypted (SQLCipher)"


def key_from_env() -> str:
    return os.getenv("DB_ENCRYPTION_KEY", "")

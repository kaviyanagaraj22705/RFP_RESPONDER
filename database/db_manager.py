from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from config import settings
from database import encryption
from database.models import Base, AuditRow

_engine = None
_Session = None
_path = None


class DatabaseEncryptionError(RuntimeError):
    pass


def _migrate(engine):
    """Add columns introduced after a database was created (SQLite has no auto-migration)."""
    wanted = {"responses": {"refs_json": "TEXT DEFAULT '[]'"}, "reviews": {"sanitized_note": "TEXT DEFAULT ''", "sanitized_approved": "BOOLEAN DEFAULT 0",
                          "reviewer": "TEXT DEFAULT ''"}}
    with engine.begin() as c:
        for table, cols in wanted.items():
            have = {r[1] for r in c.execute(text(f"PRAGMA table_info({table})"))}
            for name, ddl in cols.items():
                if name not in have:
                    c.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


def _make_engine(path):
    key = settings.DB_ENCRYPTION_KEY
    if not key:
        if path.exists() and not encryption.is_plain_sqlite(path):
            raise DatabaseEncryptionError("The database is encrypted but DB_ENCRYPTION_KEY is not set.")
        return create_engine(f"sqlite:///{path}")
    if not encryption.available():
        raise DatabaseEncryptionError("DB_ENCRYPTION_KEY is set but the 'sqlcipher3-wheels' package is not installed.")
    if path.exists() and encryption.is_plain_sqlite(path):
        encryption.encrypt_plain_database(path, key)       # one-time conversion of an existing plain database
    return create_engine("sqlite://", creator=lambda: encryption.connect(path, key))


def _init():
    global _engine, _Session, _path
    if _engine is None or _path != settings.DB_PATH:
        settings.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        if _engine is not None:
            _engine.dispose()
        _engine = _make_engine(settings.DB_PATH)
        Base.metadata.create_all(_engine)
        _migrate(_engine)
        _Session = sessionmaker(bind=_engine, expire_on_commit=False)
        _path = settings.DB_PATH


@contextmanager
def session():
    _init()
    s = _Session()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def record_audit(event: str, doc_id: str = "", classification: str = "", status: str = "", run_id: str = "",
                 user: str = ""):
    """DB audit record (metadata only) + file log."""
    from utils import security_utils as su
    su.audit(event, document_id=doc_id, classification=classification, status=status, run_id=run_id, user=user)
    with session() as s:
        s.add(AuditRow(event=event, doc_id=doc_id, classification=classification, status=status, run_id=run_id))


def reset_for_tests():
    global _engine, _Session, _path
    if _engine is not None:
        _engine.dispose()
    _engine = _Session = _path = None

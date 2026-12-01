"""SQLAlchemy models. No raw confidential text is ever stored here (metadata only)."""
from datetime import datetime, timezone

from sqlalchemy import Column, Integer, String, Text, DateTime, Float, Boolean
from sqlalchemy.orm import declarative_base

Base = declarative_base()


def _now():
    return datetime.now(timezone.utc)


class Document(Base):
    """Registered knowledge document (metadata only)."""
    __tablename__ = "documents"
    doc_id = Column(String(40), primary_key=True)
    name = Column(String(255))
    classification = Column(String(40), nullable=False, default="UNKNOWN")
    category = Column(String(60))            # ITRShift / ITRTransform / Public SAP / Mock proposal ...
    store = Column(String(10))               # "A" public/mock, "B" confidential
    status = Column(String(30), default="REGISTERED")
    page_count = Column(Integer, default=0)
    chunk_count = Column(Integer, default=0)
    file_hash = Column(String(64))
    registered_at = Column(DateTime, default=_now)
    processed_at = Column(DateTime)
    source_url = Column(String(500))


class Run(Base):
    __tablename__ = "runs"
    run_id = Column(String(20), primary_key=True)
    rfp_name = Column(String(255))
    rfp_classification = Column(String(40))
    created_at = Column(DateTime, default=_now)
    mode = Column(String(40))                # offline-deterministic / external-llm
    feedback_applied = Column(Boolean, default=False)
    generation_ms = Column(Integer, default=0)
    parent_run_id = Column(String(20))


class RequirementRow(Base):
    __tablename__ = "requirements"
    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String(20), index=True)
    req_id = Column(String(20))
    original_text = Column(Text)
    normalized_text = Column(Text)
    category = Column(String(40))
    priority = Column(String(20))
    clarity = Column(String(20))
    missing_info = Column(Text)              # JSON list
    source_page = Column(Integer)
    review_status = Column(String(20), default="Pending")


class SectionRow(Base):
    """One generated section per run: offering_fit."""
    __tablename__ = "sections"
    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String(20), index=True)
    section_key = Column(String(40))
    content_json = Column(Text)              # for offering_fit: statuses + doc/page refs only
    references_json = Column(Text)
    generation_ms = Column(Integer, default=0)
    status = Column(String(20), default="Pending")   # Pending/Accepted/Edited/Rejected
    final_text = Column(Text)
    created_at = Column(DateTime, default=_now)


class ReviewRow(Base):
    __tablename__ = "reviews"
    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String(20), index=True)
    section_key = Column(String(40))
    decision = Column(String(10))            # ACCEPT / EDIT / REJECT
    reason = Column(Text)
    original_answer = Column(Text)
    edited_answer = Column(Text)
    references_json = Column(Text)
    classification = Column(String(40), default="MOCK")
    edit_distance = Column(Integer, default=0)
    review_seconds = Column(Float, default=0.0)
    sanitized_note = Column(Text, default="")        # reviewer-written general guidance, no document content
    sanitized_approved = Column(Boolean, default=False)
    reviewer = Column(String(80), default="")        # who made the decision (login name or typed name)
    timestamp = Column(DateTime, default=_now)


class AuditRow(Base):
    __tablename__ = "audit"
    id = Column(Integer, primary_key=True, autoincrement=True)
    event = Column(String(40))
    doc_id = Column(String(40))
    classification = Column(String(40))
    status = Column(String(40))
    run_id = Column(String(20))
    timestamp = Column(DateTime, default=_now)


class UserRow(Base):
    """Local user accounts (only password hashes are stored; see modules/auth.py)."""
    __tablename__ = "users"
    username = Column(String(60), primary_key=True)
    password_hash = Column(String(300), nullable=False)
    role = Column(String(20), nullable=False, default="viewer")   # viewer / reviewer / admin
    failed_attempts = Column(Integer, default=0)
    locked_until = Column(DateTime)
    created_at = Column(DateTime, default=_now)


class ResponseRow(Base):
    """Consultant-written, customer-facing answer for one requirement (company-authored wording, not document text)."""
    __tablename__ = "responses"
    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String(20), index=True)
    req_id = Column(String(20))
    offering = Column(String(30))
    level = Column(String(30))
    answer_text = Column(Text)
    status = Column(String(10), default="Draft")        # Draft / Approved
    approved_by = Column(String(80), default="")
    refs_json = Column(Text, default="[]")          # SAP guidance references cited in this answer
    updated_at = Column(DateTime, default=_now)


class PackOptionRow(Base):
    """Optional consultant-written text for the customer PDF (cover letter, key message, ...)."""
    __tablename__ = "pack_options"
    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String(20), index=True)
    key = Column(String(40))
    value = Column(Text)

"""
Relational Change Graph Schema (SQLAlchemy 2.0).

Evidence Integrity Rule:
Temporal proximity creates a query-time candidate edge only — `error_events` NEVER
stores a hardcoded causal foreign key to `pull_requests` or `commits`. Causal links
are only recorded as human-verified provenance in `incident_feedback`.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Repository(Base):
    __tablename__ = "repositories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    full_name: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    default_branch: Mapped[str] = mapped_column(String(64), default="main")
    language: Mapped[str] = mapped_column(String(64), default="TypeScript")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    pull_requests: Mapped[list["PullRequest"]] = relationship(back_populates="repository", cascade="all, delete-orphan")


class PullRequest(Base):
    __tablename__ = "pull_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    repo_id: Mapped[int] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    pr_number: Mapped[int] = mapped_column(Integer, index=True)
    title: Mapped[str] = mapped_column(String(512))
    author: Mapped[str] = mapped_column(String(128))
    branch: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(32), default="open")  # open | merged | closed
    pr_opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    ci_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    merged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Frozen strictly at pr_opened_at / ci_completed_at (no post-merge leakage)
    feature_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    risk_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    risk_tier: Mapped[str | None] = mapped_column(String(16), nullable=True)  # LOW | MEDIUM | HIGH
    feature_contributions: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    model_version: Mapped[str | None] = mapped_column(String(64), nullable=True)

    repository: Mapped["Repository"] = relationship(back_populates="pull_requests")
    commits: Mapped[list["Commit"]] = relationship(back_populates="pull_request", cascade="all, delete-orphan")
    dependency_diffs: Mapped[list["DependencyDiff"]] = relationship(back_populates="pull_request", cascade="all, delete-orphan")
    ci_runs: Mapped[list["CIRun"]] = relationship(back_populates="pull_request", cascade="all, delete-orphan")


class Commit(Base):
    __tablename__ = "commits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pr_id: Mapped[int] = mapped_column(ForeignKey("pull_requests.id", ondelete="CASCADE"), index=True)
    sha: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    author: Mapped[str] = mapped_column(String(128))
    message: Mapped[str] = mapped_column(Text)
    committed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    pull_request: Mapped["PullRequest"] = relationship(back_populates="commits")
    changed_files: Mapped[list["ChangedFile"]] = relationship(back_populates="commit", cascade="all, delete-orphan")


class ChangedFile(Base):
    __tablename__ = "changed_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    commit_id: Mapped[int] = mapped_column(ForeignKey("commits.id", ondelete="CASCADE"), index=True)
    file_path: Mapped[str] = mapped_column(String(512), index=True)
    la: Mapped[int] = mapped_column(Integer, default=0)
    ld: Mapped[int] = mapped_column(Integer, default=0)
    patch: Mapped[str] = mapped_column(Text, default="")
    symbol_names: Mapped[list[str]] = mapped_column(JSONType, default=list)

    commit: Mapped["Commit"] = relationship(back_populates="changed_files")


class DependencyDiff(Base):
    __tablename__ = "dependency_diffs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pr_id: Mapped[int] = mapped_column(ForeignKey("pull_requests.id", ondelete="CASCADE"), index=True)
    package: Mapped[str] = mapped_column(String(255), index=True)
    old_version: Mapped[str] = mapped_column(String(64))
    new_version: Mapped[str] = mapped_column(String(64))
    semver_bump_type: Mapped[str] = mapped_column(String(16))  # major | minor | patch | added | removed
    manifest: Mapped[str] = mapped_column(String(128), default="package.json")
    lockfile_hash: Mapped[str] = mapped_column(String(128), default="")
    release_note_excerpt: Mapped[str] = mapped_column(Text, default="")

    pull_request: Mapped["PullRequest"] = relationship(back_populates="dependency_diffs")


class CIRun(Base):
    __tablename__ = "ci_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pr_id: Mapped[int] = mapped_column(ForeignKey("pull_requests.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(32), default="passed")  # passed | failed | running
    test_summary: Mapped[str] = mapped_column(String(255), default="0 failed, 0 skipped")
    coverage_delta: Mapped[float | None] = mapped_column(Float, nullable=True)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    pull_request: Mapped["PullRequest"] = relationship(back_populates="ci_runs")


class Deployment(Base):
    __tablename__ = "deployments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    release_id: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    service: Mapped[str] = mapped_column(String(128), default="target-demo-service")
    environment: Mapped[str] = mapped_column(String(64), default="production")
    deployed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    included_pr_ids: Mapped[list[int]] = mapped_column(JSONType, default=list)


class ErrorEvent(Base):
    __tablename__ = "error_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    normalized_signature: Mapped[str] = mapped_column(String(128), index=True)
    error_type: Mapped[str] = mapped_column(String(128), default="Error")
    message: Mapped[str] = mapped_column(Text)
    service: Mapped[str] = mapped_column(String(128), index=True)
    environment: Mapped[str] = mapped_column(String(64), default="production")
    release_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    stack_trace: Mapped[str] = mapped_column(Text)
    parsed_frames: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    occurrence_count: Mapped[int] = mapped_column(Integer, default=1)
    spike_detected: Mapped[bool] = mapped_column(Boolean, default=False)
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    feedback_entries: Mapped[list["IncidentFeedback"]] = relationship(back_populates="error_event", cascade="all, delete-orphan")


class IncidentFeedback(Base):
    __tablename__ = "incident_feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    error_id: Mapped[int] = mapped_column(ForeignKey("error_events.id", ondelete="CASCADE"), index=True)
    pr_id: Mapped[int] = mapped_column(ForeignKey("pull_requests.id", ondelete="CASCADE"), index=True)
    verdict: Mapped[str] = mapped_column(String(32))  # confirmed | rejected | inconclusive
    notes: Mapped[str] = mapped_column(Text, default="")
    reviewer: Mapped[str] = mapped_column(String(128), default="oncall-engineer")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    error_event: Mapped["ErrorEvent"] = relationship(back_populates="feedback_entries")

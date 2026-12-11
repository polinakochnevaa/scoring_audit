"""Реляционная схема: восемь сущностей плана, журнал и сессии."""
from datetime import datetime, timezone
from sqlalchemy import BigInteger, Boolean, DateTime, Numeric, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base

PK = BigInteger().with_variant(Integer, 'sqlite')


def now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = 'users'
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ScoringModel(Base):
    __tablename__ = 'models'
    __table_args__ = (UniqueConstraint('name', 'version'),)
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    name: Mapped[str] = mapped_column(String(150))
    version: Mapped[str] = mapped_column(String(50))
    description: Mapped[str] = mapped_column(Text, default='')
    artifact: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_by: Mapped[int] = mapped_column(ForeignKey('users.id'))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Dataset(Base):
    __tablename__ = 'datasets'
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey('models.id'), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    row_count: Mapped[int] = mapped_column(Integer)
    uploaded_by: Mapped[int] = mapped_column(ForeignKey('users.id'))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Application(Base):
    __tablename__ = 'applications'
    __table_args__ = (UniqueConstraint('dataset_id', 'external_key'),)
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey('datasets.id', ondelete='CASCADE'), index=True)
    external_key: Mapped[str] = mapped_column(String(100))
    score: Mapped[float] = mapped_column(Numeric(20, 12, asdecimal=False))
    decision: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    actual_default: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    group_label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    features: Mapped[dict] = mapped_column(JSON, default=dict)


class Audit(Base):
    __tablename__ = 'audits'
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey('models.id'))
    dataset_id: Mapped[int] = mapped_column(ForeignKey('datasets.id'))
    initiated_by: Mapped[int] = mapped_column(ForeignKey('users.id'))
    baseline_id: Mapped[int | None] = mapped_column(ForeignKey('audits.id'), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default='pending')
    threshold: Mapped[float] = mapped_column(Numeric(20, 12, asdecimal=False))
    settings: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)
    title: Mapped[str] = mapped_column(String(150))
    conclusion: Mapped[str] = mapped_column(Text, default='')
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Metric(Base):
    __tablename__ = 'metrics'
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    audit_id: Mapped[int] = mapped_column(ForeignKey('audits.id', ondelete='CASCADE'), index=True)
    metric_name: Mapped[str] = mapped_column(String(80))
    group_label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    metric_value: Mapped[float | None] = mapped_column(Numeric(20, 12, asdecimal=False), nullable=True)
    reference_value: Mapped[float | None] = mapped_column(Numeric(20, 12, asdecimal=False), nullable=True)


class Finding(Base):
    __tablename__ = 'findings'
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    audit_id: Mapped[int] = mapped_column(ForeignKey('audits.id', ondelete='CASCADE'), index=True)
    severity: Mapped[str] = mapped_column(String(20))
    criterion: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text)
    recommendation: Mapped[str] = mapped_column(Text)


class Report(Base):
    __tablename__ = 'reports'
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    audit_id: Mapped[int] = mapped_column(ForeignKey('audits.id', ondelete='CASCADE'))
    title: Mapped[str] = mapped_column(String(150))
    file_path: Mapped[str] = mapped_column(String(255), default='')
    html: Mapped[str] = mapped_column(Text)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ActionLog(Base):
    __tablename__ = 'action_logs'
    id: Mapped[int] = mapped_column(PK, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey('users.id'), nullable=True)
    action: Mapped[str] = mapped_column(String(100))
    entity: Mapped[str] = mapped_column(String(80))
    entity_id: Mapped[int | None] = mapped_column(PK, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class LoginSession(Base):
    __tablename__ = 'login_sessions'
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SystemSettings(Base):
    __tablename__ = "system_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    values: Mapped[dict] = mapped_column(JSON)

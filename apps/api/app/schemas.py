from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ErrorIngestRequest(BaseModel):
    service: str = "target-demo-service"
    environment: str = "production"
    release_id: str | None = None
    error_type: str = "Error"
    message: str
    stack_trace: str
    timestamp: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ErrorIngestResponse(BaseModel):
    error_id: int
    normalized_signature: str
    occurrence_count: int
    spike_detected: bool


class FeatureContribution(BaseModel):
    feature: str
    group: str
    value: float
    contribution: float


class PRRiskAnalysisResponse(BaseModel):
    pr_id: int
    pr_number: int
    risk_score: float
    risk_tier: Literal["LOW", "MEDIUM", "HIGH"]
    model_version: str
    shadow_score: float | None = None
    feature_contributions: list[FeatureContribution]
    github_bot_markdown: str


class ScoreBreakdown(BaseModel):
    T: float = Field(description="Temporal decay score [0, 1]")
    F: float = Field(description="Stack-trace file/symbol AST overlap [0, 1]")
    D: float = Field(description="Dependency package overlap [0, 1]")
    M: float = Field(description="Deployment release membership [0, 1]")


class CandidateCause(BaseModel):
    rank: int
    pr_id: int
    pr_number: int
    pr_title: str
    author: str
    composite_score: float
    breakdown: ScoreBreakdown
    matched_commits: list[str]
    matched_files: list[str]
    matched_dependencies: list[dict[str, str]]
    deployment_release_id: str | None = None


class EvidenceCitation(BaseModel):
    kind: Literal["commit", "pr", "file", "dependency"]
    identifier: str
    detail: str


class RootCauseSynthesis(BaseModel):
    summary: str = Field(description="Concise technical root-cause explanation grounded strictly in provided evidence.")
    primary_suspect_pr_id: int | None = Field(description="Must match rank-1 candidate PR ID, or null if evidence is weak.")
    confidence: Literal["HIGH", "MEDIUM", "LOW"]
    uncertainty_flag: bool = Field(description="True if composite score or evidence overlap is weak.")
    uncertainty_reason: str | None = None
    citations: list[EvidenceCitation] = Field(default_factory=list)


class CorrelationResponse(BaseModel):
    error_id: int
    normalized_signature: str
    lookback_hours: int
    candidates: list[CandidateCause]
    llm_synthesis: RootCauseSynthesis


class FeedbackRequest(BaseModel):
    pr_id: int
    verdict: Literal["confirmed", "rejected", "inconclusive"]
    notes: str = ""
    reviewer: str = "oncall-engineer"


class PromoteModelRequest(BaseModel):
    model_id: str
    target_stage: Literal["production", "shadow", "archived"] = "production"

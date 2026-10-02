"""Schemas for normalized LLM provider responses."""

from pydantic import BaseModel, ConfigDict, Field


class LLMUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)


class LLMResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str
    model: str
    finish_reason: str | None = None
    usage: LLMUsage | None = None


class AIKeyFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=1)
    evidence_refs: list[str] = Field(default_factory=list)
    diagnostic_refs: list[str] = Field(default_factory=list)


class AIHypothesis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=1)
    reasoning: str = Field(min_length=1)
    evidence_refs: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)


class AIUncertainty(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=1)
    missing_evidence: list[str] = Field(default_factory=list)


class AINextInvestigation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    evidence_refs: list[str] = Field(default_factory=list)


class AIDebugAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1)

    key_findings: list[AIKeyFinding] = Field(default_factory=list)
    hypotheses: list[AIHypothesis] = Field(default_factory=list)
    uncertainties: list[AIUncertainty] = Field(default_factory=list)
    next_investigations: list[AINextInvestigation] = Field(default_factory=list)
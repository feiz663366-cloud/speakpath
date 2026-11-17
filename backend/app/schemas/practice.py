from pydantic import BaseModel, Field
from typing import Literal

PracticeType = Literal["reading", "free", "scene"]

class AnalyzeRequest(BaseModel):
    practice_type: PracticeType
    prompt: str = Field(min_length=1, max_length=2000)
    transcript: str = Field(min_length=1, max_length=12000)

class DimensionScore(BaseModel):
    name: str
    score: int = Field(ge=0, le=20)
    comment: str
    evidence: str

class AnalyzeResponse(BaseModel):
    total_score: int = Field(ge=0, le=100)
    overall_comment: str
    dimensions: list[DimensionScore]
    strengths: list[str]
    improvements: list[str]
    suggested_structure: list[str]
    sample_answer: str
    retry_task: str

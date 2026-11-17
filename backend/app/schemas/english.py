from typing import Literal
from pydantic import BaseModel, Field

EnglishLevel = Literal["beginner", "elementary", "intermediate", "advanced"]
EnglishMode = Literal["scene", "free"]


class EnglishMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class EnglishChatRequest(BaseModel):
    level: EnglishLevel
    mode: EnglishMode = "scene"
    topic: str = Field(default="daily", max_length=40)
    user_message: str = Field(default="", max_length=3000)
    history: list[EnglishMessage] = Field(default_factory=list, max_length=24)
    correction_mode: Literal["instant", "after"] = "after"


class EnglishChatResponse(BaseModel):
    reply: str
    translation: str = ""
    correction: str = ""
    helpful_phrases: list[str] = Field(default_factory=list)


class EnglishCorrection(BaseModel):
    original: str
    revised: str
    reason: str


class EnglishDimension(BaseModel):
    name: str
    score: int = Field(ge=0, le=20)
    comment: str
    evidence: str


class EnglishReviewRequest(BaseModel):
    level: EnglishLevel
    mode: EnglishMode = "scene"
    topic: str = Field(default="daily", max_length=40)
    conversation: list[EnglishMessage] = Field(min_length=2, max_length=40)


class EnglishReviewResponse(BaseModel):
    total_score: int = Field(ge=0, le=100)
    overall_comment: str
    level_observation: str
    dimensions: list[EnglishDimension]
    corrections: list[EnglishCorrection]
    useful_phrases: list[str]
    strengths: list[str]
    improvements: list[str]
    next_practice: str

class EnglishTTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=450)
    level: EnglishLevel = "beginner"

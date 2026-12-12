from pydantic import BaseModel, Field, HttpUrl


class VideoCreate(BaseModel):
    url: HttpUrl
    clip_count: int = Field(default=5, ge=1, le=20)
    min_duration: int = Field(default=15, ge=5, le=180)
    max_duration: int = Field(default=60, ge=10, le=180)
    aspect_ratio: str = Field(default="9:16", pattern=r"^(9:16|16:9|1:1)$")
    language: str | None = None


class ClipCandidate(BaseModel):
    start_time: float = Field(ge=0)
    end_time: float = Field(gt=0)
    title: str = Field(min_length=1, max_length=200)
    hook: str = ""
    reason: str = ""
    category: str = "highlight"
    viral_potential: float = Field(default=0.5, ge=0, le=1)
    context_score: float = Field(default=0.5, ge=0, le=1)
    transcript: str = ""
    speech_language: str = "unknown"
    caption_enabled: bool = True


class ClipCandidateResponse(BaseModel):
    clips: list[ClipCandidate]


class RenderRequest(BaseModel):
    aspect_ratio: str = Field(default="9:16", pattern=r"^(9:16|16:9|1:1)$")
    captions: bool = True


class ClipUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    hook: str | None = Field(default=None, max_length=1000)
    caption_enabled: bool | None = None

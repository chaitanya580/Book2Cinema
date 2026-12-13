from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

VisualStyle = Literal["cinematic_live_action", "anime", "3d_animation", "illustrated_storybook", "fantasy_cinema",
                      "realistic_drama"]
RightsBasis = Literal["public_domain", "original_work", "licensed", "other_authorized"]


class MovieSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    visual_style: VisualStyle = "cinematic_live_action"
    adaptation_mode: Literal["faithful", "condensed", "cinematic"] = "faithful"
    language: Literal["English", "Spanish", "French", "German", "Italian", "Portuguese", "Hindi", "Japanese"] = \
        "English"
    aspect_ratio: Literal["16:9", "9:16", "1:1", "2.39:1", "4:3"] = "16:9"
    narration: Literal["none", "minimal", "balanced", "rich"] = "balanced"
    dialogue: Literal["book", "adapted", "none"] = "book"
    subtitles: Literal["burned", "soft", "off"] = "burned"
    preferred_ending: str = Field(default="", max_length=500)
    target_runtime_sec: int = Field(default=240, ge=60, le=600)
    # provider voice id for the narrator ("" = the configured default narrator voice)
    narrator_voice: str = Field(default="", max_length=64, pattern=r"^[A-Za-z0-9_\-]*$")


class MoviePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    settings: MovieSettings | None = None


class AnalysisPatch(BaseModel):
    """Users may correct the analysis. Whole objects are re-validated against the story schema."""
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, max_length=200)
    author: str | None = Field(default=None, max_length=200)
    genre: str | None = Field(default=None, max_length=120)
    logline: str | None = Field(default=None, max_length=600)
    plot_summary: str | None = Field(default=None, max_length=8000)
    setting: str | None = Field(default=None, max_length=600)
    tone: str | None = Field(default=None, max_length=200)
    themes: list[str] | None = None
    ending: str | None = Field(default=None, max_length=3000)
    chapter_summaries: list[dict] | None = None
    locations: list[dict] | None = None
    timeline: list[dict] | None = None


class CharacterPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=80)
    importance: Literal["main", "supporting", "minor"] | None = None
    story_role: str | None = Field(default=None, max_length=300)
    physical_appearance: str | None = Field(default=None, max_length=1000)
    age_appearance: str | None = Field(default=None, max_length=120)
    facial_features: str | None = Field(default=None, max_length=500)
    hairstyle: str | None = Field(default=None, max_length=300)
    clothing: str | None = Field(default=None, max_length=500)
    body_type: str | None = Field(default=None, max_length=200)
    personality: str | None = Field(default=None, max_length=800)
    voice_characteristics: str | None = Field(default=None, max_length=300)
    voice_id: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_\-]*$")


class CharacterCreate(CharacterPatch):
    name: str = Field(min_length=1, max_length=80)


class CharacterImageIn(BaseModel):
    style: VisualStyle | None = None


class DialogueIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    character: str = Field(min_length=1, max_length=80)
    line: str = Field(min_length=1, max_length=600)
    direction: str = Field(default="", max_length=200)


class ScenePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    location: str | None = Field(default=None, min_length=1, max_length=200)
    time_of_day: str | None = Field(default=None, min_length=1, max_length=60)
    characters: list[str] | None = None
    description: str | None = Field(default=None, min_length=1, max_length=3000)
    camera_direction: str | None = Field(default=None, max_length=1000)
    visual_description: str | None = Field(default=None, max_length=2000)
    dialogue: list[DialogueIn] | None = Field(default=None, max_length=12)
    narration: str | None = Field(default=None, max_length=1500)
    audio_instructions: str | None = Field(default=None, max_length=600)
    duration_sec: float | None = Field(default=None, ge=4, le=60)


class ShotIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    shot_number: int = Field(ge=1, le=20)
    description: str = Field(min_length=1, max_length=800)
    camera_angle: str = Field(default="", max_length=120)
    framing: str = Field(default="", max_length=120)
    camera_movement: str = Field(default="", max_length=120)
    characters: list[str] = []
    duration_sec: float = Field(ge=1, le=20)


class StoryboardPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    shots: list[ShotIn] | None = Field(default=None, min_length=1, max_length=8)
    lighting: str | None = Field(default=None, max_length=500)
    composition: str | None = Field(default=None, max_length=500)


class ProductionConfirm(BaseModel):
    confirm_token: str = Field(min_length=8, max_length=64)
    accept_cost: bool


class CopyrightReportIn(BaseModel):
    reporter_name: str = Field(min_length=2, max_length=120)
    reporter_email: str = Field(min_length=5, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    work_title: str = Field(min_length=1, max_length=300)
    content_reference: str = Field(min_length=3, max_length=1000)
    description: str = Field(min_length=10, max_length=5000)
    sworn_statement: bool

"""Validated JSON schemas for every story-intelligence step.

These are sent to the model as structured-output JSON schemas and every response is validated
with Pydantic before it touches the database. The heuristic (non-AI) analyzer produces the same
shapes, so the rest of the pipeline is provider-agnostic.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------- chapter level (map)
class ChapterCharacter(Strict):
    name: str
    description: str = Field(description="Who they are and what they do in this chapter")
    appearance_details: str = Field(description="Any physical details stated in the text; empty if none")


class ChapterEvent(Strict):
    description: str
    importance: int = Field(ge=1, le=5, description="5 = essential to the plot")
    characters: list[str]


class DialogueLine(Strict):
    character: str
    line: str


class ChapterAnalysis(Strict):
    summary: str
    characters: list[ChapterCharacter]
    locations: list[str]
    events: list[ChapterEvent]
    notable_dialogue: list[DialogueLine]
    mood: str


# --------------------------------------------------------------------------- global (reduce)
class CharacterProfile(Strict):
    name: str
    importance: Literal["main", "supporting", "minor"]
    story_role: str = Field(description="Narrative function, e.g. protagonist, mentor, antagonist")
    physical_appearance: str
    age_appearance: str
    facial_features: str
    hairstyle: str
    clothing: str
    body_type: str
    personality: str
    voice_characteristics: str
    motivation: str


class Relationship(Strict):
    character_a: str
    character_b: str
    relation: str


class Location(Strict):
    name: str
    description: str
    visual_details: str


class TimelineEvent(Strict):
    order: int
    chapter_index: int
    event: str
    characters: list[str]
    importance: int = Field(ge=1, le=5)


class ChapterSummary(Strict):
    chapter_index: int
    title: str
    summary: str


class StoryAnalysisData(Strict):
    title: str
    author: str
    genre: str
    logline: str
    plot_summary: str
    setting: str
    tone: str
    themes: list[str]
    chapter_summaries: list[ChapterSummary]
    characters: list[CharacterProfile]
    relationships: list[Relationship]
    locations: list[Location]
    timeline: list[TimelineEvent]
    key_dialogue: list[DialogueLine]
    ending: str


# --------------------------------------------------------------------------- screenplay
class ScenePlanItem(Strict):
    scene_number: int
    title: str
    summary: str
    source_chapters: list[int]
    location: str
    time_of_day: str
    characters: list[str]
    target_duration_sec: float = Field(ge=4, le=60)
    covers_events: list[int] = Field(description="timeline 'order' values this scene dramatizes")


class ScenePlan(Strict):
    logline: str
    adaptation_notes: str
    scenes: list[ScenePlanItem]


class ScriptDialogue(Strict):
    character: str
    line: str
    direction: str = Field(description="Delivery note, e.g. 'whispering, amazed'; empty if none")


class SceneScript(Strict):
    title: str
    location: str
    time_of_day: str
    characters: list[str]
    description: str
    camera_direction: str
    visual_description: str
    dialogue: list[ScriptDialogue]
    narration: str
    audio_instructions: str
    duration_sec: float = Field(ge=4, le=60)

    @field_validator("dialogue")
    @classmethod
    def _max_lines(cls, v: list[ScriptDialogue]) -> list[ScriptDialogue]:
        if len(v) > 12:
            raise ValueError("at most 12 dialogue lines per scene")
        return v


# --------------------------------------------------------------------------- storyboard
class Shot(Strict):
    shot_number: int
    description: str
    camera_angle: str
    framing: str
    camera_movement: str
    characters: list[str]
    duration_sec: float = Field(ge=1, le=20)


class StoryboardData(Strict):
    composition: str
    lighting: str
    color_palette: str
    key_frame_prompt: str = Field(description="Single visual prompt for the scene's key frame image")
    shots: list[Shot]


class ContinuityReview(Strict):
    status: Literal["ok", "warning"]
    issues: list[str]

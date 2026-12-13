"""Deterministic continuity checks, run on every scene before it can be approved.

These complement the optional model review: they catch structural problems that must never reach
production (unknown characters, missing locations, impossible durations, scene-order gaps).
"""
from __future__ import annotations

import re


def _norm(name: str) -> str:
    return re.sub(r"^(the|a|an)\s+", "", name.strip().lower())


def check_scene(scene: dict, bible_names: list[str], known_locations: list[str], previous: dict | None,
                creative: bool) -> list[str]:
    issues: list[str] = []
    bible = {_norm(n) for n in bible_names}
    for c in scene.get("characters", []):
        if _norm(c) not in bible:
            issues.append(f"Character '{c}' is not in the character bible.")
    for line in scene.get("dialogue", []):
        speaker = line.get("character", "")
        if speaker and _norm(speaker) not in bible and speaker.lower() != "narrator":
            issues.append(f"Dialogue is assigned to '{speaker}', who is not in the character bible.")
        elif speaker and scene.get("characters") and _norm(speaker) not in {_norm(c) for c in scene["characters"]}:
            issues.append(f"'{speaker}' speaks but is not listed as present in the scene.")
    if not scene.get("location"):
        issues.append("Scene has no location.")
    d = float(scene.get("duration_sec") or 0)
    if d < 4 or d > 60:
        issues.append(f"Duration {d:.0f}s is outside the 4–60s range per scene.")
    words = len((scene.get("narration") or "").split()) + sum(len(x.get("line", "").split())
                                                                for x in scene.get("dialogue", []))
    if d and words / 2.6 > d * 1.6:
        issues.append(f"About {words} spoken words will not fit in {d:.0f}s; the scene will run long.")
    if previous and previous.get("scene_number") and scene.get("scene_number") != previous["scene_number"] + 1:
        issues.append("Scene numbering is not sequential.")
    if not creative and known_locations and scene.get("location"):
        if not any(_norm(scene["location"]) in _norm(k) or _norm(k) in _norm(scene["location"])
                   for k in known_locations):
            issues.append(f"Location '{scene['location']}' does not appear in the story analysis.")
    return issues

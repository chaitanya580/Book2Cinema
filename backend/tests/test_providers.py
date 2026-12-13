"""Provider adapters against mocked HTTP (no network, no paid calls)."""
from __future__ import annotations

import base64
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from app.providers.base import PermanentProviderError, TransientProviderError
from app.providers.llm import AnthropicLLM
from app.providers.media import (ElevenLabsClient, ElevenLabsMusic, ElevenLabsSFX, ElevenLabsVoice, ReplicateClient,
                                 ReplicateImage, ReplicateVideo, classify_voice)
from app.schemas.story import ContinuityReview
from app.services import costs
from app.services.continuity import check_scene
from app.services.subtitles import Cue, write_srt, write_vtt

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 100


def _png(tmp_path: Path) -> Path:
    p = tmp_path / "ref.png"
    p.write_bytes(PNG)
    return p


# --------------------------------------------------------------------------- Replicate
def test_replicate_image_sends_reference_and_downloads(tmp_path):
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST":
            seen["body"] = json.loads(req.content)
            seen["auth"] = req.headers["authorization"]
            return httpx.Response(201, json={"status": "succeeded", "output": "https://cdn.example/out.png",
                                             "urls": {"get": "https://api.replicate.com/v1/predictions/1"}})
        return httpx.Response(200, content=PNG)

    client = ReplicateClient("r8_test", 10, 10, transport=httpx.MockTransport(handler))
    res = ReplicateImage(client, "black-forest-labs/flux-kontext-pro").generate(
        prompt="A shoemaker", out=tmp_path / "o.png", aspect_ratio="16:9", reference_images=[_png(tmp_path)],
        operation="storyboard_image")
    assert seen["auth"] == "Bearer r8_test"
    assert seen["body"]["input"]["input_image"].startswith("data:image/png;base64,")
    assert res.path.read_bytes() == PNG and res.usage.cost_cents == costs.PRICING["replicate.image"]
    assert res.is_simulated is False


def test_replicate_video_polls_until_done(tmp_path, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda *_: None)
    states = iter(["starting", "processing", "succeeded"])

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST":
            body = json.loads(req.content)
            assert body["input"]["duration"] == 5 and body["input"]["start_image"].startswith("data:")
            return httpx.Response(201, json={"status": "starting", "urls": {"get": "https://api.replicate.com/p/1"}})
        if "cdn" in str(req.url):
            return httpx.Response(200, content=b"MP4DATA")
        st = next(states)
        return httpx.Response(200, json={"status": st, "output": "https://cdn.example/v.mp4" if st == "succeeded"
                                         else None, "urls": {"get": "https://api.replicate.com/p/1"}})

    client = ReplicateClient("r8", 10, 60, transport=httpx.MockTransport(handler))
    res = ReplicateVideo(client, "kwaivgi/kling-v2.1").generate(prompt="walk", start_image=_png(tmp_path),
                                                                 out=tmp_path / "v.mp4", duration_sec=4,
                                                                 aspect_ratio="16:9")
    assert res.path.read_bytes() == b"MP4DATA"
    assert res.usage.cost_cents == 5 * costs.PRICING["replicate.video_per_sec"]


def test_replicate_error_classification(tmp_path, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda *_: None)
    calls = {"n": 0}

    def rate_limited(req):
        calls["n"] += 1
        return httpx.Response(429, text="slow down")

    client = ReplicateClient("r8", 10, 10, transport=httpx.MockTransport(rate_limited))
    with pytest.raises(TransientProviderError):
        ReplicateImage(client, "m/x").generate(prompt="p", out=tmp_path / "o.png", aspect_ratio="1:1",
                                               reference_images=[], operation="x")
    assert calls["n"] == 3  # in-call retries before handing back to the job-level retry

    client = ReplicateClient("bad", 10, 10, transport=httpx.MockTransport(lambda r: httpx.Response(401, text="no")))
    with pytest.raises(PermanentProviderError):
        ReplicateImage(client, "m/x").generate(prompt="p", out=tmp_path / "o.png", aspect_ratio="1:1",
                                               reference_images=[], operation="x")


def test_replicate_input_validation(tmp_path):
    client = ReplicateClient("r8", 10, 10, transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    with pytest.raises(PermanentProviderError):
        ReplicateImage(client, "m/x").generate(prompt=" ", out=tmp_path / "o.png", aspect_ratio="1:1",
                                               reference_images=[], operation="x")
    with pytest.raises(PermanentProviderError):
        ReplicateVideo(client, "m/x").generate(prompt="p", start_image=tmp_path / "missing.png",
                                               out=tmp_path / "v.mp4", duration_sec=4, aspect_ratio="16:9")


# --------------------------------------------------------------------------- ElevenLabs
def test_elevenlabs_voice_and_sfx(tmp_path):
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append((req.url.path, json.loads(req.content), req.headers["xi-api-key"]))
        if req.url.path.endswith("/with-timestamps"):
            assert req.url.params["output_format"] == "mp3_44100_128"
            text = "Hello there"
            starts = [i * 0.1 for i in range(len(text))]
            return httpx.Response(200, json={
                "audio_base64": base64.b64encode(b"ID3audio").decode(),
                "alignment": {"characters": list(text), "character_start_times_seconds": starts,
                              "character_end_times_seconds": [x + 0.1 for x in starts]}})
        return httpx.Response(200, content=b"ID3audio")

    c = ElevenLabsClient("el_key", 10, transport=httpx.MockTransport(handler))
    v = ElevenLabsVoice(c, "eleven_multilingual_v2", "narr")
    res = v.synthesize(text="Hello there", voice="abc123", out=tmp_path / "v.mp3")
    assert seen[0][0] == "/v1/text-to-speech/abc123/with-timestamps" and seen[0][1]["text"] == "Hello there"
    assert seen[0][2] == "el_key" and res.usage.unit_type == "characters"
    assert res.path.read_bytes() == b"ID3audio"
    assert res.metadata["words"] == [["Hello", 0.0, 0.5], ["there", 0.6, 1.1]]
    ElevenLabsSFX(c).generate(prompt="clock ticking", seconds=99, out=tmp_path / "s.mp3")
    assert seen[1][0] == "/v1/sound-generation" and seen[1][1]["duration_seconds"] == 30.0  # API maximum
    with pytest.raises(PermanentProviderError):
        v.synthesize(text="x" * 5001, voice="abc", out=tmp_path / "v2.mp3")


def test_elevenlabs_music_is_instrumental_and_voices_listed(tmp_path):
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "GET" and req.url.path == "/v1/voices":
            return httpx.Response(200, json={"voices": [{"voice_id": "v1abcdefghijklmnop", "name": "George",
                                                         "labels": {"gender": "male", "age": "middle aged"}}]})
        if req.method == "GET" and req.url.path == "/v1/user":
            return httpx.Response(200, json={"subscription": {"character_limit": 10000, "character_count": 2500}})
        seen.append((req.url.path, json.loads(req.content)))
        return httpx.Response(200, content=b"ID3audio")

    c = ElevenLabsClient("el_key", 10, transport=httpx.MockTransport(handler))
    ElevenLabsMusic(c, "music_v1").compose(prompt="score", seconds=1000, out=tmp_path / "m.mp3")
    path, body = seen[0]
    assert path == "/v1/music" and body["force_instrumental"] is True and body["model_id"] == "music_v1"
    assert body["music_length_ms"] == 600_000  # clamped to the API maximum
    voices = ElevenLabsVoice(c, "eleven_multilingual_v2", "narr").list_voices()
    assert voices == [{"id": "v1abcdefghijklmnop", "name": "George", "description": "male, middle aged"}]
    chk = c.check()
    assert chk["ok"] is True and "7,500" in chk["detail"]
    bad = ElevenLabsClient("x", 10, transport=httpx.MockTransport(lambda r: httpx.Response(401))).check()
    assert bad["ok"] is False


def test_replicate_multi_reference_and_account_check(tmp_path):
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST":
            seen["path"] = req.url.path
            seen["body"] = json.loads(req.content)
            return httpx.Response(201, json={"status": "succeeded", "output": "https://cdn.example/o.png",
                                             "urls": {"get": "https://api.replicate.com/v1/predictions/1"}})
        if req.url.path == "/v1/account":
            return httpx.Response(200, json={"username": "studio"})
        return httpx.Response(200, content=PNG)

    client = ReplicateClient("r8", 10, 10, transport=httpx.MockTransport(handler))
    a, b, c = (tmp_path / "a.png", tmp_path / "b.png", tmp_path / "c.png")
    for p in (a, b, c):
        p.write_bytes(PNG)
    img = ReplicateImage(client, "black-forest-labs/flux-kontext-pro", "flux-kontext-apps/multi-image-kontext-pro")
    res = img.generate(prompt="Two characters talk", out=tmp_path / "o.png", aspect_ratio="16:9",
                       reference_images=[a, b, c], reference_labels=["Robert", "The Angel", "The Pope"],
                       operation="storyboard_image")
    assert seen["path"] == "/v1/models/flux-kontext-apps/multi-image-kontext-pro/predictions"
    body = seen["body"]["input"]
    assert body["input_image_1"].startswith("data:") and body["input_image_2"].startswith("data:")
    assert "reference image 2 shows The Angel" in body["prompt"]
    assert res.metadata["references_used"] == 2 and res.metadata["references_prompt_only"] == ["The Pope"]
    assert client.check() == {"ok": True, "detail": "Token accepted for account 'studio'."}


def test_video_model_input_mapping(tmp_path):
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST":
            seen["body"] = json.loads(req.content)["input"]
            return httpx.Response(201, json={"status": "succeeded", "output": "https://cdn.example/v.mp4",
                                             "urls": {"get": "https://api.replicate.com/p/1"}})
        return httpx.Response(200, content=b"MP4")

    client = ReplicateClient("r8", 10, 10, transport=httpx.MockTransport(handler))
    kling = ReplicateVideo(client, "kwaivgi/kling-v2.1", mode="pro")
    kling.generate(prompt="p", start_image=_png(tmp_path), out=tmp_path / "v.mp4", duration_sec=8, aspect_ratio="1:1")
    assert seen["body"]["duration"] == 10 and seen["body"]["mode"] == "pro" and "start_image" in seen["body"]
    assert "aspect_ratio" not in seen["body"]  # follows the start frame
    other = ReplicateVideo(client, "acme/i2v", image_field="first_frame_image", durations=(6,))
    other.generate(prompt="p", start_image=_png(tmp_path), out=tmp_path / "w.mp4", duration_sec=4, aspect_ratio="1:1")
    assert "first_frame_image" in seen["body"] and seen["body"]["duration"] == 6 and "mode" not in seen["body"]


def test_voice_classification():
    assert classify_voice("The Wife, a woman") == "female_mature"
    assert classify_voice("tiny elf, high-pitched") == "child"
    assert classify_voice("old shoemaker, low voice") == "male_mature"


# --------------------------------------------------------------------------- Claude
class _FakeStream:
    def __init__(self, msg):
        self.msg = msg

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.msg


def _msg(text, stop="end_turn"):
    return SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type="text", text=text)],
                           usage=SimpleNamespace(input_tokens=1000, output_tokens=200))


def test_anthropic_structured_output_validates_and_repairs(monkeypatch):
    llm = AnthropicLLM("sk-test", "claude-opus-5-5", "high", 30)
    replies = iter([_msg('{"status": "maybe", "issues": []}'),  # invalid enum → repair round
                    _msg('{"status": "warning", "issues": ["Wife is absent in source"]}')])
    calls = []

    def fake_stream(**kw):
        calls.append(kw)
        return _FakeStream(next(replies))

    monkeypatch.setattr(llm.client.beta.messages, "stream", fake_stream)
    out, usage = llm.generate(system="s", prompt="p", schema=ContinuityReview, operation="review")
    assert out.status == "warning"
    assert usage.units == 2400 and usage.cost_cents >= 1
    first = calls[0]
    assert first["model"] == "claude-opus-5-5" and first["thinking"] == {"type": "adaptive"}
    assert first["output_config"]["format"]["type"] == "json_schema"
    assert first["fallbacks"] == "default"
    assert len(calls[1]["messages"]) == 3  # validation error fed back


def test_anthropic_refusal_is_permanent(monkeypatch):
    llm = AnthropicLLM("sk-test", "claude-opus-5-5", "high", 30)
    monkeypatch.setattr(llm.client.beta.messages, "stream", lambda **kw: _FakeStream(_msg("", stop="refusal")))
    with pytest.raises(PermanentProviderError):
        llm.generate(system="s", prompt="p", schema=ContinuityReview, operation="review")


# --------------------------------------------------------------------------- pure helpers
def test_segments_group_short_shots():
    assert costs.plan_segments([1.5, 2.2, 1.3]) == [[0, 1, 2]]
    assert costs.plan_segments([6, 6, 3]) == [[0], [1, 2]]
    assert costs.video_billed_seconds(4.9) == 5 and costs.video_billed_seconds(7) == 10


def test_continuity_rules():
    scene = {"scene_number": 2, "characters": ["The Wife"], "location": "The Moon",
             "dialogue": [{"character": "Ghost", "line": "Boo"}], "narration": "", "duration_sec": 70}
    issues = check_scene(scene, ["The Shoemaker", "The Wife"], ["The Workshop"], {"scene_number": 1}, False)
    joined = " ".join(issues)
    assert "Ghost" in joined and "60s" in joined and "The Moon" in joined


def test_subtitles(tmp_path):
    cues = [Cue(1.0, 3.5, "How can we thank the little elves?", "The Wife"), Cue(4, 6, "Once upon a time", "Narrator")]
    srt = write_srt(cues, tmp_path / "s.srt").read_text()
    assert "00:00:01,000 --> 00:00:03,500" in srt and "THE WIFE:" in srt
    vtt = write_vtt(cues, tmp_path / "s.vtt").read_text()
    assert vtt.startswith("WEBVTT") and "00:00:04.000 --> 00:00:06.000" in vtt and "NARRATOR" not in vtt

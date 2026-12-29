#!/usr/bin/env python3
"""Unit tests for Doubao Seed TTS 3.0 backend integration in audio_engine.py."""

from __future__ import annotations

import base64
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ENGINE_DIR = Path(__file__).resolve().parent.parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

import audio_engine as ae  # noqa: E402


class _FakeHTTPResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False


class TestDoubaoTTSBackend(unittest.TestCase):
    def test_resolve_tts_backend_aliases(self) -> None:
        self.assertEqual(ae.DEFAULT_TTS_BACKEND, "doubao_tts")
        self.assertEqual(ae._resolve_tts_backend(None), "doubao_tts")
        for alias in ("doubao", "doubao_tts", "seed_tts", "seed-tts", "volc", "volc_tts"):
            self.assertEqual(ae._resolve_tts_backend(alias), "doubao_tts")
        self.assertEqual(ae._resolve_tts_backend("edge"), "edge_tts")
        self.assertEqual(ae._resolve_tts_backend("mlx_clone"), "mlx_clone")

    def test_resolve_doubao_speed_per_voice_and_override(self) -> None:
        self.assertAlmostEqual(ae._resolve_doubao_speed("云舟 3.0"), 1.18)
        self.assertAlmostEqual(ae._resolve_doubao_speed("佩奇猪 3.0"), 1.22)
        self.assertAlmostEqual(ae._resolve_doubao_speed("悠悠君子 3.0"), 1.06)
        self.assertAlmostEqual(ae._resolve_doubao_speed("黑猫侦探社咪仔 3.0"), 1.06)
        self.assertAlmostEqual(ae._resolve_doubao_speed("云舟 3.0", audio_cfg={"doubaoSpeed": 1.04}), 1.04)
        self.assertAlmostEqual(ae._resolve_doubao_speed("云舟 3.0", cli_speed=1.12, audio_cfg={"doubaoSpeed": 1.04}), 1.12)

    def test_resolve_doubao_voice_id_four_presets_and_passthrough(self) -> None:
        self.assertEqual(ae._resolve_doubao_voice_id("云舟 3.0"), "multi_male_m191_v3_uranus_bigtts")
        self.assertEqual(ae._resolve_doubao_voice_id("云舟3.0"), "multi_male_m191_v3_uranus_bigtts")
        self.assertEqual(ae._resolve_doubao_voice_id("佩奇猪 3.0"), "multi_female_peiqi_v3_uranus_bigtts")
        self.assertEqual(ae._resolve_doubao_voice_id("悠悠君子 3.0"), "multi_male_youyoujunzi_v3_uranus_bigtts")
        self.assertEqual(ae._resolve_doubao_voice_id("黑猫侦探社咪仔 3.0"), "multi_female_mizai_v3_uranus_bigtts")
        self.assertEqual(ae._resolve_doubao_voice_id("custom_speaker_v3"), "custom_speaker_v3")

    def test_cache_key_varies_by_voice_and_speed(self) -> None:
        k1 = ae._doubao_scene_cache_key("测试文案", "multi_male_m191_v3_uranus_bigtts", 1.08)
        k2 = ae._doubao_scene_cache_key("测试文案", "multi_male_m191_v3_uranus_bigtts", 1.08)
        k3 = ae._doubao_scene_cache_key("测试文案", "multi_female_mizai_v3_uranus_bigtts", 1.08)
        k4 = ae._doubao_scene_cache_key("测试文案", "multi_male_m191_v3_uranus_bigtts", 1.00)
        self.assertEqual(k1, k2)
        self.assertNotEqual(k1, k3)
        self.assertNotEqual(k1, k4)

    def test_synthesize_doubao_streaming_parses_ndjson(self) -> None:
        fake_audio = b"ID3fake-mp3-bytes"
        events = [
            {"event": "ready", "session_id": "s1"},
            {"event": "audio", "audio": base64.b64encode(fake_audio).decode("ascii")},
            {
                "event": "alignment",
                "words": [
                    {"word": "你", "startTime": 0.12, "endTime": 0.25},
                    {"word": "好", "startTime": 0.25, "endTime": 0.42},
                ],
            },
            {"event": "final"},
        ]
        ndjson = ("\n".join(json.dumps(e, ensure_ascii=False) for e in events) + "\n").encode("utf-8")

        captured: dict[str, object] = {}

        def _fake_urlopen(req, timeout=120.0):
            captured["url"] = req.full_url
            captured["api_key"] = req.headers.get("X-api-key")
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return _FakeHTTPResponse(ndjson)

        with mock.patch("audio_engine.urllib.request.urlopen", side_effect=_fake_urlopen):
            mp3_bytes, bounds = ae._synthesize_doubao_tts_streaming(
                api_key="test-key",
                voice_id="multi_male_m191_v3_uranus_bigtts",
                text="你好",
                speed=1.08,
            )

        self.assertEqual(mp3_bytes, fake_audio)
        self.assertEqual(
            bounds,
            [
                {"text": "你", "offset_ms": 120.0, "duration_ms": 130.0},
                {"text": "好", "offset_ms": 250.0, "duration_ms": 170.0},
            ],
        )
        self.assertEqual(
            captured["url"],
            "https://voice.cn-beijing.volces.com/api/v3/text-to-speech/multi_male_m191_v3_uranus_bigtts/streaming",
        )
        self.assertEqual(captured["api_key"], "test-key")
        body = captured["body"]
        assert isinstance(body, dict)
        self.assertEqual(body["model_id"], "doubao-seed-tts-3.0")
        self.assertTrue(body["enable_subtitle"])

    def test_prepare_cache_hit_and_missing_key_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cache_dir = Path(td)
            # Missing key -> empty map & fallback_reason
            with mock.patch("audio_engine._resolve_doubao_api_key", return_value=None):
                km, stats = ae._prepare_doubao_scene_cache(
                    [(0, "S1", "你好")],
                    cache_path=cache_dir,
                    backend="doubao_tts",
                    doubao_voice="云舟 3.0",
                )
            self.assertEqual(km, {})
            self.assertEqual(stats["fallback_reason"], "doubao_api_key_missing")

            # Pre-populated cache -> cache hit without network call
            vid = "multi_male_m191_v3_uranus_bigtts"
            hkey = ae._doubao_scene_cache_key("你好", vid, ae.DEFAULT_DOUBAO_SPEED)
            (cache_dir / f"{hkey}.mp3").write_bytes(b"mp3data")
            (cache_dir / f"{hkey}.json").write_text(
                json.dumps({"tts_backend": "doubao_tts", "word_boundaries": []}),
                encoding="utf-8",
            )
            with (
                mock.patch("audio_engine._resolve_doubao_api_key", return_value="k"),
                mock.patch("audio_engine._synthesize_doubao_tts_streaming") as m_synth,
            ):
                km2, stats2 = ae._prepare_doubao_scene_cache(
                    [(0, "S1", "你好")],
                    cache_path=cache_dir,
                    backend="doubao_tts",
                    doubao_voice="云舟 3.0",
                )
            self.assertEqual(km2, {0: hkey})
            self.assertEqual(stats2["active_backend"], "doubao_tts")
            m_synth.assert_not_called()


if __name__ == "__main__":
    unittest.main()

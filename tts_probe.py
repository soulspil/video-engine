#!/usr/bin/env python3
"""Test female edge-tts voices and smooth 'AI' pronunciation."""

import asyncio
import json
import os
from pathlib import Path
import edge_tts
import edge_tts.voices
import edge_tts.communicate

_ca = os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")
if _ca and Path(_ca).exists():
    edge_tts.voices._SSL_CTX.load_verify_locations(cafile=_ca)
    edge_tts.communicate._SSL_CTX.load_verify_locations(cafile=_ca)

OUT_DIR = Path("/Users/caozhaorui/workspace/medias/video/2026-11-16/tts_test")


async def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    voices = await edge_tts.list_voices()
    zh_females = [
        {
            "ShortName": v["ShortName"],
            "Gender": v["Gender"],
            "VoicePersonalities": v.get("VoiceTag", {}).get("VoicePersonalities", []),
        }
        for v in voices
        if v["Locale"].startswith("zh-CN") and v["Gender"] == "Female"
    ]
    print("Chinese female voices:", json.dumps(zh_females, ensure_ascii=False, indent=2))

    samples = {
        "xiaoxiao_raw": ("zh-CN-XiaoxiaoNeural", "AI其实没有真记忆，今天用AI就试试这招！"),
        "xiaoyi_raw": ("zh-CN-XiaoyiNeural", "AI其实没有真记忆，今天用AI就试试这招！"),
        "xiaoxiao_spaced": ("zh-CN-XiaoxiaoNeural", "A I 其实没有真记忆，今天用 A I 就试试这招！"),
        "xiaoxiao_eiai": ("zh-CN-XiaoxiaoNeural", "诶爱其实没有真记忆，今天用诶爱就试试这招！"),
        "xiaoyi_eiai": ("zh-CN-XiaoyiNeural", "诶爱其实没有真记忆，今天用诶爱就试试这招！"),
        "xiaoxiao_ai_phon": ("zh-CN-XiaoxiaoNeural", "A.I.其实没有真记忆，今天用A.I.就试试这招！"),
    }

    _proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    for name, (voice, text) in samples.items():
        comm = edge_tts.Communicate(
            text, voice, rate="+25%", boundary="WordBoundary", proxy=_proxy
        )
        mp3_path = OUT_DIR / f"{name}.mp3"
        bounds = []
        with open(mp3_path, "wb") as f:
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    bounds.append(
                        {
                            "text": chunk["text"],
                            "offset_ms": round(chunk["offset"] / 10000, 1),
                            "dur_ms": round(chunk["duration"] / 10000, 1),
                        }
                    )
        print(f"\n[{name}] ({voice}): {bounds}")


if __name__ == "__main__":
    asyncio.run(main())

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ImageHostConfig:
    provider: str = "imgdb"
    api_url: str = "https://imgdb.io/api/v1/upload"
    expiry: str = "72h"
    user_agent: str = "medias-x-publish/1.0"


@dataclass
class VideoHostConfig:
    """Public direct-link host for legacy video URL assets. Default: uguu → pomf."""

    provider: str = "uguu"
    api_url: str = "https://uguu.se/upload"
    fallback_provider: str = "pomf"
    fallback_api_url: str = "https://pomf.lain.la/upload.php"
    user_agent: str = "medias-x-publish/1.0"


@dataclass
class XLongFormConfig:
    required_subscription: list[str] = field(
        default_factory=lambda: ["Premium", "PremiumPlus"]
    )
    max_chars: int = 25000


@dataclass
class XApiConfig:
    """User-context Bearer for X Articles API. Prefer env X_BEARER_TOKEN."""

    bearer_token: str = ""
    timeout_seconds: float = 120.0


@dataclass
class VideoConfig:
    max_seconds: float = 60.0
    caption_min_chars: int = 0
    caption_max_chars: int = 2200
    tag_count: int = 3


@dataclass
class AppConfig:
    organization_id: str
    x_channel_id: str
    tiktok_channel_id: str
    media_root: Path
    log_dir: Path
    outbox_dir: Path
    image_host: ImageHostConfig = field(default_factory=ImageHostConfig)
    video_host: VideoHostConfig = field(default_factory=VideoHostConfig)
    x_long_form: XLongFormConfig = field(default_factory=XLongFormConfig)
    x_api: XApiConfig = field(default_factory=XApiConfig)
    video: VideoConfig = field(default_factory=VideoConfig)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppConfig":
        ih = data.get("imageHost") or {}
        vh = data.get("videoHost") or {}
        xl = data.get("xLongForm") or {}
        xa = data.get("xApi") or {}
        vd = data.get("video") or {}
        return cls(
            organization_id=data["organizationId"],
            x_channel_id=data["xChannelId"],
            tiktok_channel_id=data["tiktokChannelId"],
            media_root=Path(data["mediaRoot"]),
            log_dir=Path(data["logDir"]),
            outbox_dir=Path(data["outboxDir"]),
            image_host=ImageHostConfig(
                provider=ih.get("provider", "imgdb"),
                api_url=ih.get("apiUrl", "https://imgdb.io/api/v1/upload"),
                expiry=ih.get("expiry", "72h"),
                user_agent=ih.get("userAgent", "medias-x-publish/1.0"),
            ),
            video_host=VideoHostConfig(
                provider=vh.get("provider", "uguu"),
                api_url=vh.get("apiUrl", "https://uguu.se/upload"),
                fallback_provider=vh.get("fallbackProvider", "pomf"),
                fallback_api_url=vh.get(
                    "fallbackApiUrl", "https://pomf.lain.la/upload.php"
                ),
                user_agent=vh.get(
                    "userAgent",
                    ih.get("userAgent", "medias-x-publish/1.0"),
                ),
            ),
            x_long_form=XLongFormConfig(
                required_subscription=list(
                    xl.get("requiredSubscription", ["Premium", "PremiumPlus"])
                ),
                max_chars=int(xl.get("maxChars", 25000)),
            ),
            x_api=XApiConfig(
                bearer_token=str(xa.get("bearerToken") or ""),
                timeout_seconds=float(xa.get("timeoutSeconds", 120)),
            ),
            video=VideoConfig(
                max_seconds=float(vd.get("maxSeconds", 60)),
                caption_min_chars=int(vd.get("captionMinChars", 0)),
                caption_max_chars=int(vd.get("captionMaxChars", 2200)),
                tag_count=int(vd.get("tagCount", 3)),
            ),
        )


def load_config(path: Path) -> AppConfig:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return AppConfig.from_dict(raw)


def default_config_path() -> Path:
    return Path(__file__).resolve().parent.parent / "config.json"

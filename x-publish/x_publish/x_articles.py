from __future__ import annotations

import json
import mimetypes
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from .hashutil import sha256_file


class XArticlesClient(Protocol):
    def upload_image(self, path: Path) -> str: ...

    def create_draft(
        self,
        title: str,
        content_state: dict[str, Any],
        cover_media: dict[str, str] | None = None,
    ) -> str: ...

    def publish(self, article_id: str) -> str: ...


def resolve_bearer_token(config_token: str | None = None) -> str | None:
    env = (os.environ.get("X_BEARER_TOKEN") or "").strip()
    if env:
        return env
    if config_token and config_token.strip():
        return config_token.strip()
    # Local file written by `python -m x_publish x-auth`
    token_file = Path(__file__).resolve().parent.parent / ".x_oauth_tokens.json"
    if token_file.is_file():
        try:
            data = json.loads(token_file.read_text(encoding="utf-8"))
            tok = (data.get("access_token") or "").strip()
            if tok:
                return tok
        except (OSError, json.JSONDecodeError, TypeError):
            pass
    return None


def work_url_for_post(post_id: str) -> str:
    return f"https://x.com/i/status/{post_id}"


@dataclass
class HttpXArticlesClient:
    """Official X Articles API (user-context Bearer)."""

    bearer_token: str
    timeout: float = 120.0
    api_base: str = "https://api.x.com"
    upload_base: str = "https://api.x.com"

    def _auth_headers(self, content_type: str | None = "application/json") -> dict[str, str]:
        headers = {"Authorization": f"Bearer {self.bearer_token}"}
        if content_type:
            headers["Content-Type"] = content_type
        return headers

    def _request(
        self,
        method: str,
        url: str,
        *,
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
        expect_json: bool = True,
    ) -> Any:
        req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read()
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")
            raise RuntimeError(
                f"X API {method} {url} failed: HTTP {e.code}: {detail}"
            ) from e
        except urllib.error.URLError as e:
            raise RuntimeError(f"X API {method} {url} failed: {e}") from e
        if not expect_json:
            return body
        if not body:
            return {}
        return json.loads(body.decode("utf-8"))

    def upload_image(self, path: Path) -> str:
        mime, _ = mimetypes.guess_type(str(path))
        if mime not in {"image/png", "image/jpeg", "image/webp", "image/jpg"}:
            # default png/jpeg; reject gif/video per Articles rules
            if path.suffix.lower() in {".gif", ".mp4", ".mov", ".webm"}:
                raise RuntimeError(
                    f"X Articles only accepts tweet_image (png/jpg/webp); got {path.name}"
                )
            mime = "image/jpeg" if path.suffix.lower() in {".jpg", ".jpeg"} else "image/png"

        boundary = "----mediasXPublishBoundary"
        raw = path.read_bytes()
        filename = path.name

        parts: list[bytes] = []
        def add_field(name: str, value: str) -> None:
            parts.append(f"--{boundary}\r\n".encode())
            parts.append(
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode()
            )
            parts.append(value.encode() + b"\r\n")

        add_field("media_category", "tweet_image")
        parts.append(f"--{boundary}\r\n".encode())
        parts.append(
            (
                f'Content-Disposition: form-data; name="media"; '
                f'filename="{filename}"\r\n'
                f"Content-Type: {mime}\r\n\r\n"
            ).encode()
        )
        parts.append(raw)
        parts.append(b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode())
        body = b"".join(parts)

        url = f"{self.upload_base}/2/media/upload"
        headers = self._auth_headers(f"multipart/form-data; boundary={boundary}")
        payload = self._request("POST", url, data=body, headers=headers)
        media_id = (
            (payload.get("data") or {}).get("id")
            or payload.get("media_id_string")
            or payload.get("media_id")
        )
        if media_id is None:
            raise RuntimeError(f"X media upload missing media id: {payload!r}")
        return str(media_id)

    def create_draft(
        self,
        title: str,
        content_state: dict[str, Any],
        cover_media: dict[str, str] | None = None,
    ) -> str:
        body: dict[str, Any] = {
            "title": title,
            "content_state": content_state,
        }
        if cover_media:
            body["cover_media"] = cover_media
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        url = f"{self.api_base}/2/articles/draft"
        payload = self._request(
            "POST", url, data=data, headers=self._auth_headers()
        )
        article_id = (payload.get("data") or {}).get("id")
        if not article_id:
            raise RuntimeError(f"X articles draft missing id: {payload!r}")
        return str(article_id)

    def publish(self, article_id: str) -> str:
        url = f"{self.api_base}/2/articles/{article_id}/publish"
        payload = self._request(
            "POST", url, data=b"", headers=self._auth_headers()
        )
        post_id = (payload.get("data") or {}).get("post_id")
        if not post_id:
            raise RuntimeError(f"X articles publish missing post_id: {payload!r}")
        return str(post_id)

    def upload_tweet_video(self, path: Path) -> str:
        """Chunked v2 upload. Returns media id after processing succeeds."""
        raw = path.read_bytes()
        init = self._request(
            "POST",
            f"{self.upload_base}/2/media/upload/initialize",
            data=json.dumps(
                {
                    "media_type": "video/mp4",
                    "total_bytes": len(raw),
                    "media_category": "tweet_video",
                }
            ).encode(),
            headers=self._auth_headers(),
        )
        media_id = str((init.get("data") or {}).get("id") or "")
        if not media_id:
            raise RuntimeError(f"X video init missing media id: {init!r}")

        # 1 MiB chunks + retries: large urllib multipart appends often hit
        # BrokenPipe / Cloudflare 524 against api.x.com.
        chunk_size = 1 * 1024 * 1024
        for index, start in enumerate(range(0, len(raw), chunk_size)):
            part = raw[start : start + chunk_size]
            boundary = f"----mediasXVideo{index}"
            body = b"".join(
                [
                    f"--{boundary}\r\n".encode(),
                    (
                        'Content-Disposition: form-data; name="segment_index"'
                        f"\r\n\r\n{index}\r\n"
                    ).encode(),
                    f"--{boundary}\r\n".encode(),
                    (
                        f'Content-Disposition: form-data; name="media"; '
                        f'filename="chunk{index}.mp4"\r\n'
                        "Content-Type: application/octet-stream\r\n\r\n"
                    ).encode(),
                    part,
                    b"\r\n",
                    f"--{boundary}--\r\n".encode(),
                ]
            )
            last_err: Exception | None = None
            for attempt in range(1, 6):
                try:
                    self._request(
                        "POST",
                        f"{self.upload_base}/2/media/upload/{media_id}/append",
                        data=body,
                        headers=self._auth_headers(
                            f"multipart/form-data; boundary={boundary}"
                        ),
                    )
                    last_err = None
                    break
                except Exception as e:  # noqa: BLE001 - retry flaky upload
                    last_err = e
                    time.sleep(min(2 * attempt, 8))
            if last_err is not None:
                raise last_err

        fin = self._request(
            "POST",
            f"{self.upload_base}/2/media/upload/{media_id}/finalize",
            data=b"",
            headers=self._auth_headers(),
        )
        info = (fin.get("data") or {}).get("processing_info") or {}
        state = info.get("state") or "succeeded"
        for _ in range(40):
            if state == "succeeded":
                return media_id
            if state == "failed":
                raise RuntimeError(f"X video processing failed: {info!r}")
            time.sleep(max(int(info.get("check_after_secs") or 2), 2))
            status = self._request(
                "GET",
                f"{self.upload_base}/2/media/upload?command=STATUS&media_id={media_id}",
                headers=self._auth_headers(None),
            )
            info = (status.get("data") or {}).get("processing_info") or {}
            state = info.get("state") or "succeeded"
        raise RuntimeError(f"X video processing timed out: {info!r}")

    def create_tweet(self, text: str, media_id: str) -> str:
        payload = self._request(
            "POST",
            f"{self.api_base}/2/tweets",
            data=json.dumps(
                {"text": text, "media": {"media_ids": [media_id]}},
                ensure_ascii=False,
            ).encode(),
            headers=self._auth_headers(),
        )
        post_id = (payload.get("data") or {}).get("id")
        if not post_id:
            raise RuntimeError(f"X tweet missing id: {payload!r}")
        return str(post_id)

    def post_video(self, path: Path, text: str) -> str:
        media_id = self.upload_tweet_video(path)
        return self.create_tweet(text, media_id)


class FakeXArticlesClient:
    """In-memory client for tests / dry-run live simulation."""

    def __init__(self) -> None:
        self.uploads: list[Path] = []
        self.drafts: list[dict[str, Any]] = []
        self.published: list[str] = []
        self.video_posts: list[tuple[Path, str]] = []
        self._upload_n = 0
        self._draft_n = 0

    def upload_image(self, path: Path) -> str:
        self.uploads.append(path)
        self._upload_n += 1
        # stable-ish id from content hash prefix
        digest = sha256_file(path)[:12]
        return f"fake-media-{digest}-{self._upload_n}"

    def create_draft(
        self,
        title: str,
        content_state: dict[str, Any],
        cover_media: dict[str, str] | None = None,
    ) -> str:
        self._draft_n += 1
        article_id = f"fake-article-{self._draft_n}"
        self.drafts.append(
            {
                "id": article_id,
                "title": title,
                "content_state": content_state,
                "cover_media": cover_media,
            }
        )
        return article_id

    def publish(self, article_id: str) -> str:
        self.published.append(article_id)
        return f"fake-post-{article_id}"

    def post_video(self, path: Path, text: str) -> str:
        self.video_posts.append((path, text))
        return "fake-video-post-1"


def upload_images_deduped(
    client: XArticlesClient, paths: list[Path]
) -> dict[Path, str]:
    """Upload unique image bytes once; reuse media_id by sha256 within this call."""
    by_hash: dict[str, str] = {}
    out: dict[Path, str] = {}
    for path in paths:
        digest = sha256_file(path)
        if digest in by_hash:
            out[path] = by_hash[digest]
            continue
        media_id = client.upload_image(path)
        by_hash[digest] = media_id
        out[path] = media_id
    return out

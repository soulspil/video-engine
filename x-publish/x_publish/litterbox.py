from __future__ import annotations

import json
import mimetypes
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .config import ImageHostConfig, VideoHostConfig

VIDEO_SUFFIXES = {".mp4", ".mov", ".webm", ".m4v", ".mkv"}

# Primary fails over sooner; fallback gets a longer budget for slow links.
_PRIMARY_TIMEOUT_PER_MB = 20
_PRIMARY_TIMEOUT_FLOOR = 90
_FALLBACK_TIMEOUT_PER_MB = 40
_FALLBACK_TIMEOUT_FLOOR = 180
_HEARTBEAT_SECONDS = 15


class MediaUploader(Protocol):
    def upload(self, path: Path) -> str: ...

    def verify_url(self, url: str, expected_size: int | None = None) -> None: ...


@dataclass
class UploadedAsset:
    local_path: Path
    url: str
    size: int


def video_upload_timeout_seconds(size: int, *, primary: bool) -> int:
    """Scale curl -m with file size; primary uses a tighter budget for failover."""
    mb = max(size / (1024 * 1024), 0.001)
    if primary:
        return max(_PRIMARY_TIMEOUT_FLOOR, int(mb * _PRIMARY_TIMEOUT_PER_MB) + 1)
    return max(_FALLBACK_TIMEOUT_FLOOR, int(mb * _FALLBACK_TIMEOUT_PER_MB) + 1)


class LitterboxUploader:
    """Public media uploader.

    Images: imageHost (default imgdb, basepic fallback).
    Videos: videoHost via curl --http1.1 (default uguu, pomf fallback).
    Never send video to imgdb.
    """

    def __init__(
        self,
        cfg: ImageHostConfig,
        dry_run: bool = True,
        video_host: VideoHostConfig | None = None,
    ):
        self.cfg = cfg
        self.dry_run = dry_run
        self.provider = (cfg.provider or "imgdb").lower()
        self.video_host = video_host or VideoHostConfig(
            user_agent=cfg.user_agent or "medias-x-publish/1.0"
        )

    def upload(self, path: Path) -> str:
        if not path.is_file():
            raise FileNotFoundError(path)
        if self.dry_run:
            if self._is_video(path):
                return f"https://h.uguu.se/dry-run-{path.name}"
            return f"https://imgdb.io/i/dry-run-{path.name}"

        if self._is_video(path):
            url = self._upload_video(path)
        else:
            url = self._upload_image(path)

        self.verify_url(url, expected_size=None)
        return url

    @staticmethod
    def _is_video(path: Path) -> bool:
        return path.suffix.lower() in VIDEO_SUFFIXES

    def _upload_image(self, path: Path) -> str:
        if self.provider in ("imgdb", "litterbox"):
            # litterbox currently returns 412 from many IPs; imgdb is the working default
            try:
                return self._upload_imgdb(path)
            except Exception as first:
                if self.provider == "litterbox":
                    raise
                try:
                    return self._upload_basepic(path)
                except Exception as second:
                    raise RuntimeError(
                        f"image host upload failed: imgdb={first}; basepic={second}"
                    ) from second
        if self.provider == "basepic":
            return self._upload_basepic(path)
        raise RuntimeError(f"unsupported image host provider: {self.provider}")

    def _upload_video(self, path: Path) -> str:
        primary = (self.video_host.provider or "uguu").lower()
        fallback = (self.video_host.fallback_provider or "pomf").lower()
        order: list[str] = []
        for name in (primary, fallback):
            if name and name not in order:
                order.append(name)
        errors: list[str] = []
        for index, name in enumerate(order):
            primary_attempt = index == 0
            try:
                if name == "uguu":
                    return self._upload_uguu(path, primary=primary_attempt)
                if name == "pomf":
                    return self._upload_pomf(path, primary=primary_attempt)
                raise RuntimeError(f"unsupported video host provider: {name}")
            except Exception as exc:
                errors.append(f"{name}={exc}")
                if index + 1 < len(order):
                    print(
                        f"[x_publish] video host {name} failed; "
                        f"trying {order[index + 1]} ({exc})",
                        file=sys.stderr,
                        flush=True,
                    )
        raise RuntimeError("video host upload failed: " + "; ".join(errors))

    def _upload_uguu(self, path: Path, *, primary: bool) -> str:
        api = self.video_host.api_url or "https://uguu.se/upload"
        raw = self._multipart_upload(
            api,
            field_name="files[]",
            path=path,
            user_agent=self.video_host.user_agent,
            primary=primary,
        )
        data = json.loads(raw)
        if not data.get("success"):
            raise RuntimeError(f"unexpected uguu response: {raw!r}")
        files = data.get("files") or []
        if not files:
            raise RuntimeError(f"uguu returned no files: {raw!r}")
        out = files[0].get("url")
        if not out or not str(out).startswith("http"):
            raise RuntimeError(f"unexpected uguu url: {raw!r}")
        return str(out)

    def _upload_pomf(self, path: Path, *, primary: bool) -> str:
        api = self.video_host.fallback_api_url or "https://pomf.lain.la/upload.php"
        # If primary is pomf, prefer its api_url
        if (self.video_host.provider or "").lower() == "pomf":
            api = self.video_host.api_url or api
        raw = self._multipart_upload(
            api,
            field_name="files[]",
            path=path,
            user_agent=self.video_host.user_agent,
            primary=primary,
        )
        data = json.loads(raw)
        if not data.get("success"):
            raise RuntimeError(f"unexpected pomf response: {raw!r}")
        files = data.get("files") or []
        if not files:
            raise RuntimeError(f"pomf returned no files: {raw!r}")
        out = files[0].get("url")
        if not out or not str(out).startswith("http"):
            raise RuntimeError(f"unexpected pomf url: {raw!r}")
        return str(out)

    def _upload_imgdb(self, path: Path) -> str:
        # ttl 259200 = 72h
        ttl = 259200
        boundary = "----BufferPublishImgdb7MA4YWxk"
        file_bytes = path.read_bytes()
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{path.name}"\r\n'
            f"Content-Type: application/octet-stream\r\n\r\n"
        ).encode("utf-8") + file_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
        url = f"https://imgdb.io/api/v1/upload?ttl={ttl}"
        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "User-Agent": self.cfg.user_agent,
                "Content-Length": str(len(body)),
            },
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = resp.read().decode("utf-8")
        data = json.loads(raw)
        out = data.get("url")
        if not out or not str(out).startswith("http"):
            raise RuntimeError(f"unexpected imgdb response: {raw!r}")
        return str(out)

    def _upload_basepic(self, path: Path) -> str:
        boundary = "----BufferPublishBasepic7MA4YWxk"
        file_bytes = path.read_bytes()
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="image"; filename="{path.name}"\r\n'
            f"Content-Type: application/octet-stream\r\n\r\n"
        ).encode("utf-8") + file_bytes + (
            f"\r\n--{boundary}\r\n"
            f'Content-Disposition: form-data; name="expires_in_days"\r\n\r\n'
            f"7\r\n"
            f"--{boundary}--\r\n"
        ).encode("utf-8")
        req = urllib.request.Request(
            "https://basepic.com/api/v1/images",
            data=body,
            method="POST",
            headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "User-Agent": self.cfg.user_agent,
                "Content-Length": str(len(body)),
            },
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = resp.read().decode("utf-8")
        data = json.loads(raw)
        out = data.get("image_url") or data.get("download_url")
        if not out or not str(out).startswith("http"):
            raise RuntimeError(f"unexpected basepic response: {raw!r}")
        return str(out)

    def _multipart_upload(
        self,
        api_url: str,
        field_name: str,
        path: Path,
        user_agent: str,
        *,
        primary: bool,
    ) -> str:
        size = path.stat().st_size
        timeout = video_upload_timeout_seconds(size, primary=primary)
        mb = size / (1024 * 1024)
        role = "primary" if primary else "fallback"
        print(
            f"[x_publish] uploading video {path.name} ({mb:.1f} MB) → {api_url} "
            f"[{role}, timeout={timeout}s]",
            file=sys.stderr,
            flush=True,
        )
        if shutil.which("curl"):
            return self._curl_multipart_upload(
                api_url, field_name, path, user_agent, timeout=timeout
            )
        return self._urllib_multipart_upload(
            api_url, field_name, path, user_agent, timeout=timeout
        )

    def _curl_multipart_upload(
        self,
        api_url: str,
        field_name: str,
        path: Path,
        user_agent: str,
        *,
        timeout: int,
    ) -> str:
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        cmd = [
            "curl",
            "-sS",
            "--http1.1",
            "-m",
            str(timeout),
            "-A",
            user_agent,
            "-F",
            f"{field_name}=@{path};type={mime}",
            api_url,
        ]
        stop = threading.Event()
        started = time.monotonic()

        def heartbeat() -> None:
            while not stop.wait(_HEARTBEAT_SECONDS):
                elapsed = time.monotonic() - started
                print(
                    f"[x_publish] still uploading {path.name}… {elapsed:.0f}s",
                    file=sys.stderr,
                    flush=True,
                )

        thread = threading.Thread(target=heartbeat, daemon=True)
        thread.start()
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=False,
            )
        finally:
            stop.set()
            thread.join(timeout=1)

        elapsed = time.monotonic() - started
        if proc.returncode != 0:
            err = (proc.stderr or "").strip() or f"exit {proc.returncode}"
            raise RuntimeError(f"curl upload failed after {elapsed:.0f}s: {err}")
        print(
            f"[x_publish] uploaded {path.name} in {elapsed:.0f}s",
            file=sys.stderr,
            flush=True,
        )
        return proc.stdout

    def _urllib_multipart_upload(
        self,
        api_url: str,
        field_name: str,
        path: Path,
        user_agent: str,
        *,
        timeout: int,
    ) -> str:
        boundary = "----BufferPublishVideo7MA4YWxk"
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        file_bytes = path.read_bytes()
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{field_name}"; '
            f'filename="{path.name}"\r\n'
            f"Content-Type: {mime}\r\n\r\n"
        ).encode("utf-8") + file_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
        req = urllib.request.Request(
            api_url,
            data=body,
            method="POST",
            headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "User-Agent": user_agent,
                "Content-Length": str(len(body)),
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8")

    def verify_url(self, url: str, expected_size: int | None = None) -> None:
        if self.dry_run and "dry-run-" in url:
            return
        req = urllib.request.Request(
            url,
            method="HEAD",
            headers={"User-Agent": self.cfg.user_agent},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                if resp.status >= 400:
                    raise RuntimeError(f"URL not valid: {url} status={resp.status}")
                if expected_size is not None:
                    cl = resp.headers.get("Content-Length")
                    if cl is not None and int(cl) != expected_size:
                        raise RuntimeError(
                            f"size mismatch for {url}: expected {expected_size}, got {cl}"
                        )
        except urllib.error.HTTPError as e:
            if e.code in (403, 405):
                self._verify_get(url, expected_size)
                return
            raise RuntimeError(f"URL verify failed: {url} {e}") from e

    def _verify_get(self, url: str, expected_size: int | None) -> None:
        req = urllib.request.Request(
            url,
            method="GET",
            headers={
                "User-Agent": self.cfg.user_agent,
                "Range": "bytes=0-0",
            },
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            if resp.status >= 400:
                raise RuntimeError(f"URL not valid: {url} status={resp.status}")


class FakeUploader:
    """Test double: returns deterministic fake URLs without network."""

    def __init__(self) -> None:
        self.uploads: list[Path] = []

    def upload(self, path: Path) -> str:
        self.uploads.append(path)
        return f"https://example.test/media/{path.name}"

    def verify_url(self, url: str, expected_size: int | None = None) -> None:
        if not url.startswith("https://example.test/"):
            raise RuntimeError(f"unexpected fake url: {url}")

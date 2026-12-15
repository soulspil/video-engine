#!/usr/bin/env python3
"""Search and download verified, watermark-free real photography via Openverse and Wikimedia Commons."""

from __future__ import annotations

import argparse
import json
from io import BytesIO
from pathlib import Path
from typing import Any

import requests
from PIL import Image, ImageOps

HEADERS = {
    "User-Agent": "TechWatchtowerVideoEngine/1.1 (https://github.com/tech-watchtower)"
}

OPENVERSE_API = "https://api.openverse.org/v1/images/"
WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"
PREFERRED_OPENVERSE_SOURCES = {"stocksnap", "rawpixel", "flickr", "wordpress", "wikimedia"}


def _is_valid_candidate(w: int, h: int, aspect: str, min_width: int, min_height: int) -> bool:
    if w < min_width or h < min_height:
        return False
    if aspect == "wide" and w <= h:
        return False
    if aspect == "tall" and h <= w:
        return False
    return True


def _query_openverse(query: str, limit: int, aspect: str, min_width: int, min_height: int) -> list[dict[str, Any]]:
    params: dict[str, str] = {
        "q": query,
        "page_size": str(min(20, max(limit * 3, 12))),
        "category": "photograph",
        "mature": "false",
    }
    if aspect in ("wide", "tall", "square"):
        params["aspect_ratio"] = aspect

    resp = requests.get(OPENVERSE_API, params=params, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    raw_items = resp.json().get("results", [])

    candidates: list[dict[str, Any]] = []
    for item in raw_items:
        url = (item.get("url") or "").strip()
        if not url or url.lower().endswith((".svg", ".gif")):
            continue
        w = int(item.get("width") or 0)
        h = int(item.get("height") or 0)
        if not _is_valid_candidate(w, h, aspect, min_width, min_height):
            continue
        src_name = (item.get("source") or "openverse").lower()
        candidates.append(
            {
                "title": (item.get("title") or "").strip() or query,
                "url": url,
                "thumb_url": item.get("thumbnail") or url,
                "width": w,
                "height": h,
                "source": f"openverse:{src_name}",
                "license": item.get("license") or "",
                "priority": 0 if src_name in PREFERRED_OPENVERSE_SOURCES else 1,
            }
        )
    candidates.sort(key=lambda x: (x["priority"], -(x["width"] * x["height"])))
    for c in candidates:
        c.pop("priority", None)
    return candidates[:limit]


def search_openverse(
    query: str,
    limit: int = 8,
    aspect: str = "wide",
    min_width: int = 800,
    min_height: int = 450,
) -> list[dict[str, Any]]:
    """Query Openverse real-photography index, broadening overly specific multi-word queries if needed."""
    results = _query_openverse(query, limit=limit, aspect=aspect, min_width=min_width, min_height=min_height)
    words = [w for w in query.strip().split() if w]
    if len(results) < limit and len(words) > 2:
        broader = " ".join(words[:2])
        seen = {item["url"] for item in results}
        for item in _query_openverse(broader, limit=limit, aspect=aspect, min_width=min_width, min_height=min_height):
            if item["url"] not in seen:
                results.append(item)
                seen.add(item["url"])
                if len(results) >= limit:
                    break
    return results[:limit]


def search_wikimedia(
    query: str,
    limit: int = 8,
    aspect: str = "wide",
    min_width: int = 800,
    min_height: int = 450,
) -> list[dict[str, Any]]:
    """Query Wikimedia Commons file namespace and return candidate image URLs."""
    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrnamespace": "6",
        "gsrsearch": f"{query} filetype:bitmap",
        "gsrlimit": str(max(limit * 2, 10)),
        "prop": "imageinfo",
        "iiprop": "url|size|mime",
        "iiurlwidth": "1280",
    }
    resp = requests.get(WIKIMEDIA_API, params=params, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    pages = resp.json().get("query", {}).get("pages", {})
    results: list[dict[str, Any]] = []
    for page in pages.values():
        infos = page.get("imageinfo", [])
        if not infos:
            continue
        info = infos[0]
        mime = info.get("mime", "")
        if mime not in ("image/jpeg", "image/png", "image/webp"):
            continue
        w = int(info.get("width") or 0)
        h = int(info.get("height") or 0)
        if not _is_valid_candidate(w, h, aspect, min_width, min_height):
            continue
        results.append(
            {
                "title": page.get("title", ""),
                "url": info.get("thumburl") or info.get("url"),
                "orig_url": info.get("url"),
                "width": w,
                "height": h,
                "mime": mime,
                "source": "wikimedia",
            }
        )
        if len(results) >= limit:
            break
    return results


def search_stock_images(
    query: str,
    limit: int = 6,
    source: str = "all",
    aspect: str = "wide",
    min_width: int = 800,
    min_height: int = 450,
) -> list[dict[str, Any]]:
    """Search watermark-free real photographs across Openverse and Wikimedia Commons."""
    results: list[dict[str, Any]] = []
    seen: set[str] = set()

    if source in ("all", "openverse"):
        try:
            for item in search_openverse(
                query,
                limit=limit,
                aspect=aspect,
                min_width=min_width,
                min_height=min_height,
            ):
                if item["url"] not in seen:
                    results.append(item)
                    seen.add(item["url"])
        except Exception:
            pass

    if source == "wikimedia" or (source == "all" and len(results) < limit):
        try:
            for item in search_wikimedia(
                query,
                limit=limit - len(results) if source == "all" else limit,
                aspect=aspect,
                min_width=min_width,
                min_height=min_height,
            ):
                if item["url"] not in seen:
                    results.append(item)
                    seen.add(item["url"])
        except Exception:
            pass

    return results[:limit]


def download_verified(
    url: str,
    out_path: Path,
    min_width: int = 600,
    min_height: int = 350,
) -> bool:
    """Download an image, verify readability & resolution, and save as PNG or JPEG."""
    resp = requests.get(url, headers=HEADERS, timeout=25)
    resp.raise_for_status()
    img = Image.open(BytesIO(resp.content))
    img.verify()
    img = ImageOps.exif_transpose(Image.open(BytesIO(resp.content))).convert("RGB")
    if img.width < min_width or img.height < min_height:
        return False
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.suffix.lower() == ".png":
        img.save(out_path, format="PNG", optimize=True)
    else:
        img.save(out_path, format="JPEG", quality=92, optimize=True)
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Search and download real CC/public photography")
    parser.add_argument("--query", required=True, help="English search keywords (2-3 words recommended)")
    parser.add_argument("--limit", type=int, default=6, help="Max candidates")
    parser.add_argument("--source", choices=("all", "openverse", "wikimedia"), default="all", help="Search source")
    parser.add_argument("--aspect", choices=("wide", "tall", "square", "all"), default="wide", help="Aspect filter")
    parser.add_argument("--min-width", type=int, default=800, help="Minimum width in pixels")
    parser.add_argument("--download-dir", default="", help="Optional output folder for candidate files")
    parser.add_argument("--out-file", default="", help="Optional exact path to save first verified candidate")
    args = parser.parse_args()

    items = search_stock_images(
        args.query,
        limit=args.limit,
        source=args.source,
        aspect=args.aspect,
        min_width=args.min_width,
    )

    if args.out_file:
        target = Path(args.out_file)
        for item in items:
            try:
                if download_verified(item["url"], target, min_width=args.min_width):
                    item["local_path"] = str(target)
                    print(json.dumps(item, ensure_ascii=False, indent=2))
                    return
            except Exception:
                continue
        print(json.dumps({"error": "No downloadable candidate matched criteria", "query": args.query}, ensure_ascii=False))
        raise SystemExit(1)

    if args.download_dir:
        out_dir = Path(args.download_dir)
        saved = []
        for idx, item in enumerate(items, 1):
            dest = out_dir / f"stock_{idx:02d}.jpg"
            try:
                if download_verified(item["url"], dest, min_width=args.min_width):
                    item["local_path"] = str(dest)
                    saved.append(item)
            except Exception:
                continue
        print(json.dumps(saved, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(items, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

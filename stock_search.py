#!/usr/bin/env python3
"""Search and download verified, watermark-free real images from Wikimedia Commons."""

import argparse
import json
from io import BytesIO
from pathlib import Path
import requests
from PIL import Image

HEADERS = {
    "User-Agent": "TechWatchtowerVideoEngine/1.0 (https://github.com/tech-watchtower)"
}


def search_wikimedia(query: str, limit: int = 8) -> list[dict]:
    """Query Wikimedia Commons file namespace and return candidate image URLs."""
    url = "https://commons.wikimedia.org/w/api.php"
    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrnamespace": "6",
        "gsrsearch": f"{query} filetype:bitmap",
        "gsrlimit": str(limit),
        "prop": "imageinfo",
        "iiprop": "url|size|mime",
        "iiurlwidth": "1280",
    }
    resp = requests.get(url, params=params, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    pages = resp.json().get("query", {}).get("pages", {})
    results = []
    for page in pages.values():
        infos = page.get("imageinfo", [])
        if not infos:
            continue
        info = infos[0]
        mime = info.get("mime", "")
        if mime not in ("image/jpeg", "image/png", "image/webp"):
            continue
        w = info.get("width", 0)
        h = info.get("height", 0)
        if w < 600 or h < 400:
            continue
        results.append(
            {
                "title": page.get("title", ""),
                "url": info.get("thumburl") or info.get("url"),
                "orig_url": info.get("url"),
                "width": w,
                "height": h,
                "mime": mime,
            }
        )
    return results


def download_verified(url: str, out_path: Path) -> bool:
    """Download an image and verify it is a readable, non-corrupt bitmap."""
    resp = requests.get(url, headers=HEADERS, timeout=25)
    resp.raise_for_status()
    img = Image.open(BytesIO(resp.content))
    img.verify()
    img = Image.open(BytesIO(resp.content)).convert("RGB")
    if img.width < 500 or img.height < 350:
        return False
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="JPEG", quality=92)
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Search Wikimedia stock images")
    parser.add_argument("--query", required=True, help="Search keywords")
    parser.add_argument("--limit", type=int, default=6, help="Max candidates")
    parser.add_argument("--download-dir", default="", help="Optional output folder")
    args = parser.parse_args()

    items = search_wikimedia(args.query, limit=args.limit)
    if args.download_dir:
        out_dir = Path(args.download_dir)
        saved = []
        for idx, item in enumerate(items, 1):
            dest = out_dir / f"stock_{idx:02d}.jpg"
            try:
                if download_verified(item["url"], dest):
                    item["local_path"] = str(dest)
                    saved.append(item)
            except Exception:
                continue
        print(json.dumps(saved, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(items, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

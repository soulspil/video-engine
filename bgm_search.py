#!/usr/bin/env python3
"""Search Wikimedia Commons for upbeat, energetic royalty-free tech background music."""

import argparse
import json
import requests

HEADERS = {
    "User-Agent": "TechWatchtowerVideoEngine/1.0 (https://github.com/tech-watchtower)"
}


def search_audio(query: str, limit: int = 12) -> list[dict]:
    url = "https://commons.wikimedia.org/w/api.php"
    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrnamespace": "6",
        "gsrsearch": f"{query} filetype:audio",
        "gsrlimit": str(limit),
        "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata",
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
        meta = info.get("extmetadata", {})
        license_short = meta.get("LicenseShortName", {}).get("value", "")
        results.append(
            {
                "title": page.get("title", ""),
                "url": info.get("url", ""),
                "mime": info.get("mime", ""),
                "size": info.get("size", 0),
                "license": license_short,
            }
        )
    return results


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", default="Kevin MacLeod upbeat electronic")
    parser.add_argument("--limit", type=int, default=12)
    args = parser.parse_args()
    print(json.dumps(search_audio(args.query, args.limit), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

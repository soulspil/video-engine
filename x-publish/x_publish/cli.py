from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import default_config_path, load_config
from .pipeline import apply_results, prepare, publish_article_adhoc
from .slot import parse_now


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="x_publish")
    parser.add_argument(
        "--config",
        type=Path,
        default=default_config_path(),
        help="path to config.json",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    for kind in ("article", "video"):
        p = sub.add_parser(kind, help=f"prepare {kind} publish outbox")
        p.add_argument(
            "--live",
            action="store_true",
            help="authorize real upload + mark SUBMITTING (default: dry-run)",
        )
        p.add_argument(
            "--now",
            type=str,
            default=None,
            help="override local time, e.g. 11:00 or 2026-11-19T11:00",
        )
        p.add_argument(
            "--subscription",
            type=str,
            default="PremiumPlus",
            help="X subscriptionType from get_channel (article only)",
        )
        p.add_argument(
            "--video-duration",
            type=float,
            default=None,
            help="override probed duration (tests)",
        )
        if kind == "article":
            p.add_argument(
                "--path",
                "--md",
                dest="path",
                type=Path,
                default=None,
                help=(
                    "adhoc: publish this .md/.html (or directory with article-*) "
                    "via X Articles; format auto-detected; no slot/log/handoff. "
                    "Implies --live. (--md is an alias.)"
                ),
            )

    fin = sub.add_parser("finalize", help="write post results into log")
    fin.add_argument("--kind", required=True, choices=["article", "video"])
    fin.add_argument("--date", required=True)
    fin.add_argument("--hhmm", required=True)
    fin.add_argument(
        "--results",
        type=Path,
        required=True,
        help="JSON list: [{platform,status,postId,workUrl,error}]",
    )

    auth = sub.add_parser(
        "x-auth",
        help="OAuth2 PKCE login for X Articles (user-context access token)",
    )
    auth.add_argument(
        "--client-id",
        default=None,
        help="OAuth2 Client ID (or env X_CLIENT_ID)",
    )
    auth.add_argument(
        "--client-secret",
        default=None,
        help="OAuth2 Client Secret for confidential apps (or env X_CLIENT_SECRET)",
    )
    auth.add_argument(
        "--redirect-uri",
        default="http://127.0.0.1:8765/callback",
        help="Must match the callback registered in the X app settings",
    )
    auth.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not open the browser automatically",
    )
    auth.add_argument(
        "--write-config",
        action="store_true",
        help="Also write access_token into config.json xApi.bearerToken",
    )

    args = parser.parse_args(argv)

    if args.cmd == "x-auth":
        from .x_oauth import (
            resolve_client_credentials,
            run_local_oauth,
            save_token_files,
        )

        client_id, client_secret = resolve_client_credentials(
            args.client_id, args.client_secret
        )
        tokens = run_local_oauth(
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=args.redirect_uri,
            open_browser=not args.no_browser,
        )
        root = Path(__file__).resolve().parent.parent
        token_path = root / ".x_oauth_tokens.json"
        env_path = root / ".x_bearer.env"
        save_token_files(tokens, token_path=token_path, env_path=env_path)

        if args.write_config and args.config.is_file():
            cfg_data = json.loads(args.config.read_text(encoding="utf-8"))
            xa = dict(cfg_data.get("xApi") or {})
            xa["bearerToken"] = tokens.access_token
            cfg_data["xApi"] = xa
            args.config.write_text(
                json.dumps(cfg_data, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

        print(
            json.dumps(
                {
                    "ok": True,
                    "scope": tokens.scope,
                    "expiresIn": tokens.expires_in,
                    "hasRefreshToken": bool(tokens.refresh_token),
                    "tokenFile": str(token_path),
                    "envFile": str(env_path),
                    "next": f"source {env_path}",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if not args.config.is_file():
        example = args.config.with_name("config.example.json")
        print(
            f"config not found: {args.config}\n"
            f"copy {example} to config.json and edit paths",
            file=sys.stderr,
        )
        return 2

    cfg = load_config(args.config)

    if args.cmd in ("article", "video"):
        adhoc_path = getattr(args, "path", None)
        if args.cmd == "article" and adhoc_path is not None:
            published = publish_article_adhoc(
                cfg,
                adhoc_path,
                subscription_type=args.subscription,
            )
            print(
                json.dumps(
                    {
                        "ok": True,
                        "adhoc": True,
                        "path": str(adhoc_path.expanduser().resolve()),
                        "message": "published X Article (adhoc, no slot/log)",
                        "articleId": published.article_id,
                        "postId": published.post_id,
                        "workUrl": published.work_url,
                        "title": published.title,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0

        result = prepare(
            cfg,
            kind=args.cmd,
            live=args.live,
            now=parse_now(args.now) if args.now else None,
            subscription_type=args.subscription,
            video_duration=args.video_duration,
        )
        payload: dict = {
            "ok": True,
            "dryRun": result.dry_run,
            "message": result.message,
            "slotKey": result.slot.slot_key,
            "handoff": str(result.handoff_path),
            "log": str(result.log_path),
            "outbox": str(result.outbox_path),
            "skippedAll": result.skipped_all,
            "dedup": [
                {"platform": d.platform, "skip": d.skip, "reason": d.reason}
                for d in result.decisions
            ],
            "postCount": len(result.posts),
        }
        if result.article_publish is not None:
            payload["articleId"] = result.article_publish.article_id
            payload["postId"] = result.article_publish.post_id
            payload["workUrl"] = result.article_publish.work_url
            payload["title"] = result.article_publish.title
            payload["postCount"] = 1
        if result.video_publish is not None:
            payload["xStatus"] = result.video_publish.status
            payload["postId"] = result.video_publish.post_id
            payload["workUrl"] = result.video_publish.work_url
            if result.video_publish.error:
                payload["xError"] = result.video_publish.error
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "finalize":
        results = json.loads(args.results.read_text(encoding="utf-8"))
        if isinstance(results, dict) and "results" in results:
            results = results["results"]
        path = apply_results(cfg, args.kind, args.date, args.hhmm, results)
        print(json.dumps({"ok": True, "log": str(path)}, ensure_ascii=False, indent=2))
        return 0

    return 1

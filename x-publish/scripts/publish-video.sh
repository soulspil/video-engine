#!/usr/bin/env bash
# 本机发布科技视频 → X（CLI 直发；不发 TikTok）
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MEDIA_ROOT="$(cd "$ROOT/../.." && pwd)"
LIVE=0
NOW_ARG=()
DUR_ARG=()

usage() {
  cat <<'EOF'
用法: publish-video.sh [--live] [--now HH:MM|ISO] [--duration SECONDS]

  默认 dry-run：只生成交接/outbox，不上传、不发帖
  --live       X 由 CLI 直发（不发 TikTok）
  --now        覆盖选档时刻，例如 10:00
  --duration   跳过 ffprobe，直接指定时长（测试用）
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --live) LIVE=1; shift ;;
    --now)
      [[ $# -ge 2 ]] || { echo "--now 需要时间参数"; exit 2; }
      NOW_ARG=(--now "$2"); shift 2 ;;
    --duration)
      [[ $# -ge 2 ]] || { echo "--duration 需要秒数"; exit 2; }
      DUR_ARG=(--video-duration "$2"); shift 2 ;;
    *) echo "未知参数: $1"; usage; exit 2 ;;
  esac
done

cd "$ROOT"
test -d "$ROOT/x_publish" || { echo "缺少 x_publish 包: $ROOT"; exit 1; }

PREP=(python3 -m x_publish video "${NOW_ARG[@]}" "${DUR_ARG[@]}")
if [[ "$LIVE" -eq 1 ]]; then
  PREP+=(--live)
fi

echo "==> prepare: ${PREP[*]}"
PREP_JSON="$("${PREP[@]}")"
echo "$PREP_JSON"

OUTBOX="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["outbox"])' <<<"$PREP_JSON")"
SLOT_KEY="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["slotKey"])' <<<"$PREP_JSON")"
SKIPPED="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["skippedAll"])' <<<"$PREP_JSON")"
DATE="${SLOT_KEY#video:}"; DATE="${DATE%%:*}"
HHMM="${SLOT_KEY##*:}"

if [[ "$SKIPPED" == "True" || "$SKIPPED" == "true" ]]; then
  echo "==> 查重跳过，无需发帖: $SLOT_KEY"
  exit 0
fi

if [[ "$LIVE" -eq 0 ]]; then
  echo "==> dry-run 完成。outbox: $OUTBOX"
  echo "    实发请运行: $0 --live ${NOW_ARG[*]-}"
  exit 0
fi

echo "==> X 已由 CLI 直发完成（不发 TikTok）。slot=$SLOT_KEY outbox=$OUTBOX"
exit 0

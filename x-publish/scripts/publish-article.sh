#!/usr/bin/env bash
# 本机发布科技图文 → X Articles（CLI 直发）
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MEDIA_ROOT="$(cd "$ROOT/../.." && pwd)"
LIVE=0
NOW_ARG=()
SUB_ARG=(--subscription PremiumPlus)

usage() {
  cat <<'EOF'
用法: publish-article.sh [--live] [--now HH:MM|ISO]

  默认 dry-run：只生成交接/outbox，不上传、不发帖
  --live     走 X Articles API 实发
  --now      覆盖选档时刻，例如 11:00
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --live) LIVE=1; shift ;;
    --now)
      [[ $# -ge 2 ]] || { echo "--now 需要时间参数"; exit 2; }
      NOW_ARG=(--now "$2"); shift 2 ;;
    *) echo "未知参数: $1"; usage; exit 2 ;;
  esac
done

cd "$ROOT"
test -d "$ROOT/x_publish" || { echo "缺少 x_publish 包: $ROOT"; exit 1; }

PREP=(python3 -m x_publish article "${NOW_ARG[@]}" "${SUB_ARG[@]}")
if [[ "$LIVE" -eq 1 ]]; then
  PREP+=(--live)
fi

echo "==> prepare: ${PREP[*]}"
PREP_JSON="$("${PREP[@]}")"
echo "$PREP_JSON"

OUTBOX="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["outbox"])' <<<"$PREP_JSON")"
SLOT_KEY="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["slotKey"])' <<<"$PREP_JSON")"
SKIPPED="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["skippedAll"])' <<<"$PREP_JSON")"

if [[ "$SKIPPED" == "True" || "$SKIPPED" == "true" ]]; then
  echo "==> 查重跳过，无需发帖: $SLOT_KEY"
  exit 0
fi

if [[ "$LIVE" -eq 0 ]]; then
  echo "==> dry-run 完成。outbox: $OUTBOX"
  echo "    实发请运行: $0 --live ${NOW_ARG[*]-}"
  exit 0
fi

echo "==> X Article 已由 CLI 直发完成。slot=$SLOT_KEY outbox=$OUTBOX"
exit 0

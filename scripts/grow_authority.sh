#!/usr/bin/env bash
set -euo pipefail
# 加圈新生带权威对调开关。
#   scripts/grow_authority.sh status          查看当前听边
#   scripts/grow_authority.sh inherit         对调为「带温继承」
#   scripts/grow_authority.sh cold             对调为「整带冷零」
# 只改 harness/policies/grow_authority.txt 的 authority 令牌；求解器与
# grow_check.py 每次调用重新读盘，冷启进程即贴新听边。
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
AUTH="$ROOT/harness/policies/grow_authority.txt"

cmd="${1:-status}"
case "$cmd" in
  status)
    grep -E '^authority[[:space:]]+' "$AUTH" | tail -1
    ;;
  inherit|cold)
    token="grow_$cmd"
    tmp="$(mktemp)"
    {
      grep -vE '^authority[[:space:]]+' "$AUTH" || true
      echo "authority $token"
    } > "$tmp"
    mv "$tmp" "$AUTH"
    echo "GROW_AUTHORITY=$token"
    ;;
  *)
    echo "usage: $0 [status|inherit|cold]" >&2
    exit 2
    ;;
esac
